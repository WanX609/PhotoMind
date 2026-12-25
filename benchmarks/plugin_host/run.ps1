#requires -Version 7.2
[CmdletBinding()]
param(
    [ValidateSet('test', 'bench', 'cpu', 'build', 'sandbox')][string]$Mode = 'test',
    [switch]$Fetch,
    [switch]$Record
)
$ErrorActionPreference = 'Stop'
if (![OperatingSystem]::IsWindowsVersionAtLeast(10) -or
    [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64') {
    throw 'Windows 10 or newer, x64 required'
}
$root = (Resolve-Path -LiteralPath "$PSScriptRoot/../..").Path
$cache = (New-Item -ItemType Directory -Force -Path "$root/.artifacts/cache/pm-host-limits").FullName
$inputs = @{
    'quickjs-amalgam.zip' = @('https://github.com/quickjs-ng/quickjs/releases/download/v0.19.0/quickjs-amalgam.zip',
        '755A7A2F1C432402E31D7B7E903BE09CE30D73A3BE6ED4C9F219E1C0621946C7')
    'jint.4.18.2.nupkg' = @('https://api.nuget.org/v3-flatcontainer/jint/4.18.2/jint.4.18.2.nupkg',
        '1AD6890EF2D325277006FBC90DE0448C6AB13F8632F20DADDF70E57AD5D9759A')
    'acornima.1.9.1.nupkg' = @('https://api.nuget.org/v3-flatcontainer/acornima/1.9.1/acornima.1.9.1.nupkg',
        '1730CFD80F2CF080AE08E660CF416C344237031A40D1084F8AECF5C89A38955B')
}
if ($Mode -eq 'sandbox') {
    # Same pinned publisher, previous version, only needed by the replacement test.
    $inputs['collaboration-2.0.0.pmpack'] = @(
        'https://raw.githubusercontent.com/WanX609/PhotoMind/267de6601926c79a9b2f58d5b7d908d4a0346586/plugins/photomind.collaboration.pmpack',
        '1DD80ACC800EF4473832640350043B24EE17C1E4FC3A50EAD5E5FA294E54F700')
}
foreach ($name in $inputs.Keys) {
    $target = Join-Path $cache $name
    if (!(Test-Path -LiteralPath $target) -and $Fetch) {
        Invoke-WebRequest -Uri $inputs[$name][0] -OutFile $target -TimeoutSec 90
    }
    if (!(Test-Path -LiteralPath $target)) { throw "Missing $name. Use -Fetch for the initial restore." }
    if ((Get-FileHash -LiteralPath $target).Hash -ne $inputs[$name][1]) { throw "Unexpected digest for $name" }
}

# The SDK and the VS developer shell also modify PATH and toolchain variables.
# Restore the calling session even on a failed restore or an early build return.
$original = [Environment]::GetEnvironmentVariables('Process')
Push-Location -LiteralPath $cache
try {
    $env:APPDATA = "$cache/home/AppData/Roaming"
    $env:LOCALAPPDATA = "$cache/home/AppData/Local"
    $env:DOTNET_CLI_HOME = "$cache/home"
    $env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
    $env:DOTNET_NOLOGO = '1'
    $env:DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE = '1'
    $env:NUGET_PACKAGES = "$cache/packages"
    $project = "$PSScriptRoot/HostProbe.csproj"
    $out = "$cache/bin"
    $dotnet = (Get-Command dotnet.exe -CommandType Application | Select-Object -First 1).Source
    & $dotnet restore $project --source $cache --artifacts-path "$cache/artifacts" --configfile "$root/desktop/NuGet.Config"
    if ($LASTEXITCODE) { throw 'Offline restore failed' }
    & $dotnet build $project -c Release --artifacts-path "$cache/artifacts" --no-restore --output $out --disable-build-servers
    if ($LASTEXITCODE) { throw 'Controller build failed' }

    $finder = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $vs = & $finder -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (!$vs) { throw 'MSVC x64 required' }
    & "$vs/Common7/Tools/Launch-VsDevShell.ps1" -Arch amd64 -HostArch amd64 -SkipAutomaticLocation -NoLogo
    Expand-Archive -LiteralPath "$cache/quickjs-amalgam.zip" -DestinationPath "$cache/qjs" -Force
    $qjs = 'quickjs-0.19.0.obj'
    # Rebuild the translation unit with this compiler and the verified archive.
    cl.exe /nologo /std:c11 /O2 /MT /experimental:c11atomics /DNDEBUG /D_CRT_SECURE_NO_WARNINGS /c qjs/quickjs-amalgam.c "/Fo:$qjs"
    if ($LASTEXITCODE) { throw 'QuickJS build failed' }
    cl.exe /nologo /std:c11 /O2 /MT /W4 /WX /LD "$PSScriptRoot/limits.c" advapi32.lib "/Fe:$out/limits.dll"
    if ($LASTEXITCODE) { throw 'Job wrapper build failed' }
    cl.exe /nologo /std:c11 /O2 /MT /W3 /WX /Iqjs "$PSScriptRoot/worker.c" $qjs "/Fe:$out/worker.exe"
    if ($LASTEXITCODE) { throw 'QuickJS worker build failed' }
    if ($Mode -eq 'build') { return }
    if ($Mode -in 'test','sandbox') {
        foreach ($id in 'Collaboration', 'Shortcuts') {
            $file = "$root/plugins/photomind.$($id.ToLowerInvariant()).pmpack"
            & "$root/scripts/sign_plugin.ps1" -Package $file -Verify
            Write-Host "Verified $id $((Get-FileHash -LiteralPath $file).Hash)"
        }
    }
    if ($Mode -eq 'sandbox') {
        & "$root/scripts/sign_plugin.ps1" -Package "$cache/collaboration-2.0.0.pmpack" -Verify
        Write-Host "Verified Collaboration 2.0.0 $($inputs['collaboration-2.0.0.pmpack'][1])"
    }
    Set-Location -LiteralPath $root
    if ($Record -or $Mode -eq 'sandbox') {
        $archive = if ($Record) {
            (New-Item -ItemType Directory -Force -Path "$root/archives/studies/process-verification/results").FullName
        } else { $cache }
        $stamp = Get-Date -AsUTC -Format 'yyyyMMdd-HHmmss-fff'
        $diagnostics = "$archive/$stamp-$Mode.stderr.txt"
        if ($Mode -ne 'bench') {
            $path = "$archive/$stamp-$Mode.txt"
            & $dotnet "$out/HostProbe.dll" $Mode 2> $diagnostics | Tee-Object -FilePath $path
        } else {
            $path = "$archive/$stamp-measurements.json"
            & $dotnet "$out/HostProbe.dll" bench > $path 2> $diagnostics
        }
        $exitCode = $LASTEXITCODE
        if ($Record) { Set-Content -LiteralPath "$archive/$stamp-$Mode.exit.txt" -Value $exitCode }
        if ($exitCode) { throw "Probe failed ($exitCode). See $diagnostics" }
        if ($Mode -eq 'sandbox') {
            $summary = & "$PSScriptRoot/verify.ps1" -Events $diagnostics `
                -Pending "$root/archives/studies/process-verification/pending"
            $summary | ConvertTo-Json -Compress | Tee-Object -FilePath "$archive/$stamp-$Mode.audit.json"
        }
        if ($Record) { Write-Output $path }
    } else {
        & $dotnet "$out/HostProbe.dll" $Mode
    }
    if ($LASTEXITCODE) { throw "Probe failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
    foreach ($name in [Environment]::GetEnvironmentVariables('Process').Keys) {
        if (!$original.ContainsKey($name)) {
            [Environment]::SetEnvironmentVariable($name, [NullString]::Value, 'Process')
        }
    }
    foreach ($entry in $original.GetEnumerator()) {
        if ([Environment]::GetEnvironmentVariable($entry.Key) -cne $entry.Value) {
            [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
        }
    }
}
