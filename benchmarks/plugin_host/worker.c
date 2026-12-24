// QuickJS-NG without the command-line runtime, libc bindings or module loader.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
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

static int run(HANDLE pipe) {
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
        if (!JS_IsString(result)) return 6;
        size_t count;
        const char *text = JS_ToCStringLen(ctx, &count, result);
        if (!text || !reply(pipe, text, count)) return 7;
        JS_FreeCString(ctx, text);
        JS_FreeValue(ctx, result);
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

int wmain(int argc, wchar_t **argv) {
    if (argc != 3) return 1;
    wchar_t path[128];
    if (swprintf_s(path, 128, L"\\\\.\\pipe\\%ls", argv[2]) < 0) return 2;
    HANDLE pipe = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING,
                              SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, NULL);
    if (pipe == INVALID_HANDLE_VALUE) return (int)GetLastError();
    int code = !wcscmp(argv[1], L"Probe") ? probe(pipe) : run(pipe);
    CloseHandle(pipe);
    return code;
}
