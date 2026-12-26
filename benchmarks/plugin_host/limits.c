// Test-only entry points share the production limits and token checks.
#include "../../desktop/plugin-host/launch.h"

API DWORD FreeMiB(void) {
    MEMORYSTATUSEX info = {sizeof(info)};
    return GlobalMemoryStatusEx(&info) ? (DWORD)(info.ullAvailPhys >> 20) : 0;
}

API HANDLE StartView(HANDLE job, HANDLE outer, LPCWSTR app, LPWSTR command, LPWSTR environment,
                     DWORD *pid, DWORD *startupError, BOOL *creationAttempted,
                     LPCWSTR cwd, PSID package, HANDLE channel) {
    const char *rejection;
    return launch(job, outer, app, command, environment, pid, startupError, creationAttempted, cwd, package, channel, &rejection);
}
