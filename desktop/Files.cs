using System.Diagnostics;
using System.Text.Json;
using Microsoft.Win32;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private const string Native = "PhotoMind 原生工程|*.photomind";
    private const string ReadNative = Native+";*.impasto";

    internal static bool IsProject(string path) =>
        Path.GetExtension(path).ToLowerInvariant() is ".photomind" or ".impasto";

    private const string Images = "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.tif;*.tiff;*.avif";
    private const string Drafts = "*.photomind.json;*.impasto-ui.json";
    private const string Filters = "所有支持的文件|*.photomind;*.impasto;" + Images + ";" + Drafts + "|" + ReadNative +
        "|图像|" + Images + "|分层草稿|" + Drafts;
    private static readonly string[] Deliveries = ["PNG 图像|*.png", "Photoshop 分层文档|*.psd",
        "OpenRaster 分层文档|*.ora", "JPEG 图像（白底）|*.jpg", "WebP 图像|*.webp", "TIFF 图像|*.tiff",
        "绘画过程视频|*.mp4"];
    private static readonly string[] Formats = ["png","psd","ora","jpg","webp","tiff","mp4"];

    private string? PickTool(bool save, string name)
    {
        if (check) return Path.Combine(workspace, "工具样例.json");
        using FileDialog dialog = save
            ? new SaveFileDialog { FileName=Path.GetFileName(name)+".json", OverwritePrompt=false }
            : new OpenFileDialog { CheckFileExists=true };
        dialog.Title = save ? "导出工具" : "导入工具";
        dialog.Filter = "PhotoMind 绘画工具|*.json";
        dialog.DefaultExt = "json";
        dialog.RestoreDirectory = true;
        dialog.InitialDirectory = workspace;
        while (dialog.ShowDialog(this)==DialogResult.OK)
        {
            if (!save || !File.Exists(dialog.FileName)) return dialog.FileName;
            MessageBox.Show(this, "已有同名文件，请换一个名称。", "导出工具");
        }
        return null;
    }

    private string? PickOpen()
    {
        if (check) return Path.Combine(workspace, "舟与海.photomind");
        using var dialog = new OpenFileDialog
        {
            Title="打开工程或图像",Filter=Filters,CheckFileExists=true,RestoreDirectory=true,
            InitialDirectory=Directory.Exists(workspace)?workspace:null
        };
        return dialog.ShowDialog(this)==DialogResult.OK?dialog.FileName:null;
    }

    private static string SafeName(string rawName)
    {
        string name = Path.GetFileName(rawName);
        foreach (char c in Path.GetInvalidFileNameChars()) name=name.Replace(c,'_');
        name = name.Trim().TrimEnd(' ','.');
        if (string.IsNullOrWhiteSpace(name)) return "未命名工程";
        if (System.Text.RegularExpressions.Regex.IsMatch(name, @"(?i)^(con|nul|prn|aux|conin\$|conout\$|(?:lpt|com)[1-9¹²³]) *(\.|$)"))
            name="_"+name;
        return name;
    }

    private string? PickSave(string rawName, string? extension, int doc)
    {
        string name = SafeName(rawName);
        int index=Array.IndexOf(Formats,extension);
        if (extension != null && index<0) throw new ArgumentException("不支持此导出格式");
        string folder=extension==null ? ProjectFolder(doc) : ExportFolder(doc);
        Directory.CreateDirectory(folder);
        if (extension!=null) name=FreeName(folder,name,"."+extension);
        if (check) return Path.Combine(folder, name+"."+(extension??"photomind"));
        using var dialog=new SaveFileDialog
        {
            Title=extension==null?"保存原生工程 · 请选择新文件名":extension=="mp4"?"导出绘画过程":"导出图像",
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
                MessageBox.Show(this,"请使用 ."+extension+" 扩展名。要更换格式，请返回导出菜单。","导出");
                continue;
            }
            if (!IsProject(dialog.FileName))
            {
                MessageBox.Show(this,"请使用 .photomind 扩展名。","保存工程");
                continue;
            }
            if (!File.Exists(dialog.FileName)) return dialog.FileName;
            MessageBox.Show(this,"此名称已有工程，请输入新名称。若需改稿，请先打开已有工程。","另存为");
        }
        return null;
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

    private async Task<string> Deliver(int doc,JsonElement body)
    {
        string parent=ExportFolder(doc);
        if (!check)
        {
            using var dialog=new FolderBrowserDialog {
                Description="选择交付位置，PhotoMind 将在此新建文件夹", UseDescriptionForTitle=true,
                InitialDirectory=parent
            };
            if (dialog.ShowDialog(this)!=DialogResult.OK) return Wire.Success(null!);
            parent=dialog.SelectedPath;
        }
        string name=SafeName(body.Field("name"));
        string dest=Path.Combine(parent,FreeName(parent,name,""));
        string response=await engine.Request("deliver",doc,body,dest);
        if (response.StartsWith("{\"ok\":true,",StringComparison.Ordinal))
            deliveries[doc]=Path.Combine(dest,Path.GetFileName(dest)+".psd");
        return response;
    }

    private static string FreeName(string parent,string name,string suffix)
    {
        string stem=name;
        for (int i=2;Path.Exists(Path.Combine(parent,stem+suffix));i++) stem=$"{name} ({i})";
        return stem;
    }

    private string ExportFolder(int doc)
    {
        // A read-only project should never prevent choosing another destination.
        string folder=Path.Combine(ProjectFolder(doc),"导出");
        try
        {
            if ((Directory.CreateDirectory(folder).Attributes & FileAttributes.ReparsePoint)==0)
                return folder;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
        return workspace;
    }

    private string ProjectFolder(int doc)
    {
        string? parent=paths.TryGetValue(doc,out var project)?Path.GetDirectoryName(project):null;
        return Directory.Exists(parent)?parent:workspace;
    }

    private string OpenDelivery(int doc,bool inEditor,bool video=false)
    {
        string? file=video?videoFile:deliveries.GetValueOrDefault(doc);
        if (file==null || !File.Exists(file))
            return Wire.Failure("找不到刚导出的文件。");
        return OpenLocation(inEditor?file:Path.GetDirectoryName(file)!,inEditor);
    }

    private string OpenLocation(string target,bool inEditor=false)
    {
        string? exe=inEditor?Photoshop():Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe");
        if (exe==null) return Wire.Failure("找不到 Photoshop，请从文件夹打开。");
        var start=new ProcessStartInfo(exe){UseShellExecute=false};
        start.ArgumentList.Add(target);
        if (check) return Wire.Success(start.ArgumentList[0]);
        using var child=Process.Start(start);
        return Wire.Success(true);
    }

    private object[] Recent() => recent.Select((path,index)=>(object)new {
        index, name=Path.GetFileNameWithoutExtension(path),path
    }).ToArray();

    private void Remember(int doc,string path)
    {
        if (!IsProject(path)) return;
        paths[doc]=path;
        recent.RemoveAll(p=>string.Equals(p,path,StringComparison.OrdinalIgnoreCase));
        recent.Insert(0,path);
        if (recent.Count>10) recent.RemoveRange(10,recent.Count-10);
        try
        {
            File.WriteAllText(RecentFile, Wire.Json(recent));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private async Task<string> Dispatch(string cmd,int doc,JsonElement body,string? dropped)
    {
        if (check && cmd=="signal") return Signal(doc,body.Field("phase"));
        if (check && cmd=="capture") return await CapturePage(body.Field("name"));
        if (check && cmd=="measure") return Measure();
        if (cmd=="nextLaunch")
        {
            if (!launches.TryDequeue(out var arg)) return Wire.Success(null!);
            if (arg is "" or "--watch") return Wire.Success(new {kind=arg==""?"session":"watch"});
            initial=arg;
            return Wire.Success(new {kind="file",path=arg});
        }
        if (cmd=="hello") return Wire.Success(new {
            workspace, maximized=WindowState==FormWindowState.Maximized, python=EngineProcess.Python, clients=clients.Keys, photoshop=Photoshop()!=null, recent=Recent(), file=initial==null?null:Path.GetFileName(initial)
        });
        if (painting?.Doc==doc && cmd is ("save" or "saveAs" or "close" or "edit" or "navigate" or
            "reload" or "preview" or "adopt" or "agentSave" or "openClient"))
            return Wire.Failure("正在创作，请先停止本轮。");
        if (cmd is "agentSave" or "agentInfo" or "agentStart" or "agentSteer" or "agentStop"
            or "agentState" or "agentFinish" or "agentRecovery")
            return await PaintingCommand(cmd,doc,body);
        if (cmd=="openClient") return OpenClient(doc,body);
        if (cmd is "liveState" or "liveSelect" or "liveEnable" or "livePair") return ReadLive(cmd,body);
        if (cmd=="recent") return Wire.Success(Recent());
        if (cmd is "importTool" or "exportTool")
        {
            var path = PickTool(cmd=="exportTool", cmd=="exportTool" ? body.Field("name") : "");
            if (path==null) return Wire.Success(null!);
            return await engine.Request(cmd,doc,body,path);
        }
        if (cmd is "open" or "liveOpen" or "recentOpen" or "initial" or "drop")
        {
            string? selected=cmd switch
            {
                "recentOpen"=>recent.Single(s=>string.Equals(s,body.Field("path"),StringComparison.OrdinalIgnoreCase)),
                "liveOpen"=>live?.SavedFile(body.GetProperty("session").GetInt32()),
                "initial"=>initial,
                "drop"=>dropped,
                _=>PickOpen()
            };
            if (selected is null) return Wire.Success(null!);
            if (!File.Exists(selected)) throw new FileNotFoundException("找不到该文件，它可能已移动。");
            string response=await engine.Request("open",doc,body,selected);
            if (response.StartsWith("{\"ok\":true,",StringComparison.Ordinal)) Remember(doc,selected);
            return response;
        }
        if (cmd=="projectFolder")
        {
            Directory.CreateDirectory(workspace);
            return OpenLocation(ProjectFolder(doc));
        }
        if (cmd=="videoFolder") return OpenDelivery(doc,false,true);
        if (cmd=="deliver") return await Deliver(doc,body);
        if (cmd is "openPSD" or "openBundle") return OpenDelivery(doc,cmd=="openPSD");
        if (cmd is "save" or "saveAs" or "export")
        {
            string? path=cmd=="save" && paths.TryGetValue(doc,out string? existing)
                ? existing : PickSave(body.Field("name"),cmd=="export"?body.Field("format"):null,doc);
            if (path==null) return Wire.Success(null!);
            var response=await engine.Request(cmd=="export"?"export":"save",doc,body,path);
            if (cmd=="export" && body.Field("format")=="mp4" && response.StartsWith("{\"ok\":true,",StringComparison.Ordinal))
                videoFile=path;
            if (cmd!="export" && response.StartsWith("{\"ok\":true,",StringComparison.Ordinal)) Remember(doc,path);
            return response;
        }
        if (cmd=="close") { paths.Remove(doc); deliveries.Remove(doc); recoveries.Remove(doc); }
        // No path from page data is forwarded as a filesystem argument.
        if (cmd is "close" or "new" or "sample" or "paste" or "copyRegion" or
            "videoInfo" or "videoStatus" or "videoCancel" or
            "warm" or "sync" or "preflight" or "status" or "reload" or "edit" or "navigate" or
            "toolCatalog" or "toolTargets" or "inspectTool" or "prepareTool" or
            "readRecipe" or "extractBrush" or "saveRecipe" or "preview" or "discard" or
            "adopt" or "timeline" or "frame" or "historyFrame" or "endReplay")
            return await engine.Request(cmd,doc,body);
        return Wire.Failure("未识别的本地操作");
    }
}
