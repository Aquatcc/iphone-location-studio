@echo off
chcp 65001 >nul
setlocal
set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  start "" "http://127.0.0.1:8720/"
  exit /b
)
start "" "%EDGE%" "--app=http://127.0.0.1:8720/" "--proxy-bypass-list=127.0.0.1;localhost"
if errorlevel 1 start "" "http://127.0.0.1:8720/"
