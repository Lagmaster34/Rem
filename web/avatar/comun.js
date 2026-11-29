// web/avatar/comun.js — estado del avatar y utilidades sin dependencias.
// Script CLÁSICO COMÚN a los dos motores del avatar (3D y Live2D): no usa three
// ni nada del modelo. Comparte el ámbito global con el resto de web/avatar/ (ver
// web/avatar/README.md, "Motores del avatar").
"use strict";

// Estado emocional/de habla del avatar: lo pone el servidor ({estado}), la voz
// (talking al sonar) y el push-to-talk (listening); cada motor lo pinta a su manera.
let estado = 'idle';

const lerp  = (a, b, t) => a + (b - a) * t;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// Reintenta solo los fallos de red (la petición no llegó: el proceso de red de
// WebKit puede caerse justo al arrancar, ver CLAUDE.md), 4 veces con espera
// creciente; un HTTP de error se devuelve tal cual.
async function fetchConReintentos(url, opciones, intentos = 4) {
  for (let i = 1; ; i++) {
    try {
      return await fetch(url, opciones);
    } catch (e) {
      if (i >= intentos) throw e;
      const espera = 500 * 2 ** i;
      console.warn(`[Red] ${url}: ${e.message} (intento ${i}/${intentos}) — reintento en ${espera} ms`);
      await new Promise(r => setTimeout(r, espera));
    }
  }
}
