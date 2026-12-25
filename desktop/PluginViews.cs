using System.Text.Json;
using PhotoMind.Isolation;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // No rendering, native libraries, or WebView code in the headless plugin API.
    // View grants and any live inspection they authorize are UI-thread owned.
    private sealed partial class PluginStore
    {
        internal readonly ViewJob Views = new();
        private readonly Dictionary<string,ViewGrant> grants = [];
        private sealed class ViewGrant(string id, string slot, string? script)
        {
            internal readonly string Id = id, Slot = slot;
            internal readonly string? Source = script;
            internal ViewProcess? Process;

            internal void Suspend()
            {
                var old = Process;
                Process = null;
                if (old != null) _ = old.Retire();
            }
        }

        // Compatibility is a local opt-in for these exact verified bytes. Do not
        // put it in a manifest or change the index schema read by older desktops.
        private string BrowserChoice(string digest) => Path.Combine(directory, digest + ".worker");
        internal string? Runtime(Installation row)
        {
            if (row.pack.view == null || row.digest == null) return null;
            try
            {
                string file = BrowserChoice(row.digest);
                if (File.Exists(file) && new FileInfo(file).Length == 66 &&
                    File.ReadAllText(file) == Wire.Json(row.digest)) return "worker";
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
            return "process";
        }

        internal void SetRuntime(Installation row, string mode)
        {
            if (row.pack.view == null || row.digest == null || mode is not ("process" or "worker"))
                throw new InvalidDataException(UiText.T("插件状态已变化。"));
            var file = BrowserChoice(row.digest);
            if (mode == "worker") WriteSettings(file, row.digest);
            else File.Delete(file);
            Invalidate(row.pack.id);
        }

        internal string Activate(Installation row, string script)
        {
            string id = row.pack.id;
            if (!ReferenceEquals(Find(id), row) || !row.Active || row.pack.view == null || row.digest == null)
                throw new InvalidDataException(UiText.T("插件状态已变化。"));
            var token = Guid.NewGuid().ToString("N");
            var runtime = Runtime(row);
            grants[token] = new(id, row.pack.view, runtime == "process" ? script : null);
            if (runtime == "worker")
                return Wire.Success(new { activated=id, runtime, grant=token, worker=script });
            return Wire.Success(new { activated=id, runtime, grant=token });
        }

        internal void Release(string id, string token, bool suspend = false)
        {
            if (!grants.TryGetValue(token, out var view) || view.Id != id) return;
            view.Suspend();
            if (!suspend && grants.Remove(token)) revoke(token);
        }

        private void Invalidate(string id)
        {
            foreach (var (token, view) in grants)
                if (view.Id == id) Release(id, token);
        }

        internal bool Allows(string token, string permission) =>
            token.Length == 32 && grants.TryGetValue(token, out var view) && view.Process?.Retired != true &&
            Find(view.Id) is { Active:true } row && row.pack.Allows(permission);

        private async Task ObserveExit(string token, ViewGrant view, ViewProcess process, Action<string> notify)
        {
            // Resume on the UI thread. A release, hide, update or replacement
            // detaches its process first, so only an unexpected exit is reported.
            await process.Exit;
            if (view.Process != process) return;
            Release(view.Id, token);
            notify(token);
        }

        internal async Task<string> Render(string id, JsonElement body, Action<string> notify)
        {
            var token = body.Field("grant");
            if (!grants.TryGetValue(token, out var view) || view.Id != id || view.Source == null ||
                !body.TryGetProperty("serial", out var value) || value.ValueKind != JsonValueKind.Number ||
                !value.TryGetInt32(out int serial) || serial <= 0 || !body.TryGetProperty("state", out var state))
                return Wire.Failure(UiText.T("插件状态已变化。"));
            if (view.Process == null)
            {
                view.Process = new ViewProcess(Views, directory, view.Source, view.Slot);
                _ = ObserveExit(token, view, view.Process, notify);
            }
            var current = view.Process;
            try
            {
                var result = await current.Render(serial, state, body.Field("locale"));
                if (current == view.Process && !current.Retired) return Wire.Success(result);
            }
            catch (Exception e)
            {
                // A missing DLL, OS refusal, bad reply or deadline never triggers
                // a retry in the more permissive browser. Contain just this grant.
                System.Diagnostics.Trace.TraceWarning("View {0}: {1} ({2:X})", id, e.GetType().Name, e.HResult);
                if (current == view.Process) Release(id, token);
            }
            return Wire.Failure(UiText.T("脚本运行失败"));
        }
    }

    private void ViewExited(string token)
    {
        if (IsDisposed || Disposing || !ready) return;
        try { if (Web.Source == Page) Web.PostWebMessageAsJson(Wire.Json(new { viewExited=token })); }
        catch (Exception e) when (e is InvalidOperationException or System.Runtime.InteropServices.COMException)
        { /* WebView is closing. Its inspection grant has already been revoked. */ }
    }

    private static async Task RecoverViews(string directory)
    {
        try { await ContainerLease.Recover(directory); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { System.Diagnostics.Trace.TraceWarning("Plugin recovery: {0:X}", e.HResult); }
    }
}
