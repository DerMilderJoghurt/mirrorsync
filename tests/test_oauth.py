import base64
import threading
import time

import pytest

import app as core
import oauth
import users
from conftest import BASE
from helpers import CB, approve, authorize, client, connect, get_code, key, params, query, refresh, register, req, rpc, token, tool


def test_discovery_and_401():
    r = rpc("", "tools/list", raw=True)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource/mcp", scope="mcp"'
    assert 'error="invalid_token"' in rpc("msk_00000000_" + "x" * 30, "tools/list", raw=True).headers["WWW-Authenticate"]
    c = client()
    for p in ("", "/mcp"):
        assert req(c, "GET", "/.well-known/oauth-protected-resource" + p).get_json()["resource"] == BASE + "/mcp"
    m = req(c, "GET", "/.well-known/oauth-authorization-server").get_json()
    assert m["issuer"] == BASE and m["code_challenge_methods_supported"] == ["S256"] and m["client_id_metadata_document_supported"]
    for p in ("/.well-known/openid-configuration", "/.well-known/oauth-foo", "/oauth/foo"):
        r = req(c, "GET", p)
        assert r.status_code == 404 and r.is_json
    # the address comes from the settings, never from the Host header
    r = c.get("/.well-known/oauth-protected-resource", base_url="https://evil.example")
    assert r.get_json()["resource"] == BASE + "/mcp"


def test_needs_https(monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "http://sync.example.com")
    assert req(client(), "GET", "/.well-known/oauth-authorization-server").status_code == 404
    assert "resource_metadata" not in rpc("", "tools/list", raw=True).headers["WWW-Authenticate"]


def test_api_key_with_and_without_bearer():
    k = key()
    for h in ({"Authorization": "Bearer " + k}, {"Authorization": "bearer " + k}, {"Authorization": k}, {"X-API-Key": k}):
        assert req(client(), "GET", "/api/v1/status", headers=h).status_code == 200
        assert req(client(), "POST", "/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200
    assert req(client(), "GET", "/api/v1/status", headers={"Authorization": k + "x"}).status_code == 401
    assert req(client(), "GET", "/api/v1/status", headers={"Authorization": "Basic " + k}).status_code == 401


def test_full_login_with_2fa_keeps_the_request():
    cid = register()["client_id"]
    c = client()
    r = authorize(c, cid)
    assert r.status_code == 302 and r.location.startswith("/login?next=")
    req(c, "GET", r.location)
    r = req(c, "POST", "/login", data={"user": "admin", "password": "Admin-Password-1"})
    assert r.location == "/login/2fa"
    r = req(c, "POST", "/login/2fa", data={"code": users.totp_now("JBSWY3DPEHPK3PXP")})
    assert r.location.startswith("/oauth/authorize?r=")
    page = req(c, "GET", r.location)
    assert page.status_code == 200 and "127.0.0.1" in page.get_data(as_text=True)
    q = query(approve(c, page, "viewer"))
    assert q["state"] == "st/1 &x" and q["iss"] == BASE
    t = token(cid, q["code"]).get_json()
    assert t["expires_in"] == 3600
    assert tool(t["access_token"], "status")[1]["key"] == "MCP:Test client"


def test_consent_page_is_protected():
    cid = register()["client_id"]
    c = client("admin")
    page = authorize(c, cid)
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert page.headers["Referrer-Policy"] == "no-referrer" and page.headers["Cache-Control"] == "no-store"
    assert "checked" not in page.get_data(as_text=True)          # no role preselected
    assert approve(c, page, None).status_code == 400             # role missing
    assert approve(c, page, csrf="x").status_code == 400
    assert approve(client("admin"), page).status_code == 400     # other browser
    other = client("admin")
    authorize(other, cid)
    assert req(c, "POST", "/oauth/authorize", headers={"Origin": "https://evil.example"}, data={}).status_code == 400
    assert query(approve(c, page, decision="deny")) == {"error": "access_denied", "state": "st/1 &x", "iss": BASE}
    assert approve(c, page).status_code == 400                   # already answered


def test_who_may_consent():
    cid = register()["client_id"]
    assert authorize(client("bert"), cid).status_code == 403                    # may not create API keys
    assert "/login" in authorize(client("admin", age=3600), cid).location       # old session
    assert authorize(client("admin", strong=False), cid).status_code == 403     # no second factor
    st = core.load_settings()
    st["oauth_require_2fa"] = False
    core.save_settings(st)
    assert authorize(client("admin", strong=False), cid).status_code == 200


@pytest.mark.parametrize("uri", [
    "https://evil.example/cb", "http://127.0.0.1:5555/other", "https://claude.ai@evil.example/cb", "javascript:alert(1)",
    "http://127.0.0.1:5555/callback#x", "http://127.0.0.1:5555/x/../callback", "http://127.0.0.1:5555/%2e%2e/callback",
    "http://127.0.0.1:5555\\@evil.example/callback", "http://localhost/callback", "//evil.example", "", None])
def test_foreign_redirect_stays_here(uri):
    r = authorize(client("admin"), register()["client_id"], redirect_uri=uri)
    assert r.status_code == 400 and "Location" not in r.headers


def test_redirect_allow_list():
    ok = ["https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback", "https://chatgpt.com/connector/oauth/abc_1",
          "https://chatgpt.com/connector_platform_oauth_redirect", "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-1",
          "http://localhost:1/x", "http://[::1]:9/cb"]
    bad = ["https://claude.ai/other", "https://claude.ai:8443/api/mcp/auth_callback", "http://claude.ai/api/mcp/auth_callback",
           "https://claude.ai.evil.example/api/mcp/auth_callback", "https://chatgpt.com/connector/oauth/a/b", "https://chatgpt.com/connector/oauth/",
           "https://oauth-redirect.googleusercontent.com/r/other", "https://claude.ai/api/mcp/auth_callback?x=1", "http://192.168.1.5/cb"]
    with core.app.test_request_context():
        assert all(oauth.redirect_allowed(u)[0] for u in ok)
        assert not any(oauth.redirect_allowed(u)[0] for u in bad)
        assert oauth.clean_entries("https://a.example/cb\nhttps://b.example/x/*")[1] is None
        for e in ("http://a.example/cb", "https://*.example/cb", "https://a.example/*", "https://a@b.example/x", "x"):
            assert oauth.clean_entries(e)[1]


def test_loopback_port_does_not_matter():
    cid = register()["client_id"]
    uri = "http://127.0.0.1:61000/callback"
    code = get_code(cid, redirect_uri=uri)
    assert token(cid, code, redirect_uri=CB).status_code == 400
    assert token(cid, get_code(cid, redirect_uri=uri), redirect_uri=uri).status_code == 200


@pytest.mark.parametrize("kw,err", [
    ({"code_challenge": None}, "invalid_request"), ({"code_challenge_method": "plain"}, "invalid_request"), ({"code_challenge": "short"}, "invalid_request"),
    ({"resource": "https://other.example/mcp"}, "invalid_target"), ({"response_type": "token"}, "unsupported_response_type")])
def test_bad_requests_go_back_with_error(kw, err):
    q = query(authorize(client("admin"), register()["client_id"], **kw))
    assert q["error"] == err and q["iss"] == BASE and "code" not in q


def test_code_rules():
    cid = register()["client_id"]
    code = get_code(cid)
    assert token(cid, code, code_verifier="w" * 64).status_code == 400
    assert token(cid, code).status_code == 400                       # used up by the failed attempt
    t = token(cid, code2 := get_code(cid)).get_json()
    assert token(cid, code2).get_json()["error"] == "invalid_grant"   # twice: the connection ends
    assert rpc(t["access_token"], "ping", raw=True).status_code == 401
    other = register()["client_id"]
    assert token(other, get_code(cid)).status_code == 400
    old = get_code(cid)
    for x in oauth._codes.values():
        x["exp"] = time.time() - 1
    assert token(cid, old).status_code == 400


def test_code_in_parallel_gives_nothing():
    cid = register()["client_id"]
    code, res = get_code(cid), []
    ts = [threading.Thread(target=lambda: res.append(token(cid, code))) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    good = [r.get_json()["access_token"] for r in res if r.status_code == 200]
    assert len(good) <= 1 and all(rpc(t, "ping", raw=True).status_code == 401 for t in good)
    assert not core.DB.get_map("oauth_conn")


def test_refresh_rotation(monkeypatch):
    cid, t = connect()
    assert refresh(register()["client_id"], t["refresh_token"]).status_code == 400   # other client
    new = refresh(cid, t["refresh_token"]).get_json()
    assert new["refresh_token"] != t["refresh_token"] and tool(new["access_token"], "status")[0] is False
    assert refresh(cid, t["refresh_token"]).status_code == 200                       # answer got lost: 60 s grace
    now = time.time()
    monkeypatch.setattr(oauth.time, "time", lambda: now + 120)
    assert refresh(cid, t["refresh_token"]).status_code == 400                       # reused later: connection ends
    assert rpc(new["access_token"], "ping", raw=True).status_code == 401
    assert refresh(cid, new["refresh_token"]).status_code == 400


def test_tokens_are_not_interchangeable():
    cid, t = connect()
    assert rpc(t["refresh_token"], "ping", raw=True).status_code == 401
    assert refresh(cid, t["access_token"]).status_code == 400
    h = {"Authorization": "Bearer " + t["access_token"]}
    for p in ("/api/v1/jobs", "/api/v1/status", "/metrics", "/health/jobs"):
        assert req(client(), "GET", p, headers=h).status_code == 401
    assert "access_token" not in str(core.DB.get_map("oauth_token")) and t["access_token"] not in str(core.DB.get_map("oauth_token"))


def test_only_invented_tokens_count_as_attack():
    cid, t = connect()
    req(client(), "POST", "/oauth/revoke", data={"token": t["refresh_token"]})
    core._failed.clear()
    assert rpc(t["access_token"], "ping", raw=True).status_code == 401
    assert refresh(cid, t["refresh_token"]).status_code == 400
    assert not core._failed
    fake = t["access_token"][:-4] + ("AAAA" if t["access_token"][-4:] != "AAAA" else "BBBB")
    assert rpc(fake, "ping", raw=True).status_code == 401
    assert core._failed


def test_connection_follows_the_user():
    _, t = connect()
    assert tool(t["access_token"], "plan_change", function="delete_job", arguments={"job_id": "aaaa0001"})[0] is False
    core.store.update("admin", role="viewer")                         # downgraded: rights shrink at once
    assert tool(t["access_token"], "plan_change", function="delete_job", arguments={"job_id": "aaaa0001"})[0] is True
    core.store.update("admin", role="admin", hash=users.hash_password("New-Password-1"))
    assert rpc(t["access_token"], "ping", raw=True).status_code == 401
    assert not core.DB.get_map("oauth_conn")
    _, t = connect()
    core.store.update("admin", disabled=True)
    assert rpc(t["access_token"], "ping", raw=True).status_code == 401


def test_role_limits_the_connection():
    _, t = connect(role="viewer")
    names = {x["name"] for x in rpc(t["access_token"], "tools/list")["result"]["tools"]}
    assert "list_jobs" in names
    assert tool(t["access_token"], "plan_change", function="delete_job", arguments={"job_id": "aaaa0001"})[0] is True


def test_idle_connection_ends(monkeypatch):
    _, t = connect()
    cid = next(iter(core.DB.get_map("oauth_conn")))
    core.DB.put("oauth_conn", cid, dict(core.DB.get("oauth_conn", cid), seen=int(time.time()) - 31 * 86400))
    assert rpc(t["access_token"], "ping", raw=True).status_code == 401


def test_client_secret():
    c = register(method="client_secret_basic")
    cid, sec = c["client_id"], c["client_secret"]
    assert sec not in str(core.DB.get_map("oauth_client"))
    assert token(cid, get_code(cid)).status_code == 401
    assert token(cid, get_code(cid), client_secret="wrong").status_code == 401
    basic = {"Authorization": "Basic " + base64.b64encode(f"{cid}:{sec}".encode()).decode()}
    r = req(client(), "POST", "/oauth/token", headers=basic, data=dict(grant_type="authorization_code", code=get_code(cid), redirect_uri=CB, code_verifier="v" * 64))
    assert r.status_code == 200
    assert token(cid, get_code(cid), client_secret=sec).status_code == 200


def test_registration_limits():
    assert register(uris=[CB] * 11).status_code == 400
    assert register(uris=["cursor://x/cb"]).status_code == 400
    assert register(uris=[CB, "cursor://x/cb"])["redirect_uris"] == [CB]
    assert register(name="A\u202eB\n\u200b" + "x" * 200)["client_name"].startswith("AB")
    assert req(client(), "POST", "/oauth/register", data="[]", content_type="application/json").status_code == 400
    oauth._hits.clear()
    codes = [req(client(), "POST", "/oauth/register", json={}).status_code for _ in range(45)]
    assert 429 in codes


def test_client_metadata_document(monkeypatch):
    calls = []

    class Resp:
        status_code = 200
        body = b'{"client_id":"https://claude.ai/oauth/x","client_name":"Claude <b>","redirect_uris":["http://127.0.0.1/callback"],"token_endpoint_auth_method":"none"}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_content(self, n):
            yield self.body

    def get(url, **kw):
        assert kw["allow_redirects"] is False
        calls.append(url)
        return Resp()
    monkeypatch.setattr(oauth.requests, "get", get)
    page = authorize(client("admin"), "https://claude.ai/oauth/x")
    assert page.status_code == 200 and "Claude &lt;b&gt;" in page.get_data(as_text=True)
    authorize(client("admin"), "https://claude.ai/oauth/x")
    assert len(calls) == 1
    assert authorize(client("admin"), "https://claude.ai/oauth/other").status_code == 400     # client_id mismatch
    for bad in ("https://evil.example/c", "https://192.168.1.1/c", "https://claude.ai:444/c", "https://claude.ai/", "https://claude.ai/c?x=1"):
        assert authorize(client("admin"), bad).status_code == 400
    assert len(calls) == 2


def test_switched_off_keeps_connections():
    cid, t = connect()
    st = core.load_settings()
    st["oauth_enabled"] = False
    core.save_settings(st)
    assert authorize(client("admin"), cid).status_code == 404
    assert req(client(), "POST", "/oauth/register", json={"redirect_uris": [CB]}).status_code == 404
    assert refresh(cid, t["refresh_token"]).status_code == 200
    core.DB.put_map("oauth_conn", {})
    assert req(client(), "GET", "/.well-known/oauth-authorization-server").status_code == 404


def test_disconnect_pages():
    _, t = connect()
    cid = next(iter(core.DB.get_map("oauth_conn")))
    req(client("bert"), "POST", f"/account/apps/{cid}/revoke")
    assert core.DB.get_map("oauth_conn")                             # not his
    assert req(client("bert"), "POST", f"/settings/mcp/conn/{cid}/revoke").status_code == 403
    assert "Test client" in req(client("admin"), "GET", "/account").get_data(as_text=True)
    assert "Test client" in req(client("admin"), "GET", "/settings/mcp").get_data(as_text=True)
    req(client("admin"), "POST", f"/account/apps/{cid}/revoke")
    assert rpc(t["access_token"], "ping", raw=True).status_code == 401
    assert not core.DB.get_map("oauth_token")


def test_not_in_export():
    connect()
    assert not any(k.startswith("oauth") for k in core.DB.dump())


def test_open_redirect_is_closed():
    cid = register()["client_id"]
    p = params(cid, redirect_uri="https://evil.example/cb", response_type="token", state="x")
    r = req(client("admin"), "GET", "/oauth/authorize", query_string=p)
    assert "Location" not in r.headers
