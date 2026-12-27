"""MirrorSync: 1:1-Spiegelung (wie FreeFileSync "Spiegeln") mit Web-GUI und Zeitplänen.

Sync-Motor ist rclone (SMB, WebDAV, SFTP/SSH, FTP, S3, lokale Ordner, ...).
"""
import base64
import copy
import datetime
import hashlib
import hmac
import io
import ipaddress
import json
import os
import random
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
import flask
from flask import Flask, abort, g, has_request_context, redirect, request, send_file, session, url_for
from jinja2 import BaseLoader, TemplateNotFound

import winplat
winplat.hide_console_windows()
if winplat.WINDOWS:   # Windows-Version: Daten unter %LOCALAPPDATA%\MirrorSync, sofern nicht anders gesetzt (seit 1.60.0)
    _wc, _wl = winplat.default_dirs()
    os.environ.setdefault("CONFIG_DIR", _wc)
    os.environ.setdefault("LOG_DIR", _wl)
    os.environ.setdefault("TZ", "Europe/Berlin")
import api
import apigui
import mcpserver
import oauth
import envs
import audit
import backup
import bwlimit
import configparser
import db as dbmod
import files as filemgr
import flagguard
import changelog
import help as helpdoc
import mqttbridge
import ical
import sharelinks
import ffsimport
import pdfreport
import geoip
import datefmt
import i18n
import langfiles
import uirules
import monitor
import remote_exec
import wol
import update
import selfupdate
import preview
import window as timewin
import dashboard as dash
import ipguard
import msgtpl
import notify
import passkeys
import roles
import bell
import liveview
import engines
import plus
import digest
import insights
import filetools
import importers
import assist
import jobgroups
import runforecast
import hooks
import bot
import settingsnav
import users
from markupsafe import Markup

from templates import ICONS, TEMPLATES

CONFIG_DIR = os.environ.get("CONFIG_DIR", "/config")
LOG_DIR = os.environ.get("LOG_DIR", "/logs")
PLATFORM = winplat.PLATFORM
WINDOWS = winplat.WINDOWS
RCLONE_CONF = os.path.join(CONFIG_DIR, "rclone.conf")
JOBS_FILE = os.path.join(CONFIG_DIR, "jobs.json")
TZ = os.environ.get("TZ", "Europe/Berlin")
try:
    import zoneinfo
    TZINFO = zoneinfo.ZoneInfo(TZ)
except Exception:  # noqa: BLE001
    TZINFO = datetime.timezone.utc
WEB_USER = os.environ.get("WEB_USER", "admin")
WEB_PASS = os.environ.get("WEB_PASS", "")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION"), encoding="utf-8") as _f:
    VERSION = _f.read().strip()

os.makedirs(CONFIG_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)
winplat.init(CONFIG_DIR)
if not os.path.exists(RCLONE_CONF):
    open(RCLONE_CONF, "a").close()

app = Flask(__name__)
import re  # noqa: E402

TPL_REF = re.compile(r"""(\{%-?\s*(?:extends|include|import|from)\s+)(["'])([^"']+)\2""")


class I18nLoader(BaseLoader):
    """Templates je Sprache: "en::index.html" ist index.html mit englischen Texten."""
    def get_source(self, environment, name):
        lang, sep, base = name.partition("::")
        if not sep:
            lang, base = i18n.SOURCE, name
        if base not in TEMPLATES or not (i18n.valid(lang)):
            raise TemplateNotFound(name)
        src = TEMPLATES[base]
        if lang != i18n.SOURCE:
            src = i18n.translate_source(src, i18n.catalog_for(lang))
        src = uirules.apply(base, src)
        src = TPL_REF.sub(lambda m: f"{m.group(1)}{m.group(2)}{lang}::{m.group(3)}{m.group(2)}", src)
        return src, None, lambda: True


BRIDGE_CTX = ("err", "msg", "preview", "new", "q", "error")


def render_template(template_name, /, **ctx):
    br = g.get("bridge") if has_request_context() else None
    if br is not None:   # Aufruf ueber die API: Ergebnis der Seite festhalten statt HTML auszuwerten
        br["out"].setdefault("pages", []).append(template_name)
        for k in BRIDGE_CTX:
            if ctx.get(k) is not None and k not in br["out"]:
                br["out"][k] = ctx[k]
    if has_request_context() and g.get("central") and ctx.get("err") and not g.get("central_err"):
        g.central_err = ctx["err"]   # Zentrale: Fehler einer vorgemerkten Aenderung erkennen (seit 1.60.0)
    return flask.render_template(f"{i18n.current()}::{template_name}", **ctx)


def _flash_err(text):
    """Fehlermeldung fuer die naechste Seite (GUI) bzw. als Fehler fuer die API."""
    session["flash"] = text
    br = g.get("bridge")
    if br is not None:
        br["out"]["err"] = text
    if g.get("central") and not g.get("central_err"):
        g.central_err = text


LANG_COOKIE = "ms_lang"


def _req_lang():
    """Sprache der aktuellen Anfrage: Benutzerkonto > Auswahl auf der Anmeldeseite (merkt sich der Browser) >
    Sprache des Browsers, wenn das die Vorgabe ist > Systemsprache."""
    if not has_request_context():
        return None
    if g.get("user_lang") and i18n.valid(g.user_lang):
        return g.user_lang
    if not g.get("user"):
        for v in (session.get("lang"), request.cookies.get(LANG_COOKIE)):
            if v and i18n.valid(v):
                return v
        if not request.path.startswith(("/api/", "/mcp")):
            if "browser_lang" not in g:
                g.browser_lang = i18n.from_header(request.headers.get("Accept-Language")) if load_settings().get("language_browser") else None
            return g.browser_lang
    return None


def _account_lang(u):
    """Sprache aus dem Benutzerkonto als feste Sprache: "" = Vorgabe fuer alle (die "wie im Browser" heissen kann)."""
    want = u.get("lang") or ("browser" if load_settings().get("language_browser") else "")
    return i18n.user_choice(want, request.headers.get("Accept-Language"))


def _system_dates():
    s = load_settings()
    return s.get("date_format") or "", s.get("time_format") or ""


def _req_dates():
    """Schreibweise von Datum und Uhrzeit: Benutzerkonto > Vorgabe fuer alle. Leer = passend zur Sprache."""
    if not has_request_context():
        return _system_dates()
    if "date_style" not in g:
        d, t = _system_dates()
        u = (store.load().get(g.user) or {}) if g.get("user") and not g.get("api_key") else {}
        cd, _, ct = request.headers.get("X-MirrorSync-Dates", "").partition("|") if g.get("central") else ("", "", "")
        g.date_style = (cd or u.get("date_format") or d, ct or u.get("time_format") or t)
    return g.date_style


_names_cache = {"at": 0.0, "names": frozenset()}


def _data_names():
    """Alle Namen, die Benutzer vergeben haben. Sie werden nie uebersetzt, auch nicht innerhalb einer Meldung."""
    now = time.monotonic()
    if now - _names_cache["at"] > 5 or not _names_cache["at"]:
        out = set(store.load()) | set(_remotes_snapshot())
        for j in load_jobs().values():
            out.add(j.get("name", ""))
            out.update(j.get("tags") or [])
        for ns in ("group", "apikey"):
            out.update(x.get("name", "") for x in DB.get_map(ns).values() if isinstance(x, dict))
        out.update(x.get("name", "") for x in list(envs.load().values()) + list(group_store.load().values()) if isinstance(x, dict))
        out.update(r.get("name", "") for r in role_store.load().values() if not r.get("builtin"))
        out.discard("")
        _names_cache.update(at=now, names=frozenset(out))
    return _names_cache["names"]


class DataText(str):
    """Text aus Daten: wird bei der Ausgabe nicht uebersetzt (finalize uebersetzt nur echte str)."""


def _as_data(v):
    return DataText(v) if type(v) is str else v


def _as_label(v):
    return DataText(v) if type(v) is str and v in _data_names() else v


i18n.resolver = _req_lang
i18n.data_names = _data_names
i18n.CUSTOM_DIR = os.path.join(CONFIG_DIR, "languages")
i18n.load()
datefmt.resolver, datefmt.system = _req_dates, _system_dates
app.jinja_loader = I18nLoader()
app.jinja_env.finalize = lambda v: i18n.translate(v) if type(v) is str else v
app.jinja_env.globals.update(_=i18n.t, lang_code=i18n.current, LANGS=i18n.languages,
                             bw_unit=lambda: load_settings().get("bw_unit") or "MB/s")
app.jinja_env.filters.update(data=_as_data, label=_as_label, dtshort=datefmt.short, dtdate=datefmt.date, hm=datefmt.hm)
app.jinja_env.globals["DATE_STYLE"] = datefmt.current
app.jinja_env.filters["regex_cmd"] = lambda h: (re.search(r'rclone authorize "[^\n]*', h or "") or [None])[0]
app.jinja_env.globals["VERSION"] = VERSION
app.jinja_env.globals["SELFUPD_OK"] = lambda: selfupdate_possible()
app.jinja_env.globals["PLATFORM"] = winplat.PLATFORM
app.jinja_env.globals["RELEASE_URL"] = f"https://github.com/{update.REPO}/releases/tag/v{VERSION}"
app.jinja_env.globals["UPDATE"] = lambda: update_status() if g.get("user") else None
notify.VERSION = VERSION
users.CURRENT_VERSION = VERSION
app.jinja_env.globals["ICON"] = {k: Markup(v) for k, v in ICONS.items()}
# Hilfe-Tab: passender Abschnitt zur gerade offenen Einstellungsseite
app.jinja_env.globals["HELP_ANCHOR"] = {"/settings": "#notify", "/settings/general": "#general", "/settings/language": "#language", "/settings/access": "#access",
                                        "/settings/security": "#security", "/settings/updates": "#maint", "/settings/restart": "#maint",
                                        "/settings/logs": "#maint", "/settings/monitoring": "#monnet", "/settings/network": "#monnet",
                                        "/settings/api": "#api", "/settings/mcp": "#mcp", "/settings/backup": "#backup", "/users": "#users",
                                        "/roles": "#users", "/groups": "#users", "/account": "#account", "/users/log": "#users",
                                        "/settings/environments": "#envs", "/environments": "#envs", "/settings/windows": "#windows"}
# Einstellungen: Leiste links mit Gruppen und Suchindex (nur erlaubte Seiten)
app.jinja_env.globals["SETTINGS_NAV"] = lambda: settingsnav.nav(request.path, can, g.get("role") == "admin")
app.jinja_env.globals["SETTINGS_INDEX"] = lambda: settingsnav.index(can, g.get("role") == "admin")
app.jinja_env.globals["MAINT"] = lambda: maintenance_state()
app.jinja_env.globals["STATUS"] = {"ok": "OK", "fehler": "Fehler", "laeuft": "läuft",
                                    "gestoppt": "gestoppt", "abgebrochen": "abgebrochen", "freigabe": "Freigabe nötig", "wartet": "wartet"}

_lock = threading.RLock()
_running = {}  # job_id -> subprocess.Popen
_current_run = {}  # job_id -> run_id des laufenden Laufs
_win_started = {}  # job_id -> True, wenn der laufende Lauf innerhalb seines Zeitfensters gestartet wurde
_win_stop = {}     # job_id -> "resume"/"stop": am Fensterende angehalten
scheduler = BackgroundScheduler(timezone=TZ)


# ---------------------------------------------------------------- Speicher
DB = dbmod.DB(os.path.join(CONFIG_DIR, dbmod.DB_NAME))
update.init(DB, VERSION)
try:
    dbmod.migrate(DB, CONFIG_DIR, log=lambda m: print(m, flush=True))
except Exception as _e:   # nichts uebernommen, JSON-Dateien unveraendert -> lieber nicht starten als leer starten
    print(f"FEHLER: Übernahme der alten Daten nach SQLite fehlgeschlagen: {_e}\n"
          "Es wurde nichts verändert. Bitte die genannte Datei in config/ prüfen oder reparieren und neu starten.",
          flush=True)
    raise SystemExit(1)


remote_exec.RCLONE_CONF = RCLONE_CONF


def load_jobs():
    with _lock:
        return DB.get_map("job")


def save_jobs(jobs):
    with _lock:
        DB.put_map("job", jobs)


def update_job(job_id, **fields):
    with _lock:
        jobs = load_jobs()
        if job_id in jobs:
            jobs[job_id].update(fields)
            save_jobs(jobs)


# ---------------------------------------------------------------- rclone
def rclone(*args, timeout=60):
    cmd = ["rclone", "--config", RCLONE_CONF, *args]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        # Bei Erfolg nur stdout (Hinweise auf stderr wuerden sonst Listen verfaelschen)
        return p.returncode, (p.stdout if p.returncode == 0 else p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, f"Zeitüberschreitung nach {timeout}s"


def exclude_list(job):
    """Ausschluesse (eine Zeile pro Eintrag) in rclone-Filtermuster umwandeln.

    - "/Ordner/" oder "Ordner/"   -> ganzer Ordner (inkl. Inhalt)
    - voller Quellpfad            -> wird relativ zur Quelle gemacht
    - sonst unveraendert (rclone-Muster wie *.tmp, **/.cache/**)
    """
    src = job.get("source", "").rstrip("/")
    out = []
    for line in (job.get("excludes") or "").splitlines():
        p = line.strip()
        if not p or p.startswith("#"):
            continue
        if src and p.startswith(src + "/"):
            p = p[len(src):]
        if p.endswith("/"):
            p += "**"
        out.append(p)
    return out


GLOB_SPECIAL = re.compile(r"([\\*?\[\]{}])")


def selection_list(job):
    """Auswahl einzelner Dateien/Ordner relativ zur Quelle. Ordner enden mit '/'. Leer = ganze Quelle."""
    out = []
    for line in (job.get("selection") or "").splitlines():
        p = line.strip()
        while p.startswith("./"):
            p = p[2:]
        p = re.sub(r"/{2,}", "/", p).lstrip("/")
        if not p or p.startswith("#") or p == "/" or any(x in ("..", ".") for x in p.rstrip("/").split("/")):
            continue
        if p not in out:
            out.append(p)
    return out


def selection_filters(job):
    """rclone --filter-Regeln: erst Ausschluesse, dann die Auswahl, alles andere ausgeschlossen.
    Damit prueft, kopiert und loescht rclone nur innerhalb der Auswahl."""
    rules = [f"- {p}" for p in exclude_list(job)]
    for p in selection_list(job):
        e = "/" + GLOB_SPECIAL.sub(r"\\\1", p.rstrip("/"))
        rules.append(f"+ {e}/**" if p.endswith("/") else f"+ {e}")
    rules.append("- **")
    return rules


def split_file_source(source):
    """Zeigt die Quelle auf eine Datei, liefert (Elternordner, Dateiname), sonst None."""
    src = source.strip().rstrip("/")
    if not src or src.endswith(":"):
        return None
    rc, out = rclone("lsjson", "--stat", "--no-mimetype", src, timeout=20)
    if rc != 0:
        return None
    try:
        info = json.loads(out or "{}")
    except ValueError:
        return None
    if info.get("IsDir", True):
        return None
    i = src.rfind("/")
    c = src.find(":") if not src.startswith("/") else -1
    if i > c:
        parent = src[:i] or "/"
        if parent.endswith(":"):
            parent += "/"
        return parent, src[i + 1:]
    return src[:c + 1], src[c + 1:]


def source_basename(source):
    """Letzter Ordnername der Quelle, z. B. 'OPNsense' bei 'NAS:backup/OPNsense'. Leer bei Wurzeln."""
    path = source.strip().rstrip("/")
    if ":" in path and not path.startswith("/"):
        path = path.split(":", 1)[1]
    return path.rsplit("/", 1)[-1] if path.strip("/") else ""


def has_selection(job):
    return any(x.strip() and not x.strip().startswith("#") for x in (job.get("selection") or "").splitlines())


def effective_dest(job):
    """Tatsaechliches Ziel. Mit 'Quellordner selbst mitkopieren' wird der Ordnername der Quelle angehaengt
    (wie rsync ohne Schraegstrich am Ende): Ziel/OPNsense/..."""
    dest = job["dest"].strip()
    if not job.get("include_source_dir") or has_selection(job):   # mit Auswahl landen die gewaehlten Eintraege direkt im Ziel
        return dest
    name = source_basename(job["source"])
    if not name:
        return dest
    return dest + name if dest.endswith((":", "/")) else dest + "/" + name



# ---------------------------------------------------------------- Ziel verschluesseln (rclone crypt)
CRYPT_PREFIX = "msenc_"
CRYPT_DATA = "data"          # Unterordner im Ziel: daneben liegt data.versions (Papierkorb), beides verschluesselt
CRYPT_NAMES = ("standard", "obfuscate", "off")


def is_encrypted(job):
    return bool(job.get("encrypt")) and not is_bisync(job)


def crypt_remote_name(job_id):
    return CRYPT_PREFIX + re.sub(r"[^A-Za-z0-9_-]", "", job_id or "")


def data_dest(job):
    """Wohin tatsaechlich gespiegelt wird: das Ziel selbst oder, verschluesselt, der crypt-Speicherort darueber."""
    if is_encrypted(job) and job.get("encrypt_remote"):
        return f"{job['encrypt_remote']}:{CRYPT_DATA}"
    return effective_dest(job)


def crypt_section(name):
    cfg = remote_config(name)
    return cfg if cfg and cfg.get("type") == "crypt" else None


def crypt_password_matches(name, password):
    sec = crypt_section(name) or {}
    if not sec.get("password"):
        return False
    rc, out = rclone("reveal", sec["password"], timeout=15)
    return rc == 0 and out.strip() == password


def crypt_apply(job_id, job, pending):
    """crypt-Speicherort fuer die Aufgabe anlegen bzw. auf das aktuelle Ziel ausrichten. Liefert Fehlertext oder None."""
    if not is_encrypted(job):
        return None
    name = crypt_remote_name(job_id)
    sec = crypt_section(name)
    remote = effective_dest(job)
    if sec is None:
        if not pending.get("password"):
            return i18n.t("Verschlüsselung: bitte ein Passwort angeben.")
        args = ["config", "create", name, "crypt", f"remote={remote}", f"password={pending['password']}",
                f"filename_encryption={job.get('encrypt_names') or 'standard'}",
                f"directory_name_encryption={'true' if job.get('encrypt_dirnames', True) else 'false'}"]
        if pending.get("password2"):
            args.append(f"password2={pending['password2']}")
        rc, out = rclone(*args, "--non-interactive", "--obscure", timeout=30)
        if rc != 0:
            return i18n.t("Verschlüsselung konnte nicht eingerichtet werden: {0}", out[-300:])
        audit_add("remote", "Verschlüsselung eingerichtet", name, detail=remote)
    elif sec.get("remote") != remote:
        rc, out = rclone("config", "update", name, f"remote={remote}", "--non-interactive", timeout=30)
        if rc != 0:
            return i18n.t("Verschlüsselung konnte nicht angepasst werden: {0}", out[-300:])
    job["encrypt_remote"] = name
    return None


def crypt_hidden():
    """crypt-Speicherorte, die zu einer Aufgabe mit eingeschalteter Verschluesselung gehoeren (nicht in Listen zeigen)."""
    try:
        return {j.get("encrypt_remote") for j in load_jobs().values() if is_encrypted(j) and j.get("encrypt_remote")}
    except Exception:  # noqa: BLE001
        return set()

BISYNC_DIR = os.path.join(CONFIG_DIR, "bisync")
BISYNC_CONFLICTS = ("newer", "path1", "path2", "none")
BISYNC_RESET_KEYS = ("source", "dest", "excludes", "direction", "checksum", "compare", "selection", "include_source_dir")


def is_bisync(job):
    return (job or {}).get("direction") == "bisync"


def bisync_workdir(job_id):
    return os.path.join(BISYNC_DIR, re.sub(r"[^A-Za-z0-9_-]", "_", job_id or "x"))


def bisync_max_delete(job):
    try:
        return max(1, min(100, int(job.get("bisync_max_delete") or 50)))
    except (TypeError, ValueError):
        return 50


def bisync_missing_sides(job):
    """Seiten eines Zwei-Wege-Syncs, deren Ordner es (noch) nicht gibt. Der Wurzelordner eines Speicherorts gilt als vorhanden."""
    missing = []
    for side in (job["source"], effective_dest(job)):
        side = side.strip()
        if not side or side.endswith(":"):
            continue
        rc, out = rclone("lsjson", side, "--stat", timeout=30)
        if rc != 0 and any(w in out.lower() for w in ("not found", "doesn't exist", "no such")):
            missing.append(side)
    return missing


def build_bisync_cmd(job, job_id, dry_run, resync=False):
    """Zwei-Wege-Sync: rclone bisync zwischen Seite A (source) und Seite B (dest)."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    conflict = job.get("bisync_conflict") if job.get("bisync_conflict") in BISYNC_CONFLICTS else "newer"
    side_b = effective_dest(job)   # mit "Quellordner selbst mitkopieren": Seite B/<Ordnername>
    cmd = [
        "rclone", "bisync", job["source"], side_b,
        "--config", RCLONE_CONF, "--workdir", bisync_workdir(job_id),
        "--create-empty-src-dirs", "--resilient", "--recover", "--color", "NEVER",
        "--conflict-resolve", conflict, "--conflict-loser", "num", "--conflict-suffix", "konflikt",
        "--max-delete", str(bisync_max_delete(job)),
        "--log-level", "INFO",
        "--stats", "15s", "--stats-one-line", "--stats-log-level", "NOTICE",
    ]
    if resync:
        cmd += ["--resync", "--resync-mode", "newer"]
    if dry_run or job.get("dry_run"):
        cmd.append("--dry-run")
    if job.get("versioning"):
        cmd += ["--backup-dir1", job["source"].rstrip("/") + ".versions/" + stamp,
                "--backup-dir2", side_b.rstrip("/") + ".versions/" + stamp]
    cmd += compare_flags(job, bisync=True)
    cmd += filter_args(job)   # mit Auswahl wird nur sie abgeglichen, auf beiden Seiten bleibt alles andere unberuehrt
    return _cmd_tail(job, cmd)


# Woran eine Aenderung erkannt wird (pro Aufgabe)
COMPARE_MODES = ("standard", "size", "checksum", "tolerant")
COMPARE_WINDOW_MAX = 86400
# Tempo: parallele Uebertragungen/Pruefungen; --fast-list liest Ordner in einem Rutsch (spart viele Abfragen bei S3/Clouds)
SPEEDS = ("gentle", "normal", "fast", "max")
SPEED_FLAGS = {"gentle": ["--transfers", "2", "--checkers", "4"], "normal": [],
               "fast": ["--transfers", "8", "--checkers", "16", "--fast-list"],
               "max": ["--transfers", "16", "--checkers", "32", "--fast-list"]}


def compare_of(job):
    m = (job or {}).get("compare")
    if m in COMPARE_MODES:
        return m
    return "checksum" if (job or {}).get("checksum") else "standard"


def compare_window(job):
    try:
        return max(1, min(COMPARE_WINDOW_MAX, int(str((job or {}).get("compare_window") or "2").strip())))
    except ValueError:
        return 2


def speed_of(job_or_settings, key="speed"):
    v = (job_or_settings or {}).get(key)
    return v if v in SPEEDS else "normal"


def compare_flags(job, bisync=False):
    m = compare_of(job)
    if m == "size":
        return ["--compare", "size"] if bisync else ["--size-only"]
    if m == "checksum":
        return ["--compare", "size,modtime,checksum"] if bisync else ["--checksum"]
    if m == "tolerant":
        return ["--modify-window", f"{compare_window(job)}s"]
    return []


NOSYNC_FILE = ".nosync"


def nosync_on(job):
    """Ordner mit einer Datei .nosync ueberspringen (neue Aufgaben: an; Aufgaben aus aelteren Versionen: aus,
    weil das Suchen nach .nosync die Quelle einmal mehr durchlaeuft)."""
    return bool((job or {}).get("nosync"))


def nosync_patterns(job):
    """Ordner mit .nosync (beim letzten vollen Lauf gefunden) als Ausschlussmuster '/Ordner/**'."""
    if not nosync_on(job):
        return []
    out = []
    for d in job.get("nosync_dirs") or []:
        d = d.strip("/")
        out.append("/" + GLOB_SPECIAL.sub(r"\\\1", d) + "/**" if d else "/**")
    return out


def nosync_scan(job):
    """Quelle nach .nosync-Dateien durchsuchen. Liefert (Liste der Ordner relativ zur Quelle, Fehlertext)."""
    rc, out = rclone("lsf", "-R", "--files-only", "--include", NOSYNC_FILE, job["source"], timeout=3600)
    if rc != 0:
        return None, out[-300:]
    dirs = []
    for line in out.splitlines():
        line = line.strip()
        if line == NOSYNC_FILE or line.endswith("/" + NOSYNC_FILE):
            dirs.append(line[:-len(NOSYNC_FILE)].strip("/"))
    return sorted(set(dirs)), None


def filter_args(job):
    """Filter einer Aufgabe fuer rclone (Sync, Vorabpruefung, Pruefung, Groesse): Auswahl bzw. Ausschluesse, .nosync.
    .nosync wird als Ausschluss uebergeben (nicht --exclude-if-present): so bleibt der Ordner im Ziel unberuehrt."""
    out = []
    ns = nosync_patterns(job)
    if selection_list(job):
        for p in ns:
            out += ["--filter", "- " + p]
        for rule in selection_filters(job):
            out += ["--filter", rule]
    else:
        for pattern in exclude_list(job) + ns:
            out += ["--exclude", pattern]
    for key, flag in (("min_size", "--min-size"), ("max_size", "--max-size")):   # Groessenfilter (seit 1.58.0)
        v = size_flag(job.get(key))
        if v:
            out += [flag, v]
    return out


SIZE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*([KMGTP]?)(?:i?B)?", re.I)
TRACK_RENAMES = ("off", "hash", "modtime")
PRIORITIES = ("high", "normal", "low")
PRIO_ORDER = {"high": 0, "normal": 1, "low": 2}


def _size_match(v):
    v = str(v or "").strip()
    return SIZE_RE.fullmatch(v) if len(v) <= 40 else None   # laenger ist keine Groesse (und haelt die Suche kurz)


def size_flag(v):
    """'4 GB', '4G', '500k', '1.5 MB' -> rclone-Wert wie '4G' (Einheiten zur Basis 1024). Leer/ungueltig -> ''."""
    m = _size_match(v)
    if not m:
        return ""
    num, unit = m.group(1).replace(",", "."), m.group(2).upper()
    if "." in num:   # rclone kann keine Kommazahlen: eine Einheit kleiner rechnen
        units = " KMGTP"
        i = units.index(unit or " ")
        val = float(num)
        while i > 0 and val != int(val):
            val, i = val * 1024, i - 1
        num, unit = str(int(val)), units[i].strip()
    return num + (unit or "B") if unit or num else ""


def _size_bytes(v):
    m = _size_match(v)
    if not m:
        return 0
    return float(m.group(1).replace(",", ".")) * 1024 ** " KMGTP".index(m.group(2).upper() or " ")


MAX_TARGETS = 10


def _tid(seen=()):
    while True:
        t = "t" + secrets.token_hex(3)
        if t not in seen:
            return t


def extra_targets(job, raw=False):
    """Weitere Ziele einer Aufgabe als Liste (seit 1.59.0): [{id, dest, on, incdir, excludes, name}].
    Aeltere Aufgaben (1.58.0) haben nur den Text extra_dests (ein Ziel je Zeile); der wird hier umgewandelt.
    raw=True: auch bei Zwei-Wege-Sync oder Verschluesselung (fuer das Formular)."""
    if not raw and (is_bisync(job) or job.get("encrypt")):
        return []
    lst = job.get("extra_targets")
    out, seen = [], set()
    if isinstance(lst, list):
        for t in lst:
            if not isinstance(t, dict) or not str(t.get("dest") or "").strip():
                continue
            tid = str(t.get("id") or "")
            if not re.fullmatch(r"t[0-9a-f]{6}", tid) or tid in seen:
                tid = _tid(seen)
            seen.add(tid)
            out.append({"id": tid, "dest": str(t["dest"]).strip()[:1000], "on": t.get("on", True) is not False,
                        "incdir": bool(t.get("incdir")), "excludes": str(t.get("excludes") or "").replace("\r\n", "\n").strip()[:4000],
                        "name": str(t.get("name") or "").strip()[:60]})
        return out
    for i, ln in enumerate(str(job.get("extra_dests") or "").splitlines()):
        ln = ln.strip()
        if ln and not ln.startswith("#") and ln not in [x["dest"] for x in out]:
            # Gleiche ID bei jedem Aufruf, damit Status und „nur fehlgeschlagene Ziele“ auch ohne Speichern passen
            tid = "t" + hashlib.sha1(ln.encode("utf-8")).hexdigest()[:6]
            out.append({"id": tid, "dest": ln, "on": True, "incdir": bool(job.get("include_source_dir")), "excludes": "", "name": ""})
    return out


def extra_dests(job):
    """Eingeschaltete weitere Ziele als Pfade (effektiv, also mit „Quellordner selbst mitkopieren“)."""
    return [effective_dest(target_job(job, t)) for t in extra_targets(job) if t["on"]]


def target_job(job, t):
    """Aufgabe so, wie sie fuer ein weiteres Ziel laeuft: anderes Ziel, eigener Haken „Quellordner mitkopieren“,
    eigene Ausschluesse zusaetzlich zu denen der Aufgabe."""
    exc = "\n".join(x for x in ((job.get("excludes") or "").strip(), (t.get("excludes") or "").strip()) if x)
    return dict(job, dest=t["dest"], include_source_dir=bool(t.get("incdir")) and not has_selection(job), excludes=exc,
                extra_targets=[], extra_dests="")


def targets_parallel(job):
    return bool(job.get("dests_parallel"))


def target_label(t):
    return t.get("name") or t.get("dest") or ""


def failed_targets(job):
    """IDs der Ziele ("main" = Hauptziel), die beim letzten Lauf fehlgeschlagen sind."""
    st = job.get("dest_status") or {}
    ids = {"main"} | {t["id"] for t in extra_targets(job) if t["on"]}
    return [k for k, v in st.items() if k in ids and isinstance(v, dict) and v.get("code") not in (0, None)]


def target_status_view(job):
    """Status je Ziel fuer die Uebersicht: [{id, label, dest, ok, code, time, on}]"""
    if is_bisync(job):
        return []
    tg = extra_targets(job)
    if not tg:
        return []
    st = job.get("dest_status") or {}
    rows = [{"id": "main", "label": i18n.t("Hauptziel"), "dest": effective_dest(job), "on": True}]
    rows += [{"id": t["id"], "label": target_label(t), "dest": effective_dest(target_job(job, t)), "on": t["on"]} for t in tg]
    for r in rows:
        x = st.get(r["id"]) or {}
        r.update(code=x.get("code"), time=x.get("time", ""), ok=x.get("code") == 0 if "code" in x else None,
                 skipped=bool(x.get("skipped")))
    return rows


def all_tags(jobs):
    """Alle Tags der Aufgaben, die der Benutzer sieht (fuer Filter und Vorschlaege)."""
    seen = {}
    for jid, j in jobs.items():
        if has_request_context() and not g.access.job_ok(jid, j):
            continue
        for t in job_tags(j):
            seen.setdefault(t.lower(), t)
    return sorted(seen.values(), key=str.lower)


def job_tags(job):
    t = job.get("tags") or []
    if isinstance(t, str):
        t = re.split(r"[,\n;]+", t)
    out = []
    for x in t:
        x = str(x).strip().lstrip("#")[:30]
        if x and x.lower() not in [o.lower() for o in out]:
            out.append(x)
    return out[:20]


def _cmd_tail(job, cmd):
    cmd = cmd + SPEED_FLAGS[speed_of(job)] + plus.heal_flags(job)   # eigene Optionen stehen danach und haben damit Vorrang
    extra = shlex.split(job.get("extra_flags", "") or "")
    if not any(a == "--bwlimit" or a.startswith("--bwlimit=") for a in extra):   # eigene Option hat Vorrang
        tt = bwlimit.timetable(bwlimit.for_job(load_settings(), job))
        if tt:
            cmd += ["--bwlimit", tt]
    return cmd + extra


def build_sync_cmd(job, dry_run, mode="full", max_age=None):
    """mode=full: rclone sync (Spiegel). mode=delta: rclone copy nur kuerzlich geaenderter Dateien, ohne Loeschen.
    Seit 1.61.0 je nach Programm der Aufgabe auch rsync oder restic (engines.py)."""
    eng = engines.engine_of(job)
    if eng == "rsync":
        return engines.rsync_cmd(job, dry_run, mode)
    if eng == "restic":
        return engines.restic_cmd(job, dry_run)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    delta = mode == "delta"
    cmd = [
        "rclone", "copy" if (delta or job.get("no_delete")) else "sync", job["source"], data_dest(job),
        "--config", RCLONE_CONF,
        "--create-empty-src-dirs",
        "--log-level", "INFO",
        "--stats", "15s", "--stats-one-line", "--stats-log-level", "NOTICE",
    ]
    if dry_run or job.get("dry_run"):
        cmd.append("--dry-run")
    if delta:
        cmd += ["--max-age", f"{int(max_age or 3600)}s"]
    if job.get("no_delete"):
        delta = True   # wie copy: kein --max-delete, kein --delete-excluded
    if str(job.get("max_delete", "")).strip() and not delta:
        cmd += ["--max-delete", str(job["max_delete"]).strip()]
    if job.get("versioning"):
        cmd += ["--backup-dir", data_dest(job).rstrip("/") + ".versions/" + stamp]
    cmd += compare_flags(job)
    cmd += filter_args(job)   # mit Auswahl nur die ausgewaehlten Dateien/Ordner; im Ziel bleibt alles andere unberuehrt
    if job.get("delete_excluded") and not delta and not selection_list(job):
        cmd.append("--delete-excluded")
    tr = job.get("track_renames") if job.get("track_renames") in TRACK_RENAMES else "off"
    if tr != "off" and cmd[1] == "sync":
        # Umbenannte/verschobene Dateien im Ziel nur umbenennen statt neu kopieren (seit 1.58.0)
        cmd.append("--track-renames")
        if tr == "modtime":
            cmd += ["--track-renames-strategy", "modtime"]
    return _cmd_tail(job, cmd)


SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")


LOG_DEFAULTS = {"log_keep_runs": "50", "log_keep_days": "30", "log_keep_unit": "d", "trust_proxy": False, "geoip_auto": True, "geoip_days": "30",
                "geoip_mode": "interval", "geoip_time": "03:00", "geoip_dow": "mon",
                "lock_attempts": "5", "lock_minutes": "15", "lock_notify": True, "require_2fa_mode": "off",
                "fail_notify": "", "fail_notify_minutes": "15", "audit_keep_days": "365", "update_check": True, "update_interval": "60", "update_notify": False, "update_notify_channels": [],
                "selfupdate_auto": False, "selfupdate_time": "04:00", "selfupdate_prune": True, "selfupdate_days": [0, 1, 2, 3, 4, 5, 6],
                "startup_update": "check", "startup_update_wait": "120", "env_central_name": "",
                "win_listen_lan": False, "win_port": "8080", "win_open_browser": True, "env_default": "",
                "pw_min_len": "8", "pw_min_upper": "0", "pw_min_lower": "0", "pw_min_digit": "0", "pw_min_special": "0",
                "restart_auto": False, "restart_time": "04:30", "restart_days": [6],
                "max_parallel": "0", "share_max_days": "30", "share_enabled": True, "thumbs": True, "thumbs_max_mb": "20", "save_delete_check": True,
                "ical_days": "14", "monitor_public": False, "volume_limit_gb": "", "volume_warn_pct": "80", "volume_notify": True, "volume_stop": False}
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def load_settings():
    data = dict(notify.DEFAULTS, **LOG_DEFAULTS)
    data.update(json.loads(json.dumps(notify.LIST_DEFAULTS)))
    data.update(json.loads(json.dumps(backup.AUTO_DEFAULTS)))
    data.update(mqttbridge.DEFAULTS)
    data.update(DB.get_map("settings"))
    return data


def save_settings(data):
    DB.put_map("settings", data)


def update_status():
    """Ergebnis der Pruefung auf eine neuere Version (siehe update.py)."""
    s = load_settings()
    return dict(update.status(s.get("update_check", True), s.get("update_interval", "60")),
                notify=bool(s.get("update_notify")), notify_channels=list(s.get("update_notify_channels") or []),
                notified=s.get("update_notified") or "")


_selfupdate_lock = threading.Lock()


def selfupdate_possible():
    """Kann sich MirrorSync selbst aktualisieren? Docker: Socket eingebunden; Windows: Programmordner beschreibbar."""
    if WINDOWS:
        return winplat.available()[0]
    return os.path.exists(selfupdate.SOCK)


def selfupdate_status():
    """Selbst-Update: Socket vorhanden? Welches Image? Letzter Stand. Fuer GUI und API."""
    s = load_settings()
    try:
        _selfupdate_record()
    except Exception as e:  # noqa: BLE001
        print(f"Selbst-Update: {e}", flush=True)
    out = winplat.info() if WINDOWS else selfupdate.info()
    out.update(auto=bool(s.get("selfupdate_auto")), time=s.get("selfupdate_time") or "04:00", days=selfupdate_days(s),
               jobs_running=sorted(_running))
    return out


def run_selfupdate(by, wait=False):
    """Selbst-Update anstossen (Image holen, Hilfs-Container starten). Liefert (status, text).
    status: started | current | busy | error. Laeuft im Hintergrund, ausser wait=True."""
    if WINDOWS:
        if _running:
            return "busy", "Es laufen gerade Aufgaben. Bitte warten, bis sie fertig sind."
        st, text = winplat.start(update.REPO, by, VERSION, _exit_for_update)
        if st == "started":
            audit_add("system", "Update gestartet", f"v{VERSION}", detail=text, user=by)
        elif st == "error":
            audit_add("system", "Update fehlgeschlagen", f"v{VERSION}", detail=text, user=by)
        return st, text
    ok, why = selfupdate.available()
    if not ok:
        return "error", ("Der Docker-Socket ist nicht eingebunden." if why == "socket" else f"Docker nicht erreichbar: {why}")
    if _running:
        return "busy", "Es laufen gerade Aufgaben. Bitte warten, bis sie fertig sind."
    if not _selfupdate_lock.acquire(blocking=False):
        return "busy", "Es läuft schon ein Update."

    def work():
        try:
            _selfupdate_record()   # Ergebnis des vorigen Updates nicht verlieren
            prev = selfupdate.read_state()
            selfupdate.write_state({"state": "pulling", "by": by, "from_version": VERSION,
                                    "started": time.strftime("%Y-%m-%d %H:%M:%S"), "log": ["Neues Image wird geladen."],
                                    "recorded": prev.get("recorded") if prev.get("state") in ("ok", "failed") else True})
            st, text = selfupdate.start(by, VERSION, prune=bool(load_settings().get("selfupdate_prune", True)))
            if st == "current":
                selfupdate.write_state({"state": "current", "by": by, "image": text, "checked": time.strftime("%Y-%m-%d %H:%M:%S"),
                                        "recorded": True})
                print(f"Selbst-Update: {text} ist schon aktuell.", flush=True)
            elif st == "error":
                selfupdate.write_state({"state": "error", "by": by, "error": text, "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
                                        "recorded": True})
                audit_add("system", "Update fehlgeschlagen", f"v{VERSION}", detail=text, user=by)
                print(f"Selbst-Update: {text}", flush=True)
            else:
                audit_add("system", "Update gestartet", f"v{VERSION}", detail=text, user=by)
                print(f"Selbst-Update gestartet ({text}), MirrorSync startet gleich neu.", flush=True)
            return st, text
        except Exception as e:  # noqa: BLE001
            selfupdate.write_state({"state": "error", "by": by, "error": str(e), "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
                                    "recorded": True})
            audit_add("system", "Update fehlgeschlagen", f"v{VERSION}", detail=str(e), user=by)
            return "error", str(e)
        finally:
            _selfupdate_lock.release()

    if wait:
        return work()
    threading.Thread(target=work, daemon=True).start()
    return "started", "Das neue Image wird geladen. Ist es neuer, startet MirrorSync in etwa einer Minute neu."


def _exit_for_update():
    """Windows-Update: laufende rclone-Prozesse beenden und MirrorSync verlassen (das Update-Skript startet neu)."""
    for p in list(_running.values()):
        try:
            p.terminate()
        except Exception:  # noqa: BLE001
            pass
    os._exit(0)


def _selfupdate_record():
    """Ergebnis eines Updates (vom Hilfs-Container in selfupdate.json geschrieben) einmal ins Audit-Log uebernehmen."""
    mod = winplat if WINDOWS else selfupdate
    st = mod.read_state()
    if st.get("state") not in ("ok", "failed") or st.get("recorded"):
        return
    st["recorded"] = True
    mod.write_state(st)
    fr, to = st.get("from_version", ""), st.get("to_version") or VERSION
    if st["state"] == "ok":
        audit_add("system", "Update abgeschlossen", f"v{fr} → v{to}", user=st.get("by"),
                  info={"Image": st.get("image", ""), "Gestartet": st.get("started", ""), "Fertig": st.get("finished", "")})
    else:
        audit_add("system", "Update fehlgeschlagen", f"v{fr} → v{to}", detail=st.get("error", ""), user=st.get("by"),
                  info={"Image": st.get("image", ""), "Ablauf": " | ".join(st.get("log") or [])[-1500:]})


def selfupdate_days(s=None):
    """Wochentage fuer das automatische Selbst-Update (0 = Montag … 6 = Sonntag, seit 1.60.4). Leer/ungueltig = jeden Tag."""
    d = (s or load_settings()).get("selfupdate_days")
    d = sorted({x for x in d if isinstance(x, int) and 0 <= x <= 6}) if isinstance(d, list) else []
    return d or list(range(7))


def _selfupdate_due(s):
    """Automatisches Selbst-Update: einmal am Tag ab der eingestellten Uhrzeit, sobald keine Aufgabe laeuft."""
    if not s.get("selfupdate_auto") or not selfupdate_possible():
        return False
    now = time.strftime("%H:%M")
    if datetime.datetime.now().weekday() not in selfupdate_days(s):
        return False
    return now >= (s.get("selfupdate_time") or "04:00") and s.get("selfupdate_last_auto") != time.strftime("%Y-%m-%d") and not _running


# ---------------------------------------------------------------- Neustart des Containers
_restart_lock = threading.Lock()


def restart_status():
    s = load_settings()
    sock, why = selfupdate.available()
    days = [d for d in (s.get("restart_days") or []) if d in timewin.ALL_DAYS]
    if WINDOWS:
        sock = False
    return {"socket": sock, "policy": selfupdate.restart_policy() if sock else "",
            "method": "windows" if WINDOWS else ("docker" if sock else "exit"), "auto": bool(s.get("restart_auto")),
            "time": s.get("restart_time") or "04:30", "days": days, "days_text": timewin.days_text(days, i18n.translate) if days else "",
            "last": s.get("restart_last") or {}, "jobs_running": sorted(_running)}


def do_restart(by, force=False):
    """MirrorSync neu starten. Mit Docker-Socket startet Docker den Container neu (unabhaengig von der
    Neustart-Regel), sonst beendet sich der Prozess und Docker startet ihn ueber restart: unless-stopped/always neu.
    Liefert (ok, text)."""
    if _running and not force:
        return False, i18n.t("Es laufen gerade Aufgaben ({0}). Warten oder „auch wenn Aufgaben laufen“ wählen.", len(_running))
    if not _restart_lock.acquire(blocking=False):
        return False, "Es läuft schon ein Neustart oder ein Update."
    if not _selfupdate_lock.acquire(blocking=False):
        _restart_lock.release()
        return False, "Es läuft schon ein Neustart oder ein Update."
    sock, _ = selfupdate.available() if not WINDOWS else (False, "")
    s = load_settings()
    s["restart_pending"] = {"by": by, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "method": "windows" if WINDOWS else ("docker" if sock else "exit"),
                            "stopped_jobs": len(_running)}
    save_settings(s)
    audit_add("system", "Neustart ausgelöst", f"v{VERSION}", user=by,
              detail=(i18n.t("über den Docker-Socket") if sock else i18n.t("Prozess beendet sich, Docker startet neu"))
              + (i18n.t(", {0} laufende Aufgaben abgebrochen", len(_running)) if _running else ""))
    for jid in list(_running):
        stop_job(jid)
    if WINDOWS:
        winplat.restart_self(lambda: os._exit(0))
        return True, "MirrorSync startet neu. Die Oberfläche ist gleich wieder erreichbar."
    if sock:
        try:
            selfupdate.restart_self()
            return True, "MirrorSync startet neu. Die Oberfläche ist gleich wieder erreichbar."
        except Exception as e:  # noqa: BLE001 - dann wie ohne Socket
            print(f"Neustart über Docker nicht möglich ({e}), Prozess beendet sich.", flush=True)

    def bye():
        time.sleep(2)
        print("Neustart: MirrorSync beendet sich, Docker startet den Container neu.", flush=True)
        os._exit(1)   # Exit-Code ungleich 0: startet auch bei restart: on-failure neu
    threading.Thread(target=bye, daemon=True).start()
    return True, "MirrorSync beendet sich und wird von Docker neu gestartet (restart: unless-stopped). Die Oberfläche ist gleich wieder erreichbar."


def _restart_record():
    """Nach einem Neustart einmal ins Audit-Log schreiben."""
    s = load_settings()
    p = s.pop("restart_pending", None)
    if not p:
        return
    s["restart_last"] = dict(p, done=time.strftime("%Y-%m-%d %H:%M:%S"))
    save_settings(s)
    audit_add("system", "Neustart abgeschlossen", f"v{VERSION}", user=p.get("by"),
              info={"Ausgelöst": p.get("at", ""), "Wieder da": s["restart_last"]["done"]})


def _restart_due(s):
    if not s.get("restart_auto") or _running:
        return False
    now = datetime.datetime.now()
    days = s.get("restart_days") or []
    return now.weekday() in days and now.strftime("%H:%M") >= (s.get("restart_time") or "04:30") \
        and s.get("restart_last_auto") != now.strftime("%Y-%m-%d")


# ---------------------------------------------------------------- Startpruefung: erst Updates, dann Aufgaben (seit 1.60.0)
STARTUP = {"hold": False, "state": "", "detail": "", "started": "", "finished": ""}
STARTUP_MODES = ("off", "check", "install")


def startup_mode(s=None):
    s = s or load_settings()
    if "startup_update" not in DB.get_map("settings") and not s.get("update_check", True):
        return "off"   # wer die Update-Suche abgeschaltet hat, bekommt sie auch beim Start nicht ungefragt
    m = s.get("startup_update")
    return m if m in STARTUP_MODES else "check"


def _startup_wait(s):
    try:
        return max(30, min(1800, int(str(s.get("startup_update_wait") or "120"))))
    except ValueError:
        return 120


def startup_gate():
    """Beim Programmstart: je nach Einstellung erst nach Updates suchen (und sie installieren), danach die Zeitplaene
    starten. Laeuft im Hintergrund, die Oberflaeche ist sofort erreichbar."""
    s = load_settings()
    mode = startup_mode(s)
    STARTUP.update(started=time.strftime("%Y-%m-%d %H:%M:%S"), state="checking" if mode != "off" else "done")
    try:
        if mode == "off":
            return
        print("Startprüfung: suche nach Updates, Aufgaben starten danach.", flush=True)
        st = update.check()
        if st.get("error"):
            STARTUP.update(detail=["Prüfung fehlgeschlagen: {0}", st["error"]])
            print(f"Startprüfung: {st['error']}", flush=True)
            return
        latest = st.get("latest") or ""
        if not update.newer(latest, VERSION):
            STARTUP.update(detail=["MirrorSync ist aktuell ({0}).", VERSION])
            return
        notify_update(st)
        if mode != "install":
            STARTUP.update(detail=["Neue Version {0} verfügbar.", latest])
            print(f"Startprüfung: neue Version {latest} verfügbar (nur prüfen eingestellt).", flush=True)
            return
        last = s.get("startup_update_last") or {}
        if last.get("version") == latest and time.time() - float(last.get("ts") or 0) < 6 * 3600:
            STARTUP.update(detail=["Update auf {0} wurde vor Kurzem schon versucht, Aufgaben starten ohne Update.", latest])
            print(f"Startprüfung: Update auf {latest} kurz zuvor schon versucht, starte ohne Update.", flush=True)
            return
        if not selfupdate_possible():
            STARTUP.update(detail=["Neue Version {0} verfügbar, selbst installieren geht hier nicht (Docker-Socket fehlt bzw. Image lokal gebaut).", latest])
            return
        s = load_settings()
        s["startup_update_last"] = {"version": latest, "ts": time.time()}
        save_settings(s)
        STARTUP.update(state="installing", detail=["Installiere Version {0} …", latest])
        res, text = run_selfupdate("Programmstart", wait=True)
        print(f"Startprüfung: Update {res}: {text}", flush=True)
        if res != "started":
            STARTUP.update(detail=[text])
            return
        # Gleich wird MirrorSync ersetzt bzw. beendet. Klappt das nicht, nach der Wartezeit trotzdem weitermachen.
        deadline = time.time() + _startup_wait(s) + (selfupdate.HEALTH_WAIT if not WINDOWS else 0)
        while time.time() < deadline:
            time.sleep(5)
        STARTUP.update(detail=["Update wurde nicht abgeschlossen, Aufgaben starten mit Version {0}.", VERSION])
        print("Startprüfung: Update nicht abgeschlossen, Aufgaben starten trotzdem.", flush=True)
    except Exception as e:  # noqa: BLE001
        STARTUP.update(detail=[str(e)[:200]])
        print(f"Startprüfung: {e}", flush=True)
    finally:
        STARTUP.update(hold=False, state="done", finished=time.strftime("%Y-%m-%d %H:%M:%S"))
        schedule_all()


def startup_status():
    s = load_settings()
    d = STARTUP.get("detail") or ""
    return dict(STARTUP, mode=startup_mode(s), wait=_startup_wait(s), hold=bool(STARTUP.get("hold")),
                detail=i18n.t(*d) if isinstance(d, list) and d else str(d))


app.jinja_env.globals["STARTUP"] = lambda: startup_status() if STARTUP.get("hold") else None


def _update_loop():
    """Beim Start (nach kurzer Pause) und danach regelmaessig bei GitHub nach einer neueren Version fragen."""
    time.sleep(30)
    while True:
        try:
            _selfupdate_record()
            s = load_settings()
            if _selfupdate_due(s):
                s["selfupdate_last_auto"] = time.strftime("%Y-%m-%d")
                save_settings(s)
                run_selfupdate("Zeitplan")
            s = load_settings()
            if _restart_due(s):
                s["restart_last_auto"] = time.strftime("%Y-%m-%d")
                save_settings(s)
                do_restart("Zeitplan")
            s = load_settings()
            if s.get("update_check", True) and update.due(s.get("update_interval", "60")):
                st = update.check()
                if st.get("error"):
                    print(f"Update-Prüfung: {st['error']}", flush=True)
                elif update.newer(st.get("latest"), VERSION):
                    print(f"Neue MirrorSync-Version {st['latest']} verfügbar: {st.get('url')}", flush=True)
                    notify_update(st)
        except Exception as e:  # noqa: BLE001
            print(f"Update-Prüfung: {e}", flush=True)
        time.sleep(60)   # der eingestellte Abstand kann bis 5 Minuten herunter gehen


def notify_update(st, force=False):
    """Benachrichtigung 'neue Version verfuegbar', je Version nur einmal (force: trotzdem, z. B. Test)."""
    s = load_settings()
    latest = st.get("latest")
    if latest and update.newer(latest, VERSION) and s.get("bell_update") != latest:
        s["bell_update"] = latest
        save_settings(s)
        bell.add("update_available", i18n.t("⬆️ MirrorSync {0} verfügbar", latest, lang=i18n.default_lang),
                 i18n.t("Installiert ist {0}.", VERSION, lang=i18n.default_lang), link="/settings/updates")
    if not s.get("update_notify") or not update.newer(latest, VERSION) or (s.get("update_notified") == latest and not force):
        return None
    eff = dict(s)
    chans = s.get("update_notify_channels") or []
    if chans:
        for c in notify.CHANNELS:
            eff[f"{c}_enabled"] = c in chans and s.get(f"{c}_enabled")
    ev = notify.event(eff, "update_available", {"neu": latest, "url": st.get("url") or update_status().get("url") or "",
                                                "veroeffentlicht": st.get("published") or ""},
                      status="update", ok=True, job="Update", source=VERSION, dest=latest)
    res = notify.send(eff, ev)
    s = load_settings()
    s["update_notified"] = latest
    save_settings(s)
    return res


def _notify_channel_list():
    st = load_settings()
    return [(c, n, bool(st.get(f"{c}_enabled"))) for c, n in
            (("webhook", "Webhook"), ("smtp", "E-Mail"), ("telegram", "Telegram"), ("apprise", "Apprise"))]


LOG_UNITS = {"d": 1, "w": 7, "m": 30}   # Tage, Wochen, Monate (30 Tage)


def keep_from_ts(value):
    """'YYYY-MM-DD' -> Zeitstempel 00:00 Uhr Ortszeit; leer/ungueltig -> None."""
    try:
        return time.mktime(time.strptime((value or "").strip(), "%Y-%m-%d"))
    except ValueError:
        return None


def keep_limits():
    st = load_settings()
    try:
        v = st.get("log_keep_runs")
        runs = max(0, min(1000, int(v if v not in (None, "") else 50)))   # 0 = unbegrenzt
    except ValueError:
        runs = 50
    try:
        days = max(0, min(3650, int(st.get("log_keep_days") or 0)))
    except ValueError:
        days = 30
    return runs, days


def _run_ts(run_id, start=""):
    try:
        return time.mktime(time.strptime(start, "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError):
        pass
    try:
        return time.mktime(time.strptime(str(run_id)[-15:] if str(run_id).startswith("alt-") else str(run_id)[:15], "%Y%m%d-%H%M%S"))
    except ValueError:
        return None


def purge_logs_before(before_ts, dry=False):
    """Einmalig alle Lauf-Logs loeschen, die vor before_ts gestartet sind (laufende bleiben).
    Gibt (Anzahl Laeufe, Anzahl Aufgaben) zurueck; dry=True zaehlt nur."""
    total, touched = 0, 0
    with _lock:
        jobs = load_jobs()
        for jid, job in jobs.items():
            cur = _current_run.get(jid)
            old_runs = set()
            d = os.path.join(LOG_DIR, jid)
            files = [fn[:-4] for fn in os.listdir(d) if fn.endswith(".log")] if os.path.isdir(d) else []
            for h in job.get("history", []):
                ts = _run_ts(h.get("run"), h.get("start", ""))
                if ts is not None and ts < before_ts and h.get("run") != cur:
                    old_runs.add(h.get("run"))
            for rid in files:
                ts = _run_ts(rid)
                if ts is not None and ts < before_ts and rid != cur:
                    old_runs.add(rid)
            old_runs.discard(None)
            if not old_runs:
                continue
            total += len(old_runs)
            touched += 1
            if dry:
                continue
            job["history"] = [h for h in job.get("history", []) if h.get("run") not in old_runs]
            for rid in old_runs:
                try:
                    os.remove(run_log_path(jid, rid))
                except OSError:
                    pass
        if not dry and total:
            save_jobs(jobs)
    return total, touched


def run_log_path(job_id, run_id):
    return os.path.join(LOG_DIR, job_id, f"{run_id}.log")


def cleanup_logs(job_id):
    """Alte Lauf-Logs nach Anzahl und Alter loeschen. Der neueste Lauf bleibt immer erhalten."""
    runs, days = keep_limits()
    with _lock:
        jobs = load_jobs()
        job = jobs.get(job_id)
        if not job:
            return
        hist = job.get("history", [])
        cutoff = time.time() - days * 86400 if days else None
        keep = []
        for i, h in enumerate(hist):
            too_old = False
            if cutoff and i > 0:
                try:
                    too_old = time.mktime(time.strptime(h["start"], "%Y-%m-%d %H:%M:%S")) < cutoff
                except (KeyError, ValueError):
                    pass
            if (not runs or i < runs) and not too_old:
                keep.append(h)
        kept_runs = {h.get("run") for h in keep}
        job["history"] = keep
        save_jobs(jobs)
    d = os.path.join(LOG_DIR, job_id)
    if os.path.isdir(d):
        for fn in os.listdir(d):
            if fn.endswith(".log") and fn[:-4] not in kept_runs and fn[:-4] != _current_run.get(job_id):
                try:
                    os.remove(os.path.join(d, fn))
                except OSError:
                    pass


def migrate_logs():
    """Logs aus Version <= 1.4 (eine Datei pro Aufgabe) als Lauf uebernehmen."""
    jobs = load_jobs()
    changed = False
    for job_id, job in jobs.items():
        old = os.path.join(LOG_DIR, f"{job_id}.log")
        if not os.path.isfile(old):
            continue
        run_id = "alt-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(os.path.getmtime(old)))
        os.makedirs(os.path.join(LOG_DIR, job_id), exist_ok=True)
        os.replace(old, run_log_path(job_id, run_id))
        hist = job.get("history", [])
        if hist and not hist[0].get("run"):
            c, d, e = notify.summarize_log(run_log_path(job_id, run_id))
            hist[0].update(run=run_id, copied=c, deleted=d, errors=len(e))
            changed = True
    if changed:
        save_jobs(jobs)


def rule_info(job_id, job, status, duration, dry, log_path=None, mode="full", entry=None):
    """Werte, gegen die Benachrichtigungs-Regeln pruefen (seit 1.61.0)."""
    hist = (load_jobs().get(job_id) or job).get("history") or []
    if entry is None and hist:
        entry = hist[0]
    rest = hist[1:] if entry is not None and hist and hist[0] is entry or (hist and entry and hist[0].get("run") == entry.get("run")) else hist
    bad = ("fehler", "abgebrochen")
    streak = 0
    if status in bad:
        streak = 1
        for h in rest:
            if h.get("status") in bad:
                streak += 1
            else:
                break
    if log_path:
        copied, deleted, errors = notify.summarize_log(log_path)
        errors = len(errors)
    else:
        copied, deleted, errors = (entry or {}).get("copied", 0), (entry or {}).get("deleted", 0), (entry or {}).get("errors", 0)
    groups = [gid for gid, gr in (group_store.load() or {}).items() if job_id in (gr.get("jobs") or [])]
    remotes = sorted({remote_exec.remote_of(d) for d in [job.get("dest", "")] + [t.get("dest", "") for t in extra_targets(job)]} - {""})
    return {"event": "run_ok" if status == "ok" else "run_fail", "status": status, "dry": dry, "mode": mode,
            "restore_only": bool((entry or {}).get("restore_only")), "copied": copied, "deleted": deleted, "errors": errors,
            "bytes": int((entry or {}).get("bytes") or 0), "duration": duration, "streak": streak,
            "recovered": status == "ok" and bool(rest) and rest[0].get("status") in bad,
            "job_id": job_id, "groups": groups, "remotes": remotes}


def send_notifications(job_id, job, status, duration, dry, log_path, by="", mode="full", extra=None, force=False):
    settings = load_settings()
    chans = []
    when, eff = notify.effective(settings, job)
    if not force:
        if when == "never":
            return
        if dry and not notify.dry_allowed(settings, job):   # Testlaeufe melden? global und je Aufgabe (seit 1.61.0)
            return
        if when == "rules":   # Regeln Wenn/Dann/Wohin: erste passende entscheidet (seit 1.61.0)
            act, chans, _r = notify.decide(notify.rules_for(settings, job), rule_info(job_id, job, status, duration, dry, log_path, mode))
            if act != "send":
                if act == "summary":
                    digest.queue(f"{'✅' if status == 'ok' else '❌'} {job.get('name', job_id)}: {i18n.t(_DSTATUS.get(status, status), lang=i18n.default_lang)}")
                return
        elif not notify.should_send(when, status == "ok"):
            return
        if when != "rules" and digest.defer(settings, status, dry) and mode != "verify":   # kommt mit der Morgen-Zusammenfassung
            try:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(i18n.t("Benachrichtigung: kommt mit der Morgen-Zusammenfassung.") + "\n")
            except OSError:
                pass
            return
    ev = notify.build_event(dict(job, dest=effective_dest(job)), status, duration, dry, log_path, settings, by, mode, extra)
    results = notify.send(eff, ev, channels=chans or None) if when == "rules" and not force else notify.send(eff, ev)
    if results:
        with open(log_path, "a", encoding="utf-8") as f:
            for ch, err in results.items():
                f.write(f"Benachrichtigung {ch}: {'gesendet' if err is None else 'FEHLER ' + err}\n")


VERSION_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")


def prune_versions(job):
    """Alte Versionen unter <ziel>.versions/ aufraeumen: hoechstens versions_keep Staende, keine aelter als versions_days.
    Liefert Log-Zeilen."""
    keep = int(job.get("versions_keep") or 0)
    days = int(job.get("versions_days") or 0)
    gfs = bool(job.get("versions_gfs"))   # Aufbewahrung nach Staffel (seit 1.61.0)
    if engines.engine_of(job) == "restic":
        return []   # restic raeumt selbst auf (forget --prune nach dem Lauf)
    if not job.get("versioning") or (not keep and not days and not gfs):
        return []
    base = data_dest(job).rstrip("/") + ".versions"
    rc, out = rclone("lsjson", base, "--dirs-only", timeout=120)
    if rc != 0:
        return [] if "not found" in out.lower() or "doesn't exist" in out.lower() else [i18n.t("Versionen aufräumen: {0} nicht lesbar: {1}", base, out[-300:])]
    try:
        names = sorted(d["Name"] for d in json.loads(out or "[]") if VERSION_DIR_RE.match(d.get("Name", "")))
    except ValueError:
        return []
    drop = set()
    if gfs:
        g_ = plus.gfs_of(job)
        drop.update(set(names) - plus.gfs_keep(names, g_["keep_daily"], g_["keep_weekly"], g_["keep_monthly"], g_["keep_yearly"]))
    elif keep and len(names) > keep:
        drop.update(names[:len(names) - keep])
    if days and not gfs:
        limit = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d_%H%M%S")
        drop.update(n for n in names if n < limit)
    lines = []
    for n in sorted(drop):
        rc, out = rclone("purge", f"{base}/{n}", timeout=600)
        lines.append(i18n.t("Alte Version entfernt: {0}", n) if rc == 0 else i18n.t("Version {0} konnte nicht entfernt werden: {1}", n, out[-300:]))
    if lines:
        lines.append(i18n.t("Versionen: {0} behalten, {1} entfernt.", len(names) - len(drop), len(drop)))
    return lines


# ---------------------------------------------------------------- Lauf: Ablauf in Schritten
class RunHandle:
    """Ein laufender Auftrag. Er kann aus mehreren Schritten bestehen (Wake-on-LAN, Skript, Vorabpruefung, rclone,
    Pruefung, Snapshot); terminate() bricht den gerade laufenden rclone-Schritt ab und verhindert alle weiteren."""

    def __init__(self):
        self.proc = None
        self.procs = set()    # seit 1.59.0: mehrere Ziele gleichzeitig
        self.stopped = False
        self.paused = False   # seit 1.61.0: Pause aus der Live-Grafik bzw. im Akkubetrieb
        self.rcinfo = {}      # pid -> Fernsteuerung (Port, Zugang) fuer die Live-Grafik
        self.job_id = ""
        self._l = threading.Lock()

    def set(self, proc):
        with self._l:
            self.proc = proc
            self.procs.add(proc)
            if self.paused and not self.stopped:
                liveview._suspend(proc, True)
            if self.stopped:
                try:
                    proc.terminate()
                except Exception:  # noqa: BLE001
                    pass

    def terminate(self):
        if self.paused:   # angehaltene Prozesse erst weiterlaufen lassen, sonst kommt das Beenden nie an
            liveview.set_paused(self, False)
        with self._l:
            self.stopped = True
            for p in list(self.procs) + ([self.proc] if self.proc is not None else []):
                try:
                    if p.poll() is None:
                        p.terminate()
                except Exception:  # noqa: BLE001
                    pass

    def run(self, cmd, out):
        """rclone-Schritt starten und warten. out = offene Datei fuer stdout/stderr."""
        if self.stopped:
            return -15
        if engines.is_engine(cmd):   # rsync oder restic (seit 1.61.0)
            return engines.run(self, cmd, out)
        info = None
        if liveview.wants_rc(cmd):
            flags, info = liveview.rc_flags()
            cmd = list(cmd) + flags
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT)
        if info:
            self.rcinfo[proc.pid] = info
        self.set(proc)
        try:
            return proc.wait()
        finally:
            with self._l:
                self.procs.discard(proc)
                self.rcinfo.pop(proc.pid, None)


VERIFY_WHEN = ("off", "always", "daily", "weekly")
VERIFY_METHODS = ("auto", "size", "download")
SNAPSHOT_TYPES = ("off", "zfs", "btrfs", "command")
SPACE_MODES = ("off", "warn", "stop")
NET_ERRORS = re.compile(r"connection refused|connection reset|connection timed out|i/o timeout|no route to host|network is unreachable|"
                        r"host is down|broken pipe|unexpected eof|\bEOF\b|dial tcp|failed to dial|couldn't connect|could not connect|"
                        r"no such host|temporary failure in name resolution|tls handshake timeout|context deadline exceeded|"
                        r"STATUS_NETWORK|STATUS_CONNECTION|connection lost|ssh: handshake failed|operation timed out|"
                        r"503 Service Unavailable|502 Bad Gateway|504 Gateway Time", re.I)


def _int(v, default=0, lo=None, hi=None):
    try:
        n = int(float(str(v).strip().replace(",", ".")))
    except (TypeError, ValueError):
        return default
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def _num(v):
    try:
        return float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def human_bytes(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or u == "TB":
            return (f"{n:.0f} {u}" if u == "B" or n >= 100 else f"{n:.1f} {u}").replace(".", ",")
        n /= 1024
    return f"{n:.1f} PB"


def retry_delays(job):
    """'5, 15, 60' -> [5, 15, 60] (Minuten, hoechstens 10 Versuche)."""
    out = []
    for p in re.split(r"[\s,;]+", str(job.get("retry") or "")):
        if p.strip().isdigit() and 0 < int(p) <= 10080:
            out.append(int(p))
    return out[:10]


def verify_of(job):
    v = (job or {}).get("verify")
    return v if v in VERIFY_WHEN else "off"


def verify_due(job):
    when = verify_of(job)
    if when == "always":
        return True
    if when == "off":
        return False
    last = monitor._ts((job.get("last_verify") or {}).get("at") or "")
    return not last or time.time() - last > (20 * 3600 if when == "daily" else int(6.5 * 86400))


RESTORE_WHEN = ("off", "always", "weekly", "monthly", "schedule")
RESTORE_EVERY = ("daily", "weekly", "monthly", "quarterly", "halfyear", "yearly")
RESTORE_NOTIFY = ("job", "never", "fail", "warn", "always")
RESTORE_DOW = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def restore_sched(job):
    """Eigener Zeitplan des Wiederherstellungs-Tests (seit 1.59.0): dict mit every, time, weekday, monthday, month."""
    every = job.get("restore_every") if job.get("restore_every") in RESTORE_EVERY else "weekly"
    tm = str(job.get("restore_time") or "04:00")
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", tm):
        tm = "04:00"
    md = str(job.get("restore_monthday") or "1")
    md = md if md == "first" or (md.isdigit() and 1 <= int(md) <= 28) else "1"
    return {"every": every, "time": tm, "weekday": _int(job.get("restore_weekday"), 0, 0, 6), "monthday": md,
            "month": _int(job.get("restore_month"), 1, 1, 12)}


def restore_trigger(job):
    """CronTrigger fuer den geplanten Wiederherstellungs-Test oder None."""
    if restore_of(job) != "schedule":
        return None
    c = restore_sched(job)
    h, m = (int(x) for x in c["time"].split(":"))
    kw = {"hour": h, "minute": m}
    dow = RESTORE_DOW[c["weekday"]]
    if c["every"] == "weekly":
        kw["day_of_week"] = dow
    elif c["every"] != "daily":
        kw["day"] = f"1st {dow}" if c["monthday"] == "first" else c["monthday"]
        step = {"monthly": 1, "quarterly": 3, "halfyear": 6, "yearly": 12}[c["every"]]
        if step > 1:
            kw["month"] = ",".join(str(x) for x in sorted({(c["month"] - 1 + k * step) % 12 + 1 for k in range(12 // step)}))
    try:
        return CronTrigger(timezone=TZ, **kw)
    except ValueError:
        return None


def restore_sched_text(job):
    """z. B. 'jeden Montag 04:00' oder 'vierteljährlich am 1., 04:00 (Jan, Apr, Jul, Okt)'"""
    if restore_of(job) != "schedule":
        return ""
    c = restore_sched(job)
    wd = i18n.translate(("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")[c["weekday"]])
    day = i18n.t("am ersten {0}", wd) if c["monthday"] == "first" else i18n.t("am {0}.", c["monthday"])
    if c["every"] == "daily":
        return i18n.t("täglich {0}", c["time"])
    if c["every"] == "weekly":
        return i18n.t("jeden {0}, {1}", wd, c["time"])
    names = {"monthly": "monatlich", "quarterly": "vierteljährlich", "halfyear": "halbjährlich", "yearly": "jährlich"}
    return i18n.translate(names[c["every"]]) + " " + day + ", " + c["time"]


def restore_of(job):
    v = (job or {}).get("restore_test")
    return v if v in RESTORE_WHEN and not is_bisync(job or {}) else "off"


def restore_due(job):
    when = restore_of(job)
    if when == "always":
        return True
    if when in ("off", "schedule"):   # eigener Zeitplan: nicht nach dem Lauf
        return False
    last = monitor._ts((job.get("last_restore") or {}).get("at") or "")
    return not last or time.time() - last > (int(6.5 * 86400) if when == "weekly" else 29 * 86400)


def restore_notify_of(job):
    v = (job or {}).get("restore_notify")
    return v if v in RESTORE_NOTIFY else "job"


def restore_folder(job):
    """Ordner (relativ zum Ziel) fuer den Wiederherstellungs-Test oder '' = zufaellig aus dem ganzen Ziel."""
    if job.get("restore_scope") != "folder":
        return ""
    p = str(job.get("restore_path") or "").strip().strip("/")
    return "" if not p or ".." in p.split("/") else p


def _rjoin(base, path):
    base = (base or "").rstrip("/")
    return (base + path) if base.endswith(":") else f"{base}/{path}"


def _same_file(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                x, y = fa.read(1 << 20), fb.read(1 << 20)
                if x != y:
                    return False
                if not x:
                    return True
    except OSError:
        return False


def _restore_test(job, job_id, w, handle):
    """Wiederherstellungs-Test: zufaellige Dateien aus dem Ziel zurueckholen und Byte fuer Byte mit der Quelle vergleichen."""
    count = _int(job.get("restore_files"), 5, 1, 50)
    if engines.engine_of(job) == "restic":
        return engines.restore_test(dict(job, _id=job_id), w, handle, count)
    max_b = _int(job.get("restore_max_mb"), 100, 1, 10240) * 1024 * 1024
    dst, src = data_dest(job), job["source"]
    t0 = time.time()
    res = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "checked": 0, "ok": 0, "bad": 0, "skipped": 0, "bytes": 0, "files": []}
    folder = restore_folder(job)
    w("")
    if folder:   # seit 1.59.0: nur einen bestimmten Ordner testen
        res["folder"] = folder
        if job.get("restore_folder_all"):
            count = 1000
            w(i18n.t("=== Wiederherstellungs-Test: alle Dateien aus dem Ordner „{0}“ zurückholen und mit der Quelle vergleichen ===", folder))
        else:
            w(i18n.t("=== Wiederherstellungs-Test: bis zu {0} zufällige Dateien aus dem Ordner „{1}“ zurückholen und mit der Quelle vergleichen ===", count, folder))
        dst, src = _rjoin(dst, folder), _rjoin(src, folder)
    else:
        w(i18n.t("=== Wiederherstellungs-Test: bis zu {0} zufällige Dateien aus dem Ziel zurückholen und mit der Quelle vergleichen ===", count))
    work = tempfile.mkdtemp(prefix="restoretest-", dir=os.path.join(LOG_DIR, job_id))
    try:
        lst = os.path.join(work, "list.txt")
        cmd = ["rclone", "lsf", "-R", "--files-only", "--format", "sp", "--separator", "\t", dst, "--config", RCLONE_CONF] + filter_args(job)
        with open(lst, "w", encoding="utf-8") as out:
            rc = handle.run(cmd, out)
        cands = []
        try:
            with open(lst, encoding="utf-8", errors="replace") as f:
                for line in f:
                    size, _, path = line.rstrip("\n").partition("\t")
                    if size.isdigit() and path and int(size) <= max_b and not path.startswith(".") and "/." not in path:
                        cands.append((path, int(size)))
        except OSError:
            pass
        if handle.stopped:
            res["result"] = "stopped"
            return res
        if rc != 0:
            res["result"] = "error"
            w(i18n.t("=== Wiederherstellungs-Test fehlgeschlagen: Das Ziel ließ sich nicht auflisten (Code {0}). ===", rc))
            return res
        if not cands:
            res["result"] = "empty"
            w(i18n.t("=== Wiederherstellungs-Test: Im Ziel gibt es keine passende Datei zum Testen. ==="))
            return res
        for n, (path, size) in enumerate(random.sample(cands, min(count, len(cands)))):
            if handle.stopped:
                res["result"] = "stopped"
                return res
            a, b = os.path.join(work, f"{n}.dst"), os.path.join(work, f"{n}.src")
            with open(os.path.join(work, "copy.log"), "a", encoding="utf-8") as out:
                rc1 = handle.run(["rclone", "copyto", _rjoin(dst, path), a, "--config", RCLONE_CONF], out)
                rc2 = handle.run(["rclone", "copyto", _rjoin(src, path), b, "--config", RCLONE_CONF], out) if rc1 == 0 else 1
            res["checked"] += 1
            if rc1 != 0:
                res["bad"] += 1
                res["files"].append(path)
                w(f"  ✗ {path}  ({i18n.t('ließ sich nicht aus dem Ziel holen')})")
            elif rc2 != 0 or not os.path.exists(b):
                res["skipped"] += 1
                w(f"  – {path}  ({i18n.t('nicht mehr in der Quelle, übersprungen')})")
            elif _same_file(a, b):
                res["ok"] += 1
                res["bytes"] += size
                w(f"  ✓ {path}  ({human_bytes(size)})")
            else:
                res["bad"] += 1
                res["files"].append(path)
                w(f"  ✗ {path}  ({i18n.t('Inhalt weicht von der Quelle ab')})")
            for x in (a, b):
                try:
                    os.remove(x)
                except OSError:
                    pass
    finally:
        shutil.rmtree(work, ignore_errors=True)
    res["duration"] = int(time.time() - t0)
    res["files"] = res["files"][:20]
    if res["bad"]:
        res["result"] = "fail"
        w(i18n.t("=== Wiederherstellungs-Test: {0} von {1} Dateien ließen sich NICHT korrekt wiederherstellen. ===", res["bad"], res["checked"]))
    elif not res["ok"]:
        res["result"] = "empty"
        w(i18n.t("=== Wiederherstellungs-Test: Keine Datei verglichen (alle übersprungen). ==="))
    else:
        res["result"] = "ok"
        w(i18n.t("=== Wiederherstellungs-Test bestanden: {0} Dateien zurückgeholt, Inhalt 1:1 wie in der Quelle. ===", res["ok"]))
    return res


def restore_text(r):
    if not r:
        return ""
    x = r.get("result")
    if x == "ok":
        return i18n.t("Wiederherstellung geprüft ({0} Dateien)", r.get("ok", 0))
    if x == "fail":
        return i18n.t("Wiederherstellung: {0} von {1} Dateien fehlerhaft", r.get("bad", 0), r.get("checked", 0))
    if x == "error":
        return i18n.t("Wiederherstellungs-Test fehlgeschlagen")
    if x == "empty":
        return i18n.t("Wiederherstellungs-Test: nichts zu testen")
    return ""


def _dest_root(job):
    d = effective_dest(job).strip()
    return d.split(":", 1)[0] + ":" if ":" in d and not d.startswith("/") else d


def _wol_probe(job):
    """Pruefung, ob das Ziel erreichbar ist: eigener Host:Port, sonst Host/Port des Speicherorts, sonst rclone."""
    chk = (job.get("wol_check") or "").strip()
    host = port = None
    if chk:
        host, _, port = chk.rpartition(":") if ":" in chk else (chk, "", "22")
    else:
        info = remote_exec.remote_info(remote_exec.remote_of(job.get("dest")))
        if info and info.get("host") and info.get("port"):
            host, port = info["host"], info["port"]
    if host and str(port).isdigit():
        return lambda: wol.tcp_ok(host, int(port)), f"{host}:{port}"
    root = _dest_root(job)
    return (lambda: rclone("lsjson", "--stat", "--max-depth", "0", root, timeout=15)[0] == 0), root


def _wol_wake(job, w, handle):
    """True = von MirrorSync geweckt, False = war schon wach."""
    probe, what = _wol_probe(job)
    if probe():
        w(i18n.t("=== Wake-on-LAN: Ziel {0} ist schon erreichbar. ===", what))
        return False
    mac = wol.clean_mac(job.get("wol_mac"))
    try:
        wol.send(mac, job.get("wol_broadcast") or "255.255.255.255", _int(job.get("wol_port"), 9, 1, 65535))
    except OSError as e:
        w(i18n.t("=== Wake-on-LAN: Senden fehlgeschlagen: {0} ===", e))
        return False
    wait_s = _int(job.get("wol_wait"), 300, 10, 1800)
    w(i18n.t("=== Wake-on-LAN: {0} geweckt, warte bis zu {1} s auf {2} … ===", mac, wait_s, what))
    secs = wol.wait(probe, wait_s, stop=lambda: handle.stopped)
    if secs is None:
        w(i18n.t("=== Wake-on-LAN: {0} nach {1} s nicht erreichbar, der Lauf wird trotzdem versucht. ===", what, wait_s))
    else:
        w(i18n.t("=== Wake-on-LAN: Ziel nach {0} s erreichbar. ===", secs))
        time.sleep(5)   # Dienste (SMB, SSH) kurz hochkommen lassen
    return True


def _wol_sleep(job_id, job, w):
    host = job.get("wol_sleep_host") or (remote_exec.remote_of(job.get("dest"))
                                         if remote_exec.remote_of(job.get("dest")) in remote_exec.ssh_remotes() else "")
    mac = wol.clean_mac(job.get("wol_mac"))
    others = [j.get("name") for jid, j in load_jobs().items() if jid != job_id and jid in _running and wol.clean_mac(j.get("wol_mac")) == mac]
    if others:
        w(i18n.t("=== Wake-on-LAN: Ziel bleibt wach, weil noch {0} läuft. ===", ", ".join(others)))
        return
    if not host:
        w(i18n.t("=== Wake-on-LAN: Schlafenlegen geht nur über einen SFTP-Speicherort (SSH). Bitte unter „Schlafen legen über“ wählen. ==="))
        return
    cmd = (job.get("wol_sleep_cmd") or "systemctl suspend").strip()
    w(i18n.t("=== Wake-on-LAN: Ziel wird schlafen gelegt ({0} auf {1}) ===", cmd, host))
    rc, out = remote_exec.run(host, "nohup sh -c " + shlex.quote("sleep 5; " + cmd) + " >/dev/null 2>&1 &", timeout=60)
    if rc != 0:
        w(i18n.t("=== Wake-on-LAN: Schlafenlegen fehlgeschlagen (Code {0}): {1} ===", rc, out.strip()[-300:]))


def _script(job, job_id, which, w, run_id, status=""):
    cmd = (job.get(f"script_{which}") or "").strip()
    host = job.get("script_host") or ""
    where = i18n.t("auf {0} (SSH)", host) if host else i18n.t("im Container")
    w(i18n.t("=== Skript vor dem Lauf ({0}) ===", where) if which == "pre" else i18n.t("=== Skript nach dem Lauf ({0}) ===", where))
    env = {"MS_JOB_ID": job_id, "MS_JOB_NAME": job.get("name", ""), "MS_SOURCE": job.get("source", ""),
           "MS_DEST": effective_dest(job), "MS_RUN_ID": run_id, "MS_STATUS": status}
    rc, out = remote_exec.run(host, cmd, timeout=_int(job.get("script_timeout"), 600, 5, 86400), env=env)
    for line in out.splitlines()[-200:]:
        w("  " + line)
    w(i18n.t("=== Skript beendet, Code {0} ===", rc))
    return rc == 0


def snapshot_name(job_id):
    return f"mirrorsync-{job_id}-{datetime.datetime.now():%Y%m%d-%H%M%S}"


def _snapshot(job, job_id, w):
    """Snapshot am Ziel (ZFS, Btrfs oder eigener Befehl), danach alte MirrorSync-Snapshots aufraeumen. Liefert Name oder None."""
    typ = job.get("snapshot")
    host = job.get("snapshot_host") or ""
    target = (job.get("snapshot_target") or "").strip()
    sudo = "sudo -n " if job.get("snapshot_sudo") else ""
    name = snapshot_name(job_id)
    q = shlex.quote
    if typ == "zfs":
        cmd = f"{sudo}zfs snapshot {q(target + '@' + name)}"
    elif typ == "btrfs":
        sdir = (job.get("snapshot_dir") or "").rstrip("/")
        cmd = f"{sudo}btrfs subvolume snapshot -r {q(target)} {q(sdir + '/' + name)}"
    else:
        cmd = msgtpl.render(job.get("snapshot_cmd") or "", {"name": name, "job": job.get("name", ""), "job_id": job_id,
                                                           "date": time.strftime("%Y-%m-%d_%H%M%S"), "dest": effective_dest(job)})
    w(i18n.t("=== Snapshot am Ziel: {0} ===", name))
    rc, out = remote_exec.run(host, cmd, timeout=600)
    for line in out.strip().splitlines()[-20:]:
        w("  " + line)
    if rc != 0:
        w(i18n.t("=== Snapshot fehlgeschlagen (Code {0}) ===", rc))
        return None
    keep = _int(job.get("snapshot_keep"), 0, 0, 10000)
    if keep and typ in ("zfs", "btrfs"):
        prefix = f"mirrorsync-{job_id}-"
        if typ == "zfs":
            rc, out = remote_exec.run(host, f"{sudo}zfs list -H -t snapshot -o name -s creation -d 1 {q(target)}", timeout=120)
            snaps = [x.split("@", 1)[1] for x in out.split() if "@" in x and x.split("@", 1)[1].startswith(prefix)] if rc == 0 else []
        else:
            rc, out = remote_exec.run(host, f"ls -1 {q(sdir)}", timeout=60)
            snaps = sorted(x for x in out.split() if x.startswith(prefix)) if rc == 0 else []
        for old in snaps[:-keep] if len(snaps) > keep else []:
            dcmd = (f"{sudo}zfs destroy {q(target + '@' + old)}" if typ == "zfs"
                    else f"{sudo}btrfs subvolume delete {q(sdir + '/' + old)}")
            drc, dout = remote_exec.run(host, dcmd, timeout=600)
            w(i18n.t("Alter Snapshot entfernt: {0}", old) if drc == 0 else i18n.t("Snapshot {0} konnte nicht entfernt werden: {1}", old, dout.strip()[-200:]))
    return name


def _parse_dry(path):
    """Ausgabe eines Testlaufs: (geloescht, ersetzt, Bytes zu kopieren, Beispiele geloescht)."""
    deleted = replaced = nbytes = 0
    examples = []
    rx = re.compile(r"(?:NOTICE|INFO)\s*: (.+?): Skipped (copy|delete|move into backup dir|move) as --dry-run is set(?: \(size ([\d.]+)([KMGTPE]?i?)\))?")
    mult = {"": 1, "K": 1024, "Ki": 1024, "M": 1024 ** 2, "Mi": 1024 ** 2, "G": 1024 ** 3, "Gi": 1024 ** 3, "T": 1024 ** 4, "Ti": 1024 ** 4}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = rx.search(line)
                if not m:
                    continue
                kind = m.group(2)
                if kind == "copy":
                    if m.group(3):
                        nbytes += int(float(m.group(3)) * mult.get(m.group(4) or "", 1))
                elif kind == "move":
                    replaced += 1
                else:
                    deleted += 1
                    if len(examples) < 20:
                        examples.append(m.group(1))
    except OSError:
        pass
    return deleted, replaced, nbytes, examples


def _dest_count(job):
    rc, out = rclone("size", "--json", *filter_args(job), data_dest(job), timeout=3600)
    try:
        return int(json.loads(out).get("count") or 0) if rc == 0 else None
    except ValueError:
        return None


def dest_space(job):
    """Freier Speicher am Ziel (rclone about). None, wenn der Speicherort das nicht meldet."""
    for path in (effective_dest(job), _dest_root(job)):
        rc, out = rclone("about", "--json", path, timeout=60)
        if rc == 0:
            try:
                d = json.loads(out)
            except ValueError:
                continue
            if d.get("free") is not None:
                return {"free": int(d["free"]), "total": int(d.get("total") or 0) or None,
                        "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    return None


def _precheck(job, job_id, w, handle, mode, max_age, info):
    """Testlauf vor dem echten Lauf: Loeschwarnung und Speicherplatz. Liefert Code zum Abbrechen oder None."""
    guard = _int(job.get("delete_guard"), 0, 0, 100)
    space = job.get("space_check") if job.get("space_check") in SPACE_MODES and mode == "full" else "off"
    if not guard and space == "off":
        return None
    w(i18n.t("=== Vorabprüfung: Testlauf, um Löschungen und Platzbedarf zu ermitteln … ==="))
    tmp = os.path.join(LOG_DIR, job_id, f".precheck-{uuid.uuid4().hex[:8]}.log")
    try:
        with open(tmp, "w", encoding="utf-8") as out:
            rc = handle.run(build_sync_cmd(job, True, mode, max_age), out)
        if handle.stopped:
            return -15
        if rc != 0:
            w(i18n.t("=== Vorabprüfung nicht möglich (Code {0}), der Lauf startet ohne sie. ===", rc))
            return None
        deleted, replaced, nbytes, examples = _parse_dry(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    w(i18n.t("Vorabprüfung: {0} zu kopieren ({1}), {2} zu löschen, {3} würden ersetzt.", "", human_bytes(nbytes), deleted, replaced).replace(" ()", "").replace(":  ", ": "))
    min_n = _int(job.get("delete_guard_min"), 10, 1, 10 ** 9)
    if guard and deleted >= min_n and not job.get("no_delete"):
        total = _dest_count(job)
        pct = deleted * 100.0 / total if total else 0.0
        w(i18n.t("Löschwarnung: {0} von {1} Dateien im Ziel würden gelöscht ({2} %), Grenze {3} %.", deleted, total if total is not None else "?",
                 f"{pct:.1f}".replace(".", ","), guard))
        if total and pct >= guard:
            info["hold"] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "deleted": deleted, "replaced": replaced, "total": total,
                            "pct": round(pct, 1), "threshold": guard, "examples": examples, "by": info.get("by", "")}
            w(i18n.t("=== Lauf angehalten: Zu viele Löschungen. Nichts wurde verändert. Bitte prüfen und die Aufgabe freigeben. ==="))
            return 3
    elif guard:
        w(i18n.t("Löschwarnung: {0} Löschungen, keine Warnung (ab {1} Dateien und {2} %).", deleted, min_n, guard))
    if space != "off":
        sp = dest_space(job)
        if sp is None:
            w(i18n.t("Speicherplatz am Ziel lässt sich nicht ermitteln (der Speicherort meldet ihn nicht), Prüfung entfällt."))
        else:
            info["space"] = sp
            min_b = int(_num(job.get("space_min_gb")) * 1024 ** 3)
            need = nbytes
            low = need > sp["free"] or (min_b and sp["free"] - need < min_b)
            w(i18n.t("Speicher am Ziel: {0} frei, benötigt etwa {1}, Mindestplatz {2}.", human_bytes(sp["free"]), human_bytes(need),
                     human_bytes(min_b) if min_b else "–"))
            if low:
                info["space_low"] = {"free": sp["free"], "need": need, "min": min_b, "stop": space == "stop"}
                if space == "stop":
                    w(i18n.t("=== Abgebrochen: Am Ziel ist nicht genug Platz. Nichts wurde verändert. ==="))
                    return 4
                w(i18n.t("=== Warnung: Am Ziel wird der Platz knapp. Der Lauf startet trotzdem. ==="))
    return None


def crypt_hashes(job):
    """Kann der Speicher unter dem verschluesselten Ziel Pruefsummen? Nur dann geht rclone cryptcheck."""
    rc, out = rclone("backend", "features", effective_dest(job), timeout=30)
    try:
        return rc == 0 and bool(json.loads(out).get("Hashes"))
    except ValueError:
        return False


def _verify(job, job_id, w, handle):
    """Pruefung nach dem Lauf (rclone check): Sind Quelle und Ziel 1:1 gleich?"""
    if engines.engine_of(job) == "restic":
        return engines.verify(dict(job, _id=job_id), w, handle)
    method = job.get("verify_method") if job.get("verify_method") in VERIFY_METHODS else "auto"
    comb = os.path.join(LOG_DIR, job_id, f".verify-{uuid.uuid4().hex[:8]}.txt")
    tmp = comb + ".log"
    crypt = is_encrypted(job) and method == "auto" and crypt_hashes(job)   # verschluesselt: Pruefsummen ueber cryptcheck
    cmd = ["rclone", "cryptcheck" if crypt else "check", job["source"], data_dest(job), "--config", RCLONE_CONF, "--combined", comb,
           "--log-level", "NOTICE"]
    if method == "download":
        cmd.append("--download")
    elif method == "size":
        cmd.append("--size-only")
    if job.get("no_delete") and not is_bisync(job):
        cmd.append("--one-way")   # ohne Loeschen darf das Ziel mehr enthalten
    cmd += filter_args(job) + ["--checkers", SPEED_FLAGS[speed_of(job)][3] if len(SPEED_FLAGS[speed_of(job)]) > 3 else "8"]
    tt = bwlimit.timetable(bwlimit.for_job(load_settings(), job))
    if tt and method == "download":
        cmd += ["--bwlimit", tt]
    label = {"auto": i18n.t("Prüfsumme, sonst Größe"), "size": i18n.t("nur Größe"), "download": i18n.t("Inhalt Byte für Byte")}[method]
    if crypt:
        label = i18n.t("Prüfsumme durch die Verschlüsselung (cryptcheck)")
    w("")
    w(i18n.t("=== Prüflauf: Ist das Ziel 1:1 wie die Quelle? (Vergleich: {0}) ===", label))
    w("$ " + " ".join(shlex.quote(c) for c in cmd))
    t0 = time.time()
    try:
        with open(tmp, "w", encoding="utf-8") as out:
            rc = handle.run(cmd, out)
        counts = {"=": 0, "+": 0, "-": 0, "*": 0, "!": 0}
        samples = []
        try:
            with open(comb, encoding="utf-8", errors="replace") as f:
                for line in f:
                    k, _, path = line.rstrip("\n").partition(" ")
                    if k in counts:
                        counts[k] += 1
                        if k != "=" and len(samples) < 50:
                            samples.append((k, path))
        except OSError:
            pass
        with open(tmp, encoding="utf-8", errors="replace") as f:
            out_txt = f.read()
    finally:
        for p in (comb, tmp):
            try:
                os.remove(p)
            except OSError:
                pass
    res = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "method": method, "matched": counts["="], "missing": counts["+"],
           "extra": counts["-"], "differ": counts["*"], "errors": counts["!"], "duration": int(time.time() - t0)}
    res["hash"] = "No common hash" not in out_txt and method != "size"
    if handle.stopped:
        res["result"] = "stopped"
        w(i18n.t("=== Prüflauf abgebrochen ==="))
        return res
    names = {"+": i18n.t("fehlt im Ziel"), "-": i18n.t("nur im Ziel"), "*": i18n.t("Inhalt unterschiedlich"), "!": i18n.t("nicht lesbar")}
    for k, path in samples:
        w(f"  {k} {path}  ({names[k]})")
    diff = res["missing"] + res["extra"] + res["differ"] + res["errors"]
    if not res["hash"] and method == "auto":
        w(i18n.t("Hinweis: Quelle und Ziel haben keine gemeinsame Prüfsumme, verglichen wurden Größen. Für einen echten Inhaltsvergleich bei der Aufgabe „Inhalt Byte für Byte“ wählen."))
    if rc != 0 and not diff:
        res["result"] = "error"
        tail = [x for x in out_txt.strip().splitlines() if x.strip()][-3:]
        w(i18n.t("=== Prüflauf fehlgeschlagen (Code {0}) ===", rc))
        for x in tail:
            w("  " + re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (ERROR|NOTICE) ?: ?", "", x))
    elif diff:
        res["result"] = "diff"
        w(i18n.t("=== Prüflauf: Ziel weicht ab. {0} gleich, {1} fehlen im Ziel, {2} nur im Ziel, {3} unterschiedlich, {4} nicht lesbar. ===",
                 res["matched"], res["missing"], res["extra"], res["differ"], res["errors"]))
    else:
        res["result"] = "ok"
        w(i18n.t("=== Prüflauf: Ziel ist 1:1 gleich wie die Quelle ({0} Dateien geprüft). ===", res["matched"]))
    return res


def verify_text(v):
    if not v:
        return ""
    r = v.get("result")
    if r == "ok":
        return i18n.t("1:1 gleich ({0} Dateien geprüft)", v.get("matched", 0))
    if r == "diff":
        return i18n.t("{0} Abweichungen", v.get("missing", 0) + v.get("extra", 0) + v.get("differ", 0) + v.get("errors", 0))
    if r == "error":
        return i18n.t("Prüflauf fehlgeschlagen")
    return ""


def _pipeline(job_id, job, handle, cmd_fn, logf, started, dry, by, run_id, log_path, mode, opts):
    """Alle Schritte eines Laufs nacheinander (im Hintergrund)."""
    info = {"attempt": opts.get("retry_attempt", 0), "by": by, "solo": bool(opts.get("solo"))}
    rc = None

    def w(text):
        try:
            logf.write(text + "\n")
        except (ValueError, OSError):
            pass
    woke = False
    try:
        full = mode == "full"
        if job.get("wol_mac") and mode in ("full", "verify") and wol.clean_mac(job.get("wol_mac")):
            woke = _wol_wake(job, w, handle)
        if handle.stopped:
            rc = -15
        if rc is None and full and not dry and (job.get("script_pre") or "").strip():
            if not _script(job, job_id, "pre", w, run_id) and job.get("script_pre_fail") != "continue":
                w(i18n.t("=== Abgebrochen: Das Skript vor dem Lauf ist fehlgeschlagen. Gespiegelt wurde nichts. ==="))
                rc, info["no_retry"] = 5, True
        if rc is None and nosync_on(job) and mode in ("full", "verify"):
            dirs, err = nosync_scan(job)
            if err is None:
                job = dict(job, nosync_dirs=dirs)
                update_job(job_id, nosync_dirs=dirs)
                if dirs:
                    w(i18n.t("=== .nosync: {0} Ordner werden übersprungen: {1} ===", len(dirs), ", ".join(d or "/" for d in dirs[:10]) + (" …" if len(dirs) > 10 else "")))
            else:
                w(i18n.t("=== .nosync: Suche fehlgeschlagen ({0}), es gelten die Ordner vom letzten Lauf. ===", err.strip()[-200:]))
        if rc is None and mode in ("full", "livesync") and not dry and not is_bisync(job) and not opts.get("guard_ok") \
                and engines.engine_of(job) != "restic" \
                and (not opts.get("targets") or "main" in opts["targets"]):
            rc = _precheck(job, job_id, w, handle, mode, opts.get("max_age"), info)
        if rc is None and mode == "verify" and opts.get("restore_only"):
            r = _restore_test(job, job_id, w, handle)
            if r["result"] != "stopped":
                info["restore"] = r
            rc = -15 if r["result"] == "stopped" else (1 if r["result"] in ("fail", "error") else 0)
            info["no_retry"] = True
        elif rc is None and mode == "verify":
            v = _verify(job, job_id, w, handle)
            info["verify"] = v
            rc = -15 if v["result"] == "stopped" else (0 if v["result"] == "ok" else 1)
            info["no_retry"] = True
        elif rc is None:
            only = [x for x in (opts.get("targets") or []) if x]
            do_main = not only or "main" in only
            tg = [t for t in extra_targets(job) if t["on"] and (not only or t["id"] in only)] \
                if cmd_fn and not is_bisync(job) and engines.engine_of(job) != "restic" else []
            if do_main:
                try:
                    cmd = cmd_fn(job)
                except ValueError as e:   # rsync/restic kann diese Aufgabe nicht ausfuehren (seit 1.61.0)
                    cmd = None
                    w(i18n.t("=== Abgebrochen: {0} ===", str(e)))
                    rc, info["no_retry"] = 1, True
                if cmd is not None:
                    eng = engines.engine_of(job)
                    if eng != "rclone":
                        w(i18n.t("=== Programm: {0} ===", eng))
                    w("$ " + " ".join(shlex.quote(c) for c in cmd) + "\n")
                    rc = handle.run(cmd, logf)
                if rc == 0 and not dry:
                    try:
                        for line in prune_versions(job):
                            w(line)
                    except Exception as e:   # Aufraeumen darf den Lauf nicht scheitern lassen
                        w(f"Versionen aufräumen: {e}")
                if rc == 0 and full and not dry and verify_due(job):
                    v = _verify(job, job_id, w, handle)
                    if v["result"] != "stopped":
                        info["verify"] = v
                    if v["result"] in ("diff", "error"):
                        info["no_retry"] = True
                if rc == 0 and full and not dry and restore_due(job) and not handle.stopped \
                        and (info.get("verify") or {}).get("result") in (None, "ok"):
                    r = _restore_test(job, job_id, w, handle)
                    if r["result"] != "stopped":
                        info["restore"] = r
                    if r["result"] in ("fail", "error"):
                        info["no_retry"] = True
                if rc == 0 and full and not dry and job.get("snapshot") in SNAPSHOT_TYPES[1:] and not handle.stopped:
                    name = _snapshot(job, job_id, w)
                    info["snapshot"] = name or False
                    if not name:
                        info["no_retry"] = True
            else:
                rc = 0
                w(i18n.t("=== Nur die fehlgeschlagenen Ziele werden neu gestartet, das Hauptziel bleibt unberührt. ==="))
            if tg and not handle.stopped:
                rc = _run_targets(job, tg, cmd_fn, handle, logf, w, dry, rc if do_main else None, info)
    except Exception as e:   # noqa: BLE001  ein Fehler im Ablauf darf die Aufgabe nicht haengen lassen
        w(i18n.t("=== Interner Fehler: {0} ===", f"{type(e).__name__}: {e}"))
        rc = rc if rc not in (None, 0) else 1
    if rc is None:
        rc = 1
    if mode == "full" and not dry and (job.get("script_post") or "").strip() and not (rc == 3 or rc == 4):
        okish = rc == 0 and (info.get("verify") or {}).get("result") in (None, "ok") and info.get("snapshot") is not False \
            and (info.get("restore") or {}).get("result") not in ("fail", "error")
        when = job.get("script_post_when") or "always"
        if when == "always" or (when == "ok") == okish:
            if not _script(job, job_id, "post", w, run_id, "ok" if okish else "fehler"):
                info["script_post_failed"] = True
                info["no_retry"] = True
    heal_lvl = 0
    try:
        heal_lvl = plus.selfheal_after_run(job_id, job, rc, mode, dry, log_path, w)
    except Exception as e:  # noqa: BLE001
        w(f"Selbstheilung: {e}")
    info["retry"] = _retry_plan(job_id, job, rc, info, mode, dry, log_path, w)
    if heal_lvl and not info["retry"] and rc not in (0, -15, 143):
        at = datetime.datetime.now() + datetime.timedelta(minutes=5)
        att = info.get("attempt", 0) + 1
        info["retry"] = {"attempt": att, "of": max(len(retry_delays(job)), att), "at": at.strftime("%Y-%m-%d %H:%M:%S"), "minutes": 5,
                         "heal": True}
        w(i18n.t("=== Neuer Versuch mit den angepassten Einstellungen in 5 Minuten ({0}). ===", at.strftime("%H:%M")))
    if info["retry"] and info["solo"]:
        info["retry"]["solo"] = True   # Wiederholung startet ebenfalls ohne Folgeaufgaben
    if woke and job.get("wol_sleep") and not info["retry"]:
        try:
            _wol_sleep(job_id, job, w)
        except Exception as e:  # noqa: BLE001
            w(f"Wake-on-LAN: {e}")
    override = liveview.when_done(job_id)
    if not info["retry"] and ((override and override != "none") or (not override and mode == "full" and not dry and not handle.stopped)):
        try:   # Abschluss-Aktion (seit 1.61.0), „Wenn fertig“ aus der Live-Grafik hat Vorrang
            ok_run = rc == 0 and (info.get("verify") or {}).get("result") in (None, "ok")
            plus.run_after_action(job_id, job, ok_run, woke, w, override)
        except Exception as e:  # noqa: BLE001
            w(f"Abschluss-Aktion: {e}")
    _watch(job_id, job, rc, logf, started, dry, by, run_id, log_path, mode, info)


def _run_targets(job, tg, cmd_fn, handle, logf, w, dry, main_rc, info):
    """Weitere Ziele spiegeln (seit 1.58.0, ab 1.59.0 einzeln schaltbar, mit eigenen Filtern und wahlweise gleichzeitig).
    main_rc = Ergebnis des Hauptziels oder None, wenn es diesmal nicht lief. Liefert den Gesamtcode."""
    res = [{"id": "main", "dest": effective_dest(job), "code": main_rc}] if main_rc is not None else []
    par = targets_parallel(job) and len(tg) > 1
    total = len(tg) + (1 if main_rc is not None else 0)

    def one(n, t, out):
        jd = target_job(job, t)
        head = "\n" + i18n.t("=== Weiteres Ziel {0} von {1}: {2} ===", n, total, effective_dest(jd) + (f" ({t['name']})" if t.get("name") else ""))
        c2 = cmd_fn(jd)
        out.write(head + "\n$ " + " ".join(shlex.quote(c) for c in c2) + "\n\n")
        out.flush()
        r2 = handle.run(c2, out)
        if r2 == 0 and not dry:
            try:
                for line in prune_versions(jd):
                    out.write(line + "\n")
            except Exception as e:  # noqa: BLE001
                out.write(f"Versionen aufräumen: {e}\n")
        return {"id": t["id"], "dest": effective_dest(jd), "code": r2, "name": t.get("name", "")}

    start = 2 if main_rc is not None else 1
    if par:
        w("\n" + i18n.t("=== {0} weitere Ziele gleichzeitig ===", len(tg)))
        outs, results, threads = [], [None] * len(tg), []
        for i, t in enumerate(tg):
            tf = tempfile.NamedTemporaryFile("w+", encoding="utf-8", delete=False, suffix=".log", dir=os.path.dirname(logf.name))
            outs.append(tf)

            def go(i=i, t=t, tf=tf):
                try:
                    results[i] = one(start + i, t, tf)
                except Exception as e:  # noqa: BLE001
                    results[i] = {"id": t["id"], "dest": t["dest"], "code": 1, "name": t.get("name", "")}
                    tf.write(f"{type(e).__name__}: {e}\n")
            th = threading.Thread(target=go, daemon=True)
            th.start()
            threads.append(th)
        for th in threads:
            th.join()
        for tf in outs:   # Logs der Ziele nacheinander ins Lauf-Log, damit sie lesbar bleiben
            try:
                tf.flush()
                tf.seek(0)
                logf.write(tf.read())
            except (OSError, ValueError):
                pass
            finally:
                tf.close()
                try:
                    os.remove(tf.name)
                except OSError:
                    pass
        res += [r for r in results if r]
    else:
        for i, t in enumerate(tg):
            if handle.stopped:
                break
            res.append(one(start + i, t, logf))
    rc = main_rc if main_rc is not None else 0
    for x in res:
        if x["code"] != 0 and rc == 0:
            rc = x["code"]
    info["dests"] = res
    bad = [x["dest"] for x in res if x["code"] != 0]
    w(i18n.t("=== Ziele: {0} von {1} erfolgreich{2} ===", len(res) - len(bad), len(res),
             (" (" + i18n.t("fehlgeschlagen: {0}", ", ".join(bad)) + ")") if bad else ""))
    return rc


def _retry_plan(job_id, job, rc, info, mode, dry, log_path, w):
    """Nach einem Fehler einen neuen Versuch planen? Liefert {"attempt", "of", "at", "minutes"} oder None."""
    delays = retry_delays(job)
    attempt = info.get("attempt", 0)
    if rc in (0, -15, 143, 3, 4) or dry or mode != "full" or info.get("no_retry") or not delays or attempt >= len(delays):
        return None
    if job.get("retry_on") != "any":
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                text = f.read()[-200000:]
        except OSError:
            text = ""
        if not NET_ERRORS.search(text):
            w(i18n.t("=== Kein Netzwerkfehler erkannt, daher kein neuer Versuch. ==="))
            return None
    minutes = delays[attempt]
    at = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
    plan = {"attempt": attempt + 1, "of": len(delays), "at": at.strftime("%Y-%m-%d %H:%M:%S"), "minutes": minutes}
    w(i18n.t("=== Neuer Versuch in {0} Minuten ({1}, Versuch {2} von {3}). Gemeldet wird erst, wenn auch der letzte scheitert. ===",
             minutes, at.strftime("%H:%M"), attempt + 1, len(delays)))
    return plan


def _schedule_retry(job_id, plan):
    try:
        at = datetime.datetime.strptime(plan["at"], "%Y-%m-%d %H:%M:%S")
    except (KeyError, ValueError):
        return
    if at < datetime.datetime.now():
        at = datetime.datetime.now() + datetime.timedelta(seconds=30)
    scheduler.add_job(start_job, DateTrigger(run_date=at, timezone=TZ), args=[job_id],
                      kwargs={"by": f"Wiederholung {plan['attempt']}/{plan['of']}", "retry_attempt": plan["attempt"],
                              "solo": bool(plan.get("solo"))},
                      id=job_id + ":retry", replace_existing=True, misfire_grace_time=3600)


def cancel_retry(job_id):
    try:
        scheduler.remove_job(job_id + ":retry")
    except Exception:  # noqa: BLE001
        pass


def send_job_event(job, kind, values, job_id=""):
    """Ereignis einer Aufgabe (Loeschwarnung, Speicher) an deren Kanaele senden, unabhaengig von „nur bei Fehler“."""
    settings = load_settings()
    when, eff = notify.effective(settings, job)
    base = {"job": job.get("name", ""), "quelle": job.get("source", ""), "ziel": effective_dest(job)}
    try:   # Glocke (seit 1.61.0), unabhaengig von den Benachrichtigungen der Aufgabe
        _ev = notify.event(settings, kind, dict(base, **values), job)
        jid = job_id or next((k for k, v in load_jobs().items() if v.get("name") == job.get("name")), "")
        bell.add(kind, _ev["title"], _ev["message"], job=jid, link=f"/job/{jid}/log" if jid else "")
    except Exception:  # noqa: BLE001
        pass
    if when == "never":
        return {}
    ev = notify.event(eff, kind, dict(base, **values), job, job=job.get("name", ""), status=kind, ok=False,
                      source=job.get("source", ""), dest=effective_dest(job))
    return notify.send(eff, ev)


def _public_link(path):
    base = (load_settings().get("public_url") or os.environ.get("PUBLIC_URL") or "").strip().rstrip("/")
    return base + path if base else ""


def _volume_check():
    """Nach jedem Lauf: Datenvolumen des Monats gegen das Limit pruefen und einmal je Stufe melden."""
    s = load_settings()
    vol = monitor.volume_state(s)
    if not vol:
        return
    level = 100 if vol["exceeded"] else (vol["warn_pct"] if vol["warn"] else 0)
    key = f"{vol['month']}:{level}"
    if level and s.get("bell_volume") != key:
        s["bell_volume"] = key
        save_settings(s)
        bell.add("volume_limit", i18n.t("📶 {0} % des Datenvolumens verbraucht", int(vol["pct"]), lang=i18n.default_lang),
                 f"{human_bytes(vol['used'])} / {human_bytes(vol['limit'])}", link="/settings/monitoring#volume")
    if not s.get("volume_notify", True):
        return
    if not level or (s.get("volume_notified") or "") >= key and (s.get("volume_notified") or "")[:7] == vol["month"]:
        return
    s["volume_notified"] = key
    save_settings(s)
    hint = ""
    if vol["exceeded"] and vol["stop"]:
        hint = "\n" + i18n.t("Automatische Läufe sind bis zum Monatsende angehalten. Von Hand gestartete Läufe laufen weiter.", lang=i18n.default_lang)
    ev = notify.event(s, "volume_limit", {"monat": vol["month"][5:] + "/" + vol["month"][:4], "verbraucht": human_bytes(vol["used"]),
                                          "limit": human_bytes(vol["limit"]), "prozent": str(int(vol["pct"])), "hinweis": hint},
                      status="volume_limit", ok=False)
    notify.send(s, ev)


def _watch(job_id, job, rc, logf, started, dry, by, run_id, log_path, mode="full", info=None):
    """Lauf abschliessen: Verlauf, Statistik, Benachrichtigungen, Folgeaufgaben, neuer Versuch."""
    info = info or {}
    if is_bisync(job) and job.get("bisync_ready") and rc not in (0, -15, 143):
        try:
            with open(log_path, encoding="utf-8", errors="replace") as lf:
                gone = re.search(r"directory not found|Empty current Path[12] listing", lf.read())
        except OSError:
            gone = None
        if gone:
            logf.write("\n=== Eine Seite fehlt oder ist leer, z. B. weil ein Laufwerk nicht eingehängt ist. Zum Schutz wurde "
                       "abgebrochen, angelegt oder gelöscht wurde nichts. Prüfe beide Seiten und klicke dann auf "
                       "„Neu zusammenführen“. ===\n")
    win_stop = _win_stop.pop(job_id, None) if rc in (-15, 143) else None
    _win_stop.pop(job_id, None)
    _win_started.pop(job_id, None)
    if win_stop == "resume":
        logf.write("\n=== Zeitfenster zu Ende: angehalten. Im nächsten Zeitfenster geht es weiter, schon Kopiertes wird "
                   "dabei übersprungen. ===\n")
    elif win_stop:
        logf.write("\n=== Zeitfenster zu Ende: angehalten. Der nächste reguläre Start läuft wieder. ===\n")
    duration = int(time.time() - started)
    logf.write(f"\n=== Ende: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}, Code {rc}, Dauer {duration}s ===\n")
    logf.close()
    copied, deleted, errors = notify.summarize_log(log_path)
    bisync = is_bisync(job)
    need_resync = False
    if bisync:
        if rc == 0:
            errors = []   # bisync meldet bei Konflikt-Pruefungen "ERROR : ... differ", obwohl alles klappt
        else:
            try:
                with open(log_path, encoding="utf-8", errors="replace") as lf:
                    need_resync = "Must run --resync" in lf.read()
            except OSError:
                pass
    delta = mode in ("delta", "livesync")   # beides sind Live-Runden
    quiet = repeat = False
    notify_now = True
    verify = info.get("verify")
    restore = info.get("restore")
    hold = info.get("hold")
    retry = info.get("retry")
    entry = None
    with _lock:
        _running.pop(job_id, None)
        _current_run.pop(job_id, None)
        if hold:
            status = "freigabe"
        elif rc in (-15, 143):
            status = "gestoppt"
        elif rc == 0 and not (verify and verify.get("result") in ("diff", "error")) and info.get("snapshot") is not False \
                and not info.get("script_post_failed") and not (restore and restore.get("result") in ("fail", "error")):
            status = "ok"
        else:
            status = "fehler"
        jobs = load_jobs()
        if job_id in jobs:
            j = jobs[job_id]
            if status == "ok" and not dry and trigger_of(j) == "live":
                j["live_last"] = started            # naechster Live-Lauf holt alles ab diesem Zeitpunkt
            if bisync and not dry and status == "ok":
                j["bisync_ready"] = True
                j.pop("bisync_need_resync", None)
            elif bisync and need_resync and not dry:   # ein Testlauf ohne angelegten Ordner muss nicht neu abgleichen
                j["bisync_need_resync"] = True
            if delta:
                j["live_checked"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                repeat = status == "fehler" and j.get("live_failing")
                notify_now = status == "fehler" and not repeat      # nur der erste Fehler einer Serie
                j["live_failing"] = status == "fehler"
                j["live_fail_count"] = (j.get("live_fail_count", 0) + 1) if status == "fehler" else 0
                # nichts geaendert oder derselbe Fehler noch einmal: kein Verlauf, kein Log
                quiet = (status == "ok" and copied == 0 and deleted == 0 and not errors) or bool(repeat)
            if hold:
                j["delete_hold"] = dict(hold, run=run_id)
            if info.get("space"):
                j["dest_space"] = info["space"]
            if verify:
                j["last_verify"] = verify
            if restore:
                j["last_restore"] = restore
            if retry:
                j["retry_pending"] = retry
            else:
                j.pop("retry_pending", None)
            if info.get("dests") and not dry and mode == "full":   # Status je Ziel (seit 1.59.0)
                ds = {k: v for k, v in (j.get("dest_status") or {}).items() if isinstance(v, dict)}
                now_s = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                for x in info["dests"]:
                    ds[x.get("id") or "main"] = {"code": x.get("code"), "time": now_s, "dest": x.get("dest", ""), "run": run_id}
                keep = {"main"} | {t["id"] for t in extra_targets(j)}
                j["dest_status"] = {k: v for k, v in ds.items() if k in keep}
            if not quiet:
                entry = {
                    "start": datetime.datetime.fromtimestamp(started).strftime("%Y-%m-%d %H:%M:%S"),
                    "duration": duration, "status": status, "code": rc, "dry_run": dry, "by": by,
                    "run": run_id, "copied": copied, "deleted": deleted, "errors": len(errors),
                    "bytes": transferred_bytes(log_path),
                }
                if delta:
                    entry["mode"] = "live"
                if mode == "verify":
                    entry.update(mode="verify", copied=0, deleted=0, bytes=0)
                    if info.get("restore_only") or restore and not verify:
                        entry["restore_only"] = True
                if restore:
                    entry["restore"] = {k: restore.get(k) for k in ("result", "checked", "ok", "bad", "skipped", "files")}
                if verify:
                    entry["verify"] = {k: verify.get(k) for k in ("result", "matched", "missing", "extra", "differ", "errors", "method", "hash")}
                if hold:
                    entry["hold"] = {k: hold[k] for k in ("deleted", "total", "pct", "threshold")}
                if info.get("snapshot"):
                    entry["snapshot"] = info["snapshot"]
                elif info.get("snapshot") is False:
                    entry["snapshot"] = ""
                if info.get("attempt"):
                    entry["retry"] = info["attempt"]
                if retry:
                    entry["retry_next"] = retry["at"]
                if info.get("space_low"):
                    entry["space_low"] = True
                if info.get("dests"):
                    entry["dests"] = info["dests"]
                if win_stop:
                    entry["window"] = win_stop
                    if win_stop == "resume":
                        j["window_wait"] = "resume"
                j.update(last_status=status, last_run=entry["start"], history=[entry] + j.get("history", []))
            elif j.get("last_status") == "laeuft":
                j["last_status"] = "fehler" if repeat else (j.get("history") or [{}])[0].get("status", "ok")
            save_jobs(jobs)
    if entry and mode != "verify":
        try:
            monitor.add_run(job_id, job.get("name", job_id), entry)
            if not dry:
                _volume_check()
        except Exception as e:  # noqa: BLE001
            print(f"Statistik: {e}", flush=True)
    if retry:
        _schedule_retry(job_id, retry)
    try:
        liveview.finish(job_id, status)
    except Exception:  # noqa: BLE001
        pass
    if entry and not hold and not win_stop and not retry:
        _bell_run(job_id, job, entry, mode)
    threading.Thread(target=_queue_next, daemon=True).start()   # freier Platz: naechste wartende Aufgabe
    _mqtt_push()
    if quiet:
        try:
            os.remove(log_path)
        except OSError:
            pass
        return
    if win_stop:
        cleanup_logs(job_id)
        return   # planmaessig am Fensterende angehalten: keine Benachrichtigung, keine Folgeaufgaben
    if hold:
        ex = "\n".join("• " + x for x in hold.get("examples", [])[:10])
        res = send_job_event(job, "delete_hold", {"loeschungen": str(hold["deleted"]), "dateien": str(hold["total"]),
                                                  "prozent": str(int(hold["pct"])), "grenze": str(hold["threshold"]), "beispiele": ex,
                                                  "link": _public_link(f"/job/{job_id}/log")}, job_id=job_id)
        _log_results(log_path, res)
        cleanup_logs(job_id)
        return   # angehalten: keine Folgeaufgaben, bis freigegeben
    sl = info.get("space_low")
    if sl:
        res = send_job_event(job, "space_low", {"frei": human_bytes(sl["free"]), "benoetigt": human_bytes(sl["need"]),
                                                "mindestens": human_bytes(sl["min"]) if sl["min"] else "–",
                                                "aktion": i18n.t("Lauf abgebrochen" if sl["stop"] else "Lauf läuft trotzdem", lang=i18n.default_lang)},
                             job_id=job_id)
        _log_results(log_path, res)
    if retry:
        cleanup_logs(job_id)
        return   # neuer Versuch geplant: erst melden, wenn auch der letzte scheitert
    extra = {}
    if verify:
        vt = verify_text(verify)
        extra.update(pruefung=vt, pruefung_block="\n" + i18n.t("Prüflauf: {0}", vt, lang=i18n.default_lang) if vt else "")
    if restore:
        rt = restore_text(restore)
        if rt:
            extra["pruefung"] = ((extra.get("pruefung") or "") + "; " + rt).lstrip("; ")
            extra["pruefung_block"] = (extra.get("pruefung_block") or "") + "\n" + rt
    if info.get("attempt"):
        extra["versuch"] = f"{info['attempt']}/{len(retry_delays(job)) or info['attempt']}"
    if mode == "verify" and info.get("restore_only") and restore_notify_of(job) != "job":
        rn = restore_notify_of(job)   # eigene Regel fuer den Wiederherstellungs-Test (seit 1.59.0)
        warn = bool(restore) and (restore.get("result") == "empty" or restore.get("skipped"))
        if rn == "always" or (rn in ("fail", "warn") and status != "ok") or (rn == "warn" and warn):
            if warn and status == "ok":
                extra["pruefung"] = (extra.get("pruefung") or "") + " (" + i18n.t("Warnung", lang=i18n.default_lang) + ")"
            send_notifications(job_id, job, status, duration, dry, log_path, by, mode, extra, force=True)
    elif mode == "verify":
        if status != "ok" or not dry:
            send_notifications(job_id, job, status, duration, dry, log_path, by, mode, extra)
    elif not delta or notify_now and status == "fehler":
        send_notifications(job_id, job, status, duration, dry, log_path, by, mode, extra)
    if mode == "full" and not dry and status == "ok" and usage_due_for(job_id, job):
        measure_usage_bg(job_id, "nach dem Lauf")   # Speicherverbrauch fuer das Diagramm (seit 1.59.0)
    if (not delta or mode == "livesync") and mode != "verify" and not info.get("solo"):    # Live wie Spiegeln: Folgeaufgaben nach jeder Runde mit Aenderungen
        start_followers(job_id, status, dry, log_path)
    cleanup_logs(job_id)


def _bell_run(job_id, job, entry, mode):
    """Beendeten Lauf in die Glocke legen (seit 1.61.0)."""
    L = i18n.default_lang
    st = entry.get("status")
    icon = {"ok": "✅", "fehler": "❌", "gestoppt": "⏹"}.get(st, "•")
    kind = {"ok": "run_ok", "fehler": "run_fail", "gestoppt": "run_stopped"}.get(st, "run_fail")
    what = {"verify": i18n.t("Prüflauf", lang=L), "live": "Live"}.get(entry.get("mode") or "", "")
    stt = {"ok": "OK", "fehler": i18n.t("FEHLER", lang=L), "gestoppt": i18n.t("GESTOPPT", lang=L)}.get(st, st)
    title = f"{icon} {job.get('name', job_id)} – {stt}" + (f" ({what})" if what else "") + (i18n.t(" (Testlauf)", lang=L) if entry.get("dry_run") else "")
    body = i18n.t("Dauer {0} s, kopiert {1}, gelöscht {2}, Fehler {3}", entry.get("duration", 0), entry.get("copied", 0),
                  entry.get("deleted", 0), entry.get("errors", 0), lang=L)
    if entry.get("bytes"):
        body += " · " + human_bytes(entry["bytes"])
    bell.add(kind, title, body, job=job_id, link=f"/job/{job_id}/run/{entry.get('run')}", data={"run": entry.get("run"), "dry": entry.get("dry_run")})


def _log_results(log_path, results):
    if not results:
        return
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            for ch, err in results.items():
                f.write(f"Benachrichtigung {ch}: {'gesendet' if err is None else 'FEHLER ' + err}\n")
    except OSError:
        pass


# ---------------------------------------------------------------- Warteschlange und Wartungsmodus (seit 1.58.0)
_queue = []          # wartende Starts: {"id", "kw", "prio", "at", "seq"}; nur im Speicher
_queue_seq = [0]


def max_parallel(s=None):
    """Hoechstens so viele Laeufe gleichzeitig (Einstellung max_parallel, 0 = unbegrenzt)."""
    try:
        return max(0, int((s or load_settings()).get("max_parallel") or 0))
    except (TypeError, ValueError):
        return 0


def queue_view(visible=None):
    """Warteschlange in Startreihenfolge: [{id, name, priority, at, pos, by}]."""
    jobs = load_jobs()
    out = []
    with _lock:
        items = sorted(_queue, key=lambda x: (PRIO_ORDER.get(x["prio"], 1), x["seq"]))
    for n, q in enumerate(items, 1):
        j = jobs.get(q["id"])
        if not j or (visible and not visible(q["id"], j)):
            continue
        out.append({"id": q["id"], "name": j.get("name", q["id"]), "priority": q["prio"], "at": q["at"], "pos": n,
                    "by": q["kw"].get("by", ""), "dry_run": bool(q["kw"].get("dry_run")), "mode": q["kw"].get("mode", "full"),
                    "lock": plus.lock_conflict(q["id"], j) or ""})
    return out


def queue_pos(job_id):
    if not _queue:
        return 0
    for q in queue_view():
        if q["id"] == job_id:
            return q["pos"]
    return 0


def queue_remove(job_id):
    with _lock:
        before = len(_queue)
        _queue[:] = [q for q in _queue if q["id"] != job_id]
        return before != len(_queue)


def _queue_next():
    """Nach dem Ende eines Laufs: wartende Aufgaben nach Prioritaet starten, solange Plaetze frei sind."""
    lim = max_parallel()
    while True:
        jobs = load_jobs()
        with _lock:
            if not _queue or (lim and len(_running) >= lim):
                return
            _queue.sort(key=lambda x: (PRIO_ORDER.get(x["prio"], 1), x["seq"]))
            q = None
            for i, item in enumerate(_queue):   # Sperre aufs selbe Ziel (seit 1.61.0): wartende ueberspringen, deren Ziel belegt ist
                jj = jobs.get(item["id"])
                if jj and plus.lock_conflict(item["id"], jj, jobs=jobs) and item["kw"].get("mode") != "verify":
                    continue
                q = _queue.pop(i)
                break
            if q is None:
                return
        kw = dict(q["kw"], _from_queue=True)
        kw["by"] = kw.get("by", "") + " (" + i18n.t("aus der Warteschlange", lang=i18n.default_lang) + ")"
        try:
            start_job(q["id"], **kw)
        except Exception as e:  # noqa: BLE001
            print(f"Warteschlange: {e}", flush=True)
        _mqtt_push()


def maintenance_state(s=None):
    """Globaler Wartungsmodus: {"on", "until", "by", "since", "reason"} oder None, wenn aus bzw. abgelaufen."""
    m = (s or load_settings()).get("maintenance") or {}
    if not m.get("on"):
        return None
    until = (m.get("until") or "").strip()
    if until and until <= datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"):
        return None
    return m


def set_maintenance(on, until="", by="", reason=""):
    s = load_settings()
    if on:
        s["maintenance"] = {"on": True, "until": until or "", "by": by, "reason": (reason or "")[:300],
                            "since": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
    else:
        s["maintenance"] = {"on": False}
    save_settings(s)
    if not on:
        with _lock:
            _queue[:] = [q for q in _queue if q["kw"].get("manual")]   # automatische Starts aus der Wartezeit verwerfen
    _mqtt_push()
    return s["maintenance"]


def maintenance_tick():
    """Jede Minute: abgelaufenen Wartungsmodus beenden (automatisches Ende) und im Audit-Log vermerken.
    Nebenbei abgelaufene Freigabelinks aufraeumen."""
    try:
        sharelinks.cleanup()
    except Exception as e:  # noqa: BLE001
        print(f"Freigabelinks: {e}", flush=True)
    s = load_settings()
    m = s.get("maintenance") or {}
    if m.get("on") and not maintenance_state(s):
        s["maintenance"] = {"on": False, "ended": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
        save_settings(s)
        try:
            audit_log.add("System", "system", "Wartungsmodus beendet (Zeit abgelaufen)", "Wartungsmodus")
        except Exception:  # noqa: BLE001
            pass
        _mqtt_push()


def _mqtt_push():
    try:
        mqttbridge.push()
    except Exception:  # noqa: BLE001
        pass


def start_job(job_id, dry_run=False, by="Zeitplan", mode="full", manual=False, resync=False, guard_ok=False, retry_attempt=0,
              solo=False, restore_only=False, _from_queue=False, targets=None, _cond_ok=False):
    """Startet einen Job im Hintergrund. False, wenn er schon laeuft (Laeufe ueberlappen nie).
    mode=delta: Live-Lauf, kopiert nur seit dem letzten erfolgreichen Lauf geaenderte Dateien.
    mode=verify: nur pruefen, ob Quelle und Ziel 1:1 gleich sind.
    guard_ok: Loeschwarnung fuer diesen Lauf freigegeben. retry_attempt: Nummer der Wiederholung nach einem Fehler.
    solo: nur diese Aufgabe, Folgeaufgaben der Kette werden danach nicht gestartet (seit 1.56.0)."""
    call = dict(dry_run=dry_run, by=by, mode=mode, manual=manual, resync=resync, guard_ok=guard_ok, retry_attempt=retry_attempt,
                solo=solo, restore_only=restore_only, targets=targets)
    if not manual and not _cond_ok and job_id not in _running:
        # Startbedingungen (seit 1.61.0): Ziel erreichbar, Netz/VPN, Akku, Wartungsfenster. Pruefen braucht Netzwerk, daher im Hintergrund.
        j0 = load_jobs().get(job_id)
        if j0 and plus.needs_check(j0):
            threading.Thread(target=_cond_start, args=(job_id, call), daemon=True, name=f"cond-{job_id}").start()
            return "waiting"
    with _lock:
        if job_id in _running:
            return False
        job = load_jobs().get(job_id)
        if not job:
            return False
        if is_paused(job) and not manual:
            return False   # pausiert: kein Start per Zeitplan, Live oder Kette
        if not manual and maintenance_state():
            return False   # Wartungsmodus: keine automatischen Starts (Zeitplan, Live, Kette, Wiederholung)
        if job.get("delete_hold") and not manual and not guard_ok:
            return False   # wartet auf Freigabe nach einer Loeschwarnung
        if not manual and mode != "verify":
            vol = monitor.volume_state()
            if vol and vol["exceeded"] and vol["stop"]:
                return False   # Datenvolumen des Monats aufgebraucht: nur noch von Hand
        wcfg = job.get("window")
        if wcfg and not manual and not timewin.inside(wcfg):
            # ausserhalb des Zeitfensters: Live-Runden entfallen, alles andere startet, sobald das Fenster aufgeht
            if mode != "delta" and not dry_run and not job.get("window_wait"):
                jobs_w = load_jobs()
                if job_id in jobs_w:
                    jobs_w[job_id]["window_wait"] = "deferred"
                    save_jobs(jobs_w)
            return False
        lim = max_parallel()
        other = plus.lock_conflict(job_id, job) if mode != "verify" else None
        if other and mode == "delta":
            return False   # Live-Runde: die naechste Runde holt alles nach
        if other or (lim and len(_running) >= lim):
            # Alle Plaetze belegt: in die Warteschlange (Live-Runden entfallen, die naechste Runde holt alles nach)
            if mode == "delta":
                return False
            if any(q["id"] == job_id for q in _queue):
                return "queued"
            _queue_seq[0] += 1
            _queue.append({"id": job_id, "kw": call, "prio": job.get("priority") if job.get("priority") in PRIORITIES else "normal",
                           "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "seq": _queue_seq[0],
                           "lock": other or ""})
            return "queued"
        max_age = None
        if mode == "delta" and job.get("dry_run"):
            return False   # "nur Testlauf": Live-Runden auslassen, nur der volle Abgleich laeuft als Test
        bisync = is_bisync(job)
        if mode == "delta" and (bisync or live_mode(job) == "mirror"):
            mode = "livesync"   # jede Runde wie Spiegeln (bzw. Zwei-Wege-Abgleich), inklusive Loeschen
        if bisync and job.get("bisync_need_resync") and not resync:
            if mode == "livesync":
                return False   # erst nach "Neu abgleichen" weiter, sonst kommt jede Minute derselbe Fehler
        first = bisync and (resync or not job.get("bisync_ready")) and mode != "verify"
        if mode == "delta":
            last = job.get("live_last")
            if not last:
                mode, by = "full", by + " (erster voller Abgleich)"
            else:
                max_age = min(int(time.time() - float(last)) + 120, 30 * 86400)   # 2 Minuten Puffer
        bisync_missing = []
        if mode == "verify":
            cmd_fn = None
        elif bisync:
            cmd_fn = lambda jb: build_bisync_cmd(jb, job_id, dry_run, resync=first)
            os.makedirs(bisync_workdir(job_id), exist_ok=True)
            for fn in os.listdir(bisync_workdir(job_id)):   # Laeufe ueberlappen nie: alte Sperren sind verwaist
                if fn.endswith(".lck"):
                    try:
                        os.remove(os.path.join(bisync_workdir(job_id), fn))
                    except OSError:
                        pass
            if first:
                by += " (erster Zwei-Wege-Abgleich)"
            # bisync braucht beide Seiten. Fehlende Ordner nur beim allerersten Abgleich anlegen; fehlt spaeter eine Seite,
            # die schon einmal da war (z. B. Laufwerk nicht eingehaengt), bricht rclone ab, statt alles neu zu verteilen.
            bisync_missing = bisync_missing_sides(job) if first and not job.get("bisync_ready") else []
            if bisync_missing and not (dry_run or job.get("dry_run")):
                for side in bisync_missing:
                    rclone("mkdir", side, timeout=30)
        else:
            cmd_fn = lambda jb: build_sync_cmd(dict(jb, _id=job_id), dry_run, mode, max_age)
        os.makedirs(os.path.join(LOG_DIR, job_id), exist_ok=True)
        run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        n = 2
        while os.path.exists(run_log_path(job_id, run_id)):
            run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{n}"
            n += 1
        log_path = run_log_path(job_id, run_id)
        logf = open(log_path, "w", encoding="utf-8", buffering=1)
        dry = (dry_run or bool(job.get("dry_run"))) and mode != "verify"
        logf.write(f"=== Start: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}, gestartet von {by}"
                   f"{'  (TESTLAUF, nichts wird verändert)' if dry else ''} ===\n")
        if mode != "verify" and not dry:
            try:   # Lauf-Vorhersage aus frueheren Laeufen (seit 1.61.4), nur zur Information
                fct = runforecast.short(job)
                if fct:
                    logf.write(f"=== {fct} ===\n")
            except Exception:  # noqa: BLE001
                pass
        if mode == "verify" and restore_only:
            logf.write("=== Nur Wiederherstellungs-Test: Stichproben aus dem Ziel werden zurückgeholt und mit der Quelle verglichen, verändert wird nichts. ===\n")
        elif mode == "verify":
            logf.write("=== Nur Prüflauf: Quelle und Ziel werden verglichen, verändert wird nichts. ===\n")
        if guard_ok and job.get("delete_hold"):
            logf.write(f"=== Löschwarnung freigegeben von {by.split(' (')[0]}: Der Lauf darf löschen. ===\n")
        for side in (bisync_missing if bisync else []):
            logf.write(f"=== Ordner fehlte und wird angelegt: {side} ===\n" if not dry
                       else f"=== Ordner fehlt und würde angelegt: {side} ===\n")
        if bisync and bisync_missing and dry:
            logf.write("=== Testlauf: Ohne den Ordner kann rclone den Abgleich nicht durchspielen. Beim echten Lauf wird er "
                       "angelegt. ===\n")
        if bisync and first:
            logf.write("=== Zwei-Wege-Sync, erster Abgleich (--resync): Beide Seiten werden zusammengeführt, gelöscht wird "
                       "dabei nichts. Gibt es eine Datei auf beiden Seiten unterschiedlich, gewinnt die neuere. ===\n")
        elif bisync and mode != "verify":
            logf.write("=== Zwei-Wege-Sync: Änderungen und Löschungen auf beiden Seiten werden übernommen ===\n")
        elif mode == "livesync":
            logf.write("=== Live-Lauf: Abgleich wie beim Spiegeln, inklusive Löschen ===\n")
        if mode == "delta":
            logf.write(f"=== Live-Lauf: nur Dateien, die sich in den letzten {max_age // 60} Minuten geändert haben, "
                       f"ohne Löschen ===\n")
        if retry_attempt:
            logf.write(f"=== Neuer Versuch {retry_attempt} von {len(retry_delays(job))} nach einem Fehler ===\n")
        if plus.heal_flags(job) and mode in ("full", "delta", "livesync"):
            logf.write("=== " + plus.heal_text(job) + " (" + " ".join(plus.heal_flags(job)) + ") ===\n")
        handle = RunHandle()
        _running[job_id] = handle
        _current_run[job_id] = run_id
        _win_started[job_id] = bool(wcfg) and timewin.inside(wcfg) and not dry
        fields = dict(last_status="laeuft", window_wait="", cond_wait=None)
        if guard_ok or (manual and job.get("delete_hold") and mode != "verify"):
            fields["delete_hold"] = None
        if mode != "verify":
            fields["retry_pending"] = None
        update_job(job_id, **fields)
        if mode != "verify" and not retry_attempt:
            cancel_retry(job_id)   # neuer regulaerer Lauf ersetzt einen geplanten Wiederholungsversuch
        opts = {"guard_ok": guard_ok, "retry_attempt": retry_attempt, "max_age": max_age, "solo": solo,
                "restore_only": bool(restore_only and mode == "verify"),
                "targets": [str(x) for x in (targets or []) if x] if mode == "full" else []}
        if opts["targets"]:
            logf.write("=== " + i18n.t("Nur diese Ziele: {0}", ", ".join(
                i18n.t("Hauptziel") if x == "main" else next((target_label(t) for t in extra_targets(job) if t["id"] == x), x)
                for x in opts["targets"])) + " ===\n")
        if solo:
            logf.write("=== Nur diese Aufgabe: Folgeaufgaben werden danach nicht gestartet. ===\n")
    try:
        liveview.start(job_id, run_id, handle, job.get("name", job_id), logf)
    except Exception as e:  # noqa: BLE001
        print(f"Live-Grafik: {e}", flush=True)
    threading.Thread(target=_pipeline, args=(job_id, job, handle, cmd_fn, logf, time.time(), dry, by, run_id, log_path, mode, opts),
                     daemon=True).start()
    return True


def _cond_start(job_id, call):
    """Startbedingungen pruefen; erfuellt: starten, sonst spaeter erneut versuchen (bis zur Hoechstwartezeit)."""
    job = load_jobs().get(job_id)
    if not job:
        return
    try:
        res = plus.check(job_id, job)
    except Exception as e:  # noqa: BLE001
        print(f"Startbedingung {job_id}: {e}", flush=True)
        res = None
    if res is None:
        start_job(job_id, **call, _cond_ok=True)
        return
    if call.get("mode") == "delta":
        return   # Live-Runde entfaellt einfach
    now = datetime.datetime.now()
    cw = job.get("cond_wait") or {}
    since = cw.get("since") or now.strftime("%Y-%m-%d %H:%M:%S")
    try:
        waited = (now - datetime.datetime.strptime(since, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
    except ValueError:
        waited = 0
    name = job.get("name", job_id)
    L = i18n.default_lang
    if res.get("skip") or waited >= plus.cond_max_hours(job):
        update_job(job_id, cond_wait=None)
        audit_log.add("System", "job", "Start ausgelassen", name, i18n.t(res["reason"], lang=L))
        bell.add("cond_skip", i18n.t("⏭ {0}: Start ausgelassen", name, lang=L),
                 i18n.t("{0}. Der nächste reguläre Start wird wieder versucht.", i18n.t(res["reason"], lang=L), lang=L), job=job_id)
        return
    nxt = res["retry_at"]
    kw = {k: v for k, v in call.items() if k not in ("targets",) or v}
    update_job(job_id, cond_wait={"since": since, "reason": res["reason"], "code": res["code"], "next": nxt.strftime("%Y-%m-%d %H:%M:%S"),
                                  "kw": kw})
    if not cw:
        bell.add("cond_wait", i18n.t("⏳ {0} wartet", name, lang=L),
                 i18n.t("{0}. Neuer Versuch um {1}.", i18n.t(res["reason"], lang=L), nxt.strftime("%H:%M"), lang=L), job=job_id)
    _schedule_cond(job_id, nxt, kw)
    _mqtt_push()


def _schedule_cond(job_id, at, kw):
    if at < datetime.datetime.now():
        at = datetime.datetime.now() + datetime.timedelta(seconds=20)
    scheduler.add_job(start_job, DateTrigger(run_date=at, timezone=TZ), args=[job_id], kwargs=dict(kw or {}),
                      id=job_id + ":cond", replace_existing=True, misfire_grace_time=3600)


def cond_cancel(job_id):
    try:
        scheduler.remove_job(job_id + ":cond")
    except Exception:  # noqa: BLE001
        pass
    update_job(job_id, cond_wait=None)


def window_tick(now=None):
    """Jede Minute: wartende Aufgaben im Zeitfenster starten, laufende am Fensterende anhalten."""
    now = now or datetime.datetime.now()
    for jid, j in load_jobs().items():
        cfg = j.get("window")
        if not cfg:
            continue
        ins = timewin.inside(cfg, now)
        if ins and j.get("window_wait") and jid not in _running:
            if j.get("enabled") and not is_paused(j):
                start_job(jid, by="Zeitfenster (fortgesetzt)" if j["window_wait"] == "resume" else "Zeitfenster (verschoben)")
            else:
                update_job(jid, window_wait="")
        elif not ins and jid in _running and cfg.get("mode") in ("resume", "stop") and _win_started.get(jid):
            _win_stop[jid] = cfg["mode"]
            stop_job(jid)


def stop_job(job_id):
    queue_remove(job_id)   # wartet nur: aus der Warteschlange nehmen
    with _lock:
        proc = _running.get(job_id)
        if proc:
            proc.terminate()


# ---------------------------------------------------------------- Pausieren
def is_paused(job):
    """Pausiert und (falls befristet) die Zeit noch nicht abgelaufen."""
    if not job.get("paused"):
        return False
    until = (job.get("paused_until") or "").strip()
    return not until or until > datetime.datetime.now().strftime("%Y-%m-%dT%H:%M")


def pause_text(job):
    until = (job.get("paused_until") or "").strip()
    return "pausiert bis " + datefmt.full(until) if until else "pausiert"


def set_job_paused(job_id, on, by="", hours=0, until=""):
    """Aufgabe pausieren (dauerhaft, fuer hours Stunden oder bis until) oder fortsetzen. Fuer MQTT und andere Aufrufer ohne Formular."""
    with _lock:
        jobs = load_jobs()
        job = jobs.get(job_id)
        if not job:
            return False
        if not on:
            job.update(paused=False, paused_until="", paused_by="")
        else:
            if hours and int(hours) > 0:
                until = (datetime.datetime.now() + datetime.timedelta(hours=int(hours))).strftime("%Y-%m-%dT%H:%M")
            if until and until <= datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"):
                until = ""
            job.update(paused=True, paused_until=until or "", paused_by=by)
        save_jobs(jobs)
    schedule_all()
    _mqtt_push()
    return True


def set_bw_off(off, by="MQTT"):
    """Bandbreiten-Limit voruebergehend aussetzen (off=True) oder wieder einschalten. Gilt ab dem naechsten Lauf."""
    s = load_settings()
    s["bw_off"] = bool(off)
    save_settings(s)
    _mqtt_push()
    return s["bw_off"]


def check_update_now():
    """Jetzt bei GitHub nach einer neuen Version fragen (wie „Jetzt prüfen“), ggf. einmal benachrichtigen."""
    st = update.check()
    if not st.get("error") and update.newer(st.get("latest"), VERSION):
        threading.Thread(target=notify_update, args=(st,), daemon=True).start()
    return st


def resume_expired():
    """Abgelaufene Pausen aufheben (vom Planer jede Minute und beim Start aufgerufen)."""
    changed = []
    with _lock:
        jobs = load_jobs()
        for jid, j in jobs.items():
            if j.get("paused") and not is_paused(j):
                j.update(paused=False, paused_until="", paused_by="")
                changed.append(j["name"])
        if changed:
            save_jobs(jobs)
    for name in changed:
        audit_log.add("System", "job", "fortgesetzt (Pause abgelaufen)", name)
    if changed:
        schedule_all()


# ---------------------------------------------------------------- Zeitplaene
def trigger_of(job):
    """time = Zeitplan, after = nach einer anderen Aufgabe, manual = nur von Hand (alte Aufgaben ohne Feld)."""
    t = job.get("trigger")
    if t in ("time", "after", "manual", "live"):
        return t
    return "time" if job.get("schedule", "").strip() else "manual"


def chain_problem(jobs, job_id, parent_id):
    """Fehlertext, wenn die Kette einen Kreis bilden wuerde, sonst None."""
    if not parent_id or parent_id not in jobs:
        return "Bitte die Aufgabe wählen, nach der gestartet werden soll."
    if parent_id == job_id:
        return "Eine Aufgabe kann nicht nach sich selbst starten."
    seen, cur = [], parent_id
    while cur and cur in jobs and cur not in seen:
        seen.append(cur)
        pj = jobs[cur]
        if trigger_of(pj) != "after":
            return None
        cur = pj.get("after_job")
        if job_id and cur == job_id:
            names = " → ".join(jobs[x]["name"] for x in reversed([job_id] + seen) if x in jobs)
            return f"Das ergäbe eine Endlosschleife ({names} → …). Bitte eine andere Aufgabe wählen."
    return None


def start_followers(job_id, status, dry, log_path, _seen=None, _notes=None):
    """Aufgaben starten, die nach dieser Aufgabe laufen sollen.
    Pausierte Folgeaufgabe: "skip" = ueberspringen, ihre Folgeaufgaben laufen weiter; "stop" = Kette endet dort."""
    if dry or status in ("gestoppt", "freigabe"):
        return
    seen = _seen or {job_id}
    jobs = load_jobs()
    parent = jobs.get(job_id, {}).get("name", job_id)
    notes = [] if _notes is None else _notes
    for cid, cj in sorted(jobs.items(), key=lambda kv: kv[1]["name"].lower()):
        if trigger_of(cj) != "after" or cj.get("after_job") != job_id or not cj.get("enabled"):
            continue
        if status != "ok" and cj.get("after_when", "ok") != "always":
            notes.append(f"Folgeaufgabe „{cj['name']}“ nicht gestartet (nur bei Erfolg).")
            continue
        if is_paused(cj):
            if cj.get("pause_chain", "skip") == "stop":
                notes.append(f"Folgeaufgabe „{cj['name']}“ ist {pause_text(cj)}, die Kette endet hier.")
            elif cid not in seen:
                notes.append(f"Folgeaufgabe „{cj['name']}“ ist {pause_text(cj)} und wird übersprungen, ihre Folgeaufgaben laufen weiter.")
                seen.add(cid)
                start_followers(cid, status, dry, log_path, seen, notes)
            continue
        ok = start_job(cid, by=f"nach „{parent}“")
        notes.append(f"Folgeaufgabe „{cj['name']}“ " + ("gestartet." if ok else "läuft schon, nicht erneut gestartet."))
    if notes and _notes is None:
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("\n".join(notes) + "\n")
        except OSError:
            pass


def schedule_all():
    if STARTUP.get("hold"):   # Startpruefung (Updates) laeuft noch: Zeitplaene erst danach (seit 1.60.0)
        STARTUP["resched"] = True
        return
    chg = scheduler.get_job("_autobackup_change")   # geplante Sicherung nach einer Aenderung behalten (seit 1.59.0)
    chg_at = chg.next_run_time if chg else None
    for j in scheduler.get_jobs():
        j.remove()
    if chg_at:
        scheduler.add_job(run_autobackup, DateTrigger(run_date=chg_at, timezone=TZ), kwargs={"by": "nach Änderung"},
                          id="_autobackup_change", replace_existing=True, misfire_grace_time=3600)
    scheduler.add_job(resume_expired, IntervalTrigger(minutes=1, timezone=TZ), id="_resume", coalesce=True, max_instances=1)
    scheduler.add_job(window_tick, CronTrigger(second=5, timezone=TZ), id="_window", coalesce=True, max_instances=1)
    scheduler.add_job(maintenance_tick, CronTrigger(second=10, timezone=TZ), id="_maint", coalesce=True, max_instances=1)
    st = load_settings()
    if geoip_scheduled(st):
        h, m = (st.get("geoip_time") or "03:00").split(":")
        scheduler.add_job(_geoip_run, CronTrigger(day_of_week=st.get("geoip_dow") or "mon", hour=int(h), minute=int(m), timezone=TZ),
                          id="_geoip", misfire_grace_time=3600, coalesce=True, max_instances=1)
    if st.get("autobackup_enabled"):
        try:
            scheduler.add_job(run_autobackup, CronTrigger.from_crontab(st.get("autobackup_schedule") or "0 3 * * *", timezone=TZ),
                              id="_autobackup", misfire_grace_time=3600, coalesce=True, max_instances=1)
        except ValueError:
            pass
    if st.get("report_enabled"):
        try:
            h, m = (st.get("report_time") or "08:00").split(":")
            dows = ",".join(GEOIP_DOW[int(d)] for d in (st.get("report_days") or [0]) if str(d).isdigit() and 0 <= int(d) < 7) or "mon"
            scheduler.add_job(send_report, CronTrigger(day_of_week=dows, hour=int(h), minute=int(m), timezone=TZ),
                              id="_report", misfire_grace_time=3600, coalesce=True, max_instances=1)
        except (ValueError, AttributeError):
            pass
    for gid, grp in group_store.load().items():   # Gruppen mit eigenem Zeitplan (seit 1.59.0)
        if grp.get("schedule"):
            try:
                scheduler.add_job(group_scheduled, CronTrigger.from_crontab(grp["schedule"], timezone=TZ), args=[gid], id="_grp:" + gid,
                                  misfire_grace_time=3600, coalesce=True, max_instances=1)
            except ValueError:
                pass
    _schedule_161(st)
    for job_id, job in load_jobs().items():
        cw = job.get("cond_wait")
        if cw and cw.get("next") and job.get("enabled") is not False:   # wartet auf Startbedingung (seit 1.61.0)
            try:
                _schedule_cond(job_id, datetime.datetime.strptime(cw["next"], "%Y-%m-%d %H:%M:%S"), cw.get("kw") or {})
            except (ValueError, TypeError):
                pass
        if job.get("retry_pending") and job.get("enabled") is not False:
            _schedule_retry(job_id, job["retry_pending"])   # geplante Wiederholung (auch nach einem Neustart)
        if is_paused(job):
            continue
        rtrig = restore_trigger(job)
        if rtrig:   # geplanter Wiederherstellungs-Test (seit 1.59.0)
            scheduler.add_job(start_job, rtrig, args=[job_id], kwargs={"by": "Zeitplan (Wiederherstellungs-Test)", "mode": "verify",
                                                                       "restore_only": True},
                              id=job_id + ":restore", misfire_grace_time=3600, coalesce=True, max_instances=1)
        if job.get("enabled") and trigger_of(job) == "live":
            iv = live_interval(job)
            scheduler.add_job(start_job, IntervalTrigger(minutes=iv, timezone=TZ), args=[job_id],
                              kwargs={"by": "Live", "mode": "delta"}, id=job_id + ":live",
                              misfire_grace_time=60, coalesce=True, max_instances=1)
            full = (job.get("live_full") or "").strip() if live_mode(job) == "fast" else ""
            if full:
                try:
                    every = live_full_every(full)
                    trig = (IntervalTrigger(minutes=every, timezone=TZ) if every
                            else CronTrigger.from_crontab(full, timezone=TZ))
                    scheduler.add_job(start_job, trig, args=[job_id],
                                      kwargs={"by": "Live (voller Abgleich)"}, id=job_id,
                                      misfire_grace_time=3600, coalesce=True, max_instances=1)
                except ValueError:
                    pass
            continue
        if job.get("enabled") and trigger_of(job) == "time" and job.get("schedule", "").strip():
            try:
                trigger = CronTrigger.from_crontab(job["schedule"], timezone=TZ)
            except ValueError:
                continue
            scheduler.add_job(start_job, trigger, args=[job_id], id=job_id,
                              misfire_grace_time=3600, coalesce=True, max_instances=1)


def _schedule_161(st):
    """Zeitplaene der Funktionen aus 1.61.0."""
    scheduler.add_job(plus_tick, IntervalTrigger(minutes=1, timezone=TZ), id="_plus", coalesce=True, max_instances=1)
    scheduler.add_job(bell.prune, CronTrigger(hour=3, minute=17, timezone=TZ), id="_bellprune", coalesce=True, max_instances=1,
                      misfire_grace_time=3600)
    dc = digest.cfg(st)
    if dc["summary_enabled"]:
        h, m = dc["summary_to"].split(":")
        scheduler.add_job(digest.send, CronTrigger(hour=int(h), minute=int(m), timezone=TZ), id="_summary", coalesce=True,
                          max_instances=1, misfire_grace_time=3600)
    every = insights.health_every(st)
    if every:
        scheduler.add_job(insights.probe_all, IntervalTrigger(minutes=every, timezone=TZ), id="_health", coalesce=True,
                          max_instances=1, misfire_grace_time=600)
    ic = filetools.index_cfg(st)
    if ic["enabled"] and ic["locs"]:
        h, m = ic["time"].split(":")
        scheduler.add_job(filetools.index_all, CronTrigger(hour=int(h), minute=int(m), timezone=TZ), id="_fileindex", coalesce=True,
                          max_instances=1, misfire_grace_time=3600)


_BAT = {"paused": set()}


def plus_tick():
    """Jede Minute: im Akkubetrieb laufende Aufgaben anhalten (Einstellung „Pause im Akkubetrieb“) und am Netz fortsetzen."""
    try:
        mode = plus.battery_mode()
        bat = plus.on_battery() if mode == "pause" else False
    except Exception:  # noqa: BLE001
        return
    if bat:
        for jid, h in list(_running.items()):
            if not getattr(h, "paused", False):
                liveview.set_paused(h, True)
                _BAT["paused"].add(jid)
                audit_log.add("System", "run", "Pausiert (Akkubetrieb)", load_jobs().get(jid, {}).get("name", jid))
    elif _BAT["paused"]:
        for jid in list(_BAT["paused"]):
            h = _running.get(jid)
            if h is not None and getattr(h, "paused", False):
                liveview.set_paused(h, False)
                audit_log.add("System", "run", "Fortgesetzt (Netzbetrieb)", load_jobs().get(jid, {}).get("name", jid))
        _BAT["paused"].clear()


def next_run(job_id):
    j = scheduler.get_job(job_id)
    return j.next_run_time.strftime("%d.%m.%Y %H:%M") if j and getattr(j, "next_run_time", None) else None


def _next_time(sched_id):
    j = scheduler.get_job(sched_id)
    return j.next_run_time if j and j.next_run_time else None


def next_start(jobs, job_id, _seen=None):
    """Naechster voraussichtlicher Start einer Aufgabe: (datetime oder None, Art).
    Art: time, live, after (geschaetzt ueber den Vorgaenger, rekursiv), parent_running, manual, off, paused, ''."""
    j = jobs.get(job_id)
    if not j:
        return None, ""
    trig = trigger_of(j)
    if trig == "manual":
        return None, "manual"
    if is_paused(j):
        return None, "paused"
    if not j.get("enabled"):
        return None, "off"
    if trig == "time":
        t = _next_time(job_id)
        return (t, "time") if t else (None, "off")
    if trig == "live":
        c = [t for t in (_next_time(job_id + ":live"), _next_time(job_id)) if t]
        return (min(c), "live") if c else (None, "off")
    seen = set(_seen or ()) | {job_id}
    parent = j.get("after_job")
    if parent not in jobs or parent in seen:
        return None, ""
    if parent in _running:
        return None, "parent_running"
    t, kind = next_start(jobs, parent, seen)
    if t:
        return t, "after"
    return None, "parent_running" if kind == "parent_running" else ""


def next_start_view(jobs, job_id):
    """Fuer Uebersicht und API: Zeitpunkt, Art, Tagesabstand (0 = heute, 1 = morgen), Uhrzeit, Datum."""
    t, kind = next_start(jobs, job_id)
    if not t:
        return dict(next_at=None, next_kind=kind, next_day=None, next_hm="", next_full="")
    days = (t.date() - datetime.datetime.now(t.tzinfo).date()).days
    return dict(next_at=t, next_kind=kind, next_day=days, next_hm=t.strftime("%H:%M"), next_full=t.strftime("%d.%m.%Y %H:%M"))


LIVE_FULL_DEFAULT = "0 3 * * *"


def live_interval(job):
    try:
        return max(1, min(1440, int(job.get("live_interval") or 1)))
    except (TypeError, ValueError):
        return 1


def live_mode(job):
    """mirror (Standard): jede Runde wie Spiegeln inkl. Loeschen. fast: nur neue/geaenderte Dateien kopieren."""
    return "fast" if job.get("live_mode") == "fast" and not is_bisync(job) else "mirror"


def live_full_every(full):
    """'@every 6h' / '@every 90m' -> Minuten, sonst None (dann ist es ein Cron-Ausdruck)."""
    m = re.match(r"^@every\s+(\d+)\s*([mh])$", (full or "").strip())
    if not m:
        return None
    return int(m.group(1)) * (60 if m.group(2) == "h" else 1)


def every_text(n):
    if n % 60 == 0:
        h = n // 60
        return "jede Stunde" if h == 1 else f"alle {h} Stunden"
    return "jede Minute" if n == 1 else f"alle {n} Minuten"


def live_text(job):
    n = live_interval(job)
    if is_bisync(job):
        return "Live Zwei-Wege, jede Minute" if n == 1 else f"Live Zwei-Wege, alle {n} Minuten"
    if live_mode(job) == "fast":
        return "Live, jede Minute" if n == 1 else f"Live, alle {n} Minuten"
    return "Live wie Spiegeln, jede Minute" if n == 1 else f"Live wie Spiegeln, alle {n} Minuten"


def live_full_text(job):
    if is_bisync(job):
        return "jede Runde gleicht beide Seiten ab, inklusive Löschen"
    if live_mode(job) == "mirror":
        return "jede Runde gleicht voll ab, inklusive Löschen"
    full = (job.get("live_full") or "").strip()
    if not full:
        return "kein voller Abgleich"
    every = live_full_every(full)
    if every:
        return "voller Abgleich " + every_text(every)
    return "voller Abgleich " + (cron_text(full) or full)


def live_check(f_interval, f_full):
    """Formularwerte pruefen. Liefert (interval, full, fehler)."""
    try:
        iv = int(str(f_interval or "1").strip())
        if not 1 <= iv <= 1440:
            raise ValueError
    except ValueError:
        return 1, f_full, "Live-Intervall: bitte 1 bis 1440 Minuten angeben."
    full = (f_full or "").strip()
    if full.startswith("@every"):
        every = live_full_every(full)
        if not every or not 5 <= every <= 43200:
            return iv, full, "Voller Abgleich: Intervall bitte als @every 6h oder @every 90m angeben (5 Minuten bis 30 Tage)."
        return iv, full, None
    if full:
        try:
            CronTrigger.from_crontab(full, timezone=TZ)
        except ValueError as e:
            return iv, full, f"Zeitplan für den vollen Abgleich ungültig: {e}"
    return iv, full, None


LIVE_RESET_KEYS = ("source", "dest", "excludes", "selection", "include_source_dir", "delete_excluded", "trigger", "live_mode")


def live_reset_if_changed(old, new):
    """Quelle/Ziel/Filter geaendert -> naechster Live-Lauf ist wieder ein voller Abgleich."""
    if any(old.get(k) != new.get(k) for k in LIVE_RESET_KEYS):
        new.pop("live_last", None)
    if is_bisync(new) and any(old.get(k) != new.get(k) for k in BISYNC_RESET_KEYS):
        new.pop("bisync_ready", None)   # Zwei-Wege: neu zusammenfuehren (--resync)
        new.pop("bisync_need_resync", None)


# ---------------------------------------------------------------- Web
def _secret_key():
    path = os.path.join(CONFIG_DIR, "secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    with open(path) as f:
        return f.read().strip()


app.secret_key = _secret_key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_NAME="mirrorsync_session",
                  PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=30))
_failed = {}  # ip -> (anzahl, zeitpunkt) fuer Schutz gegen Passwort-Raten
PUBLIC = {"/health", "/login", "/login/2fa", "/setup", "/login/passkey", "/login/passkey/options",
          "/manifest.webmanifest", "/sw.js", "/offline"}
store = users.Store(DB)
role_store = roles.RoleStore(DB)
group_store = jobgroups.GroupStore(DB)
hook_store = hooks.HookStore(DB)


def load_groups():
    return DB.get_map("group")


def save_groups(data):
    DB.put_map("group", data)


def remote_vis_map():
    return {k: (v or {}).get("visible_to", "all") for k, v in DB.get_map("remote_meta").items()}


START_DIR_MAX = 500


def norm_start_dir(v):
    """Startverzeichnis eines Speicherorts pruefen und vereinheitlichen: ohne fuehrende/abschliessende Schraegstriche,
    "" = Wurzel. Liefert (wert, fehler)."""
    v = str(v or "").replace("\\", "/").strip()
    parts = [p for p in v.split("/") if p.strip()]
    if any(p.strip() in (".", "..") for p in parts) or ":" in v or any(ord(c) < 32 for c in v):
        return "", "Ungültiges Startverzeichnis."
    v = "/".join(parts)
    if len(v) > START_DIR_MAX:
        return "", i18n.t("Startverzeichnis zu lang (höchstens {0} Zeichen).", START_DIR_MAX)
    return v, None


def remote_start_map():
    """Speicherort -> Startverzeichnis (nur gesetzte)."""
    return {k: v["start_dir"] for k, v in DB.get_map("remote_meta").items() if isinstance(v, dict) and v.get("start_dir")}


def remote_start(name):
    return remote_start_map().get(name, "")


def remote_meta_of(name):
    m = DB.get_map("remote_meta").get(name) if name else None
    return m if isinstance(m, dict) else {}


def remote_tags(name):
    """Tags eines Speicherorts (seit 1.62.0)."""
    return job_tags({"tags": remote_meta_of(name).get("tags") or []})


def remote_note(name):
    return str(remote_meta_of(name).get("note") or "")


def remote_tags_map():
    return {k: job_tags({"tags": v.get("tags") or []}) for k, v in DB.get_map("remote_meta").items()
            if isinstance(v, dict) and v.get("tags")}


def remote_base(name, typ, start=True):
    """rclone-Pfad, bei dem Ordner-Browser fuer diesen Speicherort beginnen (mit Startverzeichnis, falls gesetzt)."""
    base = name + (":/" if typ in ABS_ROOT_TYPES else ":")
    sd = remote_start(name) if start else ""
    return base + sd if sd else base


def make_access(name, role_id, key_id=None):
    """Rechte = Rolle + Gruppen (Benutzer bzw. API-Key), dazu Sichtbarkeit der Speicherorte."""
    all_g = load_groups()
    mine = {gid: all_g[gid] for gid in roles.groups_of(all_g, None if key_id else name, key_id)}
    return roles.Access(name, role_store.get(role_id), mine, remote_vis_map(), key_id)


def vis_options():
    """Auswahl fuer "Sichtbar für": Benutzer und Gruppen."""
    return {"users": [("user:" + n.lower(), n) for n in sorted(store.load(), key=str.lower)],
            "groups": [("group:" + gid, x.get("name", gid)) for gid, x in
                       sorted(load_groups().items(), key=lambda kv: kv[1].get("name", "").lower())]}


def vis_from_form(f):
    """Formular (vis_mode=all|some, vis=[kennungen]) bzw. API -> ("all" | [kennungen], fehler)."""
    if f.get("vis_mode") != "some":
        return "all", None
    raw = f.getlist("vis") if hasattr(f, "getlist") else str(f.get("vis") or "").split("\n")
    o = vis_options()
    valid = {k for k, _ in o["users"]} | {k for k, _ in o["groups"]}
    out = []
    for x in raw:
        x = x.strip()
        if not x:
            continue
        if x.startswith("user:"):
            x = x.lower()
        if x not in valid:
            return "all", i18n.t("„Sichtbar für“: {0} gibt es nicht (Form user:<Name> oder group:<ID>).", x)
        if x not in out:
            out.append(x)
    return out, None


def vis_text(vis):
    """Lesbare Liste fuer Anzeige und Audit."""
    if vis is None or vis == "all":
        return i18n.t("alle mit Recht")
    o = vis_options()
    names = dict(o["users"] + o["groups"])
    return ", ".join(names.get(x, x) for x in vis) or i18n.t("nur Admins und Besitzer")


def drop_principal(pid):
    """Benutzer oder Gruppe wurde geloescht: aus allen "Sichtbar für"-Listen entfernen."""
    with _lock:
        jobs = load_jobs()
        hit = False
        for j in jobs.values():
            if isinstance(j.get("visible_to"), list) and pid in j["visible_to"]:
                j["visible_to"].remove(pid)
                hit = True
        if hit:
            save_jobs(jobs)
    meta = DB.get_map("remote_meta")
    changed = False
    for m in meta.values():
        if isinstance(m.get("visible_to"), list) and pid in m["visible_to"]:
            m["visible_to"].remove(pid)
            changed = True
    if changed:
        DB.put_map("remote_meta", meta)
login_log = users.LoginLog(DB)
audit_log = audit.AuditLog(DB)
dash.set_audit_categories(audit.CATEGORIES)
geoip.init(CONFIG_DIR)
guard = ipguard.Guard(DB)
IPGUARD_OFF = os.environ.get("IPGUARD", "").lower() in ("0", "off", "false", "nein")


SETUP_TOKEN_FILE = os.path.join(CONFIG_DIR, "setup_token")
SETUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # ohne 0/O und 1/I
# Einmal-Code bei der Ersteinrichtung nur auf Wunsch (SETUP_TOKEN=true), z. B. wenn der Container vor dem ersten
# Admin schon aus dem Internet erreichbar ist. Standard: der erste Aufruf im Browser legt direkt den Admin an.
SETUP_TOKEN_ON = os.environ.get("SETUP_TOKEN", "").strip().lower() in ("1", "true", "yes", "on", "ja")


def setup_token(show=False):
    """Einmal-Code fuer die Ersteinrichtung (nur mit SETUP_TOKEN=true). Existiert nur, solange es keinen Benutzer gibt,
    und steht im Container-Log."""
    if store.load() or not SETUP_TOKEN_ON:
        try:
            os.remove(SETUP_TOKEN_FILE)
        except OSError:
            pass
        return None
    tok = ""
    try:
        with open(SETUP_TOKEN_FILE, encoding="utf-8") as f:
            tok = f.read().strip()
    except OSError:
        pass
    new = not tok
    if new:
        raw = "".join(secrets.choice(SETUP_ALPHABET) for _ in range(12))
        tok = "-".join(raw[i:i + 4] for i in range(0, 12, 4))
        with open(SETUP_TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(tok)
        os.chmod(SETUP_TOKEN_FILE, 0o600)
    if show or new:
        line = "=" * 62
        print(f"\n{line}\n  " + i18n.t("MirrorSync: Ersteinrichtung") + "\n  " +
              i18n.t("Web-GUI öffnen und diesen Einrichtungs-Code eingeben:") + f"\n\n      {tok}\n\n  " +
              i18n.t("(steht auch in config/setup_token, gilt bis der erste Admin angelegt ist)") + f"\n{line}\n", flush=True)
    return tok


def bootstrap_users():
    """Erster Start / Update von 1.1.x: Admin aus WEB_USER/WEB_PASS anlegen.
    ADMIN_RESET=true setzt Passwort und 2FA dieses Admins auf WEB_PASS zurueck (Notfall)."""
    all_users = store.load()
    if not all_users and WEB_PASS:
        all_users[WEB_USER] = users.new_user(WEB_PASS, "admin")
        store.save(all_users)
        print(f"Admin-Benutzer '{WEB_USER}' aus WEB_USER/WEB_PASS angelegt.", flush=True)
    elif os.environ.get("ADMIN_RESET", "").lower() in ("1", "true", "yes", "ja") and WEB_PASS:
        u = all_users.get(WEB_USER) or users.new_user(WEB_PASS, "admin")
        u.update(hash=users.hash_password(WEB_PASS), role="admin", totp_enabled=False, totp_secret="", disabled=False, disabled_by="", lock_from="", lock_until="", auto_lock_until="", fail_count=0,
                 backup_codes=[], sv=u.get("sv", 1) + 1)
        all_users[WEB_USER] = u
        store.save(all_users)
        audit_log.add("System", "user", "zurückgesetzt (ADMIN_RESET)", WEB_USER, detail="Passwort und 2FA")
        print(f"ADMIN_RESET: Passwort und 2FA von '{WEB_USER}' zurueckgesetzt. "
              "ADMIN_RESET jetzt wieder entfernen!", flush=True)


# Endpunkt -> benoetigtes Recht. None = nur angemeldet. Fehlende Endpunkte = nur angemeldet.
ENDPOINT_PERMS = {
    "run_tail": "jobs.logs", "schedules_ics": "jobs.view", "account_ical": None, "job_duplicates": "jobs.preview", "jobs_import": "jobs.create", "job_compare": "jobs.logs", "run_pdf": "jobs.logs", "maintenance_toggle": "system.maintenance", "job_preview": "jobs.preview", "job_preview_page": "jobs.preview", "update_apply": "system.update", "update_state": "system.update", "index": "jobs.view", "jobs_running": "jobs.view", "schedules": "jobs.view", "schedules_json": "jobs.view", "schedule_job": "jobs.edit", "schedule_chains": "jobs.edit", "show_log": "jobs.logs", "show_run": "jobs.logs", "download_run": "jobs.logs", "delete_job": "jobs.delete", "stop": "jobs.run",
    "job_notify_test": "jobs.notify", "job_pause": "jobs.edit",
    "remotes": "remotes.view", "test_remote": "remotes.test", "delete_remote": "remotes.delete",
    "duplicate_job": "jobs.create", "duplicate_remote": "remotes.create",
    "dashboard_page": None, "dashboard_save": None, "system_restart": "system.restart", "system_images": "system.update", "system_images_prune": "system.update",
    "auth_remote": "remotes.edit", "browse": "remotes.browse", "browse_list": "remotes.browse",
    "users_page": "users.view", "login_history": "users.view", "login_log_action": "users.manage", "user_unlock": "users.manage", "user_edit": "users.manage", "user_delete": "users.manage",
    "roles_page": "roles.manage", "role_edit": "roles.manage", "role_delete": "roles.manage", "role_restore": "roles.manage",
    "groups_page": "groups.manage", "group_edit": "groups.manage", "group_delete": "groups.manage",
    "general_settings": "system.settings", "security_settings": "system.settings", "updates_settings": "system.settings",
    "restart_settings": "system.settings", "logs_settings": "system.settings", "monitoring_settings": "system.settings",
    "network_settings": "system.settings", "mqtt_settings": "system.settings", "audit_page": "system.audit", "audit_export": "system.audit",
    "access_settings": "system.access", "access_block": "system.access", "access_unblock": "system.access",
    "job_approve": "jobs.approve", "job_hold_dismiss": "jobs.approve", "job_verify": "jobs.run", "job_restoretest": "jobs.run",
    "job_versions": "jobs.restore", "job_versions_restore": "jobs.restore", "job_versions_download": "jobs.restore",
    "job_usage": "jobs.preview", "job_storage": "jobs.logs", "jobgroups_page": "jobs.view", "jobgroup_save": "jobs.groups",
    "jobgroup_delete": "jobs.groups", "jobgroup_run": "jobs.run", "jobgroup_stop": "jobs.run", "stats_page": "jobs.view", "report_send": "notify.edit", "notify_test_all": "notify.edit",
    "changelog_page": None, "changelog_seen": None, "help_page": None, "welcome_page": None,
    "webhooks_settings": "system.webhooks", "bot_settings": "system.bot",
    "env_switch": None, "environments_settings": "envs.view", "environments_page": "envs.view", "environments_state": "envs.view", "windows_settings": "system.settings",
}


def endpoint_perm():
    ep, va, post = request.endpoint, request.view_args or {}, request.method == "POST"
    if ep == "edit_job":
        return ("jobs.edit" if post else "jobs.view") if va.get("job_id") else "jobs.create"
    if ep in ("run_job", "resync_job"):
        return "jobs.dryrun" if request.form.get("dry") == "1" else "jobs.run"
    if ep == "edit_remote":
        return "remotes.edit" if va.get("name") else "remotes.create"
    if ep == "remote_wizard":
        return "remotes.edit" if g.access.has("remotes.edit") else "remotes.create"
    if ep == "updates_settings" and post and request.form.get("check_only") and request.form.get("section") == "update" and not g.access.has("system.settings") \
            and g.access.has("system.update"):
        return "system.update"   # "Jetzt pruefen" aendert nichts, darf daher auch, wer aktualisieren darf
    if ep == "updates_settings" and not post and not g.access.has("system.settings") and g.access.has("system.update"):
        return "system.update"   # Selbst-Update ansehen und starten geht auch ohne Recht auf die Einstellungen
    if ep == "restart_settings" and not post and not g.access.has("system.settings") and g.access.has("system.restart"):
        return "system.restart"
    if ep == "settings_page":
        return "notify.edit" if post else "notify.view"
    if ep in ("language_settings", "language_file") and not post and not g.access.has("system.settings") and g.access.has("system.languages"):
        return "system.languages"   # Sprachdateien verwalten geht auch ohne Recht auf die Einstellungen
    if ep == "maintenance_settings":
        return "system.maintenance" if g.access.has("system.maintenance") else "system.settings"
    if ep == "jobs_bulk":
        return JOB_BULK.get(request.form.get("action"), "jobs.edit")
    if ep == "remotes_bulk":
        return REMOTE_BULK.get(request.form.get("action"), "remotes.edit")
    if ep == "files_op":
        return filemgr.OP_PERMS.get(va.get("op"), "files.edit")
    return ENDPOINT_PERMS.get(ep)


def scope_ok():
    """Beschraenkung der Rolle auf einzelne Aufgaben/Speicherorte pruefen."""
    va = request.view_args or {}
    acc = g.access
    if "job_id" in va and va["job_id"]:
        return acc.job_ok(va["job_id"], load_jobs().get(va["job_id"]))
    if request.endpoint in ("edit_remote", "remote_wizard", "test_remote", "delete_remote", "auth_remote", "duplicate_remote") and va.get("name"):
        return acc.remote_ok(va["name"])
    if request.endpoint == "browse":
        path = request.args.get("path", "").strip()
        return True if not path else acc.path_ok(path)
    return True


REQ2FA_MODES = ("off", "new", "all")


def require_2fa_mode():
    m = load_settings().get("require_2fa_mode")
    return m if m in REQ2FA_MODES else "off"


def must_2fa(u):
    """2FA ist fuer dieses Konto Pflicht: Haekchen am Benutzer oder global fuer alle."""
    return bool(u and (u.get("require_2fa") or require_2fa_mode() == "all"))


def needs_2fa(u):
    """2FA ist Pflicht, aber noch nicht eingerichtet."""
    return bool(u and not u.get("totp_enabled") and must_2fa(u))


def current_user():
    name = session.get("user")
    u = store.get(name) if name else None
    if u and session.get("sv") == u.get("sv", 1) and not users.inactive_reason(u):
        return name, u
    return None, None


def can(perm):
    acc = g.get("access")
    return bool(acc and acc.has(perm))


def role_name(rid):
    r = role_store.get(rid)
    return r["name"] if r else rid


app.jinja_env.globals.update(can=can, role_name=role_name)


@app.context_processor
def _badges():
    try:
        n = login_log.unacked() if can("users.view") else 0
    except Exception:   # noqa: BLE001
        n = 0
    try:
        mini = bool(g.get("user")) and (store.get(g.user) or {}).get("sidebar") == "mini"
    except Exception:   # noqa: BLE001
        mini = False
    return {"fail_badge": n, "side_mini": mini}


def _dt(v):
    """'2026-11-22T17:30' -> '22.11.2026 17:30'"""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}:\d{2})", v or "")
    return f"{m.group(3)}.{m.group(2)}.{m.group(1)} {m.group(4)}" if m else (v or "")


def _ua(v):
    """Kurzform des User-Agents: 'Firefox · Windows'."""
    v = v or ""
    browser = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                   ("Safari/", "Safari"), ("curl/", "curl")) if k in v), "")
    system = next((n for k, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                  ("Mac OS", "macOS"), ("Linux", "Linux")) if k in v), "")
    return " · ".join(x for x in (browser, system) if x) or v[:40]


app.jinja_env.filters.update(dt=datefmt.full, ua=_ua)


@app.before_request
def auth():
    g.user, g.role, g.access = None, None, roles.Access()
    br = request.environ.get("mirrorsync.bridge")
    if br:
        # Interner Aufruf aus der REST-API/MCP (api.gui): dieselbe Seite wie in der GUI, mit den Rechten des Keys.
        # Der Schluessel steht nur im WSGI-Environ und kann nicht per HTTP gesetzt werden.
        g.user, g.role, g.access, g.user_lang, g.api_key = br["user"], br["role"], br["access"], br["lang"], br["key"]
        g.owner = br.get("owner")
        g.bridge = br
        perm = endpoint_perm()
        if (perm and not g.access.has(perm)) or not scope_ok():
            br["out"]["denied"] = perm or "scope"
            return {"ok": False, "error": "Keine Berechtigung"}, 403
        return None
    if request.path == "/.well-known/assetlinks.json":   # oeffentlich: Android prueft damit die App (Passkeys)
        return None
    blocked = _ip_blocked()
    if blocked:
        return blocked
    if request.path.startswith(("/s/", "/calendar/", "/hook/", "/bot/discord", "/status/")):
        return None   # Freigabelinks, Kalender-Abo, Start-Webhooks, Statusseite: Token in der Adresse; Discord: Signatur (seit 1.58.0/1.59.0/1.61.4)
    if request.path.startswith(("/static", "/health/")) or request.path in ("/health", "/favicon.ico", "/metrics"):
        return None   # /health/jobs und /metrics pruefen den Zugriff selbst (API-Key, Sitzung oder freigegeben)
    if request.path.startswith(("/api/v1", "/mcp")) and not (request.cookies.get(app.config["SESSION_COOKIE_NAME"])
                                                            and session.get("env") and not request.headers.get("Authorization")
                                                            and request.path.startswith("/api/v1")
                                                            and not request.path.startswith("/api/v1/environments")):
        # REST-API und MCP: API-Key (Bearer). Ausnahme: GUI-Aufrufe der API, waehrend eine Umgebung gewaehlt ist
        if not store.load():
            return {"error": "MirrorSync ist noch nicht eingerichtet."}, 503
        return api.authenticate()
    if oauth.is_path(request.path) and request.path != "/oauth/authorize":
        return None   # OAuth fuer den MCP-Server: Beschreibung, Token, Registrierung (pruefen selbst, seit 1.63.0)
    ca = envs.central_auth()   # Zentrale bedient diese Instanz (Umgebungen, seit 1.60.0)
    if ca is not False:
        if ca is not None:
            return ca
        perm = endpoint_perm()
        if (perm and not g.access.has(perm)) or not scope_ok():
            return {"ok": False, "error": "Keine Berechtigung"}, 403
        return None
    lang_q = request.args.get("lang")
    if lang_q and i18n.valid(lang_q):
        session["lang"] = g.lang_cookie = lang_q   # Auswahl auf der Anmelde-/Einrichtungsseite, der Browser merkt sie sich
    if not store.load():
        # Noch kein Benutzer: Ersteinrichtung erzwingen
        return None if request.path == "/setup" else redirect(url_for("setup"))
    name, u = current_user()
    if name:
        g.user, g.role = name, u["role"]
        g.user_lang = _account_lang(u)
        g.access = make_access(name, u["role"])
    if request.path in PUBLIC:
        return None
    wants_json = request.path == "/browse" or request.headers.get("Accept", "").startswith("application/json")
    if not name:
        if wants_json:
            return {"ok": False, "error": "Nicht angemeldet"}, 401
        nxt = request.full_path.rstrip("?") if request.method == "GET" else "/"
        return redirect(url_for("login", next=nxt) if nxt != "/" else url_for("login"))
    if needs_2fa(u) and not (request.path == "/logout" or request.path.startswith("/account")):
        # 2FA ist fuer dieses Konto Pflicht: bis sie eingerichtet ist, nur "Mein Konto" und Abmelden
        if wants_json:
            return {"ok": False, "error": i18n.t("Bitte zuerst die Zwei-Faktor-Anmeldung einrichten (Einstellungen → Mein Konto).")}, 403
        return redirect(url_for("account"))
    if "env_init" not in session:   # Standard-Umgebung einmal pro Anmeldung waehlen (seit 1.60.2)
        session["env_init"] = 1
        de = load_settings().get("env_default") or ""
        if de and not session.get("env") and g.access.has("envs.view") and envs.get(de) and request.method == "GET":
            session["env"] = de
    px = envs.maybe_proxy()   # gewaehlte Umgebung: Anfrage dorthin weiterreichen (seit 1.60.0)
    if px is not None:
        return px
    perm = endpoint_perm()
    if (perm and not g.access.has(perm)) or not scope_ok():
        if wants_json:
            return {"ok": False, "error": "Keine Berechtigung"}, 403
        return render_template("denied.html", perm=roles.PERM_LABELS.get(perm)), 403
    return None


def _client_ip():
    """Adresse des Browsers. X-Forwarded-For nur, wenn ein Reverse-Proxy eingestellt ist (sonst faelschbar).
    Genommen wird der letzte Eintrag, den der eigene Proxy angehaengt hat."""
    ip = request.remote_addr or ""
    if load_settings().get("trust_proxy"):
        fwd = [x.strip() for x in request.headers.get("X-Forwarded-For", "").split(",") if x.strip()]
        ip = fwd[-1] if fwd else (request.headers.get("X-Real-IP", "").strip() or ip)
    return ip


def _country_iso(ip):
    return geoip.locate(ip).get("iso", "")


def _ip_blocked():
    """Zugriffsschutz nach IP. Liefert eine 403-Antwort oder None."""
    if IPGUARD_OFF or request.path == "/health":
        return None
    ip = _client_ip()
    verdict = guard.check(ip, _country_iso)
    if not verdict:
        return None
    reason, rule = verdict
    guard.hit(rule)
    if request.method == "POST" and request.path in ("/login", "/login/2fa"):
        _record_login(request.form.get("user", "").strip() or session.get("pending", ""), False, f"IP gesperrt ({reason})",
                      count=False)
    html = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Gesperrt</title>"
            f"<body style='font:15px system-ui;display:grid;place-items:center;min-height:90vh;margin:0;background:#f6f7f9;color:#0f172a'>"
            f"<div style='max-width:420px;padding:24px;background:#fff;border:1px solid #e5e7eb;border-radius:12px'>"
            f"<h2 style='margin-top:0'>🚫 Zugriff gesperrt</h2><p>Von deiner Adresse <code>{Markup.escape(ip)}</code> ist kein Zugriff "
            f"auf MirrorSync erlaubt ({Markup.escape(reason)}).</p></div>")
    return html, 403


# ---------------------------------------------------------------- Audit-Log
def _remotes_snapshot():
    cp = configparser.RawConfigParser(strict=False)
    try:
        cp.read(RCLONE_CONF, encoding="utf-8")
    except (configparser.Error, OSError):
        return {}
    return {sec: dict(cp.items(sec)) for sec in cp.sections()}


def _remotes_audit():
    snap = _remotes_snapshot()
    for name, vis in remote_vis_map().items():
        if name in snap and vis != "all":
            snap[name]["visible_to"] = vis_text(vis)
    return snap


def _groups_audit():
    out = {}
    for gid, x in load_groups().items():
        out[gid] = dict(x, members=", ".join(x.get("members") or []),
                        keys=", ".join((DB.get("apikey", k) or {}).get("name", k) for k in x.get("keys") or []))
    return out


def _keys_audit():
    keep = ("name", "role", "expires", "ips", "disabled", "lock_from", "lock_until", "windows", "lang", "central")
    out = {kid: {x: k.get(x) for x in keep} for kid, k in DB.get_map("apikey").items()}
    for v in out.values():
        v["windows"] = api.windows_text(v.get("windows")) if v.get("windows") else ""
    return out


AUDIT_SNAP = {
    "apikey": _keys_audit,
    "group": _groups_audit,
    "job": lambda: {k: (dict(v, visible_to=vis_text(v["visible_to"])) if "visible_to" in v else v) for k, v in load_jobs().items()},
    "remote": _remotes_audit, "user": lambda: store.load(), "role": lambda: role_store.load(),
    "settings": lambda: {"Einstellungen": load_settings()}, "access": lambda: {"Zugriff": guard.load()},
}
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
# Endpunkt -> Datenbereiche, deren Vorher/Nachher verglichen werden
AUDIT_EP = {
    "edit_job": ["job"], "delete_job": ["job"], "job_pause": ["job"], "schedule_job": ["job"], "schedule_chains": ["job"],
    "edit_remote": ["remote"], "remote_wizard": ["remote"], "auth_remote": ["remote"], "delete_remote": ["remote"],
    "duplicate_job": ["job"], "duplicate_remote": ["remote"], "jobs_bulk": ["job"], "remotes_bulk": ["remote"],
    "settings_page": ["settings"], "general_settings": ["settings"], "security_settings": ["settings"],
    "updates_settings": ["settings"], "restart_settings": ["settings"], "logs_settings": ["settings"],
    "monitoring_settings": ["settings"], "network_settings": ["settings"], "mqtt_settings": ["settings"],
    "access_settings": ["access"], "access_block": ["access"], "access_unblock": ["access"],
    "role_edit": ["role"], "role_delete": ["role", "user"], "role_restore": ["role"], "user_edit": ["user", "group"], "user_delete": ["user", "group"],
    "group_edit": ["group"], "group_delete": ["group"], "api_key_edit": ["apikey", "group"],
    "user_unlock": ["user"], "account": ["user"], "setup": ["user"], "backup_settings": ["settings"],
}
# Aktionen, die ohne Datenaenderung protokolliert werden
AUDIT_ACTIONS = {
    "run_job": ("run", "gestartet"), "resync_job": ("run", "neu zusammengeführt (Zwei-Wege)"), "stop": ("run", "gestoppt"), "test_remote": ("remote", "Verbindung getestet"),
    "user_unlock": ("user", "entsperrt"), "dashboard_save": ("user", "Dashboard angepasst"), "login_log_action": ("login", "Anmeldeverlauf bearbeitet"),
}
SECTION_NAMES = {"settings_page": "Benachrichtigungen", "general_settings": "Allgemein"}


def _browser(ua):
    ua = ua or ""
    for name, key in (("Edge", "Edg/"), ("Firefox", "Firefox/"), ("Chrome", "Chrome/"), ("Safari", "Safari/")):
        if key in ua:
            os_ = next((o for o, k in (("Windows", "Windows"), ("Android", "Android"), ("iOS", "iPhone"), ("iPadOS", "iPad"),
                                       ("macOS", "Mac OS"), ("Linux", "Linux")) if k in ua), "")
            return f"{name}{' · ' + os_ if os_ else ''}"
    return ua[:80]


def _request_info():
    """Woher kam die Aktion? Fuer die Detailansicht im Audit-Log."""
    try:
        if not request:
            return {}
        path = request.path
    except RuntimeError:
        return {}
    br = g.get("bridge")
    if br is not None:
        via = br.get("via") or "REST-API"
    elif g.get("central"):
        via = f"Zentrale ({g.get('central_from') or '?'}, {g.central})"
    elif g.get("api_key") or path.startswith(("/api/", "/mcp")):
        via = "MCP" if path.startswith("/mcp") else "REST-API"
    else:
        via = "Weboberfläche"
    info = {"Über": via, "Anfrage": f"{request.method} {path}"}
    if via == "Weboberfläche":
        info["Browser"] = _browser(request.headers.get("User-Agent"))
    return info


def audit_add(cat, action, target="", changes=None, detail="", user=None, info=None):
    try:
        ip = _client_ip() if request else ""
    except RuntimeError:
        ip = ""
    loc = geoip.locate(ip) if ip else {"flag": "", "name": ""}
    if user is None:
        user = g.get("user") if request else None
    try:
        audit_log.add(user or "System", cat, action, target, changes, detail, ip, loc.get("flag", ""), loc.get("name", ""),
                      info=dict(_request_info(), **(info or {})))
    except Exception as e:   # Audit darf nie eine Aktion verhindern
        print(f"Audit-Log nicht schreibbar: {e}", flush=True)
    autobackup_changed(cat, action)


@app.before_request
def _audit_before():
    if request.method in WRITE_METHODS and request.endpoint in AUDIT_EP:
        g.audit_snap = {c: json.loads(json.dumps(AUDIT_SNAP[c]())) for c in AUDIT_EP[request.endpoint]}


def _audit_target(kind, key, obj):
    if kind in ("job", "role", "group", "apikey"):
        return (obj or {}).get("name") or key
    return key


@app.after_request
def _audit_after(resp):
    ep = request.endpoint
    if request.method not in WRITE_METHODS or resp.status_code >= 400 or g.get("env_proxied"):
        return resp
    try:
        logged = False
        for kind, before in (g.get("audit_snap") or {}).items():
            after = AUDIT_SNAP[kind]()
            cat = "schedule" if ep and ep.startswith("schedule") else ("api" if kind == "apikey" else kind)
            for key in sorted(set(before) | set(after)):
                a, b = before.get(key), after.get(key)
                if a == b:
                    continue
                if kind in ("settings", "access"):
                    ch = audit.diff(a, b, kind)
                    if ch:
                        audit_add(cat, "geändert", SECTION_NAMES.get(ep, key), ch)
                        logged = True
                elif a is None:
                    audit_add(cat, "angelegt", _audit_target(kind, key, b), audit.diff({}, b, kind),
                              user=key if ep == "setup" else None)
                    logged = True
                elif b is None:
                    det = f"{a.get('source', '')} → {a.get('dest', '')}" if kind == "job" else \
                        (f"Typ {a.get('type', '')}" if kind == "remote" else (f"Rolle {a.get('role', '')}" if kind == "user" else ""))
                    audit_add(cat, "gelöscht", _audit_target(kind, key, a), audit.diff(a, {}, kind), detail=det)
                    logged = True
                else:
                    ch = audit.diff(a, b, kind)
                    if ch:
                        who = "eigenes Konto" if ep == "account" else ""
                        audit_add(cat, "geändert", _audit_target(kind, key, b), ch, detail=who)
                        logged = True
        if not logged and ep in AUDIT_ACTIONS:
            cat, action = AUDIT_ACTIONS[ep]
            va = request.view_args or {}
            target, detail, info = va.get("job_id") or va.get("name") or "", "", {}
            if "job_id" in va:
                jj = load_jobs().get(va["job_id"], {})
                target = jj.get("name", target)
                if jj:
                    info = {"Aufgabe-ID": va["job_id"], "Art": "Zwei-Wege-Sync" if is_bisync(jj) else "Spiegeln",
                            "Quelle" if not is_bisync(jj) else "Seite A": jj.get("source", ""),
                            "Ziel" if not is_bisync(jj) else "Seite B": effective_dest(jj),
                            "Lauf": _current_run.get(va["job_id"], "")}
            if ep == "run_job" and request.form.get("dry") == "1":
                action = "Testlauf gestartet"
            if ep == "login_log_action":
                detail = {"ack": "bestätigt", "delete": "gelöscht"}.get(request.form.get("action"), request.form.get("action", ""))
            audit_add(cat, action, target, detail=detail, info=info)
    except Exception as e:   # noqa: BLE001 - Audit darf nie eine Aktion verhindern
        print(f"Audit-Fehler: {e}", flush=True)
    return resp


def _record_login(name, ok, reason="", count=True):
    ip = _client_ip()
    loc = geoip.locate(ip)
    ua = request.headers.get("User-Agent", "")[:160]
    login_log.add(user=name[:64], ok=ok, reason=reason, ip=ip, iso=loc["iso"], country=loc["name"],
                  flag=loc["flag"], ua=ua)
    audit_add("login", "angemeldet" if ok else "Anmeldung fehlgeschlagen", name[:64], detail=reason, user=name[:64] or "?")
    if not ok and not reason.startswith("Konto für") and not reason.startswith("Konto deaktiviert, bis"):
        _notify_fail(name[:64], reason, ip, loc)
        _bell_login_fail(name[:64], reason, ip, loc)
    if not ok and count and not IPGUARD_OFF:
        hit = guard.register_fail(ip)
        if hit:
            net, until = hit
            how = f"bis {_dt(until)}" if until else "dauerhaft"
            login_log.add(user=name[:64], ok=False, reason=f"IP {net} automatisch gesperrt ({how})", ip=ip, iso=loc["iso"],
                          country=loc["name"], flag=loc["flag"], ua=ua)
            audit_add("access", "IP automatisch gesperrt", net, detail=f"{how}, zuletzt Benutzer „{name[:64]}“", user="System")
            bell.add("ip_block", i18n.t("🚫 IP {0} gesperrt", net, lang=i18n.default_lang),
                     i18n.t("{0} {1}, {2}, zuletzt Benutzer „{3}“", loc.get("flag", ""), loc.get("name", ""), how, name[:64], lang=i18n.default_lang),
                     link="/settings/access#blocklist")
            if guard.load().get("notify"):
                st = load_settings()
                ev = notify.event(st, "ip_block", {"ip": net, "land": loc["name"], "flagge": loc["flag"],
                                                   "wie_lange": how, "benutzer": name},
                                  status="ipblock", job="Anmeldung", source=ip, dest=name)
                ev["errors"] = [ev["message"]]
                threading.Thread(target=notify.send, args=(st, ev), daemon=True).start()
    return ip, loc


_bell_fails = {"n": 0, "at": 0, "lines": []}


def _bell_login_fail(name, reason, ip, loc):
    """Fehlversuche in der Glocke sammeln: innerhalb von 15 Minuten eine Meldung mit Zaehler."""
    now = time.time()
    if now - _bell_fails["at"] > 900:
        _bell_fails.update(n=0, lines=[])
    _bell_fails["n"] += 1
    _bell_fails["at"] = now
    _bell_fails["lines"] = (_bell_fails["lines"] + [f"{time.strftime('%H:%M:%S')} {name or '?'} · {ip} {loc.get('flag', '')} {loc.get('name', '')}: {reason}".strip()])[-10:]
    n = _bell_fails["n"]
    bell.add("login_fail", i18n.t("⚠️ {0} fehlgeschlagene Anmeldungen", n, lang=i18n.default_lang) if n > 1
             else i18n.t("⚠️ Fehlgeschlagene Anmeldung", lang=i18n.default_lang), "\n".join(_bell_fails["lines"]),
             link="/users/log", merge_minutes=15)


INACTIVE_TEXT = {"deaktiviert": "Dieses Konto ist deaktiviert.", "gesperrt": "Dieses Konto ist zurzeit gesperrt."}


def lock_limits():
    st = load_settings()
    try:
        attempts = max(0, min(100, int(st.get("lock_attempts") or 0)))
    except ValueError:
        attempts = 5
    try:
        minutes = max(0, min(525600, int(st.get("lock_minutes") or 0)))
    except ValueError:
        minutes = 15
    return attempts, minutes, fail_notify_mode(st) != "off"


def fail_notify_mode(st=None):
    """off / lock (nur bei Sperre) / every (jeder Fehlversuch, gedrosselt). Alte Einstellung lock_notify uebernehmen."""
    st = st or load_settings()
    mode = st.get("fail_notify") or ("lock" if st.get("lock_notify") else "off")
    return mode if mode in ("off", "lock", "every") else "lock"


_fail_note = {"last": 0, "pending": []}


def _notify_fail(name, reason, ip, loc):
    """Fehlversuch melden, hoechstens einmal pro Drosselzeit; dazwischen Gesammeltes kommt mit der naechsten Meldung."""
    st = load_settings()
    if fail_notify_mode(st) != "every":
        return
    try:
        gap = max(1, int(st.get("fail_notify_minutes") or 15)) * 60
    except ValueError:
        gap = 900
    line = f"{time.strftime('%H:%M:%S')} {name or '?'} von {ip} {loc.get('flag', '')} {loc.get('name', '')}: {reason}".strip()
    with _lock:
        _fail_note["pending"].append(line)
        wait = gap - (time.time() - _fail_note["last"])
        if wait > 0:
            if not _fail_note.get("timer"):   # Gesammeltes nach Ablauf der Drosselzeit nachschicken
                t = threading.Timer(wait + 1, _flush_fail_notes)
                t.daemon = True
                _fail_note["timer"] = t
                t.start()
            return
    _send_fail_notes(st, gap)


def _flush_fail_notes():
    _fail_note["timer"] = None
    st = load_settings()
    if _fail_note["pending"] and fail_notify_mode(st) == "every":
        try:
            gap = max(1, int(st.get("fail_notify_minutes") or 15)) * 60
        except ValueError:
            gap = 900
        _send_fail_notes(st, gap)


def _send_fail_notes(st, gap):
    with _lock:
        lines, _fail_note["pending"], _fail_note["last"] = _fail_note["pending"], [], time.time()
    if not lines:
        return
    ip = lines[-1].split(" von ", 1)[-1].split(" ", 1)[0]
    name = lines[-1].split(" ", 2)[1] if len(lines[-1].split(" ")) > 1 else ""
    liste = "\n".join(lines[-20:]) + (f"\n… und {len(lines) - 20} weitere" if len(lines) > 20 else "")
    ev = notify.event(st, "login_fail", {"anzahl": str(len(lines)), "anmeldungen": "Anmeldung" if len(lines) == 1 else "Anmeldungen",
                                         "liste": liste, "benutzer": name, "ip": ip, "pause": str(gap // 60)},
                      status="login", job="Anmeldung", source=ip, dest=name, errors=lines[-5:])
    threading.Thread(target=notify.send, args=(st, ev), daemon=True).start()


def _locked():
    """Bremse pro IP-Adresse (zusaetzlich zur Sperre pro Konto)."""
    attempts = lock_limits()[0] or 5
    count, since = _failed.get(_client_ip(), (0, 0))
    return count >= max(attempts, 3) and time.time() - since < 300


def _account_fail(name):
    """Fehlversuch fuer ein bestehendes Konto zaehlen und es ggf. sperren."""
    attempts, minutes, notify_admin = lock_limits()
    with users._lock:
        all_users = store.load()
        u = all_users.get(name)
        if not u:
            return
        u["fail_count"] = u.get("fail_count", 0) + 1
        locked = None
        if attempts and u["fail_count"] >= attempts:
            last_admin = name in users.permanent_admins(all_users) and not users.permanent_admins(all_users, except_name=name)
            if minutes or last_admin:
                until = datetime.datetime.now() + datetime.timedelta(minutes=minutes or 15)
                u["auto_lock_until"] = until.strftime("%Y-%m-%dT%H:%M")
                locked = f"für {minutes or 15} Minuten gesperrt (bis {until:%d.%m.%Y %H:%M})"
                if not minutes:
                    locked += ", nicht dauerhaft, weil es der letzte Admin ist"
            else:
                u.update(disabled=True, disabled_by="Fehlversuche")
                locked = "deaktiviert, bis ein Admin es wieder aktiviert"
            u["fail_count"] = 0
            u["sv"] = u.get("sv", 1) + 1
        store.save(all_users)
    if locked:
        ip, loc = _record_login(name, False, f"Konto {locked}", count=False)
        bell.add("account_lock", i18n.t("🔒 Konto „{0}“ gesperrt", name, lang=i18n.default_lang),
                 i18n.t("Konto {0}. Zuletzt von {1}.", locked, ip, lang=i18n.default_lang), link="/users")
        if notify_admin:
            st = load_settings()
            ev = notify.event(st, "account_lock", {"benutzer": name, "sperre": locked, "versuche": str(attempts), "ip": ip,
                                                   "land": loc.get("name", ""), "flagge": loc.get("flag", "")},
                              status="lock", job="Anmeldung", source=ip, dest=name)
            ev["errors"] = [ev["message"]]
            threading.Thread(target=notify.send, args=(st, ev), daemon=True).start()


def _fail():
    ip = _client_ip()
    count, since = _failed.get(ip, (0, 0))
    time.sleep(1)
    _failed[ip] = (count + 1 if time.time() - since < 300 else 1, time.time())


def safe_back(url, default="/"):
    """Nur eigene Pfade als Ruecksprung (gegen Open Redirect, seit 1.60.7). Abgelehnt werden fremde Hosts, Schemata,
    Backslashes ("/\\host" behandeln Browser wie "//host") und Steuerzeichen (Browser entfernen Tab/Zeilenumbruch)."""
    url = str(url or "")
    if not url.startswith("/") or url.startswith("//") or "\\" in url or any(ord(c) < 32 or ord(c) == 127 for c in url):
        return default
    parts = urllib.parse.urlsplit(url)
    if parts.scheme or parts.netloc:
        return default
    return url


def _finish_login(name, u, remember, method="Passwort"):
    _failed.pop(_client_ip(), None)
    ip, loc = _record_login(name, True, method)
    nxt = session.get("next") or "/"
    session.clear()
    session["user"], session["sv"] = name, u.get("sv", 1)
    # Wann und wie angemeldet: Zustimmen fuer KI-Programme verlangt eine frische Anmeldung mit zweitem Faktor
    session["auth_at"], session["auth_strong"] = int(time.time()), "2FA" in method or "Backup-Code" in method or method.startswith("Passkey")
    session.permanent = bool(remember)
    store.update(name, fail_count=0, last_login=time.strftime("%Y-%m-%d %H:%M"), last_ip=ip, last_country=loc["name"],
                 last_flag=loc["flag"])
    return redirect(safe_back(nxt))


@app.route("/setup", methods=["GET", "POST"])
def setup():
    if store.load():
        return redirect(url_for("login"))
    err = None
    token = setup_token()
    if request.method == "POST" and _locked():
        err = "Zu viele Fehlversuche. Bitte 5 Minuten warten."
    elif request.method == "POST":
        name, pw = request.form.get("user", "").strip(), request.form.get("password", "")
        typed = re.sub(r"[^A-Z0-9]", "", request.form.get("token", "").upper())
        if SETUP_TOKEN_ON and (not token or not hmac.compare_digest(typed, token.replace("-", ""))):
            _fail()
            print(f"Ersteinrichtung: falscher Einrichtungs-Code von {_client_ip()}", flush=True)
            err = "Einrichtungs-Code falsch. Er steht im Container-Log (docker logs mirrorsync)."
        elif not users.valid_name(name):
            err = "Benutzername: 1-32 Zeichen, Buchstaben, Ziffern, - _ . @"
        elif pw != request.form.get("password2", ""):
            err = "Die Passwörter stimmen nicht überein."
        else:
            err = pw_problem(pw)
        if not err:
            with users._lock:
                if store.load():   # jemand war schneller
                    return redirect(url_for("login"))
                lang = request.form.get("language") if i18n.valid(request.form.get("language") or "") else i18n.current()
                st = load_settings()
                st["language"] = lang
                save_settings(st)
                i18n.default_lang = lang
                store.save({name: dict(users.new_user(pw, "admin"), lang=lang)})
            setup_token()   # Code ist verbraucht
            resp = _finish_login(name, store.get(name), True, "Ersteinrichtung")
            session["welcome"] = True
            return redirect(url_for("account"))
    return render_template("login.html", mode="setup", err=err, user=request.form.get("user", ""),
                           token_typed=request.form.get("token", ""), need_token=SETUP_TOKEN_ON)


@app.route("/login", methods=["GET", "POST"])
def login():
    err = None
    if request.method == "GET" and request.args.get("next"):
        session["next"] = request.args["next"]
    if _locked():
        err = "Zu viele Fehlversuche. Bitte 5 Minuten warten."
        if request.method == "POST":
            _record_login(request.form.get("user", "").strip(), False, "gesperrt (zu viele Fehlversuche)", count=False)
    elif request.method == "POST":
        typed, pw = request.form.get("user", "").strip(), request.form.get("password", "")
        name = store.find(typed) or typed   # Gross-/Kleinschreibung egal
        u = store.get(name)
        why = users.inactive_reason(u) if u else None
        if users.check_password(u, pw) and why:
            _record_login(name, False, f"Konto {why}")
            err = INACTIVE_TEXT[why]
        elif users.check_password(u, pw):
            if u.get("totp_enabled"):
                nxt = session.get("next")
                session.clear()
                session.update(pending=name, pending_at=time.time(), remember=bool(request.form.get("remember")))
                if nxt:
                    session["next"] = nxt
                return redirect(url_for("login_2fa"))
            return _finish_login(name, u, request.form.get("remember"))
        else:
            if not u:
                users.check_password({"hash": _DUMMY_HASH}, pw)  # gleiche Laufzeit fuer unbekannte Namen
            _record_login(name, False, "Passwort falsch" if u else "unbekannter Benutzer")
            if u:
                _account_fail(name)
            _fail()
            err = "Benutzername oder Passwort falsch."
    return render_template("login.html", mode="login", err=err, user=request.form.get("user", ""), pk_off=bool(_pk_rp()[2]),
                           for_mcp=str(session.get("next") or "").startswith("/oauth/authorize"))


_DUMMY_HASH = users.hash_password(secrets.token_hex(8))


@app.route("/login/2fa", methods=["GET", "POST"])
def login_2fa():
    name = session.get("pending")
    if not name or time.time() - session.get("pending_at", 0) > 300:
        session.pop("pending", None)
        return redirect(url_for("login"))
    u = store.get(name)
    if not u or not u.get("totp_enabled") or users.inactive_reason(u):
        return redirect(url_for("login"))
    err = None
    if _locked():
        err = "Zu viele Fehlversuche. Bitte 5 Minuten warten."
    elif request.method == "POST":
        code = request.form.get("code", "").strip()
        with users._lock:   # Pruefen und Verbrauchen in einem Schritt: derselbe Code gilt nur einmal (seit 1.60.7)
            u = store.get(name) or u
            counter = users.verify_totp(u["totp_secret"], code, u.get("totp_last", 0))
            if counter:
                store.update(name, totp_last=counter)
            rest = None if counter else users.use_backup_code(u, code)
            if rest is not None:
                store.update(name, backup_codes=rest)
        if counter:
            return _finish_login(name, u, session.get("remember"), "Passwort + 2FA")
        if rest is not None:
            session["backup_left"] = len(rest)
            resp = _finish_login(name, u, session.get("remember"), "Passwort + Backup-Code")
            session["flash"] = f"Backup-Code verwendet. Noch {len(rest)} übrig." + (
                " Bitte unter „Mein Konto“ neue erzeugen." if len(rest) < 3 else "")
            return resp
        _record_login(name, False, "2FA-Code falsch")
        _account_fail(name)
        _fail()
        err = "Code ungültig."
    return render_template("login.html", mode="2fa", err=err, user=name)


@app.route("/logout", methods=["GET", "POST"])
def logout():
    if g.get("user"):
        audit_add("login", "abgemeldet", g.user)
    session.clear()
    return redirect(url_for("login"))


AUDIT_PAGE = 200


def _audit_filters():
    a = request.args
    day = lambda v: v if re.match(r"^\d{4}-\d{2}-\d{2}$", v or "") else ""
    return {"cat": a.get("cat", "") if a.get("cat", "") in audit.CATEGORIES else "", "user": a.get("user", "").strip()[:64],
            "q": a.get("q", "").strip()[:200], "day_from": day(a.get("from", "")), "day_to": day(a.get("to", ""))}


@app.get("/audit")
def audit_page():
    f = _audit_filters()
    entries = audit_log.query(**f)
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    pages = max(1, (len(entries) + AUDIT_PAGE - 1) // AUDIT_PAGE)
    page = min(page, pages)
    args = {k: v for k, v in request.args.items() if k != "page" and v}
    return render_template("audit.html", entries=entries[(page - 1) * AUDIT_PAGE:page * AUDIT_PAGE], total=len(entries),
                           page=page, pages=pages, f=f, args=args, cats=audit.CATEGORIES, users=audit_log.users(),
                           keep=load_settings().get("audit_keep_days", "365"))


@app.get("/audit/export.csv")
def audit_export():
    f = _audit_filters()
    entries = audit_log.query(**f)
    audit_add("system", "Audit-Log exportiert", "CSV", detail=f"{len(entries)} Einträge")
    from flask import Response
    return Response(audit.to_csv(entries), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=mirrorsync-audit-{time.strftime('%Y%m%d-%H%M')}.csv"})


@app.get("/favicon.ico")
def favicon():
    return app.send_static_file("favicon.ico")


@app.get("/.well-known/assetlinks.json")
def android_assetlinks():
    """Digital Asset Links fuer die Android-App (Passkeys in der App)."""
    return flask.Response(json.dumps(passkeys.assetlinks(), indent=2), mimetype="application/json")


@app.get("/health")
def health():
    return {"status": "ok", "version": VERSION}


@app.get("/")
def index():
    jobs = load_jobs()
    if not jobs and not session.get("wizard_seen") and g.access.has("jobs.create") and not request.args and not list_remotes():
        return redirect(url_for("welcome_page"))   # neue Installation: einmal den Einrichtungs-Assistenten zeigen (seit 1.59.0)
    settings = load_settings()
    visible = {jid: j for jid, j in jobs.items() if g.access.job_ok(jid, j)}
    children = {}
    for jid, j in visible.items():
        if trigger_of(j) == "after" and j.get("after_job") in visible and j.get("after_job") != jid:
            children.setdefault(j["after_job"], []).append(jid)
    by_name = lambda jid: visible[jid]["name"].lower()
    roots = sorted((jid for jid in visible if not any(jid in c for c in children.values())), key=by_name)
    order, seen = [], set()

    def walk(jid, depth):
        if jid in seen:
            return
        seen.add(jid)
        order.append((jid, depth))
        for c in sorted(children.get(jid, []), key=by_name):
            walk(c, depth + 1)
    for r in roots:
        walk(r, 0)
    for jid in sorted(visible, key=by_name):   # Reste (z. B. Kreis aus alten Daten)
        walk(jid, 0)
    rows = []
    for job_id, depth in order:
        job = visible[job_id]
        trig = trigger_of(job)
        parent = jobs.get(job.get("after_job")) if trig == "after" else None
        rows.append(dict(job, id=job_id, eff_dest=effective_dest(job), running=job_id in _running, next_run=next_run(job_id),
                         n_excludes=len(exclude_list(job)), engine_eff=engines.engine_of(job), n_select=len(selection_list(job)), notify_summary=notify.describe(settings, job),
                         trig=trig, depth=min(depth, 4), parent_name=parent["name"] if parent else None,
                         followers=[visible[c]["name"] for c in sorted(children.get(job_id, []), key=by_name)],
                         schedule_text=cron_text(job.get("schedule", "")),
                         live_text=live_text(job) if trig == "live" else "", is_paused=is_paused(job),
                         pause_text=pause_text(job), window_text=timewin.describe(job.get("window"), i18n.translate),
                         window_open=(lambda t: datefmt.short(t) if t else "")(timewin.next_open(job.get("window"))) if job.get("window_wait") and job.get("window") else "",
                         live_full_text=live_full_text(job) if trig == "live" else "",
                         direction="bisync" if is_bisync(job) else "mirror", tags=job_tags(job), queued=queue_pos(job_id),
                         n_dests=len(extra_dests(job)), size_text=size_text(job), dest_rows=target_status_view(job), restore_text=restore_sched_text(job),
                         failed_dests=failed_targets(job) if job_id not in _running else [], forecast_text=runforecast.short(job),
                         **next_start_view(jobs, job_id)))
    tag = request.args.get("tag", "").strip()
    if tag:
        rows = [r for r in rows if tag.lower() in [t.lower() for t in r["tags"]]]
    grps = groups_view(g.access)
    return render_template("index.html", jobs=rows, auto_refresh=bool(_running) or bool(_queue), tags=all_tags(visible), tag=tag, groups=grps,
                           maint=maintenance_state(settings), queue=queue_view(g.access.job_ok), max_par=max_parallel(settings),
                           favs=routes161.favorites())


def size_text(job):
    lo, hi = size_flag(job.get("min_size")), size_flag(job.get("max_size"))
    if lo and hi:
        return f"{lo}–{hi}"
    if lo:
        return f"≥ {lo}"
    if hi:
        return f"≤ {hi}"
    return ""


# ---------------------------------------------------------------- Dashboard
_BOOT = time.time()


def _dash_key():
    return (g.get("user") or "").strip() or "?"


def dashboard_tabs():
    return dash.tabs_for(DB.get("dashboard", _dash_key()), g.access.has, i18n.translate)


def dashboard_tab(tab_id=None):
    """(tabs, aktueller Tab). Unbekannte ID = erster Tab."""
    tabs = dashboard_tabs()
    return tabs, next((t for t in tabs if t["id"] == tab_id), tabs[0])


def dashboard_layout(tab_id=None):
    return dashboard_tab(tab_id)[1]["tiles"]


def _uptime_text(sec):
    d, rest = divmod(int(sec), 86400)
    h, rest = divmod(rest, 3600)
    m = rest // 60
    return (i18n.t("{0} Tg. {1} Std.", d, h) if d else i18n.t("{0} Std. {1} Min.", h, m) if h else i18n.t("{0} Min.", m))


_DSTATUS = {"ok": "OK", "fehler": "Fehler", "laeuft": "läuft", "gestoppt": "gestoppt", "paused": "pausiert", "freigabe": "Freigabe nötig",
            "off": "ausgeschaltet", "never": "noch nie gelaufen", "fail": "fehlgeschlagen", "warn": "Hinweis", "info": "OK"}


def _dstatus(k):
    return i18n.translate(_DSTATUS.get(k, k or "–"))


def _dcut(filters):
    days = dash.PERIOD_DAYS.get(filters.get("period"))
    return (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S") if days else ""


class _DashCtx:
    """Daten, die mehrere Kacheln brauchen, nur einmal pro Anfrage laden."""
    def __init__(self):
        self._jobs = None

    @property
    def jobs(self):
        if self._jobs is None:
            all_jobs = load_jobs()
            self.all_jobs = all_jobs
            self._jobs = {jid: j for jid, j in all_jobs.items() if g.access.job_ok(jid, j)}
        return self._jobs

    def pick(self, filters):
        sel = filters.get("jobs")
        return {jid: j for jid, j in self.jobs.items() if not sel or jid in sel}


def _job_state(jid, j):
    if jid in _running:
        return "laeuft"
    if j.get("last_status") == "fehler":
        return "fehler"
    if is_paused(j):
        return "paused"
    if j.get("last_status") in ("ok", "gestoppt"):
        return j["last_status"]
    if not j.get("enabled") and trigger_of(j) != "manual":
        return "off"
    return "never" if not j.get("history") else (j.get("last_status") or "ok")


def _src_overview(c, f):
    jobs = c.jobs
    try:
        text = open(RCLONE_CONF, encoding="utf-8").read()
        n_rem = len([n for n in re.findall(r"(?m)^\[(.+?)\]", text) if g.access.remote_ok(n)])
    except OSError:
        n_rem = 0
    n_fail = sum(1 for j in jobs.values() if j.get("last_status") == "fehler")
    t = i18n.translate
    return [{"label": t("Aufgaben"), "value": len(jobs), "link": "/"},
            {"label": t("eingeschaltet"), "value": sum(1 for j in jobs.values() if j.get("enabled")), "link": "/"},
            {"label": t("laufen"), "value": sum(1 for jid in jobs if jid in _running), "cls": "laeuft", "link": "/"},
            {"label": t("pausiert"), "value": sum(1 for j in jobs.values() if is_paused(j)), "link": "/"},
            {"label": t("mit Fehler"), "value": n_fail, "cls": "fehler" if n_fail else "", "link": "/"},
            {"label": t("Speicherorte"), "value": n_rem, "link": "/remotes"}]


def _src_running(c, f):
    sel = f.get("jobs")
    return [dict(r, status="laeuft", progress_text=f"{r['progress']} %", link=f"/job/{r['id']}/run/{r['run']}")
            for r in running_jobs_data() if not sel or r["id"] in sel]


def _src_jobs(c, f):
    rows = []
    for jid, j in c.pick(f).items():
        st = _job_state(jid, j)
        if f.get("job_status") and st != f["job_status"]:
            continue
        rows.append({"id": jid, "name": j["name"], "status": st, "status_text": _dstatus(st), "last_run": j.get("last_run", ""),
                     "link": f"/job/{jid}/log"})
    order = {"fehler": 0, "laeuft": 1, "gestoppt": 2, "paused": 3, "ok": 4, "never": 5, "off": 6}
    return sorted(rows, key=lambda r: (order.get(r["status"], 9), r["name"].lower()))


def _src_runs(c, f):
    cut, rows = _dcut(f), []
    for jid, j in c.pick(f).items():
        for h in j.get("history") or []:
            if cut and h.get("start", "") < cut:
                break   # Verlauf ist neueste zuerst
            if f.get("run_status") and h.get("status") != f["run_status"]:
                continue
            if f.get("run_kind") == "real" and h.get("dry_run") or f.get("run_kind") == "dry" and not h.get("dry_run"):
                continue
            b = _run_bytes(jid, h)
            rows.append({"id": jid, "name": j["name"], "run": h.get("run"), "start": h.get("start", ""), "status": h.get("status"),
                         "status_text": _dstatus(h.get("status")) + (" · " + i18n.translate("Testlauf") if h.get("dry_run") else ""),
                         "duration": h.get("duration"), "duration_text": f"{h.get('duration', 0)} s", "copied": h.get("copied"),
                         "deleted": h.get("deleted"), "errors": h.get("errors"), "dry_run": bool(h.get("dry_run")),
                         "bytes": b, "bytes_text": "" if b is None else _size(b),
                         "link": f"/job/{jid}/run/{h.get('run')}"})
    return sorted(rows, key=lambda r: r["start"], reverse=True)


def _src_next_runs(c, f):
    rows = []
    kinds = {"time": "Zeitplan", "live": "Live", "after": "nach Vorgänger (geschätzt)"}
    for jid, j in c.pick(f).items():
        t, kind = next_start(c.all_jobs, jid)
        if t:
            rows.append({"id": jid, "name": j["name"], "at": t.strftime("%Y-%m-%d %H:%M"), "kind": kind,
                         "kind_text": i18n.translate(kinds.get(kind, kind)), "link": f"/job/{jid}"})
    return sorted(rows, key=lambda r: r["at"])


def _src_logins(c, f):
    cut, rows = _dcut(f), []
    for e in login_log.load():
        if cut and e.get("time", "") < cut:
            break
        if f.get("login_result") == "ok" and not e.get("ok") or f.get("login_result") == "fail" and e.get("ok"):
            continue
        st = "ok" if e.get("ok") else "fail"
        rows.append({"time": e.get("time", ""), "user": e.get("user") or "?", "status": st,
                     "status_text": i18n.translate("angemeldet" if e.get("ok") else "fehlgeschlagen"),
                     "reason": e.get("reason", ""), "ip": e.get("ip", ""), "where": f"{e.get('flag', '')} {e.get('ip', '')}".strip(),
                     "label": e.get("user") or "?", "link": "/users/log"})
    return rows


def _src_audit(c, f):
    cut, rows = _dcut(f), []
    for e in audit_log.all():
        if cut and e.get("ts", "") < cut:
            break
        if f.get("audit_cat") and e.get("cat") != f["audit_cat"]:
            continue
        rows.append({"ts": e.get("ts", ""), "user": e.get("user", ""), "cat": e.get("cat", ""),
                     "cat_text": i18n.translate(audit.CATEGORIES.get(e.get("cat"), e.get("cat", ""))),
                     "action": i18n.translate(e.get("action", "")), "target": e.get("target", ""), "link": "/audit"})
    return rows


def _src_storage(c, f):
    rows, seen = [], set()
    for label, path in (("/config", CONFIG_DIR), ("/logs", LOG_DIR)):
        try:
            du = shutil.disk_usage(path)
        except OSError:
            continue
        key = (du.total, du.free)
        pct = round(100 * (du.total - du.free) / du.total) if du.total else 0
        rows.append({"label": i18n.t("Laufwerk {0}", label) + (" " + i18n.t("(dasselbe wie oben)") if key in seen else ""),
                     "pct": pct, "value": pct, "value_text": f"{pct} %", "used_text": _size(du.total - du.free),
                     "free_text": _size(du.free), "status": "fehler" if pct >= 95 else "warn" if pct >= 85 else "ok",
                     "status_text": f"{pct} %", "cls": "fehler" if pct >= 95 else "", "same": key in seen})
        seen.add(key)
    usage = 0
    for root, _, files in os.walk(LOG_DIR):
        for fn in files:
            try:
                usage += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    rows.append({"label": i18n.translate("Logs von MirrorSync"), "pct": None, "value": round(usage / 1048576), "value_text": _size(usage),
                 "used_text": _size(usage), "free_text": "", "status": "info", "status_text": _size(usage), "link": "/settings/logs"})
    return rows


def _src_system(c, f):
    upd = update_status()
    last = load_settings().get("restart_last") or {}
    t = i18n.translate
    rows = [{"label": t("Version"), "value": f"v{VERSION}", "status": "warn" if upd.get("update_available") else "ok",
             "status_text": (t("Neue Version verfügbar") + f": v{upd.get('latest')}") if upd.get("update_available") else t("aktuell"),
             "link": upd.get("url") or ""},
            {"label": t("Läuft seit"), "value": f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(_BOOT))} ({_uptime_text(time.time() - _BOOT)})",
             "status": "ok", "status_text": _uptime_text(time.time() - _BOOT)}]
    if last.get("done"):
        rows.append({"label": t("Letzter Neustart"), "value": last["done"], "status": "ok", "status_text": last["done"]})
    rows.append({"label": t("Zeitzone"), "value": TZ, "status": "ok", "status_text": TZ})
    return rows


_DSOURCES = {"overview": _src_overview, "running": _src_running, "jobs": _src_jobs, "runs": _src_runs, "next_runs": _src_next_runs,
             "logins": _src_logins, "audit": _src_audit, "storage": _src_storage, "system": _src_system}


def dashboard_tile_data(tile, ctx=None):
    ctx = ctx or _DashCtx()
    try:
        rows = _DSOURCES[tile["source"]](ctx, tile["filters"])
    except Exception as e:  # noqa: BLE001 - eine kaputte Kachel soll das Dashboard nicht umwerfen
        return {"view": tile["view"], "error": str(e)}
    return dash.shape(tile["source"], tile["view"], rows, tile["filters"], i18n.translate, _dstatus)


def dashboard_data(layout=None):
    """Inhalte der Kacheln (nur die im Layout und mit Recht), nach Kachel-ID."""
    layout = dashboard_layout() if layout is None else layout
    ctx = _DashCtx()
    return {t["id"]: dashboard_tile_data(t, ctx) for t in layout}


def _dash_titles(layout):
    return {t["id"]: dash.tile_title(t, i18n.translate) for t in layout}


def _dash_jobs():
    return sorted(({"id": jid, "name": j["name"]} for jid, j in load_jobs().items() if g.access.job_ok(jid, j)),
                  key=lambda x: x["name"].lower())


@app.get("/dashboard")
def dashboard_page():
    tabs, tab = dashboard_tab(request.args.get("tab"))
    layout = tab["tiles"]
    if request.args.get("partial"):
        return render_template("dashboard_tiles.html", layout=layout, d=dashboard_data(layout), titles=_dash_titles(layout))
    if request.args.get("preview"):   # Vorschau einer Kachel im Editor
        try:
            raw = json.loads(request.args["preview"])
        except ValueError:
            raw = None
        t, err = dash.clean_tile(raw, g.access.has)
        if err:
            return f'<p class="fehler">{Markup.escape(i18n.t(*err))}</p>', 400
        return render_template("dashboard_tiles.html", layout=[t], d={t["id"]: dashboard_tile_data(t)}, titles=_dash_titles([t]))
    return render_template("dashboard.html", layout=layout, d=dashboard_data(layout), titles=_dash_titles(layout),
                           tabs=tabs, tab=tab, catalog=dash.catalog(g.access.has, i18n.translate), djobs=_dash_jobs(), tz=TZ)


@app.post("/dashboard/layout")
def dashboard_save():
    """Speichern: {"tabs": [...]} alle Tabs, {"tab": id, "tiles": [...]} nur die Kacheln eines Tabs,
    {"tiles": [...]} die Kacheln des ersten Tabs, {"reset": true} Standard."""
    data = request.get_json(silent=True)
    if not isinstance(data, (dict, list)):
        return {"ok": False, "error": i18n.t("Ungültige Daten.")}, 400
    if isinstance(data, list):
        data = {"tiles": data}
    if data.get("reset"):
        DB.put("dashboard", _dash_key(), None)
        return {"ok": True, "message": i18n.t("Standard wiederhergestellt."), "tabs": dash.default_tabs(g.access.has, i18n.translate)}
    if "tabs" in data:
        tabs, err = dash.clean_tabs(data["tabs"], g.access.has)
    else:
        tabs = dashboard_tabs()
        tab = next((t for t in tabs if t["id"] == data.get("tab")), None) if data.get("tab") else tabs[0]
        if tab is None:
            return {"ok": False, "error": i18n.t("Unbekannter Tab: {0}", str(data.get("tab")))}, 404
        tiles, err = dash.clean(data.get("tiles"), g.access.has)
        if not err:
            tab["tiles"] = tiles
    if err:
        return {"ok": False, "error": i18n.t(*err)}, 400
    DB.put("dashboard", _dash_key(), {"tabs": tabs})
    return {"ok": True, "message": i18n.t("Gespeichert."), "tabs": tabs}


# ---------------------------------------------------------------- Zeitplaene (Uebersicht aller Ausloeser)
def chain_layout(jobs, visible_ids):
    """Ketten als lineare Listen: [(root_id, [follower_ids in Reihenfolge])], Pool, verzweigt?"""
    vis = {j: jobs[j] for j in visible_ids}
    children = {}
    for jid, j in vis.items():
        if trigger_of(j) == "after" and j.get("after_job") in vis and j.get("after_job") != jid:
            children.setdefault(j["after_job"], []).append(jid)
    by_name = lambda jid: vis[jid]["name"].lower()
    chains, used, branched = [], set(), False
    for root in sorted((j for j in vis if trigger_of(vis[j]) != "after" and j in children), key=by_name):
        order, stack = [], sorted(children[root], key=by_name, reverse=True)
        if len(children[root]) > 1:
            branched = True
        while stack:
            c = stack.pop()
            if c in used or c == root:
                continue
            used.add(c)
            order.append(c)
            kids = sorted(children.get(c, []), key=by_name, reverse=True)
            branched |= len(kids) > 1
            stack.extend(kids)
        used.add(root)
        chains.append((root, order))
    pool = sorted((j for j in vis if j not in used), key=by_name)
    return chains, pool, branched


def schedules_data():
    jobs = load_jobs()
    visible = [jid for jid, j in jobs.items() if g.access.job_ok(jid, j)]
    chains, _, branched = chain_layout(jobs, visible)

    def info(jid):
        j = jobs[jid]
        return {"id": jid, "name": j["name"], "trigger": trigger_of(j), "schedule": j.get("schedule", ""),
                "enabled": bool(j.get("enabled")), "when": j.get("after_when", "ok"), "next_run": next_run(jid),
                "text": i18n.translate(cron_text(j.get("schedule", ""))), "running": jid in _running,
                "after_job": j.get("after_job", "") if trigger_of(j) == "after" else "",
                "parent_missing": trigger_of(j) == "after" and j.get("after_job") not in jobs,
                "status": j.get("last_status"), "path": f"{j['source']} ⇄ {effective_dest(j)}" if is_bisync(j) else f"{j['source']} → {effective_dest(j)}",
                "interval": live_interval(j), "full": j.get("live_full", LIVE_FULL_DEFAULT), "live_mode": live_mode(j), "direction": "bisync" if is_bisync(j) else "mirror",
                "live_text": i18n.translate(live_text(j)),
                "full_text": i18n.translate(live_full_text(j)) if trigger_of(j) == "live" else "",
                "live_checked": j.get("live_checked"), "next_live": next_run(jid + ":live"),
                "paused": is_paused(j), "pause_text": i18n.translate(pause_text(j)) if is_paused(j) else "", "pause_chain": j.get("pause_chain", "skip")}
    return {"jobs": {jid: info(jid) for jid in visible},
            "order": sorted(visible, key=lambda x: jobs[x]["name"].lower()),
            "chains": [{"root": r, "items": items} for r, items in chains],
            "branched": branched, "edit": g.access.has("jobs.edit"), "tz": TZ}


@app.get("/schedules")
def schedules():
    return render_template("schedules.html", data=schedules_data(), tz=TZ)


@app.get("/schedules/data")
def schedules_json():
    return schedules_data()


@app.post("/schedules/job/<job_id>")
def schedule_job(job_id):
    """Startart einer Aufgabe aendern (Uhrzeit / nach Aufgabe / manuell) – dieselben Daten wie im Aufgabenformular."""
    d = request.get_json(silent=True) or {}
    trig = d.get("trigger")
    if trig not in ("time", "after", "manual", "live"):
        return {"ok": False, "error": "Unbekannte Startart."}, 400
    with _lock:
        jobs = load_jobs()
        job = jobs.get(job_id) or abort(404)
        enabled = bool(d.get("enabled", True))
        if trig == "time":
            sched = (d.get("schedule") or job.get("schedule") or "0 3 * * *").strip()
            try:
                CronTrigger.from_crontab(sched, timezone=TZ)
            except ValueError as e:
                return {"ok": False, "error": f"Zeitplan ungültig: {e}"}, 400
            job.update(trigger="time", schedule=sched, after_job="", enabled=enabled)
        elif trig == "manual":
            job.update(trigger="manual", after_job="")
        elif trig == "live":
            iv, full, err = live_check(d.get("interval", job.get("live_interval") or 1),
                                       d.get("full", job.get("live_full", LIVE_FULL_DEFAULT)))
            if err:
                return {"ok": False, "error": err}, 400
            if trigger_of(job) != "live":
                job.pop("live_last", None)
            mode = d.get("mode", job.get("live_mode") or "mirror")
            if mode not in ("mirror", "fast"):
                return {"ok": False, "error": "Live-Modus: mirror oder fast."}, 400
            job.update(trigger="live", live_interval=iv, live_full=full, live_mode=mode, after_job="", enabled=enabled)
        else:
            parent = d.get("after_job", "")
            prob = chain_problem(jobs, job_id, parent)
            if not prob and not g.access.job_ok(parent, jobs.get(parent)):
                prob = "Diese Aufgabe darfst du nicht als Auslöser wählen."
            if prob:
                return {"ok": False, "error": prob}, 400
            if job.get("after_job") != parent or trigger_of(job) != "after":
                # direkt hinter "parent" einreihen: bisherige Nachfolger von parent laufen danach
                for cid, cj in jobs.items():
                    if cid != job_id and trigger_of(cj) == "after" and cj.get("after_job") == parent:
                        tail = job_id
                        while True:   # ans Ende der eigenen Kette haengen, damit nichts verloren geht
                            nxt = next((x for x, y in jobs.items() if trigger_of(y) == "after" and y.get("after_job") == tail
                                        and x != cid), None)
                            if not nxt:
                                break
                            tail = nxt
                        cj["after_job"] = tail
            job.update(trigger="after", after_job=parent, enabled=enabled,
                       after_when="always" if d.get("when") == "always" else job.get("after_when", "ok"))
        save_jobs(jobs)
    schedule_all()
    return {"ok": True}


@app.post("/schedules/chains")
def schedule_chains():
    data = request.get_json(silent=True) or {}
    with _lock:
        jobs = load_jobs()
        visible = {jid for jid, j in jobs.items() if g.access.job_ok(jid, j)}
        seen, plan = set(), {}
        for ch in data.get("chains", []):
            root = ch.get("root")
            items = [it for it in ch.get("items", []) if isinstance(it, dict)]
            if not items:
                continue
            ids = [root] + [it.get("id") for it in items]
            if any(i not in visible for i in ids):
                return {"ok": False, "error": "Unbekannte Aufgabe oder keine Berechtigung."}, 400
            if seen & set(ids) or len(set(ids)) != len(ids):
                return {"ok": False, "error": "Eine Aufgabe darf nur einmal vorkommen."}, 400
            if trigger_of(jobs[root]) == "after":
                return {"ok": False, "error": f"„{jobs[root]['name']}“ startet selbst nach einer Aufgabe und kann keine Kette beginnen."}, 400
            seen |= set(ids)
            prev = root
            for it in items:
                plan[it["id"]] = dict(trigger="after", after_job=prev, enabled=bool(it.get("enabled", True)),
                                      after_when="always" if it.get("when") == "always" else "ok")
                prev = it["id"]
        changed = []
        for jid in visible:
            j = jobs[jid]
            if jid in plan:
                new = plan[jid]
                if any(j.get(k) != v for k, v in new.items()) or trigger_of(j) != "after":
                    j.update(new)
                    changed.append(j["name"])
            elif trigger_of(j) == "after" and j.get("after_job") in visible:
                j.update(trigger="manual", after_job="")   # aus der Kette genommen
                changed.append(j["name"])
        save_jobs(jobs)
    schedule_all()
    return {"ok": True, "changed": changed}


DOW = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def cron_text(expr):
    """Einfache Cron-Ausdruecke in Klartext ('Mo–Fr 22:00'), sonst None."""
    m = re.match(r"^(\d{1,2}) (\d{1,2}) \* \* (\*|[0-7](?:[-,][0-7])*)$", (expr or "").strip())
    if not m:
        return None
    t = f"{int(m.group(2)):02d}:{int(m.group(1)):02d}"
    d = m.group(3)
    if d == "*":
        return f"täglich {t}"
    if d == "1-5":
        return f"Mo–Fr {t}"
    if d in ("0,6", "6,0", "6-7"):
        return f"Sa–So {t}"
    parts = []
    for p in d.split(","):
        a, _, b = p.partition("-")
        parts.append(i18n.translate(DOW[int(a)]) + (f"–{i18n.translate(DOW[int(b)])}" if b else ""))
    return ", ".join(parts) + f" {t}"


EMPTY_JOB = dict(name="", source="", dest="", schedule="0 3 * * *", enabled=True, nosync=True, verify="off", verify_method="auto", restore_test="off", restore_files="", restore_max_mb="",
                 restore_every="weekly", restore_time="04:00", restore_weekday="0", restore_monthday="1", restore_month="1", restore_scope="random",
                 restore_path="", restore_folder_all=False, restore_notify="job", usage_track="off",
                 delete_guard="", delete_guard_min="10", space_check="off", space_min_gb="", retry="", retry_on="network",
                 dry_run=False, versioning=False, versions_keep="", versions_days="", checksum=False, compare="standard", compare_window="2", speed="normal", max_delete="500", extra_flags="",
                 excludes="", delete_excluded=False, notify_mode="global", notify_when="fail",
                 notify_webhook=False, notify_webhook_url="", notify_smtp=False, notify_smtp_to="",
                 notify_telegram=False, notify_telegram_chat_id="", notify_telegram_token="",
                 encrypt=False, encrypt_names="standard", encrypt_dirnames=True, track_renames="off", priority="normal",
                 min_size="", max_size="", extra_dests="", extra_targets=[], dests_parallel=False, tags=[], note="")


def job_notify_from_form(f, old=None):
    old = old or {}
    mode = f.get("notify_mode") if f.get("notify_mode") in ("global", "custom", "off") else "global"
    token = f.get("notify_telegram_token", "").strip() or old.get("notify_telegram_token", "")
    if f.get("notify_telegram_token_clear"):
        token = ""
    ap_urls = f.get("notify_apprise_urls", "").strip() or old.get("notify_apprise_urls", "")
    if f.get("notify_apprise_urls_clear"):
        ap_urls = ""
    return dict(
        notify_mode=mode, notify_when=f.get("notify_when") if f.get("notify_when") in ("always", "rules") else "fail",
        notify_dry=f.get("notify_dry") if f.get("notify_dry") in ("yes", "no") else ("global" if "notify_dry" in f else old.get("notify_dry", "global")),
        notify_rules=_rules_from_form(f, old.get("notify_rules") or []),
        notify_webhook="notify_webhook" in f, notify_webhook_url=f.get("notify_webhook_url", "").strip(),
        notify_smtp="notify_smtp" in f, notify_smtp_to=f.get("notify_smtp_to", "").strip(),
        notify_telegram="notify_telegram" in f, notify_telegram_chat_id=f.get("notify_telegram_chat_id", "").strip(),
        notify_telegram_token=token,
        notify_apprise="notify_apprise" in f, notify_apprise_urls=ap_urls,
        notify_apprise_tag=f.get("notify_apprise_tag", "").strip(),
    )


def _rules_from_form(f, old):
    """Benachrichtigungs-Regeln aus dem Formular (verstecktes JSON-Feld notify_rules_json)."""
    raw = f.get("notify_rules_json")
    if raw is None:
        return old
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return old
    return notify.clean_rules(data if isinstance(data, list) else [])


END_ALL = plus.AFTER_ACTIONS + plus.LOCAL_ACTIONS


def _apply_engine(f, job, old):
    """Programm der Aufgabe (rclone, rsync, restic, automatisch) und seine Optionen (seit 1.61.0)."""
    t = i18n.t
    on = lambda k: k in f and f.get(k) not in ("", "0", "false", "off", None)
    if f.get("direction") == "backup":
        eng = "restic"
    elif "engine" in f:
        eng = f.get("engine") if f.get("engine") in engines.ENGINES else "rclone"
    else:
        eng = old.get("engine") or "rclone"
    if job.get("direction") == "bisync":
        eng = "rclone"
    if eng == "restic" and f.get("direction") not in (None, "backup") and "engine" not in f:
        eng = "rclone"
    job["engine"] = eng
    job["rsync_inplace"], job["rsync_compress"], job["rsync_perms"] = on("rsync_inplace"), on("rsync_compress"), on("rsync_perms")
    job["rsync_flags"] = str(f.get("rsync_flags", old.get("rsync_flags", "")) or "").strip()[:500]
    job["restic_one_fs"] = on("restic_one_fs")
    job["restic_flags"] = str(f.get("restic_flags", old.get("restic_flags", "")) or "").strip()[:500]
    for k in ("rsync_flags", "restic_flags"):
        try:
            shlex.split(job[k])
        except ValueError:
            return t("Weitere Optionen: Anführungszeichen nicht geschlossen.")
    if job.get("source") != old.get("source") or job.get("dest") != old.get("dest"):
        job["rsync_checked"] = on("rsync_checked")
    else:
        job["rsync_checked"] = on("rsync_checked") or bool(old.get("rsync_checked"))
    pw = str(f.get("restic_pw") or "")
    if pw:
        if "restic_pw2" in f and pw != str(f.get("restic_pw2") or ""):
            return t("restic: Die beiden Passwörter sind nicht gleich.")
        if len(pw) < 8:
            return t("restic: Das Passwort muss mindestens 8 Zeichen haben.")
        rc, ob = rclone("obscure", pw, timeout=15)
        if rc != 0:
            return t("restic: Passwort konnte nicht gespeichert werden.")
        job["restic_pw"] = ob.strip()
    else:
        job["restic_pw"] = old.get("restic_pw", "")
    if eng == "restic":
        ok, why = engines.restic_support(job)
        if not ok:
            return why
        if not job["restic_pw"]:
            return t("restic: Für das Repository fehlt das Passwort.")
    elif eng == "rsync":
        if not engines.available()["rsync"]:
            return t("rsync oder ssh fehlt hier (Windows: nicht unterstützt).")
        ok, why = engines.rsync_support(job)
        if not ok:
            return why
    return None


def _apply_161(f, job, old):
    """Felder aus 1.61.0: Staffel-Aufbewahrung, Selbstheilung, Startbedingungen, Ziel-Sperre, Abschluss-Aktion."""
    t = i18n.t
    val = lambda k, d="": str(f.get(k, d) or "").strip()
    on = lambda k: k in f and f.get(k) not in ("", "0", "false", "off", None)
    job["versions_gfs"] = on("versions_gfs")
    for k in plus.GFS_KEYS:
        v = val(k, plus.GFS_DEFAULTS[k])
        if v and (not v.isdigit() or int(v) > 9999):
            return t("Aufbewahrung nach Staffel: Anzahl als Zahl von 0 bis 9999.")
        job[k] = str(int(v)) if v else "0"
    if job["versions_gfs"] and not any(int(job[k]) for k in plus.GFS_KEYS):
        return t("Aufbewahrung nach Staffel: bitte mindestens eine Stufe größer als 0 angeben.")
    err = _apply_engine(f, job, old)
    if err:
        return err
    job["selfheal_off"] = on("selfheal_off")
    job["cond_reachable"] = on("cond_reachable")
    job["cond_net"] = val("cond_net") if val("cond_net") in plus.COND_NET else "off"
    job["cond_net_value"] = val("cond_net_value")[:200]
    if job["cond_net"] != "off" and not job["cond_net_value"]:
        return t("Nur in diesem Netz: bitte einen Wert angeben (Host:Port, Schnittstelle, Subnetz oder WLAN-Name).")
    if job["cond_net"] == "subnet":
        try:
            ipaddress.ip_network(job["cond_net_value"], strict=False)
        except ValueError:
            return t("Nur in diesem Netz: Subnetz bitte wie 192.168.1.0/24 angeben.")
    if job["cond_net"] == "host" and not re.match(r"^[A-Za-z0-9_.\-\[\]:]+:\d{1,5}$", job["cond_net_value"]):
        return t("Nur in diesem Netz: Host bitte als Name:Port angeben, z. B. nas.vpn:22.")
    for k, lo, hi, d, msg in (("cond_retry", 5, 720, "15", "Neuer Versuch nach: 5 bis 720 Minuten."),
                              ("cond_max_wait", 1, 168, "12", "Höchstens warten: 1 bis 168 Stunden.")):
        v = val(k)
        if v and not (v.isdigit() and lo <= int(v) <= hi):
            return t(msg)
        job[k] = v
    job["dest_lock_skip"] = on("dest_lock_skip")
    if g.access.has("jobs.scripts"):
        a = val("end_action")
        job["end_action"] = a if a in END_ALL else "none"
        job["end_when"] = val("end_when") if val("end_when") in plus.AFTER_WHEN else "ok"
        job["end_host"] = val("end_host")[:200]
        job["end_cmd"] = val("end_cmd")[:1000]
        job["end_sudo"] = on("end_sudo")
        if job["end_host"] and (job["end_host"] not in remote_exec.ssh_remotes() or not g.access.remote_ok(job["end_host"])):
            return t("{0}: nur SFTP-Speicherorte (SSH), die du verwenden darfst.", job["end_host"])
        if job["end_action"] == "command" and not job["end_cmd"]:
            return t("Abschluss-Aktion: bitte den Befehl angeben.")
    else:
        for k in ("end_action", "end_when", "end_host", "end_cmd", "end_sudo"):
            if k in old:
                job[k] = old[k]
            else:
                job.pop(k, None)
    return None


SCRIPT_FIELDS = ("script_pre", "script_post", "script_host", "script_timeout", "script_pre_fail", "script_post_when",
                 "snapshot", "snapshot_host", "snapshot_target", "snapshot_dir", "snapshot_cmd", "snapshot_keep", "snapshot_sudo",
                 "wol_mac", "wol_broadcast", "wol_port", "wol_wait", "wol_check", "wol_sleep", "wol_sleep_cmd", "wol_sleep_host")
EXTRA_TEXT = ("verify", "verify_method", "restore_test", "restore_files", "restore_max_mb", "restore_every", "restore_time",
              "restore_weekday", "restore_monthday", "restore_month", "restore_scope", "restore_path", "restore_notify", "usage_track", "delete_guard", "delete_guard_min", "space_check", "space_min_gb", "retry", "retry_on",
              "health_max_age") + tuple(x for x in SCRIPT_FIELDS if x not in ("snapshot_sudo", "wol_sleep"))
EXTRA_BOOL = ("nosync", "snapshot_sudo", "wol_sleep", "restore_folder_all")


def apply_extras(f, job, old):
    """Pruefung, Loeschwarnung, Speicher, Wiederholen, .nosync, Health, Skripte, Snapshot, Wake-on-LAN. Liefert Fehlertext oder None."""
    val = lambda k, d="": str(f.get(k, d) or "").strip()
    job["verify"] = val("verify") if val("verify") in VERIFY_WHEN else "off"
    job["verify_method"] = val("verify_method") if val("verify_method") in VERIFY_METHODS else "auto"
    job["restore_test"] = val("restore_test") if val("restore_test") in RESTORE_WHEN else "off"
    job["restore_files"] = str(_int(val("restore_files"), 5, 1, 50)) if val("restore_files") else ""
    job["restore_max_mb"] = str(_int(val("restore_max_mb"), 100, 1, 10240)) if val("restore_max_mb") else ""
    job["restore_every"] = val("restore_every") if val("restore_every") in RESTORE_EVERY else "weekly"
    job["restore_time"] = val("restore_time") if re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", val("restore_time")) else "04:00"
    job["restore_weekday"] = str(_int(val("restore_weekday"), 0, 0, 6))
    md = val("restore_monthday")
    job["restore_monthday"] = md if md == "first" or (md.isdigit() and 1 <= int(md) <= 28) else "1"
    job["restore_month"] = str(_int(val("restore_month"), 1, 1, 12))
    job["restore_scope"] = "folder" if val("restore_scope") == "folder" else "random"
    job["restore_path"] = val("restore_path").strip("/")[:1000]
    job["restore_folder_all"] = "restore_folder_all" in f and f.get("restore_folder_all") not in ("", "0", "false", "off")
    job["restore_notify"] = val("restore_notify") if val("restore_notify") in RESTORE_NOTIFY else "job"
    job["usage_track"] = val("usage_track") if val("usage_track") in USAGE_TRACK else "off"
    if job["restore_scope"] == "folder" and (not job["restore_path"] or ".." in job["restore_path"].split("/")):
        return i18n.t("Wiederherstellungs-Test: Bitte einen Ordner im Ziel angeben (ohne „..“) oder „zufällig aus dem ganzen Ziel“ wählen.")
    job["delete_guard"] = val("delete_guard")
    job["delete_guard_min"] = val("delete_guard_min") or "10"
    job["space_check"] = val("space_check") if val("space_check") in SPACE_MODES else "off"
    job["space_min_gb"] = val("space_min_gb").replace(",", ".")
    job["retry"] = ", ".join(str(x) for x in retry_delays({"retry": val("retry")}))
    job["retry_on"] = "any" if val("retry_on") == "any" else "network"
    job["nosync"] = "nosync" in f
    job["health_max_age"] = val("health_max_age").replace(",", ".")
    err161 = _apply_161(f, job, old)
    if err161:
        return err161
    if g.access.has("jobs.scripts"):
        for k in SCRIPT_FIELDS:
            if k in ("snapshot_sudo", "wol_sleep"):
                job[k] = k in f
            elif k in ("script_pre", "script_post", "snapshot_cmd"):
                job[k] = str(f.get(k, "") or "").replace("\r\n", "\n").strip()[:8000]
            else:
                job[k] = val(k)[:500]
        job["snapshot"] = job["snapshot"] if job["snapshot"] in SNAPSHOT_TYPES else "off"
        job["script_pre_fail"] = "continue" if job["script_pre_fail"] == "continue" else "abort"
        job["script_post_when"] = job["script_post_when"] if job["script_post_when"] in ("always", "ok", "fail") else "always"
    else:
        for k in SCRIPT_FIELDS:
            if k in old:
                job[k] = old[k]
            else:
                job.pop(k, None)
    t = i18n.t
    if job["delete_guard"] and (not job["delete_guard"].isdigit() or not 1 <= int(job["delete_guard"]) <= 100):
        return t("Löschwarnung: bitte 1 bis 100 Prozent angeben (leer = aus).")
    if not job["delete_guard_min"].isdigit() or int(job["delete_guard_min"]) < 1:
        return t("Löschwarnung: Mindestanzahl als Zahl ab 1.")
    if job["space_min_gb"] and not re.match(r"^\d+(\.\d+)?$", job["space_min_gb"]):
        return t("Mindestplatz am Ziel: Zahl in GB (leer = nur benötigten Platz prüfen).")
    if val("retry") and not job["retry"]:
        return t("Neu versuchen: Minuten durch Komma getrennt, z. B. 5, 15, 60.")
    if job["health_max_age"] and not re.match(r"^\d+(\.\d+)?$", job["health_max_age"]):
        return t("Überfällig nach: Stunden als Zahl (leer = automatisch).")
    if not g.access.has("jobs.scripts"):
        return None
    ssh = remote_exec.ssh_remotes()
    for k in ("script_host", "snapshot_host", "wol_sleep_host"):
        if job.get(k) and (job[k] not in ssh or not g.access.remote_ok(job[k])):
            return t("{0}: nur SFTP-Speicherorte (SSH), die du verwenden darfst.", job[k])
    if job.get("script_timeout") and not (job["script_timeout"].isdigit() and 5 <= int(job["script_timeout"]) <= 86400):
        return t("Zeitlimit für Skripte: 5 bis 86400 Sekunden.")
    if job["snapshot"] in ("zfs", "btrfs") and not job.get("snapshot_target"):
        return t("Snapshot: bitte das ZFS-Dataset bzw. den Btrfs-Pfad angeben.")
    if job["snapshot"] == "btrfs" and not (job.get("snapshot_dir") or "").startswith("/"):
        return t("Snapshot (Btrfs): bitte einen Ordner für die Snapshots angeben (absoluter Pfad außerhalb des Ziels).")
    if job["snapshot"] == "command" and not job.get("snapshot_cmd"):
        return t("Snapshot: bitte den Befehl angeben.")
    if job.get("snapshot_keep") and not job["snapshot_keep"].isdigit():
        return t("Snapshots behalten: Anzahl als Zahl (leer = alle).")
    if job.get("wol_mac"):
        mac = wol.clean_mac(job["wol_mac"])
        if not mac:
            return t("Wake-on-LAN: MAC-Adresse ungültig (z. B. AA:BB:CC:DD:EE:FF).")
        job["wol_mac"] = mac
        if job.get("wol_port") and not (job["wol_port"].isdigit() and 1 <= int(job["wol_port"]) <= 65535):
            return t("Wake-on-LAN: Port 1 bis 65535.")
        if job.get("wol_wait") and not (job["wol_wait"].isdigit() and 10 <= int(job["wol_wait"]) <= 1800):
            return t("Wake-on-LAN: Wartezeit 10 bis 1800 Sekunden.")
        if job.get("wol_check") and not re.match(r"^[A-Za-z0-9_.\-\[\]:]+:\d{1,5}$", job["wol_check"]):
            return t("Wake-on-LAN: Erreichbarkeit als Host:Port angeben, z. B. 192.168.1.20:22.")
    return None


ENC_PW_MIN = 8


def apply_encrypt(f, job, old, job_id):
    """Ziel verschluesseln (Haekchen, Passwort, Dateinamen). Liefert Fehlertext oder None.
    Das Passwort wird nie in der Aufgabe gespeichert, sondern nur fuer crypt_apply in job["_enc"] gemerkt."""
    t = i18n.t
    job.pop("_enc", None)
    if not g.access.has("jobs.encrypt"):
        for k in ("encrypt", "encrypt_names", "encrypt_dirnames", "encrypt_remote"):
            if k in old:
                job[k] = old[k]
        return None
    on = "encrypt" in f
    job["encrypt"] = on
    if not on:
        return None   # crypt-Speicherort bleibt erhalten (Daten bleiben lesbar, Wiedereinschalten nutzt ihn erneut)
    if job.get("direction") == "bisync":
        return t("Verschlüsselung geht nicht zusammen mit dem Zwei-Wege-Sync.")
    pw = str(f.get("encrypt_password", "") or "")
    sec = crypt_section(crypt_remote_name(job_id)) if job_id else None
    if sec:   # Schluessel steht fest: Passwort und Art der Namen lassen sich nicht mehr aendern
        job["encrypt_names"] = sec.get("filename_encryption") or "standard"
        job["encrypt_dirnames"] = str(sec.get("directory_name_encryption", "true")).lower() != "false"
        if pw and not crypt_password_matches(crypt_remote_name(job_id), pw):
            return t("Verschlüsselung: Das Passwort passt nicht zum eingerichteten Schlüssel. "
                     "Ändern lässt es sich nicht, sonst wären die vorhandenen Daten nicht mehr lesbar.")
        return None
    names = f.get("encrypt_names")
    job["encrypt_names"] = names if names in CRYPT_NAMES else "standard"
    job["encrypt_dirnames"] = "encrypt_dirnames" in f
    if not pw:
        return t("Verschlüsselung: bitte ein Passwort angeben.")
    if len(pw) < ENC_PW_MIN:
        return t("Verschlüsselung: Das Passwort muss mindestens {0} Zeichen lang sein.", ENC_PW_MIN)
    if pw != str(f.get("encrypt_password_confirm", "") or ""):
        return t("Verschlüsselung: Die beiden Passwörter stimmen nicht überein.")
    if "encrypt_ack" not in f:
        return t("Verschlüsselung: Bitte bestätige, dass du das Passwort sicher aufbewahrst. Ohne Passwort sind die Daten verloren.")
    job["_enc"] = {"password": pw, "password2": str(f.get("encrypt_password2", "") or "")}
    return None


def save_job_with_crypt(job_id, job):
    """Aufgabe speichern; vorher (falls eingeschaltet) den crypt-Speicherort anlegen bzw. anpassen.
    Liefert (job_id, fehler)."""
    pending = job.pop("_enc", None) or {}
    job_id = job_id or uuid.uuid4().hex[:8]
    err = crypt_apply(job_id, job, pending)
    if err:
        return job_id, err
    with _lock:
        jobs = load_jobs()
        jobs[job_id] = job
        save_jobs(jobs)
    return job_id, None


def crypt_copy(name, new_id):
    """crypt-Speicherort fuer eine duplizierte Aufgabe kopieren (gleicher Schluessel). Liefert neuen Namen oder None."""
    sec = crypt_section(name) if name else None
    if not sec:
        return None
    nn = crypt_remote_name(new_id)
    rc, _ = rclone("config", "create", nn, "crypt", *[f"{k}={v}" for k, v in sec.items() if k != "type"],
                   "--non-interactive", "--no-obscure", timeout=30)
    return nn if rc == 0 else None


def flags_denied(job, old):
    """Optionen, die Befehle starten koennen, nur mit dem Recht jobs.scripts neu eintragen (seit 1.62.5). Was schon
    gespeichert ist, bleibt: sonst liesse sich eine Aufgabe mit solchen Optionen nicht mehr bearbeiten."""
    if g.access.has("jobs.scripts"):
        return None
    for key, prog in (("extra_flags", "rclone"), ("rsync_flags", "rsync"), ("restic_flags", "restic")):
        if (job.get(key) or "") == (old.get(key) or ""):
            continue
        try:
            bad = flagguard.blocked(prog, job.get(key))
        except ValueError:
            continue   # offene Anfuehrungszeichen meldet die Formularpruefung
        if bad:
            return i18n.t("Die {0}-Option „{1}“ darf nur eintragen, wer das Recht „Skripte“ hat (sie könnte Befehle starten oder andere Dateien betreffen).", prog, bad)
    return None


def apply_job_form(f, job, old, job_id, jobs, api=False):
    """Formularfelder (GUI) bzw. API-Felder pruefen und in job uebernehmen. Liefert Fehlertext oder None."""
    error = None
    job.update(
        name=f.get("name", "").strip(), source=f.get("source", "").strip(),
        dest=f.get("dest", "").strip(), schedule=f.get("schedule", "").strip(),
        enabled="enabled" in f, dry_run="dry_run" in f, versioning="versioning" in f,
        versions_keep=str(f.get("versions_keep", "") or "").strip(), versions_days=str(f.get("versions_days", "") or "").strip(),
        max_delete=f.get("max_delete", "").strip(),
        extra_flags=f.get("extra_flags", "").strip(),
        excludes=f.get("excludes", "").replace("\r\n", "\n").strip(),
        selection=f.get("selection", "").replace("\r\n", "\n").strip()[:20000],
        delete_excluded="delete_excluded" in f, no_delete="no_delete" in f and f.get("direction") != "bisync",
        include_source_dir="include_source_dir" in f and not has_selection({"selection": f.get("selection", "")}),
        trigger=f.get("trigger") if f.get("trigger") in ("time", "after", "manual", "live") else "time",
        direction="bisync" if f.get("direction") == "bisync" else "mirror",
        after_job=f.get("after_job", "").strip(), after_when="always" if f.get("after_when") == "always" else "ok",
    )
    cmp = f.get("compare")
    job["compare"] = cmp if cmp in COMPARE_MODES else ("checksum" if "checksum" in f else "standard")
    job["checksum"] = job["compare"] == "checksum"   # alte Einstellung, fuer Kompatibilitaet
    cw_err = None
    cw = str(f.get("compare_window", "") or "2").strip()
    if job["compare"] == "tolerant" and (not cw.isdigit() or not 1 <= int(cw) <= COMPARE_WINDOW_MAX):
        cw_err = i18n.t("Toleranz: bitte 1 bis {0} Sekunden angeben.", COMPARE_WINDOW_MAX)
    job["compare_window"] = cw if cw.isdigit() else "2"
    job["speed"] = f.get("speed") if f.get("speed") in SPEEDS else "normal"
    # Seit 1.58.0: Umbenennungen erkennen, Groessenfilter, weitere Ziele, Tags, Prioritaet, Notiz
    job["track_renames"] = f.get("track_renames") if f.get("track_renames") in TRACK_RENAMES else "off"
    size_err = None
    for key, label in (("min_size", "Mindestgröße"), ("max_size", "Höchstgröße")):
        raw = str(f.get(key, "") or "").strip()
        job[key] = raw[:20]
        if raw and not size_flag(raw):
            size_err = i18n.t("{0}: bitte eine Größe wie 500 KB, 4 GB oder 1.5 MB angeben (leer = keine Grenze).", i18n.t(label))
    if not size_err and size_flag(job["min_size"]) and size_flag(job["max_size"]) \
            and _size_bytes(job["min_size"]) > _size_bytes(job["max_size"]):
        size_err = i18n.t("Größenfilter: Die Mindestgröße ist größer als die Höchstgröße.")
    tg_err = None
    raw_tg = f.get("extra_targets_json")
    if raw_tg not in (None, ""):
        try:
            lst = json.loads(raw_tg)
            if not isinstance(lst, list):
                raise ValueError
        except ValueError:
            lst, tg_err = [], i18n.t("Weitere Ziele: ungültige Angaben.")
    else:   # aeltere Form (Text, ein Ziel je Zeile), z. B. ueber die API: Einstellungen gleicher Ziele behalten
        prev = {t["dest"]: t for t in extra_targets(old or {}, raw=True)}
        lst = [prev.get(x.strip()) or {"dest": x.strip(), "on": True, "incdir": job["include_source_dir"]}
               for x in str(f.get("extra_dests", "") or "").replace("\r\n", "\n").splitlines() if x.strip() and not x.strip().startswith("#")]
    job["extra_targets"] = extra_targets({"extra_targets": lst}, raw=True)
    job["extra_dests"] = "\n".join(t["dest"] for t in job["extra_targets"])[:4000]   # fuer aeltere Versionen und die API
    job["dests_parallel"] = f.get("dests_parallel") not in (None, "", False, "0", "false", "off")
    job["tags"] = job_tags({"tags": f.get("tags", "")})
    job["priority"] = f.get("priority") if f.get("priority") in PRIORITIES else "normal"
    job["note"] = str(f.get("note", "") or "").replace("\r\n", "\n").strip()[:4000]
    # Seit 1.62.0: Hinweis „Das ist zu beachten“ (gelb in Log und Formular, optional vor dem Start von Hand bestaetigen)
    job["caution"] = str(f.get("caution", "") or "").replace("\r\n", "\n").strip()[:2000]
    job["caution_confirm"] = bool(job["caution"]) and "caution_confirm" in f
    win_err = None
    if "window_on" in f:
        job["window"], win_err = timewin.clean({
            "start": f.get("window_start"), "end": f.get("window_end"), "mode": f.get("window_mode"),
            "days": [d for d in timewin.ALL_DAYS if f"window_day_{d}" in f]})
    else:
        job.pop("window", None)
        job["window_wait"] = ""
    if job["trigger"] != "time":
        job["schedule"] = old.get("schedule", "") if job_id else ""
    if job["trigger"] != "after":
        job["after_job"] = ""
    job["paused"] = "paused" in f
    pu = f.get("paused_until", "").strip()[:16]
    job["paused_until"] = pu if job["paused"] and re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", pu) else ""
    if job["paused"] and not old.get("paused"):
        job["paused_by"] = g.user or ""
    if not job["paused"]:
        job["paused_by"] = ""
    job["pause_chain"] = "stop" if f.get("pause_chain") == "stop" else "skip"
    twoway_err = None
    if job["direction"] == "bisync":
        job["delete_excluded"] = False
        job["bisync_conflict"] = f.get("bisync_conflict") if f.get("bisync_conflict") in BISYNC_CONFLICTS else "newer"
        md = str(f.get("bisync_max_delete", "") or "50").strip()
        if not md.isdigit() or not 1 <= int(md) <= 100:
            twoway_err = "Löschschutz: bitte 1 bis 100 Prozent angeben."
        job["bisync_max_delete"] = md
    if (job["direction"] == "bisync" or is_bisync(old)) and job["direction"] != old.get("direction", "mirror") \
            and not g.access.has("jobs.twoway"):
        twoway_err = "Dir fehlt das Recht „Zwei-Wege-Sync einrichten“."
    live_err = None
    if job["trigger"] == "live":
        job["live_interval"], job["live_full"], live_err = live_check(f.get("live_interval"), f.get("live_full"))
        job["live_mode"] = "fast" if f.get("live_mode") == "fast" else "mirror"
    live_reset_if_changed(old, job)
    bw_mode = f.get("bw_mode", "global")
    job["bw_mode"] = bw_mode if bw_mode in ("global", "custom", "off") else "global"
    bw_err = None
    if job["bw_mode"] == "custom":
        job["bw"], bw_err = bwlimit.clean(parse_bw(f.get("bw_json")))
    if g.access.has("jobs.notify") and (not api or "notify_mode" in f):
        job.update(job_notify_from_form(f, jobs.get(job_id)))
        if not api or "tpl_api" in f:
            job["msg_tpl_on"] = "msg_tpl_on" in f
            job["msg_tpl"] = msgtpl.form_templates(f, "jtpl_", msgtpl.JOB_EVENTS, load_settings().get("msg_templates"))
        job.pop("notify", None)
    vis_err = None
    if not api or "vis_mode" in f:
        vis, vis_err = vis_from_form(f)
        if vis == "all":
            job.pop("visible_to", None)
        else:
            job["visible_to"] = vis
    if not g.access.has("jobs.advanced"):
        job["extra_flags"] = old.get("extra_flags", "")
    ext_err = apply_extras(f, job, old) or flags_denied(job, old) or apply_encrypt(f, job, old, job_id)
    if not job_id:
        job["owner"] = g.get("owner") or g.user
    if job["source"] and not job["selection"] and job["source"] != old.get("source") and g.access.path_ok(job["source"]):
        fs = split_file_source(job["source"])   # Quelle ist eine einzelne Datei -> Elternordner + Auswahl
        if fs:
            job["source"], job["selection"] = fs[0], fs[1]
    if job["selection"]:
        job["selection"] = "\n".join(selection_list(job))
    if not job["name"] or not job["source"] or not job["dest"]:
        error = "Name, Quelle und Ziel sind Pflichtfelder."
    elif bw_err:
        error = bw_err
    elif vis_err:
        error = vis_err
    elif any(job[x] and (not job[x].isdigit() or int(job[x]) > 100000) for x in ("versions_keep", "versions_days")):
        error = "Versionen behalten: Anzahl bzw. Tage als Zahl (leer = unbegrenzt)."
    elif not g.access.job_ok(job_id or "", job):
        error = "Mit dieser Auswahl unter „Sichtbar für“ würdest du die Aufgabe selbst nicht mehr sehen."
    elif live_err:
        error = live_err
    elif twoway_err:
        error = twoway_err
    elif cw_err:
        error = cw_err
    elif win_err:
        error = win_err
    elif size_err:
        error = size_err
    elif ext_err:
        error = ext_err
    elif tg_err:
        error = tg_err
    elif job["extra_targets"] and (is_bisync(job) or job.get("encrypt")):
        error = i18n.t("Weitere Ziele gehen nur beim Spiegeln (Einweg) ohne Verschlüsselung.")
    elif any(not g.access.path_ok(t["dest"]) for t in job["extra_targets"]):
        error = i18n.t("Deine Rolle darf diesen Speicherort bzw. lokale Ordner nicht verwenden.")
    elif any(x.rstrip("/") in (job["source"].rstrip("/"), job["dest"].rstrip("/"), effective_dest(job).rstrip("/"))
             for t in job["extra_targets"] for x in (t["dest"], effective_dest(target_job(job, t)))):
        error = i18n.t("Weitere Ziele: Ein Ziel darf weder die Quelle noch das Hauptziel sein.")
    elif len({effective_dest(target_job(job, t)).rstrip("/") for t in job["extra_targets"]}) < len(job["extra_targets"]):
        error = i18n.t("Weitere Ziele: Jedes Ziel darf nur einmal vorkommen.")
    elif any(t["incdir"] and not source_basename(job["source"]) for t in job["extra_targets"]):
        error = "„Quellordner selbst mitkopieren“ geht nicht, wenn die Quelle die oberste Ebene eines Speicherorts ist."
    elif len(job["extra_targets"]) > MAX_TARGETS:
        error = i18n.t("Weitere Ziele: höchstens 10.")
    elif not g.access.path_ok(job["source"]) or not g.access.path_ok(job["dest"]):
        error = "Deine Rolle darf diesen Speicherort bzw. lokale Ordner nicht verwenden."
    elif any(".." in x.strip().split("/") for x in f.get("selection", "").splitlines()):
        error = "Die Auswahl darf kein „..“ enthalten."
    elif job["include_source_dir"] and not source_basename(job["source"]):
        error = "„Quellordner selbst mitkopieren“ geht nicht, wenn die Quelle die oberste Ebene eines Speicherorts ist."
    elif job["source"].rstrip("/") == effective_dest(job).rstrip("/") or job["source"].rstrip("/") == job["dest"].rstrip("/"):
        error = "Quelle und Ziel dürfen nicht gleich sein."
    elif is_bisync(job) and (effective_dest(job).rstrip("/").startswith(job["source"].rstrip("/") + "/")
                             or job["source"].rstrip("/").startswith(effective_dest(job).rstrip("/") + "/")):
        error = "Beim Zwei-Wege-Sync darf eine Seite nicht in der anderen liegen."
    elif job["max_delete"] and not job["max_delete"].isdigit():
        error = "Max. Löschungen muss eine Zahl sein (oder leer)."
    elif job["trigger"] == "after" and (chain_problem(jobs, job_id, job["after_job"])
                                        or not g.access.job_ok(job["after_job"], jobs.get(job["after_job"]))):
        error = chain_problem(jobs, job_id, job["after_job"]) or "Diese Aufgabe darfst du nicht als Auslöser wählen."
    elif job["trigger"] == "time" and not job["schedule"]:
        error = "Bitte eine Uhrzeit bzw. einen Zeitplan angeben oder „Nur manuell“ wählen."
    elif job["trigger"] == "time":
        try:
            CronTrigger.from_crontab(job["schedule"], timezone=TZ)
        except ValueError as e:
            error = f"Zeitplan ungültig: {e}"
    if not error:
        try:
            shlex.split(job["extra_flags"])
        except ValueError as e:
            error = f"Zusätzliche Optionen ungültig: {e}"
    return error


@app.route("/job/new", methods=["GET", "POST"])
@app.route("/job/<job_id>", methods=["GET", "POST"])
def edit_job(job_id=None):
    jobs = load_jobs()
    if job_id and job_id not in jobs:
        abort(404)
    job = dict(jobs.get(job_id, EMPTY_JOB))
    tpl_name = ""
    if not job_id and request.method == "GET" and request.args.get("tpl"):   # Aufgaben-Vorlage (seit 1.61.0)
        tf = plus.template_fields(request.args["tpl"])
        if tf:
            job.update(tf)
            tpl_name = next((x["name"] for x in plus.templates_view() if x["id"] == request.args["tpl"]), "")
    if not job_id and request.method == "GET":   # aus dem Datei-Browser: "Als Quelle/Ziel verwenden"
        for k in ("source", "dest"):
            if request.args.get(k):
                job[k] = request.args[k][:500]
    old = dict(job)
    error = None
    if request.method == "POST":
        error = apply_job_form(request.form, job, old, job_id, jobs)
        if not error:
            new_id, error = save_job_with_crypt(job_id, job)
        if not error:
            schedule_all()
            if request.form.get("after") == "dryrun" and can("jobs.run") and new_id:
                # „Speichern und testen“: gleich einen Testlauf starten und das Log zeigen
                start_job(new_id, dry_run=True, by=g.user or "Web", manual=True)
                return redirect(url_for("show_log", job_id=new_id))
            return redirect(url_for("index"))
    remotes = [r for r in list_remotes() if g.access.remote_ok(r["name"])]
    settings = load_settings()
    job.update(notify.job_config(settings, job))
    has_token = bool(job.get("notify_telegram_token"))
    job["notify_telegram_token"] = ""   # Token nie ins Formular schreiben
    job_ap = notify.apprise_list(job.get("notify_apprise_urls"))
    job["notify_apprise_urls"] = ""
    job["apprise_saved"] = ", ".join(notify.mask_url(u) for u in job_ap)
    glob = {"when": settings.get("when"), "webhook": bool(settings.get("webhook_url")),
            "smtp": bool(settings.get("smtp_host")), "telegram": bool(settings.get("telegram_token")),
            "webhook_url": settings.get("webhook_url"), "smtp_to": settings.get("smtp_to"),
            "telegram_chat_id": settings.get("telegram_chat_id"),
            "apprise": bool(settings.get("apprise_enabled")), "apprise_tag": settings.get("apprise_tag", ""),
            "apprise_ready": bool(notify.apprise_list(settings.get("apprise_urls")) or (settings.get("apprise_mode") == "api" and settings.get("apprise_api_key"))),
            "summary": notify.describe(settings, {"notify_mode": "global"})}
    glob["bw"] = bwlimit.describe(settings.get("bw"), settings.get("bw_unit") or "MB/s")
    job["trigger"] = trigger_of(job) if job_id or request.method == "POST" else "time"
    job.setdefault("live_interval", 1)
    job["live_mode"] = live_mode(job)
    job["direction"] = "bisync" if is_bisync(job) else "mirror"
    job["compare"], job["compare_window"], job["speed"] = compare_of(job), str(compare_window(job)), speed_of(job)
    if "live_full" not in job:
        job["live_full"] = LIVE_FULL_DEFAULT
    others = [{"id": jid, "name": j["name"], "trig": trigger_of(j),
               "loop": bool(job_id) and chain_problem(jobs, job_id, jid) is not None}
              for jid, j in sorted(jobs.items(), key=lambda kv: kv[1]["name"].lower())
              if jid != job_id and g.access.job_ok(jid, j)]
    followers = [j["name"] for jid, j in jobs.items() if job_id and trigger_of(j) == "after" and j.get("after_job") == job_id]
    jtpl = msgtpl.editor_data(msgtpl.JOB_EVENTS, job.get("msg_tpl"), settings.get("msg_templates"))
    return render_template("job.html", job=job, job_id=job_id, error=error, msg=session.pop("flash", None) if request.method == "GET" else None, remotes=remotes, tz=TZ, jtpl=jtpl, vis_opts=vis_options(),
                           glob=glob, has_token=has_token, others=others, followers=followers, bw_cfg=job.get("bw") or settings.get("bw") or bwlimit.EMPTY,
                           ssh_remotes=[r for r in remote_exec.ssh_remotes() if g.access.remote_ok(r)],
                           enc_locked=bool(job_id and crypt_section(crypt_remote_name(job_id))), enc_remote=crypt_remote_name(job_id or ""),
                           enc_min=ENC_PW_MIN, all_tags=all_tags(jobs), max_par=max_parallel(settings),
                           tg_init=extra_targets(job, raw=True), tg_status=job.get("dest_status") or {},
                           del_check=settings.get("save_delete_check", True) is not False,
                           tpl_name=tpl_name, job_templates=plus.templates_view() if not job_id else [],
                           end_opts=[(a, plus.after_label(a)) for a in plus.AFTER_ACTIONS] + ([(a, plus.after_label(a)) for a in plus.LOCAL_ACTIONS] if WINDOWS else []),
                           heal=job.get("heal") if job_id else None, notify_dry_global=settings.get("notify_dry", True) is not False,
                           rules_init=notify.clean_rules(job.get("notify_rules") or []), rule_text=notify.rule_text,
                           cond_wait=job.get("cond_wait") if job_id else None)


def parse_bw(raw):
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


PREVIEW_KEYS = ("source", "dest", "selection", "excludes", "include_source_dir", "direction", "delete_excluded", "no_delete", "compare", "compare_window", "checksum", "nosync", "nosync_dirs", "encrypt", "encrypt_remote")


def preview_job_from(f, saved=None):
    """Aufgabe fuer die Vorschau: gespeicherte Werte, ueberschrieben von Formular- bzw. API-Feldern."""
    job = {k: (saved or {}).get(k) for k in PREVIEW_KEYS}
    if f is not None and any(k in f for k in ("source", "dest")):
        job.update(source=str(f.get("source") or "").strip(), dest=str(f.get("dest") or "").strip(),
                   selection=str(f.get("selection") or "").replace("\r\n", "\n").strip()[:20000],
                   excludes=str(f.get("excludes") or "").replace("\r\n", "\n").strip(),
                   include_source_dir=f.get("include_source_dir") not in (None, "", False, "0", "false", "off"),
                   direction="bisync" if f.get("direction") == "bisync" else "mirror",
                   delete_excluded=f.get("delete_excluded") not in (None, "", False, "0", "false", "off"),
                   no_delete=f.get("no_delete") not in (None, "", False, "0", "false", "off"))
        if has_selection(job):
            job["include_source_dir"] = False
    if f is not None and f.get("compare") in COMPARE_MODES:
        job["compare"] = f.get("compare")
    if f is not None and f.get("compare_window"):
        job["compare_window"] = str(f.get("compare_window")).strip()
    job["source"], job["dest"] = (job.get("source") or "").strip(), (job.get("dest") or "").strip()
    return job


def preview_job(job):
    """Zielstruktur nach dem naechsten Lauf. Liefert (daten, fehler)."""
    if not job["source"] or not job["dest"]:
        return None, "Bitte zuerst Quelle und Ziel angeben."
    for side in (job["source"], job["dest"]):
        if not g.access.path_ok(side):
            return None, i18n.t("Keine Berechtigung für {0}.", side)
    if not has_selection(job):
        fs = split_file_source(job["source"])
        if fs:   # Quelle ist eine Datei: wie beim Speichern Ordner + Auswahl
            job["source"], job["selection"] = fs[0], fs[1]
    flt = filter_args(job)
    dest = effective_dest(job)
    if is_encrypted(job) and job.get("encrypt_remote") and (crypt_section(job["encrypt_remote"]) or {}).get("remote") == dest:
        dest = data_dest(job)   # verschluesseltes Ziel: entschluesselt ansehen
    bis = is_bisync(job)
    nodel = bool(job.get("no_delete")) and not bis
    dst_flt = [] if (job.get("delete_excluded") and not bis and not nodel and not selection_list(job)) else flt
    res = {}

    cmp = compare_of(job)
    hash_args = ["--hash"] if cmp == "checksum" else []   # Pruefsumme: wie beim Lauf, liest dafuer alle Dateien

    def ls(key, path, args):
        res[key] = rclone("lsjson", "-R", "--no-mimetype", *hash_args, *args, path, timeout=1800 if hash_args else 300)
    t = threading.Thread(target=ls, args=("dst", dest, dst_flt))
    t.start()
    ls("src", job["source"], flt)
    t.join()
    def why(out):
        lines = [x for x in out.splitlines() if x.strip() not in ("[", "]", "")]
        errs = [re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (ERROR|NOTICE) ?: ?", "", x) for x in lines if "ERROR" in x]
        return (errs[0] if errs else (lines[-1] if lines else ""))[-300:]
    rc, out = res["src"]
    if rc != 0:
        return None, i18n.t("Quelle lässt sich nicht lesen: {0}", why(out))
    try:
        src_items = json.loads(out or "[]")
    except ValueError:
        return None, "Quelle: unerwartete Antwort von rclone."
    rc, out = res["dst"]
    dest_missing = False
    if rc != 0:
        if any(w in out.lower() for w in ("not found", "doesn't exist", "no such")):
            dst_items, dest_missing = [], True
        else:
            return None, i18n.t("Ziel lässt sich nicht lesen: {0}", why(out))
    else:
        try:
            dst_items = json.loads(out or "[]")
        except ValueError:
            return None, "Ziel: unerwartete Antwort von rclone."
    entries = preview.compute(src_items, dst_items, "bisync" if bis else "mirror", delete_extra=not nodel, compare=cmp, window=compare_window(job))
    tree, truncated = preview.build_tree(entries)
    dels = sorted(((p, e[2]) for p, e in entries.items() if e[1] == "delete" and not e[0]), key=lambda x: x[0].lower())
    return {"source": job["source"], "dest": dest, "mode": "bisync" if bis else "mirror", "dest_missing": dest_missing,
            "selection": selection_list(job), "summary": preview.summary(entries), "truncated": truncated,
            "max_files": preview.MAX_FILES, "tree": tree,
            "deleted": [{"path": p, "size": z} for p, z in dels[:500]], "deleted_count": len(dels), "deleted_bytes": sum(z for _, z in dels)}, None


@app.post("/job/preview")
@app.post("/job/<job_id>/preview")
def job_preview(job_id=None):
    """Vorschau der Ordnerstruktur im Ziel (mit den noch nicht gespeicherten Werten aus dem Formular)."""
    saved = load_jobs().get(job_id) if job_id else None
    if job_id and saved is None:
        return {"ok": False, "error": i18n.t("Aufgabe nicht gefunden.")}, 404
    data, err = preview_job(preview_job_from(request.form, saved))
    if err:
        return {"ok": False, "error": i18n.t(err)}, 400
    return dict(data, ok=True)


@app.post("/job/preview/page")
@app.post("/job/<job_id>/preview/page")
def job_preview_page(job_id=None):
    """Ergebnis-Vorschau als eigene Seite im Stil von „Dateien“ (schreibgeschuetzt)."""
    saved = load_jobs().get(job_id) if job_id else None
    if job_id and saved is None:
        return render_template("preview_page.html", err=i18n.t("Aufgabe nicht gefunden."), job_id=None, data={}), 404
    data, err = preview_job(preview_job_from(request.form, saved))
    return render_template("preview_page.html", err=i18n.t(err) if err else "", job_id=job_id, data=data or {})


@app.post("/job/notify-test")
@app.post("/job/<job_id>/notify-test")
def job_notify_test(job_id=None):
    """Testnachricht mit den (noch nicht gespeicherten) Einstellungen aus dem Formular."""
    old = load_jobs().get(job_id, {}) if job_id else {}
    cfg = job_notify_from_form(request.form, old)
    cfg["name"] = request.form.get("name") or "Test"
    when, eff = notify.effective(load_settings(), cfg)
    if when == "never":
        return {"ok": False, "results": {}, "error": "Benachrichtigungen sind für diese Aufgabe aus."}
    tj = {"msg_tpl_on": "msg_tpl_on" in request.form,
          "msg_tpl": msgtpl.form_templates(request.form, "jtpl_", msgtpl.JOB_EVENTS, load_settings().get("msg_templates"))}
    vals = {k: v for k, v in msgtpl.sample("run_ok").items() if k not in ("datum", "zeit", "version", "titel")}
    vals.update(job=cfg["name"], quelle=request.form.get("source", "-"), ziel=request.form.get("dest", "-"),
                testlauf=" (Test der Benachrichtigung)", gestartet_von=g.user or "")
    ev = notify.event(eff, "run_ok", vals, tj, status="test", ok=True, job=cfg["name"],
                      source=vals["quelle"], dest=vals["ziel"])
    results = notify.send(eff, ev, force=True)
    if not results:
        return {"ok": False, "results": {}, "error": "Kein Kanal aktiv."}
    return {"ok": all(v is None for v in results.values()), "results": results}


@app.post("/job/<job_id>/delete")
def delete_job(job_id):
    stop_job(job_id)
    with _lock:
        jobs = load_jobs()
        name = (jobs.pop(job_id, None) or {}).get("name")
        for j in jobs.values():   # Folgeaufgaben verlieren ihren Ausloeser
            if trigger_of(j) == "after" and j.get("after_job") == job_id:
                j.update(trigger="manual", after_job="")
        save_jobs(jobs)
    shutil.rmtree(os.path.join(LOG_DIR, job_id), ignore_errors=True)
    group_store.drop_job(job_id)
    schedule_all()
    if name is not None and not getattr(g, "bridge", None):
        session["flash"] = i18n.t("Aufgabe „{0}“ entfernt.", name)
    return redirect(url_for("index"))


# Beim Duplizieren nicht mitkopiert: Verlauf, Laufzustand, Zwei-Wege-Status und Live-Zustand
DUP_SKIP = ("history", "last_status", "last_run", "bisync_ready", "bisync_need_resync", "live_state", "live_last",
            "live_checked", "live_failing", "live_fail_count", "window_wait", "paused_by", "owner")


def duplicate_job_data(job_id, name=None, user=None):
    """Kopie einer Aufgabe anlegen (abgeschaltet, damit sie nicht doppelt startet). Liefert (neue_id, aufgabe)."""
    with _lock:
        jobs = load_jobs()
        src = jobs[job_id]
        new = {k: copy.deepcopy(v) for k, v in src.items() if k not in DUP_SKIP and not k.startswith("_")}
        names = {j.get("name") for j in jobs.values()}
        base = (name or "").strip() or i18n.t("{0} (Kopie)", src.get("name", ""))
        nm, n = base, 2
        while not name and nm in names:
            nm, n = f"{base} {n}", n + 1
        new.update(name=nm, enabled=False, owner=user or g.get("owner") or g.user)
        if trigger_of(src) == "live":
            new["enabled"] = False
        nid = uuid.uuid4().hex[:8]
        if new.get("encrypt_remote"):   # eigener crypt-Speicherort mit demselben Schluessel
            nn = crypt_copy(new["encrypt_remote"], nid)
            if nn:
                new["encrypt_remote"] = nn
            else:
                new.pop("encrypt_remote", None)
                new["encrypt"] = False
        jobs[nid] = new
        save_jobs(jobs)
    schedule_all()
    return nid, new


@app.post("/job/<job_id>/duplicate")
def duplicate_job(job_id):
    if job_id not in load_jobs():
        abort(404)
    nid, new = duplicate_job_data(job_id, request.form.get("name"))
    session["flash"] = i18n.t("Kopie „{0}“ angelegt. Sie ist noch ausgeschaltet: Ziel prüfen und dann einschalten.", new["name"])
    return redirect(url_for("edit_job", job_id=nid))


# ---------------------------------------------------------------- Mehrfachauswahl (seit 1.56.0)
JOB_BULK = {"run": "jobs.run", "solo": "jobs.run", "dry": "jobs.dryrun", "verify": "jobs.run", "pause": "jobs.edit",
            "resume": "jobs.edit", "duplicate": "jobs.create", "delete": "jobs.delete"}
REMOTE_BULK = {"test": "remotes.test", "duplicate": "remotes.create", "delete": "remotes.delete"}


def bulk_jobs(action, ids, by):
    """Eine Aktion fuer mehrere Aufgaben. Liefert (erledigt, uebersprungen) als Listen von Namen."""
    jobs = load_jobs()
    done, skipped = [], []
    for jid in dict.fromkeys(ids):
        j = jobs.get(jid)
        if not j or not g.access.job_ok(jid, j):
            continue
        name = j.get("name", jid)
        if action in ("run", "solo", "dry", "verify"):
            ok = start_job(jid, dry_run=action == "dry", by=by, manual=True, solo=action == "solo",
                           mode="verify" if action == "verify" else "full")
            (done if ok else skipped).append(name)
            if ok:
                audit_add("run", {"dry": "Testlauf gestartet", "verify": "Prüflauf gestartet"}.get(action, "gestartet"), name,
                          detail="Mehrfachauswahl" + (", ohne Folgeaufgaben" if action == "solo" else ""))
        elif action in ("pause", "resume"):
            with _lock:
                jj = load_jobs()
                if jid in jj:
                    if action == "resume":
                        jj[jid].update(paused=False, paused_until="", paused_by="")
                    else:
                        jj[jid].update(paused=True, paused_until="", paused_by=g.user or "")
                    save_jobs(jj)
            done.append(name)
        elif action == "duplicate":
            duplicate_job_data(jid, user=g.user)
            done.append(name)
        elif action == "delete":
            stop_job(jid)
            with _lock:
                jj = load_jobs()
                jj.pop(jid, None)
                for o in jj.values():
                    if trigger_of(o) == "after" and o.get("after_job") == jid:
                        o.update(trigger="manual", after_job="")
                save_jobs(jj)
            shutil.rmtree(os.path.join(LOG_DIR, jid), ignore_errors=True)
            done.append(name)
    if action in ("pause", "resume", "duplicate", "delete") and done:
        schedule_all()
    return done, skipped


BULK_TEXT = {"run": "{0} Aufgaben gestartet.", "solo": "{0} Aufgaben ohne Folgeaufgaben gestartet.",
             "dry": "{0} Testläufe gestartet.", "verify": "{0} Prüfläufe gestartet.", "pause": "{0} Aufgaben pausiert.",
             "resume": "{0} Aufgaben fortgesetzt.", "duplicate": "{0} Aufgaben dupliziert (Kopien sind ausgeschaltet).",
             "delete": "{0} Aufgaben entfernt."}


@app.post("/jobs/bulk")
def jobs_bulk():
    action = request.form.get("action", "")
    if action not in JOB_BULK:
        abort(400)
    done, skipped = bulk_jobs(action, request.form.getlist("ids"), g.user or "Web")
    text = i18n.t(BULK_TEXT[action], len(done))
    if skipped:
        text += " " + i18n.t("Nicht gestartet (läuft schon oder pausiert): {0}", ", ".join(skipped))
    if request.headers.get("Accept", "").startswith("application/json"):
        return {"ok": True, "action": action, "done": done, "skipped": skipped, "message": text}
    session["flash"] = text
    return redirect(url_for("index"))


def _dup_remote_name(name):
    names = {r["name"] for r in list_remotes()}
    nm, n = f"{name}-kopie", 2
    while nm in names:
        nm, n = f"{name}-kopie{n}", n + 1
    return nm


def _short_err(txt):
    """Aussagekraeftigste Zeile einer rclone-Fehlerausgabe, ohne Zeitstempel."""
    lines = [l.strip() for l in (txt or "").splitlines() if l.strip()]
    pick = next((l for l in reversed(lines) if "CRITICAL" in l), None) or next((l for l in lines if "ERROR" in l), None) or (lines[-1] if lines else "")
    return re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (CRITICAL|ERROR|NOTICE) ?:? ?", "", pick)[:300]


def bulk_remotes(action, names):
    """Eine Aktion fuer mehrere Speicherorte. Liefert eine Liste {name, ok, text}."""
    known = {r["name"]: r for r in list_remotes()}
    out = []
    for name in dict.fromkeys(names):
        if name not in known or not g.access.remote_ok(name):
            continue
        if action == "test":
            path = f"{name}:/" if known[name]["type"] in ABS_ROOT_TYPES else f"{name}:"
            rc, txt = rclone("lsf", path, "--max-depth", "1", "--dirs-only", timeout=30)
            out.append({"name": name, "ok": rc == 0, "text": i18n.t("Verbindung OK") if rc == 0 else _short_err(txt)})
            audit_add("remote", "Verbindung getestet", name, detail="Mehrfachauswahl" + (": OK" if rc == 0 else ": Fehler"))
        elif action == "duplicate":
            new = _dup_remote_name(name)
            err = duplicate_remote_data(name, new)
            out.append({"name": name, "ok": not err, "text": i18n.t(err) if err else new})
        elif action == "delete":
            rclone("config", "delete", name)
            _pending.pop(name, None)
            meta = DB.get_map("remote_meta")
            if meta.pop(name, None) is not None:
                DB.put_map("remote_meta", meta)
            out.append({"name": name, "ok": True, "text": ""})
    return out


@app.post("/remotes/bulk")
def remotes_bulk():
    action = request.form.get("action", "")
    if action not in REMOTE_BULK:
        abort(400)
    res = bulk_remotes(action, request.form.getlist("ids"))
    if request.headers.get("Accept", "").startswith("application/json"):
        return {"ok": True, "action": action, "results": res}
    good = [r for r in res if r["ok"]]
    bad = [r for r in res if not r["ok"]]
    if action == "test":
        msg = "\n".join(("✓ " if r["ok"] else "✗ ") + r["name"] + ("" if r["ok"] else ": " + r["text"]) for r in res)
        return render_remotes(msg=msg if not bad else None, err=msg if bad else None)
    if action == "duplicate":
        msg = i18n.t("{0} Speicherorte dupliziert: {1}", len(good), ", ".join(f"{r['name']} → {r['text']}" for r in good))
    else:
        msg = i18n.t("{0} Speicherorte gelöscht.", len(good))
    if bad:
        return render_remotes(msg=msg if good else None, err="\n".join(f"{r['name']}: {r['text']}" for r in bad))
    return render_remotes(msg=msg)


@app.post("/job/<job_id>/run")
def run_job(job_id):
    targets = None
    if request.form.get("failed_targets") in ("1", "on", "true"):   # seit 1.59.0: nur fehlgeschlagene Ziele neu starten
        job = load_jobs().get(job_id) or {}
        targets = failed_targets(job)
        if not targets:
            session["flash"] = "Beim letzten Lauf ist kein Ziel fehlgeschlagen."
            return redirect(url_for("show_log", job_id=job_id))
    elif request.form.getlist("target"):
        targets = [x for x in request.form.getlist("target") if x]
    start_job(job_id, dry_run=request.form.get("dry") == "1", by=g.user or "Web", manual=True,
              solo=request.form.get("solo") in ("1", "on", "true") or bool(targets), targets=targets)
    return redirect(url_for("show_log", job_id=job_id))


_PCT_RE = re.compile(r"(\d{1,3})%")
_BYTES_RE = re.compile(r"([\d.]+)\s*([KMGTPE]?)i?B(?:ytes)?\s*/\s*[\d.]+\s*[KMGTPE]?i?B(?:ytes)?,\s*(?:-|\d{1,3}%)")
_BYTES_CACHE = {}


def transferred_bytes(log_path):
    """Uebertragene Datenmenge eines Laufs aus der letzten rclone-Statuszeile (Bytes, None = unbekannt)."""
    try:
        with open(log_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 16384))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(tail):
        m = _BYTES_RE.search(line)
        if m:
            return int(float(m.group(1)) * 1024 ** " KMGTPE".index(m.group(2) or " "))
    return 0 if tail else None


def _run_bytes(jid, h):
    """Datenmenge eines Laufs aus dem Verlauf; aeltere Laeufe ohne Wert einmal aus dem Log lesen (nur im Speicher)."""
    if "bytes" in h:
        return h["bytes"]
    key = (jid, h.get("run"))
    if key not in _BYTES_CACHE and h.get("run"):
        _BYTES_CACHE[key] = transferred_bytes(run_log_path(jid, h["run"]))
    return _BYTES_CACHE.get(key)


def run_progress(log_path):
    """Letzte rclone-Statuszeile eines laufenden Logs: (Prozent, Kurztext)."""
    try:
        with open(log_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 8192))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return 0, ""
    for line in reversed(tail):
        if "ETA" in line and "%" in line:
            m = _PCT_RE.search(line)
            text = line.split("NOTICE:", 1)[-1].strip() if "NOTICE:" in line else line.strip()
            return (min(100, int(m.group(1))) if m else 0), text[:160]
    return 0, ""


def running_jobs_data():
    jobs = load_jobs()
    out = []
    for jid, run_id in list(_current_run.items()):
        j = jobs.get(jid)
        if not j or jid not in _running or not g.access.job_ok(jid, j):
            continue
        pc, stats = run_progress(run_log_path(jid, run_id))
        try:
            started = datetime.datetime.strptime(run_id[:15], "%Y%m%d-%H%M%S").strftime("%d.%m.%Y %H:%M:%S")
        except ValueError:
            started = run_id
        out.append({"id": jid, "name": j["name"], "run": run_id, "started": started, "progress": pc, "stats": stats,
                    "path": f"{j['source']} ⇄ {effective_dest(j)}" if is_bisync(j) else f"{j['source']} → {effective_dest(j)}",
                    "direction": "bisync" if is_bisync(j) else "mirror", "live": trigger_of(j) == "live"})
    return sorted(out, key=lambda x: x["name"].lower())


@app.get("/jobs/running")
def jobs_running():
    return {"ok": True, "jobs": running_jobs_data()}


@app.post("/job/<job_id>/resync")
def resync_job(job_id):
    """Zwei-Wege-Sync neu zusammenfuehren (--resync), z. B. nach einem Abbruch."""
    job = load_jobs().get(job_id) or abort(404)
    if not is_bisync(job):
        abort(400)
    ok = start_job(job_id, dry_run=request.form.get("dry") == "1", by=g.user or "Web", manual=True, resync=True)
    if ok:
        update_job(job_id, bisync_need_resync=False)
    return redirect(url_for("show_log", job_id=job_id))


@app.post("/job/<job_id>/pause")
def job_pause(job_id):
    """Pausieren (dauerhaft, fuer X Stunden oder bis Datum) oder fortsetzen."""
    f = request.form
    with _lock:
        jobs = load_jobs()
        job = jobs.get(job_id) or abort(404)
        if f.get("action") == "resume":
            job.update(paused=False, paused_until="", paused_by="")
        else:
            until = ""
            if f.get("hours", "").strip().isdigit() and int(f["hours"]) > 0:
                until = (datetime.datetime.now() + datetime.timedelta(hours=int(f["hours"]))).strftime("%Y-%m-%dT%H:%M")
            elif re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", f.get("until", "")):
                until = f["until"]
            if until and until <= datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"):
                until = ""
            job.update(paused=True, paused_until=until, paused_by=g.user or "")
        save_jobs(jobs)
    schedule_all()
    back = f.get("back", "")
    return redirect(safe_back(back, url_for("index")))


# ---------------------------------------------------------------- FreeFileSync-Import (seit 1.58.0)
def ffs_create(pairs, trigger="manual", schedule="", enabled=False):
    """Vorschlaege als Aufgaben anlegen (gleiche Pruefungen wie im Formular). Liefert (angelegt [(id, name)], fehler [(name, text)])."""
    made, errs = [], []
    for p in pairs:
        data = ffsimport.job_fields(p, trigger, schedule, enabled)
        origin = p.get("origin") or ""
        if origin:   # rsync, Syncthing, Duplicati (seit 1.61.0): eigener Hinweis und ggf. eigener Zeitplan
            data["note"] = i18n.t("Importiert aus {0}", origin) + ": " + (p.get("left") or p.get("source") or "") + " → " + \
                (p.get("right") or p.get("dest") or "")
            if p.get("schedule") and p.get("use_schedule"):
                data.update(trigger="time", schedule=p["schedule"])
        try:
            res = api._save_job(None, data)
            made.append((res["id"], res["name"]))
        except api.ApiError as e:
            errs.append((p.get("name", ""), i18n.translate(e.msg)))
    if made:
        audit_add("job", "importiert", ", ".join(n for _, n in made), detail=f"{len(made)} Aufgabe(n)")
    return made, errs


@app.route("/jobs/import", methods=["GET", "POST"])
def jobs_import():
    f = request.form
    remotes = [r["name"] for r in list_remotes() if g.access.remote_ok(r["name"])]
    ctx = {"mappings": f.get("mappings", ""), "trigger": f.get("trigger", "manual"), "schedule": f.get("schedule", "0 3 * * *"),
           "enabled": "enabled" in f, "remotes": remotes, "err": None, "res": None}
    if request.method == "POST" and f.get("step") == "create":
        try:
            pairs = json.loads(base64.b64decode(f.get("data", "")).decode("utf-8"))
        except Exception:  # noqa: BLE001
            pairs = []
        chosen = []
        for i, p in enumerate(pairs if isinstance(pairs, list) else []):
            if f"use_{i}" not in f:
                continue
            p = dict(p, name=f.get(f"name_{i}", p.get("name", "")).strip(), source=f.get(f"source_{i}", p.get("source", "")).strip(),
                     dest=f.get(f"dest_{i}", p.get("dest", "")).strip(), use_schedule=f"sched_{i}" in f)
            chosen.append(p)
        if not chosen:
            ctx["err"] = i18n.t("Bitte mindestens ein Ordnerpaar auswählen.")
        else:
            made, errs = ffs_create(chosen, ctx["trigger"], ctx["schedule"], ctx["enabled"])
            schedule_all()
            if not errs:
                session["flash"] = i18n.t("{0} Aufgabe(n) importiert.", len(made))
                return redirect(url_for("index"))
            ctx["err"] = "; ".join(f"{n}: {e}" for n, e in errs)
            if made:
                ctx["err"] = i18n.t("{0} Aufgabe(n) angelegt.", len(made)) + " " + ctx["err"]
            ctx["res"] = {"pairs": [p for p in chosen if p["name"] in [n for n, _ in errs]], "warnings": [], "name": ""}
    elif request.method == "POST":
        up = request.files.get("file")
        blob = up.read(ffsimport.MAX_BYTES + 1) if up and up.filename else (f.get("xml") or f.get("text") or "").encode("utf-8")
        fmt = f.get("fmt") if f.get("fmt") in ("auto", "ffs", "rsync", "syncthing", "duplicati") else "auto"
        ctx["fmt"] = fmt
        if not blob:
            ctx["err"] = i18n.t("Bitte eine Datei auswählen.")
        else:
            fname = up.filename if up and up.filename else ""
            kind = importers.detect(blob, fname) if fmt == "auto" else fmt
            info = {r: remote_exec.remote_info(r) for r in remotes}
            try:
                if kind == "rsync":
                    ctx["res"] = importers.parse_rsync(blob.decode("utf-8", "replace"), info, ctx["mappings"])
                elif kind == "syncthing":
                    ctx["res"] = importers.parse_syncthing(blob, info, ctx["mappings"])
                elif kind == "duplicati":
                    ctx["res"] = importers.parse_duplicati(blob, info, ctx["mappings"])
                else:
                    ctx["res"] = ffsimport.parse(blob, fname, remotes, ctx["mappings"])
            except (ffsimport.ImportError_, importers.ImportError_) as e:
                ctx["err"] = i18n.t(str(e))
    if ctx["res"]:
        ctx["data"] = base64.b64encode(json.dumps(ctx["res"]["pairs"], ensure_ascii=False).encode("utf-8")).decode()
    return render_template("ffs_import.html", **ctx)


# ---------------------------------------------------------------- Kalender (iCal) der geplanten Laeufe (seit 1.58.0)
def ical_days(s=None):
    try:
        return max(1, min(90, int((s or load_settings()).get("ical_days") or 14)))
    except ValueError:
        return 14


def _ics_response(text, name="mirrorsync.ics", download=True):
    resp = flask.Response(text, mimetype="text/calendar")
    resp.headers["Content-Type"] = "text/calendar; charset=utf-8"
    resp.headers["Cache-Control"] = "no-cache"
    if download:
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return resp


@app.get("/schedules/calendar.ics")
def schedules_ics():
    return _ics_response(ical.build(load_jobs(), ical_days(), visible=g.access.job_ok))


@app.get("/calendar/<token>.ics")
def calendar_feed(token):
    """Abo-Adresse fuer Kalender-Apps: Token pro Benutzer, zeigt nur die Aufgaben, die dieser Benutzer sehen darf."""
    if not token or len(token) < 20:
        abort(404)
    for name, u in store.load().items():
        tok = u.get("ical_token") or ""
        if tok and hmac.compare_digest(tok, token) and not u.get("disabled"):
            acc = make_access(name, u.get("role"))
            if not acc.has("jobs.view"):
                abort(404)
            return _ics_response(ical.build(load_jobs(), ical_days(), visible=acc.job_ok), download=False)
    abort(404)


def ical_url(token):
    base = (load_settings().get("public_url") or "").strip().rstrip("/") or request.host_url.rstrip("/")
    return f"{base}/calendar/{token}.ics" if token else ""


@app.post("/account/ical")
def account_ical():
    """Persoenliche Kalender-Abo-Adresse anlegen, erneuern oder loeschen."""
    if request.form.get("action") == "delete":
        store.update(g.user, ical_token="")
        audit_add("user", "Kalender-Abo gelöscht", g.user)
        session["flash"] = i18n.t("Kalender-Abo gelöscht. Die alte Adresse funktioniert nicht mehr.")
    else:
        store.update(g.user, ical_token=secrets.token_urlsafe(24))
        audit_add("user", "Kalender-Abo erstellt", g.user)
        session["flash"] = i18n.t("Kalender-Abo erstellt. Die Adresse steht unter „Kalender-Abo (iCal)“.")
    return redirect(url_for("account") + "#ical")


@app.post("/maintenance")
def maintenance_toggle():
    """Wartungsmodus ein (dauerhaft, fuer X Stunden oder bis Datum) oder aus (seit 1.58.0)."""
    f = request.form
    if f.get("action") == "off":
        set_maintenance(False, by=g.user or "")
        audit_add("system", "Wartungsmodus beendet", "Wartungsmodus")
        session["flash"] = i18n.t("Wartungsmodus beendet. Zeitpläne laufen wieder.")
    else:
        until = maintenance_until(f.get("hours"), f.get("until"))
        set_maintenance(True, until=until, by=g.user or "", reason=f.get("reason", "").strip())
        audit_add("system", "Wartungsmodus eingeschaltet", "Wartungsmodus", detail=("bis " + until.replace("T", " ")) if until else "bis zum Beenden")
        session["flash"] = i18n.t("Wartungsmodus eingeschaltet. Es startet nichts automatisch.")
    back = f.get("back", "")
    return redirect(safe_back(back, url_for("index")))


def maintenance_until(hours=None, until=None):
    """Ende des Wartungsmodus aus Stunden oder Datum (JJJJ-MM-TTTHH:MM). Leer = bis zum Beenden."""
    now = datetime.datetime.now()
    try:
        h = float(str(hours).replace(",", ".")) if hours not in (None, "") else 0
    except ValueError:
        h = 0
    if h > 0:
        return (now + datetime.timedelta(hours=min(h, 24 * 366))).strftime("%Y-%m-%dT%H:%M")
    u = str(until or "").strip()[:16].replace(" ", "T")
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", u) and u > now.strftime("%Y-%m-%dT%H:%M"):
        return u
    return ""


@app.post("/job/<job_id>/stop")
def stop(job_id):
    stop_job(job_id)
    return redirect(url_for("show_log", job_id=job_id))


@app.get("/job/<job_id>/log")
def show_log(job_id):
    """Uebersicht aller gespeicherten Laeufe einer Aufgabe; zeigt den neuesten bzw. laufenden Lauf."""
    job = load_jobs().get(job_id) or abort(404)
    running = job_id in _running
    hist = job.get("history", [])
    current = _current_run.get(job_id) or (hist[0].get("run") if hist else None)
    if current and not os.path.exists(run_log_path(job_id, current)):
        current = None   # Log schon aufgeraeumt
    runs, days = keep_limits()
    dest_rows, failed = target_status_view(job), (failed_targets(job) if not running else [])
    job = dict(job, dest=effective_dest(job))
    follower_names = sorted((j["name"] for j in load_jobs().values() if trigger_of(j) == "after" and j.get("after_job") == job_id),
                            key=str.lower)
    return render_template("log.html", job=job, job_id=job_id, current=current, queued=queue_pos(job_id), follower_names=follower_names, msg=session.pop("flash", None),
                           forecast=runforecast.run_forecast(job),
                           dest_rows=dest_rows, failed_dests=failed, usage_hist=bool(usage_history(job_id)),
                           running=running, auto_refresh=False, keep_runs=runs, keep_days=days,
                           has_file={h.get("run"): bool(h.get("run")) and os.path.exists(run_log_path(job_id, h["run"]))
                                     for h in hist})


LOG_FILTERS = {"all": "Alle", "error": "Fehler", "warn": "Warnungen", "copied": "Kopiert", "deleted": "Gelöscht", "notice": "Hinweise"}
MAX_LINES = 5000
TAIL_START = 100_000     # Live-Log: beim ersten Abruf hoechstens die letzten 100 KB
TAIL_CHUNK = 2_000_000   # pro Abruf hoechstens 2 MB nachladen


def _log_line_out(line):
    """Hinweiszeilen (=== … ===) in die Sprache der Anfrage uebersetzen."""
    return i18n.translate(line) if line.startswith("===") else line


def log_tail(job_id, run_id, pos=None, flt="all", q=""):
    """Neue Zeilen eines Lauf-Logs ab Byte-Position pos (Live-Log seit 1.58.0).
    pos=None: die letzten TAIL_START Bytes. Liefert dict mit pos (naechste Position), lines [[art, text]], live."""
    path = run_log_path(job_id, run_id)
    size = os.path.getsize(path)
    start = max(0, size - TAIL_START) if pos is None else max(0, min(int(pos), size))
    cut = pos is None and start > 0
    if pos is not None and int(pos) > size:   # Datei neu angelegt/gekuerzt: von vorn
        start, cut = 0, False
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read(TAIL_CHUNK)
    end = data.rfind(b"\n")
    live = _current_run.get(job_id) == run_id
    if end < 0:
        # noch keine ganze Zeile: bei laufendem Lauf auf den Rest warten
        data, nxt = (b"", start) if live else (data, start + len(data))
    else:
        if not live and start + len(data) >= size:
            end = len(data) - 1   # Lauf zu Ende: auch die letzte Zeile ohne Zeilenumbruch
        data, nxt = data[:end + 1], start + end + 1
    text = data.decode("utf-8", "replace")
    rows = text.splitlines()
    if cut and rows:
        rows = rows[1:]   # erste Zeile ist abgeschnitten
    q = (q or "").lower()
    out = []
    for ln in rows:
        kind = notify.classify(ln)
        if (flt == "all" or kind == flt) and (not q or q in ln.lower()):
            out.append([kind, _log_line_out(ln)])
    return {"ok": True, "pos": nxt, "size": size, "lines": out, "live": live, "more": nxt < size,
            "skipped": start if cut else 0}


@app.get("/job/<job_id>/run/<run_id>/tail")
def run_tail(job_id, run_id):
    """JSON fuer das Live-Log: neue Zeilen seit pos, auch waehrend eines Laufs."""
    load_jobs().get(job_id) or abort(404)
    if not RUN_ID_RE.match(run_id) or not os.path.exists(run_log_path(job_id, run_id)):
        abort(404)
    pos = request.args.get("pos")
    flt = request.args.get("f", "all") if request.args.get("f") in LOG_FILTERS else "all"
    try:
        pos = None if pos in (None, "") else int(pos)
    except ValueError:
        pos = None
    res = log_tail(job_id, run_id, pos, flt, request.args.get("q", "").strip())
    job = load_jobs().get(job_id) or {}
    entry = next((h for h in job.get("history", []) if h.get("run") == run_id), None)
    res["status"] = "laeuft" if res["live"] else (entry or {}).get("status", "")
    return res


@app.get("/job/<job_id>/run/<run_id>")
def show_run(job_id, run_id):
    job = load_jobs().get(job_id) or abort(404)
    if not RUN_ID_RE.match(run_id) or not os.path.exists(run_log_path(job_id, run_id)):
        abort(404)
    flt = request.args.get("f", "all") if request.args.get("f") in LOG_FILTERS else "all"
    q = request.args.get("q", "").strip()
    counts = {k: 0 for k in LOG_FILTERS}
    lines, total = [], 0
    live = _current_run.get(job_id) == run_id
    path = run_log_path(job_id, run_id)
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        raw = f.read(size)
    if live and not raw.endswith(b"\n") and b"\n" in raw:
        raw = raw[:raw.rfind(b"\n") + 1]   # halbe letzte Zeile holt das Live-Log nach
    end_pos = len(raw)
    for line in raw.decode("utf-8", "replace").splitlines(True):
        kind = notify.classify(line)
        counts["all"] += 1
        if kind in counts:
            counts[kind] += 1
        if (flt == "all" or kind == flt) and (not q or q.lower() in line.lower()):
            total += 1
            lines.append((kind, _log_line_out(line.rstrip("\n"))))
            if len(lines) > MAX_LINES:
                lines.pop(0)
    entry = next((h for h in job.get("history", []) if h.get("run") == run_id), None)
    return render_template("run.html", job=dict(job, dest=effective_dest(job)), job_id=job_id, run_id=run_id,
                           entry=entry, lines=lines, total=total, counts=counts, flt=flt, q=q, filters=LOG_FILTERS,
                           live=live, auto_refresh=False, max_lines=MAX_LINES, end_pos=end_pos)


# ---------------------------------------------------------------- Zwei Laeufe vergleichen (seit 1.58.0)
_RUN_RX = [
    ("copied", re.compile(r"(?:INFO\s+|NOTICE): (.+?): (?:Copied \((?:new|replaced existing)\)|Skipped copy as --dry-run)")),
    ("deleted", re.compile(r"(?:INFO\s+|NOTICE): (.+?): (?:Deleted|Moved into backup dir|Skipped delete as --dry-run)")),
    ("renamed", re.compile(r"(?:INFO\s+|NOTICE): (.+?): (?:Moved \(server-side\)|Renamed|Skipped move as --dry-run)")),
    ("errors", re.compile(r"ERROR : (.+?): (.+)$")),
]
COMPARE_KINDS = ("copied", "deleted", "renamed", "errors")
COMPARE_MAX = 1000


def run_files(job_id, run_id):
    """Dateien eines Laufs aus seinem Log: {art: {pfad: text}} fuer kopiert, geloescht, umbenannt, Fehler."""
    out = {k: {} for k in COMPARE_KINDS}
    try:
        with open(run_log_path(job_id, run_id), encoding="utf-8", errors="replace") as f:
            for line in f:
                for kind, rx in _RUN_RX:
                    m = rx.search(line)
                    if m:
                        path = m.group(1).strip()
                        if kind == "errors" and (" " in path and ":" in path or path.startswith(("Attempt", "Failed to"))):
                            path = "–"   # allgemeine Fehlermeldung ohne Dateinamen
                        out[kind].setdefault(path, (m.group(2).strip() if kind == "errors" else ""))
                        break
    except OSError:
        pass
    return out


def compare_runs(job_id, job, a, b):
    """Was hat sich zwischen Lauf a und Lauf b geaendert? a ist der aeltere. Liefert dict fuer GUI und API."""
    hist = {h.get("run"): h for h in job.get("history", [])}
    if a not in hist or b not in hist:
        raise ValueError(i18n.t("Lauf nicht gefunden."))
    if hist[a].get("start", "") > hist[b].get("start", ""):
        a, b = b, a
    fa, fb = run_files(job_id, a), run_files(job_id, b)
    res = {"a": dict(hist[a], run=a), "b": dict(hist[b], run=b), "kinds": {}}
    for k in COMPARE_KINDS:
        sa, sb = set(fa[k]), set(fb[k])
        only_a, only_b, both = sorted(sa - sb), sorted(sb - sa), sorted(sa & sb)
        res["kinds"][k] = {"a": len(sa), "b": len(sb), "only_a": only_a[:COMPARE_MAX], "only_b": only_b[:COMPARE_MAX],
                           "both": both[:COMPARE_MAX], "n_only_a": len(only_a), "n_only_b": len(only_b), "n_both": len(both),
                           "msg_b": {p: fb[k][p] for p in (only_b + both)[:COMPARE_MAX] if fb[k].get(p)} if k == "errors" else {}}
    diff = {}
    for key in ("duration", "bytes", "copied", "deleted", "errors"):
        va, vb = hist[a].get(key), hist[b].get(key)
        diff[key] = (vb - va) if isinstance(va, (int, float)) and isinstance(vb, (int, float)) else None
    res["diff"] = diff
    # Dateien, die in beiden Laeufen kopiert wurden: aendern sich oft (z. B. Datenbanken, Logs)
    res["repeat_copied"] = res["kinds"]["copied"]["both"][:50]
    return res


@app.get("/job/<job_id>/compare")
def job_compare(job_id):
    job = load_jobs().get(job_id) or abort(404)
    a, b = request.args.get("a", ""), request.args.get("b", "")
    runs = [h for h in job.get("history", []) if h.get("run") and os.path.exists(run_log_path(job_id, h["run"])) and h.get("mode") != "verify"]
    if (not a or not b) and len(runs) >= 2:
        a, b = runs[1]["run"], runs[0]["run"]   # Standard: die beiden letzten Laeufe
    try:
        res = compare_runs(job_id, job, a, b)
        err = None
    except ValueError as e:
        res, err = None, str(e)
    if request.headers.get("Accept", "").startswith("application/json"):
        return ({"ok": True, **res} if res else {"ok": False, "error": err}), (200 if res else 404)
    return render_template("compare.html", job=dict(job, dest=effective_dest(job)), job_id=job_id, r=res, err=err, runs=runs,
                           a=(res or {}).get("a", {}).get("run", a), b=(res or {}).get("b", {}).get("run", b))


# ---------------------------------------------------------------- Laufbericht als PDF (seit 1.58.0)
REPORT_MAX = 2000


def run_report_pdf(job_id, job, run_id):
    """PDF mit Kennzahlen, Fehlern, Warnungen und den Listen kopierter, geloeschter und umbenannter Dateien."""
    t = i18n.t
    entry = next((h for h in job.get("history", []) if h.get("run") == run_id), {}) or {}
    files = run_files(job_id, run_id)
    warns = []
    try:
        with open(run_log_path(job_id, run_id), encoding="utf-8", errors="replace") as f:
            for line in f:
                if notify.classify(line) == "warn" and len(warns) < 300:
                    warns.append(line.rstrip("\n"))
    except OSError:
        pass
    d = pdfreport.Doc(footer=t("MirrorSync {0} · erstellt am {1}", VERSION, datefmt.full(datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))))
    d.title(t("Laufbericht"))
    d.text(job.get("name", job_id), "B", 13, gap=0.6)
    st = entry.get("status") or ("laeuft" if _current_run.get(job_id) == run_id else "")
    stxt = {"ok": "OK", "fehler": "Fehler", "laeuft": "läuft", "gestoppt": "gestoppt", "freigabe": "Freigabe nötig"}.get(st, st or "–")
    rows = [(t("Quelle"), job.get("source", "")),
            (t("Ziel"), effective_dest(job) + "".join("\n" + x for x in extra_dests(job))),
            (t("Lauf"), entry.get("start") or run_id), (t("Status"), t(stxt) + (" · " + t("Testlauf") if entry.get("dry_run") else ""),
                                                        "ok" if st == "ok" else ("err" if st == "fehler" else "")),
            (t("Dauer"), f"{entry.get('duration', '–')} s"), (t("Gestartet von"), entry.get("by") or "–"),
            (t("Kopiert"), entry.get("copied", len(files["copied"]))), (t("Gelöscht"), entry.get("deleted", len(files["deleted"]))),
            (t("Fehler"), entry.get("errors", len(files["errors"])), "err" if entry.get("errors") else ""),
            (t("Datenmenge"), human_bytes(entry.get("bytes") or 0))]
    if files["renamed"]:
        rows.append((t("Umbenannt/verschoben"), len(files["renamed"])))
    if entry.get("verify"):
        rows.append((t("Prüflauf"), verify_text(entry["verify"]) or "–"))
    if entry.get("restore"):
        rows.append((t("Wiederherstellungs-Test"), restore_text(entry["restore"]) or "–"))
    for x in entry.get("dests") or []:
        rows.append((t("Ziel"), f"{x['dest']}: " + (t("OK") if not x["code"] else t("Fehler (Code {0})", x["code"])),
                     "err" if x["code"] else "ok"))
    if job.get("note"):
        rows.append((t("Notiz"), job["note"]))
    d.rows(rows)
    sections = [("errors", t("Fehler"), "err"), ("copied", t("Kopiert"), ""), ("deleted", t("Gelöscht"), "warn"),
                ("renamed", t("Umbenannt/verschoben"), "")]
    if files["errors"]:
        d.heading(t("Fehler"), len(files["errors"]))
        for p, msg in list(files["errors"].items())[:500]:
            d.lines([p + (": " + msg if msg else "")], "err")
    if warns:
        d.heading(t("Warnungen"), len(warns))
        d.lines(warns, "warn")
    for key, label, color in sections[1:]:
        items = list(files[key])
        if not items:
            continue
        d.heading(label, len(items))
        d.lines(items[:REPORT_MAX], color)
        if len(items) > REPORT_MAX:
            d.text(t("… und {0} weitere (vollständige Liste im Log)", len(items) - REPORT_MAX), color="mut", size=9)
    if not any(files.values()) and not warns:
        d.heading(t("Dateien"))
        d.text(t("In diesem Lauf wurde nichts kopiert, gelöscht oder gemeldet."), color="mut")
    return d.build()


@app.get("/job/<job_id>/run/<run_id>/pdf")
def run_pdf(job_id, run_id):
    job = load_jobs().get(job_id) or abort(404)
    if not RUN_ID_RE.match(run_id) or not os.path.exists(run_log_path(job_id, run_id)):
        abort(404)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", job["name"]) or job_id
    return send_file(io.BytesIO(run_report_pdf(job_id, job, run_id)), mimetype="application/pdf",
                     as_attachment=request.args.get("inline") != "1", download_name=f"mirrorsync_{safe}_{run_id}.pdf")


@app.get("/job/<job_id>/run/<run_id>/download")
def download_run(job_id, run_id):
    job = load_jobs().get(job_id) or abort(404)
    if not RUN_ID_RE.match(run_id) or not os.path.exists(run_log_path(job_id, run_id)):
        abort(404)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", job["name"]) or job_id
    src = run_log_path(job_id, run_id)
    if _current_run.get(job_id) == run_id:
        # Lauf schreibt noch: Stand von jetzt als Ganzes senden (die Datei waechst sonst waehrend der Uebertragung)
        with open(src, "rb") as f:
            src = io.BytesIO(f.read())
    return send_file(src, mimetype="text/plain; charset=utf-8", as_attachment=True,
                     download_name=f"mirrorsync_{safe}_{run_id}.txt")


# ---------------------------------------------------------------- Remotes
# Haeufige Speicherarten zuerst, mit deutschem Namen. Alle anderen rclone-Typen folgen danach.
COMMON_TYPES = [
    ("smb", "SMB / Windows-Freigabe / NAS"), ("webdav", "WebDAV (Nextcloud, ownCloud, …)"),
    ("sftp", "SFTP / SSH"), ("ftp", "FTP / FTPS"), ("s3", "S3 und S3-kompatibel (AWS, MinIO, Wasabi, …)"),
    ("b2", "Backblaze B2"), ("azureblob", "Azure Blob Storage"), ("drive", "Google Drive"),
    ("onedrive", "Microsoft OneDrive / SharePoint"), ("dropbox", "Dropbox"), ("pcloud", "pCloud"),
    ("mega", "MEGA"), ("crypt", "Verschlüsselung (crypt, legt sich über einen anderen Speicherort)"),
]
SKIP_TYPES = {"memory", "local", "cache", "tardigrade", "uptobox"}
_providers = None


def providers():
    """Alle rclone-Speicherarten mit ihren Optionen (aus 'rclone config providers')."""
    global _providers
    if _providers is None:
        rc, out = rclone("config", "providers", timeout=30)
        data = json.loads(out) if rc == 0 else []
        labels = dict(COMMON_TYPES)
        order = {t: i for i, (t, _) in enumerate(COMMON_TYPES)}
        res = []
        for p in data:
            if p.get("Hide") or p["Name"] in SKIP_TYPES:
                continue
            opts = [{k: o.get(k) for k in ("Name", "Help", "Provider", "DefaultStr", "Examples", "Required",
                                           "IsPassword", "Sensitive", "Advanced", "Exclusive", "Type")}
                    for o in p.get("Options", []) if not o.get("Hide") and o["Name"] != "token"]
            res.append({"name": p["Name"], "label": labels.get(p["Name"], p["Description"]),
                        "common": p["Name"] in order, "oauth": any(o["Name"] == "token" for o in p.get("Options", [])),
                        "options": opts})
        res.sort(key=lambda p: (order.get(p["name"], 999), p["name"]))
        if rc != 0:
            return res   # nicht merken: ohne diese Liste waeren Passwoerter nicht als solche erkennbar
        _providers = res
    return _providers


def providers_tr():
    """providers() mit Bezeichnungen in der Sprache der Anfrage (fuer die GUI)."""
    return [dict(p, label=i18n.t(p["label"])) for p in providers()]


def list_remotes():
    rc, out = rclone("listremotes", "--long", timeout=15)
    if rc != 0:
        return []
    res = []
    hidden = crypt_hidden()   # Verschluesselung einer Aufgabe: wird ueber die Aufgabe verwaltet
    for line in out.splitlines():
        if ":" in line:
            name, typ = line.split(":", 1)
            if name.strip() in hidden:
                continue
            res.append({"name": name.strip(), "type": typ.strip()})
    return res


def remote_config(name):
    rc, out = rclone("config", "dump", timeout=15)
    try:
        return json.loads(out).get(name) if rc == 0 else None
    except ValueError:
        return None


def _config_step(args):
    """Ein Schritt im Einrichtungs-Dialog von rclone. Liefert (frage|None, fehler|None)."""
    rc, out = rclone(*args, "--non-interactive", timeout=60)
    if rc != 0:
        return None, out
    try:
        res = json.loads(out[out.index("{"):]) if "{" in out else {}
    except ValueError:
        return None, None
    if res.get("Error"):
        # rclone stellt die Frage nach einem Fehler erneut, Fehler mit anzeigen
        return (res if res.get("State") else None), res["Error"]
    return (res if res.get("State") else None), None


_pending = {}  # remote-name -> offene Frage aus dem Einrichtungs-Dialog


def _after_step(name, question, err, done_msg):
    if question:
        # Browser-Anmeldung im Container ist nicht moeglich -> automatisch "nein" (Token einfuegen)
        if question["Option"]["Name"] == "config_is_local":
            q2, err2 = _config_step(["config", "update", name, "--continue",
                                     "--state", question["State"], "--result", "false"])
            return _after_step(name, q2, err2, done_msg)
        _pending[name] = question
        return redirect(url_for("remote_wizard", name=name, err=err or ""))
    _pending.pop(name, None)
    if err:
        return render_remotes(err=err)
    return render_remotes(msg=done_msg)


def _safe(conf):
    """Gespeicherte Werte fuers Formular, ohne Passwoerter und Tokens."""
    if not conf:
        return None
    prov = next((p for p in providers() if p["name"] == conf.get("type")), {"options": []})
    secret = {o["Name"] for o in prov["options"] if o["IsPassword"]} | {"token"}
    return {k: v for k, v in conf.items() if k not in secret}


def render_remotes(msg=None, err=None):
    oauth = {p["name"] for p in providers() if p["oauth"]}
    rc, out = rclone("config", "dump", timeout=15)
    try:
        dump = json.loads(out) if rc == 0 else {}
    except ValueError:
        dump = {}
    starts = remote_start_map()
    meta = DB.get_map("remote_meta")
    rows = [dict(r, oauth=r["type"] in oauth, no_token=r["type"] in oauth and not dump.get(r["name"], {}).get("token"),
                 start_dir=starts.get(r["name"], ""), tags=remote_tags(r["name"]),
                 note=str((meta.get(r["name"]) or {}).get("note") or "") if isinstance(meta.get(r["name"]), dict) else "")
            for r in list_remotes() if g.access.remote_ok(r["name"])]
    seen = {}
    for r in rows:
        for t_ in r["tags"]:
            seen.setdefault(t_.lower(), t_)
    rtag = (request.args.get("tag") or "").strip()
    if rtag:
        rows = [r for r in rows if rtag.lower() in [x.lower() for x in r["tags"]]]
    return render_template("remotes.html", remotes=rows, msg=msg, err=err, rtags=sorted(seen.values(), key=str.lower), rtag=rtag)


@app.post("/remotes/<name>/auth")
def auth_remote(name):
    """Browser-Anmeldung (OAuth) neu starten, z. B. wenn abgebrochen oder abgelaufen."""
    q, err = _config_step(["config", "update", name])
    return _after_step(name, q, err, f"Anmeldung für '{name}' abgeschlossen.")


@app.get("/remotes")
def remotes():
    return render_remotes()


def _remote_saved(name, msg):
    """Nach dem Speichern: Meldung zeigen oder bei „Speichern und Verbindung testen“ gleich testen."""
    remote_exec.accept_new_key(name)   # hatte sich der SSH-Schluessel geaendert, gilt er mit dem Speichern als bestaetigt
    if request.form.get("after") == "test" and can("remotes.test"):
        return test_remote(name)
    return render_remotes(msg=msg)


PROBE_NAME = "msprobe"


def probe_remote(name, typ, params, existing=None, sub=None):
    """Verbindung testen, ohne zu speichern: Eintraege in eine Kopie der rclone.conf schreiben, dort auflisten, Kopie loeschen.
    Liefert (ok, text)."""
    fd, tmp = tempfile.mkstemp(prefix=".probe-", suffix=".conf", dir=CONFIG_DIR)
    try:
        os.chmod(tmp, 0o600)
        try:
            with open(RCLONE_CONF, "rb") as src:
                os.write(fd, src.read())
        except OSError:
            pass
        os.close(fd)
        fd = None
        run = lambda *a, timeout=60: subprocess.run(["rclone", "--config", tmp, *a], capture_output=True, text=True, timeout=timeout)
        sec = name if existing and existing.get("type") == typ else (name or PROBE_NAME)
        if not (existing and existing.get("type") == typ):
            run("config", "delete", sec, timeout=15)
            p = run("config", "create", sec, typ, *params, "--obscure", "--non-interactive")
        else:
            p = run("config", "update", sec, *params, "--obscure", "--non-interactive") if params else None
        if p is not None and p.returncode != 0:
            return False, (p.stdout + p.stderr).strip()[-1500:]
        if p is not None and '"Error"' in p.stdout:
            try:
                e = json.loads(p.stdout[p.stdout.index("{"):]).get("Error")
            except ValueError:
                e = None
            if e:
                return False, e
        path = (f"{sec}:/" if typ in ABS_ROOT_TYPES else f"{sec}:") + (sub or "")
        q = run("lsf", path, "--max-depth", "1", "--dirs-only", timeout=30)
        out = (q.stdout if q.returncode == 0 else q.stdout + q.stderr).strip()
        if q.returncode == 0 and sub is not None:   # Ordnerliste fuer die Auswahl des Startverzeichnisses
            return True, sorted((d.rstrip("/") for d in out.splitlines() if d.strip()), key=str.lower)
        if q.returncode == 0:
            lines = out.splitlines()
            return True, "\n".join(lines[:30]) + ("\n…" if len(lines) > 30 else "")
        lines = [re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (ERROR|CRITICAL|Failed to \w+)? ?:? ?", "", x).strip()
                 for x in out.replace(f"{PROBE_NAME}:", "").splitlines() if " NOTICE:" not in x and x.strip()]
        return False, "\n".join(lines)[-1500:] or out[-1500:]
    except subprocess.TimeoutExpired:
        return False, i18n.t("Zeitüberschreitung nach {0}s", 30)
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.remove(tmp)
        except OSError:
            pass


def _form_params(f, existing=None, name=None, type_changed=False):
    return [f"{k[4:]}={v.strip()}" for k, v in f.items() if k.startswith("opt_") and v.strip() != ""]


@app.route("/remotes/new", methods=["GET", "POST"])
@app.route("/remotes/<name>/edit", methods=["GET", "POST"])
def edit_remote(name=None):
    existing = remote_config(name) if name else None
    if name and existing is None:
        abort(404)
    if request.method == "POST" and request.form.get("after") == "browse":
        # Startverzeichnis waehlen: Ordner mit den eingegebenen (noch nicht gespeicherten) Zugangsdaten auflisten
        f = request.form
        if not can("remotes.browse"):
            return {"ok": False, "error": i18n.t("Zum Durchsuchen fehlt dir das Recht „Ordner durchsuchen“.")}, 403
        typ = f.get("type", "") if (not existing or f.get("type")) else existing["type"]
        if typ not in {p["name"] for p in providers()}:
            return {"ok": False, "error": i18n.t("Unbekannter Typ.")}, 400
        sub, sd_err = norm_start_dir(f.get("sub"))
        if sd_err:
            return {"ok": False, "error": i18n.t(sd_err)}, 400
        ok_, out = probe_remote(name, typ, _form_params(f), existing, sub=sub)
        if not ok_:
            return {"ok": False, "path": sub, "error": i18n.t("Ordner konnte nicht gelesen werden."), "detail": out}
        return {"ok": True, "path": sub, "dirs": out, "abs": typ in ABS_ROOT_TYPES}
    if request.method == "POST" and request.form.get("after") == "probe":
        f = request.form
        typ = f.get("type", "") if (not existing or f.get("type")) else existing["type"]
        vis = remote_vis_map().get(name, "all") if name else "all"
        kw = dict(name=name, existing=_safe(existing), providers=providers_tr(), form=f, vis=vis, vis_opts=vis_options(),
                  raw=remote_raw_view(name) if name else "",
                  secrets_set=sorted(k for k, v in (existing or {}).items() if v and k in remote_secret_keys(existing.get("type"))) if name else [])
        if not can("remotes.test"):
            abort(403)
        if typ not in {p["name"] for p in providers()}:
            return render_template("remote_edit.html", err=i18n.t("Unbekannter Typ."), **kw)
        ok_, out = probe_remote(name, typ, _form_params(f), existing)
        audit_add("remote", "Verbindung getestet (ungespeichert)", (f.get("name") or name or typ)[:80], detail="OK" if ok_ else "fehlgeschlagen")
        if ok_:
            return render_template("remote_edit.html", err=None, probe_ok=i18n.t("Verbindung OK (noch nicht gespeichert). Ordner:") + "\n" + (out or i18n.t("(leer)")), **kw)
        return render_template("remote_edit.html", err=i18n.t("Verbindung fehlgeschlagen (nichts gespeichert):") + "\n" + out, **kw)
    if request.method == "POST":
        f = request.form
        new_name = (f.get("name") or name or "").strip() if name else f.get("name", "").strip()
        typ = f.get("type", "") if (not existing or f.get("type")) else existing["type"]
        rename_to = new_name if name and new_name and new_name != name else None
        type_changed = bool(existing) and typ != existing["type"]
        err = None
        if not new_name or not new_name.replace("-", "").replace("_", "").isalnum():
            err = "Name nur aus Buchstaben, Ziffern, - und _."
        elif (not name or rename_to) and (any(r["name"] == new_name for r in list_remotes()) or new_name in crypt_hidden()):
            err = f"Ein Speicherort '{new_name}' existiert schon."
        elif (not name or type_changed) and typ not in {p["name"] for p in providers()}:
            err = "Unbekannter Typ."
        vis, vis_err = vis_from_form(f) if (g.access.has("remotes.edit") or not name) else (remote_vis_map().get(name, "all"), None)
        if not err and vis_err:
            err = vis_err
        # Startverzeichnis (seit 1.61.1): fehlt das Feld (z. B. API ohne start_dir), bleibt der bisherige Wert
        start_dir, sd_err = norm_start_dir(f.get("start_dir")) if "start_dir" in f else (remote_start(name) if name else "", None)
        if not err and sd_err:
            err = sd_err
        # Tags und Notiz (seit 1.62.0): fehlt das Feld (z. B. API ohne tags/note), bleibt der bisherige Wert
        r_tags = job_tags({"tags": f.get("rtags", "")}) if "rtags" in f else (remote_tags(name) if name else [])
        r_note = str(f.get("rnote") or "").replace("\r\n", "\n").strip()[:2000] if "rnote" in f else (remote_note(name) if name else "")
        if not err and not g.access.admin and not roles.visible(None if vis == "all" else vis, g.access.principals):
            err = "Mit dieser Auswahl unter „Sichtbar für“ würdest du den Speicherort selbst nicht mehr sehen."
        if err:
            return render_template("remote_edit.html", name=name, existing=_safe(existing), err=err,
                                   providers=providers_tr(), form=f, vis=vis, vis_opts=vis_options(),
                                   raw=remote_raw_view(name) if name else "")
        if rename_to:
            # Umbenennen: Aufgaben und Verweise ziehen mit, danach wie gewohnt unter dem neuen Namen speichern
            err = rename_remote_data(name, rename_to)
            if err:
                return render_template("remote_edit.html", name=name, existing=_safe(existing), err=i18n.t(err),
                                       providers=providers_tr(), form=f, vis=vis, vis_opts=vis_options(),
                                       raw=remote_raw_view(name))
            name = rename_to
        renamed = i18n.t("Umbenannt in „{0}“, Aufgaben mit diesem Speicherort wurden umgestellt.", name) + " " if rename_to else ""
        meta = DB.get_map("remote_meta")
        m = dict(meta.get(new_name) or {})
        old_start = m.get("start_dir", "")
        if vis == "all":
            m.pop("visible_to", None)
        else:
            m["visible_to"] = vis
        if start_dir:
            m["start_dir"] = start_dir
        else:
            m.pop("start_dir", None)
        old_tags, old_note = m.get("tags") or [], m.get("note") or ""
        for key, val in (("tags", r_tags), ("note", r_note)):
            if val:
                m[key] = val
            else:
                m.pop(key, None)
        if m:
            meta[new_name] = m
        else:
            meta.pop(new_name, None)
        DB.put_map("remote_meta", meta)
        if start_dir != old_start:
            audit_add("remote", "Startverzeichnis geändert", new_name, detail="/" + start_dir)
        if r_tags != old_tags:
            audit_add("remote", "Tags geändert", new_name, detail=", ".join(r_tags) or "–")
        if r_note != old_note:
            audit_add("remote", "Notiz geändert", new_name)
        raw = f.get("raw_conf")
        if name and raw is not None and raw.replace("\r", "").strip() != (f.get("raw_orig") or "").replace("\r", "").strip():
            # Rohansicht geaendert: dieser Text gilt, die Felder oben werden nicht verwendet
            err = remote_apply_raw(name, raw)
            if err:
                return render_template("remote_edit.html", name=name, existing=_safe(remote_config(name)), err=i18n.t(err),
                                       providers=providers_tr(), form=f, vis=vis, vis_opts=vis_options(), raw=raw)
            return _remote_saved(name, renamed + i18n.t("Speicherort '{0}' gespeichert. Jetzt mit „Testen“ prüfen.", name))
        params, cleared = [], []
        for key, val in f.items():
            if key.startswith("opt_") and val.strip() != "":
                params.append(f"{key[4:]}={val.strip()}")
            elif key.startswith("opt_") and name and not type_changed and existing and key[4:] in existing \
                    and key[4:] not in remote_secret_keys(existing.get("type")):
                cleared.append(key[4:])   # Feld geleert: Option entfernen (rclone nimmt dann den Standard)
        if name and not type_changed:
            cleared += [k for k in f.getlist("clear_opt") if existing and k in existing]
        if name and type_changed:
            # Protokoll gewechselt: Speicherort mit dem neuen Typ neu anlegen, alter Abschnitt als Sicherung
            with _conf_lock:
                backup_body = _conf_section(name)
                rclone("config", "delete", name)
            q, err = _config_step(["config", "create", name, typ, *params, "--obscure"])
            if err and not q and backup_body is not None:
                with _conf_lock:
                    rclone("config", "delete", name)
                    with open(RCLONE_CONF, "a", encoding="utf-8") as fh:
                        fh.write(f"\n[{name}]\n{backup_body.rstrip()}\n")
                return render_template("remote_edit.html", name=name, existing=_safe(existing), providers=providers_tr(),
                                       form=f, vis=vis, vis_opts=vis_options(),
                                       err=i18n.t("Wechsel auf {0} fehlgeschlagen, der Speicherort bleibt wie er war: {1}", typ, err))
            return _after_step(name, q, err, i18n.t("Speicherort '{0}' auf {1} umgestellt. Jetzt mit „Testen“ prüfen.", name, typ))
        if name:
            q, err = _config_step(["config", "update", name, *params, "--obscure"]) if params else (None, None)
            if not err and cleared:
                remote_remove_keys(name, cleared)
            if not q and not err:
                return _remote_saved(name, renamed + i18n.t("Speicherort '{0}' gespeichert. Jetzt mit „Testen“ prüfen.", name))
        else:
            q, err = _config_step(["config", "create", new_name, typ, *params, "--obscure"])
        return _after_step(new_name, q, err, f"Speicherort '{new_name}' gespeichert. Jetzt mit „Testen“ prüfen.")
    return render_template("remote_edit.html", name=name, existing=_safe(existing), err=None,
                           providers=providers_tr(), form={}, vis=remote_vis_map().get(name, "all") if name else "all",
                           vis_opts=vis_options(), raw=remote_raw_view(name) if name else "",
                           secrets_set=sorted(k for k, v in (existing or {}).items() if v and k in remote_secret_keys(existing.get("type"))) if name else [],
                           used_by=[j["name"] for j in load_jobs().values()
                                    if name and any(str(j.get(k) or "").startswith(name + ":") for k in ("source", "dest"))])


_conf_lock = threading.Lock()


def _conf_section(name):
    """Abschnitt [name] aus rclone.conf als Text (mit bereits verschleierten Passwoertern und Tokens) oder None."""
    try:
        text = open(RCLONE_CONF, encoding="utf-8").read()
    except OSError:
        return None
    m = re.search(r"(?ms)^\[" + re.escape(name) + r"\][ \t]*\n(.*?)(?=^\[|\Z)", text)
    return m.group(1) if m else None


SECRET_MASK = "••••••"   # steht in der Rohansicht statt gespeicherter Passwoerter und Tokens


def _conf_pairs(body):
    """Zeilen 'schluessel = wert' eines Abschnitts als Liste [(k, v)], Reihenfolge bleibt."""
    out = []
    for line in (body or "").splitlines():
        if "=" in line and not line.lstrip().startswith(("#", ";")):
            k, v = line.split("=", 1)
            out.append((k.strip(), v.strip()))
    return out


def _conf_replace_section(name, body, new_name=None):
    """Abschnitt [name] in rclone.conf durch body ersetzen (optional mit neuem Namen). Aufrufer haelt _conf_lock."""
    text = open(RCLONE_CONF, encoding="utf-8").read()
    rx = re.compile(r"(?ms)^\[" + re.escape(name) + r"\][ \t]*\n(.*?)(?=^\[|\Z)")
    m = rx.search(text)
    if not m:
        return False
    block = f"[{new_name or name}]\n{body.rstrip()}\n\n"
    text = text[:m.start()] + block + text[m.end():]
    tmp = RCLONE_CONF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text.rstrip() + "\n")
    os.replace(tmp, RCLONE_CONF)
    return True


def remote_secret_keys(typ):
    prov = next((p for p in providers() if p["name"] == typ), {"options": []})
    return {o["Name"] for o in prov["options"] if o["IsPassword"]} | {"token"}


# Geheimnisse, die rclone nicht als Passwort kennzeichnet (z. B. secret_access_key bei S3): nur nach Namen erkennbar
SECRET_OPT = re.compile(r"(pass(word|wd|phrase|2)?$|secret|token$|credentials|sas_url|private|^key$|_key$|_pem$|api_key|access_key|^headers$)", re.I)


def remote_raw_view(name):
    """Alle gespeicherten Eintraege eines Speicherorts als Text, Passwoerter und Tokens durch SECRET_MASK ersetzt."""
    pairs = _conf_pairs(_conf_section(name))
    typ = dict(pairs).get("type", "")
    sec = remote_secret_keys(typ)
    return "\n".join(f"{k} = {SECRET_MASK if v and (k in sec or SECRET_OPT.search(k)) else v}" for k, v in pairs)


def remote_remove_keys(name, keys):
    """Optionen ganz entfernen (z. B. geleerte Felder, Passwort entfernen). Liefert die entfernten Schluessel."""
    keys = {k for k in keys if k and k != "type"}
    if not keys:
        return []
    with _conf_lock:
        pairs = _conf_pairs(_conf_section(name))
        gone = [k for k, _ in pairs if k in keys]
        if gone:
            _conf_replace_section(name, "\n".join(f"{k} = {v}" for k, v in pairs if k not in keys))
    return gone


def remote_apply_raw(name, raw):
    """Rohansicht uebernehmen. Passwoerter mit SECRET_MASK bleiben, neue werden verschleiert. Fehlertext oder None."""
    pairs, seen = [], set()
    for n, line in enumerate((raw or "").replace("\r", "").split("\n"), 1):
        if not line.strip() or line.lstrip().startswith(("#", ";")):
            continue
        if "=" not in line:
            return i18n.t("Zeile {0}: erwartet wird schluessel = wert.", n)
        k, v = (x.strip() for x in line.split("=", 1))
        if not re.fullmatch(r"[a-z0-9_]+", k):
            return i18n.t("Zeile {0}: ungültiger Schlüssel „{1}“.", n, k)
        if k in seen:
            return i18n.t("Zeile {0}: „{1}“ steht doppelt.", n, k)
        seen.add(k)
        pairs.append((k, v))
    d = dict(pairs)
    if d.get("type") not in {p["name"] for p in providers()}:
        return "Unbekannter Typ."
    with _conf_lock:
        old = dict(_conf_pairs(_conf_section(name)))
        sec = remote_secret_keys(d["type"])
        out = []
        for k, v in pairs:
            if v == SECRET_MASK:
                if k not in old:
                    continue
                v = old[k]
            elif k in sec and v and k != "token":
                rc, ob = rclone("obscure", v, timeout=15)
                if rc != 0:
                    return i18n.t("Passwort für {0} ließ sich nicht verschleiern.", k)
                v = ob.strip()
            out.append((k, v))
        if not _conf_replace_section(name, "\n".join(f"{k} = {v}" for k, v in out)):
            return i18n.t("Speicherort '{0}' nicht gefunden.", name)
    return None


_REMOTE_HOST_KEYS = ("script_host", "snapshot_host", "wol_sleep_host")


def rename_remote_data(old, new):
    """Speicherort umbenennen: Abschnitt in rclone.conf, Verweise anderer Speicherorte (crypt, alias, union),
    Quelle/Ziel und SSH-Hosts aller Aufgaben sowie „Sichtbar für“. Fehlertext oder None."""
    new = (new or "").strip()
    if not valid_remote_name(new):
        return "Name nur aus Buchstaben, Ziffern, - und _."
    if any(r["name"] == new for r in list_remotes()) or new in crypt_hidden():
        return i18n.t("Ein Speicherort '{0}' existiert schon.", new)
    ref = re.compile(r"(?<![\w-])" + re.escape(old) + ":")
    with _conf_lock:
        body = _conf_section(old)
        if body is None:
            return i18n.t("Speicherort '{0}' nicht gefunden.", old)
        _conf_replace_section(old, body, new_name=new)
        # Verweise in anderen Abschnitten (remote = NAS:pfad, upstreams = NAS:a NAS:b)
        text = open(RCLONE_CONF, encoding="utf-8").read()
        lines = []
        for line in text.split("\n"):
            m = re.match(r"^(\s*(?:remote|upstreams)\s*=\s*)(.*)$", line)
            lines.append(m.group(1) + ref.sub(new + ":", m.group(2)) if m else line)
        with open(RCLONE_CONF + ".tmp", "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        os.replace(RCLONE_CONF + ".tmp", RCLONE_CONF)
    with _lock:
        jobs = load_jobs()
        changed = False
        for j in jobs.values():
            for k in ("source", "dest"):
                v = j.get(k)
                if isinstance(v, str) and v.startswith(old + ":"):
                    j[k] = new + v[len(old):]
                    changed = True
            for k in _REMOTE_HOST_KEYS:
                if j.get(k) == old:
                    j[k] = new
                    changed = True
        if changed:
            save_jobs(jobs)
    meta = DB.get_map("remote_meta")
    if old in meta:
        meta[new] = meta.pop(old)
        DB.put_map("remote_meta", meta)
    if old in _pending:
        _pending[new] = _pending.pop(old)
    return None


def valid_remote_name(n):
    return bool(n) and n.replace("-", "").replace("_", "").isalnum()


def duplicate_remote_data(name, new_name):
    """Speicherort samt Zugangsdaten unter neuem Namen kopieren. Liefert Fehlertext oder None."""
    new_name = (new_name or "").strip()
    if not valid_remote_name(new_name):
        return "Name nur aus Buchstaben, Ziffern, - und _."
    if any(r["name"] == new_name for r in list_remotes()):
        return i18n.t("Ein Speicherort '{0}' existiert schon.", new_name)
    with _conf_lock:
        body = _conf_section(name)
        if body is None:
            return i18n.t("Speicherort '{0}' nicht gefunden.", name)
        with open(RCLONE_CONF, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{new_name}]\n{body.rstrip()}\n")
    meta = DB.get_map("remote_meta")
    if name in meta:
        meta[new_name] = copy.deepcopy(meta[name])
        DB.put_map("remote_meta", meta)
    return None


@app.post("/remotes/<name>/duplicate")
def duplicate_remote(name):
    if remote_config(name) is None:
        abort(404)
    err = duplicate_remote_data(name, request.form.get("new_name"))
    if err:
        return render_remotes(err=i18n.t(err))
    return render_remotes(msg=i18n.t("Speicherort '{0}' als '{1}' kopiert, mit denselben Zugangsdaten.", name, request.form.get("new_name", "").strip()))


@app.route("/remotes/<name>/wizard", methods=["GET", "POST"])
def remote_wizard(name):
    q = _pending.get(name)
    if not q:
        return redirect(url_for("remotes"))
    if request.method == "POST":
        q2, err = _config_step(["config", "update", name, "--continue", "--state", q["State"],
                                "--result", request.form.get("result", "").strip()])
        return _after_step(name, q2, err, f"Speicherort '{name}' fertig eingerichtet. Jetzt mit „Testen“ prüfen.")
    typ = (remote_config(name) or {}).get("type", "")
    return render_template("remote_wizard.html", name=name, q=q["Option"], typ=typ, err=request.args.get("err"))


@app.post("/remotes/<name>/test")
def test_remote(name):
    # SFTP/FTP: das Stammverzeichnis / zeigen statt des Home-Ordners (Pfade in Aufgaben bleiben unveraendert)
    typ = next((r["type"] for r in list_remotes() if r["name"] == name), "")
    path = f"{name}:/" if typ in ABS_ROOT_TYPES else f"{name}:"
    rc, out = rclone("lsf", path, "--max-depth", "1", "--dirs-only", timeout=30)
    if rc == 0:
        return render_remotes(msg=f"Verbindung zu '{name}' OK. Ordner in „{path}“:\n{out or '(leer)'}")
    return render_remotes(err=f"Verbindung zu '{name}' fehlgeschlagen:\n{out}")


@app.post("/remotes/<name>/delete")
def delete_remote(name):
    rclone("config", "delete", name)
    _pending.pop(name, None)
    meta = DB.get_map("remote_meta")
    if meta.pop(name, None) is not None:
        DB.put_map("remote_meta", meta)
    return redirect(url_for("remotes"))


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    s = load_settings()
    msg = err = None
    if request.method == "POST":
        f = request.form
        for key, default in notify.DEFAULTS.items():
            if isinstance(default, bool):
                s[key] = key in f
            elif key in notify.SECRET_FIELDS:
                if f.get(key, "").strip():   # leer = unveraendert
                    s[key] = f[key].strip()
                if f.get(key + "_clear"):
                    s[key] = ""
            elif key in f:
                s[key] = f.get(key, "").strip()
        if s["when"] not in ("always", "fail", "never", "rules"):
            s["when"] = "fail"
        hm = lambda v, d: v if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v or "") else d
        s["quiet_start"], s["quiet_end"] = hm(s.get("quiet_start"), "22:00"), hm(s.get("quiet_end"), "07:00")
        s["quiet_mode"] = "none" if s.get("quiet_mode") == "none" else "errors"
        s["report_time"] = hm(s.get("report_time"), "08:00")
        s["report_period"] = str(_int(s.get("report_period"), 7, 1, 31))
        if "ext_present" in f:
            s["quiet_days"] = [d for d in range(7) if f"quiet_day_{d}" in f]
            s["report_days"] = [d for d in range(7) if f"report_day_{d}" in f] or [0]
            s["report_channels"] = [c for c in REPORT_CHANNELS if f"report_ch_{c}" in f]
            s["report_mode"] = "since" if f.get("report_mode") == "since" else "period"
            s["report_parts"] = [x for x in REPORT_PARTS if f"report_part_{x}" in f]
            s["notify_dry"] = "notify_dry" in f   # Testlaeufe melden (seit 1.61.0)
            s["notify_rules"] = _rules_from_form(f, s.get("notify_rules") or [])
            s["summary_enabled"] = "summary_enabled" in f
            s["summary_from"], s["summary_to"] = hm(f.get("summary_from"), "22:00"), hm(f.get("summary_to"), "07:00")
            s["summary_errors_now"] = "summary_errors_now" in f
            s["summary_skip_empty"] = "summary_skip_empty" in f
        if s.get("apprise_mode") not in ("lib", "api"):
            s["apprise_mode"] = "lib"
        if "tpl_present" in f:
            s["msg_templates"] = msgtpl.form_templates(f, "tpl_", list(msgtpl.EVENTS))
            s["webhook_body"] = f.get("webhook_body", "").replace("\r\n", "\n").strip()[:8000]
        err = msgtpl.check_webhook_body(s.get("webhook_body"))
        if err:
            old_s = load_settings()
            s["webhook_body"] = old_s.get("webhook_body", "")   # Rest speichern, ungueltige Vorlage nicht
        save_settings(s)
        test = f.get("test")
        if err:
            pass
        elif test in notify.CHANNELS:
            ev = notify.event(s, "test", {"job": "Test"}, status="test", ok=True, job="Test", source="-", dest="-")
            res = notify.send(s, ev, only=test, force=True)[test]
            msg, err = (f"Testnachricht über {test} gesendet.", None) if res is None else (None, f"{test}: {res}")
        else:
            msg = "Einstellungen gespeichert."
        schedule_all()   # Wochenbericht
    view = {k: ("" if k in notify.SECRET_FIELDS else v) for k, v in s.items()}
    for k, d in notify.LIST_DEFAULTS.items():
        view.setdefault(k, list(d))
    has_secret = {k: bool(s.get(k)) for k in notify.SECRET_FIELDS}
    ap_saved = [notify.mask_url(u) for u in notify.apprise_list(s.get("apprise_urls"))]
    try:
        import apprise as _ap   # noqa: F401
        ap_lib = True
    except ImportError:
        ap_lib = False
    tpl_data = msgtpl.editor_data(list(msgtpl.EVENTS), s.get("msg_templates"))
    if err and request.method == "POST":   # Eingaben nicht verlieren
        view["webhook_body"] = request.form.get("webhook_body", "")
    wh_sample = dict(msgtpl.sample("run_fail"), titel="❌ MirrorSync: NAS → Docker – FEHLER", ereignis="run_fail", ok="false")
    wh_sample["nachricht"] = msgtpl.make({}, "run_fail", wh_sample)[1]
    msg = msg or session.pop("flash", None)
    err = err or session.pop("flash_err", None)
    return render_template("settings.html", s=view, has_secret=has_secret, msg=msg, err=err, ap_saved=ap_saved, ap_lib=ap_lib,
                           tpl_data=tpl_data, wh_sample=wh_sample, quiet_active=notify.quiet_now(s), next_report=next_run("_report"),
                           report_last=s.get("report_last"))


# Seiten der Einstellungen, die frueher alle unter "Allgemein" lagen (seit 1.56.0 eigene Seiten in der Leiste).
# Alle teilen sich einen Handler: jedes Formular schickt "section", die Seite bestimmt nur, was angezeigt wird.
GENERAL_PAGES = {"general": "Allgemein", "security": "Anmeldung und Sicherheit", "updates": "Updates",
                 "restart": "Neustart", "logs": "Logs", "monitoring": "Überwachung", "network": "Bandbreite",
                 "maintenance": "Wartungsmodus", "mqtt": "MQTT (Home Assistant)"}


@app.route("/settings/general", methods=["GET", "POST"])
def general_settings():
    return _general_page("general")


@app.route("/settings/security", methods=["GET", "POST"])
def security_settings():
    return _general_page("security")


@app.route("/settings/updates", methods=["GET", "POST"])
def updates_settings():
    return _general_page("updates")


@app.route("/settings/restart", methods=["GET", "POST"])
def restart_settings():
    return _general_page("restart")


@app.route("/settings/logs", methods=["GET", "POST"])
def logs_settings():
    return _general_page("logs")


@app.route("/settings/monitoring", methods=["GET", "POST"])
def monitoring_settings():
    return _general_page("monitoring")


@app.route("/settings/network", methods=["GET", "POST"])
def network_settings():
    return _general_page("network")


@app.get("/settings/maintenance")
def maintenance_settings():
    return _general_page("maintenance")


@app.route("/settings/mqtt", methods=["GET", "POST"])
def mqtt_settings():
    return _general_page("mqtt")


def save_mqtt_form(s, f):
    """MQTT-Formular pruefen und in s uebernehmen. Gibt eine Fehlermeldung zurueck oder None."""
    port, iv = (f.get("mqtt_port") or "1883").strip(), (f.get("mqtt_interval") or "10").strip()
    host = (f.get("mqtt_host") or "").strip()
    topic = (f.get("mqtt_topic") or "mirrorsync").strip().strip("/")
    prefix = (f.get("mqtt_discovery_prefix") or "homeassistant").strip().strip("/")
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        return "Port: 1 bis 65535."
    if not iv.isdigit() or not 2 <= int(iv) <= 3600:
        return "Fortschritt: alle 2 bis 3600 Sekunden."
    if ("mqtt_enabled" in f) and not host:
        return "Bitte den Broker angeben."
    if not re.fullmatch(r"[A-Za-z0-9_\-/.]{1,100}", topic) or not re.fullmatch(r"[A-Za-z0-9_\-/.]{1,100}", prefix):
        return "Thema und Präfix: nur Buchstaben, Ziffern, _ - / und Punkt, ohne + und #."
    s.update(mqtt_enabled="mqtt_enabled" in f, mqtt_host=host, mqtt_port=str(int(port)), mqtt_tls="mqtt_tls" in f,
             mqtt_tls_insecure="mqtt_tls_insecure" in f, mqtt_user=(f.get("mqtt_user") or "").strip(), mqtt_topic=topic,
             mqtt_discovery="mqtt_discovery" in f, mqtt_discovery_prefix=prefix, mqtt_interval=str(int(iv)),
             mqtt_commands="mqtt_commands" in f)
    if "mqtt_cmd_field" in f:   # Befehlsbereiche und Speicher-Messung (seit 1.60.3)
        sp = (f.get("mqtt_space_interval") or "60").strip()
        if not sp.isdigit() or not 10 <= int(sp) <= 1440:
            return "Freier Speicher: alle 10 bis 1440 Minuten."
        s.update(mqtt_cmd_jobs="mqtt_cmd_jobs" in f, mqtt_cmd_approve="mqtt_cmd_approve" in f,
                 mqtt_cmd_update="mqtt_cmd_update" in f, mqtt_cmd_system="mqtt_cmd_system" in f,
                 mqtt_cmd_bell="mqtt_cmd_bell" in f, mqtt_bell_user=(f.get("mqtt_bell_user") or "").strip()[:64],
                 mqtt_space="mqtt_space" in f, mqtt_space_interval=str(int(sp)))
    if f.get("mqtt_password"):
        s["mqtt_password"] = f.get("mqtt_password")
    elif "mqtt_password_clear" in f:
        s["mqtt_password"] = ""
    return None


def _update_history(limit=8):
    """Letzte Selbst-Updates aus dem Audit-Log (neueste zuerst)."""
    out = []
    for e in audit_log.query(cat="system"):
        if e.get("action") in ("Update abgeschlossen", "Update fehlgeschlagen"):
            out.append({"ts": e.get("ts", ""), "target": e.get("target", ""), "ok": e["action"] == "Update abgeschlossen",
                        "by": e.get("user", ""), "detail": e.get("detail", "")})
            if len(out) >= limit:
                break
    return out


def _general_page(gpage):
    s = load_settings()
    msg, err = session.pop("flash", None), session.pop("flash_err", None)
    purge = None
    if request.method == "POST" and request.form.get("section") == "security":
        f = request.form
        a, m = f.get("lock_attempts", "").strip(), f.get("lock_minutes", "").strip()
        pwv = {k: (f.get(k) if k in f else s.get(k) or PW_POLICY_DEFAULTS[k]).strip() for k in PW_POLICY_DEFAULTS}
        if not a.isdigit() or int(a) > 100 or not m.isdigit() or int(m) > 525600:
            err = "Sperre: Anzahl 0 bis 100, Dauer 0 bis 525600 Minuten."
        elif not pwv["pw_min_len"].isdigit() or not 8 <= int(pwv["pw_min_len"]) <= 128:
            err = "Kennwortrichtlinie: Mindestlänge 8 bis 128 Zeichen."
        elif any(not pwv[k].isdigit() or int(pwv[k]) > 32 for k in PW_POLICY_DEFAULTS if k != "pw_min_len"):
            err = "Kennwortrichtlinie: je Zeichenart 0 bis 32."
        elif sum(int(pwv[k]) for k in PW_POLICY_DEFAULTS if k != "pw_min_len") > int(pwv["pw_min_len"]):
            err = "Kennwortrichtlinie: Die Zeichenarten zusammen dürfen nicht mehr sein als die Mindestlänge."
        else:
            s.update({k: str(int(v)) for k, v in pwv.items()})
            s.update(lock_attempts=str(int(a)), lock_minutes=str(int(m)), lock_notify=f.get("fail_notify") in ("lock", "every"),
                     fail_notify=f.get("fail_notify") if f.get("fail_notify") in ("off", "lock", "every") else "lock",
                     fail_notify_minutes=str(max(1, min(1440, int(f.get("fail_notify_minutes") or 15)))) if (f.get("fail_notify_minutes") or "15").isdigit() else "15",
                     trust_proxy="trust_proxy" in f, geoip_auto="geoip_auto" in f, require_2fa_mode=f.get("require_2fa_mode") if f.get("require_2fa_mode") in REQ2FA_MODES else s.get("require_2fa_mode", "off"),
                     geoip_days=f.get("geoip_days") if f.get("geoip_days", "").isdigit() and int(f["geoip_days"]) in geoip.INTERVALS else (s.get("geoip_days") or "30"),
                     public_url=f.get("public_url", "").strip().rstrip("/")[:200])
            if "frame_ancestors" in f:
                fo, ferr = frame_origins(f.get("frame_ancestors"))
                if ferr:
                    err = ferr
                else:
                    s["frame_ancestors"] = " ".join(fo)
            s["geoip_mode"] = "schedule" if f.get("geoip_mode") == "schedule" else "interval"
            if s["geoip_mode"] == "schedule" or f.get("geoip_time") or f.getlist("geoip_dow"):
                dows = [x for v in f.getlist("geoip_dow") for x in v.split(",")]
                s["geoip_time"], s["geoip_dow"], gerr = geoip_clean_schedule(f.get("geoip_time") or s.get("geoip_time"), dows or (s.get("geoip_dow") or "mon").split(","))
                if gerr and s["geoip_mode"] == "schedule":
                    err = gerr
        if not err:
            save_settings(s)
            schedule_all()
            msg = "Sicherheitseinstellungen gespeichert."
            if f.get("geoip_now"):
                e = geoip.update(force=True)
                msg, err = (msg + " GeoIP-Datenbank aktualisiert.", None) if not e else (msg, "GeoIP-Download fehlgeschlagen: " + e)
    elif request.method == "POST" and request.form.get("section") == "purge":
        before = (request.form.get("purge_before") or "").strip()
        ts = keep_from_ts(before)
        if not ts:
            err = "Datum bitte als JJJJ-MM-TT angeben."
        else:
            day = datefmt.full(time.strftime("%Y-%m-%d", time.localtime(ts)))
            if request.form.get("purge_action") == "delete":
                n, nj = purge_logs_before(ts)
                msg = i18n.t("{0} Läufe aus {1} Aufgaben gelöscht (gestartet vor dem {2}).", n, nj, day)
                audit_add("settings", "Logs gelöscht", "Allgemein", detail=i18n.t("{0} Läufe vor dem {1}", n, day),
                          info={"Vor dem": before, "Läufe": n, "Aufgaben": nj})
            else:
                n, nj = purge_logs_before(ts, dry=True)
                purge = {"before": before, "runs": n}
                msg = (i18n.t("Vor dem {0} gestartet: {1} Läufe in {2} Aufgaben. Zum Löschen unten bestätigen.", day, n, nj)
                       if n else i18n.t("Vor dem {0} gibt es keine Läufe.", day))
    elif request.method == "POST" and request.form.get("section") == "monitor":
        f = request.form
        lim = (f.get("volume_limit_gb") or "").strip().replace(",", ".")
        warn = (f.get("volume_warn_pct") or "80").strip()
        if lim and not re.fullmatch(r"\d+(\.\d+)?", lim):
            err = "Datenvolumen: Limit in GB als Zahl (leer = kein Limit)."
        elif not warn.isdigit() or not 1 <= int(warn) <= 100:
            err = "Warnen ab: 1 bis 100 Prozent."
        else:
            s.update(monitor_public="monitor_public" in f, volume_limit_gb=lim, volume_warn_pct=warn,
                     volume_notify="volume_notify" in f, volume_stop="volume_stop" in f)
            save_settings(s)
            msg = "Gespeichert."
    elif request.method == "POST" and request.form.get("section") == "files":
        f = request.form
        sp = f.get("files_speed")
        tmb, smd = (f.get("thumbs_max_mb") or "20").strip().replace(",", "."), (f.get("share_max_days") or "30").strip()
        if sp not in SPEEDS:
            err = "Unbekanntes Tempo."
        elif not re.fullmatch(r"\d{1,4}(\.\d+)?", tmb) or not 0 < float(tmb) <= 2000:
            err = "Bildvorschau: 0,1 bis 2000 MB."
        elif not smd.isdigit() or not 1 <= int(smd) <= 365:
            err = "Freigabelinks: 1 bis 365 Tage."
        else:
            s.update(files_speed=sp, thumbs="thumbs" in f, thumbs_max_mb=tmb, share_enabled="share_enabled" in f,
                     share_max_days=str(int(smd)))
            save_settings(s)
            msg = "Gespeichert."
    elif request.method == "POST" and request.form.get("section") == "runs":
        mp, idays = (request.form.get("max_parallel") or "0").strip(), (request.form.get("ical_days") or "14").strip()
        if not mp.isdigit() or int(mp) > 100:
            err = "Gleichzeitige Läufe: 0 bis 100."
        elif not idays.isdigit() or not 1 <= int(idays) <= 90:
            err = "Kalender: 1 bis 90 Tage."
        else:
            s.update(max_parallel=str(int(mp)), ical_days=str(int(idays)), save_delete_check="save_delete_check" in request.form)
            save_settings(s)
            threading.Thread(target=_queue_next, daemon=True).start()
            msg = "Gespeichert."
    elif request.method == "POST" and request.form.get("section") == "mqtt":
        err = save_mqtt_form(s, request.form)
        if not err:
            save_settings(s)
            if request.form.get("mqtt_test"):
                ok, info = mqttbridge.test(s)
                msg, err = (i18n.t("Gespeichert. Verbindung zum Broker klappt."), None) if ok else (None, i18n.t("Gespeichert, aber keine Verbindung: {0}", info))
            else:
                msg = "Gespeichert."
            mqttbridge.reconfigure()
    elif request.method == "POST" and request.form.get("section") == "restart":
        tm = (request.form.get("restart_time") or "").strip()
        days = [d for d in timewin.ALL_DAYS if f"restart_day_{d}" in request.form]
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
            err = "Uhrzeit bitte als HH:MM angeben."
        elif "restart_auto" in request.form and not days:
            err = "Bitte mindestens einen Wochentag wählen."
        else:
            s.update(restart_auto="restart_auto" in request.form, restart_time=tm, restart_days=days)
            save_settings(s)
            msg = "Gespeichert."
    elif request.method == "POST" and request.form.get("section") == "startup":
        mode = request.form.get("startup_update")
        wait = (request.form.get("startup_update_wait") or "120").strip()
        if mode not in STARTUP_MODES:
            err = "Bitte eine Möglichkeit wählen."
        elif not wait.isdigit() or not 30 <= int(wait) <= 1800:
            err = "Wartezeit: 30 bis 1800 Sekunden."
        else:
            s.update(startup_update=mode, startup_update_wait=str(int(wait)))
            save_settings(s)
            msg = "Gespeichert. Gilt ab dem nächsten Start."
    elif request.method == "POST" and request.form.get("section") == "selfupdate":
        tm = (request.form.get("selfupdate_time") or "").strip()
        days = [d for d in range(7) if request.form.get(f"selfupdate_day_{d}")]
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
            err = "Uhrzeit bitte als HH:MM angeben."
        elif "selfupdate_auto" in request.form and not days:
            err = "Bitte mindestens einen Wochentag wählen."
        else:
            s.update(selfupdate_auto="selfupdate_auto" in request.form, selfupdate_time=tm,
                     selfupdate_prune="selfupdate_prune" in request.form, selfupdate_days=days or list(range(7)))
            save_settings(s)
            msg = "Gespeichert."
    elif request.method == "POST" and request.form.get("section") == "update" and request.form.get("check_only"):
        st = update.check()   # nur pruefen, Eingaben im Formular werden nicht gespeichert
        if not st.get("error") and update.newer(st.get("latest"), VERSION):
            threading.Thread(target=notify_update, args=(st,), daemon=True).start()
        msg = (i18n.t("Prüfung fehlgeschlagen: {0}", st["error"]) if st.get("error") else
               i18n.t("Neue Version {0} verfügbar.", st["latest"]) if update.newer(st.get("latest"), VERSION) else
               i18n.t("MirrorSync ist aktuell ({0}).", VERSION))
    elif request.method == "POST" and request.form.get("section") == "update":
        s["update_check"] = "update_check" in request.form
        s["update_notify"] = "update_notify" in request.form
        s["update_notify_channels"] = [c for c in notify.CHANNELS if request.form.get(f"update_ch_{c}")]
        iv = (request.form.get("update_interval_value") or "").strip()
        if iv:
            try:
                mins = int(iv) * (60 if request.form.get("update_interval_unit") == "h" else 1)
            except ValueError:
                mins = -1
            if not update.MIN_MINUTES <= mins <= update.MAX_MINUTES:
                err = "Abstand: 5 Minuten bis 720 Stunden (30 Tage)."
            else:
                s["update_interval"] = str(mins)
        if not err:
            save_settings(s)
            msg = "Gespeichert."
        if not err and request.form.get("check_now"):
            st = update.check()
            if not st.get("error") and update.newer(st.get("latest"), VERSION):
                threading.Thread(target=notify_update, args=(st,), daemon=True).start()
            msg = (i18n.t("Prüfung fehlgeschlagen: {0}", st["error"]) if st.get("error") else
                   i18n.t("Neue Version {0} verfügbar.", st["latest"]) if update.newer(st.get("latest"), VERSION) else
                   i18n.t("MirrorSync ist aktuell ({0}).", VERSION))
    elif request.method == "POST" and request.form.get("section") == "bw":
        cfg, err = bwlimit.clean(parse_bw(request.form.get("bw_json")))
        if not err:
            s["bw"] = cfg
            if request.form.get("bw_unit") in bwlimit.UNITS:
                s["bw_unit"] = request.form["bw_unit"]
            if request.form.get("bw_off_field"):
                s["bw_off"] = "bw_off" in request.form
            save_settings(s)
            _mqtt_push()
            msg = "Bandbreite gespeichert. Gilt ab dem nächsten Lauf."
    elif request.method == "POST":
        vals = {}
        f = request.form.to_dict()
        unit = f.get("log_keep_unit") if f.get("log_keep_unit") in LOG_UNITS else "d"
        if "log_keep_value" in f:   # GUI: Zahl + Einheit (Tage/Wochen/Monate)
            v = f["log_keep_value"].strip()
            if not v.isdigit() or int(v) * LOG_UNITS[unit] > 3650:
                err = "Alter: 0 bis 3650 Tage (520 Wochen, 121 Monate), 0 = unbegrenzt."
            else:
                f["log_keep_days"] = str(int(v) * LOG_UNITS[unit])
        elif f.get("log_keep_days", "").strip().isdigit():
            unit = "d"   # API: Angabe in Tagen
        for key, lo, hi in (("log_keep_runs", 0, 1000), ("log_keep_days", 0, 3650), ("audit_keep_days", 0, 3650)):
            if err:
                break
            v = f.get(key, "").strip()
            if not v.isdigit() or not lo <= int(v) <= hi:
                err = f"Bitte eine Zahl von {lo} bis {hi} eintragen."
                break
            vals[key] = str(int(v))
        if not err:
            if int(vals["log_keep_days"]) % LOG_UNITS[unit]:
                unit = "d"
            vals.update(log_keep_unit=unit)
            s.pop("log_keep_from", None)   # 1.38.0: dauerhafte Datumsgrenze, ersetzt durch "Alte Logs löschen"
            s.update(vals)
            save_settings(s)
            with _lock:
                for jid in load_jobs():
                    cleanup_logs(jid)
            audit_log.keep_days = int(vals["audit_keep_days"])
            audit_log.prune()
            msg = "Gespeichert. Ältere Logs wurden aufgeräumt."
    usage = 0
    for root, _, files in (os.walk(LOG_DIR) if gpage == "logs" else ()):
        usage += sum(os.path.getsize(os.path.join(root, f)) for f in files)
    bw = s.get("bw") or bwlimit.EMPTY
    pk_rp_id, _, _pk_prob = _pk_rp()
    selfupd = selfupdate_status() if gpage == "updates" and (g.access.has("system.update") or g.access.has("system.settings")) else None
    old_imgs = None
    if selfupd and selfupd.get("available"):
        try:
            old_imgs = selfupdate.old_images()
        except Exception:  # noqa: BLE001 - nur Anzeige
            old_imgs = None
    return render_template("general.html", gpage=gpage, gtitle=GENERAL_PAGES[gpage],
                           upd_hist=_update_history() if gpage == "updates" else [], s=s, startup=startup_status(), msg=msg, err=err, usage=usage, bw_cfg=bw, geo=geoip.status(), pk_now=pk_rp_id,
                           attribution=Markup(geoip.ATTRIBUTION), my_ip=_client_ip(), my_loc=geoip.locate(_client_ip()),
                           next_geoip=next_run("_geoip"), tz=TZ, upd=update_status(), purge=purge, upd_channels=_notify_channel_list(),
                           selfupd=selfupd, old_imgs=old_imgs, restart=restart_status() if gpage == "restart" and (g.access.has("system.restart") or g.access.has("system.settings")) else None,
                           day_names=timewin.DAY_NAMES, vol=monitor.volume_state(s), base_url=_public_link("") or request.host_url.rstrip("/"),
                           fwd=request.headers.get("X-Forwarded-For", ""),
                           bw_desc=bwlimit.describe(bw, s.get("bw_unit") or "MB/s"), bw_tt=bwlimit.timetable(bw),
                           mq=mqttbridge.status() if gpage == "mqtt" else {}, queue=queue_view() if gpage == "maintenance" else [])


COUNTRY_CHOICES = [("DE", "Deutschland"), ("AT", "Österreich"), ("CH", "Schweiz"), ("NL", "Niederlande"), ("BE", "Belgien"),
                   ("LU", "Luxemburg"), ("FR", "Frankreich"), ("IT", "Italien"), ("ES", "Spanien"), ("PL", "Polen"),
                   ("CZ", "Tschechien"), ("DK", "Dänemark"), ("SE", "Schweden"), ("NO", "Norwegen"), ("FI", "Finnland"),
                   ("GB", "Vereinigtes Königreich"), ("IE", "Irland"), ("PT", "Portugal"), ("US", "USA"), ("CA", "Kanada"),
                   ("RU", "Russland"), ("CN", "China"), ("IN", "Indien"), ("BR", "Brasilien"), ("KP", "Nordkorea"), ("IR", "Iran")]


def _access_page(cfg, msg=None, err=None, form_cfg=None):
    guard.prune()
    ip = _client_ip()
    view = form_cfg or cfg
    rows = []
    for e in cfg.get("block", []):
        n, last = guard.hits.get(e["net"], (0, ""))
        host = ipguard.parse_host(e.get("net", ""))
        rows.append(dict(e, hits=n, last=last, active=ipguard.active_block(e), is_host=bool(host),
                         ips=sorted(str(x) for x in ipguard.resolve(host)[0]) if host else []))
    hosts = []
    for x in view.get("allow", []):
        host = ipguard.parse_host(x)
        if host:
            ips, herr = ipguard.resolve(host)
            hosts.append({"host": host, "ips": sorted(str(i) for i in ips), "err": herr})
    return render_template("access.html", cfg=view, rows=rows, hosts=hosts, msg=msg, err=err, my_ip=ip, my_loc=geoip.locate(ip),
                           my_verdict=guard.check(ip, _country_iso, view), geo=geoip.status(), off=IPGUARD_OFF,
                           trust_proxy=load_settings().get("trust_proxy"), fwd=request.headers.get("X-Forwarded-For", ""),
                           countries=COUNTRY_CHOICES, rule_hits={k: v for k, v in guard.hits.items()})


# ---------------------------------------------------------------- Sicherung: Export / Import
IMPORT_DIR = os.path.join(CONFIG_DIR, "import-pending")
BACKUP_LABELS = {"job": "Aufgaben", "user": "Benutzer", "role": "Rollen", "settings": "Einstellungen",
                 "ipguard": "IP- und Länderregeln", "apikey": "API-Keys", "group": "Gruppen", "remote_meta": "Sichtbarkeit der Speicherorte", "login_log": "Anmeldeverlauf", "audit": "Audit-Log"}
UPLOAD_MAX = 1024 * 1024 * 1024


def _admin_only():
    if g.role != "admin":
        return render_template("denied.html", perm="nur Admins: Export und Import"), 403
    return None


def _pending_cleanup():
    if not os.path.isdir(IMPORT_DIR):
        return
    for f in os.listdir(IMPORT_DIR):
        p = os.path.join(IMPORT_DIR, f)
        try:
            if time.time() - os.path.getmtime(p) > 3600:
                os.remove(p)
        except OSError:
            pass


def _pending_path():
    tok = (session.get("import") or {}).get("t", "")
    if not re.match(r"^[a-f0-9]{32}$", tok):
        return None
    p = os.path.join(IMPORT_DIR, tok + ".zip")
    return p if os.path.exists(p) else None


def _parts_now():
    """Anzahl je Bereich im aktuellen Stand."""
    try:
        with open(RCLONE_CONF, "rb") as fh:
            conf = fh.read()
    except OSError:
        conf = b""
    data = backup.full_dump(DB)
    data["_remotes"] = backup.count_remotes(conf)
    logs = sum(len(fs) for _, _, fs in os.walk(LOG_DIR)) if os.path.isdir(LOG_DIR) else 0
    return backup.part_counts(data, backup._config_files(CONFIG_DIR), logs)


def _parts_from_form(f, prefix="part_"):
    return [k for k in backup.PART_KEYS if f.get(prefix + k)]


@app.route("/settings/backup")
def backup_page(preview=None, err=None):
    deny = _admin_only()
    if deny:
        return deny
    _pending_cleanup()
    return render_template("backup.html", msg=session.pop("flash", None), err=err, preview=preview,
                           parts=backup.PARTS, parts_off=backup.DEFAULT_OFF, now=_parts_now(),
                           counts=DB.counts(), labels=BACKUP_LABELS, backups=_backups(),
                           ab=_autobackup_view(), cron_presets=AB_PRESETS,
                           crypto=backup.CRYPTO, files=backup._config_files(CONFIG_DIR),
                           db_info={"path": DB.path, "size": os.path.getsize(DB.path), "migrated": DB.meta("migrated_at"),
                                    "from": DB.meta("migrated_from")})


@app.post("/settings/backup/export")
def backup_export():
    deny = _admin_only()
    if deny:
        return deny
    f = request.form
    pw, pw2 = f.get("password", ""), f.get("password2", "")
    if pw != pw2:
        return backup_page(err="Die Passwörter stimmen nicht überein.")
    if pw and len(pw) < 8:
        return backup_page(err="Das Passwort für den Export braucht mindestens 8 Zeichen.")
    if pw and not backup.CRYPTO:
        return backup_page(err="Verschlüsselung ist in diesem Image nicht verfügbar.")
    parts = _parts_from_form(f)
    if f.get("parts_form") and not parts:
        return backup_page(err="Bitte mindestens einen Bereich zum Exportieren anhaken.")
    if not f.get("parts_form"):   # alte Formulare und API ohne Auswahl: alles (Lauf-Logs nur mit logs)
        parts = [k for k in backup.PART_KEYS if k != "logs" or f.get("logs")]
    full = set(parts) >= set(backup.PART_KEYS) - {"logs"}
    raw, man = backup.build(DB, CONFIG_DIR, VERSION, LOG_DIR, parts=parts)
    name = f"mirrorsync-export-{VERSION}-{time.strftime('%Y%m%d-%H%M')}{'' if full else '-teil'}.zip"
    if pw:
        raw, name = backup.encrypt(raw, pw), name + ".enc"
    what = "Gesamter Stand" if full else "Teil-Export: " + ", ".join(backup.PART_INFO[k][1] for k in parts)
    audit_add("system", "exportiert", what[:300],
              detail=("verschlüsselt" if pw else "UNVERSCHLÜSSELT") + (f", mit {man['logs']} Log-Dateien" if man["logs"] else ""))
    import io as _io
    return send_file(_io.BytesIO(raw), as_attachment=True, download_name=name,
                     mimetype="application/octet-stream" if pw else "application/zip")


@app.post("/settings/backup/import")
def backup_import():
    deny = _admin_only()
    if deny:
        return deny
    if (request.content_length or 0) > UPLOAD_MAX:
        return backup_page(err="Die Datei ist größer als 1 GB.")
    up = request.files.get("file")
    if not up or not up.filename:
        return backup_page(err="Bitte eine Exportdatei auswählen.")
    return _stage_import(up.read(UPLOAD_MAX + 1), up.filename)


def _stage_import(blob, filename, password=None):
    """Importdatei pruefen, zwischenspeichern und die Vorschau zeigen."""
    if password is None:
        password = request.form.get("password", "")
    try:
        raw = backup.decrypt(blob, password) if backup.is_encrypted(blob) else blob
        parsed = backup.read(raw)
    except backup.BackupError as e:
        return backup_page(err=str(e))
    os.makedirs(IMPORT_DIR, exist_ok=True)
    os.chmod(IMPORT_DIR, 0o700)
    tok = secrets.token_hex(16)
    path = os.path.join(IMPORT_DIR, tok + ".zip")
    with open(path, "wb") as fh:
        fh.write(raw)
    os.chmod(path, 0o600)
    old = _pending_path()
    if old:
        try:
            os.remove(old)
        except OSError:
            pass
    session["import"] = {"t": tok, "name": filename[:120], "enc": backup.is_encrypted(blob)}
    ok, notes = backup.check(parsed, VERSION)
    pdata = dict(parsed["data"])
    if backup.RCLONE_CONF in parsed["files"]:
        pdata["_remotes"] = backup.count_remotes(parsed["files"][backup.RCLONE_CONF])
    return backup_page(preview={"m": parsed["manifest"], "counts": {k: len(v) for k, v in parsed["data"].items()
                                                                     if k in BACKUP_LABELS},
                                "have": backup.file_parts(parsed),
                                "pcounts": backup.part_counts(pdata, parsed["files"], len(parsed["logs"])),
                                "files": sorted(parsed["files"]), "logs": len(parsed["logs"]), "ok": ok,
                                "notes": notes, "name": filename, "enc": backup.is_encrypted(blob)})


@app.post("/settings/backup/apply")
def backup_apply():
    deny = _admin_only()
    if deny:
        return deny
    path = _pending_path()
    if request.form.get("cancel") or not path:
        if path:
            os.remove(path)
        session.pop("import", None)
        if request.form.get("cancel"):
            session["flash"] = "Import abgebrochen."
        else:
            _flash_err("Keine Importdatei mehr vorhanden, bitte erneut hochladen.")
        return redirect(url_for("backup_page"))
    with open(path, "rb") as fh:
        parsed = backup.read(fh.read())
    f = request.form
    have = backup.file_parts(parsed)
    if f.get("parts_form"):
        parts = [k for k in _parts_from_form(f) if k in have]
    else:   # alte Formulare und API: alles aus der Datei, Dateien und Logs wie bisher einzeln
        parts = [k for k in have if (k not in ("remotes", "files") or f.get("files")) and (k != "logs" or f.get("logs"))]
    merge = f.get("mode") == "merge"
    if not parts:
        return _restage(parsed, "Bitte mindestens einen Bereich zum Übernehmen anhaken.")
    if not f.get("confirm"):
        return _restage(parsed, "Bitte bestätigen, dass die angehakten Bereiche übernommen werden sollen.")
    ok, notes = backup.check(parsed, VERSION, parts)
    if not ok:
        return _restage(parsed, " ".join(notes))
    me, imp = g.user, session.get("import") or {}
    if _running:
        return backup_page(err="Während Aufgaben laufen, ist kein Import möglich. Bitte warten oder stoppen.")
    try:
        bk = backup.auto_backup(DB, CONFIG_DIR, VERSION)
        with _lock:
            n_files = backup.apply(DB, CONFIG_DIR, LOG_DIR, parsed, parts=parts, merge=merge)
            i18n.load()   # eigene Sprachdateien stecken in der Sicherung
            app.jinja_env.cache.clear()
    except Exception as e:
        return backup_page(err=f"Import fehlgeschlagen, der bisherige Stand ist unverändert: {e}")
    os.remove(path)
    session.pop("import", None)
    m = parsed["manifest"]
    full = set(parts) >= set(have) and not merge
    audit_add("system", "importiert", imp.get("name", "Exportdatei"), user=me,
              detail=f"aus Version {m.get('version')} vom {m.get('created')}, "
                     + ("alles ersetzt" if full else ("ergänzt: " if merge else "ersetzt: ") + ", ".join(backup.PART_INFO[k][1] for k in parts))
                     + f", {n_files} Dateien, vorher gesichert: config/backups/{os.path.basename(bk)}")
    lang = load_settings().get("language") or ""
    i18n.default_lang = lang if i18n.valid(lang) else i18n.DEFAULT
    schedule_all()
    session["flash"] = i18n.t("Import abgeschlossen ({0}): {1}. Der vorherige Stand liegt als Sicherung in config/backups/{2}.",
                              i18n.t("ergänzt") if merge else i18n.t("ersetzt"),
                              ", ".join(i18n.translate(backup.PART_INFO[k][1]) for k in parts), os.path.basename(bk)) \
        + (" " + i18n.t("Falls du jetzt abgemeldet wirst: mit einem Benutzer aus der importierten Datei anmelden.") if "users" in parts else "")
    return redirect(url_for("backup_page"))


def _restage(parsed, err):
    """Fehler bei der Uebernahme: Vorschau mit Hinweis erneut zeigen (Datei bleibt zwischengespeichert)."""
    ok, notes = backup.check(parsed, VERSION)
    pdata = dict(parsed["data"])
    if backup.RCLONE_CONF in parsed["files"]:
        pdata["_remotes"] = backup.count_remotes(parsed["files"][backup.RCLONE_CONF])
    imp = session.get("import") or {}
    return backup_page(err=err, preview={"m": parsed["manifest"], "have": backup.file_parts(parsed),
                                         "pcounts": backup.part_counts(pdata, parsed["files"], len(parsed["logs"])),
                                         "files": sorted(parsed["files"]), "logs": len(parsed["logs"]), "ok": ok,
                                         "notes": notes, "name": imp.get("name", ""), "enc": imp.get("enc")})


def _backups():
    return backup.list_backups(CONFIG_DIR, backup.auto_dir(CONFIG_DIR, load_settings()))


def _backup_by_name(name):
    return next((b for b in _backups() if b["name"] == name), None)


@app.get("/settings/backup/file/<name>")
def backup_download(name):
    deny = _admin_only()
    if deny:
        return deny
    b = _backup_by_name(name)
    if not b:
        abort(404)
    audit_add("system", "Sicherung heruntergeladen", name)
    return send_file(b["path"], as_attachment=True, download_name=name)


@app.post("/settings/backup/file/<name>/delete")
def backup_delete(name):
    deny = _admin_only()
    if deny:
        return deny
    b = _backup_by_name(name)
    if b:
        os.remove(b["path"])
        audit_add("system", "Sicherung gelöscht", name)
        session["flash"] = f"Sicherung {name} gelöscht."
    return redirect(url_for("backup_page"))


@app.post("/settings/backup/file/<name>/restore")
def backup_restore(name):
    """Gespeicherte Sicherung pruefen und wie eine hochgeladene Datei in die Import-Vorschau legen."""
    deny = _admin_only()
    if deny:
        return deny
    b = _backup_by_name(name)
    if not b:
        abort(404)
    with open(b["path"], "rb") as fh:
        blob = fh.read(UPLOAD_MAX + 1)
    pw = request.form.get("password", "") or (load_settings().get("autobackup_password") or "")
    return _stage_import(blob, name, password=pw)


# ---------------------------------------------------------------- automatische Sicherung
AB_PRESETS = [("0 3 * * *", "täglich um 3:00"), ("0 */6 * * *", "alle 6 Stunden"), ("0 * * * *", "stündlich"),
              ("0 3 * * 0", "sonntags um 3:00"), ("0 3 1 * *", "am 1. jedes Monats um 3:00")]
_ab_lock = threading.Lock()


def _size(n):
    n = int(n or 0)
    return dash.human_size(n)


def _autobackup_view():
    st = load_settings()
    try:
        status = json.loads(DB.meta("autobackup_status") or "{}")
    except ValueError:
        status = {}
    job = scheduler.get_job("_autobackup") if scheduler.running else None
    nxt = job.next_run_time.strftime("%d.%m.%Y %H:%M") if job and job.next_run_time else ""
    view = {k: st.get(k) for k in backup.AUTO_DEFAULTS}
    view["autobackup_password"] = ""
    chg = scheduler.get_job("_autobackup_change") if scheduler.running else None
    view["change_next"] = chg.next_run_time.strftime("%H:%M") if chg and chg.next_run_time else ""
    view.update(has_password=bool(st.get("autobackup_password")), status=status, next=nxt,
                dir=backup.auto_dir(CONFIG_DIR, st), default_dir=os.path.join(CONFIG_DIR, "backups"),
                channels=[(c, n, bool(st.get(f"{c}_enabled"))) for c, n in
                          (("webhook", "Webhook"), ("smtp", "E-Mail"), ("telegram", "Telegram"), ("apprise", "Apprise"))])
    return view


def _autobackup_upload(path, remote, keep):
    """Sicherungsdatei zusaetzlich auf ein Ziel (Speicherort oder Ordner) kopieren und dort alte aufraeumen (seit 1.59.0).
    Liefert Fehlertext oder None."""
    name = os.path.basename(path)
    rc, out = rclone("copyto", path, _rjoin(remote, name), timeout=1800)
    if rc != 0:
        return out[-300:] or f"Code {rc}"
    rc, out = rclone("lsjson", "--files-only", remote, timeout=120)
    if rc == 0 and keep:
        try:
            names = sorted((x["Name"] for x in json.loads(out or "[]") if x.get("Name", "").startswith(backup.AUTO_PREFIX)), reverse=True)
        except ValueError:
            names = []
        for n in names[keep:]:
            if n != name:
                rclone("deletefile", _rjoin(remote, n), timeout=120)
    return None


_ab_change_skip = ("run", "login", "files", "bot")


def autobackup_changed(cat, action):
    """Nach jeder Aenderung (Audit-Eintrag): automatische Sicherung nach kurzer Wartezeit planen (seit 1.59.0).
    Mehrere Aenderungen kurz hintereinander ergeben eine Sicherung; ohne echte Aenderung wird keine Datei angelegt."""
    if cat in _ab_change_skip or "sicher" in (action or "").lower() or not scheduler.running:
        return
    try:
        st = load_settings()
        if not st.get("autobackup_on_change"):
            return
        at = datetime.datetime.now() + datetime.timedelta(minutes=max(1, backup._int(st.get("autobackup_delay"), 2)))
        scheduler.add_job(run_autobackup, DateTrigger(run_date=at, timezone=TZ), kwargs={"by": "nach Änderung"},
                          id="_autobackup_change", replace_existing=True, misfire_grace_time=3600)
    except Exception as e:  # noqa: BLE001  darf nie eine Aenderung verhindern
        print(f"Sicherung nach Änderung: {e}", flush=True)


def run_autobackup(by="Zeitplan", force=False, user=None):
    """Automatische Sicherung ausfuehren (Zeitplan oder Knopf). Benachrichtigt je nach Einstellung."""
    if not _ab_lock.acquire(blocking=False):
        return {"result": "fail", "error": "Es läuft bereits eine Sicherung."}
    try:
        st = load_settings()
        res = backup.run_auto(DB, CONFIG_DIR, VERSION, st, LOG_DIR, force=force)
        res["by"] = by
        rem = (st.get("autobackup_remote") or "").strip()
        if rem and res["result"] in ("ok", "skip") and res.get("file") and os.path.exists(res["file"]) \
                and (res["result"] == "ok" or DB.meta("autobackup_remote_last") != res["file"] + "|" + rem):
            err = _autobackup_upload(res["file"], rem, backup._int(st.get("autobackup_remote_keep"), 0) or backup._int(st.get("autobackup_keep"), 14))
            res["remote"] = rem
            if err:
                res.update(result="fail", error=i18n.t("Lokal gesichert, aber das Hochladen nach {0} ist fehlgeschlagen: {1}", rem, err),
                           remote_error=err)
            else:
                DB.set_meta("autobackup_remote_last", res["file"] + "|" + rem)
                if res["result"] == "skip":
                    res["result"] = "ok"   # nachgeholtes Hochladen zaehlt als Sicherung
        DB.set_meta("autobackup_status", json.dumps({k: res.get(k) for k in
                                                     ("result", "file", "size", "error", "time", "removed", "by", "last_time", "remote")}))
        fname = os.path.basename(res.get("file") or "")
        if res["result"] == "ok":
            audit_add("system", "automatisch gesichert", fname, user=user or "System",
                      detail=f"{_size(res['size'])}, {'verschlüsselt' if res.get('encrypted') else 'unverschlüsselt'}, "
                             f"{by}" + (f", {len(res['removed'])} alte gelöscht" if res["removed"] else ""))
        elif res["result"] == "fail":
            audit_add("system", "automatische Sicherung fehlgeschlagen", res["dir"], detail=res["error"], user=user or "System")
        print(f"Automatische Sicherung ({by}): {res['result']} {fname or res['error']}", flush=True)
        try:
            bk = {"ok": "backup_ok", "skip": "backup_skip"}.get(res["result"], "backup_fail")
            L = i18n.default_lang
            bell.add(bk, {"backup_ok": i18n.t("💾 Sicherung erstellt", lang=L), "backup_skip": i18n.t("💾 Sicherung: nichts geändert", lang=L)}
                     .get(bk, i18n.t("❌ Sicherung fehlgeschlagen", lang=L)),
                     (fname or "") + (" · " + res.get("error", "") if res.get("error") else ""), link="/settings/backup")
        except Exception:  # noqa: BLE001
            pass
        when = st.get("autobackup_notify") or "fail"
        send = (res["result"] == "fail" and when in ("fail", "always")) or (res["result"] == "ok" and when == "always") \
            or (res["result"] == "skip" and when == "always" and st.get("autobackup_notify_skip"))
        if send:
            eff = dict(st)
            chans = st.get("autobackup_channels") or []
            if chans:
                for c in notify.CHANNELS:
                    eff[f"{c}_enabled"] = c in chans
            kind = {"ok": "backup_ok", "skip": "backup_skip"}.get(res["result"], "backup_fail")
            vals = {"datei": fname, "ordner": res["dir"], "groesse": _size(res.get("size")),
                    "verschluesselt": "ja" if res.get("encrypted") else "nein", "geloescht": str(len(res["removed"])),
                    "fehler_text": res.get("error", ""), "letzte": res.get("last_time", ""), "gestartet_von": by}
            ev = notify.event(eff, kind, vals, status=kind, ok=res["result"] != "fail", job="Sicherung",
                              source=CONFIG_DIR, dest=res["dir"])
            if res["result"] == "fail":
                ev["errors"] = [res["error"]]
            res["notify"] = notify.send(eff, ev)
        return res
    finally:
        _ab_lock.release()


@app.post("/settings/backup/auto")
def backup_settings():
    deny = _admin_only()
    if deny:
        return deny
    f = request.form
    st = load_settings()
    if f.get("run"):
        res = run_autobackup(by=g.user or "GUI", force=bool(f.get("force")), user=g.user)
        if res["result"] == "ok":
            session["flash"] = f"Sicherung erstellt: {os.path.basename(res['file'])} ({_size(res['size'])})."
        elif res["result"] == "skip":
            session["flash"] = "Seit der letzten Sicherung hat sich nichts geändert, deshalb wurde keine neue angelegt."
        else:
            return backup_page(err=f"Sicherung fehlgeschlagen: {res['error']}")
        return redirect(url_for("backup_page"))
    sched = " ".join((f.get("autobackup_schedule") or "").split())
    try:
        CronTrigger.from_crontab(sched or "x", timezone=TZ)
    except ValueError:
        return backup_page(err=f"Der Zeitplan „{sched}“ ist kein gültiger Cron-Ausdruck (Beispiel: 0 3 * * *).")
    d = (f.get("autobackup_dir") or "").strip().rstrip("/") if (f.get("autobackup_dir") or "").strip() != "/" else "/"
    if d and not os.path.isabs(d):
        return backup_page(err="Der Zielordner muss ein absoluter Pfad im Container sein, z. B. /backups.")
    if d and os.path.realpath(d) in (os.path.realpath(LOG_DIR), "/"):
        return backup_page(err="Dieser Ordner ist als Ziel nicht erlaubt.")
    if d:
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".mirrorsync-write-test")
            with open(probe, "w") as fh:
                fh.write("ok")
            os.remove(probe)
        except OSError as e:
            return backup_page(err=f"In den Zielordner {d} kann nicht geschrieben werden: {e.strerror or e}")
    pw, pw2 = f.get("autobackup_password", ""), f.get("autobackup_password2", "")
    if pw or pw2:
        if pw != pw2:
            return backup_page(err="Die Passwörter stimmen nicht überein.")
        if len(pw) < 8:
            return backup_page(err="Das Passwort für die Verschlüsselung braucht mindestens 8 Zeichen.")
        if not backup.CRYPTO:
            return backup_page(err="Verschlüsselung ist in diesem Image nicht verfügbar.")
        st["autobackup_password"] = pw
    elif f.get("autobackup_password_clear"):
        st["autobackup_password"] = ""
    st.update(autobackup_enabled=bool(f.get("autobackup_enabled")), autobackup_schedule=sched, autobackup_dir=d,
              autobackup_keep=str(backup._int(f.get("autobackup_keep"), 14)),
              autobackup_days=str(backup._int(f.get("autobackup_days"), 0)),
              autobackup_logs=bool(f.get("autobackup_logs")),
              autobackup_notify=f.get("autobackup_notify") if f.get("autobackup_notify") in ("never", "fail", "always") else "fail",
              autobackup_notify_skip=bool(f.get("autobackup_notify_skip")),
              autobackup_channels=[c for c in notify.CHANNELS if f.get(f"autobackup_ch_{c}")],
              autobackup_on_change=bool(f.get("autobackup_on_change")),
              autobackup_delay=str(min(1440, max(1, backup._int(f.get("autobackup_delay"), 2)))),
              autobackup_remote=(f.get("autobackup_remote") or "").strip().rstrip("/") if (f.get("autobackup_remote") or "").strip() not in ("/",) else "",
              autobackup_remote_keep=str(backup._int(f.get("autobackup_remote_keep"), 0)))
    rem = st["autobackup_remote"]
    if rem and not (os.path.isabs(rem) or re.match(r"^[\w.\- ]+:", rem)):
        return backup_page(err="Zusätzliches Ziel: Speicherort wie nas:backup/mirrorsync oder ein absoluter Pfad im Container.")
    if rem and not g.access.path_ok(rem):
        return backup_page(err="Deine Rolle darf diesen Speicherort bzw. lokale Ordner nicht verwenden.")
    if f.get("ab_parts_form"):
        sel = [k for k in backup.PART_KEYS if k != "logs" and f.get("ab_part_" + k)]
        if not sel:
            return backup_page(err="Bitte mindestens einen Bereich für die automatische Sicherung anhaken.")
        st["autobackup_parts"] = [] if len(sel) == len(backup.PART_KEYS) - 1 else sel
    if st["autobackup_keep"] == "0" and st["autobackup_days"] == "0":
        st["autobackup_keep"] = "14"
    save_settings(st)
    schedule_all()
    session["flash"] = "Automatische Sicherung gespeichert." + ("" if st["autobackup_enabled"] else " Sie ist ausgeschaltet.")
    return redirect(url_for("backup_page"))


@app.route("/settings/access", methods=["GET", "POST"])
def access_settings():
    cfg = guard.load()
    if request.method == "GET":
        kind, text = session.pop("flash_access", (None, None))
        return _access_page(cfg, msg=text if kind == "ok" else None, err=text if kind == "err" else None)
    f = request.form
    new = dict(cfg)
    allow, bad = [], []
    for line in f.get("allow", "").replace("\r", "").split("\n"):
        if not line.split("#", 1)[0].strip():
            continue
        try:
            ipguard.parse_entry(line)
            allow.append(line.strip())
        except ValueError:
            bad.append(line.strip())
    codes = sorted({c.strip().upper() for c in f.get("countries", "").replace(";", ",").replace(" ", ",").split(",")
                    if len(c.strip()) == 2 and c.strip().isalpha()} | {c.upper() for c in f.getlist("cc")})
    new.update(allow=allow, countries=codes,
               country_mode=f.get("country_mode") if f.get("country_mode") in ("off", "allow", "block") else "off",
               auto_exempt_lan="auto_exempt_lan" in f, notify="notify" in f)
    err = None
    for key, lo, hi in (("auto_attempts", 0, 1000), ("auto_minutes", 0, 5256000), ("auto_window", 1, 10080)):
        v = f.get(key, "").strip()
        if not v.isdigit() or not lo <= int(v) <= hi:
            err = "Automatische Sperre: bitte ganze Zahlen eintragen."
            break
        new[key] = str(int(v))
    if bad:
        err = "Ungültige Einträge in der Erlaubt-Liste: " + ", ".join(bad[:5])
    elif not err and new["country_mode"] != "off" and not codes:
        err = "Bitte mindestens ein Land auswählen oder die Ländersperre ausschalten."
    if not err:
        verdict = guard.check(_client_ip(), _country_iso, new)
        if verdict:
            err = (f"Nicht gespeichert: Damit würdest du dich selbst aussperren ({verdict[0]}, deine Adresse "
                   f"{_client_ip()}). Nimm deine Adresse oder dein Netz in die Erlaubt-Liste auf.")
    if err:
        return _access_page(cfg, err=err, form_cfg=new)
    guard.save(new)
    return _access_page(guard.load(), msg="Zugriffsregeln gespeichert.")


@app.post("/settings/access/block")
def access_block():
    f = request.form
    back = f.get("back") or "/settings/access"
    back = safe_back(back, "/settings/access")
    try:
        net = ipguard.parse_entry(f.get("net", ""))
    except ValueError:
        session["flash_access"] = ("err", "Ungültige IP-Adresse, ungültiges Netz oder ungültiger Hostname.")
        return redirect(back)
    try:
        me = ipaddress.ip_address(_client_ip())
        if me.version == 6 and me.ipv4_mapped:
            me = me.ipv4_mapped
        if ipguard.entry_matches(me, str(net)):
            session["flash_access"] = ("err", f"{net} enthält deine eigene Adresse {me}. Nicht gesperrt.")
            return redirect(back)
    except ValueError:
        pass
    try:
        minutes = int(f.get("minutes") or 0)
    except ValueError:
        minutes = 0
    n, until = guard.add_block(str(net), note=f.get("note", "").strip(), minutes=max(0, minutes), by=g.user)
    session["flash_access"] = ("ok", f"{n} gesperrt" + (f" bis {datefmt.full(until)}." if until else " (dauerhaft)."))
    return redirect(back)


@app.post("/settings/access/unblock")
def access_unblock():
    guard.remove_block(request.form.get("net", ""))
    session["flash_access"] = ("ok", f"Sperre für {request.form.get('net', '')} aufgehoben.")
    return redirect(url_for("access_settings"))


# ---------------------------------------------------------------- Benutzer und Rollen
def within(role):
    """Darf der angemeldete Benutzer diese Rolle vergeben/bearbeiten? Niemand kann mehr Rechte
    weitergeben, als er selbst hat."""
    if not role:
        return False
    mine = g.access.role
    if not set(role.get("perms", [])) <= g.access.perms:
        return False
    for key in ("jobs", "remotes"):
        if mine.get(key, "all") != "all" and (role.get(key, "all") == "all" or not set(role[key]) <= set(mine[key])):
            return False
    return True


@app.get("/roles")
def roles_page():
    all_roles = role_store.load()
    counts = {}
    for u in store.load().values():
        counts[u.get("role")] = counts.get(u.get("role"), 0) + 1
    summary = {rid: [(gname.split(" ")[0], sum(p in r.get("perms", []) for p, _ in perms), len(perms))
                     for gname, perms in roles.PERM_GROUPS if any(p in r.get("perms", []) for p, _ in perms)]
               for rid, r in all_roles.items()}
    deleted = [(rid, roles.DEFAULT_ROLES[rid]) for rid in role_store.deleted_templates() if rid not in all_roles or not all_roles[rid].get("builtin")]
    return render_template("roles.html", roles=all_roles, counts=counts, summary=summary, deleted=deleted,
                           msg=session.pop("flash", None))


@app.route("/roles/new", methods=["GET", "POST"])
@app.route("/roles/<rid>/edit", methods=["GET", "POST"])
def role_edit(rid=None):
    all_roles = role_store.load()
    if rid and rid not in all_roles:
        abort(404)
    src = all_roles.get(rid) or all_roles.get(request.args.get("from", ""), {}) or {}
    role = {"name": "" if not rid else src.get("name", ""), "description": src.get("description", ""),
            "perms": list(src.get("perms", [])), "jobs": src.get("jobs", "all"), "remotes": src.get("remotes", "all")}
    if not rid and request.args.get("from"):
        role["name"] = f"{src.get('name', '')} (Kopie)"
    locked = bool(rid and all_roles[rid].get("locked"))
    err = None
    if request.method == "POST" and not locked:
        f = request.form
        role.update(name=f.get("name", "").strip()[:40], description=f.get("description", "").strip()[:200],
                    perms=roles.normalize(f.getlist("perm")),
                    jobs="all" if f.get("jobs_scope") != "some" else f.getlist("job"),
                    remotes="all" if f.get("remotes_scope") != "some" else f.getlist("remote"))
        if not role["name"]:
            err = "Bitte einen Namen eingeben."
        elif any(r["name"].lower() == role["name"].lower() and k != rid for k, r in all_roles.items()):
            err = "Eine Rolle mit diesem Namen gibt es schon."
        elif not within(role) or (rid and not within(all_roles[rid])):
            err = "Du kannst keine Rolle mit mehr Rechten anlegen oder ändern, als du selbst hast."
        if not err:
            with roles._lock:
                all_roles = role_store.load()
                new_rid = rid or roles.new_id(role["name"], all_roles)
                entry = all_roles.get(new_rid, {})
                entry.update(role)
                entry.setdefault("builtin", False)
                all_roles[new_rid] = entry
                role_store.save(all_roles)
            session["flash"] = f"Rolle „{role['name']}“ gespeichert."
            return redirect(url_for("roles_page"))
    jobs = sorted(((k, v["name"]) for k, v in load_jobs().items()), key=lambda kv: kv[1].lower())
    return render_template("role_edit.html", rid=rid, role=role, locked=locked, err=err, groups=roles.PERM_GROUPS,
                           jobs=jobs, remotes=list_remotes(), templates=all_roles)


@app.post("/roles/<rid>/delete")
def role_delete(rid):
    all_roles = role_store.load()
    in_use = [n for n, u in store.load().items() if u.get("role") == rid]
    in_use += [i18n.t("API-Key {0}", k.get("name", kid)) for kid, k in DB.get_map("apikey").items() if k.get("role") == rid]
    if rid not in all_roles:
        abort(404)
    if all_roles[rid].get("locked"):
        _flash_err("Die Rolle Admin kann nicht gelöscht werden.")
    elif in_use:
        _flash_err(f"Rolle wird noch benutzt von: {', '.join(in_use)}.")
    elif not within(all_roles[rid]):
        _flash_err("Keine Berechtigung für diese Rolle.")
    else:
        with roles._lock:
            all_roles = role_store.load()
            gone = all_roles.pop(rid, None)
            role_store.save(all_roles)
            tpl = bool(gone and gone.get("builtin") and rid in roles.DEFAULT_ROLES)
            if tpl:
                role_store.mark_deleted(rid)   # Vorlage bleibt geloescht, bis sie wiederhergestellt wird
        session["flash"] = ("Vorlage gelöscht. Unten unter „Gelöschte Vorlagen“ kannst du sie wiederherstellen."
                            if tpl else "Rolle gelöscht.")
    return redirect(url_for("roles_page"))


@app.post("/roles/restore/<rid>")
def role_restore(rid):
    if rid not in roles.DEFAULT_ROLES or rid == "admin":
        abort(404)
    if not within(roles.DEFAULT_ROLES[rid]):
        _flash_err("Keine Berechtigung für diese Rolle.")
        return redirect(url_for("roles_page"))
    new = role_store.restore_template(rid)
    session["flash"] = i18n.t("Vorlage „{0}“ wiederhergestellt.", i18n.t(roles.DEFAULT_ROLES[rid]["name"]))
    return redirect(url_for("roles_page") + (f"#role-{new}" if new else ""))


# ---------------------------------------------------------------- Gruppen
def group_within(grp):
    """Gruppen geben ihren Mitgliedern Rechte. Bearbeiten darf sie nur, wer diese Rechte selbst hat."""
    return set((grp or {}).get("perms") or []) <= g.access.perms


def group_views(gid):
    """Eingeschraenkte Aufgaben und Speicherorte, die diese Gruppe sieht."""
    pid = "group:" + gid
    jobs = sorted((j["name"], jid) for jid, j in load_jobs().items()
                  if isinstance(j.get("visible_to"), list) and pid in j["visible_to"])
    rem = sorted(n for n, v in remote_vis_map().items() if isinstance(v, list) and pid in v)
    return jobs, rem


@app.get("/groups")
def groups_page():
    grs = load_groups()
    keys = DB.get_map("apikey")
    rows = []
    for gid, x in sorted(grs.items(), key=lambda kv: kv[1].get("name", "").lower()):
        jobs, rem = group_views(gid)
        rows.append(dict(x, id=gid, n_perms=len(x.get("perms") or []), view_jobs=jobs, view_remotes=rem,
                         key_names=[keys.get(k, {}).get("name", k) for k in x.get("keys") or []],
                         editable=group_within(x)))
    return render_template("groups.html", rows=rows, msg=session.pop("flash", None))


@app.route("/groups/new", methods=["GET", "POST"])
@app.route("/groups/<gid>/edit", methods=["GET", "POST"])
def group_edit(gid=None):
    grs = load_groups()
    if gid and gid not in grs:
        abort(404)
    grp = dict(grs.get(gid) or {"name": "", "description": "", "members": [], "keys": [], "perms": []})
    err = None
    if request.method == "POST":
        f = request.form
        all_users = store.load()
        keys = DB.get_map("apikey")
        grp.update(name=f.get("name", "").strip()[:40], description=f.get("description", "").strip()[:200],
                   perms=roles.normalize(f.getlist("perm")),
                   members=[n for n in sorted(all_users, key=str.lower) if n in f.getlist("member")],
                   keys=[k for k in keys if k in f.getlist("key")])
        unknown = [m for m in f.getlist("member") if m not in all_users] + [k for k in f.getlist("key") if k not in keys]
        if not grp["name"]:
            err = "Bitte einen Namen eingeben."
        elif unknown:
            err = i18n.t("Unbekanntes Mitglied: {0}", unknown[0])
        elif any(x.get("name", "").lower() == grp["name"].lower() and k != gid for k, x in grs.items()):
            err = "Eine Gruppe mit diesem Namen gibt es schon."
        elif not group_within(grp) or (gid and not group_within(grs[gid])):
            err = "Du kannst einer Gruppe keine Rechte geben, die du selbst nicht hast."
        if not err:
            grs = load_groups()
            new_gid = gid or roles.new_id(grp["name"], grs)
            grs[new_gid] = grp
            save_groups(grs)
            session["flash"] = i18n.t("Gruppe „{0}“ gespeichert.", grp["name"])
            return redirect(url_for("groups_page"))
    keys = [(k, v.get("name", k), api.key_status(v)) for k, v in sorted(DB.get_map("apikey").items(), key=lambda kv: kv[1].get("name", "").lower())]
    jobs, rem = group_views(gid) if gid else ([], [])
    return render_template("group_edit.html", gid=gid, grp=grp, err=err, groups=roles.PERM_GROUPS,
                           all_users=sorted(store.load(), key=str.lower), keys=keys, view_jobs=jobs, view_remotes=rem)


@app.post("/groups/<gid>/delete")
def group_delete(gid):
    grs = load_groups()
    if gid not in grs:
        abort(404)
    if not group_within(grs[gid]):
        _flash_err("Keine Berechtigung für diese Gruppe.")
    else:
        name = grs.pop(gid).get("name", gid)
        save_groups(grs)
        drop_principal("group:" + gid)
        session["flash"] = i18n.t("Gruppe „{0}“ gelöscht.", name)
    return redirect(url_for("groups_page"))


def _admin_guard(name, new_role=None, deleting=False, override=None):
    """Verhindert, dass der letzte Admin entfernt, herabgestuft, deaktiviert oder befristet wird.
    Es muss immer ein aktiver Admin ohne Ablaufdatum bleiben."""
    all_users = store.load()
    if name not in users.permanent_admins(all_users):
        return None
    change = dict(override or {})
    if new_role:
        change["role"] = new_role
    rest = users.permanent_admins(all_users, except_name=name, override=None if deleting else change)
    if not rest:
        return "Es muss mindestens ein aktiver Admin ohne geplante Sperre bleiben."
    return None


@app.get("/users")
def users_page():
    all_users = store.load()
    grs = load_groups()
    rows = [dict(u, name=n, backup_left=len(u.get("backup_codes") or []), n_passkeys=len(u.get("passkeys") or []), why=users.inactive_reason(u),
                 group_names=[grs[x]["name"] for x in roles.groups_of(grs, n)],
                 planned=users.lock_pending(u) and not users.inactive_reason(u), must2fa=must_2fa(u))
            for n, u in sorted(all_users.items())]
    fails = login_log.unacked()
    return render_template("users.html", rows=rows, msg=session.pop("flash", None), err=None,
                           roles=role_store.load(), fails=fails, conflicts=store.case_conflicts())


@app.post("/users/log/action")
def login_log_action():
    f = request.form
    ids = f.getlist("id") or None
    scope_all = f.get("all") == "1"
    if not scope_all and not ids:
        _flash_err("Keine Einträge ausgewählt.")
    elif f.get("action") == "ack":
        n = login_log.ack(None if scope_all else ids, by=g.user)
        session["flash"] = f"Fehlversuche bestätigt: {n}."
    elif f.get("action") == "delete":
        n = login_log.delete(None if scope_all else ids, failed_only=f.get("only_failed", "1") == "1")
        session["flash"] = f"Einträge gelöscht: {n}."
    back = f.get("back", "/users/log")
    return redirect(back if back.startswith("/users/log") else "/users/log")


@app.post("/users/<name>/unlock")
def user_unlock(name):
    target = store.get(name) or abort(404)
    if not within(role_store.get(target.get("role"))):
        _flash_err("Keine Berechtigung für diesen Benutzer.")
    else:
        store.update(name, disabled=False, disabled_by="", auto_lock_until="", fail_count=0)
        session["flash"] = f"Benutzer '{name}' entsperrt."
    return redirect(url_for("users_page"))


@app.get("/users/log")
def login_history():
    flt = request.args.get("f", "all")
    who = request.args.get("u", "").strip()
    entries = login_log.load()
    if flt == "ok":
        entries = [e for e in entries if e.get("ok")]
    elif flt == "fail":
        entries = [e for e in entries if not e.get("ok")]
    if who:
        entries = [e for e in entries if e.get("user") == who]
    if flt == "new":
        entries = [e for e in login_log.load() if not e.get("ok") and not e.get("ack") and (not who or e.get("user") == who)]
    return render_template("login_log.html", entries=entries[:500], flt=flt, who=who, geo=geoip.status(),
                           msg=session.pop("flash", None) or (session.pop("flash_access", (None, None))[1]), unacked=login_log.unacked(),
                           blocked_nets=[e["net"] for e in guard.load().get("block", []) if ipguard.active_block(e)],
                           attribution=Markup(geoip.ATTRIBUTION))


@app.route("/users/new", methods=["GET", "POST"])
@app.route("/users/<name>/edit", methods=["GET", "POST"])
def user_edit(name=None):
    all_users = store.load()
    if name and name not in all_users:
        abort(404)
    u = all_users.get(name, {"role": "operator"})
    err = None
    if request.method == "POST":
        f = request.form
        all_roles = role_store.load()
        role = f.get("role") if f.get("role") in all_roles else "viewer"
        pw = f.get("password", "")
        new_name = name or f.get("name", "").strip()
        if not name and not users.valid_name(new_name):
            err = "Benutzername: 1-32 Zeichen, Buchstaben, Ziffern, - _ . @"
        elif not name and store.taken(new_name):
            err = f"Benutzer '{store.find(new_name) or new_name}' existiert schon (Groß-/Kleinschreibung zählt nicht)."
        elif (pw or not name) and pw_problem(pw):
            err = pw_problem(pw)
        elif pw and pw != f.get("password2", ""):
            err = "Die Passwörter stimmen nicht überein."
        elif not within(all_roles.get(role)) or (name and not within(all_roles.get(u.get("role")))):
            err = "Du kannst keine Rolle mit mehr Rechten vergeben, als du selbst hast."
        disabled = f.get("active") == "0"
        req2fa = bool(f.get("require_2fa")) if f.get("r2fa_form") else (
            bool(u.get("require_2fa")) if name else require_2fa_mode() == "new")
        lock_from = f.get("lock_from", "").strip()[:16] if f.get("lock") else ""
        lock_until = f.get("lock_until", "").strip()[:16] if f.get("lock") else ""
        dt_ok = lambda v: not v or re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", v)
        if not err and (not dt_ok(lock_from) or not dt_ok(lock_until)):
            err = "Sperrzeitraum: bitte Datum und Uhrzeit angeben."
        elif not err and f.get("lock") and not (lock_from or lock_until):
            err = "Sperrzeitraum: bitte mindestens „gesperrt ab“ oder „wieder aktiv ab“ angeben."
        elif not err and lock_from and lock_until and lock_until <= lock_from:
            err = "Sperrzeitraum: „wieder aktiv ab“ muss nach „gesperrt ab“ liegen."
        elif not err and lock_until and not lock_from and lock_until <= users._now():
            err = "Sperrzeitraum: „wieder aktiv ab“ liegt in der Vergangenheit."
        elif not err and name and name == g.user and (disabled or lock_from or lock_until):
            err = "Du kannst dein eigenes Konto nicht deaktivieren oder sperren."
        elif not err and name:
            err = _admin_guard(name, new_role=role,
                               override={"disabled": disabled, "lock_from": lock_from, "lock_until": lock_until})
        if not err:
            with users._lock:
                all_users = store.load()
                if name:
                    entry = all_users[name]
                    changed = entry.get("role") != role or bool(pw) or (disabled and not entry.get("disabled"))
                    entry.update(role=role, disabled=disabled, lock_from=lock_from, lock_until=lock_until)
                    if req2fa:
                        entry["require_2fa"] = True
                    else:
                        entry.pop("require_2fa", None)
                    if not disabled:
                        entry.update(disabled_by="", fail_count=0)
                    if f.get("unlock"):
                        entry.update(auto_lock_until="", fail_count=0)
                    entry.pop("valid_until", None)
                    if pw:
                        entry["hash"] = users.hash_password(pw)
                    if f.get("reset_2fa"):
                        entry.update(totp_enabled=False, totp_secret="", backup_codes=[])
                        changed = True
                    if f.get("reset_passkeys") and entry.get("passkeys"):
                        audit_add("user", "Passkeys entfernt", name, detail=f"{len(entry['passkeys'])} Stück, durch Admin")
                        entry["passkeys"] = []
                        changed = True
                    if changed:
                        entry["sv"] = entry.get("sv", 1) + 1   # bestehende Anmeldungen beenden
                else:
                    all_users[new_name] = dict(users.new_user(pw, role), disabled=disabled, lock_from=lock_from, lock_until=lock_until)
                    if req2fa:
                        all_users[new_name]["require_2fa"] = True
                store.save(all_users)
            if g.access.has("groups.manage") and f.get("grp_form"):
                grs = load_groups()
                want = set(f.getlist("grp"))
                for gid, x in grs.items():
                    if not group_within(x):
                        continue   # fremde Gruppen mit mehr Rechten bleiben unberuehrt
                    mem = [m for m in x.get("members") or [] if m.lower() != new_name.lower()]
                    if gid in want:
                        mem.append(new_name)
                    x["members"] = sorted(mem, key=str.lower)
                save_groups(grs)
            if name == g.user and store.get(name):
                session["sv"] = store.get(name)["sv"]
            session["flash"] = f"Benutzer '{new_name}' gespeichert."
            return redirect(url_for("users_page"))
    grs = load_groups()
    mine = roles.groups_of(grs, name) if name else []
    req_default = bool(u.get("require_2fa")) if name else require_2fa_mode() == "new"
    return render_template("user_edit.html", name=name, u=u, err=err, roles=role_store.load(), form=request.form, req_default=req_default, req_all=require_2fa_mode() == "all",
                           all_groups=[(gid, dict(x, editable=group_within(x))) for gid, x in sorted(grs.items(), key=lambda kv: kv[1].get("name", "").lower())],
                           my_groups=mine, my_group_names=[grs[x]["name"] for x in mine])


@app.post("/users/<name>/delete")
def user_delete(name):
    target = store.get(name) or {}
    err = (_admin_guard(name, deleting=True) or ("Du kannst dich nicht selbst löschen." if name == g.user else None)
           or (None if within(role_store.get(target.get("role"))) else "Keine Berechtigung für diesen Benutzer."))
    if not err:
        with users._lock:
            all_users = store.load()
            all_users.pop(name, None)
            store.save(all_users)
        grs = load_groups()
        for x in grs.values():
            x["members"] = [m for m in x.get("members") or [] if m.lower() != name.lower()]
        save_groups(grs)
        drop_principal("user:" + name.lower())
        session["flash"] = f"Benutzer '{name}' gelöscht."
    else:
        _flash_err(err)
    return redirect(url_for("users_page"))


@app.post("/update/apply")
def update_apply():
    st, text = run_selfupdate(g.user)
    wants_json = request.headers.get("Accept", "").startswith("application/json")
    if wants_json:
        return {"ok": st == "started", "status": st, "message": i18n.t(text)}, (200 if st == "started" else 409)
    if st == "started":
        session["flash"] = text
    else:
        session["flash_err"] = text
    back = request.form.get("back") or "/settings/updates"
    return redirect(safe_back(back, "/settings/updates"))


@app.get("/update/state")
def update_state():
    return selfupdate_status()


def _back(default="/settings/general"):
    back = request.form.get("back") or default
    return redirect(safe_back(back, default))


@app.post("/system/restart")
def system_restart():
    ok, text = do_restart(g.user, force=request.form.get("force") in ("1", "on", "true"))
    if request.headers.get("Accept", "").startswith("application/json"):
        return {"ok": ok, "message": i18n.t(text)}, (200 if ok else 409)
    session["flash" if ok else "flash_err"] = text
    return _back("/settings/restart")


@app.get("/system/images")
def system_images():
    ok, why = selfupdate.available()
    if not ok:
        return {"ok": False, "error": i18n.t("Der Docker-Socket ist nicht eingebunden.")}, 409
    try:
        imgs = selfupdate.old_images()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}, 500
    return {"ok": True, "images": imgs, "total": sum(i["size"] for i in imgs)}


@app.post("/system/images/prune")
def system_images_prune():
    ok, why = selfupdate.available()
    wants_json = request.headers.get("Accept", "").startswith("application/json")
    if not ok:
        text, res = "Der Docker-Socket ist nicht eingebunden.", None
    else:
        try:
            res = selfupdate.prune_images()
            text = i18n.t("{0} alte Images entfernt, {1} MB frei.", len(res["removed"]), round(res["freed"] / 1048576)) + (
                " " + i18n.t("Nicht entfernt: {0}", "; ".join(f"{x['image']} ({x['error']})" for x in res["failed"])) if res["failed"] else "")
            audit_add("system", "Alte Images entfernt", ", ".join(res["removed"]) or "–", user=g.user,
                      detail=f"{round(res['freed'] / 1048576)} MB")
        except Exception as e:  # noqa: BLE001
            text, res = str(e), None
    if wants_json:
        return ({"ok": True, "message": text, **res}, 200) if res is not None else ({"ok": False, "error": i18n.t(text)}, 409)
    session["flash" if res is not None else "flash_err"] = text
    return _back("/settings/updates")


@app.route("/account", methods=["GET", "POST"])
def account():
    if request.args.get("done"):
        session.pop("welcome", None)
        return redirect(url_for("index"))
    if request.method == "GET" and needs_2fa(store.get(g.user)) and not session.get("totp_setup"):
        session["totp_setup"] = users.new_totp_secret()   # Pflicht: QR-Code gleich anzeigen
    u = store.get(g.user)
    msg = session.pop("flash", None)
    err = None
    codes = None
    if request.method == "POST":
        action = request.form.get("action")
        if action in ("passkey_delete", "passkey_rename"):
            pid = request.form.get("id", "")
            keys = list(u.get("passkeys") or [])
            entry = next((p for p in keys if p.get("id") == pid), None)
            if not entry:
                err = "Passkey nicht gefunden."
            elif action == "passkey_rename":
                entry["name"] = request.form.get("name", "").strip()[:60] or "Passkey"
                store.update(g.user, passkeys=keys)
                msg = "Passkey umbenannt."
            elif not users.check_password(u, request.form.get("password", "")):
                err = "Passwort falsch."
            else:
                store.update(g.user, passkeys=[p for p in keys if p.get("id") != pid])
                audit_add("user", "Passkey entfernt", g.user, detail=entry.get("name", ""))
                msg = f"Passkey „{entry.get('name')}“ entfernt."
        if action == "language":
            err = langpage.save_account(g.user, {k: request.form[k] for k in ("language", "date_format", "time_format") if k in request.form})
            if not err:
                g.user_lang = _account_lang(store.get(g.user))
                g.pop("date_style", None)
                session["flash"] = "Sprache und Schreibweise gespeichert."
                return redirect(url_for("account"))
        if action == "password":
            old, pw, pw2 = (request.form.get(k, "") for k in ("old", "password", "password2"))
            if not users.check_password(u, old):
                err = "Aktuelles Passwort falsch."
            elif pw != pw2:
                err = "Die neuen Passwörter stimmen nicht überein."
            else:
                err = pw_problem(pw)
            if not err:
                sv = u.get("sv", 1) + 1
                store.update(g.user, hash=users.hash_password(pw), sv=sv)
                session["sv"] = sv
                msg = "Passwort geändert. Andere Anmeldungen wurden beendet."
        elif action == "2fa_start":
            session["totp_setup"] = users.new_totp_secret()
        elif action == "2fa_confirm":
            secret = session.get("totp_setup")
            counter = users.verify_totp(secret, request.form.get("code", "")) if secret else None
            if not counter:
                err = "Code falsch. Prüfe die Uhrzeit von Handy und Server und versuche es erneut."
            else:
                codes, hashes = users.new_backup_codes()
                store.update(g.user, totp_secret=secret, totp_enabled=True, totp_last=counter, backup_codes=hashes)
                session.pop("totp_setup", None)
                msg = "Zwei-Faktor-Anmeldung ist aktiv."
        elif action == "2fa_disable":
            if must_2fa(u):
                err = "Für dein Konto ist 2FA Pflicht. Ausschalten kann sie nur ein Administrator (2FA zurücksetzen)."
            elif not users.check_password(u, request.form.get("password", "")):
                err = "Passwort falsch."
            else:
                store.update(g.user, totp_enabled=False, totp_secret="", backup_codes=[])
                msg = "Zwei-Faktor-Anmeldung ist ausgeschaltet."
        elif action == "codes":
            if not users.check_password(u, request.form.get("password", "")):
                err = "Passwort falsch."
            else:
                codes, hashes = users.new_backup_codes()
                store.update(g.user, backup_codes=hashes)
                msg = "Neue Backup-Codes erzeugt. Die alten gelten nicht mehr."
        u = store.get(g.user)
    setup_secret = session.get("totp_setup") if not u.get("totp_enabled") else None
    qr = users.qr_svg(users.otpauth_uri(setup_secret, g.user)) if setup_secret else None
    rp_id, _, pk_problem = _pk_rp()
    return render_template("account.html", my_fmt={"lang": u.get("lang") or "", "date": u.get("date_format") or "", "time": u.get("time_format") or ""}, u=u, msg=msg, err=err, codes=codes, setup_secret=setup_secret, qr=qr,
                           welcome=session.get("welcome"), force_2fa=needs_2fa(u), must_2fa=must_2fa(u), passkeys_list=u.get("passkeys") or [], pk_problem=pk_problem,
                           pk_rp=rp_id,
                           backup_left=len(u.get("backup_codes") or []),
                           my_apps=oauth.connections(g.user), my_logins=[e for e in login_log.load() if e.get("user") == g.user][:10],
                           ical_url=ical_url(u.get("ical_token")), ical_days=ical_days())


# ---------------------------------------------------------------- Passkeys
def _pk_rp():
    """RP-ID und Origins fuer Passkeys aus Einstellung 'Oeffentliche Adresse' bzw. der aufgerufenen Adresse."""
    st = load_settings()
    host = request.host
    if st.get("trust_proxy") and request.headers.get("X-Forwarded-Host"):
        host = request.headers["X-Forwarded-Host"].split(",")[0].strip()
    public = (st.get("public_url") or os.environ.get("PUBLIC_URL", "")).strip()
    rp_id, origins, problem = passkeys.rp_for(host, public)
    if public and not problem and passkeys._host_only(host) != rp_id:
        problem = (f"Passkeys sind für {origins[0]} eingerichtet (Einstellungen → Allgemein). Du hast MirrorSync gerade "
                   f"über {host} geöffnet. Bitte über {origins[0]} aufrufen.")
    return rp_id, origins, problem


def _pk_json():
    data = request.get_json(silent=True) or {}
    return data if isinstance(data, dict) else {}


@app.post("/account/sidebar")
def account_sidebar():
    """Seitenleiste eingeklappt (nur Symbole) oder ausgeklappt, gespeichert je Benutzer."""
    state = request.form.get("state") or (request.get_json(silent=True) or {}).get("state", "")
    if state not in ("mini", "full"):
        return {"ok": False, "error": i18n.t("Ungültiger Wert für die Seitenleiste (mini oder full).")}, 400
    if not g.get("user") or not store.get(g.user):
        return {"ok": False, "error": i18n.t("Nur für angemeldete Benutzer.")}, 400
    store.update(g.user, sidebar=state if state == "mini" else "")
    return {"ok": True, "sidebar": state}


@app.post("/account/passkey/options")
def passkey_reg_options():
    rp_id, _, problem = _pk_rp()
    if problem:
        return {"ok": False, "error": problem}, 400
    u = store.get(g.user)
    handle = u.get("webauthn_id")
    if not handle:
        handle = passkeys.new_user_handle()
        store.update(g.user, webauthn_id=handle)
    opts, chal = passkeys.registration_options(rp_id, g.user, handle, u.get("passkeys"))
    session["pk_reg"] = {"c": chal, "t": time.time(), "rp": rp_id}
    return app.response_class(opts, mimetype="application/json")


@app.post("/account/passkey/register")
def passkey_register():
    st = session.pop("pk_reg", None)
    rp_id, origins, problem = _pk_rp()
    if problem:
        return {"ok": False, "error": problem}, 400
    if not st or time.time() - st.get("t", 0) > passkeys.TIMEOUT_S or st.get("rp") != rp_id:
        return {"ok": False, "error": "Die Anfrage ist abgelaufen. Bitte noch einmal versuchen."}, 400
    data = _pk_json()
    try:
        entry = passkeys.verify_registration(data.get("credential") or {}, st["c"], rp_id, origins, data.get("name"))
    except Exception as e:
        return {"ok": False, "error": f"Passkey konnte nicht geprüft werden: {e}"}, 400
    with users._lock:
        u = store.get(g.user)
        keys = [p for p in (u.get("passkeys") or []) if p.get("id") != entry["id"]]
        if len(keys) >= 20:
            return {"ok": False, "error": "Höchstens 20 Passkeys pro Benutzer."}, 400
        store.update(g.user, passkeys=keys + [entry])
    audit_add("user", "Passkey hinzugefügt", g.user, detail=f"{entry['name']} ({rp_id})")
    session["flash"] = f"Passkey „{entry['name']}“ ist eingerichtet. Du kannst dich jetzt damit anmelden."
    return {"ok": True}


@app.post("/login/passkey/options")
def passkey_login_options():
    rp_id, _, problem = _pk_rp()
    if problem:
        return {"ok": False, "error": problem}, 400
    if _locked():
        return {"ok": False, "error": "Zu viele Fehlversuche. Bitte 5 Minuten warten."}, 429
    opts, chal = passkeys.authentication_options(rp_id)
    session["pk_auth"] = {"c": chal, "t": time.time(), "rp": rp_id}
    return app.response_class(opts, mimetype="application/json")


@app.post("/login/passkey")
def passkey_login():
    st = session.pop("pk_auth", None)
    rp_id, origins, problem = _pk_rp()
    if problem:
        return {"ok": False, "error": problem}, 400
    if _locked():
        return {"ok": False, "error": "Zu viele Fehlversuche. Bitte 5 Minuten warten."}, 429
    if not st or time.time() - st.get("t", 0) > passkeys.TIMEOUT_S or st.get("rp") != rp_id:
        return {"ok": False, "error": "Die Anfrage ist abgelaufen. Bitte noch einmal versuchen."}, 400
    data = _pk_json()
    cred = data.get("credential") or {}
    try:
        cid = passkeys.credential_id(cred)
    except Exception:
        cid = ""
    name, entry = passkeys.find(store.load(), cid) if cid else (None, None)
    if not entry:
        _record_login("?", False, "unbekannter Passkey")
        _fail()
        return {"ok": False, "error": "Dieser Passkey ist hier nicht (mehr) hinterlegt. Bitte mit Passwort anmelden."}, 400
    try:
        count = passkeys.verify_authentication(cred, st["c"], rp_id, origins, entry)
    except Exception as e:
        _record_login(name, False, "Passkey ungültig")
        _account_fail(name)
        _fail()
        return {"ok": False, "error": f"Passkey-Anmeldung abgelehnt: {e}"}, 400
    u = store.get(name)
    why = users.inactive_reason(u) if u else "deaktiviert"
    if why:
        _record_login(name, False, f"Konto {why}")
        return {"ok": False, "error": INACTIVE_TEXT.get(why, "Konto nicht aktiv.")}, 403
    with users._lock:
        keys = list(store.get(name).get("passkeys") or [])
        for p in keys:
            if p.get("id") == entry["id"]:
                p.update(count=count, last_used=time.strftime("%Y-%m-%d %H:%M"))
        store.update(name, passkeys=keys)
    nxt = session.get("next")
    resp = _finish_login(name, u, data.get("remember"), f"Passkey ({entry.get('name', '')})")
    return {"ok": True, "next": resp.location or nxt or "/"}


def friendly_error(out, path=""):
    """rclone-Meldung in einen verstaendlichen Satz uebersetzen (Original bleibt als Detail erhalten)."""
    text = out or ""
    low = text.lower()
    rules = [
        (("directory not found", "not found", "no such file", "object_name_not_found", "bad network name", "bad_network_name"),
         f"Ordner „{path}“ wurde nicht gefunden."),
        (("logon failure", "access denied", "permission denied", "401", "403", "authentication", "unable to authenticate",
          "login incorrect", "status_logon_failure", "invalid credentials"),
         "Anmeldung abgelehnt. Bitte Benutzer und Passwort des Speicherorts prüfen."),
        (("no such host", "name resolution", "i/o timeout", "connection refused", "network is unreachable",
          "no route to host", "deadline exceeded", "zeitüberschreitung", "connection reset", "dial tcp"),
         "Keine Verbindung zum Server. Bitte Adresse, Port und Netzwerk prüfen."),
        (("ssh-agent", "ssh_auth_sock", "no key", "need a password or key"),
         "Für diesen Speicherort fehlt ein Passwort oder SSH-Schlüssel. Bitte unter Speicherorte bearbeiten."),
        (("didn't find section in config file", "not found in config"),
         "Diesen Speicherort gibt es nicht. Bitte unter Speicherorte anlegen."),
        (("token", "oauth", "invalid_grant"), "Die Anmeldung beim Dienst ist abgelaufen. Unter Speicherorte „Anmelden“ klicken."),
    ]
    msg = next((m for keys, m in rules if any(k in low for k in keys)), "Ordner konnte nicht gelesen werden.")
    lines = [re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\s+", "", l).strip() for l in text.splitlines() if l.strip()]
    return msg, "\n".join(lines[-3:])


# Bei diesen Typen beginnt "name:" im Home-Ordner des Benutzers; Durchsuchen startet deshalb bei "name:/"
ABS_ROOT_TYPES = {"sftp", "ftp"}


@app.get("/browse")
def browse():
    """Ordner eines Pfades auflisten (fuer die Pfadauswahl im Job-Formular).
    Leerer Pfad = oberste Ebene: alle erlaubten Speicherorte und, falls erlaubt, lokale Ordner."""
    path = request.args.get("path", "").strip()
    if not path:
        starts = remote_start_map()
        entries = [{"name": r["name"] + ":", "path": remote_base(r["name"], r["type"], start=False) + starts.get(r["name"], ""),
                    "kind": "remote", "type": r["type"] + (" · " + i18n.t("Start: {0}", "/" + starts[r["name"]]) if starts.get(r["name"]) else ""),
                    "start_dir": starts.get(r["name"], "")}
                   for r in list_remotes() if g.access.remote_ok(r["name"])]
        if g.access.has("local.paths"):
            if WINDOWS:   # Windows-Version: Laufwerke (seit 1.60.0)
                entries += [{"name": d, "path": d, "kind": "local", "type": "Laufwerk"} for d in winplat.drives()]
            elif os.path.isdir("/data"):
                entries.append({"name": "/data", "path": "/data", "kind": "local", "type": "lokale Ordner"})
        return {"ok": True, "path": "", "root": True, "entries": entries, "dirs": [],
                "hint": None if entries else "Noch keine Speicherorte angelegt."}
    m = re.match(r"^([^/:]+):$", path)
    if m and request.args.get("abs") == "1":   # SFTP/FTP: oberste Ebene = Wurzel / statt Home-Ordner
        typ = next((r["type"] for r in list_remotes() if r["name"] == m.group(1)), "")
        if typ in ABS_ROOT_TYPES:
            path += "/"
    rc, out = rclone("lsf", path, "--dirs-only", "--max-depth", "1", timeout=30)
    if rc != 0:
        msg, detail = friendly_error(out, path)
        return {"ok": False, "path": path, "dirs": [], "error": msg, "detail": detail}
    dirs = [d.rstrip("/") for d in out.splitlines() if d.strip()]
    return {"ok": True, "path": path, "root": False, "dirs": dirs, "error": None}


FILES_MAX = 5000


@app.get("/browse/list")
def browse_list():
    """Datei-Browser im Aufgabenformular: Ordner und Dateien eines Pfades mit Groesse und Datum (nur lesen)."""
    return browse_entries(request.args.get("path", "").strip())


def browse_entries(path):
    if not path:
        return {"ok": False, "error": "Kein Pfad."}, 400
    if not g.access.path_ok(path):
        return {"ok": False, "error": "Deine Rolle darf diesen Speicherort nicht verwenden."}, 403
    if any(part == ".." for part in re.split(r"[/:]", path)):
        return {"ok": False, "error": "Ungültiger Pfad."}, 400
    m = re.match(r"^([^/:]+):$", path)
    if m:   # SFTP/FTP: oberste Ebene = Wurzel /
        typ = next((r["type"] for r in list_remotes() if r["name"] == m.group(1)), "")
        if typ in ABS_ROOT_TYPES:
            path += "/"
    rc, out = rclone("lsjson", path, "--max-depth", "1", "--no-mimetype", timeout=60)
    if rc != 0:
        msg, detail = friendly_error(out, path)
        return {"ok": False, "path": path, "error": msg, "detail": detail}
    try:
        items = json.loads(out or "[]")
    except ValueError:
        return {"ok": False, "path": path, "error": "Antwort von rclone nicht lesbar."}
    entries = []
    for it in items[:FILES_MAX]:
        mod = (it.get("ModTime") or "")[:19]
        entries.append({"name": it.get("Name", ""), "dir": bool(it.get("IsDir")),
                        "size": None if it.get("IsDir") or it.get("Size", -1) < 0 else it.get("Size"),
                        "mod": mod.replace("T", " ") if mod and not mod.startswith("2000-01-01") else ""})
    return {"ok": True, "path": path, "entries": entries, "truncated": len(items) > FILES_MAX, "total": len(items)}


# ---------------------------------------------------------------- Loeschwarnung, Pruefen
@app.post("/job/<job_id>/approve")
def job_approve(job_id):
    """Loeschwarnung freigeben: Lauf jetzt mit Loeschen starten (einmalig)."""
    job = load_jobs().get(job_id) or abort(404)
    if not job.get("delete_hold"):
        return _json_or_back({"ok": False, "error": i18n.t("Für diese Aufgabe gibt es keine offene Löschwarnung.")}, 409, job_id)
    h = job["delete_hold"]
    ok = start_job(job_id, by=f"{g.user or 'Web'} (Freigabe)", manual=True, guard_ok=True)
    if not ok:
        return _json_or_back({"ok": False, "error": i18n.t("Die Aufgabe läuft schon.")}, 409, job_id)
    audit_add("job", "Löschwarnung freigegeben", job["name"], detail=f"{h.get('deleted')} / {h.get('total')} ({h.get('pct')} %)")
    return _json_or_back({"ok": True, "message": i18n.t("Freigegeben, der Lauf startet.")}, 200, job_id)


@app.post("/job/<job_id>/hold/dismiss")
def job_hold_dismiss(job_id):
    """Loeschwarnung verwerfen, ohne zu laufen: der naechste Lauf prueft wieder."""
    job = load_jobs().get(job_id) or abort(404)
    if not job.get("delete_hold"):
        return _json_or_back({"ok": False, "error": i18n.t("Für diese Aufgabe gibt es keine offene Löschwarnung.")}, 409, job_id)
    update_job(job_id, delete_hold=None)
    audit_add("job", "Löschwarnung verworfen", job["name"])
    return _json_or_back({"ok": True, "message": i18n.t("Löschwarnung verworfen. Der nächste Lauf prüft wieder.")}, 200, job_id)


@app.post("/job/<job_id>/verify")
def job_verify(job_id):
    """Nur pruefen, ob Quelle und Ziel 1:1 gleich sind (ohne zu spiegeln)."""
    load_jobs().get(job_id) or abort(404)
    if not start_job(job_id, by=g.user or "Web", mode="verify", manual=True):
        return _json_or_back({"ok": False, "error": i18n.t("Die Aufgabe läuft schon.")}, 409, job_id)
    return _json_or_back({"ok": True, "message": i18n.t("Prüflauf gestartet.")}, 200, job_id)


@app.post("/job/<job_id>/restoretest")
def job_restoretest(job_id):
    """Wiederherstellungs-Test von Hand: Stichprobe aus dem Ziel zurueckholen und mit der Quelle vergleichen."""
    load_jobs().get(job_id) or abort(404)
    if not start_job(job_id, by=g.user or "Web", mode="verify", manual=True, restore_only=True):
        return _json_or_back({"ok": False, "error": i18n.t("Die Aufgabe läuft schon.")}, 409, job_id)
    audit_add("run", "Wiederherstellungs-Test gestartet", load_jobs().get(job_id, {}).get("name", job_id))
    return _json_or_back({"ok": True, "message": i18n.t("Wiederherstellungs-Test gestartet.")}, 200, job_id)


def _json_or_back(data, status, job_id):
    if request.headers.get("Accept", "").startswith("application/json") or g.get("bridge"):
        return data, status
    session["flash"] = data.get("message") or data.get("error")
    return redirect(url_for("show_log", job_id=job_id))


# ---------------------------------------------------------------- Papierkorb / Versionierung: suchen und wiederherstellen
VERSIONS_MAX = 500


def versions_base(job, side="b"):
    """Ordner mit den Versionen: <ziel>.versions (beim Zwei-Wege-Sync side a = <quelle>.versions)."""
    root = job["source"] if side == "a" and is_bisync(job) else data_dest(job)
    return root.rstrip("/") + ".versions"


def versions_list(job, side="b", q="", stamp=""):
    """Staende und (mit Suchtext oder Stand) Dateien darin. Liefert (daten, fehler)."""
    base = versions_base(job, side)
    rc, out = rclone("lsjson", "--dirs-only", base, timeout=120)
    if rc != 0:
        if any(x in out.lower() for x in ("not found", "doesn't exist", "no such")):
            return {"base": base, "stamps": [], "files": [], "truncated": False}, None
        return None, i18n.t("Versionen nicht lesbar: {0}", out[-300:])
    try:
        stamps = sorted((d["Name"] for d in json.loads(out or "[]") if VERSION_DIR_RE.match(d.get("Name", ""))), reverse=True)
    except ValueError:
        stamps = []
    files, truncated = [], False
    q = (q or "").strip().lower()
    if stamp and stamp not in stamps:
        return None, i18n.t("Stand {0} gibt es nicht.", stamp)
    if q or stamp:
        for st in ([stamp] if stamp else stamps):
            rc, out = rclone("lsf", "-R", "--files-only", "--format", "pst", "--separator", "\t", f"{base}/{st}", timeout=900)
            if rc != 0:
                continue
            for line in out.splitlines():
                parts = line.split("\t")
                if len(parts) < 3:
                    continue
                path, size, mod = parts[0], parts[1], parts[2]
                if q and q not in path.lower():
                    continue
                if len(files) >= VERSIONS_MAX:
                    truncated = True
                    break
                files.append({"stamp": st, "path": path, "size": int(size) if size.lstrip("-").isdigit() and int(size) >= 0 else None,
                              "mod": mod[:19].replace("T", " ")})
            if truncated:
                break
    return {"base": base, "stamps": stamps, "files": files, "truncated": truncated}, None


def _stamp_text(st):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})(\d{2})$", st or "")
    return datefmt.full(f"{m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}:{m.group(5)}") if m else st


app.jinja_env.filters["stamp"] = _stamp_text


def _clean_rel(path):
    p = re.sub(r"/{2,}", "/", (path or "").strip()).strip("/")
    if not p or any(x in ("..", ".") for x in p.split("/")):
        return None
    return p


def versions_restore(job, items, target="source", overwrite=False, side="b"):
    """Dateien aus Staenden zurueckholen. items = [{stamp, path}]. Liefert (ergebnis, fehler, http-status)."""
    if target not in ("source", "dest"):
        return None, "target: nur source oder dest.", 400
    base = versions_base(job, side)
    root = job["source"] if target == "source" else data_dest(job)
    if not g.access.path_ok(root):
        return None, i18n.t("Keine Berechtigung für {0}.", root), 403
    todo = []
    for it in items or []:
        st, rel = (it or {}).get("stamp", ""), _clean_rel((it or {}).get("path"))
        if not VERSION_DIR_RE.match(st or "") or not rel:
            return None, i18n.t("Ungültiger Eintrag: {0}", f"{st}/{(it or {}).get('path')}"), 400
        todo.append((st, rel))
    if not todo:
        return None, "Nichts ausgewählt.", 400
    if len(todo) > 1000:
        return None, "Höchstens 1000 Dateien auf einmal.", 400
    dests = [r for _, r in todo]
    if len(set(dests)) != len(dests):
        return None, "Dieselbe Datei ist mehrfach ausgewählt (aus verschiedenen Ständen). Bitte nur einen Stand je Datei wählen.", 400
    if not overwrite:
        exists = []
        for _, rel in todo:
            rc, _out = rclone("lsjson", "--stat", f"{root.rstrip('/')}/{rel}", timeout=30)
            if rc == 0:
                exists.append(rel)
        if exists:
            return {"exists": exists}, i18n.t("{0} Datei(en) gibt es dort schon. Zum Ersetzen „Vorhandene überschreiben“ wählen.", len(exists)), 409
    done, failed = [], []
    for st, rel in todo:
        rc, out = rclone("copyto", f"{base}/{st}/{rel}", f"{root.rstrip('/')}/{rel}", timeout=3600)
        (done if rc == 0 else failed).append(rel if rc == 0 else {"path": rel, "error": out[-300:]})
    return {"restored": done, "failed": failed, "target": root}, None, 200


@app.get("/job/<job_id>/versions")
def job_versions(job_id):
    job = load_jobs().get(job_id) or abort(404)
    side = "a" if request.args.get("side") == "a" and is_bisync(job) else "b"
    q, stamp = request.args.get("q", "").strip(), request.args.get("stamp", "").strip()
    data, err = versions_list(job, side, q, stamp) if job.get("versioning") or request.args.get("any") else ({"stamps": [], "files": [], "base": versions_base(job, side)}, None)
    if request.headers.get("Accept", "").startswith("application/json"):
        return ({"ok": False, "error": err}, 400) if err else dict(data, ok=True)
    return render_template("versions.html", job=dict(job, dest=effective_dest(job)), job_id=job_id, data=data or {}, err=err,
                           q=q, stamp=stamp, side=side, bisync=is_bisync(job), msg=session.pop("flash", None))


@app.post("/job/<job_id>/versions/restore")
def job_versions_restore(job_id):
    job = load_jobs().get(job_id) or abort(404)
    body = request.get_json(silent=True)
    if body is None:
        f = request.form
        body = {"items": [{"stamp": x.split("|", 1)[0], "path": x.split("|", 1)[1]} for x in f.getlist("item") if "|" in x],
                "target": f.get("target", "source"), "overwrite": bool(f.get("overwrite")), "side": f.get("side", "b")}
    res, err, st = versions_restore(job, body.get("items"), body.get("target", "source"), bool(body.get("overwrite")),
                                    "a" if body.get("side") == "a" else "b")
    if not err:
        audit_add("job", "Dateien wiederhergestellt", job["name"],
                  detail=i18n.t("{0} Datei(en) nach {1}", len(res["restored"]), res["target"]) + (f", {len(res['failed'])} Fehler" if res["failed"] else ""))
    if request.headers.get("Accept", "").startswith("application/json") or g.get("bridge"):
        return (dict(res or {}, ok=False, error=err), st) if err else (dict(res, ok=True), 200)
    session["flash"] = err or i18n.t("{0} Datei(en) wiederhergestellt nach {1}.", len(res["restored"]), res["target"]) + \
        (" " + i18n.t("{0} fehlgeschlagen.", len(res["failed"])) if res["failed"] else "")
    return redirect(url_for("job_versions", job_id=job_id, q=request.form.get("q", ""), stamp=request.form.get("stamp", ""),
                            side=body.get("side", "b")))


@app.get("/job/<job_id>/versions/download")
def job_versions_download(job_id):
    job = load_jobs().get(job_id) or abort(404)
    st, rel = request.args.get("stamp", ""), _clean_rel(request.args.get("path"))
    side = "a" if request.args.get("side") == "a" else "b"
    if not VERSION_DIR_RE.match(st) or not rel:
        abort(400)
    src = f"{versions_base(job, side)}/{st}/{rel}"
    rc, _o = rclone("lsjson", "--stat", src, timeout=30)
    if rc != 0:
        abort(404)
    proc = subprocess.Popen(["rclone", "--config", RCLONE_CONF, "cat", src], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def gen():
        try:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            proc.kill()
    from urllib.parse import quote
    return flask.Response(gen(), mimetype="application/octet-stream",
                          headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(rel.rsplit('/', 1)[-1])}"})


# ---------------------------------------------------------------- Groesste Ordner und Dateien
_usage = {}          # (job_id, seite) -> Ergebnis
_usage_lock = threading.Lock()
USAGE_TOP = 100


def _usage_scan(key, path, flt):
    import heapq
    dirs, top, total, files = {"": [0, 0]}, [], 0, 0
    proc = subprocess.Popen(["rclone", "--config", RCLONE_CONF, "lsf", "-R", "--files-only", "--format", "sp", "--separator", "\t",
                             *flt, path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    with _usage_lock:
        _usage[key]["proc"] = proc
    for line in proc.stdout:
        size, _, p = line.rstrip("\n").partition("\t")
        try:
            n = max(0, int(size))
        except ValueError:
            continue
        total += n
        files += 1
        parts = p.split("/")
        acc = ""
        dirs[""][0] += n
        dirs[""][1] += 1
        for part in parts[:-1]:
            acc = f"{acc}/{part}" if acc else part
            d = dirs.setdefault(acc, [0, 0])
            d[0] += n
            d[1] += 1
        if len(top) < USAGE_TOP:
            heapq.heappush(top, (n, p))
        elif n > top[0][0]:
            heapq.heapreplace(top, (n, p))
        if files % 5000 == 0:
            with _usage_lock:
                _usage[key].update(files=files, bytes=total)
    err = proc.stderr.read()[-400:]
    rc = proc.wait()
    with _usage_lock:
        _usage[key].update(state="ok" if rc == 0 else "fehler", error="" if rc == 0 else err, dirs=dirs, files=files, bytes=total,
                           top=sorted(top, reverse=True), at=time.strftime("%Y-%m-%d %H:%M:%S"), proc=None)


def usage_start(job_id, job, side):
    path = job["source"] if side == "source" else data_dest(job)
    key = (job_id, side)
    with _usage_lock:
        if (_usage.get(key) or {}).get("state") == "läuft":
            return False
        _usage[key] = {"state": "läuft", "path": path, "files": 0, "bytes": 0, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    threading.Thread(target=_usage_scan, args=(key, path, filter_args(job)), daemon=True).start()
    return True


def usage_view(job_id, side, sub=""):
    with _usage_lock:
        u = dict(_usage.get((job_id, side)) or {})
    u.pop("proc", None)
    dirs = u.pop("dirs", None)
    top = u.pop("top", None)
    out = dict(u, side=side, sub=sub)
    if dirs is not None:
        sub = sub.strip("/")
        pre = sub + "/" if sub else ""
        kids = []
        for d, (b, n) in dirs.items():
            if d and d.startswith(pre) and "/" not in d[len(pre):]:
                kids.append({"name": d[len(pre):], "path": d, "bytes": b, "files": n})
        kids.sort(key=lambda x: -x["bytes"])
        own = dirs.get(sub, [0, 0])
        out.update(children=kids[:200], dir_bytes=own[0], dir_files=own[1],
                   top_files=[{"path": p, "bytes": b} for b, p in (top or []) if not sub or p.startswith(pre)][:50])
    return out


def transfer_hotspots(job_id, job, days=30):
    """Welche Ordner werden am haeufigsten uebertragen? Aus den aufbewahrten Logs der letzten Tage."""
    cut = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    folders, files_, runs = {}, {}, 0
    rx = re.compile(r"INFO\s+: (.+?): Copied \((?:new|replaced existing)\)")
    for h in job.get("history", []):
        if h.get("start", "") < cut or h.get("dry_run") or not h.get("run"):
            continue
        p = run_log_path(job_id, h["run"])
        if not os.path.exists(p):
            continue
        runs += 1
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = rx.search(line)
                if m:
                    path = m.group(1)
                    top = path.split("/", 1)[0] if "/" in path else "/"
                    folders[top] = folders.get(top, 0) + 1
                    files_[path] = files_.get(path, 0) + 1
    return {"runs": runs, "days": days,
            "folders": sorted(({"name": k, "count": v} for k, v in folders.items()), key=lambda x: -x["count"])[:20],
            "files": sorted(({"path": k, "count": v} for k, v in files_.items() if v > 1), key=lambda x: -x["count"])[:20]}


# ---------------------------------------------------------------- Start-Webhooks (seit 1.59.0)
def hook_targets(access=None):
    """Moegliche Ziele fuer Webhooks und Bot: [(wert, bezeichnung)]"""
    jobs = load_jobs()
    out = [("job:" + jid, i18n.t("Aufgabe: {0}", j["name"])) for jid, j in sorted(jobs.items(), key=lambda x: x[1]["name"].lower())
           if access is None or access.job_ok(jid, j)]
    out += [("group:" + gid, i18n.t("Gruppe: {0}", grp["name"])) for gid, grp in sorted(group_store.load().items(), key=lambda x: x[1]["name"].lower())]
    return out


def target_state(target):
    """Status einer Aufgabe oder Gruppe fuer Webhook, Bot und API."""
    kind, _, tid = (target or "").partition(":")
    if kind == "job":
        j = load_jobs().get(tid)
        if not j:
            return None
        return {"type": "job", "id": tid, "name": j["name"], "running": tid in _running, "queued": queue_pos(tid) or None,
                "last_status": j.get("last_status") or "", "last_run": j.get("last_run") or "", "next_run": next_run(tid),
                "targets": [{"label": r["label"], "ok": r["ok"], "on": r["on"]} for r in target_status_view(j)] or None}
    if kind == "group":
        grp = group_store.get(tid)
        if not grp:
            return None
        r = jobgroups.run_state(tid) or {}
        return {"type": "group", "id": tid, "name": grp["name"], "running": r.get("state") == "läuft", "last_status": r.get("state") or "",
                "last_run": r.get("started") or "", "done": len(r.get("done") or []), "total": r.get("total") or len(grp["jobs"]),
                "current": r.get("current") or ""}
    return None


def fire_target(target, action, by):
    """Aktion fuer eine Aufgabe oder Gruppe ausfuehren (Webhook, Bot). Liefert (ok, text, extra)."""
    kind, _, tid = (target or "").partition(":")
    st = target_state(target)
    if not st:
        return False, "Ziel nicht gefunden.", {}
    if action == "status":
        return True, "Status", {}
    if kind == "group":
        if action == "stop":
            return (True, "Gruppe angehalten.", {}) if jobgroups.stop(tid) else (False, "Die Gruppe läuft nicht.", {})
        if action not in ("run", "dry"):
            return False, "Für Gruppen gehen nur run, dry, stop und status.", {}
        ok, text = group_run(tid, by=by, dry=action == "dry")
        return ok, text, {}
    if action == "stop":
        was = tid in _running
        stop_job(tid)
        return was, "Gestoppt." if was else "Die Aufgabe läuft nicht.", {}
    kw = {"dry_run": action == "dry", "by": by, "manual": True}
    if action in ("verify", "restore"):
        kw.update(mode="verify", restore_only=action == "restore")
    r = start_job(tid, **kw)
    if r is False:
        return False, "Die Aufgabe läuft bereits oder konnte nicht starten.", {}
    return True, "Wartet in der Warteschlange." if r == "queued" else "Gestartet.", {"queued": r == "queued", "run": _current_run.get(tid)}


@app.route("/hook/<hid>/<token>", methods=["GET", "POST"])
def hook_call(hid, token):
    """Oeffentlicher Start-Webhook: POST loest aus, GET liefert den Status (oder loest aus, wenn erlaubt)."""
    h = hook_store.check(hid, token)
    if not h:
        time.sleep(0.5)   # Raten bremsen
        return {"ok": False, "error": "Unbekannter Webhook."}, 404
    if not h.get("enabled", True):
        return {"ok": False, "error": "Webhook ist ausgeschaltet."}, 403
    if not hooks.rate_ok(hid):
        return {"ok": False, "error": "Zu viele Aufrufe, bitte kurz warten."}, 429
    action = h.get("action") if h.get("action") in hooks.ACTIONS else "run"
    if request.method == "GET" and not h.get("allow_get"):
        action = "status"
    by = i18n.t("Webhook „{0}“", h.get("name", hid), lang=i18n.default_lang)
    ok, text, extra = fire_target(h.get("target"), action, by)
    if action != "status":
        hook_store.used(hid, _client_ip(), text)
        st = target_state(h.get("target")) or {}
        audit_add("run", "über Webhook " + {"run": "gestartet", "dry": "Testlauf gestartet", "verify": "Prüflauf gestartet",
                                              "restore": "Wiederherstellungs-Test gestartet", "stop": "gestoppt"}.get(action, action),
                  st.get("name", ""), detail=f"{h.get('name', '')} · {_client_ip()} · {text}", user="Webhook")
    return dict({"ok": ok, "action": action, "message": i18n.translate(text), "state": target_state(h.get("target"))}, **extra), (200 if ok else 409)


# ---------------------------------------------------------------- Umgebungen (seit 1.60.0)
PW_POLICY_DEFAULTS = {"pw_min_len": "8", "pw_min_upper": "0", "pw_min_lower": "0", "pw_min_digit": "0", "pw_min_special": "0"}
PW_KINDS = (("pw_min_upper", "Großbuchstaben (mind. {0})", str.isupper), ("pw_min_lower", "Kleinbuchstaben (mind. {0})", str.islower),
            ("pw_min_digit", "Zahlen (mind. {0})", str.isdigit), ("pw_min_special", "Sonderzeichen (mind. {0})", lambda c: not c.isalnum()))


def pw_policy():
    """Kennwortrichtlinie aus den Einstellungen (seit 1.60.2) als Zahlen."""
    s = load_settings()
    out = {}
    for k, d in PW_POLICY_DEFAULTS.items():
        try:
            out[k] = int(s.get(k) or d)
        except ValueError:
            out[k] = int(d)
    out["pw_min_len"] = max(8, out["pw_min_len"])
    return out


def pw_rules_text():
    """Kennwortrichtlinie als Satz für die Hinweise unter Passwortfeldern."""
    p = pw_policy()
    parts = [i18n.t(txt, p[k]) for k, txt, _f in PW_KINDS if p[k]]
    if not parts:
        return i18n.t("Mindestens {0} Zeichen.", p["pw_min_len"])
    return i18n.t("Mindestens {0} Zeichen, darin {1}.", p["pw_min_len"], ", ".join(parts))


def pw_problem(pw):
    """Fehlermeldung, wenn pw die Kennwortrichtlinie nicht erfüllt, sonst None."""
    p = pw_policy()
    miss = [i18n.t("Länge (mind. {0} Zeichen)", p["pw_min_len"])] if len(pw) < p["pw_min_len"] else []
    miss += [i18n.t(txt, p[k]) for k, txt, fn in PW_KINDS if p[k] and sum(1 for c in pw if fn(c)) < p[k]]
    return i18n.t("Das Passwort erfüllt die Kennwortrichtlinie nicht: {0}.", ", ".join(miss)) if miss else None


app.jinja_env.globals["PW_RULES"] = pw_rules_text


@app.get("/env/switch/<eid>")
def env_switch(eid):
    back = request.args.get("back") or "/"
    back = safe_back(back)
    if back.startswith(("/env/", "/settings/environments", "/environments")):
        back = "/"
    if eid == "local":
        session.pop("env", None)
        return redirect(back)
    if not can("envs.view") or not envs.get(eid):
        session["flash"] = i18n.t("Diese Umgebung gibt es nicht.") if can("envs.view") else i18n.t("Keine Berechtigung")
        return redirect("/")
    session["env"] = eid
    return redirect(back)


def env_form_check(f, eid=None):
    name = (f.get("name") or "").strip()[:60]
    url = envs.clean_url(f.get("url"))
    tok = (f.get("token") or "").strip()
    if not name:
        return None, "Bitte einen Namen angeben (z. B. NAS, Büro-PC)."
    if not url:
        return None, "Adresse bitte mit http:// oder https:// angeben, z. B. http://192.168.1.20:8080"
    if any(x.get("name", "").lower() == name.lower() and k != eid for k, x in envs.load().items()):
        return None, "Eine Umgebung mit diesem Namen gibt es schon."
    if (tok or not eid) and not re.match(r"^msk_[0-9a-f]{8}_[A-Za-z0-9_-]{20,}$", tok):
        return None, "API-Key ungültig (Form msk_…). Den Key in der anderen Instanz unter Einstellungen → API erstellen."
    own = request.host_url.rstrip("/")
    if url.rstrip("/") == own:
        return None, "Das ist die Adresse dieser Instanz."
    # Offline-Kopie und Abgleich (seit 1.60.5); fehlen die Felder (aeltere Formulare/API), bleibt der bisherige Stand
    o = {}
    if f.get("opts_form"):
        o = {"offline_copy": bool(f.get("offline_copy")), "copy_areas": [a for a in envs.AREAS if f.get("copy_area_" + a)],
             "sync_every": f.get("sync_every", "5"), "conflict": f.get("conflict", "ask"),
             "sync_on_reconnect": bool(f.get("sync_on_reconnect"))}
    try:
        o = envs.clean_opts(o)
    except ValueError as e:
        return None, str(e)
    return {"name": name, "url": url, "token": tok, "verify": bool(f.get("verify")), "opts": o}, None


@app.route("/environments", methods=["GET", "POST"])
def environments_page():
    """Eigener Punkt „Umgebungen“ in der Seitenleiste (seit 1.60.0): dieselbe Verwaltung wie unter Einstellungen."""
    return environments_settings(standalone=True)


@app.route("/settings/environments", methods=["GET", "POST"])
def environments_settings(standalone=False):
    msg = err = open_dlg = None
    if request.method == "POST":
        if not can("envs.manage"):
            return render_template("denied.html", perm=roles.PERM_LABELS.get("envs.manage")), 403
        f = request.form
        act, eid = f.get("action") or "", f.get("env") or ""
        env = envs.get(eid)
        if act == "test":   # Knopf „Verbindung testen“ im Bearbeiten-Fenster (seit 1.60.5), speichert nichts
            url = envs.clean_url(f.get("url"))
            tok = (f.get("token") or "").strip() or (envs.token(env) if env else "")
            if not url:
                return {"ok": False, "error": i18n.t("Adresse bitte mit http:// oder https:// angeben, z. B. http://192.168.1.20:8080")}
            if not tok:
                return {"ok": False, "error": i18n.t("Bitte den API-Key eintragen.")}
            ok, info = envs.probe(url, tok, bool(f.get("verify")))
            return {"ok": ok, "version": info if ok else "", "message": i18n.t("Verbunden (v{0}).", info) if ok else info}
        if act in ("add", "edit"):
            v, err = env_form_check(f, eid if act == "edit" else None)
            if not err and act == "add":
                eid = envs.create(v["name"], v["url"], v["token"], v["verify"], g.user, **v["opts"])
                ok, info = envs.check(eid)
                audit_add("system", "Umgebung hinzugefügt", v["name"], detail=v["url"])
                if ok:
                    msg = i18n.t("Umgebung „{0}“ hinzugefügt, verbunden (v{1}).", v["name"], info)
                    if envs.refresh_copy_bg(eid):
                        msg += " " + i18n.t("Die komplette Offline-Kopie wird jetzt im Hintergrund geladen.")
                else:
                    msg = i18n.t("Umgebung „{0}“ hinzugefügt, aber noch keine Verbindung: {1}", v["name"], info)
            elif not err and env:
                envs.edit(eid, v["name"], v["url"], v["token"] or None, v["verify"], **v["opts"])
                ok, info = envs.check(eid)
                audit_add("system", "Umgebung geändert", v["name"], detail=v["url"])
                msg = i18n.t("Gespeichert, verbunden (v{0}).", info) if ok else i18n.t("Gespeichert, aber keine Verbindung: {0}", info)
                cur_o = envs.opts(envs.get(eid))
                if ok and cur_o["offline_copy"] and (not envs.get(eid).get("copy_ts") or v["opts"].get("copy_areas") != envs.opts(env)["copy_areas"]):
                    envs.refresh_copy_bg(eid)
                if not cur_o["offline_copy"] and envs.opts(env)["offline_copy"]:
                    envs.drop_copy(eid)
            elif not err:
                err = "Diese Umgebung gibt es nicht."
            if err:
                open_dlg = eid if act == "edit" else "new"
        elif act == "default_env":
            de = f.get("default") or ""
            if de and not envs.get(de):
                err = "Diese Umgebung gibt es nicht."
            else:
                st = load_settings()
                st["env_default"] = de
                save_settings(st)
                audit_add("system", "Standard-Umgebung geändert", (envs.get(de) or {}).get("name") or i18n.t("diese Instanz"))
                msg = "Standard-Umgebung gespeichert. Sie wird nach jeder Anmeldung gewählt."
        elif act == "central_name":
            st = load_settings()
            st["env_central_name"] = (f.get("central_name") or "").strip()[:60]
            save_settings(st)
            msg = "Gespeichert."
        elif not env:
            err = "Diese Umgebung gibt es nicht."
        elif act == "delete":
            envs.delete(eid)
            if session.get("env") == eid:
                session.pop("env", None)
            audit_add("system", "Umgebung entfernt", env["name"], detail=env["url"])
            msg = i18n.t("Umgebung „{0}“ entfernt.", env["name"])
        elif act == "check":
            ok, info = envs.check(eid)
            msg, err = (i18n.t("Verbunden (v{0}).", info), None) if ok else (None, info)
        elif act == "sync":
            r = envs.sync(eid)
            if r["ok"]:
                msg = i18n.t("{0} übertragen, {1} fehlgeschlagen, {2} noch offen.", r["sent"], r["failed"], r["pending"])
                if r.get("conflicts"):
                    msg += " " + i18n.t("{0} Konflikte warten auf deine Entscheidung.", r["conflicts"])
                if r.get("copy_started"):
                    msg += " " + i18n.t("Die Offline-Kopie wird im Hintergrund neu geladen.")
            else:
                err = i18n.t("Keine Verbindung: {0}", r["error"])
        elif act == "refresh":
            if not envs.opts(env)["offline_copy"]:
                err = "Die Offline-Kopie ist für diese Umgebung aus."
            elif envs.copy_running(eid):
                msg = "Die Offline-Kopie wird gerade geladen."
            else:
                ok, info = envs.check(eid)
                if ok:
                    envs.refresh_copy_bg(eid)
                    msg = "Die Offline-Kopie wird im Hintergrund neu geladen."
                else:
                    err = i18n.t("Keine Verbindung: {0}", info)
        elif act == "resolve":
            keep = f.get("keep") if f.get("keep") in ("mine", "theirs") else ""
            if not keep or not envs.resolve(eid, f.get("item") or "", keep):
                err = "Diesen Konflikt gibt es nicht (mehr)."
            else:
                audit_add("system", "Konflikt bei Umgebung entschieden", env["name"],
                          detail=i18n.t("Meine Änderung gesendet") if keep == "mine" else i18n.t("Stand der Umgebung behalten"))
                if keep == "mine":
                    threading.Thread(target=envs.sync, args=(eid,), daemon=True).start()
                    msg = "Deine Änderung wird übertragen."
                else:
                    msg = "Deine Änderung wurde verworfen, die Umgebung behält ihren Stand."
        elif act == "drop":
            n = envs.queue_drop(eid, f.get("item") or None, only_failed=bool(f.get("only_failed")))
            audit_add("system", "Ausstehende Änderungen verworfen", env["name"], detail=str(n))
            msg = i18n.t("{0} Änderungen verworfen.", n)
        elif act == "retry":
            n = envs.queue_retry(eid, f.get("item") or None)
            msg = i18n.t("{0} Änderungen werden erneut übertragen.", n)
            threading.Thread(target=envs.sync, args=(eid,), daemon=True).start()
        else:
            err = "Unbekannte Aktion."
    rows = [envs.view(k, v, with_queue=True) for k, v in sorted(envs.load().items(), key=lambda kv: kv[1].get("name", "").lower())]
    return render_template("environments.html", envs=rows, msg=msg, err=err, cur=session.get("env") or "",
                           central_name=load_settings().get("env_central_name") or "", own_url=request.host_url.rstrip("/"),
                           env_default=envs.default_id(),
                           edit=request.args.get("edit") or "", standalone=standalone, open_dlg=open_dlg or "",
                           areas=[(k, v[0]) for k, v in envs.AREAS.items()], sync_choices=envs.SYNC_CHOICES,
                           base="/environments" if standalone else "/settings/environments")


@app.route("/settings/windows", methods=["GET", "POST"])
def windows_settings():
    """Einstellungen der Windows-Version: Autostart, Erreichbarkeit im Netzwerk, Port, Browser beim Start."""
    if not WINDOWS:
        abort(404)
    s = load_settings()
    msg = err = None
    if request.method == "POST":
        port = (request.form.get("win_port") or "").strip()
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            err = "Port: 1 bis 65535."
        else:
            s.update(win_listen_lan=bool(request.form.get("win_listen_lan")), win_port=str(int(port)),
                     win_open_browser=bool(request.form.get("win_open_browser")))
            save_settings(s)
            want = bool(request.form.get("win_autostart"))
            if want != winplat.autostart_get() and not winplat.autostart_set(want):
                err = ("Den Autostart für alle Benutzer hat der Installer eingerichtet. Ausschalten: Installer erneut "
                       "ausführen und den Haken „Mit Windows starten“ entfernen, oder MirrorSync als Administrator starten."
                       if winplat.autostart_machine() else "Autostart konnte nicht geändert werden.")
            msg = "Gespeichert."
            want_host, want_port = listen_wanted()
            if want_port != LISTEN.get("port") and not port_free(want_host, want_port):
                err = i18n.t("Port {0} ist schon belegt. MirrorSync läuft weiter auf Port {1}.", want_port, LISTEN.get("port"))
                s.update(win_port=str(LISTEN.get("port")))
                save_settings(s)
                want_host, want_port = listen_wanted()
            if (want_host, want_port) != (LISTEN.get("host"), LISTEN.get("port")):
                # Webserver nach der Antwort umstellen, ohne MirrorSync neu zu starten (seit 1.60.1)
                moving = {"port": want_port, "lan": want_host != "127.0.0.1"}
                threading.Timer(0.8, http_rebind, args=(want_host, want_port)).start()
                msg = i18n.t("Gespeichert. MirrorSync ist gleich unter der neuen Adresse erreichbar, die Seite lädt dann neu.")
                return render_template("windows.html", s=load_settings(), msg=msg, err=err, autostart=winplat.autostart_get(),
                                       listen={"host": want_host, "port": want_port}, home=winplat.HOME,
                                       data=os.path.dirname(CONFIG_DIR), edition=winplat.edition(), moving=moving,
                                       urls=listen_urls(want_host, want_port), lan_hint=winplat.local_ips())
    if not err and HTTP.get("error"):
        err, HTTP["error"] = HTTP["error"], ""
    return render_template("windows.html", s=load_settings(), msg=msg, err=err,
                           autostart=winplat.autostart_get(), listen=LISTEN, home=winplat.HOME, data=os.path.dirname(CONFIG_DIR),
                           edition=winplat.edition(), moving=None, urls=listen_urls(), lan_hint=winplat.local_ips())


@app.get("/settings/environments/state")
def environments_state():
    return {"ok": True, "environments": envs.all_views(), "current": session.get("env") or ""}


def _envs_for_nav():
    if not (g.get("user") and can("envs.view")):
        return []
    if "_envs_nav" not in g:
        g._envs_nav = envs.all_views()
    return g._envs_nav


app.jinja_env.globals["ENVS"] = _envs_for_nav
# Zahl am Seitenleisten-Punkt „Umgebungen“: nicht erreichbar, abgelehnt oder mit fehlgeschlagenen Änderungen (seit 1.60.0)
app.jinja_env.globals["ENVS_ALERT"] = lambda: sum(1 for e in _envs_for_nav() if e["online"] is False or e["refused"] or e["failed"]
                                                  or e.get("conflicts"))


@app.route("/settings/webhooks", methods=["GET", "POST"])
def webhooks_settings():
    new = None
    if request.method == "POST":
        f = request.form
        act = f.get("action")
        targets = dict(hook_targets(g.access))
        if act == "create":
            tg, a = f.get("target", ""), f.get("hook_action", "run")
            if tg not in targets:
                session["flash_err"] = "Bitte eine Aufgabe oder Gruppe wählen."
            elif a not in hooks.ACTIONS or (tg.startswith("group:") and a not in ("run", "dry", "stop", "status")):
                session["flash_err"] = "Diese Aktion geht hier nicht."
            else:
                hid, token = hook_store.create(f.get("name") or targets[tg], tg, a, g.user, allow_get="allow_get" in f)
                session["hook_new"] = {"id": hid, "token": token}
                audit_add("system", "Start-Webhook angelegt", f.get("name") or targets[tg], detail=f"{tg} · {a}")
        elif act in ("delete", "toggle", "regen", "getmode"):
            hid = f.get("id", "")
            h = hook_store.load().get(hid)
            if not h:
                abort(404)
            if act == "delete":
                hook_store.delete(hid)
                audit_add("system", "Start-Webhook gelöscht", h.get("name", hid))
            elif act == "toggle":
                hook_store.update(hid, enabled=not h.get("enabled", True))
            elif act == "getmode":
                hook_store.update(hid, allow_get=not h.get("allow_get"))
            else:
                token = hook_store.regenerate(hid)
                session["hook_new"] = {"id": hid, "token": token}
                audit_add("system", "Start-Webhook: neuer Token", h.get("name", hid))
        return redirect(url_for("webhooks_settings"))
    new = session.pop("hook_new", None)
    names = dict(hook_targets())
    base = (load_settings().get("public_url") or os.environ.get("PUBLIC_URL") or request.host_url).rstrip("/")
    rows = [dict(h, id=hid, target_name=names.get(h.get("target"), h.get("target")),
                 url=f"{base}/hook/{hid}/{new['token']}" if new and new["id"] == hid else f"{base}/hook/{hid}/{h.get('hint', '')}…")
            for hid, h in sorted(hook_store.load().items(), key=lambda x: x[1].get("name", "").lower())]
    return render_template("hooks.html", hooks=rows, targets=hook_targets(g.access), new=new, base=base,
                           err=session.pop("flash_err", None))


# ---------------------------------------------------------------- Telegram- und Discord-Bot (seit 1.59.0)
BOT_SECRETS = ("bot_tg_token", "bot_dc_token")


@app.route("/settings/bot", methods=["GET", "POST"])
def bot_settings():
    s = load_settings()
    msg = err = None
    if request.method == "POST":
        f = request.form
        act = f.get("action") or "save"
        if act in ("save", "test", "register"):
            chats, users_ = bot.chat_ids(f.get("bot_tg_chats")), bot.chat_ids(f.get("bot_dc_users"))
            pk = (f.get("bot_dc_public_key") or "").strip()
            if pk and not re.fullmatch(r"[0-9a-fA-F]{64}", pk):
                err = "Discord: Der Public Key hat 64 Hex-Zeichen (Developer Portal → General Information)."
            elif "bot_tg_enabled" in f and not (f.get("bot_tg_token") or s.get("bot_tg_token") or ("bot_tg_use_notify" in f and s.get("telegram_token"))):
                err = "Telegram: Bitte den Bot-Token angeben (von @BotFather)."
            else:
                s.update(bot_tg_enabled="bot_tg_enabled" in f, bot_tg_chats=", ".join(chats), bot_tg_use_notify="bot_tg_use_notify" in f,
                         bot_allow_run="bot_allow_run" in f, bot_dc_enabled="bot_dc_enabled" in f, bot_dc_app_id=(f.get("bot_dc_app_id") or "").strip()[:30],
                         bot_dc_public_key=pk.lower(), bot_dc_users=", ".join(users_), bot_dc_guild=(f.get("bot_dc_guild") or "").strip()[:30],
                         bot_dc_private="bot_dc_private" in f)
                for k in BOT_SECRETS:
                    if (f.get(k) or "").strip():
                        s[k] = f.get(k).strip()
                    elif f"{k}_clear" in f:
                        s[k] = ""
                save_settings(s)
                bot.restart()
                audit_add("settings", "Bot-Einstellungen gespeichert", "Bot")
                msg = "Gespeichert."
                if act == "test":
                    ok, text = bot.test_telegram(s, s)
                    (msg, err) = (i18n.t(text), None) if ok else (None, i18n.t("Telegram: {0}", text))
                elif act == "register":
                    ok, text = bot.discord_register(s)
                    (msg, err) = (i18n.t(text), None) if ok else (None, text)
    view = {k: v for k, v in s.items() if k.startswith("bot_") and k not in BOT_SECRETS}
    view.update({k + "_set": bool(s.get(k)) for k in BOT_SECRETS})
    base = (s.get("public_url") or os.environ.get("PUBLIC_URL") or request.host_url).rstrip("/")
    return render_template("bot.html", b=view, st=bot.status(), msg=msg, err=err, endpoint=base + "/bot/discord",
                           notify_tg=bool(s.get("telegram_token")), https=base.startswith("https://"))


@app.post("/bot/discord")
def bot_discord():
    """Interactions Endpoint fuer Discord (Slash-Befehl /mirrorsync). Oeffentlich, jede Anfrage ist signiert."""
    s = load_settings()
    if not s.get("bot_dc_enabled") or not s.get("bot_dc_public_key"):
        return {"error": "Discord-Bot ist ausgeschaltet."}, 404
    body = request.get_data(cache=False)
    if not bot.discord_verify(s["bot_dc_public_key"], request.headers.get("X-Signature-Ed25519", ""),
                              request.headers.get("X-Signature-Timestamp", ""), body):
        return {"error": "invalid request signature"}, 401
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        return {"error": "bad json"}, 400
    return bot.discord_interaction(data)


# ---------------------------------------------------------------- Einrichtungs-Assistent (seit 1.59.0)
WIZ_STEPS = ("start", "remotes", "job", "notify", "test")


@app.route("/welcome", methods=["GET", "POST"])
def welcome_page():
    """Schritt fuer Schritt: Speicherort, erste Aufgabe, Benachrichtigung, Testlauf."""
    step = request.args.get("step", "start")
    step = step if step in WIZ_STEPS else "start"
    session["wizard_seen"] = True
    if request.args.get("close"):
        session.pop("wizard", None)
        return redirect(url_for("index"))
    session["wizard"] = step
    err, form = None, {}
    jobs = load_jobs()
    if request.method == "POST" and step == "job":
        if not g.access.has("jobs.create"):
            abort(403)
        f = request.form
        form = {k: (f.get(k) or "").strip() for k in ("name", "source", "dest", "when", "time", "weekday")}
        data = {"name": form["name"], "source": form["source"], "dest": form["dest"], "enabled": True,
                "include_source_dir": bool(f.get("include_source_dir")), "no_delete": bool(f.get("no_delete"))}
        tm = form["time"] if re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", form["time"] or "") else "03:00"
        h, m = tm.split(":")
        if form["when"] == "daily":
            data.update(trigger="time", schedule=f"{int(m)} {int(h)} * * *")
        elif form["when"] == "weekly":
            wd = _int(form["weekday"], 1, 0, 6)
            data.update(trigger="time", schedule=f"{int(m)} {int(h)} * * {wd}")
        else:
            data.update(trigger="manual")
        try:
            pub = api._save_job(None, data)
        except api.ApiError as e:
            err = e.msg if hasattr(e, "msg") else str(e)
        else:
            session["wizard_job"] = pub["id"]
            audit_add("job", "angelegt", pub["name"], detail="Einrichtungs-Assistent")
            return redirect(url_for("welcome_page", step="notify"))
    remotes = [r for r in list_remotes() if g.access.remote_ok(r["name"])]
    st = load_settings()
    chans = [c for c in notify.CHANNELS if st.get(f"{c}_enabled")]
    wj = session.get("wizard_job")
    wjob = jobs.get(wj) if wj else None
    if not wjob:
        vis = [(jid, j) for jid, j in jobs.items() if g.access.job_ok(jid, j)]
        if vis:
            wj, wjob = vis[-1]
    return render_template("welcome.html", step=step, steps=WIZ_STEPS, remotes=remotes, n_jobs=len(jobs), chans=chans, err=err, form=form,
                           wjob=dict(wjob, id=wj, last=(wjob.get("history") or [{}])[0]) if wjob else None, notify_when=st.get("when", "fail"))


# ---------------------------------------------------------------- Aufgaben-Gruppen (seit 1.59.0)
def group_run(gid, by="Web", dry=False, manual=True, allowed=None):
    """Gruppe starten. Liefert (ok, text)."""
    grp = group_store.get(gid)
    if not grp:
        return False, "Gruppe nicht gefunden."
    jobs = load_jobs()
    names = {jid: j["name"] for jid, j in jobs.items()}

    def go(jid, d, label):
        return start_job(jid, dry_run=d, by=label, manual=manual, solo=True)

    def status(jid):
        return (load_jobs().get(jid) or {}).get("last_status") or ""
    return jobgroups.start(gid, grp, go, status, lambda jid: jid in _running or bool(queue_pos(jid)), names, by=by, dry=dry,
                           allowed=allowed)


def group_scheduled(gid):
    if maintenance_state():
        return
    group_run(gid, by="Zeitplan", manual=False)


def groups_view(access=None):
    """Gruppen mit Aufgabennamen und Laufstatus, nur sichtbare Aufgaben."""
    jobs = load_jobs()
    out = []
    for gid, grp in sorted(group_store.load().items(), key=lambda x: x[1]["name"].lower()):
        members = [{"id": jid, "name": jobs[jid]["name"], "status": jobs[jid].get("last_status") or "", "running": jid in _running}
                   for jid in grp["jobs"] if jid in jobs and (access is None or access.job_ok(jid, jobs[jid]))]
        nxt = _next_time("_grp:" + gid)
        out.append(dict(grp, id=gid, members=members, run=jobgroups.run_state(gid), next=nxt.strftime("%d.%m.%Y %H:%M") if nxt else "",
                        schedule_text=cron_text(grp["schedule"]) if grp["schedule"] else ""))
    return out


def group_from_form(f, old=None):
    """Formular bzw. API-Daten -> (gruppe, fehler)."""
    jobs = load_jobs()
    ids = f.getlist("jobs") if hasattr(f, "getlist") else (f.get("jobs") or [])
    if isinstance(ids, str):
        ids = [x for x in re.split(r"[\s,]+", ids) if x]
    old = old or {}
    form = hasattr(f, "getlist")
    on = lambda k: (f.get(k) not in (None, "", False, "0", "false", "off")) if (form or k in f) else bool(old.get(k))
    if not form and "jobs" not in f:
        ids = old.get("jobs") or []
    grp = jobgroups.clean(dict(old, name=f.get("name", old.get("name", "")), jobs=ids, mode=f.get("mode", old.get("mode")),
                               stop_on_error=on("stop_on_error"), dry=on("dry"), schedule=f.get("schedule", old.get("schedule", "")),
                               description=f.get("description", old.get("description", ""))))
    if not str(f.get("name", old.get("name", "")) or "").strip():
        return grp, "Bitte einen Namen angeben."
    bad = [j for j in grp["jobs"] if j not in jobs]
    if bad:
        return grp, i18n.t("Unbekannte Aufgabe: {0}", ", ".join(bad))
    if has_request_context() and any(not g.access.job_ok(j, jobs[j]) for j in grp["jobs"]):
        return grp, "Deine Rolle darf nicht alle gewählten Aufgaben sehen."
    if not grp["jobs"]:
        return grp, "Bitte mindestens eine Aufgabe wählen."
    if grp["schedule"]:
        try:
            CronTrigger.from_crontab(grp["schedule"], timezone=TZ)
        except ValueError:
            return grp, "Zeitplan: ungültiger Cron-Ausdruck (z. B. 0 3 * * *)."
    return grp, None


@app.get("/jobgroups")
def jobgroups_page():
    jobs = load_jobs()
    visible = sorted(((jid, j) for jid, j in jobs.items() if g.access.job_ok(jid, j)), key=lambda x: x[1]["name"].lower())
    edit = request.args.get("edit", "")
    grp = group_store.get(edit) if edit else None
    if edit == "new":
        grp = jobgroups.clean({"name": ""})
    return render_template("jobgroups.html", groups=groups_view(g.access), all_jobs=[{"id": a, "name": b["name"]} for a, b in visible],
                           edit=edit if grp else "", grp=grp, msg=session.pop("flash", None), err=session.pop("flash_err", None),
                           auto_refresh=any((x.get("run") or {}).get("state") == "läuft" for x in groups_view(g.access)) and not edit)


@app.post("/jobgroups/save")
@app.post("/jobgroups/<gid>/save")
def jobgroup_save(gid=None):
    old = group_store.get(gid) if gid else None
    if gid and old is None:
        abort(404)
    grp, err = group_from_form(request.form, old)
    if err:
        session["flash_err"] = i18n.t(err)
        return redirect(url_for("jobgroups_page", edit=gid or "new"))
    if not gid:
        gid = jobgroups.new_id(grp["name"], group_store.load())
    group_store.put(gid, grp)
    audit_add("jobgroup", "gespeichert", grp["name"], detail=", ".join(grp["jobs"]))
    schedule_all()
    session["flash"] = i18n.t("Gruppe „{0}“ gespeichert.", grp["name"])
    return redirect(url_for("jobgroups_page"))


@app.post("/jobgroups/<gid>/delete")
def jobgroup_delete(gid):
    grp = group_store.get(gid) or abort(404)
    group_store.delete(gid)
    audit_add("jobgroup", "gelöscht", grp["name"])
    schedule_all()
    session["flash"] = i18n.t("Gruppe „{0}“ gelöscht.", grp["name"])
    return redirect(url_for("jobgroups_page"))


@app.post("/jobgroups/<gid>/run")
def jobgroup_run(gid):
    grp = group_store.get(gid) or abort(404)
    dry = request.form.get("dry") == "1"
    jobs = load_jobs()
    ok, text = group_run(gid, by=g.user or "Web", dry=dry, allowed=lambda jid: g.access.job_ok(jid, jobs.get(jid)))
    session["flash" if ok else "flash_err"] = i18n.t(text)
    audit_add("jobgroup", "Testlauf gestartet" if dry else "gestartet", grp["name"]) if ok else None
    return redirect(request.form.get("next") if request.form.get("next") in ("/", "/jobgroups") else url_for("jobgroups_page"))


@app.post("/jobgroups/<gid>/stop")
def jobgroup_stop(gid):
    group_store.get(gid) or abort(404)
    session["flash"] = "Gruppe angehalten: Die laufende Aufgabe läuft zu Ende, weitere starten nicht." if jobgroups.stop(gid) else "Die Gruppe läuft nicht."
    return redirect(url_for("jobgroups_page"))


# ---------------------------------------------------------------- Speicherverbrauch ueber die Zeit (seit 1.59.0)
USAGE_TRACK = ("off", "run", "daily", "weekly")
USAGE_MAX_POINTS = 730
_usage_meas = {}      # job_id -> {"state": "läuft"|"ok"|"fehler", "started", "error"}
_usage_meas_lock = threading.Lock()


def usage_track_of(job):
    v = (job or {}).get("usage_track")
    return v if v in USAGE_TRACK else "off"


def usage_history(job_id):
    """{ziel_id: {"dest", "label", "pts": [[unix, bytes, files], ...]}}"""
    try:
        data = json.loads(DB.meta("usage_hist:" + job_id) or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def usage_targets(job):
    """Alle Ziele, die gemessen werden: Hauptziel (bei Verschluesselung entschluesselt) und eingeschaltete weitere Ziele."""
    out = [("main", i18n.t("Hauptziel"), data_dest(job))]
    for t in extra_targets(job):
        if t["on"]:
            out.append((t["id"], target_label(t), effective_dest(target_job(job, t))))
    return out


def measure_usage(job_id, by="Zeitplan"):
    """Groesse aller Ziele mit rclone size messen und im Verlauf speichern (im Hintergrund aufrufen)."""
    job = load_jobs().get(job_id)
    if not job:
        return {"ok": False, "error": "Aufgabe nicht gefunden."}
    with _usage_meas_lock:
        if (_usage_meas.get(job_id) or {}).get("state") == "läuft":
            return {"ok": False, "error": "Messung läuft schon."}
        _usage_meas[job_id] = {"state": "läuft", "started": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by}
    errors, now = [], int(time.time())
    hist = usage_history(job_id)
    for tid, label, dest in usage_targets(job):
        rc, out = rclone("size", "--json", dest, timeout=7200)
        if rc != 0:
            errors.append(f"{label}: {out[-200:]}")
            continue
        try:
            d = json.loads(out or "{}")
        except ValueError:
            errors.append(f"{label}: unerwartete Antwort von rclone")
            continue
        h = hist.setdefault(tid, {"pts": []})
        h.update(dest=dest, label=label)
        h["pts"] = (h.get("pts") or []) + [[now, int(d.get("bytes") or 0), int(d.get("count") or 0)]]
        h["pts"] = h["pts"][-USAGE_MAX_POINTS:]
    keep = {t[0] for t in usage_targets(job)}
    for tid in list(hist):   # entfernte Ziele: Verlauf noch 90 Tage behalten
        if tid not in keep and (not hist[tid].get("pts") or now - hist[tid]["pts"][-1][0] > 90 * 86400):
            hist.pop(tid)
    DB.set_meta("usage_hist:" + job_id, json.dumps(hist))
    res = {"state": "fehler" if errors else "ok", "error": "; ".join(errors)[:1000], "done": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by}
    with _usage_meas_lock:
        _usage_meas[job_id] = res
    return dict(res, ok=not errors)


def measure_usage_bg(job_id, by="Zeitplan"):
    with _usage_meas_lock:
        if (_usage_meas.get(job_id) or {}).get("state") == "läuft":
            return False
    threading.Thread(target=measure_usage, args=(job_id, by), daemon=True).start()
    return True


def usage_due_for(job_id, job):
    when = usage_track_of(job)
    if when == "off":
        return False
    if when == "run":
        return True
    last = 0
    for v in usage_history(job_id).values():
        if v.get("pts"):
            last = max(last, v["pts"][-1][0])
    return time.time() - last > (20 * 3600 if when == "daily" else int(6.5 * 86400))


def usage_hist_view(job_id, job):
    """Daten fuer Diagramm und Tabelle."""
    hist = usage_history(job_id)
    names = {tid: label for tid, label, _ in usage_targets(job)}
    series = []
    for tid, h in hist.items():
        pts = h.get("pts") or []
        if not pts:
            continue
        last = pts[-1]

        def ago(days):
            lim = last[0] - days * 86400
            older = [p for p in pts if p[0] <= lim]
            return (last[1] - older[-1][1]) if older else None
        series.append({"id": tid, "label": names.get(tid) or h.get("label") or tid, "dest": h.get("dest", ""), "active": tid in names,
                       "pts": pts, "bytes": last[1], "files": last[2], "at": time.strftime("%d.%m.%Y %H:%M", time.localtime(last[0])),
                       "d7": ago(7), "d30": ago(30), "bytes_text": human_bytes(last[1])})
    series.sort(key=lambda x: (x["id"] != "main", not x["active"], x["label"].lower()))
    return series


@app.route("/job/<job_id>/storage", methods=["GET", "POST"])
def job_storage(job_id):
    """Speicherverbrauch der Ziele ueber die Zeit als Diagramm (seit 1.59.0)."""
    jobs = load_jobs()
    job = jobs.get(job_id) or abort(404)
    if request.method == "POST":
        act = request.form.get("action")
        if act == "measure":
            if not g.access.has("jobs.preview"):
                abort(403)
            session["flash"] = "Messung gestartet. Je nach Größe des Ziels dauert sie etwas." if measure_usage_bg(job_id, g.user or "Web") \
                else "Es läuft schon eine Messung."
        elif act == "track":
            if not g.access.has("jobs.edit"):
                abort(403)
            v = request.form.get("usage_track")
            update_job(job_id, usage_track=v if v in USAGE_TRACK else "off")
            session["flash"] = "Gespeichert."
        elif act == "clear":
            if not g.access.has("jobs.edit"):
                abort(403)
            DB.set_meta("usage_hist:" + job_id, "{}")
            session["flash"] = "Verlauf gelöscht."
        return redirect(url_for("job_storage", job_id=job_id))
    with _usage_meas_lock:
        meas = dict(_usage_meas.get(job_id) or {})
    return render_template("storage.html", job=job, job_id=job_id, series=usage_hist_view(job_id, job), meas=meas,
                           track=usage_track_of(job), msg=session.pop("flash", None), auto_refresh=meas.get("state") == "läuft")


@app.route("/job/<job_id>/usage", methods=["GET", "POST"])
def job_usage(job_id):
    job = load_jobs().get(job_id) or abort(404)
    side = "dest" if (request.values.get("side") == "dest") else "source"
    if request.method == "POST":
        started = usage_start(job_id, job, side)
        if request.headers.get("Accept", "").startswith("application/json"):
            return {"ok": True, "started": started}
        return redirect(url_for("job_usage", job_id=job_id, side=side))
    view = usage_view(job_id, side, request.args.get("path", ""))
    if request.headers.get("Accept", "").startswith("application/json"):
        return dict(view, ok=True, hotspots=transfer_hotspots(job_id, job) if request.args.get("hotspots") else None)
    return render_template("usage.html", job=dict(job, dest=effective_dest(job)), job_id=job_id, u=view, side=side,
                           hot=transfer_hotspots(job_id, job), auto_refresh=view.get("state") == "läuft")


# ---------------------------------------------------------------- Doppelte Dateien finden (seit 1.58.0)
_dupes = {}           # (job_id, seite) -> Ergebnis
DUPES_MAX_GROUPS = 500


def _dupes_scan(key, path, flt, mode, min_bytes):
    """Dateien auflisten, nach Groesse (und Name) gruppieren; mode=hash prueft Kandidaten per MD5/SHA-1 (zur Not per Download)."""
    by_size, files = {}, 0
    proc = subprocess.Popen(["rclone", "--config", RCLONE_CONF, "lsf", "-R", "--files-only", "--format", "sp", "--separator", "\t",
                             *flt, path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    with _usage_lock:
        _dupes[key]["proc"] = proc
    for line in proc.stdout:
        size, _, p = line.rstrip("\n").partition("\t")
        try:
            n = int(size)
        except ValueError:
            continue
        files += 1
        if n >= min_bytes and n > 0:
            k = (n, p.rsplit("/", 1)[-1].lower()) if mode == "name" else n
            by_size.setdefault(k, []).append(p)
        if files % 5000 == 0:
            with _usage_lock:
                _dupes[key].update(files=files)
    err = proc.stderr.read()[-400:]
    rc = proc.wait()
    if rc != 0:
        with _usage_lock:
            _dupes[key].update(state="fehler", error=err, proc=None)
        return
    cand = {k: v for k, v in by_size.items() if len(v) > 1}
    groups = []
    if mode == "hash" and cand:
        paths = sorted({p for v in cand.values() for p in v})
        need = sum((k if isinstance(k, int) else k[0]) * len(v) for k, v in cand.items())
        with _usage_lock:
            _dupes[key].update(phase="hash", candidates=len(paths), candidate_bytes=need)
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt", encoding="utf-8") as tf:
            tf.write("\n".join(paths) + "\n")
            lst = tf.name
        hashes = {}
        try:
            for extra in ([], ["--download"]):   # ohne Pruefsumme im Speicher: Kandidaten herunterladen und selbst rechnen
                if _dupes[key].get("stop"):
                    break
                pr = subprocess.Popen(["rclone", "--config", RCLONE_CONF, "hashsum", "md5", *extra, "--files-from-raw", lst, path],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
                with _usage_lock:
                    _dupes[key]["proc"] = pr
                out, e2 = pr.communicate()
                for ln in out.splitlines():
                    h, _, p = ln.partition("  ")
                    if h and p and not h.startswith("UNSUPPORTED") and len(h) >= 16:
                        hashes[p] = h
                if hashes:
                    break
        finally:
            os.unlink(lst)
        for k, v in cand.items():
            size = k if isinstance(k, int) else k[0]
            same = {}
            for p in v:
                if p in hashes:
                    same.setdefault(hashes[p], []).append(p)
            for h, ps in same.items():
                if len(ps) > 1:
                    groups.append({"size": size, "paths": sorted(ps), "hash": h})
    else:
        for k, v in cand.items():
            size = k if isinstance(k, int) else k[0]
            groups.append({"size": size, "paths": sorted(v)})
    for gr in groups:
        gr["count"] = len(gr["paths"])
        gr["wasted"] = gr["size"] * (gr["count"] - 1)
    groups.sort(key=lambda x: -x["wasted"])
    with _usage_lock:
        _dupes[key].update(state="ok", files=files, groups=groups[:DUPES_MAX_GROUPS], n_groups=len(groups),
                           wasted=sum(x["wasted"] for x in groups), dup_files=sum(x["count"] - 1 for x in groups),
                           at=time.strftime("%Y-%m-%d %H:%M:%S"), proc=None, phase="")


def dupes_start(job_id, job, side, mode="hash", min_bytes=1024):
    path = job["source"] if side == "source" else data_dest(job)
    key = (job_id, side)
    mode = mode if mode in ("hash", "size", "name") else "hash"
    with _usage_lock:
        if (_dupes.get(key) or {}).get("state") == "läuft":
            return False
        _dupes[key] = {"state": "läuft", "path": path, "files": 0, "mode": mode, "min_bytes": min_bytes, "phase": "list",
                       "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    threading.Thread(target=_dupes_scan, args=(key, path, filter_args(job), mode, min_bytes), daemon=True).start()
    return True


def dupes_view(job_id, side):
    with _usage_lock:
        d = dict(_dupes.get((job_id, side)) or {})
    d.pop("proc", None)
    return dict(d, side=side)


@app.route("/job/<job_id>/duplicates", methods=["GET", "POST"])
def job_duplicates(job_id):
    job = load_jobs().get(job_id) or abort(404)
    side = "dest" if request.values.get("side") == "dest" else "source"
    wants_json = request.headers.get("Accept", "").startswith("application/json")
    if request.method == "POST":
        if request.form.get("action") == "stop":
            with _usage_lock:
                d = _dupes.get((job_id, side)) or {}
                d["stop"] = True
                if d.get("proc"):
                    d["proc"].kill()
            return {"ok": True} if wants_json else redirect(url_for("job_duplicates", job_id=job_id, side=side))
        mb = str(request.form.get("min_kb", "1")).strip()
        min_bytes = int(float(mb.replace(",", ".")) * 1024) if re.match(r"^\d+([.,]\d+)?$", mb) else 1024
        started = dupes_start(job_id, job, side, request.form.get("mode", "hash"), min_bytes)
        if wants_json:
            return {"ok": True, "started": started}
        return redirect(url_for("job_duplicates", job_id=job_id, side=side))
    view = dupes_view(job_id, side)
    if wants_json:
        return dict(view, ok=True)
    return render_template("dupes.html", job=dict(job, dest=effective_dest(job)), job_id=job_id, d=view, side=side,
                           auto_refresh=view.get("state") == "läuft")


# ---------------------------------------------------------------- Statistik pro Monat
@app.get("/stats")
def stats_page():
    jobs = load_jobs()
    vis = lambda jid: g.access.job_ok(jid, jobs.get(jid) or {"owner": ""}) if jid in jobs else g.access.admin
    data = monitor.months(24, vis)
    if request.headers.get("Accept", "").startswith("application/json"):
        return {"ok": True, "months": data, "volume": monitor.volume_state()}
    return render_template("stats.html", months=data, vol=monitor.volume_state(), hb=human_bytes)


app.jinja_env.filters["hbytes"] = human_bytes


# ---------------------------------------------------------------- Health und Prometheus
def _monitor_access():
    """Zugriff auf /health/jobs und /metrics: angemeldet, API-Key (Header oder ?key=) oder freigegeben ohne Anmeldung.
    Liefert (sichtbar-funktion, None) oder (None, antwort)."""
    s = load_settings()
    tok = request.args.get("key", "").strip()
    hdr = request.headers.get("Authorization", "")
    if tok and not hdr:
        request.environ["HTTP_AUTHORIZATION"] = "Bearer " + tok
        hdr = "Bearer " + tok
    if hdr or request.headers.get("X-API-Key"):
        resp = api.authenticate()
        if resp is not None:
            return None, resp
        if not (g.access.has("system.monitor") or g.access.has("jobs.view")):
            return None, ({"error": i18n.t("Dem Key fehlt das Recht „{0}“ ({1}).", roles.PERM_LABELS.get("system.monitor"), "system.monitor")}, 403)
        return (lambda jid, j: g.access.job_ok(jid, j)), None
    name, u = current_user()
    if name:
        acc = make_access(name, u["role"])
        if acc.has("jobs.view") or acc.has("system.monitor"):
            return (lambda jid, j: acc.job_ok(jid, j)), None
    if s.get("monitor_public"):
        return None, None
    return None, ({"error": i18n.t("Anmeldung nötig: API-Key als Header Authorization: Bearer msk_… oder ?key=msk_…, "
                                   "oder unter Einstellungen → Allgemein → Überwachung ohne Anmeldung freigeben.")}, 401)


@app.get("/health/jobs")
@app.get("/health/jobs/<job>")
def health_jobs(job=None):
    vis, deny = _monitor_access()
    if deny:
        return deny
    data = monitor.health(vis, job or request.args.get("job") or None)
    code = 200 if data["ok"] or request.args.get("always200") else 503
    if request.args.get("format") == "text":
        return flask.Response(("OK: " if data["ok"] else "FEHLER: ") + data["summary"] + "\n", status=code, mimetype="text/plain")
    return data, code


@app.get("/metrics")
def metrics():
    vis, deny = _monitor_access()
    if deny:
        return deny
    return flask.Response(monitor.metrics(vis), mimetype="text/plain; version=0.0.4")


# ---------------------------------------------------------------- Wochenbericht
REPORT_CHANNELS = ("webhook", "smtp", "telegram", "apprise")


REPORT_PARTS = ("jobs", "errors", "checks", "space", "volume", "events")


def report_parts(s=None):
    s = s or load_settings()
    p = s.get("report_parts")
    return [x for x in p if x in REPORT_PARTS] if isinstance(p, list) else list(REPORT_PARTS)


def report_start(s=None, now=None):
    """Beginn des Berichtszeitraums: feste Anzahl Tage oder seit dem letzten Bericht (seit 1.61.0)."""
    s = s or load_settings()
    now = now or datetime.datetime.now()
    days = _int(s.get("report_period"), 7, 1, 31)
    if s.get("report_mode") == "since":
        try:
            last = datetime.datetime.strptime((s.get("report_last") or {}).get("at") or "", "%Y-%m-%d %H:%M:%S")
            if last < now:
                return max(last, now - datetime.timedelta(days=92))
        except ValueError:
            pass
    return now - datetime.timedelta(days=days)


def build_report(days=7, now=None, start=None, parts=None):
    L = i18n.default_lang
    t = lambda x, *a: i18n.t(x, *a, lang=L)
    now = now or datetime.datetime.now()
    start = start or now - datetime.timedelta(days=days)
    parts = REPORT_PARTS if parts is None else parts
    cut = start.strftime("%Y-%m-%d %H:%M:%S")
    tot = {"runs": 0, "ok": 0, "fail": 0, "bytes": 0, "duration": 0}
    lines, errs, hints, per_job = [], [], [], []
    for jid, j in sorted(load_jobs().items(), key=lambda kv: kv[1].get("name", "").lower()):
        hs = [h for h in j.get("history", []) if h.get("start", "") >= cut and not h.get("dry_run") and h.get("mode") != "verify"]
        if not hs and not j.get("enabled"):
            continue
        n = len(hs)
        ok = sum(1 for h in hs if h.get("status") == "ok")
        fail = sum(1 for h in hs if h.get("status") in ("fehler", "abgebrochen"))
        b = sum(int(h.get("bytes") or 0) for h in hs)
        d = sum(int(h.get("duration") or 0) for h in hs)
        for k, v in (("runs", n), ("ok", ok), ("fail", fail), ("bytes", b), ("duration", d)):
            tot[k] += v
        per_job.append({"id": jid, "name": j["name"], "runs": n, "ok": ok, "fail": fail, "bytes": b, "duration": d})
        if not n:
            lines.append("• " + t("{0}: keine Läufe", j["name"]))
            continue
        line = "• " + t("{0}: {1} Läufe, {2} ok", j["name"], n, ok)
        if fail:
            line += ", " + t("{0} mit Fehler", fail)
        lines.append(line + ", " + human_bytes(b))
        bad = next((h for h in hs if h.get("status") in ("fehler", "abgebrochen")), None)
        if bad:
            msg = ""
            p = run_log_path(jid, bad.get("run") or "")
            if bad.get("run") and os.path.exists(p):
                e = notify.summarize_log(p)[2]
                msg = e[-1][:200] if e else ""
            if not msg and (bad.get("verify") or {}).get("result") in ("diff", "error"):
                msg = t("Prüflauf: {0}", verify_text(bad["verify"]))
            if not msg and (bad.get("restore") or {}).get("result") in ("fail", "error"):
                msg = restore_text(bad["restore"])
            errs.append("• " + f"{j['name']} ({datefmt.message(bad['start'][:16])})" + (f": {msg}" if msg else ""))
        if j.get("delete_hold") and "checks" in parts:
            hints.append("🛑 " + t("{0}: wartet auf Freigabe ({1} % würden gelöscht)", j["name"], int(j["delete_hold"].get("pct") or 0)))
        v = [h["verify"] for h in hs if h.get("verify")] if "checks" in parts else []
        if v:
            good = sum(1 for x in v if x.get("result") == "ok")
            hints.append("🔎 " + t("{0}: {1} von {2} Prüfläufen 1:1 gleich", j["name"], good, len(v)))
        rts = [h["restore"] for h in j.get("history", []) if h.get("start", "") >= cut and h.get("restore")] if "checks" in parts else []
        if rts:
            good = sum(1 for x in rts if x.get("result") == "ok")
            hints.append("♻ " + t("{0}: {1} von {2} Wiederherstellungs-Tests bestanden", j["name"], good, len(rts)))
        sp = j.get("dest_space") or {}
        if sp.get("free") is not None and sp.get("total") and "space" in parts:
            pct = sp["free"] * 100 / sp["total"]
            if pct < 10:
                hints.append("💽 " + t("{0}: am Ziel nur noch {1} frei ({2} %)", j["name"], human_bytes(sp["free"]), int(pct)))
    vol = monitor.volume_state() if "volume" in parts else None
    if vol:
        hints.append("📶 " + t("Datenvolumen {0}: {1} von {2} ({3} %)", vol["month"], human_bytes(vol["used"]), human_bytes(vol["limit"]), int(vol["pct"])))
    if "events" in parts:   # Ereignisse aus der Glocke: Anmeldefehler, Sperren, Updates, Sicherungen (seit 1.61.0)
        cnt = {}
        for r in bell.all_rows(since=cut):
            if r["kind"] in ("login_fail", "account_lock", "ip_block", "update_available", "backup_fail", "selfheal", "cond_skip"):
                cnt[r["kind"]] = cnt.get(r["kind"], 0) + 1
        labels = {"login_fail": "Fehlgeschlagene Anmeldungen", "account_lock": "Gesperrte Konten", "ip_block": "Gesperrte IP-Adressen",
                  "update_available": "Update-Hinweise", "backup_fail": "Fehlgeschlagene Sicherungen", "selfheal": "Selbstheilungen",
                  "cond_skip": "Ausgelassene Starts (Startbedingung)"}
        for k, n in cnt.items():
            hints.append("🔔 " + t(labels[k]) + f": {n}")
    if "jobs" not in parts:
        lines = []
    if "errors" not in parts:
        errs = []
    period = f"{start:%d.%m.}–{now:%d.%m.%Y}"
    values = {"zeitraum": period, "laeufe": str(tot["runs"]), "ok_anzahl": str(tot["ok"]), "fehler_anzahl": str(tot["fail"]),
              "daten": human_bytes(tot["bytes"]), "dauer": notify._dur(tot["duration"]), "liste": "\n".join(lines),
              "fehler_liste": ("\n\n" + t("Fehler:") + "\n" + "\n".join(errs)) if errs else "",
              "hinweise": ("\n\n" + "\n".join(hints)) if hints else ""}
    return values, {"period": period, "from": start.strftime("%Y-%m-%d %H:%M"), "to": now.strftime("%Y-%m-%d %H:%M"),
                    "totals": tot, "jobs": per_job}


def send_report(by="Zeitplan", channels=None):
    """Wochenbericht senden. Liefert {kanal: None | Fehlertext}."""
    s = load_settings()
    days = _int(s.get("report_period"), 7, 1, 31)
    values, data = build_report(days, start=report_start(s), parts=report_parts(s))
    eff = dict(s)
    want = channels if channels is not None else [c for c in (s.get("report_channels") or []) if c in REPORT_CHANNELS]
    if want:
        for c in REPORT_CHANNELS:
            eff[f"{c}_enabled"] = c in want and bool(s.get(f"{c}_enabled"))
    ev = notify.event(eff, "report", values, status="report", ok=data["totals"]["fail"] == 0, job="", report=data)
    res = notify.send(eff, ev)
    s = load_settings()
    s["report_last"] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by, "results": res}
    save_settings(s)
    return res


@app.post("/settings/report/send")
def report_send():
    res = send_report(by=g.user or "Web")
    audit_add("settings", "Wochenbericht gesendet", "Benachrichtigungen", detail=", ".join(res) or "–")
    if request.headers.get("Accept", "").startswith("application/json") or g.get("bridge"):
        return {"ok": bool(res) and all(v is None for v in res.values()), "results": res,
                "error": None if res else i18n.t("Kein Kanal aktiv.")}
    session["flash"] = i18n.t("Wochenbericht gesendet: {0}", ", ".join(f"{k} {'✓' if v is None else '✗ ' + v}" for k, v in res.items())) if res \
        else i18n.t("Kein Kanal aktiv.")
    return redirect("/settings#report")


@app.post("/settings/notify/test-all")
def notify_test_all():
    """Probe-Nachricht an alle eingeschalteten Kanaele (Standard-Einstellungen)."""
    s = load_settings()
    ev = notify.event(s, "test", {"job": "Test"}, status="test", ok=True, job="Test", source="-", dest="-")
    res = notify.send(s, ev, force=True)
    if request.headers.get("Accept", "").startswith("application/json") or g.get("bridge"):
        return {"ok": bool(res) and all(v is None for v in res.values()), "results": res,
                "error": None if res else i18n.t("Kein Kanal aktiv.")}
    if not res:
        session["flash_err"] = i18n.t("Kein Kanal aktiv.")
    else:
        session["flash"] = i18n.t("Probe gesendet: {0}", ", ".join(f"{k} {'✓' if v is None else '✗ ' + v}" for k, v in res.items()))
    return redirect("/settings")


# ---------------------------------------------------------------- Versionshinweise
def _cl_lang():
    return "de" if i18n.current() == "de" else "en"


@app.get("/changelog")
def changelog_page():
    items = changelog.entries(_cl_lang())
    if request.headers.get("Accept", "").startswith("application/json"):
        since = request.args.get("since", "")
        rows = changelog.between(_cl_lang(), since, VERSION) if since else items
        return {"ok": True, "version": VERSION, "entries": [{"version": e["version"], "date": e["date"], "text": e["md"]} for e in rows]}
    return render_template("changelog.html", items=[dict(e, html=Markup(changelog.to_html(e["md"]))) for e in items],
                           release_url=f"https://github.com/{update.REPO}/releases")


def help_base():
    """Adresse von MirrorSync fuer Beispiele in der Hilfe: oeffentliche Adresse aus den Einstellungen, sonst die aufgerufene."""
    u = (load_settings().get("public_url") or "").strip()
    if not u:
        try:
            u = request.host_url
        except RuntimeError:
            u = ""
    return u.rstrip("/")


@app.get("/help")
def help_page():
    data = helpdoc.sections(i18n.t, help_base())
    for s in data:
        for e in s["entries"]:
            e["text"] = Markup(e["text"])
    if request.headers.get("Accept", "").startswith("application/json"):
        return {"ok": True, "entries": helpdoc.search(i18n.t, request.args.get("q", ""), help_base(), request.args.get("section"))}
    return render_template("help.html", sections=data)


@app.post("/changelog/seen")
def changelog_seen():
    if g.user and not g.get("bridge") and not g.get("central"):
        u = store.get(g.user)
        if u is not None and u.get("seen_version") != VERSION:
            store.update(g.user, seen_version=VERSION)
    return {"ok": True}


def whats_new():
    """Versionshinweise seit der zuletzt gesehenen Version des Benutzers (einmal nach einem Update)."""
    if not g.get("user") or g.get("bridge") or request.path.startswith(("/changelog", "/setup", "/login")):
        return None
    if g.get("central"):   # Zentrale bedient diese Instanz: kein Versionsfenster (kam sonst bei jedem Klick, seit 1.60.2)
        return None
    u = store.get(g.user) or {}
    seen = u.get("seen_version")
    if seen == VERSION:
        return None
    if seen and changelog.vtuple(seen) > changelog.vtuple(VERSION):
        return None
    rows = changelog.between(_cl_lang(), seen or "", VERSION)[:8]
    if not rows:
        return None
    return [dict(e, html=Markup(changelog.to_html(e["md"]))) for e in rows]


app.jinja_env.globals["WHATS_NEW"] = whats_new


# ---------------------------------------------------------------- Als App installieren (PWA)
@app.get("/manifest.webmanifest")
def pwa_manifest():
    lang = i18n.current()
    data = {"name": "MirrorSync", "short_name": "MirrorSync", "id": "/", "start_url": "/dashboard", "scope": "/",
            "display": "standalone", "background_color": "#09090b", "theme_color": "#4f46e5", "lang": lang,
            "description": i18n.t("Ordner 1:1 spiegeln mit rclone"),
            "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
                      {"src": "/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
                      {"src": "/static/favicon.svg", "sizes": "any", "type": "image/svg+xml"}],
            "shortcuts": [{"name": i18n.t("Aufgaben"), "url": "/"}, {"name": i18n.t("Dashboard"), "url": "/dashboard"},
                          {"name": i18n.t("Statistik"), "url": "/stats"}, {"name": i18n.t("Schnellansicht"), "url": "/quick"},
                          {"name": i18n.t("Glocke"), "url": "/notifications"}]}
    return flask.Response(json.dumps(data, ensure_ascii=False), mimetype="application/manifest+json")


SW_JS = """// MirrorSync Service Worker: macht die Oberflaeche installierbar. Seiten kommen immer frisch vom Server,
// nur ohne Verbindung erscheint eine Hinweisseite.
const C='mirrorsync-v1';const OFF='/offline';
self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll([OFF,'/static/favicon.svg','/static/icon-192.png'])).then(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==C).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{const r=e.request;if(r.method!=='GET')return;
 if(r.mode==='navigate'){e.respondWith(fetch(r).catch(()=>caches.match(OFF)));return}
 const u=new URL(r.url);if(u.origin===location.origin&&u.pathname.startsWith('/static/')){e.respondWith(caches.match(r).then(x=>x||fetch(r)))}});
"""


@app.get("/sw.js")
def pwa_sw():
    return flask.Response(SW_JS, mimetype="application/javascript",
                          headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/offline")
def pwa_offline():
    return render_template("offline.html")


GEOIP_DOW = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def geoip_enabled(st):
    return bool(st.get("geoip_auto")) and os.environ.get("GEOIP", "").lower() not in ("0", "off", "false", "nein")


def geoip_scheduled(st):
    return geoip_enabled(st) and st.get("geoip_mode") == "schedule"


def geoip_clean_schedule(t, dows):
    """('03:00', ['mon','thu']) pruefen -> (zeit, 'mon,thu', fehler)."""
    t = (t or "").strip()
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t):
        return "03:00", "mon", "Länder-Datenbank: Uhrzeit bitte als HH:MM angeben."
    d = [x for x in GEOIP_DOW if x in {str(y).strip().lower()[:3] for y in dows}]
    if not d:
        return t, "mon", "Länder-Datenbank: bitte mindestens einen Wochentag wählen."
    return t, ",".join(d), None


def _geoip_run():
    """Geplanter Download der Laender-Datenbank (Zeitplan mit Uhrzeit und Wochentagen)."""
    if not geoip_scheduled(load_settings()):
        return
    err = geoip.update(force=True)
    print(f"GeoIP: {err}" if err else "GeoIP: Länder-Datenbank nach Zeitplan aktualisiert.", flush=True)
    if not err:
        audit_add("settings", "Länder-Datenbank aktualisiert", "GeoIP", detail="Zeitplan", user="System")


def _geoip_loop():
    """GeoIP-Datenbank (DB-IP Lite) beim Start und dann taeglich pruefen, im eingestellten Abstand erneuern."""
    while True:
        st = load_settings()
        if geoip_enabled(st):
            # Mit Zeitplan nur nachladen, wenn sie fehlt oder sehr alt ist; sonst im gewaehlten Abstand
            err = geoip.update() if geoip_scheduled(st) else geoip.update(days=st.get("geoip_days") or 30)
            if err:
                print(f"GeoIP: {err}", flush=True)
        time.sleep(86400)


monitor.init(sys.modules[__name__])
envs.core = sys.modules[__name__]
api.register(app, sys.modules[__name__])
filemgr.register(app, sys.modules[__name__])
sharelinks.register(app, sys.modules[__name__], filemgr)
ical.core = sys.modules[__name__]
runforecast.core = sys.modules[__name__]
# 1.61.0: Glocke, Live-Grafik, Zusatzfunktionen
bell.core = liveview.core = engines.core = digest.core = insights.core = filetools.core = assist.core = sys.modules[__name__]
filetools.fm = filemgr
plus.init(sys.modules[__name__])
notify.EVENT_HOOK = bell.from_event
notify.SUMMARY_HOOK = digest.queue
app.jinja_env.globals["REMOTE_MAINT"] = lambda n: plus.remote_maint().get(n)
app.jinja_env.globals["REMOTE_START"] = lambda n: remote_start(n) if n else ""
app.jinja_env.globals["ENGINES_AVAILABLE"] = engines.available
app.jinja_env.globals["ENGINE_UNSUPPORTED"] = lambda: {k: engines.unsupported(k) for k in engines.ENGINES}
bell.LISTENERS.append(lambda: mqttbridge.push())
import routes161  # noqa: E402
routes161.register(app, sys.modules[__name__])
import statuspage  # noqa: E402
statuspage.register(app, sys.modules[__name__])
import features162  # noqa: E402
features162.register(app, sys.modules[__name__])
app.jinja_env.globals.update(FAVS=lambda: routes161.favorites() if g.get("user") else [], FAV_ROWS=routes161.fav_rows, BELL_UNREAD=lambda: bell.unread_count(g.user, g.access) if g.get("user") else 0)
import apiplus  # noqa: E402,F401  (registriert die neuen API-/MCP-Tools vor apigui.register)
import langpage  # noqa: E402  (Einstellungen > Sprache und ihre API-Tools, seit 1.64.0)
import mcppage  # noqa: E402  (KI-Programme und ihre API-Tools)
apigui.register(app, sys.modules[__name__])
oauth.register(app, sys.modules[__name__])
mcpserver.register(sys.modules[__name__])
mcppage.register(app, sys.modules[__name__])
langpage.register(app, sys.modules[__name__])


JSON_TEXT_KEYS = {"error", "msg", "message", "hint", "warning", "note"}


def _tr_json(obj, depth=0):
    if depth > 6:
        return obj
    if isinstance(obj, dict):
        return {k: (i18n.translate(v) if k in JSON_TEXT_KEYS and isinstance(v, str) else _tr_json(v, depth + 1))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_tr_json(v, depth + 1) for v in obj]
    return obj


FRAME_RE = re.compile(r"^https?://(\*\.)?[A-Za-z0-9.-]+(:\d{1,5})?$")


def frame_origins(raw):
    """Adressen, die MirrorSync in einem iframe zeigen duerfen (z. B. Home Assistant). Liefert (liste, fehler)."""
    items = [x.strip().rstrip("/") for x in re.split(r"[\s,;]+", str(raw or "")) if x.strip()]
    bad = [x for x in items if not FRAME_RE.match(x)]
    if bad:
        return [], i18n.t("Einbetten erlauben: „{0}“ ist keine gültige Adresse (Beispiel: https://ha.example.de:8123).", bad[0])
    if len(items) > 10:
        return [], i18n.t("Einbetten erlauben: höchstens 10 Adressen.")
    return list(dict.fromkeys(items)), None


@app.after_request
def _security_headers(resp):
    """Schutz gegen Clickjacking und MIME-Sniffing (seit 1.60.7). Einbetten nur von dieser Adresse selbst und von den
    unter Anmeldung und Sicherheit freigegebenen Adressen."""
    try:
        extra = frame_origins(load_settings().get("frame_ancestors"))[0]
    except Exception:
        extra = []
    fa = "frame-ancestors 'self'" + "".join(" " + o for o in extra)
    csp = resp.headers.get("Content-Security-Policy")
    if not csp:
        resp.headers["Content-Security-Policy"] = fa
    elif "frame-ancestors" not in csp:
        resp.headers["Content-Security-Policy"] = csp + "; " + fa
    if not extra:
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")   # aeltere Browser; kennt keine Liste
    else:
        resp.headers.pop("X-Frame-Options", None)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp


@app.after_request
def _lang_cookie(resp):
    if g.get("lang_cookie"):
        resp.set_cookie(LANG_COOKIE, g.lang_cookie, max_age=365 * 86400, httponly=True, samesite="Lax", secure=request.is_secure)
    return resp


@app.after_request
def _central_after(resp):
    return envs.central_after(resp)


@app.after_request
def _bridge_after(resp):
    br = g.get("bridge")
    if br is not None:
        for k in ("flash", "flash_access"):
            if session.get(k) is not None:
                br["out"][k] = session.get(k)
        if session.get("import"):
            br["out"]["import"] = session.get("import")
    return resp


@app.after_request
def _translate_json(resp):
    """Meldungen in JSON-Antworten (GUI-Aufrufe, REST-API) in die Sprache der Anfrage uebersetzen."""
    if i18n.current() == i18n.SOURCE or resp.mimetype != "application/json" or resp.direct_passthrough or g.get("env_proxied"):
        return resp
    try:
        data = json.loads(resp.get_data())
    except ValueError:
        return resp
    new = _tr_json(data)
    if new != data:
        resp.set_data(json.dumps(new, ensure_ascii=False))
    return resp


LISTEN = {"host": "", "port": 0}   # tatsaechliche Adresse (fuer das Tray-Symbol der Windows-Version)
LISTEN_HOOKS = []                  # Aufrufe nach jedem (Neu-)Binden, z. B. Tray-Tooltip und listen.json (seit 1.60.1)
HTTP = {"srv": None, "thread": None, "error": ""}
_http_lock = threading.Lock()


def _http_start(host, port):
    """Webserver (waitress) auf host:port in einem eigenen Thread starten. Wirft OSError, wenn der Port belegt ist."""
    from waitress.server import create_server
    srv = create_server(app, map={}, host=host, port=port, threads=8, clear_untrusted_proxy_headers=False)
    t = threading.Thread(target=srv.run, daemon=True, name=f"http-{port}")
    t.start()
    HTTP.update(srv=srv, thread=t)
    LISTEN.update(host=host, port=port)
    print(f"Weboberflaeche auf http://{host}:{port}", flush=True)
    for hook in list(LISTEN_HOOKS):
        try:
            hook(host, port)
        except Exception as e:  # noqa: BLE001
            print(f"Listen-Hook: {e}", flush=True)


def _http_stop():
    srv, t = HTTP.get("srv"), HTTP.get("thread")
    if not srv:
        return
    from waitress import wasyncore
    m = srv._map
    srv.trigger.pull_trigger(lambda: wasyncore.close_all(m))   # im Thread des Servers schliessen
    if t:
        t.join(5)
    try:
        srv.task_dispatcher.shutdown(timeout=3)
    except Exception:  # noqa: BLE001
        pass
    HTTP.update(srv=None, thread=None)


def http_rebind(host, port):
    """Webserver ohne Programm-Neustart auf eine neue Adresse/einen neuen Port umstellen (seit 1.60.1).
    Klappt das Binden nicht (Port belegt), laeuft er wieder auf der bisherigen Adresse. Liefert (ok, fehler)."""
    with _http_lock:
        old = (LISTEN.get("host"), LISTEN.get("port"))
        if old == (host, port):
            return True, ""
        _http_stop()
        try:
            _http_start(host, port)
            HTTP["error"] = ""
            audit_log.add("System", "system", "Webserver umgestellt", f"{host}:{port}")
            return True, ""
        except OSError as e:
            HTTP["error"] = i18n.t("Port {0} konnte nicht geöffnet werden ({1}). MirrorSync läuft weiter auf Port {2}.",
                                   port, e.strerror or str(e), old[1])
            print(HTTP["error"], flush=True)
            _http_start(*old)
            return False, HTTP["error"]


def port_free(host, port):
    """Ob sich host:port oeffnen laesst (vor dem Umstellen pruefen, damit die Seite nicht ins Leere weiterleitet)."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
            sk.bind((host, int(port)))
        return True
    except OSError:
        return False


def listen_wanted():
    """Adresse und Port laut Einstellungen (Umgebungsvariablen HOST/PORT haben Vorrang)."""
    st = load_settings()
    port = int(os.environ.get("PORT") or (st.get("win_port") if WINDOWS else "") or "8080")
    host = os.environ.get("HOST") or ("127.0.0.1" if WINDOWS and not st.get("win_listen_lan") else "0.0.0.0")
    return host, port


def listen_urls(host=None, port=None):
    """Adressen, unter denen die Oberflaeche erreichbar ist: localhost und (im Netzwerk) jede IPv4-Adresse des PCs."""
    host = LISTEN.get("host") if host is None else host
    port = LISTEN.get("port") if port is None else port
    out = [{"url": f"http://localhost:{port}", "scope": "local"}]
    if host in ("0.0.0.0", "::", ""):
        out += [{"url": f"http://{ip}:{port}", "scope": "lan"} for ip in winplat.local_ips()]
    elif host not in ("127.0.0.1", "localhost"):
        out.append({"url": f"http://{host}:{port}", "scope": "lan"})
    return out


def main():
    # Nach einem Neustart haengengebliebene "laeuft"-Status bereinigen
    jobs = load_jobs()
    for job in jobs.values():
        if job.get("last_status") == "laeuft":
            job["last_status"] = "abgebrochen"
    if jobs:
        save_jobs(jobs)
    migrate_logs()
    try:
        monitor.backfill()   # Monatsstatistik einmalig aus dem bisherigen Verlauf fuellen
    except Exception as e:  # noqa: BLE001
        print(f"Statistik: Übernahme aus dem Verlauf fehlgeschlagen: {e}", flush=True)
    if "language" not in DB.get_map("settings") and store.load():
        st = load_settings()
        st["language"] = i18n.SOURCE   # bestehende Installation (bis 1.19): bisher alles Deutsch
        save_settings(st)
    i18n.default_lang = load_settings().get("language") if i18n.valid(load_settings().get("language") or "") else i18n.DEFAULT
    login_log.ensure_ids()
    try:
        audit_log.keep_days = int(load_settings().get("audit_keep_days") or 365)
    except ValueError:
        pass
    audit_log.prune()
    if os.environ.get("IPGUARD_RESET", "").lower() in ("1", "true", "yes", "ja"):
        guard.reset()
        print("IPGUARD_RESET: Alle IP- und Ländersperren entfernt. IPGUARD_RESET jetzt wieder entfernen!", flush=True)
        audit_log.add("System", "access", "zurückgesetzt (IPGUARD_RESET)", "Zugriff")
    guard.prune()
    for grp in store.case_conflicts():
        print(f"Hinweis: Benutzer {', '.join(grp)} unterscheiden sich nur in Groß-/Kleinschreibung. "
              "Anmeldung klappt nur mit exakter Schreibweise, bitte einen umbenennen oder löschen.", flush=True)
    threading.Thread(target=_geoip_loop, daemon=True).start()
    try:
        _restart_record()
    except Exception as e:  # noqa: BLE001
        print(f"Neustart: {e}", flush=True)
    threading.Thread(target=_update_loop, daemon=True).start()
    mqttbridge.start(sys.modules[__name__])
    bot.start(sys.modules[__name__])
    envs.start()
    if WINDOWS:
        winplat.finish_after_start(VERSION)
    scheduler.start()
    if startup_mode() != "off":
        STARTUP["hold"] = True   # Zeitplaene erst nach der Update-Pruefung (Einstellungen → Updates → Beim Programmstart)
        threading.Thread(target=startup_gate, daemon=True, name="startup").start()
    else:
        STARTUP.update(state="done", started=time.strftime("%Y-%m-%d %H:%M:%S"), finished=time.strftime("%Y-%m-%d %H:%M:%S"))
        schedule_all()
    host, port = listen_wanted()
    print(f"MirrorSync {VERSION} laeuft auf Port {port} (Zeitzone {TZ})", flush=True)
    bootstrap_users()
    if not store.load():
        print("Noch kein Benutzer angelegt: Beim ersten Aufruf der Web-GUI wird ein Admin eingerichtet.", flush=True)
        setup_token(show=True)
    import signal

    def _on_term(*_):
        # "docker stop": laufende rclone-Prozesse beenden und sofort aussteigen, statt auf den harten Abbruch zu warten
        print("Beende MirrorSync (SIGTERM).", flush=True)
        for p in list(_running.values()):
            try:
                p.terminate()
            except Exception:  # noqa: BLE001
                pass
        os._exit(0)

    try:
        signal.signal(signal.SIGTERM, _on_term)
    except ValueError:   # Windows-Version: main() laeuft in einem Thread neben dem Tray-Symbol
        pass
    # Proxy-Header durchreichen; ob sie gelten, entscheidet die Einstellung "Reverse-Proxy" (_client_ip).
    # Eigener Server-Thread, damit Adresse und Port ohne Neustart wechseln koennen (http_rebind, seit 1.60.1).
    _http_start(host, port)
    threading.Event().wait()


if __name__ == "__main__":
    main()
