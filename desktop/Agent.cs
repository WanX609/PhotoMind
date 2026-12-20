using System.Diagnostics;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // Only native executables in recognized installation locations. Never search
    // a painting's directory, shell associations, or an executable from page data.
    private static Dictionary<string,string> LocalClients()
    {
        var found = new Dictionary<string,string>();
        string user = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string codex = Path.Combine(local, "OpenAI", "Codex", "bin");
        string bin = Path.Combine(user, ".local", "bin");
        foreach (string name in new[] { "claude", "codex" })
        {
            string candidate = Path.Combine(bin, name + ".exe");
            if (File.Exists(candidate)) found[name] = candidate;
        }
        // Only consider explicitly installed CLI folders. Ignore inherited
        // process PATH entries that could originate in a project.
        foreach (var scope in new[] { EnvironmentVariableTarget.User, EnvironmentVariableTarget.Machine })
        foreach (string entry in (Environment.GetEnvironmentVariable("Path",scope)??"").Split(';'))
        {
            string dir=entry.Trim().Trim('"').TrimEnd('\\');
            if (!Path.IsPathFullyQualified(dir) || !dir.EndsWith(@"\Antigravity\cli\bin",StringComparison.OrdinalIgnoreCase))
                continue;
            string candidate=Path.Combine(dir,"agy.exe");
            if (File.Exists(candidate)) found.TryAdd("agy",candidate);
        }
        try
        {
            if (!Directory.Exists(codex)) return found;
            var paths = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';');
            var exe = Directory.EnumerateDirectories(codex)
                .Where(d => Path.GetFileName(d).All(char.IsAsciiHexDigit))
                .Select(d => Path.Combine(d, "codex.exe"))
                .Where(File.Exists)
                .OrderByDescending(p => paths.Contains(Path.GetDirectoryName(p), StringComparer.OrdinalIgnoreCase))
                .ThenByDescending(File.GetLastWriteTimeUtc)
                .FirstOrDefault();
            if (exe!=null) found["codex"] = exe;
        }
        catch (Exception e) when (e is UnauthorizedAccessException or IOException) { }
        return found;
    }

    private readonly Dictionary<string,string> clients = LocalClients();

    private static string TomlString(string s) => "\"" + s.Replace("\\","\\\\").Replace("\"","\\\"") + "\"";

    private static ProcessStartInfo AgentStart(string name, string exe, string folder, bool useMcp)
    {
        var start = new ProcessStartInfo(exe) { WorkingDirectory=folder, UseShellExecute=false };
        if (name=="agy" && !useMcp) return start;
        string command = EngineProcess.Python;
        string[] args = ["-I", "-B", "-X", "utf8", "-m", "impasto", "mcp", "--root", folder];
        if (name=="codex")
        {
            start.ArgumentList.Add("-C");
            start.ArgumentList.Add(folder);
            if (!useMcp) return start;
            start.ArgumentList.Add("-c");
            start.ArgumentList.Add("mcp_servers.photomind={command=" + TomlString(command)
                + ",args=[" + string.Join(",",args.Select(TomlString)) + "]}");
        }
        else if (name=="claude")
        {
            if (!useMcp) return start;
            start.ArgumentList.Add("--mcp-config");
            start.ArgumentList.Add(Wire.Json(new {mcpServers=new {photomind=new {command,args}}}));
        }
        else throw new ArgumentException(UiText.T("未知的本机客户端"));
        return start;
    }

    private string OpenClient(int id, JsonElement body)
    {
        if (!paths.TryGetValue(id, out var file) || !File.Exists(file))
            return Wire.Failure(UiText.T("请先保存工程。"));
        string name = body.Field("client");
        if (!clients.TryGetValue(name, out var exe) || !File.Exists(exe))
            return Wire.Failure(UiText.T("没有找到本机客户端，请复制配置到已有的 Agent。"));
        bool useMcp=body.TryGetProperty("mcp",out var flag) && flag.ValueKind==JsonValueKind.True;
        var start = AgentStart(name, exe, Path.GetDirectoryName(file)!,useMcp);
        string model=RequestedModel(body);
        if (model!="")
        {
            start.ArgumentList.Add("--model");
            start.ArgumentList.Add(model);
        }
        // Self-tests inspect the real argument list. They never touch the
        // clipboard, launch an interactive client, or submit prompts.
        if (check)
        {
            File.WriteAllText(Path.Combine(profile,useMcp?"launch.json":$"launch-{name}-cli.json"),
                Wire.Json(new {name,exe,args=start.ArgumentList,folder=start.WorkingDirectory}));
            return Wire.Success(true);
        }
        string prompt = body.Field("brief");
        if (string.IsNullOrWhiteSpace(prompt)) return Wire.Failure(UiText.T("交接指令为空。"));
        Clipboard.SetText(prompt);
        // The external interactive terminal remains under the user's control.
        // Prompt text never appears in CLI arguments, config files or a command shell.
        using var child = Process.Start(start);
        return child!=null ? Wire.Success(true) : Wire.Failure(UiText.T("未能打开本机客户端。"));
    }
}
