# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Server già in uso con nginx: un solo file nostro, provato prima di ricaricare, tolto se qualcosa non va.
# shellcheck shell=bash

FILE_NGINX=""
COLLEGAMENTO_NGINX=""

percorsi_nginx() {
    # sites-available + collegamento in sites-enabled, oppure un file in conf.d
    local DOMINIO="$1" STRUTTURA="$2"
    if [ "$STRUTTURA" = "sites" ]; then
        FILE_NGINX="/etc/nginx/sites-available/liberanos-$DOMINIO.conf"
        COLLEGAMENTO_NGINX="/etc/nginx/sites-enabled/liberanos-$DOMINIO.conf"
    else
        FILE_NGINX="/etc/nginx/conf.d/liberanos-$DOMINIO.conf"
        COLLEGAMENTO_NGINX=""
    fi
}

nome_gia_servito() {
    # se il sottodominio è già di un altro sito, non lo si tocca
    local DOMINIO="$1" CONFIGURAZIONE
    CONFIGURAZIONE="$(nginx -T 2>/dev/null | grep -v "^# configuration file $FILE_NGINX:" )"
    grep -Eq "^[[:space:]]*server_name[^;]*[[:space:]]${DOMINIO//./\\.}([[:space:]]|;)" <<< "$CONFIGURAZIONE"
}

ricarica_nginx() {
    if systemd_attivo && systemctl is-active --quiet nginx; then
        systemctl reload nginx
    else
        nginx -s reload
    fi
}

applica_nginx() {
    # nuovo contenuto -> prova -> ricarica; al primo intoppo si torna esattamente a prima
    local CONTENUTO="$1" COPIA="" PROVVISORIO
    if [ -f "$FILE_NGINX" ]; then
        install -d -m 0700 "$CARTELLA_DATI/copie/nginx"
        COPIA="$CARTELLA_DATI/copie/nginx/$(basename "$FILE_NGINX").$(date +%Y%m%d%H%M%S)"
        cp -p -- "$FILE_NGINX" "$COPIA"
    fi
    PROVVISORIO="$(mktemp "$(dirname "$FILE_NGINX")/.liberanos.XXXXXX")" || return 1
    printf '%s\n' "$CONTENUTO" > "$PROVVISORIO"
    chmod 0644 "$PROVVISORIO"
    mv -f -- "$PROVVISORIO" "$FILE_NGINX"
    if [ -n "$COLLEGAMENTO_NGINX" ] && [ ! -L "$COLLEGAMENTO_NGINX" ]; then
        ln -s -- "$FILE_NGINX" "$COLLEGAMENTO_NGINX"
    fi
    if ! nginx -t >> "$CARTELLA_LAVORO/nginx.log" 2>&1; then
        annota "nginx -t fallito: ripristino"
        ripristina_nginx "$COPIA"
        return 1
    fi
    if ! ricarica_nginx >> "$CARTELLA_LAVORO/nginx.log" 2>&1; then
        annota "ricarica nginx fallita: ripristino"
        ripristina_nginx "$COPIA"
        ricarica_nginx >> "$CARTELLA_LAVORO/nginx.log" 2>&1
        return 1
    fi
    if [ -z "$COPIA" ]; then
        registra_modifica file "$FILE_NGINX"
        [ -z "$COLLEGAMENTO_NGINX" ] || registra_modifica collegamento "$COLLEGAMENTO_NGINX"
    fi
    return 0
}

ripristina_nginx() {
    local COPIA="${1:-}"
    if [ -n "$COPIA" ] && [ -f "$COPIA" ]; then
        cp -p -- "$COPIA" "$FILE_NGINX"
    else
        rm -f -- "$FILE_NGINX"
        [ -z "$COLLEGAMENTO_NGINX" ] || rm -f -- "$COLLEGAMENTO_NGINX"
    fi
}

contenuto_nginx() {
    # fase "acme": solo la verifica di Let's Encrypt e il rimando a https. Fase "completa": anche il 443 verso il servizio locale
    local FASE="$1" DOMINIO="$2" PORTA_LOCALE="$3" IPV6="$4" ASCOLTO_80="listen 80;" ASCOLTO_443="listen 443 ssl;"
    if [ "$IPV6" = "si" ]; then
        ASCOLTO_80=$'listen 80;\n    listen [::]:80;'
        ASCOLTO_443=$'listen 443 ssl;\n    listen [::]:443 ssl;'
    fi
    cat <<NGINX
# Liberanos - file creato dalla procedura il $(date '+%d/%m/%Y %H:%M'); il disinstallatore lo rimuove.
# Serve solo $DOMINIO: gli altri siti di questo server non sono toccati.

server {
    $ASCOLTO_80
    server_name $DOMINIO;
    server_tokens off;

    location ^~ /.well-known/acme-challenge/ {
        root $CARTELLA_ACME;
        default_type text/plain;
    }

    location / {
        return 301 https://\$host\$request_uri;
    }
}
NGINX
    [ "$FASE" = "completa" ] || return 0
    cat <<NGINX

server {
    $ASCOLTO_443
    server_name $DOMINIO;
    server_tokens off;

    ssl_certificate $CERTIFICATO_FILE;
    ssl_certificate_key $CHIAVE_FILE;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:liberanos_ssl:2m;

    client_max_body_size 1m;

    location / {
        proxy_pass http://127.0.0.1:$PORTA_LOCALE;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 120s;
    }
}
NGINX
}

tipo_icona() {
    case "$1" in
        png) printf 'image/png' ;;
        jpg) printf 'image/jpeg' ;;
        webp) printf 'image/webp' ;;
        *) printf 'image/svg+xml' ;;
    esac
}

contenuto_nginx_chat() {
    # la chat su / e Liberanos (procedura, Cruscotto) sui suoi percorsi, con lo stesso certificato
    # $1 = si se questo file è il sito predefinito del server; poi coppie "nome|certificato|chiave"
    local PREDEFINITO="$1"
    shift
    local NOMI=() VOCE NOME CERT CHIAVE ASCOLTO_80 ASCOLTO_443 DEF="" TIPO
    [ "$PREDEFINITO" = "si" ] && DEF=" default_server"
    ASCOLTO_80="listen 80$DEF;"
    [ "$IPV6" = "si" ] && ASCOLTO_80+=$'\n    listen [::]:80'"$DEF;"
    TIPO="$(tipo_icona "$ICONA_CHAT")"
    for VOCE in "$@"; do NOMI+=("${VOCE%%|*}"); done
    # la chiave che nginx aggiunge alle richieste di anteprima del Guardrail; il servizio accetta solo quelle
    local CHIAVE_GUARDRAIL="${CHIAVE_ANTEPRIMA:-}"
    if ! [[ "$CHIAVE_GUARDRAIL" =~ ^[a-f0-9]{48}$ ]]; then
        CHIAVE_GUARDRAIL="$(python3 -I "${RADICE_PACCHETTO:-$CARTELLA_PROGRAMMA/attuale}/avvio/cruscotto.py" guardrail 2>/dev/null | tail -1)"
    fi
    [[ "$CHIAVE_GUARDRAIL" =~ ^[a-f0-9]{48}$ ]] || CHIAVE_GUARDRAIL="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
    cat <<NGINX
# Liberanos - file creato dalla procedura il $(date '+%d/%m/%Y %H:%M'); il disinstallatore lo rimuove.
# La chat ($NOME_CHAT_NGINX) risponde su /, la procedura e il Cruscotto di Liberanos sui loro percorsi.

map \$http_upgrade \$liberanos_connessione {
    default upgrade;
    ''      close;
}

limit_req_zone \$binary_remote_addr zone=liberanos_chat_accesso:10m rate=10r/m;
limit_req_zone \$binary_remote_addr zone=liberanos_guardrail:10m rate=60r/m;

server {
    $ASCOLTO_80
    server_name ${NOMI[*]};
    server_tokens off;

    location ^~ /.well-known/acme-challenge/ {
        root $CARTELLA_ACME;
        default_type text/plain;
    }

    location / {
        return 301 https://\$host\$request_uri;
    }
}
NGINX
    for VOCE in "$@"; do
        IFS='|' read -r NOME CERT CHIAVE <<< "$VOCE"
        ASCOLTO_443="listen 443 ssl$DEF;"
        [ "$IPV6" = "si" ] && ASCOLTO_443+=$'\n    listen [::]:443 ssl'"$DEF;"
        DEF=""
        cat <<NGINX

server {
    $ASCOLTO_443
    server_name $NOME;
    server_tokens off;

    ssl_certificate $CERT;
    ssl_certificate_key $CHIAVE;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:liberanos_ssl:4m;
    ssl_session_tickets off;

    client_max_body_size 50m;
    gzip on;
    gzip_vary on;
    gzip_proxied any;
    gzip_min_length 1024;
    gzip_types text/css application/javascript application/json image/svg+xml;

    location = /marchio/icona {
        alias $CARTELLA_CHAT/marchio/icona.$ICONA_CHAT;
        types { }
        default_type $TIPO;
        add_header Content-Security-Policy "default-src 'none'; style-src 'unsafe-inline'" always;
        add_header X-Content-Type-Options nosniff always;
        expires 1h;
    }
    location = /assets/logo.svg {
        alias $CARTELLA_CHAT/marchio/icona.$ICONA_CHAT;
        types { }
        default_type $TIPO;
        add_header Content-Security-Policy "default-src 'none'; style-src 'unsafe-inline'" always;
        add_header X-Content-Type-Options nosniff always;
        expires 1h;
    }
    location = /marchio/liberanos-chat.css {
        alias $CARTELLA_CHAT/marchio/liberanos-chat.css;
        expires 1h;
    }

    # Guardrail: la finestra di approvazione nella chat e la sua anteprima, solo con una sessione valida di LibreChat
    location = /liberanos/guardrail/approvazione.js {
        alias $CARTELLA_CHAT/guardrail/approvazione.js;
        types { }
        default_type "text/javascript; charset=utf-8";
        add_header X-Content-Type-Options nosniff always;
        add_header Cache-Control "no-cache" always;
    }
    location ~ ^/liberanos/guardrail/(anteprima|stato|lasciapassare)\$ {
        auth_request /liberanos/guardrail/sessione;
        limit_req zone=liberanos_guardrail burst=30 nodelay;
        limit_req_status 429;
        proxy_pass http://127.0.0.1:$PORTA_SERVIZIO/api/guardrail/\$1;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Authorization \$http_authorization;
        proxy_set_header Cookie "";
        proxy_set_header X-Liberanos-Guardrail "$CHIAVE_GUARDRAIL";
        client_max_body_size 512k;
    }
    location = /liberanos/guardrail/sessione {
        internal;
        proxy_pass http://127.0.0.1:$PORTA_CHAT/api/user;
        proxy_http_version 1.1;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Authorization \$http_authorization;
        proxy_set_header Cookie "";
    }

    location ~ ^/(comune|lingue|benvenuto|accesso|controllo|procedura|dashboard|cruscotto|stato)(/|\$) {
        proxy_pass http://127.0.0.1:$PORTA_SERVIZIO;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 120s;
        client_max_body_size 1m;
    }
    location ~ ^/api/(sessione|accesso|esci|procedura|cruscotto)(/|\$) {
        proxy_pass http://127.0.0.1:$PORTA_SERVIZIO;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 120s;
        client_max_body_size 1m;
    }

    location = /api/auth/login {
        limit_req zone=liberanos_chat_accesso burst=5 nodelay;
        limit_req_status 429;
        proxy_pass http://127.0.0.1:$PORTA_CHAT;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }

    location / {
        proxy_pass http://127.0.0.1:$PORTA_CHAT;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$liberanos_connessione;
        proxy_set_header Accept-Encoding "";
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 900s;
        proxy_send_timeout 900s;
        sub_filter '<base href="/" />' '<base href="/" /><link rel="stylesheet" href="/marchio/liberanos-chat.css" /><script src="/liberanos/guardrail/approvazione.js"></script>';
        sub_filter '<title>LibreChat</title>' '<title>$NOME_CHAT_NGINX</title>';
        sub_filter 'href="assets/favicon-32x32.png"' 'href="/marchio/icona"';
        sub_filter 'href="assets/favicon-16x16.png"' 'href="/marchio/icona"';
        sub_filter 'href="assets/apple-touch-icon-180x180.png"' 'href="/marchio/icona"';
        sub_filter_once on;
    }
}
NGINX
    done
}
