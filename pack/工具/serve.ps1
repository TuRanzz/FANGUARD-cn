param([int]$Port = 8848)

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }; try { $OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

trap { Write-Host ''; Write-Host ('  [X] ' + $_.Exception.Message) -ForegroundColor Red; Write-Host ''; Read-Host '按回车退出' | Out-Null; exit 1 }



$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path

$index = Join-Path $root 'index.html'

if (-not (Test-Path -LiteralPath $index)) {

    Write-Host ''

    Write-Host '  [X] 找不到 index.html'

    Write-Host '      请把整个文件夹一起解压，不要把启动程序单独拿出来。'

    Read-Host '  按回车退出'

    exit 1

}



# ---------- Deck Log 反代（官方站不返回 CORS 头，页面直连会被拦） ----------

function Get-DeckLogRelay {

    param([string]$Url)

    $out = @{ code = 0; body = $null }

    try {

        $req = [System.Net.HttpWebRequest]::Create($Url)

        $req.Method = 'POST'

        $req.ContentType = 'application/json'

        $req.Accept = 'application/json'

        $req.Referer = 'https://decklog.bushiroad.com/'

        $req.UserAgent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'

        $req.Timeout = 15000

        $req.ReadWriteTimeout = 20000

        $send = [System.Text.Encoding]::UTF8.GetBytes('{}')

        $req.ContentLength = $send.Length

        $rs = $req.GetRequestStream()

        try { $rs.Write($send, 0, $send.Length) } finally { $rs.Close() }

        $resp = $null

        try { $resp = $req.GetResponse() } catch [System.Net.WebException] { $resp = $_.Exception.Response }

        if ($null -eq $resp) { return $out }

        $out.code = [int]$resp.StatusCode

        $reader = New-Object System.IO.StreamReader($resp.GetResponseStream(), [System.Text.Encoding]::UTF8)

        $out.body = $reader.ReadToEnd()

        $reader.Close()

    } catch { }

    return $out

}



function Get-DeckLogUrl {

    param([string]$Region, [string]$Code)

    $en = ($Region -eq 'en' -or $Region -eq 'en-ja')

    $hostName = if ($en) { 'decklog-en.bushiroad.com' } else { 'decklog.bushiroad.com' }

    $api = if ($Region -eq 'en-ja') { 'app-ja' } else { 'app' }

    return "https://$hostName/system/$api/api/view/$Code"

}



# ---------- 启动前自动检查官网更新（有新版本就只替换 index.html） ----------

function Get-PageVersion {

    param([string]$Path)

    try {

        $txt = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)

        $m = [regex]::Match($txt, 'version:"(\d+\.\d+\.\d+)"')

        if ($m.Success) { return $m.Groups[1].Value }

    } catch { }

    return ''

}



function Get-PageBuildId {

    param([string]$Path)

    try {

        $txt = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)

        $m = [regex]::Match($txt, 'new BrowserNetwork\(service,"([0-9a-f]{16})')

        if ($m.Success) { return $m.Groups[1].Value }

    } catch { }

    return ''

}



# ---------- 离线开关：随手放一个 offline.txt 就完全不联网（给连不上官方站的人） ----------
$offlineFlag = Test-Path -LiteralPath (Join-Path $root 'offline.txt')
if ($offlineFlag) { Write-Host '  离线模式（发现 offline.txt）：不检查更新，直接用本地中文页面启动。' }
$updPy = Join-Path $root 'tools\updater\update.py'

$pyExe = Join-Path $root 'tools\python\python.exe'

if ((-not $offlineFlag) -and (Test-Path -LiteralPath $updPy) -and (Test-Path -LiteralPath $pyExe)) {



    # ---------- 先问 CDN：汉化包（词典）有没有新版 ----------

    $cdnBase = 'https://fanguard-cn-1317896332.cos.ap-guangzhou.myqcloud.com/cn/'

    $cdnPatch = ''

    $localPatch = ''

    try {

        $stamp = [int][double]::Parse((Get-Date -UFormat %s))

        $r2 = Invoke-WebRequest -Uri ($cdnBase + 'latest.json?t=' + $stamp) -UseBasicParsing -TimeoutSec 6

        $m2 = [regex]::Match([string]$r2.Content, '"patchVer"\s*:\s*"([^"]+)"')

        if ($m2.Success) { $cdnPatch = $m2.Groups[1].Value }

    } catch { }

    $statePath = Join-Path $root 'tools\updater\.cdn_state.json'

    if (Test-Path -LiteralPath $statePath) {

        try {

            $st = [System.IO.File]::ReadAllText($statePath, [System.Text.Encoding]::UTF8)

            $m3 = [regex]::Match($st, '"patchVer"\s*:\s*"([^"]+)"')

            if ($m3.Success) { $localPatch = $m3.Groups[1].Value }

        } catch { }

    }

    $packChanged = ($cdnPatch -and ($cdnPatch -ne $localPatch))

    # ---------- 页面已是成品：只发 index.html 就够，不再为词典版本号去重建 ----------
    # index.html 里一旦带 FGC-TRACKER 标记，说明这一页已经是打好中文的成品（中文与补丁脚本都
    # 已经烧进页面），磁盘上的词典/扩展脚本版本号新旧都无所谓：再比下去只会去下载 23 MB 官方页
    # 重打一遍，而校园网/运营商一拦就白等几分钟。所以成品页一律跳过「汉化包版本」这条触发。
    $pageFinished = $false
    try {
        $fsz = (Get-Item -LiteralPath $index).Length
        $tailLen = [int][Math]::Min($fsz, 2097152)
        $fsx = [System.IO.File]::OpenRead($index)
        try {
            $null = $fsx.Seek($fsz - $tailLen, [System.IO.SeekOrigin]::Begin)
            $buf = New-Object byte[] $tailLen
            $read = 0
            while ($read -lt $tailLen) { $n = $fsx.Read($buf, $read, $tailLen - $read); if ($n -le 0) { break }; $read += $n }
            $tail = [System.Text.Encoding]::UTF8.GetString($buf, 0, $read)
            $pageFinished = $tail.Contains('FGC-TRACKER') -or $tail.Contains('fgct-js')
        } finally { $fsx.Close() }
    } catch { }
    if ($pageFinished -and $packChanged) {
        Write-Host '  本地页面是打好的中文成品：只比汉化包版本，有新版就下几百 KB 词典再重打页面，不会为版本号重下整页。'
}



    # ---------- 扩展脚本热更：extSha256 变了就单品补下，再重打页面 ----------


    # patchVer 不变也能更新界面类功能（云端 cn/patch-ext.js），这里只负责把文件取回来。


    try {


        if ($cdnPatch -and $r2 -and $r2.Content) {


            $mExt = [regex]::Match([string]$r2.Content, '"extSha256"\s*:\s*"([0-9a-f]{64})"')


            if ($mExt.Success) {


                $extDir = Join-Path $root 'ext'


                $extPath = Join-Path $extDir 'patch-ext.js'


                $extLocal = ''


                if (Test-Path -LiteralPath $extPath) { $extLocal = (Get-FileHash -Algorithm SHA256 -LiteralPath $extPath).Hash.ToLower() }


                if ($extLocal -ne $mExt.Groups[1].Value) {


                    if (-not (Test-Path -LiteralPath $extDir)) { New-Item -ItemType Directory -Path $extDir -Force | Out-Null }


                    $extStamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()


                    Invoke-WebRequest -Uri ($cdnBase + 'patch-ext.js?t=' + $extStamp) -OutFile $extPath -UseBasicParsing -TimeoutSec 60


                    $extNew = (Get-FileHash -Algorithm SHA256 -LiteralPath $extPath).Hash.ToLower()


                    if ($extNew -ne $extLocal) { $packChanged = $true }


                }


            }


        }


    } catch { }


    # ---------- 锚点规则热更：rulesSha256 变了就单品补下（几百字节） ----------


    # 官方把某句复制成两处、给函数签名加个默认参数，只换 patch-rules.json 就能过，
    # 不用重打 APK、也不用重发整包（p64-anchors）。


    try {


        if ($cdnPatch -and $r2 -and $r2.Content) {


            $mRul = [regex]::Match([string]$r2.Content, '"rulesSha256"\s*:\s*"([0-9a-f]{64})"')


            if ($mRul.Success) {


                $rulPath = Join-Path $root 'patch-rules.json'


                $rulLocal = ''


                if (Test-Path -LiteralPath $rulPath) { $rulLocal = (Get-FileHash -Algorithm SHA256 -LiteralPath $rulPath).Hash.ToLower() }


                if ($rulLocal -ne $mRul.Groups[1].Value) {


                    $rulStamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()


                    Invoke-WebRequest -Uri ($cdnBase + 'patch-rules.json?t=' + $rulStamp) -OutFile $rulPath -UseBasicParsing -TimeoutSec 30


                    $rulNew = (Get-FileHash -Algorithm SHA256 -LiteralPath $rulPath).Hash.ToLower()


                    if ($rulNew -eq $mRul.Groups[1].Value) {


                        $rulUpd = Join-Path $root 'tools\updater'


                        if (Test-Path -LiteralPath $rulUpd) { Copy-Item -LiteralPath $rulPath -Destination (Join-Path $rulUpd 'patch-rules.json') -Force }


                        $packChanged = $true


                    }


                }


            }


        }


    } catch { }



    # ---------- 文件级自愈：注入脚本本体（build_zh.py）过期也要拉一次 ----------
    # 只比 patchVer 会漏掉一种情况：版本号没变、但注入逻辑（汉化文本之外的界面与
    # 计数器补丁）改了，老机器就一直拿旧脚本重打页面，新功能永远出不来。
    if ($cdnPatch -and -not $packChanged) {

        try {

            $mBz = [regex]::Match([string]$r2.Content, '"build_zh\.py"\s*:\s*\{[^}]*?"sha256"\s*:\s*"([0-9a-f]{64})"')

            if ($mBz.Success) {

                $bzPath = Join-Path $root 'tools\updater\build_zh.py'

                $bzLocal = ''

                if (Test-Path -LiteralPath $bzPath) { $bzLocal = (Get-FileHash -Algorithm SHA256 -LiteralPath $bzPath).Hash.ToLower() }

                if ($bzLocal -ne $mBz.Groups[1].Value) {

                    $packChanged = $true

                    # 补丁脚本本体直接单品补上：老机器的 update.py 只认词典和两个更新器文件，
                    # 不会替换 build_zh.py；不在这里补，光靠 patchVer 永远修不好。
                    try {

                        $mZip = [regex]::Match([string]$r2.Content, '"file"\s*:\s*"([^"]+\.zip)"')

                        if ($mZip.Success) {

                            $tmpZip = Join-Path $env:TEMP ('fgcn_' + [guid]::NewGuid().ToString('N') + '.zip')

                            Invoke-WebRequest -Uri ($cdnBase + $mZip.Groups[1].Value) -OutFile $tmpZip -UseBasicParsing -TimeoutSec 90

                            Add-Type -AssemblyName System.IO.Compression.FileSystem

                            $za = [System.IO.Compression.ZipFile]::OpenRead($tmpZip)

                            $en = $za.Entries | Where-Object { $_.FullName -eq 'build_zh.py' } | Select-Object -First 1

                            if ($en) { [System.IO.Compression.ZipFileExtensions]::ExtractToFile($en, $bzPath, $true) }

                            $za.Dispose()

                            Remove-Item -LiteralPath $tmpZip -Force -ErrorAction SilentlyContinue

                        }

                    } catch { }

                }

            }

        } catch { }

    }



    # ---------- 成品页也要能拿到启动器本体（serve.ps1 / update.py）----------
    # 成品页的中文和补丁脚本都烧在页面里，不需要重打页面；但启动器本身的修复必须还能下来，
    # 否则成品页不会去跑 update.py，以后改了 serve.ps1 就永远送不到人。
    # 这里只覆盖两个文件，几百 KB 以内，不碰页面、不碰词典、不碰卡组。
    if ($pageFinished -and $cdnPatch -and $r2 -and $r2.Content) {
        try {
            $mServ = [regex]::Match([string]$r2.Content, '"selfupdate/serve\.ps1"\s*:\s*\{[^}]*?"sha256"\s*:\s*"([0-9a-f]{64})"')
            $mUpd2 = [regex]::Match([string]$r2.Content, '"selfupdate/update\.py"\s*:\s*\{[^}]*?"sha256"\s*:\s*"([0-9a-f]{64})"')
            $servPath = Join-Path $root 'serve.ps1'
            $updPath2 = Join-Path $root 'tools\updater\update.py'
            $needServ = $false
            $needUpd = $false
            if ($mServ.Success -and (Test-Path -LiteralPath $servPath)) {
                if ((Get-FileHash -Algorithm SHA256 -LiteralPath $servPath).Hash.ToLower() -ne $mServ.Groups[1].Value) { $needServ = $true }
            }
            if ($mUpd2.Success -and (Test-Path -LiteralPath $updPath2)) {
                if ((Get-FileHash -Algorithm SHA256 -LiteralPath $updPath2).Hash.ToLower() -ne $mUpd2.Groups[1].Value) { $needUpd = $true }
            }
            if ($needServ -or $needUpd) {
                $mZip2 = [regex]::Match([string]$r2.Content, '"file"\s*:\s*"([^"]+\.zip)"')
                if ($mZip2.Success) {
                    $tmpZip2 = Join-Path $env:TEMP ('fgcn_' + [guid]::NewGuid().ToString('N') + '.zip')
                    Invoke-WebRequest -Uri ($cdnBase + $mZip2.Groups[1].Value) -OutFile $tmpZip2 -UseBasicParsing -TimeoutSec 90
                    Add-Type -AssemblyName System.IO.Compression.FileSystem
                    $za2 = [System.IO.Compression.ZipFile]::OpenRead($tmpZip2)
                    if ($needServ) {
                        $e1 = $za2.Entries | Where-Object { $_.FullName -eq 'selfupdate/serve.ps1' } | Select-Object -First 1
                        if ($e1) { [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e1, $servPath, $true) }
                    }
                    if ($needUpd) {
                        $e2 = $za2.Entries | Where-Object { $_.FullName -eq 'selfupdate/update.py' } | Select-Object -First 1
                        if ($e2) { [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e2, $updPath2, $true) }
                    }
                    $za2.Dispose()
                    Remove-Item -LiteralPath $tmpZip2 -Force -ErrorAction SilentlyContinue
                    Write-Host '  启动器文件已同步（serve.ps1 / update.py），本次仍按当前启动器运行，下次启动生效。'
                }
            }
        } catch { }
    }

    $localVer = Get-PageVersion $index

    $localBuild = Get-PageBuildId $index

    $remoteVer = ''

    $remoteBuild = ''

    try {

        $r = Invoke-WebRequest -Uri 'https://fanguard-d.pages.dev/version.json' -UseBasicParsing -TimeoutSec 6

        $mj = [regex]::Match([string]$r.Content, '"version"\s*:\s*"([^"]+)"')

        if ($mj.Success) { $remoteVer = $mj.Groups[1].Value }

        $mf = [regex]::Match([string]$r.Content, '"fingerprint"\s*:\s*"([0-9a-f]{16})')

        if ($mf.Success) { $remoteBuild = $mf.Groups[1].Value }

    } catch { }

    $verChanged = ($remoteVer -and $localVer -and ($remoteVer -ne $localVer))

    $buildChanged = ($remoteBuild -and $localBuild -and ($remoteBuild -ne $localBuild))

    if ($verChanged -or $buildChanged -or $packChanged) {

        Write-Host ''

        if ($verChanged) {

            Write-Host ('  发现新版本：' + $localVer + ' -> ' + $remoteVer + '，正在更新中文版…')

        } elseif ($buildChanged) {

            Write-Host ('  官方同版本更新了页面内容（构建号 ' + $localBuild + ' -> ' + $remoteBuild + '），正在重打中文版…')

        } else {

            $localLabel = if ($localPatch) { $localPatch } else { '首次' }

            Write-Host ('  汉化包有更新：' + $localLabel + ' -> ' + $cdnPatch + '，正在同步词典…')

        }

        if ($packChanged -and -not ($verChanged -or $buildChanged)) {

            Write-Host '  只需下载约 600 KB 词典包，几秒钟即可完成；卡组与存档不受影响。'

        } else {

            Write-Host '  只替换网页文件，卡组与存档不受影响；约 1-2 分钟，请稍候。'

        }

        $env:PYTHONIOENCODING = 'gbk'

        $oldEA = $ErrorActionPreference

        $ErrorActionPreference = 'Continue'

        try {

            # 词典版本号没变、只是补丁脚本变了的话，update.py 会自己判「已是最新」而跳过重建，
            # 这种时候必须显式 --force，否则页面停在旧脚本打的版本上（计数器就不会出现）。
            if ($packChanged -and -not ($verChanged -or $buildChanged)) {

                $updOut = & $pyExe $updPy --force 2>&1

            } else {

                $updOut = & $pyExe $updPy 2>&1

            }

            foreach ($ln in @($updOut)) {

                if ("$ln" -match '已更新|最新|下载|补丁|写字|失败|错误|Error|error|PATCH|Traceback|!|缺口|重建|汉化包') { Write-Host ('  ' + "$ln") }

            }

        } catch {

            Write-Host ('  更新过程出错：' + $_.Exception.Message)

        } finally {

            $ErrorActionPreference = $oldEA

        }

        $afterVer = Get-PageVersion $index

        $afterBuild = Get-PageBuildId $index

        $afterPatch = ''

        try {

            $st2 = [System.IO.File]::ReadAllText($statePath, [System.Text.Encoding]::UTF8)

            $m4 = [regex]::Match($st2, '"patchVer"\s*:\s*"([^"]+)"')

            if ($m4.Success) { $afterPatch = $m4.Groups[1].Value }

        } catch { }

        $packOk = [bool]($cdnPatch -and $afterPatch -and ($afterPatch -eq $cdnPatch))

        $pageOk = [bool]((($afterVer -and ($afterVer -ne $localVer)) -or ($afterBuild -and ($afterBuild -ne $localBuild))))

        # 官方换了页面就必须看到页面真的变了才算成功；只换到词典不能再报 OK（1.0.78 就是这么假成功的）。

        $needPage = [bool]($verChanged -or $buildChanged)

        $pageDone = [bool]((-not $needPage) -or $pageOk)

        if ($pageDone -and ($pageOk -or $packOk)) {

            Write-Host ('  [OK] 已更新到 ' + $afterVer + '（构建号 ' + $afterBuild + '，汉化包 ' + $afterPatch + '）')

        } elseif ($needPage -and -not $pageOk) {

            Write-Host ('  ! 官方已更新到 ' + $remoteVer + '（' + $remoteBuild + '），但这次没能重打成功，仍用旧页面启动。')

            Write-Host ('    本地 ' + $afterVer + ' / ' + $afterBuild + '，汉化包 ' + $afterPatch + '；对照上文输出的 PATCH FAILED 一行即可定位。')

        } else {

            Write-Host ('  ! 本次没能完成更新（网络或官网问题），仍用旧版本启动。本地汉化包 ' + $afterPatch + '，云端 ' + $cdnPatch)

        }

    } elseif ($remoteVer -and $localVer) {

        Write-Host ('  版本 ' + $localVer + ' 已是最新。')

    }

    Write-Host ''

}



$listener = $null

for ($p = $Port; $p -lt ($Port + 40); $p++) {

    try {

        $l = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $p)

        # 允许复用刚关闭时处于 TIME_WAIT 的端口，减少端口漂移

        try { $l.ExclusiveAddressUse = $false } catch { }

        $l.Start()

        $listener = $l

        $Port = $p

        break

    } catch { }

}

if ($null -eq $listener) {

    Write-Host ''

    Write-Host '  [X] 没有可用的本地端口（已从 8848 起试了 40 个）。'

    Write-Host ''

    Write-Host '      常见原因：'

    Write-Host '      1) 360 安全卫士 / 杀毒软件拦截了本程序的本地监听（最常见）'

    Write-Host '         拦截弹窗里请选"允许"，或把本文件夹加入信任区 / 白名单；'

    Write-Host '      2) 上一个游戏窗口还开着（先关掉旧的黑色命令行窗口）；'

    Write-Host '      3) 端口被别的软件占了（重启电脑能解决大部分情况）。'

    Read-Host '  按回车退出'

    exit 1

}



$url = 'http://127.0.0.1:' + $Port + '/'

$mime = @{

    '.html' = 'text/html; charset=utf-8'

    '.htm'  = 'text/html; charset=utf-8'

    '.js'   = 'application/javascript; charset=utf-8'

    '.css'  = 'text/css; charset=utf-8'

    '.json' = 'application/json; charset=utf-8'

    '.png'  = 'image/png'

    '.webp' = 'image/webp'

    '.ico'  = 'image/x-icon'

}



Write-Host ''

Write-Host '  ============================================'

Write-Host '    FANGUARD 汉化版 已启动'

Write-Host ('    地址：' + $url)

Write-Host '    关闭这个窗口 = 停止服务，游戏窗口会自动关闭'

Write-Host '  ============================================'

if ($Port -ne 8848) {

    Write-Host '    提示：8848 被占用或被安全软件拦了，已自动换到上面的端口'

    Write-Host '          卡组不受影响（存放在 %LOCALAPPDATA%\FANGUARD-cn\decks）'

    Write-Host '  ============================================'

}

Write-Host ''

$noticeB64 = '5pys5rGJ5YyW54mI5Lil56aB55So5LqO5Lu75L2V5ZWG5Lia55So6YCU77yM5YyF5ous5L2G5LiN6ZmQ5LqO5Ye65ZSu44CB5o2G57uR5pS26LS544CBCuS7mOi0ueWimeWQjuS8oOaSreOAgeS7peebiOWIqeS4uuebrueahOeahOebtOaSreaIluW8lea1geOAggror7fli7/lsIbmnKzmlofku7bph43mlrDkuIrkvKDoh7Pku7vkvZXotYTmupDnq5njgIHnvZHnm5jlhazlvIDliIbkuqvmiJbkuozmrKHmiZPljIXliIblj5HjgII='

$noticeText = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($noticeB64))

Write-Host '  ------------- 声明 -------------'

foreach ($nl in ($noticeText -split "`n")) { Write-Host ('  ' + $nl) }

Write-Host '  --------------------------------'

Write-Host ''

Write-Host '  ------- 关于联网校验汉化包 -------'

Write-Host '  这个功能目前是实验性的：启动时只向云端核对一次汉化包版本，'

Write-Host '  有新版才下载约 600 KB 的词典，网页本体仍然由你从官方获取。'

Write-Host '  * 请正常使用，不要频繁刷取。'

Write-Host '  * 校园网 / 公司内网可能拦截外网请求；取不到更新属于网络环境问题，'

Write-Host '    可以先找已经更新好的朋友要一份现成的压缩包。'

Write-Host '  * 除汉化文本或启动器本身出问题，本整合包一般不会重新分发。'

Write-Host '  * 如果官方更新方式变了、导致取不到新包，会重新打包修复这个问题。'

Write-Host '  ----------------------------------'

Write-Host ''



# ---------- 这一版汉化包改了什么（云端 latest.json 的 notesText）----------



$packNotesText = ''



try {



    if ($r2 -and $r2.Content) {



        $mNt = [regex]::Match([string]$r2.Content, '"notesText"\s*:\s*"((?:[^"\\]|\\.)*)"')



        if ($mNt.Success) { $packNotesText = [regex]::Unescape($mNt.Groups[1].Value) }



    }



} catch { }



if (-not $packNotesText) {



    try {



        $ntPath = Join-Path $root 'notes.txt'



        if (Test-Path -LiteralPath $ntPath) { $packNotesText = [System.IO.File]::ReadAllText($ntPath, [System.Text.Encoding]::UTF8) }



    } catch { }



}



if ($packNotesText) {



    try { [System.IO.File]::WriteAllText((Join-Path $root 'notes.txt'), $packNotesText, (New-Object System.Text.UTF8Encoding($false))) } catch { }



    Write-Host '  ------- 这次汉化包更新了什么 -------'



    foreach ($ntl in ($packNotesText -split "`n")) { if ($ntl.Trim().Length -gt 0) { Write-Host ('  ' + $ntl.TrimEnd()) } }



    Write-Host '  ------------------------------------'



    Write-Host ''



}



# 用独立的浏览器配置打开一个「应用窗口」，与你平时用的浏览器互不影响

$prof = Join-Path $env:LOCALAPPDATA 'FANGUARD-cn\browser'

$browserExe = $null

$useBrowser = (-not $env:FANGUARD_NO_BROWSER)

if ($useBrowser) {

    $candidates = @(

        (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),

        (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),

        (Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'),

        (Join-Path ${env:ProgramFiles(x86)} 'Google\Chrome\Application\chrome.exe')

    )

    foreach ($c in $candidates) {

        if ($c -and (Test-Path -LiteralPath $c)) { $browserExe = $c; break }

    }

}



function Start-Game {

    param([switch]$WithWatchdog)

    if (-not $browserExe) {

        try { Start-Process $url } catch { }

        return

    }

    New-Item -ItemType Directory -Path $prof -Force | Out-Null

    $bargs = @(

        ('--app=' + $url),

        ('--user-data-dir=' + $prof),

        '--no-first-run',

        '--no-default-browser-check',

        '--disable-sync',

        '--disable-features=msEdgeFirstRunExperience,msSyncPromo',

        '--window-size=1600,1000',

        '--window-position=60,40'

    )

    try { Start-Process -FilePath $browserExe -ArgumentList $bargs | Out-Null } catch { }

    if (-not $WithWatchdog) { return }

    # 看门狗：本窗口被强行关掉时（脚本来不及收尾），由它负责结束游戏窗口

    try {

        $watch = Join-Path $root 'watch.ps1'

        if (Test-Path -LiteralPath $watch) {

            $token = [guid]::NewGuid().ToString('N')

            $tokenFile = Join-Path $prof 'session.txt'

            try { [System.IO.File]::WriteAllText($tokenFile, $token) } catch { $token = '' }

            Start-Process -FilePath 'powershell' -WindowStyle Hidden -ArgumentList @(

                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',

                '-File', ('"' + $watch + '"'), '-Port', $Port,

                '-Profile', ('"' + $prof + '"'),

                '-Token', ('"' + $token + '"'),

                '-TokenFile', ('"' + $tokenFile + '"')

            ) | Out-Null

        }

    } catch { }

}



function Test-GameAlive {

    if (-not $browserExe) { return $true }

    try {

        $hit = Get-CimInstance Win32_Process -Filter "Name='msedge.exe' or Name='chrome.exe'" -ErrorAction SilentlyContinue |

            Where-Object { $_.CommandLine -and $_.CommandLine.Contains($prof) } |

            Select-Object -First 1

        return ($null -ne $hit)

    } catch {

        return $true

    }

}



function Ask-Reopen {

    Write-Host ''

    Write-Host '  ============================================'

    Write-Host '    游戏窗口已关闭'

    Write-Host '      输入 1  →  重新打开游戏窗口'

    Write-Host '      输入 0  →  关闭这个命令行（停止服务）'

    Write-Host '  ============================================'

    while ($true) {

        $ans = $null

        try { $ans = Read-Host '  请选择 [1/0]' } catch { return $false }

        if ($null -eq $ans) { return $false }

        $ans = $ans.Trim()

        if ($ans -eq '1') { return $true }

        if ($ans -eq '0' -or $ans -eq '') { return $false }

        Write-Host '  只能输入 1 或 0。'

    }

}



function Close-Game-Browser {

    if (-not $browserExe) { return }

    try {

        Get-CimInstance Win32_Process -Filter "Name='msedge.exe' or Name='chrome.exe'" -ErrorAction SilentlyContinue |

            Where-Object { $_.CommandLine -and $_.CommandLine.Contains($prof) } |

            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

    } catch { }

}



# ---------- 卡组 / 座位落盘：游戏原生支持把卡组存成文件 ----------

# 页面会先请求 GET /decks，拿到 kind=vanguard-deck-folder 后把卡组改成存进 decks 文件夹，

# 这样就不再依赖浏览器的 localStorage（换端口、换浏览器、重装 zip 都不会丢）。

# 位置固定放在 %LOCALAPPDATA%\FANGUARD-cn 下，而不是解压目录：

# 这样重新解压到别的文件夹、或者换一份新包，卡组也还在。

$dataDir = $root

if ($env:LOCALAPPDATA) { $dataDir = Join-Path $env:LOCALAPPDATA 'FANGUARD-cn' }

$deckDir = Join-Path $dataDir 'decks'

$seatFile = Join-Path $dataDir 'seat.json'



function Ensure-DeckDir {

    if (-not (Test-Path -LiteralPath $deckDir)) {

        try { New-Item -ItemType Directory -Path $deckDir -Force | Out-Null } catch { }

    }

}



function Get-DeckFile {

    param([string]$Name)

    $safe = $Name

    foreach ($ch in [System.IO.Path]::GetInvalidFileNameChars()) { $safe = $safe.Replace([string]$ch, '_') }

    $safe = ($safe.Trim()).TrimEnd('.')

    if ($safe.Length -gt 60) { $safe = $safe.Substring(0, 60) }

    if ($safe -eq '') { $safe = 'deck' }

    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Name)

    $sha = [System.Security.Cryptography.SHA1]::Create()

    $hash = ([System.BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-', '')

    $sha.Dispose()

    return (Join-Path $deckDir ($safe + '-' + $hash.Substring(0, 8) + '.json'))

}



function Read-DeckFiles {

    $list = @()

    if (-not (Test-Path -LiteralPath $deckDir)) { return $list }

    foreach ($f in @(Get-ChildItem -LiteralPath $deckDir -Filter '*.json' -File -ErrorAction SilentlyContinue)) {

        try {

            $t = [System.IO.File]::ReadAllText($f.FullName, [System.Text.Encoding]::UTF8)

            if ([string]::IsNullOrWhiteSpace($t)) { continue }

            $d = $t | ConvertFrom-Json

            if ($null -ne $d -and ($d.PSObject.Properties.Name -contains 'name')) { $list = @($list) + @($d) }

        } catch { }

    }

    return $list

}



# 有人会在 decks 里再建一层文件夹、把 json 拖进去（资源管理器里手动整理过），

# 那样游戏就读不到了。启动时把这些子文件夹里的卡组挪回 decks 根目录，并删掉空文件夹。

function Flatten-Decks {

    if (-not (Test-Path -LiteralPath $deckDir)) { return }

    try {

        $sub = @(Get-ChildItem -LiteralPath $deckDir -Recurse -File -Filter '*.json' -ErrorAction SilentlyContinue |

            Where-Object { $_.DirectoryName -ne $deckDir })

        foreach ($f in $sub) {

            $target = Join-Path $deckDir $f.Name

            if (Test-Path -LiteralPath $target) {

                $base = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)

                $ext = $f.Extension

                $i = 2

                while (Test-Path -LiteralPath $target) {

                    $target = Join-Path $deckDir ($base + ' (' + $i + ')' + $ext)

                    $i = $i + 1

                }

            }

            try { Move-Item -LiteralPath $f.FullName -Destination $target -Force } catch { }

        }

    } catch { }

    try {

        $dirs = @(Get-ChildItem -LiteralPath $deckDir -Recurse -Directory -ErrorAction SilentlyContinue |

            Sort-Object { $_.FullName.Length } -Descending)

        foreach ($d in $dirs) {

            try {

                if (@(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue).Count -eq 0) {

                    Remove-Item -LiteralPath $d.FullName -Force

                }

            } catch { }

        }

    } catch { }

}



function ConvertTo-JsonText {

    param($Obj)

    try { return ($Obj | ConvertTo-Json -Depth 32 -Compress) } catch { return '{}' }

}



Ensure-DeckDir

Flatten-Decks



# 官方站是纯静态网页，卡组只存在浏览器里（localStorage），没有服务器端文件夹可下载。

# 所以启动时扫一遍本机各浏览器里 fanguard 相关站点留下的 vg-decks，

# 以及 下载/桌面 里导出的卡组 json，把还没有的搬进卡组文件夹。

# 注意：写文件这一步放在 PowerShell 里做（便携版 python 在某些机器上被安全软件

# 限制写 AppData），python 只负责读 leveldb 并把结果以 JSON 打到标准输出。

$impPs1 = Join-Path $root 'import_decks.ps1'

if (Test-Path -LiteralPath $impPs1) {

    try {

        $impOut = & powershell -NoProfile -ExecutionPolicy Bypass -File $impPs1 2>&1

        foreach ($ln in @($impOut)) {

            if ("$ln" -match '已导入') { Write-Host ("  " + "$ln") }

        }

    } catch { }

}



if ($useBrowser) { Start-Game -WithWatchdog }



$code = 0

$graceUntil = (Get-Date).AddSeconds(12)

$nextCheck = (Get-Date).AddSeconds(1)

$miss = 0



try {

    while ($true) {

        $pending = $false

        try { $pending = $listener.Pending() } catch { $pending = $false }



        if (-not $pending) {

            # 没有请求时，每秒看一眼游戏窗口还在不在

            if ((Get-Date) -ge $nextCheck) {

                $nextCheck = (Get-Date).AddSeconds(1)

                if ((Get-Date) -ge $graceUntil) {

                    if (Test-GameAlive) {

                        $miss = 0

                    } else {

                        $miss++

                    }

                    if ($miss -ge 2) {

                        if (Ask-Reopen) {

                            Start-Game

                            $graceUntil = (Get-Date).AddSeconds(12)

                            $miss = 0

                        } else {

                            $code = 42

                            break

                        }

                    }

                }

            }

            Start-Sleep -Milliseconds 50

            continue

        }



        $client = $null

        try {

            $client = $listener.AcceptTcpClient()

            $client.NoDelay = $true

            $client.ReceiveTimeout = 15000

            $stream = $client.GetStream()

            $stream.ReadTimeout = 15000



            # 先读到请求头结束（空行），再按 Content-Length 把请求体读完（POST 的 JSON 要用）

            $acc = New-Object System.IO.MemoryStream

            $buf = New-Object byte[] 8192

            $headerEnd = -1

            $want = -1

            while ($true) {

                $arr = $acc.ToArray()

                if ($headerEnd -lt 0) {

                    for ($i = 0; $i -le ($arr.Length - 4); $i++) {

                        if ($arr[$i] -eq 13 -and $arr[$i + 1] -eq 10 -and $arr[$i + 2] -eq 13 -and $arr[$i + 3] -eq 10) { $headerEnd = $i; break }

                    }

                }

                if ($headerEnd -ge 0) {

                    if ($want -lt 0) {

                        $want = 0

                        $headText0 = [System.Text.Encoding]::UTF8.GetString($arr, 0, $headerEnd)

                        foreach ($hl in ($headText0 -split "`r`n")) {

                            if ($hl -match '(?i)^content-length:\s*(\d+)') { $want = [int]$Matches[1] }

                        }

                    }

                    if (($arr.Length - ($headerEnd + 4)) -ge $want) { break }

                }

                $n = $stream.Read($buf, 0, $buf.Length)

                if ($n -le 0) { break }

                $acc.Write($buf, 0, $n)

            }

            $raw = $acc.ToArray()

            $acc.Dispose()

            if ($headerEnd -lt 0) { continue }

            $headText = [System.Text.Encoding]::UTF8.GetString($raw, 0, $headerEnd)

            $requestLine = (@($headText -split "`r`n") | Select-Object -First 1)

            if ([string]::IsNullOrEmpty($requestLine)) { continue }

            $bodyLen = $raw.Length - ($headerEnd + 4)

            if ($want -gt 0 -and $bodyLen -gt $want) { $bodyLen = $want }

            if ($bodyLen -lt 0) { $bodyLen = 0 }

            $bodyBytes = New-Object byte[] 0

            if ($bodyLen -gt 0) {

                $bodyBytes = New-Object byte[] $bodyLen

                [System.Array]::Copy($raw, ($headerEnd + 4), $bodyBytes, 0, $bodyLen)

            }



            $parts = $requestLine -split ' '

            $method = 'GET'

            $target = '/'

            if ($parts.Length -ge 1) { $method = $parts[0].ToUpper() }

            if ($parts.Length -ge 2) { $target = $parts[1] }

            $rawTarget = $target

            $target = ($target -split '\?')[0]

            if ($target -eq '') { $target = '/' }



            $rel = [System.Uri]::UnescapeDataString($target).TrimStart('/')

            if ($rel -eq '') { $rel = 'index.html' }

            $status = '200 OK'

            $ctype = 'application/octet-stream'

            $body = $null

            $payload = $null

            if ($bodyLen -gt 0) {

                try { $payload = ([System.Text.Encoding]::UTF8.GetString($bodyBytes)) | ConvertFrom-Json } catch { $payload = $null }

            }



            if ($rel -eq 'decks' -and $method -eq 'GET') {

                Ensure-DeckDir

                $decks = Read-DeckFiles

                $ctype = 'application/json; charset=utf-8'

                $body = [System.Text.Encoding]::UTF8.GetBytes((ConvertTo-JsonText ([ordered]@{ kind = 'vanguard-deck-folder'; decks = @($decks) })))

            } elseif ($rel -eq 'decks/save' -and $method -eq 'POST') {

                Ensure-DeckDir

                $deck = $null

                if ($null -ne $payload) { $deck = $payload.deck }

                $deckName = ''

                if ($null -ne $deck) { $deckName = [string]$deck.name }

                if ([string]::IsNullOrWhiteSpace($deckName)) {

                    $status = '400 Bad Request'

                    $ctype = 'application/json; charset=utf-8'

                    $body = [System.Text.Encoding]::UTF8.GetBytes('{"error":"deck name required"}')

                } else {

                    $file = Get-DeckFile $deckName

                    [System.IO.File]::WriteAllText($file, (ConvertTo-JsonText $deck), (New-Object System.Text.UTF8Encoding($false)))

                    $ctype = 'application/json; charset=utf-8'

                    $body = [System.Text.Encoding]::UTF8.GetBytes('{"ok":true}')

                }

            } elseif ($rel -eq 'decks/delete' -and $method -eq 'POST') {

                $delName = ''

                if ($null -ne $payload -and $null -ne $payload.name) { $delName = [string]$payload.name }

                if (-not [string]::IsNullOrWhiteSpace($delName)) {

                    $file = Get-DeckFile $delName

                    try { if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force } } catch { }

                }

                $ctype = 'application/json; charset=utf-8'

                $body = [System.Text.Encoding]::UTF8.GetBytes('{"ok":true}')

            } elseif ($rel -eq 'seat' -and $method -eq 'GET') {

                $seat = $null

                if (Test-Path -LiteralPath $seatFile) {

                    try {

                        $t = [System.IO.File]::ReadAllText($seatFile, [System.Text.Encoding]::UTF8)

                        if (-not [string]::IsNullOrWhiteSpace($t)) { $seat = $t | ConvertFrom-Json }

                    } catch { $seat = $null }

                }

                $ctype = 'application/json; charset=utf-8'

                $body = [System.Text.Encoding]::UTF8.GetBytes((ConvertTo-JsonText ([ordered]@{ kind = 'vanguard-seat-store'; seat = $seat })))

            } elseif ($rel -eq 'seat/save' -and $method -eq 'POST') {

                $seat = $null

                if ($null -ne $payload) { $seat = $payload.seat }

                Ensure-DeckDir

                try {

                    [System.IO.File]::WriteAllText($seatFile, (ConvertTo-JsonText $seat), (New-Object System.Text.UTF8Encoding($false)))

                } catch { }

                $ctype = 'application/json; charset=utf-8'

                $body = [System.Text.Encoding]::UTF8.GetBytes('{"ok":true}')

            } elseif ($rel -eq 'seat/clear' -and $method -eq 'POST') {

                try { if (Test-Path -LiteralPath $seatFile) { Remove-Item -LiteralPath $seatFile -Force } } catch { }

                $ctype = 'application/json; charset=utf-8'

                $body = [System.Text.Encoding]::UTF8.GetBytes('{"ok":true}')

            } elseif ($rel -eq 'alive') {

                # 心跳：立刻回一条 SSE 心跳事件就断开（串行服务不能挂长连接）

                $ctype = 'text/event-stream; charset=utf-8'

                $body = [System.Text.Encoding]::UTF8.GetBytes("retry: 15000`n`n")

            } elseif (($rel -eq '__decklog' -or $rel -like 'decklog-proxy/*') -and $method -eq 'POST') {

                # 两种形式都收：?u=<官方地址>（页面新逻辑）与 /decklog-proxy/<region>/<code>（原版回退逻辑）

                $upstream = ''

                if ($rawTarget -and ($rawTarget -match '[?&]u=([^&]+)')) {

                    $upstream = [System.Uri]::UnescapeDataString($Matches[1])

                } elseif ($rel -like 'decklog-proxy/*') {

                    $seg = $rel -split '/'

                    if ($seg.Length -ge 3 -and $seg[1].Length -gt 0 -and $seg[2].Length -gt 0) {

                        $upstream = Get-DeckLogUrl -Region $seg[1] -Code $seg[2]

                    }

                }

                $okHost = $false

                try {

                    $uObj = [System.Uri]::new($upstream)

                    $okHost = ($uObj.Scheme -eq 'https') -and ($uObj.Host -eq 'decklog.bushiroad.com' -or $uObj.Host -eq 'decklog-en.bushiroad.com')

                } catch { $okHost = $false }

                if (-not $okHost) {

                    $status = '400 Bad Request'

                    $ctype = 'text/plain; charset=utf-8'

                    $body = [System.Text.Encoding]::UTF8.GetBytes('bad decklog url')

                } else {

                    $relay = Get-DeckLogRelay -Url $upstream

                    if ($null -eq $relay.body) {

                        $status = '502 Bad Gateway'

                        $ctype = 'text/plain; charset=utf-8'

                        $body = [System.Text.Encoding]::UTF8.GetBytes('decklog unreachable')

                    } else {

                        $status = if ($relay.code -gt 0) { (('' + $relay.code) + ' OK') } else { '200 OK' }

                        $ctype = 'application/json; charset=utf-8'

                        $body = [System.Text.Encoding]::UTF8.GetBytes($relay.body)

                    }

                }

            } elseif ($rel -eq '__alive' -or $rel.Contains('..') -or -not (Test-Path -LiteralPath (Join-Path $root $rel) -PathType Leaf)) {

                $status = '404 Not Found'

                $body = [System.Text.Encoding]::UTF8.GetBytes('not found')

                $ctype = 'text/plain; charset=utf-8'

            } else {

                $full = Join-Path $root $rel

                $body = [System.IO.File]::ReadAllBytes($full)

                $ext = [System.IO.Path]::GetExtension($full).ToLower()

                if ($mime.ContainsKey($ext)) { $ctype = $mime[$ext] }

            }



            $head = 'HTTP/1.1 ' + $status + "`r`n" +

                    'Content-Type: ' + $ctype + "`r`n" +

                    'Content-Length: ' + $body.Length + "`r`n" +

                    "Cache-Control: no-store`r`n" +

                    "Connection: close`r`n`r`n"

            $headBytes = [System.Text.Encoding]::ASCII.GetBytes($head)

            $stream.Write($headBytes, 0, $headBytes.Length)

            if ($method -ne 'HEAD') { $stream.Write($body, 0, $body.Length) }

            $stream.Flush()

        } catch {

        } finally {

            if ($null -ne $client) {

                try { $client.Close() } catch { }

            }

        }

    }

} finally {

    try { $listener.Stop() } catch { }

    Close-Game-Browser

}

exit $code

