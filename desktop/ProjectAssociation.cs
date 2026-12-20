using Microsoft.Win32;
using Velopack.Locators;

namespace PhotoMind;

// Only a per-user install registers an application. A portable copy never
// takes over a file association, and existing Windows defaults win.
internal static class ProjectAssociation
{
    private const string Root=@"Software\Classes\", Id="PhotoMind.Studio.Project", Extension=".photomind";
    private static string Command => $"\"{Environment.ProcessPath}\" \"%1\"";

    internal static void Register()
    {
        if (VelopackLocator.Current.IsPortable) return;
        using var entry=Registry.CurrentUser.CreateSubKey(Root+Id);
        // Installer callbacks run before a user profile or language pack exists.
        entry.SetValue("","PhotoMind (.photomind)");
        using (var icon=entry.CreateSubKey("DefaultIcon")) icon.SetValue("",$"\"{Environment.ProcessPath}\",0");
        using (var command=entry.CreateSubKey(@"shell\open\command")) command.SetValue("",Command);
        using var extension=Registry.CurrentUser.CreateSubKey(Root+Extension);
        using var list=extension.CreateSubKey("OpenWithProgids");
        list.SetValue(Id,Array.Empty<byte>(),RegistryValueKind.None);
        if (extension.GetValue("") is null or "") extension.SetValue("",Id);
    }

    internal static void Unregister()
    {
        if (VelopackLocator.Current.IsPortable) return;
        using (var command=Registry.CurrentUser.OpenSubKey(Root+Id+@"\shell\open\command"))
            if (!Command.Equals(command?.GetValue("") as string,StringComparison.OrdinalIgnoreCase)) return;
        using var extension=Registry.CurrentUser.OpenSubKey(Root+Extension,true);
        if (extension?.GetValue("") as string==Id) extension.DeleteValue("",false);
        using var list=extension?.OpenSubKey("OpenWithProgids",true);
        list?.DeleteValue(Id,false);
        Registry.CurrentUser.DeleteSubKeyTree(Root+Id,false);
    }
}
