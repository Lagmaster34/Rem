// web/avatar/escritorio_ui.js — interfaz del modo escritorio (?modo=escritorio,
// rem_chat.py --modo escritorio; la parte GTK está en escritorio.py).
// Script clásico: comparte el ámbito global con el resto de web/avatar/ (ver
// web/avatar/README.md). Solo hace algo si ES_ESCRITORIO.
//
// Reparto con Python (escritorio.py):
//   - El ARRASTRE lo lleva Python (posición desde el cursor global de
//     Hyprland). Aquí llega como arrastreInicio(x, y) / posicion(gx, gy) /
//     arrastreFin(), y de eso sale la inclinación (muelle amortiguado hacia un
//     ángulo proporcional a la velocidad, pivotando en el punto agarrado).
//   - Un CLIC sin arrastre llega como clic(x, y): reacción (cara, vaivén,
//     burbuja), y con muchos seguidos se enoja.
//   - La REGIÓN DE CLIC la calcula esta página: cajas alrededor de los huesos
//     proyectados (sigue al cuerpo también durante un clip o inclinado) más los
//     botones y el menú cuando están a la vista. Se manda {tipo:'region'}.
//   - Pulsar sobre el cuerpo se avisa ({tipo:'presion'}): sin eso Python no
//     arrastra (así los botones y el menú no mueven el avatar).
//   - Clic derecho: menú propio (HTML, dentro de la superficie).
//   - Botones al pasar el ratón: chat, menú y ocultar.
// La ventana de chat aparte habla con esta página por el servidor
// (cmd_avatar / del_avatar, ver chat_remoto.js).
// COMÚN a los dos motores: lo que es del cuerpo (las cajas de la región, el punto
// agarrado, aplicar la inclinación, la pose de colgada, la mirada al cursor) lo
// pone el motor (3D: escritorio_vrm.js); aquí se usa por motor.* (ver motor_vrm.js).
"use strict";

const _esc = {
  // inclinación (rad) y su velocidad angular
  tz: 0, tx: 0, wz: 0, wx: 0,
  // velocidad del arrastre (px/s), filtrada, y la instantánea más reciente
  vx: 0, vy: 0, vxObj: 0, vyObj: 0, ultima: null,
  arrastrando: false,
  // interfaz
  punteroDentro: false, ocultarBotonesEn: 0, botonesVisibles: false,
  menuAbierto: false, menuCierraEn: 0,
  burbuja: null,          // {texto, hasta}
  clics: [], enojoHasta: 0,
  ptt: 'idle', esperando: false, vozActiva: true,
  regionClave: '', regionT: 0,
  cabezaPx: null,          // {x, y, r} de la última región, para colocar botones y burbuja
  oculto: false,
  modo: 'ia',              // ia | eco (modo_actual del servidor)
  maxTz: 0, maxVx: 0,      // diagnóstico por arrastre (se loguea al soltar)
  // mirada al cursor: posición en px de superficie, cuándo cambió y el ángulo suavizado
  cursor: null, cursorT: 0, miraYaw: 0, miraPitch: 0,
};

// A escritorio.py, por el WebSocket del servidor (mismo proceso). No por
// window.webkit.messageHandlers: ver establecer_oyente_escritorio en
// rem_avatar_server.py (los JSCValue en Python colgaban el bucle de GTK).
function _aPython(obj) {
  if (!_ws || _ws.readyState !== WebSocket.OPEN) return false;
  _ws.send(JSON.stringify({ tipo: 'escritorio', datos: obj }));
  return true;
}

const _azar = lista => lista[Math.floor(Math.random() * lista.length)];

// Preferencias de las pestañas Avatar y Escritorio del panel (ws.js las pasa por
// window.__remPrefs; los valores por defecto son los de preferencias.py).
let _prefsAvatar = { mirarCursor: true, mirarPeso: 0.6, inclinacion: 1, reacciones: true, clicsEnojo: 5, frasesVoz: true };
let _prefsEscritorio = { capa: 'top', respetarBarras: true, tamano: 100 };

// Frases de reacción: texto de interfaz, sin LLM (nada de llamadas al modelo
// sin que el usuario escriba o hable; ver CLAUDE.md). Viven en
// frases_escritorio.json: el servidor las tiene ya sintetizadas (frases_voz.py)
// y suenan al instante con lipsync.
let FRASES_ESCRITORIO = {};
fetchConReintentos('/frases_escritorio.json', { cache: 'no-cache' })  // clips.js
  .then(r => r.json()).then(d => { FRASES_ESCRITORIO = d; })
  .catch(e => console.warn('[Escritorio] sin frases_escritorio.json:', e));
// «Amo» nunca en dos reacciones seguidas: si la anterior lo llevaba, se
// elige entre las que no (si queda alguna en esa lista).
let _ultimaConSirviente = false;
function _frase(clave) {
  const l = FRASES_ESCRITORIO[clave];
  if (!Array.isArray(l) || !l.length) return '';
  const tiene = t => /\bAmo\b|shujin/i.test(t);
  const sin = _ultimaConSirviente ? l.filter(t => !tiene(t)) : [];
  const t = _azar(sin.length ? sin : l);
  _ultimaConSirviente = tiene(t);
  return t;
}

// ═══════════════════════════════════════════════════
// PROYECCIÓN Y REGIÓN DE CLIC
// ═══════════════════════════════════════════════════

function _cajaDe(el) {
  if (!el || el.hidden || getComputedStyle(el).display === 'none') return null;
  const r = el.getBoundingClientRect();
  return r.width > 0 ? [r.left, r.top, r.width, r.height] : null;
}

function _actualizarRegion(forzar) {
  const ahora = performance.now();
  if (!forzar && ahora - _esc.regionT < CONFIG.escritorio.region.cadaMs) return;
  _esc.regionT = ahora;
  if (!motor.visible() || _esc.oculto) return;
  const { cajas, cabeza } = motor.cajasCuerpo();
  if (cabeza) _esc.cabezaPx = cabeza;
  if (_esc.botonesVisibles) { const c = _cajaDe(_ui.botones); if (c) cajas.push(c); }
  if (_esc.menuAbierto) { const c = _cajaDe(_ui.menu); if (c) cajas.push(c); }
  if (FIJADO && _caja) { const c = _cajaDe(_caja.elemento); if (c) cajas.push(c); }
  const W = window.innerWidth, H = window.innerHeight;
  const rects = [];
  for (const [x, y, w, h] of cajas) {
    const x0 = Math.max(0, Math.floor(x)), y0 = Math.max(0, Math.floor(y));
    const x1 = Math.min(W, Math.ceil(x + w)), y1 = Math.min(H, Math.ceil(y + h));
    if (x1 > x0 && y1 > y0) rects.push([x0, y0, x1 - x0, y1 - y0]);
  }
  // Solo si cambió de verdad (cuantizado a 3 px): cada envío reaplica la región en GTK.
  const clave = rects.map(r => r.map(v => Math.round(v / 3)).join(',')).join(';');
  if (clave === _esc.regionClave) return;
  if (_aPython({ tipo: 'region', rects })) _esc.regionClave = clave;   // sin WS, se reintenta
}

// ═══════════════════════════════════════════════════
// INCLINACIÓN AL ARRASTRAR
// ═══════════════════════════════════════════════════

function _actualizarInclinacion(dt) {
  const I = CONFIG.escritorio.inclinacion;
  // La velocidad la calcula escritorio.py con sus propias marcas de tiempo (las
  // llamadas a la página pueden llegar a ráfagas); aquí solo se suaviza.
  if (!_esc.arrastrando) _esc.vxObj = _esc.vyObj = 0;
  const a = 1 - Math.exp(-dt / I.suavizadoVel);
  _esc.vx += (_esc.vxObj - _esc.vx) * a;
  _esc.vy += (_esc.vyObj - _esc.vy) * a;
  const k = _prefsAvatar.inclinacion;   // multiplicador del panel (0 = sin inclinación)
  const objZ = clamp(-_esc.vx * I.porVelX * k, -I.maxZ * k, I.maxZ * k);
  const objX = clamp(-_esc.vy * I.porVelY * k, -I.maxX * k, I.maxX * k);
  // Muelle semi-implícito en dos subpasos (estable con dt de hasta 50 ms).
  for (let i = 0; i < 2; i++) {
    const h = dt / 2;
    _esc.wz += (I.rigidez * (objZ - _esc.tz) - I.amortiguacion * _esc.wz) * h;
    _esc.wx += (I.rigidez * (objX - _esc.tx) - I.amortiguacion * _esc.wx) * h;
    _esc.tz += _esc.wz * h;
    _esc.tx += _esc.wx * h;
  }
  if (!_esc.arrastrando && Math.abs(_esc.tz) + Math.abs(_esc.tx) + Math.abs(_esc.wz) + Math.abs(_esc.wx) < 1e-4) {
    _esc.tz = _esc.tx = _esc.wz = _esc.wx = 0;
  }
  if (_esc.arrastrando) {
    _esc.maxTz = Math.max(_esc.maxTz, Math.abs(_esc.tz));
    _esc.maxVx = Math.max(_esc.maxVx, Math.abs(_esc.vx));
  }
}



// Cada frame, desde el bucle del motor, en este orden: actualizarEscritorioFisica(dt)
// (la inclinación como números: _esc.tz/tx y la velocidad), luego el motor la aplica
// a su cuerpo (3D: aplicarEscritorioVrm, antes de vrm.update(), así el pelo y la
// falda reaccionan al vaivén), y por último actualizarEscritorioInterfaz()
// (región de clic, botones, menú y burbuja).
function actualizarEscritorioFisica(dt) {
  _actualizarInclinacion(dt);
}

function actualizarEscritorioInterfaz() {
  _actualizarRegion(false);
  _actualizarInterfaz();
}

// ═══════════════════════════════════════════════════
// REACCIONES
// ═══════════════════════════════════════════════════
// Desde el modo ventana (ui_ventana.js): un clic sobre el personaje, con la voz
// como la tenga la ventana, y las preferencias de la pestaña Avatar del panel.
function reaccionarClicVentana(x, y, vozActiva) {
  _esc.vozActiva = !!vozActiva;
  _reaccionarClic(x, y);
}
function aplicarPrefsAvatar(v) { _prefsAvatar = { ..._prefsAvatar, ...v }; }

// Cara de una emoción durante `ms` (el director la pinta, ver _caraObjetivo).
function _caraUnRato(nombre, ms) { motor.cara(nombre, performance.now() + ms); }

// Burbuja; con voz=true además se pide decirla en voz alta (frase fija ya
// sintetizada). Si ya está hablando no se pide: una reacción nunca corta una
// respuesta (el servidor lo vuelve a comprobar, y también la voz apagada y el
// micrófono abierto). En la ventana (clics con motor.clicEnVentana()) no hay
// burbuja: la frase sale en una nube junto a la cabeza; con voz, la pone la propia
// voz al sonar (ui_ventana.js, alSonarAudio), así que solo se pone aquí sin voz.
function _decir(texto, ms = CONFIG.escritorio.burbujaMs, voz = false) {
  if (!texto) return;
  const conVoz = voz && _prefsAvatar.frasesVoz && _esc.vozActiva && !hayVozSonando() && /\p{L}/u.test(texto)
    && _ws?.readyState === WebSocket.OPEN;
  if (conVoz) _ws.send(JSON.stringify({ tipo: 'decir_frase', texto }));
  if (ES_ESCRITORIO) _esc.burbuja = { texto, hasta: performance.now() + ms };
  else if (!conVoz) window.__remNubes?.reaccion?.(texto, ms);
}

function _reaccionarClic(x, y) {
  if (!_prefsAvatar.reacciones) return;
  // Cómo reacciona ESTE modelo (su ficha, motor.reaccionesClic()): por nivel, las caras
  // (una al azar; repetir una la hace más probable), el grupo de frases de
  // frases_escritorio.json, la probabilidad de decir algo en un toque leve y cuánto
  // dura la cara; enojoAntes: se enoja ese número de clics antes que lo del panel.
  // Sin ficha, lo de siempre.
  const R = motor.reaccionesClic() ?? {};
  // Umbrales: el de enfado sale del panel (menos enojoAntes); el de "molesta", 3/5 de ese.
  const enojadaDesde = Math.max(2, _prefsAvatar.clicsEnojo - (R.enojoAntes ?? 0));
  const C = { ...CONFIG.escritorio.clics, enojadaDesde, molestaDesde: Math.max(2, Math.round(enojadaDesde * 0.6)) };
  const ahora = performance.now();
  motor.fijarPivote(x, y);
  // Un golpecito: vaivén pequeño alrededor de donde se tocó (solo en el escritorio:
  // la inclinación es de la superficie).
  if (ES_ESCRITORIO) _esc.wz += (x < (_esc.cabezaPx?.x ?? window.innerWidth / 2) ? -1 : 1) * 1.1;
  const caraDe = (nivel, def) => _azar(R[nivel]?.caras?.length ? R[nivel].caras : def);
  const fraseDe = (nivel, def) => _frase(R[nivel]?.frases ?? def) || _frase(def);
  if (ahora < _esc.enojoHasta) { _decir(fraseDe('enojo', 'enojo'), 1500, true); return; }
  _esc.clics = _esc.clics.filter(t => ahora - t < C.ventanaS * 1000);
  _esc.clics.push(ahora);
  const n = _esc.clics.length;
  console.log(`[Escritorio] clic (${n} en ${C.ventanaS}s)`);
  if (n >= C.enojadaDesde) {
    _esc.clics = [];
    _esc.enojoHasta = ahora + C.enojoS * 1000;
    const cara = caraDe('enojada', ['angry']);
    motor.emocion(cara);                     // cara + su clip (con su enfriamiento)
    motor.cara(cara, _esc.enojoHasta);
    _decir(fraseDe('enojada', 'enojada'), 3500, true);
    motor.toque(x, y, 'enojada');
  } else if (n >= C.molestaDesde) {
    _caraUnRato(caraDe('molesta', ['angry']), R.molesta?.ms ?? 1800);
    _decir(fraseDe('molesta', 'molesta'), undefined, true);
    motor.toque(x, y, 'molesta');
  } else {
    _caraUnRato(caraDe('leve', ['surprised', 'happy']), R.leve?.ms ?? 1300);
    if (Math.random() < (R.leve?.prob ?? 0.45)) _decir(fraseDe('leve', 'leve'), undefined, true);
    motor.toque(x, y, 'leve');
  }
}

// ═══════════════════════════════════════════════════
// INTERFAZ: botones, menú, burbuja
// ═══════════════════════════════════════════════════
const _ui = {};

function _crearInterfazEscritorio() {
  const raiz = document.createElement('div');
  raiz.id = 'esc-raiz';
  raiz.innerHTML = `
    <div id="esc-burbuja" class="esc-oculto"><span></span></div>
    <div id="esc-botones" class="esc-ui esc-oculto">
      <button type="button" data-accion="chat" title="Chat">${_ICONOS.chat}</button>
      <button type="button" data-accion="menu" title="Más">${_ICONOS.mas}</button>
      <button type="button" data-accion="ocultar" title="Ocultar">${_ICONOS.ocultar}</button>
    </div>
    <div id="esc-menu" class="esc-ui" hidden></div>`;
  document.body.appendChild(raiz);
  _ui.burbuja = raiz.querySelector('#esc-burbuja');
  _ui.burbujaTxt = _ui.burbuja.querySelector('span');
  _ui.botones = raiz.querySelector('#esc-botones');
  _ui.menu = raiz.querySelector('#esc-menu');

  _ui.botones.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    const acc = b.dataset.accion;
    if (acc === 'menu') {
      const r = b.getBoundingClientRect();
      _abrirMenu(r.left, r.bottom + 6);
    } else {
      _accionEscritorio(acc);
    }
  });

  // Pulsar en el cuerpo (no en botones ni menú) arma el arrastre en Python.
  document.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    const enUI = e.target.closest?.('.esc-ui');
    if (_esc.menuAbierto && !e.target.closest?.('#esc-menu')) _cerrarMenu();
    if (!enUI) _aPython({ tipo: 'presion' });
  });
  document.addEventListener('contextmenu', e => {
    e.preventDefault();
    if (e.target.closest?.('#esc-menu') || e.target.closest?.('#ov-box')) return;
    _abrirMenu(e.clientX, e.clientY);
  });
  document.addEventListener('mousemove', () => _punteroEncima(true));
  document.addEventListener('mouseout', e => { if (!e.relatedTarget) _punteroEncima(false); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') _cerrarMenu(); });
}

// Iconos propios en SVG de trazo (heredan el color del botón).
// (ventanas: el submenú «Cambiar de modo»; chincheta: «Fijar en la esquina».)
const _svg = d => `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const _ICONOS = {
  tamano: _svg('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'),
  chat: _svg('<path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-4.5 3.2V17H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/>'),
  mas: _svg('<circle cx="6" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18" cy="12" r="1.2"/>'),
  ocultar: _svg('<path d="M3 3l18 18"/><path d="M10.6 6.1A9.8 9.8 0 0 1 12 6c5 0 8.5 4.2 9.5 6-.4.8-1.3 2-2.6 3.2M6.5 7.6C4.6 8.9 3.2 10.7 2.5 12c1 1.8 4.5 6 9.5 6 1.5 0 2.9-.4 4.1-1"/><path d="M9.9 10a3 3 0 0 0 4.1 4.1"/>'),
  nota: _svg('<path d="M9 18V5l11-2v13"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>'),
  vozOn: _svg('<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>'),
  vozOff: _svg('<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M17 9l5 6M22 9l-5 6"/>'),
  modelo: _svg('<circle cx="12" cy="8" r="4"/><path d="M4 21c1.2-4 4.3-6 8-6s6.8 2 8 6"/>'),
  ajustes: _svg('<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>'),
  salir: _svg('<path d="M6 6l12 12M18 6L6 18"/>'),
  chip: _svg('<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>'),
  mano: _svg('<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V11M11 10V4.5a1.5 1.5 0 0 1 3 0V11M14 10.5V6a1.5 1.5 0 0 1 3 0v8a6 6 0 0 1-6 6h-.5A5.5 5.5 0 0 1 5 15l-1.4-3a1.5 1.5 0 0 1 2.6-1.4L8 13"/>'),
  posicion: _svg('<path d="M12 21s-6-5.6-6-11a6 6 0 0 1 12 0c0 5.4-6 11-6 11z"/><circle cx="12" cy="10" r="2.2"/>'),
  capas: _svg('<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5"/>'),
  ventanas: _svg('<rect x="3" y="4" width="13" height="10" rx="1.5"/><rect x="8" y="10" width="13" height="10" rx="1.5"/>'),
  chincheta: _svg('<path d="M9 3h6l-1 6 4 4H6l4-4-1-6z"/><path d="M12 13v8"/>'),
  camara: _svg('<path d="M3 8a2 2 0 0 1 2-2h2l1.5-2h7L17 6h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><circle cx="12" cy="12.5" r="3.5"/>'),
  panel: _svg('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M12 9h6M12 13h6"/>'),
};

function _punteroEncima(dentro) {
  if (dentro) {
    _esc.punteroDentro = true;
    _esc.ocultarBotonesEn = 0;
  } else if (_esc.punteroDentro) {
    _esc.punteroDentro = false;
    _esc.ocultarBotonesEn = performance.now() + CONFIG.escritorio.botonesOcultarMs;
    if (_esc.menuAbierto) _esc.menuCierraEn = performance.now() + 1200;
  }
}

// Pestañas del panel de control que el menú puede abrir directamente.
const PESTANAS_AJUSTES = [
  ['apariencia', 'Apariencia'], ['avatar', 'Avatar'], ['escritorio', 'Escritorio'],
  ['animaciones', 'Animaciones'], ['voz', 'Voz'], ['microfono', 'Micrófono'], ['chat', 'Chat'],
  ['personalidad', 'Personalidad'],
];

function _enviarWS(obj) {
  if (_ws?.readyState === WebSocket.OPEN) { _ws.send(JSON.stringify(obj)); return true; }
  return false;
}

function _accionEscritorio(acc, arg) {
  if (acc === 'tamano') {
    // Tamaño ▸ del avatar de escritorio (escritorio.tamano, 60-160 %, el mismo del panel).
    // El menú se queda abierto para poder pulsar varias veces.
    const actual = _prefsEscritorio.tamano ?? 100;
    const nuevo = arg === 'normal' ? 100 : clamp(actual + (arg === 'mas' ? 10 : -10), 60, 160);
    if (nuevo !== actual) _enviarWS({ tipo: 'prefs_set', seccion: 'escritorio', cambios: { tamano: nuevo } });
    return;
  }
  _cerrarMenu();
  if (acc === 'voz') {
    const activa = !_esc.vozActiva;
    _enviarWS({ tipo: 'voz', activa });
    _esc.vozActiva = activa;   // el servidor lo confirma con voz_actual
    // Apagada: solo texto (el servidor ya no la dice). Encendida: se dice.
    _decir(_frase(activa ? 'vozOn' : 'vozOff'), 2000, activa);
  } else if (acc === 'voz_modelo') {
    elegirVoz(arg);
  } else if (acc === 'modo') {
    _enviarWS({ tipo: 'cambiar_modo', modo: _esc.modo === 'eco' ? 'ia' : 'eco' });
  } else if (acc === 'bailar') {
    motor.setBaile(!motor.bailando());
  } else if (acc === 'modelo') {
    // De cualquiera de los dos motores: el del otro cambia también el motor (recarga).
    const m = _modelosLista.find(x => x.ruta === arg);
    const cambios = m?.motor === 'live2d' ? { motor: 'live2d', live2d: arg } : { motor: 'vrm', vrm: arg };
    if (arg && arg !== MODELO_ACTIVO) _enviarWS({ tipo: 'prefs_set', seccion: 'modelo', cambios });
  } else if (acc === 'vtubing') {
    const problema = pedirVtubing('alternar');
    if (problema) _decir(problema, 5000);
  } else if (acc === 'vtubing_centrar') {
    pedirVtubing('centrar');
    _decir('Vale: así es mirar de frente.', 2500);
  } else if (acc === 'saludar') {
    motor.saludar();
  } else if (acc === 'gesto') {
    motor.gestoAlAzar();
  } else if (acc === 'encima') {
    // "Encima de pantalla completa" = capa overlay; quitarlo vuelve a top.
    _enviarWS({ tipo: 'prefs_set', seccion: 'escritorio',
                cambios: { capa: _prefsEscritorio.capa === 'overlay' ? 'top' : 'overlay' } });
  } else if (acc === 'ajustes') {
    _aPython({ tipo: 'accion', accion: 'ajustes', pestana: arg });
  } else if (acc === 'fijar') {
    _aPython({ tipo: 'accion', accion: 'fijar', si: !FIJADO });   // escritorio.py contesta con fijado()
  } else if (acc === 'modo_app') {
    // Ventana <-> escritorio: reinicia la app (rem_chat.py) con la conversación.
    if (arg && arg !== MODO) _enviarWS({ tipo: 'app', accion: 'modo', modo: arg });
  } else {
    _aPython({ tipo: 'accion', accion: acc });   // chat, panel, posicion_inicial, ocultar, salir
  }
}

// El menú: ítems simples y varios con submenú desplegable en el sitio (no hay
// sitio para submenús laterales en una superficie de 380 px).
function _itemsMenu() {
  return [
    { accion: 'chat', texto: 'Chat', icono: _ICONOS.chat },
    { accion: 'modo', texto: _esc.modo === 'eco' ? 'Modo: Eco (pasar a IA)' : 'Modo: IA (pasar a Eco)', icono: _ICONOS.chip },
    { accion: 'voz', texto: _esc.vozActiva ? 'Silenciar la voz' : 'Activar la voz', icono: _esc.vozActiva ? _ICONOS.vozOff : _ICONOS.vozOn },
    ...(_vocesLista.length > 1 ? [{ sub: 'voces', texto: `Voz: ${nombreVoz()}`, icono: _ICONOS.vozOn }] : []),
    { accion: 'bailar', texto: motor.bailando() ? 'Dejar de bailar' : 'Bailar', icono: _ICONOS.nota },
    { sub: 'modelos', texto: 'Avatar', icono: _ICONOS.modelo },
    { sub: 'gestos', texto: 'Gesto', icono: _ICONOS.mano },
    { accion: 'vtubing', texto: 'VTubing', icono: _ICONOS.camara, marcado: vtubingEstado().activo },
    ...(vtubingEstado().activo ? [{ accion: 'vtubing_centrar', texto: 'VTubing: centrar mi cara', icono: _ICONOS.camara }] : []),
    { sub: 'tamano', texto: `Tamaño (${_prefsEscritorio.tamano ?? 100} %)`, icono: _ICONOS.tamano },
    { accion: 'fijar', texto: 'Fijar en la esquina', icono: _ICONOS.chincheta, marcado: FIJADO },
    ...(FIJADO ? [] : [{ sub: 'posicion', texto: 'Posición', icono: _ICONOS.posicion }]),
    { accion: 'encima', texto: 'Encima de pantalla completa', icono: _ICONOS.capas, marcado: _prefsEscritorio.capa === 'overlay' },
    { sub: 'modoApp', texto: 'Cambiar de modo', icono: _ICONOS.ventanas },
    { accion: 'panel', texto: 'Abrir panel', icono: _ICONOS.panel },
    { sub: 'ajustes', texto: 'Ajustes', icono: _ICONOS.ajustes },
    { sep: true },
    { accion: 'ocultar', texto: 'Ocultar', icono: _ICONOS.ocultar },
    { accion: 'salir', texto: 'Cerrar', icono: _ICONOS.salir, peligro: true },
  ];
}

function _itemsSubmenu(sub) {
  if (sub === 'modelos') {
    // Avatar ▸ 3D / Live2D: los modelos de los dos motores, agrupados.
    if (!_modelosLista.length) return [{ vacio: 'No hay modelos en models/vrm/ ni en models/live2d/.' }];
    const items = [];
    for (const [motorM, titulo] of [['vrm', '3D'], ['live2d', 'Live2D']]) {
      const delMotor = _modelosLista.filter(m => (m.motor ?? 'vrm') === motorM);
      if (!delMotor.length) continue;
      items.push({ grupo: titulo });
      for (const m of delMotor) items.push({ accion: 'modelo', arg: m.ruta, texto: m.titulo,
        title: `${m.autor ? m.autor + ' · ' : ''}${m.ruta}`, actual: m.ruta === MODELO_ACTIVO });
    }
    return items;
  }
  if (sub === 'voces') return _vocesLista.map(v =>
    ({ accion: 'voz_modelo', arg: v.id, texto: v.nombre, actual: v.id === _vozModelo, desactivado: v.id === _vozModelo }));
  if (sub === 'gestos') return [{ accion: 'saludar', texto: 'Saludar' }, { accion: 'gesto', texto: 'Un gesto al azar' }];
  if (sub === 'posicion') return [{ accion: 'posicion_inicial', texto: 'Volver a la esquina inicial' }];
  if (sub === 'tamano') {
    const t = _prefsEscritorio.tamano ?? 100;
    return [{ accion: 'tamano', arg: 'mas', texto: 'Más grande', desactivado: t >= 160 },
            { accion: 'tamano', arg: 'menos', texto: 'Más pequeño', desactivado: t <= 60 },
            { accion: 'tamano', arg: 'normal', texto: 'Normal (100 %)', desactivado: t === 100 }];
  }
  if (sub === 'modoApp') return [['ventana', 'Ventana'], ['escritorio', 'Escritorio']].map(([m, t]) =>
    ({ accion: 'modo_app', arg: m, texto: m === MODO ? `${t} (actual)` : t, actual: m === MODO, desactivado: m === MODO }));
  if (sub === 'ajustes') return PESTANAS_AJUSTES.map(([id, t]) => ({ accion: 'ajustes', arg: id, texto: t }));
  return [];
}

let _menuSub = null;   // submenú desplegado, o null
function _pintarMenu(sub = null) {
  _menuSub = sub;
  const m = _ui.menu;
  m.innerHTML = '';
  const boton = (clase, html) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = clase;
    b.innerHTML = html;
    return b;
  };
  for (const it of _itemsMenu()) {
    if (it.sep) { m.appendChild(Object.assign(document.createElement('div'), { className: 'esc-sep' })); continue; }
    const abierto = it.sub && it.sub === sub;
    const b = boton('esc-item' + (it.peligro ? ' peligro' : '') + (abierto ? ' abierto' : ''),
      `<span class="esc-ico"></span><span class="esc-txt"></span>${it.sub ? '<span class="esc-flecha">›</span>' : ''}`
      + (it.marcado !== undefined ? `<span class="esc-marca${it.marcado ? ' si' : ''}"></span>` : ''));
    b.querySelector('.esc-ico').innerHTML = it.icono;   // SVG propio de _ICONOS
    b.querySelector('.esc-txt').textContent = it.texto;
    b.onclick = () => {
      if (it.sub) {
        _pintarMenu(abierto ? null : it.sub);
        if (it.sub === 'modelos' && !abierto) _enviarWS({ tipo: 'modelos_get' });
        _colocarMenu();
      } else _accionEscritorio(it.accion);
    };
    m.appendChild(b);
    if (abierto) {
      const lista = document.createElement('div');
      lista.className = 'esc-sub';
      for (const s of _itemsSubmenu(sub)) {
        if (s.vacio) { lista.appendChild(Object.assign(document.createElement('div'), { textContent: s.vacio })); continue; }
        if (s.grupo) { lista.appendChild(Object.assign(document.createElement('div'), { className: 'esc-subgrupo', textContent: s.grupo })); continue; }
        const sb = boton('esc-item esc-subitem' + (s.actual ? ' actual' : ''), '');
        sb.textContent = s.texto;
        if (s.title) sb.title = s.title;
        if (s.desactivado) sb.disabled = true;
        sb.onclick = () => _accionEscritorio(s.accion, s.arg);
        lista.appendChild(sb);
      }
      m.appendChild(lista);
    }
  }
}

let _menuEn = { x: 0, y: 0 };
function _colocarMenu() {
  const m = _ui.menu, W = window.innerWidth, H = window.innerHeight;
  const w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = `${clamp(_menuEn.x, 6, Math.max(6, W - w - 6))}px`;
  m.style.top = `${clamp(_menuEn.y, 6, Math.max(6, H - h - 6))}px`;
  _actualizarRegion(true);
}

function _abrirMenu(x, y) {
  _menuEn = { x, y };
  // Se abrió con el puntero encima: cuenta como dentro aunque GTK mande un
  // "salir" al cambiar la región de clic (si no, con el ratón quieto el menú
  // se cerraba solo a los 1,2 s).
  _esc.punteroDentro = true;
  _pintarMenu(null);
  _ui.menu.hidden = false;
  _esc.menuAbierto = true;
  _esc.menuCierraEn = performance.now() + 12000;
  _colocarMenu();
  requestAnimationFrame(() => _ui.menu.classList.add('visible'));
}

function _cerrarMenu() {
  if (!_esc.menuAbierto) return;
  _esc.menuAbierto = false;
  _ui.menu.classList.remove('visible');
  _ui.menu.hidden = true;
  _actualizarRegion(true);
}

function _actualizarInterfaz() {
  if (!_ui.botones) return;
  const ahora = performance.now();
  // Botones: a la vista mientras el puntero está sobre el cuerpo (y un poco después).
  const verBotones = !_esc.arrastrando && !_esc.menuAbierto
    && (_esc.punteroDentro || ahora < _esc.ocultarBotonesEn) && !!_esc.cabezaPx;
  if (verBotones !== _esc.botonesVisibles) {
    _esc.botonesVisibles = verBotones;
    _ui.botones.classList.toggle('esc-oculto', !verBotones);
    _actualizarRegion(true);
  }
  const c = _esc.cabezaPx;
  if (c && verBotones) {
    const bw = _ui.botones.offsetWidth, bh = _ui.botones.offsetHeight;
    const x = clamp(c.x + c.r + 8, 4, window.innerWidth - bw - 4);
    const y = clamp(c.y - bh / 2 + c.r * 0.6, 4, window.innerHeight - bh - 4);
    _ui.botones.style.transform = `translate(${x.toFixed(0)}px, ${y.toFixed(0)}px)`;
  }
  if (_esc.menuAbierto && ahora > _esc.menuCierraEn && !_esc.punteroDentro) _cerrarMenu();

  // Burbuja: reacción > escuchando > pensando.
  let texto = '';
  if (_esc.burbuja && ahora < _esc.burbuja.hasta) texto = _esc.burbuja.texto;
  else if (_esc.ptt === 'escuchando') texto = '🎙 Te escucho…';
  else if (_esc.ptt === 'transcribiendo' || ((_esc.esperando || estado === 'thinking') && !hayVozSonando())) texto = '…';
  if (_ui.burbujaTxt.textContent !== texto && texto) _ui.burbujaTxt.textContent = texto;
  _ui.burbuja.classList.toggle('esc-oculto', !texto);
  if (texto && c) {
    const bw = _ui.burbuja.offsetWidth, bh = _ui.burbuja.offsetHeight;
    const x = clamp(c.x - bw / 2, 4, window.innerWidth - bw - 4);
    const y = Math.max(4, c.y - c.r - bh - 6);
    _ui.burbuja.style.transform = `translate(${x.toFixed(0)}px, ${y.toFixed(0)}px)`;
    _ui.burbuja.style.setProperty('--cola-x', `${clamp(c.x - x, 14, bw - 14).toFixed(0)}px`);
  }
}

// ═══════════════════════════════════════════════════
// ENLACES: Python, WebSocket y la ventana de chat
// ═══════════════════════════════════════════════════
let _caja = null;   // caja de texto del escritorio fijado (web/avatar/overlay_ui.js)

function crearEscritorioUI() {
  _crearInterfazEscritorio();
  _caja = crearCajaTexto(_aPython);

  // VTubing (vtubing.js): en la burbuja, solo los cambios de verdad.
  let vtVisto = vtubingEstado().estado;
  alVtubing(vt => {
    if (_esc.menuAbierto) _pintarMenu(_menuSub);
    if (vt.estado === vtVisto) return;
    if (vt.estado === 'siguiendo') _decir(vt.mensaje !== 'Siguiendo tu cara.' ? vt.mensaje : 'VTubing: te estoy copiando.', 4000);
    else if (vt.estado === 'buscando' && vtVisto !== 'siguiendo') _decir('VTubing: buscando tu cara…', 3000);
    else if (vt.estado === 'error') _decir(`VTubing: ${vt.mensaje}`, 6000);
    else if (vt.estado === 'apagado' && vtVisto !== 'apagado') _decir('Cámara apagada.', 2500);
    vtVisto = vt.estado;
  });

  window.__remPrefs = (seccion, v) => {
    if (seccion === 'avatar') _prefsAvatar = { ..._prefsAvatar, ...v };
    else if (seccion === 'escritorio') _prefsEscritorio = { ..._prefsEscritorio, ...v };
    else if (seccion === 'voz') { if (typeof v.activa === 'boolean') _esc.vozActiva = v.activa; }
    else return;
    if (_esc.menuAbierto) _pintarMenu(_menuSub);
  };

  // Lo que llama escritorio.py (evaluate_javascript).
  window.__remEscritorio = {
    arrastreInicio(x, y) {
      _esc.arrastrando = true;
      _esc.ultima = null;
      _esc.maxTz = _esc.maxVx = 0;
      motor.fijarPivote(x, y);
      _cerrarMenu();
      motor.cara('surprised', Infinity);
      if (Math.random() < 0.35) _decir(_frase('agarre'), 2200, true);
      console.log('[Escritorio] arrastre: inicio');
    },
    // (gx, gy): esquina de la superficie en el escritorio; (vx, vy): su
    // velocidad en px/s, ya suavizada por escritorio.py.
    posicion(gx, gy, vx, vy) {
      _esc.ultima = { x: gx, y: gy, t: performance.now() };
      _esc.vxObj = vx ?? 0;
      _esc.vyObj = vy ?? 0;
    },
    arrastreFin() {
      _esc.arrastrando = false;
      console.log(`[Escritorio] arrastre: inclinación máx ${(_esc.maxTz * 180 / Math.PI).toFixed(1)}° `
                + `con ${_esc.maxVx.toFixed(0)} px/s`);
      const cara = motor.caraActual();
      if (cara?.nombre === 'surprised' && cara.hasta === Infinity) motor.cara('surprised', performance.now() + 700);
      console.log('[Escritorio] arrastre: fin');
    },
    clic(x, y) { _reaccionarClic(x, y); },
    puntero(dentro) { _punteroEncima(dentro); if (!dentro) _caja?.punteroFuera(); },
    cursor(x, y) {
      if (!_esc.cursor || Math.hypot(x - _esc.cursor.x, y - _esc.cursor.y) > 2) _esc.cursorT = performance.now();
      _esc.cursor = { x, y };
    },
    // Fijar en la esquina o soltar (en vivo, lo decide escritorio.py, que ya
    // cambió el tamaño de la superficie): encuadre de medio cuerpo o entero,
    // la caja de texto, y fuera el clip en curso si no cabe.
    fijado(si, aire = 0) {
      si = !!si;
      const cambia = si !== FIJADO || (si && aire !== AIRE_FIJO);
      FIJADO = si;
      AIRE_FIJO = si ? Math.max(0, aire | 0) : 0;
      document.documentElement.style.setProperty('--aire-fijo', `${AIRE_FIJO}px`);
      document.documentElement.classList.toggle('fijado', si);
      if (!si) _caja?.soltar();
      _cerrarMenu();
      if (cambia) {
        motor.alCambiarFijado();
        _esc.regionClave = '';
        _actualizarRegion(true);
        console.log(`[Escritorio] ${si ? 'fijado en la esquina (medio cuerpo, caja de texto)' : 'suelto (cuerpo entero)'}`);
      }
    },
    // Ocultar sin desmapear la capa (ver escritorio.py): no se dibuja nada.
    ocultar(si) {
      _esc.oculto = !!si;
      motor.pausarDibujo(_esc.oculto);
      document.body.style.visibility = si ? 'hidden' : '';
      if (si) _cerrarMenu();
      _esc.regionClave = '';
    },
  };

  // Mensajes del WebSocket que esta página atiende (ver ws.js).
  window.__remChat = {
    onDelta() {},
    onDone() { _esc.esperando = false; _caja?.turnoTerminado(); },
    // Con frase (aviso de Yoru, el servidor ya la dice con voz si puede), la
    // burbuja la enseña a ella; el mensaje técnico queda en el chat.
    onError(mensaje, frase) { _esc.esperando = false; _caja?.turnoTerminado(); _decir(frase || `⚠ ${mensaje}`, 4000); },
    onModoActual(modo) { _esc.modo = modo; if (_esc.menuAbierto) _pintarMenu(_menuSub); },
    onVozActual(activa) { _esc.vozActiva = !!activa; },
    onSistema(texto) { enviarAlChat({ que: 'sistema', texto }); },
    onModeloCargado(ruta, titulo, autor) {
      enviarAlChat({ que: 'modelo_cargado', ruta, titulo, autor });
      if (_esc.menuAbierto) { _pintarMenu(_menuSub); _colocarMenu(); }
    },
    onModelos() { if (_esc.menuAbierto && _menuSub === 'modelos') { _pintarMenu('modelos'); _colocarMenu(); } },
    onModoBaile(on) { enviarAlChat({ que: 'baile', activo: on }); },
    onClipLanzado(archivo) { enviarAlChat({ que: 'clip_lanzado', archivo, etiqueta: motor.etiquetaClip(archivo) }); },
    onPttEstado(est, detalle) {
      _esc.ptt = (est === 'escuchando' || est === 'transcribiendo') ? est : 'idle';
      _caja?.ptt(est);
      if (est === 'ignorado') _decir(`🎙 No te escuché: ${detalle}`, 4000);
    },
    // Veredicto del micrófono: en la burbuja la frase de Yoru (la voz la pone
    // el servidor, con el micrófono ya cerrado) o, sin ella, el mensaje.
    onMicVeredicto(veredicto, mensaje, frase) { if (veredicto !== 'enviar') _decir(frase || mensaje, 4500); },
    onConversacion() {},
    onTranscripcion(texto, ms) {
      _esc.esperando = true;
      _decir(`«${texto}»`, Math.max(1500, ms + 600));
      if (FIJADO) _caja?.transcripcion(texto, ms);
    },
    // Una acción espera confirmación: se contesta en la ventana de chat, que
    // se abre si estaba cerrada (el servidor le reenvía el pedido al conectar).
    onAccionConfirmar(_nombre, _descripcion, frase) {
      _aPython({ tipo: 'accion', accion: 'chat_abrir' });
      _decir(frase || _frase('confirmar'), 4000);   // la voz la pone el servidor
    },
  };

  // Pedidos de la ventana de chat aparte (servidor -> cmd_avatar).
  window.__remCmdAvatar = d => {
    if (d.que === 'estado_get') {
      motor.catalogoListo().then(() => enviarAlChat({ que: 'estado', baile: motor.bailando(), clips: motor.clips(), modelo: MODELO_ACTIVO }));
    } else if (d.que === 'baile') {
      motor.setBaile(!!d.activo);
    } else if (d.que === 'saludar' || d.que === 'gesto') {
      _accionEscritorio(d.que);   // lo mismo que Gesto ▸ del menú
    } else if (d.que === 'clip') {
      const id = motor.resolverClip(String(d.nombre ?? ''));
      if (!id) { enviarAlChat({ que: 'sistema', texto: `No hay ninguna animación "${d.nombre}".` }); return; }
      motor.dispararClip(id, texto => enviarAlChat({ que: 'sistema', texto }));
    }
  };
  console.log('[Escritorio] interfaz lista');
}
if (ES_ESCRITORIO) crearEscritorioUI();
