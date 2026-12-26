/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const PASSI = ['controllo', 'aspetto', 'chiave', 'modelli', 'amministratore', 'dominio', 'installazione'];
  let lettoTutto = false;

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
    // il controllo è già superato quando si arriva qui; gli altri sono il percorso che attende
    const elenco = qui('#passi');
    elenco.textContent = '';
    PASSI.forEach((passo, indice) => {
      const voce = document.createElement('li');
      voce.className = indice === 0 ? 'fatto' : '';
      const nome = document.createElement('strong');
      nome.textContent = t(`procedura.passo.${passo}`);
      const spiegazione = document.createElement('span');
      spiegazione.className = 'descrizione-passo';
      spiegazione.textContent = t(`benvenuto.passo.${passo}`);
      const testi = document.createElement('span');
      testi.className = 'testi-passo';
      testi.append(nome, spiegazione);
      voce.appendChild(testi);
      elenco.appendChild(voce);
    });
  }

  function aggiornaProsegui() {
    qui('#prosegui').disabled = !lettoTutto;
    qui('#nota-lettura').hidden = lettoTutto;
  }

  function disegnaTutto() {
    LiberanosLingue.applicaAllaPagina();
    document.title = `${t('benvenuto.titolo')} · ${t('comune.liberanos')}`;
    disegnaPiede();
    disegnaPassi();
    aggiornaProsegui();
  }

  function sorvegliaLettura() {
    // Prosegui si accende solo quando la fine del testo è stata vista: nel riquadro o nella pagina, come capita
    const fine = qui('#fine-testo');
    const osservatore = new IntersectionObserver((voci) => {
      if (voci.some((voce) => voce.isIntersecting)) {
        lettoTutto = true;
        aggiornaProsegui();
        osservatore.disconnect();
      }
    }, { root: null, threshold: 1 });
    osservatore.observe(fine);
  }

  function prosegui() {
    // il codice passato dalla cartella web (#codice=...) segue l'utente fino alla pagina di accesso
    const codice = /(?:^#|&)codice=[A-Za-z0-9-]{10,40}/.test(window.location.hash) ? window.location.hash : '';
    try {
      window.localStorage.setItem('liberanos.benvenuto', 'letto');
    } catch (errore) {
      /* nessun problema: alla prossima visita si rilegge il benvenuto */
    }
    window.location.href = `/accesso/${codice}`;
  }

  function mostraUscita(uscito) {
    qui('#scheda-benvenuto').hidden = uscito;
    qui('#scheda-uscita').hidden = !uscito;
    window.scrollTo(0, 0);
  }

  async function giaDentro() {
    // chi ha già letto ed è già entrato non deve ripassare dal benvenuto
    try {
      const risposta = await fetch('/api/sessione', { credentials: 'same-origin', cache: 'no-store' });
      return Boolean((await risposta.json()).accesso);
    } catch (errore) {
      return false;
    }
  }

  async function avvia() {
    if (await giaDentro()) {
      window.location.replace('/accesso/');
      return;
    }
    await LiberanosLingue.prepara('/lingue');
    LiberanosSelettoreLingua.monta(qui('#lingua'), async (codice) => {
      await LiberanosLingue.prepara('/lingue', codice);
      disegnaTutto();
    });
    qui('#prosegui').addEventListener('click', prosegui);
    qui('#esci').addEventListener('click', () => mostraUscita(true));
    qui('#torna').addEventListener('click', () => mostraUscita(false));
    disegnaTutto();
    sorvegliaLettura();
  }

  document.addEventListener('DOMContentLoaded', avvia);
})();
