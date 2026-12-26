# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Esecuzione sorvegliata del controllo, inclusa da avvia.sh.
# shellcheck shell=bash

LIMITE_FERMO="${LIBERANOS_LIMITE_FERMO:-120}"
LIMITE_TOTALE="${LIBERANOS_LIMITE_TOTALE:-420}"
PID_CONTROLLO=""

esegui_controllo() {
    # il controllo gira in un gruppo di processi suo: se si blocca lo si ferma tutto, figli compresi.
    # Fermo = avanzamento immobile per LIMITE_FERMO secondi; in ogni caso mai oltre LIMITE_TOTALE.
    local stato="$CARTELLA_LAVORO/stato"
    local avanzamento="$stato/avanzamento.json" registro="$stato/avanzamento.log"
    local risultato="$CARTELLA_LAVORO/risultato.json" errori="$CARTELLA_LAVORO/controllo.err"
    local inizio ultimo_cambio adesso firma ultima_firma="" tipo="ok" codice=0 secondi=0 stampate=0
    rm -f -- "$registro" "$risultato" "$errori"
    printf '{"esito":"in_corso"}\n' > "$stato/controllo.json"
    printf '{"passo":0}\n' > "$avanzamento"
    LIBERANOS_AVANZAMENTO="$avanzamento" setsid bash "$RADICE_PACCHETTO/controllo/controllo.sh" > "$risultato" 2> "$errori" 9>&- &
    PID_CONTROLLO=$!
    inizio="$(date +%s)"
    ultimo_cambio="$inizio"
    local fotogrammi='|/-\' giro=0 in_corso
    in_corso="$(traduci rapporto.in_corso)"
    while kill -0 "$PID_CONTROLLO" 2>/dev/null; do
        sleep 0.2
        giro=$((giro + 1))
        adesso="$(date +%s)"
        if [ -t 2 ]; then
            printf '\r  %s %s (%s s)\033[K' "${fotogrammi:$((giro % 4)):1}" "$in_corso" "$((adesso - ultimo_cambio))" >&2
        fi
        firma="$(cksum < "$avanzamento" 2>/dev/null)"
        if [ -n "$firma" ] && [ "$firma" != "$ultima_firma" ]; then
            ultima_firma="$firma"
            ultimo_cambio="$adesso"
            [ -t 2 ] && printf '\r\033[K' >&2
            stampate="$(mostra_passi "$registro" "$stampate")"
            scrivi_stato_web controllo
        fi
        if [ $((adesso - ultimo_cambio)) -ge "$LIMITE_FERMO" ]; then
            tipo="fermo"; secondi="$LIMITE_FERMO"; break
        fi
        if [ $((adesso - inizio)) -ge "$LIMITE_TOTALE" ]; then
            tipo="tempo"; secondi="$LIMITE_TOTALE"; break
        fi
    done
    [ -t 2 ] && printf '\r\033[K' >&2
    if [ "$tipo" != "ok" ]; then
        ferma_processo "$PID_CONTROLLO"
    fi
    wait "$PID_CONTROLLO" 2>/dev/null
    codice=$?
    PID_CONTROLLO=""
    mostra_passi "$registro" "$stampate" > /dev/null
    annota "controllo terminato: tipo=$tipo codice=$codice"
    aiuto_python chiudi "$risultato" "$avanzamento" "$errori" "$tipo" "$codice" "$secondi" "$stato/controllo.json"
}

mostra_passi() {
    # stampa sul terminale (stderr) i passi nuovi e restituisce quanti ne sono stati mostrati:
    # lettura e conteggio nello stesso comando, così una riga arrivata a metà non compare due volte
    local registro="$1" gia="$2" totale
    totale="$(aiuto_python righe "$registro" "$RADICE_PACCHETTO/lingue" "$LINGUA" "$gia")"
    echo "${totale:-$gia}"
}

stampa_rapporto() {
    aiuto_python stampa "$CARTELLA_LAVORO/stato/controllo.json" "$RADICE_PACCHETTO/lingue" "$LINGUA"
}
