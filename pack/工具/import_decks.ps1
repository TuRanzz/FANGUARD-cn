param([switch]$Force)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$dataDir = $root
if ($env:LOCALAPPDATA) { $dataDir = Join-Path $env:LOCALAPPDATA 'FANGUARD-cn' }
$deckDir = Join-Path $dataDir 'decks'
if (-not (Test-Path -LiteralPath $deckDir)) {
    try { New-Item -ItemType Directory -Path $deckDir -Force | Out-Null } catch { }
}

$py = Join-Path $root 'tools\python\python.exe'
$sc = Join-Path $root 'tools\updater\import_decks.py'
if (-not (Test-Path -LiteralPath $py)) { Write-Host '  [X] 缺少 tools\python，请把整个文件夹一起解压。'; exit 1 }
if (-not (Test-Path -LiteralPath $sc)) { Write-Host '  [X] 缺少 tools\updater\import_decks.py'; exit 1 }

if (-not $Force) {
    $exists = @(Get-ChildItem -LiteralPath $deckDir -Filter '*.json' -File -ErrorAction SilentlyContinue)
    if ($exists.Count -gt 0) {
        Write-Host ('  【卡组】卡组文件夹里已有 ' + $exists.Count + ' 副，跳过自动导入。')
        exit 0
    }
}

$env:PYTHONIOENCODING = 'utf-8'
# 便携 python 吐的是 UTF-8，PowerShell 默认按控制台代码页(936)解码会把中文卡组名弄乱，
# 这里临时把控制台输出编码切成 UTF-8，读完再切回来。
$oldEnc = [Console]::OutputEncoding
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$raw = & $py $sc --emit 2>&1
try { [Console]::OutputEncoding = $oldEnc } catch { }
$json = (@($raw) -join "`n").Trim()
$i = $json.IndexOf('[')
if ($i -lt 0) { Write-Host '  【卡组】没有找到可导入的卡组。'; exit 0 }
$json = $json.Substring($i)

$decks = $null
try { $decks = $json | ConvertFrom-Json } catch { Write-Host '  【卡组】数据解析失败。'; exit 0 }
if ($null -eq $decks) { Write-Host '  【卡组】没有找到可导入的卡组。'; exit 0 }

$added = 0
foreach ($d in @($decks)) {
    $name = [string]$d.name
    if (-not $name) { continue }
    if (@($d.main).Count -eq 0) { continue }
    $safe = $name
    foreach ($ch in [System.IO.Path]::GetInvalidFileNameChars()) { $safe = $safe.Replace([string]$ch, '_') }
    $safe = ($safe.Trim()).TrimEnd('.')
    if ($safe.Length -gt 60) { $safe = $safe.Substring(0, 60) }
    if ($safe -eq '') { $safe = 'deck' }
    $sha = [System.Security.Cryptography.SHA1]::Create()
    $hash = ([System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($name)))).Replace('-', '')
    $sha.Dispose()
    $file = Join-Path $deckDir ($safe + '-' + $hash.Substring(0, 8) + '.json')
    if (Test-Path -LiteralPath $file) { continue }
    try {
        $text = $d | ConvertTo-Json -Depth 32 -Compress
        [System.IO.File]::WriteAllText($file, $text, (New-Object System.Text.UTF8Encoding($false)))
        $added = $added + 1
        Write-Host ('  【卡组】已导入：' + $name + '（主卡组 ' + @($d.main).Count + ' 张）')
    } catch {
        Write-Host ('  【卡组】写入失败：' + $name)
    }
}
if ($added -eq 0) { Write-Host '  【卡组】没有需要导入的新卡组。' }
exit 0
