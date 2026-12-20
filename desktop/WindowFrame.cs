using System.Runtime.InteropServices;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // Retain the resizable system frame and its snap, system menu and keyboard
    // behavior. Let the WebView's tab strip occupy just the old caption area.
    private const int NcCalcSize=0x83, NcHitTest=0x84, HitCaption=2, HitTop=12;
    private bool maximized;
    private string WindowFile=>Path.Combine(check?workspace:profile,"window.json");
    private sealed record Placement(int left,int top,int width,int height,bool full);

    private void ApplyPlacement()
    {
        try
        {
            var saved=JsonSerializer.Deserialize<Placement>(File.ReadAllBytes(WindowFile));
            if (saved is not {width:>0 and <100000,height:>0 and <100000,
                left:>-100000 and <100000,top:>-100000 and <100000}) return;
            var rect=new Rectangle(saved.left,saved.top,saved.width,saved.height);
            // Retain the sightline after undocking a monitor or changing scale.
            var monitor=Screen.FromRectangle(rect).WorkingArea;
            int w=Math.Max(MinimumSize.Width,Math.Min(rect.Width,monitor.Width));
            int h=Math.Max(MinimumSize.Height,Math.Min(rect.Height,monitor.Height));
            WindowState=FormWindowState.Normal;
            StartPosition=FormStartPosition.Manual;
            Bounds=new Rectangle(Math.Clamp(rect.Left,monitor.Left,Math.Max(monitor.Left,monitor.Right-w)),
                Math.Clamp(rect.Top,monitor.Top,Math.Max(monitor.Top,monitor.Bottom-h)),w,h);
            if (saved.full) WindowState=FormWindowState.Maximized;
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
    }

    private void StorePlacement()
    {
        var r=WindowState==FormWindowState.Normal?Bounds:RestoreBounds;
        if (r.Width<1 || r.Height<1) return;
        try { WriteSettings(WindowFile,new Placement(r.Left,r.Top,r.Width,r.Height,maximized)); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg==NcCalcSize && m.LParam!=IntPtr.Zero)
        {
            // RECT is also the first member of NCCALCSIZE_PARAMS. Windows already
            // accounts for DPI and the invisible maximized border on the left.
            int left=Marshal.ReadInt32(m.LParam), top=Marshal.ReadInt32(m.LParam,4);
            base.WndProc(ref m);
            int edge=Math.Max(0,Marshal.ReadInt32(m.LParam)-left);
            Marshal.WriteInt32(m.LParam,4,top+(WindowState==FormWindowState.Maximized?edge:Math.Min(edge,4)));
            m.Result=IntPtr.Zero;
            return;
        }
        base.WndProc(ref m);
        if (m.Msg==NcHitTest && m.Result==HitCaption && WindowState==FormWindowState.Normal &&
            (short)(m.LParam.ToInt64()>>16)<Bounds.Top+4)
            m.Result=HitTop;
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        if (WindowState==FormWindowState.Minimized) return;
        bool value=WindowState==FormWindowState.Maximized;
        if (maximized==value) return;
        maximized=value;
        if (ready && !IsDisposed && !Disposing)
            Web.PostWebMessageAsJson(value?"""{"maximized":true}""":"""{"maximized":false}""");
    }

    private bool WindowCommand(string message)
    {
        switch (message)
        {
            case "\"minimize\"": WindowState=FormWindowState.Minimized; break;
            case "\"maximize\"":
                WindowState=WindowState==FormWindowState.Maximized?FormWindowState.Normal:FormWindowState.Maximized;
                break;
            case "\"close\"": BeginInvoke(Close); break;
            case "\"quitConfirmed\"":
                if (painting==null) { approvedClose=true; BeginInvoke(Close); }
                break;
            default: return false;
        }
        return true;
    }
}
