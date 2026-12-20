using System.Security.Cryptography;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // Store only explicit overrides. No installation-specific state, executable
    // text or plugin identity goes into an agent-editable keybindings file.
    private string BindingFile => Path.Combine(check?workspace:profile,"keybindings.json");
    private sealed record BindingState(Dictionary<string,string> values,string stamp,string? error=null);
    private static Dictionary<string,string> ReadBindings(JsonElement obj)
    {
        if (obj.ValueKind!=JsonValueKind.Object) throw new InvalidDataException();
        var rows=new Dictionary<string,string>(StringComparer.Ordinal);
        foreach (var pair in obj.EnumerateObject())
        {
            if (rows.Count>=128 || pair.Name.Length is 0 or >64 ||
                !pair.Name.All(c=>char.IsAsciiLetterOrDigit(c)||c==':') ||
                pair.Value.ValueKind!=JsonValueKind.String || pair.Value.GetString() is not {Length:<=40} key ||
                !key.All(c=>c is >= '!' and <= '~') || !rows.TryAdd(pair.Name,key))
                throw new InvalidDataException();
        }
        return rows;
    }
    private BindingState? Bindings()
    {
        if (!pluginStore.Items.Any(i=>i.Active&&i.pack.view=="settings.shortcuts")) return null;
        string stamp="";
        try
        {
            using var stream=new FileStream(BindingFile,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete);
            if (stream.Length>32768) throw new InvalidDataException();
            var bytes=new byte[stream.Length];
            stream.ReadExactly(bytes);
            stamp=Convert.ToHexString(SHA256.HashData(bytes));
            ReadOnlySpan<byte> data=bytes;
            if (data.StartsWith(System.Text.Encoding.UTF8.Preamble)) data=data[3..];
            using var json=JsonDocument.Parse(bytes.AsMemory(bytes.Length-data.Length));
            return new(ReadBindings(json.RootElement),stamp);
        }
        catch (Exception e) when (e is FileNotFoundException or DirectoryNotFoundException) { return new([],""); }
        catch (Exception e) when (e is InvalidDataException or IOException or UnauthorizedAccessException or JsonException)
        {
            return new([],stamp,UiText.T("无法读取快捷键配置，已使用默认按键。请检查")+" "+BindingFile);
        }
    }

    private string ShortcutCommand(JsonElement body)
    {
        if (!pluginStore.Allows(body.Field("grant"),"shortcuts.configure") || Bindings() is not {} current)
            return Wire.Failure(UiText.T("快捷键插件已停用或版本已变化。"));
        bool restore=body.TryGetProperty("restore",out var repair) && repair.ValueKind==JsonValueKind.True;
        if (!body.TryGetProperty("values",out var values) && !restore) return Wire.Success(current);
        if (!body.TryGetProperty("stamp",out var stamp) || stamp.ValueKind!=JsonValueKind.String ||
            current.stamp!=stamp.GetString())
            return Wire.Failure(UiText.T("快捷键配置已在其他位置修改。请重新载入后再试。"));
        if (restore)
        {
            if (current.stamp.Length==0) return Wire.Failure(UiText.T("无法读取原始配置。请检查文件并重新载入。"));
            // Preserve even malformed user files byte for byte. Never touch a
            // file we could not read, or one that changed since the warning.
            string backup=Path.ChangeExtension(BindingFile,$"{DateTime.UtcNow:yyyyMMdd-HHmmss-fff}.bak");
            try { File.Move(BindingFile,backup); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            { return Wire.Failure(UiText.T("无法备份快捷键配置，已保留原文件。")); }
            return Wire.Success(new {backup});
        }
        if (current.error!=null) return Wire.Failure(current.error);
        Dictionary<string,string> next;
        try { next=ReadBindings(values); }
        catch (InvalidDataException) { return Wire.Failure(UiText.T("快捷键配置格式不正确。")); }
        try { WriteSettings(BindingFile,next); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { return Wire.Failure(UiText.T("无法保存快捷键。请检查文件权限和磁盘空间。")); }
        return Wire.Success(Bindings()!);
    }
}
