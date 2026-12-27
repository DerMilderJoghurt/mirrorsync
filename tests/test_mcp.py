import json
import re

import pytest

import api
import app as core
import mcpserver as mcp
from conftest import BASE, ROOT
from helpers import change, client, key, req, rpc, tool


def functions():
    return {t[0]: t for t in api.TOOLS}


def test_few_tools_and_only_with_permission():
    names = {t["name"] for t in rpc(key(), "tools/list")["result"]["tools"]}
    assert names == {"find_functions", "describe_function", "read", "plan_change", "execute_change", *mcp.FREQUENT}
    core.role_store.save(dict(core.role_store.load(), none={"name": "None", "perms": [], "jobs": "all", "remotes": "all"}))
    names = {t["name"] for t in rpc(key("none", "N"), "tools/list")["result"]["tools"]}
    assert "list_jobs" not in names and "find_functions" in names


def test_every_function_is_offered_or_explained():
    f = functions()
    assert not (set(mcp.BLOCKED) | set(mcp.ADMIN)) - set(f), "blocked functions that no longer exist"
    k = key()
    allf = {x["name"] for x in tool(k, "find_functions")[1]["functions"]}
    shown = {r["name"] for r in mcp_limits()}
    missing = [n for n in f if n not in allf and n not in shown]
    assert not missing, f"neither offered over MCP nor explained in mcpserver.BLOCKED/ADMIN: {missing}"
    assert all(r["why"] for r in mcp_limits())


def mcp_limits():
    with core.app.test_request_context():
        return mcp.limits_view()


def test_every_writing_page_has_an_api_function_or_a_reason():
    """New page that changes something? Add an API function and name it in WEB, or explain it in mcpserver.GUI_ENDPOINTS."""
    import os
    import re as _re
    src = "".join(open(os.path.join(os.path.dirname(core.__file__), n), encoding="utf-8").read() for n in ("apigui.py", "apiplus.py", "mcppage.py"))
    ad, covered = core.app.url_map.bind("x"), set()
    for p in set(_re.findall(r'(?:gui|_call)\(\s*(?:"(?:POST|GET)"|[\w.]+)\s*,\s*f?"([^"]+)"', src)):
        q = _re.sub(r"\{[^}]*\}", "abc", p).split("?")[0]
        for m in ("POST", "GET"):
            try:
                covered.add(ad.match(q, method=m)[0])
            except Exception:
                pass
    f = functions()
    assert not {t for ts in WEB.values() for t in ts} - set(f)
    open_ = [r.endpoint for r in core.app.url_map.iter_rules() if r.methods & {"POST", "PUT", "PATCH", "DELETE"}
             and not str(r).startswith(("/api/", "/mcp", "/oauth/<", "/oauth/token", "/oauth/register", "/oauth/revoke"))
             and r.endpoint not in covered and r.endpoint not in WEB and r.endpoint not in mcp.GUI_ENDPOINTS]
    assert not open_, open_
    assert all(0 <= i < len(mcp.GUI_ONLY) for i in mcp.GUI_ENDPOINTS.values())


# Pages whose API function does not call the page itself. "public" pages are links that check a token of their own.
WEB = {
    "language_settings": ["set_language"], "language_upload": ["upload_language"], "language_delete": ["delete_language"],
    "app_connect": ["get_app_connect"], "account_app_revoke": ["revoke_mcp_connection"], "mcp_conn_revoke": ["revoke_mcp_connection"],
    "mcp_settings": ["update_mcp_settings"], "account_sidebar": ["update_user"], "bell_delete": ["delete_bell_items"], "bell_read": ["mark_bell_read"],
    "changelog_seen": ["get_changelog"], "emergency_download": ["get_emergency_sheet"], "cleanup_apply": ["delete_cleanup_items"],
    "cleanup_logs": ["purge_old_run_logs"], "cleanup_scan": ["scan_cleanup"], "index_rebuild": ["rebuild_file_index"],
    "index_settings": ["update_file_index_settings"], "share_create_upload": ["create_upload_link"], "treemap_scan": ["scan_folder_sizes"],
    "edit_job": ["create_job", "update_job"], "cond_cancel": ["cancel_start_condition"], "cond_force": ["force_start_condition"],
    "delete_job": ["delete_job"], "fav_toggle": ["set_favorite"], "heal_reset": ["reset_selfheal"], "live_pause": ["pause_live_run"],
    "live_when_done": ["set_when_done"], "job_pause": ["pause_job", "resume_job"], "job_preview": ["preview_job"], "job_preview_page": ["preview_job"],
    "resync_job": ["resync_job"], "run_job": ["run_job"], "template_save": ["save_job_template"], "snapshot_restore": ["restore_snapshot"],
    "stop": ["stop_job"], "job_storage": ["measure_storage"], "jobgroup_delete": ["delete_job_group"], "jobgroup_run": ["run_job_group"],
    "jobgroup_save": ["create_job_group", "update_job_group"], "jobgroup_stop": ["stop_job_group"], "engine_check": ["check_job_engine"],
    "filter_test": ["test_filters"], "rules_test": ["test_notify_rules"], "queue_move": ["move_in_queue"], "remote_maint": ["set_remote_maintenance"],
    "health_probe": ["probe_remote_health"], "logs_settings": ["update_log_settings", "purge_logs"], "monitoring_settings": ["update_monitoring"],
    "network_settings": ["set_bandwidth"], "restart_settings": ["update_restart_settings"], "security_settings": ["update_security_settings"],
    "statuspage_settings": ["update_status_page"], "statuspage_token": ["renew_status_page_link"], "summary_send": ["send_summary"],
    "tags_settings": ["update_tag_colors"], "webhooks_settings": ["create_webhook", "update_webhook", "delete_webhook"],
    "system_images_prune": ["prune_images"], "system_restart": ["restart_container"], "template_delete": ["delete_job_template"],
    "update_apply": ["self_update"], "welcome_page": ["create_remote", "create_job"],
    "bot_discord": [], "hook_call": [], "share_download": [], "share_upload": [],
}


def test_find_and_describe():
    k = key()
    for q, want in (("bandwidth", "set_bandwidth"), ("Papierkorb wiederherstellen", "restore_versions"), ("create storage location", "create_remote"),
                    ("start job", "run_job"), ("Aufgabe pausieren", "pause_job")):
        assert want in [x["name"] for x in tool(k, "find_functions", query=q)[1]["functions"]], q
    assert "blocked" in next(x for x in tool(k, "find_functions", query="create_api_key")[1]["functions"] if x["name"] == "create_api_key")
    assert tool(k, "describe_function", name="run_job")[1]["use"] == "plan_change"
    assert tool(k, "describe_function", name="create_api_key")[0]
    assert "with_key" not in tool(k, "describe_function", name="get_app_connect")[1]["arguments"]["properties"]


def test_all_reading_functions_answer():
    """Every reading function without required arguments works through read and never leaks a stored secret."""
    k = key()
    core.save_settings(dict(core.load_settings(), smtp_pass="SMTPSECRET", telegram_token="TGSECRETTOKEN", apprise_urls="ntfy://u:APPSECRET@h/x", mqtt_password="MQTTSECRET"))
    for n, t in functions().items():
        if mcp._is_read(t) and not t[3]["required"] and not mcp.BLOCKED.get(n) and n not in ("check_update", "probe_remote_health"):
            bad, d = tool(k, "read", function=n)
            text = json.dumps(d)
            assert not bad or "HTTP" not in text, (n, d)
            for s in ("SMTPSECRET", "TGSECRETTOKEN", "APPSECRET", "MQTTSECRET", "RCLONESECRET", "TELEGRAMSECRET", core.app.secret_key, "JBSWY3DP"):
                assert s not in text, (n, s)
    for n in ("get_job", "get_remote", "get_user"):
        a = {"job_id": "aaaa0001"} if n == "get_job" else {"name": "NAS" if n == "get_remote" else "admin"}
        bad, d = tool(k, "read", function=n, arguments=a)
        assert not bad and not re.search("RCLONESECRET|TELEGRAMSECRET|JBSWY3DP|pbkdf2|scrypt", json.dumps(d))


def test_read_refuses_changes_and_paging():
    k = key()
    assert tool(k, "read", function="delete_job", arguments={"job_id": "aaaa0001"})[0]
    assert "aaaa0001" in core.load_jobs()
    d = tool(k, "list_jobs", limit=1)[1]
    assert d["page"] == {"offset": 0, "count": 1, "total": 2, "next_offset": 1}
    assert tool(k, "list_jobs", limit=1, offset=1)[1]["page"]["next_offset"] is None
    assert set(tool(k, "list_jobs", fields=["id"])[1]["items"][0]) == {"id"}
    assert tool(k, "read", function="list_jobs", arguments='{"x":1}')[0]
    assert tool(k, "read", function="list_jobs", arguments={"_mcp": False})[0]


def test_plan_shows_before_and_after_and_changes_nothing():
    k = key()
    bad, p = tool(k, "plan_change", function="update_job", arguments={"job_id": "aaaa0001", "fields": {"name": "Pictures", "note": "x"}})
    assert not bad and p["names"] == {"aaaa0001": "Photos"}
    assert {"field": "name", "before": "Photos", "after": "Pictures"} in p["changes"]
    assert core.load_jobs()["aaaa0001"]["name"] == "Photos"
    assert not tool(k, "execute_change", plan_id=p["plan_id"])[0]
    assert core.load_jobs()["aaaa0001"]["name"] == "Pictures"
    assert tool(k, "execute_change", plan_id=p["plan_id"])[0]          # once only


def test_plan_masks_secrets():
    k = key()
    _, p = tool(k, "plan_change", function="create_remote", arguments={"name": "X", "type": "sftp", "options": {"host": "h", "pass": "PLAINPW"}})
    assert "PLAINPW" not in json.dumps(p) and "•••" in json.dumps(p, ensure_ascii=False)
    _, p = tool(k, "plan_change", function="update_job", arguments={"job_id": "aaaa0001", "fields": {"notify_telegram_token": "PLAINPW"}})
    assert "PLAINPW" not in json.dumps(p) and "TELEGRAMSECRET" not in json.dumps(p)


def test_plan_belongs_to_one_access_and_expires(monkeypatch):
    k, other = key(), key(name="Other")
    pid = tool(k, "plan_change", function="delete_job", arguments={"job_id": "aaaa0002"})[1]["plan_id"]
    assert tool(other, "execute_change", plan_id=pid)[0]
    assert tool(k, "execute_change", plan_id=pid, job_id="aaaa0001")[0]           # never other arguments
    mcp._plans[pid]["at"] -= 1801
    assert tool(k, "execute_change", plan_id=pid)[0]
    assert "aaaa0002" in core.load_jobs()


def test_changed_state_needs_a_new_plan():
    k = key()
    pid = tool(k, "plan_change", function="update_job", arguments={"job_id": "aaaa0001", "fields": {"name": "A"}})[1]["plan_id"]
    core.update_job("aaaa0001", name="Changed")
    bad, text = tool(k, "execute_change", plan_id=pid)
    assert bad and "plan_change" in text
    pid = tool(k, "plan_change", function="delete_job", arguments={"job_id": "aaaa0001"})[1]["plan_id"]
    core.update_job("aaaa0001", dest="NAS:/elsewhere")
    assert tool(k, "execute_change", plan_id=pid)[0]
    core.update_job("aaaa0001", last_run="2026-01-01 00:00")
    assert not change(k, "delete_job", job_id="aaaa0001")[0]


def test_permission_is_checked_again():
    k = key()
    pid = tool(k, "plan_change", function="delete_job", arguments={"job_id": "aaaa0001"})[1]["plan_id"]
    kid = next(iter(core.DB.get_map("apikey")))
    core.DB.put("apikey", kid, dict(core.DB.get("apikey", kid), role="viewer"))
    assert tool(k, "execute_change", plan_id=pid)[0]
    assert "aaaa0001" in core.load_jobs()


def test_at_most_50_open_plans():
    k = key()
    api._rate.clear()
    for _ in range(50):
        assert not tool(k, "plan_change", function="pause_job", arguments={"job_id": "aaaa0001"})[0]
    assert tool(k, "plan_change", function="pause_job", arguments={"job_id": "aaaa0001"})[0]


@pytest.mark.parametrize("name", sorted(mcp.BLOCKED) + sorted(mcp.ADMIN))
def test_blocked_functions(name):
    k = key()
    for t in ("read", "plan_change"):
        bad, text = tool(k, t, function=name, arguments={})
        assert bad and "blocked over mcp" in text.lower(), text
    assert "error" in rpc(k, "tools/call", {"name": name, "arguments": {}})          # old direct calls are gone


def test_switch_for_users_and_security():
    core.save_settings(dict(core.load_settings(), mcp_admin_changes=True))
    k = key()
    assert not change(k, "create_group", name="Team")[0]
    assert tool(k, "plan_change", function="create_api_key", arguments={"name": "x", "role": "admin"})[0]     # stays blocked
    assert tool(k, "plan_change", function="update_mcp_settings", arguments={})[0]


def test_ways_around_the_block():
    k = key()
    assert tool(k, "plan_change", function="get_app_connect", arguments={"with_key": True})[0]
    assert tool(k, "plan_change", function="get_app_connect", arguments={"with_key": "true"})[0]
    assert not core.DB.get_map("apikey").keys() - {next(iter(core.DB.get_map("apikey")))}
    # own commands on the server need the switch
    for f in ({"script_pre": "id"}, {"snapshot_cmd": "id"}, {"end_cmd": "id"}, {"wol_sleep_cmd": "id"}):
        assert tool(k, "plan_change", function="update_job", arguments={"job_id": "aaaa0001", "fields": f})[0], f
    assert change(k, "update_job", job_id="aaaa0001", fields={"extra_flags": "--password-command=id"})[0]
    # the folder with the stored secrets
    conf = core.CONFIG_DIR
    for p in (conf, conf + "/mirrorsync.db", ROOT, "/", conf + "/../config", "Disk:" + conf, "Disk:" + conf[1:]):
        assert tool(k, "browse", path=p)[0], p
        assert tool(k, "read", function="preview_paths", arguments={"source": p, "dest": "NAS:x"})[0], p
        assert tool(k, "plan_change", function="create_job", arguments={"fields": {"name": "x", "source": p, "dest": "NAS:x"}})[0], p
        assert tool(k, "plan_change", function="create_remote", arguments={"name": "y", "type": "alias", "options": {"remote": p}})[0], p


def test_other_environments_have_the_same_blocks(monkeypatch):
    core.DB.put_map("env", {})
    calls = []
    monkeypatch.setattr(core.envs, "get", lambda e: {"name": "Env", "url": "https://x", "id": e})
    monkeypatch.setattr(core.envs, "api_call", lambda eid, m, p, b=None, by="": (calls.append((m, p)), (200, {"ok": True}))[1])
    k = key()
    call = lambda t, m, p, **b: tool(k, t, function="call_environment", arguments=dict({"env_id": "e1", "method": m, "path": p}, **({"body": b} if b else {})))
    assert not call("read", "GET", "/jobs")[0]
    for m, p in (("POST", "/api-keys"), ("PATCH", "/api-keys/x"), ("GET", "/backup/files/x"), ("POST", "/users"), ("PATCH", "/mcp/settings"),
                 ("POST", "/api/v1/api-keys"), ("POST", "/webhooks"), ("POST", "/environments/x/call"), ("GET", "/mcp/settings")):
        for t in ("read", "plan_change"):
            assert call(t, m, p)[0], (t, m, p)
    for p in ("/jobs/../api-keys", "//api-keys", "/%61pi-keys", "/unknown"):
        assert call("plan_change", "POST", p)[0]
    assert call("read", "DELETE", "/jobs/x")[0]
    assert call("plan_change", "POST", "/app-connect", with_key=True)[0]
    assert call("plan_change", "PATCH", "/jobs/x", script_pre="id")[0]
    assert calls == [("GET", "/jobs")]


def modern(tok, method, params=None, caps=None, headers=None, ver="2026-07-28"):
    p = dict(params or {}, _meta={mcp.PV: ver, mcp.CC: caps or {}})
    h = {"MCP-Protocol-Version": ver, "Mcp-Method": method}
    if method == "tools/call":
        h["Mcp-Name"] = p.get("name")
    h.update(headers or {})
    return rpc(tok, method, p, {a: b for a, b in h.items() if b is not None}, raw=True)


def test_protocol_versions():
    k = key()
    for v in mcp.LEGACY:
        assert rpc(k, "initialize", {"protocolVersion": v})["result"]["protocolVersion"] == v
    assert rpc(k, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == mcp.LEGACY[0]
    d = modern(k, "server/discover").get_json()["result"]
    assert d["supportedVersions"][0] == "2026-07-28" and d["resultType"] == "complete" and d["cacheScope"] == "private"
    r = modern(k, "tools/list", ver="2099-01-01")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == -32022
    for h in ({"Mcp-Method": "ping"}, {"Mcp-Method": None}, {"MCP-Protocol-Version": None}):
        r = modern(k, "tools/list", headers=h)
        assert r.status_code == 400 and r.get_json()["error"]["code"] == -32020
    assert modern(k, "tools/call", {"name": "status"}, headers={"Mcp-Name": "x"}).status_code == 400
    assert modern(k, "nope/x").status_code == 404
    assert req(client(), "POST", "/mcp", headers={"Authorization": k, "Origin": "https://evil.example"}, json={}).status_code == 403
    assert req(client(), "GET", "/mcp", headers={"Authorization": k}).status_code == 405
    for junk in ("", "[]", "1", '"x"', "{}", '{"jsonrpc":"2.0","id":{},"method":"ping"}', '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[]}'):
        r = req(client(), "POST", "/mcp", headers={"Authorization": k}, data=junk, content_type="application/json")
        assert r.status_code < 500, junk


def test_server_asks_for_the_yes_itself():
    k, caps = key(), {"elicitation": {}}
    plan = lambda: tool(k, "plan_change", function="delete_job", arguments={"job_id": "aaaa0002"})[1]["plan_id"]
    pid = plan()
    ask = modern(k, "tools/call", {"name": "execute_change", "arguments": {"plan_id": pid}}, caps).get_json()["result"]
    assert ask["resultType"] == "input_required" and "Music" in ask["inputRequests"]["confirm"]["params"]["message"]
    assert "aaaa0002" in core.load_jobs()

    def answer(pid, state, **ans):
        return modern(k, "tools/call", {"name": "execute_change", "arguments": {"plan_id": pid}, "requestState": state,
                                        "inputResponses": {"confirm": ans}}, caps).get_json()["result"]
    assert answer(pid, "forged", action="accept", content={"ok": True})["resultType"] == "input_required"
    assert answer(pid, ask["requestState"], action="accept", content={"ok": False})["isError"]
    assert answer(pid, ask["requestState"], action="accept", content={"ok": True})["isError"]      # declined plans are gone
    pid2 = plan()
    st = modern(k, "tools/call", {"name": "execute_change", "arguments": {"plan_id": pid2}}, caps).get_json()["result"]["requestState"]
    assert not answer(pid2, st, action="accept", content={"ok": True})["isError"]
    assert "aaaa0002" not in core.load_jobs()


def test_rest_api_still_does_everything():
    h = {"Authorization": "Bearer " + key()}
    r = req(client(), "PATCH", "/api/v1/mcp/settings", headers=h, json={"admin_changes": True, "redirects": ["https://a.example/cb"]})
    assert r.status_code == 200 and r.get_json()["admin_changes"] is True
    assert req(client(), "PATCH", "/api/v1/mcp/settings", headers=h, json={"redirects": ["http://a.example/cb"]}).status_code == 400
    assert req(client(), "GET", "/api/v1/mcp/connections", headers=h).get_json() == {"connections": []}
    assert req(client(), "GET", "/api/v1/mcp/limits", headers=h).get_json()["limits"]
    assert req(client(), "POST", "/api/v1/groups", headers=h, json={"name": "G"}).status_code == 201


def test_pages_render():
    c = client("admin")
    for p in ("/settings/mcp", "/settings/api", "/help", "/account", "/", "/settings/security"):
        assert req(c, "GET", p).status_code == 200, p
    assert BASE + "/mcp" in req(c, "GET", "/settings/mcp").get_data(as_text=True)
    r = req(c, "POST", "/settings/mcp", data={"redirects": "ftp://x"})
    assert r.status_code == 200 and core.load_settings().get("oauth_enabled", True)
    req(c, "POST", "/settings/mcp", data={"redirects": "", "oauth_enabled": "on"})
    assert core.load_settings()["oauth_require_2fa"] is False


def test_raw_view_hides_keys_rclone_does_not_call_a_password():
    path = core.RCLONE_CONF
    old = open(path, encoding="utf-8").read()
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("[S3]\ntype = s3\naccess_key_id = AKIAEXAMPLE\nsecret_access_key = S3SECRET\nregion = eu\n")
        raw = core.remote_raw_view("S3")
        assert "S3SECRET" not in raw and "AKIAEXAMPLE" not in raw and "region = eu" in raw
    finally:
        with open(path, "w", encoding="utf-8") as f:
            f.write(old)
