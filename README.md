<p align="center"><img src="pagina/comune/logo-liberanos.png" width="360" alt="Liberanos - absolutely yours AI"></p>

**Italiano** · [English](#english)

Liberanos mette una chat di intelligenza artificiale su un server tuo, senza che tu debba sapere cosa sia un server. Le conversazioni restano lì; i modelli li scegli tu e li paghi a consumo su OpenRouter, senza abbonamenti.

Si parte dalla pagina **[lomazzi.github.io/liberanos](https://lomazzi.github.io/liberanos/)**: genera un codice di accesso e una riga da incollare quando crei il VPS (campo «user data»), oppure nella console del server appena creato. Il server controlla se è adatto, si prende un certificato https e apre una procedura guidata nel browser: nome e logo della chat, chiavi, modelli, amministratore. Poi installa tutto da solo. Dopo, la chat si governa dalla Dashboard: account, potenziamenti, copie di sicurezza, aggiornamenti.

Tra la chat e i modelli c'è il Guardrail: IBAN, carte, codici fiscali, password, chiavi e le parole che scegli tu arrivano all'AI come segnaposto, e nella risposta tornano al loro posto. Funziona con regole in ordine, come un firewall sui testi: le scrivi e le provi dalla dashboard, e il riconoscimento avviene sul tuo server.

**Liberanos è fornito con licenza PolyForm Noncommercial 1.0.0 ed è inteso per essere installato solo ed esclusivamente su server vuoti, cioè appena creati e che non contengono ancora dati dell'utente: deve essere la prima installazione su un VPS appena acquistato. Se vengono rilevati siti, pannelli, database o altri servizi, la procedura si ferma senza modificare nulla e non prosegue. In ogni caso non installare mai questo software su macchine che ospitano già dati personali, progetti o configurazioni: l'installazione su server non vergini è categoricamente sconsigliata e la procedura non la consente. Chi modifica il software per aggirare questo controllo lo fa a proprio esclusivo rischio e responsabilità.**

Ogni rilascio è firmato: la riga verifica `scarica.sh`, `scarica.sh` verifica il pacchetto. Se qualcosa non torna, non parte niente.

Servono un VPS con Ubuntu 24.04/26.04 o Debian 12/13 (2 GB di RAM bastano per la versione leggera, da 4 GB c'è anche l'esecuzione del codice) e una chiave [OpenRouter](https://openrouter.ai).

Documentazione tecnica: [LEGGIMI.md](LEGGIMI.md) · Versioni: [CHANGELOG.md](CHANGELOG.md)

Realizzata da [Lomazzi Federico](https://lomazzifederico.it). Licenza [PolyForm Noncommercial 1.0.0](LICENSE): libera per uso personale e non commerciale; l'uso commerciale va concordato con l'autore.

---

<a id="english"></a>
**English**

Liberanos puts an AI chat on a server of your own, without you having to know what a server is. Conversations stay there; you choose the models and pay per use on OpenRouter, with no subscription.

Start from **[lomazzi.github.io/liberanos](https://lomazzi.github.io/liberanos/)**: it generates an access code and a line to paste when creating the VPS ("user data" field), or into the console of the newly created server. The server checks itself, gets an https certificate and opens a guided setup in the browser: chat name and logo, keys, models, administrator. Then it installs everything by itself. Afterwards the chat is run from the Dashboard: accounts, add-ons, backups, updates.

Between the chat and the models sits the Guardrail: IBANs, cards, tax codes, passwords, keys and the words you choose reach the AI as placeholders, and are put back in the reply. It works with ordered rules, like a firewall for text: you write and test them from the dashboard, and detection runs on your own server.

**Liberanos is provided under the PolyForm Noncommercial 1.0.0 licence and is intended to be installed only and exclusively on empty servers, that is, newly created servers that do not yet contain any user data: it must be the first installation on a newly purchased VPS. If websites, control panels, databases or other services are detected, the procedure stops without changing anything and does not continue. In any case, never install this software on machines that already host personal data, projects or configurations: installing it on servers that are not clean is categorically discouraged and the procedure does not allow it. Anyone who modifies the software to bypass this check does so entirely at their own risk and responsibility.**

Every release is signed: the line checks `scarica.sh`, `scarica.sh` checks the package. If anything does not match, nothing runs.

You need a VPS with Ubuntu 24.04/26.04 or Debian 12/13 (2 GB of RAM are enough for the light version; from 4 GB code execution is included too) and an [OpenRouter](https://openrouter.ai) key. The setup speaks Italian, English, French and German.

Made by [Lomazzi Federico](https://lomazzifederico.it). License [PolyForm Noncommercial 1.0.0](LICENSE): free for personal and non-commercial use; commercial use must be agreed with the author.
