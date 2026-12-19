using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace PhotoMind;

// API 1 is declarative. Packs cannot bring code, file paths, executables or arbitrary
// tool handlers into the WebView, the drawing worker or an Agent's prompt.
internal sealed record PackCommand(string name,string text);
internal sealed record PackCanvas(string name,int width,int height);
internal sealed record Pack(int api,string id,string version,string name,string description,
    bool liveEditor=false,PackCommand[]? commands=null,PackCanvas[]? canvases=null)
{
    internal const string FirstParty="photomind.collaboration";
    private static bool Text(string? s,int limit) => !string.IsNullOrWhiteSpace(s) &&
        s.Length<=limit && !s.Any(char.IsControl);
    internal void Validate(bool official)
    {
        if (api!=1) throw new InvalidDataException("插件需要不同版本的 PhotoMind 接口。");
        if (!Text(id,72) || !Regex.IsMatch(id,@"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+$") ||
            !Text(name,44) || !Text(description,256) || !Text(version,26) ||
            !Regex.IsMatch(version,@"^\d+\.\d+\.\d+$") || !Version.TryParse(version,out _))
            throw new InvalidDataException("请检查插件编号、名称和版本。");
        if (official ? id!=FirstParty || !liveEditor : id.StartsWith("photomind.") || liveEditor)
            throw new InvalidDataException("此扩展点仅提供给 PhotoMind 内置来源。");
        if ((commands?.Length??0)>12 || (canvases?.Length??0)>12 ||
            (!liveEditor && (commands?.Length??0)+(canvases?.Length??0)==0) ||
            (commands??[]).Any(c=>c==null||!Text(c.name,32)||!Text(c.text,1000)) ||
            (canvases??[]).Any(c=>c==null||!Text(c.name,32)||c.width is <1 or >8192||
                c.height is <1 or >8192 || c.width*c.height>16000000))
            throw new InvalidDataException("插件的指令或画布预设不符合要求。");
    }
}

internal sealed partial class MainForm
{
    private sealed record Installation(Pack pack,string source,bool enabled,Pack? previous=null);
    private const int MaxPackBytes=64*1024;
    private const string OfflineChannel="catalog";
    private string PluginFile=>Path.Combine(check?workspace:profile,"plugins.json");
    private readonly SemaphoreSlim pluginQueue=new(1,1);
    private readonly Dictionary<string,Installation> plugins=[];
    private string? pluginProblem;
    private (Pack pack,string source,string ticket)? pendingPlugin;
    private CancellationTokenSource? pluginFetch;
    private static readonly JsonSerializerOptions PackJson=new() {
        MaxDepth=8, UnmappedMemberHandling=JsonUnmappedMemberHandling.Disallow
    };

    private static Pack ParsePack(byte[] bytes,bool official)
    {
        if (bytes.Length>MaxPackBytes) throw new InvalidDataException("插件文件不能超过 64 KB。");
        var pack=JsonSerializer.Deserialize<Pack>(bytes,PackJson)??throw new InvalidDataException("插件文件为空。");
        pack.Validate(official);
        return pack;
    }

    private void LoadPlugins()
    {
        if (!File.Exists(PluginFile)) return;
        try
        {
            if (new FileInfo(PluginFile).Length>8*1024*1024) throw new InvalidDataException();
            var rows=JsonSerializer.Deserialize<Installation[]>(File.ReadAllBytes(PluginFile),PackJson);
            if (rows==null || rows.Length>32) throw new InvalidDataException();
            foreach (var row in rows)
            {
                if (row?.pack==null || string.IsNullOrEmpty(row.source)) throw new InvalidDataException();
                row.pack.Validate(row.source==OfflineChannel);
                row.previous?.Validate(row.source==OfflineChannel);
                if (row.previous!=null && row.previous.id!=row.pack.id) throw new InvalidDataException();
                plugins.Add(row.pack.id,row);
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or ArgumentException or InvalidDataException)
        {
            // A bad registry never blocks startup or causes an empty registry to be written back.
            plugins.Clear();
            pluginProblem="插件配置未能读取，已暂停加载。重新安装前会保留原文件。";
        }
    }

    private bool CollaborationEnabled=>plugins.TryGetValue(Pack.FirstParty,out var pack)&&pack.enabled;
    private object Contributions()=>plugins.Values.Where(r=>r.enabled).Select(r=>r.pack).ToArray();
    private object PluginState()=>new {
        installed=plugins.Values.Select(x=>new { x.pack,x.enabled,source=x.source==OfflineChannel?"PhotoMind":x.source,previous=x.previous?.version }),
        error=pluginProblem, active=Contributions()
    };

    private void ChangePlugin(string id,Installation? next)
    {
        var rows=plugins.Values.Where(r=>r.pack.id!=id).ToList();
        if (next!=null) rows.Add(next);
        if (rows.Count>32) throw new InvalidDataException("已达到 32 个插件的上限。");
        if (pluginProblem!=null&&File.Exists(PluginFile))
            File.Copy(PluginFile,PluginFile+".backup-"+Guid.NewGuid().ToString("N"));
        WriteSettings(PluginFile,rows);
        pluginProblem=null;
        if (next==null) plugins.Remove(id);
        else plugins[id]=next;
    }

    private static Uri? CatalogUri()
    {
        string config=Path.Combine(AppContext.BaseDirectory,"UpdateSource.txt");
        if (!File.Exists(config)) return null;
        var source=File.ReadAllText(config).Trim().TrimEnd('/')+"/";
        if (Uri.TryCreate(source,UriKind.Absolute,out var root)&&root.Scheme=="https"&&
            root.UserInfo==""&&root.Fragment==""&&root.Query=="")
            return new Uri(root,"plugins/"+Pack.FirstParty+".pmpack");
        return null;
    }

    private static async Task<byte[]> DownloadPack(string source,CancellationToken token)
    {
        if (!Uri.TryCreate(source,UriKind.Absolute,out var url) || url.Scheme!="https" ||
            url.UserInfo!="" || url.IsLoopback || url.Fragment!="" || url.Query!="" ||
            !url.AbsolutePath.EndsWith(".pmpack",StringComparison.OrdinalIgnoreCase) || source.Length>1024)
            throw new InvalidDataException("请填写完整的 HTTPS .pmpack 文件地址，不含账号或查询参数。");
        using var client=new HttpClient(new HttpClientHandler { AllowAutoRedirect=false,UseCookies=false });
        using var response=await client.GetAsync(url,HttpCompletionOption.ResponseHeadersRead,token);
        response.EnsureSuccessStatusCode();
        if (response.Content.Headers.ContentLength>MaxPackBytes) throw new InvalidDataException("插件文件过大。");
        using var stream=await response.Content.ReadAsStreamAsync(token);
        byte[] contents=new byte[MaxPackBytes+1];
        int n=await stream.ReadAtLeastAsync(contents,contents.Length,false,token);
        if (n>MaxPackBytes) throw new InvalidDataException("插件文件过大。");
        return contents[..n];
    }

    private async Task<Pack> FetchPack(string source,bool offline,CancellationToken token)
    {
        bool official=source==OfflineChannel;
        if (official && !offline && CatalogUri() is Uri url)
            return ParsePack(await DownloadPack(url.AbsoluteUri,token),true);
        if (!official && !Path.IsPathFullyQualified(source))
            return ParsePack(await DownloadPack(source,token),false);
        string file=official?Path.Combine(AppContext.BaseDirectory,"plugins",Pack.FirstParty+".pmpack"):source;
        if (!file.EndsWith(".pmpack",StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("请选择 .pmpack 插件。");
        using var stream=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.Read,4096,true);
        if (stream.Length>MaxPackBytes) throw new InvalidDataException("插件文件过大。");
        var data=new byte[stream.Length];
        await stream.ReadExactlyAsync(data,token);
        return ParsePack(data,official);
    }

    private async Task<string> PluginCommand(JsonElement body)
    {
        string op=body.Field("op"),id=body.Field("id");
        if (op=="cancel") { pluginFetch?.Cancel();return Wire.Success(true); }
        await pluginQueue.WaitAsync();
        try
        {
            plugins.TryGetValue(id,out var found);
            if (op=="list") return Wire.Success(new { state=PluginState(),remote=CatalogUri()!=null });
            if (op is "check" or "file" or "official" or "offline" or "url")
            {
                pendingPlugin=null;
                string source=OfflineChannel;
                if (op=="check") source=found?.source??throw new InvalidDataException("插件已移除。");
                else if (op=="url")
                {
                    source=body.Field("url").Trim();
                    if (!source.StartsWith("https://",StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("仅支持 HTTPS 插件地址。");
                }
                else if (op=="file")
                {
                    if (check) source=Path.Combine(workspace,"fixture.pmpack");
                    else
                    {
                        using var picker=new OpenFileDialog { Title="从文件安装插件",Filter="PhotoMind 插件|*.pmpack",RestoreDirectory=true };
                        if (picker.ShowDialog(this)!=DialogResult.OK) return Wire.Success(new {cancelled=true});
                        source=picker.FileName;
                    }
                }
                using var request=CancellationTokenSource.CreateLinkedTokenSource(appLifetime.Token);
                request.CancelAfter(TimeSpan.FromSeconds(20));
                pluginFetch=request;
                var pack=await FetchPack(source,op=="offline",request.Token);
                if (op=="check" && pack.id!=id) throw new InvalidDataException("该来源的插件编号已变化，已保留当前版本。");
                if (plugins.TryGetValue(pack.id,out var old))
                {
                    if (old.source!=source) throw new InvalidDataException("同名插件来自其他位置，已保留当前安装。");
                    if (Version.Parse(pack.version)<=Version.Parse(old.pack.version))
                        return Wire.Success(new {current=true});
                }
                string ticket=Guid.NewGuid().ToString("N");
                pendingPlugin=(pack,source,ticket);
                return Wire.Success(new {pack,ticket,update=old!=null,source=source==OfflineChannel?"PhotoMind":source});
            }
            if (op=="install")
            {
                if (pendingPlugin is not { } candidate || candidate.ticket!=body.Field("ticket"))
                    throw new InvalidDataException("安装预览已过期，请重新选择。");
                var next=candidate.pack;
                plugins.TryGetValue(next.id,out var old);
                ChangePlugin(next.id,new(next,candidate.source,old?.enabled??false,old?.pack));
            }
            else if (found!=null)
            {
                if (op=="remove") ChangePlugin(id,null);
                else if (op=="rollback" && found.previous!=null)
                    ChangePlugin(id,found with {pack=found.previous,previous=null});
                else if (op is "enable" or "disable") ChangePlugin(id,found with {enabled=op=="enable"});
                else return Wire.Failure("插件操作不可用。");
            }
            else return Wire.Failure("插件不存在。");
            pendingPlugin=null;
            return Wire.Success(new {state=PluginState()});
        }
        catch (InvalidDataException e) { return Wire.Failure(e.Message); }
        catch (OperationCanceledException) { return Wire.Failure("下载已取消或超时，已保留当前版本。"); }
        catch (JsonException) { return Wire.Failure("无法解析插件。请检查格式和接口版本。"); }
        catch (HttpRequestException) { return Wire.Failure("无法下载插件，请检查来源，或改用本地文件。"); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        { return Wire.Failure("无法读写插件。请检查位置和权限，原版本已保留。"); }
        finally { pluginFetch=null;pluginQueue.Release(); }
    }
}
