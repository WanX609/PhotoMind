using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using PhotoMind;
using Velopack;
using Velopack.Locators;
using Velopack.Sources;

// Real TCP connections, including truncated HTTP bodies. No external services.
internal static class UpdateRecoveryChecks
{
    internal static async Task Run(string folder,CancellationToken token,byte[]? package=null)
    {
        using var listener=new TcpListener(IPAddress.Loopback,0);
        listener.Start();
        string url=$"http://{listener.LocalEndpoint}/";
        var bytes=package??RandomNumberGenerator.GetBytes(256*1024);
        string name="PhotoMind.Studio-0.21.1-full.nupkg";
        string path=Path.Combine(folder,name+".partial");
        var feed=JsonSerializer.SerializeToUtf8Bytes(new { Assets=new[]{new {
            PackageId="PhotoMind.Studio",Type="Full",Version="0.21.1",Size=bytes.Length,
            FileName=name,SHA256=Convert.ToHexStringLower(SHA256.HashData(bytes))
        }}});
        int split=(int)(bytes.LongLength*72/100);
        async Task Reply(int code,int? expectedRange,ReadOnlyMemory<byte> body,string extra="",int? size=null)
        {
            using var peer=await listener.AcceptTcpClientAsync(token);
            var stream=peer.GetStream();
            using var reader=new StreamReader(stream,leaveOpen:true);
            string? range=null;
            while (await reader.ReadLineAsync(token) is { Length:>0 } line)
                if (line.StartsWith("Range:",StringComparison.OrdinalIgnoreCase)) range=line.Split(':')[1].Trim();
            if (range!=(expectedRange.HasValue?$"bytes={expectedRange}-":null))
                throw new Exception($"Unexpected Range '{range}', expected {expectedRange}");
            var headers=$"HTTP/1.1 {code} Test\r\nConnection: close\r\nContent-Length: {size??body.Length}\r\n{extra}\r\n";
            await stream.WriteAsync(Encoding.ASCII.GetBytes(headers),token);
            await stream.WriteAsync(body,token);
        }
        async Task<(UpdateDownloader,UpdateManager,UpdateInfo)> Open(bool retry=false)
        {
            var web=new UpdateDownloader(TimeSpan.FromSeconds(10),TimeSpan.FromSeconds(5));
            var manager=new UpdateManager(new SimpleWebSource(url,web),
                locator:new TestVelopackLocator("PhotoMind.Studio","0.21.0",folder));
            var check=web.CheckAsync(manager,token);
            if (retry) await Reply(503,null,Array.Empty<byte>());
            await Reply(200,null,feed);
            var result=await check.WaitAsync(token)??throw new Exception("No offer");
            if (result.TargetFullRelease.SHA256!=Convert.ToHexString(SHA256.HashData(bytes)))
                throw new Exception("Digest normalization failed");
            return (web,manager,result);
        }
        Task Drop()=>Reply(200,null,bytes.AsMemory(0,split),size:bytes.Length);
        Task Resume()=>Reply(206,split,bytes.AsMemory(split),
            $"Content-Range: bytes {split}-{bytes.Length-1}/{bytes.Length}\r\n");
        var (client,manager,offer)=await Open(true);
        int retries=0;
        client.Retrying=n=>retries=n;
        Task Get(CancellationToken ct)=>client.DownloadFile(url+name,path,_=>{},null,30,ct);
        var download=package==null?Get(token):manager.DownloadUpdatesAsync(offer,_=>{},token);
        await Drop();
        await Resume();
        await download.WaitAsync(token);
        if (retries!=1) throw new Exception("Wrong retry count");
        Console.WriteLine($"HTTP 503 then OK, disconnected at {split}, resumed {bytes.Length-split} bytes");
        if (package!=null)
        {
            string staged=Directory.EnumerateFiles(folder,name,SearchOption.AllDirectories).Single();
            await using var file=File.OpenRead(staged);
            if (!(await SHA256.HashDataAsync(file,token)).SequenceEqual(SHA256.HashData(package)))
                throw new Exception("Staged package differs");
            Console.WriteLine("Staged package SHA-256 matches");
            return;
        }
        void Verify()
        {
            if (!File.ReadAllBytes(path).SequenceEqual(bytes)) throw new Exception("Package differs");
            File.Delete(path);
        }
        Verify();
        using var user=CancellationTokenSource.CreateLinkedTokenSource(token);
        client.Retrying=_=>user.Cancel();
        download=Get(user.Token);
        await Drop();
        try { await download.WaitAsync(token);throw new Exception("Ignored cancellation"); }
        catch (OperationCanceledException) when (user.IsCancellationRequested) { }
        (client,_,_)=await Open();
        download=Get(token);
        await Resume();
        await download.WaitAsync(token);
        Verify();
        Console.WriteLine("Cancel during backoff, reopen and resume OK");
        foreach (int status in new[]{200,416,206})
        {
            download=Get(token);
            await Drop();
            if (status==200) await Reply(200,split,bytes);
            else if (status==416)
            {
                await Reply(416,split,Array.Empty<byte>());
                await Reply(200,null,bytes);
            }
            else
            {
                await Reply(206,split,Array.Empty<byte>(),"Content-Range: bytes 0-1/2\r\n");
                try { await download.WaitAsync(token); throw new Exception("Accepted wrong offset"); }
                catch (InvalidDataException) { continue; }
            }
            await download.WaitAsync(token);
            Verify();
        }
        Console.WriteLine("Ignored Range, rejected Range and wrong offset OK");
        foreach (int status in new[]{403,429,503})
        {
            retries=0;
            client.Retrying=n=>retries=n;
            download=Get(token);
            int expected=status==503?2:0;
            for(int i=0;i<=expected;i++)
                await Reply(status,null,Array.Empty<byte>(),status==429?"Retry-After: 120\r\n":"");
            try { await download.WaitAsync(token);throw new Exception("Accepted HTTP error"); }
            catch(HttpRequestException e) when ((int?)e.StatusCode==status && retries==expected) { }
        }
        Console.WriteLine("Access denied, Retry-After and retry cap OK");

        // Exercise Velopack's integrity gate with a same-length, wrong payload.
        // It must not become either a restart candidate or a resume prefix.
        (client,manager,offer)=await Open();
        download=manager.DownloadUpdatesAsync(offer,_=>{},token);
        bytes[^1]^=1;
        await Reply(200,null,bytes);
        try { await download.WaitAsync(token);throw new Exception("Installed corrupt payload"); }
        catch (Velopack.Exceptions.ChecksumFailedException) { }
        if (manager.UpdatePendingRestart!=null || Directory.EnumerateFiles(folder,"*.resume",SearchOption.AllDirectories).Any())
            throw new Exception("Corrupt package retained");
        Console.WriteLine("Checksum failure cannot be resumed or installed");
    }
}
