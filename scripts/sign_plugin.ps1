#requires -Version 7.2
# The desktop and build tooling use the same pinned public key. Verification
# can run on any build machine without access to the publisher's account.
[CmdletBinding(DefaultParameterSetName='Sign')]
param(
    [Parameter(Mandatory,ParameterSetName='New')][switch]$NewPublisher,
    [Parameter(Mandatory,ParameterSetName='Sign')][string]$Package,
    [Parameter(ParameterSetName='Sign')][switch]$Verify,
    [string]$KeyFile=(Join-Path $env:LOCALAPPDATA 'PhotoMindPublisher/extension-signing.dpapi')
)
$ErrorActionPreference='Stop'
$scope=[System.Security.Cryptography.DataProtectionScope]::CurrentUser
$key=[System.Security.Cryptography.ECDsa]::Create([System.Security.Cryptography.ECCurve+NamedCurves]::nistP256)
$raw=$null
try {
    if ($NewPublisher) {
        $raw=$key.ExportPkcs8PrivateKey()
        $encrypted=[System.Security.Cryptography.ProtectedData]::Protect($raw,$null,$scope)
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($KeyFile)))
        $output=[IO.File]::Open($KeyFile,[IO.FileMode]::CreateNew)
        try { $output.Write($encrypted) } finally { $output.Dispose() }
        [Convert]::ToBase64String($key.ExportSubjectPublicKeyInfo())
        return
    }
    $source=[IO.File]::ReadAllText((Join-Path $PSScriptRoot '../desktop/PluginPackage.cs'))
    $public=[Regex]::Match($source,'\bconst string PublicKey\s*=\s*"([^"]+)"').Groups[1].Value
    if (!$public) { throw 'No pinned publisher key in host' }
    $doc=[System.Text.Json.JsonDocument]::Parse([IO.File]::ReadAllText($Package))
    $payload=$doc.RootElement.GetProperty('package')
    if ($payload.GetProperty('manifest').GetProperty('id').GetString() -cnotmatch '^photomind\.') {
        throw 'Only sign a reviewed publisher package'
    }
    # Use the exact bytes consumed by PhotoMind's GetRawText().
    $body=$payload.GetRawText()
    $bytes=[Text.Encoding]::UTF8.GetBytes($body)
    $hash=[System.Security.Cryptography.HashAlgorithmName]::SHA256
    $read=0
    if ($Verify) {
        $key.ImportSubjectPublicKeyInfo([Convert]::FromBase64String($public),[ref]$read)
        $sig=[Convert]::FromBase64String($doc.RootElement.GetProperty('signature').GetString())
        if (!$key.VerifyData($bytes,$sig,$hash)) { throw 'Unverified publisher signature' }
        return
    }
    $raw=[System.Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($KeyFile),$null,$scope)
    $key.ImportPkcs8PrivateKey($raw,[ref]$read)
    if ([Convert]::ToBase64String($key.ExportSubjectPublicKeyInfo()) -cne $public) {
        throw 'Publisher does not match this host'
    }
    $sig=$key.SignData($bytes,$hash)
    $signed='{"package":'+$body+',"signature":"'+[Convert]::ToBase64String($sig)+'"}'
    if ([Text.Encoding]::UTF8.GetByteCount($signed)+1 -gt 256KB) { throw 'Package too large' }
    [IO.File]::WriteAllText($Package,$signed+"`n",[Text.UTF8Encoding]::new($false))
} finally {
    if ($raw) { [Array]::Clear($raw) }
    if ($doc) { $doc.Dispose() }
    $key.Dispose()
}
