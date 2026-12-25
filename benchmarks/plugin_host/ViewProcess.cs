using Microsoft.Win32.SafeHandles;
using System.Buffers;
using System.Buffers.Binary;
using System.ComponentModel;
using System.Diagnostics;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

namespace HostProbe;

internal enum Child { QuickJS, Jint, Probe, Fault, Sandbox }
internal enum SandboxMode { Script, Reserve, Pause, IdleExit, Hold }
internal sealed class CpuRejected(int code) : Win32Exception(code);
internal sealed class LaunchRejected(int code) : Win32Exception(code);

// One job per test group. Nothing native is opened for disabled/hidden views.
internal sealed class Budget(int perMiB, int totalMiB, int count = 6, int cpuRate = 0,
                             Budget? outer = null) : IDisposable
{
    [DllImport("limits", SetLastError = true)]
    static extern SafeFileHandle OpenBudget(int perMiB, int totalMiB, int count, int cpuRate, out bool cpuRejected);
    [DllImport("limits", SetLastError = true)]
    static extern bool InspectBudget(SafeFileHandle job, out int active, out ulong peak, out ulong largest);
    [DllImport("limits", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    static extern SafeProcessHandle StartView(SafeFileHandle job, SafeFileHandle parent,
                                                string app, StringBuilder command,
                                                string environment, out int pid, out int startupError,
                                                out bool creationAttempted, string? cwd, nint package, nint channel);
    [DllImport("limits")]
    internal static extern int FreeMiB();

    readonly Lazy<SafeFileHandle> job = new(() =>
    {
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(perMiB);
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(totalMiB);
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(count);
        ArgumentOutOfRangeException.ThrowIfNegative(cpuRate);
        var handle = OpenBudget(perMiB, totalMiB, count, cpuRate, out bool cpuRejected);
        int error = Marshal.GetLastPInvokeError();
        if (handle.IsInvalid) throw cpuRejected ? new CpuRejected(error) : new Win32Exception(error);
        return handle;
    });

    static readonly SafeFileHandle NoParent = new(0, ownsHandle:false);

    SafeFileHandle Handle()
    {
        lock (job)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            return job.Value;
        }
    }

    // Reject an unavailable outer Job or a bad budget before staging any files.
    internal void Prepare()
    {
        outer?.Handle();
        Handle();
    }

    bool disposed;
    public bool Created => job.IsValueCreated;
    public (int Active, ulong Peak, ulong Largest) Stats()
    {
        if (!Created) return (0, 0, 0);
        if (!InspectBudget(job.Value, out int active, out ulong peak, out ulong largest)) throw new Win32Exception();
        return (active, peak, largest);
    }

    internal SafeProcessHandle Launch(Child kind, string pipe, out int pid, out int startupError,
                                      Sandbox? box, SafePipeHandle? client, SandboxMode mode)
    {
        if ((kind == Child.Sandbox) != (box != null) || (box == null && mode != SandboxMode.Script) ||
            (box != null && (box.Sid == 0 || client is not { IsInvalid: false })))
            throw new InvalidOperationException("incomplete sandbox");
        // Use the same dotnet host even when the SDK lives in a private
        // test directory. No PATH or DOTNET_ROOT lookup in the child.
        bool native = kind is Child.QuickJS or Child.Probe or Child.Sandbox;
        string exe = native ? box?.Image ?? Path.Join(AppContext.BaseDirectory, "worker.exe")
                            : Environment.ProcessPath ?? throw new InvalidOperationException("dotnet host");
        string target = native ? "" : $" \"{typeof(Program).Assembly.Location}\"";
        nint channel = client?.DangerousGetHandle() ?? 0;
        string args = box == null ? $"{kind} {pipe}" : $"Sandbox{mode} {channel}";
        var command = new StringBuilder($"\"{exe}\"{target} {args}");
        // Do not forward the controller's environment or startup hooks.
        string env = $"SystemRoot={Environment.GetFolderPath(Environment.SpecialFolder.Windows)}\0\0";
        if (box != null)
            env = $"LOCALAPPDATA={box.Folder}\0{env[..^1]}TEMP={box.Folder}\0TMP={box.Folder}\0\0";
        var process = StartView(Handle(), outer?.Handle() ?? NoParent, exe, command, env, out pid, out startupError,
                                  out bool attempted, box?.Folder, box?.Sid ?? 0, channel);
        int error = Marshal.GetLastPInvokeError();
        GC.KeepAlive(client);
        if (!process.IsInvalid) return process;
        if (!attempted) throw new Win32Exception(error);
        if (box != null) Console.Error.WriteLine($"launch_rejected={box.Name} win32={error}");
        throw new LaunchRejected(error);
    }

    public void Dispose()
    {
        lock (job)
        {
            disposed = true;
            if (Created) job.Value.Dispose();
        }
    }
}

internal static class Wire
{
    internal const int Input = 512 * 1024, Source = 97 * 1024, MaxChars = 196608;
    internal static readonly UTF8Encoding Utf8 = new(false, true);

    internal static async Task Send(Stream pipe, ReadOnlyMemory<byte> data, int limit, CancellationToken token,
                                    Action? pending = null)
    {
        if (data.Length == 0 || data.Length > limit) throw new InvalidDataException("outbound length");
        var header = new byte[4];
        BinaryPrimitives.WriteInt32LittleEndian(header, data.Length);
        await pipe.WriteAsync(header, token);
        var body = pipe.WriteAsync(data, token);
        if (!body.IsCompleted) pending?.Invoke();
        await body;
    }

    internal static async Task<byte[]> Receive(Stream pipe, int limit, CancellationToken token)
    {
        var header = new byte[4];
        await pipe.ReadExactlyAsync(header, token);
        int length = BinaryPrimitives.ReadInt32LittleEndian(header);
        if (length < 1 || length > limit) throw new InvalidDataException("inbound length");
        var bytes = new byte[length];
        await pipe.ReadExactlyAsync(bytes, token);
        return bytes;
    }
}

// The desktop keeps permissions, UI validation and coalescing. Each controller
// sends at most one request to its private process. Dropping a session retires
// its channel, even if a replacement starts with the same serial number.
internal sealed class ViewProcess(Budget budget, Child kind, string source, int maxChars = Wire.MaxChars) : IAsyncDisposable
{
    [DllImport("kernel32", SetLastError = true)]
    static extern bool GetNamedPipeClientProcessId(SafePipeHandle pipe, out int pid);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool TerminateProcess(SafeProcessHandle process, uint code);
    [DllImport("kernel32", SetLastError = true)]
    static extern uint WaitForSingleObject(SafeProcessHandle process, uint milliseconds);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool GetExitCodeProcess(SafeProcessHandle process, out uint code);

    // Observe the actual process object. No polling, PID lookup or per-view waiting thread.
    [DllImport("kernel32", SetLastError = true)]
    static extern bool DuplicateHandle(nint from, SafeProcessHandle source, nint to, out SafeWaitHandle result,
                                       uint access, bool inheritable, uint options);

    sealed class ExitSignal : WaitHandle
    {
        internal ExitSignal(SafeProcessHandle process)
        {
            const uint Synchronize = 0x100000;
            if (!DuplicateHandle(-1, process, -1, out var handle, Synchronize, false, 0)) throw new Win32Exception();
            SafeWaitHandle = handle;
        }
    }

    readonly CancellationTokenSource closed = new();
    readonly object delivery = new();
    readonly object lifecycle = new();
    NamedPipeServerStream? pipe;
    Sandbox? box;
    internal SandboxMode Mode { get; init; }
    internal string? Name => box?.Name;
    internal bool Verified { get; private set; }
    internal uint? ExitCode { get; private set; }
    volatile bool peerClosed;
    internal Action? AfterCreate { get; init; }
    internal Action? PendingSecondWrite { get; init; }
    internal Func<Task>? BeforeStart { get; init; }
    internal Func<Task>? BeforeCancel { get; init; }
    internal Action? AfterDelete { get; init; }
    internal Func<Task>? BeforeDelivery { get; init; }
    internal int WritesCompleted { get; private set; }
    internal int ReadsStarted { get; private set; }
    internal Task ObservedExit { get; private set; } = Task.CompletedTask;
    internal bool OwnsProfile => box?.Sid is not (null or 0);
    SafeProcessHandle? process;
    int serial;
    bool busy, retired, exited;
    volatile bool cleaned;
    public int Pid { get; private set; }
    public bool Retired { get { lock (delivery) return retired; } }
    public bool ExitConfirmed { get; private set; }
    internal int RequestBytes { get; private set; }
    internal int ReplyBytes { get; private set; }

    // Monotonic timestamps on the activation path only. Each interval belongs
    // to one view, concurrent views must not be summed to get elapsed time.
    long enqueued, entered, prepared, launched, connected, finished;
    internal object Activation()
    {
        static double Ms(long a, long b) => Math.Round(Stopwatch.GetElapsedTime(a, b).TotalMilliseconds, 3);
        return new {
            queue = Ms(enqueued, entered), prepare = Ms(entered, prepared),
            launch = Ms(prepared, launched), handshake = Ms(launched, connected),
            firstReply = Ms(connected, finished)
        };
    }

    internal void ReleaseIdleFixture()
    {
        if (Mode != SandboxMode.IdleExit || !Verified) throw new InvalidOperationException();
        pipe!.WriteByte(1);
    }

    internal void DisconnectHoldFixture()
    {
        if (Mode != SandboxMode.Hold || !Verified) throw new InvalidOperationException();
        pipe!.Dispose();
    }

    async Task Observe(ExitSignal signal)
    {
        using (signal)
        {
            var ended = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            var wait = ThreadPool.RegisterWaitForSingleObject(signal, (_, _) => ended.TrySetResult(),
                                                               null, Timeout.Infinite, true);
            try { await ended.Task.ConfigureAwait(false); }
            finally { wait.Unregister(null); }
        }
        lock (delivery)
        {
            exited = true;
            // An in-flight operation drains its reply or EOF and reaps in its finally.
            if (retired || busy) return;
        }
        await DisposeAsync().ConfigureAwait(false);
    }

    void Start(CancellationToken token)
    {
        entered = Stopwatch.GetTimestamp();
        var name = "pm-probe-" + Guid.NewGuid().ToString("N");
        lock (lifecycle)
        {
            ObjectDisposedException.ThrowIf(cleaned || Retired, this);
            token.ThrowIfCancellationRequested();
            budget.Prepare();
            SafePipeHandle? client = null;
            if (kind == Child.Sandbox)
            {
                box = new Sandbox();
                pipe = box.Prepare(name, out client, AfterCreate);
            }
            else pipe = new(name, PipeDirection.InOut, 1, PipeTransmissionMode.Byte,
                            PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly, 8192, 8192);
            using (client)
            {
                ObjectDisposedException.ThrowIf(Retired, this);
                token.ThrowIfCancellationRequested();
                prepared = Stopwatch.GetTimestamp();
                process = budget.Launch(kind, name, out int pid, out int error, box, client, Mode);
                launched = Stopwatch.GetTimestamp();
                Pid = pid;
                if (error != 0) throw new Win32Exception(error);
                if (box != null) ObservedExit = Observe(new ExitSignal(process));
            }
        }
    }

    async Task Connect(CancellationToken token)
    {
        if (BeforeStart != null) await BeforeStart();
        enqueued = Stopwatch.GetTimestamp();
        await Task.Run(() => Start(token), token).ConfigureAwait(false);
        var connection = pipe!.WaitForConnectionAsync(token);
        while (!connection.IsCompleted)
        {
            await Task.WhenAny(connection, Task.Delay(50, token));
            token.ThrowIfCancellationRequested();
            if (!connection.IsCompleted && WaitForSingleObject(process!, 0) == 0)
            {
                GetExitCodeProcess(process!, out var code);
                throw new IOException($"worker exited before handshake (0x{code:X8}), budget {budget.Stats()}");
            }
        }
        await connection;
        // A preconnected client retains its creator PID. The suspended token,
        // Job membership and single inherited handle bind it to this worker.
        int expected = kind == Child.Sandbox ? Environment.ProcessId : Pid;
        if (!GetNamedPipeClientProcessId(pipe.SafePipeHandle, out var client) || client != expected)
            throw new InvalidDataException("wrong pipe client");
        if (kind == Child.Sandbox)
        {
            await box!.Verify(pipe, Pid, token);
            Verified = true;
        }
        connected = Stopwatch.GetTimestamp();
        if (kind is Child.QuickJS or Child.Jint || kind == Child.Sandbox && Mode != SandboxMode.Reserve)
        {
            if (Wire.Utf8.GetByteCount(source) > 96 * 1024) throw new InvalidDataException("source length");
            string program = """
                (function(){
                "use strict";
                """ + "\n" + source + "\n" + """
                return function(raw) {
                    const {serial,state} = JSON.parse(raw)
                    return JSON.stringify({serial,result:render(state)})
                }})()
                """;
            await Wire.Send(pipe, Wire.Utf8.GetBytes(program), Wire.Source, token);
        }
    }

    public async Task<JsonElement?> Render(object state, bool visible = true, bool enabled = true,
                                           CancellationToken cancel = default, int? timeoutMs = null)
    {
        if (!enabled) { await DisposeAsync(); return null; }
        if (!visible) return null;
        if (timeoutMs is <= 0) throw new ArgumentOutOfRangeException(nameof(timeoutMs));
        lock (delivery)
        {
            ObjectDisposedException.ThrowIf(retired || exited, this);
            if (busy) throw new InvalidOperationException("one frame at a time");
            busy = true;
        }
        int limit = timeoutMs ?? (serial == 0 ? 3500 : 1500);
        var elapsed = Stopwatch.StartNew();
        using var watchdog = CancellationTokenSource.CreateLinkedTokenSource(cancel, closed.Token);
        watchdog.CancelAfter(limit);
        var token = watchdog.Token;
        try
        {
            token.ThrowIfCancellationRequested();
            // Bound the encoded state before starting a worker. The fixed stream
            // cannot grow even if a state generator keeps yielding records.
            byte[] request = ArrayPool<byte>.Shared.Rent(Wire.Input);
            try
            {
                using var output = new MemoryStream(request, 0, Wire.Input, writable:true);
                try { await JsonSerializer.SerializeAsync(output, new { serial = ++serial, state }, cancellationToken:token); }
                catch (NotSupportedException e) { throw new InvalidDataException("state length or type", e); }
                RequestBytes = (int)output.Position;
                if (pipe is null) await Connect(token);
                await Wire.Send(pipe!, request.AsMemory(0, RequestBytes), Wire.Input, token,
                                serial == 2 ? PendingSecondWrite : null);
                WritesCompleted++;
            }
            finally { ArrayPool<byte>.Shared.Return(request); }
            ReadsStarted++;
            var data = await Wire.Receive(pipe!, checked(maxChars * 3), token);
            ReplyBytes = data.Length;
            if (Wire.Utf8.GetCharCount(data) > maxChars) throw new InvalidDataException("reply code units");
            using var doc = JsonDocument.Parse(data, new() { MaxDepth = 36 });
            var root = doc.RootElement;
            var result = kind == Child.Probe || Mode == SandboxMode.Reserve ? root.Clone() : Validate(root, serial);
            if (BeforeDelivery != null) await BeforeDelivery();
            // The commit and retirement share a linearization point. Never wait for
            // pipe IO or OS cleanup while holding the delivery lock.
            lock (delivery)
            {
                ObjectDisposedException.ThrowIf(retired, this);
                token.ThrowIfCancellationRequested();
                if (elapsed.ElapsedMilliseconds >= limit) throw new TimeoutException();
                if (serial == 1) finished = Stopwatch.GetTimestamp();
                return result;
            }
        }
        catch (OperationCanceledException) when (!cancel.IsCancellationRequested && !Retired)
        {
            await DisposeAsync();
            throw new TimeoutException();
        }
        catch (EndOfStreamException)
        {
            peerClosed = true;
            await DisposeAsync();
            throw;
        }
        catch { await DisposeAsync(); throw; }
        finally
        {
            bool reap;
            lock (delivery) { busy = false; reap = exited && !retired; }
            if (reap) await DisposeAsync();
        }
    }

    static JsonElement Validate(JsonElement root, int serial)
    {
        if (root.ValueKind != JsonValueKind.Object || root.EnumerateObject().Count() != 2 ||
            !root.TryGetProperty("serial", out var number) || number.ValueKind != JsonValueKind.Number ||
            !number.TryGetInt32(out int id) || id != serial ||
            !root.TryGetProperty("result", out var result) || result.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("invalid envelope");
        return result.Clone();
    }

    void StopAndWait(SafeProcessHandle handle)
    {
        // EOF can precede the process exit signal. Preserve its diagnostic exit
        // code without ever trusting a disconnected worker to exit on its own.
        if (WaitForSingleObject(handle, peerClosed ? 300u : 0) == 0) return;
        // A worker already exiting can reject termination before its handle
        // becomes signaled. Always wait for the definitive kernel observation.
        int error = TerminateProcess(handle, 1) ? 0 : Marshal.GetLastPInvokeError();
        AfterTerminate?.Invoke();
        uint status = WaitForSingleObject(handle, 3000);
        if (status != 0 && error != 0) throw new Win32Exception(error);
        if (status == 258) throw new TimeoutException("exit unconfirmed");
        if (status != 0) throw new Win32Exception();
    }

    // Tests can fail a single attempt without interfering with any other view.
    internal Action? BeforeReap { get; init; }
    internal Action? AfterTerminate { get; init; }
    internal Action? BeforeCleanup { get; init; }
    public async ValueTask DisposeAsync()
    {
        bool stop;
        lock (delivery)
        {
            if (cleaned) return;
            stop = !retired;
            retired = true;
        }
        if (stop)
        {
            if (BeforeCancel != null) await BeforeCancel();
            closed.Cancel();
        }
        await Task.Run(() =>
        {
            lock (lifecycle)
            {
                if (cleaned) return;
                if (!ExitConfirmed && process is { IsInvalid: false })
                {
                    BeforeReap?.Invoke();
                    StopAndWait(process); // Failures retain ownership for the next call.
                    if (!GetExitCodeProcess(process, out var code)) throw new Win32Exception();
                    ExitCode = code;
                    process.Dispose();
                }
                pipe?.Dispose();
                ExitConfirmed = true;
                if (box != null) BeforeCleanup?.Invoke();
                box?.Cleanup(Pid, AfterDelete);
                box = null;
                cleaned = true;
            }
        }).ConfigureAwait(false);
    }
}
