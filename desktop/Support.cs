using System.Diagnostics;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private string SupportRoot => check?workspace:profile;
    private string LogFolder => Path.Combine(SupportRoot,"Logs");
    private readonly object traceGate=new();
    private readonly Queue<string> recentEvents=new();

    // Never persist the request, response, prompt, paths, selection or account.
    // Only these low-frequency operations and unsuccessful requests are recorded.
    private void Record(string cmd,string result,long start)
    {
        bool error=result.StartsWith("{\"ok\":false",StringComparison.Ordinal);
        if (!error && cmd is not ("hello" or "open" or "opened" or "recentOpen" or "initial" or "recoveryOpen" or
            "liveOpen" or "liveFork" or "save" or "saveAs" or "videoStart" or "exportStart" or "agentStart")) return;
        if (cmd.Length is 0 or >32 || !cmd.All(char.IsAsciiLetter)) return;
        string line=$"{DateTimeOffset.UtcNow:O} {cmd} {(error?"error":"ok")} {(long)Stopwatch.GetElapsedTime(start).TotalMilliseconds}ms";
        recentEvents.Enqueue(line);
        if (recentEvents.Count>32) recentEvents.Dequeue();
        _=Task.Run(()=>
        {
            lock (traceGate)
            {
                try
                {
                    var dir=Directory.CreateDirectory(LogFolder);
                    if (dir.Attributes.HasFlag(FileAttributes.ReparsePoint)) return;
                    var log=new FileInfo(Path.Combine(dir.FullName,"studio.log"));
                    if (log.LinkTarget!=null) return;
                    if (log.Exists && log.Length>=128*1024)
                        File.Move(log.FullName,Path.Combine(dir.FullName,"previous.log"),true);
                    File.AppendAllText(log.FullName,line+Environment.NewLine);
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
            }
        });
    }

    // Preview files are content-keyed, disposable and written by the desktop
    // renderer. Never recurse or delete a project/sidecar, even in this folder.
    private (long bytes,int count,int skipped) Previews(bool clear)
    {
        var dir=new DirectoryInfo(Path.Combine(SupportRoot,"PreviewCache"));
        if (!dir.Exists || dir.Attributes.HasFlag(FileAttributes.ReparsePoint)) return default;
        long bytes=0;
        int count=0,skipped=0;
        var options=new EnumerationOptions {AttributesToSkip=FileAttributes.ReparsePoint,IgnoreInaccessible=true};
        foreach (var item in dir.EnumerateFiles("*.pmview",options))
        {
            if (item.Name.Length!=71 || !item.Name.EndsWith(".pmview",StringComparison.Ordinal) ||
                !item.Name[..64].All(char.IsAsciiHexDigit)) continue;
            try
            {
                if (clear) { item.Delete(); continue; }
                bytes+=item.Length;
                count++;
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { skipped++; }
        }
        return (bytes,count,skipped);
    }

    private async Task<string> SupportCommand(JsonElement body)
    {
        string action=body.Field("action");
        if (action=="logs")
        {
            Directory.CreateDirectory(LogFolder);
            return OpenLocation(LogFolder);
        }
        if (action is not ("info" or "clear")) return Wire.Failure("无法识别的工作区操作。");
        bool clear=action=="clear";
        var (bytes,count,skipped)=await Task.Run(()=>Previews(clear));
        if (clear)
        {
            await recentGate.WaitAsync();
            try { covers.Clear(); }
            finally { recentGate.Release(); }
        }
        return Wire.Success(new {
            version=Application.ProductVersion.Split('+')[0],os=Environment.OSVersion.Version.ToString(),
            webview=Web.Environment.BrowserVersionString,bytes,count,skipped,
            events=recentEvents.TakeLast(8).ToArray()
        });
    }
}
