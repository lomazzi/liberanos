#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Punto di partenza di Liberanos, da eseguire come root.
#   solo server vuoti, appena creati: dalla riga "user data" del fornitore o dalla console
# Finché il controllo non è superato, sul disco non si scrive nulla: tutto resta in /run (RAM).
#
# uso: avvia.sh [--lingua it|en|fr|de] [--solo-controllo] [--durata MINUTI]

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSIONE_LIBERANOS="$(tr -dc '0-9.' < "$RADICE_PACCHETTO/VERSIONE")"

# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"
# shellcheck source=avvio/sorveglia.sh
source "$RADICE_PACCHETTO/avvio/sorveglia.sh"
# shellcheck source=avvio/certificato.sh
source "$RADICE_PACCHETTO/avvio/certificato.sh"
# shellcheck source=avvio/nginx.sh
source "$RADICE_PACCHETTO/avvio/nginx.sh"
# shellcheck source=avvio/servizio.sh
source "$RADICE_PACCHETTO/avvio/servizio.sh"

SOLO_CONTROLLO=0
DURATA_RAPPORTO=120
CODICE_ACCESSO=""
CODICE_GENERATO=0
DOMINIO_SCELTO=""
PID_RAPPORTO=""
CERTIFICATO_FILE=""
CHIAVE_FILE=""
ULTIMO_ERRORE_CERTIFICATO=""
INDIRIZZO_PROCEDURA=""

leggi_opzioni() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --lingua) LINGUA="${2:-it}"; shift 2 ;;
            --solo-controllo) SOLO_CONTROLLO=1; shift ;;
            --durata) DURATA_RAPPORTO="${2:-120}"; shift 2 ;;
            -h|--aiuto|--help) sed -n '4,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
            *) echo "opzione sconosciuta: $1" >&2; exit 2 ;;
        esac
    done
    if ! [[ "$LINGUA" =~ ^[a-z]{2,3}(-[A-Za-z]{2,4})?$ ]] || [ ! -f "$RADICE_PACCHETTO/lingue/$LINGUA.json" ]; then
        LINGUA="it"
    fi
    case "$DURATA_RAPPORTO" in ''|*[!0-9]*) DURATA_RAPPORTO=120 ;; esac
}

controlla_premesse() {
    if [ "$(id -u)" -ne 0 ]; then
        printf '  %s\n  %s\n' "Serve root: accedere come root e ripetere." "Root is required: log in as root and try again." >&2
        exit 1
    fi
    prepara_programmi
}

prepara_lavoro() {
    # /run è in RAM: se il controllo non passa, al riavvio non resta traccia
    umask 022
    install -d -m 0755 "$CARTELLA_LAVORO" "$CARTELLA_LAVORO/stato" "$CARTELLA_LAVORO/acme/.well-known/acme-challenge"
    exec 9>"$CARTELLA_LAVORO/.serratura"
    if ! flock -n 9; then
        dice_errore avvio.gia_in_corso
        exit 1
    fi
    : > "$CARTELLA_LAVORO/avvio.log"
    chmod 0600 "$CARTELLA_LAVORO/avvio.log"
    rm -f -- "$CARTELLA_LAVORO/stato/procedura.json" "$CARTELLA_LAVORO/modifiche.log"
    annota "Liberanos $VERSIONE_LIBERANOS avviato (lingua $LINGUA)"
    assembla_web "$CARTELLA_LAVORO/web"
}

assembla_web() {
    # le pagine servite: comune, controllo, accesso e i file di lingua con le bandiere aggiunte
    local DESTINAZIONE="$1"
    rm -rf -- "$DESTINAZIONE"
    install -d -m 0755 "$DESTINAZIONE" "$DESTINAZIONE/lingue/bandiere"
    cp -R -- "$RADICE_PACCHETTO/pagina/comune" "$RADICE_PACCHETTO/pagina/controllo" "$RADICE_PACCHETTO/pagina/benvenuto" \
        "$RADICE_PACCHETTO/pagina/accesso" "$RADICE_PACCHETTO/pagina/procedura" "$RADICE_PACCHETTO/pagina/dashboard" "$DESTINAZIONE/"
    cp -- "$RADICE_PACCHETTO"/lingue/*.json "$DESTINAZIONE/lingue/"
    [ -d "$RADICE_PACCHETTO/lingue/bandiere" ] && find "$RADICE_PACCHETTO/lingue/bandiere" -maxdepth 1 -type f -name '*.svg' -exec cp -- {} "$DESTINAZIONE/lingue/bandiere/" \;
    chmod -R a+rX "$DESTINAZIONE"
}

imposta_codice() {
    # riga user data: il codice scelto dall'utente. Altrimenti se ne genera uno.
    if [ -n "${LIBERANOS_CODICE:-}" ] && [ "$(printf '%s' "$LIBERANOS_CODICE" | tr -dc 'A-Za-z0-9' | wc -c)" -ge 10 ]; then
        CODICE_ACCESSO="$LIBERANOS_CODICE"
    else
        CODICE_ACCESSO="$(aiuto_python genera_codice)"
        CODICE_GENERATO=1
    fi
    unset LIBERANOS_CODICE
    printf '%s\n' "$CODICE_ACCESSO" | aiuto_python impronta_codice "$CARTELLA_LAVORO/accesso.json"
}

porta_libera() {
    [ -z "$(ss -Htln "sport = :$1" 2>/dev/null)" ]
}

avvia_rapporto_web() {
    # pagina del rapporto in chiaro sulla 80, solo se libera; si spegne da sola dopo DURATA_RAPPORTO minuti
    porta_libera 80 || return 0
    setsid timeout "$((DURATA_RAPPORTO * 60))" python3 -I "$RADICE_PACCHETTO/servizio/servizio.py" \
        --radice "$CARTELLA_LAVORO/web" --stato "$CARTELLA_LAVORO/stato" --acme "$CARTELLA_LAVORO/acme" \
        --inizio /controllo/ --http 80 >> "$CARTELLA_LAVORO/avvio.log" 2>&1 < /dev/null 9>&- &
    PID_RAPPORTO=$!
    printf '%s\n' "$PID_RAPPORTO" > "$CARTELLA_LAVORO/rapporto.pid"
    sleep 1
    dice avvio.rapporto_browser "indirizzo=http://$(indirizzo_locale)/"
}

ferma_rapporto_web() {
    local PID
    PID="${PID_RAPPORTO:-$(cat "$CARTELLA_LAVORO/rapporto.pid" 2>/dev/null)}"
    ferma_processo "$PID"
    rm -f -- "$CARTELLA_LAVORO/rapporto.pid"
    PID_RAPPORTO=""
}

indirizzo_locale() {
    ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}'
}


# ------------------------------------------------------------------ fine del controllo

fine_bloccata() {
    if [ "$(valore_rapporto modalita)" != "vuoto" ]; then
        dice comune.solo_server_vuoti
    fi
    dice avvio.ripeti "comando=bash $RADICE_PACCHETTO/avvio/avvia.sh"
    if [ -n "$PID_RAPPORTO" ]; then
        dice avvio.rapporto_resta "minuti=$DURATA_RAPPORTO"
    fi
    exit 1
}

salva_programma() {
    # da qui in poi si scrive sul disco: programma, dati, configurazione, registri. Ogni cosa annotata.
    local DESTINAZIONE="$CARTELLA_PROGRAMMA/versioni/$VERSIONE_LIBERANOS"
    dice avvio.salvo_programma
    install -d -m 0755 "$CARTELLA_PROGRAMMA" "$CARTELLA_PROGRAMMA/versioni" "$CARTELLA_DATI" "$CARTELLA_DATI/stato"
    install -d -m 0700 "$CARTELLA_CONFIG" "$CARTELLA_REGISTRI"
    if [ "$RADICE_PACCHETTO" != "$DESTINAZIONE" ]; then
        rm -rf -- "$DESTINAZIONE"
        cp -R -- "$RADICE_PACCHETTO" "$DESTINAZIONE"
    fi
    assembla_web "$DESTINAZIONE/web"
    ln -sfn -- "$DESTINAZIONE" "$CARTELLA_PROGRAMMA/attuale"
    install -m 0644 "$CARTELLA_LAVORO/stato/controllo.json" "$CARTELLA_DATI/stato/controllo.json"
    install -m 0600 "$CARTELLA_LAVORO/accesso.json" "$CARTELLA_CONFIG/accesso.json"
    if [ -f "$CARTELLA_LAVORO/accettazione.json" ]; then
        install -m 0600 "$CARTELLA_LAVORO/accettazione.json" "$CARTELLA_DATI/accettazione.json"
    fi
    PROGRAMMA_SALVATO=1
    touch "$REGISTRO_MODIFICHE"
    chmod 0600 "$REGISTRO_MODIFICHE"
    if [ -f "$CARTELLA_LAVORO/modifiche.log" ]; then
        cat "$CARTELLA_LAVORO/modifiche.log" >> "$REGISTRO_MODIFICHE"
    fi
    registra_modifica cartella "$CARTELLA_PROGRAMMA"
    registra_modifica cartella "$CARTELLA_DATI"
    registra_modifica cartella "$CARTELLA_CONFIG"
    registra_modifica cartella "$CARTELLA_REGISTRI"
    scrivi_ambiente
}

scrivi_ambiente() {
    # ciò che la procedura guidata e l'installazione devono sapere del controllo e delle scelte fatte qui
    python3 -I - "$CARTELLA_LAVORO/stato/controllo.json" "$CARTELLA_DATI/stato/ambiente.json" "$DOMINIO_SCELTO" "$LINGUA" <<'PYTHON'
import json, os, sys
rapporto = json.load(open(sys.argv[1], encoding="utf-8"))
dettagli = rapporto.get("dettagli") or {}
ambiente = {
    "modalita": rapporto.get("modalita", ""), "esito": rapporto.get("esito", ""), "codice": bool(rapporto.get("codice")),
    "indirizzo": dettagli.get("indirizzo", ""), "server_web": dettagli.get("server_web", ""),
    "struttura_nginx": dettagli.get("struttura_nginx", ""), "ipv6_80": bool(dettagli.get("ipv6_80")),
    "dominio": sys.argv[3], "lingua": sys.argv[4],
}
provvisorio = sys.argv[2] + ".tmp"
with open(provvisorio, "w", encoding="utf-8") as file:
    json.dump(ambiente, file)
os.chmod(provvisorio, 0o644)
os.replace(provvisorio, sys.argv[2])
PYTHON
}

errore_certificato() {
    if [ -n "${LIMITE_CERTIFICATO:-}" ]; then
        dice_errore avvio.certificato_limite "quando=$LIMITE_CERTIFICATO"
        dice avvio.certificato_limite_cosa
        scrivi_procedura limite_certificato "" "$LIMITE_CERTIFICATO"
        exit 1
    fi
    dice_errore avvio.certificato_fallito "dettaglio=${ULTIMO_ERRORE_CERTIFICATO:-?}"
    scrivi_procedura errore_certificato "" "${ULTIMO_ERRORE_CERTIFICATO:-}"
    exit 1
}

percorso_certificato_ip() {
    # server senza altri siti web: il servizio prende 80 e 443, certificato Let's Encrypt sull'indirizzo IP
    local INDIRIZZO
    INDIRIZZO="$(valore_rapporto dettagli.indirizzo)"
    con_rotellina avvio.certbot -- installa_certbot || { ULTIMO_ERRORE_CERTIFICATO="certbot"; errore_certificato; }
    prepara_acme
    con_rotellina avvio.servizio -- avvia_servizio chiaro
    scrivi_procedura certificato
    dice avvio.letsencrypt
    con_rotellina avvio.certificato "nome=$INDIRIZZO" -- richiedi_certificato ip "$INDIRIZZO" "systemctl restart $UNITA_PROCEDURA" || errore_certificato
    INDIRIZZO_PROCEDURA="https://$INDIRIZZO/benvenuto/"
    scrivi_procedura pronta "$INDIRIZZO_PROCEDURA"
    con_rotellina avvio.servizio_sicuro -- passa_a_https
}

passa_a_https() {
    # qualche secondo perché la pagina del rapporto legga "pronta" e mostri il pulsante, poi il servizio riparte in https
    sleep 6
    avvia_servizio cifrato
}




annuncia_pronta() {
    dice_titolo avvio.pronta_titolo
    dice avvio.pronta "indirizzo=$INDIRIZZO_PROCEDURA"
    if [ "$CODICE_GENERATO" -eq 1 ]; then
        dice avvio.codice "codice=$CODICE_ACCESSO"
        dice avvio.codice_conservare
    else
        dice avvio.codice_dalla_riga
    fi
    printf '\n'
}


segui_installazione() {
    # chi è davanti al terminale vede anche qui i passi dell'installazione avviata dal browser; Ctrl+C smette di guardare
    interattivo || return 0
    local STATO_FILE="$CARTELLA_DATI/stato/installazione.json" VISTO="" ATTUALE ESITO
    : > "$CARTELLA_LAVORO/segui.visti"
    dice avvio.segui.attesa
    dice avvio.segui.ctrl_c
    trap 'ferma_rotellina; printf "\n"; dice avvio.segui.smesso; exit 0' INT
    avvia_rotellina "$(traduci avvio.segui.rotellina)"
    while :; do
        if [ -f "$STATO_FILE" ]; then
            ATTUALE="$(aiuto_python campo "$STATO_FILE" aggiornato 2>/dev/null)"
            if [ "$ATTUALE" != "$VISTO" ]; then
                VISTO="$ATTUALE"
                ferma_rotellina
                aiuto_python installazione_terminale "$STATO_FILE" "$RADICE_PACCHETTO/lingue" "$LINGUA" "$CARTELLA_LAVORO/segui.visti"
                ESITO="$(aiuto_python campo "$STATO_FILE" stato 2>/dev/null)"
                case "$ESITO" in
                    finita) dice avvio.segui.finita "indirizzo=$(aiuto_python campo "$STATO_FILE" indirizzi.chat)"; break ;;
                    errore) dice_errore avvio.segui.errore; dice avvio.segui.riprova ;;
                esac
                avvia_rotellina "$(aiuto_python installazione_corrente "$STATO_FILE" "$RADICE_PACCHETTO/lingue" "$LINGUA")"
            fi
        fi
        sleep 2
    done
    trap - INT
}

copia_registri() {
    [ "$PROGRAMMA_SALVATO" -eq 1 ] || return 0
    local NOME
    for NOME in avvio.log certbot.log nginx.log programmi.log; do
        [ -f "$CARTELLA_LAVORO/$NOME" ] && cat "$CARTELLA_LAVORO/$NOME" >> "$CARTELLA_REGISTRI/$NOME"
        : > "$CARTELLA_LAVORO/$NOME" 2>/dev/null
    done
    chmod 0600 "$CARTELLA_REGISTRI"/*.log 2>/dev/null
    return 0
}

principale() {
    leggi_opzioni "$@"
    controlla_premesse
    prepara_lavoro
    trap 'ferma_rotellina; copia_registri' EXIT
    dice_titolo avvio.titolo "versione=$VERSIONE_LIBERANOS"
    imposta_codice
    avvia_rapporto_web
    esegui_controllo
    stampa_rapporto

    local ESITO MODALITA
    ESITO="$(valore_rapporto esito)"
    MODALITA="$(valore_rapporto modalita)"
    case "$ESITO" in
        completa|leggera) ;;
        *) fine_bloccata ;;
    esac
    # solo server vuoti: il controllo si è già fermato su tutto il resto, questa è la seconda serratura
    [ "$MODALITA" = "vuoto" ] || fine_bloccata
    if [ "$SOLO_CONTROLLO" -eq 1 ]; then
        dice avvio.solo_controllo_fine
        exit 0
    fi

    salva_programma
    percorso_certificato_ip
    attiva_rinnovo
    installa_esecutore
    annuncia_pronta
    segui_installazione
    exit 0
}

principale "$@"
