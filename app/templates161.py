"""Vorlagen der Seiten aus 1.61.0 (deutsche Quelltexte, uebersetzt ueber die i18n-Kataloge wie templates.py)."""

NEW = {
# ------------------------------------------------------------------ Bausteine
"rules_editor.html": r"""{# Regeln Wenn/Dann/Wohin. Erwartet: rules (Liste), rprefix (Name des versteckten Felds), optional rjob (Aufgabe fuer den Test) #}
<input type="hidden" name="{{ rprefix }}" id="{{ rprefix }}" value="{{ rules|tojson|forceescape }}">
<div class="rules" id="{{ rprefix }}_box"></div>
<p style="display:flex;gap:8px;flex-wrap:wrap"><button type="button" class="btn sm" id="{{ rprefix }}_add">{{ ICON.plus }} Regel hinzufügen</button>
<button type="button" class="btn sm" id="{{ rprefix }}_test">🧪 Hätte beim letzten Lauf ausgelöst?</button></p>
<div id="{{ rprefix }}_res"></div>
<div class="hint">Die Regeln werden von oben nach unten geprüft, <b>die erste passende entscheidet</b> (senden, nicht senden oder in die Morgen-Zusammenfassung). Passt keine, geht nichts raus. {% if rjob is defined %}Regeln der Aufgabe kommen vor den globalen.{% else %}Regeln einer Aufgabe kommen vor diesen globalen.{% endif %} Leere Felder zählen nicht. Regeln für andere Ereignisse (z. B. fehlgeschlagene Anmeldung) gelten immer, auch wenn bei Läufen „nach Regeln“ nicht gewählt ist.</div>
<style>.rule{border:1px solid var(--bd);border-radius:10px;padding:8px 12px;margin:8px 0}.rule .rh{display:flex;gap:8px;align-items:center}.rule .rh b{flex:1}.rule .sec{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:flex-end;margin:6px 0}.rule .sec>div{flex:0 0 auto}.rule .lbl{font-weight:600;font-size:12px;color:var(--mut);margin-top:6px}.rule input[type=text],.rule input[type=time]{width:96px}.rule select{width:auto;max-width:260px}.rule label{font-size:12px}.rule .ck label{margin:0 8px 0 0;font-size:12.5px;display:inline-flex}.rule select[multiple]{min-height:70px}</style>
<script>(()=>{const H=document.getElementById({{ rprefix|tojson }}),B=document.getElementById({{ (rprefix ~ '_box')|tojson }}),RES=document.getElementById({{ (rprefix ~ '_res')|tojson }});
let R=[],M={events:[],jobs:[],groups:[],remotes:[]};try{R=JSON.parse(H.value||'[]')}catch(e){R=[]}
const DAYS=['Mo','Di','Mi','Do','Fr','Sa','So'],CH=[['smtp','E-Mail'],['telegram','Telegram'],['apprise','Apprise'],['webhook','Webhook']];
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const sel=(k,v,o,m)=>'<select data-k="'+k+'"'+(m?' multiple':'')+'>'+o.map(([a,b])=>'<option value="'+esc(a)+'"'+((m?(v||[]).includes(a):a===v)?' selected':'')+'>'+esc(b)+'</option>').join('')+'</select>';
const num=(k,l,r)=>'<div><label>'+l+'</label><input type="text" inputmode="numeric" data-k="'+k+'" value="'+esc(r[k]||'')+'"></div>';
const NUMK=['min_copied','min_deleted','min_errors','min_minutes','min_gb','streak','every_min'];
function save(){H.value=JSON.stringify(R)}
function draw(){B.innerHTML=R.length?'':'<div class="mut" style="margin:4px 0">'+'Noch keine Regel: Bei „nach Regeln“ geht dann nichts raus.'+'</div>';
 R.forEach((r,i)=>{r.event=r.event||'run';r.action=r.action||'send';r.match=r.match||'all';const run=r.event==='run'||r.event==='any';const d=document.createElement('div');d.className='rule';
  d.innerHTML='<div class="rh"><b>'+(i+1)+'.</b><input type="text" data-k="name" placeholder="'+'Name (optional)'+'" value="'+esc(r.name||'')+'" style="width:200px">'+
   '<button type="button" class="btn sm up" title="'+'nach oben'+'"'+(i?'':' disabled')+'>▲</button><button type="button" class="btn sm dn" title="'+'nach unten'+'"'+(i<R.length-1?'':' disabled')+'>▼</button><button type="button" class="btn sm del" title="'+'Regel entfernen'+'">✕</button></div>'+
  '<div class="lbl">'+'WENN'+'</div><div class="sec"><div><label>'+'Ereignis'+'</label>'+sel('event',r.event,[['run','Lauf einer Aufgabe'],['any','jedes Ereignis']].concat(M.events.map(e=>[e.id,e.label])))+'</div>'+
   '<div><label>'+'Bedingungen'+'</label>'+sel('match',r.match,[['all','alle müssen passen (und)'],['any','eine reicht (oder)']])+'</div>'+
   (run?'<div><label>'+'Ergebnis'+'</label>'+sel('status',r.status||'any',[['any','egal'],['ok','erfolgreich'],['fail','fehlgeschlagen'],['stopped','gestoppt']])+'</div>'+
   '<div><label>'+'Lauf-Art'+'</label>'+sel('kind',r.kind||'any',[['any','egal'],['real','echter Lauf'],['dry','Testlauf'],['verify','Prüflauf'],['restoretest','Wiederherstellungs-Test']])+'</div>':'')+'</div>'+
  (run?'<div class="sec">'+num('min_errors','Fehler ab',r)+num('min_deleted','gelöscht ab',r)+num('min_copied','kopiert ab',r)+num('min_gb','Daten ab (GB)',r)+num('min_minutes','Dauer ab (Min.)',r)+num('streak','ab X Fehlern in Folge',r)+
   '<div class="ck"><label><input type="checkbox" data-b="zero_copied"'+(r.zero_copied?' checked':'')+'> '+'nichts kopiert (genau 0)'+'</label><label><input type="checkbox" data-b="recovered"'+(r.recovered?' checked':'')+'> '+'wieder ok nach Fehler'+'</label></div></div>':'')+
  '<div class="sec"><div><label>'+'von'+'</label><input type="time" data-k="from" value="'+esc(r.from||'')+'"></div><div><label>'+'bis'+'</label><input type="time" data-k="to" value="'+esc(r.to||'')+'"></div>'+
   '<div class="ck"><label style="display:block">'+'Tage (leer = alle)'+'</label>'+DAYS.map((n,k)=>'<label><input type="checkbox" data-d="'+k+'"'+((r.days||[]).includes(k)?' checked':'')+'> '+n+'</label>').join('')+'</div></div>'+
  '<div class="sec">'+(M.jobs.length?'<div><label>'+'nur diese Aufgaben'+'</label>'+sel('jobs',r.jobs||[],M.jobs.map(j=>[j.id,j.name]),1)+'</div>':'')+
   (M.groups.length?'<div><label>'+'nur diese Gruppen'+'</label>'+sel('groups',r.groups||[],M.groups.map(j=>[j.id,j.name]),1)+'</div>':'')+
   (M.remotes.length?'<div><label>'+'Ziel-Speicherort'+'</label>'+sel('dest_remote',r.dest_remote||'',[['','egal']].concat(M.remotes.map(x=>[x,x])))+'</div>':'')+'</div>'+
  '<div class="lbl">'+'DANN'+'</div><div class="sec"><div>'+sel('action',r.action,[['send','senden'],['skip','nicht senden'],['summary','in die Morgen-Zusammenfassung']])+'</div>'+(r.action==='send'?num('every_min','höchstens alle … Minuten',r):'')+'</div>'+
  (r.action==='send'?'<div class="lbl">'+'WOHIN (leer = alle eingeschalteten Kanäle)'+'</div><div class="sec ck">'+CH.map(([k,n])=>'<label><input type="checkbox" data-c="'+k+'"'+((r.channels||[]).includes(k)?' checked':'')+'> '+n+'</label>').join('')+'<small class="mut">'+'Glocke und Home Assistant bekommen immer alles.'+'</small></div>':'');
  d.querySelectorAll('[data-k]').forEach(x=>x.addEventListener('change',()=>{const k=x.dataset.k;
    r[k]=x.multiple?[...x.selectedOptions].map(o=>o.value):(NUMK.includes(k)?(parseInt(x.value,10)||0):x.value);save();if(['event','action'].includes(k))draw()}));
  d.querySelectorAll('[data-b]').forEach(x=>x.addEventListener('change',()=>{r[x.dataset.b]=x.checked;save()}));
  d.querySelectorAll('[data-d]').forEach(x=>x.addEventListener('change',()=>{r.days=[...d.querySelectorAll('[data-d]:checked')].map(y=>+y.dataset.d);save()}));
  d.querySelectorAll('[data-c]').forEach(x=>x.addEventListener('change',()=>{r.channels=[...d.querySelectorAll('[data-c]:checked')].map(y=>y.dataset.c);save()}));
  d.querySelector('.del').onclick=()=>{R.splice(i,1);save();draw()};
  d.querySelector('.up').onclick=()=>{[R[i-1],R[i]]=[R[i],R[i-1]];save();draw()};d.querySelector('.dn').onclick=()=>{[R[i+1],R[i]]=[R[i],R[i+1]];save();draw()};B.append(d)})}
document.getElementById({{ (rprefix ~ '_add')|tojson }}).onclick=()=>{R.push({event:'run',status:'fail',kind:'any',action:'send',match:'all',days:[]});save();draw()};
document.getElementById({{ (rprefix ~ '_test')|tojson }}).onclick=async()=>{const f=new FormData();f.append('rules',H.value);{% if rjob %}f.append('job_id',{{ rjob|tojson }});{% endif %}
 RES.innerHTML='<p class="hint">'+'Prüfe …'+'</p>';let d;try{d=await (await fetch('/notify/rules/test',{method:'POST',body:f,headers:{Accept:'application/json'}})).json()}catch(e){d={ok:false}}
 if(!d.ok){RES.innerHTML='<div class="msg err">'+'Fehler'+'</div>';return}
 const A={send:'✉️ '+'senden',skip:'🚫 '+'nicht senden',summary:'🌅 '+'Morgen-Zusammenfassung',none:'– '+'keine Regel passt'};
 RES.innerHTML=d.results.length?'<table><tr><th>'+'Aufgabe'+'</th><th>'+'Letzter Lauf'+'</th><th>'+'Ergebnis'+'</th></tr>'+d.results.map(x=>'<tr><td>'+esc(x.job)+'</td><td><small>'+esc(x.start)+' · '+esc(x.status)+'</small></td><td>'+A[x.action]+(x.rule?' <small class="mut">('+'Regel'+' '+x.rule+')</small>':'')+'</td></tr>').join('')+'</table>':'<p class="hint">'+'Noch keine Läufe.'+'</p>'};
fetch('/notify/rules/meta',{headers:{Accept:'application/json'}}).then(r=>r.json()).then(d=>{if(d.ok)M=d;draw()}).catch(()=>draw());draw()})();</script>""",

"flag_picker.html": r"""{# Gaengige rclone-Optionen zum Anhaken (seit 1.61.0). Schreibt in das Feld extra_flags. #}
<details class="flagpick" style="margin:6px 0 10px"><summary class="btn sm">☑ Gängige Zusatz-Optionen zum Anhaken</summary>
<div class="hint" style="margin:6px 0">Ein Haken trägt die Option oben ins Feld ein, ohne Haken wird sie wieder entfernt. Was hier nicht steht, schreibst du weiter von Hand ins Feld.</div>
<div class="flaggrid">{% for g in [
 ("Stabilität bei langsamen oder wackeligen Verbindungen", [
  ("--timeout", "15m", "Zeitlimit, bis eine stockende Übertragung abbricht (Standard 5m). Hilft bei großen Dateien zur NAS über SMB."),
  ("--contimeout", "2m", "Zeitlimit für den Verbindungsaufbau (Standard 1m)."),
  ("--low-level-retries", "20", "Wie oft einzelne Netzwerk-Aufrufe wiederholt werden (Standard 10)."),
  ("--retries", "5", "Wie oft der ganze Abgleich bei Fehlern wiederholt wird (Standard 3)."),
  ("--multi-thread-streams", "0", "Große Dateien nicht in mehreren Teilen gleichzeitig hochladen. 0 = aus; hilft, wenn große Dateien zweimal übertragen werden oder abbrechen."),
  ("--ignore-errors", "", "Bei Fehlern trotzdem im Ziel löschen, was in der Quelle fehlt (Vorsicht)."),
 ]),
 ("Tempo", [
  ("--transfers", "2", "So viele Dateien gleichzeitig übertragen (Standard 4)."),
  ("--checkers", "4", "So viele Dateien gleichzeitig vergleichen (Standard 8)."),
  ("--fast-list", "", "Ordner in einem Rutsch auflisten. Schneller bei vielen Dateien, braucht mehr Speicher."),
  ("--bwlimit", "10M", "Bandbreite begrenzen, z. B. 10M = 10 MB/s. Ersetzt die Einstellung „Bandbreite“."),
 ]),
 ("Vergleichen und Übertragen", [
  ("--size-only", "", "Nur die Größe vergleichen, nicht die Änderungszeit."),
  ("--ignore-existing", "", "Dateien, die es im Ziel schon gibt, nie überschreiben."),
  ("--update", "", "Dateien überspringen, die im Ziel neuer sind."),
  ("--no-update-modtime", "", "Änderungszeit im Ziel nicht nachträglich anpassen (hilft bei Zielen, die das nicht können)."),
  ("--use-server-modtime", "", "Änderungszeit des Servers statt der gespeicherten verwenden (schneller bei S3 und ähnlichen)."),
  ("--max-age", "30d", "Nur Dateien, die jünger sind als z. B. 30d (30 Tage)."),
  ("--min-age", "1h", "Nur Dateien, die älter sind als z. B. 1h (noch offene Dateien auslassen)."),
  ("--links", "", "Symbolische Links als Links übertragen (nur lokale Ordner)."),
 ]),
 ("Fehlersuche", [
  ("--log-level", "DEBUG", "Ausführliches Log: zeigt jeden Schritt, z. B. warum eine Datei erneut übertragen wird."),
  ("--dump", "headers", "Netzwerk-Kopfzeilen ins Log schreiben (sehr ausführlich)."),
 ])] %}<div class="flaggrp"><b>{{ g[0] }}</b>{% for f, v, h in g[1] %}<div class="flagrow"><label class="check" style="margin:0"><input type="checkbox" class="flagcb" data-f="{{ f }}"> <code>{{ f }}</code></label>{% if v %}<input type="text" class="flagval" data-f="{{ f }}" value="{{ v }}" aria-label="{{ f }}">{% endif %}<small class="mut">{{ h }}</small></div>{% endfor %}</div>{% endfor %}</div>
<style>.flaggrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:10px 18px}.flaggrp b{display:block;margin:6px 0 2px}.flagrow{display:grid;grid-template-columns:auto 90px;gap:2px 8px;align-items:center;padding:3px 0;border-bottom:1px dashed var(--bd)}.flagrow small{grid-column:1/-1}.flagrow .flagval{padding:3px 6px}</style>
<script>(()=>{const F=document.getElementById('extra_flags');if(!F)return;
const tok=()=>F.value.match(/(?:[^\s"']+|"[^"]*"|'[^']*')+/g)||[];
function parse(){const t=tok(),m={};for(let i=0;i<t.length;i++){const x=t[i];if(!x.startsWith('--'))continue;let [k,v]=x.split('=');if(v===undefined&&t[i+1]&&!t[i+1].startsWith('--')&&document.querySelector('.flagval[data-f="'+k+'"]')){v=t[i+1];i++}m[k]=v===undefined?true:v}return m}
function sync(){const m=parse();document.querySelectorAll('.flagcb').forEach(c=>{const k=c.dataset.f;c.checked=k in m;const v=document.querySelector('.flagval[data-f="'+k+'"]');if(v&&typeof m[k]==='string')v.value=m[k]})}
function write(){const t=tok(),out=[];for(let i=0;i<t.length;i++){const x=t[i],k=x.split('=')[0];const cb=document.querySelector('.flagcb[data-f="'+k+'"]');
  if(cb){if(!x.includes('=')&&document.querySelector('.flagval[data-f="'+k+'"]')&&t[i+1]&&!t[i+1].startsWith('--'))i++;continue}out.push(x)}
  document.querySelectorAll('.flagcb:checked').forEach(c=>{const v=document.querySelector('.flagval[data-f="'+c.dataset.f+'"]');out.push(c.dataset.f+(v&&v.value.trim()?' '+v.value.trim():''))});
  F.value=out.join(' ');F.dispatchEvent(new Event('input',{bubbles:true}))}
document.querySelectorAll('.flagcb').forEach(c=>c.addEventListener('change',write));
document.querySelectorAll('.flagval').forEach(v=>v.addEventListener('change',()=>{const c=document.querySelector('.flagcb[data-f="'+v.dataset.f+'"]');if(c){c.checked=true;write()}}));
F.addEventListener('input',e=>{if(e.isTrusted)sync()});sync()})();</script></details>""",

"ft_dialog.html": r"""<dialog id="ftdlg" class="pvdlg" style="width:min(760px,96vw)"><div style="display:flex;align-items:center;gap:10px"><h3 style="margin:0;flex:1">🧪 Dateifilter testen</h3><button type="button" class="btn sm" onclick="document.getElementById('ftdlg').close()">Schließen</button></div>
<p class="hint">Prüft mit den Ausschlüssen und Größenfiltern aus dem Formular (auch ungespeichert), welche Dateien die Aufgabe mitnimmt. Nichts wird kopiert.</p>
<label for="ft_paths">Pfade zum Testen (eine Zeile je Pfad, Ordner mit / am Ende)</label>
<textarea id="ft_paths" rows="5" spellcheck="false" placeholder="Fotos/2026/urlaub.jpg&#10;Temp/&#10;Projekte/alt/bericht.docx&#10;~$notiz.docx"></textarea>
<p><button type="button" class="btn pri sm" id="ft_go">Pfade testen</button> <button type="button" class="btn sm" id="ft_src" title="Liest die echten Dateien der Quelle (bis 2000 Einträge, 6 Ebenen tief)">Mit der Quelle testen</button> <span class="hint" id="ft_msg"></span></p>
<div id="ft_out" style="max-height:50vh;overflow:auto"></div>
<script>(()=>{const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const fill=(s,...a)=>a.reduce((x,v,i)=>x.split('{'+i+'}').join(v),s);
async function run(src){const f=document.getElementById('jobform'),fd=new FormData();
  ['source','excludes','min_size','max_size','selection'].forEach(k=>{const e=f.querySelector('[name="'+k+'"]');if(e)fd.append(k,e.value)});
  ['include_source_dir','nosync','delete_excluded'].forEach(k=>{const e=f.querySelector('[name="'+k+'"]');if(e&&e.checked)fd.append(k,'1')});
  {% if job_id %}fd.append('job_id',{{ job_id|tojson }});{% endif %}fd.append('paths',$('ft_paths').value);if(src)fd.append('from_source','1');
  $('ft_msg').textContent='Prüfe …';$('ft_out').innerHTML='';
  let d;try{d=await (await fetch('/jobs/filter-test',{method:'POST',body:fd,headers:{Accept:'application/json'}})).json()}catch(e){d={ok:false,error:String(e)}}
  if(!d.ok){$('ft_msg').textContent=d.error||'Fehler';return}
  $('ft_msg').textContent=fill('{0} mitgenommen, {1} ausgelassen',d.included,d.excluded);
  $('ft_out').innerHTML=(d.note?'<div class="msg info">'+esc(d.note)+'</div>':'')+'<table><tr><th></th><th>Pfad</th></tr>'+d.items.map(x=>'<tr><td>'+(x.included?'<span class="tag ok">✓ mit</span>':'<span class="tag fehler">✗ ohne</span>')+'</td><td><code>'+esc(x.path)+'</code></td></tr>').join('')+'</table>'}
$('ft_go').onclick=()=>run(false);$('ft_src').onclick=()=>run(true)})();</script></dialog>""",

# ------------------------------------------------------------------ Glocke (ganze Liste)
"bell.html": r"""{% extends "base.html" %}{% block title %}Glocke{% endblock %}
{% block subtitle %}<p>Alle Meldungen: Läufe, Warnungen, Anmeldungen, Sicherungen, Updates und Hinweise.</p>{% endblock %}
{% block actions %}<form class="inline" method="post" action="/bell/read"><input type="hidden" name="all" value="1"><button class="btn">✓ Alle gelesen</button></form>
<form class="inline" method="post" action="/bell/delete" onsubmit="return confirm(this.dataset.q)" data-q="{{ _('Alle Meldungen aus deiner Glocke löschen? Andere Benutzer behalten ihre.') }}"><input type="hidden" name="all" value="1"><button class="btn del">Alle löschen</button></form>{% endblock %}
{% block body %}
<div class="card" style="padding:6px 8px">{% if not rows %}<div class="empty">Keine Meldungen.</div>{% else %}
<table><tr><th style="width:30px"></th><th>Meldung</th><th class="hide-sm">Zeit</th><th style="text-align:right">Aktionen</th></tr>
{% for r in rows %}<tr style="{{ '' if r.read else 'font-weight:600' }}"><td>{{ {"ok": "✅", "err": "❌", "warn": "⚠️"}.get(r.level, "ℹ️") }}</td>
<td>{% if r.link %}<a href="{{ r.link }}">{{ _(r.title) }}</a>{% else %}{{ _(r.title) }}{% endif %}{% if r.job_name %} <small class="mut">· {{ r.job_name }}</small>{% endif %}{% if r.body %}<br><small class="mut" style="white-space:pre-line;font-weight:400">{{ r.body }}</small>{% endif %}<div class="mut hide-sm" style="display:none"></div></td>
<td class="hide-sm"><small>{{ r.ts|dt }}</small></td>
<td style="text-align:right;white-space:nowrap"><form class="inline" method="post" action="/bell/read"><input type="hidden" name="seqs" value="{{ r.seq }}"><input type="hidden" name="read" value="{{ 0 if r.read else 1 }}"><button class="btn sm" title="{{ 'Als ungelesen markieren' if r.read else 'Als gelesen markieren' }}">{{ "○" if r.read else "✓" }}</button></form>
<form class="inline" method="post" action="/bell/delete"><input type="hidden" name="seqs" value="{{ r.seq }}"><button class="btn sm del" title="Löschen">✕</button></form></td></tr>{% endfor %}</table>{% endif %}</div>
<p class="hint">Jeder Benutzer hat seinen eigenen Stand: Gelesen und gelöscht gilt nur für dich. Du siehst nur Meldungen zu Aufgaben und Bereichen, für die du Rechte hast. Alte Meldungen werden nach der unter <a href="/settings/automation#bell">Abläufe und Glocke</a> eingestellten Zeit entfernt.</p>
{% endblock %}""",

# ------------------------------------------------------------------ Live-Grafik
"live.html": r"""{% extends "base.html" %}{% block title %}{{ job.name }} · Live{% endblock %}
{% block subtitle %}<p class="path">{{ job.source }} → {{ job.dest }}</p>{% endblock %}
{% block actions %}<a class="btn" href="/job/{{ job_id }}/log">Log</a> <a class="btn" href="/">Zurück</a>{% endblock %}
{% block body %}
<style>.lvgrid{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:14px}@media(max-width:900px){.lvgrid{grid-template-columns:1fr}}
.lvc{position:relative}.lvc svg{width:100%;height:190px;display:block}.lvc .lab{position:absolute;left:8px;top:6px;font-size:13px;font-weight:600}.lvc .lab small{font-weight:400;color:var(--mut)}
.lvk{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:14px}.lvk b{font-weight:600;text-align:right;font-variant-numeric:tabular-nums}
.lvbig{font-size:30px;font-weight:700;font-variant-numeric:tabular-nums}.lvcur{font:12.5px/1.6 ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere;max-height:180px;overflow:auto}
.lvbar{height:10px;background:var(--bd);border-radius:5px;overflow:hidden;margin:6px 0}.lvbar i{display:block;height:100%;background:var(--acc);transition:width .5s}</style>
{% if forecast and forecast.available %}<p class="hint" style="margin:0 0 10px">🔮 {{ _("Vorhersage für einen Lauf: {0} ({1}).", forecast.text, forecast.based_on) }}</p>{% endif %}
<div id="lvnone" class="msg info" hidden>Gerade läuft kein Lauf dieser Aufgabe. Die Grafik erscheint, sobald ein Lauf startet. <a href="/job/{{ job_id }}/log">Zum Log</a></div>
<div class="lvgrid" id="lvmain">
<div><div class="card lvc"><div class="lab">Daten <small id="lv_bt"></small></div><svg id="cb" viewBox="0 0 600 190" preserveAspectRatio="none"></svg></div>
<div class="card lvc"><div class="lab">Elemente <small id="lv_ft"></small></div><svg id="cf" viewBox="0 0 600 190" preserveAspectRatio="none"></svg></div>
<div class="card"><b>Gerade übertragen</b><div class="lvcur" id="lv_cur"><span class="mut">–</span></div></div></div>
<div><div class="card"><div class="lvbig" id="lv_pct">0 %</div><div class="lvbar"><i id="lv_bar" style="width:0"></i></div>
<div class="lvk"><span>Status</span><b id="lv_state">–</b><span>Elemente</span><b id="lv_items">–</b><span>Daten</span><b id="lv_bytes">–</b>
<span>Tempo</span><b id="lv_speed">–</b><span>Vergangen</span><b id="lv_el">–</b><span>Verbleibend</span><b id="lv_eta">–</b><span>Geprüft</span><b id="lv_checks">–</b><span>Fehler</span><b id="lv_err">0</b></div>
{% if can("jobs.run") %}<p style="margin:14px 0 6px;display:flex;gap:8px;flex-wrap:wrap"><button type="button" class="btn" id="lv_pause">⏸ Pause</button><form class="inline" method="post" action="/job/{{ job_id }}/stop" onsubmit="return confirm(this.dataset.q)" data-q="{{ _('Lauf wirklich stoppen?') }}"><button class="btn del">⏹ Stopp</button></form></p>
<label for="lv_wd">Wenn fertig</label><select id="lv_wd" {{ "" if can_end else "disabled" }}>{% for k, n in opts %}<option value="{{ k }}">{{ n }}</option>{% endfor %}</select>
{% if not can_end %}<div class="hint">Zum Ändern fehlt dir das Recht „Skripte, Snapshots und Wake-on-LAN einrichten“.</div>{% endif %}{% endif %}
<label class="check" style="margin-top:8px"><input type="checkbox" id="lv_close"> Nach dem Ende automatisch zum Log</label></div>
<div class="hint">Gestrichelt: Hochrechnung bis zum Ende mit dem aktuellen Tempo. Die Werte kommen alle 2 Sekunden direkt von rclone.</div></div></div>
<script>(()=>{const $=id=>document.getElementById(id),JID={{ job_id|tojson }};let paused=false,wdSet=false,ended=false;
const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const B=n=>{n=+n||0;const u=['B','KB','MB','GB','TB'];let i=0;while(n>=1024&&i<4){n/=1024;i++}return (i?n.toFixed(n<10?2:1):n.toFixed(0)).replace('.',',')+' '+u[i]};
const T=s=>{if(s==null||!isFinite(s))return '–';s=Math.max(0,Math.round(s));const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=s%60;return (h?h+':'+String(m).padStart(2,'0'):m)+':'+String(x).padStart(2,'0')};
const N=n=>(+n||0).toLocaleString();
try{$('lv_close').checked=localStorage.getItem('ms-liveclose')==='1'}catch(e){}$('lv_close').onchange=()=>{try{localStorage.setItem('ms-liveclose',$('lv_close').checked?'1':'0')}catch(e){}};
function chart(svg,pts,key,tkey,col,eta){const W=600,H=190,P=4;if(!pts.length){svg.innerHTML='';return}
  const t0=pts[0].t,tl=pts[pts.length-1].t,tend=Math.max(tl+(eta||0),tl,1);const ymax=Math.max(1,...pts.map(p=>Math.max(p[tkey]||0,p[key]||0)));
  const X=t=>P+(t-t0)/(Math.max(1,tend-t0))*(W-2*P),Y=v=>H-P-(v/ymax)*(H-2*P-18);
  let d='M'+X(t0)+','+Y(0);pts.forEach(p=>d+=' L'+X(p.t).toFixed(1)+','+Y(p[key]).toFixed(1));const last=pts[pts.length-1];
  const area=d+' L'+X(last.t).toFixed(1)+','+(H-P)+' L'+X(t0)+','+(H-P)+' Z';
  let proj='';if(eta&&last[tkey]>last[key])proj='<path d="M'+X(last.t).toFixed(1)+','+Y(last[key]).toFixed(1)+' L'+X(tend).toFixed(1)+','+Y(last[tkey]).toFixed(1)+'" stroke="'+col+'" stroke-dasharray="5 4" fill="none" stroke-width="2"/>';
  const tot='<path d="M'+P+','+Y(last[tkey])+' L'+(W-P)+','+Y(last[tkey])+'" stroke="var(--bd2)" stroke-dasharray="2 3" fill="none"/>';
  const ps=pts.filter(p=>p.p).map(p=>'<rect x="'+(X(p.t)-1)+'" y="18" width="3" height="'+(H-22)+'" fill="var(--warn-soft)"/>').join('');
  svg.innerHTML=tot+ps+'<path d="'+area+'" fill="'+col+'" opacity=".18"/><path d="'+d+'" stroke="'+col+'" fill="none" stroke-width="2"/>'+proj}
async function tick(){let d;try{d=await (await fetch('/job/'+JID+'/live.json',{headers:{Accept:'application/json'}})).json()}catch(e){setTimeout(tick,4000);return}
  if(!d.active){$('lvnone').hidden=false;$('lvmain').style.opacity=.5;setTimeout(tick,5000);return}
  $('lvnone').hidden=true;$('lvmain').style.opacity=1;const c=d.cur||{},s=d.samples||[];
  const pct=c.total_bytes?Math.min(100,Math.floor(c.bytes*100/c.total_bytes)):(c.total_files?Math.floor(c.files*100/c.total_files):0);
  $('lv_pct').textContent=(d.running?pct:(d.status==='ok'?100:pct))+' %';$('lv_bar').style.width=(d.running?pct:(d.status==='ok'?100:pct))+'%';
  $('lv_state').textContent=d.running?(d.paused?'pausiert':'läuft'):({ok:'fertig',fehler:'Fehler',gestoppt:'gestoppt',abgebrochen:'abgebrochen'}[d.status]||'beendet');
  $('lv_items').textContent=N(c.files)+' / '+N(c.total_files);$('lv_bytes').textContent=B(c.bytes)+' / '+B(c.total_bytes);
  $('lv_speed').textContent=d.running&&!d.paused?B(c.speed)+'/s':'–';$('lv_el').textContent=T(d.elapsed);$('lv_eta').textContent=d.running?T(c.eta):'–';
  $('lv_checks').textContent=N(c.checks)+' / '+N(c.total_checks);$('lv_err').textContent=N(c.errors);
  $('lv_bt').textContent=B(c.bytes)+' / '+B(c.total_bytes);$('lv_ft').textContent=N(c.files)+' / '+N(c.total_files);
  const eta=d.running&&c.eta?c.eta:0;chart($('cb'),s,'b','tb','var(--acc)',eta);
  const fe=d.running&&c.speed&&c.total_files>c.files&&s.length>3?(c.total_files-c.files)/Math.max(.01,(s[s.length-1].f-s[0].f)/Math.max(1,s[s.length-1].t-s[0].t)):eta;
  chart($('cf'),s,'f','tf','var(--ok)',isFinite(fe)?Math.min(fe,86400*7):eta);
  $('lv_cur').innerHTML=(c.current||[]).length?(c.current.map(x=>'<div>▶ '+esc(x.name)+' <span class="mut">'+(x.pct||0)+' %'+(x.size?' · '+B(x.size):'')+(x.speed?' · '+B(x.speed)+'/s':'')+'</span></div>').join('')):'<span class="mut">–</span>';
  paused=d.paused;const pb=$('lv_pause');if(pb){pb.textContent=paused?'▶ Fortsetzen':'⏸ Pause';pb.disabled=!d.running}
  if(!wdSet&&$('lv_wd')){$('lv_wd').value=d.when_done||'';wdSet=true}
  if(!d.running&&!ended){ended=true;if($('lv_close').checked){setTimeout(()=>location.href='/job/'+JID+'/log',2500)}}
  setTimeout(tick,d.running?2000:10000)}
const pb=$('lv_pause');if(pb)pb.onclick=async()=>{const f=new FormData();f.append('on',paused?'0':'1');await fetch('/job/'+JID+'/live/pause',{method:'POST',body:f,headers:{Accept:'application/json'}});tick()};
const wd=$('lv_wd');if(wd)wd.onchange=async()=>{const f=new FormData();f.append('action',wd.value);const r=await (await fetch('/job/'+JID+'/live/when-done',{method:'POST',body:f,headers:{Accept:'application/json'}})).json();if(!r.ok)alert(r.error)};
tick()})();</script>
{% endblock %}""",

# ------------------------------------------------------------------ Schnellansicht (mobil)
"quick.html": r"""{% extends "base.html" %}{% block title %}Schnellansicht{% endblock %}
{% block body %}
<style>.qgrid{display:grid;gap:12px;max-width:640px}.qnum{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.qnum a{display:flex;flex-direction:column;align-items:center;padding:12px 6px;border:1px solid var(--bd);border-radius:12px;color:inherit;text-decoration:none;background:var(--card)}.qnum b{font-size:28px}.qnum span{font-size:12px;color:var(--mut)}
.qfav{display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid var(--bd)}.qfav:last-child{border:0}.qfav .n{flex:1;min-width:0}.qfav .btn{min-width:64px;padding:10px 14px}</style>
<div class="qgrid">
<div class="qnum"><a href="/"><b class="laeuft">{{ running|length }}</b><span>laufen</span></a><a href="/?status=fehler"><b class="{{ 'fehler' if failed }}">{{ failed|length }}</b><span>fehlgeschlagen</span></a><a href="/notifications"><b>{{ unread }}</b><span>ungelesen</span></a></div>
{% if running %}<div class="card"><h2>Läuft gerade</h2>{% for jid in running %}{% set p = progress.get(jid) or {} %}<div class="qfav"><div class="n"><a href="/job/{{ jid }}/live"><b>{{ jobs[jid].name }}</b></a><br><small class="mut">{{ p.progress or 0 }} %{% if p.stats %} · {{ p.stats }}{% endif %}</small></div><a class="btn" href="/job/{{ jid }}/live">📈</a></div>{% endfor %}</div>{% endif %}
<div class="card"><h2>★ Favoriten</h2>{% if not fav %}<p class="mut">Noch keine Favoriten. Tippe in der Aufgabenliste auf den Stern ☆, um eine Aufgabe hier und oben im Dashboard anzuheften.</p>{% endif %}
{% for jid in fav %}{% set j = jobs[jid] %}<div class="qfav"><div class="n"><b>{{ j.name }}</b><br><small class="mut">{% if jid in running %}läuft{% elif j.last_status %}{{ STATUS.get(j.last_status, j.last_status) }} · {{ j.last_run }}{% else %}noch nie{% endif %}</small></div>
{% if jid in running %}<a class="btn" href="/job/{{ jid }}/live">📈</a>{% elif can("jobs.run") %}<form class="inline" method="post" action="/job/{{ jid }}/run"><button class="btn pri">{{ ICON.play }} Start</button></form>{% endif %}</div>{% endfor %}</div>
<div class="card"><h2>🔔 Glocke</h2>{% if not bell %}<p class="mut">Keine Meldungen.</p>{% endif %}
{% for r in bell %}<div class="qfav"><div class="n" style="{{ '' if r.read else 'font-weight:600' }}">{{ {"ok": "✅", "err": "❌", "warn": "⚠️"}.get(r.level, "ℹ️") }} {% if r.link %}<a href="{{ r.link }}">{{ _(r.title) }}</a>{% else %}{{ _(r.title) }}{% endif %}<br><small class="mut" style="font-weight:400">{{ r.ts|dt }}</small></div></div>{% endfor %}
<p style="margin:8px 0 0"><a class="btn sm" href="/notifications">Alle anzeigen</a> <form class="inline" method="post" action="/bell/read"><input type="hidden" name="all" value="1"><input type="hidden" name="back" value="/quick"><button class="btn sm">Alle gelesen</button></form></p></div>
</div>
{% endblock %}""",

# ------------------------------------------------------------------ Einblicke (Übersicht)
"insights.html": r"""{% extends "base.html" %}{% block title %}Einblicke{% endblock %}
{% block subtitle %}<p>Übersichten über Aufgaben, Speicherorte und Dateien.</p>{% endblock %}
{% block body %}
<style>.igrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}.igrid a{display:block;padding:16px 18px;border:1px solid var(--bd);border-radius:12px;background:var(--card);color:inherit;text-decoration:none;box-shadow:var(--shadow)}.igrid a:hover{border-color:var(--acc)}.igrid b{font-size:16px;display:block;margin-bottom:4px}.igrid small{color:var(--mut)}</style>
<div class="igrid">
<a href="/quick"><b>📱 Schnellansicht</b><small>Status, Glocke und Favoriten mit Start-Knopf, fürs Handy.</small></a>
<a href="/notifications"><b>🔔 Glocke</b><small>Alle Meldungen an einem Ort, als gelesen markieren oder löschen.</small></a>
<a href="/timeline"><b>🕘 Ereignis-Zeitleiste</b><small>Läufe, Anmeldungen, Änderungen und Updates in einer Liste, filterbar.</small></a>
{% if can("jobs.view") %}<a href="/diagram"><b>🕸 Diagramm</b><small>Quellen, Aufgaben, Ketten, Gruppen und Ziele auf einen Blick.</small></a>{% endif %}
{% if can("remotes.view") %}<a href="/remotes/health"><b>🩺 Speicherort-Gesundheit</b><small>Antwortzeit, Erreichbarkeit und Abbrüche der letzten Tage.</small></a>{% endif %}
{% if can("files.view") %}<a href="/files/search"><b>🔍 Dateisuche</b><small>Dateien über alle Speicherorte finden (Index).</small></a>
<a href="/files/treemap"><b>🧱 Ordner-Größen</b><small>Kachelgrafik: wo der Platz auf einem Speicherort hingeht.</small></a>{% endif %}
{% if can("files.delete") %}<a href="/files/cleanup"><b>🧹 Bereinigen</b><small>Leere Ordner, abgebrochene Übertragungen und Temp-Dateien finden und nach Freigabe löschen.</small></a>{% endif %}
{% if can("jobs.create") %}<a href="/templates/jobs"><b>📋 Aufgaben-Vorlagen</b><small>Neue Aufgaben mit fertigen Einstellungen beginnen.</small></a>
<a href="/jobs/import"><b>📥 Import</b><small>Aus FreeFileSync, rsync, Syncthing oder Duplicati.</small></a>{% endif %}
</div>
<p class="hint" style="margin-top:14px">Verlaufskurven und Speicherplatz-Vorhersage findest du in jeder Aufgabe unter „📉 Verlauf“.</p>
{% endblock %}""",

# ------------------------------------------------------------------ Diagramm
"diagram.html": r"""{% extends "base.html" %}{% block title %}Diagramm{% endblock %}
{% block subtitle %}<p>Wohin wird gespiegelt? Quellen links, Aufgaben in der Mitte (Ketten untereinander), Ziele rechts.</p>{% endblock %}
{% block actions %}<a class="btn" href="/">Zurück</a>{% endblock %}
{% block body %}
<style>#dg{width:100%;overflow:auto}#dg svg{display:block;min-width:820px}#dg text{font:13px system-ui,sans-serif;fill:var(--fg)}#dg .n rect{fill:var(--card);stroke:var(--bd2);rx:8}#dg .n.ok rect{stroke:var(--ok)}#dg .n.fehler rect,#dg .n.abgebrochen rect{stroke:var(--err)}#dg .n.run rect{stroke:var(--run);stroke-width:2}#dg .n.off{opacity:.55}#dg .e{fill:none;stroke:var(--bd2);stroke-width:1.5}#dg .c{fill:none;stroke:var(--acc);stroke-width:2;stroke-dasharray:5 4}#dg .loc rect{fill:var(--acc-soft,rgba(79,70,229,.08));stroke:none}#dg .grp{fill:var(--mut);font-size:11px}#dg a:hover rect{stroke:var(--acc)}</style>
<div class="card" id="dg"></div>
<div class="hint">Durchgezogene Linie: Daten fließen von der Quelle über die Aufgabe zum Ziel. Gestrichelt: Kette (startet nach der Aufgabe darüber). Rahmen: grün = letzter Lauf ok, rot = Fehler, blau = läuft gerade. Gruppen stehen klein unter der Aufgabe.</div>
<script>(()=>{const D={{ data|tojson }};const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const RH=46,GAP=14,W=1000,cx=[20,370,760],bw=[230,300,220];
const yS={},yT={},yJ={};const H=Math.max(D.sources.length,D.jobs.length,D.targets.length)*(RH+GAP)+40;
D.sources.forEach((s,i)=>yS[s]=20+i*(RH+GAP)*Math.max(1,D.jobs.length/Math.max(1,D.sources.length)));
D.targets.forEach((s,i)=>yT[s]=20+i*(RH+GAP)*Math.max(1,D.jobs.length/Math.max(1,D.targets.length)));
D.jobs.forEach((j,i)=>yJ[j.id]=20+i*(RH+GAP));
let o='';const curve=(x1,y1,x2,y2,c)=>'<path class="'+c+'" d="M'+x1+','+y1+' C'+((x1+x2)/2)+','+y1+' '+((x1+x2)/2)+','+y2+' '+x2+','+y2+'"/>';
D.jobs.forEach(j=>{const y=yJ[j.id]+RH/2;o+=curve(cx[0]+bw[0],yS[j.src]+RH/2,cx[1],y,'e');j.dst.forEach(t=>o+=curve(cx[1]+bw[1],y,cx[2],yT[t]+RH/2,'e'));
  if(j.after&&yJ[j.after]!=null){o+='<path class="c" d="M'+(cx[1]+20)+','+(yJ[j.after]+RH)+' L'+(cx[1]+20)+','+yJ[j.id]+'"/>'}});
D.sources.forEach(s=>o+='<g class="loc"><rect x="'+cx[0]+'" y="'+yS[s]+'" width="'+bw[0]+'" height="'+RH+'" rx="8"/><text x="'+(cx[0]+12)+'" y="'+(yS[s]+28)+'">📂 '+esc(s)+'</text></g>');
D.targets.forEach(s=>o+='<g class="loc"><rect x="'+cx[2]+'" y="'+yT[s]+'" width="'+bw[2]+'" height="'+RH+'" rx="8"/><text x="'+(cx[2]+12)+'" y="'+(yT[s]+28)+'">🎯 '+esc(s)+'</text></g>');
D.jobs.forEach(j=>{const y=yJ[j.id],cls='n '+(j.running?'run':(j.status||''))+(j.enabled===false||j.paused?' off':'');
  o+='<a href="/job/'+encodeURIComponent(j.id)+'"><g class="'+cls+'"><rect x="'+cx[1]+'" y="'+y+'" width="'+bw[1]+'" height="'+RH+'" rx="8"/><text x="'+(cx[1]+12)+'" y="'+(y+20)+'">'+(j.bisync?'⇄ ':'')+(j.trigger==='live'?'⚡ ':'')+esc(j.name).slice(0,38)+'</text>'+
  (j.groups.length?'<text class="grp" x="'+(cx[1]+12)+'" y="'+(y+37)+'">🗂 '+esc(j.groups.map(g=>g.name).join(', ')).slice(0,48)+'</text>':'')+'</g></a>'});
document.getElementById('dg').innerHTML=D.jobs.length?'<svg viewBox="0 0 '+W+' '+H+'" height="'+H+'">'+o+'</svg>':'<div class="empty">Noch keine Aufgaben.</div>'})();</script>
{% endblock %}""",

# ------------------------------------------------------------------ Speicherort-Gesundheit
"health.html": r"""{% extends "base.html" %}{% block title %}Speicherort-Gesundheit{% endblock %}
{% block subtitle %}<p>Antwortzeit, Erreichbarkeit und abgebrochene Läufe je Speicherort.</p>{% endblock %}
{% block actions %}{% for d in (1, 7, 30) %}<a class="btn {{ 'pri' if data.days == d }}" href="?days={{ d }}">{{ _("{0} Tage", d) if d > 1 else "24 Stunden" }}</a>{% endfor %}{% if can("remotes.test") %}<form class="inline" method="post" action="/remotes/health/probe"><button class="btn">↻ Jetzt messen</button></form>{% endif %}{% endblock %}
{% block body %}
<style>.hgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}.hbars{display:flex;gap:2px;align-items:flex-end;height:42px;margin:8px 0 2px}.hbars i{flex:1;border-radius:2px;background:var(--bd);min-height:3px}.hbars i.g{background:var(--ok)}.hbars i.y{background:var(--warn)}.hbars i.r{background:var(--err)}
.hk{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;font-size:13.5px}.hk b{text-align:right;font-variant-numeric:tabular-nums}.hspark{width:100%;height:46px}</style>
{% if not data.remotes %}<div class="empty">Keine Speicherorte.</div>{% endif %}
<div class="hgrid">{% for r in data.remotes %}<div class="card"><h3 style="margin:0 0 4px">{{ r.remote }} <small class="mut">{{ r.type }}</small></h3>
<div class="hk"><span>Erreichbar</span><b class="{{ 'fehler' if r.avail is not none and r.avail < 95 else ('ok' if r.avail is not none else '') }}">{{ (r.avail ~ " %") if r.avail is not none else "–" }}</b>
<span>Antwortzeit (Mittel)</span><b>{{ (r.avg_ms ~ " ms") if r.avg_ms is not none else "–" }}</b>
<span>Zuletzt</span><b>{% if r.last %}{{ "✓" if r.last.ok else "✗" }} {{ r.last.ms }} ms · {{ r.last.at[11:16] }}{% else %}–{% endif %}</b>
<span>Abgebrochene Läufe</span><b class="{{ 'fehler' if r.failures }}">{{ r.failures }}</b><span>Messungen</span><b>{{ r.checks }}</b></div>
<div class="hbars" title="Erreichbarkeit je Tag">{% for d in r.days %}<i class="{{ '' if d.avail is none else ('g' if d.avail >= 99 else ('y' if d.avail >= 90 else 'r')) }}" style="height:{{ 6 + ((d.avail or 0) * 0.36)|int }}px" title="{{ d.day }}: {{ (d.avail ~ ' %') if d.avail is not none else _('keine Messung') }}{{ (' · ' ~ d.ms ~ ' ms') if d.ms }}"></i>{% endfor %}</div>
{% set pts = r.recent %}{% if pts|length > 1 %}{% set mx = (pts|map(attribute='ms')|max) or 1 %}<svg class="hspark" viewBox="0 0 {{ pts|length }} 46" preserveAspectRatio="none"><polyline fill="none" stroke="var(--acc)" stroke-width="1.5" vector-effect="non-scaling-stroke" points="{% for p in pts %}{{ loop.index0 }},{{ 44 - (p.ms / mx * 40)|round(1) }} {% endfor %}"/></svg><small class="mut">Antwortzeit der letzten Messungen (höchstens {{ mx }} ms)</small>{% endif %}
{% if r.last and not r.last.ok and r.last.error %}<div class="hint fehler">{{ r.last.error }}</div>{% endif %}
{% if r.failed_runs %}<details><summary><small>Abgebrochene Läufe</small></summary><ul class="hint" style="margin:4px 0 0;padding-left:18px">{% for f in r.failed_runs %}<li>{{ f.start }} · {{ f.job }}</li>{% endfor %}</ul></details>{% endif %}
{% if can("remotes.test") %}<form class="inline" method="post" action="/remotes/health/probe"><input type="hidden" name="remote" value="{{ r.remote }}"><button class="btn sm" style="margin-top:6px">Messen</button></form>{% endif %}</div>{% endfor %}</div>
<p class="hint">{% if data.every %}{{ _("Gemessen wird alle {0} Minuten", data.every) }}{% else %}Automatisches Messen ist aus{% endif %} (<a href="/settings/automation#health">Einstellungen</a>){% if data.last_probe %}, zuletzt {{ data.last_probe|dt }}{% endif %}. SFTP, FTP, SMB und WebDAV per Verbindungsaufbau zum Server, Clouds per kurzer Abfrage mit rclone. Abgebrochene Läufe zählen alle Aufgaben, die diesen Speicherort als Quelle oder Ziel haben.</p>
{% endblock %}""",

# ------------------------------------------------------------------ Verlaufskurven und Vorhersage
"trends.html": r"""{% extends "base.html" %}{% block title %}{{ job.name }} · Verlauf{% endblock %}
{% block subtitle %}<p class="path">{{ job.source }} → {{ job.dest }}</p>{% endblock %}
{% block actions %}<a class="btn" href="?dry={{ '0' if request.args.get('dry') == '1' else '1' }}">{{ "Ohne Testläufe" if request.args.get('dry') == '1' else "Mit Testläufen" }}</a> <a class="btn" href="/job/{{ job_id }}/log">Log</a>{% endblock %}
{% block body %}
<style>.tgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:12px}.tch svg{width:100%;height:160px}.tch rect{cursor:pointer}.tch rect.ok{fill:var(--ok)}.tch rect.fehler,.tch rect.abgebrochen{fill:var(--err)}.tch rect.gestoppt{fill:var(--warn)}.tch rect.other{fill:var(--mut)}</style>
<div class="stats"><div class="stat"><div class="k">Läufe</div><div class="v">{{ data.points|length }}</div></div><div class="stat"><div class="k">Erfolgsquote</div><div class="v">{{ (data.ok_rate ~ " %") if data.ok_rate is not none else "–" }}</div></div>
<div class="stat"><div class="k">Dauer (Mittel)</div><div class="v">{{ (data.duration.avg // 60) }}:{{ "%02d"|format(data.duration.avg % 60) }}</div></div><div class="stat"><div class="k">Daten je Lauf (Mittel)</div><div class="v">{{ data.bytes.avg|hbytes }}</div></div></div>
{% if not data.points %}<div class="empty">Noch keine Läufe.</div>{% else %}
<div class="tgrid">{% for key, title, fmt in [("duration", "Dauer", "s"), ("bytes", "Übertragene Daten", "b"), ("copied", "Kopierte Dateien", "n"), ("deleted", "Gelöschte Dateien", "n")] %}
<div class="card tch"><b>{{ title }}</b>{% set mx = (data.points|map(attribute=key)|max) or 1 %}
<svg viewBox="0 0 {{ data.points|length * 10 }} 160" preserveAspectRatio="none">{% for p in data.points %}{% set h = (p[key] / mx * 150)|round(1) %}<a href="/job/{{ job_id }}/run/{{ p.run }}"><rect x="{{ loop.index0 * 10 + 1 }}" y="{{ 158 - h }}" width="8" height="{{ h + 2 }}" class="{{ p.status if p.status in ('ok','fehler','abgebrochen','gestoppt') else 'other' }}"><title>{{ p.start }} · {{ p[key]|hbytes if fmt == 'b' else (p[key] ~ (' s' if fmt == 's' else '')) }}</title></rect></a>{% endfor %}</svg>
<small class="mut">{{ _("höchstens {0}", mx|hbytes if fmt == "b" else (mx ~ (" s" if fmt == "s" else ""))) }} · {{ data.points[0].start[:10] }} – {{ data.points[-1].start[:10] }}</small></div>{% endfor %}</div>{% endif %}
<div class="card"><h2>Speicherplatz-Vorhersage</h2>
{% if not forecast %}<p class="mut">Für eine Vorhersage braucht die Aufgabe einen Speicherverlauf (Aufgabe → Prüfen und schützen → Platzbedarf messen).</p>{% endif %}
{% for f in forecast %}<div style="margin:8px 0"><b>{{ f.label }}</b> <small class="mut">{{ f.dest }}</small><br>
{% if f.per_day is defined %}{{ _("Belegt {0}, Wachstum etwa {1} pro Tag (aus {2} Messungen über {3} Tage).", f.used|hbytes, f.per_day|hbytes, f.points, f.span_days) }}<br>
{{ _("In 30 Tagen etwa {0}, in einem Jahr etwa {1}.", f.in_30|hbytes, f.in_365|hbytes) }}
{% if f.full_in_days is defined %}<br>{{ _("Frei am Ziel: {0}. Bei diesem Tempo voll in etwa {1} Tagen ({2}).", f.free|hbytes, f.full_in_days, f.full_date) }}{% elif f.free is defined %}<br>{{ _("Frei am Ziel: {0}. Der Bedarf wächst nicht.", f.free|hbytes) }}{% endif %}
{% else %}<span class="mut">Noch zu wenige Messungen.</span>{% endif %}</div>{% endfor %}
<p class="hint">Nur eine Schätzung aus dem bisherigen Verlauf (lineare Hochrechnung der letzten 60 Tage). Es gibt keine Warnung dazu.</p></div>
{% endblock %}""",

# ------------------------------------------------------------------ Zeitleiste
"timeline.html": r"""{% extends "base.html" %}{% block title %}Ereignis-Zeitleiste{% endblock %}
{% block subtitle %}<p>Läufe, Anmeldungen, Änderungen, Updates und Meldungen in einer Liste.</p>{% endblock %}
{% block body %}
<form method="get" class="card" style="padding:12px 16px"><div class="row" style="align-items:flex-end">
<div style="flex:2 1 260px"><label>Arten</label><div class="chips" style="margin:4px 0 0">{% for k, n in [("run","Läufe"),("login","Anmeldungen"),("change","Änderungen"),("update","Updates"),("notice","Meldungen")] %}<label class="check" style="margin:0 12px 0 0"><input type="checkbox" name="k_{{ k }}" value="1" {{ "checked" if k in kinds }}> {{ n }}</label>{% endfor %}</div></div>
<div style="flex:1 1 200px"><label for="tlj">Aufgabe</label><select name="job" id="tlj"><option value="">alle</option>{% for jid, j in jobs %}<option value="{{ jid }}" {{ "selected" if job == jid }}>{{ j.name }}</option>{% endfor %}</select></div>
<div style="flex:0 0 150px"><label for="tlf">Von</label><input type="date" name="from" id="tlf" value="{{ dfrom }}"></div><div style="flex:0 0 150px"><label for="tlt">Bis</label><input type="date" name="to" id="tlt" value="{{ dto }}"></div>
<div style="flex:1 1 180px"><label for="tlq">Suchen</label><input type="search" name="q" id="tlq" value="{{ q }}"></div><div style="flex:0 0 auto"><button class="btn pri">Filtern</button></div></div></form>
<div class="card" style="padding:6px 8px">{% if not rows %}<div class="empty">Keine Einträge.</div>{% else %}
<table><tr><th>Zeit</th><th>Art</th><th>Ereignis</th><th class="hide-sm">Wer</th></tr>{% set ns = namespace(day="") %}
{% for r in rows %}{% if r.ts[:10] != ns.day %}{% set ns.day = r.ts[:10] %}<tr class="tsep"><td colspan="4" style="background:var(--bd);font-weight:600;padding:4px 10px">{{ r.ts[8:10] }}.{{ r.ts[5:7] }}.{{ r.ts[:4] }}</td></tr>{% endif %}
<tr><td style="white-space:nowrap"><small>{{ r.ts[11:16] }}</small></td><td><span class="tag {{ {'ok':'ok','err':'fehler','warn':'gestoppt'}.get(r.level, '') }}">{{ {"run":"Lauf","login":"Anmeldung","change":"Änderung","update":"Update","notice":"Meldung"}[r.kind] }}</span></td>
<td>{% if r.link %}<a href="{{ r.link }}">{{ r.title }}</a>{% else %}{{ r.title }}{% endif %}{% if r.text %}<br><small class="mut">{{ r.text }}</small>{% endif %}</td><td class="hide-sm"><small>{{ r.who }}</small></td></tr>{% endfor %}</table>{% endif %}</div>
<p class="hint">Jede Art nur mit dem passenden Recht: Läufe mit „Logs ansehen“, Anmeldungen mit „Benutzer ansehen“, Änderungen und Updates mit „Audit-Log ansehen“. Höchstens 300 Einträge, neueste zuerst.</p>
{% endblock %}""",

# ------------------------------------------------------------------ Kachelgrafik
"treemap.html": r"""{% extends "base.html" %}{% block title %}Ordner-Größen{% endblock %}
{% block subtitle %}<p>Kachelgrafik: Je größer die Kachel, desto mehr Platz belegt der Ordner.</p>{% endblock %}
{% block actions %}<a class="btn" href="/files">Dateien</a>{% endblock %}
{% block body %}
<style>#tm{position:relative;height:62vh;min-height:360px;background:var(--bd);border-radius:10px;overflow:hidden}#tm div{position:absolute;box-sizing:border-box;border:1px solid var(--card);overflow:hidden;padding:4px 6px;font-size:12px;line-height:1.3;color:#fff;cursor:pointer}#tm div b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#tm div:hover{filter:brightness(1.12)}#tmcrumb a{cursor:pointer}</style>
<div class="card" style="padding:12px 16px"><div class="row" style="align-items:flex-end"><div style="flex:1 1 240px"><label for="tml">Speicherort</label><select id="tml">{% for l in locations %}<option value="{{ l.id }}" {{ "selected" if l.id == loc }}>{{ l.label }}</option>{% endfor %}</select></div>
<div style="flex:2 1 300px"><label for="tmp">Ordner (leer = ganzer Speicherort)</label><input type="text" id="tmp" value="{{ path }}"></div><div style="flex:0 0 auto"><button class="btn pri" id="tmgo">Größen ermitteln</button></div></div>
<div class="hint" id="tmst"></div></div>
<div class="card"><div id="tmcrumb" style="margin-bottom:8px"></div><div id="tm"></div><div class="hint" style="margin-top:6px">Klick auf eine Kachel öffnet den Ordner, ganz oben kommst du über die Pfad-Leiste zurück. Bis 5 Ebenen tief, je Ordner die 60 größten Unterordner.</div></div>
<script>(()=>{const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const B=n=>{n=+n||0;const u=['B','KB','MB','GB','TB'];let i=0;while(n>=1024&&i<4){n/=1024;i++}return (i?n.toFixed(1):n.toFixed(0)).replace('.',',')+' '+u[i]};
const fill=(s,...a)=>a.reduce((x,v,i)=>x.split('{'+i+'}').join(v),s);
let tree=null,stack=[],T=null;
function sq(items,x,y,w,h,out){if(!items.length)return;const tot=items.reduce((a,b)=>a+b.s,0)||1;if(items.length===1){out.push([items[0],x,y,w,h]);return}
  let half=0,i=0;for(;i<items.length-1;i++){if((half+items[i].s)>tot/2&&i>0)break;half+=items[i].s}const a=items.slice(0,i),b=items.slice(i),fa=half/tot;
  if(w>=h){sq(a,x,y,w*fa,h,out);sq(b,x+w*fa,y,w*(1-fa),h,out)}else{sq(a,x,y,w,h*fa,out);sq(b,x,y+h*fa,w,h*(1-fa),out)}}
function draw(){const node=stack[stack.length-1],el=$('tm');el.innerHTML='';const kids=(node.c||[]).filter(k=>k.s>0);
  $('tmcrumb').innerHTML=stack.map((n,i)=>'<a data-i="'+i+'">'+esc(i?n.n:'/')+'</a>').join(' / ')+' <small class="mut">· '+B(node.s)+' · '+fill('{0} Dateien',node.f.toLocaleString())+'</small>';
  $('tmcrumb').querySelectorAll('a').forEach(a=>a.onclick=()=>{stack=stack.slice(0,+a.dataset.i+1);draw()});
  if(!kids.length){el.innerHTML='<div style="position:static;color:var(--mut);border:0">'+'Keine Unterordner.'+'</div>';return}
  const out=[];sq(kids,0,0,100,100,out);out.forEach(([k,x,y,w,h],i)=>{const d=document.createElement('div');const hue=(i*47)%360;
    d.style.cssText='left:'+x+'%;top:'+y+'%;width:'+w+'%;height:'+h+'%;background:hsl('+hue+',55%,'+(k.files?'60%':'42%')+')';
    d.innerHTML='<b>'+esc(k.files?'(Dateien)':(k.rest?'… übrige':k.n))+'</b>'+B(k.s)+'<br>'+Math.round(k.s*100/node.s)+' %';d.title=(k.n||'')+' · '+B(k.s);
    if(k.c){d.onclick=()=>{stack.push(k);draw()}}el.append(d)})}
async function poll(){clearTimeout(T);const r=await (await fetch('/files/treemap.json?loc='+encodeURIComponent($('tml').value)+'&path='+encodeURIComponent($('tmp').value),{headers:{Accept:'application/json'}})).json();
  if(!r.ok){$('tmst').textContent=r.error;return}
  if(r.state==='läuft'){$('tmst').textContent=fill('Wird ermittelt … {0} Dateien, {1}',(r.files||0).toLocaleString(),B(r.bytes));T=setTimeout(poll,1500);return}
  if(r.state==='fehler'){$('tmst').textContent=r.error;return}
  if(r.state==='ok'&&r.tree){$('tmst').textContent=fill('Stand: {0}',r.done||'')+(r.cached?' '+'(gespeichert, „Größen ermitteln“ für neue Werte)':'');tree=r.tree;tree.n='';stack=[tree];draw()}
  else{$('tmst').textContent='Noch nicht ermittelt.';$('tm').innerHTML=''}}
$('tmgo').onclick=async()=>{const f=new FormData();f.append('loc',$('tml').value);f.append('path',$('tmp').value);const r=await (await fetch('/files/treemap/scan',{method:'POST',body:f,headers:{Accept:'application/json'}})).json();if(!r.ok){$('tmst').textContent=r.error;return}poll()};
$('tml').onchange=poll;if($('tml').value)poll()})();</script>
{% endblock %}""",

# ------------------------------------------------------------------ Dateisuche
"search.html": r"""{% extends "base.html" %}{% block title %}Dateisuche{% endblock %}
{% block subtitle %}<p>Dateien und Ordner über alle Speicherorte finden.</p>{% endblock %}
{% block actions %}<a class="btn" href="/files">Dateien</a>{% endblock %}
{% block body %}
<form method="get" class="card" style="padding:12px 16px"><div class="row" style="align-items:flex-end">
<div style="flex:3 1 300px"><label for="sq">Name enthält</label><input type="search" name="q" id="sq" value="{{ q }}" autofocus placeholder="z. B. rechnung 2026 oder *.pdf"></div>
<div style="flex:1 1 180px"><label for="sl">Speicherort</label><select name="loc" id="sl"><option value="">alle</option>{% for l in locations %}<option value="{{ l.id }}" {{ "selected" if l.id == loc }}>{{ l.label }}</option>{% endfor %}</select></div>
<div style="flex:0 0 150px"><label for="sk">Art</label><select name="kind" id="sk"><option value="all">alles</option><option value="files" {{ "selected" if kind == "files" }}>nur Dateien</option><option value="dirs" {{ "selected" if kind == "dirs" }}>nur Ordner</option></select></div>
<div style="flex:0 0 auto"><button class="btn pri">Suchen</button></div></div>
<div class="hint">Teilwort, Groß- und Kleinschreibung egal. <code>*</code> und <code>?</code> sind Platzhalter. Gesucht wird im Index, nicht live auf den Servern.</div></form>
{% if q %}<div class="card" style="padding:6px 8px">{% if not results %}<div class="empty">{{ _("Nichts gefunden für „{0}“.", q) }}</div>{% else %}
<table><tr><th>Name</th><th class="hide-sm">Ordner</th><th class="hide-sm">Größe</th><th class="hide-sm">Geändert</th><th></th></tr>
{% for r in results %}<tr><td>{{ "📁" if r.dir else "📄" }} {{ r.name }}<br><small class="mut">{{ r.loc }}</small></td><td class="hide-sm"><small>{{ r.folder or "/" }}</small></td><td class="hide-sm"><small>{{ "" if r.dir else r.size|hbytes }}</small></td><td class="hide-sm"><small>{{ r.mtime[:16]|replace("T", " ") }}</small></td>
<td style="text-align:right"><a class="btn sm" href="/files?loc={{ r.loc|urlencode }}&path={{ (r.path if r.dir else r.folder)|urlencode }}">Öffnen</a></td></tr>{% endfor %}</table>
{% if results|length >= 500 %}<p class="hint">Es werden höchstens 500 Treffer gezeigt. Suche genauer.</p>{% endif %}{% endif %}</div>{% endif %}
<div class="card"><h2>Index</h2>
{% if not status %}<p class="mut">Noch kein Speicherort im Index.{% if can("system.settings") %} Unten auswählen.{% endif %}</p>{% else %}
<table><tr><th>Speicherort</th><th>Einträge</th><th class="hide-sm">Stand</th><th></th></tr>{% for s in status %}<tr><td>{{ s.loc }}{% if not s.indexed %} <small class="mut">(nicht mehr im Index)</small>{% endif %}</td>
<td>{% if s.running %}⏳ {{ _("läuft … {0}", s.progress) }}{% else %}{{ s.files }}{% endif %}</td><td class="hide-sm"><small>{{ s.done|dt if s.done else "–" }}{% if s.seconds %} · {{ s.seconds }} s{% endif %}</small>{% if s.error %}<br><small class="fehler">{{ s.error }}</small>{% endif %}</td>
<td style="text-align:right"><form class="inline" method="post" action="/files/index/rebuild"><input type="hidden" name="loc" value="{{ s.loc }}"><button class="btn sm">↻ Neu aufbauen</button></form></td></tr>{% endfor %}</table>{% endif %}
{% if can("system.settings") %}<form method="post" action="/files/index/settings" style="margin-top:12px"><label>Diese Speicherorte indizieren</label>
<div class="chips" style="margin:4px 0 8px">{% for l in locations %}<label class="check" style="margin:0 12px 0 0"><input type="checkbox" name="loc_{{ l.id }}" {{ "checked" if l.id in cfg.locs }}> {{ l.label }}</label>{% endfor %}</div>
<div class="row"><div style="flex:0 0 200px"><label for="ixt">Täglich neu um</label><input type="time" name="time" id="ixt" value="{{ cfg.time }}"></div>
<div style="flex:0 0 220px"><label for="ixm">Höchstens Einträge je Speicherort</label><input type="text" inputmode="numeric" name="max" id="ixm" value="{{ cfg.max }}"></div>
<div><label class="check" style="margin-top:28px"><input type="checkbox" name="enabled" {{ "checked" if cfg.enabled or not cfg.locs }}> täglich automatisch neu aufbauen</label></div></div>
<p><button class="btn pri sm">Speichern</button></p>
<div class="hint">Der Index liegt in <code>config/fileindex.db</code> und enthält nur Namen, Größe und Datum. Jeder sieht in der Suche nur die Speicherorte, die er sehen darf. Ein Speicherort ohne Haken wird aus dem Index entfernt.</div></form>{% endif %}</div>
{% endblock %}""",

# ------------------------------------------------------------------ Bereinigungs-Assistent
"cleanup.html": r"""{% extends "base.html" %}{% block title %}Bereinigen{% endblock %}
{% block subtitle %}<p>Leere Ordner, abgebrochene Übertragungen und Temp-Dateien finden und nach deiner Freigabe löschen.</p>{% endblock %}
{% block actions %}<a class="btn" href="/files">Dateien</a>{% endblock %}
{% block body %}
<form method="post" action="/files/cleanup/scan" data-nodirty class="card"><h2>1. Suchen</h2><div class="row" style="align-items:flex-end">
<div style="flex:1 1 220px"><label for="cl">Speicherort</label><select name="loc" id="cl">{% for l in locations %}<option value="{{ l.id }}" {{ "selected" if l.id == loc }}>{{ l.label }}</option>{% endfor %}</select></div>
<div style="flex:2 1 300px"><label for="cp">Ordner (leer = ganzer Speicherort)</label><input type="text" name="path" id="cp" value="{{ path }}"></div>
<div style="flex:0 0 200px"><label for="ca">Mindestalter (Stunden)</label><input type="text" inputmode="numeric" name="min_age_h" id="ca" value="24"></div></div>
<div class="chips" style="margin:8px 0">{% for k, n in kinds.items() %}<label class="check" style="margin:0 14px 0 0"><input type="checkbox" name="kind_{{ k }}" checked> {{ n }}</label>{% endfor %}</div>
<button class="btn pri">Suchen (ändert nichts)</button>
<div class="hint">Das Mindestalter gilt für abgebrochene Übertragungen: Jüngere Dateien könnten gerade noch geschrieben werden.</div></form>
{% if scan %}<div class="card"><h2>2. Prüfen und löschen</h2>
{% if scan.state == "läuft" %}<p>⏳ {{ _("Suche läuft … {0} Einträge geprüft, {1} gefunden.", scan.scanned, scan.found) }}</p><script>setTimeout(()=>location.reload(),2000)</script>
{% elif scan.state == "fehler" %}<div class="msg err">{{ scan.error }}</div>
{% elif not scan["items"] %}<div class="empty">✓ Nichts gefunden. Alles sauber.</div>
{% else %}<form method="post" action="/files/cleanup/apply" data-nodirty onsubmit="return confirm(this.dataset.q)" data-q="{{ _('Die ausgewählten Einträge endgültig löschen?') }}"><input type="hidden" name="loc" value="{{ loc }}"><input type="hidden" name="path" value="{{ path }}">
<p>{{ _("{0} Einträge gefunden ({1}).", scan["items"]|length, scan["items"]|sum(attribute='size')|hbytes) }} <label class="check" style="display:inline-flex;margin-left:12px"><input type="checkbox" onchange="document.querySelectorAll('.clp').forEach(c=>c.checked=this.checked)" checked> alle</label></p>
<div style="max-height:50vh;overflow:auto"><table><tr><th></th><th>Pfad</th><th>Art</th><th class="hide-sm">Größe</th><th class="hide-sm">Geändert</th></tr>
{% for x in scan["items"][:3000] %}<tr><td><input type="checkbox" class="clp" name="p" value="{{ x.path }}" checked></td><td><code>{{ x.path }}</code></td><td><small>{{ {"empty":"leerer Ordner","partial":"abgebrochen","temp":"Temp-Datei"}[x.kind] }}</small></td><td class="hide-sm"><small>{{ x.size|hbytes if x.size else "" }}</small></td><td class="hide-sm"><small>{{ x.mtime|replace("T", " ") }}</small></td></tr>{% endfor %}</table></div>
{% if scan["items"]|length > 3000 %}<p class="hint">{{ _("Gezeigt werden die ersten 3000 von {0}.", scan["items"]|length) }}</p>{% endif %}
<p><button class="btn del">Ausgewählte löschen</button></p></form>{% endif %}</div>{% endif %}
{% if logs %}<form method="post" action="/files/cleanup/logs" data-nodirty class="card" onsubmit="return confirm(this.dataset.q)" data-q="{{ _('Alte Lauf-Logs endgültig löschen?') }}"><h2>Alte Logs von MirrorSync</h2>
<p>{{ _("{0} Lauf-Logs älter als {1} Tage ({2}).", logs.count, logs.days, logs.bytes|hbytes) }}</p>
<div class="row" style="align-items:flex-end"><div style="flex:0 0 200px"><label for="ld">Älter als (Tage)</label><input type="text" inputmode="numeric" name="days" id="ld" value="{{ days }}" onchange="location.href='?days='+this.value"></div><div><button class="btn del" {{ "disabled" if not logs.count }}>Löschen</button></div></div></form>{% endif %}
{% endblock %}""",

# ------------------------------------------------------------------ Vorlagen
"job_templates.html": r"""{% extends "base.html" %}{% block title %}Aufgaben-Vorlagen{% endblock %}
{% block subtitle %}<p>Neue Aufgaben mit fertigen Einstellungen beginnen. Eigene Vorlagen speicherst du in einer Aufgabe mit „📋 Als Vorlage“.</p>{% endblock %}
{% block actions %}<a class="btn" href="/">Zurück</a>{% endblock %}
{% block body %}
<div class="card" style="padding:6px 8px"><table><tr><th>Vorlage</th><th class="hide-sm">Enthält</th><th style="text-align:right">Aktionen</th></tr>
{% for t in templates %}<tr><td><b>{{ t.name }}</b>{% if t.builtin %} <span class="tag">eingebaut</span>{% else %}<br><small class="mut">{{ t.created }}{% if t.by %} · {{ t.by }}{% endif %}{% if t.from_job %} · {{ _("aus „{0}“", t.from_job) }}{% endif %}</small>{% endif %}</td>
<td class="hide-sm"><small class="mut">{{ t.fields|list|join(", ") }}</small></td>
<td style="text-align:right;white-space:nowrap"><a class="btn sm pri" href="/job/new?tpl={{ t.id }}">{{ ICON.plus }} Neue Aufgabe</a>{% if not t.builtin %} <form class="inline" method="post" action="/templates/jobs/{{ t.id }}/delete" onsubmit="return confirm(this.dataset.q)" data-q="{{ _('Vorlage „{0}“ löschen?', t.name) }}"><button class="btn sm del">Löschen</button></form>{% endif %}</td></tr>{% endfor %}</table></div>
<p class="hint">Eine Vorlage enthält Einstellungen wie Zeitplan, Ausschlüsse, Papierkorb, Prüflauf, Löschwarnung, Startbedingungen und Benachrichtigung, aber nie Quelle, Ziel, Passwörter oder Skripte.</p>
{% endblock %}""",

# ------------------------------------------------------------------ HA Assist
"assist.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
<div class="card" id="assist"><h2>🎙 Sprachsteuerung über Home Assistant Assist</h2>
<p class="mut" style="margin-top:-4px">Sätze wie „Starte die Aufgabe Fotos“, „Wie läuft die Sicherung?“ oder „Stoppe Fotos“ steuern MirrorSync über MQTT.</p>
{% if not cfg.mqtt_ok %}<div class="msg warn">MQTT ist noch nicht eingeschaltet. Zuerst unter <a href="/settings/mqtt">MQTT (Home Assistant)</a> den Broker eintragen.</div>{% elif not cfg.commands_ok %}<div class="msg warn">Befehle über MQTT sind aus. Unter <a href="/settings/mqtt">MQTT</a> „Befehle über MQTT erlauben“ und den Bereich „Aufgaben“ einschalten.</div>{% endif %}
<div class="chips" style="margin:6px 0 10px">{% for l in langs %}<a class="chip {{ 'active' if l == lang }}" href="?lang={{ l }}">{{ l|upper }}</a>{% endfor %}</div>
<h3>1. Sätze</h3><p class="hint">In Home Assistant als <code>config/custom_sentences/{{ lang }}/mirrorsync.yaml</code> speichern.</p>
<pre class="preview" style="max-height:300px;overflow:auto">{{ cfg.sentences }}</pre><p><a class="btn sm" href="?lang={{ lang }}&download=sentences">↓ mirrorsync.yaml</a></p>
<h3>2. Aktionen</h3><p class="hint">In die <code>configuration.yaml</code> einfügen (oder per <code>intent_script: !include mirrorsync_intent_script.yaml</code>), danach Home Assistant neu starten.</p>
<pre class="preview" style="max-height:300px;overflow:auto">{{ cfg.intent_script }}</pre><p><a class="btn sm" href="?lang={{ lang }}&download=intents">↓ mirrorsync_intent_script.yaml</a></p>
<p class="hint">{{ _("Erkannte Aufgaben: {0}. Die Liste der Namen steckt in den Sätzen; nach neuen oder umbenannten Aufgaben die Datei neu herunterladen.", cfg.jobs if cfg.jobs is number else cfg.jobs|length) }} Thema: <code>{{ cfg.topic }}</code></p></div>
{% include "tabs_end.html" %}{% endblock %}""",

# ------------------------------------------------------------------ Einstellungen: Abläufe und Glocke
"auto_settings.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
{% if err %}<div class="msg err flash" role="status">{{ err }}</div>{% endif %}{% if msg %}<div class="msg ok flash" role="status">{{ msg }}</div>{% endif %}
<form method="post"><fieldset {{ "disabled" if not can("system.settings") }}>
<div class="card" id="lock"><h2>🔒 Sperre gegen gleichzeitige Läufe</h2>
<label class="check"><input type="checkbox" name="dest_lock" {{ "checked" if s.dest_lock }}> Nie zwei Aufgaben gleichzeitig auf denselben Ziel-Speicherort schreiben lassen</label>
<div class="hint">Will eine Aufgabe starten, während eine andere auf dieselbe NAS schreibt, wartet sie in der Warteschlange, bis die andere fertig ist. Einzelne Aufgaben kannst du unter „Startbedingungen“ davon ausnehmen.</div></div>
<div class="card" id="battery"><h2>🔋 Akkubetrieb</h2>
<label for="battery_mode">Wenn dieser Rechner auf Akku läuft</label><select name="battery_mode" id="battery_mode" style="max-width:520px">
<option value="off" {{ "selected" if s.battery_mode == "off" }}>nichts Besonderes tun</option>
<option value="wait" {{ "selected" if s.battery_mode == "wait" }}>neue Läufe erst am Netz starten</option>
<option value="pause" {{ "selected" if s.battery_mode == "pause" }}>neue Läufe warten und laufende anhalten, bis wieder Strom da ist</option></select>
<div class="hint">{% if on_battery %}<b>Gerade im Akkubetrieb.</b> {% endif %}Sinnvoll für die Windows-Version auf einem Laptop. Im Docker gibt es meist keinen Akku, dann passiert nichts.</div></div>
<div class="card" id="cond"><h2>⏳ Startbedingungen</h2>
<div class="row"><div style="flex:0 0 240px"><label for="cond_retry">Neuer Versuch nach (Minuten)</label><input type="text" inputmode="numeric" name="cond_retry" id="cond_retry" value="{{ s.cond_retry }}"></div>
<div style="flex:0 0 240px"><label for="cond_max_wait">Höchstens warten (Stunden)</label><input type="text" inputmode="numeric" name="cond_max_wait" id="cond_max_wait" value="{{ s.cond_max_wait }}"></div></div>
<div class="hint">Standard für Aufgaben mit Startbedingung („nur wenn erreichbar“, „nur in diesem Netz“), Wartungsfenster und Akkubetrieb. Jede Aufgabe kann eigene Werte haben.</div></div>
<div class="card" id="health"><h2>🩺 Speicherort-Gesundheit</h2>
<div class="row"><div style="flex:0 0 260px"><label for="rhe">Messen alle … Minuten</label><input type="text" inputmode="numeric" name="remote_health_every" id="rhe" value="{{ s.remote_health_every }}"></div></div>
<div class="hint">0 = aus. Misst Antwortzeit und Erreichbarkeit jedes Speicherorts (<a href="/remotes/health">Ansicht</a>). Die Messwerte bleiben 30 Tage.</div></div>
<div class="card" id="bell"><h2>🔔 Glocke</h2>
<div class="row"><div style="flex:0 0 260px"><label for="bkd">Meldungen behalten (Tage)</label><input type="text" inputmode="numeric" name="bell_keep_days" id="bkd" value="{{ s.bell_keep_days }}"></div></div>
<div class="hint">{{ _("Zurzeit {0} Meldungen gespeichert, höchstens 3000.", bell_count) }} Die Glocke zeigt alles, worüber MirrorSync benachrichtigen kann, unabhängig von den Kanälen unter Benachrichtigungen.</div></div>
<div class="card" id="preview"><h2>👁 Dateivorschau</h2>
<div class="row"><div style="flex:0 0 260px"><label for="pmm">Bilder und PDF höchstens (MB)</label><input type="text" inputmode="numeric" name="preview_max_mb" id="pmm" value="{{ s.preview_max_mb }}"></div></div>
<div class="hint">Textdateien zeigt die Vorschau bis 512 KB, darüber nur den Anfang.</div></div>
<p><button class="btn pri">Speichern</button></p></fieldset></form>
{% include "tabs_end.html" %}{% endblock %}""",

# ------------------------------------------------------------------ Wartungsfenster am Speicherort
"remote_maint.html": r"""{# Erwartet: name, mw ({windows, mode} oder None) #}
<form method="post" action="/remotes/{{ name }}/maint" class="card" id="maint"><input type="hidden" name="back" value="/remotes/{{ name }}/edit#maint"><h2>🛠 Wartungsfenster</h2>
<p class="mut" style="margin-top:-4px">Zeiten, in denen dieser Speicherort nicht benutzt werden soll (z. B. nächtliches Update oder Scrub der NAS). Aufgaben mit diesem Speicherort als Quelle oder Ziel starten dann nicht.</p>
{% set W = (mw.windows if mw else []) %}{% for i in range(4) %}{% set w = W[i] if i < W|length else none %}
<div class="row" style="align-items:flex-end;{{ '' if w or i == 0 or (i == W|length) else 'display:none' }}" data-mw="{{ i }}"><div style="flex:0 0 130px"><label>Von</label><input type="time" name="mw_start_{{ i }}" value="{{ w.start if w else '' }}"></div><div style="flex:0 0 130px"><label>Bis</label><input type="time" name="mw_end_{{ i }}" value="{{ w.end if w else '' }}"></div>
<div style="flex:1 1 280px"><div class="chips" style="margin:0 0 6px">{% for d in range(7) %}<label class="check" style="margin:0 8px 0 0"><input type="checkbox" name="mw_day_{{ i }}_{{ d }}" {{ "checked" if not w or d in w.days }}> {{ ["Mo","Di","Mi","Do","Fr","Sa","So"][d] }}</label>{% endfor %}</div></div></div>{% endfor %}
<label for="mw_mode">Will eine Aufgabe im Fenster starten</label><select name="mw_mode" id="mw_mode" style="max-width:420px"><option value="wait" {{ "selected" if not mw or mw.mode != "skip" }}>bis zum Ende warten und dann starten</option><option value="skip" {{ "selected" if mw and mw.mode == "skip" }}>diesen Start auslassen</option></select>
<div class="hint">Leere Zeilen werden ignoriert, alle Zeilen leer = kein Wartungsfenster. Über Mitternacht geht auch (z. B. 23:00 bis 02:00). Laufende Läufe werden nicht abgebrochen.</div>
<p><button class="btn pri sm" {{ "disabled" if not can("remotes.edit") }}>Wartungsfenster speichern</button></p></form>""",
"snapshots.html": r"""{% extends "base.html" %}{% block title %}{{ job.name }} · Snapshots{% endblock %}
{% block subtitle %}<p class="path">{{ job.source }} → {{ job.dest }} (restic)</p>{% endblock %}
{% block actions %}<a class="btn" href="/job/{{ job_id }}/log">Log</a> <a class="btn" href="/job/{{ job_id }}">Aufgabe</a>{% endblock %}
{% block body %}
{% if msg %}<div class="msg ok flash" role="status">{{ msg }}</div>{% endif %}{% if ferr %}<div class="msg err flash" role="status">{{ ferr }}</div>{% endif %}
{% if err %}<div class="msg err">{{ err }}</div>{% endif %}
<div class="card" style="padding:6px 8px">{% if not rows and not err %}<div class="empty">Noch keine Snapshots. Der erste Lauf legt einen an.</div>{% elif rows %}
<table><tr><th>Datum</th><th>Snapshot</th><th class="hide-sm">Dateien</th><th class="hide-sm">Größe</th><th class="hide-sm">Neu dazu</th><th style="text-align:right">Aktionen</th></tr>
{% for r in rows %}<tr><td>{{ r.time }}</td><td><code>{{ r.id }}</code></td><td class="hide-sm"><small>{{ r.files if r.files is not none else "–" }}</small></td><td class="hide-sm"><small>{{ r.bytes|hbytes if r.bytes else "–" }}</small></td><td class="hide-sm"><small>{{ r.added|hbytes if r.added else "–" }}</small></td>
<td style="text-align:right;white-space:nowrap"><button type="button" class="btn sm" onclick="snapOpen('{{ r.id }}','{{ r.time }}')">📂 Durchsuchen</button> <button type="button" class="btn sm pri" onclick="snapRestore('{{ r.id }}','{{ r.time }}','')">↩ Wiederherstellen</button></td></tr>{% endfor %}</table>{% endif %}</div>
<div class="card" id="snapbrowse" hidden><h2>Snapshot <span id="sb_t"></span></h2><div class="fm-crumb" id="sb_crumb" style="font-family:monospace;margin:6px 0"></div><div id="sb_list" style="max-height:60vh;overflow:auto"></div></div>
<dialog class="fm-dlg" id="dlg_snaprest"><h3 style="margin-top:0">↩ Wiederherstellen</h3><p class="mut" id="sr_what" style="overflow-wrap:anywhere"></p>
<form method="post" id="sr_form"><input type="hidden" name="snap" id="sr_snap"><input type="hidden" name="include" id="sr_inc">
<label for="sr_target">In diesen Ordner (lokal)</label><input type="text" name="target" id="sr_target" value="{{ restore_to }}">
<div class="hint">Die Dateien landen mit ihrem vollen Pfad unter diesem Ordner. Vorhandene Dateien mit gleichem Namen werden überschrieben. Zum Zurückschreiben an den Originalort den Ordner <code>/</code> wählen.</div>
<p style="margin-top:14px"><button class="btn pri">Wiederherstellen</button> <button type="button" class="btn" onclick="this.closest('dialog').close()">Abbrechen</button></p></form></dialog>
<script>const JID={{ job_id|tojson }};let SNAP='',PATH='/';const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const B=n=>{n=+n||0;const u=['B','KB','MB','GB','TB'];let i=0;while(n>=1024&&i<4){n/=1024;i++}return (i?n.toFixed(1):n.toFixed(0)).replace('.',',')+' '+u[i]};
function snapRestore(id,tm,inc){document.getElementById('sr_snap').value=id;document.getElementById('sr_inc').value=inc;
  document.getElementById('sr_what').textContent=tm+' · '+id+(inc?' · '+inc:' · '+'alles');document.getElementById('sr_form').action='/job/'+encodeURIComponent(JID)+'/snapshots/restore';document.getElementById('dlg_snaprest').showModal()}
function snapOpen(id,tm){SNAP=id;document.getElementById('snapbrowse').hidden=false;document.getElementById('sb_t').textContent=tm+' · '+id;load('/')}
async function load(p){PATH=p;const L=document.getElementById('sb_list');L.innerHTML='<p class="hint">'+'Lädt …'+'</p>';
  const parts=p.split('/').filter(Boolean);document.getElementById('sb_crumb').innerHTML='<a href="#" data-p="/">/</a>'+parts.map((x,i)=>' / <a href="#" data-p="/'+parts.slice(0,i+1).map(encodeURIComponent).join('/')+'">'+esc(x)+'</a>').join('');
  document.querySelectorAll('#sb_crumb a').forEach(a=>a.onclick=e=>{e.preventDefault();load(decodeURIComponent(a.dataset.p))});
  let d;try{d=await (await fetch('/job/'+encodeURIComponent(JID)+'/snapshots/ls?snap='+SNAP+'&path='+encodeURIComponent(p),{headers:{Accept:'application/json'}})).json()}catch(e){d={ok:false,error:String(e)}}
  if(!d.ok){L.innerHTML='<div class="msg err">'+esc(d.error)+'</div>';return}
  L.innerHTML=d.items.length?'<table>'+d.items.map(x=>'<tr><td>'+(x.dir?'📁 <a href="#" data-d="'+esc(x.path)+'">'+esc(x.name)+'</a>':'📄 '+esc(x.name))+'</td><td class="hide-sm"><small>'+(x.dir?'':B(x.size))+'</small></td><td class="hide-sm"><small>'+esc(x.mtime)+'</small></td><td style="text-align:right;white-space:nowrap">'+
    (x.dir?'':'<a class="btn sm" href="/job/'+encodeURIComponent(JID)+'/snapshots/download?snap='+SNAP+'&path='+encodeURIComponent(x.path)+'">↓</a> ')+'<button type="button" class="btn sm" data-r="'+esc(x.path)+'">↩</button></td></tr>').join('')+'</table>':'<div class="empty">'+'Leer.'+'</div>';
  L.querySelectorAll('[data-d]').forEach(a=>a.onclick=e=>{e.preventDefault();load(a.dataset.d)});
  L.querySelectorAll('[data-r]').forEach(b=>b.onclick=()=>snapRestore(SNAP,document.getElementById('sb_t').textContent,b.dataset.r))}</script>
<p class="hint">Jeder Lauf legt einen Snapshot an. Alte Snapshots entfernt MirrorSync nach den Regeln der Aufgabe (restic forget --prune). Einzelne Dateien lädst du mit ↓ direkt herunter.</p>
{% endblock %}""",
}
