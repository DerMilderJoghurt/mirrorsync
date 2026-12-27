"""Languages: nothing untranslated in the included languages, language files, names from data, date and time notation."""
import io
import json
import os
import re
import time
import zipfile

import pytest

import app as core
import datefmt
import i18n
import i18n_texts
import langfiles
import uirules
from conftest import BASE
from helpers import change, client, key, req, tool

SHIPPED = ("en", "es", "fr", "it")


@pytest.fixture(autouse=True)
def clean():
    def reset():
        for f in os.listdir(i18n.CUSTOM_DIR) if os.path.isdir(i18n.CUSTOM_DIR) else []:
            os.remove(os.path.join(i18n.CUSTOM_DIR, f))
        st = core.load_settings()
        for k in ("language", "language_browser", "date_format", "time_format"):
            st.pop(k, None)
        core.save_settings(dict(st, language="de"))
        i18n.default_lang = "de"
        i18n.load()
        core.app.jinja_env.cache.clear()
        core._names_cache["at"] = 0.0
    reset()
    yield
    reset()


def api(k, method, path, **kw):
    return req(client(), method, "/api/v1" + path, headers={"Authorization": "Bearer " + k}, **kw)


def upload(c, texts, code="nl", name="Nederlands", **form):
    blob = texts if isinstance(texts, bytes) else json.dumps({"_meta": {"code": code, "name": name}, **texts}).encode()
    return req(c, "POST", "/settings/language/upload", data=dict(form, file=(io.BytesIO(blob), "x.json")), content_type="multipart/form-data")


# ---------------------------------------------------------------- shipped languages
@pytest.mark.parametrize("code", SHIPPED)
def test_nothing_is_missing_in_a_shipped_language(code):
    """New text? Add it to app/i18n/en.json, es.json, fr.json and it.json (or to NEUTRAL in i18n_texts.py if it is the same in every language)."""
    cat = i18n._shipped[code]
    missing = {k: where for k, where in i18n_texts.all_texts().items() if k.strip() not in cat and k not in cat}
    assert not missing, f"{len(missing)} texts missing in {code}.json: " + "; ".join(f"{w}: {k[:80]!r}" for k, w in list(missing.items())[:20])


def test_the_collector_finds_texts():
    texts = i18n_texts.all_texts()
    assert len(texts) > 4500
    for t in ("Sprachdatei hochladen", "Bitte eine Sprachdatei auswählen.", "Einstellungen: Sprache", "vor {0} Tagen"):
        assert t in texts


def test_shipped_languages_have_the_same_texts():
    first = set(i18n._shipped["en"])
    assert {c for c in SHIPPED if set(i18n._shipped[c]) != first} == set()


@pytest.mark.parametrize("code", SHIPPED)
def test_shipped_translations_fit_the_original(code):
    bad = [(k[:80], i18n.check_text(k, v)) for k, v in i18n._shipped[code].items() if i18n.check_text(k, v)]
    assert not bad, bad[:10]


@pytest.mark.parametrize("lang", ("de",) + SHIPPED)
def test_every_template_compiles(lang):
    i18n.set_current(lang)
    try:
        for name in core.TEMPLATES:
            core.app.jinja_env.get_template(name)
    finally:
        i18n.set_current(None)


# ---------------------------------------------------------------- language files
def test_template_and_download():
    c = client("admin")
    tpl = json.loads(req(c, "GET", "/settings/language/xx.json").get_data(as_text=True))
    assert tpl.pop("_meta") == {"name": "", "code": ""} and len(tpl) == len(i18n._universe) and not any(tpl.values())
    upload(c, {"Sprache": "Taal"})
    d = json.loads(req(c, "GET", "/settings/language/nl.json").get_data(as_text=True))
    assert d["Sprache"] == "Taal" and d["Speichern"] == "" and d["_meta"]["name"] == "Nederlands"
    assert req(c, "GET", "/settings/language/zz.json").status_code == 404


def test_new_language_works_at_once_and_falls_back_to_english():
    c = client("admin")
    html = upload(c, {"Sprache": "Taal", "Unknown text": "x", "Speichern": ""}).get_data(as_text=True)
    assert "Nederlands" in html and "99" not in re.findall(r"Nederlands.*?</tr>", html, re.S)[0]
    core.store.update("admin", lang="nl")
    page = req(c, "GET", "/settings/language").get_data(as_text=True)
    assert "Taal" in page and "Check and apply" in page and "Prüfen und übernehmen" not in page
    assert i18n.translate("Speichern", "nl") == i18n._shipped["en"]["Speichern"]
    st = langfiles.status("nl")
    assert st["origin"] == "custom" and st["translated"] == 1 and st["missing"] == st["total"] - 1 and st["percent"] == 0


def test_own_texts_for_a_shipped_language_and_removal():
    c = client("admin")
    upload(c, {"Speichern": "Keep it", "Sprache": "Language"}, "en", "Ignored")
    assert i18n._custom["en"] == {"Speichern": "Keep it"} and i18n._names["en"] == "English"   # only what differs is stored
    assert langfiles.status("en")["origin"] == "shipped+custom"
    upload(c, {"Abbrechen": "Never mind"}, "en", merge="1")
    assert set(i18n._custom["en"]) == {"Speichern", "Abbrechen"}
    assert req(c, "POST", "/settings/language/en/delete").status_code == 302
    assert i18n.translate("Speichern", "en") == i18n._shipped["en"]["Speichern"] and not os.listdir(i18n.CUSTOM_DIR)


BAD = {
    "Sicherung {0} gelöscht.": ["Deleted.", "Deleted {1}.", "Deleted {0} {0}.", "Deleted {0.__class__}."],
    "Speichern": ["<script>alert(1)</script>", "<b>Save</b>", "Save{{ config }}", "Save{% raw %}", "Save{# x #}", "a\" onclick=\"x", "&lt;b&gt;",
                  "${alert(1)}", "`x`", "a\\u003c", "a\nb", "a\u2028b", "x" * 5000],
}


@pytest.mark.parametrize("text", [(k, v) for k, vs in BAD.items() for v in vs])
def test_a_translation_must_fit_the_original(text):
    k, v = text
    if k not in i18n._universe:
        pytest.fail(f"example text no longer exists: {k}")
    res = langfiles.parse(json.dumps({k: v, "Sprache": "Taal"}).encode(), "nl", "Nederlands")
    assert [r["text"] for r in res["rejected"]] == [k] and set(res["texts"]) == {"Sprache"}


def test_a_changed_link_or_tag_is_rejected():
    key_ = next(k for k in i18n._universe if '<a href="' in k and "{{" not in k)
    en = i18n._shipped["en"][key_]
    assert i18n.check_text(key_, en) is None
    assert i18n.check_text(key_, re.sub(r'href="[^"]*"', 'href="javascript:alert(1)"', en))
    assert i18n.check_text(key_, en.replace("<a ", '<a onmouseover="x()" '))


def test_a_file_placed_by_hand_is_checked_too():
    os.makedirs(i18n.CUSTOM_DIR, exist_ok=True)
    with open(os.path.join(i18n.CUSTOM_DIR, "nl.json"), "w") as f:
        json.dump({"_meta": {"name": "Nederlands"}, "Speichern": "{{ 7*7 }}", "Sprache": "Taal"}, f)
    i18n.load()
    assert i18n._custom["nl"] == {"Sprache": "Taal"}


@pytest.mark.parametrize("blob,code,name", [
    (b"no json", "nl", "X"), (b"[1]", "nl", "X"), (b"\xff\xfe", "nl", "X"), (b'{"Sprache": "Taal"}', "", "X"), (b'{"Sprache": "Taal"}', "../x", "X"),
    (b'{"Sprache": "Taal"}', "de", "X"), (b'{"Sprache": "Taal"}', "xx", "X"), (b'{"Sprache": "Taal"}', "nl", ""), (b'{"Sprache": "Taal"}', "nl", "<b>"),
    (b'{"Nope": "x"}', "nl", "X"), (b"[" * 100000, "nl", "X"), (b" " * (langfiles.MAX_BYTES + 1), "nl", "X")])
def test_unusable_files(blob, code, name):
    with pytest.raises(langfiles.LangError):
        langfiles.parse(blob, code, name)
    r = req(client("admin"), "POST", "/settings/language/upload", data={"file": (io.BytesIO(blob), "x.json"), "code": code, "name": name},
            content_type="multipart/form-data")
    assert r.status_code == 200 and not i18n._custom


def test_default_language_cannot_be_removed():
    c = client("admin")
    upload(c, {"Sprache": "Taal"})
    req(c, "POST", "/settings/language", data={"language": "nl", "date_format": "auto", "time_format": "auto"})
    assert i18n.default_lang == "nl"
    req(c, "POST", "/settings/language/nl/delete")
    assert "nl" in i18n._custom


def test_permissions():
    core.role_store.save(dict(core.role_store.load(), lang={"name": "Lang", "perms": ["system.languages"], "jobs": "all", "remotes": "all"}))
    core.store.update("bert", role="viewer")
    c = client("bert")
    assert req(c, "GET", "/settings/language").status_code == 403
    assert upload(c, {"Sprache": "Taal"}).status_code == 403 and req(c, "POST", "/settings/language/en/delete").status_code == 403
    core.store.update("bert", role="lang")
    c = client("bert")
    assert req(c, "GET", "/settings/language").status_code == 200 and req(c, "GET", "/settings/language/xx.json").status_code == 200
    assert upload(c, {"Sprache": "Taal"}).status_code == 200 and "nl" in i18n._custom
    assert req(c, "POST", "/settings/language", data={"language": "en"}).status_code == 403 and i18n.default_lang == "de"
    k = key("viewer", "V")
    assert api(k, "GET", "/languages").status_code == 403 and api(k, "POST", "/languages", json={}).status_code == 403


# ---------------------------------------------------------------- API and MCP
def test_api():
    k = key()
    r = api(k, "POST", "/languages", json={"code": "pt-br", "name": "Português", "texts": {"Sprache": "Idioma", "Speichern": "<b>x</b>"}}).get_json()
    assert r["ok"] and r["language"]["code"] == "pt-br" and r["rejected"][0]["text"] == "Speichern" and r["rejected"][0]["reason"]
    d = api(k, "GET", "/languages").get_json()
    assert {x["code"]: x["origin"] for x in d["languages"]} == {"de": "shipped", **{c: "shipped" for c in SHIPPED}, "pt-br": "custom"}
    m = api(k, "GET", "/languages/pt-br/missing?limit=2").get_json()
    assert len(m["texts"]) == 2 and m["total"] == len(i18n._universe) - 1
    assert api(k, "GET", "/languages/pt-br/file").get_json()["Sprache"] == "Idioma"
    r = api(k, "PUT", "/settings/language", json={"date_format": "iso", "time_format": "12", "browser": True}).get_json()
    assert r["defaults"] == {"language": "de", "browser": True, "date_format": "iso", "time_format": "12"}
    assert api(k, "PUT", "/settings/language", json={"date_format": "x"}).status_code == 400
    assert api(k, "DELETE", "/languages/pt-br").status_code == 200 and api(k, "DELETE", "/languages/pt-br").status_code == 400


def test_user_language_by_api():
    k = key()
    assert api(k, "PATCH", "/users/bert", json={"language": "browser", "date_format": "mdy/", "time_format": "12"}).status_code == 200
    u = core.store.get("bert")
    assert (u["lang"], u["date_format"], u["time_format"]) == ("browser", "mdy/", "12")
    assert api(k, "PATCH", "/users/bert", json={"language": "zz"}).status_code == 400
    assert api(k, "POST", "/users", json={"name": "carla", "password": "Carla-Password-1", "role": "viewer", "language": "zz"}).status_code == 400
    assert not core.store.find("carla")


def test_mcp_reads_languages():
    k = key()
    assert "list_languages" in {x["name"] for x in tool(k, "find_functions", query="Sprachen")[1]["functions"]}
    bad, d = tool(k, "read", function="list_languages", arguments={})
    assert not bad and "es" in json.dumps(d)
    assert change(k, "upload_language", code="nl", name="Nederlands", texts={"Sprache": "Taal"})[0] is False and "nl" in i18n._custom


# ---------------------------------------------------------------- names from data
def test_names_are_never_translated():
    jobs = core.load_jobs()
    jobs["aaaa0001"]["name"] = "Sicherung"
    core.save_jobs(jobs)
    core.store.save({**core.store.load(), "Benutzer": dict(core.store.get("bert"))})
    core._names_cache["at"] = 0.0
    c = client("admin")
    for page in ("/", "/schedules", "/job/aaaa0001", "/job/aaaa0001/log"):
        html = req(c, "GET", page).get_data(as_text=True)
        assert re.search(r">\s*Sicherung\s*<|Sicherung", html), page
    assert re.search(r">\s*Benutzer\s*<", req(c, "GET", "/users").get_data(as_text=True))
    assert i18n.translate("Sicherung Sicherung gelöscht.", "en") == i18n._shipped["en"]["Sicherung {0} gelöscht."].replace("{0}", "Sicherung")
    assert i18n.translate("Sicherung", "en") == i18n._shipped["en"]["Sicherung"]   # the interface text itself still is


# ---------------------------------------------------------------- which language
def lang_of(c, path="/login", **kw):
    return re.search(r'<html lang="([\w-]+)"', req(c, "GET", path, **kw).get_data(as_text=True)).group(1)


def test_login_page_remembers_the_choice():
    c = client()
    fr = {"Accept-Language": "fr-CH,fr;q=0.9"}
    assert lang_of(c, headers=fr) == "de"                      # default: language of the system
    assert lang_of(c, "/login?lang=it", headers=fr) == "it"
    assert "ms_lang=it" in "".join(str(x) for x in [c.get_cookie("ms_lang", domain="sync.example.com")] if x) or lang_of(c) == "it"
    with c.session_transaction(base_url=BASE) as s:
        s.clear()                                              # signed out: the cookie still knows
    assert lang_of(c) == "it"
    assert lang_of(client(), "/login?lang=zz") == "de"


def test_language_of_the_browser_and_of_the_account():
    core.save_settings(dict(core.load_settings(), language_browser=True))
    fr = {"Accept-Language": "fr-CH,fr;q=0.9"}
    assert lang_of(client(), headers=fr) == "fr" and lang_of(client(), headers={"Accept-Language": "nl"}) == "de"
    assert lang_of(client("bert"), "/account", headers=fr) == "fr"
    assert lang_of(client("admin"), "/account", headers=fr) == "en"   # own choice wins
    core.save_settings(dict(core.load_settings(), language_browser=False))
    core.store.update("bert", lang="browser")
    assert lang_of(client("bert"), "/account", headers=fr) == "fr"


def test_account_form():
    c = client("bert")
    assert req(c, "POST", "/account", data={"action": "language", "language": "es", "date_format": "iso", "time_format": "12"}).status_code in (200, 302)
    u = core.store.get("bert")
    assert (u["lang"], u["date_format"], u["time_format"]) == ("es", "iso", "12")


# ---------------------------------------------------------------- date and time
@pytest.mark.parametrize("style,full,short", [
    (("dmy.", "24"), "27.12.2026 17:05", "27.12. 17:05"), (("dmy/", "24"), "27/12/2026 17:05", "27/12 17:05"), (("dmy-", "24"), "27-12-2026 17:05", "27-12 17:05"),
    (("mdy/", "12"), "12/27/2026 5:05 PM", "12/27 5:05 PM"), (("iso", "24"), "2026-12-27 17:05", "12-27 17:05")])
def test_date_notation(style, full, short, monkeypatch):
    monkeypatch.setattr(datefmt, "resolver", lambda: style)
    for v in ("2026-12-27 17:05", "27.12.2026 17:05", "2026-12-27T17:05"):
        assert datefmt.full(v) == full and datefmt.short(v) == short
    for v in ("", "–", "noch nie", "2026-12"):
        assert datefmt.full(v) == v


def test_midnight_and_noon():
    s = ("iso", "12")
    assert [datefmt.clock(h, "00", style="12") for h in ("00", "11", "12", "23")] == ["12:00 AM", "11:00 AM", "12:00 PM", "11:00 PM"]
    assert datefmt.full("2026-12-27", s) == "2026-12-27"


def test_api_times_stay_unchanged():
    k = key()
    before = api(k, "GET", "/jobs").get_json()
    core.save_settings(dict(core.load_settings(), date_format="mdy/", time_format="12"))
    assert api(k, "GET", "/jobs").get_json() == before


# ---------------------------------------------------------------- backup
def test_language_files_are_part_of_the_backup():
    c, k = client("admin"), key()
    upload(c, {"Sprache": "Taal"})
    r = api(k, "POST", "/backup/export", json={"parts": ["files"]})
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.data)) as z:
        assert [n for n in z.namelist() if n.endswith("languages/nl.json")]
    req(c, "POST", "/settings/language/nl/delete")
    assert "nl" not in i18n._custom
    back = api(k, "POST", "/backup/import", data={"file": (io.BytesIO(r.data), "b.zip"), "mode": "merge", "confirm": "true"}, content_type="multipart/form-data")
    assert back.status_code == 200, back.get_data(as_text=True)
    assert i18n._custom["nl"] == {"Sprache": "Taal"}, "a restored language must work without a restart"


# ---------------------------------------------------------------- hostile files
@pytest.mark.parametrize("part", ["{{", "{%", "{#", "${", "<", "<a ", "{{ ", "&", "== ", '"', " "])
def test_a_hostile_text_is_checked_quickly(part):
    key_ = max(i18n._universe, key=len)
    room = 4 * len(key_) + 190
    start = time.perf_counter()
    for text in (part * (room // len(part)), "{{" + part * ((room - 4) // len(part)) + "}}"):
        i18n.check_text(key_, text)
    assert time.perf_counter() - start < 0.2


def test_an_unclosed_tag_does_not_block_the_templates():
    start = time.perf_counter()
    uirules.apply("index.html", "<a " + "{{}}" * 2000 + "{% x %}" * 2000 + "%" * 2000)
    assert time.perf_counter() - start < 2


@pytest.mark.parametrize("code", ["../../etc/x", "/etc/x", "nl/../../x", "nl\n", "..", ""])
def test_language_files_stay_in_their_folder(code):
    with pytest.raises(langfiles.LangError):
        langfiles._path(code)
