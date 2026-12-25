using System.Diagnostics;
using System.Text.Json;

namespace HostProbe;

internal static partial class Checks
{
    static async Task Boundaries()
    {
        const Child kind = Child.Sandbox;
        using var outer = new Budget(64, 192, 2);
        using var budget = new Budget(64, 192, 4, outer:outer);
        await using var live = new ViewProcess(budget, kind, Fixtures.Collaboration);
        await live.Render(Fixtures.Live(false));
        var original = live.Name;
        Check(live.Verified && outer.Stats().Active == 1 && budget.Stats().Active == 1, "both nested jobs account for worker");
        int injections = 0;
        var interruptedWrite = new IOException("between pending and owned");
        await using (var interrupted = new ViewProcess(budget, kind, Fixtures.Status) {
            AfterCreate = () => { injections++; throw interruptedWrite; }
        })
        {
            try { await interrupted.Render(0); throw new InvalidOperationException("journal fault not injected"); }
            catch (IOException e) when (ReferenceEquals(e, interruptedWrite))
            {
                Check(injections == 1, "failure before profile journal commit");
            }
            Check(interrupted.Pid == 0 && interrupted.Name == null && budget.Stats().Active == 1,
                  "in-memory owner cleaned after interrupted registration");
        }
        await using (var idle = new ViewProcess(budget, kind, Fixtures.Shortcuts) { Mode = SandboxMode.IdleExit })
        {
            await idle.Render(Fixtures.Keys(false));
            Check(idle.Verified && idle.Name != original, "separate AppContainer identities");
            await using var denied = new ViewProcess(budget, kind, Fixtures.Status);
            await ExpectCapacity(denied.Render(Fixtures.Editor(1)), "parent full, inner has two spare slots");
            Check(denied.Pid == 0 && denied.Name == null && budget.Stats().Active == 2 && outer.Stats().Active == 2,
                  "parent ceiling enforced without fallback");
            using var witness = Process.GetProcessById(idle.Pid);
            _ = witness.SafeHandle;
            idle.ReleaseIdleFixture();
            await idle.ObservedExit.WaitAsync(TimeSpan.FromSeconds(5));
            Check(witness.HasExited && witness.ExitCode == 42 && idle.ExitConfirmed && idle.Retired &&
                  idle.Name == null && budget.Stats().Active == 1 && outer.Stats().Active == 1,
                  "idle exit recovers profile without another render or explicit stop");
        }
        const string heap = """
            function render(large) {
                return {bytes:new ArrayBuffer(large ? 20 * 1024 * 1024 : 4096).byteLength}
            }
            """;
        await using (var tight = new ViewProcess(budget, kind, heap))
        {
            Check((await tight.Render(false))!.Value.GetProperty("bytes").GetInt32() == 4096, "small buffer accepted");
            await Fails<EndOfStreamException>(tight.Render(true), "heap exhaustion closed channel");
            Check(tight.ExitConfirmed && tight.ExitCode == 21 && tight.Name == null && budget.Stats().Active == 1,
                  $"QuickJS uncatchable error exit={tight.ExitCode} on large allocation");
        }
        await using (var restart = new ViewProcess(budget, kind, heap))
            Check((await restart.Render(false))!.Value.GetProperty("bytes").GetInt32() == 4096 &&
                  restart.Verified, "same script restarted under full isolation");
        int attempts = 0;
        await using (var waiting = new ViewProcess(budget, kind, Fixtures.Shortcuts) {
            AfterTerminate = () => { if (++attempts == 1) throw new TimeoutException("wait interrupted"); }
        })
        {
            await waiting.Render(Fixtures.Keys(true));
            using var witness = Process.GetProcessById(waiting.Pid);
            _ = witness.SafeHandle;
            await Fails<TimeoutException>(waiting.DisposeAsync().AsTask(), "after real termination, before confirmation");
            Check(witness.WaitForExit(3000) && waiting.Retired && !waiting.ExitConfirmed && waiting.OwnsProfile,
                  "retained profile until controller can confirm exit");
            await waiting.DisposeAsync();
            Check(waiting.ExitConfirmed && waiting.Name == null, "retry confirmed prior exit");
        }
        await Samples(budget);
        await Retirement(budget);
        await Replacement(budget);
        Check((await live.Render(Fixtures.Live(true)))!.Value.GetProperty("actions")[1]
              .GetProperty("command").GetString() == "project.open" && live.Name == original &&
              outer.Stats().Active == 1, "original identity still answers");
        await live.DisposeAsync();
        Check(outer.Stats().Active == 0 && budget.Stats().Active == 0, "both jobs drained");
        await ControllerLoss();
    }

    static async Task Churn()
    {
        // Keep one stateful neighbor alive while repeatedly opening and
        // disabling the other slot. Observe the controller without forcing GC.
        using var host = Process.GetCurrentProcess();
        using var job = new Budget(64, 192, 2);
        await using var neighbor = new ViewProcess(job, Child.Sandbox, Fixtures.Counter, 1024);
        Task<JsonElement?> Count(int count) =>
            neighbor.Render(new { frame = new { count, visible = true } });
        await Count(0);
        string source = Fixtures.Shortcuts;
        var elapsed = Stopwatch.StartNew();
        var samples = new List<object>();
        var activation = new List<object>();
        void Snapshot(int cycle)
        {
            host.Refresh();
            samples.Add(new {
                cycle, handles = host.HandleCount, privateBytes = host.PrivateMemorySize64,
                managedBytes = GC.GetTotalMemory(false), allocatedBytes = GC.GetTotalAllocatedBytes(true),
                gen2 = GC.CollectionCount(2),
                threads = ThreadPool.ThreadCount, active = job.Stats().Active
            });
        }
        Snapshot(0);
        for (int i = 1; i <= 100; i++)
        {
            bool edit = i % 2 == 0;
            await using (var view = new ViewProcess(job, Child.Sandbox, source))
            {
                var result = (await view.Render(Fixtures.Keys(edit)))!.Value;
                if (!view.Verified || job.Stats().Active != 2 ||
                    result.GetProperty(edit ? "conflicts" : "ids")[0].GetString() != "redo")
                    throw new InvalidOperationException($"activation {i}");
                activation.Add(view.Activation());
                using var witness = Process.GetProcessById(view.Pid);
                _ = witness.SafeHandle;
                await view.Render(0, enabled:false);
                await view.ObservedExit.WaitAsync(TimeSpan.FromSeconds(5));
                if (!witness.HasExited || !view.ExitConfirmed || view.Name != null || job.Stats().Active != 1)
                    throw new InvalidOperationException($"retirement {i}");
            }
            var next = (await Count(i))!.Value;
            if (next.GetProperty("text").GetString() != $"新增 {i} 笔")
                throw new InvalidOperationException($"neighbor lost state at {i}");
            if (i % 10 == 0) Snapshot(i);
        }
        await neighbor.DisposeAsync();
        await neighbor.ObservedExit.WaitAsync(TimeSpan.FromSeconds(5));
        Check(job.Stats().Active == 0 && neighbor.ExitConfirmed && neighbor.Name == null,
              "100 activation and disable cycles with a persistent stateful neighbor");
        Console.WriteLine(JsonSerializer.Serialize(new {
            churn = new { cycles = activation.Count, elapsedMs = elapsed.ElapsedMilliseconds, samples, activation }
        }));
    }

    static async Task Samples(Budget budget)
    {
        // Leave the other view active in the parent Job for every sample.
        await using (var counter = new ViewProcess(budget, Child.Sandbox, Fixtures.Counter, 1024))
        {
            foreach (var (count, visible, expected) in new[] {
                (100, false, "等待落笔"), (110, true, "新增 0 笔"), (115, true, "新增 5 笔"), (1, true, "新增 0 笔")
            })
            {
                var result = await counter.Render(new { frame = new { count, visible } });
                Check(counter.Verified && result!.Value.GetProperty("text").GetString() == expected, $"count {count}");
            }
        }
        await using (var info = new ViewProcess(budget, Child.Sandbox, Fixtures.Panel, 8192))
        {
            var rows = (await info.Render(Fixtures.Editor(12)))!.Value.GetProperty("rows");
            Check(info.Verified && rows[2].GetProperty("value").GetString() == "12 / 100", "project panel");
        }
        await using (var status = new ViewProcess(budget, Child.Sandbox, Fixtures.Status, 1024))
        {
            var result = await status.Render(Fixtures.Editor(7));
            Check(status.Verified && result!.Value.GetProperty("text").GetString() == "15.2 × 20.3 cm", "print size");
        }
        await using (var oversized = new ViewProcess(budget, Child.Sandbox, Fixtures.Status))
        {
            await Fails<InvalidDataException>(oversized.Render(new string('s', Wire.Input)), "oversized sandbox input");
            Check(oversized.Pid == 0 && oversized.Name == null && budget.Stats().Active == 1,
                  "oversized request consumes no worker slot");
        }
    }

    static async Task Retirement(Budget budget)
    {
        // Deterministically interleave two disposals with a start which was
        // queued before retirement. The second disposal finishes before Cancel.
        var queued = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var start = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var cancel = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        await using var late = new ViewProcess(budget, Child.Sandbox, Fixtures.Status) {
            BeforeStart = () => { queued.SetResult(); return start.Task.WaitAsync(TimeSpan.FromSeconds(5)); },
            BeforeCancel = () => cancel.Task.WaitAsync(TimeSpan.FromSeconds(5))
        };
        var pending = late.Render(0);
        await queued.Task.WaitAsync(TimeSpan.FromSeconds(3));
        var first = late.DisposeAsync().AsTask();
        try
        {
            await late.DisposeAsync();
            start.SetResult();
            await Fails<ObjectDisposedException>(pending, "queued launch rejected before cancellation");
            Check(late.ExitConfirmed && late.Name == null && late.Pid == 0 && budget.Stats().Active == 1,
                  "second disposal cannot resurrect a retired worker");
        }
        finally { start.TrySetResult(); cancel.TrySetResult(); await first; }

        int deletions = 0;
        var verification = new IOException("after delete");
        await using var interrupted = new ViewProcess(budget, Child.Sandbox, Fixtures.Status) {
            AfterDelete = () => { deletions++; throw verification; }
        };
        await interrupted.Render(Fixtures.Editor(1));
        try { await interrupted.DisposeAsync(); throw new InvalidOperationException("no cleanup interrupted"); }
        catch (IOException e) when (ReferenceEquals(e, verification))
        {
            Check(interrupted.ExitConfirmed && interrupted.OwnsProfile, "journal retained until absence verified");
        }
        await Task.WhenAll(interrupted.DisposeAsync().AsTask(), interrupted.DisposeAsync().AsTask());
        Check(deletions == 1 && interrupted.Name == null, "verified deletion without repeating it");
    }

    static async Task Replacement(Budget budget)
    {
        var parsed = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var deliver = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        await using var old = new ViewProcess(budget, Child.Sandbox, Fixtures.Previous) {
            BeforeDelivery = () => { parsed.SetResult(); return deliver.Task.WaitAsync(TimeSpan.FromSeconds(10)); }
        };
        var stale = old.Render(Fixtures.Live(false));
        try
        {
            await parsed.Task.WaitAsync(TimeSpan.FromSeconds(5));
            var oldName = old.Name;
            await old.DisposeAsync();
            await using var replacement = new ViewProcess(budget, Child.Sandbox, Fixtures.Collaboration);
            var fresh = (await replacement.Render(Fixtures.Live(true)))!.Value;
            var newName = replacement.Name;
            Check(old.Verified && replacement.Verified && newName != oldName && fresh.TryGetProperty("hint", out _) &&
                  fresh.GetProperty("actions")[1].GetProperty("command").GetString() == "project.open",
                  "2.0.0 to 2.0.1 replacement owns new identity and serial one");
            await replacement.DisposeAsync();
            await using var rollback = new ViewProcess(budget, Child.Sandbox, Fixtures.Previous);
            var restored = (await rollback.Render(Fixtures.Live(false)))!.Value;
            Check(rollback.Verified && rollback.Name != oldName && rollback.Name != newName &&
                  !restored.TryGetProperty("hint", out _) &&
                  restored.GetProperty("actions")[1].GetProperty("command").GetString() == "live.stop",
                  "rollback to signed 2.0.0 under fresh identity");
        }
        finally { deliver.TrySetResult(); }
        await Fails<ObjectDisposedException>(stale, "old serial one discarded after parsing");
    }
}
