"""Start-Webhooks (seit 1.59.0): Aufgaben oder Gruppen per Link starten, ohne Anmeldung, z. B. aus Home Assistant
(rest_command), n8n (HTTP Request), Node-RED, Shortcuts oder curl.

Jeder Webhook hat eine eigene geheime Adresse /hook/<id>/<token>. Gespeichert wird nur eine Pruefsumme des Tokens,
er ist also nur beim Anlegen (oder neu Erzeugen) sichtbar. POST loest die eingestellte Aktion aus, GET liefert den
Status (oder loest ebenfalls aus, wenn das ausdruecklich erlaubt ist). Die Zugriffsregeln (IP-Adresse, Land) gelten."""
import hashlib
import hmac
import json
import secrets
import threading
import time

ACTIONS = ("run", "dry", "verify", "restore", "stop", "status")
_lock = threading.RLock()
_rate = {}    # id -> [zeitpunkte]
RATE_MAX = 30  # Aufrufe pro Minute und Webhook


def _hash(token):
    return hashlib.sha256(("mirrorsync-hook:" + token).encode("utf-8")).hexdigest()


class HookStore:
    def __init__(self, db):
        self.db = db

    def load(self):
        try:
            d = json.loads(self.db.meta("start_hooks") or "{}")
        except ValueError:
            d = {}
        return d if isinstance(d, dict) else {}

    def save(self, data):
        with _lock:
            self.db.set_meta("start_hooks", json.dumps(data, ensure_ascii=False))

    def create(self, name, target, action, by, allow_get=False):
        """Neuer Webhook. Liefert (id, token); der Token ist nur jetzt im Klartext bekannt."""
        with _lock:
            data = self.load()
            hid = secrets.token_hex(4)
            while hid in data:
                hid = secrets.token_hex(4)
            token = secrets.token_urlsafe(24)
            data[hid] = {"name": (name or "").strip()[:80] or "Webhook", "target": target, "action": action,
                         "hash": _hash(token), "created": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by or "",
                         "enabled": True, "allow_get": bool(allow_get), "count": 0, "last_used": "", "last_ip": "",
                         "last_result": "", "hint": token[:4]}
            self.save(data)
            return hid, token

    def update(self, hid, **kw):
        with _lock:
            data = self.load()
            if hid not in data:
                return False
            data[hid].update(kw)
            self.save(data)
            return True

    def regenerate(self, hid):
        token = secrets.token_urlsafe(24)
        return token if self.update(hid, hash=_hash(token), hint=token[:4]) else None

    def delete(self, hid):
        with _lock:
            data = self.load()
            if data.pop(hid, None) is None:
                return False
            self.save(data)
            return True

    def check(self, hid, token):
        """Webhook zum Token oder None."""
        h = self.load().get(hid)
        if not h or not token or not hmac.compare_digest(h.get("hash", ""), _hash(token)):
            return None
        return h

    def used(self, hid, ip, result):
        with _lock:
            data = self.load()
            if hid in data:
                data[hid].update(count=int(data[hid].get("count") or 0) + 1, last_used=time.strftime("%Y-%m-%d %H:%M:%S"),
                                 last_ip=ip or "", last_result=str(result)[:200])
                self.save(data)


def rate_ok(hid):
    now = time.time()
    with _lock:
        lst = [t for t in _rate.get(hid, []) if now - t < 60]
        if len(lst) >= RATE_MAX:
            _rate[hid] = lst
            return False
        lst.append(now)
        _rate[hid] = lst
        return True
