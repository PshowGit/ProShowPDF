@echo off
REM ProShow PDF - Rebuild and Create Setup Script
REM Ricompila l'applicazione e crea il nuovo setup (nome fisso, versione automatica)

setlocal enabledelayedexpansion

echo.
echo ===============================================
echo ProShow PDF - Rebuild ^& Create Setup
echo ===============================================
echo.

REM Verifica che siamo nella cartella giusta
if not exist "packaging\proshowpdf.spec" (
    echo Error: proshowpdf.spec not found
    echo.
    echo Esegui questo script da: D:\Programmi\ProShowPDF
    echo.
    pause
    exit /b 1
)

REM Verifica venv
if not exist ".venv\Scripts\pyinstaller.exe" (
    echo Error: Virtual environment not found
    echo.
    echo Crea il venv con:
    echo   python -m venv .venv
    echo   .venv\Scripts\activate
    echo   pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

REM Legge la versione da proshowpdf\__init__.py (singola fonte di verita')
set "VERSION="
for /f "usebackq delims=" %%v in (`.venv\Scripts\python.exe -c "import proshowpdf; print(proshowpdf.__version__)" 2^>nul`) do set "VERSION=%%v"
if not defined VERSION (
    echo Error: impossibile leggere __version__ da proshowpdf\__init__.py
    echo.
    pause
    exit /b 1
)
echo Versione rilevata: v%VERSION%
echo.

REM Nome setup FISSO (senza versione): la landing page punta sempre allo stesso file
set "SETUP=ProShowPDF-Setup.exe"

REM Step 1: Compilazione
echo [1/3] Compilazione con PyInstaller...
echo.

call .venv\Scripts\pyinstaller packaging\proshowpdf.spec --noconfirm

if errorlevel 1 (
    echo.
    echo Compilazione fallita!
    echo.
    pause
    exit /b 1
)

echo.
echo Compilazione completata
echo.

REM Verifica eseguibile
if not exist "dist\ProShowPDF\ProShowPDF.exe" (
    echo Eseguibile non trovato!
    echo.
    pause
    exit /b 1
)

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

REM Verifica setup
if not exist "%SETUP%" (
    echo.
    echo Setup non creato!
    echo.
    pause
    exit /b 1
)

REM Mostra dimensione
for %%I in ("%SETUP%") do set "size=%%~zI"
set /a size_mb=!size! / 1048576

echo.
echo ===============================================
echo BUILD COMPLETATO!  (v%VERSION%)
echo ===============================================
echo.
echo Setup pronto:
echo    %CD%\%SETUP%
echo    Dimensione: %size_mb% MB
echo.
echo Prossimo passo: pubblica la release con
echo    deploy.bat
echo (creera' il tag v%VERSION% e caricara' %SETUP%)
echo.
echo ===============================================
echo.
pause
exit /b 0
