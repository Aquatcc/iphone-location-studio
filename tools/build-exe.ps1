# 编译启动器 exe：iPhone位置工作室.exe
# 需要 .NET Framework 4.x 自带的 csc.exe（Windows 10/11 默认就有）
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$cs   = Join-Path $root 'tools\Launcher.cs'
$ico  = Join-Path $root 'icon.ico'
$exe  = Join-Path $root 'iPhone位置工作室.exe'

if (-not (Test-Path $ico)) {
    Write-Host 'icon.ico not found, generating ...'
    & (Join-Path $root 'tools\make-icon.ps1')
}

$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = 'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe' }
if (-not (Test-Path $csc)) { throw 'csc.exe not found (.NET Framework 4.x required)' }

& $csc /nologo /target:winexe /optimize+ /platform:anycpu "/win32icon:$ico" "/out:$exe" `
    /r:System.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll $cs

if (Test-Path $exe) {
    Write-Host ("built: {0} ({1} bytes)" -f $exe, (Get-Item $exe).Length)
} else {
    throw 'build failed'
}
