#!/usr/bin/env bash
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
#
# Esegue come root le richieste lasciate dal Cruscotto (systemd: liberanos-azioni.path) e aggiorna lo stato
# che la pagina mostra (liberanos-stato.timer). Ogni richiesta ha il suo file di avanzamento in stato/azioni/.
#
# uso (come root): bash /opt/liberanos/attuale/avvio/azioni.sh            (tutte le richieste in coda)
#                  bash /opt/liberanos/attuale/avvio/azioni.sh --stato    (solo lo stato per la pagina)

set -uo pipefail
export LC_ALL=C

RADICE_PACCHETTO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export LIBERANOS_REGISTRO="${LIBERANOS_REGISTRO:-/var/log/liberanos/cruscotto.log}"
LIBERANOS_SOLO_FUNZIONI=1
# shellcheck source=avvio/installa_chat.sh
source "$RADICE_PACCHETTO/avvio/installa_chat.sh"

readonly CARTELLA_AZIONI="$CARTELLA_DATI/stato/azioni"
readonly CARTELLA_COPIE="$CARTELLA_DATI/salvataggi"
readonly PAROLE_DISINSTALLA="DISINSTALLA UNINSTALL DESINSTALLER DEINSTALLIEREN"
RICHIESTA=""
ID_RICHIESTA=""

aiuto_python_json() {
    python3 -I -c 'import json,sys; print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2" 2>/dev/null
}

cruscotto_py() {
    python3 -I "$RADICE_PACCHETTO/avvio/cruscotto.py" "$@"
}

aggiorna_stato() {
    cruscotto_py stato >> "$REGISTRO_INSTALLAZIONE" 2>&1 || annota "stato del Cruscotto non scritto"
}

campo_richiesta() {
    aiuto_python campo "$RICHIESTA" "$1"
}

rifiuto_da_json() {
    # cruscotto.py risponde con {"errore": chiave, "parametri": {...}}: diventa l'errore del passo
    local TESTO="$1" CHIAVE PARAMETRI=()
    CHIAVE="$(python3 -I -c 'import json,sys; print(json.loads(sys.argv[1]).get("errore","cruscotto.errore.generico"))' "$TESTO" 2>/dev/null)"
    mapfile -t PARAMETRI < <(python3 -I -c 'import json,sys
for k, v in (json.loads(sys.argv[1]).get("parametri") or {}).items(): print(f"{k}={v}")' "$TESTO" 2>/dev/null)
    fallisce "${CHIAVE:-cruscotto.errore.generico}" "${PARAMETRI[@]}"
}

carica_contesto() {
    # quello che l'installazione ha lasciato: porte, origine, dominio, versione, presenza del codice
    local NOME VALORE
    [ -f "$FILE_CHAT" ] || { fallisce cruscotto.errore.chat_assente; return 1; }
    while IFS='=' read -r NOME VALORE; do
        case "$NOME" in
            PORTA_CHAT|PORTA_SERVIZIO) [[ "$VALORE" =~ ^[0-9]{2,5}$ ]] && printf -v "$NOME" '%s' "$VALORE" ;;
            ORIGINE) [[ "$VALORE" =~ ^https://[A-Za-z0-9.:-]+$ ]] && ORIGINE="$VALORE" ;;
            DOMINIO_ATTIVO) DOMINIO_ATTIVO="$VALORE" ;;
            CODICE) [ "$VALORE" = "si" ] && CODICE_ATTIVO="si" ;;
        esac
    done < "$FILE_CHAT"
    MODALITA="$(valore_ambiente modalita)"
    INDIRIZZO="$(valore_ambiente indirizzo)"
    DOMINIO_FISSO="$(valore_ambiente dominio)"
    ESITO_CONTROLLO="$(valore_ambiente esito)"
    STRUTTURA="$(valore_ambiente struttura_nginx)"
    [ "$(valore_ambiente ipv6_80)" = "si" ] && IPV6="si"
    NOME_CHAT="$(valore_procedura aspetto.nome)"
    NOME_CHAT_NGINX="$(printf '%s' "$NOME_CHAT" | tr -d "\"'\\\\\$;{}" | sed 's/&/\&amp;/g')"
    return 0
}

applica_nginx_chat() {
    # il nome e l'icona della chat stanno anche nel file di nginx
    local VOCI=()
    if [ -n "$DOMINIO_FISSO" ]; then
        percorsi_nginx "$DOMINIO_FISSO" "$STRUTTURA"
        VOCI=("$DOMINIO_FISSO|$CONFIG_CERTBOT/live/liberanos-$DOMINIO_FISSO/fullchain.pem|$CONFIG_CERTBOT/live/liberanos-$DOMINIO_FISSO/privkey.pem")
        applica_nginx "$(contenuto_nginx_chat no "${VOCI[@]}")"
    else
        percorsi_nginx chat sites
        mapfile -t VOCI < <(voci_nginx_vuoto)
        applica_nginx "$(contenuto_nginx_chat si "${VOCI[@]}")"
    fi
}

# ------------------------------------------------------------------ passi comuni

passo_azione() {
    # come esegui_passo dell'installazione, ma un errore chiude la richiesta, non tutto il programma
    local PASSO="$1"
    shift
    stato passo "$PASSO" in_corso
    ERRORE_CHIAVE=""
    ERRORE_PARAMETRI=()
    "$@"
    local ESITO=$?
    case "$ESITO" in
        0) stato passo "$PASSO" fatto; return 0 ;;
        3) stato passo "$PASSO" saltato; return 0 ;;
    esac
    stato passo "$PASSO" errore
    stato errore "$PASSO" "${ERRORE_CHIAVE:-cruscotto.errore.generico}" "${ERRORE_PARAMETRI[@]}" "registro=$REGISTRO_INSTALLAZIONE"
    return 1
}

verifica_richiesta() {
    local ESITO
    if ! ESITO="$(cruscotto_py applica "$RICHIESTA" 2>> "$REGISTRO_INSTALLAZIONE")"; then
        rifiuto_da_json "$ESITO"
        return 1
    fi
    return 0
}

ricomponi() {
    # i file della chat dai dati aggiornati; le chiavi passate per la verifica escono subito dalla copia di root
    install -m 0644 "$RADICE_PACCHETTO/chat/docker-compose.yml" "$CARTELLA_CHAT/docker-compose.yml"
    prepara_guardrail || { fallisce installa.errore.guardrail "registro=$REGISTRO_INSTALLAZIONE"; return 1; }
    if ! ICONA_CHAT="$(python3 -I "$RADICE_PACCHETTO/avvio/componi.py" --pacchetto "$RADICE_PACCHETTO" --dati "$COPIA_PROCEDURA" \
            --chat "$CARTELLA_CHAT" --porta "$PORTA_CHAT" --origine "$ORIGINE" --codice "${CODICE_ATTIVO:-no}" \
            --potenziamenti "$FILE_POTENZIAMENTI" 2>> "$REGISTRO_INSTALLAZIONE")"; then
        aiuto_python ripulisci_segreti "$COPIA_PROCEDURA" >> "$REGISTRO_INSTALLAZIONE" 2>&1
        fallisce installa.errore.configurazione "registro=$REGISTRO_INSTALLAZIONE"
        return 1
    fi
    aiuto_python ripulisci_segreti "$COPIA_PROCEDURA" >> "$REGISTRO_INSTALLAZIONE" 2>&1
    in_compose config -q >> "$REGISTRO_INSTALLAZIONE" 2>&1 || { fallisce installa.errore.configurazione "registro=$REGISTRO_INSTALLAZIONE"; return 1; }
    applica_nginx_chat || { fallisce installa.errore.nginx "registro=$CARTELLA_REGISTRI/nginx.log"; return 1; }
    return 0
}

documenti_attivi() {
    [[ ",$(valore_env COMPOSE_PROFILES)," == *",documenti,"* ]]
}

scarica_mancanti() {
    # le immagini che mancano (potenziamenti appena accesi, versioni nuove dopo un aggiornamento) con la loro barra
    local RIGHE=() RIGA SERVIZIO IMMAGINE SERVIZI=(mongodb api)
    documenti_attivi && SERVIZI+=(vectordb rag_api)
    [ "${CODICE_ATTIVO:-no}" = "si" ] && SERVIZI+=("${SERVIZI_CODICE[@]}")
    mapfile -t RIGHE < <(aiuto_python immagini_compose "$CARTELLA_CHAT/docker-compose.yml" "$CARTELLA_CHAT/.env" "${SERVIZI[@]}")
    for RIGA in "${RIGHE[@]}"; do
        read -r SERVIZIO IMMAGINE <<< "$RIGA"
        docker image inspect "$IMMAGINE" >/dev/null 2>&1 && continue
        scarica_immagine scarica "$SERVIZIO" "$IMMAGINE" "$(nome_immagine "$IMMAGINE")" || { fallisce installa.errore.immagini "nome=$SERVIZIO"; return 1; }
    done
    return 0
}

ruoli_in_mongo() {
    local ESITO
    if ! ESITO="$(cruscotto_py sincronizza ruoli 2>> "$REGISTRO_INSTALLAZIONE")"; then
        rifiuto_da_json "$ESITO"
        return 1
    fi
    sotto permessi ruoli fatto installa.sotto.ruoli "ruoli=$(aiuto_python_json "$ESITO" ruoli)" "utenti=$(aiuto_python_json "$ESITO" utenti)"
    return 0
}

riavvia_chat() {
    # profili attivi su, poi LibreChat ricreato perché rilegga configurazione e ruoli
    local CONTENITORI=(liberanos-mongo:MongoDB liberanos-api:LibreChat)
    in_compose up -d --remove-orphans >> "$REGISTRO_INSTALLAZIONE" 2>&1 || { fallisce installa.errore.avvio "registro=$REGISTRO_INSTALLAZIONE"; return 1; }
    in_compose up -d --force-recreate guardrail api >> "$REGISTRO_INSTALLAZIONE" 2>&1
    CONTENITORI+=(liberanos-guardrail:Guardrail)
    documenti_attivi && CONTENITORI+=(liberanos-vectordb:"PostgreSQL pgvector" liberanos-rag:"RAG API")
    attendi_container riavvio 420 "${CONTENITORI[@]}" || { fallisce installa.errore.avvio "registro=$REGISTRO_INSTALLAZIONE"; return 1; }
    return 0
}

assistenti_pronti() {
    local ESITO
    if ! ESITO="$(cruscotto_py sincronizza 2>> "$REGISTRO_INSTALLAZIONE")"; then
        rifiuto_da_json "$ESITO"
        return 1
    fi
    if grep -q '"assistenti"' <<< "$ESITO" && ! python3 -I -c 'import json,sys; a=json.loads(sys.argv[1]).get("assistenti",{}); sys.exit(0 if all(v=="ok" for v in a.values()) else 1)' "$ESITO"; then
        stato avviso cruscotto.avviso.assistenti "dettaglio=$(python3 -I -c 'import json,sys; print(json.loads(sys.argv[1]).get("assistenti"))' "$ESITO" | cut -c1-120)"
    fi
    return 0
}

chiudi_con() {
    # passi di una modifica alla configurazione: verifica, file, immagini, permessi, riavvio, assistenti
    passo_azione esame verifica_richiesta || return 1
    passo_azione configurazione ricomponi || return 1
    passo_azione scarica scarica_mancanti || return 1
    passo_azione permessi ruoli_in_mongo || return 1
    passo_azione riavvio riavvia_chat || return 1
    passo_azione assistenti assistenti_pronti || return 1
}

# ------------------------------------------------------------------ azioni

applica_guardrail() {
    # impostazioni controllate da root e riscritte: il Guardrail se ne accorge alla richiesta dopo, senza riavvii
    local ESITO
    if ! ESITO="$(cruscotto_py applica "$RICHIESTA" 2>> "$REGISTRO_INSTALLAZIONE")"; then
        rifiuto_da_json "$ESITO"
        return 1
    fi
    return 0
}

verifica_guardrail() {
    local TENTATIVO
    for TENTATIVO in 1 2 3 4 5 6; do
        guardrail_risponde && return 0
        sleep 5
    done
    fallisce cruscotto.errore.guardrail_fermo
    return 1
}

azione_guardrail() {
    stato inizia esame guardrail
    carica_contesto || return 1
    passo_azione esame applica_guardrail || return 1
    passo_azione guardrail verifica_guardrail || return 1
}

azione_configurazione() {
    stato inizia esame configurazione scarica permessi riavvio assistenti
    carica_contesto || return 1
    chiudi_con
}

dati_account() {
    local ESITO RIGA
    if ! ESITO="$(cruscotto_py account "$RICHIESTA" 2>> "$REGISTRO_INSTALLAZIONE")"; then
        rifiuto_da_json "$ESITO"
        return 1
    fi
    while IFS='=' read -r RIGA VALORE_RIGA; do
        case "$RIGA" in
            email) ACCOUNT_EMAIL="$VALORE_RIGA" ;;
            nome) ACCOUNT_NOME="$VALORE_RIGA" ;;
            utente) ACCOUNT_UTENTE="$VALORE_RIGA" ;;
            admin) ACCOUNT_ADMIN="$VALORE_RIGA" ;;
        esac
    done <<< "$ESITO"
    return 0
}

amministratori() {
    mongo_esegui 'print(db.getSiblingDB("LibreChat").users.countDocuments({role: "ADMIN"}))'
}

crea_account() {
    local PRESENTE
    PRESENTE="$(mongo_esegui 'print(db.getSiblingDB("LibreChat").users.countDocuments({ $or: [{ email: process.env.EMAIL_CERCATA }] }))' "EMAIL_CERCATA=$ACCOUNT_EMAIL")"
    [ "$PRESENTE" = "0" ] || { fallisce cruscotto.errore.account_esiste "email=$ACCOUNT_EMAIL"; return 1; }
    # la password arriva da stdin, letta dal file della richiesta: mai tra gli argomenti
    if ! { aiuto_python segreto "$RICHIESTA" dati.password; printf '\n'; } \
            | in_compose exec -T api npm run create-user -- "$ACCOUNT_EMAIL" "$ACCOUNT_NOME" "$ACCOUNT_UTENTE" --email-verified=true >> "$REGISTRO_INSTALLAZIONE" 2>&1; then
        fallisce installa.errore.admin "registro=$REGISTRO_INSTALLAZIONE"
        return 1
    fi
    return 0
}

nuova_password() {
    # hash bcrypt fatto dentro LibreChat (stessa libreria che lo verifica), poi scritto in MongoDB; le sessioni aperte si chiudono
    local HASH ESITO
    HASH="$(aiuto_python segreto "$RICHIESTA" dati.password | docker exec -i -w /app/api liberanos-api node -e \
        "const b=require('bcryptjs');let d='';process.stdin.on('data',c=>d+=c).on('end',()=>process.stdout.write(b.hashSync(d,10)))" 2>> "$REGISTRO_INSTALLAZIONE")"
    [[ "$HASH" == \$2* ]] || { fallisce cruscotto.errore.password "registro=$REGISTRO_INSTALLAZIONE"; return 1; }
    # l'hash passa come variabile ereditata (solo il nome tra gli argomenti)
    export NUOVO_HASH="$HASH"
    ESITO="$(mongo_esegui '
        const c = db.getSiblingDB("LibreChat");
        const u = c.users.findOne({ email: process.env.EMAIL_CERCATA });
        if (!u) { print("assente"); } else {
          c.users.updateOne({ _id: u._id }, { $set: { password: process.env.NUOVO_HASH } });
          c.sessions.deleteMany({ user: u._id });
          print("ok");
        }' "EMAIL_CERCATA=$ACCOUNT_EMAIL" NUOVO_HASH)"
    unset NUOVO_HASH
    [ "$ESITO" = "ok" ] || { fallisce cruscotto.errore.account_assente "email=$ACCOUNT_EMAIL"; return 1; }
    return 0
}

elimina_account() {
    local ESITO
    ESITO="$(mongo_esegui '
        const c = db.getSiblingDB("LibreChat");
        const u = c.users.findOne({ email: process.env.EMAIL_CERCATA });
        if (!u) { print("assente"); }
        else if (u.role === "ADMIN" && c.users.countDocuments({ role: "ADMIN" }) < 2) { print("ultimo"); }
        else {
          const id = String(u._id);
          c.conversations.deleteMany({ user: id });
          c.messages.deleteMany({ user: id });
          c.sessions.deleteMany({ user: u._id });
          c.users.deleteOne({ _id: u._id });
          print("ok");
        }' "EMAIL_CERCATA=$ACCOUNT_EMAIL")"
    case "$ESITO" in
        ok) return 0 ;;
        ultimo) fallisce cruscotto.errore.ultimo_admin; return 1 ;;
        *) fallisce cruscotto.errore.account_assente "email=$ACCOUNT_EMAIL"; return 1 ;;
    esac
}

ruolo_admin() {
    local ESITO
    ESITO="$(mongo_esegui '
        const c = db.getSiblingDB("LibreChat");
        const u = c.users.findOne({ email: process.env.EMAIL_CERCATA });
        if (!u) { print("assente"); }
        else if (process.env.DIVENTA === "si") { c.users.updateOne({ _id: u._id }, { $set: { role: "ADMIN" } }); print("ok"); }
        else if (u.role === "ADMIN" && c.users.countDocuments({ role: "ADMIN" }) < 2) { print("ultimo"); }
        else { c.users.updateOne({ _id: u._id }, { $set: { role: "USER" } }); print("ok"); }' "EMAIL_CERCATA=$ACCOUNT_EMAIL" "DIVENTA=$ACCOUNT_ADMIN")"
    case "$ESITO" in
        ok) return 0 ;;
        ultimo) fallisce cruscotto.errore.ultimo_admin; return 1 ;;
        *) fallisce cruscotto.errore.account_assente "email=$ACCOUNT_EMAIL"; return 1 ;;
    esac
}

azione_account() {
    local AZIONE="$1"
    ACCOUNT_EMAIL="" ACCOUNT_NOME="" ACCOUNT_UTENTE="" ACCOUNT_ADMIN=""
    case "$AZIONE" in
        account_nuovo) stato inizia esame account permessi ;;
        account_password) stato inizia esame account ;;
        account_elimina) stato inizia esame account ;;
        account_admin) stato inizia esame account permessi ;;
    esac
    carica_contesto || return 1
    passo_azione esame dati_account || return 1
    case "$AZIONE" in
        account_nuovo) passo_azione account crea_account || return 1 ;;
        account_password) passo_azione account nuova_password || return 1 ;;
        account_elimina) passo_azione account elimina_account || return 1 ;;
        account_admin) passo_azione account ruolo_admin || return 1 ;;
    esac
    case "$AZIONE" in
        account_nuovo|account_admin) passo_azione permessi ruoli_in_mongo || return 1 ;;
    esac
    return 0
}

azione_copia() {
    stato inizia copia
    passo_azione copia copia_con_passi
}

copia_con_passi() {
    local ESITO=0 USCITA SERVONO LIBERI
    USCITA="$(LIBERANOS_STATO_PASSO=copia bash "$RADICE_PACCHETTO/avvio/copia_sicurezza.sh" --cruscotto "$STATO_INSTALLAZIONE" 2>> "$REGISTRO_INSTALLAZIONE" 8>&-)" || ESITO=$?
    printf '%s\n' "$USCITA" >> "$REGISTRO_INSTALLAZIONE"
    case "$ESITO" in
        0) return 0 ;;
        3) read -r _ SERVONO LIBERI <<< "$(grep '^spazio ' <<< "$USCITA" | tail -1)"
           fallisce cruscotto.errore.spazio "servono=${SERVONO:-?}" "liberi=${LIBERI:-?}"; return 1 ;;
        *) fallisce cruscotto.errore.copia "registro=$REGISTRO_INSTALLAZIONE"; return 1 ;;
    esac
}

azione_copia_elimina() {
    stato inizia copia
    local NOME
    NOME="$(campo_richiesta dati.nome)"
    if ! [[ "$NOME" =~ ^liberanos-copia-[0-9]{8}-[0-9]{6}(-auto)?\.tar\.gz$ ]] || [ ! -f "$CARTELLA_COPIE/$NOME" ]; then
        stato passo copia errore
        stato errore copia cruscotto.errore.copia_assente
        return 1
    fi
    rm -f -- "$CARTELLA_COPIE/$NOME"
    stato passo copia fatto
}

azione_aggiorna() {
    local MODO="$1"
    stato inizia aggiornamento
    stato passo aggiornamento in_corso
    if ! bash "$RADICE_PACCHETTO/avvio/aggiorna.sh" "$MODO" --cruscotto "$STATO_INSTALLAZIONE" >> "$REGISTRO_INSTALLAZIONE" 2>&1 8>&-; then
        stato passo aggiornamento errore
        [ "$(aiuto_python campo "$STATO_INSTALLAZIONE" stato)" = "errore" ] || stato errore aggiornamento cruscotto.errore.aggiornamento "registro=$REGISTRO_INSTALLAZIONE"
        return 1
    fi
    stato passo aggiornamento fatto
}

azione_diagnosi() {
    stato inizia diagnosi
    stato passo diagnosi in_corso
    if ! bash "$RADICE_PACCHETTO/avvio/diagnosi.sh" > "$CARTELLA_DATI/stato/.diagnosi.txt" 2>> "$REGISTRO_INSTALLAZIONE"; then
        stato passo diagnosi errore
        stato errore diagnosi cruscotto.errore.generico "registro=$REGISTRO_INSTALLAZIONE"
        return 1
    fi
    local GRUPPO
    GRUPPO="$(getent group liberanos-copie | cut -d: -f3)"
    chmod 0640 "$CARTELLA_DATI/stato/.diagnosi.txt"
    [ -n "$GRUPPO" ] && chown "root:$GRUPPO" "$CARTELLA_DATI/stato/.diagnosi.txt"
    mv -f -- "$CARTELLA_DATI/stato/.diagnosi.txt" "$CARTELLA_DATI/stato/diagnosi.txt"
    stato passo diagnosi fatto
}

azione_disinstalla() {
    # parola giusta, in una delle lingue; poi il disinstallatore gira fuori dai servizi di Liberanos, che sta per togliere
    local PAROLA
    stato inizia disinstallazione
    PAROLA="$(campo_richiesta dati.parola | tr '[:lower:]' '[:upper:]' | tr -d '[:space:]')"
    if [ -z "$PAROLA" ] || [[ " $PAROLE_DISINSTALLA " != *" $PAROLA "* ]]; then
        stato passo disinstallazione errore
        stato errore disinstallazione cruscotto.errore.parola
        return 1
    fi
    stato passo disinstallazione in_corso
    annota "disinstallazione chiesta dal Cruscotto"
    if systemd_attivo; then
        systemd-run --unit="liberanos-disinstalla-$(date +%s)" --collect --quiet /bin/bash "$CARTELLA_PROGRAMMA/attuale/avvio/disinstalla.sh" --si \
            >> "$REGISTRO_INSTALLAZIONE" 2>&1
    else
        setsid bash "$CARTELLA_PROGRAMMA/attuale/avvio/disinstalla.sh" --si >> "$REGISTRO_INSTALLAZIONE" 2>&1 < /dev/null 8>&- &
    fi
    return 0
}

esegui_richiesta() {
    local AZIONE
    AZIONE="$(campo_richiesta azione)"
    STATO_INSTALLAZIONE="$CARTELLA_AZIONI/$ID_RICHIESTA.json"
    annota "richiesta $ID_RICHIESTA: $AZIONE"
    case "$AZIONE" in
        aspetto|stile|modelli|chiavi|potenziamenti) azione_configurazione ;;
        guardrail) azione_guardrail ;;
        account_nuovo|account_password|account_elimina|account_admin) azione_account "$AZIONE" ;;
        copia) azione_copia ;;
        copia_elimina) azione_copia_elimina ;;
        aggiorna_controlla) azione_aggiorna --controlla ;;
        aggiorna) azione_aggiorna --applica ;;
        diagnosi) azione_diagnosi ;;
        disinstalla) azione_disinstalla ;;
        stato) stato inizia stato; stato passo stato fatto ;;
        *) stato inizia esame; stato passo esame errore; stato errore esame cruscotto.errore.richiesta; false ;;
    esac
    local ESITO=$?
    [ "$ESITO" -eq 0 ] && [ "$(aiuto_python campo "$STATO_INSTALLAZIONE" stato)" != "errore" ] && stato finita "" ""
    # la richiesta può contenere chiavi e password: non resta da nessuna parte
    rm -f -- "$RICHIESTA"
    return 0
}

pulisci_vecchie() {
    # gli esiti delle richieste servono alla pagina per qualche giorno, poi si tolgono
    find "$CARTELLA_AZIONI" -maxdepth 1 -name '*.json' -mtime +7 -delete 2>/dev/null
    return 0
}

principale_azioni() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "serve root" >&2
        exit 1
    fi
    install -d -m 0755 "$CARTELLA_LAVORO" "$CARTELLA_DATI/stato" "$CARTELLA_AZIONI"
    install -d -m 0700 "$CARTELLA_REGISTRI"
    touch "$REGISTRO_INSTALLAZIONE"
    chmod 0600 "$REGISTRO_INSTALLAZIONE"
    if [ "${1:-}" = "--stato" ]; then
        aggiorna_stato
        exit 0
    fi
    if [ "${1:-}" = "--dopo-aggiornamento" ]; then
        # chiamato da aggiorna.sh con la versione nuova già al suo posto: la chat si allinea, passo per passo
        STATO_INSTALLAZIONE="$CARTELLA_AZIONI/aggiornamento-chat.json"
        stato inizia configurazione scarica permessi riavvio assistenti
        carica_contesto || exit 1
        # la versione scritta in chat.conf segue quella appena installata
        salva_chat_conf
        passo_azione configurazione ricomponi || exit 1
        passo_azione scarica scarica_mancanti || exit 1
        passo_azione permessi ruoli_in_mongo || exit 1
        passo_azione riavvio riavvia_chat || exit 1
        passo_azione assistenti assistenti_pronti || exit 1
        stato finita "" ""
        aggiorna_stato
        exit 0
    fi
    # stesso blocco dell'installazione: Cruscotto e installazione non lavorano mai insieme sulla chat
    exec 8>"$CARTELLA_DATI/.installazione.serratura"
    flock -w 3600 8 || exit 1
    trap copia_registri_installazione EXIT
    RICHIESTA="$CARTELLA_LAVORO/richiesta-in-corso.json"
    local ESITO
    while :; do
        ID_RICHIESTA="$(cruscotto_py prendi "$(cartella_dati_procedura)/richieste" "$RICHIESTA" 2>> "$REGISTRO_INSTALLAZIONE")"
        ESITO=$?
        [ "$ESITO" -eq 1 ] && break
        # 2 = richiesta illeggibile, già tolta: si passa alla successiva
        [ "$ESITO" -eq 0 ] || continue
        esegui_richiesta
        aggiorna_stato
    done
    rm -f -- "$RICHIESTA"
    pulisci_vecchie
    aggiorna_stato
}

principale_azioni "$@"
