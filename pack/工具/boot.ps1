
$ErrorActionPreference = 'SilentlyContinue'
$root = $PSScriptRoot
if (-not $root) { $root = Split-Path -Parent $MyInvocation.MyCommand.Path }
$sv  = Join-Path $root 'serve.ps1'
$up  = Join-Path $root 'tools\updater\update.py'
$ix  = Join-Path $root 'index.html'
$B   = 'https://fanguard-cn-1317896332.cos.ap-guangzhou.myqcloud.com/'
$st  = Join-Path $root '.bootstate'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

function Get-Text([string]$url) {
  $cu = Get-Command curl.exe -ErrorAction SilentlyContinue
  if ($cu) {
    $tj = Join-Path $env:TEMP ('fg_' + [guid]::NewGuid().ToString('N') + '.txt')
    & curl.exe -sS --max-time 12 -A 'FANGUARD-cn' -o $tj $url 2>$null
    if ((Test-Path -LiteralPath $tj) -and ((Get-Item -LiteralPath $tj).Length -gt 20)) {
      $t = [IO.File]::ReadAllText($tj)
      Remove-Item -LiteralPath $tj -Force
      return $t
    }
    if (Test-Path -LiteralPath $tj) { Remove-Item -LiteralPath $tj -Force }
  }
  try { return (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 12).Content } catch { return $null }
}

function Get-ShaOf([string]$json, [string]$name) {
  $pat = '"' + [regex]::Escape($name) + '"\s*:\s*\{[^}]*?"sha256"\s*:\s*"([0-9a-f]{64})"'
  $m = [regex]::Match($json, $pat)
  if ($m.Success) { return $m.Groups[1].Value }
  return ''
}

function Fetch-Entry([string]$zipUrl, [string]$entry, [string]$dest) {
  $tz = Join-Path $env:TEMP ('fg_' + [guid]::NewGuid().ToString('N') + '.zip')
  $cu = Get-Command curl.exe -ErrorAction SilentlyContinue
  if ($cu) { & curl.exe -sS -L --max-time 180 -A 'FANGUARD-cn' -o $tz $zipUrl 2>$null }
  if ((-not (Test-Path -LiteralPath $tz)) -or ((Get-Item -LiteralPath $tz).Length -lt 1000)) {
    try { Invoke-WebRequest -Uri $zipUrl -OutFile $tz -UseBasicParsing -TimeoutSec 180 } catch {}
  }
  if (-not (Test-Path -LiteralPath $tz)) { return $false }
  $ok = $false
  try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead($tz)
    $e = $z.Entries | Where-Object { $_.FullName.Replace('\','/').EndsWith($entry) } | Select-Object -First 1
    if ($e) {
      $d = Split-Path -Parent $dest
      if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
      [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $dest, $true)
      $ok = $true
    }
    $z.Dispose()
  } catch {}
  Remove-Item -LiteralPath $tz -Force
  return $ok
}

# ---- 1) 这个 index.html 是不是已经打好的成品页
$fin = $false
if (Test-Path -LiteralPath $ix) {
  $len = (Get-Item -LiteralPath $ix).Length
  if ($len -gt 1000) {
    $n = [Math]::Min(2097152, $len)
    $fs = [IO.File]::OpenRead($ix)
    $fs.Seek($len - $n, 'Begin') | Out-Null
    $buf = New-Object byte[] $n
    $fs.Read($buf, 0, $n) | Out-Null
    $fs.Close()
    $tail = [Text.Encoding]::UTF8.GetString($buf)
    if ($tail.Contains('FGC-TRACKER') -or $tail.Contains('fgct-js')) { $fin = $true }
  }
}
if ($fin) {
  Write-Host '  本地页面已经是打好的中文成品，跳过汉化包版本对比。' -ForegroundColor DarkGray
} else {
  Write-Host '  本地页面是官方原始页，交给更新器处理。' -ForegroundColor DarkGray
}

# ---- 2) 启动器两件（serve.ps1 / update.py）自愈
if (Test-Path -LiteralPath (Join-Path $root 'offline.txt')) {
  Write-Host '  检测到 offline.txt，跳过联网检查。' -ForegroundColor DarkGray
} else {
  $need = $true
  if (Test-Path -LiteralPath $st) {
    if (((Get-Date) - (Get-Item -LiteralPath $st).LastWriteTime).TotalHours -lt 6) { $need = $false }
  }
  if ($need) {
    $j = Get-Text ($B + 'cn/latest.json')
    if (-not $j) {
      Write-Host '  取不到云端清单（网络问题），直接启动。' -ForegroundColor DarkGray
    } else {
      $pk = [regex]::Match($j, '"file"\s*:\s*"([^"]+\.zip)"')
      $zipUrl = ''
      if ($pk.Success) { $zipUrl = $B + 'cn/' + $pk.Groups[1].Value }
      $pairs = @(
        @('selfupdate/serve.ps1', $sv),
        @('selfupdate/update.py', $up)
      )
      $fixed = 0
      foreach ($p in $pairs) {
        $key = $p[0]; $path = $p[1]
        $want = Get-ShaOf $j $key
        if (-not $want) { continue }
        $have = ''
        if (Test-Path -LiteralPath $path) { $have = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLower() }
        if ($have -ne $want) {
          if ($zipUrl) {
            if (Fetch-Entry $zipUrl $key $path) {
              $now = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLower()
              if ($now -eq $want) { $fixed++; Write-Host ('  启动器文件已更新：' + (Split-Path -Leaf $path)) -ForegroundColor Green }
            }
          }
        }
      }
      if ($fixed -eq 0) { Write-Host '  启动器已是最新。' -ForegroundColor DarkGray }
      Set-Content -LiteralPath $st -Value (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') -Encoding ASCII
    }
  }
}

# ---- 3) 交给 serve.ps1
if ($env:FG_DRYRUN -eq '1') {
  Write-Host '  [dryrun] 只做检查，不启动游戏。' -ForegroundColor Gray
  exit 0
}
if (Test-Path -LiteralPath $sv) {
  & $sv
  exit $LASTEXITCODE
} else {
  Write-Host '  [X] 找不到 工具\serve.ps1，压缩包可能没解压完整。' -ForegroundColor Red
  exit 1
}
