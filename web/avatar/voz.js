// web/avatar/voz.js — reproducción de la voz (cola de frases), sonidos del micrófono y la línea de tiempo del lipsync.
// Script CLÁSICO COMÚN a los dos motores del avatar (3D y Live2D): no usa three
// ni nada del modelo. Comparte el ámbito global con el resto de web/avatar/ (ver
// web/avatar/README.md, "Motores del avatar").
"use strict";

// La voz suena aquí, en un <audio>, para cualquier motor. Cada motor mueve la
// boca leyendo _calcularEstadoViseme() (qué viseme toca ahora y cuánto) y se
// entera del fin de la cola por motor.alTerminarVoz().

let _audioPlayQueue = [];  // cola FIFO: {url, timeline} — para no solapar frases
let _audioPlaying  = false;
let _timeline       = [];
let _timelineIdx     = 0;

// Un <audio> de HTML en vez de Web Audio API: el audio puede empezar a sonar
// antes de que el usuario interactúe con la página (primera respuesta de Rem
// apenas se abre la ventana), y un AudioContext se queda 'suspended' hasta un
// gesto real — set_media_playback_requires_user_gesture(False) en WebKit2 no
// lo destraba porque esa política es solo para elementos de medios, no para
// la Web Audio API. HTMLMediaElement.play() sí arranca sin gesto en este
// WebView (con WebsitePolicies(autoplay=ALLOW), ver rem_chat.py), así que
// elimina el problema de raíz en vez de trabajar alrededor de él.
const _audioEl = new Audio();
let _audioActivo = false; // true entre 'playing' y 'ended'/'error'

// Le avisa al backend cuándo la cola de audio pasa a tener algo (true, al
// RECIBIR el audio: cierra el hueco entre que el servidor lo despacha y que
// suena) o se vacía (false). El push-to-talk lo usa para no abrir el micrófono
// mientras Rem habla (ver rem_avatar_server, "Push-to-talk"). Solo manda
// cuando cambia el valor.
let _vozReportada = false;
function _reportarVoz(reproduciendo) {
  if (reproduciendo === _vozReportada) return;
  _vozReportada = reproduciendo;
  if (_ws && _ws.readyState === WebSocket.OPEN) {
    _ws.send(JSON.stringify({ tipo: 'voz_estado', reproduciendo }));
  }
}

// El audio que suena ahora ({url, timeline, texto}): la ventana pinta la nube
// de su oración al empezar a sonar y la retira cuando acaba (ui_ventana.js).
let _audioItemActual = null;
function _terminarItemActual() {
  if (_audioItemActual) window.__remNubes?.alTerminarAudio(_audioItemActual);
  _audioItemActual = null;
}

function _avanzarCola() {
  _audioActivo = false;
  _terminarItemActual();
  _timeline = [];
  if (_audioPlayQueue.length > 0) {
    _reproducirSiguienteDeCola();
  } else {
    _audioPlaying = false;
    _reportarVoz(false);
    if (estado === 'talking') estado = 'idle';
    // Cola de voz vacía: es el momento de soltar un clip que gira el cuerpo y
    // quedó esperando a que Rem terminara de hablar (ver _clipEnEspera).
    motor.alTerminarVoz();
  }
}

// Logs de diagnóstico explícitos alrededor de toda la reproducción — el
// volcado de consola de rem_chat.py a rem_chat.log deja verlos en vivo.
_audioEl.addEventListener('playing', () => {
  console.log('[Lipsync] evento "playing" ->', _audioEl.src);
  _audioActivo = true;
  estado = 'talking';
  if (_audioItemActual && !_audioItemActual.sonando) {
    _audioItemActual.sonando = true;
    window.__remNubes?.alSonarAudio(_audioItemActual);
  }
  // Suena de verdad: cierra la medición de latencia del push-to-talk en el
  // servidor (voz_estado se manda antes, al RECIBIR el audio).
  if (_ws && _ws.readyState === WebSocket.OPEN) _ws.send(JSON.stringify({ tipo: 'voz_sonando' }));
});
_audioEl.addEventListener('ended', _avanzarCola);
// MediaError.code: 1=ABORTED 2=NETWORK 3=DECODE 4=SRC_NOT_SUPPORTED.
// code=3 confirmaría que WebKit no puede decodificar el WAV (el sample rate
// lo pone el modelo de Piper — 22050 Hz con la voz de Yoru) — distinto de un NotAllowedError de
// play(), que sería la política de autoplay todavía activa.
const _MEDIA_ERROR_NOMBRES = { 1: 'ABORTED', 2: 'NETWORK', 3: 'DECODE', 4: 'SRC_NOT_SUPPORTED' };
_audioEl.addEventListener('error', () => {
  const err = _audioEl.error;
  console.error('[Lipsync] evento "error" para', _audioEl.src,
    '| code:', err?.code, `(${_MEDIA_ERROR_NOMBRES[err?.code] ?? '?'})`,
    '| message:', err?.message,
    '| readyState:', _audioEl.readyState, '| networkState:', _audioEl.networkState);
  _avanzarCola();
});
// Sonidos cortos del modo conversación (el servidor manda {tipo:'sonido'}):
// dos notas que suben al abrir el micrófono y las mismas al revés al cerrarlo.
// Se generan aquí (WAV en un blob) y suenan en un <audio> aparte: no son voz,
// no pasan por la cola ni por voz_estado. Al acabar se avisa con sonido_fin
// (el servidor espera al de abrir antes de abrir el micrófono).
// Cada nota: seno + 25 % de 2.º armónico, ataque 8 ms, caída exponencial
// (constante = duración/2,2) y 3 ms de cierre para que no chasquee; pico
// −16 dBFS, 22050 Hz. mi5 = 659,3 Hz, si5 = 987,8 Hz.
const _sonidoEl = new Audio();
const _SONIDOS_NOTAS = {
  mic_abre:   [[659.3, 90], [0, 25], [987.8, 140]],
  mic_cierra: [[987.8, 90], [0, 25], [659.3, 140]],
};
const _sonidosUrl = {};
function _wavDeNotas(notas, sr = 22050) {
  const muestras = [];
  for (const [f, ms] of notas) {
    const n = Math.round(sr * ms / 1000), tau = ms / 1000 / 2.2;
    const ataque = 0.008 * sr, cierre = 0.003 * sr;
    for (let i = 0; i < n; i++) {
      if (!f) { muestras.push(0); continue; }
      const t = i / sr;
      let env = i < ataque ? i / ataque : Math.exp(-(t - 0.008) / tau);
      if (n - i < cierre) env *= (n - i) / cierre;
      muestras.push(env * (Math.sin(2 * Math.PI * f * t) + 0.25 * Math.sin(4 * Math.PI * f * t)));
    }
  }
  const pico = Math.max(...muestras.map(Math.abs)) || 1;
  const k = Math.pow(10, -16 / 20) / pico;
  const buf = new ArrayBuffer(44 + muestras.length * 2), v = new DataView(buf);
  const txt = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  txt(0, 'RIFF'); v.setUint32(4, 36 + muestras.length * 2, true); txt(8, 'WAVE');
  txt(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  txt(36, 'data'); v.setUint32(40, muestras.length * 2, true);
  muestras.forEach((m, i) => v.setInt16(44 + i * 2, Math.round(clamp(m * k, -1, 1) * 32767), true));
  return URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
}
let _sonidoId = null;
function _sonidoTerminado() {
  if (_sonidoId === null) return;
  const id = _sonidoId;
  _sonidoId = null;
  if (_ws && _ws.readyState === WebSocket.OPEN) _ws.send(JSON.stringify({ tipo: 'sonido_fin', id }));
}
_sonidoEl.addEventListener('ended', _sonidoTerminado);
_sonidoEl.addEventListener('error', _sonidoTerminado);
function tocarSonido(nombre, id) {
  const notas = _SONIDOS_NOTAS[nombre];
  if (!notas) { console.warn('[Sonido] desconocido:', nombre); _sonidoId = id; _sonidoTerminado(); return; }
  _sonidoTerminado();   // uno anterior a medias: ya no se espera
  _sonidosUrl[nombre] ??= _wavDeNotas(notas);
  _sonidoId = id;
  console.log('[Sonido]', nombre);
  _sonidoEl.src = _sonidosUrl[nombre];
  _sonidoEl.play().catch(e => { console.warn('[Sonido] play() rechazado:', e?.name, e?.message); _sonidoTerminado(); });
}

_audioEl.addEventListener('stalled', () => {
  console.warn('[Lipsync] evento "stalled" para', _audioEl.src,
    '| readyState:', _audioEl.readyState, '| networkState:', _audioEl.networkState);
});

// Encola audio+timeline recibidos por WS; reproduce en orden, nunca solapa frases.
function encolarAudio(url, timeline, texto = '') {
  _reportarVoz(true);
  _audioPlayQueue.push({ url, timeline, texto });
  if (!_audioPlaying) _reproducirSiguienteDeCola();
}

function _reproducirSiguienteDeCola() {
  const siguiente = _audioPlayQueue.shift();
  if (!siguiente) { _audioPlaying = false; return; }
  _audioPlaying = true;
  _audioItemActual = siguiente;

  _timeline    = siguiente.timeline || [];
  _timelineIdx = 0;
  _audioEl.src = siguiente.url;

  console.log('[Lipsync] llamando a play() para', siguiente.url);
  const promesa = _audioEl.play();
  if (promesa?.then) {
    promesa
      .then(() => console.log('[Lipsync] play() resuelto (promesa) para', siguiente.url))
      .catch(err => console.error('[Lipsync] play() rechazado para', siguiente.url,
        '- name:', err?.name, '| message:', err?.message));
  }
}

// Viseme activo según la línea de tiempo del audio que suena: {actual, siguiente,
// alpha}, o null si no hay voz sonando.
function _calcularEstadoViseme() {
  if (!_audioActivo || _timeline.length === 0) return null;
  // audio.currentTime ya es la posición dentro del archivo actual — no hace
  // falta llevar un start time aparte como con Web Audio API. A 60fps sobra
  // de precisión para el lipsync.
  const t = _audioEl.currentTime;

  while (_timelineIdx < _timeline.length - 1 && _timeline[_timelineIdx + 1].t <= t) _timelineIdx++;

  const actual    = _timeline[_timelineIdx];
  const siguiente = _timeline[_timelineIdx + 1] ?? actual;

  let alpha = 0;
  if (siguiente !== actual) {
    const span = siguiente.t - actual.t;
    alpha = span > 0 ? clamp((t - actual.t) / span, 0, 1) : 1;
  }
  return { actual, siguiente, alpha };
}

// ¿Hay voz sonando o por sonar? (cola, audio en curso o estado talking)
function hayVozSonando() {
  return _audioActivo || _audioPlaying || _audioPlayQueue.length > 0 || estado === 'talking';
}
