using System.Diagnostics;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private sealed record Receipt(string id,string project,string output,string format,long time,string revision);
    private sealed record PendingOutput(int doc,string project,string output,string format,string revision);
    private readonly Dictionary<int,List<Receipt>> transientOutputs=[];
    private readonly List<Receipt> outputs=[];
    private PendingOutput? pendingImage,pendingMovie;
    private string OutputLog => Path.Combine(check?workspace:profile,"exports.json");
    private bool outputsLoaded;

    private void LoadOutputs()
    {
        if (outputsLoaded) return;
        outputsLoaded=true;
        try
        {
            var rows=JsonSerializer.Deserialize<List<Receipt>>(File.ReadAllBytes(OutputLog));
            if (rows!=null)
                outputs.AddRange(rows.Where(r=>r!=null && !string.IsNullOrEmpty(r.output) &&
                    Path.IsPathFullyQualified(r.output) && Guid.TryParseExact(r.id,"N",out _)
                    && Formats.Contains(Path.GetExtension(r.output).TrimStart('.').ToLowerInvariant())));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or ArgumentException) { }
    }

    private void WriteOutputs()
    {
        // A history write failure must never turn a completed export into a failed job.
        try { WriteSettings(OutputLog,outputs); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private void MoveOutputs(string oldName,string newName)
    {
        LoadOutputs();
        bool changed=false;
        for (int i=0;i<outputs.Count;i++)
            if (string.Equals(outputs[i].project,oldName,StringComparison.OrdinalIgnoreCase))
            {
                outputs[i]=outputs[i] with { project=newName };
                changed=true;
            }
        if (changed) WriteOutputs();
    }

    private void AssociateOutputs(int doc,string path)
    {
        if (!transientOutputs.Remove(doc,out var rows)) return;
        LoadOutputs();
        outputs.InsertRange(0,rows.Select(r=>r with { project=path }));
        WriteOutputs();
    }

    private string ReceiptCommand(int doc,JsonElement body)
    {
        LoadOutputs();
        string action=body.Field("action");
        string project=paths.GetValueOrDefault(doc)??"";
        var entries=transientOutputs.GetValueOrDefault(doc)??[];
        if (action=="list")
            return Wire.Success(entries.Concat(outputs.Where(r=>project.Length>0 &&
                project.Equals(r.project,StringComparison.OrdinalIgnoreCase))).OrderByDescending(r=>r.time).ToArray());
        var entry=entries.Concat(outputs).FirstOrDefault(r=>r.id==body.Field("id"));
        if (entry==null) return Wire.Failure(UiText.T("未找到导出记录。"));
        string file=entry.output;
        if (action=="copy") { if (!check) Clipboard.SetText(file); return Wire.Success(file); }
        if (action=="folder" && Directory.Exists(Path.GetDirectoryName(file)))
            return OpenLocation(Path.GetDirectoryName(file)!);
        if (!File.Exists(file)) return Wire.Failure(UiText.T("导出文件已移动或删除。")+"\n"+file);
        if (action=="open" && Formats.Contains(Path.GetExtension(file).TrimStart('.').ToLowerInvariant()))
        {
            if (!check)
            {
                using var child=Process.Start(new ProcessStartInfo(file) {UseShellExecute=true,Verb="open"});
            }
            return Wire.Success(file);
        }
        return Wire.Failure(UiText.T("不支持该导出操作。"));
    }

    private static bool Flag(JsonElement data,string key) =>
        data.TryGetProperty(key,out var flag) && flag.ValueKind==JsonValueKind.True;

    private Receipt RecordOutput(PendingOutput job)
    {
        LoadOutputs();
        var entry=new Receipt(Guid.NewGuid().ToString("N"),job.project,job.output,job.format,
            DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),job.revision);
        if (job.format=="bundle") deliveries[job.doc]=job.output;
        if (job.format=="mp4") videoFile=job.output;
        if (job.project.Length>0)
        {
            outputs.Insert(0,entry);
            WriteOutputs();
        }
        else
        {
            if (!transientOutputs.TryGetValue(job.doc,out var entries))
                transientOutputs[job.doc]=entries=[];
            entries.Insert(0,entry);
        }
        return entry;
    }

    private async Task<string> ExportCommand(string cmd,int doc,JsonElement body)
    {
        bool movie=cmd.StartsWith("video",StringComparison.Ordinal);
        if (cmd is "videoStatus" or "videoCancel" or "exportStatus" or "exportCancel")
        {
            var record=movie?pendingMovie:pendingImage;
            bool OwnsJob() => record!=null && record.doc==doc &&
                ReferenceEquals(record,movie?pendingMovie:pendingImage);
            bool running=false;
            try
            {
                var result=await engine.Request(cmd,doc,body);
                if (record==null || !OwnsJob()) return result;
                using var data=JsonDocument.Parse(result);
                if (!data.RootElement.TryGetProperty("data",out var reply) ||
                    reply.ValueKind!=JsonValueKind.Object) return result;
                running=reply.Field("status")=="running";
                if (reply.Field("status")!="done") return result;
                var meta=reply.EnumerateObject().ToDictionary(p=>p.Name,p=>(object)p.Value);
                meta["receipt"]=RecordOutput(record with {revision=reply.Field("revision") is { Length: >0 } rev?rev:record.revision});
                return Wire.Success(meta);
            }
            finally
            {
                // An engine error ends the poll loop too. Never strand its slot
                // or let a late response release a newer job for the same tab.
                if (!running && OwnsJob())
                {
                    if (movie) pendingMovie=null; else pendingImage=null;
                }
            }
        }
        bool bundle=cmd=="deliver";
        string fmt=bundle?"bundle":body.Field("format");
        if (!bundle&&!Formats.Contains(fmt)) return Wire.Failure(UiText.T("请选择有效的导出格式。"));
        movie=fmt=="mp4";
        if ((movie?pendingMovie:pendingImage)!=null) return Wire.Failure(UiText.T("请等待上一次导出完成。"));
        bool quick=Flag(body,"quick");
        bool asyncJob=Flag(body,"asyncJob")&&!movie;
        string project=paths.GetValueOrDefault(doc)??"";
        string name=SafeName(body.Field("name"));
        string? dest;
        if (cmd=="batchItem")
        {
            if (!listedProjects.TryGetValue(body.Field("path"),out var item) || item.missing || movie || bundle)
                return Wire.Failure(UiText.T("找不到工程，或不支持批量导出此格式。"));
            project=item.path;
            CheckSource(project);
            name=Path.GetFileNameWithoutExtension(project);
            var parent=locations.exports==null?Path.Combine(Path.GetDirectoryName(project)!,"导出"):EnsureFolder(0,true);
            if (locationError) throw new IOException(UiText.T("请先检查保存位置。"));
            if (Directory.CreateDirectory(parent).Attributes.HasFlag(FileAttributes.ReparsePoint))
                throw new IOException(UiText.T("导出文件夹不能是链接。"));
            dest=Path.Combine(parent,FreeName(parent,name,"."+fmt)+"."+fmt);
            asyncJob=true;
            body=JsonSerializer.SerializeToElement(new {source=project,format=fmt,quick=true});
        }
        else if (bundle || quick)
        {
            string parent=quick?EnsureFolder(doc,true):DialogFolder(doc,true);
            if (bundle&&!quick&&!check)
            {
                using var dialog=new FolderBrowserDialog {
                    Description=UiText.T("选择交付位置，PhotoMind 将在此新建文件夹"), UseDescriptionForTitle=true,
                    InitialDirectory=parent
                };
                if (dialog.ShowDialog(this)!=DialogResult.OK) return Wire.Success(null!);
                parent=dialog.SelectedPath;
            }
            string suffix=bundle?"":"."+fmt;
            dest=Path.Combine(parent,FreeName(parent,name,suffix)+suffix);
        }
        else dest=PickSave(name,fmt,doc);
        if (dest==null) return Wire.Success(null!);
        string output=bundle?Path.Combine(dest,Path.GetFileName(dest)+".psd"):dest;
        var pending=new PendingOutput(doc,project,output,fmt,body.Field("base"));
        string request=cmd=="batchItem"?"exportFile":asyncJob?"exportStart":cmd;
        string response=await engine.Request(request,doc,body,dest);
        if (response.StartsWith("{\"ok\":true,",StringComparison.Ordinal))
        {
            if (movie) pendingMovie=pending;
            else if (asyncJob) pendingImage=pending;
            else RecordOutput(pending);
        }
        return response;
    }
}
