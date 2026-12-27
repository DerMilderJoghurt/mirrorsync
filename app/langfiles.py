"""Sprachdateien verwalten (seit 1.64.0): Stand je Sprache, herunterladen, hochladen, entfernen, leere Vorlage.

Eigene Dateien liegen in config/languages/<code>.json (stecken damit auch in jeder Sicherung) und gelten vor den
mitgelieferten. Gespeichert wird nur, was von der mitgelieferten Sprache abweicht, damit spaetere Updates weiter wirken.
Geprueft wird jeder Text mit i18n.check_text()."""
import json
import os
import threading

import i18n

MAX_BYTES = 5 * 1024 * 1024
TEMPLATE_CODE = "xx"
_lock = threading.Lock()


class LangError(Exception):
    """Datei kann nicht uebernommen werden. args: Text und Werte fuer i18n.t()."""


def _path(code):
    """Pfad der eigenen Datei, immer direkt in config/languages."""
    base = os.path.join(os.path.abspath(i18n.CUSTOM_DIR), "")
    path = os.path.normpath(os.path.join(base, code + ".json"))
    if not i18n.CODE.fullmatch(code) or not path.startswith(base):
        raise LangError("Sprachkürzel fehlt oder ist ungültig (Beispiele: nl, pl, pt-br).")
    return path


def missing(code):
    """Quelltexte ohne eigene Uebersetzung (angezeigt wird dann Englisch bzw. Deutsch)."""
    if code == i18n.SOURCE:
        return []
    cat = i18n._cat.get(code, {})
    return [k for k in i18n._universe if k not in cat]


def status(code):
    total = len(i18n._universe)
    miss = len(missing(code))
    done = total - miss
    shipped, custom = code in i18n._shipped or code == i18n.SOURCE, code in i18n._custom
    return {"code": code, "name": i18n._names.get(code, code),
            "origin": "shipped+custom" if shipped and custom else "shipped" if shipped else "custom",
            "total": total, "translated": done, "missing": miss, "custom_texts": len(i18n._custom.get(code, {})),
            "percent": 100 if not miss else min(99, done * 100 // max(total, 1))}


def overview():
    return [status(c) for c, _ in i18n.languages()]


def export(code):
    """Inhalt der Datei zum Herunterladen: alle Texte, fehlende mit leerem Wert. code 'xx' = leere Vorlage."""
    if code == TEMPLATE_CODE:
        meta, cat = {"name": "", "code": ""}, {}
    elif code == i18n.SOURCE:
        meta, cat = {"name": i18n._names[code], "code": code}, {k: k for k in i18n._universe}
    else:
        meta, cat = {"name": i18n._names.get(code, code), "code": code}, i18n._cat.get(code, {})
    out = {"_meta": meta}
    out.update({k: cat.get(k, "") for k in i18n._universe})
    return json.dumps(out, ensure_ascii=False, indent=1) + "\n"


def _pairs(items):
    out = {}
    for k, v in items:
        if k in out and out[k] != v and v:
            out[k] = v
        else:
            out.setdefault(k, v)
    return out


def parse(blob, code="", name=""):
    """Datei pruefen, ohne etwas zu speichern. Liefert dict(code, name, texts, rejected, unknown, empty, same)."""
    if len(blob) > MAX_BYTES:
        raise LangError("Die Sprachdatei ist zu groß (höchstens {0} MB).", MAX_BYTES // 1048576)
    try:
        data = json.loads(blob.decode("utf-8-sig"), object_pairs_hook=_pairs)
    except (ValueError, RecursionError):
        raise LangError("Das ist keine gültige Sprachdatei (JSON in UTF-8 erwartet).") from None
    if not isinstance(data, dict):
        raise LangError("Das ist keine gültige Sprachdatei (JSON in UTF-8 erwartet).")
    meta = data.pop("_meta", None)
    meta = meta if isinstance(meta, dict) else {}
    code = str(code or meta.get("code") or "").strip().lower().replace("_", "-")
    if not i18n.CODE.fullmatch(code) or code == TEMPLATE_CODE:
        raise LangError("Sprachkürzel fehlt oder ist ungültig (Beispiele: nl, pl, pt-br).")
    if code == i18n.SOURCE:
        raise LangError("Deutsch ist die Ausgangssprache und lässt sich nicht ersetzen.")
    shipped = i18n._shipped.get(code, {})
    name = " ".join(str(name or meta.get("name") or "").split())[:40]
    if code in i18n._shipped:
        name = i18n._names.get(code, code)
    elif not name:
        raise LangError("Name der Sprache fehlt (in der Datei unter _meta → name).")
    elif any(c in name for c in "<>{}"):
        raise LangError("Name der Sprache: ohne < > { }.")
    known = set(i18n._universe)
    texts, rejected, unknown, empty, same = {}, [], 0, 0, 0
    for k, v in data.items():
        if k not in known:
            unknown += 1
        elif not isinstance(v, str):
            rejected.append({"text": k, "reason": "kein Text"})
        elif not v.strip():
            empty += 1
        elif shipped.get(k) == v:
            same += 1
        else:
            why = i18n.check_text(k, v)
            if why:
                rejected.append({"text": k, "reason": why})
            else:
                texts[k] = v
    if not texts and not same:
        raise LangError("In der Datei steht keine Übersetzung, die übernommen werden kann ({0} abgelehnt, {1} unbekannt, {2} leer).",
                        len(rejected), unknown, empty)
    return {"code": code, "name": name, "texts": texts, "rejected": rejected, "unknown": unknown, "empty": empty, "same": same}


def save(p):
    """Gepruefte Datei speichern und sofort verwenden. Ersetzt eine fruehere eigene Datei dieser Sprache."""
    with _lock:
        if not p["texts"] and p["code"] in i18n._shipped:   # nichts weicht ab: keine eigene Datei noetig
            _remove(p["code"])
        else:
            os.makedirs(i18n.CUSTOM_DIR, exist_ok=True)
            tmp = _path(p["code"]) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"_meta": {"name": p["name"], "code": p["code"]}, **p["texts"]}, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, _path(p["code"]))
        i18n.load()
    return status(p["code"])


def _remove(code):
    try:
        os.remove(_path(code))
    except FileNotFoundError:
        pass


def delete(code):
    """Eigene Datei entfernen. Bei einer mitgelieferten Sprache gelten danach wieder deren Texte."""
    if code not in i18n._custom:
        raise LangError("Zu dieser Sprache gibt es keine eigene Datei.")
    if code not in i18n._shipped and code == i18n.default_lang:
        raise LangError("Diese Sprache ist die Standardsprache. Bitte zuerst eine andere Standardsprache wählen.")
    with _lock:
        _remove(code)
        i18n.load()
