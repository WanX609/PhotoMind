using System.Diagnostics;
using System.Text.Json;

namespace HostProbe;

internal static partial class Checks
{
    const int Lost = 91;
    sealed record Ready(int Controller, int Worker, string Name);

    // Only the disposable helper exits. stdin is a barrier so the test can pin
    // the *original* live process handles before simulating loss of the owner.
    internal static async Task<int> DisposableController()
    {
        if (!Console.IsInputRedirected || !Console.IsOutputRedirected) return 2;
        using var input = new StreamReader(Console.OpenStandardInput());
        if (await input.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10)) != "begin") return 2;
        Sandbox.CheckController();
        using var job = new Budget(64, 192);
        await using var view = new ViewProcess(job, Child.Sandbox, Fixtures.Status) { Mode = SandboxMode.Hold };
        await view.Render(Fixtures.Editor(1));
        if (!view.Verified || view.Name == null) return 3;
        Console.WriteLine(JsonSerializer.Serialize(new Ready(Environment.ProcessId, view.Pid, view.Name)));
        Console.Out.Flush();
        if (await input.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10)) != "disconnect") return 5;
        view.DisconnectHoldFixture();
        Console.WriteLine("disconnected");
        Console.Out.Flush();
        if (await input.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10)) == "observing")
            Environment.Exit(Lost); // no Dispose, finally or profile cleanup
        return 4;
    }

    static async Task ControllerLoss()
    {
        var info = new ProcessStartInfo(Environment.ProcessPath ?? throw new InvalidOperationException()) {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardOutput = true,
            ArgumentList = { typeof(Program).Assembly.Location, "controller-fixture" }
        };
        using var controller = Process.Start(info) ?? throw new InvalidOperationException("controller");
        var elapsed = Stopwatch.StartNew();
        await controller.StandardInput.WriteLineAsync("begin");
        string? line = await controller.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10));
        var ticket = JsonSerializer.Deserialize<Ready>(line ?? "") ?? throw new InvalidDataException();
        using var worker = Process.GetProcessById(ticket.Worker);
        _ = worker.SafeHandle;
        Check(ticket.Controller == controller.Id && !controller.HasExited && !worker.HasExited,
              "observer holds live controller and worker");
        await controller.StandardInput.WriteLineAsync("disconnect");
        var ack = await controller.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(5));
        Check(ack == "disconnected" && !worker.WaitForExit(200) && !controller.HasExited,
              "closing the pipe alone leaves the 30 s fixture alive");
        bool onTime = false;
        Sandbox? owned = null;
        try
        {
            await controller.StandardInput.WriteLineAsync("observing");
            await controller.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(10));
            onTime = worker.WaitForExit(5000) && elapsed.Elapsed < TimeSpan.FromSeconds(25);
        }
        finally
        {
            // A timeout still fails the run. Reap only the pinned, signaled
            // processes, including a late natural exit of the bounded fixture.
            if (!controller.WaitForExit(12000) || !worker.WaitForExit(32000))
                throw new TimeoutException($"exit unconfirmed, retained {ticket.Name}");
            if (controller.ExitCode == Lost)
            {
                owned = Sandbox.Reclaim(ticket.Name, controller, worker);
                try { owned.ObserveRecoveredProfile(); }
                finally { owned.Cleanup(worker.Id); }
            }
        }
        Check(onTime && controller.ExitCode == Lost && worker.ExitCode != 44,
              $"job closed on controller loss, worker exit={worker.ExitCode} elapsed_ms={elapsed.ElapsedMilliseconds}");
        Check(owned?.Sid == 0, "observer confirmed owned profile removal");
    }
}
