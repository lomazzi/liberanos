# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Funzioni comuni, incluse da avvia.sh con "source". Non si esegue da solo.
# shellcheck shell=bash

readonly CARTELLA_LAVORO="/run/liberanos"
readonly CARTELLA_PROGRAMMA="/opt/liberanos"
readonly CARTELLA_DATI="/var/lib/liberanos"
readonly CARTELLA_CONFIG="/etc/liberanos"
readonly CARTELLA_REGISTRI="/var/log/liberanos"
readonly REGISTRO_MODIFICHE="$CARTELLA_DATI/modifiche.log"
readonly UNITA_PROCEDURA="liberanos-procedura"

LINGUA="${LIBERANOS_LINGUA:-it}"
PROGRAMMA_SALVATO=0
ROTELLINA_PID=""

# programma -> pacchetto che lo contiene (Debian e Ubuntu)
readonly PROGRAMMI_DI_BASE="python3:python3 curl:curl openssl:openssl ss:iproute2 ip:iproute2 flock:util-linux setsid:util-linux timeout:coreutils awk:gawk tar:tar"
readonly ATTESA_APT="-o DPkg::Lock::Timeout=600"

programmi_mancanti() {
    # stampa i pacchetti da installare; niente python qui, perché python stesso può mancare
    local VOCE PROGRAMMA PACCHETTO MANCANTI=""
    for VOCE in $PROGRAMMI_DI_BASE; do
        PROGRAMMA="${VOCE%%:*}"
        PACCHETTO="${VOCE#*:}"
        if ! command -v "$PROGRAMMA" >/dev/null 2>&1 && [[ " $MANCANTI " != *" $PACCHETTO "* ]]; then
            MANCANTI="$MANCANTI $PACCHETTO"
        fi
    done
    [ -f /etc/ssl/certs/ca-certificates.crt ] || MANCANTI="$MANCANTI ca-certificates"
    if command -v python3 >/dev/null 2>&1 && ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
        MANCANTI="$MANCANTI python3"
    fi
    printf '%s' "${MANCANTI# }"
}

prepara_programmi() {
    # chi parte da un server nudo non deve sapere cosa sia curl o python: ciò che manca si installa qui, con l'attesa visibile.
    # Messaggi in due lingue scritti a mano: le traduzioni passano da python, che potrebbe essere proprio tra i mancanti.
    local MANCANTI REGISTRO="$CARTELLA_LAVORO/programmi.log" PID GIRO=0 FOTOGRAMMI='|/-\' INIZIO
    MANCANTI="$(programmi_mancanti)"
    [ -n "$MANCANTI" ] || return 0
    install -d -m 0755 "$CARTELLA_LAVORO"
    if ! command -v apt-get >/dev/null 2>&1; then
        printf '  %s\n  %s\n' "Mancano programmi di base ($MANCANTI) e questo sistema non usa apt: servono Ubuntu o Debian." \
            "Basic programs are missing ($MANCANTI) and this system has no apt: Ubuntu or Debian is required." >&2
        exit 1
    fi
    printf '\n  %s\n  %s\n' "Installo i programmi di base che mancano: $MANCANTI" "Installing the missing basic programs: $MANCANTI"
    printf '  %s\n' "(se il server è appena nato può aspettare che finiscano gli aggiornamenti automatici / a new server may wait for automatic updates)"
    # shellcheck disable=SC2086
    ( DEBIAN_FRONTEND=noninteractive apt-get $ATTESA_APT update -q && \
      DEBIAN_FRONTEND=noninteractive apt-get $ATTESA_APT install -y -q --no-install-recommends $MANCANTI ) >> "$REGISTRO" 2>&1 9>&- &
    PID=$!
    INIZIO="$(date +%s)"
    while kill -0 "$PID" 2>/dev/null; do
        if [ -t 1 ]; then
            riga_rotellina "${FOTOGRAMMI:$((GIRO % 4)):1}" "apt-get" "$(( $(date +%s) - INIZIO ))"
            GIRO=$((GIRO + 1))
        fi
        sleep 0.2
    done
    if ! wait "$PID"; then
        [ -t 1 ] && printf '\r\033[K'
        printf '  [ X ] %s\n        %s\n' "Installazione dei programmi di base non riuscita / Installing the basic programs failed" "$(tail -2 "$REGISTRO" | tr '\n' ' ')" >&2
        exit 1
    fi
    [ -t 1 ] && printf '\r\033[K'
    printf '  [OK ] %s\n' "$MANCANTI"
    # volutamente non annotati per il disinstallatore: togliere python3 o curl da un sistema porta via mezzo sistema
    printf '%s programmi di base installati: %s\n' "$(date '+%d/%m/%Y %H:%M:%S')" "$MANCANTI" >> "$REGISTRO"
}

aiuto_python() {
    python3 -I "$RADICE_PACCHETTO/avvio/aiuti.py" "$@"
}

traduci() {
    aiuto_python traduci "$RADICE_PACCHETTO/lingue" "$LINGUA" "$@"
}

dice() {
    # una riga per chi guarda il terminale, nella sua lingua
    printf '  %s\n' "$(traduci "$@")"
}

dice_errore() {
    ferma_rotellina
    local ROSSO="" NORMALE=""
    if [ -t 1 ]; then
        ROSSO=$'\033[1;31m'
        NORMALE=$'\033[0m'
    fi
    printf '  %s%s%s\n' "$ROSSO" "$(traduci "$@")" "$NORMALE" >&2
}

dice_titolo() {
    printf '\n  %s\n  %s\n' "$(traduci "$@")" "------------------------------------------------------------"
}

annota() {
    # registro tecnico della procedura: prima in RAM, poi su disco quando si comincia a installare
    printf '%s %s\n' "$(date '+%d/%m/%Y %H:%M:%S')" "$*" >> "$CARTELLA_LAVORO/avvio.log" 2>/dev/null
    return 0
}

registra_modifica() {
    # ogni cosa toccata sul server finisce qui: è la lista che il disinstallatore ripercorre a ritroso
    local TIPO="$1" OGGETTO="$2"
    annota "modifica $TIPO $OGGETTO"
    if [ "$PROGRAMMA_SALVATO" -eq 1 ]; then
        printf '%s|%s|%s\n' "$(date +%s)" "$TIPO" "$OGGETTO" >> "$REGISTRO_MODIFICHE"
    else
        printf '%s|%s|%s\n' "$(date +%s)" "$TIPO" "$OGGETTO" >> "$CARTELLA_LAVORO/modifiche.log"
    fi
}

interattivo() {
    [ -t 0 ] && [ -t 1 ]
}

systemd_attivo() {
    [ -d /run/systemd/system ]
}

valore_rapporto() {
    aiuto_python campo "$CARTELLA_LAVORO/stato/controllo.json" "$1"
}

scrivi_procedura() {
    # stato della prosecuzione per la pagina del rapporto: fase e, alla fine, l'indirizzo sicuro
    local FASE="$1" INDIRIZZO="${2:-}" DETTAGLIO="${3:-}" CARTELLA_STATO
    CARTELLA_STATO="$(cartella_stato_attuale)"
    python3 -I - "$CARTELLA_STATO/procedura.json" "$FASE" "$INDIRIZZO" "$DETTAGLIO" <<'PYTHON'
import json, os, sys
destinazione, fase, indirizzo, dettaglio = sys.argv[1:5]
provvisorio = destinazione + ".tmp"
with open(provvisorio, "w", encoding="utf-8") as file:
    json.dump({"fase": fase, "indirizzo": indirizzo, "dettaglio": dettaglio[:200]}, file)
os.chmod(provvisorio, 0o644)
os.replace(provvisorio, destinazione)
PYTHON
    scrivi_stato_web "$FASE" "$INDIRIZZO" "$DETTAGLIO"
}

cartella_stato_attuale() {
    if [ "$PROGRAMMA_SALVATO" -eq 1 ]; then
        printf '%s' "$CARTELLA_DATI/stato"
    else
        printf '%s' "$CARTELLA_LAVORO/stato"
    fi
}

scrivi_stato_web() {
    # nella modalità cartella web la pagina PHP legge da qui come procede il lavoro
    [ -n "${CARTELLA_WEB:-}" ] || return 0
    local FASE="$1" INDIRIZZO="${2:-}" DETTAGLIO="${3:-}"
    python3 -I - "$FASE" "$INDIRIZZO" "$DETTAGLIO" "$CARTELLA_LAVORO/stato" <<'PYTHON' | aiuto_python web_scrivi "$CARTELLA_WEB" "$GETTONE" stato.json || true
import json, os, sys, time
fase, indirizzo, dettaglio, cartella = sys.argv[1:5]
dati = {"fase": fase, "indirizzo": indirizzo, "dettaglio": dettaglio[:200], "quando": int(time.time())}
for nome in ("controllo.json", "avanzamento.json", "modifiche.json"):
    try:
        with open(os.path.join(cartella, nome), encoding="utf-8") as file:
            dati[nome.split(".")[0]] = json.load(file)
    except (OSError, ValueError):
        pass
print(json.dumps(dati, ensure_ascii=False))
PYTHON
}

ferma_processo() {
    local PID="${1:-}"
    [ -n "$PID" ] || return 0
    kill -TERM -- "-$PID" 2>/dev/null || kill -TERM "$PID" 2>/dev/null
    sleep 1
    kill -KILL -- "-$PID" 2>/dev/null
    return 0
}

riga_rotellina() {
    # $1 fotogramma, $2 testo, $3 secondi; su un terminale stretto il testo si accorcia: una riga che va a capo
    # non torna più indietro con \r e la rotellina scenderebbe di una riga a ogni giro
    local LC_ALL=C.UTF-8 COLONNE CODA="(${3} s)" MASSIMO TESTO="$2"
    COLONNE="$(stty size < /dev/tty 2>/dev/null | cut -d' ' -f2)"
    [[ "$COLONNE" =~ ^[0-9]+$ ]] || COLONNE=80
    MASSIMO=$(( COLONNE - 6 - ${#CODA} ))
    [ "$MASSIMO" -ge 10 ] || MASSIMO=10
    [ "${#TESTO}" -le "$MASSIMO" ] || TESTO="${TESTO:0:$((MASSIMO - 1))}…"
    printf '\r  %s %s %s\033[K' "$1" "$TESTO" "$CODA"
}

avvia_rotellina() {
    # | / - \ come ai tempi del DOS: gira finché si aspetta, con i secondi trascorsi accanto.
    # Senza terminale (riga user data, registri) si stampa solo il testo, una volta.
    local TESTO="$1"
    ferma_rotellina
    if ! [ -t 1 ]; then
        printf '  %s\n' "$TESTO"
        return 0
    fi
    (
        trap 'exit 0' TERM
        FOTOGRAMMI='|/-\'
        GIRO=0
        INIZIO="$(date +%s)"
        while :; do
            riga_rotellina "${FOTOGRAMMI:$((GIRO % 4)):1}" "$TESTO" "$(( $(date +%s) - INIZIO ))"
            GIRO=$((GIRO + 1))
            sleep 0.15
        done
    ) 9>&- &
    ROTELLINA_PID=$!
}

ferma_rotellina() {
    [ -n "${ROTELLINA_PID:-}" ] || return 0
    kill "$ROTELLINA_PID" 2>/dev/null
    wait "$ROTELLINA_PID" 2>/dev/null
    ROTELLINA_PID=""
    printf '\r\033[K'
}

con_rotellina() {
    # uso: con_rotellina CHIAVE [chiave=valore...] -- comando argomenti
    # il comando gira in primo piano (le variabili che imposta restano); la rotellina gira a parte
    local CHIAVE="$1" PARAMETRI=() TESTO ESITO
    shift
    while [ $# -gt 0 ] && [ "$1" != "--" ]; do
        PARAMETRI+=("$1")
        shift
    done
    shift
    TESTO="$(traduci "$CHIAVE" "${PARAMETRI[@]}")"
    avvia_rotellina "$TESTO"
    "$@"
    ESITO=$?
    ferma_rotellina
    if [ -t 1 ]; then
        TESTO="${TESTO%…}"
        if [ "$ESITO" -eq 0 ]; then
            printf '  [OK ] %s\n' "$TESTO"
        else
            printf '  [ X ] %s\n' "$TESTO"
        fi
    fi
    return "$ESITO"
}
