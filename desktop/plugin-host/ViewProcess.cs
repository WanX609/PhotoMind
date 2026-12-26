using Microsoft.Win32.SafeHandles;
using System.Buffers.Binary;
using System.ComponentModel;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

namespace PhotoMind.Isolation;

internal static class ViewWire
{
    internal const int Input = 512 * 1024, Source = 97 * 1024, MaxChars = 196608;
    internal static readonly UTF8Encoding Utf8 = new(false, true);

    internal static async Task Send(Stream pipe, ReadOnlyMemory<byte> data, int limit, CancellationToken token)
    {
        if (data.Length == 0 || data.Length > limit) throw new InvalidDataException("outbound length");
        var header = new byte[4];
        BinaryPrimitives.WriteInt32LittleEndian(header, data.Length);
        await pipe.WriteAsync(header, token);
        await pipe.WriteAsync(data, token);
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

// The bridge retains the grant. A script only sees its state, on a private
// channel. A disconnected, revoked or timed-out channel is never reused.
internal sealed class ViewProcess(ViewJob job, string root, string source, string slot)
{
    [DllImport("kernel32", SetLastError = true)]
    static extern bool TerminateProcess(SafeProcessHandle process, uint code);
    [DllImport("kernel32", SetLastError = true)]
    static extern uint WaitForSingleObject(SafeProcessHandle process, uint milliseconds);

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

    readonly ContainerLease box = new(root);
    readonly SemaphoreSlim channel = new(1, 1);
    readonly CancellationTokenSource closed = new();
    readonly object lifecycle = new();
    readonly int maxChars = slot.EndsWith(".status", StringComparison.Ordinal) ? 1024
                            : slot == "editor.panel" ? 8192 : ViewWire.MaxChars;
    Task? stopping;
    NamedPipeServerStream? pipe;
    SafeProcessHandle? process;
    RegisteredWaitHandle? wait;
    ExitSignal? signal;
    readonly TaskCompletionSource exited = new(TaskCreationOptions.RunContinuationsAsynchronously);
    int pid, lastSerial;
    internal Task Exit => exited.Task;
    internal int Pid => Volatile.Read(ref pid);
    internal bool Retired => Volatile.Read(ref stopping) != null;

    async Task Start(string locale, CancellationToken token)
    {
        if (locale.Length is < 1 or > 84 || locale.Any(c => !char.IsAsciiLetterOrDigit(c) && c != '-'))
            throw new InvalidDataException("Invalid locale");
        if (ViewWire.Utf8.GetByteCount(source) > 96 * 1024) throw new InvalidDataException("Source limit");
        token.ThrowIfCancellationRequested();
        job.Prepare(this);
        pipe = box.Prepare(out var client);
        using (client)
        {
            token.ThrowIfCancellationRequested();
            process = job.Launch(box, client, out int id, out int error, out var rejection);
            Volatile.Write(ref pid, id);
            if (rejection != 0)
                throw new Win32Exception(error, $"Worker blocked before resume ({Marshal.PtrToStringAnsi(rejection)})");
            if (error != 0) throw new Win32Exception(error);
        }
        signal = new ExitSignal(process);
        wait = ThreadPool.RegisterWaitForSingleObject(signal, static (state, timedOut) =>
        {
            var view = (ViewProcess)state!;
            view.exited.TrySetResult();
            _ = view.Retire();
        }, this, Timeout.Infinite, true);
        var hello = await ViewWire.Receive(pipe, 4, token);
        if (!hello.AsSpan().SequenceEqual("PMV1"u8)) throw new InvalidDataException("Worker version");
        await ViewWire.Send(pipe, ViewWire.Utf8.GetBytes(locale), 84, token);
        string program = """
            (function(){
            "use strict";
            """ + "\n" + source + "\n" + """
            return function(raw) {
                const {serial,state} = JSON.parse(raw)
                return JSON.stringify({serial,result:render(state)})
            }})()
            """;
        await ViewWire.Send(pipe, ViewWire.Utf8.GetBytes(program), ViewWire.Source, token);
    }

    static byte[] Request(int serial, JsonElement state)
    {
        // Reuse the exact UTF-8 value from the incoming WebView message. Do not
        // forward other envelope fields or re-encode an entire layer list.
        var raw = JsonMarshal.GetRawUtf8Value(state);
        if (raw.Length > ViewWire.Input - 32) throw new InvalidDataException("State limit");
        var header = Encoding.ASCII.GetBytes(FormattableString.Invariant($"{{\"serial\":{serial},\"state\":"));
        var frame = new byte[header.Length + raw.Length + 1];
        header.CopyTo(frame, 0);
        raw.CopyTo(frame.AsSpan(header.Length));
        frame[^1] = (byte)'}';
        return frame;
    }

    internal Task<JsonElement> Render(int serial, JsonElement state, string locale)
    {
        if (Retired || !channel.Wait(0)) throw new InvalidOperationException("Inactive or pending view");
        return Task.Run(async () =>
        {
            try
            {
                if (Retired || serial <= lastSerial) throw new InvalidDataException("Stale view");
                using var deadline = CancellationTokenSource.CreateLinkedTokenSource(closed.Token);
                deadline.CancelAfter(pipe == null ? 3500 : 1500);
                var token = deadline.Token;
                var bytes = Request(serial, state);
                if (pipe == null) await Start(locale, token);
                await ViewWire.Send(pipe!, bytes, ViewWire.Input, token);
                var reply = await ViewWire.Receive(pipe!, 3 * maxChars, token);
                if (ViewWire.Utf8.GetCharCount(reply) > maxChars) throw new InvalidDataException("Reply limit");
                using var data = JsonDocument.Parse(reply, new JsonDocumentOptions {
                    MaxDepth = 36, AllowDuplicateProperties = false
                });
                var message = data.RootElement;
                if (message.ValueKind != JsonValueKind.Object || message.EnumerateObject().Count() != 2 ||
                    !message.TryGetProperty("serial", out var number) || number.ValueKind != JsonValueKind.Number ||
                    !number.TryGetInt32(out int id) || id != serial ||
                    !message.TryGetProperty("result", out var result) || result.ValueKind != JsonValueKind.Object)
                    throw new InvalidDataException("Invalid view response");
                token.ThrowIfCancellationRequested();
                lastSerial = serial;
                return message.Clone();
            }
            catch { _ = Retire(); throw; }
            finally { channel.Release(); }
        });
    }

    internal Task Retire()
    {
        lock (lifecycle) return stopping ??= Task.Run(Drain);
    }

    async Task Drain()
    {
        await closed.CancelAsync();
        await channel.WaitAsync();
        try
        {
            pipe?.Dispose();
            if (process != null)
            {
                // Termination is asynchronous. Never reclaim by PID or treat EOF as exit.
                if (WaitForSingleObject(process, 0) != 0) TerminateProcess(process, 1);
                if (wait != null) await exited.Task;
                else if (WaitForSingleObject(process, 3000) != 0)
                    throw new IOException("Unconfirmed worker exit");
                Volatile.Write(ref pid, 0);
                process.Dispose();
            }
            await box.Cleanup();
        }
        catch (Exception e)
        {
            // The durable intent remains. Never throw from a background exit callback.
            System.Diagnostics.Trace.TraceWarning("View cleanup: {0:X}", e.HResult);
        }
        finally
        {
            exited.TrySetResult(); // also wake observers of an unsuccessful launch
            wait?.Unregister(null);
            signal?.Dispose();
            job.Finished(this);
            closed.Dispose();
            channel.Release();
        }
    }
}
