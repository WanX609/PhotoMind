using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using PhotoMind.Isolation;

static class Checks
{
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int DeleteAppContainerProfile(string name);
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int GetAppContainerFolderPath(string sid, [MarshalAs(UnmanagedType.LPWStr)] out string path);
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int DeriveAppContainerSidFromAppContainerName(string name, out nint sid);
    [DllImport("advapi32")]
    static extern nint FreeSid(nint sid);

    static bool ProfileExists(string journal)
    {
        var name = Path.GetFileNameWithoutExtension(journal);
        Marshal.ThrowExceptionForHR(DeriveAppContainerSidFromAppContainerName(name, out nint sid));
        try
        {
            string key = new System.Security.Principal.SecurityIdentifier(sid).Value;
            int hr = GetAppContainerFolderPath(key, out _);
            if (hr == unchecked((int)0x80070002)) return false;
            Marshal.ThrowExceptionForHR(hr);
            return true;
        }
        finally { FreeSid(sid); }
    }

    const string Echo = "function render(s){return {text:s.text}}";
    static JsonElement State(string text) => JsonSerializer.SerializeToElement(new { text });
    static void Check(bool condition, string test)
    {
        if (!condition) throw new Exception(test);
        Console.WriteLine("PASS " + test);
    }

    static async Task<string> Read(ViewProcess view, int serial, string text = "ok") =>
        (await view.Render(serial, State(text), "de-DE")).GetProperty("result").GetProperty("text").GetString()!;

    static async Task Fail(ViewJob job, string root, string source, string name)
    {
        var process = new ViewProcess(job, root, source, "live.status");
        var timer = Stopwatch.StartNew();
        bool failed = false;
        try { await Read(process, 1); }
        catch (Exception ex) when (ex is IOException or InvalidDataException or OperationCanceledException or JsonException)
        { failed = true; }
        finally { await process.Retire().WaitAsync(TimeSpan.FromSeconds(8)); }
        Check(failed && job.Stats().Count == 1 && process.Pid == 0, $"{name}, {timer.ElapsedMilliseconds} ms");
    }

    static string Root(string root) => Path.Combine(root, "plugin-host-v1");

    static async Task Drop(string root, string phase)
    {
        // This dedicated process intentionally does not run Dispose or UI shutdown.
        var job = new ViewJob();
        if (phase == "intent")
        {
            var box = new ContainerLease(root);
            box.Reserve();
            Environment.Exit(71);
            GC.KeepAlive(box);
        }
        if (phase == "prepared" || phase == "deleted")
        {
            var box = new ContainerLease(root);
            var pipe = box.Prepare(out var client);
            if (phase == "deleted" && DeleteAppContainerProfile(Path.GetFileName(box.Folder)) != 0)
                throw new Exception("Could not simulate interrupted finalization");
            Environment.Exit(71);
            GC.KeepAlive((pipe, client, box));
        }
        // Once in the spin loop the worker cannot observe EOF. Closing the job
        // must stop it before it can return to the pipe (bounded even on failure).
        var p = new ViewProcess(job, root, """
            function render(s) {
                if (s.text === 'busy') { const end = Date.now() + 8000; while (Date.now() < end) {} }
                return {text:s.text}
            }
            """, "live.status");
        if (await Read(p, 1) != "ok") throw new Exception("No live child");
        Console.WriteLine(p.Pid);
        Console.Out.Flush();
        if (Console.ReadLine() != "busy") throw new Exception("No reader");
        _ = Read(p, 2, "busy");
        if (Console.ReadLine() != "drop") throw new Exception("No reader");
        Environment.Exit(71);
        GC.KeepAlive((job, p));
    }

    static async Task Recovery(string root, string phase)
    {
        string exe = Environment.ProcessPath!;
        var start = new ProcessStartInfo(exe) { RedirectStandardOutput=true, RedirectStandardInput=true,
                                                 UseShellExecute=false, CreateNoWindow=true };
        if (Path.GetFileNameWithoutExtension(exe).Equals("dotnet", StringComparison.OrdinalIgnoreCase))
            start.ArgumentList.Add(typeof(Checks).Assembly.Location);
        start.ArgumentList.Add(phase);
        start.ArgumentList.Add(root);
        using var owner = Process.Start(start)!;
        if (phase == "live")
        {
            var line = await owner.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(20));
            using var worker = Process.GetProcessById(int.Parse(line!));
            _ = worker.SafeHandle; // keep the original process object, even if the PID is reused
            var cpu = worker.TotalProcessorTime;
            await owner.StandardInput.WriteLineAsync("busy");
            var budget = Stopwatch.StartNew();
            while (worker.TotalProcessorTime == cpu && budget.ElapsedMilliseconds < 1000)
            {
                await Task.Delay(10);
                worker.Refresh();
            }
            Check(worker.TotalProcessorTime > cpu && !worker.HasExited, "busy worker before controller loss");
            await owner.StandardInput.WriteLineAsync("drop");
            await worker.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(3));
            Check(worker.HasExited, "job closed with owner while busy");
        }
        await owner.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(20));
        Check(owner.ExitCode == 71, "controller lost " + phase);
        string path = Directory.GetFiles(Root(root), "*.lease").Single();
        if (phase == "prepared") await CheckOwnership(root, path);
        await Task.WhenAll(Task.Run(() => ContainerLease.Recover(root)), Task.Run(() => ContainerLease.Recover(root)));
        await ContainerLease.Recover(root);
        Check(!Directory.EnumerateFileSystemEntries(Root(root)).Any(), "idempotent restart " + phase);
    }

    static async Task CheckOwnership(string root, string path)
    {
        var data = File.ReadAllBytes(path);
        try
        {
            File.WriteAllText(path, "invalid");
            await ContainerLease.Recover(root);
            Check(File.Exists(path), "untrusted intent ignored");
        }
        finally { File.WriteAllBytes(path, data); }
        var image = Path.Combine(path[..^".lease".Length], "view.exe");
        Check(ProfileExists(path), "untrusted journal cannot release an identity");
        var original = File.ReadAllBytes(image);
        try
        {
            File.WriteAllBytes(image, original[..4096]);
            await ContainerLease.Recover(root);
            Check(!ProfileExists(path) && File.Exists(path) && new FileInfo(image).Length == 4096,
                  "partial image preserved without leaking the profile");
            await ContainerLease.Recover(root);
            Check(!ProfileExists(path) && File.Exists(path), "incomplete copy on second restart");
        }
        finally { File.WriteAllBytes(image, original); }
        using (File.Open(image, FileMode.Open, FileAccess.Read, FileShare.Read))
        {
            await ContainerLease.Recover(root);
            Check(File.Exists(path), "in-use image retained");
        }
        string extra = Path.Combine(Path.GetDirectoryName(image)!, "keep.txt");
        File.WriteAllText(extra, "other file");
        await ContainerLease.Recover(root);
        Check(File.Exists(image) && File.Exists(path) && File.ReadAllText(extra) == "other file", "extra entries untouched");
        File.Delete(extra);
        try
        {
            byte[] replacement = (byte[])original.Clone();
            replacement[^1] ^= 42;
            File.WriteAllBytes(image, replacement);
            await ContainerLease.Recover(root);
            Check(File.Exists(path) && File.ReadAllBytes(image).SequenceEqual(replacement),
                "same-size replacement preserved");
        }
        finally { File.WriteAllBytes(image, original); }
    }

    static async Task Main(string[] args)
    {
        if (args is ["intent" or "prepared" or "deleted" or "live", _]) { await Drop(args[1], args[0]); return; }
        var root = Directory.CreateTempSubdirectory("PhotoMind-ViewChecks-").FullName;
        Console.WriteLine(root);
        using var job = new ViewJob();
        await ContainerLease.Recover(root);
        Check(job.Stats().Count == 0 && !Directory.Exists(Root(root)) &&
              !Process.GetCurrentProcess().Modules.Cast<ProcessModule>().Any(m=>m.ModuleName == ViewJob.Library),
              "no native bridge, folder or worker while unused");
        if (args is ["--expect-elevation-refusal"])
        {
            var view = new ViewProcess(job, root, "function render(){return {text:'unexpected'}}", "editor.status");
            bool refused = false;
            try { await Read(view, 1); }
            catch (System.ComponentModel.Win32Exception e) when (e.NativeErrorCode == 5 && e.Message.Contains("elevated worker"))
            { refused = true; }
            finally { await view.Retire(); }
            Check(refused && job.Stats().Count == 0 && !Directory.EnumerateFileSystemEntries(Root(root)).Any(),
                  "elevated worker refused before resume and reclaimed");
            Directory.Delete(Root(root));
            Directory.Delete(root);
            return;
        }
        var numbers = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "plugin-numbers.js"));
        foreach (string language in new[] { "de-DE-u-ca-gregory", "zz-ZZ" })
        {
            var probe = new ViewProcess(job, root,
                "function render(){return {text:(12345).toLocaleString()}}", "editor.status");
            try
            {
                var response = await probe.Render(1, State("test"), language);
                var value = response.GetProperty("result").GetProperty("text").GetString();
                Check(language == "zz-ZZ" ? !string.IsNullOrEmpty(value) : value == "12.345",
                      "WebView default " + language);
            }
            finally { await probe.Retire(); }
        }
        var neighbor = new ViewProcess(job, root, numbers, "live.status");
        try
        {
            var timer = Stopwatch.StartNew();
            Check(await Read(neighbor, 1) == "ok", $"Windows ICU in AppContainer, {timer.ElapsedMilliseconds} ms");
            await ContainerLease.Recover(root);
            Check(job.Stats().Count == 1 && await Read(neighbor, 2) == "ok", "active controller survives recovery");
            await Fail(job, root, "function render(){throw Error('stop')}", "uncaught script");
            await Fail(job, root, "function render(){return {text:new ArrayBuffer(32*1024*1024)}}", "heap limit");
            await Fail(job, root, "function render(){return {text:'a'.repeat(1025)}}", "reply limit");
            await Fail(job, root, "function render(){while(true){}}", "CPU-bound timeout");
            var view = new ViewProcess(job, root, "function render(s){if(s.text==='hang')while(true){};return {text:s.text}}", "editor.panel");
            Check(await Read(view, 1, "晚祷 🌙") == "晚祷 🌙", "bounded UTF-8 round trip");
            var busy = Read(view, 2, "hang");
            await Task.Delay(40);
            var first = view.Retire();
            Check(ReferenceEquals(first, view.Retire()), "idempotent retire");
            bool revoked = false;
            try { await busy; }
            catch (OperationCanceledException) { revoked = true; }
            await first.WaitAsync(TimeSpan.FromSeconds(4));
            Check(revoked && await Read(neighbor, 3) == "ok", "revoked busy view, healthy neighbour");
            var orphan = new ViewProcess(job, root, Echo, "editor.panel");
            await Read(orphan, 1);
            using (var child = Process.GetProcessById(orphan.Pid)) child.Kill();
            await orphan.Exit.WaitAsync(TimeSpan.FromSeconds(3));
            await orphan.Retire().WaitAsync(TimeSpan.FromSeconds(3));
            Check(orphan.Pid == 0 && job.Stats().Count == 1 && await Read(neighbor, 4) == "ok",
                  "idle worker loss notified, healthy neighbour");
            var views = Enumerable.Range(0, 5).Select(_ => new ViewProcess(job, root, Echo, "editor.status")).ToArray();
            try
            {
                var cold = Stopwatch.StartNew();
                var output = await Task.WhenAll(views.Select(x => Read(x, 1)));
                var stats = job.Stats();
                Check(output.All(r => r == "ok") && stats.Count == 6,
                    $"six views, five new in {cold.ElapsedMilliseconds} ms, peak job {stats.Peak} bytes, single {stats.Largest}");
                var watch = Stopwatch.StartNew();
                for (int i = 2; i <= 101; i++) await Task.WhenAll(views.Select(x => Read(x, i)));
                Check(await Read(neighbor, 5) == "ok", $"500 warm replies, {watch.ElapsedMilliseconds} ms");
            }
            finally { await Task.WhenAll(views.Select(x => x.Retire())); }
        }
        finally { await neighbor.Retire(); }
        Check(job.Stats().Count == 0 && !Directory.EnumerateFileSystemEntries(Root(root)).Any(), "clean shutdown");
        using (var closing = new ViewJob())
        {
            var view = new ViewProcess(closing, root, Echo, "live.status");
            await Read(view, 1);
            closing.Dispose();
            Check(!Directory.EnumerateFileSystemEntries(Root(root)).Any() && view.Pid == 0, "active view on job dispose");
        }
        // dotnet.exe opts into long paths while the Windows desktop apphost may
        // not. Exercise a Unicode profile longer than CreateProcessW accepts as CWD.
        var deep = Path.Combine(root, "桌面 工程 " + new string('冬', 140), new string('雪', 96));
        var longView = new ViewProcess(job, deep, Echo, "editor.status");
        try
        {
            Check(new ContainerLease(deep).Folder.Length > 260 && await Read(longView, 1) == "ok",
                  "long Unicode profile from desktop apphost");
        }
        finally { await longView.Retire(); }
        Directory.Delete(Root(deep));
        Directory.Delete(deep);
        Directory.Delete(Path.GetDirectoryName(deep)!);
        await Recovery(root, "intent");
        await Recovery(root, "prepared");
        await Recovery(root, "deleted");
        await Recovery(root, "live");
        var restored = new ViewProcess(job, root, Echo, "live.status");
        try { Check(await Read(restored, 1) == "ok", "fresh view after restart"); }
        finally { await restored.Retire(); }
        Directory.Delete(Root(root));
        Directory.Delete(root);
    }
}
