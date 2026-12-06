"""Werkzeuge fuer Dateien (seit 1.61.0): Ordner-Groessen als Kachelgrafik, Dateisuche ueber alle Speicherorte (Index),
Dateivorschau (Bild, PDF, Text) und Bereinigungs-Assistent (leere Ordner, .partial, Temp-Dateien, alte Logs)."""
import datetime
import fnmatch
import json
import os
import sqlite3
import subprocess
import threading
import time

core = None
fm = None


def stream_ls(full, files_only=True, max_items=0, stop=lambda: False, extra=None):
    """rclone lsjson -R zeilenweise lesen (auch Millionen Eintraege ohne alles im Speicher). Liefert Dicts."""
    cmd = ["rclone", "--config", core.RCLONE_CONF, "lsjson", "-R", "--fast-list", "--no-mimetype"] + (["--files-only"] if files_only else []) \
        + (extra or []) + [full]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    n = 0
    try:
        for line in p.stdout:
            line = line.strip().rstrip(",")
            if not line or line in ("[", "]"):
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue
            n += 1
            if max_items and n >= max_items or stop():
                break
    finally:
        if p.poll() is None:
            p.kill()
        err = p.stderr.read() if p.stderr else ""
        p.wait()
        if p.returncode not in (0, None, -9) and n == 0 and err:
            raise RuntimeError(err.strip()[-300:])


# ================================================================= Ordner-Groessen (Kachelgrafik)
TREE_DEPTH = 5
TREE_MAX_CHILDREN = 60
_scans = {}            # key -> Zustand
_scan_lock = threading.Lock()


def _key(loc, rel):
    return f"{loc}|{rel}"


def tree_start(loc, rel, full, by=""):
    k = _key(loc, rel)
    with _scan_lock:
        cur = _scans.get(k)
        if cur and cur.get("state") == "läuft":
            return cur
        st = {"state": "läuft", "loc": loc, "path": rel, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "files": 0, "bytes": 0, "by": by}
        _scans[k] = st
    threading.Thread(target=_tree_scan, args=(k, full, st), daemon=True).start()
    return st


def _tree_scan(k, full, st):
    root = {"n": "", "s": 0, "f": 0, "c": {}}
    try:
        for it in stream_ls(full, stop=lambda: st.get("cancel")):
            size = int(it.get("Size") or 0)
            if size < 0:
                size = 0
            parts = (it.get("Path") or "").split("/")[:-1]
            node = root
            node["s"] += size
            node["f"] += 1
            for p in parts[:TREE_DEPTH]:
                node = node["c"].setdefault(p, {"n": p, "s": 0, "f": 0, "c": {}})
                node["s"] += size
                node["f"] += 1
            st["files"] += 1
            st["bytes"] += size
        st.update(state="ok" if not st.get("cancel") else "abgebrochen", tree=_compact(root), done=time.strftime("%Y-%m-%d %H:%M:%S"))
        try:
            core.DB.set_meta("treemap:" + k, json.dumps({"tree": st["tree"], "done": st["done"], "files": st["files"], "bytes": st["bytes"]}))
        except Exception:  # noqa: BLE001
            pass
    except Exception as e:  # noqa: BLE001
        st.update(state="fehler", error=str(e)[:300])


def _compact(node, depth=0):
    """Kinder nach Groesse, hoechstens TREE_MAX_CHILDREN, der Rest als „übrige“."""
    kids = sorted(node["c"].values(), key=lambda x: -x["s"])
    files_here = node["s"] - sum(x["s"] for x in kids)
    out = {"n": node["n"], "s": node["s"], "f": node["f"]}
    ch = [_compact(x, depth + 1) for x in kids[:TREE_MAX_CHILDREN]]
    rest = kids[TREE_MAX_CHILDREN:]
    if rest:
        ch.append({"n": "…", "s": sum(x["s"] for x in rest), "f": sum(x["f"] for x in rest), "rest": True})
    if files_here > 0 and ch:
        ch.append({"n": "", "s": files_here, "f": 0, "files": True})
    if ch:
        out["c"] = ch
    return out


def tree_state(loc, rel):
    k = _key(loc, rel)
    st = _scans.get(k)
    if st:
        return st
    raw = core.DB.meta("treemap:" + k)
    if raw:
        try:
            d = json.loads(raw)
            return dict(d, state="ok", loc=loc, path=rel, cached=True)
        except ValueError:
            pass
    return None


# ================================================================= Dateivorschau
PREVIEW_IMG = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp",
               "avif": "image/avif", "ico": "image/x-icon"}
PREVIEW_TEXT = {"txt", "log", "md", "csv", "tsv", "json", "xml", "yml", "yaml", "ini", "conf", "cfg", "toml", "py", "js", "ts", "css",
                "html", "htm", "sh", "bat", "ps1", "sql", "env", "properties", "nfo", "srt", "vtt", "c", "h", "cpp", "java", "go", "rs",
                "php", "rb", "pl", "lua", "kt", "swift", "dockerfile", "gitignore", "service", "list"}
TEXT_LIMIT = 512 * 1024


def preview_kind(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else name.lower()
    if ext in PREVIEW_IMG:
        return "image"
    if ext == "pdf":
        return "pdf"
    if ext in PREVIEW_TEXT:
        return "text"
    return ""


def preview_max(s=None):
    try:
        return max(1, float((s or core.load_settings()).get("preview_max_mb") or 50)) * 1048576
    except (TypeError, ValueError):
        return 50 * 1048576


# ================================================================= Dateisuche ueber alle Speicherorte
IDX_FILE = "fileindex.db"
_idx_state = {}        # loc -> {"state", "started", "files", "error", "done"}
_idx_lock = threading.Lock()
_idx_local = threading.local()


def _idx():
    c = getattr(_idx_local, "c", None)
    if c is None:
        c = sqlite3.connect(os.path.join(core.CONFIG_DIR, IDX_FILE), timeout=30, check_same_thread=False)
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS files (loc TEXT NOT NULL, path TEXT NOT NULL, name TEXT NOT NULL, size INTEGER, mtime TEXT, isdir INTEGER);
        CREATE INDEX IF NOT EXISTS files_loc ON files (loc);
        CREATE INDEX IF NOT EXISTS files_name ON files (name COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS locs (loc TEXT PRIMARY KEY, done TEXT, files INTEGER, bytes INTEGER, error TEXT, seconds INTEGER);
        """)
        try:
            os.chmod(os.path.join(core.CONFIG_DIR, IDX_FILE), 0o600)
        except OSError:
            pass
        _idx_local.c = c
    return c


def index_cfg(s=None):
    s = s or core.load_settings()
    locs = s.get("fileindex_locs") or []
    try:
        mx = max(1000, min(20_000_000, int(s.get("fileindex_max") or 2_000_000)))
    except (TypeError, ValueError):
        mx = 2_000_000
    tm = s.get("fileindex_time") or "04:30"
    return {"locs": [x for x in locs if isinstance(x, str)], "max": mx, "time": tm, "enabled": bool(locs) and s.get("fileindex_enabled", True)}


def _loc_full(loc):
    """rclone-Pfad eines Speicherorts ohne Benutzerpruefung (fuer den geplanten Index)."""
    if loc in (fm.LOCAL, fm.LOCAL + "/"):
        return fm.LOCAL
    r = next((x for x in core.list_remotes() if x["name"] == loc), None)
    if not r:
        return None
    return loc + (":/" if r["type"] in core.ABS_ROOT_TYPES else ":")


def index_build(loc, by="Zeitplan"):
    with _idx_lock:
        if (_idx_state.get(loc) or {}).get("state") == "läuft":
            return False
        _idx_state[loc] = {"state": "läuft", "started": time.strftime("%Y-%m-%d %H:%M:%S"), "files": 0, "by": by}
    threading.Thread(target=_index_run, args=(loc,), daemon=True).start()
    return True


def _index_run(loc):
    st = _idx_state[loc]
    full = _loc_full(loc)
    t0 = time.time()
    cfg = index_cfg()
    if not full:
        st.update(state="fehler", error="Speicherort nicht gefunden.")
        return
    c = _idx()
    tmp = f"tmp_{abs(hash(loc)) % 10 ** 8}"
    try:
        c.execute(f"DROP TABLE IF EXISTS {tmp}")
        c.execute(f"CREATE TABLE {tmp} (loc TEXT, path TEXT, name TEXT, size INTEGER, mtime TEXT, isdir INTEGER)")
        batch, total, nbytes = [], 0, 0
        for it in stream_ls(full, files_only=False, max_items=cfg["max"]):
            p = it.get("Path") or ""
            size = int(it.get("Size") or 0)
            batch.append((loc, p, it.get("Name") or p.rsplit("/", 1)[-1], size if size > 0 else 0, (it.get("ModTime") or "")[:19],
                          1 if it.get("IsDir") else 0))
            total += 1
            nbytes += max(0, size)
            if len(batch) >= 5000:
                c.executemany(f"INSERT INTO {tmp} VALUES (?,?,?,?,?,?)", batch)
                batch = []
                st["files"] = total
        if batch:
            c.executemany(f"INSERT INTO {tmp} VALUES (?,?,?,?,?,?)", batch)
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM files WHERE loc=?", (loc,))
        c.execute(f"INSERT INTO files SELECT * FROM {tmp}")
        done = time.strftime("%Y-%m-%d %H:%M:%S")
        c.execute("INSERT OR REPLACE INTO locs VALUES (?,?,?,?,?,?)", (loc, done, total, nbytes, "", int(time.time() - t0)))
        c.execute("COMMIT")
        st.update(state="ok", files=total, done=done)
    except Exception as e:  # noqa: BLE001
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        st.update(state="fehler", error=str(e)[:300])
        c.execute("INSERT OR REPLACE INTO locs (loc, done, files, bytes, error, seconds) VALUES (?, COALESCE((SELECT done FROM locs WHERE loc=?), ''), "
                  "COALESCE((SELECT files FROM locs WHERE loc=?), 0), COALESCE((SELECT bytes FROM locs WHERE loc=?), 0), ?, 0)",
                  (loc, loc, loc, loc, str(e)[:300]))
    finally:
        try:
            c.execute(f"DROP TABLE IF EXISTS {tmp}")
        except sqlite3.Error:
            pass


def index_all(by="Zeitplan"):
    for loc in index_cfg()["locs"]:
        index_build(loc, by)


def index_drop(loc):
    c = _idx()
    c.execute("DELETE FROM files WHERE loc=?", (loc,))
    c.execute("DELETE FROM locs WHERE loc=?", (loc,))


def index_status(allowed_locs):
    c = _idx()
    rows = {r[0]: {"loc": r[0], "done": r[1], "files": r[2], "bytes": r[3], "error": r[4], "seconds": r[5]}
            for r in c.execute("SELECT loc, done, files, bytes, error, seconds FROM locs")}
    cfg = index_cfg()
    out = []
    for loc in sorted(set(cfg["locs"]) | set(rows)):
        if loc not in allowed_locs:
            continue
        e = rows.get(loc, {"loc": loc, "done": "", "files": 0, "bytes": 0, "error": "", "seconds": 0})
        e["indexed"] = loc in cfg["locs"]
        run = _idx_state.get(loc)
        if run and run.get("state") == "läuft":
            e.update(running=True, progress=run.get("files", 0))
        elif run and run.get("state") == "fehler":
            e["error"] = run.get("error", "")
        out.append(e)
    return out


def search(q, allowed_locs, loc="", limit=500, kind="all"):
    """Suche im Namen (Teilwort, Gross/Klein egal, * und ? als Platzhalter). Nur Speicherorte, die der Benutzer sehen darf."""
    q = (q or "").strip()
    if len(q) < 2:
        return []
    c = _idx()
    if "*" in q or "?" in q:
        like = q.replace("%", r"\%").replace("_", r"\_").replace("*", "%").replace("?", "_")
    else:
        like = "%" + q.replace("%", r"\%").replace("_", r"\_") + "%"
    locs = [x for x in allowed_locs if not loc or x == loc]
    if not locs:
        return []
    sql = ("SELECT loc, path, name, size, mtime, isdir FROM files WHERE name LIKE ? ESCAPE '\\' COLLATE NOCASE AND loc IN (%s)"
           % ",".join("?" * len(locs)))
    if kind == "files":
        sql += " AND isdir=0"
    elif kind == "dirs":
        sql += " AND isdir=1"
    sql += " LIMIT ?"
    rows = c.execute(sql, [like] + locs + [limit]).fetchall()
    return [{"loc": r[0], "path": r[1], "name": r[2], "size": r[3], "mtime": r[4], "dir": bool(r[5]),
             "folder": r[1].rsplit("/", 1)[0] if "/" in r[1] else ""} for r in rows]


# ================================================================= Bereinigungs-Assistent
CLEAN_KINDS = {
    "empty": "Leere Ordner",
    "partial": "Abgebrochene Übertragungen (*.partial, *.part, *.crdownload)",
    "temp": "Temporäre Systemdateien (Thumbs.db, .DS_Store, desktop.ini, ._*, ~$*)",
}
PARTIAL_PAT = ("*.partial", "*.part", "*.crdownload", "*.rclone*partial", "*.tmp~")
TEMP_PAT = ("Thumbs.db", ".DS_Store", "desktop.ini", "._*", "~$*", ".~lock.*#")
CLEAN_MAX = 20000
_clean = {}


def clean_scan(key, full, kinds, min_age_h=24, by=""):
    st = {"state": "läuft", "started": time.strftime("%Y-%m-%d %H:%M:%S"), "found": 0, "scanned": 0, "items": [], "by": by,
          "kinds": kinds, "full": full}
    _clean[key] = st
    threading.Thread(target=_clean_run, args=(st, full, kinds, min_age_h), daemon=True).start()
    return st


def _clean_run(st, full, kinds, min_age_h):
    try:
        dirs, nonempty, items = set(), set(), []
        cut = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=min_age_h)).strftime("%Y-%m-%dT%H:%M:%S")
        for it in stream_ls(full, files_only=False):
            st["scanned"] += 1
            p = it.get("Path") or ""
            if it.get("IsDir"):
                dirs.add(p)
                continue
            parent = p.rsplit("/", 1)[0] if "/" in p else ""
            name = it.get("Name") or p.rsplit("/", 1)[-1]
            hit = None
            if "partial" in kinds and any(fnmatch.fnmatch(name, x) for x in PARTIAL_PAT) and (it.get("ModTime") or "")[:19] <= cut:
                hit = "partial"
            elif "temp" in kinds and any(fnmatch.fnmatch(name, x) for x in TEMP_PAT):
                hit = "temp"
            if hit and len(items) < CLEAN_MAX:
                items.append({"path": p, "kind": hit, "size": max(0, int(it.get("Size") or 0)), "mtime": (it.get("ModTime") or "")[:16]})
            else:
                # Ordner mit (bleibenden) Dateien sind nicht leer, ebenso alle Elternordner
                x = parent
                while x and x not in nonempty:
                    nonempty.add(x)
                    x = x.rsplit("/", 1)[0] if "/" in x else ""
        if "empty" in kinds:
            # Ordner, die nur leere Unterordner (oder zu loeschende Dateien) enthalten, gelten als leer
            for d in sorted(dirs, key=lambda x: -x.count("/")):
                if d not in nonempty and len(items) < CLEAN_MAX:
                    items.append({"path": d + "/", "kind": "empty", "size": 0, "mtime": ""})
        st.update(state="ok", items=items, found=len(items), done=time.strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as e:  # noqa: BLE001
        st.update(state="fehler", error=str(e)[:300])


def clean_apply(full, paths, scan=None):
    """Ausgewaehlte Treffer loeschen: zuerst Dateien, dann Ordner von innen nach aussen. Nur Pfade aus dem Suchergebnis."""
    allowed = {x["path"]: x for x in (scan or {}).get("items", [])}
    files = [p for p in paths if p in allowed and not p.endswith("/")]
    dirs = sorted([p for p in paths if p in allowed and p.endswith("/")], key=lambda x: -x.count("/"))
    ok, failed, freed = 0, [], 0
    base = full.rstrip("/") + ("/" if not full.endswith(":") else "")
    for p in files:
        rc, out = core.rclone("deletefile", base + p, timeout=120)
        if rc == 0:
            ok += 1
            freed += allowed[p].get("size", 0)
        else:
            failed.append(f"{p}: {out.strip()[-160:]}")
    for p in dirs:
        rc, out = core.rclone("rmdir", base + p.rstrip("/"), timeout=120)
        if rc == 0:
            ok += 1
        else:
            failed.append(f"{p}: {out.strip()[-160:]}")
    if scan is not None:
        done = set(paths) - {f.split(": ", 1)[0] for f in failed}
        scan["items"] = [x for x in scan["items"] if x["path"] not in done]
        scan["found"] = len(scan["items"])
    return {"ok": ok, "failed": failed, "freed": freed}


def old_logs(days):
    """MirrorSync-Logs (Laeufe) aelter als days: Anzahl und Groesse."""
    cut = time.time() - days * 86400
    n = size = 0
    for root, _, fs in os.walk(core.LOG_DIR):
        for f in fs:
            p = os.path.join(root, f)
            try:
                stt = os.stat(p)
            except OSError:
                continue
            if stt.st_mtime < cut and f.endswith(".log"):
                n += 1
                size += stt.st_size
    return {"count": n, "bytes": size, "days": days}
