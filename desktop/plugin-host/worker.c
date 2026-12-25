// A script has no filesystem, browser, module, host callback or IPC API.
// The controller passes a single connected handle and three bounded frame types.
#include "engine.h"
#include "numbers.h"

int wmain(int argc, wchar_t **argv) {
    if (argc != 2) return 1;
    wchar_t *end;
    HANDLE pipe = (HANDLE)(uintptr_t)_wcstoui64(argv[1], &end, 10);
    if (!pipe || *end || GetFileType(pipe) != FILE_TYPE_PIPE) return 1;
    char locale[LOCALE_NAME_MAX_LENGTH];
    DWORD size;
    if (!reply(pipe, "PMV1", 4) || !receive(pipe, locale, sizeof(locale) - 1, &size) ||
        strlen(locale) != size) return 1;
    int result = run_view(pipe, install_numbers, locale, NULL, NULL);
    CloseHandle(pipe);
    return result;
}
