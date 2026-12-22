using System.Globalization;
using System.Security.Cryptography;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Text.Unicode;

namespace PhotoMind;

// One immutable snapshot per desktop session, shared by native dialogs and
// the initial WebView document. Locale changes never replace a running page.
internal static class UiText
{
    internal const string Source="zh-CN";
    private static readonly Regex Token=new(@"\{([0-9])\}",RegexOptions.CultureInvariant);
    private static readonly Regex Invalid=new(@"[{}<>&""|\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]");
    private static Dictionary<string,string>? messages;
    internal static string Locale { get; private set; }=Source;

    internal static bool ExtraLocale(string? tag)=>tag is not (null or Source or "en") &&
        Regex.IsMatch(tag,@"\A[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?\z");

    // Validate all tables when reviewing an installation. On startup the
    // signed, digest-checked pack only needs to materialize the requested one.
    internal static Dictionary<string,string>? Read(string[]? tags,Dictionary<string,JsonElement>? tables,
        string? selected)
    {
        if (tags==null && tables==null) return null;
        static bool Safe(string? s)=>s is {Length:>0 and <=2048} && !string.IsNullOrWhiteSpace(s) &&
            !Invalid.IsMatch(s.Contains('{')?Token.Replace(s,""):s);
        static IEnumerable<string> Slots(string s)=>Token.Matches(s).Select(m=>m.Value).Order(StringComparer.Ordinal);
        static bool Valid(KeyValuePair<string,string> e)=>Safe(e.Key) && Safe(e.Value) &&
            ((!e.Key.Contains('{') && !e.Value.Contains('{')) || Slots(e.Key).SequenceEqual(Slots(e.Value)));
        static InvalidDataException InvalidTable()=>new(T("语言包内容无效，请检查文本和占位符。"));
        if (tables==null || tags==null || tags.Length!=tables.Count ||
            tags.Any(t=>!tables.ContainsKey(t)) || selected!=null && !tables.ContainsKey(selected))
            throw InvalidTable();
        foreach (var (tag,raw) in tables)
        {
            if (selected!=null && tag!=selected) continue;
            var table=raw.Deserialize<Dictionary<string,string>>();
            if (table is not {Count:>0 and <=4096} || !table.All(Valid)) throw InvalidTable();
            if (selected!=null) return table;
        }
        return null;
    }

    internal static string Resolve(string system,IEnumerable<string> available)
    {
        var options=available.ToHashSet(StringComparer.OrdinalIgnoreCase);
        for (string tag=system;tag.Length>0;)
        {
            var exact=options.FirstOrDefault(t=>t.Equals(tag,StringComparison.OrdinalIgnoreCase));
            if (exact!=null) return exact;
            int i=tag.LastIndexOf('-');
            if (i<0) break;
            tag=tag[..i];
        }
        return system.Split('-')[0].Equals("zh",StringComparison.OrdinalIgnoreCase)?Source:"en";
    }

    internal static string Initialize(string locale,string preference,string system,bool unavailable,
        Dictionary<string,string>? translation)
    {
        if (locale!=Source)
        {
            using var stream=typeof(UiText).Assembly.GetManifestResourceStream("PhotoMind.en.json")!;
            messages=JsonSerializer.Deserialize<Dictionary<string,string>>(stream)!;
            if (translation!=null)
                foreach (var (key,value) in translation)
                    if (messages.ContainsKey(key)) messages[key]=value;
        }
        Locale=locale;
        // Preserve CJK glyphs instead of writing six JS characters per glyph.
        // Keep JavaScriptEncoder's mandatory HTML and script escaping. Wire.Json
        // uses a relaxed encoder and is only for non-executable IPC messages.
        var encoder=messages==null?null:new JsonSerializerOptions {
            Encoder=JavaScriptEncoder.Create(UnicodeRanges.All) };
        return JsonSerializer.Serialize(new {locale,preference,system,unavailable,messages},encoder);
    }

    internal static string T(string source)=>messages?.GetValueOrDefault(source)??source;
    internal static string T(string source,params object?[] values)=>
        Token.Replace(T(source),m=>values[m.Groups[1].Value[0]-'0']?.ToString()??"");
}

internal sealed partial class MainForm
{
    private string LanguageFile=>Path.Combine(check?workspace:profile,"language.json");
    private IEnumerable<Installation> ActiveLanguages()=>pluginStore.Items.Where(p=>p.Active && p.pack.languages!=null);
    // A signed split pack overrides only its own locale. The installed
    // combined pack can still supply other locales, or recover a damaged one.
    private IEnumerable<Installation> Providers(string locale)=>ActiveLanguages()
        .Where(p=>p.pack.languages!.Contains(locale)).OrderBy(p=>p.pack.languages!.Length);
    private sealed record LanguagePreference(string locale);

    private string LoadLanguage()
    {
        var system=check?Environment.GetEnvironmentVariable("PHOTOMIND_TEST_UI_CULTURE")??UiText.Source:
            CultureInfo.CurrentUICulture.Name;
        var choice="system";
        if (File.Exists(LanguageFile))
        {
            try
            {
                if (new FileInfo(LanguageFile).Length<=1024)
                    choice=JsonSerializer.Deserialize<LanguagePreference>(File.ReadAllBytes(LanguageFile))?.locale??choice;
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException) { }
        }
        if (choice is not ("system" or "en" or UiText.Source) && !UiText.ExtraLocale(choice)) choice="system";
        var locale=choice=="system"?UiText.Resolve(system,ActiveLanguages().SelectMany(p=>p.pack.languages!)):choice;
        Dictionary<string,string>? table=null;
        if (locale is not ("en" or UiText.Source))
        {
            foreach (var pack in Providers(locale))
            {
                try { table=pluginStore.Read(pack,locale).Language; }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException
                    or JsonException or CryptographicException or NotSupportedException) { }
                if (table!=null) break;
            }
        }
        bool unavailable=locale is not ("en" or UiText.Source) && table==null;
        return UiText.Initialize(unavailable?"en":locale,choice,system,unavailable,table);
    }

    private string SaveLanguage(string locale)
    {
        if (locale is not ("system" or "en" or UiText.Source) &&
            !ActiveLanguages().Any(p=>p.pack.languages!.Contains(locale)))
            return Wire.Failure(UiText.T("请先安装并启用相应的语言包。"));
        WriteSettings(LanguageFile,new LanguagePreference(locale));
        return Wire.Success(new { locale });
    }
}
