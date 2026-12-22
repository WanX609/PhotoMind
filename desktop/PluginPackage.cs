using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace PhotoMind;

internal sealed record PackCommand(string name, string text);
internal sealed record PackCanvas(string name, int width, int height);

// Shared with the source packer. Never accept a slot policy from a package
// or a discovery feed. Data-only installs don't need to load this table.
internal sealed record ViewSlot(string required,int limit,string[]? optional=null,string[]? publisher=null)
{
    internal static readonly Dictionary<string,ViewSlot> All=Load();
    private static Dictionary<string,ViewSlot> Load()
    {
        using var stream=typeof(ViewSlot).Assembly.GetManifestResourceStream("PhotoMind.PluginSlots.json")!;
        return JsonSerializer.Deserialize<Dictionary<string,ViewSlot>>(stream,PluginPackage.Options)!;
    }
    internal bool Accepts(string[] grants,bool official) =>
        grants.Contains(required) && grants.All(g=>g==required || optional?.Contains(g)==true ||
            official && publisher?.Contains(g)==true);
}

// Discovery metadata only. Catalog membership never grants capabilities.
internal sealed record CatalogItem(string id,string repository,string name,string description,string? replaces=null)
{
    internal const string DirectoryUrl="https://raw.githubusercontent.com/WanX609/PhotoMind/main/plugins/directory.json";
    internal static readonly Dictionary<string,CatalogItem> All=Load();
    internal static IEnumerable<CatalogItem> Available=>All.Values.Where(p=>!All.Values.Any(q=>q.replaces==p.id));
    internal static bool Replaces(Pack newer,Pack previous)=>newer.languages?.Length==1 &&
        previous.languages?.Length>1 && All.GetValueOrDefault(newer.id)?.replaces==previous.id;

    private static Dictionary<string,CatalogItem> Load()
    {
        using var stream=typeof(CatalogItem).Assembly.GetManifestResourceStream("PhotoMind.PluginCatalog.json")!;
        return JsonSerializer.Deserialize<CatalogItem[]>(stream,PluginPackage.Options)!.ToDictionary(x=>x.id);
    }

    // A listing contains no commands, scripts, permission grants or arbitrary
    // URLs. A new plugin can be announced between host releases. Its package
    // must independently pass the installer and match the advertised id.
    private sealed record DirectoryItem(string id,string repository,string name,string description);
    private sealed record Listing(int api,DirectoryItem[] plugins);
    internal static object ReadDirectory(byte[] data)
    {
        var list=JsonSerializer.Deserialize<Listing>(data,PluginPackage.Options);
        if (list is not {api:1,plugins.Length:<=128}) throw new JsonException();
        var ids=new HashSet<string>();
        foreach (var item in list.plugins)
        {
            if (item==null || !Pack.ValidId(item.id) || !ids.Add(item.id) ||
                !Pack.Text(item.name,44) || !Pack.Text(item.description,256) ||
                !Pack.Text(item.repository,140) ||
                !Regex.IsMatch(item.repository,@"^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}$") ||
                item.id.StartsWith("photomind.",StringComparison.Ordinal) || All.ContainsKey(item.id))
                throw new JsonException();
        }
        return list.plugins.Select(item=>new {
            item.id,item.name,item.description,item.repository,
            url=$"https://raw.githubusercontent.com/{item.repository}/main/plugins/{item.id}.pmpack"
        }).ToArray();
    }
}

// Descriptors are small enough to inspect without reading the worker or recipes.
// liveEditor is ONLY a migration marker for an installed v1 catalog entry.
internal sealed record Pack(int api, string id, string version, string name, string description,
    bool liveEditor=false, PackCommand[]? commands=null, PackCanvas[]? canvases=null,
    string? view=null, string[]? permissions=null, string[]? tools=null,
    [property:JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)] string[]? swatches=null,
    [property:JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)] string[]? languages=null,
    [property:JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)] string? minHost=null)
{
    internal bool Publisher => id.StartsWith("photomind.", StringComparison.Ordinal);
    internal bool Allows(string permission) => permissions?.Contains(permission)==true;
    internal bool Compatible => minHost==null || SupportsHost(minHost);
    internal static bool SupportsHost(string minimum) => Version.TryParse(minimum,out var required) &&
        Version.TryParse(Application.ProductVersion.Split('+','-')[0],out var host) && required<=host;
    internal void RequireCompatible()
    {
        if (!Compatible) throw new InvalidDataException(UiText.T("此插件需要 PhotoMind {0} 或更高版本。",minHost!));
    }

    internal static bool VersionText(string value)=>Text(value,26) &&
        Regex.IsMatch(value,@"^[0-9]+\.[0-9]+\.[0-9]+$") && Version.TryParse(value,out _);

    internal static bool Text(string? s,int limit) => !string.IsNullOrWhiteSpace(s) &&
        s.Length<=limit && !s.Any(char.IsControl);
    internal static bool ValidId(string? key)=>Text(key,72) && Regex.IsMatch(key!,@"^[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+$");

    internal void Validate(bool legacy=false)
    {
        if (api is not (1 or 2)) throw new InvalidDataException(UiText.T("插件需要不同版本的 PhotoMind 接口。"));
        if (!ValidId(id) ||
            !Text(name,44) || !Text(description,256) || !VersionText(version) ||
            minHost!=null && (api!=2 || !VersionText(minHost)))
            throw new InvalidDataException(UiText.T("请检查插件编号、名称和版本。"));
        if (liveEditor && !(legacy && api==1 && id==PluginPackage.Original) ||
            api==1 && (view!=null || permissions!=null || tools!=null || swatches!=null || Publisher && !liveEditor))
            throw new InvalidDataException(UiText.T("旧版插件不能提供此功能，请获取新版插件。"));

        var grants=permissions??[];
        bool supported=view==null?grants.Length==0:
            ViewSlot.All.TryGetValue(view,out var slot) && slot.Accepts(grants,Publisher);
        if (!supported || grants.Length!=grants.Distinct().Count())
            throw new InvalidDataException(UiText.T("此插件申请了不支持的权限或界面位置。"));

        // Replacing host dialogs is a publisher capability. A language pack
        // cannot also contribute code, actions, documents or permissions.
        if (languages!=null)
        {
            if (api!=2 || !Publisher || languages.Length is 0 or >12 ||
                languages.Distinct().Count()!=languages.Length || !languages.All(UiText.ExtraLocale) ||
                view!=null || permissions!=null || commands!=null || canvases!=null || tools!=null || swatches!=null)
                throw new InvalidDataException(UiText.T("请检查语言包的发布者、语言和内容。"));
            return;
        }
        if (swatches is {Length:0 or >24} || (swatches??[]).Any(s=>s is not {Length:7} || !Regex.IsMatch(s,@"^#[a-fA-F0-9]{6}$")))
            throw new InvalidDataException(UiText.T("色板需包含 1 至 24 个 #RRGGBB 颜色。"));
        if ((commands?.Length??0)>12 || (canvases?.Length??0)>12 || (tools?.Length??0)>12 ||
            (!liveEditor && view==null && swatches==null && (commands?.Length??0)+(canvases?.Length??0)+(tools?.Length??0)==0) ||
            (commands??[]).Any(c=>c==null||!Text(c.name,32)||!Text(c.text,1000)) ||
            (canvases??[]).Any(c=>c==null||!Text(c.name,32)||c.width is <1 or >8192||
                c.height is <1 or >8192 || c.width*c.height>16000000) ||
            (tools??[]).Any(t=>!Text(t,64)||!Regex.IsMatch(t,@"^[\w-]+$")) ||
            (tools??[]).Distinct(StringComparer.OrdinalIgnoreCase).Count()!=(tools?.Length??0))
            throw new InvalidDataException(UiText.T("请检查插件的指令、画布预设和绘画工具。"));
    }
}

internal sealed record PluginPackage(Pack Manifest, string? Worker, Dictionary<string,JsonElement>? Tools,
    Dictionary<string,string>? Language=null)
{
    internal const string Original="photomind.collaboration";
    internal const int MaxBytes=256*1024;
    private const string PublicKey="MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEniSUDT7w4jt4z6TbC+3XaHKhc0hUE1/4Cjerg+bEwsmz+ejdW+6SjUg8cfChn/OaYq+dNToWtEo8+QU2b65XXg==";
    internal static readonly JsonSerializerOptions Options=new() {
        MaxDepth=36, AllowDuplicateProperties=false, UnmappedMemberHandling=JsonUnmappedMemberHandling.Disallow
    };
    private sealed record Envelope(JsonElement package,string? signature);
    private sealed record Content(Pack manifest,string? worker,Dictionary<string,JsonElement>? techniques,
        Dictionary<string,JsonElement>? translations);
    private static bool Signed(string? signature,JsonElement payload)
    {
        if (signature is not {Length:88}) return false;
        Span<byte> bytes=stackalloc byte[64];
        if (!Convert.TryFromBase64String(signature,bytes,out int length) || length!=bytes.Length) return false;
        using var key=ECDsa.Create();
        key.ImportSubjectPublicKeyInfo(Convert.FromBase64String(PublicKey),out _);
        return key.VerifyData(Encoding.UTF8.GetBytes(payload.GetRawText()),bytes,HashAlgorithmName.SHA256);
    }

    internal static PluginPackage Parse(byte[] bytes,string? selectedLanguage=null)
    {
        if (bytes.Length>MaxBytes) throw new InvalidDataException(UiText.T("插件文件不能超过 256 KB。"));
        // Check the whole envelope (including nested or escaped duplicate keys)
        // before any reader can interpret a different manifest.
        using var document=JsonDocument.Parse(bytes,new JsonDocumentOptions {
            MaxDepth=Options.MaxDepth, AllowDuplicateProperties=false });
        var root=document.RootElement;
        if (root.ValueKind!=JsonValueKind.Object) throw new JsonException();
        if (!root.TryGetProperty("package",out _))
        {
            var old=root.Deserialize<Pack>(Options)??throw new JsonException();
            if (old.api!=1 || bytes.Length>64*1024) throw new InvalidDataException(UiText.T("请检查插件格式或大小。"));
            old.Validate();
            return new(old,null,null);
        }
        var envelope=root.Deserialize<Envelope>(Options)??throw new JsonException();
        var content=envelope.package.Deserialize<Content>(Options)??throw new JsonException();
        var pack=content.manifest??throw new JsonException();
        var fields=envelope.package.GetProperty("manifest");
        if (pack.api!=2 || fields.TryGetProperty("tools",out _) || fields.TryGetProperty("liveEditor",out _) ||
            fields.EnumerateObject().Any(f=>f.Value.ValueKind==JsonValueKind.Null) ||
            fields.TryGetProperty("view",out _)!=fields.TryGetProperty("permissions",out _))
            throw new InvalidDataException(UiText.T("请检查插件接口版本。"));
        if (pack.id?.StartsWith("photomind.",StringComparison.Ordinal)==true
            ? !Signed(envelope.signature,envelope.package) : envelope.signature!=null)
            throw new InvalidDataException(UiText.T("发布者签名无效，已拒绝此插件。"));
        pack=pack with {tools=content.techniques?.Keys.ToArray()};
        pack.Validate();
        var language=UiText.Read(pack.languages,content.translations,selectedLanguage);
        if (pack.view==null ? content.worker!=null : string.IsNullOrWhiteSpace(content.worker) ||
            Encoding.UTF8.GetByteCount(content.worker)>96*1024)
            throw new InvalidDataException(UiText.T("请为视图提供有效的插件脚本，最多 96 KB。"));
        // The drawing engine remains the sole authority on supported paint calls.
        // Only a selected recipe is ever sent to its existing prepareTool validator.
        foreach (var spec in content.techniques?.Values.AsEnumerable()??[])
            if (spec.ValueKind!=JsonValueKind.Object || !ValidToolFields(spec) ||
                !spec.TryGetProperty("description",out var desc) ||
                desc.ValueKind!=JsonValueKind.String || desc.GetString()!.Length>160 ||
                !spec.TryGetProperty("defaults",out var defaults) || defaults.ValueKind!=JsonValueKind.Object ||
                !spec.TryGetProperty("actions",out var actions) || actions.ValueKind!=JsonValueKind.Array ||
                actions.GetArrayLength() is <1 or >64 || Encoding.UTF8.GetByteCount(spec.GetRawText())>128*1024)
                throw new InvalidDataException(UiText.T("绘画工具格式无效。"));
        return new(pack,content.worker,content.techniques,language);
    }

    private static bool ValidToolFields(JsonElement spec)
    {
        int extra=0;
        foreach (var field in spec.EnumerateObject())
        {
            if (field.Name is "format" or "description" or "defaults" or "actions") continue;
            if (field.Name is not ("controls" or "example") || field.Value.ValueKind!=JsonValueKind.Object)
                return false;
            extra++;
        }
        return spec.Field("format")==(extra==0 ? "impasto.technique.1" : "impasto.technique.2");
    }
}
