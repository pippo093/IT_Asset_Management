# Guida al pilota Snipe-IT (1 settimana)

Scopo: far provare Snipe-IT al team IT per una settimana e raccogliere feedback per
costruire **la nostra app** (decisione D1 in `docs/decisioni.md`). Snipe-IT non
andrà in produzione: alla fine del pilota si cancella tutto (passo 11).

Versione provata: **Snipe-IT v8.8.6** (immagine Docker `snipe/snipe-it:v8.8.6`).
Le note "✅ Verificato" indicano cose provate il 13/12/2026 con dati fittizi, seguendo
questa guida dall'inizio alla fine.

Documenti collegati:
- `CHECKLIST.md`: le prove da fare durante la settimana, con l'esito da compilare.
- `FEEDBACK.md`: il modulo che ogni persona del team compila alla fine.
- `csv-modelli/LEGGIMI.md`: i modelli CSV per importare i dati.

---

## Passo 1 – Prima di iniziare

- **PC**: un PC del team IT con Windows 11 (o Windows 10 recente) e **BitLocker attivo**:
  nel pilota finiscono dati personali reali (nomi, email, assegnazioni).
- **Criteri Intune**: verificate che sul PC scelto siano consentiti WSL e la
  virtualizzazione. Se sono bloccati, il pilota non parte (vedi domande aperte nel PIANO).
- **Dati**: importate solo ciò che serve alla prova (per esempio una sede o un reparto),
  non tutto l'Excel. I file reali non vanno mai nel repository (`.gitignore` li esclude).
- **Accesso**: all'inizio Snipe-IT risponde solo sul PC che lo ospita
  (`http://localhost:8080`). Per i colleghi vedi il passo 10.

## Passo 2 – Installare WSL2 e Docker Engine

Usiamo **Docker Engine dentro Ubuntu (WSL2)**, non Docker Desktop.
Motivo: Docker Desktop è gratuito solo per aziende con meno di 250 dipendenti **e**
meno di 10 milioni di dollari di fatturato; altrimenti serve un abbonamento a
pagamento ([licenza Docker Desktop](https://docs.docker.com/subscription/desktop-license/)).
Docker Engine è open source (licenza Apache 2.0,
[moby/moby](https://github.com/moby/moby/blob/master/LICENSE)).

1. **WSL2 con Ubuntu** – PowerShell **come amministratore**, poi riavviate il PC
   ([Microsoft: installare WSL](https://learn.microsoft.com/windows/wsl/install)):

   ```powershell
   wsl --install
   ```

   Al riavvio si apre Ubuntu: scegliete nome utente e password Linux.

2. **Docker Engine** – nel terminale Ubuntu, i comandi della guida ufficiale
   ([Docker: Install Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)):

   ```bash
   sudo apt update
   sudo apt install ca-certificates curl
   sudo install -m 0755 -d /etc/apt/keyrings
   sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
   sudo chmod a+r /etc/apt/keyrings/docker.asc
   ```

   ```bash
   sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
   Types: deb
   URIs: https://download.docker.com/linux/ubuntu
   Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
   Components: stable
   Architectures: $(dpkg --print-architecture)
   Signed-By: /etc/apt/keyrings/docker.asc
   EOF
   ```

   ```bash
   sudo apt update
   sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   ```

3. **Usare Docker senza sudo** – poi chiudete e riaprite il terminale
   ([Docker: Linux post-installation steps](https://docs.docker.com/engine/install/linux-postinstall/)):

   ```bash
   sudo usermod -aG docker $USER
   ```

4. **Prova**:

   ```bash
   docker run hello-world
   ```

   Se risponde "Cannot connect to the Docker daemon", avviatelo con
   `sudo service docker start`.

## Passo 3 – Avviare il pilota

1. Copiate la cartella `pilota-snipeit` **dentro Ubuntu** (per esempio in `~/pilota-snipeit`),
   non in `C:\` (`/mnt/c/...`): lì i permessi del file `.env` non funzionano.
   Il modo più semplice: `git clone` del repository dal terminale Ubuntu, oppure
   "Download ZIP" da GitHub e copia in `\\wsl$\Ubuntu\home\<utente>\`.
2. Avviate:

   ```bash
   cd ~/pilota-snipeit
   ./pilota.sh avvia
   ```

   La prima volta lo script crea `.env` con password casuali e la chiave `APP_KEY`,
   scarica le immagini e avvia tre container: Snipe-IT, database MariaDB e Mailpit.
   ✅ Verificato: da zero a "pronto" in meno di un minuto (immagini già scaricate).

Comandi utili (`./pilota.sh` senza argomenti mostra l'elenco):

| Comando | Cosa fa |
|---|---|
| `./pilota.sh stato` | mostra i container |
| `./pilota.sh log` | segue il log di Snipe-IT |
| `./pilota.sh ferma` | ferma tutto, i dati restano |
| `./pilota.sh avvia` | riavvia (le volte successive non ricrea `.env`) |
| `./pilota.sh importa utenti FILE` / `importa beni FILE` | import CSV da riga di comando |
| `./pilota.sh log-import` | righe scartate dall'ultimo import |
| `./pilota.sh backup` | copia di sicurezza in `./backup/` |
| `./pilota.sh elimina` | fine pilota: cancella container, dati e `.env` |

> **Usate sempre `http://localhost:8080`**, non `http://127.0.0.1:8080`.
> Snipe-IT risponde solo all'indirizzo scritto in `APP_URL`; con 127.0.0.1 dà
> "400 Bad Request". ✅ Verificato.

## Passo 4 – Configurazione guidata (primo accesso)

Aprite `http://localhost:8080`: parte la configurazione in 4 passi.

1. **Controllo configurazione**: l'unica riga rossa attesa è "Config File" (Snipe-IT non
   riesce a verificare da solo che `.env` non sia esposto: nel pilota non lo è, perché
   la porta è aperta solo su questo PC). "Send Test" manda una email a Mailpit.
2. **Crea tabelle database**: "Nothing to migrate" è normale (le tabelle le crea l'avvio).
3. **Utente amministratore** – valori consigliati:
   - Nome sito: `Pilota Snipe-IT`
   - Utente: un **account locale di emergenza** (es. `admin.pilota`), non il vostro
     account aziendale; password lunga, conservata nel gestore password del team.
   - Prefisso: `ED-`, lunghezza `6`, "Genera tag beni ad incremento automatico" ✔
     → etichette `ED-000001`, `ED-000002`… (**formato da confermare**, vedi PIANO).
   - "Supporto completo ad aziende multiple" ✔ (5 società; vedi la prova M1 in CHECKLIST).
   - Lingua predefinita: Italiano. Valuta: `EUR`.
4. **Fine**: si entra nella dashboard.

> ✅ Verificato: la lingua scelta qui vale per il sito, ma **l'utente amministratore
> resta in inglese**. Correggete da: menu utente in alto a destra → *Modifica profilo*
> (`/account/profile`) → Lingua: Italiano → Salva.

## Passo 5 – Impostazioni di base

Menu **Impostazioni Admin** (ingranaggio in alto a destra) e menu laterale.
Fatelo **prima** degli import, così gli import trovano i valori giusti.

- **Società** (5): ED S.p.A., ED HoldCo, ED Operations, ED USA, ED Manufacturing
  (scrivetele esattamente come compariranno nei CSV).
- **Sedi**: tutte le sedi; per server e stampanti potete creare sotto-sedi
  (es. "Milano – sala server").
- **Categorie** – tipo *Bene*: Laptop, Telefoni, Stampanti, Server, Monitor…;
  tipo *Licenza*: Software.
- **Etichette di stato** – createle a mano con il tipo giusto:
  `Operativo` (tipo *Assegnabile*), `In riparazione` (*In attesa*), `Dismesso` (*Archiviato*),
  `Smarrito/Rubato` (*Non distribuibile*).
  ✅ Verificato nel codice: se un CSV contiene uno stato che non esiste, l'import lo crea
  come **Assegnabile** (`app/Importer/ItemImporter.php`, `createOrFetchStatusLabel`).
- **Campi personalizzati per i telefoni** (IMEI, numero, SIM…): *Campi Personalizzati* →
  create i campi e raggruppateli in un set (l'interfaccia italiana lo chiama "Campi"),
  poi associate il set al modello del telefono.
  Quali campi servono è una domanda aperta (vedi PIANO).

## Passo 6 – Avvisi, etichette QR, accettazione con firma

**Avvisi di scadenza** – *Impostazioni Admin → Notifiche*:
"Attiva Email di Avviso" ✔, "Invia avvisi a" = casella condivisa dell'IT,
"Soglia Avvisi Scadenza" = giorni di preavviso.
Snipe-IT ha **una sola soglia** per tutto e invia il riepilogo una volta al giorno.
✅ Verificato: con soglia 30 giorni, una licenza in scadenza il 31/12/2026 ha generato
l'email "Report Licenze in scadenza", arrivata in Mailpit (`http://localhost:8025`).
Nel pilota **nessuna email esce dal PC**: le vedete tutte in Mailpit.

**Etichette con QR** – *Impostazioni Admin → Etichette*: attivate "Nuovo motore etichette";
"Contenuto Codice a Barre 2D" decide cosa c'è nel QR.
✅ Verificato: dalla lista Beni → seleziona → azione di gruppo "Genera etichette" esce un PDF
con QR + codice a barre + nome, seriale, modello.
> Nel pilota **non stampate etichette definitive**: con il valore predefinito il QR contiene
> l'indirizzo della pagina del bene su Snipe-IT (`http://localhost:8080/hardware/…`), che
> sparirà a fine pilota. Se volete provarle su un dispositivo, scegliete come contenuto
> l'etichetta del bene in chiaro ("plain asset tag"): resterà valida anche nella nostra app.
> Il tipo di stampante per etichette è una domanda aperta.

**Accettazione con firma (consegna in onboarding)**:
- *Impostazioni Admin → Generali*: "Richiedi la firma" ✔ e testo EULA.
- Nella categoria (es. Laptop): "Richiedi che gli utenti confermino l'accettazione…" ✔.
- All'assegnazione l'utente riceve un'email (in Mailpit) con il link per accettare e firmare.
  Per firmare deve poter accedere a Snipe-IT (passo 8, oppure un account locale di prova).

**Riconsegna (offboarding)**: scheda utente → "Stampa tutti assegnati" produce l'elenco dei beni
da farsi restituire; poi "Restituzione" (check-in) bene per bene.

## Passo 7 – Importare i dati

Ordine: **utenti → beni → storico → licenze**. Modelli e regole in `csv-modelli/LEGGIMI.md`.

Regole che valgono per tutti i file (✅ verificate):
- **Separatore virgola**. Snipe-IT non legge il punto e virgola: se Excel salva con `;`
  lo script lo segnala. Codifica UTF-8 (va bene anche "CSV UTF-8" di Excel).
- **Date in formato `AAAA-MM-GG`** (con ora: `AAAA-MM-GG HH:MM:SS`).
  `10/03/2025` viene letto come **3 ottobre**, non 10 marzo.
- **Username = email aziendale (UPN)**: serve per l'accesso con Entra (passo 8);
  Snipe-IT abbina l'utente SAML allo username (`app/Services/Saml.php`).

| File | Come importarlo | Attenzione |
|---|---|---|
| `01-utenti.csv` | `./pilota.sh importa utenti FILE` oppure web (*Importa* → Utenti) | colonna `Activated` = `yes`, altrimenti gli utenti risultano disattivati e non possono accedere |
| `02-beni.csv` | `./pilota.sh importa beni FILE` oppure web (*Importa* → Beni) | da web, nella mappatura cambiate **Model Name** da "Bene Nome" a **"Nome modello"** (in italiano l'abbinamento automatico è sbagliato); etichetta vuota = numero automatico |
| `03-storico.csv` | **solo web**: *Importa* → "Beni - Checkin/Checkout History" | spuntate **"Prova ad abbinare gli utenti con il nome utente"**; nella mappatura abbinate **Name → "Nome"** |
| `04-licenze.csv` | **solo web**: *Importa* → Licenze | **non** spuntate "Aggiornare i Valori Esistenti?" |

Import dello storico, passo 1 (opzione "nome utente"):
![Opzioni dell'import dello storico](img/import-storico-opzioni.png)

Import dei beni da web: qui "Model Name" va cambiato da "Bene Nome" a "Nome modello":
![Mappatura delle colonne dei beni](img/import-beni-mappatura.png)

Perché storico e licenze solo da web (✅ provato con dati fittizi):
- da riga di comando lo storico non trova nessun utente (né per nome né per username);
- da riga di comando le licenze non assegnano i posti quando è attivo il supporto multi-società;
- reimportando le licenze con "Aggiornare i Valori Esistenti" i posti raddoppiano (3 → 6).

**Assegnazioni attuali: mettetele nello storico**, con "Checkin Date" vuota.
✅ Verificato: se l'assegnazione arriva dall'import dei beni, la Cronologia del bene mostra
la data dell'import invece di quella reale; dall'import dello storico la data è corretta.

Dopo ogni import controllate la lista e `./pilota.sh log-import` (le righe scartate per
riga di comando sono scritte solo lì).

## Passo 8 – Accesso con account Microsoft (SAML) – facoltativo

Serve un amministratore Entra (almeno *Cloud Application Administrator*,
[Microsoft: abilitare SSO SAML per un'app](https://learn.microsoft.com/entra/identity/enterprise-apps/add-application-portal-setup-sso)).
Funziona **solo dal PC che ospita Snipe-IT**: Entra accetta indirizzi `http://` solo per
`localhost` ([Microsoft: restrizioni degli URL di risposta](https://learn.microsoft.com/entra/identity-platform/reply-url)).
Se il portale rifiutasse l'indirizzo, saltate il passo: l'accesso con Entra si proverà
nella nostra app su Azure, in https.

1. Entra → *Applicazioni aziendali* (Enterprise applications) → *Nuova applicazione* →
   *Crea la tua applicazione* (Create your own application, non della raccolta) →
   nome `Snipe-IT pilota (da cancellare)`.
2. *Single sign-on* → SAML → *Configurazione SAML di base* (Basic SAML Configuration):
   - Identificatore (ID entità): `http://localhost:8080`
   - URL di risposta (ACS): `http://localhost:8080/saml/acs`
   - URL di accesso: `http://localhost:8080/login/saml`
   - URL di disconnessione: `http://localhost:8080/saml/sls`
   (indirizzi letti da `php artisan route:list`; l'ID entità è `APP_URL`, `app/Services/Saml.php`)
3. Attributi: lasciate l'identificatore utente `user.userprincipalname` (= username in Snipe-IT).
4. Scaricate il *Federation Metadata XML* (sezione certificati SAML). In *Utenti e gruppi*
   assegnate all'app solo le persone del team IT.
5. Snipe-IT → `http://localhost:8080/admin/saml`: abilitate SAML, incollate il contenuto
   dell'XML nel campo dei metadati dell'IdP, salvate. I metadati di Snipe-IT sono su
   `http://localhost:8080/saml/metadata`.
6. Tenete l'account locale `admin.pilota` per i casi in cui SAML non funziona.

## Passo 9 – Connettore Intune (laptop) – facoltativo

Snipe-IT v8.8 ha un connettore Intune integrato (*Sync Adapters*,
`http://localhost:8080/admin/adapters`). Snipe-IT stesso lo segnala come
**sperimentale** ("Here be dragons"): fate un backup prima (`./pilota.sh backup`).
I telefoni non sono in Intune: si inseriscono a mano o da CSV.

1. Entra → *Registrazioni app* (App registrations) → nuova: `Snipe-IT pilota Intune (da cancellare)`.
2. *Autorizzazioni API* (API permissions) → Microsoft Graph → **Autorizzazioni dell'applicazione**
   (Application permissions) →
   `DeviceManagementManagedDevices.Read.All` (sola lettura); consenso amministratore
   (ruolo *Privileged Role Administrator*).
3. *Certificati e segreti* (Certificates & secrets) → nuovo segreto con **scadenza breve**
   (es. 30 giorni).
4. Snipe-IT → Sync Adapters → aggiungete "Intune": ID tenant, ID client, segreto.
   Impostazioni consigliate per la prova:
   - *Assign to Snipe-IT user*: "Match by email address only" (gli utenti importati hanno
     email = UPN);
   - *Match vendor hosts to existing assets by serial number* ✔ (abbina i laptop già importati);
   - *Suppress notifications* ✔ (nessuna email agli utenti);
   - *Company*: un connettore vale per **una sola società**; i dispositivi Intune di più società
     vanno separati (vedi prova I3 in CHECKLIST).
5. Prima una prova a vuoto da riga di comando, dalla cartella del pilota (non scrive nulla):

   ```bash
   docker compose exec app php artisan snipeit:pull-inventory --dry-run --limit=10
   ```

   poi "Pull Now". **Non premete "Test 1 Push"**: secondo il testo di Snipe-IT invia
   davvero dati a Intune (e il permesso concesso è di sola lettura).
6. Controllate nella Cronologia dei laptop come appaiono le assegnazioni da Intune
   (nota "Assigned via sync").

## Passo 10 – Accesso da altri PC – facoltativo

Solo se serve davvero (dati personali in un pilota senza https):
1. In `.env`: `BIND_ADDRESS=0.0.0.0` e `APP_URL=http://NOME-PC:8080` (lo stesso indirizzo
   che useranno i colleghi), poi `./pilota.sh ferma` e `./pilota.sh avvia`.
2. WSL: con Windows 11 22H2 o successivo attivate la rete *mirrored* in `%UserProfile%\.wslconfig`
   ([Microsoft: rete in WSL](https://learn.microsoft.com/windows/wsl/networking)):

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

   poi `wsl --shutdown` da PowerShell e riaprite Ubuntu.
3. Firewall di Windows: regola in ingresso per la porta 8080, solo rete aziendale.
4. Da altri PC l'accesso SAML non funziona (non è localhost): servono account locali.

## Passo 11 – Backup e fine pilota

- Backup: `./pilota.sh backup` (in `./backup/`, contiene dati personali: disco cifrato).
- Fine pilota (dopo aver raccolto `FEEDBACK.md`):

  ```bash
  ./pilota.sh elimina
  ```

  Poi in Entra cancellate l'applicazione aziendale SAML e la registrazione app Intune
  (con il suo segreto), e cancellate eventuali backup e CSV reali.

## Problemi frequenti

| Sintomo | Soluzione |
|---|---|
| "400 Bad Request" nel browser | usate `http://localhost:8080` (vedi passo 3) |
| "Docker non risponde" | `sudo service docker start` |
| `$'\r': command not found` | il file è stato salvato con a capo Windows: riscaricatelo dentro Ubuntu con `git clone` |
| Import finito ma mancano righe | `./pilota.sh log-import` |
| Tutti i campi in una colonna | il CSV usa `;`: salvatelo con la virgola |
| Date sbagliate (mese e giorno invertiti) | usate `AAAA-MM-GG` |

## Fonti

- Snipe-IT v8.8.6: codice e file Docker ufficiali, <https://github.com/grokability/snipe-it/tree/v8.8.6>
  (compose: `docker-compose.yml`, variabili: `.env.docker`; import: `app/Importer/`).
- WSL: <https://learn.microsoft.com/windows/wsl/install>, <https://learn.microsoft.com/windows/wsl/networking>
- Docker Engine su Ubuntu: <https://docs.docker.com/engine/install/ubuntu/>, <https://docs.docker.com/engine/install/linux-postinstall/>
- Licenza Docker Desktop: <https://docs.docker.com/subscription/desktop-license/>
- Entra SAML: <https://learn.microsoft.com/entra/identity/enterprise-apps/add-application-portal-setup-sso>,
  <https://learn.microsoft.com/entra/identity-platform/reply-url>
- Mailpit: <https://github.com/axllent/mailpit>
