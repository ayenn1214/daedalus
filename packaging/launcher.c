/* Daedalus.exe — starts Daedalus with the Python runtime installed beside it:
 *     <folder>\runtime\pythonw.exe -m daedalus [arguments]
 * Arguments pass through (a .daedalus file from Explorer, --fusion, --pdf …). Daedalus-cli.exe (built with
 * DAEDALUS_CONSOLE) uses python.exe and waits, so --check and the other text commands print to the console. */
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shlwapi.h>
#include <wchar.h>

#ifdef DAEDALUS_CONSOLE
#define PY L"python.exe"
#else
#define PY L"pythonw.exe"
#endif

static void fail(const wchar_t *msg) {
#ifdef DAEDALUS_CONSOLE
    fwprintf(stderr, L"%ls\n", msg);
#else
    MessageBoxW(NULL, msg, L"Daedalus", MB_OK | MB_ICONERROR);
#endif
}

#ifdef DAEDALUS_CONSOLE
int wmain(void)
#else
int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, PWSTR cmd, int show)
#endif
{
    wchar_t dir[MAX_PATH], py[MAX_PATH], msg[MAX_PATH + 200];
    DWORD n = GetModuleFileNameW(NULL, dir, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) { fail(L"Can't find where Daedalus is installed."); return 1; }
    PathRemoveFileSpecW(dir);
    if (swprintf(py, MAX_PATH, L"%ls\\runtime\\%ls", dir, PY) < 0 || GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES) {
        swprintf(msg, MAX_PATH + 200, L"Daedalus's Python runtime is missing:\n%ls\n\nReinstall Daedalus.", py);
        fail(msg);
        return 1;
    }
    const wchar_t *args = PathGetArgsW(GetCommandLineW());
    size_t len = wcslen(py) + wcslen(args) + 32;
    wchar_t *line = (wchar_t *)HeapAlloc(GetProcessHeap(), 0, len * sizeof(wchar_t));
    if (!line) return 1;
    swprintf(line, len, L"\"%ls\" -m daedalus %ls", py, args);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");      /* never mix in packages from a user Python */
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si);
    si.cb = sizeof si;
    ZeroMemory(&pi, sizeof pi);
    if (!CreateProcessW(py, line, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        swprintf(msg, MAX_PATH + 200, L"Daedalus couldn't start (error %lu).", GetLastError());
        fail(msg);
        return 1;
    }
    DWORD code = 0;
#ifdef DAEDALUS_CONSOLE
    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &code);
#endif
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)code;
}
