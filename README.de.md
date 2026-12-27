<p align="center">
  <img src="docs/logo.png" alt="MirrorSync" width="480">
</p>

# MirrorSync – 1:1-Spiegelung mit Web-GUI und Zeitplänen

Version **1.64.1** · Änderungen siehe [CHANGELOG.md](CHANGELOG.md) (englisch) · [English version](README.md)

Ein Docker-Container, der Ordner **einweg 1:1 spiegelt** (wie FreeFileSync „Spiegeln"):
Das Ziel wird exakt wie die Quelle, inklusive Löschungen. Als Sync-Motor dient
[rclone](https://rclone.org), damit gehen **SMB, WebDAV (Nextcloud …), SFTP/SSH, FTP/FTPS,
S3, lokale Ordner** und viele mehr, in jeder Kombination (z. B. SMB → WebDAV).

![Aufgaben-Übersicht](docs/screenshots/jobs.png)

<details><summary>Weitere Screenshots</summary>

| | |
|---|---|
| ![Dunkles Design](docs/screenshots/jobs-dark.png) | ![Aufgabe bearbeiten](docs/screenshots/edit-job.png) |
| Dunkles Design | Aufgabe bearbeiten |
| ![Zeitpläne](docs/screenshots/schedules.png) | ![Speicherorte](docs/screenshots/remotes.png) |
| Zeitpläne | Speicherorte |
| ![Dateimanager](docs/screenshots/files.png) | |
| Dateimanager | |

</details>

<!-- toc -->
## Inhalt

- [Schnellstart](#schnellstart)
- [Funktionen](#funktionen)
- [Betrieb als Vermittler (Server A → Server B)](#betrieb-als-vermittler-server-a--server-b)
- [Installation](#installation)
  - [Mit Docker Compose (empfohlen)](#mit-docker-compose-empfohlen)
  - [Mit docker run](#mit-docker-run)
  - [Selbst bauen](#selbst-bauen)
- [Benutzer, Rechte und 2FA](#benutzer-rechte-und-2fa)
  - [Gruppen und „Sichtbar für“ (seit 1.22.0)](#gruppen-und-sichtbar-für-seit-1220)
  - [Ersteinrichtung](#ersteinrichtung)
  - [Passkeys](#passkeys)
- [Erste Schritte](#erste-schritte)
- [Vorschau der Ordnerstruktur (seit 1.43.0)](#vorschau-der-ordnerstruktur-seit-1430)
- [Nur einzelne Dateien und Ordner](#nur-einzelne-dateien-und-ordner)
- [Prüfen und schützen (seit 1.52.0)](#prüfen-und-schützen-seit-1520)
- **Neu in:** [1.64.1](#neu-in-1641) · [1.64.0](#neu-in-1640) · [1.63.0](#neu-in-1630) · [1.62.6](#neu-in-1626) · [1.62.5](#neu-in-1625) · [1.62.4](#neu-in-1624) · [1.62.3](#neu-in-1623) · [1.62.2](#neu-in-1622) · [1.62.1](#neu-in-1621) · [1.62.0](#neu-in-1620) · [1.61.4](#neu-in-1614) · [1.61.3](#neu-in-1613) · [1.61.2](#neu-in-1612) · [1.61.1](#neu-in-1611) · [1.61.0](#neu-in-1610) · [1.60.8](#neu-in-1608) · [1.60.7](#neu-in-1607) · [1.60.6](#neu-in-1606) · [1.60.5](#neu-in-1605) · [1.60.4](#neu-in-1604) · [1.60.3](#neu-in-1603) · [1.60.2](#neu-in-1602) · [1.60.1](#neu-in-1601) · [1.60.0](#neu-in-1600) · [1.59.0](#neu-in-1590) · [1.58.0](#neu-in-1580)
- [Wiederherstellungs-Test, Sicherung nach Bereichen (seit 1.57.0)](#wiederherstellungs-test-sicherung-nach-bereichen-seit-1570)
- [Einstellungen, Mehrfachauswahl und Ketten (seit 1.56.0)](#einstellungen-mehrfachauswahl-und-ketten-seit-1560)
- [Übersichtliche Einstellungen (seit 1.55.0)](#übersichtliche-einstellungen-seit-1550)
- [Hilfe (seit 1.54.0)](#hilfe-seit-1540)
  - [Uptime Kuma einrichten](#uptime-kuma-einrichten)
  - [Home Assistant einrichten](#home-assistant-einrichten)
  - [n8n als MCP-Client](#n8n-als-mcp-client)
- [Ziel verschlüsseln (seit 1.53.0)](#ziel-verschlüsseln-seit-1530)
- [Papierkorb und Wiederherstellen (seit 1.52.0)](#papierkorb-und-wiederherstellen-seit-1520)
- [Skripte, Snapshot und Wake-on-LAN (seit 1.52.0)](#skripte-snapshot-und-wake-on-lan-seit-1520)
- [Überwachung: Health-Check, Prometheus und Statistik (seit 1.52.0)](#überwachung-health-check-prometheus-und-statistik-seit-1520)
- [Wochenbericht, Ruhezeiten, Probe an alle Kanäle (seit 1.52.0)](#wochenbericht-ruhezeiten-probe-an-alle-kanäle-seit-1520)
- [Als App installieren, Versionshinweise (seit 1.52.0)](#als-app-installieren-versionshinweise-seit-1520)
- [Diagramme im Dashboard (seit 1.51.0)](#diagramme-im-dashboard-seit-1510)
- [Dashboard-Baukasten und Tabs (seit 1.51.0)](#dashboard-baukasten-und-tabs-seit-1510)
- [Dashboard (seit 1.51.0)](#dashboard-seit-1510)
- [Neustart und alte Images (seit 1.51.0)](#neustart-und-alte-images-seit-1510)
- [Zeitfenster (seit 1.51.0)](#zeitfenster-seit-1510)
- [Duplizieren, Protokoll wechseln, Spiegeln ohne Löschen (seit 1.51.0)](#duplizieren-protokoll-wechseln-spiegeln-ohne-löschen-seit-1510)
- [Änderungen erkennen und Tempo (seit 1.50.0)](#änderungen-erkennen-und-tempo-seit-1500)
- [Ausschlüsse](#ausschlüsse)
- [Anmeldungen, Sperren und Länder](#anmeldungen-sperren-und-länder)
- [Zugriff nach IP-Adresse und Land](#zugriff-nach-ip-adresse-und-land)
- [Zwei-Wege-Sync (seit 1.31.0)](#zwei-wege-sync-seit-1310)
- [Start: Uhrzeit, Kette, Live oder manuell](#start-uhrzeit-kette-live-oder-manuell)
  - [Fortlaufend (Live)](#fortlaufend-live)
- [Apprise](#apprise)
- [Eigene Benachrichtigungstexte](#eigene-benachrichtigungstexte)
- [Seitenleiste einklappen (seit 1.33.0)](#seitenleiste-einklappen-seit-1330)
- [Datei-Browser](#datei-browser)
- [Dateimanager](#dateimanager)
- [Aufgaben pausieren](#aufgaben-pausieren)
- [Audit-Log](#audit-log)
- [Bandbreite](#bandbreite)
- [Logs](#logs)
- [API-Keys, REST-API und MCP](#api-keys-rest-api-und-mcp)
  - [REST-API](#rest-api)
  - [MCP-Server](#mcp-server)
- [Datenbank, Export und Import](#datenbank-export-und-import)
  - [Automatische Sicherung](#automatische-sicherung)
- [Sprachen](#sprachen)
- [Hinweis auf neue Versionen (seit 1.34.0)](#hinweis-auf-neue-versionen-seit-1340)
- [Selbst-Update über den Docker-Socket (seit 1.42.0, optional)](#selbst-update-über-den-docker-socket-seit-1420-optional)
- [Windows (seit 1.60.0)](#windows-seit-1600)
- [Android-App (seit 1.40.0)](#android-app-seit-1400)
- [Update auf eine neue Version](#update-auf-eine-neue-version)
- [Hinweise](#hinweise)

<!-- /toc -->

## Schnellstart
```bash
docker run -d --name mirrorsync --restart unless-stopped \
  -p 8080:8080 -e PORT=8080 -e TZ=Europe/Berlin \
  -v ./config:/config -v ./logs:/logs \
  ghcr.io/dermilderjoghurt/mirrorsync:latest
```
Dann `http://<docker-host>:8080` öffnen und den ersten Admin anlegen.

## Funktionen
- **Mehrere Benutzer** mit **eigenen Rollen** (Einzelrechte pro Aktion, beschränkbar auf einzelne Aufgaben und Speicherorte), **2FA** per Authenticator-App inkl. Backup-Codes und **Passkeys**
- **REST-API mit Swagger** und **MCP-Server** für n8n, Home Assistant, Skripte und KI-Assistenten, mit **API-Keys** und Rechten wie bei Benutzern
- **Fünf Sprachen**: Englisch (Standard), Deutsch, Spanisch, Italienisch, Französisch. Sprache bei der Einrichtung wählen, jeder Benutzer stellt seine eigene ein
- **Automatische Sicherung** nach Zeitplan, nur wenn sich etwas geändert hat, optional verschlüsselt und mit Benachrichtigung
- **Ersteinrichtung im Browser** mit Einmal-Code aus dem Container-Log, kein Passwort in der Compose-Datei
- Moderne Web-GUI (Seitenleiste, helles und dunkles Design) mit eigener Login-Seite: Aufgaben anlegen, bearbeiten, starten, stoppen
- **Aufgabenplanung** pro Aufgabe per Cron-Zeitplan, mit Vorlagen (stündlich, täglich 03:00 …), als Kette nach einer anderen Aufgabe oder **fortlaufend (Live)** alle paar Minuten
- **Zwei-Wege-Sync** (rclone bisync): Änderungen und Löschungen auf beiden Seiten werden übertragen, mit Konfliktregel und Löschschutz
- **Audit-Log**: wer hat wann was gemacht, mit Vorher/Nachher, Filter, Suche und CSV-Export
- **Speicherorte für alle rclone-Speicherarten** (rund 55) direkt in der GUI anlegen, bearbeiten und per Klick testen: SMB, WebDAV, SFTP, FTP, S3 (AWS, MinIO, Wasabi …), B2, Azure, Google Drive, OneDrive, Dropbox, pCloud, MEGA, crypt usw.
- Browser-Anmeldung (OAuth) für Google Drive, OneDrive, Dropbox, pCloud … mit Schritt-für-Schritt-Anleitung in der GUI
- **Dateimanager** (Seitenleiste „Dateien“): in einem oder zwei Speicherorten nebeneinander browsen, Ordnergrößen
  und Berechtigungen ansehen, Textdateien bearbeiten, hoch- und herunterladen, umbenennen, löschen, kopieren und
  verschieben, auch von einem Speicherort in den anderen
- **Datei-Browser** im Aufgabenformular für Quelle, Ziel und Ausschlüsse (Seitenpanel mit Größe, Datum, Sortierung, Suche)
- Aufgaben **pausieren**, unbefristet oder bis zu einem Zeitpunkt
- **Ausschlüsse**: Ordner, Dateien oder Muster (z. B. `/Temp/`, `*.tmp`) pro Aufgabe ausschließen, Ordner per Klick aus der Quelle wählbar
- **Testlauf** (zeigt nur, was passieren würde), Live-Log und ein eigenes Log für jeden Lauf (Filter, Suche, Download)
- **Versionierung**: gelöschte/überschriebene Dateien landen in `<ziel>.versions/<datum>`, optional nur die
  letzten N Versionen bzw. höchstens X Tage behalten (Ältere werden nach jedem Lauf entfernt)
- **Lösch-Schutz**: Lauf bricht ab, wenn mehr als N Dateien gelöscht würden
- **Windows-Version** (seit 1.60.0): als Installer für alle Benutzer oder portabel, mit rclone, Tray-Symbol und Selbst-Update, siehe [Windows](#windows-seit-1600)
- **Umgebungen** (seit 1.60.0): weitere MirrorSync-Instanzen (Docker oder Windows) von einer Zentrale aus bedienen, komplette Offline-Kopie, offline bearbeiten und später abgleichen (seit 1.60.5)
- **Aufgaben-Gruppen, Start-Webhooks, Telegram- und Discord-Bot** (seit 1.59.0): mehrere Aufgaben mit einem Klick, aus Home Assistant/n8n per Link oder per Chat starten
- **Mehrere Ziele einzeln steuern** (seit 1.59.0): an/aus, eigene Filter, Reihenfolge per Ziehen, gleichzeitig oder nacheinander, nur fehlgeschlagene Ziele neu starten; **Speicherverlauf** je Ziel als Diagramm
- **Wochenansicht** der Zeitpläne zum Verschieben per Ziehen, **Lösch-Vorschau** vor dem Speichern, **Einrichtungs-Assistent**, planbarer **Wiederherstellungs-Test** und **Sicherung nach jeder Änderung** (auch auf ein Ziel)
- **Live-Log** (seit 1.58.0): Auto-Refresh, „Nach unten springen“ mit Zähler neuer Zeilen, Suche mit Hervorhebung, nur Fehler/Warnungen, Zeilenfarben, Zeilenumbruch und Download als .txt auch während des Laufs
- **Läufe vergleichen, PDF-Bericht, doppelte Dateien** (seit 1.58.0): was hat sich zwischen zwei Läufen geändert, Laufbericht als PDF, Doppelte in Quelle oder Ziel mit Platzersparnis
- **Umbenennungen erkennen, Größenfilter, mehrere Ziele** (seit 1.58.0): verschobene Dateien nur umbenennen statt neu kopieren, große oder kleine Dateien auslassen, eine Quelle in bis zu 10 weitere Ziele spiegeln
- **Tags, Notizen, Prioritäten und Warteschlange** (seit 1.58.0), **globaler Wartungsmodus** mit automatischem Ende und **FreeFileSync-Import** (.ffs_batch)
- **MQTT für Home Assistant** (seit 1.58.0) mit Discovery und Befehlen, **Kalender-Export (iCal)** der geplanten Läufe, **Bildvorschau** und **zeitlich begrenzte Freigabelinks** im Dateimanager
- **Wiederherstellungs-Test** (seit 1.57.0): holt stichprobenartig Dateien aus dem Ziel zurück und vergleicht sie Byte für Byte mit der Quelle
- **Sicherung mit Haken pro Bereich** (seit 1.57.0): Aufgaben, Speicherorte, Benutzer, einzelne Einstellungs-Gruppen usw. einzeln exportieren und wiederherstellen, ersetzen oder ergänzen
- **Mehrfachauswahl** (seit 1.56.0): mehrere Aufgaben oder Speicherorte markieren und gemeinsam starten, testen, duplizieren oder löschen; **▶ Nur diese** startet eine Aufgabe ohne Folgeaufgaben
- **Übersichtliche Einstellungen** (seit 1.55.0): Leiste links mit Gruppen und Suchfeld, Gruppen für Sicherheit, Wartung, Monitoring und Netzwerk, Aufgaben mit Reitern und Zusammenfassung, Speicherorte komplett bearbeitbar (auch umbenennen)
- **Hilfe mit Suche** (seit 1.54.0): erklärt jede Einstellung, mit Anleitungen für API, MCP, Uptime Kuma und Home Assistant
- **Ziel verschlüsseln** (seit 1.53.0): Daten liegen auf Server B nur verschlüsselt (rclone crypt), Dateinamen wahlweise auch
- **Prüflauf nach dem Sync** (seit 1.52.0): vergleicht Quelle und Ziel Datei für Datei und zeigt „1:1 gleich“ oder die Abweichungen
- **Löschwarnung** (seit 1.52.0): würde ein Lauf mehr als X % der Dateien löschen, pausiert er und fragt nach (Schutz vor Ransomware oder leerer Quelle)
- **Papierkorb durchsuchen und wiederherstellen**, **Speicherprüfung am Ziel**, **automatisch neu versuchen**, **`.nosync`-Ordner überspringen**
- **Skripte vor/nach dem Lauf**, **Snapshot am Ziel** (ZFS/Btrfs) und **Wake-on-LAN** mit Schlafenlegen danach
- **Health-Check** `/health/jobs` (Uptime Kuma, Home Assistant), **Prometheus** `/metrics`, **Statistik pro Monat** mit Datenvolumen-Limit
- **Wochenbericht**, **Ruhezeiten** und **Probe an alle Kanäle** bei den Benachrichtigungen
- **Als App installierbar (PWA)**, „Neu in dieser Version“ nach Updates und Versionshinweise direkt in der GUI
- **Benachrichtigungen** per Webhook (ntfy, Discord, Slack, Home Assistant, n8n …), E-Mail (SMTP), Telegram und **Apprise** (über 100 Dienste, direkt oder über einen Apprise-API-Server), mit Test-Knopf; wann (immer / nur bei Fehler / nie) als Standard für alle Aufgaben, oder direkt in der Aufgabe mit eigenen Kanälen, Empfängern, Chat-ID und Test-Knopf

## Betrieb als Vermittler (Server A → Server B)
Der Container muss nicht auf A oder B laufen. Er verbindet sich zu beiden und reicht die Daten durch:
Speicherort `server-a` (z. B. SFTP) und `server-b` (z. B. SMB) anlegen, dann eine Aufgabe
`server-a:/pfad` → `server-b:freigabe/pfad`. Lokale Ordner müssen dafür nicht eingebunden werden.
Beachte: Alle Daten fließen durch den Docker-Host, seine Verbindung zu A und B bestimmt das Tempo.
Geänderte Dateien werden komplett neu übertragen (kein Delta wie bei rsync).

## Installation
Das fertige Image liegt in der GitHub Container Registry: `ghcr.io/dermilderjoghurt/mirrorsync`
(für amd64 und arm64, z. B. Raspberry Pi). Tags: `latest` (neueste Version), `1.64.1` (feste Version),
`1.40` (neuester Patch dieser Version). Das Image wird nur veröffentlicht, wenn sich die Versionsnummer ändert.
Update-Prüfer wie Dockhand oder Watchtower melden deshalb nur dann ein Update, wenn es wirklich eine neue Version gibt.

### Mit Docker Compose (empfohlen)
1. Ordner anlegen und die [`docker-compose.yml`](docker-compose.yml) hineinlegen, z. B. nach `/opt/mirrorsync/`.
2. Bei Bedarf anpassen:
   - Port: `ports: - "8080:8080"` (linke Zahl = Port auf dem Docker-Host, frei wählbar).
   - Benutzer und Passwort gehören **nicht** in die Compose-Datei. Den ersten Admin legst du beim ersten Aufruf
     der Web-GUI an (siehe „Ersteinrichtung“).
   - optional lokale Ordner unter `volumes` (erscheinen in der GUI als `/data/...`)
3. Starten:
   ```bash
   cd /opt/mirrorsync
   docker compose up -d
   ```
4. Im Browser `http://<docker-host>:8080` öffnen.

**Portainer:** Die `docker-compose.yml` einfach in den Stack-Editor kopieren, es muss nichts gebaut werden.

### Mit docker run
```bash
docker run -d \
  --name mirrorsync \
  --restart unless-stopped \
  -p 8080:8080 \
  -e PORT=8080 \
  -e TZ=Europe/Berlin \
  -v /opt/mirrorsync/config:/config \
  -v /opt/mirrorsync/logs:/logs \
  ghcr.io/dermilderjoghurt/mirrorsync:latest
```
Lokale Ordner zusätzlich mit z. B. `-v /srv/daten:/data/daten:ro` einbinden.

### Selbst bauen
Repo klonen und in der `docker-compose.yml` die Zeile `image:` durch `build: .` ersetzen (oder
`docker build -t mirrorsync .`), dann `docker compose up -d --build`.

## Benutzer, Rechte und 2FA
Unter **Einstellungen → Benutzer** werden Benutzer angelegt, unter **Einstellungen → Rollen** die Rollen.
Mitgeliefert sind drei Vorlagen:

| Rolle | darf |
|---|---|
| Admin | alles (fest, nicht änderbar, damit sich niemand aussperrt) |
| Operator | Aufgaben anlegen, bearbeiten, löschen, starten; Speicherorte ansehen, testen, durchsuchen |
| Nur lesen | Aufgaben, Status und Logs ansehen |

**Eigene Rollen** („Neue Rolle“ oder „Als Vorlage“ bei einer bestehenden) setzen sich aus Einzelrechten zusammen:

- *Aufgaben:* ansehen, anlegen, bearbeiten, löschen, starten/stoppen, Testlauf, Logs, Benachrichtigungen der
  Aufgabe ändern, zusätzliche rclone-Optionen ändern, Zwei-Wege-Sync einrichten (schreibt auch in die Quelle;
  ohne dieses Recht kann man eine Zwei-Wege-Aufgabe bearbeiten, aber nicht ein- oder ausschalten)
- *Speicherorte:* ansehen, testen, Ordner durchsuchen, anlegen, bearbeiten/neu anmelden, entfernen,
  lokale Ordner (`/data`) verwenden
- *Dateimanager:* Dateien ansehen (durchsuchen, Größen, Berechtigungen, herunterladen), bearbeiten (hochladen,
  bearbeiten, umbenennen, Ordner anlegen, kopieren), löschen (auch nötig zum Verschieben)
- *Benachrichtigungen (Standard):* ansehen, ändern
- *Benutzer und Rollen:* Benutzer ansehen, Benutzer verwalten, Rollen verwalten, Gruppen verwalten
- *System:* allgemeine Einstellungen (Log-Aufbewahrung, Standard-Bandbreite) ändern

Zusätzlich lässt sich jede Rolle auf **ausgewählte Aufgaben** und **ausgewählte Speicherorte** beschränken.
Benutzer sehen dann nur diese; selbst angelegte Aufgaben sehen sie immer. Beim Anlegen und Bearbeiten von
Aufgaben sind als Quelle und Ziel nur erlaubte Speicherorte möglich. Niemand kann eine Rolle mit mehr
Rechten anlegen oder vergeben, als er selbst hat.

### Gruppen und „Sichtbar für“ (seit 1.22.0)
Unter **Einstellungen → Gruppen** (Recht „Gruppen verwalten“) fasst du Benutzer und API-Keys zu Gruppen
zusammen, z. B. „Buchhaltung“ oder „Home Assistant“.

- **Zusätzliche Rechte:** Eine Gruppe kann Rechte geben. Ein Mitglied hat die Rechte seiner Rolle plus die
  Rechte aller seiner Gruppen. Beispiel: Rolle „Nur lesen“ plus Gruppe mit „starten und stoppen“. Vergeben kann
  man nur Rechte, die man selbst hat.
- **Sichtbar für:** Bei jeder Aufgabe und jedem Speicherort stellst du ein, wer ihn sieht: „alle mit dem
  passenden Recht“ (Standard, wie bisher) oder nur ausgewählte Benutzer und Gruppen. Wer etwas nicht sieht,
  kann es auch nicht starten, ändern, als Auslöser einer Kette oder als Quelle/Ziel wählen.
- Admins sehen immer alles, wer eine Aufgabe angelegt hat, sieht sie auch. Man kann sich nicht selbst
  ausblenden. Eine Beschränkung der Rolle auf einzelne Aufgaben/Speicherorte gilt zusätzlich.
- Mitgliedschaften lassen sich auch beim Benutzer unter „Gruppen“ setzen. Die Gruppenseite zeigt, welche
  eingeschränkten Aufgaben und Speicherorte eine Gruppe sieht.
- Wird ein Benutzer oder eine Gruppe gelöscht, verschwindet er bzw. sie aus allen „Sichtbar für“-Listen.
- Änderungen stehen im Audit-Log, Gruppen und Sichtbarkeit sind in Sicherung und Export enthalten.

Unter **Einstellungen → Mein Konto** richtet jeder Benutzer selbst 2FA ein (QR-Code mit Google/Microsoft
Authenticator, Aegis, 2FAS, Bitwarden … scannen) und bekommt 10 Backup-Codes, die nur einmal angezeigt werden.
Passwörter werden gehasht in der Datenbank `config/mirrorsync.db` gespeichert.

**2FA erzwingen** (seit 1.41.0): Unter **Einstellungen → Sicherheit → Anmeldung und Sicherheit** wählst du global
*Aus (nur pro Benutzer)*, *Für neue Benutzer* oder *Für alle Benutzer*. Pro Benutzer gibt es unter
**Benutzer → Bearbeiten** das Häkchen **„2FA erzwingen“** (bei „Für neue Benutzer“ ist es beim Anlegen schon
gesetzt). Wer 2FA einrichten muss, landet nach der Anmeldung direkt bei „Mein Konto“ mit dem QR-Code und kann
nichts anderes tun, bis die Authenticator-App eingerichtet ist. Ausschalten kann die 2FA dann nur ein Admin
(„2FA zurücksetzen“, danach muss der Benutzer sie beim nächsten Anmelden neu einrichten). Die Benutzerliste zeigt
„Pflicht, noch nicht eingerichtet“. API-Keys (REST, MCP) sind davon nicht betroffen. Rechte: global
`system.settings`, pro Benutzer `users.manage`; per API `require_2fa_mode` (`update_security_settings`) und
`require_2fa` (`create_user`, `update_user`).

- **Bestehende Installation:** Sind schon Benutzer angelegt, ändert sich nichts. `WEB_USER`/`WEB_PASS` kannst du
  aus der Compose-Datei löschen, sie werden nur noch für den Notfall (`ADMIN_RESET`) gebraucht.

### Ersteinrichtung
Solange noch kein Benutzer angelegt ist, führt der erste Aufruf im Browser direkt zur Ersteinrichtung:
1. Web-GUI öffnen, Benutzername und Passwort eingeben → der erste Admin ist angelegt.
2. Optional gleich 2FA (Authenticator-App) und/oder einen Passkey einrichten, oder „Fertig“.

> **Achtung:** Bis der Admin angelegt ist, kann jeder, der die Web-GUI erreicht, diesen Admin anlegen. Lege ihn
> deshalb gleich nach dem ersten Start an. Ist der Container schon vorher aus dem Internet erreichbar (z. B. über
> eine Portfreigabe), setze `SETUP_TOKEN=true`: Dann schreibt der Container beim ersten Start einen
> **Einrichtungs-Code** ins Log (`docker logs mirrorsync`, auch in `config/setup_token`), ohne den sich der Admin
> nicht anlegen lässt. Fehlversuche werden gebremst und geloggt, nach der Einrichtung wird der Code gelöscht.

Wer weiter `WEB_USER`/`WEB_PASS` setzt, bekommt wie früher den Admin automatisch angelegt.

### Passkeys
Statt Passwort (+ 2FA) kann sich jeder Benutzer mit einem **Passkey** anmelden: Fingerabdruck, Gesicht,
Geräte-PIN, Passwort-Manager oder Sicherheitsschlüssel (YubiKey). Einrichten unter **Einstellungen → Mein
Konto → Passkeys**, mehrere pro Benutzer möglich (umbenennen, entfernen). Auf der Anmeldeseite dann
„Mit Passkey anmelden“, ein Benutzername ist nicht nötig.

- Passkeys brauchen **HTTPS und einen Domainnamen**, z. B. `https://sync.example.de` über einen Reverse-Proxy. Über
  `http://192.168.1.50` bietet MirrorSync keine Passkeys an und erklärt, warum: Browser erlauben Passkeys nur
  auf sicheren HTTPS-Seiten, und ein Passkey ist immer an einen Domainnamen gebunden, nie an eine IP.
- MirrorSync nimmt die aufgerufene Adresse. Leitet der Proxy den Host nicht durch, unter **Einstellungen →
  Sicherheit → Anmeldung und Sicherheit → Passkeys** die öffentliche Adresse eintragen (oder `PUBLIC_URL=` in der Compose-Datei).
  Eine spätere Änderung der Adresse macht bestehende Passkeys unbrauchbar.
- Gerät verloren: Ein Admin entfernt die Passkeys des Benutzers unter „Bearbeiten“. Anmelden mit Passwort
  geht immer weiter. Hinzufügen und Entfernen steht im Audit-Log.
- **Handy verloren:** Ein anderer Admin setzt die 2FA unter „Bearbeiten“ zurück, oder du meldest dich mit
  einem Backup-Code an.
- **Admin-Passwort vergessen:** In der Compose-Datei `ADMIN_RESET=true` setzen, Container neu starten
  (`docker compose up -d`). Passwort und 2FA von `WEB_USER` sind dann wieder `WEB_PASS`. Danach
  `ADMIN_RESET` wieder auskommentieren und neu starten.

## Erste Schritte
1. **Speicherorte** → z. B. SMB-Freigabe anlegen (Name `nas`, Server, Benutzer, Passwort) → **Testen**.
2. **Neue Aufgabe**: Quelle `/data/daten/fotos`, Ziel `nas:backup/fotos`, Zeitplan wählen.
3. Zuerst **Test** klicken und im Log prüfen, was kopiert/gelöscht würde.
4. Passt alles → **▶** oder auf den Zeitplan warten.

Pfadschreibweise: lokal `/data/…`, entfernt `name:pfad` (bei SMB: `name:freigabe/ordner`).

**Ordner oder nur Inhalt?** Standard ist wie bei rsync mit Schrägstrich am Ende: der *Inhalt* der Quelle
landet direkt im Ziel. Mit dem Häkchen „Quellordner selbst mitkopieren“ wird im Ziel ein Ordner mit dem
Namen der Quelle angelegt. Beispiel Quelle `NAS:backup/OPNsense`, Ziel `backup-server:sicherung`:

| Häkchen | Ergebnis im Ziel | gelöscht wird nur in |
|---|---|---|
| aus | `sicherung/config.xml …` | `sicherung` |
| an | `sicherung/OPNsense/config.xml …` | `sicherung/OPNsense` |

Mit Häkchen bleiben andere Ordner im Ziel (z. B. `sicherung/Anderes`) unberührt. Ausschlüsse gelten immer
relativ zur Quelle, die Versionierung landet in `sicherung/OPNsense.versions/…`. Das Formular zeigt das
Ergebnis vor dem Speichern an.

## Vorschau der Ordnerstruktur (seit 1.43.0)
In einer Aufgabe zeigt der Knopf **„🗂 Vorschau der Ordnerstruktur“** (unter dem Ziel), wie das Ziel nach dem
nächsten Lauf aussieht. Es werden nur Quelle und Ziel gelesen, nichts wird kopiert oder gelöscht. Die Vorschau
nimmt die Werte, die gerade im Formular stehen, du musst also nicht erst speichern.

- **„✅ Ergebnis“** (seit 1.45.0, Standard): das Ziel genau so, wie es nach dem Lauf aussieht, fast wie der
  Datei-Browser (Name, Größe, Geändert). Was gelöscht wird, ist hier nicht mehr zu sehen.
- **„📂 Änderungen“** (seit 1.44.0): dieselbe Ansicht zum Durchklicken, aber mit Spalte Änderung, auch mit dem, was
  gelöscht wird, und **„Nur Änderungen zeigen“**.
- **„📂 Ergebnis im Browser öffnen“** (seit 1.46.0, neben dem Vorschau-Knopf und im Vorschau-Fenster): öffnet in
  einem neuen Tab eine eigene Seite, die aussieht wie **Dateien** (Pfadzeile, „Nach oben“, Name, Größe mit Anzahl
  Dateien, Geändert, Rechte), aber das Ziel **nach dem Lauf** zeigt und nur zum Ansehen ist. Gelöschtes fehlt dort;
  mit „Änderungen markieren“ siehst du zusätzlich, was neu ist, aktualisiert oder gelöscht wird.
- **„Nach oben“ bis zum Stammverzeichnis** (seit 1.47.0, in allen Vorschau-Browsern): Oberhalb des Ziels siehst
  du die echten Ordner des Speicherorts, so wie sie jetzt sind (die Aufgabe ändert dort nichts). Der Weg zum Ziel ist
  mit „→ zum Ziel“ und „🎯 Ziel der Aufgabe“ markiert, Ordner, die es noch nicht gibt, mit „wird angelegt“. Ein Klick
  darauf führt zurück in die Vorschau. Dafür braucht es zusätzlich das Recht `remotes.browse` („Ordner
  durchsuchen“), ohne das Recht ist am Ziel Schluss. API/MCP: `path` mit `../` (z. B. `../..`) liefert die echten
  Einträge mit `status: outside`, der Weg zum Ziel hat `target: way` bzw. `dest`.
- In beiden Ansichten Ordner anklicken, über die Pfadleiste oder „⬆ ..“ zurück und im Ordner suchen. Mit
  **„🌳 Baum“** wechselst du zur aufklappbaren Baumansicht, die Wahl merkt sich der Browser.
- Jeder Eintrag ist markiert: **neu**, **wird aktualisiert**
  (Größe oder Änderungszeit anders), **wird gelöscht** (gibt es in der Quelle nicht mehr) oder unverändert. Ordner
  zeigen, wie viele Dateien darin neu sind, aktualisiert oder gelöscht werden.
- Es gelten dieselben Regeln wie beim echten Lauf: „Nur diese Dateien und Ordner“, Ausschlüsse, „Quellordner
  mitkopieren“ und „Ausgeschlossenes auch im Ziel löschen“.
- Bei **Zwei-Wege** zeigt die Vorschau, wie beide Seiten danach aussehen. Was nur auf Seite B liegt, ist mit
  „kommt nach A“ markiert. Löschungen seit dem letzten Lauf sind dabei nicht berücksichtigt.
- Gibt es das Ziel noch nicht, steht das oben, und alles ist „neu“. Bei sehr vielen Dateien (über 3000) werden
  nur die ersten einzeln gezeigt, die Zähler stimmen trotzdem.
- **Recht:** `jobs.preview` („Vorschau der Ordnerstruktur im Ziel ansehen und durchklicken“). Admins und die Standardrolle
  Operator haben es. Eigene Rollen, die schon in der Datenbank stehen, bekommen es nicht automatisch.
- **API/MCP:** `POST /api/v1/jobs/{job_id}/preview` (`preview_job`, gespeicherte Aufgabe, Felder optional
  überschreibbar) und `POST /api/v1/jobs/preview` (`preview_paths`, nur `source` und `dest`). Antwort mit
  `summary` (Zähler) und `text` (Baum mit `+` neu, `~` aktualisiert, `-` gelöscht, `<` nach Seite A), mit
  `tree: true` auch als JSON. Mit `path` (z. B. `Fotos/2024`) wird ein Ordner wie im Datei-Browser geöffnet
  (`entries` mit `name`, `dir`, `status`, `size`, `modified`, bei Ordnern `counts`), mit `only_changes: true` nur
  Einträge, die sich ändern, mit `result: true` das Ergebnis ohne Gelöschtes (für `text`, `entries` und `tree`).

## Nur einzelne Dateien und Ordner
Im Feld **Nur diese Dateien und Ordner** stehen Einträge relativ zur Quelle, einer pro Zeile, Ordner mit `/` am
Ende (z. B. `Projekte/` und `bericht.docx`). Am einfachsten setzt du im Quell-Browser Häkchen an Ordner und
Dateien, auch über mehrere Unterordner verteilt, und klickst „Übernehmen“. Liegt alles in der bisherigen Quelle,
bleibt sie Basisordner, sonst wird der gemeinsame Elternordner zur Quelle.

- Nur die Auswahl wird geprüft und gespiegelt. Im Ziel wird nur innerhalb der Auswahl gelöscht (z. B. eine
  ausgewählte Datei, die in der Quelle verschwindet), alles andere im Ziel bleibt unberührt.
- Ausschlüsse gelten zusätzlich (z. B. `*.tmp` in einem ausgewählten Ordner). „Ausgeschlossenes auch im Ziel
  löschen“ ist bei einer Auswahl wirkungslos, damit nichts außerhalb gelöscht wird.
- Trägst du als Quelle direkt eine Datei ein (`NAS:data/f3.txt`), wird beim Speichern daraus Quelle
  `NAS:data` mit Auswahl `f3.txt`.
- Live-Sync, Testlauf und Versionierung funktionieren wie gewohnt. **„Quellordner mitkopieren“ ist bei einer
  Auswahl aus** (seit 1.27.0): Die gewählten Ordner und Dateien landen direkt im Ziel, z. B. Quelle
  `NAS:share` mit Auswahl `10-Temp/` und Ziel `Familie-NAS:share` ergibt `Familie-NAS:share/10-Temp`.
- Leeres Feld = der ganze Quellordner wie bisher.

## Prüfen und schützen (seit 1.52.0)
In der Aufgabe unter **Prüfen und schützen**:
- **Prüflauf nach dem Sync**: aus, nach jedem Lauf, höchstens täglich oder wöchentlich. MirrorSync vergleicht mit
  `rclone check` Quelle und Ziel (Prüfsumme, wenn beide Seiten eine gemeinsame haben, sonst Größe; oder Inhalt Byte für
  Byte). Ergebnis im Verlauf („1:1 gleich (1234 Dateien)“ oder die Abweichungen im Log); Abweichungen machen den Lauf
  zum Fehler. Im Log prüft **🔎 Jetzt prüfen** jederzeit, ohne zu spiegeln.
- **Löschwarnung ab X %**: Vor jedem echten Lauf spielt MirrorSync den Abgleich als Test durch. Würden mindestens X %
  der Dateien im Ziel gelöscht (und mindestens N Dateien), hält der Lauf an, nichts wird verändert, Status
  „Freigabe nötig“ und Benachrichtigung. Freigeben oder verwerfen in der Übersicht, im Log oder per API/MCP
  (`approve_job`, `dismiss_delete_warning`). Neues Recht `jobs.approve` (hat auch die Rolle Operator).
- **Speicher am Ziel prüfen**: vor dem Lauf, ob genug Platz frei ist (laut Testlauf benötigte Menge plus optional ein
  Mindestwert in GB). Warnen oder den Lauf gar nicht erst starten.
- **Neu versuchen nach (Minuten)**, z. B. `5, 15, 60`: nur bei Netzwerkproblemen oder bei jedem Fehler. Gemeldet wird
  erst, wenn auch der letzte Versuch scheitert.
- **`.nosync`**: Liegt in einem Ordner der Quelle eine Datei `.nosync`, wird er übersprungen; im Ziel bleibt er
  unberührt (bei neuen Aufgaben an).

## Neu in 1.64.1
- Sicherheit: Präparierte Sprachdateien können MirrorSync nicht mehr ausbremsen (Code-Scanning), keine neuen Funktionen.

## Neu in 1.64.0
- Einstellungen → **Sprache**: Vorgabe für alle oder wie im Browser, Schreibweise von Datum und Uhrzeit, Sprachdateien herunterladen
  und hochladen, Stand und fehlende Texte je Sprache. Siehe [Sprachen](#sprachen).
- Jeder Benutzer wählt Sprache, Datum und Uhrzeit unter Mein Konto. Namen von Aufgaben, Benutzern und Ordnern werden nie übersetzt.

## Neu in 1.63.0
- KI-Programme per Anmeldung verbinden (OAuth mit 2FA und Rolle), schlanker MCP-Server mit Suche, Plan und Bestätigung, Anleitungen
  für 13 Programme, Liste, was über API und MCP nicht geht. API-Key auch ohne „Bearer“.
- Tabellen mit Filter und verschiebbaren Spalten, Hinweis auf nicht gespeicherte Änderungen, mittlere Maustaste öffnet neue Tabs.
- Feste Abläufe, die MCP-Tools wie `run_job` direkt aufrufen, bitte auf die REST-API umstellen (siehe [MCP-Server](#mcp-server)).

## Neu in 1.62.6
- Zeitplan-Komponente aktualisiert (apscheduler 3.11.4, Dependabot): Fehlerbehebungen rund um die Zeitumstellung, keine neuen Funktionen.

## Neu in 1.62.5
- Sicherheits-Fixes nach dem CodeQL-Scan: Snapshot-Pfade, Zusatz-Optionen und Schlüssel von SSH-Servern werden geprüft, webauthn 3.1.0. Update empfohlen.

## Neu in 1.62.4
- Home Assistant (MQTT): Gelöschte Umgebungen, Aufgaben und Gruppen verschwinden jetzt sofort aus Home Assistant, auch Überbleibsel von früher. Neue und umbenannte erscheinen ohne Neustart.

## Neu in 1.62.3
- Sicherheits-Scan aktualisiert (CodeQL-Action 4.39.7, Dependabot), keine Funktionsänderungen.

## Neu in 1.62.2
- Sicherheits-Updates im Image: sqlite 3.54.1-r1 und rclone 1.76.1 mit aktueller Go-Netzwerkbibliothek (x/net 0.64.0), keine Funktionsänderungen.

## Neu in 1.62.1
- Komponenten aktualisiert (Apprise 2.4.0 für Benachrichtigungen, Gradle 9.9.4 für die Android-App, CodeQL-Action 4.39.6 für den Sicherheits-Scan), keine Funktionsänderungen.

## Neu in 1.62.0

**🆘 Notfallblatt** als PDF (Einstellungen → System oder im Log einer Aufgabe): wo die Daten liegen und wie man ohne
MirrorSync herankommt (Explorer, SFTP-Programm, rclone, crypt, restic), ohne Passwörter. Dazu der Hinweis **⚠️ Das ist zu
beachten** pro Aufgabe (optional vor jedem Start bestätigen), **Tags und Notiz für Speicherorte**, **farbige Tags** und
**📱 App verbinden** per QR-Code (Android-App mit Scanner).

## Neu in 1.61.4

**Statusseite ohne Login** (Einstellungen → Monitoring → 🚦 Statusseite): eine schreibgeschützte Seite mit Ampel,
letztem und nächstem Lauf, Fortschritt und Erreichbarkeit der Speicherorte, über einen geheimen Link zum Einbetten in
Home Assistant oder als Kiosk. Dazu die **Lauf-Vorhersage**: geschätzte Dauer und Menge des nächsten Laufs aus
früheren Läufen, im Log, am Start-Knopf, in der Live-Grafik und auf der Statusseite.

## Neu in 1.61.3

Läuft eine Aufgabe, hat das Log jetzt den Knopf **📈 Live** neben **Stopp**. Er öffnet die Live-Grafik wie bei
FreeFileSync. Auch im Verlauf (Zeile des laufenden Laufs) und in **Ganzes Log mit Filter**.

## Neu in 1.61.2

Beim Bearbeiten eines Speicherorts steht das Wartungsfenster jetzt über der Knopfleiste, Speichern, Testen und
Abbrechen sind ganz unten.

## Neu in 1.61.1
- Speicherorte haben ein optionales **Startverzeichnis** (z. B. `share` bei einer Synology per SFTP). Auswahl per **📂 Durchsuchen** direkt im Speicherort, auch vor dem Speichern. „Durchsuchen“ in Aufgaben und der Datei-Browser beginnen dort; bestehende Speicherorte und Aufgaben bleiben unverändert.

## Neu in 1.61.0
- Großes Funktionspaket: Aufgaben-Art „Sicherung mit Versionen“ mit restic (Snapshots, Wiederherstellen), rsync über SSH als Programm, „Ziel prüfen“.
- 🔔 Glocke neben „Aufträge“ (auch in Home Assistant), Benachrichtigungs-Regeln Wenn/Dann/Wohin, Morgen-Zusammenfassung, Bericht seit dem letzten Bericht.
- Live-Grafik wie FreeFileSync, aktuelle Datei und Zeilenzahl im Log, Einblicke (Zeitleiste, Diagramm, Speicherort-Gesundheit, Dateisuche, Ordner-Größen, Bereinigen), Verlaufskurven mit Speicherplatz-Vorhersage, Favoriten, mobile Schnellansicht.
- Startbedingungen, Sperre fürs selbe Ziel, Prioritäten, Selbstheilung, Aufbewahrung nach Staffel, Abschluss-Aktionen, Wartungsfenster, Akkubetrieb, Vorlagen, Filter-Tester, Import aus rsync/Syncthing/Duplicati, Hochlade-Links, Dateivorschau, Sprachsteuerung mit HA Assist, Zusatz-Optionen zum Anhaken.

## Neu in 1.60.8
- Sicherheits-Update für das Docker-Image: Alpine-Pakete (openssl, busybox) werden beim Bauen aktualisiert. Damit verschwinden die 17 Trivy-Meldungen unter GitHub → Security.

## Neu in 1.60.7
- Sicherheits-Update: Schutz gegen Clickjacking (Einbetten nur noch von MirrorSync selbst, Ausnahmen z. B. für Home Assistant einstellbar), keine Weiterleitung auf fremde Seiten nach der Anmeldung, Freigabelinks halten das Download-Limit auch bei gleichzeitigen Abrufen ein, MCP fragt vor löschenden Aktionen nach.

## Neu in 1.60.6
- Komponenten aktualisiert (paho-mqtt 2.2.0, Python 3.15.2, Android-Build), Dependabot prüft jede Nacht um 3 Uhr auf neue Versionen.

## Neu in 1.60.5
- Umgebungen komplett offline bearbeiten: Bearbeiten-Fenster im Vordergrund, komplette Offline-Kopie je Bereich (Dashboard, Aufgaben, Speicherorte, Zeitpläne, Benachrichtigungen, Einstellungen, Benutzer, Logs), einstellbarer Abgleich-Takt und Konfliktregel mit beiden Fassungen nebeneinander.

## Neu in 1.60.4
- Update-Entität in Home Assistant zeigt wieder die Versionen, Knopf „Kein Update verfügbar“ / „Jetzt aktualisieren“, automatische Updates an wählbaren Wochentagen.

## Neu in 1.60.3
- Home Assistant per MQTT steuern: Update-Entität mit Suchen und Installieren, Prüflauf, Wiederherstellungs-Test, Pausieren, Löschwarnung freigeben, Gruppen, Neustart, Sicherung, Bandbreiten-Limit; neue Sensoren für Tempo, Restzeit, freien Speicher und Umgebungen.

## Neu in 1.60.2
- Kennwortrichtlinie (Länge, Groß-/Kleinbuchstaben, Zahlen, Sonderzeichen), Standard-Umgebung nach der Anmeldung, Versionsfenster in Umgebungen kommt nicht mehr bei jedem Klick.

## Neu in 1.60.1
- Windows: Neu starten klappt wieder, Netzwerk und Port gelten ohne Neustart, „Erreichbar unter“ zeigt die IP-Adressen des PCs.

## Neu in 1.60.0
- **Windows-Version** in zwei Varianten, siehe [Windows](#windows-seit-1600): **Installer**
  `MirrorSync-<Version>-windows-installer.exe` (eine einzige Datei, installiert für alle Benutzer nach
  `C:\Program Files\MirrorSync`, Startmenü, optional Desktop-Symbol und Autostart, Deinstallation unter
  Windows-Einstellungen → Apps, Daten für den ganzen PC unter `C:\ProgramData\MirrorSync`) oder **portabel**
  `MirrorSync-<Version>-windows-portable.zip` (Ordner entpacken, Daten im Unterordner `data`).
- **Umgebungen** (Seitenleiste → Umgebungen oder Einstellungen → Umgebungen): diese Instanz wird zur Zentrale für
  weitere MirrorSync-Installationen (Docker oder Windows). In der anderen Instanz einen API-Key mit der Option „Eine
  Zentrale darf mit diesem Key die Weboberfläche bedienen“ anlegen, in der Zentrale Name, Adresse und Key eintragen.
  Umschalten in der Seitenleiste. Ist eine Umgebung nicht erreichbar, zeigt die Zentrale die zuletzt geladenen Seiten
  und merkt Änderungen vor; sie werden beim nächsten Kontakt automatisch übertragen. Rechte `envs.view`, `envs.manage`.
- **Beim Programmstart** (Einstellungen → Updates): Aufgaben sofort starten, erst nach Updates suchen oder erst Updates
  installieren; die Zeitpläne starten danach.
- API/MCP: `list_environments`, `get_environment`, `create_environment`, `update_environment`, `delete_environment`,
  `sync_environment`, `discard_environment_changes`, `retry_environment_changes`, `call_environment`,
  `get_startup_check`, `update_startup_check`, `get_windows_settings`, `update_windows_settings`.
- Die Release-Dateien sagen jetzt, wofür sie sind: `MirrorSync-<Version>-docker.zip`, `-android.apk`,
  `-windows-installer.exe`, `-windows-portable.zip`.

## Neu in 1.59.0
- **Mehrere Ziele**: ＋ Ziel hinzufügen mit Durchsuchen, pro Ziel an/aus, „Quellordner selbst mitkopieren“, eigene Filter,
  ⧉ Kopieren, Reihenfolge per Ziehen, nacheinander oder gleichzeitig. Status je Ziel in der Übersicht, **↻ Nur
  fehlgeschlagene Ziele** neu starten.
- **🗂 Aufgaben-Gruppen** mit gemeinsamem Start (nacheinander/gleichzeitig, Testlauf, eigener Zeitplan). Recht `jobs.groups`.
- **Wiederherstellungs-Test planbar**: täglich bis jährlich mit Uhrzeit und Wochentag, zufällig oder ein bestimmter Ordner,
  Benachrichtigung nie/bei Fehler/bei Warnung/immer.
- **📆 Wochenansicht** der Zeitpläne mit Ziehen zum Verschieben, **Lösch-Vorschau beim Speichern**, **Einrichtungs-Assistent**.
- **Start-Webhooks** (Einstellungen → Webhooks) und **Telegram-/Discord-Bot** (Einstellungen → Bot). Rechte
  `system.webhooks`, `system.bot`.
- **📈 Speicherverlauf** je Ziel, **automatische Sicherung nach jeder Änderung** und Kopie auf ein Ziel.
- API/MCP: `list_job_groups`, `create_job_group`, `update_job_group`, `delete_job_group`, `run_job_group`, `stop_job_group`,
  `run_job_targets`, `preview_deletions`, `get_storage_history`, `measure_storage`, `list_webhooks`, `create_webhook`,
  `update_webhook`, `delete_webhook`, `get_bot`, `update_bot`.

## Neu in 1.58.0
- **Live-Log**: neue Zeilen kommen ohne Neuladen dazu. **Auto-Refresh** abschalten, damit das Log beim Hochscrollen
  nicht wegspringt; **⬇ Nach unten springen** zeigt die Zahl neuer Zeilen und schaltet Auto-Refresh wieder ein. Suche
  mit Hervorhebung („nur Treffer“), Auswahl nur Fehler / nur Warnungen, Fehler rot, Warnungen gelb, Zeilenumbruch
  umschaltbar, **↓ .txt** lädt das ganze Log (auch während des Laufs) oder die angezeigten Zeilen.
- **Umbenennungen erkennen** (Aufgabe → Verhalten → Optionen): rclone `--track-renames`, per Prüfsumme oder per Größe
  und Änderungszeit. **Größenfilter** (Reiter Filter): Dateien unter/über einer Größe auslassen.
- **Eine Quelle, mehrere Ziele**: unter Ziel bis zu 10 weitere Ziele, die im selben Lauf nacheinander gespiegelt werden.
- **Tags** mit Filter in der Übersicht, **Notiz** pro Aufgabe, **Priorität** für die **Warteschlange**
  (Einstellungen → Allgemein → Läufe und Kalender: höchstens N Läufe gleichzeitig).
- **Wartungsmodus** (Übersicht → 🛠 Wartung oder Einstellungen → Wartungsmodus): alle automatischen Starts anhalten,
  für eine Dauer, bis zu einem Datum oder bis zum Beenden. Recht `system.maintenance`.
- **FreeFileSync-Import** (Übersicht → 📥 Import): `.ffs_batch`/`.ffs_gui` einlesen, Pfade ersetzen, Aufgaben anlegen.
- **Läufe vergleichen** (Verlauf → zwei Läufe ankreuzen), **Laufbericht als PDF**, **♊ Doppelte Dateien** finden.
- **Dateimanager**: 🖼 Vorschaubilder mit Bildansicht, 🔗 **Freigabelinks** mit Ablauf, Passwort und Download-Limit
  (Recht `files.share`).
- **MQTT für Home Assistant** (Einstellungen → MQTT): Status und Fortschritt live, MQTT-Discovery, optional Befehle.
- **Kalender (iCal)**: Zeitpläne → 📅 Kalender (.ics) oder persönliches Abo unter Mein Konto.
- API/MCP: `get_run_log_tail`, `compare_runs`, `get_run_report`, `find_duplicates`, `get_duplicates`, `import_ffs`,
  `get_maintenance`, `set_maintenance`, `get_queue`, `list_share_links`, `create_share_link`, `delete_share_link`,
  `get_calendar`, `get_mqtt`, `update_mqtt`, `test_mqtt`, `update_run_settings`.

## Wiederherstellungs-Test, Sicherung nach Bereichen (seit 1.57.0)
- **Wiederherstellungs-Test** (Aufgabe → Prüfen & schützen): nach einem erfolgreichen Lauf ein paar zufällige Dateien
  aus dem Ziel zurückholen und Byte für Byte mit der Quelle vergleichen (nach jedem Lauf, wöchentlich oder monatlich).
  Fehler machen den Lauf zum Fehler. Von Hand: **♻ Wiederherstellung testen** im Log (API/MCP: `restore_test_job`).
- **Sicherung**: Export, automatische Sicherung und Import haben einen Haken pro Bereich. Beim Import **Ersetzen**
  (nur die angehakten Bereiche) oder **Ergänzen** (nur Neues hinzufügen, z. B. für eine zweite Instanz). API/MCP:
  `parts` und `mode`.
- **Speicherort anlegen**: **🔍 Nur testen, nicht speichern** prüft die Verbindung vor dem Speichern (API/MCP:
  `probe_remote`).
- **Updates**: „Jetzt aktualisieren“ wird erst klickbar, wenn „Jetzt prüfen“ eine neue Version gefunden hat.
- **Ruhezeiten** (seit 1.52.0, Einstellungen → Benachrichtigungen): nachts nur Fehler und Warnungen melden.

## Einstellungen, Mehrfachauswahl und Ketten (seit 1.56.0)
- Leiste der Einstellungen: **Benutzer & Rechte**, **Sicherheit** (Anmeldung und Sicherheit, Zugriff, API), **System**
  (Allgemein, Benachrichtigungen, Sicherung), **Wartung** (Updates, Neustart, Logs), **Monitoring** (Überwachung),
  **Netzwerk** (Bandbreite) und **Persönlich**. Jede Seite hat eine eigene Adresse, z. B. `/settings/updates`.
- **Updates**: oben Status mit „Jetzt prüfen“ und „Jetzt aktualisieren“, darunter Suche, automatisches Update,
  Container-Infos, Verlauf und alte Images.
- **▶ Nur diese**: startet eine Aufgabe ohne ihre Folgeaufgaben (API: `only_this`).
- **☑ Auswahl** in den Übersichten von Aufgaben und Speicherorten: mehrere markieren und gemeinsam starten, testen,
  pausieren, duplizieren, löschen usw. (API/MCP: `bulk_jobs`, `bulk_remotes`).
- **Audit-Log** mit einer Zeile pro Eintrag, Details per Klick.
- Die Vorlage-Rollen Operator und Nur lesen lassen sich löschen und unter „Gelöschte Vorlagen“ wiederherstellen.

## Übersichtliche Einstellungen (seit 1.55.0)
- **Einstellungen** haben links eine Leiste mit Gruppen statt einer langen Tab-Reihe: **Benutzer & Rechte** (Benutzer,
  Rollen, Gruppen), **Sicherheit** (Zugriff, API), **System** (Allgemein, Benachrichtigungen, Sicherung) und
  **Persönlich** (Mein Konto, Hilfe). Es erscheinen nur Seiten, für die man das Recht hat. Am Handy stehen die Seiten
  als Knöpfe zum Wischen über dem Inhalt.
- **Suchfeld** über der Leiste: springt direkt zur passenden Einstellung (z. B. „2FA“, „Bandbreite“, „Passkeys“),
  öffnet den Bereich und hebt ihn kurz hervor. `/` springt ins Suchfeld, Pfeiltasten und Enter wählen. Findet sie
  nichts, geht es mit einem Klick in die Hilfe.
- **Allgemein** war in 1.55.0 in Bereiche zum Aufklappen aufgeteilt; seit 1.56.0 sind daraus eigene Seiten unter
  Sicherheit, Wartung, Monitoring und Netzwerk geworden.
- **Aufgabe bearbeiten** mit Reitern: Grundlagen, Filter, Verhalten, Prüfen & schützen, Benachrichtigungen, Erweitert.
  Abzeichen zeigen, wo etwas eingestellt ist („3 Regeln“, „2 aktiv“), „Alle anzeigen“ zeigt alles untereinander.
  Oben steht immer eine Zusammenfassung (Quelle → Ziel, Start, Papierkorb, Prüflauf, Löschwarnung …). Die Leiste mit
  **Speichern** bleibt unten stehen; **Speichern und testen** startet danach gleich einen Testlauf.
- **Speicherort bearbeiten**: alles änderbar, aufgeteilt in Verbindung, Anmeldedaten, Erweiterte Optionen (mit Suche
  und „nur gesetzte anzeigen“) und Sichtbar für. Der **Name lässt sich ändern**, Aufgaben und darauf aufbauende
  Speicherorte werden mit umgestellt. Geleerte Felder werden entfernt, ein gespeichertes Passwort lässt sich
  entfernen. Unter **Alle Einträge (rclone.conf)** stehen alle gespeicherten Einträge als Text zum Bearbeiten
  (Passwörter als `••••••`). **Speichern und Verbindung testen** prüft gleich danach.
- **Meldungen** oben auf der Seite (z. B. „Aufgabe entfernt.“) lassen sich mit **×** wegklicken.
- API/MCP: `GET /api/v1/settings/search?q=…` bzw. `find_setting` findet eine Einstellung mit Link;
  `update_remote` kann mit `new_name` umbenennen, mit `clear` Optionen entfernen und mit `raw` alle Einträge setzen,
  `get_remote` liefert `raw`.

## Hilfe (seit 1.54.0)
Unter **Einstellungen → ❓ Hilfe** (und über den Knopf **❓ Hilfe** in jeder Aufgabe) erklärt MirrorSync alles, was
man einstellen kann: Aufgaben (Art, Quelle und Ziel, Start, Zeitfenster, Optionen, Prüfen und schützen,
Verschlüsselung, Skripte), Speicherorte, Dateimanager, Dashboard, Benachrichtigungen, Allgemein, Zugriff, Benutzer,
Rollen und Gruppen, Mein Konto und Sicherung. Das Suchfeld findet alle Einträge mit den eingegebenen Wörtern und
hebt sie hervor, z. B. `/help?q=löschwarnung`. Aus einer Einstellungsseite springt der Tab direkt zum passenden
Abschnitt. Dazu Schritt-für-Schritt-Anleitungen für API, MCP (Claude, n8n …), Uptime Kuma, Home Assistant und
Prometheus; die Beispiele enthalten schon die eigene Adresse und lassen sich kopieren. API/MCP: `GET /api/v1/help`
bzw. `get_help` mit `q` und `section`.

### Uptime Kuma einrichten
1. Unter Einstellungen → Rollen eine Rolle „Überwachung“ mit nur dem Recht `system.monitor` anlegen, unter
   Einstellungen → API einen Key mit dieser Rolle.
2. In Uptime Kuma **Neuen Monitor hinzufügen**, Typ **HTTP(s)**, URL `https://sync.example.de/health/jobs` (eine
   Aufgabe: `/health/jobs/<Name>`), Intervall z. B. 300 Sekunden.
3. Unter **Header** eintragen: `{"Authorization": "Bearer msk_…"}` (oder die URL mit `?key=msk_…` verwenden).
4. Speichern. Bei Fehlern, Überfälligkeit oder Löschwarnung antwortet MirrorSync mit 503 und Uptime Kuma meldet „Down“.
   Mit Typ **HTTP(s) - Keyword**, URL `…/health/jobs?format=text` und Keyword `OK:` wird zusätzlich der Inhalt geprüft.

### Home Assistant einrichten
In `configuration.yaml` eintragen und Home Assistant neu starten. `always200=1` sorgt dafür, dass die Antwort auch bei
Problemen gelesen wird; der Binärsensor wird dann „Problem“.
```yaml
rest:
  - resource: "https://sync.example.de/health/jobs?always200=1"
    headers:
      Authorization: "Bearer msk_…"
    scan_interval: 300
    sensor:
      - name: "MirrorSync"
        value_template: "{{ value_json.summary }}"
    binary_sensor:
      - name: "MirrorSync Problem"
        device_class: problem
        value_template: "{{ not value_json.ok }}"
```
Eine Aufgabe aus Home Assistant starten: `rest_command` mit `url: "https://sync.example.de/api/v1/jobs/<id>/run"`,
`method: post` und demselben Header.

### n8n als MCP-Client
Im **AI Agent** den Node **MCP Client Tool** hinzufügen: Endpoint `https://sync.example.de/mcp`, Server Transport
**HTTP Streamable**, Authentication **Bearer Auth** mit einem API-Key oder **MCP OAuth2**.

## Ziel verschlüsseln (seit 1.53.0)
In der Aufgabe unter **🔒 Ziel verschlüsseln** den Haken setzen, ein Passwort (mind. 8 Zeichen) zweimal eingeben und
bestätigen, dass es sicher aufbewahrt ist. MirrorSync legt dann selbst einen verschlüsselten Speicherort
`msenc_<Aufgabe>` (rclone crypt) über das Ziel. Darin liegen die Dateien im Ordner `data`, der Papierkorb in
`data.versions`; im Ziel selbst sieht man nur verschlüsselte Namen und Inhalte. Dateinamen: verschlüsseln (Standard), nur verschleiern oder lesbar lassen; Ordnernamen
optional; zusätzlich ein zweites Passwort (Salt) möglich.

**Ohne Passwort sind die Daten verloren.** Passwort und Art der Namen lassen sich nach dem Einrichten nicht mehr ändern.
Papierkorb, Wiederherstellen, Vorschau und Platzbedarf funktionieren entschlüsselt. Der Prüflauf nutzt
`rclone cryptcheck`, wenn der Speicher Prüfsummen kann. Unverschlüsselte Dateien, die vorher schon im Ziel lagen,
bleiben liegen. Ausschalten behält den Speicherort `msenc_…` (sichtbar unter Speicherorte), der nächste Lauf spiegelt
dann wieder unverschlüsselt. Nicht zusammen mit dem Zwei-Wege-Sync. Recht `jobs.encrypt`. API/MCP: Felder `encrypt`,
`encrypt_password`, `encrypt_password_confirm`, `encrypt_ack`, `encrypt_names`, `encrypt_dirnames`,
`encrypt_password2`.

Entschlüsselt lesen geht auch ohne MirrorSync: in rclone ein crypt-Remote mit demselben Passwort (und Salt) und
denselben Namenseinstellungen auf das Ziel anlegen, die Dateien liegen dann unter `<remote>:data`.

## Papierkorb und Wiederherstellen (seit 1.52.0)
Mit eingeschalteter Versionierung landen gelöschte und überschriebene Dateien in `<ziel>.versions/<datum>`. Im Log
der Aufgabe führt **🗑 Papierkorb** zur Suche nach Name oder Pfad, optional nur in einem Stand. Dateien lassen sich
herunterladen oder mit einem Klick in die **Quelle** (empfohlen, der nächste Lauf spiegelt sie wieder) oder ins Ziel
zurückholen. Recht `jobs.restore`. API/MCP: `list_versions`, `restore_versions`,
`download_version`.

## Skripte, Snapshot und Wake-on-LAN (seit 1.52.0)
Nur mit dem Recht **`jobs.scripts`** („Skripte vor/nach dem Lauf, Snapshots und Wake-on-LAN einrichten“, hat zunächst nur der Admin).
- **Skripte vor und nach dem Lauf**: Shell-Befehle im Container oder per SSH auf einem SFTP-Speicherort (dessen Host,
  Benutzer, Passwort bzw. Schlüssel werden verwendet). Variablen `MS_JOB_NAME`, `MS_SOURCE`, `MS_DEST`, `MS_RUN_ID`,
  nach dem Lauf `MS_STATUS`. Schlägt das Skript davor fehl: Lauf abbrechen oder trotzdem spiegeln.
- **Snapshot am Ziel** nach jedem erfolgreichen Lauf: ZFS (`zfs snapshot`), Btrfs (`btrfs subvolume snapshot -r`,
  Ordner außerhalb des Ziels) oder eigener Befehl, optional mit `sudo -n` und „nur die letzten N behalten“.
- **Wake-on-LAN**: MirrorSync prüft vor dem Lauf, ob das Ziel erreichbar ist, schickt sonst ein Magic Packet und
  wartet. Danach kann es den Server per SSH wieder schlafen legen (z. B. `systemctl suspend`), aber nur, wenn es ihn
  selbst geweckt hat und keine andere Aufgabe ihn noch braucht. Im Bridge-Netz die Broadcast-Adresse des LANs eintragen.

## Überwachung: Health-Check, Prometheus und Statistik (seit 1.52.0)
- **`/health/jobs`** liefert HTTP 200, wenn alles in Ordnung ist, sonst 503 (Fehler, überfällig, Löschwarnung,
  Abweichung beim Prüflauf), z. B. `{"status": "ok", "summary": "3 Aufgaben ok, letzter Sync vor 5 Minuten", …}`.
  Eine Aufgabe: `/health/jobs/<ID oder Name>`; als Text: `?format=text`. Für Uptime Kuma (HTTP-Monitor oder Keyword)
  und Home Assistant (RESTful-Sensor).
- **`/metrics`** im Prometheus-Format: Läufe, übertragene Bytes, Dauer, Status, Alter des letzten Laufs, Prüfläufe,
  Datenvolumen. Für Grafana.
- Zugriff mit einem API-Key mit dem Recht `system.monitor` (oder `jobs.view`) (`Authorization: Bearer msk_…` oder `?key=msk_…`) oder unter
  **Einstellungen → Monitoring → Überwachung** ohne Anmeldung freigeben. `/health` (nur „läuft“) bleibt wie bisher.
- **Statistik** (Seitenleiste): übertragene Daten, Läufe, Fehler und Laufzeit pro Monat und Aufgabe. Optional ein
  **Datenvolumen-Limit** pro Monat mit Warnung ab X % und Anhalten automatischer Läufe.
- **Platzbedarf** (im Log der Aufgabe): größte Ordner und Dateien in Quelle oder Ziel zum Durchklicken, dazu die am
  häufigsten übertragenen Ordner laut Logs.

## Wochenbericht, Ruhezeiten, Probe an alle Kanäle (seit 1.52.0)
Unter **Einstellungen → Benachrichtigungen**: **Ruhezeit** (z. B. 22:00–07:00, nur Fehler oder gar nichts melden),
**Wochenbericht** (Tage, Uhrzeit, Zeitraum, Kanäle; „Bericht jetzt senden“) und **Probe an alle Kanäle**. Neue
Ereignisse mit eigenen Texten: Löschwarnung, Speicher knapp, Datenvolumen, Wochenbericht; in Lauf-Meldungen steht
das Prüfergebnis (`{pruefung}`, `{pruefung_block}`).

## Als App installieren, Versionshinweise (seit 1.52.0)
Die Weboberfläche lässt sich im Browser **als App installieren** (Chrome/Edge: „App installieren“, Android: „Zum
Startbildschirm hinzufügen“, iOS: „Zum Home-Bildschirm“), ohne die Android-App. Die **Versionsnummer** unten links
öffnet alle Versionshinweise; nach einem Update zeigt MirrorSync beim ersten Anmelden einmal, was neu ist.

## Diagramme im Dashboard (seit 1.51.0)
Zusätzlich zu Zahl, Liste, Balken und Statusampel gibt es diese Darstellungen. Im Editor sind nur die wählbar, die zur
Datenquelle passen:

| Darstellung | Datenquellen | Zeigt |
|---|---|---|
| Tortendiagramm | Aufgaben, Läufe, Anmeldungen, Audit-Log, Speicherplatz | Anteile nach Status (bzw. Bereich), beim Speicherplatz belegt/frei je Laufwerk |
| Liniendiagramm | Läufe, Anmeldungen, Audit-Log | Verlauf pro Tag (bei 24 Stunden pro Stunde). Bei Läufen wählbarer **Messwert**: Anzahl, übertragene Datenmenge, Laufdauer (Durchschnitt), kopierte/gelöschte Dateien, Fehler. Sind 2–8 Aufgaben gewählt, je Aufgabe eine Linie. |
| Gestapelte Balken pro Tag | Läufe, Anmeldungen, Audit-Log | je Tag ein Balken, aufgeteilt nach OK, gestoppt, Fehler (bzw. Bereich) |
| Tacho | Läufe, Anmeldungen, Aufgaben, Speicherplatz | Erfolgsquote, Anteil Aufgaben ohne Fehler, belegter Platz in Prozent (grün/gelb/rot) |
| Kalender-Heatmap | Läufe, Anmeldungen, Audit-Log | ein Feld pro Tag wie bei GitHub: grün = alles OK, gelb = gestoppt, rot = Fehler, kräftiger = mehr Läufe |
| Zahl mit Verlauf | Läufe, Anmeldungen, Audit-Log | Zahl mit kleiner Verlaufslinie dahinter, z. B. „Läufe heute: 12“ |
| Zeitleiste | Läufe | je Aufgabe eine Zeile mit allen Läufen und ihrer Dauer; Läufe, die sich mit anderen Aufgaben überschneiden, sind rot umrandet und werden gezählt |

Neue Zeiträume: 90 und 365 Tage. Ohne Zeitraum zeigen die Diagramme die letzten 30 Tage (Heatmap 90 Tage, Zeitleiste
24 Stunden). Fertige Vorlagen: „Läufe heute“, „Erfolgsquote (30 Tage)“, „Übertragene Datenmenge pro Tag“,
„Laufdauer pro Tag“, „Läufe pro Tag“, „Läufe nach Status“, „Läufe im Kalender“, „Zeitleiste der Läufe“ und ein Tacho
für den Speicherplatz.

Die übertragene Datenmenge wird bei jedem Lauf gespeichert (Spalte „Übertragen“ in der Liste der Läufe). Für
ältere Läufe liest MirrorSync sie aus dem vorhandenen Log.

## Dashboard-Baukasten und Tabs (seit 1.51.0)
Jede Kachel besteht aus drei Bausteinen, ähnlich wie die selbst zusammengestellten Benachrichtigungen:

- **Datenquelle:** Überblick, laufende Aufträge, Aufgaben, Läufe, nächste Starts, Anmeldungen, Änderungen
  (Audit-Log), Speicherplatz (/config, /logs, Größe der Logs) oder System.
- **Darstellung:** Zahl, Liste, Balken oder Statusampel. Angeboten wird nur, was zur Datenquelle passt.
- **Filter:** je nach Quelle bestimmte Aufgaben, Status, Testläufe ja/nein, Ergebnis der Anmeldung, Bereich im
  Audit-Log, Zeitraum (24 Stunden, 7 oder 30 Tage) und Anzahl der Einträge.

Unter **Anpassen** öffnet ✎ den Editor mit Live-Vorschau, „+ Eigene Kachel“ baut eine neue, „+ Vorlage hinzufügen“
nimmt eine fertige (z. B. „Fehler der letzten 7 Tage“, „Statusampel der Aufgaben“, „Speicherplatz“). Auch die
Standardkacheln sind nur Vorlagen und lassen sich so umbauen, z. B. „Aufgaben mit Fehler“ als Statusampel.

**Tabs:** Über den Kacheln stehen Tabs wie im Browser, jeder mit eigenen Kacheln. Unter „Anpassen“ den Tab umbenennen,
mit ← → verschieben, „+ Neuer Tab“ oder „Tab löschen“. Der zuletzt geöffnete Tab wird gemerkt.

Rechte: jede Datenquelle braucht ihr Recht (`jobs.view`, `users.view` für Anmeldungen, `system.audit` für das
Audit-Log, `system.settings` für Speicherplatz). API/MCP: `get_dashboard` (Tabs, Kacheln, Inhalte, Bausteine) und
`update_dashboard` (`tabs` oder `tab` + `tiles`, `reset`).

## Dashboard (seit 1.51.0)
Ganz oben in der Seitenleiste: **Dashboard** mit Kacheln, die sich alle 5 Sekunden selbst aktualisieren:

| Kachel | Inhalt | Recht |
|---|---|---|
| Laufende Aufträge | Aufgaben, die gerade laufen, mit Fortschritt | `jobs.view` |
| Überblick | Aufgaben, eingeschaltet, laufen, pausiert, mit Fehler, Speicherorte | `jobs.view` |
| Aufgaben mit Fehler | Aufgaben, deren letzter Lauf fehlgeschlagen ist | `jobs.view` |
| Letzte Läufe | die letzten 10 Läufe aller Aufgaben | `jobs.view` |
| Nächste Starts | die nächsten 10 geplanten Starts | `jobs.view` |
| Letzte Anmeldungen | die letzten 10 Anmeldungen und Fehlversuche | `users.view` |
| Letzte Änderungen | die letzten 10 Einträge im Audit-Log | `system.audit` |
| System | Version, verfügbares Update, läuft seit, letzter Neustart | – |

Mit **Anpassen** wählt jeder Benutzer selbst, welche Kacheln er sieht und in welcher Reihenfolge (ziehen oder ↑ ↓).
Jede Kachel lässt sich an der Ecke unten rechts frei größer und kleiner ziehen, in Breite (1–12 Spalten) und
Höhe (1–24 Zeilen). Kleinere Kacheln rücken automatisch in freie Lücken: zwei halb so hohe Kacheln stehen so
untereinander neben einer großen. Passt der Inhalt nicht hinein, lässt er sich in der Kachel scrollen. Auf dem Handy
stehen alle Kacheln untereinander. „Standard wiederherstellen“ setzt alles zurück. Kacheln, für die das Recht fehlt,
erscheinen nicht. Das Layout gilt pro Benutzer (und pro API-Key). API/MCP: `get_dashboard`, `update_dashboard`
(`tiles` mit `id`, `w`, `h`; `reset`).

## Neustart und alte Images (seit 1.51.0)
Unter **Einstellungen → Wartung → Neustart** lässt sich der Container von MirrorSync neu starten: von Hand mit
„Jetzt neu starten“ oder nach Zeitplan (Uhrzeit und Wochentage). Laufen gerade Aufgaben, lehnt der Knopf ab, außer du
setzt „auch wenn Aufgaben laufen“ (dann werden sie abgebrochen). Der Zeitplan wartet, bis keine Aufgabe mehr läuft.

So funktioniert der Neustart:
- **Mit Docker-Socket** (siehe Selbst-Update): MirrorSync bittet Docker, den eigenen Container neu zu starten. Das
  klappt unabhängig von der Neustart-Regel.
- **Ohne Socket**: MirrorSync beendet sich selbst und Docker startet den Container über die Neustart-Regel wieder.
  Dafür muss in der Compose-Datei `restart: unless-stopped` (oder `always`) stehen. Fehlt sie, **bleibt MirrorSync
  aus**, bis du es von Hand startest. `restart: unless-stopped` ist auch sonst sinnvoll: ohne sie startet MirrorSync
  nach einem Neustart des Hosts oder einem Absturz nicht von selbst.

Im Audit-Log stehen „Neustart ausgelöst“ (wer, wie) und „Neustart abgeschlossen“. Recht: `system.restart`.

**Alte Images:** Beim Selbst-Update löscht MirrorSync nach einem erfolgreichen Update das alte Image (abschaltbar mit
„Altes Image nach dem Update löschen“). Unter „Selbst aktualisieren“ listet MirrorSync außerdem alte MirrorSync-Images
auf, die kein Container mehr verwendet, und entfernt sie mit „Alte Images entfernen“. Andere Images fasst MirrorSync
nicht an (erkannt am Label `org.opencontainers.image.title=MirrorSync`). Recht: `system.update`.

> **Sicherheit:** Der Docker-Socket gibt volle Kontrolle über alle Container auf dem Host. Binde ihn nur ein, wenn du
> Selbst-Update, Neustart über Docker oder das Aufräumen alter Images brauchst, und gib die Rechte `system.update` und
> `system.restart` nur Admins. Ohne Socket funktioniert der Neustart trotzdem (über die Neustart-Regel), Selbst-Update
> und Aufräumen dann nicht.

API/MCP: `get_restart`, `restart_container` (`force`), `update_restart_settings` (`restart_auto`, `restart_time`,
`restart_days`), `list_old_images`, `prune_images`, `selfupdate_prune` bei `update_update_settings`.

## Zeitfenster (seit 1.51.0)
In jeder Aufgabe unter **Zeitfenster**: „Nur in einem Zeitfenster laufen lassen“, Beginn, Ende und Wochentage, z. B.
Mo–Fr 22:00 bis 06:00.

- Starts per Zeitplan, Live und Kette passieren nur im Fenster. Fällt ein Start in die Zeit außerhalb, merkt sich
  MirrorSync das und startet die Aufgabe, sobald das Fenster aufgeht („wartet auf Zeitfenster“ in der Übersicht).
  Live-Runden außerhalb entfallen einfach.
- Geht das Fenster über Mitternacht, zählt der Wochentag des Beginns. Gleicher Beginn und gleiches Ende = 24 Stunden.
- **Am Fensterende**, wenn die Aufgabe noch läuft, wählbar:
  - *Bis zum Ende durchlaufen lassen*
  - *Anhalten und im nächsten Fenster weitermachen:* rclone wird sauber beendet, im nächsten Fenster startet die
    Aufgabe von selbst wieder, schon Kopiertes wird übersprungen.
  - *Anhalten, erst der nächste reguläre Start läuft wieder*
  Im Verlauf steht dann „🕘 Zeitfenster zu Ende“. Dafür gibt es keine Benachrichtigung und keine Folgeaufgaben.
- Von Hand gestartete Läufe außerhalb des Fensters laufen immer durch.
- API/MCP: Feld `window` bei `create_job`/`update_job`: `{"start": "22:00", "end": "06:00", "days": [0,1,2,3,4],
  "mode": "resume"}` (0 = Montag, `mode`: `finish`, `resume`, `stop`), `null` schaltet es ab. `window_wait` zeigt, ob
  die Aufgabe gerade auf das Fenster wartet.

## Duplizieren, Protokoll wechseln, Spiegeln ohne Löschen (seit 1.51.0)
- **Aufgabe duplizieren:** „⧉“ in der Übersicht oder „⧉ Duplizieren“ in der Aufgabe. Die Kopie heißt „Name (Kopie)“,
  übernimmt alle Einstellungen ohne Verlauf und ist **ausgeschaltet**, damit sie nicht doppelt läuft. Recht
  „Aufgaben anlegen“.
- **Speicherort duplizieren:** „⧉ Duplizieren“ unter Speicherorte, neuen Namen eingeben. Passwort, Anmeldung (Token)
  und „Sichtbar für“ werden mitkopiert. Recht „Speicherorte anlegen“.
- **Protokoll nachträglich ändern:** Beim Bearbeiten lässt sich der Typ umstellen (z. B. SMB → SFTP). Es kommt eine
  Warnung, alle Felder werden neu abgefragt (Server und Benutzer bleiben vorausgefüllt), das Passwort muss neu
  eingegeben werden. Der Name bleibt, Aufgaben behalten also ihren Speicherort. Schlägt die Einrichtung fehl, bleibt
  der alte Stand erhalten.
- **Spiegeln ohne Löschen:** Option „Im Ziel nichts löschen“ unter Optionen. Dann läuft `rclone copy` statt
  `rclone sync`: Neues und Geändertes wird kopiert, was in der Quelle gelöscht wurde, bleibt im Ziel. Die Vorschau
  zeigt dann auch keine Löschungen. Gilt nur für Spiegeln, nicht für Zwei-Wege.
- Außerdem: Die Knöpfe einer Zeile sind gleich hoch, der Pfeil zum Einklappen der Seitenleiste sitzt mittig am
  Rand, und offene Fenster (z. B. Details im Audit-Log) sind modal: Die Seite dahinter scrollt nicht mit.
- API/MCP: `duplicate_job` (`POST /api/v1/jobs/{id}/duplicate`, optional `name`), `duplicate_remote`
  (`POST /api/v1/remotes/{name}/duplicate` mit `new_name`), `update_remote` mit `type`, Feld `no_delete` bei
  Aufgaben und in der Vorschau.

## Änderungen erkennen und Tempo (seit 1.50.0)
Unter **Optionen** jeder Aufgabe:

- **Änderung erkennen an:** woran MirrorSync merkt, dass eine Datei neu übertragen werden muss.
  - *Größe und Änderungszeit* (Standard): schnell und für die meisten Fälle richtig.
  - *Nur Größe:* am schnellsten, übersieht aber Änderungen bei gleicher Größe.
  - *Prüfsumme:* vergleicht den Inhalt, am sichersten, liest dafür jede Datei. Haben beide Seiten keine
    gemeinsame Prüfsumme, gilt Größe und Änderungszeit.
  - *Größe und Änderungszeit mit Toleranz:* Zeiten dürfen um die angegebenen Sekunden abweichen (2 für FAT/exFAT
    und manche SMB-Freigaben, 3600 gegen Kopien nach der Zeitumstellung).
  Die Vorschau der Ordnerstruktur rechnet mit derselben Einstellung. Die frühere Option „Vergleich per Prüfsumme“
  wird übernommen.
- **Tempo:** wie viele Dateien gleichzeitig übertragen und geprüft werden. *Schonend* 2, *Normal* 4
  (rclone-Standard), *Schnell* 8 mit schnellem Auflisten (`--fast-list`), *Sehr schnell* 16. Mehr parallel hilft
  vor allem bei vielen kleinen Dateien und bei Clouds. Eigene `--transfers`/`--checkers` unter „Zusätzliche
  rclone-Optionen“ haben Vorrang.
- Das Tempo des Dateimanagers steht unter **Einstellungen → Allgemein → Dateimanager**.
- Eine eigene Index-Datenbank gibt es bewusst nicht: Sie würde nur den Vergleich beschleunigen, nicht die Kopie, und
  eine veraltete Datenbank könnte Änderungen übersehen.
- API/MCP: Felder `compare` (`standard`, `size`, `checksum`, `tolerant`), `compare_window` (Sekunden) und `speed`
  (`gentle`, `normal`, `fast`, `max`) bei `create_job`/`update_job`; `compare` auch bei `preview_job`.
  Dateimanager: `update_files_settings` (`PATCH /api/v1/settings/files`, Recht „Einstellungen“).

## Ausschlüsse
Ein Eintrag pro Zeile, relativ zur Quelle:

| Eintrag | schließt aus |
|---|---|
| `/Temp/` | Ordner `Temp` direkt in der Quelle |
| `Temp/` | jeden Ordner namens `Temp`, egal wie tief |
| `/Projekte/alt/bericht.docx` | genau diese Datei |
| `*.tmp` | alle `.tmp`-Dateien |
| `**/node_modules/**` | alle `node_modules`-Ordner |

Volle Pfade (z. B. `/data/daten/Temp/`) werden automatisch umgerechnet. Ausgeschlossenes bleibt
im Ziel standardmäßig liegen; mit „Ausgeschlossenes auch im Ziel löschen" wird es dort entfernt.

## Anmeldungen, Sperren und Länder
- **Einstellungen → Benutzer** zeigt pro Konto die letzte Anmeldung mit IP und Land, den Status (aktiv,
  deaktiviert, gesperrt bis …) und Fehlversuche. „Anmeldeverlauf“ listet die letzten 1000 Versuche.
- **Konto bearbeiten:** Aktiv oder Deaktiviert, dazu optional ein Sperrzeitraum mit „gesperrt ab“ und
  „wieder aktiv ab“ (z. B. Urlaub eines Mitarbeiters). Das Konto wird zur Uhrzeit automatisch gesperrt bzw. wieder frei.
- **Einstellungen → Sicherheit → Anmeldung und Sicherheit:** nach wie vielen Fehlversuchen ein Konto gesperrt
  wird, für wie lange (0 = bis ein Admin es freigibt) und ob du benachrichtigt wirst. Zusätzlich bremst MirrorSync
  pro IP-Adresse für 5 Minuten.
- **Land:** Der Container lädt die freie Länder-Datenbank von DB-IP (ca. 8 MB) nach `config/geoip/` und erneuert
  sie entweder **nach Intervall** (täglich, wöchentlich, alle 2 Wochen, monatlich = Standard, alle 2 oder 3 Monate)
  oder **nach Zeitplan** mit Uhrzeit und einem oder mehreren Wochentagen (seit 1.32.0, z. B. Mo und Do um 04:30;
  dann wird zur gewählten Zeit immer neu geladen; DB-IP erscheint monatlich). Dafür braucht er Internetzugang zu `download.db-ip.com`. Abgefragt wird nur lokal. Alternativ eine eigene
  `GeoLite2-Country.mmdb` dorthin legen, oder `GEOIP=off` setzen.
- **Hinter einem Reverse-Proxy** (Nginx Proxy Manager, Traefik …) das Häkchen „Reverse-Proxy“ setzen, sonst
  steht überall die IP des Proxys. Ohne Proxy das Häkchen aus lassen.
- **Benutzernamen** sind bei der Anmeldung unabhängig von Groß-/Kleinschreibung (`Max` = `max`).
- **Fehlversuche melden:** Unter „Anmeldung und Sicherheit“ wählst du „bei jedem Fehlversuch“, „nur bei Sperre“
  oder „nie“, dazu eine Drosselzeit (Standard 15 Minuten). Gesammelte Fehlversuche kommen gebündelt in einer Nachricht.
- **Fehlversuche bestätigen oder löschen:** Unbestätigte zeigt eine rote Zahl bei „Einstellungen“ und „Benutzer“.
  Im Anmeldeverlauf („Unbestätigt“) einzeln oder alle bestätigen bzw. löschen.
- Ausgesperrt? `ADMIN_RESET=true` setzt den Admin aus `WEB_USER` zurück und hebt Sperren auf.

## Zugriff nach IP-Adresse und Land
Unter Einstellungen → Zugriff (Recht „Zugriff nach IP-Adresse und Land verwalten“):

- **Erlaubt-Liste:** Nur diese Adressen/Netze/Hostnamen dürfen zugreifen, z. B. nur das lokale Netz (Knopf „Nur
  lokales Netz erlauben“). Leer = alle.
- **Sperrliste:** einzelne IPs, Netze (`1.2.3.4`, `10.0.0.0/8`, IPv6) oder Hostnamen, dauerhaft oder für 1 Stunde bis 30 Tage.
- **Hostnamen (FQDN, seit 1.32.0)** wie `buero.example.de` oder `facebook.com` gehen in beiden Listen. Bei einer
  Anfrage löst MirrorSync den Namen per DNS auf (IPv4 und IPv6, 5 Minuten Cache, höchstens 3 Sekunden) und prüft,
  ob die Adresse dazu gehört. So lassen sich z. B. DynDNS-Adressen erlauben. Ist ein Name gerade nicht auflösbar,
  gilt der letzte bekannte Stand. Die Seite zeigt zu jedem Namen die aktuell aufgelösten Adressen. Platzhalter
  (`*.example.de`) gehen nicht.
  Im Anmeldeverlauf sperrt „IP sperren“ eine Adresse mit einem Klick.
- **Länder:** „nur diese Länder erlauben“ (z. B. DE) oder „diese Länder sperren“. Das lokale Netz ist immer
  ausgenommen, Adressen mit unbekanntem Land werden nicht gesperrt. Braucht die Länder-Datenbank.
- **Automatisch sperren:** IP nach X Fehlversuchen in Y Minuten für Z Minuten oder dauerhaft sperren, optional mit
  Benachrichtigung. Das lokale Netz kann ausgenommen werden (Standard).
- **Kein Aussperren:** Regeln, die deine aktuelle Adresse treffen würden, werden nicht gespeichert.
- **Notfall:** `IPGUARD_RESET=true` in der Compose-Datei setzen, neu starten, wieder entfernen (löscht alle IP- und
  Länderregeln). `IPGUARD=off` schaltet den Schutz ab. Die Sperrseite selbst nennt diese Möglichkeit nicht (seit 1.32.0).
- **Hinter einem Reverse-Proxy** (OPNsense/HAProxy, Nginx Proxy Manager …) unbedingt unter Allgemein „Reverse-Proxy“
  einschalten, sonst sieht MirrorSync nur die IP des Proxys.

## Zwei-Wege-Sync (seit 1.31.0)
Ganz oben in der Aufgabe wählst du die **Art**: „Spiegeln (Einweg): Quelle → Ziel“ oder „Zwei-Wege-Sync:
Seite A ⇄ Seite B“. Beim Zwei-Wege-Sync (`rclone bisync`) wird alles, was sich auf einer Seite ändert, auf die
andere übertragen: neue und geänderte Dateien, Umbenennungen und Löschungen. Beide Seiten werden also beschrieben.
Dafür gibt es ein eigenes Recht „Zwei-Wege-Sync einrichten“.

- **Erster Lauf** (und nach einer Änderung von Seite A, Seite B, Ausschlüssen oder Prüfsumme): Beide Seiten
  werden zusammengeführt (`--resync`). Was nur auf einer Seite liegt, wird auf die andere kopiert, gelöscht wird
  nichts. Ist eine Datei auf beiden Seiten verschieden, gewinnt die neuere. Löschungen werden erst ab dem zweiten
  Lauf übertragen. Tipp: Den ersten Lauf als Testlauf starten.
- **Fehlender Ordner** (seit 1.35.0): Gibt es den Ordner von Seite A oder Seite B beim ersten Lauf noch nicht,
  legt MirrorSync ihn an, wie beim Spiegeln. Fehlt dagegen bei einem späteren Lauf eine Seite, die schon einmal
  da war, oder ist sie plötzlich leer (z. B. Laufwerk nicht eingehängt), bricht der Lauf zum Schutz ab, ohne etwas
  anzulegen oder zu löschen. Das Log sagt dann, was los ist. Ist die Seite wieder da, „Neu zusammenführen“ klicken.
- **Konflikt** (Datei auf beiden Seiten geändert): wählbar „die neuere gewinnt“ (Standard), „beide behalten“,
  „Seite A gewinnt“ oder „Seite B gewinnt“. Die unterlegene Fassung bleibt immer umbenannt erhalten
  (`datei.txt.konflikt1`) und liegt auf beiden Seiten.
- **Löschschutz** in Prozent (Standard 50): Würden auf einer Seite mehr Dateien gelöscht, bricht der Lauf ohne
  Änderung ab und meldet einen Fehler (z. B. wenn ein Laufwerk nicht eingehängt ist). Ist die Löschung gewollt,
  vorübergehend den Wert erhöhen. Mit „Neu zusammenführen“ (Übersicht oder Aufgabe) werden die Seiten stattdessen
  wieder vereint, die fehlenden Dateien kommen dann zurück.
- **Abbruch:** Verlangt rclone nach einem schweren Fehler einen neuen Abgleich, zeigt die Übersicht einen Hinweis
  und den Knopf **„Neu zusammenführen“**. Live-Runden sind bis dahin ausgesetzt.
- Ausschlüsse gelten für beide Seiten. „Ausgeschlossenes löschen“ und „Max. Löschungen“ gibt es beim Zwei-Wege-Sync
  nicht. Versionierung legt Stände in `<seite>.versions/` auf beiden Seiten an. Eine Seite darf nicht in der anderen liegen.
- **Ordnerauswahl und „Quellordner selbst mitkopieren“** (seit 1.33.0) gehen wie beim Spiegeln, auch per Häkchen im
  Durchsuchen-Fenster. Die Auswahl gilt für beide Seiten: Nur die gewählten Ordner und Dateien werden in beide
  Richtungen abgeglichen, alles andere bleibt auf beiden Seiten unberührt. Mit dem Häkchen „Quellordner selbst
  mitkopieren“ ist Seite B der Ordner `<Seite B>/<Name von Seite A>`, er wird beim ersten Lauf angelegt. Eine
  Änderung von Auswahl oder Häkchen führt beim nächsten Lauf neu zusammen (ohne Löschen).
- Live: Jede Runde ist ein Zwei-Wege-Abgleich, Runden ohne Änderung bleiben still.
- Der Zustand (Listen der letzten Runde) liegt in `/config/bisync/<Aufgabe>`.
- API/MCP: Felder `direction` (`mirror`|`bisync`), `bisync_conflict` (`newer`|`none`|`path1`|`path2`),
  `bisync_max_delete`; neu zusammenführen per `POST /api/v1/jobs/{id}/resync` bzw. Tool `resync_job`. Laufende
  Aufgaben: `GET /api/v1/jobs/running` bzw. Tool `list_running_jobs`.

## Start: Uhrzeit, Kette, Live oder manuell
Im Abschnitt „Start“ jeder Aufgabe wählst du:

- **Zu einer Uhrzeit:** Uhrzeit und Wochentage anklicken (z. B. Mo–Fr 03:00). Unter „Erweitert“ geht weiter ein
  Cron-Ausdruck für „alle 15 Minuten“, „stündlich“ usw.
- **Nach einer anderen Aufgabe:** Aufgabe aus der Liste wählen und die Bedingung „nur wenn sie erfolgreich war“
  oder „immer, auch nach einem Fehler“. So entstehen Ketten wie A → B → C. Nach einem Testlauf oder einem Stopp
  startet keine Folgeaufgabe. Schleifen (A nach C, C nach A) werden beim Speichern abgelehnt.
- **Fortlaufend (Live):** siehe unten.
- **Nur manuell:** Start nur über die Übersicht.

Alle Startzeiten an einem Ort zeigt der Menüpunkt **Zeitpläne** mit vier Bereichen: „Nach Uhrzeit“ (Uhrzeit,
Tage, aktiv direkt bearbeiten), „Fortlaufend (Live)“ (Intervall, voller Abgleich, aktiv), „Nach einer anderen Aufgabe“ (Ketten untereinander, Reihenfolge per Drag & Drop
oder ↑ ↓, Bedingung je Aufgabe) und „Nur manuell“. Über die Auswahl „Startart“ wechselt eine Aufgabe sofort in den
passenden Bereich. Alles ist dieselbe Einstellung wie in der Aufgabe selbst.

**Nächster Lauf** (seit 1.33.0): In der Übersicht steht bei jeder Aufgabe unter dem Status, wann sie das nächste
Mal startet, z. B. „heute, 14:30“, „morgen, 03:00“ oder ein Datum. Bei Live-Aufgaben ist es die nächste Runde. Bei
Folgeaufgaben wird die Zeit über den Vorgänger geschätzt („ca. morgen, 03:00“, Tooltip nennt den Vorgänger), läuft
der Vorgänger gerade, steht dort „wenn „…“ fertig ist“. Sonst „nur manuell“, „pausiert“ oder „keiner geplant“
(z. B. Zeitplan aus). REST-API und MCP (`list_jobs`, `get_job`) liefern dazu `next_start` (ISO-Zeit) und
`next_start_kind` (`time`, `live`, `after`, `parent_running`, `manual`, `paused`, `off`).

Die Übersicht zeigt Ketten eingerückt unter ihrer Startaufgabe, mit „nach …“ und „danach: …“. Im Log der vorherigen
Aufgabe steht, welche Folgeaufgaben gestartet wurden. Wird eine Aufgabe gelöscht, stehen ihre Folgeaufgaben auf
„Nur manuell“.

### Fortlaufend (Live)
Echtes Live-Spiegeln per Dateisystem-Ereignis geht nicht, weil Quelle und Ziel entfernte Server sind. MirrorSync
kommt dem mit Runden alle N Minuten nahe (Standard 1, bis 1440). Pro Aufgabe wählst du, was eine Runde tut:

**Wie Spiegeln (Standard, seit 1.30.0):** Jede Runde ist ein normaler Spiegel-Lauf (`rclone sync`). Neue und
geänderte Dateien werden kopiert, was in der Quelle gelöscht oder umbenannt wurde, wird auch im Ziel entfernt.
Übertragen wird nur, was sich wirklich geändert hat, aber beide Seiten werden in jeder Runde aufgelistet. Bei
sehr großen Quellen (mehrere 100.000 Dateien) lieber ein größeres Intervall oder „Schnell“ wählen. „Max.
Löschungen pro Lauf“, Versionierung und Ausschlüsse gelten in jeder Runde. Folgeaufgaben starten nach jeder
Runde, die etwas geändert hat. Ein extra voller Abgleich ist hier nicht nötig.

**Schnell:** zwei Arten von Läufen:

- **Schnelle Live-Läufe** alle N Minuten (Standard 1, bis 1440): `rclone copy --max-age` kopiert nur, was sich
  seit dem letzten erfolgreichen Lauf geändert hat (plus 2 Minuten Puffer), und löscht nichts. Bei wenig
  Änderungen dauert so ein Lauf nur Sekunden, die Quelle wird trotzdem einmal aufgelistet.
- **Voller Abgleich** zu einer Uhrzeit (Standard täglich 03:00), **nach Intervall** (z. B. alle 6 Stunden,
  in der API `@every 6h` oder `@every 90m`, 5 Minuten bis 30 Tage) oder per Cron, abschaltbar: ein normaler Spiegel-Lauf, damit
  Löschungen und Umbenennungen im Ziel ankommen. Der erste Lauf und der nach einer Änderung von Quelle, Ziel
  oder Ausschlüssen ist immer ein voller Abgleich.

Läufe überlappen nie: Läuft der vorige noch, wird die Runde ausgelassen. Live-Läufe ohne Änderung erscheinen
nicht im Verlauf, ihr Log wird sofort gelöscht, die Übersicht zeigt nur „zuletzt geprüft“. Läufe mit kopierten
Dateien stehen mit Kennzeichen „Live“ im Verlauf. Ein Fehler wird einmal gemeldet und einmal protokolliert,
weitere Fehler in Folge zählt die Übersicht nur mit; nach dem nächsten erfolgreichen Lauf meldet sich ein neuer
Fehler wieder. Bandbreite, Ausschlüsse und Versionierung gelten wie sonst. Im Modus „Schnell“ starten
Folgeaufgaben nur nach dem vollen Abgleich. Ist „nur Testlauf“ an, fallen die Live-Läufe aus.

API/MCP: Feld `live_mode` (`mirror` oder `fast`) an der Aufgabe, bei `set_job_trigger` heißt es `mode`.

Grenze: Dateien, die mit altem Änderungsdatum in die Quelle kommen (z. B. verschoben oder aus einem Archiv
entpackt), erkennt erst der volle Abgleich.

## Apprise
Unter Einstellungen → Benachrichtigungen gibt es den Kanal **Apprise**, damit gehen Meldungen an alles, was
[Apprise](https://github.com/caronc/apprise/wiki) kennt (Discord, ntfy, Pushover, Gotify, Signal, Matrix, Teams …).

- **Direkt aus MirrorSync:** Apprise-URLs eintragen, eine pro Zeile, z. B. `ntfy://ntfy.sh/mein-thema` oder
  `discord://webhook_id/webhook_token`. Die Apprise-Bibliothek ist im Image enthalten.
- **Über einen Apprise-API-Server** (z. B. Container `caronc/apprise`): Adresse eintragen, etwa
  `http://192.168.1.20:8000`. Mit Konfigurations-Key nutzt MirrorSync die dort gespeicherten Ziele
  (`/notify/<key>`, optional mit Tag), ohne Key schickt es die eingetragenen URLs mit (`/notify`).

In jeder Aufgabe lässt sich Apprise unter „Eigene Benachrichtigung“ an- und abwählen, mit eigenen URLs oder
eigenem Tag. Apprise gilt auch für die Meldungen zu fehlgeschlagenen Anmeldungen und IP-Sperren. URLs und Key
werden nach dem Speichern nur maskiert angezeigt (`discord://•••`) und nie ins Audit-Log geschrieben.

## Eigene Benachrichtigungstexte
Unter Einstellungen → Benachrichtigungen, Karte „Texte der Benachrichtigungen“, lassen sich Betreff und Text für
jedes Ereignis anpassen: Lauf erfolgreich, Lauf fehlgeschlagen oder gestoppt, fehlgeschlagene Anmeldungen, Konto
gesperrt, IP gesperrt und Testnachricht. Der Text gilt für alle Kanäle (E-Mail-Betreff und -Text, Telegram,
Apprise, Webhook-Feld `message`).

- Variablen wie `{job}`, `{status}`, `{status_icon}`, `{quelle}`, `{ziel}`, `{start}`, `{ende}`, `{dauer}`,
  `{kopiert}`, `{geloescht}`, `{fehler}`, `{fehler_liste}`, `{gestartet_von}`, `{art}`, bei Anmeldungen `{benutzer}`,
  `{ip}`, `{land}`, `{flagge}`, `{anzahl}`, `{liste}` sowie überall `{datum}`, `{zeit}`, `{version}` und im Text
  `{titel}`. Jede Variable lässt sich anklicken und wird an der Cursor-Position eingefügt.
- Die Vorschau zeigt den Text sofort mit Beispieldaten.
- „Auf Standard zurücksetzen“ stellt den eingebauten Text wieder her. Unveränderte Texte werden nicht gespeichert,
  so kommen Verbesserungen am Standardtext bei Updates automatisch an.
- Unbekannte Variablen bleiben stehen, `{{` und `}}` ergeben geschweifte Klammern.

In jeder Aufgabe kann unter Benachrichtigungen „Eigene Texte für diese Aufgabe“ eigene Texte für „Lauf
erfolgreich“ und „Lauf fehlgeschlagen“ festlegen. Der Test-Knopf der Aufgabe schickt den Erfolgstext mit Beispielzahlen.

Beim **Webhook** lässt sich zusätzlich der ganze JSON-Body als Vorlage festlegen, mit Vorlagen für Discord,
Slack/Mattermost, Gotify und Home Assistant/n8n. Werte werden JSON-sicher eingesetzt, Texte gehören in
Anführungszeichen (`"text": "{nachricht}"`), Zahlen dürfen ohne (`"copied": {kopiert}`). Die Vorschau prüft, ob
gültiges JSON entsteht. Ungültige Vorlagen werden nicht gespeichert. Passt eine Vorlage nicht zu einem Ereignis,
kommt das Standard-JSON.

## Seitenleiste einklappen (seit 1.33.0)
Der Pfeil oben in der Seitenleiste (neben „MirrorSync“) klappt sie auf eine schmale Leiste mit nur den Symbolen ein,
der Inhalt nutzt dann die ganze Breite. Beim Überfahren zeigt jedes Symbol seinen Namen. Ein Klick auf den Pfeil
klappt wieder aus. Die Einstellung gilt je Benutzer und wird im Konto gespeichert, also auf allen Geräten und nach
dem Neuladen. Dafür braucht es kein eigenes Recht. Admins mit „Benutzer verwalten“ können sie per REST-API oder MCP
setzen: `PATCH /api/v1/users/{name}` bzw. `update_user` mit `"sidebar": "mini"` oder `"full"`; `get_user` und
`list_users` zeigen sie als `sidebar`. Auf dem Handy gibt es weiter die Leiste oben.

## Datei-Browser
In der Aufgabe öffnet **Durchsuchen** neben Quelle oder Ziel rechts ein Browser-Panel. Auf breiten Bildschirmen
steht es neben dem Formular, sonst darüber, auf dem Handy über die ganze Breite.

- Zuerst den Speicherort wählen (oder `/data`), dann durch die Ordner klicken. SFTP und FTP beginnen bei `/`.
  Auch **„Testen“** bei Speicherorte listet bei SFTP und FTP das Stammverzeichnis `/` (seit 1.48.0, vorher den
  Home-Ordner des Benutzers). Pfade in Aufgaben ändern sich dadurch nicht.
- Ordner und Dateien mit Größe und Änderungsdatum, klickbare Pfadleiste, „..“ für eine Ebene höher, Sortierung
  per Klick auf die Spaltenköpfe, Suche im aktuellen Ordner.
- **Übernehmen** trägt den aktuellen Ordner ins Feld ein. Bei der Quelle markieren ☑ einzelne Dateien oder Ordner,
  dann übernimmt der Knopf die Auswahl (siehe „Nur einzelne Dateien und Ordner“). Esc oder ✕ schließt das Panel.
- **Ausschlüsse:** „Ordner oder Dateien aus der Quelle ausschließen“ öffnet denselben Browser in der Quelle. ⛔
  neben einem Ordner oder einer Datei trägt sie als Ausschluss ein (`/Ordner/` bzw. `/Ordner/datei.txt`), ein
  zweiter Klick nimmt sie wieder heraus. Ausgeschlossenes ist durchgestrichen.

Der Browser liest nur. Er braucht das Recht „Speicherorte: Ordner durchsuchen“, Rollen mit Beschränkung sehen
nur ihre Speicherorte. Alle Seiten nutzen jetzt die volle Fensterbreite.

## Dateimanager
Unter **Dateien** in der Seitenleiste (Recht „Dateimanager: Dateien ansehen“) wählst du oben links einen
Speicherort (oder `/data`). Mit **„Zwei Speicherorte nebeneinander“** kommt rechts ein zweiter dazu.

- **Browsen:** Ordner anklicken, Pfadleiste oben, „Nach oben“. SFTP und FTP beginnen bei `/`. Die Spalten zeigen
  Größe, Änderungszeit und **Berechtigungen** (`rwxr-xr-x`, wenn der Speichertyp sie liefert: lokal und SFTP ja,
  SMB, WebDAV und Clouds nein, dann steht dort „–“). **Ordnergrößen** berechnet Größe sowie Anzahl Unterordner
  und Dateien für alle Ordner der Ansicht, „berechnen“ für einen.
- **Ansicht:** Mit einem Speicherort nimmt er die ganze Breite ein, mit zwei jeweils die Hälfte. Die Listen reichen
  bis zum unteren Fensterrand und scrollen für sich.
- **Rechtsklick** auf einen Eintrag öffnet ein Kontextmenü mit allen Aktionen, bei mehreren markierten für alle.
  Rechtsklick auf die freie Fläche bietet Neuer Ordner, Neue Datei, Hochladen, Neu laden, Ordnergrößen und
  Alle auswählen.
- **⋯ an jeder Zeile:** Eigenschaften (Größe, Zeit, Rechte, Besitzer uid:gid), Bearbeiten (Textdateien bis 1 MB im
  Editor), Herunterladen, Umbenennen, Kopieren nach …, Verschieben nach …, Löschen.
- **Oben:** neuer Ordner, neue Datei, Hochladen (mehrere Dateien). Mit ☑ mehrere Einträge markieren, dann
  Kopieren, Verschieben oder Löschen für alle.
- **Drag & Drop:** Dateien und ganze Ordner vom Computer in eine Liste ziehen lädt sie hoch (auf einen Ordner
  gezogen: in diesen Ordner). Zeilen auf die andere Seite ziehen kopiert sie, mit gedrückter Umschalttaste
  werden sie verschoben. Auf einen Ordner derselben Seite gezogen werden sie dorthin verschoben. Vorher kommt
  eine Rückfrage, bei vorhandenen Dateien einmal „alle überschreiben oder überspringen“.
- **Zwischen zwei Speicherorten:** „Nach rechts kopieren →“ bzw. „← Nach links verschieben“ nimmt den gerade
  geöffneten Ordner der anderen Seite als Ziel. Kopieren und Verschieben laufen als **Auftrag im Hintergrund** mit
  Fortschritt. Der Knopf **„Aufträge“** oben rechts (auf jeder Seite) zeigt als Zahl, wie viele gerade laufen. Ein
  Klick öffnet ein schwebendes Fenster. Oben stehen die **gerade laufenden Aufgaben** (Spiegeln, Zwei-Wege, Live)
  mit Prozent, Balken, Link zum Log und Stopp-Knopf; sie zählen in der Zahl mit und verschwinden, sobald sie fertig
  sind (seit 1.31.0, Recht „Aufgaben ansehen“). Darunter alle Aufträge des Dateimanagers: Status, Prozent und Balken (blau = läuft, grün = fertig,
  rot = Fehler). Laufende lassen sich abbrechen, fertige einzeln oder mit „Alle fertigen entfernen“ entfernen.
  Klick daneben oder Esc schließt es. Man kann die Seite währenddessen verlassen.
- **Gesamtfortschritt auf der Seite Dateien (seit 1.49.0):** Während kopiert oder verschoben wird, steht über den
  Listen eine Karte mit dem Fortschritt über alle Einträge des Auftrags: Prozent und Balken, Bytes „x von y“,
  Dateien „x von y“, Geschwindigkeit, Restzeit und welcher Eintrag gerade dran ist. Zu Beginn wird kurz die
  Gesamtgröße ermittelt. Laufen mehrere Aufträge, kommt eine Zeile „Gesamt“ dazu. Abbrechen geht direkt dort.
- **Rückfragen:** Löschen fragt immer nach. Gibt es im Ziel schon eine Datei oder einen Ordner mit dem Namen,
  fragt MirrorSync vor dem Überschreiben (beim Hochladen, Anlegen, Kopieren, Verschieben).
- **Rechte:** „ansehen“ (durchsuchen, Größen, Berechtigungen, herunterladen), „bearbeiten“ (hochladen,
  bearbeiten, umbenennen, Ordner anlegen, kopieren), „löschen“ (auch nötig zum Verschieben). Es gelten die
  Beschränkung der Rolle und „Sichtbar für“ der Speicherorte, `/data` nur mit „lokale Ordner verwenden“.
- Alles Ändernde und jeder Download steht im Audit-Log (Kategorie „Dateien“).
- API/MCP: `list_file_locations`, `list_files`, `file_size`, `file_info`, `read_file`, `write_file`,
  `upload_file`, `download_file`, `create_folder`, `rename_file`, `delete_files` (mit `confirm=true`),
  `copy_files`, `move_files` (mit `overwrite=true` bei Konflikt), `list_file_tasks`, `cancel_file_task`,
  `delete_file_task`, `clear_file_tasks`.

## Aufgaben pausieren
In der Übersicht hat jede Aufgabe einen Knopf **Pause** (das Menü schließt bei einem Klick daneben oder mit Esc): bis ich fortsetze, 1 Stunde, 24 Stunden, 1 Woche oder
bis zu Datum und Uhrzeit. Eine pausierte Aufgabe ist in Übersicht und Zeitplänen markiert („pausiert bis …“),
startet weder nach Zeitplan noch live noch in einer Kette und läuft nach Ablauf der Zeit von selbst wieder normal
(geprüft jede Minute). Von Hand starten geht weiterhin. „Fortsetzen“ beendet die Pause sofort.

In der Aufgabe unter „Start“ lässt sich dasselbe einstellen, dazu was in einer **Kette** passiert, wenn die
pausierte Aufgabe an der Reihe ist:
- **überspringen** (Standard): Die Aufgabe läuft nicht, ihre Folgeaufgaben starten trotzdem.
- **Kette anhalten:** Die Aufgabe und alles danach läuft nicht.

Das Log der vorherigen Aufgabe vermerkt, was passiert ist. Pausieren, Fortsetzen und das automatische Ende einer
Pause stehen im Audit-Log. Das Recht dafür ist „Aufgaben: bearbeiten“.

## Audit-Log
Der Menüpunkt **Audit-Log** (Recht „System: Audit-Log ansehen und exportieren“, Admins haben es immer) zeigt, wer
wann was gemacht hat:

- Anlegen, Ändern und Löschen von Aufgaben, Zeitplänen, Speicherorten, Benutzern, Rollen, Einstellungen und
  Zugriffsregeln, jeweils mit Vorher/Nachher der geänderten Felder
- manuelle Starts, Testläufe und Stopps, Verbindungstests, Entsperren
- Anmeldungen (auch fehlgeschlagene), Abmeldungen, automatische IP-Sperren, `ADMIN_RESET` und `IPGUARD_RESET`
- zu jedem Eintrag Benutzer, IP-Adresse und Land

**Details (seit 1.32.0):** Ein Klick auf einen Eintrag öffnet ein Fenster mit allem, was dazu bekannt ist: wer, wann,
von welcher IP und welchem Land, über welchen Weg (Weboberfläche mit Browser, REST-API oder MCP, mit Anfrage),
jedes geänderte Feld mit vollständigem altem und neuem Wert, bei Listen und mehrzeiligen Feldern (Ausschlüsse,
Auswahl, Erlaubt-/Sperrliste, Rechte, Mitglieder …) einzeln „+ hinzugefügt“ und „− entfernt“. Beim Anlegen und
Löschen steht der ganze Inhalt da. Im Dateimanager: Pfad, Größe, Änderungsdatum, bei Ordnern die enthaltenen
Dateien (bis 200), beim Bearbeiten einer Textdatei die geänderten Zeilen (Auszug, Werte von Zeilen wie
`password=` oder `token:` werden maskiert), bei Kopieren/Verschieben Von, Nach und Statistik. Bei Starts die Quelle,
das Ziel und die Lauf-Nummer. Alte Einträge zeigen, was damals gespeichert wurde. Die API liefert dieselben Felder
(`changes[].added/removed/old_full/new_full`, `info`).

Passwörter, Tokens, 2FA-Schlüssel und andere Geheimnisse landen nie im Log, nur der Hinweis „geändert“. Filter
nach Bereich, Benutzer und Zeitraum, Freitextsuche (auch in alten und neuen Werten), Export als CSV (für Excel,
mit `;` getrennt) mit denselben Filtern. Gespeichert in `config/audit.jsonl`, Aufbewahrung unter
Einstellungen → Wartung → Logs (Standard 365 Tage, höchstens 20 000 Einträge).

## Bandbreite
Unter Einstellungen → Netzwerk → Bandbreite legst du die Standard-Bandbreite fest, in jeder Aufgabe unter „Bandbreite“
lässt sie sich überschreiben („Standard verwenden“, „Eigene Grenzen“, „Immer unbegrenzt“).

- **Außerhalb der Zeitfenster:** Grenze, die gilt, wenn kein Zeitfenster passt (leer = unbegrenzt).
- **Einheit:** MB/s (Megabyte pro Sekunde, Standard) oder Mbit/s (Megabit pro Sekunde, wie bei Internetanschlüssen),
  wählbar bei der Standard-Bandbreite; gilt für alle Anzeigen. 1 MB/s = 8 Mbit/s. Gespeichert wird immer in MB/s,
  ein Wechsel rechnet die Felder um.
- **Zeitfenster:** Wochentage, von–bis, Upload und Download. Beispiel: Mo–Fr 08:00–18:00 10 MB/s,
  sonst unbegrenzt. Fenster wie 22:00–06:00 gehen über Mitternacht; bei Überschneidung gilt das untere.
- Upload = zum Ziel, Download = von der Quelle. Als Vermittler (A → B) reicht meist ein Wert, weil alles von A
  direkt nach B weitergereicht wird.
- Die Grenzen wechseln auch während eines laufenden Spiegelns zur eingestellten Uhrzeit (Zeitzone aus `TZ`).
- Intern wird daraus eine rclone-Zeittabelle (`--bwlimit "Mon-08:00,10M Mon-18:00,off …"`), sichtbar im Log.
  Ein eigenes `--bwlimit` in den zusätzlichen rclone-Optionen hat Vorrang.

## Logs
Jeder Lauf bekommt ein eigenes Log unter `logs/<aufgabe>/<datum-uhrzeit>.log`. Über „Log" bei einer Aufgabe
siehst du den letzten Lauf und den Verlauf mit Anzahl kopierter, gelöschter und fehlerhafter Dateien. Ein Klick
auf einen Lauf öffnet sein ganzes Log:

- Filter: Alle, Fehler, Kopiert, Gelöscht (auch „in Versionierung verschoben"), Hinweise
- Suche nach Dateinamen oder Ordnern, kombinierbar mit dem Filter
- „Herunterladen" speichert das vollständige Log als Textdatei
- Ein laufender Lauf aktualisiert sich alle 3 Sekunden

Aufbewahrung unter Einstellungen → Wartung → Logs:
- **Läufe pro Aufgabe** (Standard 50, 0 = unbegrenzt).
- **Höchstens so lange** als Zahl in Tagen, Wochen oder Monaten (Standard 30 Tage, 0 = unbegrenzt, ein Monat = 30 Tage).

Sind beide Grenzen gesetzt, gilt die, die zuerst greift. Der neueste Lauf bleibt immer erhalten. API/MCP:
`PATCH /api/v1/settings/logs` (`update_log_settings`) mit `log_keep_runs` und `log_keep_days` (in Tagen).

**Alte Logs löschen** (seit 1.39.0, gleiche Seite): Datum wählen, „Anzahl anzeigen“ klicken, dann „Jetzt
endgültig löschen“ bestätigen. Einmalig werden alle Läufe samt Log gelöscht, die vor diesem Datum gestartet sind.
Laufende Aufgaben bleiben unberührt, die Aufbewahrung ändert sich nicht, das Audit-Log vermerkt die Löschung.
API/MCP: `POST /api/v1/logs/purge` (`purge_logs`) mit `before` (`JJJJ-MM-TT`), `dry_run: true` zählt nur. Das Log aus Version 1.4 und älter wird beim
ersten Start als Lauf „alt-…" übernommen.

## API-Keys, REST-API und MCP
Unter **Einstellungen → API** legst du API-Keys an (Recht „API-Keys verwalten“, Admins haben es):

- **Name** (z. B. n8n, Home Assistant, Claude) und **Rolle**. Der Key hat genau die Rechte und
  Beschränkungen dieser Rolle (Aufgaben, Speicherorte), wie ein Benutzer. Für einen Key mit wenigen Rechten
  unter Rollen eine eigene Rolle anlegen, z. B. nur „Aufgaben ansehen“ und „starten“. Vergeben kann man nur
  Rollen, deren Rechte man selbst hat.
- Optional **Ablaufdatum** und **erlaubte IP-Adressen** (einzelne IPs oder Netze wie `192.168.1.0/24`).
- Der Key (`msk_…`) wird nach dem Anlegen angezeigt. Seit 1.24.0 kann man ihn später mit **„Anzeigen“**
  nochmal sehen, nach Eingabe des eigenen Passworts (plus 2FA-Code, falls eingerichtet) oder mit einem
  Passkey. Das geht nur in der Web-GUI, nicht per API oder MCP, und steht im Audit-Log („API-Key angezeigt“).
  Gespeichert ist er dafür verschlüsselt (Schlüssel aus `config/secret_key`). **Keys von vor 1.24.0 lassen sich
  nicht nachträglich anzeigen**, von ihnen existiert nur der SHA-256-Hash; bei Bedarf neu anlegen. Nach
  einem Import ohne den alten `secret_key` gilt das ebenso. Die Liste zeigt „zuletzt benutzt“ mit IP.
- **Bearbeiten**: Name, Rolle (Rechte), Ablaufdatum, IPs, Gruppen sowie **Aktiv/Deaktiviert**, eine
  **Pause** von–bis und **Zeitfenster** pro Wochentag (z. B. Mo–Fr 08:00–18:00, über Mitternacht geht auch).
  Außerhalb wird der Key abgelehnt, die Liste zeigt den Status. Den gerade benutzten Key kann man nicht
  deaktivieren oder seine Rolle ändern. API `PATCH /api-keys/{id}` (über MCP gesperrt).
- **Widerrufen** sperrt ihn endgültig, er bleibt aber in der Liste.
  **Entfernen** entfernt ihn ganz (auch aus Gruppen), Einträge im Audit-Log bleiben. Den Key, mit dem man
  gerade über die API zugreift, kann man nicht löschen. API: `POST /api-keys/{id}/revoke` bzw.
  `DELETE /api-keys/{id}`, MCP: `revoke_api_key` bzw. `delete_api_key`.
- Alles, was ein Key tut, steht im Audit-Log als Benutzer `API:<Name>` (Knopf „Audit“ in der Liste).
  Fehlversuche zählen wie falsche Passwörter (IP-Bremse, Anmeldeverlauf), IP- und Länderregeln gelten
  auch für die API, höchstens 300 Anfragen pro Minute und Key.

### REST-API
Basis `https://sync.example.de/api/v1`, Anmeldung mit `Authorization: Bearer <Key>`. Die Dokumentation zum
Ausprobieren liegt unter **`/api/docs`** (Swagger-UI, mit GUI-Anmeldung oder über „Authorize“ mit Key), die
Spezifikation unter `/api/v1/openapi.json`. Die Links unter Einstellungen → API öffnen einen neuen Tab.

| Methode und Pfad | Zweck | Recht |
|---|---|---|
| `GET /status` | Version, laufende, fehlgeschlagene, pausierte Aufgaben, Rechte des Keys | – |
| `GET /jobs`, `GET /jobs/{id}` | Aufgaben mit Status und nächstem Start | jobs.view |
| `POST /jobs`, `PATCH /jobs/{id}`, `DELETE /jobs/{id}` | anlegen, ändern (nur angegebene Felder), löschen | jobs.create / edit / delete |
| `POST /jobs/{id}/run` (`?dry_run=true`), `/stop` | starten, Testlauf, stoppen | jobs.run / jobs.dryrun |
| `POST /jobs/{id}/pause` (`?hours=2` oder `?until=…`), `/resume` | pausieren, fortsetzen | jobs.edit |
| `GET /jobs/{id}/history`, `GET /jobs/{id}/log` (`?filter=error&q=…`) | Verlauf, Log eines Laufs | jobs.logs |
| `GET /remotes`, `GET /browse?path=NAS:daten` | Speicherorte (ohne Zugangsdaten), Ordner | remotes.view / browse |
| `GET /schedules`, `GET /audit`, `GET /users` | Zeitpläne, Audit-Log, Benutzer | jobs.view / system.audit / users.view |

```bash
KEY=msk_xxxxxxxx_xxxxxxxxxxxxxxxxxxxx
curl -H "Authorization: Bearer $KEY" https://sync.example.de/api/v1/status
curl -H "Authorization: Bearer $KEY" https://sync.example.de/api/v1/jobs
curl -X POST -H "Authorization: Bearer $KEY" "https://sync.example.de/api/v1/jobs/<id>/run?dry_run=true"
curl -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
     -d '{"name":"Fotos","source":"NAS:fotos","dest":"Server:/backup/fotos","trigger":"time","schedule":"0 3 * * *"}' \
     https://sync.example.de/api/v1/jobs
curl -X PATCH -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
     -d '{"versioning":true,"excludes":["*.tmp"]}' https://sync.example.de/api/v1/jobs/<id>
```
Fehler kommen als `{"error": "…"}` mit passendem Status (400, 401, 403, 404, 409, 429).

**Fast alles aus der GUI geht auch per API** (seit 1.21.0) und über MCP (Ausnahmen siehe unten): Zusätzlich zu den Aufgaben gibt es Endpunkte für
Zeitpläne und Ketten, Speicherorte (anlegen mit Assistent-Fragen, ändern, testen, neu anmelden, löschen),
Benachrichtigungen und Vorlagen (seit 1.41.0 auch Kanäle anlegen: `setup_notification_channel` bzw.
`POST /settings/notifications/channels/{webhook|smtp|telegram|apprise}` mit Feldern wie `url`, `host`, `token`,
`chat_id`, `add_urls` und optional `test: true`; ausschalten mit `remove_notification_channel`, Recht `notify.edit`),
allgemeine Einstellungen (Logs, Sicherheit, Länder-Datenbank, Sprache,
Bandbreite mit Einheit), Zugriff nach IP und Land, Gruppen, Sichtbarkeit (`visible_to` bei Aufgaben und
Speicherorten, `groups` bei Benutzern), Benutzer (anlegen, ändern, sperren, entsperren, 2FA und
Passkeys zurücksetzen, löschen), Anmeldeverlauf, Rollen, API-Keys sowie Sicherung, Export, Import und
Wiederherstellen. Die vollständige Liste steht in `/api/docs`.
- Jede Aktion läuft intern durch dieselbe Funktion wie in der GUI: gleiche Prüfungen, gleiche Rechte (Rolle des
  Keys), gleiche Schutzregeln (z. B. bleibt immer ein aktiver Admin, man kann sich nicht selbst aussperren) und
  ein Eintrag im Audit-Log als `API:<Name>`.
- Passwörter, Tokens und andere Geheimnisse lassen sich nur schreiben, nie lesen (Antwort z. B. `"token_set": true`).
- Sicherung, Export, Import und Wiederherstellen nur mit Admin-Rolle. Import zeigt zuerst eine Vorschau und
  übernimmt erst mit `confirm=true`.
- Nicht per Key: eigenes Passwort, eigene 2FA und Passkeys (das bleibt beim Konto unter „Mein Konto“).
- Sprache der Antworten (Meldungen, Swagger-Texte, MCP-Tool-Beschreibungen): `?lang=en|de|es|it|fr`, sonst
  `Accept-Language`, sonst die Einstellung **„Sprache der API-Antworten“** am Key. Standard dort ist „Wie der
  Benutzer“: die Sprache des Benutzers, der den Key angelegt hat (Mein Konto → Sprache). Ist kein Benutzer
  bekannt (z. B. gelöscht oder noch nicht angemeldet), antwortet die API auf Englisch. Per API: Feld
  `lang` bei `create_api_key`/`update_api_key`.
**n8n:** HTTP-Request-Node mit „Header Auth“ (`Authorization` = `Bearer msk_…`). **Home Assistant:**
`rest_command` bzw. `rest`-Sensor mit demselben Header, z. B. `POST …/jobs/<id>/run`.

### MCP-Server
Adresse `https://sync.example.de/mcp` (Streamable HTTP, ohne Sitzung). Anleitungen für Claude, ChatGPT, Gemini, Codex, Copilot,
Cursor, n8n und andere stehen in MirrorSync unter **Einstellungen → KI-Programme (MCP)**.

- **Mit Anmeldung (OAuth, seit 1.63.0):** Adresse im Programm eintragen, in MirrorSync mit 2FA oder Passkey anmelden, Rolle wählen,
  erlauben. Nötig sind eine öffentliche Adresse mit https (Einstellungen → Anmeldung und Sicherheit) und das Recht „API-Keys
  verwalten“. Trennen: Einstellungen → KI-Programme (MCP) oder Mein Konto. Eine Verbindung endet auch bei einem neuen Passwort,
  wenn der Benutzer deaktiviert wird und nach 30 Tagen ohne Nutzung.
- **Mit API-Key:** `Authorization: Bearer msk_…`, `Authorization: msk_…` oder `X-API-Key: msk_…`.
- **Werkzeuge:** `find_functions` (suchen), `describe_function` (Angaben ansehen), `read` (lesen), `plan_change` und
  `execute_change`, dazu neun häufige zum Lesen: `status`, `list_jobs`, `get_job`, `job_history`, `job_log`, `list_remotes`,
  `list_schedules`, `browse`, `get_health`. Die Funktionen heißen wie in `/api/docs`, z. B. `run_job` oder `create_remote`.
- **Ändern in zwei Schritten:** `plan_change` prüft und zeigt Vorher, Nachher und Warnungen, `execute_change` führt genau diesen Plan
  aus. Ein Plan gilt einmal, 30 Minuten und nur für denselben Zugang. `execute_change` im Programm nie dauerhaft freigeben.
- **Gesperrt:** API-Keys und Webhooks anlegen oder ändern, Sicherungen herunterladen oder einspielen, MCP-Einstellungen. Benutzer, Rollen,
  Gruppen, Zugriff, Sicherheit und eigene Befehle in Aufgaben erst nach dem Einschalten eines Schalters (Standard: aus).
- **Feste Abläufe ohne KI** (z. B. in n8n) besser über die REST-API, dort gibt es keinen Plan mit Rückfrage.

Beispiel für Programme mit JSON-Konfiguration (der Schlüssel heißt je nach Programm `mcpServers` oder `servers`):
```json
{
  "mcpServers": {
    "mirrorsync": {
      "type": "http",
      "url": "https://sync.example.de/mcp",
      "headers": { "Authorization": "Bearer msk_xxxxxxxx_xxxxxxxxxxxxxxxxxxxx" }
    }
  }
}
```
Claude Code: `claude mcp add --transport http mirrorsync https://sync.example.de/mcp --header "Authorization: Bearer msk_…"`.
Clients, die nur lokale (stdio) Server können, binden ihn über `npx mcp-remote https://sync.example.de/mcp --header "Authorization: Bearer msk_…"` an.

## Datenbank, Export und Import
Seit 1.18.0 liegen Aufgaben, Verlauf, Einstellungen, Vorlagen, Benutzer (mit 2FA und Passkeys), Rollen,
IP-Regeln, Anmeldeverlauf und Audit-Log in einer SQLite-Datei `config/mirrorsync.db`. `rclone.conf` bleibt
eine eigene Datei.

- **Umstellung:** Beim ersten Start von 1.18.0 übernimmt MirrorSync alle alten JSON-Dateien automatisch in
  einem Schritt (ganz oder gar nicht). Danach liegen sie unverändert in `config/json-backup/`. Bricht die
  Übernahme ab, bleibt alles wie es war, und der nächste Start versucht es erneut. Ist eine Datei kaputt,
  startet der Container nicht und nennt die Datei im Log, statt mit leeren Daten zu starten.
- **Exportieren** (Einstellungen → Sicherung, nur Admins): lädt alles als ZIP herunter, also Datenbank-Inhalt,
  `rclone.conf`, SSH-Schlüssel und andere eigene Dateien aus `config/`, optional die Lauf-Logs. Die Datei
  enthält Geheimnisse, deshalb optional mit Passwort verschlüsseln (AES-256-GCM, Datei `.zip.enc`).
  Seit 1.57.0 hat jeder Bereich einen eigenen Haken (Aufgaben, Speicherorte, Benutzer, Rollen, API-Keys,
  einzelne Einstellungs-Gruppen, Statistik, Logs …), so lassen sich auch nur Teile exportieren.
- **Importieren:** Datei hochladen, MirrorSync prüft sie und zeigt Version, Datum und Inhalt im Vergleich zum
  aktuellen Stand. Dateien aus einer neueren Version werden abgelehnt. Erst nach Bestätigung wird ersetzt,
  vorher legt MirrorSync automatisch eine Sicherung in `config/backups/` an (die letzten 10 bleiben, dort auch
  herunterladbar). Während Aufgaben laufen, ist kein Import möglich.
  Seit 1.57.0 hakst du an, welche Bereiche übernommen werden, und wählst **Ersetzen** (nur diese Bereiche
  austauschen) oder **Ergänzen** (nur hinzufügen, was es noch nicht gibt, z. B. Aufgaben und Speicherorte für eine
  zweite Instanz).
- Export, Import und Download von Sicherungen stehen im Audit-Log.

### Automatische Sicherung
Einstellungen → Sicherung → **Automatische Sicherung**:

- **Zeitplan** als Cron-Ausdruck mit Vorlagen (täglich 3:00, alle 6 Stunden, stündlich, sonntags, monatlich).
- **Nur bei Änderung:** Vor jeder Sicherung bildet MirrorSync eine Prüfsumme über Aufgaben, Speicherorte,
  Benutzer, Rollen, Einstellungen, Vorlagen, IP-Regeln, API-Keys und die Dateien in `config/`. Ist sie gleich
  wie bei der letzten Sicherung (und die Datei existiert noch), entsteht **keine neue Datei**. Verlauf, letzte
  Anmeldung, Fehlversuch-Zähler, Anmeldeverlauf und Audit-Log zählen nicht als Änderung.
- **Ziel:** Standard `config/backups/`. Für eine Kopie außerhalb des Config-Ordners einen eigenen Ordner
  einbinden, z. B. `- /mnt/nas/mirrorsync-backup:/backups` und als Ziel `/backups` eintragen.
- **Aufbewahrung:** Anzahl und/oder höchstens N Tage, die neueste bleibt immer.
- **Passwort** (optional, mindestens 8 Zeichen): die Dateien werden wie beim Export verschlüsselt (`.zip.enc`).
  Das Passwort wird gespeichert, damit „Wiederherstellen…“ diese Dateien direkt öffnen kann.
- **Benachrichtigung:** nie, nur bei Fehler oder bei Erfolg und Fehler, optional auch „nichts geändert“; Kanäle
  frei wählbar (leer = alle aktiven). Betreff und Text unter Benachrichtigungen → Vorlagen
  (Ereignisse „Automatische Sicherung erstellt / nichts geändert / fehlgeschlagen“).
- **Jetzt sichern** (optional „auch ohne Änderung“), Liste aller gespeicherten Sicherungen mit Herunterladen,
  Wiederherstellen (zeigt erst die Prüfung wie beim Import) und Löschen. Alles steht im Audit-Log.

## Sprachen
Die Oberfläche, Fehlermeldungen, API- und MCP-Texte und die Standard-Vorlagen der Benachrichtigungen gibt es
auf **Englisch, Deutsch, Spanisch, Italienisch und Französisch**.

- **Bei der Einrichtung** wird die Systemsprache gewählt (vorausgewählt: Englisch). Bestehende Installationen
  behalten nach dem Update Deutsch.
- Einstellungen → **Sprache** (seit 1.64.0) legt die **Standardsprache** für Benachrichtigungen, Berichte und alle ohne eigene
  Auswahl fest, auf Wunsch die Sprache des Browsers, und die Schreibweise von Datum und Uhrzeit.
- **Eigene Auswahl:** Jeder Benutzer wählt Sprache, Datum und Uhrzeit unter **Mein Konto**. Auch die Anmeldeseite hat eine Auswahl.
- **API und MCP** antworten in der Sprache aus `?lang=xx` oder dem Header `Accept-Language`, sonst in der
  Sprache des Keys (Standard: wie der Benutzer, dem er gehört), sonst auf Englisch.
- Selbst geschriebene Texte (Namen, eigene Vorlagen) und die Lauf-Logs bleiben, wie sie sind.

**Sprache hinzufügen oder verbessern:** Unter Einstellungen → Sprache die **leere Vorlage** (oder die Datei einer vorhandenen
Sprache) herunterladen, die Werte übersetzen und hochladen. Sie gilt sofort, ohne neues Image, und liegt in `config/languages`. Die
Schlüssel links sind der deutsche Originaltext und bleiben unverändert. Platzhalter wie `{0}`, HTML-Tags und `{{ … }}` müssen wie im
Original sein, sonst wird der Text abgelehnt. Fehlende Texte erscheinen auf Englisch, sonst auf Deutsch. Die mitgelieferten Sprachen
liegen in `app/i18n/`.
- Zurück auf eine Version vor 1.18.0: die Dateien aus `config/json-backup/` zurück nach `config/` legen.

## Hinweis auf neue Versionen (seit 1.34.0)
MirrorSync fragt regelmäßig (Standard: einmal pro Stunde) bei GitHub (`api.github.com`, Repo `DerMilderJoghurt/mirrorsync`) nach, ob es eine
neuere Version gibt. Wenn ja, steht unten links unter der Versionsnummer „⬆ vX.Y.Z verfügbar“, ein Klick öffnet das
Release mit allen Änderungen. Übertragen wird dabei nur die eigene Versionsnummer.

- Ein- und ausschalten unter **Einstellungen → Wartung → Updates**, dort auch „Jetzt prüfen“ (prüft sofort, ohne Eingaben zu speichern; seit 1.47.0 getrennt von „Speichern“) und
  wann zuletzt geprüft wurde. Den **Abstand** stellst du dort ebenfalls ein: Zahl eingeben, Minuten oder Stunden
  wählen (5 Minuten bis 720 Stunden, Standard 1 Stunde). Aktualisiert wird nur, wenn du das Selbst-Update nutzt (siehe unten), sonst bleibt das bei dir.
- API/MCP: `GET /api/v1/update` (`get_update`), `POST /api/v1/update/check` (`check_update`),
  `PATCH /api/v1/settings/update` mit `{"update_check": false}` und/oder `{"update_interval": 120}` (Minuten)
  (`update_update_settings`); `/status` enthält `update` mit `interval_minutes`.
- **Benachrichtigung bei neuer Version** (seit 1.46.0): unter Einstellungen → Wartung → Updates „Benachrichtigung
  schicken, wenn eine neue Version verfügbar ist“ anhaken und optional die Kanäle wählen (keiner = alle
  eingeschalteten). Je neue Version kommt genau eine Nachricht. Den Text änderst du unter Benachrichtigungen →
  Texte der Benachrichtigungen („Neue MirrorSync-Version verfügbar“, Variablen `{neu}`, `{url}`,
  `{veroeffentlicht}`). API/MCP: `update_notify` und `update_notify_channels` bei `update_update_settings`.
- Ein anderes Repo (z. B. ein eigener Fork) lässt sich per `UPDATE_REPO=besitzer/repo` einstellen.

## Selbst-Update über den Docker-Socket (seit 1.42.0, optional)
MirrorSync kann sich selbst aktualisieren, wenn du den Docker-Socket in den Container einbindest:

```yaml
    volumes:
      - ./config:/config
      - ./logs:/logs
      - /var/run/docker.sock:/var/run/docker.sock   # optional: Selbst-Update
```

> **Sicherheit:** Wer den Docker-Socket hat, hat volle Kontrolle über alle Container auf dem Host (praktisch
> Root-Rechte). Binde ihn nur ein, wenn du das willst, und gib das Recht „MirrorSync aktualisieren“ nur Admins.
> Ohne Socket ist die Funktion ausgeschaltet und du aktualisierst wie bisher (Dockhand, Portainer,
> `docker compose pull && docker compose up -d`).

- **Jetzt aktualisieren:** unten links beim Hinweis „⬆ vX.Y.Z verfügbar“ und unter **Einstellungen → Wartung →
  Updates**. Optional **automatisch einmal am Tag** ab einer Uhrzeit. Läuft gerade eine Aufgabe, wartet
  das Update, bis sie fertig ist.
- **So läuft es ab:** MirrorSync holt das Image neu (derselbe Name und Tag wie beim laufenden Container, z. B.
  `:latest`). Ist es neuer, startet ein kurzlebiger Hilfs-Container aus dem neuen Image. Er stoppt den alten
  Container, legt einen neuen mit **genau denselben Einstellungen** an (Name, Ports, Volumes, Umgebungsvariablen,
  Netzwerke mit fester IP und MAC-Adresse, Neustart-Regel, Labels) und startet ihn. Die Labels von Docker Compose
  bleiben erhalten und werden angepasst, daher erkennen `docker compose`, Dockhand und Portainer den Container
  weiter als ihren und legen ihn nicht noch einmal neu an. Umgebungsvariablen, die aus dem Image stammen (z. B.
  die Python-Version), kommen aus dem neuen Image, alles aus deiner Compose-Datei bleibt.
- **Rollback:** Antwortet die neue Version nicht innerhalb von 2 Minuten auf `/health` oder beendet sie sich, wird
  sie entfernt und die bisherige läuft wieder. Ergebnis und Ablauf stehen in der GUI, im Audit-Log
  („Update gestartet / abgeschlossen / fehlgeschlagen“) und in `config/selfupdate.json`.
- **Voraussetzungen:** Das Image muss aus einem Registry kommen (`image: ghcr.io/dermilderjoghurt/mirrorsync:latest`).
  Mit `build: .` gebaute Images kann MirrorSync nicht neu holen. Mit festem Versions-Tag (`:1.54.0`) wird nur dieser
  Tag neu geholt. `/config` muss als Volume oder Ordner eingebunden sein (ist es in der Beispiel-Compose).
- **Recht:** `system.update` („MirrorSync aktualisieren“, Admins haben es automatisch). Automatik und Uhrzeit
  ändern braucht `system.settings`.
- **API/MCP:** `GET /api/v1/update/self` (`get_self_update`), `POST /api/v1/update/apply` (`self_update`),
  `PATCH /api/v1/settings/update` mit `selfupdate_auto` und `selfupdate_time` (`update_update_settings`).

## Windows (seit 1.60.0)
MirrorSync läuft auch direkt unter Windows 10/11 (64 Bit), ohne Docker. Python und `rclone.exe` sind dabei. Die
Oberfläche öffnet sich im Browser, ein Symbol unten rechts bietet Öffnen, Einstellungen, Neu starten und Beenden. Beide
Dateien liegen im [neuesten Release](https://github.com/DerMilderJoghurt/mirrorsync/releases/latest):

- **Installer** `MirrorSync-<Version>-windows-installer.exe`: Doppelklick, Sprache wählen, fertig. Installiert für
  alle Benutzer nach `C:\Program Files\MirrorSync` (Windows fragt nach Adminrechten), mit Startmenü-Eintrag und auf
  Wunsch Desktop-Symbol und „Mit Windows starten“. Einstellungen, Aufgaben und Logs liegen für den ganzen PC unter
  `C:\ProgramData\MirrorSync`; MirrorSync läuft pro PC einmal. Einen neueren Installer ausführen = aktualisieren (still
  mit `/S`). Deinstallieren unter Windows-Einstellungen → Apps (fragt, ob auch die Daten gelöscht werden sollen).
- **Portabel** `MirrorSync-<Version>-windows-portable.zip`: in einen beschreibbaren Ordner entpacken (nicht unter
  `C:\Program Files`), z. B. `C:\MirrorSync` oder ein USB-Stick, und `MirrorSync.exe` starten. Die Daten liegen im
  Unterordner `data`.

Einstellungen → Windows: mit Windows starten, im Netzwerk erreichbar (Standard: nur dieser PC), Port. Updates gehen in
beiden Varianten aus MirrorSync heraus. Die Dateien sind nicht signiert, SmartScreen warnt beim ersten Start („Weitere
Informationen“ → „Trotzdem ausführen“). Selbst bauen (auch unter Linux): `pip install ziglang`, NSIS installieren
(`apt install nsis`), dann `python windows/build_windows.py`.

## Android-App (seit 1.40.0)
Im GitHub-Repo liegt unter `android/` eine kleine Android-App (ab Android 7): die MirrorSync-Weboberfläche ohne
Browserleiste, mit eigenem Symbol und Benachrichtigungen. Weil sie die normale Weboberfläche zeigt, ist jede neue
MirrorSync-Funktion sofort in der App.

- **Installieren:** `MirrorSync-<Version>-android.apk` aus dem [neuesten Release](https://github.com/DerMilderJoghurt/mirrorsync/releases/latest)
  auf dem Handy laden und öffnen (einmalig „Unbekannte Apps installieren“ für Browser oder Dateimanager erlauben).
  Updates: neuere APK einfach drüber installieren, Einstellungen und Anmeldung bleiben.
- **Erster Start:** die Adresse eingeben, die du auch im Browser nutzt, z. B. `https://sync.example.com` oder
  `http://192.168.1.50:8080`. Später ändern über die Zurück-Taste auf der Startseite, den Fehlerbildschirm oder
  langes Drücken auf das App-Symbol → „Server & Benachrichtigungen“.
- **Passkeys** in der App brauchen wie im Browser HTTPS mit Domainnamen, eine aktuelle „Android System WebView“
  und Google-Play-Dienste. Android prüft `https://<deine Domain>/.well-known/assetlinks.json`, das MirrorSync selbst
  ausliefert. Google holt diese Datei aus dem Internet, sie muss also von außen erreichbar sein (Reverse-Proxy,
  kein Geo-Blocking für diesen Pfad). Im Browser angelegte Passkeys gehen auch in der App und umgekehrt.
  Klappt es nicht, geht Passwort + 2FA immer.
- **Benachrichtigungen:** standardmäßig an für fehlgeschlagene Läufe, wahlweise auch für erfolgreiche und
  abgebrochene. Die App fragt im Hintergrund `GET /api/v1/jobs` ab (alle 15 Min. bis 6 Std., Android verschiebt
  das evtl. etwas). Sie nutzt die Anmeldung der App, beim Anmelden „Angemeldet bleiben“ ankreuzen. Robuster: einen
  API-Key mit einer Rolle eintragen, die Aufgaben sehen darf.
- **Selbst bauen:** `cd android && ./gradlew assembleRelease` (JDK 17, Android SDK). Mit eigenem Schlüssel
  signiert: dessen SHA-256-Fingerabdruck am Server über `MIRRORSYNC_ANDROID_CERTS=AB:CD:…` eintragen, damit
  Passkeys weiter gehen.

## Update auf eine neue Version
```bash
docker compose pull && docker compose up -d
```
Mit `docker run`: `docker pull ghcr.io/dermilderjoghurt/mirrorsync:latest`, Container entfernen und mit
demselben Befehl neu starten. `config/` und `logs/` bleiben erhalten. Die laufende Version steht unten in der
GUI und unter `/health`.

## Hinweise
- **Spiegeln löscht im Ziel.** Ziel nie auf einen Ordner mit anderen wichtigen Daten zeigen lassen.
- Der Lösch-Schutz (Standard 500) bricht nach N Löschungen ab. Bis dahin Gelöschtes ist weg,
  außer die Versionierung ist an. Für wichtige Daten Versionierung einschalten.
- SSH-Schlüssel statt Passwort: Schlüssel nach `./config/` legen und im SFTP-Speicherort
  `/config/id_ed25519` eintragen.
- Dienste mit Browser-Login (OneDrive, Google Drive, Dropbox, pCloud …): Nach dem Anlegen zeigt die GUI
  den Befehl `rclone authorize "<dienst>"`. Den einmal auf einem PC mit Browser ausführen (rclone von
  rclone.org/downloads entpacken), anmelden und das ausgegebene Token in die GUI einfügen. Abgebrochene
  oder abgelaufene Anmeldungen per Knopf „Anmelden“ neu starten.
- crypt: Erst den eigentlichen Speicherort anlegen (z. B. `nas`), dann einen crypt-Speicherort mit
  `remote = nas:verschluesselt` und Passwort. Im Job dann den crypt-Namen als Ziel verwenden.
- Beim Bearbeiten Passwortfelder leer lassen, dann bleibt das gespeicherte Passwort erhalten.
- Daten liegen in `./config` (Datenbank `mirrorsync.db`, Speicherorte `rclone.conf`) und `./logs` (Lauf-Logs).
- Die GUI nur im Heimnetz betreiben oder hinter einen Reverse-Proxy mit HTTPS stellen.
- Enthalten sind nur Alpine Linux mit Python 3.15, rclone 1.76 und wenige Python-Pakete (`app/requirements.txt`),
  kein PHP und kein Node.js. Auf GitHub prüft Dependabot jede Woche auf neue Versionen, und Trivy scannt jedes
  Image auf bekannte Schwachstellen (Ergebnisse unter „Security“ im Repo).
