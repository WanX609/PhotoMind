// Windows boundary for the test controller. No plugin code runs here.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define API __declspec(dllexport)

#include "sandbox.h"

// Rate is in units of 1/10000 of the parent allocation. Zero omits the
// optional policy. A requested policy must be set and read back before launch.
static BOOL cap_cpu(HANDLE job, DWORD rate) {
    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION cpu = {0}, actual;
    cpu.ControlFlags = JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP;
    cpu.CpuRate = rate;
    if (!SetInformationJobObject(job, JobObjectCpuRateControlInformation, &cpu, sizeof(cpu)) ||
        !QueryInformationJobObject(job, JobObjectCpuRateControlInformation, &actual, sizeof(actual), NULL))
        return FALSE;
    if (actual.ControlFlags == cpu.ControlFlags && actual.CpuRate == rate) return TRUE;
    SetLastError(ERROR_INVALID_DATA);
    return FALSE;
}

API HANDLE OpenBudget(DWORD perMiB, DWORD totalMiB, DWORD count, DWORD cpuRate, BOOL *cpuRejected) {
    *cpuRejected = FALSE;
    HANDLE job = CreateJobObjectW(NULL, NULL);
    if (!job) return NULL;
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_MEMORY |
        JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_ACTIVE_PROCESS | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    limits.BasicLimitInformation.ActiveProcessLimit = count;
    limits.ProcessMemoryLimit = (SIZE_T)perMiB << 20;
    limits.JobMemoryLimit = (SIZE_T)totalMiB << 20;
    BOOL configured = SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits));
    if (configured && cpuRate) {
        configured = cap_cpu(job, cpuRate);
        *cpuRejected = !configured;
    }
    if (!configured) {
        DWORD error = GetLastError();
        CloseHandle(job);
        SetLastError(error);
        return NULL;
    }
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION applied;
    if (!QueryInformationJobObject(job, JobObjectExtendedLimitInformation, &applied, sizeof(applied), NULL) ||
        (applied.BasicLimitInformation.LimitFlags & limits.BasicLimitInformation.LimitFlags)
            != limits.BasicLimitInformation.LimitFlags ||
        applied.BasicLimitInformation.ActiveProcessLimit != count ||
        applied.ProcessMemoryLimit != limits.ProcessMemoryLimit || applied.JobMemoryLimit != limits.JobMemoryLimit) {
        CloseHandle(job);
        SetLastError(ERROR_INVALID_DATA);
        return NULL;
    }
    return job;
}

API BOOL InspectBudget(HANDLE job, DWORD *active, SIZE_T *peak, SIZE_T *largest) {
    JOBOBJECT_BASIC_ACCOUNTING_INFORMATION stats;
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits;
    if (!QueryInformationJobObject(job, JobObjectBasicAccountingInformation, &stats, sizeof(stats), NULL) ||
        !QueryInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits), NULL))
        return FALSE;
    *active = stats.ActiveProcesses;
    *peak = limits.PeakJobMemoryUsed;
    *largest = limits.PeakProcessMemoryUsed;
    return TRUE;
}

API DWORD FreeMiB(void) {
    MEMORYSTATUSEX info = {sizeof(info)};
    return GlobalMemoryStatusEx(&info) ? (DWORD)(info.ullAvailPhys >> 20) : 0;
}

// Windows assigns the job during creation, even if our controller exits
// before ResumeThread. Never retry without the job or inherited restrictions.
API HANDLE StartView(HANDLE job, HANDLE outer, LPCWSTR app, LPWSTR command, LPWSTR environment,
                     DWORD *pid, DWORD *startupError, BOOL *creationAttempted,
                     LPCWSTR cwd, PSID package, HANDLE channel) {
    *creationAttempted = FALSE;
    if (!!cwd != !!package || !!channel != !!package || channel == INVALID_HANDLE_VALUE) {
        SetLastError(ERROR_INVALID_PARAMETER);
        return NULL;
    }
    SIZE_T size = 0;
    DWORD count = package ? 4 : 2;
    InitializeProcThreadAttributeList(NULL, count, 0, &size);
    if (!size) return NULL;
    STARTUPINFOEXW info = {0};
    info.StartupInfo.cb = sizeof(info);
    info.lpAttributeList = HeapAlloc(GetProcessHeap(), 0, size);
    if (!info.lpAttributeList) {
        SetLastError(ERROR_NOT_ENOUGH_MEMORY);
        return NULL;
    }
    PROCESS_INFORMATION child = {0};
    DWORD policy = PROCESS_CREATION_CHILD_PROCESS_RESTRICTED;
    // A detached process needs no hidden console and no console host child.
    DWORD flags = EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | DETACHED_PROCESS | CREATE_UNICODE_ENVIRONMENT;
    SECURITY_CAPABILITIES caps = {0};
    caps.AppContainerSid = package;
    // The nested fixture also exercises an active process ceiling above our own.
    HANDLE jobs[2] = {outer, job};
    BOOL initialized = InitializeProcThreadAttributeList(info.lpAttributeList, count, 0, &size);
    *creationAttempted = initialized &&
        UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                  outer ? jobs : &jobs[1], outer ? sizeof(jobs) : sizeof(HANDLE), NULL, NULL) &&
        UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY,
                                  &policy, sizeof(policy), NULL, NULL) &&
        (!package ||
            (UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
                                       &caps, sizeof(caps), NULL, NULL) &&
             UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                       &channel, sizeof(channel), NULL, NULL)));
    BOOL created = *creationAttempted &&
        CreateProcessW(app, command, NULL, NULL, package != NULL, flags, environment, cwd, &info.StartupInfo, &child);
    DWORD error = GetLastError();
    if (initialized) DeleteProcThreadAttributeList(info.lpAttributeList);
    HeapFree(GetProcessHeap(), 0, info.lpAttributeList);
    if (!created) {
        SetLastError(error);
        return NULL;
    }
    // Once created, always return ownership. A suspended child that failed
    // verification or resume must go through the same retryable exit path.
    BOOL member = FALSE;
    *startupError = ERROR_SUCCESS;
    if (!IsProcessInJob(child.hProcess, job, &member)) *startupError = GetLastError();
    else if (!member || (outer && (!IsProcessInJob(child.hProcess, outer, &member) || !member)) ||
             (package && !verify_token(child.hProcess, package))) *startupError = ERROR_ACCESS_DENIED;
    else if (ResumeThread(child.hThread) != 1) *startupError = ERROR_INVALID_STATE;
    CloseHandle(child.hThread);
    *pid = child.dwProcessId;
    return child.hProcess;
}
