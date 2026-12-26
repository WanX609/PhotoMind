using System.Runtime.InteropServices;
using System.Security.Principal;

namespace PhotoMind;

internal static class DesktopStartup
{
    internal const int Busy=unchecked((int)0x800700AA);

    internal static string[] Normalize(string[] args)
    {
        var launch=new List<string>(2);
        if (args.Where(a=>a!="--watch").ToArray() is [var file] && File.Exists(file))
            launch.Add(Path.GetFullPath(file));
        if (args.Contains("--watch")) launch.Add("--watch");
        return launch.ToArray();
    }

    [DllImport("shell32.dll", ExactSpelling=true)]
    private static extern int SHGetKnownFolderPath(in Guid id, uint flags, IntPtr token, out IntPtr path);

    internal static string WebViewFallback(string? portableRoot)
    {
        if (portableRoot!=null)
        {
            using var identity=WindowsIdentity.GetCurrent();
            return Path.Combine(portableRoot,"WebView2",identity.User!.Value);
        }
        // Resolve FOLDERID_LocalAppDataLow through Windows, including redirected profiles.
        var low=new Guid("A520A1A4-1780-4FF6-BD18-167343C5AF16");
        int result=SHGetKnownFolderPath(low,0,IntPtr.Zero,out var path);
        try
        {
            Marshal.ThrowExceptionForHR(result);
            return Path.Combine(Marshal.PtrToStringUni(path)!,"PhotoMind","WebView2");
        }
        finally { Marshal.FreeCoTaskMem(path); }
    }

    internal static async Task InitializeWebView(Func<Task> initialize,CancellationToken lifetime)
    {
        for (int delay=200;;delay*=2)
        {
            lifetime.ThrowIfCancellationRequested();
            try { await initialize(); return; }
            catch (Exception ex) when (ex.HResult==Busy && delay<=1600)
            {
                await Task.Delay(delay,lifetime);
            }
        }
    }
}
