# Zscaler support for the Pocket Engineer installer. Dot-sourced by install.ps1 after common.ps1.
# Zscaler inspects HTTPS traffic with its own root certificate. Windows and Edge trust it,
# but Ubuntu does not, so downloads inside Ubuntu fail until the certificate is added there.

$CertFileNames = 'zscaler-root.crt', 'zscaler-root.cer', 'zscaler-root.pem'
$SavedCert = Join-Path $EngineerHome 'zscaler-root.crt'

function ConvertTo-Pem($Certs) {
    $blocks = foreach ($cert in $Certs) {
        "-----BEGIN CERTIFICATE-----`n" +
        [Convert]::ToBase64String($cert.RawData, 'InsertLineBreaks') +
        "`n-----END CERTIFICATE-----"
    }
    return ($blocks -join "`n") + "`n"
}

# A file a teammate sent, placed next to "Install Engineer". PEM or DER both work.
function Get-CertFromFile([string]$Folder) {
    foreach ($name in $CertFileNames) {
        $path = Join-Path $Folder $name
        if (-not (Test-Path $path)) { continue }
        $certs = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2Collection
        try { $certs.Import($path) } catch { $certs.Clear() }
        if ($certs.Count -eq 0) { Fail "$name is not a certificate file. Ask a teammate for a fresh copy of zscaler-root.crt." }
        return @{ Certs = @($certs); Source = $path }
    }
    return $null
}

# The root certificate IT installed for Windows and Edge.
function Get-CertFromWindows {
    $certs = @(Get-ChildItem 'Cert:\CurrentUser\Root', 'Cert:\LocalMachine\Root' -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -match 'Zscaler' -and $_.Subject -eq $_.Issuer -and $_.NotAfter -gt (Get-Date) } |
        Sort-Object Thumbprint -Unique)
    if ($certs.Count -eq 0) { return $null }
    return @{ Certs = $certs; Source = 'the Windows certificate store (the one Edge uses)' }
}

# 0 = HTTPS works, 3 = certificate problem (Zscaler), anything else = no network.
function Test-UbuntuHttps([string]$Distro) {
    $script = @'
import ssl, sys, urllib.request, urllib.error
try:
    urllib.request.urlopen('https://nodejs.org/dist/index.json', timeout=20)
except urllib.error.HTTPError:
    pass
except Exception as e:
    sys.exit(3 if isinstance(getattr(e, 'reason', e), ssl.SSLError) else 4)
'@
    $script | & wsl.exe -d $Distro --exec python3 - 2>$null | Out-Null
    return $LASTEXITCODE
}

function Install-UbuntuCert([string]$Distro, [string]$Pem) {
    $target = '/usr/local/share/ca-certificates/zscaler-root.crt'
    $command = "tr -d '\r' > /tmp/zscaler-root.crt && { cmp -s /tmp/zscaler-root.crt $target || { install -m 644 /tmp/zscaler-root.crt $target && update-ca-certificates >/dev/null; }; }; status=`$?; rm -f /tmp/zscaler-root.crt; exit `$status"
    $Pem | & wsl.exe -d $Distro -u root --exec sh -c $command | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail 'Could not add the Zscaler certificate to Ubuntu. Run "Install Engineer" again.' }
}

function Ensure-ZscalerCert([string]$Distro, [string]$InstallerFolder) {
    Say ''
    Say 'Step 3: checking for Zscaler (GSA''s web filter).' 'Cyan'
    $found = Get-CertFromFile $InstallerFolder
    if (-not $found) { $found = Get-CertFromWindows }

    if ($found) {
        $pem = ConvertTo-Pem $found.Certs
        Say "Found the Zscaler certificate in $($found.Source). Adding it to Ubuntu."
        Install-UbuntuCert $Distro $pem
        [IO.File]::WriteAllText($SavedCert, $pem.Replace("`n", "`r`n"))
    }

    switch (Test-UbuntuHttps $Distro) {
        0 {
            if ($found) {
                Say 'Zscaler certificate added to Ubuntu.' 'Green'
                Say "A copy is saved at $SavedCert. Teammates whose installer cannot find it can use this file."
            } else {
                Say 'Zscaler certificate not needed on this network.' 'Green'
            }
        }
        3 {
            Say ''
            if ($found) {
                Say "Ubuntu still cannot make secure connections, even with the certificate from $($found.Source)." 'Red'
                Say 'The certificate may be the wrong one or out of date.' 'Yellow'
            } else {
                Say 'Ubuntu cannot make secure connections. This usually means Zscaler is on but its certificate was not found.' 'Red'
            }
            Say 'To fix it:' 'Yellow'
            Say '  1. Ask a teammate who has installed Pocket Engineer for their zscaler-root.crt file.'
            Say "     (Their installer saved it at $SavedCert on their PC.)"
            Say "  2. Put it in this folder, next to ""Install Engineer"": $InstallerFolder"
            Say '  3. Double-click "Install Engineer" again.'
            Pause-Window
            exit 1
        }
        default {
            Say 'Could not reach the internet from Ubuntu. Check that you are on the GSA network or VPN.' 'Yellow'
            Say 'Continuing; if the next step fails, fix the connection and run "Install Engineer" again.' 'Yellow'
        }
    }
}
