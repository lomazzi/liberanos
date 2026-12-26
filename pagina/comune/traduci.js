/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

const LiberanosLingue = (() => {
  const LINGUA_BASE = 'it';
  let elenco = [{ codice: 'it', nome: 'Italiano', bandiera: 'it' }];
  let testi = {};
  let testiBase = {};
  let cartellaLingue = 'lingue';
  let linguaAttiva = LINGUA_BASE;

  async function caricaFile(codice, percorso) {
    // un file che manca o è rotto non deve fermare la pagina: si ricade sull'italiano
    try {
      const risposta = await fetch(`${percorso}/${codice}.json`, { cache: 'no-cache' });
      if (!risposta.ok) {
        return null;
      }
      return await risposta.json();
    } catch (errore) {
      return null;
    }
  }

  async function caricaElenco(percorso) {
    // l'elenco delle lingue sta in lingue/elenco.json: chi aggiunge una lingua tocca solo la cartella lingue
    try {
      const risposta = await fetch(`${percorso}/elenco.json`, { cache: 'no-cache' });
      const dati = risposta.ok ? await risposta.json() : null;
      if (Array.isArray(dati)) {
        const buone = dati.filter((voce) => voce && /^[a-z]{2,3}(-[A-Za-z]{2,4})?$/.test(voce.codice || '') && typeof voce.nome === 'string');
        if (buone.some((voce) => voce.codice === LINGUA_BASE)) {
          elenco = buone;
        }
      }
    } catch (errore) {
      /* resta il solo italiano */
    }
  }

  const codici = () => elenco.map((voce) => voce.codice);

  function linguaPreferita() {
    // 25/12/2026 - prima la scelta salvata, poi quella del browser, infine l'italiano
    let salvata = null;
    try {
      salvata = window.localStorage.getItem('liberanos.lingua');
    } catch (errore) {
      salvata = null;
    }
    if (salvata && codici().includes(salvata)) {
      return salvata;
    }
    const completa = navigator.language || '';
    if (codici().includes(completa)) {
      return completa;
    }
    const breve = completa.slice(0, 2).toLowerCase();
    return codici().includes(breve) ? breve : LINGUA_BASE;
  }

  async function prepara(percorso, codice) {
    cartellaLingue = percorso;
    await caricaElenco(percorso);
    testiBase = (await caricaFile(LINGUA_BASE, percorso)) || {};
    const scelta = codice && codici().includes(codice) ? codice : linguaPreferita();
    testi = scelta === LINGUA_BASE ? testiBase : ((await caricaFile(scelta, percorso)) || testiBase);
    linguaAttiva = testi === testiBase ? LINGUA_BASE : scelta;
    document.documentElement.lang = linguaAttiva;
    document.documentElement.dir = (testi._lingua && testi._lingua.direzione) || 'ltr';
    try {
      window.localStorage.setItem('liberanos.lingua', linguaAttiva);
    } catch (errore) {
      /* navigazione privata: pazienza, si ricomincia dalla lingua del browser */
    }
    return linguaAttiva;
  }

  function traduci(chiave, parametri) {
    // chiave mancante -> italiano -> la chiave stessa, così un buco si vede e si segnala
    const modello = testi[chiave] ?? testiBase[chiave] ?? chiave;
    if (!parametri) {
      return modello;
    }
    return modello.replace(/\{(\w+)\}/g, (intero, nome) => (nome in parametri ? String(parametri[nome]) : intero));
  }

  function applicaAllaPagina(radice) {
    // data-traduci="chiave" sul testo, data-traduci-attributo="aria-label:chiave" sugli attributi
    (radice || document).querySelectorAll('[data-traduci]').forEach((elemento) => {
      elemento.textContent = traduci(elemento.dataset.traduci);
    });
    (radice || document).querySelectorAll('[data-traduci-attributo]').forEach((elemento) => {
      const [attributo, chiave] = elemento.dataset.traduciAttributo.split(':');
      elemento.setAttribute(attributo, traduci(chiave));
    });
  }

  return {
    prepara,
    traduci,
    applicaAllaPagina,
    attiva: () => linguaAttiva,
    elenco: () => elenco.map((voce) => Object.assign({}, voce)),
    percorso: () => cartellaLingue
  };
})();
