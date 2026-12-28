#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Annulla le modifiche annotate in /var/lib/liberanos/modifiche.log, dall'ultima alla prima.
# Tocca solo ciò che Liberanos ha creato: i file nginx degli altri siti, Docker e i pacchetti preesistenti restano dove sono.
# uso (come root): bash /opt/liberanos/attuale/avvio/disinstalla.sh [--lingua it|en|fr|de] [--si]

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -z "${LIBERANOS_COPIA_DISINSTALLA:-}" ]; then
    # il programma vive in /opt/liberanos, che sta per essere tolta: si lavora da una copia temporanea
    COPIA="$(mktemp -d)"
    cp -R -- "$RADICE_PACCHETTO/avvio" "$RADICE_PACCHETTO/lingue" "$COPIA/"
    LIBERANOS_COPIA_DISINSTALLA="$COPIA" exec bash "$COPIA/avvio/disinstalla.sh" "$@"
fi
trap 'rm -rf -- "$LIBERANOS_COPIA_DISINSTALLA"' EXIT
# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"

SENZA_DOMANDE=0
NGINX_TOCCATO=0
PACCHETTI=()
readonly CARTELLE_AMMESSE=" /opt/liberanos /var/lib/liberanos /etc/liberanos /var/log/liberanos /opt/liberanos/certbot /opt/liberanos/chat /var/lib/private/liberanos-procedura "
readonly FILE_AMMESSI=" /etc/sysctl.d/90-liberanos.conf /etc/fail2ban/jail.d/liberanos.conf /etc/docker/daemon.json /etc/apt/keyrings/liberanos-docker.asc /etc/apt/sources.list.d/liberanos-docker.list "

leggi_opzioni() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --lingua) LINGUA="${2:-it}"; shift 2 ;;
            --si) SENZA_DOMANDE=1; shift ;;
            *) echo "opzione sconosciuta: $1" >&2; exit 2 ;;
        esac
    done
    [ -f "$RADICE_PACCHETTO/lingue/$LINGUA.json" ] || LINGUA="it"
}

conferma() {
    # $1 = chiave della domanda; con --si si risponde sì senza chiedere
    local RISPOSTA VOCE
    [ "$SENZA_DOMANDE" -eq 1 ] && return 0
    interattivo || return 1
    read -r -p "  $(traduci "$1") " RISPOSTA < /dev/tty
    RISPOSTA="$(printf '%s' "$RISPOSTA" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
    IFS=',' read -r -a VOCI <<< "$(traduci consenso.risposte_si)"
    for VOCE in "${VOCI[@]}"; do
        [ -n "$RISPOSTA" ] && [ "$RISPOSTA" = "$VOCE" ] && return 0
    done
    return 1
}

ferma_servizi() {
    # prima si spegne tutto ciò che è di Liberanos, poi si tolgono i file
    if systemd_attivo; then
        systemctl disable --now liberanos-esegui.path liberanos-azioni.path liberanos-stato.timer liberanos-copia.timer \
            liberanos-rinnovo.timer liberanos-procedura.service >/dev/null 2>&1
        systemctl stop liberanos-esegui.service liberanos-azioni.service liberanos-stato.service liberanos-copia.service >/dev/null 2>&1
    fi
    if [ -f /opt/liberanos/chat/docker-compose.yml ] && command -v docker >/dev/null 2>&1; then
        # la chat: container, volumi e immagini. Le conversazioni se ne vanno con lei.
        dice disinstalla.chat
        (cd /opt/liberanos/chat && docker compose --profile codice down -v --rmi all --remove-orphans) >/dev/null 2>&1
        local PUNTO
        for PUNTO in /var/tmp/liberanos-pkgs.*/immagine; do
            [ -d "$PUNTO" ] && mountpoint -q "$PUNTO" && umount "$PUNTO"
        done
        rm -rf /var/tmp/liberanos-pkgs.*
    fi
    ferma_processo "$(cat /run/liberanos/servizio.pid 2>/dev/null)"
    ferma_processo "$(cat /run/liberanos/rapporto.pid 2>/dev/null)"
}

annulla_voce() {
    local TIPO="$1" OGGETTO="$2"
    case "$TIPO" in
        file|collegamento)
            case "$OGGETTO" in
                /etc/nginx/sites-available/liberanos-*|/etc/nginx/sites-enabled/liberanos-*|/etc/nginx/conf.d/liberanos-*)
                    rm -f -- "$OGGETTO" && NGINX_TOCCATO=1 ;;
                /etc/systemd/system/liberanos-*)
                    rm -f -- "$OGGETTO" ;;
                /var/lib/liberanos-procedura)
                    [ -L "$OGGETTO" ] && rm -f -- "$OGGETTO" ;;
                *)
                    if [[ "$FILE_AMMESSI" == *" $OGGETTO "* ]]; then
                        rm -f -- "$OGGETTO"
                    else
                        dice disinstalla.ignorato "oggetto=$OGGETTO"
                        return 0
                    fi ;;
            esac
            dice disinstalla.rimosso "oggetto=$OGGETTO" ;;
        swap)
            if [ "$OGGETTO" = "/swapfile-liberanos" ]; then
                swapoff "$OGGETTO" 2>/dev/null
                sed -i '\|^/swapfile-liberanos |d' /etc/fstab
                rm -f -- "$OGGETTO"
                dice disinstalla.rimosso "oggetto=$OGGETTO"
            fi ;;
        spostato)
            # un file messo da parte (il sito predefinito di nginx): torna dov'era, se il posto è libero
            local ORIGINALE="${OGGETTO%%>*}" COPIA_SALVATA="${OGGETTO#*>}"
            if [ "$ORIGINALE" = "/etc/nginx/sites-enabled/default" ] && { [ -e "$COPIA_SALVATA" ] || [ -L "$COPIA_SALVATA" ]; }; then
                if [ ! -e "$ORIGINALE" ] && [ ! -L "$ORIGINALE" ] && [ -d "$(dirname "$ORIGINALE")" ]; then
                    mv -- "$COPIA_SALVATA" "$ORIGINALE" && NGINX_TOCCATO=1
                    dice disinstalla.ripristinato "oggetto=$ORIGINALE"
                fi
            fi ;;
        cartella)
            if [[ "$CARTELLE_AMMESSE" == *" $OGGETTO "* ]]; then
                rm -rf --one-file-system -- "$OGGETTO"
                dice disinstalla.rimosso "oggetto=$OGGETTO"
            else
                dice disinstalla.ignorato "oggetto=$OGGETTO"
            fi ;;
        gruppo)
            [ "$OGGETTO" = "liberanos-copie" ] && groupdel liberanos-copie 2>/dev/null && dice disinstalla.rimosso "oggetto=$OGGETTO" ;;
        utente)
            # l'utente del Guardrail (con il suo gruppo): solo lui, mai un altro nome
            if [ "$OGGETTO" = "liberanos-guardrail" ] && getent passwd liberanos-guardrail >/dev/null 2>&1; then
                userdel liberanos-guardrail 2>/dev/null
                getent group liberanos-guardrail >/dev/null 2>&1 && groupdel liberanos-guardrail 2>/dev/null
                dice disinstalla.rimosso "oggetto=$OGGETTO"
            fi ;;
        pacchetto)
            [[ " ${PACCHETTI[*]} " == *" $OGGETTO "* ]] || PACCHETTI+=("$OGGETTO") ;;
        certificato)
            ;;
        *)
            dice disinstalla.ignorato "oggetto=$TIPO $OGGETTO" ;;
    esac
}

principale() {
    leggi_opzioni "$@"
    if [ "$(id -u)" -ne 0 ]; then
        dice_errore avvio.serve_root
        exit 1
    fi
    if [ ! -f "$REGISTRO_MODIFICHE" ]; then
        dice_errore disinstalla.nessun_registro
        exit 1
    fi
    dice_titolo disinstalla.titolo
    conferma disinstalla.domanda || { dice disinstalla.annullato; exit 1; }
    local REGISTRO_COPIA TIPO OGGETTO
    REGISTRO_COPIA="$(mktemp)"
    cp -- "$REGISTRO_MODIFICHE" "$REGISTRO_COPIA"
    ferma_servizi
    while IFS='|' read -r _ TIPO OGGETTO; do
        [ -n "$TIPO" ] && annulla_voce "$TIPO" "$OGGETTO"
    done < <(tac "$REGISTRO_COPIA")
    rm -f -- "$REGISTRO_COPIA"
    systemd_attivo && systemctl daemon-reload
    if [ "$NGINX_TOCCATO" -eq 1 ]; then
        if nginx -t >/dev/null 2>&1; then
            if systemd_attivo && systemctl is-active --quiet nginx; then systemctl reload nginx; else nginx -s reload; fi
            dice disinstalla.nginx_ok
        else
            dice_errore disinstalla.nginx_errore
        fi
    fi
    if [ "${#PACCHETTI[@]}" -gt 0 ]; then
        dice disinstalla.pacchetti "elenco=${PACCHETTI[*]}"
        if conferma disinstalla.domanda_pacchetti; then
            DEBIAN_FRONTEND=noninteractive apt-get remove -y -q "${PACCHETTI[@]}" >/dev/null 2>&1 && dice disinstalla.pacchetti_rimossi
        fi
    fi
    rm -rf -- "$CARTELLA_LAVORO"
    dice disinstalla.fatto
}

principale "$@"
