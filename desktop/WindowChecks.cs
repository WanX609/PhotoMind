using System.Diagnostics;
using System.Text.Json;

namespace PhotoMind;

internal sealed partial class MainForm
{
    private static int TestTransitions =>
        int.TryParse(Environment.GetEnvironmentVariable("PHOTOMIND_TEST_TRANSITIONS"),out int n)
            && n is >=2 and <=96 && n%2==0?n:0;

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
            return Wire.Success(new { screen.Width,screen.Height, DeviceDpi });
        }
        if (mode=="compact")
        {
            Size=MinimumSize;
            return Wire.Success(true);
        }
        if (mode=="frame")
            return Wire.Success(new { ClientSize.Width, ClientSize.Height, exact=browser.Size==ClientSize,
                background=ColorTranslator.ToHtml(BackColor) });
        if (mode is not ("drag" or "toggle")) return Wire.Failure("Unknown resize scenario");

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
                        var next=new Size(small.Width+(int)(fraction*(screen.Width*94/100-small.Width)),
                            small.Height+(int)(fraction*(screen.Height*92/100-small.Height)));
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
            int count=TestTransitions==0?6:TestTransitions;
            for (int i=0;i<count;i++)
            {
                var target=i%2==0?FormWindowState.Maximized:FormWindowState.Normal;
                var sample=ChangeWindowState(target);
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
}
