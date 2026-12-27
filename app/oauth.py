"""OAuth 2.1 fuer den MCP-Server (seit 1.63.0): KI-Programme verbinden sich ohne API-Key.

Ablauf: Das Programm ruft /mcp auf, bekommt 401 mit einem Verweis auf die Beschreibung, weist sich ueber eine eigene
Adresse aus (Client ID Metadata Document) oder registriert sich, und oeffnet /oauth/authorize. Der Benutzer meldet sich
an, waehlt eine Rolle und erlaubt den Zugriff. Danach gelten bei jedem Aufruf die Rechte der Rolle, begrenzt auf die
Rechte des Benutzers.

Gespeichert wird in docs unter oauth_client, oauth_conn und oauth_token. Diese Bereiche stehen absichtlich nicht in
db.NS und damit nicht im Export. Tokens liegen nur als SHA-256 vor. Codes und offene Zustimmungen gibt es nur im
Arbeitsspeicher."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.parse

from flask import g, jsonify, redirect, request, session

try:
    import requests
except Exception:   # noqa: BLE001 - ohne requests nur Registrierung, keine eigene Adresse als Kennung
    requests = None

core = None
ACCESS, REFRESH = "mso_", "msr_"
CODE_S, ACCESS_S, REFRESH_S, GRACE_S = 120, 3600, 30 * 86400, 60
MAX_CLIENTS, MAX_REDIRECTS, MAX_PARKED = 1000, 10, 500
FRESH_S = 900          # so lange nach der Anmeldung darf man zustimmen, danach neu anmelden
SCOPES = ("mcp", "offline_access")
CIMD_HOSTS = ("claude.ai", "claude.com", "chatgpt.com", "vscode.dev")
CIMD_MAX, CIMD_TIMEOUT, CIMD_OK_S, CIMD_ERR_S = 65536, 5, 600, 30
LOOPBACK = ("localhost", "127.0.0.1", "[::1]")
# Feste Erlaubt-Liste der Rueckadressen (Rechner, Pfad als Regex). Dazu kommen der eigene PC und eigene Eintraege.
ALLOWED = [
    ("claude.ai", r"/api/mcp/auth_callback"), ("claude.com", r"/api/mcp/auth_callback"),
    ("chatgpt.com", r"/connector_platform_oauth_redirect"), ("chatgpt.com", r"/connector/oauth/[A-Za-z0-9_-]+"),
    ("oauth-redirect.googleusercontent.com", r"/(r|a)/user_bound_custom-mcp-[A-Za-z0-9_-]+"),
]
_lock = threading.RLock()
_parked = {}     # id -> {args, at}: Anfragen, waehrend sich der Benutzer anmeldet
_pending = {}    # id -> gepruefte Anfrage, die auf "Erlauben" wartet
_codes = {}      # sha256(code) -> {…}
_cimd = {}       # adresse -> (gueltig_bis, client | None, fehler)
_hits = {}       # (art, ip) -> [fensterstart, anzahl]
_cleaned = [0.0]


class OAuthError(Exception):
    def __init__(self, code, text, status=400):
        super().__init__(text)
        self.code, self.text, self.status = code, text, status


def _t(text, *a):
    return core.i18n.t(text, *a)


def _sha(v):
    return hashlib.sha256(v.encode()).hexdigest()


# ---------------------------------------------------------------- Einstellungen und Adresse
def base_url():
    """Eigene Adresse aus der Einstellung (nie aus dem Host-Header) oder "". Nur https, http nur am eigenen PC."""
    raw = (core.load_settings().get("public_url") or os.environ.get("PUBLIC_URL") or "").strip().rstrip("/")
    try:
        p = urllib.parse.urlsplit(raw)
        host = (p.hostname or "").lower()
    except ValueError:
        return ""
    if not host or p.query or p.fragment or p.username:
        return ""
    if p.scheme == "https" or (p.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")):
        return raw
    return ""


def enabled():
    return core.load_settings().get("oauth_enabled", True) is not False


def need_2fa():
    return core.load_settings().get("oauth_require_2fa", True) is not False


def offered():
    """Darf sich etwas Neues verbinden?"""
    return bool(enabled() and base_url())


def alive():
    """Beschreibung und Token-Endpunkt erreichbar? Auch ausgeschaltet, solange es verbundene Programme gibt."""
    return bool(base_url() and (enabled() or core.DB.get_map("oauth_conn")))


def own_entries():
    v = core.load_settings().get("oauth_redirects") or []
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def clean_entries(text):
    """Eigene Rueckadressen pruefen: eine je Zeile, https, am Ende ist /* erlaubt. Liefert (liste, fehler)."""
    out = []
    for line in (text if isinstance(text, list) else str(text or "").splitlines()):
        e = str(line).strip()
        if not e:
            continue
        probe = e[:-1] + "x" if e.endswith("/*") else e
        p = split_uri(probe)
        if not p or p["scheme"] != "https" or "*" in probe or (e.endswith("/*") and p["path"].count("/") < 2):
            return [], _t("Rückadresse ungültig: {0}. Nötig ist eine vollständige https-Adresse, am Ende darf /* stehen.", e[:200])
        if e not in out:
            out.append(e)
    if len(out) > 50:
        return [], _t("Höchstens {0} eigene Rückadressen.", 50)
    return out, None


# ---------------------------------------------------------------- Rueckadressen
_URI = re.compile(r"^(https?)://(\[::1\]|[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)(?::(\d{1,5}))?(/[^?#]*)?(\?[^#]*)?$")


def split_uri(uri):
    """Streng zerlegen oder None. Abgelehnt: Benutzername, Backslash, #, Steuerzeichen, Punkt-Pfade (auch kodiert)."""
    if not isinstance(uri, str) or len(uri) > 1000 or re.search(r"[\s\\@#<>\"'\x00-\x1f\x7f]", uri) or not uri.isascii():
        return None
    m = _URI.match(uri)
    if not m:
        return None
    scheme, host, port, path, query = m.group(1), m.group(2).lower(), m.group(3), m.group(4) or "", m.group(5) or ""
    if re.search(r"%(2e|2f|5c|00|0a|0d|25)", path, re.I) or any(s in (".", "..") for s in path.split("/")) or "//" in path:
        return None
    if ".." in host or (port and not 1 <= int(port) <= 65535):
        return None
    local = host in LOOPBACK
    if scheme == "http" and not local:
        return None
    if scheme == "https" and port == "443":
        port = None
    return {"scheme": scheme, "host": host, "port": port, "path": path, "query": query, "local": local}


def same_uri(a, b):
    """Genauer Vergleich, nur am eigenen PC ist der Port egal (RFC 8252)."""
    if a == b:
        return True
    x, y = split_uri(a), split_uri(b)
    return bool(x and y and x["local"] and y["local"]
                and all(x[k] == y[k] for k in ("scheme", "host", "path", "query")))


def redirect_allowed(uri):
    """(erlaubt, bekannt): bekannt = Anbieter der festen Liste, sonst eigener PC oder eigener Eintrag."""
    p = split_uri(uri)
    if not p:
        return False, False
    if p["local"]:
        return True, False
    if not p["port"] and not p["query"]:
        for host, rx in ALLOWED:
            if p["host"] == host and re.fullmatch(rx, p["path"]):
                return True, True
    for e in own_entries():
        if e == uri or (e.endswith("/*") and uri.startswith(e[:-1]) and len(uri) > len(e) - 1 and not p["query"]):
            return True, False
    return False, False


# ---------------------------------------------------------------- Programme (Clients)
def clean_name(v, default="MCP"):
    """Name von aussen: ohne Umbrueche, unsichtbare Zeichen und Richtungswechsel, hoechstens 60 Zeichen."""
    s = "".join(c for c in str(v or "") if c.isprintable() and not 0x2028 <= ord(c) <= 0x202e
                and not 0x2060 <= ord(c) <= 0x206f and not 0x200b <= ord(c) <= 0x200f and ord(c) != 0xfeff)
    return re.sub(r"\s+", " ", s).strip()[:60] or default


def _cimd_hosts():
    return set(CIMD_HOSTS) | {split_uri(e.replace("*", "x"))["host"] for e in own_entries() if split_uri(e.replace("*", "x"))}


def _fetch_cimd(url):
    p = split_uri(url)
    if not p or p["scheme"] != "https" or p["port"] or p["query"] or p["path"] in ("", "/") or p["host"] not in _cimd_hosts():
        raise OAuthError("invalid_client", "Unknown client_id")
    now = time.time()
    with _lock:
        hit = _cimd.get(url)
    if hit and hit[0] > now:
        if hit[1] is None:
            raise OAuthError("invalid_client", hit[2])
        return hit[1]
    client, err = None, "client metadata document could not be loaded"
    try:
        if requests is None:
            raise ValueError("requests missing")
        end = now + CIMD_TIMEOUT
        with requests.get(url, timeout=CIMD_TIMEOUT, allow_redirects=False, stream=True,
                          headers={"Accept": "application/json", "User-Agent": "MirrorSync"}) as r:
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code}")
            raw = b""
            for chunk in r.iter_content(8192):
                raw += chunk
                if len(raw) > CIMD_MAX or time.time() > end:
                    raise ValueError("too large or too slow")
        doc = json.loads(raw.decode("utf-8"))
        if not isinstance(doc, dict) or doc.get("client_id") != url:
            raise ValueError("client_id mismatch")
        uris = [u for u in doc.get("redirect_uris") or [] if split_uri(u)]
        if not uris:
            raise ValueError("no usable redirect_uris")
        if doc.get("token_endpoint_auth_method", "none") not in ("none", None, "private_key_jwt"):
            raise ValueError("auth method not supported")
        client = {"id": url, "name": clean_name(doc.get("client_name"), p["host"]), "redirect_uris": uris[:50],
                  "method": "none", "secret": "", "cimd": True}
    except Exception as e:   # noqa: BLE001
        print(f"OAuth: Beschreibung {url} nicht ladbar: {e}", flush=True)
    with _lock:
        if len(_cimd) > 200:
            _cimd.clear()
        _cimd[url] = (now + (CIMD_OK_S if client else CIMD_ERR_S), client, err)
    if not client:
        raise OAuthError("invalid_client", err)
    return client


def get_client(cid):
    if not isinstance(cid, str) or not cid or len(cid) > 1000:
        raise OAuthError("invalid_client", "Unknown client_id")
    if cid.startswith("https://"):
        return _fetch_cimd(cid)
    c = core.DB.get("oauth_client", cid) if re.fullmatch(r"msc_[A-Za-z0-9_-]{10,60}", cid) else None
    if not c:
        raise OAuthError("invalid_client", "Unknown client_id")
    return dict(c, id=cid)


def _delete(ns, keys):
    with core.DB.tx() as c:
        c.executemany("DELETE FROM docs WHERE ns=? AND key=?", [(ns, k) for k in keys])


def register_client(data):
    if not isinstance(data, dict):
        raise OAuthError("invalid_client_metadata", "JSON object expected")
    raw = data.get("redirect_uris")
    if not isinstance(raw, list) or not raw or len(raw) > MAX_REDIRECTS:
        raise OAuthError("invalid_redirect_uri", f"1 to {MAX_REDIRECTS} redirect_uris required")
    uris = list(dict.fromkeys(u for u in raw if split_uri(u)))   # eigene Schemata (cursor://) fallen weg
    if not uris:
        raise OAuthError("invalid_redirect_uri", "https or loopback redirect_uri required")
    method = data.get("token_endpoint_auth_method") or "client_secret_basic"
    if method not in ("none", "client_secret_basic", "client_secret_post"):
        raise OAuthError("invalid_client_metadata", "token_endpoint_auth_method not supported")
    grants = data.get("grant_types") or ["authorization_code"]
    if not isinstance(grants, list) or "authorization_code" not in grants:
        raise OAuthError("invalid_client_metadata", "grant_type authorization_code required")
    cid = "msc_" + secrets.token_urlsafe(18)
    secret = "" if method == "none" else secrets.token_urlsafe(32)
    now = int(time.time())
    name = clean_name(data.get("client_name"))
    with _lock:
        have = core.DB.get_map("oauth_client")
        if len(have) >= MAX_CLIENTS:   # unbenutzte verdraengen, aelteste zuerst
            used = {c.get("client") for c in core.DB.get_map("oauth_conn").values()} | {p["client"]["id"] for p in _pending.values()}
            free = sorted((k for k in have if k not in used), key=lambda k: have[k].get("created", 0))
            if not free:
                raise OAuthError("temporarily_unavailable", "Too many registered clients", 503)
            _delete("oauth_client", free[:max(1, len(have) - MAX_CLIENTS + 1)])
        core.DB.put("oauth_client", cid, {"name": name, "redirect_uris": uris, "method": method,
                                          "secret": _sha(secret) if secret else "", "created": now})
    out = {"client_id": cid, "client_id_issued_at": now, "client_name": name, "redirect_uris": uris,
           "token_endpoint_auth_method": method, "grant_types": ["authorization_code", "refresh_token"],
           "response_types": ["code"], "scope": " ".join(SCOPES)}
    if secret:
        out.update(client_secret=secret, client_secret_expires_at=0)
    return out


# ---------------------------------------------------------------- Tokens
def _mac(body):
    key = hashlib.sha256(("mirrorsync-oauth-v1|" + str(core.app.secret_key)).encode()).digest()
    return base64.urlsafe_b64encode(hmac.new(key, body.encode(), hashlib.sha256).digest()[:18]).decode()


def new_token(prefix):
    body = prefix + secrets.token_urlsafe(24)
    return body + _mac(body)


def genuine(token):
    """Stammt das Token von dieser Instanz? Auch laengst geloeschte erkennt der Server so wieder."""
    return isinstance(token, str) and len(token) == 60 and token.isascii() and hmac.compare_digest(_mac(token[:36]), token[36:])


def _pw_mark(u):
    return _sha("pw|" + str((u or {}).get("hash") or ""))[:24]


def drop_conn(cid, why="", user=None):
    """Verbindung samt Tokens loeschen."""
    with _lock:
        c = core.DB.get("oauth_conn", cid)
        toks = [k for k, t in core.DB.get_map("oauth_token").items() if t.get("conn") == cid]
        _delete("oauth_token", toks)
        _delete("oauth_conn", [cid])
        for h, x in list(_codes.items()):
            if x.get("conn") == cid:
                x["conn"] = None
    if c:
        core.audit_add("api", "KI-Programm getrennt", c["name"], detail=why, user=user)
    return c


def check_conn(cid):
    """(verbindung, benutzer, grund). grund "" = in Ordnung, "gesperrt" = voruebergehend, sonst ist sie beendet."""
    c = core.DB.get("oauth_conn", cid) if cid else None
    if not c:
        return None, None, "getrennt"
    u = core.store.get(c["user"])
    why = core.users.inactive_reason(u) if u else "gelöscht"
    if why == "gesperrt":
        return c, u, "gesperrt"
    if why:
        why = "Benutzer " + why
    elif c.get("pw") != _pw_mark(u):
        why = "neues Passwort"
    elif int(c.get("seen") or 0) < time.time() - REFRESH_S:
        why = "30 Tage nicht benutzt"
    if why:
        drop_conn(cid, why, user="System")
        return None, None, why
    return c, u, ""


def cleanup(force=False):
    """Abgelaufene Tokens und ruhende Verbindungen entfernen, hoechstens alle 10 Minuten."""
    now = time.time()
    if not force and now - _cleaned[0] < 600:
        return
    _cleaned[0] = now
    with _lock:
        _delete("oauth_token", [k for k, t in core.DB.get_map("oauth_token").items() if t.get("exp", 0) < now])
        for cid in list(core.DB.get_map("oauth_conn")):
            check_conn(cid)


def _issue(cid):
    now = int(time.time())
    a, r = new_token(ACCESS), new_token(REFRESH)
    with core.DB.tx():
        core.DB.put("oauth_token", _sha(a), {"conn": cid, "kind": "access", "exp": now + ACCESS_S})
        core.DB.put("oauth_token", _sha(r), {"conn": cid, "kind": "refresh", "exp": now + REFRESH_S})
    return {"access_token": a, "token_type": "Bearer", "expires_in": ACCESS_S, "refresh_token": r, "scope": " ".join(SCOPES)}


def client_auth(form):
    """Programm am Token-Endpunkt pruefen: ohne Geheimnis, Basic-Header oder Formularfeld."""
    cid, sec = form.get("client_id", ""), form.get("client_secret", "")
    h = request.headers.get("Authorization", "")
    if h.lower().startswith("basic "):
        try:
            a, _, b = base64.b64decode(h[6:].strip(), validate=True).decode().partition(":")
        except ValueError:
            raise OAuthError("invalid_client", "Malformed Authorization header", 401) from None
        a, b = urllib.parse.unquote_plus(a), urllib.parse.unquote_plus(b)
        if cid and cid != a:
            raise OAuthError("invalid_client", "client_id mismatch", 401)
        cid, sec = a, b
    c = get_client(cid)
    if c["method"] != "none" and not (sec and hmac.compare_digest(c["secret"], _sha(sec))):
        raise OAuthError("invalid_client", "Client authentication failed", 401)
    return c


def _resource_ok(v):
    b = base_url()
    return not v or v.rstrip("/") in (b + "/mcp", b)


def exchange_code(form, client):
    code = form.get("code", "")
    h = _sha(code)
    with _lock:
        now = time.time()
        for k in [k for k, x in _codes.items() if x["exp"] + 600 < now]:
            _codes.pop(k, None)
        x = _codes.get(h)
        if not x:
            raise OAuthError("invalid_grant", "Code is invalid or expired")
        if x["used"]:   # zweimal benutzt: jemand hat ihn mitgelesen, die Verbindung endet
            if x.get("conn"):
                drop_conn(x["conn"], "Code zweimal benutzt", user="System")
            raise OAuthError("invalid_grant", "Code was already used")
        x["used"] = True
        ver = form.get("code_verifier", "")
        chal = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).decode().rstrip("=")
        if x["exp"] < now or x["client"] != client["id"] or form.get("redirect_uri", "") != x["redirect_uri"] \
                or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", ver) or not hmac.compare_digest(chal, x["challenge"]) \
                or not _resource_ok(form.get("resource")):
            raise OAuthError("invalid_grant", "Code, redirect_uri, client or code_verifier does not match")
        u = core.store.get(x["user"])
        if not u or core.users.inactive_reason(u) or _pw_mark(u) != x["pw"]:
            raise OAuthError("invalid_grant", "User is not active")
        cid = secrets.token_hex(6)
        names = {c["name"] for c in core.DB.get_map("oauth_conn").values()}
        name, n = x["name"], 2
        while name in names:
            name, n = f"{x['name']} {n}", n + 1
        core.DB.put("oauth_conn", cid, {
            "name": name, "client": client["id"], "client_name": client["name"], "host": x["host"], "user": x["user"],
            "role": x["role"], "pw": x["pw"], "created": time.strftime("%Y-%m-%d %H:%M"), "seen": int(now),
            "last_used": "", "last_ip": "", "uses": 0})
        x["conn"] = cid
        return _issue(cid)


def refresh(form, client):
    tok = form.get("refresh_token", "")
    if not genuine(tok):
        core._fail()
        core._record_login("MCP", False, "Erneuerungs-Token ungültig")
        raise OAuthError("invalid_grant", "Refresh token is invalid")
    h = _sha(tok)
    with _lock:
        t = core.DB.get("oauth_token", h)
        now = int(time.time())
        if not t or t.get("kind") != "refresh" or t.get("exp", 0) < now:
            raise OAuthError("invalid_grant", "Refresh token is no longer valid")
        c, _, why = check_conn(t["conn"])
        if why == "gesperrt":
            raise OAuthError("temporarily_unavailable", "User is locked at the moment", 503)
        if why:
            raise OAuthError("invalid_grant", "Connection was ended")
        if c["client"] != client["id"]:
            raise OAuthError("invalid_grant", "Refresh token belongs to another client")
        if not _resource_ok(form.get("resource")):
            raise OAuthError("invalid_target", "Unknown resource")
        if t.get("used") and now - t["used"] > GRACE_S:
            drop_conn(t["conn"], "altes Erneuerungs-Token erneut benutzt", user="System")
            raise OAuthError("invalid_grant", "Refresh token was already used")
        if not t.get("used"):
            core.DB.put("oauth_token", h, dict(t, used=now))
        c["seen"] = now
        core.DB.put("oauth_conn", t["conn"], c)
        return _issue(t["conn"])


# ---------------------------------------------------------------- Anmeldung am MCP-Server
def challenge(with_token=False, error="invalid_token"):
    """Inhalt von WWW-Authenticate fuer 401 an /mcp."""
    if not alive():
        return 'Bearer realm="MirrorSync"'
    out = f'Bearer resource_metadata="{base_url()}/.well-known/oauth-protected-resource/mcp", scope="mcp"'
    return out + (f', error="{error}"' if with_token else "")


def login(token):
    """Zugangs-Token pruefen und g setzen. Liefert None oder (status, meldung)."""
    if not genuine(token):
        core._fail()
        core._record_login("MCP", False, "Zugangs-Token ungültig")
        return 401, _t("Zugangs-Token ungültig.")
    if not request.path.startswith("/mcp"):
        return 401, _t("Dieses Token gilt nur für den MCP-Server. Für die REST-API einen API-Key benutzen.")
    t = core.DB.get("oauth_token", _sha(token))
    if not t or t.get("kind") != "access" or t.get("exp", 0) < time.time():
        return 401, _t("Zugangs-Token abgelaufen oder widerrufen.")
    c, u, why = check_conn(t["conn"])
    if why == "gesperrt":
        return 403, _t("Dieses Konto ist zurzeit gesperrt.")
    if why:
        return 401, _t("Diese Verbindung wurde beendet. Bitte das Programm neu verbinden.")
    if core.needs_2fa(u):
        return 403, _t("Bitte zuerst die Zwei-Faktor-Anmeldung einrichten (Einstellungen → Mein Konto).")
    if not core.role_store.get(c["role"]):
        return 403, _t("Die Rolle dieser Verbindung gibt es nicht mehr.")
    ip, now = core._client_ip(), time.strftime("%Y-%m-%d %H:%M")
    if c.get("last_used") != now or c.get("last_ip") != ip:   # hoechstens einmal pro Minute schreiben
        with _lock:
            if core.DB.get("oauth_conn", t["conn"]):
                c.update(last_used=now, last_ip=ip, seen=int(time.time()), uses=int(c.get("uses") or 0) + 1)
                core.DB.put("oauth_conn", t["conn"], c)
    g.user, g.owner = f"MCP:{c['name']}", c["user"]
    g.access = access_for(c, u)
    g.role = c["role"] if c["role"] != "admin" or u.get("role") == "admin" else u.get("role")
    g.api_key = "oauth:" + t["conn"]
    return None


def access_for(c, u):
    """Rechte der Rolle, begrenzt auf die des Benutzers, bei jedem Aufruf frisch."""
    mine = core.make_access(c["user"], u.get("role"))
    return core.roles.LimitedAccess(mine, core.role_store.get(c["role"]))


def lang_of():
    return core.i18n.user_choice((core.store.get(g.get("owner")) or {}).get("lang")) or core.i18n.default_lang


# ---------------------------------------------------------------- Anzeige
def connections(user=None):
    """Verbundene Programme fuer die Oberflaeche und die API, neueste Nutzung zuerst."""
    cleanup()
    out = []
    for cid, c in core.DB.get_map("oauth_conn").items():
        if user and c["user"] != user:
            continue
        out.append({"id": cid, "name": c["name"], "program": c.get("client_name", ""), "host": c.get("host", ""), "user": c["user"],
                    "role": c["role"], "role_name": (core.role_store.get(c["role"]) or {}).get("name", c["role"]),
                    "created": c.get("created", ""), "last_used": c.get("last_used", ""), "last_ip": c.get("last_ip", "")})
    return sorted(out, key=lambda x: (x["last_used"] or x["created"]), reverse=True)


# ---------------------------------------------------------------- Routen
def is_path(path):
    """Oeffentliche Pfade, die sich selbst um die Anmeldung kuemmern."""
    return path.startswith("/oauth/") or path.startswith("/.well-known/oauth-") or path == "/.well-known/openid-configuration" \
        or path.startswith("/.well-known/openid-configuration/")


def _limit(kind, n, sec=600):
    """Anfragen je IP begrenzen. True = zu viele."""
    k, now = (kind, core._client_ip()), time.time()
    with _lock:
        if len(_hits) > 5000:
            for x in [x for x, w in _hits.items() if now - w[0] > sec]:
                _hits.pop(x, None)
        w = _hits.setdefault(k, [now, 0])
        if now - w[0] > sec:
            w[0], w[1] = now, 0
        w[1] += 1
        return w[1] > n


def _json(data, status=200):
    r = jsonify(data)
    r.status_code = status
    r.headers["Cache-Control"], r.headers["Pragma"] = "no-store", "no-cache"
    return r


def _err_json(e):
    r = _json({"error": e.code, "error_description": e.text}, e.status)
    if e.status == 401:
        r.headers["WWW-Authenticate"] = 'Basic realm="MirrorSync"'
    return r


def _back(uri, **params):
    """Zurueck zum Programm: Parameter anhaengen, state und iss immer dabei."""
    q = {k: v for k, v in params.items() if v}
    q["iss"] = base_url()
    return redirect(uri + ("&" if "?" in uri else "?") + urllib.parse.urlencode(q), 303)


def _page(status=200, **kw):
    from flask import make_response
    r = make_response(core.render_template("oauth.html", **kw), status)
    # eigene Kopfzeilen vor dem allgemeinen Schutz: nie in einem Rahmen, nichts weitergeben, nicht speichern
    r.headers["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


ARGS = ("client_id", "redirect_uri", "response_type", "code_challenge", "code_challenge_method", "state", "resource", "scope",
        "prompt", "response_mode")


def _park(args):
    now = time.time()
    with _lock:
        for k in [k for k, x in _parked.items() if now - x["at"] > 900]:
            _parked.pop(k, None)
        while len(_parked) >= MAX_PARKED:
            _parked.pop(next(iter(_parked)))
        rid = secrets.token_urlsafe(16)
        _parked[rid] = {"args": args, "at": now}
    return rid


def register(app, core_module):
    global core
    core = core_module
    core.PUBLIC.update({"/oauth/authorize"})
    core.ENDPOINT_PERMS.update({"mcp_settings": "system.api", "mcp_conn_revoke": "system.api", "account_app_revoke": None})
    core.AUDIT_EP.update({"mcp_settings": ["settings"]})

    def missing():
        return _json({"error": "not_found"}, 404)

    @app.get("/.well-known/<path:rest>")
    def oauth_wellknown(rest):
        if rest in ("oauth-protected-resource", "oauth-protected-resource/mcp") and alive():
            b = base_url()
            return _json({"resource": b + "/mcp", "authorization_servers": [b], "scopes_supported": ["mcp"],
                          "bearer_methods_supported": ["header"], "resource_name": "MirrorSync"})
        if rest == "oauth-authorization-server" and alive():
            b = base_url()
            return _json({"issuer": b, "authorization_endpoint": b + "/oauth/authorize", "token_endpoint": b + "/oauth/token",
                          "registration_endpoint": b + "/oauth/register", "revocation_endpoint": b + "/oauth/revoke",
                          "response_types_supported": ["code"], "response_modes_supported": ["query"],
                          "grant_types_supported": ["authorization_code", "refresh_token"],
                          "code_challenge_methods_supported": ["S256"],
                          "token_endpoint_auth_methods_supported": ["none", "client_secret_basic", "client_secret_post"],
                          "scopes_supported": list(SCOPES), "client_id_metadata_document_supported": True,
                          "authorization_response_iss_parameter_supported": True})
        return missing()

    @app.post("/oauth/register")
    def oauth_register():
        if not offered():
            return missing()
        if _limit("register", 40):
            return _json({"error": "temporarily_unavailable", "error_description": "Too many requests"}, 429)
        if (request.content_length or 0) > CIMD_MAX:
            return _json({"error": "invalid_client_metadata", "error_description": "Too large"}, 413)
        try:
            return _json(register_client(request.get_json(silent=True)), 201)
        except OAuthError as e:
            return _err_json(e)

    @app.post("/oauth/token")
    def oauth_token():
        if not alive():
            return missing()
        if _limit("token", 300) or core._locked():
            return _json({"error": "temporarily_unavailable", "error_description": "Too many requests"}, 429)
        try:
            f = request.form
            if any(len(f.getlist(k)) > 1 for k in f):
                raise OAuthError("invalid_request", "Parameters must not repeat")
            client = client_auth(f)
            gt = f.get("grant_type")
            if gt == "authorization_code":
                return _json(exchange_code(f, client))
            if gt == "refresh_token":
                return _json(refresh(f, client))
            raise OAuthError("unsupported_grant_type", "authorization_code or refresh_token expected")
        except OAuthError as e:
            return _err_json(e)

    @app.post("/oauth/revoke")
    def oauth_revoke():
        """RFC 7009: antwortet immer mit 200. Wer ein gueltiges Token hat, darf seine Verbindung beenden."""
        if not alive():
            return missing()
        tok = request.form.get("token", "")
        if not _limit("token", 300) and genuine(tok):
            t = core.DB.get("oauth_token", _sha(tok))
            if t:
                drop_conn(t["conn"], "vom Programm abgemeldet", user="System")
        return _json({})

    @app.route("/oauth/<path:rest>", methods=["GET", "POST"])
    def oauth_other(rest):
        return missing()

    def fail(text, status=400):
        return _page(status, mode="error", err=text)

    @app.route("/oauth/authorize", methods=["GET", "POST"])
    def oauth_authorize():
        if not offered():
            return fail(_t("Die Anmeldung für KI-Programme ist ausgeschaltet oder es fehlt eine öffentliche Adresse mit https."), 404)
        if request.method == "POST":
            return decide()
        if _limit("authorize", 120):
            return fail(_t("Zu viele Anfragen. Bitte später noch einmal versuchen."), 429)
        rid = request.args.get("r")
        if rid:
            with _lock:
                p = _parked.get(rid)
            if not p or time.time() - p["at"] > 900:
                return fail(_t("Die Anfrage ist abgelaufen. Bitte das Verbinden im Programm neu starten."))
            args = p["args"]
        else:
            if any(len(request.args.getlist(k)) > 1 for k in ARGS) or len(request.query_string) > 8000:
                return fail(_t("Die Anfrage des Programms ist ungültig."))
            args = {k: request.args[k] for k in ARGS if k in request.args}
        # Anmeldung: frisch und mit zweitem Faktor. Die ganze Anfrage wartet solange im Arbeitsspeicher.
        fresh = g.user and time.time() - float(session.get("auth_at") or 0) < FRESH_S
        if not fresh:
            return redirect(core.url_for("login", next="/oauth/authorize?r=" + (rid or _park(args)), why="mcp"))
        # Programm und Rueckadresse zuerst: solange sie nicht feststehen, bleibt jeder Fehler auf dieser Seite
        try:
            client = get_client(args.get("client_id", ""))
        except OAuthError:
            return fail(_t("Dieses Programm ist unbekannt. Bitte das Verbinden im Programm neu starten."))
        uri = args.get("redirect_uri") or ""
        if not split_uri(uri) or not any(same_uri(uri, x) for x in client["redirect_uris"]):
            return fail(_t("Die Rückadresse gehört nicht zu diesem Programm."))
        allowed, known = redirect_allowed(uri)
        if not allowed:
            return _page(400, mode="error", uri=uri, can_edit=core.can("system.api"),
                         err=_t("Diese Rückadresse ist nicht freigegeben. Vertraust du dem Programm, trage sie unter Einstellungen → KI-Programme (MCP) ein."))
        state = args.get("state", "")
        chal = args.get("code_challenge") or ""
        if args.get("response_type") != "code" or args.get("response_mode", "query") != "query":
            return _back(uri, error="unsupported_response_type", state=state)
        if args.get("code_challenge_method") != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}", chal):
            return _back(uri, error="invalid_request", error_description="PKCE with S256 required", state=state)
        if not _resource_ok(args.get("resource")):
            return _back(uri, error="invalid_target", state=state)
        if not core.can("system.api"):
            return _page(403, mode="error", err=_t("Zum Verbinden brauchst du das Recht „{0}“.", ": ".join(_t(x) for x in core.roles.PERM_LABELS.get("system.api", "system.api").split(": ", 1))))
        if (need_2fa() and not session.get("auth_strong")) or core.needs_2fa(core.store.get(g.user)):
            return _page(403, mode="no2fa")
        p = split_uri(uri)
        pid, csrf = secrets.token_urlsafe(16), secrets.token_urlsafe(24)
        now = time.time()
        with _lock:
            _parked.pop(rid, None)
            for k in [k for k, x in _pending.items() if now - x["at"] > 900]:
                _pending.pop(k, None)
            while len(_pending) >= MAX_PARKED:
                _pending.pop(next(iter(_pending)))
            _pending[pid] = {"at": now, "user": g.user, "csrf": csrf, "client": client, "uri": uri, "state": state, "challenge": chal,
                             "host": p["host"]}
        session["oauth_csrf"] = csrf
        return consent(pid, _pending[pid], known)

    def consent(pid, x, known, err=None, status=200):
        rs = {k: r for k, r in core.role_store.load().items() if core.within(r)}
        p = split_uri(x["uri"])
        return _page(status, mode="consent", pid=pid, csrf=x["csrf"], client=x["client"], host=x["host"], local=p["local"], known=known,
                     roles=rs, err=err, target=x["uri"].split("?")[0])

    def decide():
        f = request.form
        with _lock:
            x = _pending.get(f.get("pid", ""))
        origin = request.headers.get("Origin")
        b = urllib.parse.urlsplit(base_url())
        if not g.user or not x or x["user"] != g.user or time.time() - x["at"] > 900 \
                or not hmac.compare_digest(session.get("oauth_csrf") or "-", x["csrf"]) \
                or not hmac.compare_digest(f.get("csrf", ""), x["csrf"]) \
                or (origin not in (None, "null") and origin.lower() not in (f"{b.scheme}://{b.netloc}".lower(), request.host_url.rstrip("/").lower())):
            return fail(_t("Die Anfrage ist abgelaufen. Bitte das Verbinden im Programm neu starten."))
        if f.get("decision") != "allow":
            with _lock:
                _pending.pop(f["pid"], None)
            return _back(x["uri"], error="access_denied", state=x["state"])
        role = core.role_store.get(f.get("role", ""))
        if not core.can("system.api") or (need_2fa() and not session.get("auth_strong")):
            return fail(_t("Keine Berechtigung"), 403)
        if not role or not core.within(role):
            return consent(f["pid"], x, redirect_allowed(x["uri"])[1], _t("Bitte eine Rolle wählen."), 400)
        with _lock:
            if _pending.pop(f["pid"], None) is None:
                return fail(_t("Die Anfrage ist abgelaufen. Bitte das Verbinden im Programm neu starten."))
            session.pop("oauth_csrf", None)
            code = secrets.token_urlsafe(32)
            name = clean_name(f.get("name"), x["client"]["name"])
            _codes[_sha(code)] = {"exp": time.time() + CODE_S, "used": False, "client": x["client"]["id"], "redirect_uri": x["uri"],
                                  "challenge": x["challenge"], "user": g.user, "role": f["role"], "name": name, "host": x["host"],
                                  "pw": _pw_mark(core.store.get(g.user)), "conn": None}
        cleanup()
        core.audit_add("api", "KI-Programm verbunden", name, detail=f"Rolle {role['name']}, Zielrechner {x['host']}")
        return _back(x["uri"], code=code, state=x["state"])

    @app.post("/settings/mcp/conn/<cid>/revoke")
    def mcp_conn_revoke(cid):
        c = drop_conn(cid, f"von {g.user}")
        session["flash"] = _t("„{0}“ getrennt. Das Programm hat ab sofort keinen Zugriff mehr.", c["name"]) if c else _t("Diese Verbindung gibt es nicht mehr.")
        return redirect("/settings/mcp#conns")

    @app.post("/account/apps/<cid>/revoke")
    def account_app_revoke(cid):
        c = core.DB.get("oauth_conn", cid)
        if c and c["user"] == g.user:
            drop_conn(cid, "eigenes Konto")
            session["flash"] = _t("„{0}“ getrennt. Das Programm hat ab sofort keinen Zugriff mehr.", c["name"])
        return redirect("/account#apps")
