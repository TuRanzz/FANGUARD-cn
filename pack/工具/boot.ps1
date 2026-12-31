$ErrorActionPreference = 'SilentlyContinue'
$root = $PSScriptRoot
if (-not $root) { $root = Split-Path -Parent $MyInvocation.MyCommand.Path }

function Initialize-FgLog {
    param([string]$Component = 'boot')
    try {
        if ($script:FgLogFile) { return }
        $dir = $env:FG_LOG_DIR
        if ([string]::IsNullOrWhiteSpace($dir)) { $dir = Join-Path $PSScriptRoot 'logs' }
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        $file = $env:FG_LOG
        if ([string]::IsNullOrWhiteSpace($file)) {
            $ts = Get-Date -Format 'yyyyMMdd_HHmmss'
            $file = Join-Path $dir ('启动_' + $ts + '.log')
            $seq = 2
            while (Test-Path -LiteralPath $file) { $file = Join-Path $dir ('启动_' + $ts + '_' + $seq + '.log'); $seq = $seq + 1 }
        }
        if (-not (Test-Path -LiteralPath $file)) { [IO.File]::WriteAllText($file, '', (New-Object System.Text.UTF8Encoding($false))) }
        $script:FgLogFile = $file
        $script:FgLogDir = $dir
        $script:FgLogTxt = Join-Path $dir 'log.txt'
        $script:FgLogComponent = $Component
        try {
            $logs = @(Get-ChildItem -LiteralPath $dir -Filter '启动_*.log' -File -ErrorAction SilentlyContinue | Sort-Object Name -Descending)
            if ($logs.Count -gt 3) {
                for ($i = 3; $i -lt $logs.Count; $i++) {
                    if ($logs[$i].FullName -ne $file) { Remove-Item -LiteralPath $logs[$i].FullName -Force -ErrorAction SilentlyContinue }
                }
            }
        } catch { }
        try { [IO.File]::Copy($file, $script:FgLogTxt, $true) } catch { }
    } catch { }
}

function Write-FgLog {
    param([string]$Level = 'INFO', [string]$Stage = '', [string]$Message = '')
    try {
        if (-not $script:FgLogFile) { Initialize-FgLog }
        $enc = New-Object System.Text.UTF8Encoding($false)
        $text = '' + $Message
        if ($text.Length -gt 12000) { $text = $text.Substring(0, 12000) + ' ...[单条过长已截断]' }
        $stamp = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff')
        $sb = New-Object System.Text.StringBuilder
        foreach ($ln in ($text -replace "`r", '' -split "`n")) {
            $null = $sb.Append($stamp + ' [' + $Level + '] [' + $Stage + '] ' + $ln + "`r`n")
        }
        [IO.File]::AppendAllText($script:FgLogFile, $sb.ToString(), $enc)
        if ($script:FgLogTxt) { try { [IO.File]::Copy($script:FgLogFile, $script:FgLogTxt, $true) } catch { } }
    } catch { }
}

function Write-FgHeader {
    param([string]$Title = '')
    Write-FgLog 'INFO' 'SESSION' '======================================================================'
    Write-FgLog 'INFO' 'SESSION' ('■ ' + $Title + ' | ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'))
    Write-FgLog 'INFO' 'SESSION' ('■ 日志文件 ' + $script:FgLogFile)
    Write-FgLog 'INFO' 'SESSION' '======================================================================'
}

function Write-FgEnv {
    param([string]$Stage = 'ENV')
    try {
        $adm = '?'
        try { $adm = (([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) } catch { }
        $osCap = ''; $osArch = ''
        try { $o = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop; $osCap = '' + $o.Caption + ' ' + $o.Version + ' build ' + $o.BuildNumber; $osArch = '' + $o.OSArchitecture } catch { }
        if (-not $osCap) { $osCap = [System.Environment]::OSVersion.VersionString }
        $bit = '32bit'; if ([Environment]::Is64BitProcess) { $bit = '64bit' }
        Write-FgLog 'ENV' $Stage ('操作系统=' + $osCap + ' ' + $osArch + ' | CLR=' + [System.Environment]::Version + ' | PowerShell=' + ('' + $PSVersionTable.PSVersion) + ' | 进程=' + $bit + ' | PID=' + $PID)
        Write-FgLog 'ENV' $Stage ('用户=' + $env:USERNAME + ' | 管理员=' + $adm + ' | 区域=' + [Globalization.CultureInfo]::CurrentCulture.Name + ' | 控制台编码=' + [Console]::OutputEncoding.WebName + ' | 代码页=' + [Console]::OutputEncoding.CodePage)
        Write-FgLog 'ENV' $Stage ('当前目录=' + (Get-Location).Path + ' | 脚本目录=' + $PSScriptRoot + ' | 日志目录=' + $script:FgLogDir)
        Write-FgLog 'ENV' $Stage ('TEMP=' + $env:TEMP + ' | LOCALAPPDATA=' + $env:LOCALAPPDATA + ' | ProgramFiles=' + $env:ProgramFiles + ' | ProgramFiles(x86)=' + ${env:ProgramFiles(x86)})
        Write-FgLog 'ENV' $Stage ('执行策略=' + [string](Get-ExecutionPolicy) + ' | 进程命令行=' + [Environment]::CommandLine)
        Write-FgLog 'ENV' $Stage ('FG_LOG_DIR=' + $env:FG_LOG_DIR + ' | FG_LOG=' + $env:FG_LOG + ' | FG_LOG_FROM_BOOT=' + $env:FG_LOG_FROM_BOOT + ' | FANGUARD_NO_BROWSER=' + $env:FANGUARD_NO_BROWSER + ' | FG_DRYRUN=' + $env:FG_DRYRUN)
        foreach ($cn in @('powershell', 'pwsh', 'curl.exe', 'python')) {
            $g = $null
            try { $g = Get-Command $cn -ErrorAction SilentlyContinue | Select-Object -First 1 } catch { }
            $src = '未找到'
            if ($g) { $src = '' + $g.Source }
            Write-FgLog 'ENV' $Stage ('Get-Command ' + $cn + ' = ' + $src)
        }
    } catch { Write-FgLog 'WARN' $Stage ('环境信息采集异常: ' + $_.Exception.Message) }
}

Initialize-FgLog 'boot'
Write-FgHeader 'boot.ps1 启动'
Write-FgLog 'STEP' 'BOOT' ('boot.ps1 进入 | 调用行=' + ($MyInvocation.Line) + ' | 参数=' + ($args -join ' '))
Write-FgEnv 'BOOT-ENV'

$sv  = Join-Path $root 'serve.ps1'
$up  = Join-Path $root 'tools\updater\update.py'
$ix  = Join-Path $root 'index.html'
$B   = 'https://fanguard-cn-1317896332.cos.ap-guangzhou.myqcloud.com/'
$st  = Join-Path $root '.bootstate'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

$curlSrc = '未找到'
$curlCmd = Get-Command curl.exe -ErrorAction SilentlyContinue
if ($curlCmd) { $curlSrc = '' + $curlCmd.Source }
Write-FgLog 'INFO' 'BOOT' ('关键路径: serve.ps1=' + (Test-Path -LiteralPath $sv) + ' | update.py=' + (Test-Path -LiteralPath $up) + ' | index.html=' + (Test-Path -LiteralPath $ix) + ' | .bootstate=' + (Test-Path -LiteralPath $st) + ' | offline.txt=' + (Test-Path -LiteralPath (Join-Path $root 'offline.txt')))
Write-FgLog 'INFO' 'BOOT' ('curl.exe=' + $curlSrc + ' | 工具目录=' + $root)

function Get-Text([string]$url) {
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $cu = Get-Command curl.exe -ErrorAction SilentlyContinue
  if ($cu) {
    $tj = Join-Path $env:TEMP ('fg_' + [guid]::NewGuid().ToString('N') + '.txt')
    $te = $tj + '.err'
    $null = & curl.exe -sS --max-time 12 -A 'FANGUARD-cn' -o $tj $url 2>$te
    $rc = $LASTEXITCODE
    $err = ''
    if (Test-Path -LiteralPath $te) { try { $err = ([IO.File]::ReadAllText($te)).Trim() } catch { }; Remove-Item -LiteralPath $te -Force }
    if ((Test-Path -LiteralPath $tj) -and ((Get-Item -LiteralPath $tj).Length -gt 20)) {
      $t = [IO.File]::ReadAllText($tj)
      $len = (Get-Item -LiteralPath $tj).Length
      Remove-Item -LiteralPath $tj -Force
      $sw.Stop()
      Write-FgLog 'OK' 'NET' ('curl 成功 url=' + $url + ' 耗时=' + $sw.ElapsedMilliseconds + 'ms 字节=' + $len + ' rc=' + $rc)
      return $t
    }
    $szTmp = -1
    if (Test-Path -LiteralPath $tj) { try { $szTmp = (Get-Item -LiteralPath $tj).Length } catch { } }
    Write-FgLog 'WARN' 'NET' ('curl 未取到内容 url=' + $url + ' rc=' + $rc + ' stderr=' + $err + ' 字节=' + $szTmp)
    if (Test-Path -LiteralPath $tj) { Remove-Item -LiteralPath $tj -Force }
  } else {
    Write-FgLog 'WARN' 'NET' '本机没有 curl.exe，改用 Invoke-WebRequest'
  }
  try {
    $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 12
    $sw.Stop()
    $code = 0; try { $code = [int]$r.StatusCode } catch { }
    Write-FgLog 'OK' 'NET' ('IWR 成功 url=' + $url + ' 耗时=' + $sw.ElapsedMilliseconds + 'ms HTTP=' + $code + ' 字节=' + (('' + $r.Content).Length))
    return $r.Content
  } catch { $sw.Stop(); Write-FgLog 'WARN' 'NET' ('IWR 失败 url=' + $url + ' 耗时=' + $sw.ElapsedMilliseconds + 'ms 异常=' + $_.Exception.Message); return $null }
}

function Compare-PatchTag {
  param([string]$A, [string]$B)
  if (-not $A -or -not $B) { return $null }
  $ma = [regex]::Match($A, '(?i)^p(\d+)(?:-(\d+))?')
  $mb = [regex]::Match($B, '(?i)^p(\d+)(?:-(\d+))?')
  if (-not $ma.Success -or -not $mb.Success) { return $null }
  $na = [int]$ma.Groups[1].Value; $nb = [int]$mb.Groups[1].Value
  if ($na -ne $nb) { return [Math]::Sign($na - $nb) }
  $sa = 0; $sb = 0
  if ($ma.Groups[2].Success -and $ma.Groups[2].Value) { $sa = [int]$ma.Groups[2].Value }
  if ($mb.Groups[2].Success -and $mb.Groups[2].Value) { $sb = [int]$mb.Groups[2].Value }
  return [Math]::Sign($sa - $sb)
}

function Get-ShaOf([string]$json, [string]$name) {
  $pat = '"' + [regex]::Escape($name) + '"\s*:\s*\{[^}]*?"sha256"\s*:\s*"([0-9a-f]{64})"'
  $m = [regex]::Match($json, $pat)
  if ($m.Success) { return $m.Groups[1].Value }
  return ''
}

function Fetch-Entry([string]$zipUrl, [string]$entry, [string]$dest) {
  $tz = Join-Path $env:TEMP ('fg_' + [guid]::NewGuid().ToString('N') + '.zip')
  $te = $tz + '.err'
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $cu = Get-Command curl.exe -ErrorAction SilentlyContinue
  if ($cu) { $null = & curl.exe -sS -L --max-time 180 -A 'FANGUARD-cn' -o $tz $zipUrl 2>$te }
  if ((-not (Test-Path -LiteralPath $tz)) -or ((Get-Item -LiteralPath $tz).Length -lt 1000)) {
    if (Test-Path -LiteralPath $te) { try { Write-FgLog 'WARN' 'NET' ('curl 下载 zip 失败 entry=' + $entry + ' stderr=' + ([IO.File]::ReadAllText($te)).Trim()) } catch { } }
    try { Invoke-WebRequest -Uri $zipUrl -OutFile $tz -UseBasicParsing -TimeoutSec 180 } catch { Write-FgLog 'WARN' 'NET' ('IWR 下载 zip 失败 entry=' + $entry + ' 异常=' + $_.Exception.Message) }
  }
  if (Test-Path -LiteralPath $te) { Remove-Item -LiteralPath $te -Force }
  if (-not (Test-Path -LiteralPath $tz)) { Write-FgLog 'ERR' 'NET' ('zip 没下载下来 url=' + $zipUrl + ' entry=' + $entry); return $false }
  $zlen = 0
  try { $zlen = (Get-Item -LiteralPath $tz).Length } catch { }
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
      $sw.Stop()
      Write-FgLog 'OK' 'NET' ('zip 内抽出自愈文件 entry=' + $entry + ' -> ' + $dest + ' 耗时=' + $sw.ElapsedMilliseconds + 'ms zip字节=' + $zlen + ' 条目字节=' + $e.Length)
    } else {
      $sw.Stop()
      Write-FgLog 'ERR' 'NET' ('zip 里找不到条目 entry=' + $entry + ' zip字节=' + $zlen + ' 耗时=' + $sw.ElapsedMilliseconds + 'ms')
    }
    $z.Dispose()
  } catch { Write-FgLog 'ERR' 'NET' ('解压自愈文件失败 entry=' + $entry + ' 异常=' + $_.Exception.Message) }
  Remove-Item -LiteralPath $tz -Force
  return $ok
}

# ---- 1) 这个 index.html 是不是已经打好的成品页
$fin = $false
$lenIdx = -1
$ixExists = Test-Path -LiteralPath $ix
if ($ixExists) {
  try { $lenIdx = (Get-Item -LiteralPath $ix).Length } catch { }
  if ($lenIdx -gt 1000) {
    $n = [Math]::Min(2097152, $lenIdx)
    try {
      $fs = [IO.File]::OpenRead($ix)
      $fs.Seek($lenIdx - $n, 'Begin') | Out-Null
      $buf = New-Object byte[] $n
      $fs.Read($buf, 0, $n) | Out-Null
      $fs.Close()
      $tail = [Text.Encoding]::UTF8.GetString($buf)
      if ($tail.Contains('FGC-TRACKER') -or $tail.Contains('fgct-js')) { $fin = $true }
    } catch { Write-FgLog 'WARN' 'BOOT' ('读取 index.html 末尾失败: ' + $_.Exception.Message) }
  }
}
Write-FgLog 'INFO' 'BOOT' ('index.html 检查: 存在=' + $ixExists + ' 字节=' + $lenIdx + ' 成品页标记=' + $fin)
if ($fin) {
  Write-Host '  本地页面已经是打好的中文成品，跳过汉化包版本对比。' -ForegroundColor DarkGray
} else {
  Write-Host '  本地页面是官方原始页，交给更新器处理。' -ForegroundColor DarkGray
}

# ---- 2) 启动器两件（serve.ps1 / update.py）自愈
if (Test-Path -LiteralPath (Join-Path $root 'offline.txt')) {
  Write-FgLog 'INFO' 'BOOT' '发现 offline.txt：跳过联网自愈（离线模式）'
  Write-Host '  检测到 offline.txt，跳过联网检查。' -ForegroundColor DarkGray
} else {
  $need = $true
  if (Test-Path -LiteralPath $st) {
    $ageH = -1
    try { $ageH = ((Get-Date) - (Get-Item -LiteralPath $st).LastWriteTime).TotalHours } catch { }
    Write-FgLog 'INFO' 'BOOT' ('距上次启动器自愈检查 ' + [math]::Round($ageH, 2) + ' 小时（6 小时内不重复检查）')
    if ($ageH -lt 6) { $need = $false }
  } else {
    Write-FgLog 'INFO' 'BOOT' '还没有 .bootstate：本次要做启动器自愈检查'
  }
  if ($need) {
    Write-FgLog 'STEP' 'BOOT' ('开始取云端清单 ' + $B + 'cn/latest.json')
    $j = Get-Text ($B + 'cn/latest.json')
    if (-not $j) {
      Write-FgLog 'WARN' 'BOOT' '取不到云端清单（网络问题），跳过启动器自愈，直接启动'
      Write-Host '  取不到云端清单（网络问题），直接启动。' -ForegroundColor DarkGray
    } else {
      $pk = [regex]::Match($j, '"file"\s*:\s*"([^"]+\.zip)"')
      $zipUrl = ''
      if ($pk.Success) { $zipUrl = $B + 'cn/' + $pk.Groups[1].Value }
      Write-FgLog 'INFO' 'BOOT' ('云端清单 file=' + $pk.Groups[1].Value + ' zipUrl=' + $zipUrl)
      $pairs = @(
        @('selfupdate/serve.ps1', $sv),
        @('selfupdate/update.py', $up)
      )
      $fgBootCldTag = ''
      try { $fgBootCldTag = [regex]::Match($j, '"patchVer"\s*:\s*"([^"]+)"').Groups[1].Value } catch { }
      $fgBootLocTag = ''
      if (Test-Path -LiteralPath $sv) { try { $fgBootLocTag = [regex]::Match([IO.File]::ReadAllText($sv), "FG_PATCH_TAG\s*=\s*'([^']+)'").Groups[1].Value } catch { } }
      $fgBootCmp = $null
      try { $fgBootCmp = Compare-PatchTag $fgBootCldTag $fgBootLocTag } catch { }
      $fgBootCloudOlder = (($null -ne $fgBootCmp) -and ($fgBootCmp -lt 0))
      if ($fgBootCloudOlder) {
        Write-FgLog 'INFO' 'BOOT' ('云端补丁 ' + $fgBootCldTag + ' 比本机 ' + $fgBootLocTag + ' 旧：跳过启动器文件覆盖（不降级）')
        Write-Host '  云端补丁版本比本机旧，跳过启动器覆盖（不降级）。' -ForegroundColor DarkGray
      }
      $fixed = 0
      if (-not $fgBootCloudOlder) {
      foreach ($p in $pairs) {
        $key = $p[0]; $path = $p[1]
        $want = Get-ShaOf $j $key
        if (-not $want) { Write-FgLog 'WARN' 'BOOT' ('云端清单里没有 ' + $key + ' 的 sha256，跳过自愈'); continue }
        $have = ''
        if (Test-Path -LiteralPath $path) { $have = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLower() }
        $haveShown = $have
        if (-not $haveShown) { $haveShown = '(缺文件)' }
        Write-FgLog 'INFO' 'BOOT' ('启动器文件 ' + $key + ' 本地sha=' + $haveShown + ' 云端sha=' + $want + ' 需要更新=' + ($have -ne $want))
        if ($key -eq 'selfupdate/serve.ps1' -and $have -ne $want -and (Test-Path -LiteralPath $path)) {
          $fgLocTag = ''; $fgCldTag = ''
          try { $fgLocTag = [regex]::Match([IO.File]::ReadAllText($path), "FG_PATCH_TAG\s*=\s*'([^']+)'").Groups[1].Value } catch { }
          try { $fgCldTag = [regex]::Match($j, '"patchVer"\s*:\s*"([^"]+)"').Groups[1].Value } catch { }
          if ($fgLocTag -and $fgCldTag -and $fgLocTag -eq $fgCldTag) {
            Write-FgLog 'INFO' 'BOOT' ('本地启动器已是同版新版（' + $fgLocTag + '），跳过云端覆盖 ' + $key)
            Write-Host '  本地启动器已是同版新版，跳过云端覆盖。' -ForegroundColor DarkGray
            continue
          }
        }
        if ($have -ne $want) {
          if ($zipUrl) {
            if (Fetch-Entry $zipUrl $key $path) {
              $now = ''
              try { $now = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLower() } catch { }
              if ($now -eq $want) { $fixed++; Write-Host ('  启动器文件已更新：' + (Split-Path -Leaf $path)) -ForegroundColor Green; Write-FgLog 'OK' 'BOOT' ('启动器文件更新成功 ' + $key + ' 新sha=' + $now) }
              else { Write-FgLog 'ERR' 'BOOT' ('启动器文件更新后校验不一致 ' + $key + ' 实际=' + $now + ' 期望=' + $want) }
            } else {
              Write-FgLog 'ERR' 'BOOT' ('启动器文件下载/解压失败 ' + $key + ' zipUrl=' + $zipUrl)
            }
          } else {
            Write-FgLog 'ERR' 'BOOT' ('云端清单没有 file 字段，无法更新 ' + $key)
          }
        }
      }
      }
      if ($fixed -eq 0) { Write-Host '  启动器已是最新。' -ForegroundColor DarkGray }
      Write-FgLog 'INFO' 'BOOT' ('启动器自愈结束：更新文件数=' + $fixed)
      Set-Content -LiteralPath $st -Value (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') -Encoding ASCII
    }
  } else {
    Write-FgLog 'INFO' 'BOOT' '自愈检查在 6 小时窗口内，本次跳过'
  }
}

# ---- 3) 交给 serve.ps1
if ($env:FG_DRYRUN -eq '1') {
  Write-FgLog 'INFO' 'BOOT' 'FG_DRYRUN=1：只做检查，不启动游戏（dryrun 结束）'
  Write-Host '  [dryrun] 只做检查，不启动游戏。' -ForegroundColor Gray
  exit 0
}
if (Test-Path -LiteralPath $sv) {
  Write-FgLog 'STEP' 'BOOT' '把控制权交给 serve.ps1，等待其退出…'
  $env:FG_LOG_FROM_BOOT = '1'
  $__sw = [Diagnostics.Stopwatch]::StartNew()
  & $sv
  $__rc = $LASTEXITCODE
  $__sw.Stop()
  Write-FgLog 'STEP' 'BOOT' ('serve.ps1 结束 退出码=' + $__rc + ' boot->serve 历时=' + [math]::Round($__sw.Elapsed.TotalSeconds, 1) + 's')
  exit $__rc
} else {
  Write-FgLog 'ERR' 'BOOT' ('找不到 ' + $sv + '，压缩包可能没解压完整')
  Write-Host '  [X] 找不到 工具\serve.ps1，压缩包可能没解压完整。' -ForegroundColor Red
  exit 1
}
