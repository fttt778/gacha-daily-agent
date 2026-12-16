# gacha-daily-agent 一键部署脚本
# 下载 ok-ww（鸣潮）与绝区零一条龙官方 Release，解压到 engines/，并初始化一条龙的 Python 环境。
# 用法: powershell -ExecutionPolicy Bypass -File scripts/install.ps1 [-SkipZzz] [-SkipOkww]
param(
    [switch]$SkipOkww,
    [switch]$SkipZzz
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Engines = Join-Path $Root 'engines'
$Downloads = Join-Path $Engines '_downloads'
$Tools = Join-Path $Engines '_tools'
New-Item -ItemType Directory -Force -Path $Engines, $Downloads, $Tools | Out-Null

function Get-GitHubLatestAsset($Repo, $Pattern) {
    $json = & gh api "repos/$Repo/releases/latest" 2>$null
    if (-not $json) { throw "无法获取 $Repo 最新 Release（检查 gh 登录或网络）" }
    $rel = $json | ConvertFrom-Json
    $asset = $rel.assets | Where-Object { $_.name -match $Pattern } | Select-Object -First 1
    if (-not $asset) { throw "$Repo 最新 Release 中没有匹配 $Pattern 的资产" }
    return $asset
}

function Invoke-Download($Url, $OutFile) {
    if (Test-Path $OutFile) {
        $size = (Get-Item $OutFile).Length
        if ($size -gt 1MB) { Write-Host "[skip] 已存在 $OutFile ($([math]::Round($size/1MB,1)) MB)"; return }
    }
    Write-Host "[get ] $Url"
    & curl.exe -sS -L --retry 5 --retry-all-errors --retry-delay 2 -C - -o $OutFile $Url
    if ($LASTEXITCODE -ne 0) { throw "下载失败: $Url (exit $LASTEXITCODE)" }
}

if (-not $SkipOkww) {
    $okDir = Join-Path $Engines 'ok-ww'
    if (-not (Test-Path (Join-Path $okDir 'ok-ww\ok-ww.exe'))) {
        $asset = Get-GitHubLatestAsset 'ok-oldking/ok-wuthering-waves' 'win32-China-full-.*\.zip$'
        $zip = Join-Path $Downloads $asset.name
        Invoke-Download $asset.browser_download_url $zip
        Write-Host "[unzip] ok-ww -> $okDir"
        Expand-Archive -Path $zip -DestinationPath $okDir -Force
    } else {
        Write-Host "[skip] ok-ww 已部署"
    }
    $okPython = Join-Path $okDir 'ok-ww\data\apps\ok-ww\python\python.exe'
    if (-not (Test-Path $okPython)) { throw "ok-ww 解压后未找到内嵌 Python: $okPython" }
    & $okPython --version
}

if (-not $SkipZzz) {
    $zzDir = Join-Path $Engines 'zzz-od'
    if (-not (Test-Path (Join-Path $zzDir 'ZenlessZoneZero-OneDragon-v2.6.2-Full\pyproject.toml'))) {
        $asset = Get-GitHubLatestAsset 'OneDragon-Anything/ZenlessZoneZero-OneDragon' 'OneDragon-v[0-9.]+-Full\.zip$'
        $zip = Join-Path $Downloads $asset.name
        Invoke-Download $asset.browser_download_url $zip
        Write-Host "[unzip] zzz-od -> $zzDir"
        Expand-Archive -Path $zip -DestinationPath $zzDir -Force
    } else {
        Write-Host "[skip] zzz-od 已解压"
    }
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uv) {
        $uvExe = Join-Path $Tools 'uv.exe'
        if (-not (Test-Path $uvExe)) {
            Write-Host "[get ] uv"
            $uvAsset = Get-GitHubLatestAsset 'astral-sh/uv' 'uv-x86_64-pc-windows-msvc\.zip$'
            $uvZip = Join-Path $Tools 'uv.zip'
            Invoke-Download $uvAsset.browser_download_url $uvZip
            Expand-Archive -Path $uvZip -DestinationPath $Tools -Force
        }
        $uvPath = $uvExe
    } else { $uvPath = $uv.Source }
    $zzRoot = Get-ChildItem $zzDir -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'pyproject.toml') } | Select-Object -First 1 -ExpandProperty FullName
    if (-not $zzRoot) { throw "未找到一条龙项目目录" }
    Push-Location $zzRoot
    try {
        Write-Host "[uv  ] uv sync --group dev (在 $zzRoot)"
        & $uvPath sync --group dev
        if ($LASTEXITCODE -ne 0) { throw "uv sync 失败" }
    } finally { Pop-Location }
    Write-Host "[done] 一条龙环境: $(Join-Path $zzRoot '.venv\Scripts\python.exe')"
}

Write-Host ''
Write-Host '部署完成。下一步：'
Write-Host "  python -m gacha_agent.cli start all"
Write-Host "  python -m gacha_agent.cli doctor"
