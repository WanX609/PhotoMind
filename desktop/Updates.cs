using System.Text.Json;
using Velopack;
using Velopack.Locators;

namespace PhotoMind;

// Update files stay outside the documents, WebView profile and engine runtime.
// This client only reads a configured publisher or a folder chosen in Windows.
internal sealed class StudioUpdates
{
    private const string Product="PhotoMind.Studio";
    private sealed record Preferences(string? Folder=null, bool Automatic=true);
    private readonly string preferenceFile;
    private readonly string? publisher;
    private Preferences preferences=new();
    private UpdateManager? manager;
    private UpdateInfo? available;
    private VelopackAsset? ready;
    private bool busy,checkedFeed;
    internal bool Busy => busy;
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
    internal string? Source => preferences.Folder??publisher;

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
                publisher=Path.GetFullPath(Path.Combine(locator.RootAppDir!,"..","Releases"));
            else if (File.Exists(config) && Uri.TryCreate(File.ReadAllText(config).Trim(),UriKind.Absolute,out var url)
                && url.Scheme=="https" && url.UserInfo=="" && url.Query=="" && url.Fragment=="")
                publisher=url.AbsoluteUri;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    internal string Status()
    {
        var target=ready??available?.TargetFullRelease;
        return Wire.Success(new {
            version=VelopackLocator.Current.CurrentlyInstalledVersion?.ToString()
                ??Application.ProductVersion.Split('+')[0],
            installed=Installed,source=Source,custom=preferences.Folder!=null,automatic=preferences.Automatic,
            busy,checkedFeed,latest=target?.Version.ToString(),size=target?.Size,prepared=ready!=null
        });
    }

    internal void Configure(string? folder,bool automatic)
    {
        if (!Installed || busy || ready!=null) throw new InvalidOperationException();
        var next=new Preferences(folder,automatic);
        File.WriteAllText(preferenceFile+".tmp",Wire.Json(next));
        File.Move(preferenceFile+".tmp",preferenceFile,true);
        if (preferences.Folder!=folder)
        {
            manager=null;
            available=null;
            checkedFeed=false;
        }
        preferences=next;
    }

    internal void Automatic(bool value) => Configure(preferences.Folder,value);

    private static bool ValidPackage(VelopackAsset item) =>
        item.PackageId==Product && item.Version>VelopackLocator.Current.CurrentlyInstalledVersion &&
        !string.IsNullOrWhiteSpace(item.FileName) && Path.GetFileName(item.FileName)==item.FileName &&
        item.FileName.StartsWith(Product+"-",StringComparison.OrdinalIgnoreCase) &&
        item.FileName.EndsWith(".nupkg",StringComparison.OrdinalIgnoreCase);

    internal async Task RunAsync(string action,Action<int> progress,CancellationToken token)
    {
        if (busy || !Installed || ready!=null) return;
        busy=true;
        try
        {
            // Folder feeds may live on a slow or disconnected network share.
            manager??=await Task.Run(()=>new UpdateManager(Source??Path.GetDirectoryName(preferenceFile)!),token);
            var pending=await Task.Run(()=>manager.UpdatePendingRestart,token);
            if (pending!=null && ValidPackage(pending)) { ready=pending;return; }
            if (Source==null || action=="startup" && (!preferences.Automatic || checkedFeed)) return;
            if (action=="download")
            {
                if (available==null) throw new InvalidOperationException();
                var target=available;
                available=null;
                checkedFeed=false;
                await Task.Run(()=>manager.DownloadUpdatesAsync(target,progress,token),token);
                ready=target.TargetFullRelease;
                return;
            }
            checkedFeed=false;
            available=null;
            var result=await Task.Run(async ()=>{
                if (Path.IsPathFullyQualified(Source) && !HasFeed(Source)) throw new InvalidDataException();
                return await manager.CheckForUpdatesAsync();
            },token);
            if (result!=null && (!ValidPackage(result.TargetFullRelease) ||
                result.DeltasToTarget.Any(d=>!ValidPackage(d)) || result.TargetFullRelease.SHA256?.Length!=64))
                throw new InvalidDataException();
            available=result;
            checkedFeed=true;
        }
        finally { busy=false; }
    }

    internal void Restart(string[] args)
    {
        if (manager==null || ready==null || busy) throw new InvalidOperationException();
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
        if (action=="status" || !service.Installed) return service.Status();
        if (service.Busy) return Wire.Failure("正在处理更新，请稍候。");
        try
        {
            switch (action)
            {
                case "folder":
                    if (check) return service.Status();
                    using (var dialog=new FolderBrowserDialog
                    {
                        Description="选择可信的 PhotoMind 更新文件夹", UseDescriptionForTitle=true, ShowNewFolderButton=false
                    })
                    {
                        if (dialog.ShowDialog(this)!=DialogResult.OK) break;
                        var path=dialog.SelectedPath;
                        if (!await Task.Run(()=>StudioUpdates.HasFeed(path)))
                            return Wire.Failure("这里没有找到 PhotoMind 更新清单，请选择发布文件夹。");
                        service.Configure(path,true);
                    }
                    break;
                case "reset": service.Configure(null,true); break;
                case "automatic": service.Automatic(body.GetProperty("enabled").GetBoolean()); break;
                case "startup": case "check": case "download":
                    var progress=new Progress<int>(value=>{
                        if (!IsDisposed && !Disposing && Web.Source==Page)
                            Web.PostWebMessageAsJson(Wire.Json(new {updateProgress=value}));
                    });
                    await service.RunAsync(action,((IProgress<int>)progress).Report,appLifetime.Token);
                    break;
                case "restart":
                    if (check || closing || painting!=null ||
                        await Web.ExecuteScriptAsync("desktop.updates.canRestart()")!="true")
                        return Wire.Failure("请先保存修改、处理未发送的指令，结束观看并等待创作和导出完成。");
                    service.Restart(paths.TryGetValue(doc,out string? pathToOpen)?[pathToOpen]:[]);
                    approvedClose=true;
                    BeginInvoke(Close);
                    break;
                default: return Wire.Failure("未知的更新操作。");
            }
            return service.Status();
        }
        catch (Exception)
        {
            return Wire.Failure(action switch {
                "download"=>"下载或校验失败。现有版本可以继续使用，请重新检查更新。",
                "restart"=>"无法启动更新程序，请稍后重试。",
                "automatic" or "folder" or "reset"=>"无法保存更新设置，请检查文件夹权限。",
                _=>"无法读取有效的 PhotoMind 更新，请检查更新位置或网络。"
            });
        }
    }
}
