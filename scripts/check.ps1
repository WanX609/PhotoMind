# Run from a checkout with an installed .venv.
[CmdletBinding()]
param(
    [switch]$Benchmarks,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$savedEnvironment = @{}
foreach ($name in @('VIRTUAL_ENV', 'PATH', 'RUSTUP_HOME', 'CARGO_HOME', 'PYO3_PYTHON',
                    'PYTHONUTF8', 'CARGO_NET_OFFLINE', 'PIP_NO_INDEX', 'RAYON_NUM_THREADS', 'IMPASTO_LIVE')) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
Push-Location -LiteralPath $root
try {
    $env:VIRTUAL_ENV = Join-Path $root '.venv'
    $bin = Join-Path $env:VIRTUAL_ENV 'Scripts'
    $env:PATH = "$bin;$env:PATH"
    if (Test-Path -LiteralPath '.tools/cargo/bin/cargo.exe') {
        $env:RUSTUP_HOME = Join-Path $root '.tools/rustup'
        $env:CARGO_HOME = Join-Path $root '.tools/cargo'
        $env:PATH = "$env:CARGO_HOME\bin;$env:PATH"
    }
    $env:PYO3_PYTHON = Join-Path $bin 'python.exe'
    if (-not (Test-Path -LiteralPath $env:PYO3_PYTHON)) {
        throw 'Create .venv and install the dev extra as described in docs/START.md.'
    }
    # PyO3's test executable links to the base interpreter DLL on Windows.
    # venv/Scripts holds the launcher only.
    if ($env:OS -eq 'Windows_NT') {
        $basePython = & $env:PYO3_PYTHON -c 'import sys; print(sys.base_prefix)'
        $env:PATH = "$bin;$basePython;$env:PATH"
    }
    $env:PYTHONUTF8 = '1'
    $env:IMPASTO_LIVE = '0'
    if ($Offline) {
        $env:CARGO_NET_OFFLINE = 'true'
        $env:PIP_NO_INDEX = '1'
    }
    if (-not $env:RAYON_NUM_THREADS) { $env:RAYON_NUM_THREADS = '8' }
    function Invoke-CheckedProgram([string]$Program, [string[]]$Arguments) {
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "$Program failed with exit code $LASTEXITCODE"
        }
    }
    Invoke-CheckedProgram 'cargo' @('fmt', '--check')
    Invoke-CheckedProgram 'cargo' @('clippy','--locked','--all-targets','--','-D','warnings')
    Invoke-CheckedProgram 'cargo' @('test','--locked')
    Invoke-CheckedProgram 'maturin' @('develop','--release','--locked')
    $sources = @('benchmarks','desktop','examples','python','scripts','tests')
    Invoke-CheckedProgram 'ruff' (@('format','--check') + $sources)
    Invoke-CheckedProgram 'ruff' (@('check') + $sources)
    Invoke-CheckedProgram $env:PYO3_PYTHON @('-m','pytest','-q')
    # Desktop state machines use only Node's built-in test runner. Keep
    # this optional so a headless engine checkout needs no JS toolchain.
    $node = Get-Command -Name node -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($node -and [int](& $node.Source -p "process.versions.node.split('.')[0]") -ge 18) {
        $tests = Get-ChildItem -LiteralPath 'tests' -File -Filter '*.mjs'
        Invoke-CheckedProgram $node.Source (@('--test') + $tests.FullName)
    } else {
        Write-Host 'Skipped desktop JavaScript tests (Node.js 18+ not found).'
    }
    Invoke-CheckedProgram $env:PYO3_PYTHON @('benchmarks/gallery.py')
    Invoke-CheckedProgram $env:PYO3_PYTHON @('examples/retouch.py')
    Invoke-CheckedProgram $env:PYO3_PYTHON @('examples/trace_eye.py')
    & (Join-Path $root 'examples/try_eye.ps1')
    foreach ($id in 'c', 'd', 'e') {
        Invoke-CheckedProgram $env:PYO3_PYTHON @(
            'benchmarks/workflow.py', "experiments/projects/forest/forest-$id.impasto",
            '--png', "experiments/finals/forest/forest-$id.png"
        )
    }
    if ($Benchmarks) {
        Invoke-CheckedProgram 'cargo' @('test','--release','--locked','--','--ignored')
        Invoke-CheckedProgram $env:PYO3_PYTHON @('benchmarks/run.py','--rounds','3')
        Invoke-CheckedProgram $env:PYO3_PYTHON @('benchmarks/handoff.py','--rounds','3')
        Invoke-CheckedProgram $env:PYO3_PYTHON @('benchmarks/transfer.py','--rounds','3')
    }
} finally {
    foreach ($item in $savedEnvironment.GetEnumerator()) {
        # PowerShell otherwise marshals a missing value as an empty string.
        if ($null -eq $item.Value) {
            [Environment]::SetEnvironmentVariable($item.Key, [NullString]::Value, 'Process')
        } else {
            [Environment]::SetEnvironmentVariable($item.Key, $item.Value, 'Process')
        }
    }
    Pop-Location
}
