# Build only for Windows desktop. Nothing is compiled, restored, or downloaded on activation.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$dest = [IO.Path]::GetFullPath($OutputDirectory)
$null = [IO.Directory]::CreateDirectory($dest)
$archive = $env:PHOTOMIND_QUICKJS_ARCHIVE
$sha256 = '755A7A2F1C432402E31D7B7E903BE09CE30D73A3BE6ED4C9F219E1C0621946C7'
if (!$archive) {
    $archive = Join-Path $dest 'quickjs-0.19.0.zip'
    if (!(Test-Path -LiteralPath $archive) -or (Get-FileHash -LiteralPath $archive).Hash -ne $sha256) {
        Invoke-WebRequest 'https://github.com/quickjs-ng/quickjs/releases/download/v0.19.0/quickjs-amalgam.zip' -OutFile $archive
    }
}
if ((Get-FileHash -LiteralPath $archive).Hash -ne $sha256) { throw 'Unverified QuickJS-NG archive' }
$archive = (Resolve-Path -LiteralPath $archive).Path
$finder = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $finder -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'MSVC x64 with the Windows SDK is required to build the desktop plugin host.' }
& "$vs/Common7/Tools/Launch-VsDevShell.ps1" -Arch amd64 -HostArch amd64 -SkipAutomaticLocation -NoLogo
Push-Location -LiteralPath $dest
try {
    $common = @('/nologo', '/std:c11', '/O2', '/MT', '/guard:cf', '/DNDEBUG')
    $obj = 'quickjs-0.19.0.obj'
    $key = "$sha256-$env:VCToolsVersion-$env:WindowsSDKVersion-$((Get-FileHash -LiteralPath $PSCommandPath).Hash)"
    if (!(Test-Path -LiteralPath $obj) -or !(Test-Path -LiteralPath 'qjs.key') -or
        (Get-Content -LiteralPath 'qjs.key' -Raw) -ne $key) {
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, "$dest/qjs", $true)
        cl.exe @common /experimental:c11atomics /D_CRT_SECURE_NO_WARNINGS /c qjs/quickjs-amalgam.c "/Fo:$obj"
        if ($LASTEXITCODE) { throw 'QuickJS build failed' }
        [IO.File]::WriteAllText("$dest/qjs.key", $key)
    }
    cl.exe @common /W4 /WX /LD "$PSScriptRoot/limits.c" advapi32.lib /Fe:PhotoMind.Isolation.dll /link /guard:cf /Brepro
    if ($LASTEXITCODE) { throw 'Plugin launch boundary build failed' }
    cl.exe @common /W3 /WX /Iqjs "$PSScriptRoot/worker.c" $obj icu.lib /Fe:PhotoMind.View.exe /link /guard:cf /Brepro
    if ($LASTEXITCODE) { throw 'Isolated plugin worker build failed' }
} finally {
    Pop-Location
}
