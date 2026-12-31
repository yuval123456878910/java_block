@echo off
rem Installs or updates FTC Blocks for this user of the computer. No administrator and no Python needed.
rem It runs install.ps1: the one next to this file, or else the newest one from GitHub.
title FTC Blocks
set "SCRIPT=%~dp0install.ps1"
if exist "%SCRIPT%" goto :run
set "SCRIPT=%TEMP%\ftcblocks-install.ps1"
echo Getting the installer...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; Invoke-WebRequest -UseBasicParsing 'https://raw.githubusercontent.com/yuval123456878910/java_block/main/installer/install.ps1' -OutFile $env:SCRIPT"
if errorlevel 1 goto :failed
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
if errorlevel 1 goto :failed
goto :eof
:failed
echo.
echo Installing did not work. Check the internet connection and try again.
pause
exit /b 1
