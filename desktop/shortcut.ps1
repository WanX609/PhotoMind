# Create a per-user shortcut for the built folder. Leave existing unrelated links untouched.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$folder = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\dist\PhotoMind')).Path
$exe = (Get-Item -LiteralPath (Join-Path $folder 'PhotoMind.exe')).FullName
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$target = Join-Path $desktop 'PhotoMind.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($target)
if ((Test-Path -LiteralPath $target) -and ($link.TargetPath -ne $exe -or $link.Arguments)) {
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
