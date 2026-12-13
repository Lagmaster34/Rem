// web/avatar/ui_ventana.js — la interfaz del modo VENTANA: el avatar ocupa toda
// la ventana y encima solo hay
//   - una barra de iconos arriba a la derecha (IA/Eco, modelo, bailar, voz,
//     elegir la voz, fondo noche/atardecer/auto, historial y borrar),
//   - una burbuja de entrada abajo a la derecha que se abre al pulsarla o al
//     empezar a escribir (con el micrófono dentro),
//   - el historial (Ctrl+H), que es el panel de chat de siempre
//     (crearPanelChat) con otra disposición: reutiliza su lógica entera
//     (comandos "/", micrófono, confirmaciones, historial del modo anterior),
//   - las nubes de diálogo junto a la cabeza: una por oración, cuando EMPIEZA
//     A SONAR su audio (cara.js avisa por window.__remNubes); con la voz
//     apagada, al llegar el texto.
// Script clásico: comparte el ámbito global con el resto de web/avatar/ (ver
// web/avatar/README.md). El modo escritorio no la usa.
"use strict";

const _ICONOS_VT = {
  modelo: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
  bailar: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  vozOn: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
  vozOff: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M22 9l-6 6M16 9l6 6"/>',
  voces: '<circle cx="9" cy="8" r="3.5"/><path d="M3 20c0-3.6 2.7-6 6-6s6 2.4 6 6"/><path d="M16.5 6a4 4 0 0 1 0 5M19.5 3.5a8 8 0 0 1 0 10"/>',
  noche: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  atardecer: '<path d="M3 19h18M6 15.5a6 6 0 0 1 12 0M12 4v3M4.6 8.6l2 2M19.4 8.6l-2 2"/>',
  auto: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  historial: '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 9h8M8 12h5"/>',
  borrar: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  encuadre: '<path d="M12 3v18M3 12h18M12 3 9.5 5.5M12 3l2.5 2.5M12 21l-2.5-2.5M12 21l2.5-2.5M3 12l2.5-2.5M3 12l2.5 2.5M21 12l-2.5-2.5M21 12l-2.5 2.5"/>',
  escribir: '<path d="M4 5h16v11H9l-5 4z"/><circle cx="8.5" cy="10.5" r=".6"/><circle cx="12" cy="10.5" r=".6"/><circle cx="15.5" cy="10.5" r=".6"/>',
};
const _svgVt = nombre => `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${_ICONOS_VT[nombre]}</svg>`;

let _uiVentana = null;   // lo que necesita actualizarUiVentana() cada frame

function crearUiVentana() {
  const nubes = _crearNubes();
  const ctrl = crearPanelChat(anfitrionChat(), { alEnviar: t => { nubes.usuario(t); nubes.pensando(); } });
  const panel = ctrl.panel;
  panel.classList.add('vt-historial');
  panel.setAttribute('aria-label', 'Historial de la conversación');

  // ── Barra de iconos ──
  const barra = document.createElement('div');
  barra.id = 'vt-barra';
  barra.setAttribute('role', 'toolbar');
  barra.innerHTML = `
    <button type="button" class="vt-btn vt-modo" data-tip="Modo IA (pulsa para Eco: repite lo que escribes)"><span>IA</span></button>
    <button type="button" class="vt-btn vt-modo vt-vtubing" data-accion="vtubing" data-tip=""><span>VTubing</span></button>
    <button type="button" class="vt-btn" data-accion="modelo" data-tip="Modelo del avatar">${_svgVt('modelo')}</button>
    <button type="button" class="vt-btn" data-accion="bailar" data-tip="Bailar">${_svgVt('bailar')}</button>
    <button type="button" class="vt-btn" data-accion="voz" data-tip="Silenciar la voz">${_svgVt('vozOn')}</button>
    <button type="button" class="vt-btn" data-accion="voces" data-tip="Elegir la voz" hidden>${_svgVt('voces')}</button>
    <button type="button" class="vt-btn" data-accion="escena" data-tip="Fondo">${_svgVt('auto')}</button>
    <button type="button" class="vt-btn" data-accion="encuadre" data-tip="Lugar y distancia de ${NOMBRE_PERSONAJE}">${_svgVt('encuadre')}</button>
    <span class="vt-sep"></span>
    <button type="button" class="vt-btn" data-accion="historial" data-tip="Historial (Ctrl+H)">${_svgVt('historial')}</button>
    <button type="button" class="vt-btn" data-accion="borrar" data-tip="Borrar la conversación">${_svgVt('borrar')}</button>
    <div id="vt-modelos" class="vt-pop" hidden></div>
    <div id="vt-voces" class="vt-pop" hidden></div>
    <div id="vt-encuadre" class="vt-pop" hidden>
      <div class="vt-enc-titulo">Lugar y distancia</div>
      <label class="vt-enc-fila"><span>Lugar</span><input type="range" data-que="lugar" step="0.01"><b></b></label>
      <div class="vt-enc-extremos"><span>izquierda</span><span>derecha</span></div>
      <label class="vt-enc-fila"><span>Distancia</span><input type="range" data-que="distancia" step="0.05"><b></b></label>
      <div class="vt-enc-extremos"><span>lejos</span><span>cerca</span></div>
      <button type="button" class="vt-enc-reset">Restablecer</button>
    </div>`;
  document.body.appendChild(barra);
  const $ = sel => barra.querySelector(sel);
  const $modo = $('.vt-modo'), $voz = $('[data-accion="voz"]'), $baile = $('[data-accion="bailar"]');
  const $escena = $('[data-accion="escena"]'), $hist = $('[data-accion="historial"]'), $btnModelo = $('[data-accion="modelo"]');
  const $pop = $('#vt-modelos');
  $pop.appendChild(ctrl.listaModelos);   // la lista de siempre (pinta y elige ella)

  const pintarModo = () => {
    const ia = ctrl.modo() === 'ia';
    $modo.firstElementChild.textContent = ia ? 'IA' : 'Eco';
    $modo.dataset.tip = ia ? 'Modo IA (pulsa para Eco: repite lo que escribes)' : 'Modo Eco (pulsa para volver a la IA)';
    $modo.classList.toggle('eco', !ia);
  };
  const pintarVoz = () => {
    const on = ctrl.voz();
    $voz.innerHTML = _svgVt(on ? 'vozOn' : 'vozOff');
    $voz.dataset.tip = on ? 'Silenciar la voz' : 'Activar la voz';
    $voz.classList.toggle('apagado', !on);
  };
  const pintarBaile = on => { $baile.classList.toggle('activo', !!on); $baile.dataset.tip = on ? 'Dejar de bailar' : 'Bailar'; };
  const NOMBRE_ESCENA = { auto: 'automático', noche: 'noche', atardecer: 'atardecer' };
  const pintarEscena = () => {
    const pref = motor.escena.preferida(), ahora = motor.escena.efectiva();
    $escena.innerHTML = _svgVt(pref === 'auto' ? 'auto' : pref);
    $escena.dataset.tip = pref === 'auto' ? `Fondo: automático (ahora ${ahora}; atardecer de ${CONFIG.escena.atardecerDesde} a ${CONFIG.escena.atardecerHasta} h)`
                                          : `Fondo: ${NOMBRE_ESCENA[pref]} (pulsa para cambiar)`;
    document.documentElement.dataset.escena = ahora;
  };
  const cerrarPop = () => { if (!$pop.hidden) { $pop.hidden = true; ctrl.alternarModelos(false); $btnModelo.classList.remove('activo'); } };

  $modo.addEventListener('click', () => ctrl.cambiarModo(ctrl.modo() === 'ia' ? 'eco' : 'ia'));
  $voz.addEventListener('click', () => { ctrl.alternarVoz(); pintarVoz(); });
  $baile.addEventListener('click', () => ctrl.alternarBaile());
  $btnModelo.addEventListener('click', () => {
    const abrir = $pop.hidden;
    if (abrir) abrirVoces(false);   // uno a la vez
    $pop.hidden = !abrir;
    ctrl.alternarModelos(abrir);
    $btnModelo.classList.toggle('activo', abrir);
  });
  $escena.addEventListener('click', () => {
    const orden = ['auto', 'noche', 'atardecer'];
    const sig = orden[(orden.indexOf(motor.escena.preferida()) + 1) % orden.length];
    motor.escena.aplicar({ escena: sig });   // al momento; el servidor lo guarda y lo difunde
    if (_wsAbierto()) _ws.send(JSON.stringify({ tipo: 'prefs_set', seccion: 'apariencia', cambios: { escena: sig } }));
    aviso(`Fondo: ${NOMBRE_ESCENA[sig]}${sig === 'auto' ? ` (ahora ${motor.escena.efectiva()})` : ''}`);
  });
  window.__remEscenaCambio = () => pintarEscena();

  // ── Lugar y distancia (dos barras): se ve en directo al arrastrar y se guarda al
  // soltar, por modelo (ver verEncuadreModelo/pedirEncuadreModelo en ws.js) ──
  const $enc = $('#vt-encuadre'), $btnEnc = $('[data-accion="encuadre"]');
  const $lugar = $enc.querySelector('[data-que="lugar"]'), $dist = $enc.querySelector('[data-que="distancia"]');
  Object.assign($lugar, { min: LUGAR_MIN, max: LUGAR_MAX });
  Object.assign($dist, { min: DISTANCIA_MIN, max: DISTANCIA_MAX });
  const pintarEnc = () => {
    if (document.activeElement !== $lugar) $lugar.value = lugarModelo();
    if (document.activeElement !== $dist) $dist.value = tamanoModelo();
    $lugar.nextElementSibling.textContent = `${Math.round(Number($lugar.value) * 100)} %`;
    $dist.nextElementSibling.textContent = `${Math.round(Number($dist.value) * 100)} %`;
  };
  window.__remEncuadre = pintarEnc;
  const abrirEnc = (abrir = $enc.hidden) => {
    $enc.hidden = !abrir;
    $btnEnc.classList.toggle('activo', abrir);
    if (abrir && !$pop.hidden) $btnModelo.click();   // uno a la vez
    if (abrir) abrirVoces(false);
    if (abrir) pintarEnc();
  };
  window.abrirEncuadreVentana = () => abrirEnc(true);
  document.addEventListener('pointerdown', e => {
    if (!$enc.hidden && !e.target.closest?.('#vt-encuadre, [data-accion="encuadre"], #esc-menu')) abrirEnc(false);
  });
  $btnEnc.addEventListener('click', () => abrirEnc());
  $lugar.addEventListener('input', () => { verEncuadreModelo({ lugar: Number($lugar.value) }); pintarEnc(); });
  $dist.addEventListener('input', () => { verEncuadreModelo({ distancia: Number($dist.value) }); pintarEnc(); });
  $lugar.addEventListener('change', () => { pedirEncuadreModelo({ lugar: Number($lugar.value) }); $lugar.blur(); });
  $dist.addEventListener('change', () => { pedirEncuadreModelo({ distancia: Number($dist.value) }); $dist.blur(); });
  $enc.querySelector('.vt-enc-reset').addEventListener('click', () => {
    verEncuadreModelo({ distancia: 1, lugar: CONFIG.escena.pies.u });
    pedirEncuadreModelo({ distancia: null, lugar: null });
    pintarEnc();
  });
  setInterval(pintarEscena, 30000);

  // ── Elegir la voz: la lista de las voces con sus archivos (prefs_estado), la
  // elegida marcada. Lo mismo que el clic derecho ▸ Voz y el panel ▸ Voz. Si
  // solo hay una voz, el botón no se ve. ──
  const $btnVoces = $('[data-accion="voces"]'), $voces = $('#vt-voces');
  const DESC_VOZ = {
    piper: 'La de siempre: rápida, en tu PC',
    rvc: 'Otra voz sobre la de siempre',
    qwen: 'Español y japonés con la misma voz · tarda un poco más en empezar',
  };
  const pintarVoces = () => {
    $btnVoces.hidden = _vocesLista.length < 2;
    $btnVoces.dataset.tip = `Voz: ${nombreVoz()} (pulsa para elegir otra)`;
    $voces.replaceChildren();
    const titulo = document.createElement('div');
    titulo.className = 'vt-enc-titulo';
    titulo.textContent = `Voz de ${NOMBRE_PERSONAJE}`;
    $voces.appendChild(titulo);
    for (const v of _vocesLista) {
      const actual = v.id === _vozModelo;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'vt-voz-item' + (actual ? ' actual' : '');
      b.setAttribute('aria-pressed', String(actual));
      const nombre = document.createElement('span');
      nombre.textContent = actual ? `✓ ${v.nombre}` : v.nombre;
      const desc = document.createElement('small');
      desc.textContent = v.idioma !== 'ja' ? DESC_VOZ[v.tipo] ?? ''
        : _vozJapones ? 'Habla en japonés · las nubes y el chat, en español'
        : 'Timbre japonés, hablando en español («Hablar en japonés» apagado)';
      b.append(nombre, desc);
      b.addEventListener('click', () => {
        abrirVoces(false);
        if (actual) return;
        elegirVoz(v.id);
        aviso(`Voz: ${v.nombre}${v.tipo === 'qwen' ? ' (la primera frase puede salir con la de siempre mientras se prepara)' : ''}`, 4000);
      });
      $voces.appendChild(b);
    }
    // «Hablar en japonés»: para las voces japonesas (si hay alguna).
    if (_vocesLista.some(v => v.idioma === 'ja')) {
      const fila = document.createElement('label');
      fila.className = 'vt-voz-japones';
      const caja = document.createElement('input');
      caja.type = 'checkbox';
      caja.checked = _vozJapones;
      caja.addEventListener('change', () => {
        _vozJapones = caja.checked;   // al momento; el servidor lo confirma
        if (_wsAbierto()) _ws.send(JSON.stringify({ tipo: 'prefs_set', seccion: 'voz', cambios: { japones: caja.checked } }));
        aviso(caja.checked ? 'Las voces japonesas hablan en japonés (las nubes, en español)'
                           : 'Las voces japonesas hablan en español', 3500);
        pintarVoces();
      });
      const txt = document.createElement('span');
      txt.innerHTML = '<b>Hablar en japonés</b><small>Las voces japonesas dicen en japonés lo que en el chat sale en español. Apagado: hablan en español con la misma voz.</small>';
      fila.append(caja, txt);
      $voces.appendChild(fila);
    }
  };
  function abrirVoces(abrir = $voces.hidden) {
    $voces.hidden = !abrir;
    $btnVoces.classList.toggle('activo', abrir);
    if (!abrir) return;
    if (!$pop.hidden) cerrarPop();   // uno a la vez
    if (!$enc.hidden) abrirEnc(false);
    pintarVoces();
  }
  $btnVoces.addEventListener('click', () => abrirVoces());
  document.addEventListener('pointerdown', e => {
    if (!$voces.hidden && !e.target.closest?.('#vt-voces, [data-accion="voces"]')) abrirVoces(false);
  });

  // ── Historial ──
  const alternarHistorial = (abrir = !panel.classList.contains('abierto')) => {
    panel.classList.toggle('abierto', abrir);
    $hist.classList.toggle('activo', abrir);
    if (abrir) ctrl.mensajes.scrollTop = ctrl.mensajes.scrollHeight;
  };
  $hist.addEventListener('click', () => alternarHistorial());
  $('[data-accion="borrar"]').addEventListener('click', () => { ctrl.borrar(); nubes.vaciar(); aviso('Conversación borrada'); });

  // ── Burbuja de entrada (con el input, el micrófono y la paleta "/" de siempre) ──
  const entrada = document.createElement('div');
  entrada.id = 'vt-entrada';
  entrada.innerHTML = `<button type="button" id="vt-abrir" data-tip="Escribir a ${NOMBRE_PERSONAJE} (o empieza a teclear)" aria-label="Escribir">${_svgVt('escribir')}</button>`;
  entrada.appendChild(ctrl.inputbar);
  document.body.appendChild(entrada);
  const $input = ctrl.input;
  const $mic = ctrl.inputbar.querySelector('#chat-mic');
  $input.placeholder = `Escríbele a ${NOMBRE_PERSONAJE}… (/ para comandos)`;
  const abierta = () => entrada.classList.contains('abierta');
  const abrirEntrada = () => { entrada.classList.add('abierta'); if (!$input.disabled) $input.focus(); };
  const ocupada = () => $mic.classList.contains('grabando') || $mic.classList.contains('transcribiendo');
  const quizasContraer = () => setTimeout(() => {
    if (!entrada.contains(document.activeElement) && !$input.value.trim() && !ocupada()) entrada.classList.remove('abierta');
  }, 150);
  entrada.querySelector('#vt-abrir').addEventListener('click', abrirEntrada);
  $input.addEventListener('blur', quizasContraer);
  new MutationObserver(() => { if (ocupada()) entrada.classList.add('abierta'); else if (document.activeElement !== $input) quizasContraer(); })
    .observe($mic, { attributes: true, attributeFilter: ['class'] });
  // Al terminar el turno el input vuelve a estar habilitado: si la burbuja
  // sigue abierta, el foco vuelve a él para seguir escribiendo.
  new MutationObserver(() => { if (!$input.disabled && abierta()) $input.focus(); })
    .observe($input, { attributes: true, attributeFilter: ['disabled'] });

  // ── Teclado de la ventana ──
  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'h') { e.preventDefault(); alternarHistorial(); return; }
    if (e.key === 'Escape') {
      if (!$pop.hidden) { cerrarPop(); return; }
      if (!$voces.hidden) { abrirVoces(false); return; }
      if (panel.classList.contains('abierto') && document.activeElement !== $input) { alternarHistorial(false); return; }
      if (document.activeElement === $input && !$input.value) { $input.blur(); return; }
      return;
    }
    if (e.target === $input || e.target.closest?.('input, textarea, select')) return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.key.length !== 1 || $input.disabled) return;
    // Cualquier tecla con la ventana enfocada abre la burbuja con esa letra.
    e.preventDefault();
    abrirEntrada();
    $input.value += e.key;
    $input.dispatchEvent(new Event('input'));
  });
  document.addEventListener('pointerdown', e => { if (!$pop.hidden && !e.target.closest?.('#vt-modelos, [data-accion="modelo"]')) cerrarPop(); });

  // ── Aviso breve (el modelo cargado, el modo...) ──
  const $aviso = document.createElement('div');
  $aviso.id = 'vt-aviso';
  $aviso.setAttribute('role', 'status');
  document.body.appendChild($aviso);
  let avisoTimer = null;
  function aviso(texto, ms = 2600) {
    $aviso.textContent = texto;
    $aviso.classList.add('visible');
    clearTimeout(avisoTimer);
    avisoTimer = setTimeout(() => $aviso.classList.remove('visible'), ms);
  }

  // ── VTubing (vtubing.js): el botón enciende/apaga la cámara; encendido se marca ──
  const $vtubing = $('[data-accion="vtubing"]');
  let vtEstadoVisto = 'apagado';
  const pintarVtubing = vt => {
    const on = vt.activo;
    $vtubing.classList.toggle('activo', on);
    $vtubing.classList.toggle('buscando', on && vt.estado !== 'siguiendo');
    $vtubing.dataset.tip = on
      ? `VTubing encendido: ${vt.mensaje || 'la cámara está encendida'} (pulsa para apagar la cámara; clic derecho ▸ «Centrar mi cara» si mira torcida)`
      : vt.estado === 'error' ? `VTubing: ${vt.mensaje} (pulsa para reintentar)`
      : `VTubing: ${NOMBRE_PERSONAJE} copia tu cara con la webcam, como una VTuber (pulsa para encender la cámara)`;
    // Un aviso al cambiar de verdad (no por cada mensaje de luz).
    if (vt.estado !== vtEstadoVisto) {
      if (vt.estado === 'siguiendo') aviso(vt.mensaje && vt.mensaje !== 'Siguiendo tu cara.' ? vt.mensaje : 'VTubing: te estoy copiando', 4000);
      else if (vt.estado === 'buscando' && vtEstadoVisto !== 'siguiendo') aviso('VTubing: buscando tu cara…');
      else if (vt.estado === 'error') aviso(`VTubing: ${vt.mensaje}`, 6000);
      else if (vt.estado === 'apagado' && vtEstadoVisto !== 'apagado') aviso('VTubing apagado: la cámara está apagada');
      vtEstadoVisto = vt.estado;
    }
  };
  $vtubing.addEventListener('click', () => {
    const problema = pedirVtubing('alternar');
    if (problema) aviso(problema, 4500);
  });
  alVtubing(pintarVtubing);
  pintarVtubing(vtubingEstado());

  // ── Mensajes del WebSocket: el panel (historial) y además las nubes ──
  const base = window.__remChat;
  window.__remChat = {
    ...base,
    onDelta(t) { base.onDelta(t); nubes.delta(t, ctrl.voz()); },
    onDone() { base.onDone(); nubes.fin(ctrl.voz()); },
    onError(mensaje, frase) { base.onError(mensaje, frase); nubes.error(mensaje); },
    onModoActual(modo) {
      const cambio = modo !== ctrl.modo();
      base.onModoActual(modo);
      pintarModo();
      if (cambio) { nubes.vaciar(); aviso(`Modo: ${modo === 'ia' ? 'IA' : 'Eco'}`); }
    },
    onVozActual(activa) { base.onVozActual(activa); pintarVoz(); },
    onModoBaile(on) { base.onModoBaile(on); pintarBaile(on); },
    onModeloCargado(ruta, titulo, autor) {
      base.onModeloCargado(ruta, titulo, autor);
      cerrarPop();
      aviso(`Modelo: ${titulo}${autor ? ` — ${autor}` : ''}`);
    },
    onTranscripcion(texto, ms) { base.onTranscripcion(texto, ms); nubes.usuario(texto); nubes.pensando(); },
    onPttEstado(est, detalle) {
      base.onPttEstado(est, detalle);
      if (est === 'ignorado') aviso(`🎙 No te escuché: ${detalle}`, 4000);
    },
    onMicVeredicto(veredicto, mensaje, frase) {
      base.onMicVeredicto(veredicto, mensaje, frase);
      if (veredicto !== 'enviar') aviso(mensaje, 3500);
    },
    onLlmTurno(d) {
      base.onLlmTurno(d);
      if (d?.respaldo) aviso('↺ Respondió el modelo local');
    },
    // Una acción que pide confirmación: el sí/no está en el historial, se abre.
    onAccionConfirmar(nombre, descripcion, frase) { base.onAccionConfirmar(nombre, descripcion, frase); alternarHistorial(true); },
  };
  window.__remNubes = nubes;
  // Al conectar llega la preferencia de voz (prefs_estado): sin esto el panel
  // supondría la voz activa y las nubes esperarían un audio que no va a llegar.
  window.__remPrefs = (seccion, v) => {
    if (seccion === 'voz') pintarVoces();   // la lista y la elegida (también si la cambian en otro sitio)
    if (seccion === 'voz' && typeof v?.activa === 'boolean') window.__remChat.onVozActual(v.activa);
    else if (seccion === 'avatar' && v) aplicarPrefsAvatar(v);   // reacciones a los clics (escritorio_ui.js)
  };

  // Clics sobre el personaje, si su modelo lo pide (motor.clicEnVentana(), la ficha):
  // la misma reacción que en el escritorio (cara, frase, movimiento según dónde,
  // enfado si se insiste). Solo cuenta lo que se ve de él (motor.cajasCuerpo(), la
  // silueta por píxeles), no el cuarto ni la interfaz de encima.
  document.addEventListener('click', e => {
    if (e.button !== 0 || e.target?.tagName !== 'CANVAS' || !motor.clicEnVentana()) return;
    const { cajas } = motor.cajasCuerpo();
    const x = e.clientX, y = e.clientY;
    if (!cajas.some(([cx, cy, w, h]) => x >= cx && x < cx + w && y >= cy && y < cy + h)) return;
    reaccionarClicVentana(x, y, ctrl.voz());
  });

  pintarModo(); pintarVoz(); pintarBaile(motor.bailando()); pintarEscena();
  $input.blur();   // crearPanelChat enfoca el input: la burbuja arranca cerrada
  _uiVentana = { nubes, panel, entrada };
  console.log('[UI] ventana: barra, burbuja de entrada, historial y nubes listos');
}

// ═══════════════════════════════════════════════════
// NUBES DE DIÁLOGO
// ═══════════════════════════════════════════════════
function _crearNubes() {
  const N = CONFIG.nubes;
  const capa = document.createElement('div');
  capa.id = 'vt-nubes';
  document.body.appendChild(capa);
  const capaEntrada = document.createElement('div');
  capaEntrada.id = 'vt-nubes-entrada';   // usuario y errores, junto a la burbuja de entrada
  document.body.appendChild(capaEntrada);

  let lista = [];        // nubes de Yoru junto a la cabeza (la última, la más cercana)
  let turno = { buffer: '', pendientes: [], conAudio: false, enCurso: false, ultimaSinVoz: 0, timerFin: null };

  function crearEl(texto, clase, padre) {
    const el = document.createElement('div');
    el.className = `vt-nube ${clase}`;
    const cuerpo = document.createElement('div');
    cuerpo.className = 'vt-nube-cuerpo';
    cuerpo.textContent = texto;
    el.appendChild(cuerpo);
    padre.appendChild(el);
    return el;
  }
  function desvanecer(n) {
    if (n.saliendo) return;
    n.saliendo = true;
    n.el.classList.add('saliendo');
    setTimeout(() => n.el.remove(), 500);
    lista = lista.filter(x => x !== n);
  }
  let ultimaNubeAudio = null;   // la nube de la última oración que sonó
  function agregar(texto, clase = 'yoru', vidaS = null) {
    texto = String(texto ?? '').trim();
    if (!texto) return null;
    quitarPensando();
    while (lista.filter(n => !n.saliendo).length >= N.max) desvanecer(lista[0]);
    const n = { el: crearEl(texto, clase, capa), y: null, muere: vidaS == null ? Infinity : performance.now() + vidaS * 1000, clase };
    lista.push(n);
    return n;
  }
  function quitarPensando() { for (const n of lista.filter(n => n.clase === 'pensando')) desvanecer(n); }

  // Separa oraciones del texto que va llegando (voz apagada): tras . ! ? … y un espacio.
  function separar(final) {
    const re = /^[\s\S]*?[.!?…]+["»”')\]]*(\s+|$)/;
    let m;
    while ((m = turno.buffer.match(re)) && (m[1] || final) && m[0].trim()) {
      turno.pendientes.push(m[0].trim());
      turno.buffer = turno.buffer.slice(m[0].length);
    }
    if (final && turno.buffer.trim()) { turno.pendientes.push(turno.buffer.trim()); turno.buffer = ''; }
  }
  // Voz apagada (o sin audio): una nube por oración, con un intervalo entre ellas.
  function soltarPendientes() {
    if (!turno.pendientes.length || turno.soltando) return;
    turno.soltando = true;
    const espera = Math.max(0, turno.ultimaSinVoz + N.sinVozIntervaloS * 1000 - performance.now());
    setTimeout(() => {
      turno.soltando = false;
      const o = turno.pendientes.shift();
      if (o) {
        agregar(o, 'yoru', N.permanenciaS + o.length * N.sinVozLecturaSPorCaracter);
        turno.ultimaSinVoz = performance.now();
      }
      soltarPendientes();
    }, espera);
  }

  const api = {
    alSonarAudio(item) {
      if (!item.texto) {
        // Segunda parte de una oración partida (habla.partir_primera): sigue
        // la nube de la primera mientras suene.
        if (ultimaNubeAudio && lista.includes(ultimaNubeAudio) && !ultimaNubeAudio.saliendo) {
          ultimaNubeAudio.muere = Infinity;
          item.nube = ultimaNubeAudio;
        }
        return;
      }
      turno.conAudio = true;
      turno.pendientes = []; turno.buffer = '';   // con audio, el texto lo dice el audio
      item.nube = agregar(item.texto, 'yoru');
      ultimaNubeAudio = item.nube;
    },
    alTerminarAudio(item) {
      if (item.nube) item.nube.muere = performance.now() + N.permanenciaS * 1000;
    },
    delta(fragmento, vozActiva) {
      if (!turno.enCurso) {
        clearTimeout(turno.timerFin);
        turno = { buffer: '', pendientes: [], conAudio: false, enCurso: true, ultimaSinVoz: 0, timerFin: null };
      }
      if (vozActiva) { turno.buffer += fragmento; return; }   // se usa solo si al final no llega audio
      turno.buffer += fragmento;
      separar(false);
      soltarPendientes();
    },
    fin(vozActiva) {
      turno.enCurso = false;
      if (!vozActiva) { separar(true); soltarPendientes(); return; }
      // Con voz: si en 4 s no empezó a sonar nada de este turno (voz sin
      // síntesis, micrófono abierto...), el texto sale en nubes igual.
      turno.timerFin = setTimeout(() => {
        if (turno.conAudio || hayVozSonando()) return;
        separar(true);
        if (turno.pendientes.length) soltarPendientes(); else quitarPensando();
      }, 4000);
    },
    pensando() {
      if (lista.some(n => n.clase === 'pensando' && !n.saliendo)) return;
      agregar('…', 'pensando');
    },
    // Frase de una reacción a un clic (sin voz; con voz la pone alSonarAudio).
    reaccion(texto, ms) { agregar(texto, 'yoru', ms / 1000); },
    usuario(texto) {
      const el = crearEl(texto, 'usuario', capaEntrada);
      setTimeout(() => { el.classList.add('saliendo'); setTimeout(() => el.remove(), 500); }, N.usuarioS * 1000);
    },
    error(mensaje) {
      quitarPensando();
      const el = crearEl(`⚠ ${mensaje}`, 'error', capaEntrada);
      el.setAttribute('role', 'alert');
      setTimeout(() => { el.classList.add('saliendo'); setTimeout(() => el.remove(), 500); }, N.errorS * 1000);
    },
    vaciar() { for (const n of [...lista]) desvanecer(n); turno.pendientes = []; turno.buffer = ''; },

    // Cada frame: caducar y colocar junto a la cabeza.
    actualizar(dt) {
      const ahora = performance.now();
      for (const n of [...lista]) if (ahora > n.muere) desvanecer(n);
      if (!lista.length) return;
      const cab = motor.cabeza();
      if (!cab) return;
      const W = window.innerWidth, H = window.innerHeight;
      // Límites: la barra arriba, el historial (si está abierto) a la derecha.
      const hist = document.querySelector('#chat-panel.abierto');
      const limDer = hist ? hist.getBoundingClientRect().left - 12 : W - 16;
      const arriba = 64, abajo = H - 96;
      const sep = cab.r + N.separacionCaraPx;
      const espacioDer = limDer - (cab.x + sep), espacioIzq = (cab.x - sep) - 16;
      const lado = espacioDer >= Math.min(N.anchoMaxPx, 240) || espacioDer >= espacioIzq ? 'der' : 'izq';
      const ancho = Math.max(140, Math.min(N.anchoMaxPx, lado === 'der' ? espacioDer : espacioIzq));
      // Pila: la más nueva abajo, a la altura de la boca; las viejas suben.
      const vivas = lista.filter(n => !n.saliendo);
      for (const n of lista) n.el.style.maxWidth = `${ancho}px`;
      const altos = vivas.map(n => n.el.offsetHeight + 10);
      const total = altos.reduce((a, b) => a + b, 0);
      let base = clamp(cab.y + cab.r * 0.55, arriba + total, abajo);
      for (let i = vivas.length - 1; i >= 0; i--) {
        const n = vivas[i];
        const yObj = base - altos[i];
        base = yObj;
        n.y = n.y == null ? yObj : lerp(n.y, yObj, 1 - Math.exp(-dt * 12));
        const w = n.el.offsetWidth;
        const x = lado === 'der' ? cab.x + sep : cab.x - sep - w;
        n.el.style.transform = `translate(${Math.round(clamp(x, 8, W - w - 8))}px, ${Math.round(n.y)}px)`;
        n.el.classList.toggle('cola-izq', lado === 'der' && i === vivas.length - 1);
        n.el.classList.toggle('cola-der', lado === 'izq' && i === vivas.length - 1);
      }
    },
  };
  return api;
}


function actualizarUiVentana(dt) {
  _uiVentana?.nubes.actualizar(dt);
}

if (!ES_ESCRITORIO) crearUiVentana();
