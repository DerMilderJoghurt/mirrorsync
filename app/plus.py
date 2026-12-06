"""Erweiterungen fuer Laeufe und Aufgaben (seit 1.61.0).

* Aufbewahrung nach Staffel (Papierkorb): je Tag, Woche, Monat und Jahr den neuesten Stand behalten (GFS).
* Selbstheilung: bricht eine Aufgabe wiederholt mit Zeitueberschreitungen ab, werden Timeouts erhoeht und danach
  einzeln (ohne Multi-Thread) hochgeladen; mit Hinweis im Log, in der Glocke und an der Aufgabe.
* Startbedingungen: Ziel erreichbar, nur in einem bestimmten Netz/VPN, nicht im Akkubetrieb, Wartungsfenster der
  Speicherorte. Ist eine Bedingung nicht erfuellt, wartet die Aufgabe und versucht es spaeter erneut.
* Sperre gegen gleichzeitige Laeufe auf dasselbe Ziel (Speicherort).
* Abschluss-Aktionen: Ziel (NAS) schlafen legen, herunterfahren oder eigener Befehl per SSH; in der Windows-Version
  auch diesen PC.
* Aufgaben-Vorlagen, Dateifilter-Tester, Warteschlange umsortieren."""
import datetime
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import tempfile
import time

core = None
t = None   # i18n.t, von init() gesetzt


def init(core_module):
    global core, t
    core = core_module
    t = core.i18n.t


# ================================================================= Aufbewahrung nach Staffel (GFS)
GFS_KEYS = ("keep_daily", "keep_weekly", "keep_monthly", "keep_yearly")
GFS_DEFAULTS = {"keep_daily": "7", "keep_weekly": "4", "keep_monthly": "12", "keep_yearly": "0"}


def _stamp_dt(name):
    try:
        return datetime.datetime.strptime(name, "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def gfs_keep(names, daily=7, weekly=4, monthly=12, yearly=0):
    """Welche Staende bleiben? names = Ordnernamen JJJJ-MM-TT_HHMMSS. Je Stufe der neueste Stand pro Tag/Woche/Monat/Jahr,
    fuer die letzten N Tage/Wochen/Monate/Jahre, in denen es Staende gibt. Der neueste Stand bleibt immer."""
    items = sorted(((n, _stamp_dt(n)) for n in names), key=lambda x: x[0], reverse=True)
    items = [(n, d) for n, d in items if d]
    keep = set()
    if items:
        keep.add(items[0][0])
    for count, keyf in ((daily, lambda d: d.date()), (weekly, lambda d: d.isocalendar()[:2]),
                        (monthly, lambda d: (d.year, d.month)), (yearly, lambda d: d.year)):
        if not count:
            continue
        seen = []
        for n, d in items:
            k = keyf(d)
            if k in seen:
                continue
            if len(seen) >= count:
                break
            seen.append(k)
            keep.add(n)
    return keep


def gfs_of(job):
    def num(k):
        v = str(job.get(k, GFS_DEFAULTS[k]) or "0").strip()
        return int(v) if v.isdigit() else 0
    return {k: num(k) for k in GFS_KEYS}


def gfs_text(job):
    g = gfs_of(job)
    parts = []
    for k, label in (("keep_daily", "{0} täglich"), ("keep_weekly", "{0} wöchentlich"), ("keep_monthly", "{0} monatlich"),
                     ("keep_yearly", "{0} jährlich")):
        if g[k]:
            parts.append(t(label, g[k]))
    return ", ".join(parts) or t("nur der neueste")


# ================================================================= Selbstheilung
HEAL_RE = re.compile(r"i/o timeout|context deadline exceeded|timed? ?out|timeout|connection reset|broken pipe|unexpected EOF|"
                     r"STATUS_IO_TIMEOUT|use of closed network connection|multi-thread|net/http: request canceled", re.I)
HEAL_AFTER = 2          # so viele Abbrueche mit Zeitueberschreitung hintereinander, dann naechste Stufe
HEAL_LEVELS = {
    1: ["--timeout", "15m", "--contimeout", "2m", "--low-level-retries", "20", "--retries", "5", "--multi-thread-streams", "0"],
    2: ["--timeout", "30m", "--contimeout", "3m", "--low-level-retries", "30", "--retries", "5", "--multi-thread-streams", "0",
        "--transfers", "1", "--checkers", "4"],
}
HEAL_TEXT = {1: "längere Zeitlimits, große Dateien ohne Multi-Thread-Upload",
             2: "längere Zeitlimits, Dateien einzeln nacheinander hochladen"}


def heal_on(job):
    return not job.get("selfheal_off")


def heal_flags(job):
    h = job.get("heal") or {}
    lvl = h.get("level") if isinstance(h, dict) else 0
    return list(HEAL_LEVELS.get(lvl, [])) if heal_on(job) else []


def heal_text(job):
    h = job.get("heal") or {}
    if not h.get("level") or not heal_on(job):
        return ""
    return t("Selbstheilung Stufe {0}: {1}", h["level"], t(HEAL_TEXT.get(h["level"], "")))


def _log_tail(path, n=300000):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - n))
            return f.read()
    except OSError:
        return ""


def selfheal_after_run(job_id, job, rc, mode, dry, log_path, w):
    """Nach dem rclone-Schritt eines vollen Laufs: Zeitueberschreitungen zaehlen und bei Bedarf eine Stufe hoeher gehen.
    Liefert die neue Stufe, wenn gerade hochgestuft wurde, sonst 0."""
    if mode != "full" or dry or not heal_on(job) or rc in (-15, 143, 3, 4, 5):
        return 0
    jobs = core.load_jobs()
    j = jobs.get(job_id)
    if not j:
        return 0
    h = dict(j.get("heal") or {})
    if rc == 0:
        if j.get("heal_fails"):
            core.update_job(job_id, heal_fails=0)
        if h.get("level"):
            h["ok_runs"] = int(h.get("ok_runs") or 0) + 1
            core.update_job(job_id, heal=h)
        return 0
    text = _log_tail(log_path)
    if not HEAL_RE.search(text):
        if j.get("heal_fails"):
            core.update_job(job_id, heal_fails=0)
        return 0
    fails = int(j.get("heal_fails") or 0) + 1
    lvl = int(h.get("level") or 0)
    if fails < HEAL_AFTER or lvl >= max(HEAL_LEVELS):
        core.update_job(job_id, heal_fails=fails)
        if lvl < max(HEAL_LEVELS):
            w(t("=== Selbstheilung: Zeitüberschreitung erkannt ({0} von {1}). Kommt das noch einmal vor, passt MirrorSync die "
                "Übertragung an. ===", fails, HEAL_AFTER))
        return 0
    lvl += 1
    h = {"level": lvl, "since": time.strftime("%Y-%m-%d %H:%M:%S"), "ok_runs": 0,
         "reason": (HEAL_RE.search(text).group(0) if HEAL_RE.search(text) else "")[:80]}
    core.update_job(job_id, heal=h, heal_fails=0)
    msg = t("Selbstheilung Stufe {0}: {1}", lvl, t(HEAL_TEXT[lvl]))
    w("=== " + msg + " ===")
    w(t("=== Hinweis: Die Aufgabe brach {0}-mal hintereinander mit einer Zeitüberschreitung ab. Ab dem nächsten Lauf gelten "
        "angepasste Einstellungen ({1}). Zurücksetzen in der Aufgabe unter „Verhalten“. ===", HEAL_AFTER, " ".join(HEAL_LEVELS[lvl])))
    try:
        core.bell.add("selfheal", t("🩹 {0}: Selbstheilung Stufe {1}", job.get("name", job_id), lvl, lang=core.i18n.default_lang),
                      t("Die Aufgabe brach wiederholt mit einer Zeitüberschreitung ab. Neu: {0}. Ein neuer Versuch startet gleich.",
                        t(HEAL_TEXT[lvl], lang=core.i18n.default_lang), lang=core.i18n.default_lang),
                      job=job_id, link=f"/job/{job_id}#heal")
    except Exception:  # noqa: BLE001
        pass
    return lvl


def heal_reset(job_id, by=""):
    core.update_job(job_id, heal=None, heal_fails=0)
    core.audit_add("job", "Selbstheilung zurückgesetzt", (core.load_jobs().get(job_id) or {}).get("name", job_id), user=by or None)


# ================================================================= Startbedingungen
COND_NET = ("off", "host", "iface", "subnet", "ssid")


def on_battery():
    """True = Rechner laeuft gerade auf Akku, False = am Netz, None = unbekannt (z. B. Server ohne Akku)."""
    if sys.platform == "win32":
        try:
            import ctypes

            class SPS(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte), ("BatteryLifePercent", ctypes.c_byte),
                            ("SystemStatusFlag", ctypes.c_byte), ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
            s = SPS()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
                return None
            if s.BatteryFlag & 128:   # kein Akku
                return False
            return {0: True, 1: False}.get(s.ACLineStatus)
        except Exception:  # noqa: BLE001
            return None
    base = "/sys/class/power_supply"
    try:
        names = os.listdir(base)
    except OSError:
        return None
    mains, battery = None, None
    for n in names:
        p = os.path.join(base, n)
        try:
            typ = open(os.path.join(p, "type")).read().strip()
        except OSError:
            continue
        if typ == "Mains":
            try:
                mains = (mains or False) or open(os.path.join(p, "online")).read().strip() == "1"
            except OSError:
                pass
        elif typ == "Battery":
            try:
                battery = open(os.path.join(p, "status")).read().strip()
            except OSError:
                pass
    if mains is True:
        return False
    if battery == "Discharging":
        return True
    if mains is False and battery:
        return True
    return None if battery is None and mains is None else False


def battery_mode(s=None):
    m = (s or core.load_settings()).get("battery_mode") or "off"
    return m if m in ("off", "wait", "pause") else "off"


def _ifaces():
    try:
        return [n for _, n in socket.if_nameindex()]
    except (OSError, AttributeError):
        try:
            return os.listdir("/sys/class/net")
        except OSError:
            return []


def _iface_up(name):
    if name not in _ifaces():
        return False
    try:
        st = open(f"/sys/class/net/{name}/operstate").read().strip()
        return st in ("up", "unknown")
    except OSError:
        return True


def _local_ips():
    ips = set(core.winplat.local_ips())
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr"], capture_output=True, text=True, timeout=5).stdout
        ips.update(re.findall(r"inet (\d+\.\d+\.\d+\.\d+)/", out))
    except (OSError, subprocess.SubprocessError):
        pass
    return ips


def _ssid():
    try:
        if sys.platform == "win32":
            out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=10,
                                 creationflags=0x08000000).stdout
            m = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
            return m.group(1).strip() if m else ""
        out = subprocess.run(["iwgetid", "-r"], capture_output=True, text=True, timeout=5).stdout
        return out.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def net_ok(job):
    """Netz-/VPN-Bedingung der Aufgabe: (erfuellt, Text)."""
    mode = job.get("cond_net") if job.get("cond_net") in COND_NET else "off"
    val = (job.get("cond_net_value") or "").strip()
    if mode == "off" or not val:
        return True, ""
    if mode == "host":
        host, _, port = val.rpartition(":") if ":" in val else (val, "", "443")
        ok = core.wol.tcp_ok(host, int(port) if port.isdigit() else 443, timeout=5)
        return ok, t("Gegenstelle {0} nicht erreichbar (VPN/Netz)", val)
    if mode == "iface":
        names = [x.strip() for x in val.split(",") if x.strip()]
        ok = any(_iface_up(n) for n in names)
        return ok, t("Netzwerk-Schnittstelle {0} nicht aktiv (VPN)", val)
    if mode == "subnet":
        import ipaddress
        try:
            nets = [ipaddress.ip_network(x.strip(), strict=False) for x in val.split(",") if x.strip()]
        except ValueError:
            return True, ""
        ips = [ipaddress.ip_address(x) for x in _local_ips()]
        ok = any(ip in n for ip in ips for n in nets if ip.version == n.version)
        return ok, t("Nicht im Netz {0}", val)
    if mode == "ssid":
        cur = _ssid()
        ok = cur.lower() in [x.strip().lower() for x in val.split(",") if x.strip()]
        return ok, t("Nicht mit dem WLAN {0} verbunden", val)
    return True, ""


def reachable(job):
    probe, what = core._wol_probe(job)
    try:
        return bool(probe()), t("Ziel {0} nicht erreichbar", what)
    except Exception:  # noqa: BLE001
        return False, t("Ziel {0} nicht erreichbar", what)


# --- Wartungsfenster je Speicherort
def remote_maint(s=None):
    """{speicherort: {"windows": [{"start","end","days"}], "mode": "wait"|"skip"}} aus den Einstellungen."""
    m = (s or core.load_settings()).get("remote_maint") or {}
    return m if isinstance(m, dict) else {}


def maint_active(name, now=None, s=None):
    """(aktiv, Fensterende) fuer einen Speicherort."""
    cfg = remote_maint(s).get(name) or {}
    now = now or datetime.datetime.now()
    for w in cfg.get("windows") or []:
        span = core.timewin.current(dict(w, mode="finish"), now)
        if span:
            return True, span[1]
    return False, None


def job_remotes(job):
    names = set()
    for p in [job.get("source"), core.effective_dest(job)] + [x.get("dest") for x in core.extra_targets(job)]:
        r = core.remote_exec.remote_of(p or "")
        if r:
            names.add(r)
    return names


# --- Sperre gegen gleichzeitige Laeufe auf dasselbe Ziel
def lock_on(job, s=None):
    return bool((s or core.load_settings()).get("dest_lock", True)) and not job.get("dest_lock_skip")


def lock_keys(job):
    """Kennungen der Ziele: Speicherort-Name, bei lokalen Pfaden der erste Ordner. Zwei-Wege: beide Seiten."""
    paths = [core.effective_dest(job)] + [x.get("dest") for x in core.extra_targets(job) if x.get("on", True)]
    if core.is_bisync(job):
        paths.append(job.get("source"))
    keys = set()
    for p in paths:
        p = (p or "").strip()
        if not p:
            continue
        r = core.remote_exec.remote_of(p)
        if r:
            keys.add(r.lower())
        else:
            seg = [x for x in re.split(r"[\\/]", p) if x]
            keys.add("local:" + "/".join(seg[:2]).lower())
    return keys


def lock_conflict(job_id, job, running=None, jobs=None):
    """Name einer laufenden Aufgabe, die auf dasselbe Ziel schreibt, oder None."""
    s = core.load_settings()
    if not lock_on(job, s):
        return None
    mine = lock_keys(job)
    if not mine:
        return None
    jobs = jobs or core.load_jobs()
    for rid in list(running if running is not None else core._running):
        if rid == job_id or rid not in jobs:
            continue
        other = jobs[rid]
        if other.get("dest_lock_skip"):
            continue
        if mine & lock_keys(other):
            return other.get("name", rid)
    return None


# --- Pruefung vor dem Start
def needs_check(job, s=None):
    """Hat die Aufgabe Bedingungen, die vor einem automatischen Start geprueft werden muessen (ohne Netzwerkzugriff)?"""
    s = s or core.load_settings()
    if job.get("cond_reachable") and not job.get("wol_mac"):
        return True
    if (job.get("cond_net") or "off") != "off" and (job.get("cond_net_value") or "").strip():
        return True
    if battery_mode(s) != "off":
        return True
    rm = remote_maint(s)
    return bool(rm) and any(r in rm for r in job_remotes(job))


def cond_retry_minutes(job):
    try:
        return max(1, min(1440, int(job.get("cond_retry") or 15)))
    except (TypeError, ValueError):
        return 15


def cond_max_hours(job):
    try:
        return max(0, min(168, float(str(job.get("cond_max_wait") or "12").replace(",", "."))))
    except (TypeError, ValueError):
        return 12.0


def check(job_id, job):
    """Bedingungen pruefen. None = alles erfuellt, sonst {"code", "reason", "retry_at", "skip"}."""
    s = core.load_settings()
    now = datetime.datetime.now()
    rm = remote_maint(s)
    for r in sorted(job_remotes(job)):
        act, end = maint_active(r, now, s)
        if act:
            skip = (rm.get(r) or {}).get("mode") == "skip"
            return {"code": "maint", "reason": t("Wartungsfenster von {0} bis {1}", r, end.strftime("%H:%M")),
                    "retry_at": end + datetime.timedelta(minutes=1), "skip": skip}
    if battery_mode(s) != "off" and on_battery():
        return {"code": "battery", "reason": t("Rechner läuft im Akkubetrieb"), "retry_at": now + datetime.timedelta(minutes=5),
                "skip": False}
    if (job.get("cond_net") or "off") != "off":
        ok, why = net_ok(job)
        if not ok:
            return {"code": "net", "reason": why, "retry_at": now + datetime.timedelta(minutes=cond_retry_minutes(job)), "skip": False}
    if job.get("cond_reachable") and not job.get("wol_mac"):
        ok, why = reachable(job)
        if not ok:
            return {"code": "reach", "reason": why, "retry_at": now + datetime.timedelta(minutes=cond_retry_minutes(job)), "skip": False}
    return None


# ================================================================= Abschluss-Aktionen
AFTER_ACTIONS = ("none", "sleep", "hibernate", "shutdown", "command")
LOCAL_ACTIONS = ("local_sleep", "local_shutdown")
AFTER_CMDS = {"sleep": "systemctl suspend", "hibernate": "systemctl hibernate", "shutdown": "shutdown -h now"}
AFTER_WHEN = ("always", "ok", "woken")


def after_label(a):
    return {"none": "nichts", "sleep": "Ziel schlafen legen (Standby)", "hibernate": "Ziel in den Ruhezustand",
            "shutdown": "Ziel herunterfahren", "command": "eigenen Befehl auf dem Ziel ausführen",
            "local_sleep": "diesen PC in den Energiesparmodus", "local_shutdown": "diesen PC herunterfahren"}.get(a, a)


def when_done_options(job):
    """Auswahl „Wenn fertig“ fuer die Live-Grafik."""
    opts = [("", t("wie in der Aufgabe eingestellt")), ("none", t("nichts"))]
    if after_host(job):
        opts += [(a, t(after_label(a))) for a in ("sleep", "hibernate", "shutdown")]
    if core.WINDOWS:
        opts += [(a, t(after_label(a))) for a in LOCAL_ACTIONS]
    return opts


def after_host(job):
    host = job.get("end_host") or ""
    if not host:
        r = core.remote_exec.remote_of(job.get("dest"))
        host = r if r in core.remote_exec.ssh_remotes() else ""
    return host


def run_after_action(job_id, job, ok, woke, w, override=""):
    """Abschluss-Aktion nach dem Lauf. override = Wahl „Wenn fertig“ aus der Live-Grafik (nur dieser Lauf)."""
    action = override or (job.get("end_action") if job.get("end_action") in AFTER_ACTIONS else "none")
    if override:
        when = "always"
    else:
        when = job.get("end_when") if job.get("end_when") in AFTER_WHEN else "ok"
    if action in ("", "none"):
        return
    if when == "ok" and not ok or when == "woken" and not woke:
        w(t("=== Abschluss-Aktion ausgelassen ({0}). ===", t("Lauf nicht erfolgreich") if when == "ok" else t("Ziel war schon wach")))
        return
    if action in LOCAL_ACTIONS:
        if not core.WINDOWS:
            w(t("=== Abschluss-Aktion: geht nur in der Windows-Version. ==="))
            return
        others = [j for j in core._running if j != job_id]
        if others:
            w(t("=== Abschluss-Aktion ausgelassen: Es laufen noch andere Aufgaben. ==="))
            return
        cmd = ["shutdown", "/s", "/t", "120", "/c", "MirrorSync"] if action == "local_shutdown" else \
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]
        w(t("=== Abschluss-Aktion: {0} ===", t(after_label(action))))
        try:
            subprocess.Popen(cmd, creationflags=0x08000000)
        except OSError as e:
            w(t("=== Abschluss-Aktion fehlgeschlagen: {0} ===", e))
        return
    host = after_host(job)
    if not host:
        w(t("=== Abschluss-Aktion: geht nur über einen SFTP-Speicherort (SSH). Bitte unter „Ausführen auf“ wählen. ==="))
        return
    cmd = (job.get("end_cmd") or "").strip() if action == "command" or (job.get("end_cmd") or "").strip() and not override \
        else AFTER_CMDS.get(action, "")
    if not cmd:
        w(t("=== Abschluss-Aktion: kein Befehl angegeben. ==="))
        return
    if job.get("end_sudo") and not cmd.startswith("sudo "):
        cmd = "sudo -n " + cmd
    mine = after_host(job)
    others = [j.get("name") for jid, j in core.load_jobs().items() if jid != job_id and jid in core._running and after_host(j) == mine]
    if others:
        w(t("=== Abschluss-Aktion ausgelassen: Auf {0} läuft noch {1}. ===", host, ", ".join(others)))
        return
    w(t("=== Abschluss-Aktion: {0} ({1} auf {2}) ===", t(after_label(action)), cmd, host))
    rc, out = core.remote_exec.run(host, "nohup sh -c " + shlex.quote("sleep 5; " + cmd) + " >/dev/null 2>&1 &", timeout=60)
    if rc != 0:
        w(t("=== Abschluss-Aktion fehlgeschlagen (Code {0}): {1} ===", rc, out.strip()[-300:]))
    try:
        core.bell.add("after_action", t("⏻ {0}: {1}", job.get("name", job_id), t(after_label(action), lang=core.i18n.default_lang),
                                        lang=core.i18n.default_lang), host, job=job_id)
    except Exception:  # noqa: BLE001
        pass


# ================================================================= Aufgaben-Vorlagen
TPL_FIELDS = ("direction", "conflict", "trigger", "schedule", "live_interval", "live_mode", "live_full", "excludes", "min_size", "max_size",
              "include_source_dir", "delete_excluded", "no_delete", "nosync", "verify", "verify_method", "restore_test", "restore_files",
              "restore_max_mb", "delete_guard", "delete_guard_min", "space_check", "space_min_gb", "retry", "retry_on",
              "versioning", "versions_keep", "versions_days", "versions_gfs", "keep_daily", "keep_weekly", "keep_monthly", "keep_yearly",
              "compare", "compare_window", "speed", "track_renames", "priority", "max_delete", "dry_run", "window", "usage_track",
              "cond_reachable", "cond_net", "cond_net_value", "cond_retry", "cond_max_wait", "selfheal_off", "dest_lock_skip",
              "end_action", "end_when", "notify_mode", "notify_when", "tags", "note", "bw")
BUILTIN_TEMPLATES = {
    "b_photos": {"name": "Fotos und Dokumente sichern (mit Papierkorb)", "builtin": True,
                 "fields": {"trigger": "time", "schedule": "0 3 * * *", "versioning": True, "versions_gfs": True, "keep_daily": "7",
                            "keep_weekly": "4", "keep_monthly": "12", "keep_yearly": "2", "delete_guard": "20", "verify": "weekly",
                            "restore_test": "monthly", "retry": "5, 15, 60", "excludes": "Thumbs.db\n.DS_Store\n*.tmp\n~$*",
                            "notify_when": "fail"}},
    "b_nas": {"name": "NAS auf NAS spiegeln (Nacht, Wake-on-LAN-tauglich)", "builtin": True,
              "fields": {"trigger": "time", "schedule": "0 2 * * *", "window": {"start": "01:00", "end": "07:00", "days": [0, 1, 2, 3, 4, 5, 6],
                                                                                "mode": "resume"},
                         "speed": "fast", "delete_guard": "20", "space_check": "warn", "retry": "15, 60", "cond_reachable": True,
                         "end_action": "none", "versioning": True, "versions_days": "30"}},
    "b_live": {"name": "Arbeitsordner live sichern", "builtin": True,
               "fields": {"trigger": "live", "live_interval": "5", "live_mode": "fast", "live_full": "0 3 * * *", "versioning": True,
                          "versions_days": "14", "excludes": "*.tmp\n~$*\n.~lock.*#"}},
    "b_cloud": {"name": "In die Cloud (schonend, verschlüsselt einrichtbar)", "builtin": True,
                "fields": {"trigger": "time", "schedule": "30 1 * * *", "speed": "gentle", "compare": "size", "retry": "10, 30, 120",
                           "retry_on": "network", "delete_guard": "15", "verify": "weekly", "verify_method": "size"}},
}


def templates_all():
    user = core.DB.meta("job_templates")
    try:
        user = json.loads(user) if user else {}
    except ValueError:
        user = {}
    out = {k: dict(v) for k, v in BUILTIN_TEMPLATES.items()}
    out.update(user)
    return out


def _save_user_templates(d):
    core.DB.set_meta("job_templates", json.dumps({k: v for k, v in d.items() if not v.get("builtin")}, ensure_ascii=False))


def template_from_job(job, name, by=""):
    if not (name or "").strip():
        raise ValueError(t("Bitte einen Namen für die Vorlage angeben."))
    fields = {k: job[k] for k in TPL_FIELDS if k in job and job[k] not in (None, "")}
    tid = "t_" + secrets.token_hex(4)
    d = templates_all()
    d[tid] = {"name": name.strip()[:100], "fields": fields, "created": time.strftime("%Y-%m-%d %H:%M"), "by": by,
              "from_job": job.get("name", "")}
    _save_user_templates(d)
    return tid


def template_delete(tid):
    d = templates_all()
    if tid not in d:
        raise KeyError(tid)
    if d[tid].get("builtin"):
        raise ValueError(t("Eingebaute Vorlagen lassen sich nicht löschen."))
    d.pop(tid)
    _save_user_templates(d)


def template_fields(tid):
    tp = templates_all().get(tid)
    return dict(tp["fields"]) if tp else None


def templates_view():
    return [{"id": k, "name": t(v["name"]) if v.get("builtin") else v["name"], "builtin": bool(v.get("builtin")),
             "created": v.get("created", ""), "by": v.get("by", ""), "from_job": v.get("from_job", ""),
             "fields": v.get("fields", {})} for k, v in sorted(templates_all().items(), key=lambda kv: (not kv[1].get("builtin"), kv[1]["name"].lower()))]


# ================================================================= Dateifilter-Tester
FILTER_TEST_MAX = 2000


def filter_test(job, paths=None, from_source=False, limit=FILTER_TEST_MAX):
    """Welche Pfade nimmt die Aufgabe mit? paths: Liste relativer Pfade (Ordner mit / am Ende). from_source: echte Dateien
    der Quelle auflisten (hoechstens limit). Liefert {"items": [{"path", "included", "dir"}], "included", "excluded", "note"}."""
    fargs = core.filter_args(job)
    note = ""
    if from_source:
        src = job.get("source") or ""
        if not src:
            raise ValueError(t("Bitte zuerst die Quelle eintragen."))
        rc_all, out_all = core.rclone("lsf", "-R", "--max-depth", "6", src, timeout=180)
        if rc_all != 0:
            raise ValueError(t("Quelle nicht lesbar: {0}", out_all.strip()[-300:]))
        rc_in, out_in = core.rclone("lsf", "-R", "--max-depth", "6", *fargs, src, timeout=180)
        all_p = [x for x in out_all.splitlines() if x.strip()][:limit]
        inc = set(x for x in out_in.splitlines() if x.strip())
        if len(out_all.splitlines()) > limit:
            note = t("Es werden die ersten {0} Einträge der Quelle gezeigt (bis 6 Ebenen tief).", limit)
        items = [{"path": p, "dir": p.endswith("/"), "included": p in inc} for p in all_p]
    else:
        paths = [p.strip().replace("\\", "/").lstrip("/") for p in (paths or []) if p and p.strip()][:limit]
        if not paths:
            raise ValueError(t("Bitte mindestens einen Pfad eintragen, z. B. Fotos/2026/bild.jpg oder Temp/ für einen Ordner."))
        tmp = tempfile.mkdtemp(prefix="msfilter-")
        try:
            for p in paths:
                if ".." in p.split("/"):
                    continue
                full = os.path.join(tmp, *[x for x in p.split("/") if x])
                if p.endswith("/"):
                    os.makedirs(full, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    open(full, "a").close()
            nosize, skip = [], False
            for a in fargs:
                if skip:
                    skip = False
                    continue
                if a in ("--max-size", "--min-size"):
                    skip = True
                    continue
                nosize.append(a)
            rc, out = core.rclone("lsf", "-R", *nosize, tmp, timeout=60)
            if rc != 0:
                raise ValueError(out.strip()[-300:])
            inc = set(x for x in out.splitlines() if x.strip())
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
        items = [{"path": p, "dir": p.endswith("/"), "included": (p in inc) or (p.rstrip("/") + "/" in inc)} for p in paths]
        if job.get("min_size") or job.get("max_size"):
            note = t("Größenfilter (min./max. Größe) lassen sich mit eingetippten Pfaden nicht prüfen; dafür „Mit der Quelle testen“ nutzen.")
    if core.has_selection(job):
        note = (note + " " if note else "") + t("Die Aufgabe hat eine Auswahl: nur ausgewählte Dateien und Ordner werden gespiegelt.")
    return {"items": items, "included": sum(1 for x in items if x["included"]),
            "excluded": sum(1 for x in items if not x["included"]), "note": note, "filters": fargs}


# ================================================================= Warteschlange umsortieren
def queue_move(job_id, action, prio=None):
    """action: top, up, down, bottom oder prio (mit prio high/normal/low). Liefert True, wenn gefunden."""
    with core._lock:
        q = core._queue
        q.sort(key=lambda x: (core.PRIO_ORDER.get(x["prio"], 1), x["seq"]))
        idx = next((i for i, x in enumerate(q) if x["id"] == job_id), None)
        if idx is None:
            return False
        item = q[idx]
        if action == "prio" and prio in core.PRIORITIES:
            item["prio"] = prio
            return True
        order = list(q)
        order.pop(idx)
        if action == "top":
            new = 0
        elif action == "bottom":
            new = len(order)
        elif action == "up":
            new = max(0, idx - 1)
        elif action == "down":
            new = min(len(order), idx + 1)
        else:
            return False
        order.insert(new, item)
        # Reihenfolge festschreiben: Prioritaet des Nachbarn uebernehmen, damit die Sortierung die Position haelt
        if new > 0 and action in ("up", "top", "down", "bottom"):
            nb = order[new - 1] if action in ("down", "bottom") else order[new + 1] if new + 1 < len(order) else None
            if nb is not None:
                item["prio"] = nb["prio"]
        elif new == 0 and len(order) > 1:
            item["prio"] = order[1]["prio"] if core.PRIO_ORDER.get(order[1]["prio"], 1) <= core.PRIO_ORDER.get(item["prio"], 1) else item["prio"]
        for n, x in enumerate(order):
            x["seq"] = n + 1
        core._queue_seq[0] = max(core._queue_seq[0], len(order) + 1)
        q[:] = order
    return True
