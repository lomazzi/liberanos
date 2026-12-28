#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Riporta la chat allo stato di una copia di sicurezza. Si fa dal terminale, di proposito: sostituisce
# conversazioni, account e configurazione con quelli della copia, e chi lo fa deve vederlo accadere.
#
# uso (come root): bash /opt/liberanos/attuale/avvio/ripristina.sh /var/lib/liberanos/salvataggi/NOME.tar.gz [--si]

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"
readonly REGISTRO_RIPRISTINO="$CARTELLA_REGISTRI/ripristino.log"

readonly CARTELLA_CHAT="$CARTELLA_PROGRAMMA/chat"
ARCHIVIO=""
SENZA_DOMANDE=0
LAVORO=""

valore_env() {
    grep -m1 "^$1=" "$CARTELLA_CHAT/.env" 2>/dev/null | cut -d= -f2-
}

ripristina_mongo() {
    # come per la copia: la password va in un file temporaneo dentro il container, mai tra gli argomenti
    docker exec -i liberanos-mongo sh -c 'umask 077; F=/tmp/.liberanos-mongo.yaml
        printf "password: \"%s\"\n" "$MONGO_INITDB_ROOT_PASSWORD" > "$F"
        mongorestore --quiet --archive --gzip --drop --nsInclude "LibreChat.*" --config "$F" -u "$MONGO_INITDB_ROOT_USERNAME" --authenticationDatabase admin
        E=$?; rm -f "$F"; exit $E' < "$LAVORO/mongo.archive.gz" >> "$REGISTRO_RIPRISTINO" 2>&1
}

ripristina_vettori() {
    local UTENTE_PG
    UTENTE_PG="$(valore_env LIBERANOS_PG_UTENTE)"
    ( cd "$CARTELLA_CHAT" && docker compose up -d vectordb ) >> "$REGISTRO_RIPRISTINO" 2>&1 || return 1
    sleep 8
    docker exec liberanos-vectordb psql -q -U "$UTENTE_PG" -d liberanos -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;' >> "$REGISTRO_RIPRISTINO" 2>&1 || return 1
    gunzip -c "$LAVORO/vettori.sql.gz" | docker exec -i liberanos-vectordb psql -q -U "$UTENTE_PG" -d liberanos >> "$REGISTRO_RIPRISTINO" 2>&1
}

ferma() {
    dice_errore "$@"
    [ -n "$LAVORO" ] && rm -rf -- "$LAVORO"
    exit 1
}

leggi_opzioni() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --si) SENZA_DOMANDE=1; shift ;;
            --lingua) LINGUA="${2:-it}"; shift 2 ;;
            *) ARCHIVIO="$1"; shift ;;
        esac
    done
    [ -f "$RADICE_PACCHETTO/lingue/$LINGUA.json" ] || LINGUA="it"
}

conferma() {
    local RISPOSTA PAROLA
    [ "$SENZA_DOMANDE" -eq 1 ] && return 0
    interattivo || return 1
    PAROLA="$(traduci ripristina.parola)"
    read -r -p "  $(traduci ripristina.domanda "parola=$PAROLA") " RISPOSTA < /dev/tty
    [ "$(printf '%s' "$RISPOSTA" | tr -d '[:space:]')" = "$PAROLA" ]
}

attendi_api() {
    local ATTESA=0
    while [ "$ATTESA" -lt 420 ]; do
        [ "$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' liberanos-api 2>/dev/null)" = "healthy" ] && return 0
        sleep 5
        ATTESA=$((ATTESA + 5))
    done
    return 1
}

principale() {
    leggi_opzioni "$@"
    [ "$(id -u)" -eq 0 ] || ferma avvio.serve_root
    [ -f "$ARCHIVIO" ] && [[ "$(basename "$ARCHIVIO")" =~ ^liberanos-copia-[0-9]{8}-[0-9]{6}(-auto)?\.tar\.gz$ ]] || ferma ripristina.archivio_non_valido
    dice_titolo ripristina.titolo
    dice ripristina.avviso "archivio=$(basename "$ARCHIVIO")"
    conferma || { dice ripristina.annullato; exit 1; }
    LAVORO="$(mktemp -d /var/tmp/liberanos-ripristino.XXXXXX)"
    install -d -m 0700 "$CARTELLA_REGISTRI"
    touch "$REGISTRO_RIPRISTINO" && chmod 0600 "$REGISTRO_RIPRISTINO"
    con_rotellina ripristina.estraggo -- tar -C "$LAVORO" -xzf "$ARCHIVIO" --no-same-owner || ferma ripristina.archivio_non_valido
    [ -f "$LAVORO/manifesto.json" ] && [ -f "$LAVORO/mongo.archive.gz" ] && [ -f "$LAVORO/file.tar" ] || ferma ripristina.archivio_non_valido
    # prima i file (la configurazione della copia, compresi i segreti di MongoDB), poi i dati
    con_rotellina ripristina.fermo -- bash -c "cd '$CARTELLA_CHAT' && docker compose stop api >> '$REGISTRO_RIPRISTINO' 2>&1" || true
    con_rotellina ripristina.file -- tar -C / -xf "$LAVORO/file.tar" || ferma ripristina.non_riuscito
    allinea_guardrail
    con_rotellina ripristina.avvio_db -- bash -c "cd '$CARTELLA_CHAT' && docker compose up -d mongodb >> '$REGISTRO_RIPRISTINO' 2>&1 && sleep 8"
    con_rotellina ripristina.mongo -- ripristina_mongo || ferma ripristina.non_riuscito
    if [ -f "$LAVORO/vettori.sql.gz" ]; then
        con_rotellina ripristina.vettori -- ripristina_vettori || ferma ripristina.non_riuscito
    fi
    con_rotellina ripristina.riavvio -- bash -c "cd '$CARTELLA_CHAT' && { docker compose up -d && docker compose up -d --force-recreate api; } >> '$REGISTRO_RIPRISTINO' 2>&1"
    con_rotellina ripristina.attesa -- attendi_api || ferma ripristina.non_riuscito
    rm -rf -- "$LAVORO"
    dice ripristina.fatto
}

allinea_guardrail() {
    # le impostazioni del Guardrail tornano con la copia; utente e file derivati si allineano a questo server
    local UTENTE
    UTENTE="$(id -u liberanos-guardrail 2>/dev/null):$(id -g liberanos-guardrail 2>/dev/null)"
    if [[ "$UTENTE" =~ ^[0-9]+:[0-9]+$ ]] && [ -f "$CARTELLA_CHAT/.env" ]; then
        if grep -q '^LIBERANOS_UTENTE_GUARDRAIL=' "$CARTELLA_CHAT/.env"; then
            sed -i "s/^LIBERANOS_UTENTE_GUARDRAIL=.*/LIBERANOS_UTENTE_GUARDRAIL=$UTENTE/" "$CARTELLA_CHAT/.env"
        else
            printf 'LIBERANOS_UTENTE_GUARDRAIL=%s\n' "$UTENTE" >> "$CARTELLA_CHAT/.env"
        fi
        install -d -m 0700 -o liberanos-guardrail -g liberanos-guardrail "$CARTELLA_CHAT/dati/guardrail"
    fi
    python3 -I "$CARTELLA_PROGRAMMA/attuale/avvio/cruscotto.py" guardrail >> "$REGISTRO_RIPRISTINO" 2>&1 || true
}

principale "$@"
