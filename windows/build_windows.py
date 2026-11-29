#!/usr/bin/env python3
"""Windows-Pakete von MirrorSync bauen (seit 1.60.0). Laeuft unter Linux, macOS oder Windows, ohne Windows-SDK.

Ergebnis (seit 1.60.0 zwei Varianten):
  dist/MirrorSync-<version>-windows-portable.zip        portabel: Ordner MirrorSync\\ mit portable.txt (Daten in data\\)
  dist/MirrorSync-<version>-windows-installer.exe  Installer: eine exe, installiert fuer alle Benutzer nach
                                                   C:\\Program Files\\MirrorSync (Daten C:\\ProgramData\\MirrorSync)
Inhalt des Ordners MirrorSync\\:
  MirrorSync.exe            Starter (ohne Konsolenfenster, mit Symbol), startet python\\pythonw.exe app\\winmain.py
  MirrorSync-Konsole.cmd    dasselbe mit sichtbarer Ausgabe (zur Fehlersuche)
  python\\                   Python fuer Windows (offizielles NuGet-Paket "python") samt allen Paketen
  app\\                      MirrorSync selbst (wie im Docker-Image)
  rclone\\rclone.exe         rclone fuer Windows (offizielles Release)
  LIESMICH.txt

Benoetigt: Python 3.10+, pip, Internet (nuget.org, PyPI, GitHub), zig als C-Compiler fuer den Starter
(pip install ziglang) und fuer den Installer NSIS (makensis; Linux: apt install nsis, Windows: nsis.sourceforge.io).
Aufruf aus dem Projektordner:  python windows/build_windows.py   (--no-installer: nur das ZIP)
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.path.join(ROOT, "windows")
PY_VERSION = "3.15.2"        # NuGet-Paket "python" (offizieller Windows-Build von python.org)
PY_TAG = "315"
RCLONE_VERSION = "1.76.0"
EXTRA_PACKAGES = ["pystray==0.19.5", "pillow==13.0.0"]   # Tray-Symbol


def log(msg):
    print(f"[build] {msg}", flush=True)


def fetch(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    log(f"Lade {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "MirrorSync-build"})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest + ".part", "wb") as f:
        shutil.copyfileobj(r, f, 1024 * 1024)
    os.replace(dest + ".part", dest)
    return dest


def build(out_dir, cache, version, installer=True):
    os.makedirs(cache, exist_ok=True)
    stage = tempfile.mkdtemp(prefix="mswin-")
    top = os.path.join(stage, "MirrorSync")
    os.makedirs(top)

    # 1. Python fuer Windows (NuGet-Paket enthaelt python.exe, pythonw.exe, Lib, DLLs)
    nupkg = fetch(f"https://api.nuget.org/v3-flatcontainer/python/{PY_VERSION}/python.{PY_VERSION}.nupkg",
                  os.path.join(cache, f"python-{PY_VERSION}.nupkg"))
    pydir = os.path.join(top, "python")
    with zipfile.ZipFile(nupkg) as z:
        for n in z.namelist():
            if not n.startswith("tools/") or n.endswith("/"):
                continue
            rel = n[len("tools/"):]
            if rel.startswith(("include/", "libs/", "Lib/test/", "Lib/idlelib/", "Lib/tkinter/", "Lib/turtledemo/",
                               "Lib/ensurepip/", "Lib/site-packages/pip", "Scripts/")) or "/__pycache__/" in rel:
                continue
            dst = os.path.join(pydir, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(n) as src, open(dst, "wb") as f:
                shutil.copyfileobj(src, f)
    log("Python übernommen")

    # 2. Python-Pakete fuer win_amd64 (fertige Wheels von PyPI, keine Compiler noetig)
    wheels = os.path.join(cache, f"wheels-cp{PY_TAG}")
    os.makedirs(wheels, exist_ok=True)
    subprocess.check_call([sys.executable, "-m", "pip", "download", "--quiet", "--only-binary=:all:", "--platform", "win_amd64",
                           "--python-version", PY_VERSION.rsplit(".", 1)[0], "--implementation", "cp", "-d", wheels,
                           "-r", os.path.join(ROOT, "app", "requirements.txt"), *EXTRA_PACKAGES])
    site = os.path.join(pydir, "Lib", "site-packages")
    os.makedirs(site, exist_ok=True)
    for w in sorted(os.listdir(wheels)):
        if w.endswith(".whl"):
            with zipfile.ZipFile(os.path.join(wheels, w)) as z:
                z.extractall(site)
    log(f"{len([w for w in os.listdir(wheels) if w.endswith('.whl')])} Pakete übernommen")

    # 3. rclone.exe
    rz = fetch(f"https://github.com/rclone/rclone/releases/download/v{RCLONE_VERSION}/rclone-v{RCLONE_VERSION}-windows-amd64.zip",
               os.path.join(cache, f"rclone-{RCLONE_VERSION}-windows-amd64.zip"))
    os.makedirs(os.path.join(top, "rclone"))
    with zipfile.ZipFile(rz) as z:
        for n in z.namelist():
            if n.endswith("/rclone.exe"):
                with z.open(n) as src, open(os.path.join(top, "rclone", "rclone.exe"), "wb") as f:
                    shutil.copyfileobj(src, f)
            elif n.endswith(("/README.txt", "/LICENSE")) and not n.endswith("/"):
                with z.open(n) as src, open(os.path.join(top, "rclone", os.path.basename(n)), "wb") as f:
                    shutil.copyfileobj(src, f)
    log(f"rclone {RCLONE_VERSION} übernommen")

    # 4. MirrorSync selbst (wie im Docker-Image: app/ plus Versionshinweise)
    shutil.copytree(os.path.join(ROOT, "app"), os.path.join(top, "app"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for n in os.listdir(ROOT):
        if n.startswith("CHANGELOG") and n.endswith(".md"):
            shutil.copy(os.path.join(ROOT, n), os.path.join(top, "app", n))
    for n in ("LICENSE",):
        if os.path.exists(os.path.join(ROOT, n)):
            shutil.copy(os.path.join(ROOT, n), top)

    # 5. Starter MirrorSync.exe (C, mit zig fuer Windows uebersetzt; Symbol und Versionsangaben aus der .rc-Datei)
    v = (version.split(".") + ["0", "0"])[:3]
    rc = open(os.path.join(WIN, "launcher.rc.in"), encoding="utf-8").read()
    for k, val in (("@V1@", v[0]), ("@V2@", v[1]), ("@V3@", v[2]), ("@VERSION@", version)):
        rc = rc.replace(k, val)
    bld = tempfile.mkdtemp(prefix="mswin-exe-")
    with open(os.path.join(bld, "launcher.rc"), "w", encoding="utf-8") as f:
        f.write(rc)
    shutil.copy(os.path.join(WIN, "mirrorsync.ico"), bld)
    cc = [sys.executable, "-m", "ziglang", "cc"] if not shutil.which("zig") else ["zig", "cc"]
    subprocess.check_call(cc + ["-target", "x86_64-windows-gnu", "-Os", "-s", "-municode", "-Wl,--subsystem,windows",
                                "-o", os.path.join(top, "MirrorSync.exe"), os.path.join(WIN, "launcher.c"), "launcher.rc"], cwd=bld)
    log("MirrorSync.exe gebaut")

    with open(os.path.join(top, "MirrorSync-Konsole.cmd"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write('@echo off\nset "MIRRORSYNC_HOME=%~dp0."\n"%~dp0python\\python.exe" "%~dp0app\\winmain.py" --console %*\npause\n')
    shutil.copy(os.path.join(WIN, "LIESMICH.txt"), os.path.join(top, "LIESMICH.txt"))
    shutil.copy(os.path.join(WIN, "README-Windows.txt"), os.path.join(top, "README.txt"))

    os.makedirs(out_dir, exist_ok=True)
    outs = []

    # 6. Installer (NSIS): Markierung installed.ini, ohne portable.txt
    if installer:
        mk = shutil.which("makensis")
        if not mk:
            raise SystemExit("makensis fehlt (NSIS). Linux: apt install nsis, Windows: https://nsis.sourceforge.io "
                             "- oder mit --no-installer nur das ZIP bauen.")
        with open(os.path.join(top, "installed.ini"), "w", encoding="utf-8", newline="\r\n") as f:
            f.write(f"; Markierung: MirrorSync wurde mit dem Installer installiert (Daten unter C:\\ProgramData\\MirrorSync).\n"
                    f"[MirrorSync]\nversion={version}\nedition=installed\n")
        setup = os.path.join(os.path.abspath(out_dir), f"MirrorSync-{version}-windows-installer.exe")
        cmd = [mk, "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSION={version}", f"-DSRCDIR={top}", f"-DOUTFILE={setup}",
               f"-DICON={os.path.join(WIN, 'mirrorsync.ico')}"]
        if os.path.exists(os.path.join(top, "LICENSE")):
            cmd.append(f"-DLICENSE={os.path.join(top, 'LICENSE')}")
        subprocess.check_call(cmd + [os.path.join(WIN, "installer.nsi")])
        os.remove(os.path.join(top, "installed.ini"))
        log(f"Installer: {setup} ({os.path.getsize(setup) // 1048576} MB)")
        outs.append(setup)

    # 7. Portables ZIP: Markierung portable.txt (Daten im Unterordner data neben MirrorSync.exe)
    shutil.copy(os.path.join(WIN, "portable.txt"), os.path.join(top, "portable.txt"))
    out = os.path.join(out_dir, f"MirrorSync-{version}-windows-portable.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for base, _dirs, files in os.walk(top):
            for fn in sorted(files):
                full = os.path.join(base, fn)
                z.write(full, os.path.relpath(full, stage).replace(os.sep, "/"))
    shutil.rmtree(stage, ignore_errors=True)
    shutil.rmtree(bld, ignore_errors=True)
    log(f"Portabel: {out} ({os.path.getsize(out) // 1048576} MB)")
    outs.append(out)
    return outs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--cache", default=os.path.join(ROOT, ".build-cache"))
    ap.add_argument("--no-installer", action="store_true", help="nur das portable ZIP bauen (ohne NSIS)")
    a = ap.parse_args()
    version = open(os.path.join(ROOT, "app", "VERSION"), encoding="utf-8").read().strip()
    build(a.out, a.cache, version, installer=not a.no_installer)


if __name__ == "__main__":
    main()
