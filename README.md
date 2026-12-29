# ProShow PDF

Convertitore web→PDF per Windows x64. Trasforma una o più pagine web in PDF a
pagina unica/continua, preservando l'aspetto a schermo (layout, font, immagini,
CSS, contenuti renderizzati via JS). GUI moderna PySide6, rendering via
Playwright (Chromium headless).

## Requisiti

- Windows 64 bit (x64). L'app si rifiuta di partire su sistemi a 32 bit
  (il Chromium di Playwright è distribuito solo per x64).
- Python 3.13+.

## Setup (venv)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e ".[dev]"
playwright install chromium
```

## Avvio (dal venv)

```bat
.venv\Scripts\activate
python -m proshowpdf
```

## Funzionalità

- Input flessibile: singolo URL, lista multilinea o import da .txt/.csv/.xlsx/.xls
  (seconda colonna = nome del PDF).
- PDF a pagina continua, vettoriale e con testo selezionabile, con l'aspetto che
  la pagina ha a schermo: lingua, tema chiaro/scuro e densità di Windows, sezioni
  a tutta altezza, elementi fissi, contenuti caricati scorrendo.
- Le pagine troppo alte per i lettori PDF (oltre 14.400 punti) vengono ridotte in
  scala, con un avviso: nulla viene troncato in silenzio.
- Banner cookie chiusi e widget flottanti rimossi (due opzioni separate).
- Conversioni in parallelo, avanzamento in tempo reale, annullamento pulito,
  timeout e retry, gestione dei conflitti di nome.
- Errori e avvisi per ogni URL, esportabili in CSV.

### La finestra

- **Barra strumenti:** importa elenco, svuota (elenco e risultati; le opzioni
  restano), apri cartella, esporta CSV, accedi al sito. L'interfaccia è solo chiara.
- **Sorgente URL** e **Opzioni di conversione** affiancate; si impilano quando la
  finestra è stretta. Larghezza, conversioni parallele, timeout, tentativi e
  conflitti stanno in «Opzioni avanzate».
- **Avanzamento e risultati:** una riga per URL con stato, avvisi o errore e il
  pulsante «Apri PDF» o «Apri pagina».

### Opzioni

| Opzione | Predefinito | Cosa fa |
|---|---|---|
| Espandi tab e sezioni nascoste | sì | Apre tab, accordion, «Leggi di più» e riquadri scorrevoli, senza seguire link, comprare o cambiare variante. |
| Solo prodotto | sì | Sulle schede prodotto tiene solo il prodotto. Se la pagina non è riconosciuta con certezza, la converte intera e lo segnala. |
| Allega immagini e gallerie al PDF | no | Aggiunge in coda le immagini, una per pagina (massimo 150). Sulle schede prodotto solo quelle della galleria del prodotto principale. |
| Chiudi banner cookie | sì | Accetta o rimuove banner e finestre sovrapposte. |
| Rimuovi widget flottanti | sì | Toglie chat, pulsanti e barre agganciate ai bordi. |

### Pagine che richiedono l'accesso

Premi **Accedi al sito**, apri il browser, accedi a mano (anche con 2FA) e
conferma nel programma **senza chiudere la finestra**. La sessione (cookie e
localStorage) è cifrata con Windows DPAPI in `%LOCALAPPDATA%\ProShowPDF\sessions`
e si può eliminare dalla stessa finestra. La password non viene letta né salvata,
e il profilo del browser usato per l'accesso è temporaneo. Il tuo profilo
personale di Chrome/Edge non viene mai toccato.

## Test

```bat
.venv\Scripts\python -m pytest -q
```

## Build (eseguibile Windows x64)

Vedi `packaging/build.md`. In sintesi, dal venv attivo:

```bat
pyinstaller packaging\proshowpdf.spec --noconfirm
```

Produce `dist\ProShowPDF\ProShowPDF.exe` (onedir) con Chromium bundlato.
`rebuild.bat` ne ricava anche il setup `ProShowPDF-Setup.exe` (Inno Setup,
installazione per-utente senza admin), che e' il file da distribuire.

## Architettura

Tre strati con confini netti:

- `proshowpdf/core/` — logica di conversione pura (Playwright async), testabile
  senza Qt.
- `proshowpdf/bridge/` — `ConversionController`: esegue l'engine async in un
  thread dedicato con event loop asyncio, comunica con la GUI via segnali Qt.
- `proshowpdf/ui/` — interfaccia PySide6 (widget, temi, animazioni).

## Limiti noti

- ProShow PDF non maschera di essere un browser automatizzato e non aggira
  CAPTCHA o blocchi: su alcuni siti la conversione fallisce con un messaggio.
- Alcuni provider, come Google, possono rifiutare l'accesso nella finestra dedicata.
- IndexedDB e sessionStorage non vengono salvati: i siti che vi tengono
  l'accesso non restano collegati.
- Il riconoscimento di banner, sezioni e prodotti è euristico. Le regole per
  Amazon non sono state verificate sulla pagina reale.
- Le pagine molto lunghe richiedono qualche minuto e risultano ridotte in scala.

## Estensioni future

Formato pagina standard (A4) opzionale, code di job persistenti, UI multilingua.
