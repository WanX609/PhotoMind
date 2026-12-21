using Velopack;
using Velopack.Sources;

namespace PhotoMind;

// One feed check can fetch several release manifests. Bound the whole check.
// Package bodies use a separate inactivity deadline, not a total time limit.
internal sealed class UpdateDownloader(TimeSpan checkLimit,TimeSpan idleLimit) : HttpClientFileDownloader
{
    private CancellationToken checking;

    // StudioUpdates serializes checks, including checks triggered by the timer.
    internal async Task<UpdateInfo?> CheckAsync(UpdateManager manager,CancellationToken token)
    {
        using var deadline=CancellationTokenSource.CreateLinkedTokenSource(token);
        deadline.CancelAfter(checkLimit);
        checking=deadline.Token;
        try
        {
            var result=await manager.CheckForUpdatesAsync();
            checking.ThrowIfCancellationRequested();
            return result;
        }
        catch (OperationCanceledException e) when (!token.IsCancellationRequested)
        {
            throw new TimeoutException("Update check timed out.",e);
        }
        finally { checking=default; }
    }

    public override async Task<string> DownloadString(string url,IDictionary<string,string>? headers,double timeout)
    {
        using var client=CreateHttpClient(headers,timeout);
        return await TryDownloadThenLowercase(uri=>client.GetStringAsync(uri,checking),url);
    }

    public override async Task<byte[]> DownloadBytes(string url,IDictionary<string,string>? headers,double timeout)
    {
        using var client=CreateHttpClient(headers,timeout);
        return await TryDownloadThenLowercase(uri=>client.GetByteArrayAsync(uri,checking),url);
    }

    public override async Task DownloadFile(string url,string targetFile,Action<int> progress,
        IDictionary<string,string>? headers,double timeout,CancellationToken cancelToken=default)
    {
        using var idle=CancellationTokenSource.CreateLinkedTokenSource(cancelToken);
        using var client=CreateHttpClient(headers,timeout);
        idle.CancelAfter(idleLimit);
        try
        {
            await TryDownloadThenLowercase(async uri=>{
                idle.Token.ThrowIfCancellationRequested();
                await using var file=new PackageFile(targetFile,idle,idleLimit);
                await DownloadToStreamInternal(client,uri,file,progress,idle.Token);
                return true;
            },url);
        }
        catch (OperationCanceledException e) when (!cancelToken.IsCancellationRequested)
        {
            throw new TimeoutException("Update download stalled.",e);
        }
    }

    // Velopack coalesces progress notifications and can omit them entirely for
    // chunked responses. Both of its copy paths write to the destination.
    private sealed class PackageFile(string path,CancellationTokenSource idle,TimeSpan limit)
        : FileStream(path,FileMode.Create,FileAccess.Write,FileShare.None,4096,useAsync:true)
    {
        public override Task WriteAsync(byte[] data,int offset,int count,CancellationToken token)
        {
            if (count>0) idle.CancelAfter(limit);
            return base.WriteAsync(data,offset,count,token);
        }

        public override ValueTask WriteAsync(ReadOnlyMemory<byte> data,CancellationToken token=default)
        {
            if (!data.IsEmpty) idle.CancelAfter(limit);
            return base.WriteAsync(data,token);
        }
    }
}
