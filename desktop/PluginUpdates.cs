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
        private Dictionary<string,JsonElement>? deferredSubscriptions;
        // An unrelated installation can clear its own warning, but cannot
        // clear the reason background checks are still paused.
        private string? scheduleWarning;
        private bool SchedulePaused=>scheduleWarning!=null;
        private void PauseSchedule()=>scheduleWarning=UiText.T("无法保存插件更新偏好，已暂停后台检查。");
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
        internal bool HasSubscriptions=>!SchedulePaused && subscriptions is { Count:>0 };
        internal bool HasOffers=>subscriptions?.Values.Any(p=>p.available!=null)==true;

        internal object? UpdateStatus(Installation row)
        {
            if (!CanCheck(row)) return null;
            var sub=subscriptions?.GetValueOrDefault(row.pack.id);
            var mode=SchedulePaused && subscriptions==null?null:sub?.mode??"manual";
            return new {mode,automatic=Official(row),version=sub?.available,
                ready=sub?.pending!=null,failed=sub?.failed==true};
        }

        private void ReadSubscriptions()
        {
            scheduleWarning=null;
            subscriptions=null;
            deferredSubscriptions=null;
            Dictionary<string,JsonElement>? raw=null;
            // A busy publication must not blank another plugin's settings.
            // Never replace a schedule from a partial installation list.
            try
            {
                if (!PluginFiles.Present(ScheduleFile)) return;
                if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint) ||
                    File.GetAttributes(ScheduleFile).HasFlag(FileAttributes.ReparsePoint) ||
                    new FileInfo(ScheduleFile).Length>IndexBytes) throw new InvalidDataException();
                var rows=JsonSerializer.Deserialize<Dictionary<string,JsonElement>>(
                    File.ReadAllBytes(ScheduleFile),PluginPackage.Options);
                if (rows==null || rows.Count>IndexBytes/MinimumEntryCost) throw new InvalidDataException();
                raw=rows;
                if (indexState!=IndexState.Loaded) throw new InvalidDataException();
                foreach (var (id,value) in rows)
                {
                    var current=Find(id);
                    var sub=current?.digest==null?null:value.Deserialize<Subscription>(PluginPackage.Options);
                    if (current?.digest==null || sub==null || current.digest!=sub.digest ||
                        sub.source!=current.source || sub.mode=="manual" || !ValidMode(current,sub.mode))
                    {
                        // Preserve unknown formats and interrupted switches as
                        // opaque data. A later reinstall retires only its own row.
                        (deferredSubscriptions??=[])[id]=value;
                        continue;
                    }
                    if (sub.available!=null && !Pack.VersionText(sub.available) ||
                        sub.pending!=null && (sub.mode!="auto" || sub.available==null ||
                            sub.pending.Length!=64 || !sub.pending.All(char.IsAsciiHexDigit)))
                        throw new InvalidDataException();
                    (subscriptions??=[])[id]=sub;
                }
            }
            catch (Exception e) when (Recoverable(e))
            {
                subscriptions=null;
                // A bad row disarms all automatic actions. Preserve the whole
                // readable dictionary so uninstall can still retire one entry.
                deferredSubscriptions=raw;
                scheduleWarning=UiText.T("无法读取插件更新偏好，已暂停后台检查。");
            }
        }

        // Only startup may apply staged downloads. A retry of the local
        // schedule read during a manual change must never install a package.
        internal void ResumeUpdates()
        {
            ReadSubscriptions();
            if (subscriptions==null) return;
            foreach (var (id,sub) in subscriptions.ToArray())
            {
                if (SchedulePaused) break;
                if (sub.pending==null || sub.mode!="auto") continue;
                var old=Find(id)!;
                if (Agents.Pinned(old)) { WithdrawUpdate(id,sub);continue; }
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
                    try { SaveSubscriptions(subscriptions);DropStaged(id); }
                    catch (Exception failure) when (Recoverable(failure)) { PauseSchedule(); }
                    warning=UiText.T("插件更新未能应用，已保留当前版本。");
                }
            }
        }

        private void SaveSubscriptions(Dictionary<string,Subscription> rows,string? replacing=null)
        {
            // While paused, only an index transaction may subtract its own
            // binding from an intact raw dictionary or put that dictionary back.
            if (SchedulePaused && (deferredSubscriptions==null || rows.Count!=0))
                throw new InvalidDataException(UiText.T("无法读取插件更新偏好，已暂停后台检查。"));
            if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint))
                throw new InvalidDataException(UiText.T("插件目录不能是链接。"));
            if (deferredSubscriptions==null) WriteSettings(ScheduleFile,rows);
            else
            {
                var all=rows.ToDictionary(e=>e.Key,e=>(object)e.Value);
                foreach (var (id,value) in deferredSubscriptions)
                    if (id!=replacing) all.Add(id,value);
                WriteSettings(ScheduleFile,all);
            }
        }

        private void StoreSubscription(string id,Subscription? sub)
        {
            var replacement=new Dictionary<string,Subscription>(subscriptions??[]);
            if (sub==null) replacement.Remove(id);
            else replacement[id]=sub;
            SaveSubscriptions(replacement,id);
            deferredSubscriptions?.Remove(id);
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
            if (SchedulePaused) ReadSubscriptions();
            if (SchedulePaused || indexState!=IndexState.Loaded)
                throw new InvalidDataException(UiText.T("无法读取插件更新偏好，已暂停后台检查。"));
            if (row.digest==null || !ValidMode(row,mode))
                throw new InvalidDataException(UiText.T("此来源不支持这种更新方式。"));
            StoreSubscription(row.pack.id,mode=="manual"?null:new(row.digest,row.source,mode));
        }

        // Pinning a tool for other processes also withdraws an upgrade
        // already queued for the next launch. Keep the offer for review.
        internal void Share(AgentLibrary.Publication snapshot)
        {
            var row=snapshot.Owner;
            var id=row.pack.id;
            if (!ReferenceEquals(Find(id),row) || !row.Active)
                throw new InvalidDataException(UiText.T("插件状态已变化。"));
            // Failed validation or publication must leave the subscription intact.
            Agents.Publish(snapshot);
            if (subscriptions?.GetValueOrDefault(id) is {pending:not null} sub) WithdrawUpdate(id,sub);
        }

        private void WithdrawUpdate(string id,Subscription sub)
        {
            try { StoreSubscription(id,sub with {pending=null}); }
            catch (Exception e) when (Recoverable(e))
            {
                // The share is already committed. CanStage also checks it at restart.
                subscriptions![id]=sub with {pending=null};
                PauseSchedule();
                DropStaged(id);
            }
        }

        // A subscription is bound to a source and a digest. Publish the new
        // policy before the installation pointer, so interruption can only
        // pause updates, never re-arm a consumed download after a rollback.
        private void PublishInstallation(string id,Installation? old,Installation? next,string json)
        {
            bool changing=old?.digest!=next?.digest || old?.source!=next?.source;
            if (changing && SchedulePaused)
            {
                ReadSubscriptions();
                if (SchedulePaused && deferredSubscriptions==null && next!=null && CanCheck(next))
                    throw new InvalidDataException(UiText.T("无法读取插件更新偏好，已暂停后台检查。"));
            }
            var sub=subscriptions?.GetValueOrDefault(id);
            if (!changing || sub==null && deferredSubscriptions?.ContainsKey(id)!=true)
            {
                WriteJson(index,json);
                warning=null;
                return;
            }
            var replacement=new Dictionary<string,Subscription>(subscriptions??[]);
            if (sub!=null && next?.digest!=null && old!=null && next.source==old.source && ValidMode(next,sub.mode) &&
                Version.Parse(next.pack.version)>Version.Parse(old.pack.version))
                replacement[id]=new(next.digest,next.source,sub.mode,DateTimeOffset.UtcNow.ToUnixTimeSeconds());
            else replacement.Remove(id);
            SaveSubscriptions(replacement,id);
            try { WriteJson(index,json); }
            catch
            {
                try { SaveSubscriptions(subscriptions??[]); }
                catch (Exception failure) when (Recoverable(failure))
                {
                    PauseSchedule();
                }
                throw;
            }
            deferredSubscriptions?.Remove(id);
            warning=null;
            subscriptions=replacement;
            DropStaged(id);
        }

        private bool CanStage(Installation old,Pack pack)=>Official(old) && old.pack.id==pack.id &&
            pack.Publisher && pack.Compatible && !old.AddsPermissions(pack) &&
            (old.pack.languages??[]).SequenceEqual(pack.languages??[]) &&
            Version.Parse(pack.version)>Version.Parse(old.pack.version) &&
            !Agents.Pinned(old);

        internal IEnumerable<(Installation row,Subscription subscription)> Due()
        {
            long now=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            if (!HasSubscriptions || subscriptions==null) yield break;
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
            if (!HasSubscriptions || subscriptions==null || offers.Count==0) return;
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
            try { SaveSubscriptions(replacement);subscriptions=replacement; }
            catch (Exception e) when (Recoverable(e))
            {
                foreach (var item in offers)
                    if (StillSubscribed(item.row,item.sub)) DropStaged(item.row.pack.id);
                PauseSchedule();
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
