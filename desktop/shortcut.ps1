# Create a per-user shortcut for the built folder. Leave existing unrelated links untouched.
[CmdletBinding()]
param([switch]$SideBySide, [switch]$Portable)

$ErrorActionPreference = 'Stop'
$dist = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\dist')).Path
$package = if ($Portable) { 'PhotoMind-Portable' } elseif ($SideBySide) { 'PhotoMind-0.11' } else { 'PhotoMind' }
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$target = Join-Path $desktop 'PhotoMind.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($target)
# Allow a checkout to be opened through a renamed junction. Only recognize a
# shortcut from this checkout or its exact target, never an unrelated install.
$root = Get-Item -LiteralPath (Split-Path -Parent $dist)
$locations = @($dist)
if ($root.LinkType -eq 'Junction') {
    $locations += Join-Path ($root.Target | Select-Object -First 1) 'dist'
}
$appPaths = foreach ($location in $locations) {
    foreach ($build in 'PhotoMind','PhotoMind-0.11','PhotoMind-Portable') {
        Join-Path $location "$build\PhotoMind.exe"
    }
}
if ((Test-Path -LiteralPath $target) -and ($link.TargetPath -notin $appPaths -or $link.Arguments)) {
    throw "There is already a different shortcut at $target"
}
$folder = Join-Path $dist $package
if ($Portable -and !(Test-Path -LiteralPath $folder)) {
    # Only bootstrap an empty location. The updater replaces current/ in future.
    $zip = Join-Path $dist 'Releases\PhotoMind.Studio-win-Portable.zip'
    $feed = Join-Path $dist 'Releases\releases.win.json'
    if (!(Test-Path -LiteralPath $feed -PathType Leaf)) { throw 'Build a release first' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zip, $folder)
    # Only local builds without a publisher need a sibling feed.
    if (!(Test-Path -LiteralPath (Join-Path $folder 'current\UpdateSource.txt') -PathType Leaf)) {
        Set-Content -LiteralPath (Join-Path $folder 'PhotoMind.channel') -Value '../Releases' -Encoding ascii
    }
}
if ($Portable -and !(Test-Path -LiteralPath (Join-Path $folder 'current\sq.version'))) {
    throw 'Portable directory is incomplete; no files have been replaced.'
}
$exe = (Get-Item -LiteralPath (Join-Path $folder 'PhotoMind.exe')).FullName
$link.TargetPath = $exe
$link.WorkingDirectory = $folder
$link.IconLocation = "$exe,0"
$link.Description = 'PhotoMind'
$link.Save()
$verified = $shell.CreateShortcut($target)
if ($verified.TargetPath -ne $exe -or $verified.WorkingDirectory -ne $folder -or $verified.Arguments) {
    throw 'Unexpected desktop shortcut target'
}
Write-Output "$target -> $exe"
