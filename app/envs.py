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
"""
import base64
import gzip
import hashlib
import html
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
CACHE_PAGES = 200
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


def create(name, url, tok, verify=True, by=""):
    with _lock:
        data = load()
        eid = secrets.token_hex(4)
        while eid in data:
            eid = secrets.token_hex(4)
        data[eid] = {"name": name, "url": url, "token": core.api.seal(tok), "verify": bool(verify),
                     "created": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by, "online": None, "last_ok": "",
                     "last_check": "", "last_error": "", "version": "", "hint": tok[:12]}
        save(data)
        return eid


def edit(eid, name=None, url=None, tok=None, verify=None):
    kw = {}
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
                x.update(status="pending", error="")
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
    sent = bad = 0
    with _lock:
        q = queue(eid)
    for item in q:
        if item.get("status") != "pending":
            continue
        if limit is not None and sent + bad >= limit:
            break
        url = env["url"] + item["path"] + (("?" + item["query"]) if item.get("query") else "")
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
            sent += 1
    if sent or bad:
        core.audit_add("system", "Umgebung synchronisiert", env["name"], user="System",
                       detail=core.i18n.t("{0} übertragen, {1} fehlgeschlagen", sent, bad))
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
    ok, info = check(eid)
    if not ok:
        return {"ok": False, "online": bool((get(eid) or {}).get("online")), "error": info, "pending": pending(eid)}
    s, b, p = flush(eid)
    return {"ok": True, "online": True, "version": info, "sent": s, "failed": b, "pending": p}


def _loop():
    time.sleep(15)
    while True:
        try:
            for eid, env in list(load().items()):
                last = env.get("last_check") or ""
                due = not last or time.time() - time.mktime(time.strptime(last, "%Y-%m-%d %H:%M:%S")) >= CHECK_EVERY
                if due or (pending(eid) and env.get("online") is False):
                    ok, _ = check(eid)
                    if ok and pending(eid):
                        flush(eid)
        except Exception as e:  # noqa: BLE001
            print(f"Umgebungen: {e}", flush=True)
        time.sleep(20)


def start():
    if requests is None:
        print("Umgebungen: Python-Paket requests fehlt.", flush=True)
        return
    threading.Thread(target=_loop, daemon=True, name="envs").start()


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
    c = _cache_get(eid, path_qs)
    if c and c["ctype"].startswith("text/html"):
        return Response(inject(c["data"], eid, env, online=False, stamp=c.get("ts")), status=200,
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
    back_path = back[len(request.host_url) - 1:] if back.startswith(request.host_url) else "/"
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


def _bar(eid, env, online, stamp=None):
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
               f'{esc(t("Offline-Ansicht aus dem Zwischenspeicher. Änderungen werden vorgemerkt und beim nächsten Kontakt übertragen. Starten, Testen und Durchsuchen gehen erst wieder mit Verbindung."))}</div>')
            + "</div>")


def inject(data, eid, env, online=True, stamp=None):
    bar = _bar(eid, env, online, stamp).encode("utf-8")
    m = re.search(rb"<body[^>]*>", data[:200000], re.I)
    if not m:
        return data
    return data[:m.end()] + bar + data[m.end():]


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
           "token_hint": (env.get("hint") or "")[:12] + "…"}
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
