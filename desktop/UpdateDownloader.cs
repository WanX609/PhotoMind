using System.Net.Http;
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
    private UpdateInfo? offer;
    internal Action<int>? Retrying { get; set; }

    // Keep the previous offer on check failure: the UI still permits that download.
    internal async Task<UpdateInfo?> CheckAsync(UpdateManager manager,CancellationToken token)
    {
        using var deadline=CancellationTokenSource.CreateLinkedTokenSource(token);
        deadline.CancelAfter(checkLimit);
        checking=deadline.Token;
        try
        {
            var result=await manager.CheckForUpdatesAsync();
            checking.ThrowIfCancellationRequested();
            // Velopack 1.2.161 compares the hexadecimal text case-sensitively.
            // Normalize only well-formed digests, never the package or URL.
            if (result!=null)
                foreach (var asset in result.DeltasToTarget.Append(result.TargetFullRelease))
                    if (asset.SHA256 is {Length:64} hash && hash.All(char.IsAsciiHexDigit))
                        asset.SHA256=hash.ToUpperInvariant();
            return offer=result;
        }
        catch (OperationCanceledException e) when (!token.IsCancellationRequested)
        {
            throw new TimeoutException("Update check timed out.",e);
        }
        finally { checking=default; }
    }

    private sealed class ResponseError(System.Net.HttpStatusCode status,TimeSpan? after)
        : HttpRequestException("Update HTTP failure",null,status)
    {
        internal TimeSpan? RetryAfter => after;
    }

    private static bool Transient(Exception e) => e switch {
        TimeoutException or HttpIOException { HttpRequestError:HttpRequestError.ResponseEnded } => true,
        HttpRequestException { StatusCode:{} status } => (int)status is 408 or 416 or 429 or 500 or 502 or 503 or 504,
        HttpRequestException h => h.HttpRequestError is HttpRequestError.ConnectionError
            or HttpRequestError.NameResolutionError or HttpRequestError.ResponseEnded,
        IOException { InnerException:System.Net.Sockets.SocketException } => true,
        _=>false
    };

    private static void EnsureSuccess(HttpResponseMessage response)
    {
        if (response.IsSuccessStatusCode) return;
        var retry=response.Headers.RetryAfter;
        var delay=retry?.Delta ?? (retry?.Date-DateTimeOffset.UtcNow);
        throw new ResponseError(response.StatusCode,delay);
    }

    private async Task RetryAsync(Func<Task> transfer,CancellationToken token)
    {
        for (int attempt=0;;attempt++)
        {
            token.ThrowIfCancellationRequested();
            try { await transfer();return; }
            catch (Exception e) when (attempt<2 && !token.IsCancellationRequested && Transient(e))
            {
                var delay=TimeSpan.FromSeconds((1<<attempt)+Random.Shared.NextDouble());
                if (e is ResponseError {RetryAfter:TimeSpan minimum} && minimum>delay) delay=minimum;
                if (delay>TimeSpan.FromSeconds(15)) throw;
                Retrying?.Invoke(attempt+1);
                await Task.Delay(delay,token);
            }
        }
    }

    public override async Task<string> DownloadString(string url,IDictionary<string,string>? headers,double timeout)
        => System.Text.Encoding.UTF8.GetString(await DownloadBytes(url,headers,timeout)).TrimStart('\uFEFF');

    public override async Task<byte[]> DownloadBytes(string url,IDictionary<string,string>? headers,double timeout)
    {
        using var client=CreateHttpClient(headers,timeout);
        byte[] result=[];
        var token=checking;
        await RetryAsync(async ()=>{
            using var response=await client.GetAsync(url,token);
            EnsureSuccess(response);
            result=await response.Content.ReadAsByteArrayAsync(token);
        },token);
        return result;
    }

    public override async Task DownloadFile(string url,string targetFile,Action<int> progress,
        IDictionary<string,string>? headers,double timeout,CancellationToken cancelToken=default)
    {
        using var client=CreateHttpClient(headers,timeout);
        var name=Uri.UnescapeDataString(new Uri(url).Segments[^1]);
        var asset=offer?.TargetFullRelease.FileName==name ? offer.TargetFullRelease
            : offer?.DeltasToTarget.FirstOrDefault(a=>a.FileName==name);
        // Only reuse bytes for the exact digest from the checked manifest.
        if (asset is not {Size:>0,SHA256.Length:64} || !asset.SHA256.All(char.IsAsciiHexDigit))
        {
            await Transfer(client,url,targetFile,null,progress,cancelToken);
            return;
        }
        // Velopack removes its .partial file on failure. Keep one independent
        // slot per package type under its per-installation download lock.
        var folder=Path.GetDirectoryName(targetFile)!;
        string prefix=asset.Type==VelopackAssetType.Full?"pm-full-":"pm-delta-";
        string path=Path.Combine(folder,prefix+asset.SHA256.ToLowerInvariant()+".resume");
        foreach (string old in Directory.EnumerateFiles(folder,prefix+"*.resume"))
        {
            var suffix=Path.GetFileNameWithoutExtension(old)[prefix.Length..];
            if (suffix.Length==64 && suffix.All(char.IsAsciiHexDigit) &&
                !string.Equals(old,path,StringComparison.OrdinalIgnoreCase)) File.Delete(old);
        }
        await RetryAsync(()=>Transfer(client,url,path,asset.Size,progress,cancelToken),cancelToken);
        cancelToken.ThrowIfCancellationRequested();
        // Hand off only a complete candidate. Velopack verifies the checksum
        // before staging; a bad candidate cannot be reused on the next try.
        File.Move(path,targetFile,true);
    }

    private async Task Transfer(HttpClient client,string url,string path,long? size,Action<int> progress,
        CancellationToken token)
    {
        using var idle=CancellationTokenSource.CreateLinkedTokenSource(token);
        var ct=idle.Token;
        await using var file=new FileStream(path,size.HasValue?FileMode.OpenOrCreate:FileMode.Create,
            FileAccess.Write,FileShare.None,4096,useAsync:true);
        if (file.Length>=size) file.SetLength(0);
        long offset=file.Length;
        idle.CancelAfter(idleLimit);
        try
        {
            using var request=new HttpRequestMessage(HttpMethod.Get,url);
            request.Headers.AcceptEncoding.ParseAdd("identity");
            if (offset>0) request.Headers.Range=new(offset,null);
            using var response=await client.SendAsync(request,HttpCompletionOption.ResponseHeadersRead,ct);
            var headers=response.Content.Headers;
            if (offset>0 && response.StatusCode==System.Net.HttpStatusCode.RequestedRangeNotSatisfiable)
                file.SetLength(0);
            EnsureSuccess(response);
            if (response.StatusCode==System.Net.HttpStatusCode.PartialContent)
            {
                var range=headers.ContentRange;
                if (offset==0 || range?.Unit!="bytes" || range.From!=offset || range.Length!=size || range.To!=size-1)
                {
                    file.SetLength(0);
                    throw new InvalidDataException("Invalid update range");
                }
            }
            else if (response.StatusCode==System.Net.HttpStatusCode.OK) offset=0;
            else throw new InvalidDataException("Unexpected package response");
            if (size.HasValue && headers.ContentLength is long length && length!=size-offset)
                throw new InvalidDataException("Wrong update length");
            file.SetLength(offset);
            file.Position=offset;
            long? total=size??headers.ContentLength;
            int last=-1;
            void Report()
            {
                if (total is not >0) return;
                int percent=(int)(file.Position*100d/total.Value);
                if (percent!=last) progress(last=percent);
            }
            Report();
            await using var stream=await response.Content.ReadAsStreamAsync(ct);
            byte[] buffer=new byte[65536];
            while (true)
            {
                idle.CancelAfter(idleLimit);
                int count=await stream.ReadAsync(buffer,ct);
                if (count==0) break;
                if (file.Position>total-count) throw new InvalidDataException("Oversized update");
                await file.WriteAsync(buffer.AsMemory(0,count),ct);
                Report();
            }
            if (total.HasValue && file.Position!=total)
                throw new HttpIOException(HttpRequestError.ResponseEnded,"Incomplete update");
        }
        catch (OperationCanceledException e) when (!token.IsCancellationRequested)
        {
            throw new TimeoutException("Update download stalled.",e);
        }
    }
}
