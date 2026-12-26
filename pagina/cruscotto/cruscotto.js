/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const SEZIONI = ['panoramica', 'aspetto', 'modelli', 'chiavi', 'potenziamenti', 'account', 'copie', 'aggiornamenti', 'diagnosi', 'disinstalla'];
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
