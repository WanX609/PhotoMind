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

static int run_view(HANDLE pipe, int (*configure)(JSContext *, const char *), const char *locale,
                    int (*after_reply)(HANDLE, void *), void *arg) {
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
    if (configure && configure(ctx, locale)) return 8;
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
        if (after_reply) {
            int code = after_reply(pipe, arg);
            if (code) return code;
        }
    }
    JS_FreeValue(ctx, dispatch);
    JS_FreeContext(ctx);
    JS_FreeRuntime(rt);
    free(buf);
    return 0;
}
