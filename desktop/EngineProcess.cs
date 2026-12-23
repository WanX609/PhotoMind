using System.Buffers;
using System.Buffers.Binary;
using System.Diagnostics;
using Microsoft.Web.WebView2.Core;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;

namespace PhotoMind;

internal static class Wire
{
    // Messages are transferred through PostWebMessageAsJson, never into executable JS.
    internal static readonly JsonSerializerOptions Options = new()
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping
    };
    internal static string Json<T>(T value) => JsonSerializer.Serialize(value, Options);
    internal static string Success(object data) => Json(new { ok = true, data });
    internal static string Failure(string error) => Json(new { ok = false, error });
    // Both local writers put the boolean status first in compact JSON.
    // Check the fixed envelope without decoding a potentially large payload.
    internal static bool Succeeded(string reply)=>reply.StartsWith("{\"ok\":true,",StringComparison.Ordinal);
    internal static string Field(this JsonElement value, string field)
        => value.TryGetProperty(field, out var part) && part.ValueKind == JsonValueKind.String
            ? part.GetString()! : "";
}

internal sealed class EngineProcess(string workspace, string recovery, Func<ulong,CoreWebView2SharedBuffer> allocate) : IDisposable
{
    private Process? child;
    private CoreWebView2SharedBuffer? pixels;
    private readonly HashSet<int> active = [];
    public bool Idle => active.Count == 0;
    public CoreWebView2SharedBuffer? TakePixels() => Interlocked.Exchange(ref pixels,null);
    private string lastError = "";
    public static readonly string Python = Path.Combine(AppContext.BaseDirectory, "runtime", "python.exe");
    public int? ProcessId => child?.Id;

    private Process Start()
    {
        var utf8 = new UTF8Encoding(false);
        var start = new ProcessStartInfo(Python)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = Path.GetDirectoryName(Python)!,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardInputEncoding = utf8,
            StandardOutputEncoding = utf8,
            StandardErrorEncoding = utf8
        };
        foreach (var item in new[] {
            "-I", "-B", "-X", "utf8", "-u", "-m", "desktop.engine",
            "--workspace", workspace, "--recovery", recovery, "--gallery", Path.Combine(AppContext.BaseDirectory, "gallery")
        }) start.ArgumentList.Add(item);
        // Small edits do not need a second pool of BLAS workers in addition to the renderer.
        start.Environment["IMPASTO_LIVE"] = "0"; // Local editing must not appear as another Agent.
        // Pass only labels for newly authored layers/history to the desktop
        // worker. The public Python SDK and headless CLI never read a catalog.
        start.Environment.Remove("PHOTOMIND_EDITOR_LABELS");
        if (UiText.Locale!=UiText.Source)
        {
            string[] keys=["原图","打开图像","导入分层草稿","新建画布","背景","图层 1","副本",
                "自动铺笔","恢复的工程","合并副本","该格式无法完整保留这些图层，请保留原工程或改用 PNG。"];
            start.Environment["PHOTOMIND_EDITOR_LABELS"]=Wire.Json(keys.ToDictionary(k=>k,k=>UiText.T(k)));
        }
        start.Environment["OPENBLAS_NUM_THREADS"] = "1";
        start.Environment["OMP_NUM_THREADS"] = "1";
        var process = Process.Start(start) ?? throw new IOException(UiText.T("无法启动本地绘画引擎。"));
        process.ErrorDataReceived += (_, args) => { if (args.Data is { Length: > 0 } line) lastError = line; };
        process.BeginErrorReadLine();
        return process;
    }

    // The caller serializes requests, including each document's undo/redo order.
    public async Task<string> Request(string cmd, int doc, JsonElement body, string? path = null)
    {
        if (child==null && cmd is "close" or "discard" or "endReplay") return Wire.Success(new{});
        child ??= Start();
        if (child.HasExited) throw new IOException(UiText.T("本地绘画进程已结束，请重新启动 PhotoMind。") + lastError);
        var request = Wire.Json(new { cmd, doc, body, path });
        await child.StandardInput.WriteLineAsync(request);
        await child.StandardInput.FlushAsync();
        var stream=child.StandardOutput.BaseStream;
        var header=new byte[8];
        await stream.ReadExactlyAsync(header);
        int textBytes=BinaryPrimitives.ReadInt32LittleEndian(header);
        int rgbaBytes=BinaryPrimitives.ReadInt32LittleEndian(header.AsSpan(4));
        if (textBytes is <=0 or >64000000 || rgbaBytes is <0 or >64000000 || rgbaBytes%4!=0)
            throw new InvalidDataException(UiText.T("本地引擎返回的显示数据无效"));
        var meta=ArrayPool<byte>.Shared.Rent(textBytes);
        string response;
        try
        {
            await stream.ReadExactlyAsync(meta.AsMemory(0,textBytes));
            response=Encoding.UTF8.GetString(meta,0,textBytes);
        }
        finally { ArrayPool<byte>.Shared.Return(meta); }
        if (rgbaBytes>0)
        {
            var region=allocate((ulong)rgbaBytes);
            try
            {
                await CopyPixels(stream,region,rgbaBytes);
                pixels=region;
            }
            catch { region.Dispose(); throw; }
        }
        if (Wire.Succeeded(response))
        {
            if (cmd=="close") active.Remove(doc);
            if (cmd is "new" or "openStart" or "open" or "recover" or "recoverAgent" or "sample" or "copyRegion" or "versionCopy" or "paste") active.Add(doc);
        }
        return response;
    }

    private static async Task CopyPixels(Stream input, CoreWebView2SharedBuffer destination, int count)
    {
        // OpenStream creates a COM stream for every frame. Validate the exact
        // extent on the UI thread, then copy into the owned mapping in chunks.
        // No mapping is posted, pooled or closed until all reads have finished.
        var address=destination.Buffer;
        if (address==IntPtr.Zero || (ulong)count!=destination.Size)
            throw new InvalidDataException(UiText.T("画面缓冲区尺寸不匹配"));
        byte[] scratch=ArrayPool<byte>.Shared.Rent(Math.Min(count, 256*1024));
        try
        {
            int offset=0;
            while (offset<count)
            {
                int n=Math.Min(count-offset,scratch.Length);
                await input.ReadExactlyAsync(scratch.AsMemory(0,n)).ConfigureAwait(false);
                Marshal.Copy(scratch,0,address+offset,n);
                offset+=n;
            }
        }
        finally
        {
            GC.KeepAlive(destination);
            ArrayPool<byte>.Shared.Return(scratch);
        }
    }

    // Keep a short grace period for tab switching. Closing stdin lets Python
    // finish normally without stalling the window's message loop.
    public async Task Retire()
    {
        if (!Idle || child is null) return;
        var old=child;
        child=null;
        try
        {
            old.StandardInput.Close();
            await old.WaitForExitAsync();
        }
        finally { old.Dispose(); }
    }

    public void Dispose()
    {
        TakePixels()?.Dispose();
        if (child is null) return;
        try
        {
            child.StandardInput.Close();
            if (!child.WaitForExit(1200)) child.Kill();
        }
        catch (InvalidOperationException) { }
        catch (IOException) { }
        child.Dispose();
    }
}
