using Microsoft.Win32.SafeHandles;
using System.ComponentModel;
using System.Diagnostics;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;

[assembly: System.Runtime.Versioning.SupportedOSPlatform("windows")]

namespace HostProbe;

// One ephemeral identity per activated view. The caller retains this object
// after any cleanup failure, including failure after the worker already exited.
internal sealed class Sandbox
{
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int CreateAppContainerProfile(string name, string display, string description,
                                                nint capabilities, uint count, out nint sid);
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int DeleteAppContainerProfile(string name);
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int GetAppContainerFolderPath(string sid, [MarshalAs(UnmanagedType.LPWStr)] out string path);
    [DllImport("userenv", ExactSpelling = true, CharSet = CharSet.Unicode)]
    static extern int DeriveAppContainerSidFromAppContainerName(string name, out nint sid);
    [DllImport("limits", ExactSpelling = true)]
    static extern uint ControllerLevel();
    [DllImport("advapi32")]
    static extern nint FreeSid(nint sid);
    [DllImport("limits", ExactSpelling = true, CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CreateScratch(string path, byte[] descriptor);
    [DllImport("limits", ExactSpelling = true, CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafePipeHandle LocalPipe(string name, byte[] descriptor, out SafePipeHandle client);

    static int cleanedCount;
    internal static int CleanedCount => Volatile.Read(ref cleanedCount);
    const string Prefix = "PhotoMind.Sandbox.";
    internal string Name { get; private init; } = Prefix + Guid.NewGuid().ToString("N");
    string? profile;
    internal static void CheckController()
    {
        uint rid = ControllerLevel();
        Console.Error.WriteLine($"controller_integrity={rid}");
        if (rid < 8192)
            throw new PlatformNotSupportedException(
                "This test needs a standard-user controller. Low integrity cannot manage AppContainers. No fallback.");
    }
    // Survive removal of the disposable compiler cache if the controller dies.
    // run.ps1 starts both controllers at the repository root.
    static readonly string Pending = Path.GetFullPath("archives/studies/process-verification/pending");
    internal string Folder => Path.Join(Pending, Name);
    internal string Image => Path.Join(Folder, "view.exe");
    internal nint Sid { get; private set; }
    bool directory, journal, profileDeleted, directoryDeleted;
    string Record => Folder + ".owner";

    static string Owner(int pid) => $"owned={pid}\n";

    void ObserveProfile()
    {
        int hr = GetAppContainerFolderPath(new SecurityIdentifier(Sid).Value, out var path);
        if (hr != 0) throw new COMException("profile path", hr);
        profile = path;
        VerifyDirectory(path);
    }

    static void VerifyDirectory(string path)
    {
        if ((File.GetAttributes(path) & (FileAttributes.Directory | FileAttributes.ReparsePoint))
            != FileAttributes.Directory) throw new IOException("not a local directory");
    }

    static void VerifyGone(string path)
    {
        try { _ = File.GetAttributes(path); }
        catch (Exception e) when (e is FileNotFoundException or DirectoryNotFoundException) { return; }
        throw new IOException("temporary object still present " + path);
    }

    // The observer receives the exact name from its own trusted helper's stdout,
    // pins both process handles before allowing exit, and checks the durable record.
    // Never enumerate profiles, infer ownership from a prefix, or act on "pending".
    internal static Sandbox Reclaim(string name, Process controller, Process worker)
    {
        if (!controller.HasExited || !worker.HasExited || !name.StartsWith(Prefix, StringComparison.Ordinal) ||
            !Guid.TryParseExact(name[Prefix.Length..], "N", out _))
            throw new InvalidDataException("controller and worker exit required");
        var box = new Sandbox { Name = name };
        VerifyDirectory(Pending);
        VerifyDirectory(box.Folder);
        if (File.GetAttributes(box.Record).HasFlag(FileAttributes.ReparsePoint) ||
            File.ReadAllText(box.Record) != "pending\n" + Owner(controller.Id)) throw new InvalidDataException("not owned");
        int hr = DeriveAppContainerSidFromAppContainerName(name, out var sid);
        if (hr != 0) throw new COMException("read profile id", hr);
        box.Sid = sid;
        box.journal = box.directory = true;
        return box;
    }

    static void CopyChecked(string path, FileSecurity acl, Stream source)
    {
        // Keep the per-identity ACL and byte-for-byte readback. No image-sized
        // managed array is retained or allocated by either pass.
        source.Position = 0;
        using (var file = new FileInfo(path).Create(FileMode.CreateNew, FileSystemRights.Write,
                                                     FileShare.None, 4096, FileOptions.None, acl))
            source.CopyTo(file, 64 * 1024);

        source.Position = 0;
        using var copy = File.OpenRead(path);
        if (copy.Length != source.Length) throw new IOException("fixture length");
        Span<byte> expected = stackalloc byte[8192];
        Span<byte> actual = stackalloc byte[8192];
        int read;
        while ((read = source.Read(expected)) > 0)
        {
            copy.ReadExactly(actual[..read]);
            if (!actual[..read].SequenceEqual(expected[..read])) throw new IOException("fixture bytes");
        }
    }

    internal NamedPipeServerStream Prepare(string name, out SafePipeHandle client, Action? afterCreate)
    {
        var start = Stopwatch.GetTimestamp();
        VerifyDirectory(Directory.CreateDirectory(Pending).FullName);
        using (var marker = new FileStream(Record, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            journal = true;
            marker.Write("pending\n"u8);
            marker.Flush(true);
            int hr = CreateAppContainerProfile(Name, Name, "PhotoMind temporary view test", 0, 0, out nint sid);
            if (hr != 0) throw new COMException("create profile", hr);
            Sid = sid;
            Console.Error.WriteLine($"created={Name}");
            ObserveProfile();
            afterCreate?.Invoke();
            marker.Write(Wire.Utf8.GetBytes(Owner(Environment.ProcessId)));
            marker.Flush(true);
        }
        Console.Error.WriteLine($"owned={Name}");
        using var identity = WindowsIdentity.GetCurrent();
        string user = identity.User!.Value, package = new SecurityIdentifier(Sid).Value;
        var owner = new FileSecurity();
        var readable = new FileSecurity();
        var executable = new FileSecurity();
        string acl = $"D:P(A;;FA;;;{user})";
        owner.SetSecurityDescriptorSddlForm(acl);
        readable.SetSecurityDescriptorSddlForm(acl + $"(A;;FR;;;{package})");
        executable.SetSecurityDescriptorSddlForm(acl + $"(A;;FRFX;;;{package})");
        if (!CreateScratch(Folder, executable.GetSecurityDescriptorBinaryForm())) throw new Win32Exception();
        directory = true;
        using (var fixture = new MemoryStream("yes"u8.ToArray()))
        {
            CopyChecked(Path.Join(Folder, "visible.txt"), readable, fixture);
            CopyChecked(Path.Join(Folder, "private.txt"), owner, fixture);
        }
        using (var image = File.OpenRead(Path.Join(AppContext.BaseDirectory, "worker.exe")))
            CopyChecked(Image, executable, image);
        Console.Error.WriteLine($"prepared={Name} ms={Stopwatch.GetElapsedTime(start).TotalMilliseconds:F3}");
        var server = LocalPipe(@"\\.\pipe\" + name, owner.GetSecurityDescriptorBinaryForm(), out client);
        if (server.IsInvalid) throw new Win32Exception();
        try { return new NamedPipeServerStream(PipeDirection.InOut, true, false, server); }
        catch { server.Dispose(); client.Dispose(); throw; }
    }

    internal async Task Verify(Stream pipe, int pid, CancellationToken token)
    {
        var result = await Wire.Receive(pipe, 12, token);
        if (!result.AsSpan().SequenceEqual(new byte[] {0,0,0,0,5,0,0,0,5,0,0,0}))
            throw new InvalidDataException("sandbox fixture access " + Convert.ToHexString(result));
        Console.Error.WriteLine($"verified={Name} pid={pid} suspended_token=pass job=pass capabilities=0 " +
                                "inherited_pipe=verified no_children=verified visible_read=0 private_read=5 visible_write=5");
    }

    internal void ObserveRecoveredProfile() => ObserveProfile();

    internal void Cleanup(int pid, Action? afterDelete = null)
    {
        var start = Stopwatch.GetTimestamp();
        if (Sid != 0)
        {
            if (!profileDeleted)
            {
                Console.Error.WriteLine($"quiescent={Name} pid={pid}");
                int hr = DeleteAppContainerProfile(Name);
                if (hr != 0) throw new COMException("delete profile " + Name, hr);
                profileDeleted = true;
                afterDelete?.Invoke();
            }
            if (profile != null) VerifyGone(profile);
            Sid = FreeSid(Sid);
            Console.Error.WriteLine($"deleted={Name}");
        }
        if (directory)
        {
            if (!directoryDeleted)
            {
                VerifyDirectory(Folder);
                foreach (string file in new[] { "visible.txt", "private.txt", "view.exe" })
                    File.Delete(Path.Join(Folder, file));
                Directory.Delete(Folder);
                directoryDeleted = true;
            }
            VerifyGone(Folder);
            directory = false;
        }
        if (journal)
        {
            File.Delete(Record);
            VerifyGone(Record);
            journal = false;
            Interlocked.Increment(ref cleanedCount);
            Console.Error.WriteLine($"clean={Name} ms={Stopwatch.GetElapsedTime(start).TotalMilliseconds:F3}");
        }
    }
}
