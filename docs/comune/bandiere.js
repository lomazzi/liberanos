/*
 * Liberanos - realizzata da Lomazzi Federico 12/2026
 * Licenza PolyForm Noncommercial 1.0.0 - vedi LICENSE nella radice del progetto
 */
'use strict';

const LiberanosBandiere = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const DISEGNI = {
    it: { vista: '0 0 3 2', forme: [['rect', { width: 1, height: 2, fill: '#009246' }], ['rect', { x: 1, width: 1, height: 2, fill: '#FFFFFF' }], ['rect', { x: 2, width: 1, height: 2, fill: '#CE2B37' }]] },
    fr: { vista: '0 0 3 2', forme: [['rect', { width: 1, height: 2, fill: '#0055A4' }], ['rect', { x: 1, width: 1, height: 2, fill: '#FFFFFF' }], ['rect', { x: 2, width: 1, height: 2, fill: '#EF4135' }]] },
    de: { vista: '0 0 5 3', forme: [['rect', { width: 5, height: 1, fill: '#000000' }], ['rect', { y: 1, width: 5, height: 1, fill: '#DD0000' }], ['rect', { y: 2, width: 5, height: 1, fill: '#FFCE00' }]] },
    gb: {
      vista: '0 0 60 30',
      forme: [
        ['rect', { width: 60, height: 30, fill: '#012169' }],
        ['path', { d: 'M0 0 L60 30 M60 0 L0 30', stroke: '#FFFFFF', 'stroke-width': 6 }],
        ['path', { d: 'M0 0 L60 30 M60 0 L0 30', stroke: '#C8102E', 'stroke-width': 2 }],
        ['path', { d: 'M30 0 L30 30 M0 15 L60 15', stroke: '#FFFFFF', 'stroke-width': 10 }],
        ['path', { d: 'M30 0 L30 30 M0 15 L60 15', stroke: '#C8102E', 'stroke-width': 6 }]
      ]
    }
  };

  function globo() {
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'bandiera');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('width', '22');
    svg.setAttribute('height', '15');
    svg.setAttribute('viewBox', '0 0 22 15');
    const cerchio = document.createElementNS(NS, 'circle');
    Object.entries({ cx: 11, cy: 7.5, r: 6, fill: 'none', stroke: '#4A5565', 'stroke-width': 1.4 }).forEach(([n, v]) => cerchio.setAttribute(n, v));
    svg.appendChild(cerchio);
    return svg;
  }

  function crea(codice, cartellaLingue) {
    // bandiere disegnate qui per le lingue di base; per le altre lingue/bandiere/<codice>.svg, se manca un globo neutro
    const disegno = DISEGNI[codice];
    if (!disegno) {
      if (!cartellaLingue || !/^[a-z]{2,3}(-[a-z]{2,4})?$/i.test(codice)) {
        return globo();
      }
      const immagine = document.createElement('img');
      immagine.className = 'bandiera';
      immagine.alt = '';
      immagine.width = 22;
      immagine.height = 15;
      immagine.src = `${cartellaLingue}/bandiere/${codice.toLowerCase()}.svg`;
      immagine.addEventListener('error', () => immagine.replaceWith(globo()), { once: true });
      return immagine;
    }
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'bandiera');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('width', '22');
    svg.setAttribute('height', '15');
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('viewBox', disegno.vista);
    disegno.forme.forEach(([tag, attributi]) => {
      const forma = document.createElementNS(NS, tag);
      Object.entries(attributi).forEach(([nome, valore]) => forma.setAttribute(nome, valore));
      svg.appendChild(forma);
    });
    return svg;
  }

  return { crea };
})();
