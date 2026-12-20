using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    // Retain the resizable system frame and its snap, system menu and keyboard
    // behavior. Let the WebView's tab strip occupy just the old caption area.
    private const int NcCalcSize=0x83, NcHitTest=0x84, HitCaption=2, HitTop=12;
    private const int RedrawClient=0x0300; // WVR_REDRAW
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
            // A maximize/restore reflows the entire browser. Do not preserve
            // obsolete pixels at the previous size. During edge drags retain
            // them until the next coalesced browser update.
            m.Result=m.WParam!=IntPtr.Zero && !sizing ? new IntPtr(RedrawClient) : IntPtr.Zero;
            return;
        }
        base.WndProc(ref m);
        if (m.Msg==NcHitTest && m.Result==HitCaption && WindowState==FormWindowState.Normal &&
            (short)(m.LParam.ToInt64()>>16)<Bounds.Top+4)
            m.Result=HitTop;
    }

    // Avoid queuing many competing surface sizes while dragging a border.
    // Always flush the final size, including keyboard sizing and Snap.
    private const int FrameMs=16;
    private readonly System.Windows.Forms.Timer resizeTimer=new(){Interval=FrameMs};
    private bool sizing;
    private long lastFrame;

    private void FitBrowser()
    {
        resizeTimer.Stop();
        if (WindowState==FormWindowState.Minimized || ClientSize.IsEmpty ||
            browser.IsDisposed || browser.Size==ClientSize) return;
        lastFrame=Stopwatch.GetTimestamp();
        browser.Bounds=ClientRectangle;
    }

    protected override void OnResizeBegin(EventArgs e)
    {
        sizing=true;
        base.OnResizeBegin(e);
    }

    protected override void OnResizeEnd(EventArgs e)
    {
        sizing=false;
        FitBrowser();
        base.OnResizeEnd(e);
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        if (ready) SetBrowserIdle(idleView);
        if (WindowState==FormWindowState.Minimized) return;
        bool value=WindowState==FormWindowState.Maximized;
        if (browser?.Parent==this)
        {
            if (!sizing || value || maximized || Stopwatch.GetElapsedTime(lastFrame).TotalMilliseconds>=FrameMs)
                FitBrowser();
            else if (!resizeTimer.Enabled) resizeTimer.Start();
        }
        if (maximized==value) return;
        maximized=value;
        if (ready && !IsDisposed && !Disposing)
            Web.PostWebMessageAsJson(value?"""{"maximized":true}""":"""{"maximized":false}""");
    }

    private bool WindowCommand(string message)
    {
        // Newly exposed strips should match the selected UI palette while the
        // browser is producing the first frame at a larger size.
        if (message.Length==15 && message.StartsWith("\"frame:#",StringComparison.Ordinal) && message.EndsWith('"') &&
            int.TryParse(message.AsSpan(8,6),System.Globalization.NumberStyles.AllowHexSpecifier,null,out int rgb))
        {
            var color=Color.FromArgb(255,Color.FromArgb(rgb));
            if (BackColor!=color || browser.DefaultBackgroundColor!=color) BackColor=browser.DefaultBackgroundColor=color;
            return true;
        }
        switch (message)
        {
            case "\"browsingIdle\"": SetBrowserIdle(true);break;
            case "\"browsingActive\"": SetBrowserIdle(false);break;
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
