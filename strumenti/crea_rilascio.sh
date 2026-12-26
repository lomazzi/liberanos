#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Prepara un rilascio firmato in dist/: pacchetto, cartella web, scarica.sh, SHA256SUMS e firma.
# uso: bash strumenti/crea_rilascio.sh UTENTE/REPOSITORY [chiave privata, predefinito ~/.liberanos/firma.pem]

set -euo pipefail
export LC_ALL=C

RADICE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPOSITORY="${1:-}"
PRIVATA="${2:-$HOME/.liberanos/firma.pem}"
VERSIONE="$(tr -dc '0-9.' < "$RADICE/VERSIONE")"
USCITA="$RADICE/dist"

controlla() {
    [[ "$REPOSITORY" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { echo "uso: crea_rilascio.sh UTENTE/REPOSITORY [chiave]" >&2; exit 2; }
    [ -f "$PRIVATA" ] || { echo "Chiave privata non trovata: $PRIVATA (prima: bash strumenti/genera_chiavi.sh)" >&2; exit 1; }
    grep -q '__CHIAVE_PUBBLICA__' "$RADICE/avvio/scarica.sh" && { echo "Chiave pubblica non ancora inserita in avvio/scarica.sh" >&2; exit 1; }
    openssl pkey -in "$PRIVATA" -pubout | cmp -s - "$RADICE/avvio/chiave_pubblica.pem" || {
        echo "La chiave privata non corrisponde a avvio/chiave_pubblica.pem" >&2; exit 1; }
}

imposta_origine() {
    # repository e versione dentro scarica.sh, poi la sua impronta nella pagina della riga e nella cartella web
    local IMPRONTA URL
    sed -i -E "s#^REPOSITORY=\".*\"#REPOSITORY=\"$REPOSITORY\"#; s#^VERSIONE=\".*\"#VERSIONE=\"$VERSIONE\"#" "$RADICE/avvio/scarica.sh"
    IMPRONTA="$(sha256sum "$RADICE/avvio/scarica.sh" | cut -d' ' -f1)"
    URL="https://github.com/$REPOSITORY/releases/download/v$VERSIONE/scarica.sh"
    cat > "$RADICE/pagina/riga/impostazioni.js" <<JS
/* Generato da strumenti/crea_rilascio.sh - non modificare a mano */
'use strict';
const LIBERANOS_RILASCIO = { versione: '$VERSIONE', indirizzo: '$URL', impronta: '$IMPRONTA' };
JS
    cat > "$RADICE/cartella-web/liberanos-installa/impostazioni.php" <<PHP
<?php
/* Generato da strumenti/crea_rilascio.sh - non modificare a mano */
return ['versione' => '$VERSIONE', 'indirizzo' => '$URL', 'impronta' => '$IMPRONTA'];
PHP
}

prepara_pagine() {
    # la pagina pubblica della riga di avvio, per GitHub Pages (cartella docs/ del ramo main)
    local PAGINE="$RADICE/docs"
    rm -rf -- "$PAGINE"
    install -d "$PAGINE/comune" "$PAGINE/lingue/bandiere"
    sed 's#\.\./comune/#comune/#g' "$RADICE/pagina/riga/index.html" > "$PAGINE/index.html"
    sed "s#'\.\./\.\./lingue'#'lingue'#g" "$RADICE/pagina/riga/riga.js" > "$PAGINE/riga.js"
    cp -- "$RADICE/pagina/riga/impostazioni.js" "$PAGINE/"
    cp -- "$RADICE"/pagina/comune/*.css "$RADICE"/pagina/comune/*.js "$RADICE"/pagina/comune/*.png "$RADICE"/pagina/comune/*.ico "$PAGINE/comune/"
    cp -- "$RADICE"/lingue/*.json "$PAGINE/lingue/"
    cp -- "$RADICE"/lingue/bandiere/*.svg "$PAGINE/lingue/bandiere/" 2>/dev/null || true
    : > "$PAGINE/.nojekyll"
}

impacchetta() {
    local LAVORO
    LAVORO="$(mktemp -d)"
    rm -rf -- "$USCITA"
    install -d "$USCITA"
    install -d "$LAVORO/liberanos-$VERSIONE"
    tar -C "$RADICE" --exclude=./dist --exclude=./docs --exclude=./.git --exclude='__pycache__' -cf - . | tar -C "$LAVORO/liberanos-$VERSIONE" -xf -
    install -d "$LAVORO/liberanos-$VERSIONE/cartella-web/liberanos-installa/lingue"
    cp -- "$RADICE"/lingue/*.json "$LAVORO/liberanos-$VERSIONE/cartella-web/liberanos-installa/lingue/"
    cp -- "$RADICE/pagina/comune/liberanos.css" "$RADICE/pagina/comune/icona-liberanos.png" "$RADICE/pagina/comune/favicon.ico" \
        "$LAVORO/liberanos-$VERSIONE/cartella-web/liberanos-installa/"
    tar -czf "$USCITA/liberanos-$VERSIONE.tar.gz" --owner=0 --group=0 --numeric-owner --sort=name -C "$LAVORO" "liberanos-$VERSIONE"
    (cd "$LAVORO/liberanos-$VERSIONE/cartella-web" && zip -qr "$USCITA/liberanos-installa-$VERSIONE.zip" liberanos-installa)
    cp -- "$RADICE/avvio/scarica.sh" "$USCITA/scarica.sh"
    rm -rf -- "$LAVORO"
}

firma() {
    (cd "$USCITA" && sha256sum "liberanos-$VERSIONE.tar.gz" "liberanos-installa-$VERSIONE.zip" scarica.sh > SHA256SUMS)
    openssl pkeyutl -sign -inkey "$PRIVATA" -rawin -in "$USCITA/SHA256SUMS" -out "$USCITA/SHA256SUMS.sig"
    openssl pkeyutl -verify -pubin -inkey "$RADICE/avvio/chiave_pubblica.pem" -rawin -in "$USCITA/SHA256SUMS" -sigfile "$USCITA/SHA256SUMS.sig" >/dev/null
}

controlla
imposta_origine
prepara_pagine
impacchetta
firma
echo "Rilascio v$VERSIONE pronto in dist/. Da caricare nella release v$VERSIONE di $REPOSITORY:"
ls -1 "$USCITA"
echo "Impronta di scarica.sh (già nella pagina della riga): $(sha256sum "$USCITA/scarica.sh" | cut -d' ' -f1)"
echo "Pagina pubblica in docs/: va nel commit, GitHub Pages la pubblica dal ramo main, cartella /docs."
