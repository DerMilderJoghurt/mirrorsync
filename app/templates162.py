"""Vorlagen aus 1.62.0: Tag-Farben, Notfallblatt und App verbinden (deutsche Quelltexte, uebersetzt ueber die
i18n-Kataloge wie templates.py)."""

NEW = {
# ------------------------------------------------------------------ Tag-Farben
"tags_settings.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
{% if err %}<div class="msg err flash" role="status">{{ err }}</div>{% endif %}{% if msg %}<div class="msg ok flash" role="status">{{ msg }}</div>{% endif %}
<form method="post"><div class="card" id="tags"><h2>🏷 Tags und Farben</h2>
<p class="mut" style="margin-top:-4px">Tags vergibst du beim Bearbeiten einer Aufgabe (Reiter Grundlagen) oder eines Speicherorts (Tags und Notiz). Hier legst du ihre Farbe fest. Die Farbe gilt überall: in der Aufgabenliste, bei den Speicherorten und in den Filtern. Ohne eigene Farbe bekommt jeder Tag automatisch eine feste Farbe.</p>
{% if rows %}<table><tr><th>Tag</th><th>Farbe</th><th class="hide-sm">Verwendet bei</th></tr>
{% for r in rows %}<tr><td>{{ TAG(r.tag) }}</td>
<td><select name="c_{{ r.tag|lower }}" aria-label="Farbe" style="min-width:130px"><option value="auto" {{ "selected" if r.auto }}>{{ _("automatisch ({0})", _(pnames[r.color])) }}</option>
{% for k, hx in palette.items() %}<option value="{{ k }}" {{ "selected" if not r.auto and r.color == k }} style="color:{{ hx }}">● {{ _(pnames[k]) }}</option>{% endfor %}</select></td>
<td class="hide-sm"><small>{% if r.jobs %}<span class="mut">Aufgaben:</span> {{ r.jobs|join(", ") }}{% endif %}{% if r.jobs and r.remotes %}<br>{% endif %}{% if r.remotes %}<span class="mut">Speicherorte:</span> {{ r.remotes|join(", ") }}{% endif %}{% if not r.jobs and not r.remotes %}<span class="mut">zurzeit nirgends</span>{% endif %}</small></td></tr>{% endfor %}</table>
{% else %}<p class="mut">Noch keine Tags vergeben.</p>{% endif %}
<div class="row" style="margin-top:12px;align-items:flex-end"><div style="flex:1 1 200px"><label for="new_tag">Farbe für einen Tag im Voraus festlegen</label><input type="text" id="new_tag" name="new_tag" placeholder="z. B. Familie" maxlength="30"></div>
<div style="flex:0 0 160px"><label for="new_color">Farbe</label><select id="new_color" name="new_color">{% for k, hx in palette.items() %}<option value="{{ k }}" style="color:{{ hx }}">● {{ _(pnames[k]) }}</option>{% endfor %}</select></div></div>
<p style="margin-bottom:0"><button class="btn pri">Speichern</button> <a class="btn" href="/">Zur Aufgabenliste</a> <a class="btn" href="/remotes">Zu den Speicherorten</a></p></div></form>
{% endblock %}""",

# ------------------------------------------------------------------ Notfallblatt
"emergency.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}{% set fl2 = session.pop('flash', None) %}{% if fl2 %}<div class="msg err flash" role="status">{{ fl2 }}</div>{% endif %}
<form method="post" action="/emergency.pdf" data-nodirty><div class="card"><h2>🆘 Notfallblatt</h2>
<p>Das PDF beschreibt für jede Aufgabe, wo die Daten liegen (Speicherort, Protokoll, Adresse, Pfad) und wie du ohne MirrorSync an sie herankommst: mit Explorer oder Finder, einem SFTP-Programm wie WinSCP oder FileZilla, mit rclone und bei Aufgaben vom Typ „Sicherung mit Versionen“ mit restic. Bei verschlüsselten Zielen stehen die nötigen rclone-Befehle drin.</p>
<div class="msg info">🔒 Passwörter stehen <b>nicht</b> im Blatt. Es gibt Leerzeilen, um sie von Hand einzutragen. Das ausgefüllte Blatt sicher aufbewahren (Tresor, Vertrauensperson). Benutzernamen, Adressen und Pfade stehen drin.</div>
{% if rows %}<table><tr><th class="selc"><input type="checkbox" checked aria-label="Alle auswählen" onclick="document.querySelectorAll('.emj').forEach(x=>x.checked=this.checked)"></th><th>Aufgabe</th><th class="hide-sm">Ziel</th></tr>
{% for r in rows %}<tr><td class="selc"><input type="checkbox" class="emj" name="jobs" value="{{ r.id }}" checked aria-label="{{ r.name }}"></td><td><b>{{ r.name }}</b>{% for t in r.tags %} {{ TAG(t) }}{% endfor %}{% if r.caution %} <span class="notei" title="{{ r.caution }}">⚠️</span>{% endif %}<br><small class="mut">{{ r.kind }}</small></td><td class="hide-sm"><code>{{ r.dest }}</code></td></tr>{% endfor %}</table>
<label class="check" style="margin-top:12px"><input type="checkbox" name="blanks" value="1" checked> Leerzeilen für Passwörter und eigene Notizen</label>
<label class="check"><input type="checkbox" name="remotes" value="1"> Auch Speicherorte aufnehmen, die keine der gewählten Aufgaben verwendet</label>
<p style="margin-bottom:0"><button class="btn pri">📄 PDF herunterladen</button></p>
{% else %}<p class="mut">Keine Aufgaben vorhanden.</p>{% endif %}</div></form>
<div class="hint">Tipp: Nach größeren Änderungen (neues Ziel, neues Passwort) ein neues Blatt drucken. Ein Blatt nur für eine Aufgabe gibt es auch im Log der Aufgabe (🆘 Notfallblatt).</div>
{% endblock %}""",

# ------------------------------------------------------------------ App verbinden
"app_connect.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
{% if err %}<div class="msg err flash" role="status">{{ err }}</div>{% endif %}
<div class="card"><h2>📱 App verbinden</h2>
<div style="display:flex;gap:20px;flex-wrap:wrap;align-items:flex-start">
<div style="flex:0 0 auto;background:#fff;padding:8px;border-radius:10px;line-height:0" class="qrbox">{{ qr }}</div>
<div style="flex:1 1 300px"><ol style="margin-top:0;padding-left:18px">
<li>MirrorSync-App auf dem Handy installieren (<a href="{{ releases }}" target="_blank" rel="noopener noreferrer">APK auf GitHub</a>, Datei MirrorSync-…-android.apk).</li>
<li>In der App auf <b>QR-Code scannen</b> tippen (beim ersten Start oder unter Server und Benachrichtigungen). Alternativ den Code mit der Kamera-App scannen und den Link öffnen.</li>
<li>Die App prüft die Adresse und verbindet sich. Danach meldest du dich wie im Browser an.</li></ol>
{% if token %}<div class="msg warn">🔑 Dieser QR-Code enthält einen neuen API-Schlüssel für die Benachrichtigungen der App. Er wird nur jetzt angezeigt. Nicht fotografieren oder weitergeben. Verwalten und widerrufen unter Einstellungen → API.</div>
{% else %}<div class="hint">Der Code enthält nur die Adresse. Für Benachrichtigungen im Hintergrund kann die App einen eigenen API-Schlüssel nutzen{% if roles %}, siehe unten{% endif %}.</div>{% endif %}
<form method="get" style="margin-top:10px"><label for="url">Adresse, unter der das Handy MirrorSync erreicht</label>
<div style="display:flex;gap:6px;flex-wrap:wrap"><input type="text" id="url" name="url" value="{{ url }}" style="flex:1;min-width:220px" inputmode="url" autocomplete="off"><button class="btn">QR-Code erneuern</button></div>
<div class="hint">Im Heimnetz z. B. <code>http://192.168.1.10:8080</code>, von unterwegs die Adresse hinter dem Reverse-Proxy (z. B. <code>https://sync.example.com</code>). Die feste Adresse unter Anmeldung und Sicherheit → Passkeys wird vorgeschlagen.</div></form>
<details style="margin-top:8px"><summary class="mut">Link anzeigen</summary><input type="text" readonly value="{{ link }}" onclick="this.select()" style="margin-top:6px"></details>
</div></div></div>
{% if roles and not token %}<form method="post"><input type="hidden" name="action" value="key"><input type="hidden" name="url" value="{{ url }}">
<div class="card"><h2>🔑 Mit API-Schlüssel für Benachrichtigungen</h2>
<p class="mut" style="margin-top:-4px">Die App fragt im Hintergrund nach neuen Ergebnissen. Mit einem eigenen API-Schlüssel klappt das auch, wenn die Anmeldung in der App abläuft. Der Schlüssel wird neu angelegt und steckt dann im QR-Code.</p>
<div class="row" style="align-items:flex-end"><div style="flex:0 1 260px"><label for="role">Rolle des Schlüssels</label><select id="role" name="role">{% for rid, r in roles.items() %}<option value="{{ rid }}" {{ "selected" if rid == default_role }}>{{ r.name }}</option>{% endfor %}</select></div>
<div><button class="btn pri">QR-Code mit neuem Schlüssel erzeugen</button></div></div>
<div class="hint">Empfohlen: „Nur lesen“. Die App braucht nur das Recht, Aufgaben anzusehen.</div></div></form>{% endif %}
{% endblock %}""",
}
