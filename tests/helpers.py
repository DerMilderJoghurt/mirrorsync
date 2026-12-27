import base64
import hashlib
import json
import re
import time
import urllib.parse

import app as core
from conftest import BASE

CB = "http://127.0.0.1:5555/callback"
VER = "v" * 64
CHAL = base64.urlsafe_b64encode(hashlib.sha256(VER.encode()).digest()).decode().rstrip("=")
_ip = [0]


def client(user=None, strong=True, age=0):
    """Browser, optionally signed in as user."""
    c = core.app.test_client()
    if user:
        with c.session_transaction(base_url=BASE) as s:
            s.update(user=user, sv=core.store.get(user).get("sv", 1), auth_at=int(time.time()) - age, auth_strong=strong, env_init=1)
    return c


def req(c, method, path, **kw):
    kw.setdefault("base_url", BASE)
    return c.open(path, method=method, **kw)


def register(uris=(CB,), method="none", name="Test client"):
    r = req(client(), "POST", "/oauth/register", json={"redirect_uris": list(uris), "client_name": name, "token_endpoint_auth_method": method})
    return r.get_json() if r.status_code == 201 else r


def params(cid, **kw):
    p = dict(client_id=cid, redirect_uri=CB, response_type="code", code_challenge=CHAL, code_challenge_method="S256", state="st/1 &x", resource=BASE + "/mcp")
    p.update(kw)
    return {k: v for k, v in p.items() if v is not None}


def authorize(c, cid, **kw):
    return req(c, "GET", "/oauth/authorize", query_string=params(cid, **kw))


def approve(c, page, role="admin", decision="allow", **kw):
    html = page.get_data(as_text=True)
    f = {k: re.search(f'name="{k}" value="([^"]+)"', html).group(1) for k in ("pid", "csrf")}
    f.update(decision=decision, name="Test client")
    if role:
        f["role"] = role
    f.update(kw)
    return req(c, "POST", "/oauth/authorize", data=f)


def query(resp):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(resp.headers["Location"]).query))


def get_code(cid, user="admin", role="admin", **kw):
    c = client(user)
    return query(approve(c, authorize(c, cid, **kw), role))["code"]


def token(cid, code, c=None, **kw):
    d = dict(grant_type="authorization_code", client_id=cid, code=code, redirect_uri=CB, code_verifier=VER, resource=BASE + "/mcp")
    d.update(kw)
    return req(c or client(), "POST", "/oauth/token", data={k: v for k, v in d.items() if v is not None})


def refresh(cid, tok, **kw):
    return req(client(), "POST", "/oauth/token", data=dict(grant_type="refresh_token", client_id=cid, refresh_token=tok, **kw))


def connect(user="admin", role="admin"):
    cid = register()["client_id"]
    return cid, token(cid, get_code(cid, user, role)).get_json()


def key(role="admin", name="K"):
    return core.api.create_key(name, role, by="admin", lang="en")[1]


def rpc(tok, method, params=None, headers=None, raw=False):
    h = {"Authorization": f"Bearer {tok}", "Accept-Language": "en"}
    h.update(headers or {})
    r = req(client(), "POST", "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=h)
    return r if raw else r.get_json()


def tool(tok, tool_name, /, **args):
    """Call a tool. Returns (is_error, data or error text)."""
    r = rpc(tok, "tools/call", {"name": tool_name, "arguments": args})
    if "error" in r:
        return True, r["error"]["message"]
    x = r["result"]
    text = x["content"][0]["text"]
    assert "Internal error" not in text and "Interner Fehler" not in text, (tool_name, args)
    return x["isError"], text if x["isError"] else json.loads(text)


def change(tok, function, /, **args):
    """plan_change plus execute_change."""
    bad, p = tool(tok, "plan_change", function=function, arguments=args)
    return (bad, p) if bad else tool(tok, "execute_change", plan_id=p["plan_id"])
