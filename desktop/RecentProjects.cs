using System.Drawing.Imaging;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private const int CoverLimit=40;
    private readonly Dictionary<string,long> recent=new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string,Entry> listedProjects=new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string,(long stamp,string image,int[] size)> covers=new(StringComparer.OrdinalIgnoreCase);

    private void LoadRecent()
    {
        try
        {
            using var data=JsonDocument.Parse(File.ReadAllBytes(RecentFile));
            var root=data.RootElement;
            if (root.ValueKind==JsonValueKind.Array)
            {
                // Old versions kept paths only. Use file times until the next actual open.
                foreach (var item in root.EnumerateArray())
                    if (item.ValueKind==JsonValueKind.String && item.GetString() is string path &&
                        Path.IsPathFullyQualified(path) && IsProject(path)) recent[path]=0;
            }
            else if (root.ValueKind==JsonValueKind.Object)
                foreach (var item in root.EnumerateObject())
                    if (Path.IsPathFullyQualified(item.Name) && IsProject(item.Name) &&
                        item.Value.ValueKind==JsonValueKind.Number && item.Value.TryGetInt64(out long time))
                        recent[item.Name]=time;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or ArgumentException) { }
    }

    private void Remember(int doc,string path)
    {
        if (!IsProject(path)) return;
        paths[doc]=path;
        AssociateOutputs(doc,path);
        pendingProjects.Add(path);
        recent[path]=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        StoreRecent();
        if (removedPaths.Remove(path))
            try { StoreLibrary(); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private static string FileStamp(FileInfo file) =>
        FormattableString.Invariant($"{file.LastWriteTimeUtc.Ticks-DateTime.UnixEpoch.Ticks}-{file.Length}");

    private async Task RememberWatch(string path,string stamp)
    {
        // Live metadata is untrusted. Register only a displayed, up-to-date local
        // save. Never open a document, follow a link, or revive a removed record.
        if (recent.ContainsKey(path) || removedPaths.Contains(path) ||
            Path.GetFileName(path).StartsWith("canvas-",StringComparison.OrdinalIgnoreCase) &&
            string.Equals(Path.GetFileName(Path.GetDirectoryName(path)),"Agent",StringComparison.OrdinalIgnoreCase)) return;
        bool matches=await Task.Run(()=>
        {
            try
            {
                if (new DriveInfo(path[..1]).DriveType is not (DriveType.Fixed or DriveType.Removable)) return false;
                var file=new FileInfo(path);
                var parents=new Stack<DirectoryInfo>();
                for (var parent=file.Directory;parent!=null;parent=parent.Parent) parents.Push(parent);
                foreach (var parent in parents)
                    if (!parent.Exists || parent.Attributes.HasFlag(FileAttributes.ReparsePoint)) return false;
                return file.Exists && (file.Attributes & (FileAttributes.ReparsePoint|FileAttributes.Hidden|FileAttributes.System))==0
                    && FileStamp(file)==stamp;
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { return false; }
        });
        if (matches && !IsDisposed && !removedPaths.Contains(path) && recent.TryAdd(path,0)) { pendingProjects.Add(path);StoreRecent(); }
    }

    private sealed record Entry(string path,long time,string? cover,long stamp,bool missing=false,
        bool pinned=false,string? fileStamp=null);
    private const FileAttributes Excluded=FileAttributes.ReparsePoint|FileAttributes.System|FileAttributes.Hidden;

    private static bool VisibleFolder(string root,string folder)
    {
        for (var dir=new DirectoryInfo(folder);dir!=null;dir=dir.Parent)
        {
            if (dir.FullName.Equals(root,StringComparison.OrdinalIgnoreCase)) return true;
            if (!dir.Exists || (dir.Attributes&Excluded)!=0) return false;
        }
        return false;
    }

    private static void Discover(string root,string folder,Dictionary<string,long> opened)
    {
        var options=new EnumerationOptions { RecurseSubdirectories=true,
            IgnoreInaccessible=true, AttributesToSkip=Excluded };
        try
        {
            if (!VisibleFolder(root,folder)) return;
            foreach (string path in Directory.EnumerateFiles(folder,"*",options).Where(IsProject))
                opened.TryAdd(path,0);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private static Entry? Inspect(string root,string path,long used,bool known,bool fromEvent)
    {
        try
        {
            var file=new FileInfo(path);
            if (!file.Exists) return known?new(path,used,null,0,true):null;
            if (!known && ((file.Attributes&Excluded)!=0 ||
                fromEvent && !VisibleFolder(root,file.DirectoryName!) ||
                file.Name.StartsWith("canvas-",StringComparison.OrdinalIgnoreCase) &&
                path.StartsWith(Path.Combine(root,"Agent")+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)))
                return null;
            long time=Math.Max(used,new DateTimeOffset(file.LastWriteTimeUtc).ToUnixTimeMilliseconds());
            string png=Path.ChangeExtension(path,".png");
            string export=Path.Combine(file.DirectoryName!,"导出",Path.GetFileName(png));
            var image=new FileInfo(File.Exists(export)?export:png);
            bool cover=image.Exists && image.Length<=64*1024*1024 && !image.Attributes.HasFlag(FileAttributes.ReparsePoint);
            return new(path,time,cover?image.FullName:null,cover?image.LastWriteTimeUtc.Ticks:0,fileStamp:FileStamp(file));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return known?new(path,used,null,0,true):null;
        }
    }

    private object Cover(Entry f)
    {
        if (f.cover!=null && (!covers.TryGetValue(f.path,out var prior)||prior.stamp!=f.stamp))
        {
            try
            {
                using var stream=File.Open(f.cover,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete);
                using var image=Image.FromStream(stream,false,false);
                if ((long)image.Width*image.Height<=32_000_000)
                {
                    double scale=Math.Min(1,360d/Math.Max(image.Width,image.Height));
                    using var thumb=new Bitmap(image,Math.Max(1,(int)(image.Width*scale)),Math.Max(1,(int)(image.Height*scale)));
                    using var buffer=new MemoryStream();
                    thumb.Save(buffer,ImageFormat.Jpeg);
                    if (covers.Count>=CoverLimit && !covers.ContainsKey(f.path)) covers.Remove(covers.Keys.First());
                    covers[f.path]=(f.stamp,"data:image/jpeg;base64,"+Convert.ToBase64String(buffer.ToArray()),[image.Width,image.Height]);
                }
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or OutOfMemoryException or System.Runtime.InteropServices.ExternalException) { }
        }
        covers.TryGetValue(f.path,out var cached);
        bool valid=f.cover!=null && cached.stamp==f.stamp;
        return new {thumb=valid?cached.image:null,size=valid?cached.size:null};
    }

    private readonly SemaphoreSlim recentGate=new(1,1);
    private string directoryStamp=Guid.NewGuid().ToString("N");

    private static object Row(Entry f)=>new {name=Path.GetFileNameWithoutExtension(f.path),
        f.path,f.time,f.fileStamp,f.pinned,f.missing,cover=f.cover!=null};

    private async Task<string> ReadRecent(string previous,string mode)
    {
        await recentGate.WaitAsync();
        try
        {
            string root=ProjectsRoot;
            var paths=new HashSet<string>(pendingProjects,StringComparer.OrdinalIgnoreCase);
            pendingProjects.Clear();
            bool full=!CollectChanges(root,paths,out var folders) || mode=="scan";
            if (!full && (folders.Length>0 || mode=="focus"))
            {
                string prefix=Path.TrimEndingDirectorySeparator(root)+Path.DirectorySeparatorChar;
                foreach (string path in recent.Keys)
                    if (mode=="focus" && !path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase) ||
                        folders.Any(dir=>path.StartsWith(dir+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)))
                        paths.Add(path);
            }
            bool delta=previous==directoryStamp;
            if (!full && paths.Count==0 && folders.Length==0 && delta) return Wire.Success(new {stamp=directoryStamp});
            var inputs=full ? new Dictionary<string,long>(recent,StringComparer.OrdinalIgnoreCase)
                : paths.ToDictionary(path=>path,path=>recent.GetValueOrDefault(path),StringComparer.OrdinalIgnoreCase);
            if (full) foreach (string path in paths) inputs.TryAdd(path,0);
            var known=new HashSet<string>(inputs.Keys.Where(recent.ContainsKey),StringComparer.OrdinalIgnoreCase);
            var result=await Task.Run(()=>{
                if (full) Discover(root,root,inputs);
                else foreach (var folder in folders) Discover(root,folder,inputs);
                return inputs.Select(pair=>(path:pair.Key,entry:Inspect(root,pair.Key,pair.Value,
                    known.Contains(pair.Key),!full))).ToArray();
            });
            var updates=new List<Entry>();
            var removed=new List<string>();
            bool persist=false;
            foreach (var (path,entry) in result)
            {
                if (removedPaths.Contains(path) || entry==null)
                {
                    if (listedProjects.Remove(path)) removed.Add(path);
                    continue;
                }
                var next=entry with { pinned=pinnedPaths.Contains(path) };
                if (listedProjects.TryGetValue(path,out var prior) && prior==next) continue;
                listedProjects[path]=next;
                updates.Add(next);
                if (!entry.missing && recent.TryAdd(path,0)) persist=true;
            }
            if (persist) StoreRecent();
            if (updates.Count+removed.Count!=0) directoryStamp=Guid.NewGuid().ToString("N");
            if (previous==directoryStamp) return Wire.Success(new {stamp=directoryStamp});
            if (delta) return Wire.Success(new {stamp=directoryStamp,updates=updates.Select(Row),removed});
            var items=listedProjects.Values.OrderByDescending(f=>f.time)
                .ThenBy(f=>f.path,StringComparer.OrdinalIgnoreCase).Select(Row);
            return Wire.Success(new {stamp=directoryStamp,items});
        }
        catch { StopProjectWatch();throw; }
        finally { recentGate.Release(); }
    }

    private async Task<string> ReadCover(string path)
    {
        await recentGate.WaitAsync();
        try
        {
            if (!listedProjects.TryGetValue(path,out var file)) return Wire.Success(null!);
            return await Task.Run(()=>Wire.Success(Cover(file)));
        }
        finally { recentGate.Release(); }
    }
}
