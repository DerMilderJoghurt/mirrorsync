"""Hilfe: Erklaerung aller Einstellungen in MirrorSync, durchsuchbar (Seite /help, API/MCP get_help).

Texte sind deutsch (Quellsprache) und werden ueber die i18n-Kataloge uebersetzt. Markierung im Text:
`code` und **fett**. Beispiel-Code (Feld "code") wird nicht uebersetzt; {base} wird durch die Adresse ersetzt.
"""
import html
import re

# (id, Symbol, Titel, Seite, [(Titel, Text[, Code]), ...])
SECTIONS = [
    ("start", "🚀", "Erste Schritte", "/", [
        ("So funktioniert MirrorSync",
         "MirrorSync spiegelt Ordner mit rclone von einer Quelle in ein Ziel, z. B. von Server A auf Server B. Zuerst "
         "legst du unter **Speicherorte** die Server oder Clouds an, dann unter **Aufgaben** eine Aufgabe mit Quelle, "
         "Ziel und Startzeit. Ein **Testlauf** zeigt, was passieren würde, ohne etwas zu ändern."),
        ("Seitenleiste",
         "Dashboard, Aufgaben, Zeitpläne, Speicherorte, Dateien, Statistik, Audit-Log und Einstellungen. Was du siehst, "
         "hängt von den Rechten deiner Rolle ab. Die Seitenleiste lässt sich mit dem Pfeil einklappen; das merkt sich "
         "MirrorSync pro Benutzer."),
        ("Rechte",
         "Jede Aktion hat ein eigenes Recht (z. B. `jobs.run` zum Starten). Fehlt ein Recht, ist das Feld ausgegraut "
         "oder der Knopf fehlt. Rechte vergibst du unter Einstellungen → Rollen."),
        ("Hilfe durchsuchen",
         "Gib oben einen Begriff ein, z. B. „Löschwarnung“, „Cron“ oder „Uptime Kuma“. Die Hilfe zeigt alle passenden "
         "Einträge. Über **❓ Hilfe** in den Einstellungen und in der Aufgabe kommst du jederzeit hierher."),
        ("Einstellungen finden",
         "Die Einstellungen haben links eine Leiste mit vier Gruppen: **Benutzer & Rechte** (Benutzer, Rollen, Gruppen), "
         "**Sicherheit** (Zugriff, API), **System** (Allgemein, Benachrichtigungen, Sicherung) und **Persönlich** (Mein "
         "Konto, Hilfe). Das **Suchfeld** darüber springt direkt zur passenden Einstellung, z. B. „2FA“, „Bandbreite“ "
         "oder „Passkeys“; mit `/` springst du ins Suchfeld, mit den Pfeiltasten und Enter wählst du einen Treffer. Am "
         "Handy stehen die Seiten als Knöpfe zum Wischen über dem Inhalt."),
        ("Einrichtungs-Assistent",
         "Beim ersten Start ohne Aufgaben führt der Assistent Schritt für Schritt durch: Speicherort anlegen, erste Aufgabe "
         "mit Quelle, Ziel und Startzeit, Benachrichtigung und ein Testlauf. Jeder Schritt lässt sich überspringen; später "
         "startest du ihn über **🧭 Einrichtungs-Assistent** in der leeren Übersicht oder unter `/welcome`."),
        ("Meldungen wegklicken",
         "Meldungen wie „Aufgabe entfernt.“ oder „Gespeichert“ oben auf der Seite lassen sich mit dem **×** rechts "
         "schließen."),
    ]),
    ("job", "📋", "Aufgabe: Art, Quelle und Ziel", "/job/new", [
        ("Reiter und Zusammenfassung",
         "Die Aufgabe ist in Reiter aufgeteilt: **Grundlagen** (Art, Quelle und Ziel, Start), **Filter** (Ausschlüsse), "
         "**Verhalten** (Optionen, Bandbreite, Zeitfenster), **Prüfen & schützen** (mit Verschlüsselung), "
         "**Benachrichtigungen** und **Erweitert** (Skripte, Snapshot, Wake-on-LAN, Sichtbar für). Ein Abzeichen am "
         "Reiter zeigt, ob dort etwas eingestellt ist, z. B. „3 Regeln“ oder „2 aktiv“. „Alle anzeigen“ zeigt alles "
         "untereinander. Oben steht immer eine Zusammenfassung mit Quelle, Ziel, Start und den wichtigsten Schutzfunktionen."),
        ("Speichern und testen",
         "Die Leiste mit **Speichern** bleibt beim Scrollen unten. **Speichern und testen** speichert und startet gleich "
         "einen Testlauf (es wird nichts kopiert oder gelöscht); danach siehst du das Log. Braucht das Recht `jobs.run`."),
        ("Name", "Frei wählbarer Name der Aufgabe. Er erscheint in der Übersicht, in Benachrichtigungen und im Health-Check."),
        ("Spiegeln (Einweg)",
         "Das Ziel wird an die Quelle angeglichen: Neues und Geändertes wird kopiert, was in der Quelle fehlt, wird im "
         "Ziel gelöscht (rclone sync). Die Quelle wird nie verändert."),
        ("Zwei-Wege-Sync",
         "Änderungen und Löschungen auf beiden Seiten werden übertragen (rclone bisync). Braucht das Recht `jobs.twoway`. "
         "Der erste Lauf führt beide Seiten zusammen, ohne zu löschen. Bricht er ab, hilft **Neu zusammenführen**."),
        ("Wenn eine Datei auf beiden Seiten geändert wurde",
         "Nur beim Zwei-Wege-Sync: die neuere Datei gewinnt, Seite A oder Seite B gewinnt, oder beide bleiben erhalten "
         "(die andere bekommt einen Zusatz im Namen)."),
        ("Löschschutz (Zwei-Wege)",
         "Würde ein Zwei-Wege-Lauf mehr als diesen Prozentsatz der Dateien löschen, bricht er ab. Schutz vor einer "
         "versehentlich geleerten Seite."),
        ("Quelle",
         "Ordner, der gespiegelt wird: ein Speicherort mit Pfad (`NAS:fotos`) oder ein Ordner im Container (`/data`). "
         "**Durchsuchen** öffnet den Datei-Browser. Ist die Quelle eine einzelne Datei, wird daraus automatisch der "
         "Elternordner mit dieser Datei als Auswahl."),
        ("Nur diese Dateien und Ordner",
         "Leer = der ganze Quellordner. Sonst werden nur die gewählten Einträge gespiegelt (eine Zeile pro Eintrag, "
         "relativ zur Quelle). Alles andere im Ziel bleibt unberührt."),
        ("Ziel",
         "Ordner, der an die Quelle angeglichen wird. Achtung: Was im Ziel liegt und nicht in der Quelle, wird beim "
         "Spiegeln gelöscht. Fehlt der Ordner, wird er angelegt."),
        ("Quellordner selbst mitkopieren",
         "Im Ziel entsteht ein Ordner mit dem Namen der Quelle (z. B. `/backup/fotos` statt der Inhalte direkt in "
         "`/backup`). Geht nicht, wenn die Quelle die oberste Ebene eines Speicherorts ist."),
        ("Vorschau der Ordnerstruktur",
         "Zeigt vor dem Speichern, wie das Ziel nach dem nächsten Lauf aussieht: neu, geändert, gelöscht, gleich. "
         "**Ergebnis im Browser öffnen** zeigt dasselbe als eigene Seite. Es wird nichts kopiert. Recht `jobs.preview`."),
        ("Sichtbar für",
         "Wer die Aufgabe sehen darf: alle oder nur bestimmte Benutzer, Gruppen und API-Keys. Admins sehen immer alles."),
        ("Mehrere Ziele",
         "Unter **Ziel** → **Weitere Ziele** fügst du mit **＋ Ziel hinzufügen** bis zu 10 zusätzliche Ziele hinzu, jedes mit "
         "**Durchsuchen** wie bei Quelle und Ziel. Pro Ziel: an/aus (ohne Löschen), **Quellordner selbst mitkopieren** (im "
         "Ziel entsteht ein Ordner mit dem Namen der Quelle), eigene Filter zusätzlich zu den Ausschlüssen der Aufgabe und "
         "⧉ Kopieren. Die Reihenfolge änderst du per Ziehen oder mit ↑↓; **gleichzeitig** spiegelt alle weiteren Ziele "
         "parallel statt nacheinander. Prüflauf, Löschwarnung und Snapshot gelten für das Hauptziel. Nur bei Spiegeln ohne "
         "Verschlüsselung."),
        ("Status pro Ziel",
         "In der Übersicht und im Log zeigt jedes Ziel ein eigenes Kästchen mit ✓ oder ✗. Ist nur ein Teil fehlgeschlagen, "
         "startet **↻ Nur fehlgeschlagene Ziele** genau diese neu, ohne die erfolgreichen noch einmal zu spiegeln."),
        ("Aus FreeFileSync importieren",
         "**📥 Import** in der Übersicht liest eine `.ffs_batch`- oder `.ffs_gui`-Datei. Jedes Ordnerpaar wird ein "
         "Vorschlag mit Name, Quelle, Ziel, Vergleich, Ausschlüssen, Größenfilter und Versionierung. Windows-Pfade wie "
         "`\\\\NAS\\daten` ordnest du über **Pfad-Ersetzungen** einem Speicherort zu (z. B. `\\\\NAS\\daten = NAS:daten`). "
         "Danach Paare auswählen, Startart wählen und anlegen. Zwei-Wege-Paare werden als Zwei-Wege-Sync angelegt."),
    ]),
    ("trigger", "🕒", "Start, Zeitplan und Zeitfenster", "/schedules", [
        ("Zu einer Uhrzeit",
         "Startet nach Zeitplan: Uhrzeit mit Wochentagen, Intervall oder ein Cron-Ausdruck (`Minute Stunde Tag Monat "
         "Wochentag`, z. B. `0 3 * * *` = täglich 03:00). Vorlagen füllen den Ausdruck aus. Zeitzone siehe Anzeige."),
        ("Nach einer anderen Aufgabe",
         "Startet, sobald eine andere Aufgabe fertig ist, wahlweise **nur bei Erfolg** oder **immer**. So entstehen "
         "Ketten. Schleifen verhindert MirrorSync."),
        ("Fortlaufend (Live)",
         "Prüft alle paar Minuten, ob sich in der Quelle etwas geändert hat, und gleicht dann ab. **Wie Spiegeln** "
         "übernimmt auch Löschungen, **Schnell** kopiert nur Neues und Geändertes. Dazu optional regelmäßig ein voller "
         "Abgleich (Uhrzeit, Intervall oder Cron), damit auch Löschungen ankommen."),
        ("Nur manuell", "Die Aufgabe startet nur per Knopf, API oder MCP."),
        ("Automatischen Start aktivieren",
         "Ausgeschaltet startet die Aufgabe weder per Zeitplan noch per Kette oder Live, nur noch von Hand."),
        ("Aufgabe pausieren",
         "Pausiert bis zu einem Zeitpunkt oder unbefristet. In einer Kette wird eine pausierte Aufgabe entweder "
         "übersprungen (die Kette läuft weiter) oder die Kette stoppt hier. Schnell pausieren geht auch in der Übersicht."),
        ("Zeitfenster",
         "Die Aufgabe läuft nur zwischen zwei Uhrzeiten an den gewählten Tagen (auch über Mitternacht). Ein Start "
         "außerhalb wartet, bis das Fenster aufgeht. Endet das Fenster während eines Laufs: bis zum Ende durchlaufen "
         "lassen, anhalten und im nächsten Fenster weitermachen oder anhalten bis zum nächsten regulären Start."),
        ("Seite Zeitpläne",
         "Zeigt alle Aufgaben nach Art des Starts mit Wochenplan, nächsten Starts und Ketten. Von dort aus lassen sich "
         "Zeiten direkt ändern."),
        ("Wochenansicht",
         "Die **📆 Wochenansicht** auf der Seite Zeitpläne zeigt alle festen Startzeiten als Kalender. Einen Eintrag ziehst du "
         "an eine andere Uhrzeit (in 15-Minuten-Schritten) oder auf einen anderen Tag; der Zeitplan wird sofort gespeichert "
         "(Recht `jobs.edit`). Bei Zeitplänen mit mehreren Tagen wird nur der gezogene Tag verschoben."),
        ("Aufgaben-Gruppen",
         "Unter **🗂 Gruppen** in der Übersicht fasst du mehrere Aufgaben zusammen, z. B. „Alles Fotos“, und startest sie "
         "gemeinsam: nacheinander (optional bei Fehler anhalten) oder gleichzeitig, als Testlauf oder mit eigenem Zeitplan "
         "(Cron). Die Gruppen erscheinen als Startknöpfe über der Aufgabenliste. Recht `jobs.groups` zum Anlegen, `jobs.run` "
         "zum Starten."),
    ]),
    ("options", "⚙️", "Aufgabe: Ausschlüsse und Optionen", "/job/new", [
        ("Ausschlüsse",
         "Ordner, Dateien oder Muster, die nicht gespiegelt werden, eine Zeile pro Eintrag: `/Temp/` (Ordner), "
         "`*.tmp` (Muster), `Thumbs.db`. Mit dem Knopf wählst du Ordner direkt aus der Quelle."),
        ("Im Ziel nichts löschen",
         "Kopiert nur Neues und Geändertes (rclone copy). Was in der Quelle gelöscht wird, bleibt im Ziel."),
        ("Ausgeschlossenes auch im Ziel löschen",
         "Ausgeschlossene Dateien, die schon im Ziel liegen, werden dort entfernt. Sonst bleiben sie unberührt."),
        ("Papierkorb/Versionierung",
         "Gelöschte und überschriebene Dateien werden nach `<ziel>.versions/<datum>` verschoben statt gelöscht. "
         "**Versionen behalten** begrenzt die Anzahl der Stände, **Höchstens so alt** das Alter in Tagen (leer = "
         "unbegrenzt). Ältere Stände werden nach jedem Lauf entfernt."),
        ("Änderung erkennen an",
         "**Standard**: Größe und Änderungszeit. **Nur Größe**: schnell, für Speicher ohne verlässliche Zeiten. "
         "**Prüfsumme**: am genauesten, liest aber alle Dateien. **Tolerant**: wie Standard, Zeitabweichungen bis zur "
         "Toleranz (Sekunden) zählen nicht (z. B. FAT, SMB)."),
        ("Tempo",
         "Wie viele Dateien gleichzeitig übertragen werden: schonend, normal, schnell oder maximal. Schonend belastet "
         "Netz und Server am wenigsten."),
        ("Immer nur Testlauf", "Jeder Lauf ist ein Testlauf: Das Log zeigt, was passieren würde, verändert wird nichts."),
        ("Max. Löschungen pro Lauf",
         "Würden mehr Dateien gelöscht, bricht der Lauf ab, bevor etwas gelöscht wird. Leer = keine Grenze."),
        ("Zusätzliche rclone-Optionen",
         "Weitere Schalter für rclone, z. B. `--transfers 8`. Nur mit dem Recht `jobs.advanced`."),
        ("Optionen, die das Recht „Skripte“ brauchen",
         "Manche Optionen von rclone, rsync und restic starten Befehle oder betreffen andere Dateien. Wer das Recht `jobs.scripts` nicht hat, kann nur die üblichen Optionen eintragen (Tempo, Zeitlimits, Vergleich, Filter, Log). Bereits gespeicherte Optionen bleiben erhalten und laufen weiter."),
        ("Bandbreite der Aufgabe",
         "Standard (aus den Einstellungen), eigenes Limit oder unbegrenzt. Ein Limit kann nach Uhrzeit und Wochentag "
         "unterschiedlich sein, z. B. tagsüber 5 MB/s, nachts frei."),
        ("Benachrichtigungen der Aufgabe",
         "Standard übernimmt die Einstellungen. **Eigene** legt fest, wann (immer, nur bei Fehler, nie) und über welche "
         "Kanäle diese Aufgabe meldet, mit eigenen Empfängern, eigenem Telegram-Bot oder eigenen Apprise-URLs. Recht "
         "`jobs.notify`."),
        ("Eigene Texte für diese Aufgabe",
         "Überschreibt die Texte der Benachrichtigungen nur für diese Aufgabe, mit Platzhaltern wie `{job}` oder "
         "`{status}`."),
        ("Umbenennungen erkennen",
         "Unter **Verhalten** → **Optionen**: Wird eine Datei in der Quelle umbenannt oder verschoben, benennt MirrorSync "
         "sie im Ziel nur um, statt sie neu zu kopieren und die alte zu löschen (rclone `--track-renames`). **Über "
         "Prüfsumme** ist sicher, **über Größe und Änderungszeit** passt für Speicher ohne Prüfsummen (z. B. SMB, "
         "verschlüsselt). Gilt beim Spiegeln, nicht bei Zwei-Wege-Sync."),
        ("Größenfilter",
         "Im Reiter **Filter**: Dateien unter einer Mindestgröße oder über einer Höchstgröße auslassen, z. B. `1K` oder "
         "`4G` (Einheiten B, K, M, G, T). Ausgelassene Dateien werden im Ziel nicht gelöscht, außer „Ausgeschlossene "
         "Dateien im Ziel löschen“ ist an."),
        ("Priorität",
         "Unter **Verhalten** → **Optionen**: hoch, normal oder niedrig. Bestimmt die Reihenfolge in der Warteschlange, "
         "wenn die Zahl gleichzeitiger Läufe begrenzt ist."),
    ]),
    ("protect", "🛡", "Aufgabe: Prüfen und schützen", "/job/new", [
        ("Prüflauf nach dem Sync",
         "Vergleicht Quelle und Ziel Datei für Datei (aus, nach jedem Lauf, täglich, wöchentlich). Abweichungen machen "
         "den Lauf zum Fehler und stehen im Log. **Vergleich**: automatisch (Prüfsumme, wenn beide Seiten sie können), "
         "nur Größe oder Herunterladen (liest alles, sehr gründlich). Im Log startet **🔎 Jetzt prüfen** einen Prüflauf."),
        ("Wiederherstellungs-Test",
         "Holt ein paar zufällige Dateien aus dem Ziel zurück (bei Verschlüsselung entschlüsselt) und vergleicht sie Byte "
         "für Byte mit der Quelle: nach einem erfolgreichen Lauf (jedes Mal, wöchentlich, monatlich) oder mit **eigenem "
         "Zeitplan** täglich, wöchentlich, monatlich, quartalsweise, halbjährlich oder jährlich, mit Uhrzeit und Wochentag "
         "bzw. Tag im Monat. Statt zufälliger Dateien lässt sich ein **bestimmter Ordner** prüfen (zufällige oder alle "
         "Dateien darin). **Benachrichtigung**: wie die Aufgabe, nie, nur bei Fehler, bei Warnung oder immer. "
         "Einstellbar: Anzahl Dateien und größte Datei in MB. Ein Fehler macht den Lauf zum Fehler und löst die "
         "Benachrichtigung aus; das Ergebnis steht im Verlauf (♻), in Health, Metriken und Wochenbericht. Im Log startet "
         "**♻ Wiederherstellung testen** den Test von Hand (Recht `jobs.run`)."),
        ("Lösch-Vorschau beim Speichern",
         "Würden nach einer Änderung an Quelle, Ziel oder Filtern Dateien im Ziel gelöscht, zeigt MirrorSync vor dem "
         "Speichern eine Liste mit Anzahl und Größe. Du speicherst trotzdem oder brichst ab. Ausschaltbar unter "
         "Einstellungen → Allgemein → Läufe."),
        ("Löschwarnung",
         "Würde ein Lauf mehr als X % der Dateien im Ziel löschen (ab einer Mindestanzahl), hält er an und wartet auf "
         "**Freigabe** (Recht `jobs.approve`). Schutz vor Ransomware oder einer leeren Quelle. Leer = aus."),
        ("Speicher am Ziel prüfen",
         "Vor dem Lauf prüfen, ob genug Platz frei ist (laut Testlauf benötigte Menge plus Mindestwert in GB). "
         "**Warnen** meldet und läuft trotzdem, **Lauf nicht starten** bricht vorher ab."),
        ("Bei Fehler neu versuchen",
         "Minuten bis zum nächsten Versuch, z. B. `5, 15, 60` (höchstens 10). Nur bei Netzwerkfehlern oder bei jedem "
         "Fehler. Gemeldet wird erst, wenn auch der letzte Versuch scheitert."),
        ("Ordner mit .nosync überspringen",
         "Liegt in einem Ordner der Quelle eine Datei `.nosync`, wird er samt Unterordnern ausgelassen. Was davon schon "
         "im Ziel liegt, bleibt dort."),
        ("Überfällig nach (Stunden)",
         "Für den Health-Check: Ist der letzte Lauf älter, gilt die Aufgabe als überfällig. Leer = aus dem Zeitplan "
         "berechnet."),
    ]),
    ("encrypt", "🔒", "Aufgabe: Ziel verschlüsseln", "/job/new", [
        ("Ziel verschlüsseln",
         "MirrorSync legt einen verschlüsselten Speicherort (rclone crypt) über das Ziel. Darin liegen die Dateien im "
         "Ordner `data`, der Papierkorb in `data.versions`; im Ziel selbst sieht man nur verschlüsselte Namen und "
         "Inhalte. Recht `jobs.encrypt`. Nicht mit dem Zwei-Wege-Sync."),
        ("Passwort",
         "Mindestens 8 Zeichen, zweimal eingeben und bestätigen, dass es sicher aufbewahrt ist. **Ohne Passwort sind die "
         "Daten verloren.** Es lässt sich später nicht ändern und wird nie angezeigt. Ein eingegebenes Passwort prüft "
         "MirrorSync beim Speichern."),
        ("Dateinamen und Ordnernamen",
         "Dateinamen verschlüsseln (empfohlen), nur verschleiern oder lesbar lassen; Ordnernamen optional. Ein zweites "
         "Passwort (Salt) erhöht die Sicherheit. Alles nur beim ersten Einschalten wählbar."),
        ("Ausschalten",
         "Der nächste Lauf spiegelt wieder unverschlüsselt. Der verschlüsselte Speicherort `msenc_…` bleibt unter "
         "Speicherorte erhalten, die Daten bleiben damit lesbar."),
    ]),
    ("scripts", "🧰", "Aufgabe: Skripte, Snapshot und Wake-on-LAN", "/job/new", [
        ("Skripte vor und nach dem Lauf",
         "Shell-Befehle im Container oder per SSH auf einem SFTP-Speicherort, mit Zeitlimit. Variablen `MS_JOB_NAME`, "
         "`MS_SOURCE`, `MS_DEST`, `MS_RUN_ID`, danach `MS_STATUS`. Scheitert das Skript davor: Lauf abbrechen oder "
         "trotzdem spiegeln. Das Skript danach läuft immer, nur bei Erfolg oder nur bei Fehler. Recht `jobs.scripts`."),
        ("SSH-Schlüssel des Servers",
         "Beim ersten Verbinden merkt sich MirrorSync den Schlüssel des Servers und prüft ihn danach bei jedem Skript. Meldet sich der Server mit einem anderen, startet das Skript nicht. Nach einer Neuinstallation den Speicherort öffnen und speichern, dann gilt der neue Schlüssel. Steht im Speicherort `known_hosts_file = none`, wird trotzdem verbunden und im Log darauf hingewiesen."),
        ("Snapshot am Ziel",
         "Nach jedem erfolgreichen Lauf ein Snapshot: ZFS (Dataset), Btrfs (Subvolume und Ordner für Snapshots) oder "
         "eigener Befehl mit `{name}`, `{date}`, `{job}`, `{dest}`. Optional mit `sudo -n` und „nur die letzten N "
         "behalten“."),
        ("Wake-on-LAN",
         "Weckt den Zielserver vor dem Lauf (MAC-Adresse, Broadcast, Port) und wartet, bis er erreichbar ist (Host:Port "
         "oder der Speicherort). Danach kann ihn ein Befehl per SSH wieder schlafen legen."),
    ]),
    ("runs", "▶️", "Läufe, Logs, Papierkorb und Statistik", "/", [
        ("Start, Test, Stopp",
         "**Start** spiegelt sofort, **Test** zeigt nur, was passieren würde, **Stopp** bricht ab. Laufende Aufgaben "
         "und Kopieraufträge zeigt der Knopf **Aufträge** oben rechts."),
        ("Nur diese Aufgabe",
         "Hat eine Aufgabe Folgeaufgaben (Kette), startet **▶ Nur diese** nur sie selbst. Die Folgeaufgaben laufen danach nicht, auch nicht bei einem neuen Versuch nach einem Fehler. **Start** startet wie bisher die ganze Kette."),
        ("Mehrfachauswahl",
         "**☑ Auswahl** oben rechts blendet links Kästchen ein. Markierte Aufgaben lassen sich gemeinsam starten (auch ohne Folgeaufgaben), testen, prüfen, pausieren, fortsetzen, duplizieren und entfernen, **Logs öffnen** öffnet jedes Log in einem eigenen Tab. Umschalt-Klick markiert einen Bereich. Jede Aktion braucht dasselbe Recht wie einzeln."),
        ("Log",
         "Jeder Lauf hat ein eigenes Log mit Filter (Fehler, Warnungen, kopiert, gelöscht, Hinweise), Suche und Download. "
         "Fehler sind rot, Warnungen gelb markiert. Läuft die Aufgabe, kommen neue Zeilen live dazu, ohne dass die Seite neu lädt."),
        ("Live-Log: Auto-Refresh und Springen",
         "Mit **Auto-Refresh** folgt das Log den neuen Zeilen. Scrollst du nach oben, bleibt es stehen und der Knopf "
         "**⬇ Nach unten springen** zeigt, wie viele neue Zeilen inzwischen gekommen sind. Ein Klick springt ans Ende und "
         "schaltet Auto-Refresh wieder ein. **Zeilenumbruch** schaltet lange Zeilen zwischen umbrechen und waagerecht scrollen um."),
        ("Log durchsuchen und herunterladen",
         "Das Suchfeld hebt Treffer hervor, **nur Treffer** blendet die übrigen Zeilen aus. Die Auswahl daneben zeigt nur "
         "Fehler, nur Warnungen oder beides. **↓ .txt** lädt das ganze Log als Textdatei, auch während der Sync läuft "
         "(Stand von jetzt), oder nur die gerade angezeigten Zeilen."),
        ("Läufe vergleichen",
         "Im Verlauf einer Aufgabe zwei Läufe ankreuzen und **⇆ Zwei Läufe vergleichen** wählen (ohne Auswahl die beiden letzten). "
         "Du siehst Dauer, Datenmenge, kopierte und gelöschte Dateien und Fehler nebeneinander sowie, welche Dateien nur im "
         "einen, nur im anderen oder in beiden Läufen kopiert, gelöscht, umbenannt oder mit Fehler gemeldet wurden. Dateien, "
         "die jedes Mal kopiert werden, ändern sich ständig (z. B. Datenbanken)."),
        ("Laufbericht als PDF",
         "**📄 PDF** im Verlauf oder in einem Lauf erstellt einen Bericht mit Quelle, Ziel, Status, Dauer, Datenmenge, "
         "Fehlern, Warnungen und den Listen kopierter, gelöschter und umbenannter Dateien, z. B. zum Ablegen oder Weitergeben."),
        ("Doppelte Dateien finden",
         "**♊ Doppelte** im Verlauf sucht in Quelle oder Ziel nach Dateien mit gleichem Inhalt (Prüfsumme), gleichem Namen "
         "und gleicher Größe oder nur gleicher Größe, ab einer Mindestgröße. Ergebnis: Gruppen gleicher Dateien und die "
         "mögliche Platzersparnis. Gelöscht wird nichts. Recht `jobs.preview`."),
        ("Warteschlange und Priorität",
         "Ist unter Einstellungen → Allgemein → **Läufe und Kalender** eine Höchstzahl gleichzeitiger Läufe eingestellt, "
         "warten weitere Starts in der Warteschlange (Status „wartet“). Sie starten, sobald ein Platz frei wird: zuerst "
         "hohe, dann normale, dann niedrige Priorität, bei gleicher Priorität nach Startzeit. Stopp nimmt eine wartende "
         "Aufgabe wieder heraus. Live-Runden warten nicht, die nächste Runde holt alles nach."),
        ("Wartungsmodus",
         "**🛠 Wartung** in der Übersicht oder Einstellungen → Wartungsmodus hält alle automatischen Starts an "
         "(Zeitpläne, Live, Ketten, Wiederholungen, Zeitfenster), für eine Dauer, bis zu einem Datum oder bis zum "
         "Beenden. Oben erscheint ein Hinweis mit **Beenden**. Von Hand starten geht weiter, laufende Läufe laufen zu Ende. "
         "Recht `system.maintenance`."),
        ("Tags und Notizen",
         "Im Reiter **Grundlagen** bekommt jede Aufgabe Tags (z. B. „Fotos, NAS“), eine **Notiz** (wofür die Aufgabe da ist) "
         "und den Hinweis **⚠️ Das ist zu beachten**. Über der Übersicht filtern die Tag-Knöpfe die Liste. Die Notiz steht in der "
         "Übersicht (📝), im Log und im Notfallblatt. Der Hinweis erscheint gelb im Log und oben im Formular, als ⚠️ in der "
         "Übersicht und im Notfallblatt; mit **Vor jedem Start von Hand bestätigen** fragt MirrorSync beim Klick auf Start nach. "
         "Zeitpläne und die API starten ohne Nachfrage."),
        ("Papierkorb durchsuchen",
         "Mit Versionierung: gelöschte und überschriebene Dateien nach Name suchen, herunterladen oder in Quelle oder "
         "Ziel zurückholen. Recht `jobs.restore`."),
        ("Platzbedarf",
         "Größte Ordner und Dateien in Quelle oder Ziel zum Durchklicken, dazu die am häufigsten übertragenen Ordner."),
        ("Statistik",
         "Übertragene Daten, Läufe, Fehler und Laufzeit pro Monat und Aufgabe, mit Datenvolumen-Limit (Einstellungen → "
         "Allgemein)."),
        ("Speicherverlauf",
         "**📈 Speicherverlauf** im Log zeigt den Speicherverbrauch jedes Ziels über die Zeit als Diagramm und Tabelle "
         "(mit Änderung in 7 und 30 Tagen). Gemessen wird mit `rclone size`: von Hand, nach jedem erfolgreichen Lauf, "
         "täglich oder wöchentlich (Aufgabe → Prüfen & schützen → Speicherverlauf)."),
        ("Duplizieren und Entfernen",
         "⧉ legt eine ausgeschaltete Kopie der Aufgabe an. Entfernen löscht nur die Aufgabe, Dateien in Quelle und Ziel "
         "bleiben."),
    ]),
    ("remotes", "🗄", "Speicherorte und Dateien", "/remotes", [
        ("Speicherort anlegen",
         "Rund 55 Speicherarten: SMB, SFTP, WebDAV, FTP, S3, B2, Google Drive, OneDrive, Dropbox u. v. m. Der Assistent "
         "fragt die nötigen Angaben ab; bei Clouds mit Browser-Anmeldung (OAuth) führt er Schritt für Schritt durch. "
         "Der Name darf nur Buchstaben, Ziffern, - und _ enthalten."),
        ("Mehrere Speicherorte auf einmal",
         "Mit **☑ Auswahl** mehrere Speicherorte markieren und gemeinsam **testen**, **duplizieren** (als `<name>-kopie`, mit denselben Zugangsdaten) oder **entfernen**."),
        ("Testen", "Prüft die Verbindung und listet die oberste Ebene."),
        ("Nur testen, nicht speichern",
         "Beim Anlegen oder Bearbeiten prüft **🔍 Nur testen, nicht speichern** die Verbindung mit den eingegebenen Daten, "
         "bevor etwas gespeichert wird (Recht `remotes.test`). Bei Clouds mit Browser-Anmeldung geht das erst nach der Anmeldung."),
        ("Bearbeiten und neu anmelden",
         "Beim Bearbeiten ist alles änderbar, aufgeteilt in **Verbindung**, **Anmeldedaten**, **Erweiterte Optionen** und "
         "**Sichtbar für**. Bei abgelaufener Cloud-Anmeldung über **Anmelden** neu anmelden. Passwörter werden nie "
         "angezeigt: leer lassen behält sie, **gespeichertes Passwort entfernen** löscht sie. Ein geleertes Feld wird "
         "entfernt, dann gilt der Standard von rclone."),
        ("Startverzeichnis",
         "Optional: der Ordner, in dem **📂 Durchsuchen** in der Aufgabe und der **Datei-Browser** für diesen Speicherort "
         "beginnen, z. B. `share` bei einer Synology per SFTP oder `volume1/daten`. Mit **📂 Durchsuchen** im Speicherort "
         "wählst du ihn per Ordner-Browser, auch vor dem Speichern mit den gerade eingegebenen Zugangsdaten (Recht "
         "`remotes.browse`). Leer = oberste Ebene wie bisher. Aufgaben ändern sich dadurch nicht, ihre Pfade bleiben "
         "vollständig, und höher liegende Ordner sind weiterhin erreichbar. Über API und MCP: `start_dir` bei "
         "`create_remote` und `update_remote`."),
        ("Umbenennen",
         "Den Namen einfach im Feld ändern. Aufgaben, die den Speicherort als Quelle, Ziel oder SSH-Host verwenden, und "
         "andere Speicherorte, die darauf aufbauen (z. B. Verschlüsselung), werden automatisch auf den neuen Namen "
         "umgestellt."),
        ("Erweiterte Optionen durchsuchen",
         "Die Suche findet Optionen nach Name und Beschreibung (z. B. „timeout“), „nur gesetzte anzeigen“ blendet alles "
         "aus, was auf dem Standard steht."),
        ("Alle Einträge (rclone.conf)",
         "Für Profis: alle gespeicherten Einträge des Speicherorts als Text `schluessel = wert`, auch solche ohne eigenes "
         "Feld. Wird der Text geändert, gilt beim Speichern dieser Text statt der Felder. Gespeicherte Passwörter stehen "
         "als `••••••` da und bleiben so erhalten; ein neu eingetipptes Passwort wird verschleiert gespeichert."),
        ("Speichern und Verbindung testen", "Speichert und prüft gleich danach die Verbindung."),
        ("Duplizieren", "Kopie mit denselben Zugangsdaten unter neuem Namen, z. B. für ein anderes Protokoll."),
        ("Sichtbar für",
         "Wer den Speicherort sehen und in Aufgaben verwenden darf. Rollen können zusätzlich auf einzelne Speicherorte "
         "beschränkt sein."),
        ("Dateimanager (Dateien)",
         "Ein oder zwei Speicherorte nebeneinander: browsen, hoch- und herunterladen, umbenennen, löschen, kopieren und "
         "verschieben, Textdateien bearbeiten, Eigenschaften ansehen. Rechte `files.view`, `files.edit`, "
         "`files.delete`. Das Tempo stellst du unter Einstellungen → Allgemein ein."),
        ("Bildvorschau",
         "Im Dateimanager zeigt **🖼 Vorschaubilder** Bilder (JPG, PNG, GIF, WebP, AVIF, BMP) als Vorschaubilder, ein Klick öffnet "
         "das Bild groß. Ausschalten und Größengrenze unter Einstellungen → Allgemein → Bildvorschau."),
        ("Freigabelinks",
         "Im Dateimanager über **🔗** an einer Datei einen Link erstellen, der eine Stunde bis höchstens die eingestellte "
         "Zahl Tage gilt, optional mit Passwort und begrenzten Downloads. Wer den Link hat, lädt die Datei ohne Anmeldung "
         "herunter; die Zugriffsregeln gelten trotzdem. Unter **Freigabelinks** siehst du Downloads und löschst Links "
         "vorzeitig. Recht `files.share`, jeder Download steht im Audit-Log."),
    ]),
    ("dashboard", "📊", "Dashboard", "/dashboard", [
        ("Kacheln",
         "Jeder Benutzer gestaltet sein Dashboard selbst: Kacheln hinzufügen, verschieben, in Breite (1–12 Spalten) "
         "und Höhe ändern. Es zeigt nur, wofür du Rechte hast."),
        ("Eigene Kacheln",
         "Datenquelle (z. B. Läufe, Datenmenge, Fehler), Darstellung (Zahl, Liste, Torte, Linie, Balken, Tacho, "
         "Kalender, Zeitleiste) und Zeitraum frei kombinieren."),
        ("Tabs", "Mehrere Dashboard-Seiten als Tabs, z. B. „Übersicht“ und „Server B“."),
    ]),
    ("notify", "🔔", "Einstellungen: Benachrichtigungen", "/settings", [
        ("Wann benachrichtigen",
         "Standard für alle Aufgaben: immer, nur bei Fehler oder nie. Jede Aufgabe kann eigene Regeln haben."),
        ("Ruhezeiten",
         "In diesem Zeitraum (z. B. 22:00–07:00, an den gewählten Tagen) meldet MirrorSync nur Fehler und Warnungen "
         "oder gar nichts. Erfolgsmeldungen entfallen."),
        ("Wochenbericht",
         "Regelmäßig ein Bericht über die letzten Tage: Läufe, Fehler, Datenmenge, Hinweise. Tage, Uhrzeit, Zeitraum "
         "und Kanäle wählbar, mit Knopf zum sofortigen Senden."),
        ("Texte der Benachrichtigungen",
         "Titel und Text pro Ereignis (Erfolg, Fehler, Löschwarnung …) mit Platzhaltern, mit Vorschau."),
        ("Webhook",
         "Sendet JSON an eine URL (ntfy, Discord, Slack, Home Assistant, n8n …), Methode wählbar."),
        ("E-Mail (SMTP)",
         "SMTP-Server, Port, Verschlüsselung (z. B. STARTTLS), Benutzer, Passwort, Absender und Empfänger (mehrere "
         "mit Komma)."),
        ("Telegram", "Bot-Token von @BotFather und Chat-ID. Der Token wird nie angezeigt."),
        ("Apprise",
         "Über 100 Dienste mit einer URL pro Zeile, direkt aus MirrorSync oder über einen Apprise-API-Server (Adresse, "
         "optional Konfigurations-Key und Tag)."),
        ("Test und Probe an alle", "Jeder Kanal hat einen Test-Knopf; **Probe an alle Kanäle** prüft alle auf einmal."),
    ]),
    ("language", "🌍", "Einstellungen: Sprache", "/settings/language", [
        ("Vorgabe für alle",
         "Die **Standardsprache** gilt für Benachrichtigungen, Berichte, API-Meldungen und alle ohne eigene Auswahl. Mit "
         "**Oberfläche wie im Browser** sieht jeder die Sprache, die sein Browser bevorzugt. Die Reihenfolge ist: eigene "
         "Auswahl im Konto, Auswahl auf der Anmeldeseite, Browser, Standardsprache. Recht `system.settings`."),
        ("Datum und Uhrzeit",
         "Vier Schreibweisen mit Punkt, Schrägstrich, Bindestrich oder als ISO-Datum, dazu 24 oder 12 Stunden. **Passend zur "
         "Sprache** wählt automatisch. Logs und die API behalten ihr festes Format."),
        ("Eigene Sprachdateien",
         "**↓ JSON** lädt eine Sprache herunter, **leere Vorlage** eine Datei für eine neue Sprache. Werte übersetzen, die "
         "deutschen Texte links nicht ändern, dann hochladen: Die Sprache gilt sofort, ohne neues Image. Die Dateien liegen in "
         "`config/languages` und gehören zur Sicherung. Recht `system.languages`."),
        ("Fehlende Texte und Prüfung",
         "Die Liste zeigt je Sprache Herkunft, Stand in Prozent und die fehlenden Texte. Fehlende erscheinen auf Englisch, sonst "
         "auf Deutsch. Beim Hochladen müssen Platzhalter und HTML wie im Original sein, sonst wird der Text abgelehnt."),
        ("Namen bleiben, wie sie sind",
         "Namen von Aufgaben, Benutzern, Gruppen, Speicherorten und Ordnern werden nie übersetzt, auch wenn sie wie ein Text "
         "der Oberfläche heißen, z. B. „Sicherung“."),
        ("Sprachen per API",
         "`GET /api/v1/languages` zeigt den Stand, `upload_language`, `get_language_file` und `delete_language` verwalten die "
         "Dateien, `set_language` die Vorgabe. Über MCP mit find_functions suchen.",
         "curl -s -H \"Authorization: Bearer msk_…\" \"{base}/api/v1/languages\""),
    ]),
    ("general", "🧩", "Einstellungen: Allgemein", "/settings/general", [
        ("Aufbau der Einstellungen",
         "Die Leiste links ist nach Themen sortiert: **Benutzer & Rechte**, **Sicherheit** (Anmeldung und Sicherheit, "
         "Zugriff, API), **System** (Allgemein, Sprache, Benachrichtigungen, Sicherung), **Wartung** (Wartungsmodus, Updates, "
         "Neustart, Logs), **Monitoring** (Überwachung), **Integrationen** (MQTT, Webhooks, Bot) und **Netzwerk** (Bandbreite). Das Suchfeld oben findet jede Einstellung."),
        ("Dateimanager: Tempo", "Wie schnell Kopieren und Verschieben im Dateimanager laufen."),
        ("Bildvorschau",
         "Vorschaubilder im Dateimanager ein- oder ausschalten und bis zu welcher Dateigröße (Standard 20 MB). Für die "
         "Vorschau wird das Bild vom Speicherort geladen."),
        ("Freigabelinks",
         "Freigabelinks erlauben und die längste Gültigkeit in Tagen (Standard 30). Ausschalten sperrt sofort alle Links. "
         "Die Links nutzen die öffentliche Adresse unter Anmeldung und Sicherheit."),
        ("Gleichzeitige Läufe",
         "Höchstens so viele Aufgaben laufen gleichzeitig (0 = unbegrenzt). Weitere warten in der Warteschlange nach Priorität."),
        ("Kalender",
         "Wie viele Tage der Kalender-Export im Voraus enthält (Standard 14). Den Kalender gibt es unter Zeitpläne → "
         "**📅 Kalender (.ics)** und als Abo unter Mein Konto."),
    ]),
    ("security", "🔐", "Einstellungen: Anmeldung und Sicherheit", "/settings/security", [
        ("Anmeldung und Sicherheit",
         "Konto nach so vielen Fehlversuchen für X Minuten sperren, 2FA erzwingen (aus, für neue oder alle Benutzer) und "
         "über fehlgeschlagene Anmeldungen benachrichtigen."),
        ("Kennwortrichtlinie",
         "Unter **Kennwortrichtlinie** legst du fest, wie lang ein Passwort mindestens sein muss (8 bis 128 Zeichen) und "
         "wie viele **Großbuchstaben**, **Kleinbuchstaben**, **Zahlen** und **Sonderzeichen** es mindestens enthalten muss "
         "(0 = egal). Gilt beim Anlegen eines Benutzers und bei jeder Passwortänderung, auch per API; bestehende Passwörter "
         "bleiben gültig. Unter jedem Passwortfeld steht, was gerade verlangt wird. Per API: `update_security_settings` mit "
         "`pw_min_len`, `pw_min_upper`, `pw_min_lower`, `pw_min_digit`, `pw_min_special`."),
        ("IP-Adresse und Land",
         "Hinter einem Reverse-Proxy (z. B. Nginx Proxy Manager) den Haken setzen, damit die echte IP erkannt wird. Die "
         "Länder-Datenbank (DB-IP Lite) wird automatisch geladen und nach Intervall oder Zeitplan erneuert."),
        ("Passkeys", "Öffentliche Adresse von MirrorSync (z. B. `https://sync.example.de`), nötig für Passkeys."),
        ("Einbetten (iframe)",
         "Zum Schutz gegen Clickjacking darf keine fremde Seite MirrorSync einbetten. Soll MirrorSync z. B. in einem "
         "Home-Assistant-Dashboard (Webseiten-Karte) erscheinen, unter **Einbetten erlauben für** dessen Adresse eintragen "
         "(z. B. `https://ha.example.de:8123`, mehrere mit Leerzeichen, `https://*.example.de` für alle Subdomains). "
         "Per API: `update_security_settings` mit `frame_ancestors`."),
    ]),
    ("maint", "🛠", "Einstellungen: Wartung", "/settings/updates", [
        ("Updates",
         "Regelmäßig nach neuen Versionen suchen und optional benachrichtigen. Der Hinweis erscheint unten in der "
         "Seitenleiste."),
        ("Update-Seite",
         "Oben stehen installierte und neueste Version mit **Jetzt prüfen** und **Jetzt aktualisieren**. Darunter: "
         "Nach Updates suchen, Automatisch aktualisieren (ab einer Uhrzeit an den gewählten Wochentagen), Container-Infos, der Verlauf der letzten Updates und alte Images."),
        ("Selbst aktualisieren",
         "Mit Docker-Socket: Knopf „Jetzt aktualisieren“ oder automatisch einmal am Tag ab einer Uhrzeit, optional das "
         "alte Image danach löschen. **Alte MirrorSync-Images** listet und löscht übrige Images."),
        ("Beim Programmstart",
         "Einstellungen → Updates → **Beim Programmstart**: **Aufgaben sofort starten**, **Erst nach Updates suchen** "
         "(Standard) oder **Erst Updates suchen und installieren**. Die Zeitpläne starten erst nach der Prüfung, meist nach "
         "wenigen Sekunden; mit Installieren spielt MirrorSync die neue Version ein, startet neu und erst danach laufen die "
         "Aufgaben. Installieren braucht im Docker den eingebundenen Socket, in der Windows-Version einen beschreibbaren "
         "Programmordner. Klappt ein Update nicht, laufen die Aufgaben nach der Wartezeit mit der bisherigen Version, und "
         "dieselbe Version wird 6 Stunden lang nicht erneut versucht. Manuelle Starts gehen jederzeit."),
        ("Neustart", "Container sofort oder nach Zeitplan (Uhrzeit, Wochentage) neu starten, auf Wunsch auch während Aufgaben laufen. "
         "In der Windows-Version startet MirrorSync.exe neu."),
        ("Logs aufbewahren",
         "Läufe pro Aufgabe (Standard 50) und höchstens so lange (Standard 30 Tage, 0 = unbegrenzt). Dazu die "
         "Aufbewahrung des Audit-Logs in Tagen."),
        ("Alte Logs löschen", "Einmalig alle Läufe vor einem Datum löschen; vorher zeigt MirrorSync die Anzahl."),
        ("Wartungsmodus",
         "Hält mit einem Klick alle automatischen Starts an, für 1 Stunde bis 1 Woche, bis zu einem Datum oder bis zum "
         "Beenden, optional mit Grund. Nach Ablauf laufen die Zeitpläne von selbst weiter. Ein- und ausschalten mit dem "
         "Recht `system.maintenance` (Vorlage-Rolle Operator hat es), auch per API, MCP und MQTT."),
    ]),
    ("monnet", "📈", "Einstellungen: Monitoring und Netzwerk", "/settings/monitoring", [
        ("Überwachung",
         "`/health/jobs` und `/metrics` ohne Anmeldung abrufbar machen. Sonst brauchen sie einen API-Key mit dem Recht "
         "`system.monitor`."),
        ("Datenvolumen pro Monat",
         "Limit in GB, Warnschwelle in %, Benachrichtigung und auf Wunsch automatische Läufe bis Monatsende anhalten."),
        ("Bandbreite (Standard)",
         "Limit für alle Aufgaben, die „Standard“ verwenden, wahlweise nach Uhrzeit und Wochentag gestaffelt."),
        ("MQTT für Home Assistant",
         "Einstellungen → MQTT: Broker, Port, Benutzer, Passwort und optional TLS. MirrorSync sendet Status und Fortschritt "
         "aller Aufgaben live, mit **MQTT-Discovery** erscheinen sie in Home Assistant automatisch als Gerät „MirrorSync“. "
         "Mit **Befehle erlauben** steuerst du MirrorSync aus Home Assistant. Die Bereiche schaltest du einzeln frei: **Aufgaben** "
         "(Starten, Testlauf, Prüflauf, Wiederherstellungs-Test, fehlgeschlagene Ziele neu starten, Stopp, Schalter „Pausiert“, "
         "Aufgaben-Gruppen starten und stoppen), **Löschwarnungen** (freigeben oder verwerfen), **Updates** (Update-Entität mit "
         "installierter und neuester Version, einem Knopf, der „Kein Update verfügbar“ oder „Jetzt aktualisieren“ zeigt und beim Drücken sucht bzw. installiert, unter Docker mit Docker-Socket, unter Windows "
         "über das Release-Paket) und **System** (Neustart, Sicherung jetzt ausführen, Wartungsmodus, Bandbreiten-Limit umschalten). "
         "Dazu kommen Sensoren für Fortschritt, Tempo, Restzeit, Fehler, freien Speicher am Ziel, Health-Check, Warteschlange, "
         "offene Löschwarnungen und je Umgebung der Online-Status. Jeder Befehl steht im Audit-Log unter „MQTT“. "
         "**Verbindung testen** prüft die Angaben."),
    ]),
    ("access", "🌐", "Einstellungen: Zugriff", "/settings/access", [
        ("Deine Verbindung", "Zeigt deine IP-Adresse und dein Land, damit du dich nicht aussperrst."),
        ("Erlaubt-Liste",
         "Nur diese IP-Adressen oder Netze (z. B. `192.168.1.0/24`) dürfen zugreifen. Leer = alle."),
        ("Länder", "Nur bestimmte Länder erlauben oder sperren (ISO-Codes mit Komma, z. B. `DE, AT, CH`)."),
        ("Automatisch sperren",
         "Eine IP nach so vielen Fehlversuchen innerhalb von X Minuten für eine Dauer sperren. Lokale Adressen auf Wunsch "
         "nie sperren, optional mit Benachrichtigung."),
        ("Sperrliste", "IPs, Netze oder Hostnamen von Hand sperren, mit Notiz und Dauer; Sperren wieder aufheben."),
    ]),
    ("users", "👥", "Benutzer, Rollen und Gruppen", "/users", [
        ("Benutzer anlegen",
         "Benutzername, Rolle und Passwort. Groß- und Kleinschreibung zählen nicht doppelt (`Max` und `max` sind "
         "derselbe Name)."),
        ("Aktiv, deaktiviert, Sperrzeitraum",
         "Ein Konto abschalten, einen Sperrzeitraum planen (gesperrt ab, wieder aktiv ab) oder eine Zeitsperre nach "
         "Fehlversuchen aufheben."),
        ("2FA und Passkeys zurücksetzen", "Bei verlorenem Handy oder Gerät; der Benutzer richtet sie danach neu ein."),
        ("Rollen",
         "Eine Rolle ist eine Sammlung von Rechten, optional beschränkt auf ausgewählte Aufgaben und Speicherorte. "
         "Vorlagen wie Admin, Operator oder Nur lesen helfen beim Start. Vergeben kann man nur Rechte, die man selbst hat."),
        ("Vorlagen löschen und wiederherstellen",
         "Die Vorlagen **Operator** und **Nur lesen** lassen sich löschen, wenn kein Benutzer und kein API-Key sie hat. Sie bleiben dann weg und stehen unter **Gelöschte Vorlagen** zum Wiederherstellen bereit. Admin lässt sich nicht löschen."),
        ("Gruppen",
         "Fassen Benutzer und API-Keys zusammen, geben zusätzliche Rechte und bestimmen, welche Aufgaben und "
         "Speicherorte die Mitglieder sehen."),
        ("Anmeldeverlauf", "Wer sich wann von wo angemeldet hat, mit Fehlversuchen und Entsperren."),
        ("Audit-Log", "Wer hat wann was geändert, mit Vorher/Nachher, Filter, Suche und CSV-Export. Recht `system.audit`."),
        ("Audit-Log kompakt",
         "Jeder Eintrag steht in einer Zeile mit Aktion und Kurzfassung (z. B. den geänderten Feldern). Ein Klick klappt alle Details darunter auf: Vorher/Nachher, IP-Adresse, Anfrage. **Alle aufklappen** zeigt alles auf einmal."),
    ]),
    ("account", "👤", "Mein Konto", "/account", [
        ("Sprache, Datum und Uhrzeit",
         "Deine Sprache für die Oberfläche, auf Wunsch wie im Browser, und die Schreibweise von Datum und Uhrzeit. Leer gilt die Vorgabe für alle."),
        ("Passwort ändern", "Aktuelles Passwort und zweimal das neue."),
        ("Zwei-Faktor-Anmeldung (2FA)",
         "Mit einer Authenticator-App (QR-Code). Dazu gibt es Backup-Codes für den Notfall; neue Codes ersetzen die alten."),
        ("Passkeys", "Anmeldung mit Fingerabdruck, Gesicht oder Sicherheitsschlüssel statt Passwort. Pro Gerät ein Passkey."),
        ("Deine letzten Anmeldungen", "Zeigt Zeit, IP, Land und Gerät deiner Anmeldungen."),
        ("Kalender abonnieren",
         "**Abo-Adresse erstellen** gibt dir eine geheime Adresse, die du in Outlook, Google Kalender oder Apple Kalender "
         "abonnierst. Sie zeigt die geplanten Läufe der Aufgaben, die du sehen darfst, und aktualisiert sich selbst. "
         "**Neue Adresse erzeugen** macht die alte ungültig."),
    ]),
    ("backup", "💾", "Einstellungen: Sicherung", "/settings/backup", [
        ("Exportieren",
         "Als ZIP, mit Passwort verschlüsselt (empfohlen). Jeder Bereich hat einen eigenen Haken: Aufgaben, Speicherorte, "
         "SSH-Schlüssel, Benutzer, Gruppen, Rollen, API-Keys, IP-Regeln, Dashboards, die einzelnen Einstellungs-Gruppen, "
         "Statistik, Anmeldeverlauf, Audit-Log und Lauf-Logs. Alles angehakt = komplette Sicherung."),
        ("Importieren und wiederherstellen",
         "Zeigt zuerst, welche Bereiche die Datei enthält, mit Anzahl in der Datei und jetzt. Dann anhaken, was übernommen "
         "wird. **Ersetzen** tauscht die angehakten Bereiche aus, alles andere bleibt. **Ergänzen** fügt nur Neues hinzu "
         "(gleiche ID bzw. gleicher Name bleibt), z. B. um Aufgaben und Speicherorte auf eine zweite Instanz zu übernehmen. "
         "Vorher wird automatisch gesichert. Verschlüsselte Dateien brauchen das Passwort."),
        ("Automatische Sicherung",
         "Nach Zeitplan (Cron) in einen Ordner im Container, nur wenn sich etwas geändert hat. Wie beim Export lässt sich "
         "anhaken, was gesichert wird. Anzahl und Alter begrenzen, Passwort, Benachrichtigung."),
        ("Nach jeder Änderung sichern",
         "Zusätzlich zum Zeitplan: Nach jeder Änderung an Aufgaben, Speicherorten, Benutzern oder Einstellungen wartet "
         "MirrorSync die eingestellten Minuten ab (mehrere Änderungen ergeben eine Sicherung) und sichert dann."),
        ("Kopie auf einem Ziel",
         "Jede automatische Sicherung wird zusätzlich auf einen Speicherort hochgeladen, z. B. `NAS:backup/mirrorsync`. Dort "
         "lässt sich eine eigene Anzahl behalten (0 = wie lokal). Schlägt das Hochladen fehl, wird es beim nächsten Mal "
         "nachgeholt."),
        ("Gespeicherte Sicherungen", "Herunterladen, wiederherstellen oder löschen. Nur für Admins."),
    ]),
    ("misc", "✨", "Oberfläche, App und Versionen", "/changelog", [
        ("Tabellen filtern und Spalten verschieben",
         "Über jeder Tabelle mit mehreren Zeilen stehen **🔎 Filter** (ein Feld je Spalte und eines für alle) und **⇆ Spalten**. Überschriften lassen sich "
         "auch mit der Maus an eine andere Stelle ziehen, am rechten Rand ändert sich die Breite. Reihenfolge und Breite merkt sich "
         "der Browser, **Zurücksetzen** stellt sie wieder her. Der Filter wirkt auf die angezeigten Zeilen. Ist gefiltert, bleibt "
         "nur ausgewählt, was sichtbar ist."),
        ("Nicht gespeicherte Änderungen",
         "Ist ein Formular geändert und noch nicht gespeichert, steht oben ein Hinweis mit **Speichern**, **Zur Stelle** und "
         "**Verwerfen**. Beim Verlassen der Seite fragt der Browser nach."),
        ("Mittlere Maustaste",
         "Zeilen und Ordner, die sich anklicken lassen, öffnet die mittlere Maustaste in einem neuen Tab, genau wie Strg + Linksklick."),
        ("Helles und dunkles Design", "Umschalten unten in der Seitenleiste; ohne Wahl folgt MirrorSync dem Gerät."),
        ("Als App installieren",
         "Im Browser „Zum Startbildschirm hinzufügen“ bzw. „Installieren“ wählen. MirrorSync öffnet sich dann wie eine "
         "App. Für Android gibt es zusätzlich eine eigene App (APK) mit Anmeldung per Server-Adresse."),
        ("Versionshinweise",
         "Ein Klick auf die Versionsnummer unten in der Seitenleiste zeigt, was sich in jeder Version geändert hat. Nach "
         "einem Update erscheint einmal „Neu in dieser Version“."),
        ("Datei-Browser im Formular",
         "**Durchsuchen** bei Quelle, Ziel und Ausschlüssen öffnet ein Seitenpanel mit Größe, Datum, Sortierung und "
         "Suche. Recht `remotes.browse`."),
    ]),
    ("v162", "🆘", "Notfallblatt, Tag-Farben und App per QR-Code", "/emergency", [
        ("Notfallblatt (Wiederherstellung ohne MirrorSync)",
         "Unter Einstellungen → System → **🆘 Notfallblatt** (oder im Log einer Aufgabe) entsteht ein PDF, mit dem man auch ohne "
         "MirrorSync an die Daten kommt: je Aufgabe Art (Spiegeln, Zwei-Wege, verschlüsselt, restic), Notiz und Hinweis, Quelle, Ziel, "
         "letzter erfolgreicher Lauf und die Schritte zum Zugriff mit Explorer/Finder, SFTP-Programm (WinSCP, FileZilla), rclone "
         "oder restic. Bei verschlüsselten Zielen stehen die rclone-crypt-Befehle drin, bei restic die Befehle für snapshots und "
         "restore. Je Speicherort: Protokoll, Adresse, Benutzer, Notiz und ein rclone-Befehl zum Neueinrichten. **Passwörter stehen "
         "nicht im Blatt**, nur Leerzeilen zum Eintragen von Hand. Ausdrucken und sicher aufbewahren. Recht `jobs.emergency`."),
        ("Notiz und Tags für Speicherorte",
         "Beim Bearbeiten eines Speicherorts gibt es den Bereich **Tags und Notiz**. Die Notiz (z. B. wo das Gerät steht, wer es "
         "betreut) erscheint in der Liste (📝) und im Notfallblatt. Mit Tags lässt sich die Liste der Speicherorte filtern."),
        ("Tag-Farben",
         "Jeder Tag hat eine Farbe, die überall gleich ist: Aufgabenliste, Speicherorte und Filter. Ohne eigene Wahl bekommt ein Tag "
         "automatisch eine feste Farbe. Eigene Farben unter Einstellungen → System → **🏷 Tags und Farben** (oder 🎨 neben den "
         "Tag-Filtern). Recht `jobs.tags`. API/MCP: `list_tags`, `update_tag_colors`."),
        ("Android-App per QR-Code verbinden",
         "Unter **Mein Konto → 📱 App verbinden** zeigt MirrorSync einen QR-Code mit der Adresse. In der App **QR-Code scannen** "
         "antippen (beim ersten Start oder unter Server und Benachrichtigungen) oder den Code mit der Kamera-App scannen und den Link "
         "öffnen. Wer API-Keys verwalten darf (`system.api`), kann einen QR-Code mit einem neuen API-Schlüssel für die "
         "Benachrichtigungen erzeugen (Rolle z. B. Nur lesen); der Schlüssel wird nur einmal angezeigt. Ab App-Version 1.62.0. "
         "API/MCP: `get_app_connect`."),
    ]),
    ("api", "🔌", "API anbinden", "/settings/api", [
        ("1. API-Key anlegen",
         "Einstellungen → API → Neuen API-Key erstellen: Name (z. B. n8n), Rolle (genau deren Rechte), optional Ablauf, "
         "erlaubte IPs und Sprache der Antworten. Der Key `msk_…` wird angezeigt; später nur mit Passwort oder Passkey "
         "erneut. Für wenige Rechte vorher eine eigene Rolle anlegen."),
        ("2. Anfragen senden",
         "Basis-Adresse `/api/v1`, Anmeldung mit dem Header `Authorization: Bearer msk_…`. `Authorization: msk_…` (ohne "
         "„Bearer“) und `X-API-Key: msk_…` gehen auch. Antworten sind JSON, Fehler "
         "kommen als `{\"error\": …}` mit Status 400 bis 429. Höchstens 300 Anfragen pro Minute und Key.",
         "curl -H \"Authorization: Bearer msk_…\" {base}/api/v1/status\n"
         "curl -H \"Authorization: Bearer msk_…\" {base}/api/v1/jobs\n"
         "curl -X POST -H \"Authorization: Bearer msk_…\" \"{base}/api/v1/jobs/<id>/run?dry_run=true\""),
        ("Swagger-Dokumentation",
         "Unter `/api/docs` alle Endpunkte zum Ausprobieren (mit GUI-Anmeldung oder „Authorize“ mit Key), die "
         "Spezifikation unter `/api/v1/openapi.json`. Fast alles aus der GUI geht auch per API, mit denselben Prüfungen. Die "
         "wenigen Ausnahmen stehen unter Einstellungen → KI-Programme (MCP)."),
        ("n8n (HTTP Request)",
         "Node **HTTP Request**, Authentication „Generic Credential Type“ → **Header Auth**: Name `Authorization`, Wert "
         "`Bearer msk_…`. URL z. B. `{base}/api/v1/jobs/<id>/run`, Methode POST."),
        ("Home Assistant (rest_command)",
         "Aufgabe aus Home Assistant starten, z. B. per Automation oder Knopf. In `configuration.yaml` eintragen, "
         "neu starten, dann als Aktion `rest_command.mirrorsync_run` verwenden.",
         "rest_command:\n  mirrorsync_run:\n    url: \"{base}/api/v1/jobs/<id>/run\"\n    method: post\n"
         "    headers:\n      Authorization: \"Bearer msk_…\""),
        ("Sprache und Sicherheit",
         "Sprache der Antworten mit `?lang=<Kürzel>` (z. B. `en`) oder am Key. Geheimnisse (Passwörter, Tokens) lassen sich nur "
         "schreiben, nie lesen. Alles steht im Audit-Log als `API:<Name>`."),
        ("Einstellung finden und Speicherort umbenennen",
         "`GET /api/v1/settings/search?q=…` (über MCP `find_setting`) sagt, auf welcher Seite eine Einstellung steht, "
         "mit direktem Link. `PATCH /api/v1/remotes/<name>` (`update_remote`) kann mit `new_name` umbenennen, mit "
         "`clear` Optionen entfernen und mit `raw` alle Einträge auf einmal setzen (wie `raw` aus `get_remote`).",
         "curl -s -H \"Authorization: Bearer msk_…\" \"{base}/api/v1/settings/search?q=2fa\""),
    ]),
    ("mcp", "🤖", "KI-Programme verbinden (MCP)", "/settings/mcp", [
        ("Verbinden in vier Schritten",
         "Im KI-Programm die Adresse `{base}/mcp` als eigenen Connector oder MCP-Server eintragen. Es öffnet sich MirrorSync: "
         "**anmelden** (mit 2FA oder Passkey), **Rolle wählen**, **Erlauben**. Ein Schlüssel ist dafür nicht nötig. Anleitungen für "
         "Claude, ChatGPT, Gemini und viele andere stehen unter Einstellungen → **KI-Programme (MCP)**. Zum Erlauben braucht "
         "es das Recht `system.api`."),
        ("Voraussetzungen",
         "Programme im Browser erreichen MirrorSync nur über eine öffentliche Adresse mit https (Einstellungen → Anmeldung und "
         "Sicherheit → Öffentliche Adresse). Sie greifen meist von Servern in den USA zu, Ländersperren und Firewall brauchen dafür eine "
         "Ausnahme. Nur im Heimnetz erreichbar: Claude Desktop über `mcp-remote` oder ein Programm auf dem eigenen PC."),
        ("Mit API-Key statt Anmeldung",
         "Geht weiterhin. Den Key als `Authorization: Bearer msk_…`, `Authorization: msk_…` (ohne „Bearer“) oder `X-API-Key: msk_…` "
         "mitschicken.",
         "{\n  \"mcpServers\": {\n    \"mirrorsync\": {\n      \"type\": \"http\",\n      \"url\": \"{base}/mcp\",\n"
         "      \"headers\": { \"Authorization\": \"Bearer msk_…\" }\n    }\n  }\n}"),
        ("Verbundene Programme trennen",
         "Unter Einstellungen → KI-Programme (MCP) stehen alle verbundenen Programme mit Benutzer, Rolle und letzter Nutzung, unter "
         "**Mein Konto** die eigenen. **Trennen** wirkt sofort. Eine Verbindung endet auch, wenn der Benutzer ein neues Passwort "
         "bekommt oder deaktiviert wird, und nach 30 Tagen ohne Nutzung. Sie darf nie mehr als ihr Benutzer. API/MCP: "
         "`list_mcp_connections`, `revoke_mcp_connection`."),
        ("Wenige Werkzeuge mit Suche",
         "Statt über 200 einzelner Werkzeuge sieht das Programm fünf: `find_functions` (suchen), `describe_function` (Angaben "
         "ansehen), `read` (lesen), `plan_change` und `execute_change`. Dazu kommen neun häufige zum Lesen, z. B. `list_jobs` und "
         "`job_log`. Alle bisherigen Funktionen heißen wie vorher und laufen jetzt darüber."),
        ("Ändern nur mit Plan und Ja",
         "`plan_change` zeigt, was passieren würde: vorher, nachher und Warnungen, z. B. wie viele Dateien gelöscht werden. Erst "
         "`execute_change` führt genau diesen Plan aus. Ein Plan gilt einmal und 30 Minuten, nur für denselben Zugang, und verfällt, "
         "wenn sich inzwischen etwas geändert hat. Gib `execute_change` im Programm nie dauerhaft frei, sonst entfällt dein Ja. Neuere "
         "Programme (MCP-Fassung 2026-07-28) lässt MirrorSync zusätzlich selbst nachfragen."),
        ("Was über MCP nicht geht",
         "API-Keys und Webhooks anlegen oder ändern, Sicherungen herunterladen oder einspielen und die MCP-Einstellungen sind immer "
         "gesperrt. Benutzer, Rollen, Gruppen, Zugriff, Sicherheit und eigene Befehle in Aufgaben lassen sich ansehen, aber erst "
         "ändern, wenn ein Admin den Schalter unter Einstellungen → KI-Programme (MCP) einschaltet. Dort steht auch die ganze Liste "
         "mit Begründung, für API und MCP. API: `GET /api/v1/mcp/limits`."),
        ("Feste Abläufe, z. B. in n8n",
         "Für Abläufe ohne KI ist die REST-API besser, dort gibt es keinen Plan mit Rückfrage. Ein n8n-Ablauf, der bisher `run_job` "
         "per MCP aufgerufen hat, braucht jetzt `plan_change` und `execute_change` oder einen Aufruf der REST-API.",
         "curl -X POST -H \"Authorization: Bearer msk_…\" {base}/api/v1/jobs/<id>/run"),
        ("Tipp: eigener Zugang pro Programm",
         "Verbinde jedes Programm einzeln und mit passender Rolle (z. B. nur ansehen und starten). So lässt es sich einzeln trennen, "
         "und das Audit-Log zeigt unter `MCP:<Name>`, was es getan hat."),
    ]),
    ("integr", "🪝", "Webhooks und Bot", "/settings/webhooks", [
        ("Start-Webhooks",
         "Einstellungen → Webhooks legt eine geheime Adresse für eine Aufgabe oder Gruppe an. **POST** darauf startet sie "
         "(oder Testlauf, Prüflauf, Wiederherstellungs-Test, Stopp), **GET** liefert den Status als JSON. Die Adresse mit "
         "Token ist nur beim Anlegen sichtbar; **Neuer Token** sperrt die alte. Höchstens 30 Aufrufe pro Minute. Recht "
         "`system.webhooks`.", "curl -X POST {base}/hook/<id>/<token>"),
        ("Home Assistant und n8n",
         "Home Assistant: `rest_command` mit der Webhook-Adresse und `method: post`, dann in einer Automation aufrufen. "
         "n8n: Knoten **HTTP Request** mit Methode POST und der Adresse. Die Antwort enthält `ok`, `message` und `state`.",
         "rest_command:\n  mirrorsync_fotos:\n    url: \"{base}/hook/<id>/<token>\"\n    method: post"),
        ("Telegram-Bot",
         "Einstellungen → Bot: Bot-Token von @BotFather eintragen (oder den der Telegram-Benachrichtigung nutzen) und die "
         "erlaubten Chat-IDs. Ein unbekannter Chat bekommt seine ID als Antwort. Befehle: `/status`, `/jobs`, `/job <Name>`, "
         "`/run <Name>`, `/test <Name>`, `/stop <Name>`, `/groups`, `/rungroup <Name>`, `/queue`. Starten und Stoppen nur, "
         "wenn **Starten erlauben** an ist."),
        ("Discord-Bot",
         "Im Discord Developer Portal eine Anwendung anlegen, Application ID, Public Key und Bot-Token eintragen, die "
         "erlaubten Nutzer-IDs angeben und **Befehl anmelden** klicken. Als Interactions Endpoint die angezeigte Adresse "
         "`/bot/discord` eintragen (braucht HTTPS von außen). Dann `/mirrorsync befehl:status` usw. Recht `system.bot`."),
    ]),
    ("envs", "🌐", "Umgebungen: weitere Instanzen verwalten", "/settings/environments", [
        ("Was sind Umgebungen?",
         "Eine MirrorSync-Instanz (z. B. im Docker) wird zur **Zentrale** für weitere Installationen, im Docker oder als "
         "Windows-Version. Nach dem Umschalten (links in der Leiste unter **🌐 Umgebung** oder in der dunklen Leiste oben) "
         "siehst und bedienst du die komplette Oberfläche der Umgebung: Aufgaben, Speicherorte, Einstellungen, Logs."),
        ("Punkt „Umgebungen“ in der Seitenleiste",
         "Links in der Seitenleiste führt **Umgebungen** direkt zur Übersicht: Zustand und Version jeder Umgebung, "
         "**Öffnen**, **↻ Synchronisieren**, **Bearbeiten**, **Entfernen** und oben **＋ Umgebung hinzufügen**. Eine Zahl am "
         "Punkt zeigt, wie viele Umgebungen nicht erreichbar sind oder fehlgeschlagene Änderungen haben. Dieselbe "
         "Verwaltung gibt es weiter unter Einstellungen → Umgebungen. Sichtbar mit dem Recht `envs.view`."),
        ("Umgebung hinzufügen",
         "In der anderen Instanz unter Einstellungen → API einen Key erstellen, mit passender Rolle und dem Haken "
         "**Zentrale darf die Weboberfläche über diesen Key bedienen**. In der Zentrale unter Einstellungen → Umgebungen "
         "Name, Adresse (z. B. `http://192.168.1.20:8080`) und Key eintragen. In der Umgebung gelten die Rechte des Keys, "
         "im Audit-Log dort steht „Zentrale (Name, Benutzer)“. Rechte in der Zentrale: `envs.view` zum Umschalten, "
         "`envs.manage` zum Verwalten."),
        ("Bearbeiten-Fenster",
         "**Bearbeiten** und **＋ Umgebung hinzufügen** öffnen ein Fenster im Vordergrund. Oben steht der Zustand "
         "(verbunden oder nicht erreichbar, Stand der Offline-Kopie, wartende Änderungen, Konflikte). Darunter: "
         "**Verbindung** (Name, Adresse, API-Key, TLS-Prüfung, **🔌 Verbindung testen** ohne zu speichern), "
         "**Offline-Kopie** und **Abgleich**. Im Fenster kannst du die Umgebung auch entfernen."),
        ("Offline-Kopie: alles offline bearbeiten",
         "Mit **Komplette Kopie dieser Umgebung hier speichern** (Standard an) lädt die Zentrale alle Seiten der gewählten "
         "Bereiche: **Dashboard & Statistik**, **Aufgaben & Aufgaben-Gruppen**, **Speicherorte**, **Zeitpläne**, "
         "**Benachrichtigungen & Vorlagen, Webhooks, Bot**, **Einstellungen**, **Benutzer, Rollen & Gruppen** und "
         "**Verlauf & Logs** (neueste Seiten). Beim Hinzufügen wird die Umgebung einmal komplett geladen, danach in deinem "
         "Takt neu. Ist die Umgebung offline, öffnest und bearbeitest du alles wie gewohnt. Öffnest du ein Formular, das du "
         "offline schon geändert hast, sind deine vorgemerkten Werte bereits eingetragen. **↻ Jetzt neu laden** holt die "
         "Kopie sofort."),
        ("Abgleich: wie oft synchronisieren",
         "**Wie oft synchronisieren**: jede Minute, alle 5 (Standard), 15 oder 30 Minuten, stündlich, täglich oder **nur von "
         "Hand**. Beim Abgleich werden zuerst die vorgemerkten Änderungen übertragen, danach wird die Offline-Kopie neu "
         "geladen. **Sobald die Umgebung wieder erreichbar ist, sofort abgleichen** wartet nicht auf den nächsten Takt. Die "
         "Erreichbarkeit prüft die Zentrale weiterhin jede Minute."),
        ("Konflikte: auf beiden Seiten geändert",
         "War die Verbindung weg und wurde auf beiden Seiten etwas geändert, gehen Änderungen an **verschiedenen Teilen** "
         "beide durch. Nur wenn **dasselbe Teil** (dasselbe Formular, z. B. dieselbe Aufgabe) auch in der Umgebung geändert "
         "wurde, gilt die Regel **Wenn sich beide Seiten geändert haben**: **Nachfragen** (Standard) zeigt unter "
         "Umgebungen beide Fassungen nebeneinander (Offline-Kopie, Umgebung jetzt, deine Änderung) und überschreibt nichts, "
         "bis du **Meine senden** oder **Umgebung behalten** wählst. **Meine Änderung gewinnt** sendet trotzdem, **Umgebung "
         "gewinnt** verwirft deine Änderung (sie steht dann als fehlgeschlagen mit Hinweis da). Die Konfliktprüfung gilt für "
         "Änderungen in der Weboberfläche, nicht für vorgemerkte REST-Aufrufe."),
        ("Standard-Umgebung",
         "Unter **Standard-Umgebung** wählst du, welche Umgebung nach jeder Anmeldung gleich geöffnet ist (oder **Diese "
         "Instanz**). Die Umgebung ist in der Liste mit **★ Standard** markiert. Danach schaltest du wie gewohnt um. Recht "
         "`envs.manage`, per API `set_default_environment`."),
        ("Nicht erreichbar: Änderungen vormerken",
         "Ist eine Umgebung aus (PC aus, VPN weg), zeigt die Zentrale die Seiten aus der Offline-Kopie mit dem Hinweis "
         "„Stand vom …“. Speicherst du dort etwas, wird die Änderung **vorgemerkt** und beim nächsten Abgleich automatisch "
         "in der richtigen Reihenfolge übertragen. Aktionen, die nur jetzt Sinn haben (Starten, Testen, Durchsuchen, "
         "Dateien), gehen erst wieder mit Verbindung."),
        ("Ausstehende Änderungen",
         "Unter Einstellungen → Umgebungen steht je Umgebung, wie viele Änderungen ausstehen. **↻ Synchronisieren** "
         "überträgt sofort. Lehnt die Umgebung eine Änderung ab (z. B. ungültiger Wert), steht sie als fehlgeschlagen mit "
         "der Meldung da: **Erneut** oder **Verwerfen**."),
        ("Per API und MCP",
         "`list_environments`, `sync_environment` und `call_environment` (REST-Aufruf an die Umgebung, z. B. `GET /jobs`; "
         "offline werden Änderungen vorgemerkt). Offline-Kopie und Abgleich mit `update_environment` (`offline_copy`, "
         "`copy_areas`, `sync_every`, `conflict`, `sync_on_reconnect`), neu laden mit `refresh_environment_copy`, "
         "Konflikte mit `resolve_environment_conflict`.", "curl -X POST -H \"Authorization: Bearer msk_…\" -H \"Content-Type: application/json\" \\\n"
         "  -d '{\"method\": \"GET\", \"path\": \"/jobs\"}' {base}/api/v1/environments/<id>/call"),
    ]),
    ("windows", "🪟", "Windows-Version", "/settings/windows", [
        ("Zwei Varianten: Installer oder portabel",
         "**Installer** `MirrorSync-<Version>-windows-installer.exe`: eine einzige Datei, die alles enthält. Doppelklick, "
         "Sprache wählen, fertig. Installiert wird für alle Benutzer nach `C:\\Program Files\\MirrorSync` (mit Adminrechten), mit "
         "Startmenü-Eintrag, auf Wunsch Desktop-Symbol und Autostart, und Deinstallation unter Windows-Einstellungen → Apps. "
         "**Portabel** `MirrorSync-<Version>-windows-portable.zip`: in einen beliebigen Ordner entpacken (auch USB-Stick) und "
         "**MirrorSync.exe** starten, nichts wird installiert. Welche Variante läuft, steht unter Einstellungen → Windows."),
        ("Installieren",
         "Die Oberfläche öffnet sich nach dem Start im Browser, unten rechts erscheint das Symbol (Rechtsklick: Öffnen, "
         "Einstellungen, Neu starten, Beenden). Python und rclone sind dabei. Die Dateien sind nicht signiert: SmartScreen "
         "meldet sich beim ersten Start („Weitere Informationen“ → „Trotzdem ausführen“). Den portablen Ordner nicht unter "
         "„Programme“ ablegen, sonst kann sich MirrorSync nicht selbst aktualisieren. Ein erneutes Ausführen des Installers "
         "aktualisiert die Installation, die Daten bleiben."),
        ("Daten und lokale Ordner",
         "Installiert: Einstellungen, Aufgaben und Logs liegen für den ganzen PC unter `C:\\ProgramData\\MirrorSync`, jeder "
         "Benutzer sieht dieselben Aufgaben (beim Deinstallieren fragt MirrorSync, ob sie gelöscht werden sollen). Portabel: im Unterordner `data` neben "
         "MirrorSync.exe. Beim ersten Start übernehmen beide Varianten einmalig die Einstellungen einer früheren Testinstallation unter `%LOCALAPPDATA%\\MirrorSync` "
         "(Kopie, das Original bleibt). Lokale Ordner "
         "gibst du als Laufwerkspfad an, z. B. `C:/Users/Max/Bilder`; beim Durchsuchen erscheinen die Laufwerke "
         "(Recht `local.paths`)."),
        ("Einstellungen → Windows",
         "**Mit Windows starten** (bei der Anmeldung, nur als Symbol), **Browser beim Öffnen**, **Im Netzwerk erreichbar** "
         "(ab Werk nur am eigenen PC, nötig für eine Zentrale) und **Port** (Standard 8080). Netzwerk und Port gelten sofort "
         "nach dem Speichern, ohne Neustart; die Seite lädt dann unter der neuen Adresse. **Erreichbar unter** zeigt die "
         "Adressen mit den IP-Adressen des PCs (zum Anklicken und Kopieren), dieselbe Adresse steht auch beim Symbol im "
         "Infobereich. Zeitpläne laufen nur, solange MirrorSync geöffnet ist."),
        ("Updates",
         "**Jetzt aktualisieren** lädt das Windows-Paket des neuesten Releases, beendet MirrorSync, tauscht die "
         "Programmdateien und startet neu; die Daten bleiben. Klappt das nicht, startet die bisherige Version. Die "
         "installierte Variante lädt dafür den Installer und installiert ihn still, Windows fragt dabei nach Adminrechten."),
    ]),
    ("monitor", "📈", "Überwachung mit Uptime Kuma und Home Assistant", "/settings/monitoring", [
        ("Statusseite ohne Login",
         "Unter Einstellungen → Monitoring → **Statusseite** einschalten. MirrorSync erzeugt einen geheimen Link "
         "`/status/<Token>`: eine schreibgeschützte Seite mit Gesamtampel (OK, Warnung, Fehler, läuft), einer Kachel pro Aufgabe "
         "(Ampel, letzter Lauf mit Ergebnis und Fehlerzahl, nächster Lauf, Vorhersage, bei laufenden Aufgaben Fortschritt, Tempo und "
         "Restzeit) und der Erreichbarkeit der Speicherorte. Sie lädt sich selbst neu, hat keine Knöpfe und zeigt keine Pfade oder "
         "Zugangsdaten. Wahlweise nur aus dem eigenen Netz, nur ausgewählte Aufgaben, hell oder dunkel (`?theme=dark`), kompakt "
         "(`?compact=1`). **Neuen Link erzeugen** macht den alten ungültig. Als JSON: derselbe Link mit `.json`. Recht `system.statuspage`."),
        ("Statusseite in Home Assistant",
         "Im Dashboard die Karte **Webseite** (iframe) mit dem Link der Statusseite anlegen. Damit der Browser die Seite im iframe "
         "zeigt, unter Einstellungen → Anmeldung und Sicherheit → **Einbetten (iframe)** die Adresse von Home Assistant eintragen, "
         "z. B. `https://ha.example.de:8123`. Für ein Tablet an der Wand den Link einfach im Browser im Vollbild öffnen.",
         "type: iframe\nurl: {base}/status/<Token>?theme=dark\naspect_ratio: 75%"),
        ("Health-Check /health/jobs",
         "Antwortet mit HTTP 200, wenn alle Aufgaben in Ordnung sind, sonst 503 (Fehler, überfällig, Löschwarnung, "
         "Abweichung beim Prüflauf), z. B. `{\"status\": \"ok\", \"summary\": \"3 Aufgaben ok, letzter Sync vor 5 "
         "Minuten\"}`. Eine Aufgabe: `/health/jobs/<ID oder Name>`, als Text `?format=text`, immer HTTP 200 mit "
         "`?always200=1`. Prometheus-Werte unter `/metrics`."),
        ("Schritt 1: Zugang",
         "Rolle „Überwachung“ mit nur dem Recht `system.monitor` anlegen (Einstellungen → Rollen), dann einen API-Key "
         "mit dieser Rolle (Einstellungen → API). Alternativ unter Einstellungen → Allgemein → Überwachung ohne "
         "Anmeldung freigeben (zeigt dann Namen und Zustand aller Aufgaben)."),
        ("Uptime Kuma",
         "1. **Neuen Monitor hinzufügen**, Typ **HTTP(s)**. 2. URL `{base}/health/jobs` (oder `/health/jobs/<Name>` für "
         "eine Aufgabe). 3. Intervall z. B. 300 Sekunden. 4. Unter **Header** das JSON unten eintragen. 5. Speichern: "
         "bei 503 meldet Uptime Kuma „Down“. Ohne Header geht auch die URL mit `?key=msk_…`. Mit Typ **HTTP(s) - "
         "Keyword**, der URL `{base}/health/jobs?format=text` und dem Keyword `OK:` prüfst du zusätzlich den Inhalt.",
         "{\n  \"Authorization\": \"Bearer msk_…\"\n}"),
        ("Home Assistant",
         "RESTful-Sensor in `configuration.yaml`, danach Home Assistant neu starten. Der Binärsensor wird „Problem“, "
         "sobald etwas nicht stimmt, und eignet sich für Automationen und Benachrichtigungen. `always200=1` sorgt dafür, "
         "dass Home Assistant die Antwort auch bei Problemen liest.",
         "rest:\n  - resource: \"{base}/health/jobs?always200=1\"\n    headers:\n      Authorization: \"Bearer msk_…\"\n"
         "    scan_interval: 300\n    sensor:\n      - name: \"MirrorSync\"\n        value_template: \"{{ value_json.summary }}\"\n"
         "    binary_sensor:\n      - name: \"MirrorSync Problem\"\n        device_class: problem\n"
         "        value_template: \"{{ not value_json.ok }}\""),
        ("Grafana und Prometheus",
         "Prometheus holt `{base}/metrics` mit demselben Key (`authorization: credentials: msk_…`). Werte: Läufe, Bytes, "
         "Dauer, Status, Alter des letzten Laufs, Prüfläufe, Datenvolumen.",
         "scrape_configs:\n  - job_name: mirrorsync\n    scheme: https\n    metrics_path: /metrics\n"
         "    authorization:\n      credentials: msk_…\n    static_configs:\n      - targets: [\"{host}\"]"),
        ("Home Assistant per MQTT",
         "Einfacher als REST: Einstellungen → MQTT einschalten, Broker (z. B. der Mosquitto-Broker in Home Assistant) und "
         "Zugang eintragen, MQTT-Discovery anlassen. Home Assistant legt das Gerät „MirrorSync“ mit Sensoren je Aufgabe an "
         "(Status, Fortschritt, Tempo, Restzeit, freier Speicher, letzter Lauf, nächster Start, Problem) und mit Befehlen Knöpfe, "
         "Schalter und eine Update-Entität. Ohne Discovery liest du die Themen selbst oder sendest Befehle, z. B. "
         "`mirrorsync/job/<ID>/set` mit `run` oder `mirrorsync/update/set` mit `install`:",
         "mqtt:\n  sensor:\n    - name: \"MirrorSync Fotos\"\n      state_topic: \"mirrorsync/job/<ID>/state\"\n"
         "      value_template: \"{{ value_json.status }}\"\n      json_attributes_topic: \"mirrorsync/job/<ID>/state\""),
    ]),    ("engines", "🧭", "Aufgabe: Art und Programm (rclone, rsync, restic)", "/job/new", [
        ("Drei Arten von Aufgaben",
         "**Spiegeln** gleicht ein Ziel an die Quelle an, **Zwei-Wege-Sync** gleicht zwei Seiten gegenseitig ab und **Sicherung mit "
         "Versionen** legt bei jedem Lauf einen Snapshot an, aus dem sich jeder Stand einzeln wiederherstellen lässt. Die Art wählst du "
         "ganz oben in der Aufgabe, darunter das **Programm**."),
        ("Programm wählen",
         "**rclone** kann alle Speicherorte und Clouds. **rsync über SSH** überträgt bei geänderten Dateien nur die geänderten Teile und "
         "setzt abgebrochene Übertragungen fort; es geht mit lokalen Ordnern und SFTP-Speicherorten. **Automatisch** nimmt rsync, wenn "
         "beide Seiten lokal oder SFTP sind und „Ziel prüfen“ rsync auf dem Server gefunden hat, sonst rclone. **restic** ist das "
         "Programm für Sicherungen mit Versionen. Zwei-Wege-Sync geht nur mit rclone. Was ein Programm nicht kann, ist im Formular "
         "ausgegraut."),
        ("Ziel prüfen",
         "Der Knopf **🔎 Ziel prüfen** testet, ob das gewählte Programm die Aufgabe ausführen kann: bei rsync die SSH-Anmeldung und ob "
         "rsync auf dem Server installiert ist, bei restic ob das Repository da ist und das Passwort stimmt (sonst wird es beim ersten "
         "Lauf angelegt), bei rclone ob Quelle und Ziel erreichbar sind. Recht `jobs.preview`."),
        ("rsync: Voraussetzungen",
         "Auf dem SFTP-Server muss rsync installiert sein (z. B. `apt install rsync`). Lokal ↔ SFTP läuft rsync in MirrorSync. Von SFTP zu "
         "SFTP läuft rsync auf der Quelle und meldet sich mit dem per SSH-Agent weitergereichten Schlüssel am Ziel an; das Ziel braucht dafür "
         "einen SSH-Schlüssel. Anmeldung per Passwort geht über sshpass. Teildateien liegen bis zum Ende in `.rsync-partial`. Optionen: "
         "`--inplace`, Komprimieren, Rechte übernehmen und eigene rsync-Optionen. In der Windows-Version gibt es rsync nicht."),
        ("restic: Sicherung mit Versionen",
         "Die Quelle ist ein lokaler Ordner (im Docker eingebunden, z. B. `/data`), das Ziel ist das Repository auf einem beliebigen "
         "Speicherort, z. B. `NAS:sicherung/fotos` (restic nutzt dafür rclone). Das Passwort des Repositorys wird verschleiert gespeichert "
         "und nie über die API ausgegeben; ohne Passwort sind die Daten verloren. Wie viele Snapshots bleiben, stellst du unter Prüfen & "
         "schützen ein (Versionen behalten, höchstens so alt oder Aufbewahrung nach Staffel); nach jedem Lauf räumt `restic forget --prune` "
         "auf. Prüflauf = `restic check` mit Stichprobe, Wiederherstellungs-Test holt Dateien aus dem letzten Snapshot und vergleicht sie."),
        ("Snapshots ansehen und wiederherstellen",
         "In der Aufgabe bzw. im Log **🗄 Snapshots**: Liste mit Datum, Durchsuchen, einzelne Dateien herunterladen und ganze Snapshots, "
         "Ordner oder Dateien in einen lokalen Ordner zurückholen. Die Glocke meldet das Ende. Recht `jobs.restore`."),
        ("Gängige rclone-Optionen zum Anhaken",
         "Unter Verhalten → Zusätzliche rclone-Optionen öffnet **☑ Gängige Zusatz-Optionen** eine Liste mit Erklärung, z. B. "
         "`--timeout`, `--multi-thread-streams 0`, `--transfers`, `--size-only` oder `--log-level DEBUG`. Ein Haken trägt die Option ins "
         "Feld ein, ohne Haken wird sie entfernt. Recht `jobs.advanced`."),
    ]),
    ("v161", "🔔", "Glocke, Live-Grafik und Einblicke", "/insights", [
        ("Glocke",
         "Die **Glocke** oben neben „Aufträge“ zeigt alles, worüber MirrorSync benachrichtigen kann: Läufe, Löschwarnungen, wenig "
         "Speicher, fehlgeschlagene Anmeldungen, Updates, Sicherungen und mehr. Einzeln oder alle als gelesen markieren oder löschen; "
         "das gilt nur für dich. Alle Meldungen unter `/notifications`, Aufbewahrung unter Einstellungen → Abläufe und Glocke."),
        ("Glocke in Home Assistant",
         "Mit MQTT bekommt Home Assistant den Sensor „Ungelesene Meldungen“ und den Knopf „Alle Meldungen gelesen“. Für welchen Benutzer "
         "gezählt wird und ob der Knopf erlaubt ist, stellst du unter Einstellungen → MQTT ein."),
        ("Live-Grafik",
         "📈 bei einer laufenden Aufgabe zeigt wie in FreeFileSync zwei Verläufe (Daten und Elemente) mit Hochrechnung, Tempo, "
         "verarbeitet und verbleibend, Zeit und Restzeit, die gerade übertragenen Dateien sowie **Pause**, **Stopp** und **Wenn fertig** "
         "(z. B. NAS schlafen legen). Funktioniert mit rclone, rsync und restic. Rechte `jobs.logs` und `jobs.run`."),
        ("Lauf-Vorhersage",
         "MirrorSync schätzt aus den letzten bis zu 10 erfolgreichen echten Läufen (ohne Testläufe und Prüfungen), wie lange der nächste "
         "Lauf dauert und wie viel übertragen wird: Median mit üblicher Spanne. Zu sehen im Log der Aufgabe (🔮), als Hinweis am "
         "Start-Knopf in der Aufgabenliste, in der Live-Grafik, auf der Statusseite und am Anfang jedes Lauf-Logs. Bei wenigen Läufen "
         "steht „noch unsicher“, liegt der letzte Lauf länger zurück als üblich, ein Hinweis, dass es mehr werden kann. Nur Anzeige, "
         "steuert nichts. API/MCP: `get_run_forecast`."),
        ("Live-Grafik aus dem Log öffnen",
         "Läuft eine Aufgabe, steht im Log oben neben **Stopp** der Knopf **📈 Live**. Er öffnet die Live-Grafik dieses Laufs. "
         "Du findest ihn auch im Verlauf in der Zeile des laufenden Laufs und in der Ansicht **Ganzes Log mit Filter**. Recht `jobs.logs`."),
        ("Log: aktuelle Datei und Zeilenzahl",
         "Im Log stehen die gerade übertragenen Dateien mit ▶ und Fortschritt. Oben wählst du, wie viele Zeilen gezeigt werden (10 bis "
         "1000 oder alle), und mit dem Filter „Nur gerade übertragene Dateien“."),
        ("Favoriten und Schnellansicht",
         "Der Stern ☆ in der Aufgabenliste heftet eine Aufgabe oben ins Dashboard. Die **Schnellansicht** `/quick` zeigt fürs Handy Status, "
         "Glocke und Favoriten mit Start-Knopf."),
        ("Einblicke",
         "In der Seitenleiste unter **Einblicke**: Ereignis-Zeitleiste (Läufe, Anmeldungen, Änderungen, Updates; filterbar), Diagramm "
         "(Quellen, Aufgaben, Ketten, Gruppen, Ziele), Speicherort-Gesundheit (Antwortzeit, Erreichbarkeit, Abbrüche), Dateisuche, "
         "Ordner-Größen als Kachelgrafik und Bereinigen. Je Aufgabe unter **📉 Verlauf**: Verlaufskurven und Speicherplatz-Vorhersage."),
        ("Dateisuche, Vorschau und Bereinigen",
         "Die **Dateisuche** sucht in einem Index über alle gewählten Speicherorte (täglicher Neuaufbau einstellbar, Recht `files.view`, "
         "Einstellungen `system.settings`). Im Datei-Browser zeigt **👁 Vorschau** Bilder, PDF und Textdateien. Der **Bereinigungs-"
         "Assistent** findet leere Ordner, abgebrochene Übertragungen und Temp-Dateien und löscht erst nach deiner Auswahl (Recht `files.delete`)."),
        ("Hochlade-Links",
         "Im Datei-Browser bei einem Ordner **📥 Hochlade-Link**: Wer den Link hat, kann Dateien hochladen, ohne sich anzumelden; den "
         "Ordnerinhalt sieht er nicht, nichts wird überschrieben. Gültigkeit, Anzahl, Größe und Passwort einstellbar. Rechte `files.share` "
         "und `files.edit`."),
    ]),
    ("v161jobs", "⏱", "Abläufe: Warteschlange, Bedingungen, Vorlagen", "/settings/automation", [
        ("Prioritäten und Sperre",
         "Wartende Aufgaben lassen sich in der Warteschlange mit ⤒ ▲ ▼ ⤓ verschieben und mit Priorität versehen. Die **Sperre** verhindert, "
         "dass zwei Aufgaben gleichzeitig auf dasselbe Ziel schreiben; die zweite wartet."),
        ("Startbedingungen",
         "Unter „Startbedingungen und Selbstheilung“: nur starten, wenn das Ziel erreichbar ist, oder nur in einem bestimmten Netz bzw. "
         "VPN. Sonst wartet die Aufgabe und versucht es später erneut (Abstand und Höchstdauer einstellbar). „Jetzt trotzdem starten“ "
         "und „Warten abbrechen“ stehen in der Übersicht."),
        ("Selbstheilung",
         "Bricht eine Aufgabe mehrmals hintereinander mit Netzwerkfehlern ab (z. B. SMB-Timeouts zur NAS), erhöht MirrorSync Zeitlimits "
         "und lädt große Dateien einzeln hoch; im Log steht, was angepasst wurde. Zurücksetzen in der Aufgabe, abschalten je Aufgabe."),
        ("Akkubetrieb und Wartungsfenster",
         "Unter Abläufe und Glocke: neue Läufe im Akkubetrieb warten lassen oder laufende anhalten. Am Speicherort lassen sich "
         "**Wartungsfenster** eintragen, in denen keine Aufgabe mit diesem Speicherort startet (warten oder auslassen)."),
        ("Abschluss-Aktion",
         "Nach dem Lauf z. B. die NAS schlafen legen oder herunterfahren (per SSH-Befehl), auch nur bei Erfolg. Recht `jobs.scripts`."),
        ("Aufbewahrung nach Staffel",
         "Unter Papierkorb/Versionierung bzw. bei restic: je Tag, Woche, Monat und Jahr den neuesten Stand behalten, z. B. 7/4/12/0."),
        ("Vorlagen, Filter-Tester und Import",
         "**📋 Als Vorlage** speichert die Einstellungen einer Aufgabe ohne Quelle, Ziel und Passwörter; neue Aufgaben beginnen dann "
         "„Mit einer Vorlage“. **🧪 Dateifilter testen** zeigt, welche Pfade die Ausschlüsse mitnehmen. Import aus FreeFileSync, rsync-"
         "Befehlen, Syncthing und Duplicati unter Aufgaben → Import."),
        ("Benachrichtigungs-Regeln",
         "Unter Benachrichtigungen (global) und in jeder Aufgabe: **Wenn** (Ereignis, Ergebnis, Lauf-Art, Zahlen wie Fehler ab X, "
         "gelöscht ab X, nichts kopiert, Datenmenge, Dauer, Uhrzeit, Wochentage, X Fehler in Folge, wieder ok nach Fehler, Aufgaben, "
         "Gruppen, Ziel) **dann** senden, nicht senden oder in die Morgen-Zusammenfassung, höchstens alle X Minuten, **wohin** (Kanäle). "
         "Die erste passende Regel entscheidet, Regeln der Aufgabe vor den globalen. **🧪 Hätte beim letzten Lauf ausgelöst?** prüft "
         "die Regeln gegen die letzten Läufe. Dazu global und je Aufgabe: Benachrichtigung auch bei Testläufen ja oder nein."),
        ("Morgen-Zusammenfassung und Bericht",
         "Die **Morgen-Zusammenfassung** fasst die Läufe der Nacht in einer Nachricht zusammen (Fehler auf Wunsch sofort). Der Bericht kann "
         "statt fester Tage „alles seit dem letzten Bericht“ enthalten, mit wählbarem Inhalt."),
        ("Sprachsteuerung mit Home Assistant Assist",
         "Unter Einstellungen → MQTT → **Sprachsteuerung**: fertige Sätze und Aktionen für Assist herunterladen, z. B. „Starte die "
         "Aufgabe Fotos“ oder „Wie läuft die Sicherung?“. Braucht MQTT mit erlaubten Befehlen."),
    ]),
]


def _strings():
    """Alle uebersetzbaren Texte (fuer die Kataloge)."""
    out = []
    for sid, icon, title, link, items in SECTIONS:
        out.append(title)
        for it in items:
            out.extend(it[:2])
    return out


def _fmt(text):
    s = html.escape(text, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)


def _plain(text):
    return text.replace("**", "").replace("`", "")


def sections(t, base="", can=lambda p: True, fmt=True):
    """Uebersetzte Hilfe. t = Uebersetzungsfunktion, base = Adresse von MirrorSync fuer Beispiele."""
    base = (base or "https://sync.example.de").rstrip("/")
    res = []
    for sid, icon, title, link, items in SECTIONS:
        entries = []
        for i, it in enumerate(items):
            tx = t(it[1]).replace("{base}", base)
            e = {"id": f"{sid}-{i + 1}", "title": t(it[0]), "text": _fmt(tx) if fmt else _plain(tx)}
            if len(it) > 2:
                e["code"] = it[2].replace("{base}", base).replace("{host}", base.split("://", 1)[-1])
            entries.append(e)
        res.append({"id": sid, "icon": icon, "title": t(title), "link": link, "entries": entries})
    return res


def search(t, q="", base="", section=None):
    """Fuer API/MCP: Eintraege, die alle Suchwoerter enthalten (ohne Suche: alle), als reiner Text."""
    words = [w for w in (q or "").lower().split() if w]
    out = []
    for s in sections(t, base, fmt=False):
        if section and s["id"] != section:
            continue
        for e in s["entries"]:
            hay = " ".join([s["title"], e["title"], e["text"], e.get("code", "")]).lower()
            if all(w in hay for w in words):
                out.append(dict(e, section=s["title"], section_id=s["id"], page=s["link"]))
    return out
