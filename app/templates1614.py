"""Vorlagen aus 1.61.4: Statusseite ohne Login und ihre Einstellungen (deutsche Quelltexte, uebersetzt ueber die
i18n-Kataloge wie templates.py)."""

NEW = {
# ------------------------------------------------------------------ Statusseite (öffentlich, ohne Login, ohne Knöpfe)
"status.html": r"""<!DOCTYPE html>
<html lang="{{ lang }}" class="th-{{ theme }}{{ ' compact' if compact }}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer"><title>{{ d.title }} – Status</title>
<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<noscript><meta http-equiv="refresh" content="{{ d.refresh }}"></noscript>
<style>
:root{--bg:#f4f6f9;--card:#fff;--fg:#1f2937;--mut:#6b7280;--bd:#e5e7eb;--green:#16a34a;--yellow:#d97706;--red:#dc2626;--blue:#2563eb;--grey:#9ca3af;--bar:#e5e7eb}
@media (prefers-color-scheme:dark){html.th-auto{--bg:#111827;--card:#1f2937;--fg:#f3f4f6;--mut:#9ca3af;--bd:#374151;--green:#22c55e;--yellow:#f59e0b;--red:#ef4444;--blue:#60a5fa;--grey:#6b7280;--bar:#374151}}
html.th-dark{--bg:#111827;--card:#1f2937;--fg:#f3f4f6;--mut:#9ca3af;--bd:#374151;--green:#22c55e;--yellow:#f59e0b;--red:#ef4444;--blue:#60a5fa;--grey:#6b7280;--bar:#374151}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1400px;margin:0 auto;padding:16px}.compact .wrap{padding:8px}
.top{display:flex;align-items:center;gap:16px;flex-wrap:wrap;background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:14px 18px;margin-bottom:14px}
.big{width:54px;height:54px;border-radius:50%;flex:0 0 54px;box-shadow:0 0 0 6px color-mix(in srgb,currentColor 18%,transparent)}
.top h1{margin:0;font-size:20px}.top .sum{font-size:15px;color:var(--mut)}.top .grow{flex:1;min-width:180px}
.cnt{display:flex;gap:10px;flex-wrap:wrap}.cnt span{display:flex;align-items:center;gap:6px;padding:6px 10px;border-radius:999px;border:1px solid var(--bd);font-weight:600}
.dot{display:inline-block;width:12px;height:12px;border-radius:50%;flex:0 0 12px}
.green{background:var(--green);color:var(--green)}.yellow{background:var(--yellow);color:var(--yellow)}.red{background:var(--red);color:var(--red)}.blue{background:var(--blue);color:var(--blue)}.grey{background:var(--grey);color:var(--grey)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}
.tile{background:var(--card);border:1px solid var(--bd);border-left:6px solid var(--grey);border-radius:12px;padding:12px 14px;min-width:0}
.tile.l-green{border-left-color:var(--green)}.tile.l-yellow{border-left-color:var(--yellow)}.tile.l-red{border-left-color:var(--red)}.tile.l-blue{border-left-color:var(--blue)}
.tile h2{margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:8px;overflow:hidden}.tile h2 b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.st{font-size:13px;color:var(--mut);margin-bottom:8px}.kv{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;font-size:13px}.kv dt{color:var(--mut)}.kv dd{margin:0;min-width:0}
.err{color:var(--red);font-weight:600}.warn{color:var(--yellow);font-weight:600}
.bar{height:10px;border-radius:6px;background:var(--bar);overflow:hidden;margin:6px 0 4px}.bar i{display:block;height:100%;background:var(--blue);transition:width .6s}
.bar.ind i{width:35%;animation:ind 1.4s infinite ease-in-out}@keyframes ind{0%{margin-left:-35%}100%{margin-left:100%}}
h3{font-size:14px;margin:18px 0 8px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}
.rem{display:flex;flex-wrap:wrap;gap:8px}.rem span{display:flex;align-items:center;gap:8px;background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:8px 12px;font-size:14px}.rem small{color:var(--mut)}
.maint{background:var(--card);border:1px solid var(--yellow);border-radius:12px;padding:10px 14px;margin-bottom:12px}
.foot{margin-top:14px;font-size:12px;color:var(--mut);display:flex;gap:10px;justify-content:space-between;flex-wrap:wrap}.foot .stale{color:var(--red);font-weight:600}
.empty{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:20px;color:var(--mut)}
.compact .tile{padding:8px 10px}.compact .top{padding:10px 12px}.compact .big{width:36px;height:36px;flex-basis:36px}
</style></head><body><div class="wrap" id="root">{% include "status_body.html" %}</div>
<script>(function(){var n={{ d.refresh|int }},root=document.getElementById('root');
function go(){var p=new URLSearchParams(location.search);p.set('partial','1');
fetch(location.pathname+'?'+p.toString(),{cache:'no-store',credentials:'omit'}).then(function(r){if(!r.ok)throw r.status;return r.text()})
.then(function(h){root.innerHTML=h}).catch(function(){var u=document.getElementById('upd');if(u){u.className='stale';u.textContent='Keine Verbindung, letzter Stand wird gezeigt.'}})
.then(function(){setTimeout(go,n*1000)})}
setTimeout(go,n*1000)})();</script>
</body></html>""",

"status_body.html": r"""<div class="top"><span class="big {{ d.overall }}" role="img" aria-label="{{ d.summary }}"></span>
<div class="grow"><h1>{{ d.title }}</h1><div class="sum">{{ d.summary }}</div></div>
<div class="cnt"><span title="OK"><i class="dot green"></i>{{ d.counts.ok }} OK</span>{% if d.counts.warn %}<span title="Warnung"><i class="dot yellow"></i>{{ d.counts.warn }} Warnung</span>{% endif %}{% if d.counts.error %}<span title="Fehler"><i class="dot red"></i>{{ d.counts.error }} Fehler</span>{% endif %}{% if d.counts.running %}<span title="läuft"><i class="dot blue"></i>{{ d.counts.running }} läuft</span>{% endif %}{% if d.counts.inactive %}<span title="aus"><i class="dot grey"></i>{{ d.counts.inactive }} aus</span>{% endif %}</div></div>
{% if d.maintenance %}<div class="maint">🛠 Wartungsmodus: Automatische Starts sind angehalten{% if d.maintenance_until %} {{ _("bis {0}", d.maintenance_until|replace("T", " ")) }}{% endif %}.</div>{% endif %}
{% if not d.jobs %}<div class="empty">Keine Aufgaben.</div>{% endif %}
<div class="grid">{% for j in d.jobs %}<div class="tile l-{{ j.light }}"><h2><i class="dot {{ j.light }}"></i><b title="{{ j.name }}">{{ j.name }}</b></h2>
<div class="st">{{ j.status_text }}{% if j.queued %} · {{ _("wartet in der Warteschlange (Platz {0})", j.queued) }}{% endif %}{% if j.retry_pending %} · ↻ neuer Versuch geplant{% endif %}</div>
{% if j.progress %}{% set p = j.progress %}<div class="bar{{ ' ind' if p.pct is none }}"><i style="width:{{ p.pct or 0 }}%"></i></div>
<dl class="kv">{% if p.pct is not none %}<dt>Fortschritt</dt><dd>{{ p.pct }} %{% if p.total_text %} · {{ p.bytes_text }} / {{ p.total_text }}{% endif %}{% if p.paused %} · ⏸ angehalten{% endif %}</dd>{% endif %}
{% if p.speed_text %}<dt>Tempo</dt><dd>{{ p.speed_text }}</dd>{% endif %}{% if p.eta_text %}<dt>Restzeit</dt><dd>{{ _("ca. {0}", p.eta_text) }}</dd>{% elif j.forecast %}<dt>Dauer</dt><dd>{{ _("ca. {0} (Vorhersage)", j.forecast.duration_text) }}</dd>{% endif %}
{% if p.elapsed_text %}<dt>Läuft seit</dt><dd>{{ p.elapsed_text }}</dd>{% endif %}</dl>
{% else %}<dl class="kv"><dt>Letzter Lauf</dt><dd>{% if j.last %}{{ j.last.time_text }} · {% if j.last.result != 'ok' and j.last.errors %}<span class="err">{{ _("{0} Fehler", j.last.errors) }}</span>{% else %}<span class="{{ 'err' if j.last.result != 'ok' else '' }}">{{ j.last.result_text }}</span>{% if j.last.errors %} · <span class="warn">{{ _("{0} Fehler", j.last.errors) }}</span>{% endif %}{% endif %}{% if j.last.warning %} · <span class="warn">⚠ Löschwarnung</span>{% endif %}{% else %}noch nie{% endif %}</dd>
{% if j.last %}<dt>Ergebnis</dt><dd>{{ _("{0} kopiert, {1} gelöscht", j.last.copied, j.last.deleted) }}{% if j.last.bytes %} · {{ j.last.bytes_text }}{% endif %} · {{ j.last.duration_text }}</dd>{% endif %}
<dt>Nächster Lauf</dt><dd>{{ j.next }}</dd>{% if j.forecast and j.active %}<dt>Vorhersage</dt><dd>{{ j.forecast.text }}</dd>{% endif %}</dl>{% endif %}
</div>{% endfor %}</div>
{% if d.remotes %}<h3>Speicherorte</h3><div class="rem">{% for r in d.remotes %}<span title="{{ r.text }}{% if r.checked_text %} · {{ _('geprüft {0}', r.checked_text) }}{% endif %}"><i class="dot {{ r.light }}"></i>{{ r.name }}<small>{{ r.text }}{% if r.ms is not none %} · {{ r.ms }} ms{% endif %}</small></span>{% endfor %}</div>{% endif %}
<div class="foot"><span id="upd">{{ _("Stand: {0}", d.time|hm(true)) }} · {{ _("lädt alle {0} s neu", d.refresh) }}</span><span>MirrorSync {{ d.version }}</span></div>""",

# ------------------------------------------------------------------ Einstellungen: Statusseite
"statuspage_settings.html": r"""{% extends "base.html" %}{% block title %}Einstellungen{% endblock %}{% block body %}{% include "tabs.html" %}
{% if err %}<div class="msg err flash" role="status">{{ err }}</div>{% endif %}{% if msg %}<div class="msg ok flash" role="status">{{ msg }}</div>{% endif %}
<form method="post"><fieldset {{ "disabled" if not can("system.statuspage") }}>
<div class="card" id="status"><h2>🚦 Statusseite ohne Login</h2>
<p class="mut" style="margin-top:-4px">Eine schreibgeschützte Seite mit Ampel, letztem und nächstem Lauf, Fortschritt laufender Aufgaben und Erreichbarkeit der Speicherorte. Gedacht zum Einbetten in Home Assistant (Webseiten-Karte) oder als Kiosk auf einem Tablet. Sie hat keine Knöpfe und zeigt keine Pfade, Zugangsdaten oder Fehlermeldungen.</p>
<label class="check"><input type="checkbox" name="status_page" {{ "checked" if c.status_page }}> Statusseite einschalten</label>
{% if pc.enabled and pc.url %}<label style="margin-top:10px">Geheimer Link</label>
<div class="row" style="align-items:center"><div style="flex:1 1 420px"><input type="text" readonly id="st_url" value="{{ pc.url }}" onclick="this.select()"></div>
<div style="flex:0 0 auto"><button type="button" class="btn" onclick="navigator.clipboard&&navigator.clipboard.writeText(document.getElementById('st_url').value)">📋 Kopieren</button> <a class="btn" href="{{ pc.url }}" target="_blank" rel="noopener noreferrer">↗ Öffnen</a></div></div>
<div class="hint">Wer den Link kennt, sieht die Seite. Gib ihn nur weiter, wo er hingehört. Mit „Neuen Link erzeugen“ unten funktioniert der alte nicht mehr. Anhängen kannst du <code>?theme=dark</code>, <code>?theme=light</code>, <code>?compact=1</code> und <code>?lang=en</code>. Dieselben Daten als JSON: den Link mit <code>.json</code> am Ende.</div>{% endif %}
<label class="check" style="margin-top:10px"><input type="checkbox" name="status_lan_only" {{ "checked" if c.status_lan_only }}> Nur aus dem eigenen Netz erreichbar (private Adressen wie 192.168.x.x, 10.x.x.x)</label>
<div class="hint">Läuft MirrorSync hinter einem Reverse-Proxy, unter Anmeldung und Sicherheit „Reverse-Proxy“ einschalten, sonst sieht MirrorSync nur die Adresse des Proxys.</div>
<div class="row" style="margin-top:10px"><div style="flex:0 0 200px"><label for="st_ref">Neu laden alle … Sekunden</label><input type="text" inputmode="numeric" name="status_refresh" id="st_ref" value="{{ c.status_refresh }}"></div>
<div style="flex:1 1 240px"><label for="st_title">Überschrift</label><input type="text" name="status_title" id="st_title" value="{{ c.status_title }}" placeholder="MirrorSync" maxlength="80"></div>
<div style="flex:0 0 180px"><label for="st_theme">Aussehen</label><select name="status_theme" id="st_theme"><option value="auto" {{ "selected" if c.status_theme == "auto" }}>wie das Gerät</option><option value="light" {{ "selected" if c.status_theme == "light" }}>hell</option><option value="dark" {{ "selected" if c.status_theme == "dark" }}>dunkel</option></select></div>
<div style="flex:0 0 180px"><label for="st_lang">Sprache</label><select name="status_lang" id="st_lang"><option value="">Systemsprache</option>{% for code, nm in LANGS() %}<option value="{{ code }}" {{ "selected" if c.status_lang == code }}>{{ nm }}</option>{% endfor %}</select></div></div>
<label class="check" style="margin-top:10px"><input type="checkbox" name="status_remotes" {{ "checked" if c.status_remotes }}> Erreichbarkeit der Speicherorte zeigen</label>
<div class="hint">Zeigt die Speicherorte der angezeigten Aufgaben mit dem letzten Messwert der <a href="/remotes/health">Speicherort-Gesundheit</a> (Abstand unter Abläufe und Glocke).</div>
<label style="margin-top:10px">Angezeigte Aufgaben</label>
<div class="chips" style="max-height:220px;overflow:auto">{% for jid, nm in jobs %}<label class="check" style="margin:0 12px 6px 0"><input type="checkbox" name="status_jobs" value="{{ jid }}" {{ "checked" if jid in c.status_jobs }}> {{ nm }}</label>{% endfor %}</div>
<div class="hint">Nichts angekreuzt = alle Aufgaben, auch neue.</div>
<p><button class="btn pri">Speichern</button></p></div></fieldset></form>
{% if pc.token_set and can("system.statuspage") %}<form method="post" action="/settings/statuspage/token" class="card" data-q="Neuen Link erzeugen? Der alte funktioniert danach nicht mehr, auch nicht in Home Assistant." onsubmit="return confirm(this.dataset.q)"><h2>🔑 Link erneuern</h2>
<p class="mut">Wenn der Link in falsche Hände geraten ist: neuen erzeugen und überall eintragen, wo die Seite angezeigt wird.</p><button class="btn del">Neuen Link erzeugen</button></form>{% endif %}
<div class="card" id="embed"><h2>🏠 In Home Assistant einbetten</h2>
{% if frames %}<p>{{ _("Einbetten erlaubt für: {0}", frames) }} (<a href="/settings/security#frames">ändern</a>)</p>{% else %}<div class="msg info">Damit die Seite in einem Home-Assistant-Dashboard erscheint, unter <a href="/settings/security#frames">Anmeldung und Sicherheit → Einbetten (iframe)</a> die Adresse von Home Assistant eintragen, z. B. <code>https://ha.example.de:8123</code>. Sonst blockiert der Browser die Anzeige im iframe. Als Kiosk direkt im Browser geht es auch ohne.</div>{% endif %}
<p class="mut">Karte „Webseite“ im Dashboard, im Code-Editor:</p>
<pre class="preview">type: iframe
url: {{ pc.url or "https://…/status/…" }}?theme=dark
aspect_ratio: 75%</pre></div>
{% include "tabs_end.html" %}{% endblock %}""",
}
