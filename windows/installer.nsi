; MirrorSync-Installer (seit 1.60.0): eine einzige Setup-exe, die MirrorSync fuer alle Benutzer des PCs installiert.
; Wird von windows/build_windows.py mit makensis gebaut (laeuft auch unter Linux: apt install nsis):
;   makensis -DVERSION=1.60.0 -DSRCDIR=<Ordner MirrorSync> -DOUTFILE=<setup.exe> -DICON=<mirrorsync.ico> installer.nsi
;
; - mit Administratorrechten nach C:\Program Files\MirrorSync, Startmenue fuer alle Benutzer, optional Desktop-Symbol
;   und Autostart (fuer alle Benutzer), Eintrag unter Windows-Einstellungen -> Apps (Deinstallation)
; - Daten fuer den ganzen PC unter C:\ProgramData\MirrorSync (Benutzer duerfen dort schreiben), bleiben bei Update und
;   (auf Wunsch) bei der Deinstallation erhalten
; - eine fruehere Installation im Benutzerprofil (fruehere Testversion) wird still entfernt, ihre Daten bleiben
; - erneut ausfuehren = aktualisieren; still mit /S (Desktop-Symbol und Autostart bleiben dabei wie sie sind)

Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel admin

!ifndef VERSION
  !error "VERSION fehlt (-DVERSION=1.2.3)"
!endif
!ifndef SRCDIR
  !error "SRCDIR fehlt (-DSRCDIR=Ordner mit MirrorSync.exe)"
!endif
!ifndef OUTFILE
  !define OUTFILE "MirrorSync-${VERSION}-windows-installer.exe"
!endif
!ifndef ICON
  !define ICON "mirrorsync.ico"
!endif

!define APP "MirrorSync"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\MirrorSync"
!define RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "Sections.nsh"
!include "x64.nsh"

Name "${APP} ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$PROGRAMFILES64\MirrorSync"
InstallDirRegKey HKLM "Software\MirrorSync" "InstallDir"
BrandingText "MirrorSync ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=0 "ProductName" "MirrorSync"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "FileDescription" "MirrorSync ${VERSION} Setup"
VIAddVersionKey /LANG=0 "CompanyName" "MirrorSync"
VIAddVersionKey /LANG=0 "LegalCopyright" "MIT License"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_LANGDLL_ALLLANGUAGES
!define MUI_LANGDLL_REGISTRY_ROOT HKLM
!define MUI_LANGDLL_REGISTRY_KEY "Software\MirrorSync"
!define MUI_LANGDLL_REGISTRY_VALUENAME "InstallerLanguage"
!define MUI_COMPONENTSPAGE_NODESC
!define MUI_FINISHPAGE_RUN "$INSTDIR\MirrorSync.exe"
!define MUI_FINISHPAGE_RUN_TEXT "$(RunNow)"

!insertmacro MUI_PAGE_WELCOME
!ifdef LICENSE
  !insertmacro MUI_PAGE_LICENSE "${LICENSE}"
!endif
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "German"
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Spanish"
!insertmacro MUI_LANGUAGE "French"
!insertmacro MUI_LANGUAGE "Italian"
!insertmacro MUI_RESERVEFILE_LANGDLL

LangString SecApp ${LANG_GERMAN} "MirrorSync (Programm, Python, rclone)"
LangString SecApp ${LANG_ENGLISH} "MirrorSync (program, Python, rclone)"
LangString SecApp ${LANG_SPANISH} "MirrorSync (programa, Python, rclone)"
LangString SecApp ${LANG_FRENCH} "MirrorSync (programme, Python, rclone)"
LangString SecApp ${LANG_ITALIAN} "MirrorSync (programma, Python, rclone)"
LangString SecMenu ${LANG_GERMAN} "Eintrag im Startmenü"
LangString SecMenu ${LANG_ENGLISH} "Start menu entry"
LangString SecMenu ${LANG_SPANISH} "Entrada en el menú Inicio"
LangString SecMenu ${LANG_FRENCH} "Entrée dans le menu Démarrer"
LangString SecMenu ${LANG_ITALIAN} "Voce nel menu Start"
LangString SecDesk ${LANG_GERMAN} "Symbol auf dem Desktop"
LangString SecDesk ${LANG_ENGLISH} "Desktop icon"
LangString SecDesk ${LANG_SPANISH} "Icono en el escritorio"
LangString SecDesk ${LANG_FRENCH} "Icône sur le bureau"
LangString SecDesk ${LANG_ITALIAN} "Icona sul desktop"
LangString SecAuto ${LANG_GERMAN} "Mit Windows starten (Zeitpläne laufen nur, solange MirrorSync läuft)"
LangString SecAuto ${LANG_ENGLISH} "Start with Windows (schedules only run while MirrorSync is running)"
LangString SecAuto ${LANG_SPANISH} "Iniciar con Windows (las programaciones solo se ejecutan mientras MirrorSync está abierto)"
LangString SecAuto ${LANG_FRENCH} "Démarrer avec Windows (les planifications ne tournent que si MirrorSync est ouvert)"
LangString SecAuto ${LANG_ITALIAN} "Avvia con Windows (le pianificazioni girano solo mentre MirrorSync è aperto)"
LangString RunNow ${LANG_GERMAN} "MirrorSync jetzt starten"
LangString RunNow ${LANG_ENGLISH} "Start MirrorSync now"
LangString RunNow ${LANG_SPANISH} "Iniciar MirrorSync ahora"
LangString RunNow ${LANG_FRENCH} "Lancer MirrorSync maintenant"
LangString RunNow ${LANG_ITALIAN} "Avvia MirrorSync ora"
LangString Console ${LANG_GERMAN} "MirrorSync (Konsole, Fehlersuche)"
LangString Console ${LANG_ENGLISH} "MirrorSync (console, troubleshooting)"
LangString Console ${LANG_SPANISH} "MirrorSync (consola, diagnóstico)"
LangString Console ${LANG_FRENCH} "MirrorSync (console, dépannage)"
LangString Console ${LANG_ITALIAN} "MirrorSync (console, diagnostica)"
LangString Uninst ${LANG_GERMAN} "MirrorSync deinstallieren"
LangString Uninst ${LANG_ENGLISH} "Uninstall MirrorSync"
LangString Uninst ${LANG_SPANISH} "Desinstalar MirrorSync"
LangString Uninst ${LANG_FRENCH} "Désinstaller MirrorSync"
LangString Uninst ${LANG_ITALIAN} "Disinstalla MirrorSync"
LangString Stopping ${LANG_GERMAN} "Beende laufendes MirrorSync …"
LangString Stopping ${LANG_ENGLISH} "Stopping running MirrorSync …"
LangString Stopping ${LANG_SPANISH} "Cerrando MirrorSync en ejecución …"
LangString Stopping ${LANG_FRENCH} "Arrêt de MirrorSync en cours …"
LangString Stopping ${LANG_ITALIAN} "Chiusura di MirrorSync in esecuzione …"
LangString DelData ${LANG_GERMAN} "Auch die Einstellungen, Aufgaben und Logs löschen?$\r$\n$\r$\n$APPDATA\MirrorSync$\r$\n$\r$\nNein = Daten behalten (z. B. für eine spätere Neuinstallation)."
LangString DelData ${LANG_ENGLISH} "Also delete settings, tasks and logs?$\r$\n$\r$\n$APPDATA\MirrorSync$\r$\n$\r$\nNo = keep the data (e.g. for a later reinstall)."
LangString DelData ${LANG_SPANISH} "¿Borrar también los ajustes, tareas y logs?$\r$\n$\r$\n$APPDATA\MirrorSync$\r$\n$\r$\nNo = conservar los datos (p. ej. para reinstalar más tarde)."
LangString DelData ${LANG_FRENCH} "Supprimer aussi les paramètres, tâches et logs ?$\r$\n$\r$\n$APPDATA\MirrorSync$\r$\n$\r$\nNon = garder les données (p. ex. pour une réinstallation)."
LangString DelData ${LANG_ITALIAN} "Eliminare anche impostazioni, attività e log?$\r$\n$\r$\n$APPDATA\MirrorSync$\r$\n$\r$\nNo = conservare i dati (ad es. per una reinstallazione)."
LangString OldUser ${LANG_GERMAN} "Entferne frühere Installation im Benutzerprofil (Daten bleiben) …"
LangString OldUser ${LANG_ENGLISH} "Removing earlier installation in the user profile (data is kept) …"
LangString OldUser ${LANG_SPANISH} "Quitando la instalación anterior en el perfil de usuario (los datos se conservan) …"
LangString OldUser ${LANG_FRENCH} "Suppression de l'ancienne installation dans le profil utilisateur (les données sont conservées) …"
LangString OldUser ${LANG_ITALIAN} "Rimozione della precedente installazione nel profilo utente (i dati restano) …"
LangString NotHere ${LANG_GERMAN} "In diesem Ordner liegt keine installierte MirrorSync-Version (installed.ini fehlt). Es wird nichts gelöscht."
LangString NotHere ${LANG_ENGLISH} "This folder does not contain an installed MirrorSync (installed.ini missing). Nothing is deleted."
LangString NotHere ${LANG_SPANISH} "En esta carpeta no hay un MirrorSync instalado (falta installed.ini). No se borra nada."
LangString NotHere ${LANG_FRENCH} "Ce dossier ne contient pas de MirrorSync installé (installed.ini manquant). Rien n'est supprimé."
LangString NotHere ${LANG_ITALIAN} "In questa cartella non c'è un MirrorSync installato (manca installed.ini). Non viene eliminato nulla."

; Laufende MirrorSync-Prozesse aus dem Programmordner beenden (pythonw/python mit winmain.py, rclone.exe)
!macro StopMirrorSync
  DetailPrint "$(Stopping)"
  nsExec::Exec `powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "Get-Process -Name pythonw,python,rclone -ErrorAction SilentlyContinue | Where-Object { $$_.Path -and $$_.Path.StartsWith('$INSTDIR\', [StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force -ErrorAction SilentlyContinue"`
  Pop $0
  Sleep 1500
!macroend

Section "!$(SecApp)" SEC_APP
  SectionIn RO
  SetShellVarContext all
  !insertmacro StopMirrorSync
  ; fruehere Installation im Benutzerprofil (Test-Build) still entfernen, ihre Daten bleiben (werden uebernommen)
  ReadRegStr $1 HKCU "${UNINST_KEY}" "InstallLocation"
  ${If} $1 != ""
  ${AndIf} ${FileExists} "$1\Uninstall.exe"
  ${AndIf} $1 != $INSTDIR
    DetailPrint "$(OldUser)"
    ExecWait '"$1\Uninstall.exe" /S _?=$1'
    Delete "$1\Uninstall.exe"
    RMDir "$1"
    DeleteRegKey HKCU "${UNINST_KEY}"
    DeleteRegKey HKCU "Software\MirrorSync"
  ${EndIf}
  DeleteRegValue HKLM "${RUN_KEY}" "MirrorSync"   ; SEC_AUTO setzt ihn wieder, falls gewaehlt
  ; alte Programmdateien entfernen (Daten liegen woanders), damit keine veralteten Dateien uebrig bleiben
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\rclone"
  SetOutPath "$INSTDIR"
  File /r "${SRCDIR}\*.*"
  Delete "$INSTDIR\portable.txt"
  ; Datenordner fuer alle Benutzer: C:\ProgramData\MirrorSync, Benutzer (S-1-5-32-545) duerfen aendern
  CreateDirectory "$APPDATA\MirrorSync"
  nsExec::Exec 'icacls "$APPDATA\MirrorSync" /grant *S-1-5-32-545:(OI)(CI)M /T /C /Q'
  Pop $0
  WriteRegStr HKLM "Software\MirrorSync" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "Software\MirrorSync" "Version" "${VERSION}"
  WriteRegStr HKLM "Software\MirrorSync" "DataDir" "$APPDATA\MirrorSync"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${UNINST_KEY}" "DisplayName" "MirrorSync"
  WriteRegStr HKLM "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINST_KEY}" "Publisher" "MirrorSync"
  WriteRegStr HKLM "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\MirrorSync.exe"
  WriteRegStr HKLM "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINST_KEY}" "URLInfoAbout" "https://github.com/DerMilderJoghurt/mirrorsync"
  WriteRegStr HKLM "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINST_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINST_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKLM "${UNINST_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "$(SecMenu)" SEC_MENU
  SetShellVarContext all
  CreateDirectory "$SMPROGRAMS\MirrorSync"
  CreateShortcut "$SMPROGRAMS\MirrorSync\MirrorSync.lnk" "$INSTDIR\MirrorSync.exe" "" "$INSTDIR\MirrorSync.exe" 0
  CreateShortcut "$SMPROGRAMS\MirrorSync\$(Console).lnk" "$INSTDIR\MirrorSync-Konsole.cmd" "" "$INSTDIR\MirrorSync.exe" 0
  CreateShortcut "$SMPROGRAMS\MirrorSync\$(Uninst).lnk" "$INSTDIR\Uninstall.exe"
SectionEnd

Section /o "$(SecDesk)" SEC_DESK
  SetShellVarContext all
  CreateShortcut "$DESKTOP\MirrorSync.lnk" "$INSTDIR\MirrorSync.exe" "" "$INSTDIR\MirrorSync.exe" 0
SectionEnd

Section "$(SecAuto)" SEC_AUTO
  ; fuer alle Benutzer bei der Anmeldung (laeuft trotzdem nur einmal pro PC, siehe winmain.py)
  WriteRegStr HKLM "${RUN_KEY}" "MirrorSync" '"$INSTDIR\MirrorSync.exe" --autostart'
SectionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "MirrorSync needs 64-bit Windows." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  !insertmacro MUI_LANGDLL_DISPLAY
  ; Update einer bestehenden Installation: Autostart und Desktop-Symbol so lassen, wie sie sind
  ReadRegStr $0 HKLM "Software\MirrorSync" "InstallDir"
  ${If} $0 != ""
    ReadRegStr $1 HKLM "${RUN_KEY}" "MirrorSync"
    ${If} $1 == ""
      !insertmacro UnselectSection ${SEC_AUTO}
    ${EndIf}
    SetShellVarContext all
    ${If} ${FileExists} "$DESKTOP\MirrorSync.lnk"
      !insertmacro SelectSection ${SEC_DESK}
    ${EndIf}
  ${EndIf}
FunctionEnd

Function un.onInit
  SetRegView 64
  !insertmacro MUI_UNGETLANGUAGE
FunctionEnd

Section "Uninstall"
  SetShellVarContext all
  ${IfNot} ${FileExists} "$INSTDIR\installed.ini"
    MessageBox MB_ICONSTOP "$(NotHere)" /SD IDOK
    Abort
  ${EndIf}
  !insertmacro StopMirrorSync
  DeleteRegValue HKLM "${RUN_KEY}" "MirrorSync"
  DeleteRegValue HKCU "${RUN_KEY}" "MirrorSync"
  Delete "$DESKTOP\MirrorSync.lnk"
  RMDir /r "$SMPROGRAMS\MirrorSync"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\rclone"
  Delete "$INSTDIR\MirrorSync.exe"
  Delete "$INSTDIR\MirrorSync-Konsole.cmd"
  Delete "$INSTDIR\LIESMICH.txt"
  Delete "$INSTDIR\README.txt"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\installed.ini"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKLM "${UNINST_KEY}"
  DeleteRegValue HKLM "Software\MirrorSync" "InstallDir"
  DeleteRegValue HKLM "Software\MirrorSync" "Version"
  DeleteRegValue HKLM "Software\MirrorSync" "DataDir"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "$(DelData)" /SD IDNO IDNO keep
    RMDir /r "$APPDATA\MirrorSync"
  keep:
  DeleteRegKey /ifempty HKLM "Software\MirrorSync"
SectionEnd
