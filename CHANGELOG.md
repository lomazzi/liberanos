# Registro delle versioni

## 0.3.3 - 26/12/2026

- Cruscotto completo su `/cruscotto/`: panoramica (spesa OpenRouter, tetto della chiave, memoria, disco, programmi della chat, ultime operazioni), nome, aspetto e stile delle risposte, modelli e prezzi (anche a mano), chiavi, potenziamenti con matrice per account, account, copie di sicurezza, aggiornamenti firmati, rapporto diagnostico, disinstallazione.
- Le richieste del Cruscotto passano da una coda: il servizio senza privilegi scrive un file, systemd avvia `azioni.sh` come root, che ricontrolla e applica un passo alla volta. Ogni operazione mostra passi e sotto-operazioni come l'installazione; un errore dice il passo e il motivo e non lascia nulla a metà.
- Account dal Cruscotto: creazione (password da stdin), nuova password (hash fatto dalla stessa libreria di LibreChat, sessioni chiuse), amministratori, eliminazione; l'ultimo amministratore resta.
- Copie di sicurezza ogni notte e a mano: MongoDB, indici pgvector, file e configurazione in un solo .tar.gz in `/var/lib/liberanos/salvataggi`, scaricabile dal Cruscotto. Spazio controllato prima di partire, con le cifre nel messaggio. Ripristino dal terminale (`ripristina.sh`) con parola di conferma.
- Aggiornamenti: `aggiorna.sh` controlla le release firmate sul repository, verifica la firma, installa accanto alla versione attuale, riscrive i servizi e riallinea la chat; la versione precedente resta per tornare indietro. Si può aggiornare anche da una cartella locale (`--da`).
- Rapporto diagnostico con chiavi, gettoni ed email mascherati.
- Stato del Cruscotto riletto ogni dieci minuti e dopo ogni operazione; le copie e i rapporti sono leggibili dal servizio solo tramite il gruppo `liberanos-copie`.
- La password di MongoDB non passa più tra gli argomenti dei comandi: gli script si autenticano dentro il container con le sue variabili, mongodump e mongorestore la leggono da un file temporaneo del container.
- Logo di Liberanos nelle pagine, icona nella barra in alto e favicon.
- Pubblicazione da Windows con `strumenti/pubblica.ps1`: chiave di firma, rilascio firmato, repository, release e GitHub Pages in un solo comando. La pagina della riga di avvio si genera in `docs/` anche da `crea_rilascio.sh`. `.gitattributes` tiene il fine riga LF.

## 0.3.2 - 26/12/2026

- Potenziamenti facoltativi, decisi dall'amministratore: ricerca sul web con riordino Jina o Cohere, domande sui documenti (RAG con pgvector e rag_api, indici tramite OpenRouter o OpenAI; solo versione completa), lettura dei documenti scansionati con Mistral OCR, voce (dettatura e lettura), immagini (OpenAI, Gemini o Flux), calcoli con Wolfram|Alpha. Le chiavi si verificano prima di essere usate, dove il servizio lo permette.
- Permessi per account: ogni combinazione diventa un ruolo di LibreChat; c'è una riga per gli account nuovi; gli amministratori hanno sempre tutto. Gli assistenti pronti «Immagini» e «Calcoli» si creano a nome dell'amministratore e si condividono solo con i ruoli che li hanno.
- Stile delle risposte comune a tutti i modelli, prima delle loro istruzioni.


## 0.3.1 - 25/12/2026

- Installazione più parlante: ogni passo elenca le sue sotto-operazioni, ognuna con segno, nota e barra. Le immagini si scaricano una alla volta con la percentuale degli strati; Python, Node.js e Bun della sandbox si copiano uno alla volta con i megabyte; i container in avvio mostrano stato e secondi; anche Docker, nginx, amministratore e verifica finale hanno le loro righe.
- Nel terminale le sotto-operazioni compaiono man mano che finiscono, sotto il loro passo; la rotellina dice quella in corso con la percentuale.

## 0.3.0 - 25/12/2026

- Procedura guidata completa nel browser, passi da 3 a 8: nome, frase di benvenuto e logo della chat; chiave OpenRouter verificata subito (con il tetto di spesa della chiave) e chiave Tavily facoltativa verificata con una ricerca; modelli scelti dall'elenco di OpenRouter con i prezzi letti al momento (consigliati e elenco completo con ricerca, uno predefinito, nomi modificabili); amministratore; dominio facoltativo, controllato nel DNS; riepilogo e installazione.
- Ogni salvataggio e ogni verifica mostrano una barra che scorre, cosa si sta facendo e i secondi trascorsi.
- Installazione della chat (installa_chat.sh) avviata da systemd quando la pagina lo chiede: il servizio della pagina resta senza privilegi, root rilegge e ricontrolla i dati prima di usarli. Dodici passi visibili nella pagina e nel terminale di partenza, con «Riprova» che salta ciò che c'è già.
- Server vuoto: memoria virtuale e fail2ban; Docker dai pacchetti del sistema (o dal repository ufficiale come ultima strada); nginx prende 80 e 443 con lo stesso certificato, la chat su /, la procedura su /cruscotto/. Dominio facoltativo con certificato proprio; se non va, la chat resta sull'IP con un avviso.
- Server già in uso: il file nginx del sottodominio diventa quello della chat; gli altri siti non si toccano.
- Versione completa: esecuzione del codice in NsJail solo per l'amministratore; se non parte, la chat funziona senza.
- Password dell'amministratore passata alla chat da stdin, mai tra gli argomenti; a installazione finita password e chiavi spariscono dalla cartella della pagina.
- Le sessioni della pagina sopravvivono ai riavvii del servizio. I rinnovi dei certificati passano da dopo_rinnovo.sh, che sa chi usa il certificato.
- I programmi di base che mancano (curl, python3, openssl, certificati, iproute2, util-linux…) si installano da soli, con l'attesa visibile, prima di usarli: nelle righe di avvio, in scarica.sh e in avvia.sh. apt aspetta fino a 10 minuti se gli aggiornamenti automatici di un server appena nato tengono il blocco.
- disinstalla.sh toglie anche la chat (container, volumi, immagini, dati), la memoria virtuale e rimette il sito predefinito di nginx.

## 0.2.3 - 25/12/2026

- Rotellina | / - \ con i secondi trascorsi durante ogni attesa sul terminale: controllo, certbot, certificato, avvio del servizio, passaggio a https, attese della cartella web. A lavoro finito resta [OK ] oppure [ X ].
- Gli indirizzi senza slash finale (/benvenuto, /accesso, /controllo) rimandano alla versione con lo slash; un indirizzo sbagliato mostra una pagina «non trovata» con il ritorno all'inizio, non più una pagina bianca.

## 0.2.2 - 25/12/2026

- Pagina di benvenuto all'apertura della procedura: logo, cosa farà la procedura passo per passo, cosa serve, cosa sapere; lingua scelta in alto (predefinita quella del browser). «Prosegui» si attiva solo dopo aver letto fino in fondo; «Esci» spiega come rimuovere la preparazione o cancellare il server.
- Pagina finale della versione di prova riscritta: non sembra più un lavoro in corso («prossima versione» al posto di «in preparazione»).
- Il passo 3 diventa «Chiavi dei servizi» (OpenRouter e potenziamenti facoltativi).
- Gli elementi nascosti non compaiono più come riquadri vuoti.

## 0.2.1 - 25/12/2026

- Il controllo scambiava la propria pagina del rapporto (in ascolto sulla porta 80) per un altro server web e bloccava un server vuoto: ora la riconosce e la ignora. Trovato nella prima prova su un VPS reale (Ubuntu 26.04).
- Sul terminale un passo poteva comparire due volte: lettura e conteggio dei passi ora avvengono insieme.

## 0.2.0 - 25/12/2026

Pacchetto rifatto per intero.

- Il controllo distingue server vuoto, server già in uso gestibile (nginx, oppure solo container) e blocco; su un server in uso misura la memoria libera e non promette modifiche a swap e ora di sistema.
- avvia.sh: un solo punto di partenza per riga «user data», console e cartella web. Fino al superamento del controllo tutto resta in /run.
- scarica.sh: download del rilascio verificato con firma Ed25519 (OpenSSL); la riga di avvio verifica a sua volta l'impronta di scarica.sh.
- Certificato Let's Encrypt sull'indirizzo IP (profilo shortlived) o sul sottodominio, con certbot in cartella e configurazione proprie; rinnovo automatico.
- Servizio della procedura in https con codice di accesso (scrypt), limiti sui tentativi, controllo dell'origine; con systemd gira con utente dinamico e credenziali passate da systemd.
- Server già in uso: avviso, due conferme, parola tradotta (INSTALLA, INSTALL, INSTALLER, INSTALLIEREN), registro dell'accettazione in /var/lib/liberanos/accettazione.json.
- nginx: un solo file per il sottodominio, provato prima di ogni ricarica, ripristino automatico se qualcosa non va.
- Cartella web (PHP): prova di proprietà con file da caricare, primo controllo, comando root con gettone, seconda conferma dopo il controllo completo, rimozione finale blindata.
- Pagina della riga di avvio con codice generato nel browser.
- disinstalla.sh: annulla a ritroso le modifiche registrate.
- Strumenti per generare la chiave di firma e preparare i rilasci.

## 0.1.1 - 25/12/2026

- Avanzamento visibile: barra e «Passo N di 13» nel browser, con le voci che compaiono man mano; sul terminale una riga per ogni passo (e per ogni servizio contattato).
- Ogni comando esterno ha un limite di tempo. Se un passo resta immobile per 2 minuti, o il controllo supera i 7 minuti, viene fermato con tutti i suoi processi.
- Errori chiari: riquadro rosso con il passo in cui si è fermato, il dettaglio tecnico e le voci già verificate; lo stesso sul terminale e nel testo di «Copia rapporto».
- Avviso nella pagina se il server smette di rispondere, e avviso giallo se un passo dura più del previsto.
- Velocità del disco non misurabile: ora viene segnalata invece di sparire dal rapporto.
- Per provare le segnalazioni: LIBERANOS_PROVA_GUASTO=errore:6 oppure fermo:9 (dalla 0.2.0 con avvia.sh --solo-controllo).

## 0.1.0 - 25/12/2026

Prima base di Liberanos, nata dall'esperienza di ISIDORO (dicembre 2026).

- Controllo del server: verifica sistema, virtualizzazione, processore, memoria, disco, porte libere, kernel, connessioni, indirizzo, ora, swap e velocità del disco, senza modificare nulla. Esito: installazione completa, versione leggera o blocco.
- Pagina del rapporto temporanea (in RAM, si spegne da sola) con voci verdi, gialle e rosse e pulsante «Copia rapporto». Lo stesso rapporto compare anche sul terminale.
- Sistema delle lingue: italiano di riferimento, inglese, francese e tedesco; selettore con bandiera; istruzioni e verifica per aggiungere nuove lingue.
