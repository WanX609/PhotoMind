using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace HostProbe;

internal static partial class Checks
{
    static int passed;
    static void Check(bool condition, string name)
    {
        if (!condition) throw new InvalidOperationException(name);
        passed++;
        Console.WriteLine($"ok {name}");
    }

    internal static async Task Cpu(Child kind = Child.QuickJS)
    {
        // Windows rejects rates above 100%. No child may start unthrottled.
        using var invalid = new Budget(32, 64, cpuRate:10001);
        await using var rejected = new ViewProcess(invalid, kind, "");
        try
        {
            await rejected.Render(0);
            throw new InvalidOperationException("invalid CPU rate accepted");
        }
        catch (CpuRejected e) when (e.NativeErrorCode == 87)
        {
            Check(true, "invalid CPU rate rejected by Job CPU policy, win32=87");
        }
        Check(rejected.Pid == 0 && !invalid.Created && !rejected.OwnsProfile, "no fallback after rate rejection");
        const string work = """
            function render(ms) {
                const end = Date.now() + ms
                let n = 0
                while (Date.now() < end && n < 16000000) n++
                return {n}
            }
            """;
        Console.WriteLine($"Available logical processors {Environment.ProcessorCount}");
        foreach (var rate in new[] { 0, 50, 50, 0 })
        {
            using var group = new Budget(32, 64, cpuRate:rate);
            await using var view = new ViewProcess(group, kind, work);
            await view.Render(0);
            using var process = Process.GetProcessById(view.Pid);
            var before = process.TotalProcessorTime;
            var timer = Stopwatch.StartNew();
            var result = (await view.Render(800))!.Value;
            double elapsed = timer.Elapsed.TotalMilliseconds;
            process.Refresh();
            double cpu = (process.TotalProcessorTime - before).TotalMilliseconds;
            Console.WriteLine($"rate={rate}/10000 elapsed_ms={elapsed:F3} cpu_ms={cpu:F3} iterations={result.GetProperty("n")}");
            await view.DisposeAsync();
            Check(group.Stats().Active == 0, "CPU probe reaped");
        }
    }

    static async Task Quotas(Child kind = Child.QuickJS)
    {
        ViewProcess Reserve(Budget job) => kind == Child.Sandbox
            ? new(job, kind, "") { Mode = SandboxMode.Reserve }
            : new(job, Child.Probe, "");
        foreach (var (per, total, expected) in new[] { (20, 48, true), (8, 48, false), (20, 22, false) })
        {
            using var budget = new Budget(per, total);
            await using var first = Reserve(budget);
            await using var second = Reserve(budget);
            if (total == 22)
                Check((await first.Render(0))!.Value.GetProperty("allocated").GetBoolean(), "first 12 MiB committed");
            JsonElement result = (await second.Render(0))!.Value;
            int error = result.GetProperty("error").GetInt32();
            if (kind == Child.Sandbox)
                Check(second.Verified && (total != 22 || first.Verified), "allocation after isolated handshake");
            var stats = budget.Stats();
            // PeakJobMemoryUsed can include a rejected aggregate charge. Check the
            // still-live processes' actual private commit as a separate quantity.
            var current = new[] { first, second }.Where(v => v.Pid != 0).Select(v =>
            {
                using var process = Process.GetProcessById(v.Pid);
                return process.PrivateMemorySize64;
            }).ToArray();
            Check(result.GetProperty("allocated").GetBoolean() == expected &&
                  (expected ? error == 0 : error is 1455 or 8) && current.Sum() <= (long)total << 20 &&
                  current.Max() <= (long)per << 20 && (current[^1] >= 12 << 20) == expected,
                  $"12 MiB request under {per}/{total} MiB, error={error}, peak={stats.Peak}, live={string.Join(',', current)}");
        }
        using var group = new Budget(32, 64, 1);
        await using var firstView = new ViewProcess(group, kind, Fixtures.Status);
        await using var next = new ViewProcess(group, kind, Fixtures.Status);
        await firstView.Render(Fixtures.Editor(1));
        await ExpectCapacity(next.Render(Fixtures.Editor(1)), "reject second assignment");
        Check(next.Pid == 0 && group.Stats().Active == 1, "no unassigned fallback");
        await firstView.Render(Fixtures.Editor(2));
        using var observer = Process.GetProcessById(firstView.Pid);
        group.Dispose();
        Check(observer.WaitForExit(3000), "last job handle closed with a live worker");
    }

    static async Task ExpectCapacity(Task task, string name)
    {
        const int ErrorNotEnoughQuota = 1816;
        try { await task; }
        catch (LaunchRejected e) when (e.NativeErrorCode == ErrorNotEnoughQuota)
        {
            Check(true, $"{name} at process creation, win32={e.NativeErrorCode}");
            return;
        }
        throw new InvalidOperationException("missing quota rejection");
    }

    static async Task Fails<T>(Task request, string name) where T : Exception
    {
        try { await request; }
        catch (T) { Check(true, name); return; }
        throw new InvalidOperationException($"Expected {typeof(T).Name} for {name}");
    }

    static async Task Faults()
    {
        using var budget = new Budget(64, 192);
        await using var neighbor = new ViewProcess(budget, Child.QuickJS, Fixtures.Status);
        await neighbor.Render(Fixtures.Editor(1));
        await ReapFailures(budget, Child.QuickJS, Fixtures.Status, Fixtures.Editor(2));
        foreach (string fault in new[] { "exit", "partial", "serial", "oversized", "encoding" })
        {
            await using var view = new ViewProcess(budget, Child.Fault, "");
            var task = view.Render(fault);
            if (fault == "encoding") await Fails<DecoderFallbackException>(task, fault);
            else if (fault is "partial" or "exit") await Fails<IOException>(task, fault);
            else await Fails<InvalidDataException>(task, fault);
            Check(view.Retired && view.ExitConfirmed && budget.Stats().Active == 1, $"cleanup after {fault}");
        }
        await using var oversized = new ViewProcess(budget, Child.QuickJS, Fixtures.Status);
        int generated = 0;
        string chunk = new('a', 1024);
        var tooMany = Enumerable.Range(1, 2048).Select(i => { generated = i; return chunk; });
        await Fails<InvalidDataException>(oversized.Render(tooMany), "oversized state");
        Check(oversized.Pid == 0 && generated < 2048, $"bounded serialization stopped at {generated}/2048 rows");
        await using var late = new ViewProcess(budget, Child.QuickJS, Busy);
        await late.Render(new { id = 0 });
        var stale = late.Render(new { pause = true, id = 1 });
        await late.DisposeAsync();
        await using var replacement = new ViewProcess(budget, Child.QuickJS, "function render(){return {id:2}}");
        var fresh = await replacement.Render(new { });
        try { await stale; throw new InvalidOperationException("stale response delivered"); }
        catch (Exception e) when (e is OperationCanceledException or ObjectDisposedException or IOException) { }
        Check(fresh!.Value.GetProperty("id").GetInt32() == 2 && late.Pid != replacement.Pid,
              "replacement ignores retired channel");
        Check((await neighbor.Render(Fixtures.Editor(2)))!.Value.GetProperty("text").GetString() == "15.2 × 20.3 cm",
              "neighbor unaffected");
    }

    const string Busy = """
        function render(s) {
            if (s.pause) {
                const until = Date.now()+3000
                while (Date.now()<until) {}
            }
            return {id:s.id}
        }
        """;

    static async Task Lifecycle(Child kind)
    {
        using var budget = new Budget(64, 192);
        await using var hidden = new ViewProcess(budget, kind, "let n=0;function render(){return {n:++n}}");
        await using var disabled = new ViewProcess(budget, kind, Fixtures.Status);
        await hidden.Render(0, visible:false);
        await disabled.Render(0, enabled:false);
        Check(!budget.Created && !hidden.Retired && disabled.Retired, $"{kind} no activation while hidden or disabled");
        await hidden.Render(0);
        await hidden.Render(0, visible:false);
        await Task.Delay(1600);
        Check((await hidden.Render(0))!.Value.GetProperty("n").GetInt32() == 2,
              $"{kind} no idle watchdog, hidden input skipped, module retained");
        await hidden.Render(0, enabled:false);
        Check(budget.Stats().Active == 0, $"{kind} disable releases active worker");
        await using var startup = new ViewProcess(budget, kind, Busy);
        await Fails<TimeoutException>(startup.Render(new { pause = true }, timeoutMs:kind == Child.Sandbox ? 1200 : 400), $"{kind} first render watchdog");
        Check(startup.WritesCompleted == 1 && startup.ReadsStarted == 1 &&
              startup.Retired && startup.ExitConfirmed && budget.Stats().Active == 0, $"{kind} first render reaped");
        foreach (string issue in new[] { "cancel", "timeout" })
        {
            await using var view = new ViewProcess(budget, kind, Busy);
            await view.Render(new { id = 1 });
            using var cancel = new CancellationTokenSource();
            var timer = Stopwatch.StartNew();
            var task = view.Render(new { pause = true }, cancel:cancel.Token, timeoutMs:250);
            await Fails<InvalidOperationException>(view.Render(0), $"{kind} single in-flight frame");
            if (issue == "cancel")
            {
                cancel.Cancel();
                await Fails<OperationCanceledException>(task, $"{kind} cancel");
            }
            else
            {
                await Fails<TimeoutException>(task, $"{kind} watchdog");
                Check(view.WritesCompleted == 2 && view.ReadsStarted == 2, $"{kind} timed out awaiting reply");
            }
            Check(view.Retired && view.ExitConfirmed && budget.Stats().Active == 0 && timer.ElapsedMilliseconds < 2500,
                  $"{kind} {issue} reaped in {timer.ElapsedMilliseconds} ms");
        }
        foreach (var (reason, body) in new[] {
            ("script error", "throw Error('fixture')"),
            ("invalid result", "return []"),
            ("over UTF16", "return {text:'a'.repeat(1100)}"),
            ("over bytes", "return {text:'画'.repeat(1100)}")
        })
        {
            await using var failed = new ViewProcess(budget, kind, "function render(){" + body + "}", 1024);
            if (reason == "script error") await Fails<IOException>(failed.Render(0), $"{kind} {reason}");
            else await Fails<InvalidDataException>(failed.Render(0), $"{kind} {reason}");
        }
        await using var retry = new ViewProcess(budget, kind, """
            function render(){
                return {absent:[typeof process,typeof require,typeof System,typeof fetch,typeof document,
                               typeof chrome,typeof std,typeof os].every(x=>x==='undefined')}
            }
            """);
        Check((await retry.Render(0))!.Value.GetProperty("absent").GetBoolean() && budget.Stats().Active == 1,
              $"{kind} clean reload, no host bindings");
    }

    static async Task ReapFailures(Budget budget, Child kind, string source, object state)
    {
        foreach (bool timeout in new[] { false, true })
        {
            int attempts = 0;
            await using var pending = new ViewProcess(budget, kind, source) {
                BeforeReap = () => {
                    if (++attempts == 1)
                    {
                        if (timeout) throw new TimeoutException();
                        throw new Win32Exception(5);
                    }
                }
            };
            await pending.Render(state);
            using var observer = Process.GetProcessById(pending.Pid);
            if (timeout) await Fails<TimeoutException>(pending.DisposeAsync().AsTask(), "simulated wait failure");
            else await Fails<Win32Exception>(pending.DisposeAsync().AsTask(), "simulated terminate failure");
            Check(pending.Retired && !pending.ExitConfirmed && pending.OwnsProfile == (kind == Child.Sandbox) &&
                   !observer.HasExited && budget.Stats().Active == 2,
                  "retired, exit pending, both members still accounted");
            await Fails<ObjectDisposedException>(pending.Render(0), "retired view cannot deliver");
            await pending.DisposeAsync();
            Check(pending.ExitConfirmed && !pending.OwnsProfile && observer.HasExited && attempts == 2 && budget.Stats().Active == 1,
                  "retry reaped exactly one member");
        }
    }

    static async Task Official(Child kind)
    {
        using var budget = new Budget(64, 192);
        await using var live = new ViewProcess(budget, kind, Fixtures.Collaboration);
        var active = (await live.Render(Fixtures.Live(false)))!.Value;
        var ready = (await live.Render(Fixtures.Live(true, 256)))!.Value;
        Console.WriteLine($"{kind} 256 layers request={live.RequestBytes} reply={live.ReplyBytes} bytes");
        Check(active.GetProperty("actions")[1].GetProperty("command").GetString() == "live.stop" &&
              ready.GetProperty("actions")[1].GetProperty("command").GetString() == "project.open" &&
              ready.GetProperty("panel").GetProperty("rows").GetArrayLength() == 256,
              $"{kind} signed collaboration");
        Console.WriteLine($"{kind} localized detail {active.GetProperty("panel").GetProperty("rows")[0].GetProperty("detail")}");
        await using var keys = new ViewProcess(budget, kind, Fixtures.Shortcuts);
        foreach (bool edit in new[] { false, true })
        {
            var ids = (await keys.Render(Fixtures.Keys(edit)))!.Value.GetProperty(edit ? "conflicts" : "ids");
            Check(keys.RequestBytes is > 0 and <= Wire.Input && keys.ReplyBytes is > 0 and <= Wire.MaxChars * 3 &&
                  ids.GetArrayLength() == 1 && ids[0].GetString() == "redo",
                  $"{kind} shortcuts edit={edit} request={keys.RequestBytes} reply={keys.ReplyBytes} bytes");
        }
        Console.WriteLine($"{kind} {budget.Stats()}");
    }

    internal static async Task Isolated()
    {
        const Child kind = Child.Sandbox;
        string live = Fixtures.Collaboration, keys = Fixtures.Shortcuts;
        using var budget = new Budget(64, 192, 2);
        await using var neighbor = new ViewProcess(budget, kind, keys);
        await neighbor.Render(Fixtures.Keys(false), visible:false);
        Check(!budget.Created && !neighbor.OwnsProfile, "hidden creates no sandbox");
        await Official(kind);
        await neighbor.Render(Fixtures.Keys(false));
        await ReapFailures(budget, kind, keys, Fixtures.Keys(true));
        foreach (bool cancel in new[] { true, false })
        {
            var writing = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            await using var held = new ViewProcess(budget, kind, live) {
                Mode = SandboxMode.Pause,
                PendingSecondWrite = () => writing.TrySetResult()
            };
            await held.Render(Fixtures.Live(false));
            using var stop = new CancellationTokenSource();
            var timer = Stopwatch.StartNew();
            var blocked = held.Render(Fixtures.Live(true, 256), cancel:stop.Token, timeoutMs:cancel ? 1500 : 250);
            await writing.Task.WaitAsync(TimeSpan.FromSeconds(2));
            Check(!blocked.IsCompleted && held.RequestBytes > 8192 && held.WritesCompleted == 1 && held.ReadsStarted == 1,
                  "second body pending before its first read");
            if (cancel)
            {
                stop.Cancel();
                await Fails<OperationCanceledException>(blocked, "cancel pending frame");
            }
            else await Fails<TimeoutException>(blocked, "pending frame deadline");
            Check(held.ExitConfirmed && held.WritesCompleted == 1 && held.ReadsStarted == 1 &&
                  !held.OwnsProfile && budget.Stats().Active == 1,
                  $"retired and cleaned ms={timer.Elapsed.TotalMilliseconds:F3}");
        }
        int cleanups = 0;
        await using var other = new ViewProcess(budget, kind, live) {
            BeforeCleanup = () => { if (++cleanups == 1) throw new IOException("injected profile cleanup failure"); }
        };
        await other.Render(Fixtures.Live(true, 256));
        await using var rejected = new ViewProcess(budget, kind, keys);
        await ExpectCapacity(rejected.Render(Fixtures.Keys(false)), "reject third active process");
        Check(rejected.Pid == 0 && !rejected.OwnsProfile && budget.Stats().Active == 2,
              "no fallback, failed launch cleaned");
        await Fails<IOException>(other.DisposeAsync().AsTask(), "injected failure after exit");
        Check(other.ExitConfirmed && other.OwnsProfile && budget.Stats().Active == 1, "profile pending after exit");
        await other.DisposeAsync();
        Check(!other.OwnsProfile && cleanups == 2, "retry deleted only the exited member's profile");
        await using (var admitted = new ViewProcess(budget, kind, keys))
        {
            await admitted.Render(Fixtures.Keys(false));
            Check(admitted.Verified && budget.Stats().Active == 2, "replacement takes the freed slot");
        }
        var ids = (await neighbor.Render(Fixtures.Keys(true)))!.Value.GetProperty("conflicts");
        Check(ids[0].GetString() == "redo" && budget.Stats().Active == 1, "isolated neighbor unaffected");
        using var observer = Process.GetProcessById(neighbor.Pid);
        budget.Dispose();
        Check(observer.WaitForExit(3000), "closed last Job handle with pipe open");
        await neighbor.DisposeAsync();
        await neighbor.ObservedExit;
        Check(neighbor.ExitConfirmed && !neighbor.OwnsProfile, "Job exit observed before profile deletion");
        await Lifecycle(kind);
        await Quotas(kind);
        await Cpu(kind);
        await Boundaries();
        await Churn();
        Console.WriteLine($"Passed {passed} checks");
    }

    internal static async Task Run()
    {
        Console.WriteLine($"Available memory {Budget.FreeMiB()} MiB");
        await Quotas();
        await Faults();
        foreach (var kind in new[] { Child.QuickJS, Child.Jint })
        {
            await Lifecycle(kind);
            await Official(kind);
        }
        Console.WriteLine($"Passed {passed} checks");
    }
}
