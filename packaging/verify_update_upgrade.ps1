# Upgrade check for the in-app updater, safe on a machine with ProShow PDF installed:
# builds two setups with a TEST AppId, installs the old one into %TEMP%, runs the new one
# through Updater.launch (/SILENT /NORESTART /relaunch=1) and verifies relaunch, same folder,
# stale-file cleanup and that QSettings/logs survive. Needs dist\ProShowPDF (run rebuild.bat).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
$testId = "{{0F3A7C21-9B44-4D6E-8E15-7A2C5D9B1E60}"
$root = Join-Path $env:TEMP "psp it"
$app = Join-Path $root "app"
$regKey = "HKCU:\Software\ProfessionalShow\ProShowPDF"
$logMarker = Join-Path $env:LOCALAPPDATA "ProShowPDF\logs\zz_it_marker.log"
$uninstKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\" + ($testId -replace '^\{\{','{') + "_is1"
$results = [ordered]@{}
function Check($name, $ok) { $script:results[$name] = [bool]$ok; "{0,-62} {1}" -f $name, $(if ($ok) {"PASS"} else {"FAIL"}) }

try {
    if (Test-Path $root) { Remove-Item $root -Recurse -Force }
    # Test-only copy of the script with a different AppId, so the real install is never touched.
    (Get-Content packaging\installer.iss -Raw) -replace '\{\{B6F1C3A2-5D7E-4C8B-9A41-2E0F6D3B7C95\}', $testId | Set-Content packaging\_it.iss -Encoding ASCII
    & $iscc /Qp /DAppVersion=1.0.3 /FIT-Old packaging\_it.iss | Out-Null
    & $iscc /Qp /DAppVersion=1.0.4 /FIT-New packaging\_it.iss | Out-Null
    Check "compiled old (1.0.3) and new (1.0.4) test setups" ((Test-Path IT-Old.exe) -and (Test-Path IT-New.exe))

    $p = Start-Process .\IT-Old.exe -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/DIR=`"$app`"" -Wait -PassThru
    Check "old 1.0.3 installed silently" ($p.ExitCode -eq 0 -and (Test-Path "$app\ProShowPDF.exe"))
    Check "old install has unins000.exe (updatable)" (Test-Path "$app\unins000.exe")
    Check "registered DisplayVersion is 1.0.3" ((Get-ItemProperty $uninstKey).DisplayVersion -eq "1.0.3")

    # Persistent data + stale file markers
    New-Item -ItemType Directory -Path (Split-Path $logMarker) -Force | Out-Null
    Set-Content $logMarker "log marker"
    New-ItemProperty -Path $regKey -Name zz_it_marker -Value "keep-me" -Force | Out-Null
    $settingsBefore = (Get-ItemProperty $regKey | Select-Object output_dir,theme,width_px | ConvertTo-Json -Compress)
    New-Item -ItemType File -Path "$app\_internal\stale_marker.txt" -Force | Out-Null

    # The old app is NOT running (the real flow quits before the setup starts).
    # Launch the new setup through the real Updater.launch code path.
    $py = @"
from pathlib import Path
from proshowpdf.updater import Updater
Updater(app_dir=Path(r'$app')).launch(Path(r'$PWD\IT-New.exe'))
"@
    .\.venv\Scripts\python.exe -c $py
    # Wait for the installer to finish and the relaunched app to appear.
    $exePath = (Resolve-Path "$app\ProShowPDF.exe").Path
    $deadline = (Get-Date).AddSeconds(120); $running = $null
    while ((Get-Date) -lt $deadline -and -not $running) {
        Start-Sleep -Seconds 2
        $running = Get-Process ProShowPDF -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exePath }
    }
    Check "/relaunch=1: ProShowPDF restarted from the same folder" ($null -ne $running)
    Check "registered DisplayVersion is now 1.0.4" ((Get-ItemProperty $uninstKey).DisplayVersion -eq "1.0.4")
    Check "same install directory (no second copy)" ((Get-ItemProperty $uninstKey).InstallLocation.TrimEnd('\') -eq $app)
    Check "stale _internal file removed by upgrade" (-not (Test-Path "$app\_internal\stale_marker.txt"))
    Check "QSettings marker preserved" ((Get-ItemProperty $regKey).zz_it_marker -eq "keep-me")
    Check "QSettings values unchanged" ((Get-ItemProperty $regKey | Select-Object output_dir,theme,width_px | ConvertTo-Json -Compress) -eq $settingsBefore)
    Check "log marker preserved" (Test-Path $logMarker)
    $shell = Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" -Filter "ProShow PDF.lnk" -ErrorAction SilentlyContinue
    Check "Start menu shortcut present" ($null -ne $shell)
    $hs = Get-ChildItem "$app\_internal\ms-playwright" -Recurse -Filter "headless_shell.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    $ver = if ($hs) { (& $hs.FullName --version) } else { "" }
    Check "bundled Chromium starts ($ver)" ($ver -match "Chrom")
    Check "only one ProShowPDF instance running" ((Get-Process ProShowPDF -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exePath }).Count -eq 1)
}
finally {
    Get-Process ProShowPDF -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$root*" } | Stop-Process -Force
    Start-Sleep -Seconds 2
    if (Test-Path "$app\unins000.exe") { Start-Process "$app\unins000.exe" -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait }
    Remove-ItemProperty -Path $regKey -Name zz_it_marker -ErrorAction SilentlyContinue
    Remove-Item $logMarker -Force -ErrorAction SilentlyContinue
    Remove-Item packaging\_it.iss, IT-Old.exe, IT-New.exe -Force -ErrorAction SilentlyContinue
    Remove-Item $root -Recurse -Force -ErrorAction SilentlyContinue
}
"--- failed: " + (($results.GetEnumerator() | Where-Object { -not $_.Value }).Count)

