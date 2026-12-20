using System.Drawing.Imaging;
using System.Security.Cryptography;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private const int CoverLimit=40;
    private readonly Dictionary<string,long> recent=new(StringComparer.OrdinalIgnoreCase);
    private Dictionary<string,Entry> listedProjects=new(StringComparer.OrdinalIgnoreCase);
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
        if (matches && !IsDisposed && !removedPaths.Contains(path) && recent.TryAdd(path,0)) StoreRecent();
    }

    private sealed record Entry(string path,long time,string? cover,long stamp,bool missing=false,
        bool pinned=false,string? fileStamp=null);
    private static Entry[] Discover(string root,Dictionary<string,long> opened)
    {
        // Merge saved work with explicit opens, without treating a scan as an open.
        // Archives may add several grouping folders above each project's own directory.
        var options=new EnumerationOptions { RecurseSubdirectories=true,
            IgnoreInaccessible=true, AttributesToSkip=FileAttributes.ReparsePoint|FileAttributes.System|FileAttributes.Hidden };
        try
        {
            string agent=Path.Combine(root,"Agent")+Path.DirectorySeparatorChar;
            foreach (string path in Directory.EnumerateFiles(root,"*",options).Where(IsProject))
                if (!path.StartsWith(agent,StringComparison.OrdinalIgnoreCase)
                    || !Path.GetFileName(path).StartsWith("canvas-",StringComparison.OrdinalIgnoreCase))
                    opened.TryAdd(path,0);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        var files=new List<Entry>();
        foreach (var (path,used) in opened)
        {
            var file=new FileInfo(path);
            if (!file.Exists)
            {
                files.Add(new(path,used,null,0,true));
                continue;
            }
            var time=Math.Max(used,new DateTimeOffset(file.LastWriteTimeUtc).ToUnixTimeMilliseconds());
            files.Add(new(path,time,null,0,fileStamp:FileStamp(file)));
        }
        return files.OrderByDescending(f=>f.time).ThenBy(f=>f.path,StringComparer.OrdinalIgnoreCase)
            .Select(f=>{
                if (f.missing) return f;
                string png=Path.ChangeExtension(f.path,".png");
                string export=Path.Combine(Path.GetDirectoryName(png)!,"导出",Path.GetFileName(png));
                var image=new FileInfo(File.Exists(export)?export:png);
                return image.Exists && image.Length<=64*1024*1024 && !image.Attributes.HasFlag(FileAttributes.ReparsePoint)
                    ? f with {cover=image.FullName,stamp=image.LastWriteTimeUtc.Ticks} : f;
            }).ToArray();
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
    private async Task<string> ReadRecent(string previous)
    {
        await recentGate.WaitAsync();
        try
        {
            string root=ProjectsRoot;
            var snapshot=new Dictionary<string,long>(recent,StringComparer.OrdinalIgnoreCase);
            var discovered=await Task.Run(()=>Discover(root,snapshot));
            var files=discovered.Where(f=>!removedPaths.Contains(f.path))
                .Select(f=>f with {pinned=pinnedPaths.Contains(f.path)}).ToArray();
            bool changed=false;
            foreach (var f in files)
                if (!f.missing && recent.TryAdd(f.path,0)) changed=true;
            if (changed) StoreRecent();
            string stamp=Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(files)));
            if (previous==stamp) return Wire.Success(new {stamp});
            listedProjects=files.ToDictionary(f=>f.path,StringComparer.OrdinalIgnoreCase);
            var items=files.Select((f,index)=>new {index,name=Path.GetFileNameWithoutExtension(f.path),
                f.path,f.time,f.fileStamp,f.pinned,f.missing,cover=f.cover!=null});
            return Wire.Success(new {stamp,items});
        }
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
