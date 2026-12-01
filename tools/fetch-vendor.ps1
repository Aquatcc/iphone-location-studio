# 下载 Leaflet 1.9.4 到 web\vendor\leaflet（让程序离线可用）
# 用法：右键 -> 使用 PowerShell 运行，或在项目根目录执行 powershell -File tools\fetch-vendor.ps1
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$dest = Join-Path $root 'web\vendor\leaflet'
$base = 'https://unpkg.com/leaflet@1.9.4/dist'

New-Item -ItemType Directory -Force -Path (Join-Path $dest 'images') | Out-Null

$files = @(
    'leaflet.js',
    'leaflet.css',
    'images/marker-icon.png',
    'images/marker-icon-2x.png',
    'images/marker-shadow.png',
    'images/layers.png',
    'images/layers-2x.png'
)

foreach ($f in $files) {
    $out = Join-Path $dest ($f -replace '/', '\')
    Invoke-WebRequest -Uri "$base/$f" -OutFile $out -UseBasicParsing
    Write-Host ("  ok  " + $f)
}

Write-Host ""
Write-Host "Leaflet installed to: $dest"
