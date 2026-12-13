// web/avatar/ws.js — WebSocket con el servidor (rem_avatar_server.py). Común a los
// dos motores: lo que es del avatar va por motor.* (ver motor_vrm.js).
// Parte del script del avatar que antes vivía entero dentro de web/rem_avatar.html
// (un solo <script type="module">). Es un script CLÁSICO, no un módulo: todas
// las partes comparten el ámbito global (los let/const/function de nivel
// superior de una se ven desde las demás), igual que cuando eran secciones del
// mismo módulo. Se cargan en orden desde web/rem_avatar.html; three/three-vrm los
// publica antes web/avatar/dependencias.mjs. Ver web/avatar/README.md.
"use strict";

// ═══════════════════════════════════════════════════
// WEBSOCKET — con límite de reintentos
// ═══════════════════════════════════════════════════
let _wsRetries = 0;
let _ws = null;
let _modelosLista = [];   // modelos_lista del servidor: los VRM y los Live2D, cada uno con su motor
let _vocesLista = [];     // voces con sus archivos ([{id, nombre}], de prefs_estado): Yoru, Megumin…
let _vozModelo = null;    // la voz elegida (preferencia voz.modelo)
let _vozJapones = true;   // «Hablar en japonés» de las voces japonesas (voz.japones)

// Elegir la voz que habla (menús del clic derecho): se guarda en preferencias y
// la siguiente frase ya sale con ella.
function elegirVoz(id) {
  if (id && id !== _vozModelo && _ws?.readyState === WebSocket.OPEN)
    _ws.send(JSON.stringify({ tipo: 'prefs_set', seccion: 'voz', cambios: { modelo: id } }));
}
function nombreVoz(id = _vozModelo) { return _vocesLista.find(v => v.id === id)?.nombre ?? id ?? '—'; }

(function conectar() {
  if (_wsRetries >= CONFIG.ws.maxRetries) {
    console.warn('[WS] Máximo de reintentos alcanzado, deteniendo reconexión');
    return;
  }
  _ws = new WebSocket(`ws://localhost:${CONFIG.ws.port}`);
  _ws.onopen = () => {
    console.log('[WS] conectado');
    // Rol para el servidor: solo los avatares cuentan como destinatarios del
    // estado/audio (ver ROLES_WS en rem_avatar_server.py).
    _ws.send(JSON.stringify({ tipo: 'hola', rol: 'avatar' }));
    // Preferencias del panel (repertorio de animaciones): llegan en prefs_estado.
    _ws.send(JSON.stringify({ tipo: 'prefs_get' }));
    _ws.send(JSON.stringify({ tipo: 'modelos_get' }));
    // Los gestos que el chat puede pedir (herramienta hacer_gesto del servidor).
    const ws = _ws;
    motor.catalogoListo().then(() => {
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ tipo: 'gestos_avatar', gestos: motor.gestosChat() }));
    });
    _wsRetries = 0;
  };
  _ws.onmessage = e => {
    try {
      const d = JSON.parse(e.data);
      if (d.tipo === 'rastreo') {
        recibirRastreo(d.d);   // VTubing: una pose de la cara (~30 por segundo)
      } else if (d.tipo === 'vtubing_estado') {
        recibirVtubingEstado(d);
      } else if (d.tipo === 'audio') {
        console.log('[Lipsync] mensaje de audio recibido, url=', d.url, '| eventos de timeline:', d.timeline?.length);
        encolarAudio(d.url, d.timeline, typeof d.texto === 'string' ? d.texto : '');
      } else if (d.tipo === 'chat_delta') {
        window.__remChat?.onDelta(d.texto ?? '');
      } else if (d.tipo === 'chat_done') {
        window.__remChat?.onDone();
      } else if (d.tipo === 'llm_turno') {
        window.__remChat?.onLlmTurno?.(d);
      } else if (d.tipo === 'modo_actual') {
        window.__remChat?.onModoActual(d.modo);
      } else if (d.tipo === 'historial') {
        // La conversación del modo anterior (cambio ventana <-> escritorio).
        window.__remChat?.onHistorial?.(Array.isArray(d.mensajes) ? d.mensajes : []);
      } else if (d.tipo === 'error') {
        window.__remChat?.onError(d.mensaje ?? 'error desconocido', String(d.frase ?? ''));
      } else if (d.tipo === 'prefs_estado') {
        _vocesLista = Array.isArray(d.voces) ? d.voces : [];
        for (const [sec, v] of Object.entries(d.prefs ?? {})) aplicarPrefsGenerales(sec, v);
        motor.prefsAnim(d.prefs?.animaciones);
        if (d.prefs?.modelo) aplicarPrefsModelo(d.prefs.modelo);
      } else if (d.tipo === 'prefs_actualizadas') {
        aplicarPrefsGenerales(d.seccion, d.prefs);
        if (d.seccion === 'animaciones') motor.prefsAnim(d.prefs);
        if (d.seccion === 'modelo' && d.prefs) aplicarPrefsModelo(d.prefs);
      } else if (d.tipo === 'prefs_error') {
        if (d.seccion === 'modelo') window.__remChat?.onSistema?.(`⚠ ${d.mensaje}`);
      } else if (d.tipo === 'modelos_lista') {
        _modelosLista = Array.isArray(d.modelos) ? d.modelos.filter(m => !m.error) : [];
        window.__remChat?.onModelos?.();
      } else if (d.tipo === 'emocion') {
        motor.emocion(String(d.emocion ?? ''));
      } else if (d.tipo === 'debug_clip') {
        motor.clipDebug(String(d.nombre ?? ''));
      } else if (d.tipo === 'gesto') {
        // El chat pidió un gesto (herramienta hacer_gesto).
        console.log(`[Gesto] del chat: ${d.id} -> ${motor.hacerGesto(String(d.id ?? '')) ? 'hecho' : 'no se pudo'}`);
      } else if (d.tipo === 'ptt_estado') {
        // Escuchando: estado local 'listening' (pose atenta; corta el baile).
        if (d.estado === 'escuchando' || d.estado === 'transcribiendo') { if (estado === 'idle') estado = 'listening'; }
        else if (estado === 'listening') estado = 'idle';
        window.__remChat?.onPttEstado?.(d.estado, d.motivo || d.nota || '');
      } else if (d.tipo === 'mic_veredicto') {
        window.__remChat?.onMicVeredicto?.(String(d.veredicto ?? ''), String(d.mensaje ?? ''), String(d.frase ?? ''));
      } else if (d.tipo === 'conversacion') {
        window.__remChat?.onConversacion?.(!!d.activa, String(d.motivo ?? ''));
      } else if (d.tipo === 'ptt_transcripcion') {
        window.__remChat?.onTranscripcion?.(String(d.texto ?? ''), d.ms ?? 1000);
      } else if (d.tipo === 'accion_confirmar') {
        window.__remChat?.onAccionConfirmar?.(String(d.nombre ?? ''), String(d.descripcion ?? ''), String(d.frase ?? ''));
      } else if (d.tipo === 'sonido') {
        tocarSonido(String(d.nombre ?? ''), String(d.id ?? ''));
      } else if (d.tipo === 'voz_actual') {
        window.__remChat?.onVozActual?.(d.activa);
      } else if (d.tipo === 'cmd_avatar') {
        // De la ventana de chat aparte (modo escritorio), vía el servidor.
        window.__remCmdAvatar?.(d);
      } else if (d.tipo === 'info_avatar') {
        // Para la ventana de chat; la página del avatar no lo usa.
      } else if (d.estado) {
        estado = d.estado;
      }
    } catch (err) {
      console.warn('[WS] JSON inválido:', err);
    }
  };
  _ws.onclose = () => {
    _wsRetries++;
    setTimeout(conectar, CONFIG.ws.retryDelay);
  };
  _ws.onerror = e => console.warn('[WS] Error de conexión:', e.type);
})();

window.setEstado = s => { estado = s; };

// Preferencias que valen en cualquier modo (tema, volumen); las del avatar de
// escritorio las recoge escritorio_ui.js por window.__remPrefs.
// Distancia de cada modelo en el modo ventana (preferencia avatar.tamanos, {ruta: factor}:
// 1 = la de siempre, 2 = el doble de cerca). Los dos motores la leen al encuadrar
// (tamanoModelo() y piesEscena()). La cambian el menú del clic derecho («Distancia ▸») y
// el panel (pestaña Avatar).
// Y su lugar de izquierda a derecha (avatar.lugares, {ruta: u}: dónde pisa, en fracción
// del ancho de la imagen del cuarto; sin valor, el de CONFIG.escena.pies).
// (Los límites, DISTANCIA_MIN... están en config.js: ui_ventana.js se carga antes que este archivo.)
let _tamanosModelo = {};
let _lugaresModelo = {};
function tamanoModelo() { return _tamanosModelo[MODELO_ACTIVO] ?? 1; }
function lugarModelo() { return _lugaresModelo[MODELO_ACTIVO] ?? CONFIG.escena.pies.u; }
// Dónde pisa en la imagen de la ventana ({u, v}), con la distancia elegida: más cerca
// = pies más abajo (y más grande, eso lo pone cada motor con tamanoModelo()). El lugar
// es directamente la u de los pies (se mueve de lado sin cambiar de distancia).
function piesEscena() {
  const E = CONFIG.escena, f = tamanoModelo(), H = E.horizonte ?? { u: 0.5, v: 0.44 };
  return { u: lugarModelo(), v: H.v + (E.pies.v - H.v) * f };
}
// Cambio en directo (mientras se arrastra una barra): solo en esta página, sin guardar.
function verEncuadreModelo({ distancia, lugar } = {}) {
  if (distancia != null) _tamanosModelo = { ..._tamanosModelo, [MODELO_ACTIVO]: clamp(distancia, DISTANCIA_MIN, DISTANCIA_MAX) };
  if (lugar != null) _lugaresModelo = { ..._lugaresModelo, [MODELO_ACTIVO]: clamp(lugar, LUGAR_MIN, LUGAR_MAX) };
  motor.reencuadrar();
}
// Guardar (al soltar la barra, o un botón): el servidor lo difunde y lo recuerda por
// modelo. null = volver al de siempre.
function pedirEncuadreModelo({ distancia, lugar } = {}) {
  const cambios = {};
  const poner = (mapa, valor, porDefecto, min, max) => {
    const m = { ...mapa };
    if (valor === null) delete m[MODELO_ACTIVO];
    else {
      const v = Math.round(clamp(valor, min, max) * 100) / 100;
      if (Math.abs(v - porDefecto) < 0.001) delete m[MODELO_ACTIVO]; else m[MODELO_ACTIVO] = v;
    }
    return m;
  };
  if (distancia !== undefined) cambios.tamanos = poner(_tamanosModelo, distancia, 1, DISTANCIA_MIN, DISTANCIA_MAX);
  if (lugar !== undefined) cambios.lugares = poner(_lugaresModelo, lugar, CONFIG.escena.pies.u, LUGAR_MIN, LUGAR_MAX);
  if (_ws?.readyState === WebSocket.OPEN) _ws.send(JSON.stringify({ tipo: 'prefs_set', seccion: 'avatar', cambios }));
}
function pedirTamanoModelo(factor) { pedirEncuadreModelo({ distancia: factor }); }

function aplicarPrefsGenerales(seccion, valores) {
  if (!valores) return;
  if (seccion === 'avatar' && (valores.tamanos || valores.lugares)) {
    const antes = `${tamanoModelo()} ${lugarModelo()}`;
    if (valores.tamanos) _tamanosModelo = valores.tamanos;
    if (valores.lugares) _lugaresModelo = valores.lugares;
    if (`${tamanoModelo()} ${lugarModelo()}` !== antes) {
      console.log(`[Encuadre] ${MODELO_ACTIVO}: distancia ${Math.round(tamanoModelo() * 100)} %, lugar ${lugarModelo().toFixed(2)}`);
      motor.reencuadrar();
      window.__remEncuadre?.();   // la tarjeta de la ventana repinta sus barras
    }
  }
  if (seccion === 'apariencia' && valores.tema) document.documentElement.dataset.tema = valores.tema;
  if (seccion === 'apariencia') motor.escena?.aplicar(valores);
  if (seccion === 'voz' && typeof valores.volumen === 'number') _audioEl.volume = _sonidoEl.volume = clamp(valores.volumen, 0, 1);
  if (seccion === 'voz' && typeof valores.modelo === 'string') _vozModelo = valores.modelo;
  if (seccion === 'voz' && typeof valores.japones === 'boolean') _vozJapones = valores.japones;
  window.__remPrefs?.(seccion, valores);
}

// Sección modelo ({vrm, motor, live2d}). El motor se elige al cargar la página
// (web/rem_avatar.html carga sus scripts según ?motor=): si las preferencias piden
// el otro, se recarga con ese motor y su modelo; si no, el motor aplica el cambio.
function aplicarPrefsModelo(p) {
  const pedido = p.motor === 'live2d' ? 'live2d' : 'vrm';
  if (p.motor && pedido !== motor.tipo) {
    const q = new URLSearchParams(location.search);
    q.set('motor', pedido);
    const modelo = pedido === 'live2d' ? p.live2d : p.vrm;
    if (modelo) q.set('modelo', modelo);
    console.log(`[Motor] ${motor.tipo} -> ${pedido} (${modelo}): se recarga la página`);
    location.replace(`${location.pathname}?${q}`);
    return;
  }
  motor.prefsModelo(p);
}

// La página del avatar le cuenta algo a la(s) ventana(s) de chat aparte.
function enviarAlChat(info) {
  if (_ws && _ws.readyState === WebSocket.OPEN) _ws.send(JSON.stringify({ tipo: 'del_avatar', info }));
}
