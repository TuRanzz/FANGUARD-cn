# 自更新版 APK：assets 里只放引导页 + 补丁脚本 + 词典（不再放 24MB 成品页面）
# 依赖同 android\build.ps1：sdk\bt36（build-tools 36，d8 必须用 bt36）、sdk\plat（android.jar）。
param([string]$Suffix = '')
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$repo = Split-Path $here -Parent
$bt = Join-Path $repo 'android\sdk\bt36\android-16'
$androidJar = Join-Path $repo 'android\sdk\plat\android-34\android.jar'
$py = 'C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
$build = Join-Path $here 'build'
$classes = Join-Path $build 'classes'
$assets = Join-Path $here 'app\assets'

if (-not (Test-Path $androidJar)) { throw "android.jar not found: $androidJar" }
if (-not (Test-Path (Join-Path $bt 'aapt2.exe'))) { throw "aapt2 not found under $bt" }

# 1) 组装 assets：patch.js + 5 个词典（图标/清单/资源目录直接复用旧工程）
Write-Host '0/7 assemble assets ...'
Remove-Item $build -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $build, $classes, (Join-Path $assets 'zh') | Out-Null
Copy-Item (Join-Path $here 'patch.js') (Join-Path $assets 'patch.js') -Force
foreach ($f in 'zh_ui.json', 'zh_extra.json', 'zh_names.json', 'zh_text.json', 'zh_labels.json') {
    Copy-Item (Join-Path $repo $f) (Join-Path $assets "zh\$f") -Force
}
$resDst = Join-Path $here 'app\res'
if (-not (Test-Path $resDst)) { Copy-Item (Join-Path $repo 'android\app\res') $resDst -Recurse -Force }
$manifest = Join-Path $here 'app\AndroidManifest.xml'
if (-not (Test-Path $manifest)) { Copy-Item (Join-Path $repo 'android\app\AndroidManifest.xml') $manifest -Force }

# 0.5) 版本号：从 dist 页面取官方版本、从 MainActivity 取 PATCH_VER，写进一份临时清单
#      （应用信息里能看到 1.0.77，versionCode 单调递增，覆盖安装才不会被系统当成「同版本忽略」）
$pageVersion = '1.0.0'
$distPage = Join-Path $repo 'dist\index.html'
if (Test-Path $distPage) {
    $m = [regex]::Match([IO.File]::ReadAllText($distPage), 'version:"([0-9]+\.[0-9]+\.[0-9]+)"')
    if ($m.Success) { $pageVersion = $m.Groups[1].Value }
}
$srcJava = Join-Path $here 'app\src\com\fanguard\cn\MainActivity.java'
$p = [regex]::Match([IO.File]::ReadAllText($srcJava), 'PATCH_VER\s*=\s*"([^"]+)"')
$patchTag = if ($p.Success) { $p.Groups[1].Value } else { 'p0' }
$patchNum = 0
$pm = [regex]::Match($patchTag, '^p(\d+)')
if ($pm.Success) { $patchNum = [int]$pm.Groups[1].Value }
$parts = $pageVersion.Split('.')
$versionCode = ([int]$parts[0]) * 1000000 + ([int]$parts[1]) * 10000 + ([int]$parts[2]) * 100 + $patchNum
$versionName = "$pageVersion-cn-$patchTag"
$m2 = Get-Content -Raw -Encoding UTF8 $manifest
$m2 = [regex]::Replace($m2, 'android:versionCode="[^"]*"', "android:versionCode=`"$versionCode`"")
$m2 = [regex]::Replace($m2, 'android:versionName="[^"]*"', "android:versionName=`"$versionName`"")
$tmpManifest = Join-Path $build 'AndroidManifest.xml'
[IO.File]::WriteAllText($tmpManifest, $m2, (New-Object Text.UTF8Encoding($false)))
Write-Host ("0.5/7 version {0}  code {1}" -f $versionName, $versionCode)

Write-Host '1/7 aapt2 compile ...'
& (Join-Path $bt 'aapt2.exe') compile --dir $resDst -o (Join-Path $build 'res.zip')
if ($LASTEXITCODE -ne 0) { throw 'aapt2 compile failed' }

Write-Host '2/7 aapt2 link ...'
& (Join-Path $bt 'aapt2.exe') link -o (Join-Path $build 'base.apk') `
    -I $androidJar --manifest $tmpManifest -R (Join-Path $build 'res.zip') -A $assets --auto-add-overlay
if ($LASTEXITCODE -ne 0) { throw 'aapt2 link failed' }

Write-Host '3/7 javac ...'
$src = Join-Path $here 'app\src\com\fanguard\cn\MainActivity.java'
& javac --release 11 -encoding UTF-8 -classpath $androidJar -d $classes $src
if ($LASTEXITCODE -ne 0) { throw 'javac failed' }

Write-Host '4/7 d8 ...'
$dexOut = Join-Path $build 'dex'
New-Item -ItemType Directory -Force -Path $dexOut | Out-Null
$cls = Get-ChildItem $classes -Recurse -Filter *.class | ForEach-Object { $_.FullName }
& (Join-Path $bt 'd8.bat') --lib $androidJar --min-api 24 --output $dexOut @cls
if ($LASTEXITCODE -ne 0) { throw 'd8 failed' }

Write-Host '5/7 package ...'
& $py (Join-Path $here 'pack_apk.py')
if ($LASTEXITCODE -ne 0) { throw 'pack failed' }

Write-Host '6/7 zipalign ...'
& (Join-Path $bt 'zipalign.exe') -f -p 4 (Join-Path $build 'unaligned.apk') (Join-Path $build 'aligned.apk')
if ($LASTEXITCODE -ne 0) { throw 'zipalign failed' }

Write-Host '7/7 sign ...'
$ks = Join-Path $repo 'android\debug.keystore'
if (-not (Test-Path $ks)) { throw "keystore missing: $ks" }
$outDir = Join-Path $repo '发布'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$tag = if ($Suffix) { "-" + $Suffix } else { "" }
$out = Join-Path $outDir ("FANGUARD-cn-手机版_{0}-cn-{1}{2}.apk" -f $pageVersion, $patchTag, $tag)
Remove-Item $out -ErrorAction SilentlyContinue
& (Join-Path $bt 'apksigner.bat') sign --ks $ks --ks-pass pass:android --key-pass pass:android `
    --min-sdk-version 24 --out $out (Join-Path $build 'aligned.apk')
if ($LASTEXITCODE -ne 0) { throw 'apksigner failed' }

& (Join-Path $bt 'apksigner.bat') verify --print-certs $out | Select-Object -First 3
Write-Host ("APK: {0}  {1:N2} MB" -f $out, ((Get-Item $out).Length / 1MB))
