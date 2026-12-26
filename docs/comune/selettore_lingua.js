/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

const LiberanosSelettoreLingua = (() => {
  function voceDi(codice) {
    return LiberanosLingue.elenco().find((voce) => voce.codice === codice) || { codice, nome: codice.toUpperCase(), bandiera: codice };
  }

  function etichetta(codice) {
    const { nome, bandiera } = voceDi(codice);
    const contenitore = document.createDocumentFragment();
    contenitore.appendChild(LiberanosBandiere.crea(bandiera || codice, LiberanosLingue.percorso()));
    const testo = document.createElement('span');
    testo.textContent = nome;
    contenitore.appendChild(testo);
    return contenitore;
  }

  function monta(contenitore, quandoCambia) {
    // pulsante + elenco: tastiera (frecce, Esc) compresa, la mano sinistra del mouse non serve a nessuno
    contenitore.textContent = '';
    contenitore.classList.add('selettore-lingua');
    const pulsante = document.createElement('button');
    pulsante.type = 'button';
    pulsante.setAttribute('aria-haspopup', 'listbox');
    pulsante.setAttribute('aria-expanded', 'false');
    const elenco = document.createElement('ul');
    elenco.setAttribute('role', 'listbox');
    elenco.hidden = true;

    function ridisegna() {
      const attiva = LiberanosLingue.attiva();
      pulsante.textContent = '';
      pulsante.appendChild(etichetta(attiva));
      pulsante.setAttribute('aria-label', `${LiberanosLingue.traduci('comune.lingua')}: ${voceDi(attiva).nome}`);
      elenco.setAttribute('aria-label', LiberanosLingue.traduci('comune.lingua'));
      elenco.textContent = '';
      LiberanosLingue.elenco().forEach(({ codice }) => {
        const voce = document.createElement('li');
        const scelta = document.createElement('button');
        scelta.type = 'button';
        scelta.setAttribute('role', 'option');
        scelta.setAttribute('aria-selected', String(codice === attiva));
        scelta.appendChild(etichetta(codice));
        const sigla = document.createElement('span');
        sigla.className = 'sigla';
        sigla.textContent = codice.toUpperCase();
        scelta.appendChild(sigla);
        scelta.addEventListener('click', async () => {
          chiudi();
          await quandoCambia(codice);
          ridisegna();
          pulsante.focus();
        });
        voce.appendChild(scelta);
        elenco.appendChild(voce);
      });
    }

    function apri() {
      elenco.hidden = false;
      pulsante.setAttribute('aria-expanded', 'true');
      const selezionata = elenco.querySelector('[aria-selected="true"]') || elenco.querySelector('button');
      if (selezionata) {
        selezionata.focus();
      }
    }

    function chiudi() {
      elenco.hidden = true;
      pulsante.setAttribute('aria-expanded', 'false');
    }

    pulsante.addEventListener('click', () => (elenco.hidden ? apri() : chiudi()));
    elenco.addEventListener('keydown', (evento) => {
      const voci = Array.from(elenco.querySelectorAll('button'));
      const posizione = voci.indexOf(document.activeElement);
      if (evento.key === 'Escape') {
        chiudi();
        pulsante.focus();
      } else if (evento.key === 'ArrowDown') {
        evento.preventDefault();
        voci[(posizione + 1) % voci.length].focus();
      } else if (evento.key === 'ArrowUp') {
        evento.preventDefault();
        voci[(posizione - 1 + voci.length) % voci.length].focus();
      }
    });
    document.addEventListener('click', (evento) => {
      if (!contenitore.contains(evento.target)) {
        chiudi();
      }
    });

    contenitore.appendChild(pulsante);
    contenitore.appendChild(elenco);
    ridisegna();
    return { ridisegna };
  }

  return { monta };
})();
