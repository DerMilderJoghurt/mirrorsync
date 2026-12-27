"""Benachrichtigungen: Webhook, E-Mail (SMTP), Telegram und Apprise."""
import json
import re
import os
import smtplib
import ssl
import urllib.error
import urllib.parse
import urllib.request
import time

import datefmt
import i18n
import msgtpl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

TELEGRAM_API = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org")
SECRET_FIELDS = {"smtp_pass", "telegram_token", "apprise_urls", "apprise_api_key"}

DEFAULTS = {
    "when": "fail",  # always | fail | never
    "webhook_enabled": False, "webhook_url": "", "webhook_method": "POST", "webhook_body": "",
    "smtp_enabled": False, "smtp_host": "", "smtp_port": "587", "smtp_security": "starttls",
    "smtp_user": "", "smtp_pass": "", "smtp_from": "", "smtp_to": "",
    "telegram_enabled": False, "telegram_token": "", "telegram_chat_id": "",
    # Apprise: "lib" = URLs direkt im Container senden, "api" = an einen Apprise-API-Server
    "apprise_enabled": False, "apprise_mode": "lib", "apprise_urls": "", "apprise_api_url": "",
    "apprise_api_key": "", "apprise_tag": "",
    # Ruhezeiten und Wochenbericht (Listen quiet_days, report_days, report_channels stehen in LIST_DEFAULTS)
    "quiet_enabled": False, "quiet_start": "22:00", "quiet_end": "07:00", "quiet_mode": "errors",
    "report_enabled": False, "report_time": "08:00", "report_period": "7",
}
LIST_DEFAULTS = {"quiet_days": [], "report_days": [0], "report_channels": []}


JOB_FIELDS = ("notify_mode", "notify_when", "notify_webhook", "notify_webhook_url", "notify_smtp",
              "notify_smtp_to", "notify_telegram", "notify_telegram_chat_id", "notify_telegram_token",
              "notify_apprise", "notify_apprise_urls", "notify_apprise_tag")


def job_config(settings, job):
    """Benachrichtigungs-Einstellungen einer Aufgabe, aeltere Versionen (Feld 'notify') werden uebernommen."""
    if "notify_mode" in job:
        cfg = {k: job.get(k) for k in JOB_FIELDS}
    else:
        old = job.get("notify") or "global"
        cfg = {"notify_mode": {"global": "global", "never": "off"}.get(old, "custom"),
               "notify_when": old if old in ("always", "fail") else "fail",
               "notify_webhook": bool(settings.get("webhook_enabled")), "notify_webhook_url": "",
               "notify_smtp": bool(settings.get("smtp_enabled")), "notify_smtp_to": "",
               "notify_telegram": bool(settings.get("telegram_enabled")), "notify_telegram_chat_id": "",
               "notify_telegram_token": ""}
    cfg["notify_mode"] = cfg.get("notify_mode") or "global"
    cfg["notify_when"] = cfg.get("notify_when") or "fail"
    return cfg


def effective(settings, job):
    """Liefert (wann, Einstellungen mit den Kanaelen und Zielen dieser Aufgabe)."""
    cfg = job_config(settings, job)
    if cfg["notify_mode"] == "off":
        return "never", settings
    if cfg["notify_mode"] == "global":
        return settings.get("when", "fail"), settings
    eff = dict(settings)
    eff["webhook_enabled"] = bool(cfg.get("notify_webhook"))
    eff["smtp_enabled"] = bool(cfg.get("notify_smtp"))
    eff["telegram_enabled"] = bool(cfg.get("notify_telegram"))
    eff["apprise_enabled"] = bool(cfg.get("notify_apprise"))
    for src, dst in (("notify_webhook_url", "webhook_url"), ("notify_smtp_to", "smtp_to"),
                     ("notify_telegram_chat_id", "telegram_chat_id"), ("notify_telegram_token", "telegram_token"),
                     ("notify_apprise_urls", "apprise_urls"), ("notify_apprise_tag", "apprise_tag")):
        if (cfg.get(src) or "").strip():
            eff[dst] = cfg[src].strip()
    return cfg["notify_when"], eff


def should_send(when, ok):
    return when == "always" or (when == "fail" and not ok)


# ---------------------------------------------------------------- Testlaeufe und Regeln (seit 1.61.0)
WHEN = ("always", "fail", "never", "rules")
RULE_STATUS = ("any", "ok", "fail", "stopped")
RULE_KIND = ("any", "real", "dry", "verify", "restoretest")
RULE_ACTION = ("send", "skip", "summary")
RULE_NUMS = ("min_copied", "min_deleted", "min_errors", "min_minutes", "min_gb", "streak", "every_min")
RULE_CHANNELS = ("webhook", "smtp", "telegram", "apprise")
RULE_DRY = ("any", "no", "yes")   # alt (1.61-Vorab), wird auf kind abgebildet
_THROTTLE = {}   # (regel-schluessel) -> letzte Sendung


def dry_allowed(settings, job=None):
    """Benachrichtigung auch bei Testlaeufen? Aufgabe: notify_dry yes/no, sonst global (Standard ja)."""
    v = (job or {}).get("notify_dry") or "global"
    if v in ("yes", "no"):
        return v == "yes"
    return settings.get("notify_dry", True) is not False


def _ids(v, n=100):
    if isinstance(v, str):
        v = [x for x in re.split(r"[,\s]+", v) if x]
    return [str(x)[:80] for x in (v or []) if str(x).strip()][:n]


def clean_rules(raw):
    """Regeln pruefen (Wenn/Dann/Wohin, seit 1.61.0). Eine Regel:
    Wenn: event (run|any|<Ereignis>), status, kind (any|real|dry|verify|restoretest), min_copied, min_deleted, min_errors,
          zero_copied, min_gb, min_minutes, from/to (HH:MM), days (0=Mo), streak (ab X Fehlern in Folge), recovered,
          jobs, groups, dest_remote; match all|any (alle oder eine der gesetzten Bedingungen).
    Dann: action send|skip|summary, every_min (hoechstens alle X Minuten).  Wohin: channels (leer = alle aktiven)."""
    try:
        import msgtpl
        events = set(msgtpl.EVENTS)
    except Exception:  # noqa: BLE001
        events = set()
    out = []
    for r in raw or []:
        if not isinstance(r, dict):
            continue
        ev = str(r.get("event") or "run")
        kind = r.get("kind")
        if kind not in RULE_KIND:
            kind = {"yes": "dry", "no": "real"}.get(r.get("dry"), "any")
        x = {"name": str(r.get("name") or "").strip()[:60],
             "event": ev if ev in ("run", "any") or ev in events else "run",
             "status": r.get("status") if r.get("status") in RULE_STATUS else "any", "kind": kind,
             "match": "any" if r.get("match") == "any" else "all",
             "zero_copied": bool(r.get("zero_copied")), "recovered": bool(r.get("recovered")),
             "jobs": _ids(r.get("jobs")), "groups": _ids(r.get("groups"), 50),
             "dest_remote": str(r.get("dest_remote") or "").strip()[:80],
             "action": r.get("action") if r.get("action") in RULE_ACTION else "send",
             "channels": [c for c in _ids(r.get("channels"), 10) if c in RULE_CHANNELS]}
        for k in RULE_NUMS:
            v = str(r.get(k) if r.get(k) is not None else "").strip()
            x[k] = min(int(v), 10 ** 9) if v.isdigit() else 0
        for k in ("from", "to"):
            v = str(r.get(k) or "").strip()
            x[k] = v if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v) else ""
        days = r.get("days")
        if isinstance(days, str):
            days = [d for d in re.split(r"[,\s]+", days) if d]
        try:
            x["days"] = sorted({int(d) for d in (days or []) if 0 <= int(d) <= 6})
        except (TypeError, ValueError):
            x["days"] = []
        out.append(x)
    return out[:30]


def _conds(r, info, now):
    """Liste der gesetzten Bedingungen als True/False. Ereignis passt immer separat."""
    c = []
    run = info.get("event") in ("run_ok", "run_fail")
    st = info.get("status")
    if r["status"] != "any":
        c.append(run and (r["status"] == "ok" and st == "ok" or r["status"] == "fail" and st in ("fehler", "abgebrochen")
                          or r["status"] == "stopped" and st == "gestoppt"))
    if r["kind"] != "any":
        mode = info.get("mode") or "full"
        k = "restoretest" if info.get("restore_only") else ("verify" if mode == "verify" else ("dry" if info.get("dry") else "real"))
        c.append(run and k == r["kind"])
    for key, field in (("min_copied", "copied"), ("min_deleted", "deleted"), ("min_errors", "errors")):
        if r[key]:
            c.append(info.get(field, 0) >= r[key])
    if r["zero_copied"]:
        c.append(run and not info.get("copied") and not info.get("deleted"))
    if r["min_gb"]:
        c.append((info.get("bytes") or 0) >= r["min_gb"] * 1024 ** 3)
    if r["min_minutes"]:
        c.append(info.get("duration", 0) >= r["min_minutes"] * 60)
    if r["days"]:
        c.append(now.tm_wday in r["days"])
    if r["from"] and r["to"]:
        hm = f"{now.tm_hour:02d}:{now.tm_min:02d}"
        a, b = r["from"], r["to"]
        c.append(a <= hm < b if a < b else hm >= a or hm < b)
    if r["streak"]:
        c.append((info.get("streak") or 0) >= r["streak"])
    if r["recovered"]:
        c.append(bool(info.get("recovered")))
    if r["jobs"]:
        c.append(info.get("job_id") in r["jobs"])
    if r["groups"]:
        c.append(bool(set(info.get("groups") or []) & set(r["groups"])))
    if r["dest_remote"]:
        c.append(r["dest_remote"] in (info.get("remotes") or []))
    return c


def rule_match(r, info, now=None):
    now = now or time.localtime()
    ev = info.get("event") or "run_ok"
    if r["event"] == "run" and ev not in ("run_ok", "run_fail"):
        return False
    if r["event"] not in ("run", "any") and r["event"] != ev:
        return False
    c = _conds(r, info, now)
    if not c:
        return True
    return any(c) if r["match"] == "any" else all(c)


def rules_for(settings, job=None):
    """Regeln der Aufgabe zuerst (eigene Benachrichtigung mit eigenen Regeln), danach die globalen."""
    own = clean_rules(job.get("notify_rules")) if job and job.get("notify_mode") == "custom" and job.get("notify_rules") else []
    return own + clean_rules(settings.get("notify_rules") or [])


def decide(rules, info, now=None, throttle=True):
    """Erste passende Regel entscheidet. Liefert (aktion, kanaele, regel) oder (None, [], None) ohne Treffer.
    'hoechstens alle X Minuten' macht aus einem Treffer ein skip, solange die Sperre laeuft."""
    for i, r in enumerate(rules):
        if not rule_match(r, info, now):
            continue
        act = r["action"]
        if act == "send" and r["every_min"] and throttle:
            key = (json.dumps(r, sort_keys=True), info.get("job_id") or "")
            last = _THROTTLE.get(key, 0)
            if time.time() - last < r["every_min"] * 60:
                return "skip", [], r
            _THROTTLE[key] = time.time()
        return act, r["channels"], r
    return None, [], None


def rules_allow(rules, info):
    return decide(rules, info, throttle=False)[0] == "send"


def rule_text(r):
    """Kurzbeschreibung einer Regel (deutsch, wird beim Anzeigen uebersetzt)."""
    p = []
    if r.get("name"):
        p.append("„" + r["name"] + "“")
    if r["event"] == "any":
        p.append(i18n.t("jedes Ereignis"))
    elif r["event"] != "run":
        try:
            import msgtpl
            p.append(i18n.t(msgtpl.EVENTS[r["event"]]["label"]))
        except Exception:  # noqa: BLE001
            p.append(r["event"])
    p.append(i18n.t({"any": "jeder Lauf", "ok": "Lauf erfolgreich", "fail": "Lauf fehlgeschlagen", "stopped": "Lauf gestoppt"}[r["status"]])
             if r["event"] == "run" or r["status"] != "any" else "")
    if r["kind"] != "any":
        p.append(i18n.t({"real": "echter Lauf", "dry": "Testlauf", "verify": "Prüflauf", "restoretest": "Wiederherstellungs-Test"}[r["kind"]]))
    for k, lab in (("min_copied", "ab {0} kopierten Dateien"), ("min_deleted", "ab {0} gelöschten Dateien"),
                   ("min_errors", "ab {0} Fehlern"), ("min_gb", "ab {0} GB"), ("min_minutes", "ab {0} Minuten Laufzeit"),
                   ("streak", "ab {0} Fehlern in Folge")):
        if r[k]:
            p.append(i18n.t(lab, r[k]))
    if r["zero_copied"]:
        p.append(i18n.t("nichts kopiert"))
    if r["recovered"]:
        p.append(i18n.t("wieder ok nach Fehler"))
    if r["from"] and r["to"]:
        p.append(i18n.t("zwischen {0} und {1} Uhr", r["from"], r["to"]))
    if r["days"]:
        p.append(", ".join(i18n.t(["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][d]) for d in r["days"]))
    if r["jobs"]:
        p.append(i18n.t("{0} Aufgabe(n)", len(r["jobs"])))
    if r["groups"]:
        p.append(i18n.t("{0} Gruppe(n)", len(r["groups"])))
    if r["dest_remote"]:
        p.append(i18n.t("Ziel {0}", r["dest_remote"]))
    sep = " " + i18n.t("oder") + " " if r["match"] == "any" else " · "
    head = sep.join(x for x in p if x)
    act = {"send": i18n.t("senden"), "skip": i18n.t("nicht senden"), "summary": i18n.t("in die Morgen-Zusammenfassung")}[r["action"]]
    if r["action"] == "send" and r["channels"]:
        names = {"webhook": "Webhook", "smtp": "E-Mail", "telegram": "Telegram", "apprise": "Apprise"}
        act += " (" + ", ".join(names[c] for c in r["channels"]) + ")"
    if r["action"] == "send" and r["every_min"]:
        act += " · " + i18n.t("höchstens alle {0} Minuten", r["every_min"])
    return (head or i18n.t("immer")) + " → " + act


def describe(settings, job):
    """Kurzbeschreibung fuer die Uebersicht, z. B. 'bei Fehler: Telegram, E-Mail'."""
    when, eff = effective(settings, job)
    names = [n for k, n in (("webhook", "Webhook"), ("smtp", "E-Mail"), ("telegram", "Telegram"), ("apprise", "Apprise")) if eff.get(f"{k}_enabled")]
    if when == "never" or not names:
        return ""
    return ("immer" if when == "always" else "bei Fehler") + ": " + ", ".join(names)


def classify(line):
    """Ordnet eine rclone-Logzeile ein: error, copied, deleted, warn, notice oder other."""
    if "ERROR :" in line or "CRITICAL:" in line:
        return "error"
    if "INFO  : ▶ " in line:
        return "current"   # gerade uebertragene Datei (seit 1.61.0)
    if "Copied (" in line or "Skipped copy as --dry-run" in line or "Skipped update modification time as --dry-run" in line:
        return "copied"
    if ("Deleted" in line and "INFO  :" in line) or "Moved into backup dir" in line or "Skipped delete as --dry-run" in line \
            or "Skipped move as --dry-run" in line:
        return "deleted"
    if "WARNING" in line or "WARN :" in line or ("NOTICE:" in line and not _STATS_LINE.search(line)
                                                   and not _QUIET_NOTICE.search(line)):
        return "warn"   # rclone meldet Warnungen als NOTICE (z. B. Symlinks, fehlende Prüfsumme, --max-delete); seit 1.58.0
    if "NOTICE:" in line or line.startswith("==="):
        return "notice"
    return "other"


# Statuszeilen (--stats-one-line) und reine Hinweise von rclone sind keine Warnungen
_STATS_LINE = re.compile(r"NOTICE:\s*(?:[\d.]+\s*[KMGTPE]?i?B(?:ytes)?\s*/|Transferred:|Checks:|Elapsed time:|Errors:|Deleted:|Renamed:|Server Side)")
_QUIET_NOTICE = re.compile(r"NOTICE: (?:Serving remote control|Config file .* not found|Encrypted drive|.*: Dry run|.*Skipped (?:copy|delete|update|move|make directory|remove directory|set directory modification time) as --dry-run)")


def summarize_log(path):
    """Zaehlt Kopiert/Geloescht/Fehler und holt die letzten Fehlerzeilen aus dem Log."""
    copied = deleted = 0
    errors = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                kind = classify(line)
                if kind == "copied":
                    copied += 1
                elif kind == "deleted":
                    deleted += 1
                elif kind == "error":
                    errors.append(line.split(":", 3)[-1].strip() if "ERROR :" not in line else line.split("ERROR :", 1)[1].strip())
    except OSError:
        pass
    return copied, deleted, errors


VERSION = ""
EVENT_HOOK = None   # von app.py gesetzt: bell.from_event


def _dur(sec):
    sec = int(sec)
    if sec < 60:
        return f"{sec} s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m} min {s} s"
    h, m = divmod(m, 60)
    return f"{h} h {m} min"


def base_values():
    return {"datum": datefmt.message(time.strftime("%Y-%m-%d")), "zeit": time.strftime("%H:%M:%S"), "version": VERSION}


TR_VALUES = ("status", "testlauf", "fehler_block", "art", "gestartet_von", "anmeldungen", "sperre", "wie_lange",
             "verschluesselt", "dauer")


def event(settings, kind, values, job_cfg=None, **fields):
    """Ereignis mit Betreff/Text aus der Vorlage bauen. fields: weitere Felder fuer den Webhook (status, ok …)."""
    vals = dict(base_values(), **values)
    for k in TR_VALUES:   # feste Texte in den Werten in der Systemsprache
        if isinstance(vals.get(k), str) and vals[k]:
            vals[k] = i18n.translate(vals[k], lang=i18n.default_lang)
    title, body = msgtpl.make(settings, kind, vals, job_cfg)
    vals.update(titel=title, nachricht=body, ereignis=kind)
    ev = {"title": title, "message": body, "event": kind, "vars": vals, "job": "", "status": kind, "ok": False,
          "dry_run": False, "duration": 0, "source": "", "dest": "", "copied": 0, "deleted": 0, "errors": []}
    ev.update(fields)
    vals["ok"] = "true" if ev.get("ok") else "false"
    if EVENT_HOOK:   # Glocke (seit 1.61.0): jede Meldung landet auch dort
        try:
            EVENT_HOOK(kind, ev)
        except Exception:  # noqa: BLE001
            pass
    return ev


def build_event(job, status, duration, dry, log_path, settings=None, by="", mode="full", extra=None):
    copied, deleted, errors = summarize_log(log_path)
    ok = status == "ok"
    end = time.time()
    err5 = ["• " + e[:300] for e in errors[-5:]]
    values = {
        "job": job["name"], "status": "OK" if ok else status.upper(), "status_icon": "✅" if ok else "❌",
        "testlauf": " (Testlauf)" if dry else "", "quelle": job["source"], "ziel": job["dest"],
        "start": datefmt.message(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(end - duration))),
        "ende": datefmt.message(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(end))), "dauer": _dur(duration), "dauer_s": str(duration),
        "kopiert": str(copied), "geloescht": str(deleted), "fehler": str(len(errors)), "fehler_liste": "\n".join(err5),
        "fehler_block": ("\nLetzte Fehler:\n" + "\n".join(err5)) if errors else "", "gestartet_von": by,
        "art": "Live" if mode == "delta" else "Spiegel", "pruefung": "", "pruefung_block": "", "versuch": "",
    }
    values.update(extra or {})
    return event(settings or {}, "run_ok" if ok else "run_fail", values, job,
                 job=job["name"], status=status, ok=ok, dry_run=dry, duration=duration, source=job["source"],
                 dest=job["dest"], copied=copied, deleted=deleted, errors=errors[-5:])


def send_webhook(s, ev):
    tpl = (s.get("webhook_body") or "").strip()
    data = None
    if tpl:
        vals = msgtpl.all_blank()   # Variablen anderer Ereignisse leer bzw. 0, damit das JSON gueltig bleibt
        vals.update(ev.get("vars") or {"titel": ev["title"], "nachricht": ev["message"]})
        out = msgtpl.webhook_body(tpl, vals)
        try:
            json.loads(out)
            data = out.encode()
        except ValueError:
            data = None   # Vorlage passt nicht zu diesem Ereignis: Standard-JSON senden
    if data is None:
        body = {k: v for k, v in ev.items() if k != "vars"}
        body["text"] = body["content"] = ev["message"]  # passt fuer Slack, Mattermost, Discord, ntfy
        data = json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(s["webhook_url"], data=data, method=s.get("webhook_method") or "POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "MirrorSync",
                                          "Title": ev["title"].encode("ascii", "ignore").decode().strip()})
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


def send_mail(s, ev):
    msg = EmailMessage()
    msg["Subject"] = ev["title"]
    msg["From"] = s["smtp_from"] or s["smtp_user"]
    msg["To"] = s["smtp_to"]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid("mirrorsync")
    msg.set_content(ev["message"])
    port = int(s.get("smtp_port") or 587)
    ctx = ssl.create_default_context()
    if s.get("smtp_security") == "ssl":
        server = smtplib.SMTP_SSL(s["smtp_host"], port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(s["smtp_host"], port, timeout=20)
        if s.get("smtp_security") == "starttls":
            server.starttls(context=ctx)
    with server:
        if s.get("smtp_user"):
            server.login(s["smtp_user"], s["smtp_pass"])
        server.send_message(msg, to_addrs=[a.strip() for a in s["smtp_to"].replace(";", ",").split(",") if a.strip()])


def send_telegram(s, ev):
    url = f"{TELEGRAM_API}/bot{s['telegram_token']}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": s["telegram_chat_id"], "text": ev["message"][:4000],
                                   "disable_web_page_preview": "true"}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15) as r:
        res = json.loads(r.read() or b"{}")
        if not res.get("ok", False):
            raise RuntimeError(res.get("description", "Telegram-Fehler"))


def apprise_list(text):
    """Apprise-URLs aus Textfeld: eine pro Zeile, auch mit Komma/Leerzeichen getrennt; # = Kommentar."""
    out = []
    for line in (text or "").replace("\r", "").split("\n"):
        line = line.split("#", 1)[0].strip() if line.strip().startswith("#") else line.strip()
        for part in line.replace(",", " ").split():
            if "://" in part:
                out.append(part)
    return out


def mask_url(u):
    """'discord://123/abc' -> 'discord://•••' fuer die Anzeige."""
    scheme = u.split("://", 1)[0]
    return f"{scheme}://•••"


def _apprise_type(ev):
    if ev.get("status") == "test" or ev.get("ok"):
        return "success" if ev.get("status") != "test" else "info"
    return "failure"


def send_apprise(s, ev):
    mode = s.get("apprise_mode") or "lib"
    urls = apprise_list(s.get("apprise_urls"))
    tag = (s.get("apprise_tag") or "").strip()
    if mode == "api":
        base = (s.get("apprise_api_url") or "").strip().rstrip("/")
        if not base:
            raise ValueError("Keine Adresse des Apprise-API-Servers eingetragen.")
        key = (s.get("apprise_api_key") or "").strip()
        body = {"title": ev["title"], "body": ev["message"], "type": _apprise_type(ev), "format": "text"}
        if key:   # gespeicherte Konfiguration auf dem Server
            url = f"{base}/notify/{urllib.parse.quote(key, safe='')}"
            if tag:
                body["tag"] = tag
        else:     # zustandslos: URLs mitschicken
            if not urls:
                raise ValueError("Ohne Konfigurations-Key bitte Apprise-URLs eintragen.")
            url, body["urls"] = f"{base}/notify", ",".join(urls)
        req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json",
                                              "User-Agent": "MirrorSync"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace")
            raise RuntimeError(f"Apprise-API antwortet {e.code}: {detail}") from None
        return
    if not urls:
        raise ValueError("Keine Apprise-URLs eingetragen.")
    try:
        import apprise
    except ImportError:
        raise RuntimeError("Apprise-Bibliothek fehlt im Container. Bitte Image neu bauen.") from None
    ap = apprise.Apprise()
    bad = [mask_url(u) for u in urls if not ap.add(u)]
    if bad:
        raise ValueError("Ungültige oder unbekannte Apprise-URL: " + ", ".join(bad))
    ntype = {"success": apprise.NotifyType.SUCCESS, "failure": apprise.NotifyType.FAILURE}.get(_apprise_type(ev),
                                                                                               apprise.NotifyType.INFO)
    if not ap.notify(body=ev["message"], title=ev["title"], notify_type=ntype, body_format=apprise.NotifyFormat.TEXT):
        raise RuntimeError("Apprise konnte nicht an alle Ziele senden (Details im Container-Log).")


CHANNELS = {"webhook": send_webhook, "smtp": send_mail, "telegram": send_telegram, "apprise": send_apprise}


# Ruhezeiten: Hinweise (Erfolg, Sicherung, Update) werden unterdrueckt, Fehler je nach Einstellung auch
INFO_EVENTS = {"run_ok", "backup_ok", "backup_skip", "update_available"}
NEVER_QUIET = {"test", "report"}


def _hm(v, default):
    v = (v or "").strip()
    return v if len(v) == 5 and v[2] == ":" and v[:2].isdigit() and v[3:].isdigit() else default


def quiet_now(settings, now=None):
    """True, wenn gerade Ruhezeit ist (Beginn bis Ende, auch ueber Mitternacht; Tage = Wochentag des Beginns)."""
    if not settings.get("quiet_enabled"):
        return False
    now = now or time.localtime()
    t = f"{now.tm_hour:02d}:{now.tm_min:02d}"
    a, b = _hm(settings.get("quiet_start"), "22:00"), _hm(settings.get("quiet_end"), "07:00")
    days = settings.get("quiet_days")
    days = list(range(7)) if days in (None, "", []) else [int(d) for d in days]
    wd = now.tm_wday
    if a == b:
        return wd in days
    if a < b:
        return wd in days and a <= t < b
    return (wd in days and t >= a) or (((wd - 1) % 7) in days and t < b)


def quiet_blocks(settings, ev):
    """Soll dieses Ereignis wegen der Ruhezeit nicht gesendet werden?"""
    kind = ev.get("event") or ""
    if kind in NEVER_QUIET or not quiet_now(settings):
        return False
    if kind in INFO_EVENTS or (kind in ("run_ok", "run_fail") and ev.get("ok")):
        return True
    return settings.get("quiet_mode") == "none"


SUMMARY_HOOK = None   # von app.py gesetzt: digest.queue(title, text)
NO_RULES = {"test", "report", "summary"}


def event_rules(settings, ev):
    """Regeln fuer Ereignisse ausser Laeufen (seit 1.61.0): nur Regeln, die genau dieses Ereignis oder 'jedes' nennen."""
    kind = ev.get("event") or ""
    if kind in NO_RULES or kind in ("run_ok", "run_fail"):
        return None, []
    rules = [r for r in clean_rules(settings.get("notify_rules") or []) if r["event"] != "run"]
    if not rules:
        return None, []
    info = {"event": kind, "job_id": ev.get("job_id") or "", "status": ev.get("status"), "errors": len(ev.get("errors") or [])}
    act, chans, _ = decide(rules, info)
    return act, chans


def send(settings, ev, only=None, force=False, channels=None):
    """Schickt an alle aktiven Kanaele (oder nur einen). Liefert {kanal: None | Fehlertext}.
    In der Ruhezeit bleibt das Ergebnis leer, ausser force=True (Tests). channels: nur diese Kanaele (Regel „Wohin“)."""
    results = {}
    if not only and not force and quiet_blocks(settings, ev):
        return results
    if not only and not force and channels is None:
        act, chans = event_rules(settings, ev)
        if act == "skip":
            return results
        if act == "summary":
            if SUMMARY_HOOK:
                SUMMARY_HOOK(ev.get("title") or "", ev.get("message") or "")
            return results
        if chans:
            channels = chans
    for name, fn in CHANNELS.items():
        if only and name != only:
            continue
        if channels and name not in channels:
            continue
        if not only and not settings.get(f"{name}_enabled"):
            continue
        try:
            fn(settings, ev)
            results[name] = None
        except Exception as e:  # Benachrichtigung darf den Sync nie stoeren
            results[name] = f"{type(e).__name__}: {e}"
    return results
