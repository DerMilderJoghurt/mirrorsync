"""Test setup: a throwaway instance with a fake rclone. Run with: pip install -r requirements.txt pytest && pytest tests"""
import os
import stat
import sys
import tempfile
import time

ROOT = tempfile.mkdtemp(prefix="mirrorsync-test-")
APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
BASE = "https://sync.example.com"
for d in ("config", "logs", "bin"):
    os.makedirs(os.path.join(ROOT, d))
with open(os.path.join(ROOT, "config", "rclone.conf"), "w") as f:
    f.write("[NAS]\ntype = sftp\nhost = nas.example.com\nuser = u\npass = RCLONESECRET\n[Disk]\ntype = local\n")
fake = os.path.join(ROOT, "bin", "rclone")
with open(fake, "w") as f:
    f.write("#!/bin/sh\ncase \"$*\" in *lsjson*) echo '[]';; *'config dump'*) echo '{\"NAS\":{\"type\":\"sftp\",\"host\":\"nas.example.com\",\"user\":\"u\",\"pass\":\"RCLONESECRET\"},\"Disk\":{\"type\":\"local\"}}';; *listremotes*) printf 'NAS:\\nDisk:\\n';; *version*) echo 'rclone v1.76.1';; *providers*) echo '[]';; esac\n")
os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
os.environ.update(CONFIG_DIR=os.path.join(ROOT, "config"), LOG_DIR=os.path.join(ROOT, "logs"), PUBLIC_URL=BASE,
                  PATH=os.path.join(ROOT, "bin") + os.pathsep + os.environ["PATH"])
sys.path.insert(0, APP)

import pytest  # noqa: E402

import app as core  # noqa: E402
import oauth  # noqa: E402
import users  # noqa: E402

_sleep = time.sleep
time.sleep = lambda s: _sleep(0 if s == 1 else s)   # no brute-force delay (1 s) in tests, background threads keep their pace
for m in (core.mqttbridge, core.bot):   # set by main() otherwise
    m.core = core
if not core.scheduler.running:
    core.scheduler.start(paused=True)


@pytest.fixture(autouse=True)
def fresh():
    """Same users, one job and no connections before every test."""
    core._failed.clear()
    core.api._rate.clear()
    for x in (oauth._parked, oauth._pending, oauth._codes, oauth._hits, oauth._cimd, core.mcpserver._plans):
        x.clear()
    for ns in ("oauth_client", "oauth_conn", "oauth_token", "apikey", "ipguard"):
        core.DB.put_map(ns, {})
    admin, bert = users.new_user("Admin-Password-1", "admin"), users.new_user("Bert-Password-1", "operator")
    admin.update(totp_enabled=True, totp_secret="JBSWY3DPEHPK3PXP", lang="en")
    core.store.save({"admin": admin, "bert": bert})
    st = core.load_settings()
    for k in ("oauth_enabled", "oauth_require_2fa", "mcp_admin_changes", "oauth_redirects"):
        st.pop(k, None)
    core.save_settings(st)
    job = dict(core.EMPTY_JOB, name="Photos", source="NAS:photos", dest="NAS:/backup/photos", schedule="0 3 * * *", trigger="time",
               owner="admin", notify_telegram_token="TELEGRAMSECRET")
    core.save_jobs({"aaaa0001": job, "aaaa0002": dict(job, name="Music", source="NAS:music")})
    yield
