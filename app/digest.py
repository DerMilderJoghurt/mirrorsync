"""Morgen-Zusammenfassung der Nachtlaeufe (seit 1.61.0).

Ist sie eingeschaltet, gehen Meldungen zu Laeufen, die in der Nacht (Beginn bis Ende) enden, nicht einzeln raus.
Zum Ende der Nacht kommt eine Nachricht mit allen Laeufen der Nacht. Fehler koennen trotzdem sofort gemeldet werden.
In der Glocke erscheinen die Laeufe wie immer einzeln."""
import datetime
import json
import re

core = None
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DEFAULTS = {"summary_enabled": False, "summary_from": "22:00", "summary_to": "07:00", "summary_errors_now": True,
            "summary_skip_empty": True}


def cfg(s=None):
    s = s or core.load_settings()
    out = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    for k, d in (("summary_from", "22:00"), ("summary_to", "07:00")):
        if not _TIME.match(str(out[k] or "")):
            out[k] = d
    return out


def _hm(v):
    h, m = v.split(":")
    return int(h), int(m)


def night_span(now=None, s=None):
    """(Beginn, Ende) der Nacht, die zuletzt begonnen hat (bzw. gerade laeuft)."""
    c = cfg(s)
    now = now or datetime.datetime.now()
    a = now.replace(hour=_hm(c["summary_from"])[0], minute=_hm(c["summary_from"])[1], second=0, microsecond=0)
    e = now.replace(hour=_hm(c["summary_to"])[0], minute=_hm(c["summary_to"])[1], second=0, microsecond=0)
    if a > now:
        a -= datetime.timedelta(days=1)
    if e <= a:
        e += datetime.timedelta(days=1)
    return a, e


def in_night(now=None, s=None):
    a, e = night_span(now, s)
    now = now or datetime.datetime.now()
    return a <= now < e


def defer(settings, status, dry):
    """True = diese Lauf-Meldung nicht einzeln senden, sie kommt mit der Morgen-Zusammenfassung."""
    c = cfg(settings)
    if not c["summary_enabled"] or not in_night(s=settings):
        return False
    if status not in ("ok",) and c["summary_errors_now"]:
        return False
    return True


def queue(title, text=""):
    """Meldung fuer die naechste Morgen-Zusammenfassung vormerken (Regel-Aktion "summary", seit 1.61.0)."""
    try:
        items = json.loads(core.DB.meta("digest_queue") or "[]")
    except ValueError:
        items = []
    items.append({"at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "title": str(title)[:200], "text": str(text)[:300]})
    core.DB.set_meta("digest_queue", json.dumps(items[-200:]))


def queued():
    try:
        return json.loads(core.DB.meta("digest_queue") or "[]")
    except ValueError:
        return []


def build(now=None):
    """Werte fuer das Ereignis "summary": alle Laeufe der letzten Nacht."""
    L = core.i18n.default_lang
    t = lambda x, *a: core.i18n.t(x, *a, lang=L)
    now = now or datetime.datetime.now()
    s = core.load_settings()
    a, e = night_span(now - datetime.timedelta(minutes=1), s)
    if e > now:   # vorzeitig (von Hand): bis jetzt
        e = now
    cut_a, cut_e = a.strftime("%Y-%m-%d %H:%M:%S"), e.strftime("%Y-%m-%d %H:%M:%S")
    lines, errs = [], []
    tot = {"runs": 0, "ok": 0, "fail": 0, "bytes": 0}
    for jid, j in sorted(core.load_jobs().items(), key=lambda kv: kv[1].get("name", "").lower()):
        for h in reversed(j.get("history", [])):
            st = h.get("start", "")
            if not (cut_a <= st < cut_e):
                continue
            tot["runs"] += 1
            ok = h.get("status") == "ok"
            tot["ok" if ok else "fail"] += 1
            tot["bytes"] += int(h.get("bytes") or 0)
            icon = "✅" if ok else ("⏹" if h.get("status") == "gestoppt" else "❌")
            ln = f"{icon} {st[11:16]} {j.get('name', jid)}: " + t("{0} kopiert, {1} gelöscht", h.get("copied", 0), h.get("deleted", 0))
            if h.get("bytes"):
                ln += f", {core.human_bytes(h['bytes'])}"
            if h.get("dry_run"):
                ln += t(" (Testlauf)")
            lines.append(ln)
            if not ok:
                errs.append(f"• {j.get('name', jid)} ({st[11:16]}): " + t("{0} Fehler", h.get("errors", 0)))
    q = queued()
    if q:
        lines.append("")
        lines.append(t("Vorgemerkte Meldungen:"))
        lines += [f"• {x['at'][11:]} {x['title']}" for x in q]
    period = f"{a:%d.%m. %H:%M}–{e:%H:%M}"
    values = {"zeitraum": period, "laeufe": str(tot["runs"]), "ok_anzahl": str(tot["ok"]), "fehler_anzahl": str(tot["fail"]),
              "daten": core.human_bytes(tot["bytes"]), "liste": "\n".join(lines) or t("Keine Läufe in der Nacht."),
              "fehler_liste": ("\n\n" + t("Fehler:") + "\n" + "\n".join(errs)) if errs else ""}
    return values, tot


def send(by="Zeitplan", force=False):
    s = core.load_settings()
    values, tot = build()
    if not tot["runs"] and not queued() and cfg(s)["summary_skip_empty"] and not force:
        return {}
    ev = core.notify.event(s, "summary", values, status="summary", ok=tot["fail"] == 0, job="")
    res = core.notify.send(s, ev, force=force)
    if any(v is None for v in (res or {}).values()):
        core.DB.set_meta("digest_queue", "[]")
    s = core.load_settings()
    s["summary_last"] = {"at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "by": by, "results": res, "runs": tot["runs"]}
    core.save_settings(s)
    return res
