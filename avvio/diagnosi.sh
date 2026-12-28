#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Rapporto diagnostico in testo semplice, da mandare a chi aiuta. Chiavi, password e gettoni vengono
# mascherati prima di uscire; le email degli account non ci sono.
#
# uso (come root): bash /opt/liberanos/attuale/avvio/diagnosi.sh > rapporto.txt

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=avvio/comune.sh
source "$RADICE_PACCHETTO/avvio/comune.sh"

maschera() {
    # tutto ciò che somiglia a una chiave o a un segreto diventa [nascosto]
    sed -E \
        -e 's/(sk-[A-Za-z0-9_-]{6})[A-Za-z0-9_-]+/\1[nascosto]/g' \
        -e 's/(tvly-[A-Za-z0-9_-]{2})[A-Za-z0-9_-]+/\1[nascosto]/g' \
        -e 's/(Bearer )[A-Za-z0-9._-]+/\1[nascosto]/g' \
        -e 's/((KEY|SECRET|PAROLA|PASSWORD|TOKEN|APP_ID|CREDS_IV)[A-Z_]*=)[^[:space:]]+/\1[nascosto]/g' \
        -e 's/("?(password|apiKey|api_key|token)"?[[:space:]]*[:=][[:space:]]*)"?[^",[:space:]]+/\1[nascosto]/gI' \
        -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/[email]/g'
}

sezione() {
    printf '\n===== %s =====\n' "$1"
}

{
    printf 'Liberanos - rapporto diagnostico del %s\n' "$(date '+%d/%m/%Y %H:%M:%S %Z')"
    sezione "versioni"
    printf 'Liberanos %s\n' "$(cat "$RADICE_PACCHETTO/VERSIONE" 2>/dev/null)"
    grep -E '^(PRETTY_NAME|VERSION_ID)=' /etc/os-release 2>/dev/null
    uname -srm
    docker version --format 'Docker {{.Server.Version}}' 2>/dev/null
    docker compose version 2>/dev/null
    nginx -v 2>&1
    sezione "risorse"
    free -m 2>/dev/null
    df -h / /var/lib 2>/dev/null
    nproc 2>/dev/null
    sezione "controllo e scelte"
    cat "$CARTELLA_DATI/stato/ambiente.json" 2>/dev/null; echo
    grep -v '^#' "$CARTELLA_CONFIG/chat.conf" 2>/dev/null
    sezione "servizi"
    for UNITA in liberanos-procedura liberanos-esegui.path liberanos-azioni.path liberanos-stato.timer liberanos-copia.timer liberanos-rinnovo.timer nginx docker fail2ban; do
        printf '%-28s %s\n' "$UNITA" "$(systemctl is-active "$UNITA" 2>/dev/null)"
    done
    sezione "container"
    docker ps -a --filter name=liberanos- --format '{{.Names}}  {{.Image}}  {{.Status}}' 2>/dev/null
    sezione "nginx -t"
    nginx -t 2>&1
    sezione "certificati"
    for CERT in "$CARTELLA_CONFIG"/letsencrypt/live/*/fullchain.pem; do
        [ -f "$CERT" ] && printf '%s: %s\n' "$(basename "$(dirname "$CERT")")" "$(openssl x509 -in "$CERT" -noout -enddate 2>/dev/null)"
    done
    sezione "potenziamenti (solo stato)"
    python3 -I -c 'import json
d = json.load(open("/etc/liberanos/potenziamenti.json"))
for k, v in d.items():
    if isinstance(v, dict) and "attivo" in v: print(k, "acceso" if v.get("attivo") else "spento", v.get("fornitore", ""), "chiave presente" if v.get("chiave") else "")
print("account con impostazioni proprie:", len(d.get("account", {})))' 2>/dev/null
    sezione "ultime righe: installazione"
    tail -40 "$CARTELLA_REGISTRI/installazione.log" 2>/dev/null
    sezione "ultime righe: cruscotto"
    tail -40 "$CARTELLA_REGISTRI/cruscotto.log" 2>/dev/null
    sezione "ultime righe: nginx"
    tail -15 "$CARTELLA_REGISTRI/nginx.log" 2>/dev/null
    sezione "LibreChat (ultime 40 righe)"
    docker logs --tail 40 liberanos-api 2>&1
    sezione "Guardrail (ultime 30 righe: solo percorsi, esiti e numeri, mai i dati)"
    docker logs --tail 30 liberanos-guardrail 2>&1
    python3 -I -c 'import json
d = json.load(open("/etc/liberanos/guardrail.json")).get("impostazioni", {})
a = d.get("anonimizzazione", {})
print("Guardrail", "acceso" if d.get("attivo") else "spento", "- anonimizzazione", "accesa" if a.get("attiva") else "spenta")
print("profilo:", a.get("profilo"), "- approvazione:", a.get("approvazione"), "- non leggibili:", a.get("non_leggibili"),
      "- interruttore:", a.get("disattivabile"), "- tempo massimo:", a.get("tempo_massimo"))
# le regole in ordine, senza i valori cercati: nomi di clienti e codici restano fuori dal rapporto
for n, r in enumerate(a.get("regole") or [], 1):
    stato = "accesa" if r.get("attiva") else "spenta"
    print("%3d. %s %s %s (%d valori) %s" % (n, stato, r.get("azione"), r.get("tipo"), len(r.get("valori") or []), r.get("nome")))
if "categorie" in a:
    print("impostazioni della prima 0.4.0: saranno convertite in regole al prossimo salvataggio")' 2>/dev/null
    sezione "MongoDB (ultime 10 righe)"
    docker logs --tail 10 liberanos-mongo 2>&1
    if docker inspect liberanos-rag >/dev/null 2>&1; then
        sezione "RAG API (ultime 20 righe)"
        docker logs --tail 20 liberanos-rag 2>&1
    fi
} | maschera
