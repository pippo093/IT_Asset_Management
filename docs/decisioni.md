# Registro decisioni

Ogni decisione ha data, origine e conseguenze. Per cambiarne una, aggiungete una riga
nuova che la sostituisce: non cancellate le vecchie.

| ID | Data | Decisione | Origine | Conseguenze |
|---|---|---|---|---|
| D1 | 13/12/2026 | Dopo il pilota sviluppiamo tutto noi, hardware compreso | risposta 1 (opzione B) | Snipe-IT solo come pilota di una settimana; i feedback diventano requisiti |
| D2 | 13/12/2026 | Pilota con Docker su un PC | risposta 3 | Docker Engine in Ubuntu/WSL2: Docker Desktop è a pagamento sopra 250 dipendenti o 10 M$ di fatturato |
| D3 | 13/12/2026 | Dati di attività per utente approvati dal DPO, conservati 90 giorni | risposta 6 | La nostra app cancella i dati di attività più vecchi di 90 giorni |
| D4 | 13/12/2026 | Avvisi solo via email, da una casella condivisa | risposta 7 | Niente Teams; permesso di invio limitato a quella casella |
| D5 | 13/12/2026 | Intune contiene solo i laptop aziendali; i telefoni si inseriscono a mano | risposta 8 | Sincronizzazione Intune solo per i laptop |
| D6 | 13/12/2026 | Etichette con numero e QR per tutti i beni, anche server e stampanti di tutte le sedi | risposta 9 | Oggi non esistono codici: formato da definire (proposta `ED-000001`) |
| D7 | 13/12/2026 | Consegna e riconsegna con firma (onboarding e offboarding) | risposta 10 | Modulo con firma e PDF archiviato |
| D8 | 13/12/2026 | Alcuni elementi sono solo di ED S.p.A., altri divisi tra società | risposta 11 | Servono la società proprietaria e una regola di ripartizione dei costi |
| D9 | 13/12/2026 | Licenze nominali per quasi tutti i software, due con license server | risposta 12 | Tipo di license server da chiarire |
| D10 | 13/12/2026 | Inventario software dalle app rilevate da Intune | risposta 13 | Nessun agente da installare sui PC |
| D11 | 13/12/2026 | Registro abbonamenti dal License Register (Budget IT 2027), con responsabile, frequenza, preavviso, valuta e scadenza | risposta 14 | Import iniziale da quel foglio |
| D12 | 13/12/2026 | Le app SaaS con login Entra non sono note: le scopre l'app | risposta 15 | Lettura delle app aziendali e dei log di accesso di Entra |
| D13 | 13/12/2026 | Accesso prima solo dall'ufficio, poi da internet | risposta 16 | Restrizione IP all'avvio; poi internet con MFA |
| D14 | 13/12/2026 | Azure a consumo | risposta 17 | Proposta: offerta gratuita (Container Apps + Azure SQL free), in alternativa costo fisso (PIANO §4) |
| D15 | 13/12/2026 | Manutenzione a cura dell'IT manager | risposta 18 | Manuale operativo e aggiornamenti semplici |
| D16 | 13/12/2026 | Pagine generate dal server (Jinja2 + HTMX), niente frontend separato | risposta 19 | Meno componenti da mantenere |
| D17 | 13/12/2026 | Il consenso ai permessi Graph lo dà un Privileged Role Administrator | risposta 4 | Una sola approvazione per i permessi in sola lettura |
| D18 | 13/12/2026 | Repository sul GitHub `pippo093` | risposta 5 | Repository da creare vuoto e privato, poi collegato |
| D19 | 13/12/2026 | Nel pilota storico e licenze si importano solo dall'interfaccia web; le assegnazioni attuali passano dallo storico | prove sul pilota | Vedi `pilota-snipeit/GUIDA.md`, passo 7 |
| D20 | 13/12/2026 | La prima demo è la nostra app (non Snipe-IT), con software e licenze e attività dal Budget IT 2027 | richiesta del 13/12 | Modulo abbonamenti (F4) anticipato; Snipe-IT resta solo per il pilota |
| D21 | 13/12/2026 | ~~Fino alla produzione l'import del budget sostituisce software e attività~~ sostituita da D27 | proposta per la demo | Superata il 14/12 |
| D22 | 13/12/2026 | Demo con SQLite e tabelle create all'avvio; Alembic e Azure SQL prima della produzione | proposta per la demo | Se una versione della demo cambia il database: `docker compose down -v` e nuovo import |
| D23 | 13/12/2026 | htmx incluso nel repository, Content-Security-Policy restrittiva, nessuna risorsa esterna | sicurezza | Niente CDN; htmx si aggiorna a mano verificandone l'impronta |
| D24 | 13/12/2026 | I controlli sui dati segnalano e non correggono | regola «non inventare» | Le correzioni si fanno nel file del budget e si reimporta |
| D25 | 14/12/2026 | Cliccando un software si vedono gli utenti con la loro licenza; inserimento a mano e import da Excel con anteprima; chi viene tolto resta tra gli ex utenti | richiesta del 14/12 | Utenti e licenze sono indipendenti dall'import del budget e restano quando lo si reimporta |
| D26 | 14/12/2026 | Un software si riconosce da prodotto e fornitore; l'import utenti è l'elenco completo dei software presenti nel file | proposta, da confermare | Se nel budget cambia nome o fornitore di un software, i suoi utenti restano salvati e compaiono nei controlli |
| D27 | 14/12/2026 | Prezzo, quantità e budget si modificano nell'app; il reimport del budget aggiorna le righe e conserva i valori modificati nell'app (anteprima con le differenze) | risposte del 14/12 | Le righe modificate non vengono cancellate né sovrascritte; senza modifiche il file aggiorna i valori |
| D28 | 14/12/2026 | Nei software il budget 2026 e 2027 si ricalcola (quantità × costo unitario) quando cambiano quantità o costo, ma si può scrivere un budget diverso e salvarlo così com'è | richieste del 14/12 | Il calcolo avviene nella pagina (script `budget.js`) e, senza script, al salvataggio se il budget inviato è quello già salvato; per le attività i budget restano a mano |
| D29 | 14/12/2026 | Nuove voci e modifica di tutti i dati dalla scheda; «Estrai Excel» produce il file nel formato del budget | richiesta del 14/12 | Interpretazione: stesso formato dell'import, quindi reimportabile (da confermare) |
| D30 | 14/12/2026 | La pagina iniziale si chiama «Dashboard» | richiesta del 14/12 | Nome nel menu, nel titolo e nella documentazione |
| D31 | 14/12/2026 | L'import utenti ha anche «User role» (dopo Licenza) e «Last Access» (dopo Dal), come nel file dell'utente; la scheda mostra Ruolo e Ultimo accesso | richiesta del 14/12 | «Dal» accetta anche «aaaa-mm-gg hh:mm:ss UTC» (convertito all'ora italiana); i database già creati si aggiornano da soli. Last Access potrà alimentare i controlli di inattività (da confermare) |
| D32 | 14/12/2026 | Software e attività hanno Stato (Informazioni mancanti / Da approvare / Approvato, scelto a mano), «Già speso 2026» e «Da spendere 2026» inseriti a mano; la stima (speso + da spendere) è confrontata con il budget 2026: Under, In linea, Over budget | richiesta del 14/12 | Interpretazione da confermare: l'anno è il 2026 e, se manca uno dei due importi, vale zero. I valori non fanno parte del file budget (non vanno in «Estrai Excel», sì nell'elenco filtrato) |
| D33 | 14/12/2026 | Filtri aggiunti alle due elenchi: Fornitore, Stato e Stima di spesa (under, in linea, over, senza stima) | richiesta del 14/12 | Interpretazione da confermare: «filtri» = su queste colonne |
