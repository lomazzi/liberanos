# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Server già in uso: avviso, elenco delle modifiche, due conferme e la parola da scrivere.
# shellcheck shell=bash

readonly RIGHE_AVVISO=5
MODIFICHE_PREVISTE=()

prepara_modifiche() {
    # l'elenco dipende da ciò che il controllo ha trovato: nginx o porte libere, Docker sì o no
    local SERVER_WEB DOCKER_PRESENTE CODICE
    SERVER_WEB="$(valore_rapporto dettagli.server_web)"
    CODICE="$(valore_rapporto codice)"
    DOCKER_PRESENTE="no"
    command -v docker >/dev/null 2>&1 && DOCKER_PRESENTE="si"
    MODIFICHE_PREVISTE=(cartelle certbot servizi)
    if [ "$SERVER_WEB" = "nginx" ]; then
        MODIFICHE_PREVISTE+=(nginx)
    else
        MODIFICHE_PREVISTE+=(porte_web)
    fi
    if [ "$DOCKER_PRESENTE" = "si" ]; then
        MODIFICHE_PREVISTE+=(docker_presente)
    else
        MODIFICHE_PREVISTE+=(docker_assente)
    fi
    MODIFICHE_PREVISTE+=(porte_locali pacchetti)
    if [ "$CODICE" = "si" ]; then
        MODIFICHE_PREVISTE+=(memoria_completa)
    else
        MODIFICHE_PREVISTE+=(memoria_leggera)
    fi
    MODIFICHE_PREVISTE+=(swap registro)
    python3 -I - "$CARTELLA_LAVORO/stato/modifiche.json" "${MODIFICHE_PREVISTE[@]}" <<'PYTHON'
import json, sys
with open(sys.argv[1], "w", encoding="utf-8") as file:
    json.dump(sys.argv[2:], file)
PYTHON
}

testo_avviso() {
    local NUMERO
    traduci consenso.avviso.titolo
    for NUMERO in $(seq 1 "$RIGHE_AVVISO"); do
        traduci "consenso.avviso.$NUMERO"
    done
}

testo_modifiche() {
    local VOCE
    traduci consenso.modifiche.titolo
    for VOCE in "${MODIFICHE_PREVISTE[@]}"; do
        printf -- '- %s\n' "$(traduci "consenso.modifica.$VOCE" "dominio=${DOMINIO_SCELTO:-?}")"
    done
}

risposta_affermativa() {
    # s/sì/y/yes/o/oui/j/ja secondo la lingua: l'elenco sta nei file di lingua
    local RISPOSTA AMMESSE VOCE
    RISPOSTA="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
    [ -n "$RISPOSTA" ] || return 1
    AMMESSE="$(traduci consenso.risposte_si)"
    IFS=',' read -r -a VOCI <<< "$AMMESSE"
    for VOCE in "${VOCI[@]}"; do
        [ "$RISPOSTA" = "$(printf '%s' "$VOCE" | tr -d '[:space:]')" ] && return 0
    done
    return 1
}

stampa_a_capo() {
    # righe lunghe spezzate a 76 colonne, rientrate: si leggono anche nella console del fornitore
    fold -s -w 76 | sed 's/^/  /'
}

consenso_terminale() {
    local RISPOSTA PAROLA TENTATIVI=3 IMPRONTA_AVVISO IMPRONTA_ELENCO
    if ! interattivo; then
        dice_errore consenso.serve_terminale
        return 1
    fi
    prepara_modifiche
    printf '\n'
    testo_avviso | stampa_a_capo
    printf '\n'
    read -r -p "  $(traduci consenso.domanda1) " RISPOSTA < /dev/tty
    if ! risposta_affermativa "$RISPOSTA"; then
        dice consenso.rifiutato
        return 1
    fi
    printf '\n'
    testo_modifiche | stampa_a_capo
    printf '\n'
    read -r -p "  $(traduci consenso.domanda2) " RISPOSTA < /dev/tty
    if ! risposta_affermativa "$RISPOSTA"; then
        dice consenso.rifiutato
        return 1
    fi
    PAROLA="$(traduci consenso.parola)"
    while [ "$TENTATIVI" -gt 0 ]; do
        printf '\n'
        read -r -p "  $(traduci consenso.chiedi_parola "parola=$PAROLA") " RISPOSTA < /dev/tty
        [ "$RISPOSTA" = "$PAROLA" ] && break
        TENTATIVI=$((TENTATIVI - 1))
        if [ "$TENTATIVI" -eq 0 ]; then
            dice consenso.rifiutato
            return 1
        fi
        dice_errore consenso.parola_errata "rimasti=$TENTATIVI"
    done
    IMPRONTA_AVVISO="$(testo_avviso | aiuto_python impronta_testo)"
    IMPRONTA_ELENCO="$(testo_modifiche | aiuto_python impronta_testo)"
    aiuto_python accettazione "$CARTELLA_LAVORO/accettazione.json" terminale "$LINGUA" "$IMPRONTA_AVVISO" "$IMPRONTA_ELENCO" \
        "in_uso" "$(IFS=,; printf '%s' "${MODIFICHE_PREVISTE[*]}")" "$VERSIONE_LIBERANOS" \
        "utente=${SUDO_USER:-$(id -un)}" "terminale=$(tty 2>/dev/null || echo sconosciuto)" "parola=$PAROLA"
    annota "avviso accettato da terminale"
    dice consenso.registrato
    return 0
}

consenso_web() {
    # cartella web: la prima conferma è già nella richiesta; qui si attendono la seconda e la parola
    local ATTESA=0 LIMITE=1800 CONFERMA IMPRONTA_ELENCO
    prepara_modifiche
    scrivi_stato_web attesa_conferma
    avvia_rotellina "$(traduci consenso.attesa_web)"
    while [ "$ATTESA" -lt "$LIMITE" ]; do
        if CONFERMA="$(aiuto_python web_leggi "$CARTELLA_WEB" "$GETTONE" conferma.json)"; then
            break
        fi
        sleep 2
        ATTESA=$((ATTESA + 2))
    done
    ferma_rotellina
    if [ -z "${CONFERMA:-}" ]; then
        dice_errore consenso.scaduto
        scrivi_stato_web annullata "" consenso_scaduto
        return 1
    fi
    if ! verifica_conferma_web "$CONFERMA"; then
        dice_errore consenso.conferma_non_valida
        scrivi_stato_web annullata "" conferma_non_valida
        return 1
    fi
    IMPRONTA_ELENCO="$(testo_modifiche | aiuto_python impronta_testo)"
    aiuto_python accettazione "$CARTELLA_LAVORO/accettazione.json" cartella_web "$LINGUA" "$IMPRONTA_AVVISO_WEB" "$IMPRONTA_ELENCO" \
        "in_uso" "$(IFS=,; printf '%s' "${MODIFICHE_PREVISTE[*]}")" "$VERSIONE_LIBERANOS" \
        "indirizzo_browser=$INDIRIZZO_WEB" "conferma1=$QUANDO_CONFERMA1" "conferma2=$QUANDO_CONFERMA2" "parola=$PAROLA_WEB"
    annota "avviso accettato dalla cartella web ($INDIRIZZO_WEB)"
    dice consenso.registrato
    return 0
}

verifica_conferma_web() {
    # i dati vengono dal sito, quindi si controllano tutti: parola esatta per la lingua, dominio sensato, date recenti
    local CONFERMA="$1" CAMPI
    CAMPI="$(python3 -I - "$CONFERMA" "$(cat "$CARTELLA_LAVORO/richiesta.json")" <<'PYTHON'
import json, sys, time
conferma, richiesta = json.loads(sys.argv[1]), json.loads(sys.argv[2])
adesso = time.time()
def testo(dati, chiave, limite=200):
    valore = dati.get(chiave, "")
    return valore if isinstance(valore, str) and len(valore) <= limite and "\n" not in valore and "\t" not in valore else None
quando1, quando2 = richiesta.get("conferma1_quando"), conferma.get("conferma2_quando")
campi = [testo(richiesta, "lingua", 8), testo(conferma, "parola", 40), testo(conferma, "dominio", 253),
         testo(richiesta, "indirizzo", 64), testo(richiesta, "impronta_avviso", 64), str(quando1), str(quando2)]
valido = all(c is not None for c in campi) and isinstance(quando1, int) and isinstance(quando2, int) \
    and adesso - 7200 < quando1 <= quando2 <= adesso + 60 and conferma.get("conferma2") is True and richiesta.get("conferma1") is True
print("\t".join(campi) if valido else "")
PYTHON
)"
    [ -n "$CAMPI" ] || return 1
    local LINGUA_WEB DOMINIO_WEB
    IFS=$'\t' read -r LINGUA_WEB PAROLA_WEB DOMINIO_WEB INDIRIZZO_WEB IMPRONTA_AVVISO_WEB QUANDO_CONFERMA1 QUANDO_CONFERMA2 <<< "$CAMPI"
    [ -f "$RADICE_PACCHETTO/lingue/$LINGUA_WEB.json" ] && LINGUA="$LINGUA_WEB"
    [ "$PAROLA_WEB" = "$(traduci consenso.parola)" ] || return 1
    if [ "$(valore_rapporto dettagli.server_web)" = "nginx" ]; then
        aiuto_python dominio_valido "$DOMINIO_WEB" || return 1
        DOMINIO_SCELTO="$(printf '%s' "$DOMINIO_WEB" | tr '[:upper:]' '[:lower:]')"
    fi
    return 0
}
