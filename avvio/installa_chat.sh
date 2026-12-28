#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Installa la chat con i dati della procedura guidata. Lo avvia systemd (liberanos-esegui) quando
# la pagina lascia la richiesta; senza systemd si lancia a mano come root.
# Ogni passo si può ripetere: dopo un errore, "Riprova" riparte dall'inizio senza rifare ciò che c'è già.
#
# uso (come root): bash /opt/liberanos/attuale/avvio/installa_chat.sh

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSIONE_LIBERANOS="$(tr -dc '0-9.' < "$RADICE_PACCHETTO/VERSIONE")"

# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"
# shellcheck source=avvio/certificato.sh
source "$RADICE_PACCHETTO/avvio/certificato.sh"
# shellcheck source=avvio/nginx.sh
source "$RADICE_PACCHETTO/avvio/nginx.sh"
# shellcheck source=avvio/servizio.sh
source "$RADICE_PACCHETTO/avvio/servizio.sh"

readonly CARTELLA_CHAT="$CARTELLA_PROGRAMMA/chat"
readonly COPIA_PROCEDURA="$CARTELLA_CONFIG/procedura"
readonly FILE_CHAT="$CARTELLA_CONFIG/chat.conf"
STATO_INSTALLAZIONE="$CARTELLA_DATI/stato/installazione.json"
readonly FILE_POTENZIAMENTI="$CARTELLA_CONFIG/potenziamenti.json"
readonly UTENTE_GUARDRAIL="liberanos-guardrail"
REGISTRO_INSTALLAZIONE="${LIBERANOS_REGISTRO:-$CARTELLA_REGISTRI/installazione.log}"
readonly CARTELLA_CODICE="$CARTELLA_CHAT/codice"
readonly REGISTRO_CODICE="ghcr.io/librechat-ai"
readonly ETICHETTE_CODICE=(
    "sha-071f065efa986ff4752dea349bd7d9b45d412ca3"
    "sha-fb8005533a764ac515666fd147b83ce04b103107"
    "sha-2aa5b939fadb842f8c7008e9a6f875fe8e06b831"
)
readonly IMMAGINI_CODICE=(code-interpreter-api code-interpreter-worker code-interpreter-egress-gateway code-interpreter-tool-call-server code-interpreter-file-server code-interpreter-sandbox-runner-direct code-interpreter-sandbox-runner)
readonly SERVIZI_CODICE=(codice-redis codice-s3 codice-chiamate codice-file codice-egress codice-sandbox codice-worker codice-api)
readonly SPAZIO_MINIMO_RUNTIME_GB=15
readonly PASSI=(dati sistema docker nginx dominio configurazione immagini avvio amministratore permessi codice verifica)

PROGRAMMA_SALVATO=1
SERVIZIO_ESCE_SE_FALLISCE=0
ERRORE_CHIAVE=""
ERRORE_PARAMETRI=()
MODALITA=""
INDIRIZZO=""
DOMINIO_FISSO=""
DOMINIO_RICHIESTO=""
ESITO_CONTROLLO=""
CODICE_POSSIBILE="no"
STRUTTURA=""
IPV6="no"
PORTA_CHAT=""
PORTA_SERVIZIO=""
ORIGINE=""
NOME_CHAT=""
NOME_CHAT_NGINX=""
ICONA_CHAT="svg"
DOMINIO_ATTIVO=""
CERTIFICATO_FILE=""
CHIAVE_FILE=""
CODICE_ATTIVO="no"
CHIAVE_ANTEPRIMA=""

annota() {
    printf '%s %s\n' "$(date '+%d/%m/%Y %H:%M:%S')" "$*" >> "$REGISTRO_INSTALLAZIONE" 2>/dev/null
    return 0
}

stato() {
    aiuto_python installazione "$STATO_INSTALLAZIONE" "$@" || annota "stato non scritto: $*"
}

fallisce() {
    # $1 = chiave di traduzione dell'errore, poi parametri nome=valore
    ERRORE_CHIAVE="$1"
    shift
    ERRORE_PARAMETRI=("$@")
    annota "errore: $ERRORE_CHIAVE $*"
    return 1
}

esegui_passo() {
    local PASSO="$1"
    stato passo "$PASSO" in_corso
    annota "passo $PASSO"
    ERRORE_CHIAVE=""
    ERRORE_PARAMETRI=()
    "passo_$PASSO"
    local ESITO=$?
    case "$ESITO" in
        0) stato passo "$PASSO" fatto ;;
        3) stato passo "$PASSO" saltato ;;
        *)
            stato passo "$PASSO" errore
            stato errore "$PASSO" "${ERRORE_CHIAVE:-installa.errore.generico}" "${ERRORE_PARAMETRI[@]}" "registro=$REGISTRO_INSTALLAZIONE"
            annota "installazione interrotta al passo $PASSO"
            exit 1 ;;
    esac
}

dettaglio() {
    # $1 = passo, $2 = chiave, poi parametri: aggiorna la riga del passo mentre lavora
    local PASSO="$1"
    shift
    stato passo "$PASSO" in_corso "$@"
}

sotto() {
    # $1 = passo, $2 = sotto-operazione, $3 = stato, $4 = chiave, poi parametri (percento=, nota= hanno un senso loro)
    stato sotto "$@"
}

scarica_immagine() {
    # docker pull di una sola immagine; l'avanzamento è la quota di strati già scaricati ed estratti
    local PASSO="$1" ID="$2" IMMAGINE="$3" NOME="$4" REGISTRO PID FATTI TOTALE PERCENTO ULTIMO TENTATIVO
    for TENTATIVO in 1 2; do
        REGISTRO="$(mktemp)"
        ULTIMO=""
        sotto "$PASSO" "$ID" in_corso installa.sotto.nome "nome=$NOME" percento=0
        timeout 1800 docker pull "$IMMAGINE" > "$REGISTRO" 2>&1 8>&- &
        PID=$!
        while kill -0 "$PID" 2>/dev/null; do
            sleep 2
            read -r FATTI TOTALE <<< "$(aiuto_python strati "$REGISTRO")"
            if [ "${TOTALE:-0}" -gt 0 ]; then
                PERCENTO=$((FATTI * 100 / TOTALE))
                if [ "$FATTI/$TOTALE" != "$ULTIMO" ]; then
                    ULTIMO="$FATTI/$TOTALE"
                    sotto "$PASSO" "$ID" in_corso installa.sotto.nome "nome=$NOME" "percento=$PERCENTO" \
                        nota=installa.sotto.strati "fatti=$FATTI" "totale=$TOTALE"
                fi
            fi
        done
        if wait "$PID"; then
            cat "$REGISTRO" >> "$REGISTRO_INSTALLAZIONE"
            rm -f -- "$REGISTRO"
            sotto "$PASSO" "$ID" fatto installa.sotto.nome "nome=$NOME"
            return 0
        fi
        cat "$REGISTRO" >> "$REGISTRO_INSTALLAZIONE"
        rm -f -- "$REGISTRO"
        annota "download di $IMMAGINE non riuscito (tentativo $TENTATIVO)"
        sotto "$PASSO" "$ID" in_corso installa.sotto.nome "nome=$NOME" nota=installa.sotto.riprovo
        sleep 10
    done
    sotto "$PASSO" "$ID" errore installa.sotto.nome "nome=$NOME"
    return 1
}

nome_immagine() {
    # registry.librechat.ai/librechat-ai/librechat:v0.8.9 -> librechat v0.8.9; le etichette sha-... si accorciano
    local BASE="${1##*/}" ETICHETTA
    ETICHETTA="${BASE#*:}"
    [[ "$ETICHETTA" == sha-* ]] && ETICHETTA="${ETICHETTA:0:11}"
    printf '%s %s' "${BASE%%:*}" "$ETICHETTA"
}

copia_con_avanzamento() {
    # cp -a in sottofondo; l'avanzamento è lo spazio già copiato rispetto a quello della sorgente
    local PASSO="$1" ID="$2" SORGENTE="$3" DESTINAZIONE="$4" NOME="$5" TOTALE COPIATO PID PERCENTO ULTIMO=""
    TOTALE="$(du -sk "$SORGENTE" 2>/dev/null | cut -f1)"
    sotto "$PASSO" "$ID" in_corso installa.sotto.copia "nome=$NOME" percento=0
    cp -a "$SORGENTE" "$DESTINAZIONE" 8>&- &
    PID=$!
    while kill -0 "$PID" 2>/dev/null; do
        sleep 2
        COPIATO="$(du -sk "$DESTINAZIONE/$(basename "$SORGENTE")" 2>/dev/null | cut -f1)"
        if [ "${TOTALE:-0}" -gt 0 ] && [ -n "$COPIATO" ]; then
            PERCENTO=$((COPIATO * 100 / TOTALE))
            [ "$PERCENTO" -gt 99 ] && PERCENTO=99
            if [ "$PERCENTO" != "$ULTIMO" ]; then
                ULTIMO="$PERCENTO"
                sotto "$PASSO" "$ID" in_corso installa.sotto.copia "nome=$NOME" "percento=$PERCENTO" \
                    nota=installa.sotto.megabyte "fatti=$((COPIATO / 1024))" "totale=$((TOTALE / 1024))"
            fi
        fi
    done
    if wait "$PID"; then
        sotto "$PASSO" "$ID" fatto installa.sotto.copia "nome=$NOME" nota=installa.sotto.megabyte "fatti=$((TOTALE / 1024))" "totale=$((TOTALE / 1024))"
        return 0
    fi
    sotto "$PASSO" "$ID" errore installa.sotto.copia "nome=$NOME"
    return 1
}

attendi_container() {
    # $1 = passo, $2 = secondi massimi, poi coppie contenitore:nome; ognuno ha la sua riga con stato e secondi
    local PASSO="$1" LIMITE="$2" ATTESA=0 VOCE CONTENITORE NOME STATO_C TUTTI_SANI
    shift 2
    for VOCE in "$@"; do
        sotto "$PASSO" "${VOCE%%:*}" attesa installa.sotto.nome "nome=${VOCE#*:}"
    done
    while [ "$ATTESA" -le "$LIMITE" ]; do
        TUTTI_SANI=1
        for VOCE in "$@"; do
            CONTENITORE="${VOCE%%:*}"
            NOME="${VOCE#*:}"
            STATO_C="$(stato_container "$CONTENITORE")"
            if [ "$STATO_C" = "healthy" ] || [ "$STATO_C" = "running" ]; then
                sotto "$PASSO" "$CONTENITORE" fatto installa.sotto.nome "nome=$NOME" nota=installa.sotto.stato "stato=$STATO_C"
            else
                TUTTI_SANI=0
                sotto "$PASSO" "$CONTENITORE" in_corso installa.sotto.nome "nome=$NOME" nota=installa.sotto.stato_secondi \
                    "stato=$STATO_C" "secondi=$ATTESA"
            fi
        done
        [ "$TUTTI_SANI" -eq 1 ] && return 0
        sleep 5
        ATTESA=$((ATTESA + 5))
    done
    for VOCE in "$@"; do
        STATO_C="$(stato_container "${VOCE%%:*}")"
        [ "$STATO_C" = "healthy" ] || [ "$STATO_C" = "running" ] || sotto "$PASSO" "${VOCE%%:*}" errore installa.sotto.nome "nome=${VOCE#*:}" nota=installa.sotto.stato "stato=$STATO_C"
    done
    return 1
}

salva_chat_conf() {
    umask 077
    cat > "$FILE_CHAT" <<CONF
# Liberanos - impostazioni della chat installata (lette dal Cruscotto e dagli aggiornamenti)
PORTA_CHAT=$PORTA_CHAT
PORTA_SERVIZIO=$PORTA_SERVIZIO
ORIGINE=$ORIGINE
DOMINIO_ATTIVO=$DOMINIO_ATTIVO
CODICE=${CODICE_ATTIVO:-no}
VERSIONE=$VERSIONE_LIBERANOS
CONF
    umask 022
}

leggi_chat_conf() {
    local NOME VALORE
    [ -f "$FILE_CHAT" ] || return 0
    while IFS='=' read -r NOME VALORE; do
        case "$NOME" in
            PORTA_CHAT|PORTA_SERVIZIO) [[ "$VALORE" =~ ^[0-9]{2,5}$ ]] && printf -v "$NOME" '%s' "$VALORE" ;;
            DOMINIO_ATTIVO) aiuto_python dominio_valido "$VALORE" 2>/dev/null && DOMINIO_ATTIVO="$VALORE" ;;
        esac
    done < "$FILE_CHAT"
}

valore_ambiente() {
    aiuto_python campo "$CARTELLA_DATI/stato/ambiente.json" "$1"
}

valore_procedura() {
    aiuto_python campo "$COPIA_PROCEDURA/procedura.json" "$1"
}

in_compose() {
    (cd "$CARTELLA_CHAT" && docker compose "$@")
}

stato_container() {
    docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$1" 2>/dev/null || echo assente
}

valore_env() {
    grep -m1 "^$1=" "$CARTELLA_CHAT/.env" 2>/dev/null | cut -d= -f2-
}

imposta_variabile() {
    # un valore nel .env della chat: sostituito se c'è, aggiunto se manca; il file resta 600
    local NOME="$1" VALORE="$2" PROVVISORIO
    PROVVISORIO="$(mktemp "$CARTELLA_CHAT/.env.XXXXXX")"
    grep -v "^$NOME=" "$CARTELLA_CHAT/.env" > "$PROVVISORIO" 2>/dev/null || true
    printf '%s=%s\n' "$NOME" "$VALORE" >> "$PROVVISORIO"
    chmod 600 "$PROVVISORIO"
    mv -f -- "$PROVVISORIO" "$CARTELLA_CHAT/.env"
}

mongo_esegui() {
    # $1 = script mongosh, poi eventuali NOME=valore da passare come variabili d'ambiente.
    # La password di MongoDB non passa mai tra gli argomenti: lo script si autentica con le variabili che il container ha già.
    local SCRIPT="$1" AMBIENTE=() VOCE
    shift
    for VOCE in "$@"; do
        AMBIENTE+=(-e "$VOCE")
    done
    docker exec "${AMBIENTE[@]}" liberanos-mongo mongosh --quiet --norc "mongodb://127.0.0.1:27017/admin" \
        --eval "db.getSiblingDB('admin').auth(process.env.MONGO_INITDB_ROOT_USERNAME, process.env.MONGO_INITDB_ROOT_PASSWORD); $SCRIPT" \
        2>> "$REGISTRO_INSTALLAZIONE" | tail -1
}

# ------------------------------------------------------------------ 1. dati

passo_dati() {
    # copia in una cartella di root, controllo di forma, poi i dati dell'ambiente scritti da avvia.sh
    if ! aiuto_python prendi_procedura "$(cartella_dati_procedura)" "$COPIA_PROCEDURA" 2>> "$REGISTRO_INSTALLAZIONE"; then
        fallisce installa.errore.dati_illeggibili
        return 1
    fi
    local PROBLEMI
    if ! PROBLEMI="$(python3 -I "$RADICE_PACCHETTO/servizio/procedura.py" controlla "$COPIA_PROCEDURA" 2>&1)"; then
        fallisce installa.errore.dati_non_validi "elenco=$(printf '%s' "$PROBLEMI" | tr '\n' ',' | sed 's/,$//')"
        return 1
    fi
    MODALITA="$(valore_ambiente modalita)"
    INDIRIZZO="$(valore_ambiente indirizzo)"
    DOMINIO_FISSO="$(valore_ambiente dominio)"
    ESITO_CONTROLLO="$(valore_ambiente esito)"
    CODICE_POSSIBILE="$(valore_ambiente codice)"
    STRUTTURA="$(valore_ambiente struttura_nginx)"
    [ "$(valore_ambiente ipv6_80)" = "si" ] && IPV6="si"
    DOMINIO_RICHIESTO="$(valore_procedura dominio.nome)"
    NOME_CHAT="$(valore_procedura aspetto.nome)"
    # nel file di nginx il nome va tra apici e non deve contenere nulla che nginx interpreti
    NOME_CHAT_NGINX="$(printf '%s' "$NOME_CHAT" | tr -d "\"'\\\\\$;{}" | sed 's/&/\&amp;/g')"
    if [ -z "$INDIRIZZO" ] || [ -z "$MODALITA" ]; then
        fallisce installa.errore.ambiente
        return 1
    fi
    leggi_chat_conf
    return 0
}

# ------------------------------------------------------------------ 2. sistema (solo server vuoti)

passo_sistema() {
    [ "$MODALITA" = "vuoto" ] || return 3
    sotto sistema swap in_corso installa.sotto.swap
    sotto sistema fail2ban attesa installa.sotto.nome nome=fail2ban
    if [ -z "$(swapon --show --noheadings 2>/dev/null)" ]; then
        local LIBERO
        LIBERO="$(df --output=avail -BG / | tail -1 | tr -dc '0-9')"
        if [ "${LIBERO:-0}" -ge 12 ] && [ ! -e /swapfile-liberanos ]; then
            dettaglio sistema installa.dettaglio.swap "gb=4"
            if fallocate -l 4G /swapfile-liberanos 2>/dev/null || dd if=/dev/zero of=/swapfile-liberanos bs=1M count=4096 status=none; then
                chmod 600 /swapfile-liberanos
                mkswap /swapfile-liberanos >> "$REGISTRO_INSTALLAZIONE" 2>&1 && swapon /swapfile-liberanos
                grep -q '^/swapfile-liberanos ' /etc/fstab || printf '/swapfile-liberanos none swap sw 0 0\n' >> /etc/fstab
                registra_modifica swap /swapfile-liberanos
                printf 'vm.swappiness=10\n' > /etc/sysctl.d/90-liberanos.conf
                sysctl -q -p /etc/sysctl.d/90-liberanos.conf >/dev/null 2>&1 || true
                registra_modifica file /etc/sysctl.d/90-liberanos.conf
            fi
        fi
    fi
    if [ -n "$(swapon --show --noheadings 2>/dev/null)" ]; then
        sotto sistema swap fatto installa.sotto.swap
    else
        sotto sistema swap saltato installa.sotto.swap
    fi
    sotto sistema fail2ban in_corso installa.sotto.nome nome=fail2ban
    dettaglio sistema installa.dettaglio.fail2ban
    if installa_pacchetti_mancanti fail2ban python3-systemd; then
        if [ ! -f /etc/fail2ban/jail.d/liberanos.conf ]; then
            printf '# Liberanos: protezione di ssh dai tentativi ripetuti\n[sshd]\nenabled = true\nbackend = systemd\n' > /etc/fail2ban/jail.d/liberanos.conf
            registra_modifica file /etc/fail2ban/jail.d/liberanos.conf
        fi
        systemd_attivo && { systemctl enable fail2ban >/dev/null 2>&1; systemctl restart fail2ban >/dev/null 2>&1 || stato avviso installa.avviso.fail2ban; }
        sotto sistema fail2ban fatto installa.sotto.nome nome=fail2ban
    else
        stato avviso installa.avviso.fail2ban
        sotto sistema fail2ban saltato installa.sotto.nome nome=fail2ban
    fi
    return 0
}

# ------------------------------------------------------------------ 3. docker

compose_funziona() {
    docker compose version >/dev/null 2>&1
}

passo_docker() {
    if compose_funziona; then
        dettaglio docker installa.dettaglio.docker_presente "versione=$(docker version --format '{{.Server.Version}}' 2>/dev/null)"
        return 0
    fi
    if command -v docker >/dev/null 2>&1 && [ "$MODALITA" != "vuoto" ]; then
        # Docker c'è già senza compose: è di qualcun altro, non lo si cambia
        fallisce installa.errore.docker_senza_compose
        return 1
    fi
    dettaglio docker installa.dettaglio.docker_installo
    sotto docker motore in_corso installa.sotto.nome "nome=Docker Engine"
    sotto docker compose attesa installa.sotto.nome "nome=Docker Compose"
    installa_pacchetti_mancanti docker.io >> "$REGISTRO_INSTALLAZIONE" 2>&1 || true
    command -v docker >/dev/null 2>&1 && sotto docker motore fatto installa.sotto.nome "nome=Docker Engine"
    sotto docker compose in_corso installa.sotto.nome "nome=Docker Compose"
    compose_funziona || installa_pacchetti_mancanti docker-compose-v2 >> "$REGISTRO_INSTALLAZIONE" 2>&1 || true
    compose_funziona || installa_pacchetti_mancanti docker-compose-plugin >> "$REGISTRO_INSTALLAZIONE" 2>&1 || true
    compose_funziona || installa_pacchetti_mancanti docker-compose >> "$REGISTRO_INSTALLAZIONE" 2>&1 || true
    if ! compose_funziona; then
        dettaglio docker installa.dettaglio.docker_ufficiale
        sotto docker ufficiale in_corso installa.sotto.repository_docker
        installa_docker_ufficiale || true
        compose_funziona && sotto docker ufficiale fatto installa.sotto.repository_docker
    fi
    command -v docker >/dev/null 2>&1 && sotto docker motore fatto installa.sotto.nome "nome=Docker Engine"
    compose_funziona && sotto docker compose fatto installa.sotto.nome "nome=Docker Compose"
    if [ "$MODALITA" = "vuoto" ] && [ ! -f /etc/docker/daemon.json ]; then
        install -d -m 0755 /etc/docker
        printf '{\n  "log-driver": "json-file",\n  "log-opts": { "max-size": "10m", "max-file": "3" }\n}\n' > /etc/docker/daemon.json
        registra_modifica file /etc/docker/daemon.json
    fi
    if systemd_attivo; then
        systemctl enable docker >/dev/null 2>&1
        systemctl restart docker >> "$REGISTRO_INSTALLAZIONE" 2>&1
    fi
    compose_funziona || { fallisce installa.errore.docker; return 1; }
    return 0
}

installa_docker_ufficiale() {
    # ultima strada: il repository di Docker, firmato con la sua chiave
    local SISTEMA CODICE_VERSIONE
    SISTEMA="$(. /etc/os-release && printf '%s' "$ID")"
    CODICE_VERSIONE="$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")"
    case "$SISTEMA" in ubuntu|debian) ;; *) return 1 ;; esac
    [ -n "$CODICE_VERSIONE" ] || return 1
    installa_pacchetti_mancanti ca-certificates curl >> "$REGISTRO_INSTALLAZIONE" 2>&1 || return 1
    install -d -m 0755 /etc/apt/keyrings
    curl -fsSL "https://download.docker.com/linux/$SISTEMA/gpg" -o /etc/apt/keyrings/liberanos-docker.asc >> "$REGISTRO_INSTALLAZIONE" 2>&1 || return 1
    registra_modifica file /etc/apt/keyrings/liberanos-docker.asc
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/liberanos-docker.asc] https://download.docker.com/linux/%s %s stable\n' \
        "$(dpkg --print-architecture)" "$SISTEMA" "$CODICE_VERSIONE" > /etc/apt/sources.list.d/liberanos-docker.list
    registra_modifica file /etc/apt/sources.list.d/liberanos-docker.list
    apt-get -o DPkg::Lock::Timeout=600 remove -y -q docker.io >> "$REGISTRO_INSTALLAZIONE" 2>&1 || true
    installa_pacchetti_mancanti docker-ce docker-ce-cli containerd.io docker-compose-plugin >> "$REGISTRO_INSTALLAZIONE" 2>&1
}

# ------------------------------------------------------------------ 4. nginx

certificato_ip() {
    CERTIFICATO_FILE="$CONFIG_CERTBOT/live/liberanos-ip/fullchain.pem"
    CHIAVE_FILE="$CONFIG_CERTBOT/live/liberanos-ip/privkey.pem"
}

voci_nginx_vuoto() {
    # sito predefinito sull'IP, più il dominio se ha già il suo certificato
    certificato_ip
    printf '%s\n' "_|$CERTIFICATO_FILE|$CHIAVE_FILE"
    if [ -n "$DOMINIO_ATTIVO" ] && [ -f "$CONFIG_CERTBOT/live/liberanos-$DOMINIO_ATTIVO/fullchain.pem" ]; then
        printf '%s\n' "$DOMINIO_ATTIVO|$CONFIG_CERTBOT/live/liberanos-$DOMINIO_ATTIVO/fullchain.pem|$CONFIG_CERTBOT/live/liberanos-$DOMINIO_ATTIVO/privkey.pem"
    fi
}

scegli_porte() {
    [ -n "$PORTA_CHAT" ] || PORTA_CHAT="$(aiuto_python porta_libera 47200 47299)" || { fallisce installa.errore.porte; return 1; }
    if [ -z "$PORTA_SERVIZIO" ]; then
        case "$(cat "$CARTELLA_DATI/modo-servizio" 2>/dev/null)" in
            locale:*) PORTA_SERVIZIO="$(cut -d: -f2 "$CARTELLA_DATI/modo-servizio")" ;;
            *) PORTA_SERVIZIO="$(aiuto_python porta_libera 47100 47199)" || { fallisce installa.errore.porte; return 1; } ;;
        esac
    fi
    local FILE_ICONA
    ICONA_CHAT="svg"
    for FILE_ICONA in "$CARTELLA_CHAT"/marchio/icona.*; do
        [ -f "$FILE_ICONA" ] && ICONA_CHAT="${FILE_ICONA##*.}"
    done
    salva_chat_conf
}

prepara_marchio_provvisorio() {
    # nginx vuole trovare l'icona già al primo avvio: se la configurazione non è ancora fatta, si scrive adesso
    [ -f "$CARTELLA_CHAT/marchio/icona.$ICONA_CHAT" ] && return 0
    install -d -m 0755 "$CARTELLA_CHAT/marchio"
    : > "$CARTELLA_CHAT/marchio/icona.svg"
    : > "$CARTELLA_CHAT/marchio/liberanos-chat.css"
    ICONA_CHAT="svg"
}

passo_nginx() {
    install -d -m 0755 "$CARTELLA_CHAT"
    grep -q "|cartella|$CARTELLA_CHAT\$" "$REGISTRO_MODIFICHE" 2>/dev/null || registra_modifica cartella "$CARTELLA_CHAT"
    scegli_porte || return 1
    prepara_marchio_provvisorio
    if [ -n "$DOMINIO_FISSO" ]; then
        # server già in uso: il file nginx del sottodominio c'è già, cambia solo il contenuto
        percorsi_nginx "$DOMINIO_FISSO" "$STRUTTURA"
        CERTIFICATO_FILE="$CONFIG_CERTBOT/live/liberanos-$DOMINIO_FISSO/fullchain.pem"
        CHIAVE_FILE="$CONFIG_CERTBOT/live/liberanos-$DOMINIO_FISSO/privkey.pem"
        DOMINIO_ATTIVO="$DOMINIO_FISSO"
        salva_chat_conf
        if ! applica_nginx "$(contenuto_nginx_chat no "$DOMINIO_FISSO|$CERTIFICATO_FILE|$CHIAVE_FILE")"; then
            fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"
            return 1
        fi
        return 0
    fi
    [ "$MODALITA" = "vuoto" ] || { fallisce installa.errore.ambiente; return 1; }
    percorsi_nginx chat sites
    local VOCI=()
    mapfile -t VOCI < <(voci_nginx_vuoto)
    if systemd_attivo && systemctl is-active --quiet nginx && [ -f "$FILE_NGINX" ]; then
        # già passati a nginx in un tentativo precedente: si riscrive e si ricarica
        applica_nginx "$(contenuto_nginx_chat si "${VOCI[@]}")" || { fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"; return 1; }
        return 0
    fi
    dettaglio nginx installa.dettaglio.nginx_installo
    sotto nginx pacchetto in_corso installa.sotto.nome nome=nginx
    sotto nginx configurazione attesa installa.sotto.nginx_configurazione
    sotto nginx passaggio attesa installa.sotto.nginx_passaggio
    if ! grep -q 'install ok installed' <<< "$(dpkg-query -W -f='${Status}' nginx 2>/dev/null)"; then
        # nginx non deve partire da solo durante l'installazione: la 80 e la 443 sono ancora del servizio
        printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d
        chmod 755 /usr/sbin/policy-rc.d
        installa_pacchetti_mancanti nginx >> "$REGISTRO_INSTALLAZIONE" 2>&1
        local ESITO=$?
        rm -f /usr/sbin/policy-rc.d
        [ "$ESITO" -eq 0 ] || { sotto nginx pacchetto errore installa.sotto.nome nome=nginx; fallisce installa.errore.nginx_pacchetto; return 1; }
    fi
    sotto nginx pacchetto fatto installa.sotto.nome nome=nginx
    sotto nginx configurazione in_corso installa.sotto.nginx_configurazione
    install -d -m 0755 /etc/nginx/sites-available /etc/nginx/sites-enabled
    if [ -e /etc/nginx/sites-enabled/default ] || [ -L /etc/nginx/sites-enabled/default ]; then
        install -d -m 0700 "$CARTELLA_DATI/copie/nginx"
        mv -f -- /etc/nginx/sites-enabled/default "$CARTELLA_DATI/copie/nginx/default.sites-enabled"
        registra_modifica spostato "/etc/nginx/sites-enabled/default>$CARTELLA_DATI/copie/nginx/default.sites-enabled"
    fi
    printf '%s\n' "$(contenuto_nginx_chat si "${VOCI[@]}")" > "$FILE_NGINX"
    chmod 0644 "$FILE_NGINX"
    [ -L "$COLLEGAMENTO_NGINX" ] || ln -s -- "$FILE_NGINX" "$COLLEGAMENTO_NGINX"
    grep -q "|file|$FILE_NGINX\$" "$REGISTRO_MODIFICHE" 2>/dev/null || { registra_modifica file "$FILE_NGINX"; registra_modifica collegamento "$COLLEGAMENTO_NGINX"; }
    if ! nginx -t >> "$CARTELLA_LAVORO/nginx.log" 2>&1; then
        sotto nginx configurazione errore installa.sotto.nginx_configurazione
        fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"
        return 1
    fi
    sotto nginx configurazione fatto installa.sotto.nginx_configurazione
    sotto nginx passaggio in_corso installa.sotto.nginx_passaggio
    dettaglio nginx installa.dettaglio.nginx_passaggio
    passa_a_nginx || { sotto nginx passaggio errore installa.sotto.nginx_passaggio; return 1; }
    sotto nginx passaggio fatto installa.sotto.nginx_passaggio
    return 0
}

passa_a_nginx() {
    # il servizio lascia 80 e 443 e si sposta su 127.0.0.1; nginx prende il suo posto. Se nginx non parte, si torna indietro.
    avvia_servizio "locale:$PORTA_SERVIZIO" >> "$REGISTRO_INSTALLAZIONE" 2>&1 || { fallisce installa.errore.servizio; return 1; }
    local AVVIATO=1
    if systemd_attivo; then
        systemctl enable nginx >> "$REGISTRO_INSTALLAZIONE" 2>&1
        systemctl restart nginx >> "$CARTELLA_LAVORO/nginx.log" 2>&1 || AVVIATO=0
    else
        { nginx -s reload 2>/dev/null || nginx 8>&-; } >> "$CARTELLA_LAVORO/nginx.log" 2>&1 || AVVIATO=0
    fi
    if [ "$AVVIATO" -eq 1 ] && risponde_https /api/sessione; then
        return 0
    fi
    annota "nginx non risponde: torno al servizio sulla 443"
    if systemd_attivo; then systemctl stop nginx >/dev/null 2>&1; else nginx -s stop >/dev/null 2>&1; fi
    certificato_ip
    avvia_servizio cifrato >> "$REGISTRO_INSTALLAZIONE" 2>&1
    fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"
    return 1
}

risponde_https() {
    # $1 = percorso; $2 = host (facoltativo). Va bene qualunque risposta che non sia un errore di nginx.
    python3 -I - "$1" "${2:-}" <<'PYTHON' >> "$REGISTRO_INSTALLAZIONE" 2>&1
import http.client, ssl, sys, time
percorso, host = sys.argv[1], sys.argv[2]
contesto = ssl.create_default_context()
contesto.check_hostname = False
contesto.verify_mode = ssl.CERT_NONE
for tentativo in range(15):
    try:
        connessione = http.client.HTTPSConnection("127.0.0.1", 443, timeout=5, context=contesto)
        connessione.request("GET", percorso, headers={"Host": host} if host else {})
        risposta = connessione.getresponse()
        risposta.read()
        if risposta.status < 500:
            sys.exit(0)
    except OSError:
        pass
    time.sleep(1)
sys.exit(1)
PYTHON
}

# ------------------------------------------------------------------ 5. dominio (facoltativo, server vuoti)

passo_dominio() {
    if [ -n "$DOMINIO_FISSO" ]; then
        ORIGINE="https://$DOMINIO_FISSO"
        salva_chat_conf
        return 3
    fi
    ORIGINE="https://$INDIRIZZO"
    if [ -z "$DOMINIO_RICHIESTO" ]; then
        DOMINIO_ATTIVO=""
        salva_chat_conf
        return 3
    fi
    if [ "$DOMINIO_ATTIVO" = "$DOMINIO_RICHIESTO" ] && [ -f "$CONFIG_CERTBOT/live/liberanos-$DOMINIO_RICHIESTO/fullchain.pem" ]; then
        ORIGINE="https://$DOMINIO_RICHIESTO"
        salva_chat_conf
        return 0
    fi
    if ! grep -qx -- "$INDIRIZZO" <<< "$(aiuto_python risolve "$DOMINIO_RICHIESTO")"; then
        stato avviso installa.avviso.dominio_non_punta "dominio=$DOMINIO_RICHIESTO" "indirizzo=$INDIRIZZO"
        salva_chat_conf
        return 0
    fi
    dettaglio dominio installa.dettaglio.certificato_dominio "dominio=$DOMINIO_RICHIESTO"
    if ! richiedi_certificato dominio "$DOMINIO_RICHIESTO" "nginx -s reload"; then
        stato avviso installa.avviso.certificato_dominio "dominio=$DOMINIO_RICHIESTO" "dettaglio=${ULTIMO_ERRORE_CERTIFICATO:-?}"
        salva_chat_conf
        return 0
    fi
    DOMINIO_ATTIVO="$DOMINIO_RICHIESTO"
    local VOCI=()
    mapfile -t VOCI < <(voci_nginx_vuoto)
    percorsi_nginx chat sites
    if ! applica_nginx "$(contenuto_nginx_chat si "${VOCI[@]}")"; then
        DOMINIO_ATTIVO=""
        stato avviso installa.avviso.certificato_dominio "dominio=$DOMINIO_RICHIESTO" "dettaglio=nginx"
        salva_chat_conf
        return 0
    fi
    ORIGINE="https://$DOMINIO_RICHIESTO"
    salva_chat_conf
    return 0
}

# ------------------------------------------------------------------ 6. configurazione

prepara_guardrail() {
    # il Guardrail: utente suo, codice e impostazioni nella cartella della chat, contatori scrivibili solo da lui
    if ! getent passwd "$UTENTE_GUARDRAIL" >/dev/null 2>&1; then
        useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$UTENTE_GUARDRAIL" \
            >> "$REGISTRO_INSTALLAZIONE" 2>&1 || return 1
        registra_modifica utente "$UTENTE_GUARDRAIL"
    fi
    install -d -m 0755 "$CARTELLA_CHAT" "$CARTELLA_CHAT/dati" "$CARTELLA_CHAT/guardrail"
    install -m 0644 "$RADICE_PACCHETTO/guardrail/anonimizzazione.py" "$RADICE_PACCHETTO/guardrail/guardrail.py" \
        "$RADICE_PACCHETTO/guardrail/approvazione.js" "$CARTELLA_CHAT/guardrail/" || return 1
    install -d -m 0700 -o "$UTENTE_GUARDRAIL" -g "$UTENTE_GUARDRAIL" "$CARTELLA_CHAT/dati/guardrail" || return 1
    # impostazioni di root (di serie alla prima volta) e le due copie derivate, con i testi nella lingua della chat
    CHIAVE_ANTEPRIMA="$(python3 -I "$RADICE_PACCHETTO/avvio/cruscotto.py" guardrail 2>> "$REGISTRO_INSTALLAZIONE")" || return 1
    [[ "$CHIAVE_ANTEPRIMA" =~ ^[a-f0-9]{48}$ ]] || return 1
    return 0
}

passo_configurazione() {
    install -d -m 0755 "$CARTELLA_CHAT/dati"
    install -d -m 0755 -o 1000 -g 1000 "$CARTELLA_CHAT/dati/immagini" "$CARTELLA_CHAT/dati/upload" "$CARTELLA_CHAT/dati/log" "$CARTELLA_CHAT/dati/skill"
    install -d -m 0700 "$CARTELLA_CHAT/dati/mongo"
    install -m 0644 "$RADICE_PACCHETTO/chat/docker-compose.yml" "$CARTELLA_CHAT/docker-compose.yml"
    if ! prepara_guardrail; then
        fallisce installa.errore.guardrail "registro=$REGISTRO_INSTALLAZIONE"
        return 1
    fi
    local CODICE_ORA="no"
    [[ ",$(valore_env COMPOSE_PROFILES)," == *",codice,"* ]] && CODICE_ORA="si"
    if ! ICONA_CHAT="$(python3 -I "$RADICE_PACCHETTO/avvio/componi.py" --pacchetto "$RADICE_PACCHETTO" --dati "$COPIA_PROCEDURA" \
            --chat "$CARTELLA_CHAT" --porta "$PORTA_CHAT" --origine "$ORIGINE" --codice "$CODICE_ORA" \
            --potenziamenti "$FILE_POTENZIAMENTI" 2>> "$REGISTRO_INSTALLAZIONE")"; then
        fallisce installa.errore.configurazione
        return 1
    fi
    chown root:root "$CARTELLA_CHAT/.env"
    chmod 600 "$CARTELLA_CHAT/.env"
    if ! in_compose config -q >> "$REGISTRO_INSTALLAZIONE" 2>&1; then
        fallisce installa.errore.configurazione
        return 1
    fi
    # l'icona può essere cambiata di formato: nginx la deve trovare col nome giusto
    local VOCI=()
    if [ -n "$DOMINIO_FISSO" ]; then
        percorsi_nginx "$DOMINIO_FISSO" "$STRUTTURA"
        VOCI=("$DOMINIO_FISSO|$CONFIG_CERTBOT/live/liberanos-$DOMINIO_FISSO/fullchain.pem|$CONFIG_CERTBOT/live/liberanos-$DOMINIO_FISSO/privkey.pem")
        applica_nginx "$(contenuto_nginx_chat no "${VOCI[@]}")" || { fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"; return 1; }
    else
        percorsi_nginx chat sites
        mapfile -t VOCI < <(voci_nginx_vuoto)
        applica_nginx "$(contenuto_nginx_chat si "${VOCI[@]}")" || { fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"; return 1; }
    fi
    return 0
}

# ------------------------------------------------------------------ 7. immagini

passo_immagini() {
    # un'immagine alla volta, ognuna con la sua barra: prima tutte in attesa, così si vede quante sono
    local RIGHE=() RIGA SERVIZIO IMMAGINE NUMERO=0
    mapfile -t RIGHE < <(aiuto_python immagini_compose "$CARTELLA_CHAT/docker-compose.yml" "$CARTELLA_CHAT/.env" mongodb api)
    [ "${#RIGHE[@]}" -gt 0 ] || { fallisce installa.errore.configurazione; return 1; }
    for RIGA in "${RIGHE[@]}"; do
        read -r SERVIZIO IMMAGINE <<< "$RIGA"
        sotto immagini "$SERVIZIO" attesa installa.sotto.nome "nome=$(nome_immagine "$IMMAGINE")"
    done
    for RIGA in "${RIGHE[@]}"; do
        read -r SERVIZIO IMMAGINE <<< "$RIGA"
        NUMERO=$((NUMERO + 1))
        dettaglio immagini installa.dettaglio.immagine "numero=$NUMERO" "totale=${#RIGHE[@]}" "nome=$SERVIZIO"
        scarica_immagine immagini "$SERVIZIO" "$IMMAGINE" "$(nome_immagine "$IMMAGINE")" || { fallisce installa.errore.immagini "nome=$SERVIZIO"; return 1; }
    done
    return 0
}

# ------------------------------------------------------------------ 8. avvio

attendi_chat() {
    # $1 = passo per il dettaglio, $2 = secondi massimi
    local PASSO="$1" LIMITE="$2" ATTESA=0 STATO_API
    while [ "$ATTESA" -lt "$LIMITE" ]; do
        STATO_API="$(stato_container liberanos-api)"
        [ "$STATO_API" = "healthy" ] && return 0
        dettaglio "$PASSO" installa.dettaglio.attesa_chat "secondi=$ATTESA" "stato=$STATO_API"
        sleep 5
        ATTESA=$((ATTESA + 5))
    done
    in_compose logs --tail 60 api mongodb >> "$REGISTRO_INSTALLAZIONE" 2>&1
    return 1
}

passo_avvio() {
    in_compose up -d mongodb guardrail api >> "$REGISTRO_INSTALLAZIONE" 2>&1 || { fallisce installa.errore.avvio "registro=$REGISTRO_INSTALLAZIONE"; return 1; }
    # se la configurazione è cambiata da un tentativo precedente, la chat (e il Guardrail) la devono rileggere
    in_compose up -d --force-recreate guardrail api >> "$REGISTRO_INSTALLAZIONE" 2>&1
    if ! attendi_container avvio 420 liberanos-mongo:MongoDB liberanos-guardrail:Guardrail liberanos-api:LibreChat; then
        in_compose logs --tail 60 api mongodb guardrail >> "$REGISTRO_INSTALLAZIONE" 2>&1
        fallisce installa.errore.avvio "registro=$REGISTRO_INSTALLAZIONE"
        return 1
    fi
    return 0
}

# ------------------------------------------------------------------ 9. amministratore

passo_amministratore() {
    local EMAIL NOME UTENTE PRESENTE
    EMAIL="$(valore_procedura amministratore.email)"
    NOME="$(valore_procedura amministratore.nome)"
    UTENTE="$(valore_procedura amministratore.utente)"
    PRESENTE="$(mongo_esegui 'print(db.getSiblingDB("LibreChat").users.countDocuments({ email: process.env.EMAIL_CERCATA }))' "EMAIL_CERCATA=$EMAIL")"
    sotto amministratore account in_corso installa.sotto.account "email=$EMAIL"
    sotto amministratore accesso attesa installa.sotto.prova_accesso
    if [ "$PRESENTE" = "1" ]; then
        dettaglio amministratore installa.dettaglio.admin_presente "email=$EMAIL"
    else
        if ! aiuto_python segreto "$COPIA_PROCEDURA/segreti.json" password > /dev/null; then
            fallisce installa.errore.password_assente
            return 1
        fi
        # la password arriva da stdin: non compare tra gli argomenti dei processi
        if ! { aiuto_python segreto "$COPIA_PROCEDURA/segreti.json" password; printf '\n'; } \
                | in_compose exec -T api npm run create-user -- "$EMAIL" "$NOME" "$UTENTE" --email-verified=true >> "$REGISTRO_INSTALLAZIONE" 2>&1; then
            fallisce installa.errore.admin "registro=$REGISTRO_INSTALLAZIONE"
            return 1
        fi
    fi
    mongo_esegui 'db.getSiblingDB("LibreChat").users.updateOne({ email: process.env.EMAIL_CERCATA }, { $set: { role: "ADMIN" } }); print("ok")' "EMAIL_CERCATA=$EMAIL" > /dev/null
    sotto amministratore account fatto installa.sotto.account "email=$EMAIL"
    sotto amministratore accesso in_corso installa.sotto.prova_accesso
    if aiuto_python segreto "$COPIA_PROCEDURA/segreti.json" password > /dev/null && ! prova_accesso "$EMAIL"; then
        sotto amministratore accesso errore installa.sotto.prova_accesso
        fallisce installa.errore.admin_accesso "email=$EMAIL"
        return 1
    fi
    sotto amministratore accesso fatto installa.sotto.prova_accesso
    return 0
}

prova_accesso() {
    # entra davvero nella chat con email e password appena create; la password si legge dal file, non passa da argomenti
    aiuto_python prova_accesso "$PORTA_CHAT" "$1" "$COPIA_PROCEDURA/segreti.json" 2>> "$REGISTRO_INSTALLAZIONE"
}

# ------------------------------------------------------------------ 10. permessi

passo_permessi() {
    # personalità (agenti): tutti le usano e creano le proprie; condividere e pubblicare resta all'amministratore
    local ESITO
    ESITO="$(mongo_esegui '
        const ruoli = db.getSiblingDB("LibreChat").roles;
        ruoli.updateOne({ name: "USER" }, { $set: { "permissions.AGENTS": { USE: true, CREATE: true, SHARE: false, SHARE_PUBLIC: false }, "permissions.RUN_CODE.USE": false } });
        ruoli.updateOne({ name: "ADMIN" }, { $set: { "permissions.AGENTS": { USE: true, CREATE: true, SHARE: true, SHARE_PUBLIC: true } } });
        const a = ruoli.findOne({ name: "USER" })?.permissions?.AGENTS ?? {};
        print([a.USE, a.CREATE, a.SHARE].join("/"));')"
    if [ "$ESITO" != "true/true/false" ]; then
        stato avviso installa.avviso.permessi "letto=$ESITO"
    fi
    return 0
}

# ------------------------------------------------------------------ 11. esecuzione del codice (solo versione completa)

scrivi_segreto_codice() {
    umask 077
    printf '%s\n' "$2" > "$CARTELLA_CODICE/segreti/$1.env"
    umask 022
    chmod 600 "$CARTELLA_CODICE/segreti/$1.env"
}

prepara_segreti_codice() {
    install -d -m 0755 "$CARTELLA_CODICE" "$CARTELLA_CODICE/pkgs"
    install -d -m 0700 "$CARTELLA_CODICE/segreti"
    install -d -m 0750 -o 65532 -g 65532 "$CARTELLA_CODICE/s3"
    install -m 0644 "$RADICE_PACCHETTO/chat/codice/nsjail.json" "$CARTELLA_CODICE/nsjail.json"
    install -m 0644 "$RADICE_PACCHETTO/chat/codice/LICENZA-code-interpreter.txt" "$CARTELLA_CODICE/LICENZA-code-interpreter.txt"
    if [ -f "$CARTELLA_CODICE/segreti/comune.env" ] && [ -n "$(valore_env CODEAPI_JWT_PRIVATE_KEY_BASE64)" ]; then
        return 0
    fi
    local LAVORO UTENTE_S3 PAROLA_S3
    LAVORO="$(mktemp -d)"
    openssl genpkey -algorithm ed25519 -out "$LAVORO/jwt.pem" 2>/dev/null || return 1
    openssl pkey -in "$LAVORO/jwt.pem" -pubout -out "$LAVORO/jwt.pub" 2>/dev/null || return 1
    openssl genpkey -algorithm ed25519 -outform DER -out "$LAVORO/manifesto.der" 2>/dev/null || return 1
    openssl pkey -inform DER -in "$LAVORO/manifesto.der" -pubout -outform DER -out "$LAVORO/manifesto.pub.der" 2>/dev/null || return 1
    UTENTE_S3="liberanos$(openssl rand -hex 4)"
    PAROLA_S3="$(openssl rand -hex 24)"
    scrivi_segreto_codice comune "REDIS_PASSWORD=$(openssl rand -hex 24)
CODEAPI_INTERNAL_SERVICE_TOKEN=$(openssl rand -hex 32)"
    scrivi_segreto_codice api "CODEAPI_JWT_KID=liberanos-codice-1
CODEAPI_JWT_PUBLIC_KEY=$(awk 'BEGIN{ORS="\\n"} {print}' "$LAVORO/jwt.pub")"
    scrivi_segreto_codice worker "CODEAPI_EXECUTION_MANIFEST_PRIVATE_KEY=$(base64 -w0 "$LAVORO/manifesto.der")"
    scrivi_segreto_codice egress "CODEAPI_EGRESS_GRANT_SECRET=$(openssl rand -hex 32)"
    scrivi_segreto_codice file "MINIO_ACCESS_KEY=$UTENTE_S3
MINIO_SECRET_KEY=$PAROLA_S3"
    scrivi_segreto_codice s3 "MINIO_ROOT_USER=$UTENTE_S3
MINIO_ROOT_PASSWORD=$PAROLA_S3"
    scrivi_segreto_codice sandbox "SANDBOX_EXECUTION_MANIFEST_PUBLIC_KEY=$(base64 -w0 "$LAVORO/manifesto.pub.der")"
    imposta_variabile CODEAPI_JWT_PRIVATE_KEY_BASE64 "$(base64 -w0 "$LAVORO/jwt.pem")"
    rm -rf -- "$LAVORO"
}

scegli_etichetta_codice() {
    # la prima etichetta per cui il registro ha tutte le immagini; poi resta fissa nel .env
    local ETICHETTA IMMAGINE COMPLETA
    for ETICHETTA in "${ETICHETTE_CODICE[@]}"; do
        COMPLETA=1
        for IMMAGINE in "${IMMAGINI_CODICE[@]}"; do
            docker manifest inspect "$REGISTRO_CODICE/$IMMAGINE:$ETICHETTA" >/dev/null 2>&1 || { COMPLETA=0; break; }
        done
        if [ "$COMPLETA" -eq 1 ]; then
            imposta_variabile CODICE_ETICHETTA "$ETICHETTA"
            return 0
        fi
        annota "etichetta $ETICHETTA incompleta (manca $IMMAGINE)"
    done
    return 1
}

smonta_resti_runtime() {
    local PUNTO
    for PUNTO in /var/tmp/liberanos-pkgs.*/immagine; do
        [ -d "$PUNTO" ] || continue
        mountpoint -q "$PUNTO" && umount "$PUNTO"
    done
    rm -rf /var/tmp/liberanos-pkgs.* "$CARTELLA_CODICE/pkgs.nuovo"
}

prepara_runtime_codice() {
    # Python, Node e Bun per la sandbox: estratti una volta dall'immagine ufficiale e montati in sola lettura
    local ETICHETTA DESTINAZIONE LIBERO IMMAGINE CONTENITORE LAVORO
    ETICHETTA="$(valore_env CODICE_ETICHETTA)"
    DESTINAZIONE="$CARTELLA_CODICE/pkgs"
    [ -n "$ETICHETTA" ] || return 1
    [ "$(cat "$DESTINAZIONE/.liberanos-etichetta" 2>/dev/null)" = "$ETICHETTA" ] && return 0
    smonta_resti_runtime
    LIBERO="$(df --output=avail -BG /var/tmp | tail -1 | tr -dc '0-9')"
    if [ "${LIBERO:-0}" -lt "$SPAZIO_MINIMO_RUNTIME_GB" ]; then
        annota "spazio insufficiente per i runtime: $LIBERO GB"
        return 1
    fi
    IMMAGINE="$REGISTRO_CODICE/code-interpreter-sandbox-runner:$ETICHETTA"
    dettaglio codice installa.dettaglio.runtime
    scarica_immagine codice runtime "$IMMAGINE" "$(nome_immagine "$IMMAGINE")" || return 1
    LAVORO="$(mktemp -d /var/tmp/liberanos-pkgs.XXXXXX)"
    CONTENITORE="$(docker create "$IMMAGINE" true 2>> "$REGISTRO_INSTALLAZIONE")" || { smonta_resti_runtime; return 1; }
    if ! docker cp "$CONTENITORE:/sandbox-rootfs.img" "$LAVORO/rootfs.img" >> "$REGISTRO_INSTALLAZIONE" 2>&1; then
        docker rm -f "$CONTENITORE" >/dev/null 2>&1
        smonta_resti_runtime
        return 1
    fi
    docker rm -f "$CONTENITORE" >/dev/null 2>&1
    mkdir -p "$LAVORO/immagine"
    mount -o loop,ro "$LAVORO/rootfs.img" "$LAVORO/immagine" 2>> "$REGISTRO_INSTALLAZIONE" || { smonta_resti_runtime; return 1; }
    if [ ! -d "$LAVORO/immagine/pkgs/python" ]; then
        smonta_resti_runtime
        return 1
    fi
    # Python, Node, Bun e gli altri: ognuno la sua riga e la sua barra
    mkdir -p "$CARTELLA_CODICE/pkgs.nuovo"
    local VOCE NOME_VOCE ORDINATI=()
    # prima i tre che contano, nell'ordine in cui li nominiamo, poi gli eventuali altri
    for NOME_VOCE in python node bun; do
        [ -e "$LAVORO/immagine/pkgs/$NOME_VOCE" ] && ORDINATI+=("$LAVORO/immagine/pkgs/$NOME_VOCE")
    done
    for VOCE in "$LAVORO"/immagine/pkgs/* "$LAVORO"/immagine/pkgs/.[!.]*; do
        [ -e "$VOCE" ] || continue
        case "$(basename "$VOCE")" in python|node|bun) ;; *) ORDINATI+=("$VOCE") ;; esac
    done
    for VOCE in "${ORDINATI[@]}"; do
        NOME_VOCE="$(basename "$VOCE")"
        [[ "$NOME_VOCE" == .* ]] || sotto codice "copia-$NOME_VOCE" attesa installa.sotto.copia "nome=$(nome_runtime "$NOME_VOCE")"
    done
    for VOCE in "${ORDINATI[@]}"; do
        [ -e "$VOCE" ] || continue
        NOME_VOCE="$(basename "$VOCE")"
        if [[ "$NOME_VOCE" == .* ]]; then
            cp -a "$VOCE" "$CARTELLA_CODICE/pkgs.nuovo/" || { smonta_resti_runtime; return 1; }
            continue
        fi
        copia_con_avanzamento codice "copia-$NOME_VOCE" "$VOCE" "$CARTELLA_CODICE/pkgs.nuovo" "$(nome_runtime "$NOME_VOCE")" || { smonta_resti_runtime; return 1; }
    done
    mountpoint -q "$LAVORO/immagine" && umount "$LAVORO/immagine"
    rm -rf -- "$LAVORO"
    printf '%s\n' "$ETICHETTA" > "$CARTELLA_CODICE/pkgs.nuovo/.liberanos-etichetta"
    rm -rf -- "$DESTINAZIONE.vecchio"
    [ -d "$DESTINAZIONE" ] && mv -- "$DESTINAZIONE" "$DESTINAZIONE.vecchio"
    mv -- "$CARTELLA_CODICE/pkgs.nuovo" "$DESTINAZIONE" || return 1
    rm -rf -- "$DESTINAZIONE.vecchio"
    docker rmi "$IMMAGINE" >/dev/null 2>&1
    return 0
}

nome_runtime() {
    case "$1" in
        python) printf 'Python' ;;
        node) printf 'Node.js' ;;
        bun) printf 'Bun' ;;
        *) printf '%s' "$1" ;;
    esac
}

attendi_codice() {
    local ATTESA=0
    while [ "$ATTESA" -lt 300 ]; do
        if [ "$(stato_container liberanos-codice-sandbox)" = "healthy" ] && [ "$(stato_container liberanos-codice-api)" = "healthy" ] \
            && [ "$(stato_container liberanos-codice-worker)" = "healthy" ] \
            && docker exec liberanos-api wget -qO- http://codice-api:3112/v1/health >/dev/null 2>&1; then
            return 0
        fi
        dettaglio codice installa.dettaglio.attesa_codice "secondi=$ATTESA"
        sleep 5
        ATTESA=$((ATTESA + 5))
    done
    return 1
}

componi_con_codice() {
    python3 -I "$RADICE_PACCHETTO/avvio/componi.py" --pacchetto "$RADICE_PACCHETTO" --dati "$COPIA_PROCEDURA" \
        --chat "$CARTELLA_CHAT" --porta "$PORTA_CHAT" --origine "$ORIGINE" --codice "$1" \
        --potenziamenti "$FILE_POTENZIAMENTI" >> "$REGISTRO_INSTALLAZIONE" 2>&1
}

spegni_codice() {
    # si torna alla chat senza codice: servizi spenti, profilo tolto, permesso tolto anche all'amministratore
    (cd "$CARTELLA_CHAT" && docker compose --profile codice stop "${SERVIZI_CODICE[@]}" && docker compose --profile codice rm -f "${SERVIZI_CODICE[@]}") >> "$REGISTRO_INSTALLAZIONE" 2>&1
    componi_con_codice no
    in_compose up -d --force-recreate api >> "$REGISTRO_INSTALLAZIONE" 2>&1
    attendi_chat codice 300 || true
    mongo_esegui 'db.getSiblingDB("LibreChat").roles.updateMany({}, { $set: { "permissions.RUN_CODE.USE": false } }); print("ok")' > /dev/null
    CODICE_ATTIVO="no"
    salva_chat_conf
}

codice_non_attivato() {
    spegni_codice
    stato avviso installa.avviso.codice "registro=$REGISTRO_INSTALLAZIONE"
}

passo_codice() {
    if [ "$ESITO_CONTROLLO" != "completa" ] || [ "$CODICE_POSSIBILE" != "si" ]; then
        CODICE_ATTIVO="no"
        salva_chat_conf
        return 3
    fi
    dettaglio codice installa.dettaglio.codice_prepara
    sotto codice chiavi in_corso installa.sotto.chiavi_codice
    if ! prepara_segreti_codice; then
        sotto codice chiavi errore installa.sotto.chiavi_codice
        codice_non_attivato
        return 0
    fi
    sotto codice chiavi fatto installa.sotto.chiavi_codice
    sotto codice versione in_corso installa.sotto.versione_codice
    if ! scegli_etichetta_codice; then
        sotto codice versione errore installa.sotto.versione_codice
        codice_non_attivato
        return 0
    fi
    sotto codice versione fatto installa.sotto.versione_codice nota=installa.sotto.etichetta "etichetta=$(valore_env CODICE_ETICHETTA | cut -c1-15)"
    if ! prepara_runtime_codice; then
        codice_non_attivato
        return 0
    fi
    componi_con_codice si
    dettaglio codice installa.dettaglio.codice_immagini
    local RIGHE=() RIGA SERVIZIO IMMAGINE
    mapfile -t RIGHE < <(aiuto_python immagini_compose "$CARTELLA_CHAT/docker-compose.yml" "$CARTELLA_CHAT/.env" "${SERVIZI_CODICE[@]}")
    for RIGA in "${RIGHE[@]}"; do
        read -r SERVIZIO IMMAGINE <<< "$RIGA"
        sotto codice "immagine-$SERVIZIO" attesa installa.sotto.nome "nome=$(nome_immagine "$IMMAGINE")"
    done
    for RIGA in "${RIGHE[@]}"; do
        read -r SERVIZIO IMMAGINE <<< "$RIGA"
        if ! scarica_immagine codice "immagine-$SERVIZIO" "$IMMAGINE" "$(nome_immagine "$IMMAGINE")"; then
            codice_non_attivato
            return 0
        fi
    done
    (cd "$CARTELLA_CHAT" && docker compose --profile codice up -d "${SERVIZI_CODICE[@]}") >> "$REGISTRO_INSTALLAZIONE" 2>&1
    in_compose up -d --force-recreate api >> "$REGISTRO_INSTALLAZIONE" 2>&1
    if ! attendi_container codice 300 liberanos-codice-sandbox:Sandbox liberanos-codice-api:"Code API" liberanos-codice-worker:Worker liberanos-api:LibreChat \
            || ! attendi_codice; then
        docker logs --tail 30 liberanos-codice-sandbox >> "$REGISTRO_INSTALLAZIONE" 2>&1
        codice_non_attivato
        return 0
    fi
    sotto codice permesso in_corso installa.sotto.permesso_codice
    local ESITO
    ESITO="$(mongo_esegui '
        const ruoli = db.getSiblingDB("LibreChat").roles;
        ruoli.updateOne({ name: "USER" }, { $set: { "permissions.RUN_CODE.USE": false } });
        ruoli.updateOne({ name: "ADMIN" }, { $set: { "permissions.RUN_CODE.USE": true } });
        print(String(ruoli.findOne({ name: "USER" })?.permissions?.RUN_CODE?.USE) + "," + String(ruoli.findOne({ name: "ADMIN" })?.permissions?.RUN_CODE?.USE));')"
    [ "$ESITO" = "false,true" ] || stato avviso installa.avviso.permessi "letto=$ESITO"
    sotto codice permesso fatto installa.sotto.permesso_codice
    CODICE_ATTIVO="si"
    salva_chat_conf
    return 0
}

# ------------------------------------------------------------------ 12. verifica

passo_verifica() {
    local HOST=""
    [ -n "$DOMINIO_ATTIVO" ] && HOST="$DOMINIO_ATTIVO"
    local VOCE PERCORSO NOME
    for VOCE in "/|installa.sotto.verifica_chat" "/api/config|installa.sotto.verifica_api" "/dashboard/|installa.sotto.verifica_cruscotto"; do
        sotto verifica "${VOCE%%|*}" attesa "${VOCE#*|}"
    done
    sotto verifica guardrail attesa installa.sotto.verifica_guardrail
    for VOCE in "/|installa.sotto.verifica_chat" "/api/config|installa.sotto.verifica_api" "/dashboard/|installa.sotto.verifica_cruscotto"; do
        PERCORSO="${VOCE%%|*}"
        NOME="${VOCE#*|}"
        sotto verifica "$PERCORSO" in_corso "$NOME"
        if ! risponde_https "$PERCORSO" "$HOST"; then
            sotto verifica "$PERCORSO" errore "$NOME"
            fallisce installa.errore.verifica "cosa=$PERCORSO"
            return 1
        fi
        sotto verifica "$PERCORSO" fatto "$NOME"
    done
    sotto verifica guardrail in_corso installa.sotto.verifica_guardrail
    if ! guardrail_risponde; then
        sotto verifica guardrail errore installa.sotto.verifica_guardrail
        fallisce installa.errore.verifica "cosa=Guardrail"
        return 1
    fi
    sotto verifica guardrail fatto installa.sotto.verifica_guardrail
    return 0
}

guardrail_risponde() {
    # il Guardrail legge le sue impostazioni e risponde sulla rete interna; LibreChat lo vede con il suo nome
    in_compose exec -T guardrail python3 -I -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8090/salute', timeout=5).status == 200 else 1)" \
        >> "$REGISTRO_INSTALLAZIONE" 2>&1 || return 1
    in_compose exec -T api node -e "fetch('http://guardrail:8090/salute').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))" \
        >> "$REGISTRO_INSTALLAZIONE" 2>&1
}

# ------------------------------------------------------------------ fine

concludi() {
    # la password non serve più: via dalla copia di root e dalla cartella del servizio, come le chiavi (ora nel .env)
    aiuto_python ripulisci_segreti "$COPIA_PROCEDURA" >> "$REGISTRO_INSTALLAZIONE" 2>&1
    aiuto_python ripulisci_segreti "$(cartella_dati_procedura)" >> "$REGISTRO_INSTALLAZIONE" 2>&1
    if [ ! -f "$FILE_POTENZIAMENTI" ]; then
        # al primo giro: ricerca accesa se c'è Tavily, il resto spento; i nuovi account con ricerca e personalità
        umask 077
        printf '{"ricerca": {"attivo": true, "riordino": "nessuno"}, "predefiniti": {"ricerca": true, "documenti": false, "personalita": true, "immagini": false, "wolfram": false}, "account": {}}\n' > "$FILE_POTENZIAMENTI"
        umask 022
    fi
    stato finita "$ORIGINE/" "$ORIGINE/dashboard/"
    annota "chat installata: $ORIGINE/"
    LIBERANOS_SOLO_STATO=1 bash "$RADICE_PACCHETTO/avvio/azioni.sh" --stato >> "$REGISTRO_INSTALLAZIONE" 2>&1 8>&- || true
}

copia_registri_installazione() {
    local NOME
    for NOME in avvio.log certbot.log nginx.log; do
        [ -s "$CARTELLA_LAVORO/$NOME" ] && cat "$CARTELLA_LAVORO/$NOME" >> "$CARTELLA_REGISTRI/$NOME"
        : > "$CARTELLA_LAVORO/$NOME" 2>/dev/null
    done
    chmod 0600 "$CARTELLA_REGISTRI"/*.log 2>/dev/null
    return 0
}

principale() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "serve root" >&2
        exit 1
    fi
    install -d -m 0755 "$CARTELLA_LAVORO" "$CARTELLA_DATI/stato"
    install -d -m 0700 "$CARTELLA_REGISTRI" "$CARTELLA_CONFIG"
    touch "$REGISTRO_INSTALLAZIONE"
    chmod 0600 "$REGISTRO_INSTALLAZIONE"
    exec 8>"$CARTELLA_DATI/.installazione.serratura"
    if ! flock -n 8; then
        # la richiesta va tolta comunque, altrimenti systemd la ripresenterebbe all'infinito
        annota "un'altra installazione è in corso"
        rm -f -- "$(cartella_dati_procedura)/avvia-installazione"
        exit 1
    fi
    trap copia_registri_installazione EXIT
    annota "installazione della chat, Liberanos $VERSIONE_LIBERANOS"
    stato inizia "${PASSI[@]}"
    local PASSO
    for PASSO in "${PASSI[@]}"; do
        esegui_passo "$PASSO"
    done
    concludi
    exit 0
}

# il Cruscotto (azioni.sh) include questo file per riusarne le funzioni senza avviare l'installazione
[ "${LIBERANOS_SOLO_FUNZIONI:-0}" = "1" ] || principale "$@"
