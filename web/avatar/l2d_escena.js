// web/avatar/l2d_escena.js — motor Live2D, modo ventana: el cuarto pintado detrás.
// Script CLÁSICO del motor Live2D (ver web/avatar/README.md, "Motores del avatar").
//
// Los mismos fondos y reglas que el 3D (CONFIG.escena, escena_ventana.js): atardecer
// de atardecerDesde a atardecerHasta, noche el resto, fundido de fundidoS, preferencia
// apariencia.escena (auto | noche | atardecer) y un parallax pequeño con el ratón.
// Aquí sin three: dos <div> con la imagen como fondo, detrás del lienzo transparente
// de pixi, escalados tipo "cover". Sin las imágenes (no se versionan) queda el fondo
// plano oscuro del <body>. El motor coloca a la Live2D con aPantalla(u, v): dónde cae
// un punto de la IMAGEN (u, v en 0..1, v = 0 arriba) en la ventana.
"use strict";

const _l2dEsc = {
  escena: 'auto', capas: {}, aspecto: 2560 / 1441,
  cover: { s: 1, x: 0, y: 0, iw: 2560, ih: 1441 },
  par: { x: 0, y: 0, ox: 0, oy: 0, raton: -1e9 },
};

function _l2dEscenaPorHora(fecha = new Date()) {
  const h = fecha.getHours(), E = CONFIG.escena;
  return (h >= E.atardecerDesde && h < E.atardecerHasta) ? 'atardecer' : 'noche';
}
function _l2dEscenaEfectiva() {
  return _l2dEsc.escena === 'auto' ? _l2dEscenaPorHora() : _l2dEsc.escena;
}
function _l2dPintarEscena() {
  const ef = _l2dEscenaEfectiva();
  for (const [clave, el] of Object.entries(_l2dEsc.capas)) el.style.opacity = clave === ef ? '1' : '0';
}

// Cover con margen para el parallax: la imagen nunca enseña su borde.
function _l2dCover() {
  const W = window.innerWidth, H = window.innerHeight, c = _l2dEsc.cover;
  c.ih = 1000; c.iw = 1000 * _l2dEsc.aspecto;
  c.s = Math.max(W / c.iw, H / c.ih) * CONFIG.escena.zoomFondo;
  c.x = (W - c.iw * c.s) / 2;
  c.y = (H - c.ih * c.s) / 2;
  for (const el of Object.values(_l2dEsc.capas)) {
    el.style.width = `${c.iw * c.s}px`; el.style.height = `${c.ih * c.s}px`;
  }
}

const l2dEscena = {
  // Punto de la imagen (u, v) -> px de la ventana (sin el parallax: el fondo se
  // mueve un poco, la figura no, como en el 3D).
  aPantalla(u, v) {
    const c = _l2dEsc.cover;
    return { x: c.x + u * c.iw * c.s, y: c.y + v * c.ih * c.s };
  },
  altoImagenPx: () => _l2dEsc.cover.ih * _l2dEsc.cover.s,
  preferida: () => _l2dEsc.escena,
  efectiva: () => _l2dEscenaEfectiva(),
  aplicar(v) {
    if (ES_ESCRITORIO || !v) return;
    if (['auto', 'noche', 'atardecer'].includes(v.escena) && v.escena !== _l2dEsc.escena) {
      _l2dEsc.escena = v.escena;
      console.log(`[Escena] fondo -> ${_l2dEscenaEfectiva()} (${_l2dEsc.escena})`);
      _l2dPintarEscena();
      window.__remEscenaCambio?.(_l2dEsc.escena, _l2dEscenaEfectiva());
    }
  },
  // Cada frame: el parallax (ratón, o una deriva lenta si está quieto).
  actualizar(dt) {
    if (ES_ESCRITORIO) return;
    const P = CONFIG.escena.parallax, p = _l2dEsc.par, c = _l2dEsc.cover;
    const t = performance.now() / 1000;
    let ox, oy;
    if (t - p.raton < P.quietoS) { ox = p.x * P.amp; oy = p.y * P.amp; }
    else {
      const w = 2 * Math.PI / P.derivaPeriodoS;
      ox = Math.sin(t * w) * P.derivaAmp; oy = Math.sin(t * w * 0.71 + 1.3) * P.derivaAmp * 0.6;
    }
    const a = 1 - Math.exp(-dt * P.suavizado);
    p.ox += (ox - p.ox) * a; p.oy += (oy - p.oy) * a;
    const dx = c.x - p.ox * c.iw * c.s, dy = c.y - p.oy * c.ih * c.s;
    for (const el of Object.values(_l2dEsc.capas)) el.style.transform = `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px)`;
  },
  // Llamar cuando cambia el tamaño de la ventana (el motor recoloca a la figura después).
  redimensionar: () => _l2dCover(),
};

(function crearL2dEscena() {
  if (ES_ESCRITORIO) return;
  const raiz = document.createElement('div');
  raiz.id = 'l2d-fondo';
  raiz.style.cssText = 'position:fixed; inset:0; overflow:hidden; z-index:0; pointer-events:none;';
  document.body.prepend(raiz);
  for (const [clave, url] of Object.entries(CONFIG.escena.fondos)) {
    const el = document.createElement('div');
    el.style.cssText = `position:absolute; left:0; top:0; background:url("${url}") center/100% 100% no-repeat;`
      + `opacity:0; transition:opacity ${CONFIG.escena.fundidoS}s ease; will-change:transform, opacity;`;
    raiz.appendChild(el);
    _l2dEsc.capas[clave] = el;
    const img = new Image();
    img.onload = () => {
      _l2dEsc.aspecto = img.naturalWidth / img.naturalHeight;
      _l2dCover();
      window.__l2dRecolocar?.();
    };
    img.onerror = () => console.warn(`[Escena] sin fondo ${clave} (${url}): queda el fondo plano`);
    img.src = url;
  }
  _l2dCover();
  _l2dPintarEscena();
  window.addEventListener('mousemove', e => {
    _l2dEsc.par.x = (e.clientX / window.innerWidth - 0.5) * 2;
    _l2dEsc.par.y = (e.clientY / window.innerHeight - 0.5) * 2;
    _l2dEsc.par.raton = performance.now() / 1000;
  });
  // En automático, revisar la hora cada minuto.
  setInterval(() => { if (_l2dEsc.escena === 'auto') _l2dPintarEscena(); }, 60000);
})();
