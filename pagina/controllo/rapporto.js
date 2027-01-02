/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const SEGNI = { ok: '✓', adatta: '!', blocco: '✕' };
  const ESITI = ['completa', 'leggera', 'blocco', 'errore'];
  const STATI = ['ok', 'adatta', 'blocco'];
  const OGNI_MS = 1500;
  const LENTO_MS = 30000;
  const SCOLLEGATO_DOPO = 4;

  let rapporto = null;
  let avanzamento = null;
  let firmaPassoPrecedente = '';
  let ultimoCambio = Date.now();
  let fallimentiDiFila = 0;
  let orologio = null;
  let procedura = null;
  let orologioProcedura = null;

  const t = (chiave, parametri) => LiberanosLingue.traduci(chiave, parametri);
  const qui = (selettore) => document.querySelector(selettore);

  function vociCorrenti() {
    const voci = rapporto ? rapporto.voci : (avanzamento ? avanzamento.voci : []);
    return (Array.isArray(voci) ? voci : []).filter((v) => v && STATI.includes(v.stato) && typeof v.chiave === 'string');
  }

  function nomePasso(chiave, dettaglio) {
    const nome = t(chiave || '');
    return dettaglio ? `${nome}, ${dettaglio}` : nome;
  }

  function disegnaPiede() {
    // il nome è un link al sito dell'autore: costruito a mano, niente innerHTML con testi tradotti
    const piede = qui('#piede');
    piede.textContent = '';
    const [prima, dopo] = t('comune.piede').split('{autore}');
    piede.appendChild(document.createTextNode(prima || ''));
    const collegamento = document.createElement('a');
    collegamento.href = SITO_AUTORE;
    collegamento.rel = 'noopener';
    collegamento.target = '_blank';
    collegamento.textContent = 'Lomazzi Federico';
    piede.appendChild(collegamento);
    piede.appendChild(document.createTextNode(dopo || ''));
  }

  function disegnaConteggi() {
    const contenitore = qui('#conteggi');
    contenitore.textContent = '';
    const voci = vociCorrenti();
    if (!voci.length) {
      return;
    }
    STATI.forEach((stato) => {
      const numero = voci.filter((voce) => voce.stato === stato).length;
      const etichetta = document.createElement('span');
      etichetta.className = numero ? stato : 'zero';
      etichetta.textContent = t(`rapporto.conteggio.${stato}`, { numero });
      contenitore.appendChild(etichetta);
    });
  }

  function disegnaVoci() {
    // durante il controllo le voci arrivano in ordine; a fine controllo prima i rossi, poi i gialli
    const elenco = qui('#voci');
    elenco.textContent = '';
    const ordine = { blocco: 0, adatta: 1, ok: 2 };
    let voci = vociCorrenti();
    if (rapporto) {
      voci = voci.slice().sort((a, b) => ordine[a.stato] - ordine[b.stato]);
    }
    elenco.hidden = !voci.length;
    voci.forEach((voce) => {
      const riga = document.createElement('li');
      riga.className = voce.stato;
      const segno = document.createElement('span');
      segno.className = 'segno';
      segno.textContent = SEGNI[voce.stato];
      segno.setAttribute('aria-label', t(`rapporto.stato.${voce.stato}`));
      segno.setAttribute('role', 'img');
      const testo = document.createElement('span');
      testo.className = 'testo';
      testo.textContent = t(voce.chiave, voce.parametri);
      riga.append(segno, testo);
      elenco.appendChild(riga);
    });
  }

  function disegnaAvanzamento() {
    // barra visibile mentre si lavora, ferma e rossa se il controllo si è interrotto, nascosta a lavoro finito
    const blocco = qui('#avanzamento');
    const errore = rapporto && rapporto.esito === 'errore' ? rapporto.errore || {} : null;
    const dati = errore ? { passo: errore.passo, totale: errore.totale, chiave: errore.chiave_passo, dettaglio: errore.dettaglio_passo } : avanzamento;
    if ((rapporto && !errore) || !dati || !dati.passo) {
      blocco.hidden = true;
      return;
    }
    blocco.hidden = false;
    blocco.classList.toggle('interrotto', Boolean(errore));
    const totale = Math.max(1, Number(dati.totale) || 1);
    const fatti = Math.max(0, Number(dati.passo) - 1);
    const barra = qui('#barra');
    barra.setAttribute('aria-valuemax', String(totale));
    barra.setAttribute('aria-valuenow', String(fatti));
    barra.setAttribute('aria-label', t('rapporto.titolo'));
    qui('#riempimento').style.width = `${Math.round((fatti / totale) * 100)}%`;
    const parametri = { passo: dati.passo, totale, nome: t(dati.chiave || ''), dettaglio: dati.dettaglio || '' };
    qui('#passo-attuale').textContent = t(dati.dettaglio ? 'rapporto.passo_dettaglio' : 'rapporto.passo', parametri);
    const lento = qui('#lento');
    const fermoDaTroppo = !rapporto && Date.now() - ultimoCambio > LENTO_MS;
    lento.hidden = !fermoDaTroppo;
    lento.textContent = fermoDaTroppo ? t('rapporto.lento') : '';
  }

  function disegnaEsito() {
    const avviso = qui('#esito');
    const pulsante = qui('#copia');
    avviso.textContent = '';
    if (!rapporto) {
      avviso.hidden = Boolean(avanzamento);
      avviso.className = 'avviso attesa';
      avviso.textContent = t('rapporto.attesa');
      pulsante.disabled = true;
      return;
    }
    avviso.hidden = false;
    avviso.className = `avviso ${rapporto.esito}`;
    pulsante.disabled = false;
    if (rapporto.esito !== 'errore') {
      avviso.textContent = t(`rapporto.esito.${rapporto.esito}`);
      if (rapporto.esito === 'blocco' && rapporto.modalita === 'in_uso') {
        // server non vuoto: sotto l'esito, l'avvertenza completa
        avviso.textContent += ' ' + t('comune.solo_server_vuoti');
      }
      return;
    }
    righeErrore().forEach((riga, indice) => {
      const paragrafo = document.createElement(indice === 0 ? 'strong' : 'span');
      paragrafo.className = indice === 0 ? 'titolo-errore' : 'riga-errore';
      paragrafo.textContent = riga;
      avviso.appendChild(paragrafo);
    });
  }

  function righeErrore() {
    const errore = rapporto.errore || {};
    const parametri = {
      passo: errore.passo || '?',
      totale: errore.totale || '?',
      nome: nomePasso(errore.chiave_passo, errore.dettaglio_passo),
      secondi: errore.secondi || '?'
    };
    const tipo = ['fermo', 'uscita', 'tempo', 'non_valido'].includes(errore.tipo) ? errore.tipo : 'uscita';
    const righe = [t('rapporto.esito.errore'), t(`rapporto.errore.${tipo}`, parametri)];
    if (errore.dettaglio) {
      righe.push(t('rapporto.errore.dettaglio', { dettaglio: errore.dettaglio }));
    }
    righe.push(t('rapporto.errore.aiuto'));
    return righe;
  }

  function disegnaProcedura() {
    // 25/12/2026 - certificato in arrivo, poi il collegamento alla procedura sicura (https)
    const riquadro = qui('#procedura');
    if (!procedura || !procedura.fase) {
      riquadro.hidden = true;
      return;
    }
    riquadro.hidden = false;
    riquadro.textContent = '';
    riquadro.className = `avviso procedura ${procedura.fase}`;
    const testo = document.createElement('span');
    testo.textContent = t(`procedura.fase.${procedura.fase}`, { dettaglio: procedura.dettaglio || '' });
    riquadro.appendChild(testo);
    if (procedura.fase === 'pronta' && /^https:\/\/[^\s"<>]+$/.test(procedura.indirizzo || '')) {
      const collegamento = document.createElement('a');
      collegamento.className = 'pulsante';
      collegamento.href = procedura.indirizzo;
      collegamento.textContent = t('procedura.apri');
      riquadro.appendChild(collegamento);
    }
  }

  async function seguiProcedura() {
    // finché il servizio risponde in chiaro si legge lo stato; dopo il passaggio a https resta l'ultimo letto
    try {
      const dati = await leggi('/stato/procedura.json');
      if (dati && dati.fase) {
        procedura = dati;
        disegnaProcedura();
        if (['pronta', 'errore_certificato', 'limite_certificato'].includes(dati.fase)) {
          clearInterval(orologioProcedura);
        }
      }
    } catch (errore) {
      /* il servizio sta ripartendo in https */
    }
  }

  function disegnaScollegato() {
    const avviso = qui('#scollegato');
    const scollegato = !rapporto && fallimentiDiFila >= SCOLLEGATO_DOPO;
    avviso.hidden = !scollegato;
    avviso.textContent = scollegato ? t('rapporto.scollegato') : '';
    qui('#avanzamento').classList.toggle('senza-risposta', scollegato);
  }

  function disegnaTutto() {
    LiberanosLingue.applicaAllaPagina();
    document.title = `${t('rapporto.titolo')} · ${t('comune.liberanos')}`;
    disegnaPiede();
    disegnaAvanzamento();
    disegnaConteggi();
    disegnaVoci();
    disegnaEsito();
    disegnaScollegato();
    disegnaProcedura();
  }

  function testoRapporto() {
    // testo semplice, sempre con le chiavi tecniche accanto: chi aiuta capisce anche se non legge la lingua
    const quando = new Date((rapporto.quando || Date.now() / 1000) * 1000);
    const righe = [
      `Liberanos - ${t('rapporto.titolo')}`,
      `${quando.toLocaleDateString('it-IT')} ${quando.toLocaleTimeString('it-IT')}`,
      `esito: ${rapporto.esito} | codice: ${rapporto.codice ? 'si' : 'no'} | memoria: ${rapporto.memoria_mb} MB`,
      ''
    ];
    vociCorrenti().forEach((voce) => {
      righe.push(`[${voce.stato.toUpperCase()}] ${t(voce.chiave, voce.parametri)}  (${voce.chiave})`);
    });
    if (rapporto.esito === 'errore') {
      const errore = rapporto.errore || {};
      righe.push('', ...righeErrore().slice(0, -1));
      righe.push(`[tecnico] tipo=${errore.tipo} passo=${errore.passo}/${errore.totale} chiave=${errore.chiave_passo} uscita=${errore.codice_uscita}`);
    }
    return righe.join('\n');
  }

  async function copia() {
    if (!rapporto) {
      return;
    }
    const testo = testoRapporto();
    let riuscito = false;
    try {
      await navigator.clipboard.writeText(testo);
      riuscito = true;
    } catch (errore) {
      // pagina in http: clipboard API spesso negata, si torna al vecchio metodo
      const appoggio = document.createElement('textarea');
      appoggio.value = testo;
      appoggio.setAttribute('readonly', '');
      appoggio.className = 'fuori-schermo';
      document.body.appendChild(appoggio);
      appoggio.select();
      try {
        riuscito = document.execCommand('copy');
      } catch (ancora) {
        riuscito = false;
      }
      appoggio.remove();
    }
    const conferma = qui('#conferma');
    conferma.textContent = riuscito ? t('comune.copiato') : testo;
    conferma.hidden = false;
  }

  async function leggi(nome) {
    // null = file non ancora pronto (404), lancia solo se il server non risponde proprio
    const risposta = await fetch(`${nome}?${Date.now()}`, { cache: 'no-store' });
    if (!risposta.ok) {
      return null;
    }
    try {
      return await risposta.json();
    } catch (errore) {
      return null;
    }
  }

  async function aggiorna() {
    try {
      const finale = await leggi('/stato/controllo.json');
      fallimentiDiFila = 0;
      if (finale && ESITI.includes(finale.esito) && Array.isArray(finale.voci)) {
        rapporto = finale;
        clearInterval(orologio);
        disegnaTutto();
        if (rapporto.esito !== 'errore' && rapporto.esito !== 'blocco') {
          seguiProcedura();
          orologioProcedura = setInterval(seguiProcedura, OGNI_MS);
        }
        if (rapporto.esito === 'errore') {
          // sul telefono il riquadro rosso sta in fondo: lo si porta sotto gli occhi
          qui('#esito').scrollIntoView({ block: 'center', behavior: 'smooth' });
        }
        return;
      } else {
        const stato = await leggi('/stato/avanzamento.json');
        if (stato && stato.passo) {
          const firma = `${stato.passo}|${stato.dettaglio}|${(stato.voci || []).length}`;
          if (firma !== firmaPassoPrecedente) {
            firmaPassoPrecedente = firma;
            ultimoCambio = Date.now();
          }
          avanzamento = stato;
        }
      }
    } catch (errore) {
      fallimentiDiFila += 1;
    }
    disegnaTutto();
  }

  async function avvia() {
    await LiberanosLingue.prepara('/lingue');
    LiberanosSelettoreLingua.monta(qui('#lingua'), async (codice) => {
      await LiberanosLingue.prepara('/lingue', codice);
      disegnaTutto();
    });
    qui('#copia').addEventListener('click', copia);
    disegnaTutto();
    await aggiorna();
    if (!rapporto) {
      orologio = setInterval(aggiorna, OGNI_MS);
    }
  }

  document.addEventListener('DOMContentLoaded', avvia);
})();
