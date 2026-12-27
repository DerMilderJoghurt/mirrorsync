"""Umgebungen (seit 1.60.0): diese Instanz als Zentrale fuer weitere MirrorSync-Instanzen (Docker oder Windows).

Eine Umgebung ist eine andere MirrorSync-Installation mit Adresse und API-Key. Wer oben links (bzw. in der Leiste
ueber dem Inhalt) auf eine Umgebung umschaltet, bedient deren komplette Weboberflaeche ueber diese Instanz: jede
Anfrage wird mit dem API-Key an die Umgebung weitergereicht (Reverse-Proxy). Der Key muss dort die Option
"Zentrale darf die Weboberflaeche bedienen" haben; es gelten die Rechte des Keys.

Ist die Umgebung nicht erreichbar:
- Seiten, die schon einmal geladen wurden, kommen aus dem Zwischenspeicher (Stand von ...).
- Aenderungen (Formulare, POST) werden als "ausstehend" gespeichert und beim naechsten Kontakt der Reihe nach
  uebertragen. Aktionen, die nur jetzt Sinn haben (starten, testen, durchsuchen, Dateien ...), werden abgelehnt.
Ein Hintergrund-Thread prueft regelmaessig die Erreichbarkeit und uebertraegt ausstehende Aenderungen.

Offline-Kopie (seit 1.60.5): Je Umgebung laedt die Zentrale im eingestellten Takt (sync_every Minuten) alle Seiten der
gewaehlten Bereiche (Dashboard, Aufgaben, Speicherorte ...) in den Zwischenspeicher, nicht nur die zuletzt besuchten.
Offline geoeffnete Formulare zeigen vorgemerkte Aenderungen schon eingetragen. Beim Abgleich wird je Formular geprueft,
ob sich dasselbe Teil inzwischen auch in der Umgebung geaendert hat (Konflikt): nachfragen (ask), meine Aenderung
gewinnt (mine) oder die Umgebung gewinnt (theirs).
"""
import collections
import base64
import gzip
import hashlib
import html
import html.parser
import json
import os
import re
import secrets
import threading
import time
import urllib.parse

try:
    import requests
except ImportError:   # pragma: no cover - requests kommt mit apprise
    requests = None

core = None
_lock = threading.RLock()
_jars = {}           # (sitzung, umgebung) -> requests.Session (Cookies der Gegenseite, z. B. Meldungen)
_JARS_MAX = 200
CHECK_EVERY = 60     # Sekunden zwischen zwei Pruefungen je Umgebung
QUEUE_MAX = 500      # ausstehende Aenderungen je Umgebung
BODY_MAX = 8 * 1024 * 1024
CACHE_PAGES = 3000   # seit 1.60.5: Platz fuer die komplette Offline-Kopie
COPY_MAX = 1500      # Seiten je Abgleich der Offline-Kopie
COPY_LOGS_MAX = 200  # davon hoechstens fuer Verlauf und Logs
SYNC_CHOICES = (1, 5, 15, 30, 60, 1440, 0)   # Minuten, 0 = nur von Hand
CONFLICT_CHOICES = ("ask", "mine", "theirs")
# Bereiche der Offline-Kopie: Schluessel -> (Anzeige, Startseiten, erlaubte Pfade)
AREAS = collections.OrderedDict([
    ("dashboard", ("Dashboard & Statistik", ["/dashboard", "/stats"], [r"^/dashboard$", r"^/stats$"])),
    ("jobs", ("Aufgaben & Aufgaben-Gruppen", ["/", "/jobgroups"], [r"^/$", r"^/job/[^/]+$", r"^/jobgroups$"])),
    ("remotes", ("Speicherorte", ["/remotes"], [r"^/remotes$", r"^/remotes/[^/]+/edit$"])),
    ("schedules", ("Zeitpläne", ["/schedules", "/schedules/data"], [r"^/schedules$", r"^/schedules/data$"])),
    ("notify", ("Benachrichtigungen & Vorlagen, Webhooks, Bot", ["/settings", "/settings/webhooks", "/settings/bot"],
                [r"^/settings$", r"^/settings/webhooks$", r"^/settings/bot$"])),
    ("settings", ("Einstellungen", ["/settings/general", "/settings/security", "/settings/updates", "/settings/restart",
                                    "/settings/logs", "/settings/monitoring", "/settings/network", "/settings/maintenance",
                                    "/settings/mqtt", "/settings/access", "/settings/api", "/settings/backup", "/settings/windows"],
                  [r"^/settings/(general|security|updates|restart|logs|monitoring|network|maintenance|mqtt|access|api|backup|windows)$",
                   r"^/settings/api/[^/]+/edit$"])),
    ("users", ("Benutzer, Rollen & Gruppen", ["/users", "/roles", "/groups"],
               [r"^/users$", r"^/users/[^/]+/edit$", r"^/roles$", r"^/roles/[^/]+/edit$", r"^/groups$", r"^/groups/[^/]+/edit$"])),
    ("logs", ("Verlauf & Logs", ["/audit", "/users/log"], [r"^/audit$", r"^/users/log$", r"^/job/[^/]+/log$", r"^/job/[^/]+/run/[^/]+$"])),
])
CACHE_ITEM_MAX = 2 * 1024 * 1024
CONNECT_TIMEOUT = 6
READ_TIMEOUT = 300
HEADER_IN = ("Accept", "Content-Type", "User-Agent", "X-Requested-With", "If-None-Match", "Range")
HEADER_OUT = ("Content-Type", "Content-Disposition", "Cache-Control", "ETag", "Last-Modified", "Content-Range",
              "Accept-Ranges", "X-MirrorSync-Error")
# Nie weiterleiten: Umschalten, Anmelden/Abmelden und die Verwaltung der Umgebungen selbst
LOCAL_PATHS = ("/env/", "/logout", "/login", "/setup", "/settings/environments", "/environments", "/account", "/static/", "/favicon.ico",
               "/manifest.webmanifest", "/sw.js", "/health")
# Diese Aktionen ergeben spaeter keinen Sinn mehr und werden offline nicht vorgemerkt
NO_QUEUE = re.compile(r"/(run|stop|resync|verify|restoretest|test|probe|browse|preview|tail|download|approve|thumb|reveal|"
                      r"export|pdf|duplicates|measure|notify-test|notify_test|apply|restart|seen|files|compare|wol|auth|"
                      r"report|purge|prune|import|backup)(/|$|\?)")
ID_RE = re.compile(r"^[a-z0-9]{6,16}$")


# ---------------------------------------------------------------- Speicher
def load():
    try:
        d = json.loads(core.DB.meta("environments") or "{}")
    except (ValueError, TypeError):
        d = {}
    return d if isinstance(d, dict) else {}


def save(data):
    with _lock:
        core.DB.set_meta("environments", json.dumps(data, ensure_ascii=False))


def get(eid):
    return load().get(eid) if eid else None


def _update(eid, **kw):
    with _lock:
        data = load()
        if eid in data:
            data[eid].update(kw)
            save(data)


def clean_url(url):
    url = (url or "").strip().rstrip("/")
    if not re.match(r"^https?://[^/\s]+(/[^\s]*)?$", url):
        return None
    return url


def token(env):
    try:
        return core.api.unseal(env.get("token") or "") or ""
    except Exception:  # noqa: BLE001
        return ""


def opts(env):
    """Einstellungen der Offline-Kopie und des Abgleichs (mit Standardwerten fuer Umgebungen von vor 1.60.5)."""
    env = env or {}
    every = env.get("sync_every", 5)
    areas = env.get("copy_areas")
    return {"offline_copy": bool(env.get("offline_copy", True)),
            "copy_areas": [a for a in AREAS if a in areas] if isinstance(areas, list) else list(AREAS),
            "sync_every": int(every) if str(every).isdigit() and int(every) in SYNC_CHOICES else 5,
            "conflict": env.get("conflict") if env.get("conflict") in CONFLICT_CHOICES else "ask",
            "sync_on_reconnect": bool(env.get("sync_on_reconnect", True))}


def clean_opts(o):
    """Eingaben (Formular/API) pruefen; liefert nur gueltige Schluessel."""
    out = {}
    if "offline_copy" in o:
        out["offline_copy"] = bool(o["offline_copy"])
    if "copy_areas" in o:
        out["copy_areas"] = [a for a in AREAS if a in (o["copy_areas"] or [])]
    if "sync_every" in o:
        try:
            v = int(o["sync_every"])
        except (TypeError, ValueError):
            v = -1
        if v not in SYNC_CHOICES:
            raise ValueError(core.i18n.t("Ungültiger Abstand für den Abgleich."))
        out["sync_every"] = v
    if "conflict" in o:
        if o["conflict"] not in CONFLICT_CHOICES:
            raise ValueError(core.i18n.t("Ungültige Konfliktregel (ask, mine oder theirs)."))
        out["conflict"] = o["conflict"]
    if "sync_on_reconnect" in o:
        out["sync_on_reconnect"] = bool(o["sync_on_reconnect"])
    return out


def create(name, url, tok, verify=True, by="", **o):
    with _lock:
        data = load()
        eid = secrets.token_hex(4)
        while eid in data:
            eid = secrets.token_hex(4)
        data[eid] = {"name": name, "url": url, "token": core.api.seal(tok), "verify": bool(verify),
                     "created": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by, "online": None, "last_ok": "",
                     "last_check": "", "last_error": "", "version": "", "hint": tok[:12]}
        data[eid].update(opts({}))
        data[eid].update(clean_opts(o))
        save(data)
        return eid


def edit(eid, name=None, url=None, tok=None, verify=None, **o):
    kw = clean_opts(o)
    if name is not None:
        kw["name"] = name
    if url is not None:
        kw["url"] = url
    if tok:
        kw.update(token=core.api.seal(tok), hint=tok[:12])
    if verify is not None:
        kw["verify"] = bool(verify)
    _update(eid, **kw)


def delete(eid):
    with _lock:
        data = load()
        if data.pop(eid, None) is None:
            return False
        save(data)
        core.DB.set_meta(f"env_queue:{eid}", "[]")
        _cache_drop(eid)
        _running.discard(eid)
        for k in [k for k in _jars if k[1] == eid]:
            _jars.pop(k, None)
        return True


# ---------------------------------------------------------------- ausstehende Aenderungen
def queue(eid):
    try:
        q = json.loads(core.DB.meta(f"env_queue:{eid}") or "[]")
    except (ValueError, TypeError):
        q = []
    return q if isinstance(q, list) else []


def _save_queue(eid, q):
    core.DB.set_meta(f"env_queue:{eid}", json.dumps(q, ensure_ascii=False))


def pending(eid):
    return sum(1 for x in queue(eid) if x.get("status") == "pending")


def failed(eid):
    return sum(1 for x in queue(eid) if x.get("status") == "failed")


def enqueue(eid, method, path, query, ctype, body, by, label="", source="gui"):
    with _lock:
        q = queue(eid)
        if sum(1 for x in q if x.get("status") == "pending") >= QUEUE_MAX:
            return None
        item = {"id": secrets.token_hex(5), "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by or "", "method": method,
                "path": path, "query": query or "", "ctype": ctype or "", "body": base64.b64encode(body or b"").decode(),
                "label": label[:160], "status": "pending", "error": "", "tries": 0, "source": source}
        q.append(item)
        _save_queue(eid, q)
        return item


def queue_view(eid):
    out = []
    for x in queue(eid):
        y = {k: x.get(k) for k in ("id", "ts", "by", "method", "path", "query", "label", "status", "error", "tries", "done", "source")}
        y["size"] = len(base64.b64decode(x.get("body") or ""))
        if x.get("status") == "conflict":   # beide Fassungen nebeneinander (seit 1.60.5)
            y["diff"] = _diff(x.get("base_fields"), _body_fields(x), x.get("theirs"))
            y["base_ts"] = x.get("base_ts", "")
        out.append(y)
    return out


def queue_drop(eid, item_id=None, only_failed=False):
    with _lock:
        q = queue(eid)
        keep = [x for x in q if not ((item_id is None or x.get("id") == item_id) and (not only_failed or x.get("status") == "failed"))]
        _save_queue(eid, keep)
        return len(q) - len(keep)


def queue_retry(eid, item_id=None):
    with _lock:
        q = queue(eid)
        n = 0
        for x in q:
            if x.get("status") == "failed" and (item_id is None or x.get("id") == item_id):
                x.update(status="pending", error="", base=None)   # erneut = bewusst senden, ohne Konfliktpruefung
                n += 1
        _save_queue(eid, q)
        return n


# ---------------------------------------------------------------- Zwischenspeicher (offline lesen)
def _cache_dir(eid):
    return os.path.join(core.CONFIG_DIR, "envcache", eid)


def _cache_key(path_qs):
    return hashlib.sha1(path_qs.encode("utf-8")).hexdigest()[:20]


def _cache_put(eid, path_qs, ctype, data):
    if len(data) > CACHE_ITEM_MAX:
        return
    d = _cache_dir(eid)
    try:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, _cache_key(path_qs) + ".gz"), "wb") as f:
            f.write(gzip.compress(json.dumps({"path": path_qs, "ctype": ctype, "ts": time.strftime("%Y-%m-%d %H:%M"),
                                              "data": base64.b64encode(data).decode()}).encode("utf-8"), 5))
        files = sorted((os.path.join(d, x) for x in os.listdir(d) if x.endswith(".gz")), key=os.path.getmtime)
        for old in files[:-CACHE_PAGES]:
            os.remove(old)
    except OSError:
        pass


def _cache_get(eid, path_qs):
    try:
        with open(os.path.join(_cache_dir(eid), _cache_key(path_qs) + ".gz"), "rb") as f:
            c = json.loads(gzip.decompress(f.read()))
        c["data"] = base64.b64decode(c["data"])
        return c
    except (OSError, ValueError, KeyError):
        return None


def _cache_drop(eid):
    d = _cache_dir(eid)
    try:
        for x in os.listdir(d):
            os.remove(os.path.join(d, x))
        os.rmdir(d)
    except OSError:
        pass


def cache_count(eid):
    try:
        return sum(1 for x in os.listdir(_cache_dir(eid)) if x.endswith(".gz"))
    except OSError:
        return 0


def _title(data):
    m = re.search(rb"<title>(.*?)</title>", data[:4000], re.S | re.I)
    return html.unescape(m.group(1).decode("utf-8", "replace")).replace(" · MirrorSync", "").strip()[:100] if m else ""


# ---------------------------------------------------------------- Verbindung
def _headers(env, user="", lang=""):
    return {"Authorization": f"Bearer {token(env)}", "X-MirrorSync-Central": "1",
            "X-MirrorSync-User": urllib.parse.quote(user or ""), "X-MirrorSync-Lang": lang or "",
            "X-MirrorSync-Central-Name": urllib.parse.quote(central_name())}


def default_id():
    """Standard-Umgebung (nach der Anmeldung gewählt, seit 1.60.2); "" = diese Instanz."""
    de = core.load_settings().get("env_default") or ""
    return de if de and get(de) else ""


def central_name():
    return (core.load_settings().get("env_central_name") or "").strip() or "Zentrale"


def _session(sid, eid):
    with _lock:
        s = _jars.get((sid, eid))
        if s is None:
            if len(_jars) >= _JARS_MAX:
                _jars.pop(next(iter(_jars)))
            s = requests.Session()
            s.trust_env = False   # kein Proxy aus Umgebungsvariablen fuer Adressen im LAN
            _jars[(sid, eid)] = s
        return s


def check(eid):
    """Umgebung erreichbar? Fragt /api/v1/status mit dem Key ab. Liefert (ok, text) und merkt sich den Zustand."""
    env = get(eid)
    if not env:
        return False, "Nicht gefunden."
    was = env.get("online")
    try:
        r = requests.get(env["url"] + "/api/v1/status", headers=_headers(env), timeout=(CONNECT_TIMEOUT, 20),
                         verify=env.get("verify", True))
        if r.status_code == 401:
            raise _Refused(core.i18n.t("API-Key abgelehnt (401). Bitte Key prüfen."))
        if r.status_code == 403:
            raise _Refused(core.i18n.t("Zugriff verweigert (403): IP-Adresse oder Rechte des Keys prüfen."))
        if r.status_code >= 400:
            raise _Refused(f"HTTP {r.status_code}")
        try:
            st = r.json()
        except ValueError:
            raise _Refused(core.i18n.t("Unter dieser Adresse antwortet kein MirrorSync.")) from None
        ver = str(st.get("version") or "")
        _update(eid, online=True, last_ok=time.strftime("%Y-%m-%d %H:%M:%S"), last_check=time.strftime("%Y-%m-%d %H:%M:%S"),
                last_error="", version=ver, refused=False)
        if was is False:
            core.audit_add("system", "Umgebung wieder erreichbar", env["name"], user="System")
        return True, ver
    except _Refused as e:
        _update(eid, online=True, refused=True, last_check=time.strftime("%Y-%m-%d %H:%M:%S"), last_error=str(e))
        return False, str(e)
    except Exception as e:  # noqa: BLE001 - Netzwerk
        msg = _neterr(e)
        _update(eid, online=False, last_check=time.strftime("%Y-%m-%d %H:%M:%S"), last_error=msg)
        if was:
            core.audit_add("system", "Umgebung nicht erreichbar", env["name"], detail=msg, user="System")
        return False, msg


class _Refused(Exception):
    pass


def _neterr(e):
    s = str(e)
    if "CERTIFICATE_VERIFY_FAILED" in s or "SSLError" in type(e).__name__:
        return core.i18n.t("TLS-Zertifikat ungültig (eigenes Zertifikat? Dann „Zertifikat prüfen“ ausschalten).")
    if "timed out" in s.lower() or "Timeout" in type(e).__name__:
        return core.i18n.t("Zeitüberschreitung: keine Antwort.")
    if "Name or service not known" in s or "getaddrinfo" in s or "NameResolution" in s:
        return core.i18n.t("Adresse nicht gefunden (DNS).")
    if "refused" in s.lower():
        return core.i18n.t("Verbindung abgelehnt (läuft MirrorSync dort, stimmt der Port?).")
    return core.i18n.t("Nicht erreichbar: {0}", s[:160])


def flush(eid, limit=None):
    """Ausstehende Aenderungen der Reihe nach uebertragen. Liefert (gesendet, fehlgeschlagen, offen)."""
    env = get(eid)
    if not env:
        return 0, 0, 0
    sent = bad = held = 0
    policy = opts(env)["conflict"]
    sent_paths, blocked = set(), {x.get("path") for x in queue(eid) if x.get("status") == "conflict"}
    with _lock:
        q = queue(eid)
    for item in q:
        if item.get("status") != "pending":
            continue
        if limit is not None and sent + bad >= limit:
            break
        url = env["url"] + item["path"] + (("?" + item["query"]) if item.get("query") else "")
        if item.get("path") in blocked:
            continue   # erst den Konflikt davor entscheiden, damit die Reihenfolge stimmt
        if item.get("base") and not item.get("force") and item["path"] not in sent_paths and policy != "mine":
            # Konflikt? Hat sich dasselbe Formular in der Umgebung seit der Offline-Kopie geaendert?
            try:
                cur = requests.get(url, headers=_headers(env, "System", core.i18n.default_lang), timeout=(CONNECT_TIMEOUT, 60),
                                   verify=env.get("verify", True), allow_redirects=False)
            except Exception as e:  # noqa: BLE001 - wieder offline
                _update(eid, online=False, last_error=_neterr(e), last_check=time.strftime("%Y-%m-%d %H:%M:%S"))
                break
            mine = _body_fields(item) or {}
            theirs = _fields_of(cur.content, item["path"], mine) if cur.status_code == 200 and \
                cur.headers.get("Content-Type", "").startswith("text/html") else None
            if theirs is not None and _fields_hash(theirs) != item["base"]:
                if policy == "theirs":
                    _mark(eid, item["id"], "failed", core.i18n.t("Nicht übertragen: In der Umgebung wurde dasselbe inzwischen "
                                                                 "geändert (Regel „Umgebung gewinnt“)."), tries=True)
                    bad += 1
                else:
                    with _lock:
                        qq = queue(eid)
                        for x in qq:
                            if x.get("id") == item["id"]:
                                x.update(status="conflict", theirs=theirs, error=core.i18n.t(
                                    "Konflikt: In der Umgebung wurde dasselbe inzwischen geändert. Bitte entscheiden."))
                        _save_queue(eid, qq)
                    held += 1
                    blocked.add(item["path"])
                    core.audit_add("system", "Konflikt bei Umgebung", env["name"], detail=item.get("label") or item["path"],
                                   user="System")
                continue
        h = _headers(env, item.get("by", ""), core.i18n.default_lang)
        h["X-MirrorSync-Replay"] = "1"
        if item.get("ctype"):
            h["Content-Type"] = item["ctype"]
        if item.get("source") == "api":
            h["Accept"] = "application/json"
        try:
            r = requests.request(item["method"], url, data=base64.b64decode(item.get("body") or ""), headers=h,
                                 timeout=(CONNECT_TIMEOUT, 120), verify=env.get("verify", True), allow_redirects=False)
        except Exception as e:  # noqa: BLE001 - wieder offline: spaeter weiter
            _update(eid, online=False, last_error=_neterr(e), last_check=time.strftime("%Y-%m-%d %H:%M:%S"))
            break
        err = urllib.parse.unquote(r.headers.get("X-MirrorSync-Error", ""))
        if r.status_code >= 500:
            err = err or f"HTTP {r.status_code}"
            _mark(eid, item["id"], "pending", err, tries=True)
            break
        if r.status_code in (401, 403) and not err:
            err = core.i18n.t("Abgelehnt (HTTP {0}): Rechte des API-Keys prüfen.", r.status_code)
        if not err and r.status_code >= 400:
            try:
                err = (r.json() or {}).get("error") or f"HTTP {r.status_code}"
            except ValueError:
                err = f"HTTP {r.status_code}"
        if not err and r.status_code in (301, 302, 303) and r.headers.get("Location", "").startswith("/login"):
            err = core.i18n.t("Die Gegenseite verlangt eine Anmeldung: Key und Option „Zentrale“ prüfen.")
        if err:
            _mark(eid, item["id"], "failed", err, tries=True)
            bad += 1
        else:
            _mark(eid, item["id"], "done")
            sent_paths.add(item.get("path"))
            sent += 1
    if sent or bad or held:
        core.audit_add("system", "Umgebung synchronisiert", env["name"], user="System",
                       detail=core.i18n.t("{0} übertragen, {1} fehlgeschlagen", sent, bad)
                       + (" · " + core.i18n.t("{0} Konflikte", held) if held else ""))
    return sent, bad, pending(eid)


def _mark(eid, item_id, status, error="", tries=False):
    with _lock:
        q = queue(eid)
        for x in q:
            if x.get("id") == item_id:
                if tries:
                    x["tries"] = int(x.get("tries") or 0) + 1
                x["error"] = error
                x["status"] = status
                x["done"] = time.strftime("%Y-%m-%d %H:%M:%S") if status == "done" else ""
        # Erledigte nur kurz aufheben (die letzten 20 zur Kontrolle)
        done = [x for x in q if x.get("status") == "done"]
        drop = {id(x) for x in done[:-20]}
        _save_queue(eid, [x for x in q if id(x) not in drop])


def sync(eid):
    """Knopf „Synchronisieren“: Aenderungen senden und die Offline-Kopie neu laden (seit 1.60.5)."""
    return full_sync(eid)


def _ago(stamp):
    try:
        return time.time() - time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError):
        return None


def _loop():
    time.sleep(15)
    while True:
        try:
            for eid, env in list(load().items()):
                last = _ago(env.get("last_check"))
                due = last is None or last >= CHECK_EVERY
                if due or (pending(eid) and env.get("online") is False):
                    was = env.get("online")
                    ok, _ = check(eid)
                    if not ok:
                        continue
                    o = opts(env)
                    since = _ago(env.get("last_sync"))
                    every = o["sync_every"] * 60
                    back = was is False and o["sync_on_reconnect"]
                    first = o["offline_copy"] and not env.get("copy_ts") and not copy_running(eid)
                    if back or first or (every and (since is None or since >= every)):
                        threading.Thread(target=full_sync, args=(eid,), daemon=True, name=f"envsync-{eid}").start()
        except Exception as e:  # noqa: BLE001
            print(f"Umgebungen: {e}", flush=True)
        time.sleep(20)


def start():
    if requests is None:
        print("Umgebungen: Python-Paket requests fehlt.", flush=True)
        return
    threading.Thread(target=_loop, daemon=True, name="envs").start()


# ---------------------------------------------------------------- Formulare (vorgemerkte Aenderungen, Konflikte; seit 1.60.5)
class _FormParser(html.parser.HTMLParser):
    """Sammelt alle Formulare einer Seite: Methode, Ziel und die Werte, die ein Browser senden wuerde."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self._f, self._sel, self._ta, self._opt = [], None, None, None, None

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "form":
            self._f = {"method": (a.get("method") or "get").lower(), "action": a.get("action", ""), "fields": {}}
            self.forms.append(self._f)
            return
        if self._f is None or "disabled" in a:
            return
        name = a.get("name")
        if tag == "input" and name:
            typ = (a.get("type") or "text").lower()
            if typ in ("submit", "button", "file", "image", "reset", "password"):
                return
            if typ in ("checkbox", "radio"):
                self._f["fields"].setdefault(name, [])
                if "checked" in a:
                    self._f["fields"][name].append(a.get("value", "on"))
            else:
                self._f["fields"].setdefault(name, []).append(a.get("value", ""))
        elif tag == "select" and name:
            self._sel = {"name": name, "multi": "multiple" in a, "vals": [], "first": None}
        elif tag == "option" and self._sel is not None:
            self._opt = {"value": a.get("value"), "text": "", "selected": "selected" in a}
        elif tag == "textarea" and name:
            self._ta = [name, ""]

    def handle_data(self, data):
        if self._opt is not None:
            self._opt["text"] += data
        if self._ta is not None:
            self._ta[1] += data

    def _close_opt(self):
        o, self._opt = self._opt, None
        if o is None or self._sel is None:
            return
        v = o["value"] if o["value"] is not None else o["text"].strip()
        if self._sel["first"] is None:
            self._sel["first"] = v
        if o["selected"]:
            self._sel["vals"].append(v)

    def handle_endtag(self, tag):
        if tag == "option":
            self._close_opt()
        elif tag == "select" and self._sel is not None:
            self._close_opt()
            s, self._sel = self._sel, None
            vals = s["vals"] or ([] if s["multi"] or s["first"] is None else [s["first"]])
            if self._f is not None:
                self._f["fields"].setdefault(s["name"], []).extend(vals)
        elif tag == "textarea" and self._ta is not None:
            name, val = self._ta
            self._ta = None
            if self._f is not None:
                self._f["fields"].setdefault(name, []).append(val.lstrip("\n"))
        elif tag == "form":
            self._f = None


def _forms(data):
    p = _FormParser()
    try:
        p.feed(data.decode("utf-8", "replace") if isinstance(data, bytes) else data)
        p.close()
    except Exception:  # noqa: BLE001 - kaputtes HTML: keine Formulare
        return []
    return p.forms


def _body_fields(item):
    """Formularwerte einer vorgemerkten Aenderung (nur application/x-www-form-urlencoded)."""
    if not (item.get("ctype") or "").startswith("application/x-www-form-urlencoded"):
        return None
    try:
        raw = base64.b64decode(item.get("body") or "").decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    out = {}
    for k, v in urllib.parse.parse_qsl(raw, keep_blank_values=True):
        out.setdefault(k, []).append(v)
    return out


def _pick_form(forms, path, fields):
    """Das Formular, das zu einer Aenderung gehoert: POST an denselben Pfad, die meisten gleichen Feldnamen und
    dieselben versteckten Werte (z. B. section=lang auf Seiten mit mehreren Formularen)."""
    best, score = None, 0
    for f in forms:
        if f["method"] != "post":
            continue
        act = urllib.parse.urlsplit(html.unescape(f["action"] or "")).path or path
        if act != path:
            continue
        names = set(f["fields"])
        hit = len(names & set(fields))
        if not hit:
            continue
        # gleicher "Schalter" (action/section) ist Pflicht, wenn das Formular einen hat
        if any(k in f["fields"] and k in fields and f["fields"][k][:1] != fields[k][:1] for k in ("action", "section")):
            continue
        sc = hit * 10 - len(names - set(fields)) - len(set(fields) - names)
        if sc > score:
            best, score = f, sc
    return best


def _fields_of(data, path, fields):
    f = _pick_form(_forms(data), path, fields)
    if not f:
        return None
    # nur die Felder vergleichen, die die Aenderung auch sendet (oder die ein Haken ist, der fehlt = aus)
    return {k: v for k, v in f["fields"].items() if k in fields or not v}


def _fields_hash(fields):
    return hashlib.sha1(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16] if fields else ""


_ATTR = re.compile(r'''\s([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?''')


def _attrs(tag):
    return {m.group(1).lower(): html.unescape((m.group(2) or "").strip("\"'")) for m in _ATTR.finditer(tag)}


def _set_attr(tag, name, value):
    """Attribut setzen (value=None: entfernen)."""
    tag = re.sub(r'''\s%s(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?(?=[\s/>])''' % name, "", tag, flags=re.I)
    if value is None:
        return tag
    end = tag.rstrip()
    cut = len(end) - (2 if end.endswith("/>") else 1)
    attr = f' {name}' if value is True else f' {name}="{html.escape(str(value), quote=True)}"'
    return end[:cut] + attr + end[cut:]


def _prefill(data, path, fields):
    """Vorgemerkte Werte in das passende Formular der (offline) Seite eintragen. Liefert (html, eingetragen?)."""
    text = data.decode("utf-8", "replace")
    spans = [m.span() for m in re.finditer(r"<form\b.*?</form>", text, re.S | re.I)]
    forms = _forms(text)
    if len(spans) != len(forms):
        return data, False
    f = _pick_form(forms, path, fields)
    if not f:
        return data, False
    a, b = spans[forms.index(f)]
    part = text[a:b]
    used = collections.Counter()

    def inp(m):
        tag = m.group(0)
        at = _attrs(tag)
        name, typ = at.get("name"), (at.get("type") or "text").lower()
        if not name or typ in ("submit", "button", "file", "image", "reset", "password") or "disabled" in at:
            return tag
        if typ in ("checkbox", "radio"):
            return _set_attr(tag, "checked", True if at.get("value", "on") in fields.get(name, []) else None)
        if name not in fields:
            return tag
        vals = fields[name]
        i = used[name]
        used[name] += 1
        return _set_attr(tag, "value", vals[i]) if i < len(vals) else tag

    def sel(m):
        name = _attrs(m.group(1)).get("name")
        if not name or name not in fields:
            return m.group(0)
        vals = fields[name]

        def opt(o):
            at = _attrs(o.group(0))
            v = at.get("value")
            if v is None:
                return o.group(0)
            return _set_attr(o.group(0), "selected", True if v in vals else None)
        return m.group(1) + re.sub(r"<option\b[^>]*>", opt, m.group(2), flags=re.I) + m.group(3)

    def ta(m):
        name = _attrs(m.group(1)).get("name")
        if not name or name not in fields:
            return m.group(0)
        return m.group(1) + html.escape(fields[name][0], quote=False) + m.group(3)

    part = re.sub(r"(<select\b[^>]*>)(.*?)(</select>)", sel, part, flags=re.S | re.I)
    part = re.sub(r"(<textarea\b[^>]*>)(.*?)(</textarea>)", ta, part, flags=re.S | re.I)
    part = re.sub(r"<input\b[^>]*>", inp, part, flags=re.I)
    return (text[:a] + part + text[b:]).encode("utf-8"), True


def _diff(base, mine, theirs):
    """Felder, die sich unterscheiden: [{field, before, theirs, mine}] fuer die Anzeige nebeneinander."""
    out = []
    for k in sorted(set(base or {}) | set(theirs or {}) | set(mine or {})):
        b, t, m = (base or {}).get(k, []), (theirs or {}).get(k, []), (mine or {}).get(k, [])
        if b != t or b != m:
            if k in ("action", "section", "env", "id"):
                continue
            out.append({"field": k, "before": ", ".join(b), "theirs": ", ".join(t), "mine": ", ".join(m)})
    return out[:60]


# ---------------------------------------------------------------- Offline-Kopie (seit 1.60.5)
_running = set()


def copy_running(eid):
    return eid in _running


def refresh_copy(eid):
    """Alle Seiten der gewaehlten Bereiche aus der Umgebung laden. Liefert ein Ergebnis-dict."""
    env = get(eid)
    if not env or requests is None:
        return {"ok": False, "error": core.i18n.t("Nicht gefunden.")}
    o = opts(env)
    if not o["offline_copy"]:
        return {"ok": False, "error": core.i18n.t("Offline-Kopie ist für diese Umgebung aus.")}
    with _lock:
        if eid in _running:
            return {"ok": True, "running": True}
        _running.add(eid)
    t0 = time.time()
    try:
        s = requests.Session()
        s.trust_env = False
        h = _headers(env, "System", core.i18n.default_lang)
        h["Accept"] = "text/html,application/json;q=0.9"
        seen, pages, size, err = set(), 0, 0, ""

        def crawl(seeds, rxs, cap):
            nonlocal pages, size, err
            pats = [re.compile(r) for r in rxs]
            todo = collections.deque(seeds)
            n = 0
            while todo and n < cap and pages < COPY_MAX and eid in _running:
                p = todo.popleft()
                if p in seen:
                    continue
                seen.add(p)
                try:
                    r = s.get(env["url"] + p, headers=h, timeout=(CONNECT_TIMEOUT, 60), verify=env.get("verify", True),
                              allow_redirects=False)
                except Exception as e:  # noqa: BLE001 - Verbindung weg
                    err = _neterr(e)
                    return False
                if r.status_code != 200:
                    continue
                ctype = r.headers.get("Content-Type", "")
                if not ctype.startswith(("text/html", "application/json")):
                    continue
                data = r.content
                _cache_put(eid, p, ctype, data)
                pages += 1
                n += 1
                size += len(data)
                if ctype.startswith("text/html"):
                    for href in re.findall(rb'href="(/[^"]*)"', data):
                        u = html.unescape(href.decode("utf-8", "replace")).split("#", 1)[0].split("?", 1)[0]
                        if (u and not u.startswith("//") and u not in seen and not _local_path(u) and not NO_QUEUE.search(u)
                                and any(x.match(u) for x in pats)):
                            todo.append(u)
            return True

        main = [a for a in o["copy_areas"] if a != "logs"]
        ok = crawl([p for a in main for p in AREAS[a][1]], [r for a in main for r in AREAS[a][2]], COPY_MAX)
        if ok and "logs" in o["copy_areas"]:
            seen_main = list(seen)
            log_rx = AREAS["logs"][2]
            seeds = AREAS["logs"][1] + [p + "/log" for p in seen_main if re.match(r"^/job/[^/]+$", p) and p != "/job/new"]
            ok = crawl(seeds, log_rx, COPY_LOGS_MAX)
        counts = {}
        if ok:
            for key, p in (("jobs", "/api/v1/jobs"), ("remotes", "/api/v1/remotes"), ("schedules", "/api/v1/schedules")):
                try:
                    r = s.get(env["url"] + p, headers=dict(h, Accept="application/json"), timeout=(CONNECT_TIMEOUT, 60),
                              verify=env.get("verify", True))
                    if r.status_code == 200:
                        _cache_put(eid, p, "application/json", r.content)
                        js = r.json()
                        if isinstance(js, dict):
                            js = next((v for v in js.values() if isinstance(v, list)), [])
                        counts[key] = len(js) if isinstance(js, list) else 0
                except Exception:  # noqa: BLE001
                    pass
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        if not ok:
            _update(eid, copy_error=err, online=False, last_error=err, last_check=stamp)
            return {"ok": False, "error": err, "pages": pages}
        _update(eid, copy_ts=stamp, copy_pages=pages, copy_bytes=size, copy_counts=counts, copy_error="",
                copy_secs=round(time.time() - t0, 1))
        return {"ok": True, "pages": pages, "bytes": size, "counts": counts, "seconds": round(time.time() - t0, 1)}
    finally:
        _running.discard(eid)


def drop_copy(eid):
    """Offline-Kopie abgeschaltet: gespeicherte Seiten loeschen."""
    _running.discard(eid)
    _cache_drop(eid)
    _update(eid, copy_ts="", copy_pages=0, copy_bytes=0, copy_counts={}, copy_error="")


def refresh_copy_bg(eid):
    if opts(get(eid))["offline_copy"] and eid not in _running:
        threading.Thread(target=refresh_copy, args=(eid,), daemon=True, name=f"envcopy-{eid}").start()
        return True
    return False


def full_sync(eid):
    """Abgleich: Verbindung pruefen, vorgemerkte Aenderungen senden, danach die Offline-Kopie neu laden."""
    ok, info = check(eid)
    if not ok:
        return {"ok": False, "online": bool((get(eid) or {}).get("online")), "error": info, "pending": pending(eid)}
    s, b, p = flush(eid)
    _update(eid, last_sync=time.strftime("%Y-%m-%d %H:%M:%S"))
    copy = refresh_copy_bg(eid)
    return {"ok": True, "online": True, "version": info, "sent": s, "failed": b, "pending": p,
            "conflicts": conflicts(eid), "copy_started": copy}


def conflicts(eid):
    return sum(1 for x in queue(eid) if x.get("status") == "conflict")


def resolve(eid, item_id, keep):
    """Konflikt entscheiden: keep=mine (trotzdem senden) oder theirs (verwerfen, Umgebung behaelt ihren Stand)."""
    with _lock:
        q = queue(eid)
        hit = [x for x in q if x.get("id") == item_id and x.get("status") == "conflict"]
        if not hit:
            return False
        if keep == "mine":
            hit[0].update(status="pending", error="", base=None, force=True)
            _save_queue(eid, q)
        else:
            _save_queue(eid, [x for x in q if x is not hit[0]])
        return True


def probe(url, tok, verify=True):
    """Verbindung testen, ohne etwas zu speichern (Knopf im Bearbeiten-Fenster)."""
    env = {"url": url, "token": core.api.seal(tok), "verify": verify}
    try:
        r = requests.get(url + "/api/v1/status", headers=_headers(env), timeout=(CONNECT_TIMEOUT, 20), verify=verify)
    except Exception as e:  # noqa: BLE001
        return False, _neterr(e)
    if r.status_code == 401:
        return False, core.i18n.t("API-Key abgelehnt (401). Bitte Key prüfen.")
    if r.status_code == 403:
        return False, core.i18n.t("Zugriff verweigert (403): IP-Adresse oder Rechte des Keys prüfen.")
    if r.status_code >= 400:
        return False, f"HTTP {r.status_code}"
    try:
        return True, str(r.json().get("version") or "")
    except ValueError:
        return False, core.i18n.t("Unter dieser Adresse antwortet kein MirrorSync.")


# ---------------------------------------------------------------- Weiterleitung der Weboberflaeche
def current():
    """Gewaehlte Umgebung dieser Sitzung (oder None = diese Instanz)."""
    from flask import session
    eid = session.get("env")
    if not eid:
        return None, None
    env = get(eid)
    if not env:
        session.pop("env", None)
        return None, None
    return eid, env


def _local_path(path):
    return any(path == p.rstrip("/") or path.startswith(p) for p in LOCAL_PATHS)


def _wants_json(req):
    return (req.headers.get("Accept", "").startswith("application/json") or req.headers.get("X-Requested-With")
            or req.mimetype == "application/json")


def maybe_proxy():
    """Aus auth() (nach der Anmeldung) aufgerufen. Liefert eine Antwort, wenn die Anfrage an die Umgebung geht."""
    from flask import g, request, session
    if requests is None or not session.get("env") or _local_path(request.path):
        return None
    if request.headers.get("Authorization") or request.headers.get("X-API-Key"):
        return None
    if not core.can("envs.view"):
        session.pop("env", None)
        return None
    eid, env = current()
    if not env:
        return None
    g.env_proxied = eid
    if not session.get("env_sid"):
        session["env_sid"] = secrets.token_hex(8)
    return _proxy(eid, env, session["env_sid"])


def _rewrite_location(loc, env):
    if loc.startswith(env["url"]):
        loc = loc[len(env["url"]):] or "/"
    return loc


def _proxy(eid, env, sid):
    from flask import Response, g, request, session
    method = request.method
    qs = request.query_string.decode("latin-1")
    path_qs = request.path + (("?" + qs) if qs else "")
    body = request.get_data() if method not in ("GET", "HEAD") else b""
    h = _headers(env, g.user, core.i18n.current())
    h["X-MirrorSync-Dates"] = "|".join(core.datefmt.current())   # Schreibweise wie hier (seit 1.64.0)
    for k in HEADER_IN:
        if request.headers.get(k):
            h[k] = request.headers[k]
    ref = request.headers.get("Referer", "")
    if ref.startswith(request.host_url):
        h["Referer"] = env["url"] + "/" + ref[len(request.host_url):]
    write = method in ("POST", "PUT", "PATCH", "DELETE")
    if write and pending(eid) and env.get("online"):
        flush(eid)   # erst die vorgemerkten Aenderungen, damit die Reihenfolge stimmt
    if write and pending(eid):
        return _offline_write(eid, env, method, qs, body, core.i18n.t("Es gibt noch ausstehende Änderungen."))
    try:
        r = _session(sid, eid).request(method, env["url"] + path_qs, data=body if write else None, headers=h,
                                       timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), verify=env.get("verify", True),
                                       allow_redirects=False, stream=True)
    except Exception as e:  # noqa: BLE001 - nicht erreichbar
        msg = _neterr(e)
        _update(eid, online=False, last_error=msg, last_check=time.strftime("%Y-%m-%d %H:%M:%S"))
        if write:
            return _offline_write(eid, env, method, qs, body, msg)
        return _offline_read(eid, env, path_qs, msg)
    if not env.get("online") or env.get("refused"):
        _update(eid, online=True, refused=False, last_ok=time.strftime("%Y-%m-%d %H:%M:%S"), last_error="")
    loc = r.headers.get("Location", "")
    if r.status_code in (301, 302, 303, 307, 308) and urllib.parse.urlsplit(_rewrite_location(loc, env)).path in ("/login", "/setup"):
        r.close()
        return _error_page(env, core.i18n.t("Die Umgebung hat die Anmeldung abgelehnt. In der Umgebung unter Einstellungen → "
                                            "API beim Key die Option „Zentrale darf die Weboberfläche bedienen“ einschalten."), 502)
    if r.status_code == 401:
        r.close()
        return _error_page(env, core.i18n.t("API-Key abgelehnt (401). Bitte Key prüfen."), 502)
    ctype = r.headers.get("Content-Type", "")
    out_h = [(k, r.headers[k]) for k in HEADER_OUT if k in r.headers]
    if loc:
        out_h.append(("Location", _rewrite_location(loc, env)))
    small = ctype.startswith(("text/html", "application/json")) and int(r.headers.get("Content-Length") or 0) <= CACHE_ITEM_MAX
    if small:
        data = r.content
        if method == "GET" and r.status_code == 200:
            _cache_put(eid, path_qs, ctype, data)
        if ctype.startswith("text/html"):
            data = inject(data, eid, env, online=True)
            out_h = [(k, v) for k, v in out_h if k != "ETag"]
        return Response(data, status=r.status_code, headers=out_h)

    def gen():
        try:
            for chunk in r.iter_content(64 * 1024):
                yield chunk
        finally:
            r.close()
    return Response(gen(), status=r.status_code, headers=out_h, direct_passthrough=True)


def _offline_read(eid, env, path_qs, msg):
    from flask import Response, request
    c = _cache_get(eid, path_qs) or (_cache_get(eid, request.path) if "?" in path_qs else None)
    if c and c["ctype"].startswith("text/html"):
        data, filled = c["data"], 0
        for item in queue(eid):   # vorgemerkte Aenderungen an diesem Formular schon eintragen (seit 1.60.5)
            if item.get("status") in ("pending", "conflict") and item.get("path") == request.path and item.get("method") == "POST":
                fields = _body_fields(item)
                if fields:
                    data, ok = _prefill(data, request.path, fields)
                    filled += ok
        return Response(inject(data, eid, env, online=False, stamp=c.get("ts"), filled=filled), status=200,
                        headers=[("Content-Type", c["ctype"]), ("Cache-Control", "no-store")])
    if c:
        return Response(c["data"], status=200, headers=[("Content-Type", c["ctype"]), ("X-MirrorSync-Offline", "1")])
    if _wants_json(request):
        return {"ok": False, "offline": True, "error": core.i18n.t("Umgebung „{0}“ ist nicht erreichbar: {1}", env["name"], msg)}, 503
    return _error_page(env, core.i18n.t("Umgebung „{0}“ ist nicht erreichbar: {1}", env["name"], msg)
                       + " " + core.i18n.t("Diese Seite wurde noch nie geladen und liegt daher nicht im Zwischenspeicher."), 503, offline=True)


def _offline_write(eid, env, method, qs, body, msg):
    from flask import g, redirect, request, session
    path = request.path
    back = request.headers.get("Referer", "")
    back_path = core.safe_back(back[len(request.host_url) - 1:]) if back.startswith(request.host_url) else "/"
    if NO_QUEUE.search(path):
        text = core.i18n.t("Umgebung „{0}“ ist nicht erreichbar ({1}). Diese Aktion geht nur mit Verbindung und wurde nicht vorgemerkt.",
                           env["name"], msg)
        if _wants_json(request):
            return {"ok": False, "offline": True, "error": text}, 503
        session["env_note"] = ("err", text)
        return redirect(back_path or "/")
    if len(body) > BODY_MAX:
        text = core.i18n.t("Zu groß zum Vormerken (höchstens {0} MB).", BODY_MAX // 1048576)
        return ({"ok": False, "error": text}, 413) if _wants_json(request) else _error_page(env, text, 413)
    c = _cache_get(eid, back_path) if back_path else None
    label = (_title(c["data"]) + " · " if c else "") + f"{method} {path}"
    item = enqueue(eid, method, path, qs, request.headers.get("Content-Type", ""), body, g.user, label)
    if item:   # Stand des Formulars in der Offline-Kopie merken, um spaeter Konflikte zu erkennen (seit 1.60.5)
        own = _cache_get(eid, path + (("?" + qs) if qs else "")) or _cache_get(eid, path)
        fields = _body_fields(item)
        base = _fields_of(own["data"], path, fields) if own and fields and own["ctype"].startswith("text/html") else None
        if base is not None:
            with _lock:
                q = queue(eid)
                for x in q:
                    if x.get("id") == item["id"]:
                        x.update(base=_fields_hash(base), base_fields=base, base_ts=own.get("ts", ""))
                _save_queue(eid, q)
    if not item:
        text = core.i18n.t("Zu viele ausstehende Änderungen ({0}). Bitte erst synchronisieren.", QUEUE_MAX)
        return ({"ok": False, "error": text}, 503) if _wants_json(request) else _error_page(env, text, 503)
    core.audit_add("system", "Änderung für Umgebung vorgemerkt", env["name"], detail=label)
    text = core.i18n.t("Umgebung „{0}“ ist gerade nicht erreichbar. Die Änderung ist vorgemerkt und wird beim nächsten Kontakt "
                       "übertragen ({1} ausstehend).", env["name"], pending(eid))
    if _wants_json(request):
        return {"ok": True, "queued": True, "message": text}, 202
    session["env_note"] = ("info", text)
    return redirect(back_path or "/")


def _bar(eid, env, online, stamp=None, filled=0):
    """Leiste oben in Seiten einer Umgebung: Umschalter, Zustand, ausstehende Aenderungen."""
    from flask import request, session
    t = core.i18n.t
    esc = lambda s: html.escape(str(s or ""), quote=True)
    opts = [f'<option value="local">{esc(t("Diese Instanz"))} ({esc(central_name())})</option>']
    for k, e in sorted(load().items(), key=lambda kv: kv[1].get("name", "").lower()):
        opts.append(f'<option value="{esc(k)}"{" selected" if k == eid else ""}>{esc(e.get("name"))}</option>')
    n = pending(eid)
    nf = failed(eid)
    if online:
        state = f'<span style="color:#16a34a">●</span> {esc(t("verbunden"))}' + (f' · v{esc(env.get("version"))}' if env.get("version") else "")
    else:
        state = f'<span style="color:#dc2626">●</span> <b>{esc(t("nicht erreichbar"))}</b>' + \
            (f' · {esc(t("Stand vom {0}", stamp))}' if stamp else "")
    if n:
        state += f' · <a href="/environments#q-{esc(eid)}" style="color:inherit"><b>{esc(t("{0} ausstehend", n))}</b></a>'
    if nf:
        state += f' · <a href="/environments#q-{esc(eid)}" style="color:#dc2626"><b>{esc(t("{0} fehlgeschlagen", nf))}</b></a>'
    nc = conflicts(eid)
    if nc:
        state += f' · <a href="/environments#q-{esc(eid)}" style="color:#f59e0b"><b>{esc(t("{0} Konflikte", nc))}</b></a>'
    if not online and env.get("copy_ts"):
        state += f' · 📦 {esc(t("Offline-Kopie vom {0}", core.datefmt.full(env["copy_ts"])))}'
    note = session.pop("env_note", None)
    note_html = ""
    if note:
        col = "#fee2e2;color:#7f1d1d" if note[0] == "err" else "#e0f2fe;color:#0c4a6e"
        note_html = f'<div style="padding:8px 14px;background:{col};font:14px system-ui">{esc(note[1])}</div>'
    back = esc(request.full_path.rstrip("?"))
    return (f'<div id="msenvbar" style="position:sticky;top:0;z-index:2147483000;font:13px/1.4 system-ui,sans-serif">'
            f'<div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:6px 14px;background:#1e293b;color:#f1f5f9">'
            f'<span>🌐 <b>{esc(t("Umgebung"))}:</b></span>'
            f'<select aria-label="{esc(t("Umgebung"))}" style="padding:2px 6px;border-radius:6px;max-width:220px" '
            f'onchange="location.href=\'/env/switch/\'+this.value+\'?back={urllib.parse.quote(back)}\'">{"".join(opts)}</select>'
            f'<span>{state}</span><span style="flex:1"></span>'
            f'<a href="/env/switch/local" style="color:#93c5fd">{esc(t("Zurück zu dieser Instanz"))}</a>'
            f'<a href="/environments" style="color:#93c5fd">{esc(t("Umgebungen"))}</a></div>{note_html}'
            + ("" if online else f'<div style="padding:6px 14px;background:#fef3c7;color:#78350f">'
               f'{esc(t("Offline-Ansicht aus der Offline-Kopie. Du kannst alles bearbeiten: Änderungen werden vorgemerkt und beim nächsten Abgleich übertragen. Starten, Testen und Durchsuchen gehen erst wieder mit Verbindung."))}'
               + (f'<br><b>✏️ {esc(t("Deine vorgemerkte Änderung ist in diesem Formular schon eingetragen."))}</b>' if filled else "")
               + '</div>')
            + "</div>")


def inject(data, eid, env, online=True, stamp=None, filled=0):
    bar = _bar(eid, env, online, stamp, filled).encode("utf-8")
    head = data[:200000].lower()
    start = head.find(b"<body")
    end = head.find(b">", start) + 1 if start >= 0 else 0
    if not end:
        return data
    return data[:end] + bar + data[end:]


def _error_page(env, text, status, offline=False):
    from flask import Response
    eid = next((k for k, v in load().items() if v is env or v.get("url") == env.get("url")), "")
    t = core.i18n.t
    page = (f'<!doctype html><html lang="{core.i18n.current()}"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{html.escape(env.get("name", ""))} · MirrorSync</title></head>'
            f'<body style="margin:0;background:#f6f7f9;color:#0f172a;font:15px system-ui,sans-serif">'
            f'<div style="max-width:620px;margin:40px auto;padding:22px;background:#fff;border:1px solid #e5e7eb;border-radius:12px">'
            f'<h2 style="margin-top:0">{"📴" if offline else "⚠"} {html.escape(env.get("name", ""))}</h2>'
            f'<p>{html.escape(text)}</p><p><a href="/environments">{html.escape(t("Umgebungen verwalten"))}</a> · '
            f'<a href="/env/switch/local">{html.escape(t("Zurück zu dieser Instanz"))}</a></p></div></body></html>')
    data = inject(page.encode("utf-8"), eid, env, online=not offline)
    return Response(data, status=status, headers=[("Content-Type", "text/html; charset=utf-8")])


# ---------------------------------------------------------------- Gegenseite: Zugriff einer Zentrale
def central_auth():
    """Auf der verwalteten Instanz: Anfrage einer Zentrale an die Weboberflaeche (Header X-MirrorSync-Central + Key).
    Liefert None (angemeldet, weiter wie eine GUI-Sitzung) oder eine Fehlerantwort."""
    from flask import g, request
    if not request.headers.get("X-MirrorSync-Central"):
        return False
    resp = core.api.authenticate(central=True)
    if resp is not None:
        return resp
    k = core.DB.get("apikey", g.api_key) or {}
    if not k.get("central"):
        g.user, g.access = None, core.roles.Access()
        return {"ok": False, "error": core.i18n.t("Dieser API-Key darf die Weboberfläche nicht bedienen (Option „Zentrale“ ist aus).")}, 403
    lang = request.headers.get("X-MirrorSync-Lang", "")
    if core.i18n.valid(lang):
        g.user_lang = lang
    g.central = urllib.parse.unquote(request.headers.get("X-MirrorSync-User", "")) or "?"
    g.central_from = urllib.parse.unquote(request.headers.get("X-MirrorSync-Central-Name", "")) or "Zentrale"
    return None


def central_after(resp):
    """Fehlermeldungen einer Seite (err/Flash) fuer die Zentrale als Header mitgeben (fuer vorgemerkte Aenderungen)."""
    from flask import g
    if g.get("central") and g.get("central_err"):
        resp.headers["X-MirrorSync-Error"] = urllib.parse.quote(str(g.central_err)[:500])
    return resp


# ---------------------------------------------------------------- Anzeige
def view(eid, env, with_queue=False):
    out = {"id": eid, "name": env.get("name", ""), "url": env.get("url", ""), "verify_tls": bool(env.get("verify", True)),
           "online": env.get("online"), "refused": bool(env.get("refused")), "version": env.get("version", ""),
           "last_ok": env.get("last_ok", ""), "last_check": env.get("last_check", ""), "last_error": env.get("last_error", ""),
           "pending": pending(eid), "failed": failed(eid), "cached_pages": cache_count(eid), "created": env.get("created", ""),
           "token_hint": (env.get("hint") or "")[:12] + "…", "conflicts": conflicts(eid),
           "copy_ts": env.get("copy_ts", ""), "copy_pages": int(env.get("copy_pages") or 0),
           "copy_bytes": int(env.get("copy_bytes") or 0), "copy_counts": env.get("copy_counts") or {},
           "copy_error": env.get("copy_error", ""), "copy_running": copy_running(eid), "last_sync": env.get("last_sync", "")}
    out.update(opts(env))
    if with_queue:
        out["queue"] = queue_view(eid)
    return out


def all_views():
    return [view(k, v) for k, v in sorted(load().items(), key=lambda kv: kv[1].get("name", "").lower())]


# ---------------------------------------------------------------- API-Weiterleitung (REST/MCP an eine Umgebung)
def api_call(eid, method, path, body=None, by=""):
    """REST-Aufruf an die Umgebung (/api/v1/...). Offline werden Aenderungen vorgemerkt. Liefert (status, daten)."""
    env = get(eid)
    if not env:
        return 404, {"error": core.i18n.t("Nicht gefunden.")}
    path = "/" + (path or "").lstrip("/")
    if not path.startswith("/api/v1/"):
        path = "/api/v1" + path
    p, _, q = path.partition("?")
    method = (method or "GET").upper()
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    h = _headers(env, by)
    h["Accept"] = "application/json"
    if body is not None:
        h["Content-Type"] = "application/json"
    write = method != "GET"
    if write and pending(eid) and env.get("online"):
        flush(eid)
    if not (write and pending(eid)):
        try:
            r = requests.request(method, env["url"] + path, data=raw or None, headers=h, timeout=(CONNECT_TIMEOUT, 120),
                                 verify=env.get("verify", True))
            try:
                data = r.json()
            except ValueError:
                data = {"text": r.text[:4000]}
            if not env.get("online"):
                _update(eid, online=True, last_ok=time.strftime("%Y-%m-%d %H:%M:%S"), last_error="")
            return r.status_code, data
        except Exception as e:  # noqa: BLE001
            msg = _neterr(e)
            _update(eid, online=False, last_error=msg, last_check=time.strftime("%Y-%m-%d %H:%M:%S"))
            if not write:
                return 503, {"error": core.i18n.t("Umgebung „{0}“ ist nicht erreichbar: {1}", env["name"], msg), "offline": True}
    if NO_QUEUE.search(p):
        return 503, {"error": core.i18n.t("Umgebung „{0}“ ist nicht erreichbar. Diese Aktion geht nur mit Verbindung.", env["name"]),
                     "offline": True}
    item = enqueue(eid, method, p, q, "application/json" if body is not None else "", raw, by, f"API {method} {p}", source="api")
    if not item:
        return 503, {"error": core.i18n.t("Zu viele ausstehende Änderungen ({0}). Bitte erst synchronisieren.", QUEUE_MAX)}
    return 202, {"ok": True, "queued": True, "id": item["id"], "pending": pending(eid),
                 "message": core.i18n.t("Umgebung „{0}“ ist gerade nicht erreichbar. Die Änderung ist vorgemerkt und wird beim nächsten "
                                        "Kontakt übertragen ({1} ausstehend).", env["name"], pending(eid))}
