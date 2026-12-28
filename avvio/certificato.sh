# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Certificati Let's Encrypt, inclusa da avvia.sh.
# Tutto in cartelle proprie: un eventuale certbot già presente sul server e la sua /etc/letsencrypt non si toccano.
# shellcheck shell=bash

readonly VERSIONE_CERTBOT="5.12.1"
readonly CERTBOT="$CARTELLA_PROGRAMMA/certbot/bin/certbot"
LIMITE_CERTIFICATO=""
readonly CONFIG_CERTBOT="$CARTELLA_CONFIG/letsencrypt"
readonly CARTELLA_ACME="$CARTELLA_DATI/acme"

installa_certbot() {
    # certbot in un ambiente Python suo, versione fissata: quello delle distribuzioni è troppo vecchio per gli IP
    if [ -x "$CERTBOT" ] && "$CERTBOT" --version 2>/dev/null | grep -q "$VERSIONE_CERTBOT"; then
        return 0
    fi
    if ! python3 -c 'import ensurepip, venv' 2>/dev/null; then
        installa_pacchetti_mancanti python3-venv || return 1
    fi
    rm -rf -- "$CARTELLA_PROGRAMMA/certbot"
    python3 -m venv "$CARTELLA_PROGRAMMA/certbot" >> "$CARTELLA_LAVORO/avvio.log" 2>&1 || return 1
    "$CARTELLA_PROGRAMMA/certbot/bin/pip" install --disable-pip-version-check --quiet "certbot==$VERSIONE_CERTBOT" >> "$CARTELLA_LAVORO/avvio.log" 2>&1 || return 1
    registra_modifica cartella "$CARTELLA_PROGRAMMA/certbot"
}

installa_pacchetti_mancanti() {
    # solo ciò che manca, mai aggiornamenti generali: su un server già al lavoro un upgrade può rompere altro
    local PACCHETTO DA_INSTALLARE=()
    for PACCHETTO in "$@"; do
        dpkg-query -W -f='${Status}' "$PACCHETTO" 2>/dev/null | grep -q 'install ok installed' || DA_INSTALLARE+=("$PACCHETTO")
    done
    [ "${#DA_INSTALLARE[@]}" -gt 0 ] || return 0
    annota "installo pacchetti: ${DA_INSTALLARE[*]}"
    # apt aspetta fino a 10 minuti se un altro apt (aggiornamenti automatici di un server appena nato) tiene il blocco
    DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 update -q >> "$CARTELLA_LAVORO/avvio.log" 2>&1 || true
    DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 install -y -q --no-install-recommends "${DA_INSTALLARE[@]}" >> "$CARTELLA_LAVORO/avvio.log" 2>&1 || return 1
    for PACCHETTO in "${DA_INSTALLARE[@]}"; do
        registra_modifica pacchetto "$PACCHETTO"
    done
}

prepara_acme() {
    install -d -m 0755 "$CARTELLA_ACME" "$CARTELLA_ACME/.well-known" "$CARTELLA_ACME/.well-known/acme-challenge"
}

richiedi_certificato() {
    # $1 = ip|dominio, $2 = valore, $3 = comando da eseguire a ogni rinnovo
    local TIPO="$1" VALORE="$2" DOPO_RINNOVO="$3" NOME OPZIONI=()
    # con systemd decide uno script solo, che sa chi sta usando il certificato in quel momento (servizio o nginx)
    systemd_attivo && DOPO_RINNOVO="/bin/bash $CARTELLA_PROGRAMMA/attuale/avvio/dopo_rinnovo.sh"
    if [ "$TIPO" = "ip" ]; then
        NOME="liberanos-ip"
        OPZIONI=(--ip-address "$VALORE" --required-profile shortlived)
    else
        NOME="liberanos-$VALORE"
        OPZIONI=(-d "$VALORE")
    fi
    install -d -m 0700 "$CONFIG_CERTBOT" "$CARTELLA_DATI/letsencrypt" "$CARTELLA_REGISTRI/letsencrypt"
    annota "richiesta certificato $TIPO $VALORE"
    LIMITE_CERTIFICATO=""
    local REGISTRO_CERTBOT="$CARTELLA_LAVORO/certbot.log" INIZIO
    # al primo certificato il registro non c'è ancora: si parte dalla riga 1, senza messaggi di errore sul terminale
    INIZIO=1
    [ -f "$REGISTRO_CERTBOT" ] && INIZIO=$(( $(wc -l < "$REGISTRO_CERTBOT") + 1 ))
    if ! "$CERTBOT" certonly --non-interactive --agree-tos --register-unsafely-without-email \
        --webroot --webroot-path "$CARTELLA_ACME" --cert-name "$NOME" "${OPZIONI[@]}" \
        --config-dir "$CONFIG_CERTBOT" --work-dir "$CARTELLA_DATI/letsencrypt" --logs-dir "$CARTELLA_REGISTRI/letsencrypt" \
        --deploy-hook "$DOPO_RINNOVO" >> "$CARTELLA_LAVORO/certbot.log" 2>&1 < /dev/null; then
        # solo le righe di questo tentativo: il motivo vero è nel "detail" di Let's Encrypt, non in "An unexpected error occurred"
        local QUESTA
        QUESTA="$(tail -n "+$INIZIO" "$REGISTRO_CERTBOT")"
        ULTIMO_ERRORE_CERTIFICATO="$(grep -oE '"detail": "[^"]+' <<< "$QUESTA" | tail -1 | cut -d'"' -f4)"
        [ -n "$ULTIMO_ERRORE_CERTIFICATO" ] || ULTIMO_ERRORE_CERTIFICATO="$(grep -A1 'An unexpected error occurred' <<< "$QUESTA" | tail -1)"
        [ -n "$ULTIMO_ERRORE_CERTIFICATO" ] || ULTIMO_ERRORE_CERTIFICATO="$(grep -E 'Detail:|Error|error' <<< "$QUESTA" | tail -1)"
        ULTIMO_ERRORE_CERTIFICATO="$(printf '%s' "$ULTIMO_ERRORE_CERTIFICATO" | sed 's/^[[:space:]]*//' | cut -c1-240)"
        # limite di Let's Encrypt (5 certificati in 7 giorni per lo stesso indirizzo): si dice quando si sblocca
        if grep -q 'rateLimited' <<< "$QUESTA"; then
            LIMITE_CERTIFICATO="$(grep -oE 'retry after [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}' <<< "$QUESTA" | tail -1 | sed 's/^retry after //')"
            [ -n "$LIMITE_CERTIFICATO" ] && LIMITE_CERTIFICATO="$LIMITE_CERTIFICATO UTC"
            [ -n "$LIMITE_CERTIFICATO" ] || LIMITE_CERTIFICATO="?"
        fi
        return 1
    fi
    registra_modifica certificato "$NOME"
    CERTIFICATO_FILE="$CONFIG_CERTBOT/live/$NOME/fullchain.pem"
    CHIAVE_FILE="$CONFIG_CERTBOT/live/$NOME/privkey.pem"
}

attiva_rinnovo() {
    # due volte al giorno: i certificati sull'IP durano sei giorni, quelli sul dominio novanta
    systemd_attivo || return 0
    cat > /etc/systemd/system/liberanos-rinnovo.service <<UNITA
[Unit]
Description=Liberanos - rinnovo dei certificati

[Service]
Type=oneshot
ExecStart=$CERTBOT renew --quiet --config-dir $CONFIG_CERTBOT --work-dir $CARTELLA_DATI/letsencrypt --logs-dir $CARTELLA_REGISTRI/letsencrypt
UNITA
    cat > /etc/systemd/system/liberanos-rinnovo.timer <<UNITA
[Unit]
Description=Liberanos - rinnovo dei certificati, due volte al giorno

[Timer]
OnCalendar=*-*-* 03,15:17:00
RandomizedDelaySec=45min
Persistent=true

[Install]
WantedBy=timers.target
UNITA
    registra_modifica file /etc/systemd/system/liberanos-rinnovo.service
    registra_modifica file /etc/systemd/system/liberanos-rinnovo.timer
    systemctl daemon-reload
    systemctl enable --now liberanos-rinnovo.timer >> "$CARTELLA_LAVORO/avvio.log" 2>&1
}
