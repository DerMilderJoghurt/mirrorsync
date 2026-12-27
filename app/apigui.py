"""REST-API und MCP: alles, was die GUI kann (ab 1.21.0).

Schreibende Aktionen laufen ueber gui(): ein interner Aufruf derselben Seite wie in der GUI, mit der Identitaet und den
Rechten des API-Keys. Dadurch gelten genau dieselben Pruefungen (Rechte, Beschraenkung auf Aufgaben/Speicherorte,
keine Rechteausweitung, letzter Admin, nicht selbst aussperren, Zeitplan-/Pfadpruefungen) und dasselbe Audit-Log.
Lesende Aktionen liefern die Daten direkt, Geheimnisse (Passwoerter, Tokens, Apprise-URLs, Schluessel) nie –
sie koennen nur gesetzt werden (write-only)."""
import base64
import io
import json
import os
import re

from flask import Response, g, has_request_context, jsonify, request
from werkzeug.datastructures import MultiDict

import api
import dashboard as _dash
from api import ApiError, _schema, need

core = None
ACTIONS = []
ADMIN = "role:admin"      # Sicherung, Export und Import: wie in der GUI nur die Rolle Admin


# ---------------------------------------------------------------- interner GUI-Aufruf
def gui(method, path, form=None, js=None, files=None, client=None, headers=None):
    br = {"user": g.user, "role": g.role, "access": g.access, "lang": g.get("user_lang") or "",
          "key": g.get("api_key"), "owner": g.get("owner"), "out": {},
          "via": "MCP" if has_request_context() and request.path.startswith("/mcp") else "REST-API"}
    data = None
    if form is not None or files:
        data = MultiDict()
        for k, v in (form or {}).items():
            if v is None or v is False:
                continue
            for x in (v if isinstance(v, (list, tuple)) else [v]):
                data.add(k, "on" if x is True else str(x))
        for k, (fname, blob) in (files or {}).items():
            data.add(k, (io.BytesIO(blob), fname))
    saved = dict(g.__dict__)
    c = client or core.app.test_client()
    try:
        resp = c.open(path, method=method, data=data, json=js, headers=headers,
                      environ_base={"REMOTE_ADDR": core._client_ip(), "mirrorsync.bridge": br})
    finally:   # g gehoert zum gemeinsamen App-Kontext: Zustand der aeusseren Anfrage wiederherstellen
        g.__dict__.clear()
        g.__dict__.update(saved)
        if g.get("audit_snap"):   # schon vom inneren Aufruf protokolliert, nicht doppelt
            g.audit_snap = {c: json.loads(json.dumps(core.AUDIT_SNAP[c]())) for c in g.audit_snap}
    return {"status": resp.status_code, "out": br["out"], "resp": resp}


def _t(text):
    return core.i18n.translate(str(text)) if text else text


def done(r):
    """Ergebnis eines GUI-Aufrufs auswerten: Fehler -> ApiError, sonst Meldung (Text)."""
    out, st, resp = r["out"], r["status"], r["resp"]
    body = resp.get_json(silent=True) if resp.mimetype == "application/json" else None
    if out.get("denied") or st == 403 or "denied.html" in out.get("pages", []):
        perm = out.get("denied")
        raise ApiError(403, _t("Keine Berechtigung") + (f" ({perm})" if perm and perm != "scope" else ""))
    if st == 404:
        raise ApiError(404, _t("Nicht gefunden."))
    err = out.get("err")
    fa = out.get("flash_access")
    if not err and isinstance(fa, (list, tuple)) and fa and fa[0] == "err":
        err = fa[1]
    if not err and isinstance(body, dict) and body.get("ok") is False:
        err = body.get("error") or "Fehler"
    if err:
        raise ApiError(400, _t(err))
    if st >= 400:
        raise ApiError(st, _t((body or {}).get("error") or f"HTTP {st}"))
    msg = out.get("msg") or out.get("flash") or (fa[1] if isinstance(fa, (list, tuple)) and fa else "")
    return _t(msg) if msg else ""


def ok(r, **extra):
    msg = done(r)
    return dict({"ok": True, "message": msg}, **extra)


def action(tool, method, path, perm, tag, summary, props=None, required=None, ro=False, files=False):
    def deco(fn):
        ACTIONS.append(dict(tool=tool, method=method, path=path, perm=perm, tag=tag, summary=summary,
                            props=props or {}, required=required or [], ro=ro, fn=fn, files=files))
        return fn
    return deco


def need_any(perm):
    if perm == ADMIN:
        if g.role != "admin":
            raise ApiError(403, _t("Keine Berechtigung") + " (admin)")
    elif perm:
        need(perm)


def _bool(v):
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "ja", "on")


def _lines(v):
    if v is None:
        return ""
    return "\n".join(str(x) for x in v) if isinstance(v, (list, tuple)) else str(v)


def _check_keys(data, allowed):
    bad = [k for k in data if k not in allowed and not k.startswith("_")]
    if bad:
        raise ApiError(400, core.i18n.t("Unbekanntes Feld: {0}", bad[0]))


S = lambda t, d="", **kw: dict({"type": t, "description": d} if d else {"type": t}, **kw)
STR, BOOL, INT, NUM, ARR = "string", "boolean", "integer", "number", "array"
STRS = {"type": "array", "items": {"type": "string"}}


# ================================================================= Aufgaben (Ergaenzungen)
@action("test_job_notification", "POST", "/jobs/{job_id}/notify-test", "jobs.notify", "Aufgaben",
        "Testnachricht mit den gespeicherten Benachrichtigungen einer Aufgabe senden.",
        {"job_id": S(STR)}, ["job_id"])
def a_job_notify_test(a):
    jid = a["job_id"]
    j = api._job(jid)
    form = {k: j.get(k) for k in core.notify.JOB_FIELDS if k not in ("notify_telegram_token", "notify_apprise_urls")}
    form.update(name=j["name"], source=j["source"], dest=j["dest"])
    if j.get("msg_tpl_on"):
        form["msg_tpl_on"] = True
        for ev, t in (j.get("msg_tpl") or {}).items():
            for k in ("title", "body"):
                if t.get(k):
                    form[f"jtpl_{ev}_{k}"] = t[k]
    r = gui("POST", f"/job/{jid}/notify-test", form=form)
    body = r["resp"].get_json(silent=True)
    if not isinstance(body, dict):
        done(r)
        body = {}
    if r["status"] >= 400:
        done(r)
    res = {"ok": bool(body.get("ok")), "results": {k: (None if v is None else _t(v)) for k, v in (body.get("results") or {}).items()}}
    if body.get("error"):
        res["message"] = _t(body["error"])
    return res


# ================================================================= Zeitplaene und Ketten
@action("set_job_trigger", "POST", "/schedules/jobs/{job_id}", "jobs.edit", "Zeitpläne",
        "Startart einer Aufgabe ändern: time (schedule), after (after_job, when ok|always), live (mode, interval, full) oder manual.",
        {"job_id": S(STR), "trigger": S(STR, enum=["time", "after", "live", "manual"]), "schedule": S(STR, "Cron, z. B. 0 3 * * *"),
         "enabled": S(BOOL), "after_job": S(STR), "when": S(STR, enum=["ok", "always"]), "interval": S(INT, "Minuten"),
         "full": S(STR, "Nur bei mode=fast: voller Abgleich als Cron (0 3 * * *) oder Intervall (@every 6h, @every 90m)"),
         "mode": S(STR, "Live: mirror = jede Runde wie Spiegeln inkl. Löschen, fast = nur neue/geänderte Dateien", enum=["mirror", "fast"])}, ["job_id", "trigger"])
def a_set_trigger(a):
    jid = a.pop("job_id")
    api._job(jid)
    r = gui("POST", f"/schedules/job/{jid}", js=a)
    done(r)
    return api.public_job(jid, core.load_jobs()[jid])


@action("set_chains", "PUT", "/schedules/chains", "jobs.edit", "Zeitpläne",
        "Reihenfolge der Ketten setzen: chains=[{root, items:[{id, when ok|always, enabled}]}]. Nicht genannte Folgeaufgaben werden manuell.",
        {"chains": {"type": "array", "items": {"type": "object"}}}, ["chains"])
def a_set_chains(a):
    r = gui("POST", "/schedules/chains", js={"chains": a.get("chains") or []})
    done(r)
    body = r["resp"].get_json(silent=True) or {}
    return {"ok": True, "changed": body.get("changed", [])}


# ================================================================= Speicherorte
SECRET_OPT = re.compile(r"(pass|secret|token|credentials|sas_url|private|^key$|_key$|api_key|access_key)", re.I)


def _sensitive(typ):
    """Optionen, die nie ausgegeben werden: Passwoerter (IsPassword) und Schluessel/Tokens nach Namen."""
    prov = next((p for p in core.providers() if p["name"] == typ), {"options": []})
    return {o["Name"] for o in prov["options"] if o.get("IsPassword") or (o.get("Sensitive") and SECRET_OPT.search(o["Name"]))} \
        | {"token"}


def _is_secret(k, sec):
    return k in sec or bool(core.SECRET_OPT.search(k))


def _remote_view(name):
    conf = core.remote_config(name)
    if conf is None or not g.access.remote_ok(name):
        raise ApiError(404, core.i18n.t("Speicherort {0} nicht gefunden.", name))
    sec = _sensitive(conf.get("type"))
    q = core._pending.get(name)
    return {"name": name, "type": conf.get("type"),
            "options": {k: v for k, v in conf.items() if not _is_secret(k, sec) and k != "type"},
            "secrets_set": sorted(k for k in conf if conf[k] and _is_secret(k, sec)),
            "raw": core.remote_raw_view(name),
            "visible_to": core.remote_vis_map().get(name, "all"),
            "start_dir": core.remote_start(name),
            "tags": core.remote_tags(name), "note": core.remote_note(name),
            "pending_question": _question(q)}


VIS_PROP = {"description": "\"all\" (alle mit Recht) oder Liste aus user:<Name> und group:<Gruppen-ID>; Admins sehen immer alles"}
TAGS_PROP = {"description": "Tags als Liste oder kommagetrennter Text, z. B. [\"Familie\", \"Fotos\"]; Farben mit update_tag_colors"}
NOTE_PROP = {"type": "string", "description": "Notiz zum Speicherort (bis 2000 Zeichen, keine Passwörter), steht im Notfallblatt"}
START_PROP = {"type": "string", "description": "optionales Startverzeichnis ohne Speicherort-Namen, z. B. share oder volume1/daten; "
              "dort beginnen Durchsuchen und Datei-Browser. Leer = oberste Ebene. Ändert keine Aufgaben."}


def _tags_note(form, a):
    """Tags und Notiz eines Speicherorts (seit 1.62.0) ins Formular; fehlen sie, bleibt der bisherige Wert."""
    if a.get("tags") is not None:
        t = a["tags"]
        form["rtags"] = ", ".join(str(x) for x in t) if isinstance(t, list) else str(t)
    if a.get("note") is not None:
        form["rnote"] = str(a["note"])


def _vis_form(form, v):
    if v is None or v == "all":
        form["vis_mode"] = "all"
    elif isinstance(v, list):
        form["vis_mode"] = "some"
        form["vis"] = [str(x) for x in v]
    else:
        raise ApiError(400, _t("visible_to muss \"all\" oder eine Liste sein."))
    return form


def _question(q):
    if not q:
        return None
    o = q.get("Option") or {}
    return {"name": o.get("Name"), "help": o.get("Help"), "default": o.get("DefaultStr"),
            "examples": [e.get("Value") for e in (o.get("Examples") or [])], "required": o.get("Required"),
            "is_password": o.get("IsPassword")}


@action("get_remote", "GET", "/remotes/{name}", "remotes.view", "Speicherorte",
        "Ein Speicherort mit seinen Einstellungen (ohne Passwörter/Tokens) und einer offenen Rückfrage der Einrichtung.",
        {"name": S(STR)}, ["name"], ro=True)
def a_get_remote(a):
    need("remotes.view")
    return _remote_view(a["name"])


@action("list_remote_types", "GET", "/remote-types", "remotes.view", "Speicherorte",
        "Alle Speicherarten (rclone) mit ihren Optionen, für create_remote.", {"type": S(STR, "nur diese Art")}, ro=True)
def a_remote_types(a):
    need("remotes.view")
    out = []
    for p in core.providers():
        if a.get("type") and p["name"] != a["type"]:
            continue
        out.append({"name": p["name"], "label": _t(p["label"]), "oauth": p["oauth"],
                    "options": [{"name": o["Name"], "help": (o.get("Help") or "").split("\n")[0], "required": o.get("Required"),
                                 "secret": bool(o.get("IsPassword") or (o.get("Sensitive") and SECRET_OPT.search(o["Name"]))), "advanced": o.get("Advanced"),
                                 "default": o.get("DefaultStr"), "provider": o.get("Provider") or None} for o in p["options"]]
                    if a.get("type") else len(p["options"])})
    return out


def _remote_result(r, name):
    msg = done(r)
    res = {"ok": True, "message": msg, "name": name}
    q = core._pending.get(name)
    if q:
        res["pending_question"] = _question(q)
        res["message"] = _t("Die Einrichtung braucht noch eine Antwort, siehe pending_question (answer_remote).")
    return res


@action("create_remote", "POST", "/remotes", "remotes.create", "Speicherorte",
        "Speicherort anlegen. options = rclone-Optionen, z. B. {host, user, pass}. Passwörter werden verschleiert gespeichert.",
        {"name": S(STR), "type": S(STR, "z. B. smb, sftp, webdav, s3, drive"), "options": {"type": "object"}, "visible_to": VIS_PROP,
         "start_dir": START_PROP, "tags": TAGS_PROP, "note": NOTE_PROP},
        ["name", "type"])
def a_create_remote(a):
    _check_keys(a, ("name", "type", "options", "visible_to", "start_dir", "tags", "note"))
    form = _vis_form({"name": a.get("name", ""), "type": a.get("type", "")}, a.get("visible_to"))
    if a.get("start_dir") is not None:
        form["start_dir"] = str(a["start_dir"])
    _tags_note(form, a)
    for k, v in (a.get("options") or {}).items():
        form[f"opt_{k}"] = "true" if v is True else "false" if v is False else str(v)
    return _remote_result(gui("POST", "/remotes/new", form=form), a.get("name", ""))


@action("update_remote", "PATCH", "/remotes/{name}", "remotes.edit", "Speicherorte",
        "Optionen eines Speicherorts ändern (nur die angegebenen; Passwörter nur setzen) und/oder visible_to bzw. start_dir. Mit type "
        "wird das Protokoll gewechselt (z. B. smb → sftp): Der Speicherort wird mit dem neuen Typ neu eingerichtet, dafür "
        "alle nötigen options inklusive Passwort angeben. Schlägt das fehl, bleibt der alte Stand erhalten.",
        {"name": S(STR), "type": S(STR, "neues Protokoll (optional)"), "options": {"type": "object"}, "visible_to": VIS_PROP,
         "start_dir": START_PROP, "tags": TAGS_PROP, "note": NOTE_PROP,
         "new_name": S(STR, "umbenennen; Aufgaben, die den Speicherort verwenden, werden mit umgestellt"),
         "clear": {"type": "array", "items": {"type": "string"}, "description": "Optionen ganz entfernen (auch Passwörter), dann gilt der Standard"},
         "raw": S(STR, "alle Einträge als Text 'schluessel = wert' je Zeile (wie raw aus get_remote); ersetzt die Optionen komplett, •••••• behält ein gespeichertes Passwort")},
        ["name"])
def a_update_remote(a):
    _check_keys(a, ("name", "type", "options", "visible_to", "start_dir", "new_name", "clear", "raw", "tags", "note"))
    name = a["name"]
    _remote_view(name)
    form = {f"opt_{k}": ("true" if v is True else "false" if v is False else str(v)) for k, v in (a.get("options") or {}).items()}
    if a.get("type"):
        form["type"] = str(a["type"])
    if a.get("new_name"):
        form["name"] = str(a["new_name"]).strip()
    if a.get("clear"):
        if not isinstance(a["clear"], list):
            raise ApiError(400, _t("clear muss eine Liste sein."))
        form["clear_opt"] = [str(x) for x in a["clear"]]
        for k in a["clear"]:
            form.setdefault(f"opt_{k}", "")
    if a.get("start_dir") is not None:
        form["start_dir"] = str(a["start_dir"])
    _tags_note(form, a)
    if a.get("raw") is not None:
        form["raw_conf"] = str(a["raw"])
        form["raw_orig"] = core.remote_raw_view(name)
    _vis_form(form, a["visible_to"] if "visible_to" in a else core.remote_vis_map().get(name, "all"))
    new = form.get("name") or name
    res = _remote_result(gui("POST", f"/remotes/{name}/edit", form=form), new)
    if new != name:
        res["renamed_from"] = name
    return res


@action("duplicate_remote", "POST", "/remotes/{name}/duplicate", "remotes.create", "Speicherorte",
        "Speicherort unter neuem Namen kopieren, mit denselben Zugangsdaten (Passwort, Anmeldung) und „Sichtbar für“.",
        {"name": S(STR), "new_name": S(STR, "Name der Kopie (Buchstaben, Ziffern, - und _)")}, ["name", "new_name"])
def a_duplicate_remote(a):
    _check_keys(a, ("name", "new_name"))
    _remote_view(a["name"])
    msg = done(gui("POST", f"/remotes/{a['name']}/duplicate", form={"new_name": a.get("new_name", "")}))
    return {"ok": True, "message": msg, "name": a["new_name"].strip(), "remote": _remote_view(a["new_name"].strip())}


@action("duplicate_job", "POST", "/jobs/{job_id}/duplicate", "jobs.create", "Aufgaben",
        "Aufgabe kopieren (alle Einstellungen ohne Verlauf). Die Kopie ist ausgeschaltet, damit sie nicht doppelt läuft: "
        "anpassen und mit update_job enabled=true einschalten. Ohne name heißt sie „<Name> (Kopie)“.",
        {"job_id": S(STR), "name": S(STR, "Name der Kopie (optional)")}, ["job_id"])
def a_duplicate_job(a):
    _check_keys(a, ("job_id", "name"))
    r = gui("POST", f"/job/{a['job_id']}/duplicate", form={"name": a.get("name") or ""})
    msg = done(r)
    loc = r["resp"].headers.get("Location", "")
    nid = loc.rstrip("/").rsplit("/", 1)[-1]
    job = core.load_jobs().get(nid)
    if not job:
        raise ApiError(500, _t("Kopie wurde nicht angelegt."))
    return {"ok": True, "message": msg, "job": api.public_job(nid, job)}


@action("answer_remote", "POST", "/remotes/{name}/answer", "remotes.edit", "Speicherorte",
        "Offene Rückfrage der Einrichtung beantworten (z. B. OAuth-Token aus 'rclone authorize').",
        {"name": S(STR), "result": S(STR)}, ["name", "result"])
def a_answer_remote(a):
    name = a["name"]
    if not core._pending.get(name):
        raise ApiError(409, _t("Für diesen Speicherort ist keine Rückfrage offen."))
    return _remote_result(gui("POST", f"/remotes/{name}/wizard", form={"result": a.get("result", "")}), name)


@action("reauth_remote", "POST", "/remotes/{name}/auth", "remotes.edit", "Speicherorte",
        "Browser-Anmeldung (OAuth) neu starten; danach pending_question mit answer_remote beantworten.",
        {"name": S(STR)}, ["name"])
def a_reauth_remote(a):
    return _remote_result(gui("POST", f"/remotes/{a['name']}/auth", form={}), a["name"])


@action("probe_remote", "POST", "/remotes/probe", "remotes.test", "Speicherorte",
        "Verbindung mit Zugangsdaten testen, ohne etwas zu speichern (z. B. vor create_remote). type wie bei create_remote, "
        "options = Felder des Typs (Passwörter im Klartext). Mit name eines vorhandenen Speicherorts: dessen gespeicherte Werte "
        "gelten, options überschreiben sie nur für den Test.",
        {"type": S(STR), "options": {"type": "object", "additionalProperties": True}, "name": S(STR, "optional: vorhandener Speicherort")},
        ["type"])
def a_probe_remote(a):
    _check_keys(a, ("type", "options", "name"))
    existing = None
    if a.get("name"):
        _remote_view(a["name"])
        existing = core.remote_config(a["name"])
    if a["type"] not in {p["name"] for p in core.providers()}:
        raise ApiError(400, _t("Unbekannter Typ."))
    opts = a.get("options") or {}
    if not isinstance(opts, dict):
        raise ApiError(400, _t("options muss ein Objekt sein."))
    params = [f"{k}={v}" for k, v in opts.items() if str(v).strip() != "" and re.fullmatch(r"[A-Za-z0-9_]+", str(k))]
    ok_, out = core.probe_remote(a.get("name") or None, a["type"], params, existing)
    core.audit_add("remote", "Verbindung getestet (ungespeichert)", (a.get("name") or a["type"])[:80], detail="OK (API)" if ok_ else "fehlgeschlagen (API)")
    return {"ok": ok_, "message": out if ok_ else out, "saved": False}


@action("test_remote", "POST", "/remotes/{name}/test", "remotes.test", "Speicherorte",
        "Verbindung eines Speicherorts testen (listet die Ordner der obersten Ebene, bei SFTP und FTP das "
        "Stammverzeichnis /).", {"name": S(STR)}, ["name"])
def a_test_remote(a):
    r = gui("POST", f"/remotes/{a['name']}/test", form={})
    try:
        msg = done(r)
        return {"ok": True, "message": msg}
    except ApiError as e:
        if e.status == 400:
            return {"ok": False, "message": e.msg}
        raise


@action("delete_remote", "DELETE", "/remotes/{name}", "remotes.delete", "Speicherorte",
        "Speicherort löschen. Nicht umkehrbar.", {"name": S(STR)}, ["name"])
def a_delete_remote(a):
    name = a["name"]
    if core.remote_config(name) is None:
        raise ApiError(404, core.i18n.t("Speicherort {0} nicht gefunden.", name))
    return ok(gui("POST", f"/remotes/{name}/delete", form={}), deleted=name)


# ================================================================= Benachrichtigungen und Vorlagen
def _notify_view():
    s = core.load_settings()
    out = {k: s.get(k, d) for k, d in core.notify.DEFAULTS.items() if k not in core.notify.SECRET_FIELDS}
    for k in core.notify.SECRET_FIELDS:
        out[f"{k}_set"] = bool(s.get(k))
    out["apprise_urls_masked"] = [core.notify.mask_url(u) for u in core.notify.apprise_list(s.get("apprise_urls"))]
    for k, d in core.notify.LIST_DEFAULTS.items():
        out[k] = s.get(k, d)
    out["quiet_active"] = core.notify.quiet_now(s)
    out.update(_notify161(s))
    return out


NOTIFY161 = ("notify_dry", "notify_rules", "summary_enabled", "summary_from", "summary_to", "summary_errors_now", "summary_skip_empty",
             "report_mode", "report_parts")


def _notify161(s):
    dc = core.digest.cfg(s)
    return {"notify_dry": s.get("notify_dry", True) is not False, "notify_rules": core.notify.clean_rules(s.get("notify_rules") or []),
            "summary_enabled": bool(dc["summary_enabled"]), "summary_from": dc["summary_from"], "summary_to": dc["summary_to"],
            "summary_errors_now": bool(dc["summary_errors_now"]), "summary_skip_empty": bool(dc["summary_skip_empty"]),
            "report_mode": "since" if s.get("report_mode") == "since" else "period", "report_parts": core.report_parts(s)}


@action("get_notifications", "GET", "/settings/notifications", "notify.view", "Benachrichtigungen",
        "Standard-Benachrichtigungen (Webhook, E-Mail, Telegram, Apprise). Geheimnisse nur als *_set.", ro=True)
def a_get_notify(a):
    need("notify.view")
    return _notify_view()


@action("update_notifications", "PATCH", "/settings/notifications", "notify.edit", "Benachrichtigungen",
        "Benachrichtigungen ändern (nur angegebene Felder). when: always|fail|never. Geheimnisse (smtp_pass, telegram_token, "
        "apprise_urls, apprise_api_key) nur setzen; leerer Text löscht sie. Ruhezeiten: quiet_enabled, quiet_start/quiet_end (HH:MM), "
        "quiet_mode (errors = nur Fehler melden, none = gar nichts), quiet_days (Wochentage 0=Mo…6=So, leer = jeden Tag). "
        "Wochenbericht: report_enabled, report_time (HH:MM), report_days (0=Mo…6=So), report_period (Tage), "
        "report_channels (webhook, smtp, telegram, apprise), report_mode (period = feste Tage, since = alles seit dem letzten Bericht), "
        "report_parts (Inhalt: jobs, errors, checks, space, volume, events). when=rules: nur wenn eine Regel aus notify_rules passt "
        "(Liste {status any|ok|fail|stopped, dry any|no|yes, min_copied, min_deleted, min_errors, min_minutes, from, to, days}). "
        "notify_dry: auch bei Testläufen benachrichtigen. Morgen-Zusammenfassung: summary_enabled, summary_from/summary_to (HH:MM, "
        "Nacht), summary_errors_now (Fehler sofort melden), summary_skip_empty (ohne Nachtläufe nichts senden).",
        {"fields": {"type": "object"}}, ["fields"])
def a_update_notify(a):
    ch = a.get("fields") or {}
    if not isinstance(ch, dict):
        raise ApiError(400, _t("JSON-Objekt erwartet."))
    _check_keys(ch, list(core.notify.DEFAULTS) + list(core.notify.LIST_DEFAULTS) + list(NOTIFY161))
    return {"ok": True, "message": _save_notify(ch), "settings": _notify_view()}


def _save_notify(ch, test=None):
    s = core.load_settings()
    form = {}
    for k, d in core.notify.DEFAULTS.items():
        v = ch.get(k, s.get(k, d))
        if isinstance(d, bool):
            form[k] = _bool(v)
        elif k in core.notify.SECRET_FIELDS:
            if k in ch:
                if str(_lines(ch[k])).strip():
                    form[k] = _lines(ch[k])
                else:
                    form[k + "_clear"] = True
        else:
            form[k] = "" if v is None else str(v)
    for k, d in core.notify.LIST_DEFAULTS.items():   # Wochentage und Kanaele als Liste
        v = ch.get(k, s.get(k, d))
        if not isinstance(v, (list, tuple)):
            raise ApiError(400, core.i18n.t("{0}: Liste erwartet.", k))
        pre = {"quiet_days": "quiet_day_", "report_days": "report_day_", "report_channels": "report_ch_"}[k]
        for x in v:
            form[f"{pre}{x}"] = True
    cur = _notify161(s)
    for k in NOTIFY161:
        v = ch.get(k, cur[k])
        if k == "notify_rules":
            if not isinstance(v, list):
                raise ApiError(400, core.i18n.t("{0}: Liste erwartet.", k))
            form["notify_rules_json"] = json.dumps(v)
        elif k == "report_parts":
            if not isinstance(v, (list, tuple)):
                raise ApiError(400, core.i18n.t("{0}: Liste erwartet.", k))
            for x in v:
                form[f"report_part_{x}"] = True
        elif isinstance(cur[k], bool):
            form[k] = _bool(v)
        else:
            form[k] = "" if v is None else str(v)
    form["ext_present"] = "1"
    if test:
        form["test"] = test
    return done(gui("POST", "/settings", form=form))


@action("test_notification", "POST", "/settings/notifications/test", "notify.edit", "Benachrichtigungen",
        "Testnachricht über einen Kanal senden: webhook, smtp, telegram oder apprise.",
        {"channel": S(STR, enum=["webhook", "smtp", "telegram", "apprise"])}, ["channel"])
def a_test_notify(a):
    if a.get("channel") not in core.notify.CHANNELS:
        raise ApiError(400, _t("Unbekannter Kanal."))
    try:
        return {"ok": True, "message": _save_notify({}, test=a["channel"])}
    except ApiError as e:
        if e.status == 400:
            return {"ok": False, "message": e.msg}
        raise


# Kanal einrichten: kurze Feldnamen je Kanal -> Einstellungen
CHANNEL_FIELDS = {
    "webhook": {"url": "webhook_url", "method": "webhook_method", "body": "webhook_body"},
    "smtp": {"host": "smtp_host", "port": "smtp_port", "security": "smtp_security", "user": "smtp_user",
             "password": "smtp_pass", "from": "smtp_from", "to": "smtp_to"},
    "telegram": {"token": "telegram_token", "chat_id": "telegram_chat_id"},
    "apprise": {"mode": "apprise_mode", "urls": "apprise_urls", "api_url": "apprise_api_url", "api_key": "apprise_api_key",
                "tag": "apprise_tag"},
}
CHANNEL_PROPS = {
    "channel": S(STR, "webhook, smtp (E-Mail), telegram oder apprise", enum=["webhook", "smtp", "telegram", "apprise"]),
    "enabled": S(BOOL, "Kanal einschalten (Standard: true)"),
    "url": S(STR, "webhook: Adresse"), "method": S(STR, "webhook: POST oder PUT", enum=["POST", "PUT"]),
    "body": S(STR, "webhook: eigener Body (leer = Standard-JSON)"),
    "host": S(STR, "smtp: Server"), "port": S(INT, "smtp: Port, z. B. 587"),
    "security": S(STR, "smtp: starttls, ssl oder none", enum=["starttls", "ssl", "none"]),
    "user": S(STR, "smtp: Benutzer"), "password": S(STR, "smtp: Passwort (wird nur gesetzt, nie angezeigt)"),
    "from": S(STR, "smtp: Absender"), "to": S(STR, "smtp: Empfänger, mehrere mit Komma"),
    "token": S(STR, "telegram: Bot-Token (wird nur gesetzt, nie angezeigt)"), "chat_id": S(STR, "telegram: Chat-ID"),
    "mode": S(STR, "apprise: lib = URLs direkt senden, api = über einen Apprise-API-Server", enum=["lib", "api"]),
    "urls": dict(STRS, description="apprise: URLs (ersetzt die vorhandenen)"),
    "add_urls": dict(STRS, description="apprise: URLs zu den vorhandenen hinzufügen"),
    "api_url": S(STR, "apprise: Adresse des Apprise-API-Servers"), "api_key": S(STR, "apprise: Schlüssel/Konfiguration (wird nur gesetzt)"),
    "tag": S(STR, "apprise: Tag"),
    "test": S(BOOL, "danach gleich eine Testnachricht über diesen Kanal senden"),
}


@action("setup_notification_channel", "POST", "/settings/notifications/channels/{channel}", "notify.edit", "Benachrichtigungen",
        "Benachrichtigungs-Kanal anlegen bzw. einrichten (webhook, smtp, telegram, apprise) und einschalten. Nur die angegebenen "
        "Felder werden geändert. Mit test=true wird gleich eine Testnachricht gesendet. Wann benachrichtigt wird (when) steht in update_notifications.",
        CHANNEL_PROPS, ["channel"])
def a_setup_channel(a):
    ch = a.get("channel")
    if ch not in CHANNEL_FIELDS:
        raise ApiError(400, _t("Unbekannter Kanal."))
    allowed = set(CHANNEL_FIELDS[ch]) | {"channel", "enabled", "test"} | ({"add_urls"} if ch == "apprise" else set())
    _check_keys(a, allowed)
    fields = {f"{ch}_enabled": _bool(a.get("enabled", True))}
    for short, key in CHANNEL_FIELDS[ch].items():
        if short in a:
            fields[key] = a[short]
    if a.get("add_urls"):
        have = core.notify.apprise_list(_lines(fields.get("apprise_urls")) if "apprise_urls" in fields else core.load_settings().get("apprise_urls"))
        add = a["add_urls"] if isinstance(a["add_urls"], list) else [a["add_urls"]]
        fields["apprise_urls"] = have + [str(u).strip() for u in add if str(u).strip() and str(u).strip() not in have]
    test = None
    if _bool(a.get("test", False)):
        test = ch
    try:
        msg = _save_notify(fields, test=test)
    except ApiError as e:
        if test and e.status == 400:
            return {"ok": False, "message": e.msg, "settings": _notify_view()}
        raise
    return {"ok": True, "message": msg, "settings": _notify_view()}


@action("remove_notification_channel", "DELETE", "/settings/notifications/channels/{channel}", "notify.edit", "Benachrichtigungen",
        "Benachrichtigungs-Kanal ausschalten. forget=true löscht zusätzlich die gespeicherten Zugangsdaten und Adressen des Kanals.",
        {"channel": CHANNEL_PROPS["channel"], "forget": S(BOOL, "Zugangsdaten und Adressen löschen")}, ["channel"])
def a_remove_channel(a):
    ch = a.get("channel")
    if ch not in CHANNEL_FIELDS:
        raise ApiError(400, _t("Unbekannter Kanal."))
    fields = {f"{ch}_enabled": False}
    if _bool(a.get("forget", False)):
        for key in CHANNEL_FIELDS[ch].values():
            d = core.notify.DEFAULTS[key]
            fields[key] = "" if key in core.notify.SECRET_FIELDS else d
    return {"ok": True, "message": _save_notify(fields), "settings": _notify_view()}


def _templates_view():
    s = core.load_settings()
    d = core.msgtpl.editor_data(list(core.msgtpl.EVENTS), s.get("msg_templates"))
    return {"events": {ev: {"label": v["label"], "title": v["title"], "body": v["body"], "custom": v["custom"],
                            "default": v["default"], "variables": dict(v["vars"])} for ev, v in d.items()},
            "webhook_body": s.get("webhook_body", "")}


@action("get_templates", "GET", "/settings/templates", "notify.view", "Benachrichtigungen",
        "Vorlagen für Betreff und Text je Ereignis (mit Standard und Variablen) und eigener Webhook-Body.", ro=True)
def a_get_templates(a):
    need("notify.view")
    return _templates_view()


@action("update_templates", "PATCH", "/settings/templates", "notify.edit", "Benachrichtigungen",
        "Vorlagen ändern: events={run_fail: {title, body}, …}; null oder leerer Text = Standard. webhook_body optional.",
        {"events": {"type": "object"}, "webhook_body": S(STR)})
def a_update_templates(a):
    ev_in = a.get("events") or {}
    unknown = [e for e in ev_in if e not in core.msgtpl.EVENTS]
    if unknown:
        raise ApiError(400, core.i18n.t("Unbekanntes Ereignis: {0}", unknown[0]))
    s = core.load_settings()
    cur = s.get("msg_templates") or {}
    form = {k: (s.get(k, d) if isinstance(d, bool) else (s.get(k, d) or "")) for k, d in core.notify.DEFAULTS.items()
            if k not in core.notify.SECRET_FIELDS}
    form["tpl_present"] = "1"
    form["webhook_body"] = a["webhook_body"] if "webhook_body" in a else s.get("webhook_body", "")
    for ev in core.msgtpl.EVENTS:
        for k in ("title", "body"):
            if ev in ev_in:
                v = (ev_in[ev] or {}).get(k) if isinstance(ev_in[ev], dict) or ev_in[ev] is None else None
                if ev_in[ev] is not None and k not in (ev_in[ev] or {}):
                    v = (cur.get(ev) or {}).get(k)
            else:
                v = (cur.get(ev) or {}).get(k)
            form[f"tpl_{ev}_{k}"] = v or core.msgtpl.default(ev, k)
    msg = done(gui("POST", "/settings", form=form))
    return {"ok": True, "message": msg, "templates": _templates_view()}


# ================================================================= Vorschau der Ordnerstruktur
PREVIEW_PROPS = {
    "source": S(STR, "Quelle (überschreibt die gespeicherte)"), "dest": S(STR, "Ziel (überschreibt das gespeicherte)"),
    "selection": dict(STRS, description="nur diese Dateien/Ordner (relativ zur Quelle, Ordner mit / am Ende)"),
    "excludes": dict(STRS, description="Ausschlüsse"), "include_source_dir": S(BOOL, "Quellordner selbst mitkopieren"),
    "direction": S(STR, "mirror oder bisync", enum=["mirror", "bisync"]), "delete_excluded": S(BOOL, "Ausgeschlossenes im Ziel löschen"),
    "no_delete": S(BOOL, "im Ziel nichts löschen (wie die Option der Aufgabe)"),
    "compare": S(STR, "woran eine Änderung erkannt wird (überschreibt die gespeicherte Einstellung): standard, size, checksum oder tolerant",
                 enum=["standard", "size", "checksum", "tolerant"]),
    "compare_window": S(INT, "bei compare=tolerant: erlaubte Abweichung der Änderungszeit in Sekunden"),
    "tree": S(BOOL, "zusätzlich den Baum als JSON liefern (sonst nur Text und Zusammenfassung)"),
    "path": S(STR, "Ordner im Ziel wie im Datei-Browser öffnen (relativ zum Ziel, z. B. Fotos/2024): liefert entries mit "
                   "name, dir, status, size, modified und bei Ordnern counts; leer = oberste Ebene. Mit ../ geht es über "
                   "das Ziel hinaus bis zum Stammverzeichnis (echte Ordner, so wie sie jetzt sind, braucht remotes.browse)"),
    "only_changes": S(BOOL, "nur Einträge zeigen, die sich ändern (neu, aktualisiert, gelöscht, nach A)"),
    "result": S(BOOL, "Ergebnis-Ansicht: das Ziel so, wie es nach dem Lauf aussieht, Gelöschtes fehlt (gilt für text, entries und tree)"),
}


def _pv_split(dest):
    """'NAS:a/b' -> ('NAS:', ['a', 'b']); '/data/x' -> ('/', ['data', 'x'])."""
    dest = (dest or "").rstrip("/")
    if dest.startswith("/"):
        base, rest = "/", dest[1:]
    else:
        i = dest.find(":")
        base = dest[:i + 1] + ("/" if dest[i + 1:].startswith("/") else "")
        rest = dest[len(base):]
    return base, [x for x in rest.split("/") if x]


def _pv_resolve(dest, path):
    """Pfad relativ zum Ziel (auch mit ..) -> (base, absolute Teile, innerhalb des Ziels?)."""
    base, segs = _pv_split(dest)
    cur = list(segs)
    for part in (path or "").strip("/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not cur:
                raise ApiError(400, _t("Höher als das Stammverzeichnis geht es nicht."))
            cur.pop()
        else:
            cur.append(part)
    return base, cur, cur[:len(segs)] == segs


def _pv_outside(dest, base, cur):
    """Echter Ordner oberhalb/neben dem Ziel (nur lesen), der Weg zum Ziel ist markiert."""
    from urllib.parse import urlencode
    r = gui("GET", "/browse/list?" + urlencode({"path": base + "/".join(cur)}))
    d = r["resp"].get_json(silent=True) or {}
    _, segs = _pv_split(dest)
    if r["status"] == 200 and d.get("ok") is False and cur == segs[:len(cur)]:
        d = {"entries": []}   # Ordner auf dem Weg zum Ziel gibt es noch nicht, er wird beim Lauf angelegt
    elif r["status"] >= 400 or d.get("ok") is False:
        raise ApiError(r["status"] if r["status"] >= 400 else 400, _t(d.get("error") or "Fehler"))
    out = [{"name": e["name"], "dir": e["dir"], "status": "outside", "size": e.get("size"), "modified": e.get("mod") or None}
           for e in d.get("entries", [])]
    if cur == segs[:len(cur)] and len(cur) < len(segs):
        nxt = segs[len(cur)]
        hit = next((e for e in out if e["dir"] and e["name"] == nxt), None)
        if hit is None:
            hit = {"name": nxt, "dir": True, "status": "missing", "size": None, "modified": None}
            out.append(hit)
        hit["target"] = "dest" if len(cur) == len(segs) - 1 else "way"
    return out


def _pv_folder(root, path, only):
    """Einen Ordner des Vorschau-Baums wie im Datei-Browser auflisten."""
    node, parts = root, [x for x in (path or "").strip("/").split("/") if x]
    for i, part in enumerate(parts):
        nxt = next((k for k in node.get("ch", []) if k["d"] and k["n"] == part), None)
        if nxt is None:
            raise ApiError(404, _t("Ordner {0} gibt es in der Vorschau nicht.").replace("{0}", "/".join(parts[:i + 1])))
        node = nxt

    def changed(k):
        return k["s"] != "same" or (k["d"] and any(k["c"].get(x) for x in ("new", "update", "delete", "to_a")))
    out = []
    for k in node.get("ch", []):
        if only and not changed(k):
            continue
        e = {"name": k["n"], "dir": k["d"], "status": k["s"]}
        if k["d"]:
            e["counts"] = k["c"]
            e["size"] = sum(v for x, v in k["b"].items() if x != "delete")
        else:
            e["size"] = k.get("size", 0)
            e["modified"] = k.get("m") or None
        out.append(e)
    return "/".join(parts), out


def _preview(path, a):
    _check_keys(a, set(PREVIEW_PROPS) | {"job_id"})
    a = dict(a)
    folder, only = a.pop("path", None), _bool(a.pop("only_changes", False))
    res = _bool(a.pop("result", False))
    form = None
    if "source" in a or "dest" in a:
        if "job_id" in a:
            saved = core.load_jobs().get(a["job_id"]) or {}
            base = {k: saved.get(k) for k in core.PREVIEW_KEYS}
        else:
            base = {}
        base.update({k: a[k] for k in core.PREVIEW_KEYS if k in a})
        form = {"source": base.get("source") or "", "dest": base.get("dest") or "",
                "selection": _lines(base.get("selection")), "excludes": _lines(base.get("excludes")),
                "include_source_dir": _bool(base.get("include_source_dir") or False),
                "direction": base.get("direction") or "mirror", "delete_excluded": _bool(base.get("delete_excluded") or False),
                "no_delete": _bool(base.get("no_delete") or False)}
    if "compare" in a or "compare_window" in a:
        if a.get("compare") is not None and a.get("compare") not in core.COMPARE_MODES:
            raise ApiError(400, _t("compare: nur {0}.").replace("{0}", ", ".join(core.COMPARE_MODES)))
        form = dict(form or {}, compare=a.get("compare") or "", compare_window=str(a.get("compare_window") or ""))
    r = gui("POST", path, form=form or {})
    body = r["resp"].get_json(silent=True) or {}
    if r["status"] in (400, 404) and body.get("error"):
        raise ApiError(r["status"], _t(body["error"]))
    done(r)
    out = {k: body.get(k) for k in ("source", "dest", "mode", "dest_missing", "selection", "summary", "truncated")}
    tree = core.preview.result_tree(body["tree"]) if res else body["tree"]
    out["view"] = "result" if res else "changes"
    out["text"] = core.preview.as_text(tree)
    out["legend"] = _t("+ neu, ~ wird aktualisiert, - wird gelöscht, < kommt nach Seite A (Zwei-Wege)")
    if folder is not None and ".." in (folder or "").replace("\\", "/").split("/"):
        base, cur, inside = _pv_resolve(body.get("dest"), folder)
        if inside:
            folder = "/".join(cur[len(_pv_split(body.get("dest"))[1]):])
        else:
            out["path"], out["outside"] = base + "/".join(cur), True
            out["entries"] = _pv_outside(body.get("dest"), base, cur)
            folder = None
            only = False
    if folder is not None or only:
        out["path"], out["entries"] = _pv_folder(tree, folder, only)
    if _bool(a.get("tree", False)):
        out["tree"] = tree
    return dict(out, ok=True)


@action("preview_job", "POST", "/jobs/{job_id}/preview", "jobs.preview", "Aufgaben",
        "Vorschau: wie die Ordnerstruktur im Ziel nach dem nächsten Lauf aussieht, mit denselben Filtern wie der echte Lauf. "
        "Ändert nichts. Liefert summary (Dateien neu/aktualisiert/gelöscht/gleich) und text (Baum, + neu, ~ aktualisiert, "
        "- gelöscht, < nach Seite A). Mit path einen Ordner wie im Datei-Browser öffnen (entries), mit only_changes nur "
        "Änderungen, mit result das Ergebnis ohne Gelöschtes. Optional Felder überschreiben (z. B. anderes Ziel ausprobieren).",
        dict({"job_id": S(STR)}, **PREVIEW_PROPS), ["job_id"], ro=True)
def a_preview_job(a):
    return _preview(f"/job/{a['job_id']}/preview", a)


@action("preview_paths", "POST", "/jobs/preview", "jobs.preview", "Aufgaben",
        "Vorschau ohne gespeicherte Aufgabe: Ordnerstruktur im Ziel, wenn source nach dest gespiegelt würde "
        "(optional selection, excludes, include_source_dir, direction, delete_excluded). Mit path einen Ordner wie im "
        "Datei-Browser öffnen, mit result das Ergebnis ohne Gelöschtes. Ändert nichts.",
        PREVIEW_PROPS, ["source", "dest"], ro=True)
def a_preview_paths(a):
    return _preview("/job/preview", a)


# ================================================================= Allgemeine Einstellungen
LOG_KEYS = ("log_keep_runs", "log_keep_days", "audit_keep_days")
SEC_KEYS = ("lock_attempts", "lock_minutes", "fail_notify", "fail_notify_minutes", "trust_proxy", "geoip_auto", "geoip_days", "geoip_mode", "geoip_time", "geoip_dow", "public_url", "require_2fa_mode",
            "frame_ancestors", "pw_min_len", "pw_min_upper", "pw_min_lower", "pw_min_digit", "pw_min_special")


@action("get_settings", "GET", "/settings/general", "system.settings", "Einstellungen",
        "Allgemeine Einstellungen: Logs, Sperre nach Fehlversuchen, Reverse-Proxy, öffentliche Adresse, Sprache, GeoIP, Tempo des Dateimanagers (files.speed).", ro=True)
def a_get_general(a):
    need("system.settings")
    s = core.load_settings()
    return {"logs": {k: s.get(k) for k in LOG_KEYS}, "security": {k: s.get(k) for k in SEC_KEYS},
            "language": s.get("language") or core.i18n.default_lang, "language_defaults": core.langpage.defaults(),
            "languages": [{"code": c, "name": n} for c, n in core.i18n.languages()],
            "geoip": core.geoip.status(), "update": core.update_status(),
            "files": _files_cfg(s), "runs": _runs_cfg(s)}


def _files_cfg(s):
    return {"speed": core.speed_of(s, "files_speed"), "thumbs": s.get("thumbs", True) is not False,
            "thumbs_max_mb": float(s.get("thumbs_max_mb") or 20), "share_enabled": s.get("share_enabled", True) is not False,
            "share_max_days": int(s.get("share_max_days") or 30)}


def _numtxt(v):
    """Zahl fuer ein Formularfeld: 20.0 -> "20", 2.5 -> "2.5"; anderes unveraendert (das Formular prueft)."""
    return ("%g" % v) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def _runs_cfg(s):
    return {"max_parallel": int(s.get("max_parallel") or 0), "ical_days": core.ical_days(s)}


@action("get_update", "GET", "/update", None, "System",
        "Prüfung auf eine neuere MirrorSync-Version: installierte (current) und neueste Version (latest), "
        "update_available, Link zum Release (url), Zeitpunkt der letzten Prüfung, enabled.", ro=True)
def a_get_update(a):
    return core.update_status()


@action("check_update", "POST", "/update/check", None, "System",
        "Jetzt bei GitHub nach einer neueren Version fragen und das Ergebnis zurückgeben (wie „Jetzt prüfen“ in den "
        "Einstellungen, ändert keine Einstellungen). Ist die Benachrichtigung bei neuen Versionen eingeschaltet, wird "
        "sie für eine neue Version einmal verschickt. Recht system.settings oder system.update.")
def a_check_update(a):
    if not (g.access.has("system.settings") or g.access.has("system.update")):
        raise ApiError(403, _t("Keine Berechtigung") + " (system.settings / system.update)")
    r = gui("POST", "/settings/updates", form={"section": "update", "check_only": "1"})
    return dict(core.update_status(), message=done(r))


@action("get_self_update", "GET", "/update/self", "system.update", "System",
        "Selbst-Update über den Docker-Socket: available (Socket eingebunden und Docker erreichbar), container, image, "
        "compose_project, pinned (fester Versions-Tag), local_only (lokal gebautes Image, kein Update möglich), auto, time, "
        "jobs_running und state (letzter Stand: pulling, running, ok, failed, error, current mit log).", ro=True)
def a_get_self_update(a):
    need("system.update")
    return core.selfupdate_status()


@action("self_update", "POST", "/update/apply", "system.update", "System",
        "MirrorSync jetzt selbst aktualisieren: Image neu holen und, wenn es neuer ist, den Container mit identischen "
        "Einstellungen neu anlegen (Rollback, wenn die neue Version nicht startet). Braucht den eingebundenen Docker-Socket. "
        "Nicht möglich, solange Aufgaben laufen. Läuft im Hintergrund; den Stand liefert get_self_update. "
        "Die Verbindung zu MirrorSync bricht während des Neustarts etwa eine Minute ab.")
def a_self_update(a):
    need("system.update")
    st, text = core.run_selfupdate(g.user)
    if st != "started":
        raise ApiError(409 if st == "busy" else 400, _t(text))
    return {"ok": True, "status": st, "message": _t(text)}


@action("update_files_settings", "PATCH", "/settings/files", "system.settings", "Einstellungen",
        "Dateimanager: speed = Tempo beim Kopieren und Verschieben (gentle = 2 Dateien gleichzeitig, normal = 4 "
        "(rclone-Standard), fast = 8 und schnelles Auflisten, max = 16 und schnelles Auflisten), thumbs = Bildvorschau, "
        "thumbs_max_mb = größte Bilddatei für die Vorschau, share_enabled = Freigabelinks erlauben (aus sperrt alle Links), "
        "share_max_days = längste Gültigkeit eines Freigabelinks. Nur angegebene Felder werden geändert.",
        {"speed": S(STR, "gentle, normal, fast oder max", enum=["gentle", "normal", "fast", "max"]), "thumbs": S(BOOL),
         "thumbs_max_mb": S(NUM), "share_enabled": S(BOOL), "share_max_days": S(INT, "1 bis 365")})
def a_update_files_settings(a):
    _check_keys(a, ("speed", "thumbs", "thumbs_max_mb", "share_enabled", "share_max_days"))
    cur = _files_cfg(core.load_settings())
    speed = a.get("speed", cur["speed"])
    if speed not in core.SPEEDS:
        raise ApiError(400, _t("Unbekanntes Tempo."))
    form = {"section": "files", "files_speed": speed, "thumbs": _bool(a.get("thumbs", cur["thumbs"])),
            "thumbs_max_mb": _numtxt(a.get("thumbs_max_mb", cur["thumbs_max_mb"])),
            "share_enabled": _bool(a.get("share_enabled", cur["share_enabled"])), "share_max_days": str(a.get("share_max_days", cur["share_max_days"]))}
    msg = done(gui("POST", "/settings/general", form=form))
    return {"ok": True, "message": msg, "files": _files_cfg(core.load_settings())}


@action("update_run_settings", "PATCH", "/settings/runs", "system.settings", "Einstellungen",
        "Läufe und Kalender: max_parallel = höchstens gleichzeitig laufende Aufgaben (0 = unbegrenzt, weitere warten in "
        "der Warteschlange nach Priorität), ical_days = wie viele Tage der Kalender-Export vorausberechnet (1 bis 90).",
        {"max_parallel": S(INT, "0 bis 100"), "ical_days": S(INT, "1 bis 90")})
def a_update_run_settings(a):
    _check_keys(a, ("max_parallel", "ical_days"))
    cur = _runs_cfg(core.load_settings())
    msg = done(gui("POST", "/settings/general", form={"section": "runs", "max_parallel": str(a.get("max_parallel", cur["max_parallel"])),
                                                      "ical_days": str(a.get("ical_days", cur["ical_days"]))}))
    return {"ok": True, "message": msg, "runs": _runs_cfg(core.load_settings())}


@action("update_update_settings", "PATCH", "/settings/update", "system.settings", "Einstellungen",
        "Automatische Prüfung auf neue Versionen ein- oder ausschalten (update_check) und den Abstand in Minuten "
        "festlegen (update_interval, 5–43200, Standard 60). Selbst-Update: selfupdate_auto (einmal am Tag automatisch "
        "aktualisieren, braucht den Docker-Socket) ab selfupdate_time (HH:MM) an den Wochentagen selfupdate_days (Liste 0 = Montag bis 6 = Sonntag, Standard alle), selfupdate_prune (altes Image nach dem Update löschen, Standard an). update_notify: Benachrichtigung schicken, "
        "wenn eine neue Version verfügbar ist (je Version einmal), update_notify_channels: Kanäle (webhook, smtp, "
        "telegram, apprise; leer = alle eingeschalteten). Nicht angegebene Felder bleiben unverändert.",
        {"update_check": S(BOOL), "update_interval": S(INT), "selfupdate_auto": S(BOOL), "selfupdate_time": S(STR, "HH:MM"),
         "selfupdate_prune": S(BOOL), "selfupdate_days": dict(type="array", items={"type": "integer"}),
         "update_notify": S(BOOL), "update_notify_channels": dict(STRS, description="webhook, smtp, telegram, apprise")})
def a_update_update_settings(a):
    _check_keys(a, ("update_check", "update_interval", "selfupdate_auto", "selfupdate_time", "selfupdate_prune", "selfupdate_days",
                    "update_notify", "update_notify_channels"))
    chans = ([x.strip() for x in _lines(a["update_notify_channels"]).replace(",", "\n").split("\n") if x.strip()]
             if "update_notify_channels" in a else None)
    if chans is not None:
        bad = [c for c in chans if c not in core.notify.CHANNELS]
        if bad:
            raise ApiError(400, _t("Unbekannter Kanal.") + " " + ", ".join(bad))
    if "selfupdate_auto" in a or "selfupdate_time" in a or "selfupdate_prune" in a or "selfupdate_days" in a:
        s = core.load_settings()
        form = {"section": "selfupdate", "selfupdate_time": str(a.get("selfupdate_time", s.get("selfupdate_time") or "04:00"))}
        days = a.get("selfupdate_days", core.selfupdate_days(s))
        if not isinstance(days, list) or any(not isinstance(d, int) or isinstance(d, bool) or d not in range(7) for d in days):
            raise ApiError(400, "selfupdate_days: Liste mit 0 (Montag) bis 6 (Sonntag).")
        for d in days:
            form[f"selfupdate_day_{d}"] = "on"
        if _bool(a["selfupdate_auto"]) if "selfupdate_auto" in a else s.get("selfupdate_auto"):
            form["selfupdate_auto"] = "on"
        if _bool(a["selfupdate_prune"]) if "selfupdate_prune" in a else s.get("selfupdate_prune", True):
            form["selfupdate_prune"] = "on"
        done(gui("POST", "/settings/general", form=form))
        if not ({"update_check", "update_interval", "update_notify", "update_notify_channels"} & set(a)):
            s = core.load_settings()
            return {"ok": True, "message": _t("Gespeichert."), "update": core.update_status(),
                    "selfupdate": {"auto": bool(s.get("selfupdate_auto")), "time": s.get("selfupdate_time") or "04:00",
                                   "prune": bool(s.get("selfupdate_prune", True)), "days": core.selfupdate_days(s)}}
    cur = core.update_status()
    form = {"section": "update", "update_interval_unit": "min",
            "update_interval_value": str(a.get("update_interval", cur["interval_minutes"]))}
    if _bool(a["update_check"]) if "update_check" in a else cur["enabled"]:
        form["update_check"] = "on"
    if _bool(a["update_notify"]) if "update_notify" in a else cur["notify"]:
        form["update_notify"] = "on"
    for c in (chans if chans is not None else cur["notify_channels"]):
        form[f"update_ch_{c}"] = "on"
    msg = done(gui("POST", "/settings/general", form=form))
    s = core.load_settings()
    return {"ok": True, "message": msg, "update": core.update_status(),
            "selfupdate": {"auto": bool(s.get("selfupdate_auto")), "time": s.get("selfupdate_time") or "04:00",
                           "prune": bool(s.get("selfupdate_prune", True)), "days": core.selfupdate_days(s)}}


@action("get_dashboard", "GET", "/dashboard", None, "Dashboard",
        "Dashboard des angemeldeten Benutzers bzw. API-Keys. tabs: Tabs in Reihenfolge, je {id, name, tiles}. Jede Kachel "
        "{id, title, source, view, filters, w, h} (w = Breite 1–12 Spalten, h = Höhe 1–24 Zeilen zu 40 px). data: Inhalt der "
        "Kacheln nach Tab-ID und Kachel-ID in der gewählten Darstellung (number: numbers, list: cols und rows, bar: bars, "
        "ampel: overall, counts und lights); tab = nur diesen Tab berechnen. catalog: Bausteine (Datenquellen mit erlaubten "
        "Darstellungen und Filtern, Darstellungen, Vorlagen). Datenquellen ohne passendes Recht fehlen.",
        {"tab": S(STR, "ID eines Tabs; leer = alle Tabs")}, ro=True)
def a_get_dashboard(a):
    tabs = core.dashboard_tabs()
    want = a.get("tab") or ""
    if want and want not in [t["id"] for t in tabs]:
        raise ApiError(404, _t("Unbekannter Tab: {0}").replace("{0}", want))
    out_tabs, data = [], {}
    for t in tabs:
        titles = core._dash_titles(t["tiles"])
        out_tabs.append(dict(t, tiles=[dict(x, display_title=titles[x["id"]]) for x in t["tiles"]]))
        if not want or want == t["id"]:
            data[t["id"]] = core.dashboard_data(t["tiles"])
    return {"tabs": out_tabs, "data": data, "catalog": core.dash.catalog(g.access.has, _t)}


_TILE = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Vorlage (z. B. running, stats, failed, last_runs) oder eigene ID; leer = neue Kachel"},
    "title": {"type": "string"}, "source": {"type": "string", "enum": sorted(_dash.SOURCES)},
    "view": {"type": "string", "enum": sorted(_dash.VIEWS)}, "filters": {"type": "object"},
    "w": {"type": "integer", "minimum": 1, "maximum": 12}, "h": {"type": "integer", "minimum": 1, "maximum": 24}}}
_TAB = {"type": "object", "properties": {"id": {"type": "string"}, "name": {"type": "string"},
                                         "tiles": {"type": "array", "items": _TILE}}}


@action("update_dashboard", "PUT", "/dashboard", None, "Dashboard",
        "Dashboard festlegen (wie „Anpassen“ in der GUI). Entweder tabs = alle Tabs in Reihenfolge, je {id (leer = neuer "
        "Tab), name, tiles}; nicht genannte Tabs werden gelöscht. Oder tab (ID) + tiles = nur die Kacheln dieses Tabs; tiles "
        "ohne tab = erster Tab. Jede Kachel ist eine Vorlage (nur die id, z. B. \"running\") oder aus Bausteinen gebaut: "
        "{title, source, view, filters, w, h}. source: overview, running, jobs, runs, next_runs, logins, audit, storage, "
        "system. view: number, spark, list, bar, stacked, pie, gauge, line, heatmap, timeline, ampel (welche passen, steht in get_dashboard unter catalog). filters je nach Quelle: "
        "jobs (Liste von Aufgaben-IDs), job_status, run_status, run_kind (real, dry), login_result (ok, fail), audit_cat, "
        "period (1d, 7d, 30d, 90d, 365d), metric (count, bytes, duration, copied, deleted, errors; für line und spark), limit (1–50). Kleinere Kacheln rücken automatisch in freie Lücken. reset=true stellt den "
        "Standard wieder her (ein Tab). Gilt für den angemeldeten Benutzer bzw. API-Key.",
        {"tabs": dict(type="array", items=_TAB), "tab": S(STR), "tiles": dict(type="array", items=_TILE), "reset": S(BOOL)})
def a_update_dashboard(a):
    _check_keys(a, ("tabs", "tab", "tiles", "reset"))
    if _bool(a.get("reset", False)):
        body = {"reset": True}
    elif "tabs" in a:
        body = {"tabs": a["tabs"]}
    else:
        body = {"tab": a.get("tab") or "", "tiles": a.get("tiles")}
    r = gui("POST", "/dashboard/layout", js=body)
    res = r["resp"].get_json(silent=True) or {}
    if r["status"] != 200 or not res.get("ok"):
        raise ApiError(r["status"] if r["status"] >= 400 else 400, res.get("error") or _t("Fehler"))
    return {"ok": True, "message": res.get("message"), "tabs": res.get("tabs")}


@action("list_old_images", "GET", "/system/images", "system.update", "System",
        "Alte MirrorSync-Images auf dem Docker-Host, die kein Container mehr verwendet (id, tags, version, size in Bytes, "
        "created) und ihre Gesamtgröße (total). Braucht den eingebundenen Docker-Socket.", ro=True)
def a_list_old_images(a):
    need("system.update")
    ok, why = core.selfupdate.available()
    if not ok:
        raise ApiError(409, _t("Der Docker-Socket ist nicht eingebunden."))
    imgs = core.selfupdate.old_images()
    return {"images": imgs, "total": sum(i["size"] for i in imgs)}


@action("prune_images", "POST", "/system/images/prune", "system.update", "System",
        "Alle alten MirrorSync-Images löschen, die kein Container mehr verwendet (wie „Alte Images entfernen“). "
        "Liefert removed (Versionen), failed (mit Fehler) und freed (Bytes). Braucht den eingebundenen Docker-Socket.")
def a_prune_images(a):
    need("system.update")
    ok, why = core.selfupdate.available()
    if not ok:
        raise ApiError(409, _t("Der Docker-Socket ist nicht eingebunden."))
    res = core.selfupdate.prune_images()
    core.audit_add("system", "Alte Images entfernt", ", ".join(res["removed"]) or "–", user=g.user,
                   detail=f"{round(res['freed'] / 1048576)} MB")
    return dict(res, ok=True)


@action("get_restart", "GET", "/system/restart", "system.restart", "System",
        "Neustart des MirrorSync-Containers: method (docker = über den Docker-Socket, exit = Prozess beendet sich und "
        "Docker startet ihn über restart: unless-stopped/always neu), policy (Neustart-Regel, nur mit Socket), Zeitplan "
        "(auto, time, days 0 = Montag bis 6 = Sonntag), last (letzter Neustart) und jobs_running.", ro=True)
def a_get_restart(a):
    need("system.restart")
    return core.restart_status()


@action("restart_container", "POST", "/system/restart", "system.restart", "System",
        "MirrorSync jetzt neu starten (Container). Laufen Aufgaben, wird abgelehnt, außer force=true (dann werden sie "
        "abgebrochen). Die Verbindung zu MirrorSync bricht für einige Sekunden ab. Ohne Docker-Socket klappt das nur, wenn "
        "der Container restart: unless-stopped oder always hat.", {"force": S(BOOL)})
def a_restart_container(a):
    need("system.restart")
    _check_keys(a, ("force",))
    ok, text = core.do_restart(g.user, force=_bool(a.get("force", False)))
    if not ok:
        raise ApiError(409, _t(text))
    return {"ok": True, "message": _t(text)}


@action("update_restart_settings", "PATCH", "/settings/restart", "system.settings", "Einstellungen",
        "Neustart nach Zeitplan: restart_auto (an/aus), restart_time (HH:MM), restart_days (Liste 0 = Montag bis "
        "6 = Sonntag). Laufen Aufgaben, wartet der Neustart, bis sie fertig sind. Nicht angegebene Felder bleiben unverändert.",
        {"restart_auto": S(BOOL), "restart_time": S(STR, "HH:MM"), "restart_days": dict(type="array", items={"type": "integer"})})
def a_update_restart_settings(a):
    _check_keys(a, ("restart_auto", "restart_time", "restart_days"))
    s = core.load_settings()
    days = a.get("restart_days", s.get("restart_days") or [])
    if not isinstance(days, list) or any(not isinstance(d, int) or d not in range(7) for d in days):
        raise ApiError(400, _t("Wochentage als Zahlen 0 (Montag) bis 6 (Sonntag)."))
    form = {"section": "restart", "restart_time": str(a.get("restart_time", s.get("restart_time") or "04:30"))}
    if _bool(a["restart_auto"]) if "restart_auto" in a else s.get("restart_auto"):
        form["restart_auto"] = "on"
    for d in days:
        form[f"restart_day_{d}"] = "on"
    msg = done(gui("POST", "/settings/general", form=form))
    st = core.restart_status()
    return {"ok": True, "message": msg, "restart": {k: st[k] for k in ("auto", "time", "days")}}


@action("purge_logs", "POST", "/logs/purge", "system.settings", "Einstellungen",
        "Einmalig alle Läufe samt Log löschen, die vor einem Datum gestartet sind (before: JJJJ-MM-TT). "
        "Laufende Aufgaben bleiben unberührt. dry_run=true zählt nur (runs, jobs), ohne zu löschen.",
        {"before": S(STR), "dry_run": S(BOOL)}, ["before"])
def a_purge_logs(a):
    _check_keys(a, ("before", "dry_run"))
    ts = core.keep_from_ts(str(a.get("before") or ""))
    if not ts:
        raise ApiError(400, _t("Datum bitte als JJJJ-MM-TT angeben."))
    if a.get("dry_run") is not None and _bool(a["dry_run"]):
        n, nj = core.purge_logs_before(ts, dry=True)
        return {"ok": True, "dry_run": True, "before": a["before"], "runs": n, "jobs": nj}
    n, nj = core.purge_logs_before(ts, dry=True)
    msg = done(gui("POST", "/settings/general", form={"section": "purge", "purge_before": a["before"], "purge_action": "delete"}))
    return {"ok": True, "dry_run": False, "before": a["before"], "runs": n, "jobs": nj, "message": msg}


@action("update_log_settings", "PATCH", "/settings/logs", "system.settings", "Einstellungen",
        "Aufbewahrung: log_keep_runs (0–1000), log_keep_days und audit_keep_days (0–3650); 0 = unbegrenzt.",
        {k: S(INT) for k in LOG_KEYS})
def a_update_logs(a):
    _check_keys(a, LOG_KEYS)
    s = core.load_settings()
    return ok(gui("POST", "/settings/general", form={k: a.get(k, s.get(k)) for k in LOG_KEYS}))


@action("update_security_settings", "PATCH", "/settings/security", "system.settings", "Einstellungen",
        "Sperre nach Fehlversuchen (lock_attempts, lock_minutes), Meldung (fail_notify off|lock|every, fail_notify_minutes), "
        "require_2fa_mode (2FA erzwingen: off = nur pro Benutzer, new = neue Benutzer bekommen require_2fa, all = für alle Benutzer), "
        "trust_proxy, geoip_auto, geoip_mode (interval = alle geoip_days Tage: 1, 7, 14, 30, 60, 90; schedule = zu geoip_time HH:MM an den "
        "Wochentagen geoip_dow, z. B. \"mon,thu\"), public_url, frame_ancestors (Adressen, die MirrorSync in einem iframe zeigen dürfen, "
        "z. B. \"https://ha.example.de:8123\", mehrere mit Leerzeichen; leer = nur MirrorSync selbst). Kennwortrichtlinie: pw_min_len (Mindestlänge 8 bis 128), "
        "pw_min_upper, pw_min_lower, pw_min_digit, pw_min_special (Mindestanzahl Groß-, Kleinbuchstaben, Zahlen, Sonderzeichen, 0 bis 32).",
        {"lock_attempts": S(INT), "lock_minutes": S(INT), "fail_notify": S(STR, enum=["off", "lock", "every"]),
         "fail_notify_minutes": S(INT), "trust_proxy": S(BOOL), "geoip_auto": S(BOOL),
         "geoip_days": S(INT, enum=[1, 7, 14, 30, 60, 90]), "geoip_mode": S(STR, enum=["interval", "schedule"]),
         "geoip_time": S(STR, "HH:MM"), "geoip_dow": S(STR, "mon,tue,wed,thu,fri,sat,sun (kommagetrennt)"), "public_url": S(STR),
         "require_2fa_mode": S(STR, enum=["off", "new", "all"]), "frame_ancestors": S(STR), "pw_min_len": S(INT), "pw_min_upper": S(INT),
         "pw_min_lower": S(INT), "pw_min_digit": S(INT), "pw_min_special": S(INT)})
def a_update_security(a):
    _check_keys(a, SEC_KEYS)
    s = core.load_settings()
    form = {"section": "security"}
    for k in SEC_KEYS:
        v = a.get(k, s.get(k))
        form[k] = _bool(v) if k in ("trust_proxy", "geoip_auto") else ("" if v is None else str(v))
    if "require_2fa_mode" in a and a["require_2fa_mode"] not in ("off", "new", "all"):
        raise ApiError(400, "require_2fa_mode: erlaubt sind off, new oder all.")
    if "geoip_days" in a and str(a["geoip_days"]) not in {str(d) for d in core.geoip.INTERVALS}:
        raise ApiError(400, "geoip_days: erlaubt sind 1, 7, 14, 30, 60 oder 90.")
    return ok(gui("POST", "/settings/general", form=form))


@action("update_geoip", "POST", "/settings/geoip/update", "system.settings", "Einstellungen",
        "Länder-Datenbank (GeoIP) jetzt herunterladen.")
def a_geoip(a):
    s = core.load_settings()
    form = {"section": "security", "geoip_now": True}
    for k in SEC_KEYS:
        form[k] = _bool(s.get(k)) if k in ("trust_proxy", "geoip_auto") else (s.get(k) or "")
    return ok(gui("POST", "/settings/general", form=form), geoip=core.geoip.status())


@action("get_bandwidth", "GET", "/settings/bandwidth", "system.settings", "Einstellungen",
        "Standard-Bandbreite: up/down immer in MB/s gespeichert (leer = unbegrenzt) und Zeitfenster rules=[{days:[0-6], start, end, up, down}]. "
        "unit ist die Anzeige-Einheit der GUI (MB/s oder Mbit/s, 1 MB/s = 8 Mbit/s).", ro=True)
def a_get_bw(a):
    need("system.settings")
    s = core.load_settings()
    cfg = s.get("bw") or core.bwlimit.EMPTY
    unit = s.get("bw_unit") or "MB/s"
    return {"bw": cfg, "unit": unit, "description": _t(core.bwlimit.describe(cfg, unit)), "off": bool(s.get("bw_off"))}


@action("set_bandwidth", "PUT", "/settings/bandwidth", "system.settings", "Einstellungen",
        "Standard-Bandbreite setzen (gilt ab dem nächsten Lauf). Werte in bw sind in der Einheit input_unit "
        "(Standard MB/s, oder Mbit/s, wird umgerechnet). unit ändert die Anzeige-Einheit der GUI. Fehlt bw, bleiben die Grenzen. "
        "off=true setzt alle Limits vorübergehend aus (auch eigene Limits der Aufgaben), off=false schaltet sie wieder ein.",
        {"bw": {"type": "object"}, "input_unit": S(STR, enum=["MB/s", "Mbit/s"]), "unit": S(STR, enum=["MB/s", "Mbit/s"]), "off": S(BOOL)})
def a_set_bw(a):
    _check_keys(a, ("bw", "input_unit", "unit", "off"))
    if "off" in a and "bw" not in a and "unit" not in a:
        core.set_bw_off(_bool(a["off"]))
        core.audit_add("settings", "Bandbreiten-Limit " + ("ausgesetzt" if _bool(a["off"]) else "eingeschaltet"), "Bandbreite", detail="über API")
        return dict(a_get_bw({}), ok=True)
    s = core.load_settings()
    units = core.bwlimit.UNITS
    for k in ("unit", "input_unit"):
        if a.get(k) is not None and a[k] not in units:
            raise ApiError(400, core.i18n.t("{0}: erlaubt sind MB/s oder Mbit/s.", k))
    if "bw" not in a and "unit" not in a:
        raise ApiError(400, "bw oder unit angeben.")
    cfg = a["bw"] if "bw" in a else (s.get("bw") or core.bwlimit.EMPTY)
    if not isinstance(cfg, dict):
        raise ApiError(400, "bw muss ein Objekt sein.")
    if "bw" in a and a.get("input_unit") == "Mbit/s":
        cfg = core.bwlimit.convert(cfg, 1 / 8)
    form = {"section": "bw", "bw_json": json.dumps(cfg), "bw_unit": a.get("unit") or s.get("bw_unit") or "MB/s"}
    if "off" in a:
        form["bw_off_field"] = "1"
        if _bool(a["off"]):
            form["bw_off"] = "1"
    r = ok(gui("POST", "/settings/general", form=form))
    s = core.load_settings()
    r.update(bw=s.get("bw"), unit=s.get("bw_unit") or "MB/s", off=bool(s.get("bw_off")))
    return r


# ================================================================= Zugriff nach IP und Land
ACCESS_KEYS = ("allow", "countries", "country_mode", "auto_exempt_lan", "notify", "auto_attempts", "auto_minutes", "auto_window")


def _access_view():
    cfg = core.guard.load()
    ip = core._client_ip()
    blocks = []
    for e in cfg.get("block", []):
        n, last = core.guard.hits.get(e["net"], (0, ""))
        b = dict(e, hits=n, last_hit=last, active=bool(core.ipguard.active_block(e)))
        host = core.ipguard.parse_host(e.get("net", ""))
        if host:
            b["resolved"] = sorted(str(x) for x in core.ipguard.resolve(host)[0])
        blocks.append(b)
    hosts = {}
    for x in cfg.get("allow", []):
        host = core.ipguard.parse_host(x)
        if host:
            hosts[host] = sorted(str(i) for i in core.ipguard.resolve(host)[0])
    return {"rules": {k: cfg.get(k) for k in ACCESS_KEYS}, "blocks": blocks, "allow_resolved": hosts, "your_ip": ip,
            "your_country": core.geoip.locate(ip).get("iso", ""), "disabled_by_env": core.IPGUARD_OFF}


@action("get_access_rules", "GET", "/settings/access", "system.access", "Zugriff",
        "Zugriffsregeln: Erlaubt-Liste, Länderregel, automatische Sperre und gesperrte Adressen.", ro=True)
def a_get_access(a):
    need("system.access")
    return _access_view()


@action("update_access_rules", "PATCH", "/settings/access", "system.access", "Zugriff",
        "Zugriffsregeln ändern (nur angegebene Felder): allow (Liste aus IPs, Netzen oder Hostnamen wie buero.example.de), countries (z. B. [DE, AT]), country_mode off|allow|block, "
        "auto_exempt_lan, notify, auto_attempts, auto_minutes, auto_window. Wer sich selbst aussperren würde, bekommt einen Fehler.",
        {"allow": STRS, "countries": STRS, "country_mode": S(STR, enum=["off", "allow", "block"]), "auto_exempt_lan": S(BOOL),
         "notify": S(BOOL), "auto_attempts": S(INT), "auto_minutes": S(INT), "auto_window": S(INT)})
def a_update_access(a):
    _check_keys(a, ACCESS_KEYS)
    cfg = core.guard.load()
    v = {k: a.get(k, cfg.get(k)) for k in ACCESS_KEYS}
    form = {"allow": _lines(v["allow"] or []), "countries": ",".join(v["countries"] or []) if isinstance(v["countries"], list)
            else (v["countries"] or ""), "country_mode": v["country_mode"] or "off",
            "auto_exempt_lan": _bool(v["auto_exempt_lan"]), "notify": _bool(v["notify"])}
    for k in ("auto_attempts", "auto_minutes", "auto_window"):
        form[k] = "" if v[k] is None else v[k]
    return ok(gui("POST", "/settings/access", form=form), rules=_access_view()["rules"])


@action("block_ip", "POST", "/settings/access/blocks", "system.access", "Zugriff",
        "IP-Adresse, Netz oder Hostname sperren (minutes 0 = dauerhaft). Hostnamen werden bei jeder Anfrage per DNS aufgelöst (5 Minuten Cache). Die eigene Adresse lässt sich nicht sperren.",
        {"net": S(STR, "z. B. 203.0.113.7, 203.0.113.0/24 oder facebook.com"), "minutes": S(INT), "note": S(STR)}, ["net"])
def a_block(a):
    return ok(gui("POST", "/settings/access/block", form={"net": a.get("net", ""), "minutes": a.get("minutes", 0),
                                                          "note": a.get("note", ""), "back": "/settings/access"}))


@action("unblock_ip", "DELETE", "/settings/access/blocks", "system.access", "Zugriff",
        "Sperre einer IP-Adresse, eines Netzes oder Hostnamens aufheben.", {"net": S(STR)}, ["net"])
def a_unblock(a):
    if not any(e["net"] == a.get("net") for e in core.guard.load().get("block", [])):
        raise ApiError(404, _t("Nicht gefunden."))
    return ok(gui("POST", "/settings/access/unblock", form={"net": a.get("net", "")}))


# ================================================================= Benutzer
def _user_view(name, u):
    return {"name": name, "role": u.get("role"), "disabled": bool(u.get("disabled")), "disabled_by": u.get("disabled_by", ""),
            "lock_from": u.get("lock_from", ""), "lock_until": u.get("lock_until", ""),
            "auto_lock_until": u.get("auto_lock_until", ""), "inactive_reason": core.users.inactive_reason(u) or "",
            "totp": bool(u.get("totp_enabled")), "require_2fa": bool(u.get("require_2fa")),
            "must_2fa": core.must_2fa(u), "totp_setup_pending": core.needs_2fa(u), "backup_codes_left": len(u.get("backup_codes") or []),
            "passkeys": [{k: p.get(k) for k in ("name", "created", "last_used", "count") if k in p} for p in u.get("passkeys") or []],
            "fail_count": u.get("fail_count", 0), "last_login": u.get("last_login", ""), "last_ip": u.get("last_ip", ""),
            "last_country": u.get("last_country", ""), "created": u.get("created", ""), "language": u.get("lang", ""), "date_format": u.get("date_format", ""), "time_format": u.get("time_format", ""),
            "sidebar": "mini" if u.get("sidebar") == "mini" else "full",
            "groups": core.roles.groups_of(core.load_groups(), name)}


def _user(name):
    real = core.store.find(name) or name
    u = core.store.get(real)
    if not u:
        raise ApiError(404, core.i18n.t("Benutzer {0} nicht gefunden.", name))
    return real, u


@action("get_user", "GET", "/users/{name}", "users.view", "Benutzer",
        "Ein Benutzer mit Rolle, Sperren, 2FA, Passkeys und letzter Anmeldung (ohne Geheimnisse).", {"name": S(STR)}, ["name"], ro=True)
def a_get_user(a):
    need("users.view")
    return _user_view(*_user(a["name"]))


USER_KEYS = ("name", "password", "role", "disabled", "lock_from", "lock_until", "unlock", "reset_2fa", "reset_passkeys", "require_2fa", "groups", "sidebar",
             "language", "date_format", "time_format")
USER_PROPS = {"password": S(STR, "nach der Kennwortrichtlinie (get_settings → security, pw_min_*)"), "role": S(STR, "Rollen-ID, siehe list_roles"), "disabled": S(BOOL),
              "lock_from": S(STR, "JJJJ-MM-TTTHH:MM, leer = keine"), "lock_until": S(STR, "JJJJ-MM-TTTHH:MM, leer = keine"),
              "unlock": S(BOOL, "automatische Sperre aufheben"), "reset_2fa": S(BOOL, "2FA zurücksetzen"),
              "require_2fa": S(BOOL, "2FA erzwingen: der Benutzer muss nach der Anmeldung zuerst 2FA einrichten und kann sie nicht selbst ausschalten. "
                                     "Beim Anlegen ohne Angabe gilt die globale Einstellung (require_2fa_mode)"),
              "reset_passkeys": S(BOOL, "alle Passkeys entfernen"),
              "groups": dict(STRS, description="Gruppen-IDs (ersetzt die Mitgliedschaften; braucht groups.manage)"),
              "sidebar": {"type": "string", "enum": ["full", "mini"], "description": "Seitenleiste der Oberfläche: full = ausgeklappt, mini = eingeklappt (nur Symbole)"},
              "language": S(STR, "Sprache der Oberfläche für diesen Benutzer: Kürzel wie en, browser (wie im Browser) oder leer (Vorgabe für alle)"),
              "date_format": S(STR, "Datum für diesen Benutzer: dmy., dmy/, dmy-, mdy/, iso oder leer (Vorgabe für alle)"),
              "time_format": S(STR, "Uhrzeit für diesen Benutzer: 24, 12 oder leer (Vorgabe für alle)")}


def _user_form(u, a):
    lf = a.get("lock_from", u.get("lock_from", "")) or ""
    lu = a.get("lock_until", u.get("lock_until", "")) or ""
    form = {"role": a.get("role", u.get("role")), "active": "0" if _bool(a.get("disabled", u.get("disabled", False))) else "1",
            "lock": bool(lf or lu), "lock_from": lf, "lock_until": lu}
    if a.get("password"):
        form.update(password=a["password"], password2=a["password"])
    for k in ("unlock", "reset_2fa", "reset_passkeys"):
        form[k] = _bool(a.get(k, False))
    if "require_2fa" in a:
        form.update(r2fa_form="1", require_2fa=_bool(a["require_2fa"]))
    if "groups" in a:
        need("groups.manage")
        grs = core.load_groups()
        gl = a["groups"] if isinstance(a["groups"], list) else None
        if gl is None or any(x not in grs for x in gl):
            raise ApiError(400, core.i18n.t("Unbekannte Gruppe: {0}", next((x for x in gl or [] if x not in grs), str(a["groups"]))))
        forbidden = [x for x in grs if not core.group_within(grs[x]) and ((x in gl) != (x in core.roles.groups_of(grs, a.get("name") or u.get("_name", ""))))]
        if forbidden:
            raise ApiError(403, core.i18n.t("Gruppe {0} hat Rechte, die du selbst nicht hast.", forbidden[0]))
        form.update(grp_form="1", grp=list(gl))
    return form


@action("create_user", "POST", "/users", "users.manage", "Benutzer", "Benutzer anlegen.",
        dict({"name": S(STR)}, **{k: v for k, v in USER_PROPS.items() if k in ("password", "role", "disabled", "lock_from", "lock_until", "require_2fa", "language", "date_format", "time_format")}),
        ["name", "password", "role"])
def a_create_user(a):
    _check_keys(a, USER_KEYS)
    form = _user_form({}, a)
    form["name"] = a.get("name", "")
    form.setdefault("password", a.get("password", ""))
    form.setdefault("password2", a.get("password", ""))
    own = {k: a[k] for k in ("language", "date_format", "time_format") if k in a}
    err = core.langpage.save_account(None, own)
    if err:
        raise ApiError(400, _t(err))
    msg = done(gui("POST", "/users/new", form=form))
    core.langpage.save_account(core.store.find(a["name"]) or a["name"], own)
    return {"ok": True, "message": msg, "user": _user_view(*_user(a["name"]))}


@action("update_user", "PATCH", "/users/{name}", "users.manage", "Benutzer",
        "Benutzer ändern: Rolle, Passwort, deaktivieren, Sperrzeitraum, Sperre aufheben, 2FA oder Passkeys zurücksetzen, "
        "Seitenleiste ein- oder ausklappen (sidebar), Sprache und Schreibweise von Datum und Uhrzeit. "
        "Der letzte Admin bleibt immer erhalten.", dict({"name": S(STR)}, **USER_PROPS), ["name"])
def a_update_user(a):
    _check_keys(a, USER_KEYS)
    name, u = _user(a.pop("name"))
    side = a.pop("sidebar", None)
    if side is not None and side not in ("full", "mini"):
        raise ApiError(400, core.i18n.t("Ungültiger Wert für die Seitenleiste (mini oder full)."))
    own = {k: a.pop(k) for k in ("language", "date_format", "time_format") if k in a}
    if own:
        err = core.langpage.save_account(name, own)
        if err:
            raise ApiError(400, _t(err))
        core.audit_add("user", "geändert", name, core.audit.diff(u, core.store.get(name), "user"), detail="über MCP" if request.path.startswith("/mcp") else "über API")
    a["name"] = name
    msg = done(gui("POST", f"/users/{name}/edit", form=_user_form(u, a))) if len(a) > 1 or (side is None and not own) else ""
    if side is not None and ("mini" if u.get("sidebar") == "mini" else "full") != side:
        core.store.update(name, sidebar="mini" if side == "mini" else "")
        txt = {"mini": "eingeklappt", "full": "ausgeklappt"}
        core.audit_add("user", "geändert", name, detail="über MCP" if request.path.startswith("/mcp") else "über API",
                       changes=core.audit.diff({"sidebar": txt["full" if side == "mini" else "mini"]}, {"sidebar": txt[side]}, "user"))
        msg = msg or core.i18n.t("Seitenleiste gespeichert.")
    return {"ok": True, "message": msg, "user": _user_view(*_user(name))}


@action("unlock_user", "POST", "/users/{name}/unlock", "users.manage", "Benutzer",
        "Gesperrten oder deaktivierten Benutzer wieder freischalten.", {"name": S(STR)}, ["name"])
def a_unlock_user(a):
    name, _ = _user(a["name"])
    return ok(gui("POST", f"/users/{name}/unlock", form={}), user=_user_view(*_user(name)))


@action("delete_user", "DELETE", "/users/{name}", "users.manage", "Benutzer",
        "Benutzer löschen. Der letzte Admin kann nicht gelöscht werden.", {"name": S(STR)}, ["name"])
def a_delete_user(a):
    name, _ = _user(a["name"])
    return ok(gui("POST", f"/users/{name}/delete", form={}), deleted=name)


# ================================================================= Anmeldeverlauf
@action("login_history", "GET", "/login-history", "users.view", "Benutzer",
        "Anmeldeverlauf (neueste zuerst). filter: all|ok|fail|new (unbestätigte Fehlversuche), user, limit.",
        {"filter": S(STR, enum=["all", "ok", "fail", "new"]), "user": S(STR), "limit": S(INT)}, ro=True)
def a_login_history(a):
    need("users.view")
    flt, who = a.get("filter") or "all", (a.get("user") or "").strip()
    e = core.login_log.load()
    if flt == "ok":
        e = [x for x in e if x.get("ok")]
    elif flt == "fail":
        e = [x for x in e if not x.get("ok")]
    elif flt == "new":
        e = [x for x in e if not x.get("ok") and not x.get("ack")]
    if who:
        e = [x for x in e if x.get("user") == who]
    lim = max(1, min(int(a.get("limit") or 200), 1000))
    return {"total": len(e), "unacknowledged": core.login_log.unacked(), "entries": e[:lim]}


def _log_action(a, act):
    ids = a.get("ids") or []
    form = {"action": act, "id": list(ids), "all": "1" if _bool(a.get("all", False)) else ""}
    if act == "delete":
        form["only_failed"] = "1" if _bool(a.get("only_failed", True)) else "0"
    return ok(gui("POST", "/users/log/action", form=form), unacknowledged=core.login_log.unacked())


@action("ack_login_failures", "POST", "/login-history/ack", "users.manage", "Benutzer",
        "Fehlversuche bestätigen: ids (Liste) oder all=true.", {"ids": STRS, "all": S(BOOL)})
def a_ack(a):
    return _log_action(a, "ack")


@action("delete_login_history", "DELETE", "/login-history", "users.manage", "Benutzer",
        "Einträge des Anmeldeverlaufs löschen: ids oder all=true; only_failed (Standard true) nur Fehlversuche.",
        {"ids": STRS, "all": S(BOOL), "only_failed": S(BOOL)})
def a_del_log(a):
    return _log_action(a, "delete")


# ================================================================= Rollen
def _role_view(rid, r, counts=None):
    return {"id": rid, "name": r.get("name"), "description": _t(r.get("description", "")), "perms": r.get("perms", []),
            "jobs": r.get("jobs", "all"), "remotes": r.get("remotes", "all"), "builtin": bool(r.get("builtin")),
            "locked": bool(r.get("locked")), "users": (counts or {}).get(rid, 0)}


def _counts():
    c = {}
    for u in core.store.load().values():
        c[u.get("role")] = c.get(u.get("role"), 0) + 1
    return c


@action("list_roles", "GET", "/roles", "roles.manage", "Rollen", "Alle Rollen mit Rechten und Beschränkungen.", ro=True)
def a_roles(a):
    need("roles.manage")
    c = _counts()
    return [_role_view(rid, r, c) for rid, r in core.role_store.load().items()]


@action("list_permissions", "GET", "/permissions", None, "Rollen", "Alle Einzelrechte mit Bezeichnung, nach Bereichen.", ro=True)
def a_perms(a):
    return [{"group": _t(gname), "perms": [{"id": p, "label": _t(lbl)} for p, lbl in perms]} for gname, perms in core.roles.PERM_GROUPS]


def _role(rid):
    r = core.role_store.load().get(rid)
    if not r:
        raise ApiError(404, core.i18n.t("Rolle {0} nicht gefunden.", rid))
    return r


@action("get_role", "GET", "/roles/{role_id}", "roles.manage", "Rollen", "Eine Rolle.", {"role_id": S(STR)}, ["role_id"], ro=True)
def a_role(a):
    need("roles.manage")
    return _role_view(a["role_id"], _role(a["role_id"]), _counts())


ROLE_KEYS = ("name", "description", "perms", "jobs", "remotes")
ROLE_PROPS = {"name": S(STR), "description": S(STR), "perms": STRS,
              "jobs": {"description": "\"all\" oder Liste von Aufgaben-IDs"}, "remotes": {"description": "\"all\" oder Liste von Speicherorten"}}


def _role_form(r, a):
    v = {k: a.get(k, r.get(k, "all" if k in ("jobs", "remotes") else "")) for k in ROLE_KEYS}
    form = {"name": v["name"] or "", "description": v["description"] or "", "perm": list(v["perms"] or [])}
    for k, item in (("jobs", "job"), ("remotes", "remote")):
        if v[k] == "all" or v[k] is None:
            form[f"{k}_scope"] = "all"
        else:
            form[f"{k}_scope"] = "some"
            form[item] = list(v[k])
    return form


@action("create_role", "POST", "/roles", "roles.manage", "Rollen",
        "Rolle anlegen (nicht mehr Rechte, als der Key selbst hat).", ROLE_PROPS, ["name", "perms"])
def a_create_role(a):
    _check_keys(a, ROLE_KEYS)
    before = set(core.role_store.load())
    msg = done(gui("POST", "/roles/new", form=_role_form({}, a)))
    new = [rid for rid in core.role_store.load() if rid not in before]
    return {"ok": True, "message": msg, "role": _role_view(new[0], _role(new[0])) if new else None}


@action("update_role", "PATCH", "/roles/{role_id}", "roles.manage", "Rollen", "Rolle ändern (nur angegebene Felder).",
        dict({"role_id": S(STR)}, **ROLE_PROPS), ["role_id"])
def a_update_role(a):
    rid = a.pop("role_id")
    _check_keys(a, ROLE_KEYS)
    r = _role(rid)
    if r.get("locked"):
        raise ApiError(400, _t("Die Rolle Admin kann nicht geändert werden."))
    msg = done(gui("POST", f"/roles/{rid}/edit", form=_role_form(r, a)))
    return {"ok": True, "message": msg, "role": _role_view(rid, _role(rid))}


@action("delete_role", "DELETE", "/roles/{role_id}", "roles.manage", "Rollen",
        "Rolle löschen (nur wenn kein Benutzer und kein API-Key sie hat). Auch die Vorlagen Operator und Nur lesen lassen sich löschen; "
        "sie bleiben weg, bis sie mit restore_role wiederhergestellt werden. Admin ist nicht löschbar.", {"role_id": S(STR)}, ["role_id"])
def a_delete_role(a):
    _role(a["role_id"])
    return ok(gui("POST", f"/roles/{a['role_id']}/delete", form={}), deleted=a["role_id"])


@action("list_deleted_role_templates", "GET", "/roles/deleted", "roles.manage", "Rollen",
        "Gelöschte Vorlagen (Operator, Nur lesen). Sie bleiben weg, bis sie mit restore_role wiederhergestellt werden.", ro=True)
def a_deleted_roles(a):
    need("roles.manage")
    return [{"id": rid, "name": _t(core.roles.DEFAULT_ROLES[rid]["name"]), "description": _t(core.roles.DEFAULT_ROLES[rid]["description"])}
            for rid in core.role_store.deleted_templates()]


@action("restore_role", "POST", "/roles/restore/{role_id}", "roles.manage", "Rollen",
        "Gelöschte Vorlage wiederherstellen (role_id: operator oder viewer).", {"role_id": S(STR, enum=["operator", "viewer"])}, ["role_id"])
def a_restore_role(a):
    if a["role_id"] not in ("operator", "viewer"):
        raise ApiError(400, _t("Nur die Vorlagen operator und viewer lassen sich wiederherstellen."))
    return ok(gui("POST", f"/roles/restore/{a['role_id']}", form={}))


# ================================================================= Gruppen
def _group_view(gid, x):
    jobs, rem = core.group_views(gid)
    return {"id": gid, "name": x.get("name"), "description": x.get("description", ""), "members": x.get("members") or [],
            "keys": x.get("keys") or [], "perms": x.get("perms") or [], "principal": "group:" + gid,
            "sees_jobs": [{"id": jid, "name": n} for n, jid in jobs], "sees_remotes": rem}


def _group(gid):
    x = core.load_groups().get(gid)
    if not x:
        raise ApiError(404, core.i18n.t("Gruppe {0} nicht gefunden.", gid))
    return x


GROUP_KEYS = ("name", "description", "members", "keys", "perms")
GROUP_PROPS = {"name": S(STR), "description": S(STR), "members": dict(STRS, description="Benutzernamen"),
               "keys": dict(STRS, description="IDs von API-Keys (siehe list_api_keys)"),
               "perms": dict(STRS, description="zusätzliche Rechte, siehe list_permissions")}


def _group_form(x, a):
    v = {k: a.get(k, x.get(k)) for k in GROUP_KEYS}
    for k in ("members", "keys", "perms"):
        if v[k] is not None and not isinstance(v[k], list):
            raise ApiError(400, core.i18n.t("{0} muss eine Liste sein.", k))
    if a.get("members") is not None:   # Schreibweise wie gespeichert
        v["members"] = [core.store.find(m) or m for m in a["members"]]
    return {"name": v["name"] or "", "description": v["description"] or "", "member": list(v["members"] or []),
            "key": list(v["keys"] or []), "perm": list(v["perms"] or [])}


@action("list_groups", "GET", "/groups", "groups.manage", "Gruppen",
        "Alle Gruppen mit Mitgliedern (Benutzer, API-Keys), zusätzlichen Rechten und dem, was sie eingeschränkt sehen.", ro=True)
def a_groups(a):
    need("groups.manage")
    return [_group_view(gid, x) for gid, x in sorted(core.load_groups().items(), key=lambda kv: kv[1].get("name", "").lower())]


@action("get_group", "GET", "/groups/{group_id}", "groups.manage", "Gruppen", "Eine Gruppe.", {"group_id": S(STR)}, ["group_id"], ro=True)
def a_group(a):
    need("groups.manage")
    return _group_view(a["group_id"], _group(a["group_id"]))


@action("create_group", "POST", "/groups", "groups.manage", "Gruppen",
        "Gruppe anlegen. Rechte der Mitglieder = Rolle + Rechte aller ihrer Gruppen (nur Rechte, die der Key selbst hat). "
        "Die Gruppe kann dann in visible_to von Aufgaben und Speicherorten stehen (group:<id>).", GROUP_PROPS, ["name"])
def a_create_group(a):
    _check_keys(a, GROUP_KEYS)
    before = set(core.load_groups())
    msg = done(gui("POST", "/groups/new", form=_group_form({}, a)))
    new = [gid for gid in core.load_groups() if gid not in before]
    return {"ok": True, "message": msg, "group": _group_view(new[0], _group(new[0])) if new else None}


@action("update_group", "PATCH", "/groups/{group_id}", "groups.manage", "Gruppen",
        "Gruppe ändern (nur angegebene Felder; members/keys/perms ersetzen die Liste).", dict({"group_id": S(STR)}, **GROUP_PROPS), ["group_id"])
def a_update_group(a):
    gid = a.pop("group_id")
    _check_keys(a, GROUP_KEYS)
    x = _group(gid)
    msg = done(gui("POST", f"/groups/{gid}/edit", form=_group_form(x, a)))
    return {"ok": True, "message": msg, "group": _group_view(gid, _group(gid))}


@action("delete_group", "DELETE", "/groups/{group_id}", "groups.manage", "Gruppen",
        "Gruppe löschen. Mitglieder verlieren ihre Rechte und Sichtbarkeit; sie wird aus allen visible_to entfernt.",
        {"group_id": S(STR)}, ["group_id"])
def a_delete_group(a):
    _group(a["group_id"])
    return ok(gui("POST", f"/groups/{a['group_id']}/delete", form={}), deleted=a["group_id"])


# ================================================================= API-Keys
def _key_view(kid, k):
    roles_ = core.role_store.load()
    return {"id": kid, "name": k.get("name"), "role": k.get("role"), "role_name": (roles_.get(k.get("role")) or {}).get("name"),
            "status": api.key_status(k), "expires": k.get("expires", ""), "ips": k.get("ips", []),
            "created": k.get("created", ""), "created_by": k.get("created_by", ""), "last_used": k.get("last_used", ""),
            "last_ip": k.get("last_ip", ""), "uses": k.get("uses", 0), "revoked_by": k.get("revoked_by", ""),
            "revoked_at": k.get("revoked_at", ""), "groups": core.roles.groups_of(core.load_groups(), None, kid),
            "disabled": bool(k.get("disabled")), "lock_from": k.get("lock_from", ""), "lock_until": k.get("lock_until", ""),
            "windows": k.get("windows") or [], "revealable": bool(k.get("enc")), "lang": k.get("lang") or "", "central": bool(k.get("central")),
            "effective_lang": api.key_lang(k)}


KEY_EDIT = ("name", "role", "expires", "ips", "disabled", "lock_from", "lock_until", "windows", "groups", "lang", "central")
LANG_PROP = S(STR, "Sprache der API-Antworten: de, en, es, it, fr; leer = wie der Benutzer, dem der Key gehört (ohne Benutzer Englisch)")


@action("update_api_key", "PATCH", "/api-keys/{key_id}", "system.api", "API-Keys",
        "API-Key ändern (nur angegebene Felder): Name, Rolle, Ablauf, IPs, deaktivieren/aktivieren (disabled), "
        "Pause von–bis (lock_from/lock_until JJJJ-MM-TTTHH:MM), wöchentliche Zeitfenster windows=[{days:[0-6], start, end}] "
        "(leer = immer), groups (Gruppen-IDs, braucht groups.manage), lang (Sprache der Antworten), central (eine Zentrale darf mit diesem Key "
        "die Weboberfläche bedienen, für Umgebungen). Den Key selbst anzeigen geht nur in der Web-GUI.",
        {"key_id": S(STR), "name": S(STR), "role": S(STR), "expires": S(STR, "JJJJ-MM-TT, leer = unbegrenzt"), "ips": STRS,
         "disabled": S(BOOL), "lock_from": S(STR), "lock_until": S(STR),
         "windows": {"type": "array", "items": {"type": "object"}}, "groups": STRS, "lang": LANG_PROP, "central": S(BOOL)}, ["key_id"])
def a_update_key(a):
    kid = a.pop("key_id")
    _check_keys(a, KEY_EDIT)
    k = api.keys().get(kid)
    if not k:
        raise ApiError(404, _t("Nicht gefunden."))
    v = {x: a.get(x, k.get(x)) for x in KEY_EDIT if x != "groups"}
    ips = v.get("ips") or []
    lf, lu = v.get("lock_from") or "", v.get("lock_until") or ""
    wins = v.get("windows") or []
    if not isinstance(wins, list):
        raise ApiError(400, core.i18n.t("{0} muss eine Liste sein.", "windows"))
    form = {"name": v.get("name") or "", "role": v.get("role") or "", "expires": v.get("expires") or "",
            "ips": ", ".join(ips) if isinstance(ips, list) else str(ips), "active": "0" if _bool(v.get("disabled")) else "1",
            "lock": bool(lf or lu), "lock_from": lf, "lock_until": lu, "win_on": bool(wins), "lang": v.get("lang") or "",
            "central": _bool(v.get("central") or False)}
    if form["lang"] and not core.i18n.valid(form["lang"]):
        raise ApiError(400, core.i18n.t("Unbekannte Sprache: {0}", form["lang"]))
    for i, w in enumerate(wins[:10]):
        w = w if isinstance(w, dict) else {}
        form[f"w{i}_d"] = [str(d) for d in w.get("days") or []]
        form[f"w{i}_s"], form[f"w{i}_e"] = str(w.get("start") or ""), str(w.get("end") or "")
    if "groups" in a:
        need("groups.manage")
        grs = core.load_groups()
        gl = a["groups"] if isinstance(a["groups"], list) else None
        if gl is None or any(x not in grs for x in gl):
            raise ApiError(400, core.i18n.t("Unbekannte Gruppe: {0}", next((x for x in gl or [] if x not in grs), str(a["groups"]))))
        form.update(grp_form="1", grp=list(gl))
    msg = done(gui("POST", f"/settings/api/{kid}/edit", form=form))
    return {"ok": True, "message": msg, "key": _key_view(kid, api.keys()[kid])}


@action("list_api_keys", "GET", "/api-keys", "system.api", "API-Keys",
        "Alle API-Keys (ohne Schlüssel) mit Status: aktiv, deaktiviert, pausiert, außerhalb der Zeiten, abgelaufen, widerrufen.", ro=True)
def a_keys(a):
    need("system.api")
    return [_key_view(kid, k) for kid, k in sorted(api.keys().items(), key=lambda kv: kv[1].get("name", "").lower())]


@action("create_api_key", "POST", "/api-keys", "system.api", "API-Keys",
        "API-Key erstellen. Der Schlüssel (token) steht nur in dieser Antwort.",
        {"name": S(STR), "role": S(STR), "expires": S(STR, "JJJJ-MM-TT, leer = unbegrenzt"), "ips": STRS, "lang": LANG_PROP,
         "central": S(BOOL, "Zentrale darf mit diesem Key die Weboberfläche bedienen (Umgebungen)")}, ["name", "role"])
def a_create_key(a):
    _check_keys(a, ("name", "role", "expires", "ips", "lang", "central"))
    if a.get("lang") and not core.i18n.valid(a["lang"]):
        raise ApiError(400, core.i18n.t("Unbekannte Sprache: {0}", a["lang"]))
    r = gui("POST", "/settings/api", form={"name": a.get("name", ""), "role": a.get("role", ""), "expires": a.get("expires", ""),
                                           "lang": a.get("lang") or "", "central": _bool(a.get("central", False)),
                                           "ips": ", ".join(a.get("ips") or []) if isinstance(a.get("ips"), list) else (a.get("ips") or "")})
    done(r)
    new = r["out"].get("new")
    if not new:
        raise ApiError(500, _t("Fehler"))
    return {"ok": True, "id": new["id"], "name": new["name"], "token": new["token"],
            "key": _key_view(new["id"], api.keys()[new["id"]])}


@action("revoke_api_key", "POST", "/api-keys/{key_id}/revoke", "system.api", "API-Keys",
        "API-Key widerrufen (wirkt sofort, bleibt in der Liste).", {"key_id": S(STR)}, ["key_id"])
def a_revoke_key(a):
    if a["key_id"] not in api.keys():
        raise ApiError(404, _t("Nicht gefunden."))
    return ok(gui("POST", f"/settings/api/{a['key_id']}/revoke", form={}), key=_key_view(a["key_id"], api.keys()[a["key_id"]]))


@action("delete_api_key", "DELETE", "/api-keys/{key_id}", "system.api", "API-Keys",
        "API-Key endgültig löschen (auch aus Gruppen; wirkt sofort, nicht umkehrbar). Audit-Einträge bleiben. "
        "Den Key, mit dem man gerade zugreift, kann man nicht löschen.", {"key_id": S(STR)}, ["key_id"])
def a_delete_key(a):
    if a["key_id"] not in api.keys():
        raise ApiError(404, _t("Nicht gefunden."))
    return ok(gui("POST", f"/settings/api/{a['key_id']}/delete", form={}), deleted=a["key_id"])


# ================================================================= Sicherung, Export, Import
import backup as _bk   # noqa: E402  (Bereichs-Schluessel fuer die Beschreibung, ohne core)
PARTS_PROP = {"type": "array", "items": {"type": "string", "enum": list(_bk.PART_KEYS)},
              "description": "Bereiche zum Anhaken, z. B. [\"jobs\", \"remotes\"]. Leer = alle (Lauf-Logs nur mit logs=true). "
                             "Liste mit Beschreibung in backup_overview.parts"}


def _parts_form(parts, logs=False):
    form = {"parts_form": True}
    for k in parts or [x for x in _bk.PART_KEYS if x != "logs" or logs]:
        if k not in _bk.PART_INFO:
            raise ApiError(400, core.i18n.t("Unbekannter Bereich: {0}", k))
        form["part_" + k] = True
    return form


AUTO_KEYS = ("enabled", "schedule", "dir", "keep", "days", "logs", "password", "notify", "notify_skip", "channels", "parts", "on_change", "delay", "remote", "remote_keep")


def _backup_list():
    return [{k: b.get(k) for k in ("name", "size", "time", "auto", "enc", "dir")} for b in core._backups()]


def _auto_view():
    v = core._autobackup_view()
    return {"enabled": v.get("autobackup_enabled"), "schedule": v.get("autobackup_schedule"), "dir": v.get("autobackup_dir"),
            "effective_dir": v.get("dir"), "keep": v.get("autobackup_keep"), "days": v.get("autobackup_days"),
            "logs": v.get("autobackup_logs"), "notify": v.get("autobackup_notify"), "notify_skip": v.get("autobackup_notify_skip"),
            "channels": v.get("autobackup_channels") or [], "password_set": v.get("has_password"), "next_run": v.get("next"),
            "parts": v.get("autobackup_parts") or [], "last": v.get("status"), "on_change": bool(v.get("autobackup_on_change")),
            "delay": v.get("autobackup_delay") or "2", "remote": v.get("autobackup_remote") or "", "remote_keep": v.get("autobackup_remote_keep") or "0",
            "change_next": v.get("change_next") or None}


@action("backup_overview", "GET", "/backup", ADMIN, "Sicherung",
        "Gespeicherte Sicherungen und Einstellungen der automatischen Sicherung.", ro=True)
def a_backup(a):
    need_any(ADMIN)
    return {"backups": _backup_list(), "auto": _auto_view(), "encryption": core.backup.CRYPTO,
            "parts": [{"key": k, "label": _t(label), "count": core._parts_now().get(k, 0)} for k, label, _, _ in core.backup.PARTS]}


@action("update_autobackup", "PATCH", "/backup/auto", ADMIN, "Sicherung",
        "Automatische Sicherung einstellen (nur angegebene Felder): enabled, schedule (Cron), dir (absoluter Pfad, leer = config/backups), "
        "keep, days, logs, password (≥ 8 Zeichen, leer = entfernen), notify never|fail|always, notify_skip, channels, "
        "parts (Bereiche wie bei export_backup, leer = alles), on_change (zusätzlich nach jeder Änderung sichern), delay (Minuten "
        "Wartezeit nach der letzten Änderung), remote (zusätzliches Ziel, z. B. nas:backup/mirrorsync, leer = nur lokal), remote_keep "
        "(dort behalten, 0 = wie lokal).",
        {"enabled": S(BOOL), "schedule": S(STR), "dir": S(STR), "keep": S(INT), "days": S(INT), "logs": S(BOOL),
         "password": S(STR), "notify": S(STR, enum=["never", "fail", "always"]), "notify_skip": S(BOOL),
         "channels": {"type": "array", "items": {"type": "string", "enum": ["webhook", "smtp", "telegram", "apprise"]}},
         "parts": PARTS_PROP, "on_change": S(BOOL), "delay": S(INT), "remote": S(STR), "remote_keep": S(INT)})
def a_update_auto(a):
    need_any(ADMIN)
    _check_keys(a, AUTO_KEYS)
    st = core.load_settings()
    cur = {k: st.get("autobackup_" + k) for k in AUTO_KEYS if k != "password"}
    v = dict(cur, **{k: a[k] for k in a if k != "password"})
    form = {"autobackup_enabled": _bool(v["enabled"]), "autobackup_schedule": v["schedule"] or "", "autobackup_dir": v["dir"] or "",
            "autobackup_keep": v["keep"] if v["keep"] is not None else "", "autobackup_days": v["days"] if v["days"] is not None else "",
            "autobackup_logs": _bool(v["logs"]), "autobackup_notify": v["notify"] or "fail",
            "autobackup_notify_skip": _bool(v["notify_skip"]), "autobackup_on_change": _bool(v.get("on_change")),
            "autobackup_delay": v.get("delay") or 2, "autobackup_remote": v.get("remote") or "",
            "autobackup_remote_keep": v.get("remote_keep") if v.get("remote_keep") is not None else 0}
    for c in v["channels"] or []:
        form[f"autobackup_ch_{c}"] = True
    form["ab_parts_form"] = True
    for k in v.get("parts") or [x for x in _bk.PART_KEYS if x != "logs"]:
        if k not in _bk.PART_INFO:
            raise ApiError(400, core.i18n.t("Unbekannter Bereich: {0}", k))
        form["ab_part_" + k] = True
    if "password" in a:
        if a["password"]:
            form.update(autobackup_password=a["password"], autobackup_password2=a["password"])
        else:
            form["autobackup_password_clear"] = True
    return ok(gui("POST", "/settings/backup/auto", form=form), auto=_auto_view())


@action("run_autobackup", "POST", "/backup/auto/run", ADMIN, "Sicherung",
        "Automatische Sicherung jetzt ausführen (force=true auch ohne Änderung).", {"force": S(BOOL)})
def a_run_auto(a):
    need_any(ADMIN)
    return ok(gui("POST", "/settings/backup/auto", form={"run": True, "force": _bool(a.get("force", False))}), auto=_auto_view())


def _file_response(r, mcp):
    done(r)
    resp = r["resp"]
    name = re.search(r'filename="?([^";]+)', resp.headers.get("Content-Disposition", "")) or None
    name = name.group(1) if name else "mirrorsync.zip"
    blob = resp.get_data()
    if not mcp:
        return Response(blob, mimetype=resp.mimetype, headers={"Content-Disposition": f'attachment; filename="{name}"'})
    if len(blob) > 25 * 1024 * 1024:
        raise ApiError(413, _t("Die Datei ist für MCP zu groß, bitte über die REST-API herunterladen."))
    return {"filename": name, "size": len(blob), "data_base64": base64.b64encode(blob).decode()}


@action("export_backup", "POST", "/backup/export", ADMIN, "Sicherung",
        "Stand exportieren (REST: Datei, MCP: data_base64), alles oder nur einzelne Bereiche (parts). Enthält Geheimnisse, "
        "daher password empfohlen (≥ 8 Zeichen).",
        {"password": S(STR), "logs": S(BOOL), "parts": PARTS_PROP})
def a_export(a):
    need_any(ADMIN)
    pw = a.get("password") or ""
    r = gui("POST", "/settings/backup/export", form=dict(_parts_form(a.get("parts"), _bool(a.get("logs", False))), password=pw, password2=pw))
    return _file_response(r, a.get("_mcp"))


@action("download_backup", "GET", "/backup/files/{name}", ADMIN, "Sicherung",
        "Gespeicherte Sicherung herunterladen (REST: Datei, MCP: data_base64).", {"name": S(STR)}, ["name"], ro=True)
def a_download(a):
    need_any(ADMIN)
    return _file_response(gui("GET", f"/settings/backup/file/{a['name']}"), a.get("_mcp"))


@action("delete_backup", "DELETE", "/backup/files/{name}", ADMIN, "Sicherung", "Gespeicherte Sicherung löschen.",
        {"name": S(STR)}, ["name"])
def a_delete_backup(a):
    need_any(ADMIN)
    if not core._backup_by_name(a["name"]):
        raise ApiError(404, _t("Nicht gefunden."))
    return ok(gui("POST", f"/settings/backup/file/{a['name']}/delete", form={}), deleted=a["name"])


def _stage_and_apply(c, r, a):
    """Nach dem Hochladen: Vorschau liefern; mit confirm=true sofort uebernehmen (gleiche interne Sitzung)."""
    done(r)
    p = r["out"].get("preview") or {}
    preview = {"ok": p.get("ok"), "notes": [_t(n) for n in p.get("notes", [])], "manifest": p.get("m"),
               "counts": p.get("counts"), "files": p.get("files"), "logs": p.get("logs"), "encrypted": p.get("enc"),
               "parts": p.get("have"), "part_counts": {k: v for k, v in (p.get("pcounts") or {}).items() if k in (p.get("have") or [])}}
    if not _bool(a.get("confirm", False)):
        gui("POST", "/settings/backup/apply", form={"cancel": True}, client=c)
        return {"ok": True, "applied": False, "preview": preview,
                "message": _t("Nur geprüft, nichts geändert. Mit confirm=true übernehmen.")}
    if not p.get("ok"):
        gui("POST", "/settings/backup/apply", form={"cancel": True}, client=c)
        raise ApiError(400, " ".join(preview["notes"]) or _t("Fehler"))
    if a.get("parts"):
        have = p.get("have") or []
        miss = [k for k in a["parts"] if k not in have]
        if miss:
            gui("POST", "/settings/backup/apply", form={"cancel": True}, client=c)
            raise ApiError(400, core.i18n.t("Nicht in der Datei: {0}", ", ".join(miss)))
        form = _parts_form(a["parts"])
    else:
        form = {"files": _bool(a.get("files", True)), "logs": _bool(a.get("logs", False))}
    if a.get("mode") not in (None, "", "replace", "merge"):
        gui("POST", "/settings/backup/apply", form={"cancel": True}, client=c)
        raise ApiError(400, _t("mode: nur replace oder merge."))
    form.update(confirm=True, mode=a.get("mode") or "replace")
    r2 = gui("POST", "/settings/backup/apply", form=form, client=c)
    return {"ok": True, "applied": True, "preview": preview, "message": done(r2)}


@action("import_backup", "POST", "/backup/import", ADMIN, "Sicherung",
        "Exportdatei prüfen und mit confirm=true übernehmen (vorher automatische Sicherung). REST: multipart 'file' oder JSON "
        "data_base64 + filename. parts: nur diese Bereiche übernehmen (sonst alle aus der Datei; dann gelten files, Standard true, "
        "und logs). mode: replace (Bereiche ersetzen, Standard) oder merge (nur Neues hinzufügen).",
        {"data_base64": S(STR), "filename": S(STR), "password": S(STR), "confirm": S(BOOL), "files": S(BOOL), "logs": S(BOOL),
         "parts": PARTS_PROP, "mode": S(STR, enum=["replace", "merge"])},
        files=True)
def a_import(a):
    need_any(ADMIN)
    up = a.get("_file")
    if up:
        name, blob = up
    else:
        try:
            blob = base64.b64decode(a.get("data_base64") or "", validate=True)
        except ValueError:
            raise ApiError(400, _t("data_base64 ist kein gültiges Base64."))
        name = a.get("filename") or "import.zip"
    if not blob:
        raise ApiError(400, _t("Bitte eine Exportdatei auswählen."))
    c = core.app.test_client()
    r = gui("POST", "/settings/backup/import", form={"password": a.get("password", "")}, files={"file": (name, blob)}, client=c)
    return _stage_and_apply(c, r, a)


@action("restore_backup", "POST", "/backup/files/{name}/restore", ADMIN, "Sicherung",
        "Gespeicherte Sicherung prüfen und mit confirm=true wiederherstellen (Passwort der automatischen Sicherung wird genutzt). "
        "parts: nur diese Bereiche; mode: replace oder merge (wie import_backup).",
        {"name": S(STR), "password": S(STR), "confirm": S(BOOL), "files": S(BOOL), "logs": S(BOOL), "parts": PARTS_PROP,
         "mode": S(STR, enum=["replace", "merge"])}, ["name"])
def a_restore(a):
    need_any(ADMIN)
    if not core._backup_by_name(a["name"]):
        raise ApiError(404, _t("Nicht gefunden."))
    c = core.app.test_client()
    r = gui("POST", f"/settings/backup/file/{a['name']}/restore", form={"password": a.get("password", "")}, client=c)
    return _stage_and_apply(c, r, a)


# ================================================================= Registrierung
def _flask_path(p):
    return re.sub(r"\{(\w+)\}", r"<\1>", p)


def _openapi_paths():
    paths = {}
    for x in ACTIONS:
        if x["tool"] in ("get_windows_settings", "update_windows_settings") and not core.WINDOWS:
            continue
        params, body_props = [], {}
        path_names = re.findall(r"\{(\w+)\}", x["path"])
        for n in path_names:
            params.append({"name": n, "in": "path", "required": True, "schema": {"type": "string"}})
        for n, sch in x["props"].items():
            if n in path_names:
                continue
            if x["method"] == "GET":
                params.append({"name": n, "in": "query", "required": n in x["required"],
                               "schema": {k: v for k, v in sch.items() if k != "description"} or {"type": "string"},
                               "description": sch.get("description", "")})
            else:
                body_props[n] = sch
        perm = "admin" if x["perm"] == ADMIN else x["perm"]
        o = {"summary": x["summary"], "tags": [x["tag"]], "operationId": x["tool"],
             "responses": {"200": {"description": "Erfolg"}, "400": {"description": "Ungültige Anfrage"},
                           "401": {"description": "API-Key fehlt oder ungültig"}, "403": {"description": "Recht fehlt"}}}
        if perm:
            o["description"] = f"Benötigtes Recht: `{perm}`"
        if params:
            o["parameters"] = params
        if body_props:
            schema = {"type": "object", "properties": body_props,
                      "required": [n for n in x["required"] if n in body_props]}
            content = {"application/json": {"schema": schema}}
            if x["files"]:
                content["multipart/form-data"] = {"schema": {"type": "object", "properties": {
                    "file": {"type": "string", "format": "binary"}, "password": {"type": "string"},
                    "confirm": {"type": "boolean"}, "files": {"type": "boolean"}, "logs": {"type": "boolean"}}}}
            o["requestBody"] = {"required": bool(schema["required"]), "content": content}
        paths.setdefault(x["path"], {})[x["method"].lower()] = o
    return paths


# ================================================================= Dateimanager (ab 1.27.0)
LOC = S(STR, "Speicherort (Name wie bei list_file_locations, z. B. nas) oder /data")
FPATH = S(STR, "Pfad relativ zum Speicherort, z. B. Ordner/datei.txt; leer = oberste Ebene")


def _fop(op, payload):
    r = gui("POST", f"/files/op/{op}", js=payload)
    body = r["resp"].get_json(silent=True) or {}
    if r["out"].get("denied") or r["status"] == 403 and not body.get("error"):
        done(r)
    if r["status"] >= 400 or not body.get("ok", True):
        msg = body.get("error") or _t("Fehler")
        if body.get("exists"):
            msg += " (overwrite=true)"
        raise ApiError(r["status"] if r["status"] >= 400 else 400, msg)
    body.pop("status", None)
    return body


def _fargs(a, keys):
    _check_keys(a, keys)
    return {k: a[k] for k in keys if k in a}


@action("list_file_locations", "GET", "/files/locations", "files.view", "Dateien",
        "Speicherorte, die im Dateimanager sichtbar sind (inkl. /data mit Recht local.paths).", ro=True)
def a_flocs(a):
    return _fop("locations", {})


@action("list_files", "GET", "/files/list", "files.view", "Dateien",
        "Ordner auflisten: Name, Ordner ja/nein, Größe, Änderungszeit, Berechtigungen (mode, wenn der Typ sie liefert).",
        {"loc": LOC, "path": FPATH}, ["loc"], ro=True)
def a_flist(a):
    return _fop("list", _fargs(a, ("loc", "path")))


@action("file_size", "GET", "/files/size", "files.view", "Dateien", "Größe sowie Anzahl Dateien (files) und Unterordner (dirs) eines Ordners, rekursiv.",
        {"loc": LOC, "path": FPATH}, ["loc"], ro=True)
def a_fsize(a):
    return _fop("size", _fargs(a, ("loc", "path")))


@action("file_info", "GET", "/files/info", "files.view", "Dateien",
        "Eigenschaften einer Datei oder eines Ordners: Größe, Zeit, Berechtigungen (rwx), Besitzer uid:gid.",
        {"loc": LOC, "path": FPATH}, ["loc", "path"], ro=True)
def a_finfo(a):
    return _fop("info", _fargs(a, ("loc", "path")))


@action("read_file", "GET", "/files/read", "files.view", "Dateien",
        "Datei lesen: Text (UTF-8, bis 1 MB) als content, mit binary=true als content_base64 (bis 5 MB).",
        {"loc": LOC, "path": FPATH, "binary": S(BOOL)}, ["loc", "path"], ro=True)
def a_fread(a):
    return _fop("read", _fargs(a, ("loc", "path", "binary")))


@action("write_file", "POST", "/files/write", "files.edit", "Dateien",
        "Datei schreiben: content (Text) oder content_base64. Neue Datei mit path = Ordner und name. "
        "Eine bestehende Datei wird nur mit overwrite=true überschrieben.",
        {"loc": LOC, "path": FPATH, "name": S(STR), "content": S(STR), "content_base64": S(STR), "overwrite": S(BOOL)},
        ["loc", "path"])
def a_fwrite(a):
    return _fop("write", _fargs(a, ("loc", "path", "name", "content", "content_base64", "overwrite")))


@action("upload_file", "POST", "/files/upload", "files.edit", "Dateien",
        "Datei hochladen (REST: multipart mit file, loc, path = Zielordner, overwrite).",
        {"loc": LOC, "path": FPATH, "overwrite": S(BOOL)}, ["loc"], files=True)
def a_fupload(a):
    up = a.get("_file")
    if not up:
        raise ApiError(400, _t("Keine Datei."))
    r = gui("POST", "/files/upload", form={"loc": a.get("loc", ""), "path": a.get("path", ""),
                                           "overwrite": "1" if _bool(a.get("overwrite", False)) else ""}, files={"file": up})
    body = r["resp"].get_json(silent=True) or {}
    if r["status"] >= 400:
        raise ApiError(r["status"], (body.get("error") or _t("Fehler")) + (" (overwrite=true)" if body.get("exists") else ""))
    return body


@action("download_file", "GET", "/files/download", "files.view", "Dateien",
        "Datei herunterladen (REST: Datei, MCP: data_base64 bis 25 MB).", {"loc": LOC, "path": FPATH}, ["loc", "path"], ro=True)
def a_fdownload(a):
    from urllib.parse import urlencode
    r = gui("GET", "/files/download?" + urlencode({"loc": a.get("loc", ""), "path": a.get("path", "")}))
    if r["status"] >= 400:
        body = r["resp"].get_json(silent=True) or {}
        raise ApiError(r["status"], body.get("error") or _t("Fehler"))
    resp = r["resp"]
    name = (a.get("path") or "datei").rsplit("/", 1)[-1]
    blob = resp.get_data()
    if not a.get("_mcp"):
        from urllib.parse import quote
        return Response(blob, mimetype="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
    if len(blob) > 25 * 1024 * 1024:
        raise ApiError(413, _t("Die Datei ist für MCP zu groß, bitte über die REST-API herunterladen."))
    return {"filename": name, "size": len(blob), "data_base64": base64.b64encode(blob).decode()}


@action("create_folder", "POST", "/files/mkdir", "files.edit", "Dateien", "Ordner anlegen: name in path.",
        {"loc": LOC, "path": FPATH, "name": S(STR)}, ["loc", "name"])
def a_fmkdir(a):
    return _fop("mkdir", _fargs(a, ("loc", "path", "name")))


@action("rename_file", "POST", "/files/rename", "files.edit", "Dateien", "Datei oder Ordner umbenennen (im selben Ordner).",
        {"loc": LOC, "path": FPATH, "new_name": S(STR)}, ["loc", "path", "new_name"])
def a_frename(a):
    return _fop("rename", _fargs(a, ("loc", "path", "new_name")))


@action("delete_files", "POST", "/files/delete", "files.delete", "Dateien",
        "Dateien oder Ordner (mit Inhalt) endgültig löschen. paths = Liste oder path; nur mit confirm=true.",
        {"loc": LOC, "path": FPATH, "paths": STRS, "confirm": S(BOOL)}, ["loc", "confirm"])
def a_fdelete(a):
    return _fop("delete", _fargs(a, ("loc", "path", "paths", "confirm")))


TRANSFER = {"loc": LOC, "path": FPATH, "paths": STRS, "dst_loc": S(STR, "Ziel-Speicherort, leer = derselbe"),
            "dst_path": S(STR, "Zielordner"), "new_name": S(STR, "neuer Name (nur bei einem Eintrag)"),
            "overwrite": S(BOOL, "vorhandene Einträge im Ziel überschreiben")}
TKEYS = ("loc", "path", "paths", "dst_loc", "dst_path", "new_name", "overwrite")


@action("copy_files", "POST", "/files/copy", "files.edit", "Dateien",
        "Dateien/Ordner kopieren, auch in einen anderen Speicherort. Läuft im Hintergrund, Fortschritt mit list_file_tasks. "
        "Gibt es im Ziel schon etwas, Fehler 409, dann mit overwrite=true.", TRANSFER, ["loc", "dst_path"])
def a_fcopy(a):
    return _fop("copy", _fargs(a, TKEYS))


@action("move_files", "POST", "/files/move", "files.edit", "Dateien",
        "Dateien/Ordner verschieben, auch in einen anderen Speicherort (braucht auch files.delete). Läuft im Hintergrund.",
        TRANSFER, ["loc", "dst_path"])
def a_fmove(a):
    return _fop("move", _fargs(a, TKEYS))


@action("list_running_jobs", "GET", "/jobs/running", "jobs.view", "Aufgaben",
        "Gerade laufende Aufgaben mit Fortschritt in Prozent (nur solange sie laufen).", ro=True)
def a_running(a):
    r = gui("GET", "/jobs/running")
    done(r)
    return {"jobs": (r["resp"].get_json(silent=True) or {}).get("jobs", [])}


@action("list_file_tasks", "GET", "/files/tasks", "files.view", "Dateien",
        "Kopier- und Verschiebe-Aufträge mit Status (läuft, ok, fehler, abgebrochen) und Gesamtfortschritt über alle "
        "Einträge: progress (Prozent), bytes_done/bytes_total, files_done/files_total (total ist null, solange noch "
        "gezählt wird), speed (Bytes/s), eta (Sekunden), item/items (aktueller Eintrag) und current.", ro=True)
def a_ftasks(a):
    return _fop("tasks", {})


@action("cancel_file_task", "POST", "/files/tasks/{task_id}/cancel", "files.edit", "Dateien", "Laufenden Auftrag abbrechen.",
        {"task_id": S(STR)}, ["task_id"])
def a_fcancel(a):
    return _fop("cancel", {"task_id": a["task_id"]})


@action("delete_file_task", "DELETE", "/files/tasks/{task_id}", "files.edit", "Dateien",
        "Fertigen Auftrag (ok, fehler, abgebrochen) aus der Liste entfernen. Laufende erst abbrechen.",
        {"task_id": S(STR)}, ["task_id"])
def a_fdeltask(a):
    return _fop("remove_tasks", {"task_id": a["task_id"]})


@action("clear_file_tasks", "POST", "/files/tasks/clear", "files.edit", "Dateien",
        "Alle fertigen Aufträge aus der Liste entfernen (laufende bleiben).")
def a_fcleartasks(a):
    return _fop("remove_tasks", {"finished": True})

# ================================================================= Pruefen, Loeschwarnung, Papierkorb, Platzbedarf (ab 1.52.0)
JSON_H = {"Accept": "application/json"}


def _body(r):
    """JSON-Antwort eines GUI-Aufrufs; Fehler als ApiError."""
    body = r["resp"].get_json(silent=True)
    if r["status"] in (403, 404) or not isinstance(body, dict):
        done(r)
        return body if isinstance(body, dict) else {}
    if r["status"] >= 400 or body.get("ok") is False:
        raise ApiError(r["status"] if r["status"] >= 400 else 400, _t(body.get("error") or "Fehler"))
    return body


@action("verify_job", "POST", "/jobs/{job_id}/verify", "jobs.run", "Aufgaben",
        "Nur prüfen, ob Quelle und Ziel 1:1 gleich sind (rclone check, ohne zu spiegeln). Läuft im Hintergrund; das "
        "Ergebnis steht danach in get_job (last_verify) und job_history (verify: ok/diff/error, Anzahl Abweichungen).",
        {"job_id": S(STR)}, ["job_id"])
def a_verify_job(a):
    b = _body(gui("POST", f"/job/{a['job_id']}/verify", headers=JSON_H))
    return {"ok": True, "message": _t(b.get("message") or "")}


@action("restore_test_job", "POST", "/jobs/{job_id}/restore-test", "jobs.run", "Aufgaben",
        "Wiederherstellungs-Test von Hand: holt ein paar zufällige Dateien aus dem Ziel zurück (bei Verschlüsselung entschlüsselt) "
        "und vergleicht sie Byte für Byte mit der Quelle. Läuft im Hintergrund; das Ergebnis steht danach in get_job (last_restore) "
        "und job_history (restore: ok/fail/error/empty, checked, ok, bad, files).",
        {"job_id": S(STR)}, ["job_id"])
def a_restore_test_job(a):
    b = _body(gui("POST", f"/job/{a['job_id']}/restoretest", headers=JSON_H))
    return {"ok": True, "message": _t(b.get("message") or "")}


@action("approve_job", "POST", "/jobs/{job_id}/approve", "jobs.approve", "Aufgaben",
        "Offene Löschwarnung freigeben: Der Lauf startet jetzt einmalig mit allen Löschungen. Die Warnung steht in "
        "get_job unter delete_hold (deleted, total, pct, at).", {"job_id": S(STR)}, ["job_id"])
def a_approve_job(a):
    b = _body(gui("POST", f"/job/{a['job_id']}/approve", headers=JSON_H))
    return {"ok": True, "message": _t(b.get("message") or "")}


@action("dismiss_delete_warning", "POST", "/jobs/{job_id}/hold/dismiss", "jobs.approve", "Aufgaben",
        "Offene Löschwarnung verwerfen, ohne zu laufen. Der nächste Lauf prüft wieder.", {"job_id": S(STR)}, ["job_id"])
def a_dismiss_hold(a):
    b = _body(gui("POST", f"/job/{a['job_id']}/hold/dismiss", headers=JSON_H))
    return {"ok": True, "message": _t(b.get("message") or "")}


@action("list_versions", "GET", "/jobs/{job_id}/versions", "jobs.restore", "Papierkorb",
        "Papierkorb/Versionierung einer Aufgabe: Stände (stamps, Ordner <ziel>.versions/JJJJ-MM-TT_HHMMSS) und, mit q "
        "(Teil von Dateiname oder Pfad) oder stamp, die Dateien darin (höchstens 500, truncated). side=a: Versionen der "
        "Seite A beim Zwei-Wege-Sync.",
        {"job_id": S(STR), "q": S(STR, "Suchtext im Pfad"), "stamp": S(STR, "nur dieser Stand"),
         "side": S(STR, "a oder b (Standard)", enum=["a", "b"])}, ["job_id"], ro=True)
def a_list_versions(a):
    from urllib.parse import urlencode
    qs = urlencode({"q": a.get("q") or "", "stamp": a.get("stamp") or "", "side": a.get("side") or "b", "any": "1"})
    b = _body(gui("GET", f"/job/{a['job_id']}/versions?{qs}", headers=JSON_H))
    b.pop("ok", None)
    return b


@action("restore_versions", "POST", "/jobs/{job_id}/versions/restore", "jobs.restore", "Papierkorb",
        "Dateien aus dem Papierkorb wiederherstellen. items: [{stamp, path}] aus list_versions. target: source "
        "(empfohlen, der nächste Lauf spiegelt sie wieder ins Ziel) oder dest. Vorhandene Dateien werden nur mit "
        "overwrite=true ersetzt.",
        {"job_id": S(STR), "items": {"type": "array", "items": {"type": "object", "properties": {"stamp": S(STR), "path": S(STR)}}},
         "target": S(STR, "source oder dest", enum=["source", "dest"]), "overwrite": S(BOOL), "side": S(STR, enum=["a", "b"])},
        ["job_id", "items"])
def a_restore_versions(a):
    r = gui("POST", f"/job/{a['job_id']}/versions/restore", headers=JSON_H,
            js={"items": a.get("items") or [], "target": a.get("target") or "source", "overwrite": _bool(a.get("overwrite", False)),
                "side": a.get("side") or "b"})
    body = r["resp"].get_json(silent=True)
    if r["status"] == 409 and isinstance(body, dict):
        raise ApiError(409, _t(body.get("error") or "") + " (overwrite=true)")
    b = _body(r)
    return b


@action("download_version", "GET", "/jobs/{job_id}/versions/download", "jobs.restore", "Papierkorb",
        "Eine Datei aus dem Papierkorb herunterladen (REST: Datei, MCP: data_base64 bis 25 MB).",
        {"job_id": S(STR), "stamp": S(STR), "path": S(STR), "side": S(STR, enum=["a", "b"])}, ["job_id", "stamp", "path"], ro=True)
def a_download_version(a):
    from urllib.parse import quote, urlencode
    r = gui("GET", f"/job/{a['job_id']}/versions/download?" + urlencode({"stamp": a.get("stamp", ""), "path": a.get("path", ""),
                                                                         "side": a.get("side") or "b"}))
    if r["status"] >= 400:
        done(r)
        raise ApiError(r["status"], _t("Nicht gefunden."))
    blob = r["resp"].get_data()
    name = (a.get("path") or "datei").rsplit("/", 1)[-1]
    if not a.get("_mcp"):
        return Response(blob, mimetype="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
    if len(blob) > 25 * 1024 * 1024:
        raise ApiError(413, _t("Die Datei ist für MCP zu groß, bitte über die REST-API herunterladen."))
    return {"filename": name, "size": len(blob), "data_base64": base64.b64encode(blob).decode()}


@action("scan_usage", "POST", "/jobs/{job_id}/usage", "jobs.preview", "Aufgaben",
        "Größte Ordner und Dateien ermitteln (Quelle oder Ziel, mit den Filtern der Aufgabe). Läuft im Hintergrund, "
        "Ergebnis mit get_usage.", {"job_id": S(STR), "side": S(STR, "source (Standard) oder dest", enum=["source", "dest"])}, ["job_id"])
def a_scan_usage(a):
    b = _body(gui("POST", f"/job/{a['job_id']}/usage", form={"side": a.get("side") or "source"}, headers=JSON_H))
    return {"ok": True, "started": b.get("started")}


@action("get_usage", "GET", "/jobs/{job_id}/usage", "jobs.preview", "Aufgaben",
        "Ergebnis von scan_usage: state (läuft/ok/fehler), files, bytes, at; children = Unterordner von path nach Größe, "
        "top_files = größte Dateien. Mit hotspots=true zusätzlich, welche Ordner/Dateien laut Logs der letzten 30 Tage "
        "am häufigsten übertragen wurden.",
        {"job_id": S(STR), "side": S(STR, enum=["source", "dest"]), "path": S(STR, "Unterordner (relativ)"), "hotspots": S(BOOL)},
        ["job_id"], ro=True)
def a_get_usage(a):
    from urllib.parse import urlencode
    qs = {"side": a.get("side") or "source", "path": a.get("path") or ""}
    if _bool(a.get("hotspots", False)):
        qs["hotspots"] = "1"
    b = _body(gui("GET", f"/job/{a['job_id']}/usage?" + urlencode(qs), headers=JSON_H))
    b.pop("ok", None)
    return b


# ================================================================= Ueberwachung, Statistik, Versionshinweise
@action("get_health", "GET", "/health-status", None, "Überwachung",
        "Gesundheitszustand wie /health/jobs: status (ok/fehler), summary (z. B. „letzter Sync ok, vor 5 Minuten“) und je "
        "Aufgabe letzter Lauf, Alter in Minuten, überfällig, offene Löschwarnung. Mit job nur eine Aufgabe (ID oder Name).",
        {"job": S(STR)}, ro=True)
def a_get_health(a):
    if not (g.access.has("jobs.view") or g.access.has("system.monitor")):
        raise ApiError(403, _t("Keine Berechtigung") + " (system.monitor)")
    return core.monitor.health(lambda jid, j: g.access.job_ok(jid, j), a.get("job") or None)


@action("get_stats", "GET", "/stats", "jobs.view", "Überwachung",
        "Übertragungsstatistik pro Monat (neueste zuerst): totals und jobs mit runs, ok, fail, bytes, copied, deleted, "
        "duration (s), verify_ok/verify_fail. volume: Datenvolumen dieses Monats gegen das Limit (null ohne Limit).",
        {"months": S(INT, "Anzahl Monate (Standard 12, höchstens 60)")}, ro=True)
def a_get_stats(a):
    try:
        n = max(1, min(60, int(a.get("months") or 12)))
    except ValueError:
        n = 12
    jobs = core.load_jobs()
    vis = lambda jid: g.access.job_ok(jid, jobs[jid]) if jid in jobs else g.access.admin
    return {"months": core.monitor.months(n, vis), "volume": core.monitor.volume_state()}


@action("update_monitoring", "PATCH", "/settings/monitoring", "system.settings", "Einstellungen",
        "Überwachung und Datenvolumen: monitor_public (/health/jobs und /metrics ohne Anmeldung erreichbar), "
        "volume_limit_gb (Monatslimit in GB, leer/0 = keins), volume_warn_pct (warnen ab Prozent, Standard 80), "
        "volume_notify (Benachrichtigung bei Warnung/Limit), volume_stop (automatische Läufe bei erreichtem Limit anhalten).",
        {"monitor_public": S(BOOL), "volume_limit_gb": S(NUM), "volume_warn_pct": S(INT), "volume_notify": S(BOOL), "volume_stop": S(BOOL)})
def a_update_monitoring(a):
    keys = ("monitor_public", "volume_limit_gb", "volume_warn_pct", "volume_notify", "volume_stop")
    _check_keys(a, keys + ("job_id",))
    s = core.load_settings()
    form = {"section": "monitor"}
    for k in ("monitor_public", "volume_notify", "volume_stop"):
        form[k] = _bool(a[k]) if k in a else bool(s.get(k))
    lim = a.get("volume_limit_gb", s.get("volume_limit_gb") or "")
    form["volume_limit_gb"] = "" if lim in (None, 0, "0") else str(lim)
    form["volume_warn_pct"] = str(a.get("volume_warn_pct", s.get("volume_warn_pct") or 80))
    msg = done(gui("POST", "/settings/general", form=form))
    s = core.load_settings()
    return {"ok": True, "message": msg, "monitoring": {k: s.get(k) for k in keys}, "volume": core.monitor.volume_state(s)}


@action("get_changelog", "GET", "/changelog", None, "System",
        "Versionshinweise von MirrorSync (neueste zuerst). Mit since nur die Versionen nach dieser (z. B. since=1.50.0).",
        {"since": S(STR, "z. B. 1.50.0")}, ro=True)
def a_get_changelog(a):
    lang = "de" if core.i18n.current() == "de" else "en"
    since = a.get("since") or ""
    rows = core.changelog.between(lang, since, core.VERSION) if since else core.changelog.entries(lang)
    return {"version": core.VERSION, "entries": [{"version": e["version"], "date": e["date"], "text": e["md"]} for e in rows]}


@action("get_help", "GET", "/help", None, "System",
        "Hilfe zu allen Einstellungen in MirrorSync (Aufgaben, Speicherorte, Zeitpläne, Benutzer, Einstellungen) sowie "
        "Anleitungen für API, MCP, Uptime Kuma und Home Assistant. q = Suchbegriffe (alle müssen vorkommen), section = "
        "nur ein Abschnitt (z. B. job, protect, api, mcp, monitor).",
        {"q": S(STR, "Suchbegriffe, z. B. Löschwarnung"), "section": S(STR, "Abschnitt, z. B. monitor")}, ro=True)
def a_get_help(a):
    entries = core.helpdoc.search(core.i18n.t, a.get("q") or "", core.help_base(), a.get("section") or None)
    return {"count": len(entries), "sections": [s[0] for s in core.helpdoc.SECTIONS], "entries": entries}


@action("find_setting", "GET", "/settings/search", None, "System",
        "Einstellung finden: sagt, auf welcher Seite der Einstellungen etwas steht, mit direktem Link (z. B. "
        "„Löschwarnung“, „2FA erzwingen“, „Bandbreite“). Zeigt nur Seiten, die der Key sehen darf. Ohne q alle Einträge.",
        {"q": S(STR, "Suchbegriffe, z. B. Passkeys")}, ro=True)
def a_find_setting(a):
    base = core.help_base()
    if (a.get("q") or "").strip():
        res = core.settingsnav.search(a["q"], core.can, g.role == "admin")
    else:
        res = [{"label": e["label"], "page": e["page"], "url": e["url"]}
               for e in core.settingsnav.index(core.can, g.role == "admin")]
    for e in res:
        e["link"] = base + e["url"]
    return {"count": len(res), "results": res}


@action("send_report", "POST", "/settings/report/send", "notify.edit", "Benachrichtigungen",
        "Wochenbericht jetzt senden (Läufe, übertragene Daten, Fehler im eingestellten Zeitraum) über die eingestellten Kanäle.")
def a_send_report(a):
    r = gui("POST", "/settings/report/send", headers=JSON_H)
    body = r["resp"].get_json(silent=True)
    if not isinstance(body, dict):
        done(r)
        body = {}
    return {"ok": bool(body.get("ok")), "results": {k: (None if v is None else _t(v)) for k, v in (body.get("results") or {}).items()},
            "message": _t(body.get("error") or "")}


@action("test_notify_all", "POST", "/settings/notifications/test-all", "notify.edit", "Benachrichtigungen",
        "Probe-Nachricht an alle eingeschalteten Kanäle senden (auch während der Ruhezeit). results: je Kanal null = ok, sonst Fehler.")
def a_test_notify_all(a):
    r = gui("POST", "/settings/notify/test-all", headers=JSON_H)
    body = r["resp"].get_json(silent=True)
    if not isinstance(body, dict):
        done(r)
        body = {}
    return {"ok": bool(body.get("ok")), "results": {k: (None if v is None else _t(v)) for k, v in (body.get("results") or {}).items()},
            "message": _t(body.get("error") or "")}


# ================================================================= Neu in 1.58.0
@action("get_run_log_tail", "GET", "/jobs/{job_id}/runs/{run_id}/tail", "jobs.logs", "Aufgaben",
        "Neue Zeilen eines Lauf-Logs ab Byte-Position pos (wie das Live-Log der GUI). Ohne pos die letzten Zeilen. "
        "Liefert pos (für den nächsten Aufruf), lines [[art, text]] mit art error|warn|copied|deleted|notice|info, live "
        "(läuft noch), live_view (Link zur Live-Grafik, solange der Lauf läuft) und status. run_id \"current\" = laufender bzw. letzter Lauf. filter: all, error, warn, copied, deleted, notice.",
        {"job_id": S(STR), "run_id": S(STR), "pos": S(INT), "filter": S(STR, enum=["all", "error", "warn", "copied", "deleted", "notice"]),
         "q": S(STR, "Suchtext")}, ["job_id", "run_id"], ro=True)
def a_run_tail(a):
    jid = a["job_id"]
    j = api._job(jid)
    run = a["run_id"]
    if run in ("current", "latest", ""):
        hist = j.get("history", [])
        run = core._current_run.get(jid) or (hist[0].get("run") if hist else "")
    if not run or not core.RUN_ID_RE.match(run) or not core.os.path.exists(core.run_log_path(jid, run)):
        raise ApiError(404, _t("Kein Log für diesen Lauf."))
    pos = a.get("pos")
    try:
        pos = None if pos in (None, "") else int(pos)
    except ValueError:
        raise ApiError(400, _t("pos muss eine Zahl sein."))
    flt = a.get("filter") or "all"
    if flt not in core.LOG_FILTERS:
        raise ApiError(400, core.i18n.t("Unbekannter Filter: {0}", flt))
    out = dict(core.log_tail(jid, run, pos, flt, a.get("q") or ""), job=jid, run=run)
    out["live_view"] = f"/job/{jid}/live" if out.get("live") else None   # seit 1.61.3: Link zur Live-Grafik
    return out


@action("compare_runs", "GET", "/jobs/{job_id}/compare", "jobs.logs", "Aufgaben",
        "Zwei Läufe einer Aufgabe vergleichen: Kennzahlen (a, b, diff) und je Art (copied, deleted, renamed, errors) die Dateien "
        "nur in A, nur in B und in beiden (je höchstens 500). Ohne a und b die beiden letzten Läufe. run-IDs aus job_history.",
        {"job_id": S(STR), "a": S(STR, "älterer Lauf"), "b": S(STR, "neuerer Lauf")}, ["job_id"], ro=True)
def a_compare_runs(a):
    from urllib.parse import urlencode
    api._job(a["job_id"])
    qs = {k: a[k] for k in ("a", "b") if a.get(k)}
    r = gui("GET", f"/job/{a['job_id']}/compare" + ("?" + urlencode(qs) if qs else ""), headers=JSON_H)
    if r["status"] == 404 and isinstance(r["resp"].get_json(silent=True), dict):
        raise ApiError(404, _t(r["resp"].get_json()["error"] or "Nicht gefunden."))
    b = _body(r)
    b.pop("ok", None)
    return b


@action("get_run_report", "GET", "/jobs/{job_id}/runs/{run_id}/report", "jobs.logs", "Aufgaben",
        "Laufbericht als PDF (Kennzahlen, Fehler, Warnungen, kopierte, gelöschte und umbenannte Dateien). REST liefert die "
        "PDF-Datei (application/pdf), MCP liefert sie als base64 (pdf_base64) mit Dateiname.",
        {"job_id": S(STR), "run_id": S(STR)}, ["job_id", "run_id"], ro=True)
def a_run_report(a):
    jid, run = a["job_id"], a["run_id"]
    j = api._job(jid)
    if not core.RUN_ID_RE.match(run) or not core.os.path.exists(core.run_log_path(jid, run)):
        raise ApiError(404, _t("Kein Log für diesen Lauf."))
    pdf = core.run_report_pdf(jid, j, run)
    name = f"mirrorsync-{core.re.sub(r'[^A-Za-z0-9_-]+', '_', j.get('name', jid))}-{run}.pdf"
    if a.get("_mcp"):
        return {"filename": name, "size": len(pdf), "pdf_base64": base64.b64encode(pdf).decode()}
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@action("find_duplicates", "POST", "/jobs/{job_id}/duplicates", "jobs.preview", "Aufgaben",
        "Doppelte Dateien in Quelle (side=source) oder Ziel (side=dest) suchen. mode: hash = gleicher Inhalt (Prüfsumme), name = "
        "gleicher Name und Größe, size = nur gleiche Größe. min_kb = Mindestgröße. Läuft im Hintergrund; das Ergebnis liefert "
        "get_duplicates. action=stop bricht ab. Es wird nichts gelöscht.",
        {"job_id": S(STR), "side": S(STR, enum=["source", "dest"]), "mode": S(STR, enum=["hash", "name", "size"]),
         "min_kb": S(NUM), "action": S(STR, enum=["start", "stop"])}, ["job_id"])
def a_find_duplicates(a):
    api._job(a["job_id"])
    form = {"side": a.get("side") or "source"}
    if a.get("action") == "stop":
        form["action"] = "stop"
    else:
        form.update(mode=a.get("mode") or "hash", min_kb=_numtxt(a.get("min_kb", 1)))
    b = _body(gui("POST", f"/job/{a['job_id']}/duplicates", form=form, headers=JSON_H))
    return {"ok": True, "started": bool(b.get("started")), "stopped": a.get("action") == "stop"}


@action("get_duplicates", "GET", "/jobs/{job_id}/duplicates", "jobs.preview", "Aufgaben",
        "Stand bzw. Ergebnis der Suche nach doppelten Dateien: state (läuft, ok, fehler), files, n_groups, dup_files, wasted "
        "(mögliche Ersparnis in Bytes) und groups [{size, count, wasted, paths}] mit der größten Ersparnis zuerst.",
        {"job_id": S(STR), "side": S(STR, enum=["source", "dest"])}, ["job_id"], ro=True)
def a_get_duplicates(a):
    api._job(a["job_id"])
    b = _body(gui("GET", f"/job/{a['job_id']}/duplicates?side=" + ("dest" if a.get("side") == "dest" else "source"), headers=JSON_H))
    b.pop("ok", None)
    b.pop("path", None) if not g.access.has("jobs.view") else None
    return b


@action("import_ffs", "POST", "/jobs/import-ffs", "jobs.create", "Aufgaben",
        "FreeFileSync-Datei (.ffs_batch oder .ffs_gui) einlesen: content = XML-Text (REST auch als Datei-Upload \"file\"), "
        "mappings = Pfad-Zuordnungen je Zeile (z. B. \"\\\\NAS\\daten = NAS:daten\"). Ohne create nur Vorschau (pairs mit name, "
        "source, dest, Optionen und warnings). create=true legt die Aufgaben an (only = Liste der Namen, sonst alle), mit "
        "trigger (manual|time), schedule und enabled.",
        {"content": S(STR), "filename": S(STR), "mappings": S(STR), "create": S(BOOL), "only": STRS,
         "trigger": S(STR, enum=["manual", "time"]), "schedule": S(STR, "Cron, z. B. 0 3 * * *"), "enabled": S(BOOL)})
def a_import_ffs(a):
    need("jobs.create")
    fname, blob = a.get("_file") or (a.get("filename") or "", (a.get("content") or "").encode("utf-8"))
    if not blob:
        raise ApiError(400, _t("Bitte eine Datei auswählen."))
    remotes = [r["name"] for r in core.list_remotes() if g.access.remote_ok(r["name"])]
    try:
        res = core.ffsimport.parse(blob, fname, remotes, a.get("mappings") or "")
    except core.ffsimport.ImportError_ as e:
        raise ApiError(400, _t(str(e)))
    res["warnings"] = [_t(w) for w in res.get("warnings", [])]
    if not _bool(a.get("create", False)):
        return dict(res, created=[], errors=[])
    only = set(a.get("only") or [])
    pairs = [p for p in res["pairs"] if not only or p.get("name") in only]
    trig = a.get("trigger") or "manual"
    if trig not in ("manual", "time"):
        raise ApiError(400, _t("trigger: manual oder time."))
    made, errs = core.ffs_create(pairs, trig, a.get("schedule") or "0 3 * * *", _bool(a.get("enabled", False)))
    core.schedule_all()
    return dict(res, created=[{"id": i, "name": n} for i, n in made], errors=[{"name": n, "error": e} for n, e in errs])


@action("get_maintenance", "GET", "/maintenance", "jobs.view", "System",
        "Globaler Wartungsmodus: on, until (Ende, leer = bis zum Beenden), since, by, reason. Solange er an ist, startet nichts "
        "automatisch (Zeitpläne, Live, Ketten, Wiederholungen); von Hand geht weiter.", ro=True)
def a_get_maintenance(a):
    m = core.maintenance_state()
    return {"on": bool(m), **({k: m.get(k, "") for k in ("until", "since", "by", "reason")} if m else {})}


@action("set_maintenance", "PUT", "/maintenance", "system.maintenance", "System",
        "Wartungsmodus ein- oder ausschalten. on=true mit hours (Dauer in Stunden) oder until (JJJJ-MM-TTTHH:MM), ohne beides bis "
        "zum Beenden; reason optional. Laufende Läufe laufen weiter. Danach starten die Zeitpläne von selbst wieder.",
        {"on": S(BOOL), "hours": S(NUM), "until": S(STR, "JJJJ-MM-TTTHH:MM"), "reason": S(STR)}, ["on"])
def a_set_maintenance(a):
    need("system.maintenance")
    form = {"action": "on" if _bool(a.get("on")) else "off", "hours": _numtxt(a.get("hours") or ""), "until": a.get("until") or "",
            "reason": a.get("reason") or "", "back": "/"}
    r = gui("POST", "/maintenance", form=form)
    done(r)
    return a_get_maintenance({})


@action("get_queue", "GET", "/queue", "jobs.view", "Aufgaben",
        "Warteschlange: Aufgaben, die auf einen freien Platz warten (Einstellung „Höchstens gleichzeitig laufende Aufgaben“), "
        "in Startreihenfolge mit pos, priority (high|normal|low), at und by. max_parallel 0 = unbegrenzt.", ro=True)
def a_get_queue(a):
    return {"max_parallel": core.max_parallel(), "running": len(core._running),
            "queue": core.queue_view(lambda jid, j: g.access.job_ok(jid, j))}


@action("list_share_links", "GET", "/files/shares", "files.share", "Dateien",
        "Freigabelinks (eigene, Admins alle): id, url, name, display (Pfad), expires, max_downloads, downloads, password, state "
        "(active, expired, used, revoked).", ro=True)
def a_list_shares(a):
    return {"enabled": core.sharelinks.enabled(), "max_days": core.sharelinks.max_seconds() // 86400, "links": core.sharelinks.visible()}


@action("create_share_link", "POST", "/files/shares", "files.share", "Dateien",
        "Zeitlich begrenzten Freigabelink für eine Datei erstellen. loc = Speicherort (wie im Dateimanager), path = Datei darin. "
        "duration: 1h, 24h, 7d, 30d, 90d (höchstens die eingestellte Gültigkeit) oder seconds. max_downloads 0 = unbegrenzt, "
        "password optional. Wer den Link hat, lädt die Datei ohne Anmeldung herunter.",
        {"loc": S(STR), "path": S(STR), "duration": S(STR, enum=["1h", "24h", "7d", "30d", "90d"]), "seconds": S(INT),
         "max_downloads": S(INT), "password": S(STR), "note": S(STR)}, ["loc", "path"])
def a_create_share(a):
    js = {k: a[k] for k in ("loc", "path", "duration", "seconds", "max_downloads", "password", "note") if a.get(k) not in (None, "")}
    b = _body(gui("POST", "/files/share", js=js, headers=JSON_H))
    b.pop("ok", None)
    return b


@action("delete_share_link", "DELETE", "/files/shares/{share_id}", "files.share", "Dateien",
        "Freigabelink löschen (sperrt ihn sofort). Nur der Ersteller oder ein Admin.", {"share_id": S(STR)}, ["share_id"])
def a_delete_share(a):
    _body(gui("POST", f"/files/share/{a['share_id']}/delete", headers=JSON_H))
    return {"ok": True, "deleted": a["share_id"]}


@action("get_calendar", "GET", "/calendar", "jobs.view", "Zeitpläne",
        "Geplante Läufe der nächsten Tage (Einstellung ical_days) als Kalender. REST liefert eine .ics-Datei (text/calendar), MCP "
        "eine Liste events [{start, end, job_id, name, kind}] mit kind time (Zeitplan) oder after (geschätzt nach der Kette).",
        {"days": S(INT, "1 bis 90, Standard aus den Einstellungen")}, ro=True)
def a_get_calendar(a):
    try:
        days = max(1, min(90, int(a.get("days") or core.ical_days())))
    except ValueError:
        days = core.ical_days()
    vis = lambda jid, j: g.access.job_ok(jid, j)
    jobs = core.load_jobs()
    if a.get("_mcp"):
        evs = core.ical.events(jobs, days, visible=vis)
        return {"days": days, "count": len(evs), "events": [
            {"start": st.isoformat(timespec="minutes"), "end": (st + core.datetime.timedelta(minutes=m)).isoformat(timespec="minutes"),
             "job_id": jid, "name": j.get("name", jid), "kind": kind} for st, m, jid, j, kind in evs]}
    return core._ics_response(core.ical.build(jobs, days, visible=vis))


MQTT_KEYS = ("mqtt_enabled", "mqtt_host", "mqtt_port", "mqtt_tls", "mqtt_tls_insecure", "mqtt_user", "mqtt_topic",
             "mqtt_discovery", "mqtt_discovery_prefix", "mqtt_interval", "mqtt_commands", "mqtt_cmd_jobs", "mqtt_cmd_approve",
             "mqtt_cmd_update", "mqtt_cmd_system", "mqtt_cmd_bell", "mqtt_bell_user", "mqtt_space", "mqtt_space_interval")
MQTT_BOOLS = ("mqtt_enabled", "mqtt_tls", "mqtt_tls_insecure", "mqtt_discovery", "mqtt_commands", "mqtt_cmd_jobs", "mqtt_cmd_approve",
              "mqtt_cmd_update", "mqtt_cmd_system", "mqtt_cmd_bell", "mqtt_space")


def _mqtt_view(s=None):
    c = core.mqttbridge.settings(s)
    return {"settings": dict({k.replace("mqtt_", "", 1): c.get(k) for k in MQTT_KEYS}, password_set=bool(c.get("mqtt_password"))),
            "status": core.mqttbridge.status(), "commands": core.mqttbridge.commands_view(c)}


@action("get_mqtt", "GET", "/settings/mqtt", "system.settings", "Einstellungen",
        "MQTT für Home Assistant: Einstellungen (ohne Passwort, password_set) und Verbindungsstatus (connected, since, messages, "
        "error, last_command) und commands (gerade mögliche Befehle mit Thema und Werten). Themen: <topic>/status, <topic>/state, "
        "<topic>/update/state, <topic>/job/<id>/state, <topic>/group/<id>/state, <topic>/env/<id>/state. Befehle (nur mit commands "
        "und erlaubtem Bereich): <topic>/job/<id>/set (run, dry, verify, restore, retry, stop, pause, resume, approve, dismiss), "
        "<topic>/job/<id>/pause/set (ON, OFF), <topic>/group/<id>/set (run, dry, stop), <topic>/update/set (check, install, smart), "
        "<topic>/system/set (restart, backup), <topic>/bell/set (read_all; Zähler in <topic>/bell/state), <topic>/maintenance/set und <topic>/bandwidth/set (ON, OFF).", ro=True)
def a_get_mqtt(a):
    need("system.settings")
    return _mqtt_view()


@action("update_mqtt", "PATCH", "/settings/mqtt", "system.settings", "Einstellungen",
        "MQTT-Einstellungen ändern (nur angegebene Felder): enabled, host, port, tls, tls_insecure, user, password (nur "
        "setzen; leerer Text löscht es), topic, discovery (Home Assistant MQTT-Discovery), discovery_prefix, interval "
        "(Sekunden zwischen Fortschritts-Meldungen), commands (Befehle über MQTT erlauben) und die Befehlsbereiche cmd_jobs "
        "(Aufgaben und Gruppen steuern), cmd_approve (Löschwarnungen), cmd_update (Updates suchen/installieren), cmd_system "
        "(Neustart, Sicherung, Wartungsmodus, Bandbreiten-Limit), cmd_bell (Glocke: alle gelesen), bell_user (Benutzer, dessen Glocke Home Assistant zeigt; leer = erster Administrator); space (freien Speicher am Ziel melden), space_interval (Minuten, 10 bis 1440).",
        {"enabled": S(BOOL), "host": S(STR), "port": S(INT), "tls": S(BOOL), "tls_insecure": S(BOOL), "user": S(STR),
         "password": S(STR), "topic": S(STR), "discovery": S(BOOL), "discovery_prefix": S(STR), "interval": S(INT), "commands": S(BOOL),
         "cmd_jobs": S(BOOL), "cmd_approve": S(BOOL), "cmd_update": S(BOOL), "cmd_system": S(BOOL), "cmd_bell": S(BOOL), "bell_user": S(STR),
         "space": S(BOOL), "space_interval": S(INT)})
def a_update_mqtt(a):
    need("system.settings")
    keys = [k.replace("mqtt_", "", 1) for k in MQTT_KEYS] + ["password"]
    _check_keys(a, tuple(keys) + ("job_id",))
    c = core.mqttbridge.settings()
    form = {"section": "mqtt", "mqtt_cmd_field": "1"}
    for k in MQTT_KEYS:
        short = k.replace("mqtt_", "", 1)
        v = a.get(short, c.get(k))
        if isinstance(c.get(k), bool) or k in MQTT_BOOLS:
            form[k] = _bool(v)
        else:
            form[k] = _numtxt(v) if v is not None else ""
    if "password" in a:
        if a["password"]:
            form["mqtt_password"] = a["password"]
        else:
            form["mqtt_password_clear"] = True
    msg = done(gui("POST", "/settings/mqtt", form=form))
    return dict(_mqtt_view(), ok=True, message=msg)


@action("test_mqtt", "POST", "/settings/mqtt/test", "system.settings", "Einstellungen",
        "Verbindung zum MQTT-Broker mit den gespeicherten Einstellungen testen (ändert nichts).")
def a_test_mqtt(a):
    need("system.settings")
    c = core.mqttbridge.settings()
    if not (c.get("mqtt_host") or "").strip():
        raise ApiError(400, _t("Bitte den Broker angeben."))
    ok, text = core.mqttbridge.test(c)
    return {"ok": ok, "message": text}


def register(app, core_module):
    global core
    core = core_module
    R = "/api/v1"

    def make_view(x):
        def view(**kw):
            a = {}
            for k, v in request.args.items():
                if k != "lang":   # ?lang= waehlt nur die Sprache der Antwort
                    a[k] = v
            if request.mimetype == "multipart/form-data":
                for k, v in request.form.items():
                    a[k] = v
                f = request.files.get("file")
                if f and f.filename:
                    a["_file"] = (f.filename, f.read(core.UPLOAD_MAX + 1))
            elif request.method != "GET" and request.get_data():
                body = request.get_json(silent=True)
                if not isinstance(body, dict):
                    return jsonify({"error": _t("JSON-Body erwartet (Content-Type: application/json).")}), 400
                a.update(body)
            a.update(kw)
            try:
                need_any(x["perm"])
                res = x["fn"](a)
            except ApiError as e:
                return jsonify({"error": e.msg}), e.status
            if isinstance(res, Response):
                return res
            return jsonify(res), (201 if x["method"] == "POST" and x["tool"].startswith("create_") else 200)
        return view

    for x in ACTIONS:
        if x["tool"] in ("get_windows_settings", "update_windows_settings") and not core.WINDOWS:
            continue   # nur in der Windows-Version (seit 1.60.0)
        app.add_url_rule(R + _flask_path(x["path"]), "apix_" + x["tool"], make_view(x), methods=[x["method"]])
        props = dict(x["props"])
        api.TOOLS.append((x["tool"], x["summary"], x["perm"], _schema(props, x["required"]),
                          (lambda fn: lambda a: fn(dict(a, _mcp=True)))(x["fn"]), x["ro"]))
    api.EXTRA_PATHS = _openapi_paths


# ================================================================= Mehrfachauswahl (seit 1.56.0)
@action("bulk_jobs", "POST", "/jobs/bulk", "jobs.view", "Aufgaben",
        "Eine Aktion für mehrere Aufgaben auf einmal: run (starten), solo (nur diese, ohne Folgeaufgaben), dry (Testlauf), "
        "verify (Prüflauf), pause, resume, duplicate, delete. Jede Aktion braucht ihr eigenes Recht (wie einzeln).",
        {"action": S(STR, enum=["run", "solo", "dry", "verify", "pause", "resume", "duplicate", "delete"]), "job_ids": STRS}, ["action", "job_ids"])
def a_bulk_jobs(a):
    if a["action"] not in core.JOB_BULK:
        raise ApiError(400, core.i18n.t("Unbekannte Aktion: {0}", a["action"]))
    need(core.JOB_BULK[a["action"]])
    r = gui("POST", "/jobs/bulk", form={"action": a["action"], "ids": list(a.get("job_ids") or [])},
            headers={"Accept": "application/json"})
    done(r)
    body = r["resp"].get_json(silent=True) or {}
    return {"ok": True, "message": _t(body.get("message", "")), "done": body.get("done", []), "skipped": body.get("skipped", [])}


@action("bulk_remotes", "POST", "/remotes/bulk", "remotes.view", "Speicherorte",
        "Eine Aktion für mehrere Speicherorte: test (Verbindung testen), duplicate (Kopie als <name>-kopie), delete. "
        "Liefert pro Speicherort ok und Text.", {"action": S(STR, enum=["test", "duplicate", "delete"]), "names": STRS}, ["action", "names"])
def a_bulk_remotes(a):
    if a["action"] not in core.REMOTE_BULK:
        raise ApiError(400, core.i18n.t("Unbekannte Aktion: {0}", a["action"]))
    need(core.REMOTE_BULK[a["action"]])
    r = gui("POST", "/remotes/bulk", form={"action": a["action"], "ids": list(a.get("names") or [])},
            headers={"Accept": "application/json"})
    done(r)
    return {"ok": True, "results": (r["resp"].get_json(silent=True) or {}).get("results", [])}


# ================================================================= Neu in 1.59.0
def _base_url():
    s = core.load_settings()
    return (s.get("public_url") or core.os.environ.get("PUBLIC_URL") or request.host_url).rstrip("/")


def _grp(gid):
    grp = core.group_store.get(gid)
    if not grp:
        raise ApiError(404, _t("Gruppe nicht gefunden."))
    return grp


def _pub_group(gid):
    for x in core.groups_view(g.access):
        if x["id"] == gid:
            return {k: x.get(k) for k in ("id", "name", "description", "jobs", "members", "mode", "stop_on_error", "dry", "schedule",
                                          "schedule_text", "next", "run")}
    return None


GROUP_PROPS = {"name": S(STR), "jobs": STRS, "mode": S(STR, "seq = nacheinander, parallel = gleichzeitig", enum=["seq", "parallel"]),
               "stop_on_error": S(BOOL, "nacheinander: bei Fehler anhalten"), "dry": S(BOOL, "nur Testläufe"),
               "schedule": S(STR, "Cron-Ausdruck für den gemeinsamen Start, leer = nur von Hand"), "description": S(STR)}


@action("list_job_groups", "GET", "/job-groups", "jobs.view", "Aufgaben-Gruppen",
        "Aufgaben-Gruppen (z. B. „Alles Fotos“): mehrere Aufgaben mit gemeinsamem Start, nacheinander oder gleichzeitig, optional mit "
        "eigenem Zeitplan. Liefert members, schedule, next und run (letzter bzw. laufender Gruppenstart).", ro=True)
def a_list_groups(a):
    return {"groups": [_pub_group(x["id"]) for x in core.groups_view(g.access)]}


@action("create_job_group", "POST", "/job-groups", "jobs.groups", "Aufgaben-Gruppen",
        "Neue Aufgaben-Gruppe anlegen. jobs = Aufgaben-IDs in Startreihenfolge.", GROUP_PROPS, ["name", "jobs"])
def a_create_group(a):
    need("jobs.groups")
    grp, err = core.group_from_form({k: a[k] for k in GROUP_PROPS if k in a}, None)
    if err:
        raise ApiError(400, _t(err))
    gid = core.jobgroups.new_id(grp["name"], core.group_store.load())
    core.group_store.put(gid, grp)
    core.audit_add("jobgroup", "gespeichert", grp["name"], detail=", ".join(grp["jobs"]))
    core.schedule_all()
    return {"ok": True, "group": _pub_group(gid)}


@action("update_job_group", "PATCH", "/job-groups/{group_id}", "jobs.groups", "Aufgaben-Gruppen",
        "Aufgaben-Gruppe ändern. Nur angegebene Felder ändern sich.", dict({"group_id": S(STR)}, **GROUP_PROPS), ["group_id"])
def a_update_group(a):
    need("jobs.groups")
    old = _grp(a["group_id"])
    grp, err = core.group_from_form({k: a[k] for k in GROUP_PROPS if k in a}, old)
    if err:
        raise ApiError(400, _t(err))
    core.group_store.put(a["group_id"], grp)
    core.audit_add("jobgroup", "gespeichert", grp["name"], detail=", ".join(grp["jobs"]))
    core.schedule_all()
    return {"ok": True, "group": _pub_group(a["group_id"])}


@action("delete_job_group", "DELETE", "/job-groups/{group_id}", "jobs.groups", "Aufgaben-Gruppen",
        "Aufgaben-Gruppe löschen. Die Aufgaben selbst bleiben.", {"group_id": S(STR)}, ["group_id"])
def a_delete_group(a):
    need("jobs.groups")
    grp = _grp(a["group_id"])
    core.group_store.delete(a["group_id"])
    core.audit_add("jobgroup", "gelöscht", grp["name"])
    core.schedule_all()
    return {"ok": True, "deleted": a["group_id"]}


@action("run_job_group", "POST", "/job-groups/{group_id}/run", "jobs.run", "Aufgaben-Gruppen",
        "Alle Aufgaben der Gruppe starten (gemeinsamer Start). dry_run=true für Testläufe. Fortschritt in list_job_groups (run).",
        {"group_id": S(STR), "dry_run": S(BOOL)}, ["group_id"])
def a_run_group(a):
    dry = _bool(a.get("dry_run", False))
    need("jobs.dryrun" if dry else "jobs.run")
    grp = _grp(a["group_id"])
    jobs = core.load_jobs()
    ok_, text = core.group_run(a["group_id"], by=g.user, dry=dry, allowed=lambda jid: g.access.job_ok(jid, jobs.get(jid)))
    if not ok_:
        raise ApiError(409, _t(text))
    core.audit_add("jobgroup", "Testlauf gestartet" if dry else "gestartet", grp["name"], detail="über API")
    return {"ok": True, "message": _t(text), "group": _pub_group(a["group_id"])}


@action("stop_job_group", "POST", "/job-groups/{group_id}/stop", "jobs.run", "Aufgaben-Gruppen",
        "Gruppenstart anhalten: Die laufende Aufgabe läuft zu Ende, weitere starten nicht.", {"group_id": S(STR)}, ["group_id"])
def a_stop_group(a):
    _grp(a["group_id"])
    return {"ok": True, "stopped": bool(core.jobgroups.stop(a["group_id"]))}


@action("run_job_targets", "POST", "/jobs/{job_id}/run-targets", "jobs.run", "Aufgaben",
        "Nur bestimmte Ziele einer Aufgabe mit mehreren Zielen spiegeln: failed_only=true startet nur die Ziele neu, die beim letzten "
        "Lauf fehlgeschlagen sind; sonst targets = Ziel-IDs (main = Hauptziel, sonst die id aus extra_targets). Ohne Folgeaufgaben.",
        {"job_id": S(STR), "failed_only": S(BOOL), "targets": STRS, "dry_run": S(BOOL)}, ["job_id"])
def a_run_targets(a):
    dry = _bool(a.get("dry_run", False))
    need("jobs.dryrun" if dry else "jobs.run")
    j = api._job(a["job_id"])
    if _bool(a.get("failed_only", False)):
        tg = core.failed_targets(j)
        if not tg:
            raise ApiError(400, _t("Beim letzten Lauf ist kein Ziel fehlgeschlagen."))
    else:
        tg = [str(x) for x in (a.get("targets") or []) if x]
        known = {"main"} | {t["id"] for t in core.extra_targets(j)}
        bad = [x for x in tg if x not in known]
        if not tg or bad:
            raise ApiError(400, _t("Unbekanntes Ziel: {0}").replace("{0}", ", ".join(bad) or "–"))
    if a["job_id"] in core._running:
        raise ApiError(409, _t("Die Aufgabe läuft bereits."))
    r = core.start_job(a["job_id"], dry_run=dry, by=g.user, manual=True, solo=True, targets=tg)
    if r is False:
        raise ApiError(409, _t("Die Aufgabe konnte nicht gestartet werden (läuft bereits)."))
    core.audit_add("run", "Testlauf gestartet" if dry else "gestartet", j["name"], detail="über API, nur Ziele: " + ", ".join(tg))
    return {"started": a["job_id"], "targets": tg, "dry_run": dry, "run": core._current_run.get(a["job_id"]), "queued": r == "queued"}


@action("preview_deletions", "POST", "/jobs/{job_id}/preview-deletions", "jobs.preview", "Aufgaben",
        "Was-wäre-wenn vor dem Speichern: welche Dateien im Ziel der nächste Lauf löschen würde, wenn die Aufgabe mit den angegebenen "
        "Feldern (source, dest, excludes, selection, include_source_dir, delete_excluded, no_delete) gespeichert würde. Ohne Felder gilt "
        "die gespeicherte Aufgabe. Liefert deleted_count, deleted_bytes und deleted (bis 500 Pfade). Ändert nichts.",
        {"job_id": S(STR), "source": S(STR), "dest": S(STR), "excludes": S(STR), "selection": S(STR), "include_source_dir": S(BOOL),
         "delete_excluded": S(BOOL), "no_delete": S(BOOL)}, ["job_id"], ro=True)
def a_preview_deletions(a):
    need("jobs.preview")
    j = api._job(a["job_id"])
    f = None
    if any(k in a for k in ("source", "dest", "excludes", "selection", "include_source_dir", "delete_excluded", "no_delete")):
        f = {k: j.get(k) for k in ("source", "dest", "excludes", "selection", "include_source_dir", "direction", "delete_excluded", "no_delete")}
        f.update({k: (_lines(v) if k in ("excludes", "selection") else v) for k, v in a.items() if k in f or k in ("source", "dest")})
        for k in ("include_source_dir", "delete_excluded", "no_delete"):
            f[k] = _bool(f.get(k) or False)
    data, err = core.preview_job(core.preview_job_from(f, j))
    if err:
        raise ApiError(400, _t(err))
    return {"deleted_count": data.get("deleted_count", 0), "deleted_bytes": data.get("deleted_bytes", 0),
            "deleted": data.get("deleted") or [], "summary": data.get("summary")}


@action("get_storage_history", "GET", "/jobs/{job_id}/storage", "jobs.logs", "Aufgaben",
        "Speicherverbrauch der Ziele über die Zeit: pro Ziel series [{id, label, dest, bytes, files, at, d7, d30, pts [[unix, bytes, "
        "dateien]]}]. track = wann gemessen wird (off, run = nach jedem erfolgreichen Lauf, daily, weekly).",
        {"job_id": S(STR), "points": S(BOOL, "auch alle Messpunkte liefern")}, ["job_id"], ro=True)
def a_get_storage(a):
    j = api._job(a["job_id"])
    series = core.usage_hist_view(a["job_id"], j)
    if not _bool(a.get("points", False)):
        for x in series:
            x.pop("pts", None)
    with core._usage_meas_lock:
        meas = dict(core._usage_meas.get(a["job_id"]) or {})
    return {"track": core.usage_track_of(j), "measurement": meas or None, "series": series}


@action("measure_storage", "POST", "/jobs/{job_id}/storage/measure", "jobs.preview", "Aufgaben",
        "Speicherverbrauch aller Ziele jetzt messen (rclone size, im Hintergrund). Ergebnis danach in get_storage_history. "
        "Optional track setzen (off, run, daily, weekly; braucht jobs.edit).",
        {"job_id": S(STR), "track": S(STR, enum=["off", "run", "daily", "weekly"])}, ["job_id"])
def a_measure_storage(a):
    api._job(a["job_id"])
    if a.get("track"):
        need("jobs.edit")
        core.update_job(a["job_id"], usage_track=a["track"] if a["track"] in core.USAGE_TRACK else "off")
    return {"ok": True, "started": core.measure_usage_bg(a["job_id"], g.user)}


def _pub_hook(hid, h, token=None):
    names = dict(core.hook_targets())
    base = _base_url()
    out = {k: h.get(k) for k in ("name", "target", "action", "enabled", "allow_get", "created", "by", "count", "last_used", "last_ip",
                                 "last_result")}
    out.update(id=hid, target_name=names.get(h.get("target"), h.get("target")))
    if token:
        out["url"] = f"{base}/hook/{hid}/{token}"
        out["token_note"] = _t("Die Adresse mit Token wird nur jetzt angezeigt.")
    else:
        out["url_hint"] = f"{base}/hook/{hid}/{h.get('hint', '')}…"
    return out


HOOK_PROPS = {"name": S(STR), "target": S(STR, "job:<aufgaben-id> oder group:<gruppen-id>"),
              "action": S(STR, enum=list(("run", "dry", "verify", "restore", "stop", "status"))),
              "allow_get": S(BOOL, "auch per GET auslösen (sonst liefert GET nur den Status)"), "enabled": S(BOOL)}


@action("list_webhooks", "GET", "/webhooks", "system.webhooks", "Webhooks",
        "Start-Webhooks (z. B. für Home Assistant oder n8n): POST auf die Adresse startet die Aufgabe oder Gruppe, GET liefert den Status. "
        "Der Token ist nur beim Anlegen sichtbar.", ro=True)
def a_list_hooks(a):
    return {"webhooks": [_pub_hook(hid, h) for hid, h in sorted(core.hook_store.load().items(), key=lambda x: x[1].get("name", "").lower())]}


def _hook_check(target, act):
    if target not in dict(core.hook_targets(g.access)):
        raise ApiError(400, _t("Bitte eine Aufgabe oder Gruppe wählen."))
    if act not in core.hooks.ACTIONS or (target.startswith("group:") and act not in ("run", "dry", "stop", "status")):
        raise ApiError(400, _t("Diese Aktion geht hier nicht."))


@action("create_webhook", "POST", "/webhooks", "system.webhooks", "Webhooks",
        "Start-Webhook anlegen. Liefert url mit Token (nur jetzt sichtbar).", HOOK_PROPS, ["target"])
def a_create_hook(a):
    need("system.webhooks")
    act = a.get("action") or "run"
    _hook_check(a["target"], act)
    name = a.get("name") or dict(core.hook_targets())[a["target"]]
    hid, token = core.hook_store.create(name, a["target"], act, g.user, allow_get=_bool(a.get("allow_get", False)))
    core.audit_add("system", "Start-Webhook angelegt", name, detail=f"{a['target']} · {act}")
    return {"ok": True, "webhook": _pub_hook(hid, core.hook_store.load()[hid], token)}


@action("update_webhook", "PATCH", "/webhooks/{hook_id}", "system.webhooks", "Webhooks",
        "Start-Webhook ändern (name, target, action, allow_get, enabled). regenerate=true erzeugt einen neuen Token (alte Adresse "
        "geht dann nicht mehr) und liefert die neue url.", dict({"hook_id": S(STR), "regenerate": S(BOOL)}, **HOOK_PROPS), ["hook_id"])
def a_update_hook(a):
    need("system.webhooks")
    h = core.hook_store.load().get(a["hook_id"]) or None
    if not h:
        raise ApiError(404, _t("Nicht gefunden."))
    target, act = a.get("target") or h.get("target"), a.get("action") or h.get("action")
    if "target" in a or "action" in a:
        _hook_check(target, act)
    kw = {"target": target, "action": act}
    if a.get("name"):
        kw["name"] = str(a["name"]).strip()[:80]
    for k in ("allow_get", "enabled"):
        if k in a:
            kw[k] = _bool(a[k])
    core.hook_store.update(a["hook_id"], **kw)
    token = core.hook_store.regenerate(a["hook_id"]) if _bool(a.get("regenerate", False)) else None
    core.audit_add("system", "Start-Webhook: neuer Token" if token else "Start-Webhook geändert", kw.get("name") or h.get("name", ""))
    return {"ok": True, "webhook": _pub_hook(a["hook_id"], core.hook_store.load()[a["hook_id"]], token)}


@action("delete_webhook", "DELETE", "/webhooks/{hook_id}", "system.webhooks", "Webhooks",
        "Start-Webhook löschen (die Adresse geht sofort nicht mehr).", {"hook_id": S(STR)}, ["hook_id"])
def a_delete_hook(a):
    need("system.webhooks")
    h = core.hook_store.load().get(a["hook_id"])
    if not h:
        raise ApiError(404, _t("Nicht gefunden."))
    core.hook_store.delete(a["hook_id"])
    core.audit_add("system", "Start-Webhook gelöscht", h.get("name", a["hook_id"]))
    return {"ok": True, "deleted": a["hook_id"]}


BOT_TEXT = ("bot_tg_chats", "bot_dc_app_id", "bot_dc_public_key", "bot_dc_users", "bot_dc_guild")
BOT_BOOL = ("bot_tg_enabled", "bot_tg_use_notify", "bot_allow_run", "bot_dc_enabled", "bot_dc_private")


@action("get_bot", "GET", "/bot", "system.bot", "Bot",
        "Telegram- und Discord-Bot zum Starten und Abfragen: Einstellungen (ohne Tokens, nur *_set) und status (läuft, letzte Meldung).", ro=True)
def a_get_bot(a):
    s = core.load_settings()
    out = {k: s.get(k) for k in BOT_TEXT + BOT_BOOL}
    out.update({k + "_set": bool(s.get(k)) for k in core.BOT_SECRETS})
    out.update(status=core.bot.status(), discord_endpoint=_base_url() + "/bot/discord")
    return out


@action("update_bot", "PUT", "/bot", "system.bot", "Bot",
        "Bot-Einstellungen ändern. Telegram: bot_tg_enabled, bot_tg_token (oder bot_tg_use_notify = Token der Telegram-Benachrichtigung), "
        "bot_tg_chats (erlaubte Chat-IDs). Discord: bot_dc_enabled, bot_dc_app_id, bot_dc_public_key, bot_dc_token, bot_dc_guild, "
        "bot_dc_users (erlaubte Nutzer-IDs), bot_dc_private. bot_allow_run: Starten/Stoppen erlauben (sonst nur Abfragen). "
        "Leere Tokens bleiben, *_clear=true löscht. test=true schickt eine Telegram-Testnachricht, register=true meldet den "
        "Discord-Befehl /mirrorsync an.",
        dict({k: S(STR) for k in BOT_TEXT + ("bot_tg_token", "bot_dc_token")}, **{k: S(BOOL) for k in BOT_BOOL + (
            "bot_tg_token_clear", "bot_dc_token_clear", "test", "register")}))
def a_update_bot(a):
    need("system.bot")
    s = core.load_settings()
    form = {k: (_lines(a[k]) if k in a else (s.get(k) or "")) for k in BOT_TEXT}
    form.update({k: True for k in BOT_BOOL if (_bool(a[k]) if k in a else bool(s.get(k)))})
    for k in core.BOT_SECRETS:
        if a.get(k):
            form[k] = a[k]
        if _bool(a.get(k + "_clear", False)):
            form[k + "_clear"] = True
    form["action"] = "test" if _bool(a.get("test", False)) else "register" if _bool(a.get("register", False)) else "save"
    r = gui("POST", "/settings/bot", form=form)
    msg = done(r)
    return dict(a_get_bot({}), ok=True, message=msg)


# ================================================================= Umgebungen, Programmstart, Windows (seit 1.60.0)
ENV_ID = {"env_id": S(STR, "ID der Umgebung (siehe list_environments)")}
ENV_PROPS = {"name": S(STR), "url": S(STR, "Adresse der anderen Instanz, z. B. http://192.168.1.20:8080"),
             "token": S(STR, "API-Key der anderen Instanz (msk_…), dort mit der Option central"),
             "verify_tls": S(BOOL, "TLS-Zertifikat prüfen (Standard an)"),
             # Offline-Kopie und Abgleich (seit 1.60.5)
             "offline_copy": S(BOOL, "Komplette Offline-Kopie der Umgebung hier speichern (Standard an)"),
             "copy_areas": {"type": "array", "items": {"type": "string", "enum": ["dashboard", "jobs", "remotes", "schedules",
                                                                                   "notify", "settings", "users", "logs"]},
                            "description": "Bereiche der Offline-Kopie (Standard alle): dashboard, jobs, remotes, schedules, "
                                           "notify (Benachrichtigungen, Vorlagen, Webhooks, Bot), settings, users (Benutzer, "
                                           "Rollen, Gruppen), logs"},
             "sync_every": S(INT, "Wie oft abgleichen, in Minuten: 1, 5, 15, 30, 60, 1440 oder 0 = nur von Hand (Standard 5)",
                             enum=[1, 5, 15, 30, 60, 1440, 0]),
             "conflict": S(STR, "Wenn dasselbe Teil auf beiden Seiten geändert wurde: ask = nachfragen (Standard), mine = "
                                "meine Änderung gewinnt, theirs = Umgebung gewinnt", enum=["ask", "mine", "theirs"]),
             "sync_on_reconnect": S(BOOL, "Sofort abgleichen, sobald die Umgebung wieder erreichbar ist (Standard an)")}


def _env(eid):
    env = core.envs.get(eid)
    if not env:
        raise ApiError(404, _t("Nicht gefunden."))
    return env


@action("list_environments", "GET", "/environments", "envs.view", "Umgebungen",
        "Umgebungen: weitere MirrorSync-Instanzen (Docker oder Windows), die diese Instanz als Zentrale bedient. Je Umgebung "
        "online (erreichbar), refused (Key abgelehnt), version, last_ok, last_error, pending (ausstehende Änderungen), failed "
        "und cached_pages (offline verfügbare Seiten). Offline-Kopie: offline_copy, copy_areas, copy_ts (Stand), copy_pages, "
        "copy_counts, copy_running; Abgleich: sync_every (Minuten, 0 = von Hand), conflict (ask/mine/theirs), "
        "sync_on_reconnect, last_sync, conflicts. default = Standard-Umgebung nach der Anmeldung (leer = diese Instanz).", ro=True)
def a_list_envs(a):
    return {"environments": core.envs.all_views(), "central_name": core.envs.central_name(), "default": core.envs.default_id()}


@action("set_default_environment", "PUT", "/environments/default", "envs.manage", "Umgebungen",
        "Standard-Umgebung festlegen, die nach jeder Anmeldung gewählt ist: env_id (leer = diese Instanz).",
        {"env_id": S(STR, "ID der Umgebung, leer = diese Instanz")}, ["env_id"])
def a_default_env(a):
    eid = a.get("env_id") or ""
    if eid:
        _env(eid)
    return ok(gui("POST", "/settings/environments", form={"action": "default_env", "default": eid}), default=core.envs.default_id())


@action("get_environment", "GET", "/environments/{env_id}", "envs.view", "Umgebungen",
        "Eine Umgebung mit der Liste ihrer Änderungen (queue: ausstehend, conflict mit diff = beide Fassungen nebeneinander "
        "(before, theirs, mine), fehlgeschlagen mit Meldung, zuletzt übertragen).",
        ENV_ID, ["env_id"], ro=True)
def a_get_env(a):
    return core.envs.view(a["env_id"], _env(a["env_id"]), with_queue=True)


def _env_form(a, action, eid=None, cur=None):
    form = {"action": action, "name": a.get("name", (cur or {}).get("name", "")), "url": a.get("url", (cur or {}).get("url", "")),
            "token": a.get("token") or ""}
    if _bool(a["verify_tls"]) if "verify_tls" in a else (cur or {}).get("verify", True):
        form["verify"] = "on"
    o = core.envs.opts(cur)
    if "copy_areas" in a and not isinstance(a["copy_areas"], list):
        raise ApiError(400, _t("copy_areas muss eine Liste sein."))
    bad = [x for x in a.get("copy_areas") or [] if x not in core.envs.AREAS]
    if bad:
        raise ApiError(400, _t("Unbekannter Bereich: {0}", bad[0]))
    form.update(opts_form="1", sync_every=str(a.get("sync_every", o["sync_every"])), conflict=a.get("conflict", o["conflict"]))
    for k in ("offline_copy", "sync_on_reconnect"):
        if _bool(a[k]) if k in a else o[k]:
            form[k] = "on"
    for k in a.get("copy_areas", o["copy_areas"]):
        form["copy_area_" + k] = "on"
    if eid:
        form["env"] = eid
    return form


@action("create_environment", "POST", "/environments", "envs.manage", "Umgebungen",
        "Umgebung hinzufügen und gleich verbinden. Pflicht: name, url, token (API-Key der anderen Instanz mit der Option "
        "„Zentrale darf die Weboberfläche bedienen“). Danach wird die komplette Offline-Kopie einmal geladen (offline_copy, "
        "copy_areas), Abgleich alle sync_every Minuten, Konfliktregel conflict.", ENV_PROPS, ["name", "url", "token"])
def a_create_env(a):
    _check_keys(a, ENV_PROPS)
    before = set(core.envs.load())
    msg = done(gui("POST", "/settings/environments", form=_env_form(a, "add")))
    new = [k for k in core.envs.load() if k not in before]
    if not new:
        raise ApiError(400, msg or _t("Fehler"))
    return {"ok": True, "message": msg, "environment": core.envs.view(new[0], core.envs.get(new[0]))}


@action("update_environment", "PATCH", "/environments/{env_id}", "envs.manage", "Umgebungen",
        "Umgebung ändern (name, url, token, verify_tls, offline_copy, copy_areas, sync_every, conflict, sync_on_reconnect); "
        "nicht angegebene Felder bleiben, leerer token behält den bisherigen.",
        dict(ENV_ID, **ENV_PROPS), ["env_id"])
def a_update_env(a):
    eid = a.pop("env_id")
    _check_keys(a, ENV_PROPS)
    cur = _env(eid)
    msg = done(gui("POST", "/settings/environments", form=_env_form(a, "edit", eid, cur)))
    return {"ok": True, "message": msg, "environment": core.envs.view(eid, core.envs.get(eid))}


@action("delete_environment", "DELETE", "/environments/{env_id}", "envs.manage", "Umgebungen",
        "Umgebung entfernen (ausstehende Änderungen und offline gespeicherte Seiten werden gelöscht, in der Umgebung selbst "
        "ändert sich nichts).", ENV_ID, ["env_id"])
def a_delete_env(a):
    _env(a["env_id"])
    return ok(gui("POST", "/settings/environments", form={"action": "delete", "env": a["env_id"]}), deleted=a["env_id"])


@action("sync_environment", "POST", "/environments/{env_id}/sync", "envs.manage", "Umgebungen",
        "Abgleich jetzt: Verbindung prüfen, ausstehende Änderungen übertragen und danach die Offline-Kopie im Hintergrund neu "
        "laden. Liefert sent, failed, pending, conflicts (warten auf Entscheidung, siehe resolve_environment_conflict) und "
        "copy_started.",
        ENV_ID, ["env_id"])
def a_sync_env(a):
    _env(a["env_id"])
    return core.envs.sync(a["env_id"])


@action("discard_environment_changes", "POST", "/environments/{env_id}/discard", "envs.manage", "Umgebungen",
        "Ausstehende oder fehlgeschlagene Änderungen verwerfen: item_id (eine), only_failed=true (alle fehlgeschlagenen), "
        "ohne Angabe alle.", dict(ENV_ID, item_id=S(STR), only_failed=S(BOOL)), ["env_id"])
def a_discard_env(a):
    form = {"action": "drop", "env": a["env_id"], "item": a.get("item_id") or ""}
    _env(a["env_id"])
    if _bool(a.get("only_failed", False)):
        form["only_failed"] = "1"
    return ok(gui("POST", "/settings/environments", form=form), pending=core.envs.pending(a["env_id"]))


@action("retry_environment_changes", "POST", "/environments/{env_id}/retry", "envs.manage", "Umgebungen",
        "Fehlgeschlagene Änderungen erneut übertragen (item_id = nur eine).", dict(ENV_ID, item_id=S(STR)), ["env_id"])
def a_retry_env(a):
    _env(a["env_id"])
    return ok(gui("POST", "/settings/environments", form={"action": "retry", "env": a["env_id"], "item": a.get("item_id") or ""}))


@action("refresh_environment_copy", "POST", "/environments/{env_id}/refresh", "envs.manage", "Umgebungen",
        "Offline-Kopie der Umgebung jetzt neu laden (im Hintergrund, Stand danach in get_environment: copy_ts).",
        ENV_ID, ["env_id"])
def a_refresh_env(a):
    _env(a["env_id"])
    return ok(gui("POST", "/settings/environments", form={"action": "refresh", "env": a["env_id"]}),
              copy_running=core.envs.copy_running(a["env_id"]))


@action("resolve_environment_conflict", "POST", "/environments/{env_id}/resolve", "envs.manage", "Umgebungen",
        "Konflikt einer vorgemerkten Änderung entscheiden (dasselbe Teil wurde auch in der Umgebung geändert): item_id aus "
        "get_environment, keep = mine (meine Änderung senden) oder theirs (verwerfen, die Umgebung behält ihren Stand).",
        dict(ENV_ID, item_id=S(STR), keep=S(STR, enum=["mine", "theirs"])), ["env_id", "item_id", "keep"])
def a_resolve_env(a):
    _env(a["env_id"])
    if a.get("keep") not in ("mine", "theirs"):
        raise ApiError(400, _t("keep muss mine oder theirs sein."))
    return ok(gui("POST", "/settings/environments", form={"action": "resolve", "env": a["env_id"], "item": a["item_id"],
                                                          "keep": a["keep"]}), conflicts=core.envs.conflicts(a["env_id"]))


@action("call_environment", "POST", "/environments/{env_id}/call", "envs.view", "Umgebungen",
        "REST-Aufruf an eine Umgebung weiterreichen, z. B. method GET, path /jobs (= /api/v1/jobs der Umgebung) oder method "
        "PATCH, path /jobs/<id> mit body. Es gelten die Rechte des API-Keys der Umgebung. Ist sie nicht erreichbar, werden "
        "Änderungen (nicht GET) vorgemerkt und beim nächsten Kontakt übertragen (Antwort queued=true, Status 202); Aktionen "
        "wie run/stop/test gehen nur mit Verbindung.",
        dict(ENV_ID, method=S(STR, enum=["GET", "POST", "PUT", "PATCH", "DELETE"]), path=S(STR), body={"type": "object"}),
        ["env_id", "path"])
def a_call_env(a):
    _env(a["env_id"])
    method = (a.get("method") or "GET").upper()
    if method != "GET" and not g.access.has("envs.view"):
        raise ApiError(403, _t("Keine Berechtigung"))
    st, data = core.envs.api_call(a["env_id"], method, a["path"], a.get("body"), by=g.user)
    if st >= 400:
        raise ApiError(st, data.get("error") or f"HTTP {st}")
    return {"ok": True, "status": st, "data": data} if not isinstance(data, dict) or not data.get("queued") else data


@action("get_startup_check", "GET", "/settings/startup", None, "Einstellungen",
        "Verhalten beim Programmstart: mode (off = Aufgaben sofort, check = erst nach Updates suchen, install = erst Updates "
        "suchen und installieren, danach Aufgaben), wait (höchstens warten, Sekunden), state und detail der letzten Prüfung, "
        "hold (Zeitpläne warten gerade noch).", ro=True)
def a_get_startup(a):
    if not (g.access.has("system.settings") or g.access.has("system.update")):
        raise ApiError(403, _t("Keine Berechtigung") + " (system.settings / system.update)")
    return dict(core.startup_status(), selfupdate_possible=core.selfupdate_possible(), platform=core.PLATFORM)


@action("update_startup_check", "PATCH", "/settings/startup", "system.settings", "Einstellungen",
        "Verhalten beim Programmstart ändern: mode (off, check, install), wait (30–1800 Sekunden). Gilt ab dem nächsten Start.",
        {"mode": S(STR, enum=["off", "check", "install"]), "wait": S(INT)})
def a_update_startup(a):
    _check_keys(a, ("mode", "wait"))
    cur = core.startup_status()
    msg = done(gui("POST", "/settings/updates", form={"section": "startup", "startup_update": a.get("mode", cur["mode"]),
                                                      "startup_update_wait": str(a.get("wait", cur["wait"]))}))
    return dict(core.startup_status(), ok=True, message=msg)


@action("get_windows_settings", "GET", "/settings/windows", "system.settings", "Einstellungen",
        "Nur Windows-Version: autostart (mit Windows starten), listen_lan (im Netzwerk erreichbar), port, open_browser, "
        "home (Programmordner), data (Datenordner), listen (aktuelle Adresse), urls (Adressen mit den IP-Adressen des PCs, "
        "scope local = an diesem PC, lan = im Netzwerk), edition (installed = per Setup installiert, "
        "portable = ZIP mit Daten im Unterordner data, folder = Ordner ohne Markierung, Daten unter %LOCALAPPDATA%).", ro=True)
def a_get_windows(a):
    if not core.WINDOWS:
        raise ApiError(404, _t("Nur in der Windows-Version."))
    s = core.load_settings()
    return {"autostart": core.winplat.autostart_get(), "listen_lan": bool(s.get("win_listen_lan")), "port": int(s.get("win_port") or 8080),
            "open_browser": bool(s.get("win_open_browser", True)), "home": core.winplat.HOME,
            "data": os.path.dirname(core.CONFIG_DIR), "listen": core.LISTEN, "urls": core.listen_urls(),
            "edition": core.winplat.edition()}


@action("update_windows_settings", "PATCH", "/settings/windows", "system.settings", "Einstellungen",
        "Nur Windows-Version: autostart, listen_lan, port, open_browser ändern (Netzwerk und Port gelten ohne Neustart, "
        "kurz nach der Antwort; danach ist MirrorSync unter der neuen Adresse erreichbar).",
        {"autostart": S(BOOL), "listen_lan": S(BOOL), "port": S(INT), "open_browser": S(BOOL)})
def a_update_windows(a):
    if not core.WINDOWS:
        raise ApiError(404, _t("Nur in der Windows-Version."))
    _check_keys(a, ("autostart", "listen_lan", "port", "open_browser"))
    cur = a_get_windows({})
    v = dict(cur, **a)
    form = {"win_port": str(v["port"])}
    for k, f in (("autostart", "win_autostart"), ("listen_lan", "win_listen_lan"), ("open_browser", "win_open_browser")):
        if _bool(v[k]):
            form[f] = "on"
    msg = done(gui("POST", "/settings/windows", form=form))
    return dict(a_get_windows({}), ok=True, message=msg)
