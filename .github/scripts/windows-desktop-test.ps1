# A fresh GitHub Windows VM runs as an administrator with UAC disabled.
# Exercise the installer, DPAPI and AppContainer with a real user profile.
param(
    [Parameter(Mandatory)][ValidateSet('Native','Upgrade')][string]$Scenario,
    [switch]$Child
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if (!$IsWindows -or $env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Only run on a disposable GitHub-hosted Windows VM'
}
$root = (Resolve-Path "$PSScriptRoot/../..").Path
Set-Location -LiteralPath $root
$log = Join-Path $root ".artifacts/$Scenario.log"
if ($Child) {
    try {
        $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
        if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw 'Expected a standard desktop user'
        }
        $env:USERPROFILE = [Environment]::GetFolderPath('UserProfile')
        $env:LOCALAPPDATA = [Environment]::GetFolderPath('LocalApplicationData')
        $env:APPDATA = [Environment]::GetFolderPath('ApplicationData')
        $env:TMP = $env:TEMP = [IO.Directory]::CreateDirectory("$env:LOCALAPPDATA/Temp").FullName
        if ($Scenario -eq 'Native') {
            & ./.artifacts/view-tests/PhotoMind.ViewChecks.exe *> $log
        } else {
            & ./.venv/Scripts/python.exe -u desktop/check_upgrade.py .artifacts/PhotoMind.Studio-win-Setup.exe --plugins *> $log
        }
    } catch {
        $_ | Out-String | Add-Content -LiteralPath $log
        exit 1
    }
    exit 0
}

$id = 'PMTest' + [Guid]::NewGuid().ToString('N').Substring(0,10)
$password = ConvertTo-SecureString ('Aa!7' + [Guid]::NewGuid().ToString('N')) -AsPlainText -Force
$user = New-LocalUser -Name $id -Password $password
try {
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $user
    icacls.exe $root /grant "*$($user.SID):(OI)(CI)RX" /Q
    icacls.exe "$root/.artifacts" /grant "*$($user.SID):(OI)(CI)M" /Q
    $start = [Diagnostics.ProcessStartInfo]::new([Environment]::ProcessPath)
    $start.WorkingDirectory = $root
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.UserName = $id
    $start.Domain = $env:COMPUTERNAME
    $start.Password = $password
    $start.LoadUserProfile = $true
    $start.Environment.Clear()
    foreach ($key in 'SystemRoot','WINDIR','COMSPEC','SystemDrive','COMPUTERNAME','PATH','PATHEXT',
        'ProgramFiles','ProgramFiles(x86)','ProgramData','GITHUB_ACTIONS','RUNNER_ENVIRONMENT',
        'DOTNET_ROOT','DOTNET_ROLL_FORWARD','DOTNET_CLI_TELEMETRY_OPTOUT','IMPASTO_LIVE','PYTHONUTF8') {
        $value = [Environment]::GetEnvironmentVariable($key)
        if ($value) { $start.Environment[$key] = $value }
    }
    foreach ($arg in '-NoProfile','-NonInteractive','-File',$PSCommandPath,'-Scenario',$Scenario,'-Child') {
        $start.ArgumentList.Add($arg)
    }
    $p = [Diagnostics.Process]::Start($start)
    # Report progress even if the hosted runner hits its job timeout.
    $sent = 0
    do {
        $done = $p.WaitForExit(10000)
        if (Test-Path -LiteralPath $log) {
            $lines = @(Get-Content -LiteralPath $log -Encoding utf8)
            while ($sent -lt $lines.Count) { $lines[$sent++] }
        }
    } until ($done)
    if ($p.ExitCode) { throw "Desktop test failed ($($p.ExitCode))" }
} finally {
    Remove-LocalUser -SID $user.SID
    $password.Dispose()
}
