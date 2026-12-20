using System.Net.Http;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // The first entry is the default. Only non-secret metadata leaves this class.
    private sealed record Endpoint(string Id, string Name, string Url, string Model, string Key);
    private string ApiFile => Path.Combine(check ? workspace : profile, "connections.dat");

    private List<Endpoint> LoadEndpoints()
    {
        if (!File.Exists(ApiFile)) return [];
        var plain = ProtectedData.Unprotect(File.ReadAllBytes(ApiFile), null, DataProtectionScope.CurrentUser);
        try { return JsonSerializer.Deserialize<List<Endpoint>>(plain) ?? throw new InvalidDataException(); }
        finally { CryptographicOperations.ZeroMemory(plain); }
    }

    private void StoreEndpoints(List<Endpoint> items)
    {
        var plain = JsonSerializer.SerializeToUtf8Bytes(items);
        string tmp = ApiFile+"."+Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllBytes(tmp, ProtectedData.Protect(plain, null, DataProtectionScope.CurrentUser));
            File.Move(tmp, ApiFile, true);
        }
        finally
        {
            CryptographicOperations.ZeroMemory(plain);
            File.Delete(tmp);
        }
    }

    private static async Task<string> FetchModels(string url,string key)
    {
        using var http=new HttpClient(new HttpClientHandler { AllowAutoRedirect=false, UseCookies=false })
        {
            Timeout=TimeSpan.FromSeconds(10), MaxResponseContentBufferSize=2*1024*1024
        };
        if (key.Length>0) http.DefaultRequestHeaders.Authorization=new AuthenticationHeaderValue("Bearer",key);
        try
        {
            using var response=await http.GetAsync(url+"/models");
            if (!response.IsSuccessStatusCode)
                return Wire.Failure(UiText.T("无法读取模型列表（HTTP {0}）。可检查地址和密钥，或手动填写模型。",(int)response.StatusCode));
            using var json=JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync());
            if (json.RootElement.ValueKind!=JsonValueKind.Object ||
                !json.RootElement.TryGetProperty("data",out var data) || data.ValueKind!=JsonValueKind.Array)
                return Wire.Failure(UiText.T("没有可识别的模型列表，请手动填写。"));
            var models=data.EnumerateArray().Where(x=>x.ValueKind==JsonValueKind.Object)
                .Select(x=>x.Field("id")).Where(x=>x.Length is >0 and <=256 && !x.Any(char.IsControl)
                    && (key.Length==0 || !x.Contains(key,StringComparison.Ordinal)))
                .Distinct().Take(1000).Order().ToArray();
            return models.Length==0 ? Wire.Failure(UiText.T("列表为空，请手动填写模型。")) : Wire.Success(models);
        }
        catch (TaskCanceledException) { return Wire.Failure(UiText.T("连接超时，请检查地址。")); }
        catch (HttpRequestException) { return Wire.Failure(UiText.T("无法连接，请检查地址、证书或网络。")); }
        catch (JsonException) { return Wire.Failure(UiText.T("返回格式不兼容，请手动填写模型。")); }
    }

    private async Task<string> Connections(JsonElement body)
    {
        string op=body.Field("op"), id=body.Field("id");
        var entries=LoadEndpoints();
        int index=entries.FindIndex(x=>x.Id==id);
        if (id.Length>0 && index<0) return Wire.Failure(UiText.T("配置已变更，请重新打开设置。"));
        var old=index>=0?entries[index]:null;
        if (op is "delete" or "default" && old!=null)
        {
            entries.RemoveAt(index);
            if (op=="default") entries.Insert(0,old);
        }
        else if (op is "save" or "models")
        {
            string url=body.Field("url").Trim().TrimEnd('/');
            if (url.Length>2048 || !Uri.TryCreate(url,UriKind.Absolute,out var uri) ||
                !(uri.Scheme=="https" || uri.Scheme=="http" && uri.IsLoopback) ||
                uri.UserInfo!="" || uri.Query!="" || uri.Fragment!="" || url.Contains('\\'))
                return Wire.Failure(UiText.T("请输入 HTTPS 基础地址，或本机 HTTP 地址。地址中不能包含凭据、查询参数或片段。"));
            string key=body.Field("key").Trim();
            if (body.Field("keyMode")=="keep" && old!=null)
            {
                if (old.Url!=url && old.Key.Length>0) return Wire.Failure(UiText.T("地址已更改，请重新填写密钥或选择无需密钥。"));
                key=old.Key;
            }
            if (key.Length>8192 || key.Any(c=>c<'!' || c>'~')) return Wire.Failure(UiText.T("请检查 API 密钥格式。"));
            if (op=="models") return await FetchModels(url,key);
            string name=body.Field("name").Trim(), model=body.Field("model").Trim();
            if (name.Length is <1 or >64 || model.Length is <1 or >256 || name.Any(char.IsControl) || model.Any(char.IsControl))
                return Wire.Failure(UiText.T("请填写配置名称和模型 ID。"));
            if (entries.Any(x=>x.Id!=id && string.Equals(x.Name,name,StringComparison.OrdinalIgnoreCase)))
                return Wire.Failure(UiText.T("此名称已使用，请换一个名称。"));
            var item=new Endpoint(old?.Id??Guid.NewGuid().ToString("N"),name,url,model,key);
            if (old!=null) entries[index]=item; else entries.Add(item);
        }
        else if (op!="list") return Wire.Failure(UiText.T("未知配置操作。"));
        if (op!="list") StoreEndpoints(entries);
        return Wire.Success(entries.Select(x=>new { id=x.Id,name=x.Name,url=x.Url,model=x.Model,hasKey=x.Key.Length!=0 }));
    }
}
