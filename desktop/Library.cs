using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private readonly HashSet<string> pinnedPaths=new(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> removedPaths=new(StringComparer.OrdinalIgnoreCase);
    private string LibraryFile => Path.Combine(check?workspace:profile,"library.json");
    private sealed record LibraryOptions(string[] pinned,string[] hidden);

    private static void WriteSettings(string file,object value)=>WriteJson(file,Wire.Json(value));
    private static void WriteJson(string file,string json)
    {
        string temp=file+"."+Guid.NewGuid().ToString("N");
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            File.WriteAllText(temp,json);
            File.Move(temp,file,true);
        }
        finally { File.Delete(temp); }
    }

    private void LoadLibrary()
    {
        try
        {
            var data=JsonSerializer.Deserialize<LibraryOptions>(File.ReadAllBytes(LibraryFile));
            if (data is not { pinned:not null,hidden:not null }) return;
            foreach (string p in data.pinned)
                if (!string.IsNullOrEmpty(p) && Path.IsPathFullyQualified(p) && IsProject(p)) pinnedPaths.Add(p);
            foreach (string p in data.hidden)
                if (!string.IsNullOrEmpty(p) && Path.IsPathFullyQualified(p) && IsProject(p)) removedPaths.Add(p);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or ArgumentException) { }
    }

    private void StoreLibrary() => WriteSettings(LibraryFile,new LibraryOptions([..pinnedPaths],[..removedPaths]));

    private void StoreRecent()
    {
        try { WriteSettings(RecentFile,recent); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private static void CheckSource(string path)
    {
        var info=new FileInfo(path);
        if (!info.Exists || info.LinkTarget!=null)
            throw new IOException(UiText.T("请先重新定位工程，或打开实际文件。"));
        if (File.Exists(path+"-wal") || File.Exists(path+"-journal"))
            throw new IOException(UiText.T("工程正在写入或需要恢复，请稍后再试。"));
    }

    private async Task<string> LibraryCommand(JsonElement body)
    {
        await recentGate.WaitAsync();
        try
        {
            string action=body.Field("action");
            if (!listedProjects.TryGetValue(body.Field("path"),out var entry))
                return Wire.Failure(UiText.T("目录已更新，请重新选择工程。"));
            string file=entry.path;
            int owner=paths.FirstOrDefault(pair=>pair.Value.Equals(file,StringComparison.OrdinalIgnoreCase)).Key;
            if (action=="folder") return OpenLocation(Path.GetDirectoryName(file)!);
            pendingProjects.Add(file);
            if (action=="pin" || action=="unpin")
            {
                if (action=="pin") pinnedPaths.Add(file); else pinnedPaths.Remove(file);
                StoreLibrary();
                return Wire.Success(true);
            }
            if (openingFiles.Values.Any(job=>job.file.Equals(file,StringComparison.OrdinalIgnoreCase)))
                return Wire.Failure(UiText.T("请先完成或取消打开这幅工程。"));
            if (action=="remove")
            {
                pinnedPaths.Remove(file);
                removedPaths.Add(file);
                StoreLibrary();
                recent.Remove(file);
                StoreRecent();
                return Wire.Success(true);
            }
            string dest;
            if (action=="locate")
            {
                if (File.Exists(file)) return Wire.Failure(UiText.T("工程已重新连接，直接打开即可。"));
                if (owner!=0) return Wire.Failure(UiText.T("请先另存修改并关闭该画布，再重新定位。"));
                if (check) dest=Path.Combine(workspace,"重新定位.photomind");
                else
                {
                    using var pick=new OpenFileDialog {Title=UiText.T("重新定位 {0}",Path.GetFileName(file)),
                        Filter=ReadNative,CheckFileExists=true,RestoreDirectory=true};
                    if (pick.ShowDialog(this)!=DialogResult.OK) return Wire.Success(null!);
                    dest=pick.FileName;
                }
                if (!IsProject(dest)) return Wire.Failure(UiText.T("请选择 PhotoMind 工程。"));
                string result=await engine.Request("validateProject",0,body,dest);
                if (!result.StartsWith("{\"ok\":true,",StringComparison.Ordinal)) return result;
            }
            else
            {
                CheckSource(file);
                string parent=Path.GetDirectoryName(file)!;
                string stem=Path.GetFileNameWithoutExtension(file);
                if (action=="copy")
                {
                    dest=Path.Combine(parent,FreeName(parent,stem+" "+UiText.T("副本"),".photomind")+".photomind");
                    // Source comes exclusively from the native catalog. Never pass a page path.
                    var packet=JsonSerializer.SerializeToElement(new {source=file});
                    string result=await engine.Request("projectCopy",owner,packet,dest);
                    if (!result.StartsWith("{\"ok\":true,",StringComparison.Ordinal)) return result;
                    pendingProjects.Add(dest);
                    recent[dest]=0;
                    StoreRecent();
                    using var reply=JsonDocument.Parse(result);
                    string revision=reply.RootElement.GetProperty("data").Field("revision");
                    return Wire.Success(new {path=dest,fileStamp=FileStamp(new FileInfo(dest)),revision});
                }
                if (action!="rename") return Wire.Failure(UiText.T("未知的工程操作。"));
                if (owner!=0 || live?.Writing(file)==true)
                    return Wire.Failure(UiText.T("请先关闭这幅工程并结束创作，再重命名。"));
                string name=body.Field("name").Trim();
                if (string.IsNullOrWhiteSpace(name) || name!=SafeName(name) || name.Length>150)
                    return Wire.Failure(UiText.T("名称含有不支持的字符或过长。"));
                dest=Path.Combine(parent,name+Path.GetExtension(file));
                if (dest==file) return Wire.Success(null!);
                if (File.Exists(dest)) return Wire.Failure(UiText.T("已有同名工程。"));
                // Move only the project. Exports and artist files are independent.
                File.Move(file,dest,false);
            }
            bool pinned=pinnedPaths.Remove(file);
            if (pinned) pinnedPaths.Add(dest);
            removedPaths.Remove(dest);
            MoveOutputs(file,dest);
            recent.Remove(file);
            pendingProjects.Add(dest);
            recent[dest]=Math.Max(recent.GetValueOrDefault(dest),entry.time);
            StoreRecent();
            StoreLibrary();
            return Wire.Success(new {path=dest,fileStamp=FileStamp(new FileInfo(dest))});
        }
        finally { recentGate.Release(); }
    }
}
