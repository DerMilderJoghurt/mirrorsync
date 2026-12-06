"""Import aus rsync, Syncthing und Duplicati (seit 1.61.0), zusaetzlich zum FreeFileSync-Import.

Alle drei liefern dieselben Vorschlaege wie ffsimport.parse(): {"name", "pairs": [...], "warnings": [...]}. Jeder
Vorschlag hat name, source, dest, ok, direction, no_delete, compare, excludes, min_size, max_size, versioning, ...
und optional schedule (Cron), wenn die Quelle einen Zeitplan kennt.

* rsync: ein Befehl je Zeile, auch ganze crontab-Zeilen (dann wird der Zeitplan uebernommen). --delete = Spiegeln,
  sonst „im Ziel nichts loeschen“. --exclude/--exclude-from (nur Muster), --max-size/--min-size, -c = Pruefsumme.
  user@host:/pfad wird einem SFTP-Speicherort mit diesem Host zugeordnet.
* Syncthing: config.xml. Jeder Ordner wird eine Aufgabe mit seinem Pfad als Quelle; das Ziel traegst du selbst ein.
  Ignorier-Muster aus .stignore lassen sich nicht aus der config.xml lesen (Hinweis).
* Duplicati: Export „Als JSON exportieren“. Quellen, Filter, Ziel-URL (file, ssh, webdav, ftp) und Zeitplan."""
import json
import re
import shlex
import xml.etree.ElementTree as ET

import ffsimport

MAX_BYTES = 2 * 1024 * 1024
CRON_RE = re.compile(r"^\s*((?:@\w+)|(?:[\d*/,\-]+\s+){4}[\d*/,\-A-Za-z]+)\s+(.*)$")
CRON_AT = {"@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *", "@weekly": "0 0 * * 0", "@monthly": "0 0 1 * *"}


class ImportError_(Exception):
    pass


def _base(**kw):
    d = {"name": "", "left": "", "right": "", "source": "", "dest": "", "ok": True, "direction": "mirror", "no_delete": False,
         "track_renames": "off", "versioning": False, "versions_keep": "", "versions_days": "", "compare": "standard",
         "excludes": "", "min_size": "", "max_size": "", "warnings": []}
    d.update(kw)
    return d


def _remote_for_host(host, remotes_info, types=("sftp",)):
    for name, info in remotes_info.items():
        if info and info.get("type") in types and (info.get("host") or "").lower() == host.lower():
            return name
    return None


def _map(path, remotes_info, maps):
    """rsync-/URL-Pfad -> (MirrorSync-Pfad, ok, warnung)."""
    if maps:
        p, ok = ffsimport.map_path(path, maps, list(remotes_info))
        if ok and p != path:
            return p, True, ""
    m = re.match(r"^(?:([^@/]+)@)?([A-Za-z0-9_.\-\[\]]+):(.*)$", path)
    if m and not re.match(r"^[A-Za-z]:[\\/]", path):
        host, rest = m.group(2), m.group(3)
        r = _remote_for_host(host, remotes_info)
        if r:
            return f"{r}:{rest}" if rest.startswith("/") else f"{r}:{rest}", True, ""
        return path, False, f"Kein SFTP-Speicherort für {host}: bitte anlegen oder den Pfad ersetzen."
    if path.startswith("/"):
        return path.rstrip("/") or "/", True, ""
    return path, False, "Pfad nicht erkannt."


def parse_rsync(text, remotes_info, mappings=""):
    maps = ffsimport.parse_mappings(mappings) if mappings else []
    pairs, warn = [], []
    for ln in str(text or "").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or "rsync" not in ln:
            continue
        sched = ""
        m = CRON_RE.match(ln)
        if m and not ln.startswith("rsync"):
            sched = CRON_AT.get(m.group(1), m.group(1))
            ln = m.group(2)
        ln = ln[ln.index("rsync"):]
        ln = re.split(r"\s(?:&&|\|\||;|>>?|2>)\s?", ln)[0]
        try:
            args = shlex.split(ln)[1:]
        except ValueError as e:
            warn.append(f"Zeile nicht lesbar: {e}")
            continue
        opts, pos, excl, pw = [], [], [], []
        i = 0
        while i < len(args):
            a = args[i]
            if a.startswith("--exclude="):
                excl.append(a.split("=", 1)[1])
            elif a == "--exclude" and i + 1 < len(args):
                i += 1
                excl.append(args[i])
            elif a.startswith("--exclude-from") or a.startswith("--filter") or a.startswith("--include"):
                pw.append("Include-/Filter-Dateien werden nicht übernommen: Ausschlüsse bitte in der Aufgabe ergänzen.")
                if "=" not in a and i + 1 < len(args):
                    i += 1
            elif a in ("-e", "--rsh") and i + 1 < len(args):
                i += 1
            elif a.startswith("-"):
                opts.append(a)
            else:
                pos.append(a)
            i += 1
        if len(pos) < 2:
            warn.append(f"Ohne Quelle und Ziel übersprungen: {ln[:120]}")
            continue
        src_raw, dst_raw = pos[-2], pos[-1]
        trailing = src_raw.endswith("/")
        src, ok1, w1 = _map(src_raw.rstrip("/") or "/", remotes_info, maps)
        dst, ok2, w2 = _map(dst_raw.rstrip("/") or "/", remotes_info, maps)
        if not trailing:   # rsync ohne / am Ende kopiert den Ordner selbst in das Ziel
            dst = dst.rstrip("/") + "/" + src_raw.rstrip("/").rsplit("/", 1)[-1].split(":")[-1]
        joined = " ".join(opts)
        delete = "--delete" in joined or "--delete-after" in joined or "--delete-before" in joined or "--mirror" in joined
        cmp_ = "checksum" if re.search(r"(^|\s)-\w*c|--checksum", joined) else ("size" if "--size-only" in joined else "standard")
        mx = re.search(r"--max-size[= ](\S+)", joined)
        mn = re.search(r"--min-size[= ](\S+)", joined)
        backup = "--backup" in joined or re.search(r"(^|\s)-\w*b", joined)
        pw += [x for x in (w1, w2) if x]
        name = src_raw.rstrip("/").rsplit("/", 1)[-1].split(":")[-1] or "rsync"
        p = _base(name=f"rsync {name}", left=src_raw, right=dst_raw, source=src, dest=dst, ok=ok1 and ok2, no_delete=not delete,
                  compare=cmp_, excludes="\n".join(excl), max_size=mx.group(1) if mx else "", min_size=mn.group(1) if mn else "",
                  versioning=bool(backup), warnings=pw, origin="rsync")
        if sched:
            p["schedule"] = sched
        pairs.append(p)
    if not pairs:
        raise ImportError_("Keine rsync-Befehle gefunden. Ein Befehl je Zeile, z. B. rsync -a --delete /quelle/ nas:/ziel/")
    return {"name": "rsync", "pairs": pairs, "warnings": warn}


def parse_syncthing(blob, remotes_info, mappings=""):
    if len(blob) > MAX_BYTES:
        raise ImportError_("Datei zu groß.")
    try:
        root = ET.fromstring(blob)
    except ET.ParseError as e:
        raise ImportError_(f"Keine gültige Syncthing-config.xml (XML-Fehler: {e}).")
    if root.tag != "configuration":
        raise ImportError_("Keine Syncthing-config.xml.")
    maps = ffsimport.parse_mappings(mappings) if mappings else []
    devices = {d.get("id"): d.get("name") or d.get("id", "")[:7] for d in root.findall("device")}
    pairs = []
    for f in root.findall("folder"):
        path = f.get("path") or ""
        label = f.get("label") or f.get("id") or "Syncthing"
        src, ok, w = _map(path.rstrip("/"), remotes_info, maps) if maps or path.startswith("/") else (path, False, "Windows-Pfad: bitte ersetzen.")
        typ = f.get("type") or "sendreceive"
        peers = [devices.get(d.get("id"), "") for d in f.findall("device") if d.get("id") in devices]
        pw = [x for x in (w,) if x]
        pw.append("Ziel fehlt: Syncthing gleicht zwischen Geräten ab. Bitte einen Speicherort als Ziel eintragen.")
        if typ in ("sendreceive",):
            pw.append("Syncthing-Ordner „Senden und Empfangen“: als Spiegeln übernommen; für beidseitig „Zwei-Wege-Sync“ wählen.")
        ver = f.find("versioning")
        vtype = ver.get("type") if ver is not None else ""
        keep, days = "", ""
        if ver is not None:
            for p in ver.findall("param"):
                if p.get("key") == "keep":
                    keep = p.get("val") or ""
                if p.get("key") in ("cleanoutDays", "maxAge"):
                    try:
                        v = int(p.get("val") or 0)
                        days = str(v // 86400 if p.get("key") == "maxAge" else v) if v else ""
                    except ValueError:
                        pass
        pairs.append(_base(name=label, left=path, right=", ".join(x for x in peers if x), source=src, dest="", ok=False,
                           versioning=bool(vtype), versions_keep=keep, versions_days=days, warnings=pw, origin="Syncthing",
                           excludes=""))
    if not pairs:
        raise ImportError_("In der config.xml stehen keine Ordner.")
    return {"name": "Syncthing", "pairs": pairs, "warnings": ["Ignorier-Muster (.stignore) liegen im Ordner selbst und werden nicht übernommen."]}


def _dup_schedule(sch):
    """Duplicati: Repeat (1D, 1W, 12h …) und Time -> Cron."""
    if not isinstance(sch, dict):
        return ""
    rep = str(sch.get("Repeat") or "").strip().upper()
    tm = str(sch.get("Time") or "")
    m = re.search(r"T(\d{2}):(\d{2})", tm)
    hh, mm = (int(m.group(1)), int(m.group(2))) if m else (3, 0)
    if tm.endswith("Z"):
        pass   # UTC: Duplicati speichert so; MirrorSync rechnet in seiner Zeitzone (Hinweis kommt unten)
    days = sch.get("AllowedDays") or []
    dow = ",".join(str(["sun", "mon", "tue", "wed", "thu", "fri", "sat"].index(d.lower()[:3])) for d in days
                   if isinstance(d, str) and d.lower()[:3] in ("sun", "mon", "tue", "wed", "thu", "fri", "sat")) or "*"
    if rep.endswith("D") and rep[:-1] in ("", "1"):
        return f"{mm} {hh} * * {dow}"
    if rep.endswith("W"):
        return f"{mm} {hh} * * {dow if dow != '*' else '0'}"
    if rep.endswith("H") and rep[:-1].isdigit():
        n = int(rep[:-1])
        return f"{mm} */{n} * * *" if n > 1 else f"{mm} * * * *"
    if rep.endswith("M") and rep[:-1].isdigit():
        return f"*/{int(rep[:-1])} * * * *" if int(rep[:-1]) < 60 else f"{mm} {hh} * * *"
    if rep.endswith("D") and rep[:-1].isdigit():
        return f"{mm} {hh} */{int(rep[:-1])} * *"
    return f"{mm} {hh} * * *"


def _dup_target(url, remotes_info):
    u = str(url or "")
    m = re.match(r"^(\w+)://([^/?]*)(/[^?]*)?", u)
    if not m:
        return u, False, "Ziel nicht erkannt."
    scheme, host, path = m.group(1).lower(), m.group(2), (m.group(3) or "/")
    host = host.split("@")[-1].split(":")[0]
    if scheme == "file":
        return (host + path if host else path), True, ""
    types = {"ssh": ("sftp",), "sftp": ("sftp",), "webdav": ("webdav",), "ftp": ("ftp",), "aftp": ("ftp",)}.get(scheme)
    if types:
        r = _remote_for_host(host, remotes_info, types)
        if r:
            return f"{r}:{path}", True, ""
        return u, False, f"Kein Speicherort ({'/'.join(types)}) für {host}: bitte anlegen oder das Ziel ersetzen."
    return u, False, f"Duplicati-Ziel {scheme} bitte als Speicherort anlegen und hier eintragen."


def parse_duplicati(blob, remotes_info, mappings=""):
    if len(blob) > MAX_BYTES:
        raise ImportError_("Datei zu groß.")
    try:
        data = json.loads(blob.decode("utf-8-sig") if isinstance(blob, bytes) else blob)
    except (ValueError, UnicodeDecodeError) as e:
        raise ImportError_(f"Keine gültige Duplicati-Exportdatei (JSON): {e}")
    items = data if isinstance(data, list) else [data]
    maps = ffsimport.parse_mappings(mappings) if mappings else []
    pairs, warn = [], ["Duplicati sichert in eigenen Archivdateien; MirrorSync spiegelt Dateien 1:1. Das Ziel bekommt daher normale Dateien statt Duplicati-Archive."]
    for it in items:
        bk = it.get("Backup") if isinstance(it, dict) else None
        if not isinstance(bk, dict):
            continue
        name = bk.get("Name") or "Duplicati"
        sched = _dup_schedule(it.get("Schedule"))
        dest, okd, wd = _dup_target(bk.get("TargetURL"), remotes_info)
        excl, pw = [], [x for x in (wd,) if x]
        for f in bk.get("Filters") or []:
            expr = str(f.get("Expression") or "")
            if not f.get("Include") and expr:
                expr = expr.strip("[]") if expr.startswith("[") else expr
                excl.append(expr)
            elif f.get("Include"):
                pw.append("Include-Filter werden nicht übernommen.")
        srcs = [s for s in (bk.get("Sources") or []) if isinstance(s, str)]
        if (str(it.get("Schedule", {}).get("Time", "")) if isinstance(it.get("Schedule"), dict) else "").endswith("Z"):
            pw.append("Duplicati speichert die Startzeit in UTC: bitte den Zeitplan prüfen.")
        for n, s in enumerate(srcs, 1):
            src, oks, ws = _map(s.rstrip("/\\") or "/", remotes_info, maps) if (s.startswith("/") or maps) else (s, False, "Windows-Pfad: bitte ersetzen.")
            folder = s.rstrip("/\\").replace("\\", "/").rsplit("/", 1)[-1]
            d = dest.rstrip("/") + ("/" + folder if len(srcs) > 1 and folder else "")
            p = _base(name=name if len(srcs) == 1 else f"{name} ({n})", left=s, right=bk.get("TargetURL", "")[:200], source=src, dest=d,
                      ok=oks and okd, excludes="\n".join(excl), warnings=pw + ([ws] if ws else []), origin="Duplicati",
                      no_delete=True)
            if sched:
                p["schedule"] = sched
            pairs.append(p)
    if not pairs:
        raise ImportError_("Keine Duplicati-Sicherung in der Datei gefunden (Export „Als JSON exportieren“).")
    return {"name": "Duplicati", "pairs": pairs, "warnings": warn}


def detect(blob, filename=""):
    fn = (filename or "").lower()
    head = blob[:400].decode("utf-8", "replace").lstrip("﻿").lstrip()
    if fn.endswith((".ffs_batch", ".ffs_gui")) or "<FreeFileSync" in head:
        return "ffs"
    if head.startswith("<") and "<configuration" in head:
        return "syncthing"
    if head.startswith("{") or head.startswith("["):
        return "duplicati"
    if "rsync" in head:
        return "rsync"
    return ""
