"""Statusseite ohne Login (seit 1.61.4): eine schreibgeschuetzte Seite mit Ampel und letztem Lauf zum Einbetten in Home
Assistant (Webseiten-Karte) oder als Kiosk auf einem Tablet.

Freigabe ueber einen geheimen Link /status/<token> (Token in den Einstellungen, jederzeit neu erzeugbar). Optional nur
aus dem eigenen Netz (private Adressen). Die Seite hat keine Knoepfe und zeigt keine Pfade, Zugangsdaten oder
Fehlermeldungen von Speicherorten, nur Namen, Zustand, Zeiten, Mengen und Tempo. Sie laedt sich selbst neu
(?partial=1 liefert nur den Inhalt). /status/<token>.json liefert dieselben Daten maschinenlesbar.
Einbetten in fremde Seiten (iframe) richtet sich nach der Einstellung frame_ancestors (Anmeldung und Sicherheit)."""
import datetime
import hmac
import secrets
import time

from flask import Response, abort, g, jsonify, redirect, request

core = None
DEFAULTS = {"status_page": False, "status_token": "", "status_lan_only": False, "status_refresh": "30", "status_remotes": True,
            "status_jobs": [], "status_title": "", "status_theme": "auto", "status_lang": ""}
THEMES = ("auto", "light", "dark")
# Gesundheit (monitor.job_health) -> Ampel
LIGHT = {"ok": "green", "running": "blue", "error": "red", "mismatch": "yellow", "overdue": "yellow", "hold": "yellow",
         "never": "grey", "inactive": "grey"}
LIGHT_TEXT = {"ok": "OK", "running": "läuft gerade", "error": "letzter Lauf fehlgeschlagen", "mismatch": "Prüfung: Quelle und Ziel weichen ab",
              "overdue": "überfällig", "hold": "wartet auf Freigabe (Löschwarnung)", "never": "noch nie gelaufen",
              "inactive": "ausgeschaltet oder pausiert"}
RESULT_TEXT = {"ok": "OK", "fehler": "Fehler", "abgebrochen": "abgebrochen", "gestoppt": "gestoppt", "freigabe": "Freigabe nötig"}


def _t(x, *a):
    return core.i18n.t(x, *a)


def conf(s=None):
    s = s or core.load_settings()
    out = {k: s.get(k, d) for k, d in DEFAULTS.items()}
    out["status_jobs"] = [x for x in (out["status_jobs"] or []) if isinstance(x, str)]
    if out["status_theme"] not in THEMES:
        out["status_theme"] = "auto"
    return out


def refresh_secs(s=None):
    return core._int(conf(s)["status_refresh"], 30, 5, 3600)


def url(token=None, s=None):
    token = token if token is not None else conf(s)["status_token"]
    if not token:
        return ""
    base = (core.load_settings().get("public_url") or "").strip().rstrip("/")
    if not base:
        try:
            base = request.host_url.rstrip("/")
        except RuntimeError:
            base = ""
    return f"{base}/status/{token}"


def public_conf(s=None):
    """Einstellungen fuer GUI/API (Token ist Teil der Adresse und wird nur mit Recht system.statuspage gezeigt)."""
    c = conf(s)
    return {"enabled": bool(c["status_page"]), "url": url(c["status_token"]) if c["status_page"] else "",
            "token_set": bool(c["status_token"]), "lan_only": bool(c["status_lan_only"]), "refresh": refresh_secs(s),
            "show_remotes": bool(c["status_remotes"]), "jobs": c["status_jobs"], "title": c["status_title"],
            "theme": c["status_theme"], "lang": c["status_lang"]}


# ---------------------------------------------------------------- Daten
def _fmt_time(text):
    """'2026-12-08 03:00:12' -> heute 03:00 / gestern 03:00 / 06.12. 03:00"""
    try:
        d = datetime.datetime.strptime((text or "")[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return text or ""
    days = (datetime.date.today() - d.date()).days
    hm = d.strftime("%H:%M")
    if days == 0:
        return _t("heute {0}", hm)
    if days == 1:
        return _t("gestern {0}", hm)
    return d.strftime("%d.%m.") + " " + hm


def _next_text(nv):
    if not nv.get("next_at"):
        return {"manual": _t("nur von Hand"), "paused": _t("pausiert"), "off": _t("kein Zeitplan"),
                "parent_running": _t("nach der laufenden Vorgängeraufgabe")}.get(nv.get("next_kind") or "", "–")
    hm, day = nv.get("next_hm") or "", nv.get("next_day")
    txt = _t("heute {0}", hm) if day == 0 else (_t("morgen {0}", hm) if day == 1 else nv["next_at"].strftime("%d.%m.") + " " + hm)
    if nv.get("next_kind") == "after":
        txt += " " + _t("(geschätzt)")
    return txt


def _last_real(j):
    for h in j.get("history", []):
        if not h.get("dry_run") and h.get("mode") != "verify":
            return h
    return None


def _remote_rows(names):
    rows = []
    if not names:
        return rows
    last = {}
    try:
        c = core.insights._c()
        q = ("SELECT remote, ok, ms, ts FROM remote_health WHERE ts IN (SELECT MAX(ts) FROM remote_health r2 WHERE "
             "r2.remote=remote_health.remote) AND remote IN (%s)" % ",".join("?" * len(names)))
        for r in c.execute(q, list(names)).fetchall():
            last[r[0]] = r
    except Exception:  # noqa: BLE001  ohne Messwerte: Zustand unbekannt
        last = {}
    s = core.load_settings()
    for n in sorted(names, key=str.lower):
        st, ms, at = "unknown", None, ""
        r = last.get(n)
        if r:
            st, ms, at = ("ok" if r[1] else "down"), (r[2] if r[1] else None), time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r[3]))
        maint, _ = core.plus.maint_active(n, s=s)
        if maint:
            st = "maint"
        rows.append({"name": n, "state": st, "ms": ms, "checked": at, "checked_text": _fmt_time(at) if at else "",
                     "light": {"ok": "green", "down": "red", "maint": "yellow"}.get(st, "grey"),
                     "text": {"ok": _t("erreichbar"), "down": _t("nicht erreichbar"), "maint": _t("Wartungsfenster"),
                              "unknown": _t("noch nicht gemessen")}[st]})
    return rows


def data(s=None):
    """Alles, was die Seite zeigt. Keine Pfade, keine Zugangsdaten, keine Fehlermeldungen."""
    s = s or core.load_settings()
    c = conf(s)
    jobs = core.load_jobs()
    sel = set(c["status_jobs"])
    rows, remotes = [], set()
    for jid, j in sorted(jobs.items(), key=lambda kv: kv[1].get("name", "").lower()):
        if sel and jid not in sel:
            continue
        h = core.monitor.job_health(jid, j)
        last = _last_real(j)
        nv = core.next_start_view(jobs, jid)
        row = {"id": jid, "name": j.get("name", jid), "status": h["status"], "light": LIGHT.get(h["status"], "grey"),
               "status_text": _t(LIGHT_TEXT.get(h["status"], h["status"])), "running": h["running"], "active": h["active"],
               "last": None, "next": _next_text(nv), "next_at": nv["next_at"].isoformat() if nv.get("next_at") else None,
               "queued": core.queue_pos(jid) or 0, "retry_pending": bool(j.get("retry_pending")), "progress": None, "forecast": None}
        if last:
            row["last"] = {"start": last.get("start", ""), "time_text": _fmt_time(last.get("start")), "ago": h["ago"],
                           "result": last.get("status", ""), "result_text": _t(RESULT_TEXT.get(last.get("status"), last.get("status") or "–")),
                           "errors": int(last.get("errors") or 0), "copied": int(last.get("copied") or 0),
                           "deleted": int(last.get("deleted") or 0), "bytes": int(last.get("bytes") or 0),
                           "bytes_text": core.human_bytes(last.get("bytes") or 0), "duration": int(last.get("duration") or 0),
                           "duration_text": core.runforecast.dur_text(last.get("duration") or 0),
                           "warning": bool(last.get("hold"))}
        if h["running"]:
            v = core.liveview.view(jid, 2) or {}
            cur = v.get("cur") or {}
            tb, b, tf, f = cur.get("total_bytes") or 0, cur.get("bytes") or 0, cur.get("total_files") or 0, cur.get("files") or 0
            pct = int(b * 100 / tb) if tb else (int(f * 100 / tf) if tf else None)
            row["progress"] = {"pct": pct, "bytes": b, "total_bytes": tb, "files": f, "total_files": tf,
                               "bytes_text": core.human_bytes(b), "total_text": core.human_bytes(tb) if tb else "",
                               "speed": int(cur.get("speed") or 0), "speed_text": (core.human_bytes(cur.get("speed") or 0) + "/s") if cur.get("speed") else "",
                               "eta": cur.get("eta"), "eta_text": core.runforecast.dur_text(cur["eta"]) if cur.get("eta") else "",
                               "elapsed_text": core.runforecast.dur_text(v.get("elapsed") or 0) if v else "",
                               "paused": bool(v.get("paused"))}
        fc = core.runforecast.run_forecast(j)
        if fc.get("available"):
            row["forecast"] = {k: fc[k] for k in ("duration", "duration_text", "bytes", "bytes_text", "files", "runs", "confidence", "text")}
        rows.append(row)
        if c["status_remotes"]:
            remotes |= core.plus.job_remotes(j)
    count = {k: sum(1 for r in rows if r["light"] == k) for k in ("green", "yellow", "red", "blue", "grey")}
    overall = "red" if count["red"] else ("yellow" if count["yellow"] else "green")
    rem = _remote_rows(remotes) if c["status_remotes"] else []
    if overall == "green" and any(r["state"] == "down" for r in rem):
        overall = "yellow"
    m = core.maintenance_state(s)
    summary = {"red": _t("Es gibt Fehler"), "yellow": _t("Es gibt Warnungen"), "green": _t("Alles in Ordnung")}[overall]
    return {"ok": overall != "red", "overall": overall, "summary": summary, "title": c["status_title"] or "MirrorSync",
            "counts": {"ok": count["green"], "warn": count["yellow"], "error": count["red"], "running": count["blue"],
                       "inactive": count["grey"], "total": len(rows)},
            "jobs": rows, "remotes": rem, "maintenance": bool(m), "maintenance_until": (m or {}).get("until") or "",
            "version": core.VERSION, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "refresh": refresh_secs(s)}


# ---------------------------------------------------------------- Zugriff
def _allowed(token):
    """Gueltiger Token, Seite eingeschaltet, ggf. nur eigenes Netz. Sonst 404 (verraet nicht, ob es die Seite gibt)."""
    s = core.load_settings()
    c = conf(s)
    tok = c["status_token"]
    if not c["status_page"] or not tok or not token or len(token) < 20 or not hmac.compare_digest(tok, token):
        abort(404)
    if c["status_lan_only"] and not core.ipguard.is_lan(core._client_ip()):
        abort(404)
    return s


def _headers(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def _settings_form(s, f):
    """Formular pruefen und in s uebernehmen. Fehlertext oder None."""
    ref = (f.get("status_refresh") or "30").strip()
    if not ref.isdigit() or not 5 <= int(ref) <= 3600:
        return _t("Neu laden alle: 5 bis 3600 Sekunden.")
    title = (f.get("status_title") or "").strip()
    if len(title) > 80:
        return _t("Überschrift: höchstens 80 Zeichen.")
    theme = f.get("status_theme") or "auto"
    lang = f.get("status_lang") or ""
    if lang and not core.i18n.valid(lang):
        return _t("Unbekannte Sprache.")
    jobs = core.load_jobs()
    raw = f.getlist("status_jobs") if hasattr(f, "getlist") else (f.get("status_jobs") or [])
    if isinstance(raw, str):
        raw = [x for x in raw.split(",") if x]
    sel = [x for x in raw if x in jobs]
    on = str(f.get("status_page") or "").lower() in ("1", "on", "true", "yes")
    s.update(status_page=on, status_lan_only=str(f.get("status_lan_only") or "").lower() in ("1", "on", "true", "yes"),
             status_refresh=str(int(ref)), status_remotes=str(f.get("status_remotes") or "").lower() in ("1", "on", "true", "yes"),
             status_title=title, status_theme=theme if theme in THEMES else "auto", status_lang=lang, status_jobs=sel)
    if on and not s.get("status_token"):
        s["status_token"] = secrets.token_urlsafe(24)
    return None


def register(app, core_module):
    global core
    core = core_module
    core.ENDPOINT_PERMS.update({"statuspage_settings": "system.statuspage", "statuspage_token": "system.statuspage",
                                "run_forecast_json": "jobs.view"})

    def _render(s, partial):
        c = conf(s)
        lang = request.args.get("lang") or c["status_lang"] or core.i18n.default_lang
        g.user_lang = lang if core.i18n.valid(lang) else core.i18n.default_lang
        theme = request.args.get("theme") if request.args.get("theme") in THEMES else c["status_theme"]
        d = data(s)
        name = "status_body.html" if partial else "status.html"
        resp = Response(core.render_template(name, d=d, theme=theme, compact=request.args.get("compact") == "1",
                                             lang=g.user_lang), mimetype="text/html")
        return _headers(resp)

    @app.get("/status/<token>.json")
    def status_public_json(token):
        s = _allowed(token)
        lang = request.args.get("lang") or conf(s)["status_lang"] or core.i18n.default_lang
        g.user_lang = lang if core.i18n.valid(lang) else core.i18n.default_lang
        return _headers(jsonify(data(s)))

    @app.get("/status/<token>")
    def status_public(token):
        s = _allowed(token)
        return _render(s, request.args.get("partial") == "1")

    @app.route("/settings/statuspage", methods=["GET", "POST"])
    def statuspage_settings():
        s = core.load_settings()
        err = msg = None
        if request.method == "POST":
            f = request.get_json(silent=True) if request.is_json else request.form
            if request.is_json:   # API: nur angegebene Felder aendern
                cur = conf(s)
                merged = {"status_page": cur["status_page"], "status_lan_only": cur["status_lan_only"], "status_refresh": cur["status_refresh"],
                          "status_remotes": cur["status_remotes"], "status_title": cur["status_title"], "status_theme": cur["status_theme"],
                          "status_lang": cur["status_lang"], "status_jobs": cur["status_jobs"]}
                merged.update({k: v for k, v in (f or {}).items() if k in merged})
                for k in ("status_page", "status_lan_only", "status_remotes"):
                    merged[k] = "1" if merged[k] in (True, 1, "1", "on", "true") else ""
                f = merged
            err = _settings_form(s, f)
            if not err:
                core.save_settings(s)
                core.audit_add("settings", "Statusseite geändert", "Statusseite",
                               detail=("an" if s.get("status_page") else "aus") + (", nur eigenes Netz" if s.get("status_lan_only") else ""))
                msg = _t("Gespeichert.")
        msg = msg or core.session.pop("flash", None)
        if request.headers.get("Accept", "").startswith("application/json") or g.get("bridge"):
            if err:
                return jsonify({"ok": False, "error": err}), 400
            return jsonify(dict(public_conf(s), ok=True))
        jobs = core.load_jobs()
        return core.render_template("statuspage_settings.html", c=conf(s), pc=public_conf(s), err=err, msg=msg, gpage="statuspage",
                                    jobs=sorted(((jid, j.get("name", jid)) for jid, j in jobs.items()), key=lambda x: x[1].lower()),
                                    frames=(s.get("frame_ancestors") or "").strip(), refresh=refresh_secs(s))

    @app.post("/settings/statuspage/token")
    def statuspage_token():
        """Neuen geheimen Link erzeugen; der alte funktioniert danach nicht mehr."""
        s = core.load_settings()
        s["status_token"] = secrets.token_urlsafe(24)
        core.save_settings(s)
        core.audit_add("settings", "Statusseite: neuer Link", "Statusseite")
        if request.headers.get("Accept", "").startswith("application/json") or g.get("bridge"):
            return jsonify(dict(public_conf(s), ok=True))
        core.session["flash"] = _t("Neuer Link erzeugt. Der alte funktioniert nicht mehr.")
        return redirect("/settings/statuspage")

    @app.get("/job/<job_id>/run-forecast")
    def run_forecast_json(job_id):
        j = core.load_jobs().get(job_id)
        if not j or not g.access.job_ok(job_id, j):
            abort(404)
        return jsonify(dict(core.runforecast.run_forecast(j), ok=True, job_id=job_id, name=j.get("name", job_id)))
