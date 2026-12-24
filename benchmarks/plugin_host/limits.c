// Tiny Windows boundary for the test controller. No plugin code or handles
// cross into the controller. Use the platform definitions of all job structs.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define API __declspec(dllexport)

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

API HANDLE OpenBudget(DWORD perMiB, DWORD totalMiB, DWORD count, DWORD cpuRate) {
    HANDLE job = CreateJobObjectW(NULL, NULL);
    if (!job) return NULL;
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_MEMORY |
        JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_ACTIVE_PROCESS | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    limits.BasicLimitInformation.ActiveProcessLimit = count;
    limits.ProcessMemoryLimit = (SIZE_T)perMiB << 20;
    limits.JobMemoryLimit = (SIZE_T)totalMiB << 20;
    if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits)) ||
        (cpuRate && !cap_cpu(job, cpuRate))) {
        DWORD error = GetLastError();
        CloseHandle(job);
        SetLastError(error);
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
API HANDLE StartMember(HANDLE job, LPCWSTR app, LPWSTR command, LPWSTR environment, DWORD *pid, DWORD *startupError) {
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(NULL, 2, 0, &size);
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
    BOOL initialized = InitializeProcThreadAttributeList(info.lpAttributeList, 2, 0, &size);
    BOOL created = initialized &&
        UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                  &job, sizeof(job), NULL, NULL) &&
        UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY,
                                  &policy, sizeof(policy), NULL, NULL) &&
        CreateProcessW(app, command, NULL, NULL, FALSE, flags, environment, NULL, &info.StartupInfo, &child);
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
    else if (!member) *startupError = ERROR_ACCESS_DENIED;
    else if (ResumeThread(child.hThread) != 1) *startupError = ERROR_INVALID_STATE;
    CloseHandle(child.hThread);
    *pid = child.dwProcessId;
    return child.hProcess;
}
