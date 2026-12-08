"""REST-API und MCP fuer die Funktionen aus 1.61.0 (Glocke, Live-Grafik, Favoriten, Einblicke, Dateisuche, Vorschau,
Bereinigung, Vorlagen, Filter-Tester, Warteschlange, Startbedingungen, Wartungsfenster, Assist, Abläufe, Regeln, restic).
Schreibende Aktionen laufen wie ueberall ueber gui(): dieselben Rechte, Pruefungen und dasselbe Audit-Log wie in der GUI."""
from flask import g

import apigui
from api import ApiError, need
from apigui import BOOL, INT, STR, STRS, S, _bool, action, done, gui

JSON = {"Accept": "application/json"}
JID = {"job_id": S(STR, "ID der Aufgabe (siehe list_jobs)")}
RULES = {"type": "array", "items": {"type": "object"}, "description":
         "Regeln Wenn/Dann/Wohin, erste passende entscheidet: {name, event (run|any|<Ereignis>), match (all|any), status "
         "(any|ok|fail|stopped), kind (any|real|dry|verify|restoretest), min_errors, min_deleted, min_copied, zero_copied, min_gb, "
         "min_minutes, streak (ab X Fehlern in Folge), recovered (wieder ok nach Fehler), from/to (HH:MM), days (0=Mo … 6=So), jobs "
         "(IDs), groups (IDs), dest_remote, action (send|skip|summary), every_min (höchstens alle X Minuten), channels "
         "(smtp|telegram|apprise|webhook; leer = alle)}"}


def core():
    return apigui.core


def _call(method, path, form=None, js=None):
    r = gui(method, path, form=form, js=js, headers=JSON)
    done(r)
    body = r["resp"].get_json(silent=True) if r["resp"].mimetype == "application/json" else None
    return dict(body or {}, ok=True)


def _job(a):
    c = core()
    j = c.load_jobs().get(a.get("job_id") or "")
    if not j or not g.access.job_ok(a["job_id"], j):
        raise ApiError(404, c.i18n.t("Aufgabe nicht gefunden."))
    return j


# ================================================================= Glocke
@action("get_bell", "GET", "/bell", None, "Glocke",
        "Meldungen der Glocke des angemeldeten Benutzers bzw. API-Keys (Läufe, Warnungen, Anmeldungen, Updates …): seq, ts, kind, "
        "level, title, body, link, job_id, read. unread = Anzahl ungelesen.",
        {"limit": S(INT, "höchstens so viele (Standard 50)"), "unread_only": S(BOOL, "nur ungelesene")}, ro=True)
def a_get_bell(a):
    c = core()
    lim = c._int(a.get("limit"), 50, 1, 500)
    rows, unread = c.bell.items(g.user, g.access, lim, _bool(a.get("unread_only", False)))
    return {"unread": unread, "items": rows}


@action("mark_bell_read", "POST", "/bell/read", None, "Glocke",
        "Meldungen als gelesen (read=true, Standard) oder ungelesen markieren. Ohne seqs: alle.",
        {"seqs": {"type": "array", "items": {"type": "integer"}}, "read": S(BOOL)})
def a_bell_read(a):
    form = {"read": "1" if _bool(a.get("read", True)) else "0"}
    if a.get("seqs"):
        form["seqs"] = ",".join(str(int(x)) for x in a["seqs"])
    else:
        form["all"] = "1"
    return _call("POST", "/bell/read", form=form)


@action("delete_bell_items", "POST", "/bell/delete", None, "Glocke",
        "Meldungen aus der eigenen Glocke löschen (andere Benutzer behalten ihre). Ohne seqs: alle.",
        {"seqs": {"type": "array", "items": {"type": "integer"}}})
def a_bell_delete(a):
    form = {"seqs": ",".join(str(int(x)) for x in a["seqs"])} if a.get("seqs") else {"all": "1"}
    return _call("POST", "/bell/delete", form=form)


# ================================================================= Live-Grafik
@action("get_live_view", "GET", "/jobs/{job_id}/live", "jobs.logs", "Aufgaben",
        "Live-Werte eines laufenden Laufs wie in der Grafik: cur (bytes, total_bytes, files, total_files, speed, eta, checks, "
        "errors, current = gerade übertragene Dateien), samples (Verlauf t/b/tb/f/tf), elapsed, paused, when_done, running.",
        JID, ["job_id"], ro=True)
def a_live(a):
    _job(a)
    return dict(core().liveview.view(a["job_id"], 200), ok=True)


@action("pause_live_run", "POST", "/jobs/{job_id}/live/pause", "jobs.run", "Aufgaben",
        "Laufenden Lauf anhalten (on=true) oder fortsetzen (on=false). rclone bleibt verbunden, es wird nur nicht übertragen.",
        dict(JID, on=S(BOOL)), ["job_id"])
def a_live_pause(a):
    return _call("POST", f"/job/{a['job_id']}/live/pause", form={"on": "1" if _bool(a.get("on", True)) else "0"})


@action("set_when_done", "POST", "/jobs/{job_id}/live/when-done", "jobs.run", "Aufgaben",
        "„Wenn fertig“ für den laufenden Lauf: leer = nichts, sonst eine Abschluss-Aktion wie bei der Aufgabe (z. B. nas_sleep, "
        "nas_shutdown, wol_sleep, local_sleep, local_shutdown). Braucht zusätzlich jobs.scripts.",
        dict(JID, action=S(STR)), ["job_id"])
def a_when_done(a):
    return _call("POST", f"/job/{a['job_id']}/live/when-done", form={"action": a.get("action") or ""})


# ================================================================= Favoriten
@action("list_favorites", "GET", "/favorites", "jobs.view", "Aufgaben",
        "Angeheftete Aufgaben (Favoriten) des Benutzers bzw. API-Keys mit Status.", ro=True)
def a_favs(a):
    import routes161
    return {"favorites": routes161.fav_rows()}


@action("set_favorite", "POST", "/jobs/{job_id}/favorite", "jobs.view", "Aufgaben",
        "Aufgabe oben im Dashboard anheften (on=true) oder lösen (on=false).", dict(JID, on=S(BOOL)), ["job_id", "on"])
def a_fav(a):
    return _call("POST", f"/job/{a['job_id']}/favorite", form={"on": "1" if _bool(a.get("on")) else "0"})


# ================================================================= Einblicke
@action("get_diagram", "GET", "/insights/diagram", "jobs.view", "Einblicke",
        "Daten des Diagramms: sources, targets und jobs (id, name, src, dst, after = Kette, groups, status, running).", ro=True)
def a_diagram(a):
    import routes161
    return core().insights.diagram(set(routes161._visible_jobs()))


@action("get_remote_health", "GET", "/remotes/health", "remotes.view", "Speicherorte",
        "Gesundheit je Speicherort: avail (% erreichbar), avg_ms, last, failures (abgebrochene Läufe), days, recent.",
        {"days": S(INT, "1–30, Standard 7")}, ro=True)
def a_health(a):
    return core().insights.health_view(core()._int(a.get("days"), 7, 1, 30), visible=g.access.remote_ok)


@action("probe_remote_health", "POST", "/remotes/health/probe", "remotes.test", "Speicherorte",
        "Erreichbarkeit und Antwortzeit jetzt messen (ein Speicherort oder alle).", {"remote": S(STR)})
def a_probe(a):
    return _call("POST", "/remotes/health/probe", form={"remote": a.get("remote") or ""})


@action("get_job_trends", "GET", "/jobs/{job_id}/trends", "jobs.logs", "Aufgaben",
        "Verlaufskurven einer Aufgabe: points (start, duration, bytes, copied, deleted, errors, status), Mittelwerte, ok_rate, "
        "dazu forecast (Speicherplatz-Vorhersage).", dict(JID, limit=S(INT), with_dry=S(BOOL)), ["job_id"], ro=True)
def a_trends(a):
    j = _job(a)
    c = core()
    d = c.insights.trends(a["job_id"], j, c._int(a.get("limit"), 100, 5, 500), _bool(a.get("with_dry", False)))
    return dict(d, forecast=c.insights.forecast(a["job_id"], j))


@action("get_timeline", "GET", "/timeline", None, "Einblicke",
        "Ereignis-Zeitleiste: Läufe, Anmeldungen, Änderungen, Updates und Meldungen (je nach Recht), neueste zuerst.",
        {"kinds": S(STRS["type"], items=STRS["items"], description="run, login, change, update, notice"), "job_id": S(STR),
         "q": S(STR), "from": S(STR, "JJJJ-MM-TT"), "to": S(STR, "JJJJ-MM-TT"), "limit": S(INT)}, ro=True)
def a_timeline(a):
    c = core()
    kinds = [k for k in (a.get("kinds") or []) if k in c.insights.TL_KINDS] or list(c.insights.TL_KINDS)
    return {"items": c.insights.timeline(g.access, kinds, a.get("job_id", ""), a.get("q", ""), a.get("from", ""), a.get("to", ""),
                                         c._int(a.get("limit"), 300, 10, 2000))}


# ================================================================= Dateien
@action("search_files", "GET", "/files/search", "files.view", "Dateien",
        "Im Datei-Index suchen (Teilwort, * und ? als Platzhalter). Liefert loc, path, name, folder, size, mtime, dir.",
        {"q": S(STR), "loc": S(STR), "kind": S(STR, enum=["all", "files", "dirs"]), "limit": S(INT)}, ["q"], ro=True)
def a_search(a):
    import routes161
    c = core()
    allowed = routes161._loc_ids()
    return {"results": c.filetools.search(a["q"], allowed, a.get("loc", ""), c._int(a.get("limit"), 500, 1, 5000), a.get("kind", "all")),
            "index": c.filetools.index_status(allowed)}


@action("rebuild_file_index", "POST", "/files/index/rebuild", "files.view", "Dateien",
        "Datei-Index eines Speicherorts (oder aller eingestellten) neu aufbauen (im Hintergrund).", {"loc": S(STR)})
def a_index(a):
    return _call("POST", "/files/index/rebuild", form={"loc": a.get("loc") or ""})


@action("update_file_index_settings", "PUT", "/files/index/settings", "system.settings", "Dateien",
        "Datei-Index einstellen: locs (Speicherorte), time (HH:MM, täglicher Neuaufbau), enabled, max (Einträge je Speicherort).",
        {"locs": STRS, "time": S(STR), "enabled": S(BOOL), "max": S(INT)})
def a_index_set(a):
    js = {k: a[k] for k in ("locs", "time", "enabled", "max") if k in a}
    return _call("POST", "/files/index/settings", js=js)


@action("scan_folder_sizes", "POST", "/files/treemap", "files.view", "Dateien",
        "Ordner-Größen (Kachelgrafik) ermitteln. Danach mit get_folder_sizes abholen.", {"loc": S(STR), "path": S(STR)}, ["loc"])
def a_tree_scan(a):
    return _call("POST", "/files/treemap/scan", form={"loc": a["loc"], "path": a.get("path", "")})


@action("get_folder_sizes", "GET", "/files/treemap", "files.view", "Dateien",
        "Ergebnis der Ordner-Größen: state (läuft|ok|fehler|none), tree {n, s (Bytes), f (Dateien), c (Unterordner)}.",
        {"loc": S(STR), "path": S(STR)}, ["loc"], ro=True)
def a_tree(a):
    r = gui("GET", f"/files/treemap.json?loc={_q(a['loc'])}&path={_q(a.get('path', ''))}", headers=JSON)
    done(r)
    return r["resp"].get_json(silent=True) or {}


@action("scan_cleanup", "POST", "/files/cleanup/scan", "files.delete", "Dateien",
        "Bereinigungs-Assistent: leere Ordner (empty), abgebrochene Übertragungen (partial) und Temp-Dateien (temp) suchen. "
        "Ändert nichts. Ergebnis mit get_cleanup.",
        {"loc": S(STR), "path": S(STR), "kinds": STRS, "min_age_h": S(INT)}, ["loc"])
def a_clean_scan(a):
    return _call("POST", "/files/cleanup/scan", js={k: a[k] for k in ("loc", "path", "kinds", "min_age_h") if k in a})


@action("get_cleanup", "GET", "/files/cleanup", "files.delete", "Dateien",
        "Ergebnis der Bereinigungs-Suche: state, items (path, kind, size, mtime).", {"loc": S(STR), "path": S(STR)}, ["loc"], ro=True)
def a_clean_get(a):
    r = gui("GET", f"/files/cleanup?loc={_q(a['loc'])}&path={_q(a.get('path', ''))}", headers=JSON)
    done(r)
    return r["resp"].get_json(silent=True) or {}


@action("delete_cleanup_items", "POST", "/files/cleanup/apply", "files.delete", "Dateien",
        "Gefundene Einträge der Bereinigung endgültig löschen: paths (aus get_cleanup) oder all=true. Nur nach Rückfrage beim Benutzer.",
        {"loc": S(STR), "path": S(STR), "paths": STRS, "all": S(BOOL)}, ["loc"])
def a_clean_apply(a):
    return _call("POST", "/files/cleanup/apply", js={k: a[k] for k in ("loc", "path", "paths", "all") if k in a})


@action("purge_old_run_logs", "POST", "/files/cleanup/logs", "system.settings", "Dateien",
        "Lauf-Logs von MirrorSync löschen, die älter als days Tage sind.", {"days": S(INT)}, ["days"])
def a_clean_logs(a):
    return _call("POST", "/files/cleanup/logs", form={"days": str(a["days"])})


@action("create_upload_link", "POST", "/files/upload-links", "files.share", "Dateien",
        "Freigabelink zum Hochladen in einen Ordner (ohne Anmeldung, Ordnerinhalt bleibt unsichtbar, nichts wird überschrieben). "
        "Braucht zusätzlich files.edit. duration z. B. 24h, 7d, 30d.",
        {"loc": S(STR), "path": S(STR), "duration": S(STR), "max_uploads": S(INT), "max_mb": S(INT), "password": S(STR), "note": S(STR)},
        ["loc", "path"])
def a_upload_link(a):
    return _call("POST", "/files/share-upload", js={k: a[k] for k in ("loc", "path", "duration", "max_uploads", "max_mb", "password", "note")
                                                    if k in a})


# ================================================================= Vorlagen, Filter-Tester, Warteschlange
@action("list_job_templates", "GET", "/job-templates", "jobs.create", "Aufgaben",
        "Aufgaben-Vorlagen (eingebaute und eigene) mit den enthaltenen Feldern. Neue Aufgabe daraus: create_job mit template.", ro=True)
def a_tpls(a):
    return {"templates": core().plus.templates_view()}


@action("save_job_template", "POST", "/jobs/{job_id}/template", "jobs.create", "Aufgaben",
        "Einstellungen einer Aufgabe (ohne Quelle, Ziel, Passwörter, Skripte) als Vorlage speichern.", dict(JID, name=S(STR)), ["job_id"])
def a_tpl_save(a):
    return _call("POST", f"/job/{a['job_id']}/save-template", form={"name": a.get("name") or ""})


@action("delete_job_template", "DELETE", "/job-templates/{template_id}", "jobs.create", "Aufgaben",
        "Eigene Aufgaben-Vorlage löschen.", {"template_id": S(STR)}, ["template_id"])
def a_tpl_del(a):
    return _call("POST", f"/templates/jobs/{a['template_id']}/delete")


@action("test_filters", "POST", "/jobs/filter-test", "jobs.preview", "Aufgaben",
        "Dateifilter testen: Welche Pfade nimmt eine Aufgabe mit? Mit job_id (gespeicherte Filter) oder source/excludes/min_size/"
        "max_size. paths = Liste oder Zeilen, from_source=true liest die echte Quelle.",
        {"job_id": S(STR), "source": S(STR), "excludes": S(STR), "min_size": S(STR), "max_size": S(STR), "paths": STRS, "from_source": S(BOOL)})
def a_ftest(a):
    form = {k: a[k] for k in ("job_id", "source", "excludes", "min_size", "max_size") if a.get(k)}
    form["paths"] = "\n".join(a.get("paths") or [])
    if _bool(a.get("from_source", False)):
        form["from_source"] = "1"
    return _call("POST", "/jobs/filter-test", form=form)


@action("move_in_queue", "POST", "/queue/{job_id}/move", "jobs.run", "Aufgaben",
        "Wartende Aufgabe in der Warteschlange verschieben: action top|up|down|bottom oder prio mit prio high|normal|low.",
        dict(JID, action=S(STR, enum=["top", "up", "down", "bottom", "prio"]), prio=S(STR, enum=["high", "normal", "low"])),
        ["job_id", "action"])
def a_qmove(a):
    return _call("POST", f"/queue/{a['job_id']}/move", form={"action": a["action"], "prio": a.get("prio") or ""})


@action("reset_selfheal", "POST", "/jobs/{job_id}/heal-reset", "jobs.edit", "Aufgaben",
        "Selbstheilung einer Aufgabe zurücksetzen (zusätzliche Timeouts/Einzel-Upload wieder weg).", JID, ["job_id"])
def a_heal(a):
    return _call("POST", f"/job/{a['job_id']}/heal-reset")


@action("cancel_start_condition", "POST", "/jobs/{job_id}/cond-cancel", "jobs.run", "Aufgaben",
        "Warten auf eine Startbedingung (Ziel erreichbar, Netz, Wartungsfenster, Akku) abbrechen.", JID, ["job_id"])
def a_cond_cancel(a):
    return _call("POST", f"/job/{a['job_id']}/cond-cancel")


@action("force_start_condition", "POST", "/jobs/{job_id}/cond-force", "jobs.run", "Aufgaben",
        "Aufgabe trotz nicht erfüllter Startbedingung jetzt starten.", JID, ["job_id"])
def a_cond_force(a):
    return _call("POST", f"/job/{a['job_id']}/cond-force")


# ================================================================= Speicherorte: Wartungsfenster
@action("set_remote_maintenance", "PUT", "/remotes/{name}/maintenance", "remotes.edit", "Speicherorte",
        "Wartungsfenster eines Speicherorts: windows [{start HH:MM, end HH:MM, days [0..6]}] (leer = keins), mode wait|skip.",
        {"name": S(STR), "windows": {"type": "array", "items": {"type": "object"}}, "mode": S(STR, enum=["wait", "skip"])}, ["name"])
def a_maint(a):
    return _call("POST", f"/remotes/{a['name']}/maint", js={"windows": a.get("windows") or [], "mode": a.get("mode") or "wait"})


# ================================================================= Einstellungen
@action("get_automation_settings", "GET", "/settings/automation", "system.settings", "Einstellungen",
        "Abläufe und Glocke: dest_lock, battery_mode (off|wait|pause), remote_health_every, bell_keep_days, preview_max_mb, "
        "cond_retry, cond_max_wait.", ro=True)
def a_auto_get(a):
    import routes161
    return dict(routes161.auto_settings(), on_battery=core().plus.on_battery())


@action("update_automation_settings", "PUT", "/settings/automation", "system.settings", "Einstellungen",
        "Abläufe und Glocke ändern (nur angegebene Felder).",
        {"dest_lock": S(BOOL), "battery_mode": S(STR, enum=["off", "wait", "pause"]), "remote_health_every": S(INT),
         "bell_keep_days": S(INT), "preview_max_mb": S(INT), "cond_retry": S(INT), "cond_max_wait": S(INT)})
def a_auto_set(a):
    import routes161
    cur = dict(routes161.auto_settings())
    cur.update({k: a[k] for k in cur if k in a})
    form = {k: (bool(v) if k == "dest_lock" else str(v)) for k, v in cur.items() if k != "selfheal_default"}
    r = gui("POST", "/settings/automation", form=form)
    done(r)
    return dict(routes161.auto_settings(), ok=True)


@action("get_assist_config", "GET", "/settings/mqtt/assist", "system.settings", "Einstellungen",
        "Home Assistant Assist: Sätze (custom_sentences) und intent_script für die Sprachsteuerung über MQTT.",
        {"lang": S(STR, enum=["de", "en", "es", "fr", "it"])}, ro=True)
def a_assist(a):
    r = gui("GET", "/settings/mqtt/assist?lang=" + _q(a.get("lang") or ""), headers=JSON)
    done(r)
    return r["resp"].get_json(silent=True) or {}


@action("send_summary", "POST", "/settings/summary/send", "notify.edit", "Benachrichtigungen",
        "Morgen-Zusammenfassung jetzt senden (Läufe der letzten Nacht und vorgemerkte Meldungen).")
def a_summary(a):
    return _call("POST", "/settings/summary/send")


@action("test_notify_rules", "POST", "/notify/rules/test", "notify.view", "Benachrichtigungen",
        "Hätten diese Regeln beim letzten Lauf ausgelöst? Prüft gegen den letzten Lauf jeder sichtbaren Aufgabe (oder job_id). "
        "Ohne rules: die gespeicherten globalen Regeln.", {"rules": RULES, "job_id": S(STR)})
def a_rules_test(a):
    rules = a.get("rules")
    if rules is None:
        rules = core().load_settings().get("notify_rules") or []
    return _call("POST", "/notify/rules/test", js={"rules": rules, "job_id": a.get("job_id") or ""})


# ================================================================= Programme: rsync und restic
@action("check_job_engine", "POST", "/jobs/engine-check", "jobs.preview", "Aufgaben",
        "„Ziel prüfen“: Kann das gewählte Programm (engine auto|rclone|rsync|restic) die Aufgabe ausführen? rsync: SSH-Zugang und "
        "rsync auf dem Server; restic: Repository vorhanden, Passwort stimmt. Mit job_id (gespeicherte Aufgabe) oder source/dest/engine/direction.",
        {"job_id": S(STR), "source": S(STR), "dest": S(STR), "engine": S(STR, enum=["auto", "rclone", "rsync", "restic"]),
         "direction": S(STR, enum=["mirror", "bisync", "backup"]), "restic_pw": S(STR)})
def a_engine_check(a):
    js = {k: a[k] for k in ("job_id", "source", "dest", "engine", "direction", "restic_pw") if a.get(k)}
    return _call("POST", "/jobs/engine-check", js=js)


@action("list_snapshots", "GET", "/jobs/{job_id}/snapshots", "jobs.restore", "Aufgaben",
        "restic-Snapshots einer Sicherung mit Versionen: id, time, paths, files, bytes, added (neueste zuerst).", JID, ["job_id"], ro=True)
def a_snaps(a):
    r = gui("GET", f"/job/{a['job_id']}/snapshots", headers=JSON)
    done(r)
    return r["resp"].get_json(silent=True) or {}


@action("browse_snapshot", "GET", "/jobs/{job_id}/snapshots/{snap}/ls", "jobs.restore", "Aufgaben",
        "Ordner in einem restic-Snapshot auflisten (snap = id oder latest, path = absoluter Pfad wie in der Quelle).",
        dict(JID, snap=S(STR), path=S(STR)), ["job_id", "snap"], ro=True)
def a_snap_ls(a):
    r = gui("GET", f"/job/{a['job_id']}/snapshots/ls?snap={_q(a['snap'])}&path={_q(a.get('path') or '/')}", headers=JSON)
    done(r)
    return r["resp"].get_json(silent=True) or {}


@action("restore_snapshot", "POST", "/jobs/{job_id}/snapshots/{snap}/restore", "jobs.restore", "Aufgaben",
        "restic-Snapshot (ganz oder nur include-Pfade) in einen lokalen Ordner target zurückholen. Läuft im Hintergrund, die Glocke "
        "meldet das Ende. Überschreibt Dateien mit gleichem Namen im Zielordner: nur nach Rückfrage beim Benutzer.",
        dict(JID, snap=S(STR), target=S(STR), include=STRS), ["job_id", "snap", "target"])
def a_snap_restore(a):
    return _call("POST", f"/job/{a['job_id']}/snapshots/restore",
                 js={"snap": a["snap"], "target": a["target"], "include": a.get("include") or []})


def _q(v):
    from urllib.parse import quote
    return quote(str(v or ""), safe="")


# ================================================================= Statusseite ohne Login und Lauf-Vorhersage (seit 1.61.4)
STATUS_PROPS = {"enabled": S(BOOL, "Statusseite eingeschaltet"), "lan_only": S(BOOL, "nur aus dem eigenen Netz (private Adressen)"),
                "refresh": S(INT, "neu laden alle … Sekunden (5–3600)"), "show_remotes": S(BOOL, "Erreichbarkeit der Speicherorte zeigen"),
                "jobs": STRS, "title": S(STR, "Überschrift (leer = MirrorSync)"),
                "theme": S(STR, enum=["auto", "light", "dark"]), "lang": S(STR, "Sprache der Seite (leer = Systemsprache)")}


@action("get_status_page", "GET", "/settings/statuspage", "system.statuspage", "Einstellungen",
        "Statusseite ohne Login (schreibgeschützt, z. B. Webseiten-Karte in Home Assistant oder Kiosk): enabled, url (geheimer "
        "Link mit Token), lan_only, refresh, show_remotes, jobs (IDs, leer = alle), title, theme, lang.", ro=True)
def a_status_get(a):
    return dict(core().statuspage.public_conf(), ok=True)


@action("update_status_page", "PUT", "/settings/statuspage", "system.statuspage", "Einstellungen",
        "Statusseite ein- oder ausschalten und einstellen (nur angegebene Felder). Beim ersten Einschalten entsteht der geheime Link.",
        STATUS_PROPS)
def a_status_set(a):
    keys = {"enabled": "status_page", "lan_only": "status_lan_only", "refresh": "status_refresh", "show_remotes": "status_remotes",
            "jobs": "status_jobs", "title": "status_title", "theme": "status_theme", "lang": "status_lang"}
    js = {keys[k]: (str(v) if k == "refresh" else v) for k, v in a.items() if k in keys}
    return _call("POST", "/settings/statuspage", js=js)


@action("renew_status_page_link", "POST", "/settings/statuspage/token", "system.statuspage", "Einstellungen",
        "Neuen geheimen Link für die Statusseite erzeugen. Der alte funktioniert danach nicht mehr (auch nicht in Home Assistant): "
        "nur nach Rückfrage beim Benutzer.")
def a_status_token(a):
    return _call("POST", "/settings/statuspage/token")


@action("get_status_page_data", "GET", "/settings/statuspage/data", "system.statuspage", "Einstellungen",
        "Inhalt der Statusseite wie ohne Login: overall (green|yellow|red), counts, jobs (Ampel, letzter und nächster Lauf, "
        "Fortschritt, Vorhersage), remotes (Erreichbarkeit), maintenance.", ro=True)
def a_status_data(a):
    return dict(core().statuspage.data(), ok=True)


@action("get_run_forecast", "GET", "/jobs/{job_id}/run-forecast", "jobs.view", "Aufgaben",
        "Lauf-Vorhersage aus früheren erfolgreichen Läufen: duration (s, Median), duration_low/high, bytes, bytes_low/high, files, "
        "runs (Grundlage), confidence (high|medium|low), longer_gap (letzter Lauf länger her als üblich), text.", JID, ["job_id"], ro=True)
def a_run_forecast(a):
    j = _job(a)
    return dict(core().runforecast.run_forecast(j), ok=True, job_id=a["job_id"], name=j.get("name", a["job_id"]))


# ================================================================= 1.62.0: Tags, Notfallblatt, App verbinden
@action("list_tags", "GET", "/tags", "jobs.view", "Aufgaben",
        "Alle Tags der sichtbaren Aufgaben und Speicherorte mit Farbe: tag, color (Farbname), auto (keine eigene Farbe), hex, "
        "jobs (Namen), remotes (Namen). Farben: red, orange, amber, green, teal, blue, indigo, purple, pink, grey.", ro=True)
def a_list_tags(a):
    return {"tags": core().features162.tag_overview(), "palette": core().features162.PALETTE}


@action("update_tag_colors", "PATCH", "/tags", "jobs.tags", "Aufgaben",
        "Farben von Tags festlegen. colors = {Tag: Farbe}, Farbe aus red, orange, amber, green, teal, blue, indigo, purple, pink, "
        "grey oder auto (automatische Farbe). Gilt für Aufgaben und Speicherorte. Tags selbst vergibt man mit update_job bzw. "
        "update_remote (tags).",
        {"colors": {"type": "object", "description": "z. B. {\"Familie\": \"pink\", \"Fotos\": \"auto\"}"}}, ["colors"])
def a_update_tag_colors(a):
    if not isinstance(a.get("colors"), dict):
        raise ApiError(400, core().i18n.t("colors muss ein Objekt sein."))
    err = core().features162.set_tag_colors(a["colors"], g.user)
    if err:
        raise ApiError(400, err)
    return {"ok": True, "tags": core().features162.tag_overview()}


@action("get_emergency_sheet", "GET", "/emergency-sheet", "jobs.emergency", "Aufgaben",
        "Notfallblatt als PDF: Wiederherstellungs-Anleitung, um ohne MirrorSync an die Daten zu kommen (je Aufgabe: Art, Quelle, "
        "Ziel, Zugriff per Explorer/Finder/SFTP/rclone, crypt- und restic-Befehle; je Speicherort: Protokoll, Adresse, Benutzer, "
        "rclone-Befehl zum Neueinrichten). Enthält keine Passwörter. REST liefert die PDF-Datei, MCP pdf_base64 mit Dateiname.",
        {"job_ids": {"description": "Liste von Aufgaben-IDs oder kommagetrennt; leer = alle sichtbaren"},
         "all_remotes": S(BOOL, "auch Speicherorte ohne gewählte Aufgabe aufnehmen"),
         "blanks": S(BOOL, "Leerzeilen für Passwörter und Notizen (Standard true)")}, ro=True)
def a_emergency_sheet(a):
    import base64
    from flask import Response
    c = core()
    ids = c.features162.parse_job_ids(a.get("job_ids"))
    if ids:
        for jid in ids:
            _job({"job_id": jid})
    pdf = c.features162.emergency_pdf(ids, all_remotes=_bool(a.get("all_remotes", False)), blanks=_bool(a.get("blanks", True)))
    c.audit_add("job", "Notfallblatt erstellt", ", ".join(sorted(ids)) if ids else c.i18n.t("alle Aufgaben"))
    name = c.features162.emergency_filename()
    if a.get("_mcp"):
        return {"filename": name, "size": len(pdf), "pdf_base64": base64.b64encode(pdf).decode()}
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@action("get_app_connect", "POST", "/app-connect", None, "System",
        "QR-Code zum Verbinden der Android-App: link (mirrorsync://connect?url=…[&key=…]) und qr_svg. url = Adresse, unter der "
        "das Handy MirrorSync erreicht (Standard: öffentliche Adresse bzw. die aufgerufene). with_key=true legt einen neuen API-Key "
        "für die Benachrichtigungen der App an (Recht system.api, role Standard viewer) und steckt ihn in den Link; er wird nur "
        "einmal ausgegeben.",
        {"url": S(STR), "with_key": S(BOOL), "role": S(STR, "Rolle des neuen Keys, Standard viewer (Nur lesen)")})
def a_app_connect(a):
    import re as _re
    c = core()
    f = c.features162
    url = str(a.get("url") or f.server_url()).strip().rstrip("/")
    if not _re.match(r"^https?://[^\s/]+", url):
        raise ApiError(400, c.i18n.t("Adresse ungültig. Beispiel: https://sync.example.com oder http://192.168.1.10:8080"))
    token = None
    if _bool(a.get("with_key", False)):
        need("system.api")
        token, err = f.create_app_key(a.get("role") or "viewer", g.user)
        if err:
            raise ApiError(400, err)
    link = f.app_link(url, token or "")
    out = {"ok": True, "url": url, "link": link, "qr_svg": f.qr_svg(link), "with_key": bool(token)}
    if token:
        out["key"] = token
    return out
