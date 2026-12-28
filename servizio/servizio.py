#!/usr/bin/env python3
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Servizio web della procedura: pagine, verifiche Let's Encrypt, accesso con codice.

uso: servizio.py --radice DIR --stato DIR --acme DIR --inizio /controllo/
                 [--http [IND:]PORTA] [--https [IND:]PORTA --certificato F --chiave F]
                 [--locale IND:PORTA] [--verso-https] [--accesso F] [--dati DIR] [--durata SECONDI]
"""

import argparse
import hashlib
import hmac
import http.client
import http.server
import json
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from procedura import ErroreProcedura, Procedura  # noqa: E402
from cruscotto import AZIONI, Cruscotto  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guardrail"))
import anonimizzazione  # noqa: E402

TIPI = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
}
INTESTAZIONI = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
GETTONE_ACME = re.compile(r"^[A-Za-z0-9_-]{10,200}$")
NOME_HOST = re.compile(r"^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]{1,253})(:\d{1,5})?$")
DURATA_SESSIONE = 12 * 3600
TENTATIVI_PER_INDIRIZZO = 5
FINESTRA_TENTATIVI = 600
TENTATIVI_TOTALI = 60
CORPO_MASSIMO = 4096
CORPO_PROCEDURA = 16384
CORPO_LOGO = 800_000
CORPO_ANTEPRIMA = 400_000
AZIONI_PROCEDURA = ("aspetto", "chiavi", "modelli", "amministratore", "dominio", "installa")


class GuardrailLettura:
    """Le impostazioni del Guardrail che root lascia nello stato (0640, gruppo di lettura): rilette quando cambiano."""

    def __init__(self, cartella_stato):
        self.percorso = os.path.join(cartella_stato, "guardrail.json")
        self.firma = None
        self.valori = None
        self.serratura = threading.Lock()

    def attuali(self):
        try:
            informazioni = os.stat(self.percorso)
        except OSError:
            return None
        firma = (informazioni.st_mtime_ns, informazioni.st_size)
        with self.serratura:
            if firma != self.firma:
                try:
                    with open(self.percorso, encoding="utf-8") as file:
                        dati = json.load(file)
                    chiave = dati.get("chiave_anteprima")
                    if not isinstance(chiave, str) or len(chiave) < 32:
                        raise ValueError
                    firma = dati.get("chiave_firma") if isinstance(dati.get("chiave_firma"), str) else ""
                    porta = dati.get("porta_chat") if isinstance(dati.get("porta_chat"), int) else 0
                    self.valori = {"impostazioni": anonimizzazione.normalizza_impostazioni(dati.get("impostazioni")),
                                   "testi": dati.get("testi") if isinstance(dati.get("testi"), dict) else {}, "chiave": chiave,
                                   "firma": firma if len(firma) >= 32 else "", "porta_chat": porta if 0 < porta < 65536 else 0}
                except (OSError, ValueError, AttributeError):
                    self.valori = None
                self.firma = firma
            return self.valori


class Custode:
    """Sessioni e tentativi falliti: tutto in memoria, un riavvio del servizio azzera e basta."""

    def __init__(self, file_accesso, cartella_dati=None):
        self.impronta = None
        if file_accesso:
            with open(file_accesso, encoding="utf-8") as file:
                self.impronta = json.load(file)
        self.falliti = {}
        self.falliti_totali = 0
        self.serratura = threading.Lock()
        # le sessioni sopravvivono ai riavvii del servizio (il passaggio a nginx ne fa uno): sul disco solo le impronte
        self.archivio = os.path.join(cartella_dati, "sessioni.json") if cartella_dati else None
        self.sessioni = self._carica()

    @staticmethod
    def _impronta(sessione):
        return hashlib.sha256(sessione.encode()).hexdigest()

    def _carica(self):
        if not self.archivio:
            return {}
        try:
            with open(self.archivio, encoding="utf-8") as file:
                dati = json.load(file)
            adesso = time.time()
            return {k: float(v) for k, v in dati.items() if isinstance(k, str) and float(v) > adesso}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _salva(self):
        if not self.archivio:
            return
        provvisorio = f"{self.archivio}.{os.getpid()}"
        try:
            descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descrittore, "w", encoding="utf-8") as file:
                json.dump(self.sessioni, file)
            os.replace(provvisorio, self.archivio)
        except OSError:
            pass

    def bloccato(self, indirizzo):
        # oltre i tentativi per indirizzo si aspetta; oltre il totale si chiude fino al riavvio
        adesso = time.time()
        with self.serratura:
            if self.falliti_totali >= TENTATIVI_TOTALI:
                return True
            recenti = [t for t in self.falliti.get(indirizzo, []) if adesso - t < FINESTRA_TENTATIVI]
            self.falliti[indirizzo] = recenti
            return len(recenti) >= TENTATIVI_PER_INDIRIZZO

    def prova(self, indirizzo, codice):
        if not self.impronta or not isinstance(codice, str) or len(codice) > 64:
            return None
        pulito = re.sub(r"[^A-Z0-9]", "", codice.upper()).encode()
        try:
            calcolata = hashlib.scrypt(pulito, salt=bytes.fromhex(self.impronta["sale"]), n=int(self.impronta["n"]),
                                       r=int(self.impronta["r"]), p=int(self.impronta["p"]), dklen=32)
        except (KeyError, ValueError, TypeError):
            return None
        if hmac.compare_digest(calcolata.hex(), self.impronta.get("impronta", "")):
            sessione = secrets.token_urlsafe(32)
            with self.serratura:
                adesso = time.time()
                self.sessioni = {k: v for k, v in self.sessioni.items() if v > adesso}
                self.sessioni[self._impronta(sessione)] = adesso + DURATA_SESSIONE
                self._salva()
            return sessione
        with self.serratura:
            self.falliti.setdefault(indirizzo, []).append(time.time())
            self.falliti_totali += 1
        return None

    def valida(self, sessione):
        if not sessione:
            return False
        chiave = self._impronta(sessione)
        with self.serratura:
            scadenza = self.sessioni.get(chiave)
            if scadenza and scadenza > time.time():
                return True
            if self.sessioni.pop(chiave, None) is not None:
                self._salva()
        return False

    def chiudi(self, sessione):
        with self.serratura:
            if self.sessioni.pop(self._impronta(sessione or ""), None) is not None:
                self._salva()


def crea_gestore(impostazioni, custode, procedura, cifrato, dietro_proxy, cruscotto=None):
    radice = os.path.realpath(impostazioni.radice)
    stato = os.path.realpath(impostazioni.stato)
    acme = os.path.realpath(impostazioni.acme)
    guardrail = GuardrailLettura(stato) if cruscotto is not None else None

    class Gestore(http.server.BaseHTTPRequestHandler):
        server_version = "Liberanos"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 30

        def log_message(self, formato, *argomenti):
            return

        # ------------------------------------------------ risposte

        def invia(self, codice, corpo=b"", tipo="text/plain; charset=utf-8", extra=None):
            self.send_response(codice)
            for nome, valore in INTESTAZIONI.items():
                self.send_header(nome, valore)
            for nome, valore in (extra or {}).items():
                self.send_header(nome, valore)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def invia_json(self, codice, dati, extra=None):
            self.invia(codice, json.dumps(dati, ensure_ascii=False).encode(), "application/json; charset=utf-8", extra)

        def non_trovata(self):
            # una pagina vera al posto del bianco: chi sbaglia indirizzo sa dove tornare
            corpo = ("<!DOCTYPE html><html lang=\"it\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
                     "<title>Liberanos</title><link rel=\"stylesheet\" href=\"/comune/liberanos.css\"></head><body>"
                     "<header class=\"testata\"><span class=\"marchio\">Liberanos</span></header>"
                     "<main class=\"contenuto\"><section class=\"scheda\"><div class=\"intestazione\"><div class=\"titoli\">"
                     "<h1>Pagina non trovata · Page not found</h1>"
                     "<p class=\"spiegazione\">Pagina non trovata · Page introuvable · Seite nicht gefunden</p></div></div>"
                     "<div class=\"azioni interne\"><a class=\"pulsante collegamento-pulsante\" href=\"/\">Liberanos →</a></div>"
                     "</section></main></body></html>").encode()
            self.invia(404, corpo, "text/html; charset=utf-8")

        def invia_file(self, cartella, parti, percorso=""):
            # solo file normali dentro la cartella, con estensione nota: niente elenchi, niente nascosti, niente link
            if any(p.startswith(".") or "\\" in p or "\x00" in p for p in parti):
                return self.non_trovata()
            richiesto = os.path.join(cartella, *parti)
            if percorso and not percorso.endswith("/") and not os.path.islink(richiesto) and os.path.isdir(richiesto) \
                    and os.path.commonpath([cartella, os.path.realpath(richiesto)]) == cartella:
                # /benvenuto diventa /benvenuto/: lo slash dimenticato non deve lasciare una pagina bianca
                return self.invia(301, b"\n", extra={"Location": percorso + "/"})
            if os.path.islink(richiesto) or not os.path.isfile(richiesto):
                return self.non_trovata()
            if os.path.commonpath([cartella, os.path.realpath(richiesto)]) != cartella:
                return self.invia(404, b"\n")
            tipo = TIPI.get(os.path.splitext(richiesto)[1].lower())
            if tipo is None:
                return self.invia(404, b"\n")
            try:
                with open(richiesto, "rb") as file:
                    corpo = file.read()
            except OSError:
                return self.invia(404, b"\n")
            self.invia(200, corpo, tipo)

        # ------------------------------------------------ chi chiede e da dove

        def schema(self):
            if dietro_proxy and self.client_address[0] in ("127.0.0.1", "::1"):
                return "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
            return "https" if cifrato else "http"

        def indirizzo(self):
            if dietro_proxy and self.client_address[0] in ("127.0.0.1", "::1"):
                return (self.headers.get("X-Real-IP") or self.client_address[0])[:64]
            return self.client_address[0]

        def host(self):
            valore = (self.headers.get("Host") or "").strip()
            return valore if NOME_HOST.match(valore) else ""

        def sessione(self):
            for parte in (self.headers.get("Cookie") or "").split(";"):
                nome, _, valore = parte.strip().partition("=")
                if nome == "liberanos_sessione":
                    return valore
            return ""

        def stessa_origine(self):
            # contro le richieste confezionate da altri siti: l'origine deve coincidere con l'host richiesto
            origine = self.headers.get("Origin")
            host = self.host()
            return bool(host) and origine == f"{self.schema()}://{host}"

        # ------------------------------------------------ metodi

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            percorso = self.path.split("?", 1)[0].split("#", 1)[0]
            parti = [p for p in percorso.split("/") if p]
            if percorso.startswith("/.well-known/acme-challenge/"):
                if len(parti) == 3 and GETTONE_ACME.match(parti[2]):
                    return self.invia_file_acme(parti[2])
                return self.invia(404, b"\n")
            if impostazioni.verso_https and not cifrato and not dietro_proxy:
                host = self.host()
                if not host:
                    return self.invia(400, b"\n")
                senza_porta = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
                destinazione = f"https://{senza_porta}{percorso}"
                return self.invia(301, b"\n", extra={"Location": destinazione})
            if percorso == "/api/sessione":
                return self.invia_json(200, {"accesso": custode.valida(self.sessione()), "richiesto": custode.impronta is not None,
                                             "procedura": procedura is not None})
            if percorso.startswith("/api/procedura"):
                return self.procedura_leggi(percorso)
            if percorso.startswith("/api/cruscotto"):
                return self.cruscotto_leggi(percorso)
            if percorso == "/":
                return self.invia(302, b"\n", extra={"Location": impostazioni.inizio})
            if parti and parti[0] == "cruscotto":
                # indirizzo delle prime versioni: la pagina adesso è /dashboard/
                return self.invia(301, b"\n", extra={"Location": "/dashboard/" + "/".join(parti[1:])})
            if parti and parti[0] == "stato":
                if len(parti) == 2 and parti[1] in ("controllo.json", "avanzamento.json", "procedura.json"):
                    return self.invia_file(stato, parti[1:])
                if len(parti) == 2 and parti[1] == "installazione.json":
                    if not custode.valida(self.sessione()):
                        return self.invia_json(401, {"errore": "accesso"})
                    return self.invia_file(stato, parti[1:])
                return self.invia(404, b"\n")
            if percorso.endswith("/"):
                parti.append("index.html")
            return self.invia_file(radice, parti, percorso)

        def invia_file_acme(self, nome):
            percorso = os.path.join(acme, ".well-known", "acme-challenge", nome)
            if os.path.islink(percorso) or not os.path.isfile(percorso):
                return self.invia(404, b"\n")
            with open(percorso, "rb") as file:
                self.invia(200, file.read()[:4096])

        # ------------------------------------------------ procedura guidata (solo dopo l'accesso)

        def procedura_leggi(self, percorso):
            if procedura is None:
                return self.invia(404, b"\n")
            if not custode.valida(self.sessione()):
                return self.invia_json(401, {"errore": "accesso"})
            try:
                if percorso == "/api/procedura":
                    return self.invia_json(200, procedura.situazione())
                if percorso == "/api/procedura/modelli":
                    return self.invia_json(200, procedura.catalogo_modelli())
                if percorso == "/api/procedura/logo":
                    contenuto, tipo = procedura.logo()
                    if contenuto is None:
                        return self.invia(404, b"\n")
                    return self.invia(200, contenuto, tipo, {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
            except ErroreProcedura as errore:
                return self.invia_json(400, {"errore": errore.chiave, "parametri": errore.parametri})
            return self.invia(404, b"\n")

        # ------------------------------------------------ Cruscotto (solo dopo l'accesso; esegue root, qui si legge e si accoda)

        def invia_scaricabile(self, percorso, nome, tipo):
            # file anche grandi, a pezzi; il nome arriva già controllato
            try:
                dimensione = os.path.getsize(percorso)
                with open(percorso, "rb") as file:
                    self.send_response(200)
                    for chiave, valore in INTESTAZIONI.items():
                        self.send_header(chiave, valore)
                    self.send_header("Content-Type", tipo)
                    self.send_header("Content-Length", str(dimensione))
                    self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
                    self.end_headers()
                    while True:
                        pezzo = file.read(1024 * 1024)
                        if not pezzo:
                            break
                        self.wfile.write(pezzo)
            except OSError:
                return self.invia(404, b"\n")

        def cruscotto_leggi(self, percorso):
            if cruscotto is None:
                return self.invia(404, b"\n")
            if not custode.valida(self.sessione()):
                return self.invia_json(401, {"errore": "accesso"})
            parti = [p for p in percorso.split("/") if p]
            if percorso == "/api/cruscotto":
                return self.invia_json(200, cruscotto.situazione())
            if percorso == "/api/cruscotto/catalogo":
                try:
                    return self.invia_json(200, procedura.catalogo_modelli())
                except ErroreProcedura as errore:
                    return self.invia_json(400, {"errore": errore.chiave, "parametri": errore.parametri})
            if len(parti) == 4 and parti[2] == "azione":
                return self.invia_json(200, cruscotto.azione(parti[3]))
            if len(parti) == 4 and parti[2] == "copia":
                file = cruscotto.file_copia(parti[3])
                return self.invia_scaricabile(file, parti[3], "application/gzip") if file else self.invia(404, b"\n")
            if percorso == "/api/cruscotto/diagnosi":
                file = cruscotto.file_diagnosi()
                nome = time.strftime("liberanos-diagnosi-%Y%m%d-%H%M.txt")
                return self.invia_scaricabile(file, nome, "text/plain; charset=utf-8") if file else self.invia(404, b"\n")
            return self.invia(404, b"\n")

        def cruscotto_scrivi(self):
            if cruscotto is None:
                return self.invia(404, b"\n")
            if not custode.valida(self.sessione()):
                return self.invia_json(401, {"errore": "accesso"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self.invia_json(415, {"errore": "formato"})
            lunghezza = self.headers.get("Content-Length", "")
            if not lunghezza.isdigit() or int(lunghezza) > max(AZIONI.values()):
                return self.invia_json(413, {"errore": "dimensione"})
            try:
                richiesta = json.loads(self.rfile.read(int(lunghezza)).decode("utf-8"))
                azione = richiesta.get("azione")
                if not isinstance(azione, str) or azione not in AZIONI or int(lunghezza) > AZIONI[azione]:
                    raise ValueError
            except (ValueError, UnicodeDecodeError, AttributeError):
                return self.invia_json(400, {"errore": "cruscotto.errore.richiesta"})
            identificativo, errore = cruscotto.metti_in_coda(azione, richiesta.get("dati") or {})
            if errore:
                return self.invia_json(400, {"errore": errore})
            return self.invia_json(200, {"id": identificativo})

        def procedura_scrivi(self, azione, corpo):
            if procedura is None:
                return self.invia(404, b"\n")
            if not custode.valida(self.sessione()):
                return self.invia_json(401, {"errore": "accesso"})
            try:
                richiesta = json.loads(corpo.decode("utf-8")) if corpo else {}
                if not isinstance(richiesta, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                return self.invia_json(400, {"errore": "formato"})
            esegui = {"aspetto": procedura.salva_aspetto, "chiavi": procedura.salva_chiavi, "modelli": procedura.salva_modelli,
                      "amministratore": procedura.salva_amministratore, "dominio": procedura.salva_dominio,
                      "installa": lambda _richiesta: procedura.avvia_installazione()}[azione]
            try:
                return self.invia_json(200, esegui(richiesta))
            except ErroreProcedura as errore:
                return self.invia_json(400, {"errore": errore.chiave, "parametri": errore.parametri})

        # ------------------------------------------------ Guardrail: anteprima per la chat, prova per la dashboard

        def leggi_json_limitato(self, limite):
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return None, 415
            lunghezza = self.headers.get("Content-Length", "")
            if not lunghezza.isdigit() or int(lunghezza) > limite:
                return None, 413
            try:
                dati = json.loads(self.rfile.read(int(lunghezza)).decode("utf-8"))
                if not isinstance(dati, dict):
                    raise ValueError
                return dati, 200
            except (ValueError, UnicodeDecodeError):
                return None, 400

        def guardrail_anteprima(self):
            # arriva solo da nginx, dopo che LibreChat ha confermato la sessione: nginx aggiunge la chiave dell'anteprima
            stato_guardrail = guardrail.attuali() if guardrail is not None else None
            if stato_guardrail is None:
                return self.invia_json(503, {"errore": "guardrail"})
            if not hmac.compare_digest(self.headers.get("X-Liberanos-Guardrail", ""), stato_guardrail["chiave"]):
                return self.invia_json(403, {"errore": "accesso"})
            dati, codice = self.leggi_json_limitato(CORPO_ANTEPRIMA)
            if dati is None or not isinstance(dati.get("testo"), str):
                return self.invia_json(codice if codice != 200 else 400, {"errore": "formato"})
            esito, problema = self.anteprima_a_parte(stato_guardrail["impostazioni"], dati["testo"][:CORPO_ANTEPRIMA], False)
            if problema is not None:
                return self.invia_json(503, problema)
            esito.pop("oscurato", None)
            esito["testi"] = stato_guardrail["testi"]
            return self.invia_json(200, esito)

        def anteprima_a_parte(self, impostazioni, testo, traccia):
            # le regole scritte a mano girano in un processo con un tempo massimo, come nel Guardrail
            esito, problema = anonimizzazione.esegui_a_parte("anteprima", {"impostazioni": impostazioni, "testo": testo,
                                                                          "traccia": traccia},
                                                            impostazioni["anonimizzazione"]["tempo_massimo"])
            if problema is None:
                return esito, None
            if problema.startswith("tempo:"):
                numero = int(problema[6:] or 0)
                regole = impostazioni["anonimizzazione"]["regole"]
                nome = regole[numero - 1]["nome"] if 0 < numero <= len(regole) else ""
                return None, {"errore": "tempo", "regola": nome, "numero": numero}
            return None, {"errore": "esame"}

        def guardrail_chi(self, stato_guardrail):
            # chi c'è dall'altra parte: LibreChat stesso conferma il gettone e dice id e ruolo dell'utente
            autorizzazione = self.headers.get("Authorization", "")
            if not autorizzazione.startswith("Bearer ") or not stato_guardrail["porta_chat"]:
                return None
            try:
                connessione = http.client.HTTPConnection("127.0.0.1", stato_guardrail["porta_chat"], timeout=5)
                connessione.request("GET", "/api/user", headers={"Authorization": autorizzazione, "Host": self.host() or "localhost",
                                                                 "X-Forwarded-Proto": "https"})
                risposta = connessione.getresponse()
                dati = json.loads(risposta.read(200_000) or b"{}") if risposta.status == 200 else None
                connessione.close()
            except (OSError, ValueError, http.client.HTTPException):
                return None
            if not isinstance(dati, dict) or not (dati.get("id") or dati.get("_id")):
                return None
            email = dati.get("email") if isinstance(dati.get("email"), str) else ""
            return {"id": str(dati.get("id") or dati.get("_id")), "admin": dati.get("role") == "ADMIN", "email": email.lower()}

        def guardrail_chat(self, azione):
            # stato dell'interruttore sotto la chat, e lasciapassare per spegnere l'anonimizzazione di una conversazione
            stato_guardrail = guardrail.attuali() if guardrail is not None else None
            if stato_guardrail is None:
                return self.invia_json(503, {"errore": "guardrail"})
            if not hmac.compare_digest(self.headers.get("X-Liberanos-Guardrail", ""), stato_guardrail["chiave"]):
                return self.invia_json(403, {"errore": "accesso"})
            dati, codice = self.leggi_json_limitato(1024)
            if dati is None:
                return self.invia_json(codice if codice != 200 else 400, {"errore": "formato"})
            impostazioni = stato_guardrail["impostazioni"]
            anon = impostazioni["anonimizzazione"]
            attiva = impostazioni["attivo"] and anon["attiva"]
            utente = self.guardrail_chi(stato_guardrail)
            if utente is None:
                return self.invia_json(401, {"errore": "sessione"})
            # chi può spegnere: tutti, solo gli amministratori, oppure gli amministratori e gli account scelti nella dashboard
            permesso = attiva and bool(stato_guardrail["firma"]) and (
                anon["disattivabile"] == "tutti"
                or (anon["disattivabile"] in ("amministratori", "account") and utente["admin"])
                or (anon["disattivabile"] == "account" and bool(utente["email"]) and utente["email"] in anon["account_interruttore"]))
            if azione == "stato":
                return self.invia_json(200, {"attiva": attiva, "disattivabile": permesso, "approvazione": anon["approvazione"],
                                             "testi": stato_guardrail["testi"]})
            if not permesso:
                return self.invia_json(403, {"errore": "permesso"})
            return self.invia_json(200, {"segno": anonimizzazione.crea_lasciapassare(stato_guardrail["firma"], utente["id"]),
                                         "durata": anonimizzazione.DURATA_LASCIAPASSARE})

        def guardrail_prova(self):
            # la prova della dashboard usa le impostazioni del modulo, anche non ancora salvate
            if cruscotto is None:
                return self.invia(404, b"\n")
            if not custode.valida(self.sessione()):
                return self.invia_json(401, {"errore": "accesso"})
            dati, codice = self.leggi_json_limitato(CORPO_ANTEPRIMA)
            if dati is None or not isinstance(dati.get("testo"), str):
                return self.invia_json(codice if codice != 200 else 400, {"errore": "formato"})
            impostazioni = anonimizzazione.normalizza_impostazioni(dati.get("impostazioni"))
            esito, problema = self.anteprima_a_parte(impostazioni, dati["testo"][:CORPO_ANTEPRIMA], True)
            return self.invia_json(200, problema if problema is not None else esito)

        def do_POST(self):
            percorso = self.path.split("?", 1)[0]
            if percorso == "/api/guardrail/anteprima":
                return self.guardrail_anteprima()
            if percorso in ("/api/guardrail/stato", "/api/guardrail/lasciapassare"):
                return self.guardrail_chat(percorso.rsplit("/", 1)[1])
            azione = percorso[len("/api/procedura/"):] if percorso.startswith("/api/procedura/") else ""
            if percorso == "/api/cruscotto/guardrail/prova":
                if not self.stessa_origine():
                    return self.invia_json(403, {"errore": "origine"})
                return self.guardrail_prova()
            if percorso not in ("/api/accesso", "/api/esci", "/api/cruscotto/azione") and azione not in AZIONI_PROCEDURA:
                return self.invia(404, b"\n")
            if not self.stessa_origine():
                return self.invia_json(403, {"errore": "origine"})
            if percorso == "/api/cruscotto/azione":
                return self.cruscotto_scrivi()
            if azione:
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    return self.invia_json(415, {"errore": "formato"})
                lunghezza = self.headers.get("Content-Length", "")
                limite = CORPO_LOGO if azione == "aspetto" else CORPO_PROCEDURA
                if not lunghezza.isdigit() or int(lunghezza) > limite:
                    return self.invia_json(413, {"errore": "dimensione"})
                return self.procedura_scrivi(azione, self.rfile.read(int(lunghezza)))
            lunghezza = self.headers.get("Content-Length", "")
            if not lunghezza.isdigit() or int(lunghezza) > CORPO_MASSIMO:
                return self.invia_json(413, {"errore": "dimensione"})
            corpo = self.rfile.read(int(lunghezza))
            if percorso == "/api/esci":
                custode.chiudi(self.sessione())
                return self.invia_json(200, {"accesso": False}, {"Set-Cookie": self.biscotto("", 0)})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self.invia_json(415, {"errore": "formato"})
            indirizzo = self.indirizzo()
            if custode.bloccato(indirizzo):
                return self.invia_json(429, {"errore": "troppi_tentativi"})
            try:
                codice = json.loads(corpo.decode("utf-8")).get("codice", "")
            except (ValueError, UnicodeDecodeError, AttributeError):
                return self.invia_json(400, {"errore": "formato"})
            sessione = custode.prova(indirizzo, codice)
            if not sessione:
                time.sleep(1)
                return self.invia_json(401, {"errore": "codice"})
            return self.invia_json(200, {"accesso": True}, {"Set-Cookie": self.biscotto(sessione, DURATA_SESSIONE)})

        def biscotto(self, valore, durata):
            sicuro = "; Secure" if self.schema() == "https" else ""
            return f"liberanos_sessione={valore}; Path=/; Max-Age={durata}; HttpOnly; SameSite=Strict{sicuro}"

        def metodo_negato(self):
            self.invia(405, b"\n")

        do_PUT = do_DELETE = do_PATCH = do_OPTIONS = metodo_negato

    return Gestore


class ServerCifrato(http.server.ThreadingHTTPServer):
    # la stretta di mano TLS si fa nel thread della richiesta: un client lento non ferma gli altri
    daemon_threads = True

    def handle_error(self, richiesta, indirizzo):
        # strette di mano interrotte e client che chiudono a metà: normali su Internet, niente tracce nei registri
        return

    def __init__(self, indirizzo, gestore, contesto):
        self.contesto = contesto
        super().__init__(indirizzo, gestore)

    def get_request(self):
        connessione, indirizzo = self.socket.accept()
        connessione.settimeout(30)
        return self.contesto.wrap_socket(connessione, server_side=True, do_handshake_on_connect=False), indirizzo


class ServerChiaro(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, richiesta, indirizzo):
        return


def indirizzo_e_porta(testo, predefinito="0.0.0.0"):
    if ":" in testo and not testo.startswith("["):
        host, porta = testo.rsplit(":", 1)
    else:
        host, porta = predefinito, testo
    return host, int(porta)


def principale():
    lettore = argparse.ArgumentParser(add_help=True)
    lettore.add_argument("--radice", required=True)
    lettore.add_argument("--stato", required=True)
    lettore.add_argument("--acme", required=True)
    lettore.add_argument("--inizio", default="/controllo/")
    lettore.add_argument("--http")
    lettore.add_argument("--https")
    lettore.add_argument("--locale")
    lettore.add_argument("--certificato")
    lettore.add_argument("--chiave")
    lettore.add_argument("--verso-https", action="store_true")
    lettore.add_argument("--accesso")
    lettore.add_argument("--dati")
    lettore.add_argument("--durata", type=int, default=0)
    impostazioni = lettore.parse_args()
    if not re.fullmatch(r"/[a-z/]*", impostazioni.inizio):
        sys.stderr.write("inizio non valido\n")
        return 2

    custode = Custode(impostazioni.accesso, impostazioni.dati)
    procedura = Procedura(impostazioni.dati, impostazioni.stato) if impostazioni.dati and impostazioni.accesso else None
    cruscotto = Cruscotto(impostazioni.dati, impostazioni.stato) if procedura else None
    serventi = []
    if impostazioni.http:
        serventi.append(ServerChiaro(indirizzo_e_porta(impostazioni.http), crea_gestore(impostazioni, custode, procedura, False, False, cruscotto)))
    if impostazioni.https:
        contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contesto.minimum_version = ssl.TLSVersion.TLSv1_2
        contesto.load_cert_chain(impostazioni.certificato, impostazioni.chiave)
        serventi.append(ServerCifrato(indirizzo_e_porta(impostazioni.https), crea_gestore(impostazioni, custode, procedura, True, False, cruscotto), contesto))
    if impostazioni.locale:
        host, porta = indirizzo_e_porta(impostazioni.locale, "127.0.0.1")
        if host not in ("127.0.0.1", "::1"):
            sys.stderr.write("--locale accetta solo 127.0.0.1\n")
            return 2
        serventi.append(ServerChiaro((host, porta), crea_gestore(impostazioni, custode, procedura, False, True, cruscotto)))
    if not serventi:
        sys.stderr.write("nessun ascolto indicato\n")
        return 2

    for servente in serventi[1:]:
        threading.Thread(target=servente.serve_forever, daemon=True).start()
    if impostazioni.durata > 0:
        threading.Timer(impostazioni.durata, lambda: [s.shutdown() for s in serventi]).start()
    try:
        serventi[0].serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for servente in serventi:
            servente.server_close()
    return 0


if __name__ == "__main__":
    socket.setdefaulttimeout(60)
    sys.exit(principale())
