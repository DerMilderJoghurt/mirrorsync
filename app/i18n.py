"""Uebersetzungen. Quelltexte sind Deutsch, jede Sprache ist eine JSON-Datei in app/i18n/<code>.json:

    {"_meta": {"name": "English", "code": "en"}, "Deutscher Text": "Translated text", ...}

Neue Sprache: en.json kopieren, z. B. als nl.json, _meta anpassen und die Werte uebersetzen. Fehlt ein Eintrag,
wird Englisch und danach Deutsch angezeigt. Platzhalter {0}, {1} … und {name} sowie HTML-Tags und {{ … }} muessen
unveraendert bleiben.

Wie uebersetzt wird:
* Templates: Beim Laden wird jeder Text zwischen Tags (mit Inline-Tags wie <b> und {{ … }} als eine Einheit),
  title/placeholder/aria-label und Texte in JavaScript-Strings ersetzt, wenn sie im Katalog stehen. Pro Sprache
  entsteht eine eigene Template-Fassung ("en::index.html").
* Ausgaben {{ … }} laufen durch t(): ein genauer Treffer im Katalog oder ein Muster mit {0} (z. B. Meldungen
  aus dem Programm wie "Sicherung {0} gelöscht.") wird uebersetzt, alles andere bleibt unveraendert.
* Im Python-Code: t("Text") oder t("Text {0}", wert) mit der Sprache der aktuellen Anfrage.
* Namen aus Daten (Aufgaben, Benutzer, Ordner …) werden nie uebersetzt: siehe uirules.py und data_names.

Eigene Sprachdateien (seit 1.64.0, langfiles.py) liegen in config/languages/<code>.json und gelten vor den
mitgelieferten. Weil Uebersetzungen in den Quelltext der Templates eingesetzt werden, prueft check_text() jeden Text aus
einer eigenen Datei, beim Hochladen und noch einmal beim Laden."""
import collections
import json
import os
import re
import threading

SOURCE = "de"
DEFAULT = "en"
DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "i18n")
_cat = {}          # code -> {quelltext: uebersetzung}
_pat = {}          # code -> [(regex, schluessel, laengster Textteil)]
_names = {SOURCE: "Deutsch"}
_shipped = {}      # code -> mitgelieferter Katalog
_custom = {}       # code -> eigener Katalog (nur gepruefte Texte)
_universe = ()     # alle Quelltexte der mitgelieferten Kataloge
CUSTOM_DIR = None  # config/languages, von app.py gesetzt
_lock = threading.Lock()
_local = threading.local()
default_lang = DEFAULT     # Systemsprache (Einstellung "language"), von app.py gesetzt
resolver = None            # Funktion: Sprache der aktuellen Anfrage oder None
data_names = None          # Funktion: Menge aller Namen aus Daten (Aufgaben, Benutzer …), von app.py gesetzt
PH = re.compile(r"\{(\d+)\}")


CODE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,8})?$")
_SIG = re.compile(r"\{\{|\{%|\{#|\$\{|\{\w+\}|<[^<>]*>|&#?\w+;?|\\\\.|[<>{}`\\\\]", re.S)
_CLOSE = {"{{": "}}", "{%": "%}", "{#": "#}", "${": "}"}
_FREE = {"&nbsp;", "&thinsp;", "&#8239;", "&#160;", "&amp;"}   # Leerzeichen, z. B. im Franzoesischen vor : und !


_LIT = re.compile(r"""(?:(==|!=)\s*)?(?:"[^"'\\{}<>]*"|'[^"'\\{}<>]*')""")
_TATTR = re.compile(r'(\s(?:title|placeholder|aria-label|alt)=)"[^"{}<>&`\\]*"')
_PLURAL = re.compile(r'^\{\{\s*…\s*if ([\w.]+) [=!]= 1(?:\s+else\s+…)?\s*\}\}$')   # {{ "e" if n != 1 }}
_PSEUDO = re.compile(r"^<([^\W\d][^\s<>=/\"']*)( [^<>=\"'/]*)?>$")                  # <Name>, <Gruppen-ID>: kein HTML
HTML_TAGS = frozenset("""a abbr acronym address animate applet area article aside audio b base basefont bdi bdo bgsound big blink
 blockquote body br button canvas caption center circle cite code col colgroup command content data datalist dd defs del desc
 details dfn dialog dir div dl dt element ellipse em embed fieldset figcaption figure filter font footer foreignobject form
 frame frameset g h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe image img input ins isindex kbd keygen label legend li
 line link listing main map mark marquee mask math menu menuitem meta meter multicol nav nextid nobr noembed noframes noscript
 object ol optgroup option output p param path pattern picture plaintext polygon polyline portal pre progress q rb rect rp rt
 rtc ruby s samp script search section select set shadow slot small source spacer span stop strike strong style sub summary
 sup svg switch symbol table tbody td template text textarea tfoot th thead time title tr track tspan tt u ul use var video
 view wbr xmp""".split())


def _norm(tok):
    """Uebersetzbare Teile innerhalb eines Platzhalters oder Tags ausblenden: Texte in {{ "a" if x else "b" }} (nicht
    die Vergleichswerte nach ==), Attribute wie title und Platzhalter wie <Name>, die kein HTML sind."""
    if tok.startswith("{{"):
        return _LIT.sub(lambda m: m.group(0) if m.group(1) else "…", tok)
    if tok.startswith("<"):
        m = _PSEUDO.match(tok)
        if m and m.group(1).lower() not in HTML_TAGS:
            return "<…>"
        return _TATTR.sub(r'\1"…"', tok)
    return tok


def _tokens(text):
    """Platzhalter, Tags, Entities und Sonderzeichen der Reihe nach. Ohne "{{.*?}}" als Regex, weil das bei vielen "{{" ohne
    Ende quadratisch lange dauert (hochgeladene Dateien)."""
    out, pos, open_end = [], 0, set()
    while True:
        m = _SIG.search(text, pos)
        if not m:
            return out
        tok, pos = m.group(), m.end()
        close = _CLOSE.get(tok)
        if close:
            end = -1 if tok in open_end else text.find(close, pos)
            if end >= 0:
                pos = end + len(close)
                tok = text[m.start():pos]
            else:                       # nie geschlossen: nur die Klammer selbst zaehlt
                open_end.add(tok)
                pos = m.start() + 1
                if tok == "${":
                    continue
                tok = "{"
        out.append(tok)


def _outer_quotes(text):
    """Gerade Anfuehrungszeichen ausserhalb von {{ … }}."""
    n, pos = 0, 0
    while True:
        a = text.find("{{", pos)
        b = text.find("}}", a + 2) if a >= 0 else -1
        if b < 0:
            return n + text.count('"', pos)
        n += text.count('"', pos, a)
        pos = b + 2


def signature(text):
    """Alles, was in Original und Uebersetzung gleich sein muss: Platzhalter, HTML-Tags, Entities, Sonderzeichen."""
    return collections.Counter(_norm(x) for x in _tokens(text) if x not in _FREE)


def _plurals(sig):
    """Mehrzahl-Endungen herausnehmen: Wie viele es davon gibt, haengt von der Sprache ab. Liefert ihre Variablen."""
    found = {k: m.group(1) for k in sig for m in [_PLURAL.match(k)] if m}
    for k in found:
        del sig[k]
    return set(found.values())


def check_text(key, value):
    """Grund (deutscher Text), warum eine Uebersetzung nicht genommen wird, oder None."""
    if len(value) > 4 * len(key) + 200:
        return "viel länger als das Original"
    want, have = signature(key), signature(value)
    extra = _plurals(have) - _plurals(want)
    if extra or want != have:
        diff = list((want - have) | (have - want))
        if any(x[0] in "<>&`$" for x in diff):
            return "HTML oder Sonderzeichen anders als im Original"
        return "Platzhalter anders als im Original"
    if _outer_quotes(value) > _outer_quotes(key):     # in {{ … }} hat signature() sie schon geprueft
        return "gerades Anführungszeichen, das im Original nicht vorkommt"
    if any(ord(c) < 32 or c in "\x7f\u2028\u2029" for c in value if c not in key):
        return "Zeilenumbruch oder Steuerzeichen, das im Original nicht vorkommt"
    return None


def _read(path):
    """(meta, texte) einer Sprachdatei oder None."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("kein Objekt")
    except (OSError, ValueError) as e:
        print(f"Sprachdatei {os.path.basename(path)} nicht lesbar: {e}", flush=True)
        return None
    meta = data.pop("_meta", {})
    return meta if isinstance(meta, dict) else {}, {k: v for k, v in data.items() if isinstance(v, str) and v}


def _files(folder):
    if not folder or not os.path.isdir(folder):
        return []
    return [(f[:-5], os.path.join(folder, f)) for f in sorted(os.listdir(folder)) if f.endswith(".json") and CODE.fullmatch(f[:-5])]


def load():
    global _cat, _pat, _names, _shipped, _custom, _universe
    shipped, custom, names, pats = {}, {}, {SOURCE: "Deutsch"}, {}
    for code, path in _files(DIR):
        got = _read(path)
        if got:
            names[code] = got[0].get("name") or code
            shipped[code] = got[1]
    universe = {k: None for c in shipped.values() for k in c}
    for code, path in _files(CUSTOM_DIR):
        got = _read(path) if code != SOURCE else None
        if got:
            if code not in shipped:
                names[code] = str(got[0].get("name") or code)[:40]
            custom[code] = {k: v for k, v in got[1].items() if k in universe and check_text(k, v) is None}
    cats = {c: dict(shipped.get(c, {}), **custom.get(c, {})) for c in {**shipped, **custom}}
    for code, cat in cats.items():
        lst = []
        for k in cat:
            if PH.search(k):
                parts = PH.split(k)
                lit = [p for i, p in enumerate(parts) if i % 2 == 0]
                longest = max(lit, key=len)
                if len("".join(lit).strip()) < 4:
                    continue
                rx = "".join(re.escape(p) if i % 2 == 0 else f"(?P<g{p}_{i}>.+?)" for i, p in enumerate(parts))
                lst.append((re.compile("^" + rx + "$", re.S), k, longest))
        lst.sort(key=lambda x: -len(x[2]))
        pats[code] = lst
    with _lock:
        _cat, _pat, _names, _shipped, _custom, _universe = cats, pats, names, shipped, custom, tuple(universe)


def languages():
    """[(code, Name)] fuer Auswahllisten, Englisch zuerst."""
    codes = sorted(set(_cat) | {SOURCE}, key=lambda c: (c != DEFAULT, _names.get(c, c).lower()))
    return [(c, _names.get(c, c)) for c in codes]


def user_choice(value, header=None):
    """Eigene Wahl eines Benutzers als feste Sprache: "" = Vorgabe, "browser" = aus Accept-Language."""
    if value == "browser":
        return from_header(header) or ""
    return value if value and valid(value) else ""


def valid(code):
    return code == SOURCE or code in _cat


def current():
    if resolver:
        try:
            v = resolver()
            if v:
                return v
        except Exception:
            pass
    return getattr(_local, "lang", None) or default_lang


def set_current(code):
    _local.lang = code if valid(code or "") else None


def _lookup(text, lang):
    if lang == SOURCE:
        return None
    hit = _cat.get(lang, {}).get(text)
    if hit is None and lang != DEFAULT:
        hit = _cat.get(DEFAULT, {}).get(text)
    return hit


def _match(text, lang, depth):
    for code in ([lang, DEFAULT] if lang != DEFAULT else [lang]):
        for rx, key, longest in _pat.get(code, ()):
            if longest and longest not in text:
                continue
            m = rx.match(text)
            if not m:
                continue
            tr = _cat[code][key]
            vals, names = {}, _known_names()
            for name, v in m.groupdict().items():
                idx = name[1:].split("_")[0]
                vals[idx] = translate(v, lang, depth + 1) if depth < 3 and v not in names else v
            return PH.sub(lambda mm: vals.get(mm.group(1), mm.group(0)), tr)
    return None


def _known_names():
    if data_names:
        try:
            return data_names()
        except Exception:  # noqa: BLE001
            pass
    return ()


def translate(text, lang=None, depth=0):
    """Text uebersetzen, wenn er im Katalog steht oder auf ein Muster passt; sonst unveraendert."""
    lang = lang or current()
    if lang == SOURCE or not isinstance(text, str) or not text or len(text) > 3000:
        return text
    s = text.strip()
    if not s:
        return text
    hit = _lookup(s, lang)
    if hit is None:
        hit = _match(s, lang, depth)
    if hit is None:
        if _MISS and depth == 0 and LETTER.search(s):
            _miss(s)
        return text
    if s != text:   # Leerzeichen am Rand erhalten
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        return lead + hit + trail
    return hit


_MISS = os.environ.get("I18N_MISSES")   # Entwicklerhilfe: nicht gefundene Texte in diese Datei schreiben


def _miss(s):
    try:
        with open(_MISS, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    except OSError:
        pass


def t(text, *args, lang=None, **kw):
    """Uebersetzen und Platzhalter fuellen: t("Sicherung {0} gelöscht.", name)."""
    lang = lang or current()
    out = _lookup(text, lang) if lang != SOURCE else None
    out = text if out is None else out
    if args:
        out = PH.sub(lambda m: str(args[int(m.group(1))]) if int(m.group(1)) < len(args) else m.group(0), out)
    if kw:
        for k, v in kw.items():
            out = out.replace("{" + k + "}", str(v))
    return out


def translate_deep(obj, keys=("description", "summary", "instructions", "title"), lists=("tags",), lang=None):
    """Texte in verschachtelten Daten (OpenAPI, MCP-Tools) uebersetzen: nur Werte unter den genannten Schluesseln."""
    lang = lang or current()
    if lang == SOURCE:
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(v, str) and k in keys:
                out[k] = translate(v, lang)
            elif isinstance(v, list) and k in lists:
                out[k] = [translate(x, lang) if isinstance(x, str) else x for x in v]
            else:
                out[k] = translate_deep(v, keys, lists, lang)
        return out
    if isinstance(obj, list):
        return [translate_deep(x, keys, lists, lang) for x in obj]
    return obj


def from_header(value):
    """Erste passende Sprache aus Accept-Language ('es-ES,es;q=0.9,en;q=0.8') oder None."""
    for part in (value or "").split(","):
        full = part.split(";")[0].strip().lower()
        for code in (full, full.split("-")[0]):
            if code and valid(code):
                return code
    return None


# ---------------------------------------------------------------- Templates
INLINE = {"b", "i", "strong", "em", "code", "a", "small", "br", "kbd", "u", "sup", "sub"}
TOKEN = re.compile(r"(\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}|<!--.*?-->|<script\b.*?</script\s*>|<style\b.*?</style\s*>"
                   r"|<[a-zA-Z/!](?:\"[^\"]*\"|'[^']*'|[^>{\"']|\{\{.*?\}\}|\{%.*?%\}|\{(?![{%]))*>)", re.S)
ATTR = re.compile(r"""(\s)(placeholder|title|aria-label|alt|label|data-confirm|data-title|data-t|data-l|onclick|onsubmit|onchange|oninput|value)=(["'])(.*?)\3""", re.S)
JS_STR = re.compile(r"""'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`""", re.S)
LETTER = re.compile(r"[A-Za-zÄÖÜäöüß]{2,}")


def _tag_name(tok):
    m = re.match(r"</?\s*([a-zA-Z0-9]+)", tok)
    return m.group(1).lower() if m else ""


def _plain(unit):
    return re.sub(r"\{\{.*?\}\}|<[^>]*>", " ", unit, flags=re.S)


def _units(src):
    """Liefert Tokens [(art, text)] und Einheiten [(start_idx, end_idx)] (Index in Tokens, inklusive)."""
    toks, pos = [], 0
    for m in TOKEN.finditer(src):
        if m.start() > pos:
            toks.append(("text", src[pos:m.start()]))
        tok = m.group(0)
        if tok.startswith("{{"):
            kind = "expr"
        elif tok.startswith("{%") or tok.startswith("{#") or tok.startswith("<!--"):
            kind = "ctl"
        elif tok.lower().startswith("<script") or tok.lower().startswith("<style"):
            kind = "script" if tok.lower().startswith("<script") else "ctl"
        else:
            # Inline-Tags gehoeren zum Satz, ausser sie tragen selbst Template-Logik (z. B. Navigation)
            kind = "inline" if _tag_name(tok) in INLINE and "{{" not in tok and "{%" not in tok else "tag"
        toks.append((kind, tok))
        pos = m.end()
    if pos < len(src):
        toks.append(("text", src[pos:]))
    units, run = [], []

    def flush():
        if run:
            a, b = run[0], run[-1]
            # Rand: Leerzeichen-Text und nicht geoeffnete/geschlossene Tags vorn/hinten abschneiden
            def edge(i):   # Leerraum und Symbole ({{ ICON.x }}) am Rand gehoeren nicht zum Text
                k, v = toks[i]
                return (k == "text" and not v.strip()) or (k == "expr" and v.replace(" ", "").startswith("{{ICON.")) \
                    or (k == "inline" and _tag_name(v) == "br")
            def opening(i):
                return toks[i][0] == "inline" and not toks[i][1].startswith("</") and _tag_name(toks[i][1]) != "br"

            def closing(i):
                return toks[i][0] == "inline" and toks[i][1].startswith("</")

            def count(name, lo, hi, close):
                return sum(1 for j in range(lo, hi + 1) if toks[j][0] == "inline" and _tag_name(toks[j][1]) == name
                           and toks[j][1].startswith("</") == close)
            changed = True
            while changed and a <= b:   # Leerraum, Symbole und nicht passende Tags am Rand abschneiden
                changed = False
                if edge(a) or closing(a) or (opening(a) and count(_tag_name(toks[a][1]), a, b, True) == 0):
                    a += 1
                    changed = True
                elif edge(b) or (opening(b)) or (closing(b) and count(_tag_name(toks[b][1]), a, b, False) == 0):
                    b -= 1
                    changed = True
                elif a < b and opening(a) and closing(b) and _tag_name(toks[a][1]) == _tag_name(toks[b][1]) \
                        and count(_tag_name(toks[a][1]), a, b, False) == 1:
                    a, b = a + 1, b - 1   # umschliessendes <a>…</a> oder <b>…</b> gehoert nicht zum Text
                    changed = True
            if a <= b:
                unit = "".join(t for _, t in toks[a:b + 1]).strip()
                if LETTER.search(_plain(unit)):
                    units.append((a, b))
        run.clear()
    for i, (kind, _) in enumerate(toks):
        if kind in ("text", "expr", "inline"):
            run.append(i)
        else:
            flush()
    flush()
    return toks, units


def _js_strings(code):
    for m in JS_STR.finditer(code):
        q = m.group(0)[0]
        body = m.group(1) if q == "'" else m.group(2) if q == '"' else m.group(3)
        yield m.start(), m.end(), q, body


def _js_escape(text, q):
    return text.replace("\\", "\\\\").replace(q, "\\" + q) if q != "`" else text.replace("`", "\\`")


def _tr_js(code, cat):
    out, pos = [], 0
    for a, b, q, body in _js_strings(code):
        tr = cat.get(body)
        if tr is not None:
            out.append(code[pos:a] + q + _js_escape(tr, q) + q)
            pos = b
    out.append(code[pos:])
    return "".join(out)


def _tr_tag(tok, cat):
    def sub(m):
        sp, name, q, val = m.groups()
        if name.startswith("on"):
            new = _tr_js(val.replace("&quot;", '"'), cat)
            if new == val.replace("&quot;", '"'):
                return m.group(0)
            new = new.replace('"', "&quot;") if q == '"' else new
            return f"{sp}{name}={q}{new}{q}"
        if name == "value" and not re.search(r"type=[\"']?(submit|button)", tok):
            return m.group(0)
        tr = cat.get(val.strip())
        if tr is None:
            return m.group(0)
        tr = tr.replace(q, "&quot;" if q == '"' else "&#39;")
        return f"{sp}{name}={q}{tr}{q}"
    return ATTR.sub(sub, tok)


def translate_source(src, cat):
    """Template-Quelltext in eine Sprache uebersetzen (cat: Katalog dieser Sprache, mit Englisch aufgefuellt)."""
    toks, units = _units(src)
    out = [t for _, t in toks]
    done = set()
    for a, b in units:
        raw = "".join(t for _, t in toks[a:b + 1])
        key = raw.strip()
        tr = cat.get(key)
        if tr is not None:
            lead = raw[:len(raw) - len(raw.lstrip())]
            trail = raw[len(raw.rstrip()):]
            out[a] = lead + tr + trail
            for i in range(a + 1, b + 1):
                out[i] = ""
            done.update(range(a, b + 1))
    for i, (kind, tok) in enumerate(toks):
        if i in done:
            continue
        if kind in ("tag", "inline"):
            out[i] = _tr_tag(tok, cat)
        elif kind == "script":
            m = re.match(r"(<script\b[^>]*>)(.*)(</script\s*>)$", tok, re.S)
            if m:
                out[i] = m.group(1) + _tr_js(m.group(2), cat) + m.group(3)
    res = "".join(out)
    # Verweise auf andere Templates auf dieselbe Sprache umbiegen
    return res


def catalog_for(lang):
    if lang == SOURCE:
        return {}
    cat = dict(_cat.get(DEFAULT, {}))
    cat.update(_cat.get(lang, {}))
    return cat


# ---------------------------------------------------------------- Werkzeug: Texte sammeln (python -m i18n)
def extract_templates(templates):
    """Alle uebersetzbaren Einheiten aus den Templates (fuer die Pflege der Kataloge)."""
    found = {}
    for name, src in templates.items():
        toks, units = _units(src)
        for a, b in units:
            found.setdefault("".join(t for _, t in toks[a:b + 1]).strip(), name)
        for kind, tok in toks:
            if kind in ("tag", "inline"):
                for m in ATTR.finditer(tok):
                    _, an, _, val = m.groups()
                    if an.startswith("on"):
                        for _, _, _, body in _js_strings(val.replace("&quot;", '"')):
                            if LETTER.search(body) and " " in body:
                                found.setdefault(body, name + " (js)")
                    elif an != "value" and LETTER.search(_plain(val)):
                        found.setdefault(val.strip(), name + " (attr)")
            elif kind in ("expr", "ctl") and not tok.startswith("{#"):
                for _, _, _, body in _js_strings(tok):
                    if re.search(r"[A-Za-zäöüß]{2}", body) and (re.search(r"[äöüßÄÖÜ ]", body) or body[:1].isupper()):
                        found.setdefault(body, name + " (expr)")
            elif kind == "script":
                for _, _, _, body in _js_strings(tok):
                    if LETTER.search(body) and re.search(r"[A-ZÄÖÜ][a-zäöüß]|[äöüßÄÖÜ…]|[a-z]{3,} [a-z]", body) \
                            and not re.match(r"^[#.\[/]|^[a-z-]+$|^\w+/\w+", body):
                        found.setdefault(body, name + " (js)")
    return found


load()
