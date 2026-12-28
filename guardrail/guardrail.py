# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Guardrail di Liberanos: sta tra la chat e i fornitori dei modelli, sulla rete interna dei container.

LibreChat lo usa al posto dell'indirizzo di OpenRouter. Ogni richiesta viene oscurata (Anonimizzazione), inoltrata,
e la risposta torna con i valori veri. Se le impostazioni mancano o sono illeggibili non passa nulla.

  /api/v1/...      -> https://openrouter.ai/api/v1/...
  /openai/v1/...   -> https://api.openai.com/v1/...   (indici dei documenti con una chiave OpenAI)
  /salute          -> stato, per il controllo di Docker
"""

import datetime
import http.client
import http.server
import json
import os
import ssl
import sys
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anonimizzazione as anon  # noqa: E402

FILE_IMPOSTAZIONI = os.environ.get("LIBERANOS_GUARDRAIL_IMPOSTAZIONI", "/guardrail/impostazioni.json")
CARTELLA_DATI = os.environ.get("LIBERANOS_GUARDRAIL_DATI", "/dati")
PORTA = int(os.environ.get("LIBERANOS_GUARDRAIL_PORTA", "8090"))
DESTINAZIONI = {
    "/api/v1/": os.environ.get("LIBERANOS_GUARDRAIL_OPENROUTER", "https://openrouter.ai/api/v1/"),
    "/openai/v1/": os.environ.get("LIBERANOS_GUARDRAIL_OPENAI", "https://api.openai.com/v1/"),
}
# solo per le prove: senza questa variabile le destinazioni devono essere https
DESTINAZIONI_IN_CHIARO = os.environ.get("LIBERANOS_GUARDRAIL_PROVE") == "1"
MASSIMO_CORPO = 48 * 1024 * 1024
ATTESA_FORNITORE = 900
CAMPI_TESTO = anon.CAMPI_TESTO
INTESTAZIONI_TOLTE = {"host", "content-length", "connection", "keep-alive", "proxy-connection", "transfer-encoding",
                      "te", "trailer", "upgrade", "accept-encoding", "proxy-authorization"}
GIORNI_CONTATORI = 31


def annota(messaggio):
    # mai valori nel registro: solo percorso, esito e numeri
    sys.stderr.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {messaggio}\n")
    sys.stderr.flush()


class Impostazioni:
    """Rilegge il file quando cambia: la dashboard lo riscrive e il Guardrail se ne accorge alla richiesta dopo."""

    def __init__(self, percorso):
        self.percorso = percorso
        self.firma = None
        self.valori = None
        self.serratura = threading.Lock()

    def attuali(self):
        try:
            informazioni = os.stat(self.percorso)
        except OSError:
            return None
        firma = (informazioni.st_mtime_ns, informazioni.st_size, informazioni.st_ino)
        with self.serratura:
            if firma != self.firma:
                try:
                    with open(self.percorso, encoding="utf-8") as file:
                        contenuto = json.load(file)
                    impostazioni = anon.normalizza_impostazioni(contenuto.get("impostazioni"), severo=True)
                    testi = contenuto.get("testi") if isinstance(contenuto.get("testi"), dict) else {}
                    chiave = contenuto.get("chiave_firma") if isinstance(contenuto.get("chiave_firma"), str) else ""
                    self.valori = (impostazioni, testi, chiave if len(chiave) >= 32 else "")
                except (OSError, ValueError, AttributeError) as errore:
                    annota(f"impostazioni non valide: {type(errore).__name__}")
                    self.valori = None
                self.firma = firma
            return self.valori


class Contatori:
    """Quanti dati sono stati oscurati o fermati, giorno per giorno: per la panoramica della dashboard."""

    def __init__(self, cartella):
        self.percorso = os.path.join(cartella, "contatori.json")
        self.serratura = threading.Lock()
        try:
            with open(self.percorso, encoding="utf-8") as file:
                self.dati = json.load(file)
            if not isinstance(self.dati.get("giorni"), dict):
                raise ValueError
        except (OSError, ValueError, AttributeError):
            self.dati = {"giorni": {}}

    def aggiungi(self, conteggi):
        if not conteggi:
            return
        oggi = datetime.date.today().isoformat()
        with self.serratura:
            giorno = self.dati["giorni"].setdefault(oggi, {})
            for nome, numero in conteggi.items():
                giorno[nome] = int(giorno.get(nome, 0)) + int(numero)
            for vecchio in sorted(self.dati["giorni"])[:-GIORNI_CONTATORI]:
                del self.dati["giorni"][vecchio]
            self.dati["aggiornato"] = int(time.time())
            provvisorio = f"{self.percorso}.{os.getpid()}"
            try:
                with open(provvisorio, "w", encoding="utf-8") as file:
                    json.dump(self.dati, file)
                os.replace(provvisorio, self.percorso)
            except OSError as errore:
                annota(f"contatori non scritti: {errore.strerror}")


IMPOSTAZIONI = Impostazioni(FILE_IMPOSTAZIONI)
CONTATORI = Contatori(CARTELLA_DATI)


# ---------------------------------------------------------------- oscuramento della richiesta

# quanti esami possono girare insieme: ognuno è un processo a parte, la memoria del container è contata
ESAMI_INSIEME = threading.BoundedSemaphore(int(os.environ.get("LIBERANOS_GUARDRAIL_ESAMI", "3")))


def esamina_a_parte(impostazioni, percorso, dati, nota, ridotta):
    # le regole scritte a mano girano in un processo con un tempo massimo: se una si incastra, si ferma la richiesta, non il Guardrail
    with ESAMI_INSIEME:
        return anon.esegui_a_parte("esamina", {"impostazioni": impostazioni, "percorso": percorso, "dati": dati,
                                               "nota": nota, "ridotta": ridotta},
                                   impostazioni["anonimizzazione"]["tempo_massimo"])


def nome_regola(impostazioni, problema):
    # "tempo:4" -> il nome della quarta regola, per dire all'utente e all'amministratore quale si è incastrata
    try:
        numero = int(problema.split(":", 1)[1])
        return impostazioni["anonimizzazione"]["regole"][numero - 1]["nome"]
    except (IndexError, ValueError):
        return "?"


def testi_ultimo_utente(messaggi):
    ultimo = next((m for m in reversed(messaggi) if isinstance(m, dict) and m.get("role") == "user"), None)
    if ultimo is None:
        return ""
    contenuto = ultimo.get("content")
    if isinstance(contenuto, str):
        return contenuto
    if isinstance(contenuto, list):
        return "".join(p.get("text", "") for p in contenuto if isinstance(p, dict) and isinstance(p.get("text"), str))
    return ""


def togli_segni(messaggi):
    # il lasciapassare non arriva mai al modello, né quello di adesso né quelli rimasti nella storia
    for messaggio in messaggi:
        if not isinstance(messaggio, dict):
            continue
        if isinstance(messaggio.get("content"), str):
            messaggio["content"] = anon.togli_lasciapassare(messaggio["content"])
        elif isinstance(messaggio.get("content"), list):
            for parte in messaggio["content"]:
                if isinstance(parte, dict) and isinstance(parte.get("text"), str):
                    parte["text"] = anon.togli_lasciapassare(parte["text"])


# ---------------------------------------------------------------- ripristino della risposta

class RipristinoFlusso:
    """Riscrive gli eventi SSE: ogni campo di testo ha il suo flusso, gli argomenti degli strumenti il loro."""

    def __init__(self, sessione, strumenti_veri):
        self.sessione = sessione
        self.strumenti_veri = strumenti_veri
        self.flussi = {}
        self.nomi = {}
        self.ultimo = None

    def flusso(self, chiave, per_json=False, attivo=True):
        if chiave not in self.flussi:
            self.flussi[chiave] = anon.FlussoRipristino(self.sessione, per_json, attivo)
        return self.flussi[chiave]

    def riga(self, riga):
        if not riga.startswith("data:"):
            return [riga]
        dati = riga[5:].strip()
        if dati == "[DONE]":
            return self.residui() + [riga]
        try:
            evento = json.loads(dati)
        except ValueError:
            return [riga]
        if not isinstance(evento, dict) or not isinstance(evento.get("choices"), list):
            return [riga]
        self.ultimo = evento
        for scelta in evento["choices"]:
            if not isinstance(scelta, dict):
                continue
            indice = scelta.get("index", 0)
            delta = scelta.get("delta")
            if isinstance(delta, dict):
                for campo in CAMPI_TESTO:
                    if isinstance(delta.get(campo), str):
                        delta[campo] = self.flusso((indice, campo)).aggiungi(delta[campo])
                for chiamata in delta.get("tool_calls") or []:
                    if not isinstance(chiamata, dict) or not isinstance(chiamata.get("function"), dict):
                        continue
                    chiave = (indice, "strumento", chiamata.get("index", 0))
                    funzione = chiamata["function"]
                    if isinstance(funzione.get("name"), str) and funzione["name"]:
                        self.nomi[chiave] = funzione["name"]
                    if isinstance(funzione.get("arguments"), str):
                        attivo = self.nomi.get(chiave) in self.strumenti_veri
                        funzione["arguments"] = self.flusso(chiave, True, attivo).aggiungi(funzione["arguments"])
            if isinstance(scelta.get("message"), dict):
                ripristina_messaggio(scelta["message"], self.sessione, self.strumenti_veri)
            if scelta.get("finish_reason"):
                self.svuota(indice, scelta)
        return ["data: " + json.dumps(evento, ensure_ascii=False, separators=(",", ":"))]

    def svuota(self, indice, scelta):
        if not isinstance(scelta.get("delta"), dict):
            scelta["delta"] = {}
        delta = scelta["delta"]
        for chiave, flusso in self.flussi.items():
            if chiave[0] != indice:
                continue
            resto = flusso.svuota()
            if not resto:
                continue
            if chiave[1] == "strumento":
                chiamate = delta.setdefault("tool_calls", [])
                chiamate.append({"index": chiave[2], "function": {"arguments": resto}})
            else:
                delta[chiave[1]] = (delta.get(chiave[1]) or "") + resto

    def residui(self):
        # il flusso è finito senza un motivo di chiusura: quello che restava esce in un evento in più
        righe = []
        if self.ultimo is None:
            return righe
        scelte = {}
        for chiave, flusso in self.flussi.items():
            resto = flusso.svuota()
            if not resto:
                continue
            scelta = scelte.setdefault(chiave[0], {"index": chiave[0], "delta": {}, "finish_reason": None})
            if chiave[1] == "strumento":
                scelta["delta"].setdefault("tool_calls", []).append({"index": chiave[2], "function": {"arguments": resto}})
            else:
                scelta["delta"][chiave[1]] = resto
        if scelte:
            evento = {k: v for k, v in self.ultimo.items() if k in ("id", "object", "created", "model", "provider")}
            evento["choices"] = list(scelte.values())
            righe += ["data: " + json.dumps(evento, ensure_ascii=False, separators=(",", ":")), ""]
        return righe


def ripristina_messaggio(messaggio, sessione, strumenti_veri):
    for campo in CAMPI_TESTO:
        if isinstance(messaggio.get(campo), str):
            messaggio[campo] = sessione.ripristina(messaggio[campo])
        elif isinstance(messaggio.get(campo), list):
            for parte in messaggio[campo]:
                if isinstance(parte, dict) and isinstance(parte.get("text"), str):
                    parte["text"] = sessione.ripristina(parte["text"])
    for chiamata in messaggio.get("tool_calls") or []:
        funzione = chiamata.get("function") if isinstance(chiamata, dict) else None
        if isinstance(funzione, dict) and isinstance(funzione.get("arguments"), str) and funzione.get("name") in strumenti_veri:
            funzione["arguments"] = sessione.ripristina(funzione["arguments"], per_json=True)


def ripristina_json(dati, sessione, strumenti_veri):
    for scelta in dati.get("choices") or []:
        if isinstance(scelta, dict) and isinstance(scelta.get("message"), dict):
            ripristina_messaggio(scelta["message"], sessione, strumenti_veri)
    return dati


# ---------------------------------------------------------------- servizio HTTP

def errore_openai(messaggio, codice="liberanos_guardrail"):
    return json.dumps({"error": {"message": messaggio, "type": "invalid_request_error", "code": codice}},
                      ensure_ascii=False).encode("utf-8")


class Gestore(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LiberanosGuardrail"
    sys_version = ""

    def log_message(self, formato, *argomenti):
        return

    def rispondi(self, codice, corpo, tipo="application/json"):
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def leggi_corpo(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            parti, totale = [], 0
            while True:
                riga = self.rfile.readline(1024).strip()
                misura = int(riga.split(b";")[0], 16)
                if misura == 0:
                    self.rfile.readline(1024)
                    break
                totale += misura
                if totale > MASSIMO_CORPO:
                    raise OverflowError
                parti.append(self.rfile.read(misura))
                self.rfile.readline(1024)
            return b"".join(parti)
        lunghezza = int(self.headers.get("Content-Length") or 0)
        if lunghezza > MASSIMO_CORPO:
            raise OverflowError
        return self.rfile.read(lunghezza) if lunghezza else b""

    def do_GET(self):
        if self.path == "/salute":
            stato = IMPOSTAZIONI.attuali()
            corpo = json.dumps({"ok": stato is not None, "attivo": bool(stato and stato[0]["attivo"]),
                                "firma": bool(stato and stato[2])}).encode()
            return self.rispondi(200 if stato is not None else 503, corpo)
        return self.inoltra(b"")

    def do_POST(self):
        try:
            corpo = self.leggi_corpo()
        except OverflowError:
            self.close_connection = True
            return self.rispondi(413, errore_openai("request too large"))
        except ValueError:
            self.close_connection = True
            return self.rispondi(400, errore_openai("bad request"))
        return self.inoltra(corpo)

    def destinazione(self):
        for prefisso, base in DESTINAZIONI.items():
            if self.path.startswith(prefisso):
                resto = self.path[len(prefisso):]
                if ".." in resto or resto.startswith("/"):
                    return None, None
                return base, resto
        return None, None

    def inoltra(self, corpo):
        base, resto = self.destinazione()
        if base is None:
            return self.rispondi(404, errore_openai("not found"))
        stato = IMPOSTAZIONI.attuali()
        if stato is None:
            # senza impostazioni valide non esce niente: meglio una chat ferma che dati in chiaro
            return self.rispondi(503, errore_openai("Liberanos Guardrail: impostazioni assenti o non valide."))
        impostazioni, testi, chiave_firma = stato
        parte = impostazioni["anonimizzazione"]
        attivo = impostazioni["attivo"] and parte["attiva"]
        percorso = resto.split("?", 1)[0].rstrip("/")
        sessione = None
        if self.command == "POST" and attivo:
            if percorso not in ("chat/completions", "embeddings"):
                annota(f"POST {percorso}: non previsto, fermato")
                return self.rispondi(403, errore_openai(testi.get("percorso") or "Liberanos Guardrail: request type not allowed."))
            try:
                dati = json.loads(corpo or b"{}")
                if not isinstance(dati, dict):
                    raise ValueError
            except ValueError:
                return self.rispondi(400, errore_openai("Liberanos Guardrail: invalid JSON."))
            spenta_da = None
            if percorso == "chat/completions" and isinstance(dati.get("messages"), list):
                if parte["disattivabile"] != "nessuno":
                    spenta_da = anon.leggi_lasciapassare(chiave_firma, testi_ultimo_utente(dati["messages"]))
                togli_segni(dati["messages"])
                if spenta_da:
                    annota(f"POST {percorso}: anonimizzazione spenta dalla chat")
            esito, problema = esamina_a_parte(impostazioni, percorso, dati, testi.get("nota_modello") or "", bool(spenta_da))
            if problema is not None or "errore" in esito:
                if problema and problema.startswith("tempo:"):
                    nome = nome_regola(impostazioni, problema)
                    CONTATORI.aggiungi({"bloccati": 1, "fermati_tempo": 1})
                    annota(f"POST {percorso}: fermato, la regola {problema[6:]} ha superato il tempo massimo")
                    messaggio = (testi.get("tempo") or "Liberanos Guardrail: rule «{regola}» took too long, message stopped.")
                    return self.rispondi(503, errore_openai(messaggio.replace("{regola}", nome)))
                if esito and esito.get("errore") == "troppi":
                    CONTATORI.aggiungi({"bloccati": 1, "fermati_troppi": 1})
                    annota(f"POST {percorso}: fermato, troppi dati da coprire")
                    return self.rispondi(400, errore_openai(testi.get("troppi") or "Liberanos Guardrail: too many items to cover."))
                annota(f"POST {percorso}: esame non riuscito, fermato")
                return self.rispondi(503, errore_openai(testi.get("esame") or "Liberanos Guardrail: inspection failed."))
            if esito["fermati"]:
                nomi = ", ".join(esito["fermati"])
                CONTATORI.aggiungi({"bloccati": 1})
                annota(f"POST {percorso}: fermato da {len(esito['fermati'])} regole")
                messaggio = (testi.get("blocco") or "Liberanos Guardrail: message stopped ({categorie}).").replace("{categorie}", nomi)
                return self.rispondi(400, errore_openai(messaggio))
            if esito["non_leggibili"] and parte["non_leggibili"] == "blocca" and not (spenta_da and not parte["fermi_sempre"]):
                CONTATORI.aggiungi({"bloccati": 1, "fermati_non_leggibili": 1})
                annota(f"POST {percorso}: fermato (contenuto non leggibile)")
                return self.rispondi(400, errore_openai(testi.get("non_leggibile") or "Liberanos Guardrail: attachments cannot be inspected."))
            CONTATORI.aggiungi({**esito["conteggi"], "richieste": 1,
                                **({"non_leggibili": esito["non_leggibili"]} if esito["non_leggibili"] else {}),
                                **({"senza_anonimizzazione": 1} if spenta_da else {})})
            sessione = anon.Sessione.da_mappa(esito["mappa"])
            corpo = json.dumps(esito["dati"], ensure_ascii=False).encode("utf-8")
        elif self.command == "POST":
            CONTATORI.aggiungi({"richieste": 1, "senza_guardrail": 1})
        self.chiedi_al_fornitore(base, resto, corpo, sessione, set(parte["strumenti_valori_veri"]), percorso)

    def chiedi_al_fornitore(self, base, resto, corpo, sessione, strumenti_veri, percorso):
        indirizzo = urllib.parse.urlsplit(base + resto)
        if indirizzo.scheme == "https":
            connessione = http.client.HTTPSConnection(indirizzo.hostname, indirizzo.port or 443, timeout=ATTESA_FORNITORE,
                                                      context=ssl.create_default_context())
        elif indirizzo.scheme == "http" and DESTINAZIONI_IN_CHIARO:
            connessione = http.client.HTTPConnection(indirizzo.hostname, indirizzo.port or 80, timeout=ATTESA_FORNITORE)
        else:
            return self.rispondi(500, errore_openai("Liberanos Guardrail: destination not allowed."))
        intestazioni = {k: v for k, v in self.headers.items() if k.lower() not in INTESTAZIONI_TOLTE}
        intestazioni["Accept-Encoding"] = "identity"
        intestazioni["Host"] = indirizzo.netloc
        if self.command == "POST":
            intestazioni["Content-Length"] = str(len(corpo))
        destinazione = indirizzo.path + (f"?{indirizzo.query}" if indirizzo.query else "")
        try:
            connessione.request(self.command, destinazione, body=corpo if self.command == "POST" else None, headers=intestazioni)
            risposta = connessione.getresponse()
        except (OSError, http.client.HTTPException) as errore:
            annota(f"{self.command} {percorso}: fornitore non raggiungibile ({type(errore).__name__})")
            connessione.close()
            return self.rispondi(502, errore_openai("Liberanos Guardrail: provider unreachable."))
        try:
            self.consegna(risposta, sessione, strumenti_veri, percorso)
        except (BrokenPipeError, ConnectionResetError):
            annota(f"{self.command} {percorso}: la chat ha chiuso la connessione")
        except (OSError, http.client.HTTPException) as errore:
            annota(f"{self.command} {percorso}: risposta interrotta ({type(errore).__name__})")
        finally:
            connessione.close()
            self.close_connection = True

    def consegna(self, risposta, sessione, strumenti_veri, percorso):
        tipo = risposta.getheader("Content-Type", "application/json")
        da_ripristinare = sessione is not None and bool(sessione.per_segnaposto) and percorso == "chat/completions" \
            and risposta.status == 200
        flusso = "text/event-stream" in tipo
        if self.command == "POST":
            annota(f"POST {percorso} {risposta.status} oscurati={len(sessione.per_segnaposto) if sessione else 0}")
        self.send_response(risposta.status)
        self.send_header("Content-Type", tipo)
        for nome in ("x-request-id", "x-generation-id", "retry-after"):
            if risposta.getheader(nome):
                self.send_header(nome, risposta.getheader(nome))
        if flusso:
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            if not da_ripristinare:
                while True:
                    pezzo = risposta.read1(65536)
                    if not pezzo:
                        break
                    self.wfile.write(pezzo)
                    self.wfile.flush()
                return
            ripristino = RipristinoFlusso(sessione, strumenti_veri)
            while True:
                riga = risposta.readline()
                if not riga:
                    break
                testo = riga.decode("utf-8", errors="replace").rstrip("\r\n")
                for uscita in ripristino.riga(testo):
                    self.wfile.write((uscita + "\n").encode("utf-8"))
                self.wfile.flush()
            residui = ripristino.residui()
            if residui:
                self.wfile.write(("\n".join(residui) + "\n").encode("utf-8"))
                self.wfile.flush()
            return
        contenuto = risposta.read()
        if da_ripristinare and "json" in tipo:
            try:
                dati = json.loads(contenuto)
                if isinstance(dati, dict):
                    contenuto = json.dumps(ripristina_json(dati, sessione, strumenti_veri),
                                           ensure_ascii=False).encode("utf-8")
            except ValueError:
                pass
        self.send_header("Content-Length", str(len(contenuto)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(contenuto)


class Servizio(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


def principale():
    servizio = Servizio(("0.0.0.0", PORTA), Gestore)
    annota(f"Guardrail in ascolto sulla porta {PORTA}; impostazioni {'presenti' if IMPOSTAZIONI.attuali() else 'ASSENTI'}")
    try:
        servizio.serve_forever(poll_interval=1)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(principale())
