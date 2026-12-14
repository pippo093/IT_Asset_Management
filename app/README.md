# Piattaforma IT – prima demo

Stato al 14/12/2026: **prima demo** con il modulo *Software e licenze* (R3), le *Attività e
progetti* del budget IT e gli **utenti con la loro licenza per ogni software**. Hardware e
licenze Microsoft 365 arrivano nelle fasi successive (vedi `../PIANO.md`).

| Pagina | Cosa fa |
|---|---|
| Dashboard | Totali 2026 e 2027 con variazione, budget per società, rinnovi nei prossimi 90 giorni, voci più costose |
| Software e licenze | Elenco con filtri, ordinamento, colonna «Utenti» ed export Excel. Cliccando un prodotto si apre la scheda: utenti con la loro licenza, dati del budget, dati di gestione (responsabile, rinnovo, frequenza, preavviso, valuta, stato) e storico delle modifiche |
| Attività e progetti | Elenco con filtri ed export Excel |
| Controlli sui dati | Cosa verificare (incoerenze) e cosa completare (dati mancanti): l'app segnala, non corregge |
| Importa Excel | Budget IT (fogli «Software e Licenze» e «Attività») e utenti per software, sempre con anteprima prima di salvare |

Non c'è ancora il login: chi usa la demo compare come «demo locale» nello storico.

## Provarla sul PC con Docker

Serve lo stesso ambiente del pilota: Ubuntu in WSL2 con Docker Engine
(`../pilota-snipeit/GUIDA.md`, passo 2).

```bash
cd app
docker compose up -d --build
```

La prima volta la build richiede qualche minuto. Poi aprite `http://localhost:8000` e:

1. **Importa Excel → Budget IT**: caricate il file del budget, controllate l'anteprima
   (totali e avvisi) e confermate.
2. **Importa Excel → Utenti per software**: scaricate il modello, compilatelo e caricatelo.
   Gli utenti si possono anche aggiungere a mano dalla scheda di ogni software.
   Colonne del modello: Software, Fornitore, Utente, Email, Società, Licenza, User role, Dal,
   Last Access, Note. «Dal» e «Last Access» accettano date di Excel o testo `aaaa-mm-gg hh:mm:ss UTC`.

Comandi utili (sempre nella cartella `app`):

```bash
docker compose ps
```

```bash
docker compose logs --tail 50
```

```bash
docker compose down
```

```bash
docker compose down -v
```

`down` ferma la demo e i dati restano; `down -v` cancella anche i dati importati (volume
`piattaforma-it_dati`). Per aggiornare la demo a una nuova versione del codice basta
`docker compose up -d --build`; se una versione cambia il database lo scriverò nelle note.

### Rete aziendale con ispezione TLS

Se la build si ferma con `invalid peer certificate: UnknownIssuer`, la rete sostituisce i
certificati dei siti. Esportate i certificati della CA aziendale in formato PEM (li fornisce
chi gestisce il firewall) e passateli alla build come secret, senza copiarli nell'immagine
([build secrets di Docker](https://docs.docker.com/build/building/secrets/)):

```bash
docker build --secret id=ca_aziendale,src=certificati.pem -t piattaforma-it:demo .
```

```bash
docker compose up -d
```

### Farla vedere da altri PC

**Sconsigliato finché non c'è il login (fase F2)**: chiunque raggiunga il PC vedrebbe i dati
del budget e potrebbe modificarli. Per una presentazione condividete lo schermo.
L'opzione `BIND_ADDRESS=0.0.0.0` di `docker-compose.yml` apre la porta a tutta la rete; con
WSL2 servono inoltre la modalità di rete «mirrored» o un `portproxy` di Windows e una regola del
firewall ([documentazione WSL](https://learn.microsoft.com/windows/wsl/networking)).

## Import del budget

- Si leggono **solo** i fogli «Software e Licenze» e «Attività»; gli altri non vengono aperti.
- Le colonne si riconoscono dal titolo nella riga di intestazione (cercata nelle prime 20
  righe), non dalla posizione; si legge fino alla riga **TOTALE** e i totali calcolati devono
  coincidere con quelli del file (tolleranza 0,50 €), altrimenti l'import è bloccato.
- **Nessun valore inventato**: ciò che non si capisce resta vuoto, con un avviso, e il valore
  originale resta visibile nella scheda («Valori così come sono nel file»).
- Date in formato italiano (`31/03/2027`); importi come `1.234,56`, `1,234.56` o `€ 2.000`.
- Solo `.xlsx` fino a 10 MB e 5.000 righe per foglio. Il file in attesa di conferma si
  cancella dopo la conferma, l'annullamento o un'ora.
- Confermando, il file **aggiorna** software e attività; le **modifiche fatte nell'app restano**
  (vedi «Modificare e creare voci»). L'anteprima mostra quante righe sono nuove, aggiornate,
  già uguali, tolte (non più nel file) e tenute, e l'elenco dei valori in cui il file è diverso
  da quello dell'app (resta quello dell'app).
  **Utenti e licenze restano**: si ricollegano alle righe con lo stesso prodotto e fornitore.

## Modificare e creare voci

- Nella scheda di ogni software e di ogni attività si cambiano **tutti i dati**: nome, fornitore,
  società, reparto, origine, tipo di licenza o tipologia, CAPEX/OPEX, note, e per i software anche
  costo unitario e quantità 2026/2027 (per le attività i due budget). Il **budget 2026 e 2027
  dei software si ricalcola** come quantità × costo unitario mentre cambiate quantità o costo
  (anche prima di salvare); potete però scrivere un budget diverso e salvarlo: resta quello che
  avete inserito. Le righe importate mantengono il budget del file finché non cambiate quantità
  o costo; se budget e quantità × costo non tornano, lo segnala «Controlli sui dati».
- Importi con la virgola o con i punti delle migliaia (`1.250,50`); una casella vuota toglie il
  valore. Ogni modifica resta nello storico con chi, quando, prima e dopo.
- **Nuova voce** (pulsante nelle liste): crea un software o un'attività a mano.
- **Estrai Excel** (pulsante nelle liste, `/esporta/budget`): file con i fogli «Software e
  Licenze» e «Attività» nello stesso formato del budget (con la riga TOTALE), quindi si può
  reimportare. «Scarica elenco filtrato» esporta invece solo la lista che state guardando.
- Reimportando il budget: una riga che avete modificato non viene mai cancellata né
  sovrascritta nei campi cambiati, anche se nel file non c'è più; una voce creata a mano resta;
  una riga di cui avete cambiato nome o società si riconosce ancora dal nome che aveva nel file.
- Cambiando nome o fornitore di un software gli utenti lo seguono. Se lo stesso software è in
  più società l'elenco resta con le altre righe; se il nuovo nome ha già un suo elenco di utenti,
  il cambio viene bloccato (non si uniscono due elenchi da soli).
- Non c'è ancora l'eliminazione di una voce.

## Stato e stima di spesa

- **Stato** (Informazioni mancanti, Da approvare, Approvato) si sceglie dai «Dati generali» di ogni voce.
- **Già speso 2026** e **Da spendere 2026** si scrivono nella scheda, accanto al budget. La stima è la loro
  somma, confrontata con il budget 2026: *Under budget*, *In linea* o *Over budget* (con la differenza).
  Se ne manca uno vale zero; senza nessuno dei due non c'è stima.
- Nelle elenchi si filtra per Fornitore, Stato e Stima di spesa. «Scarica elenco filtrato» contiene
  anche queste colonne; «Estrai Excel» no, perché ha il formato del file budget.

## Utenti e licenze

- Ogni persona ha la sua licenza (es. «Pro», «Standard»), la società, la data da cui ce l'ha
  e la fonte («a mano» o il file importato). Chi ha due licenze dello stesso software ha due righe.
- **Togli** non cancella: la persona passa tra gli **ex utenti** con la data. Ogni aggiunta e
  ogni import restano nello storico della scheda.
- Un software si riconosce da **prodotto e fornitore**, senza badare a maiuscole, accenti,
  spazi e punteggiatura (`ED S.p.A.` = `ed spa`). Se lo stesso software è nel budget di più
  società, le sue righe mostrano lo stesso elenco di utenti.
- **Import da Excel** (modello scaricabile dalla pagina Importa: contiene le istruzioni e
  l'elenco dei software del budget con i nomi da usare):
  - per ogni software presente nel file, l'elenco del file **sostituisce** quello attuale: chi
    non c'è viene tolto (resta tra gli ex utenti); gli altri software non cambiano;
  - le celle vuote non cancellano i dati già presenti;
  - la persona si riconosce dall'**email** (consigliata) o, se manca, dal nome;
  - reimportare lo stesso file non crea doppioni;
  - errori riga per riga (software inesistente o ambiguo, nome mancante, email non valida):
    con un errore l'import è bloccato.
- Se dopo un nuovo import del budget un software con utenti non c'è più (nome o fornitore
  cambiati), i suoi utenti restano salvati e compaiono in «Controlli sui dati».
- Per le licenze Microsoft 365 e Copilot gli utenti arriveranno in automatico da Microsoft 365
  in sola lettura (fase F2, fonti [8] e [9] di `PIANO.md`).

## Controlli sui dati

| Controllo | Tipo |
|---|---|
| Budget diverso da quantità × costo unitario (tolleranza 0,50 €) | da verificare |
| Quantità non intera | da verificare |
| Stessa attività e stessa società in più fogli di origine (possibile doppio conteggio) | da verificare |
| Utenti su un software che non è più nel budget | da verificare |
| Data di rinnovo mancante | da completare |
| Responsabile mancante | da completare |

## Sviluppo senza Docker

Serve [uv](https://docs.astral.sh/uv/): prepara l'ambiente con Python 3.12 o successivo e le
dipendenze bloccate in `uv.lock`.

```bash
uv sync
```

```bash
uv run uvicorn --factory piattaforma_it.main:create_app --reload
```

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check .
```

Variabili d'ambiente: `PIATTAFORMA_DATI` (cartella dei dati, predefinita `dati/`, esclusa da
git) e `PIATTAFORMA_DATABASE_URL` (predefinito SQLite in quella cartella). I test usano solo
dati inventati.

## Struttura

| Percorso | Contenuto |
|---|---|
| `src/piattaforma_it/main.py` | pagine e rotte web, intestazioni di sicurezza, export Excel |
| `src/piattaforma_it/modelli.py` | tabelle del database |
| `src/piattaforma_it/importa_budget.py` | lettura e import del file del budget |
| `src/piattaforma_it/utenti.py` | utenti e licenze: inserimento, import, modello Excel |
| `src/piattaforma_it/controlli.py` | controlli sui dati |
| `src/piattaforma_it/formati.py` | numeri, importi e date in italiano (ora di Roma) |
| `src/piattaforma_it/templates/`, `static/` | pagine Jinja2, stile, htmx 2.0.11 |
| `tests/` | test con dati inventati |
| `Dockerfile`, `docker-compose.yml` | immagine e avvio della demo |

## Sicurezza e dati

- I dati reali stanno solo nel volume Docker (o nella cartella `dati/`), mai nel repository:
  `.gitignore` esclude `dati/`, `*.xlsx`, `*.xls`, `*.csv`.
- Porta aperta solo su questo PC (`127.0.0.1:8000`); container senza privilegi (utente 10001)
  con controllo di salute su `/salute`.
- Content-Security-Policy restrittiva (solo risorse dell'app, nessuno script inline), niente
  risorse esterne: htmx è incluso nel repository con la sua licenza.
- File caricati: solo `.xlsx` (niente `.xlsm` con macro), dimensione e contenuto decompresso
  limitati; si leggono i valori salvati nel file, senza eseguire formule.
- Il nome utente arriverà dal login integrato di Azure (intestazione
  `x-ms-client-principal-name`, fonte [17] di `PIANO.md`). Fuori da Azure quell'intestazione
  si può falsificare: in questa demo serve solo come etichetta nello storico.

## Prima della produzione (fase F2)

Login Entra con ruoli, protezione CSRF dei moduli, migrazioni del database con Alembic (la
demo crea le tabelle all'avvio), Azure SQL al posto di SQLite, backup.

## Fonti

- FastAPI: https://fastapi.tiangolo.com/ · Starlette: https://www.starlette.io/ ·
  Uvicorn: https://www.uvicorn.org/
- Jinja2: https://jinja.palletsprojects.com/ · htmx 2.0.11 (licenza 0BSD):
  https://htmx.org/ e https://www.npmjs.com/package/htmx.org
- SQLAlchemy: https://www.sqlalchemy.org/ · openpyxl: https://openpyxl.readthedocs.io/ ·
  defusedxml: https://github.com/tiran/defusedxml
- uv e uso con Docker: https://docs.astral.sh/uv/guides/integration/docker/
- Docker, build secrets: https://docs.docker.com/build/building/secrets/ · nome del progetto
  Compose: https://docs.docker.com/reference/compose-file/version-and-name/
- Rete di WSL2: https://learn.microsoft.com/windows/wsl/networking
