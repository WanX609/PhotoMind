using System.Diagnostics;
using System.Text.Json;
using Microsoft.Win32;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private static string Native => UiText.T("PhotoMind 原生工程")+"|*.photomind";
    private static string ReadNative => Native+";*.impasto";

    internal static bool IsProject(string path) =>
        Path.GetExtension(path).ToLowerInvariant() is ".photomind" or ".impasto";

    private const string References = "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff";
    private const string Images = References+";*.gif;*.avif";
    private const string Drafts = "*.photomind.json;*.impasto-ui.json";
    private const string Layered = "*.psd;*.ora";
    private static string LayerFilter => UiText.T("分层文件")+" (PSD, OpenRaster)|" + Layered;
    private static string Filters => UiText.T("所有支持的文件")+"|*.photomind;*.impasto;" + Layered + ";" + Images + ";" + Drafts + "|" + ReadNative + "|" + LayerFilter +
        "|"+UiText.T("图像")+"|" + Images + "|"+UiText.T("分层草稿")+"|" + Drafts;
    private static string[] Deliveries => [UiText.T("PNG 图像")+"|*.png", UiText.T("Photoshop 分层文档")+"|*.psd",
        UiText.T("OpenRaster 分层文档")+"|*.ora", UiText.T("JPEG 图像（白底）")+"|*.jpg", UiText.T("WebP 图像")+"|*.webp", UiText.T("TIFF 图像")+"|*.tiff",
        UiText.T("绘画过程视频")+"|*.mp4"];
    private static readonly string[] Formats = ["png","psd","ora","jpg","webp","tiff","mp4"];

    private string? PickTool(bool save, string name)
    {
        if (check) return Path.Combine(workspace, "工具样例.json");
        using FileDialog dialog = save
            ? new SaveFileDialog { FileName=Path.GetFileName(name)+".json", OverwritePrompt=false }
            : new OpenFileDialog { CheckFileExists=true };
        dialog.Title = save ? UiText.T("导出工具") : UiText.T("导入工具");
        dialog.Filter = UiText.T("PhotoMind 绘画工具")+"|*.json";
        dialog.DefaultExt = "json";
        dialog.RestoreDirectory = true;
        dialog.InitialDirectory = workspace;
        while (dialog.ShowDialog(this)==DialogResult.OK)
        {
            if (!save || !File.Exists(dialog.FileName)) return dialog.FileName;
            MessageBox.Show(this, UiText.T("已有同名文件，请换一个名称。"), UiText.T("导出工具"));
        }
        return null;
    }

    private string? PickOpen(int? receipt=null,bool reference=false,bool review=false)
    {
        if (check && review && receipt is int key)
            return Directory.EnumerateFiles(ProjectFolder(key),"review-*.photomind")
                .OrderByDescending(File.GetLastWriteTimeUtc).FirstOrDefault();
        if (check) return receipt is int id?Path.Combine(DialogFolder(id,true),reference?"舟与海.png":"舟与海.psd"):Path.Combine(workspace,"舟与海.photomind");
        string folder=receipt is int doc?(review?ProjectFolder(doc):ExportFolder(doc)):ProjectsRoot;
        var (title,filter) = review?(UiText.T("审阅 Agent 改稿"),Native):(reference,receipt.HasValue) switch {
            (true,_) => (UiText.T("参考图校色"),UiText.T("图像")+"|"+References),
            (_,true) => (UiText.T("接收外部改稿"),LayerFilter),
            _ => (UiText.T("打开工程或图像"),Filters)
        };
        using var dialog = new OpenFileDialog
        {
            Title=title,Filter=filter,CheckFileExists=true,RestoreDirectory=true,
            InitialDirectory=Directory.Exists(folder)?folder:ProjectsRoot
        };
        return dialog.ShowDialog(this)==DialogResult.OK?dialog.FileName:null;
    }

    private static string SafeName(string rawName)
    {
        string name = Path.GetFileName(rawName);
        foreach (char c in Path.GetInvalidFileNameChars()) name=name.Replace(c,'_');
        name = name.Trim().TrimEnd(' ','.');
        if (string.IsNullOrWhiteSpace(name)) return UiText.T("未命名工程");
        if (System.Text.RegularExpressions.Regex.IsMatch(name, @"(?i)^(con|nul|prn|aux|conin\$|conout\$|(?:lpt|com)[1-9¹²³]) *(\.|$)"))
            name="_"+name;
        return name;
    }

    private string? PickSave(string rawName, string? extension, int doc)
    {
        string name = SafeName(rawName);
        int index=Array.IndexOf(Formats,extension);
        if (extension != null && index<0) throw new ArgumentException(UiText.T("不支持此导出格式"));
        string folder=DialogFolder(doc,extension!=null);
        if (extension!=null) name=FreeName(folder,name,"."+extension);
        if (check) return Path.Combine(folder, name+"."+(extension??"photomind"));
        using var dialog=new SaveFileDialog
        {
            Title=extension==null?UiText.T("保存原生工程 · 请选择新文件名"):extension=="mp4"?UiText.T("导出绘画过程"):UiText.T("导出图像"),
            Filter=extension==null?Native:Deliveries[index],
            OverwritePrompt=extension!=null, FileName=name, DefaultExt=extension??"photomind",
            RestoreDirectory=true,InitialDirectory=folder,AddExtension=true
        };
        while (dialog.ShowDialog(this)==DialogResult.OK)
        {
            if (extension!=null)
            {
                if (Path.GetExtension(dialog.FileName).Equals("."+extension,StringComparison.OrdinalIgnoreCase))
                    return dialog.FileName;
                MessageBox.Show(this,UiText.T("请使用 .{0} 扩展名。要更换格式，请返回导出菜单。",extension),UiText.T("导出"));
                continue;
            }
            if (!IsProject(dialog.FileName))
            {
                MessageBox.Show(this,UiText.T("请使用 .photomind 扩展名。"),UiText.T("保存工程"));
                continue;
            }
            if (!File.Exists(dialog.FileName)) return dialog.FileName;
            MessageBox.Show(this,UiText.T("此名称已有工程，请输入新名称。若需改稿，请先打开已有工程。"),UiText.T("另存为"));
        }
        return null;
    }

    private sealed record Opening(string file,string intent,long start);
    private readonly Dictionary<int,Opening> openingFiles = [];
    private readonly Dictionary<int,string> reviewSources = [];
    private bool InUse(string file) => live?.Writing(file)==true ||
        paths.Values.Contains(file,StringComparer.OrdinalIgnoreCase);

    private async Task<string> BeginOpen(int doc,string file,string intent="project",string? title=null)
    {
        // Only a host-selected source can become a writable project. Fork and
        // recovery tabs have no source path and always save independently.
        long start=Stopwatch.GetTimestamp();
        var body=JsonSerializer.SerializeToElement(new {intent,title});
        string result=await engine.Request("openStart",doc,body,file);
        if (Wire.Succeeded(result)) openingFiles.Add(doc,new(file,intent,start));
        return result;
    }
    private readonly Dictionary<int,string> deliveries = [];
    private string? videoFile;
    private static string? Photoshop()
    {
        string? path = (Registry.GetValue(
            @"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Photoshop.exe",
            "", null) as string)?.Trim('"');
        return path != null && Path.IsPathFullyQualified(path) &&
            Path.GetFileName(path).Equals("Photoshop.exe",StringComparison.OrdinalIgnoreCase) &&
            File.Exists(path) ? path : null;
    }

    private static string FreeName(string parent,string name,string suffix)
    {
        string stem=name;
        for (int i=2;Path.Exists(Path.Combine(parent,stem+suffix));i++) stem=$"{name} ({i})";
        return stem;
    }

    private string DialogFolder(int doc,bool export)
    {
        // A disconnected drive or read-only document must not prevent a
        // one-time Save As. Never silently redirect an automatic Agent save.
        try
        {
            return EnsureFolder(doc,export);
        }
        catch (Exception ex) when (!check && ex is IOException or UnauthorizedAccessException)
        {
            MessageBox.Show(this,UiText.T("默认位置暂不可用，请为本次保存另选文件夹。默认设置不会改变。")+"\n\n"+
                (export?ExportFolder(doc):ProjectFolder(doc)),"PhotoMind",MessageBoxButtons.OK,MessageBoxIcon.Information);
            return Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        }
    }

    private string OpenDelivery(int doc,bool inEditor,bool video=false)
    {
        string? file=video?videoFile:deliveries.GetValueOrDefault(doc);
        if (file==null || !File.Exists(file))
            return Wire.Failure(UiText.T("找不到刚导出的文件。"));
        return OpenLocation(inEditor?file:Path.GetDirectoryName(file)!,inEditor);
    }

    private string OpenLocation(string target,bool inEditor=false)
    {
        string? exe=inEditor?Photoshop():Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe");
        if (exe==null) return Wire.Failure(UiText.T("找不到 Photoshop，请从文件夹打开。"));
        var start=new ProcessStartInfo(exe){UseShellExecute=false};
        start.ArgumentList.Add(target);
        if (check) return Wire.Success(start.ArgumentList[0]);
        using var child=Process.Start(start);
        return Wire.Success(true);
    }

    private async Task<string> Dispatch(string cmd,int doc,JsonElement body,string? dropped)
    {
        if (check && cmd=="signal") return Signal(doc,body.Field("phase"));
        if (check && cmd=="capture") return await CapturePage(body.Field("name"));
        if (check && cmd=="measure") return Measure();
        if (check && cmd=="resizeCheck" && (Environment.GetEnvironmentVariable("PHOTOMIND_TEST_RESIZE")=="1" ||
            TestTransitions>0 && body.Field("mode")=="frame"))
            return body.Field("mode")=="pixels"?await CheckPixels(body):await ResizeCheck(body.Field("mode"));
        if (cmd=="nextLaunch")
        {
            if (!launches.TryDequeue(out var arg)) return Wire.Success(null!);
            if (arg is "" or "--watch") return Wire.Success(new {kind=arg==""?"session":"watch"});
            initial=arg;
            return Wire.Success(new {kind="file",path=arg});
        }
        if (cmd=="hello") return Wire.Success(new {
            pluginChecks=pluginStore.HasSubscriptions,pluginOffers=pluginStore.HasOffers,
            plugins=Contributions(),bindings=Bindings(),watch=startupWatch,test=check,workspace=ProjectsRoot, maximized=WindowState==FormWindowState.Maximized, python=EngineProcess.Python, clients=clients.Keys, photoshop=Photoshop()!=null, file=initial==null?null:Path.GetFileName(initial)
        });
        // Write conflicts are a document invariant even with no extensions installed.
        if (cmd is ("edit" or "navigate" or "adopt" or "receiveStart" or "reviewDraft" or "agentStart" or "save" or "agentSave" or "reload" or "reloadPoll") &&
            paths.TryGetValue(doc,out var original) && live?.Writing(original)==true)
        {
            // The editor can still be showing an earlier live snapshot. Opening
            // is speculative until reloadPoll actually replaces the session.
            if (cmd is "reload" or "reloadPoll")
            {
                if (cmd=="reloadPoll") await engine.Request("reloadCancel",doc,body);
                return Wire.Success(new {writing=true});
            }
            return Wire.Failure(UiText.T("Agent 正在使用此工程，请等本轮结束或另存副本。"));
        }
        if (painting?.Doc==doc && cmd is ("save" or "saveAs" or "close" or "edit" or "navigate" or
            "reload" or "preview" or "adopt" or "receiveStart" or "reviewDraft" or "agentSave" or "openClient"))
            return Wire.Failure(UiText.T("正在创作，请先停止本轮。"));
        if (cmd is "agentSave" or "agentInfo" or "agentStart" or "agentSteer" or "agentStop"
            or "agentState" or "agentFinish" or "agentRecovery")
            return await PaintingCommand(cmd,doc,body);
        if (cmd=="openClient") return OpenClient(doc,body);
        if (cmd is "liveState" or "liveSelect" or "liveEnable" or "livePair" or "liveStop") return ReadLive(cmd,body);
        if (cmd=="shareTools")
        {
            // Use the document queue. Never forward a script, grant, URL or
            // a page-supplied recipe to the headless workspace.
            var (_,package)=await ActivePackage(body.Field("id"),body.Field("version"));
            if (package.Tools is not {Count:>0}) return Wire.Failure(UiText.T("插件未提供此功能。"));
            var pack=package.Manifest;
            return await engine.Request(cmd,doc,JsonSerializer.SerializeToElement(
                new {pack.id,pack.name,pack.version,tools=package.Tools}));
        }
        if (cmd is "importTool" or "exportTool")
        {
            var path = PickTool(cmd=="exportTool", cmd=="exportTool" ? body.Field("name") : "");
            if (path==null) return Wire.Success(null!);
            return await engine.Request(cmd,doc,body,path);
        }
        // The editor owns these actions. The view receives neither paths nor a command channel.
        bool reviewing=cmd=="receiveStart" && Flag(body,"review");
        if (cmd=="reviewDraft" || reviewing || cmd=="adopt" && reviewSources.ContainsKey(doc))
        {
            if (!pluginStore.Items.Any(i=>i.Active && i.pack.Allows("project.open")))
                return Wire.Failure(UiText.T("插件未获准执行此操作。"));
            if (cmd=="reviewDraft") return await engine.Request(cmd,doc,body);
            if (cmd=="adopt" && InUse(reviewSources[doc]))
                return Wire.Failure(UiText.T("请先停止写入并关闭工作副本。"));
        }
        if (cmd=="receiveStart")
        {
            bool reference=Flag(body,"reference");
            string? source=PickOpen(doc,reference,reviewing);
            if (source==null) return Wire.Success(null!);
            if (reviewing)
            {
                if (reference || !Path.GetExtension(source).Equals(".photomind",StringComparison.OrdinalIgnoreCase))
                    return Wire.Failure(UiText.T("请使用 .photomind 扩展名。"));
                if (InUse(source)) return Wire.Failure(UiText.T("请先停止写入并关闭工作副本。"));
            }
            else if (!reference && Path.GetExtension(source).ToLowerInvariant() is not (".psd" or ".ora"))
                return Wire.Failure(UiText.T("请选择 PSD 或 ORA 文件。"));
            string result=await engine.Request(cmd,doc,body,source);
            if (Wire.Succeeded(result))
            {
                if (reviewing) reviewSources[doc]=source;
                else reviewSources.Remove(doc);
            }
            return result;
        }
        if (cmd is "open" or "liveOpen" or "liveFork" or "recentOpen" or "initial" or "drop")
        {
            bool replace=cmd=="liveOpen" && Flag(body,"replace");
            if (cmd=="liveFork" && !pluginStore.Allows(body.Field("grant"),"project.copy") ||
                replace && !pluginStore.Allows(body.Field("grant"),"project.open"))
                return Wire.Failure(UiText.T("插件未获准执行此操作。"));
            string? selected=cmd switch
            {
                "recentOpen"=>recent.Keys.Concat(listedProjects.Keys).FirstOrDefault(s=>string.Equals(s,body.Field("path"),StringComparison.OrdinalIgnoreCase)),
                "liveOpen" or "liveFork"=>live?.SavedFile(body.GetProperty("session").GetInt32(),replace?body:null,
                    currentOnly:replace||cmd=="liveFork"),
                "initial"=>initial,
                "drop"=>dropped,
                _=>PickOpen()
            };
            if (selected is null) return Wire.Success(null!);
            if (!File.Exists(selected)) throw new FileNotFoundException(UiText.T("找不到该文件，它可能已移动。"));
            if (cmd=="liveFork")
            {
                string title=Path.GetFileNameWithoutExtension(selected)+" "+UiText.T("副本");
                if (Flag(body,"backgroundOpen")) return await BeginOpen(doc,selected,"liveFork",title);
                return await engine.Request("recoverAgent",doc,JsonSerializer.SerializeToElement(new {title}),selected);
            }
            if (Flag(body,"backgroundOpen"))
            {
                if (IsProject(selected)) return await BeginOpen(doc,selected);
                if (Path.GetExtension(selected).ToLowerInvariant() is ".psd" or ".ora")
                    return await BeginOpen(doc,selected,"import");
            }
            string response=await engine.Request("open",doc,body,selected);
            if (Wire.Succeeded(response)) Remember(doc,selected);
            return response;
        }
        if (cmd=="openPoll")
        {
            if (!openingFiles.TryGetValue(doc,out var file)) return Wire.Failure(UiText.T("打开已取消"));
            var reply=await engine.Request(cmd,doc,body);
            using var parsed=JsonDocument.Parse(reply);
            var root=parsed.RootElement;
            if (!root.GetProperty("ok").GetBoolean()) openingFiles.Remove(doc);
            else if (!Flag(root.GetProperty("data"),"opening"))
            {
                openingFiles.Remove(doc);
                if (file.intent=="project") Remember(doc,file.file);
                Record("opened",reply,file.start);
            }
            return reply;
        }
        if (cmd is "recoveryOpen" or "recoveryReady" or "recoveryList" or "recoveryFolder" or "recoveryRemove")
            return await RecoveryCommand(cmd,doc,body);
        if (cmd=="library") return await LibraryCommand(body);
        if (cmd=="locations") return await LocationCommand(doc,body);
        if (cmd=="projectFolder") return OpenLocation(EnsureFolder(doc));
        if (cmd=="videoFolder") return OpenDelivery(doc,false,true);
        if (cmd=="receipt") return ReceiptCommand(doc,body);
        if (cmd is "deliver" or "export" or "exportStatus" or "exportCancel" or "batchItem" or "videoStatus" or "videoCancel")
            return await ExportCommand(cmd,doc,body);
        if (cmd is "openPSD" or "openBundle") return OpenDelivery(doc,cmd=="openPSD");
        if (cmd is "save" or "saveAs")
        {
            string? path=cmd=="save" && paths.TryGetValue(doc,out string? existing)
                ? existing : PickSave(body.Field("name"),null,doc);
            if (path==null) return Wire.Success(null!);
            var response=await engine.Request("save",doc,body,path);
            if (Wire.Succeeded(response)) { Remember(doc,path); CompleteRescue(doc); }
            return response;
        }
        if (cmd=="discardAll")
        {
            if (painting!=null || pendingImage!=null || pendingMovie!=null)
                return Wire.Failure(UiText.T("请先结束正在进行的任务。"));
            return await engine.Request(cmd,doc,body);
        }
        if (cmd=="close")
        {
            string response=await engine.Request(cmd,doc,body);
            if (Wire.Succeeded(response))
            {
                openingFiles.Remove(doc); stagedRescues.Remove(doc); rescuedAgents.Remove(doc); paths.Remove(doc);
                transientOutputs.Remove(doc); deliveries.Remove(doc); recoveries.Remove(doc); reviewSources.Remove(doc);
            }
            return response;
        }
        if (cmd=="preview") reviewSources.Remove(doc);
        // No path from page data is forwarded as a filesystem argument.
        if (cmd is "new" or "sample" or "paste" or "copyRegion" or "versionPage" or "versionCopy" or
            "videoInfo" or
            "recoveryState" or "warm" or "sync" or "preflight" or "status" or "reload" or "reloadPoll" or "reloadCancel" or "edit" or "navigate" or
            "toolCatalog" or "toolTargets" or "inspectTool" or "prepareTool" or
            "readRecipe" or "extractBrush" or "saveRecipe" or "preview" or "discard" or
            "adopt" or "receivePoll" or "receiveCancel" or "timeline" or "frame" or "historyFrame" or "endReplay")
            return await engine.Request(cmd,doc,body);
        return Wire.Failure(UiText.T("未识别的本地操作"));
    }
}
