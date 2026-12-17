@echo off
setlocal
set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=C:\Program Files (x86)\vMix"
if not exist "%TARGET%\vMix64.exe" (
  echo vMix not found: "%TARGET%"
  echo Usage: restore.bat ["vMix install dir"]
  pause
  exit /b 1
)

net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '\"%TARGET%\"' -Verb RunAs"
  exit /b
)

taskkill /f /im vMix64.exe >nul 2>&1
taskkill /f /im vMix.exe >nul 2>&1
timeout /t 2 /nobreak >nul

copy /y "%~dp0backup\vMix64.exe.orig" "%TARGET%\vMix64.exe" >nul || goto :copyfail
copy /y "%~dp0backup\vMix64.exe.orig" "%TARGET%\vMix.exe" >nul || goto :copyfail
copy /y "%~dp0backup\plr64.dat.orig" "%TARGET%\plr64.dat" >nul || goto :copyfail
echo Restored original vMix files.
exit /b 0

:copyfail
echo Restore copy failed.
pause
exit /b 1
