# Piattaforma IT – hardware, licenze e abbonamenti

Piattaforma interna per il team IT: chi ha quale dispositivo e da quando, licenze
Microsoft 365 e Copilot assegnate e usate, abbonamenti software con scadenze e avvisi.

Stato (14/12/2026):
- **fase F1 – pilota di Snipe-IT** pronto da usare;
- **prima demo della nostra app** (`app/`): software e licenze e attività dal Budget IT 2027,
  utenti con la loro licenza per ogni software, controlli sui dati, export Excel.

Le fasi successive sono in `PIANO.md`.

## Contenuto

| Percorso | Cosa contiene |
|---|---|
| `PIANO.md` | obiettivi, architettura, costi, fasi, domande aperte, fonti |
| `docs/decisioni.md` | registro delle decisioni prese |
| `pilota-snipeit/` | kit del pilota di una settimana (Snipe-IT con Docker su un PC) |
| `pilota-snipeit/GUIDA.md` | istruzioni passo passo per il team IT |
| `pilota-snipeit/CHECKLIST.md` | prove da fare e da valutare |
| `pilota-snipeit/FEEDBACK.md` | modulo di feedback per ogni persona |
| `pilota-snipeit/csv-modelli/` | modelli CSV con dati di esempio |
| `app/` | la nostra app (prima demo): codice, test, Docker |
| `app/README.md` | come provarla sul PC, regole di import, sicurezza, fonti |

## Avvio rapido del pilota

Su un PC con Ubuntu (WSL2) e Docker Engine (GUIDA.md, passo 2):

```bash
cd pilota-snipeit
./pilota.sh avvia
```

Poi aprite `http://localhost:8080` e seguite `pilota-snipeit/GUIDA.md` dal passo 4.

## Avvio rapido della demo

Stesso PC e stesso Docker del pilota:

```bash
cd app
docker compose up -d --build
```

Poi aprite `http://localhost:8000`, «Importa Excel» e caricate il file del budget
(dettagli in `app/README.md`).

## Regole del repository

- **Mai segreti nel repository**: `pilota-snipeit/.env` (password e chiavi) è escluso da `.gitignore`.
- **Mai dati reali**: Excel e CSV con nomi e assegnazioni restano fuori (`.gitignore` esclude
  `*.xlsx`, `*.xls`, `*.csv` e la cartella `dati/`); nel repository solo i modelli di esempio.
  Anche i test dell'app usano solo dati inventati.
- Script e file per Linux sempre con a capo Unix (`.gitattributes`).
