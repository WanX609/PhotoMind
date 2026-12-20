using System.Buffers.Binary;
using System.Text;
using System.Text.Json;

namespace PhotoMind;

// An optional, user-chosen workspace can be shared with a restricted drawing
// process which has file access there but runs under a different Windows SID.
// Never grant access to the named pipe, enumerate a project or load code here.
internal sealed partial class LiveFeed
{
    private const int Paired = -2;
    private FileStream? shared;
    private ulong generation, heartbeat;
    private long latestBeat;
    private Row? partner;

    // A local agent owns a separate preview. It never changes the user's
    // live-session selection or advertises another discovery endpoint.
    private LiveFeed() { }
    public static LiveFeed PrivatePreview() => new();

    public (long version,int[]? image,int count,int[]? focus,int[]? size) Frame(JsonElement request,string file,out byte[]? pixels)
    {
        lock (gate)
        {
            pixels=null;
            if (request.GetProperty("pixels").GetBoolean())
            {
                ReadWorkspace();
                if (last!=null && last.Serial!=request.GetProperty("since").GetInt64() &&
                    string.Equals(last.Note.path,file,StringComparison.OrdinalIgnoreCase))
                {
                    pixels=last.Pixels;
                    return (last.Serial,last.Size,last.Note.count,last.Note.focus,last.Note.size);
                }
            }
            return (0,null,0,null,null);
        }
    }

    public string Pair(string folder)
    {
        folder=Path.GetFullPath(folder);
        if (folder.Length<3 || !char.IsAsciiLetter(folder[0]) || folder[1]!=':' ||
            new DriveInfo(folder).DriveType==DriveType.Network)
            throw new ArgumentException(UiText.T("请选择本机工作文件夹。"));
        string token=Guid.NewGuid().ToString("N");
        string path=Path.Combine(folder,$".photomind-{token}.pmlive");
        var file=new FileStream(path,FileMode.CreateNew,FileAccess.ReadWrite,
            FileShare.ReadWrite|FileShare.Delete,1,FileOptions.DeleteOnClose|FileOptions.RandomAccess);
        try
        {
            file.SetLength(68);
            file.Write(Encoding.ASCII.GetBytes("PMLIVE01"+token));
        }
        catch { file.Dispose(); throw; }
        lock(gate)
        {
            Unpair();
            shared=file;
            partner=new Row(Paired,-1,new Notice("",0,[0,0],"","pending","","",false,"","",0));
            rows.Insert(0,partner);
            return path;
        }
    }

    private void Unpair()
    {
        if (partner!=null) rows.Remove(partner);
        shared?.Dispose();
        shared=null;
        partner=null;
        generation=heartbeat=0;
    }

    private void ReadWorkspace()
    {
        if (shared==null || partner==null) return;
        var file=shared;
        var row=partner;
        void Read(Span<byte> dest, long at)
        {
            while (!dest.IsEmpty)
            {
                int n=RandomAccess.Read(file.SafeFileHandle,dest,at);
                if (n==0) throw new InvalidDataException();
                dest=dest[n..];
                at+=n;
            }
        }
        try
        {
            // Both ends take a non-blocking lock for the duration of a transfer.
            // If a producer is writing now we keep the old frame until the next tick.
            file.Lock(0,1);
            try
            {
                Span<byte> head=stackalloc byte[28];
                Read(head,40);
                ulong beat=BinaryPrimitives.ReadUInt64LittleEndian(head);
                ulong next=BinaryPrimitives.ReadUInt64LittleEndian(head[8..]);
                if (next==0) return;
                if (heartbeat!=beat)
                {
                    latestBeat=Environment.TickCount64;
                    heartbeat=beat;
                }
                int w=BinaryPrimitives.ReadInt32LittleEndian(head[16..]);
                int h=BinaryPrimitives.ReadInt32LittleEndian(head[20..]);
                int len=BinaryPrimitives.ReadInt32LittleEndian(head[24..]);
                bool starting=w==0 && h==0;
                row.Client=beat!=0 && Environment.TickCount64-latestBeat<(starting?15000:4000) ? -1 : 0;
                if (next==generation && (last?.Row==row || starting)) return;
                if (len is <1 or >32768 || !starting && (w is <1 or >1440 || h is <1 or >1440) ||
                    file.Length!=68+len+w*h*4) throw new InvalidDataException();
                var header=new byte[len];
                Read(header,68);
                var news=Parse(header);
                if (w>news.size[0] || h>news.size[1]) throw new InvalidDataException();
                // A less-privileged producer cannot nominate a file outside
                // the folder the user picked. Opening still takes a user click.
                if (!string.Equals(Path.GetDirectoryName(news.path),Path.GetDirectoryName(file.Name),
                    StringComparison.OrdinalIgnoreCase))
                    news=news with {path="",saved=false};
                // Old SDKs do not check the workspace header before writing.
                if (row.Note.key==news.key && news.generation<row.Note.generation &&
                    string.Equals(row.Note.path,news.path,StringComparison.OrdinalIgnoreCase)) return;
                var rgba=new byte[w*h*4];
                Read(rgba,68+len);
                row.Failed=false;
                row.Note=news;
                row.Changed=Environment.TickCount64;
                generation=next;
                if (starting) return;
                last=new ImageFrame(row,news,++serial,[w,h],rgba);
            }
            finally { file.Unlock(0,1); }
        }
        catch (IOException) { /* Busy file. Try again on the next tick. */ }
        catch (Exception e) when (e is JsonException or ArgumentException or
            InvalidDataException or UnauthorizedAccessException or NotSupportedException)
        {
            row.Failed=true;
        }
    }
}
