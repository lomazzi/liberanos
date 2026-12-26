# Registro delle versioni

## 0.3.5 - 26/12/2026

- Certificato: se Let's Encrypt rifiuta, adesso si vede il motivo vero e non più solo «An unexpected error occurred». Per il limite di 5 certificati in 7 giorni sullo stesso indirizzo IP viene detto quando si sblocca e cosa fare.
- Le righe per il campo «user data» girano in una sottoshell: se finiscono per sbaglio in una console SSH, il codice di accesso non resta esportato nella shell.
- Nella pagina della riga di avvio i due pulsanti «Copia» sono uguali, bianchi.

## 0.3.4 - 26/12/2026

- Nuovo logo e nuova icona: il gabbiano con la chiave. Nella barra in alto l'icona va direttamente sul blu, nelle favicon resta su fondo bianco.
- In italiano tutte le pagine e i messaggi danno del tu, in tedesco del «du». Il francese resta al «vous».
- Corretto: all'avvio compariva un errore di `find` sulla cartella `lingue/bandiere`, che nel repository mancava perché vuota. Innocuo, ma non deve comparire.

## 0.3.3 - 26/12/2026

**Cruscotto**

- Il Cruscotto (`/cruscotto/`) adesso è completo. Nella panoramica si vedono spesa su OpenRouter, tetto della chiave, RAM, disco, stato dei container e ultime operazioni; i dati si aggiornano ogni 10 minuti e dopo ogni modifica.
- Si cambiano nome, logo e frase di benvenuto della chat, e lo stile delle risposte. Ci sono quattro stili di partenza (formale, cordiale, conciso, didattico) da modificare a piacere.
- Modelli: aggiunta, rimozione, nome mostrato, predefinito. Se non si vuole il prezzo di OpenRouter lo si può scrivere a mano.
- Account: creazione, cambio password, nomina o rimozione di un amministratore, eliminazione. L'ultimo amministratore non si può togliere.
- Le modifiche non le esegue la pagina. La pagina lascia una richiesta, systemd lancia `azioni.sh` come root, che ricontrolla i dati e la esegue. Nel frattempo si vedono passi e sotto-passi come nell'installazione, e se qualcosa va storto si vede dove e perché.

**Copie, aggiornamenti, diagnosi**

- Copia di sicurezza automatica ogni notte, più quelle fatte a mano. Contiene MongoDB, indici dei documenti, file caricati e configurazione. Le copie stanno in `/var/lib/liberanos/salvataggi` e si scaricano dal Cruscotto. Prima di partire viene controllato lo spazio libero.
- Il ripristino si fa solo da terminale con `ripristina.sh`, di proposito, perché sovrascrive tutto.
- `aggiorna.sh` cerca le nuove release su GitHub, controlla la firma e installa la versione nuova lasciando sul server la precedente. Con `--da` aggiorna da una cartella locale.
- Rapporto diagnostico da scaricare e mandare a chi fa assistenza, con chiavi, token ed email oscurati.

**Altro**

- La password di MongoDB resta dentro il container e non compare tra gli argomenti dei comandi.
- Logo nelle pagine, icona in alto e favicon.
- `strumenti/pubblica.ps1` per pubblicare i rilasci da Windows. Aggiunto `.gitattributes` per tenere i file con fine riga LF.

## 0.3.2 - 26/12/2026

- Potenziamenti facoltativi, decisi dall'amministratore: ricerca web con Tavily (e riordino dei risultati con Jina o Cohere), domande sui documenti (RAG con pgvector e rag_api, solo versione completa), OCR con Mistral, voce con OpenAI, immagini con OpenAI, Gemini o Flux, calcoli con Wolfram|Alpha.
- Le chiavi dei potenziamenti vengono provate prima di salvarle, dove il servizio lo permette.
- Permessi per account: l'amministratore sceglie chi può usare cosa, e c'è una riga per gli account nuovi. Gli amministratori hanno sempre tutto.
- Assistenti già pronti «Immagini» e «Calcoli», visibili solo a chi ha il permesso.
- Stile delle risposte comune a tutti i modelli.

## 0.3.1 - 25/12/2026

- Durante l'installazione ogni passo mostra le sue sotto-operazioni con una barra propria: le immagini scaricate una per una, Python, Node.js e Bun copiati uno per uno, i container che partono.
- Anche nel terminale le sotto-operazioni compaiono man mano.

## 0.3.0 - 25/12/2026

- Procedura guidata completa nel browser, passi da 3 a 8: nome e logo, chiave OpenRouter verificata subito, chiave Tavily facoltativa, modelli scelti dall'elenco di OpenRouter con i prezzi aggiornati, amministratore, dominio facoltativo.
- Installazione della chat con `installa_chat.sh`, lanciato da systemd quando la pagina lo chiede. La pagina gira senza privilegi e root ricontrolla i dati prima di usarli. Dodici passi visibili nella pagina e nel terminale; «Riprova» salta quello che è già fatto.
- Server vuoto: swap, fail2ban, Docker, nginx su 80 e 443, chat su `/` e procedura su `/cruscotto/`. Il dominio è facoltativo e ha un certificato suo.
- Server già in uso: si modifica solo il file nginx del sottodominio, gli altri siti restano come sono.
- Versione completa: esecuzione del codice in NsJail, solo per l'amministratore. Se non parte, la chat funziona lo stesso.
- La password dell'amministratore arriva a LibreChat via stdin. Finita l'installazione, password e chiavi vengono cancellate dalla cartella della pagina.
- I programmi di base che mancano (curl, python3, openssl, certificati…) vengono installati prima di usarli. Se apt è occupato dagli aggiornamenti automatici aspetta fino a 10 minuti.
- `disinstalla.sh` toglie anche la chat con i suoi dati e lo swap, e rimette il sito predefinito di nginx.

## 0.2.3 - 25/12/2026

- Spinner con i secondi trascorsi in ogni attesa sul terminale, con [OK ] o [ X ] alla fine.
- Gli indirizzi senza la barra finale (/benvenuto, /accesso, /controllo) funzionano. Un indirizzo sbagliato porta a una pagina «non trovata» e non più a una pagina bianca.

## 0.2.2 - 25/12/2026

- Pagina di benvenuto: cosa farà la procedura, cosa serve, scelta della lingua. «Prosegui» si attiva solo dopo aver letto fino in fondo, «Esci» spiega come togliere tutto.
- Il passo 3 si chiama «Chiavi dei servizi».
- Corretti i riquadri vuoti che comparivano al posto degli elementi nascosti.

## 0.2.1 - 25/12/2026

- Corretto: il controllo scambiava la propria pagina del rapporto (sulla porta 80) per un altro server web e bloccava un server vuoto. Visto alla prima prova su un VPS vero con Ubuntu 26.04.
- Corretto: nel terminale un passo poteva comparire due volte.

## 0.2.0 - 25/12/2026

Pacchetto rifatto da capo.

- Il controllo distingue server vuoto, server già in uso (con nginx o solo container) e server non adatto.
- `avvia.sh` è l'unico punto di partenza per riga «user data», console e cartella web. Finché il controllo non è superato non si scrive nulla fuori da `/run`.
- `scarica.sh` scarica il rilascio e ne verifica la firma Ed25519; la riga di avvio verifica prima l'impronta di `scarica.sh`.
- Certificato Let's Encrypt sull'IP o sul sottodominio, con certbot in una cartella sua e rinnovo automatico.
- Procedura in https con codice di accesso (scrypt), limite ai tentativi e controllo dell'origine.
- Server già in uso: avviso, due conferme e parola da scrivere (INSTALLA, INSTALL, INSTALLER, INSTALLIEREN).
- nginx: un solo file per il sottodominio, provato prima di ricaricare, rimesso com'era se qualcosa non va.
- Cartella web in PHP per chi installa via FTP.
- Pagina della riga di avvio, con il codice generato nel browser.
- `disinstalla.sh` annulla le modifiche registrate, dall'ultima alla prima.
- Script per creare la chiave di firma e preparare i rilasci.

## 0.1.1 - 25/12/2026

- Avanzamento visibile nel browser (barra e «Passo N di 13») e nel terminale.
- Limite di tempo su ogni comando esterno: un passo fermo da 2 minuti, o un controllo che supera i 7, viene interrotto.
- Gli errori dicono in quale passo si è fermato e perché, nella pagina, nel terminale e in «Copia rapporto».
- Per provare le segnalazioni di errore: `LIBERANOS_PROVA_GUASTO=errore:6` oppure `fermo:9`.

## 0.1.0 - 25/12/2026

Prima base di Liberanos, partendo da quello che avevo fatto con ISIDORO.

- Controllo del server (sistema, processore, memoria, disco, porte, rete, ora, swap) senza modificare nulla. Esito: versione completa, versione leggera o blocco.
- Pagina del rapporto temporanea, con voci verdi, gialle e rosse e il pulsante «Copia rapporto». Lo stesso rapporto compare nel terminale.
- Lingue: italiano di riferimento, inglese, francese e tedesco, con selettore e bandiere.
