"""Vorlagen aus 1.63.0: KI-Programme (MCP), Zustimmung fuer OAuth (deutsche Quelltexte, uebersetzt ueber die i18n-Kataloge)."""

NEW = {
"mcp_settings.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
{% if msg %}<div class="msg ok flash" role="status">{{ msg }}</div>{% endif %}{% if err %}<div class="msg err flash" role="status">{{ err }}</div>{% endif %}
<style>.mcpurl{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.mcpurl code{user-select:all;word-break:break-all;font-size:14px;padding:9px 11px;flex:1 1 260px}
.gd{border-top:1px solid var(--bd)}.gd:first-of-type{border-top:0}.gd summary{cursor:pointer;padding:10px 2px;font-weight:600}.gd .in{padding:0 2px 12px}.gd p{margin:0 0 8px}
.gd pre{position:relative;margin:4px 0 10px;overflow:auto;padding-right:90px}.gd pre button{position:absolute;top:6px;right:6px}</style>
<div class="card"><h2 id="mcp">🤖 KI-Programme verbinden (MCP)</h2>
<p class="mut" style="margin-top:0">Claude, ChatGPT, Gemini und andere können MirrorSync abfragen und nach deinem Ja auch bedienen. Adresse im Programm eintragen, anmelden, Rolle wählen, erlauben. Ein API-Key geht weiterhin.</p>
<div class="mcpurl"><code id="mcpurl">{{ s.url }}</code><button type="button" class="btn pri" onclick="navigator.clipboard.writeText(document.getElementById('mcpurl').textContent);this.textContent='Kopiert'">Kopieren</button></div>
{% if not s.oauth_available %}<div class="msg info" style="margin:12px 0 0">Die Anmeldung per OAuth braucht eine öffentliche Adresse mit https. Trage sie unter <a href="/settings/security#passkeys">Anmeldung und Sicherheit</a> ein. Bis dahin geht nur der API-Key.</div>{% endif %}
<p class="hint" style="margin-bottom:0">Programme im Browser (Claude, ChatGPT, Gemini) greifen aus dem Internet zu, meist von Servern in den USA. Eine Ländersperre oder Firewall braucht dafür eine Ausnahme.</p></div>

<div class="card"><h2 id="conns">Verbundene Programme</h2>
{% if conns %}<table data-tbl="mcpconns"><tr><th>Name</th><th>Benutzer</th><th>Rolle</th><th class="hide-sm">Verbunden seit</th><th class="hide-sm">Zuletzt benutzt</th><th style="text-align:right">Aktionen</th></tr>
{% for c in conns %}<tr><td><b>{{ c.name }}</b><br><small class="mut">{{ c.host }}</small></td><td>{{ c.user }}</td><td>{{ c.role_name }}</td><td class="hide-sm"><small>{{ c.created }}</small></td>
<td class="hide-sm"><small>{% if c.last_used %}{{ c.last_used }}<br><code>{{ c.last_ip }}</code>{% else %}noch nie{% endif %}</small></td>
<td style="text-align:right;white-space:nowrap">{% if can("system.audit") %}<a class="btn sm" href="/audit?user=MCP:{{ c.name|urlencode }}">Audit</a> {% endif %}<form class="inline" method="post" action="/settings/mcp/conn/{{ c.id }}/revoke" data-q="{{ _('„{0}“ trennen? Das Programm verliert sofort den Zugriff.', c.name) }}" onsubmit="return confirm(this.dataset.q)"><button class="btn sm del">Trennen</button></form></td></tr>{% endfor %}</table>
{% else %}<p class="mut" style="margin:0">Noch kein Programm verbunden.</p>{% endif %}
<p class="hint" style="margin-bottom:0">Es gelten die Rechte der gewählten Rolle, aber nie mehr als die des Benutzers. Eine Verbindung endet auch, wenn der Benutzer ein neues Passwort bekommt oder deaktiviert wird, und nach 30 Tagen ohne Nutzung. API-Keys stehen unter <a href="/settings/api#keys">API</a>.</p></div>

<form method="post" class="card"><h2 id="mcpset">Einstellungen</h2>
<label class="check"><input type="checkbox" name="oauth_enabled" {{ "checked" if s.oauth_enabled }}> <span>Neue Programme dürfen sich per Anmeldung verbinden</span></label>
<div class="hint">Ausgeschaltet bleiben schon verbundene Programme verbunden, bis du sie trennst.</div>
<label class="check"><input type="checkbox" name="oauth_require_2fa" {{ "checked" if s.oauth_require_2fa }}> <span>Verbinden nur nach Anmeldung mit 2FA oder Passkey</span></label>
<label class="check"><input type="checkbox" name="admin_changes" {{ "checked" if s.admin_changes }}> <span>Benutzer, Rechte, Sicherheit und eigene Befehle über MCP ändern lassen</span></label>
<div class="hint">Empfehlung: aus. In Dateinamen, Dateien oder Logs können untergeschobene Anweisungen stehen. Folgt ein KI-Programm ihnen und klickt jemand zu schnell auf Ja, wären sonst Konten, Rechte oder der ganze Server betroffen. Ansehen geht immer, die REST-API ist nicht betroffen.</div>
<label for="redirects">Weitere erlaubte Rückadressen (eine je Zeile)</label>
<textarea id="redirects" name="redirects" rows="3" spellcheck="false" placeholder="https://chat.example.com/oauth/callback">{{ redirects }}</textarea>
<div class="hint">An die Rückadresse schickt MirrorSync nach dem Erlauben den Zugang. Claude, ChatGPT, Gemini und Programme auf dem eigenen PC sind schon erlaubt. Nur Adressen eintragen, denen du vertraust. Am Ende darf <code>/*</code> stehen.</div>
<p style="margin-bottom:0"><button class="btn pri">Speichern</button></p></form>

<div class="card"><h2 id="guide">Anleitung je Programm</h2>
<div class="msg info" style="margin:0 0 8px">Jede Änderung läuft in zwei Schritten: <code>plan_change</code> zeigt, was passieren würde, <code>execute_change</code> führt es aus. Gib <code>execute_change</code> im Programm <b>nie dauerhaft frei</b>, sonst entfällt dein Ja.</div>
{% for x in guides %}<details class="gd" id="g-{{ x.id }}"><summary>{{ x.name }}</summary><div class="in"><p>{{ x.text|safe }}</p>
{% for e in x.examples %}<small class="mut">{{ e.title }}</small><pre><code>{{ e.code }}</code><button type="button" class="btn sm" onclick="navigator.clipboard.writeText(this.previousElementSibling.textContent);this.textContent='Kopiert'">Kopieren</button></pre>{% endfor %}</div></details>{% endfor %}
<p class="hint" style="margin-bottom:0">{{ _("Stand der Menüs: {0}. Die Hersteller ändern sie oft.", stand) }} <code>msk_…</code> steht für einen API-Key.</p></div>

<div class="card"><h2 id="limits">Was über API und MCP nicht geht</h2>
<p class="mut" style="margin-top:0">Alles andere geht über beide Wege, mit denselben Rechten und Prüfungen wie in der Oberfläche. Gespeicherte Passwörter, Schlüssel und Tokens gibt MirrorSync nie heraus, sie lassen sich nur neu setzen.</p>
<table data-tbl="mcplimits"><tr><th>Funktion</th><th>REST-API</th><th>MCP</th><th>Warum</th></tr>
{% for r in limits %}<tr><td>{{ r.text }}{% if r.api %}<br><small class="mut"><code>{{ r.name }}</code></small>{% endif %}</td><td>{{ "ja" if r.api else "nein" }}</td><td>{% if r.mcp %}ja{% elif r.switch %}nein, mit Schalter{% else %}nein{% endif %}</td><td><small>{{ r.why }}</small></td></tr>{% endfor %}</table></div>
{% include "tabs_end.html" %}{% endblock %}""",

"oauth.html": r"""<!doctype html>
<html lang="{{ lang_code() }}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>Zugriff erlauben · MirrorSync</title><link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<script>try{const t=localStorage.getItem('ms-theme');if(t)document.documentElement.dataset.theme=t}catch(e){}</script>
<style>
:root{--bg:#f6f7f9;--card:#fff;--card2:#f9fafb;--fg:#0f172a;--mut:#64748b;--bd:#e5e7eb;--bd2:#d1d5db;--acc:#4f46e5;--acc-fg:#fff;--acc-soft:rgba(79,70,229,.12);--err:#dc2626;--err-soft:rgba(220,38,38,.1);--warn:#b45309;--warn-soft:rgba(245,158,11,.13)}
:root[data-theme=dark]{--bg:#09090b;--card:#111114;--card2:#16161a;--fg:#ececf1;--mut:#9a9aa7;--bd:#232329;--bd2:#2e2e36;--acc:#8b93ff;--acc-fg:#0b0b10;--acc-soft:rgba(139,147,255,.16);--err:#f87171;--err-soft:rgba(248,113,113,.12);--warn:#fbbf24;--warn-soft:rgba(251,191,36,.12)}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#09090b;--card:#111114;--card2:#16161a;--fg:#ececf1;--mut:#9a9aa7;--bd:#232329;--bd2:#2e2e36;--acc:#8b93ff;--acc-fg:#0b0b10;--acc-soft:rgba(139,147,255,.16);--err:#f87171;--err-soft:rgba(248,113,113,.12);--warn:#fbbf24;--warn-soft:rgba(251,191,36,.12)}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:16px;font:14px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Inter,sans-serif;background:var(--bg);color:var(--fg)}
.box{width:100%;max-width:520px;background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:26px}
h1{font-size:19px;margin:0 0 10px;overflow-wrap:anywhere}p{margin:0 0 12px}.mut{color:var(--mut)}
.host{font-size:20px;font-weight:700;background:var(--card2);border:1px solid var(--bd);border-radius:10px;padding:10px 12px;margin:4px 0 12px;overflow-wrap:anywhere}
.warn,.err{padding:10px 12px;border-radius:8px;margin:0 0 12px;border:1px solid var(--warn);background:var(--warn-soft)}.err{border-color:var(--err);background:var(--err-soft)}
label.f{display:block;margin:12px 0 5px;font-weight:600}input[type=text]{width:100%;height:38px;padding:0 11px;border:1px solid var(--bd2);border-radius:8px;background:var(--card2);color:var(--fg);font:inherit}
.roles{max-height:290px;overflow:auto;border:1px solid var(--bd);border-radius:10px}.role{display:flex;gap:10px;padding:9px 12px;border-top:1px solid var(--bd);cursor:pointer}.role:first-child{border-top:0}.role:hover{background:var(--card2)}.role input{accent-color:var(--acc);margin-top:4px}
.btns{display:flex;gap:10px;margin-top:18px}button,.b{flex:1;height:42px;border:0;border-radius:8px;background:var(--acc);color:var(--acc-fg);font:inherit;font-weight:600;cursor:pointer;text-align:center;text-decoration:none;line-height:42px;padding:0 12px}
button.alt{background:var(--card2);color:var(--fg);border:1px solid var(--bd2);line-height:normal}code{font-family:ui-monospace,monospace;font-size:12.5px;overflow-wrap:anywhere}
:focus-visible{outline:3px solid var(--acc-soft);outline-offset:1px}a{color:var(--acc)}
</style></head><body><main class="box">
{% if mode == "consent" %}<h1>{{ _("„{0}“ möchte auf MirrorSync zugreifen", client.name) }}</h1>
<p class="mut" style="margin-bottom:2px">Der Zugang geht an:</p><div class="host">{{ host }}</div>
{% if local %}<div class="warn">Das ist ein Programm auf dem Gerät, an dem du gerade sitzt. Den Namen kann jedes Programm frei wählen. Erlaube es nur, wenn du das Verbinden eben selbst gestartet hast.</div>
{% elif not known %}<div class="warn">Diese Adresse hat ein Admin von MirrorSync selbst eingetragen. Den Namen kann jedes Programm frei wählen, entscheidend ist die Adresse. Erlaube es nur, wenn du das Verbinden eben selbst gestartet hast.</div>
{% else %}<p class="mut">Erlaube es nur, wenn du das Verbinden eben selbst gestartet hast.</p>{% endif %}
{% if err %}<div class="err" role="alert">{{ err }}</div>{% endif %}
<form method="post" action="/oauth/authorize" data-nodirty><input type="hidden" name="pid" value="{{ pid }}"><input type="hidden" name="csrf" value="{{ csrf }}">
<label class="f" id="rl">Was darf das Programm?</label>
<div class="roles" role="radiogroup" aria-labelledby="rl">{% for rid, r in roles.items() %}<label class="role"><input type="radio" name="role" value="{{ rid }}" required><span><b>{{ r.name }}</b>{% if r.description %}<br><small class="mut">{{ r.description }}</small>{% endif %}{% if rid == "admin" %}<br><small style="color:var(--warn)">Darf alles, was du darfst. Meist reicht eine kleinere Rolle.</small>{% endif %}</span></label>{% endfor %}</div>
<label class="f" for="n">Name in der Liste</label><input id="n" type="text" name="name" maxlength="60" value="{{ client.name }}">
<p class="mut" style="margin:12px 0 0;font-size:13px">{{ _("Angemeldet als {0}. Das Programm bekommt nie mehr Rechte als du. Trennen kannst du es jederzeit unter Einstellungen → KI-Programme (MCP).", g.user) }}</p>
<div class="btns"><button class="alt" name="decision" value="deny" formnovalidate>Ablehnen</button><button name="decision" value="allow">Erlauben</button></div></form>
{% elif mode == "no2fa" %}<h1>Zuerst 2FA einrichten</h1><p>Ein KI-Programm verbinden geht nur nach einer Anmeldung mit Zwei-Faktor-Code oder Passkey. Richte das unter „Mein Konto“ ein und starte das Verbinden im Programm danach neu.</p>
<div class="btns"><a class="b" href="/account#twofa">Zu „Mein Konto“</a></div>
{% else %}<h1>Verbinden nicht möglich</h1><div class="err" role="alert">{{ err }}</div>{% if uri %}<p class="mut">Rückadresse:<br><code>{{ uri }}</code></p>{% if can_edit %}<div class="btns"><a class="b" href="/settings/mcp#mcpset">Zu den Einstellungen</a></div>{% endif %}{% endif %}{% endif %}
</main></body></html>""",

# Oberflaeche auf allen Seiten (1.63.0): Filter und verschiebbare Spalten, Hinweis auf Ungespeichertes, mittlere Maustaste
"ui.html": r"""<style>
.tf-hide{display:none!important}.tbar{display:flex;gap:6px;justify-content:flex-end;margin:0 0 4px}.tbar .btn{height:26px;padding:0 9px;font-size:12px}.tbar .btn.on{border-color:var(--acc);color:var(--acc)}
.tpanel{border:1px solid var(--bd);border-radius:10px;background:var(--card2);padding:10px;margin:0 0 8px;display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end}.tpanel[hidden]{display:none}
.tpanel label{display:block;font-size:12px;margin:0;color:var(--mut);flex:1 1 130px;min-width:0}.tpanel input{width:100%;height:32px;margin-top:2px}.tpanel .mut{font-size:12.5px;align-self:center}
.tcol{display:inline-flex;align-items:center;gap:2px;border:1px solid var(--bd2);border-radius:8px;background:var(--card);padding:2px 4px;font-size:13px}.tcol button{border:0;background:none;color:var(--fg);cursor:pointer;font:inherit;padding:4px 7px;border-radius:6px}.tcol button:hover{background:var(--acc-soft)}.tcol button:disabled{opacity:.25;cursor:default}
th.tdrag{cursor:grab;touch-action:pan-y}th.tsize{cursor:col-resize!important}th.tmoving{opacity:.45}th.tleft{box-shadow:inset 3px 0 0 var(--acc)}th.tright{box-shadow:inset -3px 0 0 var(--acc)}
.dirtybar{position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:95;display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:center;background:var(--card);border:1px solid var(--warn);border-radius:12px;box-shadow:0 10px 34px rgba(0,0,0,.25);padding:8px 12px;max-width:94vw}.dirtybar[hidden]{display:none}
tr[data-href],.ev[data-href]{cursor:pointer}
</style>
<div class="dirtybar" id="dirtybar" role="status" hidden><span>✏️ <b>Nicht gespeicherte Änderungen</b></span><button type="button" class="btn sm pri" id="dirtysave">Speichern</button><button type="button" class="btn sm" id="dirtyshow">Zur Stelle</button><button type="button" class="btn sm" id="dirtydrop">Verwerfen</button></div>
<script>
/* Tabellen: Filter und Spalten. Reihenfolge und Breite merkt sich der Browser je Tabellenart, den Filter nur dieser Tab. */
(()=>{const T=new WeakMap(),mob=()=>matchMedia('(max-width:860px)').matches;let busy=false;
const get=(s,k)=>{try{return JSON.parse(s.getItem(k)||'null')}catch(e){return null}},put=(s,k,v)=>{try{v?s.setItem(k,JSON.stringify(v)):s.removeItem(k)}catch(e){}};
const cells=tr=>[...tr.children],el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const rows=t=>[...t.rows].slice(1);
const full=(s,tr)=>tr.children.length===1&&(tr.children[0].colSpan||1)>=s.n&&s.n>1;
const flat=(s,tr)=>tr.children.length===s.n&&cells(tr).every(c=>(c.colSpan||1)===1);
const text=c=>{let x=c.textContent;c.querySelectorAll('input[type=text],select').forEach(i=>{x+=' '+(i.tagName==='SELECT'?(i.selectedOptions[0]||{}).textContent||'':i.value)});return x.toLowerCase().replace(/\s+/g,' ')};
function place(s,tr){if(!flat(s,tr))return;const cur=s.done.get(tr)||s.base;if(cur.join()===s.order.join())return;
  const by={};cells(tr).forEach((c,i)=>{by[cur[i]]=c});s.order.forEach(i=>tr.append(by[i]));s.done.set(tr,s.order.slice())}
function arrange(s){busy=true;place(s,s.head);rows(s.t).forEach(r=>place(s,r));s.obs.takeRecords();busy=false}
function widths(s){cells(s.head).forEach((c,i)=>{const w=s.width[s.order[i]];if(w){c.style.width=w+'px';c.style.minWidth=w+'px'}else if(s.t.dataset.tw){c.style.width=s.w0[s.order[i]];c.style.minWidth=''}});s.t.dataset.tw='1'}
function keep(s){const moved=s.order.join()!==s.base.join(),w=Object.keys(s.width).length;put(localStorage,s.key,moved||w?{o:s.order,w:s.width}:null)}
function filter(s){if(!s.panel)return;const q=Object.entries(s.q).filter(([,v])=>v.trim()).map(([k,v])=>[k,v.toLowerCase().trim().split(/\s+/)]);let n=0,m=0,last=true,sep=null,hit=false;
  busy=true;const show=(r,on)=>r.classList.toggle('tf-hide',!on);
  rows(s.t).forEach(r=>{
    if(!flat(s,r)){if(full(s,r)){if(r.matches('.tsep')){if(sep)show(sep,hit||!q.length);sep=r;hit=false}else if(r.matches('.adet')||r.querySelector('table'))show(r,last)}return}
    m++;const cur=s.done.get(r)||s.base,c=cells(r);let all=null;
    last=q.every(([k,ws])=>{const x=k==='*'?(all??=c.map(text).join(' ')):text(c[cur.indexOf(+k)]);return ws.every(w=>x.includes(w))});
    if(last){n++;hit=true}show(r,last)});
  if(sep)show(sep,hit||!q.length);
  s.obs.takeRecords();busy=false;s.cnt.textContent=q.length?'{0} von {1} Zeilen'.replace('{0}',n).replace('{1}',m):'';s.fb.classList.toggle('on',q.length>0);
  if(q.length)unpick(s);put(sessionStorage,s.fkey,q.length||!s.panel.hidden?{q:s.q,open:!s.panel.hidden}:null)}
/* Ausgewählt bleibt nur, was sichtbar ist: sonst löscht man mit „alle auswählen“ auch ausgeblendete Zeilen */
function unpick(s){rows(s.t).forEach(r=>{if(!r.classList.contains('tf-hide')||!flat(s,r))return;const c=cells(r)[(s.done.get(r)||s.base).indexOf(0)];const b=c&&c.querySelector('input[type=checkbox]:checked');if(b){b.disabled=false;b.click()}})}
function move(s,from,to){const o=s.order.slice(),x=o.splice(from,1)[0];o.splice(to,0,x);s.order=o;arrange(s);widths(s);keep(s);colPanel(s)}
function colPanel(s){const p=s.cols;if(!p||p.hidden)return;p.textContent='';s.order.forEach((i,pos)=>{if(!s.names[i])return;const b=el('span','tcol'),l=el('button','','◀'),r=el('button','','▶');l.type=r.type='button';l.title='Nach links';r.title='Nach rechts';
    l.setAttribute('aria-label',s.names[i]+': '+l.title);r.setAttribute('aria-label',s.names[i]+': '+r.title);
    l.disabled=pos<=s.pin;r.disabled=pos>=s.n-1;l.onclick=()=>move(s,pos,pos-1);r.onclick=()=>move(s,pos,pos+1);b.append(l,el('span','',s.names[i]),r);p.append(b)});
  const x=el('button','btn sm','Zurücksetzen');x.type='button';x.onclick=()=>{s.order=s.base.slice();s.width={};arrange(s);widths(s);keep(s);colPanel(s)};p.append(x,el('span','mut','Überschriften lassen sich auch mit der Maus ziehen. Ziehen am rechten Rand ändert die Breite.'))}
function bar(s){const t=s.t,tile=t.closest('.dtile');let host=t;while(host.parentElement&&/auto|scroll/.test(getComputedStyle(host.parentElement).overflowY)&&host.parentElement.tagName!=='MAIN'&&!host.parentElement.matches('dialog,.dbody'))host=host.parentElement;
  const old=host.previousElementSibling;if(old&&old.classList.contains('twrap'))old.remove();
  const w=el('div','twrap'),b=el('div','tbar'),f=el('button','btn','🔎 Filter'),c=el('button','btn','⇆ Spalten');f.type=c.type='button';f.title='Zeilen dieser Tabelle filtern';c.title='Spalten verschieben';s.fb=f;
  const p=s.panel=el('div','tpanel'),k=s.cols=el('div','tpanel');p.hidden=k.hidden=true;
  const field=(key,name)=>{const l=el('label','',name),i=el('input');i.type='text';i.autocomplete='off';i.value=s.q[key]||'';i.oninput=()=>{s.typed=Date.now();window.msTyped=s.typed;s.q[key]=i.value;filter(s)};i.onkeydown=e=>{if(e.key==='Enter')e.preventDefault()};l.append(i);p.append(l)};
  field('*','Alle Spalten');s.names.forEach((n,i)=>{if(n&&!s.act.includes(i))field(i,n)});
  s.cnt=el('span','mut');const z=el('button','btn sm','Filter leeren');z.type='button';z.onclick=()=>{s.q={};p.querySelectorAll('input').forEach(i=>{i.value=''});filter(s)};p.append(s.cnt,z);
  f.onclick=()=>{p.hidden=!p.hidden;f.setAttribute('aria-expanded',!p.hidden);if(!p.hidden)p.querySelector('input').focus();else z.click();filter(s)};
  c.onclick=()=>{k.hidden=!k.hidden;c.setAttribute('aria-expanded',!k.hidden);colPanel(s)};
  if(!t.dataset.nofilter)b.append(f);b.append(c);w.append(b,p,k);host.before(w);s.wrap=w;
  if(tile){const h=tile.querySelector('.dhead');if(h){h.querySelectorAll('.tbar').forEach(x=>x.remove());b.style.margin='0';f.textContent='🔎';c.textContent='⇆';f.setAttribute('aria-label',f.title);c.setAttribute('aria-label',c.title);h.insertBefore(b,h.querySelector('.dedit'))}}
  const st=get(sessionStorage,s.fkey);if(st&&!t.dataset.nofilter){s.q=st.q||{};p.hidden=!st.open;p.querySelectorAll('label input').forEach((i,x)=>{i.value=s.q[s.keys[x]]||''});filter(s)}}
function size(s){const many=rows(s.t).filter(r=>flat(s,r)).length>1;if(s.wrap)s.wrap.style.display=many||Object.values(s.q).some(Boolean)?'':'none'}
function drag(s){const h=s.head;const at=x=>cells(h).findIndex(c=>{const r=c.getBoundingClientRect();return x>=r.left&&x<r.right});
  const edge=e=>{const c=e.target.closest('th');return c&&h.contains(c)&&e.clientX>c.getBoundingClientRect().right-7};
  h.addEventListener('pointermove',e=>{if(e.buttons)return;const c=e.target.closest('th');if(c)c.classList.toggle('tsize',edge(e))});
  h.addEventListener('pointerdown',e=>{const c=e.target.closest('th');if(!c||e.button||e.pointerType==='touch'||mob()||e.target.closest('input,button,a,select'))return;
    const from=cells(h).indexOf(c),x0=e.clientX,w0=c.getBoundingClientRect().width,rs=edge(e);if(!rs&&(!s.names[s.order[from]]||from<s.pin))return;let on=false,to=from;
    const clear=()=>cells(h).forEach(x=>x.classList.remove('tleft','tright','tmoving'));
    const mv=ev=>{if(!on&&Math.abs(ev.clientX-x0)<6)return;on=true;window.msTyped=Date.now();ev.preventDefault();getSelection().removeAllRanges();
      if(rs){s.width[s.order[from]]=Math.max(40,Math.round(w0+ev.clientX-x0));widths(s);return}
      clear();c.classList.add('tmoving');const i=at(ev.clientX);if(i<0)return;to=Math.max(s.pin,i);if(to!==from)cells(h)[to].classList.add(to<from?'tleft':'tright')};
    const up=ev=>{removeEventListener('pointermove',mv);removeEventListener('pointerup',up);removeEventListener('pointercancel',up);clear();if(!on)return;
      const stop=x=>{x.stopPropagation();x.preventDefault()};h.addEventListener('click',stop,{capture:true,once:true});setTimeout(()=>h.removeEventListener('click',stop,true),50);
      if(rs)keep(s);else if(ev.type==='pointerup'&&to!==from)move(s,from,to)};
    addEventListener('pointermove',mv);addEventListener('pointerup',up);addEventListener('pointercancel',up)})}
function setup(t){if(T.has(t)||!t.rows.length||t.closest('.tpanel'))return;const h=t.rows[0],c=cells(h);if(c.length<2||!c.every(x=>x.tagName==='TH'&&(x.colSpan||1)===1))return;
  const names=c.map(x=>x.textContent.trim().replace(/\s+/g,' '));const s={t,head:h,n:c.length,names,base:c.map((_,i)=>i),q:{},width:{},w0:c.map(x=>x.style.width),done:new WeakMap()};
  s.act=names.map((n,i)=>n==='Aktionen'?i:-1);s.pin=names[0]?0:1;s.keys=['*',...names.map((n,i)=>n&&!s.act.includes(i)?i:null).filter(x=>x!==null)];
  const id=t.dataset.tbl||t.id||names.join('|');s.key='ms-tbl-'+id;s.fkey='ms-tf-'+location.pathname+'-'+id;s.order=s.base.slice();
  const st=get(localStorage,s.key);if(st&&Array.isArray(st.o)&&st.o.slice().sort((a,b)=>a-b).join()===s.base.join()){s.order=st.o;s.width=st.w||{}}
  T.set(t,s);if(!names.some(Boolean))return;
  s.obs=new MutationObserver(()=>{if(busy)return;arrange(s);size(s);if(Object.values(s.q).some(Boolean))filter(s)});
  arrange(s);if(Object.keys(s.width).length)widths(s);c.forEach((x,i)=>{if(names[i])x.classList.add('tdrag')});
  bar(s);size(s);drag(s);s.obs.observe(t,{childList:true,subtree:true})}
const scan=r=>{if(r.nodeType!==1)return;if(r.tagName==='TABLE')setup(r);r.querySelectorAll('table').forEach(setup)};
scan(document.querySelector('main')||document.body);
new MutationObserver(l=>{if(!busy)l.forEach(m=>m.addedNodes.forEach(scan))}).observe(document.body,{childList:true,subtree:true});
document.addEventListener('change',e=>{if(e.isTrusted&&e.target.matches('input[type=checkbox]'))setTimeout(()=>document.querySelectorAll('main table').forEach(t=>{const s=T.get(t);if(s&&Object.values(s.q).some(v=>v&&v.trim()))unpick(s)}))})})();

/* Nicht gespeicherte Änderungen: Hinweis oben und Rückfrage des Browsers beim Verlassen der Seite */
(()=>{const S=new Map(),bar=document.getElementById('dirtybar'),NO='[method=get],[method=dialog],.inline,.selbar,.pdate,[data-nodirty],details.pausemenu form';let going=null;
const val=f=>{const o=[];new FormData(f).forEach((v,k)=>o.push(k+'='+(v instanceof File?v.name+':'+v.size:v)));return o.join('\n')};
const form=x=>{const f=x&&x.closest?(x.form||x.closest('form')):null;return f&&f.method==='post'&&!f.matches(NO)?f:null};
const first=e=>{const f=form(e.target);if(f&&!S.has(f))S.set(f,val(f))};
['focusin','pointerdown','keydown'].forEach(n=>document.addEventListener(n,first,true));
const open=f=>f.isConnected&&f!==going&&!f.closest('dialog:not([open])');
const dirty=()=>[...S].filter(([f,v])=>open(f)&&val(f)!==v).map(x=>x[0]);window.msDirty=()=>dirty().length>0;
const btn=f=>[...f.elements].find(b=>b.matches('button.pri:not([type=button]):not([formaction])')&&!b.disabled&&b.offsetParent);
const upd=()=>{const d=dirty();bar.hidden=!d.length||!!document.querySelector('dialog[open]');if(!d.length)return;document.getElementById('dirtysave').hidden=!(d.length===1&&btn(d[0]))};
let W=null;const later=()=>{clearTimeout(W);W=setTimeout(upd,60)};['input','change','click','drop'].forEach(n=>document.addEventListener(n,later));
document.getElementById('dirtysave').onclick=()=>{const f=dirty()[0],b=f&&btn(f);if(b)b.click()};
document.getElementById('dirtyshow').onclick=()=>{const f=dirty()[0];if(!f)return;const x=[...f.elements].find(i=>i.offsetParent&&('defaultValue' in i)&&(i.type==='checkbox'||i.type==='radio'?i.checked!==i.defaultChecked:i.value!==i.defaultValue))||f;x.scrollIntoView({block:'center',behavior:'smooth'});if(x.focus)x.focus({preventScroll:true})};
document.getElementById('dirtydrop').onclick=()=>{if(!confirm('Nicht gespeicherte Änderungen verwerfen?'))return;S.clear();location.reload()};
const leave=f=>{going=f;setTimeout(()=>{going=null;later()},3000)};
addEventListener('submit',e=>{if(!e.defaultPrevented&&!e.target.matches('[method=dialog]'))leave(e.target)});
const sub=HTMLFormElement.prototype.submit;HTMLFormElement.prototype.submit=function(){leave(this);return sub.call(this)};
addEventListener('beforeunload',e=>{if(dirty().length){e.preventDefault();e.returnValue=''}})})();

/* Zeilen mit Ziel: Klick öffnet, Strg + Klick und die mittlere Maustaste öffnen einen neuen Tab */
(()=>{const INNER='a,button,input,select,textarea,label,summary,details';
const row=e=>{const r=e.target.closest&&e.target.closest('[data-href]');if(!r)return null;const i=e.target.closest(INNER);return i&&r.contains(i)?null:r};
document.addEventListener('click',e=>{const r=row(e);if(!r||e.defaultPrevented||(!e.ctrlKey&&!e.metaKey&&String(getSelection())))return;if(e.ctrlKey||e.metaKey||e.shiftKey)window.open(r.dataset.href,'_blank','noopener');else location.href=r.dataset.href});
const mid=e=>e.button===1&&(row(e)||(e.target.closest&&e.target.closest('[data-mid]')));
document.addEventListener('mousedown',e=>{if(mid(e))e.preventDefault()});   /* kein Scroll-Kreuz */
document.addEventListener('auxclick',e=>{if(e.button!==1)return;const a=e.target.closest&&e.target.closest('a[href="#"]');if(a){e.preventDefault()}const t=mid(e);if(!t)return;e.preventDefault();e.target.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,ctrlKey:true}))})})();
</script>""",
}
