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
