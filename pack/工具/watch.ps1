param([int]$Port = 8848, [string]$Profile = '', [string]$Token = '', [string]$TokenFile = '')
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }; try { $OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
trap { Write-Host ''; Write-Host ('  [X] ' + $_.Exception.Message) -ForegroundColor Red; Write-Host ''; Read-Host '按回车退出' | Out-Null; exit 1 }

# 独立看门狗：主服务一旦消失（包括窗口被强行关闭），就结束本程序打开的游戏窗口。
# 每次启动写入新的 Token，旧看门狗发现 Token 变了就自行退出，避免误杀新窗口。
function Get-Token {
    if ($TokenFile -eq '' -or -not (Test-Path -LiteralPath $TokenFile)) { return '' }
    try { return ([System.IO.File]::ReadAllText($TokenFile)).Trim() } catch { return '' }
}

$bad = 0
for ($i = 0; $i -lt 7200; $i++) {
    Start-Sleep -Milliseconds 1000
    if ($Token -ne '' -and (Get-Token) -ne $Token) { break }
    $ok = $false
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $ar = $c.BeginConnect('127.0.0.1', $Port, $null, $null)
        if ($ar.AsyncWaitHandle.WaitOne(700)) {
            $c.EndConnect($ar)
            $ok = $true
        }
        $c.Close()
    } catch {
        $ok = $false
    }
    if ($ok) {
        $bad = 0
        continue
    }
    $bad++
    if ($bad -lt 2) { continue }
    if ($Token -ne '' -and (Get-Token) -ne $Token) { break }
    if ($Profile -ne '') {
        try {
            Get-CimInstance Win32_Process -Filter "Name='msedge.exe' or Name='chrome.exe'" -ErrorAction SilentlyContinue |
                Where-Object { $_.CommandLine -and $_.CommandLine.Contains($Profile) } |
                ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        } catch { }
    }
    if ($TokenFile -ne '' -and (Get-Token) -eq $Token) {
        try { Remove-Item -LiteralPath $TokenFile -Force -ErrorAction SilentlyContinue } catch { }
    }
    break
}
