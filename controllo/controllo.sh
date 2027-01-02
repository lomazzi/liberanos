#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto

set -uo pipefail
export LC_ALL=C

readonly VERSIONE_CONTROLLO=1
readonly RAM_COMPLETA_MB=3500
readonly RAM_LEGGERA_MB=1900
readonly DISCO_COMPLETO_GB=25
readonly DISCO_LEGGERO_GB=15
readonly VELOCITA_DISCO_MINIMA_MB=40

readonly PASSI_TOTALI=13

VOCI_JSON=()
ESITO_GENERALE="completa"
FILE_AVANZAMENTO="${LIBERANOS_AVANZAMENTO:-}"
PASSO_ATTUALE=0
CHIAVE_PASSO=""
DETTAGLIO_PASSO=""
ULTIMA_RIGA_REGISTRO=""
MEMORIA_MB=0
CODICE_POSSIBILE=1
MODALITA="vuoto"
SERVER_WEB="nessuno"
PROGRAMMA_WEB=""
PANNELLO=""
CONTAINER_PRESENTI=0
STRUTTURA_NGINX=""
INDIRIZZO_PUBBLICO=""
IPV6_IN_ASCOLTO=0
DATABASE=""
ALTRI_SERVIZI=""
CONTENUTI_WEB=""

testo_json() {
  # 25/12/2026 - only short strings we build ourselves pass here, but escape anyway
  local TESTO="$1"
  TESTO="${TESTO//\\/\\\\}"
  TESTO="${TESTO//\"/\\\"}"
  TESTO="$(printf '%s' "$TESTO" | tr -d '\000-\037')"
  printf '"%s"' "$TESTO"
}

con_limite() {
  # nessun comando esterno può tenere fermo il controllo: oltre il limite viene interrotto
  local SECONDI="$1"
  shift
  if command -v timeout >/dev/null 2>&1; then
    timeout --kill-after=5 "$SECONDI" "$@"
  else
    "$@"
  fi
}

elenco_voci() {
  local INDICE VOCI=""
  for INDICE in "${!VOCI_JSON[@]}"; do
    VOCI+="${VOCI:+,}${VOCI_JSON[$INDICE]}"
  done
  printf '%s' "$VOCI"
}

scrivi_avanzamento() {
  # 25/12/2026 - a ogni passo e a ogni voce: chi guarda la pagina vede il lavoro mentre succede
  [ -n "$FILE_AVANZAMENTO" ] || return 0
  local PROVVISORIO="${FILE_AVANZAMENTO}.$$"
  if [ -n "$CHIAVE_PASSO" ] && [ "${ULTIMA_RIGA_REGISTRO:-}" != "$PASSO_ATTUALE|$CHIAVE_PASSO|$DETTAGLIO_PASSO" ]; then
    ULTIMA_RIGA_REGISTRO="$PASSO_ATTUALE|$CHIAVE_PASSO|$DETTAGLIO_PASSO"
    printf '%d|%d|%s|%s\n' "$PASSO_ATTUALE" "$PASSI_TOTALI" "$CHIAVE_PASSO" "$DETTAGLIO_PASSO" >> "${FILE_AVANZAMENTO%.json}.log" 2>/dev/null
  fi
  printf '{"versione":1,"stato":"in_corso","passo":%d,"totale":%d,"chiave":%s,"dettaglio":%s,"quando":%d,"voci":[%s]}\n' \
    "$PASSO_ATTUALE" "$PASSI_TOTALI" "$(testo_json "$CHIAVE_PASSO")" "$(testo_json "$DETTAGLIO_PASSO")" \
    "$(date +%s)" "$(elenco_voci)" > "$PROVVISORIO" 2>/dev/null && mv -f -- "$PROVVISORIO" "$FILE_AVANZAMENTO" 2>/dev/null
  return 0
}

passo() {
  PASSO_ATTUALE="$1"
  CHIAVE_PASSO="$2"
  DETTAGLIO_PASSO=""
  scrivi_avanzamento
  simula_guasto
}

simula_guasto() {
  # solo per provare le segnalazioni: LIBERANOS_PROVA_GUASTO=fermo:9 oppure errore:6 (passo indicato)
  local GUASTO="${LIBERANOS_PROVA_GUASTO:-}"
  [ -n "$GUASTO" ] && [ "${GUASTO#*:}" = "$PASSO_ATTUALE" ] || return 0
  case "${GUASTO%%:*}" in
    fermo) sleep 86400 ;;
    errore) echo "guasto simulato al passo $PASSO_ATTUALE" >&2; exit 3 ;;
  esac
}

registra_voce() {
  # una voce del rapporto: identificativo, stato (ok|adatta|blocco), chiave di traduzione, parametri chiave=valore
  local IDENTIFICATIVO="$1" STATO="$2" CHIAVE="$3"
  shift 3
  local PARAMETRI="" COPPIA NOME VALORE
  for COPPIA in "$@"; do
    NOME="${COPPIA%%=*}"
    VALORE="${COPPIA#*=}"
    PARAMETRI+="${PARAMETRI:+,}$(testo_json "$NOME"):$(testo_json "$VALORE")"
  done
  VOCI_JSON+=("{\"id\":$(testo_json "$IDENTIFICATIVO"),\"stato\":$(testo_json "$STATO"),\"chiave\":$(testo_json "$CHIAVE"),\"parametri\":{$PARAMETRI}}")
  if [ "$STATO" = "blocco" ]; then
    ESITO_GENERALE="blocco"
  fi
  scrivi_avanzamento
}

rileva_uso() {
  # 25/12/2026 - prima di tutto si capisce se il server è vuoto o già al lavoro: memoria e disco si misurano di conseguenza
  local PERCORSO RIGHE PROGRAMMI
  for PERCORSO in /usr/local/cpanel /usr/local/psa /home/clp /usr/local/hestia /usr/local/vesta /usr/local/directadmin /www/server/panel /usr/local/CyberCP /usr/local/ispconfig /opt/webdock /usr/local/lsws; do
    if [ -e "$PERCORSO" ]; then
      PANNELLO="$PERCORSO"
      break
    fi
  done
  if command -v ss >/dev/null 2>&1; then
    RIGHE="$(con_limite 10 ss -Htlnp 2>/dev/null | awk '$4 ~ /[:.](80|443)$/' | togli_pagina_rapporto)"
    if [ -n "$RIGHE" ]; then
      PROGRAMMI="$(printf '%s\n' "$RIGHE" | grep -o 'users:(("[^"]*"' | sed 's/users:(("//; s/"$//' | sort -u | tr '\n' ' ' | sed 's/ $//')"
      PROGRAMMA_WEB="${PROGRAMMI:-sconosciuto}"
      if [ "$PROGRAMMA_WEB" = "nginx" ]; then
        SERVER_WEB="nginx"
      else
        SERVER_WEB="altro"
      fi
      grep -q '\[::\]:80\b' <<< "$RIGHE" && IPV6_IN_ASCOLTO=1
    fi
  fi
  if command -v docker >/dev/null 2>&1 && [ -n "$(con_limite 15 docker ps -aq 2>/dev/null | head -1)" ]; then
    CONTAINER_PRESENTI=1
  fi
  rileva_altro
  if [ "$SERVER_WEB" != "nessuno" ] || [ "$CONTAINER_PRESENTI" -eq 1 ] || [ -n "$PANNELLO" ] \
    || [ -n "$DATABASE" ] || [ -n "$ALTRI_SERVIZI" ] || [ -n "$CONTENUTI_WEB" ]; then
    MODALITA="in_uso"
  fi
  if [ "$SERVER_WEB" = "nginx" ]; then
    rileva_struttura_nginx
  fi
}

rileva_altro() {
  # 01/01/2027 - database, servizi in ascolto verso l'esterno e pagine in /var/www: un server appena creato ha solo ssh
  local BINARIO PERCORSO
  for BINARIO in mysqld mariadbd mongod redis-server; do
    command -v "$BINARIO" >/dev/null 2>&1 && DATABASE="${DATABASE:+$DATABASE }$BINARIO"
  done
  for PERCORSO in /var/lib/mysql /var/lib/postgresql /var/lib/mongodb; do
    [ -d "$PERCORSO" ] && [ -n "$(ls -A "$PERCORSO" 2>/dev/null)" ] && DATABASE="${DATABASE:+$DATABASE }$PERCORSO"
  done
  if command -v ss >/dev/null 2>&1; then
    ALTRI_SERVIZI="$(con_limite 10 ss -Htlnp 2>/dev/null | togli_pagina_rapporto | awk '
      {
        locale = $4
        if (locale ~ /^(127\.|\[::1\]|\[::ffff:127\.)/ || locale ~ /%lo:/) next
        porta = locale; sub(/.*:/, "", porta)
        if (porta == "22" || porta == "80" || porta == "443") next
        programma = "?"
        if (match($0, /users:\(\("[^"]*"/)) programma = substr($0, RSTART + 9, RLENGTH - 10)
        if (programma == "sshd") next
        print programma ":" porta
      }' | sort -u | tr '\n' ' ' | sed 's/ $//')"
  fi
  if [ -d /var/www ] && [ -n "$(find /var/www -mindepth 1 -type f ! -name index.nginx-debian.html ! -path /var/www/html/index.html 2>/dev/null | head -1)" ]; then
    CONTENUTI_WEB="/var/www"
  fi
}

togli_pagina_rapporto() {
  # la pagina del rapporto di Liberanos ascolta sulla 80 mentre il controllo gira: non è "un altro programma"
  local RIGA PID COMANDO
  while IFS= read -r RIGA; do
    PID="$(grep -o 'pid=[0-9]*' <<< "$RIGA" | head -1 | cut -d= -f2)"
    COMANDO=""
    [ -n "$PID" ] && COMANDO="$(tr '\0' ' ' < "/proc/$PID/cmdline" 2>/dev/null)"
    case "$COMANDO" in
      *servizio/servizio.py*--radice\ /run/liberanos/web*) continue ;;
    esac
    printf '%s\n' "$RIGA"
  done
}

rileva_struttura_nginx() {
  # dove mettere il nostro unico file: sites-enabled se nginx.conf lo include, altrimenti conf.d, altrimenti niente
  local CONFIGURAZIONE
  CONFIGURAZIONE="$(con_limite 15 nginx -T 2>/dev/null)"
  if grep -Eq '^[[:space:]]*include[[:space:]]+/etc/nginx/sites-enabled/\*' <<< "$CONFIGURAZIONE"; then
    STRUTTURA_NGINX="sites"
  elif grep -Eq '^[[:space:]]*include[[:space:]]+/etc/nginx/conf\.d/\*\.conf' <<< "$CONFIGURAZIONE"; then
    STRUTTURA_NGINX="confd"
  else
    STRUTTURA_NGINX="ignota"
  fi
}

controlla_utente() {
  if [ "$(id -u)" -eq 0 ]; then
    registra_voce utente ok controllo.utente.ok
  else
    registra_voce utente blocco controllo.utente.blocco
  fi
}

controlla_sistema() {
  # Ubuntu LTS 24.04/26.04 oppure Debian 12/13: il resto non lo proviamo, quindi non lo promettiamo
  local IDENTITA="" VERSIONE="" NOME=""
  if [ -r /etc/os-release ]; then
    IDENTITA="$(. /etc/os-release && printf '%s' "${ID:-}")"
    VERSIONE="$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")"
    NOME="$(. /etc/os-release && printf '%s' "${PRETTY_NAME:-$IDENTITA $VERSIONE}")"
  fi
  case "$IDENTITA:$VERSIONE" in
    ubuntu:24.04|ubuntu:26.04|debian:12|debian:13)
      registra_voce sistema ok controllo.sistema.ok "nome=$NOME" ;;
    *)
      registra_voce sistema blocco controllo.sistema.blocco "nome=${NOME:-sconosciuto}" ;;
  esac
}

controlla_virtualizzazione() {
  # OpenVZ e LXC: kernel condiviso, Docker zoppica o non parte - on s'arrête là
  local TIPO="sconosciuto"
  if command -v systemd-detect-virt >/dev/null 2>&1; then
    TIPO="$(con_limite 10 systemd-detect-virt 2>/dev/null || true)"
    [ -n "$TIPO" ] || TIPO="none"
  elif [ -e /proc/user_beancounters ]; then
    TIPO="openvz"
  fi
  case "$TIPO" in
    openvz|lxc|lxc-libvirt|systemd-nspawn|docker|podman|rkt|wsl|proot|pouch)
      registra_voce virtualizzazione blocco controllo.virtualizzazione.blocco "tipo=$TIPO" ;;
    *)
      registra_voce virtualizzazione ok controllo.virtualizzazione.ok "tipo=$TIPO" ;;
  esac
}

controlla_processore() {
  # MongoDB 8 vuole AVX su x86 e ARMv8.2 su ARM; il Code Interpreter esiste solo per x86
  local ARCHITETTURA NUCLEI
  ARCHITETTURA="$(uname -m)"
  NUCLEI="$(nproc 2>/dev/null || echo 1)"
  case "$ARCHITETTURA" in
    x86_64)
      if grep -qw avx /proc/cpuinfo 2>/dev/null; then
        registra_voce processore ok controllo.processore.ok_x86 "nuclei=$NUCLEI"
      else
        registra_voce processore blocco controllo.processore.senza_avx
      fi ;;
    aarch64)
      CODICE_POSSIBILE=0
      if grep -qw atomics /proc/cpuinfo 2>/dev/null && grep -qw dcpop /proc/cpuinfo 2>/dev/null; then
        registra_voce processore adatta controllo.processore.arm "nuclei=$NUCLEI"
      else
        registra_voce processore blocco controllo.processore.arm_vecchio
      fi ;;
    *)
      registra_voce processore blocco controllo.processore.architettura "architettura=$ARCHITETTURA" ;;
  esac
  if [ "$NUCLEI" -lt 2 ]; then
    registra_voce nuclei adatta controllo.nuclei.pochi "nuclei=$NUCLEI"
  fi
}

controlla_memoria() {
  local KILOBYTE
  KILOBYTE="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null)"
  MEMORIA_MB=$(( ${KILOBYTE:-0} / 1024 ))
  if [ "$MEMORIA_MB" -ge "$RAM_COMPLETA_MB" ]; then
    registra_voce memoria ok controllo.memoria.ok "mb=$MEMORIA_MB"
  elif [ "$MEMORIA_MB" -ge "$RAM_LEGGERA_MB" ]; then
    CODICE_POSSIBILE=0
    registra_voce memoria adatta controllo.memoria.leggera "mb=$MEMORIA_MB"
  else
    registra_voce memoria blocco controllo.memoria.blocco "mb=$MEMORIA_MB"
  fi
}

controlla_disco() {
  local LIBERI MINIMO="$DISCO_COMPLETO_GB"
  LIBERI="$(df --output=avail -BG / 2>/dev/null | tail -1 | tr -dc '0-9')"
  LIBERI="${LIBERI:-0}"
  [ "$CODICE_POSSIBILE" -eq 1 ] || MINIMO="$DISCO_LEGGERO_GB"
  if [ "$LIBERI" -ge "$MINIMO" ]; then
    registra_voce disco ok controllo.disco.ok "gb=$LIBERI"
  else
    registra_voce disco blocco controllo.disco.blocco "gb=$LIBERI" "minimo=$MINIMO"
  fi
}

controlla_server_vergine() {
  # Liberanos si installa solo su un server appena creato: qualsiasi cosa già al lavoro ferma la procedura qui
  local TROVATI=""
  [ -n "$PANNELLO" ] && TROVATI="$PANNELLO"
  [ "$SERVER_WEB" != "nessuno" ] && TROVATI="${TROVATI:+$TROVATI, }${PROGRAMMA_WEB:-server web}"
  [ "$CONTAINER_PRESENTI" -eq 1 ] && TROVATI="${TROVATI:+$TROVATI, }container Docker"
  command -v docker >/dev/null 2>&1 && [ "$CONTAINER_PRESENTI" -eq 0 ] && TROVATI="${TROVATI:+$TROVATI, }Docker"
  [ -n "$DATABASE" ] && TROVATI="${TROVATI:+$TROVATI, }${DATABASE// /, }"
  [ -n "$ALTRI_SERVIZI" ] && TROVATI="${TROVATI:+$TROVATI, }${ALTRI_SERVIZI// /, }"
  [ -n "$CONTENUTI_WEB" ] && TROVATI="${TROVATI:+$TROVATI, }$CONTENUTI_WEB"
  if [ -n "$TROVATI" ]; then
    registra_voce vergine blocco controllo.vergine.non_vuoto "trovati=$TROVATI"
  else
    registra_voce vergine ok controllo.vergine.ok
  fi
}

controlla_kernel() {
  # cgroup v2 e namespace utente servono a Docker e alla sandbox
  local VERSIONE_KERNEL MANCANTI=""
  VERSIONE_KERNEL="$(uname -r)"
  [ -f /sys/fs/cgroup/cgroup.controllers ] || MANCANTI+="cgroup-v2 "
  [ "$(cat /proc/sys/user/max_user_namespaces 2>/dev/null || echo 0)" -gt 0 ] || MANCANTI+="user-namespaces "
  grep -qw overlay /proc/filesystems 2>/dev/null || con_limite 10 modinfo overlay >/dev/null 2>&1 || MANCANTI+="overlayfs "
  MANCANTI="${MANCANTI% }"
  if [ -z "$MANCANTI" ]; then
    registra_voce kernel ok controllo.kernel.ok "versione=$VERSIONE_KERNEL"
  else
    registra_voce kernel blocco controllo.kernel.blocco "mancanti=$MANCANTI"
  fi
}

risponde() {
  # qualsiasi codice HTTP va bene: conta che il servizio sia raggiungibile, non che ci dia ragione
  local INDIRIZZO="$1" CODICE
  if command -v curl >/dev/null 2>&1; then
    CODICE="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 6 --max-time 10 "$INDIRIZZO" 2>/dev/null || true)"
  else
    CODICE="$(con_limite 15 python3 - "$INDIRIZZO" <<'FINE' 2>/dev/null || true
import sys, urllib.request, urllib.error
try:
    print(urllib.request.urlopen(sys.argv[1], timeout=10).status)
except urllib.error.HTTPError as errore:
    print(errore.code)
except Exception:
    print("000")
FINE
)"
  fi
  [ -n "$CODICE" ] && [ "$CODICE" != "000" ]
}

controlla_connessioni() {
  local SERVIZIO NOME INDIRIZZO MUTI=""
  for SERVIZIO in \
    "GitHub|https://github.com" \
    "ghcr.io|https://ghcr.io/v2/" \
    "registry.librechat.ai|https://registry.librechat.ai/v2/" \
    "Docker Hub|https://registry-1.docker.io/v2/" \
    "cgr.dev|https://cgr.dev/v2/" \
    "OpenRouter|https://openrouter.ai/api/v1/models" \
    "Let's Encrypt|https://acme-v02.api.letsencrypt.org/directory"; do
    NOME="${SERVIZIO%%|*}"
    INDIRIZZO="${SERVIZIO#*|}"
    DETTAGLIO_PASSO="$NOME"
    scrivi_avanzamento
    risponde "$INDIRIZZO" || MUTI+="${MUTI:+, }$NOME"
  done
  if [ -z "$MUTI" ]; then
    registra_voce connessioni ok controllo.connessioni.ok
  else
    registra_voce connessioni blocco controllo.connessioni.blocco "servizi=$MUTI"
  fi
}

indirizzo_privato() {
  case "$1" in
    10.*|192.168.*|127.*|169.254.*) return 0 ;;
    172.1[6-9].*|172.2[0-9].*|172.3[0-1].*) return 0 ;;
    100.6[4-9].*|100.[7-9][0-9].*|100.1[01][0-9].*|100.12[0-7].*) return 0 ;;
  esac
  return 1
}

controlla_indirizzo() {
  # serve un IPv4 pubblico: il certificato Let's Encrypt sull'indirizzo e la pagina della procedura passano da li
  local INDIRIZZO
  INDIRIZZO="$(con_limite 10 ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}')"
  INDIRIZZO_PUBBLICO="$INDIRIZZO"
  if [ -z "$INDIRIZZO" ]; then
    registra_voce indirizzo blocco controllo.indirizzo.assente
  elif indirizzo_privato "$INDIRIZZO"; then
    registra_voce indirizzo adatta controllo.indirizzo.privato "indirizzo=$INDIRIZZO"
  else
    registra_voce indirizzo ok controllo.indirizzo.ok "indirizzo=$INDIRIZZO"
  fi
}

controlla_ora() {
  local SINCRONIZZATA
  SINCRONIZZATA="$(con_limite 10 timedatectl show -p NTPSynchronized --value 2>/dev/null || echo no)"
  if [ "$SINCRONIZZATA" = "yes" ]; then
    registra_voce ora ok controllo.ora.ok
  else
    registra_voce ora adatta controllo.ora.adatta
  fi
}

controlla_swap() {
  local SWAP_MB
  SWAP_MB="$(awk '/^SwapTotal:/ {print int($2 / 1024)}' /proc/meminfo 2>/dev/null)"
  if [ "${SWAP_MB:-0}" -ge 1024 ]; then
    registra_voce swap ok controllo.swap.ok "mb=$SWAP_MB"
  else
    registra_voce swap adatta controllo.swap.adatta
  fi
}

controlla_velocita() {
  # 128 MB scritti e cancellati subito: niente resta sul disco - quick and dirty, ma basta per capire
  local FILE_PROVA RISULTATO MB_SECONDO
  if ! FILE_PROVA="$(mktemp /var/tmp/liberanos-prova.XXXXXX 2>/dev/null)"; then
    registra_voce velocita adatta controllo.velocita.non_misurata
    return 0
  fi
  RISULTATO="$(con_limite 90 dd if=/dev/zero of="$FILE_PROVA" bs=1M count=128 oflag=direct 2>&1 | tail -1)"
  rm -f "$FILE_PROVA"
  MB_SECONDO="$(printf '%s' "$RISULTATO" | awk '{for (i = 1; i <= NF; i++) if ($i ~ /^[GM]B\/s$/) {v = $(i - 1); if ($i == "GB/s") v *= 1000; printf "%d", v}}')"
  if [ -z "$MB_SECONDO" ]; then
    registra_voce velocita adatta controllo.velocita.non_misurata
    return 0
  fi
  if [ "$MB_SECONDO" -ge "$VELOCITA_DISCO_MINIMA_MB" ]; then
    registra_voce velocita ok controllo.velocita.ok "mb_secondo=$MB_SECONDO"
  else
    registra_voce velocita adatta controllo.velocita.lenta "mb_secondo=$MB_SECONDO"
  fi
}

stampa_json() {
  local ESITO="$ESITO_GENERALE"
  if [ "$ESITO" != "blocco" ] && [ "$CODICE_POSSIBILE" -eq 0 ]; then
    ESITO="leggera"
  fi
  printf '{"versione":%d,"esito":%s,"modalita":%s,"codice":%s,"memoria_mb":%d,"quando":%d,"dettagli":{"server_web":%s,"programma_web":%s,"struttura_nginx":%s,"container_presenti":%s,"indirizzo":%s,"ipv6_80":%s},"voci":[%s]}\n' \
    "$VERSIONE_CONTROLLO" "$(testo_json "$ESITO")" "$(testo_json "$MODALITA")" "$([ "$CODICE_POSSIBILE" -eq 1 ] && echo true || echo false)" \
    "$MEMORIA_MB" "$(date +%s)" "$(testo_json "$SERVER_WEB")" "$(testo_json "$PROGRAMMA_WEB")" "$(testo_json "$STRUTTURA_NGINX")" \
    "$([ "$CONTAINER_PRESENTI" -eq 1 ] && echo true || echo false)" "$(testo_json "$INDIRIZZO_PUBBLICO")" \
    "$([ "$IPV6_IN_ASCOLTO" -eq 1 ] && echo true || echo false)" "$(elenco_voci)"
}

principale() {
  # l'ordine conta: processore e memoria decidono se il disco va misurato con la soglia piena o leggera
  rileva_uso
  passo 1 avanzamento.utente; controlla_utente
  passo 2 avanzamento.sistema; controlla_sistema
  passo 3 avanzamento.virtualizzazione; controlla_virtualizzazione
  passo 4 avanzamento.processore; controlla_processore
  passo 5 avanzamento.memoria; controlla_memoria
  passo 6 avanzamento.disco; controlla_disco
  passo 7 avanzamento.vergine; controlla_server_vergine
  passo 8 avanzamento.kernel; controlla_kernel
  passo 9 avanzamento.connessioni; controlla_connessioni
  passo 10 avanzamento.indirizzo; controlla_indirizzo
  passo 11 avanzamento.ora; controlla_ora
  passo 12 avanzamento.swap; controlla_swap
  passo 13 avanzamento.velocita; controlla_velocita
  stampa_json
}

principale "$@"
