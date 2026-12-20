# Preview one proposed retouch, check a deliberately narrow guard, then apply to a copy.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$tool = Join-Path $root '.venv\Scripts\impasto.exe'
if (-not (Test-Path -LiteralPath $tool)) { $tool = 'impasto' }
$stamp = [guid]::NewGuid().ToString('N').Substring(0, 8)
$trials = [System.IO.Directory]::CreateDirectory((Join-Path $root '.artifacts\guard-eye'))
$folder = New-Item -ItemType Directory -Path (Join-Path $trials.FullName $stamp)
$file = Join-Path $folder.FullName 'eye.impasto'
$preview = Join-Path $folder.FullName 'proposal.png'
$path = Join-Path $folder.FullName 'changes.json'
$actual = Join-Path $folder.FullName 'edited.png'
Copy-Item -LiteralPath (Join-Path $root 'gallery\summer.impasto') -Destination $file
$sha = (Get-FileHash -LiteralPath $file).Hash
$found = & $tool probe $file 756 701 | ConvertFrom-Json
$dot = ($found.tested | Where-Object { $_.changed -and $_.kind -eq 'stroke' }).id
$ids = @(($found.tested | Where-Object changed).id)
if ($ids.Length -ne 2 -or $found.next) { throw 'Expected exactly two marks' }
@{
    base = $found.revision
    label = 'Retouch near eye'
    actions = @(
        @{ op='update'; ids=$dot; size=18; color='#fff0ad' }
        @{ op='transform'; ids=$ids; translate=@(-21, 9) }
    )
} | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $path -Encoding utf8
$proof = & $tool preview-edit $file $preview --box 610 600 905 829 --input $path | ConvertFrom-Json
if ($LASTEXITCODE -or $proof.changes.outside -ne 0) { throw 'Unexpected preview' }
if ((Get-FileHash -LiteralPath $file).Hash -ne $sha) { throw 'Preview wrote to disk' }
$errorLog = Join-Path $folder.FullName 'guard.json'
# Native command errors are expected only for this call.
$ErrorActionPreference = 'Continue'
& $tool apply $file --within 746 686 782 730 --input $path 2> $errorLog
$code = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($code -ne 3 -or -not (Select-String -LiteralPath $errorLog -Pattern '273 pixels')) {
    throw 'Expected a conflict from the narrow crop'
}
if ((Get-FileHash -LiteralPath $file).Hash -ne $sha) { throw 'Rejected edit was saved' }
$done = & $tool apply $file --within 610 600 905 829 --input $path | ConvertFrom-Json
if ($LASTEXITCODE -or $done.changes.count -ne 1179) { throw 'Valid edit failed' }
& $tool preview $file $actual --box 610 600 905 829 | Out-Null
if ($LASTEXITCODE -or (Get-FileHash -LiteralPath $preview).Hash -ne (Get-FileHash -LiteralPath $actual).Hash) {
    throw 'Preview and final edit differ'
}
$done.changes
Write-Output "Verified preview and final pixels in $($folder.FullName)"
