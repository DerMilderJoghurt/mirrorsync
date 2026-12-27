"""Einstellungen > Sprache (seit 1.64.0): Vorgabe fuer alle, Schreibweise von Datum und Uhrzeit, Sprachdateien.
Dazu die passenden Funktionen fuer REST-API und MCP."""
import json

from flask import Response, abort, g, request, session

import apigui
import datefmt
import i18n
import langfiles
from api import ApiError
from apigui import BOOL, INT, STR, S, _bool, _check_keys, _t, action

core = None
SHOW_MAX = 500   # so viele fehlende oder abgelehnte Texte zeigt die Seite
AUTO = "auto"


# ---------------------------------------------------------------- Vorgabe fuer alle
def defaults():
    s = core.load_settings()
    return {"language": s.get("language") or i18n.default_lang, "browser": bool(s.get("language_browser")),
            "date_format": s.get("date_format") or AUTO, "time_format": s.get("time_format") or AUTO}


def _style(d):
    """(Datum, Uhrzeit, Fehler) aus einem Formular oder API-Aufruf. "auto" und leer = keine eigene Wahl."""
    out = []
    for k in ("date_format", "time_format"):
        v = d.get(k)
        out.append("" if v in (None, "", AUTO) else str(v))
    return out[0], out[1], None if datefmt.valid(*out) else "Unbekannte Schreibweise für Datum oder Uhrzeit."


def save_defaults(d):
    """Vorgabe speichern (alle Felder). Liefert einen Fehlertext oder None."""
    lang = d.get("language") or ""
    if not i18n.valid(lang):
        return "Unbekannte Sprache."
    df, tf, err = _style(d)
    if err:
        return err
    with core._lock:
        s = core.load_settings()
        s.update(language=lang, language_browser=_bool(d.get("browser")), date_format=df, time_format=tf)
        core.save_settings(s)
    i18n.default_lang = lang
    return None


def save_account(name, d):
    """Eigene Sprache und Schreibweise eines Benutzers. Nur angegebene Felder. Liefert einen Fehlertext oder None.
    name None = nur pruefen."""
    ch = {}
    if "language" in d:
        lang = d["language"] or ""
        if lang and lang != "browser" and not i18n.valid(lang):
            return "Unbekannte Sprache."
        ch["lang"] = lang
    df, tf, err = _style(d)
    if err:
        return err
    if "date_format" in d:
        ch["date_format"] = df
    if "time_format" in d:
        ch["time_format"] = tf
    if name and ch:
        core.store.update(name, **ch)
    return None


# ---------------------------------------------------------------- Sprachdateien
def _reload():
    core.app.jinja_env.cache.clear()   # Templates enthalten die uebersetzten Texte


def upload(blob, code="", name="", merge=False):
    p = langfiles.parse(blob, code, name)
    if merge:
        p["texts"] = {**{k: v for k, v in i18n._custom.get(p["code"], {}).items()}, **p["texts"]}
    st = langfiles.save(p)
    _reload()
    core.audit_add("settings", "Sprachdatei hochgeladen", f"{st['name']} ({st['code']})",
                   info={"Texte": len(p["texts"]), "Abgelehnt": len(p["rejected"])})
    return p, st


def remove(code):
    name = i18n._names.get(code, code)
    langfiles.delete(code)
    _reload()
    core.audit_add("settings", "Sprachdatei entfernt", f"{name} ({code})")
    return name


def _err(e):
    return i18n.t(e.args[0], *e.args[1:])


def _file(code):
    if code != langfiles.TEMPLATE_CODE and not i18n.valid(code):
        abort(404)
    fn = "mirrorsync-language-template.json" if code == langfiles.TEMPLATE_CODE else f"mirrorsync-{code}.json"
    return Response(langfiles.export(code), mimetype="application/json", headers={"Content-Disposition": f'attachment; filename="{fn}"'})


# ---------------------------------------------------------------- REST-API und MCP
LCODE = S(STR, "Sprachkürzel, z. B. nl oder pt-br")
DATE_PROP = S(STR, "Datum: auto (passend zur Sprache), dmy. (27.12.2026), dmy/ (27/12/2026), dmy- (27-12-2026), mdy/ (12/27/2026), iso (2026-12-27)",
              enum=[AUTO, *datefmt.DATES])
TIME_PROP = S(STR, "Uhrzeit: auto, 24 (17:30) oder 12 (5:30 PM)", enum=[AUTO, *datefmt.TIMES])


def _need_view():
    if not (g.access.has("system.settings") or g.access.has("system.languages")):
        apigui.need("system.languages")


@action("list_languages", "GET", "/languages", None, "Sprachen",
        "Sprachen mit Stand: Herkunft (shipped = mitgeliefert, custom = eigene Datei, shipped+custom = mitgeliefert mit eigenen Änderungen), "
        "translated, missing, percent. Dazu die Vorgabe für alle (defaults).", ro=True)
def a_languages(a):
    _need_view()
    return {"languages": langfiles.overview(), "defaults": defaults()}


@action("list_missing_texts", "GET", "/languages/{code}/missing", None, "Sprachen",
        "Texte der Oberfläche, die in einer Sprache noch fehlen (deutsches Original). limit höchstens 500, offset zum Blättern.",
        {"code": LCODE, "limit": S(INT), "offset": S(INT)}, ["code"], ro=True)
def a_missing(a):
    _need_view()
    if not i18n.valid(a["code"]):
        raise ApiError(404, _t("Unbekannte Sprache."))
    m = langfiles.missing(a["code"])
    lim, off = core._int(a.get("limit"), 100, 1, SHOW_MAX), core._int(a.get("offset"), 0, 0, 10 ** 6)
    return {"code": a["code"], "total": len(m), "offset": off, "texts": m[off:off + lim]}


@action("get_language_file", "GET", "/languages/{code}/file", None, "Sprachen",
        "Sprachdatei herunterladen (JSON: deutscher Text → Übersetzung, fehlende Texte mit leerem Wert). code = xx liefert eine leere "
        "Vorlage für eine neue Sprache.", {"code": LCODE}, ["code"], ro=True)
def a_lang_file(a):
    _need_view()
    code = a["code"]
    if code != langfiles.TEMPLATE_CODE and not i18n.valid(code):
        raise ApiError(404, _t("Unbekannte Sprache."))
    return json.loads(langfiles.export(code)) if a.get("_mcp") else _file(code)


@action("upload_language", "POST", "/languages", "system.languages", "Sprachen",
        "Sprachdatei übernehmen, für eine neue Sprache oder als Änderung an einer vorhandenen. REST: multipart 'file' oder JSON mit texts "
        "(deutscher Text → Übersetzung). Jeder Text wird geprüft: gleiche Platzhalter und gleiches HTML wie im Original, sonst steht er in "
        "rejected und wird nicht übernommen. merge=true behält eigene Texte, die nicht in der Datei stehen (sonst ersetzt die Datei sie).",
        {"code": LCODE, "name": S(STR, "Name der Sprache in dieser Sprache, z. B. Nederlands"), "texts": {"type": "object"}, "merge": S(BOOL)},
        files=True)
def a_upload_lang(a):
    _check_keys(a, ("code", "name", "texts", "merge"))
    up = a.get("_file")
    if up:
        blob = up[1]
    elif isinstance(a.get("texts"), dict):
        blob = json.dumps(a["texts"], ensure_ascii=False).encode("utf-8")
    else:
        raise ApiError(400, _t("Keine Datei."))
    try:
        p, st = upload(blob, a.get("code") or "", a.get("name") or "", _bool(a.get("merge", False)))
    except langfiles.LangError as e:
        raise ApiError(400, _err(e))
    return {"ok": True, "language": st, "rejected": [{"text": r["text"], "reason": _t(r["reason"])} for r in p["rejected"][:SHOW_MAX]],
            "rejected_total": len(p["rejected"]), "unknown": p["unknown"], "empty": p["empty"]}


@action("delete_language", "DELETE", "/languages/{code}", "system.languages", "Sprachen",
        "Eigene Sprachdatei entfernen. Bei einer mitgelieferten Sprache gelten danach wieder deren Texte.", {"code": LCODE}, ["code"])
def a_delete_lang(a):
    try:
        remove(a["code"])
    except langfiles.LangError as e:
        raise ApiError(400, _err(e))
    return {"ok": True, "deleted": a["code"]}


@action("set_language", "PUT", "/settings/language", "system.settings", "Einstellungen",
        "Vorgabe für alle, nur angegebene Felder: language (Standardsprache, auch für Benachrichtigungen), browser (Oberfläche in der Sprache "
        "des Browsers), date_format und time_format (Schreibweise in der Oberfläche; die API liefert Zeitpunkte unverändert).",
        {"language": S(STR), "browser": S(BOOL), "date_format": DATE_PROP, "time_format": TIME_PROP})
def a_set_language(a):
    _check_keys(a, ("language", "browser", "date_format", "time_format"))
    keys = ("language", "language_browser", "date_format", "time_format")
    before = {k: core.load_settings().get(k) for k in keys}
    err = save_defaults(dict(defaults(), **a))
    if err:
        raise ApiError(400, _t(err))
    ch = core.audit.diff(before, {k: core.load_settings().get(k) for k in keys}, "settings")
    if ch:
        core.audit_add("settings", "geändert", "Sprache", ch, detail="über MCP" if request.path.startswith("/mcp") else "über API")
    return {"ok": True, "message": _t("Gespeichert."), "defaults": defaults()}


# ---------------------------------------------------------------- Seite
def register(app, core_module):
    global core
    core = core_module
    core.SECTION_NAMES["language_settings"] = "Sprache"
    core.AUDIT_EP["language_settings"] = ["settings"]
    core.ENDPOINT_PERMS.update({"language_settings": "system.settings", "language_upload": "system.languages",
                                "language_delete": "system.languages", "language_file": "system.settings"})
    app.jinja_env.globals["DATE_CHOICES"] = datefmt.choices

    def page(**kw):
        code = request.args.get("missing", "")
        miss = langfiles.missing(code) if code and i18n.valid(code) else None
        return core.render_template("language_settings.html", d=defaults(), rows=langfiles.overview(), miss=miss, miss_code=code,
                                    miss_name=i18n._names.get(code, code), show_max=SHOW_MAX,
                                    **dict({"msg": session.pop("flash", None), "err": None, "res": None}, **kw))

    @app.route("/settings/language", methods=["GET", "POST"])
    def language_settings():
        if request.method == "GET":
            return page()
        f = request.form
        err = save_defaults({"language": f.get("language"), "browser": "browser" in f, "date_format": f.get("date_format"),
                             "time_format": f.get("time_format")})
        g.pop("date_style", None)
        g.pop("browser_lang", None)
        if g.get("user") and not g.get("api_key") and not g.get("central"):
            g.user_lang = core._account_lang(core.store.get(g.user) or {})
        return page(err=err) if err else page(msg="Gespeichert.")

    @app.post("/settings/language/upload")
    def language_upload():
        f = request.files.get("file")
        if not f or not f.filename:
            return page(err="Bitte eine Sprachdatei auswählen.")
        try:
            p, st = upload(f.read(langfiles.MAX_BYTES + 1), request.form.get("code", ""), request.form.get("name", ""), "merge" in request.form)
        except langfiles.LangError as e:
            return page(err=_err(e))
        return page(res=dict(p, status=st))

    @app.post("/settings/language/<code>/delete")
    def language_delete(code):
        try:
            name = remove(code)
        except langfiles.LangError as e:
            return page(err=_err(e))
        session["flash"] = i18n.t("Eigene Sprachdatei „{0}“ entfernt.", name)
        return core.redirect("/settings/language")

    @app.get("/settings/language/<code>.json")
    def language_file(code):
        return _file(code)
