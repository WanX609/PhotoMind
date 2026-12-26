using System.Text;
using System.Text.Json;
using PhotoMind;
using Velopack;
using Velopack.Locators;
using Velopack.Sources;

internal sealed class OfficialFeedChecks : HttpClientFileDownloader
{
    private string manifest="";
    private int requests;
    private string? package;

    private string Read(string url)
    {
        if (new Uri(url).GetLeftPart(UriPartial.Path)!=
            "https://github.com/WanX609/PhotoMind/releases/latest/download/releases.win.json")
            throw new Exception("Unexpected feed request: "+url);
        requests++;
        return manifest;
    }

    public override Task<byte[]> DownloadBytes(string url,IDictionary<string,string>? headers,double timeout)
        => Task.FromResult(Encoding.UTF8.GetBytes(Read(url)));
    public override Task<string> DownloadString(string url,IDictionary<string,string>? headers,double timeout)
        => Task.FromResult(Read(url));
    public override Task DownloadFile(string url,string path,Action<int> progress,
        IDictionary<string,string>? headers,double timeout,CancellationToken cancelToken=default)
    {
        package=url;
        return Task.CompletedTask;
    }

    internal static async Task Run(string folder,CancellationToken stop)
    {
        var client=new OfficialFeedChecks();
        var source=new OfficialUpdateSource(client);
        var manager=new UpdateManager(source,locator:new TestVelopackLocator("PhotoMind.Studio","1.0.0",folder));
        const string notice="PhotoMind:important\n更新提醒\nUpdate notice";
        string feed=JsonSerializer.Serialize(new { Assets=new[]{new {
            NotesMarkdown=notice,
            PackageId="PhotoMind.Studio",Type="Full",Version="2.0.0",Size=42,
            FileName="PhotoMind.Studio-2.0.0-full.nupkg",SHA256=new string('a',64)
        }}});
        client.manifest=feed;
        var offer=await manager.CheckForUpdatesAsync().WaitAsync(stop);
        if (offer==null || client.requests!=1) throw new Exception("Expected one stable index request");
        if (offer.TargetFullRelease.NotesMarkdown!=notice) throw new Exception("Update notice lost in feed");
        await source.DownloadReleaseEntry(Velopack.Logging.NullVelopackLogger.Instance,
            offer.TargetFullRelease,Path.Combine(folder,"unused"),_=>{},stop);
        if (client.package!="https://github.com/WanX609/PhotoMind/releases/download/v2.0.0/PhotoMind.Studio-2.0.0-full.nupkg")
            throw new Exception("Download did not pin the offer: "+client.package);
        foreach (string bad in new[]{"""{"Assets":[]}""",feed.Replace("PhotoMind.Studio","Other"),
            feed.Replace("2.0.0","2.0.0-beta"),feed.Replace("full.nupkg","other.nupkg"),
            feed.Replace(new string('a',64),new string('z',64))})
        {
            client.manifest=bad;
            try { await manager.CheckForUpdatesAsync().WaitAsync(stop); throw new Exception("Accepted "+bad); }
            catch (InvalidDataException) { }
        }
        client.manifest=feed.Replace("2.0.0","1.0.0");
        if (await manager.CheckForUpdatesAsync().WaitAsync(stop)!=null) throw new Exception("False offer");
        Console.WriteLine("Single index, pinned download, invalid feeds and retry OK");
    }
}
