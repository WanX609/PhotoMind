using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // Shared with impasto.projects. Null means the system default or follow
    // the current document. Never move documents, tools or recovery files.
    private sealed record Locations(string? projects=null, string? exports=null);
    private Locations locations=new();
    private bool locationError;
    private string LocationsFile => Path.Combine(check ? workspace : profile, "locations.json");
    private string ProjectsRoot => locations.projects ?? workspace;
    private string ProjectFolder(int doc) =>
        paths.TryGetValue(doc,out var path) ? Path.GetDirectoryName(path)! : ProjectsRoot;
    private string ExportFolder(int doc) =>
        locations.exports ?? Path.Combine(ProjectFolder(doc),"导出");

    private void LoadLocations()
    {
        try
        {
            var next=JsonSerializer.Deserialize<Locations>(File.ReadAllBytes(LocationsFile))
                ?? throw new JsonException();
            foreach (var path in new[] { next.projects,next.exports })
                if (path!=null && (!Path.IsPathFullyQualified(path) || Path.GetFullPath(path)!=path))
                    throw new JsonException();
            locations=next;
        }
        catch (Exception ex) when (ex is FileNotFoundException or DirectoryNotFoundException) { }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or JsonException)
        {
            locationError=true;
        }
    }

    private void StoreLocations(Locations next)
    {
        string tmp=LocationsFile+"."+Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllText(tmp,Wire.Json(next));
            File.Move(tmp,LocationsFile,true);
            if (next.projects!=locations.projects) { watchRetry.Stop();StopProjectWatch(); }
            locations=next;
            locationError=false;
        }
        finally { File.Delete(tmp); }
    }

    private static void RequireFolder(string path)
    {
        // Don't re-create a missing custom folder on a disconnected or
        // re-mounted drive. An explicit choice in Settings can replace it.
        if (!Directory.Exists(path) || new DirectoryInfo(path).LinkTarget!=null)
            throw new IOException(UiText.T("文件夹不可用，请检查磁盘或更改「保存与导出」设置。")+"\n"+path);
    }

    private static string ValidateSelection(string path)
    {
        string folder=Path.TrimEndingDirectorySeparator(Path.GetFullPath(path));
        RequireFolder(folder);
        if (folder.Equals(Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory),StringComparison.OrdinalIgnoreCase)
            || folder.StartsWith(AppContext.BaseDirectory,StringComparison.OrdinalIgnoreCase))
            throw new IOException(UiText.T("请选择 PhotoMind 安装目录以外的文件夹，避免更新时丢失作品。"));
        try
        {
            using var probe=new FileStream(Path.Combine(folder,".photomind-"+Guid.NewGuid().ToString("N")),
                FileMode.CreateNew,FileAccess.Write,FileShare.None,1,FileOptions.DeleteOnClose);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new IOException(UiText.T("这个文件夹无法写入，请选择其他位置。"),ex);
        }
        return folder;
    }

    private string EnsureFolder(int doc,bool export=false)
    {
        bool saved=paths.ContainsKey(doc);
        if (locationError && (export || !saved))
            throw new IOException(UiText.T("无法读取保存位置，请在「保存与导出」中恢复默认或重新选择。"));
        if (export && locations.exports is string fixedFolder)
        {
            RequireFolder(fixedFolder);
            return fixedFolder;
        }
        string folder=ProjectFolder(doc);
        if (!saved && locations.projects==null) Directory.CreateDirectory(folder);
        else if (!saved) RequireFolder(folder);
        else if (!Directory.Exists(folder)) throw new IOException(UiText.T("工程所在的文件夹已移动或不可用。"));
        if (!export) return folder;
        string dest=ExportFolder(doc);
        if ((Directory.CreateDirectory(dest).Attributes & FileAttributes.ReparsePoint)!=0)
            throw new IOException(UiText.T("导出文件夹不能指向其他位置。"));
        return dest;
    }

    private string? PickLocation(bool projects)
    {
        // Self-tests only target disposable subdirectories of their own run.
        if (check)
            return Directory.CreateDirectory(Path.Combine(workspace,projects?UiText.T("作品位置"):UiText.T("固定导出"))).FullName;
        using var dialog=new FolderBrowserDialog {
            Description=projects?UiText.T("选择新工程的作品文件夹"):UiText.T("选择固定导出文件夹"),
            UseDescriptionForTitle=true,
            InitialDirectory=projects?ProjectsRoot:locations.exports??ProjectsRoot
        };
        return dialog.ShowDialog(this)==DialogResult.OK ? dialog.SelectedPath : null;
    }

    private async Task<string> LocationCommand(int doc,JsonElement body)
    {
        // Paths come from the OS picker or the native document map, never
        // from an arbitrary string supplied by the WebView.
        string action=body.Field("action");
        switch (action)
        {
            case "chooseProjects": case "chooseExports":
                bool projects=action=="chooseProjects";
                if (PickLocation(projects) is string selected)
                {
                    string folder=await Task.Run(()=>ValidateSelection(selected));
                    StoreLocations(projects ? locations with { projects=folder } : locations with { exports=folder });
                }
                break;
            case "resetProjects": StoreLocations(locations with { projects=null }); break;
            case "resetExports": StoreLocations(locations with { exports=null }); break;
            case "openExports": return OpenLocation(EnsureFolder(doc,true));
            case "status": break;
            default: return Wire.Failure(UiText.T("未识别的位置设置"));
        }
        return Wire.Success(new {
            projects=ProjectsRoot, exports=ExportFolder(doc), customProjects=locations.projects!=null,
            fixedExports=locations.exports!=null, saved=paths.ContainsKey(doc), locationError
        });
    }
}
