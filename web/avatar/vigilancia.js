// web/avatar/vigilancia.js — vigilancia del bucle de dibujo, común a los dos motores.
// Script CLÁSICO común (ver web/avatar/README.md, "Motores del avatar").
//
// Cada motor llama cicloDeFrame(suFrame, siFallaSeguido) en cada requestAnimationFrame:
// el frame va en un try/catch (un error se registra con su pila, como mucho uno por
// segundo, y el bucle sigue; con ERRORES_SEGUIDOS_MAX seguidos se llama a
// siFallaSeguido), y cada 10 s sale el latido "[Bucle] vivo" (+ motor.diagnostico())
// y se le manda latido_pagina a Python (lo mira el vigilante de rem_chat.py). Si
// deja de salir, la página dejó de recibir frames.
"use strict";

const _bucleDiag = { frames: 0, errores: 0, seguidos: 0, ultimoError: 0, latido: performance.now(),
                     ultimoFrame: performance.now(), sinFramesAvisado: false };
const ERRORES_SEGUIDOS_MAX = 30;   // ~0,5 s fallando en cada frame: se descarta la animación
// La cuenta de fps empieza de cero (al volver de estar oculta: el rato oculto no es "pocos fps").
function reiniciarMedidaFrames() {
  _bucleDiag.ultimoFrame = _bucleDiag.latido = performance.now();
  _bucleDiag.frames = 0;
}
function cicloDeFrame(frame, alFallarSeguido) {
  _bucleDiag.frames++;
  _bucleDiag.ultimoFrame = performance.now();
  try {
    frame();
    _bucleDiag.seguidos = 0;
  } catch (e) {
    _bucleDiag.errores++;
    _bucleDiag.seguidos++;
    if (_bucleDiag.ultimoFrame - _bucleDiag.ultimoError > 1000) {
      _bucleDiag.ultimoError = _bucleDiag.ultimoFrame;
      console.error(`[Bucle] error en el frame (${_bucleDiag.errores} en total): ${e?.message ?? e}\n${e?.stack ?? ''}`);
    }
    if (_bucleDiag.seguidos === ERRORES_SEGUIDOS_MAX) alFallarSeguido();
  }
  if (_bucleDiag.ultimoFrame - _bucleDiag.latido >= 10000) {
    const s = (_bucleDiag.ultimoFrame - _bucleDiag.latido) / 1000;
    console.log(`[Bucle] vivo: ${(_bucleDiag.frames / s).toFixed(1)} fps, ${_bucleDiag.errores} errores, `
              + (motor.diagnostico?.() ?? ''));
    _bucleDiag.frames = 0;
    _bucleDiag.latido = _bucleDiag.ultimoFrame;
    _ws?.readyState === WebSocket.OPEN && _ws.send(JSON.stringify({ tipo: 'latido_pagina' }));
  }
}

// Errores fuera del bucle (callbacks, promesas sin catch): al log, con su pila.
window.addEventListener('error', e => console.error(`[Página] error: ${e.message} (${e.filename}:${e.lineno})\n${e.error?.stack ?? ''}`));
window.addEventListener('unhandledrejection', e => console.error(`[Página] promesa rechazada sin catch: ${e.reason?.message ?? e.reason}\n${e.reason?.stack ?? ''}`));

// La página oculta o sin frames (el compositor deja de mandar frame callbacks).
document.addEventListener('visibilitychange', () => console.warn(`[Bucle] visibilidad: ${document.visibilityState}`));
// Un temporizador NO depende de los frames: si salta y el último frame es de
// hace más de 3 s, la página está viva pero no recibe frames (hipótesis b).
// En el modo escritorio además se le avisa a Python (una vez por episodio),
// que intenta desatascar la superficie forzando un redibujado (escritorio.py).
setInterval(() => {
  if (window.motor?.dibujoPausado?.()) {
    // Oculta a propósito (escritorio): sin frames y está bien. No es un "sin frames"
    // (antes salía un aviso cada 3 s en el log mientras estaba oculta) y el latido
    // para Python sale de aquí, que la página sigue viva. La ventana de fps empieza
    // de cero al volver, para que el primer "[Bucle] vivo" no cuente el rato oculto.
    reiniciarMedidaFrames();
    _ws?.readyState === WebSocket.OPEN && _ws.send(JSON.stringify({ tipo: 'latido_pagina' }));
    return;
  }
  const hace = performance.now() - _bucleDiag.ultimoFrame;
  if (hace > 3000) {
    console.warn(`[Bucle] sin frames desde hace ${(hace / 1000).toFixed(1)} s (la página sí está viva: lo dice este temporizador)`);
    if (!_bucleDiag.sinFramesAvisado && !motor.dibujoPausado() && _ws?.readyState === WebSocket.OPEN) {
      _bucleDiag.sinFramesAvisado = true;
      _ws.send(JSON.stringify({ tipo: 'escritorio', datos: { tipo: 'sin_frames', s: Math.round(hace / 1000) } }));
    }
  } else if (_bucleDiag.sinFramesAvisado) {
    _bucleDiag.sinFramesAvisado = false;
    console.warn('[Bucle] vuelven a llegar frames');
  }
}, 3000);
