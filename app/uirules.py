"""Regeln fuer Ausgaben {{ … }} in den Templates (seit 1.64.0), angewendet beim Laden der Templates.

1. Namen aus Daten (Aufgaben, Benutzer, Ordner, Notizen …) werden nie uebersetzt, auch wenn sie wie ein Text der
   Oberflaeche heissen (eine Aufgabe "Sicherung" bleibt in jeder Sprache "Sicherung").
   |data  = nie uebersetzen
   |label = uebersetzen, ausser es ist ein bekannter Name (Rollen, Speicherorte: eingebaute und eigene gemischt)
2. Zeitpunkte erscheinen in der gewaehlten Schreibweise (datefmt.py). Nur im Text, nie in Attributen wie value.

Eine neue Ausgabe wie {{ x.name }} ist damit ohne weiteres Zutun geschuetzt. Ausnahmen stehen in LABELS."""
import re

DATA_ATTRS = {"name", "note", "caution", "job_name", "parent_name", "remote", "path", "source", "dest", "eff_dest", "target_name", "folder", "loc", "host"}
LABEL_ATTRS = {"user", "by", "created_by", "paused_by", "disabled_by", "ack_by"}   # Benutzer oder z. B. "Zeitplan"
# Ausgaben ohne Punkt (Schleifenvariablen, Felder der Seite), die Namen enthalten
DATA_VARS = {"g.user", "name", "jname", "kname", "who", "owner", "enc_remote", "central_name", "user", "path", "uri", "part", "f", "f.name"}
DATA_IN = {("vis_picker.html", "n"), ("audit.html", "u"), ("group_edit.html", "n"), ("job.html", "r"), ("job.html", "t"),
           ("index.html", "t"), ("remotes.html", "t"), ("remote_edit.html", "t"), ("ffs_import.html", "r"),
           ("dashboard_tiles.html", "ln.name"), ("dashboard_tiles.html", "x.name"), ("log.html", "job.note"),
           ("compare.html", "p"), ("access.html", "h.host")}
# Gemischt: eingebaute Texte und eigene Namen
LABELS = {("*", "role.name"), ("hooks.html", "l"), ("*", "t.name"), ("*", "k.role_name"), ("*", "c.role_name"), ("*", "l.label"), ("*", "x.label"),
          ("*", "b.label"), ("*", "sl.label"), ("*", "f.label"), ("*", "d.label"), ("*", "s.label"), ("*", "tab.name"),
          ("api_keys.html", "r.name"), ("api_key_edit.html", "r.name"), ("user_edit.html", "r.name"), ("users.html", "r.name"),
          ("roles.html", "r.name"), ("app_connect.html", "r.name"), ("oauth.html", "r.name"), ("access.html", "name"),
          ("access.html", "my_loc.name"), ("general.html", "my_loc.name"), ("dashboard_tiles.html", "b.name"),
          ("mcp_settings.html", "x.name")}
DATE_ATTRS = {"at", "ts", "created", "last_used", "last_login", "last_run", "next_run", "next_full", "next_at", "start", "started",
              "finished", "done", "since", "expires", "until", "checked", "mtime", "mod", "time", "date", "last_command", "next"}
DATE_VARS = {"next_report", "next_geoip"}

EXPR = re.compile(r"\{\{(-?)(.*?)(-?)\}\}", re.S)
PLAIN = re.compile(r"^[A-Za-z_]\w*(?:\.\w+|\[\w+(?:\.\w+)?\])*$")
JOIN = re.compile(r"^(\(?[\w.]*(?:names|members|followers|remotes|tags|jobs|paths|files)(?: or \[\]\))?(?:\|map\(attribute=(?:0|'name'|'dest')\))?\|join\([^()]*\))(.*)$", re.S)
IF = re.compile(r"^([\w.]+)( (?:if|or) .+)$", re.S)
# Jede Stelle laesst sich nur auf eine Art lesen ({{ … }} endet beim ersten }}), sonst dauert ein Tag ohne ">" exponentiell lange
TAG = re.compile(r"<[a-zA-Z/!](?:\"[^\"]*\"|'[^']*'|\{\{[^}]*\}(?:[^}]+\})*\}|\{%[^%]*%+(?:[^%}][^%]*%+)*\}|[^>{\"'])*>"
                 r"|<script\b.*?</script\s*>|<style\b.*?</style\s*>", re.S)


def _kind(tpl, expr):
    """'label', 'data' oder None fuer einen einfachen Ausdruck wie job.name."""
    if expr.startswith("ICON."):
        return None
    if ("*", expr) in LABELS or (tpl, expr) in LABELS:
        return "label"
    if expr in DATA_VARS or (tpl, expr) in DATA_IN:
        return "data"
    last = expr.rsplit(".", 1)[1] if "." in expr else ""
    return "data" if last in DATA_ATTRS else "label" if last in LABEL_ATTRS else None


def _name_rule(tpl, body):
    if PLAIN.match(body):
        k = _kind(tpl, body)
        return f"{body}|{k}" if k else None
    m = JOIN.match(body)
    if m:
        return f"{m.group(1)}|data{m.group(2)}"
    m = IF.match(body)
    if m and PLAIN.match(m.group(1)):
        k = _kind(tpl, m.group(1))
        return f"{m.group(1)}|{k}{m.group(2)}" if k else None
    return None


def _is_date(body):
    return body in DATE_VARS or "." in body and body.rsplit(".", 1)[1] in DATE_ATTRS


def _date_rule(body):
    if PLAIN.match(body):
        return f"{body}|dt" if _is_date(body) else None
    m = IF.match(body)
    return f"{m.group(1)}|dt{m.group(2)}" if m and PLAIN.match(m.group(1)) and _is_date(m.group(1)) else None


def apply(tpl, src):
    """Quelltext eines Templates mit den Filtern versehen."""
    spans, pos = [], 0
    for m in TAG.finditer(src):   # Bereiche, in denen kein Text steht: Tags mit Attributen, Skripte, Stile
        spans.append((m.start(), m.end()))
    out, i = [], 0
    for m in EXPR.finditer(src):
        while i < len(spans) and spans[i][1] <= m.start():
            i += 1
        in_tag = i < len(spans) and spans[i][0] <= m.start()
        body = m.group(2).strip()
        new = _name_rule(tpl, body) or (None if in_tag else _date_rule(body))
        if new:
            out.append(src[pos:m.start()] + "{{" + m.group(1) + " " + new + " " + m.group(3) + "}}")
            pos = m.end()
    return "".join(out) + src[pos:]
