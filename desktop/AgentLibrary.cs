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

    internal bool Pinned(Installation row)
    {
        if (!Available(row.pack)) return false;
        // A busy file can postpone reconciliation. Keep an interrupted
        // publication pinned until the original installation is resolved.
        try { return PluginFiles.Present(Entry(row.pack.id)) || PluginFiles.Present(Withdrawal(row)); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return true; }
    }

    private IEnumerable<string> Entries()=>Directory.EnumerateFiles(directory,"shared-*.jsonl")
        .Select(f=>Path.GetFileNameWithoutExtension(f)["shared-".Length..])
        .Where(Pack.ValidId);

    internal HashSet<string> Published()
    {
        if (!Directory.Exists(directory)) return [];
        try
        {
            RequireDirectory();
            return Entries().ToHashSet();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException) { return []; }
    }
    internal void Revoke(string id)
    {
        if (!PluginFiles.Present(directory)) return;
        RequireDirectory();
        ForgetWithdrawal(id);
        File.Delete(Entry(id));
    }

    // Only the current installation can reclaim a suspended snapshot. The
    // SDK discovers shared-*.jsonl exclusively. A rename hides it atomically.
    private string Withdrawal(Installation row)
    {
        var pin=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(Wire.Json(row))));
        return Path.Combine(directory,$"withdrawn-{row.pack.id}_{pin}.jsonl");
    }
    private void ForgetWithdrawal(string id)
    {
        foreach (var file in Directory.EnumerateFiles(directory,$"withdrawn-{id}_*.jsonl"))
            if (WithdrawalId(file)==id) File.Delete(file);
    }
    private static string? WithdrawalId(string file)
    {
        var name=Path.GetFileNameWithoutExtension(file);
        if (name.Length<"withdrawn-".Length+65 || name[^65]!='_' ||
            !name[^64..].All(char.IsAsciiHexDigit)) return null;
        var id=name["withdrawn-".Length..^65];
        return Pack.ValidId(id)?id:null;
    }
    internal string? Suspend(Installation row)
    {
        if (!PluginFiles.Present(directory)) return null;
        RequireDirectory();
        var id=row.pack.id;
        // If the previous attempt is still hidden, it hasn't been verified
        // this session. Leave it hidden until the new index commits.
        if (!PluginFiles.Present(Entry(id))) return null;
        string hidden=Withdrawal(row);
        File.Move(Entry(id),hidden,true);
        return hidden;
    }
    internal void DiscardWithdrawal(Installation row)
    {
        if (!PluginFiles.Present(directory)) return;
        RequireDirectory();
        File.Delete(Withdrawal(row));
    }
    internal void Finish(string id,string hidden,bool restore)
    {
        if (restore && !PluginFiles.Present(Entry(id))) File.Move(hidden,Entry(id));
        else File.Delete(hidden);
    }
    internal bool Reconcile(IReadOnlyDictionary<string,Installation> installed,
        Func<string,bool> deferred,Func<Installation,byte[]> verifiedBytes)
    {
        if (!PluginFiles.Present(directory)) return true;
        RequireDirectory();
        bool complete=true;
        bool Matches(string file,Installation row,bool restoring)
        {
            if (!row.Active || !Available(row.pack)) return false;
            // A sharing violation is inconclusive. Let the caller retry on
            // next launch. Only a verified mismatch may revoke an active pin.
            byte[] expected;
            try
            {
                var data=row.digest==null?null:verifiedBytes(row);
                if (restoring)
                {
                    var payload=data==null?null:PluginPackage.Parse(data);
                    if (payload!=null && Wire.Json(payload.Manifest)!=Wire.Json(row.pack)) return false;
                    expected=Encoding.UTF8.GetBytes(Prepare(row,payload).Contents);
                }
                else expected=Encoding.UTF8.GetBytes(Header(row.pack)+"\n");
            }
            catch (Exception e) when (e is InvalidDataException or FileNotFoundException
                or DirectoryNotFoundException or System.Text.Json.JsonException) { return false; }
            using var input=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete);
            if (restoring ? input.Length!=expected.Length :
                input.Length<=expected.Length || input.Length>expected.Length+PluginPackage.MaxBytes) return false;
            var stored=new byte[expected.Length];
            input.ReadExactly(stored);
            return stored.AsSpan().SequenceEqual(expected);
        }
        foreach (var hidden in Directory.EnumerateFiles(directory,"withdrawn-*.jsonl"))
        {
            if (WithdrawalId(hidden) is not { } id || deferred(id)) continue;
            try { Finish(id,hidden,installed.TryGetValue(id,out var row) && hidden==Withdrawal(row) && Matches(hidden,row,true)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { complete=false; }
        }
        foreach (var id in Entries())
        {
            // An unavailable index must never turn unrelated files into removal candidates.
            if (!installed.TryGetValue(id,out var row)) continue;
            var file=Entry(id);
            try { if (!Matches(file,row,false)) File.Delete(file); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { complete=false; }
        }
        return complete;
    }
    internal sealed record Publication(Installation Owner,string Header,string Data)
    {
        internal string Contents=>Header+"\n"+Data;
    }

    private static string Header(Pack p)=>Wire.Json(new {api=1,p.id,p.name,p.version,tools=p.tools??[],
        colors=p.swatches?.Length??0,canvases=p.canvases?.Length??0});

    internal static Publication Prepare(Installation row,PluginPackage? payload)
    {
        var p=row.pack;
        if (!row.Active || !Available(p) || (p.api==2 && payload==null))
            throw new InvalidDataException(UiText.T("插件未提供此功能。"));
        // Two UTF-8 JSON records, exchanged by one rename. Discovery reads
        // only the first line. Resolution validates the second as a data pack.
        var summary=Header(p);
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
        return new(row,summary,body);
    }

    internal void Publish(Publication snapshot)
    {
        Directory.CreateDirectory(directory);
        RequireDirectory();
        var file=Entry(snapshot.Owner.pack.id);
        var temp=file+"."+Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllText(temp,snapshot.Contents);
            File.Move(temp,file,true);
            // Any interrupted copy is now superseded. Reconcile can clean it
            // on restart. Do not report a failed publish after the rename.
            try { ForgetWithdrawal(snapshot.Owner.pack.id); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
        finally { File.Delete(temp); }
    }
}
