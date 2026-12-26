<p align="center"><img src="pagina/comune/logo-liberanos.png" width="360" alt="Liberanos - absolutely yours AI"></p>

# Liberanos 0.3.4

Liberanos porta una chat ISIDORO su un server di chi la vuole, senza che debba sapere cosa sia un server. Realizzata da Lomazzi Federico.

Questa versione fa tutto il percorso: controlla il server, mette in piedi una pagina protetta in https con codice di accesso, raccoglie nel browser nome, logo, chiavi, modelli, amministratore e dominio, poi installa la chat (LibreChat, MongoDB e, nella versione completa, l'esecuzione del codice per l'amministratore). Alla fine la chat è su `https://IP/` (o sul dominio) e su `/cruscotto/` resta il Cruscotto, da cui si governa tutto il resto senza terminale.

## Il Cruscotto

Stesso accesso con codice della procedura. Dieci sezioni:

- **Panoramica**: spesa OpenRouter di oggi e del mese, tetto della chiave, memoria, disco, account, ultima copia, stato dei programmi della chat, ultime operazioni.
- **Nome, aspetto e stile**: nome, frase di benvenuto, logo; lo stile delle risposte (quattro modelli pronti da ritoccare: formale, cordiale, conciso, didattico) va in testa alle istruzioni di tutti i modelli. Le preferenze che ogni utente salva nella propria memoria restano più forti.
- **Modelli e prezzi**: aggiungere, togliere, rinominare, scegliere il predefinito; prezzi riletti da OpenRouter, con la possibilità di scriverne uno a mano.
- **Chiavi dei servizi**: OpenRouter e Tavily; la chiave nuova si prova prima di sostituire quella in uso.
- **Potenziamenti** e matrice account × potenziamenti (vedi sotto).
- **Account**: creare, cambiare password, nominare o togliere amministratori, eliminare. L'ultimo amministratore non si può togliere.
- **Copie di sicurezza**: una ogni notte (03:41, se ne tengono 7), più quelle a mano (fino a 10). Contengono conversazioni e account (MongoDB), gli indici dei documenti (pgvector), file caricati, configurazione e chiavi. Si scaricano dal Cruscotto; il ripristino si fa dal terminale, di proposito.
- **Aggiornamenti**: solo rilasci firmati con la stessa chiave della prima installazione; la versione precedente resta sul server.
- **Rapporto diagnostico**: un file di testo da mandare a chi aiuta, con chiavi, password ed email mascherate.
- **Disinstalla**: con la parola da scrivere (DISINSTALLA, UNINSTALL, DESINSTALLER, DEINSTALLIEREN).

Il Cruscotto non tocca niente da sé: come la procedura, lascia una richiesta nella sua cartella. systemd la vede (`liberanos-azioni.path`) e `avvio/azioni.sh` la esegue come root, dopo averla ricontrollata, un passo alla volta e con le stesse barre dell'installazione. Installazione e Cruscotto non lavorano mai insieme sulla chat: si aspettano a vicenda.

Il Cruscotto non sta in un container: è un servizio systemd con utente dinamico, sistema in sola lettura e nessun privilegio. Un container non lo renderebbe più chiuso di così, e gli servirebbe comunque una strada verso root per cambiare la chat.

## Potenziamenti

Facoltativi, ognuno con la sua chiave e a spese di chi li accende. L'amministratore sceglie quali accendere e per quali account; per sé li ha sempre tutti.

| Potenziamento | Servizio | Per account |
|---|---|---|
| Ricerca sul web | Tavily, con riordino facoltativo Jina o Cohere | sì |
| Domande sui documenti (RAG) | pgvector + rag_api; indici con OpenRouter (stessa chiave) o con una chiave OpenAI. Solo versione completa | sì |
| Lettura dei documenti scansionati | Mistral OCR | no, vale per tutti |
| Voce (dettatura e lettura) | OpenAI Whisper e voce sintetica | no, vale per tutti |
| Immagini | OpenAI, Gemini o Flux, con l'assistente pronto «Immagini» | sì |
| Calcoli | Wolfram\|Alpha, con l'assistente pronto «Calcoli» | sì |

Ogni combinazione della matrice diventa un ruolo di LibreChat (`LIBERANOS_` più cinque cifre: ricerca, documenti, personalità, immagini, calcoli); gli assistenti pronti si condividono solo con i ruoli che li hanno. La colonna «personalità» decide chi può crearne di proprie: chi può crearle può anche metterci gli strumenti immagini e calcoli, quindi per limitarli davvero va tolta anche quella.

## Come lavora l'installazione

La pagina gira con un utente senza privilegi e non installa nulla: lascia una richiesta nella sua cartella. systemd la vede (`liberanos-esegui.path`) e avvia come root `avvio/installa_chat.sh`, che rilegge e ricontrolla i dati prima di usarli. I passi sono dodici e si vedono nella pagina e, se è ancora aperto, nel terminale da cui si è partiti:

dati, sistema (swap e fail2ban, solo su server vuoti), Docker, nginx, certificato per il dominio (se indicato), configurazione, download, avvio, amministratore, permessi, esecuzione del codice, verifica finale.

Ogni passo mostra anche le sue sotto-operazioni (le immagini una per una, Python, Node e Bun, i container che si avviano…), ciascuna con la sua barra: percentuale vera dove si può misurare (strati scaricati, megabyte copiati), barra che scorre dove no. Nel terminale le stesse sotto-operazioni compaiono man mano che finiscono.

Se un passo non riesce, la pagina dice quale e perché; «Riprova» riparte dall'inizio e salta ciò che c'è già. Se l'esecuzione del codice non si attiva, la chat funziona lo stesso e lo dice con un avviso.

## Tre modi di partire

**1. Server nuovo, riga «user data».** Chi crea il VPS incolla nel campo «user data» (o «cloud-init») le righe prodotte da `pagina/riga/`. Contengono un codice di accesso generato nel browser e l'impronta di `scarica.sh`. Al primo avvio il server scarica il rilascio, ne verifica la firma, si controlla e, se è adatto, ottiene un certificato Let's Encrypt sul proprio indirizzo IP. Poi la procedura è su `https://IP/accesso/`.

**2. Console, come root.** Stessa cosa, incollando la riga «console». Il codice di accesso compare sul terminale. Su un server già in uso, da qui passano l'avviso, le due conferme e la parola da scrivere.

**3. Cartella web.** Per chi ha già un sito su nginx in https e preferisce FileZilla: la cartella `liberanos-installa` va caricata nel sito, la pagina chiede di dimostrare la proprietà (un file con un nome dato), raccoglie la prima conferma e mostra un solo comando da eseguire come root. La seconda conferma, la parola e il sottodominio si danno di nuovo nella pagina, dopo il controllo completo. Alla fine la cartella si cancella da sola, solo se contiene esclusivamente i file di Liberanos.

## Cosa decide il controllo

| Esito | Cosa succede |
|---|---|
| Server vuoto, adatto | Certificato sull'IP, servizio su 80 e 443 |
| Già in uso con nginx | Avviso, due conferme, parola; un solo file nginx per un sottodominio, certificato sul sottodominio, servizio su 127.0.0.1 |
| Già in uso senza server web (solo container) | Avviso, due conferme, parola; poi come il server vuoto |
| Pannelli, Apache/Caddy/altro sulle porte web, nginx non standard | Blocco |
| Qualsiasi voce rossa | Blocco, niente scritto su disco (tutto in /run) |

Prima di tutto Liberanos si procura da solo i programmi di base che mancano (curl, python3, openssl, certificati, iproute2…): chi parte da un server nudo non deve sapere cosa siano. È l'unica cosa che si installa prima del controllo, ed è annunciata sul terminale; il disinstallatore non la toglie, perché senza quei programmi il sistema stesso non sta in piedi. Per il resto, finché il controllo non è superato, sul disco non si scrive nulla. Dopo, ogni modifica finisce in `/var/lib/liberanos/modifiche.log` e `avvio/disinstalla.sh` la ripercorre a ritroso.

## Provare questa versione

Lo zip va appoggiato in `/root` di un VPS di prova (Ubuntu 24.04 o 26.04, Debian 12 o 13). Lo zip serve solo a noi per provare: il cliente parte dalla riga di avvio, che scarica un .tar.gz firmato e non chiede nulla. Per aprire lo zip serve `unzip`, che sui server appena creati spesso manca (`apt-get install -y unzip`).

**Server con la 0.3.1 già installata** (aggiornamento, conserva chat, account e chiavi):

```
cd /root && unzip -o liberanos-0.3.4.zip
bash /root/liberanos-0.3.4/avvio/aggiorna.sh --applica --da /root/liberanos-0.3.4
cat /opt/liberanos/attuale/VERSIONE                                   # atteso: 0.3.4
systemctl list-units 'liberanos-*' --no-pager
```

**Server nuovo**, solo controllo, senza modificare nulla:

```
cd /root && unzip -o liberanos-0.3.4.zip
bash /root/liberanos-0.3.4/avvio/avvia.sh --solo-controllo
```

Percorso completo su un VPS **vuoto** (prende le porte 80 e 443):

```
bash /root/liberanos-0.3.4/avvio/avvia.sh
```

Poi nel browser `https://IP/benvenuto/`, codice di accesso, i passi da 3 a 8 e «Installa la chat». Controlli dal terminale, durante e dopo:

```
systemctl status liberanos-esegui.path liberanos-azioni.path liberanos-procedura --no-pager
tail -f /var/log/liberanos/installazione.log
tail -f /var/log/liberanos/cruscotto.log
docker ps --format '{{.Names}}  {{.Status}}'
cat /etc/liberanos/chat.conf
cat /var/lib/liberanos/modifiche.log
```

Il codice di accesso compare sul terminale. In alternativa lo si sceglie prima: `LIBERANOS_CODICE='ABCD-EFGH-JKLM' bash ...`.

Su un VPS **già in uso con nginx** serve prima un record A per il sottodominio che punti al server; poi lo stesso comando, da terminale.

Copia di sicurezza e ripristino dal terminale:

```
bash /opt/liberanos/attuale/avvio/copia_sicurezza.sh
ls -l /var/lib/liberanos/salvataggi/
bash /opt/liberanos/attuale/avvio/ripristina.sh /var/lib/liberanos/salvataggi/liberanos-copia-AAAAMMGG-HHMMSS.tar.gz
```

Per tornare indietro (anche dal Cruscotto, sezione Disinstalla):

```
bash /opt/liberanos/attuale/avvio/disinstalla.sh
ls -d /opt/liberanos /var/lib/liberanos /etc/liberanos 2>&1 | grep -c 'No such'   # atteso: 3
```

Simulare un guasto del controllo, per vedere come viene segnalato:

```
LIBERANOS_PROVA_GUASTO=errore:6 bash /root/liberanos-0.3.4/avvio/avvia.sh --solo-controllo
LIBERANOS_PROVA_GUASTO=fermo:9 LIBERANOS_LIMITE_FERMO=30 bash /root/liberanos-0.3.4/avvio/avvia.sh --solo-controllo
```

## Pubblicare un rilascio firmato

**Da Windows** (senza WSL) basta uno script PowerShell. Servono Git per Windows, che porta con sé openssl e tar, e GitHub CLI:

```
winget install --id Git.Git
winget install --id GitHub.cli
```

Poi, in una nuova finestra di PowerShell:

```
git config --global user.name "Nome Cognome"
git config --global user.email indirizzo@esempio.it
gh auth login
cd C:\Progetti\liberanos
powershell -ExecutionPolicy Bypass -File strumenti\pubblica.ps1 -Repository lomazzi/liberanos -SoloRilascio
powershell -ExecutionPolicy Bypass -File strumenti\pubblica.ps1 -Repository lomazzi/liberanos
```

La prima riga con `-SoloRilascio` è una prova: crea la chiave di firma (solo la prima volta, in `%USERPROFILE%\.liberanos\firma.pem`, leggibile solo dall'utente), prepara `dist\` e `docs\` e verifica la firma, senza toccare GitHub. La seconda fa tutto: commit, repository pubblico (creato se manca), release `vX.Y.Z` con i file firmati, GitHub Pages dal ramo `main`, cartella `/docs`. Alla fine scarica `scarica.sh` dalla release e ne confronta l'impronta con quella della pagina.

**Da Linux o Mac**:

```
bash strumenti/genera_chiavi.sh                 # una volta sola
bash strumenti/crea_rilascio.sh lomazzi/liberanos
```

e poi a mano commit, push e caricamento dei file di `dist/` nella release `vX`.

In tutti e due i casi la chiave privata non va nel repository: va custodita, con una copia offline. Chi ce l'ha firma rilasci a nome dell'autore; chi la perde non può più aggiornare le installazioni esistenti, che accettano solo quella chiave.

Una release pubblicata non si sovrascrive: i server che l'hanno scaricata ne conoscono le impronte. Per correggere si fa una versione nuova.

La catena di fiducia: la riga controlla l'impronta di `scarica.sh`, `scarica.sh` contiene la chiave pubblica, la chiave verifica `SHA256SUMS`, `SHA256SUMS` verifica il pacchetto. Se un anello non torna, non si esegue niente.

Il file `.gitattributes` tiene tutti i file di testo con fine riga LF anche su Windows: con CRLF gli script bash non girano e l'impronta di `scarica.sh` non tornerebbe.

## Cartelle

```
avvio/          avvia.sh (partenza), scarica.sh (download firmato), disinstalla.sh,
                installa_chat.sh (installazione della chat), componi.py (file della chat),
                azioni.sh e cruscotto.py (richieste del Cruscotto, lato root),
                copia_sicurezza.sh, ripristina.sh, aggiorna.sh, diagnosi.sh,
                comune.sh, sorveglia.sh, certificato.sh, nginx.sh, consenso.sh, servizio.sh,
                dopo_rinnovo.sh, aiuti.py
controllo/      controllo.sh: le 13 verifiche, senza toccare nulla
servizio/       servizio.py: pagine, verifiche Let's Encrypt, accesso con codice;
                procedura.py: i passi della procedura guidata e il ricontrollo lato root;
                cruscotto.py: coda delle richieste e download per il Cruscotto
chat/           docker-compose.yml della chat, file della sandbox del codice
pagina/         comune (tema, logo, lingue, bandiere), controllo, benvenuto, accesso, procedura, cruscotto, riga
cartella-web/   liberanos-installa (pagina PHP per l'installazione da FTP)
lingue/         it (riferimento), en, fr, de; istruzioni in lingue/LEGGIMI.md
strumenti/      genera_chiavi.sh, crea_rilascio.sh (Linux/Mac), pubblica.ps1 (Windows)
docs/           la pagina pubblica della riga di avvio, generata a ogni rilascio per GitHub Pages
```

## Licenza

PolyForm Noncommercial 1.0.0, testo in `LICENSE`. L'uso commerciale resta riservato all'autore.
