using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Threading.Channels;

namespace PhotoMind;

// One user-initiated turn on the installed Codex client. Its event stream stays
// off the native drawing queue. Only bounded status and public messages reach UI.
internal sealed class CodexRun : IDisposable
{
    private readonly Process child;
    private readonly Channel<string> outgoing = Channel.CreateUnbounded<string>();
    private readonly CancellationTokenSource deadline = new();
    private readonly object gate = new();
    private readonly string folder, threadFile, model;
    private string thread, turn="", phase=UiText.T("正在连接"), message="", error="", pending="", rejected="";
    private bool stopping, completed, ended, failed, disposed;
    private int steerId=10;
    public bool Ended { get { lock(gate) return ended; } }
    public object State()
    {
        lock(gate) return new {
            phase, ended, failed, stopping, message, error, rejected,
            steer = turn!="" && !ended && !completed && !stopping && pending=="", sending=pending!=""
        };
    }

    public CodexRun(ProcessStartInfo start, string threadFile, string previous, string text, string preview, string model)
    {
        folder=start.WorkingDirectory;
        this.threadFile=threadFile;
        this.model=model;
        thread=previous;
        start.ArgumentList.Add("app-server");
        start.ArgumentList.Add("--stdio");
        start.UseShellExecute=false;
        start.CreateNoWindow=true;
        start.RedirectStandardInput=start.RedirectStandardOutput=start.RedirectStandardError=true;
        start.StandardInputEncoding=start.StandardOutputEncoding=start.StandardErrorEncoding=new UTF8Encoding(false);
        child=Process.Start(start) ?? throw new IOException(UiText.T("无法启动本机 Codex"));
        _=Task.Run(()=>Listen(text,preview));
    }

    private static object[] Input(string text,string preview="") => preview==""
        ? [new {type="text",text}]
        : [new {type="text",text},new {type="image",url=preview}];
    private void Call(int id,string method,object args) =>
        outgoing.Writer.TryWrite(Wire.Json(new {id,method,@params=args}));

    public void Steer(string text)
    {
        lock(gate)
        {
            if (turn=="" || stopping || completed || ended || pending!="")
                throw new InvalidOperationException(UiText.T("本轮还不能接收补充要求。指令已保留。"));
            pending=text;
            rejected="";
            Call(++steerId,"turn/steer",new {threadId=thread,expectedTurnId=turn,input=Input(text)});
        }
    }

    public void Interrupt()
    {
        lock(gate)
        {
            if (ended || completed || stopping) return;
            stopping=true;
            phase=UiText.T("正在停止");
            if (turn=="") deadline.Cancel();
            else
            {
                Call(4,"turn/interrupt",new {threadId=thread,turnId=turn});
                deadline.CancelAfter(TimeSpan.FromSeconds(8));
            }
        }
    }

    private static string Brief(string value) => value.Length<=2048?value:value[..2048]+"…";
    private void Handle(JsonElement obj,string text,string preview)
    {
        var method=obj.Field("method");
        bool response=obj.TryGetProperty("id",out var id);
        if (response && method!="")
        {
            // No automatic answers to approvals, tool requests or interactive login.
            outgoing.Writer.TryWrite(Wire.Json(new {id,error=new {code=-32601,message="Unsupported request"}}));
            return;
        }
        if (response)
        {
            int request=id.GetInt32();
            if (obj.TryGetProperty("error",out _))
            {
                if (request==steerId) { rejected=pending;pending="";return; }
                if (request==4 && stopping) { deadline.Cancel();return; }
                throw new InvalidDataException(request switch {
                    2 when thread!="" => UiText.T("无法恢复上次会话。可以在当前工程上开启新会话。"),
                    2 => UiText.T("Codex 无法打开工作目录，请检查本机配置。"),
                    _ => UiText.T("Codex 未能接受任务，请检查登录状态和客户端版本。")
                });
            }
            var result=obj.GetProperty("result");
            if (request==1)
            {
                outgoing.Writer.TryWrite(Wire.Json(new {method="initialized",@params=new {}}));
                var opts=new Dictionary<string,object> {
                    ["cwd"]=folder, ["approvalPolicy"]="never", ["sandbox"]="workspace-write",
                    ["config"]=new {web_search="disabled", mcp_servers=new {}}
                };
                if (model!="") opts["model"]=model;
                if (thread!="") { opts["threadId"]=thread;opts["excludeTurns"]=true; }
                Call(2,thread==""?"thread/start":"thread/resume",opts);
            }
            else if (request==2)
            {
                var sandbox=result.GetProperty("sandbox");
                if (!SameFolder(result.Field("cwd")) || sandbox.Field("type")!="workspaceWrite" ||
                    result.Field("approvalPolicy")!="never" ||
                    (sandbox.TryGetProperty("networkAccess",out var network) && network.GetBoolean()) ||
                    (sandbox.TryGetProperty("writableRoots",out var extra) &&
                     extra.EnumerateArray().Any(path=>!SameFolder(path.GetString()??""))))
                    throw new InvalidDataException(UiText.T("Codex 返回了更宽的工作权限。未发送指令，可改用手动交接。"));
                string active=result.GetProperty("thread").Field("id");
                if (!Guid.TryParse(active,out _) || thread!="" && active!=thread)
                    throw new InvalidDataException(UiText.T("未能确认当前 Codex 会话。"));
                thread=active;
                if (!stopping)
                {
                    phase=UiText.T("正在发送");
                    Call(3,"turn/start",new {threadId=thread,input=Input(text,preview)});
                }
            }
            else if (request==3)
            {
                turn=result.GetProperty("turn").Field("id");
                if (turn=="") throw new InvalidDataException(UiText.T("没有收到 Codex 任务编号。"));
                phase=UiText.T("正在构思");
                deadline.CancelAfter(Timeout.Infinite);
                File.WriteAllText(threadFile+".tmp",thread);
                File.Move(threadFile+".tmp",threadFile,true);
            }
            else if (request==steerId) pending="";
            return;
        }
        if (turn=="" || !obj.TryGetProperty("params",out var args) || args.ValueKind!=JsonValueKind.Object ||
            args.Field("threadId")!=thread) return;
        if (method=="turn/completed" && args.GetProperty("turn") is var done && done.Field("id")==turn)
        {
            switch (done.Field("status"))
            {
                case "completed": break;
                case "interrupted": stopping=true;break;
                default:
                    failed=true;
                    error=UiText.T("Codex 未完成本轮，请检查本机登录、模型权限或网络。");
                    break;
            }
            completed=true;
        }
        else if (!stopping && args.Field("turnId")==turn && method is "item/started" or "item/completed")
        {
            var item=args.GetProperty("item");
            string kind=item.Field("type");
            if (method=="item/started")
                phase=kind switch {
                    "commandExecution" or "fileChange" => UiText.T("正在操作工程"),
                    "imageView" => UiText.T("正在观察"),
                    _ => UiText.T("正在构思")
                };
            else if (kind=="agentMessage" && item.Field("text") is { Length: > 0 } reply)
                message=Brief(reply);
        }
    }

    private bool SameFolder(string value) => Path.IsPathFullyQualified(value) &&
        Path.TrimEndingDirectorySeparator(Path.GetFullPath(value)).Equals(
            Path.TrimEndingDirectorySeparator(folder),StringComparison.OrdinalIgnoreCase);

    private async Task Write()
    {
        try
        {
            await foreach (string packet in outgoing.Reader.ReadAllAsync(deadline.Token))
                await child.StandardInput.WriteLineAsync(packet.AsMemory(),deadline.Token);
        }
        catch (Exception) { if (!disposed) deadline.Cancel(); }
    }

    private async Task Listen(string text,string preview)
    {
        var stderr=child.StandardError.BaseStream.CopyToAsync(Stream.Null);
        deadline.CancelAfter(TimeSpan.FromSeconds(90));
        var writing=Write();
        try
        {
            Call(1,"initialize",new {clientInfo=new {name="photomind",title="PhotoMind",version="1.0"}});
            while (!completed)
            {
                var line=await child.StandardOutput.ReadLineAsync(deadline.Token);
                if (line==null) throw new EndOfStreamException();
                using var doc=JsonDocument.Parse(line);
                lock(gate)
                {
                    Handle(doc.RootElement,text,preview);
                    if (turn!="") preview=text="";
                }
            }
        }
        catch (Exception ex)
        {
            lock(gate)
            {
                if (!stopping)
                {
                    failed=true;
                    error=ex is InvalidDataException?ex.Message:
                        UiText.T("未能保持 Codex 连接。请确认本机 Codex 已登录且支持应用连接。");
                }
            }
        }
        finally
        {
            lock(gate)
            {
                if (pending!="") rejected=pending;
                pending="";
            }
            outgoing.Writer.TryComplete();
            try
            {
                await writing.WaitAsync(TimeSpan.FromSeconds(1));
                child.StandardInput.Close();
                await child.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(3));
            }
            catch (Exception) { Terminate(); }
            try { await stderr.WaitAsync(TimeSpan.FromSeconds(1)); } catch (Exception) { }
            lock(gate)
            {
                phase=failed?UiText.T("任务中断"):stopping?UiText.T("已停止"):UiText.T("本轮结束");
                ended=true;
                child.Dispose();
                deadline.Dispose();
            }
        }
    }

    private void Terminate()
    {
        try { if (!child.HasExited) child.Kill(entireProcessTree:true); } catch (Exception) { }
    }

    public void Dispose()
    {
        lock(gate)
        {
            if (disposed) return;
            disposed=true;
            if (!ended) { stopping=true;deadline.Cancel();Terminate(); }
        }
    }
}
