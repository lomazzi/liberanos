# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Guardrail, sezione Anonimizzazione: un motore a regole, come un firewall ma sui testi.

Le regole sono in ordine: per ogni tratto di testo decide la prima che lo prende. Ogni regola dice cosa cerca
(un riconoscitore di serie, un elenco di parole, una maschera, un'espressione regolare), con quali controlli e in
quale contesto, in quali parti della richiesta, e cosa fare: oscurare con un segnaposto, lasciar passare, fermare
il messaggio o solo contare. I segnaposto tornano ai valori veri nelle risposte. Tutto in locale, senza librerie esterne.

Lo usano il servizio Guardrail (tra la chat e i fornitori), l'anteprima prima dell'invio e la prova della dashboard.
Da riga di comando (sempre in un processo a parte, con un tempo massimo deciso da chi chiama):
  python3 anonimizzazione.py --anteprima   (JSON da stdin: impostazioni, testo, dove, traccia)
  python3 anonimizzazione.py --resistenza  (JSON da stdin: una regola; la mette alla prova su testi costruiti apposta)
  python3 anonimizzazione.py --esempi      (JSON da stdin: impostazioni; controlla gli esempi di ogni regola)
"""

import bisect
import hashlib
import hmac
import json
import os
import re
import sys
import time

VERSIONE_IMPOSTAZIONI = 2
AZIONI_REGOLA = ("oscura", "lascia", "ferma", "conta")
TIPI_RICERCA = ("rilevatore", "elenco", "maschera", "regex")
CONTROLLI = ("nessuno", "mod97", "luhn", "codice_fiscale", "partita_iva", "gs1")
DOVE = ("utente", "assistente", "sistema", "strumenti", "argomenti", "indici")
APPROVAZIONI = ("sempre", "dati", "mai")
NON_LEGGIBILI = ("consenti", "blocca")
DISATTIVABILE = ("nessuno", "amministratori", "account", "tutti")
PROFILI = ("generale", "logistica", "studio", "prudente")
DURATA_LASCIAPASSARE = 900

# riconoscitori di serie: nome -> etichetta del segnaposto di serie
RILEVATORI = {
    "iban": "IBAN", "carta": "CARTA", "codice_fiscale": "CODICE_FISCALE", "partita_iva": "PARTITA_IVA",
    "email": "EMAIL", "telefono": "TELEFONO", "password": "PASSWORD", "segreti": "SEGRETO",
    "chiave_privata": "CHIAVE_PRIVATA", "gs1": "GS1",
}
STRUMENTI_NOTI = ("execute_code", "bash_tool", "read_file", "file_search", "ask_user_question",
                  "web_search", "image_gen_oai", "gemini_image_gen", "flux", "wolfram")
STRUMENTI_LOCALI = ("execute_code", "bash_tool", "read_file", "file_search", "ask_user_question")
MASSIMO_REGOLE = 300
MASSIMO_ELENCO = 1000
MASSIMO_PAROLE = 300
MASSIMO_ESEMPI = 20
LUNGHEZZA_MODELLO = 300
FINESTRA_CONTESTO = 40
# un valore riconosciuto si cerca anche altrove nella conversazione solo se è almeno così lungo, e al massimo per tante varianti
MINIMO_NOTO = 6
MASSIMO_NOTI = 5000
# secondi che una regola scritta a mano può impiegare sui testi costruiti per metterla alla prova
LIMITE_RESISTENZA = 0.8
# oltre questo numero di dati in un solo testo non si oscura a metà: la richiesta si ferma
MASSIMO_RISCONTRI = 50000

SEGNAPOSTO = re.compile(r"\[[A-Z][A-Z0-9_]{0,23}_[1-9][0-9]{0,5}\]")
# un pezzo di testo che potrebbe essere l'inizio di un segnaposto spezzato tra due frammenti del flusso
INIZIO_SEGNAPOSTO = re.compile(r"\[[A-Z][A-Z0-9_]{0,23}(?:_[0-9]{0,6})?|\[")
LUNGHEZZA_SEGNAPOSTO = 34
ETICHETTA = re.compile(r"^[A-Z][A-Z0-9_]{0,19}$")
IDENTIFICATIVO = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
RIMANDO = re.compile(r"(?<!\\)\\[1-9]")
GS1 = re.compile(r"(?<![0-9])(?:[0-9]{8}|[0-9]{12,14}|[0-9]{18})(?![0-9])")

PAROLE_ANNUNCIO = {
    "carta": ("carta", "carta di credito", "carta di debito", "numero carta", "numero della carta", "card", "credit card",
              "card number", "visa", "mastercard", "master card", "amex", "american express", "maestro", "diners", "pan",
              "bancomat", "prepagata", "postepay", "kreditkarte", "karte", "kartennummer", "carte", "carte bancaire", "cb"),
    "telefono": ("tel", "telefono", "cell", "cellulare", "mobile", "phone", "fax", "whatsapp", "numero di telefono",
                 "recapito", "chiamami al", "chiamare il", "tél", "téléphone", "portable", "telefon", "handy", "rufnummer"),
    "iban": ("iban", "conto", "c/c", "conto corrente", "bonifico", "coordinate bancarie", "account", "bank account",
             "konto", "bankverbindung", "compte", "rib"),
    "codice_fiscale": ("cf", "c.f", "codice fiscale", "cod. fisc", "cod fisc", "tax code", "fiscal code", "steuernummer",
                       "code fiscal"),
    "email": ("email", "e-mail", "mail", "posta", "pec", "indirizzo email", "courriel"),
}
# parole che annunciano un codice e non un dato personale (articoli, documenti, riferimenti), in quattro lingue
PAROLE_CODICE = (
    "art", "artt", "articolo", "articoli", "cod", "codice", "codice articolo", "cod art", "sku", "ean", "gtin", "upc", "sscc",
    "ddt", "d.d.t", "bolla", "documento di trasporto", "doc", "documento", "fattura", "fatt", "ft", "nota di credito", "nc",
    "offerta", "off", "preventivo", "prev", "ordine", "ord", "odv", "oda", "odl", "rif", "riferimento", "protocollo", "prot",
    "pratica", "commessa", "lotto", "lot", "matricola", "seriale", "serial", "s/n", "sn", "barcode", "codice a barre",
    "cro", "trn", "cup", "cig", "iuv", "codice avviso", "ticket", "item", "part", "part number", "p/n", "pn", "ref",
    "reference", "invoice", "order", "quote", "quotation", "delivery note", "batch", "article", "artikel", "artikelnummer",
    "lieferschein", "rechnung", "angebot", "bestellung", "auftrag", "bon de livraison", "facture", "devis", "commande",
    "référence", "réf", "code", "item code", "product code", "codice prodotto", "serial number", "seriennummer", "charge",
    "artikelnr", "matricule", "bl", "numéro de série", "codice cliente", "cod cliente", "codice fornitore", "cod fornitore",
    "contratto", "polizza", "pod", "pdr", "targa", "telaio", "imei", "iccid", "customer id", "kundennr",
)

LUNGHEZZE_IBAN = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29, "BY": 28,
    "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18,
    "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28, "IE": 22,
    "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20,
    "LU": 20, "LV": 21, "LY": 25, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18,
    "NO": 15, "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "SA": 24, "SC": 31, "SE": 24,
    "SI": 19, "SK": 24, "SM": 27, "ST": 25, "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24,
    "XK": 20,
}

INIZIO_IBAN = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2}) ?([0-9]{2})")
IBAN_SENZA_PAESE = re.compile(r"(?<![A-Za-z0-9])[0-9]{2} ?[A-Za-z] ?(?:[0-9] ?){10}(?:[A-Za-z0-9] ?){11}[A-Za-z0-9](?![A-Za-z0-9])")
CARTA = re.compile(r"(?<![0-9])(?:[0-9][ -]?){11,18}[0-9](?![0-9])")
CODICE_FISCALE = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z]{6}[0-9LMNPQRSTUVlmnpqrstuv]{2}[ABCDEHLMPRSTabcdehlmprst]"
    r"[0-9LMNPQRSTUVlmnpqrstuv]{2}[A-Za-z][0-9LMNPQRSTUVlmnpqrstuv]{3}[A-Za-z](?![A-Za-z0-9])")
# la partita IVA conta solo se annunciata ("P.IVA", "partita IVA", "VAT", "IT" davanti): 11 cifre da sole sono troppo spesso un codice
PAROLE_PIVA = (r"(?:p\.?\s?iva|piva|partita\s+iva|n\.?\s?iva|iva|vat(?:\s*(?:no|nr|number|id|code|reg(?:istration)?))?|"
               r"ust-?id(?:nr)?|ust\.?-?idnr|mwst(?:-?nr)?|tva(?:\s+intracommunautaire)?|c\.?\s?f\.?(?:\s*e\s*p\.?\s?iva)?|"
               r"codice\s+fiscale)")
NUMERO_PIVA = re.compile(r"(?<![A-Za-z0-9])(IT\s?)?([0-9]{11})(?![A-Za-z0-9])")
# "P.IVA: …", "partita IVA n. …", "la mia piva è …", "IVA …"
PIVA_PRIMA = re.compile(r"(?i)(?<![A-Za-z0-9])" + PAROLE_PIVA + r"\.?(?:\s+(?:[\w']{1,12}\s+){0,3}?(?:è|e'|is|ist|est|=)\s*"
                        r"|\s*[:.]?\s*(?:(?:n|nr|no|num|numero)\.?\s*|n°\s*|°\s*)?)$")
# "… è la mia partita IVA", "… (P.IVA)", "…, VAT number"
PIVA_DOPO = re.compile(r"(?i)^\s*[(\[]?\s*[,;:-]?\s*(?:(?:è|e'|is|ist|est|=)\s+)?(?:(?:la|il|mia|mio|my|our|nostra|sua|del|della|"
                       r"di|of|the|our|unsere|meine|notre|ma)\s+){0,3}" + PAROLE_PIVA + r"(?![A-Za-z0-9])")
EMAIL = re.compile(r"(?<![\w.+%-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}(?![\w-])")
# (modello, cifre minime, cifre massime): con "+" il numero internazionale; con "00" serve un separatore dopo il prefisso,
# altrimenti un EAN che comincia con 00 sembrerebbe un telefono; fissi e cellulari italiani hanno 9 o 10 cifre
TELEFONI = (
    (re.compile(r"(?<![\w+])\+[1-9][0-9]{0,2}[ .-]?(?:\(?[0-9]{1,4}\)?[ .-]?){1,4}[0-9]{2,5}(?![\w])"), 8, 15),
    (re.compile(r"(?<![\w+])00[1-9][0-9]{0,2}[ .-](?:\(?[0-9]{1,4}\)?[ .-]?){1,4}[0-9]{2,5}(?![\w])"), 10, 15),
    (re.compile(r"(?<![\w+])3[0-9]{2}[ .-]?[0-9]{3}[ .-]?[0-9]{3,4}(?![\w])"), 9, 10),
    (re.compile(r"(?<![\w+])0[1-9][0-9]{0,2}[ ./-]?[0-9]{4,8}(?![\w])"), 9, 10),
)
CHIAVE_PRIVATA = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----(?:[\s\S]{0,40000}?-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----|[A-Za-z0-9+/=\s:,-]*)")
SEGRETI = (
    re.compile(r"(?<![A-Za-z0-9])sk-or-v1-[a-f0-9]{32,80}"),
    re.compile(r"(?<![A-Za-z0-9])sk-ant-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])sk-(?:proj-|svcacct-|admin-)?(?=[A-Za-z0-9_-]*[0-9])(?=[A-Za-z0-9_-]*[a-z])[A-Za-z0-9_-]{32,}"),
    re.compile(r"(?<![A-Za-z0-9])(?:sk|rk|pk|whsec)_(?:live|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])xox[abprse]-[A-Za-z0-9-]{10,}"),
    re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"(?<![A-Za-z0-9])tvly-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{30,}"),
    re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}"),
)
# il gettone dopo "Bearer": solo il gettone diventa segreto, la parola resta
PORTATORE = re.compile(r"(?i)(?<![A-Za-z0-9])bearer\s+([A-Za-z0-9._~+/=-]{20,})")
# la password dentro un indirizzo di collegamento: postgres://utente:PASSWORD@server
PAROLA_IN_INDIRIZZO = re.compile(r"(?i)\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@]{1,100}:([^\s@/]{1,200})@")

ETICHETTA_PASSWORD = (r"(?:password|passwd|passw|pwd|passcode|parola\s+d['’]ordine|parola\s+chiave|chiave\s+d['’]accesso|"
                      r"passwort|kennwort|mot\s+de\s+passe|secret|segreto|api[\s_-]?key|chiave\s+api|token)")
VALORE = r"(?:\"([^\"\n]{1,200})\"|'([^'\n]{1,200})'|«([^»\n]{1,200})»|(\S{1,200}))"
PASSWORD_CON_SEGNO = re.compile(r"(?i)(?<![\w])" + ETICHETTA_PASSWORD + r"\s*(?:\([^)\n]{0,30}\))?\s*[:=]\s*" + VALORE)
# "pass:" da solo può essere un esito ("Pass: OK"): vale solo se il valore ha l'aria di una password
PASS_CON_SEGNO = re.compile(r"(?i)(?<![\w])pass\s*[:=]\s*" + VALORE)
PASSWORD_CON_VERBO = re.compile(r"(?i)(?<![\w])" + ETICHETTA_PASSWORD + r"(?:\s+[\w'’]{1,20}){0,3}?\s+"
                                r"(?:è|e'|e’|is|ist|est|lautet|sarà|era)\s*:?\s*" + VALORE)
PIN = re.compile(r"(?i)(?<![\w])(?:codice\s+)?pin\s*(?:è|e'|is|ist|est|[:=])\s*([0-9]{4,8})(?![0-9])")


# ---------------------------------------------------------------- controlli

def iban_valido(compatto):
    if LUNGHEZZE_IBAN.get(compatto[:2]) != len(compatto) or not compatto[2:4].isdigit():
        return False
    riordinato = compatto[4:] + compatto[:4]
    try:
        numero = "".join(str(int(c, 36)) for c in riordinato)
    except ValueError:
        return False
    return int(numero) % 97 == 1


def luhn_valido(cifre):
    somma = 0
    for posizione, cifra in enumerate(reversed(cifre)):
        valore = int(cifra)
        if posizione % 2 == 1:
            valore *= 2
            if valore > 9:
                valore -= 9
        somma += valore
    return somma % 10 == 0


def circuito_carta(cifre):
    # solo prefissi e lunghezze delle carte emesse oggi (15 Amex, 16 e 19 le altre): 12, 13, 14, 17 e 18 cifre sono
    # le lunghezze di EAN, GTIN e SSCC, che passano Luhn una volta su dieci e non devono mai sembrare carte
    lunghezza = len(cifre)
    due, tre, quattro, sei = int(cifre[:2]), int(cifre[:3]), int(cifre[:4]), int(cifre[:6])
    if lunghezza == 15:
        return due in (34, 37)
    if lunghezza not in (16, 19):
        return False
    if cifre[0] == "4":
        return True
    if lunghezza == 16 and (51 <= due <= 55 or 2221 <= quattro <= 2720):
        return True
    if quattro == 6011 or due == 65 or 644 <= tre <= 649 or 622126 <= sei <= 622925 or due == 62:
        return True
    if due in (36, 38) or 3528 <= quattro <= 3589:
        return True
    return due == 50 or 56 <= due <= 69


DISPARI_CF = {c: v for c, v in zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                                   [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8,
                                    12, 14, 16, 10, 22, 25, 24, 23])}


def codice_fiscale_valido(codice):
    codice = codice.upper()
    somma = 0
    for posizione, carattere in enumerate(codice[:15]):
        if posizione % 2 == 0:
            somma += DISPARI_CF[carattere]
        else:
            somma += int(carattere) if carattere.isdigit() else ord(carattere) - 65
    return chr(65 + somma % 26) == codice[15]


def partita_iva_valida(cifre):
    # cifra di controllo e codice dell'ufficio (cifre 8-10): due filtri che scartano quasi tutti i numeri a caso
    if cifre == "00000000000":
        return False
    ufficio = int(cifre[7:10])
    if not (1 <= ufficio <= 100 or ufficio in (120, 121, 888, 999)):
        return False
    somma = 0
    for posizione, cifra in enumerate(cifre[:10]):
        valore = int(cifra)
        if posizione % 2 == 1:
            valore *= 2
            if valore > 9:
                valore -= 9
        somma += valore
    return (10 - somma % 10) % 10 == int(cifre[10])


def password_plausibile(valore):
    # dopo "è" o "is" il valore deve avere l'aria di una password, non di una parola qualunque
    if len(valore) < 4:
        return False
    ha_cifra = any(c.isdigit() for c in valore)
    ha_segno = any(not c.isalnum() for c in valore)
    ha_misto = any(c.isupper() for c in valore[1:]) and any(c.islower() for c in valore)
    return ha_cifra or ha_segno or ha_misto


def togli_punteggiatura(valore, fine):
    # il punto o la virgola che chiude la frase non fanno parte della password
    if len(valore) > 4 and valore[-1] in ".,;:)»":
        return valore[:-1], fine - 1
    return valore, fine


# quantificatore applicato a un gruppo che ne contiene un altro: (a+)+ e simili rallentano senza fine su testi lunghi
QUANTIFICATORI_ANNIDATI = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)\s*[+*{]")


def maschera_in_regola(maschera):
    # i codici liberi si scrivono come maschere: # una cifra, @ una lettera, ? lettera o cifra, * una sequenza di lettere e cifre
    parti = []
    for carattere in maschera:
        if carattere == "#":
            parti.append("[0-9]")
        elif carattere == "@":
            parti.append("[A-Za-z]")
        elif carattere == "?":
            parti.append("[A-Za-z0-9]")
        elif carattere == "*":
            parti.append("[A-Za-z0-9]+")
        elif carattere == " ":
            parti.append(r"\s+")
        else:
            parti.append(re.escape(carattere))
    return "".join(parti)


def compatto(testo):
    return re.sub(r"[\s-]", "", testo).upper()




def gs1_valido(cifre):
    # cifra di controllo dei codici GS1 (EAN-8, UPC-A, EAN-13, GTIN-14, SSCC-18): pesi 3 e 1 da destra
    if not cifre.isdigit() or len(cifre) not in (8, 12, 13, 14, 18):
        return False
    somma = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(cifre[:-1])))
    return (10 - somma % 10) % 10 == int(cifre[-1])


def controllo_valido(controllo, valore):
    if controllo == "nessuno":
        return True
    pulito = compatto(valore)
    if controllo == "mod97":
        return len(pulito) >= 15 and pulito[:2].isalpha() and iban_valido(pulito)
    cifre = re.sub(r"[^0-9]", "", valore)
    if controllo == "luhn":
        return 12 <= len(cifre) <= 19 and cifre == re.sub(r"[ -]", "", valore) and luhn_valido(cifre)
    if controllo == "codice_fiscale":
        return len(pulito) == 16 and codice_fiscale_valido(pulito)
    if controllo == "partita_iva":
        return len(cifre) == 11 and partita_iva_valida(cifre)
    if controllo == "gs1":
        return gs1_valido(cifre) and len(cifre) == len(pulito)
    return False


# ---------------------------------------------------------------- riconoscitori di serie

TOKEN_CODICE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9](?:[A-Za-z0-9]|[./-](?=[A-Za-z0-9])){1,59}(?![A-Za-z0-9])")


def rileva(nome, testo):
    """I tratti (inizio, fine) che un riconoscitore di serie trova nel testo, con i suoi controlli interni."""
    if nome == "chiave_privata":
        for m in CHIAVE_PRIVATA.finditer(testo):
            yield m.start(), m.end()
    elif nome == "segreti":
        for modello in SEGRETI:
            for m in modello.finditer(testo):
                yield m.start(), m.end()
        for m in PORTATORE.finditer(testo):
            yield m.start(1), m.end(1)
    elif nome == "password":
        for m in PAROLA_IN_INDIRIZZO.finditer(testo):
            yield m.start(1), m.end(1)
        for modello, controlla in ((PASSWORD_CON_SEGNO, False), (PASS_CON_SEGNO, True), (PASSWORD_CON_VERBO, True)):
            for m in modello.finditer(testo):
                gruppo = next(g for g in range(1, 5) if m.group(g) is not None)
                valore, inizio, fine = m.group(gruppo), m.start(gruppo), m.end(gruppo)
                if gruppo == 4:
                    valore, fine = togli_punteggiatura(valore, fine)
                if SEGNAPOSTO.fullmatch(valore) or (controlla and not password_plausibile(valore)):
                    continue
                yield inizio, fine
        for m in PIN.finditer(testo):
            yield m.start(1), m.end(1)
    elif nome == "iban":
        yield from tratti_iban(testo)
    elif nome == "carta":
        for m in CARTA.finditer(testo):
            cifre = re.sub(r"[ -]", "", m.group())
            if 12 <= len(cifre) <= 19 and luhn_valido(cifre) and circuito_carta(cifre):
                yield m.start(), m.end()
    elif nome == "codice_fiscale":
        for m in CODICE_FISCALE.finditer(testo):
            if codice_fiscale_valido(m.group()):
                yield m.start(), m.end()
    elif nome == "partita_iva":
        for m in NUMERO_PIVA.finditer(testo):
            if not partita_iva_valida(m.group(2)):
                continue
            # 11 cifre da sole sono troppo spesso un codice: serve una parola che la annunci, prima o dopo, oppure IT davanti
            prima = re.sub(r"[_\"'`\t]", " ", testo[max(0, m.start() - 60):m.start()])
            if m.group(1) or PIVA_PRIMA.search(prima) or PIVA_DOPO.match(testo[m.end():m.end() + 60]):
                # si copre il numero: la parola che lo annuncia resta, all'AI serve sapere che lì c'era una partita IVA
                yield m.start(2), m.end(2)
    elif nome == "email":
        for m in EMAIL.finditer(testo):
            yield m.start(), m.end()
    elif nome == "telefono":
        for modello, minime, massime in TELEFONI:
            for m in modello.finditer(testo):
                cifre = re.sub(r"[^0-9]", "", m.group())
                if minime <= len(cifre) <= massime:
                    yield m.start(), m.end()
    elif nome == "gs1":
        for m in GS1.finditer(testo):
            if gs1_valido(m.group()):
                yield m.start(), m.end()
    elif nome == "codice":
        for m in TOKEN_CODICE.finditer(testo):
            if any(c.isdigit() for c in m.group()):
                yield m.start(), m.end()


def tratti_iban(testo):
    # si cammina dal codice del paese contando i caratteri attesi, spazi singoli ammessi tra un gruppo e l'altro
    for m in INIZIO_IBAN.finditer(testo):
        paese = m.group(1).upper()
        attesi = LUNGHEZZE_IBAN.get(paese)
        if attesi is None:
            continue
        raccolti = [paese, m.group(2)]
        contati = 4
        posizione = m.end()
        ultimo = posizione
        while contati < attesi and posizione < len(testo):
            carattere = testo[posizione]
            if carattere.isascii() and carattere.isalnum():
                raccolti.append(carattere.upper())
                contati += 1
                posizione += 1
                ultimo = posizione
            elif carattere == " " and posizione + 1 < len(testo) and testo[posizione + 1] != " ":
                posizione += 1
            else:
                break
        if contati != attesi:
            continue
        if ultimo < len(testo) and testo[ultimo].isascii() and testo[ultimo].isalnum():
            continue
        if iban_valido("".join(raccolti)):
            yield m.start(), ultimo
    # l'IBAN italiano (o di San Marino, stessa forma) scritto senza la sigla: vale se con la sigla supera il modulo 97
    for m in IBAN_SENZA_PAESE.finditer(testo):
        cifre = compatto(m.group())
        if any(iban_valido(paese + cifre) for paese in ("IT", "SM")):
            yield m.start(), m.end()


# ---------------------------------------------------------------- regole

def regola(identificativo, nome, tipo, valori, azione="oscura", etichetta="", **altro):
    dati = {"id": identificativo, "nome": nome, "attiva": True, "tipo": tipo, "valori": list(valori), "azione": azione,
            "etichetta": etichetta}
    dati.update(altro)
    return normalizza_regola(dati)


def regole_profilo(nome="generale", nomi=None):
    """Le regole pronte di un profilo. Sono un punto di partenza: l'amministratore le vede tutte e le cambia.

    nomi: identificativo -> nome nella lingua della chat; senza, i nomi restano in italiano."""
    parole_codice = list(PAROLE_CODICE)
    regole = [
        regola("chiavi-private", "Chiavi private", "rilevatore", ["chiave_privata"], "ferma", "CHIAVE_PRIVATA",
               esempi_si=["-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----"]),
        regola("segreti", "Chiavi API e token", "rilevatore", ["segreti"], "oscura", "SEGRETO",
               esempi_si=["la chiave è sk-or-v1-0123456789abcdef0123456789abcdef0123456789abcdef"]),
        regola("password", "Password e PIN", "rilevatore", ["password"], "oscura", "PASSWORD",
               esempi_si=["password: Gatto!2024"], esempi_no=["la password va cambiata ogni tre mesi"]),
        regola("zone-rosse", "Zone Rosse (nomi e parole riservate)", "elenco", [], "oscura", "RISERVATO"),
        regola("codici-liberi", "Codici aziendali dichiarati", "maschera", [], "lascia"),
        regola("iban", "IBAN", "rilevatore", ["iban"], "oscura", "IBAN",
               esempi_si=["IBAN IT60 X054 2811 1010 0000 0123 456"], esempi_no=["ordine IT60-2024"]),
        regola("codici-fiscali", "Codici fiscali", "rilevatore", ["codice_fiscale"], "oscura", "CODICE_FISCALE",
               esempi_si=["CF RSSMRA85T10A562S"]),
        regola("codici-annunciati", "Codici annunciati (articoli, DDT, offerte, ordini)", "rilevatore", ["codice"], "lascia",
               prima=parole_codice, finestra=0,
               esempi_si=["art. 4532015112830366", "DDT n. 1234/2024"], esempi_no=["carta 4532015112830366"]),
        regola("carte", "Carte di pagamento", "rilevatore", ["carta"], "oscura", "CARTA",
               esempi_si=["carta 4532 0151 1283 0366"]),
        regola("partite-iva", "Partite IVA", "rilevatore", ["partita_iva"], "oscura", "PARTITA_IVA",
               esempi_si=["P.IVA 01114601006"]),
        regola("email", "Indirizzi email", "rilevatore", ["email"], "oscura", "EMAIL", attiva=False,
               esempi_si=["scrivi a mario.rossi@example.com"]),
        regola("telefoni", "Numeri di telefono", "rilevatore", ["telefono"], "oscura", "TELEFONO", attiva=False,
               esempi_si=["chiamami al +39 347 123 4567"]),
        # l'ultima: tutto ciò che sembra un codice e che nessuna regola sopra ha deciso; accesa nel profilo prudente
        regola("codici-lunghi", "Qualsiasi codice lungo (prudente)", "rilevatore", ["codice"], "oscura", "CODICE", attiva=False,
               lunghezza=[9, 0], esempi_si=["il valore è ZX93KQ7781"], esempi_no=["il 28/12/2026 alle 10:30, totale 1.250,00 euro"]),
    ]
    if nome == "logistica":
        # magazzino e spedizioni: codici a barre, colli e documenti di trasporto passano sempre; le carte solo se annunciate
        gs1 = regola("codici-gs1", "Codici a barre GS1 (EAN, GTIN, SSCC)", "rilevatore", ["gs1"], "lascia",
                     esempi_si=["EAN 8001234567897", "SSCC 001234560000000018"])
        colli = regola("riferimenti-trasporto", "Numeri di spedizione e colli", "rilevatore", ["codice"], "lascia",
                       prima=["lettera di vettura", "ldv", "tracking", "collo", "colli", "bancale", "pallet", "spedizione",
                              "awb", "cmr", "segnacollo", "picking", "lotto", "ubicazione"], finestra=0,
                       esempi_si=["tracking 1Z999AA10123456784"])
        indice = next(i for i, r in enumerate(regole) if r["id"] == "codici-annunciati")
        regole[indice:indice] = [gs1, colli]
        for voce in regole:
            if voce["id"] == "carte":
                voce["prima"] = list(PAROLE_ANNUNCIO["carta"])
                voce["finestra"] = 0
                voce["esempi_no"] = ["4532015112830366 in magazzino"]
    elif nome == "prudente":
        # tutto coperto salvo ciò che si dichiara libero: i codici annunciati passano, ogni altro codice lungo diventa [CODICE_n]
        for voce in regole:
            if voce["id"] in ("email", "telefoni", "codici-lunghi"):
                voce["attiva"] = True
    elif nome == "studio":
        # studio professionale: anagrafiche protette, recapiti coperti, i riferimenti di pratica restano leggibili
        for voce in regole:
            if voce["id"] in ("email", "telefoni"):
                voce["attiva"] = True
        pratiche = regola("pratiche", "Riferimenti di pratica e protocollo", "rilevatore", ["codice"], "lascia",
                          prima=["pratica", "protocollo", "prot", "fascicolo", "rg", "r.g", "ruolo generale", "sentenza",
                                 "decreto", "fattura", "parcella", "preventivo", "mandato", "repertorio", "rep"], finestra=0,
                          esempi_si=["prot. 2024/1187"])
        indice = next(i for i, r in enumerate(regole) if r["id"] == "iban")
        regole.insert(indice, pratiche)
    for voce in regole:
        if nomi and isinstance(nomi.get(voce["id"]), str) and nomi[voce["id"]].strip():
            voce["nome"] = " ".join(nomi[voce["id"]].split())[:80]
    return regole


def impostazioni_predefinite(profilo="generale", nomi=None):
    return {
        "versione": VERSIONE_IMPOSTAZIONI,
        "attivo": True,
        "anonimizzazione": {
            "attiva": True,
            "profilo": profilo,
            "regole": regole_profilo(profilo, nomi),
            "approvazione": "dati",
            "disattivabile": "tutti",
            "account_interruttore": [],
            "fermi_sempre": True,
            "non_leggibili": "consenti",
            "strumenti_valori_veri": list(STRUMENTI_LOCALI),
            "tempo_massimo": 10,
        },
    }


def controlla_modello(modello):
    """Un'espressione regolare scritta dall'amministratore: rifiuta quelle che possono rallentare senza fine o prendere tutto."""
    if not modello or len(modello) > LUNGHEZZA_MODELLO or "\x00" in modello:
        raise ValueError("regex")
    if QUANTIFICATORI_ANNIDATI.search(modello):
        raise ValueError("regex_lenta")
    # i rimandi a un gruppo già trovato (\1, (?P=nome)) rendono la ricerca esponenziale
    if RIMANDO.search(modello) or "(?P=" in modello:
        raise ValueError("regex_rimando")
    if "(?#" in modello:
        raise ValueError("regex")
    try:
        compilata = re.compile(modello)
    except (re.error, OverflowError, RecursionError):
        raise ValueError("regex") from None
    if compilata.search("") is not None or compilata.search(" ") is not None:
        # un'espressione che trova anche il vuoto o uno spazio prenderebbe tutto
        raise ValueError("regex_vuoto")
    return compilata


def maschera_valida(maschera):
    # una maschera senza caratteri fissi e con * prenderebbe qualsiasi cosa; "################" (16 cifre) invece è ammessa
    if not maschera or len(maschera) > LUNGHEZZA_MODELLO or "\x00" in maschera or "\n" in maschera:
        return False
    if not re.search(r"[^#@?* ]", maschera) and ("*" in maschera or len(maschera) < 4):
        return False
    return True


def lista_di_testi(valore, massimo, lunghezza, errore, campo, unisci_spazi=True, minimo=1):
    if valore is None:
        return []
    if isinstance(valore, str):
        valore = valore.splitlines()
    if not isinstance(valore, list):
        errore(campo)
        return []
    puliti = []
    for voce in valore:
        if not isinstance(voce, str):
            errore(campo)
            continue
        voce = " ".join(voce.split()) if unisci_spazi else voce.strip()
        if not voce:
            continue
        if len(voce) < minimo or len(voce) > lunghezza or "\x00" in voce:
            errore(campo)
            continue
        if voce not in puliti:
            puliti.append(voce)
    if len(puliti) > massimo:
        errore(f"{campo}_troppi")
        puliti = puliti[:massimo]
    return puliti


def normalizza_regola(dati, severo=False, posizione=0):
    """Una regola con tutti i campi, controllati. Con severo=True un valore sbagliato è un errore che nomina la regola."""
    nome_errore = dati.get("nome") if isinstance(dati, dict) and isinstance(dati.get("nome"), str) else f"#{posizione + 1}"

    def errore(campo):
        if severo:
            raise ValueError(f"regola:{nome_errore[:60]}:{campo}")

    if not isinstance(dati, dict):
        errore("regola")
        dati = {}
    identificativo = dati.get("id")
    if not isinstance(identificativo, str) or not IDENTIFICATIVO.match(identificativo):
        if identificativo is not None:
            errore("id")
        identificativo = f"regola-{posizione + 1}"
    nome = dati.get("nome") if isinstance(dati.get("nome"), str) else ""
    nome = " ".join(nome.split())[:80]
    if not nome:
        errore("nome")
        nome = identificativo
    tipo = dati.get("tipo", "rilevatore")
    if tipo not in TIPI_RICERCA:
        errore("tipo")
        tipo = "elenco"
    azione = dati.get("azione", "oscura")
    if azione not in AZIONI_REGOLA:
        errore("azione")
        azione = "oscura"
    if tipo == "rilevatore":
        valori = [v for v in (dati.get("valori") or []) if v in RILEVATORI or v == "codice"] \
            if isinstance(dati.get("valori"), list) else []
        if isinstance(dati.get("valori"), list) and len(valori) != len(dati["valori"]):
            errore("valori")
        valori = list(dict.fromkeys(valori))
    elif tipo == "elenco":
        valori = lista_di_testi(dati.get("valori"), MASSIMO_ELENCO, 100, errore, "valori", minimo=2)
    else:
        valori = lista_di_testi(dati.get("valori"), 50, LUNGHEZZA_MODELLO, errore, "valori", unisci_spazi=(tipo == "maschera"))
        tenuti = []
        for voce in valori:
            try:
                if tipo == "regex":
                    controlla_modello(voce)
                elif not maschera_valida(voce):
                    raise ValueError("maschera")
                tenuti.append(voce)
            except ValueError as problema:
                errore(str(problema))
        valori = tenuti
    etichetta = dati.get("etichetta") if isinstance(dati.get("etichetta"), str) else ""
    etichetta = etichetta.strip().upper().replace(" ", "_")
    if azione in ("oscura", "ferma"):
        if not etichetta:
            etichetta = RILEVATORI.get(valori[0], "DATO") if tipo == "rilevatore" and valori and valori[0] != "codice" else "DATO"
        if not ETICHETTA.match(etichetta):
            errore("etichetta")
            etichetta = "DATO"
    controllo = dati.get("controllo", "nessuno")
    if controllo not in CONTROLLI:
        errore("controllo")
        controllo = "nessuno"
    lunghezza = dati.get("lunghezza") or [0, 0]
    if not (isinstance(lunghezza, list) and len(lunghezza) == 2 and all(isinstance(n, int) and not isinstance(n, bool)
                                                                       and 0 <= n <= 500 for n in lunghezza)
            and (lunghezza[1] == 0 or lunghezza[1] >= lunghezza[0])):
        errore("lunghezza")
        lunghezza = [0, 0]
    finestra = dati.get("finestra", FINESTRA_CONTESTO)
    if not isinstance(finestra, int) or isinstance(finestra, bool) or not 0 <= finestra <= 200:
        errore("finestra")
        finestra = FINESTRA_CONTESTO
    dove = dati.get("dove", list(DOVE))
    if not isinstance(dove, list) or not dove or any(d not in DOVE for d in dove):
        errore("dove")
        dove = list(DOVE)
    pulita = {
        "id": identificativo, "nome": nome, "attiva": dati.get("attiva", True) is not False,
        "tipo": tipo, "valori": valori,
        "distingui_maiuscole": dati.get("distingui_maiuscole") is True,
        "controllo": controllo, "lunghezza": lunghezza,
        "prima": lista_di_testi(dati.get("prima"), MASSIMO_PAROLE, 60, errore, "prima"),
        "non_prima": lista_di_testi(dati.get("non_prima"), MASSIMO_PAROLE, 60, errore, "non_prima"),
        "dopo": lista_di_testi(dati.get("dopo"), MASSIMO_PAROLE, 60, errore, "dopo"),
        "finestra": finestra,
        "dove": [d for d in DOVE if d in dove],
        "azione": azione, "etichetta": etichetta if azione in ("oscura", "ferma") else "",
        "ripristina": dati.get("ripristina", True) is not False,
        "esempi_si": lista_di_testi(dati.get("esempi_si"), MASSIMO_ESEMPI, 2000, errore, "esempi_si", unisci_spazi=False),
        "esempi_no": lista_di_testi(dati.get("esempi_no"), MASSIMO_ESEMPI, 2000, errore, "esempi_no", unisci_spazi=False),
        "nota": " ".join(str(dati.get("nota") or "").split())[:300],
    }
    if not isinstance(dati.get("attiva", True), bool):
        errore("attiva")
    if pulita["attiva"] and not valori and tipo != "elenco" and tipo != "maschera":
        errore("valori_vuoti")
    return pulita


def migra_versione_1(parte, nomi=None):
    """Le impostazioni della prima 0.4.0 (categorie, Zone Rosse, codici liberi…) diventano regole equivalenti, nello stesso ordine di forza."""
    categorie = parte.get("categorie") if isinstance(parte.get("categorie"), dict) else {}
    regole = regole_profilo("generale", nomi)
    di_serie = {"chiave_privata": "chiavi-private", "segreti": "segreti", "password": "password", "zone_rosse": "zone-rosse",
                "iban": "iban", "carta": "carte", "codice_fiscale": "codici-fiscali", "partita_iva": "partite-iva",
                "email": "email", "telefono": "telefoni"}
    for categoria, identificativo in di_serie.items():
        voce = next(r for r in regole if r["id"] == identificativo)
        azione = categorie.get(categoria)
        if azione == "spento":
            voce["attiva"] = False
        elif azione in ("oscura", "blocca"):
            voce["attiva"] = True
            voce["azione"] = "ferma" if azione == "blocca" else "oscura"
    zone = next(r for r in regole if r["id"] == "zone-rosse")
    zone["valori"] = [v for v in (parte.get("zone_rosse") or []) if isinstance(v, str)]

    def maschere_e_regex(voci):
        maschere = [v for v in voci if isinstance(v, str) and not v.startswith("re:")]
        modelli = ["(?<![A-Za-z0-9])(?:" + v[3:].strip() + ")(?![A-Za-z0-9])" for v in voci
                   if isinstance(v, str) and v.startswith("re:")]
        return maschere, modelli

    liberi = next(r for r in regole if r["id"] == "codici-liberi")
    liberi["valori"], modelli_liberi = maschere_e_regex(parte.get("codici_liberi") or [])
    posizione = regole.index(liberi) + 1
    if modelli_liberi:
        regole.insert(posizione, regola("codici-liberi-regex", "Codici aziendali dichiarati (espressioni)", "regex",
                                        modelli_liberi, "lascia"))
    maschere, modelli = maschere_e_regex(parte.get("modelli_riservati") or [])
    azione_riservati = categorie.get("personalizzati", "oscura")
    for identificativo, tipo, valori in (("dati-riservati", "maschera", maschere), ("dati-riservati-regex", "regex", modelli)):
        if valori:
            nuova = regola(identificativo, "Dati riservati personalizzati", tipo, valori,
                           "ferma" if azione_riservati == "blocca" else "oscura", "DATO")
            nuova["attiva"] = azione_riservati != "spento"
            regole.insert(regole.index(zone) + 1, nuova)
    codici = next(r for r in regole if r["id"] == "codici-annunciati")
    codici["prima"] = list(dict.fromkeys(list(PAROLE_CODICE) + [p for p in parte.get("parole_codice") or [] if isinstance(p, str)]))
    for categoria in parte.get("solo_annunciati") or []:
        if categoria in di_serie and categoria in PAROLE_ANNUNCIO:
            voce = next(r for r in regole if r["id"] == di_serie[categoria])
            voce["prima"] = list(PAROLE_ANNUNCIO[categoria])
            voce["finestra"] = 0
    return regole


def normalizza_impostazioni(dati, severo=False):
    """Ogni valore sconosciuto torna a quello di serie; con severo=True un valore sbagliato è un errore."""
    def errore(chiave):
        if severo:
            raise ValueError(chiave)

    base = impostazioni_predefinite()
    if not isinstance(dati, dict):
        errore("impostazioni")
        return base
    if "attivo" in dati:
        if isinstance(dati["attivo"], bool):
            base["attivo"] = dati["attivo"]
        else:
            errore("attivo")
    parte = dati.get("anonimizzazione")
    if parte is None:
        return base
    if not isinstance(parte, dict):
        errore("anonimizzazione")
        return base
    anon = base["anonimizzazione"]
    if "attiva" in parte:
        if isinstance(parte["attiva"], bool):
            anon["attiva"] = parte["attiva"]
        else:
            errore("attiva")
    if "regole" in parte:
        elenco = parte["regole"]
        if not isinstance(elenco, list) or len(elenco) > MASSIMO_REGOLE:
            errore("regole")
            elenco = elenco[:MASSIMO_REGOLE] if isinstance(elenco, list) else []
        regole, visti = [], set()
        for posizione, voce in enumerate(elenco):
            pulita = normalizza_regola(voce, severo, posizione)
            while pulita["id"] in visti:
                if severo:
                    raise ValueError(f"regola:{pulita['nome'][:60]}:id_doppio")
                pulita["id"] = (pulita["id"][:28] + f"-{posizione + 1}")[:32]
            visti.add(pulita["id"])
            regole.append(pulita)
        anon["regole"] = regole
    elif "categorie" in parte:
        anon["regole"] = migra_versione_1(parte)
    if parte.get("profilo") in PROFILI:
        anon["profilo"] = parte["profilo"]
    for campo in ("fermi_sempre",):
        if campo in parte:
            if isinstance(parte[campo], bool):
                anon[campo] = parte[campo]
            else:
                errore(campo)
    for campo, ammessi in (("approvazione", APPROVAZIONI), ("non_leggibili", NON_LEGGIBILI), ("disattivabile", DISATTIVABILE)):
        if campo in parte:
            if parte[campo] in ammessi:
                anon[campo] = parte[campo]
            else:
                errore(campo)
    if "account_interruttore" in parte:
        conti = []
        for conto in lista_di_testi(parte["account_interruttore"], 500, 254, errore, "account_interruttore"):
            if re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,190}", conto):
                conti.append(conto.lower())
            else:
                errore("account_interruttore")
        anon["account_interruttore"] = list(dict.fromkeys(conti))
    if "tempo_massimo" in parte:
        tempo = parte["tempo_massimo"]
        if isinstance(tempo, int) and not isinstance(tempo, bool) and 1 <= tempo <= 60:
            anon["tempo_massimo"] = tempo
        else:
            errore("tempo_massimo")
    strumenti = parte.get("strumenti_valori_veri")
    if isinstance(strumenti, list):
        scelti = []
        for nome in strumenti:
            if isinstance(nome, str) and re.fullmatch(r"[a-z0-9_]{2,64}", nome) and nome not in scelti:
                scelti.append(nome)
            else:
                errore("strumenti")
        anon["strumenti_valori_veri"] = scelti[:30]
    elif strumenti is not None:
        errore("strumenti")
    return base


# ---------------------------------------------------------------- motore

def parole_in_regola(parole):
    alternative = sorted((r"\s+".join(re.escape(x) for x in p.split()) for p in parole), key=len, reverse=True)
    return "(?:" + "|".join(alternative) + ")"


class RegolaCompilata:
    """Una regola pronta da applicare: la ricerca, i controlli, le condizioni sul testo intorno."""

    def __init__(self, dati, posizione):
        self.dati = dati
        self.posizione = posizione
        self.id = dati["id"]
        self.nome = dati["nome"]
        self.azione = dati["azione"]
        self.etichetta = dati["etichetta"]
        self.ripristina = dati["ripristina"]
        self.dove = set(dati["dove"])
        self.fidata = dati["tipo"] == "rilevatore"
        bandiere = 0 if dati["distingui_maiuscole"] else re.IGNORECASE
        self.modelli = []
        if dati["tipo"] == "elenco" and dati["valori"]:
            self.modelli.append(re.compile(r"(?<!\w)" + parole_in_regola(dati["valori"]) + r"(?!\w)", bandiere))
        elif dati["tipo"] == "maschera":
            for maschera in dati["valori"]:
                self.modelli.append(re.compile(r"(?<![A-Za-z0-9])" + maschera_in_regola(maschera) + r"(?![A-Za-z0-9])",
                                               bandiere))
        elif dati["tipo"] == "regex":
            self.modelli = [controlla_modello(m) for m in dati["valori"]]
        self.prima = self._annuncio(dati["prima"], dati["finestra"], prima=True)
        self.non_prima = self._annuncio(dati["non_prima"], dati["finestra"], prima=True)
        self.dopo = self._annuncio(dati["dopo"], dati["finestra"], prima=False)
        self.finestra = dati["finestra"] or FINESTRA_CONTESTO

    @staticmethod
    def _annuncio(parole, finestra, prima):
        if not parole:
            return None
        alternative = parole_in_regola(parole)
        if finestra == 0 and prima:
            # la parola, poi al massimo "n.", "nr", "numero", "#", ":" e spazi, poi il dato: niente di più lontano
            return re.compile(r"(?i)(?<![A-Za-z0-9])" + alternative +
                              r"\.?\s*(?:(?:n|nr|num|numero|no|nº|n°|#|id)\.?\s*)?(?:(?:è|e'|is|ist|est)\s*)?"
                              r"[:#=°º;,|/-]?\s*$")
        if finestra == 0:
            return re.compile(r"(?i)^\s*[:#=°º;,|/)-]?\s*" + alternative + r"(?![A-Za-z0-9])")
        return re.compile(r"(?i)(?<![A-Za-z0-9])" + alternative + r"(?![A-Za-z0-9])")

    def tratti(self, testo):
        if self.fidata:
            for nome in self.dati["valori"]:
                yield from rileva(nome, testo)
            return
        for modello in self.modelli:
            for m in modello.finditer(testo):
                # con un gruppo tra parentesi si decide solo quella parte: "matricola:\s*([0-9]+)" lascia la parola com'è
                if modello.groups and m.group(1) is not None:
                    if m.end(1) > m.start(1):
                        yield m.start(1), m.end(1)
                elif m.end() > m.start():
                    yield m.start(), m.end()

    def accetta(self, testo, inizio, fine):
        valore = testo[inizio:fine]
        if not controllo_valido(self.dati["controllo"], valore):
            return False
        minimo, massimo = self.dati["lunghezza"]
        if minimo or massimo:
            contati = sum(1 for c in valore if c.isalnum())
            if contati < minimo or (massimo and contati > massimo):
                return False
        if self.prima or self.non_prima:
            # chiavi JSON e intestazioni: "codice_articolo": "…", 'ean': …, sku\t… valgono come parole
            finestra = re.sub(r"[_\"'`\t]", " ", testo[max(0, inizio - self.finestra):inizio])
            if self.prima is not None and not self.prima.search(finestra):
                return False
            if self.non_prima is not None and self.non_prima.search(finestra):
                return False
        if self.dopo is not None:
            seguito = re.sub(r"[_\"'`\t]", " ", testo[fine:fine + self.finestra])
            if not self.dopo.search(seguito):
                return False
        return True


class TroppiRiscontri(Exception):
    pass


class RegolaNota:
    """Un valore già riconosciuto in un punto della conversazione: le sue varianti, ovunque compaiano, prendono lo stesso segnaposto."""

    def __init__(self, regola_, valore):
        self.regola = regola_
        self.valore = valore
        for nome in ("id", "nome", "azione", "etichetta", "ripristina", "posizione", "dati"):
            setattr(self, nome, getattr(regola_, nome))
        self.fidata = True


def varianti(valore):
    # come lo stesso dato può ricomparire scritto diversamente: con o senza spazi e trattini, l'IBAN senza la sigla del paese
    pulito = " ".join(valore.split())
    compattato = compatto(valore)
    elenco = {pulito, compattato}
    if re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", compattato):
        elenco.add(compattato[2:])
    return [v for v in elenco if len(v) >= MINIMO_NOTO]


class Motore:
    """Le regole in ordine: per ogni tratto del testo decide la prima regola che lo prende, le altre non lo toccano."""

    def __init__(self, impostazioni, avviso=None):
        impostazioni = normalizza_impostazioni(impostazioni)
        anon = impostazioni["anonimizzazione"]
        self.attivo = impostazioni["attivo"] and anon["attiva"]
        self.approvazione = anon["approvazione"]
        self.non_leggibili = anon["non_leggibili"]
        self.disattivabile = anon["disattivabile"]
        self.fermi_sempre = anon["fermi_sempre"]
        self.strumenti_veri = set(anon["strumenti_valori_veri"])
        self.tempo_massimo = anon["tempo_massimo"]
        self.regole = [RegolaCompilata(r, i) for i, r in enumerate(anon["regole"]) if r["attiva"]] if self.attivo else []
        # chi esegue il motore in un processo a parte riceve qui il numero della regola che sta per lavorare
        self.avviso = avviso
        self.noti = None
        self.per_variante = {}

    def imposta_noti(self, coppie):
        """Valori già riconosciuti nella conversazione, (regola, valore): vengono prima di ogni regola, in ogni parte della richiesta."""
        self.per_variante = {}
        for regola_, valore in coppie:
            for variante in varianti(valore):
                chiave = variante.upper()
                if chiave not in self.per_variante and len(self.per_variante) < MASSIMO_NOTI:
                    self.per_variante[chiave] = RegolaNota(regola_, valore)
        if not self.per_variante:
            self.noti = None
            return
        alternative = sorted((re.escape(v) for v in self.per_variante), key=len, reverse=True)
        self.noti = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(alternative) + r")(?![A-Za-z0-9])", re.IGNORECASE)

    def trova(self, testo, dove="utente", contesto=""):
        """Le decisioni sul testo: (inizio, fine, regola) in ordine di posizione, comprese quelle che lasciano passare."""
        if not self.regole or not isinstance(testo, str) or not testo:
            return []
        spostamento = 0
        if contesto:
            # il contesto (per esempio la chiave JSON del valore) conta per le parole intorno, poi si toglie
            spostamento = len(contesto) + 2
            testo = f"{contesto}: {testo}"
        # i tratti già presi, in ordine e senza sovrapposizioni: inizi e fini crescono insieme, si cerca con bisect
        presi, inizi, fini = [], [], []
        if self.noti is not None:
            limite = 0
            for m in self.noti.finditer(testo):
                nota = self.per_variante[m.group().upper()]
                # una variante vale solo dove vale la regola che ha riconosciuto il valore
                if m.start() >= spostamento and m.start() >= limite and dove in nota.regola.dove:
                    presi.append((m.start(), m.end(), nota))
                    limite = m.end()
            inizi = [p[0] for p in presi]
            fini = [p[1] for p in presi]
        for regola_ in self.regole:
            if dove not in regola_.dove:
                continue
            if self.avviso is not None and not regola_.fidata:
                self.avviso(regola_.posizione)
            candidati = sorted(set(regola_.tratti(testo)), key=lambda t: (t[0], -(t[1] - t[0])))
            nuovi = []
            limite = 0
            for inizio, fine in candidati:
                if inizio < spostamento or inizio < limite:
                    continue
                vicino = bisect.bisect_left(inizi, fine)
                if vicino and fini[vicino - 1] > inizio:
                    continue
                if not regola_.accetta(testo, inizio, fine):
                    continue
                nuovi.append((inizio, fine, regola_))
                limite = fine
            if nuovi:
                presi = sorted(presi + nuovi, key=lambda p: p[0])
                inizi = [p[0] for p in presi]
                fini = [p[1] for p in presi]
            if len(presi) > MASSIMO_RISCONTRI:
                raise TroppiRiscontri()
        return [(i - spostamento, f - spostamento, r) for i, f, r in presi]


def chiave_valore(regola_, valore):
    # lo stesso IBAN scritto con o senza spazi è lo stesso dato e riceve lo stesso segnaposto
    valori = regola_.dati["valori"] if regola_.fidata else []
    if "iban" in valori:
        # l'IBAN scritto senza sigla del paese è lo stesso IBAN con la sigla
        cifre = compatto(valore)
        if cifre[:2].isdigit():
            cifre = ("IT" if iban_valido("IT" + cifre) else "SM") + cifre
        return cifre
    if any(v in ("carta", "codice_fiscale", "partita_iva", "gs1") for v in valori):
        return compatto(valore)
    if "telefono" in valori:
        return re.sub(r"[^0-9+]", "", valore)
    if "email" in valori or regola_.dati["tipo"] == "elenco":
        return " ".join(valore.lower().split())
    return valore


# ---------------------------------------------------------------- sessione di una richiesta

class Sessione:
    """Una richiesta verso il modello: segnaposto stabili dentro la richiesta, mai salvati da nessuna parte."""

    def __init__(self, motore=None):
        self.motore = motore
        self.per_valore = {}
        self.per_segnaposto = {}
        self.da_non_ripristinare = set()
        self.prossimo = {}
        self.riservati = set()

    @classmethod
    def da_mappa(cls, mappa):
        # nel servizio principale la sessione serve solo a rimettere i valori: arriva già fatta dal processo che ha oscurato
        sessione = cls()
        for segnaposto, (valore, ripristina) in mappa.items():
            if SEGNAPOSTO.fullmatch(segnaposto) and isinstance(valore, str):
                sessione.per_segnaposto[segnaposto] = valore
                if not ripristina:
                    sessione.da_non_ripristinare.add(segnaposto)
        return sessione

    def mappa(self):
        return {s: [v, s not in self.da_non_ripristinare] for s, v in self.per_segnaposto.items()}

    def riserva(self, testo):
        # un segnaposto scritto davvero dall'utente non deve essere confuso con uno nostro
        if isinstance(testo, str) and "[" in testo:
            self.riservati.update(SEGNAPOSTO.findall(testo))

    def segnaposto(self, regola_, valore):
        chiave = (regola_.etichetta, chiave_valore(regola_, valore))
        esistente = self.per_valore.get(chiave)
        if esistente:
            return esistente
        numero = self.prossimo.get(regola_.etichetta, 0)
        while True:
            numero += 1
            candidato = f"[{regola_.etichetta}_{numero}]"
            if candidato not in self.riservati and candidato not in self.per_segnaposto:
                break
        self.prossimo[regola_.etichetta] = numero
        self.per_valore[chiave] = candidato
        self.per_segnaposto[candidato] = valore
        if not regola_.ripristina:
            self.da_non_ripristinare.add(candidato)
        return candidato

    def oscura(self, testo, dove="utente", contesto="", traccia=False):
        """Restituisce (testo oscurato, riscontri). Anche i dati da fermare diventano segnaposto: chi chiama decide se fermare."""
        if not isinstance(testo, str) or not testo:
            return testo, []
        decisioni = self.motore.trova(testo, dove, contesto)
        if not decisioni:
            return testo, []
        parti, elenco, posizione = [], [], 0
        for inizio, fine, regola_ in decisioni:
            voce = {"inizio": inizio, "fine": fine, "regola": regola_.id, "nome": regola_.nome, "azione": regola_.azione,
                    "numero": regola_.posizione + 1}
            if regola_.azione in ("oscura", "ferma"):
                if isinstance(regola_, RegolaNota):
                    segnaposto = self.segnaposto(regola_.regola, regola_.valore)
                else:
                    segnaposto = self.segnaposto(regola_, testo[inizio:fine])
                parti.append(testo[posizione:inizio])
                parti.append(segnaposto)
                posizione = fine
                voce["segnaposto"] = segnaposto
                voce["etichetta"] = regola_.etichetta
            elif not traccia and regola_.azione == "lascia":
                continue
            elenco.append(voce)
        parti.append(testo[posizione:])
        return "".join(parti), elenco

    def ripristina(self, testo, per_json=False):
        if not self.per_segnaposto or not isinstance(testo, str) or "[" not in testo:
            return testo

        def valore(m):
            vero = self.per_segnaposto.get(m.group(0))
            if vero is None or m.group(0) in self.da_non_ripristinare:
                return m.group(0)
            return json.dumps(vero, ensure_ascii=False)[1:-1] if per_json else vero

        return SEGNAPOSTO.sub(valore, testo)


class FlussoRipristino:
    """Ripristino su un testo che arriva a pezzi: trattiene solo la coda che potrebbe essere un segnaposto spezzato."""

    def __init__(self, sessione, per_json=False, attivo=True):
        self.sessione = sessione
        self.per_json = per_json
        self.attivo = attivo
        self.resto = ""

    def aggiungi(self, pezzo):
        if not self.attivo:
            return pezzo
        testo = self.resto + pezzo
        self.resto = ""
        aperta = testo.rfind("[")
        if aperta != -1 and "]" not in testo[aperta:] and len(testo) - aperta < LUNGHEZZA_SEGNAPOSTO \
                and INIZIO_SEGNAPOSTO.fullmatch(testo[aperta:]):
            self.resto = testo[aperta:]
            testo = testo[:aperta]
        return self.sessione.ripristina(testo, self.per_json)

    def svuota(self):
        resto, self.resto = self.resto, ""
        return self.sessione.ripristina(resto, self.per_json) if self.attivo else resto


# ---------------------------------------------------------------- esame di una richiesta (gira in un processo a parte)

CAMPI_TESTO = ("content", "reasoning", "reasoning_content", "refusal")
PARTI_TESTO = ("text", "input_text", "output_text")
PARTI_NON_LEGGIBILI = ("image_url", "input_image", "image", "input_audio", "audio", "file", "input_file", "document")
DOVE_RUOLO = {"user": "utente", "assistant": "assistente", "system": "sistema", "developer": "sistema",
              "tool": "strumenti", "function": "strumenti"}


def impostazioni_ridotte(impostazioni):
    """Anonimizzazione spenta dalla chat: niente più oscuramenti; restano i fermi, se l'amministratore li vuole sempre attivi."""
    ridotte = normalizza_impostazioni(impostazioni)
    anon = ridotte["anonimizzazione"]
    for voce in anon["regole"]:
        if voce["azione"] == "oscura" or (voce["azione"] == "ferma" and not anon["fermi_sempre"]):
            voce["attiva"] = False
    if not anon["fermi_sempre"]:
        anon["non_leggibili"] = "consenti"
    return ridotte


class Esame:
    """Il lavoro su una richiesta: segnaposto, conteggi dei dati nuovi, regole che fermano, contenuti non leggibili."""

    def __init__(self, motore):
        self.motore = motore
        self.sessione = Sessione(motore)
        self.conteggi = {}
        self.da_fermare = []
        self.non_leggibili = 0

    def conta(self, nome, quanti=1):
        self.conteggi[nome] = self.conteggi.get(nome, 0) + quanti

    def testo(self, valore, dove, nuovo=False, utente=False, contesto=""):
        oscurato, riscontri = self.sessione.oscura(valore, dove, contesto, traccia=nuovo)
        if nuovo:
            for voce in riscontri:
                self.conta(f"regola:{voce['regola']}")
                self.conta({"oscura": "oscurati", "ferma": "oscurati", "conta": "contati", "lascia": "lasciati"}[voce["azione"]])
        if utente:
            self.da_fermare += [voce["nome"] for voce in riscontri if voce["azione"] == "ferma"]
        return oscurato

    def argomenti(self, valore, nuovo=False, dove="argomenti"):
        # argomenti e risultati degli strumenti sono spesso JSON: si oscurano i testi dentro, la struttura resta valida
        try:
            dati = json.loads(valore)
        except ValueError:
            return self.testo(valore, dove, nuovo)
        if not isinstance(dati, (dict, list)):
            return self.testo(valore, dove, nuovo)
        return json.dumps(self.albero(dati, dove, nuovo), ensure_ascii=False)

    def albero(self, dato, dove, nuovo, chiave=""):
        # la chiave del valore fa da contesto: {"codice_articolo": "4532…"} resta un codice, non diventa una carta
        if isinstance(dato, str):
            return self.testo(dato, dove, nuovo, contesto=chiave)
        if isinstance(dato, (int, float)) and not isinstance(dato, bool) and len(str(dato)) >= 8:
            # un numero JSON lungo si controlla come testo; se non c'è niente da coprire resta un numero
            testo = str(dato)
            oscurato = self.testo(testo, dove, nuovo, contesto=chiave)
            return dato if oscurato == testo else oscurato
        if isinstance(dato, list):
            return [self.albero(v, dove, nuovo, chiave) for v in dato]
        if isinstance(dato, dict):
            return {k: self.albero(v, dove, nuovo, str(k)) for k, v in dato.items()}
        return dato


def testi_messaggi(messaggi):
    for messaggio in messaggi:
        if not isinstance(messaggio, dict):
            continue
        contenuto = messaggio.get("content")
        if isinstance(contenuto, str):
            yield contenuto
        elif isinstance(contenuto, list):
            for parte in contenuto:
                if isinstance(parte, dict) and isinstance(parte.get("text"), str):
                    yield parte["text"]
        for chiamata in messaggio.get("tool_calls") or []:
            funzione = chiamata.get("function") if isinstance(chiamata, dict) else None
            if isinstance(funzione, dict) and isinstance(funzione.get("arguments"), str):
                yield funzione["arguments"]
        for campo in ("reasoning", "reasoning_content"):
            if isinstance(messaggio.get(campo), str):
                yield messaggio[campo]


def testi_con_dove(messaggi):
    for messaggio in messaggi:
        if not isinstance(messaggio, dict):
            continue
        dove = DOVE_RUOLO.get(messaggio.get("role"), "utente")
        contenuto = messaggio.get("content")
        if isinstance(contenuto, str):
            yield contenuto, dove
        elif isinstance(contenuto, list):
            for parte in contenuto:
                if isinstance(parte, dict) and isinstance(parte.get("text"), str):
                    yield parte["text"], dove
        for chiamata in messaggio.get("tool_calls") or []:
            funzione = chiamata.get("function") if isinstance(chiamata, dict) else None
            if isinstance(funzione, dict) and isinstance(funzione.get("arguments"), str):
                yield funzione["arguments"], "argomenti"
        for campo in ("reasoning", "reasoning_content"):
            if isinstance(messaggio.get(campo), str):
                yield messaggio[campo], "assistente"


def scopri_noti(messaggi, motore):
    # prima passata: ciò che le regole riconoscono in un punto qualsiasi della conversazione vale per tutta la conversazione
    coppie = []
    for testo, dove in testi_con_dove(messaggi):
        for inizio, fine, regola_ in motore.trova(testo, dove):
            if regola_.azione in ("oscura", "ferma") and fine - inizio >= MINIMO_NOTO:
                coppie.append((regola_, testo[inizio:fine]))
    motore.imposta_noti(coppie)


def oscura_chat(corpo, esame, nota_modello):
    messaggi = corpo.get("messages")
    if not isinstance(messaggi, list):
        return
    for testo in testi_messaggi(messaggi):
        esame.sessione.riserva(testo)
    scopri_noti(messaggi, esame.motore)
    ruoli = [m.get("role") if isinstance(m, dict) else None for m in messaggi]
    ultimo_utente = max((i for i, r in enumerate(ruoli) if r == "user"), default=-1)
    ultimo_assistente = max((i for i, r in enumerate(ruoli) if r == "assistant"), default=-1)
    for indice, messaggio in enumerate(messaggi):
        if not isinstance(messaggio, dict):
            continue
        # "nuovo" è quello arrivato dopo l'ultima risposta: conta nei numeri e decide se fermare
        nuovo = indice > ultimo_assistente
        utente = indice == ultimo_utente and nuovo
        dove = DOVE_RUOLO.get(messaggio.get("role"), "utente")
        contenuto = messaggio.get("content")
        if isinstance(contenuto, str):
            if dove == "strumenti":
                messaggio["content"] = esame.argomenti(contenuto, nuovo, "strumenti")
            else:
                messaggio["content"] = esame.testo(contenuto, dove, nuovo, utente)
        elif isinstance(contenuto, list):
            for parte in contenuto:
                if not isinstance(parte, dict):
                    continue
                tipo = parte.get("type")
                if tipo in PARTI_TESTO and isinstance(parte.get("text"), str):
                    parte["text"] = esame.testo(parte["text"], dove, nuovo, utente)
                elif tipo in PARTI_NON_LEGGIBILI and nuovo:
                    esame.non_leggibili += 1
        for chiamata in messaggio.get("tool_calls") or []:
            funzione = chiamata.get("function") if isinstance(chiamata, dict) else None
            if isinstance(funzione, dict) and isinstance(funzione.get("arguments"), str):
                funzione["arguments"] = esame.argomenti(funzione["arguments"], nuovo)
        for campo in ("reasoning", "reasoning_content"):
            if isinstance(messaggio.get(campo), str):
                messaggio[campo] = esame.testo(messaggio[campo], "assistente", nuovo)
    if esame.sessione.per_segnaposto and nota_modello:
        # il modello deve sapere che i segnaposto vanno riportati così come sono
        primo = messaggi[0] if messaggi and isinstance(messaggi[0], dict) else None
        if primo is not None and primo.get("role") in ("system", "developer") and isinstance(primo.get("content"), str):
            primo["content"] = primo["content"].rstrip() + "\n\n" + nota_modello
        elif primo is not None and primo.get("role") in ("system", "developer") and isinstance(primo.get("content"), list):
            primo["content"].append({"type": "text", "text": nota_modello})
        else:
            messaggi.insert(0, {"role": "system", "content": nota_modello})


def oscura_indici(corpo, esame):
    # testi per gli indici dei documenti: si oscurano, non c'è nulla da rimettere
    ingresso = corpo.get("input")
    if isinstance(ingresso, str):
        corpo["input"] = esame.testo(ingresso, "indici", True)
    elif isinstance(ingresso, list):
        corpo["input"] = [esame.testo(v, "indici", True) if isinstance(v, str) else v for v in ingresso]


def esamina(impostazioni, percorso, dati, nota_modello="", ridotta=False, avviso=None):
    """Oscura una richiesta per il fornitore. Restituisce il corpo nuovo, la mappa dei segnaposto e quello che è successo."""
    motore = Motore(impostazioni_ridotte(impostazioni) if ridotta else impostazioni, avviso)
    esame = Esame(motore)
    try:
        if percorso == "chat/completions":
            oscura_chat(dati, esame, nota_modello)
        else:
            oscura_indici(dati, esame)
    except TroppiRiscontri:
        return {"errore": "troppi"}
    return {"dati": dati, "mappa": esame.sessione.mappa(), "conteggi": esame.conteggi,
            "fermati": list(dict.fromkeys(esame.da_fermare)), "non_leggibili": esame.non_leggibili}


# ---------------------------------------------------------------- anteprima, prova e verifiche

def posizioni_utf16(testo, riscontri):
    # le pagine contano i caratteri in UTF-16: un'emoji vale due, e le posizioni devono tornare
    if testo.isascii():
        return riscontri
    convertiti = []
    for voce in riscontri:
        nuova = dict(voce)
        nuova["inizio"] = len(testo[:voce["inizio"]].encode("utf-16-le")) // 2
        nuova["fine"] = len(testo[:voce["fine"]].encode("utf-16-le")) // 2
        convertiti.append(nuova)
    return convertiti


def anteprima(impostazioni, testo, traccia=False, avviso=None):
    """Quello che il Guardrail farebbe al testo: per la finestra di approvazione e, con la traccia, per la prova della dashboard."""
    motore = Motore(impostazioni, avviso)
    sessione = Sessione(motore)
    sessione.riserva(testo)
    try:
        oscurato, riscontri = sessione.oscura(testo, "utente", traccia=traccia)
    except TroppiRiscontri:
        return {"attivo": motore.attivo, "errore": "troppi", "approvazione": motore.approvazione, "blocca": True,
                "oscurato": "", "riscontri": []}
    if traccia:
        for voce in riscontri:
            voce["valore"] = testo[voce["inizio"]:voce["fine"]][:200]
    else:
        # la finestra di approvazione mostra solo quello che non arriva all'AI così com'è
        riscontri = [r for r in riscontri if r["azione"] in ("oscura", "ferma")]
    return {
        "attivo": motore.attivo,
        "approvazione": motore.approvazione if motore.attivo else "mai",
        "oscurato": oscurato,
        "riscontri": posizioni_utf16(testo, riscontri),
        "blocca": any(r["azione"] == "ferma" for r in riscontri),
    }


def verifica_esempi(impostazioni):
    """Ogni regola attiva prova i suoi esempi con tutte le regole davanti: "da prendere" deve deciderlo lei, "da lasciare" no."""
    motore = Motore(impostazioni)
    problemi = []
    for regola_ in motore.regole:
        for atteso, esempi in (("si", regola_.dati["esempi_si"]), ("no", regola_.dati["esempi_no"])):
            for esempio in esempi:
                decisioni = motore.trova(esempio, "utente")
                proprie = [d for d in decisioni if d[2] is regola_]
                if atteso == "si" and not proprie:
                    altra = next((d[2].nome for d in decisioni), "")
                    problemi.append({"regola": regola_.nome, "numero": regola_.posizione + 1, "esempio": esempio[:200],
                                     "atteso": "si", "deciso_da": altra})
                elif atteso == "no" and proprie:
                    problemi.append({"regola": regola_.nome, "numero": regola_.posizione + 1, "esempio": esempio[:200],
                                     "atteso": "no", "preso": esempio[proprie[0][0]:proprie[0][1]][:100]})
    return problemi


def testi_di_prova(regola_):
    # testi costruiti per far lavorare a vuoto un'espressione: lunghe file dei caratteri che usa, con e senza un finale che la fa fallire
    caratteri = set("a1A -./_@:")
    for valore in regola_.dati["valori"]:
        caratteri.update(c for c in valore if c.isalnum() or c in " -./_@:#,;")
    caratteri.discard("\\")
    for carattere in sorted(caratteri):
        yield carattere * 4000
        yield carattere * 4000 + "!"
        yield (carattere + " ") * 2000
    yield "a1" * 2000 + "!"
    yield "aA1-" * 1000 + "\x00"
    yield " ".join(regola_.dati["valori"])[:4000] * 3
    yield "".join(sorted(caratteri)) * 200


def verifica_resistenza(impostazioni, avviso=None):
    """Mette alla prova ogni regola scritta a mano (anche spenta): una che impiega troppo su testi costruiti apposta è rifiutata."""
    impostazioni = normalizza_impostazioni(impostazioni)
    problemi = []
    for posizione, dati in enumerate(impostazioni["anonimizzazione"]["regole"]):
        if dati["tipo"] == "rilevatore":
            continue
        regola_ = RegolaCompilata(dati, posizione)
        if avviso is not None:
            avviso(posizione)
        inizio = time.monotonic()
        for testo in testi_di_prova(regola_):
            for tratto in regola_.tratti(testo):
                regola_.accetta(testo, *tratto)
            if time.monotonic() - inizio > LIMITE_RESISTENZA:
                problemi.append({"regola": dati["nome"], "numero": posizione + 1, "problema": "lenta"})
                break
    return problemi


def esegui_a_parte(modo, dati, tempo_massimo):
    """Esegue il motore in un processo nuovo con un tempo massimo: un'espressione scritta male ferma solo quel processo.

    Restituisce (risultato, None) oppure (None, problema) dove problema è "tempo:<numero regola>" o "errore"."""
    import subprocess
    try:
        processo = subprocess.run([sys.executable, "-I", "-S", os.path.abspath(__file__), f"--{modo}"],
                                  input=json.dumps(dati).encode("ascii"), capture_output=True, timeout=tempo_massimo,
                                  env={"LANG": "C.UTF-8"})
    except subprocess.TimeoutExpired as scaduto:
        avvisi = (scaduto.stderr or b"").split(b"\n")
        ultimo = next((a for a in reversed(avvisi) if a.strip().isdigit()), b"")
        return None, f"tempo:{int(ultimo) + 1 if ultimo else 0}"
    except OSError:
        return None, "errore"
    if processo.returncode != 0:
        return None, "errore"
    try:
        return json.loads(processo.stdout), None
    except ValueError:
        return None, "errore"


def principale_a_parte(modo):
    # un processo per un lavoro: legge JSON da stdin, scrive JSON su stdout, il numero della regola al lavoro su stderr
    def avviso(posizione):
        os.write(2, f"{posizione}\n".encode())

    dati = json.loads(sys.stdin.buffer.read() or b"{}")
    if modo == "esamina":
        risultato = esamina(dati.get("impostazioni"), dati.get("percorso", ""), dati.get("dati") or {},
                            dati.get("nota") or "", dati.get("ridotta") is True, avviso)
    elif modo == "anteprima":
        risultato = anteprima(dati.get("impostazioni"), str(dati.get("testo") or ""), dati.get("traccia") is True, avviso)
    elif modo == "verifica":
        risultato = {"problemi": verifica_resistenza(dati.get("impostazioni"), avviso)}
        if not risultato["problemi"]:
            risultato["problemi"] = verifica_esempi(dati.get("impostazioni"))
    else:
        return 2
    sys.stdout.buffer.write(json.dumps(risultato, ensure_ascii=True).encode("ascii"))
    return 0


# ---------------------------------------------------------------- lasciapassare: anonimizzazione spenta dalla chat

INVISIBILI = "\u200b\u200c\u200d\u2060"
INIZIO_SEGNO, FINE_SEGNO = "\u2063", "\u2064"
SEGNO = re.compile(INIZIO_SEGNO + "([" + INVISIBILI + "]{8,400})" + FINE_SEGNO)


def crea_lasciapassare(chiave, utente, adesso=None, durata=DURATA_LASCIAPASSARE):
    """Segno invisibile da attaccare al messaggio: scadenza e utente firmati con la chiave condivisa tra servizio e Guardrail."""
    scadenza = int((adesso or time.time()) + durata)
    utente = re.sub(r"[^A-Za-z0-9_-]", "", str(utente))[:40] or "-"
    contenuto = f"{scadenza}:{utente}"
    firma = hmac.new(chiave.encode(), contenuto.encode(), hashlib.sha256).hexdigest()[:24]
    esadecimale = f"{contenuto}:{firma}".encode().hex()
    return INIZIO_SEGNO + "".join(INVISIBILI[int(c, 16) >> 2] + INVISIBILI[int(c, 16) & 3] for c in esadecimale) + FINE_SEGNO


def leggi_lasciapassare(chiave, testo, adesso=None):
    """L'utente del lasciapassare valido più recente nel testo, oppure None (assente, scaduto o con firma sbagliata)."""
    if not isinstance(testo, str) or INIZIO_SEGNO not in testo or not chiave:
        return None
    for m in reversed(list(SEGNO.finditer(testo))):
        simboli = m.group(1)
        if len(simboli) % 2:
            continue
        try:
            esadecimale = "".join(format((INVISIBILI.index(a) << 2) | INVISIBILI.index(b), "x")
                                  for a, b in zip(simboli[0::2], simboli[1::2]))
            scadenza, utente, firma = bytes.fromhex(esadecimale).decode().split(":")
            attesa = hmac.new(chiave.encode(), f"{scadenza}:{utente}".encode(), hashlib.sha256).hexdigest()[:24]
            if hmac.compare_digest(firma, attesa) and int(scadenza) >= (adesso or time.time()):
                return utente
        except (ValueError, UnicodeDecodeError):
            continue
    return None


def togli_lasciapassare(testo):
    if isinstance(testo, str) and INIZIO_SEGNO in testo:
        return SEGNO.sub("", testo)
    return testo


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1].startswith("--"):
        sys.exit(principale_a_parte(sys.argv[1][2:]))
    sys.exit(2)
