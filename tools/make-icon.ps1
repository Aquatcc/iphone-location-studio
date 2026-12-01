# 生成 icon.ico（256x256 定位图标），供 exe 与快捷方式使用
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ico = Join-Path $root 'icon.ico'

$sz = 256
$bmp = New-Object System.Drawing.Bitmap($sz, $sz)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = 'AntiAlias'
$g.Clear([System.Drawing.Color]::Transparent)

# 圆角底板
$path = New-Object System.Drawing.Drawing2D.GraphicsPath
$r = 58
$path.AddArc(0, 0, $r * 2, $r * 2, 180, 90)
$path.AddArc($sz - $r * 2 - 1, 0, $r * 2, $r * 2, 270, 90)
$path.AddArc($sz - $r * 2 - 1, $sz - $r * 2 - 1, $r * 2, $r * 2, 0, 90)
$path.AddArc(0, $sz - $r * 2 - 1, $r * 2, $r * 2, 90, 90)
$path.CloseFigure()

$bg = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
    (New-Object System.Drawing.Point(0, 0)),
    (New-Object System.Drawing.Point(0, $sz)),
    [System.Drawing.Color]::FromArgb(255, 27, 39, 64),
    [System.Drawing.Color]::FromArgb(255, 8, 11, 17))
$g.FillPath($bg, $path)

$pen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(40, 255, 255, 255), 2)
$g.DrawPath($pen, $path)

# 光晕
$glow = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(38, 61, 139, 255))
$g.FillEllipse($glow, 44, 26, 168, 168)

# 定位针
$pts = [System.Drawing.Point[]]@(
    (New-Object System.Drawing.Point(92, 138)),
    (New-Object System.Drawing.Point(164, 138)),
    (New-Object System.Drawing.Point(128, 202)))
$tail = New-Object System.Drawing.Drawing2D.GraphicsPath
$tail.AddPolygon($pts)

$pin = New-Object System.Drawing.Drawing2D.GraphicsPath
$pin.AddEllipse(68, 48, 120, 120)
$pin.AddPath($tail, $false)

$pinBrush = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
    (New-Object System.Drawing.Point(0, 40)),
    (New-Object System.Drawing.Point(0, 210)),
    [System.Drawing.Color]::FromArgb(255, 150, 196, 255),
    [System.Drawing.Color]::FromArgb(255, 41, 110, 220))
$g.FillPath($pinBrush, $pin)

$white = New-Object System.Drawing.Pen([System.Drawing.Color]::White, 7)
$white.LineJoin = 'Round'
$g.DrawPath($white, $pin)

$hole = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 11, 15, 22))
$g.FillEllipse($hole, 105, 85, 46, 46)

$g.Dispose()
$ms = New-Object System.IO.MemoryStream
$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
$png = $ms.ToArray()
$bmp.Dispose()

[System.IO.File]::WriteAllBytes($ico, (
    [byte[]](0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, 32, 0) +
    [byte[]]([BitConverter]::GetBytes([UInt32]$png.Length)) +
    [byte[]]([BitConverter]::GetBytes([UInt32]22)) +
    $png))

Write-Host ("icon.ico written ({0} bytes)" -f (Get-Item $ico).Length)
