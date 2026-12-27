using System.Buffers.Binary;
using System.IO.Pipes;
using System.IO.MemoryMappedFiles;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;

namespace PhotoMind;

// The UI can revoke a consenting writer, never request code execution, file
// access or a save from the producer. Keep only the selected canvas and,
// during startup, its first nonempty preview until it can be displayed.
internal sealed partial class LiveFeed : IDisposable
{
    private sealed record Notice(string key, long seq, int[] size, string revision, string status,
        string label, string path, bool saved, string source, string layer, int count,
        bool canStep=false, int[]? focus=null, long generation=0, bool canPace=false,
        string writer="", bool stopped=false, bool canInspect=false, string agent="", long savedAt=0, string[]? retired=null,
        string fileStamp="");
    private sealed record LayerInfo(string name,int count,int depth,bool active,bool locked,bool visible,bool group);
    private sealed class Row(int id, long client, Notice note)
    {
        internal readonly int Id=id;
        internal long Client=client;
        internal Notice Note=note;
        internal long Changed=Environment.TickCount64;
        internal bool Failed;
        // The current notice was rendered once, even if its cold frame has
        // since left the two-image cache. A heartbeat is not a frame request.
        internal bool Captured;
        internal string? Stopping;
        internal bool StopUnconfirmed;
        internal long LastSave=note.savedAt;
        // Only connected publishers have cursors. A heartbeat is not a new stroke.
        internal readonly Dictionary<long,long> Seen=[];
    }
    private sealed record ImageFrame(Row Row, Notice Note, long Serial, int[] Size, byte[] Pixels, LayerInfo[]? Layers=null);

    private readonly object gate = new();
    private readonly List<Row> rows = [];
    private readonly CancellationTokenSource stop = new();
    private readonly SemaphoreSlim slots = new(16);
    private FileStream? marker;
    // A restricted launch may allow current-user pipes but deny profile writes.
    // Publish only the pipe nonce and readiness, scoped to this logon session.
    private MemoryMappedFile? discovery;
    private MemoryMappedViewAccessor? signal;
    public bool ProfileDenied => signal!=null;
    private readonly string name = "PhotoMind-Live-" + Guid.NewGuid().ToString("N");
    private int nextId, selected; // -1 waits for a fresh event, 0 browses without rendering
    private long nextClient, serial, stepUntil;
    private ImageFrame? last, opening;
    // At most two cold previews, never a backlog of animations for hidden tabs.
    private readonly List<ImageFrame> parked=[];
    private readonly HashSet<int> watched=[];
    private readonly HashSet<int> incoming=[];
    // Only an explicit new --watch can suggest activating a tab. Use the
    // same local path comparison as saved frames. Never open a requested file.
    private readonly Dictionary<string,long> targets=new(StringComparer.OrdinalIgnoreCase);
    private int suggested;
    private long armUntil;

    private void Park(ImageFrame? frame)
    {
        if (frame==null || frame.Row.Id<=0) return;
        parked.RemoveAll(f=>f.Row.Id==frame.Row.Id);
        parked.Insert(0,frame);
        if (parked.Count>2) parked.RemoveAt(2);
    }
    private bool firstMark, natural, skipPreviews;
    private string inspection="";

    public void EndInspection(string grant)
    {
        lock(gate)
            if (inspection==grant) inspection="";
    }
    private bool armed;
    private readonly Action? wake;
    private int wakePending;
    private string error = "";

    // A slow or background WebView needs at most one pending notification.
    private void Notify()
    {
        if (wake!=null && Interlocked.Exchange(ref wakePending,1)==0) wake();
    }

    private void Ready(bool value)
    {
        if (armed==value) return;
        if (signal!=null)
        {
            signal.Write(0,(byte)(value?2:1));
            armed=value;
            return;
        }
        if (marker==null) return;
        try
        {
            marker.SetLength(value?1:0);
            armed=value;
        }
        catch (Exception e) when (e is IOException or ObjectDisposedException) { }
    }

    private void RetireMarker()
    {
        signal?.Write(0,(byte)0);
        signal?.Dispose();
        signal=null;
        discovery?.Dispose();
        discovery=null;
        if (marker is not { } file) return;
        Ready(false);
        marker=null;
        // DeleteOnClose can leave the name visible while a scanner has a shared
        // handle. Withdraw it from discovery before releasing our own handle.
        try
        {
            File.Move(file.Name,Path.Combine(Path.GetDirectoryName(file.Name)!,"."+name+".closed"));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            // The pipe is stopped. DeleteOnClose still removes the marker.
        }
        finally { file.Dispose(); }
    }

    public LiveFeed(string folder, Action notify, bool watch, bool allowSessionMarker)
    {
        wake=notify;
        selected=watch?-1:0;
        try
        {
            // The length is a readiness bit. No canvas data is written here.
            // DeleteOnClose also handles a terminated app process.
            var first = Server();
            try
            {
                try
                {
                    Directory.CreateDirectory(folder);
                    marker = new FileStream(Path.Combine(folder,name),FileMode.CreateNew,FileAccess.Write,
                        FileShare.ReadWrite|FileShare.Delete,1,FileOptions.DeleteOnClose);
                }
                catch (UnauthorizedAccessException) when (allowSessionMarker)
                {
                    discovery=MemoryMappedFile.CreateNew(@"Local\PhotoMind-Live-v1",33);
                    signal=discovery.CreateViewAccessor(0,33);
                    signal.WriteArray(1,System.Text.Encoding.ASCII.GetBytes(name[^32..]),0,32);
                    signal.Write(0,(byte)1);
                }
            }
            catch { first.Dispose(); RetireMarker(); throw; }
            _=Task.Run(()=>Accept(first));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or NotSupportedException)
        {
            error=UiText.T("本机实时预览启动失败，请检查用户目录权限后重新开启。");
        }
    }

    private NamedPipeServerStream Server() => new(name,PipeDirection.InOut,
        NamedPipeServerStream.MaxAllowedServerInstances,PipeTransmissionMode.Byte,
        PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly,16384,1024);

    private async Task Accept(NamedPipeServerStream first)
    {
        NamedPipeServerStream? pipe = first;
        try
        {
            while (!stop.IsCancellationRequested)
            {
                await slots.WaitAsync(stop.Token);
                pipe ??= Server();
                await pipe.WaitForConnectionAsync(stop.Token);
                _=ReadClient(pipe,++nextClient);
                pipe=null;
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ObjectDisposedException)
        {
            lock(gate)
            {
                error=UiText.T("实时连接已中断，关闭后重新开启即可重试。");
                RetireMarker();
            }
        }
        finally { pipe?.Dispose(); }
    }

    private static int ReadInt(byte[] bytes, int offset=0)
        => BinaryPrimitives.ReadInt32LittleEndian(bytes.AsSpan(offset,4));

    private static Notice Parse(byte[] raw)
    {
        var n = JsonSerializer.Deserialize<Notice>(raw) ?? throw new InvalidDataException();
        static bool Identifier(string? value) => value is {Length:32} && value.All(char.IsAsciiHexDigit);
        if (!Identifier(n.key) || !Identifier(n.revision) || n.seq<1 || n.count<0 || n.generation is <0 or >=9007199254740992 ||
            n.writer==null || n.writer.Length>0 && !Identifier(n.writer) || n.agent is not {Length:<=64} ||
            n.retired is {Length:>24} || n.retired!=null && !n.retired.All(Identifier) ||
            n.savedAt is <0 or >253402300799999 || n.stopped && (n.writer.Length==0 || n.status!="saved" || !n.saved) ||
            n.focus is {Length: not 4} || n.size is not [>0 and <=100000,>0 and <=100000] ||
            n.label is not { Length:<=240 } || n.layer is not { Length:<=200 } ||
            n.path is not { Length:<8192 } || n.fileStamp is not {Length:<=48} ||
            n.fileStamp.Any(c=>!char.IsAsciiDigit(c) && c!='-') ||
            n.source is not ("MCP" or "Python" or "CLI") ||
            n.status is not ("preview" or "committed" or "saved" or "trial" or "rollback" or "failed" or "unsaved"))
            throw new InvalidDataException("Invalid live frame");
        // Stream names are data, never commands. Only an explicit Open click can
        // load a saved local PhotoMind project. Reject UNC paths, devices and ADS.
        if (ProjectPath(n.path) is string path) return n with {path=path};
        return n with {path="",saved=false};
    }

    private static string? ProjectPath(string? p) =>
        p is {Length:>3 and <8192} && char.IsAsciiLetter(p[0]) && p[1]==':' && p[2]=='\\' &&
        !p.AsSpan(2).Contains(':') && MainForm.IsProject(p) ? Path.GetFullPath(p) : null;

    private void ExpireTargets(long now)
    {
        if (targets.Count==0) return;
        foreach(var entry in targets)
            if (entry.Value<=now) targets.Remove(entry.Key);
    }

    private bool RegisterTarget(byte[] header)
    {
        if (ProjectPath(JsonSerializer.Deserialize<string>(header)) is not string path) return false;
        lock(gate)
        {
            if (selected==0 || selected==-1 && !armed || !RememberTarget(path)) return false;
            armUntil=0;
            if (selected!=-1) Ready(false);
            return true;
        }
    }

    private Row? Update(Notice news,long client)
    {
        // A pipe can stay open after Save As or an SDK preview eviction. Never
        // release another producer's lease or infer idleness from wall time.
        if (news.retired!=null || news.status=="saved")
            foreach(var r in rows)
            {
                if (r.Client!=client || r.Id<=0) continue;
                bool switched=r.Note.key==news.key && r.Note.seq<news.seq &&
                    news.status=="saved" && r.Note.path.Length>0 && news.path.Length>0 &&
                    !string.Equals(r.Note.path,news.path,StringComparison.OrdinalIgnoreCase);
                if (switched || news.retired?.Contains(r.Note.key)==true) Disconnect(r,client);
            }
        // Follow the native project, even when its next writer opens the file
        // before the previous one exits. Save As and independent drafts stay separate.
        var row=rows.FirstOrDefault(x=>x.Id>0 && x.Note.key==news.key &&
            (x.Note.path.Length==0 ? x.Client==client :
                string.Equals(x.Note.path,news.path,StringComparison.OrdinalIgnoreCase)));
        bool newWriter=row==null || row.Client!=client || news.writer!=row.Note.writer && news.writer.Length>0;
        if (row!=null)
        {
            if (news.seq<=row.Seen.GetValueOrDefault(client))
                return row.Client==client && row.Note.seq==news.seq ? row : null;
            row.Seen[client]=news.seq;
            if (news.generation<row.Note.generation) return null;
            // Keep the in-progress writer until another one actually saves.
            if (news.generation==row.Note.generation && row.Client!=client && row.Client!=0 &&
                row.Note.status is "preview" or "committed" or "trial" && news.status!="saved")
                return null;
        }
        if (row==null)
        {
            if (rows.Count>=24)
            {
                int remove=rows.FindLastIndex(x=>x.Id>0 && x.Id!=selected && x.Client==0);
                if (remove<0) remove=rows.FindLastIndex(x=>x.Id>0 && x.Id!=selected);
                if (remove<0) return null;
                incoming.Remove(rows[remove].Id);
                rows.RemoveAt(remove);
            }
            row=new Row(++nextId,client,news);
            row.Seen[client]=news.seq;
        }
        else
        {
            rows.Remove(row);
            if (row.Note.writer!=news.writer || news.stopped) row.StopUnconfirmed=false;
            if (row.Client!=client || row.Note.writer!=news.writer || news.stopped) row.Stopping=null;
            if (news.savedAt>0) row.LastSave=news.savedAt;
            row.Client=client;
            row.Note=news;
            row.Captured=false;
            row.Changed=Environment.TickCount64;
            row.Failed=false;
        }
        rows.Insert(0,row);
        long now=Environment.TickCount64;
        ExpireTargets(now);
        bool requested=news.count>0 && targets.Count!=0 && targets.Remove(news.path);
        if (selected!=-1 && row.Id!=selected && (requested || armUntil>now && newWriter))
        {
            armUntil=0;
            Ready(false);
            suggested=requested && targets.Count==0 && incoming.Count==0 && selected>0 &&
                !rows.Any(r=>r!=row && r.Client!=0 && !r.Note.stopped) ? row.Id : 0;
            incoming.Add(row.Id);
            Notify();
        }
        if (selected==-1 && (requested || targets.Count==0))
        {
            Ready(false);
            firstMark=true;
            selected=row.Id;
        }
        return row;
    }

    private bool RememberTarget(string path)
    {
        long now=Environment.TickCount64;
        ExpireTargets(now);
        if (targets.Count>=24 && !targets.ContainsKey(path)) return false;
        targets[path]=now+600000;
        return true;
    }

    // A second instance may activate us while the WebView is busy. Start
    // listening now, not when the tab eventually handles its notification.
    public bool AwaitNext(string project)
    {
        lock(gate)
        {
            bool targeted=ProjectPath(project) is string path && RememberTarget(path);
            if (selected>0 || selected==Paired)
            {
                // A second --watch must not detach the active writer or steal
                // the foreground from a stroke, another Agent or a modal.
                armUntil=targeted?0:Environment.TickCount64+15000;
                Ready(true);
                return false;
            }
            selected=-1;
            last=opening=null;
            skipPreviews=false;
            Ready(false);
            return true;
        }
    }

    private async Task ReadClient(NamedPipeServerStream pipe,long client)
    {
        var cancel=stop.Token;
        var prefix=new byte[8];
        try
        {
            using (pipe)
            {
                while (!cancel.IsCancellationRequested)
                {
                    await pipe.ReadExactlyAsync(prefix.AsMemory(0,4),cancel);
                    int length=ReadInt(prefix);
                    if (length is <0 and >=-32768)
                    {
                        var request=new byte[-length];
                        await pipe.ReadExactlyAsync(request,cancel);
                        await pipe.WriteAsync(new byte[]{RegisterTarget(request)?(byte)'W':(byte)0},cancel);
                        return;
                    }
                    if (length is <=0 or >32768) return;
                    var header=new byte[length];
                    await pipe.ReadExactlyAsync(header,cancel);
                    var news=Parse(header);
                    Row? row;
                    bool send,details,revoke;
                    int pace;
                    lock(gate)
                    {
                        row=Update(news,client);
                        // Negotiate only modes the writer understands. Older SDKs
                        // can continue sending ordinary frames or short samples.
                        pace=news.canStep && row!=null && selected==row.Id && Environment.TickCount64<stepUntil
                            ? (natural && news.canPace ? 4 : 2) : 0;
                        // Pausing and background tabs still receive authoritative
                        // saves, rollbacks and disconnects. Skip transient renders.
                        revoke=row!=null && row.Client==client && row.Stopping==news.writer &&
                            news.writer.Length>0 && !news.stopped && row.Note.seq==news.seq;
                        bool visible=row!=null && selected==row.Id;
                        details=visible && news.canInspect && inspection.Length!=0;
                        bool capture=visible
                            ? (!skipPreviews || news.status is not ("preview" or "trial")) &&
                              (!ReferenceEquals(last?.Note,row!.Note) || details && last?.Layers==null)
                            : row!=null && !row.Captured && (news.status=="saved" &&
                              (watched.Contains(row.Id)||incoming.Contains(row.Id)) ||
                              incoming.Contains(row.Id) && !parked.Any(f=>f.Row==row));
                        send=!revoke && capture && row!=null && !row.Failed && row.Note.seq==news.seq;
                    }
                    byte response=pace switch {
                        4 => (byte)(send?4:5), 2 => (byte)(send?2:3), _ => (byte)(send?1:0)
                    };
                    if (revoke) response=6;
                    else if (send&&details) response|=8;
                    await pipe.WriteAsync(new byte[]{response},cancel);
                    if (!send || row==null) continue;
                    LayerInfo[]? inventory=null;
                    if (details)
                    {
                        await pipe.ReadExactlyAsync(prefix.AsMemory(0,4),cancel);
                        int n=ReadInt(prefix);
                        if (n is <2 or >196608) return;
                        var data=new byte[n];
                        await pipe.ReadExactlyAsync(data,cancel);
                        inventory=JsonSerializer.Deserialize<LayerInfo[]>(data);
                        if (inventory==null || inventory.Length>256 || inventory.Any(l=>l==null ||
                            l.name is not {Length:<=192} || l.count<0 || l.depth<0)) return;
                    }
                    await pipe.ReadExactlyAsync(prefix,cancel);
                    int w=ReadInt(prefix),h=ReadInt(prefix,4);
                    if (w==0 && h==0)
                    {
                        lock(gate)
                            if (row.Client==client && row.Note.seq==news.seq) row.Failed=true;
                        Notify();
                        continue;
                    }
                    if (w is <1 or >1440 || h is <1 or >1440 || w>news.size[0] || h>news.size[1])
                        return;
                    var rgba=new byte[w*h*4];
                    await pipe.ReadExactlyAsync(rgba,cancel);
                    lock(gate)
                    {
                        if (row.Client==client && row.Note.seq==news.seq)
                        {
                            row.Captured=true;
                            var arrived=new ImageFrame(row,row.Note,++serial,[w,h],rgba,inventory);
                            if (row.Id!=selected)
                            {
                                Park(arrived);
                                continue;
                            }
                            last=arrived;
                            if (news.stopped) opening=null;
                            // Retain at most the first nonempty picture and the
                            // newest one until the waiting tab is on screen.
                            if (firstMark && news.count>0)
                            {
                                firstMark=false;
                                opening=last;
                            }
                            if (news.status is "rollback" or "failed") opening=null;
                            Notify();
                        }
                    }
                }
            }
        }
        catch (Exception e) when (e is IOException or InvalidDataException or JsonException or
            OperationCanceledException or ObjectDisposedException or ArgumentException or NotSupportedException)
        { /* One disconnected or malformed producer cannot affect the other sessions. */ }
        finally
        {
            lock(gate)
            {
                foreach(var row in rows) Disconnect(row,client);
            }
            slots.Release();
        }
    }

    private void Disconnect(Row row,long client)
    {
        row.Seen.Remove(client);
        if (row.Client!=client) return;
        if (row.Stopping!=null && !row.Note.stopped) row.StopUnconfirmed=true;
        row.Client=0;
        row.Stopping=null;
        if (selected==row.Id) Notify();
    }

    public void RequestStop(int id,string writer)
    {
        lock(gate)
        {
            var row=rows.FirstOrDefault(x=>x.Id==id);
            if (id!=selected || row==null || id<=0 || row.Client==0 || writer.Length==0 ||
                row.Note.writer!=writer || row.Note.stopped || !row.Note.saved)
                throw new InvalidOperationException(UiText.T("绘画会话已变化，请确认当前画布。"));
            row.Stopping=writer;
        }
    }

    private static object Info(Row row, Notice n, LayerInfo[]? layers=null) => new {
        id=row.Id,n.source,n.size,n.revision,n.status,n.label,n.layer,n.count,n.focus,n.generation,
        name=n.path.Length>0 ? Path.GetFileNameWithoutExtension(n.path) : "未命名画布",
        path=n.path, saved=n.saved, connected=row.Client!=0, failed=row.Failed,
        stopUnconfirmed=row.StopUnconfirmed,
        n.writer,n.stopped,n.agent,stopping=row.Stopping!=null,savedAt=row.LastSave,n.fileStamp,layers,
        age=Math.Max(0,(Environment.TickCount64-row.Changed)/1000)
    };

    public string State(JsonElement request, bool select, out byte[]? pixels,
        out (string path,string stamp)? watchedSave, bool inspectAllowed=false)
    {
        lock(gate)
        {
            Interlocked.Exchange(ref wakePending,0);
            bool updateTabs=request.TryGetProperty("watching",out var ids) && ids.ValueKind==JsonValueKind.Array;
            bool standby=false;
            if (updateTabs)
            {
                watched.Clear();
                foreach (var watchId in ids.EnumerateArray().Take(24))
                    if (watchId.TryGetInt32(out int openId))
                    {
                        if (openId>0) watched.Add(openId);
                        else if (openId==-1) standby=true;
                    }
                incoming.RemoveWhere(watched.Contains);
                if (!incoming.Contains(suggested)) suggested=0;
                parked.RemoveAll(f=>!watched.Contains(f.Row.Id)&&!incoming.Contains(f.Row.Id));
            }
            if (request.TryGetProperty("unpair",out var unpair) && unpair.GetBoolean()) Unpair();
            if (select)
            {
                int id=request.GetProperty("select").GetInt32();
                if (id is not (-1 or 0) && !rows.Any(r=>r.Id==id))
                    throw new ArgumentException(UiText.T("这幅画布已离开，请重新选择。"));
                if (id==-1 && selected>0 && request.TryGetProperty("resume",out var resume) && resume.GetBoolean())
                    id=selected;
                if (selected!=id)
                {
                    var restore=parked.Find(f=>f.Row.Id==id);
                    if (restore!=null) parked.Remove(restore);
                    if (watched.Contains(selected)) Park(last);
                    last=restore;
                    opening=null;
                    firstMark=false;
                    selected=id;
                    if (id==0 && !standby) { targets.Clear();armUntil=0; }
                }
                if (id==0 && !updateTabs) Unpair();
            }
            if (request.TryGetProperty("step",out var step))
            {
                stepUntil=step.GetBoolean() && selected!=0 ? Environment.TickCount64+1200 : 0;
                natural=request.TryGetProperty("natural",out var mode) && mode.GetBoolean();
                inspection=inspectAllowed && selected>0 && request.TryGetProperty("inspect",out var enabled) && enabled.GetBoolean()
                    ? request.Field("inspectGrant") : "";
            }
            if (selected==Paired) ReadWorkspace();
            rows.RemoveAll(r=>r.Id>0 && r.Client==0 && r.Id!=selected && !watched.Contains(r.Id) &&
                Environment.TickCount64-r.Changed>600000);
            long since=request.TryGetProperty("since",out var item)?item.GetInt64():0;
            bool visible=request.TryGetProperty("pixels",out var want) && want.GetBoolean();
            if (request.TryGetProperty("step",out _))
                skipPreviews=!visible && !select && selected>0 && !firstMark;
            if (updateTabs) Ready(selected==-1&&(visible||standby) || armUntil>Environment.TickCount64);
            var frame=last!=null && last.Serial!=since && visible ? last : null;
            if (visible && opening!=null)
            {
                if (since==0 && stepUntil>Environment.TickCount64) frame=opening;
                opening=null;
            }
            bool more=frame!=null && frame!=last;
            pixels=frame?.Pixels;
            watchedSave=!more && frame!=null && frame.Row.Id>0 && ReferenceEquals(frame.Note,frame.Row.Note)
                && frame.Note is {saved:true,status:"saved",fileStamp.Length:>0,path.Length:>0}
                ? (frame.Note.path,frame.Note.fileStamp) : null;
            return Wire.Success(new {
                enabled=true,error,selected,pair=shared?.Name,incoming=incoming.ToArray(),suggested,
                pendingTargets=targets.Count,rows=rows.Select(r=>Info(r,r.Note)).ToArray(),
                more,behind=more || selected>0 && rows.Any(r=>r.Id==selected && !ReferenceEquals(last?.Note,r.Note)),
                shot=frame==null?null:Info(frame.Row,frame.Note,inspectAllowed?frame.Layers:null),version=frame?.Serial,
                image=frame?.Size
            });
        }
    }

    public bool Writing(string path)
    {
        lock(gate) return rows.Any(r=>r.Client!=0 && !r.Note.stopped &&
            string.Equals(r.Note.path,path,StringComparison.OrdinalIgnoreCase));
    }

    public string SavedFile(int id,JsonElement? expected=null,bool currentOnly=false)
    {
        lock(gate)
        {
            var row=rows.FirstOrDefault(r=>r.Id==id);
            if (row?.Note.saved==true && row.Note.path.Length>0)
            {
                if (currentOnly && id!=selected)
                    throw new InvalidOperationException(UiText.T("绘画会话已变化，请确认当前画布。"));
                if (expected is { } stamp && (row.Failed || row.StopUnconfirmed || row.Client!=0 && !row.Note.stopped ||
                    row.Note.status!="saved" || row.Note.revision!=stamp.Field("revision") ||
                    row.Note.generation!=stamp.GetProperty("generation").GetInt64() ||
                    !ReferenceEquals(last?.Note,row.Note)))
                    throw new InvalidOperationException(UiText.T("工程有新进展，请等待当前画面同步。"));
                if (id==Paired && File.GetAttributes(row.Note.path).HasFlag(FileAttributes.ReparsePoint))
                    throw new ArgumentException(UiText.T("请从文件菜单直接打开实际工程。"));
                return row.Note.path;
            }
            throw new ArgumentException(UiText.T("这幅画还没有保存为原生工程。"));
        }
    }

    public void Dispose()
    {
        stop.Cancel();
        lock(gate)
        {
            Unpair();
            RetireMarker();
            rows.Clear();
            last=opening=null;
            selected=0;
        }
    }
}

internal sealed partial class MainForm
{
    private LiveFeed? live;
    private CoreWebView2SharedBuffer? livePixels;
    private string LiveSetting => Path.Combine(profile,"live.setting");
    private string LiveFolder => Path.Combine(check?workspace:profile,"live");

    private void StartLive(bool watch)
    {
        if (check && Environment.GetEnvironmentVariable("PHOTOMIND_TEST_LIVE")!="1") return;
        if (!check && File.Exists(LiveSetting))
        {
            try { if (File.ReadAllText(LiveSetting)=="off") return; }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return; }
        }
        live=new LiveFeed(LiveFolder,WakeViewer,watch,!check);
    }

    private void WakeViewer()
    {
        try
        {
            BeginInvoke(() =>
            {
                if (!IsDisposed && ready && Web.Source==Page)
                    Web.PostWebMessageAsJson("""{"liveChanged":true}""");
            });
        }
        catch (InvalidOperationException) { } // Already closing or not shown yet.
    }

    private string ReadLive(string command,JsonElement body)
    {
        if (command=="livePair")
        {
            if (live==null) return Wire.Failure(UiText.T("请先开启本机实时预览。"));
            using var picker = new FolderBrowserDialog {
                Description=UiText.T("选择 Agent 可以读写的本机工作文件夹。临时预览会在退出观看后删除。"),
                UseDescriptionForTitle=true, ShowNewFolderButton=true, ShowPinnedPlaces=true
            };
            if (!check && picker.ShowDialog(this)!=DialogResult.OK) return Wire.Success(null!);
            return Wire.Success(live.Pair(check?workspace:picker.SelectedPath));
        }
        if (command=="liveEnable")
        {
            bool enable=body.GetProperty("enabled").GetBoolean();
            if (!check) File.WriteAllText(LiveSetting,enable?"on":"off");
            if (!enable)
            {
                live?.Dispose();
                live=null;
            }
            else live??=new LiveFeed(LiveFolder,WakeViewer,false,!check);
        }
        if (live==null) return Wire.Success(new {enabled=false,selected=0,rows=Array.Empty<object>()});
        if (command=="liveStop")
        {
            if (!pluginStore.Allows(body.Field("grant"),"live.stop")) return Wire.Failure(UiText.T("插件未获准执行此操作。"));
            live.RequestStop(body.GetProperty("session").GetInt32(),body.Field("writer"));
            return Wire.Success(true);
        }
        string result=live.State(body,command=="liveSelect",out byte[]? pixels,out var watchedSave,
            pluginStore.Allows(body.Field("inspectGrant"),"live.layers"));
        SharePixels(pixels);
        if (watchedSave is { } saved) _=RememberWatch(saved.path,saved.stamp);
        return result;
    }

    private void SharePixels(byte[]? pixels)
    {
        if (pixels!=null)
        {
            livePixels=Web.Environment.CreateSharedBuffer((ulong)pixels.Length);
            using var stream=livePixels.OpenStream();
            stream.Write(pixels);
        }
    }
}
