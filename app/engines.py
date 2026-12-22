"""Übertragungsprogramme je Aufgabe (seit 1.61.0): rclone (Standard), rsync über SSH und restic (Sicherung mit Versionen).

rsync und restic laufen wie rclone als Schritt eines Laufs (RunHandle). Ihre Ausgabe wird in Zeilen im rclone-Stil
übersetzt („…: Copied (new)“, „…: Deleted“, „ERROR : …“, Statuszeile), damit Log, Zähler, Glocke, Benachrichtigungen,
Vorabprüfung und Verlauf ohne Sonderfälle funktionieren. Die Live-Grafik bekommt ihre Werte über handle.rcinfo[pid]["stats"].
"""
import datetime
import flagguard
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

core = None   # app-Modul, von app.py gesetzt

ENGINES = ("auto", "rclone", "rsync", "restic")
KINDS = ("mirror", "bisync", "backup")
RSYNC_PARTIAL_DIR = ".rsync-partial"


def t(x, *a):
    return core.i18n.t(x, *a)


# ---------------------------------------------------------------- Programme vorhanden?
def binary(name):
    """Pfad des Programms oder ''. Unter Windows sind rsync und restic nicht eingebaut."""
    env = {"rsync": "MS_RSYNC", "restic": "MS_RESTIC", "ssh": "MS_SSH", "sshpass": "MS_SSHPASS", "ssh-agent": "MS_SSH_AGENT",
           "ssh-add": "MS_SSH_ADD"}.get(name)
    p = os.environ.get(env or "") or shutil.which(name)
    return p or ""


def available():
    return {"rclone": True, "rsync": bool(binary("rsync") and binary("ssh")), "restic": bool(binary("restic")),
            "sshpass": bool(binary("sshpass")), "windows": bool(getattr(core, "WINDOWS", False))}


# ---------------------------------------------------------------- Speicherorte
def split(path):
    """'NAS:/daten' -> ('NAS', '/daten'); lokale Pfade -> ('', pfad)."""
    path = (path or "").strip()
    if not path or path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", path) or ":" not in path:
        return "", path
    r, p = path.split(":", 1)
    return r, p


_CFG = {"t": 0, "d": {}}


def _rcfg(name):
    """rclone-Konfiguration eines Speicherorts (5 s zwischengespeichert, die Übersicht fragt viele Aufgaben ab)."""
    if time.time() - _CFG["t"] > 5:
        rc, out = core.rclone("config", "dump", timeout=15)
        try:
            _CFG["d"] = json.loads(out) if rc == 0 else {}
        except ValueError:
            _CFG["d"] = {}
        _CFG["t"] = time.time()
    return _CFG["d"].get(name)


def remote_type(name):
    cfg = _rcfg(name) if name else None
    return (cfg or {}).get("type", "") if name else "local"


def sftp_info(name):
    cfg = _rcfg(name) or {}
    if cfg.get("type") != "sftp":
        return None
    return {"name": name, "host": cfg.get("host", ""), "port": str(cfg.get("port") or 22), "user": cfg.get("user") or "root",
            "key_pem": (cfg.get("key_pem") or "").replace("\\n", "\n"), "key_file": cfg.get("key_file") or "",
            "key_pass": cfg.get("key_file_pass") or "", "pass": cfg.get("pass") or ""}


def _reveal(v):
    if not v:
        return ""
    rc, out = core.rclone("reveal", v, timeout=15)
    return out.strip() if rc == 0 else ""


def side(path):
    """Beschreibung einer Seite fuer rsync: {kind: local|ssh|other, ...}."""
    r, p = split(path)
    if not r:
        return {"kind": "local", "path": p}
    info = sftp_info(r)
    if info:
        return dict(info, kind="ssh", path=p or ".")
    return {"kind": "other", "name": r, "type": remote_type(r), "path": p}


# ---------------------------------------------------------------- Welches Programm, was geht?
def kind_of(job):
    if (job or {}).get("direction") == "bisync":
        return "bisync"
    return "backup" if engine_raw(job) == "restic" else "mirror"


def engine_raw(job):
    v = (job or {}).get("engine") or "rclone"
    return v if v in ENGINES else "rclone"


def engine_of(job):
    """Tatsaechlich verwendetes Programm. „Automatisch“: rsync, wenn beide Seiten lokal oder SSH sind, rsync vorhanden ist
    und die letzte Prüfung „Ziel prüfen“ rsync auf dem Server gefunden hat; sonst rclone."""
    e = engine_raw(job)
    if (job or {}).get("direction") == "bisync":
        return "rclone"
    if e == "auto":
        if not (job or {}).get("rsync_checked") or not available()["rsync"]:
            return "rclone"
        return "rsync" if rsync_support(job)[0] else "rclone"
    return e


def rsync_support(job, dest=None):
    """(ok, Grund) – kann rsync diese Aufgabe ausfuehren?"""
    if (job or {}).get("direction") == "bisync":
        return False, t("Zwei-Wege-Sync geht nur mit rclone.")
    if core.is_encrypted(job):
        return False, t("Verschlüsselung geht nur mit rclone.")
    a, b = side(job.get("source", "")), side(dest or core.effective_dest(job))
    for s in (a, b):
        if s["kind"] == "other":
            return False, t("rsync geht nur mit lokalen Ordnern und SFTP-Speicherorten (SSH), nicht mit {0} ({1}).", s["name"], s["type"] or "?")
    if a["kind"] == "ssh" and b["kind"] == "ssh":
        if not (b.get("key_pem") or b.get("key_file")):
            return False, t("Von SSH zu SSH braucht das Ziel einen SSH-Schlüssel (kein Passwort): rsync läuft auf der Quelle und meldet sich mit dem weitergereichten Schlüssel am Ziel an.")
    if (a.get("pass") and not a.get("key_pem") and not a.get("key_file")) or (b.get("pass") and not b.get("key_pem") and not b.get("key_file")):
        if not available()["sshpass"]:
            return False, t("Anmeldung mit Passwort braucht sshpass, das hier fehlt. Bitte SSH-Schlüssel verwenden.")
    return True, ""


def restic_support(job):
    if (job or {}).get("direction") == "bisync":
        return False, t("Zwei-Wege-Sync geht nur mit rclone.")
    r, p = split(job.get("source", ""))
    if r:
        return False, t("restic sichert nur lokale Ordner. Im Docker einen Ordner einbinden (z. B. /data) und ihn als Quelle wählen.")
    if not available()["restic"]:
        return False, t("restic ist hier nicht installiert.")
    return True, ""


# Was ein Programm nicht kann (Felder werden im Formular ausgegraut und beim Lauf ignoriert)
UNSUPPORTED = {
    "rsync": ["encrypt", "selection", "track_renames", "speed"],
    "restic": ["encrypt", "selection", "track_renames", "no_delete", "max_delete", "delete_excluded", "delete_guard", "delete_guard_min",
               "extra_dests", "compare", "compare_window", "space_check", "space_min_gb", "speed", "include_source_dir", "extra_flags"],
}


def unsupported(engine):
    return list(UNSUPPORTED.get(engine, []))


# ---------------------------------------------------------------- Befehle
class EngineCmd(list):
    """Befehl eines anderen Programms. env: zusaetzliche Umgebung, kind: rsync|restic, files: Hilfsdateien zum Aufraeumen."""
    def __init__(self, items, kind, env=None, files=None, agent_key=None, dry=False, pre=None, post=None, display=None):
        super().__init__(items)
        self.kind, self.env, self.files = kind, dict(env or {}), list(files or [])
        self.agent_key, self.dry, self.pre, self.post, self.display = agent_key, dry, pre, post, display

    def __add__(self, other):   # eigene Optionen anhaengen, Eigenschaften behalten
        return EngineCmd(list(self) + list(other), self.kind, self.env, self.files, self.agent_key, self.dry, self.pre, self.post, self.display)


def is_engine(cmd):
    return isinstance(cmd, EngineCmd)


def _ssh_dir():
    d = os.path.join(core.CONFIG_DIR, "ssh")
    os.makedirs(d, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def _keyfile(info, files):
    """Pfad einer Schluesseldatei (key_pem wird in eine temporaere Datei geschrieben)."""
    if info.get("key_pem"):
        p = os.path.join(_ssh_dir(), "k-" + uuid.uuid4().hex[:10])
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(info["key_pem"].strip() + "\n")
        files.append(p)
        return p
    if info.get("key_file"):
        return os.path.expanduser(info["key_file"])
    return ""


def ssh_opts(info, key=None, batch=True):
    o = ["-p", str(info.get("port") or 22), "-o", "StrictHostKeyChecking=accept-new",
         "-o", "UserKnownHostsFile=" + os.path.join(_ssh_dir(), "known_hosts"), "-o", "ConnectTimeout=20",
         "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=6"]
    if key:
        o += ["-i", key, "-o", "IdentitiesOnly=yes"]
    if batch and not info.get("pass"):
        o += ["-o", "BatchMode=yes"]
    return o


def _sshpass(info, env):
    """Passwort-Anmeldung bzw. Schluessel mit Passphrase ueber sshpass (Passwort in SSHPASS, nie in der Befehlszeile)."""
    if info.get("pass") and not (info.get("key_pem") or info.get("key_file")):
        env["SSHPASS"] = _reveal(info["pass"])
        return [binary("sshpass") or "sshpass", "-e"]
    if info.get("key_pass"):
        env["SSHPASS"] = _reveal(info["key_pass"])
        return [binary("sshpass") or "sshpass", "-e", "-P", "passphrase"]
    return []


def _q(p):
    return shlex.quote(p)


def _rsync_filter(job):
    out = []
    for line in (job.get("excludes") or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out += ["--exclude", line]
    for d in job.get("nosync_dirs") or []:
        if d:
            out += ["--exclude", "/" + d.strip("/") + "/"]
    for key, flag in (("min_size", "--min-size"), ("max_size", "--max-size")):
        v = str(job.get(key) or "").strip()
        if v:
            out.append(f"{flag}={v}")
    return out


def rsync_cmd(job, dry_run, mode="full"):
    """rsync-Befehl fuer Spiegeln. mode=delta (Live): ohne Loeschen."""
    dest = core.effective_dest(job)
    ok, why = rsync_support(job, dest)
    if not ok:
        raise ValueError(why)
    a, b = side(job["source"]), side(dest)
    env, files = {}, []
    dry = bool(dry_run or job.get("dry_run"))
    delta = mode == "delta" or job.get("no_delete")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    opts = ["-rlt", "--outbuf=L", "--info=progress2,stats2", "--no-h", "--out-format=MSX|%i|%l|%n",
            "--partial", "--partial-dir=" + RSYNC_PARTIAL_DIR]
    if job.get("rsync_inplace"):
        opts = [o for o in opts if not o.startswith("--partial-dir")] + ["--inplace"]
    if job.get("rsync_perms"):
        opts.append("-p")
    if job.get("rsync_compress"):
        opts.append("-z")
    if dry:
        opts.append("--dry-run")
    if not delta:
        opts += ["--delete", "--delete-after"]
        if str(job.get("max_delete", "")).strip().isdigit():
            opts.append("--max-delete=" + str(job["max_delete"]).strip())
        if job.get("delete_excluded"):
            opts.append("--delete-excluded")
    cmp = core.compare_of(job)
    if cmp == "checksum":
        opts.append("--checksum")
    elif cmp == "size":
        opts.append("--size-only")
    elif cmp == "tolerant":
        opts.append(f"--modify-window={core.compare_window(job)}")
    if job.get("versioning") and not delta:
        bpath = b["path"].rstrip("/")
        bdir = (bpath + ".versions/" + stamp) if bpath.startswith("/") else ("../" + os.path.basename(bpath or ".") + ".versions/" + stamp)
        opts += ["--backup", "--backup-dir=" + bdir]
    opts += _rsync_filter(job)
    opts += [x for x in shlex.split(job.get("rsync_flags") or "") if x]
    bw = core.bwlimit.for_job(core.load_settings(), job) if hasattr(core, "bwlimit") else None
    kb = _bw_kb(bw)
    if kb and not any(x.startswith("--bwlimit") for x in opts):
        opts.append(f"--bwlimit={kb}")
    src_path = a["path"].rstrip("/") + "/"
    dst_path = b["path"].rstrip("/") + "/"
    rs = binary("rsync") or "rsync"
    agent_key = None
    if a["kind"] == "local" and b["kind"] == "local":
        cmd = [rs] + opts + [src_path, dst_path]
    elif a["kind"] == "ssh" and b["kind"] == "ssh":
        # rsync laeuft auf der Quelle und schreibt per SSH zum Ziel; der Schluessel des Ziels wird per Agent weitergereicht
        ka = _keyfile(a, files)
        agent_key = _keyfile(b, files)
        e_inner = "ssh -p " + str(b.get("port") or 22) + " -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout=20"
        inner = " ".join(_q(x) for x in ["rsync"] + [o for o in opts if not o.startswith("--outbuf")] +
                         ["-e", e_inner, src_path, f"{b['user']}@{b['host']}:{dst_path}"])
        cmd = _sshpass(a, env) + [binary("ssh") or "ssh", "-A"] + ssh_opts(a, ka) + [f"{a['user']}@{a['host']}", inner]
    else:
        r = b if b["kind"] == "ssh" else a
        key = _keyfile(r, files)
        e = " ".join(_q(x) for x in [binary("ssh") or "ssh"] + ssh_opts(r, key))
        pre = _sshpass(r, env)
        if a["kind"] == "ssh":
            src, dst = f"{a['user']}@{a['host']}:{src_path}", dst_path
        else:
            src, dst = src_path, f"{b['user']}@{b['host']}:{dst_path}"
        cmd = pre + [rs] + opts + ["-e", e, src, dst]
    return EngineCmd(cmd, "rsync", env=env, files=files, agent_key=agent_key, dry=dry)


def _bw_kb(bw):
    """Einfaches Bandbreiten-Limit (z. B. "10M") in KB/s fuer rsync; Zeitplaene werden nicht uebertragen."""
    if not bw or not isinstance(bw, str) or "," in bw or " " in bw.strip():
        return 0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([KMG]?)i?", bw.strip(), re.I)
    if not m:
        return 0
    return int(float(m.group(1)) * {"": 1, "K": 1, "M": 1024, "G": 1024 * 1024}[m.group(2).upper()])


# ---------------------------------------------------------------- restic
def restic_repo(job):
    r, p = split(job.get("dest", ""))
    return f"rclone:{r}:{p}" if r else p


def restic_env(job):
    pw = _reveal(job.get("restic_pw") or "")
    env = {"RESTIC_REPOSITORY": restic_repo(job), "RESTIC_PASSWORD": pw, "RCLONE_CONFIG": core.RCLONE_CONF,
           "RESTIC_CACHE_DIR": os.path.join(core.CONFIG_DIR, "restic-cache"), "RESTIC_PROGRESS_FPS": "0.5"}
    rc_bin = shutil.which("rclone")
    if rc_bin:
        env["MS_RCLONE"] = rc_bin
    return env


def restic_base(job):
    o = [binary("restic") or "restic"]
    if shutil.which("rclone"):
        o += ["-o", "rclone.program=" + shutil.which("rclone")]
    return o


def keep_flags(job):
    f = []
    for k, flag in (("keep_daily", "--keep-daily"), ("keep_weekly", "--keep-weekly"), ("keep_monthly", "--keep-monthly"),
                    ("keep_yearly", "--keep-yearly")):
        v = str(job.get(k) or "").strip()
        if job.get("versions_gfs") and v.isdigit() and int(v) > 0:
            f += [flag, v]
    v = str(job.get("versions_keep") or "").strip()
    if v.isdigit() and int(v) > 0:
        f += ["--keep-last", v]
    d = str(job.get("versions_days") or "").strip()
    if d.isdigit() and int(d) > 0:
        f += ["--keep-within", f"{int(d)}d"]
    return f


def restic_cmd(job, dry_run):
    ok, why = restic_support(job)
    if not ok:
        raise ValueError(why)
    if not (job.get("restic_pw") or ""):
        raise ValueError(t("restic: Für das Repository fehlt das Passwort."))
    dry = bool(dry_run or job.get("dry_run"))
    src = split(job["source"])[1]
    cmd = restic_base(job) + ["backup", src, "--json", "--verbose=2", "--host", "mirrorsync", "--tag", "mirrorsync",
                              "--tag", "job-" + re.sub(r"[^A-Za-z0-9_-]", "_", job.get("_id") or "x")]
    for line in (job.get("excludes") or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            cmd += ["--exclude", line]
    for d in job.get("nosync_dirs") or []:
        cmd += ["--exclude", os.path.join(src, d.strip("/"))]
    if job.get("restic_one_fs"):
        cmd.append("--one-file-system")
    if dry:
        cmd.append("--dry-run")
    cmd += [x for x in shlex.split(job.get("restic_flags") or "") if x]
    post = None
    kf = keep_flags(job)
    if kf and not dry:
        post = restic_base(job) + ["forget", "--prune", "--host", "mirrorsync", "--tag",
                                    "job-" + re.sub(r"[^A-Za-z0-9_-]", "_", job.get("_id") or "x")] + kf
    return EngineCmd(cmd, "restic", env=restic_env(job), dry=dry, pre="init", post=post)


def restic_run(job, *args, timeout=600, json_out=False):
    """Einzelner restic-Aufruf (Snapshots, ls, check …). Liefert (code, ausgabe)."""
    cmd = restic_base(job) + (["--json"] if json_out else []) + list(args)   # Optionen vorn: hinter „--“ stehen nur Pfade
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=dict(os.environ, **restic_env(job)))
        return p.returncode, (p.stdout if json_out and p.returncode == 0 else p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        return 124, t("Zeitüberschreitung nach {0} s", timeout)
    except OSError as e:
        return 127, str(e)


def repo_state(job):
    """exists | missing | badpass | error (Text)."""
    rc, out = restic_run(job, "cat", "config", timeout=120)
    if rc == 0:
        return "exists", ""
    low = out.lower()
    if "wrong password" in low or "no key found" in low:
        return "badpass", out.strip()[-300:]
    if rc == 10 or "does not exist" in low or "unable to open config" in low or "not found" in low or "is there a repository" in low:
        return "missing", ""
    return "error", out.strip()[-400:]


def snapshots(job):
    rc, out = restic_run(job, "snapshots", "--host", "mirrorsync", timeout=300, json_out=True)
    if rc != 0:
        raise RuntimeError(out.strip()[-400:] or f"restic {rc}")
    try:
        data = json.loads(out or "[]") or []
    except ValueError:
        data = []
    tag = "job-" + re.sub(r"[^A-Za-z0-9_-]", "_", job.get("_id") or "x")
    rows = []
    for s in data:
        if tag not in (s.get("tags") or []):
            continue
        sm = s.get("summary") or {}
        rows.append({"id": s.get("short_id") or (s.get("id") or "")[:8], "full_id": s.get("id", ""), "time": (s.get("time") or "")[:19].replace("T", " "),
                     "paths": s.get("paths") or [], "files": sm.get("total_files_processed"), "bytes": sm.get("total_bytes_processed"),
                     "added": sm.get("data_added")})
    rows.sort(key=lambda r: r["time"], reverse=True)
    return rows


def ls(job, snap, path="/"):
    """Inhalt eines Ordners im Snapshot: [{name, path, dir, size, mtime}]."""
    if not re.fullmatch(r"[0-9a-f]{6,64}|latest", snap or ""):
        raise ValueError(t("Ungültiger Snapshot."))
    path = flagguard.snapshot_path(path or "/")
    if path is None:
        raise ValueError(t("Ungültiger Pfad."))
    rc, out = restic_run(job, "ls", "--", snap, path, timeout=300, json_out=True)
    if rc != 0:
        raise RuntimeError(out.strip()[-400:])
    items, want = [], (path or "/").rstrip("/") or "/"
    for line in out.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("struct_type") != "node" and "path" not in d:
            continue
        p = d.get("path", "")
        parent = os.path.dirname(p.rstrip("/")) or "/"
        if p.rstrip("/") == want or parent != want:
            continue
        items.append({"name": d.get("name", ""), "path": p, "dir": d.get("type") == "dir", "size": d.get("size") or 0,
                      "mtime": (d.get("mtime") or "")[:19].replace("T", " ")})
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return items


def dump(job, snap, path):
    """Prozess, der eine Datei aus dem Snapshot nach stdout schreibt (zum Herunterladen)."""
    if not re.fullmatch(r"[0-9a-f]{6,64}|latest", snap or ""):
        raise ValueError(t("Ungültiger Snapshot."))
    path = flagguard.snapshot_path(path)
    if path is None:
        raise ValueError(t("Ungültiger Pfad."))
    return subprocess.Popen(restic_base(job) + ["dump", "--", snap, path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=dict(os.environ, **restic_env(job)))


def restore(job, snap, target, include=None, by=""):
    """Snapshot (oder Teile) in einen lokalen Ordner zurueckholen. Liefert (code, ausgabe)."""
    if not re.fullmatch(r"[0-9a-f]{6,64}|latest", snap or ""):
        raise ValueError(t("Ungültiger Snapshot."))
    r, p = split(target)
    if r or not p:
        raise ValueError(t("restic stellt nur in einen lokalen Ordner wieder her (z. B. /data/wiederhergestellt)."))
    args = ["restore", snap, "--target", p]
    for inc in include or []:
        if inc:
            args += ["--include", inc]
    return restic_run(job, *args, timeout=6 * 3600)


# ---------------------------------------------------------------- Ziel prüfen
def check(job):
    """„Ziel prüfen“: Was das gewaehlte Programm braucht, ist es da? Liefert [{ok, text}] und engine."""
    eng = engine_raw(job) if engine_raw(job) != "auto" else ("rsync" if rsync_support(job)[0] else "rclone")
    res = []
    if eng == "rsync":
        ok, why = rsync_support(job)
        res.append({"ok": ok, "text": why or t("rsync kann diese Aufgabe ausführen.")})
        if not available()["rsync"]:
            res.append({"ok": False, "text": t("rsync oder ssh fehlt hier (Windows: nicht unterstützt).")})
        if ok:
            for label, path in ((t("Quelle"), job.get("source", "")), (t("Ziel"), core.effective_dest(job))):
                s = side(path)
                if s["kind"] != "ssh":
                    continue
                code, out = core.remote_exec.run(s["name"], "command -v rsync && rsync --version | head -n 1", timeout=30)
                res.append({"ok": code == 0, "text": f"{label} ({s['name']}): " + (out.strip().splitlines()[-1] if code == 0 and out.strip()
                                                                                    else t("rsync nicht gefunden oder SSH fehlgeschlagen: {0}", out.strip()[-200:]))})
    elif eng == "restic":
        ok, why = restic_support(job)
        res.append({"ok": ok, "text": why or t("restic ist bereit.")})
        if ok and job.get("restic_pw"):
            st, txt = repo_state(job)
            res.append({"ok": st in ("exists", "missing"), "text": {
                "exists": t("Repository gefunden, Passwort stimmt."),
                "missing": t("Noch kein Repository: Es wird beim ersten Lauf angelegt."),
                "badpass": t("Repository gefunden, aber das Passwort stimmt nicht."),
                "error": t("Repository nicht erreichbar: {0}", txt)}[st]})
        elif ok:
            res.append({"ok": False, "text": t("restic: Für das Repository fehlt das Passwort.")})
    else:
        for label, path in ((t("Quelle"), job.get("source", "")), (t("Ziel"), core.effective_dest(job))):
            rc, out = core.rclone("lsjson", path, "--max-depth", "1", "--files-only", timeout=60) if path else (1, "")
            res.append({"ok": rc == 0, "text": f"{label}: " + (t("erreichbar") if rc == 0 else out.strip()[-200:] or t("nicht erreichbar"))})
    return eng, res


# ---------------------------------------------------------------- Ausfuehren mit Uebersetzung der Ausgabe
_PROG = re.compile(r"^\s*([\d,.]+)\s+(\d+)%\s+([\d.,]+\w*/s)\s+(\d+:\d\d:\d\d)(?:\s+\(xfr#(\d+), (?:ir-chk|to-chk)=(\d+)/(\d+)\))?")


def _now():
    return time.strftime("%Y/%m/%d %H:%M:%S")


def _speed(txt):
    m = re.match(r"([\d.,]+)([kMG]?)B/s", txt.replace(",", ""))
    if not m:
        return 0.0
    return float(m.group(1)) * {"": 1, "k": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[m.group(2)]


def run(handle, cmd, out):
    """Programm starten, Ausgabe uebersetzen, warten. Liefert den Rueckgabecode."""
    env = dict(os.environ, **cmd.env)
    agent = None
    stats = {"bytes": 0, "totalBytes": 0, "transfers": 0, "totalTransfers": 0, "checks": 0, "totalChecks": 0, "speed": 0.0,
             "errors": 0, "eta": None, "transferring": []}
    w = lambda s: (out.write(s + "\n"), out.flush())
    try:
        if cmd.agent_key:   # Schluessel des Ziels per Agent weiterreichen (rsync von SSH zu SSH)
            p = subprocess.run([binary("ssh-agent") or "ssh-agent", "-s"], capture_output=True, text=True, timeout=20)
            for k in ("SSH_AUTH_SOCK", "SSH_AGENT_PID"):
                m = re.search(k + r"=([^;]+);", p.stdout)
                if m:
                    env[k] = m.group(1)
            agent = env.get("SSH_AGENT_PID")
            subprocess.run([binary("ssh-add") or "ssh-add", cmd.agent_key], env=env, capture_output=True, timeout=20)
        if cmd.kind == "restic" and cmd.pre == "init":
            st, txt = _repo_state_env(cmd, env)
            if st == "missing":
                if cmd.dry:
                    w(t("=== restic: Das Repository gibt es noch nicht. Beim echten Lauf wird es angelegt. ==="))
                    return 0
                w(t("=== restic: Repository wird angelegt … ==="))
                p = subprocess.run(_base_of(cmd) + ["init"], capture_output=True, text=True, env=env, timeout=600)
                for line in (p.stdout + p.stderr).strip().splitlines():
                    w(f"{_now()} NOTICE: restic: {line}")
                if p.returncode != 0:
                    w(f"{_now()} ERROR : restic init: {(p.stderr or p.stdout).strip()[-300:]}")
                    return p.returncode
            elif st == "badpass":
                w(f"{_now()} ERROR : " + t("restic: Das Passwort für das Repository stimmt nicht."))
                return 12
            elif st == "error":
                w(f"{_now()} ERROR : restic: {txt}")
                return 1
        rc = _run_parsed(handle, cmd, env, out, stats)
        if rc == 0 and cmd.post and not handle.stopped:
            w(t("=== restic: Alte Snapshots aufräumen (forget --prune) … ==="))
            w("$ " + " ".join(shlex.quote(c) for c in cmd.post))
            p = subprocess.Popen(cmd.post, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
            handle.set(p)
            removed = 0
            for line in p.stdout:
                line = line.rstrip()
                if re.match(r"^remove \d+ snapshots", line):
                    removed += int(re.findall(r"\d+", line)[0])
                if line:
                    w(f"{_now()} INFO  : restic: {line}")
            prc = p.wait()
            with handle._l:
                handle.procs.discard(p)
            w(t("restic: {0} alte Snapshots entfernt.", removed) if prc == 0 else f"{_now()} ERROR : restic forget: Code {prc}")
        return rc
    finally:
        for f in cmd.files:
            try:
                os.remove(f)
            except OSError:
                pass
        if agent:
            try:
                os.kill(int(agent), 15)
            except (OSError, ValueError):
                pass


def _base_of(cmd):
    i = cmd.index("backup") if "backup" in cmd else 1
    return list(cmd[:i])


def _repo_state_env(cmd, env):
    try:
        p = subprocess.run(_base_of(cmd) + ["cat", "config"], capture_output=True, text=True, env=env, timeout=300)
    except subprocess.TimeoutExpired:
        return "error", t("Zeitüberschreitung")
    if p.returncode == 0:
        return "exists", ""
    low = (p.stdout + p.stderr).lower()
    if "wrong password" in low or "no key found" in low:
        return "badpass", ""
    if p.returncode == 10 or "does not exist" in low or "unable to open config" in low or "not found" in low or "is there a repository" in low:
        return "missing", ""
    return "error", (p.stderr or p.stdout).strip()[-300:]


def _run_parsed(handle, cmd, env, out, stats):
    if handle.stopped:
        return -15
    proc = subprocess.Popen(list(cmd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, bufsize=0)
    handle.rcinfo[proc.pid] = {"stats": stats}
    handle.set(proc)
    w = lambda s: out.write(s + "\n")
    parse = _rsync_line if cmd.kind == "rsync" else _restic_line
    ctx = {"dry": cmd.dry, "last": 0, "t0": time.time(), "files": 0, "bytes": 0}
    buf = b""
    try:
        while True:
            chunk = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for raw in parts:
                line = raw.decode("utf-8", "replace").rstrip()
                if line:
                    parse(line, w, stats, ctx)
        if buf:
            parse(buf.decode("utf-8", "replace").rstrip(), w, stats, ctx)
        rc = proc.wait()
    finally:
        with handle._l:
            handle.procs.discard(proc)
        handle.rcinfo.pop(proc.pid, None)
    _final(w, stats, ctx, cmd.kind)
    if cmd.kind == "rsync" and rc in (23, 24):
        w(f"{_now()} NOTICE: " + t("rsync: Einige Dateien konnten nicht übertragen werden oder sind während des Laufs verschwunden (Code {0}).", rc))
    return rc


def _final(w, stats, ctx, kind):
    b = int(stats.get("bytes") or 0)
    el = int(time.time() - ctx["t0"])
    w(f"{_now()} NOTICE: {b} B / {b} B, 100%, {int(b / max(1, el))} B/s, ETA 0s")


def _rsync_line(line, w, stats, ctx):
    m = _PROG.match(line)
    if m:
        b = int(m.group(1).replace(",", "").replace(".", ""))
        pct = int(m.group(2))
        stats["bytes"] = b
        stats["totalBytes"] = max(b, int(b * 100 / pct) if pct else b)
        stats["speed"] = _speed(m.group(3))
        if m.group(5):
            stats["transfers"] = int(m.group(5))
            rem, tot = int(m.group(6)), int(m.group(7))
            stats["checks"], stats["totalChecks"] = tot - rem, tot
            stats["totalTransfers"] = max(stats["transfers"], stats["transfers"] + rem)
        if stats["speed"] and stats["totalBytes"] > b:
            stats["eta"] = int((stats["totalBytes"] - b) / stats["speed"])
        if time.time() - ctx["last"] > 15:
            ctx["last"] = time.time()
            w(f"{_now()} NOTICE: {b} B / {stats['totalBytes']} B, {pct}%, {int(stats['speed'])} B/s, ETA {stats.get('eta') or 0}s")
        return
    if line.startswith("MSX|"):
        _, item, size, name = (line.split("|", 3) + ["", "", ""])[:4]
        if item.startswith("*deleting"):
            w(f"{_now()} " + (f"NOTICE: {name}: Skipped delete as --dry-run is set" if ctx["dry"] else f"INFO  : {name}: Deleted"))
            return
        if len(item) > 1 and item[0] in "<>" and item[1] == "f":
            new = "+++++++" in item
            stats["transferring"] = [{"name": name, "percentage": 100, "size": int(size or 0)}]
            if ctx["dry"]:
                w(f"{_now()} NOTICE: {name}: Skipped copy as --dry-run is set (size {int(size or 0)})")
            else:
                w(f"{_now()} INFO  : {name}: Copied ({'new' if new else 'replaced existing'})")
                w(f"{_now()} INFO  : ▶ {name}")
            return
        if item.startswith("cd+"):
            w(f"{_now()} INFO  : {name.rstrip('/')}: Made directory")
        return
    low = line.lower()
    if line.startswith("rsync:") or line.startswith("rsync error") or "permission denied" in low or "connection" in low and "closed" in low:
        stats["errors"] = int(stats.get("errors") or 0) + 1
        w(f"{_now()} ERROR : {line}")
        return
    if line.startswith(("Number of", "Total ", "Literal data", "Matched data", "File list", "sent ", "total size", "Total bytes")):
        w(f"{_now()} NOTICE: rsync: {line}")
        return
    if line.strip():
        w(f"{_now()} INFO  : {line}")


def _restic_line(line, w, stats, ctx):
    try:
        d = json.loads(line)
    except ValueError:
        low = line.lower()
        if "error" in low or "fatal" in low:
            stats["errors"] = int(stats.get("errors") or 0) + 1
            w(f"{_now()} ERROR : restic: {line}")
        elif line.strip():
            w(f"{_now()} INFO  : restic: {line}")
        return
    mt = d.get("message_type")
    if mt == "status":
        stats["bytes"] = int(d.get("bytes_done") or 0)
        stats["totalBytes"] = max(int(d.get("total_bytes") or 0), stats["bytes"])
        stats["transfers"] = int(d.get("files_done") or 0)
        stats["totalTransfers"] = max(int(d.get("total_files") or 0), stats["transfers"])
        el = max(1.0, float(d.get("seconds_elapsed") or (time.time() - ctx["t0"])))
        stats["speed"] = stats["bytes"] / el
        stats["eta"] = d.get("seconds_remaining")
        stats["errors"] = int(d.get("error_count") or stats.get("errors") or 0)
        stats["transferring"] = [{"name": x, "percentage": 0, "size": 0} for x in (d.get("current_files") or [])[:8]]
        if time.time() - ctx["last"] > 15:
            ctx["last"] = time.time()
            pct = int(float(d.get("percent_done") or 0) * 100)
            w(f"{_now()} NOTICE: {stats['bytes']} B / {stats['totalBytes']} B, {pct}%, {int(stats['speed'])} B/s, ETA {stats.get('eta') or 0}s")
        return
    if mt == "verbose_status":
        act, item = d.get("action"), d.get("item", "")
        if item.endswith("/") or not item:
            return
        if act in ("new", "modified", "changed"):
            if ctx["dry"]:
                w(f"{_now()} NOTICE: {item}: Skipped copy as --dry-run is set (size {int(d.get('data_size') or 0)})")
            else:
                w(f"{_now()} INFO  : {item}: Copied ({'new' if act == 'new' else 'replaced existing'})")
        return
    if mt == "error":
        e = d.get("error") or {}
        stats["errors"] = int(stats.get("errors") or 0) + 1
        w(f"{_now()} ERROR : restic: {d.get('item', '')}: {e.get('message') if isinstance(e, dict) else e}")
        return
    if mt == "summary":
        stats["bytes"] = int(d.get("data_added") or 0)
        w(f"{_now()} NOTICE: " + t("restic: Snapshot {0}: {1} neu, {2} geändert, {3} unverändert, {4} hinzugefügt.",
                                    (d.get("snapshot_id") or "–")[:8], d.get("files_new", 0), d.get("files_changed", 0),
                                    d.get("files_unmodified", 0), core.human_bytes(int(d.get("data_added") or 0))))
        ctx["snapshot"] = d.get("snapshot_id")
        return
    if mt == "exit_error":
        w(f"{_now()} ERROR : restic: {d.get('message', '')}")


# ---------------------------------------------------------------- Prüflauf und Wiederherstellungs-Test mit restic
def verify(job, w, handle, subset="5%"):
    """restic check mit Stichprobe der Daten."""
    w(t("=== Prüflauf: restic check (liest {0} der gespeicherten Daten) ===", subset))
    cmd = EngineCmd(restic_base(job) + ["check", "--read-data-subset=" + subset], "restic", env=restic_env(job))
    tmp = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
    p = subprocess.Popen(list(cmd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, **cmd.env))
    handle.set(p)
    lines = []
    for line in p.stdout:
        lines.append(line.rstrip())
        w("  " + line.rstrip())
    rc = p.wait()
    with handle._l:
        handle.procs.discard(p)
    tmp.close()
    ok = rc == 0 and not any("error" in x.lower() for x in lines if "no errors were found" not in x.lower())
    res = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "method": "restic", "matched": 0, "missing": 0, "extra": 0, "differ": 0,
           "errors": 0 if ok else 1, "duration": 0, "hash": True, "result": "stopped" if handle.stopped else ("ok" if ok else "error")}
    w(t("=== Prüflauf: Repository in Ordnung. ===") if ok else t("=== Prüflauf: restic meldet Fehler (Code {0}). ===", rc))
    return res


def restore_test(job, w, handle, n=5):
    """Stichproben aus dem letzten Snapshot zurueckholen und mit der Quelle vergleichen."""
    import hashlib
    import random
    src = split(job["source"])[1].rstrip("/")
    res = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "checked": 0, "ok": 0, "bad": 0, "skipped": 0, "bytes": 0, "files": []}
    rc, out = restic_run(job, "ls", "latest", src, timeout=600, json_out=True)
    if rc != 0:
        w(f"ERROR : restic ls: {out.strip()[-300:]}")
        res["result"] = "error"
        return res
    files = []
    for line in out.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "file" and 0 < int(d.get("size") or 0) < 200 * 1024 ** 2:
            files.append(d["path"])
    if not files:
        res["result"] = "empty"
        w(t("=== Wiederherstellungs-Test: Im letzten Snapshot gibt es keine passenden Dateien. ==="))
        return res
    pick = random.sample(files, min(n, len(files)))
    w(t("=== Wiederherstellungs-Test: {0} Dateien aus dem letzten Snapshot zurückholen und vergleichen ===", len(pick)))
    for path in pick:
        if handle.stopped:
            res["result"] = "stopped"
            return res
        p = dump(job, "latest", path)
        h = hashlib.sha256()
        size = 0
        for chunk in iter(lambda: p.stdout.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
        p.wait()
        res["checked"] += 1
        res["bytes"] += size
        try:
            h2 = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h2.update(chunk)
            same = h2.hexdigest() == h.hexdigest()
        except OSError:
            res["skipped"] += 1
            w(f"  ? {path}  " + t("(in der Quelle nicht mehr vorhanden)"))
            continue
        res["ok" if same else "bad"] += 1
        res["files"].append({"path": path, "ok": same})
        w(f"  {'✓' if same else '✗'} {path}")
    res["result"] = "fail" if res["bad"] else "ok"
    return res
