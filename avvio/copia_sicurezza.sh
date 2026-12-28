#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Copia di sicurezza della chat: MongoDB (conversazioni, account, personalità), documenti indicizzati
# (pgvector, se attivi), file caricati e immagini, configurazione e chiavi. Un solo .tar.gz in /var/lib/liberanos/salvataggi.
# Si tengono le ultime 7 copie automatiche e le ultime 10 fatte a mano.
#
# uso (come root): bash /opt/liberanos/attuale/avvio/copia_sicurezza.sh [--automatica] [--cruscotto FILE_STATO]

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"

readonly CARTELLA_CHAT="$CARTELLA_PROGRAMMA/chat"
readonly CARTELLA_COPIE="$CARTELLA_DATI/salvataggi"
STATO_FILE=""
AUTOMATICA=0
LAVORO=""

sotto() {
    [ -n "$STATO_FILE" ] || return 0
    aiuto_python installazione "$STATO_FILE" sotto "${LIBERANOS_STATO_PASSO:-copia}" "$@" || true
}

valore_env() {
    grep -m1 "^$1=" "$CARTELLA_CHAT/.env" 2>/dev/null | cut -d= -f2-
}

megabyte() {
    du -sm "$1" 2>/dev/null | cut -f1
}

ferma() {
    printf '%s\n' "$1" >&2
    [ -n "$LAVORO" ] && rm -rf -- "$LAVORO"
    exit 1
}

leggi_opzioni() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --automatica) AUTOMATICA=1; shift ;;
            --cruscotto) STATO_FILE="${2:-}"; shift 2 ;;
            *) echo "opzione sconosciuta: $1" >&2; exit 2 ;;
        esac
    done
}

principale() {
    leggi_opzioni "$@"
    [ "$(id -u)" -eq 0 ] || ferma "serve root"
    [ -f "$CARTELLA_CHAT/.env" ] || ferma "chat non installata"
    local GRUPPO NOME FINALE LIBERO SERVE CREATA
    GRUPPO="$(getent group liberanos-copie | cut -d: -f3)"
    install -d -m 0750 "$CARTELLA_COPIE"
    [ -n "$GRUPPO" ] && chown "root:$GRUPPO" "$CARTELLA_COPIE"
    sotto mongo attesa installa.sotto.nome nome=MongoDB
    sotto vettori attesa installa.sotto.nome nome=pgvector
    sotto file attesa installa.sotto.copia_file
    sotto archivio attesa installa.sotto.copia_archivio
    # spazio: almeno il doppio dei dati attuali più un margine
    SERVE=$(( $(megabyte "$CARTELLA_CHAT/dati") * 2 + 1024 ))
    LIBERO="$(df --output=avail -BM "$CARTELLA_DATI" | tail -1 | tr -dc '0-9')"
    if [ "${LIBERO:-0}" -lt "$SERVE" ]; then
        # 3 = spazio; le due cifre su stdout per chi chiama (il Cruscotto le mostra)
        printf 'spazio insufficiente: servono %s MB, liberi %s MB\n' "$SERVE" "${LIBERO:-0}" >&2
        printf 'spazio %s %s\n' "$SERVE" "${LIBERO:-0}"
        exit 3
    fi
    LAVORO="$(mktemp -d /var/tmp/liberanos-copia.XXXXXX)"
    chmod 0700 "$LAVORO"

    sotto mongo in_corso installa.sotto.nome nome=MongoDB
    # la password va in un file di configurazione temporaneo dentro il container (printf è interno alla shell): mai tra gli argomenti
    docker exec liberanos-mongo sh -c 'umask 077; F=/tmp/.liberanos-mongo.yaml
        printf "password: \"%s\"\n" "$MONGO_INITDB_ROOT_PASSWORD" > "$F"
        mongodump --quiet --archive --gzip --db LibreChat --config "$F" -u "$MONGO_INITDB_ROOT_USERNAME" --authenticationDatabase admin
        E=$?; rm -f "$F"; exit $E' > "$LAVORO/mongo.archive.gz" \
        || ferma "mongodump non riuscito"
    sotto mongo fatto installa.sotto.nome nome=MongoDB nota=installa.sotto.megabyte "fatti=$(megabyte "$LAVORO/mongo.archive.gz")" "totale=$(megabyte "$LAVORO/mongo.archive.gz")"

    if [ "$(docker inspect -f '{{.State.Running}}' liberanos-vectordb 2>/dev/null)" = "true" ]; then
        sotto vettori in_corso installa.sotto.nome nome=pgvector
        docker exec liberanos-vectordb pg_dump -U "$(valore_env LIBERANOS_PG_UTENTE)" liberanos | gzip > "$LAVORO/vettori.sql.gz" \
            || ferma "pg_dump non riuscito"
        sotto vettori fatto installa.sotto.nome nome=pgvector
    else
        sotto vettori saltato installa.sotto.nome nome=pgvector
    fi

    sotto file in_corso installa.sotto.copia_file
    tar -C / --ignore-failed-read -cf "$LAVORO/file.tar" \
        "${CARTELLA_CHAT#/}/.env" "${CARTELLA_CHAT#/}/librechat.yaml" "${CARTELLA_CHAT#/}/docker-compose.yml" \
        "${CARTELLA_CHAT#/}/prezzi.json" "${CARTELLA_CHAT#/}/marchio" "${CARTELLA_CHAT#/}/dati/immagini" \
        "${CARTELLA_CHAT#/}/dati/upload" "${CARTELLA_CHAT#/}/dati/skill" "${CARTELLA_CHAT#/}/codice/segreti" \
        "${CARTELLA_CHAT#/}/guardrail" \
        "${CARTELLA_CONFIG#/}" 2>> "$LAVORO/avvisi.txt" || ferma "archivio dei file non riuscito"
    sotto file fatto installa.sotto.copia_file nota=installa.sotto.megabyte "fatti=$(megabyte "$LAVORO/file.tar")" "totale=$(megabyte "$LAVORO/file.tar")"

    printf '{"versione": "%s", "quando": %s, "librechat": "%s"}\n' "$(tr -dc '0-9.' < "$RADICE_PACCHETTO/VERSIONE")" "$(date +%s)" \
        "$(docker inspect -f '{{.Config.Image}}' liberanos-api 2>/dev/null)" > "$LAVORO/manifesto.json"
    sotto archivio in_corso installa.sotto.copia_archivio
    NOME="liberanos-copia-$(date +%Y%m%d-%H%M%S)$([ "$AUTOMATICA" -eq 1 ] && echo -auto).tar.gz"
    FINALE="$CARTELLA_COPIE/.$NOME.parziale"
    local CONTENUTI=(manifesto.json mongo.archive.gz file.tar)
    [ -f "$LAVORO/vettori.sql.gz" ] && CONTENUTI+=(vettori.sql.gz)
    tar -C "$LAVORO" -czf "$FINALE" "${CONTENUTI[@]}" || ferma "compressione non riuscita"
    chmod 0640 "$FINALE"
    [ -n "$GRUPPO" ] && chown "root:$GRUPPO" "$FINALE"
    mv -f -- "$FINALE" "$CARTELLA_COPIE/$NOME"
    CREATA="$CARTELLA_COPIE/$NOME"
    sotto archivio fatto installa.sotto.copia_archivio nota=installa.sotto.megabyte "fatti=$(megabyte "$CARTELLA_COPIE/$NOME")" "totale=$(megabyte "$CARTELLA_COPIE/$NOME")"
    rm -rf -- "$LAVORO"
    LAVORO=""

    # le più vecchie se ne vanno: 7 automatiche, 10 a mano
    find "$CARTELLA_COPIE" -maxdepth 1 -name 'liberanos-copia-*-auto.tar.gz' -printf '%f\n' | sort -r | tail -n +8 \
        | while read -r NOME; do rm -f -- "$CARTELLA_COPIE/$NOME"; done
    find "$CARTELLA_COPIE" -maxdepth 1 -name 'liberanos-copia-*.tar.gz' ! -name '*-auto.tar.gz' -printf '%f\n' | sort -r | tail -n +11 \
        | while read -r NOME; do rm -f -- "$CARTELLA_COPIE/$NOME"; done
    printf '%s\n' "$CREATA"
}

principale "$@"
