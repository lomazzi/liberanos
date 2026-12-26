#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Aggiornamenti di Liberanos. Dal repository: solo rilasci firmati con la chiave contenuta in scarica.sh,
# come la prima installazione. Da una cartella locale (prove, aggiornamenti a mano): stessa procedura, senza download.
# La versione precedente resta in /opt/liberanos/versioni per tornare indietro.
#
# uso (come root): aggiorna.sh --controlla
#                  aggiorna.sh --applica [--da /root/liberanos-X.Y.Z] [--cruscotto FILE_STATO]

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"

readonly FILE_AGGIORNAMENTO="$CARTELLA_DATI/stato/aggiornamento.json"
MODO=""
SORGENTE=""
STATO_FILE=""
REPOSITORY=""
CHIAVE_PUBBLICA=""

sotto() {
    # senza Cruscotto (aggiornamento dal terminale) la stessa riga, tradotta
    if [ -z "$STATO_FILE" ]; then
        case "$2" in
            fatto) printf '  [OK ] %s\n' "$(traduci "$3" "${@:4}")" >&2 ;;
            saltato) printf '  [ - ] %s\n' "$(traduci "$3" "${@:4}")" >&2 ;;
            in_corso) printf '  [...] %s\n' "$(traduci "$3" "${@:4}")" >&2 ;;
        esac
        return 0
    fi
    aiuto_python installazione "$STATO_FILE" sotto aggiornamento "$@" || true
}

fallisce_aggiornamento() {
    annota "aggiornamento non riuscito: $1"
    [ -n "$STATO_FILE" ] && aiuto_python installazione "$STATO_FILE" errore aggiornamento "$@"
    printf '  %s\n' "$(traduci "$@")" >&2
    exit 1
}

leggi_opzioni() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --controlla) MODO=controlla; shift ;;
            --applica) MODO=applica; shift ;;
            --da) SORGENTE="${2:-}"; shift 2 ;;
            --cruscotto) STATO_FILE="${2:-}"; shift 2 ;;
            *) echo "opzione sconosciuta: $1" >&2; exit 2 ;;
        esac
    done
    [ -n "$MODO" ] || { echo "serve --controlla oppure --applica" >&2; exit 2; }
}

leggi_firma() {
    # repository e chiave pubblica sono quelli del rilascio installato: un aggiornamento non può cambiarli da solo
    local SCARICA="$CARTELLA_PROGRAMMA/attuale/avvio/scarica.sh"
    REPOSITORY="$(sed -n 's/^REPOSITORY="\(.*\)"$/\1/p' "$SCARICA" 2>/dev/null)"
    CHIAVE_PUBBLICA="$(sed -n '/^read -r -d .. CHIAVE_PUBBLICA/,/^CHIAVE$/p' "$SCARICA" 2>/dev/null | sed '1d;$d')"
    [[ "$REPOSITORY" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] && [[ "$CHIAVE_PUBBLICA" == *"BEGIN PUBLIC KEY"* ]]
}

versione_maggiore() {
    # vero se $1 è più recente di $2 (numeri separati da punti)
    [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]
}

scrivi_controllo() {
    python3 -I - "$FILE_AGGIORNAMENTO" "$@" <<'PYTHON'
import json, os, sys, time
destinazione, configurato, attuale, disponibile = sys.argv[1:5]
dati = {"configurato": configurato == "si", "attuale": attuale, "disponibile": disponibile, "controllato": int(time.time())}
provvisorio = destinazione + ".tmp"
with open(provvisorio, "w", encoding="utf-8") as file:
    json.dump(dati, file)
os.chmod(provvisorio, 0o644)
os.replace(provvisorio, destinazione)
PYTHON
}

controlla() {
    local ATTUALE ULTIMA=""
    ATTUALE="$(tr -dc '0-9.' < "$CARTELLA_PROGRAMMA/attuale/VERSIONE")"
    if ! leggi_firma; then
        scrivi_controllo no "$ATTUALE" ""
        return 0
    fi
    ULTIMA="$(curl -fsSL --max-time 20 "https://api.github.com/repos/$REPOSITORY/releases/latest" 2>/dev/null \
        | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("tag_name","").lstrip("v"))' 2>/dev/null)"
    [[ "$ULTIMA" =~ ^[0-9]+(\.[0-9]+){1,3}$ ]] || ULTIMA=""
    scrivi_controllo si "$ATTUALE" "$ULTIMA"
}

scarica_rilascio() {
    # come scarica.sh: tre file, firma Ed25519 su SHA256SUMS, impronta del pacchetto; nulla si usa prima della verifica
    local VERSIONE="$1" ORIGINE CARTELLA="$CARTELLA_LAVORO/aggiornamento" NOME
    ORIGINE="https://github.com/$REPOSITORY/releases/download/v$VERSIONE"
    rm -rf -- "$CARTELLA"
    install -d -m 0700 "$CARTELLA"
    sotto scarica in_corso installa.sotto.nome "nome=liberanos-$VERSIONE"
    for NOME in "liberanos-$VERSIONE.tar.gz" SHA256SUMS SHA256SUMS.sig; do
        curl -fsSL --proto '=https' --retry 3 --max-time 600 -o "$CARTELLA/$NOME" "$ORIGINE/$NOME" \
            || fallisce_aggiornamento cruscotto.errore.download "nome=$NOME"
    done
    sotto scarica fatto installa.sotto.nome "nome=liberanos-$VERSIONE"
    sotto firma in_corso installa.sotto.firma
    printf '%s\n' "$CHIAVE_PUBBLICA" > "$CARTELLA/chiave.pem"
    openssl pkeyutl -verify -pubin -inkey "$CARTELLA/chiave.pem" -rawin -in "$CARTELLA/SHA256SUMS" -sigfile "$CARTELLA/SHA256SUMS.sig" >/dev/null 2>&1 \
        || fallisce_aggiornamento cruscotto.errore.firma
    (cd "$CARTELLA" && grep -E "  liberanos-$VERSIONE\.tar\.gz\$" SHA256SUMS | sha256sum -c --quiet -) >/dev/null 2>&1 \
        || fallisce_aggiornamento cruscotto.errore.firma
    sotto firma fatto installa.sotto.firma
    tar -xzf "$CARTELLA/liberanos-$VERSIONE.tar.gz" --no-same-owner --no-same-permissions -C "$CARTELLA" \
        || fallisce_aggiornamento cruscotto.errore.firma
    SORGENTE="$CARTELLA/liberanos-$VERSIONE"
}

assembla_web() {
    # le pagine servite: le stesse cartelle che prepara avvia.sh
    local PACCO="$1" DESTINAZIONE="$1/web" CARTELLA_PAGINA
    rm -rf -- "$DESTINAZIONE"
    install -d -m 0755 "$DESTINAZIONE" "$DESTINAZIONE/lingue/bandiere"
    for CARTELLA_PAGINA in comune controllo benvenuto accesso procedura cruscotto; do
        [ -d "$PACCO/pagina/$CARTELLA_PAGINA" ] && cp -R -- "$PACCO/pagina/$CARTELLA_PAGINA" "$DESTINAZIONE/"
    done
    cp -- "$PACCO"/lingue/*.json "$DESTINAZIONE/lingue/"
    [ -d "$PACCO/lingue/bandiere" ] && find "$PACCO/lingue/bandiere" -maxdepth 1 -type f -name '*.svg' -exec cp -- {} "$DESTINAZIONE/lingue/bandiere/" \;
    chmod -R a+rX "$DESTINAZIONE"
}

applica() {
    local ATTUALE NUOVA DESTINAZIONE PRECEDENTE MODO_SERVIZIO
    ATTUALE="$(tr -dc '0-9.' < "$CARTELLA_PROGRAMMA/attuale/VERSIONE")"
    if [ -z "$SORGENTE" ]; then
        leggi_firma || fallisce_aggiornamento cruscotto.errore.non_configurato
        controlla
        NUOVA="$(aiuto_python campo "$FILE_AGGIORNAMENTO" disponibile)"
        [ -n "$NUOVA" ] && versione_maggiore "$NUOVA" "$ATTUALE" || fallisce_aggiornamento cruscotto.errore.nessun_aggiornamento
        scarica_rilascio "$NUOVA"
    else
        sotto scarica saltato installa.sotto.nome "nome=$SORGENTE"
        sotto firma saltato installa.sotto.firma
    fi
    [ -f "$SORGENTE/VERSIONE" ] && [ -f "$SORGENTE/avvio/avvia.sh" ] || fallisce_aggiornamento cruscotto.errore.pacchetto
    NUOVA="$(tr -dc '0-9.' < "$SORGENTE/VERSIONE")"
    sotto installa in_corso installa.sotto.versione "da=$ATTUALE" "a=$NUOVA"
    DESTINAZIONE="$CARTELLA_PROGRAMMA/versioni/$NUOVA"
    PRECEDENTE="$(readlink -f "$CARTELLA_PROGRAMMA/attuale")"
    if [ "$(readlink -f "$SORGENTE")" != "$(readlink -f "$DESTINAZIONE")" ]; then
        rm -rf -- "$DESTINAZIONE.nuova"
        cp -R -- "$SORGENTE" "$DESTINAZIONE.nuova" || fallisce_aggiornamento cruscotto.errore.pacchetto
        # un pacchetto locale non firmato non deve cancellare repository e chiave del rilascio installato
        if grep -q '__REPOSITORY__' "$DESTINAZIONE.nuova/avvio/scarica.sh" 2>/dev/null && ! grep -q '__REPOSITORY__' "$PRECEDENTE/avvio/scarica.sh" 2>/dev/null; then
            cp -- "$PRECEDENTE/avvio/scarica.sh" "$DESTINAZIONE.nuova/avvio/scarica.sh"
        fi
        find "$DESTINAZIONE.nuova" -name '*.sh' -exec chmod 755 {} \;
        assembla_web "$DESTINAZIONE.nuova"
        rm -rf -- "$DESTINAZIONE"
        mv -- "$DESTINAZIONE.nuova" "$DESTINAZIONE"
    fi
    ln -sfn -- "$DESTINAZIONE" "$CARTELLA_PROGRAMMA/attuale"
    sotto installa fatto installa.sotto.versione "da=$ATTUALE" "a=$NUOVA"

    # servizi: unità riscritte dalla nuova versione (nuove opzioni, nuovi timer), servizio della pagina riavviato com'era
    sotto servizio in_corso installa.sotto.servizi
    MODO_SERVIZIO="$(cat "$CARTELLA_DATI/modo-servizio" 2>/dev/null)"
    if ! bash -c '
        RADICE_PACCHETTO="$1"; PROGRAMMA_SALVATO=1
        source "$1/avvio/comune.sh"; source "$1/avvio/certificato.sh"; source "$1/avvio/servizio.sh"
        SERVIZIO_ESCE_SE_FALLISCE=0
        CERTIFICATO_FILE="$CONFIG_CERTBOT/live/liberanos-ip/fullchain.pem"; CHIAVE_FILE="$CONFIG_CERTBOT/live/liberanos-ip/privkey.pem"
        install -d -m 0755 "$CARTELLA_LAVORO"
        installa_esecutore && avvia_servizio "$2"' _ "$DESTINAZIONE" "${MODO_SERVIZIO:-locale:47100}" >> "$CARTELLA_REGISTRI/cruscotto.log" 2>&1; then
        ln -sfn -- "$PRECEDENTE" "$CARTELLA_PROGRAMMA/attuale"
        fallisce_aggiornamento cruscotto.errore.servizio_aggiornamento
    fi
    sotto servizio fatto installa.sotto.servizi

    # la chat: file ricomposti con la nuova versione, immagini nuove se cambiate, riavvio, ruoli
    sotto chat in_corso installa.sotto.nome nome=LibreChat
    if ! bash "$DESTINAZIONE/avvio/azioni.sh" --dopo-aggiornamento >> "$CARTELLA_REGISTRI/cruscotto.log" 2>&1 8>&-; then
        fallisce_aggiornamento cruscotto.errore.chat_aggiornamento "registro=$CARTELLA_REGISTRI/cruscotto.log"
    fi
    sotto chat fatto installa.sotto.nome nome=LibreChat
    # si tengono questa versione e la precedente
    find "$CARTELLA_PROGRAMMA/versioni" -mindepth 1 -maxdepth 1 -type d ! -path "$DESTINAZIONE" ! -path "$PRECEDENTE" -exec rm -rf -- {} +
    scrivi_controllo "$(leggi_firma && echo si || echo no)" "$NUOVA" "$NUOVA"
    annota "aggiornato da $ATTUALE a $NUOVA"
}

leggi_opzioni "$@"
[ "$(id -u)" -eq 0 ] || { echo "serve root" >&2; exit 1; }
install -d -m 0755 "$CARTELLA_LAVORO" "$CARTELLA_DATI/stato"
case "$MODO" in
    controlla) controlla ;;
    applica) applica ;;
esac
