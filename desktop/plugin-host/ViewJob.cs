using Microsoft.Win32.SafeHandles;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

namespace PhotoMind.Isolation;

// One lazy Job per desktop, with room for the outgoing page while a new one
// mounts. The OS enforces both per-process and aggregate commit ceilings.
internal sealed class ViewJob : IDisposable
{
    internal const string Library = "PhotoMind.Isolation.dll";
    const DllImportSearchPath Search = DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32;
    [DefaultDllImportSearchPaths(Search)]
    [DllImport(Library, SetLastError = true)]
    static extern SafeFileHandle OpenBudget(int perMiB, int totalMiB, int count, int cpuRate, out bool cpuRejected);
    [DefaultDllImportSearchPaths(Search)]
    [DllImport(Library, SetLastError = true)]
    static extern bool InspectBudget(SafeFileHandle job, out int active, out ulong peak, out ulong largest);
    [DefaultDllImportSearchPaths(Search)]
    [DllImport(Library, CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    static extern SafeProcessHandle StartViewChecked(SafeFileHandle job, string app, StringBuilder command, string environment,
        out int pid, out int startupError, string cwd, nint package, SafePipeHandle channel, out nint rejection);

    readonly Lock sync = new();
    readonly HashSet<ViewProcess> sessions = [];
    SafeFileHandle? job;
    bool disposed;

    internal (int Count, ulong Peak, ulong Largest) Stats()
    {
        lock (sync)
        {
            if (job == null || disposed) return default;
            if (!InspectBudget(job, out int active, out ulong peak, out ulong largest)) throw new Win32Exception();
            return (active, peak, largest);
        }
    }

    internal void Finished(ViewProcess view) { lock (sync) sessions.Remove(view); }

    internal void Prepare(ViewProcess view)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            if (job == null)
            {
                var handle = OpenBudget(64, 192, 12, 2500, out _);
                if (handle.IsInvalid) throw new Win32Exception();
                job = handle;
            }
            sessions.Add(view);
        }
    }

    internal SafeProcessHandle Launch(ContainerLease box, SafePipeHandle client, out int pid, out int startupError, out nint rejection)
    {
        // No token, source, document, parent PATH or environment variables on the command line.
        var command = new StringBuilder($"\"{box.NativeImage}\" {client.DangerousGetHandle()}");
        string windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
        string env = $"LOCALAPPDATA={box.Folder}\0SystemRoot={windows}\0TEMP={box.Folder}\0TMP={box.Folder}\0\0";
        // SafeHandle pins the job across CreateProcess. Closing the controller never
        // blocks the window loop on the startup of a child.
        // CreateProcessW limits the initial working directory even for a fully
        // qualified extended-length executable. Never inherit the user's CWD.
        var process = StartViewChecked(job!, box.NativeImage, command, env, out pid, out startupError,
                                       Environment.SystemDirectory, box.Sid, client, out rejection);
        if (process.IsInvalid) throw new Win32Exception();
        return process;
    }

    public void Dispose()
    {
        ViewProcess[] pending;
        lock (sync)
        {
            if (disposed) return;
            disposed = true;
            job?.Dispose(); // KILL_ON_JOB_CLOSE includes workers still in startup.
            pending = [.. sessions];
        }
        // Called after the window closes. Bound shutdown even if the file system
        // is unavailable. Outstanding intents survive for the next desktop.
        if (pending.Length != 0)
            Task.WhenAll(pending.Select(view => view.Retire())).Wait(TimeSpan.FromSeconds(2));
    }
}
