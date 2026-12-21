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
        RecordDiagnostic($"{cmd} {(error?"error":"ok")} {(long)Stopwatch.GetElapsedTime(start).TotalMilliseconds}ms");
    }

    private void RecordDiagnostic(string summary)
    {
        string line=$"{DateTimeOffset.UtcNow:O} {summary}";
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

    // Only the two hashed cache formats belong to the app. Don't traverse
    // junctions or treat unrelated files, projects or sidecars as disposable.
    private string PreviewDirectory => Path.Combine(SupportRoot,"PreviewCache");
    private IEnumerable<FileInfo> PreviewFiles(string extension)
    {
        var dir=new DirectoryInfo(PreviewDirectory);
        if (!dir.Exists || dir.Attributes.HasFlag(FileAttributes.ReparsePoint)) yield break;
        var options=new EnumerationOptions {AttributesToSkip=FileAttributes.ReparsePoint,IgnoreInaccessible=true};
        foreach (var item in dir.EnumerateFiles("*"+extension,options))
            if (item.Name.Length==64+extension.Length && item.Name.EndsWith(extension,StringComparison.Ordinal) &&
                item.Name[..64].All(char.IsAsciiHexDigit)) yield return item;
    }

    private (long bytes,int count,int skipped) Previews(bool clear)
    {
        long bytes=0;
        int count=0,skipped=0;
        foreach (var item in PreviewFiles(".pmview").Concat(PreviewFiles(".pmcover")))
        {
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
        if (action=="windowTiming")
        {
            // Only numeric durations from the current page. The UI reports
            // slow switches on its next frame, independently of native timing.
            int ack=body.GetProperty("ackMs").GetInt32();
            int resized=body.GetProperty("resizedMs").GetInt32();
            int frame=body.GetProperty("frameMs").GetInt32();
            if (frame is >=100 and <=60000 && ack>=0 && ack<=frame && resized>=0 && resized<=frame)
                RecordDiagnostic($"window.view ack={ack} resize={resized} frame={frame} ms");
            return Wire.Success(true);
        }
        if (action=="logs")
        {
            Directory.CreateDirectory(LogFolder);
            return OpenLocation(LogFolder);
        }
        if (action is not ("info" or "clear")) return Wire.Failure(UiText.T("无法识别的工作区操作。"));
        bool clear=action=="clear";
        if (clear) await coverGate.WaitAsync();
        (long bytes,int count,int skipped) stats;
        try { stats=await Task.Run(()=>Previews(clear)); }
        finally { if (clear) coverGate.Release(); }
        var (bytes,count,skipped)=stats;
        return Wire.Success(new {
            version=Application.ProductVersion.Split('+')[0],os=Environment.OSVersion.Version.ToString(),
            webview=Web.Environment.BrowserVersionString,bytes,count,skipped,
            events=recentEvents.TakeLast(8).ToArray()
        });
    }
}
