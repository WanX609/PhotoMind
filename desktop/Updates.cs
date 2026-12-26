using System.Text.Json;
using System.Net.Http;
using Velopack;
using Velopack.Locators;
using Velopack.Sources;

namespace PhotoMind;

// Update files stay outside the documents, WebView profile and engine runtime.
// This client only reads a configured publisher or a folder chosen in Windows.
internal sealed class StudioUpdates
{
    private const string Product="PhotoMind.Studio";
    internal const string GitHub=OfficialUpdateSource.Repository;
    // Preserve both old values of Automatic. Downloads always require opt-in.
    private sealed record Preferences(string? Folder=null, bool Automatic=true, bool Download=false, bool UsePublisher=false);
    private readonly string preferenceFile;
    private readonly string? publisher;
    private readonly string? portableFeed;
    private Preferences preferences=new();
    private UpdateManager? manager;
    private UpdateInfo? available;
    private VelopackAsset? ready;
    private UpdateDownloader? web;
    private CancellationTokenSource? active;
    private bool downloading,checkedFeed;
    internal bool Busy => active!=null;
    internal bool HasOffer => available!=null;
    internal static bool HasFeed(string folder)
    {
        // A shared folder can contain several products. Never report "up to date"
        // when the location is offline or belongs to a different application.
        var manifest=new FileInfo(Path.Combine(folder,"releases.win.json"));
        if (!manifest.Exists || manifest.Length>4*1024*1024) return false;
        using var stream=manifest.OpenRead();
        using var feed=JsonDocument.Parse(stream);
        return feed.RootElement.GetProperty("Assets").EnumerateArray().Any(item=>
            item.Field("PackageId")==Product && item.Field("Type")=="Full");
    }

    internal bool Installed => VelopackLocator.Current.AppId==Product && VelopackLocator.Current.CurrentlyInstalledVersion!=null;
    internal string? Source => preferences.Folder??(preferences.UsePublisher && publisher!=null?publisher:portableFeed??publisher);
    internal bool Official => Source==GitHub;

    internal StudioUpdates(string profile)
    {
        preferenceFile=Path.Combine(profile,"updates.json");
        if (!Installed) return;
        try
        {
            if (File.Exists(preferenceFile))
                preferences=JsonSerializer.Deserialize<Preferences>(File.ReadAllText(preferenceFile))??new();
            if (preferences.Folder is string path && !Path.IsPathFullyQualified(path))
                preferences=preferences with { Folder=null };
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
        var locator=VelopackLocator.Current;
        string config=Path.Combine(AppContext.BaseDirectory,"UpdateSource.txt");
        string channel=Path.Combine(locator.RootAppDir!,"PhotoMind.channel");
        try
        {
            // A local portable distribution may opt in to a sibling feed.
            if (locator.IsPortable && File.Exists(channel) && File.ReadAllText(channel).Trim()=="../Releases")
                portableFeed=Path.GetFullPath(Path.Combine(locator.RootAppDir!,"..","Releases"));
            if (File.Exists(config) && Uri.TryCreate(File.ReadAllText(config).Trim(),UriKind.Absolute,out var url)
                && url.Scheme=="https" && url.UserInfo=="" && url.Query=="" && url.Fragment=="")
                publisher=url.AbsoluteUri==OfficialUpdateSource.Feed ? GitHub : url.AbsoluteUri;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    internal string Status()
    {
        var target=ready??available?.TargetFullRelease;
        return Wire.Success(new {
            version=VelopackLocator.Current.CurrentlyInstalledVersion?.ToString()
                ??Application.ProductVersion.Split('+')[0],
            installed=Installed,source=Source,custom=preferences.Folder!=null||preferences.UsePublisher,
            official=Official,offerPublisher=publisher==GitHub && portableFeed!=null && !Official,automatic=preferences.Automatic,
            mode=!preferences.Automatic?"manual":preferences.Download?"download":"notify",downloading,
            busy=Busy,checkedFeed,latest=target?.Version.ToString(),size=target?.Size,prepared=ready!=null,
            notice=Official && target?.NotesMarkdown is {Length:<=512} notes &&
                notes.StartsWith("PhotoMind:important\n",StringComparison.Ordinal) ? notes : null
        });
    }

    internal void OpenRelease()
    {
        var target=ready??available?.TargetFullRelease;
        if (!Official || target==null || !ValidPackage(target)) throw new InvalidOperationException();
        var url=GitHub+"releases/tag/v"+target.Version;
        System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(url) {UseShellExecute=true})?.Dispose();
    }

    private void Configure(Preferences next)
    {
        bool moved=preferences.Folder!=next.Folder || preferences.UsePublisher!=next.UsePublisher;
        if (!Installed || Busy || ready!=null && moved) throw new InvalidOperationException();
        File.WriteAllText(preferenceFile+".tmp",Wire.Json(next));
        File.Move(preferenceFile+".tmp",preferenceFile,true);
        if (moved)
        {
            manager=null;
            web=null;
            available=null;
            checkedFeed=false;
        }
        preferences=next;
    }

    internal void Location(string? path)=>Configure(preferences with {Folder=path,UsePublisher=false});
    internal void OfficialFeed()
    {
        if (publisher!=GitHub) throw new InvalidOperationException();
        Configure(preferences with {Folder=null,UsePublisher=portableFeed!=null});
    }
    internal void Mode(string mode)=>Configure(mode switch {
        "manual"=>preferences with {Automatic=false,Download=false},
        "notify"=>preferences with {Automatic=true,Download=false},
        "download"=>preferences with {Automatic=true,Download=true},
        _=>throw new ArgumentException(UiText.T("未知的更新方式。"))
    });

    internal void Cancel()=>active?.Cancel();

    private UpdateManager CreateManager()
    {
        var source=Source;
        if (source==null || Path.IsPathFullyQualified(source))
            return new UpdateManager(source??Path.GetDirectoryName(preferenceFile)!);
        web=new UpdateDownloader(TimeSpan.FromSeconds(45),TimeSpan.FromSeconds(60));
        return Official
            ?new UpdateManager(new OfficialUpdateSource(web))
            :new UpdateManager(new SimpleWebSource(source,web));
    }

    private static bool ValidPackage(VelopackAsset item) =>
        item.PackageId==Product && item.Version>VelopackLocator.Current.CurrentlyInstalledVersion &&
        !string.IsNullOrWhiteSpace(item.FileName) && Path.GetFileName(item.FileName)==item.FileName &&
        item.FileName.StartsWith(Product+"-",StringComparison.OrdinalIgnoreCase) &&
        item.FileName.EndsWith(".nupkg",StringComparison.OrdinalIgnoreCase);

    private async Task DownloadAsync(Action<int> progress,CancellationToken token)
    {
        var target=available??throw new InvalidOperationException();
        token.ThrowIfCancellationRequested();
        downloading=true;
        progress(0);
        await Task.Run(()=>manager!.DownloadUpdatesAsync(target,progress,token),token);
        ready=target.TargetFullRelease;
        available=null;
    }

    internal async Task RunAsync(string action,Action<int> progress,Action<int> retry,CancellationToken lifetime)
    {
        if (Busy || !Installed || ready!=null) return;
        using var request=CancellationTokenSource.CreateLinkedTokenSource(lifetime);
        active=request;
        var token=request.Token;
        try
        {
            // Folder feeds may live on a slow or disconnected network share.
            manager??=await Task.Run(CreateManager,token);
            if (web!=null) web.Retrying=retry;
            var pending=await Task.Run(()=>manager.UpdatePendingRestart,token);
            token.ThrowIfCancellationRequested();
            if (pending!=null && ValidPackage(pending)) { ready=pending;return; }
            bool background=action is "startup" or "scheduled";
            if (Source==null || background && (!preferences.Automatic || available!=null || action=="startup" && checkedFeed)) return;
            if (action=="download")
            {
                await DownloadAsync(progress,token);
                return;
            }
            // Keep a validated offer retryable if a refresh is cancelled or fails.
            checkedFeed=false;
            var result=await Task.Run(async ()=>{
                if (web!=null) return await web.CheckAsync(manager,token);
                if (Path.IsPathFullyQualified(Source) && !HasFeed(Source)) throw new InvalidDataException();
                return await manager.CheckForUpdatesAsync();
            },token);
            token.ThrowIfCancellationRequested();
            static bool VerifiedAsset(VelopackAsset asset)=>ValidPackage(asset) && asset.Size>0 &&
                asset.SHA256 is { Length:64 } digest && digest.All(char.IsAsciiHexDigit);
            if (result!=null && (!VerifiedAsset(result.TargetFullRelease) ||
                result.DeltasToTarget.Any(d=>!VerifiedAsset(d))))
                throw new InvalidDataException();
            available=result;
            checkedFeed=true;
            if (background && preferences.Download && available!=null) await DownloadAsync(progress,token);
        }
        catch (OperationCanceledException) when (request.IsCancellationRequested) { }
        finally { if (web!=null) web.Retrying=null;downloading=false;active=null; }
    }

    internal void Restart(string[] args)
    {
        if (manager==null || ready==null || Busy) throw new InvalidOperationException();
        manager.WaitExitThenApplyUpdates(ready,silent:false,restart:true,restartArgs:args);
    }
}

internal sealed partial class MainForm
{
    private StudioUpdates? updates;

    private async Task<string> UpdateCommand(JsonElement body,int doc)
    {
        var service=updates??=new StudioUpdates(profile);
        string action=body.Field("action");
        if (action=="status" || check || !service.Installed) return service.Status();
        if (action=="cancel") { service.Cancel();return service.Status(); }
        if (service.Busy) return Wire.Failure(UiText.T("正在处理更新，请稍候。"));
        try
        {
            switch (action)
            {
                case "folder":
                    if (check) return service.Status();
                    using (var dialog=new FolderBrowserDialog
                    {
                        Description=UiText.T("选择可信的 PhotoMind 更新文件夹"), UseDescriptionForTitle=true, ShowNewFolderButton=false
                    })
                    {
                        if (dialog.ShowDialog(this)!=DialogResult.OK) break;
                        var path=dialog.SelectedPath;
                        if (!await Task.Run(()=>StudioUpdates.HasFeed(path)))
                            return Wire.Failure(UiText.T("这里没有找到 PhotoMind 更新清单，请选择发布文件夹。"));
                        service.Location(path);
                    }
                    break;
                case "reset": service.Location(null); break;
                case "release": service.OpenRelease(); break;
                case "official": service.OfficialFeed(); break;
                case "mode": service.Mode(body.Field("mode")); break;
                case "automatic": service.Mode(body.GetProperty("enabled").GetBoolean()?"notify":"manual"); break;
                case "startup": case "scheduled": case "check": case "download":
                    var progress=new Progress<int>(value=>{
                        if (!IsDisposed && !Disposing && Web.Source==Page)
                            Web.PostWebMessageAsJson(Wire.Json(new {updateProgress=value}));
                    });
                    IProgress<int> retry=new Progress<int>(attempt=>{
                        if (!IsDisposed && !Disposing && Web.Source==Page)
                            Web.PostWebMessageAsJson(Wire.Json(new {updateRetry=attempt}));
                    });
                    await service.RunAsync(action,((IProgress<int>)progress).Report,retry.Report,appLifetime.Token);
                    break;
                case "restart":
                    if (closing || painting!=null ||
                        await Web.ExecuteScriptAsync("desktop.updates.canRestart()")!="true")
                        return Wire.Failure(UiText.T("请先保存修改、处理未发送的指令，结束观看并等待创作和导出完成。"));
                    service.Restart(paths.TryGetValue(doc,out string? pathToOpen)?[pathToOpen]:[]);
                    approvedClose=true;
                    BeginInvoke(Close);
                    break;
                default: return Wire.Failure(UiText.T("未知的更新操作。"));
            }
            return service.Status();
        }
        catch (OperationCanceledException) when (appLifetime.IsCancellationRequested) { return service.Status(); }
        catch (Exception error)
        {
            if (action is "download" or "check" or "startup" or "scheduled")
            {
                var reason=error switch {
                    Velopack.Exceptions.ChecksumFailedException=>UiText.T("更新包校验失败，未安装。请重新检查更新后下载。"),
                    HttpRequestException {StatusCode:{} code}=> (int)code switch {
                        429=>UiText.T("更新服务暂时限制了请求，请稍后重试。"),
                        401 or 403=>UiText.T("更新服务器拒绝访问，请检查网络权限或稍后重试。"),
                        404=>UiText.T("找不到更新文件，请重新检查更新。"),
                        _=>UiText.T("更新服务暂不可用（HTTP {0}），请稍后重试。",code.ToString("D"))
                    },
                    TimeoutException or OperationCanceledException=>UiText.T("更新连接超时，请检查网络后重试。"),
                    HttpRequestException or HttpIOException or IOException {InnerException:System.Net.Sockets.SocketException}
                        =>UiText.T("无法连接更新服务器，请检查网络后重试。"),
                    InvalidDataException or JsonException=>UiText.T("更新数据无效，请重新检查更新。"),
                    IOException e when (e.HResult&0xffff) is 39 or 112=>UiText.T("磁盘空间不足，请腾出空间后重试。"),
                    IOException or UnauthorizedAccessException=>UiText.T("无法读写更新文件，请检查文件夹权限和文件占用。"),
                    _=>null
                };
                if (reason!=null) return Wire.Failure(reason);
            }
            return Wire.Failure(action switch {
                "download"=>UiText.T("下载或校验失败。现有版本可以继续使用，请重新检查更新。"),
                "startup" or "scheduled" when service.HasOffer=>UiText.T("自动下载或校验失败，稍后可手动重试。"),
                "restart"=>UiText.T("无法启动更新程序，请稍后重试。"),
                "automatic" or "mode" or "folder" or "reset" or "official"=>UiText.T("无法保存更新设置，请检查文件夹权限。"),
                _=>UiText.T("无法读取有效的 PhotoMind 更新，请检查更新位置或网络。")
            });
        }
    }
}
