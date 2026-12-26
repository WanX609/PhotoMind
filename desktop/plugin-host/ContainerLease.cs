using Microsoft.Win32.SafeHandles;
using System.ComponentModel;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;

namespace PhotoMind.Isolation;

// Each view owns a fresh zero-capability AppContainer. The journal lives in the
// user's desktop profile, never the versioned installation, a .pmpack or a project.
internal sealed class ContainerLease(string root)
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
    [DefaultDllImportSearchPaths(DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32)]
    [DllImport(ViewJob.Library, ExactSpelling = true)]
    static extern uint ControllerLevel();
    [DllImport("advapi32")]
    static extern nint FreeSid(nint sid);
    [DefaultDllImportSearchPaths(DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32)]
    [DllImport(ViewJob.Library, ExactSpelling = true, CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CreateScratch(string path, byte[] descriptor);
    [DefaultDllImportSearchPaths(DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32)]
    [DllImport(ViewJob.Library, ExactSpelling = true, CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafePipeHandle LocalPipe(string name, byte[] descriptor, out SafePipeHandle client);

    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFile(string path, uint access, FileShare share, nint security,
                                            FileMode mode, uint flags, nint template);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool SetFileInformationByHandle(SafeFileHandle file, int kind, ref byte info, uint size);

    const string Prefix = "PhotoMind.View.";
    readonly string directory = Path.GetFullPath(Path.Combine(root, "plugin-host-v1"));
    string name = Prefix + Guid.NewGuid().ToString("N");
    string Record => Folder + ".lease";
    internal string Folder => Path.Combine(directory, name);
    internal string Image => Path.Combine(Folder, "view.exe");
    // The desktop apphost and dotnet.exe have different long-path manifests.
    // Native calls must work without a machine-wide LongPathsEnabled policy.
    static string NativePath(string full) => full.StartsWith(@"\\?\", StringComparison.Ordinal) ? full
        : full.StartsWith(@"\\", StringComparison.Ordinal) ? @"\\?\UNC\" + full[2..] : @"\\?\" + full;
    internal string NativeImage => NativePath(Image);
    internal nint Sid { get; private set; }
    FileStream? lease;
    bool owned, scratch;
    byte[] fingerprint = [];
    static Stream Worker() => typeof(ContainerLease).Assembly.GetManifestResourceStream("PhotoMind.View.exe")
        ?? throw new InvalidDataException("Missing view worker");

    // A new installation must be able to identify the *previous* executable.
    // Hash the embedded image only once per desktop, without retaining its bytes.
    static readonly Lazy<byte[]> workerId = new(() =>
    {
        using var source = Worker();
        return [.. BitConverter.GetBytes(source.Length), .. SHA256.HashData(source)];
    });

    // An opaque, current-user sealed intent. No operation ever takes paths,
    // process IDs or AppContainer names from a plugin, project or journal payload.
    byte[] Purpose => Encoding.UTF8.GetBytes("PhotoMind.View.v1\0" + directory.ToUpperInvariant() + "\0" + name);

    static void CheckDirectory(string path)
    {
        if ((File.GetAttributes(path) & (FileAttributes.Directory | FileAttributes.ReparsePoint))
            != FileAttributes.Directory) throw new IOException("Invalid isolation directory");
    }

    static bool Exists(string path)
    {
        try { File.GetAttributes(path); return true; }
        catch (Exception e) when (e is FileNotFoundException or DirectoryNotFoundException) { return false; }
    }

    internal static async Task Recover(string root)
    {
        var pending = Path.Combine(root, "plugin-host-v1");
        if (!Directory.Exists(pending)) return;
        // Never wait for an active controller's lock. A failed delete leaves its
        // authenticated intent behind for a later attempt, including after upgrades.
        CheckDirectory(root);
        CheckDirectory(pending);
        foreach (var path in Directory.EnumerateFiles(pending, Prefix + "*.lease"))
        {
            string id = Path.GetFileNameWithoutExtension(path);
            if (!id.StartsWith(Prefix, StringComparison.Ordinal) ||
                !Guid.TryParseExact(id.AsSpan(Prefix.Length), "N", out var stamp) ||
                id != Prefix + stamp.ToString("N")) continue;
            var box = new ContainerLease(root) { name = id };
            try
            {
                if (File.GetAttributes(box.Record).HasFlag(FileAttributes.ReparsePoint)) continue;
                using var file = new FileStream(box.Record, FileMode.Open, FileAccess.Read, FileShare.None);
                if (file.Length is < 1 or > 4096) continue;
                byte[] data = new byte[file.Length];
                file.ReadExactly(data);
                box.fingerprint = ProtectedData.Unprotect(data, box.Purpose, DataProtectionScope.CurrentUser);
                if (box.fingerprint.Length != sizeof(long) + SHA256.HashSizeInBytes) continue;
                box.scratch = true;
                box.lease = file;
                box.owned = true;
                await box.Cleanup();
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or CryptographicException)
            {
                // Includes active leases and untrusted or incomplete records.
            }
        }
    }

    internal void Reserve()
    {
        if (!OperatingSystem.IsWindowsVersionAtLeast(10, 0, 19041) || ControllerLevel() < 8192)
            throw new PlatformNotSupportedException("AppContainer or Windows ICU unavailable");
        CheckDirectory(Directory.CreateDirectory(Path.GetDirectoryName(directory)!).FullName);
        CheckDirectory(Directory.CreateDirectory(directory).FullName);
        fingerprint = workerId.Value;
        var data = ProtectedData.Protect(fingerprint, Purpose, DataProtectionScope.CurrentUser);
        lease = new FileStream(Record, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        lease.Write(data);
        lease.Flush(true);
    }

    void Register()
    {
        Reserve();
        // The lock spans registration, process lifetime and all cleanup attempts.
        // A crash even inside CreateAppContainerProfile leaves a recoverable intent.
        int hr = CreateAppContainerProfile(name, name, "PhotoMind plugin view", 0, 0, out nint sid);
        if (hr != 0) throw new COMException("create profile", hr);
        Sid = sid;
        owned = true;
    }

    static void CopyChecked(string path, FileSecurity acl, Stream source)
    {
        // Keep the per-identity ACL and byte-for-byte readback. No image-sized
        // managed array is retained or allocated by either pass.
        source.Position = 0;
        using (var file = new FileInfo(path).Create(FileMode.CreateNew,
                   FileSystemRights.Write | FileSystemRights.Delete, FileShare.None, 4096, FileOptions.None, acl))
        {
            try
            {
                source.CopyTo(file, 64 * 1024);
                file.Flush();
            }
            catch
            {
                // Still holding the exclusive creation handle. A full disk should
                // not leave a partial executable that no journal could authenticate.
                DeleteOnClose(file.SafeFileHandle);
                throw;
            }
        }

        source.Position = 0;
        using var copy = File.OpenRead(path);
        if (copy.Length != source.Length) throw new IOException("worker length");
        Span<byte> expected = stackalloc byte[8192];
        Span<byte> actual = stackalloc byte[8192];
        int read;
        while ((read = source.Read(expected)) > 0)
        {
            copy.ReadExactly(actual[..read]);
            if (!actual[..read].SequenceEqual(expected[..read])) throw new IOException("worker bytes");
        }
    }

    internal NamedPipeServerStream Prepare(out SafePipeHandle client)
    {
        Register();
        using var identity = WindowsIdentity.GetCurrent();
        var owner = new FileSecurity();
        var executable = new FileSecurity();
        string acl = $"D:P(A;;FA;;;{identity.User!.Value})";
        owner.SetSecurityDescriptorSddlForm(acl);
        executable.SetSecurityDescriptorSddlForm(acl + $"(A;;FRFX;;;{new SecurityIdentifier(Sid).Value})");
        if (!CreateScratch(NativePath(Folder), executable.GetSecurityDescriptorBinaryForm())) throw new Win32Exception();
        scratch = true;
        using (var image = Worker()) CopyChecked(NativeImage, executable, image);
        var server = LocalPipe(@"\\.\pipe\" + name, owner.GetSecurityDescriptorBinaryForm(), out client);
        if (server.IsInvalid) { client.Dispose(); server.Dispose(); throw new Win32Exception(); }
        // LocalPipe has already opened and connected both endpoints.
        try { return new NamedPipeServerStream(PipeDirection.InOut, isAsync:true, isConnected:true, server); }
        catch { server.Dispose(); client.Dispose(); throw; }
    }

    void RemoveImage()
    {
        // Do not follow links, erase replacements, or delete anything else in this folder.
        CheckDirectory(Folder);
        if (Directory.EnumerateFileSystemEntries(Folder).Any(path => path != Image))
            throw new IOException("Unexpected isolation folder entry");
        if (!Exists(Image)) return;
        const uint ReadAndDelete = 0x80000000 | 0x10000, OpenReparsePoint = 0x00200000;
        if (File.GetAttributes(Image).HasFlag(FileAttributes.ReparsePoint)) throw new IOException("Linked worker");
        using var handle = CreateFile(NativeImage, ReadAndDelete, FileShare.Read, 0, FileMode.Open, OpenReparsePoint, 0);
        if (handle.IsInvalid) throw new Win32Exception();
        using var file = new FileStream(handle, FileAccess.Read);
        if (file.Length != BitConverter.ToInt64(fingerprint) ||
            !SHA256.HashData(file).AsSpan().SequenceEqual(fingerprint.AsSpan(sizeof(long))))
            throw new IOException("Unexpected worker content");
        // Delete the verified open file. A mapped image may still be draining on
        // controller loss. Keep the intent if Windows does not allow deletion yet.
        DeleteOnClose(handle);
    }

    static void DeleteOnClose(SafeFileHandle handle)
    {
        const int FileDispositionInfo = 4;
        byte delete = 1;
        if (!SetFileInformationByHandle(handle, FileDispositionInfo, ref delete, 1)) throw new Win32Exception();
    }

    void ReleaseProfile()
    {
        if (Sid == 0)
        {
            int error = DeriveAppContainerSidFromAppContainerName(name, out nint sid);
            if (error != 0) throw new COMException("derive profile", error);
            Sid = sid;
        }
        int lookup = GetAppContainerFolderPath(new SecurityIdentifier(Sid).Value, out var path);
        const int NotFound = unchecked((int)0x80070002);
        if (lookup == NotFound) return; // before creation or after an interrupted cleanup
        if (lookup != 0) throw new COMException("find profile", lookup);
        int hr = DeleteAppContainerProfile(name);
        if (hr != 0) throw new COMException("delete profile", hr);
        if (Exists(path) || GetAppContainerFolderPath(new SecurityIdentifier(Sid).Value, out _) != NotFound)
            throw new IOException("View profile still present");
    }

    void Reclaim()
    {
        // A torn copy, foreign file or held image must never keep a system
        // identity alive. Each subsequent pass also accepts an absent profile.
        ReleaseProfile();
        CheckDirectory(Path.GetDirectoryName(directory)!);
        CheckDirectory(directory);
        if (scratch && Exists(Folder))
        {
            RemoveImage();
            Directory.Delete(Folder);
        }
    }

    // Call only after exit has been confirmed. If that proof is unavailable
    // the controller keeps the lock until its job closes at shutdown.
    internal async Task Cleanup()
    {
        if (lease == null) return;
        bool done = !owned;
        try
        {
            for (int i = 0; !done; i++)
            {
                try { Reclaim(); done = true; }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException or COMException or Win32Exception)
                {
                    if (i == 3)
                    {
                        System.Diagnostics.Trace.TraceWarning("View recovery deferred: {0:X}", e.HResult);
                        break;
                    }
                    await Task.Delay(50 << i).ConfigureAwait(false);
                }
            }
        }
        finally
        {
            if (Sid != 0) Sid = FreeSid(Sid);
            lease.Dispose();
            lease = null;
            if (done) File.Delete(Record);
        }
    }
}
