using System.Diagnostics;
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
    internal static string Field(this JsonElement value, string field)
        => value.TryGetProperty(field, out var part) && part.ValueKind == JsonValueKind.String
            ? part.GetString()! : "";
}

internal sealed class EngineProcess(string workspace) : IDisposable
{
    private Process? child;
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
            "--workspace", workspace, "--gallery", Path.Combine(AppContext.BaseDirectory, "gallery")
        }) start.ArgumentList.Add(item);
        // Small edits do not need a second pool of BLAS workers in addition to the renderer.
        start.Environment["OPENBLAS_NUM_THREADS"] = "1";
        start.Environment["OMP_NUM_THREADS"] = "1";
        var process = Process.Start(start) ?? throw new IOException("无法启动本地绘画引擎。");
        process.ErrorDataReceived += (_, args) => { if (args.Data is { Length: > 0 } line) lastError = line; };
        process.BeginErrorReadLine();
        return process;
    }

    // The caller serializes requests, including each document's undo/redo order.
    public async Task<string> Request(string cmd, int doc, JsonElement body, string? path = null)
    {
        child ??= Start();
        if (child.HasExited) throw new IOException("本地绘画进程已结束，请重新启动 PhotoMind。" + lastError);
        var request = Wire.Json(new { cmd, doc, body, path });
        await child.StandardInput.WriteLineAsync(request);
        await child.StandardInput.FlushAsync();
        return await child.StandardOutput.ReadLineAsync() ??
            throw new IOException("本地绘画进程未返回结果。" + lastError);
    }

    public void Dispose()
    {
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
