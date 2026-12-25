using System.Diagnostics;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Web.WebView2.Core;

namespace PhotoMind;

// Only --self-test loads this embedded scenario. It cannot load arbitrary scripts or paths.
internal sealed partial class MainForm
{
    private void ConfigureTestAgent(ProcessStartInfo start)
    {
        if (!ushort.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_AGENT"),out ushort port) || port==0)
            throw new InvalidOperationException("Ordinary self-tests never contact a model.");
        string home=Path.Combine(workspace,"FixtureHome");
        Directory.CreateDirectory(home);
        File.WriteAllText(Path.Combine(home,"config.toml"),$"""
            model="gpt-5.4"
            model_provider="fixture"
            [model_providers.fixture]
            name="fixture"
            base_url="http://127.0.0.1:{port}/v1"
            wire_api="responses"
            requires_openai_auth=false
            supports_websockets=false
            [features]
            plugins=false
            remote_plugin=false
            apps=false
            [analytics]
            enabled=false
            [windows]
            sandbox="unelevated"
            """);
        foreach (var key in start.Environment.Keys.ToArray())
            if (Regex.IsMatch(key,"OPENAI|CODEX|KEY|TOKEN|SECRET|AUTH|PROXY|AZURE|ANTHROPIC",RegexOptions.IgnoreCase))
                start.Environment.Remove(key);
        start.Environment["CODEX_HOME"]=home;
        // SQLite migrations and command scratch files belong to this run.
        // Keep the CLI home outside its temp directory, even on a locked-down desktop.
        string temp=Directory.CreateDirectory(Path.Combine(workspace,"FixtureTemp")).FullName;
        start.Environment["TEMP"]=start.Environment["TMP"]=temp;
        start.Environment["NO_PROXY"]="127.0.0.1,localhost";
    }

    // PROCESS_MEMORY_COUNTERS_EX2 lets the benchmark distinguish committed
    // bytes from private resident pages, without double-counting shared DLLs.
    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessMemory
    {
        public uint Size,Faults;
        public nuint PeakWorking,Working,PeakPaged,Paged,PeakNonPaged,NonPaged,Pagefile,PeakPagefile,Commit,PrivateResident;
        public ulong SharedCommit;
    }

    [DllImport("kernel32.dll",EntryPoint="K32GetProcessMemoryInfo")]
    private static extern bool ProcessCounters(IntPtr process,out ProcessMemory counters,uint bytes);

    // Self-test only. Read through the existing post-frame query, so timing
    // the real caption button neither adds an IPC hop nor needs a log file.
    private object? measuredCaption;

    private sealed partial class PluginStore
    {
        internal int GrantCount=>grants.Count;
        internal IEnumerable<int> ViewPids=>grants.Values.Select(g=>g.Process?.Pid??0).Where(pid=>pid>0);
    }

    private string Measure()
    {
        long bytes=0,resident=0,cpu=0;
        long? unique=0;
        var processes=Web.Environment.GetProcessInfos().ToDictionary(i=>i.ProcessId, i=>i.Kind.ToString());
        foreach (int pid in pluginStore.ViewPids) processes[pid]="PluginView";
        var budget=pluginStore.Views.Stats();
        var ids=processes.Keys.ToHashSet();
        var memory=new Dictionary<string,long>();
        ids.Add(Environment.ProcessId);
        if (engine.ProcessId is int worker) ids.Add(worker);
        foreach (int id in ids)
        {
            try
            {
                using var process=Process.GetProcessById(id);
                long size=process.PrivateMemorySize64;
                bytes+=size;
                resident+=process.WorkingSet64;
                if (ProcessCounters(process.Handle,out var counters,(uint)Marshal.SizeOf<ProcessMemory>()) &&
                    counters.PrivateResident!=0) unique+=(long)counters.PrivateResident;
                else unique=null; // Older supported Windows builds lack EX2.
                cpu+=process.TotalProcessorTime.Ticks;
                string name=processes.GetValueOrDefault(id,id==Environment.ProcessId?"Main":"Engine");
                memory[name]=memory.GetValueOrDefault(name)+size;
            }
            catch (Exception e) when (e is ArgumentException or InvalidOperationException or System.ComponentModel.Win32Exception) { }
        }
        var corner=PointToScreen(Point.Empty);
        return Wire.Success(new { frame=new { top=corner.Y-Top, left=corner.X-Left, maximized=WindowState==FormWindowState.Maximized, caption=measuredCaption },
            ms=clock.ElapsedMilliseconds,privateMiB=Math.Round(bytes/1048576.0,1),
            workingSetMiB=Math.Round(resident/1048576.0,1),
            privateWorkingSetMiB=unique.HasValue?Math.Round(unique.Value/1048576.0,1):(double?)null,
            cpuMs=cpu/TimeSpan.TicksPerMillisecond,
            coverDecodes,coverHits,
            memoryMode=Web.MemoryUsageTargetLevel.ToString(),pluginGrants=pluginStore.GrantCount,
            pluginProcesses=budget.Count,pluginPeakBytes=budget.Peak,pluginLargestBytes=budget.Largest,
            processes=ids.Count,worker=engine.ProcessId,mb=memory.ToDictionary(kv=>kv.Key,kv=>Math.Round(kv.Value/1048576.0,1)),
            replayReuses,replayTransfers,replayBytes,fullCollections=GC.CollectionCount(2) });
    }

    private async Task<string> CapturePage(string name)
    {
        if (!Regex.IsMatch(name,@"^[a-z0-9-]{1,40}$")) return Wire.Failure("Bad screenshot name");
        await using var target=File.Create(Path.Combine(profile,name+".png"));
        await Web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,target);
        return Wire.Success(true);
    }

    // Exercise the real WebView message path with a busy engine. No timing
    // assumption about disk speed or the size of a particular painting.
    private async Task HoldEngineForPluginCheck()
    {
        await queue.WaitAsync();
        try
        {
            await Web.ExecuteScriptAsync("window.__engineHeld=true");
            var until=clock.Elapsed.TotalSeconds+8;
            while (clock.Elapsed.TotalSeconds<until)
            {
                if (await Web.ExecuteScriptAsync("window.__engineHeld")=="false") return;
                await Task.Delay(30);
            }
            Fail("Plugin activation blocked by the document queue");
        }
        catch (Exception e) { if (!IsDisposed) Fail(e.ToString()); }
        finally { queue.Release(); }
    }

    private string Signal(int doc, string phase)
    {
        if (phase=="hold-engine" && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PLUGINS")=="7")
        {
            _=HoldEngineForPluginCheck();
            return Wire.Success(true);
        }
        if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PLUGINS")!=null &&
            Regex.IsMatch(phase,@"^pack-[a-z0-9-]{1,30}$"))
        {
            File.Copy(Path.Combine(workspace,"catalog",phase+".pmpack"),Path.Combine(workspace,"fixture.pmpack"),true);
            return Wire.Success(true);
        }
        if (phase.StartsWith("plugin-") && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_WORKSPACE")=="1")
        {
            string path=Path.Combine(workspace,"fixture.pmpack");
            string sample=File.ReadAllText(Path.Combine(workspace,"catalog","example.sketchbook.pmpack"));
            string body=phase switch {
                "plugin-v2"=>sample.Replace("1.0.0","1.0.1"),
                "plugin-code"=>sample.Replace("\"api\": 1","\"api\": 1, \"script\": \"test\""),
                "plugin-bad"=>sample.Replace("example.sketchbook","photomind.collaboration"),
                _=>sample
            };
            File.WriteAllText(path,body);
            return Wire.Success(true);
        }
        if (phase is "nested" or "nested-auto" && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_WORKSPACE")=="1")
        {
            string folder=Directory.CreateDirectory(Path.Combine(ProjectsRoot,"历史作品","画师","系列","第一卷")).FullName;
            File.Copy(Path.Combine(workspace,"重新定位.photomind"),
                Path.Combine(folder,phase=="nested"?"深层旧稿.impasto":"深层新稿.photomind"));
            return Wire.Success(true);
        }
        if (phase is "watch-cover" or "watch-replace" or "watch-delete" or "watch-move" &&
            Environment.GetEnvironmentVariable("PHOTOMIND_TEST_WORKSPACE")=="1")
        {
            string folder=Path.Combine(ProjectsRoot,"历史作品","画师","系列","第一卷");
            if (phase is "watch-cover" or "watch-replace")
            {
                string exports=Directory.CreateDirectory(Path.Combine(folder,"导出")).FullName;
                using var bitmap=new Bitmap(phase=="watch-cover"?12:24,9);
                bitmap.Save(Path.Combine(exports,"深层新稿.png"),System.Drawing.Imaging.ImageFormat.Png);
            }
            else if (phase=="watch-delete") File.Delete(Path.Combine(folder,"深层新稿.photomind"));
            else Directory.Move(folder,Path.Combine(ProjectsRoot,"合订本"));
            return Wire.Success(true);
        }
        if (phase=="disconnect" && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_WORKSPACE")=="1")
        {
            File.Move(Path.Combine(workspace,"移走测试.photomind"),Path.Combine(workspace,"重新定位.photomind"));
            return Wire.Success(true);
        }
        if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_LIVE")=="1" &&
            Regex.IsMatch(phase,@"^live-[a-z-]{1,30}$"))
        {
            if (phase=="live-disabled" && (live!=null || Directory.EnumerateFiles(LiveFolder,"PhotoMind-Live-*").Any()))
                return Wire.Failure("Discovery marker still present after opt-out");
            if (phase is "live-cold" or "live-guest") ActivateLaunch("",true);
            string target=Path.Combine(profile,$"{phase}-{Environment.ProcessId}.json");
            File.WriteAllText(target+".tmp",Wire.Json(new {phase,workspace,pid=Environment.ProcessId}));
            File.Move(target+".tmp",target,true);
            return Wire.Success(true);
        }
        if (phase is not ("ready" or "dirty")) return Wire.Failure("Invalid handshake");
        // A separate per-process file for each phase avoids replacing a file
        // while a Windows test client holds an open read handle to it.
        string file=Path.Combine(profile,$"handoff-{Environment.ProcessId}-{phase}.json");
        File.WriteAllText(file+".tmp",Wire.Json(new { phase,path=paths[doc],workspace,pid=Environment.ProcessId }));
        File.Move(file+".tmp",file,true);
        return Wire.Success(true);
    }

    private double languageLoadMs,pluginLoadMs;
    private long webStartMs,webReadyMs;
    private bool languageWaited;
    private int languageChars;

    private async Task RunChecks()
    {
        try
        {
            Directory.CreateDirectory(workspace);
            bool watch=Environment.GetEnvironmentVariable("PHOTOMIND_TEST_LIVE")=="1";
            if (watch && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_COLLABORATION")=="1")
                await Web.ExecuteScriptAsync("window.__collaboration=true");
            if (watch && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SCENE") is "discovery" or "pixels" or "targets")
                await Web.ExecuteScriptAsync("window.__scene="+Wire.Json(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SCENE")));
            bool pluginsTest=int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PLUGINS"),out int stage);
            if (pluginsTest)
            {
                if (stage==25) File.Move(Path.Combine(workspace,"saved-updates.json"),
                    Path.Combine(workspace,"plugins","updates.json"),true);
                var timing=new {index=Math.Round(pluginLoadMs,1),browser=webReadyMs-webStartMs,
                    total=clock.ElapsedMilliseconds,languageWaited,
                    activeBytes=Encoding.UTF8.GetByteCount(Wire.Json(Contributions()))};
                int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PLUGIN_IDLE"),out var idleSeconds);
                int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PLUGIN_CYCLES"),out var cycles);
                await Web.ExecuteScriptAsync($"window.__pluginStage={stage};window.__pluginIdle={Math.Clamp(idleSeconds,0,60)};window.__pluginCycles={Math.Clamp(cycles,0,120)};window.__pluginStartupMs={Wire.Json(timing)}");
            }
            bool languageTest=int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_LANGUAGE"),out int language);
            if (languageTest)
            {
                var data=new {stage=language,locale=UiText.Locale,filter=Native,
                    loadMs=Math.Round(languageLoadMs,1),languageWaited,languageChars,
                    example=UiText.T("重新定位 {0}","{1}.photomind")};
                await Web.ExecuteScriptAsync($"window.__languageTest={JsonSerializer.Serialize(data)}");
            }
            bool paintingTest=ushort.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_AGENT"),out _);
            bool gallery=int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_DIRECTORY"),out int idle)
                && idle is >=0 and <=60;
            if (gallery) await Web.ExecuteScriptAsync($"window.__galleryIdle={idle}");
            using var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(
                gallery?"PhotoMind.directory-smoke.js":
                languageTest?"PhotoMind.language-smoke.js":
                pluginsTest?"PhotoMind.plugin-smoke.js":
                Environment.GetEnvironmentVariable("PHOTOMIND_TEST_RESIZE")=="1"?"PhotoMind.window-smoke.js":
                Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SEEK")=="1"?"PhotoMind.performance-smoke.js":
                Environment.GetEnvironmentVariable("PHOTOMIND_TEST_WORKSPACE")=="1"?"PhotoMind.workspace-smoke.js":
                paintingTest?"PhotoMind.creation-smoke.js":watch?"PhotoMind.live-smoke.js":"PhotoMind.smoke.js");
            using var reader=new StreamReader(stream!);
            string script=await reader.ReadToEndAsync();
            if (ushort.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_MODELS_PORT"),out var port))
                await Web.ExecuteScriptAsync($"window.__modelsPort={port}");
            if (watch && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PAIR")=="1")
                await Web.ExecuteScriptAsync("window.__pairOnly=true");
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_VIDEO")=="1")
                await Web.ExecuteScriptAsync("window.__testVideo=true");
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_CANVAS")=="1")
                await Web.ExecuteScriptAsync("window.__canvasBench=true");
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_HANDOFF")=="1")
                await Web.ExecuteScriptAsync("window.__handoff=true");
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PERF")=="1")
                await Web.ExecuteScriptAsync("window.__perf=true");
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_RESUME")=="1")
                await Web.ExecuteScriptAsync("window.__resumeTest=true");
            int extra=0;
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SEEK")=="1" && TestTransitions>0)
                await Web.ExecuteScriptAsync($"window.__testTransitions={TestTransitions}");
            if (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SEEK")=="1" &&
                int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_PLAY_THROUGH"),out int seconds) &&
                seconds is >0 and <=86400)
            {
                extra=seconds;
                await Web.ExecuteScriptAsync($"window.__playThrough={seconds}");
            }
            await Web.ExecuteScriptAsync(script);
            while (clock.Elapsed.TotalSeconds<180L+extra)
            {
                string report=await Web.ExecuteScriptAsync("window.__report || null");
                if (report!="null")
                {
                    File.WriteAllText(Path.Combine(profile,"report.json"),report);
                    using var data=JsonDocument.Parse(report);
                    if (!data.RootElement.GetProperty("ok").GetBoolean()) Status=1;
                    Close();
                    return;
                }
                await Task.Delay(gallery?1000:120);
            }
            Fail("Desktop check timed out.");
        }
        catch (Exception e) { Fail(e.ToString()); }
    }
}
