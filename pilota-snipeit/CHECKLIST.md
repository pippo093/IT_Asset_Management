# Checklist del pilota

Una riga per prova. Compilate le ultime tre colonne:
- **Esito**: OK / Parziale / KO / Non provato
- **Note**: cosa è successo, quanto tempo, cosa è mancato
- **Nostra app**: Tenere (così va bene) / Cambiare (serve, ma diverso) / Non serve

La colonna "Già verificato" riporta le prove fatte il 13/12/2026 con dati fittizi:
servono come punto di partenza, ma le prove vanno ripetute con **dati reali**.
Requisiti: R1 = hardware, R2 = licenze M365 e Copilot, R3 = abbonamenti software
(vedi `PIANO.md`).

## H – Hardware (R1)

| ID | Prova | Già verificato | Esito | Note | Nostra app |
|---|---|---|---|---|---|
| H1 | Assegnare un laptop a una persona e poi restituirlo (assegna / restituzione) | — | | | |
| H2 | "Chi ha cosa": dalla scheda di una persona vedere tutti i beni assegnati | — | | | |
| H3 | "Da quando": nella *Cronologia* del bene vedere le assegnazioni con le date reali | ✅ con import dello storico (passo 7) | | | |
| H4 | Dispositivo condiviso (stampante, server) assegnato a una sede, non a una persona | ✅ via storico, `Target Type` = location | | | |
| H5 | Stati del bene (Operativo, In riparazione, Dismesso) e filtri della lista | — | | | |
| H6 | Etichette con numero e QR: PDF, stampa di prova, lettura del QR con il telefono | ✅ PDF con QR generato | | | |
| H7 | Onboarding: assegnazione con accettazione e **firma** dell'utente (email → link → firma) | — | | | |
| H8 | Offboarding: "Stampa tutti assegnati" dalla scheda utente, poi restituzioni | — | | | |
| H9 | Kit predefiniti per l'onboarding (es. laptop + monitor + docking) | — | | | |
| H10 | Telefoni inseriti a mano con campi personalizzati (IMEI, numero, SIM) | — | | | |
| H11 | Ricerca rapida per etichetta o numero di serie | — | | | |
| H12 | Inventario fisico: "Revisione Inventario" di una sede | — | | | |
| H13 | Numerazione automatica delle etichette (`ED-000001`…) | ✅ etichetta vuota → numero successivo | | | |

## M – Più società

| ID | Prova | Già verificato | Esito | Note | Nostra app |
|---|---|---|---|---|---|
| M1 | Bene di una società assegnato a una persona di un'altra società | ✅ l'import dei beni lo **blocca** (messaggio solo nel log); l'import dello storico **no** | | | |
| M2 | Un membro del team IT non amministratore vede i beni di tutte le 5 società? | — | | | |
| M3 | Licenza o abbonamento pagato da più società (costo diviso): si può rappresentare? | ❌ atteso: ogni elemento ha una sola società | | | |

## I – Intune (laptop)

| ID | Prova | Già verificato | Esito | Note | Nostra app |
|---|---|---|---|---|---|
| I1 | Prova a vuoto, poi "Pull Now": quanti laptop abbinati per seriale e quanti utenti per email | — (serve il tenant) | | | |
| I2 | L'utente primario di Intune corrisponde a chi ha davvero il laptop? (confronto con l'Excel) | — | | | |
| I3 | Un connettore vale per una sola società: come separare i laptop delle 5 società? | — | | | |
| I4 | Dopo la sincronizzazione la Cronologia resta pulita (nessuna modifica ripetuta a ogni sync) | — | | | |

## L – Licenze e software (R3)

| ID | Prova | Già verificato | Esito | Note | Nostra app |
|---|---|---|---|---|---|
| L1 | Licenza nominale (es. CAD) con posti assegnati alle persone | ✅ import web: 3 posti, 2 assegnati | | | |
| L2 | Licenza su license server (posti non nominali): come la rappresentiamo? | — | | | |
| L3 | Avviso prima della scadenza via email | ✅ email in Mailpit; **una sola soglia** per tutto | | | |
| L4 | Campi per gli abbonamenti: responsabile, frequenza, preavviso, valuta | ❌ atteso: le licenze di Snipe-IT non hanno campi personalizzati | | | |
| L5 | Software installato rilevato da Intune | ❌ atteso: il connettore porta solo i dispositivi | | | |

## A – Accesso e sicurezza

| ID | Prova | Già verificato | Esito | Note | Nostra app |
|---|---|---|---|---|---|
| A1 | Accesso con account Entra (SAML) dal PC del pilota | — (serve il tenant) | | | |
| A2 | Permessi: 5+ persone IT con ruoli diversi (gruppi di permessi) | — | | | |
| A3 | Registro modifiche: chi ha cambiato cosa e quando | — | | | |

## D – Dati, import e report

| ID | Prova | Già verificato | Esito | Note | Nostra app |
|---|---|---|---|---|---|
| D1 | Import di un sottoinsieme dei dati reali: tempo, errori, correzioni fatte all'Excel | ✅ con i modelli fittizi | | | |
| D2 | Report ed export (es. beni per società, licenze in scadenza) | — | | | |
| D3 | Interfaccia in italiano: testi non tradotti o poco chiari | ✅ alcuni testi restano in inglese | | | |
| D4 | Tempo di un'assegnazione completa (laptop nuovo → persona → firma) | — | | | |

## Fuori dal pilota (li costruiamo direttamente nella nostra app)

Snipe-IT non li copre; non cercateli durante la prova:
- **R2 – Licenze M365 e Copilot**: assegnate vs usate, ultima attività, inattivi 30/60/90 giorni
  (dati da Microsoft Graph).
- **R3 – Registro abbonamenti** con responsabile, frequenza, preavviso, valuta, scadenza,
  avvisi e utilizzo reale dagli accessi Entra.
- **Software rilevato da Intune** e **app SaaS scoperte da Entra**.
