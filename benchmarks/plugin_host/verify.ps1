#requires -Version 7.2
# Audit the controller's records independently. Never enumerate or delete other runs.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Events,
    [Parameter(Mandatory)][string]$Pending
)
$ErrorActionPreference = 'Stop'
if (!(Test-Path -LiteralPath $Pending -PathType Container) -or
    (Get-Item -LiteralPath $Pending -Force).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
    throw "Invalid ownership directory: $Pending"
}
$states = @{}
$rounds = @{}
$remaining = 0
$controllers = $expected = 0
$verified = $rejected = $interrupted = 0
foreach ($line in Get-Content -LiteralPath $Events) {
    if ($expected) { throw "Unexpected event after completion: $line" }
    if ($line -cmatch '^profiles_cleaned=([1-9]\d*)$') { $expected = [int]$Matches[1]; continue }
    if ($line -cmatch '^controller_integrity=(\d+)$' -and [int]$Matches[1] -ge 8192) {
        $controllers++
        continue
    }
    if ($line -cmatch '^round=([1-4]) views=(1|6) kind=(QuickJS|Sandbox)$') {
        if ($rounds.ContainsKey($line) -or $remaining -ne 0) { throw "Invalid measurement group: $line" }
        $rounds[$line] = $true
        if ($Matches[3] -eq 'Sandbox') { $remaining = [int]$Matches[2] }
        continue
    }
    if ($line -cnotmatch '^([a-z_]+)=(PhotoMind\.Sandbox\.[0-9a-f]{32})( .*)?$') {
        throw "Unrecognized diagnostic: $line"
    }
    $verb, $name, $detail = $Matches[1], $Matches[2], [string]$Matches[3]
    $last = $states[$name]
    switch -CaseSensitive ($verb) {
        'created' { $ok = !$last }
        'owned' { $ok = $last -eq 'created' }
        'prepared' { $ok = $last -eq 'owned' }
        'verified' {
            $ok = $last -eq 'prepared' -and $detail -cmatch (
                '^ pid=([1-9]\d*) suspended_token=pass job=pass capabilities=0 inherited_pipe=verified ' +
                'no_children=verified visible_read=0 private_read=5 visible_write=5$')
            $verb = 'worker:' + $Matches[1]
            if ($rounds.Count) { $remaining-- }
            $verified++
        }
        'launch_rejected' {
            $ok = $last -eq 'prepared' -and $detail -ceq ' win32=1816'
            $rejected++
        }
        'quiescent' {
            # A deliberately interrupted ownership write has no process.
            if ($last -eq 'created') { $interrupted++ }
            $ok = $detail -cmatch '^ pid=(\d+)$' -and (
                ($last -in 'created', 'launch_rejected' -and $Matches[1] -eq '0') -or
                $last -eq ('worker:' + $Matches[1]))
        }
        'deleted' { $ok = $last -eq 'quiescent' }
        'clean' {
            $ok = $last -eq 'deleted' -and !(Test-Path -LiteralPath "$Pending/$name") -and
                !(Test-Path -LiteralPath "$Pending/$name.owner")
        }
        default { throw "Unknown event: $line" }
    }
    if (!$ok) { throw "Invalid transition after '$last': $line" }
    $states[$name] = $verb
}
if ($rounds.Count -ne 16 -or $remaining -ne 0 -or $expected -ne $states.Count -or
    $controllers -ne 2 -or !$verified -or $rejected -ne 3 -or $interrupted -ne 1 -or
    @($states.Values | Where-Object { $_ -ne 'clean' }).Count -gt 0) {
    throw "Incomplete isolation run, retain the log and ownership records at $Pending"
}
[pscustomobject]@{ identities=$states.Count; verified=$verified; rejected=$rejected; interrupted=$interrupted }
