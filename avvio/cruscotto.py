# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Lato root del Cruscotto: richieste controllate, potenziamenti, ruoli e account in MongoDB, stato per la pagina.

uso: cruscotto.py prendi CARTELLA_RICHIESTE DESTINAZIONE      (la richiesta più vecchia, aperta senza seguire collegamenti)
     cruscotto.py applica FILE_RICHIESTA                       (aspetto, modelli, stile, chiavi, potenziamenti)
     cruscotto.py account FILE_RICHIESTA                       (stampa i campi già controllati, una riga per campo)
     cruscotto.py sincronizza [ruoli]                          (ruoli per combinazione di potenziamenti, account, assistenti)
     cruscotto.py stato                                        (scrive stato/cruscotto.json)
     cruscotto.py guardrail                                    (impostazioni del Guardrail: file per il container e per l'anteprima)
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PACCHETTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PACCHETTO, "servizio"))
from procedura import ErroreProcedura, Procedura  # noqa: E402
sys.path.insert(0, os.path.join(PACCHETTO, "guardrail"))
import anonimizzazione  # noqa: E402

CHAT = "/opt/liberanos/chat"
CONFIG = "/etc/liberanos"
COPIA_PROCEDURA = os.path.join(CONFIG, "procedura")
FILE_POTENZIAMENTI = os.path.join(CONFIG, "potenziamenti.json")
FILE_CHAT = os.path.join(CONFIG, "chat.conf")
STATO = "/var/lib/liberanos/stato"
COPIE = "/var/lib/liberanos/salvataggi"
GRUPPO_LETTURA = "liberanos-copie"
FILE_GUARDRAIL = os.path.join(CONFIG, "guardrail.json")
CARTELLA_GUARDRAIL = os.path.join(CHAT, "guardrail")
CONTATORI_GUARDRAIL = os.path.join(CHAT, "dati", "guardrail", "contatori.json")
UTENTE_GUARDRAIL = "liberanos-guardrail"
TESTI_GUARDRAIL_SERVIZIO = ("blocco", "non_leggibile", "nota_modello", "percorso", "tempo", "troppi", "esame")
# secondi per la prova delle regole al salvataggio: resistenza delle espressioni scritte a mano ed esempi
TEMPO_VERIFICA_GUARDRAIL = 60
TESTI_GUARDRAIL_APPROVAZIONE = ("titolo", "coperto", "bloccato", "nessuno", "spiegazione", "spiegazione_blocco", "invia",
                                "annulla", "torna", "non_disponibile", "interruttore_acceso", "interruttore_spento",
                                "interruttore_aiuto", "spegni_titolo", "spegni_testo", "spegni", "rinuncia", "lasciapassare_negato")
POTENZIAMENTI = ("ricerca", "ocr", "voce", "immagini", "wolfram", "documenti")
PER_ACCOUNT = ("ricerca", "documenti", "personalita", "immagini", "wolfram")
FORNITORI_IMMAGINI = ("openai", "gemini", "flux")
STRUMENTO_IMMAGINI = {"openai": "image_gen_oai", "gemini": "gemini_image_gen", "flux": "flux"}
EMAIL = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,180}\.[a-z]{2,24}$")
CHIAVE = re.compile(r"^[A-Za-z0-9_\-.:]{8,300}$")
MASSIMO_RICHIESTA = 1024 * 1024


class Rifiuto(Exception):
    def __init__(self, chiave, **parametri):
        super().__init__(chiave)
        self.chiave = chiave
        self.parametri = parametri


# ---------------------------------------------------------------- utilità

def leggi_json(percorso, predefinito=None):
    try:
        with open(percorso, encoding="utf-8") as file:
            dati = json.load(file)
        return dati
    except (OSError, ValueError):
        return {} if predefinito is None else predefinito


def scrivi_json(percorso, dati, modo=0o600, gruppo=None):
    provvisorio = f"{percorso}.{os.getpid()}"
    descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, modo)
    with os.fdopen(descrittore, "w", encoding="utf-8") as file:
        json.dump(dati, file, ensure_ascii=False, indent=1)
        file.write("\n")
    os.chmod(provvisorio, modo)
    if gruppo is not None:
        os.chown(provvisorio, 0, gruppo)
    os.replace(provvisorio, percorso)


def gid_lettura():
    try:
        import grp
        return grp.getgrnam(GRUPPO_LETTURA).gr_gid
    except (KeyError, ImportError):
        return None


def leggi_env():
    valori = {}
    try:
        with open(os.path.join(CHAT, ".env"), encoding="utf-8") as file:
            for riga in file:
                nome, uguale, valore = riga.rstrip("\n").partition("=")
                if uguale:
                    valori[nome] = valore
    except OSError:
        pass
    return valori


def vista(chiave):
    return ("…" + chiave[-4:]) if chiave else ""


def chiama(metodo, indirizzo, intestazioni=None, corpo=None, attesa=20):
    richiesta = urllib.request.Request(indirizzo, method=metodo, data=json.dumps(corpo).encode() if corpo is not None else None)
    richiesta.add_header("User-Agent", "Liberanos")
    for nome, valore in (intestazioni or {}).items():
        richiesta.add_header(nome, valore)
    if corpo is not None:
        richiesta.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(richiesta, timeout=attesa) as risposta:
            testo = risposta.read(5_000_000)
            try:
                return risposta.status, json.loads(testo or b"{}")
            except ValueError:
                return risposta.status, {"testo": testo[:200].decode(errors="replace")}
    except urllib.error.HTTPError as errore:
        try:
            return errore.code, json.loads(errore.read(100_000) or b"{}")
        except ValueError:
            return errore.code, {}
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}


# ---------------------------------------------------------------- richieste dalla pagina

def comando_prendi(cartella, destinazione):
    # la richiesta più vecchia: file normale, piccolo, aperto dalla cartella senza seguire collegamenti; poi tolta
    try:
        descrittore = os.open(cartella, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return 1
    try:
        nomi = sorted(n for n in os.listdir(descrittore) if re.fullmatch(r"[0-9]{10,13}-[a-f0-9]{8}\.json", n))
        if not nomi:
            return 1
        nome = nomi[0]
        try:
            file_fd = os.open(nome, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descrittore)
        except OSError:
            os.unlink(nome, dir_fd=descrittore)
            return 2
        with os.fdopen(file_fd, "rb") as file:
            informazioni = os.fstat(file.fileno())
            contenuto = file.read(MASSIMO_RICHIESTA + 1) if stat.S_ISREG(informazioni.st_mode) else b""
        os.unlink(nome, dir_fd=descrittore)
        if not contenuto or len(contenuto) > MASSIMO_RICHIESTA:
            return 2
        uscita = os.open(destinazione, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(uscita, "wb") as file:
            file.write(contenuto)
        print(nome[:-5])
        return 0
    finally:
        os.close(descrittore)


def leggi_richiesta(percorso):
    dati = leggi_json(percorso)
    if not isinstance(dati, dict) or not isinstance(dati.get("azione"), str) or not isinstance(dati.get("dati", {}), dict):
        raise Rifiuto("cruscotto.errore.richiesta")
    return dati["azione"], dati.get("dati", {})


def procedura_root():
    # la stessa logica della procedura guidata, sulla copia di root e senza il blocco "installazione avviata"
    procedura = Procedura(COPIA_PROCEDURA, STATO)
    procedura._modificabile = lambda: None
    return procedura


def applica_aspetto(dati):
    procedura = procedura_root()
    attuale = leggi_json(os.path.join(COPIA_PROCEDURA, "procedura.json")).get("aspetto", {})
    richiesta = {"nome": dati.get("nome", attuale.get("nome", "")), "saluto": dati.get("saluto", attuale.get("saluto", "")),
                 "lingua": attuale.get("lingua", "it")}
    if dati.get("logo"):
        richiesta["logo"] = dati["logo"]
    if dati.get("logo_rimuovi"):
        richiesta["logo_rimuovi"] = True
    procedura.salva_aspetto(richiesta)
    # salva_aspetto riscrive la sezione: lo stile, che vive lì accanto, non va perso
    if attuale.get("stile"):
        imposta_aspetto("stile", attuale["stile"])


def imposta_aspetto(campo, valore):
    percorso = os.path.join(COPIA_PROCEDURA, "procedura.json")
    dati = leggi_json(percorso)
    dati.setdefault("aspetto", {})[campo] = valore
    scrivi_json(percorso, dati)


def applica_stile(dati):
    testo = str(dati.get("stile", "")).strip()
    if len(testo) > 1500 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f<>]", testo):
        raise Rifiuto("cruscotto.errore.stile")
    imposta_aspetto("stile", testo)


def applica_modelli(dati):
    procedura = procedura_root()
    modelli = dati.get("modelli")
    procedura.salva_modelli({"modelli": modelli})
    # prezzi a mano: solo numeri, solo per i modelli scelti; restano finché non si torna ai prezzi di OpenRouter
    percorso = os.path.join(COPIA_PROCEDURA, "procedura.json")
    salvati = leggi_json(percorso)
    richiesti = {m.get("id"): m for m in modelli if isinstance(m, dict)}
    for modello in salvati.get("modelli", {}).get("elenco", []):
        voce = richiesti.get(modello["id"], {})
        for campo in ("ingresso", "uscita"):
            valore = voce.get(f"{campo}_manuale")
            if valore is None or valore == "":
                modello.pop(f"{campo}_manuale", None)
                continue
            try:
                numero = float(valore)
            except (TypeError, ValueError):
                raise Rifiuto("cruscotto.errore.prezzo", id=modello["id"][:60])
            if not 0 <= numero <= 10000:
                raise Rifiuto("cruscotto.errore.prezzo", id=modello["id"][:60])
            modello[f"{campo}_manuale"] = round(numero, 4)
    scrivi_json(percorso, salvati)


def applica_chiavi(dati):
    procedura = procedura_root()
    env = leggi_env()
    # salva_chiavi verifica presso OpenRouter e Tavily; se la pagina non manda una chiave nuova vale quella del .env
    segreti = os.path.join(COPIA_PROCEDURA, "segreti.json")
    scrivi_json(segreti, {"openrouter": env.get("OPENROUTER_KEY", ""), "tavily": env.get("TAVILY_API_KEY", "")})
    procedura.salva_chiavi({"openrouter": dati.get("openrouter", ""), "tavily": dati.get("tavily", ""),
                            "tavily_rimuovi": bool(dati.get("tavily_rimuovi"))})


def verifica_chiave(tipo, chiave):
    # una chiamata di sola lettura per servizio, dove esiste; dove non esiste ci si ferma alla forma
    if not CHIAVE.match(chiave or ""):
        raise Rifiuto("cruscotto.errore.chiave_forma", servizio=tipo)
    verifiche = {
        "mistral": lambda: chiama("GET", "https://api.mistral.ai/v1/models", {"Authorization": f"Bearer {chiave}"}),
        "openai": lambda: chiama("GET", "https://api.openai.com/v1/models", {"Authorization": f"Bearer {chiave}"}),
        "gemini": lambda: chiama("GET", "https://generativelanguage.googleapis.com/v1beta/models?key=" + urllib.parse.quote(chiave)),
        "wolfram": lambda: chiama("GET", "https://api.wolframalpha.com/v1/result?i=2%2B2&appid=" + urllib.parse.quote(chiave)),
        "cohere": lambda: chiama("GET", "https://api.cohere.com/v1/models", {"Authorization": f"Bearer {chiave}"}),
    }
    if tipo not in verifiche or os.environ.get("LIBERANOS_SENZA_VERIFICHE") == "1":
        return
    codice, _ = verifiche[tipo]()
    if codice == 0:
        raise Rifiuto("cruscotto.errore.chiave_rete", servizio=tipo)
    if codice != 200:
        raise Rifiuto("cruscotto.errore.chiave_rifiutata", servizio=tipo, codice=codice)


def flags_validi(voce):
    if not isinstance(voce, dict):
        return {nome: False for nome in PER_ACCOUNT}
    return {nome: bool(voce.get(nome)) for nome in PER_ACCOUNT}


def applica_potenziamenti(dati):
    attuali = leggi_json(FILE_POTENZIAMENTI)
    ambiente = leggi_json(os.path.join(STATO, "ambiente.json"))
    nuovi = json.loads(json.dumps(attuali))
    servizio_chiave = {"ocr": "mistral", "voce": "openai", "wolfram": "wolfram"}
    for nome in POTENZIAMENTI:
        richiesta = dati.get(nome)
        if not isinstance(richiesta, dict):
            continue
        voce = nuovi.setdefault(nome, {})
        voce["attivo"] = bool(richiesta.get("attivo"))
        chiave_nuova = str(richiesta.get("chiave") or "").strip()
        if nome == "ricerca":
            riordino = richiesta.get("riordino", "nessuno")
            if riordino not in ("nessuno", "jina", "cohere"):
                raise Rifiuto("cruscotto.errore.richiesta")
            nuova_riordino = str(richiesta.get("chiave_riordino") or "").strip()
            if riordino != voce.get("riordino"):
                # cambiato servizio di riordino: la chiave del precedente non vale più
                voce.pop("chiave_riordino", None)
            voce["riordino"] = riordino
            if nuova_riordino:
                verifica_chiave(riordino, nuova_riordino)
                voce["chiave_riordino"] = nuova_riordino
            if riordino != "nessuno" and not voce.get("chiave_riordino"):
                raise Rifiuto("cruscotto.errore.chiave_mancante", potenziamento="ricerca")
            if voce["attivo"] and not leggi_env().get("TAVILY_API_KEY"):
                raise Rifiuto("cruscotto.errore.serve_tavily")
            continue
        if nome == "immagini":
            fornitore = richiesta.get("fornitore", voce.get("fornitore", "openai"))
            if fornitore not in FORNITORI_IMMAGINI:
                raise Rifiuto("cruscotto.errore.richiesta")
            if fornitore != voce.get("fornitore") and not chiave_nuova:
                voce.pop("chiave", None)
            voce["fornitore"] = fornitore
            servizio_chiave["immagini"] = {"openai": "openai", "gemini": "gemini", "flux": "flux"}[fornitore]
        if nome == "documenti":
            if voce["attivo"] and not (ambiente.get("esito") == "completa"):
                raise Rifiuto("cruscotto.errore.documenti_leggera")
            fornitore = richiesta.get("fornitore", voce.get("fornitore", "openrouter"))
            if fornitore not in ("openrouter", "openai"):
                raise Rifiuto("cruscotto.errore.richiesta")
            voce["fornitore"] = fornitore
            if fornitore == "openrouter":
                voce.pop("chiave", None)
                continue
            servizio_chiave["documenti"] = "openai"
        if chiave_nuova:
            verifica_chiave(servizio_chiave[nome], chiave_nuova)
            voce["chiave"] = chiave_nuova
        if voce["attivo"] and not voce.get("chiave"):
            raise Rifiuto("cruscotto.errore.chiave_mancante", potenziamento=nome)
    if "predefiniti" in dati:
        nuovi["predefiniti"] = flags_validi(dati["predefiniti"])
    if isinstance(dati.get("account"), dict):
        matrice = {}
        for email, voce in dati["account"].items():
            if isinstance(email, str) and EMAIL.match(email.lower()):
                matrice[email.lower()] = flags_validi(voce)
        nuovi["account"] = matrice
    scrivi_json(FILE_POTENZIAMENTI, nuovi)


def nomi_regole():
    # i nomi delle regole pronte nella lingua della chat: le regole sono dati, una volta salvate restano come sono
    t = testi_lingua()
    nomi = {}
    for profilo in anonimizzazione.PROFILI:
        for voce in anonimizzazione.regole_profilo(profilo):
            chiave = f"guardrail.regola.{voce['id']}"
            if t(chiave) != chiave:
                nomi[voce["id"]] = t(chiave)
    return nomi


def leggi_guardrail():
    # il file di root: impostazioni e chiave dell'anteprima; se manca si parte da quelle di serie con una chiave nuova
    dati = leggi_json(FILE_GUARDRAIL)
    chiave = dati.get("chiave_anteprima") if isinstance(dati.get("chiave_anteprima"), str) else ""
    if not re.fullmatch(r"[a-f0-9]{48}", chiave):
        chiave = secrets.token_hex(24)
    # la chiave che firma i lasciapassare della chat: la conoscono solo il servizio (per crearli) e il Guardrail (per leggerli)
    firma = dati.get("chiave_firma") if isinstance(dati.get("chiave_firma"), str) else ""
    if not re.fullmatch(r"[a-f0-9]{64}", firma):
        firma = secrets.token_hex(32)
    salvate = dati.get("impostazioni")
    if isinstance(salvate, dict):
        impostazioni = anonimizzazione.normalizza_impostazioni(salvate)
    else:
        impostazioni = anonimizzazione.impostazioni_predefinite(nomi=nomi_regole())
    return {"impostazioni": impostazioni, "chiave_anteprima": chiave, "chiave_firma": firma}


def rifiuto_regola(errore):
    # "regola:Nome:campo" dalla normalizzazione: il messaggio nomina la regola e il campo da correggere
    parti = str(errore).split(":")
    if parti[0] == "regola" and len(parti) >= 3:
        t = testi_lingua()
        chiave = f"cruscotto.guardrail.problema.{parti[-1]}"
        spiegazione = t(chiave)
        return Rifiuto("cruscotto.errore.guardrail_campo", regola=":".join(parti[1:-1]),
                       campo=parti[-1] if spiegazione == chiave else spiegazione)
    return Rifiuto("cruscotto.errore.guardrail", campo=str(errore))


def verifica_regole(impostazioni):
    """Prima di salvare: ogni espressione scritta a mano messa alla prova in un processo a parte, poi gli esempi di ogni regola."""
    esito, problema = anonimizzazione.esegui_a_parte("verifica", {"impostazioni": impostazioni}, TEMPO_VERIFICA_GUARDRAIL)
    regole = impostazioni["anonimizzazione"]["regole"]
    if problema is not None:
        if problema.startswith("tempo:"):
            numero = int(problema[6:] or 0)
            nome = regole[numero - 1]["nome"] if 0 < numero <= len(regole) else "?"
            raise Rifiuto("cruscotto.errore.guardrail_lenta", regola=nome)
        raise Rifiuto("cruscotto.errore.guardrail", campo="verifica")
    for voce in esito.get("problemi") or []:
        if voce.get("problema") == "lenta":
            raise Rifiuto("cruscotto.errore.guardrail_lenta", regola=voce.get("regola", "?"))
        if voce.get("atteso") == "si":
            raise Rifiuto("cruscotto.errore.guardrail_esempio_si", regola=voce.get("regola", "?"), esempio=voce.get("esempio", ""),
                          altra=voce.get("deciso_da") or "-")
        raise Rifiuto("cruscotto.errore.guardrail_esempio_no", regola=voce.get("regola", "?"), esempio=voce.get("esempio", ""),
                      preso=voce.get("preso", ""))


def applica_guardrail(dati):
    try:
        impostazioni = anonimizzazione.normalizza_impostazioni(dati.get("impostazioni"), severo=True)
    except ValueError as errore:
        raise rifiuto_regola(errore) from None
    verifica_regole(impostazioni)
    attuale = leggi_guardrail()
    attuale["impostazioni"] = impostazioni
    scrivi_json(FILE_GUARDRAIL, attuale)
    scrivi_file_guardrail(attuale)


def gid_di(nome):
    try:
        import grp
        return grp.getgrnam(nome).gr_gid
    except (KeyError, ImportError):
        return None


def scrivi_file_guardrail(attuale):
    # due copie derivate: quella del container (testi per gli errori) e quella dell'anteprima (testi della finestra)
    t = testi_lingua()
    servizio = {nome: t(f"guardrail.servizio.{nome}") for nome in TESTI_GUARDRAIL_SERVIZIO}
    approvazione = {nome: t(f"guardrail.approvazione.{nome}") for nome in TESTI_GUARDRAIL_APPROVAZIONE}
    if os.path.isdir(CARTELLA_GUARDRAIL):
        gruppo = gid_di(UTENTE_GUARDRAIL)
        scrivi_json(os.path.join(CARTELLA_GUARDRAIL, "impostazioni.json"),
                    {"impostazioni": attuale["impostazioni"], "testi": servizio, "chiave_firma": attuale["chiave_firma"]},
                    0o640 if gruppo is not None else 0o644, gruppo)
    os.makedirs(STATO, exist_ok=True)
    try:
        porta = porta_chat()
    except OSError:
        porta = 0
    scrivi_json(os.path.join(STATO, "guardrail.json"),
                {"impostazioni": attuale["impostazioni"], "testi": approvazione, "chiave_anteprima": attuale["chiave_anteprima"],
                 "chiave_firma": attuale["chiave_firma"], "porta_chat": porta},
                0o640, gid_lettura())


def comando_guardrail():
    attuale = leggi_guardrail()
    salvato = leggi_json(FILE_GUARDRAIL)
    if salvato.get("chiave_anteprima") != attuale["chiave_anteprima"] or salvato.get("chiave_firma") != attuale["chiave_firma"]:
        scrivi_json(FILE_GUARDRAIL, attuale)
    scrivi_file_guardrail(attuale)
    print(attuale["chiave_anteprima"])
    return 0


def contatori_guardrail():
    # gli ultimi sette giorni, sommati per voce: la panoramica non ha bisogno di altro
    dati = leggi_json(CONTATORI_GUARDRAIL)
    giorni = dati.get("giorni") if isinstance(dati.get("giorni"), dict) else {}
    ultimi = sorted(giorni)[-7:]
    oggi = time.strftime("%Y-%m-%d")
    somma = {}
    for giorno in ultimi:
        for nome, numero in (giorni.get(giorno) or {}).items():
            if isinstance(numero, int):
                somma[nome] = somma.get(nome, 0) + numero
    return {"oggi": {k: v for k, v in (giorni.get(oggi) or {}).items() if isinstance(v, int)}, "settimana": somma,
            "aggiornato": dati.get("aggiornato", 0)}


def comando_applica(percorso):
    try:
        azione, dati = leggi_richiesta(percorso)
        esegui = {"aspetto": applica_aspetto, "stile": applica_stile, "modelli": applica_modelli,
                  "chiavi": applica_chiavi, "potenziamenti": applica_potenziamenti, "guardrail": applica_guardrail}.get(azione)
        if esegui is None:
            raise Rifiuto("cruscotto.errore.richiesta")
        esegui(dati)
    except Rifiuto as rifiuto:
        print(json.dumps({"errore": rifiuto.chiave, "parametri": rifiuto.parametri}))
        return 1
    except ErroreProcedura as errore:
        print(json.dumps({"errore": errore.chiave, "parametri": errore.parametri}))
        return 1
    return 0


def comando_account(percorso):
    # campi di una richiesta sugli account, controllati; la password non si stampa: resta nel file, letto da chi crea
    try:
        azione, dati = leggi_richiesta(percorso)
        email = str(dati.get("email", "")).strip().lower()
        if not EMAIL.match(email):
            raise Rifiuto("procedura.errore.email")
        uscita = {"azione": azione, "email": email}
        if azione == "account_nuovo":
            nome = str(dati.get("nome", "")).strip()
            utente = str(dati.get("utente", "")).strip().lower()
            if not 1 <= len(nome) <= 60 or re.search(r"[\x00-\x1f\x7f<>\"'`$\\]", nome):
                raise Rifiuto("procedura.errore.nome_admin")
            if not re.fullmatch(r"[a-z0-9._-]{3,30}", utente):
                raise Rifiuto("procedura.errore.utente")
            uscita.update(nome=nome, utente=utente)
        if azione in ("account_nuovo", "account_password"):
            password = str(dati.get("password", ""))
            if not 12 <= len(password) <= 128 or "\n" in password or "\r" in password:
                raise Rifiuto("procedura.errore.password_corta")
            if not (re.search(r"[A-Za-z]", password) and re.search(r"[0-9]", password)):
                raise Rifiuto("procedura.errore.password_debole")
        if azione == "account_admin":
            uscita["admin"] = "si" if dati.get("admin") else "no"
        if azione not in ("account_nuovo", "account_password", "account_elimina", "account_admin"):
            raise Rifiuto("cruscotto.errore.richiesta")
    except Rifiuto as rifiuto:
        print(json.dumps({"errore": rifiuto.chiave, "parametri": rifiuto.parametri}))
        return 1
    for nome, valore in uscita.items():
        print(f"{nome}={valore}")
    return 0


# ---------------------------------------------------------------- MongoDB e LibreChat

def mongo(script, variabili=None):
    # la password di MongoDB resta nel container: lo script si autentica con le sue variabili, mai tra gli argomenti
    comando = ["docker", "exec"]
    for nome, valore in (variabili or {}).items():
        comando += ["-e", f"{nome}={valore}"]
    accesso = "db.getSiblingDB('admin').auth(process.env.MONGO_INITDB_ROOT_USERNAME, process.env.MONGO_INITDB_ROOT_PASSWORD); "
    comando += ["liberanos-mongo", "mongosh", "--quiet", "--norc", "mongodb://127.0.0.1:27017/admin", "--eval", accesso + script]
    risultato = subprocess.run(comando, capture_output=True, text=True, timeout=120)
    righe = [r for r in risultato.stdout.strip().splitlines() if r.strip()]
    return righe[-1] if righe else ""


def utenti():
    testo = mongo('print(JSON.stringify(db.getSiblingDB("LibreChat").users.find({}, {email: 1, name: 1, username: 1, '
                  'role: 1, createdAt: 1}).sort({createdAt: 1}).toArray().map(u => ({id: String(u._id), email: u.email, '
                  'nome: u.name || "", utente: u.username || "", ruolo: u.role || "USER", creato: u.createdAt ? '
                  'new Date(u.createdAt).getTime() : 0}))))')
    try:
        elenco = json.loads(testo)
        return elenco if isinstance(elenco, list) else []
    except ValueError:
        return []


def flags_effettivi(potenziamenti, voce, env):
    # ciò che un account ha davvero: la sua casella e, insieme, il potenziamento acceso per tutti
    acceso = {
        "ricerca": bool(env.get("TAVILY_API_KEY")) and (potenziamenti.get("ricerca") or {}).get("attivo", True) is not False,
        "documenti": bool((potenziamenti.get("documenti") or {}).get("attivo")),
        "personalita": True,
        "immagini": bool((potenziamenti.get("immagini") or {}).get("attivo")),
        "wolfram": bool((potenziamenti.get("wolfram") or {}).get("attivo")),
    }
    return {nome: bool(voce.get(nome)) and acceso[nome] for nome in PER_ACCOUNT}


def nome_ruolo(flags):
    return "LIBERANOS_" + "".join("1" if flags[nome] else "0" for nome in PER_ACCOUNT)


def gettone_admin(amministratore, env):
    # un gettone di cinque minuti firmato con la chiave della chat, a nome dell'amministratore, per le sue API
    def b64(dati):
        return base64.urlsafe_b64encode(dati).rstrip(b"=").decode()
    adesso = int(time.time())
    testa = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    corpo = b64(json.dumps({"id": amministratore["id"], "username": amministratore.get("utente", ""), "provider": "local",
                            "email": amministratore["email"], "iat": adesso, "exp": adesso + 300}).encode())
    firma = hmac.new(env.get("JWT_SECRET", "").encode(), f"{testa}.{corpo}".encode(), hashlib.sha256).digest()
    return f"{testa}.{corpo}.{b64(firma)}"


def porta_chat():
    for riga in open(FILE_CHAT, encoding="utf-8"):
        if riga.startswith("PORTA_CHAT="):
            return int(riga.strip().split("=", 1)[1])
    return 3080


def testi_lingua():
    lingua = leggi_json(os.path.join(COPIA_PROCEDURA, "procedura.json")).get("aspetto", {}).get("lingua", "it")
    base = leggi_json(os.path.join(PACCHETTO, "lingue", "it.json"))
    scelta = leggi_json(os.path.join(PACCHETTO, "lingue", f"{lingua}.json")) if re.fullmatch(r"[a-z]{2,3}", str(lingua)) else {}
    return lambda chiave: scelta.get(chiave) or base.get(chiave) or chiave


def assistenti(potenziamenti, ruoli_con, amministratore, env):
    # gli assistenti pronti (Immagini, Calcoli): creati a nome dell'amministratore e condivisi con i ruoli che li hanno
    t = testi_lingua()
    procedura = leggi_json(os.path.join(COPIA_PROCEDURA, "procedura.json"))
    modelli = procedura.get("modelli", {}).get("elenco", [])
    modello = next((m["id"] for m in modelli if m.get("predefinito")), modelli[0]["id"] if modelli else "")
    base = f"http://127.0.0.1:{porta_chat()}"
    intestazioni = {"Authorization": f"Bearer {gettone_admin(amministratore, env)}"}
    registro = potenziamenti.setdefault("assistenti", {})
    esiti = {}
    definizioni = {
        "immagini": (STRUMENTO_IMMAGINI.get((potenziamenti.get("immagini") or {}).get("fornitore", "openai")), "assistente.immagini"),
        "wolfram": ("wolfram", "assistente.wolfram"),
    }
    for nome, (strumento, chiave_testi) in definizioni.items():
        acceso = bool((potenziamenti.get(nome) or {}).get("attivo")) and strumento
        voce = registro.get(nome) or {}
        if not acceso and not voce:
            continue
        corpo = {"name": t(f"{chiave_testi}.nome"), "description": t(f"{chiave_testi}.descrizione"),
                 "instructions": t(f"{chiave_testi}.istruzioni"), "provider": "OpenRouter", "model": modello,
                 "tools": [strumento] if acceso else []}
        if not voce.get("id"):
            codice, risposta = chiama("POST", f"{base}/api/agents", intestazioni, corpo)
            if codice not in (200, 201) or not isinstance(risposta, dict) or not risposta.get("id"):
                esiti[nome] = f"creazione {codice}"
                continue
            voce = {"id": risposta["id"]}
        else:
            codice, _ = chiama("PATCH", f"{base}/api/agents/{voce['id']}", intestazioni, corpo)
            if codice not in (200, 201):
                esiti[nome] = f"aggiornamento {codice}"
        if not voce.get("_id"):
            voce["_id"] = mongo('const a = db.getSiblingDB("LibreChat").agents.findOne({id: process.env.ID}); '
                                'print(a ? String(a._id) : "")', {"ID": voce["id"]})
        registro[nome] = voce
        if not voce.get("_id"):
            esiti[nome] = "identificativo"
            continue
        tutti = sorted(set(ruoli_con.get("__tutti__", [])))
        con = sorted(set(ruoli_con.get(nome, []))) if acceso else []
        corpo_permessi = {"updated": [{"type": "role", "id": r, "accessRoleId": "agent_viewer"} for r in con],
                          "removed": [{"type": "role", "id": r} for r in tutti if r not in con], "public": False}
        codice, _ = chiama("PUT", f"{base}/api/permissions/agent/{voce['_id']}", intestazioni, corpo_permessi)
        esiti[nome] = "ok" if codice in (200, 201) else f"condivisione {codice}"
    return esiti


def comando_sincronizza(modo="tutto"):
    potenziamenti = leggi_json(FILE_POTENZIAMENTI)
    env = leggi_env()
    elenco = utenti()
    if not elenco:
        print(json.dumps({"errore": "cruscotto.errore.utenti"}))
        return 1
    predefiniti = flags_validi(potenziamenti.get("predefiniti") or {"ricerca": True, "personalita": True})
    matrice = potenziamenti.get("account") or {}
    ruoli, assegnazioni, ruoli_con = {}, [], {"__tutti__": []}
    for flags_base in [predefiniti] + [flags_validi(v) for v in matrice.values()]:
        effettivi = flags_effettivi(potenziamenti, flags_base, env)
        ruoli[nome_ruolo(effettivi)] = effettivi
    for utente in elenco:
        if utente["ruolo"] == "ADMIN":
            continue
        effettivi = flags_effettivi(potenziamenti, flags_validi(matrice.get(utente["email"].lower(), predefiniti)), env)
        nome = nome_ruolo(effettivi)
        ruoli[nome] = effettivi
        assegnazioni.append({"email": utente["email"], "ruolo": nome})
    for nome, flags in ruoli.items():
        ruoli_con["__tutti__"].append(nome)
        for campo in ("immagini", "wolfram"):
            if flags[campo]:
                ruoli_con.setdefault(campo, []).append(nome)
    ammin = flags_effettivi(potenziamenti, {n: True for n in PER_ACCOUNT}, env)
    specifica = {"ruoli": [dict(nome=n, **f) for n, f in ruoli.items()], "utenti": assegnazioni, "admin": ammin,
                 "predefinito": flags_effettivi(potenziamenti, predefiniti, env)}
    script = r'''
const s = JSON.parse(process.env.SPEC);
const c = db.getSiblingDB("LibreChat");
const base = (c.roles.findOne({name: "USER"}) || {}).permissions || {};
const metti = (p, tipo, valori) => { p[tipo] = Object.assign({}, p[tipo] || {}, valori); };
const permessi = (r) => {
  const p = JSON.parse(JSON.stringify(base));
  metti(p, "WEB_SEARCH", {USE: r.ricerca});
  metti(p, "FILE_SEARCH", {USE: r.documenti});
  metti(p, "AGENTS", {USE: true, CREATE: r.personalita, SHARE: false, SHARE_PUBLIC: false});
  metti(p, "RUN_CODE", {USE: false});
  return p;
};
for (const r of s.ruoli) {
  c.roles.updateOne({name: r.nome}, {$set: {name: r.nome, permissions: permessi(r)}}, {upsert: true});
}
const usati = s.ruoli.map(r => r.nome);
c.roles.deleteMany({name: {$regex: "^LIBERANOS_", $nin: usati}});
for (const u of s.utenti) { c.users.updateOne({email: u.email, role: {$ne: "ADMIN"}}, {$set: {role: u.ruolo}}); }
c.roles.updateOne({name: "USER"}, {$set: {"permissions.WEB_SEARCH.USE": s.predefinito.ricerca, "permissions.FILE_SEARCH.USE": s.predefinito.documenti, "permissions.RUN_CODE.USE": false}});
c.roles.updateOne({name: "ADMIN"}, {$set: {"permissions.WEB_SEARCH.USE": s.admin.ricerca, "permissions.FILE_SEARCH.USE": s.admin.documenti}});
print(JSON.stringify({ruoli: usati.length, utenti: s.utenti.length}));
'''
    esito = mongo(script, {"SPEC": json.dumps(specifica)})
    try:
        riepilogo = json.loads(esito)
    except ValueError:
        print(json.dumps({"errore": "cruscotto.errore.ruoli", "parametri": {"dettaglio": esito[:120]}}))
        return 1
    amministratore = next((u for u in elenco if u["ruolo"] == "ADMIN"), None)
    if modo == "tutto" and amministratore and (potenziamenti.get("immagini") or potenziamenti.get("wolfram") or potenziamenti.get("assistenti")):
        riepilogo["assistenti"] = assistenti(potenziamenti, ruoli_con, amministratore, env)
        scrivi_json(FILE_POTENZIAMENTI, potenziamenti)
    print(json.dumps(riepilogo))
    return 0


# ---------------------------------------------------------------- stato per la pagina

def contenitori():
    risultato = subprocess.run(["docker", "ps", "-a", "--filter", "name=liberanos-", "--format", "{{.Names}}|{{.Status}}|{{.State}}"],
                               capture_output=True, text=True, timeout=30)
    elenco = []
    for riga in risultato.stdout.strip().splitlines():
        parti = riga.split("|")
        if len(parti) == 3:
            elenco.append({"nome": parti[0], "stato": parti[1][:60], "attivo": parti[2] == "running"})
    return elenco


def memoria():
    valori = {}
    try:
        for riga in open("/proc/meminfo", encoding="utf-8"):
            nome, _, resto = riga.partition(":")
            valori[nome] = int(resto.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return {"totale_mb": valori.get("MemTotal", 0), "disponibile_mb": valori.get("MemAvailable", 0),
            "swap_mb": valori.get("SwapTotal", 0)}


def disco():
    informazioni = os.statvfs("/")
    return {"totale_gb": round(informazioni.f_blocks * informazioni.f_frsize / 1e9, 1),
            "libero_gb": round(informazioni.f_bavail * informazioni.f_frsize / 1e9, 1)}


def uso_openrouter(env):
    chiave = env.get("OPENROUTER_KEY", "")
    if not chiave:
        return {}
    base = os.environ.get("LIBERANOS_OPENROUTER_BASE", "https://openrouter.ai/api/v1")
    codice, risposta = chiama("GET", f"{base}/key", {"Authorization": f"Bearer {chiave}"})
    dati = (risposta or {}).get("data") or {}
    if codice != 200:
        return {"errore": codice}
    return {campo: dati.get(campo) for campo in ("usage", "usage_daily", "usage_weekly", "usage_monthly", "limit", "limit_remaining", "is_free_tier")}


def copie():
    elenco = []
    try:
        for nome in sorted(os.listdir(COPIE), reverse=True):
            if re.fullmatch(r"liberanos-copia-[0-9]{8}-[0-9]{6}(-auto)?\.tar\.gz", nome):
                informazioni = os.stat(os.path.join(COPIE, nome))
                elenco.append({"nome": nome, "byte": informazioni.st_size, "quando": int(informazioni.st_mtime)})
    except OSError:
        pass
    return elenco


def comando_stato():
    env = leggi_env()
    potenziamenti = leggi_json(FILE_POTENZIAMENTI)
    procedura = leggi_json(os.path.join(COPIA_PROCEDURA, "procedura.json"))
    chat = {}
    try:
        for riga in open(FILE_CHAT, encoding="utf-8"):
            nome, uguale, valore = riga.strip().partition("=")
            if uguale and not nome.startswith("#"):
                chat[nome.lower()] = valore
    except OSError:
        pass
    vista_pot = {}
    for nome in POTENZIAMENTI:
        voce = potenziamenti.get(nome) or {}
        vista_pot[nome] = {"attivo": bool(voce.get("attivo")), "chiave": vista(voce.get("chiave", "")),
                           "fornitore": voce.get("fornitore", ""), "riordino": voce.get("riordino", "nessuno"),
                           "chiave_riordino": vista(voce.get("chiave_riordino", ""))}
    vista_pot["ricerca"]["attivo"] = bool(env.get("TAVILY_API_KEY")) and (potenziamenti.get("ricerca") or {}).get("attivo", True) is not False
    elenco_utenti = utenti() if any(c["nome"] == "liberanos-mongo" and c["attivo"] for c in contenitori()) else []
    aggiornamento = leggi_json(os.path.join(STATO, "aggiornamento.json"))
    stato = {
        "versione": open(os.path.join(PACCHETTO, "VERSIONE"), encoding="utf-8").read().strip(),
        "aggiornato": int(time.time()),
        "chat": chat,
        "ambiente": leggi_json(os.path.join(STATO, "ambiente.json")),
        "contenitori": contenitori(),
        "memoria": memoria(),
        "disco": disco(),
        "openrouter": uso_openrouter(env),
        "chiavi": {"openrouter": vista(env.get("OPENROUTER_KEY", "")), "tavily": vista(env.get("TAVILY_API_KEY", ""))},
        "aspetto": procedura.get("aspetto", {}),
        "modelli": procedura.get("modelli", {}).get("elenco", []),
        "potenziamenti": vista_pot,
        "predefiniti": flags_validi(potenziamenti.get("predefiniti") or {"ricerca": True, "personalita": True}),
        "matrice": {email: flags_validi(v) for email, v in (potenziamenti.get("account") or {}).items()},
        "utenti": elenco_utenti,
        "copie": copie(),
        "aggiornamento": aggiornamento,
        "assistenti": {n: bool(v.get("_id")) for n, v in (potenziamenti.get("assistenti") or {}).items()},
        "diagnosi": int(os.path.getmtime(os.path.join(STATO, "diagnosi.txt"))) if os.path.isfile(os.path.join(STATO, "diagnosi.txt")) else 0,
        "guardrail": {"impostazioni": leggi_guardrail()["impostazioni"], "contatori": contatori_guardrail(),
                      "rilevatori": list(anonimizzazione.RILEVATORI) + ["codice"], "strumenti": list(anonimizzazione.STRUMENTI_NOTI),
                      "controlli": list(anonimizzazione.CONTROLLI), "dove": list(anonimizzazione.DOVE),
                      "azioni": list(anonimizzazione.AZIONI_REGOLA), "tipi": list(anonimizzazione.TIPI_RICERCA),
                      "profili": {nome: anonimizzazione.regole_profilo(nome, nomi_regole()) for nome in anonimizzazione.PROFILI},
                      "parole_annuncio": {k: list(v) for k, v in anonimizzazione.PAROLE_ANNUNCIO.items()},
                      "parole_codice": list(anonimizzazione.PAROLE_CODICE)},
    }
    os.makedirs(STATO, exist_ok=True)
    scrivi_json(os.path.join(STATO, "cruscotto.json"), stato, 0o640, gid_lettura())
    return 0


def principale():
    comandi = {"prendi": (comando_prendi, 2, 2), "applica": (comando_applica, 1, 1), "account": (comando_account, 1, 1),
               "sincronizza": (comando_sincronizza, 0, 1), "stato": (comando_stato, 0, 0),
               "guardrail": (comando_guardrail, 0, 0)}
    if len(sys.argv) < 2 or sys.argv[1] not in comandi or not comandi[sys.argv[1]][1] <= len(sys.argv) - 2 <= comandi[sys.argv[1]][2]:
        sys.stderr.write(__doc__)
        return 2
    return comandi[sys.argv[1]][0](*sys.argv[2:])


if __name__ == "__main__":
    sys.exit(principale())
