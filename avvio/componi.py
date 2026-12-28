# Liberanos - realizzata da Lomazzi Federico 12/2026
# Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
"""Scrive i file della chat a partire dai dati della procedura: .env, librechat.yaml, marchio, prezzi.

uso: componi.py --pacchetto DIR --dati DIR --chat DIR --porta N --origine https://... [--codice si|no]
                  [--potenziamenti FILE]
I segreti già presenti nel .env (MongoDB, chiavi di cifratura, JWT) restano: una seconda esecuzione non rompe nulla.
"""

import argparse
import json
import os
import pwd
import re
import secrets
import shutil
import sys

MARCHIO_PREDEFINITO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#0A2342"/>
<text x="32" y="42" font-family="Arial, sans-serif" font-size="30" font-weight="700" fill="#D6ECFA" text-anchor="middle">{iniziale}</text></svg>
"""
CSS_MARCHIO = """/* Liberanos - foglio aggiunto da nginx alla pagina della chat */
img[src*="/assets/logo.svg"] { object-fit: contain; }

/* Impostazioni > Generale: la riga del collegamento alla dashboard di Liberanos si chiama solo "Admin",
   e il pulsante mostra ingranaggio e tre puntini al posto di "Aperto Pannello amministratore" */
#admin-panel-label { font-size: 0 !important; }
#admin-panel-label::after { content: "Admin"; font-size: 0.875rem; }
a[aria-labelledby="admin-panel-label"] { font-size: 0 !important; gap: 6px; color: #0A2342 !important; border-color: #0A2342 !important; }
a[aria-labelledby="admin-panel-label"] > svg { display: none !important; }
a[aria-labelledby="admin-panel-label"]::before {
  content: ""; display: inline-block; width: 18px; height: 18px; background-color: #0A2342;
  -webkit-mask: url("__INGRANAGGIO__") center / contain no-repeat; mask: url("__INGRANAGGIO__") center / contain no-repeat;
}
a[aria-labelledby="admin-panel-label"]::after { content: "\\22EF"; font-size: 18px; line-height: 1; font-weight: 700; color: #0A2342; }
.dark a[aria-labelledby="admin-panel-label"] { color: #D6ECFA !important; border-color: #D6ECFA !important; }
.dark a[aria-labelledby="admin-panel-label"]::before { background-color: #D6ECFA; }
.dark a[aria-labelledby="admin-panel-label"]::after { color: #D6ECFA; }
""".replace("__INGRANAGGIO__", "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z'/%3E%3Ccircle cx='12' cy='12' r='3'/%3E%3C/svg%3E")
SEGRETI_ENV = ("LIBERANOS_MONGO_UTENTE", "LIBERANOS_MONGO_PAROLA", "CREDS_KEY", "CREDS_IV", "JWT_SECRET",
               "JWT_REFRESH_SECRET", "CODEAPI_JWT_PRIVATE_KEY_BASE64", "CODICE_ETICHETTA",
               "LIBERANOS_PG_UTENTE", "LIBERANOS_PG_PAROLA")
VOCI_TTS = ["alloy", "echo", "fable", "onyx", "nova", "shimmer"]
# la chat non parla più direttamente con i fornitori: passa dal Guardrail, sulla rete interna dei container
GUARDRAIL_OPENROUTER = "http://guardrail:8090/api/v1"
GUARDRAIL_OPENAI = "http://guardrail:8090/openai/v1"
UTENTE_GUARDRAIL = "liberanos-guardrail"
STRUMENTI_IMMAGINI = {"openai": ("image_gen_oai", "IMAGE_GEN_OAI_API_KEY"), "gemini": ("gemini_image_gen", "GEMINI_API_KEY"),
                      "flux": ("flux", "FLUX_API_KEY")}


def potenziamento(potenziamenti, nome):
    # un potenziamento conta solo se è acceso e ha ciò che gli serve
    voce = potenziamenti.get(nome) or {}
    return voce if voce.get("attivo") else None


def leggi_json(percorso):
    with open(percorso, encoding="utf-8") as file:
        return json.load(file)


def leggi_env(percorso):
    valori = {}
    try:
        with open(percorso, encoding="utf-8") as file:
            for riga in file:
                nome, uguale, valore = riga.rstrip("\n").partition("=")
                if uguale and re.fullmatch(r"[A-Z0-9_]+", nome):
                    valori[nome] = valore
    except OSError:
        pass
    return valori


def scrivi_riservato(percorso, testo, modo=0o600):
    provvisorio = f"{percorso}.{os.getpid()}"
    descrittore = os.open(provvisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, modo)
    with os.fdopen(descrittore, "w", encoding="utf-8") as file:
        file.write(testo)
    os.chmod(provvisorio, modo)
    os.replace(provvisorio, percorso)


def disinnesca(testo):
    # nel librechat.yaml "${...}" vuol dire variabile d'ambiente: un nome scelto dall'utente non deve diventarlo
    return str(testo).replace("${", "$ {").replace("{{", "{ {")


def yaml(valore):
    # una stringa JSON è anche una stringa YAML valida tra doppi apici
    return json.dumps(str(valore), ensure_ascii=True)


class Testi:
    def __init__(self, cartella, lingua):
        self.base = leggi_json(os.path.join(cartella, "it.json"))
        try:
            self.lingua = leggi_json(os.path.join(cartella, f"{lingua}.json"))
        except (OSError, ValueError):
            self.lingua = {}

    def __call__(self, chiave, **parametri):
        testo = self.lingua.get(chiave) or self.base.get(chiave) or chiave
        for nome, valore in parametri.items():
            testo = testo.replace("{" + nome + "}", str(valore))
        return testo


def componi_env(chat, chiavi, origine, nome, porta, codice, potenziamenti):
    attuale = leggi_env(os.path.join(chat, ".env"))
    # a chat installata le chiavi non restano nei dati della procedura: valgono quelle già nel .env
    chiavi = {"openrouter": chiavi.get("openrouter") or attuale.get("OPENROUTER_KEY", ""),
              "tavily": chiavi.get("tavily") if "tavily" in chiavi else attuale.get("TAVILY_API_KEY", "")}
    if not chiavi["openrouter"]:
        raise ValueError("chiave OpenRouter assente")
    titolo = re.sub(r"[^\w .,·&()'-]", "", nome)[:40] or "Chat"
    segreti = {nome_s: attuale[nome_s] for nome_s in SEGRETI_ENV if attuale.get(nome_s)}
    segreti.setdefault("LIBERANOS_MONGO_UTENTE", "liberanos")
    segreti.setdefault("LIBERANOS_MONGO_PAROLA", secrets.token_hex(24))
    segreti.setdefault("CREDS_KEY", secrets.token_hex(32))
    segreti.setdefault("CREDS_IV", secrets.token_hex(16))
    segreti.setdefault("JWT_SECRET", secrets.token_hex(32))
    segreti.setdefault("JWT_REFRESH_SECRET", secrets.token_hex(32))
    segreti.setdefault("LIBERANOS_PG_UTENTE", "liberanos")
    segreti.setdefault("LIBERANOS_PG_PAROLA", secrets.token_hex(24))
    righe = [
        "# Liberanos - generato da componi.py: le modifiche a mano si perdono alla prossima esecuzione",
        f"LIBERANOS_PORTA_CHAT={porta}",
        f"LIBERANOS_UTENTE_GUARDRAIL={utente_guardrail()}",
        *(f"{n}={segreti[n]}" for n in ("LIBERANOS_MONGO_UTENTE", "LIBERANOS_MONGO_PAROLA", "LIBERANOS_PG_UTENTE", "LIBERANOS_PG_PAROLA")),
        "",
        f"OPENROUTER_KEY={chiavi['openrouter']}",
        f"TAVILY_API_KEY={chiavi.get('tavily', '')}",
        "",
        f"DOMAIN_CLIENT={origine}",
        f"DOMAIN_SERVER={origine}",
        "TRUST_PROXY=1",
        "NO_INDEX=true",
        f"APP_TITLE={titolo}",
        "CUSTOM_FOOTER=Powered by Liberanos © [Lomazzi Federico](https://lomazzifederico.it)",
        "HELP_AND_FAQ_URL=https://lomazzifederico.it",
        "ENDPOINTS=custom,agents",
        "ENABLE_INSIGHTS=false",
        f"ADMIN_PANEL_URL={origine}/dashboard/",
        "",
        *(f"{n}={segreti[n]}" for n in ("CREDS_KEY", "CREDS_IV", "JWT_SECRET", "JWT_REFRESH_SECRET")),
        "",
        "ALLOW_EMAIL_LOGIN=true",
        "ALLOW_REGISTRATION=false",
        "ALLOW_SOCIAL_LOGIN=false",
        "ALLOW_SOCIAL_REGISTRATION=false",
        "ALLOW_PASSWORD_RESET=false",
        "ALLOW_UNVERIFIED_EMAIL_LOGIN=true",
        "SEARCH=false",
        "CHECK_BALANCE=false",
        "SCHEDULES_SINGLE_PROCESS=true",
        "BAN_VIOLATIONS=true",
        "LOGIN_MAX=7",
        "LOGIN_WINDOW=5",
        "LIMIT_CONCURRENT_MESSAGES=true",
        "DEBUG_LOGGING=false",
        "CONSOLE_JSON=false",
    ]
    profili = (["codice"] if codice else []) + (["documenti"] if potenziamento(potenziamenti, "documenti") else [])
    if profili:
        righe += ["", f"COMPOSE_PROFILES={','.join(profili)}"]
    righe += potenziamenti_env(potenziamenti, chiavi["openrouter"])
    if codice:
        righe += [
            "",
            "CODEAPI_AUTH_PROVIDER=librechat-jwt",
            "CODEAPI_JWT_ALGORITHM=EdDSA",
            "CODEAPI_JWT_KID=liberanos-codice-1",
            "CODEAPI_JWT_ISSUER=librechat",
            "CODEAPI_JWT_AUDIENCE=codeapi",
            "LIBRECHAT_CODE_BASEURL=http://codice-api:3112/v1",
        ]
    for nome_s in ("CODEAPI_JWT_PRIVATE_KEY_BASE64", "CODICE_ETICHETTA"):
        if segreti.get(nome_s):
            righe.append(f"{nome_s}={segreti[nome_s]}")
    for riga in righe:
        if "\n" in riga or "\r" in riga:
            raise ValueError("a capo in un valore del .env")
    scrivi_riservato(os.path.join(chat, ".env"), "\n".join(righe) + "\n")


def utente_guardrail():
    # il container del Guardrail gira con un utente suo, che legge le impostazioni e scrive solo i suoi contatori
    try:
        voce = pwd.getpwnam(UTENTE_GUARDRAIL)
        return f"{voce.pw_uid}:{voce.pw_gid}"
    except KeyError:
        return "65534:65534"


def potenziamenti_env(potenziamenti, chiave_openrouter):
    # ogni chiave dei potenziamenti finisce nel .env con il nome che LibreChat si aspetta
    righe = [""]
    ricerca = potenziamento(potenziamenti, "ricerca")
    if ricerca and ricerca.get("riordino") == "jina" and ricerca.get("chiave_riordino"):
        righe.append(f"JINA_API_KEY={ricerca['chiave_riordino']}")
    if ricerca and ricerca.get("riordino") == "cohere" and ricerca.get("chiave_riordino"):
        righe.append(f"COHERE_API_KEY={ricerca['chiave_riordino']}")
    ocr = potenziamento(potenziamenti, "ocr")
    if ocr:
        righe.append(f"OCR_API_KEY={ocr['chiave']}")
    voce = potenziamento(potenziamenti, "voce")
    if voce:
        righe += [f"STT_API_KEY={voce['chiave']}", f"TTS_API_KEY={voce['chiave']}"]
    immagini = potenziamento(potenziamenti, "immagini")
    if immagini and immagini.get("fornitore") in STRUMENTI_IMMAGINI:
        righe.append(f"{STRUMENTI_IMMAGINI[immagini['fornitore']][1]}={immagini['chiave']}")
    wolfram = potenziamento(potenziamenti, "wolfram")
    if wolfram:
        righe.append(f"WOLFRAM_APP_ID={wolfram['chiave']}")
    documenti = potenziamento(potenziamenti, "documenti")
    if documenti:
        # embeddings dalla stessa chiave OpenRouter (API compatibile OpenAI) oppure da una chiave OpenAI propria
        if documenti.get("fornitore") == "openai":
            righe += [f"RAG_OPENAI_API_KEY={documenti['chiave']}", f"RAG_OPENAI_BASEURL={GUARDRAIL_OPENAI}",
                      "EMBEDDINGS_MODEL=text-embedding-3-small"]
        else:
            righe += [f"RAG_OPENAI_API_KEY={chiave_openrouter}", f"RAG_OPENAI_BASEURL={GUARDRAIL_OPENROUTER}",
                      "EMBEDDINGS_MODEL=openai/text-embedding-3-small"]
        righe += ["EMBEDDINGS_PROVIDER=openai", "RAG_API_URL=http://rag_api:8000"]
    return righe if len(righe) > 1 else []


def componi_yaml(chat, dati, testi, codice, ricerca, origine, potenziamenti):
    # i testi scelti dall'utente si disinnescano prima di entrare nei modelli; le istruzioni nostre restano intatte
    nome = disinnesca(dati["aspetto"]["nome"])
    saluto = disinnesca(dati["aspetto"].get("saluto") or "") or testi("chat.saluto_predefinito", nome=nome)
    modelli = [dict(m, etichetta=disinnesca(m["etichetta"])) for m in dati["modelli"]["elenco"]]
    economico = min(modelli, key=lambda m: (m.get("ingresso") is None, m.get("ingresso") or 0))
    capacita = ["artifacts", "context", "ask_user_question"]
    if ricerca:
        capacita.append("web_search")
    if codice:
        capacita.append("execute_code")
    if potenziamento(potenziamenti, "ocr"):
        capacita.append("ocr")
    if potenziamento(potenziamenti, "documenti"):
        capacita.append("file_search")
    if potenziamento(potenziamenti, "immagini") or potenziamento(potenziamenti, "wolfram"):
        capacita.append("tools")
    istruzioni = testi("chat.istruzioni", nome=nome)
    stile = disinnesca(str(dati.get("aspetto", {}).get("stile") or "").strip())
    if stile:
        istruzioni = istruzioni.replace("\n", "\n" + stile + "\n", 1)
    righe = [
        "# Liberanos - generato da componi.py: le modifiche a mano si perdono alla prossima esecuzione",
        "version: 1.3.19",
        "cache: true",
        "",
        "interface:",
        f"  customWelcome: {yaml(saluto)}",
        "  modelSelect: true",
        "  parameters: false",
        "  presets: false",
        "  prompts:",
        "    use: true",
        "    create: true",
        "    share: false",
        "    public: false",
        "  bookmarks: true",
        "  memories: true",
        "  multiConvo: false",
        "  marketplace:",
        "    use: false",
        f"  fileSearch: {'true' if potenziamento(potenziamenti, 'documenti') else 'false'}",
        f"  webSearch: {'true' if ricerca else 'false'}",
        "  fileCitations: false",
        "",
        "memory:",
        "  disabled: false",
        "  personalize: true",
        "  charLimit: 2000",
        "  tokenLimit: 1000",
        "  agent:",
        '    provider: "OpenRouter"',
        f"    model: {yaml(economico['id'])}",
        "",
        "endpoints:",
        "  agents:",
        '    allowedProviders: ["OpenRouter"]',
        f"    capabilities: {json.dumps(capacita)}",
        "  custom:",
        '    - name: "OpenRouter"',
        '      apiKey: "${OPENROUTER_KEY}"',
        f"      baseURL: {yaml(GUARDRAIL_OPENROUTER)}",
        # dietro il Guardrail l'indirizzo non dice più "openrouter.ai": il profilo dei parametri va dichiarato
        "      customParams:",
        '        defaultParamsEndpoint: "openrouter"',
        "      headers:",
        f"        HTTP-Referer: {yaml(origine)}",
        f"        X-Title: {yaml(nome)}",
        "      models:",
        f"        default: {json.dumps([m['id'] for m in modelli])}",
        "        fetch: false",
        "      titleConvo: true",
        f"      titleModel: {yaml(economico['id'])}",
        f"      titlePrompt: {yaml(testi('chat.titolo_prompt') + chr(10) + chr(10) + '{convo}')}",
        '      dropParams: ["stop"]',
        "      addParams:",
        "        provider:",
        '          data_collection: "deny"',
        "          allow_fallbacks: true",
        f"      modelDisplayLabel: {yaml(nome)}",
        '      iconURL: "/marchio/icona"',
    ]
    if ricerca:
        riordino = (potenziamento(potenziamenti, "ricerca") or {}).get("riordino") or "none"
        if riordino not in ("jina", "cohere"):
            riordino = "none"
        righe += [
            "",
            "webSearch:",
            "  searchProvider: tavily",
            "  scraperProvider: tavily",
            f"  rerankerType: {riordino}",
            '  tavilyApiKey: "${TAVILY_API_KEY}"',
            "  safeSearch: 1",
            "  tavilySearchOptions:",
            "    searchDepth: basic",
            "    maxResults: 6",
            "    topic: general",
            "  tavilyScraperOptions:",
            "    extractDepth: basic",
        ]
        if riordino == "jina":
            righe.append('  jinaApiKey: "${JINA_API_KEY}"')
        if riordino == "cohere":
            righe.append('  cohereApiKey: "${COHERE_API_KEY}"')
    if potenziamento(potenziamenti, "ocr"):
        righe += ["", "ocr:", '  strategy: "mistral_ocr"', '  mistralModel: "mistral-ocr-latest"', '  apiKey: "${OCR_API_KEY}"']
    if potenziamento(potenziamenti, "voce"):
        righe += ["", "speech:", "  tts:", "    openai:", '      apiKey: "${TTS_API_KEY}"', '      model: "tts-1"',
                  f"      voices: {json.dumps(VOCI_TTS)}", "  stt:", "    openai:", '      apiKey: "${STT_API_KEY}"',
                  '      model: "whisper-1"', "  speechTab:", "    speechToText:", '      engineSTT: "external"',
                  "    textToSpeech:", '      engineTTS: "external"', '      voice: "alloy"']
    righe += ["", "modelSpecs:", "  enforce: false", "  prioritize: true", '  addedEndpoints: ["agents"]', "  list:"]
    for indice, modello in enumerate(modelli, 1):
        contesto = int(modello.get("contesto") or 0)
        descrizione = testi("chat.descrizione_modello", contesto=max(1, contesto // 1000) if contesto else "?")
        if modello.get("immagini"):
            descrizione += " · " + testi("chat.legge_immagini")
        prompt = (istruzioni + "\n" + testi("chat.quale_modello", nome=nome, modello=modello["id"])).strip()
        righe += [
            f'    - name: "modello-{indice}"',
            f"      label: {yaml(modello['etichetta'])}",
            f"      description: {yaml(descrizione)}",
            f"      default: {'true' if modello.get('predefinito') else 'false'}",
            "      showOnLanding: true",
            '      iconURL: "/marchio/icona"',
            '      artifacts: "default"',
            "      webSearch: false",
            "      preset:",
            '        endpoint: "OpenRouter"',
            f"        model: {yaml(modello['id'])}",
            f"        maxContextTokens: {min(contesto or 128000, 1000000)}",
            f"        greeting: {yaml(saluto)}",
            f"        promptPrefix: {yaml(prompt)}",
        ]
    scrivi_riservato(os.path.join(chat, "librechat.yaml"), "\n".join(righe) + "\n", 0o644)


def componi_marchio(chat, dati_procedura, nome):
    # il logo scelto, o un'iniziale su fondo blu; nginx lo serve per la chat, l'icona e il titolo
    marchio = os.path.join(chat, "marchio")
    os.makedirs(marchio, mode=0o755, exist_ok=True)
    for vecchio in os.listdir(marchio):
        if vecchio.startswith("icona."):
            os.unlink(os.path.join(marchio, vecchio))
    scelto = ""
    for estensione in ("png", "jpg", "webp", "svg"):
        sorgente = os.path.join(dati_procedura, f"logo.{estensione}")
        if os.path.isfile(sorgente) and not os.path.islink(sorgente):
            shutil.copyfile(sorgente, os.path.join(marchio, f"icona.{estensione}"))
            scelto = estensione
            break
    if not scelto:
        iniziale = (re.sub(r"[^\w]", "", nome)[:1] or "L").upper()
        iniziale = iniziale.replace("&", "").replace("<", "")
        with open(os.path.join(marchio, "icona.svg"), "w", encoding="utf-8") as file:
            file.write(MARCHIO_PREDEFINITO.format(iniziale=iniziale))
        scelto = "svg"
    with open(os.path.join(marchio, "liberanos-chat.css"), "w", encoding="utf-8") as file:
        file.write(CSS_MARCHIO)
    for voce in os.listdir(marchio):
        os.chmod(os.path.join(marchio, voce), 0o644)
    return scelto


def principale():
    lettore = argparse.ArgumentParser()
    lettore.add_argument("--pacchetto", required=True)
    lettore.add_argument("--dati", required=True)
    lettore.add_argument("--chat", required=True)
    lettore.add_argument("--porta", type=int, required=True)
    lettore.add_argument("--origine", required=True)
    lettore.add_argument("--codice", choices=("si", "no"), default="no")
    lettore.add_argument("--potenziamenti")
    impostazioni = lettore.parse_args()
    if not re.fullmatch(r"https://[A-Za-z0-9.:\[\]-]{3,260}", impostazioni.origine):
        sys.stderr.write("origine non valida\n")
        return 2
    dati = leggi_json(os.path.join(impostazioni.dati, "procedura.json"))
    chiavi = leggi_json(os.path.join(impostazioni.dati, "segreti.json"))
    lingua = str(dati.get("aspetto", {}).get("lingua") or "it")
    if not re.fullmatch(r"[a-z]{2,3}", lingua):
        lingua = "it"
    testi = Testi(os.path.join(impostazioni.pacchetto, "lingue"), lingua)
    codice = impostazioni.codice == "si"
    potenziamenti = {}
    if impostazioni.potenziamenti and os.path.isfile(impostazioni.potenziamenti):
        potenziamenti = leggi_json(impostazioni.potenziamenti)
    attuale = leggi_env(os.path.join(impostazioni.chat, ".env"))
    tavily = chiavi.get("tavily") if "tavily" in chiavi else attuale.get("TAVILY_API_KEY", "")
    # la ricerca è accesa se c'è la chiave e il potenziamento non è stato spento dal Cruscotto
    ricerca = bool(tavily) and (potenziamenti.get("ricerca") or {}).get("attivo", True) is not False
    componi_env(impostazioni.chat, chiavi, impostazioni.origine, dati["aspetto"]["nome"], impostazioni.porta, codice, potenziamenti)
    componi_yaml(impostazioni.chat, dati, testi, codice, ricerca, impostazioni.origine, potenziamenti)
    estensione = componi_marchio(impostazioni.chat, impostazioni.dati, dati["aspetto"]["nome"])
    prezzi = {m["id"]: {"etichetta": m["etichetta"], "ingresso": m.get("ingresso"), "uscita": m.get("uscita")}
              for m in dati["modelli"]["elenco"]}
    scrivi_riservato(os.path.join(impostazioni.chat, "prezzi.json"), json.dumps(prezzi, ensure_ascii=False, indent=1) + "\n", 0o644)
    print(estensione)
    return 0


if __name__ == "__main__":
    sys.exit(principale())
