// Only StartView's explicit sandbox path accepts a package SID and channel.
#include <stdlib.h>
#include <string.h>

static void *token_info(HANDLE token, TOKEN_INFORMATION_CLASS kind) {
    DWORD n = 0;
    GetTokenInformation(token, kind, NULL, 0, &n);
    if (!n || n > 65536) return NULL;
    void *data = calloc(1, n);
    if (data && GetTokenInformation(token, kind, data, n, &n)) return data;
    free(data);
    return NULL;
}

API DWORD ControllerLevel(void) {
    HANDLE token;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) return 0;
    TOKEN_MANDATORY_LABEL *label = token_info(token, TokenIntegrityLevel);
    CloseHandle(token);
    if (!label) return 0;
    PSID il = label->Label.Sid;
    DWORD level = *GetSidSubAuthority(il, *GetSidSubAuthorityCount(il) - 1);
    free(label);
    return level;
}

static BOOL verify_token(HANDLE process, PSID package) {
    HANDLE token = NULL, parent = NULL;
    if (!OpenProcessToken(process, TOKEN_QUERY, &token)) return FALSE;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &parent)) { CloseHandle(token); return FALSE; }
    DWORD *app = token_info(token, TokenIsAppContainer);
    TOKEN_APPCONTAINER_INFORMATION *id = token_info(token, TokenAppContainerSid);
    TOKEN_GROUPS *caps = token_info(token, TokenCapabilities);
    TOKEN_MANDATORY_LABEL *label = token_info(token, TokenIntegrityLevel);
    TOKEN_ELEVATION *elev = token_info(token, TokenElevation);
    TOKEN_USER *u = token_info(token, TokenUser), *owner = token_info(parent, TokenUser);
    TOKEN_PRIVILEGES *p = token_info(token, TokenPrivileges), *base = token_info(parent, TokenPrivileges);
    PROCESS_MITIGATION_CHILD_PROCESS_POLICY policy = {0};
    BOOL ok = FALSE;
    if (app && id && caps && label && elev && u && owner && p && base) {
        PSID il = label->Label.Sid;
        DWORD rid = *GetSidSubAuthority(il, *GetSidSubAuthorityCount(il)-1);
        BOOL matched = id->TokenAppContainer && EqualSid(id->TokenAppContainer, package);
        BOOL same = EqualSid(u->User.Sid, owner->User.Sid);
        DWORD extra = 0;
        for (DWORD i = 0; i < p->PrivilegeCount; ++i) {
            BOOL enabled = (p->Privileges[i].Attributes & SE_PRIVILEGE_ENABLED) != 0;
            BOOL inherited = FALSE;
            for (DWORD j = 0; j < base->PrivilegeCount; ++j) {
                if ((!enabled || (base->Privileges[j].Attributes & SE_PRIVILEGE_ENABLED)) &&
                    !memcmp(&p->Privileges[i].Luid, &base->Privileges[j].Luid, sizeof(LUID))) inherited = TRUE;
            }
            if (!inherited) ++extra;
        }
        ok = *app && matched && same && !caps->GroupCount && rid <= SECURITY_MANDATORY_LOW_RID &&
             !elev->TokenIsElevated && !extra &&
             GetProcessMitigationPolicy(process, ProcessChildProcessPolicy, &policy, sizeof(policy)) &&
             policy.NoChildProcessCreation;
    }
    free(app); free(id); free(caps); free(label); free(elev); free(u); free(owner); free(p); free(base);
    CloseHandle(token); CloseHandle(parent);
    return ok;
}

// Require a new directory, with the descriptor in force from the first open.
API BOOL CreateScratch(LPCWSTR dir, PSECURITY_DESCRIPTOR acl) {
    SECURITY_ATTRIBUTES sa = {sizeof(sa), acl, FALSE};
    return CreateDirectoryW(dir, &sa);
}

// The controller connects both endpoints. Only the client handle is inheritable.
// Byte reads and writes suffice. Do not grant FILE_CREATE_PIPE_INSTANCE.
API HANDLE LocalPipe(LPCWSTR name, PSECURITY_DESCRIPTOR acl, HANDLE *client) {
    SECURITY_ATTRIBUTES sa = {sizeof(sa), acl, FALSE};
    SECURITY_ATTRIBUTES inherit = {sizeof(inherit), NULL, TRUE};
    *client = INVALID_HANDLE_VALUE;
    HANDLE server = CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE | FILE_FLAG_OVERLAPPED,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1, 8192, 8192, 0, &sa);
    if (server == INVALID_HANDLE_VALUE) return server;
    *client = CreateFileW(name, FILE_READ_DATA | FILE_WRITE_DATA | SYNCHRONIZE, 0, &inherit, OPEN_EXISTING,
                          SECURITY_SQOS_PRESENT | SECURITY_ANONYMOUS, NULL);
    if (*client == INVALID_HANDLE_VALUE) {
        DWORD error = GetLastError();
        CloseHandle(server);
        SetLastError(error);
        return INVALID_HANDLE_VALUE;
    }
    return server;
}
