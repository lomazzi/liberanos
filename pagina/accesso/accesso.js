/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const PASSI = ['lingua', 'controllo', 'aspetto', 'chiave', 'modelli', 'amministratore', 'dominio', 'installazione'];
  let dentro = false;
  let conProcedura = false;

  const t = (chiave, parametri) => LiberanosLingue.traduci(chiave, parametri);
  const qui = (selettore) => document.querySelector(selettore);

  function disegnaPiede() {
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

  function disegnaPassi() {
    // i primi due passi sono già fatti (lingua e controllo); il resto arriva con la procedura guidata
    const elenco = qui('#passi');
    elenco.textContent = '';
    PASSI.forEach((passo, indice) => {
      const voce = document.createElement('li');
      voce.className = indice < 2 ? 'fatto' : '';
      const nome = document.createElement('span');
      nome.textContent = t(`procedura.passo.${passo}`);
      voce.appendChild(nome);
      if (indice >= 2) {
        const nota = document.createElement('span');
        nota.className = 'nota';
        nota.textContent = t('procedura.in_preparazione');
        voce.appendChild(nota);
      }
      elenco.appendChild(voce);
    });
  }

  function disegnaTutto() {
    LiberanosLingue.applicaAllaPagina();
    document.title = `${t('accesso.titolo')} · ${t('comune.liberanos')}`;
    disegnaPiede();
    qui('#scheda-accesso').hidden = dentro;
    qui('#scheda-procedura').hidden = !dentro;
    qui('#esci').hidden = !dentro;
    disegnaPassi();
  }

  function mostraErrore(chiave) {
    const riquadro = qui('#errore-accesso');
    riquadro.hidden = !chiave;
    riquadro.textContent = chiave ? t(chiave) : '';
  }

  async function chiedi(percorso, dati) {
    const risposta = await fetch(percorso, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(dati || {}),
      credentials: 'same-origin'
    });
    let corpo = {};
    try {
      corpo = await risposta.json();
    } catch (errore) {
      corpo = {};
    }
    return { stato: risposta.status, corpo };
  }

  async function entra(codice) {
    // 401 codice sbagliato, 429 troppi tentativi: si dice quale dei due, mai altro
    const pulsante = qui('#entra');
    pulsante.disabled = true;
    mostraErrore('');
    try {
      const { stato } = await chiedi('/api/accesso', { codice });
      if (stato === 200) {
        dentro = true;
        qui('#codice').value = '';
        if (conProcedura) {
          window.location.replace('/procedura/');
          return;
        }
        disegnaTutto();
        return;
      }
      mostraErrore(stato === 429 ? 'accesso.errore.troppi' : (stato === 401 ? 'accesso.errore.codice' : 'accesso.errore.generico'));
    } catch (errore) {
      mostraErrore('accesso.errore.rete');
    } finally {
      pulsante.disabled = false;
    }
  }

  function codiceDalCollegamento() {
    // la cartella web passa il codice dopo il #: non arriva mai al server nei registri, e qui lo si toglie subito
    const corrispondenza = /(?:^#|&)codice=([A-Za-z0-9-]{10,40})/.exec(window.location.hash);
    if (corrispondenza) {
      history.replaceState(null, '', window.location.pathname);
      return corrispondenza[1];
    }
    return '';
  }

  async function avvia() {
    await LiberanosLingue.prepara('/lingue');
    LiberanosSelettoreLingua.monta(qui('#lingua'), async (codice) => {
      await LiberanosLingue.prepara('/lingue', codice);
      disegnaTutto();
    });
    try {
      const risposta = await fetch('/api/sessione', { credentials: 'same-origin', cache: 'no-store' });
      const sessione = await risposta.json();
      dentro = Boolean(sessione.accesso);
      conProcedura = Boolean(sessione.procedura);
    } catch (errore) {
      dentro = false;
    }
    if (dentro && conProcedura) {
      window.location.replace('/procedura/');
      return;
    }
    disegnaTutto();
    qui('#modulo-accesso').addEventListener('submit', (evento) => {
      evento.preventDefault();
      const codice = qui('#codice').value.trim();
      if (codice) {
        entra(codice);
      }
    });
    qui('#esci').addEventListener('click', async () => {
      await chiedi('/api/esci');
      dentro = false;
      disegnaTutto();
    });
    const dalCollegamento = codiceDalCollegamento();
    if (dalCollegamento && !dentro) {
      entra(dalCollegamento);
    } else if (!dentro) {
      qui('#codice').focus();
    }
  }

  document.addEventListener('DOMContentLoaded', avvia);
})();
