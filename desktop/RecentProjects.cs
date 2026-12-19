using System.Drawing.Imaging;
using System.Security.Cryptography;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private const int RecentLimit=40;
    private readonly Dictionary<string,long> recent=new(StringComparer.OrdinalIgnoreCase);
    private string[] listedProjects=[];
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
                foreach (var item in root.EnumerateArray().Take(RecentLimit))
                    if (item.ValueKind==JsonValueKind.String && item.GetString() is string path &&
                        Path.IsPathFullyQualified(path) && IsProject(path)) recent[path]=0;
            }
            else if (root.ValueKind==JsonValueKind.Object)
                foreach (var item in root.EnumerateObject().Take(RecentLimit))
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
        recent[path]=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        if (recent.Count>RecentLimit) recent.Remove(recent.MinBy(p=>p.Value).Key);
        if (check) return;
        string temp=RecentFile+"."+Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllText(temp,Wire.Json(recent));
            File.Move(temp,RecentFile,true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private sealed record Entry(string path,long time,string? cover,long stamp);
    // A migrated project can also occur in the old path-only history. Suppress
    // only a verified copy, and show both if either file is subsequently edited.
    private static bool SameCopy(string original,string copy)
    {
        try
        {
            var a=new FileInfo(original);
            var b=new FileInfo(copy);
            if (a.Length!=b.Length || a.LastWriteTimeUtc!=b.LastWriteTimeUtc) return false;
            using var left=a.OpenRead();
            using var right=b.OpenRead();
            return SHA256.HashData(left).SequenceEqual(SHA256.HashData(right));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return false; }
    }
    private static Entry[] Discover(string root,Dictionary<string,long> opened)
    {
        // Only the project root, client and title folders. Skip directory links.
        var options=new EnumerationOptions { RecurseSubdirectories=true, MaxRecursionDepth=2,
            IgnoreInaccessible=true, AttributesToSkip=FileAttributes.ReparsePoint|FileAttributes.System|FileAttributes.Hidden };
        try
        {
            foreach (string path in Directory.EnumerateFiles(root,"*",options).Where(IsProject))
                opened.TryAdd(path,0);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        var files=new List<Entry>();
        foreach (var (path,used) in opened)
        {
            var file=new FileInfo(path);
            if (!file.Exists) continue;
            var time=Math.Max(used,new DateTimeOffset(file.LastWriteTimeUtc).ToUnixTimeMilliseconds());
            files.Add(new(path,time,null,0));
        }
        return files.OrderByDescending(f=>f.time).ThenBy(f=>f.path,StringComparer.OrdinalIgnoreCase)
            .Take(RecentLimit).Select(f=>{
                string png=Path.ChangeExtension(f.path,".png");
                string export=Path.Combine(Path.GetDirectoryName(png)!,"导出",Path.GetFileName(png));
                var image=new FileInfo(File.Exists(export)?export:png);
                return image.Exists && image.Length<=64*1024*1024 && !image.Attributes.HasFlag(FileAttributes.ReparsePoint)
                    ? f with {cover=image.FullName,stamp=image.LastWriteTimeUtc.Ticks} : f;
            }).ToArray();
    }

    private object Card(Entry f,int index)
    {
        string name=Path.GetFileNameWithoutExtension(f.path);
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
                    covers[f.path]=(f.stamp,"data:image/jpeg;base64,"+Convert.ToBase64String(buffer.ToArray()),[image.Width,image.Height]);
                }
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or OutOfMemoryException or System.Runtime.InteropServices.ExternalException) { }
        }
        covers.TryGetValue(f.path,out var cached);
        bool valid=f.cover!=null && cached.stamp==f.stamp;
        return new {index,name,f.path,f.time,thumb=valid?cached.image:null,size=valid?cached.size:null};
    }

    private readonly SemaphoreSlim recentGate=new(1,1);
    private async Task<string> ReadRecent(string previous)
    {
        await recentGate.WaitAsync();
        try
        {
            string root=ProjectsRoot;
            var snapshot=new Dictionary<string,long>(recent,StringComparer.OrdinalIgnoreCase);
            var files=await Task.Run(()=>Discover(root,snapshot));
            string stamp=Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(files)));
            if (previous==stamp) return Wire.Success(new {stamp});
            var prefix=Path.TrimEndingDirectorySeparator(root)+Path.DirectorySeparatorChar;
            bool inside(Entry f)=>f.path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase);
            var visible=await Task.Run(()=>files.Where(f=>inside(f) || snapshot[f.path]>0 ||
                !files.Any(other=>inside(other) && Path.GetFileName(f.path)==Path.GetFileName(other.path)
                    && SameCopy(f.path,other.path))).ToArray());
            string answer=await Task.Run(()=>Wire.Success(new {stamp,items=visible.Select(Card).ToArray()}));
            listedProjects=visible.Select(f=>f.path).ToArray();
            foreach (string key in covers.Keys.Except(listedProjects,StringComparer.OrdinalIgnoreCase).ToArray()) covers.Remove(key);
            return answer;
        }
        finally { recentGate.Release(); }
    }
}
