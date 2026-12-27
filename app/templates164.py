"""Vorlagen aus 1.64.0: Einstellungen > Sprache und die Schreibweise von Datum und Uhrzeit fuer JavaScript (deutsche
Quelltexte, uebersetzt ueber die i18n-Kataloge)."""

NEW = {
# msDt(wert, art): wie datefmt.py. wert = "2026-12-27 01:12", "27.12.2026 01:12" oder Sekunden seit 1970; art = short, date, hm
"datefmt.html": r"""{% set ds = DATE_STYLE() %}<script>window.msDt=(()=>{const D={{ ds[0]|tojson }},H12={{ (ds[1] == "12")|tojson }},P=n=>String(n).padStart(2,'0');
const F={'dmy.':(y,m,d)=>[d+'.'+m+'.'+y,d+'.'+m+'.'],'dmy/':(y,m,d)=>[d+'/'+m+'/'+y,d+'/'+m],'dmy-':(y,m,d)=>[d+'-'+m+'-'+y,d+'-'+m],'mdy/':(y,m,d)=>[m+'/'+d+'/'+y,m+'/'+d],iso:(y,m,d)=>[y+'-'+m+'-'+d,m+'-'+d]};
const T=(h,i,s)=>H12?(h%12||12)+':'+i+(s?':'+s:'')+(h>11?' PM':' AM'):h+':'+i+(s?':'+s:'');
return (v,k)=>{if(v==null||v==='')return '';if(typeof v==='number'){const x=new Date(v*1000);v=x.getFullYear()+'-'+P(x.getMonth()+1)+'-'+P(x.getDate())+' '+P(x.getHours())+':'+P(x.getMinutes())}
 v=String(v);let m=v.match(/^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d))?.*)?$/),y,mo,d;
 if(m)[y,mo,d]=[m[1],m[2],m[3]];else{m=v.match(/^(\d\d)\.(\d\d)\.(\d{4})(?: (\d\d):(\d\d)(?::(\d\d))?)?$/);if(!m)return v;[d,mo,y]=[m[1],m[2],m[3]]}
 const f=F[D](y,mo,d);if(k==='date')return f[0];if(k==='hm')return m[4]?T(m[4],m[5]):'';if(k==='short')return f[1]+(m[4]?' '+T(m[4],m[5]):'');return f[0]+(m[4]?' '+T(m[4],m[5],m[6]):'')}})();</script>""",

"language_settings.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
{% if msg %}<div class="msg ok flash" role="status">{{ msg }}</div>{% endif %}{% if err %}<div class="msg err flash" role="alert">{{ err }}</div>{% endif %}
{% if res %}<div class="msg ok" role="status">{{ _("„{0}“ übernommen: {1} eigene Texte, Stand {2} %.", res.status.name, res.status.custom_texts, res.status.percent) }}{% if res.empty %} {{ _("{0} Texte sind noch leer.", res.empty) }}{% endif %}{% if res.unknown %} {{ _("{0} Texte gibt es in dieser Version nicht, sie wurden übergangen.", res.unknown) }}{% endif %}</div>
{% if res.rejected %}<div class="card" id="rejected"><h2>{{ _("Nicht übernommen: {0} Texte", res.rejected|length) }}</h2>
<p class="mut" style="margin-top:0">Diese Übersetzungen passen nicht zum Original. Bitte in der Datei korrigieren und noch einmal hochladen. Bis dahin erscheint dort der Text der mitgelieferten Sprache oder Englisch.</p>
<table data-nofilter><tr><th>Original</th><th>Grund</th></tr>{% for r in res.rejected[:show_max] %}<tr><td><small style="white-space:pre-wrap;overflow-wrap:anywhere">{{ r.text|data }}</small></td><td><small>{{ r.reason }}</small></td></tr>{% endfor %}</table></div>{% endif %}{% endif %}
{% set dc = DATE_CHOICES() %}{% set ro = not can("system.settings") %}
<form method="post" class="card" id="lang"><fieldset {{ "disabled" if ro }} style="border:0;padding:0;margin:0"><h2>🌍 Vorgabe für alle</h2>
<div class="row"><div><label for="language">Standardsprache</label><select name="language" id="language">{% for c, n in LANGS() %}<option value="{{ c }}" {{ "selected" if c == d.language }}>{{ n|data }}</option>{% endfor %}</select></div>
<div><label for="date_format">Datum</label><select name="date_format" id="date_format"><option value="auto">Passend zur Sprache</option>{% for k, ex in dc[0] %}<option value="{{ k }}" {{ "selected" if k == d.date_format }}>{{ ex }}</option>{% endfor %}</select></div>
<div><label for="time_format">Uhrzeit</label><select name="time_format" id="time_format"><option value="auto">Passend zur Sprache</option>{% for k, ex in dc[1] %}<option value="{{ k }}" {{ "selected" if k == d.time_format }}>{{ ex }}</option>{% endfor %}</select></div></div>
<label class="check" style="margin-top:12px"><input type="checkbox" name="browser" {{ "checked" if d.browser }}> <span>Oberfläche wie im Browser: Jeder sieht die Sprache, die sein Browser bevorzugt, wenn es sie hier gibt</span></label>
<div class="hint">Die Standardsprache gilt für Benachrichtigungen, Berichte, API-Meldungen und alle ohne eigene Auswahl. Jeder Benutzer kann Sprache und Schreibweise unter <a href="/account#konto">Mein Konto</a> selbst wählen.</div>
<p style="margin-bottom:0"><button class="btn pri">Speichern</button></p></fieldset></form>

<div class="card" id="files"><h2>Sprachen</h2>
<table data-tbl="langs"><tr><th>Sprache</th><th class="hide-sm">Herkunft</th><th>Übersetzt</th><th style="text-align:right">Aktionen</th></tr>
{% for r in rows %}<tr><td><b>{{ r.name|data }}</b> <small class="mut">{{ r.code }}</small></td>
<td class="hide-sm">{{ {"shipped": "mitgeliefert", "custom": "eigene Datei", "shipped+custom": "mitgeliefert, mit eigenen Texten"}[r.origin] }}{% if r.custom_texts %}<br><small class="mut">{{ _("{0} eigene Texte", r.custom_texts) }}</small>{% endif %}</td>
<td>{% if r.code == "de" %}<span class="mut">Ausgangssprache</span>{% else %}<b>{{ r.percent }} %</b>{% if r.missing %} <a href="?missing={{ r.code|urlencode }}#missing">{{ _("{0} fehlen", r.missing) }}</a>{% endif %}{% endif %}</td>
<td style="text-align:right;white-space:nowrap"><a class="btn sm" href="/settings/language/{{ r.code }}.json" download title="Sprachdatei herunterladen">↓ JSON</a>{% if r.origin != "shipped" and can("system.languages") %}
<form class="inline" method="post" action="/settings/language/{{ r.code }}/delete" data-q="{{ _('Eigene Sprachdatei „{0}“ entfernen? Bei einer mitgelieferten Sprache gelten danach wieder deren Texte.', r.name) }}" onsubmit="return confirm(this.dataset.q)"><button class="btn sm del">Entfernen</button></form>{% endif %}</td></tr>{% endfor %}</table>
<p class="hint" style="margin-bottom:0">Fehlt ein Text, erscheint er auf Englisch und sonst auf Deutsch. Eigene Dateien liegen in <code>config/languages</code> und sind in jeder Sicherung mit den Dateien aus config enthalten.</p></div>

{% if miss is not none %}<div class="card" id="missing"><h2>{{ _("Fehlende Texte: {0} ({1})", miss_name, miss|length) }}</h2>
{% if miss %}<p class="mut" style="margin-top:0">In der heruntergeladenen Datei stehen diese Texte mit leerem Wert.</p><ul style="margin:0;padding-left:18px">{% for x in miss[:show_max] %}<li><small style="white-space:pre-wrap;overflow-wrap:anywhere">{{ x|data }}</small></li>{% endfor %}</ul>
{% if miss|length > show_max %}<p class="hint">{{ _("Angezeigt werden die ersten {0}, die Datei enthält alle.", show_max) }}</p>{% endif %}{% else %}<p class="mut" style="margin:0">Alles übersetzt.</p>{% endif %}</div>{% endif %}

{% if can("system.languages") %}<form method="post" action="/settings/language/upload" enctype="multipart/form-data" class="card" id="upload"><h2>Sprachdatei hochladen</h2>
<p class="mut" style="margin-top:0">Neue Sprache: <a href="/settings/language/xx.json" download>leere Vorlage</a> herunterladen, die leeren Werte übersetzen, hochladen. Vorhandene Sprache verbessern: ihre Datei herunterladen, Texte ändern, hochladen. Die Änderung gilt sofort, ohne neues Image.</p>
<style>@media(min-width:861px){.lfr>:first-child{flex:2}.lfr>:nth-child(2){flex:0 1 150px}}</style><div class="row lfr"><div><label for="lfile">Datei (JSON)</label><input type="file" name="file" id="lfile" accept=".json,application/json" required></div>
<div><label for="lcode">Kürzel</label><input type="text" name="code" id="lcode" maxlength="12" placeholder="nl" autocapitalize="none" spellcheck="false"></div>
<div><label for="lname">Name der Sprache</label><input type="text" name="name" id="lname" maxlength="40" placeholder="Nederlands"></div></div>
<div class="hint">Kürzel und Name können leer bleiben, wenn sie in der Datei unter <code>_meta</code> stehen.</div>
<label class="check"><input type="checkbox" name="merge"> <span>Frühere eigene Texte behalten, die in der Datei fehlen</span></label>
<div class="hint">Jeder Text wird geprüft: Platzhalter wie <code>&#123;0&#125;</code> und HTML müssen wie im Original sein. Was nicht passt, wird nicht übernommen und danach aufgelistet.</div>
<p style="margin-bottom:0"><button class="btn pri">Prüfen und übernehmen</button></p></form>{% endif %}
{% include "tabs_end.html" %}{% endblock %}""",
}
