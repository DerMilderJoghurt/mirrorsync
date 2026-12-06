"""Live-Grafik eines laufenden Laufs wie bei FreeFileSync (seit 1.61.0).

Jeder rclone-Schritt eines Laufs (sync, copy, bisync) startet mit einer eigenen Fernsteuerung (--rc) auf 127.0.0.1,
zufaelligem Port und zufaelligem Kennwort. Ein Hintergrund-Thread fragt alle 2 Sekunden core/stats ab und sammelt
Bytes und Elemente (verarbeitet/gesamt), Tempo und Restzeit. Daraus zeichnet die Seite /job/<id>/live zwei Verlaeufe
mit Hochrechnung bis zum Ende.

Pause haelt die rclone-Prozesse an (Linux/Docker: SIGSTOP/SIGCONT, Windows: NtSuspendProcess/NtResumeProcess).
„Wenn fertig“ legt fuer diesen einen Lauf eine Abschluss-Aktion fest (z. B. NAS schlafen legen)."""
import base64
import json
import os
import secrets
import signal
import socket
import sys
import threading
import time
import urllib.request

core = None
RC_CMDS = ("sync", "copy", "bisync", "move")
SAMPLE_EVERY = 2.0
MAX_POINTS = 1800
KEEP_FINISHED = 1800          # Grafik nach dem Ende noch 30 Minuten zeigen
_live = {}                    # job_id -> Zustand
_lock = threading.Lock()


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rc_flags():
    """Flags fuer einen rclone-Schritt: (liste, info) mit Port und Zugangsdaten der Fernsteuerung."""
    port = _free_port()
    user, pw = "ms", secrets.token_urlsafe(18)
    return (["--rc", "--rc-addr", f"127.0.0.1:{port}", "--rc-user", user, "--rc-pass", pw],
            {"port": port, "auth": base64.b64encode(f"{user}:{pw}".encode()).decode()})


def wants_rc(cmd):
    return len(cmd) > 1 and os.path.basename(str(cmd[0])).lower().startswith("rclone") and cmd[1] in RC_CMDS and "--rc" not in cmd


def _rc_call(info, method="core/stats", body=None, timeout=3):
    if "stats" in info:   # rsync/restic: Werte kommen aus der uebersetzten Ausgabe (engines.py)
        return dict(info["stats"])
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/{method}", data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Basic " + info["auth"]})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # nie ueber einen Proxy
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


# ---------------------------------------------------------------- Prozesse anhalten (Pause)
def _suspend(proc, on):
    if proc is None or proc.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            import ctypes
            k32, nt = ctypes.windll.kernel32, ctypes.windll.ntdll
            h = k32.OpenProcess(0x0800, False, proc.pid)   # PROCESS_SUSPEND_RESUME
            if h:
                (nt.NtSuspendProcess if on else nt.NtResumeProcess)(h)
                k32.CloseHandle(h)
        else:
            os.kill(proc.pid, signal.SIGSTOP if on else signal.SIGCONT)
    except Exception as e:  # noqa: BLE001
        print(f"Pause: {e}", flush=True)


def set_paused(handle, on):
    """Alle rclone-Prozesse eines Laufs anhalten oder weiterlaufen lassen."""
    with handle._l:
        handle.paused = bool(on)
        procs = list(handle.procs)
    for p in procs:
        _suspend(p, on)
    st = _live.get(getattr(handle, "job_id", ""))
    if st is not None:
        now = time.time()
        if on and not st.get("paused_at"):
            st["paused_at"] = now
        elif not on and st.get("paused_at"):
            st["paused_total"] = st.get("paused_total", 0) + now - st.pop("paused_at")
    return handle.paused


# ---------------------------------------------------------------- Messen
def start(job_id, run_id, handle, name="", logf=None):
    st = {"logf": logf, "job": job_id, "run": run_id, "name": name, "t0": time.time(), "samples": [], "cur": {}, "done": False,
          "paused_total": 0, "when_done": "", "auto_close": False}
    with _lock:
        _live[job_id] = st
    handle.job_id = job_id
    threading.Thread(target=_sampler, args=(job_id, handle, st), daemon=True, name=f"live-{job_id}").start()


def _sampler(job_id, handle, st):
    base = {"bytes": 0, "files": 0, "checks": 0, "errors": 0}   # Summe beendeter Schritte (weitere Ziele nacheinander)
    seen = {}
    while True:
        time.sleep(SAMPLE_EVERY)
        if core._running.get(job_id) is not handle:
            break
        if getattr(handle, "paused", False):
            if st["samples"]:
                st["samples"][-1]["p"] = 1
            continue
        infos = list(getattr(handle, "rcinfo", {}).items())
        tot = {"bytes": 0, "totalBytes": 0, "transfers": 0, "totalTransfers": 0, "checks": 0, "totalChecks": 0, "speed": 0.0,
               "errors": 0, "eta": None}
        cur_names = []
        for pid, info in infos:
            try:
                d = _rc_call(info)
            except Exception:  # noqa: BLE001  Fernsteuerung noch nicht bereit oder Schritt gerade beendet
                d = seen.get(pid)
                if d is None:
                    continue
            seen[pid] = d
            for k in ("bytes", "totalBytes", "transfers", "totalTransfers", "checks", "totalChecks", "errors"):
                tot[k] += int(d.get(k) or 0)
            tot["speed"] += float(d.get("speed") or 0)
            if d.get("eta") is not None:
                tot["eta"] = max(tot["eta"] or 0, int(d["eta"]))
            for x in d.get("transferring") or []:
                cur_names.append({"name": x.get("name", ""), "pct": x.get("percentage", 0), "size": x.get("size", 0),
                                  "speed": x.get("speedAvg") or x.get("speed") or 0})
        # beendete Schritte (Prozess weg) als feste Basis behalten
        live_pids = {p.pid for p in list(handle.procs)}
        for pid in list(seen):
            if pid not in live_pids and pid not in dict(infos):
                d = seen.pop(pid)
                base["bytes"] += int(d.get("bytes") or 0)
                base["files"] += int(d.get("transfers") or 0)
                base["checks"] += int(d.get("checks") or 0)
                base["errors"] += int(d.get("errors") or 0)
        b = tot["bytes"] + base["bytes"]
        tb = max(tot["totalBytes"] + base["bytes"], b)
        f = tot["transfers"] + base["files"]
        tf = max(tot["totalTransfers"] + base["files"], f)
        t = round(time.time() - st["t0"] - st.get("paused_total", 0), 1)
        _log_current(st, cur_names)
        st["cur"] = {"bytes": b, "total_bytes": tb, "files": f, "total_files": tf, "checks": tot["checks"] + base["checks"],
                     "total_checks": tot["totalChecks"] + base["checks"], "speed": tot["speed"], "eta": tot["eta"],
                     "errors": tot["errors"] + base["errors"], "current": cur_names[:8]}
        smp = st["samples"]
        smp.append({"t": t, "b": b, "tb": tb, "f": f, "tf": tf, "s": round(tot["speed"])})
        if len(smp) > MAX_POINTS:   # ausduennen: jeden zweiten Punkt der ersten Haelfte weglassen
            half = len(smp) // 2
            st["samples"] = smp[:half:2] + smp[half:]
    st["done"] = True
    st["finished"] = time.time()


LOG_EVERY = 30   # gleiche Datei hoechstens alle 30 s erneut ins Log


def _hb(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return (f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}").replace(".", ",")
        n /= 1024


def _log_current(st, names):
    """Gerade uebertragene Dateien ins Lauf-Log schreiben (seit 1.61.0): bei neuer Datei sofort, sonst alle 30 s."""
    f = st.get("logf")
    if f is None or not names:
        return
    now = time.time()
    last = st.setdefault("logged", {})
    lines = []
    for x in names:
        n = x.get("name") or ""
        if not n:
            continue
        if n in last and now - last[n] < LOG_EVERY:
            continue
        last[n] = now
        extra = f"{int(x.get('pct') or 0)} %"
        if x.get("size"):
            extra += " " + core.i18n.t("von", lang=core.i18n.default_lang) + " " + _hb(x["size"])
        if x.get("speed"):
            extra += f", {_hb(x['speed'])}/s"
        lines.append(core.i18n.t("Wird übertragen: {0} ({1})", n, extra, lang=core.i18n.default_lang))
    if len(last) > 500:
        for k in sorted(last, key=last.get)[:250]:
            last.pop(k, None)
    try:
        for ln in lines:
            f.write(time.strftime("%Y/%m/%d %H:%M:%S") + " INFO  : ▶ " + ln + "\n")
    except (ValueError, OSError):
        st["logf"] = None


def finish(job_id, status):
    st = _live.get(job_id)
    if st:
        st["done"] = True
        st["status"] = status
        st["finished"] = time.time()


def state(job_id):
    st = _live.get(job_id)
    if not st:
        return None
    if st.get("done") and time.time() - st.get("finished", 0) > KEEP_FINISHED:
        with _lock:
            _live.pop(job_id, None)
        return None
    return st


def view(job_id, max_points=400):
    """Daten fuer die Seite: Messpunkte (hoechstens max_points), aktueller Stand, Pause, „Wenn fertig“."""
    st = state(job_id)
    if not st:
        return None
    smp = st["samples"]
    if len(smp) > max_points:
        step = len(smp) / max_points
        smp = [smp[int(i * step)] for i in range(max_points)] + [smp[-1]]
    h = core._running.get(job_id)
    paused = bool(getattr(h, "paused", False)) if h else False
    el = time.time() - st["t0"] - st.get("paused_total", 0) - ((time.time() - st["paused_at"]) if st.get("paused_at") else 0)
    if st.get("done"):
        el = (st.get("finished") or time.time()) - st["t0"] - st.get("paused_total", 0)
    return {"job": job_id, "run": st["run"], "name": st["name"], "running": not st.get("done") and h is not None, "paused": paused,
            "elapsed": int(el), "samples": smp, "cur": st.get("cur") or {}, "status": st.get("status", ""),
            "when_done": st.get("when_done", ""), "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st["t0"]))}


def set_when_done(job_id, action):
    st = _live.get(job_id)
    if not st:
        return False
    st["when_done"] = action or ""
    return True


def when_done(job_id):
    st = _live.get(job_id)
    return (st or {}).get("when_done") or ""
