# Windows Installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the ZIP distribution with an Inno Setup installer `ProShowPDF-Setup.exe`, built by `rebuild.bat` and published by `deploy.bat`.

**Architecture:** A new `packaging/installer.iss` packages the PyInstaller onedir output `dist\ProShowPDF\`. `rebuild.bat` calls `ISCC.exe` (instead of `Compress-Archive`) passing the version from `proshowpdf.__version__`. `deploy.bat` uploads the setup instead of the ZIP. A PowerShell script silently installs / upgrades / uninstalls the setup to verify it.

**Tech Stack:** Inno Setup 6, PyInstaller (existing), cmd batch (CRLF), PowerShell, GitHub CLI.

**Spec:** `docs/superpowers/specs/2026-10-01-windows-installer-design.md`

## Global Constraints

- Install mode per-user, no UAC: `PrivilegesRequired=lowest`, default dir `%LOCALAPPDATA%\Programs\ProShowPDF`.
- Fixed asset name `ProShowPDF-Setup.exe`; stable link `https://github.com/PshowGit/ProShowPDF/releases/latest/download/ProShowPDF-Setup.exe`.
- Version single source of truth: `proshowpdf/__init__.py:__version__` (passed as `/DAppVersion=`).
- Windows x64 only (`ArchitecturesAllowed=x64compatible`).
- Wizard languages: Italian and English.
- `.bat` files must keep **CRLF**; never put unescaped parentheses in an `echo` inside an `if (...)` block.
- No Python code changes; no code signing; no MSI.

## Review Focus

- Windows profile path with spaces/accented chars: install and uninstall into a path containing a space (Task 3 script uses `psp installer test`).
- Upgrade over an existing install leaves no stale files from the old PyInstaller `_internal` tree (`[InstallDelete]`, verified in Task 3).
- App running while upgrading: setup must close it, not fail (`CloseApplications=yes`).
- `ISCC.exe` not installed: `rebuild.bat` stops with the `winget` hint, not a cryptic error (Task 2).
- `/DAppVersion` missing: compile fails loudly via `#error` instead of producing a setup with a blank version (Task 1).

---

### Task 1: Inno Setup script

**Files:**
- Create: `packaging/installer.iss`

**Interfaces:**
- Consumes: `dist\ProShowPDF\` (PyInstaller output), `proshowpdf\resources\ProShowPDF.ico`, define `AppVersion` from the command line.
- Produces: `ProShowPDF-Setup.exe` in the repo root (OutputDir `..` relative to `packaging\`).

- [ ] **Step 1: Install Inno Setup (one-time, dev machine)**

Run: `winget install JRSoftware.InnoSetup`
Then confirm: `"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" /?` (or under `%ProgramFiles(x86)%\Inno Setup 6\`) prints usage. Also confirm `Languages\Italian.isl` exists in that folder; if not, copy it from https://github.com/jrsoftware/issrc/tree/main/Files/Languages into `packaging\Italian.isl` and use `MessagesFile: "Italian.isl"` below.

- [ ] **Step 2: Write `packaging/installer.iss`**

```iss
#ifndef AppVersion
  #error AppVersion must be passed with /DAppVersion=x.y.z
#endif

[Setup]
AppId={{B6F1C3A2-5D7E-4C8B-9A41-2E0F6D3B7C95}
AppName=ProShow PDF
AppVersion={#AppVersion}
AppPublisher=Professional Show
DefaultDirName={autopf}\ProShowPDF
DefaultGroupName=ProShow PDF
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=ProShowPDF-Setup
SetupIconFile=..\proshowpdf\resources\ProShowPDF.ico
UninstallDisplayIcon={app}\ProShowPDF.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\ProShowPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ProShow PDF"; Filename: "{app}\ProShowPDF.exe"
Name: "{autodesktop}\ProShow PDF"; Filename: "{app}\ProShowPDF.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ProShowPDF.exe"; Description: "{cm:LaunchProgram,ProShow PDF}"; Flags: nowait postinstall skipifsilent
```

- [ ] **Step 3: Verify the missing-version guard fails**

Run (with `ISCC` the path found in Step 1): `"%ISCC%" packaging\installer.iss`
Expected: error `AppVersion must be passed with /DAppVersion=x.y.z`.

- [ ] **Step 4: Build the app and compile the setup**

Run: `.venv\Scripts\pyinstaller packaging\proshowpdf.spec --noconfirm` then `"%ISCC%" /Qp /DAppVersion=0.0.0-test packaging\installer.iss`
Expected: exit code 0, `ProShowPDF-Setup.exe` exists in the repo root. Confirm `dist\ProShowPDF\_internal` exists (PyInstaller 6 layout); if the onedir uses another folder name, adjust `[InstallDelete]`.

- [ ] **Step 5: Commit**

```bash
git add packaging/installer.iss
git commit -m "feat(packaging): add Inno Setup script for per-user installer"
```

---

### Task 2: rebuild.bat and deploy.bat use the setup

**Files:**
- Modify: `rebuild.bat` (lines 48-131: ZIP name, steps 2-3, final messages)
- Modify: `deploy.bat` (line 23 and every `%ZIP%` use, release notes, final links)
- Modify: `.gitignore` (add `ProShowPDF-Setup.exe` if `ProShowPDF-windows-x64.zip` is ignored there; check first)

**Interfaces:**
- Consumes: `packaging\installer.iss` (Task 1), `VERSION` variable already set in both scripts.
- Produces: `ProShowPDF-Setup.exe` from `rebuild.bat`; GitHub Release asset of the same name from `deploy.bat`.

- [ ] **Step 1: Edit `rebuild.bat`**

Replace `set "ZIP=ProShowPDF-windows-x64.zip"` (and its REM) with:

```bat
REM Nome setup FISSO (senza versione): la landing page punta sempre allo stesso file
set "SETUP=ProShowPDF-Setup.exe"
```

Replace Steps 2 and 3 (everything from `REM Step 2` to the `REM Mostra dimensione` block) with:

```bat
REM Step 2: Localizza Inno Setup (ISCC)
echo [2/3] Ricerca Inno Setup...
set "ISCC="
where iscc >nul 2>&1 && set "ISCC=iscc"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo.
    echo Error: Inno Setup non trovato.
    echo Installa con: winget install JRSoftware.InnoSetup
    echo.
    pause
    exit /b 1
)
echo OK - Inno Setup trovato

REM Step 3: Creazione setup
if exist "%SETUP%" del "%SETUP%"
echo.
echo [3/3] Creazione setup...
echo.

"%ISCC%" /Qp /DAppVersion=%VERSION% packaging\installer.iss

if errorlevel 1 (
    echo.
    echo Creazione setup fallita!
    echo.
    pause
    exit /b 1
)

if not exist "%SETUP%" (
    echo.
    echo Setup non creato!
    echo.
    pause
    exit /b 1
)
```

In the remaining text change `for %%I in ("%ZIP%")` to `"%SETUP%"`, `ZIP pronto`/`File ZIP pronto` to `Setup pronto`, and every other `%ZIP%` to `%SETUP%`. Update the header comments and title (`Rebuild & Create ZIP` → `Rebuild & Create Setup`) accordingly.

- [ ] **Step 2: Edit `deploy.bat`**

Change line 23 to `set "SETUP=ProShowPDF-Setup.exe"`, replace all `%ZIP%` with `%SETUP%`, the missing-file message stays (`Esegui prima rebuild.bat per creare il setup.`), and in `gh release create` pass `"%SETUP%"` as the asset. Update the notes to `Web-to-PDF Converter for Windows x64 - scarica ProShowPDF-Setup.exe`.

- [ ] **Step 3: Restore CRLF on both scripts**

The Edit tool writes LF. Run in PowerShell:

```powershell
foreach ($f in 'rebuild.bat','deploy.bat') {
  $b = [IO.File]::ReadAllText("$PWD\$f")
  $b = $b -replace "`r`n","`n" -replace "`n","`r`n"
  [IO.File]::WriteAllText("$PWD\$f", $b, (New-Object Text.UTF8Encoding $false))
}
```

Verify: `git diff --stat` shows only intended changes and `git ls-files --eol rebuild.bat deploy.bat` reports `w/crlf`.

- [ ] **Step 4: Verify rebuild end to end**

Run: `rebuild.bat`
Expected: ends with BUILD COMPLETATO and `ProShowPDF-Setup.exe` present. Then temporarily rename `ISCC.exe` lookup (or run with a PATH/location where it is absent, e.g. `set "LOCALAPPDATA=C:\nope"` in a throwaway cmd) and confirm the `winget install JRSoftware.InnoSetup` message appears and the exit code is 1.

- [ ] **Step 5: Commit**

```bash
git add rebuild.bat deploy.bat .gitignore
git commit -m "feat(release): build and publish ProShowPDF-Setup.exe instead of the ZIP"
```

---

### Task 3: Silent install / upgrade / uninstall check

**Files:**
- Create: `packaging/verify_installer.ps1`

**Interfaces:**
- Consumes: `ProShowPDF-Setup.exe` in the repo root.
- Produces: exit code 0 when install, in-place upgrade and uninstall all behave; non-zero with a message otherwise.

- [ ] **Step 1: Write `packaging/verify_installer.ps1`**

```powershell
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
```

- [ ] **Step 2: Run it against the setup built in Task 2**

Run: `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\verify_installer.ps1`
Expected: prints `OK: install, upgrade and uninstall verified`, exit code 0, no UAC prompt shown.

- [ ] **Step 3: Verify it catches a stale-file regression**

Temporarily delete the `[InstallDelete]` section from `installer.iss`, rebuild with `"%ISCC%" /Qp /DAppVersion=0.0.0-test packaging\installer.iss`, rerun the script.
Expected: FAIL with `upgrade left stale files in _internal`. Restore the section (`git checkout packaging/installer.iss`), rebuild, rerun: PASS.

- [ ] **Step 4: Manual smoke test of the GUI wizard**

Double-click `ProShowPDF-Setup.exe`: wizard appears without a UAC prompt, offers Italian/English, the desktop-icon task, installs under `%LOCALAPPDATA%\Programs\ProShowPDF`, launches the app, and the entry appears in Windows "App e funzionalità". Uninstall from there.

- [ ] **Step 5: Commit**

```bash
git add packaging/verify_installer.ps1
git commit -m "test(packaging): add silent install/upgrade/uninstall verification script"
```

---

### Task 4: Documentation

**Files:**
- Modify: `CLAUDE.md` (Quick Start build comment, "Packaging & Distribution" section)
- Modify: `README.md`, `USER_GUIDE.md`, `DEPLOYMENT.md`, `DOWNLOAD_GUIDE.html`
- Modify: `packaging/build.md`

**Interfaces:**
- Consumes: final names from Tasks 1-2.
- Produces: docs that reference only `ProShowPDF-Setup.exe`.

- [ ] **Step 1: Find every remaining reference**

Run: `grep -rn "windows-x64.zip\|Compress-Archive\|estrai\|extract" README.md USER_GUIDE.md DEPLOYMENT.md DOWNLOAD_GUIDE.html CLAUDE.md packaging/build.md`
Expected: a list of lines to update (known: CLAUDE.md:205,211,216; DEPLOYMENT.md:6,21,31,68; DOWNLOAD_GUIDE.html:271,281,297,312; USER_GUIDE.md:21).

- [ ] **Step 2: Update CLAUDE.md "Packaging & Distribution"**

Replace the build/distribution text so it states:
- `rebuild.bat` recompiles the exe and builds `ProShowPDF-Setup.exe` with Inno Setup (`packaging/installer.iss`; needs `winget install JRSoftware.InnoSetup`).
- Manual build: `.venv\Scripts\pyinstaller packaging\proshowpdf.spec --noconfirm` then `ISCC /DAppVersion=<version> packaging\installer.iss`.
- Distribution: users run `ProShowPDF-Setup.exe` (per-user, no admin); fixed link `https://github.com/PshowGit/ProShowPDF/releases/latest/download/ProShowPDF-Setup.exe`.
- Verification: `packaging\verify_installer.ps1`.
- Releasing text: `deploy.bat` uploads the setup.
Also change the Quick Start `# Output:` comment to the setup file.

- [ ] **Step 3: Update the user-facing docs**

In `USER_GUIDE.md`, `DEPLOYMENT.md`, `DOWNLOAD_GUIDE.html`: replace "download and extract the ZIP" steps with "download `ProShowPDF-Setup.exe`, double-click, follow the wizard (no administrator rights needed); start ProShow PDF from the Start menu". Point download links to the new fixed URL. Mention the SmartScreen "Ulteriori informazioni → Esegui comunque" step for the unsigned installer. In `packaging/build.md` document the Inno Setup step.

- [ ] **Step 4: Verify no stale references remain**

Run: `grep -rn "windows-x64.zip" . --include=*.md --include=*.html --include=*.bat --include=*.py | grep -v "docs/superpowers"`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add CLAUDE.md README.md USER_GUIDE.md DEPLOYMENT.md DOWNLOAD_GUIDE.html packaging/build.md
git commit -m "docs: document the Windows setup distribution"
```
