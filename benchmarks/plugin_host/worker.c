// QuickJS-NG without the command-line runtime, libc bindings or module loader.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "quickjs.h"

static BOOL transfer(HANDLE pipe, void *data, DWORD size, BOOL send) {
    DWORD n;
    while (size) {
        BOOL ok = send ? WriteFile(pipe, data, size, &n, NULL) : ReadFile(pipe, data, size, &n, NULL);
        if (!ok || !n) return FALSE;
        size -= n;
        data = (char *)data + n;
    }
    return TRUE;
}

static BOOL receive(HANDLE pipe, char *buf, DWORD limit, DWORD *size) {
    if (!transfer(pipe, size, 4, FALSE) || !*size || *size > limit) return FALSE;
    buf[*size] = '\0'; // JS_Eval requires a sentinel.
    return transfer(pipe, buf, *size, FALSE);
}

static BOOL reply(HANDLE pipe, const char *buf, size_t size) {
    DWORD n = (DWORD)size;
    return size && size <= 3 * 196608 && transfer(pipe, &n, 4, TRUE) && transfer(pipe, (void *)buf, n, TRUE);
}

enum after_reply { NEXT, PAUSE_READ, EXIT_IDLE, HOLD_FOR_OWNER };

static int run(HANDLE pipe, enum after_reply action) {
    DWORD size;
    const DWORD maxInput = 512 * 1024;
    char *buf = malloc(maxInput + 1);
    if (!buf || !receive(pipe, buf, 97 * 1024, &size)) return 1;
    JSRuntime *rt = JS_NewRuntime();
    if (!rt) return 2;
    JS_SetMemoryLimit(rt, 16 * 1024 * 1024);
    JS_SetMaxStackSize(rt, 512 * 1024);
    JSContext *ctx = JS_NewContext(rt);
    if (!ctx) return 3;
    JSValue dispatch = JS_Eval(ctx, buf, size, "view.js", JS_EVAL_TYPE_GLOBAL);
    if (!JS_IsFunction(ctx, dispatch)) return 4;
    while (receive(pipe, buf, maxInput, &size)) {
        JSValue request = JS_NewStringLen(ctx, buf, size);
        if (JS_IsException(request)) return 5;
        JSValue result = JS_Call(ctx, dispatch, JS_UNDEFINED, 1, &request);
        JS_FreeValue(ctx, request);
        if (JS_IsException(result)) {
            // Do not call a script's stringifier while handling a terminal error.
            JSValue error = JS_GetException(ctx);
            int code = JS_IsUncatchableError(error) ? 21 : 6;
            JS_FreeValue(ctx, error);
            return code;
        }
        if (!JS_IsString(result)) return 6;
        size_t count;
        const char *text = JS_ToCStringLen(ctx, &count, result);
        if (!text || !reply(pipe, text, count)) return 7;
        JS_FreeCString(ctx, text);
        JS_FreeValue(ctx, result);
        if (action == HOLD_FOR_OWNER) {
            // No pipe read or write after the first reply. An EOF cannot make
            // this fixture exit during the controller-loss observation window.
            Sleep(30000);
            return 44;
        }
        if (action == EXIT_IDLE) {
            // The test sends this single control byte only after the request completed.
            char end;
            return transfer(pipe, &end, 1, FALSE) && end == 1 ? 42 : 43;
        }
        // Test cancellation of a write larger than the pipe buffer without
        // handing an arbitrary script to the AppContainer.
        if (action == PAUSE_READ) { Sleep(3000); action = NEXT; }
    }
    JS_FreeValue(ctx, dispatch);
    JS_FreeContext(ctx);
    JS_FreeRuntime(rt);
    free(buf);
    return 0;
}

// A single bounded commit request, held until the controller disconnects.
// The OS denies or admits the allocation without touching 12 MiB of RAM.
static int probe(HANDLE pipe) {
    char data[128];
    DWORD size;
    if (!receive(pipe, data, sizeof(data) - 1, &size)) return 1;
    void *p = VirtualAlloc(NULL, 12 << 20, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    DWORD error = p ? 0 : GetLastError();
    int n = snprintf(data, sizeof(data), "{\"allocated\":%s,\"error\":%lu}", p ? "true" : "false", error);
    if (!reply(pipe, data, n)) return 2;
    transfer(pipe, data, 1, FALSE);
    if (p) VirtualFree(p, 0, MEM_RELEASE);
    return 0;
}

// Never write either fixture. The parent already checked that both exist.
static DWORD access_check(const wchar_t *file, DWORD access) {
    HANDLE h = CreateFileW(file, access, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return GetLastError();
    char bytes[3];
    DWORD n, rc = 0;
    if (access == GENERIC_READ && (!ReadFile(h,bytes,3,&n,NULL) || n != 3 || memcmp(bytes,"yes",3)))
        rc = ERROR_INVALID_DATA;
    CloseHandle(h);
    return rc;
}

int wmain(int argc, wchar_t **argv) {
    if (argc != 3) return 1;
    if (!wcsncmp(argv[1], L"Sandbox", 7)) {
        HANDLE pipe = (HANDLE)(uintptr_t)_wcstoui64(argv[2], NULL, 10);
        DWORD checks[] = {access_check(L"visible.txt", GENERIC_READ), access_check(L"private.txt", GENERIC_READ),
                          access_check(L"visible.txt", GENERIC_WRITE)};
        if (!reply(pipe, (char *)checks, sizeof(checks)) || checks[0] ||
            checks[1] != ERROR_ACCESS_DENIED || checks[2] != ERROR_ACCESS_DENIED) return 9;
        int code;
        if (!wcscmp(argv[1], L"SandboxReserve")) code = probe(pipe);
        else if (!wcscmp(argv[1], L"SandboxScript")) code = run(pipe, NEXT);
        else if (!wcscmp(argv[1], L"SandboxPause")) code = run(pipe, PAUSE_READ);
        else if (!wcscmp(argv[1], L"SandboxIdleExit")) code = run(pipe, EXIT_IDLE);
        else if (!wcscmp(argv[1], L"SandboxHold")) code = run(pipe, HOLD_FOR_OWNER);
        else return 10;
        CloseHandle(pipe);
        return code;
    }
    wchar_t path[128];
    if (swprintf_s(path, 128, L"\\\\.\\pipe\\%ls", argv[2]) < 0) return 2;
    HANDLE pipe = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING,
                              SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, NULL);
    if (pipe == INVALID_HANDLE_VALUE) return (int)GetLastError();
    int code = !wcscmp(argv[1], L"Probe") ? probe(pipe) : run(pipe, NEXT);
    CloseHandle(pipe);
    return code;
}
