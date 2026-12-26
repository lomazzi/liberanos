#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Una volta sola: crea la coppia di chiavi Ed25519 con cui firmare i rilasci e mette la pubblica in avvio/scarica.sh.
# La privata NON va nel repository: va custodita (e copiata in un posto sicuro), chi la possiede firma rilasci a suo nome.
# uso: bash strumenti/genera_chiavi.sh [percorso della chiave privata, predefinito ~/.liberanos/firma.pem]

set -euo pipefail

RADICE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PRIVATA="${1:-$HOME/.liberanos/firma.pem}"

principale() {
    if [ -e "$PRIVATA" ]; then
        echo "Esiste già $PRIVATA: non la sovrascrivo. Per rigenerarla, spostarla prima altrove." >&2
        exit 1
    fi
    install -d -m 0700 "$(dirname "$PRIVATA")"
    (umask 077 && openssl genpkey -algorithm ed25519 -out "$PRIVATA")
    openssl pkey -in "$PRIVATA" -pubout -out "$RADICE/avvio/chiave_pubblica.pem"
    python3 - "$RADICE/avvio/scarica.sh" "$RADICE/avvio/chiave_pubblica.pem" <<'PYTHON'
import re, sys
percorso, chiave = sys.argv[1], open(sys.argv[2]).read().strip()
testo = open(percorso).read()
nuovo = re.sub(r"(<<'CHIAVE' \|\| true\n).*?(\nCHIAVE\n)", lambda m: m.group(1) + chiave + m.group(2), testo, flags=re.S)
open(percorso, "w").write(nuovo)
PYTHON
    echo "Chiave privata: $PRIVATA (custodirla, farne una copia offline)"
    echo "Chiave pubblica: avvio/chiave_pubblica.pem, già inserita in avvio/scarica.sh"
}

principale
