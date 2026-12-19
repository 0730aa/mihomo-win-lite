# Run only on a trusted Windows signing host. Private keys stay in their provider.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InputZip,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9A-Fa-f]{64}$')]
    [string]$InputSha256,

    [Parameter(Mandatory = $true)]
    [string]$OutputZip,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9A-Fa-f]{40}$')]
    [string]$CertificateThumbprint,

    [Parameter(Mandatory = $true)]
    [string]$SignTool,

    [uri]$TimestampUrl = 'http://timestamp.digicert.com',

    # Set explicitly only if the publisher accepts signing the unchanged upstream core.
    [switch]$SignBundledCore
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-SignTool {
    param([string[]]$ToolArguments)
    & $script:Tool @ToolArguments
    if ($LASTEXITCODE -ne 0) {
        throw ('SignTool failed with exit code ' + $LASTEXITCODE)
    }
}

function Confirm-Signature {
    param([string]$Path, [string]$ExpectedThumbprint)
    Invoke-SignTool -ToolArguments @('verify', '/pa', '/v', '/tw', $Path)
    $sig = Get-AuthenticodeSignature -LiteralPath $Path
    if ($sig.Status -ne 'Valid' -or $null -eq $sig.TimeStamperCertificate) {
        throw ('Invalid signature or missing trusted timestamp: ' + (Split-Path -Leaf $Path))
    }
    if ($ExpectedThumbprint -and $sig.SignerCertificate.Thumbprint -ne $ExpectedThumbprint) {
        throw ('Unexpected certificate on ' + (Split-Path -Leaf $Path))
    }
}

function Add-TrustedSignature {
    param([string]$Path)
    if ((Get-AuthenticodeSignature -LiteralPath $Path).Status -ne 'NotSigned') {
        throw ('Refusing to overwrite an existing signature: ' + (Split-Path -Leaf $Path))
    }
    Invoke-SignTool -ToolArguments @(
        'sign', '/s', 'My', '/sha1', $CertificateThumbprint,
        '/fd', 'SHA256', '/tr', $TimestampUrl.AbsoluteUri, '/td', 'SHA256', $Path
    )
    Confirm-Signature -Path $Path -ExpectedThumbprint $CertificateThumbprint
}

$source = (Get-Item -LiteralPath $InputZip).FullName
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputZip)
if ([IO.Path]::GetExtension($target) -ne '.zip' -or $source -eq $target -or (Test-Path -LiteralPath $target)) {
    throw 'Output must be a new ZIP in an existing folder, separate from input.'
}
$targetDir = Split-Path -Parent $target
if (-not (Test-Path -LiteralPath $targetDir -PathType Container)) {
    throw 'Output folder does not exist.'
}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $source).Hash -ne $InputSha256) {
    throw 'Input archive does not match its verified CI digest.'
}
if (-not $TimestampUrl.IsAbsoluteUri -or $TimestampUrl.Scheme -notin @('http','https')) {
    throw 'Specify an official RFC 3161 timestamp URL.'
}

$cert = Get-Item -LiteralPath ("Cert:\CurrentUser\My\" + $CertificateThumbprint)
$now = Get-Date
if (-not $cert.HasPrivateKey -or $cert.Subject -eq $cert.Issuer -or $now -lt $cert.NotBefore -or $now -gt $cert.NotAfter) {
    throw 'The publisher certificate must be current, issued by a trusted provider, and backed by its private key.'
}
$eku = @($cert.Extensions |
    Where-Object { $_ -is [Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension] } |
    ForEach-Object { $_.EnhancedKeyUsages } | ForEach-Object { $_.Value })
if ('1.3.6.1.5.5.7.3.3' -notin $eku) {
    throw 'Certificate is not valid for code signing.'
}
$script:Tool = (Get-Item -LiteralPath $SignTool).FullName
$toolSignature = Get-AuthenticodeSignature -LiteralPath $script:Tool
if ($toolSignature.Status -ne 'Valid' -or $toolSignature.SignerCertificate.Subject -notmatch '(?i)Microsoft Corporation') {
    throw 'SignTool must be the verified Microsoft Windows SDK executable.'
}

$stage = Join-Path ([IO.Path]::GetTempPath()) ('mihomo-sign-' + [Guid]::NewGuid().ToString('N'))
$pending = Join-Path $targetDir ('.mihomo-signed-' + [Guid]::NewGuid().ToString('N') + '.zip')
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    Expand-Archive -LiteralPath $source -DestinationPath $stage
    $roots = @(Get-ChildItem -LiteralPath $stage -Force)
    if ($roots.Count -ne 1 -or -not $roots[0].PSIsContainer -or $roots[0].Name -notmatch '^MihomoWinLite-v[0-9.]+-win-x64$') {
        throw 'Unexpected portable ZIP layout.'
    }
    $root = $roots[0].FullName
    $paths = @(Get-ChildItem -LiteralPath $root -Recurse -Force -File -Filter '*.exe')
    if ($paths.Count -ne 2) { throw 'Portable ZIP must contain exactly two executables.' }
    $app = Join-Path $root 'MihomoWinLite.exe'
    $core = Join-Path $root 'mihomo.exe'
    if (-not (Test-Path -LiteralPath $app -PathType Leaf) -or -not (Test-Path -LiteralPath $core -PathType Leaf)) {
        throw 'Expected executables not found at the package root.'
    }

    $priorCoreHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $core).Hash
    $coreSig = Get-AuthenticodeSignature -LiteralPath $core
    if ($coreSig.Status -eq 'NotSigned') {
        if (-not $SignBundledCore) {
            throw 'Upstream core is unsigned. Obtain a trusted upstream binary or explicitly authorize -SignBundledCore.'
        }
        Add-TrustedSignature -Path $core
        $note = @"
Upstream Mihomo binary was signed by the distributor, not by the upstream project.
SHA-256 before addition of the distributor signature: $priorCoreHash
See UPSTREAM.md for the official source, binary and license.
"@
        Set-Content -LiteralPath (Join-Path $root 'third-party\Mihomo-distributor-signature.txt') -Value $note -Encoding utf8
    } else {
        Confirm-Signature -Path $core
    }
    Add-TrustedSignature -Path $app
    Compress-Archive -LiteralPath $root -DestinationPath $pending -CompressionLevel Optimal
    # Windows PowerShell can omit hidden files; reject changes in regular-file inventory.
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead($pending)
    try {
        $prefix = $roots[0].Name + '/'
        $entries = @($z.Entries | Where-Object { -not [string]::IsNullOrEmpty($_.Name) })
        $expected = @(Get-ChildItem -LiteralPath $root -Recurse -Force -File | ForEach-Object {
            $prefix + $_.FullName.Substring($root.Length + 1).Replace('\','/')
        })
        if (@(Compare-Object -ReferenceObject $expected -DifferenceObject @($entries | ForEach-Object { $_.FullName.Replace([char]92,[char]47) })).Count -ne 0) {
            throw 'Signed package contents do not match the verified signing workspace.'
        }
    } finally {
        $z.Dispose()
    }
    Move-Item -LiteralPath $pending -Destination $target
    Get-FileHash -Algorithm SHA256 -LiteralPath $target
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $pending) {
        Remove-Item -LiteralPath $pending -Force
    }
}
