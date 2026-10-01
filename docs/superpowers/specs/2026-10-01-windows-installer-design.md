# Windows Installer (Inno Setup) — Design

## Goal
Replace the ZIP distribution with a double-click Windows setup (`ProShowPDF-Setup.exe`), similar to the rizzo-pii project (Inno Setup on top of a PyInstaller build).

## Decisions
- **Tool:** Inno Setup 6 (not installed on the dev machine; build-time only, not needed by end users).
- **Install mode:** per-user, no admin/UAC (`PrivilegesRequired=lowest`), default dir `%LOCALAPPDATA%\Programs\ProShowPDF`.
- **Distribution:** the setup **replaces** the ZIP in the GitHub Release. Fixed asset name `ProShowPDF-Setup.exe`; stable link `https://github.com/PshowGit/ProShowPDF/releases/latest/download/ProShowPDF-Setup.exe`.
- **Signing:** out of scope (SmartScreen "unknown publisher" warning remains, as with the current exe).

## Components
1. **`packaging/installer.iss`**
   - Packages `dist\ProShowPDF\*` (PyInstaller onedir output), LZMA solid compression.
   - Version passed via `/DAppVersion=<__version__>`; single source of truth stays `proshowpdf/__init__.py`.
   - Fixed `AppId` so a newer setup upgrades in place.
   - Wizard languages: Italian and English.
   - Start menu shortcut; optional desktop icon task; optional "launch after install".
   - Uninstaller registered in "Apps & features"; icon `proshowpdf/resources/ProShowPDF.ico`.
   - User settings (QSettings) and logs (`%LOCALAPPDATA%\ProShowPDF\logs`) live outside the install dir and survive upgrade/uninstall.
   - `ArchitecturesAllowed=x64compatible` (app is Windows x64 only).
2. **`rebuild.bat`**: after PyInstaller, the ZIP step becomes an `ISCC.exe` step producing `ProShowPDF-Setup.exe`. Locates ISCC via PATH, then `%LOCALAPPDATA%\Programs\Inno Setup 6`, `%ProgramFiles(x86)%\Inno Setup 6`, `%ProgramFiles%\Inno Setup 6`; if missing, prints `winget install JRSoftware.InnoSetup`.
3. **`deploy.bat`**: uploads `ProShowPDF-Setup.exe` instead of the ZIP; keeps existing tag-exists check and `gh` lookup.
4. **Docs:** update CLAUDE.md, README.md, USER_GUIDE.md, DOWNLOAD_GUIDE.html, DEPLOYMENT.md (ZIP → setup, new fixed link).

## Constraints
- `.bat` files must keep CRLF line endings (`.gitattributes` enforces); no unescaped parentheses in `echo` inside `if (...)` blocks.
- No Python code changes; `UpdateChecker` keeps linking to the release page.

## Verification
- Build the setup with `rebuild.bat`.
- Silent install (`/VERYSILENT /DIR=<temp>`), confirm `ProShowPDF.exe` exists and launches, shortcuts created.
- Silent uninstall via the generated `unins000.exe`; confirm the install dir is removed.
- Upgrade check: install the same setup twice; second run overwrites cleanly.

## Out of scope
Code signing, MSI/WiX, in-app auto-update, portable ZIP.
