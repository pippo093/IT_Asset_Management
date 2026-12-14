# Piano – Piattaforma IT (hardware, licenze, abbonamenti)

Aggiornato al 14/12/2026. Stato: **fase F1 pronta** (kit del pilota Snipe-IT provato da zero
con dati fittizi) e **prima demo della nostra app** in `app/` con i dati del Budget IT 2027
(software e licenze, attività, utenti per software). Decisioni: `docs/decisioni.md`. Le fonti
tra parentesi quadre sono in fondo; quelle dell'app sono in `app/README.md`.

## 1. Obiettivo

Una piattaforma per il team IT (5+ persone, circa 150 utenti, 5 società) che sostituisce
gli Excel attuali.

| Requisito | Cosa deve fare |
|---|---|
| **R1 – Hardware** | Chi ha cosa e da quando, storico delle assegnazioni, stato del bene; dispositivi condivisi (server e stampanti in tutte le sedi) assegnati alla sede; etichette con numero e QR; consegna e riconsegna con firma (onboarding/offboarding); laptop da Intune, telefoni inseriti a mano; import dagli Excel (più fogli) |
| **R2 – Licenze M365 e Copilot** | Assegnate vs usate, ultima attività per utente, inattivi da 30/60/90 giorni |
| **R3 – Abbonamenti e software** | Costo, responsabile, frequenza, preavviso, valuta, scadenza, utenti; avviso prima della scadenza; uso reale dagli accessi Entra; scoperta delle app SaaS da Entra; licenze tecniche (quasi tutte nominali, due con license server); software rilevato da Intune |

Vincoli: login con account Entra; prima accesso solo dall'ufficio, poi da internet;
Azure a consumo; manutenzione a cura dell'IT manager; NetSuite e ticketing fuori
(costi inseriti a mano, ticketing in futuro).

## 2. Decisione principale

**Sviluppiamo tutto noi, hardware compreso** (D1). Snipe-IT [1] serve solo come pilota di una
settimana: il team lo prova con dati reali e i feedback diventano i requisiti della nostra app.

## 3. Architettura proposta

```
 Team IT (browser) — login Entra + MFA, prima solo dalla rete dell'ufficio
        │ login integrato Azure ("Easy Auth"), nessun codice di login [17]
        ▼
 ┌──────────────────────────────────────────────────────────────┐
 │ App "Piattaforma IT" (Python, FastAPI, pagine Jinja2 + HTMX) │
 │ Hardware · Licenze M365/Copilot · Abbonamenti · Software     │
 │ Import Excel · Avvisi email · Report ed export Excel         │
 │ Job giornalieri: Intune, Graph, accessi Entra, avvisi        │
 └───────┬──────────────────────┬─────────────────────┬─────────┘
         │ Graph sola lettura   │                     │
         │ (identità gestita)   ▼                     ▼
         │                Database             Blob Storage
         ▼                (vedi §4)            (moduli firmati, allegati)
 Microsoft 365: Intune · Entra ID · report M365/Copilot · invio email
 dalla casella condivisa dell'IT [19]
```

| Componente | Compriamo, installiamo o sviluppiamo |
|---|---|
| App (tutti i moduli) | **Sviluppiamo**: Python con FastAPI, pagine generate dal server (Jinja2 + HTMX, D16), SQLAlchemy e Alembic per il database |
| Login | Login integrato di Azure (Easy Auth) con Entra [17]; ruoli dal gruppo Entra del team IT |
| Dati Microsoft | Graph in sola lettura con identità gestita, senza segreti da rinnovare [16]: licenze [8][9], attività [10], Copilot [11], accessi [12], dispositivi e app rilevate [15] |
| Email di avviso | Graph `sendMail` dalla casella condivisa, permesso limitato a quella casella [19] |
| Etichette | Sviluppiamo: PDF con numero e QR; il QR contiene un indirizzo basato sull'etichetta (es. `…/t/ED-000001`), stabile nel tempo |
| Infrastruttura | Descritta come codice (Bicep); deploy da GitHub Actions con accesso federato, senza password salvate [18] |

## 4. Hosting e costi mensili (listino Azure, IVA esclusa)

| Opzione | Cosa comprende | Stima | Fonti |
|---|---|---|---|
| **Gratuita (proposta per partire)** | Container Apps a consumo (quota gratuita mensile) + **Azure SQL Database, offerta gratuita** (100.000 vCore-secondi e 32 GB di dati al mese per database, senza scadenza) + Storage e Key Vault a consumo | circa 0 € più pochi centesimi di spazio | [22] [25] |
| A costo fisso | App Service Linux B1 (circa 13 USD) + MySQL Flexible B1ms (12,41 USD di calcolo, più spazio e backup) | circa 30–35 USD | [20] [21] |

Note:
- Offerta gratuita di Azure SQL: nessuno SLA; al superamento della quota si sceglie se mettere
  in pausa il database fino al mese successivo o pagare la parte in più; con la pausa
  automatica il primo accesso dopo una pausa è più lento [25]. Da misurare in F2.
- La quota gratuita di Container Apps è per sottoscrizione: se altre app la usano, si riduce [22].
- PostgreSQL Flexible B1ms: prezzo non confermato dalla pagina ufficiale in questa ricerca.
- Prezzi in USD di listino, da riconfermare in euro per Italy North (le pagine prezzi Azure
  sono bloccate da questa sessione).
- Il codice resta indipendente dal database (SQLAlchemy): si può passare a un piano a pagamento
  senza riscrivere l'app.

## 5. Piano a fasi (durate indicative)

| Fase | Contenuto | Durata | Risultato |
|---|---|---|---|
| F0 Prerequisiti | Repository GitHub, PC del pilota (WSL consentito?), estratti Excel | questa settimana | Si può partire |
| **F1 Pilota Snipe-IT** | Kit pronto in `pilota-snipeit/`: guida, checklist, modelli CSV, modulo feedback | settimana dal 14/12 | Requisiti confermati dai feedback |
| F2 Fondamenta + M365/Copilot | Struttura dell'app, login, database, deploy; sincronizzazione Graph giornaliera; licenze assegnate/usate, inattivi 30/60/90, export Excel; conservazione 90 giorni (D3) | 2–3 settimane | Primo report delle licenze inutilizzate |
| F3 Hardware | Beni, assegnazioni con storico, sedi e dispositivi condivisi, stati, 5 società, etichette QR, consegna/riconsegna con firma, kit di onboarding, import Excel, sincronizzazione laptop da Intune, telefoni a mano | 3–4 settimane | Excel dell'hardware dismessi |
| F4 Abbonamenti | Registro dal License Register (Budget IT 2027) con responsabile, frequenza, preavviso, valuta, scadenza; avvisi a più soglie; uso dagli accessi Entra; scoperta app SaaS; costi per società | 2–3 settimane | Calendario dei rinnovi con avvisi |
| F5 Software e licenze tecniche | App rilevate da Intune; licenze nominali; le due licenze su license server | da stimare | Dipende dal tipo di license server |
| F6 Messa in produzione | Accesso solo dall'ufficio (restrizione IP), poi da internet con MFA; backup; manuale per l'IT manager | 1 settimana | Piattaforma in uso |
| F7 Futuro | NetSuite, ticketing, Power BI | — | — |

F2 non dipende dal pilota e può partire in parallelo; F3 parte dopo i feedback.

**Anticipato (13–14/12)**: una prima demo di F4 per vedere subito i dati reali (D20, D25):
- import dei fogli «Software e Licenze» e «Attività» con verifica dei totali;
- schede con dati di gestione e storico;
- utenti con la loro licenza per ogni software, inseriti a mano o importati da Excel;
- controlli sui dati ed export Excel.

Prima della produzione servono login, protezione CSRF dei moduli, migrazioni con Alembic e
Azure SQL (D22).

## 6. Cosa abbiamo imparato provando Snipe-IT (13/12, dati fittizi)

Dettagli e prove in `pilota-snipeit/GUIDA.md` e `CHECKLIST.md`. Indicazioni per la nostra app:

1. **Assegnazioni come elenco con inizio e fine.** L'assegnazione attuale è quella senza fine.
   In Snipe-IT le assegnazioni importate con i beni hanno nello storico la data dell'import:
   va usato un import a parte. Da noi un solo formato per storico e assegnazioni attuali.
2. **Stesse regole tra interfaccia e import.** In Snipe-IT l'import dello storico assegna un bene
   a una persona di un'altra società, cosa che l'assegnazione normale blocca.
3. **Import con anteprima ed errori riga per riga.** Da riga di comando Snipe-IT segnala gli
   scarti solo nel log; colonne abbinate male in italiano ("Model Name" → nome del bene).
4. **Date e formati espliciti.** `10/03/2025` viene letto come 3 ottobre: l'import deve
   riconoscere il formato italiano o rifiutare la riga.
5. **Avvisi per elemento.** Snipe-IT ha una sola soglia e un solo elenco di destinatari.
6. **Campi propri per gli abbonamenti.** Le licenze di Snipe-IT non hanno campi personalizzati.
7. **Licenze: import ripetibile.** Reimportando con "aggiorna" i posti raddoppiano.
8. **QR stabile**: basato sull'etichetta del bene, non sull'indirizzo interno di un programma.
9. **Interfaccia tutta in italiano** (in Snipe-IT restano testi in inglese).

## 7. Domande aperte

1. **Repository**: crei un repository **vuoto e privato** sul tuo account GitHub `pippo093`
   (nome proposto: `it-asset-platform`)? Poi lo collego io e carico il lavoro.
2. **Excel dell'hardware**: aspetto i file dei dispositivi (più fogli) o 10–20 righe
   anonimizzate per foglio.
3. **Intune**: l'utente primario dei laptop è affidabile? (prova I2 del pilota)
4. **Etichette**: va bene il formato `ED-000001`? Con che stampante e su che formato di etichetta?
5. **Telefoni**: quali campi servono (IMEI, numero, SIM, operatore…)?
6. **Società**: come si dividono i costi condivisi (per numero di utenti, percentuali fisse, altro)?
   In Intune esistono tag di ambito per società?
7. **License server**: quali prodotti e che tipo di server (FlexNet, Sentinel, CodeMeter, RLM, altro)?
8. **PC del pilota**: le policy Intune permettono WSL e la virtualizzazione?
9. **Database**: va bene partire con l'offerta gratuita di Azure SQL (senza SLA) o preferite il costo fisso?
10. **Costi in euro**: abilito per questa sessione `prices.azure.com` e `learn.microsoft.com`
    (lo approvi con un clic) per ricalcolare i prezzi per Italy North?
11. **Utenti per software**: oltre a Microsoft 365 (automatico in F2), da dove prendiamo gli
    utenti degli altri software? Console dei fornitori, Excel esistenti, accessi Entra?
12. **Budget**: «Data rinnovo» è la scadenza del contratto? Le quantità non intere (es. 51,6
    o 1,5) sono licenze o quote di costo? Chi verifica le incoerenze segnalate nei controlli?
13. **Stesso software in più società**: va bene un unico elenco di utenti, con la società
    di ciascuno, o serve un elenco per società?
14. **Attività e progetti**: basta la vista del budget o servono altre funzioni?

## Fonti

Numerazione del primo piano (13/12). Alcune fonti riguardano le alternative valutate e
scartate (Snipe-IT ospitato, Intune2snipe, GLPI, Lansweeper).

- [1] Snipe-IT v8.8.6, codice sorgente (versione provata nel pilota): https://github.com/grokability/snipe-it/tree/v8.8.6
- [2] Connettore Intune di Snipe-IT: https://github.com/grokability/snipe-it/blob/v8.8.6/app/SyncAdapters/Intune/IntuneAdapter.php e https://github.com/grokability/snipe-it/blob/v8.8.6/app/SyncAdapters/SyncsHostFromRecord.php
- [3] Storico con valori vecchi e nuovi: https://github.com/grokability/snipe-it/blob/v8.8.6/app/Models/Traits/Loggable.php
- [4] Import dello storico: https://github.com/grokability/snipe-it/blob/v8.8.6/app/Importer/AssetHistoryImporter.php
- [5] Campi licenza e avvisi di scadenza: https://github.com/grokability/snipe-it/blob/v8.8.6/app/Models/License.php
- [6] Prezzi di Snipe-IT ospitato: https://snipeitapp.com/pricing
- [7] Intune2snipe: https://github.com/brngates98/Intune2snipe
- [8] https://learn.microsoft.com/graph/api/subscribedsku-list
- [9] https://learn.microsoft.com/graph/api/user-list e https://learn.microsoft.com/graph/api/user-list-licensedetails
- [10] https://learn.microsoft.com/graph/api/reportroot-getoffice365activeuserdetail
- [11] https://learn.microsoft.com/microsoft-365/copilot/extensibility/api/admin-settings/reports/copilotreportroot-getmicrosoft365copilotusageuserdetail
- [12] https://learn.microsoft.com/graph/api/signin-list
- [13] Conservazione dei log Entra: https://learn.microsoft.com/entra/identity/monitoring-health/reference-reports-data-retention
- [14] Nomi nascosti nei report: https://learn.microsoft.com/graph/api/resources/report e https://learn.microsoft.com/graph/api/adminreportsettings-update
- [15] https://learn.microsoft.com/graph/api/intune-devices-manageddevice-list e https://learn.microsoft.com/graph/api/intune-devices-detectedapp-list
- [16] Identità gestita con permessi Graph: https://learn.microsoft.com/entra/identity/managed-identities-azure-resources/assign-app-role-managed-identity-powershell
- [17] Login integrato di App Service: https://learn.microsoft.com/azure/app-service/overview-authentication-authorization e, per Container Apps, https://learn.microsoft.com/azure/container-apps/authentication
- [18] Deploy da GitHub Actions: https://learn.microsoft.com/azure/app-service/deploy-github-actions
- [19] https://learn.microsoft.com/graph/api/user-sendmail e https://learn.microsoft.com/exchange/permissions-exo/application-rbac (quest'ultima da rileggere in F2)
- [20] Prezzi MySQL Flexible Server: https://azure.microsoft.com/pricing/details/mysql/
- [21] Prezzi App Service Linux: https://azure.microsoft.com/pricing/details/app-service/linux/
- [22] Quota gratuita di Container Apps: https://learn.microsoft.com/azure/container-apps/billing
- [23] GLPI: https://github.com/glpi-project/glpi e https://www.glpi-project.org/en/pricing/
- [24] Prezzi Lansweeper: https://www.lansweeper.com/pricing/
- [25] Offerta gratuita di Azure SQL Database: https://learn.microsoft.com/azure/azure-sql/database/free-offer e domande frequenti https://learn.microsoft.com/azure/azure-sql/database/free-offer-faq
