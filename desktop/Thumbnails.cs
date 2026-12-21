using System.Drawing.Imaging;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // One background reader already owns coverGate. Browsing never needs
    // the paint worker or an open project, even on a cold cache.
    private sealed record Thumbnail(byte[] jpeg,int[] size);
    private sealed record SavedThumbnail(string stamp,Thumbnail item,byte[] checksum);
    private const int CoverLimit=96*1024, CoverBatch=16;
    private static readonly TimeSpan CoverAge=TimeSpan.FromDays(14);
    private int coversWritten;

    private string ReadThumbnail(string source,string stamp)
    {
        try
        {
            var info=new FileInfo(source);
            if (!info.Exists || info.Attributes.HasFlag(FileAttributes.ReparsePoint) ||
                FileStamp(info)!=stamp) return Wire.Success(null!);
            // Don't surface cached content when the original is no longer readable.
            using var stream=File.Open(source,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete);
            // One slot per path. Re-exporting a work must not leave a trail
            // of older revisions in the thumbnail store.
            string key=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(source)));
            var file=new FileInfo(Path.Combine(PreviewDirectory,key+".pmcover"));
            if (ReadCachedCover(file,stamp) is { } cached)
            {
                Interlocked.Increment(ref coverHits);
                return Wire.Success(cached);
            }

            Interlocked.Increment(ref coverDecodes);
            using var image=Image.FromStream(stream,false,false);
            if ((long)image.Width*image.Height>32_000_000) return Wire.Success(null!);
            double scale=Math.Min(1,360d/Math.Max(image.Width,image.Height));
            using var thumb=new Bitmap(image,Math.Max(1,(int)(image.Width*scale)),Math.Max(1,(int)(image.Height*scale)));
            using var buffer=new MemoryStream();
            thumb.Save(buffer,ImageFormat.Jpeg);
            var result=new Thumbnail(buffer.ToArray(),[image.Width,image.Height]);
            info.Refresh();
            if (!info.Exists || FileStamp(info)!=stamp) return Wire.Success(null!);
            StoreCover(file,stamp,result);
            return Wire.Success(result);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException
            or OutOfMemoryException or System.Runtime.InteropServices.ExternalException) { return Wire.Success(null!); }
    }

    private static Thumbnail? ReadCachedCover(FileInfo file,string stamp)
    {
        try
        {
            if (file.Directory!.Attributes.HasFlag(FileAttributes.ReparsePoint) || !file.Exists ||
                file.Length is 0 or >CoverLimit || file.Attributes.HasFlag(FileAttributes.ReparsePoint) ||
                DateTime.UtcNow-file.LastWriteTimeUtc>CoverAge) return null;
            using var data=file.OpenRead();
            var saved=JsonSerializer.Deserialize<SavedThumbnail>(data);
            if (saved?.stamp!=stamp || saved.item is not { jpeg: [0xff,0xd8,..,0xff,0xd9],size:[>0,>0] } item ||
                (long)item.size[0]*item.size[1]>32_000_000 ||
                !SHA256.HashData(item.jpeg).AsSpan().SequenceEqual(saved.checksum)) return null;
            return item;
        }
        catch (Exception e) when (e is JsonException or IOException or UnauthorizedAccessException) { return null; }
    }

    private void StoreCover(FileInfo file,string stamp,Thumbnail item)
    {
        try
        {
            // Allow space for base64, dimensions and JSON. Reserve a whole batch
            // before writing so normal scrolling doesn't enumerate on every miss.
            if (item.jpeg.Length>(CoverLimit-192)*3/4 ||
                Directory.CreateDirectory(PreviewDirectory).Attributes.HasFlag(FileAttributes.ReparsePoint) ||
                file.LinkTarget!=null) return;
            if (coversWritten%CoverBatch==0)
            {
                long remaining=8*1024*1024-CoverBatch*CoverLimit;
                int count=512-CoverBatch;
                var cutoff=DateTime.UtcNow-CoverAge;
                foreach (var old in PreviewFiles(".pmcover").OrderByDescending(x=>x.LastWriteTimeUtc))
                    if (old.LastWriteTimeUtc<cutoff || --count<0 || (remaining-=old.Length)<0) old.Delete();
            }
            WriteSettings(file.FullName,new SavedThumbnail(stamp,item,SHA256.HashData(item.jpeg)));
            coversWritten++;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }
}
