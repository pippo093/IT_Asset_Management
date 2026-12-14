# Modelli CSV per il pilota

I quattro file contengono **solo dati di esempio** (persone inventate, dominio
`example.com`). Copiateli fuori dal repository, sostituite le righe con i dati reali
e importateli nell'ordine dei numeri. I file con dati reali non vanno mai nel repository.

Provati il 13/12/2026 su Snipe-IT v8.8.6 partendo da zero (vedi `GUIDA.md`, passo 7).

## Regole comuni

- Separatore **virgola**, codifica **UTF-8** (va bene anche "CSV UTF-8" di Excel).
- Prima riga = intestazioni, **scritte esattamente così** (sono i nomi che l'importatore di
  Snipe-IT riconosce: `app/Importer/Importer.php`, `$defaultFieldMap`). Le colonne in
  minuscolo con trattino basso (`asset_notes`, `start_date`, `locale`) vanno lasciate così.
- Date: `AAAA-MM-GG`; data e ora: `AAAA-MM-GG HH:MM:SS`.
- Società, sedi, categorie, produttori e fornitori che non esistono vengono **creati**
  dall'import: scrivete i nomi sempre nello stesso modo, altrimenti nascono doppioni.

## 01-utenti.csv

| Colonna | Obbligatoria | Note |
|---|---|---|
| First Name, Last Name | sì | |
| Email | sì | email aziendale |
| Username | sì | **uguale all'email (UPN)**: serve per l'accesso con Entra |
| Activated | sì | `yes`; se manca, gli utenti nuovi risultano disattivati |
| Company | sì | una delle 5 società |
| Location | no | sede principale della persona |
| Department, Job Title | no | |
| Manager Username | no | username del responsabile (deve essere già nel file, più in alto, o già importato) |
| start_date | no | data di assunzione: utile per l'onboarding |
| locale | no | `it-IT` = interfaccia in italiano per quella persona |

## 02-beni.csv

Solo i dati del bene, **senza assegnazioni** (quelle vanno nello storico).

| Colonna | Obbligatoria | Note |
|---|---|---|
| Asset Tag | no | vuota = Snipe-IT assegna il numero successivo (es. `ED-000006`) |
| Item Name | no | nome leggibile del bene |
| Category | sì | es. Laptop, Telefoni, Stampanti, Server |
| Model Name, Model Number, Manufacturer | sì (Model Name) | da web: abbinate **Model Name → "Nome modello"** |
| Serial Number | consigliata | serve anche per abbinare i laptop di Intune |
| Status | consigliata | uno stato già creato (GUIDA, passo 5); se manca, Snipe-IT usa il primo stato *Assegnabile* |
| Company, Location | sì | società proprietaria e sede fisica |
| Purchase Date, Purchase Cost, Supplier, Order Number | no | costo in EUR (valuta predefinita) |
| Warranty | no | mesi di garanzia |
| asset_notes | no | note sul bene |

## 03-storico.csv (solo da interfaccia web)

Una riga per ogni assegnazione, passata o attuale.

| Colonna | Note |
|---|---|
| Asset Tag | etichetta di un bene già importato |
| Name | **username** della persona (con `Target Type` = `user`) oppure **nome esatto della sede** (con `location`) |
| Checkout Date | inizio assegnazione |
| Checkin Date | fine assegnazione; **vuota = assegnazione ancora in corso** |
| Target Type | `user` oppure `location` (dispositivi condivisi: stampanti, server) |
| Notes | facoltativa, finisce nella cronologia |

In *Importa*: tipo "Beni - Checkin/Checkout History", spuntate "Prova ad abbinare gli
utenti con il nome utente" e nella mappatura abbinate **Name → "Nome"**.

## 04-licenze.csv (solo da interfaccia web)

Una riga **per ogni posto assegnato**: la licenza si ripete con lo stesso `Item Name` e
`Serial Number`, cambia solo `Username`. Non spuntate "Aggiornare i Valori Esistenti?".

| Colonna | Note |
|---|---|
| Item Name | nome della licenza |
| Serial Number | codice/chiave della licenza (insieme al nome identifica la licenza) |
| Seats | numero totale di posti |
| Category | categoria di tipo Licenza (es. Software) |
| Manufacturer, Company, Supplier, Order Number | |
| Purchase Date, Purchase Cost, Expiration Date | la scadenza fa partire l'avviso (GUIDA, passo 6) |
| Maintained, Reassignable | `yes` / `no` |
| Notes | |
| Username | persona a cui assegnare un posto (vuoto = nessuna assegnazione) |
