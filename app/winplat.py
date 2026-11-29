"""Windows-Version (seit 1.60.0): Plattform erkennen, Selbst-Update ueber GitHub-Releases, Neustart, Autostart.

Die Windows-Version ist ein Ordner mit MirrorSync.exe (Starter mit Tray-Symbol), eigenem Python (python\\), dem
Programm (app\\) und rclone.exe. Seit 1.60.0 gibt es sie in zwei Varianten: portabel (ZIP, Daten im Unterordner
data\\) und installiert (Setup-exe fuer alle Benutzer, Programm unter C:\\Program Files\\MirrorSync, Daten fuer
den ganzen PC unter C:\\ProgramData\\MirrorSync). Ein Update tauscht nur die Programmdateien aus; die installierte
Variante nutzt dafuer die Setup-exe des Releases (mit Abfrage der Adminrechte).

Update: Das Release auf GitHub enthaelt MirrorSync-<version>-windows-portable.zip. MirrorSync laedt die Datei, prueft sie
(muss MirrorSync.exe und app\\VERSION mit der neuen Version enthalten), entpackt sie in einen Temp-Ordner und startet
ein kleines Skript (updater.cmd). Das wartet, bis MirrorSync beendet ist, kopiert die neuen Dateien in den
Programmordner (robocopy, Daten bleiben unberuehrt) und startet MirrorSync neu. Klappt das Kopieren nicht, startet
das Skript die bisherige Version wieder.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

WINDOWS = sys.platform == "win32"
HOME = os.environ.get("MIRRORSYNC_HOME", "")          # Programmordner (vom Starter gesetzt)
if WINDOWS:
    PLATFORM = "windows"
elif os.path.exists("/.dockerenv") or os.environ.get("MIRRORSYNC_DOCKER"):
    PLATFORM = "docker"
else:
    PLATFORM = "linux"
ASSET_RE = re.compile(r"^MirrorSync-(\d+\.\d+\.\d+)-windows-portable\.zip$", re.I)
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
_state_file = None
_lock = threading.Lock()


def _t(text, *args):
    try:
        import i18n
        return i18n.t(text, *args)
    except Exception:  # noqa: BLE001
        return text.format(*args)


def init(config_dir):
    global _state_file
    _state_file = os.path.join(config_dir, "winupdate.json")


def hide_console_windows():
    """Unter Windows: Unterprozesse (rclone, ssh ...) ohne aufblitzendes Konsolenfenster starten."""
    if not WINDOWS:
        return
    orig = subprocess.Popen.__init__

    def init(self, *a, **kw):
        if not kw.get("creationflags"):
            kw["creationflags"] = CREATE_NO_WINDOW
        return orig(self, *a, **kw)
    subprocess.Popen.__init__ = init


# Variante (seit 1.60.0): "installed" = per Setup fuer alle Benutzer installiert (Datei installed.ini im Programmordner
# C:\Program Files\MirrorSync, Daten fuer den ganzen PC unter C:\ProgramData\MirrorSync), "portable" = ZIP-Ordner mit
# portable.txt (Daten im Unterordner data neben der exe, z. B. auf einem USB-Stick). Ohne Markierung (fruehe Testversion)
# %LOCALAPPDATA%\MirrorSync.
INSTALLED_MARK = "installed.ini"
PORTABLE_MARK = "portable.txt"
SETUP_RE = re.compile(r"^MirrorSync-(\d+\.\d+\.\d+)-windows-installer\.exe$", re.I)


def edition():
    if HOME and os.path.isfile(os.path.join(HOME, INSTALLED_MARK)):
        return "installed"
    if HOME and os.path.isfile(os.path.join(HOME, PORTABLE_MARK)):
        return "portable"
    return "folder"


def _appdata_base():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "MirrorSync")


def _programdata_base():
    return os.path.join(os.environ.get("PROGRAMDATA") or os.environ.get("ALLUSERSPROFILE") or "C:\\ProgramData", "MirrorSync")


def data_base():
    """Datenordner (darin config und logs)."""
    if os.environ.get("MIRRORSYNC_DATA"):
        return os.environ["MIRRORSYNC_DATA"]
    ed = edition()
    if ed == "portable":
        return os.path.join(HOME, "data")
    if ed == "installed":
        return _programdata_base()
    return _appdata_base()


def default_dirs():
    """Datenordner der Windows-Version (CONFIG_DIR, LOG_DIR), falls nicht per Umgebungsvariable gesetzt."""
    base = data_base()
    return os.path.join(base, "config"), os.path.join(base, "logs")


def migrate_old_data():
    """Erster Start der installierten oder portablen Variante: Einstellungen einer bisherigen Installation
    (%LOCALAPPDATA%/MirrorSync einer frueheren Testversion) einmalig in den neuen Datenordner kopieren. Das Original bleibt stehen.
    Liefert den Quellordner oder ""."""
    if os.environ.get("MIRRORSYNC_DATA") or edition() == "folder":
        return ""
    dst, src = data_base(), _appdata_base()
    if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(src)):
        return ""
    if os.path.isdir(os.path.join(dst, "config")) or not os.path.isfile(os.path.join(src, "config", "jobs.json")):
        return ""
    try:
        os.makedirs(dst, exist_ok=True)
        shutil.copytree(os.path.join(src, "config"), os.path.join(dst, "config"))
        return src
    except OSError:
        shutil.rmtree(os.path.join(dst, "config"), ignore_errors=True)
        return ""


def drives():
    """Laufwerke fuer das Durchsuchen (C:/, D:/ ...)."""
    if not WINDOWS:
        return []
    out = []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if mask & (1 << i):
                out.append(chr(65 + i) + ":/")
    except Exception:  # noqa: BLE001
        out = [d for d in (chr(65 + i) + ":/" for i in range(26)) if os.path.exists(d)]
    return out


def is_drive_path(path):
    return bool(re.match(r"^[A-Za-z]:([\\/]|$)", path or ""))


# ---------------------------------------------------------------- Zustand
def read_state():
    try:
        with open(_state_file, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_state(st):
    try:
        with open(_state_file, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
    except (OSError, TypeError):
        pass


def available():
    """Kann sich diese Installation selbst aktualisieren? (ok, grund)
    Installierte Variante: ja, ueber die Setup-exe des neuesten Releases (Windows fragt nach Adminrechten)."""
    if not WINDOWS:
        return False, "platform"
    if not HOME or not os.path.isfile(os.path.join(HOME, "MirrorSync.exe")):
        return False, "home"
    if edition() == "installed":
        return True, ""
    try:
        probe = os.path.join(HOME, ".write-test")
        with open(probe, "w") as f:
            f.write("x")
        os.remove(probe)
    except OSError:
        return False, "readonly"
    return True, ""


def info():
    ok, why = available()
    return {"available": ok, "reason": why, "windows": True, "home": HOME, "state": read_state(), "edition": edition(),
            "data": os.path.dirname(os.environ.get("CONFIG_DIR", "")), "local_only": False, "pinned": False}


# ---------------------------------------------------------------- Update
def _get(url, timeout=30, accept="application/vnd.github+json", ua="MirrorSync"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": ua})
    return urllib.request.urlopen(req, timeout=timeout)


def find_asset(repo, version_ua="MirrorSync", setup=False):
    """Neuestes Release mit Windows-Paket: (version, download_url, groesse) oder Fehler.
    setup=True: die Setup-exe (installierte Variante) statt des ZIP."""
    with _get(f"https://api.github.com/repos/{repo}/releases/latest", ua=version_ua) as r:
        data = json.loads(r.read().decode("utf-8"))
    for a in data.get("assets") or []:
        m = (SETUP_RE if setup else ASSET_RE).match(a.get("name") or "")
        if m:
            return m.group(1), a.get("browser_download_url"), int(a.get("size") or 0)
    if setup:
        raise RuntimeError(_t("Im neuesten Release gibt es keinen Windows-Installer (MirrorSync-<Version>-windows-installer.exe)."))
    raise RuntimeError(_t("Im neuesten Release gibt es kein Windows-Paket (MirrorSync-<Version>-windows-portable.zip)."))


def _log(st, text):
    st.setdefault("log", []).append(time.strftime("%H:%M:%S ") + text)
    write_state(st)


def start(repo, by, current, exit_cb):
    """Update laden und Installation anstossen. Liefert (status, text): started | current | error.
    exit_cb() beendet MirrorSync (laufende Aufgaben werden vorher gestoppt)."""
    if not _lock.acquire(blocking=False):
        return "error", _t("Es läuft schon ein Update.")
    st = {"state": "pulling", "by": by, "from_version": current, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "log": []}
    try:
        ok, why = available()
        if not ok:
            raise RuntimeError(_t({"platform": "Nur in der Windows-Version.", "home": "Programmordner nicht gefunden.",
                                   "readonly": "Der Programmordner ist schreibgeschützt (z. B. unter C:\\Programme). "
                                               "Bitte MirrorSync in einen eigenen Ordner legen oder als Administrator starten."}.get(why, why)))
        write_state(st)
        if edition() == "installed":
            return _start_setup(repo, current, st, exit_cb)
        ver, url, size = find_asset(repo, f"MirrorSync/{current}")
        from update import newer
        if not newer(ver, current):
            st.update(state="current", finished=time.strftime("%Y-%m-%d %H:%M:%S"))
            write_state(st)
            return "current", _t("MirrorSync ist aktuell ({0}).", current)
        st["to_version"] = ver
        _log(st, f"Lade v{ver} ({size // 1048576} MB).")
        work = tempfile.mkdtemp(prefix="mirrorsync-update-")
        zpath = os.path.join(work, "update.zip")
        with _get(url, timeout=120, accept="application/octet-stream") as r, open(zpath, "wb") as f:
            shutil.copyfileobj(r, f, 1024 * 1024)
        _log(st, "Prüfe das Paket.")
        with zipfile.ZipFile(zpath) as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError(_t("Paket beschädigt ({0}).", bad))
            names = z.namelist()
            root = names[0].split("/")[0] + "/" if names and all(n.startswith(names[0].split("/")[0] + "/") for n in names) else ""
            if root + "MirrorSync.exe" not in names or root + "app/VERSION" not in names:
                raise RuntimeError(_t("Paket unvollständig (MirrorSync.exe oder app/VERSION fehlt)."))
            pv = z.read(root + "app/VERSION").decode("utf-8").strip()
            if pv != ver:
                raise RuntimeError(_t("Paket hat Version {0}, erwartet {1}.", pv, ver))
            for n in names:
                if n.startswith("/") or ".." in n.split("/"):
                    raise RuntimeError(_t("Ungültiger Pfad im Paket."))
            z.extractall(os.path.join(work, "new"))
        src = os.path.join(work, "new", root.rstrip("/")) if root else os.path.join(work, "new")
        script = os.path.join(work, "updater.cmd")
        with open(script, "w", encoding="utf-8") as f:
            f.write(updater_script(os.getpid(), src, HOME, work, _state_file or "", keep_installed=edition() == "installed"))
        _log(st, "Installation startet, MirrorSync wird kurz beendet.")
        st["state"] = "running"
        write_state(st)
        subprocess.Popen(["cmd.exe", "/c", script], creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                         close_fds=True, cwd=work)
        threading.Thread(target=lambda: (time.sleep(1.5), exit_cb()), daemon=True).start()
        return "started", _t("Version {0} wird installiert. MirrorSync startet in etwa einer Minute neu.", ver)
    except Exception as e:  # noqa: BLE001
        st.update(state="error", error=str(e)[:300], finished=time.strftime("%Y-%m-%d %H:%M:%S"))
        write_state(st)
        return "error", str(e)[:300]
    finally:
        _lock.release()


def _start_setup(repo, current, st, exit_cb):
    """Installierte Variante: Setup-exe des neuesten Releases laden und still (/S) mit Adminrechten ausfuehren.
    Ein kleines Skript wartet, bis MirrorSync beendet ist, startet das Setup ueber die Windows-Abfrage
    (Benutzerkontensteuerung) und danach MirrorSync wieder als normaler Benutzer."""
    ver, url, size = find_asset(repo, f"MirrorSync/{current}", setup=True)
    from update import newer
    if not newer(ver, current):
        st.update(state="current", finished=time.strftime("%Y-%m-%d %H:%M:%S"))
        write_state(st)
        return "current", _t("MirrorSync ist aktuell ({0}).", current)
    st["to_version"] = ver
    _log(st, f"Lade den Installer v{ver} ({size // 1048576} MB).")
    work = tempfile.mkdtemp(prefix="mirrorsync-update-")
    exe = os.path.join(work, f"MirrorSync-{ver}-windows-installer.exe")
    with _get(url, timeout=120, accept="application/octet-stream") as r, open(exe, "wb") as f:
        shutil.copyfileobj(r, f, 1024 * 1024)
    with open(exe, "rb") as f:
        if f.read(2) != b"MZ":
            raise RuntimeError(_t("Paket beschädigt ({0}).", os.path.basename(exe)))
    script = os.path.join(work, "updater.cmd")
    with open(script, "w", encoding="utf-8") as f:
        f.write(setup_script(os.getpid(), exe, HOME, work))
    _log(st, "Installation startet, Windows fragt nach Administratorrechten.")
    st["state"] = "running"
    write_state(st)
    subprocess.Popen(["cmd.exe", "/c", script], creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                     close_fds=True, cwd=work)
    threading.Thread(target=lambda: (time.sleep(1.5), exit_cb()), daemon=True).start()
    return "started", _t("Version {0} wird installiert. Bitte die Abfrage von Windows bestätigen, MirrorSync startet danach neu.", ver)


def setup_script(pid, exe, home, work):
    """Batch-Skript fuer die installierte Variante: warten, Setup still mit Adminrechten, MirrorSync neu starten."""
    q = lambda p: p.replace('"', "").replace("'", "''")
    return "\r\n".join([
        "@echo off",
        "setlocal",
        f'set "DST={home.replace(chr(34), "")}"',
        f'set "WORK={work.replace(chr(34), "")}"',
        "set /a N=0",
        ":wait",
        f'tasklist /FI "PID eq {int(pid)}" 2>nul | find " {int(pid)} " >nul',
        "if errorlevel 1 goto run",
        "set /a N+=1",
        "if %N% GEQ 120 goto run",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":run",
        "ping -n 2 127.0.0.1 >nul",
        f"powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command \"try {{ $p = Start-Process -FilePath '{q(exe)}' "
        f"-ArgumentList '/S' -Verb RunAs -Wait -PassThru; exit $p.ExitCode }} catch {{ exit 1223 }}\" > \"%WORK%\\setup.log\" 2>&1",
        "if not %ERRORLEVEL%==0 goto fail",
        'start "" "%DST%\\MirrorSync.exe" --after-update',
        "goto end",
        ":fail",
        'echo failed > "%WORK%\\FAILED"',
        'start "" "%DST%\\MirrorSync.exe" --update-failed',
        ":end",
        "endlocal",
        "",
    ])


def updater_script(pid, src, home, work, state_file, keep_installed=False):
    """Batch-Skript: warten bis MirrorSync beendet ist, Dateien tauschen, neu starten (bei Fehler alte Version starten).
    keep_installed: installierte Variante, die Markierung portable.txt aus dem ZIP nicht mitkopieren."""
    q = lambda p: p.replace('"', "")
    xf = " " + PORTABLE_MARK if keep_installed else ""
    return "\r\n".join([
        "@echo off",
        "setlocal",
        f'set "SRC={q(src)}"',
        f'set "DST={q(home)}"',
        f'set "WORK={q(work)}"',
        "set /a N=0",
        ":wait",
        f'tasklist /FI "PID eq {int(pid)}" 2>nul | find " {int(pid)} " >nul',
        "if errorlevel 1 goto copy",
        "set /a N+=1",
        "if %N% GEQ 120 goto copy",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":copy",
        "ping -n 3 127.0.0.1 >nul",
        'robocopy "%SRC%" "%DST%" /E /R:5 /W:2 /NFL /NDL /NJH /NJS /NP /XF update.zip' + xf + ' > "%WORK%\\robocopy.log" 2>&1',
        "if %ERRORLEVEL% GEQ 8 goto fail",
        'start "" "%DST%\\MirrorSync.exe" --after-update',
        "goto end",
        ":fail",
        'echo failed > "%WORK%\\FAILED"',
        'start "" "%DST%\\MirrorSync.exe" --update-failed',
        ":end",
        "endlocal",
        "",
    ])


def finish_after_start(current):
    """Beim Start: Ergebnis eines Updates im Zustand festhalten (ok, wenn jetzt die Zielversion laeuft)."""
    st = read_state()
    if st.get("state") != "running":
        return st
    if st.get("to_version") == current:
        st.update(state="ok", finished=time.strftime("%Y-%m-%d %H:%M:%S"))
    else:
        st.update(state="failed", error=st.get("error") or "Die neue Version wurde nicht installiert (Dateien gesperrt?).",
                  finished=time.strftime("%Y-%m-%d %H:%M:%S"))
    write_state(st)
    return st


# ---------------------------------------------------------------- Neustart, Autostart
def restart_self(exit_cb, delay=3):
    """MirrorSync.exe neu starten und diese Instanz beenden. Die neue Instanz wartet (--wait-pid), bis diese beendet ist.
    Seit 1.60.1 direkt statt ueber cmd.exe: dort kamen die Anfuehrungszeichen falsch an (Meldung „Die Datei "\\" wurde
    nicht gefunden“)."""
    exe = os.path.join(HOME, "MirrorSync.exe") if HOME else ""
    if WINDOWS and exe and os.path.isfile(exe):
        subprocess.Popen([exe, "--wait-pid", str(os.getpid())], cwd=HOME, close_fds=True,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
    threading.Thread(target=lambda: (time.sleep(1), exit_cb()), daemon=True).start()


def wait_for_pid(pid, timeout=60):
    """Warten, bis der Prozess pid beendet ist (Neustart: die alte Instanz gibt Port und Mutex frei)."""
    if not WINDOWS:
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000, False, int(pid))   # SYNCHRONIZE
        if h:
            k.WaitForSingleObject(h, int(timeout * 1000))
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001
        time.sleep(3)


def local_ips():
    """IPv4-Adressen dieses PCs im Netzwerk (ohne 127.x und 169.254.x), die mit dem Standardweg zuerst."""
    import socket
    found = []
    try:   # Adresse, ueber die ins Netz gegangen wird (es wird nichts gesendet)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("192.0.2.1", 9))
            found.append(sk.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    out = []
    for ip in found:
        if ip not in out and not ip.startswith(("127.", "169.254.", "0.")):
            out.append(ip)
    return out


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _run_value(root):
    import winreg
    try:
        with winreg.OpenKey(root, RUN_KEY) as k:
            v, _ = winreg.QueryValueEx(k, "MirrorSync")
            return bool(v)
    except OSError:
        return False


def autostart_machine():
    """Autostart fuer alle Benutzer (vom Installer gesetzt, HKLM)?"""
    if not WINDOWS:
        return False
    import winreg
    return _run_value(winreg.HKEY_LOCAL_MACHINE)


def autostart_get():
    if not WINDOWS:
        return False
    import winreg
    return _run_value(winreg.HKEY_CURRENT_USER) or autostart_machine()


def autostart_set(on):
    """Mit Windows starten (Benutzer-Anmeldung) an/aus. Liefert True bei Erfolg. Den Autostart fuer alle Benutzer
    (Installer, HKLM) kann nur ein Administrator ausschalten: dann False."""
    if not WINDOWS or not HOME:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                if not autostart_machine():
                    winreg.SetValueEx(k, "MirrorSync", 0, winreg.REG_SZ, f'"{os.path.join(HOME, "MirrorSync.exe")}" --autostart')
            else:
                try:
                    winreg.DeleteValue(k, "MirrorSync")
                except FileNotFoundError:
                    pass
        if not on and autostart_machine():
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                winreg.DeleteValue(k, "MirrorSync")
        return True
    except OSError:
        return False
