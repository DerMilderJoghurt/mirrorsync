/* MirrorSync.exe: kleiner Starter fuer die Windows-Version (seit 1.60.0).
 * Startet python\pythonw.exe app\winmain.py aus dem eigenen Ordner (ohne Konsolenfenster) und beendet sich sofort,
 * damit ein Update die Datei austauschen kann. Alle Argumente werden weitergereicht (--autostart, --after-update ...). */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    (void)inst; (void)prev; (void)show;
    wchar_t dir[MAX_PATH * 2];
    DWORD n = GetModuleFileNameW(NULL, dir, MAX_PATH * 2);
    if (n == 0 || n >= MAX_PATH * 2) return 1;
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    wchar_t py[MAX_PATH * 2 + 40], line[8192];
    _snwprintf(py, MAX_PATH * 2 + 40, L"%ls\\python\\pythonw.exe", dir);
    if (GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"python\\pythonw.exe fehlt. Bitte das MirrorSync-Paket vollständig entpacken.",
                    L"MirrorSync", MB_ICONERROR);
        return 2;
    }
    _snwprintf(line, 8192, L"\"%ls\" \"%ls\\app\\winmain.py\" %ls", py, dir, args ? args : L"");
    SetEnvironmentVariableW(L"MIRRORSYNC_HOME", dir);
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", NULL);
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));
    if (!CreateProcessW(NULL, line, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, dir, &si, &pi)) {
        wchar_t msg[600];
        _snwprintf(msg, 600, L"MirrorSync konnte nicht gestartet werden (Fehler %lu).", GetLastError());
        MessageBoxW(NULL, msg, L"MirrorSync", MB_ICONERROR);
        return 3;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
