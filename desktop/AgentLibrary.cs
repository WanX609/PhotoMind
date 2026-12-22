using System.Security.Cryptography;
using System.Text;

namespace PhotoMind;

// Explicitly published, per-user data. The SDK never sees the private
// installation index, grant tokens, template text, host paths or view scripts.
internal sealed class AgentLibrary(string root)
{
    private readonly string directory=Path.Combine(root,"AgentLibrary");
    private string Entry(string id)=>Path.Combine(directory,"shared-"+id+".jsonl");
    private void RequireDirectory()
    {
        if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint))
            throw new InvalidDataException(UiText.T("插件目录不能是链接。"));
    }
    internal static bool Available(Pack pack)=>pack.tools is {Length:>0} ||
        pack.swatches is {Length:>0} || pack.canvases is {Length:>0};

    internal bool IsPublished(string id)=>File.Exists(Entry(id));

    internal HashSet<string> Published()
    {
        if (!Directory.Exists(directory)) return [];
        try
        {
            RequireDirectory();
            return Directory.EnumerateFiles(directory,"shared-*.jsonl")
                .Select(f=>Path.GetFileNameWithoutExtension(f)["shared-".Length..])
                .Where(Pack.ValidId).ToHashSet();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException) { return []; }
    }
    internal void Revoke(string id)
    {
        if (!IsPublished(id)) return;
        RequireDirectory();
        File.Delete(Entry(id));
    }

    internal void Publish(Installation row,PluginPackage? payload)
    {
        var p=row.pack;
        if (!row.Active || !Available(p) || (p.api==2 && payload==null))
            throw new InvalidDataException(UiText.T("插件未提供此功能。"));
        // Two UTF-8 JSON records, exchanged by one rename. Discovery reads
        // only the first line. Resolution validates the second as a data pack.
        var summary=Wire.Json(new {api=1,p.id,p.name,p.version,tools=p.tools??[],
            colors=p.swatches?.Length??0,canvases=p.canvases?.Length??0});
        var key=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(p.id)))[..24].ToLowerInvariant();
        var manifest=new Dictionary<string,object>{
            ["api"]=2,["id"]="shared.p"+key,["name"]=p.name,["description"]=p.id,["version"]=p.version
        };
        if (p.swatches is {Length:>0}) manifest["swatches"]=p.swatches;
        if (p.canvases is {Length:>0}) manifest["canvases"]=p.canvases;
        var package=new Dictionary<string,object>{["manifest"]=manifest};
        if (payload?.Tools is {Count:>0} tools) package["techniques"]=tools;
        var body=Wire.Json(new {package});
        if (Encoding.UTF8.GetByteCount(body)>PluginPackage.MaxBytes || Encoding.UTF8.GetByteCount(summary)>=16384)
            throw new InvalidDataException(UiText.T("插件文件过大。"));
        Directory.CreateDirectory(directory);
        RequireDirectory();
        var file=Entry(p.id);
        var temp=file+"."+Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllText(temp,summary+"\n"+body);
            File.Move(temp,file,true);
        }
        finally { File.Delete(temp); }
    }
}
