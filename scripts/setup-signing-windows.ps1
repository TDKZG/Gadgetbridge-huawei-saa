# Creates or reuses the owner's release key outside Git and uploads it as Actions secrets.
# Run on a trusted Windows PC with JDK keytool and GitHub CLI installed.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = 'TDKZG/Gadgetbridge-huawei-saa'
$gh = (Get-Command gh -CommandType Application -ErrorAction Stop).Source
$keytool = (Get-Command keytool -CommandType Application -ErrorAction Stop).Source
$directory = Join-Path $env:USERPROFILE '.fit3-lite-signing'
$keyPath = Join-Path $directory 'fit3-lite.p12'

function Assert-NativeSuccess([string]$message) {
    if ($LASTEXITCODE -ne 0) { throw $message }
}
function Convert-SecureText([Security.SecureString]$secure) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}
function Set-Secret([string]$name, [string]$value) {
    # Write exact bytes to stdin, not an argument or a file. No terminal output of the value.
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $gh
    $info.Arguments = "secret set $name --repo $repo"
    $info.UseShellExecute = $false
    $info.RedirectStandardInput = $true
    $process = [Diagnostics.Process]::Start($info)
    try {
        $process.StandardInput.Write($value)
        $process.StandardInput.Close()
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw "GitHub secret update failed: $name" }
    } finally { $process.Dispose() }
}

& $gh auth status
Assert-NativeSuccess 'First sign in with gh auth login --web.'
$account = & $gh api user --jq '.login'
Assert-NativeSuccess 'Cannot verify GitHub account.'
if ($account.Trim() -ine 'TDKZG') { throw 'Sign in as the repository owner TDKZG.' }
$secretJson = & $gh secret list --repo $repo --json name
Assert-NativeSuccess 'Cannot inspect repository secret names.'
$secretNames = @($secretJson | ConvertFrom-Json | ForEach-Object { $_.name })
$variableJson = & $gh variable list --repo $repo --json name,value
Assert-NativeSuccess 'Cannot inspect repository variables.'
$existing = @($variableJson | ConvertFrom-Json | Where-Object { $_.name -eq 'FIT3_CERT_SHA256' })

if (-not (Test-Path -LiteralPath $keyPath) -and (
        $secretNames -contains 'FIT3_KEYSTORE_B64' -or
        $secretNames -contains 'FIT3_KEYSTORE_PASSWORD' -or
        $existing.Count -gt 0)) {
    throw 'Signing credentials already exist in GitHub. Recover the original local key instead of generating another.'
}

$secure = Read-Host 'Keystore password (at least 16 printable ASCII characters, no spaces)' -AsSecureString
$password = Convert-SecureText $secure
$secure.Dispose()
$certPath = $null
try {
    if ($password -notmatch '^[!-~]{16,128}$') { throw 'Use 16-128 printable ASCII characters without spaces.' }
    $env:FIT3_LOCAL_PASS = $password
    if (-not (Test-Path -LiteralPath $keyPath)) {
        $confirmSecure = Read-Host 'Repeat the new keystore password' -AsSecureString
        $confirm = Convert-SecureText $confirmSecure
        $confirmSecure.Dispose()
        if ($confirm -cne $password) { throw 'Passwords differ.' }
        $confirm = $null
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
        & $keytool -genkeypair -alias fit3lite -keyalg RSA -keysize 3072 -validity 10000 -storetype PKCS12 -keystore $keyPath -storepass:env FIT3_LOCAL_PASS -keypass:env FIT3_LOCAL_PASS -dname 'CN=Fit 3 Lite, O=Personal Android Development'
        Assert-NativeSuccess 'Key generation failed.'
    }
    $certPath = [IO.Path]::GetTempFileName()
    & $keytool -exportcert -alias fit3lite -storetype PKCS12 -keystore $keyPath -storepass:env FIT3_LOCAL_PASS -file $certPath
    Assert-NativeSuccess 'Cannot read signing certificate. Check password and original key.'
    $fingerprint = (Get-FileHash -LiteralPath $certPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($existing.Count -gt 0 -and $existing[0].value.Trim().ToLowerInvariant() -ne $fingerprint) {
        throw 'Certificate mismatch. Existing app updates require the original key; no secrets changed.'
    }
    $base64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($keyPath))
    if ($base64.Length -gt 48000) { throw 'Keystore exceeds conservative GitHub secret size limit.' }
    Set-Secret 'FIT3_KEYSTORE_B64' $base64
    Set-Secret 'FIT3_KEYSTORE_PASSWORD' $password
    & $gh variable set FIT3_CERT_SHA256 --repo $repo --body $fingerprint
    Assert-NativeSuccess 'Cannot set certificate fingerprint.'
    Write-Host "Signing configuration prepared for $repo."
    Write-Host "Keep the original password-protected key safe: $keyPath"
    Write-Host "Public certificate SHA-256: $fingerprint"
    Write-Host 'No build has been started.'
} finally {
    Remove-Item Env:\FIT3_LOCAL_PASS -ErrorAction SilentlyContinue
    if ($certPath) { Remove-Item -LiteralPath $certPath -Force -ErrorAction SilentlyContinue }
    $password = $null
    $base64 = $null
    $confirm = $null
}
