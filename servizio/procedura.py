# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Logica della procedura guidata: validazione, salvataggio, verifiche presso OpenRouter e Tavily."""

import base64
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request

OPENROUTER = os.environ.get("LIBERANOS_OPENROUTER_BASE", "https://openrouter.ai/api/v1")
TAVILY = os.environ.get("LIBERANOS_TAVILY_BASE", "https://api.tavily.com")
DURATA_CATALOGO = 1800
MASSIMO_MODELLI = 12
LOGO_MASSIMO = 512 * 1024
TIPI_LOGO = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/svg+xml": "svg"}
FAMIGLIE = [
    ("moonshotai/", "Kimi"), ("anthropic/", "Claude"), ("openai/", "GPT"), ("google/gemini", "Gemini"),
    ("deepseek/", "DeepSeek"), ("mistralai/", "Mistral"), ("qwen/", "Qwen"), ("x-ai/", "Grok"), ("meta-llama/", "Llama"),
]
PASSI = ("aspetto", "chiavi", "modelli", "amministratore", "dominio")
RICHIESTA = "avvia-installazione"
SVG_PERICOLOSO = re.compile(rb"<script|<foreignobject|javascript:|\son[a-z]+\s*=|<iframe|<embed|<object", re.I)
TESTO_SEMPLICE = re.compile(r"^[^\x00-\x1f\x7f<>]*$")


class ErroreProcedura(Exception):
    """Errore da mostrare all'utente: porta la chiave di traduzione e i parametri."""

    def __init__(self, chiave, **parametri):
        super().__init__(chiave)
        self.chiave = chiave
        self.parametri = parametri


class Procedura:
    def __init__(self, cartella_dati, cartella_stato):
        self.cartella = cartella_dati
        self.stato = cartella_stato
        self.serratura = threading.Lock()
        self.catalogo = None
        self.catalogo_quando = 0
        os.makedirs(self.cartella, mode=0o700, exist_ok=True)

    # ------------------------------------------------------------ archivio

    def _percorso(self, nome):
        return os.path.join(self.cartella, nome)

    def _leggi(self, nome):
        try:
            with open(self._percorso(nome), encoding="utf-8") as file:
                dati = json.load(file)
            return dati if isinstance(dati, dict) else {}
        except (OSError, ValueError):
            return {}

    def _scrivi(self, nome, dati):
        # sempre 0600 e sempre atomico: un'interruzione a metà non lascia file monchi
        provvisorio = self._percorso(f".{nome}.{os.getpid()}.{threading.get_ident()}")
        descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descrittore, "w", encoding="utf-8") as file:
            json.dump(dati, file, ensure_ascii=False)
        os.replace(provvisorio, self._percorso(nome))

    def _aggiorna(self, sezione, valori, segreti=None):
        with self.serratura:
            dati = self._leggi("procedura.json")
            dati[sezione] = valori
            fatti = set(dati.get("passi_fatti", []))
            fatti.add(sezione)
            dati["passi_fatti"] = [p for p in PASSI if p in fatti]
            dati["aggiornato"] = int(time.time())
            self._scrivi("procedura.json", dati)
            if segreti:
                tutti = self._leggi("segreti.json")
                tutti.update(segreti)
                self._scrivi("segreti.json", tutti)

    # ------------------------------------------------------------ lettura per la pagina

    def situazione(self):
        # tutto tranne i segreti: delle chiavi solo le ultime 4 cifre, della password solo se c'è
        dati = self._leggi("procedura.json")
        segreti = self._leggi("segreti.json")
        dati["chiavi_viste"] = {
            "openrouter": ("…" + segreti["openrouter"][-4:]) if segreti.get("openrouter") else "",
            "tavily": ("…" + segreti["tavily"][-4:]) if segreti.get("tavily") else "",
        }
        dati["password_impostata"] = bool(segreti.get("password"))
        dati["logo"] = self._logo_presente()
        dati["indirizzo_server"] = self._indirizzo_server()
        dati["versione_completa"] = self._versione_completa()
        ambiente = self.ambiente()
        dati["ambiente"] = {"modalita": ambiente.get("modalita", ""), "dominio_fisso": ambiente.get("dominio", "")}
        dati["installazione"] = self.installazione()
        dati["mancanti"] = self.pronta()
        return dati

    def _logo_presente(self):
        for estensione in TIPI_LOGO.values():
            if os.path.isfile(self._percorso(f"logo.{estensione}")):
                return f"logo.{estensione}"
        return ""

    def logo(self):
        nome = self._logo_presente()
        if not nome:
            return None, None
        with open(self._percorso(nome), "rb") as file:
            contenuto = file.read()
        tipo = next(t for t, e in TIPI_LOGO.items() if nome.endswith(e))
        return contenuto, tipo

    def _leggi_stato(self, nome):
        try:
            with open(os.path.join(self.stato, nome), encoding="utf-8") as file:
                dati = json.load(file)
            return dati if isinstance(dati, dict) else {}
        except (OSError, ValueError):
            return {}

    def ambiente(self):
        # scritto da avvia.sh dopo il controllo: modalità, indirizzo, dominio già scelto dal terminale
        return self._leggi_stato("ambiente.json")

    def _indirizzo_server(self):
        return str(self.ambiente().get("indirizzo") or "")

    def _versione_completa(self):
        ambiente = self.ambiente()
        return ambiente.get("esito") == "completa" and bool(ambiente.get("codice"))

    def installazione(self):
        # finché la richiesta è lì, root non l'ha ancora presa: vale "in coda" anche se resta l'esito di un tentativo prima
        try:
            quando = int(os.stat(self._percorso(RICHIESTA), follow_symlinks=False).st_mtime)
            return {"stato": "in_coda", "richiesta": quando}
        except OSError:
            return self._leggi_stato("installazione.json")

    def _modificabile(self):
        # durante e dopo l'installazione i dati restano fermi: le modifiche passeranno dal Cruscotto
        if self.installazione().get("stato") in ("in_coda", "in_corso", "finita"):
            raise ErroreProcedura("procedura.errore.installazione_avviata")

    # ------------------------------------------------------------ passo: nome e aspetto

    def salva_aspetto(self, richiesta):
        self._modificabile()
        nome = str(richiesta.get("nome", "")).strip()
        saluto = str(richiesta.get("saluto", "")).strip()
        if not 2 <= len(nome) <= 40 or not TESTO_SEMPLICE.match(nome):
            raise ErroreProcedura("procedura.errore.nome")
        if len(saluto) > 160 or not TESTO_SEMPLICE.match(saluto):
            raise ErroreProcedura("procedura.errore.saluto")
        if richiesta.get("logo_rimuovi"):
            self._togli_logo()
        if richiesta.get("logo"):
            self._salva_logo(str(richiesta["logo"]))
        lingua = str(richiesta.get("lingua", "it"))
        if not re.fullmatch(r"[a-z]{2,3}", lingua):
            lingua = "it"
        self._aggiorna("aspetto", {"nome": nome, "saluto": saluto, "lingua": lingua})
        return self.situazione()

    def _togli_logo(self):
        for estensione in TIPI_LOGO.values():
            try:
                os.unlink(self._percorso(f"logo.{estensione}"))
            except FileNotFoundError:
                pass

    def _salva_logo(self, dato):
        # data URL dal browser: tipo ammesso, dimensione contenuta, SVG senza script né riferimenti attivi
        corrispondenza = re.fullmatch(r"data:([a-z/+]+);base64,([A-Za-z0-9+/=\s]+)", dato)
        if not corrispondenza or corrispondenza.group(1) not in TIPI_LOGO:
            raise ErroreProcedura("procedura.errore.logo_tipo")
        try:
            contenuto = base64.b64decode(corrispondenza.group(2), validate=False)
        except ValueError:
            raise ErroreProcedura("procedura.errore.logo_tipo")
        if not contenuto or len(contenuto) > LOGO_MASSIMO:
            raise ErroreProcedura("procedura.errore.logo_dimensione", kb=LOGO_MASSIMO // 1024)
        tipo = corrispondenza.group(1)
        firme = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8", "image/webp": b"RIFF"}
        if tipo in firme and not contenuto.startswith(firme[tipo]):
            raise ErroreProcedura("procedura.errore.logo_tipo")
        if tipo == "image/svg+xml" and (b"<svg" not in contenuto[:2048].lower() or SVG_PERICOLOSO.search(contenuto)):
            raise ErroreProcedura("procedura.errore.logo_svg")
        self._togli_logo()
        provvisorio = self._percorso(f".logo.{os.getpid()}")
        descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descrittore, "wb") as file:
            file.write(contenuto)
        os.replace(provvisorio, self._percorso(f"logo.{TIPI_LOGO[tipo]}"))

    # ------------------------------------------------------------ passo: chiavi

    def _chiama(self, metodo, indirizzo, chiave, corpo=None):
        richiesta = urllib.request.Request(indirizzo, method=metodo, data=json.dumps(corpo).encode() if corpo else None)
        richiesta.add_header("Authorization", f"Bearer {chiave}")
        richiesta.add_header("User-Agent", "Liberanos")
        if corpo:
            richiesta.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(richiesta, timeout=20) as risposta:
                return risposta.status, json.loads(risposta.read(1_000_000) or b"{}")
        except urllib.error.HTTPError as errore:
            return errore.code, {}
        except (urllib.error.URLError, socket.timeout, ValueError, OSError):
            return 0, {}

    def salva_chiavi(self, richiesta):
        # OpenRouter obbligatoria e verificata subito; Tavily facoltativa, verificata con una ricerca minima
        self._modificabile()
        segreti_attuali = self._leggi("segreti.json")
        openrouter = str(richiesta.get("openrouter", "")).strip() or segreti_attuali.get("openrouter", "")
        tavily_inserita = str(richiesta.get("tavily", "")).strip()
        tavily_togli = bool(richiesta.get("tavily_rimuovi"))
        if not re.fullmatch(r"sk-or-[A-Za-z0-9_-]{20,200}", openrouter):
            raise ErroreProcedura("procedura.errore.openrouter_formato")
        codice, risposta = self._chiama("GET", f"{OPENROUTER}/key", openrouter)
        if codice == 0:
            raise ErroreProcedura("procedura.errore.openrouter_rete")
        if codice != 200:
            raise ErroreProcedura("procedura.errore.openrouter_rifiutata", codice=codice)
        dati_chiave = risposta.get("data") or {}
        info = {
            "etichetta": str(dati_chiave.get("label", ""))[:60],
            "gratuita": bool(dati_chiave.get("is_free_tier")),
            "tetto": dati_chiave.get("limit"),
            "rimanente": dati_chiave.get("limit_remaining"),
            "speso": dati_chiave.get("usage"),
            "verificata": int(time.time()),
        }
        segreti = {"openrouter": openrouter}
        tavily_info = (self._leggi("procedura.json").get("chiavi") or {}).get("tavily", {})
        if tavily_togli:
            segreti["tavily"] = ""
            tavily_info = {}
        elif tavily_inserita:
            if not re.fullmatch(r"tvly-[A-Za-z0-9_-]{10,200}", tavily_inserita):
                raise ErroreProcedura("procedura.errore.tavily_formato")
            codice, _ = self._chiama("POST", f"{TAVILY}/search", tavily_inserita,
                                     {"query": "Liberanos", "max_results": 1, "search_depth": "basic"})
            if codice == 0:
                raise ErroreProcedura("procedura.errore.tavily_rete")
            if codice != 200:
                raise ErroreProcedura("procedura.errore.tavily_rifiutata", codice=codice)
            segreti["tavily"] = tavily_inserita
            tavily_info = {"verificata": int(time.time())}
        self._aggiorna("chiavi", {"openrouter": info, "tavily": tavily_info}, segreti)
        return self.situazione()

    # ------------------------------------------------------------ passo: modelli

    def _scarica_catalogo(self):
        richiesta = urllib.request.Request(f"{OPENROUTER}/models", headers={"User-Agent": "Liberanos"})
        try:
            with urllib.request.urlopen(richiesta, timeout=25) as risposta:
                dati = json.loads(risposta.read(20_000_000))
        except (urllib.error.URLError, socket.timeout, ValueError, OSError):
            return None
        return dati.get("data") if isinstance(dati, dict) else None

    def catalogo_modelli(self):
        # modelli che sanno usare strumenti e leggono testo; prezzi in dollari per milione di token
        with self.serratura:
            if self.catalogo is None or time.time() - self.catalogo_quando > DURATA_CATALOGO:
                grezzo = self._scarica_catalogo()
                if grezzo is None:
                    if self.catalogo is None:
                        raise ErroreProcedura("procedura.errore.catalogo_rete")
                else:
                    self.catalogo = [m for m in (self._normalizza(v) for v in grezzo) if m]
                    self.catalogo_quando = time.time()
            elenco = list(self.catalogo)
        return {"curati": self._curati(elenco), "tutti": sorted(elenco, key=lambda m: m["nome"].lower())}

    @staticmethod
    def _prezzo(valore):
        try:
            return round(float(valore) * 1_000_000, 4)
        except (TypeError, ValueError):
            return None

    def _normalizza(self, voce):
        if not isinstance(voce, dict) or not isinstance(voce.get("id"), str):
            return None
        parametri = voce.get("supported_parameters") or []
        architettura = voce.get("architecture") or {}
        ingressi = architettura.get("input_modalities") or []
        if "tools" not in parametri or (ingressi and "text" not in ingressi):
            return None
        prezzi = voce.get("pricing") or {}
        return {
            "id": voce["id"][:120],
            "nome": str(voce.get("name") or voce["id"])[:120],
            "contesto": int(voce.get("context_length") or 0),
            "immagini": "image" in ingressi,
            "ingresso": self._prezzo(prezzi.get("prompt")),
            "uscita": self._prezzo(prezzi.get("completion")),
            "gratuito": voce["id"].endswith(":free"),
            "creato": int(voce.get("created") or 0),
        }

    @staticmethod
    def _curati(elenco):
        # per ogni famiglia nota, i due modelli più recenti e a pagamento: niente nomi fissi che invecchiano
        scelti = []
        for prefisso, famiglia in FAMIGLIE:
            candidati = [m for m in elenco if m["id"].startswith(prefisso) and not m["gratuito"]
                         and m["ingresso"] is not None and m["uscita"] is not None]
            candidati.sort(key=lambda m: m["creato"], reverse=True)
            for modello in candidati[:2]:
                scelti.append(dict(modello, famiglia=famiglia))
        return scelti

    def salva_modelli(self, richiesta):
        self._modificabile()
        scelti = richiesta.get("modelli")
        if not isinstance(scelti, list) or not 1 <= len(scelti) <= MASSIMO_MODELLI:
            raise ErroreProcedura("procedura.errore.modelli_numero", massimo=MASSIMO_MODELLI)
        catalogo = {m["id"]: m for m in self.catalogo_modelli()["tutti"]}
        risultato, predefiniti, visti = [], 0, set()
        for voce in scelti:
            if not isinstance(voce, dict):
                raise ErroreProcedura("procedura.errore.modelli_numero", massimo=MASSIMO_MODELLI)
            identificativo = str(voce.get("id", ""))
            if identificativo not in catalogo or identificativo in visti:
                raise ErroreProcedura("procedura.errore.modello_sconosciuto", id=identificativo[:60])
            visti.add(identificativo)
            etichetta = str(voce.get("etichetta", "")).strip()[:40] or catalogo[identificativo]["nome"][:40]
            if not TESTO_SEMPLICE.match(etichetta):
                raise ErroreProcedura("procedura.errore.etichetta")
            predefinito = bool(voce.get("predefinito"))
            predefiniti += predefinito
            modello = catalogo[identificativo]
            risultato.append({"id": identificativo, "etichetta": etichetta, "predefinito": predefinito,
                              "ingresso": modello["ingresso"], "uscita": modello["uscita"],
                              "contesto": modello["contesto"], "immagini": modello["immagini"]})
        if predefiniti != 1:
            raise ErroreProcedura("procedura.errore.predefinito")
        self._aggiorna("modelli", {"elenco": risultato})
        return self.situazione()

    # ------------------------------------------------------------ passo: amministratore

    def salva_amministratore(self, richiesta):
        self._modificabile()
        email = str(richiesta.get("email", "")).strip().lower()
        nome = str(richiesta.get("nome", "")).strip()
        utente = str(richiesta.get("utente", "")).strip().lower()
        password = str(richiesta.get("password", ""))
        if not re.fullmatch(r"[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,180}\.[a-z]{2,24}", email):
            raise ErroreProcedura("procedura.errore.email")
        if not 1 <= len(nome) <= 60 or not TESTO_SEMPLICE.match(nome):
            raise ErroreProcedura("procedura.errore.nome_admin")
        if not re.fullmatch(r"[a-z0-9._-]{3,30}", utente):
            raise ErroreProcedura("procedura.errore.utente")
        gia_impostata = bool(self._leggi("segreti.json").get("password"))
        segreti = None
        if password or not gia_impostata:
            if len(password) < 12 or len(password) > 128:
                raise ErroreProcedura("procedura.errore.password_corta")
            if not (re.search(r"[A-Za-z]", password) and re.search(r"[0-9]", password)):
                raise ErroreProcedura("procedura.errore.password_debole")
            if password.lower() in (email, utente) or utente in password.lower():
                raise ErroreProcedura("procedura.errore.password_uguale")
            segreti = {"password": password}
        self._aggiorna("amministratore", {"email": email, "nome": nome, "utente": utente}, segreti)
        return self.situazione()

    # ------------------------------------------------------------ passo: dominio

    def salva_dominio(self, richiesta):
        self._modificabile()
        dominio = str(richiesta.get("dominio", "")).strip().lower().rstrip(".")
        fisso = str(self.ambiente().get("dominio") or "")
        if fisso:
            # server già in uso: il sottodominio è quello confermato dal terminale, non si cambia qui
            self._aggiorna("dominio", {"nome": fisso})
            return self.situazione()
        if dominio:
            if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", dominio):
                raise ErroreProcedura("procedura.errore.dominio_formato")
            indirizzo = self._indirizzo_server()
            try:
                trovati = sorted({r[4][0] for r in socket.getaddrinfo(dominio, None, socket.AF_INET)})
            except OSError:
                raise ErroreProcedura("procedura.errore.dominio_non_risolve", dominio=dominio, indirizzo=indirizzo)
            if indirizzo and indirizzo not in trovati:
                raise ErroreProcedura("procedura.errore.dominio_non_punta", dominio=dominio,
                                      trovati=", ".join(trovati), indirizzo=indirizzo)
        self._aggiorna("dominio", {"nome": dominio})
        return self.situazione()

    # ------------------------------------------------------------ riepilogo

    def pronta(self):
        dati = self._leggi("procedura.json")
        segreti = self._leggi("segreti.json")
        mancanti = [p for p in PASSI if p not in dati.get("passi_fatti", [])]
        if not segreti.get("openrouter"):
            mancanti.append("chiavi")
        if not segreti.get("password"):
            mancanti.append("amministratore")
        return sorted(set(mancanti), key=PASSI.index)

    def avvia_installazione(self):
        # la pagina chiede, root esegue: qui si lascia soltanto il segnale nella cartella osservata da systemd
        mancanti = self.pronta()
        if mancanti:
            raise ErroreProcedura("procedura.errore.mancano_passi", passi=", ".join(mancanti))
        stato = self.installazione().get("stato")
        if stato in ("in_coda", "in_corso", "finita"):
            raise ErroreProcedura("procedura.errore.installazione_avviata")
        self._scrivi(RICHIESTA, {"quando": int(time.time())})
        return self.situazione()


# ---------------------------------------------------------------- verifica lato root

def controlla_copia(cartella):
    """Rilegge i dati copiati da root e rifà i controlli di forma: quello che arriva dal servizio non si dà per buono."""
    errori = []

    def leggi(nome):
        try:
            with open(os.path.join(cartella, nome), encoding="utf-8") as file:
                dati = json.load(file)
            return dati if isinstance(dati, dict) else {}
        except (OSError, ValueError):
            errori.append(f"{nome} illeggibile")
            return {}

    dati, segreti = leggi("procedura.json"), leggi("segreti.json")
    aspetto = dati.get("aspetto") or {}
    if not (isinstance(aspetto.get("nome"), str) and 2 <= len(aspetto["nome"]) <= 40 and TESTO_SEMPLICE.match(aspetto["nome"])):
        errori.append("nome della chat")
    if not (isinstance(aspetto.get("saluto", ""), str) and len(aspetto.get("saluto", "")) <= 160 and TESTO_SEMPLICE.match(aspetto.get("saluto", ""))):
        errori.append("saluto")
    if not re.fullmatch(r"sk-or-[A-Za-z0-9_-]{20,200}", str(segreti.get("openrouter", ""))):
        errori.append("chiave OpenRouter")
    if segreti.get("tavily") and not re.fullmatch(r"tvly-[A-Za-z0-9_-]{10,200}", str(segreti["tavily"])):
        errori.append("chiave Tavily")
    modelli = (dati.get("modelli") or {}).get("elenco")
    if not isinstance(modelli, list) or not 1 <= len(modelli) <= MASSIMO_MODELLI:
        errori.append("modelli")
    else:
        if sum(1 for m in modelli if isinstance(m, dict) and m.get("predefinito") is True) != 1:
            errori.append("modello predefinito")
        for modello in modelli:
            if not isinstance(modello, dict) or not re.fullmatch(r"[A-Za-z0-9._:/@~-]{3,120}", str(modello.get("id", ""))) \
                    or not isinstance(modello.get("etichetta"), str) or not 1 <= len(modello["etichetta"]) <= 40 \
                    or not TESTO_SEMPLICE.match(modello["etichetta"]):
                errori.append("modello non valido")
                break
            for campo in ("ingresso", "uscita"):
                if modello.get(campo) is not None and not isinstance(modello[campo], (int, float)):
                    errori.append("prezzo non valido")
            if not isinstance(modello.get("contesto", 0), int):
                errori.append("contesto non valido")
    admin = dati.get("amministratore") or {}
    if not re.fullmatch(r"[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,180}\.[a-z]{2,24}", str(admin.get("email", ""))):
        errori.append("email amministratore")
    if not (isinstance(admin.get("nome"), str) and 1 <= len(admin["nome"]) <= 60 and TESTO_SEMPLICE.match(admin["nome"])):
        errori.append("nome amministratore")
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", str(admin.get("utente", ""))):
        errori.append("utente amministratore")
    password = segreti.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 128 or "\n" in password or "\r" in password:
        errori.append("password amministratore")
    dominio = str((dati.get("dominio") or {}).get("nome", ""))
    if dominio and not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", dominio):
        errori.append("dominio")
    for estensione in TIPI_LOGO.values():
        percorso = os.path.join(cartella, f"logo.{estensione}")
        if os.path.isfile(percorso):
            with open(percorso, "rb") as file:
                contenuto = file.read(LOGO_MASSIMO + 1)
            if len(contenuto) > LOGO_MASSIMO or (estensione == "svg" and SVG_PERICOLOSO.search(contenuto)):
                errori.append("logo")
    return errori


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "controlla":
        problemi = controlla_copia(sys.argv[2])
        for problema in problemi:
            print(problema)
        sys.exit(1 if problemi else 0)
    sys.exit(2)
