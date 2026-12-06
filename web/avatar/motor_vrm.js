// web/avatar/motor_vrm.js — el MOTOR 3D (VRM) visto desde el resto de la página.
// Script CLÁSICO del motor 3D (comparte el ámbito global, ver web/avatar/README.md).
//
// La interfaz y la voz son comunes a los dos motores (3D y Live2D) y solo le
// hablan al avatar por window.motor. Este archivo es ese contrato para el 3D:
// cada método es una envoltura delgada sobre el código de siempre (escena.js,
// modelo.js, cara.js, clips.js, director.js, escritorio_vrm.js). El motor Live2D
// tiene que ofrecer los MISMOS métodos con el mismo significado.
//
// Contrato (px = píxeles de la página/superficie, origen arriba a la izquierda):
//   tipo                      'vrm' | 'live2d'
//   visible()                 hay modelo cargado y a la vista
//   cabeza()                  {x, y, r} centro de la cara y un radio que la cubre, o null (nubes de la ventana)
//   cajasCuerpo()             {cajas: [[x, y, w, h], ...], cabeza: {x, y, r} | null} (región de clic del escritorio)
//   fijarPivote(x, y)         punto agarrado: la inclinación del arrastre gira alrededor de él
//   pausarDibujo(si)          escritorio oculto: no dibujar (y al volver, un frame en el acto)
//   dibujoPausado()           ¿está pausado? (vigilancia.js no avisa «sin frames» entonces)
//   diagnostico()             texto para el latido «[Bucle] vivo» (vigilancia.js)
//   alCambiarFijado()         se fijó/soltó en la esquina (FIJADO ya cambió): reencuadrar
//   reencuadrar()             cambió el tamaño del modelo en la ventana (tamanoModelo() de ws.js)
//   emocion(nombre)           emoción de una respuesta (happy|sad|angry|surprised|embarrassed|unimpressed|
//                             confused|excited|love, ver chat_sesion.EMOCIONES): cara + animación
//   cara(nombre, hasta)       solo la cara, hasta performance.now() = hasta (Infinity = hasta que se cambie)
//   caraActual()              {nombre, hasta} o null
//   bailando() / setBaile(on) modo baile
//   saludar() / gestoAlAzar() gestos del menú
//   gestosChat()              [{id, etiqueta}]: los gestos que el chat puede pedir (herramienta hacer_gesto)
//   hacerGesto(id)            hace uno de esos; true si arrancó
//   toque(x, y, nivel)        clic en el avatar (escritorio), ya con su cara y su frase puestas:
//                             el movimiento del sitio tocado; nivel leve|molesta|enojada
//   clicEnVentana()           ¿reacciona a los clics también en el modo ventana? (la ficha lo pide)
//   reaccionesClic()          cómo reacciona a los clics este modelo, por nivel (leve|molesta|enojada|enojo):
//                             {caras: [emociones], frases: clave de frases_escritorio.json, prob, ms}, o null
//   catalogoListo()           promesa: ya se sabe qué animaciones hay
//   clips()                   animaciones disponibles para la paleta /animaciones y el chat
//   resolverClip(nombre)      id de una animación a partir de un nombre, o null
//   etiquetaClip(id)          nombre legible de una animación
//   dispararClip(id, avisar)  animación pedida a mano; avisar(texto) cuenta qué pasó
//   clipDebug(nombre)         animación por nombre (debug_clip del servidor)
//   prefsAnim(p)              preferencias de la sección animaciones del panel
//   prefsModelo(p)            sección modelo de las preferencias ({vrm, motor, live2d}); ws.js ya
//                             recargó la página si p.motor no es este motor
//   alTerminarVoz()           la cola de voz se vació (voz.js)
//   escena.preferida() / escena.efectiva() / escena.aplicar(p)   fondo pintado de la ventana
//   rastreoSoportado          ¿sabe copiar la cara de la webcam (VTubing, vtubing.js)? (el 3D aún no)
//   rastreo(d)                una pose de la cara ({ax, ay, az, ojoL, ojoR, ex, ey, cejaL, cejaR, boca,
//                             forma, embudo, x, y}, ver yoru/camara/rastreo.py), o null: se perdió o se apagó
//
// Cada frame el bucle del motor va dentro de cicloDeFrame() (vigilancia.js) y llama, en modo escritorio: actualizarEscritorioFisica(dt),
// su propio aplicar (aquí aplicarEscritorioVrm), actualizarEscritorioInterfaz(); y en
// ventana: actualizarUiVentana(dt). Lee del común: estado, _esc, _prefsAvatar,
// _calcularEstadoViseme(), hayVozSonando().
"use strict";

// Dispara un clip a mano. Regla: los que giran el cuerpo (giraCuerpo, ver
// catalogo.json, medido) sacan al avatar de cámara, así que mientras haya voz
// sonando NO se disparan — quedan en espera y salen al vaciarse la cola de
// audio. Los demás salen al momento, aunque esté hablando.
// `avisar(texto)`: dónde contarlo (burbuja de sistema del chat que lo pidió).
function dispararClipManual(archivo, avisar) {
  const etiqueta = etiquetaClip(archivo);
  if (clipGiraCuerpo(archivo) && hayVozSonando()) {
    ponerClipEnEspera(archivo);   // reemplaza al anterior; solo se guarda uno
    avisar(`⏳ ${etiqueta} — en espera: gira el cuerpo y ${NOMBRE_PERSONAJE} está hablando`);
    return;
  }
  // El disparo manual corre el temporizador de gestos espontáneos, para que
  // no se encadene uno automático encima del que se acaba de pedir.
  _gestoTimer = _sortearIntervaloGesto();
  window.dispararClipDebug(archivo);   // MISMA función que el handler WS debug_clip
  avisar(`▶ ${etiqueta}`);
}

// Centro de la cara en px de la ventana y un radio que la cubre (cabeza + pelo).
const _vCab = new THREE.Vector3(), _vCab2 = new THREE.Vector3();
function _cabezaEnPantalla() {
  const head = vrm?.humanoid?.getRawBoneNode('head');
  if (!head || !vrm.scene.visible) return null;
  const esc = _modeloAlturaCruda / 1.3;   // ~1 en un modelo de 1,3 m
  head.getWorldPosition(_vCab);
  _vCab.y += 0.07 * esc;
  _vCab2.copy(_vCab); _vCab2.x += 0.16 * esc;   // la cara y algo de pelo
  _vCab.project(camera); _vCab2.project(camera);
  const W = window.innerWidth, H = window.innerHeight;
  const x = (_vCab.x + 1) / 2 * W, y = (1 - _vCab.y) / 2 * H;
  return { x, y, r: Math.abs((_vCab2.x + 1) / 2 * W - x) };
}

const GESTO_CHAT_ESPERA_MS = 20000;

window.motor = {
  tipo: 'vrm',
  visible: () => !!vrm && vrm.scene.visible,
  cabeza: () => _cabezaEnPantalla(),
  cajasCuerpo: () => _cajasCuerpo(),
  fijarPivote: (x, y) => _fijarPivote(x, y),
  pausarDibujo(si) {
    _renderPausado = si;   // oculto: bucle.js para el bucle entero en el frame siguiente
    if (!si) { renderer.render(scene, camera); reanudarBucle(); }
  },
  dibujoPausado: () => _renderPausado,
  diagnostico: () => `clip ${_accionActual?._clip?.name ?? _accionActual?.getClip?.().name ?? 'ninguno'} (peso ${(_clipPeso ?? 0).toFixed(2)})`,
  reencuadrar() { if (vrm) recalcularEncuadre(); },
  alCambiarFijado() {
    aplicarMedidaEncuadre();
    cortarClipQueNoCabe();
  },
  emocion: nombre => recibirEmocion(nombre),
  cara(nombre, hasta) { _emocion = { nombre, hasta }; },
  caraActual: () => _emocion,
  bailando: () => _modoBaile,
  setBaile: on => setModoBaile(on),
  saludar() { if (_catalogo && !_bailando) _dispararSaludo(); },
  gestoAlAzar() { if (_catalogo && !_bailando) _dispararIdleVrma(); },
  // Para el chat, solo unos pocos: el catálogo entero (189 clips) no cabe en una herramienta.
  gestosChat: () => [{ id: 'saludar', etiqueta: 'Saludar' }, { id: 'bailar', etiqueta: 'Bailar' }],
  // El chat lo pide en mitad de su turno (la tool se ejecuta antes de que hable), y el
  // director cancela un saludo en cuanto el estado no es idle: se espera a que termine
  // de hablar (como mucho GESTO_CHAT_ESPERA_MS) y entonces se hace.
  hacerGesto(id) {
    if (!_catalogo || !['saludar', 'bailar'].includes(id)) return false;
    const hacer = () => {
      if (id === 'bailar') setModoBaile(true);
      else if (!_bailando) _dispararSaludo();
    };
    const desde = performance.now();
    const intentar = () => {
      if ((estado === 'idle' && !hayVozSonando()) || performance.now() - desde > GESTO_CHAT_ESPERA_MS) hacer();
      else setTimeout(intentar, 200);
    };
    intentar();
    return true;
  },
  toque() {},   // el 3D reacciona con el vaivén y la cara (escritorio_ui.js) y el clip de la emoción
  clicEnVentana: () => false,
  reaccionesClic: () => null,
  catalogoListo: () => _catalogoListo,
  clips: () => clipsDisponibles(),
  resolverClip: nombre => resolverClip(nombre),
  etiquetaClip: id => etiquetaClip(id),
  dispararClip: (id, avisar) => dispararClipManual(id, avisar),
  clipDebug: nombre => window.dispararClipDebug(nombre),
  prefsAnim: p => aplicarPrefsAnim(p),
  prefsModelo(p) { if (p?.vrm) cambiarModelo(p.vrm); },
  alTerminarVoz: () => _intentarLanzarClipEnEspera(),
  rastreoSoportado: false,
  rastreo() {},
  escena: {
    preferida: () => _ESC.escena,
    efectiva: () => escenaEfectiva(),
    aplicar: p => aplicarPrefsEscena(p),
  },
};
