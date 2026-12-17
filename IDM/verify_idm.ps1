$ErrorActionPreference = 'Stop'
$regKey = 'HKCU:\Software\DownloadManager'
if (-not (Test-Path $regKey)) {
    Write-Host 'FAIL: registry key not found. Run IDM once first.'
    exit 1
}
$v = Get-ItemProperty $regKey
$serial = [string]$v.Serial
$ok = $serial -match '^[A-Za-z0-9]{5}-[A-Za-z0-9]{5}-[A-Za-z0-9]{5}-[A-Za-z0-9]{5}$'
Write-Host "Serial : $serial"
Write-Host "Name   : $($v.FName) $($v.LName)"
Write-Host "Email  : $($v.Email)"
Write-Host "Version: $($v.idmvers)"
if ($ok -and ([string]$v.FName) -and ([string]$v.LName) -and ([string]$v.Email) -and ($v.idmvers -match 'Full')) {
    Write-Host 'PASS: IDM reports Full registration.'
    exit 0
}
Write-Host 'FAIL: registration data incomplete or IDM still reports Trial.'
exit 1
