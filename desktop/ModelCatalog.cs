using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private sealed record ModelChoice(string id,string label);
    private readonly CancellationTokenSource modelLifetime = new();
    private bool listingModels;

    private static bool ValidId(string id) => id.Length is >0 and <=128 &&
        char.IsAsciiLetterOrDigit(id[0]) && id.All(ch=>char.IsAsciiLetterOrDigit(ch) || "-._:/+".Contains(ch));

    private static string RequestedModel(JsonElement body)
    {
        string model=body.Field("model");
        if (model!="" && !ValidId(model)) throw new ArgumentException("模型 ID 格式不正确。");
        return model;
    }

    // Explicit refresh only. Neither project files nor prompt text are sent to model discovery.
    private async Task<string> ListModels(JsonElement body)
    {
        string name=body.Field("client");
        if (name is not ("codex" or "agy") || !clients.TryGetValue(name,out var exe))
            return Wire.Failure("未找到本机客户端。");
        if (listingModels) return Wire.Failure("正在读取模型列表，请稍候。");
        if (check) return Wire.Success(new[]{new ModelChoice("gpt-5.4-mini","Fixture Mini")});
        listingModels=true;
        try
        {
            using var deadline=CancellationTokenSource.CreateLinkedTokenSource(modelLifetime.Token);
            deadline.CancelAfter(TimeSpan.FromSeconds(20));
            var ct=deadline.Token;
            var start=new ProcessStartInfo(exe) {
                WorkingDirectory=profile, UseShellExecute=false, CreateNoWindow=true,
                RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true,
                StandardInputEncoding=new UTF8Encoding(false), StandardOutputEncoding=Encoding.UTF8
            };
            if (name=="codex") { start.ArgumentList.Add("app-server");start.ArgumentList.Add("--stdio"); }
            else start.ArgumentList.Add("models");
            using var process=Process.Start(start) ?? throw new IOException();
            _=process.StandardError.BaseStream.CopyToAsync(Stream.Null,ct);
            var entries=new List<ModelChoice>();
            void Add(string id,string label)
            {
                if (ValidId(id) && entries.Count<128 && !entries.Any(m=>m.id==id))
                    entries.Add(new(id,label.Length is >0 and <=96 && !label.Any(char.IsControl)?label:id));
            }
            try
            {
                if (name=="codex")
                {
                    var input=process.StandardInput;
                    input.AutoFlush=true;
                    input.WriteLine(Wire.Json(new {id=1,method="initialize",@params=new {clientInfo=new {name="photomind",version="1.0"}}}));
                    async Task<JsonElement> Response(int id)
                    {
                        while (await process.StandardOutput.ReadLineAsync(ct) is {} line)
                        {
                            using var doc=JsonDocument.Parse(line);
                            var obj=doc.RootElement;
                            if (obj.TryGetProperty("id",out var tag) && tag.ValueKind==JsonValueKind.Number &&
                                tag.TryGetInt32(out int n) && n==id && !obj.TryGetProperty("method",out _))
                                return obj.GetProperty("result").Clone();
                        }
                        throw new EndOfStreamException();
                    }
                    await Response(1);
                    input.WriteLine("""{"method":"initialized","params":{}}""");
                    string? cursor=null;
                    for(int id=2;id<=5;id++)
                    {
                        input.WriteLine(Wire.Json(new {id,method="model/list",@params=new {limit=50,includeHidden=false,cursor}}));
                        var result=await Response(id);
                        foreach(var model in result.GetProperty("data").EnumerateArray())
                        {
                            if(model.TryGetProperty("hidden",out var hidden) && hidden.ValueKind==JsonValueKind.True)continue;
                            Add(model.Field("model") is {Length:>0} slug?slug:model.Field("id"),model.Field("displayName"));
                        }
                        cursor=result.Field("nextCursor");
                        if (string.IsNullOrEmpty(cursor))break;
                    }
                    input.Close();
                    await Task.WhenAny(process.WaitForExitAsync(ct),Task.Delay(500,ct));
                }
                else
                {
                    process.StandardInput.Close();
                    while(await process.StandardOutput.ReadLineAsync(ct) is {} line)
                    {
                        var fields=line.Split('\t',2);
                        if (fields.Length==2)Add(fields[0],fields[1]);
                    }
                    await process.WaitForExitAsync(ct);
                    if (process.ExitCode!=0)throw new IOException();
                }
            }
            finally
            {
                if (!process.HasExited)
                {
                    try { process.Kill(true); } catch(InvalidOperationException) { }
                }
            }
            return entries.Count==0 ? Wire.Failure("客户端未返回模型。可使用默认模型或填写 ID。") : Wire.Success(entries);
        }
        catch(OperationCanceledException) {return Wire.Failure("查询超时，请检查客户端是否已登录。");}
        catch(Exception) {return Wire.Failure("无法读取模型，请检查客户端版本和登录状态。");}
        finally {listingModels=false;}
    }
}
