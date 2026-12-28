/* Liberanos - realizzata da Lomazzi Federico 12/2026
   Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto

   Guardrail nella chat: nginx aggiunge questo file alla pagina. Due compiti:
   - approvazione prima dell'invio, con l'anteprima di quello che arriva all'AI;
   - interruttore sotto la casella, per spegnere l'anonimizzazione di una conversazione (se l'amministratore lo consente).
   Ferma l'invio del messaggio, chiede al server quali dati verranno oscurati e mostra l'anteprima.
   La protezione vera resta sul server: questa finestra serve a vedere, e a decidere.
   Si carica in testa alla pagina, senza defer: deve vedere le richieste della chat fin dalla prima. */
(function () {
  'use strict';
  if (window.__liberanosGuardrail) { return; }
  window.__liberanosGuardrail = true;

  var INDIRIZZO = '/liberanos/guardrail/anteprima';
  var INDIRIZZO_STATO = '/liberanos/guardrail/stato';
  var INDIRIZZO_LASCIAPASSARE = '/liberanos/guardrail/lasciapassare';
  var TESTI_BASE = {
    titolo: "Prima dell'invio all'AI",
    coperto: "{categoria}: non arriva all'AI",
    bloccato: '{categoria}: il messaggio non può partire',
    nessuno: 'Nessun dato sensibile trovato.',
    spiegazione: "Il messaggio arriva all'AI senza questi dati; nella risposta li rivedrai al loro posto.",
    spiegazione_blocco: 'Togli questi dati dal messaggio e riprova.',
    invia: 'Invia',
    annulla: 'Modifica',
    torna: 'Torna al messaggio',
    non_disponibile: 'Anteprima non disponibile: il Guardrail oscurerà comunque i dati sensibili.',
    interruttore_acceso: 'Anonimizzazione attiva',
    interruttore_spento: 'Anonimizzazione spenta in questa conversazione',
    interruttore_aiuto: "I dati sensibili arrivano all'AI come segnaposto e tornano al loro posto nella risposta.",
    spegni_titolo: "Spegnere l'anonimizzazione?",
    spegni_testo: "In questa conversazione IBAN, codici fiscali, password e gli altri dati arriveranno all'AI così come sono. Si riaccende con un clic, e ogni nuova conversazione parte con l'anonimizzazione attiva.",
    spegni: 'Spegni',
    rinuncia: 'Annulla',
    lasciapassare_negato: "Non è stato possibile spegnere l'anonimizzazione: il messaggio partirà con i dati coperti.",
  };
  var testi = TESTI_BASE;
  var autorizzazione = '';
  var modo = '';
  var modoLetto = 0;
  var lasciaPassare = false;
  var aperta = false;
  var statoChat = null;
  var spente = {};
  var percorsoVisto = location.pathname;

  /* il gettone della sessione: la chat lo mette nelle sue richieste, noi lo riusiamo per la nostra */
  var impostaOriginale = XMLHttpRequest.prototype.setRequestHeader;
  XMLHttpRequest.prototype.setRequestHeader = function (nome, valore) {
    if (String(nome).toLowerCase() === 'authorization' && /^Bearer\s+\S+/.test(String(valore))) {
      autorizzazione = String(valore);
    }
    return impostaOriginale.apply(this, arguments);
  };
  if (window.fetch) {
    var fetchOriginale = window.fetch;
    window.fetch = function (risorsa, opzioni) {
      try {
        var intestazioni = (opzioni && opzioni.headers) || (risorsa && risorsa.headers);
        var valore = '';
        if (intestazioni && typeof intestazioni.get === 'function') { valore = intestazioni.get('Authorization') || ''; }
        else if (intestazioni && typeof intestazioni === 'object') { valore = intestazioni.Authorization || intestazioni.authorization || ''; }
        if (/^Bearer\s+\S+/.test(valore)) { autorizzazione = valore; }
      } catch (e) { /* intestazioni in forma inattesa: si va avanti */ }
      return fetchOriginale.apply(this, arguments);
    };
  }

  function testo(chiave, parametri) {
    var valore = testi[chiave] || TESTI_BASE[chiave] || chiave;
    Object.keys(parametri || {}).forEach(function (nome) { valore = valore.split('{' + nome + '}').join(parametri[nome]); });
    return valore;
  }

  function nomeRegola(voce) {
    return voce.nome || voce.etichetta || '';
  }

  function nomeCopertura(voce) {
    return (voce.etichetta || voce.nome || '').replace(/_/g, ' ');
  }

  function elemento(tipo, classe, contenuto) {
    var nodo = document.createElement(tipo);
    if (classe) { nodo.className = classe; }
    if (contenuto !== undefined) { nodo.textContent = contenuto; }
    return nodo;
  }

  function aggiungiStile() {
    if (document.getElementById('liberanos-guardrail-stile') || !document.head) { return; }
    var stile = elemento('style');
    stile.id = 'liberanos-guardrail-stile';
    stile.textContent = [
      '.lg-velo{position:fixed;inset:0;z-index:2147483000;background:rgba(5,10,20,.62);display:flex;align-items:flex-end;justify-content:center;padding:12px;font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}',
      '@media(min-width:640px){.lg-velo{align-items:center}}',
      '.lg-scheda{width:100%;max-width:560px;max-height:88vh;overflow:auto;background:#0B0F14;color:#E8EEF5;border-radius:22px;padding:22px 20px 18px;box-shadow:0 24px 60px rgba(0,0,0,.45);animation:lg-entra .18s ease-out}',
      '@keyframes lg-entra{from{transform:translateY(16px);opacity:0}to{transform:none;opacity:1}}',
      '.lg-titolo{font-size:1.05rem;font-weight:600;margin:0 0 14px;letter-spacing:.01em}',
      '.lg-testo{background:#fff;color:#111;border-radius:16px;padding:16px;white-space:pre-wrap;word-break:break-word;font-size:.95rem;line-height:1.55;max-height:38vh;overflow:auto}',
      '.lg-coperto{display:inline-block;background:#111;color:#9fe7a4;border-radius:7px;padding:0 8px;margin:0 1px;font-size:.72rem;font-weight:700;letter-spacing:.06em;line-height:1.6;vertical-align:baseline}',
      '.lg-coperto.lg-rosso{background:#5c0b0b;color:#ffd2d2}',
      '.lg-elenco{list-style:none;margin:16px 0 4px;padding:0}',
      '.lg-voce{display:flex;align-items:center;gap:12px;font-size:1.02rem;font-weight:600;margin:6px 0}',
      '.lg-punto{width:16px;height:16px;border-radius:50%;background:#4cd34c;flex:0 0 auto}',
      '.lg-punto.lg-rosso{background:#ff5a52}',
      '.lg-nota{color:#b8c4d0;font-size:.9rem;margin:10px 0 0;line-height:1.45}',
      '.lg-pulsanti{display:flex;gap:10px;justify-content:flex-end;margin-top:18px;flex-wrap:wrap}',
      '.lg-pulsante{border-radius:12px;padding:10px 18px;font-size:.95rem;font-weight:600;cursor:pointer;border:1px solid #3a4654;background:transparent;color:#E8EEF5;min-height:44px}',
      '.lg-pulsante.lg-principale{background:#D6ECFA;color:#0A2342;border-color:#D6ECFA}',
      '.lg-pulsante:focus-visible{outline:2px solid #9fe7a4;outline-offset:2px}',
      '.lg-barra{position:relative;z-index:5;display:flex;justify-content:center;margin:6px auto 2px;font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}',
      '.lg-interruttore{display:inline-flex;align-items:center;gap:8px;border:1px solid rgba(127,140,155,.35);background:transparent;color:inherit;border-radius:999px;padding:4px 12px 4px 8px;font-size:12.5px;line-height:1.4;cursor:pointer;opacity:.9}',
      '.lg-interruttore[disabled]{cursor:default;opacity:.65}',
      '.lg-interruttore:hover:not([disabled]){opacity:1;border-color:rgba(127,140,155,.7)}',
      '.lg-leva{position:relative;width:28px;height:16px;border-radius:999px;background:#3fbf5a;flex:0 0 auto;transition:background .15s}',
      '.lg-leva::after{content:"";position:absolute;top:2px;left:14px;width:12px;height:12px;border-radius:50%;background:#fff;transition:left .15s}',
      '.lg-interruttore.lg-spento .lg-leva{background:#e5484d}',
      '.lg-interruttore.lg-spento .lg-leva::after{left:2px}',
      '.lg-interruttore.lg-spento{border-color:rgba(229,72,77,.6);color:#e5484d;opacity:1}'
    ].join('\n');
    document.head.appendChild(stile);
  }

  function testoConCoperture(originale, riscontri) {
    var contenitore = elemento('div', 'lg-testo');
    var posizione = 0;
    riscontri.forEach(function (voce) {
      if (voce.inizio < posizione) { return; }
      contenitore.appendChild(document.createTextNode(originale.slice(posizione, voce.inizio)));
      var copertura = elemento('span', 'lg-coperto' + (voce.azione === 'ferma' ? ' lg-rosso' : ''), nomeCopertura(voce).toUpperCase());
      copertura.setAttribute('aria-label', nomeRegola(voce));
      contenitore.appendChild(copertura);
      posizione = voce.fine;
    });
    contenitore.appendChild(document.createTextNode(originale.slice(posizione)));
    return contenitore;
  }

  function mostra(originale, esito, quandoDeciso) {
    aggiungiStile();
    aperta = true;
    var precedente = document.activeElement;
    var velo = elemento('div', 'lg-velo');
    var scheda = elemento('div', 'lg-scheda');
    scheda.setAttribute('role', 'dialog');
    scheda.setAttribute('aria-modal', 'true');
    var titolo = elemento('h2', 'lg-titolo', testo('titolo'));
    titolo.id = 'lg-titolo';
    scheda.setAttribute('aria-labelledby', 'lg-titolo');
    scheda.appendChild(titolo);
    var riscontri = (esito && esito.riscontri) || [];
    var blocca = !!(esito && esito.blocca);
    scheda.appendChild(testoConCoperture(originale, riscontri));
    var elenco = elemento('ul', 'lg-elenco');
    var viste = {};
    riscontri.forEach(function (voce) {
      var chiave = voce.regola + '|' + voce.azione;
      if (viste[chiave]) { return; }
      viste[chiave] = true;
      var riga = elemento('li', 'lg-voce');
      var rosso = voce.azione === 'ferma';
      riga.appendChild(elemento('span', 'lg-punto' + (rosso ? ' lg-rosso' : '')));
      riga.appendChild(elemento('span', '', testo(rosso ? 'bloccato' : 'coperto', { categoria: nomeRegola(voce) })));
      elenco.appendChild(riga);
    });
    if (riscontri.length) { scheda.appendChild(elenco); }
    var nota = esito ? (blocca ? testo('spiegazione_blocco') : (riscontri.length ? testo('spiegazione') : testo('nessuno'))) : testo('non_disponibile');
    scheda.appendChild(elemento('p', 'lg-nota', nota));
    var pulsanti = elemento('div', 'lg-pulsanti');
    var annulla = elemento('button', 'lg-pulsante', blocca ? testo('torna') : testo('annulla'));
    annulla.type = 'button';
    pulsanti.appendChild(annulla);
    var invia = null;
    if (!blocca) {
      invia = elemento('button', 'lg-pulsante lg-principale', testo('invia'));
      invia.type = 'button';
      pulsanti.appendChild(invia);
    }
    scheda.appendChild(pulsanti);
    velo.appendChild(scheda);
    document.body.appendChild(velo);

    function chiudi(decisione) {
      document.removeEventListener('keydown', tasti, true);
      velo.remove();
      aperta = false;
      if (!decisione && precedente && precedente.focus) { precedente.focus(); }
      quandoDeciso(decisione);
    }
    function tasti(evento) {
      if (evento.key === 'Escape') { evento.preventDefault(); evento.stopPropagation(); chiudi(false); return; }
      if (evento.key === 'Tab') {
        var fuochi = [annulla].concat(invia ? [invia] : []);
        var indice = fuochi.indexOf(document.activeElement);
        evento.preventDefault();
        fuochi[(indice + (evento.shiftKey ? fuochi.length - 1 : 1)) % fuochi.length].focus();
      }
    }
    document.addEventListener('keydown', tasti, true);
    annulla.addEventListener('click', function () { chiudi(false); });
    if (invia) { invia.addEventListener('click', function () { chiudi(true); }); }
    velo.addEventListener('click', function (evento) { if (evento.target === velo) { chiudi(false); } });
    (invia || annulla).focus();
  }

  function conferma(titolo, testoConferma, etichettaSi, quandoDeciso) {
    aggiungiStile();
    aperta = true;
    var velo = elemento('div', 'lg-velo');
    var scheda = elemento('div', 'lg-scheda');
    scheda.setAttribute('role', 'dialog');
    scheda.setAttribute('aria-modal', 'true');
    scheda.appendChild(elemento('h2', 'lg-titolo', titolo));
    scheda.appendChild(elemento('p', 'lg-nota', testoConferma));
    var pulsanti = elemento('div', 'lg-pulsanti');
    var no = elemento('button', 'lg-pulsante', testo('rinuncia'));
    var si = elemento('button', 'lg-pulsante lg-principale', etichettaSi);
    no.type = 'button';
    si.type = 'button';
    pulsanti.appendChild(no);
    pulsanti.appendChild(si);
    scheda.appendChild(pulsanti);
    velo.appendChild(scheda);
    document.body.appendChild(velo);
    function chiudi(decisione) {
      document.removeEventListener('keydown', tasti, true);
      velo.remove();
      aperta = false;
      quandoDeciso(decisione);
    }
    function tasti(evento) { if (evento.key === 'Escape') { evento.preventDefault(); evento.stopPropagation(); chiudi(false); } }
    document.addEventListener('keydown', tasti, true);
    no.addEventListener('click', function () { chiudi(false); });
    si.addEventListener('click', function () { chiudi(true); });
    velo.addEventListener('click', function (evento) { if (evento.target === velo) { chiudi(false); } });
    no.focus();
  }

  function chiedi(indirizzo, corpo) {
    if (!autorizzazione) { return Promise.reject(new Error('sessione')); }
    return fetchOriginaleOFetch()(indirizzo, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Authorization': autorizzazione },
      body: JSON.stringify(corpo || {})
    }).then(function (risposta) {
      if (!risposta.ok) { var e = new Error('guardrail ' + risposta.status); e.codice = risposta.status; throw e; }
      return risposta.json();
    });
  }

  /* ---- interruttore sotto la casella: lo stato vale per la conversazione aperta, una nuova riparte accesa ---- */

  function conversazione() { return location.pathname; }

  function spenta() { return !!spente[conversazione()]; }

  function seguiConversazione() {
    var adesso = location.pathname;
    if (adesso !== percorsoVisto) {
      // dalla conversazione nuova a quella appena creata: la scelta fatta resta
      if (/\/new$/.test(percorsoVisto) && spente[percorsoVisto]) { spente[adesso] = true; delete spente[percorsoVisto]; }
      percorsoVisto = adesso;
      disegnaBarra();
    }
  }

  function moduloChat() {
    var area = document.getElementById('prompt-textarea') || document.querySelector('form textarea');
    return area ? area.closest('form') : null;
  }

  function disegnaBarra() {
    if (!statoChat || !statoChat.attiva) { return; }
    var modulo = moduloChat();
    if (!modulo || !modulo.parentNode) { return; }
    aggiungiStile();
    var barra = document.getElementById('lg-barra');
    if (!barra) {
      barra = elemento('div', 'lg-barra');
      barra.id = 'lg-barra';
      var pulsante = elemento('button', 'lg-interruttore');
      pulsante.type = 'button';
      pulsante.appendChild(elemento('span', 'lg-leva'));
      pulsante.appendChild(elemento('span', 'lg-etichetta'));
      pulsante.addEventListener('click', cambiaStato);
      barra.appendChild(pulsante);
    }
    if (barra.previousSibling !== modulo) { modulo.parentNode.insertBefore(barra, modulo.nextSibling); }
    var interruttore = barra.firstChild;
    var off = spenta();
    interruttore.classList.toggle('lg-spento', off);
    interruttore.disabled = !statoChat.disattivabile;
    interruttore.setAttribute('role', 'switch');
    interruttore.setAttribute('aria-checked', off ? 'false' : 'true');
    interruttore.title = off ? '' : testo('interruttore_aiuto');
    interruttore.lastChild.textContent = off ? testo('interruttore_spento') : testo('interruttore_acceso');
    requestAnimationFrame(function () { scostaDalPiede(barra); });
  }

  function scostaDalPiede(barra) {
    // il piè di pagina di LibreChat sta in posizione assoluta sopra lo spazio sotto la casella: la barra si stacca quanto serve
    var interruttore = barra.firstChild;
    if (!interruttore || !document.elementsFromPoint) { return; }
    barra.style.marginBottom = '';
    var r = interruttore.getBoundingClientRect();
    if (!r.width || !r.height) { return; }
    var copre = 0;
    var y = r.top + r.height / 2;
    [r.left + 3, r.left + r.width / 2, r.right - 3].forEach(function (x) {
      document.elementsFromPoint(x, y).forEach(function (sopra) {
        if (sopra === barra || barra.contains(sopra) || sopra.contains(barra)) { return; }
        var q = sopra.getBoundingClientRect();
        // solo strisce basse come il piè di pagina, non i contenitori grandi della pagina
        if (q.height > 160 || q.bottom <= r.top || q.top >= r.bottom) { return; }
        copre = Math.max(copre, r.bottom - q.top);
      });
    });
    if (copre > 0) { barra.style.marginBottom = Math.ceil(copre + 6) + 'px'; }
  }

  function cambiaStato() {
    if (!statoChat || !statoChat.disattivabile) { return; }
    if (spenta()) {
      delete spente[conversazione()];
      disegnaBarra();
      return;
    }
    conferma(testo('spegni_titolo'), testo('spegni_testo'), testo('spegni'), function (si) {
      if (si) { spente[conversazione()] = true; }
      disegnaBarra();
    });
  }

  function leggiStato(tentativi) {
    if (!autorizzazione) {
      if (tentativi > 0) { setTimeout(function () { leggiStato(tentativi - 1); }, 1000); }
      return;
    }
    chiedi(INDIRIZZO_STATO, {}).then(function (esito) {
      if (esito.testi && typeof esito.testi === 'object') { testi = esito.testi; }
      statoChat = esito;
      disegnaBarra();
    }).catch(function () { /* senza stato niente interruttore: la protezione resta comunque sul server */ });
  }

  function attaccaSegno(modulo, segno) {
    // il lasciapassare invisibile va in fondo al testo; React deve vedere il cambiamento come se l'avesse scritto l'utente
    var area = modulo.querySelector('textarea');
    var imposta = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    imposta.call(area, area.value + segno);
    area.dispatchEvent(new Event('input', { bubbles: true }));
  }

  function chiediAnteprima(contenuto) {
    return chiedi(INDIRIZZO, { testo: contenuto });
  }

  function fetchOriginaleOFetch() {
    return typeof fetchOriginale === 'function' ? fetchOriginale.bind(window) : window.fetch.bind(window);
  }

  function rimanda(modulo, pulsante) {
    lasciaPassare = true;
    try {
      if (typeof modulo.requestSubmit === 'function') {
        if (pulsante && pulsante.form === modulo) { modulo.requestSubmit(pulsante); } else { modulo.requestSubmit(); }
      } else if (pulsante) {
        pulsante.click();
      }
    } finally {
      setTimeout(function () { lasciaPassare = false; }, 0);
    }
  }

  window.addEventListener('submit', function (evento) {
    var modulo = evento.target;
    if (lasciaPassare || aperta || !modulo || modulo.tagName !== 'FORM') { return; }
    var area = modulo.querySelector('textarea');
    if (!area || !area.value || !area.value.trim()) { return; }
    if (modo === 'mai' && Date.now() - modoLetto < 300000 && !spenta()) { return; }
    evento.preventDefault();
    evento.stopImmediatePropagation();
    var contenuto = area.value;
    var pulsante = evento.submitter || modulo.querySelector('[type="submit"]');
    if (spenta() && statoChat && statoChat.disattivabile) {
      chiedi(INDIRIZZO_LASCIAPASSARE, {}).then(function (esito) {
        attaccaSegno(modulo, esito.segno || '');
        setTimeout(function () { rimanda(modulo, pulsante); }, 30);
      }).catch(function () {
        delete spente[conversazione()];
        disegnaBarra();
        conferma(testo('titolo'), testo('lasciapassare_negato'), testo('invia'), function (si) { if (si) { rimanda(modulo, pulsante); } });
      });
      return;
    }
    chiediAnteprima(contenuto).then(function (esito) {
      if (esito.testi && typeof esito.testi === 'object') { testi = esito.testi; }
      modo = esito.attivo ? (esito.approvazione || 'dati') : 'mai';
      modoLetto = Date.now();
      var riscontri = esito.riscontri || [];
      if (!esito.attivo || modo === 'mai' || (modo === 'dati' && !riscontri.length)) {
        rimanda(modulo, pulsante);
        return;
      }
      mostra(contenuto, esito, function (decisione) { if (decisione) { rimanda(modulo, pulsante); } });
    }).catch(function () {
      mostra(contenuto, null, function (decisione) { if (decisione) { rimanda(modulo, pulsante); } });
    });
  }, true);

  leggiStato(60);
  setInterval(function () {
    seguiConversazione();
    var barra = document.getElementById('lg-barra');
    if (statoChat && !barra) { disegnaBarra(); } else if (barra) { scostaDalPiede(barra); }
  }, 800);
  window.addEventListener('resize', function () { var barra = document.getElementById('lg-barra'); if (barra) { scostaDalPiede(barra); } });
  if (window.MutationObserver) {
    // la chat ridisegna spesso la pagina: si controlla al più una volta per fotogramma
    var inAttesa = false;
    new MutationObserver(function () {
      if (inAttesa || !statoChat) { return; }
      inAttesa = true;
      requestAnimationFrame(function () {
        inAttesa = false;
        var barra = document.getElementById('lg-barra');
        var modulo = moduloChat();
        if (modulo && (!barra || barra.previousSibling !== modulo)) { disegnaBarra(); }
      });
    }).observe(document.documentElement, { childList: true, subtree: true });
  }
})();
