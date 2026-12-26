// The shipping entry point has no alternate, less restricted launch path.
#include "launch.h"

API HANDLE StartViewChecked(HANDLE job, LPCWSTR app, LPWSTR command, LPWSTR environment, DWORD *pid,
                            DWORD *startupError, LPCWSTR cwd, PSID package, HANDLE channel, const char **rejection) {
    if (!job || !package || !channel || !cwd) {
        SetLastError(ERROR_INVALID_PARAMETER);
        return NULL;
    }
    BOOL attempted;
    return launch(job, NULL, app, command, environment, pid, startupError, &attempted, cwd, package, channel, rejection);
}
