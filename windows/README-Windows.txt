MirrorSync for Windows
======================

Two variants:
- Installer  MirrorSync-<version>-windows-installer.exe  one file that installs MirrorSync
- Portable   MirrorSync-<version>-windows-portable.zip        extract the folder and run, nothing is installed

Installer: double-click, choose the language, Next. Installs for all users to C:\Program Files\MirrorSync
(Windows asks for admin rights) with a Start menu entry, optional desktop icon and "Start with Windows".
Data lives in C:\ProgramData\MirrorSync for the whole PC (data of an earlier test version is copied over on first start). Run a newer installer to update (data is kept).
Uninstall: Windows Settings -> Apps -> MirrorSync (asks whether to delete the data as well).

Portable: extract the "MirrorSync" folder to a writable place, e.g. C:\MirrorSync or a USB stick (not
C:\Program Files, otherwise MirrorSync cannot update itself) and double-click MirrorSync.exe. Data lives in the
"data" subfolder next to MirrorSync.exe (portable.txt). On first start the settings of an earlier test version
are copied over once.

Both:
- The web interface opens in your browser (http://localhost:8080). On first use you create the admin account.
- The MirrorSync icon appears in the notification area: right-click for Open, Restart, Quit.
- Windows SmartScreen warns on first start because the files are not signed: "More info" -> "Run anyway".
- Start with Windows, reachable on the network and port: Settings -> Windows (also shows the variant).
- Schedules only run while MirrorSync is open (icon in the notification area).
- Local folders are drive paths such as C:/Users/you/Pictures or D:/Backup.
- Updates: Settings -> Updates. "On program start" can check for (and install) updates before tasks start.
- Troubleshooting: MirrorSync-Konsole.cmd starts with visible output. Log: <data>\logs\mirrorsync.log
