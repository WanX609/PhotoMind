using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private sealed partial class PluginStore
    {
        // Keep the immediate fallback inline for older versions of the app.
        // The two older descriptors are not part of startup or activation.
        // They belong to this exact installed package, never a mutable URL.
        private const int HistoryDepth=3;
        private string HistoryFile(string digest)=>Path.Combine(directory,digest+".prior.json");
        private PackRevision[] Earlier(Installation? row,bool requireReadable)
        {
            if (row is not {digest:{ } digest,previous:{ } prior}) return [];
            try
            {
                var file=new FileInfo(HistoryFile(digest));
                // FileInfo.Exists also returns false on access errors. A switch
                // must not mistake a temporarily unreadable chain for an empty one.
                if (file.Length>PluginPackage.MaxBytes*HistoryDepth ||
                    file.Attributes.HasFlag(FileAttributes.ReparsePoint)) return [];
                var entries=JsonSerializer.Deserialize<PackRevision[]>(File.ReadAllBytes(file.FullName),PluginPackage.Options);
                if (entries==null || entries.Length>=HistoryDepth) return [];
                var last=Version.Parse(prior.pack.version);
                foreach (var older in entries)
                {
                    if (older?.pack?.id!=row.pack.id || older.pack.liveEditor ||
                        string.IsNullOrWhiteSpace(older.source)) return [];
                    CheckEntry(older.pack,older.source,older.digest);
                    var version=Version.Parse(older.pack.version);
                    if (version>=last) return [];
                    last=version;
                }
                return entries;
            }
            catch (Exception e) when (e is FileNotFoundException or DirectoryNotFoundException or
                JsonException or InvalidDataException or ArgumentException) { return []; }
            catch (Exception e) when (!requireReadable && e is IOException or UnauthorizedAccessException) { return []; }
        }

        internal PackRevision[] History(Installation row,bool requireReadable=false)
        {
            if (row.previous is not { } first) return [];
            return Earlier(row,requireReadable).Prepend(first).Where(r=>r.pack.Compatible).ToArray();
        }

        // Prepare the next history before switching the installation pointer.
        // A failed switch leaves the existing chain usable. When stepping
        // backwards, keep only revisions older than the selected version.
        private static PackRevision[] Retained(Installation? old,Installation? next,PackRevision[] earlier)
        {
            if (old?.previous is not { } first || next is not {digest:{ },previous:{ } prior}) return [];
            var before=Version.Parse(prior.pack.version);
            return earlier.Prepend(first).Where(r=>r.pack.Compatible && Version.Parse(r.pack.version)<before)
                .Take(HistoryDepth-1).Select(r=>r with {source=r.source??old.source}).ToArray();
        }

        private void ForgetHistory(string? digest)
        {
            if (digest==null) return;
            try { File.Delete(HistoryFile(digest)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            { warning=UiText.T("插件已切换。旧文件仍被占用。"); }
        }
    }
}
