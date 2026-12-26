#!/usr/bin/env python3
# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Controlla i file di lingua contro it.json.

uso: python3 lingue/verifica_lingue.py            (tutte le lingue)
     python3 lingue/verifica_lingue.py es         (solo lo spagnolo)
"""

import json
import os
import re
import sys

CARTELLA = os.path.dirname(os.path.abspath(__file__))
SEGNAPOSTO = re.compile(r"\{(\w+)\}")
CODICE_VALIDO = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")


def carica(nome):
    with open(os.path.join(CARTELLA, nome), encoding="utf-8") as file:
        return json.load(file)


def controlla_lingua(codice, base, elenco):
    # Missing keys are only a warning: the page falls back to Italian. Wrong placeholders are an error.
    problemi, avvisi = [], []
    try:
        testi = carica(codice + ".json")
    except (OSError, ValueError) as errore:
        return [f"file illeggibile: {errore}"], []
    meta = testi.get("_lingua", {})
    if meta.get("codice") != codice:
        problemi.append(f"_lingua.codice vale {meta.get('codice')!r}, deve valere {codice!r}")
    if meta.get("direzione", "ltr") not in ("ltr", "rtl"):
        problemi.append("_lingua.direzione deve essere ltr oppure rtl")
    if codice not in {voce.get("codice") for voce in elenco}:
        problemi.append("la lingua non compare in elenco.json")
    chiavi_base = {k for k in base if not k.startswith("_")}
    chiavi = {k for k in testi if not k.startswith("_")}
    for chiave in sorted(chiavi_base - chiavi):
        avvisi.append(f"manca {chiave} (si vedrà in italiano)")
    for chiave in sorted(chiavi - chiavi_base):
        problemi.append(f"{chiave} non esiste in it.json")
    for chiave in sorted(chiavi & chiavi_base):
        if not isinstance(testi[chiave], str) or not testi[chiave].strip():
            problemi.append(f"{chiave} è vuota")
            continue
        attesi = set(SEGNAPOSTO.findall(base[chiave]))
        trovati = set(SEGNAPOSTO.findall(testi[chiave]))
        if attesi != trovati:
            problemi.append(f"{chiave}: segnaposto {sorted(trovati)} invece di {sorted(attesi)}")
        if "<" in testi[chiave]:
            problemi.append(f"{chiave}: niente HTML nei testi")
    return problemi, avvisi


def principale():
    base = carica("it.json")
    elenco = carica("elenco.json")
    codici = sys.argv[1:] or [voce["codice"] for voce in elenco if voce.get("codice") != "it"]
    totale_problemi = 0
    for voce in elenco:
        if not CODICE_VALIDO.match(voce.get("codice", "")) or not voce.get("nome"):
            print(f"elenco.json: voce non valida {voce}")
            totale_problemi += 1
    for codice in codici:
        problemi, avvisi = controlla_lingua(codice, base, elenco)
        esito = "OK" if not problemi else "DA CORREGGERE"
        print(f"[{codice}] {esito} - {len(problemi)} errori, {len(avvisi)} chiavi mancanti")
        for riga in problemi:
            print(f"    errore: {riga}")
        for riga in avvisi:
            print(f"    avviso: {riga}")
        totale_problemi += len(problemi)
    return 1 if totale_problemi else 0


if __name__ == "__main__":
    sys.exit(principale())
