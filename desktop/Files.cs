using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private const string Native = "PhotoMind 原生工程|*.impasto";
    private const string Images = "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.tif;*.tiff;*.avif";
    private const string Drafts = "*.photomind.json;*.impasto-ui.json";
    private const string Filters = "所有支持的文件|*.impasto;" + Images + ";" + Drafts + "|" + Native +
        "|图像|" + Images + "|分层草稿|" + Drafts;
    private const string Deliveries = "PNG 图像|*.png|Photoshop 分层文档|*.psd|OpenRaster 分层文档|*.ora|JPEG 图像（白底）|*.jpg|WebP 图像|*.webp|TIFF 图像|*.tiff";
    private static readonly string[] Formats = ["png","psd","ora","jpg","webp","tiff"];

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
        if (check) return Path.Combine(workspace, "舟与海.impasto");
        using var dialog = new OpenFileDialog
        {
            Title="打开工程或图像",Filter=Filters,CheckFileExists=true,RestoreDirectory=true,
            InitialDirectory=Directory.Exists(workspace)?workspace:null
        };
        return dialog.ShowDialog(this)==DialogResult.OK?dialog.FileName:null;
    }

    private string? PickSave(string rawName, string? extension)
    {
        string name = Path.GetFileNameWithoutExtension(rawName);
        foreach (char c in Path.GetInvalidFileNameChars()) name=name.Replace(c,'_');
        if (string.IsNullOrWhiteSpace(name) || name is "." or "..") name="未命名工程";
        int index=Array.IndexOf(Formats,extension);
        if (extension != null && index<0) throw new ArgumentException("不支持此导出格式");
        if (check) return Path.Combine(workspace, name+"."+(extension??"impasto"));
        Directory.CreateDirectory(workspace);
        using var dialog=new SaveFileDialog
        {
            Title=extension==null?"保存原生工程 · 请选择新文件名":"导出图像",
            Filter=extension==null?Native:Deliveries, FilterIndex=index<0?1:index+1,
            OverwritePrompt=extension!=null, FileName=name, DefaultExt=extension??"impasto",
            RestoreDirectory=true,InitialDirectory=workspace,AddExtension=true
        };
        while (dialog.ShowDialog(this)==DialogResult.OK)
        {
            if (extension!=null || !File.Exists(dialog.FileName)) return dialog.FileName;
            MessageBox.Show(this,"此名称已有工程，请输入新名称。若需改稿，请先打开已有工程。","另存为");
        }
        return null;
    }

    private object[] Recent() => recent.Select((path,index)=>(object)new {
        index, name=Path.GetFileNameWithoutExtension(path),path
    }).ToArray();

    private void Remember(int doc,string path)
    {
        if (!Path.GetExtension(path).Equals(".impasto",StringComparison.OrdinalIgnoreCase)) return;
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
        if (cmd=="hello") return Wire.Success(new {
            workspace, python=EngineProcess.Python, clients=clients.Keys, recent=Recent(), file=initial==null?null:Path.GetFileName(initial)
        });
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
        if (cmd is "save" or "saveAs" or "export")
        {
            string? path=cmd=="save" && paths.TryGetValue(doc,out string? existing)
                ? existing : PickSave(body.Field("name"),cmd=="export"?body.Field("format"):null);
            if (path==null) return Wire.Success(null!);
            var response=await engine.Request(cmd=="export"?"export":"save",doc,body,path);
            if (cmd!="export" && response.StartsWith("{\"ok\":true,",StringComparison.Ordinal)) Remember(doc,path);
            return response;
        }
        if (cmd=="close") paths.Remove(doc);
        // No path from page data is forwarded as a filesystem argument.
        if (cmd is "close" or "new" or "sample" or "paste" or "copyRegion" or
            "warm" or "sync" or "status" or "reload" or "edit" or "navigate" or
            "toolCatalog" or "toolTargets" or "inspectTool" or "prepareTool" or
            "listRecipes" or "readRecipe" or "extractBrush" or "saveRecipe" or "preview" or "discard" or
            "adopt" or "timeline" or "frame" or "historyFrame" or "endReplay")
            return await engine.Request(cmd,doc,body);
        return Wire.Failure("未识别的本地操作");
    }
}
