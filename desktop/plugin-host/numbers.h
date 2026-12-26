// The published views use default decimal formatting, with at most one
// explicit locale. The system ICU version determines the CLDR data.
#pragma once
#include <icu.h>

// A collaboration frame can format 256 layer counts. Keep one lazy formatter
// per view, owned by the function so replacing it also releases the cache.
typedef struct {
    char fallback[ULOC_FULLNAME_CAPACITY], active[LOCALE_NAME_MAX_LENGTH];
    UNumberFormatter *formatter;
    UFormattedNumber *result;
} NumberCache;

static void free_numbers(JSRuntime *rt, JSValueConst owner) {
    NumberCache *cache = JS_GetOpaque(owner, JS_GetClassID(owner));
    if (!cache) return;
    unumf_closeResult(cache->result);
    unumf_close(cache->formatter);
    js_free_rt(rt, cache);
}

static int number_locale(const char *tag, size_t length, char *id, int browser_default) {
    if (length < 2 || length >= LOCALE_NAME_MAX_LENGTH) return -1;
    UErrorCode error = U_ZERO_ERROR;
    int32_t parsed = 0;
    char requested[ULOC_FULLNAME_CAPACITY];
    int32_t size = uloc_forLanguageTag(tag, requested, sizeof(requested), &parsed, &error);
    // A WebView language can carry unrelated preferences (calendar, collation).
    // Only this implicit default is normalized. Do not silently ignore options
    // supplied explicitly by a script.
    if (U_FAILURE(error) || parsed != (int32_t)length || size <= 0 ||
        size >= ULOC_FULLNAME_CAPACITY) return -1;
    char *keywords = strchr(requested, '@');
    if (keywords) {
        if (!browser_default) return -1;
        *keywords = 0;
    }
    // Only pass installed IDs to ICU's resource cache. Arbitrary tags would
    // grow it without bound, and unknown languages could select the OS default.
    UEnumeration *available = ures_openAvailableLocales(NULL, &error);
    if (!available) return -1;
    const char *one = requested;
    UAcceptResult match = ULOC_ACCEPT_FAILED;
    size = uloc_acceptLanguage(id, ULOC_FULLNAME_CAPACITY, &match, &one, 1, available, &error);
    uenum_close(available);
    if (U_FAILURE(error) || size >= ULOC_FULLNAME_CAPACITY) return -1;
    return match != ULOC_ACCEPT_FAILED;
}

static int number_formatter(NumberCache *cache, const char *tag, size_t bytes) {
    if (bytes >= LOCALE_NAME_MAX_LENGTH || memchr(tag, 0, bytes)) return -1;
    if (cache->formatter && !strcmp(tag, cache->active)) return 0;
    char id[ULOC_FULLNAME_CAPACITY];
    int matched = bytes ? number_locale(tag, bytes, id, 0) : 0;
    if (matched < 0) return -1;
    UErrorCode error = U_ZERO_ERROR;
    const char *selected = matched ? id : cache->fallback;
    UNumberFormatter *fmt = unumf_openForSkeletonAndLocale(
        u".### rounding-mode-half-up", -1, *selected ? selected : NULL, &error);
    if (!fmt || U_FAILURE(error)) {
        unumf_close(fmt);
        return -1;
    }
    unumf_close(cache->formatter);
    cache->formatter = fmt;
    memcpy(cache->active, tag, bytes + 1);
    return 0;
}

static JSValue localized_number(JSContext *ctx, JSValueConst self, int argc,
                                JSValueConst *argv, int magic, JSValueConst *data) {
    (void)magic;
    // The original valueOf unboxes Number objects without invoking plugin code.
    JSValue number = JS_Call(ctx, data[0], self, 0, NULL);
    if (JS_IsException(number)) return JS_EXCEPTION;
    double value;
    int rc = JS_ToFloat64(ctx, &value, number);
    JS_FreeValue(ctx, number);
    if (rc < 0) return JS_EXCEPTION;
    if (argc > 1 && !JS_IsUndefined(argv[1]))
        return JS_ThrowTypeError(ctx, "Number formatting options are unsupported");

    NumberCache *cache = JS_GetOpaque(data[1], JS_GetClassID(data[1]));
    if (argc && !JS_IsUndefined(argv[0])) {
        if (!JS_IsString(argv[0])) return JS_ThrowTypeError(ctx, "Expected one locale string");
        int64_t length;
        if (JS_GetLength(ctx, argv[0], &length) < 0) return JS_EXCEPTION;
        if (length < 2 || length >= LOCALE_NAME_MAX_LENGTH)
            return JS_ThrowRangeError(ctx, "Invalid locale length");
        size_t bytes;
        const char *tag = JS_ToCStringLen(ctx, &bytes, argv[0]);
        if (!tag) return JS_EXCEPTION;
        rc = number_formatter(cache, tag, bytes);
        JS_FreeCString(ctx, tag);
    } else rc = number_formatter(cache, "", 0);
    if (rc < 0) return JS_ThrowRangeError(ctx, "Invalid or unsupported locale");

    UErrorCode error = U_ZERO_ERROR;
    if (!cache->result) cache->result = unumf_openResult(&error);
    if (!cache->result) return JS_ThrowInternalError(ctx, "Number formatting failed");
    UChar text[1024]; // At most 309 integer digits, grouping, sign and fraction.
    unumf_formatDouble(cache->formatter, value, cache->result, &error);
    int32_t count = unumf_resultToString(cache->result, text, _countof(text), &error);
    if (U_FAILURE(error)) return JS_ThrowInternalError(ctx, "Number formatting failed");
    return JS_NewStringUTF16(ctx, text, count);
}

static int install_numbers(JSContext *ctx, const char *locale) {
    JSRuntime *rt = JS_GetRuntime(ctx);
    JSClassID class_id = 0;
    const JSClassDef def = { "NumberCache", free_numbers };
    JS_NewClassID(rt, &class_id);
    if (JS_NewClass(rt, class_id, &def) < 0) return -1;
    JSValue owner = JS_NewObjectClass(ctx, class_id);
    if (JS_IsException(owner)) return -1;
    NumberCache *cache = js_mallocz(ctx, sizeof(*cache));
    if (!cache || JS_SetOpaque(owner, cache) < 0) {
        js_free(ctx, cache);
        JS_FreeValue(ctx, owner);
        return -1;
    }
    // A newer WebView can know a region the OS ICU does not. Leave the
    // formatter on the system default rather than failing the entire view.
    if (!locale || number_locale(locale, strlen(locale), cache->fallback, 1) != 1)
        cache->fallback[0] = 0;
    JSValue proto = JS_GetPrototype(ctx, JS_NewInt32(ctx, 0));
    JSValue data[] = {JS_GetPropertyStr(ctx, proto, "valueOf"), owner};
    int rc = -1;
    if (JS_IsFunction(ctx, data[0])) {
        JSValue fn = JS_NewCFunctionData2(ctx, localized_number, "toLocaleString", 0, 0, 2, data);
        if (!JS_IsException(fn) && JS_DefinePropertyValueStr(ctx, proto, "toLocaleString", fn,
                JS_PROP_WRITABLE | JS_PROP_CONFIGURABLE) > 0) rc = 0;
    }
    JS_FreeValue(ctx, data[0]);
    JS_FreeValue(ctx, data[1]);
    JS_FreeValue(ctx, proto);
    return rc;
}
