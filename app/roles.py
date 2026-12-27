"""Rollen mit Einzelrechten und optionaler Beschraenkung auf einzelne Aufgaben und Speicherorte."""
import json
import os
import re
import sys
import threading

# Bereich -> [(Recht, Bezeichnung)]. Die Reihenfolge bestimmt die Anzeige im Rollen-Editor.
PERM_GROUPS = [
    ("Aufgaben", [
        ("jobs.view", "ansehen"),
        ("jobs.create", "anlegen"),
        ("jobs.edit", "bearbeiten"),
        ("jobs.delete", "löschen"),
        ("jobs.run", "starten und stoppen"),
        ("jobs.dryrun", "Testlauf starten"),
        ("jobs.preview", "Vorschau der Ordnerstruktur im Ziel ansehen und durchklicken (listet Dateien in Quelle und Ziel)"),
        ("jobs.logs", "Logs und Verlauf ansehen"),
        ("jobs.notify", "Benachrichtigungen der Aufgabe ändern"),
        ("jobs.advanced", "zusätzliche rclone-Optionen ändern"),
        ("jobs.twoway", "Zwei-Wege-Sync einrichten (schreibt auch in die Quelle)"),
        ("jobs.approve", "Lauf nach einer Löschwarnung freigeben oder die Warnung verwerfen"),
        ("jobs.restore", "Papierkorb/Versionen durchsuchen, Dateien herunterladen und wiederherstellen"),
        ("jobs.scripts", "Skripte vor/nach dem Lauf, Snapshots und Wake-on-LAN einrichten (führt Befehle im Container oder per SSH aus)"),
        ("jobs.encrypt", "Verschlüsselung des Ziels einrichten oder ausschalten"),
        ("jobs.groups", "Aufgaben-Gruppen anlegen, bearbeiten und löschen (starten braucht „starten und stoppen“)"),
        ("jobs.tags", "Farben der Tags festlegen (gelten für Aufgaben und Speicherorte)"),
        ("jobs.emergency", "Notfallblatt (PDF) herunterladen: enthält Adressen, Benutzernamen und Pfade der Speicherorte, keine Passwörter"),
    ]),
    ("Speicherorte", [
        ("remotes.view", "ansehen"),
        ("remotes.test", "Verbindung testen"),
        ("remotes.browse", "Ordner durchsuchen"),
        ("remotes.create", "anlegen"),
        ("remotes.edit", "bearbeiten und neu anmelden"),
        ("remotes.delete", "entfernen"),
        ("local.paths", "lokale Ordner (/data, in der Windows-Version die Laufwerke) in Aufgaben verwenden"),
    ]),
    ("Dateimanager", [
        ("files.view", "Dateien ansehen (durchsuchen, Größen, Berechtigungen, herunterladen)"),
        ("files.edit", "Dateien hochladen, bearbeiten, umbenennen, Ordner anlegen, kopieren"),
        ("files.delete", "Dateien und Ordner löschen (auch nötig zum Verschieben)"),
        ("files.share", "zeitlich begrenzte Freigabelinks für Dateien erstellen und löschen (jeder mit dem Link kann die Datei laden)"),
    ]),
    ("Benachrichtigungen (Standard)", [
        ("notify.view", "ansehen"),
        ("notify.edit", "ändern und testen"),
    ]),
    ("Benutzer und Rollen", [
        ("users.view", "Benutzer ansehen"),
        ("users.manage", "Benutzer anlegen, bearbeiten, löschen"),
        ("roles.manage", "Rollen verwalten"),
        ("groups.manage", "Gruppen verwalten (Mitglieder und Rechte, nur mit Rechten, die man selbst hat)"),
    ]),
    ("System", [
        ("system.settings", "allgemeine Einstellungen (z. B. Log-Aufbewahrung) ändern"),
        ("system.languages", "Sprachdateien hochladen und entfernen (Oberfläche in weiteren Sprachen, eigene Texte)"),
        ("system.access", "Zugriff nach IP-Adresse und Land verwalten (Sperr- und Erlaubt-Listen)"),
        ("system.audit", "Audit-Log ansehen und exportieren"),
        ("system.api", "API-Keys verwalten (nur mit Rechten, die man selbst hat)"),
        ("system.update", "MirrorSync aktualisieren (Selbst-Update über den Docker-Socket bzw. in der Windows-Version)"),
        ("system.restart", "MirrorSync neu starten (Container)"),
        ("system.monitor", "Health-Status (/health/jobs) und Prometheus-Metriken (/metrics) abrufen"),
        ("system.maintenance", "Wartungsmodus ein- und ausschalten (alle automatischen Starts auf einmal anhalten)"),
        ("system.webhooks", "Start-Webhooks verwalten (Aufgaben und Gruppen per Link ohne Anmeldung starten, z. B. aus Home Assistant oder n8n)"),
        ("system.bot", "Telegram- und Discord-Bot einrichten (Aufgaben per Chat starten und abfragen)"),
        ("system.statuspage", "Statusseite ohne Login einrichten (geheimen Link erzeugen, z. B. für Home Assistant oder ein Tablet an der Wand)"),
    ]),
    ("Umgebungen", [
        ("envs.view", "auf andere MirrorSync-Instanzen (Umgebungen) umschalten und sie über diese Zentrale bedienen (dort gelten die Rechte des API-Keys)"),
        ("envs.manage", "Umgebungen hinzufügen, ändern und entfernen, Offline-Kopie und Abgleich einstellen, ausstehende Änderungen übertragen oder verwerfen, Konflikte entscheiden"),
    ]),
]
ALL_PERMS = [p for _, perms in PERM_GROUPS for p, _ in perms]
PERM_LABELS = {p: f"{g}: {label}" for g, perms in PERM_GROUPS for p, label in perms}
# Wer etwas aendern darf, darf es auch sehen
IMPLIES = {
    "jobs.create": ["jobs.view"], "jobs.edit": ["jobs.view"], "jobs.delete": ["jobs.view"],
    "jobs.run": ["jobs.view"], "jobs.dryrun": ["jobs.view"], "jobs.logs": ["jobs.view"],
    "jobs.notify": ["jobs.view"], "jobs.preview": ["jobs.view"], "jobs.advanced": ["jobs.view"], "jobs.twoway": ["jobs.view"],
    "jobs.approve": ["jobs.view", "jobs.logs"], "jobs.restore": ["jobs.view"], "jobs.scripts": ["jobs.view"], "jobs.encrypt": ["jobs.view"], "jobs.groups": ["jobs.view"], "jobs.tags": ["jobs.view"], "jobs.emergency": ["jobs.view", "remotes.view"],
    "remotes.test": ["remotes.view"], "remotes.browse": ["remotes.view"], "remotes.create": ["remotes.view"],
    "remotes.edit": ["remotes.view"], "remotes.delete": ["remotes.view"],
    "files.edit": ["files.view"], "files.delete": ["files.view"], "files.share": ["files.view"],
    "notify.edit": ["notify.view"], "envs.manage": ["envs.view"], "users.manage": ["users.view"], "roles.manage": ["users.view"], "groups.manage": ["users.view"],
}

DEFAULT_ROLES = {
    "admin": {"name": "Admin", "description": "darf alles", "perms": list(ALL_PERMS),
              "jobs": "all", "remotes": "all", "builtin": True, "locked": True},
    "operator": {"name": "Operator", "description": "Aufgaben anlegen, bearbeiten, starten; Speicherorte ansehen und testen",
                 "perms": ["jobs.view", "jobs.create", "jobs.edit", "jobs.delete", "jobs.run", "jobs.dryrun", "jobs.preview",
                           "jobs.logs", "jobs.notify", "jobs.advanced", "jobs.twoway", "jobs.approve", "jobs.restore", "remotes.view", "remotes.test",
                           "remotes.browse", "local.paths", "system.maintenance", "jobs.groups", "jobs.tags", "jobs.emergency"],
                 "jobs": "all", "remotes": "all", "builtin": True},
    "viewer": {"name": "Nur lesen", "description": "Aufgaben, Status und Logs ansehen",
               "perms": ["jobs.view", "jobs.logs", "remotes.view"], "jobs": "all", "remotes": "all", "builtin": True},
}
_lock = threading.RLock()


def normalize(perms):
    out = set(p for p in perms if p in ALL_PERMS)
    for p in list(out):
        out.update(IMPLIES.get(p, []))
    return [p for p in ALL_PERMS if p in out]


class RoleStore:
    def __init__(self, db):
        self.db = db

    def deleted_templates(self):
        """Vorlagen (Operator, Nur lesen), die ein Admin geloescht hat (seit 1.56.0). Sie werden nicht neu angelegt."""
        return [x for x in (self.db.meta("roles_deleted") or "").split(",") if x in DEFAULT_ROLES and x != "admin"]

    def mark_deleted(self, rid):
        if rid in DEFAULT_ROLES and rid != "admin":
            with _lock:
                self.db.set_meta("roles_deleted", ",".join(sorted(set(self.deleted_templates()) | {rid})))

    def restore_template(self, rid):
        """Geloeschte Vorlage wieder anlegen. Liefert die ID der neuen Rolle oder None."""
        if rid not in DEFAULT_ROLES or rid == "admin":
            return None
        with _lock:
            self.db.set_meta("roles_deleted", ",".join(x for x in self.deleted_templates() if x != rid))
            data = self.db.get_map("role")
            if rid in data and data[rid].get("builtin"):
                return rid
            new = rid if rid not in data else new_id(DEFAULT_ROLES[rid]["name"], data)
            data[new] = json.loads(json.dumps(DEFAULT_ROLES[rid]))
            if new != rid:
                data[new]["builtin"] = False   # ID schon von einer eigenen Rolle belegt: als normale Rolle anlegen
            self.save(data)
            return new

    def load(self):
        with _lock:
            data = self.db.get_map("role")
            changed = False
            gone = set(self.deleted_templates())
            for rid, role in DEFAULT_ROLES.items():   # Vorlagen vorhanden (ausser geloeschte), Admin immer vollstaendig
                if rid not in data and rid not in gone:
                    data[rid] = json.loads(json.dumps(role))
                    changed = True
            op = data.get("operator")
            if op and op.get("builtin") and not self.db.meta("roles_1_52"):   # neue Rechte 1.52.0 fuer die Vorlage Operator
                op["perms"] = normalize(list(op.get("perms", [])) + ["jobs.approve", "jobs.restore"])
                self.db.set_meta("roles_1_52", "1")
                changed = True
            if op and op.get("builtin") and not self.db.meta("roles_1_58"):   # neues Recht 1.58.0 fuer die Vorlage Operator
                op["perms"] = normalize(list(op.get("perms", [])) + ["system.maintenance"])
                self.db.set_meta("roles_1_58", "1")
                changed = True
            if op and op.get("builtin") and not self.db.meta("roles_1_59"):   # neues Recht 1.59.0 fuer die Vorlage Operator
                op["perms"] = normalize(list(op.get("perms", [])) + ["jobs.groups"])
                self.db.set_meta("roles_1_59", "1")
                changed = True
            if op and op.get("builtin") and not self.db.meta("roles_1_62"):   # neue Rechte 1.62.0 fuer die Vorlage Operator
                op["perms"] = normalize(list(op.get("perms", [])) + ["jobs.tags", "jobs.emergency"])
                self.db.set_meta("roles_1_62", "1")
                changed = True
            if data["admin"].get("perms") != ALL_PERMS:
                data["admin"].update(perms=list(ALL_PERMS), jobs="all", remotes="all", locked=True)
                changed = True
            if changed:
                self.save(data)
            return data

    def save(self, data):
        with _lock:
            self.db.put_map("role", data)

    def get(self, rid):
        return self.load().get(rid)


def new_id(name, existing):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "rolle"
    rid, i = base, 2
    while rid in existing:
        rid, i = f"{base}-{i}", i + 1
    return rid


def principals_of(user=None, key_id=None, groups=None):
    """Kennungen, unter denen jemand in "Sichtbar für" stehen kann: user:<name>, group:<id>."""
    out = set()
    if user and not key_id:
        out.add("user:" + user.lower())
    for gid in groups or []:
        out.add("group:" + gid)
    return out


def groups_of(all_groups, user=None, key_id=None):
    """IDs der Gruppen, in denen ein Benutzer bzw. API-Key Mitglied ist."""
    out = []
    for gid, grp in (all_groups or {}).items():
        if key_id and key_id in (grp.get("keys") or []):
            out.append(gid)
        elif user and not key_id and user.lower() in [m.lower() for m in grp.get("members") or []]:
            out.append(gid)
    return out


def visible(vis, principals, owner_ok=False):
    """vis = "all"/None (Standard) oder Liste von Kennungen. Eine leere Liste heisst: nur Admins und Besitzer."""
    if vis is None or vis == "all" or owner_ok:
        return True
    return bool(principals & set(vis))


class Access:
    """Rechte eines angemeldeten Benutzers bzw. API-Keys: Rolle plus Gruppen, dazu Sichtbarkeit von Aufgaben und Speicherorten."""

    def __init__(self, user_name=None, role=None, groups=None, remote_vis=None, key_id=None):
        self.user = user_name
        self.role = role or {}
        self.groups = groups or {}          # {gid: gruppe} in denen er Mitglied ist
        self.remote_vis = remote_vis or {}  # {remote: "all" | [kennungen]}
        self.admin = bool(self.role.get("locked"))
        perms = set(self.role.get("perms", []))
        for grp in self.groups.values():
            perms.update(grp.get("perms") or [])
        self.perms = set(normalize(perms))
        self.role_perms = set(self.role.get("perms", []))
        self.principals = principals_of(user_name, key_id, self.groups)

    def has(self, perm):
        return perm in self.perms

    def job_ok(self, job_id, job=None):
        if self.admin:
            return True
        owner = bool(job and job.get("owner") and self.user and job.get("owner").lower() == self.user.lower())
        scope = self.role.get("jobs", "all")
        if scope != "all" and job_id not in scope and not owner:
            return False
        return visible((job or {}).get("visible_to"), self.principals, owner)

    def remote_ok(self, name):
        if self.admin:
            return True
        scope = self.role.get("remotes", "all")
        if scope != "all" and name not in scope:
            return False
        return visible(self.remote_vis.get(name), self.principals)

    def path_ok(self, path):
        """Darf dieser Pfad (remote:pfad oder lokaler Pfad) benutzt werden?"""
        path = (path or "").strip()
        m = re.match(r"^([\w.\- +@]+):", path)
        if m and sys.platform == "win32" and len(m.group(1)) == 1:   # Windows: C:/... ist ein Laufwerk (seit 1.60.0)
            return self.has("local.paths")
        if m and not path.startswith("/"):
            return self.remote_ok(m.group(1))
        if ":" in path and not path.startswith("/"):   # rclone-Kurzform wie ":typ,option=wert:" kann Befehle starten (seit 1.62.5)
            return self.has("local.paths") and self.has("jobs.scripts")
        return self.has("local.paths")


def _scope_and(a, b):
    """Schnittmenge zweier Beschraenkungen ("all" oder Liste von IDs)."""
    if a == "all":
        return b
    if b == "all":
        return a
    return [x for x in a if x in b]


class LimitedAccess(Access):
    """Rechte einer Rolle, begrenzt auf die eines Benutzers (KI-Programme ueber OAuth, seit 1.63.0).
    Erlaubt ist nur, was die gewaehlte Rolle UND der Benutzer duerfen."""

    def __init__(self, mine, role):
        super().__init__(mine.user, role, {}, mine.remote_vis)
        self.mine = mine
        self.chosen = Access(mine.user, role, {}, mine.remote_vis)
        self.chosen.principals = mine.principals
        self.groups, self.principals = mine.groups, mine.principals
        self.admin = mine.admin and self.chosen.admin
        self.perms = mine.perms & self.chosen.perms
        self.role_perms = self.perms
        self.role = dict(role or {}, perms=sorted(self.perms), locked=self.admin,
                         jobs=_scope_and(mine.role.get("jobs", "all"), (role or {}).get("jobs", "all")),
                         remotes=_scope_and(mine.role.get("remotes", "all"), (role or {}).get("remotes", "all")))

    def job_ok(self, job_id, job=None):
        return self.mine.job_ok(job_id, job) and self.chosen.job_ok(job_id, job)

    def remote_ok(self, name):
        return self.mine.remote_ok(name) and self.chosen.remote_ok(name)
