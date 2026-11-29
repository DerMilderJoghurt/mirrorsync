"""Start der Windows-Version (seit 1.60.0): MirrorSync.exe ruft python\\pythonw.exe app\\winmain.py auf.

- setzt Programmordner, rclone.exe in den PATH und die Datenordner (installiert: %LOCALAPPDATA%\\MirrorSync,
  portabel: data\\ neben MirrorSync.exe, installiert: C:\\ProgramData\\MirrorSync fuer alle Benutzer)
- laeuft nur einmal: ein zweiter Start oeffnet nur die Oberflaeche der laufenden Instanz
- startet MirrorSync (Weboberflaeche und Zeitplaene) im Hintergrund
- zeigt ein Symbol im Infobereich (Oeffnen, Neu starten, Beenden) und oeffnet die Oberflaeche im Browser
Ausgaben landen in <Daten>\\logs\\mirrorsync.log. Mit --console (MirrorSync-Konsole.cmd) laeuft alles im Konsolenfenster.
"""
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.environ.get("MIRRORSYNC_HOME") or os.path.dirname(HERE)
os.environ["MIRRORSYNC_HOME"] = HOME
for extra in (os.path.join(HOME, "rclone"), HOME):
    if os.path.isdir(extra):
        os.environ["PATH"] = extra + os.pathsep + os.environ.get("PATH", "")
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import winplat  # noqa: E402

MIGRATED = winplat.migrate_old_data()   # installiert/portabel: Daten einer frueheren Testversion (%LOCALAPPDATA%) einmalig uebernehmen (seit 1.60.0)
CONFIG_DIR, LOG_DIR = winplat.default_dirs()
os.environ.setdefault("CONFIG_DIR", CONFIG_DIR)
os.environ.setdefault("LOG_DIR", LOG_DIR)
CONSOLE = "--console" in sys.argv
AUTOSTART = "--autostart" in sys.argv
LISTEN_FILE = os.path.join(os.path.dirname(os.environ["CONFIG_DIR"]), "listen.json")


def _logfile():
    os.makedirs(os.environ["LOG_DIR"], exist_ok=True)
    path = os.path.join(os.environ["LOG_DIR"], "mirrorsync.log")
    try:
        if os.path.getsize(path) > 5 * 1024 * 1024:
            os.replace(path, path + ".1")
    except OSError:
        pass
    f = open(path, "a", encoding="utf-8", buffering=1, errors="replace")
    sys.stdout = sys.stderr = f


def _single_instance():
    """True, wenn dies die erste Instanz ist (benannter Mutex)."""
    if not winplat.WINDOWS:
        return True
    import ctypes
    # Global: auch ein zweiter angemeldeter Benutzer startet keine zweite Instanz (gemeinsame Daten, gleicher Port),
    # sondern oeffnet nur die Oberflaeche der laufenden (seit 1.60.0)
    ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\MirrorSyncTray")
    return ctypes.windll.kernel32.GetLastError() != 183   # ERROR_ALREADY_EXISTS


def _url():
    try:
        with open(LISTEN_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return f"http://localhost:{int(d['port'])}/"
    except (OSError, ValueError, KeyError, TypeError):
        return "http://localhost:8080/"


def _message(text):
    if winplat.WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "MirrorSync", 0x40)
    else:
        print(text)


def main():
    if not CONSOLE:
        _logfile()
    if "--wait-pid" in sys.argv:   # Neustart: erst warten, bis die alte Instanz beendet ist (seit 1.60.1)
        try:
            winplat.wait_for_pid(int(sys.argv[sys.argv.index("--wait-pid") + 1]))
        except (IndexError, ValueError):
            pass
    if not _single_instance():
        webbrowser.open(_url())   # laeuft schon: nur die Oberflaeche oeffnen
        return
    print(f"--- MirrorSync startet {time.strftime('%Y-%m-%d %H:%M:%S')} ({winplat.edition()}, Programm {HOME}, Daten "
          f"{os.path.dirname(os.environ['CONFIG_DIR'])})", flush=True)
    if MIGRATED:
        print(f"Einstellungen aus {MIGRATED} in den Datenordner kopiert.", flush=True)
    import app as core   # noqa: E402 - erst nach dem Setzen der Ordner

    err = []

    def run():
        try:
            core.main()
        except BaseException as e:  # noqa: BLE001
            err.append(e)
            print(f"MirrorSync beendet: {e!r}", flush=True)
    threading.Thread(target=run, daemon=True, name="mirrorsync").start()
    url = None
    for _ in range(600):   # bis zu 60 s auf die Oberflaeche warten
        if err:
            break
        port = core.LISTEN.get("port")
        if port:
            url = f"http://localhost:{port}/"
            try:
                urllib.request.urlopen(url + "health", timeout=2).read()
                break
            except OSError:
                pass
        time.sleep(0.1)
    if err or not url:
        _message(f"MirrorSync konnte nicht starten: {err[0] if err else 'keine Antwort'}\n\nLog: "
                 f"{os.path.join(os.environ['LOG_DIR'], 'mirrorsync.log')}")
        os._exit(1)
    def _save_listen(host, port):
        try:
            with open(LISTEN_FILE, "w", encoding="utf-8") as f:
                json.dump({"port": port, "host": host, "pid": os.getpid()}, f)
        except OSError:
            pass
    _save_listen(core.LISTEN["host"], core.LISTEN["port"])
    core.LISTEN_HOOKS.append(_save_listen)   # nach dem Umstellen von Netzwerk/Port ohne Neustart (seit 1.60.1)
    after_update = "--after-update" in sys.argv
    if not AUTOSTART and (core.load_settings().get("win_open_browser", True) or after_update) and "--no-browser" not in sys.argv:
        webbrowser.open(url)
    if "--update-failed" in sys.argv:
        _message(core.i18n.t("Das Update konnte nicht installiert werden, es läuft weiter die bisherige Version. "
                             "Details unter Einstellungen → Updates."))
    tray(core, url)


def _quit(core, icon=None):
    for p in list(core._running.values()):
        try:
            p.terminate()
        except Exception:  # noqa: BLE001
            pass
    if icon is not None:
        try:
            icon.stop()
        except Exception:  # noqa: BLE001
            pass
    os._exit(0)


def tray(core, url):
    """Symbol im Infobereich. Ohne pystray (oder in der Konsole) einfach weiterlaufen."""
    t = core.i18n.t
    try:
        if CONSOLE:
            raise ImportError("Konsole")
        import pystray
        from PIL import Image
        img = Image.open(os.path.join(HERE, "static", "icon-192.png"))
    except Exception as e:  # noqa: BLE001
        print(f"Kein Tray-Symbol ({e}). MirrorSync läuft unter {url}", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            _quit(core)
        return

    def restart(icon, _item):
        ok, text = core.do_restart("Tray-Symbol", force=True)
        if not ok:
            _message(t(text))

    def quit_(icon, _item):
        n = len(core._running)
        if n and winplat.WINDOWS:
            import ctypes
            if ctypes.windll.user32.MessageBoxW(None, t("Es laufen gerade {0} Aufgaben. Trotzdem beenden? Sie werden abgebrochen.", n),
                                                "MirrorSync", 0x34) != 6:   # Ja/Nein, 6 = Ja
                return
        core.audit_add("system", "Beendet", f"v{core.VERSION}", detail=t("über das Tray-Symbol"), user="Windows")
        _quit(core, icon)

    def cur_url():
        return f"http://localhost:{core.LISTEN.get('port') or 8080}/"

    def title():
        lan = [u["url"] for u in core.listen_urls() if u["scope"] == "lan"]
        return f"MirrorSync v{core.VERSION}" + (f" – {lan[0]}" if lan else "")

    menu = pystray.Menu(
        pystray.MenuItem(t("Öffnen"), lambda icon, item: webbrowser.open(cur_url()), default=True),
        pystray.MenuItem(t("Einstellungen"), lambda icon, item: webbrowser.open(cur_url() + "settings/windows")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(t("Neu starten"), restart),
        pystray.MenuItem(t("Beenden"), quit_),
    )
    icon = pystray.Icon("MirrorSync", img, title(), menu)

    def _retitle(_host, _port):
        try:
            icon.title = title()
        except Exception:  # noqa: BLE001
            pass
    core.LISTEN_HOOKS.append(_retitle)
    icon.run()


if __name__ == "__main__":
    main()
