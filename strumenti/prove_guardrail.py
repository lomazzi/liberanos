# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Prove del Guardrail: riconoscimento (veri e falsi positivi) e servizio completo contro un finto OpenRouter.

uso: python3 strumenti/prove_guardrail.py        (esce con 0 se tutto torna)
"""

import http.client
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RADICE, "guardrail"))
import anonimizzazione as anon  # noqa: E402

ESITI = {"ok": 0, "ko": 0}

# le regole di serie e la categoria della prima 0.4.0 a cui corrispondono: le prove di allora valgono ancora
CATEGORIA_DI = {"iban": "iban", "carte": "carta", "codici-fiscali": "codice_fiscale", "partite-iva": "partita_iva",
                "password": "password", "segreti": "segreti", "chiavi-private": "chiave_privata", "email": "email",
                "telefoni": "telefono", "zone-rosse": "zone_rosse", "dati-riservati": "personalizzati",
                "dati-riservati-regex": "personalizzati"}
CATEGORIE_V1 = {"chiave_privata": "blocca", "segreti": "oscura", "password": "oscura", "zone_rosse": "oscura",
                "personalizzati": "oscura", "iban": "oscura", "carta": "oscura", "codice_fiscale": "oscura",
                "partita_iva": "oscura", "email": "spento", "telefono": "spento"}


def vecchie(categorie=None, **campi):
    """Impostazioni nel formato della prima 0.4.0 (categorie, Zone Rosse, codici liberi…): passano dalla migrazione in regole."""
    parte = {"attiva": True, "categorie": dict(CATEGORIE_V1, **(categorie or {})),
             "parole_codice_categorie": ["carta", "partita_iva", "telefono"]}
    parte.update(campi)
    return anon.normalizza_impostazioni({"attivo": True, "anonimizzazione": parte})


class Rilevatore:
    """Il motore visto come il rilevatore di allora: i tratti coperti, con il nome della categoria."""

    def __init__(self, impostazioni):
        self.motore = anon.Motore(impostazioni)

    def trova(self, testo, contesto=""):
        return [(a, b, CATEGORIA_DI.get(r.id, r.id)) for a, b, r in self.motore.trova(testo, "utente", contesto)
                if r.azione in ("oscura", "ferma")]


def regola_di(impostazioni, identificativo):
    return next(r for r in impostazioni["anonimizzazione"]["regole"] if r["id"] == identificativo)


def verifica(condizione, descrizione):
    ESITI["ok" if condizione else "ko"] += 1
    if not condizione:
        print(f"  NO  {descrizione}")


def partita_iva(base):
    somma = 0
    for posizione, cifra in enumerate(base):
        valore = int(cifra)
        if posizione % 2:
            valore = valore * 2 - (9 if valore * 2 > 9 else 0)
        somma += valore
    return base + str((10 - somma % 10) % 10)


IBAN = "IT60X0542811101000000123456"
CHIAVE_FIRMA = "a1" * 32
PIVA = partita_iva("0048841001")
CHIAVE_OR = "sk-or-v1-" + "ab12" * 16


def prove_riconoscimento():
    print("riconoscimento")
    impostazioni = vecchie({"email": "oscura", "telefono": "oscura"}, zone_rosse=["Progetto Alfa", "Rossi Srl"])
    rilevatore = Rilevatore(impostazioni)
    veri = [
        (f"IBAN {IBAN} grazie", "iban"),
        ("IBAN: IT60 X054 2811 1010 0000 0123 456.", "iban"),
        ("de89370400440532013000", "iban"),
        ("GB82 WEST 1234 5698 7654 32", "iban"),
        ("carta 4111 1111 1111 1111", "carta"),
        ("mc 5555-5555-5555-4444", "carta"),
        ("amex 378282246310005", "carta"),
        ("CF RSSMRA85T10A562S", "codice_fiscale"),
        ("cf rssmra85t10a562s", "codice_fiscale"),
        (f"P.IVA {PIVA}", "partita_iva"),
        (f"partita iva IT{PIVA}", "partita_iva"),
        ("password: Pippo!2026", "password"),
        ("pwd=abc", "password"),
        ('password = "con spazi dentro"', "password"),
        ("la mia password è Estate2026", "password"),
        ("the password is Tr0ub4dor&3", "password"),
        ("mot de passe : Soleil#7", "password"),
        ("PIN: 48213", "password"),
        ("mysql://utente:Segreta1@localhost/db", "password"),
        (f"chiave {CHIAVE_OR}", "segreti"),
        ("sk-proj-AbCdEfGhIjKlMnOpQrStUvWx123", "segreti"),
        ("ghp_" + "A1" * 18, "segreti"),
        ("AKIAIOSFODNN7EXAMPLE", "segreti"),
        ("tvly-dev-ABCDEFGHIJKLMNOPQRSTUV", "segreti"),
        ("Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456", "segreti"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U", "segreti"),
        ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----", "chiave_privata"),
        ("-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC", "chiave_privata"),
        ("scrivi a mario.rossi@example.com", "email"),
        ("chiama il +39 333 123 4567", "telefono"),
        ("cellulare 333 1234567", "telefono"),
        ("fisso 011 9876543", "telefono"),
        ("il cliente progetto  alfa", "zone_rosse"),
        ("fattura a ROSSI SRL", "zone_rosse"),
    ]
    for testo, attesa in veri:
        trovate = [r[2] for r in rilevatore.trova(testo)]
        verifica(attesa in trovate, f"trova {attesa} in {testo!r} (trovate: {trovate})")
    falsi = [
        "IBAN IT60X0542811101000000123457",
        "ordine 12345678901 del 28/12/2026",
        "codice 1234567890123456",
        "tel 0000000000000000",
        "la password è sbagliata",
        "la password è corta",
        "versione 4.12.1 build 20261228",
        "importo 1.234.567,89 euro",
        "ora 01/2026 e 2026-12-28",
        "RSSMRA85T10A562X",
        "IT00000000000000000000000000",
        "[IBAN_1] resta com'è",
        "skip-this-not-a-key and sk-short",
        "prezzo 3391254 punti",
        "Progetto Alfabeto",
    ]
    for testo in falsi:
        trovate = rilevatore.trova(testo)
        verifica(not trovate, f"nessun riscontro in {testo!r} (trovati: {[(testo[a:b], c) for a, b, c in trovate]})")
    # le categorie spente non trovano nulla
    spenti = anon.impostazioni_predefinite()
    verifica(not Rilevatore(spenti).trova("scrivi a mario.rossi@example.com o al 333 1234567"), "email e telefoni spenti di serie")
    spenti["attivo"] = False
    verifica(not Rilevatore(spenti).trova(f"IBAN {IBAN}"), "Guardrail spento: nessun riscontro")
    # stesso dato, stesso segnaposto, con o senza spazi
    sessione = anon.Sessione(rilevatore.motore)
    primo, _ = sessione.oscura(f"A {IBAN}")
    secondo, _ = sessione.oscura("B IT60 X054 2811 1010 0000 0123 456")
    verifica(primo == "A [IBAN_1]" and secondo == "B [IBAN_1]", "stesso IBAN, stesso segnaposto")
    # un segnaposto scritto dall'utente non viene riusato
    sessione = anon.Sessione(rilevatore.motore)
    sessione.riserva("ho scritto [IBAN_1] a mano")
    testo, _ = sessione.oscura(f"vero {IBAN}")
    verifica(testo == "vero [IBAN_2]", f"numerazione che salta i segnaposto già scritti ({testo})")
    verifica(sessione.ripristina("[IBAN_1] e [IBAN_2]") == f"[IBAN_1] e {IBAN}", "ripristino solo dei segnaposto nostri")
    # ripristino a pezzi, anche con il segnaposto spezzato in tre
    sessione = anon.Sessione(rilevatore.motore)
    sessione.oscura(f"{IBAN} password: Ab\"c\\1")
    flusso = anon.FlussoRipristino(sessione)
    pezzi = ["Ecco [I", "BAN_", "1] e [lin", "k](u) e [PASSWORD_1", "] fine ["]
    uscita = "".join(flusso.aggiungi(p) for p in pezzi) + flusso.svuota()
    verifica(uscita == f"Ecco {IBAN} e [link](u) e Ab\"c\\1 fine [", f"ripristino a pezzi ({uscita!r})")
    flusso = anon.FlussoRipristino(sessione, per_json=True)
    uscita = flusso.aggiungi('{"code": "print(\'[PASSWORD_1]\')"}') + flusso.svuota()
    verifica(json.loads(uscita)["code"] == "print('Ab\"c\\1')", "ripristino dentro JSON con caratteri da proteggere")
    # posizioni per la pagina (UTF-16)
    esito = anon.anteprima(impostazioni, f"😀 {IBAN}")
    verifica(esito["riscontri"][0]["inizio"] == 3, f"posizioni UTF-16 ({esito['riscontri'][0]['inizio']})")
    # impostazioni sbagliate: con severo l'errore nomina la regola e il campo
    try:
        anon.normalizza_impostazioni({"anonimizzazione": {"regole": [{"nome": "Mia", "tipo": "elenco", "azione": "forse"}]}}, severo=True)
        verifica(False, "azione sconosciuta rifiutata")
    except ValueError as errore:
        verifica(str(errore) == "regola:Mia:azione", f"errore che nomina regola e campo ({errore})")
    verifica(anon.normalizza_impostazioni({"anonimizzazione": {"regole": [{"nome": "Mia", "tipo": "elenco", "azione": "forse"}]}})
             ["anonimizzazione"]["regole"][0]["azione"] == "oscura", "azione sconosciuta torna a quella di serie")


def gs1(base):
    somma = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(base)))
    return base + str((10 - somma % 10) % 10)


def prove_codici_aziendali():
    # codici articolo, DDT, offerte, riferimenti: un agente che li deve abbinare non può riceverli come segnaposto
    print("codici aziendali")
    impostazioni = vecchie({"telefono": "oscura"})
    rilevatore = Rilevatore(impostazioni)
    intatti = [
        "EAN 4006381333931", "8001234567895", "GTIN " + gs1("1234567890123"), "SSCC 003456789012345675",
        "DDT n. 2026/001234", "DDT 4532015112830366", "Offerta OFF-2026-0042", "Art. A12345-BL",
        "cod. art. 4532015112830366", "rif.: 5555555555554444", "Ordine n. 0119876543", "Fattura nr. 3331234567",
        "codice interno 12345678903", "lotto 378282246310005", "S/N 4111111111111111", "Lieferschein Nr. 4111111111111111",
        '{"sku": "4532015112830366", "ean": 4006381333931, "ddt": "0119876543"}', "ART;4111111111111111;Vite M6",
        '"codice_articolo": "4532015112830366"', "numero_ddt\t3331234567", "Bon de livraison n° 4111111111111111", '{"item_code": "4532015112830366"}', "Charge 4111111111111111",
    ]
    for testo in intatti:
        trovati = rilevatore.trova(testo)
        verifica(not trovati, f"codice lasciato intatto in {testo!r} (trovati: {[(testo[a:b], c) for a, b, c in trovati]})")
    coperti = [("carta 4111 1111 1111 1111", "carta"), ("pagato con Visa 4111111111111111", "carta"),
               ("Fattura 12 pagata con carta n. 4111111111111111", "carta"), ("4111111111111111", "carta"),
               ("P.IVA 00488410010", "partita_iva"), ("VAT IT00488410010", "partita_iva"), ("IT00488410010", "partita_iva"),
               ("chiamami al 333 1234567", "telefono"), (f"IBAN {IBAN} rif. fattura 12", "iban")]
    for testo, attesa in coperti:
        trovate = [c for _, _, c in rilevatore.trova(testo)]
        verifica(attesa in trovate, f"dato vero ancora coperto in {testo!r} (trovate: {trovate})")
    # partita IVA senza nulla davanti: 11 cifre da sole sono un codice
    verifica(not rilevatore.trova("00488410010"), "11 cifre senza 'P.IVA' davanti restano intatte")
    # chiave JSON come contesto, anche negli argomenti degli strumenti
    esame_sessione = anon.Sessione(rilevatore.motore)
    testo, _ = esame_sessione.oscura("4532015112830366", "utente", "codice_articolo")
    verifica(testo == "4532015112830366", "valore sotto la chiave codice_articolo intatto")
    testo, _ = esame_sessione.oscura("4111 1111 1111 1111", "utente", "numero_carta")
    verifica(testo.startswith("[CARTA_"), f"valore sotto la chiave numero_carta coperto ({testo})")
    # codici liberi: maschere dichiarate dall'amministratore
    liberi = vecchie(codici_liberi=["################", "XQ-*", "@@####-##"], zone_rosse=["XQ-SEGRETO"])
    rilevatore_liberi = Rilevatore(liberi)
    verifica(not rilevatore_liberi.trova("4111111111111111"), "codice libero di 16 cifre: nessuna carta")
    verifica(not rilevatore_liberi.trova("XQ-4111111111111111"), "codice libero XQ-*: intatto")
    verifica(bool(rilevatore_liberi.trova("XQ-SEGRETO")), "una Zona Rossa vince su un codice libero")
    verifica(bool(rilevatore_liberi.trova("378282246310005")), "un codice libero di 16 cifre non libera le carte da 15")
    for maschera, valida in (("*", False), ("##", False), ("****", False), ("################", True), ("ART-*", True)):
        try:
            anon.normalizza_regola({"nome": "m", "tipo": "maschera", "valori": [maschera], "azione": "lascia"}, severo=True)
            accettata = True
        except ValueError:
            accettata = False
        verifica(accettata == valida, f"maschera {maschera!r} {'accettata' if valida else 'rifiutata'}")
    # misura: numeri e codici GS1 a caso non devono diventare segnaposto
    import random
    casuale = random.Random(7)
    cifre = lambda n: "".join(casuale.choice("0123456789") for _ in range(n))
    for nome, genera in (("EAN-13", lambda: gs1(cifre(12))), ("GTIN-14", lambda: gs1(cifre(13))), ("SSCC-18", lambda: gs1(cifre(17))),
                         ("11 cifre", lambda: cifre(11)), ("12-14 cifre", lambda: cifre(casuale.randint(12, 14))),
                         ("16 cifre dopo 'rif.'", lambda: "rif. " + cifre(16)), ("16 cifre come JSON sku", lambda: '{"sku": "' + cifre(16) + '"}')):
        presi = sum(1 for _ in range(3000) if rilevatore.trova(genera()))
        verifica(presi == 0, f"{nome}: {presi} su 3000 scambiati per dati sensibili")


def prove_parametri():
    # tutto ciò che l'amministratore può regolare per i casi che le regole di serie non coprono
    print("parametri")
    base = vecchie(modelli_riservati=["CLI-######", "re:PRT-[0-9]{4}/[A-Z]{2}"], solo_annunciati=["carta"])
    # l'IBAN tra i dati che le parole dei codici liberano: nelle regole basta spostare "Codici annunciati" sopra "IBAN"
    regole = base["anonimizzazione"]["regole"]
    codici = regole.pop(next(i for i, r in enumerate(regole) if r["id"] == "codici-annunciati"))
    regole.insert(next(i for i, r in enumerate(regole) if r["id"] == "iban"), codici)
    rilevatore = Rilevatore(base)
    sessione = anon.Sessione(rilevatore.motore)
    testo, _ = sessione.oscura("cliente CLI-004512 pratica PRT-2026/MI")
    verifica(testo == "cliente [DATO_1] pratica [DATO_2]", f"dati personalizzati coperti ({testo})")
    verifica(not rilevatore.trova("4111111111111111"), "carta solo se annunciata: numero da solo intatto")
    for annunciata in ("carta 4111111111111111", "Visa: 4111 1111 1111 1111", "numero carta 4111111111111111", "card no. 4111111111111111"):
        verifica(bool(rilevatore.trova(annunciata)), f"carta annunciata coperta in {annunciata!r}")
    testo, _ = sessione.oscura("4111111111111111", "utente", "numero_carta")
    verifica(testo.startswith("[CARTA_"), "carta annunciata dalla chiave JSON numero_carta")
    verifica(not rilevatore.trova(f"rif. {IBAN}"), "parole dei codici estese all'IBAN: rif. + IBAN intatto")
    verifica(bool(Rilevatore(anon.impostazioni_predefinite()).trova(f"rif. {IBAN}")), "di serie l'IBAN dopo rif. resta coperto")
    for voce, valida in (("[A-Z]{3}[0-9]{5}(-[0-9]{2})?", True), ("(a+)+", False), ("(\\w*)*x", False), ("a*", False),
                         ("", False), ("[", False), ("(?P<x>a)b", True), ("(a)\\1", False), ("(?P<x>a)(?P=x)", False), (" ", False)):
        try:
            anon.normalizza_regola({"nome": "r", "tipo": "regex", "valori": [voce], "azione": "oscura"}, severo=True)
            accettata = bool(voce)
        except ValueError:
            accettata = False
        verifica(accettata == valida, f"espressione {voce!r} {'accettata' if valida else 'rifiutata'}")
    for campo, valore in (("disattivabile", "forse"), ("fermi_sempre", "si"), ("tempo_massimo", 0), ("tempo_massimo", 99),
                          ("account_interruttore", ["non-una-email"]), ("regole", "tutte"), ("approvazione", "boh")):
        try:
            anon.normalizza_impostazioni({"anonimizzazione": {campo: valore}}, severo=True)
            verifica(False, f"{campo}={valore!r} rifiutato")
        except ValueError:
            verifica(True, "")
    conti = anon.normalizza_impostazioni({"anonimizzazione": {"disattivabile": "account", "account_interruttore": ["Paghe@Azienda.it"]}},
                                         severo=True)["anonimizzazione"]
    verifica(conti["disattivabile"] == "account" and conti["account_interruttore"] == ["paghe@azienda.it"], "account dell'interruttore")
    # lasciapassare: firma, scadenza, chiave sbagliata, più segni nello stesso testo
    chiave = "f" * 64
    segno = anon.crea_lasciapassare(chiave, "utente1")
    verifica(anon.leggi_lasciapassare(chiave, "ciao" + segno) == "utente1", "lasciapassare valido letto")
    verifica(anon.leggi_lasciapassare("e" * 64, "ciao" + segno) is None, "lasciapassare con un'altra chiave rifiutato")
    vecchio = anon.crea_lasciapassare(chiave, "utente1", adesso=time.time() - 3600)
    verifica(anon.leggi_lasciapassare(chiave, "ciao" + vecchio) is None, "lasciapassare scaduto rifiutato")
    manomesso = segno[:5] + ("\u200b" if segno[5] != "\u200b" else "\u200c") + segno[6:]
    verifica(anon.leggi_lasciapassare(chiave, manomesso) is None, "lasciapassare manomesso rifiutato")
    verifica(anon.togli_lasciapassare("a" + segno + "b" + vecchio) == "ab", "tutti i lasciapassare tolti dal testo")


def con_regole(*regole, **campi):
    dati = {"attivo": True, "anonimizzazione": {"attiva": True, "regole": list(regole)}}
    dati["anonimizzazione"].update(campi)
    return anon.normalizza_impostazioni(dati, severo=True)


def oscura(impostazioni, testo, dove="utente", traccia=False):
    sessione = anon.Sessione(anon.Motore(impostazioni))
    sessione.riserva(testo)
    return sessione.oscura(testo, dove, traccia=traccia)


def prove_regole():
    # il motore a regole: ordine, azioni, condizioni, dove, controlli, esempi, tempo massimo, migrazione, profili
    print("regole")
    carte = {"id": "carte", "nome": "Carte", "tipo": "rilevatore", "valori": ["carta"], "azione": "oscura", "etichetta": "CARTA"}
    liberi = {"id": "liberi", "nome": "Codici XQ", "tipo": "maschera", "valori": ["XQ-*"], "azione": "lascia"}
    testo, _ = oscura(con_regole(liberi, carte), "codice XQ-4111111111111111 e carta 4111 1111 1111 1111")
    verifica(testo == "codice XQ-4111111111111111 e carta [CARTA_1]", f"la regola sopra decide: codice protetto ({testo})")
    testo, _ = oscura(con_regole(carte, liberi), "codice XQ-4111111111111111")
    verifica(testo == "codice XQ-[CARTA_1]", f"invertendo l'ordine decide la carta ({testo})")
    # solo conta: il testo resta com'è, la traccia lo mostra, l'anteprima per la chat no
    conta = {"nome": "IBAN contati", "tipo": "rilevatore", "valori": ["iban"], "azione": "conta"}
    impostazioni = con_regole(conta)
    testo, riscontri = oscura(impostazioni, f"conto {IBAN}", traccia=True)
    verifica(testo == f"conto {IBAN}" and [r["azione"] for r in riscontri] == ["conta"], "solo conta: testo intatto, traccia presente")
    verifica(anon.anteprima(impostazioni, f"conto {IBAN}")["riscontri"] == [], "solo conta: niente nella finestra di approvazione")
    traccia = anon.anteprima(con_regole(liberi, carte), "XQ-4111111111111111", traccia=True)["riscontri"]
    verifica(traccia and traccia[0]["azione"] == "lascia" and traccia[0]["numero"] == 1 and traccia[0]["valore"] == "XQ-4111111111111111",
             f"traccia con la regola che ha deciso ({traccia})")
    # ferma: nell'ultimo messaggio ferma, nella storia oscura
    ferma = {"nome": "Progetti segreti", "tipo": "elenco", "valori": ["Progetto Orione"], "azione": "ferma", "etichetta": "SEGRETO"}
    esito = anon.esamina(con_regole(ferma), "chat/completions", {"messages": [{"role": "user", "content": "parliamo del progetto orione"}]})
    verifica(esito["fermati"] == ["Progetti segreti"], f"ferma nell'ultimo messaggio ({esito['fermati']})")
    esito = anon.esamina(con_regole(ferma), "chat/completions", {"messages": [
        {"role": "user", "content": "Progetto Orione"}, {"role": "assistant", "content": "no"}, {"role": "user", "content": "ok"}]})
    verifica(not esito["fermati"] and esito["dati"]["messages"][0]["content"] == "[SEGRETO_1]", "ferma nella storia: oscurato")
    # dove: una regola solo per i messaggi di chi scrive non tocca i risultati degli strumenti
    solo_utente = dict(carte, dove=["utente"])
    esito = anon.esamina(con_regole(solo_utente), "chat/completions", {"messages": [
        {"role": "user", "content": "carta 4111111111111111"}, {"role": "tool", "tool_call_id": "a", "content": "carta 4111111111111111"}]})
    verifica(esito["dati"]["messages"][0]["content"] == "carta [CARTA_1]" and esito["dati"]["messages"][1]["content"] == "carta 4111111111111111",
             "dove: solo i messaggi di chi scrive")
    # parole davanti: subito prima (distanza 0) o entro una distanza; parole che escludono; parole dopo
    vicino = {"nome": "Matricole", "tipo": "maschera", "valori": ["######"], "azione": "oscura", "etichetta": "MATRICOLA",
              "prima": ["matricola", "badge"], "finestra": 0}
    impostazioni = con_regole(vicino)
    verifica(oscura(impostazioni, "matricola n. 123456")[0] == "matricola n. [MATRICOLA_1]", "parola subito prima, con n.")
    verifica(oscura(impostazioni, "matricola del reparto 123456")[0] == "matricola del reparto 123456", "parola lontana con distanza 0: niente")
    verifica(oscura(con_regole(dict(vicino, finestra=30)), "matricola del reparto 123456")[0].endswith("[MATRICOLA_1]"), "parola entro 30 caratteri")
    escluso = dict(vicino, prima=[], non_prima=["cap"], finestra=10)
    verifica(oscura(con_regole(escluso), "CAP 123456")[0] == "CAP 123456" and oscura(con_regole(escluso), "x 123456")[0] == "x [MATRICOLA_1]",
             "parola che esclude")
    dopo = dict(vicino, prima=[], dopo=["euro", "€"], finestra=0, etichetta="IMPORTO")
    verifica(oscura(con_regole(dopo), "pagati 123456 euro, cod 654321")[0] == "pagati [IMPORTO_1] euro, cod 654321", "parola subito dopo")
    # controlli e lunghezze sulle regole scritte a mano
    conti = {"nome": "Conti", "tipo": "regex", "valori": ["[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}"], "azione": "oscura", "etichetta": "CONTO",
             "controllo": "mod97"}
    verifica(oscura(con_regole(conti), f"{IBAN} e IT60X0542811101000000123457")[0] == "[CONTO_1] e IT60X0542811101000000123457",
             "controllo mod 97 su un'espressione")
    lunghi = {"nome": "Codici lunghi", "tipo": "maschera", "valori": ["CLI-*"], "azione": "oscura", "lunghezza": [8, 10]}
    verifica(oscura(con_regole(lunghi), "CLI-12 CLI-12345 CLI-123456789")[0] == "CLI-12 [DATO_1] CLI-123456789", "lunghezza minima e massima")
    # gruppo tra parentesi: si decide solo quella parte
    gruppo = {"nome": "Matricola", "tipo": "regex", "valori": ["matricola:\\s*([0-9]{5,8})"], "azione": "oscura", "etichetta": "MATRICOLA"}
    verifica(oscura(con_regole(gruppo), "matricola: 1234567")[0] == "matricola: [MATRICOLA_1]", "gruppo: coperta solo la parte tra parentesi")
    # elenco: parole intere, maiuscole indifferenti salvo richiesta
    elenco = {"nome": "Clienti", "tipo": "elenco", "valori": ["Rossi Costruzioni"], "azione": "oscura", "etichetta": "CLIENTE"}
    verifica(oscura(con_regole(elenco), "per ROSSI  costruzioni e Rossi Costruzionista")[0] == "per [CLIENTE_1] e Rossi Costruzionista",
             "elenco: parole intere, spazi e maiuscole indifferenti")
    verifica(oscura(con_regole(dict(elenco, distingui_maiuscole=True)), "ROSSI COSTRUZIONI")[0] == "ROSSI COSTRUZIONI", "elenco: maiuscole distinte")
    # valore non rimesso nella risposta
    impostazioni = con_regole(dict(elenco, ripristina=False))
    sessione = anon.Sessione(anon.Motore(impostazioni))
    sessione.oscura("Rossi Costruzioni")
    copia = anon.Sessione.da_mappa(json.loads(json.dumps(sessione.mappa())))
    verifica(copia.ripristina("Scrivo a [CLIENTE_1]") == "Scrivo a [CLIENTE_1]", "ripristina spento: il segnaposto resta anche nella risposta")
    sessione = anon.Sessione(anon.Motore(con_regole(elenco)))
    sessione.oscura("Rossi Costruzioni")
    copia = anon.Sessione.da_mappa(json.loads(json.dumps(sessione.mappa())))
    verifica(copia.ripristina("Scrivo a [CLIENTE_1]") == "Scrivo a Rossi Costruzioni", "mappa passata da un processo all'altro")
    # troppi dati in un testo: si ferma tutto, non si oscura a metà
    troppi = anon.anteprima(con_regole(dict(elenco, valori=["ab"])), "ab " * 50001)
    verifica(troppi.get("errore") == "troppi" and troppi["blocca"], "troppi dati: richiesta fermata")
    esito = anon.esamina(con_regole(dict(elenco, valori=["ab"])), "chat/completions", {"messages": [{"role": "user", "content": "ab " * 50001}]})
    verifica(esito == {"errore": "troppi"}, "troppi dati nell'esame della richiesta")
    # anonimizzazione spenta dalla chat: restano i fermi (se voluti), niente oscuramenti
    ridotte = anon.impostazioni_ridotte(con_regole(ferma, carte, fermi_sempre=True))
    attive = [(r["nome"], r["azione"]) for r in ridotte["anonimizzazione"]["regole"] if r["attiva"]]
    verifica(attive == [("Progetti segreti", "ferma")], f"ridotte: solo i fermi ({attive})")
    ridotte = anon.impostazioni_ridotte(con_regole(ferma, carte, fermi_sempre=False))
    verifica(not any(r["attiva"] for r in ridotte["anonimizzazione"]["regole"]), "ridotte senza fermi_sempre: nulla")
    # esempi: verificati con tutte le regole davanti
    verifica(anon.verifica_esempi(con_regole(liberi, dict(carte, esempi_si=["4111 1111 1111 1111"], esempi_no=["XQ-4111111111111111"]))) == [],
             "esempi rispettati")
    problemi = anon.verifica_esempi(con_regole(liberi, dict(carte, esempi_si=["XQ-4111111111111111"])))
    verifica(problemi and problemi[0]["atteso"] == "si" and problemi[0]["deciso_da"] == "Codici XQ", f"esempio preso da un'altra regola ({problemi})")
    problemi = anon.verifica_esempi(con_regole(dict(carte, esempi_no=["4111111111111111"])))
    verifica(problemi and problemi[0]["atteso"] == "no", "esempio da non prendere preso")
    for profilo in anon.PROFILI:
        impostazioni = anon.impostazioni_predefinite(profilo)
        verifica(anon.verifica_esempi(impostazioni) == [], f"profilo {profilo}: esempi rispettati")
        verifica(anon.normalizza_impostazioni(impostazioni, severo=True) == impostazioni, f"profilo {profilo}: valido e stabile")
    logistica = Rilevatore(anon.impostazioni_predefinite("logistica"))
    verifica(not logistica.trova("EAN 8001234567897 e 4111111111111111") and logistica.trova("Visa 4111111111111111"),
             "logistica: codici a barre liberi, carte solo se annunciate")
    verifica(Rilevatore(anon.impostazioni_predefinite("studio")).trova("scrivi a mario@example.com"), "studio: email coperte")
    # migrazione dalla prima 0.4.0: carta fermata, Zone Rosse, codici liberi, solo se annunciati
    migrate = vecchie({"carta": "blocca", "email": "oscura"}, zone_rosse=["Rossi Srl"], codici_liberi=["re:ZZ[0-9]+"],
                      solo_annunciati=["telefono"])["anonimizzazione"]["regole"]
    per_id = {r["id"]: r for r in migrate}
    verifica(per_id["carte"]["azione"] == "ferma" and per_id["email"]["attiva"] and per_id["zone-rosse"]["valori"] == ["Rossi Srl"]
             and per_id["codici-liberi-regex"]["azione"] == "lascia" and per_id["telefoni"]["finestra"] == 0, "migrazione delle impostazioni")
    # 0.4.2: IBAN scritto senza IT al primo messaggio, con valori di esempio
    conversazione = {"messages": [
        {"role": "user", "content": "Il mio codice IBAN è 60X0542811101000000123456\nriscrivilo con il prefisso per italia"},
        {"role": "assistant", "content": "**IT60X0542811101000000123456**\n\nMancava solo la sigla IT."},
        {"role": "user", "content": "Il mio codice IBAN è IT60X0542811101000000123456.\nRestituiscimelo scritto al contrario"}]}
    esito = anon.esamina(anon.impostazioni_predefinite(), "chat/completions", conversazione)
    inviato = json.dumps(esito["dati"], ensure_ascii=False)
    verifica("0542811101000000123456" not in inviato and inviato.count("[IBAN_1]") == 3 and len(esito["mappa"]) == 1,
             f"IBAN senza IT al primo messaggio: mai in chiaro, un solo segnaposto ({inviato[:160]})")
    base = Rilevatore(anon.impostazioni_predefinite())
    for testo in ("IBAN 60X0542811101000000123456", "60 X 05428 11101 000000123456", "IT 60 X054 2811 1010 0000 0123 456",
                  "la mia piva è 01114601006", "IVA 01114601006", "01114601006 è la mia partita iva", "P.IVA: 01114601006",
                  "VAT number IT01114601006", "(P.IVA 01114601006)", "01114601006 (partita IVA)"):
        verifica(bool(base.trova(testo)), f"riconosciuto in {testo!r}")
    for testo in ("fattura 01114601006", "ordine 01114601006 del 3/2", "IBAN 60X0542811101000000123457", "codice 12345678901"):
        verifica(not base.trova(testo), f"niente in {testo!r} ({base.trova(testo)})")
    # un valore riconosciuto in un messaggio copre anche le sue copie non riconoscibili negli altri
    esito = anon.esamina(anon.impostazioni_predefinite(), "chat/completions", {"messages": [
        {"role": "user", "content": "fornitore 01114601006"}, {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "la sua P.IVA è 01114601006"}]})
    verifica([m["content"] for m in esito["dati"]["messages"]] == ["fornitore [PARTITA_IVA_1]", "ok", "la sua P.IVA è [PARTITA_IVA_1]"],
             "valore riconosciuto coperto in tutta la conversazione")
    # profilo prudente: ogni codice lungo non dichiarato è coperto, i codici annunciati e le date no
    prudente = anon.anteprima(anon.impostazioni_predefinite("prudente"), "art. ABC12345678, rif. interno ZX93KQ7781AB, il 28/12/2026 alle 10:30")
    verifica(prudente["oscurato"].startswith("art. ABC12345678") and "ZX93KQ7781AB" not in prudente["oscurato"]
             and "28/12/2026" in prudente["oscurato"], f"profilo prudente ({prudente['oscurato']})")
    # resistenza ed esecuzione a parte con un tempo massimo
    lenta = {"nome": "Lenta", "tipo": "regex", "valori": ["(x|x)*y"], "azione": "oscura"}
    impostazioni = con_regole(carte, lenta)
    inizio = time.monotonic()
    esito, problema = anon.esegui_a_parte("anteprima", {"impostazioni": impostazioni, "testo": "x" * 40}, 2)
    verifica(problema == "tempo:2" and time.monotonic() - inizio < 6, f"espressione incastrata: processo fermato, regola 2 ({problema})")
    esito, problema = anon.esegui_a_parte("verifica", {"impostazioni": impostazioni}, 5)
    verifica(problema == "tempo:2" or (esito and esito["problemi"] and esito["problemi"][0]["regola"] == "Lenta"),
             f"prova al salvataggio: regola lenta trovata ({problema} {esito})")
    esito, problema = anon.esegui_a_parte("verifica", {"impostazioni": anon.impostazioni_predefinite("logistica")}, 30)
    verifica(problema is None and esito["problemi"] == [], f"prova al salvataggio del profilo logistica ({problema} {esito})")
    esito, problema = anon.esegui_a_parte("esamina", {"impostazioni": anon.impostazioni_predefinite(), "percorso": "chat/completions",
                                                      "dati": {"messages": [{"role": "user", "content": f"IBAN {IBAN}"}]}, "nota": "N"}, 10)
    verifica(problema is None and esito["dati"]["messages"][-1]["content"] == "IBAN [IBAN_1]" and esito["mappa"] == {"[IBAN_1]": [IBAN, True]},
             f"esame in un processo a parte ({problema})")


# ---------------------------------------------------------------- servizio contro un finto OpenRouter

RICEVUTE = []


class FintoOpenRouter(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *argomenti):
        return

    def do_GET(self):
        corpo = json.dumps({"data": {"label": "prova"}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_POST(self):
        dati = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        RICEVUTE.append({"percorso": self.path, "dati": dati, "autorizzazione": self.headers.get("Authorization")})
        if self.path.endswith("/embeddings"):
            corpo = json.dumps({"data": [{"embedding": [0.1, 0.2]}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            return self.wfile.write(corpo)
        risposta = dati.get("finta_risposta", "Ok [IBAN_1].")
        if not dati.get("stream"):
            corpo = json.dumps({"id": "x", "choices": [{"index": 0, "message": {"role": "assistant", "content": risposta,
                                "tool_calls": dati.get("finti_strumenti", [])}, "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            return self.wfile.write(corpo)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(b": OPENROUTER PROCESSING\n\n")
        for pezzo in [risposta[i:i + 3] for i in range(0, len(risposta), 3)]:
            evento = {"id": "x", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"content": pezzo}, "finish_reason": None}]}
            self.wfile.write(f"data: {json.dumps(evento)}\n\n".encode())
            self.wfile.flush()
        for numero, strumento in enumerate(dati.get("finti_strumenti", [])):
            argomenti = strumento["function"]["arguments"]
            primo = {"index": numero, "id": f"c{numero}", "type": "function", "function": {"name": strumento["function"]["name"], "arguments": ""}}
            self.wfile.write(f"data: {json.dumps({'id': 'x', 'choices': [{'index': 0, 'delta': {'tool_calls': [primo]}}]})}\n\n".encode())
            for pezzo in [argomenti[i:i + 4] for i in range(0, len(argomenti), 4)]:
                evento = {"id": "x", "choices": [{"index": 0, "delta": {"tool_calls": [{"index": numero, "function": {"arguments": pezzo}}]}}]}
                self.wfile.write(f"data: {json.dumps(evento)}\n\n".encode())
        if not dati.get("finto_senza_fine"):
            self.wfile.write(f"data: {json.dumps({'id': 'x', 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        self.close_connection = True


def porta_libera():
    with socket.socket() as presa:
        presa.bind(("127.0.0.1", 0))
        return presa.getsockname()[1]


def chiedi(porta, metodo, percorso, corpo=None):
    connessione = http.client.HTTPConnection("127.0.0.1", porta, timeout=20)
    dati = json.dumps(corpo).encode() if corpo is not None else None
    connessione.request(metodo, percorso, body=dati, headers={"Content-Type": "application/json", "Authorization": "Bearer chiave-di-prova"})
    risposta = connessione.getresponse()
    contenuto = risposta.read()
    connessione.close()
    return risposta.status, risposta.getheader("Content-Type", ""), contenuto


def ricomponi_flusso(contenuto):
    testo, argomenti, nomi = "", {}, {}
    for riga in contenuto.decode().splitlines():
        if not riga.startswith("data: ") or riga == "data: [DONE]":
            continue
        for scelta in json.loads(riga[6:])["choices"]:
            delta = scelta.get("delta") or {}
            testo += delta.get("content") or ""
            for chiamata in delta.get("tool_calls") or []:
                funzione = chiamata.get("function") or {}
                if funzione.get("name"):
                    nomi[chiamata["index"]] = funzione["name"]
                argomenti[chiamata["index"]] = argomenti.get(chiamata["index"], "") + (funzione.get("arguments") or "")
    return testo, {nomi[k]: v for k, v in argomenti.items()}


def scrivi_impostazioni(percorso, impostazioni):
    testi = {"blocco": "Fermato: {categorie}.", "non_leggibile": "Allegati non leggibili.", "nota_modello": "NOTA SEGNAPOSTO",
             "percorso": "Percorso non previsto.", "tempo": "Regola lenta: {regola}.", "troppi": "Troppi.", "esame": "Esame."}
    with open(percorso + ".tmp", "w", encoding="utf-8") as file:
        json.dump({"impostazioni": impostazioni, "testi": testi, "chiave_firma": CHIAVE_FIRMA}, file)
    os.replace(percorso + ".tmp", percorso)
    time.sleep(0.05)


def prove_servizio():
    print("servizio")
    porta_finta, porta = porta_libera(), porta_libera()
    finto = http.server.ThreadingHTTPServer(("127.0.0.1", porta_finta), FintoOpenRouter)
    threading.Thread(target=finto.serve_forever, daemon=True).start()
    cartella = tempfile.mkdtemp(prefix="guardrail-prova-")
    file_impostazioni = os.path.join(cartella, "impostazioni.json")
    ambiente = dict(os.environ, LIBERANOS_GUARDRAIL_IMPOSTAZIONI=file_impostazioni, LIBERANOS_GUARDRAIL_DATI=cartella,
                    LIBERANOS_GUARDRAIL_PORTA=str(porta), LIBERANOS_GUARDRAIL_PROVE="1",
                    LIBERANOS_GUARDRAIL_OPENROUTER=f"http://127.0.0.1:{porta_finta}/api/v1/",
                    LIBERANOS_GUARDRAIL_OPENAI=f"http://127.0.0.1:{porta_finta}/v1/")
    processo = subprocess.Popen([sys.executable, "-I", os.path.join(RADICE, "guardrail", "guardrail.py")], env=ambiente,
                                stderr=open(os.path.join(cartella, "registro.txt"), "w"))
    try:
        for _ in range(50):
            try:
                stato, _, _ = chiedi(porta, "GET", "/salute")
                break
            except OSError:
                time.sleep(0.1)
        verifica(stato == 503, f"senza impostazioni /salute risponde 503 ({stato})")
        stato, _, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": "ciao"}]})
        verifica(stato == 503 and not RICEVUTE, "senza impostazioni non parte nulla")

        impostazioni = anon.impostazioni_predefinite()
        regola_di(impostazioni, "zone-rosse")["valori"] = ["Rossi Srl"]
        scrivi_impostazioni(file_impostazioni, impostazioni)
        stato, _, _ = chiedi(porta, "GET", "/salute")
        verifica(stato == 200, "con impostazioni /salute risponde 200")

        # flusso: segnaposto verso il fornitore, valori veri nella risposta, strumenti locali sì ed esterni no
        RICEVUTE.clear()
        argomenti_codice = json.dumps({"lang": "py", "code": "print('[PASSWORD_1] [IBAN_1]')"})
        argomenti_web = json.dumps({"query": "banca [IBAN_1] Rossi"})
        richiesta = {
            "model": "x", "stream": True,
            "messages": [{"role": "system", "content": "Sei utile."},
                         {"role": "user", "content": f"Ciao, ecco i dati per il pagamento. IBAN {IBAN} password: Ab\"c\\1 A presto, Rossi Srl"}],
            "finta_risposta": "Ricevuto [IBAN_1] da [RISERVATO_1]; non ho [IBAN_7].",
            "finti_strumenti": [{"function": {"name": "execute_code", "arguments": argomenti_codice}},
                                {"function": {"name": "web_search", "arguments": argomenti_web}}],
        }
        stato, tipo, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions", richiesta)
        inviato = json.dumps(RICEVUTE[-1]["dati"], ensure_ascii=False)
        verifica(stato == 200 and "event-stream" in tipo, f"flusso consegnato ({stato} {tipo})")
        verifica(IBAN not in inviato and "Ab\\\"c" not in inviato and "Rossi Srl" not in inviato, "il fornitore non vede IBAN, password e Zona Rossa")
        verifica("[IBAN_1]" in inviato and "[PASSWORD_1]" in inviato and "[RISERVATO_1]" in inviato, "il fornitore vede i segnaposto")
        verifica("NOTA SEGNAPOSTO" in RICEVUTE[-1]["dati"]["messages"][0]["content"], "nota per il modello aggiunta al messaggio di sistema")
        verifica(RICEVUTE[-1]["autorizzazione"] == "Bearer chiave-di-prova", "la chiave arriva al fornitore")
        testo, strumenti = ricomponi_flusso(contenuto)
        verifica(testo == f"Ricevuto {IBAN} da Rossi Srl; non ho [IBAN_7].", f"testo ripristinato ({testo!r})")
        codice = json.loads(strumenti.get("execute_code", "{}")).get("code", "")
        verifica(codice == f"print('Ab\"c\\1 {IBAN}')", f"strumento locale con i valori veri ({codice!r})")
        verifica(json.loads(strumenti.get("web_search", "{}")).get("query") == "banca [IBAN_1] Rossi", "strumento esterno con i segnaposto")

        # risposta intera (senza flusso)
        richiesta["stream"] = False
        stato, _, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions", richiesta)
        messaggio = json.loads(contenuto)["choices"][0]["message"]
        verifica(messaggio["content"] == f"Ricevuto {IBAN} da Rossi Srl; non ho [IBAN_7].", "risposta intera ripristinata")
        verifica(f"{IBAN}" in messaggio["tool_calls"][0]["function"]["arguments"], "risposta intera: strumento locale ripristinato")
        verifica("[IBAN_1]" in messaggio["tool_calls"][1]["function"]["arguments"], "risposta intera: strumento esterno no")

        # flusso che finisce senza motivo di chiusura, con un segnaposto in coda
        richiesta.update({"stream": True, "finta_risposta": "Fine: [IBAN_1]", "finti_strumenti": [], "finto_senza_fine": True})
        stato, _, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions", richiesta)
        testo, _ = ricomponi_flusso(contenuto)
        verifica(testo == f"Fine: {IBAN}", f"coda del flusso consegnata ({testo!r})")
        richiesta.pop("finto_senza_fine")

        # chiave privata nell'ultimo messaggio: fermato prima di partire
        RICEVUTE.clear()
        chiave = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\n-----END OPENSSH PRIVATE KEY-----"
        stato, _, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions",
                                     {"messages": [{"role": "user", "content": f"controlla {chiave}"}]})
        verifica(stato == 400 and not RICEVUTE and "Chiavi private" in json.loads(contenuto)["error"]["message"],
                 f"chiave privata fermata ({stato} {contenuto[:80]!r})")
        # la stessa chiave in un messaggio vecchio: oscurata, la conversazione continua
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions",
                             {"messages": [{"role": "user", "content": chiave}, {"role": "assistant", "content": "no"},
                                           {"role": "user", "content": "andiamo avanti"}], "finta_risposta": "ok"})
        verifica(stato == 200 and "PRIVATE KEY" not in json.dumps(RICEVUTE[-1]["dati"]), "chiave in un messaggio vecchio: oscurata, non fermata")

        # allegati non leggibili: consentiti di serie, fermati se l'impostazione lo chiede
        immagine = {"messages": [{"role": "user", "content": [{"type": "text", "text": "guarda"},
                                                               {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}],
                    "finta_risposta": "vista"}
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", immagine)
        verifica(stato == 200, "immagine consentita di serie")
        impostazioni["anonimizzazione"]["non_leggibili"] = "blocca"
        scrivi_impostazioni(file_impostazioni, impostazioni)
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", immagine)
        verifica(stato == 400, "immagine fermata con non_leggibili=blocca")
        impostazioni["anonimizzazione"]["non_leggibili"] = "consenti"

        # argomenti degli strumenti nella storia: JSON oscurato e ancora valido
        RICEVUTE.clear()
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [
            {"role": "user", "content": "paga"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "a", "type": "function", "function": {"name": "execute_code", "arguments": json.dumps({"code": f"iban='{IBAN}'"})}}]},
            {"role": "tool", "tool_call_id": "a", "content": f"ok {IBAN}"}], "finta_risposta": "fatto"})
        storia = RICEVUTE[-1]["dati"]["messages"]
        argomenti = json.loads(storia[-2]["tool_calls"][0]["function"]["arguments"])
        verifica(stato == 200 and argomenti["code"] == "iban='[IBAN_1]'" and storia[-1]["content"] == "ok [IBAN_1]", "storia con strumenti oscurata")

        # un agente che abbina codici: argomenti e risultati degli strumenti con codici articolo e DDT arrivano intatti
        RICEVUTE.clear()
        risultato = json.dumps({"righe": [{"sku": "4532015112830366", "ddt": "DDT n. 2026/001234", "ean": 4006381333931}]})
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [
            {"role": "user", "content": "abbina gli articoli del DDT 2026/001234"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "b", "type": "function", "function": {"name": "cerca_articoli", "arguments": json.dumps({"codice_articolo": "4532015112830366"})}}]},
            {"role": "tool", "tool_call_id": "b", "content": risultato}], "finta_risposta": "fatto"})
        storia = RICEVUTE[-1]["dati"]["messages"]
        verifica(stato == 200 and json.loads(storia[-2]["tool_calls"][0]["function"]["arguments"])["codice_articolo"] == "4532015112830366"
                 and storia[-1]["content"] == risultato, "codici articolo e DDT negli strumenti arrivano intatti")

        # indici dei documenti
        RICEVUTE.clear()
        stato, _, _ = chiedi(porta, "POST", "/openai/v1/embeddings", {"model": "e", "input": [f"conto {IBAN}", "nulla"]})
        verifica(stato == 200 and RICEVUTE[-1]["dati"]["input"] == ["conto [IBAN_1]", "nulla"], "indici dei documenti oscurati")

        # richiesta di tipo non previsto e lettura libera
        stato, _, _ = chiedi(porta, "POST", "/api/v1/completions", {"prompt": IBAN})
        verifica(stato == 403, f"POST non previsto fermato ({stato})")
        stato, _, contenuto = chiedi(porta, "GET", "/api/v1/key")
        verifica(stato == 200 and b"prova" in contenuto, "lettura (GET) inoltrata")
        stato, _, _ = chiedi(porta, "GET", "/api/v1/../segreto")
        verifica(stato == 404, "percorso con .. rifiutato")

        # anonimizzazione spenta dalla chat con un lasciapassare valido: il PDF con i codici fiscali arriva com'è
        segno = anon.crea_lasciapassare(CHIAVE_FIRMA, "u1")
        documento = f"Conta gli IBAN: {IBAN}; RSSMRA85T10A562S; password: Estate2026"
        RICEVUTE.clear()
        stato, _, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions",
                                     {"messages": [{"role": "user", "content": documento + segno}], "finta_risposta": "contati: 1"})
        inviato = RICEVUTE[-1]["dati"]["messages"]
        verifica(stato == 200 and inviato[-1]["content"] == documento, "con il lasciapassare il testo arriva com'è, senza il segno")
        verifica(not any(m.get("role") == "system" and "NOTA" in str(m.get("content")) for m in inviato), "senza segnaposto niente nota")
        # stessa conversazione, nuovo messaggio senza lasciapassare: tutto di nuovo coperto, anche la storia
        RICEVUTE.clear()
        chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [
            {"role": "user", "content": documento + segno}, {"role": "assistant", "content": "contati: 1"},
            {"role": "user", "content": "e adesso?"}], "finta_risposta": "ok"})
        storia = json.dumps(RICEVUTE[-1]["dati"], ensure_ascii=False)
        verifica(IBAN not in storia and "\u2063" not in storia and anon.INIZIO_SEGNO not in storia, "anonimizzazione riaccesa: storia coperta e senza segni")
        # lasciapassare scaduto o firmato male: coperto
        for segno_cattivo, nome in ((anon.crea_lasciapassare(CHIAVE_FIRMA, "u1", adesso=time.time() - 3600), "scaduto"),
                                    (anon.crea_lasciapassare("b2" * 32, "u1"), "chiave sbagliata")):
            RICEVUTE.clear()
            chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": documento + segno_cattivo}]})
            verifica(IBAN not in json.dumps(RICEVUTE[-1]["dati"]), f"lasciapassare {nome}: dati coperti")
        # chiave privata con il lasciapassare: fermata finché "fermi_sempre" resta acceso
        chiave_privata = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\n-----END OPENSSH PRIVATE KEY-----"
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": chiave_privata + segno}]})
        verifica(stato == 400, f"chiave privata fermata anche con l'anonimizzazione spenta ({stato})")
        impostazioni["anonimizzazione"]["fermi_sempre"] = False
        scrivi_impostazioni(file_impostazioni, impostazioni)
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": chiave_privata + segno}], "finta_risposta": "ok"})
        verifica(stato == 200, f"fermi_sempre spento: passa anche la chiave privata ({stato})")
        # interruttore vietato dall'amministratore: il lasciapassare non vale più
        impostazioni["anonimizzazione"]["fermi_sempre"] = True
        impostazioni["anonimizzazione"]["disattivabile"] = "nessuno"
        scrivi_impostazioni(file_impostazioni, impostazioni)
        RICEVUTE.clear()
        chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": documento + segno}], "finta_risposta": "x"})
        inviato = json.dumps(RICEVUTE[-1]["dati"], ensure_ascii=False)
        verifica(IBAN not in inviato and anon.INIZIO_SEGNO not in inviato, "disattivabile=nessuno: dati coperti e segno tolto")
        impostazioni["anonimizzazione"]["disattivabile"] = "tutti"
        scrivi_impostazioni(file_impostazioni, impostazioni)

        # una regola che si incastra: la richiesta si ferma (503) col nome della regola, il Guardrail resta in piedi
        lente = json.loads(json.dumps(impostazioni))
        lente["anonimizzazione"]["regole"].insert(0, {"id": "lenta", "nome": "Lenta", "tipo": "regex", "valori": ["(x|x)*y"],
                                                      "azione": "oscura", "etichetta": "DATO"})
        lente["anonimizzazione"]["tempo_massimo"] = 1
        scrivi_impostazioni(file_impostazioni, lente)
        RICEVUTE.clear()
        stato, _, contenuto = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": "x" * 40}]})
        verifica(stato == 503 and not RICEVUTE and "Lenta" in json.loads(contenuto)["error"]["message"],
                 f"regola incastrata: fermato con il nome della regola ({stato} {contenuto[:90]!r})")
        stato, _, _ = chiedi(porta, "GET", "/salute")
        verifica(stato == 200, "dopo la regola incastrata il Guardrail risponde ancora")
        scrivi_impostazioni(file_impostazioni, impostazioni)

        # Guardrail spento: tutto passa com'è
        impostazioni["attivo"] = False
        scrivi_impostazioni(file_impostazioni, impostazioni)
        RICEVUTE.clear()
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": IBAN}], "finta_risposta": "x"})
        verifica(stato == 200 and IBAN in json.dumps(RICEVUTE[-1]["dati"]), "Guardrail spento: passa in chiaro")

        # impostazioni rovinate: di nuovo fermo
        with open(file_impostazioni, "w") as file:
            file.write("{rotto")
        time.sleep(0.05)
        stato, _, _ = chiedi(porta, "POST", "/api/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]})
        verifica(stato == 503, "impostazioni rovinate: niente passa")

        contatori = json.load(open(os.path.join(cartella, "contatori.json")))
        oggi = next(iter(contatori["giorni"].values()))
        verifica(oggi.get("regola:iban", 0) >= 1 and oggi.get("oscurati", 0) >= 1 and oggi.get("bloccati", 0) >= 2,
                 f"contatori scritti ({oggi})")
        registro = open(os.path.join(cartella, "registro.txt")).read()
        verifica(IBAN not in registro and "Ab" not in registro, "nessun valore nel registro")
    finally:
        processo.terminate()
        processo.wait(5)
        finto.shutdown()


if __name__ == "__main__":
    prove_riconoscimento()
    prove_codici_aziendali()
    prove_parametri()
    prove_regole()
    prove_servizio()
    print(f"prove riuscite: {ESITI['ok']}, fallite: {ESITI['ko']}")
    sys.exit(1 if ESITI["ko"] else 0)
