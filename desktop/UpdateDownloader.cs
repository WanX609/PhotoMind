using Velopack;
using Velopack.Logging;
using Velopack.Sources;

namespace PhotoMind;

// Stable releases always carry a complete Windows feed. The moving URL is
// only for discovery. An offer may stay on screen across another release.
internal sealed class OfficialUpdateSource(IFileDownloader downloader)
    : SimpleWebSource(Feed,downloader)
{
    internal const string Repository="https://github.com/WanX609/PhotoMind/";
    internal const string Feed=Repository+"releases/latest/download/";

    public override async Task<VelopackAssetFeed> GetReleaseFeed(IVelopackLogger logger,string? appId,
        string channel,Guid? stagingId,VelopackAsset? latestLocalRelease)
    {
        var feed=await base.GetReleaseFeed(logger,appId,channel,stagingId,latestLocalRelease);
        if (feed?.Assets is not {} assets || !assets.Any(a=>a?.Type==VelopackAssetType.Full) ||
            !assets.All(a=>a is {PackageId:"PhotoMind.Studio",Version.IsPrerelease:false,Size:>0,SHA256.Length:64}
                && a.SHA256.All(char.IsAsciiHexDigit)
                && a.FileName==$"PhotoMind.Studio-{a.Version}-{(a.Type==VelopackAssetType.Full?"full":"delta")}.nupkg"))
            throw new InvalidDataException("Invalid stable PhotoMind update feed.");
        return feed;
    }

    public override Task DownloadReleaseEntry(IVelopackLogger logger,VelopackAsset releaseEntry,
        string localFile,Action<int> progress,CancellationToken cancelToken)
    {
        string version=releaseEntry.Version.ToString();
        var pinned=new SimpleWebSource($"{Repository}releases/download/v{version}/",Downloader);
        return pinned.DownloadReleaseEntry(logger,releaseEntry,localFile,progress,cancelToken);
    }
}

// Bound the whole check, including redirects.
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
