# FANGUARD 汉化版 · 卡住时的本地修复（不走任何云端汉化包，零流量费）

# 逻辑：先试自建镜像（4 MB / 几秒），不行再用 curl 压缩传输从官方站取页面，

#       再用包里自带的词典在本地重打中文，覆盖 工具\index.html。

# 需要：Windows 10 1803 以上（自带 curl.exe）、PowerShell 5.1



param([switch]$Force)



$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot

$upd  = Join-Path $root 'tools\updater'

$py   = Join-Path $root 'tools\python\python.exe'

if (-not (Test-Path -LiteralPath $py)) { $py = 'python' }

$url  = 'https://fanguard-d.pages.dev/'

$ua   = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'



function Fail($msg) {

    Write-Host ''

    Write-Host ('  [X] ' + $msg) -ForegroundColor Red

    Write-Host ''

    exit 1

}



Write-Host ''

Write-Host '=== FANGUARD 汉化版 · 本地修复（只连官方站点，不下载汉化包） ===' -ForegroundColor Cyan

Write-Host ''



if (-not (Test-Path -LiteralPath (Join-Path $upd 'build_zh.py'))) {

    Fail '找不到 工具\tools\updater\build_zh.py，请把压缩包整个解压出来再运行。'

}



$cmd = Get-Command curl.exe -ErrorAction SilentlyContinue

if (-not $cmd) { $cmd = Get-Command curl -ErrorAction SilentlyContinue }

if (-not $cmd) {

    Fail '系统里没有 curl（Windows 10 1803 以前没有）。浏览器打开 https://fanguard-d.pages.dev/ 按 Ctrl+S 存成 index.html，菜单选「仅网页」，然后把文件改名 index.html 覆盖 工具\tools\updater\index.html，再跑一次 工具\检查更新.cmd。'

}



# 官方版本（几百字节，Cloudflare 免费）

$remoteVer = ''

$remoteBuild = ''

try {

    $meta = Invoke-RestMethod -Uri ($url + 'version.json') -TimeoutSec 20 -UseBasicParsing

    $remoteVer = [string]$meta.version

    if ($meta.fingerprint) { $remoteBuild = ([string]$meta.fingerprint).Substring(0, 16) }

} catch {

    Write-Host ('  ! 读不到 version.json（' + $_.Exception.Message + '），按页面内容判断。') -ForegroundColor Yellow

}



$pagePath = Join-Path $root 'index.html'

$text = [System.IO.File]::ReadAllText($pagePath)

$localVer = ([regex]::Match($text, 'version:"([0-9][^"]*)"')).Groups[1].Value

$localBuild = ([regex]::Match($text, 'vanguard-browser-([0-9a-f]{16})')).Groups[1].Value

$hasTracker = $text.Contains('FGC-TRACKER')

$text = $null

Write-Host ('  本机页面：' + $localVer + ' (' + $localBuild + ')')

if ($remoteVer) { Write-Host ('  官方页面：' + $remoteVer + ' (' + $remoteBuild + ')') }

Write-Host ''



if (-not $Force -and $remoteBuild -and $localBuild -eq $remoteBuild -and $hasTracker) {

    Write-Host ('  已经是最新的 ' + $localVer + '，页面也是汉化过的，不用修。') -ForegroundColor Green

    Write-Host '  （如果进游戏还是日文，把 工具\index.html.bak 改回 index.html，再双击本脚本重跑。）'

    Write-Host ''

    exit 0

}



# ---- 1. 取官方页面：先试自建镜像（4 MB / 几秒），不行再走官方站 ----

$tmp = Join-Path $env:TEMP ('fg_page_' + (Get-Random) + '.html')

Write-Host '  [1/3] 取官方页面（优先国内镜像，约 4 MB）...' -ForegroundColor Cyan

$mirrors = @('http://36.212.5.197:8888/page/', 'http://36.212.5.197:9000/page/')

$gotFromMirror = $false

if ($remoteBuild) {

    foreach ($m in $mirrors) {

        try {

            $mt = Invoke-RestMethod -Uri ($m + 'meta.json?t=' + [DateTime]::Now.Ticks) -TimeoutSec 5 -UseBasicParsing

            if ([string]$mt.build -ne $remoteBuild) { continue }

            $gz = Join-Path $env:TEMP ('fg_page_' + (Get-Random) + '.gz')

            & curl.exe -sS -m 300 -o $gz ($m + 'index.html.gz?t=' + [DateTime]::Now.Ticks)

            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $gz)) { continue }

            $inS = [System.IO.File]::OpenRead($gz)

            $gzS = New-Object System.IO.Compression.GzipStream($inS, [System.IO.Compression.CompressionMode]::Decompress)

            $outS = [System.IO.File]::Create($tmp)

            $gzS.CopyTo($outS)

            $outS.Close(); $gzS.Close(); $inS.Close()

            Remove-Item -LiteralPath $gz -Force -ErrorAction SilentlyContinue

            if ((Get-Item -LiteralPath $tmp).Length -gt 15000000) {

                $gotFromMirror = $true

                Write-Host ('        镜像命中：' + $m + '（' + [math]::Round((Get-Item -LiteralPath $tmp).Length / 1MB, 1) + ' MB）') -ForegroundColor Green

                break

            }

        } catch { }

    }

}

if (-not $gotFromMirror) {

    Write-Host '        镜像没命中，改走官方站（校园网可能只有几 KB/s，慢但会成功）...'

    & curl.exe -L --compressed --retry 5 --retry-delay 3 --connect-timeout 20 --max-time 1800 -A $ua -o $tmp $url

}

if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tmp)) {

    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }

    Fail ('下载失败（curl 退出码 ' + $LASTEXITCODE + '）。换个网络再试，或找人要一份现成的官方 index.html。')

}



$len = (Get-Item -LiteralPath $tmp).Length

if ($len -lt 15000000) {

    Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue

    Fail ('只下到 ' + [math]::Round($len / 1MB, 1) + ' MB，明显不完整，已丢弃。重跑一次。')

}

$new = [System.IO.File]::ReadAllText($tmp)

if (-not $new.Contains('vanguard-browser-') -or -not $new.Contains('const raw=[')) {

    Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue

    Fail '下到的不是游戏页面（缺关键标记），已丢弃。可能是网络劫持或运营商提示页。'

}

$newVer = ([regex]::Match($new, 'version:"([0-9][^"]*)"')).Groups[1].Value

$newBuild = ([regex]::Match($new, 'vanguard-browser-([0-9a-f]{16})')).Groups[1].Value

$new = $null

Write-Host ('        拿到 ' + $newVer + ' (' + $newBuild + ')，' + [math]::Round($len / 1MB, 1) + ' MB') -ForegroundColor Green



# ---- 2. 本地重打中文（用包里自带词典） ----

Write-Host '  [2/3] 在本地重打中文（用包里自带词典，不下载任何汉化包）...' -ForegroundColor Cyan

$src = Join-Path $upd 'index.html'

if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src -Destination ($src + '.raw.bak') -Force }

Copy-Item -LiteralPath $tmp -Destination $src -Force

Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue



Push-Location $upd

try {

    & $py 'build_zh.py'

    $rc = $LASTEXITCODE

} finally {

    Pop-Location

}

if ($rc -ne 0) { Fail ('重打失败（build_zh.py 退出码 ' + $rc + '）。把上面最后几行发我。') }

$dist = Join-Path $upd 'dist\index.html'

if (-not (Test-Path -LiteralPath $dist)) { Fail 'build_zh.py 跑完了但没生成 dist\index.html。' }



# ---- 3. 覆盖游戏页面 ----

Write-Host '  [3/3] 覆盖 工具\index.html ...' -ForegroundColor Cyan

Copy-Item -LiteralPath $pagePath -Destination ($pagePath + '.bak') -Force

Copy-Item -LiteralPath $dist -Destination $pagePath -Force



$after = [System.IO.File]::ReadAllText($pagePath)

$afterVer = ([regex]::Match($after, 'version:"([0-9][^"]*)"')).Groups[1].Value

$afterBuild = ([regex]::Match($after, 'vanguard-browser-([0-9a-f]{16})')).Groups[1].Value

$afterTracker = $after.Contains('FGC-TRACKER')

$after = $null



Write-Host ''

if ($afterBuild -eq $newBuild -and $afterTracker) {

    Write-Host ('  [OK] 已换到 ' + $afterVer + '（构建 ' + $afterBuild + '），中文已打进页面。') -ForegroundColor Green

    Write-Host '       双击 启动汉化版.cmd 就能进游戏；这次没下过任何汉化包，COS 零流量。'

    Write-Host '       原来的页面留在 工具\index.html.bak，出问题可以换回来。'

} else {

    Write-Host ('  [!] 页面构建号 ' + $afterBuild + '，官方 ' + $newBuild + '，汉化标记 ' + $afterTracker + '，没对上。') -ForegroundColor Yellow

    Write-Host '       多半是 工具\index.html 被占用（游戏还开着？），关掉游戏再跑一次。'

    exit 2

}

Write-Host ''

