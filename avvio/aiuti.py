#!/usr/bin/env python3
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Aiuti per gli script di Liberanos. Un comando per chiamata, vedi COMANDI in fondo."""

import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import stat
import sys
import time

ESITI_VALIDI = ("completa", "leggera", "blocco")
STATI_VALIDI = ("ok", "adatta", "blocco")
ALFABETO_CODICE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
GETTONE_VALIDO = re.compile(r"^[a-f0-9]{32}$")
NOMI_WEB = ("richiesta.json", "conferma.json", "stato.json", "visto.json")
DIMENSIONE_MASSIMA = 65536


def leggi_json(percorso):
    try:
        with open(percorso, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def traduttore(cartella, lingua):
    base = leggi_json(os.path.join(cartella, "it.json")) or {}
    scelta = leggi_json(os.path.join(cartella, lingua + ".json")) or base

    def traduci(chiave, parametri=None):
        modello = scelta.get(chiave, base.get(chiave, chiave))
        valori = parametri or {}
        return re.sub(r"\{(\w+)\}", lambda m: str(valori.get(m.group(1), m.group(0))), modello)

    return traduci


def scrivi_atomico(percorso, dati, modo=0o644):
    provvisorio = f"{percorso}.{os.getpid()}"
    descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, modo)
    with os.fdopen(descrittore, "w", encoding="utf-8") as file:
        json.dump(dati, file, ensure_ascii=False)
        file.write("\n")
    os.replace(provvisorio, percorso)


def voci_pulite(voci):
    if not isinstance(voci, list):
        return []
    return [v for v in voci if isinstance(v, dict) and v.get("stato") in STATI_VALIDI and isinstance(v.get("chiave"), str)]


def ultima_riga(percorso):
    # dal registro degli errori basta l'ultima riga utile, ripulita
    try:
        with open(percorso, encoding="utf-8", errors="replace") as file:
            righe = [r.strip() for r in file.read().splitlines() if r.strip()]
    except OSError:
        return ""
    return re.sub(r"[\x00-\x1f\x7f]", "", righe[-1])[:300] if righe else ""


# ---------------------------------------------------------------- testi e rapporto

def comando_traduci(cartella, lingua, chiave, *coppie):
    parametri = dict(c.split("=", 1) for c in coppie if "=" in c)
    print(traduttore(cartella, lingua)(chiave, parametri))
    return 0


def comando_righe(registro, cartella, lingua, gia_stampate):
    # i passi non ancora mostrati sul terminale, anche quelli velocissimi
    try:
        with open(registro, encoding="utf-8", errors="replace") as file:
            testo = file.read()
    except OSError:
        print(gia_stampate)
        return 0
    complete = testo.splitlines()
    if testo and not testo.endswith("\n"):
        complete = complete[:-1]
    t = traduttore(cartella, lingua)
    for riga in complete[int(gia_stampate):]:
        parti = riga.split("|", 3)
        if len(parti) != 4 or not parti[0].isdigit():
            continue
        passo, totale, chiave, dettaglio = parti
        sys.stderr.write(f"  [{int(passo):>2}/{totale}] {t(chiave)}" + (f" ({dettaglio})" if dettaglio else "") + "\n")
    sys.stderr.flush()
    print(max(len(complete), int(gia_stampate)))
    return 0


def comando_chiudi(risultato, avanzamento, errori, tipo, codice_uscita, secondi, destinazione):
    # tutto bene -> il rapporto del controllo; altrimenti un rapporto di errore con le voci arrivate fin lì
    dati = leggi_json(risultato)
    if tipo == "ok" and isinstance(dati, dict) and dati.get("esito") in ESITI_VALIDI and isinstance(dati.get("voci"), list):
        scrivi_atomico(destinazione, dati)
        return 0
    stato = leggi_json(avanzamento) or {}
    if tipo == "ok":
        tipo = "uscita" if codice_uscita != "0" else "non_valido"
    rapporto = {
        "versione": 1,
        "esito": "errore",
        "modalita": "",
        "codice": False,
        "memoria_mb": 0,
        "quando": int(time.time()),
        "dettagli": {},
        "voci": voci_pulite(stato.get("voci")),
        "errore": {
            "tipo": tipo,
            "passo": int(stato.get("passo") or 0),
            "totale": int(stato.get("totale") or 0),
            "chiave_passo": str(stato.get("chiave") or ""),
            "dettaglio_passo": str(stato.get("dettaglio") or "")[:80],
            "secondi": int(secondi) if str(secondi).isdigit() else 0,
            "codice_uscita": int(codice_uscita) if str(codice_uscita).lstrip("-").isdigit() else -1,
            "dettaglio": ultima_riga(errori),
        },
    }
    scrivi_atomico(destinazione, rapporto)
    return 1


def righe_errore(errore, t):
    nome = t(errore.get("chiave_passo") or "")
    if errore.get("dettaglio_passo"):
        nome = f"{nome}, {errore['dettaglio_passo']}"
    parametri = {"passo": errore.get("passo", "?"), "totale": errore.get("totale", "?"), "nome": nome, "secondi": errore.get("secondi", "?")}
    tipo = errore.get("tipo") if errore.get("tipo") in ("fermo", "uscita", "tempo", "non_valido") else "uscita"
    righe = [t("rapporto.esito.errore"), t("rapporto.errore." + tipo, parametri)]
    if errore.get("dettaglio"):
        righe.append(t("rapporto.errore.dettaglio", {"dettaglio": errore["dettaglio"]}))
    righe.append(t("rapporto.errore.aiuto"))
    return righe


def comando_stampa(rapporto_file, cartella, lingua):
    # 25/12/2026 - même rapport pour qui est dans la console web de l'hébergeur, sans navigateur
    rapporto = leggi_json(rapporto_file) or {"esito": "errore", "voci": [], "errore": {"tipo": "non_valido"}}
    t = traduttore(cartella, lingua)
    colore = sys.stdout.isatty()
    tinte = {"ok": "\033[32m", "adatta": "\033[33m", "blocco": "\033[31m"}
    segni = {"ok": "OK ", "adatta": " ! ", "blocco": " X "}
    rosso, normale = ("\033[1;31m", "\033[0m") if colore else ("", "")
    print()
    print("  Liberanos - " + t("rapporto.titolo"))
    print("  " + "-" * 60)
    ordine = {"blocco": 0, "adatta": 1, "ok": 2}
    for voce in sorted(voci_pulite(rapporto.get("voci")), key=lambda v: ordine.get(v["stato"], 3)):
        segno = segni.get(voce["stato"], " ? ")
        if colore:
            segno = tinte.get(voce["stato"], "") + segno + normale
        print("  [" + segno + "] " + t(voce["chiave"], voce.get("parametri")))
    print("  " + "-" * 60)
    if rapporto.get("esito") == "errore":
        for riga in righe_errore(rapporto.get("errore") or {}, t):
            print(f"  {rosso}{riga}{normale}")
    else:
        chiave = "rapporto.esito." + str(rapporto.get("esito"))
        if rapporto.get("esito") != "blocco" and rapporto.get("modalita") == "in_uso":
            chiave = "rapporto.esito.in_uso"
        print("  " + t(chiave))
    print()
    return 0


def comando_campo(percorso, chiave):
    # legge un valore da un json: "esito", "dettagli.indirizzo"; vuoto se manca
    valore = leggi_json(percorso)
    for parte in chiave.split("."):
        valore = valore.get(parte) if isinstance(valore, dict) else None
    if isinstance(valore, bool):
        print("si" if valore else "no")
    elif valore is not None:
        print(valore)
    return 0


# ---------------------------------------------------------------- codice di accesso

def genera_codice():
    gruppi = ["".join(secrets.choice(ALFABETO_CODICE) for _ in range(4)) for _ in range(3)]
    return "-".join(gruppi)


def normalizza_codice(codice):
    # trattini, spazi e minuscole non contano: chi copia a mano sbaglia proprio lì
    return re.sub(r"[^A-Z0-9]", "", codice.upper())


def comando_genera_codice():
    print(genera_codice())
    return 0


def comando_impronta_codice(destinazione):
    # il codice arriva da stdin, così non compare nell'elenco dei processi
    codice = normalizza_codice(sys.stdin.readline().strip())
    if len(codice) < 10:
        sys.stderr.write("codice troppo corto\n")
        return 1
    sale = secrets.token_bytes(16)
    impronta = hashlib.scrypt(codice.encode(), salt=sale, n=16384, r=8, p=1, dklen=32)
    scrivi_atomico(destinazione, {"algoritmo": "scrypt", "n": 16384, "r": 8, "p": 1, "sale": sale.hex(), "impronta": impronta.hex()}, 0o600)
    return 0


def verifica_codice(dati, codice):
    try:
        prova = hashlib.scrypt(normalizza_codice(codice).encode(), salt=bytes.fromhex(dati["sale"]),
                               n=int(dati["n"]), r=int(dati["r"]), p=int(dati["p"]), dklen=32)
        return hmac.compare_digest(prova.hex(), dati["impronta"])
    except (KeyError, ValueError, TypeError):
        return False


# ---------------------------------------------------------------- rete

def comando_porta_libera(da, a):
    for porta in range(int(da), int(a) + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as prova:
            try:
                prova.bind(("127.0.0.1", porta))
            except OSError:
                continue
            print(porta)
            return 0
    return 1


def comando_risolve(dominio):
    try:
        indirizzi = {r[4][0] for r in socket.getaddrinfo(dominio, None, socket.AF_INET)}
    except OSError:
        return 1
    for indirizzo in sorted(indirizzi):
        print(indirizzo)
    return 0


def comando_dominio_valido(dominio):
    # un nome a dominio completo, almeno due livelli, solo caratteri ammessi
    ammesso = re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", dominio.lower())
    return 0 if ammesso else 1


# ---------------------------------------------------------------- accettazione dell'avviso

def comando_impronta_testo():
    print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())
    return 0


def comando_accettazione(destinazione, origine, lingua, impronta_avviso, impronta_elenco, modalita, modifiche, versione, *extra):
    # chi, quando, cosa ha letto e cosa ha accettato: resta sul server dell'utente, nessuno lo spedisce altrove
    aggiunte = dict(c.split("=", 1) for c in extra if "=" in c)
    dati = {
        "versione_avviso": 1,
        "versione_liberanos": versione,
        "origine": origine,
        "lingua": lingua,
        "quando": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "impronta_avviso": impronta_avviso,
        "impronta_elenco_modifiche": impronta_elenco,
        "modalita": modalita,
        "modifiche": [m for m in modifiche.split(",") if m],
        "conferme": ["avviso", "elenco_modifiche"],
        "parola_digitata": True,
    }
    dati.update({k: v[:200] for k, v in aggiunte.items()})
    scrivi_atomico(destinazione, dati, 0o600)
    return 0


# ---------------------------------------------------------------- cartella web (dati scritti da PHP, quindi non fidati)

def apri_cartella_dati(cartella, gettone):
    # la cartella web appartiene all'utente del sito: niente collegamenti simbolici, solo descrittori aperti
    if not GETTONE_VALIDO.match(gettone):
        raise ValueError("gettone non valido")
    radice = os.open(os.path.realpath(cartella), os.O_RDONLY | os.O_DIRECTORY)
    try:
        nome = ".liberanos-" + hashlib.sha256(gettone.encode()).hexdigest()[:24]
        return os.open(nome, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=radice)
    finally:
        os.close(radice)


def comando_web_leggi(cartella, gettone, nome):
    if nome not in NOMI_WEB:
        return 2
    try:
        dati_fd = apri_cartella_dati(cartella, gettone)
    except (OSError, ValueError):
        return 1
    try:
        descrittore = os.open(nome, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dati_fd)
    except OSError:
        os.close(dati_fd)
        return 1
    try:
        informazioni = os.fstat(descrittore)
        if not (informazioni.st_mode & 0o170000 == 0o100000) or informazioni.st_size > DIMENSIONE_MASSIMA:
            return 1
        contenuto = os.read(descrittore, DIMENSIONE_MASSIMA)
        dati = json.loads(contenuto.decode("utf-8"))
        if not isinstance(dati, dict):
            return 1
        print(json.dumps(dati, ensure_ascii=False))
        return 0
    except (OSError, ValueError, UnicodeDecodeError):
        return 1
    finally:
        os.close(descrittore)
        os.close(dati_fd)


def comando_web_scrivi(cartella, gettone, nome):
    # file nuovo + rename dentro la stessa cartella aperta: un link messo lì da altri non viene seguito
    if nome not in NOMI_WEB:
        return 2
    try:
        dati = json.loads(sys.stdin.read())
        dati_fd = apri_cartella_dati(cartella, gettone)
    except (OSError, ValueError):
        return 1
    provvisorio = f".{nome}.{os.getpid()}.{secrets.token_hex(4)}"
    try:
        proprietario = os.fstat(dati_fd)
        descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dati_fd)
        with os.fdopen(descrittore, "w", encoding="utf-8") as file:
            os.fchown(file.fileno(), proprietario.st_uid, proprietario.st_gid)
            os.fchmod(file.fileno(), 0o644)
            json.dump(dati, file, ensure_ascii=False)
        os.rename(provvisorio, nome, src_dir_fd=dati_fd, dst_dir_fd=dati_fd)
        return 0
    except OSError:
        try:
            os.unlink(provvisorio, dir_fd=dati_fd)
        except OSError:
            pass
        return 1
    finally:
        os.close(dati_fd)


NOMI_CARTELLA_WEB = {"index.php", "impostazioni.php", "installa.js", "liberanos.css", "icona-liberanos.png", "favicon.ico", "lingue"}


def apri_senza_collegamenti(percorso):
    # si scende da "/" un componente alla volta senza mai seguire collegamenti: nessuno può deviare il percorso a metà
    parti = [p for p in os.path.normpath(percorso).split("/") if p]
    corrente = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for parte in parti[:-1]:
            successivo = os.open(parte, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=corrente)
            os.close(corrente)
            corrente = successivo
        cartella = os.open(parti[-1], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=corrente)
        return corrente, cartella, parti[-1]
    except OSError:
        os.close(corrente)
        raise


def svuota(cartella_fd, profondita):
    # file e cartelle normali soltanto; un collegamento si toglie come voce, il suo bersaglio non si tocca
    if profondita > 3:
        raise OSError("troppo profonda")
    for voce in os.listdir(cartella_fd):
        informazioni = os.stat(voce, dir_fd=cartella_fd, follow_symlinks=False)
        if informazioni.st_mode & 0o170000 == 0o040000:
            figlia = os.open(voce, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=cartella_fd)
            try:
                svuota(figlia, profondita + 1)
            finally:
                os.close(figlia)
            os.rmdir(voce, dir_fd=cartella_fd)
        else:
            os.unlink(voce, dir_fd=cartella_fd)


def comando_web_rimuovi(cartella):
    # si rimuove solo una cartella che contiene esclusivamente i file di Liberanos: mai la radice di un sito per sbaglio
    percorso = os.path.realpath(cartella)
    if percorso in ("/", "") or percorso.count("/") < 2:
        return 1
    try:
        genitore, cartella_fd, nome = apri_senza_collegamenti(percorso)
    except OSError:
        return 1
    try:
        voci = os.listdir(cartella_fd)
        estranee = [v for v in voci if v not in NOMI_CARTELLA_WEB and not v.startswith(".liberanos-")
                    and not re.fullmatch(r"liberanos-[a-z0-9]{8}\.txt", v)]
        if estranee or "index.php" not in voci:
            return 3
        descrittore = os.open("index.php", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=cartella_fd)
        with os.fdopen(descrittore, "rb") as file:
            if b"LIBERANOS-CARTELLA-WEB" not in file.read(4096):
                return 3
        svuota(cartella_fd, 0)
        os.rmdir(nome, dir_fd=genitore)
        return 0
    except OSError:
        return 1
    finally:
        os.close(cartella_fd)
        os.close(genitore)


def comando_web_proprietario(cartella):
    # utente proprietario della cartella web: la cancellazione finale la fa lui, non root
    informazioni = os.stat(os.path.realpath(cartella))
    print(f"{informazioni.st_uid}:{informazioni.st_gid}")
    return 0


# ------------------------------------------------------------------ installazione della chat (lato root)

NOMI_PROCEDURA = ("procedura.json", "segreti.json", "logo.png", "logo.jpg", "logo.webp", "logo.svg")
MASSIMO_PROCEDURA = 1024 * 1024
RICHIESTA_INSTALLAZIONE = "avvia-installazione"


def comando_prendi_procedura(origine, destinazione):
    # i file li ha scritti il servizio senza privilegi: si aprono dalla cartella senza seguire collegamenti,
    # solo file normali e piccoli, e si copiano in una cartella di root. Il segnale si toglie per primo.
    superiore, cartella, _ = apri_senza_collegamenti(origine)
    os.close(superiore)
    try:
        try:
            os.unlink(RICHIESTA_INSTALLAZIONE, dir_fd=cartella)
        except FileNotFoundError:
            pass
        os.makedirs(destinazione, mode=0o700, exist_ok=True)
        os.chmod(destinazione, 0o700)
        for nome in NOMI_PROCEDURA:
            try:
                os.unlink(os.path.join(destinazione, nome))
            except FileNotFoundError:
                pass
        copiati = 0
        for nome in NOMI_PROCEDURA:
            try:
                descrittore = os.open(nome, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=cartella)
            except FileNotFoundError:
                continue
            except OSError:
                sys.stderr.write(f"{nome}: non apribile\n")
                return 1
            with os.fdopen(descrittore, "rb") as file:
                informazioni = os.fstat(file.fileno())
                if not stat.S_ISREG(informazioni.st_mode) or informazioni.st_size > MASSIMO_PROCEDURA:
                    sys.stderr.write(f"{nome}: non è un file normale o è troppo grande\n")
                    return 1
                contenuto = file.read(MASSIMO_PROCEDURA + 1)
            uscita = os.open(os.path.join(destinazione, nome), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(uscita, "wb") as file:
                file.write(contenuto)
            copiati += 1
        return 0 if copiati >= 2 else 1
    finally:
        os.close(cartella)


def comando_ripulisci_segreti(cartella):
    # a chat installata la password dell'amministratore e le chiavi non servono più nella cartella del servizio
    superiore, descrittore, _ = apri_senza_collegamenti(cartella)
    os.close(superiore)
    try:
        try:
            informazioni = os.stat("segreti.json", dir_fd=descrittore, follow_symlinks=False)
        except FileNotFoundError:
            return 0
        if not stat.S_ISREG(informazioni.st_mode):
            return 1
        provvisorio = f".segreti.{os.getpid()}"
        uscita = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=descrittore)
        with os.fdopen(uscita, "w", encoding="utf-8") as file:
            file.write("{}\n")
        os.chown(provvisorio, informazioni.st_uid, informazioni.st_gid, dir_fd=descrittore, follow_symlinks=False)
        os.replace(provvisorio, "segreti.json", src_dir_fd=descrittore, dst_dir_fd=descrittore)
        return 0
    finally:
        os.close(descrittore)


def comando_segreto(percorso, nome):
    # un valore del file dei segreti, su stdout e senza a capo: va dritto in una pipe, mai in un argomento
    valore = leggi_json(percorso) or {}
    for parte in nome.split("."):
        valore = valore.get(parte) if isinstance(valore, dict) else None
    if not isinstance(valore, str) or not valore or "\n" in valore:
        return 1
    sys.stdout.write(valore)
    return 0


def comando_installazione(percorso, azione, *argomenti):
    # stato dell'installazione letto dalla pagina: passi in ordine, dettaglio come chiave di traduzione
    dati = leggi_json(percorso) if azione != "inizia" else None
    if not isinstance(dati, dict):
        dati = {"versione": 1, "stato": "in_corso", "inizio": int(time.time()), "passi": [], "avvisi": []}
    adesso = int(time.time())

    def parametri(coppie):
        uscita = {}
        for coppia in coppie:
            nome, _, valore = coppia.partition("=")
            if re.fullmatch(r"\w{1,30}", nome):
                uscita[nome] = valore[:300]
        return uscita

    if azione == "inizia":
        dati["passi"] = [{"id": passo, "stato": "attesa"} for passo in argomenti]
        dati["errore"] = None
        dati["indirizzi"] = {}
    elif azione == "passo":
        identificativo, stato_passo = argomenti[0], argomenti[1]
        for passo in dati["passi"]:
            if passo["id"] == identificativo:
                if stato_passo == "in_corso" and passo.get("stato") != "in_corso":
                    passo["inizio"] = adesso
                    passo.pop("sotto", None)
                if stato_passo in ("fatto", "errore", "saltato"):
                    passo["fine"] = adesso
                passo["stato"] = stato_passo
                if len(argomenti) > 2:
                    passo["dettaglio"] = {"chiave": argomenti[2], "parametri": parametri(argomenti[3:])}
                elif stato_passo == "in_corso" and passo.get("inizio") == adesso:
                    passo.pop("dettaglio", None)
        dati["stato"] = "in_corso"
    elif azione == "sotto":
        # le sotto-operazioni di un passo: ognuna con il suo stato, una percentuale se si conosce e una nota
        identificativo, voce_id, stato_voce, chiave = argomenti[:4]
        valori = parametri(argomenti[4:])
        percento = valori.pop("percento", None)
        nota = valori.pop("nota", None)
        for passo in dati["passi"]:
            if passo["id"] != identificativo:
                continue
            elenco = passo.setdefault("sotto", [])
            voce = next((v for v in elenco if v.get("id") == voce_id), None)
            if voce is None:
                voce = {"id": voce_id}
                elenco.append(voce)
            voce.update({"stato": stato_voce, "chiave": chiave, "parametri": valori})
            if percento is not None and percento.isdigit():
                voce["percento"] = max(0, min(100, int(percento)))
            elif stato_voce == "fatto":
                voce["percento"] = 100
            if nota:
                voce["nota"] = nota
            else:
                voce.pop("nota", None)
    elif azione == "avviso":
        dati.setdefault("avvisi", []).append({"chiave": argomenti[0], "parametri": parametri(argomenti[1:])})
    elif azione == "errore":
        dati["stato"] = "errore"
        dati["errore"] = {"passo": argomenti[0], "chiave": argomenti[1], "parametri": parametri(argomenti[2:])}
    elif azione == "finita":
        dati["stato"] = "finita"
        dati["indirizzi"] = {"chat": argomenti[0], "cruscotto": argomenti[1]}
    else:
        return 2
    dati["aggiornato"] = adesso
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    scrivi_atomico(percorso, dati)
    return 0


def comando_strati(registro):
    # avanzamento di un "docker pull" senza terminale: strati visti e strati finiti, dalle righe di stato
    visti, finiti = set(), set()
    try:
        with open(registro, encoding="utf-8", errors="replace") as file:
            for riga in file:
                corrispondenza = re.match(r"^([0-9a-f]{12}): (.+)$", riga.strip())
                if not corrispondenza:
                    continue
                visti.add(corrispondenza.group(1))
                if corrispondenza.group(2).startswith(("Pull complete", "Already exists")):
                    finiti.add(corrispondenza.group(1))
    except OSError:
        pass
    print(f"{len(finiti)} {len(visti)}")
    return 0


def comando_immagini_compose(compose, env, *servizi):
    # "servizio immagine" per i servizi chiesti, leggendo il nostro docker-compose.yml e le variabili del .env
    variabili = {}
    try:
        with open(env, encoding="utf-8") as file:
            for riga in file:
                nome, uguale, valore = riga.rstrip("\n").partition("=")
                if uguale:
                    variabili[nome] = valore
    except OSError:
        pass
    servizio = None
    with open(compose, encoding="utf-8") as file:
        for riga in file:
            intestazione = re.match(r"^  ([a-z0-9_-]+):\s*$", riga)
            if intestazione:
                servizio = intestazione.group(1)
                continue
            immagine = re.match(r"^    image:\s*(\S+)\s*$", riga)
            if immagine and servizio and (not servizi or servizio in servizi):
                testo = re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", lambda m: variabili.get(m.group(1)) or (m.group(2) or ""), immagine.group(1))
                print(f"{servizio} {testo}")
    return 0


def comando_installazione_terminale(percorso, cartella, lingua, visti):
    # stampa una volta sola ogni passo concluso: [OK ], [ - ] saltato, [ X ] errore, con il suo dettaglio
    dati = leggi_json(percorso) or {}
    t = traduttore(cartella, lingua)
    try:
        with open(visti, encoding="utf-8") as file:
            gia = set(file.read().split())
    except OSError:
        gia = set()
    segni = {"fatto": "[OK ]", "saltato": "[ - ]", "errore": "[ X ]"}
    nuovi = []
    for passo in dati.get("passi", []):
        for voce in passo.get("sotto", []):
            segno_voce = segni.get(voce.get("stato"))
            chiave_voce = f"{passo.get('id')}/{voce.get('id')}:{voce.get('stato')}:{passo.get('inizio')}"
            if not segno_voce or chiave_voce in gia:
                continue
            intestazione = f"titolo:{passo.get('id')}:{passo.get('inizio')}"
            if intestazione not in gia and intestazione not in nuovi:
                nuovi.append(intestazione)
                print(f"  >   {t('installa.passo.' + str(passo.get('id')))}")
            nuovi.append(chiave_voce)
            print(f"        {segno_voce} {t(voce.get('chiave', ''), voce.get('parametri') or {})}")
        segno = segni.get(passo.get("stato"))
        chiave = f"{passo.get('id')}:{passo.get('stato')}:{dati.get('inizio')}"
        if not segno or chiave in gia:
            continue
        nuovi.append(chiave)
        riga = f"  {segno} {t('installa.passo.' + str(passo.get('id')))}"
        dettaglio = passo.get("dettaglio") or {}
        if passo.get("stato") == "errore" and isinstance(dettaglio.get("chiave"), str):
            riga += " - " + t(dettaglio["chiave"], dettaglio.get("parametri") or {})
        print(riga)
    errore = dati.get("errore") or {}
    if dati.get("stato") == "errore" and isinstance(errore.get("chiave"), str):
        chiave = f"errore:{dati.get('aggiornato')}"
        if chiave not in gia:
            nuovi.append(chiave)
            print("        " + t(errore["chiave"], errore.get("parametri") or {}))
    for avviso in dati.get("avvisi", []):
        chiave = "avviso:" + hashlib.sha256(json.dumps(avviso, sort_keys=True).encode()).hexdigest()[:16]
        if chiave not in gia and isinstance(avviso.get("chiave"), str):
            nuovi.append(chiave)
            print("  [ ! ] " + t(avviso["chiave"], avviso.get("parametri") or {}))
    if nuovi:
        with open(visti, "a", encoding="utf-8") as file:
            file.write("\n".join(nuovi) + "\n")
    return 0


def comando_installazione_corrente(percorso, cartella, lingua):
    dati = leggi_json(percorso) or {}
    t = traduttore(cartella, lingua)
    for passo in dati.get("passi", []):
        if passo.get("stato") == "in_corso":
            testo = t("installa.passo." + str(passo.get("id")))
            dettaglio = passo.get("dettaglio") or {}
            corrente = next((v for v in passo.get("sotto", []) if v.get("stato") == "in_corso"), None)
            if corrente:
                testo += " - " + t(corrente.get("chiave", ""), corrente.get("parametri") or {})
                if isinstance(corrente.get("percento"), int):
                    testo += f" {corrente['percento']}%"
            elif isinstance(dettaglio.get("chiave"), str):
                testo += " - " + t(dettaglio["chiave"], dettaglio.get("parametri") or {})
            print(testo[:110])
            return 0
    print(t("avvio.segui.rotellina"))
    return 0


def comando_prova_accesso(porta, email, file_segreti):
    import http.client
    password = (leggi_json(file_segreti) or {}).get("password")
    if not isinstance(password, str) or not password:
        return 1
    connessione = http.client.HTTPConnection("127.0.0.1", int(porta), timeout=20)
    try:
        connessione.request("POST", "/api/auth/login", body=json.dumps({"email": email, "password": password}),
                            headers={"Content-Type": "application/json"})
        risposta = connessione.getresponse()
        risposta.read()
    except OSError:
        return 1
    return 0 if risposta.status == 200 else 1


COMANDI = {
    "traduci": (comando_traduci, 3, None),
    "righe": (comando_righe, 4, 4),
    "chiudi": (comando_chiudi, 7, 7),
    "stampa": (comando_stampa, 3, 3),
    "campo": (comando_campo, 2, 2),
    "genera_codice": (comando_genera_codice, 0, 0),
    "impronta_codice": (comando_impronta_codice, 1, 1),
    "porta_libera": (comando_porta_libera, 2, 2),
    "risolve": (comando_risolve, 1, 1),
    "dominio_valido": (comando_dominio_valido, 1, 1),
    "impronta_testo": (comando_impronta_testo, 0, 0),
    "accettazione": (comando_accettazione, 8, None),
    "web_leggi": (comando_web_leggi, 3, 3),
    "web_scrivi": (comando_web_scrivi, 3, 3),
    "web_proprietario": (comando_web_proprietario, 1, 1),
    "web_rimuovi": (comando_web_rimuovi, 1, 1),
    "prendi_procedura": (comando_prendi_procedura, 2, 2),
    "ripulisci_segreti": (comando_ripulisci_segreti, 1, 1),
    "segreto": (comando_segreto, 2, 2),
    "installazione": (comando_installazione, 2, None),
    "installazione_terminale": (comando_installazione_terminale, 4, 4),
    "installazione_corrente": (comando_installazione_corrente, 3, 3),
    "prova_accesso": (comando_prova_accesso, 3, 3),
    "strati": (comando_strati, 1, 1),
    "immagini_compose": (comando_immagini_compose, 2, None),
}


def principale():
    if len(sys.argv) < 2 or sys.argv[1] not in COMANDI:
        sys.stderr.write("comandi: " + ", ".join(sorted(COMANDI)) + "\n")
        return 2
    funzione, minimo, massimo = COMANDI[sys.argv[1]]
    argomenti = sys.argv[2:]
    if len(argomenti) < minimo or (massimo is not None and len(argomenti) > massimo):
        sys.stderr.write(f"{sys.argv[1]}: numero di argomenti errato\n")
        return 2
    return funzione(*argomenti)


if __name__ == "__main__":
    sys.exit(principale())
