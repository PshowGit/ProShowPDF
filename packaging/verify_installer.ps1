param([string]$Setup = "ProShowPDF-Setup.exe", [switch]$Force)

$ErrorActionPreference = "Stop"
$setupPath = (Resolve-Path $Setup).Path

# The setup's AppId is fixed, so a test install/uninstall would replace and then
# delete the registration of a real installation on this machine.
$realKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{B6F1C3A2-5D7E-4C8B-9A41-2E0F6D3B7C95}_is1"
if ((Test-Path $realKey) -and -not $Force) {
    throw "ProShow PDF is installed on this machine; run this on a clean machine or pass -Force."
}
$dir = Join-Path $env:TEMP "psp installer test"
$exe = Join-Path $dir "ProShowPDF.exe"
$unins = Join-Path $dir "unins000.exe"

function Run-Silent([string]$file, [string[]]$arguments) {
    $p = Start-Process -FilePath $file -ArgumentList $arguments -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "$file exited with $($p.ExitCode)" }
}

if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }

$installArgs = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"")

Run-Silent $setupPath $installArgs
if (-not (Test-Path $exe)) { throw "ProShowPDF.exe missing after install" }
if (-not (Test-Path $unins)) { throw "uninstaller missing after install" }

$stale = Join-Path $dir "_internal\stale_marker.txt"
New-Item -ItemType File -Path $stale -Force | Out-Null
Run-Silent $setupPath $installArgs
if (Test-Path $stale) { throw "upgrade left stale files in _internal" }
if (-not (Test-Path $exe)) { throw "ProShowPDF.exe missing after upgrade" }

Run-Silent $unins @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
for ($i = 0; $i -lt 20 -and (Test-Path $exe); $i++) { Start-Sleep -Milliseconds 500 }
if (Test-Path $exe) { throw "uninstall left ProShowPDF.exe behind" }

Write-Host "OK: install, upgrade and uninstall verified"
