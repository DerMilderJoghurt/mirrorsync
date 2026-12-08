"""Lauf-Vorhersage (seit 1.61.4): Wie lange dauert der naechste Lauf einer Aufgabe und wie viel wird uebertragen?

Grundlage sind die letzten erfolgreichen echten Laeufe (keine Testlaeufe, keine Pruef- oder Wiederherstellungs-Tests).
Bei Live-Aufgaben zaehlen die vollen Laeufe, solange es welche gibt, sonst die Live-Runden. Ergebnis ist der Median mit
Spanne (bei mindestens 5 Laeufen ohne die Ausreisser oben und unten) und eine grobe Sicherheit (hoch/mittel/niedrig).
Liegt der letzte Lauf deutlich laenger zurueck als ueblich, gibt es einen Hinweis, weil sich dann meist mehr geaendert hat.
Nur Anzeige: Die Vorhersage steuert nichts."""
import time

core = None
MAX_RUNS = 10


def _ts(text):
    try:
        return time.mktime(time.strptime((text or "")[:19], "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError):
        return None


def _median(v):
    v = sorted(v)
    n = len(v)
    if not n:
        return 0
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def _span(v):
    v = sorted(v)
    if len(v) >= 5:
        v = v[1:-1]   # Ausreisser oben und unten weglassen
    return (v[0], v[-1]) if v else (0, 0)


def dur_text(sec, t=None):
    t = t or core.i18n.t
    sec = int(round(sec or 0))
    if sec < 60:
        return t("{0} s", max(1, sec))
    m = int(round(sec / 60))
    if m < 60:
        return t("{0} Min.", m)
    h, m = divmod(m, 60)
    return t("{0} Std. {1} Min.", h, m) if m else t("{0} Std.", h)


def runs_of(job):
    ok = [h for h in job.get("history", []) if h.get("status") == "ok" and not h.get("dry_run")
          and h.get("mode") != "verify" and not h.get("restore_only")]
    full = [h for h in ok if h.get("mode") != "live"]
    return (full or ok)[:MAX_RUNS]


def run_forecast(job, now=None, lang=None):
    """{available, runs, duration, duration_low, duration_high, bytes, bytes_low, bytes_high, files, confidence,
    longer_gap, based_on, text}. available=False, wenn es noch keinen passenden Lauf gibt."""
    t = (lambda x, *a: core.i18n.t(x, *a, lang=lang)) if lang else core.i18n.t
    use = runs_of(job)
    if not use:
        return {"available": False, "runs": 0, "text": t("Noch keine Vorhersage: Es gibt noch keinen erfolgreichen Lauf.")}
    durs = [int(h.get("duration") or 0) for h in use]
    byts = [int(h.get("bytes") or 0) for h in use]
    files = [int(h.get("copied") or 0) for h in use]
    d, b, f = _median(durs), _median(byts), _median(files)
    dlo, dhi = _span(durs)
    blo, bhi = _span(byts)
    n = len(use)
    tight = dhi <= max(dlo * 2, dlo + 120)
    conf = "high" if n >= 5 and tight else ("medium" if n >= 3 else "low")
    # Abstand zum letzten Lauf im Vergleich zum ueblichen Abstand
    starts = [x for x in (_ts(h.get("start")) for h in use) if x]
    longer_gap = False
    if len(starts) >= 3:
        gaps = [a - b2 for a, b2 in zip(starts, starts[1:]) if a > b2]
        if gaps:
            usual = _median(gaps)
            since = (now or time.time()) - starts[0]
            longer_gap = usual > 0 and since > usual * 2 and since - usual > 3600
    parts = [t("ca. {0}", dur_text(d, t))]
    if b:
        parts.append(t("ca. {0} übertragen", core.human_bytes(b)))
    elif f == 0:
        parts.append(t("meist nichts zu übertragen"))
    if f:
        parts.append(t("{0} Dateien", int(round(f))))
    text = ", ".join(parts)
    based = t("aus {0} Läufen", n) if n != 1 else t("aus 1 Lauf")
    return {"available": True, "runs": n, "duration": int(d), "duration_low": int(dlo), "duration_high": int(dhi),
            "duration_text": dur_text(d, t), "span_text": (dur_text(dlo, t) + " – " + dur_text(dhi, t)) if dhi > dlo else "",
            "bytes": int(b), "bytes_low": int(blo), "bytes_high": int(bhi), "bytes_text": core.human_bytes(b),
            "files": int(round(f)), "confidence": conf, "longer_gap": longer_gap, "based_on": based, "text": text,
            "full_runs": any(h.get("mode") != "live" for h in use)}


def short(job, lang=None):
    """Kurztext fuer Tooltips und Log-Zeilen, leer ohne Vorhersage."""
    fc = run_forecast(job, lang=lang)
    if not fc["available"]:
        return ""
    t = (lambda x, *a: core.i18n.t(x, *a, lang=lang)) if lang else core.i18n.t
    return t("Voraussichtlich {0} ({1})", fc["text"], fc["based_on"])
