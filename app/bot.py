"""Telegram- und Discord-Bot (seit 1.59.0): Aufgaben und Gruppen per Chat starten, stoppen und abfragen.

Telegram: Der Bot holt Nachrichten per Long-Polling (getUpdates), es ist also keine oeffentliche Adresse noetig.
Nur freigeschaltete Chat-IDs duerfen Befehle schicken; fremde Chats bekommen ihre Chat-ID genannt.
Discord: Slash-Befehl /mirrorsync ueber den „Interactions Endpoint“ /bot/discord (braucht eine oeffentliche HTTPS-Adresse).
Jede Anfrage wird mit dem Public Key der Discord-App geprueft (Ed25519); nur freigeschaltete Discord-Benutzer-IDs."""
import json
import re
import threading
import time
import urllib.parse
import urllib.request

core = None           # das app-Modul, wird in start() gesetzt
TELEGRAM_API = "https://api.telegram.org"
DISCORD_API = "https://discord.com/api/v10"
_state = {"tg": {"running": False, "error": "", "last": "", "user": ""}, "dc": {"last": "", "error": ""}}
_stop = threading.Event()
_thread = None
_lock = threading.Lock()

HELP = ("Befehle:\n"
        "/status – Überblick\n"
        "/jobs – alle Aufgaben mit Status\n"
        "/job <Name oder Nr.> – Details einer Aufgabe\n"
        "/run <Name oder Nr.> – Aufgabe starten\n"
        "/test <Name oder Nr.> – Testlauf\n"
        "/stop <Name oder Nr.> – Aufgabe stoppen\n"
        "/groups – Aufgaben-Gruppen\n"
        "/rungroup <Name oder Nr.> – Gruppe starten\n"
        "/queue – Warteschlange")
ICON = {"ok": "✅", "fehler": "❌", "laeuft": "🔄", "gestoppt": "⏹", "freigabe": "🛑", "": "⚪"}


def settings():
    s = core.load_settings()
    return {k: s.get(k) for k in s if k.startswith("bot_")}, s


def _t(text, *a):
    return core.i18n.t(text, *a, lang=core.i18n.default_lang)


def _jobs_sorted():
    jobs = core.load_jobs()
    return sorted(jobs.items(), key=lambda x: x[1]["name"].lower())


def _find(arg, items):
    """Eintrag per Nummer (1-basiert), ID oder (Teil-)Name finden. items = [(id, name)]. Liefert (id, name) oder Text."""
    arg = (arg or "").strip()
    if not arg:
        return None, _t("Bitte Name oder Nummer angeben.")
    if arg.isdigit() and 1 <= int(arg) <= len(items):
        return items[int(arg) - 1], None
    for i, n in items:
        if arg == i or arg.lower() == n.lower():
            return (i, n), None
    hits = [(i, n) for i, n in items if arg.lower() in n.lower()]
    if len(hits) == 1:
        return hits[0], None
    if hits:
        return None, _t("Mehrere Treffer: {0}", ", ".join(n for _, n in hits[:8]))
    return None, _t("Nichts gefunden: {0}", arg)


def handle(text, who, allow_run=True):
    """Einen Befehl ausfuehren und die Antwort als Text liefern."""
    text = (text or "").strip()
    m = re.match(r"^/?(\w+)(?:@\S+)?\s*(.*)$", text, re.S)
    if not m:
        return _t(HELP)
    cmd, arg = m.group(1).lower(), m.group(2).strip()
    cmd = {"start": "help", "hilfe": "help", "aufgaben": "jobs", "starten": "run", "testlauf": "test", "stopp": "stop",
           "gruppen": "groups", "gruppe": "rungroup", "warteschlange": "queue"}.get(cmd, cmd)
    jobs = _jobs_sorted()
    items = [(jid, j["name"]) for jid, j in jobs]
    if cmd == "help":
        return _t(HELP)
    if cmd == "status":
        run = [j["name"] for jid, j in jobs if jid in core._running]
        bad = [j["name"] for jid, j in jobs if j.get("last_status") == "fehler"]
        mt = core.maintenance_state()
        lines = [f"MirrorSync {core.VERSION}", _t("{0} Aufgaben, {1} laufen, {2} mit Fehler", len(jobs), len(run), len(bad))]
        if run:
            lines.append("🔄 " + ", ".join(run))
        if bad:
            lines.append("❌ " + ", ".join(bad))
        if mt:
            lines.append("🛠 " + _t("Wartungsmodus aktiv"))
        return "\n".join(lines)
    if cmd == "jobs":
        if not jobs:
            return _t("Noch keine Aufgaben.")
        out = []
        for n, (jid, j) in enumerate(jobs, 1):
            st = "laeuft" if jid in core._running else (j.get("last_status") or "")
            out.append(f"{n}. {ICON.get(st, '⚪')} {j['name']}" + (f" ({j.get('last_run', '')[:16]})" if j.get("last_run") else ""))
        return "\n".join(out)[:3900]
    if cmd == "queue":
        q = core.queue_view(lambda *_: True)
        return "\n".join(f"{i}. {x['name']}" for i, x in enumerate(q, 1)) if q else _t("Die Warteschlange ist leer.")
    if cmd == "groups":
        grps = sorted(core.group_store.load().items(), key=lambda x: x[1]["name"].lower())
        if not grps:
            return _t("Noch keine Aufgaben-Gruppen.")
        names = dict(items)
        return "\n".join(f"{n}. {g['name']}: " + ", ".join(names.get(x, x) for x in g["jobs"]) for n, (_, g) in enumerate(grps, 1))[:3900]
    if cmd in ("job", "run", "test", "stop"):
        hit, err = _find(arg, items)
        if err:
            return err
        jid, name = hit
        if cmd == "job":
            st = core.target_state("job:" + jid) or {}
            lines = [f"{name}", _t("Status: {0}", "läuft" if st.get("running") else (st.get("last_status") or "–")),
                     _t("Letzter Lauf: {0}", st.get("last_run") or "–"), _t("Nächster Lauf: {0}", st.get("next_run") or "–")]
            for t in st.get("targets") or []:
                lines.append(("⏸ " if not t["on"] else "✅ " if t["ok"] else "❌ " if t["ok"] is False else "⚪ ") + t["label"])
            return "\n".join(lines)
        if not allow_run:
            return _t("Starten und Stoppen ist für den Bot ausgeschaltet.")
        action = {"run": "run", "test": "dry", "stop": "stop"}[cmd]
        ok, msg, _x = core.fire_target("job:" + jid, action, f"Bot ({who})")
        core.audit_add("bot", {"run": "gestartet", "dry": "Testlauf gestartet", "stop": "gestoppt"}[action] + " (Bot)", name,
                       detail=f"{who} · {msg}", user="Bot")
        return ("✅ " if ok else "⚠️ ") + f"{name}: {_t(msg)}"
    if cmd == "rungroup":
        grps = sorted(core.group_store.load().items(), key=lambda x: x[1]["name"].lower())
        hit, err = _find(arg, [(gid, g["name"]) for gid, g in grps])
        if err:
            return err
        if not allow_run:
            return _t("Starten und Stoppen ist für den Bot ausgeschaltet.")
        ok, msg, _x = core.fire_target("group:" + hit[0], "run", f"Bot ({who})")
        core.audit_add("bot", "Gruppe gestartet (Bot)", hit[1], detail=f"{who} · {msg}", user="Bot")
        return ("✅ " if ok else "⚠️ ") + f"{hit[1]}: {_t(msg)}"
    return _t("Unbekannter Befehl. /help zeigt alle Befehle.")


# ---------------------------------------------------------------- Telegram
def _tg_token(cfg, s):
    return (cfg.get("bot_tg_token") or "").strip() or ((s.get("telegram_token") or "").strip() if cfg.get("bot_tg_use_notify") else "")


def _tg(token, method, params=None, timeout=20):
    data = urllib.parse.urlencode(params or {}).encode()
    req = urllib.request.Request(f"{TELEGRAM_API}/bot{token}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        res = json.loads(r.read() or b"{}")
    if not res.get("ok"):
        raise RuntimeError(res.get("description") or "Telegram-Fehler")
    return res.get("result")


def chat_ids(text):
    return [x for x in re.split(r"[\s,;]+", str(text or "")) if re.fullmatch(r"-?\d{1,20}", x)]


def _tg_loop():
    offset = None
    while not _stop.is_set():
        cfg, s = settings()
        token = _tg_token(cfg, s)
        if not cfg.get("bot_tg_enabled") or not token:
            _state["tg"].update(running=False)
            _stop.wait(10)
            continue
        try:
            if not _state["tg"].get("user"):
                me = _tg(token, "getMe")
                _state["tg"]["user"] = me.get("username", "")
                try:
                    _tg(token, "setMyCommands", {"commands": json.dumps([
                        {"command": c, "description": _t(d)} for c, d in (("status", "Überblick"), ("jobs", "alle Aufgaben"),
                                                                            ("run", "Aufgabe starten"), ("test", "Testlauf"),
                                                                            ("stop", "Aufgabe stoppen"), ("groups", "Aufgaben-Gruppen"),
                                                                            ("rungroup", "Gruppe starten"), ("help", "Hilfe"))])})
                except Exception:  # noqa: BLE001
                    pass
            ups = _tg(token, "getUpdates", {"timeout": 25, **({"offset": offset} if offset else {})}, timeout=35)
            _state["tg"].update(running=True, error="")
            allowed = chat_ids(cfg.get("bot_tg_chats"))
            for u in ups or []:
                offset = u["update_id"] + 1
                msg = u.get("message") or u.get("edited_message") or {}
                chat = str((msg.get("chat") or {}).get("id", ""))
                text = msg.get("text") or ""
                if not chat or not text:
                    continue
                if chat not in allowed:
                    _tg(token, "sendMessage", {"chat_id": chat, "text": _t("Dieser Chat ist nicht freigeschaltet. Chat-ID: {0}\nIn MirrorSync unter Einstellungen → Telegram- und Discord-Bot eintragen.", chat)})
                    continue
                who = "Telegram " + ((msg.get("from") or {}).get("username") or chat)
                try:
                    reply = handle(text, who, allow_run=bool(cfg.get("bot_allow_run", True)))
                except Exception as e:  # noqa: BLE001
                    reply = f"Fehler: {type(e).__name__}: {e}"
                _state["tg"]["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
                _tg(token, "sendMessage", {"chat_id": chat, "text": reply[:4000], "disable_web_page_preview": "true"})
        except Exception as e:  # noqa: BLE001  Netz weg, Token falsch: spaeter neu versuchen
            _state["tg"].update(running=False, error=str(e)[:300], user="")
            _stop.wait(30)


def restart():
    _state["tg"]["user"] = ""


def start(core_module):
    global core, _thread
    core = core_module
    if _thread is None:
        _thread = threading.Thread(target=_tg_loop, daemon=True, name="telegram-bot")
        _thread.start()


def status():
    return {"telegram": dict(_state["tg"]), "discord": dict(_state["dc"])}


def test_telegram(cfg, s, chat=None):
    token = _tg_token(cfg, s)
    if not token:
        return False, "Kein Bot-Token."
    try:
        me = _tg(token, "getMe")
        chats = chat_ids(cfg.get("bot_tg_chats"))
        for c in ([chat] if chat else chats[:3]):
            _tg(token, "sendMessage", {"chat_id": c, "text": _t("MirrorSync-Bot ist verbunden. /help zeigt alle Befehle.")})
        return True, _t("Verbunden als @{0}.", me.get("username", "?")) + ("" if chats else " " + _t("Noch keine Chat-ID freigeschaltet: Schreib dem Bot, er antwortet mit deiner Chat-ID."))
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:300]


# ---------------------------------------------------------------- Discord
def discord_verify(public_key, signature, timestamp, body):
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(bytes.fromhex(signature), timestamp.encode() + body)
        return True
    except Exception:  # noqa: BLE001
        return False


def discord_interaction(data):
    """Antwort (dict) auf eine Discord-Interaction."""
    cfg, _s = settings()
    if data.get("type") == 1:
        return {"type": 1}
    user = (data.get("member") or {}).get("user") or data.get("user") or {}
    uid = str(user.get("id", ""))
    if uid not in chat_ids(cfg.get("bot_dc_users")):
        return {"type": 4, "data": {"content": _t("Nicht freigeschaltet. Deine Discord-Benutzer-ID: {0}", uid), "flags": 64}}
    opts = {o.get("name"): o.get("value") for o in ((data.get("data") or {}).get("options") or [])}
    text = str(opts.get("befehl") or opts.get("command") or "help")
    _state["dc"]["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        reply = handle(text, "Discord " + (user.get("username") or uid), allow_run=bool(cfg.get("bot_allow_run", True)))
    except Exception as e:  # noqa: BLE001
        reply = f"Fehler: {type(e).__name__}: {e}"
    return {"type": 4, "data": {"content": reply[:1900], "flags": 64 if cfg.get("bot_dc_private") else 0}}


def discord_register(cfg):
    """Slash-Befehl /mirrorsync bei Discord anlegen (global oder fuer einen Server). Liefert (ok, text)."""
    app_id, token = (cfg.get("bot_dc_app_id") or "").strip(), (cfg.get("bot_dc_token") or "").strip()
    if not app_id or not token:
        return False, "Bitte Application ID und Bot-Token angeben."
    guild = (cfg.get("bot_dc_guild") or "").strip()
    url = f"{DISCORD_API}/applications/{app_id}" + (f"/guilds/{guild}" if guild else "") + "/commands"
    body = json.dumps([{"name": "mirrorsync", "type": 1, "description": "MirrorSync: Aufgaben starten und abfragen",
                        "options": [{"type": 3, "name": "befehl", "required": False,
                                     "description": "z. B. status, jobs, run Fotos, test 2, stop Fotos, groups, rungroup Alles"}]}]).encode()
    req = urllib.request.Request(url, data=body, method="PUT", headers={"Authorization": f"Bot {token}", "Content-Type": "application/json",
                                                                         "User-Agent": "MirrorSync (https://github.com/DerMilderJoghurt/mirrorsync)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        return True, "Befehl /mirrorsync registriert." + ("" if guild else " Global kann es bis zu einer Stunde dauern, bis er erscheint.")
    except urllib.error.HTTPError as e:
        return False, f"Discord: {e.code} {e.read()[:300].decode('utf-8', 'replace')}"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:300]
