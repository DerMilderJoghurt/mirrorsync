"""Neu in 1.62.0: farbige Tags (Aufgaben und Speicherorte), Notfallblatt als PDF und QR-Code zum Verbinden der App.

* Tags: Farben gelten fuer Aufgaben und Speicherorte gemeinsam (Einstellung tag_colors: {tag in Kleinbuchstaben: Farbname}).
  Ohne eigene Farbe bekommt jeder Tag eine feste Farbe aus seinem Namen, damit gleiche Tags ueberall gleich aussehen.
* Notfallblatt: PDF mit allen Schritten, um ohne MirrorSync an die Daten zu kommen (je Aufgabe und Speicherort:
  wo die Daten liegen, Protokoll, Adresse, Pfad, Zugriff mit Explorer/Finder, SFTP-Programm oder rclone, Hinweise zu
  Verschluesselung (rclone crypt) und restic). Passwoerter stehen nie im Blatt, nur Leerzeilen zum Eintragen von Hand.
* App verbinden: QR-Code mit mirrorsync://connect?url=…[&key=…]. Die Android-App liest ihn mit ihrem Scanner oder
  ueber die Kamera-App (Link). Ein API-Key (nur mit Recht system.api) wird fuer die Benachrichtigungen der App angelegt
  und nur einmal angezeigt."""
import datetime
import hashlib
import io
import re
import urllib.parse

from flask import Response, abort, g, redirect, request, send_file, session
from markupsafe import Markup, escape

core = None

# ---------------------------------------------------------------- Tags und Farben
PALETTE = {"red": "#dc2626", "orange": "#ea580c", "amber": "#ca8a04", "green": "#16a34a", "teal": "#0d9488",
           "blue": "#2563eb", "indigo": "#4f46e5", "purple": "#9333ea", "pink": "#db2777", "grey": "#64748b"}
PALETTE_NAMES = {"red": "Rot", "orange": "Orange", "amber": "Gelb", "green": "Grün", "teal": "Türkis", "blue": "Blau",
                 "indigo": "Indigo", "purple": "Lila", "pink": "Pink", "grey": "Grau"}


def _t(x, *a):
    return core.i18n.t(x, *a)


def tag_colors(s=None):
    raw = (s or core.load_settings()).get("tag_colors") or {}
    return {str(k).lower(): v for k, v in raw.items() if v in PALETTE} if isinstance(raw, dict) else {}


def auto_color(tag):
    keys = list(PALETTE)
    return keys[int(hashlib.md5(str(tag).lower().encode()).hexdigest(), 16) % len(keys)]


def color_of(tag, colors=None):
    colors = tag_colors() if colors is None else colors
    return colors.get(str(tag).lower()) or auto_color(tag)


def tag_style(tag):
    return f"--tc:{PALETTE[color_of(tag)]}"


def tag_html(tag, href=None):
    style = tag_style(tag)
    if href:
        return Markup(f'<a class="jtag" href="{escape(href)}" style="{style}">#{escape(tag)}</a>')
    return Markup(f'<span class="jtag" style="{style}">#{escape(tag)}</span>')


def all_tags():
    """Tags der sichtbaren Aufgaben und Speicherorte."""
    seen = {}
    for t in core.all_tags(core.load_jobs()):
        seen.setdefault(t.lower(), t)
    for name, tags in core.remote_tags_map().items():
        if not core.has_request_context() or g.access.remote_ok(name):
            for t in tags:
                seen.setdefault(t.lower(), t)
    return sorted(seen.values(), key=str.lower)


def tag_overview():
    """[{tag, color, auto, hex, jobs, remotes}] fuer die Einstellungsseite und die API."""
    colors = tag_colors()
    jobs = core.load_jobs()
    out = {}
    for jid, j in jobs.items():
        if core.has_request_context() and not g.access.job_ok(jid, j):
            continue
        for t in core.job_tags(j):
            out.setdefault(t.lower(), {"tag": t, "jobs": [], "remotes": []})["jobs"].append(j.get("name", jid))
    for name, tags in core.remote_tags_map().items():
        if core.has_request_context() and not g.access.remote_ok(name):
            continue
        for t in tags:
            out.setdefault(t.lower(), {"tag": t, "jobs": [], "remotes": []})["remotes"].append(name)
    for k, v in colors.items():   # Farben fuer Tags, die gerade nirgends verwendet werden, bleiben sichtbar
        out.setdefault(k, {"tag": k, "jobs": [], "remotes": []})
    rows = []
    for k, v in sorted(out.items()):
        c = colors.get(k)
        rows.append(dict(v, color=c or auto_color(v["tag"]), auto=not c, hex=PALETTE[c or auto_color(v["tag"])]))
    return rows


def set_tag_colors(changes, by=""):
    """changes: {tag: Farbname | "" (automatisch)}. Liefert Fehlertext oder None."""
    s = core.load_settings()
    colors = tag_colors(s)
    for tag, c in (changes or {}).items():
        tag = str(tag).strip().lstrip("#")[:30].lower()
        if not tag:
            continue
        if c in ("", None, "auto"):
            colors.pop(tag, None)
        elif c in PALETTE:
            colors[tag] = c
        else:
            return _t("Unbekannte Farbe: {0}. Erlaubt: {1} oder auto.", c, ", ".join(PALETTE))
    s["tag_colors"] = colors
    core.save_settings(s)
    core.audit_add("settings", "Tag-Farben geändert", ", ".join(f"#{k}" for k in (changes or {})) or "–", user=by or None)
    return None


# ---------------------------------------------------------------- Notfallblatt
SECRET_RX = re.compile(r"pass|secret|token|key_pem|private|sas_url|account_key|credentials|session|api_key|access_key_id|"
                       r"client_id|refresh|auth|cookie|bearer", re.I)
SHOW_KEYS = ("host", "port", "user", "domain", "url", "vendor", "endpoint", "region", "provider", "location_constraint",
             "remote", "key_file", "tls", "explicit_tls", "shell_type", "path", "drive_type", "root_folder_id", "team_drive")
TYPE_NAMES = {"smb": "SMB (Windows-Freigabe, Samba, NAS)", "sftp": "SFTP (SSH)", "ftp": "FTP", "webdav": "WebDAV",
              "local": "Lokaler Ordner", "s3": "S3-kompatibler Speicher", "b2": "Backblaze B2", "drive": "Google Drive",
              "onedrive": "Microsoft OneDrive", "dropbox": "Dropbox", "pcloud": "pCloud", "box": "Box", "mega": "MEGA",
              "crypt": "rclone crypt (verschlüsselt)", "azureblob": "Azure Blob Storage", "swift": "OpenStack Swift",
              "gcs": "Google Cloud Storage", "seafile": "Seafile", "nextcloud": "Nextcloud", "alias": "Alias", "union": "Union"}
OAUTH_SITES = {"drive": "https://drive.google.com", "onedrive": "https://onedrive.live.com", "dropbox": "https://www.dropbox.com",
               "pcloud": "https://my.pcloud.com", "box": "https://app.box.com", "mega": "https://mega.nz"}


def _secret_keys(cfg):
    typ = cfg.get("type", "")
    try:
        prov = next((p for p in core.providers() if p["name"] == typ), {"options": []})
        known = {o["Name"] for o in prov["options"] if o.get("IsPassword")}
    except Exception:  # noqa: BLE001
        known = set()
    return {k for k in cfg if k in known or (SECRET_RX.search(k) and k not in ("key_file", "url", "user", "host"))} | {"token"}


def _split(path):
    path = (path or "").strip()
    if not path or path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", path) or ":" not in path:
        return "", path
    r, p = path.split(":", 1)
    return r, p


def _q(s):
    """Fuer Befehlszeilen: in Anfuehrungszeichen, wenn noetig."""
    s = str(s)
    return f'"{s}"' if re.search(r"[\s&|<>()'^]", s) or not s else s


def access_lines(cfg, path):
    """Wie man ohne rclone an einen Pfad dieses Speicherorts kommt: [(Bezeichnung, Wert)]."""
    typ = cfg.get("type", "")
    host, user = cfg.get("host", ""), cfg.get("user", "")
    p = path.lstrip("/")
    out = []
    if typ == "smb":
        port = cfg.get("port") or ""
        hp = host + (f":{port}" if port and str(port) != "445" else "")
        dom = cfg.get("domain") or ""
        out.append((_t("Windows-Explorer"), "\\\\" + host + ("\\" + p.replace("/", "\\") if p else "")))
        out.append((_t("macOS Finder"), _t("Gehe zu → Mit Server verbinden: {0}", f"smb://{hp}/{p}")))
        out.append((_t("Linux"), f"smb://{hp}/{p}"))
        if user:
            out.append((_t("Benutzer"), (dom + "\\" + user) if dom and dom.upper() != "WORKGROUP" else user))
        out.append((_t("Hinweis"), _t("Der erste Ordner im Pfad ist der Name der Freigabe.")))
    elif typ == "sftp":
        port = str(cfg.get("port") or 22)
        out.append((_t("Adresse"), f"sftp://{user + '@' if user else ''}{host}{':' + port if port != '22' else ''}/{p}"))
        out.append((_t("Programm"), _t("WinSCP, FileZilla oder Cyberduck: Protokoll SFTP, Server {0}, Port {1}, Benutzer {2}", host, port, user or "–")))
        out.append((_t("Terminal"), f"sftp -P {port} {user + '@' if user else ''}{host}"))
        if cfg.get("key_file") or cfg.get("key_pem"):
            out.append((_t("Anmeldung"), _t("mit SSH-Schlüssel ({0})", cfg.get("key_file") or _t("Schlüssel in der rclone-Konfiguration"))))
    elif typ == "ftp":
        port = str(cfg.get("port") or 21)
        out.append((_t("Adresse"), f"ftp://{user + '@' if user else ''}{host}{':' + port if port != '21' else ''}/{p}"))
        out.append((_t("Programm"), _t("FileZilla oder WinSCP: Protokoll FTP{0}, Server {1}, Port {2}", " (TLS)" if str(cfg.get("tls") or cfg.get("explicit_tls")).lower() == "true" else "", host, port)))
    elif typ == "webdav":
        url = (cfg.get("url") or "").rstrip("/") + ("/" + p if p else "")
        out.append((_t("Adresse"), url))
        out.append((_t("Windows-Explorer"), _t("Netzlaufwerk verbinden → Ordner: {0}", url)))
        out.append((_t("macOS Finder"), _t("Gehe zu → Mit Server verbinden: {0}", url)))
        if cfg.get("vendor") in ("nextcloud", "owncloud"):
            out.append((_t("Weboberfläche"), _t("Im Browser bei {0} anmelden, Ordner: {1}", cfg["vendor"].capitalize(), "/" + p)))
    elif typ in OAUTH_SITES:
        out.append((_t("Im Browser"), _t("Bei {0} anmelden, Ordner: {1}", OAUTH_SITES[typ], "/" + p)))
    elif typ in ("s3", "b2", "gcs", "azureblob", "swift"):
        bucket, _, rest = p.partition("/")
        out.append((_t("Bucket/Container"), bucket or "–"))
        if rest:
            out.append((_t("Ordner darin"), "/" + rest))
        if cfg.get("endpoint") or cfg.get("provider"):
            out.append((_t("Anbieter"), " · ".join(x for x in (cfg.get("provider"), cfg.get("endpoint"), cfg.get("region")) if x)))
        out.append((_t("Programm"), _t("Weboberfläche des Anbieters oder ein S3-Programm wie Cyberduck oder S3 Browser")))
    elif typ == "local":
        out.append((_t("Ordner"), path))
    return out


def local_lines(path):
    lines = [(_t("Ordner"), path)]
    if getattr(core, "WINDOWS", False):
        lines.append((_t("Hinweis"), _t("Ordner auf diesem Windows-PC, im Explorer direkt zu öffnen.")))
    else:
        lines.append((_t("Hinweis"), _t("Pfad im Container. Auf dem Docker-Host liegt er im Ordner, der in docker-compose.yml dort eingebunden ist (z. B. ./data → /data).")))
    return lines


def rclone_create_cmd(name, cfg):
    """rclone-Befehl, der den Speicherort ohne MirrorSync neu anlegt. Passwoerter als Platzhalter."""
    typ = cfg.get("type", "")
    secret = _secret_keys(cfg)
    parts = ["rclone", "config", "create", name, typ]
    for k, v in cfg.items():
        if k == "type" or k in ("token",) or v in ("", None):
            continue
        if k in secret:
            parts.append(f"{k}=<{_t('PASSWORT') if k in ('pass', 'password') else k.upper()}>")
        elif k in SHOW_KEYS or not SECRET_RX.search(k):
            parts.append(f"{k}={_q(v)}")
    if any(k in secret for k in cfg if k != "token"):
        parts.append("--obscure")
    return " ".join(parts)


def _remote_info(name):
    cfg = core.remote_config(name) or {}
    return cfg


def _blank():
    return "_" * 34


def _kind_text(job):
    eng = core.engines.engine_of(job) if hasattr(core, "engines") else "rclone"
    if core.is_bisync(job):
        return _t("Zwei-Wege-Sync (rclone bisync): beide Seiten haben denselben Stand.")
    if eng == "restic":
        return _t("Sicherung mit Versionen (restic): Das Ziel enthält ein restic-Repository, keine normalen Dateien.")
    if core.is_encrypted(job):
        return _t("Spiegeln, verschlüsselt (rclone crypt): Im Ziel liegen verschlüsselte Dateien.")
    if eng == "rsync":
        return _t("Spiegeln mit rsync: Im Ziel liegt eine 1:1-Kopie der Quelle als normale Dateien und Ordner.")
    return _t("Spiegeln (rclone): Im Ziel liegt eine 1:1-Kopie der Quelle als normale Dateien und Ordner.")


def _last_ok(job):
    for h in reversed(job.get("history") or []):
        if h.get("status") == "ok" and not h.get("dry_run"):
            return h.get("start") or h.get("end") or ""
    return ""


def emergency_pdf(job_ids=None, all_remotes=False, blanks=True):
    """Notfallblatt als PDF. job_ids None = alle sichtbaren Aufgaben."""
    pdf = core.pdfreport
    jobs = core.load_jobs()
    sel = [(jid, j) for jid, j in sorted(jobs.items(), key=lambda kv: kv[1].get("name", "").lower())
           if (job_ids is None or jid in job_ids) and (not core.has_request_context() or g.access.job_ok(jid, j))]
    now = core.datefmt.full(datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    d = pdf.Doc(footer=_t("MirrorSync {0} · Notfallblatt · erstellt am {1}", core.VERSION, now))
    d.title(_t("Notfallblatt: Daten ohne MirrorSync wiederherstellen"))
    d.text(_t("Erstellt am {0} mit MirrorSync {1}. Ausdrucken und zusammen mit den Passwörtern sicher aufbewahren (z. B. im Tresor oder bei einer Vertrauensperson).", now, core.VERSION), color="mut")
    d.text(_t("Dieses Blatt enthält keine Passwörter. Die Leerzeilen sind zum Eintragen von Hand gedacht. Wer das ausgefüllte Blatt hat, kommt an alle Daten."), color="warn", gap=0.6)

    d.heading(_t("So gehst du vor"))
    for i, step in enumerate([
        _t("Unten die Aufgabe suchen, deren Daten du brauchst. Dort steht, wo die Daten liegen (Ziel) und wie sie gespeichert sind."),
        _t("Einfacher Fall (Spiegeln ohne Verschlüsselung): Die Dateien liegen ganz normal im Ziel. Mit Explorer, Finder oder einem SFTP-Programm öffnen und kopieren."),
        _t("Verschlüsselt oder restic: rclone bzw. restic auf einem PC installieren und die Befehle bei der Aufgabe ausführen. Dafür werden die Passwörter gebraucht."),
        _t("Ältere oder gelöschte Dateien: Mit „Papierkorb/Versionen“ liegen frühere Stände im Ordner <Ziel>.versions, sortiert nach Datum und Uhrzeit."),
        _t("Erst auf einen anderen Datenträger zurückkopieren und prüfen, dann das Original ersetzen. Nie direkt im Ziel arbeiten."),
    ], 1):
        d.text(f"{i}. {step}", indent=4, gap=0.15)
    d.heading(_t("Programme"))
    d.rows([(_t("rclone"), _t("https://rclone.org/downloads (Windows: rclone.exe entpacken; Linux/macOS: curl https://rclone.org/install.sh | sudo bash)")),
            (_t("restic"), _t("https://restic.net (nur für Aufgaben vom Typ „Sicherung mit Versionen“)")),
            (_t("SFTP/FTP"), _t("WinSCP (Windows), FileZilla oder Cyberduck (Windows/macOS)")),
            (_t("Konfiguration"), _t("Gibt es den MirrorSync-Ordner config noch, enthält config/rclone.conf alle Speicherorte (Passwörter darin nur verschleiert). Damit geht: rclone --config rclone.conf lsd NAME:"))])

    # Speicherorte, die vorkommen
    used = []
    for jid, j in sel:
        sides = [j.get("source", ""), core.effective_dest(j)] + list(core.extra_dests(j))
        for x in sides:
            r, _ = _split(x)
            if r and r not in used and not r.startswith(core.CRYPT_PREFIX):
                used.append(r)
    if all_remotes:
        for r in core.list_remotes():
            if r["name"] not in used and (not core.has_request_context() or g.access.remote_ok(r["name"])):
                used.append(r["name"])

    # ---- Aufgaben
    d.heading(_t("Aufgaben"), len(sel))
    if not sel:
        d.text(_t("Keine Aufgaben ausgewählt."), color="mut")
    for jid, j in sel:
        d._need(80)
        d.y -= 6
        d.text(j.get("name", jid), "B", 12, "acc", gap=0.2)
        if j.get("caution"):
            d.text("! " + _t("Das ist zu beachten") + ": " + j["caution"], color="warn", gap=0.2)
        dest = core.effective_dest(j)
        rows = [(_t("Art"), _kind_text(j))]
        if j.get("note"):
            rows.append((_t("Notiz"), j["note"]))
        rows += [(_t("Quelle"), j.get("source", "")), (_t("Ziel"), dest)]
        for x in core.extra_dests(j):
            rows.append((_t("Weiteres Ziel"), x))
        lo = _last_ok(j)
        rows.append((_t("Letzter erfolgreicher Lauf"), lo or "–"))
        d.rows(rows, key_w=130)
        r, p = _split(dest)
        eng = core.engines.engine_of(j) if hasattr(core, "engines") else "rclone"
        cmds = []
        target = ("C:\\" if getattr(core, "WINDOWS", False) else "./") + _t("wiederhergestellt")
        if eng == "restic":
            repo = core.engines.restic_repo(j)
            tag = "job-" + re.sub(r"[^A-Za-z0-9_-]", "_", jid)
            d.text(_t("So kommst du an die Daten (restic):"), "B", 10, gap=0.1)
            if blanks:
                d.rows([(_t("restic-Passwort"), _blank())], key_w=130)
            cmds = [f"export RESTIC_REPOSITORY={_q(repo)}", "export RESTIC_PASSWORD='" + _t("PASSWORT") + "'",
                    f"restic snapshots --tag {tag}", f"restic restore latest --tag {tag} --target {_q(target)}",
                    "restic mount /mnt/restic   (" + _t("nur Linux/macOS: alle Stände als Ordner ansehen") + ")"]
            if repo.startswith("rclone:"):
                d.text(_t("Das Repository liegt auf dem Speicherort {0}. Dafür muss rclone eingerichtet sein (siehe Speicherorte unten) und im Pfad liegen. Windows: set statt export.", r), size=9, color="mut", gap=0.1)
        elif core.is_encrypted(j):
            sec = core.crypt_section(j.get("encrypt_remote") or "") or {}
            fn = sec.get("filename_encryption") or j.get("encrypt_names") or "standard"
            dn = sec.get("directory_name_encryption") or ("true" if j.get("encrypt_dirnames", True) else "false")
            d.text(_t("So kommst du an die Daten (verschlüsselt mit rclone crypt):"), "B", 10, gap=0.1)
            d.text(_t("Die Dateien liegen im Ordner {0}/data (frühere Stände in data.versions). Ohne rclone und das Passwort sind sie nicht lesbar.", dest), size=9, gap=0.1)
            if blanks:
                br = [(_t("crypt-Passwort"), _blank())]
                if sec.get("password2"):
                    br.append((_t("Salt (Passwort 2)"), _blank()))
                d.rows(br, key_w=130)
            cmd = f"rclone config create tresor crypt remote={_q(dest)} password=<{_t('PASSWORT')}>"
            if sec.get("password2"):
                cmd += " password2=<SALT>"
            cmd += f" filename_encryption={fn} directory_name_encryption={dn} --obscure"
            cmds = [cmd, "rclone lsd tresor:data", f"rclone copy tresor:data {_q(target)} -P",
                    f"rclone copy tresor:data.versions {_q(target + '-versionen')} -P"]
            if not sec:
                d.text(_t("Hinweis: Die Einstellungen der Verschlüsselung waren nicht lesbar. Üblich sind filename_encryption=standard und directory_name_encryption=true."), size=9, color="warn")
        else:
            d.text(_t("So kommst du an die Daten:"), "B", 10, gap=0.1)
            if r:
                cfg = _remote_info(r)
                acc = access_lines(cfg, p) if cfg else []
                if acc:
                    d.rows(acc, key_w=130)
                cmds = [f"rclone lsd {_q(dest)}", f"rclone copy {_q(dest)} {_q(target)} -P"]
            else:
                d.rows(local_lines(dest), key_w=130)
            if j.get("versioning"):
                d.text(_t("Frühere und gelöschte Dateien: {0}.versions/<Datum_Uhrzeit>/", dest.rstrip("/")), size=9, gap=0.1)
            if core.is_bisync(j):
                d.text(_t("Zwei-Wege-Sync: Quelle und Ziel sind gleich. Konflikte stehen als Dateien mit „konflikt“ im Namen daneben."), size=9, gap=0.1)
        if cmds:
            d.text(_t("Befehle (Terminal bzw. Eingabeaufforderung):"), size=9, color="mut", gap=0.05)
            d.lines(cmds, size=8)
        d.rule()

    # ---- Speicherorte
    d.heading(_t("Speicherorte"), len(used))
    for name in used:
        cfg = _remote_info(name)
        if not cfg:
            continue
        d._need(70)
        d.y -= 4
        typ = cfg.get("type", "")
        d.text(f"{name}  ·  {_t(TYPE_NAMES.get(typ, typ))}", "B", 11, gap=0.2)
        note = core.remote_note(name)
        rows = []
        if note:
            rows.append((_t("Notiz"), note))
        for k in SHOW_KEYS:
            if cfg.get(k) and k not in _secret_keys(cfg):
                rows.append((k, str(cfg[k])))
        sd = core.remote_start(name)
        if sd:
            rows.append((_t("Startverzeichnis"), "/" + sd))
        if blanks:
            for k in sorted(k for k in cfg if k in _secret_keys(cfg) and k != "token" and cfg.get(k)):
                rows.append((_t("Passwort") if k in ("pass", "password") else k, _blank()))
        if typ in OAUTH_SITES and blanks:
            rows.append((_t("Konto (E-Mail)"), _blank()))
        if rows:
            d.rows(rows, key_w=130)
        acc = access_lines(cfg, "")
        if acc:
            d.rows(acc, key_w=130)
        d.text(_t("Mit rclone neu einrichten:"), size=9, color="mut", gap=0.05)
        lines = [rclone_create_cmd(name, cfg)]
        if typ in OAUTH_SITES:
            lines = [f"rclone config create {name} {typ}", "(" + _t("danach im Browser beim Anbieter anmelden") + ")"]
        d.lines(lines, size=8)
        d.rule()
    if blanks:
        d.heading(_t("Eigene Notizen"))
        for _ in range(4):
            d.text("_" * 88, color="mut", gap=0.6)
    return d.build()


def parse_job_ids(raw):
    if raw in (None, "", "all"):
        return None
    if isinstance(raw, str):
        raw = re.split(r"[,\s]+", raw)
    return {str(x).strip() for x in raw if str(x).strip()}


def emergency_filename():
    return "mirrorsync-notfallblatt-" + datetime.date.today().isoformat() + ".pdf"


# ---------------------------------------------------------------- App verbinden (QR-Code)
APP_SCHEME = "mirrorsync://connect"
APP_RELEASES = "https://github.com/DerMilderJoghurt/mirrorsync/releases/latest"


def server_url():
    s = core.load_settings()
    base = (s.get("public_url") or core.os.environ.get("PUBLIC_URL") or "").strip().rstrip("/")
    if not base and core.has_request_context():
        base = request.host_url.rstrip("/")
    return base


def app_link(url, key=""):
    q = {"url": url}
    if key:
        q["key"] = key
    return APP_SCHEME + "?" + urllib.parse.urlencode(q)


def qr_svg(data):
    return core.users.qr_svg(data) if hasattr(core, "users") else _qr(data)


def _qr(data):
    import segno
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="svg", scale=5, border=2, dark="#000", light="#fff", xmldecl=False, svgns=True)
    return buf.getvalue().decode()


def app_key_roles():
    """Rollen, die der Benutzer fuer den App-Key vergeben darf (Standard: Nur lesen)."""
    all_roles = core.role_store.load()
    return {rid: r for rid, r in all_roles.items() if core.within(r)}


def create_app_key(role, by):
    """API-Key fuer die App anlegen. Liefert (token, fehler)."""
    roles = app_key_roles()
    if role not in roles:
        return None, _t("Diese Rolle darfst du nicht vergeben.")
    if "jobs.view" not in (roles[role].get("perms") or []):
        return None, _t("Die Rolle braucht das Recht „Aufgaben ansehen“, sonst kann die App nichts melden.")
    base = _t("Android-App ({0})", by)[:44] + " " + datetime.datetime.now().strftime("%d.%m. %H:%M")
    kid, token, entry = core.api.create_key(base, role, "", [], by, "")
    core.audit_add("api", "API-Key erstellt", base, detail=f"Rolle {roles[role]['name']}, " + "für die App (QR-Code)")
    return token, None


# ---------------------------------------------------------------- Routen
def register(app, core_module):
    global core
    core = core_module
    core.ENDPOINT_PERMS.update({"tags_settings": "jobs.tags", "emergency_page": "jobs.emergency", "emergency_download": "jobs.emergency",
                                "job_emergency": "jobs.emergency", "app_connect": None, "app_connect_qr": None})
    app.jinja_env.globals.update(TAG=tag_html, TAG_STYLE=tag_style, ALL_TAGS=lambda: all_tags() if g.get("user") else [],
                                 REMOTE_TAGS=lambda n: core.remote_tags(n) if n else [],
                                 REMOTE_NOTE=lambda n: core.remote_note(n) if n else "")

    @app.route("/settings/tags", methods=["GET", "POST"])
    def tags_settings():
        msg = err = None
        if request.method == "POST":
            ch = {}
            for k, v in request.form.items():
                if k.startswith("c_"):
                    ch[k[2:]] = v
            if request.form.get("new_tag", "").strip():
                ch[request.form["new_tag"].strip()] = request.form.get("new_color") or "auto"
            err = set_tag_colors(ch, g.user)
            msg = None if err else _t("Tag-Farben gespeichert.")
        return core.render_template("tags_settings.html", rows=tag_overview(), palette=PALETTE, pnames=PALETTE_NAMES,
                                    msg=msg, err=err)

    @app.get("/emergency")
    def emergency_page():
        jobs = sorted(((jid, j) for jid, j in core.load_jobs().items() if g.access.job_ok(jid, j)),
                      key=lambda kv: kv[1].get("name", "").lower())
        rows = [{"id": jid, "name": j.get("name", jid), "dest": core.effective_dest(j), "kind": _kind_text(j),
                 "note": j.get("note", ""), "caution": j.get("caution", ""), "tags": core.job_tags(j)} for jid, j in jobs]
        return core.render_template("emergency.html", rows=rows)

    def _send(job_ids):
        pdf_ = emergency_pdf(job_ids, all_remotes=request.values.get("remotes") in ("1", "on", "true"),
                             blanks=request.values.get("blanks", "1") in ("1", "on", "true"))
        core.audit_add("job", "Notfallblatt erstellt", ", ".join(sorted(job_ids)) if job_ids else _t("alle Aufgaben"))
        return send_file(io.BytesIO(pdf_), mimetype="application/pdf", as_attachment=request.values.get("inline") != "1",
                         download_name=emergency_filename())

    @app.route("/emergency.pdf", methods=["GET", "POST"])
    def emergency_download():
        ids = request.form.getlist("jobs") if request.method == "POST" else request.args.get("jobs")
        ids = parse_job_ids(ids)
        if request.method == "POST" and not ids:
            session["flash"] = _t("Bitte mindestens eine Aufgabe auswählen.")
            return redirect("/emergency")
        return _send(ids)

    @app.get("/job/<job_id>/emergency.pdf")
    def job_emergency(job_id):
        core.load_jobs().get(job_id) or abort(404)
        return _send({job_id})

    @app.route("/account/app", methods=["GET", "POST"])
    def app_connect():
        url = (request.values.get("url") or server_url()).strip().rstrip("/")
        token = err = None
        roles = app_key_roles() if g.access.has("system.api") else {}
        if request.method == "POST" and request.form.get("action") == "key":
            if not g.access.has("system.api"):
                abort(403)
            token, err = create_app_key(request.form.get("role") or "", g.user)
        if url and not re.match(r"^https?://[^\s/]+", url):
            err, url = _t("Adresse ungültig. Beispiel: https://sync.example.com oder http://192.168.1.10:8080"), server_url()
        link = app_link(url, token or "")
        default_role = "viewer" if "viewer" in roles else next(iter(roles), "")
        return core.render_template("app_connect.html", url=url, link=link, qr=Markup(qr_svg(link)), token=token, err=err,
                                    roles=roles, default_role=default_role, releases=APP_RELEASES)

    @app.get("/account/app/qr.svg")
    def app_connect_qr():
        url = (request.args.get("url") or server_url()).strip().rstrip("/")
        if not re.match(r"^https?://[^\s/]+", url):
            abort(400)
        return Response(qr_svg(app_link(url)), mimetype="image/svg+xml")
