/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const PASSI = ['lingua', 'controllo', 'aspetto', 'chiave', 'modelli', 'amministratore', 'dominio', 'installazione'];
  const DAL_SERVER = { chiave: 'chiavi' };
  const MASSIMO_MODELLI = 12;
  const LOGO_MASSIMO = 512 * 1024;

  let situazione = null;
  let passoAttivo = 'aspetto';
  let catalogo = null;
  let scelti = [];
  let logoNuovo = null;
  let logoTogli = false;
  let sondaggio = null;
  let mancateRisposte = 0;
  let ultimaInstallazione = null;
  let richiestaInstallazione = 0;

  const t = (chiave, parametri) => LiberanosLingue.traduci(chiave, parametri);
  const qui = (selettore, radice) => (radice || document).querySelector(selettore);
  const tutti = (selettore, radice) => Array.from((radice || document).querySelectorAll(selettore));
  const pannello = (passo) => qui(`.pannello[data-passo="${passo}"]`);
  const crea = (tag, classe, testo) => {
    const elemento = document.createElement(tag);
    if (classe) {
      elemento.className = classe;
    }
    if (testo !== undefined) {
      elemento.textContent = testo;
    }
    return elemento;
  };

  // ------------------------------------------------------------ chiamate al servizio

  async function leggi(percorso) {
    const risposta = await fetch(percorso, { credentials: 'same-origin', cache: 'no-store' });
    if (risposta.status === 401) {
      window.location.replace('/accesso/');
      throw new Error('accesso');
    }
    let corpo = {};
    try {
      corpo = await risposta.json();
    } catch (errore) {
      corpo = {};
    }
    return { stato: risposta.status, corpo };
  }

  async function scrivi(azione, dati) {
    const risposta = await fetch(`/api/procedura/${azione}`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(dati || {})
    });
    if (risposta.status === 401) {
      window.location.replace('/accesso/');
      throw new Error('accesso');
    }
    let corpo = {};
    try {
      corpo = await risposta.json();
    } catch (errore) {
      corpo = {};
    }
    return { stato: risposta.status, corpo };
  }

  function testoErrore(stato, corpo) {
    if (corpo && typeof corpo.errore === 'string' && corpo.errore.startsWith('procedura.')) {
      return t(corpo.errore, corpo.parametri || {});
    }
    if (stato === 413) {
      return t('procedura.errore.troppo_grande');
    }
    if (stato === 403) {
      return t('procedura.errore.origine');
    }
    return t('procedura.errore.generico', { codice: stato });
  }

  // ------------------------------------------------------------ attesa visibile e esito di ogni passo

  function occupato(passo, chiave) {
    // mai un'attesa muta: barra che scorre, testo di cosa si sta facendo e secondi trascorsi
    const riquadro = qui('.esito-passo', pannello(passo));
    const inizio = Date.now();
    riquadro.hidden = false;
    riquadro.className = 'esito-passo in-corso';
    riquadro.textContent = '';
    const barra = crea('div', 'barra');
    barra.appendChild(crea('span'));
    const testo = crea('p', 'passo-attuale', t(chiave));
    const secondi = crea('p', 'nota-piccola', t('procedura.secondi', { secondi: 0 }));
    riquadro.append(barra, testo, secondi);
    tutti('button, input', pannello(passo)).forEach((elemento) => { elemento.disabled = true; });
    const orologio = setInterval(() => {
      secondi.textContent = t('procedura.secondi', { secondi: Math.round((Date.now() - inizio) / 1000) });
    }, 1000);
    return () => {
      clearInterval(orologio);
      tutti('button, input', pannello(passo)).forEach((elemento) => { elemento.disabled = false; });
      bloccaSeInstallata();
    };
  }

  function esito(passo, tipo, testo, righe) {
    const riquadro = qui('.esito-passo', pannello(passo));
    riquadro.hidden = !testo;
    riquadro.className = `esito-passo avviso ${tipo}`;
    riquadro.textContent = '';
    if (!testo) {
      return;
    }
    riquadro.appendChild(crea('span', '', testo));
    (righe || []).forEach((riga) => riquadro.appendChild(crea('span', 'riga-esito', riga)));
  }

  async function salva(passo, azione, dati, chiaveAttesa) {
    const fine = occupato(passo, chiaveAttesa || 'procedura.salvo');
    try {
      const { stato, corpo } = await scrivi(azione, dati);
      fine();
      if (stato !== 200) {
        esito(passo, 'errore', testoErrore(stato, corpo));
        return false;
      }
      situazione = corpo;
      esito(passo, '', '');
      return true;
    } catch (errore) {
      fine();
      if (errore.message !== 'accesso') {
        esito(passo, 'errore', t('procedura.errore.rete'));
      }
      return false;
    }
  }

  // ------------------------------------------------------------ elenco dei passi a sinistra

  const fatto = (passo) => passo === 'lingua' || passo === 'controllo'
    || (situazione && (situazione.passi_fatti || []).includes(DAL_SERVER[passo] || passo))
    || (passo === 'installazione' && statoInstallazione() === 'finita');

  const statoInstallazione = () => (situazione && situazione.installazione && situazione.installazione.stato) || '';

  let firmaPassi = '';

  function disegnaPassi() {
    // si ridisegna solo se qualcosa è cambiato: un clic durante l'aggiornamento non deve andare perso
    const firma = [LiberanosLingue.attiva(), passoAttivo, ...PASSI.map((passo) => (fatto(passo) ? 1 : 0))].join('|');
    if (firma === firmaPassi) {
      return;
    }
    firmaPassi = firma;
    const elenco = qui('#passi');
    elenco.textContent = '';
    PASSI.forEach((passo) => {
      const voce = crea('li', fatto(passo) ? 'fatto' : '');
      if (passo === passoAttivo) {
        voce.classList.add('attivo');
      }
      if (passo === 'lingua' || passo === 'controllo') {
        voce.appendChild(crea('span', '', t(`procedura.passo.${passo}`)));
      } else {
        const pulsante = crea('button', 'voce-passo', t(`procedura.passo.${passo}`));
        pulsante.type = 'button';
        pulsante.addEventListener('click', () => apri(passo));
        if (passo === passoAttivo) {
          pulsante.setAttribute('aria-current', 'step');
        }
        voce.appendChild(pulsante);
      }
      elenco.appendChild(voce);
    });
  }

  function apri(passo) {
    passoAttivo = passo;
    tutti('.pannello').forEach((elemento) => { elemento.hidden = elemento.dataset.passo !== passo; });
    disegnaPassi();
    if (passo === 'modelli') {
      preparaModelli();
    }
    if (passo === 'installazione') {
      disegnaInstallazione();
    }
    const titolo = qui('h1', pannello(passo));
    if (titolo) {
      titolo.setAttribute('tabindex', '-1');
      titolo.focus({ preventScroll: false });
    }
  }

  function prossimo(passo) {
    const indice = PASSI.indexOf(passo);
    apri(PASSI[Math.min(indice + 1, PASSI.length - 1)]);
  }

  // ------------------------------------------------------------ 3. nome e aspetto

  function disegnaAspetto() {
    const aspetto = situazione.aspetto || {};
    qui('#nome-chat').value = aspetto.nome || qui('#nome-chat').value;
    qui('#saluto-chat').value = aspetto.saluto || qui('#saluto-chat').value;
    qui('#saluto-chat').placeholder = t('chat.saluto_predefinito', { nome: qui('#nome-chat').value || 'Liberanos' });
    aggiornaAnteprimaLogo();
  }

  function aggiornaAnteprimaLogo() {
    const immagine = qui('#immagine-logo');
    const iniziale = qui('#iniziale-logo');
    const nome = qui('#nome-chat').value.trim();
    iniziale.textContent = (nome.match(/[\p{L}\p{N}]/u) || ['L'])[0].toUpperCase();
    let sorgente = '';
    if (logoNuovo) {
      sorgente = logoNuovo;
    } else if (!logoTogli && situazione && situazione.logo) {
      sorgente = `/api/procedura/logo?v=${situazione.aggiornato || 0}`;
    }
    immagine.hidden = !sorgente;
    iniziale.hidden = Boolean(sorgente);
    if (sorgente) {
      immagine.src = sorgente;
    } else {
      immagine.removeAttribute('src');
    }
    qui('#togli-logo').hidden = !sorgente;
  }

  function sceltaLogo(evento) {
    const file = evento.target.files && evento.target.files[0];
    evento.target.value = '';
    if (!file) {
      return;
    }
    if (!['image/png', 'image/jpeg', 'image/webp', 'image/svg+xml'].includes(file.type)) {
      esito('aspetto', 'errore', t('procedura.errore.logo_tipo'));
      return;
    }
    if (file.size > LOGO_MASSIMO) {
      esito('aspetto', 'errore', t('procedura.errore.logo_dimensione', { kb: LOGO_MASSIMO / 1024 }));
      return;
    }
    const lettore = new FileReader();
    lettore.onload = () => {
      logoNuovo = String(lettore.result);
      logoTogli = false;
      esito('aspetto', '', '');
      aggiornaAnteprimaLogo();
    };
    lettore.readAsDataURL(file);
  }

  async function inviaAspetto(evento) {
    evento.preventDefault();
    const dati = {
      nome: qui('#nome-chat').value.trim(),
      saluto: qui('#saluto-chat').value.trim(),
      lingua: LiberanosLingue.attiva().slice(0, 2)
    };
    if (logoNuovo) {
      dati.logo = logoNuovo;
    } else if (logoTogli) {
      dati.logo_rimuovi = true;
    }
    if (await salva('aspetto', 'aspetto', dati)) {
      logoNuovo = null;
      logoTogli = false;
      disegnaTutto();
      prossimo('aspetto');
    }
  }

  // ------------------------------------------------------------ 4. chiavi

  function disegnaChiavi() {
    const viste = situazione.chiavi_viste || {};
    const informazioni = (situazione.chiavi && situazione.chiavi.openrouter) || {};
    const salvata = qui('#openrouter-salvata');
    salvata.hidden = !viste.openrouter;
    if (viste.openrouter) {
      const righe = [t('procedura.chiavi.salvata', { fine: viste.openrouter })];
      righe.push(descriviCredito(informazioni));
      salvata.textContent = righe.join(' · ');
      qui('#chiave-openrouter').placeholder = t('procedura.chiavi.lascia_vuoto');
    }
    qui('#tavily-salvata').hidden = !viste.tavily;
    qui('#tavily-salvata-testo').textContent = viste.tavily ? t('procedura.chiavi.salvata', { fine: viste.tavily }) : '';
    qui('#togli-tavily').checked = false;
  }

  function descriviCredito(informazioni) {
    // OpenRouter dice il tetto della chiave, non il saldo del conto: lo si scrive così com'è
    if (informazioni.gratuita) {
      return t('procedura.chiavi.gratuita');
    }
    if (typeof informazioni.rimanente === 'number') {
      return t('procedura.chiavi.rimanente', { dollari: informazioni.rimanente.toFixed(2), tetto: Number(informazioni.tetto || 0).toFixed(2) });
    }
    return t('procedura.chiavi.senza_tetto', { speso: Number(informazioni.speso || 0).toFixed(2) });
  }

  async function inviaChiavi(evento) {
    evento.preventDefault();
    const dati = {
      openrouter: qui('#chiave-openrouter').value.trim(),
      tavily: qui('#chiave-tavily').value.trim(),
      tavily_rimuovi: qui('#togli-tavily').checked
    };
    if (!dati.openrouter && !(situazione.chiavi_viste || {}).openrouter) {
      esito('chiave', 'errore', t('procedura.errore.openrouter_formato'));
      return;
    }
    if (await salva('chiave', 'chiavi', dati, 'procedura.chiavi.verifico')) {
      qui('#chiave-openrouter').value = '';
      qui('#chiave-tavily').value = '';
      disegnaTutto();
      const informazioni = (situazione.chiavi && situazione.chiavi.openrouter) || {};
      esito('chiave', 'riuscito', t('procedura.chiavi.verificata'), [descriviCredito(informazioni)]);
      setTimeout(() => prossimo('chiave'), 1400);
    }
  }

  // ------------------------------------------------------------ 5. modelli

  const prezzo = (valore) => (typeof valore === 'number' ? (valore === 0 ? '0' : valore < 0.1 ? valore.toFixed(3) : valore.toFixed(2)) : '—');
  const contestoBreve = (valore) => (valore >= 1000000 ? `${Math.round(valore / 100000) / 10}M` : `${Math.round(valore / 1000)}k`);

  async function preparaModelli() {
    if (situazione.modelli && situazione.modelli.elenco && !scelti.length) {
      scelti = situazione.modelli.elenco.map((modello) => Object.assign({}, modello));
    }
    disegnaScelti();
    if (catalogo) {
      disegnaCatalogo();
      return;
    }
    const riquadro = qui('.esito-catalogo');
    riquadro.hidden = false;
    riquadro.className = 'esito-catalogo esito-passo in-corso';
    riquadro.textContent = '';
    const barra = crea('div', 'barra');
    barra.appendChild(crea('span'));
    riquadro.append(barra, crea('p', 'passo-attuale', t('procedura.modelli.carico')));
    try {
      const { stato, corpo } = await leggi('/api/procedura/modelli');
      if (stato !== 200) {
        riquadro.className = 'esito-catalogo avviso errore';
        riquadro.textContent = testoErrore(stato, corpo);
        return;
      }
      catalogo = corpo;
      riquadro.hidden = true;
      disegnaCatalogo();
    } catch (errore) {
      riquadro.className = 'esito-catalogo avviso errore';
      riquadro.textContent = t('procedura.errore.rete');
    }
  }

  function voceModello(modello, contenitore) {
    const voce = crea('li', 'voce-modello');
    const etichetta = crea('label', 'casella');
    const casella = document.createElement('input');
    casella.type = 'checkbox';
    casella.checked = scelti.some((scelto) => scelto.id === modello.id);
    casella.addEventListener('change', () => {
      if (casella.checked) {
        if (scelti.length >= MASSIMO_MODELLI) {
          casella.checked = false;
          esito('modelli', 'errore', t('procedura.errore.modelli_numero', { massimo: MASSIMO_MODELLI }));
          return;
        }
        scelti.push({ id: modello.id, etichetta: modello.nome.replace(/^[^:]*:\s*/, '').slice(0, 40), predefinito: scelti.length === 0,
          ingresso: modello.ingresso, uscita: modello.uscita, contesto: modello.contesto, immagini: modello.immagini });
      } else {
        scelti = scelti.filter((scelto) => scelto.id !== modello.id);
        if (scelti.length && !scelti.some((scelto) => scelto.predefinito)) {
          scelti[0].predefinito = true;
        }
      }
      esito('modelli', '', '');
      disegnaScelti();
      disegnaCatalogo();
    });
    const testi = crea('span', 'testi-modello');
    const titolo = crea('strong', '', modello.nome);
    const dettagli = crea('span', 'descrizione-passo',
      `${modello.id} · ${t('procedura.modelli.prezzo_breve', { ingresso: prezzo(modello.ingresso), uscita: prezzo(modello.uscita) })} · ${t('procedura.modelli.contesto', { token: contestoBreve(modello.contesto) })}`);
    testi.append(titolo, dettagli);
    if (modello.immagini) {
      testi.appendChild(crea('span', 'etichetta-piccola', t('chat.legge_immagini')));
    }
    if (modello.famiglia) {
      testi.appendChild(crea('span', 'etichetta-piccola famiglia', modello.famiglia));
    }
    etichetta.append(casella, testi);
    voce.appendChild(etichetta);
    contenitore.appendChild(voce);
  }

  function disegnaCatalogo() {
    if (!catalogo) {
      return;
    }
    const curati = qui('#elenco-curati');
    curati.textContent = '';
    catalogo.curati.forEach((modello) => voceModello(modello, curati));
    if (!catalogo.curati.length) {
      curati.appendChild(crea('li', 'nota-piccola', t('procedura.modelli.nessun_consigliato')));
    }
    const ricerca = qui('#cerca-modello').value.trim().toLowerCase();
    const trovati = catalogo.tutti.filter((modello) => !ricerca || modello.id.toLowerCase().includes(ricerca) || modello.nome.toLowerCase().includes(ricerca));
    const elenco = qui('#elenco-tutti');
    elenco.textContent = '';
    trovati.slice(0, 60).forEach((modello) => voceModello(modello, elenco));
    qui('#conteggio-ricerca').textContent = t('procedura.modelli.trovati', { trovati: trovati.length, mostrati: Math.min(60, trovati.length) });
  }

  function disegnaScelti() {
    const corpo = qui('#corpo-scelti');
    corpo.textContent = '';
    qui('#tabella-scelti').hidden = !scelti.length;
    qui('#nessun-modello').hidden = Boolean(scelti.length);
    scelti.forEach((modello) => {
      const riga = document.createElement('tr');
      const cellaPredefinito = document.createElement('td');
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = 'predefinito';
      radio.checked = Boolean(modello.predefinito);
      radio.setAttribute('aria-label', t('procedura.modelli.predefinito'));
      radio.addEventListener('change', () => {
        scelti.forEach((altro) => { altro.predefinito = altro.id === modello.id; });
      });
      cellaPredefinito.appendChild(radio);
      const cellaEtichetta = document.createElement('td');
      const campo = document.createElement('input');
      campo.className = 'campo normale compatto';
      campo.maxLength = 40;
      campo.value = modello.etichetta;
      campo.setAttribute('aria-label', t('procedura.modelli.etichetta'));
      campo.addEventListener('input', () => { modello.etichetta = campo.value; });
      cellaEtichetta.appendChild(campo);
      const cellaId = crea('td', 'identificativo', modello.id);
      const cellaPrezzo = crea('td', 'numero', `${prezzo(modello.ingresso)} / ${prezzo(modello.uscita)}`);
      const cellaTogli = document.createElement('td');
      const togli = crea('button', 'pulsante secondario piccolo', t('procedura.modelli.togli'));
      togli.type = 'button';
      togli.addEventListener('click', () => {
        scelti = scelti.filter((altro) => altro.id !== modello.id);
        if (scelti.length && !scelti.some((altro) => altro.predefinito)) {
          scelti[0].predefinito = true;
        }
        disegnaScelti();
        disegnaCatalogo();
      });
      cellaTogli.appendChild(togli);
      riga.append(cellaPredefinito, cellaEtichetta, cellaId, cellaPrezzo, cellaTogli);
      corpo.appendChild(riga);
    });
  }

  async function inviaModelli() {
    if (!scelti.length) {
      esito('modelli', 'errore', t('procedura.errore.modelli_numero', { massimo: MASSIMO_MODELLI }));
      return;
    }
    const dati = { modelli: scelti.map((modello) => ({ id: modello.id, etichetta: modello.etichetta.trim(), predefinito: Boolean(modello.predefinito) })) };
    if (await salva('modelli', 'modelli', dati)) {
      scelti = situazione.modelli.elenco.map((modello) => Object.assign({}, modello));
      disegnaTutto();
      prossimo('modelli');
    }
  }

  // ------------------------------------------------------------ 6. amministratore

  function disegnaAmministratore() {
    const admin = situazione.amministratore || {};
    ['email', 'nome', 'utente'].forEach((campo) => {
      if (admin[campo] && !qui(`#admin-${campo}`).value) {
        qui(`#admin-${campo}`).value = admin[campo];
      }
    });
    qui('#admin-password-nota').textContent = t(situazione.password_impostata ? 'procedura.admin.password_gia' : 'procedura.admin.password_nota');
  }

  async function inviaAmministratore(evento) {
    evento.preventDefault();
    const password = qui('#admin-password').value;
    if (password !== qui('#admin-ripeti').value) {
      esito('amministratore', 'errore', t('procedura.errore.password_diverse'));
      return;
    }
    const dati = {
      email: qui('#admin-email').value.trim(),
      nome: qui('#admin-nome').value.trim(),
      utente: qui('#admin-utente').value.trim(),
      password
    };
    if (await salva('amministratore', 'amministratore', dati)) {
      qui('#admin-password').value = '';
      qui('#admin-ripeti').value = '';
      disegnaTutto();
      prossimo('amministratore');
    }
  }

  // ------------------------------------------------------------ 7. dominio

  function disegnaDominio() {
    const fisso = situazione.ambiente && situazione.ambiente.dominio_fisso;
    const indirizzo = situazione.indirizzo_server || '?';
    const campo = qui('#dominio');
    if (fisso) {
      campo.value = fisso;
      campo.readOnly = true;
      qui('#dominio-spiegazione').textContent = t('procedura.dominio.fisso', { dominio: fisso });
      qui('#dominio-nota').textContent = '';
    } else {
      campo.readOnly = false;
      if (situazione.dominio && typeof situazione.dominio.nome === 'string' && !campo.value) {
        campo.value = situazione.dominio.nome;
      }
      qui('#dominio-spiegazione').textContent = t('procedura.dominio.spiegazione', { indirizzo });
      qui('#dominio-nota').textContent = t('procedura.dominio.nota', { indirizzo });
    }
  }

  async function inviaDominio(evento) {
    evento.preventDefault();
    if (await salva('dominio', 'dominio', { dominio: qui('#dominio').value.trim() }, 'procedura.dominio.verifico')) {
      disegnaTutto();
      prossimo('dominio');
    }
  }

  // ------------------------------------------------------------ 8. installazione

  function disegnaRiepilogo() {
    const riepilogo = qui('#riepilogo');
    riepilogo.textContent = '';
    const voci = [
      ['procedura.passo.aspetto', (situazione.aspetto || {}).nome || '—'],
      ['procedura.passo.chiave', (situazione.chiavi_viste || {}).openrouter
        ? `OpenRouter ${situazione.chiavi_viste.openrouter}${situazione.chiavi_viste.tavily ? ` · Tavily ${situazione.chiavi_viste.tavily}` : ''}` : '—'],
      ['procedura.passo.modelli', ((situazione.modelli || {}).elenco || []).map((modello) => modello.etichetta + (modello.predefinito ? ' ★' : '')).join(', ') || '—'],
      ['procedura.passo.amministratore', (situazione.amministratore || {}).email || '—'],
      ['procedura.passo.dominio', (situazione.dominio || {}).nome || t('procedura.riepilogo.solo_ip', { indirizzo: situazione.indirizzo_server || '?' })],
      ['procedura.riepilogo.versione', t(situazione.versione_completa ? 'procedura.riepilogo.completa' : 'procedura.riepilogo.leggera')]
    ];
    const elenco = crea('dl', 'elenco-riepilogo');
    voci.forEach(([chiave, valore]) => {
      elenco.append(crea('dt', '', t(chiave)), crea('dd', '', valore));
    });
    riepilogo.appendChild(elenco);
  }

  function disegnaInstallazione() {
    const stato = statoInstallazione();
    const mancanti = situazione.mancanti || [];
    disegnaRiepilogo();
    const pulsante = qui('#installa');
    if (stato === 'finita') {
      qui('#installa-spiegazione').textContent = t('procedura.installa.finita_spiegazione');
    } else if (mancanti.length) {
      qui('#installa-spiegazione').textContent = t('procedura.installa.mancano', { passi: mancanti.map((passo) => t(`procedura.passo.${passo === 'chiavi' ? 'chiave' : passo}`)).join(', ') });
    } else {
      qui('#installa-spiegazione').textContent = t(situazione.versione_completa ? 'procedura.installa.spiegazione_completa' : 'procedura.installa.spiegazione_leggera');
    }
    pulsante.hidden = ['in_coda', 'in_corso', 'finita'].includes(stato);
    pulsante.disabled = mancanti.length > 0;
    pulsante.textContent = t(stato === 'errore' ? 'procedura.installa.riprova' : 'procedura.installa.pulsante');
    // si interroga il server finché lavora; a lavoro concluso basta una lettura per mostrare l'esito
    if (['in_coda', 'in_corso'].includes(stato) || (!ultimaInstallazione && ['errore', 'finita'].includes(stato))) {
      avviaSondaggio();
    }
  }

  async function avviaInstallazione() {
    if (!window.confirm(t('procedura.installa.conferma'))) {
      return;
    }
    if (await salva('installazione', 'installa', {}, 'procedura.installa.invio')) {
      ultimaInstallazione = null;
      richiestaInstallazione = (situazione.installazione && situazione.installazione.richiesta) || 0;
      disegnaTutto();
      avviaSondaggio();
    }
  }

  function avviaSondaggio() {
    if (sondaggio) {
      return;
    }
    const giro = async () => {
      let dati = null;
      try {
        const risposta = await fetch('/stato/installazione.json', { credentials: 'same-origin', cache: 'no-store' });
        if (risposta.ok) {
          dati = await risposta.json();
          mancateRisposte = 0;
          if (richiestaInstallazione && (dati.aggiornato || 0) < richiestaInstallazione) {
            // è ancora l'esito del tentativo precedente: root non ha ancora preso la nuova richiesta
            dati = { stato: 'in_coda', passi: [] };
          }
        } else if (risposta.status === 404 && statoInstallazione() === 'in_coda') {
          dati = { stato: 'in_coda', passi: [] };
          mancateRisposte = 0;
        } else {
          mancateRisposte += 1;
        }
      } catch (errore) {
        // durante il passaggio a nginx il servizio si riavvia: qualche secondo senza risposta è previsto
        mancateRisposte += 1;
      }
      if (dati) {
        ultimaInstallazione = dati;
        situazione.installazione = { stato: dati.stato };
      }
      disegnaAvanzamento(ultimaInstallazione);
      disegnaPassi();
      const finale = ultimaInstallazione && ['finita', 'errore'].includes(ultimaInstallazione.stato);
      if (finale) {
        clearInterval(sondaggio);
        sondaggio = null;
        disegnaInstallazione();
        bloccaSeInstallata();
      }
    };
    giro();
    sondaggio = setInterval(giro, 2000);
  }

  function disegnaAvanzamento(dati) {
    const contenitore = qui('#avanzamento-installazione');
    const elenco = qui('#passi-installazione');
    if (!dati) {
      contenitore.hidden = false;
      qui('#installa-attuale').textContent = t('procedura.installa.in_coda');
      return;
    }
    const passi = dati.passi || [];
    const conclusi = passi.filter((passo) => ['fatto', 'saltato'].includes(passo.stato)).length;
    const percento = passi.length ? Math.round((conclusi / passi.length) * 100) : 2;
    contenitore.hidden = dati.stato === 'finita';
    contenitore.classList.toggle('interrotto', dati.stato === 'errore');
    contenitore.classList.toggle('senza-risposta', mancateRisposte >= 3);
    qui('#barra-installazione').style.width = `${Math.max(percento, 2)}%`;
    qui('.barra', contenitore).setAttribute('aria-valuenow', String(percento));
    const corrente = passi.find((passo) => passo.stato === 'in_corso');
    let testo = t(dati.stato === 'in_coda' ? 'procedura.installa.in_coda' : 'procedura.installa.lavoro');
    if (corrente) {
      testo = t(`installa.passo.${corrente.id}`);
      if (corrente.dettaglio && corrente.dettaglio.chiave) {
        testo += ` — ${t(corrente.dettaglio.chiave, corrente.dettaglio.parametri || {})}`;
      }
    }
    if (dati.stato === 'errore') {
      testo = t('procedura.installa.interrotta');
    }
    qui('#installa-attuale').textContent = testo;
    const tempo = qui('#installa-tempo');
    if (dati.stato === 'errore') {
      tempo.textContent = '';
    } else if (mancateRisposte >= 3) {
      tempo.textContent = t('procedura.installa.senza_risposta');
    } else if (dati.inizio) {
      const minuti = Math.max(0, Math.round((Date.now() / 1000 - dati.inizio) / 60));
      tempo.textContent = t('procedura.installa.trascorsi', { minuti });
    } else {
      tempo.textContent = '';
    }

    elenco.hidden = !passi.length;
    elenco.textContent = '';
    const segni = { fatto: ['ok', '✓'], saltato: ['saltato', '–'], errore: ['blocco', '!'], in_corso: ['in-corso', '…'], attesa: ['attesa', ''] };
    passi.forEach((passo) => {
      const [classe, segno] = segni[passo.stato] || segni.attesa;
      const voce = crea('li', classe);
      voce.appendChild(crea('span', 'segno', segno));
      const testi = crea('span', 'testo', t(`installa.passo.${passo.id}`));
      if (passo.stato === 'saltato') {
        testi.appendChild(crea('span', 'nota-passo', t('procedura.installa.non_serve')));
      } else if (passo.dettaglio && passo.dettaglio.chiave && passo.stato !== 'fatto') {
        testi.appendChild(crea('span', 'nota-passo', t(passo.dettaglio.chiave, passo.dettaglio.parametri || {})));
      }
      if (Array.isArray(passo.sotto) && passo.sotto.length && ['in_corso', 'errore'].includes(passo.stato)) {
        testi.appendChild(disegnaSotto(passo.sotto));
      }
      voce.appendChild(testi);
      elenco.appendChild(voce);
    });

    const avvisi = qui('#avvisi-installazione');
    avvisi.textContent = '';
    (dati.avvisi || []).forEach((avviso) => avvisi.appendChild(crea('p', 'avviso adatta-avviso', t(avviso.chiave, avviso.parametri || {}))));
    avvisi.hidden = !(dati.avvisi || []).length;

    const errore = qui('#errore-installazione');
    errore.textContent = '';
    errore.hidden = dati.stato !== 'errore' || !dati.errore;
    if (!errore.hidden) {
      errore.appendChild(crea('span', '', t(dati.errore.chiave, dati.errore.parametri || {})));
      errore.appendChild(crea('span', 'riga-errore', t('procedura.installa.come_riprovare')));
    }

    const finito = qui('#finito');
    finito.hidden = dati.stato !== 'finita';
    if (!finito.hidden) {
      const indirizzi = dati.indirizzi || {};
      const chat = indirizzi.chat || '/';
      qui('#apri-chat').href = chat;
      qui('#apri-cruscotto').href = indirizzi.cruscotto || '/cruscotto/';
      qui('#finito-testo').textContent = t('procedura.finito.testo', { indirizzo: chat, email: (situazione.amministratore || {}).email || '' });
    }
  }

  function disegnaSotto(sotto) {
    // le sotto-operazioni del passo in corso: segno, nome, nota e una barra (con la percentuale se si conosce)
    const elenco = crea('ul', 'sotto-passi');
    const segni = { fatto: '✓', saltato: '–', errore: '!', in_corso: '', attesa: '' };
    sotto.forEach((voce) => {
      const riga = crea('li', `sotto-${voce.stato || 'attesa'}`);
      riga.appendChild(crea('span', 'segno-sotto', segni[voce.stato] ?? ''));
      const corpo = crea('span', 'corpo-sotto');
      const intestazione = crea('span', 'riga-sotto');
      intestazione.appendChild(crea('span', 'nome-sotto', t(voce.chiave || '', voce.parametri || {})));
      if (voce.nota) {
        intestazione.appendChild(crea('span', 'nota-sotto', t(voce.nota, voce.parametri || {})));
      }
      const conPercento = typeof voce.percento === 'number';
      if (conPercento && voce.stato === 'in_corso') {
        intestazione.appendChild(crea('span', 'percento-sotto', `${voce.percento}%`));
      }
      corpo.appendChild(intestazione);
      if (voce.stato === 'in_corso') {
        const barra = crea('span', `barra-sotto${conPercento ? '' : ' indeterminata'}`);
        const riempimento = crea('span');
        if (conPercento) {
          riempimento.style.width = `${Math.max(voce.percento, 2)}%`;
        }
        barra.appendChild(riempimento);
        corpo.appendChild(barra);
      }
      riga.appendChild(corpo);
      elenco.appendChild(riga);
    });
    return elenco;
  }

  function bloccaSeInstallata() {
    // a installazione avviata o finita i dati non si cambiano più qui
    const ferma = ['in_coda', 'in_corso', 'finita'].includes(statoInstallazione());
    ['aspetto', 'chiave', 'modelli', 'amministratore', 'dominio'].forEach((passo) => {
      tutti('input, button', pannello(passo)).forEach((elemento) => { elemento.disabled = ferma; });
      let nota = qui('.nota-bloccata', pannello(passo));
      if (ferma && !nota) {
        nota = crea('p', 'avviso attesa nota-bloccata', '');
        qui('.intestazione', pannello(passo)).after(nota);
      } else if (!ferma && nota) {
        nota.remove();
      }
      if (ferma && nota) {
        nota.textContent = t(statoInstallazione() === 'finita' ? 'procedura.bloccata_finita' : 'procedura.bloccata');
      }
    });
  }

  // ------------------------------------------------------------ insieme

  function disegnaPiede() {
    const piede = qui('#piede');
    piede.textContent = '';
    const [prima, dopo] = t('comune.piede').split('{autore}');
    piede.appendChild(document.createTextNode(prima || ''));
    const collegamento = crea('a', '', 'Lomazzi Federico');
    collegamento.href = SITO_AUTORE;
    collegamento.rel = 'noopener';
    collegamento.target = '_blank';
    piede.appendChild(collegamento);
    piede.appendChild(document.createTextNode(dopo || ''));
  }

  function disegnaTutto() {
    LiberanosLingue.applicaAllaPagina();
    document.title = `${t('accesso.titolo')} · ${t('comune.liberanos')}`;
    disegnaPiede();
    disegnaPassi();
    disegnaAspetto();
    disegnaChiavi();
    disegnaScelti();
    disegnaCatalogo();
    disegnaAmministratore();
    disegnaDominio();
    if (passoAttivo === 'installazione') {
      disegnaInstallazione();
      disegnaAvanzamento(ultimaInstallazione);
    }
    bloccaSeInstallata();
  }

  function primoDaFare() {
    if (['in_coda', 'in_corso', 'finita', 'errore'].includes(statoInstallazione())) {
      return 'installazione';
    }
    return PASSI.find((passo) => !fatto(passo)) || 'installazione';
  }

  async function avvia() {
    await LiberanosLingue.prepara('/lingue');
    LiberanosSelettoreLingua.monta(qui('#lingua'), async (codice) => {
      await LiberanosLingue.prepara('/lingue', codice);
      disegnaTutto();
    });
    disegnaPiede();
    try {
      const { stato, corpo } = await leggi('/api/procedura');
      if (stato !== 200) {
        throw new Error(String(stato));
      }
      situazione = corpo;
      richiestaInstallazione = (situazione.installazione && situazione.installazione.richiesta) || 0;
    } catch (errore) {
      if (errore.message === 'accesso') {
        return;
      }
      qui('#caricamento').hidden = true;
      const riquadro = qui('#errore-generale');
      riquadro.hidden = false;
      riquadro.textContent = t('procedura.errore.rete');
      return;
    }
    qui('#caricamento').hidden = true;
    qui('#impaginato').hidden = false;
    qui('#modulo-aspetto').addEventListener('submit', inviaAspetto);
    qui('#nome-chat').addEventListener('input', () => {
      qui('#saluto-chat').placeholder = t('chat.saluto_predefinito', { nome: qui('#nome-chat').value.trim() || 'Liberanos' });
      aggiornaAnteprimaLogo();
    });
    qui('#file-logo').addEventListener('change', sceltaLogo);
    qui('#togli-logo').addEventListener('click', () => {
      logoNuovo = null;
      logoTogli = true;
      aggiornaAnteprimaLogo();
    });
    qui('#modulo-chiavi').addEventListener('submit', inviaChiavi);
    qui('#salva-modelli').addEventListener('click', inviaModelli);
    qui('#cerca-modello').addEventListener('input', disegnaCatalogo);
    qui('#modulo-admin').addEventListener('submit', inviaAmministratore);
    qui('#modulo-dominio').addEventListener('submit', inviaDominio);
    qui('#installa').addEventListener('click', avviaInstallazione);
    qui('#esci').addEventListener('click', async () => {
      try {
        await fetch('/api/esci', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      } finally {
        window.location.replace('/accesso/');
      }
    });
    disegnaTutto();
    apri(primoDaFare());
  }

  document.addEventListener('DOMContentLoaded', avvia);
})();
