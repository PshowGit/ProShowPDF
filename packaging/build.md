# Build (Windows x64, dal venv)

```bat
.venv\Scripts\activate
pip install -r requirements.txt
pip install pyinstaller
playwright install chromium
pyinstaller packaging\proshowpdf.spec --noconfirm
```

Output: `dist\ProShowPDF\ProShowPDF.exe` (cartella onedir, con Chromium bundlato).
Setup (Inno Setup 6, `winget install JRSoftware.InnoSetup`):

```bat
ISCC /DAppVersion=<versione> packaging\installer.iss
```

Output: `ProShowPDF-Setup.exe` nella root (installazione per-utente, senza admin).
`rebuild.bat` esegue entrambi i passaggi. Verifica: `packaging\verify_installer.ps1`.
Si distribuisce `ProShowPDF-Setup.exe`, non piu' la cartella `dist\ProShowPDF`.
