$ErrorActionPreference = 'Stop'
$regKey = 'HKCU:\Software\DownloadManager'
if (-not (Test-Path $regKey)) { Write-Host 'Nothing to restore.'; exit 0 }

Get-Process -Name IDMan -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 800

foreach ($name in @('FName','LName','Email','Serial')) {
    Remove-ItemProperty -Path $regKey -Name $name -ErrorAction SilentlyContinue
}
Remove-ItemProperty -Path $regKey -Name 'idmvers' -ErrorAction SilentlyContinue
$clsid = 'HKCU:\Software\Classes\CLSID\{E6871B76-C3C8-44DD-B947-ABFFE144860D}'
if (Test-Path $clsid) { Remove-Item -Path $clsid -Recurse -Force -ErrorAction SilentlyContinue }
Write-Host 'Registration data removed (back to Trial).'
