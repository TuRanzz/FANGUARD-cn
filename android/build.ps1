# 只用 build-tools + platform 拼 APK，不需要 Gradle / Android Studio。
# 依赖：JDK（java/javac/keytool 在 PATH）、sdk\bt36（build-tools 36）、sdk\plat（android.jar）。
# 注意：build-tools 34 的 d8 在本次 MainActivity 上会崩（graph.u2 NPE），必须用 bt36 的 d8。
param([string]$Suffix = '')
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$bt = Join-Path $root 'sdk\bt36\android-16'
$androidJar = Join-Path $root 'sdk\plat\android-34\android.jar'
$build = Join-Path $root 'build'
$pkg = Join-Path $build 'classes'
$py = 'C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'

if (-not (Test-Path $androidJar)) { throw "android.jar not found: $androidJar" }
if (-not (Test-Path (Join-Path $bt 'aapt2.exe'))) { throw "aapt2 not found under $bt" }
if (-not (Test-Path (Join-Path $root 'app\assets\index.html'))) {
    throw 'app\assets\index.html missing - run prepare_assets.py first'
}

Remove-Item $build -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $build, $pkg | Out-Null

Write-Host '1/6 aapt2 compile ...'
& (Join-Path $bt 'aapt2.exe') compile --dir (Join-Path $root 'app\res') -o (Join-Path $build 'res.zip')
if ($LASTEXITCODE -ne 0) { throw 'aapt2 compile failed' }

Write-Host '2/6 aapt2 link ...'
& (Join-Path $bt 'aapt2.exe') link -o (Join-Path $build 'base.apk') `
    -I $androidJar --manifest (Join-Path $root 'app\AndroidManifest.xml') `
    -R (Join-Path $build 'res.zip') -A (Join-Path $root 'app\assets') --auto-add-overlay
if ($LASTEXITCODE -ne 0) { throw 'aapt2 link failed' }

Write-Host '3/6 javac ...'
$src = Join-Path $root 'app\src\com\fanguard\cn\MainActivity.java'
& javac --release 11 -encoding UTF-8 -classpath $androidJar -d $pkg $src
if ($LASTEXITCODE -ne 0) { throw 'javac failed' }

Write-Host '4/6 d8 ...'
$dexOut = Join-Path $build 'dex'
New-Item -ItemType Directory -Force -Path $dexOut | Out-Null
$classes = Get-ChildItem $pkg -Recurse -Filter *.class | ForEach-Object { $_.FullName }
& (Join-Path $bt 'd8.bat') --lib $androidJar --min-api 24 --output $dexOut @classes
if ($LASTEXITCODE -ne 0) { throw 'd8 failed' }

Write-Host '5/6 package + zipalign ...'
& $py (Join-Path $root 'pack_apk.py')
if ($LASTEXITCODE -ne 0) { throw 'pack failed' }
& (Join-Path $bt 'zipalign.exe') -f -p 4 (Join-Path $build 'unaligned.apk') (Join-Path $build 'aligned.apk')
if ($LASTEXITCODE -ne 0) { throw 'zipalign failed' }

Write-Host '6/6 sign ...'
$ks = Join-Path $root 'debug.keystore'
if (-not (Test-Path $ks)) {
    & keytool -genkeypair -keystore $ks -alias fanguard -keyalg RSA -keysize 2048 `
        -validity 10000 -storepass android -keypass android `
        -dname 'CN=FANGUARD CN, O=Local Build, C=CN'
    if ($LASTEXITCODE -ne 0) { throw 'keytool failed' }
}
$out = Join-Path $root 'FANGUARD-cn.apk'
Remove-Item $out -ErrorAction SilentlyContinue
& (Join-Path $bt 'apksigner.bat') sign --ks $ks --ks-pass pass:android --key-pass pass:android `
    --min-sdk-version 24 --out $out (Join-Path $build 'aligned.apk')
if ($LASTEXITCODE -ne 0) { throw 'apksigner failed' }

& (Join-Path $bt 'apksigner.bat') verify --print-certs $out | Select-Object -First 6
& $py (Join-Path $root 'rename_apk.py') $Suffix
if ($LASTEXITCODE -ne 0) { throw 'rename failed' }
