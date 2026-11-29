$ErrorActionPreference = 'Stop'

$repo = 'Shumanlalu/balajibiryani-platform'
$tag = 'v1.0.0'
$artifacts = Join-Path (Split-Path -Parent $PSScriptRoot) 'artifacts\apk'
$assetNames = @(
    'balajibiryani-customer-release.apk',
    'balajibiryani-restaurant-release.apk',
    'balajibiryani-delivery-release.apk'
)

$credentialText = "protocol=https`nhost=github.com`n`n" | git credential fill
$tokenLine = ($credentialText -split "`r?`n" | Where-Object { $_ -like 'password=*' } | Select-Object -First 1)
if (-not $tokenLine) { throw 'GitHub credential not available.' }
$token = $tokenLine.Substring('password='.Length).Trim()
$headers = @{
    Authorization = "Bearer $token"
    Accept = 'application/vnd.github+json'
    'User-Agent' = 'opencode-release'
}

$checksums = @()
foreach ($name in $assetNames) {
    $sha = (Get-FileHash -Algorithm SHA256 -Path (Join-Path $artifacts $name)).Hash.ToLowerInvariant()
    $checksums += "$name : $sha"
}

$notesLines = @(
    'Balaji Biryani v1.0.0 — production release.',
    '',
    'Live backend: https://balajibiryani-platform.vercel.app',
    'Super Admin: https://balajibiryani-platform.vercel.app/admin',
    'API docs: https://balajibiryani-platform.vercel.app/docs',
    'Isolated QA environment: https://balajibiryani-platform-j9fkcci1y-shuman2.vercel.app',
    '',
    'Install any APK, tap Server URL on the sign-in screen, and enter the live backend URL above. Release builds accept HTTPS only and contain no localhost default.',
    '',
    'All three release APKs are signed with the production key (SHA-256 d17a9f5ba59fcb191310aa89262c7d47de74dfbb93b67423c8c483f80face4be) and verified with apksigner v1 and v2 schemes.',
    '',
    'SHA-256 checksums:',
    $checksums
)
$notes = $notesLines -join "`n"

try {
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/tags/$tag" -Headers $headers -TimeoutSec 60
} catch {
    $payload = @{
        tag_name = $tag
        target_commitish = 'main'
        name = 'Balaji Biryani v1.0.0'
        body = $notes
        draft = $false
        prerelease = $false
    } | ConvertTo-Json -Depth 5
    $body = [System.Text.Encoding]::UTF8.GetBytes($payload)
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases" -Method Post -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 120
}

foreach ($asset in @($release.assets)) {
    if ($assetNames -contains $asset.name) {
        Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/assets/$($asset.id)" -Method Delete -Headers $headers -TimeoutSec 60 | Out-Null
    }
}

$uploads = @()
foreach ($name in $assetNames) {
    $uploadUrl = $release.upload_url -replace '\{.*\}$', "?name=$name"
    $uploads += Invoke-RestMethod -Uri $uploadUrl -Method Post -Headers $headers -ContentType 'application/vnd.android.package-archive' -InFile (Join-Path $artifacts $name) -TimeoutSec 300
}

Write-Host "release: $($release.html_url)"
foreach ($asset in $uploads) {
    Write-Host "asset: $($asset.name) -> $($asset.browser_download_url)"
}

foreach ($asset in $uploads) {
    $temp = Join-Path $env:TEMP ("verify-" + $asset.name)
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $temp -UseBasicParsing -TimeoutSec 180
    $actual = (Get-FileHash -Algorithm SHA256 -Path $temp).Hash.ToLowerInvariant()
    $expected = ($checksums | Where-Object { $_ -like "$($asset.name) *" } | Select-Object -First 1).Split(' ')[-1]
    Write-Host "verified: $($asset.name) sha_match=$($actual -eq $expected) bytes=$((Get-Item $temp).Length)"
    Remove-Item $temp -Force
}
