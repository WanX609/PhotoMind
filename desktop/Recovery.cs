using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private string RecoveryRoot => Path.Combine(check ? workspace : profile,"Recovery");
    private sealed record Rescue(string id, string title, string path, long time, bool agent);
    private readonly Dictionary<string,Rescue> rescueIndex = [];
    private readonly Dictionary<int,Rescue> stagedRescues=[];

    // Snapshot previous launches only. A running session's own checkpoints
    // must never become visible as a second editable document.
    private void FindRecovery()
    {
        void Inspect(string folder, bool agent)
        {
            if (!Directory.Exists(folder)) return;
            CheckFolder(folder);
            foreach (var file in new DirectoryInfo(folder).EnumerateFiles(agent?"canvas-*.*":"*.photomind"))
            {
                if (!IsProject(file.Name) || file.LinkTarget!=null || file.Length==0) continue;
                string stem=Path.GetFileNameWithoutExtension(file.Name);
                if (agent && !stem.StartsWith("canvas-",StringComparison.OrdinalIgnoreCase)) continue;
                string id=agent ? stem[7..] : stem;
                if (!Guid.TryParseExact(id,"N",out _)) continue;
                string title=agent ? UiText.T("Agent 工作副本") : UiText.T("未命名工程");
                try
                {
                    var meta=new FileInfo(Path.ChangeExtension(file.FullName,".json"));
                    if (!agent && meta.Exists && meta.Length<4096 && meta.LinkTarget==null)
                    {
                        using var info=JsonDocument.Parse(File.ReadAllBytes(meta.FullName));
                        if (info.RootElement.ValueKind==JsonValueKind.Object &&
                            info.RootElement.Field("title") is { Length: > 0 } name) title=name;
                    }
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { }
                rescueIndex[id]=new(id,title,file.FullName,new DateTimeOffset(file.LastWriteTimeUtc).ToUnixTimeMilliseconds(),agent);
            }
        }
        try
        {
            Inspect(RecoveryRoot,false);
            string home=Path.Combine(workspace,"Agent");
            if (!Directory.Exists(home)) return;
            CheckFolder(home);
            foreach (var dir in new DirectoryInfo(home).EnumerateDirectories())
                if (dir.Name.Length==24 && dir.Name.All(Uri.IsHexDigit) && dir.LinkTarget==null)
                    Inspect(dir.FullName,true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private async Task<string> RecoveryCommand(string cmd, int doc, JsonElement body)
    {
        if (cmd=="recoveryList")
            return Wire.Success(rescueIndex.Values.OrderByDescending(r=>r.time).ToArray());
        if (!rescueIndex.TryGetValue(body.Field("id"),out var row))
            return Wire.Failure(UiText.T("该恢复记录已处理。"));
        var source=new FileInfo(row.path);
        if (!source.Exists || source.LinkTarget!=null ||
            new DateTimeOffset(source.LastWriteTimeUtc).ToUnixTimeMilliseconds()!=row.time)
            return Wire.Failure(UiText.T("恢复文件已移动或更新。请重新检查文件。"));
        CheckFolder(source.DirectoryName!);
        if (row.agent) CheckFolder(Path.GetDirectoryName(source.DirectoryName!)!);
        if (cmd=="recoveryReady")
        {
            if (!stagedRescues.TryGetValue(doc,out var staged) || staged!=row)
                return Wire.Failure(UiText.T("恢复记录已变更。"));
            string accepted=await engine.Request("recoveryReady",doc,body);
            if (accepted.StartsWith("{\"ok\":true,",StringComparison.Ordinal))
            {
                stagedRescues.Remove(doc);
                rescueIndex.Remove(row.id);
                if (row.agent) rescuedAgents[doc]=row;
            }
            return accepted;
        }
        if (stagedRescues.ContainsValue(row)) return Wire.Failure(UiText.T("正在打开该恢复副本。"));
        if (cmd=="recoveryFolder") return OpenLocation(source.DirectoryName!);
        if (cmd=="recoveryRemove")
        {
            if (row.agent) RemoveDraft(row.path);
            else
            {
                File.Delete(row.path);
                File.Delete(Path.ChangeExtension(row.path,".json"));
            }
            if (File.Exists(row.path)) return Wire.Failure(UiText.T("未能移除恢复副本。"));
            rescueIndex.Remove(row.id);
            return Wire.Success(true);
        }
        string mode=row.agent?"recoverAgent":"recover";
        string response=Flag(body,"backgroundOpen")?await BeginOpen(doc,row.path,mode,row.title):
            await engine.Request(mode,doc,JsonSerializer.SerializeToElement(new { title=row.title,stage=true }),row.path);
        if (response.StartsWith("{\"ok\":true,",StringComparison.Ordinal))
        {
            stagedRescues[doc]=row;
        }
        return response;
    }

    private readonly Dictionary<int,Rescue> rescuedAgents=[];

    private void CompleteRescue(int doc)
    {
        if (!rescuedAgents.Remove(doc,out var row)) return;
        var file=new FileInfo(row.path);
        if (file.Exists && new DateTimeOffset(file.LastWriteTimeUtc).ToUnixTimeMilliseconds()==row.time)
            RemoveDraft(row.path);
    }
}
