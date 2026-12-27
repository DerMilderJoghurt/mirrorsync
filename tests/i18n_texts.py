"""Collects every text of the interface that needs a translation, for test_i18n.py.

Sources: templates (i18n.extract_templates), t("…") calls and messages in the Python code, names and descriptions of API
and MCP functions, permissions, settings navigation, help and audit labels. NEUTRAL lists texts that are the same in
every language (names of products, code, examples)."""
import ast
import functools
import glob
import os
import re

import app as core

APP = os.path.dirname(os.path.abspath(core.__file__))
CALLS = {"t", "_t", "translate", "_"}
VARS = {"err", "msg", "error", "text", "warn", "hint"}       # err = "…" is shown to the user
KEYS = {"error", "message", "err", "msg", "hint", "desc", "noun", "reason"}
SKIP_FILES = {"i18n.py", "templates.py"} | {os.path.basename(p) for p in glob.glob(APP + "/templates*.py")}

NEUTRAL = re.compile(r"""^(?:
    MirrorSync(?:\ API)?(?:\ v?\{\{.*)?|·\ MirrorSync|Segoe\ UI|Escape|Enter|Arrow\w+|Content-Type|Accept|DOMContentLoaded|serviceWorker|X-Requested-With
    |Linux|macOS\ Finder|Windows-Explorer|Terminal|SFTP/FTP|rclone|restic|rsync\ ·|🗄\ restic\ ·|curl|ZFS|Btrfs|URL|POST|PUT|LAN|DEBUG|FreeFileSync|Health|Prometheus|Index
    |Discord|Gotify|Slack\ /\ Mattermost|Home\ Assistant\ /\ n8n|Application\ ID|Public\ Key|Access\ Key\ ID|Secret\ Access\ Key|Endpoint|Language|ok|ms|MB/s
    |basic|filter|behave|protect|notify|adv|pvView|copyMove|Files|viewBox|label\ input|main\ table|tbody\ tr|defaultValue|NotAllowedError|InvalidStateError|hint\ (?:ok|fehler)|msg\ (?:err|info)|btn\ sm
    |(?:tres|input\[|\#).*|[a-z]+[A-Z]\w*|--.*|https?://\S*|[\w.-]+@[\w.-]+|smtp\.example\.de|server(?:-b)?:backup/\S+|XXXX.*|DE,\ AT,\ CH|dmy.*
    )$""", re.X)
NEUTRAL_VISIBLE = {"KB", "MB", "GB", "ms", "ok", "(SSH)", "/job/ id /state", "/job/ id /set", "/job/ id /pause/set", "/group/ id /set", "· KB", "· / ok", "· ms", "ms ·", "→ (restic)", "✗", "Bearer", "/status", "/state", "/job/ /state",
                   "/update/state", "/job/ /set", "/job/ /pause/set", "/group/ /set", "/update/set", "/system/set", "↓ JSON", "Cron", "⚡ Live",
                   "nl", "Nederlands", "2FA", "Token", "Windows", "API", "↓ mirrorsync.yaml", "↓ mirrorsync_intent_script.yaml"}
EXAMPLES = ("rclone authorize", '{"access_token"', '{"ok": true', "curl -X POST", "rest_command:", "0 2 * * *", "\\\\NAS", "type: iframe")


def _visible(s):
    """What a reader sees of a text: without tags, expressions and code."""
    s = re.sub(r"\{\{.*?\}\}|\{%.*?%\}|\{\{.*$|<code>.*?</code>|<pre>.*?</pre>", " ", s, flags=re.S)
    s = re.sub(r"<[^<>]*>|^[^<>]*>|<[^<>]*$", " ", s)
    s = re.sub(r"&#?\w+;|\{\w*\}", " ", s)
    return s.strip()


def needed(s):
    s = s.strip()
    return bool(re.search(r"[A-Za-zÄÖÜäöüß]{2,}", _visible(s))) and not (
        NEUTRAL.match(s) or " ".join(_visible(s).split()) in NEUTRAL_VISIBLE or s.startswith(EXAMPLES))


def _str(n):
    return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None


def _strings(n):
    """Constants that an expression can evaluate to: "a", "a" if x else "b", ("a", "b")."""
    if _str(n) is not None:
        return [_str(n)]
    if isinstance(n, ast.IfExp):
        return _strings(n.body) + _strings(n.orelse)
    if isinstance(n, ast.Tuple):
        return [s for x in n.elts for s in _strings(x)]
    return []


def from_code():
    out = {}
    for p in sorted(glob.glob(APP + "/*.py")):
        name = os.path.basename(p)
        if name in SKIP_FILES:
            continue
        with open(p, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for n in ast.walk(tree):
            found, plain = [], True
            if isinstance(n, ast.Call):
                fn = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                if fn in CALLS and n.args:
                    found, plain = _strings(n.args[0]), False
                elif fn == "ApiError" and len(n.args) > 1:
                    found = _strings(n.args[1])
                elif fn == "LangError" and n.args:
                    found = _strings(n.args[0])
                elif fn == "audit_add":
                    found = [s for a in n.args[1:3] for s in _strings(a)]
                found = found + [s for kw in n.keywords if kw.arg in KEYS for s in _strings(kw.value)]
            elif isinstance(n, ast.Return) and n.value is not None:
                found = [s for s in _strings(n.value) if s.endswith((".", "!", "?"))]
            elif isinstance(n, ast.Assign) and any(getattr(x, "id", "") in VARS for x in n.targets):
                found = _strings(n.value)
            elif isinstance(n, ast.Dict):
                found = [s for k, v in zip(n.keys, n.values) if k is not None and _str(k) in KEYS for s in _strings(v)]
            for s in found:
                if not plain or " " in s and re.search(r"[A-ZÄÖÜ]", s[:3]):
                    out.setdefault(s, f"{name}:{n.lineno}")
    return out


def _descriptions(props):
    for v in (props or {}).values():
        if isinstance(v, dict):
            if v.get("description"):
                yield v["description"]
            yield from _descriptions(v.get("properties"))
            if isinstance(v.get("items"), dict):
                yield from _descriptions({"x": v["items"]})


def from_tables():
    out = {}

    def add(where, *texts):
        for s in texts:
            if s:
                out.setdefault(s, where)
    for a in core.apigui.ACTIONS:
        add(f"API {a['tool']}", a["summary"], a["tag"], *_descriptions(a["props"]))
    for group, perms in core.roles.PERM_GROUPS:
        add("roles.py", group, *[label for _, label in perms])
    nav = core.settingsnav
    add("settingsnav.py", *[p[0] for p in nav.PAGES.values()], *[g[0] for g in nav.GROUPS], *[x[0] for x in nav.INDEX])
    for sid, _icon, title, _url, entries in core.helpdoc.SECTIONS:
        add(f"help.py {sid}", title, *[x for e in entries for x in e[:2]])
    add("audit.py", *core.audit.LABELS.values(), *core.audit.CATEGORIES.values())
    return out


@functools.lru_cache(None)
def all_texts():
    """{text: where it comes from}"""
    out = dict(core.i18n.extract_templates(core.TEMPLATES))
    for part in (from_code(), from_tables()):
        for k, v in part.items():
            out.setdefault(k, v)
    return {k: v for k, v in out.items() if needed(k)}
