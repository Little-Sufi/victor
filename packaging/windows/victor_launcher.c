/*
 * VICTOR Sovereign AI Powerhouse - Native Windows PE32+ Launcher (victor.exe)
 * Cross-platform Windows executable entrypoint supporting GUI, CLI, Headless,
 * and standard stdio MCP server modes.
 */

#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif

#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static int file_exists_w(const wchar_t *path) {
    DWORD attr = GetFileAttributesW(path);
    return (attr != INVALID_FILE_ATTRIBUTES && !(attr & FILE_ATTRIBUTE_DIRECTORY));
}

static int has_stdio_flag(int argc, wchar_t **argv) {
    for (int i = 1; i < argc; i++) {
        if (wcscmp(argv[i], L"--cli") == 0 ||
            wcscmp(argv[i], L"--headless") == 0 ||
            wcscmp(argv[i], L"--mcp-server") == 0 ||
            wcscmp(argv[i], L"--help") == 0 ||
            wcscmp(argv[i], L"-h") == 0) {
            return 1;
        }
    }
    return 0;
}

int wmain(int argc, wchar_t **argv) {
    wchar_t exe_path[MAX_PATH * 2];
    if (!GetModuleFileNameW(NULL, exe_path, MAX_PATH * 2)) {
        return 1;
    }

    /* Resolve directory containing victor.exe */
    wchar_t base_dir[MAX_PATH * 2];
    wcscpy_s(base_dir, MAX_PATH * 2, exe_path);
    wchar_t *last_slash = wcsrchr(base_dir, L'\\');
    if (last_slash) {
        *last_slash = L'\0';
    }

    /* Check main.py in current dir or parent dist dir */
    wchar_t main_py[MAX_PATH * 2];
    _snwprintf_s(main_py, MAX_PATH * 2, _TRUNCATE, L"%ls\\main.py", base_dir);
    if (!file_exists_w(main_py)) {
        /* Try parent directory if located in dist\windows\ */
        wchar_t parent_dir[MAX_PATH * 2];
        wcscpy_s(parent_dir, MAX_PATH * 2, base_dir);
        for (int up = 0; up < 2; up++) {
            wchar_t *p = wcsrchr(parent_dir, L'\\');
            if (p) *p = L'\0';
            _snwprintf_s(main_py, MAX_PATH * 2, _TRUNCATE, L"%ls\\main.py", parent_dir);
            if (file_exists_w(main_py)) {
                wcscpy_s(base_dir, MAX_PATH * 2, parent_dir);
                break;
            }
        }
    }

    if (!file_exists_w(main_py)) {
        MessageBoxW(
            NULL,
            L"Could not locate main.py next to victor.exe.\n"
            L"Ensure victor.exe resides in your VICTOR installation directory.",
            L"VICTOR Launcher Error",
            MB_ICONERROR | MB_OK
        );
        return 2;
    }

    int console_mode = has_stdio_flag(argc, argv);
    if (console_mode) {
        AttachConsole(ATTACH_PARENT_PROCESS);
    }

    /* Locate preferred Python interpreter */
    wchar_t py_exe[MAX_PATH * 2] = L"";
    wchar_t candidate[MAX_PATH * 2];

    const wchar_t *candidates_gui[] = {
        L"%ls\\.venv\\Scripts\\pythonw.exe",
        L"%ls\\.victor_venv\\Scripts\\pythonw.exe",
        L"%ls\\.venv\\Scripts\\python.exe"
    };
    const wchar_t *candidates_cli[] = {
        L"%ls\\.venv\\Scripts\\python.exe",
        L"%ls\\.victor_venv\\Scripts\\python.exe"
    };

    const wchar_t **list = console_mode ? candidates_cli : candidates_gui;
    int count = console_mode ? 2 : 3;

    for (int i = 0; i < count; i++) {
        _snwprintf_s(candidate, MAX_PATH * 2, _TRUNCATE, list[i], base_dir);
        if (file_exists_w(candidate)) {
            wcscpy_s(py_exe, MAX_PATH * 2, candidate);
            break;
        }
    }

    if (py_exe[0] == L'\0') {
        wcscpy_s(py_exe, MAX_PATH * 2, console_mode ? L"python.exe" : L"pythonw.exe");
    }

    /* Build command line forwarding all arguments */
    wchar_t cmd_line[8192];
    _snwprintf_s(cmd_line, 8192, _TRUNCATE, L"\"%ls\" \"%ls\"", py_exe, main_py);
    for (int i = 1; i < argc; i++) {
        wcsncat_s(cmd_line, 8192, L" \"", _TRUNCATE);
        wcsncat_s(cmd_line, 8192, argv[i], _TRUNCATE);
        wcsncat_s(cmd_line, 8192, L"\"", _TRUNCATE);
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    if (console_mode) {
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
        si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
        si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    }

    DWORD flags = console_mode ? 0 : CREATE_NO_WINDOW;
    if (!CreateProcessW(
            NULL,
            cmd_line,
            NULL,
            NULL,
            console_mode ? TRUE : FALSE,
            flags,
            NULL,
            base_dir,
            &si,
            &pi)) {
        MessageBoxW(
            NULL,
            L"Failed to start VICTOR Python runtime.\n"
            L"Run install.ps1 in this folder to configure Python and dependencies.",
            L"VICTOR Startup Error",
            MB_ICONERROR | MB_OK
        );
        return 3;
    }

    if (console_mode) {
        WaitForSingleObject(pi.hProcess, INFINITE);
        DWORD exit_code = 0;
        GetExitCodeProcess(pi.hProcess, &exit_code);
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
        return (int)exit_code;
    }

    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 0;
}
