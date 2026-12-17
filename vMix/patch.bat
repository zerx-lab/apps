@echo off
setlocal
set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=C:\Program Files (x86)\vMix"
if not exist "%TARGET%\vMix64.exe" (
  echo vMix not found: "%TARGET%"
  echo Usage: patch.bat ["vMix install dir"]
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

copy /y "%~dp0patched\vMix64.exe" "%TARGET%\vMix64.exe" >nul || goto :copyfail
copy /y "%~dp0patched\vMix64.exe" "%TARGET%\vMix.exe" >nul || goto :copyfail
copy /y "%~dp0patched\plr64.dat" "%TARGET%\plr64.dat" >nul || goto :copyfail

start "" "%TARGET%\vMix64.exe"
exit /b 0

:copyfail
echo Patch copy failed.
pause
exit /b 1
