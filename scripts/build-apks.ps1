$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$android = Join-Path $root 'android'
$artifacts = Join-Path $root 'artifacts\apk'
New-Item -ItemType Directory -Force -Path $artifacts | Out-Null

$gradle = Get-ChildItem (Join-Path $env:USERPROFILE '.gradle\wrapper\dists') -Recurse -Filter 'gradle.bat' -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match 'gradle-8\.9' } |
    Select-Object -First 1 -ExpandProperty FullName
if (-not $gradle) {
    $gradle = Get-ChildItem (Join-Path $env:USERPROFILE '.gradle\wrapper\dists') -Recurse -Filter 'gradle.bat' -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match 'gradle-8\.[0-9]+' } |
        Select-Object -First 1 -ExpandProperty FullName
}

if (-not $gradle) { throw 'No cached Gradle 8.x distribution found. Install Android Studio or a Gradle distribution.' }

Write-Host "Using Gradle: $gradle" -ForegroundColor Cyan
# Native Gradle writes compiler notes to stderr; PowerShell must not treat them as terminating errors.
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $gradle -p $android assembleDebug assembleRelease --console=plain --no-daemon 2>&1 | ForEach-Object { Write-Host $_ }
$exit = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($exit -ne 0) { throw 'Android build failed. See Gradle output above.' }

$map = @{
    'customer-debug.apk'   = 'balajibiryani-customer-debug.apk'
    'customer-release.apk' = 'balajibiryani-customer-release.apk'
    'restaurant-debug.apk'   = 'balajibiryani-restaurant-debug.apk'
    'restaurant-release.apk' = 'balajibiryani-restaurant-release.apk'
    'delivery-debug.apk'   = 'balajibiryani-delivery-debug.apk'
    'delivery-release.apk' = 'balajibiryani-delivery-release.apk'
}

foreach ($module in @('customer','restaurant','delivery')) {
    foreach ($variant in @('debug','release')) {
        $source = Join-Path $android "$module\build\outputs\apk\$variant\$module-$variant.apk"
        if (Test-Path $source) {
            $name = $map["$module-$variant.apk"]
            $destination = Join-Path $artifacts $name
            Copy-Item $source $destination -Force
            $size = [math]::Round((Get-Item $destination).Length / 1MB, 2)
            Write-Host ("{0} → {1} MB" -f $name, $size) -ForegroundColor Green
        } else {
            Write-Host "Missing expected APK: $source" -ForegroundColor Yellow
        }
    }
}
Write-Host "APKs ready in $artifacts" -ForegroundColor Green
