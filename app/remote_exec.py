"""Befehle ausfuehren: im Container (sh -c) oder per SSH auf dem Server eines SFTP-Speicherorts.

Fuer Skripte vor/nach dem Lauf, Snapshots am Ziel und das Schlafenlegen nach Wake-on-LAN. Die Zugangsdaten kommen
aus dem SFTP-Speicherort in rclone.conf (Host, Port, Benutzer, Passwort oder Schluessel), es muss nichts doppelt
eingetragen werden."""
import configparser
import os
import shlex
import subprocess
import threading

import i18n

RCLONE_CONF = None      # von app.py gesetzt
OUT_MAX = 20000
_kh_lock = threading.Lock()
_changed = set()        # Server, deren SSH-Schluessel abgelehnt wurde (bis der Speicherort neu gespeichert wird)


def _conf():
    cp = configparser.RawConfigParser(strict=False)
    try:
        cp.read(RCLONE_CONF, encoding="utf-8")
    except (OSError, configparser.Error):
        pass
    return cp


def ssh_remotes():
    """Namen aller SFTP-Speicherorte (nur diese koennen Befehle per SSH ausfuehren)."""
    cp = _conf()
    return sorted(s for s in cp.sections() if cp.get(s, "type", fallback="") == "sftp")


def remote_of(path):
    """'NAS:/daten' -> 'NAS', lokale Pfade -> ''."""
    path = (path or "").strip()
    if not path or path.startswith("/") or ":" not in path:
        return ""
    return path.split(":", 1)[0]


def remote_info(name):
    """Host/Port/Typ eines Speicherorts (fuer Wake-on-LAN-Pruefung). None, wenn unbekannt."""
    cp = _conf()
    if not name or not cp.has_section(name):
        return None
    sec = dict(cp.items(name))
    typ = sec.get("type", "")
    host, port = sec.get("host", ""), sec.get("port", "")
    if typ == "webdav" and sec.get("url"):
        from urllib.parse import urlparse
        u = urlparse(sec["url"])
        host, port = u.hostname or "", str(u.port or (443 if u.scheme == "https" else 80))
    default_port = {"sftp": "22", "smb": "445", "ftp": "21"}.get(typ, "")
    return {"type": typ, "host": host, "port": int(port or default_port or 0) or None}


def _reveal(obscured):
    try:
        p = subprocess.run(["rclone", "reveal", obscured], capture_output=True, text=True, timeout=10)
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _env_prefix(env):
    return "".join(f"export {k}={shlex.quote(str(v))}; " for k, v in (env or {}).items())


def run(target, command, timeout=600, env=None):
    """Fuehrt command aus. target = '' (im Container) oder Name eines SFTP-Speicherorts.
    Liefert (exitcode, ausgabe). Exitcode 124 = Zeitueberschreitung, 127 = nicht ausfuehrbar."""
    command = (command or "").strip()
    if not command:
        return 0, ""
    if not target:
        try:
            p = subprocess.run(["sh", "-c", command], capture_output=True, text=True, timeout=timeout,
                               env=dict(os.environ, **{k: str(v) for k, v in (env or {}).items()}))
            return p.returncode, (p.stdout + p.stderr)[-OUT_MAX:]
        except subprocess.TimeoutExpired:
            return 124, f"Zeitüberschreitung nach {timeout} s"
        except OSError as e:
            return 127, str(e)
    return _ssh(target, _env_prefix(env) + command, timeout)


def _ssh(name, command, timeout):
    cp = _conf()
    if not cp.has_section(name):
        return 127, f"Speicherort {name} gibt es nicht."
    sec = dict(cp.items(name))
    if sec.get("type") != "sftp":
        return 127, f"Speicherort {name} ist kein SFTP-Speicherort, per SSH geht nur SFTP."
    try:
        import io
        import paramiko
    except ImportError:
        return 127, "SSH-Bibliothek (paramiko) fehlt im Container. Bitte Image neu bauen."
    host = sec.get("host", "")
    if not host:
        return 127, f"Speicherort {name} hat keinen Host."
    kw = {"hostname": host, "port": int(sec.get("port") or 22), "username": sec.get("user") or "root",
          "timeout": 20, "banner_timeout": 20, "auth_timeout": 20, "allow_agent": False, "look_for_keys": False}
    key_pass = _reveal(sec["key_file_pass"]) if sec.get("key_file_pass") else None
    pkey = None
    try:
        if sec.get("key_pem"):
            pem = sec["key_pem"].replace("\\n", "\n")
            pkey = _load_key(paramiko, io.StringIO(pem), key_pass)
        elif sec.get("key_file"):
            path = os.path.expanduser(sec["key_file"])
            with open(path, encoding="utf-8") as fh:
                pkey = _load_key(paramiko, io.StringIO(fh.read()), key_pass)
    except Exception as e:  # noqa: BLE001
        return 127, f"SSH-Schlüssel von {name} nicht lesbar: {e}"
    if pkey:
        kw["pkey"] = pkey
    if sec.get("pass"):
        kw["password"] = _reveal(sec["pass"])
    client = paramiko.SSHClient()
    kh, policy = sec.get("known_hosts_file"), None
    if kh and os.path.exists(os.path.expanduser(kh)):
        client.load_host_keys(os.path.expanduser(kh))
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    else:   # Schluessel beim ersten Verbinden merken, danach pruefen (seit 1.62.5; dieselbe Datei wie bei rsync)
        lenient = (kh or "").strip().lower() == "none"   # Pruefung im Speicherort ausdruecklich aus: nur hinweisen
        store = _known_hosts()
        if not lenient and os.path.exists(store):
            with _kh_lock:
                client.load_host_keys(store)
        policy = _remember_policy(paramiko, store, lenient)
        client.set_missing_host_key_policy(policy)
    try:
        client.connect(**kw)
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        stdin.close()
        chan = stdout.channel
        chan.settimeout(timeout)
        out = stdout.read().decode("utf-8", "replace") + stderr.read().decode("utf-8", "replace")
        if policy and policy.note:
            out = policy.note + "\n" + out[-(OUT_MAX - len(policy.note) - 1):]
        return chan.recv_exit_status(), out[-OUT_MAX:]
    except paramiko.BadHostKeyException:
        if not policy:   # eigene known_hosts-Datei des Speicherorts: die verwaltet MirrorSync nicht
            return 127, i18n.t("SSH zu {0}: Der Schlüssel des Servers passt nicht zur known_hosts-Datei des Speicherorts.", host)
        _changed.add(_host_id(host, kw["port"]))
        return 127, i18n.t("SSH zu {0}: Der Server meldet sich mit einem anderen Schlüssel als bisher. Wurde er neu installiert oder ersetzt, den Speicherort „{1}“ öffnen und speichern: Damit gilt der neue Schlüssel. Sonst bitte prüfen, ob wirklich der richtige Server antwortet.", host, name)
    except TimeoutError:
        return 124, f"Zeitüberschreitung nach {timeout} s"
    except Exception as e:  # noqa: BLE001
        return 127, f"SSH zu {host}: {type(e).__name__}: {e}"
    finally:
        client.close()


def _known_hosts():
    d = os.path.join(os.path.dirname(os.path.abspath(RCLONE_CONF)), "ssh")   # = CONFIG_DIR/ssh, siehe engines._ssh_dir
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, "known_hosts")


def _host_id(host, port):
    return host if int(port) == 22 else f"[{host}]:{port}"


def _remember_policy(paramiko, store, lenient):
    """Unbekannter Schluessel: merken. Abweichung bei lenient: verbinden, aber im Log darauf hinweisen."""
    class Remember(paramiko.MissingHostKeyPolicy):
        note = ""

        def missing_host_key(self, client, hostname, key):
            with _kh_lock:
                hk = paramiko.HostKeys()
                if os.path.exists(store):
                    hk.load(store)
                known = hk.lookup(hostname)
                if known is not None:
                    if any(k == key for k in known.values()):
                        return
                    if not lenient:   # inzwischen von einem anderen Lauf eingetragen und verschieden
                        raise paramiko.BadHostKeyException(hostname, key, next(iter(known.values())))
                    self.note = i18n.t("Hinweis: Der SSH-Schlüssel von {0} hat sich geändert. Verbunden wurde trotzdem, weil die Prüfung im Speicherort ausgeschaltet ist (known_hosts_file = none).", hostname)
                _edit_hosts(paramiko, store, hostname, key)
    return Remember()


def _edit_hosts(paramiko, store, hostname, key=None):
    """Zeilen des Hosts in known_hosts durch key ersetzen; key=None: nur entfernen. Aufrufer haelt _kh_lock."""
    lines = []
    if os.path.exists(store):
        with open(store, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    keep = []
    for ln in lines:
        names = ln.split(" ", 1)[0].split(",")
        hashed = [n for n in names if n.startswith("|1|")]
        if hostname in names or any(paramiko.HostKeys.hash_host(hostname, n) == n for n in hashed):
            continue
        keep.append(ln)
    if key is not None:
        keep.append(f"{hostname} {key.get_name()} {key.get_base64()}")
    tmp = store + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("".join(ln + "\n" for ln in keep))
    os.chmod(tmp, 0o600)
    os.replace(tmp, store)


def accept_new_key(name):
    """Nach dem Speichern eines Speicherorts: abgelehnten Schluessel vergessen, der naechste wird neu gemerkt."""
    cp = _conf()
    if not cp.has_section(name) or cp.get(name, "type", fallback="") != "sftp":
        return
    hid = _host_id(cp.get(name, "host", fallback=""), cp.get(name, "port", fallback="") or 22)
    if hid not in _changed:
        return
    import paramiko
    with _kh_lock:
        _edit_hosts(paramiko, _known_hosts(), hid)
    _changed.discard(hid)


def _load_key(paramiko, fh, password):
    import io
    text = fh.getvalue()
    last = None
    for cls in [getattr(paramiko, n) for n in ("Ed25519Key", "ECDSAKey", "RSAKey", "DSSKey") if hasattr(paramiko, n)]:
        try:
            return cls.from_private_key(io.StringIO(text), password=password)
        except Exception as e:  # noqa: BLE001
            last = e
    raise last or ValueError("unbekanntes Schlüsselformat")
