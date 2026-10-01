param([string]$Setup = "ProShowPDF-Setup.exe")

$ErrorActionPreference = "Stop"
$setupPath = (Resolve-Path $Setup).Path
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
