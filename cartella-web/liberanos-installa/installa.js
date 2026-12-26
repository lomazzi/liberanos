/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

(() => {
  const FINALI = ['', 'pronta', 'bloccato', 'annullata', 'errore', 'errore_certificato'];
  const faseIniziale = document.body.dataset.fase || '';

  function copia(identificativo) {
    const campo = document.getElementById(identificativo);
    const avviso = document.getElementById('copiato');
    const conferma = () => { if (avviso) { avviso.hidden = false; } };
    if (navigator.clipboard) {
      navigator.clipboard.writeText(campo.value).then(conferma, () => { campo.select(); document.execCommand('copy'); conferma(); });
    } else {
      campo.select();
      document.execCommand('copy');
      conferma();
    }
  }

  async function segui() {
    // la pagina si ricarica solo quando la fase cambia; nel frattempo mostra il passo in corso
    try {
      const risposta = await fetch('?azione=stato', { cache: 'no-store', credentials: 'same-origin' });
      const stato = await risposta.json();
      if (stato.fase !== faseIniziale) {
        window.location.reload();
        return;
      }
      const attesa = document.getElementById('in-attesa');
      if (attesa && stato.passo) {
        attesa.textContent = stato.passo;
      }
    } catch (errore) {
      /* il server risponde di nuovo al giro dopo */
    }
  }

  document.querySelectorAll('[data-copia]').forEach((pulsante) => {
    pulsante.addEventListener('click', () => copia(pulsante.dataset.copia));
  });
  const moduloInCompilazione = document.querySelector('input[name="azione"][value="conferma2"]');
  if (!FINALI.includes(faseIniziale) && !moduloInCompilazione) {
    setInterval(segui, 2500);
  }
})();
