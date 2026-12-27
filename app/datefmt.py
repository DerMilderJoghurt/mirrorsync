"""Schreibweise von Datum und Uhrzeit in der Oberflaeche (seit 1.64.0).

Gespeichert und ueber API/MCP geliefert wird weiter wie bisher ("2026-12-27 01:12" oder "27.12.2026 01:12"). Erst beim
Anzeigen wird daraus die gewaehlte Schreibweise: Mein Konto > Vorgabe fuer alle (Einstellungen date_format/time_format)
> passend zur Sprache. Dieselben Regeln stehen fuer JavaScript in templates164.py (msDt)."""
import datetime
import re

import i18n

# Schluessel -> (mit Jahr, ohne Jahr)
DATES = {"dmy.": ("{d}.{m}.{y}", "{d}.{m}."), "dmy/": ("{d}/{m}/{y}", "{d}/{m}"), "dmy-": ("{d}-{m}-{y}", "{d}-{m}"),
         "mdy/": ("{m}/{d}/{y}", "{m}/{d}"), "iso": ("{y}-{m}-{d}", "{m}-{d}")}
TIMES = ("24", "12")
BY_LANG = {"de": "dmy.", "es": "dmy/", "fr": "dmy/", "it": "dmy/"}   # alles andere: iso (eindeutig)
system = None     # Funktion: (Datum, Uhrzeit) aus den Einstellungen, von app.py gesetzt
resolver = None   # Funktion: (Datum, Uhrzeit) der aktuellen Anfrage, von app.py gesetzt

ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$")
DMY = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})(?: (\d{2}):(\d{2})(?::(\d{2}))?)?$")
HM = re.compile(r"^(\d{2}):(\d{2})(?::(\d{2}))?$")


def current():
    """(Datum, Uhrzeit) als feste Schluessel, nie leer."""
    d = t = ""
    if resolver:
        try:
            d, t = resolver()
        except Exception:  # noqa: BLE001  (Anzeige darf nie scheitern)
            d = t = ""
    if d not in DATES:
        d = BY_LANG.get(i18n.current(), "iso")
    return d, t if t in TIMES else "24"


def _parse(v):
    """(j, m, t, h, min, s) als Text oder None. h ist None, wenn keine Uhrzeit dabei ist."""
    if isinstance(v, datetime.datetime):
        return tuple(v.strftime("%Y %m %d %H %M %S").split())
    if isinstance(v, datetime.date):
        return (*v.strftime("%Y %m %d").split(), None, None, None)
    if not isinstance(v, str):
        return None
    m = ISO.match(v)
    if m:
        return m.groups()
    m = DMY.match(v)
    if m:
        d, mo, y, *rest = m.groups()
        return (y, mo, d, *rest)
    return None


def clock(h, mi, s=None, style=None):
    """Uhrzeit: 24 Stunden "17:30" oder 12 Stunden "5:30 PM"."""
    sec = f":{s}" if s else ""
    if (style or current()[1]) != "12":
        return f"{h}:{mi}{sec}"
    n = int(h)
    return f"{n % 12 or 12}:{mi}{sec} {'PM' if n >= 12 else 'AM'}"


def full(v, style=None):
    """Datum mit Jahr, dazu die Uhrzeit, wenn vorhanden. Alles, was kein Datum ist, bleibt unveraendert."""
    p = _parse(v)
    if not p:
        return v if v is not None else ""
    ds, ts = style or current()
    out = DATES[ds][0].format(y=p[0], m=p[1], d=p[2])
    return out + (" " + clock(*p[3:], style=ts) if p[3] else "")


def date(v):
    """Nur das Datum mit Jahr."""
    p = _parse(v)
    return DATES[current()[0]][0].format(y=p[0], m=p[1], d=p[2]) if p else (v or "")


def day(v):
    """Tag und Monat ohne Jahr."""
    p = _parse(v)
    return DATES[current()[0]][1].format(y=p[0], m=p[1], d=p[2]) if p else (v or "")


def short(v):
    """Tag und Monat ohne Jahr, dazu Stunde und Minute."""
    p = _parse(v)
    return day(v) + (" " + clock(p[3], p[4]) if p[3] else "") if p else (v or "")


def hm(v, sec=False):
    """Nur die Uhrzeit, auch aus "17:30"."""
    p = _parse(v)
    if p:
        return clock(p[3], p[4], p[5] if sec else None) if p[3] else ""
    m = HM.match(v) if isinstance(v, str) else None
    return clock(m.group(1), m.group(2), m.group(3) if sec else None) if m else (v or "")


def choices(now=None):
    """Auswahl mit Beispiel: ([(Schluessel, Beispiel)], [(Schluessel, Beispiel)])."""
    now = now or datetime.datetime.now()
    y, m, d = now.strftime("%Y %m %d").split()
    return ([(k, f[0].format(y=y, m=m, d=d)) for k, f in DATES.items()],
            [(k, clock(now.strftime("%H"), now.strftime("%M"), style=k)) for k in TIMES])


def valid(date_fmt, time_fmt):
    return (not date_fmt or date_fmt in DATES) and (not time_fmt or time_fmt in TIMES)


def message(v):
    """Fuer Benachrichtigungen und Berichte: Vorgabe fuer alle. Ohne ausdrueckliche Wahl bleibt es bei 27.12.2026 17:30,
    damit Webhooks und Automationen, die das auswerten, nicht ploetzlich etwas anderes bekommen."""
    d, t = system() if system else ("", "")
    return full(v, (d if d in DATES else "dmy.", t if t in TIMES else "24"))
