# Ridisegno dell'interfaccia di ProShow PDF (tema chiaro)

Leggi per intero `CLAUDE.md`, poi apri e guarda `docs/design/ProShow-PDF-mockup-Windows-chiaro.png`. Ridisegna l'interfaccia di ProShow PDF seguendo quell'immagine.

## Come usare l'immagine

È il riferimento per disposizione, stile, colori e densità. Non è una specifica delle funzioni: se contraddice `CLAUDE.md` o il codice, valgono `CLAUDE.md` e il codice. URL, conteggi e percorsi mostrati sono esempi.

## Ambito: solo tema chiaro

- Il nuovo stile riguarda solo il tema chiaro, che resta il predefinito.
- Non ridisegnare il tema scuro e non rimuoverlo: il cambio tema e la preferenza salvata devono continuare a funzionare.
- In `dark.qss` fai solo le correzioni minime necessarie perché i widget nuovi o spostati restino leggibili. Elencale alla fine.

## Da riprodurre

- Aspetto da app nativa Windows 11: sfondo grigio chiaro, campi bianchi, bordi sottili, angoli poco arrotondati.
- Segoe UI per l'interfaccia, Consolas per gli URL.
- Barra strumenti in alto con icone lineari e testo: importa elenco, svuota, apri cartella, esporta CSV, accedi al sito, cambio tema.
- Due colonne: "Sorgente URL" a sinistra, "Opzioni di conversione" a destra, divise in gruppi, con le avanzate comprimibili.
- In basso, a tutta larghezza, "Avanzamento e risultati": tabella con numero, URL, stato, dettagli e azioni.
- "Avvia conversione" come unica azione primaria, "Interrompi" secondario con testo rosso, avanzamento totale accanto.
- Barra di stato con URL totali, PDF creati, avvisi ed errori.

### Colori

| Uso | Colore |
|---|---|
| Sfondo finestra | `#F3F3F3` |
| Campi, tabella, pannelli | `#FFFFFF` |
| Righe alternate | `#F8F8F8` |
| Testo | `#1B1B1B` |
| Testo secondario | `#5C5C5C` |
| Bordi | `#D6D6D6` |
| Bordo di caselle e lato inferiore dei campi | `#8A8A8A` |
| Azione primaria, selezioni, avanzamento | `#0B6BCB` |
| Completato | `#107C41` |
| Avviso | `#9A5200` |
| Errore | `#C42B1C` |

Verde, arancione e rosso servono per gli stati, sempre con icona e testo. L'unica eccezione è il testo rosso di "Interrompi".

## Regole sulle funzioni

- Mostra tutte le opzioni reali di `OptionsPanel`, con i loro testi attuali. Non aggiungere opzioni che non esistono.
- "Svuota" e "Apri PDF" sulla riga: usali solo se la funzione esiste o si ottiene nella sola UI con dati già disponibili. Altrimenti segnalamelo.
- Nessun pulsante finto o disabilitato per sempre.
- Nella colonna "Dettagli" mostra la fase solo se il controller la fornisce, altrimenti un indicatore indeterminato. Mai una percentuale inventata. Per avvisi ed errori mostra il messaggio reale.
- Formati di importazione: TXT, CSV, XLSX e XLS.
- Ogni comando compare una volta sola.
- Durante la conversione "Avvia" è disabilitato e "Interrompi" è attivo; a riposo il contrario. "Avvia" è disabilitato anche senza URL validi.
- I conteggi corrispondono sempre alla lista.
- Se mostri la versione, leggila da `proshowpdf.__version__`.

## Fase 1: analisi, senza modificare codice

1. Leggi `main_window.py`, `login_dialog.py`, `update_flow.py`, `theme.py`, `animations.py`, `ui/widgets/`, i due QSS, `controller.py` e i test della UI.
2. Cattura l'interfaccia attuale con `QWidget.grab()`, usando dati finti.
3. Dammi una tabella: elemento dell'immagine, funzione esistente o mancante, cosa farai.
4. Indica i file da modificare e i rischi, poi **fermati e aspetta il mio ok**.

## Fase 2: realizzazione, dopo il mio ok

- Lavora su un branch dedicato, un'area alla volta: tema, struttura, URL, opzioni, tabella, barra di stato, dialoghi.
- Usa widget Qt, layout e QSS. Niente QtWebEngine o nuove dipendenze.
- Definisci colori e misure del tema chiaro in un solo punto.
- Usa icone SVG di un solo stile e includile in `packaging/proshowpdf.spec`.
- Abbrevia gli URL lunghi con "…" e mostra l'indirizzo completo nel tooltip.
- Cura gli stati vuoto, hover, focus, premuto, disabilitato, errore e trascinamento file.
- Mantieni trascinamento file, nomi personalizzati, esportazione CSV, apertura cartella, avvisi, accesso al sito e aggiornamenti.

## Vincoli

- Non modificare `proshowpdf/core/`, `proshowpdf/bridge/`, `updater.py` e `update_checker.py`. Se serve, spiegami perché e chiedi prima.
- Mantieni segnali, slot, metodi pubblici, chiavi QSettings e `OptionsPanel.TOGGLES`.
- Nei QSS non usare la forma abbreviata `margin:`. Non usare box-shadow, transition, flex o variabili CSS.
- Tutto usabile a 1366x768 e con scala Windows 100, 150 e 200%. A finestra stretta le due colonne si impilano e il contenuto scorre.
- Navigazione da tastiera, focus visibile, contrasto del testo almeno 4,5:1, esclusi i controlli disabilitati.
- Type hint ovunque, commenti solo per spiegare il perché.
- Non cambiare versione, non fare push e non pubblicare release.

## Verifica

1. Esegui `pytest -q` dopo ogni area. Non indebolire i test per farli passare.
2. Con dati finti, cattura nel tema chiaro: vuoto, lista caricata, in corso, completato con avvisi, errore.
3. Guarda ogni cattura, confrontala con il riferimento e correggi testi tagliati, allineamenti e contrasti.
4. Fai una sola cattura nel tema scuro, per controllare che tutto resti leggibile.
5. Alla fine mostrami le catture prima/dopo, i file modificati, l'esito dei test, le differenze volute dall'immagine e ciò che non hai potuto verificare.
