"""Einstellungen: Leiste links mit Gruppen und Suchindex fuer das Suchfeld (seit 1.55.0).

Quelltexte sind Deutsch, uebersetzt wird ueber die i18n-Kataloge (t()).
Rechte: Jede Seite hat ein Recht (None = jeder angemeldete Benutzer, "admin" = nur Admins). Eine Seite und ihre
Suchtreffer erscheinen nur, wenn der Benutzer das Recht hat, genau wie frueher die Tabs. Ein Tupel als Recht
heisst: eines der Rechte genuegt.
Seit 1.56.0 sind die Bereiche von "Allgemein" eigene Seiten unter Sicherheit, Wartung, Monitoring und Netzwerk.
"""
import sys

import i18n

# Seiten: id -> (Bezeichnung, Adresse, Recht, Symbol)
PAGES = {
    "users": ("Benutzer", "/users", "users.view", "👤"),
    "roles": ("Rollen", "/roles", "roles.manage", "🏷"),
    "groups": ("Gruppen", "/groups", "groups.manage", "👥"),
    "security": ("Anmeldung und Sicherheit", "/settings/security", "system.settings", "🔐"),
    "access": ("Zugriff", "/settings/access", "system.access", "🛡"),
    "api": ("API", "/settings/api", "system.api", "🔑"),
    "mcp": ("KI-Programme (MCP)", "/settings/mcp", "system.api", "🧠"),
    "general": ("Allgemein", "/settings/general", "system.settings", "⚙"),
    "language": ("Sprache", "/settings/language", ("system.settings", "system.languages"), "🌍"),
    "notify": ("Benachrichtigungen", "/settings", "notify.view", "🔔"),
    "backup": ("Sicherung", "/settings/backup", "admin", "💾"),
    "updates": ("Updates", "/settings/updates", ("system.settings", "system.update"), "⬆"),
    "restart": ("Neustart", "/settings/restart", ("system.settings", "system.restart"), "🔄"),
    "logs": ("Logs", "/settings/logs", "system.settings", "📜"),
    "monitoring": ("Überwachung", "/settings/monitoring", "system.settings", "📈"),
    "statuspage": ("Statusseite", "/settings/statuspage", "system.statuspage", "🚦"),
    "network": ("Bandbreite", "/settings/network", "system.settings", "🚀"),
    "automation": ("Abläufe und Glocke", "/settings/automation", "system.settings", "⏱"),
    "maintenance": ("Wartungsmodus", "/settings/maintenance", ("system.settings", "system.maintenance"), "🛠"),
    "mqtt": ("MQTT (Home Assistant)", "/settings/mqtt", "system.settings", "📡"),
    "webhooks": ("Start-Webhooks", "/settings/webhooks", "system.webhooks", "🪝"),
    "bot": ("Telegram- und Discord-Bot", "/settings/bot", "system.bot", "🤖"),
    "environments": ("Umgebungen", "/settings/environments", "envs.view", "🌐"),
    "windows": ("Windows", "/settings/windows", "system.settings", "🪟"),
    "tags": ("Tags und Farben", "/settings/tags", "jobs.tags", "🏷"),
    "emergency": ("Notfallblatt", "/emergency", "jobs.emergency", "🆘"),
    "account": ("Mein Konto", "/account", None, "🪪"),
    "app": ("App verbinden", "/account/app", None, "📱"),
    "help": ("Hilfe", "/help", None, "❓"),
}

GROUPS = [
    ("Benutzer & Rechte", ["users", "roles", "groups"]),
    ("Sicherheit", ["security", "access", "api", "mcp"]),
    ("System", ["general", "language", "notify", "backup", "tags", "emergency"]),
    ("Wartung", ["automation", "maintenance", "updates", "restart", "logs"]),
    ("Monitoring", ["monitoring", "statuspage"]),
    ("Integrationen", ["mqtt", "webhooks", "bot"]),
    ("Netzwerk", ["network", "environments", "windows"]),
    ("Persönlich", ["account", "app", "help"]),
]

# Suchindex: (Bezeichnung, Seite, Anker, Stichwoerter). Der Anker ist die id des Bereichs auf der Seite.
INDEX = [
    # Allgemein
    ("Standardsprache", "language", "lang", "Sprache language Deutsch English Oberfläche Browser"),
    ("Schreibweise von Datum und Uhrzeit", "language", "lang", "Datumsformat Zeitformat 24 Stunden AM PM ISO"),
    ("Sprachdatei hochladen", "language", "upload", "Übersetzung neue Sprache JSON Vorlage herunterladen"),
    ("Fehlende Übersetzungen", "language", "files", "Stand Prozent unvollständig Texte"),
    ("Dateimanager: Tempo", "general", "files", "parallel kopieren verschieben schnell"),
    ("Bildvorschau im Dateimanager", "general", "thumbs", "Vorschaubilder Thumbnails Bilder Fotos Galerie"),
    ("Freigabelinks", "general", "share", "teilen Link Download zeitlich begrenzt Passwort öffentlich"),
    ("Gleichzeitige Läufe und Warteschlange", "general", "runs", "parallel Limit Priorität wartet Queue"),
    ("Kalender-Export (iCal)", "general", "runs", "Kalender ics Outlook Google abonnieren Zeitplan"),
    ("Lösch-Vorschau beim Speichern", "general", "delcheck", "Was-wäre-wenn löschen Vorschau Warnung speichern Aufgabe"),
    ("Start-Webhooks", "webhooks", "hooks", "Webhook Home Assistant n8n Node-RED starten Link URL Token rest_command"),
    ("Telegram-Bot", "bot", "telegram", "Bot Chat starten abfragen Status Befehle"),
    ("Discord-Bot", "bot", "discord", "Bot Slash-Befehl Interactions starten abfragen"),
    ("Automatische Sicherung nach jeder Änderung", "backup", "auto", "sofort Änderung Backup Speicherort Ziel rclone hochladen"),
    ("Wartungsmodus", "maintenance", "maint", "Pause alle Zeitpläne anhalten Wartung automatisch beenden"),
    ("MQTT für Home Assistant", "mqtt", "mqtt", "Broker Mosquitto Discovery Sensor Status Fortschritt Befehle Steuerung Update Neustart Pausieren Bandbreite"),
    ("Nach Updates suchen", "updates", "update", "neue Version prüfen Intervall GitHub Benachrichtigung"),
    ("Beim Programmstart: erst Updates, dann Aufgaben", "updates", "startup", "Start Update installieren prüfen Aufgaben warten Neustart"),
    ("Umgebungen (weitere MirrorSync-Instanzen)", "environments", "envs", "Zentrale Instanz Docker Windows exe verwalten offline ausstehend synchronisieren"),
    ("Ausstehende Änderungen für Umgebungen", "environments", "envs", "offline Warteschlange vorgemerkt übertragen synchronisieren"),
    ("Windows: mit Windows starten", "windows", "win", "Autostart Tray Anmeldung exe"),
    ("Windows: im Netzwerk erreichbar", "windows", "win", "LAN Port Zugriff anderer Rechner Zentrale"),
    ("Selbst aktualisieren", "updates", "selfupdate", "Docker-Socket automatisch Update Image"),
    ("Update-Verlauf", "updates", "history", "Updates früher Versionen Ergebnis"),
    ("Alte Images löschen", "updates", "images", "prune Speicherplatz Docker"),
    ("Neustart des Containers", "restart", "restart", "neu starten Zeitplan Docker"),
    ("Überwachung (Health, Prometheus)", "monitoring", "monitor", "Uptime Kuma Home Assistant Grafana metrics health"),
    ("Datenvolumen pro Monat", "monitoring", "volume", "Limit GB Traffic Warnschwelle"),
    ("Tag-Farben", "tags", "tags", "Tags Farbe Schlagwort Filter Familie Fotos farbig Kategorie"),
    ("Notfallblatt (Wiederherstellung ohne MirrorSync)", "emergency", "", "Notfall PDF Anleitung Wiederherstellung Ausfall drucken Passwort Tresor rclone restic crypt"),
    ("App per QR-Code verbinden", "app", "", "Android Handy Smartphone QR Code scannen App einrichten API-Schlüssel Benachrichtigungen"),
    ("Statusseite ohne Login", "statuspage", "status", "Dashboard Kiosk Tablet Home Assistant iframe Webseite Karte Ampel öffentlich Link Token"),
    ("Statusseite in Home Assistant einbetten", "statuspage", "embed", "iframe Webseiten-Karte Dashboard frame_ancestors"),
    ("Logs aufbewahren", "logs", "logs", "Läufe behalten Audit-Log Tage Wochen Monate"),
    ("Alte Logs löschen", "logs", "purge", "Datum aufräumen Speicher"),
    ("Konto sperren nach Fehlversuchen", "security", "security", "Sperre Passwort falsch Anmeldung Sperrdauer"),
    ("Zwei-Faktor-Anmeldung erzwingen", "security", "security", "2FA Authenticator TOTP"),
    ("Meldung bei fehlgeschlagener Anmeldung", "security", "security", "Login Fehlversuch Benachrichtigung"),
    ("Reverse-Proxy und IP-Adresse", "security", "proxy", "X-Forwarded-For Nginx Traefik Caddy"),
    ("Passkeys: öffentliche Adresse", "security", "passkeys", "Domain HTTPS public url WebAuthn"),
    ("Einbetten (iframe) erlauben", "security", "frames", "Clickjacking iframe Home Assistant Webseiten-Karte frame-ancestors"),
    ("Länder-Datenbank (GeoIP)", "security", "geoip", "DB-IP Land Flagge"),
    ("Bandbreite (Standard)", "network", "bw", "bwlimit Geschwindigkeit Zeittabelle drosseln"),
    # Abläufe (seit 1.61.0)
    ("Sperre gegen gleichzeitige Läufe aufs selbe Ziel", "automation", "lock", "NAS gleichzeitig Ziel Sperre warten parallel"),
    ("Pause im Akkubetrieb", "automation", "battery", "Laptop Akku Strom Netzbetrieb anhalten warten"),
    ("Startbedingungen: neuer Versuch und Höchstwartezeit", "automation", "cond", "erreichbar warten später erneut versuchen Netz VPN"),
    ("Speicherort-Gesundheit messen", "automation", "health", "Antwortzeit Erreichbarkeit Ping Abbrüche"),
    ("Glocke: Meldungen behalten", "automation", "bell", "Benachrichtigungen Glocke löschen Tage"),
    ("Dateivorschau: höchstens so groß", "automation", "preview", "PDF Bild Text Vorschau Dateimanager"),
    ("HA Assist (Sprachsteuerung)", "mqtt", "assist", "Sprache Assist Sätze intent Home Assistant Sprachbefehl"),
    # Benachrichtigungen
    ("Standard-Benachrichtigungen", "notify", "std", "Webhook E-Mail Telegram Apprise ntfy Discord Gotify Kanäle"),
    ("Benachrichtigungs-Regeln", "notify", "std", "Regeln wann Bedingungen kopiert gelöscht Fehler Uhrzeit Wochentag"),
    ("Benachrichtigung bei Testläufen", "notify", "std", "Testlauf dry run Probelauf melden"),
    ("Morgen-Zusammenfassung der Nachtläufe", "notify", "summary", "Nacht Zusammenfassung morgens Nachtläufe gesammelt"),
    ("Bericht: alles seit dem letzten Bericht", "notify", "report", "Bericht Inhalt seit letztem Zeitraum auswählen"),
    ("Ruhezeiten", "notify", "quiet", "Nacht nicht stören leise"),
    ("Wochenbericht", "notify", "report", "Zusammenfassung wöchentlich Bericht"),
    ("Texte der Benachrichtigungen", "notify", "texts", "Vorlagen Text anpassen Nachricht"),
    # Sicherung
    ("Einstellungen exportieren", "backup", "export", "Sicherung Backup herunterladen"),
    ("Einstellungen importieren", "backup", "import", "Wiederherstellen Datei hochladen"),
    ("Automatische Sicherung", "backup", "auto", "Backup Zeitplan behalten"),
    ("Gespeicherte Sicherungen", "backup", "saved", "Backup Liste"),
    ("Datenbank", "backup", "db", "SQLite Größe aufräumen"),
    # API
    ("API und MCP", "api", "apimcp", "Swagger Claude n8n Home Assistant Schnittstelle"),
    ("API-Keys", "api", "keys", "Schlüssel Token"),
    ("Neuen API-Key erstellen", "api", "newkey", "Schlüssel Token anlegen"),
    # KI-Programme (seit 1.63.0)
    ("KI-Programm verbinden (Claude, ChatGPT, Gemini)", "mcp", "mcp", "MCP OAuth Assistent KI AI Connector anmelden Adresse Copilot Mistral"),
    ("Verbundene KI-Programme trennen", "mcp", "conns", "OAuth Verbindung widerrufen Zugriff entziehen"),
    ("Anleitung je KI-Programm", "mcp", "guide", "Claude Code Codex Gemini CLI Cursor VS Code n8n LM Studio Open WebUI Perplexity Grok"),
    ("Was über API und MCP nicht geht", "mcp", "limits", "gesperrt Liste Grenzen verboten"),
    ("Benutzer und Sicherheit über MCP ändern", "mcp", "mcpset", "Schalter Sperre Rückadresse Redirect 2FA"),
    # Zugriff
    ("Deine Verbindung", "access", "conn", "IP-Adresse Land"),
    ("Erlaubt-Liste", "access", "allow", "IP erlauben Whitelist Netz"),
    ("Länder sperren oder erlauben", "access", "countries", "Land GeoIP Geoblocking"),
    ("Automatisch sperren", "access", "autoban", "Fail2ban Fehlversuche IP sperren"),
    ("Sperrliste", "access", "blocklist", "IP gesperrt entsperren Blacklist"),
    # Benutzer, Rollen, Gruppen
    ("Benutzer anlegen und bearbeiten", "users", "", "Konto neu Passwort zurücksetzen"),
    ("Anmeldeverlauf", "users", "", "Login Protokoll fehlgeschlagen"),
    ("Rollen und Rechte", "roles", "", "Berechtigungen Admin Recht"),
    ("Gruppen", "groups", "", "Team Mitglieder"),
    # Mein Konto
    ("Mein Konto: Name, Sprache und Design", "account", "konto", "Anzeigename Datumsformat Uhrzeit Sprache dunkel hell Theme"),
    ("Passkeys", "account", "passkeys", "WebAuthn Fingerabdruck Face ID Sicherheitsschlüssel"),
    ("Zwei-Faktor-Anmeldung (2FA)", "account", "twofa", "Authenticator Backup-Codes TOTP"),
    ("Passwort ändern", "account", "password", "Kennwort neu"),
    ("Kalender abonnieren", "account", "ical", "iCal ics Outlook Google Kalender Zeitplan Abo"),
]

# Seiten, die zu einem Leisten-Eintrag gehoeren (z. B. /users/log zu Benutzer)
def _active(pid, path):
    url = PAGES[pid][1]
    if pid == "notify":
        return path == "/settings" or path.startswith("/settings/templates")
    return path == url or path.startswith(url + "/")


# Seiten nur fuer eine Plattform (seit 1.60.0): Windows-Einstellungen nur in der Windows-Version
PLATFORM_ONLY = {"windows": "win32"}


def _shown(pid):
    want = PLATFORM_ONLY.get(pid)
    return not want or sys.platform == want


def _allowed(perm, can, is_admin):
    if perm is None:
        return True
    if perm == "admin":
        return bool(is_admin)
    if isinstance(perm, tuple):
        return any(can(p) for p in perm)
    return bool(can(perm))


def nav(path, can, is_admin):
    """Gruppen fuer die Leiste: [{title, items: [{id, label, url, icon, active}]}], nur erlaubte Seiten."""
    out = []
    for title, ids in GROUPS:
        items = [{"id": p, "label": i18n.t(PAGES[p][0]), "url": PAGES[p][1], "icon": PAGES[p][3],
                  "active": _active(p, path)}
                 for p in ids if _shown(p) and _allowed(PAGES[p][2], can, is_admin)]
        if items:
            out.append({"title": i18n.t(title), "items": items})
    return out


def index(can, is_admin):
    """Suchindex fuer die erlaubten Seiten: Seiten selbst und ihre Bereiche."""
    out = []
    for _title, ids in GROUPS:
        for p in ids:
            label, url, perm, icon = PAGES[p]
            if not _shown(p) or not _allowed(perm, can, is_admin):
                continue
            out.append({"label": i18n.t(label), "page": i18n.t(label), "url": url, "icon": icon,
                        "k": label})
    for label, p, anchor, kw in INDEX:
        plabel, url, perm, icon = PAGES[p]
        if not _shown(p) or not _allowed(perm, can, is_admin):
            continue
        u = url + ("/log" if label == "Anmeldeverlauf" else "") + ("#" + anchor if anchor else "")
        tr = i18n.t(label)
        out.append({"label": tr, "page": i18n.t(plabel), "url": u, "icon": icon,
                    "k": " ".join(x for x in (label if tr != label else "", kw) if x)})
    return out


def _norm(s):
    s = (s or "").lower()
    for a, b in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss"), ("-", " "), ("_", " ")):
        s = s.replace(a, b)
    return s


def search(q, can, is_admin, limit=20):
    """Einstellungen suchen (fuer API/MCP): alle Woerter muessen in Name, Seite oder Stichwoertern vorkommen."""
    words = _norm(q).split()
    res = []
    for e in index(can, is_admin):
        hay = _norm(" ".join((e["label"], e["page"], e["k"])))
        if all(w in hay for w in words):
            score = sum(3 if w in _norm(e["label"]) else 1 for w in words)
            res.append((score, e))
    res.sort(key=lambda x: -x[0])
    return [{"label": e["label"], "page": e["page"], "url": e["url"]} for _, e in res[:limit]]
