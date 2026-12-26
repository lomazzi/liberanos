/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const SITO_AUTORE = 'https://lomazzifederico.it';
  const ALFABETO = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let codice = '';

  const t = (chiave, parametri) => LiberanosLingue.traduci(chiave, parametri);
  const qui = (selettore) => document.querySelector(selettore);

  function nuovoCodice() {
    // 12 caratteri da 32 simboli senza ambiguità (niente 0/O, 1/I): 60 bit, generati qui nel browser
    const casuali = new Uint32Array(12);
    crypto.getRandomValues(casuali);
    const caratteri = Array.from(casuali, (n) => ALFABETO[n % ALFABETO.length]).join('');
    return `${caratteri.slice(0, 4)}-${caratteri.slice(4, 8)}-${caratteri.slice(8, 12)}`;
  }

  function configurata() {
    const r = typeof LIBERANOS_RILASCIO === 'object' ? LIBERANOS_RILASCIO : {};
    return /^https:\/\/github\.com\/[^\s'"]+\/scarica\.sh$/.test(r.indirizzo || '') && /^[a-f0-9]{64}$/.test(r.impronta || '');
  }

  function righe() {
    // la riga verifica l'impronta di scarica.sh prima di eseguirlo; scarica.sh verifica la firma del pacchetto
    const r = configurata() ? LIBERANOS_RILASCIO : { indirizzo: 'https://github.com/UTENTE/liberanos/releases/download/vX/scarica.sh', impronta: '0'.repeat(64) };
    const lingua = LiberanosLingue.attiva();
    // tutto in una sottoshell: se le righe finiscono per errore in una console, il codice non resta esportato nella shell
    const dati = [
      '#!/bin/bash',
      '(',
      `export LIBERANOS_CODICE='${codice}' LIBERANOS_LINGUA='${lingua}'`,
      'command -v curl >/dev/null || { apt-get -o DPkg::Lock::Timeout=600 update -qq && apt-get -o DPkg::Lock::Timeout=600 install -y -qq curl ca-certificates; }',
      `curl -fsSL -o /run/liberanos-scarica.sh '${r.indirizzo}' && echo '${r.impronta}  /run/liberanos-scarica.sh' | sha256sum -c --quiet && bash /run/liberanos-scarica.sh`,
      ')'
    ].join('\n');
    const console = `command -v curl >/dev/null || { apt-get -o DPkg::Lock::Timeout=600 update -qq && apt-get -o DPkg::Lock::Timeout=600 install -y -qq curl ca-certificates; }; curl -fsSL -o /tmp/liberanos-scarica.sh '${r.indirizzo}' && echo '${r.impronta}  /tmp/liberanos-scarica.sh' | sha256sum -c --quiet && LIBERANOS_LINGUA='${lingua}' bash /tmp/liberanos-scarica.sh`;
    return { dati, console };
  }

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

  function disegnaTutto() {
    LiberanosLingue.applicaAllaPagina();
    document.title = `${t('riga.titolo')} · ${t('comune.liberanos')}`;
    disegnaPiede();
    qui('#non-configurata').hidden = configurata();
    qui('#codice').textContent = codice;
    const { dati, console } = righe();
    qui('#riga-dati').value = dati;
    qui('#riga-console').value = console;
  }

  async function copia(identificativo) {
    const campo = qui(`#${identificativo}`);
    let riuscito = false;
    try {
      await navigator.clipboard.writeText(campo.value);
      riuscito = true;
    } catch (errore) {
      campo.select();
      try {
        riuscito = document.execCommand('copy');
      } catch (ancora) {
        riuscito = false;
      }
    }
    const avviso = qui('#copiato');
    avviso.hidden = false;
    avviso.textContent = riuscito ? t('riga.copiata') : t('riga.copia_a_mano');
  }

  async function avvia() {
    await LiberanosLingue.prepara('../../lingue');
    LiberanosSelettoreLingua.monta(qui('#lingua'), async (scelta) => {
      await LiberanosLingue.prepara('../../lingue', scelta);
      disegnaTutto();
    });
    codice = nuovoCodice();
    qui('#nuovo-codice').addEventListener('click', () => {
      codice = nuovoCodice();
      disegnaTutto();
    });
    document.querySelectorAll('[data-copia]').forEach((pulsante) => {
      pulsante.addEventListener('click', () => copia(pulsante.dataset.copia));
    });
    disegnaTutto();
  }

  document.addEventListener('DOMContentLoaded', avvia);
})();
