"""MQTT fuer Home Assistant (seit 1.58.0, Steuerung ausgebaut in 1.60.3): Status und Fortschritt aller Aufgaben live,
mit automatischer Erkennung (MQTT-Discovery) und auf Wunsch Befehlen.

Themen (Basis = Einstellung mqtt_topic, Standard "mirrorsync"):
  <basis>/status                 online / offline (Last Will, behalten)
  <basis>/state                  JSON: laufende, wartende, fehlgeschlagene Aufgaben, Wartungsmodus, Health, Bandbreite
  <basis>/update/state           JSON fuer die Home-Assistant-Update-Entitaet (nur installed_version, latest_version, title,
                                 release_url, release_summary, in_progress: HA lehnt weitere Schluessel ab)
  <basis>/update/info            JSON: update_available, checked, can_install, auto, auto_days … (Attribute)
  <basis>/job/<id>/state         JSON: Status, Fortschritt, Tempo, Restzeit, Fehler, freier Speicher, letzter/naechster Lauf
  <basis>/group/<id>/state       JSON: Aufgaben-Gruppe (laeuft, aktuelle Aufgabe, erledigt)
  <basis>/env/<id>/state         JSON: Umgebung (online, Version, ausstehende Aenderungen)
Befehle (nur mit mqtt_commands und dem passenden Befehlsbereich):
  <basis>/job/<id>/set           run | dry | verify | restore | retry | stop | pause | resume | approve | dismiss   (Aufgaben/Freigaben)
  <basis>/job/<id>/pause/set     ON | OFF                                                                            (Aufgaben)
  <basis>/group/<id>/set         run | dry | stop                                                                    (Aufgaben)
  <basis>/update/set             check | install | smart                                                                    (Updates)
  <basis>/system/set             restart | backup                                                                    (System)
  <basis>/maintenance/set        ON | OFF                                                                            (System)
  <basis>/bandwidth/set          ON (Limit aktiv) | OFF (Limit ausgesetzt)                                           (System)
Discovery-Konfiguration unter <praefix>/<komponente>/mirrorsync/<objekt>/config (behalten).
"""
import json
import re
import threading
import time

core = None
DEFAULTS = {"mqtt_enabled": False, "mqtt_host": "", "mqtt_port": "1883", "mqtt_tls": False, "mqtt_tls_insecure": False,
            "mqtt_user": "", "mqtt_password": "", "mqtt_topic": "mirrorsync", "mqtt_discovery": True,
            "mqtt_discovery_prefix": "homeassistant", "mqtt_interval": "10", "mqtt_commands": False, "mqtt_client_id": "",
            "mqtt_cmd_jobs": True, "mqtt_cmd_approve": True, "mqtt_cmd_update": True, "mqtt_cmd_system": True, "mqtt_cmd_bell": True,
            "mqtt_space": True, "mqtt_space_interval": "60"}
SECRET = ("mqtt_password",)
# Befehlsbereiche (seit 1.60.3): einzeln abschaltbar, damit z. B. Updates oder Neustart nicht ueber MQTT moeglich sind
CMD_AREAS = ("jobs", "approve", "update", "system", "bell")
JOB_CMDS = ("run", "start", "dry", "test", "verify", "restore", "retry", "stop", "pause", "resume")
TOPIC_RE = re.compile(r"^[A-Za-z0-9_\-/]{1,80}$")
_lock = threading.RLock()
_state = {"client": None, "cfg": None, "connected": False, "error": "", "since": "", "sent": 0, "last": 0.0, "known": set(),
          "known_groups": set(), "known_envs": set(), "last_cmd": ""}
_space = {}          # job_id -> {"free", "total", "at"} (freier Speicher am Ziel, im Hintergrund gemessen)
_space_state = {"last": 0.0, "busy": False}
_wake = threading.Event()
_thread = None


def settings(s=None):
    s = s or core.load_settings()
    return {k: s.get(k, v) for k, v in DEFAULTS.items()}


def _cfg_key(c):
    return json.dumps({k: c[k] for k in c if k not in ("mqtt_interval", "mqtt_space_interval")}, sort_keys=True)


def status():
    """Verbindungsstatus fuer GUI/API (ohne Passwort)."""
    with _lock:
        return {"enabled": bool((_state["cfg"] or {}).get("mqtt_enabled")), "connected": _state["connected"],
                "error": _state["error"], "since": _state["since"], "messages": _state["sent"], "last_command": _state["last_cmd"]}


def base():
    return ((_state["cfg"] or {}).get("mqtt_topic") or "mirrorsync").strip("/")


def _slug(v):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(v))


def allowed(area, c=None):
    """Ist der Befehlsbereich (jobs, approve, update, system) erlaubt? Braucht immer mqtt_commands."""
    c = c or _state["cfg"] or {}
    return bool(c.get("mqtt_commands")) and c.get("mqtt_cmd_" + area, True) is not False


def commands_view(c=None):
    """Welche Befehle gerade moeglich sind (fuer GUI, API und MCP)."""
    c = c or settings()
    b = (c.get("mqtt_topic") or "mirrorsync").strip("/")
    out = []
    if allowed("jobs", c):
        out += [{"topic": f"{b}/job/<id>/set", "payloads": ["run", "dry", "verify", "restore", "retry", "stop", "pause", "resume"]},
                {"topic": f"{b}/job/<id>/pause/set", "payloads": ["ON", "OFF"]},
                {"topic": f"{b}/group/<id>/set", "payloads": ["run", "dry", "stop"]}]
    if allowed("approve", c):
        out.append({"topic": f"{b}/job/<id>/set", "payloads": ["approve", "dismiss"]})
    if allowed("update", c):
        out.append({"topic": f"{b}/update/set", "payloads": ["check", "install", "smart"] if core.selfupdate_possible() else ["check", "smart"]})
    if allowed("bell", c):
        out.append({"topic": f"{b}/bell/set", "payloads": ["read_all"]})
    if allowed("system", c):
        out += [{"topic": f"{b}/system/set", "payloads": ["restart", "backup"]},
                {"topic": f"{b}/maintenance/set", "payloads": ["ON", "OFF"]},
                {"topic": f"{b}/bandwidth/set", "payloads": ["ON", "OFF"]}]
    return out


# ---------------------------------------------------------------- Daten
STATUS_TEXT = {"ok": "OK", "fehler": "Fehler", "laeuft": "läuft", "gestoppt": "gestoppt", "abgebrochen": "abgebrochen",
               "freigabe": "Freigabe nötig", "wartet": "wartet", "pausiert": "pausiert", "noch_nie": "noch nie"}
_SPEED_RE = re.compile(r",\s*([\d.]+)\s*([KMGTP]?)i?B/s")
_ETA_RE = re.compile(r"ETA\s+([0-9hdmsw.]+)")
_UNIT = {"": 1 / 1e6, "K": 1024 / 1e6, "M": 1024 ** 2 / 1e6, "G": 1024 ** 3 / 1e6, "T": 1024 ** 4 / 1e6, "P": 1024 ** 5 / 1e6}


def parse_stats(text):
    """rclone-Statuszeile ('1.2 GiB / 5 GiB, 24%, 12.3 MiB/s, ETA 5m10s') -> (Tempo in MB/s, Restzeit in s)."""
    speed = eta = None
    m = _SPEED_RE.search(text or "")
    if m:
        try:
            speed = round(float(m.group(1)) * _UNIT[m.group(2)], 2)
        except ValueError:
            speed = None
    m = _ETA_RE.search(text or "")
    if m:
        secs, ok = 0.0, False
        for num, unit in re.findall(r"([\d.]+)([wdhms])", m.group(1)):
            try:
                secs += float(num) * {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}[unit]
                ok = True
            except ValueError:
                pass
        eta = int(secs) if ok else None
    return speed, eta


def iso_time(v):
    """'2026-11-28 09:08:01', '28.11.2026 09:08' oder datetime -> ISO mit Zeitzone (fuer device_class timestamp)."""
    import datetime
    if not v:
        return None
    if isinstance(v, datetime.datetime):
        d = v
    else:
        d = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                d = datetime.datetime.strptime(str(v), fmt)
                break
            except ValueError:
                pass
        if d is None:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=core.TZINFO)
    return d.isoformat(timespec="seconds")


def _gb(v):
    return round(v / 1e9, 2) if isinstance(v, (int, float)) else None


def job_state(jid, j, jobs=None):
    running = jid in core._running
    queued = core.queue_pos(jid)
    pct, stats = (0, "")
    if running and core._current_run.get(jid):
        pct, stats = core.run_progress(core.run_log_path(jid, core._current_run[jid]))
    speed, eta = parse_stats(stats) if running else (None, None)
    h = (j.get("history") or [{}])[0]
    status = "laeuft" if running else ("wartet" if queued else (j.get("last_status") or "noch_nie"))
    if not running and not queued and core.is_paused(j):
        status = "pausiert"
    if not running and j.get("delete_hold"):
        status = "freigabe"
    hold = j.get("delete_hold") or {}
    sp = _space.get(jid) or j.get("dest_space") or {}
    free, total = sp.get("free"), sp.get("total")
    try:
        health = core.monitor.job_health(jid, j)
    except Exception:  # noqa: BLE001
        health = {"ok": True, "status": "ok"}
    extra = [t for t in core.extra_targets(j) if t.get("on")] if not core.is_bisync(j) else []
    return {"name": j.get("name", jid), "status": status, "status_text": core.i18n.t(STATUS_TEXT.get(status, status), lang=core.i18n.default_lang),
            "running": running, "progress": pct if running else (100 if h.get("status") == "ok" else 0), "stats": stats,
            "speed": speed if running else 0, "eta": eta if running else None,
            "queued": queued, "enabled": bool(j.get("enabled")), "paused": bool(core.is_paused(j)),
            "paused_until": iso_time(j.get("paused_until")) if core.is_paused(j) else None,
            "last_run": iso_time(j.get("last_run")), "last_status": j.get("last_status") or "",
            "last_duration": h.get("duration"), "last_copied": h.get("copied"), "last_deleted": h.get("deleted"),
            "last_errors": h.get("errors") or 0, "last_bytes": h.get("bytes"), "next_run": iso_time(core.next_start(jobs or core.load_jobs(), jid)[0]),
            "source": j.get("source", ""), "dest": core.effective_dest(j), "tags": core.job_tags(j), "priority": j.get("priority") or "normal",
            "problem": not health.get("ok", True), "health": health.get("status"),
            "delete_hold": bool(hold), "hold_deleted": hold.get("deleted"), "hold_total": hold.get("total"), "hold_pct": hold.get("pct"),
            "targets": 1 + len(extra), "failed_targets": len(core.failed_targets(j)) if extra else 0,
            "verify": (j.get("last_verify") or {}).get("result"), "verify_at": iso_time((j.get("last_verify") or {}).get("at")),
            "restore_test": (j.get("last_restore") or {}).get("result"), "restore_test_at": iso_time((j.get("last_restore") or {}).get("at")),
            "free_gb": _gb(free), "total_gb": _gb(total),
            "free_pct": round(free * 100 / total, 1) if isinstance(free, (int, float)) and total else None,
            "space_at": iso_time(sp.get("at"))}


def global_state(jobs):
    m = core.maintenance_state()
    s = core.load_settings()
    try:
        h = core.monitor.health()
    except Exception:  # noqa: BLE001
        h = {"ok": True, "summary": ""}
    bw = s.get("bw") or {}
    has_bw = bool(bw.get("up") or bw.get("down") or bw.get("rules"))
    return {"version": core.VERSION, "running": [jobs[x]["name"] for x in core._running if x in jobs], "running_count": len(core._running),
            "queued_count": len(core._queue), "queue": [q["name"] for q in core.queue_view()],
            "failed_count": sum(1 for j in jobs.values() if j.get("last_status") == "fehler"),
            "hold_count": sum(1 for j in jobs.values() if j.get("delete_hold")),
            "jobs": len(jobs), "maintenance": bool(m), "maintenance_until": (m or {}).get("until") or "",
            "health": "ok" if h.get("ok") else "error", "problem": not h.get("ok"), "health_summary": (h.get("summary") or "")[:250],
            "bw_limit": has_bw and not s.get("bw_off"), "bw_configured": has_bw, "bw_off": bool(s.get("bw_off")),
            "bw_text": core.bwlimit.describe(bw, s.get("bw_unit") or "MB/s") if has_bw else "",
            "time": time.strftime("%Y-%m-%dT%H:%M:%S")}


def bell_state():
    """Glocke fuer Home Assistant: ungelesene Meldungen des eingestellten Benutzers (Einstellung mqtt_bell_user)."""
    try:
        user = core.bell.mqtt_user()
        acc = core.bell.mqtt_access(user)
        rows, unread = core.bell.items(user, acc, limit=5, unread_only=True)
        return {"unread": unread, "user": user, "latest": [{"title": r["title"], "time": r["ts"], "level": r["level"]} for r in rows],
                "latest_title": rows[0]["title"] if rows else ""}
    except Exception:  # noqa: BLE001
        return {"unread": 0, "latest": []}


def update_state():
    """Fuer die Home-Assistant-Update-Entitaet."""
    u = core.update_status()
    try:
        su = core.selfupdate_status()
    except Exception:  # noqa: BLE001
        su = {}
    st = (su.get("state") or {}).get("state") if isinstance(su.get("state"), dict) else ""
    latest = u.get("latest") if u.get("update_available") else u.get("current")   # HA zeigt sonst evtl. ein „Update“ auf eine aeltere Version
    # Home Assistant prueft das JSON streng: nur diese Schluessel, sonst bleibt die Entitaet „Unbekannt“ (Fehler in 1.60.3)
    out = {"installed_version": u.get("current"), "latest_version": latest, "title": "MirrorSync",
           "release_url": u.get("url"), "in_progress": st in ("pulling", "running")}
    if u.get("notes"):
        out["release_summary"] = u["notes"][:250]
    return out


def update_info():
    """Zusatzangaben zum Update (eigenes Thema, als Attribute in Home Assistant)."""
    u = core.update_status()
    try:
        su = core.selfupdate_status()
    except Exception:  # noqa: BLE001
        su = {}
    st = (su.get("state") or {}).get("state") if isinstance(su.get("state"), dict) else ""
    return {"update_available": bool(u.get("update_available")), "latest": u.get("latest") or "", "current": u.get("current"),
            "checked": iso_time(u.get("checked")), "error": u.get("error") or "", "can_install": bool(core.selfupdate_possible()),
            "last_update_state": st or "", "auto": bool(su.get("auto")), "auto_time": su.get("time") or "",
            "auto_days": su.get("days") or [], "button": update_button_label()}


def update_button_label():
    """Beschriftung des Update-Knopfs: „Jetzt aktualisieren“ (bzw. „Update verfügbar“ ohne Installieren) oder „Kein Update verfügbar“."""
    t = lambda x: core.i18n.t(x, lang=core.i18n.default_lang)
    u = core.update_status()
    if u.get("update_available"):
        return t("Jetzt aktualisieren") if allowed("update") and core.selfupdate_possible() else t("Update verfügbar")
    return t("Kein Update verfügbar")


def group_state(gid, grp, jobs):
    r = core.jobgroups.run_state(gid) or {}
    return {"name": grp.get("name", gid), "running": r.get("state") == "läuft", "state": r.get("state") or "",
            "current": (jobs.get(r.get("current")) or {}).get("name", r.get("current") or ""), "done": len(r.get("done") or []),
            "total": r.get("total") or len(grp.get("jobs") or []), "started": iso_time(r.get("started")),
            "jobs": [jobs[x]["name"] for x in (grp.get("jobs") or []) if x in jobs]}


def env_state(e):
    return {"name": e.get("name", ""), "online": bool(e.get("online")), "refused": bool(e.get("refused")),
            "version": e.get("version") or "", "pending": e.get("pending") or 0, "failed": e.get("failed") or 0,
            "last_ok": iso_time(e.get("last_ok")), "last_error": e.get("last_error") or "", "url": e.get("url", "")}


# ---------------------------------------------------------------- freier Speicher am Ziel (im Hintergrund)
def _space_due(c):
    if not c.get("mqtt_space", True) or _space_state["busy"]:
        return False
    try:
        every = max(10, min(1440, int(c.get("mqtt_space_interval") or 60))) * 60
    except ValueError:
        every = 3600
    return time.time() - _space_state["last"] >= every


def _measure_space():
    _space_state["busy"] = True
    try:
        for jid, j in core.load_jobs().items():
            if core.is_bisync(j):
                continue
            try:
                sp = core.dest_space(j)
            except Exception:  # noqa: BLE001
                sp = None
            if sp:
                _space[jid] = sp
    finally:
        _space_state.update(busy=False, last=time.time())
    push()


# ---------------------------------------------------------------- Home Assistant Discovery
def _device():
    return {"identifiers": ["mirrorsync"], "name": "MirrorSync", "manufacturer": "MirrorSync", "model": "rclone mirror",
            "sw_version": core.VERSION, "configuration_url": (core.load_settings().get("public_url") or "").strip() or None}


def _pre():
    return ((_state["cfg"] or {}).get("mqtt_discovery_prefix") or "homeassistant").strip("/")


def _disc(cl, comp, obj_id, cfg):
    cfg = dict(cfg, availability_topic=base() + "/status", device=_device())
    cfg["device"] = {k: v for k, v in cfg["device"].items() if v}
    cl.publish(f"{_pre()}/{comp}/mirrorsync/{obj_id}/config", json.dumps(cfg, ensure_ascii=False), qos=1, retain=True)
    _state.setdefault("published", set()).add((comp, obj_id))


def _undisc(cl, obj_ids):
    for comp, oid in obj_ids:
        cl.publish(f"{_pre()}/{comp}/mirrorsync/{oid}/config", "", qos=1, retain=True)
        _state.setdefault("published", set()).discard((comp, oid))


JOB_SENSORS = ("status", "progress", "last_run", "next_run", "speed", "eta", "errors", "free", "free_pct")
JOB_BUTTONS = ("run", "dry", "verify", "restore", "retry", "stop", "approve", "dismiss")


def _job_objects(jid):
    s = _slug(jid)
    return ([("sensor", f"{s}_{k}") for k in JOB_SENSORS] + [("binary_sensor", f"{s}_{k}") for k in ("running", "problem", "hold")]
            + [("button", f"{s}_{k}") for k in JOB_BUTTONS] + [("switch", f"{s}_pause")])


def _group_objects(gid):
    s = _slug(gid)
    return [("binary_sensor", f"group_{s}_running"), ("button", f"group_{s}_run"), ("button", f"group_{s}_dry"),
            ("button", f"group_{s}_stop")]


def _env_objects(eid):
    return [("binary_sensor", f"env_{_slug(eid)}_online"), ("sensor", f"env_{_slug(eid)}_version")]


def _btn(cl, on, comp_id, cfg):
    """Knopf/Schalter veroeffentlichen oder (Befehl nicht erlaubt) entfernen."""
    comp, oid = comp_id
    if on:
        _disc(cl, comp, oid, cfg)
    else:
        _undisc(cl, [comp_id])


def _ids_sig(jobs=None):
    """Kennung aller Aufgaben, Gruppen und Umgebungen (mit Namen). Aendert sie sich, wird die Discovery neu gesendet,
    damit neue Eintraege erscheinen, umbenannte ihren Namen bekommen und geloeschte aus Home Assistant verschwinden (seit 1.62.4)."""
    try:
        jobs = jobs if jobs is not None else core.load_jobs()
        groups = core.group_store.load()
    except Exception:  # noqa: BLE001
        return None
    return (tuple(sorted((k, v.get("name", "")) for k, v in jobs.items())),
            tuple(sorted((k, v.get("name", "")) for k, v in groups.items())),
            tuple(sorted((e["id"], e.get("name", "")) for e in _envs())))


def _on_disc_config(msg):
    """Gespeicherte (retained) Discovery-Eintraege dieses Geraets einsammeln, um Ueberbleibsel zu finden."""
    parts = msg.topic.split("/")
    if len(parts) >= 4 and msg.retain and msg.payload:
        _state.setdefault("seen", set()).add((parts[-4], parts[-2]))


def _clean_orphans(cl):
    """Discovery-Eintraege im Broker, die MirrorSync nicht mehr sendet (z. B. geloeschte Umgebung, Aufgabe oder Gruppe,
    auch aus der Zeit vor einem Neustart), aus Home Assistant entfernen."""
    seen = _state.pop("seen", set())
    try:
        cl.unsubscribe(_pre() + "/+/mirrorsync/+/config")
    except Exception:  # noqa: BLE001
        pass
    for comp, oid in seen - _state.get("published", set()):
        _undisc(cl, [(comp, oid)])
        for kind, pre in (("env", "env_"), ("group", "group_")):
            if oid.startswith(pre):
                cl.publish(f"{base()}/{kind}/{oid[len(pre):].rsplit('_', 1)[0]}/state", "", qos=1, retain=True)


def discovery(cl, jobs):
    _state["published"] = set()
    _state["ids"] = _ids_sig(jobs)
    b = base()
    t = lambda x: core.i18n.t(x, lang=core.i18n.default_lang)
    cj, ca, cu, cs = allowed("jobs"), allowed("approve"), allowed("update"), allowed("system")
    st = b + "/state"
    _disc(cl, "sensor", "running", {"name": t("Laufende Aufgaben"), "unique_id": "mirrorsync_running", "state_topic": st,
                                    "value_template": "{{ value_json.running_count }}", "icon": "mdi:sync",
                                    "json_attributes_topic": st})
    _disc(cl, "sensor", "queued", {"name": t("Wartende Aufgaben"), "unique_id": "mirrorsync_queued", "state_topic": st,
                                   "value_template": "{{ value_json.queued_count }}", "icon": "mdi:timer-sand"})
    _disc(cl, "sensor", "failed", {"name": t("Fehlgeschlagene Aufgaben"), "unique_id": "mirrorsync_failed", "state_topic": st,
                                   "value_template": "{{ value_json.failed_count }}", "icon": "mdi:alert-circle"})
    _disc(cl, "sensor", "holds", {"name": t("Offene Löschwarnungen"), "unique_id": "mirrorsync_holds", "state_topic": st,
                                  "value_template": "{{ value_json.hold_count }}", "icon": "mdi:delete-alert"})
    _disc(cl, "binary_sensor", "problem", {"name": t("Health-Check"), "unique_id": "mirrorsync_problem", "state_topic": st,
                                           "value_template": "{{ 'ON' if value_json.problem else 'OFF' }}", "device_class": "problem",
                                           "json_attributes_topic": st,
                                           "json_attributes_template": "{{ {'summary': value_json.health_summary} | tojson }}"})
    _disc(cl, "sensor", "version", {"name": t("Version"), "unique_id": "mirrorsync_version", "state_topic": st,
                                    "value_template": "{{ value_json.version }}", "icon": "mdi:tag", "entity_category": "diagnostic"})
    # Update-Entitaet: installierte und neueste Version, Installieren nur mit Befehlsbereich „Updates“ und wenn moeglich
    upd = {"name": t("Update"), "unique_id": "mirrorsync_update", "state_topic": b + "/update/state", "device_class": "firmware",
           "json_attributes_topic": b + "/update/info",
           "title": "MirrorSync", "entity_picture": "https://raw.githubusercontent.com/DerMilderJoghurt/mirrorsync/main/app/static/icon-192.png"}
    if cu and core.selfupdate_possible():
        upd.update(command_topic=b + "/update/set", payload_install="install")
    _disc(cl, "update", "update", upd)
    _update_button(cl, force=True)
    # System
    _btn(cl, cs, ("button", "restart"), {"name": t("Neu starten"), "unique_id": "mirrorsync_restart", "command_topic": b + "/system/set",
                                         "payload_press": "restart", "device_class": "restart", "entity_category": "config"})
    _btn(cl, cs, ("button", "backup"), {"name": t("Sicherung jetzt ausführen"), "unique_id": "mirrorsync_backup",
                                        "command_topic": b + "/system/set", "payload_press": "backup", "icon": "mdi:content-save",
                                        "entity_category": "config"})
    _btn(cl, cs, ("switch", "bandwidth"), {"name": t("Bandbreiten-Limit"), "unique_id": "mirrorsync_bandwidth", "state_topic": st,
                                           "value_template": "{{ 'OFF' if value_json.bw_off else 'ON' }}",
                                           "command_topic": b + "/bandwidth/set", "icon": "mdi:speedometer-slow"})
    if cs:
        _disc(cl, "switch", "maintenance", {"name": t("Wartungsmodus"), "unique_id": "mirrorsync_maintenance", "state_topic": st,
                                            "value_template": "{{ 'ON' if value_json.maintenance else 'OFF' }}",
                                            "command_topic": b + "/maintenance/set", "icon": "mdi:wrench"})
        _undisc(cl, [("binary_sensor", "maintenance")])
    else:
        _disc(cl, "binary_sensor", "maintenance", {"name": t("Wartungsmodus"), "unique_id": "mirrorsync_maintenance_state",
                                                   "state_topic": st, "icon": "mdi:wrench",
                                                   "value_template": "{{ 'ON' if value_json.maintenance else 'OFF' }}"})
        _undisc(cl, [("switch", "maintenance")])
    if not cs:
        _disc(cl, "binary_sensor", "bandwidth", {"name": t("Bandbreiten-Limit"), "unique_id": "mirrorsync_bandwidth_state",
                                                 "state_topic": st, "icon": "mdi:speedometer-slow",
                                                 "value_template": "{{ 'OFF' if value_json.bw_off else 'ON' }}"})
    else:
        _undisc(cl, [("binary_sensor", "bandwidth")])
    # Glocke (seit 1.61.0): ungelesene Meldungen als Zaehler, Knopf „alle gelesen“
    _disc(cl, "sensor", "bell_unread", {"name": t("Ungelesene Meldungen"), "unique_id": "mirrorsync_bell_unread", "state_topic": b + "/bell/state",
                                        "value_template": "{{ value_json.unread }}", "icon": "mdi:bell-badge",
                                        "json_attributes_topic": b + "/bell/state", "state_class": "measurement"})
    _btn(cl, allowed("bell"), ("button", "bell_read"), {"name": t("Alle Meldungen gelesen"), "unique_id": "mirrorsync_bell_read",
                                                         "command_topic": b + "/bell/set", "payload_press": "read_all", "icon": "mdi:bell-check"})
    space = (_state["cfg"] or {}).get("mqtt_space", True)
    now = set()
    for jid, j in jobs.items():
        s = _slug(jid)
        jt = f"{b}/job/{s}/state"
        name = j.get("name", jid)
        now.add(jid)
        sen = lambda key, label, **kw: _disc(cl, "sensor", f"{s}_{key}", dict({"name": f"{name} {label}", "unique_id": f"mirrorsync_{s}_{key}",
                                                                                "state_topic": jt}, **kw))
        sen("status", t("Status"), value_template="{{ value_json.status_text }}", json_attributes_topic=jt, icon="mdi:folder-sync")
        sen("progress", t("Fortschritt"), value_template="{{ value_json.progress }}", unit_of_measurement="%", icon="mdi:progress-upload")
        sen("last_run", t("Letzter Lauf"), value_template="{{ value_json.last_run or None }}", device_class="timestamp")
        sen("next_run", t("Nächster Lauf"), value_template="{{ value_json.next_run or None }}", device_class="timestamp")
        sen("speed", t("Tempo"), value_template="{{ value_json.speed or 0 }}", unit_of_measurement="MB/s", device_class="data_rate",
            state_class="measurement")
        sen("eta", t("Restzeit"), value_template="{{ value_json.eta if value_json.eta is not none else None }}", unit_of_measurement="s",
            device_class="duration")
        sen("errors", t("Fehler (letzter Lauf)"), value_template="{{ value_json.last_errors or 0 }}", icon="mdi:alert",
            state_class="measurement")
        if space and not core.is_bisync(j):
            sen("free", t("Freier Speicher am Ziel"), value_template="{{ value_json.free_gb if value_json.free_gb is not none else None }}",
                unit_of_measurement="GB", device_class="data_size", state_class="measurement")
            sen("free_pct", t("Freier Speicher am Ziel (%)"),
                value_template="{{ value_json.free_pct if value_json.free_pct is not none else None }}", unit_of_measurement="%",
                icon="mdi:harddisk")
        else:
            _undisc(cl, [("sensor", f"{s}_free"), ("sensor", f"{s}_free_pct")])
        _disc(cl, "binary_sensor", f"{s}_running", {"name": f"{name} " + t("läuft"), "unique_id": f"mirrorsync_{s}_running",
                                                     "state_topic": jt, "value_template": "{{ 'ON' if value_json.running else 'OFF' }}",
                                                     "device_class": "running"})
        _disc(cl, "binary_sensor", f"{s}_problem", {"name": f"{name} " + t("Problem"), "unique_id": f"mirrorsync_{s}_problem",
                                                     "state_topic": jt, "value_template": "{{ 'ON' if value_json.problem else 'OFF' }}",
                                                     "device_class": "problem"})
        _disc(cl, "binary_sensor", f"{s}_hold", {"name": f"{name} " + t("Löschwarnung"), "unique_id": f"mirrorsync_{s}_hold",
                                                  "state_topic": jt, "value_template": "{{ 'ON' if value_json.delete_hold else 'OFF' }}",
                                                  "icon": "mdi:delete-alert"})
        cmd_t = f"{b}/job/{s}/set"
        multi = bool([x for x in core.extra_targets(j) if x.get("on")]) and not core.is_bisync(j)
        btns = [("run", t("Starten"), "mdi:play", cj), ("dry", t("Testlauf"), "mdi:test-tube", cj),
                ("verify", t("Prüflauf"), "mdi:check-decagram", cj and not core.is_bisync(j)),
                ("restore", t("Wiederherstellungs-Test"), "mdi:backup-restore", cj and not core.is_bisync(j)),
                ("retry", t("Fehlgeschlagene Ziele neu starten"), "mdi:restart-alert", cj and multi),
                ("stop", t("Stopp"), "mdi:stop", cj),
                ("approve", t("Löschwarnung freigeben"), "mdi:delete-forever", ca),
                ("dismiss", t("Löschwarnung verwerfen"), "mdi:delete-off", ca)]
        for key, label, icon, on in btns:
            _btn(cl, on, ("button", f"{s}_{key}"), {"name": f"{name} {label}", "unique_id": f"mirrorsync_{s}_{key}",
                                                    "command_topic": cmd_t, "payload_press": key, "icon": icon})
        _btn(cl, cj, ("switch", f"{s}_pause"), {"name": f"{name} " + t("Pausiert"), "unique_id": f"mirrorsync_{s}_pause",
                                                 "state_topic": jt, "value_template": "{{ 'ON' if value_json.paused else 'OFF' }}",
                                                 "command_topic": f"{b}/job/{s}/pause/set", "icon": "mdi:pause-circle"})
    for jid in _state["known"] - now:
        _undisc(cl, _job_objects(jid))
        cl.publish(f"{b}/job/{_slug(jid)}/state", "", qos=1, retain=True)
    _state["known"] = now
    # Aufgaben-Gruppen
    groups = core.group_store.load()
    for gid, grp in groups.items():
        s = _slug(gid)
        gt = f"{b}/group/{s}/state"
        name = t("Gruppe") + " " + grp.get("name", gid)
        _disc(cl, "binary_sensor", f"group_{s}_running", {"name": f"{name} " + t("läuft"), "unique_id": f"mirrorsync_group_{s}_running",
                                                           "state_topic": gt, "value_template": "{{ 'ON' if value_json.running else 'OFF' }}",
                                                           "device_class": "running", "json_attributes_topic": gt})
        for key, label, icon in (("run", t("Starten"), "mdi:play-box-multiple"), ("dry", t("Testlauf"), "mdi:test-tube"),
                                 ("stop", t("Stopp"), "mdi:stop")):
            _btn(cl, cj, ("button", f"group_{s}_{key}"), {"name": f"{name} {label}", "unique_id": f"mirrorsync_group_{s}_{key}",
                                                          "command_topic": f"{b}/group/{s}/set", "payload_press": key, "icon": icon})
    for gid in _state["known_groups"] - set(groups):
        _undisc(cl, _group_objects(gid))
        cl.publish(f"{b}/group/{_slug(gid)}/state", "", qos=1, retain=True)
    _state["known_groups"] = set(groups)
    # Umgebungen (weitere MirrorSync-Instanzen) mit Online-Status
    envs = {e["id"]: e for e in _envs()}
    for eid, e in envs.items():
        s = _slug(eid)
        et = f"{b}/env/{s}/state"
        name = t("Umgebung") + " " + (e.get("name") or eid)
        _disc(cl, "binary_sensor", f"env_{s}_online", {"name": f"{name} " + t("online"), "unique_id": f"mirrorsync_env_{s}_online",
                                                        "state_topic": et, "value_template": "{{ 'ON' if value_json.online else 'OFF' }}",
                                                        "device_class": "connectivity", "json_attributes_topic": et})
        _disc(cl, "sensor", f"env_{s}_version", {"name": f"{name} " + t("Version"), "unique_id": f"mirrorsync_env_{s}_version",
                                                  "state_topic": et, "value_template": "{{ value_json.version or None }}", "icon": "mdi:tag",
                                                  "entity_category": "diagnostic"})
    for eid in _state["known_envs"] - set(envs):
        _undisc(cl, _env_objects(eid))
        cl.publish(f"{b}/env/{_slug(eid)}/state", "", qos=1, retain=True)
    _state["known_envs"] = set(envs)


def _update_button(cl, force=False):
    """Knopf mit wechselnder Beschriftung (seit 1.60.4): drücken = installieren, wenn ein Update da ist, sonst nach Updates suchen.
    Home Assistant uebernimmt einen neuen Namen nur ueber die Discovery, darum wird sie bei jedem Wechsel neu gesendet."""
    if not (_state["cfg"] or {}).get("mqtt_discovery"):
        return
    label = update_button_label() if allowed("update") else ""
    if not force and label == _state.get("upd_label"):
        return
    _state["upd_label"] = label
    _btn(cl, bool(label), ("button", "update_check"),
         {"name": label, "unique_id": "mirrorsync_update_check", "command_topic": base() + "/update/set", "payload_press": "smart",
          "icon": "mdi:update", "json_attributes_topic": base() + "/update/info"})


def _envs():
    try:
        return core.envs.all_views()
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- Senden
def publish_all(cl, disc=False):
    jobs = core.load_jobs()
    b = base()
    if disc and (_state["cfg"] or {}).get("mqtt_discovery"):
        discovery(cl, jobs)
    n = 2
    cl.publish(b + "/state", json.dumps(global_state(jobs), ensure_ascii=False, default=str), qos=0, retain=True)
    cl.publish(b + "/update/state", json.dumps(update_state(), ensure_ascii=False, default=str), qos=0, retain=True)
    cl.publish(b + "/update/info", json.dumps(update_info(), ensure_ascii=False, default=str), qos=0, retain=True)
    cl.publish(b + "/bell/state", json.dumps(bell_state(), ensure_ascii=False, default=str), qos=0, retain=True)
    if not disc:
        _update_button(cl)
    for jid, j in jobs.items():
        cl.publish(f"{b}/job/{_slug(jid)}/state", json.dumps(job_state(jid, j, jobs), ensure_ascii=False, default=str), qos=0, retain=True)
        n += 1
    for gid, grp in core.group_store.load().items():
        cl.publish(f"{b}/group/{_slug(gid)}/state", json.dumps(group_state(gid, grp, jobs), ensure_ascii=False, default=str), qos=0, retain=True)
        n += 1
    for e in _envs():
        cl.publish(f"{b}/env/{_slug(e['id'])}/state", json.dumps(env_state(e), ensure_ascii=False, default=str), qos=0, retain=True)
        n += 1
    with _lock:
        _state["sent"] += n
        _state["last"] = time.time()


# ---------------------------------------------------------------- Befehle
def _audit(action, target, detail="", cat="run"):
    try:
        core.audit_add(cat, action, target, detail=detail, user="MQTT")
    except Exception:  # noqa: BLE001
        try:
            core.audit_log.add("MQTT", cat, action, target)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        _state["last_cmd"] = time.strftime("%Y-%m-%d %H:%M:%S") + f" · {action} · {target}"


def _later(fn, delay=1.0):
    """Lange oder beendende Befehle (Neustart, Update, Sicherung) nicht im MQTT-Thread ausfuehren."""
    def run():
        time.sleep(delay)
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"MQTT-Befehl: {e}", flush=True)
    threading.Thread(target=run, daemon=True).start()


def job_command(jid, payload):
    """Befehl fuer eine Aufgabe ausfuehren. Liefert (ok, text). Prueft die Befehlsbereiche."""
    jobs = core.load_jobs()
    j = jobs.get(jid)
    if not j:
        return False, "Aufgabe nicht gefunden."
    name = j.get("name", jid)
    if payload in ("approve", "dismiss"):
        if not allowed("approve"):
            return False, "Befehl nicht erlaubt."
        if not j.get("delete_hold"):
            return False, "Für diese Aufgabe gibt es keine offene Löschwarnung."
        h = j["delete_hold"]
        if payload == "approve":
            if not core.start_job(jid, by="MQTT (Freigabe)", manual=True, guard_ok=True):
                return False, "Die Aufgabe läuft schon."
            _audit("Löschwarnung freigegeben", name, f"{h.get('deleted')} / {h.get('total')} ({h.get('pct')} %)", cat="job")
            return True, "Freigegeben, der Lauf startet."
        core.update_job(jid, delete_hold=None)
        _audit("Löschwarnung verworfen", name, cat="job")
        return True, "Löschwarnung verworfen. Der nächste Lauf prüft wieder."
    if payload not in JOB_CMDS:
        return False, "Unbekannter Befehl."
    if not allowed("jobs"):
        return False, "Befehl nicht erlaubt."
    if payload in ("run", "start", "dry", "test", "verify"):
        ok = core.start_job(jid, dry_run=payload in ("dry", "test"), by="MQTT", manual=True,
                            mode="verify" if payload == "verify" else "full")
        act = {"dry": "Testlauf gestartet", "test": "Testlauf gestartet", "verify": "Prüflauf gestartet"}.get(payload, "gestartet")
        _audit(act + ("" if ok else " (läuft schon)"), name)
        return bool(ok), act
    if payload == "restore":
        if core.is_bisync(j):
            return False, "Beim Zwei-Wege-Sync nicht möglich."
        ok = core.start_job(jid, by="MQTT", mode="verify", manual=True, restore_only=True)
        _audit("Wiederherstellungs-Test gestartet" + ("" if ok else " (läuft schon)"), name)
        return bool(ok), "Wiederherstellungs-Test gestartet."
    if payload == "retry":
        tg = core.failed_targets(j)
        if not tg:
            return False, "Beim letzten Lauf ist kein Ziel fehlgeschlagen."
        ok = core.start_job(jid, by="MQTT", manual=True, solo=True, targets=tg)
        _audit("gestartet" + ("" if ok else " (läuft schon)"), name, "nur Ziele: " + ", ".join(tg))
        return bool(ok), "gestartet"
    if payload == "stop":
        core.stop_job(jid)
        _audit("gestoppt", name)
        return True, "gestoppt"
    on = payload == "pause"
    core.set_job_paused(jid, on, by="MQTT")
    _audit("pausiert" if on else "fortgesetzt", name, cat="job")
    return True, "pausiert" if on else "fortgesetzt"


def _on_message(cl, userdata, msg):
    """Befehle aus Home Assistant (nur mit mqtt_commands und erlaubtem Bereich). Laufen unter „MQTT“ und landen im Audit-Log."""
    c = _state["cfg"] or {}
    if msg.topic.endswith("/config") and "/mirrorsync/" in msg.topic:
        _on_disc_config(msg)
        return
    if not c.get("mqtt_commands"):
        return
    payload = msg.payload.decode("utf-8", "replace").strip().lower()
    on = payload in ("on", "1", "true", "ein")
    b = base()
    topic = msg.topic
    try:
        if topic == b + "/maintenance/set":
            if allowed("system"):
                core.set_maintenance(on, by="MQTT")
                _audit("Wartungsmodus " + ("eingeschaltet" if on else "ausgeschaltet"), "Wartungsmodus", cat="system")
        elif topic == b + "/bandwidth/set":
            if allowed("system"):
                core.set_bw_off(not on)
                _audit("Bandbreiten-Limit " + ("eingeschaltet" if on else "ausgesetzt"), "Bandbreite", cat="system")
        elif topic == b + "/update/set":
            if not allowed("update"):
                return
            if payload == "smart":   # Knopf: Update da und installierbar -> installieren, sonst suchen
                payload = "install" if core.update_status().get("update_available") and core.selfupdate_possible() else "check"
            if payload == "check":
                _audit("Update-Prüfung", f"v{core.VERSION}", cat="system")
                _later(lambda: (core.check_update_now(), push()), 0)
            elif payload == "install":
                st, text = core.run_selfupdate("MQTT")
                _audit("Update angefordert", f"v{core.VERSION}", core.i18n.t(text, lang=core.i18n.default_lang), cat="system")
        elif topic == b + "/bell/set":
            if allowed("bell") and payload in ("read_all", "read", "press"):
                user = core.bell.mqtt_user()
                n = core.bell.mark_read(user, core.bell.mqtt_access(user))
                _audit("Meldungen als gelesen markiert", core.i18n.t("Glocke"), f"{n}", cat="system")
        elif topic == b + "/system/set":
            if not allowed("system"):
                return
            if payload == "restart":
                if core._running:
                    _audit("Neustart abgelehnt (Aufgaben laufen)", f"v{core.VERSION}", cat="system")
                else:
                    _audit("Neustart angefordert", f"v{core.VERSION}", cat="system")
                    _later(lambda: core.do_restart("MQTT"), 1.5)
            elif payload in ("backup", "backup_force"):
                _audit("Sicherung angefordert", "Sicherung", cat="system")
                _later(lambda: core.run_autobackup(by="MQTT", force=payload == "backup_force"), 0)
        else:
            m = re.match(re.escape(b) + r"/(job|group)/([A-Za-z0-9_-]+)/(set|pause/set)$", topic)
            if not m:
                return
            kind, key, sub = m.groups()
            if kind == "job":
                jid = next((x for x in core.load_jobs() if _slug(x) == key), None)
                if jid:
                    job_command(jid, ("pause" if on else "resume") if sub == "pause/set" else payload)
            elif sub == "set" and allowed("jobs"):
                gid = next((x for x in core.group_store.load() if _slug(x) == key), None)
                if not gid:
                    return
                name = core.group_store.get(gid).get("name", gid)
                if payload in ("run", "dry"):
                    ok, text = core.group_run(gid, by="MQTT", dry=payload == "dry")
                    _audit(("Testlauf gestartet" if payload == "dry" else "gestartet") + ("" if ok else " (" + text + ")"), name, cat="jobgroup")
                elif payload == "stop":
                    core.jobgroups.stop(gid)
                    _audit("gestoppt", name, cat="jobgroup")
    except Exception as e:  # noqa: BLE001
        print(f"MQTT-Befehl: {e}", flush=True)
    push()


def _connect(c):
    import paho.mqtt.client as mqtt
    cid = (c.get("mqtt_client_id") or "").strip() or "mirrorsync-" + core.secrets.token_hex(3)
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    if c.get("mqtt_user"):
        cl.username_pw_set(c["mqtt_user"], c.get("mqtt_password") or None)
    if c.get("mqtt_tls"):
        import ssl
        cl.tls_set(cert_reqs=ssl.CERT_NONE if c.get("mqtt_tls_insecure") else ssl.CERT_REQUIRED)
        if c.get("mqtt_tls_insecure"):
            cl.tls_insecure_set(True)
    cl.will_set(base() + "/status", "offline", qos=1, retain=True)

    def on_connect(client, userdata, flags, reason, props=None):
        ok = not getattr(reason, "is_failure", False) and str(reason) in ("Success", "0") or reason == 0
        with _lock:
            _state["connected"] = bool(ok)
            _state["error"] = "" if ok else str(reason)
            if ok:
                _state["since"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if ok:
            client.publish(base() + "/status", "online", qos=1, retain=True)
            if c.get("mqtt_discovery"):
                _state["seen"] = set()
                _state["orphan_at"] = time.time() + 8
                client.subscribe(((c.get("mqtt_discovery_prefix") or "homeassistant").strip("/") + "/+/mirrorsync/+/config", 0))
            if c.get("mqtt_commands"):
                for sub in ("/job/+/set", "/job/+/pause/set", "/group/+/set", "/maintenance/set", "/bandwidth/set",
                            "/update/set", "/system/set", "/bell/set"):
                    client.subscribe(base() + sub)
            _wake.set()
            _state["disc"] = True

    def on_disconnect(client, userdata, flags, reason, props=None):
        with _lock:
            _state["connected"] = False
            if reason and str(reason) not in ("Success", "0", "Normal disconnection"):
                _state["error"] = str(reason)
    cl.on_connect, cl.on_disconnect, cl.on_message = on_connect, on_disconnect, _on_message
    cl.reconnect_delay_set(2, 120)
    cl.connect_async(c["mqtt_host"].strip(), int(c.get("mqtt_port") or 1883), keepalive=60)
    cl.loop_start()
    return cl


def _stop_client():
    cl = _state.get("client")
    if cl:
        try:
            cl.publish(base() + "/status", "offline", qos=1, retain=True).wait_for_publish(2)
        except Exception:  # noqa: BLE001
            pass
        try:
            cl.disconnect()
            cl.loop_stop()
        except Exception:  # noqa: BLE001
            pass
    _state.update(client=None, connected=False)


def _loop():
    while True:
        _wake.wait(timeout=5)
        _wake.clear()
        try:
            c = settings()
            if not c.get("mqtt_enabled") or not (c.get("mqtt_host") or "").strip():
                if _state.get("client"):
                    _stop_client()
                _state["cfg"] = c
                _state["error"] = ""
                continue
            if _state.get("client") is None or _cfg_key(c) != _cfg_key(_state["cfg"] or DEFAULTS):
                _stop_client()
                _state["cfg"] = c
                _state["error"] = ""
                _state["client"] = _connect(c)
                continue
            _state["cfg"] = c
            if not _state["connected"]:
                continue
            try:
                every = max(2, min(3600, int(c.get("mqtt_interval") or 10)))
            except ValueError:
                every = 10
            idle = 300   # ohne laufende Aufgabe nur alle 5 Minuten (und bei jeder Aenderung)
            try:
                grun = {gid for gid in core.group_store.load() if core.jobgroups.is_running(gid)}
            except Exception:  # noqa: BLE001
                grun = set()
            if grun != _state.get("grun", set()):   # Gruppe gestartet oder fertig: sofort melden
                _state["grun"] = grun
                _state["dirty"] = True
            busy = core._running or grun
            due = _state.pop("dirty", False) or time.time() - _state["last"] >= (every if busy else idle)
            if c.get("mqtt_discovery") and _state.get("ids") is not None and _ids_sig() not in (None, _state["ids"]):
                _state["disc"] = True     # Aufgabe/Gruppe/Umgebung angelegt, umbenannt oder geloescht
            if due or _state.get("disc"):
                publish_all(_state["client"], disc=_state.pop("disc", False))
            if _state.get("orphan_at") and time.time() >= _state["orphan_at"] and _state.get("published"):
                _state.pop("orphan_at", None)
                _clean_orphans(_state["client"])
            if _space_due(c):
                _space_state["busy"] = True
                threading.Thread(target=_measure_space, daemon=True, name="mqtt-space").start()
        except Exception as e:  # noqa: BLE001
            with _lock:
                _state["error"] = f"{type(e).__name__}: {e}"


def push():
    """Etwas hat sich geaendert (Start, Ende, Wartungsmodus, Einstellungen): sofort senden."""
    _state["dirty"] = True
    _wake.set()


def reconfigure():
    _state["disc"] = True
    push()


def start(core_module):
    global core, _thread
    core = core_module
    if _thread is None:
        _thread = threading.Thread(target=_loop, daemon=True, name="mqtt")
        _thread.start()


def test(c):
    """Verbindung mit den angegebenen Einstellungen pruefen (ohne zu speichern). Liefert (ok, text)."""
    import paho.mqtt.client as mqtt
    res = {"rc": None}
    ev = threading.Event()
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="mirrorsync-test-" + core.secrets.token_hex(3))
    if c.get("mqtt_user"):
        cl.username_pw_set(c["mqtt_user"], c.get("mqtt_password") or None)
    if c.get("mqtt_tls"):
        import ssl
        cl.tls_set(cert_reqs=ssl.CERT_NONE if c.get("mqtt_tls_insecure") else ssl.CERT_REQUIRED)
        if c.get("mqtt_tls_insecure"):
            cl.tls_insecure_set(True)

    def on_connect(client, userdata, flags, reason, props=None):
        res["rc"] = reason
        ev.set()
    cl.on_connect = on_connect
    try:
        cl.connect(c["mqtt_host"].strip(), int(c.get("mqtt_port") or 1883), keepalive=10)
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    cl.loop_start()
    ev.wait(8)
    cl.disconnect()
    cl.loop_stop()
    rc = res["rc"]
    if rc is None:
        return False, core.i18n.t("Keine Antwort vom Broker.")
    if getattr(rc, "is_failure", False):
        return False, str(rc)
    return True, core.i18n.t("Verbindung zum Broker klappt.")
