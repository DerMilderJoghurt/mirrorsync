"""Aufgaben-Gruppen mit gemeinsamem Start (seit 1.59.0), z. B. „Alles Fotos“.

Eine Gruppe ist eine Liste von Aufgaben, die mit einem Klick (oder per Zeitplan, Webhook, Bot, API) zusammen starten:
nacheinander in der gespeicherten Reihenfolge oder alle gleichzeitig. Die Aufgaben selbst bleiben unveraendert,
eine Aufgabe kann in mehreren Gruppen sein."""
import json
import re
import secrets
import threading
import time

MODES = ("seq", "parallel")
_lock = threading.RLock()
_runs = {}       # gid -> {"state", "started", "by", "current", "done": [{id, name, status}], "stopped"}


class GroupStore:
    def __init__(self, db):
        self.db = db

    def load(self):
        try:
            data = json.loads(self.db.meta("job_groups") or "{}")
        except ValueError:
            data = {}
        return {k: clean(v) for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}

    def save(self, data):
        with _lock:
            self.db.set_meta("job_groups", json.dumps(data, ensure_ascii=False))

    def get(self, gid):
        return self.load().get(gid)

    def put(self, gid, grp):
        with _lock:
            data = self.load()
            data[gid] = clean(grp)
            self.save(data)

    def delete(self, gid):
        with _lock:
            data = self.load()
            if data.pop(gid, None) is None:
                return False
            self.save(data)
            return True

    def drop_job(self, jid):
        """Aufgabe wurde geloescht: aus allen Gruppen nehmen."""
        with _lock:
            data = self.load()
            changed = False
            for grp in data.values():
                if jid in grp["jobs"]:
                    grp["jobs"] = [x for x in grp["jobs"] if x != jid]
                    changed = True
            if changed:
                self.save(data)


def clean(grp):
    g = dict(grp or {})
    jobs = []
    for j in g.get("jobs") or []:
        j = str(j)
        if j and j not in jobs:
            jobs.append(j)
    return {"name": str(g.get("name") or "").strip()[:80] or "Gruppe", "jobs": jobs[:100],
            "mode": g.get("mode") if g.get("mode") in MODES else "seq", "stop_on_error": bool(g.get("stop_on_error")),
            "dry": bool(g.get("dry")), "schedule": " ".join(str(g.get("schedule") or "").split())[:100],
            "description": str(g.get("description") or "").strip()[:300], "created": g.get("created") or time.strftime("%Y-%m-%d %H:%M:%S")}


def new_id(name, existing):
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:30] or "gruppe"
    gid = base
    while gid in existing:
        gid = f"{base}-{secrets.token_hex(2)}"
    return gid


def run_state(gid):
    with _lock:
        r = _runs.get(gid)
        return json.loads(json.dumps(r)) if r else None


def is_running(gid):
    return (run_state(gid) or {}).get("state") == "läuft"


def stop(gid):
    with _lock:
        if gid in _runs and _runs[gid].get("state") == "läuft":
            _runs[gid]["stopped"] = True
            return True
    return False


def start(gid, grp, start_job, job_status, is_busy, names, by="Web", dry=False, allowed=None):
    """Gruppe im Hintergrund starten. start_job(jid, dry, by) -> True/"queued"/False, job_status(jid) -> letzter Status,
    is_busy(jid) -> laeuft oder wartet noch, names = {jid: name}, allowed(jid) -> darf der Startende diese Aufgabe starten.
    Liefert (ok, text)."""
    jobs = [j for j in grp["jobs"] if j in names and (allowed is None or allowed(j))]
    if not jobs:
        return False, "Die Gruppe enthält keine Aufgabe, die du starten darfst."
    with _lock:
        if is_running(gid):
            return False, "Die Gruppe läuft schon."
        _runs[gid] = {"state": "läuft", "started": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by, "current": "", "done": [],
                      "total": len(jobs), "mode": grp["mode"], "stopped": False, "dry": bool(dry or grp.get("dry"))}
    dry = bool(dry or grp.get("dry"))
    label = f"Gruppe „{grp['name']}“ ({by})"

    def wait(jid, t0):
        time.sleep(2)
        while is_busy(jid):
            time.sleep(2)
            if time.time() - t0 > 7 * 86400:
                break

    def go():
        try:
            if grp["mode"] == "parallel":
                started = []
                for jid in jobs:
                    r = start_job(jid, dry, label)
                    started.append((jid, r))
                    with _lock:
                        _runs[gid]["current"] = ", ".join(names[x] for x, ok in started if ok)
                for jid, r in started:
                    if r:
                        wait(jid, time.time())
                    with _lock:
                        _runs[gid]["done"].append({"id": jid, "name": names[jid], "status": job_status(jid) if r else "läuft schon"})
            else:
                for jid in jobs:
                    with _lock:
                        if _runs[gid].get("stopped"):
                            _runs[gid]["done"].append({"id": jid, "name": names[jid], "status": "übersprungen"})
                            continue
                        _runs[gid]["current"] = names[jid]
                    r = start_job(jid, dry, label)
                    if r:
                        wait(jid, time.time())
                    st = job_status(jid) if r else "läuft schon"
                    with _lock:
                        _runs[gid]["done"].append({"id": jid, "name": names[jid], "status": st})
                        if grp.get("stop_on_error") and st == "fehler":
                            _runs[gid]["stopped"] = True
                            _runs[gid]["reason"] = "fehler"
        finally:
            with _lock:
                r = _runs[gid]
                bad = [d for d in r["done"] if d["status"] == "fehler"]
                r.update(state="fehler" if bad else ("gestoppt" if r.get("stopped") else "ok"), current="",
                         finished=time.strftime("%Y-%m-%d %H:%M:%S"))
    threading.Thread(target=go, daemon=True).start()
    return True, "Gruppe gestartet."
