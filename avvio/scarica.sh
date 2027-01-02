#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Scarica il rilascio, ne verifica la firma e lo avvia. Nulla viene eseguito prima della verifica.
# La riga di avvio controlla a sua volta l'impronta di questo file: la catena è riga -> scarica.sh -> chiave -> rilascio.
# uso (come root): bash scarica.sh [opzioni di avvia.sh]

set -euo pipefail
export LC_ALL=C

REPOSITORY="lomazzi/liberanos"
VERSIONE="0.5.0"
ORIGINE="${LIBERANOS_ORIGINE:-https://github.com/$REPOSITORY/releases/download/v$VERSIONE}"
CARTELLA="/run/liberanos"

read -r -d '' CHIAVE_PUBBLICA <<'CHIAVE' || true
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAyj5einFluHVArZo/1gvJE+vTc0L9FCpW3T4PPXmxm9U=
-----END PUBLIC KEY-----
CHIAVE

messaggio() {
    # prima di avere il pacchetto non ci sono i file di lingua: due lingue bastano per dire cosa non va
    printf '  %s\n  %s\n' "$1" "$2" >&2
}

controlla() {
    [ "$(id -u)" -eq 0 ] || { messaggio "Serve root: accedere come root e ripetere." "Root is required: log in as root and try again."; exit 1; }
    case "$REPOSITORY$CHIAVE_PUBBLICA" in
        *__*) messaggio "Questo scarica.sh non è un rilascio firmato (repository o chiave mancanti)." "This scarica.sh is not a signed release (repository or key missing)."; exit 1 ;;
    esac
    prepara_programmi
}

prepara_programmi() {
    # ciò che serve per scaricare e verificare, se manca, si installa: chi parte non deve sapere cosa sia openssl
    local VOCE MANCANTI="" PID GIRO=0 FOTOGRAMMI='|/-\' INIZIO
    for VOCE in curl:curl openssl:openssl tar:tar sha256sum:coreutils python3:python3; do
        command -v "${VOCE%%:*}" >/dev/null 2>&1 || MANCANTI="$MANCANTI ${VOCE#*:}"
    done
    [ -f /etc/ssl/certs/ca-certificates.crt ] || MANCANTI="$MANCANTI ca-certificates"
    MANCANTI="${MANCANTI# }"
    [ -n "$MANCANTI" ] || return 0
    command -v apt-get >/dev/null 2>&1 || { messaggio "Mancano $MANCANTI e questo sistema non usa apt: servono Ubuntu o Debian." "Missing $MANCANTI and this system has no apt: Ubuntu or Debian is required."; exit 1; }
    messaggio "Installo i programmi di base che mancano: $MANCANTI" "Installing the missing basic programs: $MANCANTI"
    install -d -m 0700 "$CARTELLA"
    # shellcheck disable=SC2086
    ( DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 update -q && \
      DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 install -y -q --no-install-recommends $MANCANTI ) >> "$CARTELLA/programmi.log" 2>&1 &
    PID=$!
    INIZIO="$(date +%s)"
    while kill -0 "$PID" 2>/dev/null; do
        if [ -t 2 ]; then
            printf '\r  %s apt-get (%s s)\033[K' "${FOTOGRAMMI:$((GIRO % 4)):1}" "$(( $(date +%s) - INIZIO ))" >&2
            GIRO=$((GIRO + 1))
        fi
        sleep 0.2
    done
    [ -t 2 ] && printf '\r\033[K' >&2
    wait "$PID" || { messaggio "Installazione non riuscita: vedere $CARTELLA/programmi.log" "Installation failed: see $CARTELLA/programmi.log"; exit 1; }
    messaggio "[OK ] $MANCANTI" ""
}

scarica() {
    # solo https; file:// è ammesso solo se chi avvia indica un'origine propria (prove, copie locali). La firma resta obbligatoria.
    local PROTOCOLLI="=https" NOME
    [ -z "${LIBERANOS_ORIGINE:-}" ] || PROTOCOLLI="=https,file"
    rm -rf -- "$CARTELLA/scaricato"
    install -d -m 0700 "$CARTELLA" "$CARTELLA/scaricato"
    for NOME in "liberanos-$VERSIONE.tar.gz" SHA256SUMS SHA256SUMS.sig; do
        curl -fsSL --proto "$PROTOCOLLI" --retry 3 --max-time 300 -o "$CARTELLA/scaricato/$NOME" "$ORIGINE/$NOME" || {
            messaggio "Download non riuscito: $ORIGINE/$NOME" "Download failed: $ORIGINE/$NOME"; exit 1; }
    done
}

verifica() {
    local CHIAVE_FILE="$CARTELLA/scaricato/chiave.pem"
    printf '%s\n' "$CHIAVE_PUBBLICA" > "$CHIAVE_FILE"
    if ! openssl pkeyutl -verify -pubin -inkey "$CHIAVE_FILE" -rawin -in "$CARTELLA/scaricato/SHA256SUMS" \
        -sigfile "$CARTELLA/scaricato/SHA256SUMS.sig" >/dev/null 2>&1; then
        messaggio "FIRMA NON VALIDA: il rilascio non viene usato." "INVALID SIGNATURE: the release will not be used."
        exit 1
    fi
    if ! (cd "$CARTELLA/scaricato" && grep -E "  liberanos-$VERSIONE\.tar\.gz\$" SHA256SUMS | sha256sum -c --quiet -); then
        messaggio "Impronta del pacchetto non corrispondente: il rilascio non viene usato." "Package checksum mismatch: the release will not be used."
        exit 1
    fi
}

estrai_e_avvia() {
    rm -rf -- "$CARTELLA/pacchetto" "$CARTELLA/liberanos-$VERSIONE"
    tar -xzf "$CARTELLA/scaricato/liberanos-$VERSIONE.tar.gz" --no-same-owner --no-same-permissions -C "$CARTELLA"
    mv -- "$CARTELLA/liberanos-$VERSIONE" "$CARTELLA/pacchetto"
    rm -rf -- "$CARTELLA/scaricato"
    exec bash "$CARTELLA/pacchetto/avvio/avvia.sh" "$@"
}

controlla
scarica
verifica
estrai_e_avvia "$@"
