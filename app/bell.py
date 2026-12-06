"""Glocke (seit 1.61.0): alle Meldungen von MirrorSync an einem Ort, neben „Aufträge“ oben rechts.

In die Glocke kommt alles, worueber MirrorSync benachrichtigen kann (alle Ereignisse aus msgtpl.EVENTS, ausser der
Testnachricht), jeder beendete Lauf und weitere Hinweise (Selbstheilung, Startbedingung, Upload ueber Freigabelink).
Neue Ereignisse kommen automatisch dazu, weil notify.event() jede Meldung hier ablegt.

Jeder Benutzer hat seinen eigenen Stand (gelesen, entfernt). Sichtbar ist eine Meldung nur mit dem passenden Recht:
Meldungen einer Aufgabe nur, wer die Aufgabe sehen darf; Anmelde- und Sperrmeldungen nur mit users.view bzw.
system.access; Sicherungen nur Admins. Gespeichert in eigenen Tabellen der SQLite-Datenbank."""
import json
import threading
import time

core = None
KEEP_DAYS = 30
KEEP_MAX = 3000
_lock = threading.Lock()
_ready = [False]
LISTENERS = []      # Aufrufe nach jeder neuen Meldung (z. B. MQTT-Zaehler)

# Ereignis -> Recht, das man zum Sehen braucht ("admin" = nur Admins, None = jeder angemeldete Benutzer)
KIND_PERM = {"login_fail": "users.view", "account_lock": "users.view", "ip_block": "system.access",
             "backup_ok": "admin", "backup_skip": "admin", "backup_fail": "admin", "update_available": None,
             "volume_limit": "jobs.view", "report": "jobs.view", "summary": "jobs.view", "share_upload": "files.share"}
# Ereignis -> Stufe fuer Farbe und Symbol
KIND_LEVEL = {"run_ok": "ok", "run_fail": "err", "run_stopped": "warn", "delete_hold": "warn", "space_low": "warn",
              "volume_limit": "warn", "report": "info", "summary": "info", "login_fail": "warn", "account_lock": "err",
              "ip_block": "warn", "backup_ok": "ok", "backup_skip": "info", "backup_fail": "err", "update_available": "info",
              "selfheal": "warn", "cond_wait": "info", "cond_skip": "warn", "share_upload": "info", "after_action": "info"}
SKIP_KINDS = {"test"}
# Diese Ereignisse legt der Aufrufer selbst ab (mit mehr Angaben), notify.event() ueberspringt sie
DIRECT_KINDS = {"run_ok", "run_fail", "login_fail", "account_lock", "ip_block", "delete_hold", "space_low", "backup_ok",
                "backup_skip", "backup_fail", "update_available", "volume_limit"}


def _c():
    c = core.DB.conn()
    if not _ready[0]:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS bell (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, level TEXT, title TEXT,
                                         body TEXT, job TEXT, link TEXT, data TEXT);
        CREATE INDEX IF NOT EXISTS bell_ts ON bell (ts);
        CREATE TABLE IF NOT EXISTS bell_user (user TEXT NOT NULL, seq INTEGER NOT NULL, read INTEGER DEFAULT 0,
                                              hidden INTEGER DEFAULT 0, PRIMARY KEY (user, seq));
        """)
        _ready[0] = True
    return c


def add(kind, title, body="", job="", link="", level=None, data=None, merge_minutes=0):
    """Meldung ablegen. merge_minutes: eine noch ungelesene Meldung derselben Art (und Aufgabe) aus den letzten Minuten
    wird ersetzt statt eine neue anzulegen (z. B. viele Fehlversuche hintereinander). Liefert die Nummer."""
    if kind in SKIP_KINDS:
        return None
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    lvl = level or KIND_LEVEL.get(kind, "info")
    try:
        with _lock:
            c = _c()
            if merge_minutes:
                since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - merge_minutes * 60))
                r = c.execute("SELECT seq FROM bell WHERE kind=? AND job=? AND ts>=? ORDER BY seq DESC LIMIT 1",
                              (kind, job or "", since)).fetchone()
                if r and not c.execute("SELECT 1 FROM bell_user WHERE seq=? AND (read=1 OR hidden=1)", (r[0],)).fetchone():
                    c.execute("UPDATE bell SET ts=?, level=?, title=?, body=?, link=?, data=? WHERE seq=?",
                              (ts, lvl, str(title)[:300], str(body or "")[:4000], link or "", json.dumps(data or {}, ensure_ascii=False), r[0]))
                    seq = r[0]
                    _notify()
                    return seq
            cur = c.execute("INSERT INTO bell (ts, kind, level, title, body, job, link, data) VALUES (?,?,?,?,?,?,?,?)",
                            (ts, kind, lvl, str(title)[:300], str(body or "")[:4000], job or "", link or "",
                             json.dumps(data or {}, ensure_ascii=False)))
            seq = cur.lastrowid
    except Exception as e:  # noqa: BLE001  die Glocke darf nie einen Lauf oder eine Anmeldung stoeren
        print(f"Glocke: {e}", flush=True)
        return None
    _notify()
    return seq


def _notify():
    for fn in list(LISTENERS):
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass


def from_event(kind, ev):
    """Hook fuer notify.event(): jedes gebaute Ereignis landet in der Glocke (ausser Test und Laeufen)."""
    if kind in SKIP_KINDS or kind in DIRECT_KINDS or ev.get("status") == "test":
        return
    job_id = ""
    if ev.get("job_id"):
        job_id = ev["job_id"]
    link = ev.get("bell_link") or ""
    add(kind, ev.get("title") or kind, ev.get("message") or "", job=job_id, link=link,
        merge_minutes=15 if kind in ("login_fail", "volume_limit") else 0)


def _visible(row, access, jobs):
    kind, job = row["kind"], row["job"]
    if access is None:
        return True
    if job:
        j = jobs.get(job)
        if not access.has("jobs.view"):
            return False
        return access.job_ok(job, j) if j else bool(access.admin)
    perm = KIND_PERM.get(kind, "jobs.view")
    if perm == "admin":
        return bool(access.admin)
    return perm is None or access.has(perm)


def _rows(user, limit=None, since_seq=0):
    c = _c()
    q = ("SELECT b.seq, b.ts, b.kind, b.level, b.title, b.body, b.job, b.link, b.data, COALESCE(u.read, 0), COALESCE(u.hidden, 0) "
         "FROM bell b LEFT JOIN bell_user u ON u.seq=b.seq AND u.user=? WHERE b.seq>? ORDER BY b.seq DESC")
    out = []
    for r in c.execute(q, (user or "", since_seq)):
        if r[10]:
            continue
        out.append({"seq": r[0], "ts": r[1], "kind": r[2], "level": r[3], "title": r[4], "body": r[5], "job": r[6], "link": r[7],
                    "data": json.loads(r[8] or "{}"), "read": bool(r[9])})
        if limit and len(out) >= limit * 4:
            break
    return out


def items(user, access, limit=100, unread_only=False):
    """Meldungen fuer einen Benutzer, neueste zuerst: (liste, ungelesen)."""
    jobs = core.load_jobs()
    rows = [r for r in _rows(user) if _visible(r, access, jobs)]
    unread = sum(1 for r in rows if not r["read"])
    if unread_only:
        rows = [r for r in rows if not r["read"]]
    for r in rows:
        if r["job"] and r["job"] in jobs:
            r["job_name"] = jobs[r["job"]].get("name", r["job"])
    return rows[:limit], unread


def unread_count(user, access):
    return items(user, access, limit=1)[1]


def _seqs(user, access, seqs):
    """Erlaubte Nummern: angegebene (nur sichtbare) oder alle sichtbaren."""
    visible = [r["seq"] for r in items(user, access, limit=100000)[0]]
    if seqs is None:
        return visible
    want = {int(s) for s in seqs if str(s).isdigit()}
    return [s for s in visible if s in want]


def mark_read(user, access, seqs=None, read=True):
    ids = _seqs(user, access, seqs)
    with _lock:
        with core.DB.tx() as c:
            _c()
            for s in ids:
                c.execute("INSERT INTO bell_user (user, seq, read, hidden) VALUES (?, ?, ?, 0) "
                          "ON CONFLICT(user, seq) DO UPDATE SET read=excluded.read", (user or "", s, 1 if read else 0))
    _notify()
    return len(ids)


def remove(user, access, seqs=None):
    ids = _seqs(user, access, seqs)
    with _lock:
        with core.DB.tx() as c:
            _c()
            for s in ids:
                c.execute("INSERT INTO bell_user (user, seq, read, hidden) VALUES (?, ?, 1, 1) "
                          "ON CONFLICT(user, seq) DO UPDATE SET read=1, hidden=1", (user or "", s))
    _notify()
    return len(ids)


def prune(days=None):
    """Alte Meldungen entfernen (Standard 30 Tage, Einstellung bell_keep_days) und hoechstens KEEP_MAX behalten."""
    try:
        days = int(days or core.load_settings().get("bell_keep_days") or KEEP_DAYS)
    except (TypeError, ValueError):
        days = KEEP_DAYS
    cut = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - max(1, days) * 86400))
    with _lock:
        with core.DB.tx() as c:
            _c()
            c.execute("DELETE FROM bell WHERE ts<?", (cut,))
            r = c.execute("SELECT seq FROM bell ORDER BY seq DESC LIMIT 1 OFFSET ?", (KEEP_MAX,)).fetchone()
            if r:
                c.execute("DELETE FROM bell WHERE seq<=?", (r[0],))
            c.execute("DELETE FROM bell_user WHERE seq NOT IN (SELECT seq FROM bell)")


def all_rows(since="", until="", limit=5000):
    """Fuer die Ereignis-Zeitleiste: alle Meldungen (ohne Benutzerstand) im Zeitraum."""
    c = _c()
    q, args = "SELECT seq, ts, kind, level, title, body, job, link FROM bell WHERE 1=1", []
    if since:
        q += " AND ts>=?"
        args.append(since)
    if until:
        q += " AND ts<=?"
        args.append(until)
    q += " ORDER BY seq DESC LIMIT ?"
    args.append(limit)
    return [{"seq": r[0], "ts": r[1], "kind": r[2], "level": r[3], "title": r[4], "body": r[5], "job": r[6], "link": r[7]}
            for r in c.execute(q, args)]


def mqtt_user():
    """Benutzer, dessen Stand der MQTT-Zaehler zeigt (Einstellung mqtt_bell_user, sonst der erste Admin)."""
    s = core.load_settings()
    name = (s.get("mqtt_bell_user") or "").strip()
    if name and core.store.get(name):
        return name
    admins = core.store.admins() if hasattr(core.store, "admins") else []
    return admins[0] if admins else ""


def mqtt_access(name):
    u = core.store.get(name) if name else None
    if not u:
        return None
    return core.make_access(name, u.get("role"))
