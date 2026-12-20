namespace PhotoMind;

internal sealed partial class MainForm
{
    // Only the UI thread touches the catalog. FileSystemWatcher callbacks merge
    // paths under a short lock; a burst posts one notification to the WebView.
    private sealed class ProjectWatch : IDisposable
    {
        private readonly FileSystemWatcher files, folders;
        private readonly System.Threading.Timer notify;
        private readonly object sync=new();
        private readonly HashSet<string> dirty=new(StringComparer.OrdinalIgnoreCase);
        private readonly HashSet<string> branches=new(StringComparer.OrdinalIgnoreCase);
        private bool failed,scheduled,disposed;
        internal string Root => files.Path;

        internal ProjectWatch(string root,Action wake)
        {
            files=new(root) { IncludeSubdirectories=true,
                NotifyFilter=NotifyFilters.FileName|NotifyFilters.LastWrite|NotifyFilters.Size|NotifyFilters.Attributes };
            folders=new() { IncludeSubdirectories=true,NotifyFilter=NotifyFilters.DirectoryName };
            notify=new(_=>wake());
            try
            {
                folders.Path=root;
                foreach (var pattern in new[]{"*.photomind","*.impasto","*.png"}) files.Filters.Add(pattern);
                foreach (var watcher in new[]{files,folders})
                {
                    watcher.Created+=Changed;
                    watcher.Deleted+=Changed;
                    watcher.Renamed+=(sender,e)=>{ Queue(sender,e.OldFullPath); Queue(sender,e.FullPath); };
                    watcher.Error+=(_,_)=>Queue(null,null);
                }
                files.Changed+=Changed;
                folders.EnableRaisingEvents=true;
                files.EnableRaisingEvents=true;
            }
            catch { Dispose();throw; }
        }

        private void Changed(object sender,FileSystemEventArgs e)=>Queue(sender,e.FullPath);

        private void Queue(object? sender,string? path)
        {
            lock(sync)
            {
                if (disposed || failed) return;
                if (path==null || dirty.Count+branches.Count>=4096) failed=true;
                else if (sender==folders) branches.Add(path);
                else if (IsProject(path)) dirty.Add(path);
                else if (path.EndsWith(".png",StringComparison.OrdinalIgnoreCase))
                {
                    void AddPair(string png)
                    {
                        dirty.Add(Path.ChangeExtension(png,".photomind"));
                        dirty.Add(Path.ChangeExtension(png,".impasto"));
                    }
                    AddPair(path);
                    var parent=Directory.GetParent(path);
                    if (parent?.Name=="导出" && parent.Parent!=null)
                        AddPair(Path.Combine(parent.Parent.FullName,Path.GetFileName(path)));
                }
                else return;
                if (!scheduled) { scheduled=true;notify.Change(200,Timeout.Infinite); }
            }
        }

        internal bool Drain(HashSet<string> paths,out string[] directories)
        {
            lock(sync)
            {
                scheduled=false;
                paths.UnionWith(dirty);
                // A move may report both a parent and all its descendants.
                directories=branches.Where(path=>{
                    for (var dir=Directory.GetParent(path);dir!=null;dir=dir.Parent)
                        if (branches.Contains(dir.FullName)) return false;
                    return true;
                }).ToArray();
                dirty.Clear();
                branches.Clear();
                return !failed;
            }
        }

        public void Dispose()
        {
            lock(sync) disposed=true;
            notify.Dispose();
            files.Dispose();
            folders.Dispose();
        }
    }

    private ProjectWatch? projectWatch;
    private readonly HashSet<string> pendingProjects=new(StringComparer.OrdinalIgnoreCase);
    private readonly System.Windows.Forms.Timer watchRetry=new() { Interval=5000 };

    private void WakeDirectory()
    {
        try
        {
            BeginInvoke(() => {
                if (!IsDisposed && ready && Web.Source==Page)
                    Web.PostWebMessageAsJson("""{"directoryChanged":true}""");
            });
        }
        catch (InvalidOperationException) { }
    }

    private void StopProjectWatch()
    {
        projectWatch?.Dispose();
        projectWatch=null;
    }

    private bool CollectChanges(string root,HashSet<string> paths,out string[] folders)
    {
        folders=[];
        if (projectWatch?.Root==root && projectWatch.Drain(paths,out folders)) return true;
        bool retrying=watchRetry.Enabled && projectWatch==null;
        StopProjectWatch();
        try
        {
            // Subscribe before the first enumeration so writes during it are queued.
            projectWatch=new(root,WakeDirectory);
            watchRetry.Stop();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
            watchRetry.Start();
            return retrying;
        }
        return false;
    }
}
