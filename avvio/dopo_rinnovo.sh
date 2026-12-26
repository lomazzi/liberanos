#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Eseguito da certbot dopo ogni rinnovo. Chi usa il certificato deve rileggerlo:
# nginx con un reload, il servizio della procedura (quando tiene lui la 443) con un riavvio.

if systemctl is-active --quiet nginx 2>/dev/null; then
    nginx -t >/dev/null 2>&1 && systemctl reload nginx
fi
if grep -q '^LoadCredential=certificato:' /etc/systemd/system/liberanos-procedura.service 2>/dev/null; then
    systemctl try-restart liberanos-procedura
fi
exit 0
