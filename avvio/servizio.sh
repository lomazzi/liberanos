# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Il servizio della procedura (pagine, accesso, procedura guidata) e il suo esecutore lato root.
# Incluso da avvia.sh e da installa_chat.sh.
# shellcheck shell=bash

readonly DATI_PROCEDURA_SYSTEMD="/var/lib/private/$UNITA_PROCEDURA"

cartella_dati_procedura() {
    # dove il servizio scrive i dati della procedura: con systemd è la sua StateDirectory, senza è una cartella nostra
    if systemd_attivo; then
        printf '%s' "$DATI_PROCEDURA_SYSTEMD"
    else
        printf '%s' "$CARTELLA_DATI/procedura"
    fi
}

argomenti_servizio() {
    # $1 = chiaro | cifrato | locale:PORTA ; con systemd i file riservati arrivano come credenziali (%d)
    local MODO="$1" CREDENZIALI="$2"
    local ACCESSO="$CARTELLA_CONFIG/accesso.json" CERT="$CERTIFICATO_FILE" CHIAVE="$CHIAVE_FILE"
    if [ "$CREDENZIALI" = "si" ]; then
        ACCESSO="%d/accesso"
        CERT="%d/certificato"
        CHIAVE="%d/chiave"
    fi
    local DATI="$CARTELLA_DATI/procedura"
    [ "$CREDENZIALI" = "si" ] && DATI="/var/lib/$UNITA_PROCEDURA"
    printf '%s ' --radice "$CARTELLA_PROGRAMMA/attuale/web" --stato "$CARTELLA_DATI/stato" --acme "$CARTELLA_ACME"
    case "$MODO" in
        chiaro) printf '%s ' --inizio /controllo/ --http 80 ;;
        cifrato) printf '%s ' --inizio /benvenuto/ --http 80 --verso-https --https 443 --certificato "$CERT" --chiave "$CHIAVE" --accesso "$ACCESSO" --dati "$DATI" ;;
        locale:*) printf '%s ' --inizio /benvenuto/ --locale "127.0.0.1:${MODO#locale:}" --accesso "$ACCESSO" --dati "$DATI" ;;
    esac
}

avvia_servizio() {
    # con systemd: utente dinamico senza privilegi, sola lettura del sistema, credenziali passate da systemd
    local MODO="$1" UNITA="/etc/systemd/system/$UNITA_PROCEDURA.service" CAPACITA="" CREDENZIALI="" GRUPPO_LETTURA=""
    if declare -F ferma_rapporto_web >/dev/null; then
        ferma_rapporto_web
    fi
    # come gira il servizio adesso: l'installazione della chat ne ritrova la porta locale
    printf '%s\n' "$MODO" > "$CARTELLA_DATI/modo-servizio"
    if ! systemd_attivo; then
        ferma_processo "$(cat "$CARTELLA_LAVORO/servizio.pid" 2>/dev/null)"
        install -d -m 0700 "$CARTELLA_DATI/procedura"
        # shellcheck disable=SC2046
        setsid python3 -I "$CARTELLA_PROGRAMMA/attuale/servizio/servizio.py" $(argomenti_servizio "$MODO" no) \
            >> "$CARTELLA_LAVORO/avvio.log" 2>&1 < /dev/null 8>&- 9>&- &
        printf '%s\n' "$!" > "$CARTELLA_LAVORO/servizio.pid"
        attendi_servizio "$MODO"
        return
    fi
    # il gruppo che può leggere copie di sicurezza e rapporti, perché il Cruscotto li possa far scaricare
    getent group liberanos-copie >/dev/null 2>&1 && GRUPPO_LETTURA="liberanos-copie"
    case "$MODO" in
        chiaro) CAPACITA="CAP_NET_BIND_SERVICE" ;;
        cifrato) CAPACITA="CAP_NET_BIND_SERVICE"
                 CREDENZIALI=$'LoadCredential=accesso:'"$CARTELLA_CONFIG/accesso.json"$'\nLoadCredential=certificato:'"$CERTIFICATO_FILE"$'\nLoadCredential=chiave:'"$CHIAVE_FILE" ;;
        locale:*) CREDENZIALI="LoadCredential=accesso:$CARTELLA_CONFIG/accesso.json" ;;
    esac
    cat > "$UNITA" <<UNITA
# Liberanos - procedura guidata. Creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - procedura guidata
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 -I $CARTELLA_PROGRAMMA/attuale/servizio/servizio.py $(argomenti_servizio "$MODO" si)
$CREDENZIALI
DynamicUser=yes
${GRUPPO_LETTURA:+SupplementaryGroups=$GRUPPO_LETTURA}
StateDirectory=$UNITA_PROCEDURA
StateDirectoryMode=0700
${CAPACITA:+AmbientCapabilities=$CAPACITA}
CapabilityBoundingSet=$CAPACITA
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native
UMask=0077
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
UNITA
    grep -q "|file|$UNITA\$" "$REGISTRO_MODIFICHE" 2>/dev/null || registra_modifica file "$UNITA"
    if ! grep -q "|cartella|$DATI_PROCEDURA_SYSTEMD\$" "$REGISTRO_MODIFICHE" 2>/dev/null; then
        registra_modifica cartella "$DATI_PROCEDURA_SYSTEMD"
        registra_modifica collegamento "/var/lib/$UNITA_PROCEDURA"
    fi
    systemctl daemon-reload
    systemctl enable "$UNITA_PROCEDURA" >> "$CARTELLA_LAVORO/avvio.log" 2>&1
    systemctl restart "$UNITA_PROCEDURA" >> "$CARTELLA_LAVORO/avvio.log" 2>&1
    attendi_servizio "$MODO"
}

attendi_servizio() {
    # il servizio deve rispondere entro 15 secondi, altrimenti è un errore da mostrare
    # qualsiasi risposta HTTP va bene (anche il rimando a https); in modalità cifrata deve rispondere anche il 443
    local MODO="$1" PORTA=80 CIFRATO=no TENTATIVO
    case "$MODO" in
        locale:*) PORTA="${MODO#locale:}" ;;
        cifrato) CIFRATO=si ;;
    esac
    for TENTATIVO in $(seq 1 15); do
        if python3 -I - "$PORTA" "$CIFRATO" 2>/dev/null <<'PYTHON'
import http.client, ssl, sys
porta, cifrato = int(sys.argv[1]), sys.argv[2] == "si"
connessione = http.client.HTTPConnection("127.0.0.1", porta, timeout=2)
connessione.request("GET", "/api/sessione")
connessione.getresponse().read()
if cifrato:
    contesto = ssl.create_default_context()
    contesto.check_hostname = False
    contesto.verify_mode = ssl.CERT_NONE
    sicura = http.client.HTTPSConnection("127.0.0.1", 443, timeout=2, context=contesto)
    sicura.request("GET", "/api/sessione")
    sicura.getresponse().read()
PYTHON
        then
            return 0
        fi
        sleep 1
    done
    annota "il servizio non risponde (tentativi: $TENTATIVO)"
    [ "${SERVIZIO_ESCE_SE_FALLISCE:-1}" -eq 1 ] || return 1
    dice_errore avvio.servizio_fallito
    scrivi_stato_web errore "" servizio
    exit 1
}

scrivi_unita() {
    # $1 = file, poi il contenuto; annotato una volta sola per il disinstallatore
    local FILE="/etc/systemd/system/$1"
    printf '%s\n' "$2" > "$FILE"
    grep -q "|file|$FILE\$" "$REGISTRO_MODIFICHE" 2>/dev/null || registra_modifica file "$FILE"
}

installa_esecutore() {
    # systemd osserva la cartella del servizio: quando compare la richiesta, root avvia l'installazione della chat
    if ! getent group liberanos-copie >/dev/null 2>&1; then
        groupadd --system liberanos-copie && registra_modifica gruppo liberanos-copie
    fi
    systemd_attivo || return 0
    local PERCORSO="$DATI_PROCEDURA_SYSTEMD/avvia-installazione"
    cat > /etc/systemd/system/liberanos-esegui.path <<UNITA
# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - attesa della richiesta di installazione

[Path]
PathExists=$PERCORSO
Unit=liberanos-esegui.service

[Install]
WantedBy=multi-user.target
UNITA
    cat > /etc/systemd/system/liberanos-esegui.service <<UNITA
# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - installazione della chat
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash $CARTELLA_PROGRAMMA/attuale/avvio/installa_chat.sh
TimeoutStartSec=3h
UNITA
    local UNITA
    for UNITA in /etc/systemd/system/liberanos-esegui.path /etc/systemd/system/liberanos-esegui.service; do
        grep -q "|file|$UNITA\$" "$REGISTRO_MODIFICHE" 2>/dev/null || registra_modifica file "$UNITA"
    done
    # le richieste del Cruscotto, lo stato che la pagina mostra, la copia di sicurezza di ogni notte
    scrivi_unita liberanos-azioni.path "# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - richieste del Cruscotto

[Path]
PathExistsGlob=$DATI_PROCEDURA_SYSTEMD/richieste/*.json
Unit=liberanos-azioni.service

[Install]
WantedBy=multi-user.target"
    scrivi_unita liberanos-azioni.service "# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - esecuzione delle richieste del Cruscotto
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash $CARTELLA_PROGRAMMA/attuale/avvio/azioni.sh
TimeoutStartSec=2h"
    scrivi_unita liberanos-stato.service "# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - stato per il Cruscotto

[Service]
Type=oneshot
ExecStart=/bin/bash $CARTELLA_PROGRAMMA/attuale/avvio/azioni.sh --stato"
    scrivi_unita liberanos-stato.timer "# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - stato per il Cruscotto, ogni dieci minuti

[Timer]
OnBootSec=2min
OnUnitActiveSec=10min

[Install]
WantedBy=timers.target"
    scrivi_unita liberanos-copia.service "# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - copia di sicurezza della chat
ConditionPathExists=$CARTELLA_PROGRAMMA/chat/.env

[Service]
Type=oneshot
ExecStart=/bin/bash $CARTELLA_PROGRAMMA/attuale/avvio/copia_sicurezza.sh --automatica"
    scrivi_unita liberanos-copia.timer "# Liberanos - creato da avvia.sh, rimosso dal disinstallatore.
[Unit]
Description=Liberanos - copia di sicurezza, ogni notte

[Timer]
OnCalendar=*-*-* 03:41:00
RandomizedDelaySec=30min
Persistent=true

[Install]
WantedBy=timers.target"
    systemctl daemon-reload
    systemctl enable --now liberanos-esegui.path liberanos-azioni.path liberanos-stato.timer liberanos-copia.timer >> "$CARTELLA_LAVORO/avvio.log" 2>&1
}
