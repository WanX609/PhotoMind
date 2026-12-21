// Exercise the packaged Velopack client without installing an update or going online.
using System.Net;
using System.Net.Sockets;
using System.Text;
using PhotoMind;
using Velopack;
using Velopack.Locators;
using Velopack.Sources;

var work=Directory.CreateTempSubdirectory("photomind-feed-");
try
{
    using var listener=new TcpListener(IPAddress.Loopback,0);
    listener.Start();
    string url=$"http://{listener.LocalEndpoint}/";
    string path=Path.Combine(work.FullName,"package.partial");
    var interval=TimeSpan.FromSeconds(1);
    var web=new UpdateDownloader(interval,interval);
    var manager=new UpdateManager(new SimpleWebSource(url,web),
        locator:new TestVelopackLocator("PhotoMind.Studio","1.0.0",work.FullName));
    using var limit=new CancellationTokenSource(TimeSpan.FromSeconds(25));
    var stop=limit.Token;

    async Task<TcpClient> Respond(string headers,string body="")
    {
        var client=await listener.AcceptTcpClientAsync(stop);
        var stream=client.GetStream();
        using var reader=new StreamReader(stream,leaveOpen:true);
        while (await reader.ReadLineAsync(stop) is { Length:>0 }) { }
        string reply=$"HTTP/1.1 200 OK\r\nConnection: close\r\n{headers}\r\n\r\n{body}";
        await stream.WriteAsync(Encoding.ASCII.GetBytes(reply),stop);
        return client;
    }

    async Task Interrupted(bool feed,bool cancel)
    {
        using var user=CancellationTokenSource.CreateLinkedTokenSource(stop);
        Task operation=feed ? web.CheckAsync(manager,user.Token)
            : web.DownloadFile(url,path,_=>{},null,30,user.Token);
        using var client=await Respond("Content-Length: 100","a");
        if (cancel) user.Cancel();
        try { await operation.WaitAsync(stop); throw new Exception("Truncated body accepted"); }
        catch (OperationCanceledException) when (cancel && !stop.IsCancellationRequested) { }
        catch (TimeoutException) when (!cancel) { }
        if (!feed) File.Delete(path); // Windows detects an unreleased, exclusive handle.
        Console.WriteLine($"{(feed?"Feed":"Download")} {(cancel?"cancel":"timeout")} OK");
    }

    foreach (bool feed in new[]{true,false})
        foreach (bool cancel in new[]{true,false}) await Interrupted(feed,cancel);

    var check=web.CheckAsync(manager,stop);
    using (await Respond("Content-Length: 13","{\"Assets\":[]}"))
        if (await check.WaitAsync(stop)!=null) throw new Exception("Unexpected release");
    Console.WriteLine("Check after cancellation and timeout OK");

    // A GitHub check reads the release list, then each release index. The
    // deadline must not start over when the next response begins.
    var git=new UpdateManager(new LocalGitHub(url,web),
        locator:new TestVelopackLocator("PhotoMind.Studio","1.0.0",work.FullName));
    string releases=System.Text.Json.JsonSerializer.Serialize(new[]{
        new { assets=new[]{new { name="releases.win.json",browser_download_url=url+"index" }} }
    });
    var lookup=web.CheckAsync(git,stop);
    await Task.Delay(500,stop);
    using (await Respond($"Content-Length: {releases.Length}",releases)) { }
    using (await Respond("Content-Length: 13","{"))
    {
        await Task.Delay(750,stop);
        if (!lookup.IsCompleted) throw new Exception("Index reset the check deadline");
        try { await lookup; throw new Exception("Incomplete GitHub index accepted"); }
        catch (TimeoutException) { }
    }
    Console.WriteLine("Release list and manifest share one deadline OK");

    foreach (bool chunked in new[]{false,true})
    {
        var get=web.DownloadFile(url,path,_=>{},null,30,stop);
        using var client=await Respond(chunked?"Transfer-Encoding: chunked":"Content-Length: 8");
        foreach (var c in "12345678")
        {
            await Task.Delay(200,stop);
            var bytes=Encoding.ASCII.GetBytes(chunked?$"1\r\n{c}\r\n":c.ToString());
            await client.GetStream().WriteAsync(bytes,stop);
        }
        if (chunked) await client.GetStream().WriteAsync("0\r\n\r\n"u8.ToArray(),stop);
        await get.WaitAsync(stop);
        if (File.ReadAllText(path)!="12345678") throw new Exception("Transfer corrupted");
        Console.WriteLine($"Slow {(chunked?"chunked":"known-length")} transfer OK");
    }
}
finally { work.Delete(recursive:true); }

sealed class LocalGitHub(string url,IFileDownloader web):GithubSource(url+"owner/product",null,false,web)
{
    protected override Uri GetApiBaseUrl(Uri repoUrl)=>new(repoUrl,"/");
}
