using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // An explicit choice per installation. Never contact a URL supplied by
    // a project, by a plugin script or by an unselected community listing.
    private sealed partial class PluginStore
    {
        internal sealed record Subscription(string digest,string source,string mode,long checkedAt=0,
            string? available=null,string? pending=null,bool failed=false);
        private Dictionary<string,Subscription>? subscriptions;
        private string ScheduleFile=>Path.Combine(directory,"updates.json");
        private string Staged(string id)=>Path.Combine(directory,"update-"+id+".pmpack");
        private static bool Official(Installation row)=>row.source==Catalog && row.pack.Publisher &&
            CatalogItem.All.ContainsKey(row.pack.id) && row.digest!=null;
        private static bool CanCheck(Installation row)=>Official(row) ||
            row.digest!=null && row.source.StartsWith("https://",StringComparison.OrdinalIgnoreCase);
        private static bool ValidMode(Installation row,string mode)=>mode=="manual" ||
            mode=="notify" && CanCheck(row) || mode=="auto" && Official(row);
        internal static bool Recoverable(Exception e)=>e is IOException or UnauthorizedAccessException
            or JsonException or InvalidDataException or ArgumentException or HttpRequestException or OperationCanceledException
            or System.Security.Cryptography.CryptographicException or NotSupportedException;
        internal bool HasSubscriptions=>subscriptions is { Count:>0 };
        internal bool HasOffers=>subscriptions?.Values.Any(p=>p.available!=null)==true;

        internal object? UpdateStatus(Installation row)
        {
            if (!CanCheck(row)) return null;
            var sub=subscriptions?.GetValueOrDefault(row.pack.id);
            return new {mode=sub?.mode??"manual",automatic=Official(row),version=sub?.available,
                ready=sub?.pending!=null,failed=sub?.failed==true};
        }

        // Called from the startup loader before language selection, navigation
        // and grants. A bad download never prevents the current app from opening.
        internal void ResumeUpdates()
        {
            if (warning!=null || installed.Count==0 || !File.Exists(ScheduleFile)) return;
            try
            {
                if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint) ||
                    File.GetAttributes(ScheduleFile).HasFlag(FileAttributes.ReparsePoint) ||
                    new FileInfo(ScheduleFile).Length>IndexBytes) throw new InvalidDataException();
                var rows=JsonSerializer.Deserialize<Dictionary<string,Subscription>>(
                    File.ReadAllBytes(ScheduleFile),PluginPackage.Options);
                if (rows==null || rows.Count>IndexBytes/MinimumEntryCost) throw new InvalidDataException();
                foreach (var (id,sub) in rows)
                {
                    var current=Find(id);
                    if (sub==null || current?.digest==null || current.digest!=sub.digest ||
                        sub.source!=current.source || sub.mode=="manual" || !ValidMode(current,sub.mode)) continue;
                    if (sub.available!=null && !Pack.VersionText(sub.available) ||
                        sub.pending!=null && (sub.mode!="auto" || sub.available==null ||
                            sub.pending.Length!=64 || !sub.pending.All(char.IsAsciiHexDigit)))
                        throw new InvalidDataException();
                    (subscriptions??=[])[id]=sub;
                }
            }
            catch (Exception e) when (Recoverable(e))
            { subscriptions=null;warning=UiText.T("无法读取插件更新偏好，已暂停后台检查。");return; }
            if (subscriptions==null) return;
            foreach (var (id,sub) in subscriptions.ToArray())
            {
                if (sub.pending==null || sub.mode!="auto") continue;
                var old=Find(id)!;
                try
                {
                    var bytes=ReadFile(Staged(id));
                    var package=PluginPackage.Parse(bytes);
                    if (Digest(bytes)!=sub.pending || package.Manifest.version!=sub.available ||
                        !CanStage(old,package.Manifest))
                        throw new InvalidDataException();
                    Change(id,Candidate(package,bytes,old.source,old,false),bytes);
                }
                catch (Exception e) when (Recoverable(e))
                {
                    subscriptions[id]=sub with {pending=null,failed=true};
                    try { WriteSettings(ScheduleFile,subscriptions);DropStaged(id); }
                    catch (Exception failure) when (Recoverable(failure)) { }
                    warning=UiText.T("插件更新未能应用，已保留当前版本。");
                }
            }
        }

        private void StoreSubscription(string id,Subscription? sub)
        {
            var replacement=new Dictionary<string,Subscription>(subscriptions??[]);
            if (sub==null) replacement.Remove(id);
            else replacement[id]=sub;
            if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint))
                throw new InvalidDataException(UiText.T("插件目录不能是链接。"));
            WriteSettings(ScheduleFile,replacement);
            subscriptions=replacement;
            if (sub?.pending==null) DropStaged(id);
        }
        private void DropStaged(string id)
        {
            try { File.Delete(Staged(id)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            { warning=UiText.T("插件已切换。旧文件仍被占用。"); }
        }

        internal void SetMode(Installation row,string mode)
        {
            if (row.digest==null || !ValidMode(row,mode))
                throw new InvalidDataException(UiText.T("此来源不支持这种更新方式。"));
            StoreSubscription(row.pack.id,mode=="manual"?null:new(row.digest,row.source,mode));
        }

        // Pinning a tool for other processes also withdraws an upgrade
        // already queued for the next launch. Keep the offer for review.
        internal void Share(Installation row,PluginPackage? payload)
        {
            if (subscriptions?.GetValueOrDefault(row.pack.id) is {pending:not null} sub)
                StoreSubscription(row.pack.id,sub with {pending=null});
            Agents.Publish(row,payload);
        }

        // A rollback is a decision to stay on an older version. Pause
        // automation rather than restoring the unwanted release on restart.
        private void InstallationChanged(string id,Installation? old,Installation? next)
        {
            if (subscriptions?.GetValueOrDefault(id) is not { } sub ||
                old?.digest==next?.digest && old?.source==next?.source) return;
            Subscription? replacement=null;
            if (next?.digest!=null && old!=null && next.source==old.source && ValidMode(next,sub.mode) &&
                Version.Parse(next.pack.version)>Version.Parse(old.pack.version))
                replacement=new(next.digest,next.source,sub.mode,DateTimeOffset.UtcNow.ToUnixTimeSeconds());
            try { StoreSubscription(id,replacement); }
            catch (Exception e) when (Recoverable(e))
            {
                subscriptions.Remove(id);
                warning=UiText.T("无法保存插件更新偏好，已暂停后台检查。");
            }
        }

        private bool CanStage(Installation old,Pack pack)=>Official(old) && old.pack.id==pack.id &&
            pack.Publisher && pack.Compatible && !old.AddsPermissions(pack) &&
            (old.pack.languages??[]).SequenceEqual(pack.languages??[]) &&
            Version.Parse(pack.version)>Version.Parse(old.pack.version) &&
            !Agents.IsPublished(pack.id);

        internal IEnumerable<(Installation row,Subscription subscription)> Due()
        {
            long now=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            if (subscriptions==null) yield break;
            foreach (var (id,sub) in subscriptions)
                if (sub.pending==null && (sub.checkedAt>now || sub.checkedAt<=now-86400) &&
                    Find(id) is { } row) yield return (row,sub);
        }

        internal bool StillSubscribed(Installation row,Subscription subscription)=>
            ReferenceEquals(Find(row.pack.id),row) &&
            ReferenceEquals(subscriptions?.GetValueOrDefault(row.pack.id),subscription);

        internal sealed record Offer(Installation row,Subscription sub,PluginPackage? package,byte[]? bytes);
        internal void RecordOffers(List<Offer> offers)
        {
            if (subscriptions==null || offers.Count==0) return;
            if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint))
                throw new InvalidDataException(UiText.T("插件目录不能是链接。"));
            var replacement=new Dictionary<string,Subscription>(subscriptions);
            foreach (var (row,sub,package,bytes) in offers)
            {
                if (!StillSubscribed(row,sub)) continue;
                var id=row.pack.id;
                var result=sub with {checkedAt=DateTimeOffset.UtcNow.ToUnixTimeSeconds(),failed=package==null};
                if (package!=null && bytes!=null)
                {
                    var pack=package.Manifest;
                    var newer=Version.Parse(pack.version)>Version.Parse(row.pack.version);
                    result=result with {available=newer?pack.version:null};
                    if (sub.mode=="auto" && CanStage(row,pack))
                    {
                        var target=Staged(id);
                        var temp=target+"."+Guid.NewGuid().ToString("N");
                        try
                        {
                            try { File.WriteAllBytes(temp,bytes); File.Move(temp,target,true); }
                            finally { File.Delete(temp); }
                            result=result with {pending=Digest(bytes)};
                        }
                        catch (Exception e) when (Recoverable(e)) { result=result with {failed=true}; }
                    }
                }
                replacement[id]=result;
            }
            // Publish a batch with a single index write. An interrupted transfer
            // never becomes installable until its digest is durably recorded.
            try { WriteSettings(ScheduleFile,replacement);subscriptions=replacement; }
            catch (Exception e) when (Recoverable(e))
            {
                foreach (var item in offers)
                    if (StillSubscribed(item.row,item.sub)) DropStaged(item.row.pack.id);
                warning=UiText.T("无法保存插件更新偏好，已暂停后台检查。");
                subscriptions=null;
            }
        }
    }

    private bool checkingPlugins;
    private async Task<string> ScheduledPlugins()
    {
        if (checkingPlugins) return Wire.Success(new {busy=true});
        checkingPlugins=true;
        try
        {
            using var batch=CancellationTokenSource.CreateLinkedTokenSource(appLifetime.Token);
            batch.CancelAfter(TimeSpan.FromMinutes(1));
            var offers=new List<PluginStore.Offer>();
            // Yield to explicit actions. Network I/O never holds pluginQueue
            // and never invalidates the user's open install preview.
            foreach (var (row,sub) in pluginStore.Due().OrderBy(p=>p.subscription.checkedAt).Take(12).ToArray())
            {
                if (batch.IsCancellationRequested) break;
                if (!pluginStore.StillSubscribed(row,sub)) continue;
                PluginPackage? package=null;
                byte[]? bytes=null;
                try
                {
                    using var request=CancellationTokenSource.CreateLinkedTokenSource(batch.Token);
                    request.CancelAfter(TimeSpan.FromSeconds(12));
                    var path=row.source==PluginStore.Catalog?CatalogPath(row.pack.id):row.source;
                    var result=await ReadPlugin(path,request.Token);
                    if (result.content.Manifest.id!=row.pack.id) throw new InvalidDataException();
                    result.content.Manifest.RequireCompatible();
                    package=result.content;
                    bytes=result.data;
                }
                catch (Exception e) when (PluginStore.Recoverable(e)) { }
                offers.Add(new(row,sub,package,bytes));
            }
            if (offers.Count!=0)
            {
                await pluginQueue.WaitAsync(appLifetime.Token);
                try { pluginStore.RecordOffers(offers); }
                finally { pluginQueue.Release(); }
            }
            // Refresh only checked rows. Asking for the full list here would
            // invalidate the installation preview and disturb the search box.
            var changes=offers.Where(o=>ReferenceEquals(pluginStore.Find(o.row.pack.id),o.row))
                .Select(o=>new {o.row.pack.id,o.row.pack.version,subscription=pluginStore.UpdateStatus(o.row)});
            return Wire.Success(new {offers=pluginStore.HasOffers,checkedCount=offers.Count,
                more=pluginStore.Due().Any(),changes});
        }
        finally { checkingPlugins=false; }
    }
}
