# Only disposable outputs belong here. Never infer disposability from age or file size.
[CmdletBinding(SupportsShouldProcess)]
param(
    [switch]$Apply,
    [ValidatePattern('\A[A-Za-z0-9][A-Za-z0-9_-]*\z')]
    [string]$CacheName
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if ($PSBoundParameters.ContainsKey('CacheName')) {
    # Only one direct child of the disposable work area. Never expand globs.
    $candidates = @(".artifacts/cache/$CacheName")
} else {
    $candidates = @('.artifacts/cache', '.pytest_cache', '.ruff_cache', 'desktop/bin', 'desktop/obj')
    foreach ($folder in 'benchmarks','desktop','examples','python/impasto','scripts','tests') {
        $candidates += "$folder/__pycache__"
    }
}
foreach ($relative in $candidates) {
    $path = Join-Path $root $relative
    if (!(Test-Path -LiteralPath $path)) { continue }
    $item = Get-Item -Force -LiteralPath $path
    if (!$item.PSIsContainer -or $item.FullName -ne [IO.Path]::GetFullPath($path)) {
        throw "Unexpected cache path: $path"
    }
    for ($p = $item.FullName; $p -ne $root; $p = Split-Path -Parent $p) {
        if ((Get-Item -Force -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing linked path: $p"
        }
    }
    $files = @(Get-ChildItem -LiteralPath $item.FullName -Recurse -Force)
    if ($files | Where-Object { $_.Name -eq '.git' } | Select-Object -First 1) {
        throw "Git worktree found under $path. Remove it with Git or select another -CacheName."
    }
    if ($files | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint } | Select-Object -First 1) {
        throw "Refusing linked cache content: $path"
    }
    $bytes = ($files | Where-Object { !$_.PSIsContainer } | Measure-Object Length -Sum).Sum
    [pscustomobject]@{ Path = $relative; Bytes = [long]$bytes }
    if ($Apply -and $PSCmdlet.ShouldProcess($item.FullName, 'Remove generated cache')) {
        Remove-Item -LiteralPath $item.FullName -Recurse -Force
    }
}
