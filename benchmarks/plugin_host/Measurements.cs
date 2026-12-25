using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;

namespace HostProbe;

internal static class Measurements
{
    static double Ms(long start) => Math.Round(Stopwatch.GetElapsedTime(start).TotalMilliseconds, 4);

    static object Memory(Process[] children)
    {
        foreach (var child in children) child.Refresh();
        return new {
            children = children.Length,
            privateBytes = children.Sum(p => p.PrivateMemorySize64),
            workingSetBytes = children.Sum(p => p.WorkingSet64)
        };
    }

    static double Cpu(Process[] children)
    {
        foreach (var child in children) child.Refresh();
        return children.Sum(p => p.TotalProcessorTime.TotalMilliseconds);
    }

    static async Task<(object Row, string? Hash)> Sample(int round, Child kind, int count, bool signed = false)
    {
        int available = Budget.FreeMiB();
        if (available < 384 && count > 1) throw new InvalidOperationException("insufficient headroom");
        using var budget = new Budget(64, 192);
        using var output = signed ? IncrementalHash.CreateHash(HashAlgorithmName.SHA256) : null;
        var views = Enumerable.Range(0, count).Select(i => signed ?
            new ViewProcess(budget, kind, i < 3 ? Fixtures.Collaboration : Fixtures.Shortcuts) : i < 3 ?
            new ViewProcess(budget, kind, Fixtures.Status, 1024) :
            new ViewProcess(budget, kind, Fixtures.Panel, 8192)).ToArray();
        Process[] children = [];
        try
        {
            async Task<double> Frame(int version)
            {
                bool edit = version % 2 == 0;
                var state = signed ? Fixtures.Live(edit, 256) : Fixtures.Editor(version);
                var keys = signed ? Fixtures.Keys(edit) : state;
                long start = Stopwatch.GetTimestamp();
                var results = await Task.WhenAll(views.Select((v, i) => v.Render(i < 3 ? state : keys)));
                double ms = Ms(start);
                for (int i = 0; i < results.Length; i++)
                {
                    JsonElement result = results[i]!.Value;
                    if (signed)
                    {
                        // Hash the ordered JSON objects outside the timed interval.
                        output!.AppendData(Wire.Utf8.GetBytes(result.GetRawText()));
                        if (i < 3 ? result.GetProperty("panel").GetProperty("rows").GetArrayLength() != 256 ||
                            result.GetProperty("actions")[1].GetProperty("command").GetString() !=
                                (edit ? "project.open" : "live.stop") :
                            result.GetProperty(edit ? "conflicts" : "ids")[0].GetString() != "redo")
                            throw new InvalidDataException("signed view failed");
                        continue;
                    }
                    if (i < 3 ? result.GetProperty("text").GetString() != "15.2 × 20.3 cm" :
                        result.GetProperty("rows")[2].GetProperty("value").GetString() != $"{version} / 100")
                        throw new InvalidDataException("editor view failed");
                }
                return ms;
            }
            double first = await Frame(1);
            var activation = views.Select(v => v.Activation()).ToArray();
            children = views.Select(v => Process.GetProcessById(v.Pid)).ToArray();
            if (budget.Created != (count > 0) || budget.Stats().Active != count) throw new InvalidDataException();
            if (kind == Child.Sandbox && (views.Any(v => !v.Verified || v.Name == null) ||
                                           views.Select(v => v.Name).Distinct().Count() != count))
                throw new InvalidDataException("missing or duplicate isolated identity");
            var activated = Memory(children);
            double[] frames = new double[64];
            for (int i = 0; i < frames.Length; i++) frames[i] = await Frame(i + 2);
            var hot = Memory(children);
            double before = Cpu(children);
            long idleStart = Stopwatch.GetTimestamp();
            await Task.Delay(1800);
            double idleMs = Ms(idleStart), middle = Cpu(children), idleCpuMs = middle - before;
            long secondStart = Stopwatch.GetTimestamp();
            await Task.Delay(1800);
            double secondMs = Ms(secondStart), secondCpuMs = Cpu(children) - middle;
            var idle = Memory(children);
            double resumed = await Frame(99);
            var stats = budget.Stats();
            long stop = Stopwatch.GetTimestamp();
            foreach (var view in views) await view.DisposeAsync();
            double teardown = Ms(stop);
            int remaining = budget.Stats().Active;
            if (remaining != 0 || views.Any(v => !v.ExitConfirmed || v.OwnsProfile) || children.Any(child => !child.HasExited))
                throw new InvalidOperationException("unconfirmed child exit");
            var hash = output == null ? null : Convert.ToHexString(output.GetHashAndReset());
            return (new { round, runtime = kind.ToString(), count, available, first, frames, resumed, teardown,
                         activated, hot, idle, idleMs, idleCpuMs, secondMs, secondCpuMs, jobPeakBytes = stats.Peak,
                         largestProcessPeakBytes = stats.Largest, remaining, hash, activation }, hash);
        }
        finally
        {
            await Task.WhenAll(views.Select(v => v.DisposeAsync().AsTask()));
            foreach (var child in children) child.Dispose();
        }
    }

    static async Task<object> Disabled(Child kind = Child.QuickJS)
    {
        // Exercise the eligibility gate only. No indexing, reading or signature verification.
        using var budget = new Budget(64, 192);
        await using var view = new ViewProcess(budget, kind, "");
        var state = Fixtures.Editor(1);
        var trials = new double[11];
        for (int run = 0; run < trials.Length; run++)
        {
            var start = Stopwatch.GetTimestamp();
            for (int i = 0; i < 10000; i++) await view.Render(state, enabled:false);
            trials[run] = Ms(start);
        }
        if (budget.Created || view.Pid != 0 || view.Name != null) throw new InvalidOperationException("disabled launch");
        return new { calls = 10000, trials, job = budget.Created, children = budget.Stats().Active };
    }

    internal static async Task Isolated()
    {
        Console.WriteLine($"{RuntimeInformation.OSDescription} {RuntimeInformation.FrameworkDescription} QuickJS-NG 0.19.0");
        Console.WriteLine(JsonSerializer.Serialize(new { disabled = await Disabled(Child.Sandbox) }));
        // A/B, B/A, B/A, A/B. The Job-only control is an explicit test arm,
        // never a fallback on failure. Inputs, limits and script engine match.
        for (int round = 1; round <= 4; round++)
        foreach (int count in new[] { 1, 6 })
        {
            Child[] order = [Child.QuickJS, Child.Sandbox];
            if (round is 2 or 3) Array.Reverse(order);
            string? first = null;
            foreach (var kind in order)
            {
                Console.Error.WriteLine($"round={round} views={count} kind={kind}");
                var (row, hash) = await Sample(round, kind, count, signed:true);
                if (hash == null || (first != null && first != hash))
                    throw new InvalidDataException("unequal signed plugin output");
                Console.WriteLine(JsonSerializer.Serialize(row));
                first = hash;
            }
        }
    }

    internal static async Task Run()
    {
        var started = DateTime.UtcNow;
        var rows = new List<object>();
        var disabled = await Disabled();
        for (int round = 1; round <= 3; round++)
        {
            var order = new[] { Child.QuickJS, Child.Jint };
            if (round % 2 == 0) Array.Reverse(order);
            foreach (int count in new[] { 0, 1, 6 })
            foreach (var kind in order)
            {
                Console.Error.WriteLine($"Round {round} {kind} {count} views");
                rows.Add((await Sample(round, kind, count)).Row);
            }
        }
        var report = new { started, ended = DateTime.UtcNow, os = RuntimeInformation.OSDescription,
            clr = RuntimeInformation.FrameworkDescription, arch = RuntimeInformation.ProcessArchitecture.ToString(),
            quickjs = "0.19.0", jint = "4.18.2", perMiB = 64, totalMiB = 192, disabled, rows };
        Console.WriteLine(JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
    }
}
