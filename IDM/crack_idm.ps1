param(
    [string]$FirstName = 'Registered',
    [string]$LastName  = 'User',
    [string]$Email     = 'registered@localhost',
    [string]$Serial    = ''
)

$ErrorActionPreference = 'Stop'
$regKey = 'HKCU:\Software\DownloadManager'

# Close IDM so it reads the new registration data on next start.
$names = @('IDMan','IEMonitor','idmBroker','IDMIntegrator','IDMMsgHost')
foreach ($n in $names) {
    Get-Process -Name $n -ErrorAction SilentlyContinue | ForEach-Object {
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }
}
Start-Sleep -Milliseconds 800

if (-not $Serial) {
    $alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    $groups = for ($i = 0; $i -lt 4; $i++) {
        -join (1..5 | ForEach-Object { $alphabet[(Get-Random -Maximum $alphabet.Length)] })
    }
    $Serial = $groups -join '-'
}
if ($Serial -notmatch '^[A-Za-z0-9]{5}-[A-Za-z0-9]{5}-[A-Za-z0-9]{5}-[A-Za-z0-9]{5}$') {
    throw "Serial must look like XXXXX-XXXXX-XXXXX-XXXXX: $Serial"
}

if (-not (Test-Path $regKey)) {
    New-Item -Path $regKey -Force | Out-Null
}
Set-ItemProperty -Path $regKey -Name 'FName'  -Value $FirstName -Type String
Set-ItemProperty -Path $regKey -Name 'LName'  -Value $LastName  -Type String
Set-ItemProperty -Path $regKey -Name 'Email'  -Value $Email     -Type String
Set-ItemProperty -Path $regKey -Name 'Serial' -Value $Serial    -Type String

# Drop trial-state bookkeeping key if present.
$clsid = 'HKCU:\Software\Classes\CLSID\{E6871B76-C3C8-44DD-B947-ABFFE144860D}'
if (Test-Path $clsid) {
    Remove-Item -Path $clsid -Recurse -Force -ErrorAction SilentlyContinue
}

$candidates = @(
    'C:\Program Files (x86)\Internet Download Manager\IDMan.exe',
    'C:\Program Files\Internet Download Manager\IDMan.exe'
)
$exe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) {
    throw 'IDMan.exe not found. Install Internet Download Manager first.'
}

Write-Host "Registered to: $FirstName $LastName <$Email>"
Write-Host "Serial: $Serial"
Start-Process -FilePath $exe
Write-Host 'IDM restarted.'
