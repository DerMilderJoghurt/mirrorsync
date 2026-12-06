"""Uebersichten (seit 1.61.0): Speicherort-Gesundheit, Speicherplatz-Vorhersage, Lauf-Verlaufskurven,
Ereignis-Zeitleiste und Diagramm der Ketten, Gruppen und Ziele."""
import datetime
import json
import threading
import time

core = None
HEALTH_KEEP_DAYS = 30
_hlock = threading.Lock()
_ready = [False]
_probe_state = {"running": False, "last": ""}


# ================================================================= Speicherort-Gesundheit
def _c():
    c = core.DB.conn()
    if not _ready[0]:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS remote_health (ts INTEGER NOT NULL, remote TEXT NOT NULL, ok INTEGER, ms INTEGER, err TEXT);
        CREATE INDEX IF NOT EXISTS remote_health_rt ON remote_health (remote, ts);
        """)
        _ready[0] = True
    return c


def health_every(s=None):
    try:
        return max(0, min(1440, int((s or core.load_settings()).get("remote_health_every", 15) or 0)))
    except (TypeError, ValueError):
        return 15


def _remotes():
    return [r for r in core.list_remotes() if not r["name"].startswith(core.CRYPT_PREFIX) and r.get("type") not in ("crypt", "alias", "union", "combine", "chunker", "hasher", "compress")]


def probe_one(name):
    """Antwortzeit messen: per TCP, wenn Host und Port bekannt sind, sonst mit rclone (Stammordner abfragen)."""
    info = core.remote_exec.remote_info(name)
    t0 = time.time()
    err = ""
    if info and info.get("host") and info.get("port"):
        import socket
        try:
            with socket.create_connection((info["host"], int(info["port"])), timeout=10):
                ok = True
        except OSError as e:
            ok, err = False, str(e)[:200]
    else:
        base = name + (":/" if (info or {}).get("type") in core.ABS_ROOT_TYPES else ":")
        rc, out = core.rclone("lsjson", "--max-depth", "1", "--dirs-only", "--no-modtime", "--no-mimetype", base, timeout=45)
        ok = rc == 0
        if not ok:
            err = out.strip()[-200:]
    ms = int((time.time() - t0) * 1000)
    with _hlock:
        with core.DB.tx() as c:
            _c()
            c.execute("INSERT INTO remote_health (ts, remote, ok, ms, err) VALUES (?,?,?,?,?)", (int(time.time()), name, 1 if ok else 0, ms, err))
    return {"remote": name, "ok": ok, "ms": ms, "error": err}


def probe_all(by="Zeitplan"):
    if _probe_state["running"]:
        return []
    _probe_state["running"] = True
    try:
        res = []
        for r in _remotes():
            try:
                res.append(probe_one(r["name"]))
            except Exception as e:  # noqa: BLE001
                print(f"Speicherort-Gesundheit {r['name']}: {e}", flush=True)
        cut = int(time.time()) - HEALTH_KEEP_DAYS * 86400
        with _hlock:
            with core.DB.tx() as c:
                _c()
                c.execute("DELETE FROM remote_health WHERE ts<?", (cut,))
        _probe_state["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
        return res
    finally:
        _probe_state["running"] = False


def _job_failures(days):
    """{speicherort: [laeufe mit Fehler/Abbruch]} der letzten Tage, aus dem Verlauf aller Aufgaben."""
    cut = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    out = {}
    for jid, j in core.load_jobs().items():
        names = {core.remote_exec.remote_of(j.get("source", "")), core.remote_exec.remote_of(core.effective_dest(j))}
        names |= {core.remote_exec.remote_of(t.get("dest", "")) for t in core.extra_targets(j)}
        names.discard("")
        for h in j.get("history", []):
            if h.get("start", "") < cut:
                break
            if h.get("status") in ("fehler", "abgebrochen"):
                for n in names:
                    out.setdefault(n, []).append({"job": j.get("name", jid), "start": h["start"], "errors": h.get("errors", 0)})
    return out


def health_view(days=7, visible=lambda n: True):
    """Je Speicherort: Erreichbarkeit in %, mittlere und letzte Antwortzeit, Abbrueche, Tageswerte fuer die Grafik."""
    days = max(1, min(HEALTH_KEEP_DAYS, int(days or 7)))
    cut = int(time.time()) - days * 86400
    c = _c()
    rows = c.execute("SELECT ts, remote, ok, ms, err FROM remote_health WHERE ts>=? ORDER BY ts", (cut,)).fetchall()
    fails = _job_failures(days)
    out = []
    for r in _remotes():
        n = r["name"]
        if not visible(n):
            continue
        pts = [x for x in rows if x[1] == n]
        okp = [x for x in pts if x[2]]
        per_day = {}
        for x in pts:
            d = time.strftime("%Y-%m-%d", time.localtime(x[0]))
            e = per_day.setdefault(d, {"n": 0, "ok": 0, "ms": []})
            e["n"] += 1
            e["ok"] += 1 if x[2] else 0
            if x[2]:
                e["ms"].append(x[3])
        daylist = []
        for i in range(days - 1, -1, -1):
            d = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
            e = per_day.get(d)
            daylist.append({"day": d, "avail": round(e["ok"] * 100 / e["n"], 1) if e else None,
                            "ms": int(sum(e["ms"]) / len(e["ms"])) if e and e["ms"] else None, "checks": e["n"] if e else 0})
        last = pts[-1] if pts else None
        out.append({"remote": n, "type": r.get("type", ""), "checks": len(pts),
                    "avail": round(len(okp) * 100 / len(pts), 1) if pts else None,
                    "avg_ms": int(sum(x[3] for x in okp) / len(okp)) if okp else None,
                    "last": {"at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last[0])), "ok": bool(last[2]), "ms": last[3],
                             "error": last[4] or ""} if last else None,
                    "failures": len(fails.get(n, [])), "failed_runs": fails.get(n, [])[:10], "days": daylist,
                    "recent": [{"t": x[0], "ok": bool(x[2]), "ms": x[3]} for x in pts[-200:]]})
    return {"days": days, "every": health_every(), "last_probe": _probe_state["last"], "remotes": out}


# ================================================================= Speicherplatz-Vorhersage (nur Anzeige)
def forecast(job_id, job=None):
    """Aus dem Speicherverlauf: Wachstum pro Tag (lineare Regression, letzte 60 Tage) und – mit dem zuletzt gemessenen
    freien Platz am Ziel – wann es voll waere. Nur Anzeige, keine Warnung."""
    job = job or core.load_jobs().get(job_id) or {}
    hist = core.usage_history(job_id)
    out = []
    space = job.get("dest_space") or {}
    for tid, h in hist.items():
        pts = [p for p in h.get("pts") or [] if p[0] >= time.time() - 60 * 86400]
        res = {"target": tid, "label": h.get("label", tid), "dest": h.get("dest", ""), "points": len(pts)}
        if len(pts) >= 2 and pts[-1][0] - pts[0][0] >= 3600:
            n = len(pts)
            xs = [(p[0] - pts[0][0]) / 86400 for p in pts]
            ys = [p[1] for p in pts]
            mx, my = sum(xs) / n, sum(ys) / n
            den = sum((x - mx) ** 2 for x in xs)
            slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0
            res.update(per_day=int(slope), used=ys[-1], span_days=round(xs[-1], 1))
            if tid == "main" and space.get("free") is not None:
                res["free"] = space["free"]
                res["free_at"] = space.get("at", "")
                if slope > 0:
                    days = space["free"] / slope
                    res["full_in_days"] = int(days)
                    res["full_date"] = (datetime.date.today() + datetime.timedelta(days=min(days, 36500))).isoformat()
            res["in_30"] = int(ys[-1] + slope * 30)
            res["in_365"] = int(ys[-1] + slope * 365)
        out.append(res)
    return out


# ================================================================= Lauf-Verlaufskurven je Aufgabe
def trends(job_id, job, limit=200, include_dry=False):
    hs = [h for h in job.get("history", []) if (include_dry or not h.get("dry_run")) and h.get("mode") != "verify"][:limit]
    hs.reverse()
    pts = [{"start": h.get("start", ""), "duration": int(h.get("duration") or 0), "bytes": int(h.get("bytes") or 0),
            "copied": int(h.get("copied") or 0), "deleted": int(h.get("deleted") or 0), "errors": int(h.get("errors") or 0),
            "status": h.get("status", ""), "run": h.get("run", ""), "live": h.get("mode") == "live"} for h in hs]

    def stats(k):
        v = [p[k] for p in pts]
        return {"avg": int(sum(v) / len(v)) if v else 0, "max": max(v) if v else 0, "min": min(v) if v else 0}
    return {"points": pts, "duration": stats("duration"), "bytes": stats("bytes"), "copied": stats("copied"),
            "ok_rate": round(sum(1 for p in pts if p["status"] == "ok") * 100 / len(pts), 1) if pts else None}


# ================================================================= Ereignis-Zeitleiste
TL_KINDS = ("run", "login", "change", "update", "notice")


def timeline(access, kinds=None, job="", q="", day_from="", day_to="", limit=300):
    """Laeufe, Anmeldungen, Aenderungen (Audit-Log), Updates und Meldungen der Glocke in einer Liste, neueste zuerst.
    Jede Art nur mit dem passenden Recht."""
    kinds = [k for k in (kinds or TL_KINDS) if k in TL_KINDS]
    q = (q or "").strip().lower()
    out = []
    jobs = core.load_jobs()

    def in_range(ts):
        d = ts[:10]
        return not (day_from and d < day_from or day_to and d > day_to)
    if "run" in kinds and access.has("jobs.logs"):
        for jid, j in jobs.items():
            if job and jid != job or not access.job_ok(jid, j):
                continue
            for h in j.get("history", [])[:500]:
                ts = h.get("start", "")
                if not in_range(ts):
                    continue
                st = h.get("status", "")
                txt = core.i18n.t("{0} kopiert, {1} gelöscht, {2} Fehler, {3} s", h.get("copied", 0), h.get("deleted", 0), h.get("errors", 0),
                                  h.get("duration", 0))
                out.append({"ts": ts, "kind": "run", "level": {"ok": "ok", "fehler": "err", "gestoppt": "warn"}.get(st, "info"),
                            "title": j.get("name", jid) + (" · " + core.i18n.t("Testlauf") if h.get("dry_run") else "")
                            + (" · " + core.i18n.t("Prüflauf") if h.get("mode") == "verify" else ""),
                            "text": txt, "who": h.get("by", ""), "link": f"/job/{jid}/run/{h.get('run')}" if h.get("run") else f"/job/{jid}/log",
                            "job": jid, "status": st})
    if "login" in kinds and access.has("users.view") and not job:
        for e in core.login_log.load():
            ts = e.get("time", "")
            if not in_range(ts):
                continue
            out.append({"ts": ts, "kind": "login", "level": "ok" if e.get("ok") else "warn",
                        "title": (core.i18n.t("Anmeldung") if e.get("ok") else core.i18n.t("Anmeldung fehlgeschlagen")) + f": {e.get('user', '?')}",
                        "text": f"{e.get('ip', '')} {e.get('flag', '')} {e.get('country', '')} {e.get('reason', '')}".strip(),
                        "who": e.get("user", ""), "link": "/users/log"})
    if ("change" in kinds or "update" in kinds) and access.has("system.audit") and not job:
        for e in core.audit_log.query(day_from=day_from, day_to=day_to)[:3000]:
            if e.get("cat") == "login":
                continue
            upd = e.get("cat") == "system" and "Update" in (e.get("action") or "")
            k = "update" if upd else "change"
            if k not in kinds:
                continue
            out.append({"ts": e.get("ts", ""), "kind": k, "level": "info", "title": f"{core.i18n.t(e.get('action', ''))}: {e.get('target', '')}",
                        "text": (e.get("detail") or "")[:300] or ", ".join(f"{c.get('label')}" for c in (e.get("changes") or [])[:5]),
                        "who": e.get("user", ""), "link": "/audit"})
    if "notice" in kinds:
        skip = {"run_ok", "run_fail", "run_stopped", "login_fail"}
        for b in core.bell.all_rows(since=day_from, until=(day_to + " 23:59:59") if day_to else ""):
            if b["kind"] in skip:
                continue
            row = {"kind": b["kind"], "job": b["job"]}
            if not core.bell._visible(row, access, jobs) or (job and b["job"] != job):
                continue
            out.append({"ts": b["ts"], "kind": "notice", "level": b["level"], "title": b["title"], "text": (b["body"] or "")[:300],
                        "who": "", "link": b["link"] or ""})
    if q:
        out = [x for x in out if q in (x["title"] + " " + x["text"] + " " + x.get("who", "")).lower()]
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out[:limit]


# ================================================================= Diagramm: Quellen, Aufgaben, Ziele, Ketten, Gruppen
def _loc(path):
    path = (path or "").strip()
    r = core.remote_exec.remote_of(path)
    if r:
        return r
    seg = [x for x in path.replace("\\", "/").split("/") if x]
    return "/" + "/".join(seg[:2]) if seg else "?"


def diagram(visible_ids):
    """Knoten und Kanten fuer das Diagramm. Spalten: Quellen (links), Aufgaben (Mitte, nach Ketten sortiert), Ziele (rechts)."""
    jobs = core.load_jobs()
    chains, pool, _ = core.chain_layout(jobs, visible_ids)
    order = []
    for root, follow in chains:
        order += [root] + follow
    order += [j for j in pool if j not in order]
    groups = core.group_store.load()
    gmap = {}
    for gid, grp in groups.items():
        for jid in grp.get("jobs") or []:
            gmap.setdefault(jid, []).append({"id": gid, "name": grp.get("name", gid)})
    srcs, dsts, edges, nodes = [], [], [], []
    for jid in order:
        j = jobs[jid]
        s = _loc(j.get("source"))
        if s not in srcs:
            srcs.append(s)
        targets = [core.effective_dest(j)] + [t["dest"] for t in core.extra_targets(j) if t.get("on", True)]
        tl = []
        for d in targets:
            dl = _loc(d)
            if dl not in dsts:
                dsts.append(dl)
            tl.append(dl)
        nodes.append({"id": jid, "name": j.get("name", jid), "status": j.get("last_status", ""), "enabled": j.get("enabled", True),
                      "bisync": core.is_bisync(j), "trigger": core.trigger_of(j), "src": s, "dst": tl,
                      "after": j.get("after_job") if core.trigger_of(j) == "after" and j.get("after_job") in visible_ids else "",
                      "groups": gmap.get(jid, []), "paused": core.is_paused(j), "running": jid in core._running})
    return {"jobs": nodes, "sources": srcs, "targets": dsts,
            "groups": [{"id": gid, "name": g.get("name", gid), "jobs": [x for x in g.get("jobs") or [] if x in visible_ids]}
                       for gid, g in groups.items()]}
