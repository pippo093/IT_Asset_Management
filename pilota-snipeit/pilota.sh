#!/usr/bin/env bash
# Gestione del pilota Snipe-IT su un PC (Ubuntu in WSL2 oppure Linux, con Docker).
#
# Uso:
#   ./pilota.sh avvia              prima volta: crea .env (password casuali e APP_KEY), poi avvia
#   ./pilota.sh stato              mostra i container
#   ./pilota.sh log                segue il log di Snipe-IT (Ctrl+C per uscire)
#   ./pilota.sh ferma              ferma i container, i dati restano
#   ./pilota.sh importa TIPO FILE  importa un CSV da riga di comando (TIPO: utenti | beni)
#                                  storico e licenze: solo dall'interfaccia web (GUIDA.md)
#   ./pilota.sh log-import         ultime righe del log degli import (righe scartate)
#   ./pilota.sh backup             crea un backup e lo copia in ./backup/
#   ./pilota.sh elimina            fine pilota: cancella container, dati e .env
set -euo pipefail

cd "$(dirname "$0")"

compose() { docker compose "$@"; }

errore() { echo "ERRORE: $*" >&2; exit 1; }

leggi_env() {
  # Legge una variabile da .env senza eseguire il file.
  local valore
  valore=$(grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | tr -d "'\"")
  echo "${valore}"
}

controlla_docker() {
  command -v docker >/dev/null 2>&1 || errore "Docker non trovato. Vedi GUIDA.md, passo 2."
  docker compose version >/dev/null 2>&1 || errore "Manca il plugin 'docker compose'. Vedi GUIDA.md, passo 2."
  docker info >/dev/null 2>&1 || errore "Docker è installato ma non risponde: avvialo (sudo service docker start) e riprova."
}

casuale() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 16
  else
    head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n'
  fi
}

prepara_env() {
  if [[ -f .env ]]; then
    return
  fi
  echo "Prima esecuzione: creo .env con password casuali..."
  cp .env.esempio .env
  chmod 600 .env
  sed -i "s|^DB_PASSWORD=.*|DB_PASSWORD=$(casuale)|" .env
  sed -i "s|^MYSQL_ROOT_PASSWORD=.*|MYSQL_ROOT_PASSWORD=$(casuale)|" .env

  echo "Scarico le immagini (la prima volta può richiedere qualche minuto)..."
  compose pull

  echo "Genero la chiave dell'applicazione (APP_KEY)..."
  local chiave
  chiave=$(compose run --rm --no-deps -T app php artisan key:generate --show 2>/dev/null \
    | tr -d '\r' | grep -E '^base64:' | tail -n 1 || true)
  [[ -n "${chiave}" ]] || errore "non sono riuscito a generare APP_KEY. Cancella .env e riprova."
  sed -i "s|^APP_KEY=.*|APP_KEY=${chiave}|" .env

  # APP_URL deve corrispondere alla porta scelta.
  local porta
  porta=$(leggi_env APP_PORT)
  sed -i "s|^APP_URL=.*|APP_URL=http://localhost:${porta:-8080}|" .env
}

attendi_avvio() {
  local porta url codice
  porta=$(leggi_env APP_PORT)
  # /health risponde sempre. Le altre pagine rispondono solo all'host
  # scritto in APP_URL (localhost): con 127.0.0.1 Snipe-IT dà errore 400.
  # --noproxy evita che un proxy aziendale intercetti la richiesta locale.
  url="http://localhost:${porta:-8080}/health"
  echo -n "Attendo che Snipe-IT risponda su ${url} "
  for _ in $(seq 1 120); do
    codice=$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "${url}" || true)
    if [[ "${codice}" == "200" ]]; then
      echo " pronto."
      return 0
    fi
    echo -n "."
    sleep 3
  done
  echo
  errore "Snipe-IT non risponde dopo 6 minuti. Controlla con: ./pilota.sh log"
}

avvia() {
  controlla_docker
  prepara_env
  compose up -d
  attendi_avvio
  local porta porta_mail
  porta=$(leggi_env APP_PORT)
  porta_mail=$(leggi_env MAILPIT_PORT)
  cat <<FINE

Snipe-IT:  http://localhost:${porta:-8080}
  Al primo accesso parte la configurazione guidata: crea l'utente amministratore.
Mailpit (email del pilota, nessuna esce dal PC): http://localhost:${porta_mail:-8025}

Passi successivi: GUIDA.md, dal passo 4.
FINE
}

importa() {
  local tipo="${1:-}" file="${2:-}" classe
  case "${tipo}" in
    utenti) classe=User ;;
    beni) classe=Asset ;;
    storico | licenze)
      # Provato su Snipe-IT v8.8.6: da riga di comando lo storico non abbina
      # gli utenti e le licenze non assegnano i posti (con più società attive).
      errore "${tipo}: importa dall'interfaccia web (menu Importa). Vedi GUIDA.md, passo 7."
      ;;
    *) errore "tipo non valido: usa utenti oppure beni" ;;
  esac
  [[ -f "${file}" ]] || errore "file non trovato: ${file}"
  local intestazione
  intestazione=$(head -n 1 "${file}")
  if [[ "${intestazione}" == *";"* && "${intestazione}" != *","* ]]; then
    errore "il file usa il punto e virgola: Snipe-IT accetta solo la virgola come separatore. Vedi GUIDA.md, passo 7."
  fi
  controlla_docker
  local nome
  nome="import-$(date +%Y%m%d-%H%M%S).csv"
  compose cp "${file}" "app:/tmp/${nome}"
  # --update: se il record esiste già (stessa etichetta o stesso username) viene
  # aggiornato; una cella vuota svuota il campo corrispondente.
  compose exec -T app php artisan snipeit:import "/tmp/${nome}" --item-type="${classe}" --update
  compose exec -T app rm -f "/tmp/${nome}"
  echo "Dettagli ed eventuali righe scartate: ./pilota.sh log-import"
}

backup() {
  controlla_docker
  echo "Creo il backup dentro Snipe-IT..."
  compose exec -T app php artisan snipeit:backup
  mkdir -p backup
  compose cp app:/var/lib/snipeit/dumps/. ./backup/
  echo "Backup copiati in $(pwd)/backup (contengono dati personali: conservali su un disco cifrato)."
}

elimina() {
  controlla_docker
  echo "ATTENZIONE: cancello container, database, file caricati e .env del pilota."
  echo "Fai prima ./pilota.sh backup se ti serve conservare qualcosa."
  read -r -p "Scrivi ELIMINA per confermare: " risposta
  [[ "${risposta}" == "ELIMINA" ]] || { echo "Annullato."; exit 0; }
  compose down -v --remove-orphans
  rm -f .env
  echo "Pilota eliminato. Ricordati di cancellare in Entra la registrazione app e il segreto creati per il pilota."
}

comando="${1:-}"
shift || true
case "${comando}" in
  avvia) avvia ;;
  stato) controlla_docker; compose ps ;;
  log) controlla_docker; compose logs -f --tail=100 app ;;
  ferma) controlla_docker; compose stop ;;
  importa) importa "$@" ;;
  log-import) controlla_docker; compose exec -T app tail -n 60 storage/logs/importer.log ;;
  backup) backup ;;
  elimina) elimina ;;
  *)
    # stampa il commento iniziale (le righe che iniziano con #, dopo la prima)
    awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"
    exit 1
    ;;
esac
