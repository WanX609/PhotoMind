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
        bool watch = args is ["--watch"] or ["--self-test","--watch"];
        string settings = check
            ? Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", ".artifacts", "desktop-check"))
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PhotoMind");
        Directory.CreateDirectory(settings);
        string workspace = check
            ? Path.Combine(settings, "runs", DateTime.UtcNow.ToString("yyyyMMdd-HHmmss-fff"))
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "PhotoMind");
        string? initial = !check && !watch && args.Length == 1 && File.Exists(args[0]) ? Path.GetFullPath(args[0]) : null;
        if (check)
        {
            using var editor = new MainForm(clock, settings, workspace, null, true, watch);
            Application.Run(editor);
            return editor.Status;
        }
        // Normalize paths in the caller's working directory before Windows forwards them.
        var app = new StudioApp(clock, settings, workspace);
        app.Run(watch ? ["--watch"] : initial == null ? [] : [initial]);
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
            args.BringToForeground = true;
            editor?.ActivateLaunch(args.CommandLine.FirstOrDefault() ?? "");
        };
    }

    protected override void OnCreateMainForm() => MainForm = editor = create();
}

internal sealed partial class MainForm : Form
{
    private const string Host = "app.photomind.invalid";
    private const string Page = "https://" + Host + "/index.html";
    private readonly WebView2 browser = new() { Dock = DockStyle.Fill, AllowExternalDrop = true };
    private readonly Stopwatch clock;
    private readonly string profile;
    private readonly string workspace;
    private readonly bool check;
    private readonly EngineProcess engine;
    private readonly CancellationTokenSource appLifetime=new();
    private readonly SemaphoreSlim queue = new(1,1);
    private readonly Dictionary<int,string> paths = [];
    private readonly List<string> recent = [];
    private string? initial;
    private readonly Queue<string> launches = new();
    internal void ActivateLaunch(string arg)
    {
        if (IsDisposed || approvedClose) return;
        if (WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Normal;
        if (arg is not ("" or "--watch") && !Path.IsPathFullyQualified(arg)) return;
        if (arg=="--watch") live?.AwaitNext();
        launches.Enqueue(arg);
        if (ready) Web.PostWebMessageAsJson("""{"activation":true}""");
    }

    private int idleTicket;
    private bool approvedClose;
    private bool closing;
    private bool ready;
    private CoreWebView2 Web => browser.CoreWebView2;
    private string RecentFile => Path.Combine(profile, "recent.json");
    public int Status { get; private set; }

    public MainForm(Stopwatch clock, string profile, string workspace, string? initial, bool check, bool watch)
    {
        this.clock = clock;
        this.profile = profile;
        this.workspace = workspace;
        this.initial = initial;
        this.check = check;
        LoadLocations();
        engine = new EngineProcess(workspace,bytes=>Web.Environment.CreateSharedBuffer(bytes));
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
        Controls.Add(browser);
        FormClosing += ConfirmClose;
        FormClosed += (_,_) => { appLifetime.Cancel(); appLifetime.Dispose(); painting?.Dispose(); live?.Dispose(); livePixels?.Dispose(); engine.Dispose(); };
        StartLive(watch);
        Shown += async (_,_) => await Init();
        if (!check && File.Exists(RecentFile))
        {
            try
            {
                var items = JsonSerializer.Deserialize<string[]>(File.ReadAllText(RecentFile));
                if (items != null)
                    recent.AddRange(items.Where(p => !string.IsNullOrEmpty(p) && Path.IsPathFullyQualified(p)
                        && IsProject(p)).Take(10));
            }
            catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException) { }
        }
    }

    private async Task Init()
    {
        try
        {
            var root = Path.Combine(AppContext.BaseDirectory,"www");
            if (!File.Exists(Path.Combine(root, "index.html")))
                throw new FileNotFoundException("缺少界面资源。请保留 PhotoMind 运行目录中的所有文件。");
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(profile,"WebView2"));
            await browser.EnsureCoreWebView2Async(env);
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
                if (!e.IsSuccess) { Fail("本地页面加载失败。"+ e.WebErrorStatus); return; }
                ready = true;
                if (launches.Count>0) Web.PostWebMessageAsJson("""{"activation":true}""");
                if (check) await RunChecks();
            };
            Web.Navigate(Page);
        }
        catch (Exception ex) { Fail("无法启动 PhotoMind。请检查 Microsoft Edge WebView2 运行时。\n" + ex.Message); }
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
        bool clean=false, exportingVideo=false;
        try
        {
            var status=await Web.ExecuteScriptAsync("desktop.exportingVideo?'video':!tabs.some(dirty) && !gesture && !desktop.inFlight()");
            clean=status=="true";
            exportingVideo=status=="\"video\"";
        }
        catch (Exception ex) when (ex is InvalidOperationException or System.Runtime.InteropServices.COMException) { }
        string question=painting==null?"仍有未保存或处理中的编辑。确认放弃并退出？":
            "Codex 正在绘画。现在退出会中断任务，工作副本不会自动写回工程。确认退出？";
        if (exportingVideo)
            question=painting==null?"退出将取消正在导出的视频，并放弃未保存的修改。确认退出？":
                "退出将取消视频导出和正在进行的绘画任务。确认退出？";
        if (clean && painting==null || MessageBox.Show(this,question,"PhotoMind",
            MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)==DialogResult.Yes)
        {
            approvedClose=true;
            BeginInvoke(Close);
        }
        closing=false;
    }

    private async Task ReleaseIdle(int ticket)
    {
        await Task.Delay(1700);
        if (IsDisposed || ticket!=idleTicket || !engine.Idle) return;
        await queue.WaitAsync();
        try
        {
            if (IsDisposed || ticket!=idleTicket || !engine.Idle) return;
            Web.MemoryUsageTargetLevel=CoreWebView2MemoryUsageTargetLevel.Low;
            await engine.Retire();
        }
        finally { queue.Release(); }
    }

    private async void Receive(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (e.Source != Page || Web.Source != Page) return;
        int id=0;
        string answer;
        bool released=false;
        string? dropped=e.AdditionalObjects?.OfType<CoreWebView2File>().FirstOrDefault()?.Path;
        var raw=e.WebMessageAsJson;
        if (raw.StartsWith('"') && WindowCommand(raw)) return;
        await queue.WaitAsync();
        try
        {
            using var message=JsonDocument.Parse(raw);
            var data=message.RootElement;
            id=data.GetProperty("id").GetInt32();
            int doc=data.GetProperty("doc").GetInt32();
            string cmd=data.GetProperty("cmd").GetString()!;
            var body=data.GetProperty("body");
            if (cmd is "connections" or "modelList" or "updates")
            {
                // Configuration and downloads must not block painting or take its frame buffer.
                queue.Release();
                released=true;
                try
                {
                    answer=cmd switch {
                        "updates"=>await UpdateCommand(body,doc),
                        "modelList"=>await ListModels(body),
                        _=>await Connections(body)
                    };
                }
                catch (Exception) { answer=Wire.Failure("无法读取或保存本机配置，请检查 Windows 账户和文件权限。"); }
                if (!IsDisposed && Web.Source==Page)
                    Web.PostWebMessageAsJson("{\"id\":"+id+",\"result\":"+answer+"}");
                return;
            }
            if (cmd is "new" or "open" or "liveOpen" or "recentOpen" or "initial" or "drop" or "sample" or "paste" or "copyRegion")
            {
                idleTicket++;
                Web.MemoryUsageTargetLevel=CoreWebView2MemoryUsageTargetLevel.Normal;
            }
            answer=await Dispatch(cmd,doc,body,dropped);
            if (engine.Idle && engine.ProcessId!=null && cmd is not ("measure" or "capture" or "recent" or "liveState" or "liveSelect" or "liveEnable"))
                _=ReleaseIdle(++idleTicket);
        }
        catch (Exception ex) when (!released) { answer=Wire.Failure(ex.Message); }
        catch (Exception) when (released) { return; }
        using var frame=Interlocked.Exchange(ref livePixels,null)??engine.TakePixels();
        queue.Release();
        if (IsDisposed || Web.Source!=Page) return;
        string packet="{\"id\":"+id+",\"result\":"+answer+"}";
        if (frame==null) Web.PostWebMessageAsJson(packet);
        else Web.PostSharedBufferToScript(frame,CoreWebView2SharedBufferAccess.ReadOnly,packet);
    }
}
