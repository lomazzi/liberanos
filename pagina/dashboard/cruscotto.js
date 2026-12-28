/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const SEZIONI = ['panoramica', 'aspetto', 'modelli', 'chiavi', 'potenziamenti', 'guardrail', 'account', 'copie', 'aggiornamenti', 'diagnosi', 'disinstalla'];
  const POTENZIAMENTI = ['ricerca', 'documenti', 'ocr', 'voce', 'immagini', 'wolfram'];
  const PER_ACCOUNT = ['ricerca', 'documenti', 'personalita', 'immagini', 'wolfram'];
  const MASSIMO_MODELLI = 12;
  const LOGO_MASSIMO = 512 * 1024;

  let dati = null;
  let sezione = 'panoramica';
  let scelti = [];
  let catalogo = null;
  let logoNuovo = null;
  let logoTogli = false;
  let matrice = {};
  let predefiniti = {};
  let lavoro = null;
  let sondaggio = null;
  let firmaVista = '';
  let guardrail = null;
  let guardrailToccato = false;
  let regolaAperta = null;

  const t = (chiave, parametri) => LiberanosLingue.traduci(chiave, parametri);
  const qui = (selettore, radice) => (radice || document).querySelector(selettore);
  const tutti = (selettore, radice) => Array.from((radice || document).querySelectorAll(selettore));
  const pannello = (nome) => qui(`.pannello[data-sezione="${nome}"]`);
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
  const stato = () => (dati && dati.stato) || {};
  const prezzo = (valore) => (typeof valore === 'number' ? (valore === 0 ? '0' : valore < 0.1 ? valore.toFixed(3) : valore.toFixed(2)) : '—');
  const dollari = (valore) => (typeof valore === 'number' ? `${valore.toFixed(2)} $` : '—');

  // ------------------------------------------------------------ server

  async function leggi(percorso) {
    const risposta = await fetch(percorso, { credentials: 'same-origin', cache: 'no-store' });
    if (risposta.status === 401) {
      window.location.replace('/accesso/');
      throw new Error('accesso');
    }
    return { stato: risposta.status, corpo: await risposta.json().catch(() => ({})) };
  }

  async function chiedi(azione, corpo) {
    // ogni modifica diventa una richiesta in coda: la esegue root, qui se ne segue l'avanzamento
    const risposta = await fetch('/api/cruscotto/azione', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ azione, dati: corpo || {} })
    });
    if (risposta.status === 401) {
      window.location.replace('/accesso/');
      throw new Error('accesso');
    }
    const json = await risposta.json().catch(() => ({}));
    if (risposta.status !== 200 || !json.id) {
      throw new Error(json.errore || `procedura.errore.generico|${risposta.status}`);
    }
    return json.id;
  }

  function testoErrore(messaggio) {
    if (messaggio.startsWith('procedura.errore.generico|')) {
      return t('procedura.errore.generico', { codice: messaggio.split('|')[1] });
    }
    if (messaggio === 'Failed to fetch') {
      return t('procedura.errore.rete');
    }
    return t(messaggio);
  }

  async function ricarica() {
    const { stato: codice, corpo } = await leggi('/api/cruscotto');
    if (codice !== 200) {
      throw new Error(String(codice));
    }
    dati = corpo;
  }

  // ------------------------------------------------------------ lavoro in corso

  async function avvia(azione, corpo, titolo, origine) {
    const riquadro = origine ? qui('.esito-passo', origine) : null;
    if (riquadro) {
      riquadro.hidden = true;
    }
    try {
      const id = await chiedi(azione, corpo);
      lavoro = { id, azione, titolo, dati: null, mancate: 0 };
      mostraLavoro();
      seguiLavoro();
      return true;
    } catch (errore) {
      if (errore.message !== 'accesso' && riquadro) {
        riquadro.hidden = false;
        riquadro.className = 'esito-passo avviso errore';
        riquadro.textContent = testoErrore(errore.message);
      }
      return false;
    }
  }

  function seguiLavoro() {
    clearInterval(sondaggio);
    const giro = async () => {
      if (!lavoro) {
        return;
      }
      try {
        const { corpo } = await leggi(`/api/cruscotto/azione/${lavoro.id}`);
        lavoro.dati = corpo && corpo.stato ? corpo : null;
        lavoro.mancate = 0;
      } catch (errore) {
        // quando LibreChat o il servizio ripartono, qualche secondo senza risposta è normale
        lavoro.mancate += 1;
      }
      mostraLavoro();
      if (lavoro.dati && ['finita', 'errore'].includes(lavoro.dati.stato)) {
        clearInterval(sondaggio);
        sondaggio = null;
        // salvate davvero, le impostazioni del Guardrail tornano quelle del server; rifiutate, restano quelle del modulo
        if (lavoro.azione === 'guardrail' && lavoro.dati.stato === 'finita') {
          guardrailToccato = false;
        }
        try {
          await ricarica();
        } catch (errore) {
          /* resta lo stato di prima */
        }
        disegnaTutto();
      }
    };
    giro();
    sondaggio = setInterval(giro, 1500);
  }

  function mostraLavoro() {
    const scheda = qui('#lavoro');
    if (!lavoro) {
      scheda.hidden = true;
      return;
    }
    scheda.hidden = false;
    const d = lavoro.dati;
    qui('#lavoro-titolo').textContent = lavoro.titolo || t(`cruscotto.azione.${lavoro.azione}`);
    const passi = (d && d.passi) || [];
    const conclusi = passi.filter((p) => ['fatto', 'saltato'].includes(p.stato)).length;
    const percento = passi.length ? Math.round((conclusi / passi.length) * 100) : 3;
    const finito = d && d.stato === 'finita';
    const errore = d && d.stato === 'errore';
    qui('#lavoro-spiegazione').textContent = t(finito ? 'cruscotto.lavoro.fatto' : errore ? 'cruscotto.lavoro.errore'
      : (!d ? 'cruscotto.lavoro.in_coda' : 'cruscotto.lavoro.in_corso'));
    const avanzamento = qui('#lavoro-avanzamento');
    avanzamento.hidden = finito;
    avanzamento.classList.toggle('interrotto', Boolean(errore));
    avanzamento.classList.toggle('senza-risposta', lavoro.mancate >= 3);
    qui('#lavoro-barra').style.width = `${Math.max(percento, 3)}%`;
    const corrente = passi.find((p) => p.stato === 'in_corso');
    let testo = t(lavoro.mancate >= 3 ? 'procedura.installa.senza_risposta' : 'cruscotto.lavoro.attendo');
    if (corrente) {
      testo = t(`installa.passo.${corrente.id}`);
    }
    qui('#lavoro-attuale').textContent = testo;
    const elenco = qui('#lavoro-passi');
    elenco.textContent = '';
    const segni = { fatto: ['ok', '✓'], saltato: ['saltato', '–'], errore: ['blocco', '!'], in_corso: ['in-corso', '…'], attesa: ['attesa', ''] };
    passi.forEach((passo) => {
      const [classe, segno] = segni[passo.stato] || segni.attesa;
      const voce = crea('li', classe);
      voce.appendChild(crea('span', 'segno', segno));
      const testi = crea('span', 'testo', t(`installa.passo.${passo.id}`));
      if (passo.stato === 'saltato') {
        testi.appendChild(crea('span', 'nota-passo', t('cruscotto.lavoro.non_serve')));
      }
      if (Array.isArray(passo.sotto) && passo.sotto.length && ['in_corso', 'errore'].includes(passo.stato)) {
        testi.appendChild(disegnaSotto(passo.sotto));
      }
      voce.appendChild(testi);
      elenco.appendChild(voce);
    });
    const avvisi = qui('#lavoro-avvisi');
    avvisi.textContent = '';
    ((d && d.avvisi) || []).forEach((a) => avvisi.appendChild(crea('p', 'avviso adatta-avviso', t(a.chiave, a.parametri || {}))));
    avvisi.hidden = !avvisi.childNodes.length;
    const riquadroErrore = qui('#lavoro-errore');
    riquadroErrore.textContent = '';
    riquadroErrore.hidden = !(errore && d.errore);
    if (!riquadroErrore.hidden) {
      riquadroErrore.appendChild(crea('span', '', t(d.errore.chiave, d.errore.parametri || {})));
    }
    qui('#lavoro-chiudi').hidden = !(finito || errore);
  }

  function disegnaSotto(sotto) {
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

  function dimensione(byte) {
    // sotto il mega in KB, sopra in MB o GB
    const b = Number(byte) || 0;
    if (b < 1048576) {
      return `${Math.max(1, Math.round(b / 1024))} KB`;
    }
    if (b < 1073741824) {
      return `${(b / 1048576).toFixed(1)} MB`;
    }
    return `${(b / 1073741824).toFixed(2)} GB`;
  }

  // ------------------------------------------------------------ sezioni

  function disegnaSezioni() {
    const elenco = qui('#sezioni');
    elenco.textContent = '';
    SEZIONI.forEach((nome) => {
      const voce = crea('li', nome === sezione ? 'attivo' : '');
      const pulsante = crea('button', 'voce-passo', t(`cruscotto.sezione.${nome}`));
      pulsante.type = 'button';
      pulsante.dataset.sezione = nome;
      if (nome === sezione) {
        pulsante.setAttribute('aria-current', 'page');
      }
      pulsante.addEventListener('click', () => apri(nome));
      voce.appendChild(pulsante);
      elenco.appendChild(voce);
    });
  }

  function apri(nome) {
    sezione = nome;
    tutti('.pannello').forEach((p) => { p.hidden = p.dataset.sezione !== nome; });
    disegnaSezioni();
    if (nome === 'modelli') {
      preparaCatalogo();
    }
    try {
      history.replaceState(null, '', `#${nome}`);
    } catch (errore) {
      /* niente */
    }
  }

  // ------------------------------------------------------------ panoramica

  function indicatore(titolo, valore, nota) {
    const scheda = crea('div', 'indicatore');
    scheda.append(crea('span', 'indicatore-titolo', titolo), crea('strong', 'indicatore-valore', valore));
    if (nota) {
      scheda.appendChild(crea('span', 'indicatore-nota', nota));
    }
    return scheda;
  }

  function disegnaPanoramica() {
    const s = stato();
    const chat = s.chat || {};
    qui('#nome-chat').textContent = (s.aspetto && s.aspetto.nome) || t('comune.liberanos');
    qui('#indirizzo-chat').textContent = chat.origine ? t('cruscotto.indirizzo_chat', { indirizzo: `${chat.origine}/`, versione: s.versione || '' }) : '';
    qui('#apri-chat').href = chat.origine ? `${chat.origine}/` : '/';
    const indicatori = qui('#indicatori');
    indicatori.textContent = '';
    const o = s.openrouter || {};
    indicatori.appendChild(indicatore(t('cruscotto.spesa_oggi'), dollari(o.usage_daily), t('cruscotto.spesa_mese', { dollari: dollari(o.usage_monthly) })));
    indicatori.appendChild(indicatore(t('cruscotto.tetto'), typeof o.limit_remaining === 'number' ? dollari(o.limit_remaining) : t('cruscotto.senza_tetto'),
      typeof o.limit === 'number' ? t('cruscotto.tetto_di', { dollari: dollari(o.limit) }) : ''));
    const m = s.memoria || {};
    indicatori.appendChild(indicatore(t('cruscotto.memoria'), `${m.disponibile_mb || 0} MB`, t('cruscotto.memoria_di', { totale: m.totale_mb || 0 })));
    const k = s.disco || {};
    indicatori.appendChild(indicatore(t('cruscotto.disco'), `${k.libero_gb || 0} GB`, t('cruscotto.disco_di', { totale: k.totale_gb || 0 })));
    indicatori.appendChild(indicatore(t('cruscotto.sezione.account'), String((s.utenti || []).length), ''));
    const copie = s.copie || [];
    indicatori.appendChild(indicatore(t('cruscotto.ultima_copia'), copie.length ? new Date(copie[0].quando * 1000).toLocaleString() : '—', ''));

    const contenitori = qui('#contenitori');
    contenitori.textContent = '';
    (s.contenitori || []).forEach((c) => {
      const voce = crea('li', c.attivo ? 'ok' : 'blocco');
      voce.appendChild(crea('span', 'segno', c.attivo ? '✓' : '!'));
      const testo = crea('span', 'testo', c.nome.replace(/^liberanos-/, ''));
      testo.appendChild(crea('span', 'nota-passo', c.stato));
      voce.appendChild(testo);
      contenitori.appendChild(voce);
    });
    if (!(s.contenitori || []).length) {
      contenitori.appendChild(crea('li', 'nota-piccola', t('cruscotto.nessun_contenitore')));
    }
    const ultime = qui('#ultime-azioni');
    ultime.textContent = '';
    ((dati && dati.azioni) || []).forEach((a) => {
      const classi = { finita: ['ok', '✓'], errore: ['blocco', '!'], in_corso: ['in-corso', '…'], in_coda: ['attesa', ''] };
      const [classe, segno] = classi[a.stato] || classi.in_coda;
      const voce = crea('li', classe);
      voce.appendChild(crea('span', 'segno', segno));
      const testo = crea('span', 'testo', t(`cruscotto.azione.${a.azione}`));
      testo.appendChild(crea('span', 'nota-passo', `${new Date((a.quando || 0) * 1000).toLocaleString()} · ${t(`cruscotto.esito.${a.stato}`)}`));
      voce.appendChild(testo);
      voce.addEventListener('click', () => {
        lavoro = { id: a.id, azione: a.azione, titolo: null, dati: null, mancate: 0 };
        seguiLavoro();
        window.scrollTo({ top: 0, behavior: 'smooth' });
      });
      voce.classList.add('cliccabile');
      ultime.appendChild(voce);
    });
    if (!((dati && dati.azioni) || []).length) {
      ultime.appendChild(crea('li', 'nota-piccola', t('cruscotto.nessuna_azione')));
    }
    qui('#aggiornato-il').textContent = s.aggiornato ? t('cruscotto.aggiornato_il', { quando: new Date(s.aggiornato * 1000).toLocaleString() }) : t('cruscotto.mai_aggiornato');
  }

  // ------------------------------------------------------------ aspetto e stile

  const STILI_PRONTI = ['formale', 'cordiale', 'conciso', 'didattico'];

  function disegnaAspetto() {
    const a = stato().aspetto || {};
    if (!qui('#nome').dataset.toccato) {
      qui('#nome').value = a.nome || '';
    }
    if (!qui('#saluto').dataset.toccato) {
      qui('#saluto').value = a.saluto || '';
    }
    if (!qui('#stile').dataset.toccato) {
      qui('#stile').value = a.stile || '';
    }
    qui('#saluto').placeholder = t('chat.saluto_predefinito', { nome: qui('#nome').value || 'Liberanos' });
    const immagine = qui('#immagine-logo');
    immagine.src = logoNuovo || (logoTogli ? 'data:image/gif;base64,R0lGODlhAQABAAAAACw=' : `/marchio/icona?v=${stato().aggiornato || 0}`);
    qui('#stile-conteggio').textContent = t('cruscotto.stile.caratteri', { usati: qui('#stile').value.length, massimo: 1500 });
    const pronti = qui('#stili-pronti');
    pronti.textContent = '';
    STILI_PRONTI.forEach((nome) => {
      const pulsante = crea('button', 'pulsante secondario piccolo', t(`cruscotto.stile.${nome}`));
      pulsante.type = 'button';
      pulsante.addEventListener('click', () => {
        qui('#stile').value = t(`cruscotto.stile.testo_${nome}`);
        qui('#stile').dataset.toccato = '1';
        disegnaAspetto();
      });
      pronti.appendChild(pulsante);
    });
  }

  function sceltaLogo(evento) {
    const file = evento.target.files && evento.target.files[0];
    evento.target.value = '';
    const riquadro = qui('.esito-passo', qui('#modulo-aspetto'));
    if (!file) {
      return;
    }
    if (!['image/png', 'image/jpeg', 'image/webp', 'image/svg+xml'].includes(file.type) || file.size > LOGO_MASSIMO) {
      riquadro.hidden = false;
      riquadro.className = 'esito-passo avviso errore';
      riquadro.textContent = t(file.size > LOGO_MASSIMO ? 'procedura.errore.logo_dimensione' : 'procedura.errore.logo_tipo', { kb: LOGO_MASSIMO / 1024 });
      return;
    }
    const lettore = new FileReader();
    lettore.onload = () => {
      logoNuovo = String(lettore.result);
      logoTogli = false;
      riquadro.hidden = true;
      disegnaAspetto();
    };
    lettore.readAsDataURL(file);
  }

  // ------------------------------------------------------------ modelli

  function disegnaScelti() {
    const corpo = qui('#corpo-scelti');
    corpo.textContent = '';
    scelti.forEach((modello) => {
      const riga = document.createElement('tr');
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = 'predefinito';
      radio.checked = Boolean(modello.predefinito);
      radio.addEventListener('change', () => scelti.forEach((m) => { m.predefinito = m.id === modello.id; }));
      const cella1 = document.createElement('td');
      cella1.appendChild(radio);
      const etichetta = crea('input', 'campo normale compatto');
      etichetta.maxLength = 40;
      etichetta.value = modello.etichetta;
      etichetta.addEventListener('input', () => { modello.etichetta = etichetta.value; });
      const cella2 = document.createElement('td');
      cella2.appendChild(etichetta);
      const cella4 = crea('td', 'numero', `${prezzo(modello.ingresso)} / ${prezzo(modello.uscita)}`);
      const cella5 = crea('td', 'numero prezzi-manuali');
      ['ingresso', 'uscita'].forEach((campo) => {
        const input = crea('input', 'campo normale compatto stretto');
        input.inputMode = 'decimal';
        input.placeholder = campo === 'ingresso' ? t('cruscotto.modelli.in') : t('cruscotto.modelli.out');
        input.value = modello[`${campo}_manuale`] ?? '';
        input.addEventListener('input', () => { modello[`${campo}_manuale`] = input.value.replace(',', '.'); });
        cella5.appendChild(input);
      });
      const togli = crea('button', 'pulsante secondario piccolo', t('procedura.modelli.togli'));
      togli.type = 'button';
      togli.addEventListener('click', () => {
        scelti = scelti.filter((m) => m.id !== modello.id);
        if (scelti.length && !scelti.some((m) => m.predefinito)) {
          scelti[0].predefinito = true;
        }
        disegnaScelti();
        disegnaCatalogo();
      });
      const cella6 = document.createElement('td');
      cella6.appendChild(togli);
      riga.append(cella1, cella2, crea('td', 'identificativo', modello.id), cella4, cella5, cella6);
      corpo.appendChild(riga);
    });
  }

  async function preparaCatalogo() {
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
      const { stato: codice, corpo } = await leggi('/api/cruscotto/catalogo');
      if (codice !== 200) {
        throw new Error(corpo.errore || 'procedura.errore.catalogo_rete');
      }
      catalogo = corpo;
      riquadro.hidden = true;
      disegnaCatalogo();
    } catch (errore) {
      riquadro.className = 'esito-catalogo avviso errore';
      riquadro.textContent = testoErrore(errore.message);
    }
  }

  function disegnaCatalogo() {
    if (!catalogo) {
      return;
    }
    const ricerca = qui('#cerca-modello').value.trim().toLowerCase();
    const base = ricerca ? catalogo.tutti : (catalogo.curati.length ? catalogo.curati : catalogo.tutti);
    const trovati = base.filter((m) => !ricerca || m.id.toLowerCase().includes(ricerca) || m.nome.toLowerCase().includes(ricerca));
    const elenco = qui('#elenco-catalogo');
    elenco.textContent = '';
    trovati.slice(0, 60).forEach((modello) => {
      const voce = crea('li', 'voce-modello');
      const etichetta = crea('label', 'casella');
      const casella = document.createElement('input');
      casella.type = 'checkbox';
      casella.checked = scelti.some((m) => m.id === modello.id);
      casella.addEventListener('change', () => {
        if (casella.checked && scelti.length >= MASSIMO_MODELLI) {
          casella.checked = false;
          return;
        }
        if (casella.checked) {
          scelti.push({ id: modello.id, etichetta: modello.nome.replace(/^[^:]*:\s*/, '').slice(0, 40), predefinito: !scelti.length,
            ingresso: modello.ingresso, uscita: modello.uscita });
        } else {
          scelti = scelti.filter((m) => m.id !== modello.id);
          if (scelti.length && !scelti.some((m) => m.predefinito)) {
            scelti[0].predefinito = true;
          }
        }
        disegnaScelti();
      });
      const testi = crea('span', 'testi-modello');
      testi.append(crea('strong', '', modello.nome),
        crea('span', 'descrizione-passo', `${modello.id} · ${t('procedura.modelli.prezzo_breve', { ingresso: prezzo(modello.ingresso), uscita: prezzo(modello.uscita) })}`));
      etichetta.append(casella, testi);
      voce.appendChild(etichetta);
      elenco.appendChild(voce);
    });
    qui('#conteggio-ricerca').textContent = t('procedura.modelli.trovati', { trovati: trovati.length, mostrati: Math.min(60, trovati.length) });
  }

  // ------------------------------------------------------------ chiavi

  function disegnaChiavi() {
    const c = stato().chiavi || {};
    qui('#openrouter-vista').textContent = c.openrouter ? t('procedura.chiavi.salvata', { fine: c.openrouter }) : '';
    qui('#tavily-vista').textContent = c.tavily ? t('procedura.chiavi.salvata', { fine: c.tavily }) : '';
    qui('#togli-tavily-riga').hidden = !c.tavily;
    qui('#chiave-openrouter').placeholder = t('procedura.chiavi.lascia_vuoto');
  }

  // ------------------------------------------------------------ potenziamenti

  function campoChiave(nome, campo, vista) {
    const contenitore = crea('div', 'riga-chiave');
    const input = crea('input', 'campo normale largo');
    input.type = 'password';
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.maxLength = 300;
    input.dataset.potenziamento = nome;
    input.dataset.campo = campo;
    input.placeholder = vista ? t('procedura.chiavi.lascia_vuoto') : t('cruscotto.potenziamenti.incolla');
    contenitore.appendChild(input);
    if (vista) {
      contenitore.appendChild(crea('span', 'nota-piccola salvata', t('procedura.chiavi.salvata', { fine: vista })));
    }
    return contenitore;
  }

  function selettore(nome, campo, valori, attuale) {
    const select = crea('select', 'campo normale');
    select.dataset.potenziamento = nome;
    select.dataset.campo = campo;
    valori.forEach((valore) => {
      const opzione = crea('option', '', t(`cruscotto.potenziamenti.${nome}.${campo}.${valore}`));
      opzione.value = valore;
      opzione.selected = valore === attuale;
      select.appendChild(opzione);
    });
    return select;
  }

  function disegnaPotenziamenti() {
    const s = stato();
    const p = s.potenziamenti || {};
    const completa = (s.ambiente || {}).esito === 'completa';
    const contenitore = qui('#schede-potenziamenti');
    if (contenitore.dataset.disegnato === firmaVista) {
      return;
    }
    contenitore.dataset.disegnato = firmaVista;
    contenitore.textContent = '';
    POTENZIAMENTI.forEach((nome) => {
      const voce = p[nome] || {};
      const scheda = crea('div', 'scheda-potenziamento');
      const testa = crea('label', 'casella testa-potenziamento');
      const casella = document.createElement('input');
      casella.type = 'checkbox';
      casella.checked = Boolean(voce.attivo);
      casella.dataset.potenziamento = nome;
      casella.dataset.campo = 'attivo';
      const disabilitato = (nome === 'documenti' && !completa) || (nome === 'ricerca' && !(s.chiavi || {}).tavily);
      casella.disabled = disabilitato;
      const titoli = crea('span', 'testi-modello');
      titoli.append(crea('strong', '', t(`cruscotto.potenziamenti.${nome}.nome`)), crea('span', 'descrizione-passo', t(`cruscotto.potenziamenti.${nome}.descrizione`)));
      testa.append(casella, titoli);
      scheda.appendChild(testa);
      const corpo = crea('div', 'corpo-potenziamento');
      if (nome === 'ricerca') {
        corpo.appendChild(crea('span', 'etichetta', t('cruscotto.potenziamenti.ricerca.riordino.titolo')));
        corpo.appendChild(selettore('ricerca', 'riordino', ['nessuno', 'jina', 'cohere'], voce.riordino || 'nessuno'));
        corpo.appendChild(campoChiave('ricerca', 'chiave_riordino', voce.chiave_riordino));
        if (!(s.chiavi || {}).tavily) {
          corpo.appendChild(crea('p', 'nota-piccola', t('cruscotto.potenziamenti.ricerca.serve_tavily')));
        }
      } else if (nome === 'immagini') {
        corpo.appendChild(selettore('immagini', 'fornitore', ['openai', 'gemini', 'flux'], voce.fornitore || 'openai'));
        corpo.appendChild(campoChiave('immagini', 'chiave', voce.chiave));
      } else if (nome === 'documenti') {
        if (!completa) {
          corpo.appendChild(crea('p', 'nota-piccola', t('cruscotto.potenziamenti.documenti.solo_completa')));
        }
        corpo.appendChild(selettore('documenti', 'fornitore', ['openrouter', 'openai'], voce.fornitore || 'openrouter'));
        corpo.appendChild(campoChiave('documenti', 'chiave', voce.chiave));
      } else {
        corpo.appendChild(campoChiave(nome, 'chiave', voce.chiave));
      }
      corpo.appendChild(crea('p', 'nota-piccola', t(`cruscotto.potenziamenti.${nome}.nota`)));
      scheda.appendChild(corpo);
      contenitore.appendChild(scheda);
    });
    aggiornaCampiPotenziamenti();
  }

  function aggiornaCampiPotenziamenti() {
    // la chiave di riordino serve solo se si sceglie un riordino; quella dei documenti solo con OpenAI
    const riordino = qui('select[data-potenziamento="ricerca"][data-campo="riordino"]');
    const chiaveRiordino = qui('input[data-potenziamento="ricerca"][data-campo="chiave_riordino"]');
    if (riordino && chiaveRiordino) {
      chiaveRiordino.closest('.riga-chiave').hidden = riordino.value === 'nessuno';
    }
    const documenti = qui('select[data-potenziamento="documenti"][data-campo="fornitore"]');
    const chiaveDocumenti = qui('input[data-potenziamento="documenti"][data-campo="chiave"]');
    if (documenti && chiaveDocumenti) {
      chiaveDocumenti.closest('.riga-chiave').hidden = documenti.value !== 'openai';
    }
  }

  function disegnaMatrice() {
    const s = stato();
    const tabella = qui('#matrice');
    tabella.textContent = '';
    const testa = crea('thead');
    const riga = crea('tr');
    riga.appendChild(crea('th', '', t('cruscotto.sezione.account')));
    PER_ACCOUNT.forEach((nome) => riga.appendChild(crea('th', 'centro', t(`cruscotto.colonna.${nome}`))));
    testa.appendChild(riga);
    tabella.appendChild(testa);
    const corpo = crea('tbody');
    const rigaAccount = (email, etichetta, flags, fisso) => {
      const tr = crea('tr', fisso ? 'riga-fissa' : '');
      const cella = crea('td');
      cella.appendChild(crea('span', 'nome-account', etichetta));
      tr.appendChild(cella);
      PER_ACCOUNT.forEach((nome) => {
        const td = crea('td', 'centro');
        const casella = document.createElement('input');
        casella.type = 'checkbox';
        casella.checked = fisso ? true : Boolean(flags[nome]);
        casella.disabled = fisso;
        casella.setAttribute('aria-label', `${etichetta} · ${t(`cruscotto.colonna.${nome}`)}`);
        casella.addEventListener('change', () => {
          if (email === '*') {
            predefiniti[nome] = casella.checked;
          } else {
            matrice[email] = Object.assign({}, matrice[email] || predefiniti, { [nome]: casella.checked });
          }
        });
        td.appendChild(casella);
        tr.appendChild(td);
      });
      corpo.appendChild(tr);
    };
    rigaAccount('*', t('cruscotto.potenziamenti.predefiniti'), predefiniti, false);
    (s.utenti || []).forEach((u) => {
      if (u.ruolo === 'ADMIN') {
        rigaAccount(u.email, `${u.email} · ${t('cruscotto.account.admin')}`, {}, true);
      } else {
        rigaAccount(u.email, u.email, matrice[u.email] || predefiniti, false);
      }
    });
    tabella.appendChild(corpo);
  }

  function raccogliPotenziamenti() {
    const corpo = {};
    tutti('[data-potenziamento]', qui('#schede-potenziamenti')).forEach((campo) => {
      const nome = campo.dataset.potenziamento;
      corpo[nome] = corpo[nome] || {};
      if (campo.type === 'checkbox') {
        corpo[nome][campo.dataset.campo] = campo.checked;
      } else if (campo.value.trim()) {
        corpo[nome][campo.dataset.campo] = campo.value.trim();
      }
    });
    corpo.predefiniti = predefiniti;
    const account = {};
    (stato().utenti || []).forEach((u) => {
      if (u.ruolo !== 'ADMIN') {
        account[u.email] = matrice[u.email] || predefiniti;
      }
    });
    corpo.account = account;
    return corpo;
  }

  // ------------------------------------------------------------ guardrail

  function disegnaGuardrail() {
    // il modulo lavora su una copia: si riscrive dal server solo quando arrivano dati nuovi
    const s = stato();
    const g = s.guardrail || {};
    const modulo = qui('#modulo-guardrail');
    if (!guardrail) {
      return;
    }
    const contatori = g.contatori || {};
    const oggi = contatori.oggi || {};
    const settimana = contatori.settimana || {};
    const indicatori = qui('#guardrail-contatori');
    indicatori.textContent = '';
    indicatori.appendChild(indicatore(t('cruscotto.guardrail.oscurati_oggi'), String(oggi.oscurati || 0), t('cruscotto.guardrail.richieste_nota', { richieste: oggi.richieste || 0 })));
    indicatori.appendChild(indicatore(t('cruscotto.guardrail.oscurati_settimana'), String(settimana.oscurati || 0), t('cruscotto.guardrail.richieste_nota', { richieste: settimana.richieste || 0 })));
    indicatori.appendChild(indicatore(t('cruscotto.guardrail.fermati'), String(settimana.bloccati || 0), t('cruscotto.guardrail.fermati_nota')));
    indicatori.appendChild(indicatore(t('cruscotto.guardrail.senza'), String(settimana.senza_anonimizzazione || 0), t('cruscotto.guardrail.fermati_nota')));
    // mentre si scrive in una regola non si ridisegna niente: il disegno nuovo arriva quando si esce dal modulo
    if (modulo.dataset.disegnato === firmaVista || (guardrailToccato && modulo.contains(document.activeElement))) {
      aggiornaStatoGuardrail();
      return;
    }
    modulo.dataset.disegnato = firmaVista;
    const anon = guardrail.anonimizzazione;
    qui('#guardrail-attivo').checked = guardrail.attivo;
    qui('#anonimizzazione-attiva').checked = anon.attiva;
    const riempi = (selettore, valori, chiave, attuale) => {
      const campo = qui(selettore);
      campo.textContent = '';
      valori.forEach((valore) => {
        const opzione = crea('option', '', t(`${chiave}.${valore}`));
        opzione.value = valore;
        opzione.selected = valore === attuale;
        campo.appendChild(opzione);
      });
    };
    riempi('#guardrail-profilo', Object.keys(g.profili || { generale: [] }), 'cruscotto.guardrail.profili', anon.profilo);
    riempi('#guardrail-approvazione', ['sempre', 'dati', 'mai'], 'cruscotto.guardrail.approvazione', anon.approvazione);
    riempi('#guardrail-non-leggibili', ['consenti', 'blocca'], 'cruscotto.guardrail.non_leggibili', anon.non_leggibili);
    riempi('#guardrail-disattivabile', ['tutti', 'account', 'amministratori', 'nessuno'], 'cruscotto.guardrail.disattivabile', anon.disattivabile);
    qui('#guardrail-fermi-sempre').checked = anon.fermi_sempre !== false;
    qui('#guardrail-tempo').value = anon.tempo_massimo || 10;
    disegnaRegole();
    disegnaAccountInterruttore();
    const strumenti = qui('#guardrail-strumenti');
    strumenti.textContent = '';
    (g.strumenti || []).forEach((nome) => {
      const etichetta = crea('label', 'casella riga-guardrail');
      const casella = document.createElement('input');
      casella.type = 'checkbox';
      casella.checked = anon.strumenti_valori_veri.includes(nome);
      casella.addEventListener('change', () => {
        anon.strumenti_valori_veri = anon.strumenti_valori_veri.filter((n) => n !== nome);
        if (casella.checked) {
          anon.strumenti_valori_veri.push(nome);
        }
      });
      etichetta.append(casella, crea('span', '', t(`cruscotto.guardrail.strumento.${nome}`)));
      strumenti.appendChild(etichetta);
    });
    aggiornaStatoGuardrail();
  }

  function disegnaAccountInterruttore() {
    // con "amministratori e account scelti": una casella per ogni account che non è amministratore
    const anon = guardrail.anonimizzazione;
    const riquadro = qui('#guardrail-account');
    riquadro.textContent = '';
    riquadro.hidden = anon.disattivabile !== 'account';
    const scelti = new Set((anon.account_interruttore || []).map((e) => e.toLowerCase()));
    const conti = (stato().utenti || []).filter((u) => u.ruolo !== 'ADMIN' && u.email);
    if (!conti.length) {
      riquadro.appendChild(crea('p', 'nota-piccola', t('cruscotto.guardrail.account_nessuno')));
    }
    conti.forEach((utente) => {
      const etichetta = crea('label', 'casella riga-guardrail');
      const casella = document.createElement('input');
      casella.type = 'checkbox';
      casella.dataset.account = utente.email.toLowerCase();
      casella.checked = scelti.has(utente.email.toLowerCase());
      etichetta.append(casella, crea('span', '', utente.nome ? `${utente.nome} · ${utente.email}` : utente.email));
      riquadro.appendChild(etichetta);
    });
    // chi è scelto ma non c'è più tra gli account resta nella lista finché l'amministratore non lo toglie
    scelti.forEach((email) => {
      if (!conti.some((u) => u.email.toLowerCase() === email)) {
        const etichetta = crea('label', 'casella riga-guardrail');
        const casella = document.createElement('input');
        casella.type = 'checkbox';
        casella.dataset.account = email;
        casella.checked = true;
        etichetta.append(casella, crea('span', '', `${email} · ${t('cruscotto.guardrail.account_assente')}`));
        riquadro.appendChild(etichetta);
      }
    });
    riquadro.prepend(crea('p', 'nota-piccola', t('cruscotto.guardrail.account_nota')));
  }

  // ---- regole: lette dall'alto in basso, per ogni dato decide la prima che lo prende

  const DOVE_REGOLA = ['utente', 'assistente', 'sistema', 'strumenti', 'argomenti', 'indici'];

  function regolaVuota() {
    const anon = guardrail.anonimizzazione;
    let numero = anon.regole.length + 1;
    while (anon.regole.some((r) => r.id === `regola-${numero}`)) {
      numero += 1;
    }
    return {
      id: `regola-${numero}`, nome: t('cruscotto.guardrail.nuova_nome', { numero }), attiva: true, tipo: 'elenco', valori: [],
      distingui_maiuscole: false, controllo: 'nessuno', lunghezza: [0, 0], prima: [], non_prima: [], dopo: [], finestra: 40,
      dove: DOVE_REGOLA.slice(), azione: 'oscura', etichetta: 'DATO', ripristina: true, esempi_si: [], esempi_no: [], nota: ''
    };
  }

  function idLibero(base) {
    const anon = guardrail.anonimizzazione;
    const radice = base.replace(/[^a-z0-9-]/g, '').slice(0, 24) || 'regola';
    let numero = 2;
    let candidato = `${radice}-${numero}`;
    while (anon.regole.some((r) => r.id === candidato)) {
      numero += 1;
      candidato = `${radice}-${numero}`;
    }
    return candidato;
  }

  function riassuntoRegola(r) {
    let cosa;
    if (r.tipo === 'rilevatore') {
      cosa = (r.valori || []).map((v) => t(`cruscotto.guardrail.rilevatore.${v}`)).join(', ') || '—';
    } else if (r.tipo === 'elenco') {
      cosa = t('cruscotto.guardrail.riassunto_elenco', { voci: (r.valori || []).length });
    } else {
      const primo = (r.valori || [])[0] || '—';
      cosa = `${t(`cruscotto.guardrail.tipo.${r.tipo}`)}: ${primo.length > 40 ? `${primo.slice(0, 40)}…` : primo}${(r.valori || []).length > 1 ? ` (+${r.valori.length - 1})` : ''}`;
    }
    const condizioni = [];
    if ((r.prima || []).length) {
      condizioni.push(t(r.finestra === 0 ? 'cruscotto.guardrail.riassunto_subito' : 'cruscotto.guardrail.riassunto_prima', { parola: r.prima[0], altre: r.prima.length - 1 }));
    }
    if ((r.non_prima || []).length || (r.dopo || []).length || r.controllo !== 'nessuno' || (r.lunghezza || [0, 0]).some(Boolean)) {
      condizioni.push(t('cruscotto.guardrail.riassunto_condizioni'));
    }
    if ((r.dove || []).length < DOVE_REGOLA.length) {
      condizioni.push(t('cruscotto.guardrail.riassunto_dove', { parti: r.dove.map((d) => t(`cruscotto.guardrail.dove.${d}`)).join(', ') }));
    }
    return [cosa].concat(condizioni).join(' · ');
  }

  function campoRegola(chiave, elemento, nota) {
    const blocco = crea('div', 'campo-regola');
    const etichetta = crea('span', 'etichetta-regola', t(`cruscotto.guardrail.campo.${chiave}`));
    blocco.append(etichetta, elemento);
    if (nota) {
      blocco.appendChild(crea('span', 'nota-piccola', t(nota)));
    }
    return blocco;
  }

  function scelta(campo, valori, chiave, attuale) {
    const elemento = crea('select', 'campo normale');
    elemento.dataset.campo = campo;
    valori.forEach((valore) => {
      const opzione = crea('option', '', t(`${chiave}.${valore}`));
      opzione.value = valore;
      opzione.selected = valore === attuale;
      elemento.appendChild(opzione);
    });
    return elemento;
  }

  function areaRighe(campo, valori, righeVisibili, segnaposto) {
    const area = crea('textarea', 'campo normale largo area-guardrail');
    area.dataset.campo = campo;
    area.rows = righeVisibili;
    area.spellcheck = false;
    area.autocomplete = 'off';
    area.value = (valori || []).join('\n');
    if (segnaposto) {
      area.placeholder = t(segnaposto);
    }
    return area;
  }

  function casellaRegola(campo, valore, testo, attiva) {
    const etichetta = crea('label', 'casella');
    const casella = document.createElement('input');
    casella.type = 'checkbox';
    casella.dataset.campo = campo;
    if (valore !== null) {
      casella.value = valore;
    }
    casella.checked = attiva;
    etichetta.append(casella, crea('span', '', testo));
    return etichetta;
  }

  function numeroRegola(campo, valore, minimo, massimo) {
    const elemento = crea('input', 'campo normale corto');
    elemento.type = 'number';
    elemento.dataset.campo = campo;
    elemento.min = String(minimo);
    elemento.max = String(massimo);
    elemento.value = String(valore);
    return elemento;
  }

  function schedaRegola(r, indice) {
    const g = stato().guardrail || {};
    const settimana = (g.contatori && g.contatori.settimana) || {};
    const voce = crea('li', `regola-guardrail${r.attiva ? '' : ' spenta'}${regolaAperta === r.id ? ' aperta' : ''}`);
    voce.dataset.indice = String(indice);
    const testa = crea('div', 'testa-regola');
    const accesa = document.createElement('input');
    accesa.type = 'checkbox';
    accesa.dataset.campo = 'attiva';
    accesa.checked = r.attiva;
    accesa.setAttribute('aria-label', t('cruscotto.guardrail.regola_attiva', { nome: r.nome }));
    const titolo = crea('button', 'titolo-regola');
    titolo.type = 'button';
    titolo.dataset.comando = 'apri';
    titolo.setAttribute('aria-expanded', regolaAperta === r.id ? 'true' : 'false');
    titolo.append(crea('strong', '', r.nome), crea('span', 'riassunto-regola', riassuntoRegola(r)));
    const azione = crea('span', `pillola-azione azione-${r.azione}`, t(`cruscotto.guardrail.azione_regola.${r.azione}`));
    const conteggio = crea('span', 'conteggio-regola', String(settimana[`regola:${r.id}`] || 0));
    conteggio.title = t('cruscotto.guardrail.conteggio_regola');
    const comandi = crea('div', 'comandi-regola');
    [['su', '↑'], ['giu', '↓'], ['duplica', '⧉'], ['elimina', '✕']].forEach(([comando, segno]) => {
      const pulsante = crea('button', 'comando-regola', segno);
      pulsante.type = 'button';
      pulsante.dataset.comando = comando;
      pulsante.setAttribute('aria-label', t(`cruscotto.guardrail.comando.${comando}`));
      pulsante.title = t(`cruscotto.guardrail.comando.${comando}`);
      comandi.appendChild(pulsante);
    });
    testa.append(crea('span', 'numero-regola', String(indice + 1)), accesa, titolo, azione, conteggio, comandi);
    voce.appendChild(testa);
    if (regolaAperta !== r.id) {
      return voce;
    }
    const corpo = crea('div', 'corpo-regola');
    const nome = crea('input', 'campo normale largo');
    nome.dataset.campo = 'nome';
    nome.maxLength = 80;
    nome.value = r.nome;
    corpo.appendChild(campoRegola('nome', nome));
    const riga = crea('div', 'riga-campi');
    riga.appendChild(campoRegola('azione', scelta('azione', g.azioni || ['oscura', 'lascia', 'ferma', 'conta'], 'cruscotto.guardrail.azione_regola', r.azione),
      `cruscotto.guardrail.azione_nota.${r.azione}`));
    if (r.azione === 'oscura' || r.azione === 'ferma') {
      const etichetta = crea('input', 'campo normale');
      etichetta.dataset.campo = 'etichetta';
      etichetta.maxLength = 20;
      etichetta.value = r.etichetta || '';
      etichetta.placeholder = 'DATO';
      riga.appendChild(campoRegola('etichetta', etichetta, 'cruscotto.guardrail.etichetta_nota'));
    }
    corpo.appendChild(riga);
    corpo.appendChild(campoRegola('tipo', scelta('tipo', g.tipi || ['rilevatore', 'elenco', 'maschera', 'regex'], 'cruscotto.guardrail.tipo', r.tipo),
      `cruscotto.guardrail.tipo_nota.${r.tipo}`));
    if (r.tipo === 'rilevatore') {
      const caselle = crea('div', 'caselle-guardrail');
      (g.rilevatori || []).forEach((nomeRilevatore) => {
        caselle.appendChild(casellaRegola('rilevatore', nomeRilevatore, t(`cruscotto.guardrail.rilevatore.${nomeRilevatore}`), (r.valori || []).includes(nomeRilevatore)));
      });
      corpo.appendChild(campoRegola('rilevatori', caselle));
    } else {
      corpo.appendChild(campoRegola(`valori_${r.tipo}`, areaRighe('valori', r.valori, r.tipo === 'elenco' ? 6 : 3, `cruscotto.guardrail.esempio_${r.tipo}`)));
      if (r.tipo !== 'regex') {
        corpo.appendChild(casellaRegola('distingui_maiuscole', null, t('cruscotto.guardrail.campo.distingui_maiuscole'), r.distingui_maiuscole));
      }
    }
    const condizioni = crea('details', 'condizioni-regola');
    const aperte = (r.prima || []).length || (r.non_prima || []).length || (r.dopo || []).length || r.controllo !== 'nessuno' || (r.lunghezza || [0, 0]).some(Boolean);
    condizioni.open = Boolean(aperte);
    condizioni.appendChild(crea('summary', '', t('cruscotto.guardrail.condizioni')));
    const prima = areaRighe('prima', r.prima, 3, 'cruscotto.guardrail.esempio_prima');
    condizioni.appendChild(campoRegola('prima', prima, 'cruscotto.guardrail.prima_nota'));
    const pronte = crea('select', 'campo normale');
    pronte.dataset.comando = 'parole';
    pronte.appendChild(crea('option', '', t('cruscotto.guardrail.parole_pronte')));
    pronte.options[0].value = '';
    ['codici'].concat(Object.keys(g.parole_annuncio || {})).forEach((gruppo) => {
      const opzione = crea('option', '', t(`cruscotto.guardrail.gruppo_parole.${gruppo}`));
      opzione.value = gruppo;
      pronte.appendChild(opzione);
    });
    condizioni.appendChild(pronte);
    const rigaFinestra = crea('div', 'riga-campi');
    rigaFinestra.appendChild(campoRegola('finestra', numeroRegola('finestra', r.finestra, 0, 200), 'cruscotto.guardrail.finestra_nota'));
    condizioni.appendChild(rigaFinestra);
    condizioni.appendChild(campoRegola('non_prima', areaRighe('non_prima', r.non_prima, 2)));
    condizioni.appendChild(campoRegola('dopo', areaRighe('dopo', r.dopo, 2)));
    const rigaControlli = crea('div', 'riga-campi');
    rigaControlli.appendChild(campoRegola('controllo', scelta('controllo', g.controlli || ['nessuno'], 'cruscotto.guardrail.controllo', r.controllo)));
    rigaControlli.appendChild(campoRegola('lunghezza_min', numeroRegola('lunghezza_min', (r.lunghezza || [0, 0])[0], 0, 500)));
    rigaControlli.appendChild(campoRegola('lunghezza_max', numeroRegola('lunghezza_max', (r.lunghezza || [0, 0])[1], 0, 500), 'cruscotto.guardrail.lunghezza_nota'));
    condizioni.appendChild(rigaControlli);
    corpo.appendChild(condizioni);
    const dove = crea('div', 'caselle-guardrail');
    (g.dove || DOVE_REGOLA).forEach((parte) => {
      dove.appendChild(casellaRegola('dove', parte, t(`cruscotto.guardrail.dove.${parte}`), (r.dove || []).includes(parte)));
    });
    corpo.appendChild(campoRegola('dove', dove));
    if (r.azione === 'oscura') {
      const ripristina = casellaRegola('ripristina', null, t('cruscotto.guardrail.campo.ripristina'), r.ripristina !== false);
      ripristina.classList.add('casella-separata');
      corpo.appendChild(ripristina);
    }
    const esempi = crea('div', 'riga-campi');
    esempi.appendChild(campoRegola('esempi_si', areaRighe('esempi_si', r.esempi_si, 2)));
    esempi.appendChild(campoRegola('esempi_no', areaRighe('esempi_no', r.esempi_no, 2)));
    corpo.appendChild(esempi);
    corpo.appendChild(crea('p', 'nota-piccola', t('cruscotto.guardrail.esempi_nota')));
    const nota = crea('input', 'campo normale largo');
    nota.dataset.campo = 'nota';
    nota.maxLength = 300;
    nota.value = r.nota || '';
    corpo.appendChild(campoRegola('nota', nota));
    voce.appendChild(corpo);
    return voce;
  }

  function disegnaRegole() {
    const anon = guardrail.anonimizzazione;
    const elenco = qui('#guardrail-regole');
    elenco.textContent = '';
    anon.regole.forEach((r, i) => elenco.appendChild(schedaRegola(r, i)));
    const attive = anon.regole.filter((r) => r.attiva).length;
    qui('#guardrail-regole-conteggio').textContent = t('cruscotto.guardrail.regole_conteggio', { regole: anon.regole.length, attive });
    aggiornaStatoGuardrail();
  }

  function ridisegnaRegola(indice, fuoco) {
    const elenco = qui('#guardrail-regole');
    const vecchia = elenco.children[indice];
    if (!vecchia) {
      disegnaRegole();
      return;
    }
    const nuova = schedaRegola(guardrail.anonimizzazione.regole[indice], indice);
    elenco.replaceChild(nuova, vecchia);
    aggiornaStatoGuardrail();
    if (fuoco) {
      const campo = qui(`[data-campo="${fuoco}"]`, nuova);
      if (campo) {
        campo.focus();
      }
    }
  }

  function aggiornaCampoRegola(evento) {
    const campo = evento.target.dataset.campo;
    const voce = evento.target.closest('.regola-guardrail');
    if (!campo || !voce) {
      return;
    }
    const indice = Number(voce.dataset.indice);
    const r = guardrail.anonimizzazione.regole[indice];
    const righeDi = (elemento) => elemento.value.split('\n').map((x) => x.trim()).filter(Boolean);
    const elemento = evento.target;
    if (campo === 'attiva') {
      r.attiva = elemento.checked;
      voce.classList.toggle('spenta', !r.attiva);
    } else if (campo === 'nome') {
      r.nome = elemento.value;
      qui('.titolo-regola strong', voce).textContent = r.nome;
    } else if (campo === 'etichetta') {
      r.etichetta = elemento.value.toUpperCase().replace(/\s+/g, '_');
    } else if (campo === 'nota') {
      r.nota = elemento.value;
    } else if (campo === 'rilevatore') {
      r.valori = tutti('[data-campo="rilevatore"]', voce).filter((c) => c.checked).map((c) => c.value);
    } else if (campo === 'dove') {
      r.dove = tutti('[data-campo="dove"]', voce).filter((c) => c.checked).map((c) => c.value);
    } else if (campo === 'valori' && r.tipo === 'regex') {
      r.valori = elemento.value.split('\n').map((x) => x.trim()).filter(Boolean);
    } else if (['valori', 'prima', 'non_prima', 'dopo', 'esempi_si', 'esempi_no'].includes(campo)) {
      r[campo] = campo.startsWith('esempi') ? elemento.value.split('\n').filter((x) => x.trim()) : righeDi(elemento);
    } else if (campo === 'distingui_maiuscole' || campo === 'ripristina') {
      r[campo] = elemento.checked;
    } else if (campo === 'finestra') {
      r.finestra = Math.max(0, Math.min(200, parseInt(elemento.value, 10) || 0));
    } else if (campo === 'lunghezza_min' || campo === 'lunghezza_max') {
      const lunghezza = (r.lunghezza || [0, 0]).slice();
      lunghezza[campo === 'lunghezza_min' ? 0 : 1] = Math.max(0, Math.min(500, parseInt(elemento.value, 10) || 0));
      r.lunghezza = lunghezza;
    } else if (campo === 'controllo') {
      r.controllo = elemento.value;
    } else if (campo === 'azione' || campo === 'tipo') {
      // l'azione e il tipo cambiano i campi che servono: la scheda si ridisegna, il resto della regola resta
      if (evento.type !== 'change') {
        return;
      }
      if (campo === 'tipo' && r.tipo !== elemento.value) {
        r.valori = [];
      }
      r[campo] = elemento.value;
      if ((r.azione === 'oscura' || r.azione === 'ferma') && !r.etichetta) {
        r.etichetta = 'DATO';
      }
      ridisegnaRegola(indice, campo);
      return;
    }
    if (evento.type === 'change') {
      const riassunto = qui('.riassunto-regola', voce);
      if (riassunto) {
        riassunto.textContent = riassuntoRegola(r);
      }
    }
  }

  function comandoRegola(evento) {
    const pulsante = evento.target.closest('[data-comando]');
    const voce = evento.target.closest('.regola-guardrail');
    if (!pulsante || !voce || pulsante.tagName === 'SELECT') {
      return;
    }
    const anon = guardrail.anonimizzazione;
    const indice = Number(voce.dataset.indice);
    const r = anon.regole[indice];
    const comando = pulsante.dataset.comando;
    guardrailToccato = true;
    if (comando === 'apri') {
      // una scheda aperta alla volta: quella aperta prima si richiude
      const precedente = anon.regole.findIndex((x) => x.id === regolaAperta);
      regolaAperta = regolaAperta === r.id ? null : r.id;
      if (precedente !== -1 && precedente !== indice) {
        ridisegnaRegola(precedente);
      }
      ridisegnaRegola(indice);
      return;
    }
    if (comando === 'su' && indice > 0) {
      anon.regole.splice(indice - 1, 0, anon.regole.splice(indice, 1)[0]);
    } else if (comando === 'giu' && indice < anon.regole.length - 1) {
      anon.regole.splice(indice + 1, 0, anon.regole.splice(indice, 1)[0]);
    } else if (comando === 'duplica') {
      const copia = JSON.parse(JSON.stringify(r));
      copia.id = idLibero(r.id);
      copia.nome = t('cruscotto.guardrail.copia_nome', { nome: r.nome }).slice(0, 80);
      anon.regole.splice(indice + 1, 0, copia);
      regolaAperta = copia.id;
    } else if (comando === 'elimina') {
      if (!window.confirm(t('cruscotto.guardrail.elimina_conferma', { nome: r.nome }))) {
        return;
      }
      anon.regole.splice(indice, 1);
    } else {
      return;
    }
    disegnaRegole();
    const nuovo = tutti('.regola-guardrail', qui('#guardrail-regole')).find((e) => anon.regole[Number(e.dataset.indice)] && anon.regole[Number(e.dataset.indice)].id === (comando === 'duplica' ? regolaAperta : r.id));
    const bersaglio = nuovo && qui(`[data-comando="${comando === 'duplica' || comando === 'elimina' ? 'apri' : comando}"]`, nuovo);
    if (bersaglio) {
      bersaglio.focus();
    }
  }

  function aggiungiParolePronte(evento) {
    const elenco = evento.target;
    if (elenco.dataset.comando !== 'parole' || !elenco.value) {
      return;
    }
    const voce = elenco.closest('.regola-guardrail');
    const r = guardrail.anonimizzazione.regole[Number(voce.dataset.indice)];
    const g = stato().guardrail || {};
    const parole = elenco.value === 'codici' ? (g.parole_codice || []) : ((g.parole_annuncio || {})[elenco.value] || []);
    r.prima = Array.from(new Set((r.prima || []).concat(parole)));
    if (r.finestra === 40) {
      r.finestra = 0;
    }
    guardrailToccato = true;
    ridisegnaRegola(Number(voce.dataset.indice), 'prima');
  }

  function caricaProfilo() {
    const g = stato().guardrail || {};
    const nome = qui('#guardrail-profilo').value;
    if (!g.profili || !g.profili[nome] || !window.confirm(t('cruscotto.guardrail.profilo_conferma', { profilo: t(`cruscotto.guardrail.profili.${nome}`) }))) {
      return;
    }
    guardrail.anonimizzazione.regole = JSON.parse(JSON.stringify(g.profili[nome]));
    guardrail.anonimizzazione.profilo = nome;
    guardrailToccato = true;
    regolaAperta = null;
    disegnaRegole();
  }

  function nuovaRegola() {
    const r = regolaVuota();
    guardrail.anonimizzazione.regole.push(r);
    regolaAperta = r.id;
    guardrailToccato = true;
    disegnaRegole();
    const campo = qui('#guardrail-regole .regola-guardrail:last-child [data-campo="nome"]');
    if (campo) {
      campo.focus();
      campo.select();
    }
  }

  function esportaRegole() {
    const anon = guardrail.anonimizzazione;
    const contenuto = JSON.stringify({ liberanos_guardrail: 1, profilo: anon.profilo, regole: anon.regole }, null, 2);
    const collegamento = document.createElement('a');
    collegamento.href = URL.createObjectURL(new Blob([contenuto], { type: 'application/json' }));
    collegamento.download = 'liberanos-guardrail-regole.json';
    document.body.appendChild(collegamento);
    collegamento.click();
    setTimeout(() => { URL.revokeObjectURL(collegamento.href); collegamento.remove(); }, 1000);
  }

  function importaRegole(evento) {
    const file = evento.target.files && evento.target.files[0];
    evento.target.value = '';
    if (!file) {
      return;
    }
    if (file.size > 900000) {
      window.alert(t('cruscotto.guardrail.importa_errore'));
      return;
    }
    file.text().then((testo) => {
      const dati = JSON.parse(testo);
      const regole = Array.isArray(dati) ? dati : dati && dati.regole;
      if (!Array.isArray(regole) || !regole.every((r) => r && typeof r === 'object' && typeof r.nome === 'string')) {
        throw new Error('formato');
      }
      if (!window.confirm(t('cruscotto.guardrail.importa_conferma', { regole: regole.length }))) {
        return;
      }
      guardrail.anonimizzazione.regole = regole;
      guardrailToccato = true;
      regolaAperta = null;
      disegnaRegole();
    }).catch(() => window.alert(t('cruscotto.guardrail.importa_errore')));
  }

  function aggiornaStatoGuardrail() {
    // con il Guardrail o l'Anonimizzazione spenti, il resto resta visibile ma non si può toccare
    if (!guardrail) {
      return;
    }
    guardrail.attivo = qui('#guardrail-attivo').checked;
    guardrail.anonimizzazione.attiva = qui('#anonimizzazione-attiva').checked;
    qui('#guardrail-spento').hidden = guardrail.attivo;
    qui('#anonimizzazione-attiva').disabled = !guardrail.attivo;
    const spenta = !guardrail.attivo || !guardrail.anonimizzazione.attiva;
    tutti('#guardrail-regole input, #guardrail-regole select, #guardrail-regole textarea, #guardrail-regole button, .barra-regole select, .barra-regole button, #guardrail-importa, #guardrail-disattivabile, #guardrail-account input, #guardrail-fermi-sempre, #guardrail-approvazione, #guardrail-non-leggibili, #guardrail-strumenti input, #guardrail-tempo').forEach((campo) => {
      campo.disabled = spenta;
    });
    qui('#guardrail-account').hidden = guardrail.anonimizzazione.disattivabile !== 'account';
  }

  function leggiModuloGuardrail() {
    // tutto quello che è nel modulo finisce nell'oggetto di lavoro, così sopravvive a un salvataggio rifiutato
    if (!guardrail) {
      return;
    }
    const anon = guardrail.anonimizzazione;
    anon.approvazione = qui('#guardrail-approvazione').value || anon.approvazione;
    anon.non_leggibili = qui('#guardrail-non-leggibili').value || anon.non_leggibili;
    anon.disattivabile = qui('#guardrail-disattivabile').value || anon.disattivabile;
    anon.fermi_sempre = qui('#guardrail-fermi-sempre').checked;
    anon.tempo_massimo = Math.max(1, Math.min(60, parseInt(qui('#guardrail-tempo').value, 10) || 10));
    if (!qui('#guardrail-account').hidden || anon.disattivabile === 'account') {
      const caselle = tutti('#guardrail-account input[data-account]');
      if (caselle.length || anon.disattivabile === 'account') {
        anon.account_interruttore = caselle.filter((c) => c.checked).map((c) => c.dataset.account);
      }
    }
  }

  function raccogliGuardrail() {
    leggiModuloGuardrail();
    return JSON.parse(JSON.stringify(guardrail));
  }

  async function provaGuardrail() {
    const esito = qui('#guardrail-prova-esito');
    const testo = qui('#guardrail-prova-testo').value;
    if (!testo.trim()) {
      esito.hidden = true;
      return;
    }
    let risposta;
    try {
      risposta = await fetch('/api/cruscotto/guardrail/prova', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ impostazioni: raccogliGuardrail(), testo })
      });
    } catch (errore) {
      esito.hidden = false;
      esito.textContent = t('procedura.errore.rete');
      return;
    }
    if (risposta.status === 401) {
      window.location.replace('/accesso/');
      return;
    }
    const json = await risposta.json().catch(() => ({}));
    esito.hidden = false;
    esito.textContent = '';
    if (risposta.status !== 200) {
      esito.textContent = t('procedura.errore.generico', { codice: risposta.status });
      return;
    }
    if (json.errore) {
      esito.appendChild(crea('p', 'nota-anteprima', json.errore === 'tempo'
        ? t('cruscotto.guardrail.prova_tempo', { regola: json.regola || '?' }) : t('cruscotto.guardrail.prova_errore')));
      return;
    }
    // il testo con le parti decise: coperte (oscura, ferma), evidenziate (lascia passare, solo conta)
    const riquadro = crea('div', 'testo-anteprima');
    let posizione = 0;
    const riscontri = json.riscontri || [];
    riscontri.forEach((voce) => {
      riquadro.appendChild(document.createTextNode(testo.slice(posizione, voce.inizio)));
      if (voce.azione === 'oscura' || voce.azione === 'ferma') {
        const coperto = crea('span', `coperto${voce.azione === 'ferma' ? ' fermato' : ''}`, (voce.etichetta || '').replace(/_/g, ' '));
        coperto.title = voce.nome;
        riquadro.appendChild(coperto);
      } else {
        const segnato = crea('mark', voce.azione === 'lascia' ? 'lasciato' : 'contato', testo.slice(voce.inizio, voce.fine));
        segnato.title = voce.nome;
        riquadro.appendChild(segnato);
      }
      posizione = voce.fine;
    });
    riquadro.appendChild(document.createTextNode(testo.slice(posizione)));
    esito.appendChild(riquadro);
    if (riscontri.length) {
      const tabella = crea('table', 'traccia-guardrail');
      const testa = crea('tr');
      ['numero', 'regola', 'azione', 'tratto'].forEach((nome) => testa.appendChild(crea('th', '', t(`cruscotto.guardrail.traccia.${nome}`))));
      tabella.appendChild(testa);
      riscontri.forEach((voce) => {
        const riga = crea('tr');
        const pillola = crea('span', `pillola-azione azione-${voce.azione}`, t(`cruscotto.guardrail.azione_regola.${voce.azione}`));
        const cellaAzione = crea('td');
        cellaAzione.appendChild(pillola);
        riga.append(crea('td', 'numero', String(voce.numero || '')), crea('td', '', voce.nome), cellaAzione,
          crea('td', 'tratto', voce.valore || ''));
        tabella.appendChild(riga);
      });
      const scorrevole = crea('div', 'scorrevole');
      scorrevole.appendChild(tabella);
      esito.appendChild(scorrevole);
    }
    const coperti = riscontri.filter((v) => v.azione === 'oscura' || v.azione === 'ferma').length;
    const nota = !json.attivo ? 'cruscotto.guardrail.prova_spento' : json.blocca ? 'cruscotto.guardrail.prova_blocca'
      : coperti ? 'guardrail.approvazione.spiegazione' : 'cruscotto.guardrail.prova_vuota';
    esito.appendChild(crea('p', 'nota-anteprima', t(nota)));
  }

  // ------------------------------------------------------------ account

  function generaPassword() {
    const alfabeto = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
    const valori = new Uint32Array(16);
    crypto.getRandomValues(valori);
    let parola = Array.from(valori, (v) => alfabeto[v % alfabeto.length]).join('');
    // almeno una cifra e una lettera, come chiede la verifica
    parola = `${parola.slice(0, 15)}${(valori[0] % 8) + 2}`;
    return parola.replace(/(.{4})(?!$)/g, '$1-');
  }

  function disegnaAccount() {
    const tabella = qui('#tabella-account');
    tabella.textContent = '';
    const testa = crea('thead');
    const riga = crea('tr');
    ['procedura.admin.email', 'procedura.admin.nome', 'procedura.admin.utente', 'cruscotto.account.ruolo', ''].forEach((chiave) => riga.appendChild(crea('th', '', chiave ? t(chiave) : '')));
    testa.appendChild(riga);
    tabella.appendChild(testa);
    const corpo = crea('tbody');
    (stato().utenti || []).forEach((u) => {
      const tr = crea('tr');
      tr.append(crea('td', 'identificativo', u.email), crea('td', '', u.nome), crea('td', '', u.utente),
        crea('td', '', u.ruolo === 'ADMIN' ? t('cruscotto.account.admin') : t('cruscotto.account.utente')));
      const comandi = crea('td', 'comandi-account');
      const pulsante = (chiave, azione) => {
        const b = crea('button', 'pulsante secondario piccolo', t(chiave));
        b.type = 'button';
        b.addEventListener('click', azione);
        comandi.appendChild(b);
      };
      pulsante('cruscotto.account.nuova_password', () => {
        const parola = window.prompt(t('cruscotto.account.chiedi_password', { email: u.email }), generaPassword());
        if (parola) {
          avvia('account_password', { email: u.email, password: parola }, t('cruscotto.azione.account_password'));
        }
      });
      pulsante(u.ruolo === 'ADMIN' ? 'cruscotto.account.togli_admin' : 'cruscotto.account.rendi_admin', () => {
        if (window.confirm(t(u.ruolo === 'ADMIN' ? 'cruscotto.account.conferma_togli_admin' : 'cruscotto.account.conferma_admin', { email: u.email }))) {
          avvia('account_admin', { email: u.email, admin: u.ruolo !== 'ADMIN' });
        }
      });
      pulsante('cruscotto.account.elimina', () => {
        if (window.confirm(t('cruscotto.account.conferma_elimina', { email: u.email }))) {
          avvia('account_elimina', { email: u.email });
        }
      });
      tr.appendChild(comandi);
      corpo.appendChild(tr);
    });
    tabella.appendChild(corpo);
  }

  // ------------------------------------------------------------ copie, aggiornamenti, diagnosi, disinstalla

  function disegnaCopie() {
    const copie = stato().copie || [];
    const tabella = qui('#tabella-copie');
    tabella.textContent = '';
    qui('#nessuna-copia').hidden = copie.length > 0;
    if (copie.length) {
      const testa = crea('thead');
      const riga = crea('tr');
      ['cruscotto.copie.quando', 'cruscotto.copie.dimensione', 'cruscotto.copie.tipo', ''].forEach((c) => riga.appendChild(crea('th', '', c ? t(c) : '')));
      testa.appendChild(riga);
      tabella.appendChild(testa);
    }
    const corpo = crea('tbody');
    copie.forEach((c) => {
      const tr = crea('tr');
      tr.append(crea('td', '', new Date(c.quando * 1000).toLocaleString()), crea('td', 'numero', dimensione(c.byte)),
        crea('td', '', t(c.nome.endsWith('-auto.tar.gz') ? 'cruscotto.copie.automatica' : 'cruscotto.copie.manuale')));
      const comandi = crea('td', 'comandi-account');
      const scarica = crea('a', 'pulsante secondario piccolo collegamento-pulsante', t('cruscotto.copie.scarica'));
      scarica.href = `/api/cruscotto/copia/${encodeURIComponent(c.nome)}`;
      const elimina = crea('button', 'pulsante secondario piccolo', t('cruscotto.account.elimina'));
      elimina.type = 'button';
      elimina.addEventListener('click', () => {
        if (window.confirm(t('cruscotto.copie.conferma_elimina'))) {
          avvia('copia_elimina', { nome: c.nome });
        }
      });
      comandi.append(scarica, elimina);
      tr.appendChild(comandi);
      corpo.appendChild(tr);
    });
    tabella.appendChild(corpo);
    const ultima = copie.length ? copie[0].nome : 'liberanos-copia-AAAAMMGG-HHMMSS.tar.gz';
    qui('#comando-ripristino').textContent = `bash /opt/liberanos/attuale/avvio/ripristina.sh /var/lib/liberanos/salvataggi/${ultima}`;
  }

  function disegnaAggiornamenti() {
    const s = stato();
    const a = s.aggiornamento || {};
    const dl = qui('#aggiornamenti-dati');
    dl.textContent = '';
    const voci = [['cruscotto.aggiornamenti.installata', s.versione || '—']];
    if (a.controllato && a.configurato !== false) {
      voci.push(['cruscotto.aggiornamenti.disponibile', a.disponibile || t('cruscotto.aggiornamenti.nessuna')]);
      voci.push(['cruscotto.aggiornamenti.controllato', new Date(a.controllato * 1000).toLocaleString()]);
    }
    voci.forEach(([c, v]) => dl.append(crea('dt', '', t(c)), crea('dd', '', v)));
    qui('#aggiornamenti-spiegazione').textContent = t(a.configurato === false ? 'cruscotto.aggiornamenti.non_configurato' : 'cruscotto.aggiornamenti.spiegazione');
    qui('#controlla-aggiornamenti').hidden = a.configurato === false;
    const piuNuova = Boolean(a.configurato !== false && a.disponibile && s.versione && confronta(a.disponibile, s.versione) > 0);
    qui('#applica-aggiornamento').hidden = !piuNuova;
    if (piuNuova) {
      qui('#applica-aggiornamento').textContent = t('cruscotto.aggiornamenti.applica_versione', { versione: a.disponibile });
    }
  }

  function confronta(a, b) {
    const x = a.split('.').map(Number);
    const y = b.split('.').map(Number);
    for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
      if ((x[i] || 0) !== (y[i] || 0)) {
        return (x[i] || 0) - (y[i] || 0);
      }
    }
    return 0;
  }

  function disegnaDisinstalla() {
    qui('#etichetta-parola').textContent = t('cruscotto.disinstalla.scrivi', { parola: t('cruscotto.disinstalla.parola') });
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
    // i dati che l'utente sta modificando restano suoi finché non applica: si rileggono dal server solo dopo
    const s = stato();
    const firma = `${s.aggiornato || 0}|${LiberanosLingue.attiva()}`;
    if (firma !== firmaVista) {
      firmaVista = firma;
      scelti = (s.modelli || []).map((m) => Object.assign({}, m));
      matrice = JSON.parse(JSON.stringify(s.matrice || {}));
      predefiniti = Object.assign({}, s.predefiniti || {});
      tutti('[data-toccato]').forEach((e) => { delete e.dataset.toccato; });
      if (!guardrailToccato || !guardrail) {
        guardrail = (s.guardrail && s.guardrail.impostazioni) ? JSON.parse(JSON.stringify(s.guardrail.impostazioni)) : null;
      }
      logoNuovo = null;
      logoTogli = false;
    }
    LiberanosLingue.applicaAllaPagina();
    document.title = `${t('cruscotto.titolo')} · ${t('comune.liberanos')}`;
    disegnaPiede();
    disegnaSezioni();
    disegnaPanoramica();
    disegnaAspetto();
    disegnaScelti();
    disegnaCatalogo();
    disegnaChiavi();
    disegnaPotenziamenti();
    disegnaMatrice();
    disegnaGuardrail();
    disegnaAccount();
    disegnaCopie();
    disegnaAggiornamenti();
    disegnaDisinstalla();
    mostraLavoro();
    qui('#scarica-diagnosi').hidden = !s.diagnosi;
  }

  function collegaEventi() {
    qui('#aggiorna-stato').addEventListener('click', () => avvia('stato', {}, t('cruscotto.azione.stato')));
    ['#nome', '#saluto', '#stile'].forEach((s) => qui(s).addEventListener('input', (e) => {
      e.target.dataset.toccato = '1';
      if (s === '#stile') {
        qui('#stile-conteggio').textContent = t('cruscotto.stile.caratteri', { usati: e.target.value.length, massimo: 1500 });
      }
    }));
    qui('#file-logo').addEventListener('change', sceltaLogo);
    qui('#togli-logo').addEventListener('click', () => {
      logoNuovo = null;
      logoTogli = true;
      disegnaAspetto();
    });
    qui('#modulo-aspetto').addEventListener('submit', (e) => {
      e.preventDefault();
      const corpo = { nome: qui('#nome').value.trim(), saluto: qui('#saluto').value.trim() };
      if (logoNuovo) {
        corpo.logo = logoNuovo;
      } else if (logoTogli) {
        corpo.logo_rimuovi = true;
      }
      avvia('aspetto', corpo, null, qui('#modulo-aspetto'));
    });
    qui('#modulo-stile').addEventListener('submit', (e) => {
      e.preventDefault();
      avvia('stile', { stile: qui('#stile').value.trim() }, null, qui('#modulo-stile'));
    });
    qui('#cerca-modello').addEventListener('input', disegnaCatalogo);
    qui('#applica-modelli').addEventListener('click', () => {
      avvia('modelli', { modelli: scelti.map((m) => ({ id: m.id, etichetta: m.etichetta.trim(), predefinito: Boolean(m.predefinito),
        ingresso_manuale: m.ingresso_manuale ?? '', uscita_manuale: m.uscita_manuale ?? '' })) }, null, pannello('modelli'));
    });
    qui('#modulo-chiavi').addEventListener('submit', (e) => {
      e.preventDefault();
      avvia('chiavi', { openrouter: qui('#chiave-openrouter').value.trim(), tavily: qui('#chiave-tavily').value.trim(),
        tavily_rimuovi: qui('#togli-tavily').checked }, null, qui('#modulo-chiavi')).then((ok) => {
        if (ok) {
          qui('#chiave-openrouter').value = '';
          qui('#chiave-tavily').value = '';
        }
      });
    });
    qui('#applica-potenziamenti').addEventListener('click', () => {
      avvia('potenziamenti', raccogliPotenziamenti(), null, pannello('potenziamenti')).then((ok) => {
        if (ok) {
          tutti('input[type=password]', qui('#schede-potenziamenti')).forEach((c) => { c.value = ''; });
        }
      });
    });
    qui('#schede-potenziamenti').addEventListener('change', aggiornaCampiPotenziamenti);
    ['#guardrail-attivo', '#anonimizzazione-attiva'].forEach((s) => qui(s).addEventListener('change', aggiornaStatoGuardrail));
    qui('#guardrail-prova').addEventListener('click', provaGuardrail);
    ['input', 'change'].forEach((tipo) => qui('#guardrail-regole').addEventListener(tipo, aggiornaCampoRegola));
    qui('#guardrail-regole').addEventListener('click', comandoRegola);
    qui('#guardrail-regole').addEventListener('change', aggiungiParolePronte);
    qui('#guardrail-carica-profilo').addEventListener('click', caricaProfilo);
    qui('#guardrail-nuova-regola').addEventListener('click', nuovaRegola);
    qui('#guardrail-esporta').addEventListener('click', esportaRegole);
    qui('#guardrail-importa').addEventListener('change', importaRegole);
    qui('#guardrail-disattivabile').addEventListener('change', () => {
      leggiModuloGuardrail();
      disegnaAccountInterruttore();
      aggiornaStatoGuardrail();
    });
    ['input', 'change'].forEach((tipo) => qui('#modulo-guardrail').addEventListener(tipo, (e) => {
      if (e.target.id !== 'guardrail-prova-testo' && e.target.id !== 'guardrail-importa') {
        guardrailToccato = true;
        leggiModuloGuardrail();
      }
    }));
    qui('#applica-guardrail').addEventListener('click', () => {
      avvia('guardrail', { impostazioni: raccogliGuardrail() }, null, pannello('guardrail'));
    });
    qui('#genera-password').addEventListener('click', () => { qui('#nuovo-password').value = generaPassword(); });
    qui('#modulo-account').addEventListener('submit', (e) => {
      e.preventDefault();
      avvia('account_nuovo', { email: qui('#nuovo-email').value.trim(), nome: qui('#nuovo-nome').value.trim(),
        utente: qui('#nuovo-utente').value.trim(), password: qui('#nuovo-password').value }, null, qui('#modulo-account')).then((ok) => {
        if (ok) {
          ['#nuovo-email', '#nuovo-nome', '#nuovo-utente'].forEach((s) => { qui(s).value = ''; });
        }
      });
    });
    qui('#nuova-copia').addEventListener('click', () => avvia('copia', {}, t('cruscotto.azione.copia')));
    qui('#controlla-aggiornamenti').addEventListener('click', () => avvia('aggiorna_controlla', {}, t('cruscotto.azione.aggiorna_controlla')));
    qui('#applica-aggiornamento').addEventListener('click', () => {
      if (window.confirm(t('cruscotto.aggiornamenti.conferma'))) {
        avvia('aggiorna', {}, t('cruscotto.azione.aggiorna'));
      }
    });
    qui('#nuova-diagnosi').addEventListener('click', () => avvia('diagnosi', {}, t('cruscotto.azione.diagnosi')));
    qui('#modulo-disinstalla').addEventListener('submit', (e) => {
      e.preventDefault();
      if (window.confirm(t('cruscotto.disinstalla.conferma'))) {
        avvia('disinstalla', { parola: qui('#parola-disinstalla').value }, null, qui('#modulo-disinstalla'));
      }
    });
    qui('#lavoro-chiudi').addEventListener('click', () => {
      lavoro = null;
      mostraLavoro();
    });
    qui('#esci').addEventListener('click', async () => {
      try {
        await fetch('/api/esci', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      } finally {
        window.location.replace('/accesso/');
      }
    });
  }

  async function avvio() {
    await LiberanosLingue.prepara('/lingue');
    LiberanosSelettoreLingua.monta(qui('#lingua'), async (codice) => {
      await LiberanosLingue.prepara('/lingue', codice);
      firmaVista = '';
      qui('#schede-potenziamenti').dataset.disegnato = '';
      qui('#modulo-guardrail').dataset.disegnato = '';
      disegnaTutto();
    });
    disegnaPiede();
    try {
      await ricarica();
    } catch (errore) {
      if (errore.message === 'accesso') {
        return;
      }
      qui('#caricamento').hidden = true;
      qui('#errore-generale').hidden = false;
      qui('#errore-generale').textContent = t('procedura.errore.rete');
      return;
    }
    qui('#caricamento').hidden = true;
    qui('#impaginato').hidden = false;
    collegaEventi();
    const iniziale = (window.location.hash || '').replace('#', '');
    disegnaTutto();
    apri(SEZIONI.includes(iniziale) ? iniziale : 'panoramica');
    // se una richiesta è ancora in corso (pagina ricaricata) la si riprende
    const aperta = ((dati && dati.azioni) || []).find((a) => ['in_coda', 'in_corso'].includes(a.stato));
    if (aperta) {
      lavoro = { id: aperta.id, azione: aperta.azione, titolo: null, dati: null, mancate: 0 };
      seguiLavoro();
    }
    if (!stato().aggiornato) {
      avvia('stato', {}, t('cruscotto.azione.stato'));
    }
  }

  document.addEventListener('DOMContentLoaded', avvio);
})();
