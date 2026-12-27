"""Seiten und Aktionen der Funktionen aus 1.61.0: Glocke, Live-Grafik, Favoriten, Schnellansicht, Diagramm,
Speicherort-Gesundheit, Verlaufskurven, Zeitleiste, Kachelgrafik, Dateivorschau, Dateisuche, Bereinigung, Vorlagen,
Filter-Tester, Warteschlange, Selbstheilung, Startbedingungen, Wartungsfenster, HA Assist und Einstellungen."""
import json
import re
import subprocess
import time

from flask import Response, abort, g, jsonify, redirect, request, session

core = None


def _json():
    return request.headers.get("Accept", "").startswith("application/json") or bool(g.get("bridge"))


def _args():
    a = request.get_json(silent=True)
    return a if isinstance(a, dict) else request.form.to_dict()


def _t(x, *a):
    return core.i18n.t(x, *a)


def _visible_jobs():
    return {jid: j for jid, j in core.load_jobs().items() if g.access.job_ok(jid, j)}


def _job_or_404(job_id):
    j = core.load_jobs().get(job_id)
    if not j or not g.access.job_ok(job_id, j):
        abort(404)
    return j


def _loc_ids():
    try:
        return [x["id"] for x in core.filemgr.locations()]
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- Favoriten (je Benutzer bzw. API-Key)
def favorites(user=None):
    raw = core.DB.meta("fav:" + (user or g.user or ""))
    try:
        v = json.loads(raw) if raw else []
    except ValueError:
        v = []
    return [x for x in v if isinstance(x, str)]


def fav_rows():
    """Favoriten mit Name und Status fuer Dashboard und Schnellansicht."""
    if not g.get("user") or not g.access.has("jobs.view"):
        return []
    jobs = core.load_jobs()
    out = []
    for jid in favorites():
        j = jobs.get(jid)
        if j and g.access.job_ok(jid, j):
            out.append({"id": jid, "name": j.get("name", jid), "running": jid in core._running, "status": j.get("last_status") or "",
                        "last_run": j.get("last_run") or "", "queued": core.queue_pos(jid), "paused": bool(core.is_paused(j))})
    return out


def set_favorite(job_id, on, user=None):
    fav = [x for x in favorites(user) if x != job_id]
    if on:
        fav.append(job_id)
    core.DB.set_meta("fav:" + (user or g.user or ""), json.dumps(fav[:50]))
    return fav


# ---------------------------------------------------------------- Einstellungen (Abläufe und Glocke)
AUTO_DEFAULTS = {"dest_lock": True, "battery_mode": "off", "remote_health_every": "15", "bell_keep_days": "30", "preview_max_mb": "50",
                 "cond_retry": "15", "cond_max_wait": "12", "selfheal_default": True}


def auto_settings(s=None):
    s = s or core.load_settings()
    return {k: s.get(k, d) for k, d in AUTO_DEFAULTS.items()}


def save_auto(s, f):
    """Formular „Abläufe“ pruefen und in s uebernehmen. Fehlertext oder None."""
    def num(k, lo, hi, msg):
        v = str(f.get(k, s.get(k, AUTO_DEFAULTS[k])) or "").strip()
        if not v.isdigit() or not lo <= int(v) <= hi:
            raise ValueError(msg)
        return str(int(v))
    try:
        upd = {"dest_lock": "dest_lock" in f,
               "battery_mode": f.get("battery_mode") if f.get("battery_mode") in ("off", "wait", "pause") else "off",
               "remote_health_every": num("remote_health_every", 0, 1440, "Gesundheit messen: 0 (aus) bis 1440 Minuten."),
               "bell_keep_days": num("bell_keep_days", 1, 365, "Glocke: Meldungen 1 bis 365 Tage behalten."),
               "preview_max_mb": num("preview_max_mb", 1, 2048, "Dateivorschau: 1 bis 2048 MB."),
               "cond_retry": num("cond_retry", 5, 720, "Neuer Versuch nach: 5 bis 720 Minuten."),
               "cond_max_wait": num("cond_max_wait", 1, 168, "Höchstens warten: 1 bis 168 Stunden.")}
    except ValueError as e:
        return _t(str(e))
    s.update(upd)
    return None


def register(app, core_module):
    global core
    core = core_module
    core.ENDPOINT_PERMS.update({
        "bell_list": None, "bell_read": None, "bell_delete": None, "bell_page": None,
        "live_page": "jobs.logs", "live_json": "jobs.logs", "live_pause": "jobs.run", "live_when_done": "jobs.run",
        "fav_toggle": "jobs.view", "quick_page": None, "diagram_page": "jobs.view", "health_page": "remotes.view",
        "health_probe": "remotes.test", "trends_page": "jobs.logs", "timeline_page": None, "insights_page": None,
        "treemap_page": "files.view", "treemap_scan": "files.view", "treemap_json": "files.view", "file_view": "files.view",
        "search_page": "files.view", "index_rebuild": "files.view", "index_settings": "system.settings",
        "cleanup_page": "files.delete", "cleanup_scan": "files.delete", "cleanup_apply": "files.delete", "cleanup_logs": "system.settings",
        "templates_page": "jobs.create", "template_save": "jobs.create", "template_delete": "jobs.create",
        "filter_test": "jobs.preview", "queue_move": "jobs.run", "heal_reset": "jobs.edit", "cond_cancel": "jobs.run",
        "cond_force": "jobs.run", "remote_maint": "remotes.edit", "assist_page": "system.settings", "auto_settings_page": "system.settings",
        "summary_send": "notify.edit", "forecast_json": "jobs.view", "rules_meta": None, "rules_test": None,
        "engine_check": "jobs.preview", "snapshots_page": "jobs.restore", "snapshots_ls": "jobs.restore",
        "snapshot_download": "jobs.restore", "snapshot_restore": "jobs.restore"})

    # ============================================================ Programm der Aufgabe: Ziel prüfen, restic-Snapshots
    @app.post("/jobs/engine-check")
    def engine_check():
        a = _args()
        jid = a.get("job_id") or ""
        old = {}
        if jid:
            old = _job_or_404(jid)
        job = dict(old)
        for k in ("source", "dest", "include_source_dir", "encrypt", "engine", "direction", "selection"):
            if k in a:
                job[k] = a[k]
        job["include_source_dir"] = str(job.get("include_source_dir") or "").lower() in ("1", "on", "true")
        job["encrypt"] = str(job.get("encrypt") or "").lower() in ("1", "on", "true") if not isinstance(job.get("encrypt"), bool) else job["encrypt"]
        if job.get("direction") == "backup":
            job["direction"], job["engine"] = "mirror", "restic"
        if a.get("restic_pw"):
            rc, ob = core.rclone("obscure", a["restic_pw"], timeout=15)
            job["restic_pw"] = ob.strip() if rc == 0 else ""
        job["_id"] = jid or "neu"
        if not job.get("source") or not job.get("dest"):
            return jsonify({"ok": False, "error": _t("Bitte Quelle und Ziel angeben.")}), 400
        eng, res = core.engines.check(job)
        checked = eng == "rsync" and all(x["ok"] for x in res)
        if checked and jid:
            core.update_job(jid, rsync_checked=True)
        return jsonify({"ok": True, "engine": eng, "results": res, "rsync_checked": checked})

    def _restic_job(job_id):
        j = _job_or_404(job_id)
        if core.engines.engine_of(j) != "restic":
            abort(404)
        return dict(j, _id=job_id)

    @app.get("/job/<job_id>/snapshots")
    def snapshots_page(job_id):
        j = _restic_job(job_id)
        err, rows = None, []
        try:
            rows = core.engines.snapshots(j)
        except Exception as e:  # noqa: BLE001
            err = str(e)
        if _json():
            return (jsonify({"ok": False, "error": err}), 400) if err else jsonify({"ok": True, "snapshots": rows})
        return core.render_template("snapshots.html", job_id=job_id, job=j, rows=rows, err=err,
                                    msg=session.pop("flash", None), ferr=session.pop("flash_err", None),
                                    restore_to=(core.engines.split(j["source"])[1].rstrip("/") + ".wiederhergestellt"))

    @app.get("/job/<job_id>/snapshots/ls")
    def snapshots_ls(job_id):
        j = _restic_job(job_id)
        try:
            items = core.engines.ls(j, request.args.get("snap", "latest"), request.args.get("path", "/"))
        except Exception as e:  # noqa: BLE001
            return jsonify({"ok": False, "error": str(e)}), 400
        return jsonify({"ok": True, "items": items})

    @app.get("/job/<job_id>/snapshots/download")
    def snapshot_download(job_id):
        j = _restic_job(job_id)
        path = request.args.get("path", "")
        if not path or path.endswith("/"):
            abort(400)
        try:
            p = core.engines.dump(j, request.args.get("snap", "latest"), path)
        except ValueError:
            abort(400)
        core.audit_add("file", "Datei aus Snapshot heruntergeladen", j.get("name", job_id), detail=path)

        def gen():
            try:
                for chunk in iter(lambda: p.stdout.read(1 << 16), b""):
                    yield chunk
            finally:
                p.stdout.close()
                p.wait()
        name = path.rstrip("/").rsplit("/", 1)[-1].replace('"', "")
        return Response(gen(), mimetype="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''" + core.urllib.parse.quote(name)})

    @app.post("/job/<job_id>/snapshots/restore")
    def snapshot_restore(job_id):
        j = _restic_job(job_id)
        a = _args()
        snap, target = a.get("snap") or "latest", (a.get("target") or "").strip()
        inc = a.get("include") or []
        if isinstance(inc, str):
            inc = [x.strip() for x in inc.splitlines() if x.strip()]
        r, p = core.engines.split(target)
        if r or not p.startswith("/"):
            msg = _t("restic stellt nur in einen lokalen Ordner wieder her (z. B. /data/wiederhergestellt).")
            if _json():
                return jsonify({"ok": False, "error": msg}), 400
            session["flash_err"] = msg
            return redirect(f"/job/{job_id}/snapshots")
        user = g.user

        def work():
            try:
                rc, out = core.engines.restore(j, snap, p, inc)
            except Exception as e:  # noqa: BLE001
                rc, out = 1, str(e)
            core.bell.add("restore", core.i18n.t("Wiederherstellung aus Snapshot {0}", snap, lang=core.i18n.default_lang),
                          body=(out or "").strip()[-400:], job=job_id, link=f"/job/{job_id}/snapshots", level="ok" if rc == 0 else "err")
        import threading
        threading.Thread(target=work, daemon=True).start()
        core.audit_add("restore", "Snapshot wird wiederhergestellt", j.get("name", job_id), detail=f"{snap} → {p}" + (f" ({', '.join(inc[:5])})" if inc else ""), user=user)
        msg = _t("Wiederherstellung läuft im Hintergrund. Die Glocke meldet, wenn sie fertig ist.")
        if _json():
            return jsonify({"ok": True, "message": msg, "target": p})
        session["flash"] = msg
        return redirect(f"/job/{job_id}/snapshots")

    # ============================================================ Benachrichtigungs-Regeln: Auswahllisten und Test
    @app.get("/notify/rules/meta")
    def rules_meta():
        ev = [{"id": k, "label": _t(v.get("label", k))} for k, v in core.msgtpl.EVENTS.items()
              if k not in ("run_ok", "run_fail", "test", "report", "summary")]
        jobs = sorted(({"id": jid, "name": j.get("name", jid)} for jid, j in _visible_jobs().items()), key=lambda x: x["name"].lower())
        groups = [{"id": gid, "name": gr.get("name", gid)} for gid, gr in (core.group_store.load() or {}).items()] \
            if g.access.has("jobs.view") else []
        remotes = [x["name"] for x in core.list_remotes() if g.access.remote_ok(x["name"])] if g.access.has("remotes.view") else []
        return jsonify({"ok": True, "events": ev, "jobs": jobs, "groups": groups, "remotes": remotes})

    @app.post("/notify/rules/test")
    def rules_test():
        """Haette die Regel beim letzten Lauf ausgeloest? Prueft gegen den letzten Lauf jeder (oder einer) Aufgabe."""
        a = _args()
        raw = a.get("rules")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw or "[]")
            except ValueError:
                raw = []
        rules = core.notify.clean_rules(raw if isinstance(raw, list) else [])
        jobs = _visible_jobs()
        jid = a.get("job_id") or ""
        if jid:
            jobs = {jid: jobs[jid]} if jid in jobs else {}
        out = []
        for k, j in sorted(jobs.items(), key=lambda kv: kv[1].get("name", "").lower()):
            hist = j.get("history") or []
            if not hist:
                continue
            h = hist[0]
            info = core.rule_info(k, j, h.get("status"), h.get("duration", 0), h.get("dry_run"), None, h.get("mode") or "full", entry=h)
            try:
                now = time.strptime(h.get("start", ""), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                now = None
            act, chans, rule = core.notify.decide(rules, info, now=now, throttle=False)
            out.append({"job_id": k, "job": j.get("name", k), "start": h.get("start", ""), "status": h.get("status"),
                        "action": act or "none", "rule": rules.index(rule) + 1 if rule else 0, "channels": chans})
            if len(out) >= 100:
                break
        return jsonify({"ok": True, "results": out})

    # ============================================================ Glocke
    @app.get("/bell")
    def bell_list():
        lim = core._int(request.args.get("limit"), 50, 1, 500)
        rows, unread = core.bell.items(g.user, g.access, lim, request.args.get("unread") in ("1", "true"))
        for r in rows:
            r["title"] = core.i18n.translate(r["title"]) if r["title"] else ""
            r.pop("data", None)
        return jsonify({"ok": True, "unread": unread, "items": rows})

    @app.get("/notifications")
    def bell_page():
        rows, unread = core.bell.items(g.user, g.access, 500)
        return core.render_template("bell.html", rows=rows, unread=unread)

    def _seqs(a):
        if a.get("all") in (True, "1", "true", "on") or a.get("seqs") in (None, "", []):
            return None if a.get("all") not in (None, "", False) or a.get("seqs") in (None, "") else []
        v = a.get("seqs")
        if isinstance(v, str):
            v = [x for x in re.split(r"[,\s]+", v) if x]
        return [int(x) for x in v if str(x).isdigit()]

    @app.post("/bell/read")
    def bell_read():
        a = _args()
        n = core.bell.mark_read(g.user, g.access, _seqs(a), read=str(a.get("read", "1")).lower() not in ("0", "false"))
        if _json():
            return jsonify({"ok": True, "changed": n, "unread": core.bell.unread_count(g.user, g.access)})
        return redirect(core.safe_back(request.form.get("back"), "/notifications"))

    @app.post("/bell/delete")
    def bell_delete():
        n = core.bell.remove(g.user, g.access, _seqs(_args()))
        if _json():
            return jsonify({"ok": True, "removed": n, "unread": core.bell.unread_count(g.user, g.access)})
        return redirect(core.safe_back(request.form.get("back"), "/notifications"))

    # ============================================================ Live-Grafik
    @app.get("/job/<job_id>/live")
    def live_page(job_id):
        j = _job_or_404(job_id)
        return core.render_template("live.html", job_id=job_id, job=j, opts=core.plus.when_done_options(j),
                                    can_end=g.access.has("jobs.scripts"), forecast=core.runforecast.run_forecast(j))

    @app.get("/job/<job_id>/live.json")
    def live_json(job_id):
        _job_or_404(job_id)
        v = core.liveview.view(job_id, core._int(request.args.get("points"), 400, 20, 2000))
        if not v:
            return jsonify({"ok": True, "running": job_id in core._running, "active": False})
        return jsonify(dict(v, ok=True, active=True))

    @app.post("/job/<job_id>/live/pause")
    def live_pause(job_id):
        j = _job_or_404(job_id)
        h = core._running.get(job_id)
        if h is None:
            return jsonify({"ok": False, "error": _t("Die Aufgabe läuft gerade nicht.")}), 409
        on = str(_args().get("on", "1")).lower() not in ("0", "false", "off")
        core.liveview.set_paused(h, on)
        core.audit_add("run", "Lauf angehalten" if on else "Lauf fortgesetzt", j.get("name", job_id))
        return jsonify({"ok": True, "paused": on})

    @app.post("/job/<job_id>/live/when-done")
    def live_when_done(job_id):
        j = _job_or_404(job_id)
        act = str(_args().get("action") or "")
        allowed = [k for k, _ in core.plus.when_done_options(j)]
        if act not in allowed:
            return jsonify({"ok": False, "error": _t("Unbekannte Aktion.")}), 400
        if act not in ("", "none") and not g.access.has("jobs.scripts"):
            return jsonify({"ok": False, "error": _t("Dafür brauchst du das Recht „Skripte, Snapshots und Wake-on-LAN“.")}), 403
        if not core.liveview.set_when_done(job_id, act):
            return jsonify({"ok": False, "error": _t("Die Aufgabe läuft gerade nicht.")}), 409
        core.audit_add("run", "„Wenn fertig“ gewählt", j.get("name", job_id), detail=core.plus.after_label(act) if act else "wie in der Aufgabe")
        return jsonify({"ok": True, "when_done": act})

    # ============================================================ Favoriten und Schnellansicht
    @app.post("/job/<job_id>/favorite")
    def fav_toggle(job_id):
        _job_or_404(job_id)
        a = _args()
        on = job_id not in favorites() if a.get("on") in (None, "") else str(a.get("on")).lower() not in ("0", "false", "off")
        fav = set_favorite(job_id, on)
        if _json():
            return jsonify({"ok": True, "favorite": on, "favorites": fav})
        return redirect(core.safe_back(request.form.get("back"), "/"))

    @app.get("/quick")
    def quick_page():
        jobs = _visible_jobs() if g.access.has("jobs.view") else {}
        fav = [jid for jid in favorites() if jid in jobs]
        running = [jid for jid in core._running if jid in jobs]
        failed = [jid for jid, j in jobs.items() if j.get("last_status") in ("fehler", "abgebrochen")]
        rows, unread = core.bell.items(g.user, g.access, 15)
        prog = {}
        for jid in running:
            try:
                prog[jid] = core.mqttbridge.job_state(jid, jobs[jid], jobs)
            except Exception:  # noqa: BLE001
                prog[jid] = {}
        return core.render_template("quick.html", jobs=jobs, fav=fav, running=running, failed=failed, bell=rows, unread=unread,
                                    progress=prog)

    # ============================================================ Einblicke (Übersicht der neuen Ansichten)
    @app.get("/insights")
    def insights_page():
        return core.render_template("insights.html")

    @app.get("/diagram")
    def diagram_page():
        data = core.insights.diagram(set(_visible_jobs()))
        if _json():
            return jsonify(dict(data, ok=True))
        return core.render_template("diagram.html", data=data)

    @app.get("/remotes/health")
    def health_page():
        data = core.insights.health_view(core._int(request.args.get("days"), 7, 1, 30), visible=g.access.remote_ok)
        if _json():
            return jsonify(dict(data, ok=True))
        return core.render_template("health.html", data=data)

    @app.post("/remotes/health/probe")
    def health_probe():
        name = _args().get("remote") or ""
        if name:
            if not g.access.remote_ok(name):
                abort(404)
            res = [core.insights.probe_one(name)]
        else:
            res = [r for r in core.insights.probe_all(by=g.user) if g.access.remote_ok(r["remote"])]
        if _json():
            return jsonify({"ok": True, "results": res})
        session["flash"] = _t("{0} Speicherorte gemessen.", len(res))
        return redirect("/remotes/health")

    @app.get("/job/<job_id>/trends")
    def trends_page(job_id):
        j = _job_or_404(job_id)
        data = core.insights.trends(job_id, j, core._int(request.args.get("limit"), 100, 5, 500), request.args.get("dry") == "1")
        fc = core.insights.forecast(job_id, j)
        if _json():
            return jsonify(dict(data, ok=True, forecast=fc))
        return core.render_template("trends.html", job_id=job_id, job=j, data=data, forecast=fc)

    @app.get("/job/<job_id>/forecast")
    def forecast_json(job_id):
        j = _job_or_404(job_id)
        return jsonify({"ok": True, "forecast": core.insights.forecast(job_id, j)})

    @app.get("/timeline")
    def timeline_page():
        a = request.args
        kinds = [k for k in core.insights.TL_KINDS if a.get("k_" + k)] or list(core.insights.TL_KINDS)
        job = a.get("job", "")
        if job and not g.access.job_ok(job, core.load_jobs().get(job)):
            job = ""
        rows = core.insights.timeline(g.access, kinds, job, a.get("q", ""), a.get("from", ""), a.get("to", ""),
                                      core._int(a.get("limit"), 300, 10, 2000))
        if _json():
            return jsonify({"ok": True, "items": rows})
        return core.render_template("timeline.html", rows=rows, kinds=kinds, job=job, q=a.get("q", ""), dfrom=a.get("from", ""),
                                    dto=a.get("to", ""), jobs=sorted(_visible_jobs().items(), key=lambda kv: kv[1].get("name", "").lower()))

    # ============================================================ Kachelgrafik
    @app.get("/files/treemap")
    def treemap_page():
        return core.render_template("treemap.html", locations=core.filemgr.locations(), loc=request.args.get("loc", ""),
                                    path=request.args.get("path", ""))

    @app.post("/files/treemap/scan")
    def treemap_scan():
        a = _args()
        try:
            full, rel, disp = core.filemgr.resolve(a.get("loc"), a.get("path"))
        except core.filemgr.FileError as e:
            return core.filemgr._fail(e)
        st = core.filetools.tree_start(a.get("loc"), rel, full, by=g.user)
        return jsonify({"ok": True, "state": st.get("state")})

    @app.get("/files/treemap.json")
    def treemap_json():
        try:
            full, rel, disp = core.filemgr.resolve(request.args.get("loc"), request.args.get("path"))
        except core.filemgr.FileError as e:
            return core.filemgr._fail(e)
        st = core.filetools.tree_state(request.args.get("loc"), rel)
        if not st:
            return jsonify({"ok": True, "state": "none"})
        out = {k: v for k, v in st.items() if k not in ("cancel",)}
        return jsonify(dict(out, ok=True))

    # ============================================================ Dateivorschau
    @app.get("/files/view")
    def file_view():
        ft = core.filetools
        try:
            full, rel, disp = core.filemgr.resolve(request.args.get("loc"), request.args.get("path"))
            kind = ft.preview_kind(rel.rsplit("/", 1)[-1])
            if not kind:
                raise core.filemgr.FileError(415, "Für diese Datei gibt es keine Vorschau.")
            it = core.filemgr._stat(full) if rel else None
            if not it or it.get("IsDir"):
                raise core.filemgr.FileError(404, "Datei nicht gefunden.")
            size = int(it.get("Size") or 0)
            if kind != "text" and size > ft.preview_max():
                raise core.filemgr.FileError(413, "Zu groß für die Vorschau.")
        except core.filemgr.FileError as e:
            return core.filemgr._fail(e)
        if kind == "text":
            rc, out = 0, b""
            p = subprocess.run(["rclone", "--config", core.RCLONE_CONF, "cat", "--count", str(ft.TEXT_LIMIT), full],
                               capture_output=True, timeout=120)
            if p.returncode != 0:
                return core.filemgr._fail(core.filemgr._err(p.stderr.decode("utf-8", "replace"), full))
            out = p.stdout
            text = out.decode("utf-8", "replace")
            return jsonify({"ok": True, "kind": "text", "name": rel.rsplit("/", 1)[-1], "size": size, "text": text,
                            "truncated": size > ft.TEXT_LIMIT})
        p = subprocess.run(["rclone", "--config", core.RCLONE_CONF, "cat", full], capture_output=True, timeout=300)
        if p.returncode != 0:
            return core.filemgr._fail(core.filemgr._err(p.stderr.decode("utf-8", "replace"), full))
        ext = rel.rsplit(".", 1)[-1].lower()
        mime = ft.PREVIEW_IMG.get(ext) if kind == "image" else "application/pdf"
        resp = Response(p.stdout, mimetype=mime)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "private, max-age=600"
        resp.headers["Content-Disposition"] = "inline"
        # Bilder: keine Skripte; PDF braucht den eingebauten Betrachter des Browsers (kein sandbox, aber ohne Skripte der Seite)
        resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; frame-ancestors 'self'" + \
            ("; sandbox" if kind == "image" else "")
        return resp

    # ============================================================ Dateisuche
    @app.get("/files/search")
    def search_page():
        allowed = _loc_ids()
        q = request.args.get("q", "")
        loc = request.args.get("loc", "")
        kind = request.args.get("kind", "all")
        res = core.filetools.search(q, allowed, loc, core._int(request.args.get("limit"), 500, 1, 5000), kind) if q else []
        status = core.filetools.index_status(allowed)
        if _json():
            return jsonify({"ok": True, "results": res, "index": status})
        return core.render_template("search.html", q=q, loc=loc, kind=kind, results=res, status=status,
                                    locations=core.filemgr.locations(), cfg=core.filetools.index_cfg())

    @app.post("/files/index/rebuild")
    def index_rebuild():
        a = _args()
        locs = [a["loc"]] if a.get("loc") else core.filetools.index_cfg()["locs"]
        allowed = set(_loc_ids())
        started = [x for x in locs if x in allowed and core.filetools.index_build(x, by=g.user)]
        if _json():
            return jsonify({"ok": True, "started": started})
        session["flash"] = _t("Index wird neu aufgebaut: {0}", ", ".join(started) or "–")
        return redirect("/files/search")

    @app.post("/files/index/settings")
    def index_settings():
        a = request.get_json(silent=True)
        f = a if isinstance(a, dict) else request.form
        s = core.load_settings()
        all_locs = [r["name"] for r in core.list_remotes()] + [core.filemgr.LOCAL]
        if isinstance(f, dict) and isinstance(f.get("locs"), list):
            locs = [x for x in f["locs"] if x in all_locs]
        else:
            locs = [x for x in all_locs if ("loc_" + x) in f]
        tm = str(f.get("time") or "04:30").strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
            msg = _t("Uhrzeit bitte als HH:MM angeben.")
            if _json():
                return jsonify({"ok": False, "error": msg}), 400
            session["flash"] = msg
            return redirect("/files/search")
        old = set(s.get("fileindex_locs") or [])
        s.update(fileindex_locs=locs, fileindex_time=tm, fileindex_enabled=str(f.get("enabled", "on")).lower() not in ("0", "false", "off", ""))
        if str(f.get("max") or "").strip().isdigit():
            s["fileindex_max"] = str(max(1000, min(20_000_000, int(f["max"]))))
        core.save_settings(s)
        for x in old - set(locs):
            core.filetools.index_drop(x)
        core.audit_add("settings", "Dateisuche geändert", "Dateisuche", detail=", ".join(locs) or "–")
        core.schedule_all()
        if _json():
            return jsonify({"ok": True, "settings": core.filetools.index_cfg()})
        session["flash"] = _t("Gespeichert.")
        return redirect("/files/search")

    # ============================================================ Bereinigungs-Assistent
    def _ckey(loc, rel):
        return f"{g.user}|{loc}|{rel}"

    @app.get("/files/cleanup")
    def cleanup_page():
        loc, path = request.args.get("loc", ""), request.args.get("path", "")
        st = None
        if loc:
            try:
                full, rel, disp = core.filemgr.resolve(loc, path)
                st = core.filetools._clean.get(_ckey(loc, rel))
            except core.filemgr.FileError:
                st = None
        if _json():
            if not st:
                return jsonify({"ok": True, "state": "none"})
            return jsonify(dict({k: v for k, v in st.items() if k != "full"}, ok=True))
        return core.render_template("cleanup.html", locations=core.filemgr.locations(), loc=loc, path=path, scan=st,
                                    kinds=core.filetools.CLEAN_KINDS, logs=core.filetools.old_logs(core._int(request.args.get("days"), 90, 1, 3650))
                                    if g.access.has("system.settings") else None, days=core._int(request.args.get("days"), 90, 1, 3650))

    @app.post("/files/cleanup/scan")
    def cleanup_scan():
        a = _args()
        try:
            full, rel, disp = core.filemgr.resolve(a.get("loc"), a.get("path"))
        except core.filemgr.FileError as e:
            return core.filemgr._fail(e)
        kinds = a.get("kinds")
        if isinstance(kinds, str):
            kinds = [k for k in re.split(r"[,\s]+", kinds) if k]
        if not kinds:
            kinds = [k for k in core.filetools.CLEAN_KINDS if ("kind_" + k) in a]
        kinds = [k for k in (kinds or []) if k in core.filetools.CLEAN_KINDS]
        if not kinds:
            return jsonify({"ok": False, "error": _t("Bitte mindestens eine Art auswählen.")}), 400
        st = core.filetools.clean_scan(_ckey(a.get("loc"), rel), full, kinds, core._int(a.get("min_age_h"), 24, 0, 8760), by=g.user)
        st["loc"], st["path"], st["display"] = a.get("loc"), rel, disp
        if _json():
            return jsonify({"ok": True, "state": st["state"]})
        return redirect(f"/files/cleanup?loc={core.urllib.parse.quote(a.get('loc') or '')}&path={core.urllib.parse.quote(rel)}")

    @app.post("/files/cleanup/apply")
    def cleanup_apply():
        a = request.get_json(silent=True)
        if not isinstance(a, dict):
            a = {"loc": request.form.get("loc"), "path": request.form.get("path"), "paths": request.form.getlist("p")}
        try:
            full, rel, disp = core.filemgr.resolve(a.get("loc"), a.get("path"))
        except core.filemgr.FileError as e:
            return core.filemgr._fail(e)
        st = core.filetools._clean.get(_ckey(a.get("loc"), rel))
        if not st or st.get("state") != "ok":
            return jsonify({"ok": False, "error": _t("Bitte zuerst suchen.")}), 409
        paths = a.get("paths") or []
        if a.get("all") in (True, "1", "true"):
            paths = [x["path"] for x in st["items"]]
        res = core.filetools.clean_apply(st["full"], paths, st)
        core.audit_add("files", "Bereinigt", disp, detail=_t("{0} entfernt, {1} frei", res["ok"], core.human_bytes(res["freed"]))
                       + (f", {len(res['failed'])} Fehler" if res["failed"] else ""))
        if _json():
            return jsonify(dict(res, ok=True))
        session["flash"] = _t("{0} entfernt, {1} frei", res["ok"], core.human_bytes(res["freed"])) + \
            ((" · " + _t("{0} Fehler", len(res["failed"]))) if res["failed"] else "")
        return redirect(f"/files/cleanup?loc={core.urllib.parse.quote(a.get('loc') or '')}&path={core.urllib.parse.quote(rel)}")

    @app.post("/files/cleanup/logs")
    def cleanup_logs():
        a = _args()
        days = core._int(a.get("days"), 90, 1, 3650)
        n, nj = core.purge_logs_before(time.time() - days * 86400)
        res = {"runs": n, "jobs": nj}
        core.audit_add("system", "Alte Logs gelöscht", "Logs", detail=_t("älter als {0} Tage", days))
        if _json():
            return jsonify({"ok": True, "result": res})
        session["flash"] = _t("{0} Läufe aus {1} Aufgaben gelöscht (gestartet vor dem {2}).", n, nj,
                              core.datefmt.full(time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))))
        return redirect(f"/files/cleanup?days={days}")

    # ============================================================ Aufgaben-Vorlagen
    @app.get("/templates/jobs")
    def templates_page():
        tv = core.plus.templates_view()
        if _json():
            return jsonify({"ok": True, "templates": tv})
        return core.render_template("job_templates.html", templates=tv)

    @app.post("/job/<job_id>/save-template")
    def template_save(job_id):
        j = _job_or_404(job_id)
        try:
            tid = core.plus.template_from_job(j, _args().get("name") or j.get("name", ""), by=g.user)
        except ValueError as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        core.audit_add("job", "Vorlage gespeichert", j.get("name", job_id), detail=tid)
        if _json():
            return jsonify({"ok": True, "id": tid})
        session["flash"] = _t("Als Vorlage gespeichert.")
        return redirect("/templates/jobs")

    @app.post("/templates/jobs/<tid>/delete")
    def template_delete(tid):
        try:
            core.plus.template_delete(tid)
        except KeyError:
            abort(404)
        except ValueError as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        core.audit_add("job", "Vorlage gelöscht", tid)
        if _json():
            return jsonify({"ok": True})
        return redirect("/templates/jobs")

    # ============================================================ Dateifilter-Tester
    @app.post("/jobs/filter-test")
    def filter_test():
        a = request.get_json(silent=True)
        if not isinstance(a, dict):
            a = request.form.to_dict()
        base = {}
        jid = a.get("job_id") or ""
        if jid:
            base = dict(_job_or_404(jid))
        for k in ("source", "excludes", "min_size", "max_size", "selection", "include_source_dir", "nosync", "delete_excluded"):
            if k in a:
                v = a[k]
                base[k] = v if not isinstance(v, list) else "\n".join(str(x) for x in v)
        if base.get("source") and not g.access.path_ok(base["source"]):
            return jsonify({"ok": False, "error": _t("Diesen Pfad darfst du nicht verwenden.")}), 403
        paths = a.get("paths") or ""
        if isinstance(paths, str):
            paths = paths.splitlines()
        try:
            res = core.plus.filter_test(base, paths, str(a.get("from_source", "")).lower() in ("1", "true", "on"))
        except ValueError as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        return jsonify(dict(res, ok=True))

    # ============================================================ Warteschlange, Selbstheilung, Startbedingungen
    @app.post("/queue/<job_id>/move")
    def queue_move(job_id):
        j = _job_or_404(job_id)
        a = _args()
        if not core.plus.queue_move(job_id, a.get("action", ""), a.get("prio")):
            return jsonify({"ok": False, "error": _t("Die Aufgabe wartet nicht in der Warteschlange.")}), 404
        core.audit_add("run", "Warteschlange umsortiert", j.get("name", job_id), detail=a.get("action", "") + (" " + a.get("prio", "") if a.get("prio") else ""))
        if _json():
            return jsonify({"ok": True, "queue": core.queue_view(visible=g.access.job_ok)})
        return redirect(core.safe_back(request.form.get("back"), "/"))

    @app.post("/job/<job_id>/heal-reset")
    def heal_reset(job_id):
        j = _job_or_404(job_id)
        core.plus.heal_reset(job_id, by=g.user)
        if _json():
            return jsonify({"ok": True})
        session["flash"] = _t("Selbstheilung zurückgesetzt: {0} läuft wieder mit den normalen Einstellungen.", j.get("name", job_id))
        return redirect(core.safe_back(request.form.get("back"), f"/job/{job_id}"))

    @app.post("/job/<job_id>/cond-cancel")
    def cond_cancel(job_id):
        j = _job_or_404(job_id)
        core.cond_cancel(job_id)
        core.audit_add("run", "Warten auf Startbedingung abgebrochen", j.get("name", job_id))
        if _json():
            return jsonify({"ok": True})
        return redirect(core.safe_back(request.form.get("back"), "/"))

    @app.post("/job/<job_id>/cond-force")
    def cond_force(job_id):
        j = _job_or_404(job_id)
        kw = dict((j.get("cond_wait") or {}).get("kw") or {})
        core.cond_cancel(job_id)
        kw.update(by=g.user, manual=True)
        ok = core.start_job(job_id, **kw, _cond_ok=True)
        core.audit_add("run", "trotz Startbedingung gestartet", j.get("name", job_id))
        if _json():
            return jsonify({"ok": ok is not False, "result": ok if isinstance(ok, str) else bool(ok)})
        return redirect(core.safe_back(request.form.get("back"), "/"))

    # ============================================================ Wartungsfenster je Speicherort
    @app.post("/remotes/<name>/maint")
    def remote_maint(name):
        if core.remote_config(name) is None or not g.access.remote_ok(name):
            abort(404)
        a = request.get_json(silent=True)
        s = core.load_settings()
        rm = dict(s.get("remote_maint") or {})
        if isinstance(a, dict):
            wins, mode = a.get("windows") or [], a.get("mode") or "wait"
        else:
            f = request.form
            wins = []
            for i in range(6):
                st, en = f.get(f"mw_start_{i}", "").strip(), f.get(f"mw_end_{i}", "").strip()
                if st or en:
                    wins.append({"start": st, "end": en, "days": [d for d in range(7) if f"mw_day_{i}_{d}" in f]})
            mode = f.get("mw_mode") or "wait"
        clean = []
        for w in wins[:6]:
            if not isinstance(w, dict):
                continue
            w, err = core.timewin.clean({"start": w.get("start"), "end": w.get("end"), "days": w.get("days") or list(range(7))})
            if True:
                if err:
                    msg = _t(err)
                    if _json():
                        return jsonify({"ok": False, "error": msg}), 400
                    session["flash_err"] = msg
                    return redirect(f"/remotes/{name}/edit#maint")
            if w:
                clean.append({"start": w["start"], "end": w["end"], "days": w["days"]})
        if clean:
            rm[name] = {"windows": clean, "mode": "skip" if mode == "skip" else "wait"}
        else:
            rm.pop(name, None)
        s["remote_maint"] = rm
        core.save_settings(s)
        core.audit_add("remote", "Wartungsfenster geändert", name, detail=", ".join(f"{w.get('start')}–{w.get('end')}" for w in clean) or "–")
        if _json():
            return jsonify({"ok": True, "maintenance": rm.get(name)})
        session["flash"] = _t("Wartungsfenster gespeichert.")
        return redirect(core.safe_back(request.form.get("back"), "/remotes"))

    # ============================================================ HA Assist
    @app.get("/settings/mqtt/assist")
    def assist_page():
        lang = request.args.get("lang") or core.i18n.current()
        if lang not in core.assist.SENTENCES:
            lang = "de" if lang not in ("en",) else lang
        cfg = core.assist.config(lang, _visible_jobs())
        if request.args.get("download") in ("sentences", "intents"):
            body = cfg["sentences"] if request.args["download"] == "sentences" else cfg["intent_script"]
            fn = f"mirrorsync_{lang}.yaml" if request.args["download"] == "sentences" else "mirrorsync_intent_script.yaml"
            return Response(body, mimetype="text/yaml", headers={"Content-Disposition": f'attachment; filename="{fn}"'})
        if _json():
            return jsonify(dict(cfg, ok=True, lang=lang))
        return core.render_template("assist.html", cfg=cfg, lang=lang, langs=list(core.assist.SENTENCES))

    # ============================================================ Einstellungen: Abläufe und Glocke
    @app.route("/settings/automation", methods=["GET", "POST"])
    def auto_settings_page():
        s = core.load_settings()
        err = msg = None
        if request.method == "POST":
            err = save_auto(s, request.form)
            if not err:
                core.save_settings(s)
                core.audit_add("settings", "Abläufe geändert", "Einstellungen")
                core.schedule_all()
                msg = _t("Gespeichert.")
        return core.render_template("auto_settings.html", s=auto_settings(s), err=err, msg=msg, gpage="automation",
                                    on_battery=core.plus.on_battery(), bell_count=len(core.bell.all_rows(limit=100000)))

    @app.post("/settings/summary/send")
    def summary_send():
        res = core.digest.send(by=g.user or "Web", force=True)
        core.audit_add("settings", "Morgen-Zusammenfassung gesendet", "Benachrichtigungen")
        if _json():
            return jsonify({"ok": True, "result": res})
        session["flash"] = _t("Morgen-Zusammenfassung gesendet.") if res else _t("Kein Kanal aktiv.")
        return redirect("/settings#summary")
