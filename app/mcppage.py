"""Seite "KI-Programme (MCP)" (/settings/mcp): Schalter, verbundene Programme, Anleitung je Programm und die Liste, was ueber
API und MCP nicht geht. Dazu dieselben Angaben fuer die REST-API und MCP (seit 1.63.0).

Anleitungen: (id, Name, Text, [(Ueberschrift, Code), …]). `code` und **fett** wie in der Hilfe. {url} = Adresse des MCP-Servers.
Codebeispiele werden nicht uebersetzt. STAND nennt den Monat, in dem die Menues zuletzt nachgesehen wurden."""
from flask import g, request, session

import apigui
from api import ApiError
from apigui import ARR, BOOL, S, STR, STRS, _check_keys, action

core = None
STAND = "12/2026"
GUIDES = [
    ("claude", "Claude (Browser, Desktop, Handy)",
     "Auf claude.ai unter **Customize → Connectors** auf **Add → Add custom connector**, die Adresse einfügen, **Continue** und **Add**, danach "
     "**Connect**. Es öffnet sich MirrorSync: anmelden, Rolle wählen, erlauben. Die Verbindung gilt dann auch in der Desktop-App und am Handy.", []),
    ("claude-code", "Claude Code",
     "Befehl im Terminal ausführen, danach in Claude Code `/mcp` eingeben, **mirrorsync** wählen und anmelden. Mit API-Key entfällt die Anmeldung.",
     [("Mit Anmeldung", "claude mcp add --transport http mirrorsync {url}"),
      ("Mit API-Key", "claude mcp add --transport http mirrorsync {url} --header \"Authorization: Bearer msk_…\"")]),
    ("claude-desktop", "Claude Desktop im Heimnetz (ohne öffentliche Adresse)",
     "Ist MirrorSync nur im eigenen Netz erreichbar, verbindet `mcp-remote` die Desktop-App. Dafür muss Node.js installiert sein. In "
     "**Settings → Developer → Edit Config** eintragen und Claude neu starten. Bei einer Adresse mit http zusätzlich `\"--allow-http\"` in die Liste setzen.",
     [("claude_desktop_config.json", '{\n  "mcpServers": {\n    "mirrorsync": {\n      "command": "npx",\n      "args": ["mcp-remote", "{url}", "--header", "Authorization:${AUTH}"],\n'
       '      "env": { "AUTH": "Bearer msk_…" }\n    }\n  }\n}')]),
    ("chatgpt", "ChatGPT (Browser)",
     "Auf chatgpt.com/plugins auf **Plus → Add custom MCP server**, die Adresse als Server URL eintragen, bei der Authentifizierung **OAuth** wählen, "
     "den Hinweis bestätigen und mit **Create as a plugin** anlegen, danach installieren und anmelden. Manche Konten haben den Menüpunkt noch nicht.", []),
    ("gemini", "Gemini (Browser)",
     "In Gemini unter **Settings → Connected Apps → Custom apps** auf **Add a custom app**, die Adresse einfügen und anmelden. Laut Google zurzeit nur "
     "in den USA, auf Englisch, mit privatem Konto ab 18 Jahren und eingeschaltetem Verlauf.", []),
    ("gemini-cli", "Gemini CLI",
     "Mit Anmeldung: Adresse in `~/.gemini/settings.json` eintragen, Gemini starten und `/mcp auth mirrorsync` eingeben. Mit API-Key genügt der Befehl.",
     [("Mit Anmeldung", '{\n  "mcpServers": {\n    "mirrorsync": { "httpUrl": "{url}" }\n  }\n}'),
      ("Mit API-Key", "gemini mcp add --transport http --header \"Authorization: Bearer msk_…\" mirrorsync {url}")]),
    ("codex", "Codex",
     "In `~/.codex/config.toml` eintragen und danach `codex mcp login mirrorsync` ausführen. Mit API-Key steht der Key in einer Umgebungsvariable.",
     [("Mit Anmeldung", "[mcp_servers.mirrorsync]\nurl = \"{url}\""),
      ("Mit API-Key", "[mcp_servers.mirrorsync]\nurl = \"{url}\"\nbearer_token_env_var = \"MIRRORSYNC_KEY\"")]),
    ("mistral", "Mistral (Le Chat)",
     "Unter **Intelligence → Connectors → Add Connector → Custom MCP Connector** die Adresse eintragen und als Anmeldung **Bearer** mit einem API-Key wählen. "
     "Für die Anmeldung per OAuth zeigt MirrorSync beim Verbinden die Rückadresse an, sie muss dann unten eingetragen werden.", []),
    ("perplexity", "Perplexity",
     "In den Einstellungen unter Connectors auf **Add custom → Connector → Remote**, die Adresse eintragen und **API Key** oder **OAuth** wählen. Für OAuth "
     "vorher unten diese Rückadresse eintragen:", [("Rückadresse", "https://www.perplexity.ai/rest/connections/oauth_callback")]),
    ("copilot", "Microsoft Copilot Studio",
     "Beim Agenten unter **Tools → Add a tool → New tool → Model Context Protocol** die Adresse eintragen. Als Anmeldung **API key** (Header "
     "`Authorization`) oder **OAuth 2.0 → Dynamic discovery**. Die dort angezeigte Rückadresse unten eintragen.", []),
    ("grok", "Grok Build",
     "Befehl im Terminal ausführen. Beim ersten Zugriff öffnet sich der Browser zum Anmelden.",
     [("Mit Anmeldung", "grok mcp add --transport http mirrorsync {url}"),
      ("Mit API-Key", "grok mcp add --transport http mirrorsync {url} --header \"Authorization: Bearer msk_…\"")]),
    ("vscode", "VS Code (GitHub Copilot)",
     "In `.vscode/mcp.json` eintragen und den Server dort starten, VS Code öffnet die Anmeldung. Für VS Code im Browser vorher unten "
     "`https://vscode.dev/redirect` als Rückadresse eintragen.",
     [("Mit Anmeldung", '{\n  "servers": {\n    "mirrorsync": { "type": "http", "url": "{url}" }\n  }\n}'),
      ("Mit API-Key", '{\n  "servers": {\n    "mirrorsync": {\n      "type": "http",\n      "url": "{url}",\n      "headers": { "Authorization": "Bearer msk_…" }\n    }\n  }\n}')]),
    ("cursor", "Cursor",
     "In `~/.cursor/mcp.json` eintragen und in den Einstellungen unter MCP auf **Connect** klicken. Für Cursor im Browser vorher unten "
     "`https://www.cursor.com/agents/mcp/oauth/callback` als Rückadresse eintragen.",
     [("Mit Anmeldung", '{\n  "mcpServers": {\n    "mirrorsync": { "url": "{url}" }\n  }\n}'),
      ("Mit API-Key", '{\n  "mcpServers": {\n    "mirrorsync": {\n      "url": "{url}",\n      "headers": { "Authorization": "Bearer msk_…" }\n    }\n  }\n}')]),
    ("lmstudio", "LM Studio",
     "Rechts unter **Program → Install → Edit mcp.json** eintragen. Hier mit API-Key.",
     [("mcp.json", '{\n  "mcpServers": {\n    "mirrorsync": {\n      "url": "{url}",\n      "headers": { "Authorization": "Bearer msk_…" }\n    }\n  }\n}')]),
    ("openwebui", "Open WebUI",
     "Als Admin unter **Admin Settings → External Tools** auf **+**, als Typ **MCP (Streamable HTTP)** wählen und die Adresse eintragen. Anmeldung mit "
     "**Bearer** und API-Key oder mit **OAuth 2.1** und **Register Client**. Für OAuth die Rückadresse von Open WebUI unten eintragen.", []),
    ("n8n", "n8n",
     "Im **AI Agent** den Node **MCP Client Tool** hinzufügen: Endpoint ist die Adresse, Server Transport **HTTP Streamable**. Anmeldung mit "
     "**Bearer Auth** und API-Key oder mit **MCP OAuth2**. Für OAuth die im Zugang angezeigte **OAuth Redirect URL** unten eintragen. Feste Abläufe ohne KI "
     "baust du besser mit der REST-API, dort gibt es keinen Plan mit Rückfrage.", []),
    ("other", "Andere Programme",
     "Nötig ist ein Programm, das MCP über **Streamable HTTP** kann. Adresse eintragen und anmelden. Kann es kein OAuth, einen API-Key als Header mitschicken: "
     "`Authorization: Bearer msk_…`, `Authorization: msk_…` oder `X-API-Key: msk_…`. Programme, die nur lokale Server kennen, verbindet `mcp-remote`.",
     [("mcp-remote", "npx mcp-remote {url} --header \"Authorization: Bearer msk_…\"")]),
]


def _t(text, *a):
    return core.i18n.t(text, *a)


def mcp_url():
    """Adresse des MCP-Servers zum Kopieren: aus der Einstellung, sonst die aufgerufene Adresse."""
    b = core.oauth.base_url() or (core.load_settings().get("public_url") or "").strip().rstrip("/") or request.host_url.rstrip("/")
    return b + "/mcp"


def guides(fmt=True):
    url = mcp_url()
    f = core.helpdoc._fmt if fmt else core.helpdoc._plain
    return [{"id": i, "name": _t(n), "text": f(_t(tx)), "examples": [{"title": _t(a), "code": c.replace("{url}", url)} for a, c in ex]}
            for i, n, tx, ex in GUIDES]


def settings_view():
    return {"url": mcp_url(), "oauth_enabled": core.oauth.enabled(), "oauth_available": bool(core.oauth.base_url()),
            "oauth_require_2fa": core.oauth.need_2fa(), "admin_changes": core.mcpserver.admin_changes(),
            "redirects": core.oauth.own_entries()}


def save(d):
    """Einstellungen speichern (GUI und REST). Nur angegebene Felder. Liefert einen Fehlertext oder None."""
    ch = {}
    for k, target in (("oauth_enabled", "oauth_enabled"), ("oauth_require_2fa", "oauth_require_2fa"), ("admin_changes", "mcp_admin_changes")):
        if k in d:
            ch[target] = apigui._bool(d[k])
    if "redirects" in d:
        ch["oauth_redirects"], err = core.oauth.clean_entries(d["redirects"])
        if err:
            return err
    with core._lock:
        st = core.load_settings()
        st.update(ch)
        core.save_settings(st)
    return None


# ---------------------------------------------------------------- REST-API und MCP
MCP_PROPS = {"oauth_enabled": S(BOOL, "Neue Programme dürfen sich per Anmeldung (OAuth) verbinden. Ausgeschaltet bleiben verbundene Programme verbunden"),
             "oauth_require_2fa": S(BOOL, "Zustimmen nur nach Anmeldung mit 2FA oder Passkey"),
             "admin_changes": S(BOOL, "Benutzer, Rechte, Sicherheit und eigene Befehle über MCP änderbar (Standard aus)"),
             "redirects": dict(STRS, description="Eigene Rückadressen (https), zusätzlich zu Claude, ChatGPT, Gemini und dem eigenen PC")}


@action("get_mcp_settings", "GET", "/mcp/settings", "system.api", "MCP",
        "Einstellungen des MCP-Servers: Adresse, Anmeldung per OAuth, 2FA-Pflicht, Sperre für Benutzer und Sicherheit, eigene Rückadressen.", ro=True)
def a_get_mcp(a):
    return settings_view()


@action("update_mcp_settings", "PATCH", "/mcp/settings", "system.api", "MCP",
        "Einstellungen des MCP-Servers ändern. Nur angegebene Felder ändern sich. Geht nicht über MCP selbst.", MCP_PROPS)
def a_update_mcp(a):
    _check_keys(a, MCP_PROPS)
    if "redirects" in a and not isinstance(a["redirects"], list):
        raise ApiError(400, _t("{0}: erwartet wird {1}.", "redirects", ARR))
    before = {k: core.load_settings().get(k) for k in SETTING_KEYS}
    err = save(a)
    if err:
        raise ApiError(400, err)
    ch = core.audit.diff(before, {k: core.load_settings().get(k) for k in SETTING_KEYS}, "settings")
    if ch:
        core.audit_add("settings", "geändert", "KI-Programme (MCP)", ch, detail="über API")
    return dict(settings_view(), ok=True)


SETTING_KEYS = ("oauth_enabled", "oauth_require_2fa", "mcp_admin_changes", "oauth_redirects")


@action("list_mcp_connections", "GET", "/mcp/connections", "system.api", "MCP",
        "Per Anmeldung (OAuth) verbundene KI-Programme: Name, Zielrechner, Benutzer, Rolle, zuletzt benutzt.", ro=True)
def a_list_conns(a):
    return {"connections": core.oauth.connections()}


@action("revoke_mcp_connection", "DELETE", "/mcp/connections/{connection_id}", "system.api", "MCP",
        "Verbundenes KI-Programm trennen. Es verliert sofort den Zugriff.", {"connection_id": S(STR, "id aus list_mcp_connections")}, ["connection_id"])
def a_revoke_conn(a):
    c = core.oauth.drop_conn(a["connection_id"], "über API")
    if not c:
        raise ApiError(404, _t("Nicht gefunden."))
    return {"ok": True, "disconnected": a["connection_id"], "name": c["name"]}


@action("get_mcp_limits", "GET", "/mcp/limits", None, "MCP",
        "Liste mit Begründung, was über die REST-API und über MCP nicht geht.", ro=True)
def a_limits(a):
    return {"limits": [{"name": r["name"], "text": r["text"], "api": r["api"], "mcp": r["mcp"], "why": r["why"]} for r in core.mcpserver.limits_view()]}


# ---------------------------------------------------------------- Seite
def register(app, core_module):
    global core
    core = core_module
    core.SECTION_NAMES["mcp_settings"] = "KI-Programme (MCP)"

    @app.route("/settings/mcp", methods=["GET", "POST"])
    def mcp_settings():
        msg = err = typed = None
        if request.method == "POST":
            f = request.form
            typed = f.get("redirects", "")
            err = save({"oauth_enabled": bool(f.get("oauth_enabled")), "oauth_require_2fa": bool(f.get("oauth_require_2fa")),
                        "admin_changes": bool(f.get("admin_changes")), "redirects": typed})
            msg = None if err else _t("Gespeichert.")
        s = settings_view()
        return core.render_template("mcp_settings.html", s=s, msg=msg or session.pop("flash", None), err=err,
                                    redirects=typed if err else "\n".join(s["redirects"]), conns=core.oauth.connections(),
                                    guides=guides(), stand=STAND, limits=core.mcpserver.limits_view())
