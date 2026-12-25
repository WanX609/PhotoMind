using System.IO.Pipes;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.Json;
using Jint;

namespace HostProbe;

internal static class Program
{
    static async Task<int> Main(string[] args)
    {
        if (!OperatingSystem.IsWindowsVersionAtLeast(10) ||
            System.Runtime.InteropServices.RuntimeInformation.ProcessArchitecture !=
            System.Runtime.InteropServices.Architecture.X64) return 2;
        try
        {
            if (args is ["Jint" or "Fault", var name]) return await RunChild(name, args[0] == "Fault");
            if (args is ["controller-fixture"]) return await Checks.DisposableController();
            if (args is ["test"]) await Checks.Run();
            else if (args is ["bench"]) await Measurements.Run();
            else if (args is ["cpu"]) await Checks.Cpu();
            else if (args is ["sandbox"])
            {
                Sandbox.CheckController();
                await Checks.Isolated();
                await Measurements.Isolated();
                Console.Error.WriteLine($"profiles_cleaned={Sandbox.CleanedCount}");
            }
            else return 2;
            return 0;
        }
        catch (Exception e)
        {
            if (args.Length == 1) Console.Error.WriteLine(e);
            return 1;
        }
    }

    static async Task<int> RunChild(string name, bool fault)
    {
        using var pipe = new NamedPipeClientStream(".", name, PipeDirection.InOut,
            PipeOptions.Asynchronous, TokenImpersonationLevel.Identification);
        await pipe.ConnectAsync(3000);
        if (fault)
        {
            // Trusted protocol fixtures only. Never allocate the advertised sizes.
            byte[] input = await Wire.Receive(pipe, Wire.Input, default);
            using var doc = JsonDocument.Parse(input);
            var test = doc.RootElement.GetProperty("state").GetString();
            if (test == "exit") return 42;
            if (test == "oversized") await pipe.WriteAsync(new byte[] {255, 255, 255, 127});
            if (test == "partial") await pipe.WriteAsync(new byte[] {64, 0, 0, 0, 123});
            if (test == "encoding") await Wire.Send(pipe, new byte[] {0xff}, 1, default);
            if (test == "serial") await Wire.Send(pipe, """{"serial":0,"result":{}}"""u8.ToArray(), 128, default);
            return 0;
        }
        // No AllowClr, module resolver, host objects or callbacks.
        using var engine = new Engine(options => options.LimitRecursion(128));
        string program = Wire.Utf8.GetString(await Wire.Receive(pipe, Wire.Source, default));
        var dispatch = engine.Evaluate(program);
        while (true)
        {
            string raw = Wire.Utf8.GetString(await Wire.Receive(pipe, Wire.Input, default));
            string result = engine.Invoke(dispatch, raw).AsString();
            if (result.Length > Wire.MaxChars) return 3;
            await Wire.Send(pipe, Wire.Utf8.GetBytes(result), Wire.MaxChars * 3, default);
        }
    }
}

internal static class Fixtures
{
    // run.ps1 verifies both publisher signatures. Pin the exact reviewed bytes
    // here too, so a replacement between verification and loading cannot run.
    static byte[] Reviewed(string path, string sha)
    {
        var bytes = File.ReadAllBytes(path);
        if (Convert.ToHexString(SHA256.HashData(bytes)) != sha) throw new InvalidDataException(path);
        return bytes;
    }

    static string Official(string path, string sha)
    {
        using var doc = JsonDocument.Parse(Reviewed(path, sha));
        return doc.RootElement.GetProperty("package").GetProperty("worker").GetString()!;
    }

    internal static string Collaboration => Official("plugins/photomind.collaboration.pmpack",
        "893E8286058B748D3D722A6C9072816F517CD5813FD653FB8D24EF9B049E28FC");
    internal static string Previous => Official(".artifacts/cache/pm-host-limits/collaboration-2.0.0.pmpack",
        "1DD80ACC800EF4473832640350043B24EE17C1E4FC3A50EAD5E5FA294E54F700");
    internal static string Shortcuts => Official("plugins/photomind.shortcuts.pmpack",
        "EE28FACDBC2AB3B4C5B66034DCE3DA042D4AC6F80F010F5E95CC5A446F54D00A");
    internal static readonly string Counter = Wire.Utf8.GetString(Reviewed("plugins/live-count/worker.js",
        "3412E8ECEF0C2CE77100B0C26C9F0923F9EB4A1A78F84D3AF03C73C2F247E97B"));
    internal static readonly string Status = Wire.Utf8.GetString(Reviewed("plugins/print-size/worker.js",
        "317644084FD86AD856AA230EDBF9EE23B799647BF4B2DD6995EF8A51913184C2"));
    internal static readonly string Panel = Wire.Utf8.GetString(Reviewed("plugins/project-info/worker.js",
        "968CEEA7F1DC6E6D2E30A46E40F0EF5B81947739E601CA16B06DCEBC9BEFF2C4"));

    internal static object Editor(int version) => new {
        locale = "zh-CN",
        document = new { width = 1800, height = 2400, ppi = 300, layers = 12, version, versions = 100, dirty = true }
    };
    internal static object Live(bool stopped, int layers = 1) => new {
        locale = "zh-CN",
        live = new { connected = true, saved = true, writable = true, stopping = false, stopped, failed = false },
        frame = new { visible = true, saved = true, current = true, count = 12345,
            layers = Enumerable.Range(0, layers).Select(i => new { name = $"云层 {i}", count = 12345, active = i == 0,
                depth = 0, group = false, locked = false, visible = true }) },
        paused = false, behind = false, more = false
    };
    internal static object Keys(bool edit)
    {
        const string locale = "zh-CN";
        var commands = new[] {
            new { id = "undo", label = "撤销", section = "编辑", defaults = new[] { "Ctrl+Z" } },
            new { id = "redo", label = "重做", section = "编辑", defaults = new[] { "Ctrl+Shift+Z", "Ctrl+Y" } }
        };
        var values = new { };
        return edit ? new { locale, commands, values, edit = new { id = "undo", key = "Ctrl+Y" } }
                    : new { locale, commands, values, query = "Control Y", modified = false };
    }
}
