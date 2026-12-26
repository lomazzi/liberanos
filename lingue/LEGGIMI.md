# Lingue di Liberanos

Ogni testo che Liberanos mostra, nelle pagine, nella cartella web (PHP), nel Cruscotto e sul terminale, viene da questa cartella. Nessuna frase è scritta dentro il codice: il codice chiede una **chiave** (ad esempio `rapporto.titolo`) e riceve il testo nella lingua scelta.

La lingua di riferimento è l'**italiano** (`it.json`). Se in una lingua manca una chiave, al suo posto compare il testo italiano: niente si rompe, si vede solo una frase non tradotta.

## Cosa c'è qui

| File | A cosa serve |
|---|---|
| `elenco.json` | Le lingue che compaiono nel menu, nell'ordine in cui compaiono |
| `it.json` | Lingua di riferimento: contiene tutte le chiavi |
| `en.json`, `fr.json`, `de.json` | Traduzioni incluse |
| `bandiere/` | Bandiere SVG per le lingue aggiunte (facoltativo) |
| `verifica_lingue.py` | Controlla una traduzione prima di proporla |

## Aggiungere una lingua, passo per passo

Esempio con lo spagnolo (`es`).

**1. Copia il file italiano**

```
cp lingue/it.json lingue/es.json
```

**2. Compila il blocco `_lingua` in cima al file**

```json
"_lingua": {
  "codice": "es",
  "nome": "Español",
  "bandiera": "es",
  "direzione": "ltr",
  "traduttori": ["Il tuo nome"]
}
```

- `codice`: il codice della lingua, minuscolo, come il nome del file. Per una variante regionale si usa il trattino, ad esempio `pt-BR` e il file `pt-BR.json`.
- `nome`: il nome della lingua **scritto nella lingua stessa** (Español, non Spagnolo), perché chi cerca la propria lingua la riconosce così.
- `bandiera`: il codice del paese di cui mostrare la bandiera (ad esempio `es`, `br`, `mx`).
- `direzione`: `ltr` per le lingue che si leggono da sinistra a destra, `rtl` per arabo, ebraico, persiano.
- `traduttori`: i nomi di chi ha tradotto.

**3. Traduci i valori, mai le chiavi**

```json
"rapporto.titolo": "Comprobación del servidor"
```

La parte a sinistra dei due punti resta identica. Si traduce solo la parte a destra.

**4. Lascia intatti i segnaposto tra graffe**

```json
"controllo.memoria.ok": "Memoria: {mb} MB, instalación completa"
```

`{mb}`, `{numero}`, `{nome}` e simili vengono sostituiti con un valore reale. Si possono spostare dentro la frase, ma non tradurre, rinominare o togliere.

**5. Aggiungi la lingua a `elenco.json`**

```json
{ "codice": "es", "nome": "Español", "bandiera": "es" }
```

**6. La bandiera**

Italiano, inglese, francese e tedesco hanno la bandiera disegnata nel codice. Per le altre lingue metti un file `bandiere/es.svg`, in proporzione 3:2, semplice e leggero (sotto i 4 KB, niente script, niente immagini esterne). Se il file manca compare un piccolo globo neutro al posto della bandiera, e il nome della lingua resta comunque visibile accanto.

**7. Controlla**

```
python3 lingue/verifica_lingue.py es
```

Il controllo segnala segnaposto sbagliati, chiavi inventate, testi vuoti e HTML nei testi (non è ammesso). Le chiavi mancanti sono solo un avviso.

**8. Proponi la lingua**

Apri una pull request con `es.json`, la riga in `elenco.json` ed eventualmente `bandiere/es.svg`. Prima della prima pull request è richiesta l'accettazione del CLA, come per ogni altro contributo.

## Regole di stile per chi traduce

- Il tono è quello di una persona competente che parla a chi non è del mestiere: chiaro, cortese, mai tecnico senza motivo.
- Nei messaggi di errore conta dire **cosa fare**, non solo cosa non va.
- Mantieni la forma di cortesia tipica della tua lingua per un software (ad esempio *Sie* in tedesco, *vous* in francese).
- Nomi di prodotto (Liberanos, OpenRouter, Docker, Let's Encrypt) e sigle tecniche (KVM, cgroup-v2, IPv4) non si traducono.
- `consenso.parola` è la parola che l'utente scrive per confermare l'installazione su un server già in uso: una sola parola, in maiuscolo, il verbo «installa» nella propria lingua.
- `consenso.risposte_si` elenca, separate da virgole e in minuscolo, le risposte che valgono «sì» sul terminale (es. `y,yes`).

## Quando si aggiungono nuove chiavi

Chi sviluppa aggiunge ogni nuova chiave prima in `it.json`, poi, se può, nelle altre lingue. Le chiavi sono raggruppate per prefisso (`comune.`, `avanzamento.`, `rapporto.`, `controllo.`, `procedura.`, `accesso.`, `avvio.`, `consenso.`, `disinstalla.`, `cartella.`, `riga.`, poi `cruscotto.`) e usano solo lettere minuscole, cifre, punti e trattini bassi.
