using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private static bool TestScreenPixels =>
        Environment.GetEnvironmentVariable("PHOTOMIND_TEST_SCREEN_PIXELS")=="1";
    private static int TestTransitions =>
        int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_TRANSITIONS"),out int n)
            && n is >=2 and <=96 && n%2==0?n:0;
    private WindowTransition? measuredTransition;
    [DllImport("user32.dll",EntryPoint="SendMessageW")]
    private static extern IntPtr SendSystemMessage(IntPtr window,int message,IntPtr command,IntPtr arg);

    // Restricted to a disposable --self-test window. Exercise the real HWND and
    // WebView, without taking over the mouse or moving any user windows.
    private async Task<string> ResizeCheck(string mode)
    {
        var screen=Screen.FromControl(this).WorkingArea;
        var small=new Size(Math.Max(MinimumSize.Width,screen.Width*57/100),
            Math.Max(MinimumSize.Height,screen.Height*62/100));
        if (mode=="initial")
        {
            WindowState=FormWindowState.Normal;
            Bounds=new Rectangle(screen.X+10,screen.Y+10,small.Width,small.Height);
            await Web.CallDevToolsProtocolMethodAsync("Performance.enable","{}");
            return Wire.Success(new { screen.Width,screen.Height, DeviceDpi,
                samples=TestTransitions==0?6:TestTransitions });
        }
        if(mode is "beginPixels" or "endPixels")
        {
            // An origin near (0,0) hides child-window displacement on maximize.
            if(mode=="beginPixels")
                Location=new Point(screen.X+Math.Max(0,(screen.Width-Width)/2),
                    screen.Y+Math.Max(0,(screen.Height-Height)/2));
            if(TestScreenPixels) TopMost=mode=="beginPixels";
            return Wire.Success(true);
        }
        if (mode=="compact")
        {
            Size=MinimumSize;
            return Wire.Success(true);
        }
        if (mode=="minimize")
        {
            // Leave the WebView callback before changing state. A hidden
            // page cannot be responsible for scheduling its own restore.
            await Task.Yield();
            var current=WindowState;
            try
            {
                ChangeWindowState(FormWindowState.Minimized);
                if (WindowState!=FormWindowState.Minimized) return Wire.Failure("Window not minimized");
                await Task.Delay(750);
            }
            finally
            {
                if (!IsDisposed && !Disposing) ChangeWindowState(current);
            }
            return Wire.Success(true);
        }
        if (mode=="frame")
            return Wire.Success(new { ClientSize.Width, ClientSize.Height, exact=BrowserAligned(),
                browser.Left,browser.Top,browser.DeviceDpi,browser.ZoomFactor,caption=measuredCaption,
                offset=PointToClient(browser.PointToScreen(Point.Empty)).ToString(),
                background=ColorTranslator.ToHtml(BackColor) });
        if (mode is not ("drag" or "toggle" or "system")) return Wire.Failure("Unknown resize scenario");

        async Task<Dictionary<string,double>> Metrics()
        {
            using var doc=JsonDocument.Parse(await Web.CallDevToolsProtocolMethodAsync("Performance.getMetrics","{}"));
            return doc.RootElement.GetProperty("metrics").EnumerateArray().ToDictionary(
                entry=>entry.GetProperty("name").GetString()!,entry=>entry.GetProperty("value").GetDouble());
        }
        var baseline=await Metrics();
        var times=new List<double>();
        var transitions=new List<WindowTransition>();
        var timer=Stopwatch.StartNew();
        if (mode=="drag")
        {
            // At 1024 px, 94% is below the 990 px minimum. Exercise a real
            // size change even on a small virtual desktop. The drag returns
            // to the original bounds before any screen sampling.
            int dx=Math.Max(128,screen.Width*94/100-small.Width);
            int dy=Math.Max(80,screen.Height*92/100-small.Height);
            OnResizeBegin(EventArgs.Empty);
            try
            {
                await Task.Run(async ()=>
                {
                    const int count=180, duration=1800;
                    for (int i=1;i<=count;i++)
                    {
                        double remaining=i*duration/count-timer.Elapsed.TotalMilliseconds;
                        if (remaining>1) await Task.Delay((int)remaining);
                        // Keep the same trajectory if a slow frame causes us to miss a deadline.
                        i=Math.Clamp((int)(timer.Elapsed.TotalMilliseconds*count/duration),i,count);
                        double fraction=1-Math.Abs(i*2.0/count-1);
                        var next=new Size(small.Width+(int)(fraction*dx),
                            small.Height+(int)(fraction*dy));
                        var start=timer.Elapsed.TotalMilliseconds;
                        await InvokeAsync(()=>{ Size=next; });
                        times.Add(timer.Elapsed.TotalMilliseconds-start);
                    }
                });
            }
            finally { OnResizeEnd(EventArgs.Empty); }
        }
        else
        {
            int count=mode=="system"?6:TestTransitions==0?6:TestTransitions;
            for (int i=0;i<count;i++)
            {
                var target=i%2==0?FormWindowState.Maximized:FormWindowState.Normal;
                WindowTransition sample;
                if (mode=="system")
                {
                    // Double-clicks and the system menu use WM_SYSCOMMAND.
                    // Only address this disposable window, never global input.
                    measuredTransition=null;
                    var command=i%2==0?MaximizeCommand:RestoreCommand;
                    SendSystemMessage(Handle,SysCommand,(IntPtr)command,IntPtr.Zero);
                    if (measuredTransition==null) return Wire.Failure("Missing system command");
                    sample=measuredTransition;
                }
                else sample=ChangeWindowState(target);
                if (WindowState!=target) return Wire.Failure("Window state did not change");
                transitions.Add(sample);
                times.Add(sample.nativeMs);
                await Task.Delay(230);
            }
        }
        var end=await Metrics();
        double Change(string key,int scale=1)=>Math.Round((end[key]-baseline[key])*scale,1);
        times.Sort();
        return Wire.Success(new { transitions, requests=times.Count, nativeP95=Math.Round(times[(times.Count-1)*95/100],1),
            nativeMax=Math.Round(times[^1],1), layouts=Change("LayoutCount"), styles=Change("RecalcStyleCount"),
            layoutMs=Change("LayoutDuration",1000), styleMs=Change("RecalcStyleDuration",1000),
            taskMs=Change("TaskDuration",1000) });
    }

    [DllImport("user32.dll")]
    private static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")]
    private static extern IntPtr GetAncestor(IntPtr hwnd, uint flags);

    private bool BrowserAligned()=>browser.Bounds==ClientRectangle &&
        browser.RectangleToScreen(browser.ClientRectangle)==RectangleToScreen(ClientRectangle);

    // Test-only. Read the desktop BEFORE asking Chromium for a preview: producing
    // a preview can itself flush a pending frame. Never store desktop screenshots.
    private async Task<string> CheckPixels(JsonElement body)
    {
        var size=ClientSize;
        var origin=PointToScreen(Point.Empty);
        int margin=(int)Math.Round(16*DeviceDpi/96.0);
        int center=body.GetProperty("center").GetInt32();
        if(center<margin || center>=size.Height-margin) return Wire.Failure("Prompt outside viewport");
        Point[] points=[new(margin,margin),new(size.Width-margin,margin),
            new(margin,size.Height-margin),new(size.Width-margin,size.Height-margin),new(size.Width/2,center)];
        int[] expected=[0xe42971,0x12ce73,0x284de9,0xffae12,0x8b36da];
        static bool Match(Color c,int rgb) => Math.Abs(c.R-(rgb>>16))<25 &&
            Math.Abs(c.G-((rgb>>8)&255))<25 && Math.Abs(c.B-(rgb&255))<25;
        bool screen=TestScreenPixels;
        int attempts=0;
        var watch=Stopwatch.StartNew();
        while(true)
        {
            attempts++;
            if(!BrowserAligned() || ClientSize!=size || PointToScreen(Point.Empty)!=origin)
                return Wire.Failure($"Host moved during pixel check: {ClientRectangle}, {browser.Bounds}");
            int bad=-1;
            if(screen)
            {
                using var patch=new Bitmap(1,1);
                using var graphics=Graphics.FromImage(patch);
                for(int i=0;i<points.Length;i++)
                {
                    var p=PointToScreen(points[i]);
                    if(GetAncestor(WindowFromPoint(p),2)!=Handle)
                    {
                        if(watch.ElapsedMilliseconds>=750)
                            return Wire.Failure($"Screen probe {i} occluded or desktop inactive");
                        bad=i;
                        break;
                    }
                    graphics.CopyFromScreen(p,Point.Empty,patch.Size);
                    if(!Match(patch.GetPixel(0,0),expected[i])){bad=i;break;}
                }
            }
            if(bad<0 || watch.ElapsedMilliseconds>=750)
            {
                long? presentedMs=screen && bad<0?watch.ElapsedMilliseconds:null;
                using var data=new MemoryStream();
                await Web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,data);
                data.Position=0;
                using var preview=new Bitmap(data);
                // Chromium rounds fractional CSS pixels at non-integral DPI.
                int mismatch=Math.Abs(preview.Width-size.Width)>1 || Math.Abs(preview.Height-size.Height)>1?5:-1;
                for(int i=0;i<points.Length && mismatch<0;i++)
                    if(!Match(preview.GetPixel(points[i].X,points[i].Y),expected[i])) mismatch=i;
                if(bad<0 && mismatch<0)
                    return Wire.Success(new {attempts,ms=watch.ElapsedMilliseconds,screen,presentedMs});
                if(watch.ElapsedMilliseconds>=750)
                {
                    File.WriteAllBytes(Path.Combine(profile,"resize-failure.png"),data.ToArray());
                    return Wire.Failure($"Frame mismatch: screen={bad}, preview={mismatch}, previewSize={preview.Size}, client={size}, dpi={DeviceDpi}");
                }
            }
            await Task.Delay(16);
        }
    }
}
