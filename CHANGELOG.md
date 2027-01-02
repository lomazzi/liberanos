# Registro delle versioni

## 0.5.0 - 01/01/2027

- Liberanos è fornito con licenza PolyForm Noncommercial 1.0.0 ed è inteso per essere installato solo ed esclusivamente su server vuoti, cioè appena creati e che non contengono ancora dati dell'utente: deve essere la prima installazione su un VPS appena acquistato. Se vengono rilevati siti, pannelli, database o altri servizi, la procedura si ferma senza modificare nulla e non prosegue.
- In ogni caso non installare mai questo software su macchine che ospitano già dati personali, progetti o configurazioni: l'installazione su server non vergini è categoricamente sconsigliata e la procedura non la consente. Chi modifica il software per aggirare questo controllo lo fa a proprio esclusivo rischio e responsabilità.
- Il controllo iniziale riconosce anche i database (MySQL, MariaDB, PostgreSQL, MongoDB, Redis), i servizi in ascolto verso l'esterno oltre a ssh e i contenuti in /var/www.
- La pagina della riga di avvio riporta la stessa avvertenza.

## 0.4.2 - 28/12/2026

- IBAN italiano riconosciuto anche senza la sigla IT davanti (es. «60X0542811101000000123456»): vale se con IT, o SM per San Marino, supera il controllo modulo 97. Riconosciuto anche con uno spazio dopo la sigla («IT 60 X054…»). Prima un IBAN scritto così partiva in chiaro e, restando nella storia, ripartiva a ogni messaggio successivo.
- Partita IVA annunciata in più modi: «piva», «IVA», «la mia P.IVA è…», «MwSt-Nr.», e anche con la parola dopo il numero («01114601006 è la mia partita IVA», «01114601006 (P.IVA)»). Undici cifre senza nessuna di queste parole restano un codice.
- Un dato riconosciuto in un punto della conversazione vale per tutta la conversazione: dove ricompare scritto in un modo che da solo non si riconoscerebbe (senza la parola che lo annuncia, senza sigla del paese, con o senza spazi) prende lo stesso segnaposto. Vale nelle parti della richiesta in cui vale la regola che l'ha riconosciuto.
- Nuova regola in fondo alla tabella, «Qualsiasi codice lungo (prudente)»: copre ogni codice di almeno 9 lettere e cifre che nessuna regola sopra ha lasciato passare, per i dati che nessun riconoscitore conosce. Spenta nel profilo Generale, accesa nel nuovo profilo «Prudente», dove passano solo i codici annunciati o dichiarati.
- Lo stesso IBAN scritto con e senza sigla del paese prende un solo segnaposto.

## 0.4.1 - 28/12/2026

- Chat: l'interruttore dell'anonimizzazione non finisce più sotto il piè di pagina di LibreChat. Il piè di pagina sta in posizione assoluta nello spazio sotto la casella: quando la conversazione si allungava, copriva l'interruttore (che non si poteva più cliccare) e le due scritte si sovrapponevano. Adesso l'interruttore misura il piè di pagina e si alza quanto serve, anche quando la finestra cambia misura; tutti e due restano leggibili.

## 0.4.0 - 28/12/2026

**Guardrail, sezione Anonimizzazione**

- Nuovo servizio Guardrail tra la chat e OpenRouter, in un container suo sulla rete interna (`guardrail:8090`), senza porte verso l'esterno. LibreChat e il RAG non parlano più direttamente con i fornitori: tutto quello che esce dal server passa da lì.
- I dati sensibili diventano segnaposto come `[IBAN_1]` o `[PASSWORD_1]` prima di partire, e nella risposta tornano i valori veri. Lo stesso dato prende sempre lo stesso segnaposto all'interno di una richiesta; la tabella dei valori sta in memoria solo per la durata della richiesta, su disco non resta niente.
- Un motore a regole, come un firewall ma sui testi. Le regole stanno in una tabella ordinata e per ogni tratto di testo decide la prima che lo prende: quelle sotto non lo toccano più. Così una regola «Lascia passare» messa in alto protegge i codici aziendali dalle regole che oscurano, e l'ordine si cambia con due frecce.
- Ogni regola dice cosa cerca (un riconoscitore di serie, un elenco di parole, una maschera con `#` `@` `?` `*`, un'espressione regolare Python con l'eventuale gruppo che indica la sola parte da decidere), con quali controlli (mod 97, Luhn, codice fiscale, partita IVA, codici GS1, lunghezza minima e massima), in quale contesto (parole subito prima o entro una distanza, parole che escludono, parole dopo; nei dati JSON conta anche il nome del campo), in quali parti della richiesta (messaggi di chi scrive, risposte precedenti, istruzioni di sistema e degli agenti, argomenti e risultati degli strumenti, indici dei documenti) e cosa fare: oscurare con un'etichetta scelta (`[MATRICOLA_1]`), lasciar passare, fermare il messaggio o solo contare, per provare una regola prima di accenderla.
- Riconoscitori di serie: IBAN (con mod 97), carte di pagamento (circuiti veri + Luhn, solo 15, 16 e 19 cifre), codice fiscale (con carattere di controllo), partita IVA (cifra di controllo e codice dell'ufficio, solo se annunciata), password e PIN, chiavi API e gettoni noti, chiavi private, email, telefoni (solo nelle forme vere), codici a barre GS1 e un codice generico per le regole che proteggono articoli, documenti e riferimenti.
- Le regole di serie sono visibili e modificabili come tutte le altre, e partono da tre profili: «Generale», «Logistica e magazzino» (codici a barre, colli e spedizioni sempre liberi, carte solo se annunciate) e «Studio professionale» (recapiti coperti, riferimenti di pratica liberi). Le regole si esportano e si importano in JSON.
- Codici aziendali al riparo di serie: un numero subito dopo una delle 107 parole che annunciano un codice («art.», «SKU», «EAN», «DDT», «bolla», «fattura», «offerta», «ordine», «rif.», «lotto», «IMEI»… anche in inglese, francese e tedesco, e come chiavi JSON tipo `codice_articolo`) resta com'è, perché un agente che li deve abbinare li ritrovi. Su numeri e codici GS1 a caso zero falsi allarmi, tranne i numeri di 16 e 19 cifre scritti da soli (3,8% e 2,8%), indistinguibili da una carta vera: per quelli basta una regola «Lascia passare» o le parole davanti.
- Le regole scritte a mano non possono bloccare il servizio: ogni richiesta si controlla in un processo a parte con un tempo massimo (10 secondi di serie). Se una regola si incastra il messaggio non parte, e chi scrive e il registro sanno quale regola. Al salvataggio ogni espressione viene messa alla prova su testi costruiti apposta, e quelle lente sono rifiutate con il loro nome; quelle con quantificatori annidati, rimandi a gruppi o che prendono il vuoto non passano nemmeno.
- Esempi per regola: «da prendere» e «da non prendere». Al salvataggio ogni regola accesa li prova con tutte le regole che ha davanti, e se un esempio lo decide un'altra regola il salvataggio dice quale.
- Più di 50.000 dati da coprire in un solo testo: il messaggio si ferma, invece di partire coperto a metà.
- Interruttore sotto la casella della chat: spegne l'anonimizzazione per la conversazione aperta, per esempio per contare gli IBAN di un PDF con migliaia di codici fiscali. Prima di spegnere chiede conferma; ogni nuova conversazione riparte accesa. Il servizio chiede a LibreChat chi è l'utente e se ne ha il permesso, poi rilascia un lasciapassare firmato e valido 15 minuti che viaggia nel messaggio come caratteri invisibili; il Guardrail lo verifica e lo toglie prima di inoltrare. Dalla dashboard si sceglie chi può usare l'interruttore (tutti, solo gli amministratori, gli amministratori e gli account spuntati, nessuno) e se le regole «Ferma» valgono anche con l'anonimizzazione spenta (di serie sì).
- Gli strumenti che lavorano su questo server (codice, file, ricerca nei documenti, domande all'utente) ricevono i valori veri; quelli esterni (ricerca web, immagini, Wolfram) ricevono i segnaposto. L'elenco si cambia dalla dashboard.
- Immagini, audio e file mandati così come sono al modello non si possono leggere: di serie passano, oppure si fermano.
- Se le impostazioni mancano o sono rovinate il Guardrail non fa passare niente, e la chat si ferma con un messaggio. Spegnerlo è una scelta dell'amministratore e i messaggi passano così come sono.
- I `filters` di LibreChat restano spenti: in 0.8.9 l'azione `redact` non rimette i valori nelle risposte e blocca i messaggi modificati o con allegati.

**Dashboard**

- Nuova sezione Guardrail: interruttore generale, Anonimizzazione con la tabella delle regole (una scheda per regola, frecce per l'ordine, duplica, elimina, profili, esporta e importa), interruttore nella chat con gli account, approvazione, allegati, strumenti, tempo massimo. La prova mostra cosa arriverebbe all'AI con le regole della pagina, anche prima di applicarle, e per ogni tratto quale regola l'ha deciso. Le modifiche valgono subito, senza riavviare la chat.
- Contatori: dati oscurati oggi e negli ultimi 7 giorni, messaggi fermati, messaggi inviati senza anonimizzazione, e per ogni regola i tratti decisi negli ultimi 7 giorni. Solo numeri, mai i valori.
- Dopo un salvataggio rifiutato (un'espressione lenta, un esempio che non torna) le modifiche restano nel modulo, e l'errore nomina la regola da correggere.

**Altro**

- Gli aggiornamenti ricopiano anche il `docker-compose.yml` della chat: prima restava quello dell'installazione.
- Il rapporto diagnostico riporta stato e ultime righe del Guardrail; la copia di sicurezza ne contiene le impostazioni, e il ripristino le riallinea al server.
- Al primo certificato il terminale non mostra più l'errore su `certbot.log` che non esiste ancora.
- Nella pagina di benvenuto il tempo dell'installazione è «dai 15 ai 30 minuti».
- `strumenti/prove_guardrail.py`: prove del riconoscimento, del motore a regole e del servizio contro un OpenRouter finto.

## 0.3.6 - 26/12/2026

- «Dashboard» non si traduce più: si chiama così in tutte le lingue, e l'indirizzo è `/dashboard/`. Il vecchio `/cruscotto/` rimanda lì.
- Nella chat, in Impostazioni, la voce che apre la dashboard si chiama «Admin» e il pulsante mostra solo ingranaggio e tre puntini, in blu scuro.
- Footer della chat: «Powered by Liberanos © Lomazzi Federico».
- Lo spinner nel terminale non va più a capo quando il testo è più largo della finestra (PuTTY a 80 colonne).
- Testi dell'installazione più brevi; nell'avanzamento dei download «attività» al posto di «strati».

## 0.3.5 - 26/12/2026

- Certificato: se Let's Encrypt rifiuta, adesso si vede il motivo vero e non più solo «An unexpected error occurred». Per il limite di 5 certificati in 7 giorni sullo stesso indirizzo IP viene detto quando si sblocca e cosa fare.
- Le righe per il campo «user data» girano in una sottoshell: se finiscono per sbaglio in una console SSH, il codice di accesso non resta esportato nella shell.
- Nella pagina della riga di avvio i due pulsanti «Copia» sono uguali, bianchi.

## 0.3.4 - 26/12/2026

- Nuovo logo e nuova icona: il gabbiano con la chiave. Nella barra in alto l'icona va direttamente sul blu, nelle favicon resta su fondo bianco.
- In italiano tutte le pagine e i messaggi danno del tu, in tedesco del «du». Il francese resta al «vous».
- Corretto: all'avvio compariva un errore di `find` sulla cartella `lingue/bandiere`, che nel repository mancava perché vuota. Innocuo, ma non deve comparire.

## 0.3.3 - 26/12/2026

**Dashboard**

- La Dashboard (`/dashboard/`) adesso è completo. Nella panoramica si vedono spesa su OpenRouter, tetto della chiave, RAM, disco, stato dei container e ultime operazioni; i dati si aggiornano ogni 10 minuti e dopo ogni modifica.
- Si cambiano nome, logo e frase di benvenuto della chat, e lo stile delle risposte. Ci sono quattro stili di partenza (formale, cordiale, conciso, didattico) da modificare a piacere.
- Modelli: aggiunta, rimozione, nome mostrato, predefinito. Se non si vuole il prezzo di OpenRouter lo si può scrivere a mano.
- Account: creazione, cambio password, nomina o rimozione di un amministratore, eliminazione. L'ultimo amministratore non si può togliere.
- Le modifiche non le esegue la pagina. La pagina lascia una richiesta, systemd lancia `azioni.sh` come root, che ricontrolla i dati e la esegue. Nel frattempo si vedono passi e sotto-passi come nell'installazione, e se qualcosa va storto si vede dove e perché.

**Copie, aggiornamenti, diagnosi**

- Copia di sicurezza automatica ogni notte, più quelle fatte a mano. Contiene MongoDB, indici dei documenti, file caricati e configurazione. Le copie stanno in `/var/lib/liberanos/salvataggi` e si scaricano dalla Dashboard. Prima di partire viene controllato lo spazio libero.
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
- Server vuoto: swap, fail2ban, Docker, nginx su 80 e 443, chat su `/` e procedura su `/dashboard/`. Il dominio è facoltativo e ha un certificato suo.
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
