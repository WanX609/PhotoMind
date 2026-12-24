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
    [DllImport("user32.dll")]
    private static extern bool IsZoomed(IntPtr window);
    private const int SysCommand=0x0112, MaximizeCommand=0xf030, RestoreCommand=0xf120;
    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentThread();
    [DllImport("kernel32.dll")]
    private static extern bool GetThreadTimes(IntPtr thread,out long created,out long exited,
        out long kernel,out long user);
    private bool maximized;
    // Collect timings only during a caption command. No polling, global hooks
    // or WebView round trips. The gap is an interval, not an attribution to DWM.
    private sealed class WindowTransition
    {
        // Thread time is coarse. Use it only for long native calls.
        private static long? CpuTicks()=>GetThreadTimes(GetCurrentThread(),out _,out _,out var k,out var u)?k+u:null;
        private readonly long? cpu=CpuTicks();
        private readonly TimeSpan paused=GC.GetTotalPauseDuration();
        internal readonly long start=Stopwatch.GetTimestamp();
        public long started { get; }=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        public double nativeMs { get; set; }
        public double? afterCalcMs { get; set; }
        public int? nextMessage { get; set; }
        public double? threadMs { get; private set; }
        public double? gcPauseMs { get; private set; }
        public double positionMs { get; set; }
        public double browserMs { get; set; }
        internal long calcEnd;
        internal static double Since(long tick)=>Math.Round(Stopwatch.GetElapsedTime(tick).TotalMilliseconds,2);
        internal void Complete()
        {
            nativeMs=Since(start);
            if (nativeMs<100) return;
            if (CpuTicks()-cpu is long ticks) threadMs=Math.Round(ticks/10000d,2);
            gcPauseMs=Math.Round((GC.GetTotalPauseDuration()-paused).TotalMilliseconds,2);
        }
    }
    private WindowTransition? transition;

    private WindowTransition ChangeWindowState(FormWindowState state,long requested=0)
    {
        var sample=transition=new WindowTransition();
        try { WindowState=state; }
        finally { FinishTransition(sample,requested); }
        return sample;
    }

    private void FinishTransition(WindowTransition sample,long requested=0)
    {
        transition=null;
        sample.Complete();
        double queueMs=requested==0?0:Stopwatch.GetElapsedTime(requested,sample.start).TotalMilliseconds;
        if (check)
        {
            if (requested!=0) measuredCaption=new { queueMs=Math.Round(queueMs,2), window=sample };
            else measuredTransition=sample;
        }
        if (queueMs+sample.nativeMs>=100)
            RecordDiagnostic(FormattableString.Invariant($"window.{WindowState} queue={queueMs:F1} native={sample.nativeMs:F1} afterCalc={sample.afterCalcMs:F1} position={sample.positionMs:F1} browser={sample.browserMs:F1} thread={sample.threadMs:F1} gc={sample.gcPauseMs:F1} ms next=0x{sample.nextMessage:X}"));
    }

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
        const int PositionChanged=0x0047;
        var sample=transition;
        // Double-clicking the title strip and using the system menu bypass
        // the WebView caption buttons. Leave those operations with Windows.
        if (m.Msg==SysCommand && sample==null && (m.WParam.ToInt64()&0xfff0) is MaximizeCommand or RestoreCommand)
        {
            sample=transition=new WindowTransition();
            try { base.WndProc(ref m); }
            finally { FinishTransition(sample); }
            return;
        }
        if (sample is {calcEnd:>0,afterCalcMs:null})
        {
            sample.afterCalcMs=WindowTransition.Since(sample.calcEnd);
            sample.nextMessage=m.Msg;
        }
        if (m.Msg==NcCalcSize && m.LParam!=IntPtr.Zero)
        {
            // RECT is also the first member of NCCALCSIZE_PARAMS. Windows already
            // accounts for DPI and the invisible maximized border on the left.
            int left=Marshal.ReadInt32(m.LParam), top=Marshal.ReadInt32(m.LParam,4);
            base.WndProc(ref m);
            int edge=Math.Max(0,Marshal.ReadInt32(m.LParam)-left);
            // WM_NCCALCSIZE precedes WM_SIZE. WinForms can still report the
            // previous state here, clipping the tab strip on maximize and
            // reserving a phantom top border on restore. Query the HWND.
            Marshal.WriteInt32(m.LParam,4,top+(IsZoomed(m.HWnd)?edge:Math.Min(edge,4)));
            // A maximize/restore reflows the entire browser. Do not preserve
            // obsolete pixels at the previous size. During edge drags retain
            // them until the next coalesced browser update.
            m.Result=m.WParam!=IntPtr.Zero && !sizing ? new IntPtr(RedrawClient) : IntPtr.Zero;
            if (sample is {calcEnd:0}) sample.calcEnd=Stopwatch.GetTimestamp();
            return;
        }
        if (m.Msg==PositionChanged)
        {
            long start=sample==null?0:Stopwatch.GetTimestamp();
            base.WndProc(ref m);
            // WM_SIZE runs inside the native position change. Windows can still
            // move child HWNDs after that layout, without another resize.
            if (!sizing && browser?.Parent==this) FitBrowser();
            if (sample!=null) sample.positionMs+=WindowTransition.Since(start);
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
        if (IsDisposed || Disposing || WindowState==FormWindowState.Minimized ||
            ClientSize.Width<=0 || ClientSize.Height<=0 ||
            browser.IsDisposed || browser.Bounds==ClientRectangle) return;
        var start=lastFrame=Stopwatch.GetTimestamp();
        browser.Bounds=ClientRectangle;
        if (transition!=null) transition.browserMs+=WindowTransition.Since(start);
    }

    protected override void OnResizeBegin(EventArgs e)
    {
        sizing=true;
        base.OnResizeBegin(e);
    }

    protected override void OnResizeEnd(EventArgs e)
    {
        sizing=false;
        base.OnResizeEnd(e);
        FitBrowser();
    }

    protected override void OnDpiChanged(DpiChangedEventArgs e)
    {
        base.OnDpiChanged(e);
        if (browser?.Parent==this) FitBrowser();
    }

    private bool browserMinimized;

    // WebView2's child window doesn't receive the form's minimize/restore
    // messages. Sync visibility so the page and view workers can sleep.
    private void SetMinimized(bool minimized)
    {
        if (browserMinimized==minimized || browser?.Parent!=this || browser.IsDisposed || Disposing) return;
        browserMinimized=minimized;
        browser.Visible=!minimized;
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        if (ready) SetBrowserIdle(idleView);
        if (WindowState==FormWindowState.Minimized)
        {
            SetMinimized(true);
            return;
        }
        bool value=WindowState==FormWindowState.Maximized;
        if (browser?.Parent==this)
        {
            if (!sizing || value || maximized || Stopwatch.GetElapsedTime(lastFrame).TotalMilliseconds>=FrameMs)
                FitBrowser();
            else if (!resizeTimer.Enabled) resizeTimer.Start();
        }
        SetMinimized(false);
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
            case "\"minimize\"":
            case "\"maximize\"":
                // Return from WebMessageReceived before resizing the WebView
                // itself. Resolve the target in order, including rapid clicks.
                long requested=Stopwatch.GetTimestamp();
                BeginInvoke(()=>
                {
                    if (Disposing || IsDisposed) return;
                    var state=message=="\"minimize\""?FormWindowState.Minimized:
                        WindowState==FormWindowState.Maximized?FormWindowState.Normal:FormWindowState.Maximized;
                    ChangeWindowState(state,requested);
                });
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
