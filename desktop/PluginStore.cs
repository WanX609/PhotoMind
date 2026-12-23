using System.Security.Cryptography;
using System.Text.Json;

namespace PhotoMind;

internal sealed record PackRevision(Pack pack,string? digest,string? source=null);
internal static class PluginFiles
{
    // File.Exists would conflate read failures with a fresh installation.
    internal static bool Present(string path)
    {
        try { File.GetAttributes(path);return true; }
        catch (Exception e) when (e is FileNotFoundException or DirectoryNotFoundException) { return false; }
    }
}

internal sealed record Installation(Pack pack,string source,bool enabled,string? digest=null,PackRevision? previous=null)
{
    internal bool Active=>enabled&&!pack.liveEditor&&pack.Compatible;
    internal bool AddsPermissions(Pack next)=>pack.view!=next.view ||
        (next.permissions??[]).Except(pack.permissions??[]).Any() ||
        (next.languages??[]).Except(pack.languages??[]).Any();
}

// A single atomic pointer change publishes an installation. The file at the
// original URL or user-selected path is never used as a runtime dependency.
internal sealed partial class MainForm
{
    private PluginStore pluginStore=null!;
    private void LoadPlugins()
    {
        pluginStore=new PluginStore(check?workspace:profile,token=>live?.EndInspection(token));
        pluginStore.RecoverSharing();
        pluginStore.ResumeUpdates();
    }

    private sealed partial class PluginStore
    {
        internal const string Catalog="catalog";
        // Bound the on-disk index and the in-memory descriptors separately.
        // Running views still share the much smaller per-slot budgets.
        private const int IndexBytes=8*1024*1024, MinimumEntryCost=4096;
        internal readonly AgentLibrary Agents;
        private readonly string directory;
        private readonly string index;
        private readonly Dictionary<string,Installation> installed=[];
        // Keep unsupported records out of discovery, activation and grants.
        // Only their ids leave the store on this host.
        private Dictionary<string,JsonElement>? deferred;
        internal IEnumerable<string> Deferred=>deferred is null?[]:deferred.Keys;
        private readonly Dictionary<string,string> grants=[];
        private readonly Action<string> revoke;
        private string? warning;
        private enum IndexState { Missing, Legacy, Loaded, Damaged, Unavailable }
        private IndexState indexState;
        private sealed record OldInstall(Pack pack,string source,bool enabled,Pack? previous=null);
        internal IEnumerable<Installation> Items=>installed.Values;
        internal Installation? Find(string id)=>installed.GetValueOrDefault(id);
        // Local replacements under another filename never inherit trust silently.
        internal static bool SameSource(string a,string b)=>string.Equals(a,b,
            Path.IsPathFullyQualified(a)&&Path.IsPathFullyQualified(b)?
                StringComparison.OrdinalIgnoreCase:StringComparison.Ordinal);
        internal string? Warning=>scheduleWarning??(warning==null?null:UiText.T(warning));

        internal PluginStore(string root,Action<string> revoke)
        {
            this.revoke=revoke;
            Agents=new(root);
            directory=Path.Combine(root,"plugins");
            index=Path.Combine(directory,"installed.json");
            try
            {
                bool legacy=!PluginFiles.Present(index);
                string file=legacy?Path.Combine(root,"plugins.json"):index;
                if (legacy && !PluginFiles.Present(file)) return;
                if (new FileInfo(file).Length>IndexBytes) throw new InvalidDataException();
                var rows=JsonSerializer.Deserialize<JsonElement[]>(File.ReadAllBytes(file),PluginPackage.Options);
                if (rows==null || rows.Length>IndexBytes/MinimumEntryCost) throw new InvalidDataException();
                indexState=legacy?IndexState.Legacy:IndexState.Loaded;
                foreach (var item in rows)
                {
                    try
                    {
                        var row=legacy?Migrate(item):item.Deserialize<Installation>(PluginPackage.Options);
                        if (row?.pack==null || string.IsNullOrWhiteSpace(row.source)) throw new InvalidDataException();
                        RequireManageable(row.pack.id);
                        CheckEntry(row.pack,row.source,row.digest);
                        if (row.previous is { } prior)
                        {
                            if (prior.pack?.id!=row.pack.id || prior.pack.liveEditor) throw new InvalidDataException();
                            CheckEntry(prior.pack,prior.source??row.source,prior.digest);
                        }
                        CheckSlot(row);
                        installed.Add(row.pack.id,row);
                    }
                    catch (Exception e) when (e is JsonException or InvalidDataException or ArgumentException)
                    {
                        if (!legacy && PreserveUnsupported(item)) continue;
                        indexState=IndexState.Damaged;
                        warning=UiText.T("部分插件记录无效，已跳过并保留原记录。");
                    }
                }
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or InvalidDataException)
            {
                indexState=e is IOException or UnauthorizedAccessException?IndexState.Unavailable:IndexState.Damaged;
                warning=UiText.T("插件配置无法读取，已暂停加载并保留原记录。");
            }
        }

        // A lower host version may not recognize a new API or view slot.
        // Keep both revisions verbatim as data when changing another plugin.
        // A known descriptor with a higher minHost still offers normal rollback.
        private bool PreserveUnsupported(JsonElement row)
        {
            static bool Newer(JsonElement pack)
            {
                if (!pack.TryGetProperty("api",out var api) || api.ValueKind!=JsonValueKind.Number ||
                    !api.TryGetInt32(out int version)) return false;
                if (version>2) return true;
                if (version!=2) return false;
                string view=pack.Field("view"),minimum=pack.Field("minHost");
                return view.Length>0 && !ViewSlot.All.ContainsKey(view) ||
                    Version.TryParse(minimum,out _) && !Pack.SupportsHost(minimum);
            }
            if (row.ValueKind!=JsonValueKind.Object || !row.TryGetProperty("pack",out var pack) ||
                pack.ValueKind!=JsonValueKind.Object) return false;
            var id=pack.Field("id");
            if (!Pack.ValidId(id) || installed.ContainsKey(id)) return false;
            if (!Newer(pack) && !(row.TryGetProperty("previous",out var previous) &&
                previous.ValueKind==JsonValueKind.Object && previous.TryGetProperty("pack",out var prior) &&
                prior.ValueKind==JsonValueKind.Object && prior.Field("id")==id && Newer(prior))) return false;
            return (deferred??=[]).TryAdd(id,row);
        }

        internal void RequireManageable(string id)
        {
            if (deferred?.ContainsKey(id)==true)
                throw new InvalidDataException(UiText.T("当前版本无法管理此插件。安装记录已保留，请升级 PhotoMind。"));
        }

        private static Installation Migrate(JsonElement element)
        {
            var old=element.Deserialize<OldInstall>(PluginPackage.Options)??throw new JsonException();
            if (old.pack?.api!=1 || old.previous!=null && old.previous.api!=1) throw new InvalidDataException();
            return new(old.pack,old.source,old.enabled,null,
                old.previous is null or {liveEditor:true}?null:new(old.previous,null));
        }
        private static void CheckEntry(Pack pack,string source,string? digest)
        {
            pack.Validate(legacy:source==Catalog);
            if (source==Catalog && !CatalogItem.All.ContainsKey(pack.id) ||
                (pack.api==1 ? digest!=null : digest is not {Length:64} || !digest.All(char.IsAsciiHexDigit)))
                throw new InvalidDataException();
        }
        private void CheckSlot(Installation row)
        {
            if (row.Active && row.pack.languages!=null &&
                Items.Any(x=>x.Active && x.pack.id!=row.pack.id &&
                    row.pack.languages.Intersect(x.pack.languages??[]).Any() &&
                    !CatalogItem.Replaces(row.pack,x.pack) && !CatalogItem.Replaces(x.pack,row.pack)))
                throw new InvalidDataException(UiText.T("请先停用提供相同语言的插件。"));
            if (!row.Active || row.pack.view==null) return;
            var others=Items.Where(x=>x.Active && x.pack.id!=row.pack.id && x.pack.view==row.pack.view);
            int limit=ViewSlot.All[row.pack.view].limit;
            if (others.Count()>=limit)
                throw new InvalidDataException(UiText.T("此处最多可启用 {0} 个插件，请先停用「{1}」。",limit,others.First().pack.name));
        }

        private string ObjectFile(string digest)=>Path.Combine(directory,digest+".pmpack");
        private static string Digest(byte[] bytes)=>Convert.ToHexString(SHA256.HashData(bytes));

        // A repair may keep the existing grant and rollback point. Never turn
        // a changed payload into a repair, even when the installed file is gone.
        internal static void VerifyRepair(Installation old,Pack next,byte[] bytes)
        {
            if (old.digest!=null ? Digest(bytes)!=old.digest :
                next.api!=1 || Wire.Json(next)!=Wire.Json(old.pack))
                throw new InvalidDataException(UiText.T("同一版本的插件内容已变化。请获取新版本。"));
        }

        internal static Installation Candidate(PluginPackage content,byte[] bytes,string source,Installation? old,bool consent)
        {
            bool trusted=old==null || content.Manifest.Publisher || SameSource(old.source,source);
            bool resume=old?.enabled==true && trusted && (consent || old.Active && !old.AddsPermissions(content.Manifest));
            // A repair or a return from an incompatible revision must not
            // overwrite the user's last usable rollback point.
            var previous=old==null || old.pack.liveEditor?null:
                !old.pack.Compatible || old.pack.version==content.Manifest.version?old.previous:
                new PackRevision(old.pack,old.digest,old.source);
            return new(content.Manifest,source,resume,content.Manifest.api==1?null:Digest(bytes),previous);
        }

        private byte[] VerifiedBytes(Installation entry)
        {
            if (entry.digest==null) throw new InvalidDataException(UiText.T("请先升级插件。"));
            var bytes=ReadFile(ObjectFile(entry.digest));
            if (Digest(bytes)!=entry.digest) throw new InvalidDataException(UiText.T("插件文件已损坏，请重新安装或回退。"));
            return bytes;
        }
        internal PluginPackage Read(Installation entry,string? selectedLanguage=null)
        {
            var content=PluginPackage.Parse(VerifiedBytes(entry),selectedLanguage);
            if (Wire.Json(content.Manifest)!=Wire.Json(entry.pack))
                throw new InvalidDataException(UiText.T("插件信息已变化，请重新安装。"));
            return content;
        }
        internal static byte[] ReadFile(string file)
        {
            if (!file.EndsWith(".pmpack",StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException(UiText.T("请选择 .pmpack 插件。"));
            using var stream=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete);
            if (stream.Length>PluginPackage.MaxBytes) throw new InvalidDataException(UiText.T("插件文件不能超过 256 KB。"));
            var data=new byte[stream.Length];
            stream.ReadExactly(data);
            return data;
        }

        // The token belongs to the host view, never to worker code. Revocation
        // invalidates late clicks as well as requests from an older installation.
        internal string Grant(Installation install)
        {
            if (!ReferenceEquals(Find(install.pack.id),install) || !install.Active || install.pack.view==null)
                throw new InvalidDataException(UiText.T("插件状态已变化。"));
            string token=Guid.NewGuid().ToString("N");
            // Concurrent tab loads can finish out of order. Releasing a stale
            // view must never revoke the newest view of the same extension.
            grants[token]=install.pack.id;
            return token;
        }
        internal void Release(string id,string token)
        {
            if (grants.GetValueOrDefault(token)==id && grants.Remove(token)) revoke(token);
        }
        // Only inspect files associated with earlier explicit shares. Checking
        // installed bytes here requires no Worker, Python process or document.
        internal void RecoverSharing()
        {
            // Only a complete current index can authorize a restore. A visible
            // share with no local record may belong to a different installation.
            if (indexState!=IndexState.Loaded) return;
            try
            {
                if (!Agents.Reconcile(installed,id=>deferred?.ContainsKey(id)==true,VerifiedBytes))
                    warning=UiText.T("无法读写插件。请检查位置和权限，原版本已保留。");
            }
            catch (Exception e) when (Recoverable(e))
            { warning=UiText.T("无法读写插件。请检查位置和权限，原版本已保留。"); }
        }
        internal bool Allows(string token,string permission)
        {
            return token.Length==32 && grants.TryGetValue(token,out var id) &&
                Find(id) is {Active:true} row && row.pack.Allows(permission);
        }

        internal void Change(string id,Installation? next,byte[]? data=null)
        {
            // A transient lock at startup may have cleared. This instance
            // still has no valid snapshot from which to write a replacement.
            if (indexState==IndexState.Unavailable)
                throw new InvalidDataException(UiText.T("插件配置无法读取，已暂停加载并保留原记录。"));
            RequireManageable(id);
            var rows=Items.Where(r=>r.pack.id!=id).ToList();
            if (next!=null)
            {
                next.pack.RequireCompatible();
                CheckSlot(next);
                rows.Add(next);
            }
            var json=Wire.Json(deferred==null?rows:rows.Cast<object>().Concat(deferred.Values.Cast<object>()));
            if (rows.Count+(deferred?.Count??0)>IndexBytes/MinimumEntryCost ||
                System.Text.Encoding.UTF8.GetByteCount(json)>IndexBytes)
                throw new InvalidDataException(UiText.T("插件索引空间不足，请移除不再使用的插件。"));
            var old=Find(id);
            Directory.CreateDirectory(directory);
            if (File.GetAttributes(directory).HasFlag(FileAttributes.ReparsePoint))
                throw new InvalidDataException(UiText.T("插件目录不能是链接。"));
            if (indexState==IndexState.Damaged && PluginFiles.Present(index))
                File.Copy(index,index+".backup-"+Guid.NewGuid().ToString("N"));
            var switching=old!=null && old.digest!=next?.digest;
            PackRevision[] earlier=switching?Earlier(old,requireReadable:next!=null):[];
            PackRevision[] kept=switching?Retained(old,next,earlier):[];
            if (data!=null && next?.digest is string digest)
            {
                var target=ObjectFile(digest);
                var temp=target+"."+Guid.NewGuid().ToString("N");
                try
                {
                    File.WriteAllBytes(temp,data);
                    File.Move(temp,target,true);
                }
                finally { File.Delete(temp); }
            }
            string? suspended=null;
            var retireShare=old is {Active:true} && AgentLibrary.Available(old.pack) &&
                (next?.Active!=true || next.digest!=old.digest || next.pack.version!=old.pack.version ||
                 next.source!=old.source);
            try
            {
                if (switching && next?.digest is string targetDigest)
                {
                    if (kept.Length>0) WriteSettings(HistoryFile(targetDigest),kept);
                    else ForgetHistory(targetDigest);
                }
                // Revoke before publishing a different revision. Never make an
                // update, change of source or re-enable an implicit share.
                if (retireShare)
                {
                    // The target may be byte-for-byte identical to an older
                    // installation whose final cleanup was interrupted.
                    if (next is {Active:true} && AgentLibrary.Available(next.pack))
                        Agents.DiscardWithdrawal(next);
                    suspended=Agents.Suspend(old!);
                }
                else if (old?.Active!=true || !AgentLibrary.Available(old.pack))
                    Agents.Revoke(id); // Includes pins the startup pass couldn't remove.
                PublishInstallation(id,old,next,json);
            }
            catch
            {
                if (data!=null) Retire(next?.digest);
                if (suspended!=null) Agents.Finish(id,suspended,true);
                throw;
            }
            indexState=IndexState.Loaded;
            if (retireShare)
            {
                try { Agents.DiscardWithdrawal(old!); }
                catch (Exception e) when (Recoverable(e))
                { warning=UiText.T("插件已切换。旧文件仍被占用。"); }
            }
            foreach (var (token,owner) in grants)
                if (owner==id) Release(id,token);
            if (next==null) installed.Remove(id);
            else installed[id]=next;
            if (SchedulePaused && deferredSubscriptions!=null) ReadSubscriptions();
            if (switching)
            {
                ForgetHistory(old?.digest);
                Retire(old?.digest);
                foreach (var revision in earlier.Prepend(old?.previous))
                    if (revision?.digest!=null && !kept.Any(r=>r.digest==revision.digest)) Retire(revision.digest);
            }
        }

        // Only touch an object named by the previous validated index. Never
        // sweep unknown files, source packages, project data or personal tools.
        private void Retire(string? digest)
        {
            if (digest==null || Items.Any(r=>r.digest==digest || r.previous?.digest==digest)) return;
            try { File.Delete(ObjectFile(digest)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            { warning=UiText.T("插件已切换。旧文件仍被占用。"); }
        }
    }
}
