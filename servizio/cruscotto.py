# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Lato pagina del Cruscotto: legge lo stato scritto da root e mette in coda le richieste. Non esegue nulla da sé."""

import json
import os
import re
import secrets
import threading
import time

AZIONI = {
    "aspetto": 800_000, "stile": 16_384, "modelli": 65_536, "chiavi": 4_096, "potenziamenti": 65_536,
    "guardrail": 1_000_000, "account_nuovo": 4_096, "account_password": 4_096, "account_elimina": 1_024, "account_admin": 1_024,
    "copia": 256, "copia_elimina": 1_024, "aggiorna_controlla": 256, "aggiorna": 256, "diagnosi": 256,
    "disinstalla": 1_024, "stato": 256,
}
MASSIMO_IN_CODA = 20
NOME_COPIA = re.compile(r"^liberanos-copia-[0-9]{8}-[0-9]{6}(-auto)?\.tar\.gz$")
ID_AZIONE = re.compile(r"^[0-9]{10,13}-[a-f0-9]{8}$")


class Cruscotto:
    def __init__(self, cartella_dati, cartella_stato):
        self.dati = cartella_dati
        self.stato = cartella_stato
        self.copie = os.path.join(os.path.dirname(os.path.abspath(cartella_stato)), "salvataggi")
        self.richieste = os.path.join(cartella_dati, "richieste")
        self.serratura = threading.Lock()
        os.makedirs(self.richieste, mode=0o700, exist_ok=True)

    def _leggi(self, percorso):
        try:
            with open(percorso, encoding="utf-8") as file:
                dati = json.load(file)
            return dati if isinstance(dati, dict) else {}
        except (OSError, ValueError):
            return {}

    def _registro(self):
        return self._leggi(os.path.join(self.dati, "azioni.json"))

    def situazione(self):
        # lo stato che root aggiorna ogni dieci minuti e dopo ogni richiesta, più le ultime richieste con il loro esito
        registro = self._registro()
        ultime = sorted(registro.items(), key=lambda voce: voce[1].get("quando", 0), reverse=True)[:12]
        azioni = []
        for identificativo, voce in ultime:
            esito = self.azione(identificativo)
            in_coda = os.path.exists(os.path.join(self.richieste, f"{identificativo}.json"))
            azioni.append({"id": identificativo, "azione": voce.get("azione"), "quando": voce.get("quando"),
                           "stato": "in_coda" if in_coda else esito.get("stato", "in_coda")})
        return {"stato": self._leggi(os.path.join(self.stato, "cruscotto.json")), "azioni": azioni}

    def azione(self, identificativo):
        if not ID_AZIONE.match(identificativo or ""):
            return {}
        return self._leggi(os.path.join(self.stato, "azioni", f"{identificativo}.json"))

    def metti_in_coda(self, azione, dati):
        # la richiesta resta un file 0600 nella cartella del servizio finché root non la prende e la cancella
        if azione not in AZIONI or not isinstance(dati, dict):
            return None, "cruscotto.errore.richiesta"
        with self.serratura:
            in_coda = [n for n in os.listdir(self.richieste) if n.endswith(".json")]
            if len(in_coda) >= MASSIMO_IN_CODA:
                return None, "cruscotto.errore.troppe"
            identificativo = f"{int(time.time() * 1000)}-{secrets.token_hex(4)}"
            percorso = os.path.join(self.richieste, f"{identificativo}.json")
            provvisorio = os.path.join(self.richieste, f".{identificativo}.tmp")
            descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descrittore, "w", encoding="utf-8") as file:
                json.dump({"azione": azione, "dati": dati}, file, ensure_ascii=False)
            os.replace(provvisorio, percorso)
            registro = self._registro()
            registro[identificativo] = {"azione": azione, "quando": int(time.time())}
            # il registro tiene le ultime 50: serve alla pagina, non è un archivio
            registro = dict(sorted(registro.items(), key=lambda voce: voce[1]["quando"])[-50:])
            provvisorio = os.path.join(self.dati, ".azioni.tmp")
            descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descrittore, "w", encoding="utf-8") as file:
                json.dump(registro, file)
            os.replace(provvisorio, os.path.join(self.dati, "azioni.json"))
        return identificativo, None

    def file_copia(self, nome):
        if not NOME_COPIA.match(nome or ""):
            return None
        percorso = os.path.join(self.copie, nome)
        return percorso if os.path.isfile(percorso) and not os.path.islink(percorso) else None

    def file_diagnosi(self):
        percorso = os.path.join(self.stato, "diagnosi.txt")
        return percorso if os.path.isfile(percorso) and not os.path.islink(percorso) else None
