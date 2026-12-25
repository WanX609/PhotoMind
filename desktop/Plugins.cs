using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private readonly SemaphoreSlim pluginQueue=new(1,1);
    private CancellationTokenSource? pluginFetch;
    private sealed record PendingPack(PluginPackage content,byte[] data,string source,string ticket);
    private PendingPack? pendingPlugin;

    // Menu entries only. Long templates, scripts, installation paths and
    // descriptions do not belong in the initial workspace message.
    private Dictionary<string,object> Contribution(Pack p,bool manager=false)
    {
        var row=new Dictionary<string,object>{{"id",p.id},{"version",p.version},{"name",p.name}};
        if (manager)
        {
            row["description"]=p.description;
            if (p.minHost!=null) row["minHost"]=p.minHost;
            if (p.liveEditor) row["liveEditor"]=true;
        }
        if (p.view!=null) {row["view"]=p.view;row["permissions"]=p.permissions!;}
        if (p.tools!=null) row["tools"]=p.tools;
        if (p.canvases!=null) row["canvases"]=p.canvases;
        if (p.swatches!=null) row["swatches"]=p.swatches;
        if (p.languages!=null) row["languages"]=manager?p.languages:p.languages.Where(tag=>Providers(tag).First().pack.id==p.id).ToArray();
        if (p.commands!=null) row["commands"]=p.commands.Select(c=>c.name);
        return row;
    }
    private object Contributions()=>pluginStore.Items.Where(i=>i.Active).Select(i=>Contribution(i.pack)).ToArray();
    private object PluginState()=>new {
        installed=pluginStore.Items.Select(x=>{
            // The immediate fallback lives in the index. Only a downgrade
            // with an incompatible first revision needs to search further.
            var previous=x.previous?.pack.Compatible==false?pluginStore.History(x).FirstOrDefault():x.previous;
            return new { pack=Contribution(x.pack,true),enabled=x.Active,source=x.source==PluginStore.Catalog?"PhotoMind":x.source,
                previous=previous?.pack.version,runtime=pluginStore.Runtime(x),
                subscription=pluginStore.UpdateStatus(x),upgrade=x.pack.liveEditor,compatible=x.pack.Compatible };
        }),
        scheduled=pluginStore.HasSubscriptions,offers=pluginStore.HasOffers,
        shared=pluginStore.Agents.Published(),deferred=pluginStore.Deferred,error=pluginStore.Warning,
        active=Contributions(),bindings=Bindings()
    };

    private string CatalogPath(string id)
    {
        var repo=CatalogItem.All.GetValueOrDefault(id)?.repository??throw new InvalidDataException(UiText.T("没有此官方插件。"));
        string file=id+".pmpack";
        if (check) return Path.Combine(workspace,"catalog",file);
        var service=updates??=new StudioUpdates(profile);
        var root=service.Source;
        if (root==null || service.Official)
        {
            // Development builds can use a sibling feed. A standalone copy
            // without a feed gets only the signed package the user selected.
            if (!service.Installed)
            {
                string local=Path.GetFullPath(Path.Combine(AppContext.BaseDirectory,"..","Releases","plugins",file));
                if (File.Exists(local)) return local;
            }
            return $"https://raw.githubusercontent.com/WanX609/{repo}/main/plugins/{file}";
        }
        return Path.IsPathFullyQualified(root)?Path.Combine(root,"plugins",file)
            :new Uri(new Uri(root.TrimEnd('/')+"/"),"plugins/"+file).AbsoluteUri;
    }

    private static Uri PackageUrl(string source)
    {
        if (!Uri.TryCreate(source,UriKind.Absolute,out var url) || url.Scheme!="https" ||
            url.UserInfo!="" || url.IsLoopback || url.Fragment!="" || url.Query!="" ||
            !url.AbsolutePath.EndsWith(".pmpack",StringComparison.OrdinalIgnoreCase) || source.Length>1024)
            throw new InvalidDataException(UiText.T("请填写完整的 HTTPS .pmpack 文件地址，不含账号或查询参数。"));
        return url;
    }

    private async Task<byte[]> DownloadPluginData(Uri url,CancellationToken token)
    {
        // Even positive URL tests never consult a real network or user feed.
        if (check) return await Task.Run(()=>PluginStore.ReadFile(Path.Combine(workspace,"fixture.pmpack")),token);
        using var client=new HttpClient(new HttpClientHandler { AllowAutoRedirect=false,UseCookies=false });
        using var response=await client.GetAsync(url,HttpCompletionOption.ResponseHeadersRead,token);
        response.EnsureSuccessStatusCode();
        if (response.Content.Headers.ContentLength>PluginPackage.MaxBytes) throw new InvalidDataException(UiText.T("插件文件过大。"));
        using var stream=await response.Content.ReadAsStreamAsync(token);
        byte[] contents=new byte[PluginPackage.MaxBytes+1];
        int n=await stream.ReadAtLeastAsync(contents,contents.Length,false,token);
        if (n>PluginPackage.MaxBytes) throw new InvalidDataException(UiText.T("插件文件过大。"));
        return contents[..n];
    }

    private CancellationTokenSource BeginPluginRead()
    {
        var request=CancellationTokenSource.CreateLinkedTokenSource(appLifetime.Token);
        request.CancelAfter(TimeSpan.FromSeconds(20));
        return pluginFetch=request;
    }

    private async Task<(PluginPackage content,byte[] data)> ReadPlugin(string path,CancellationToken token)
    {
        var data=Path.IsPathFullyQualified(path)
            ? await Task.Run(()=>PluginStore.ReadFile(path),token).WaitAsync(token)
            : await DownloadPluginData(PackageUrl(path),token);
        var content=await Task.Run(()=>PluginPackage.Parse(data),token);
        token.ThrowIfCancellationRequested();
        return (content,data);
    }

    private async Task<string> PluginDirectory()
    {
        pendingPlugin=null;
        using var request=BeginPluginRead();
        var data=await DownloadPluginData(new Uri(CatalogItem.DirectoryUrl),request.Token);
        var directory=await Task.Run(()=>CatalogItem.ReadDirectory(data),request.Token);
        request.Token.ThrowIfCancellationRequested();
        return Wire.Success(new {directory});
    }

    private async Task<string> PreviewPlugin(string op,Installation? found,JsonElement body)
    {
        pendingPlugin=null;
        string source=PluginStore.Catalog;
        if (op=="check") source=found?.source??throw new InvalidDataException(UiText.T("插件已移除。"));
        else if (op=="url")
        {
            source=body.Field("url").Trim();
            if (!source.StartsWith("https://",StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(UiText.T("仅支持 HTTPS 插件地址。"));
        }
        else if (op=="file")
        {
            if (check) source=Path.Combine(workspace,"fixture.pmpack");
            else
            {
                using var picker=new OpenFileDialog { Title=UiText.T("从文件安装插件"),Filter=UiText.T("PhotoMind 插件")+"|*.pmpack",RestoreDirectory=true };
                if (picker.ShowDialog(this)!=DialogResult.OK) return Wire.Success(new {cancelled=true});
                source=picker.FileName;
            }
        }
        using var request=BeginPluginRead();
        // Older callers omit the id for the original collaboration package.
        var requested=found?.pack.id??(body.Field("id") is {Length:>0} key?key:PluginPackage.Original);
        var path=source==PluginStore.Catalog?CatalogPath(requested):source;
        if (path.Length==0) throw new InvalidDataException(UiText.T("请从文件安装，或在软件更新中选择发布文件夹。"));
        var token=request.Token;
        var (content,data)=await ReadPlugin(path,token);
        var pack=content.Manifest;
        if (op=="check" && pack.id!=found?.pack.id ||
            (op is "file" or "url") && body.Field("id") is {Length:>0} expected && pack.id!=expected ||
            source==PluginStore.Catalog && pack.id!=requested)
            throw new InvalidDataException(UiText.T("该来源的插件编号已变化，已保留当前版本。"));
        pluginStore.RequireManageable(pack.id);
        var old=pluginStore.Find(pack.id);
        pack.RequireCompatible();
        bool moved=old!=null && !pack.Publisher && !PluginStore.SameSource(old.source,source);
        if (old!=null)
        {
            // A separately obtained signed release can replace a missing catalog.
            if (moved && (op!="file" || found!=old))
                throw new InvalidDataException(UiText.T("来源不同。请在已安装的插件中选择「从文件更新」。"));
            int order=Version.Parse(pack.version).CompareTo(Version.Parse(old.pack.version));
            if (order<0) return Wire.Success(new {current=true,older=true});
            if (order==0)
            {
                PluginStore.VerifyRepair(old,pack,data);
                if (old.digest==null) return Wire.Success(new {current=true});
                try { await Task.Run(()=>pluginStore.Read(old));return Wire.Success(new {current=true}); }
                catch (Exception e) when (e is IOException or InvalidDataException or JsonException) { }
            }
        }
        token.ThrowIfCancellationRequested();
        bool repair=old?.pack.version==pack.version;
        // An inventory check carries neither payload nor authority to install.
        // The explicitly chosen item is read and validated again for review.
        if (op=="check" && Flag(body,"probe")) return Wire.Success(new {available=true,pack.version,repair});
        string ticket=Guid.NewGuid().ToString("N");
        pendingPlugin=new(content,data,source,ticket);
        return Wire.Success(new {pack,ticket,repair,update=old!=null,source=path,
            added=(pack.permissions??[]).Except(old?.pack.permissions??[]),
            removed=(old?.pack.permissions??[]).Except(pack.permissions??[]),
            moved,expanded=old?.AddsPermissions(pack)==true,resume=old?.enabled==true && old.pack.liveEditor});
    }

    private async Task<(Installation,PluginPackage)> ActivePackage(string id,string version)
    {
        var found=pluginStore.Find(id);
        if (found is not {Active:true,digest:not null} || found.pack.version!=version)
            throw new InvalidDataException(UiText.T("插件已停用或版本已变化。"));
        var payload=await Task.Run(()=>pluginStore.Read(found));
        if (!ReferenceEquals(found,pluginStore.Find(id))) throw new InvalidDataException(UiText.T("插件状态已变化。"));
        return (found,payload);
    }

    private async Task<string> PluginContent(string op,string id,JsonElement body)
    {
        var (found,payload)=await ActivePackage(id,body.Field("version"));
        if (op=="activate" && payload.Worker!=null)
            return pluginStore.Activate(found,payload.Worker);
        if (op=="tool" && payload.Tools!=null && payload.Tools.TryGetValue(body.Field("name"),out var tool))
            return Wire.Success(tool);
        return Wire.Failure(UiText.T("插件未提供此功能。"));
    }

    private async Task PublishAgentData(Installation row)
    {
        var payload=row.digest==null?null:await Task.Run(()=>pluginStore.Read(row),appLifetime.Token);
        var snapshot=AgentLibrary.Prepare(row,payload);
        // Configuration requests normally run outside the document queue. Only
        // an explicit share enters it, for one data-only validation request.
        await queue.WaitAsync(appLifetime.Token);
        try
        {
            var packet=JsonSerializer.SerializeToElement(new {data=snapshot.Data});
            var reply=await engine.Request("validateAgentData",0,packet);
            if (!Wire.Succeeded(reply))
                throw new InvalidDataException(UiText.T("绘画工具格式无效。"));
        }
        finally
        {
            queue.Release();
            if (engine.Idle && engine.ProcessId!=null) _=ReleaseIdle(++idleTicket);
        }
        appLifetime.Token.ThrowIfCancellationRequested();
        pluginStore.Share(snapshot);
    }

    private async Task<string> PluginCommand(JsonElement body)
    {
        string op=body.Field("op"),id=body.Field("id");
        if (op=="template")
        {
            if (pluginStore.Find(id) is {Active:true} selected && selected.pack.version==body.Field("version") &&
                selected.pack.commands is { } entries && int.TryParse(body.Field("index"),out var n) &&
                n>=0 && n<entries.Length) return Wire.Success(entries[n].text);
            return Wire.Failure(UiText.T("插件已停用或版本已变化。"));
        }
        if (op=="cancel") { pluginFetch?.Cancel();pendingPlugin=null;return Wire.Success(true); }
        if (op=="render") return await pluginStore.Render(id,body,ViewExited);
        if (op is "release" or "suspend")
        {
            pluginStore.Release(id,body.Field("grant"),op=="suspend");
            return Wire.Success(true);
        }
        bool manage=op is not ("activate" or "tool" or "scheduled");
        if (manage) await pluginQueue.WaitAsync();
        try
        {
            if (op=="scheduled") return await ScheduledPlugins();
            if (!manage) return await PluginContent(op,id,body);
            var found=pluginStore.Find(id);
            if (op=="bindings") return ShortcutCommand(body);
            if (op=="details")
            {
                if (found==null || found.pack.version!=body.Field("version"))
                    throw new InvalidDataException(UiText.T("插件状态已变化。"));
                var history=found.previous==null?[]:await Task.Run(()=>pluginStore.History(found),appLifetime.Token);
                return Wire.Success(new {commands=found.pack.commands??[],older=history.Skip(1).Select(v=>v.pack.version)});
            }
            if (op=="runtime")
            {
                if (found==null || found.pack.version!=body.Field("version"))
                    throw new InvalidDataException(UiText.T("插件状态已变化。"));
                pluginStore.SetRuntime(found,body.Field("mode"));
                return Wire.Success(new {state=PluginState(),changed=id});
            }
            if (op=="updateMode")
            {
                if (found==null || found.pack.version!=body.Field("version"))
                    throw new InvalidDataException(UiText.T("插件状态已变化。"));
                pluginStore.SetMode(found,body.Field("mode"));
                return Wire.Success(new {state=PluginState()});
            }
            if (op is "publish" or "unpublish")
            {
                if (found==null || found.pack.version!=body.Field("version"))
                    throw new InvalidDataException(UiText.T("插件状态已变化。"));
                if (op=="publish") await PublishAgentData(found);
                else pluginStore.Agents.Revoke(id);
                return Wire.Success(new {state=PluginState()});
            }
            if (op=="directory") return await PluginDirectory();
            if (op=="list")
            {
                pendingPlugin=null;
                var catalog=CatalogItem.Available.Select(item=>new {
                    item.id,item.name,item.description,local=Path.IsPathFullyQualified(CatalogPath(item.id))
                });
                return Wire.Success(new {state=PluginState(),catalog});
            }
            if (op is "check" or "file" or "official" or "url") return await PreviewPlugin(op,found,body);
            if (op=="install")
            {
                if (pendingPlugin is not { } candidate || candidate.ticket!=body.Field("ticket"))
                    throw new InvalidDataException(UiText.T("安装预览已过期，请重新选择。"));
                pendingPlugin=null;
                var next=candidate.content.Manifest;
                id=next.id;
                var old=pluginStore.Find(next.id);
                bool consent=old?.pack.liveEditor==true && Flag(body,"resume");
                var entry=PluginStore.Candidate(candidate.content,candidate.data,candidate.source,old,consent);
                pluginStore.Change(next.id,entry,candidate.data);
            }
            else if (found!=null)
            {
                if (op=="remove") pluginStore.Change(id,null);
                else if (op=="rollback")
                {
                    var history=pluginStore.History(found,requireReadable:true);
                    var target=body.Field("target");
                    int n=Array.FindIndex(history,v=>target.Length==0 || v.pack.version==target);
                    if (n<0 || body.Field("version") is {Length:>0} expected && expected!=found.pack.version)
                        throw new InvalidDataException(UiText.T("插件状态已变化。"));
                    var previous=history[n];
                    string source=previous.source??found.source;
                    bool trusted=previous.pack.Publisher || PluginStore.SameSource(source,found.source);
                    var next=found with {pack=previous.pack,digest=previous.digest,previous=history.ElementAtOrDefault(n+1),
                        source=source,enabled=found.Active&&trusted&&!found.AddsPermissions(previous.pack)};
                    if (next.digest!=null) await Task.Run(()=>pluginStore.Read(next));
                    pluginStore.Change(id,next);
                }
                else if (op is "enable" or "disable" && !found.pack.liveEditor)
                {
                    if (op=="enable" && found.digest!=null) await Task.Run(()=>pluginStore.Read(found));
                    pluginStore.Change(id,found with {enabled=op=="enable"});
                }
                else return Wire.Failure(UiText.T("插件操作不可用。"));
            }
            else return Wire.Failure(UiText.T("插件不存在。"));
            pendingPlugin=null;
            return Wire.Success(new {state=PluginState(),changed=id});
        }
        catch (InvalidDataException e) { return Wire.Failure(e.Message); }
        catch (OperationCanceledException) { return Wire.Failure(UiText.T("下载已取消或超时，已保留当前版本。")); }
        catch (JsonException) { return Wire.Failure(UiText.T("无法解析插件。请检查格式和接口版本。")); }
        catch (HttpRequestException) { return Wire.Failure(UiText.T("无法下载插件，请检查来源，或改用本地文件。")); }
        catch (Exception e) when (e is FileNotFoundException or DirectoryNotFoundException)
        { return Wire.Failure(manage?UiText.T("未找到插件包。请从文件安装，或检查发布文件夹。"):UiText.T("未找到已安装的插件。请在设置中检查更新或重新安装。")); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        { return Wire.Failure(UiText.T("无法读写插件。请检查位置和权限，原版本已保留。")); }
        finally { if (manage) {pluginFetch=null;pluginQueue.Release();} }
    }
}
