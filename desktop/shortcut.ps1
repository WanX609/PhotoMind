# Create a per-user shortcut for the built folder. Leave existing unrelated links untouched.
[CmdletBinding()]
param([switch]$SideBySide)

$ErrorActionPreference = 'Stop'
$dist = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\dist')).Path
$package = if ($SideBySide) { 'PhotoMind-0.11' } else { 'PhotoMind' }
$folder = (Resolve-Path -LiteralPath (Join-Path $dist $package)).Path
$exe = (Get-Item -LiteralPath (Join-Path $folder 'PhotoMind.exe')).FullName
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$target = Join-Path $desktop 'PhotoMind.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($target)
$appPaths = @((Join-Path $dist 'PhotoMind\PhotoMind.exe'),(Join-Path $dist 'PhotoMind-0.11\PhotoMind.exe'))
if ((Test-Path -LiteralPath $target) -and ($link.TargetPath -notin $appPaths -or $link.Arguments)) {
    throw "There is already a different shortcut at $target"
}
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
