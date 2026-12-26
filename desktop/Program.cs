using System.Diagnostics;
using System.Text.Json;
using Microsoft.VisualBasic.ApplicationServices;
using Velopack;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace PhotoMind;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        VelopackApp.Build().SetAutoApplyOnStartup(false)
            .OnAfterInstallFastCallback(_=>ProjectAssociation.Register())
            .OnAfterUpdateFastCallback(_=>ProjectAssociation.Register())
            .OnBeforeUninstallFastCallback(_=>ProjectAssociation.Unregister()).Run();
        var clock = Stopwatch.StartNew();
        ApplicationConfiguration.Initialize();
        bool check = args is ["--self-test"] or ["--self-test","--watch"];
        string settings = check
            ? Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", ".artifacts", "desktop-check"))
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PhotoMind");
        // A first launch at low integrity can read an existing profile but cannot
        // create it. Let live discovery and WebView2 use their own fallbacks.
        try { Directory.CreateDirectory(settings); }
        catch (UnauthorizedAccessException) when (!check) { }
        string workspace = check
            ? Path.Combine(settings, "runs", DateTime.UtcNow.ToString("yyyyMMdd-HHmmss-fff"))
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "PhotoMind");
        if (check)
        {
            if (Guid.TryParseExact(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SESSION"),"N",out var run))
                workspace=Path.Combine(settings,"runs","test-"+run.ToString("N"));
            using var editor = new MainForm(clock, settings, workspace, null, true, args.Contains("--watch"));
            Application.Run(editor);
            return editor.Status;
        }
        // Normalize paths in the caller's working directory before Windows forwards them.
        var app = new StudioApp(clock, settings, workspace);
        app.Run(DesktopStartup.Normalize(args));
        return app.Status;
    }
}

// Let WinForms own single-instance activation and foreground permission. Self-tests
// above never route into an artist's session or touch their open documents.
internal sealed class StudioApp : WindowsFormsApplicationBase
{
    private readonly Func<MainForm> create;
    private MainForm? editor;
    internal int Status => editor?.Status ?? 0;

    internal StudioApp(Stopwatch clock, string settings, string workspace)
    {
        IsSingleInstance = true;
        create = () => new MainForm(clock, settings, workspace, CommandLineArgs.FirstOrDefault(a=>a!="--watch"),
            false, CommandLineArgs.Contains("--watch"));
        StartupNextInstance += (_, args) =>
        {
            string arg=args.CommandLine.FirstOrDefault(a=>a!="--watch") ?? "";
            args.BringToForeground = editor?.ActivateLaunch(arg,args.CommandLine.Contains("--watch"))??false;
        };
    }

    protected override void OnCreateMainForm() => MainForm = editor = create();
}

internal sealed partial class MainForm : Form
{
    private const string Host = "app.photomind.invalid";
    private const string Page = "https://" + Host + "/index.html";
    private readonly WebView2 browser = new() { AllowExternalDrop = true };
    private readonly Stopwatch clock;
    private readonly string profile;
    private readonly string workspace;
    private readonly bool check;
    private readonly EngineProcess engine;
    private readonly CancellationTokenSource appLifetime=new();
    private readonly SemaphoreSlim queue = new(1,1);
    private readonly Dictionary<int,string> paths = [];
    private string? initial;
    private readonly Queue<string> launches = new();
    internal bool ActivateLaunch(string arg, bool watch=false)
    {
        if (IsDisposed || approvedClose) return false;
        if (arg!="" && !Path.IsPathFullyQualified(arg)) return false;
        if (watch && live?.AwaitNext(arg)==false)
        {
            if (arg=="") return false;
            watch=false;
        }
        if (WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Normal;
        if (!watch || arg!="") launches.Enqueue(arg);
        if (watch) launches.Enqueue("--watch");
        if (ready) Web.PostWebMessageAsJson("""{"activation":true}""");
        return true;
    }

    private int idleTicket;
    private readonly bool startupWatch;
    private bool approvedClose;
    private bool closing;
    private bool ready;
    private CoreWebView2 Web => browser.CoreWebView2;
    private string RecentFile => Path.Combine(check?workspace:profile, "recent.json");
    public int Status { get; private set; }

    public MainForm(Stopwatch clock, string profile, string workspace, string? initial, bool check, bool watch)
    {
        this.clock = clock;
        this.profile = profile;
        this.workspace = workspace;
        this.initial = initial;
        this.check = check;
        LoadLocations();
        engine = new EngineProcess(workspace,RecoveryRoot,AllocatePixels);
        Text = "PhotoMind";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Color.FromArgb(246,246,246);
        MinimumSize = new Size(990,640);
        StartPosition = FormStartPosition.CenterScreen;
        if (check && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_COMPACT")=="1")
            Size = MinimumSize;
        else
        {
            ClientSize = new Size(1440,900);
            WindowState = FormWindowState.Maximized;
        }
        if (!check || Environment.GetEnvironmentVariable("PHOTOMIND_TEST_WORKSPACE")=="1")
        {
            ApplyPlacement();
            FormClosed+=(_,_)=>StorePlacement();
        }
        Controls.Add(browser);
        FitBrowser();
        resizeTimer.Tick+=(_,_)=>FitBrowser();
        FormClosed+=(_,_)=>resizeTimer.Dispose();
        FormClosing += ConfirmClose;
        FormClosed += (_,_) => { appLifetime.Cancel(); appLifetime.Dispose(); painting?.Dispose(); live?.Dispose(); livePixels?.Dispose(); replayPixels?.Dispose(); engine.Dispose(); };
        startupWatch=watch;
        StartLive(watch && initial==null);
        if (watch && initial!=null && live?.AwaitNext(initial)==true) launches.Enqueue("--watch");
        Shown += async (_,_) => await Init();
        watchRetry.Tick+=(_,_)=>WakeDirectory();
        FormClosed+=(_,_)=>{ StopProjectWatch();watchRetry.Dispose(); };
        LoadRecent();
        LoadLibrary();
        FindRecovery();
    }

    private async Task Init()
    {
        try
        {
            var root = Path.Combine(AppContext.BaseDirectory,"www");
            if (!File.Exists(Path.Combine(root, "index.html")))
                throw new FileNotFoundException(UiText.T("缺少界面资源。请保留 PhotoMind 运行目录中的所有文件。"));
            // Language selection is the first consumer of the extension index.
            // Read both while WebView2 starts. Navigation (and thus any RPC)
            // still waits for the complete, consistent configuration.
            var language=Task.Run(()=>{
                var pluginStart=check?Stopwatch.GetTimestamp():0;
                LoadPlugins();
                if (check) pluginLoadMs=Stopwatch.GetElapsedTime(pluginStart).TotalMilliseconds;
                long started=Stopwatch.GetTimestamp();
                string snapshot=LoadLanguage();
                if (check) languageLoadMs=Stopwatch.GetElapsedTime(started).TotalMilliseconds;
                return snapshot;
            });
            if (check) webStartMs=clock.ElapsedMilliseconds;
            var lifetime=appLifetime.Token;
            async Task Initialize(string folder)
            {
                var env=await CoreWebView2Environment.CreateAsync(null,folder);
                lifetime.ThrowIfCancellationRequested();
                await browser.EnsureCoreWebView2Async(env);
            }
            string Fallback()
            {
                var locator=Velopack.Locators.VelopackLocator.Current;
                return DesktopStartup.WebViewFallback(locator.IsPortable ? locator.RootAppDir : null);
            }
            bool denied=!check && live?.ProfileDenied==true;
            string folder=denied ? Fallback() : Path.Combine(profile,"WebView2");
            try { await DesktopStartup.InitializeWebView(()=>Initialize(folder),lifetime); }
            catch (Exception ex) when (!check && !denied &&
                (ex.HResult==DesktopStartup.Busy || ex is UnauthorizedAccessException))
            {
                await Initialize(Fallback());
            }
            lifetime.ThrowIfCancellationRequested();
            FitBrowser();
            if (check) webReadyMs=clock.ElapsedMilliseconds;
            Web.SetVirtualHostNameToFolderMapping(Host,root,CoreWebView2HostResourceAccessKind.Deny);
            var settings = Web.Settings;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.AreDevToolsEnabled = false;
            settings.AreHostObjectsAllowed = false;
            settings.IsZoomControlEnabled = false;
            settings.IsPinchZoomEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsSwipeNavigationEnabled = false;
            settings.IsGeneralAutofillEnabled = settings.IsPasswordAutosaveEnabled = false;
            settings.IsNonClientRegionSupportEnabled = true;
            Web.NavigationStarting += (_,e) => e.Cancel = ready || e.Uri != Page;
            Web.FrameNavigationStarting += (_,e) => e.Cancel = true;
            Web.NewWindowRequested += (_,e) => e.Handled = true;
            Web.PermissionRequested += (_,e) => e.State=CoreWebView2PermissionState.Deny;
            Web.DownloadStarting += (_,e) => e.Cancel=true;
            Web.DocumentTitleChanged += (_,_) => Text = Web.DocumentTitle;
            Web.WebMessageReceived += Receive;
            Web.NavigationCompleted += async (_,e) =>
            {
                if (!e.IsSuccess) { Fail(UiText.T("本地页面加载失败。")+ e.WebErrorStatus); return; }
                ready = true;
                if (launches.Count>0) Web.PostWebMessageAsJson("""{"activation":true}""");
                if (check) await RunChecks();
            };
            if (check) languageWaited=!language.IsCompleted;
            string snapshot=await language;
            if (check) languageChars=snapshot.Length;
            await Web.AddScriptToExecuteOnDocumentCreatedAsync(
                $"if(window===top && location.href==='{Page}')globalThis.photoMindLocale={snapshot};");
            Web.Navigate(Page);
        }
        catch (Exception) when (IsDisposed || Disposing) { }
        catch (Exception ex) when (ex.HResult==DesktopStartup.Busy)
        {
            Fail(UiText.T("WebView2 资源仍在使用中 (0x800700AA)。请等待其他 PhotoMind 窗口启动或退出后再试。"));
        }
        catch (Exception ex) { Fail(UiText.T("无法启动 PhotoMind。请检查 Microsoft Edge WebView2 运行时。")+"\n" + ex.Message); }
    }

    private void Fail(string error)
    {
        Status=1;
        if (check) File.WriteAllText(Path.Combine(profile,"failure.txt"),error);
        else MessageBox.Show(this,error,"PhotoMind",MessageBoxButtons.OK,MessageBoxIcon.Error);
        approvedClose=true;
        Close();
    }

    private async void ConfirmClose(object? sender, FormClosingEventArgs e)
    {
        if (!ready || approvedClose || check) return;
        e.Cancel=true;
        if (closing) return;
        closing=true;
        try
        {
            if (await Web.ExecuteScriptAsync("desktop.protection.askQuit()")=="true" && painting==null)
            {
                approvedClose=true;
                BeginInvoke(Close);
            }
        }
        catch (Exception ex) when (ex is InvalidOperationException or System.Runtime.InteropServices.COMException)
        {
            if (MessageBox.Show(this,UiText.T("无法连接编辑器。退出后可重新打开恢复副本，尚未备份的修改可能丢失。继续退出？"),
                "PhotoMind",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)==DialogResult.Yes)
            {
                approvedClose=true;
                BeginInvoke(Close);
            }
        }
        finally { closing=false; }
    }

    private async Task ReleaseIdle(int ticket)
    {
        await Task.Delay(1700);
        if (IsDisposed || ticket!=idleTicket || !engine.Idle || pendingImage!=null || pendingMovie!=null) return;
        await queue.WaitAsync();
        try
        {
            if (IsDisposed || ticket!=idleTicket || !engine.Idle || pendingImage!=null || pendingMovie!=null) return;
            await engine.Retire();
        }
        finally { queue.Release(); }
    }

    // A browsing surface can be inactive without ever having started the
    // painting process. Keep the renderer running for live IPC and autosave.
    private bool idleView,lowMemory;

    private void SetBrowserIdle(bool idle)
    {
        idleView=idle;
        bool low=idle || WindowState==FormWindowState.Minimized;
        if (!ready || lowMemory==low || IsDisposed || Disposing) return;
        try
        {
            Web.MemoryUsageTargetLevel=low?CoreWebView2MemoryUsageTargetLevel.Low:
                CoreWebView2MemoryUsageTargetLevel.Normal;
            lowMemory=low;
        }
        catch (NotImplementedException) { } // Older WebView2 runtimes.
    }

    // Keep at most one replay mapping. Only the matching acknowledgement
    // from the same document permits its reuse. Requests are serialized.
    private CoreWebView2SharedBuffer? replayPixels;
    private (int doc,int id) replayOwner;
    private int replayReuses,replayTransfers;
    private ulong replayBytes;

    private CoreWebView2SharedBuffer AllocatePixels(ulong bytes)
    {
        var previous=Interlocked.Exchange(ref replayPixels,null);
        if (previous?.Size==bytes)
        {
            if (check) replayReuses++;
            return previous;
        }
        previous?.Dispose();
        return Web.Environment.CreateSharedBuffer(bytes);
    }

    private async void Receive(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (e.Source != Page || Web.Source != Page) return;
        int id=0,doc=0;
        long start=Stopwatch.GetTimestamp();
        string cmd="",answer;
        bool ownsFrame=false;
        string? dropped=e.AdditionalObjects?.OfType<CoreWebView2File>().FirstOrDefault()?.Path;
        var raw=e.WebMessageAsJson;
        if (raw.StartsWith('"') && WindowCommand(raw)) return;
        try
        {
            using var message=JsonDocument.Parse(raw);
            var data=message.RootElement;
            id=data.GetProperty("id").GetInt32();
            doc=data.GetProperty("doc").GetInt32();
            cmd=data.GetProperty("cmd").GetString()!;
            var body=data.GetProperty("body");
            if (cmd is "support" or "plugins" or "language" or "connections" or "modelList" or "updates" or "recent" or "recentCover")
            {
                // Let preceding file edits settle before reading paths or applying
                // updates. The plugin host has its own queue. A view on another tab
                // can activate immediately, even while the engine is saving.
                if (cmd!="plugins")
                {
                    await queue.WaitAsync();
                    queue.Release();
                }
                try
                {
                    answer=cmd switch {
                        "support"=>await SupportCommand(body),
                        "plugins"=>await PluginCommand(body),
                        "language"=>SaveLanguage(body.Field("locale")),
                        "recent"=>await ReadRecent(body.Field("stamp"),body.Field("mode")),
                        "recentCover"=>await ReadCover(body.Field("path")),
                        "updates"=>await UpdateCommand(body,doc),
                        "modelList"=>await ListModels(body),
                        _=>await Connections(body)
                    };
                }
                catch (Exception) { answer=Wire.Failure(UiText.T("无法读取或保存本机配置，请检查 Windows 账户和文件权限。")); }
            }
            else
            {
                await queue.WaitAsync();
                ownsFrame=true;
                if (cmd is "new" or "open" or "liveOpen" or "liveFork" or "recoveryOpen" or "recentOpen" or "initial" or "drop" or "sample" or "paste" or "copyRegion" or "versionCopy")
                {
                    idleTicket++;
                    SetBrowserIdle(false);
                }
                if (replayPixels!=null && (cmd!="frame" || doc!=replayOwner.doc ||
                    !data.TryGetProperty("released",out var ack) || ack.ValueKind!=JsonValueKind.Number ||
                    !ack.TryGetInt32(out int last) || last!=replayOwner.id))
                    Interlocked.Exchange(ref replayPixels,null)?.Dispose();
                answer=await Dispatch(cmd,doc,body,dropped);
                if (engine.Idle && engine.ProcessId!=null && cmd is not ("measure" or "capture" or "liveState" or "liveSelect" or "liveEnable"))
                    _=ReleaseIdle(++idleTicket);
            }
        }
        catch (Exception ex) { answer=Wire.Failure(ex.Message); }
        CoreWebView2SharedBuffer? frame=null;
        try
        {
            if (ownsFrame) frame=Interlocked.Exchange(ref livePixels,null)??engine.TakePixels();
            if (IsDisposed || Disposing || Web.Source!=Page) return;
            Record(cmd,answer,start);
            string packet="{\"id\":"+id+",\"result\":"+answer+"}";
            if (frame==null) Web.PostWebMessageAsJson(packet);
            else
            {
                Web.PostSharedBufferToScript(frame,CoreWebView2SharedBufferAccess.ReadOnly,packet);
                if (cmd=="frame")
                {
                    if (check) { replayTransfers++; replayBytes+=frame.Size; }
                    replayOwner=(doc,id);
                    replayPixels=frame;
                    frame=null;
                }
            }
        }
        finally
        {
            frame?.Dispose();
            if (ownsFrame) queue.Release();
        }
    }
}
