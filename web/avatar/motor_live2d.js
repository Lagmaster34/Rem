// web/avatar/motor_live2d.js — el MOTOR Live2D (pixi.js + pixi-live2d-display).
// Script CLÁSICO del motor Live2D (ver web/avatar/README.md, "Motores del avatar").
// Cumple el mismo contrato window.motor que el 3D (está escrito en la cabecera de
// motor_vrm.js); la interfaz, el chat y la voz son los mismos.
//
// El modelo es el de ?modelo= (un .model3.json de models/live2d/<carpeta>/, o un
// .koro.bin: una marioneta del mismo tipo que anima koro.js, el motor propio, con la
// misma cara que un modelo de pixi-live2d-display; ver koro.js). Su
// ficha, si existe, es models/live2d/<carpeta>/yoru.json (solo local, como el modelo):
//   { "titulo": "Mao", "reposo": "Idle",
//     "figura": {"x":..,"y":..,"w":..,"h":..}, "cara": {"x":..,"y":..,"r":..},
//     "corte": 0.5, "ventana": {"escala": 1},
//     "boca": {"abre": 1, "forma": 1, "vocal": 1, "abrir": "ParamMouthOpenY",
//              "formaId": "ParamMouthForm", "vocales": {"aa": "ParamA", ...}},
//     "emociones": {"happy": "exp_02", "sad": ["a", "b"], "angry": "parametros",
//                   "surprised": {"expresion": "x", "parametros": true}},
//     "movimientos": {"hablar": "SpeakNormal", "hablarPorEmocion": {"happy": ["SpeakHappy"]},
//                     "escuchar": "Listening", "saludo": "Yes",
//                     "toques": {"cabeza": "Tap", "cuerpo": ":mtn_02", "molesta": "No"},
//                     "baile": "Music",   (grupo que repite mientras está en modo baile)
//     "clicVentana": true,   (reacciona a los clics también en el modo ventana)
//     "reacciones": {"leve": {"caras": ["embarrassed", "love"], "frases": "leveCarinosa", "prob": 0.8, "ms": 2600},
//                    "molesta": {...}, "enojada": {...}, "enojo": {"frases": "..."}, "enojoAntes": 1}   (ver escritorio_ui.js)
//                     "etiquetas": {":special_01": "Magia"}} }   (nombre de cada gesto en el menú)
// Todo es opcional: la figura (lo que se dibuja en reposo) y la cara (los vértices
// que se mueven al cerrar los ojos) se MIDEN al cargar; figura/cara de la ficha, en
// px del lienzo original del modelo, pisan lo medido; corte = dónde corta el medio
// cuerpo del escritorio fijado (fracción del alto de la figura, desde arriba).
//
// La boca sale del timeline de visemas de Piper, como en el 3D (F3, ver "BOCA").
// Las emociones van con una ficha por modelo (F4, ver "EMOCIONES"), y los movimientos
// (hablar, escuchar, gestos, toques) también (F5, ver "MOVIMIENTOS").
"use strict";

const _l2d = {
  app: null, modelo: null, cuerpo: null, listo: false,
  carpeta: MODELO_ACTIVO.replace(/^models\/live2d\//, '').split('/')[0],
  ficha: {},
  figura: null,          // {x, y, w, h} en px del lienzo original del modelo (en reposo)
  cara: null,            // {x, y, r} idem
  carasMedida: false,    // la cara salió de los ojos (si no, es una estimación)
  param: {},             // ids resueltos: ojoI, ojoD, cuerpoZ
  parpadeoPropio: false,
  parp: { t: 3, fase: 'espera', v: 1, doble: false },
  pivote: null,          // {x, y} px de pantalla del punto agarrado
  emocion: null,         // {nombre, hasta}: la emoción viva (hasta null = mientras hable)
  // Emociones: qué hace cada una ({expr: [nombres] | null, param: bool}), la que está
  // puesta, y el peso de la cara por parámetros de cada una (0..1, con fundido).
  emo: { como: {}, puesta: null, expr: null, peso: {}, ids: {} },
  dbgParams: {},         // depuración (clipDebug "param:"): {id: valor} fijados
  // Movimientos: referencias {grupo, indice|undefined} resueltas al cargar, los gestos
  // del menú y de /animaciones, y qué está haciendo el cuerpo ahora.
  mov: { reposo: null, hablar: null, hablarPorEmocion: {}, escuchar: null, saludo: null, toques: {},
         baile: null, bailando: false, gestos: [], modo: 'reposo', grupoModo: null, finHablaT: 0 },
  koro: /\.koro\.bin$/i.test(MODELO_ACTIVO),
  gestoExpr: null,        // {hasta}: un gesto de expresión puesto (ver _l2dLanzarGesto)
  listoPromesa: null, alListo: null,
  pausado: false,
  ratonVentana: null, ratonT: -1e9,   // para la mirada en la ventana
  mira: { x: 0, y: 0 },
  // Boca: ids resueltos (abrir, forma, vocales {aa: id...}), multiplicadores, los
  // valores suavizados que se escriben, el peso de la voz (0 = la boca del modelo,
  // 1 = la del timeline) y unas cifras por frase para el log.
  boca: { abrir: null, forma: null, vocales: {}, k: null, v: { abre: 0, forma: 0 }, voc: {}, peso: 0,
          frase: null },
  // VTubing (ver "VTUBING"): la última pose y cuándo llegó, el peso (0 = el modelo a lo
  // suyo, 1 = copia la cara), los valores suavizados y los ids que mueve.
  vt: { d: null, t: -1e9, peso: 0, v: null, ids: {}, soltar: false, fija: null },
};

// ═══════════════════════════════════════════════════
// LIENZO Y CARGA
// ═══════════════════════════════════════════════════
(function crearLienzoL2d() {
  const lienzo = document.createElement('canvas');
  lienzo.id = 'l2d-lienzo';
  lienzo.style.cssText = 'position:fixed; inset:0; width:100vw; height:100vh; z-index:1;';
  document.body.appendChild(lienzo);
  _l2d.app = new PIXI.Application({
    view: lienzo, resizeTo: window, backgroundAlpha: 0, antialias: true,
    resolution: Math.min(window.devicePixelRatio || 1, CONFIG.render.pixelRatioMax ?? 1),
  });
  _l2d.cuerpo = new PIXI.Container();
  _l2d.app.stage.addChild(_l2d.cuerpo);
  const gl = _l2d.app.renderer.gl;
  let core = '?';
  try { const v = Live2DCubismCore.Version.csmGetVersion(); core = `${v >>> 24}.${(v >> 16) & 0xff}.${v & 0xffff}`; } catch {}
  console.log(`[Live2D] motor: pixi ${PIXI.VERSION}, ${_l2d.koro ? 'koro (propio)' : `Cubism Core ${core}`}, `
    + `${gl instanceof WebGL2RenderingContext ? 'WebGL2' : 'WebGL1'}, stencil ${gl.getContextAttributes()?.stencil ? 'sí' : 'no'}`);
  _l2d.app.ticker.add(() => cicloDeFrame(_l2dFrame, _l2dDescartar));
})();

async function _l2dFicha() {
  const url = '/' + MODELO_ACTIVO.replace(/[^/]+$/, 'yoru.json');
  try {
    const r = await fetchConReintentos(url, { cache: 'no-cache' });
    if (!r.ok) return {};
    const f = await r.json();
    console.log(`[Live2D] ficha ${url}: ${Object.keys(f).join(', ')}`);
    return f;
  } catch (e) {
    console.warn(`[Live2D] ficha ${url} ilegible: ${e.message}`);
    return {};
  }
}

// Como _cargarVRM (modelo.js): el proceso de red de WebKit puede caerse justo al
// arrancar, así que se reintenta con espera creciente.
async function _l2dCargar(intento = 1) {
  const url = '/' + MODELO_ACTIVO.replace(/^\/+/, '');
  try {
    _l2d.ficha = await _l2dFicha();
    const t0 = performance.now();
    const m = _l2d.koro
      ? await Koro.desdePixi(url, { ticker: _l2d.app.ticker, ficha: _l2d.ficha })
      : await PIXI.live2d.Live2DModel.from(url, { autoHitTest: false, autoFocus: false, ticker: _l2d.app.ticker });
    _l2d.modelo = m;
    m.visible = false;   // hasta el primer encuadre (sin un frame mal colocado)
    _l2d.cuerpo.addChild(m);
    _l2dPreparar(m, Math.round(performance.now() - t0));
  } catch (e) {
    console.error(`[Live2D] error al cargar ${url} (intento ${intento}/5): ${e?.message ?? e}`);
    if (intento < 5) setTimeout(() => _l2dCargar(intento + 1), Math.min(500 * 2 ** intento, 5000));
    else console.error('[Live2D] no se pudo cargar el modelo: me rindo');
  }
}

// ═══════════════════════════════════════════════════
// PREPARAR: parámetros, medidas, reposo, parpadeo
// ═══════════════════════════════════════════════════
function _l2dTieneParam(id) {
  return !!id && _l2d.modelo.internalModel.coreModel._model.parameters.ids.includes(id);
}
function _l2dPrimerParam(...ids) { return ids.find(_l2dTieneParam) ?? null; }

function _l2dPreparar(m, ms) {
  const im = m.internalModel, json = im.settings.json ?? {};
  const grupoOjos = (json.Groups ?? []).find(g => g.Name === 'EyeBlink')?.Ids ?? [];
  _l2d.param.ojoI = grupoOjos.find(_l2dTieneParam) ?? _l2dPrimerParam('ParamEyeLOpen', 'PARAM_EYE_L_OPEN');
  _l2d.param.ojoD = grupoOjos.slice(1).find(_l2dTieneParam) ?? _l2dPrimerParam('ParamEyeROpen', 'PARAM_EYE_R_OPEN');
  _l2d.param.cuerpoZ = _l2dPrimerParam('ParamBodyAngleZ', 'PARAM_BODY_ANGLE_Z');
  // Sin grupo EyeBlink la librería no parpadea: lo hace el motor.
  _l2d.parpadeoPropio = !im.eyeBlink && !!(_l2d.param.ojoI || _l2d.param.ojoD);

  // Reposo: la ficha, el grupo "Idle" o el primero que lo parezca (cyrene: "Tick3").
  const grupos = Object.keys(json.FileReferences?.Motions ?? {});
  const reposo = _l2d.ficha.reposo ?? (grupos.includes('Idle') ? 'Idle'
                 : grupos.find(g => /idle|tick|reposo|rest/i.test(g)) ?? null);
  if (reposo) im.motionManager.groups.idle = reposo;

  _l2dMedir();
  const boca = _l2dPrepararBoca(json);
  const emociones = _l2dPrepararEmociones();
  _l2d.mov.reposo = reposo;
  const movimientos = _l2dPrepararMovimientos(json);
  const vtubing = _l2dPrepararVt();
  im.on('beforeModelUpdate', _l2dAntesDeActualizar);
  _l2d.listo = true;
  _l2dEncuadrar();
  m.visible = true;
  const f = _l2d.figura, c = _l2d.cara;
  const expr = (im.motionManager.expressionManager?.definitions ?? []).length;
  console.log(`[Live2D] OK | ${_l2d.carpeta} en ${ms} ms | figura ${f.w.toFixed(0)}x${f.h.toFixed(0)} px `
    + `| cara (${c.x.toFixed(0)}, ${c.y.toFixed(0)}) r=${c.r.toFixed(0)} ${_l2d.carasMedida ? 'medida por los ojos' : 'estimada'} `
    + `| parpadeo ${_l2d.parpadeoPropio ? 'propio' : im.eyeBlink ? 'del modelo' : 'ninguno'} `
    + `| boca ${boca} | emociones ${emociones} | movimientos ${movimientos} | VTubing ${vtubing} | reposo ${reposo ?? '—'} | ${expr} expresiones | grupos: ${grupos.join(', ') || '—'}`);
  // Para que el panel y el chat sepan qué hay (mismo aviso que modelo_cargado del 3D).
  window.__remChat?.onModeloCargado?.(MODELO_ACTIVO, _l2d.ficha.titulo ?? _l2d.carpeta, '');
  _l2d.alListo();
  // Como el 3D al abrir: un saludo, si el modelo tiene con qué.
  if (_l2d.mov.saludo) setTimeout(() => _l2dGesto(_l2d.mov.saludo, 'saludo al abrir'), 600);
}

// Recorre los drawables visibles: fn(indice, vertices en px del lienzo del modelo).
function _l2dDrawablesVisibles(fn) {
  const im = _l2d.modelo.internalModel, core = im.coreModel;
  const n = core.getDrawableCount();
  for (let i = 0; i < n; i++) {
    if (core.getDrawableOpacity(i) < 0.05) continue;
    if (typeof core.getDrawableDynamicFlagIsVisible === 'function' && !core.getDrawableDynamicFlagIsVisible(i)) continue;
    fn(i, im.getDrawableVertices(i));
  }
}

// La figura: caja de todo lo visible en reposo. La cara: los vértices que se mueven
// al pasar los ojos de abiertos a cerrados (sin dibujar; se restauran los parámetros).
function _l2dMedir() {
  const im = _l2d.modelo.internalModel, core = im.coreModel, F = _l2d.ficha;
  core.update();
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  _l2dDrawablesVisibles((_i, v) => {
    for (let k = 0; k < v.length; k += 2) {
      if (v[k] < x0) x0 = v[k]; if (v[k] > x1) x1 = v[k];
      if (v[k + 1] < y0) y0 = v[k + 1]; if (v[k + 1] > y1) y1 = v[k + 1];
    }
  });
  if (!isFinite(x0)) { x0 = 0; y0 = 0; x1 = im.originalWidth; y1 = im.originalHeight; }
  _l2d.figura = F.figura ?? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };

  const ojos = [_l2d.param.ojoI, _l2d.param.ojoD].filter(Boolean);
  let cara = null;
  if (ojos.length) {
    const foto = abiertos => {
      ojos.forEach(id => core.setParameterValueById(id, abiertos ? 1 : 0));
      core.update();
      const r = new Map();
      _l2dDrawablesVisibles((i, v) => r.set(i, v));
      return r;
    };
    core.saveParameters();
    const A = foto(true), B = foto(false);
    core.loadParameters();
    core.update();
    const umbral = Math.max(1, _l2d.figura.h * 0.002);
    let sx = 0, sy = 0, n = 0, mx0 = Infinity, mx1 = -Infinity;
    for (const [i, va] of A) {
      const vb = B.get(i);
      if (!vb || vb.length !== va.length) continue;
      for (let k = 0; k < va.length; k += 2) {
        if (Math.hypot(va[k] - vb[k], va[k + 1] - vb[k + 1]) < umbral) continue;
        sx += va[k]; sy += va[k + 1]; n++;
        if (va[k] < mx0) mx0 = va[k]; if (va[k] > mx1) mx1 = va[k];
      }
    }
    if (n >= 4 && mx1 > mx0) {
      const C = CONFIG.live2d.cara, ancho = mx1 - mx0;
      cara = { x: sx / n, y: sy / n - C.subirPorOjos * ancho, r: C.radioPorOjos * ancho };
      _l2d.carasMedida = true;
    }
  }
  // Sin ojos medibles: arriba de la figura, centrada.
  _l2d.cara = F.cara ?? cara ?? { x: _l2d.figura.x + _l2d.figura.w / 2, y: _l2d.figura.y + _l2d.figura.h * 0.16, r: _l2d.figura.w * 0.18 };
}

// ═══════════════════════════════════════════════════
// BOCA: el timeline de visemas de Piper (F3)
// ═══════════════════════════════════════════════════
// El timeline es el mismo que mueve el 3D ({t, viseme, apertura, viseme_vrm,
// peso_vrm}, de yoru/voz/lipsync.py) y _calcularEstadoViseme() (voz.js, común) dice
// cada frame qué evento toca y cuánto se mezcla con el siguiente.
const _L2D_VOCALES = { aa: ['ParamA', 'PARAM_A'], ih: ['ParamI', 'PARAM_I'], ou: ['ParamU', 'PARAM_U'],
                       ee: ['ParamE', 'PARAM_E'], oh: ['ParamO', 'PARAM_O'] };

// Resuelve qué parámetros mueve la boca. Devuelve un texto para el log de carga.
function _l2dPrepararBoca(json) {
  const B = _l2d.ficha.boca ?? {}, b = _l2d.boca, C = CONFIG.live2d.boca;
  const valido = id => (_l2dTieneParam(id) ? id : null);
  for (const [k, ids] of Object.entries(_L2D_VOCALES)) {
    const id = B.vocales ? valido(B.vocales[k]) : _l2dPrimerParam(...ids);
    if (id) b.vocales[k] = id;
  }
  // Con menos de tres vocales no es un modelo «de vocales» (un ParamA suelto puede ser otra cosa).
  if (!B.vocales && Object.keys(b.vocales).length < 3) b.vocales = {};
  const vocalIds = new Set(Object.values(b.vocales));
  const lipSync = ((json.Groups ?? []).find(g => g.Name === 'LipSync')?.Ids ?? []).filter(_l2dTieneParam);
  // Con vocales, la apertura ya la dan ellas: abrir solo si la ficha lo pide.
  b.abrir = B.abrir !== undefined ? valido(B.abrir)
    : vocalIds.size ? null
    : lipSync.find(id => !vocalIds.has(id)) ?? _l2dPrimerParam('ParamMouthOpenY', 'PARAM_MOUTH_OPEN_Y');
  b.forma = B.formaId !== undefined ? valido(B.formaId) : _l2dPrimerParam('ParamMouthForm', 'PARAM_MOUTH_FORM');
  b.k = { abre: B.abre ?? C.abre, forma: B.forma ?? C.forma, vocal: B.vocal ?? C.vocal };
  for (const k of Object.keys(b.vocales)) b.voc[k] = 0;
  const partes = [];
  if (vocalIds.size) partes.push(`vocales ${Object.entries(b.vocales).map(([k, id]) => `${k}=${id}`).join(' ')}`);
  if (b.abrir) partes.push(`abrir ${b.abrir}`);
  if (b.forma) partes.push(`forma ${b.forma}`);
  return partes.join(' + ') || 'ninguna (el modelo no tiene parámetros de boca conocidos)';
}

// Cada frame: los objetivos del timeline, suavizados.
function _l2dBoca(dt) {
  const b = _l2d.boca, C = CONFIG.live2d.boca;
  const est = _calcularEstadoViseme();
  let abre = 0, forma = 0;
  const voc = {};
  for (const k of Object.keys(b.vocales)) voc[k] = 0;
  if (est) {
    const sumar = (ev, p) => {
      if (p <= 0) return;
      // p/b/m y el silencio cierran la boca del todo (en el 3D, el visema pp no mueve nada).
      const cerrada = ev.viseme === 'vrc.v_pp' || ev.viseme === 'vrc.v_sil';
      abre += (cerrada ? 0 : ev.apertura ?? 0) * p;
      forma += (C.formaPorVisema[ev.viseme] ?? 0) * p;
      if (ev.viseme_vrm && ev.viseme_vrm in voc) voc[ev.viseme_vrm] += (ev.peso_vrm ?? 0) * p;
    };
    // Cada fonema mantiene su forma y solo pasa al siguiente en el último tramo
    // (transicion, fracción de su duración): repartido en toda la duración, la boca
    // nunca llegaba a cerrarse en una m ni en una coma.
    const al = clamp((est.alpha - (1 - C.transicion)) / C.transicion, 0, 1);
    sumar(est.actual, 1 - al);
    if (est.siguiente !== est.actual) sumar(est.siguiente, al);
  }
  const a = 1 - Math.exp(-dt * C.suavizado);
  b.v.abre += (clamp(abre * b.k.abre, 0, 1) - b.v.abre) * a;
  b.v.forma += (forma * b.k.forma - b.v.forma) * a;
  for (const k in voc) b.voc[k] += (clamp(voc[k] * b.k.vocal, 0, 1) - b.voc[k]) * a;
  const objetivoPeso = est ? 1 : 0;
  b.peso = objetivoPeso > b.peso ? Math.min(1, b.peso + dt / C.fundidoS) : Math.max(0, b.peso - dt / C.fundidoS);

  // Cifras por frase (de que suena a que se calla), para el log.
  if (est) {
    const f = b.frase ??= { t: 0, n: 0, suma: 0, max: 0, cerrada: 0 };
    const v = b.abrir || !Object.keys(b.voc).length ? b.v.abre : Math.max(0, ...Object.values(b.voc));
    f.t += dt; f.n++; f.suma += v; f.max = Math.max(f.max, v);
    if (v < 0.05) f.cerrada++;
  } else if (b.frase && b.peso === 0) {
    const f = b.frase;
    console.log(`[Live2D] boca: ${f.t.toFixed(1)} s de voz, apertura media ${(f.suma / f.n).toFixed(2)}, `
      + `máx ${f.max.toFixed(2)}, cerrada el ${Math.round(100 * f.cerrada / f.n)} % de los frames`);
    b.frase = null;
  }
}

// Dentro de beforeModelUpdate: lo que ya puso el modelo (movimiento, expresión) se
// mezcla con la voz según b.peso. La forma se SUMA a la del modelo (si la expresión
// sonríe, sigue sonriendo al hablar); abrir y las vocales se reemplazan.
function _l2dEscribirBoca(core) {
  const b = _l2d.boca, w = b.peso;
  if (w <= 0) return;
  const mezclar = (id, v) => core.setParameterValueById(id, core.getParameterValueById(id) * (1 - w) + v * w);
  if (b.abrir) mezclar(b.abrir, b.v.abre);
  for (const k in b.vocales) mezclar(b.vocales[k], b.voc[k]);
  if (b.forma) core.setParameterValueById(b.forma, clamp(core.getParameterValueById(b.forma) + b.v.forma * w, -1, 1));
}

// ═══════════════════════════════════════════════════
// EMOCIONES: una ficha por modelo (F4)
// ═══════════════════════════════════════════════════
// Idea de Open-LLM-VTuber (su emotionMap: emoción -> expresión del modelo), escrita
// aquí desde cero. Cada modelo trae sus expresiones con nombres propios (exp_01,
// "Happy", "开心眼"...), así que la ficha dice cuál es cada emoción; sin ficha, se
// busca por el nombre (CONFIG.live2d.emociones.nombres) y, si no hay ninguna, la cara
// por parámetros (cejas, ojos, boca, rubor) que sirve para cualquier modelo.
const _L2D_EMOCIONES = ['happy', 'sad', 'angry', 'surprised', 'embarrassed', 'unimpressed', 'confused', 'excited', 'love'];

function _l2dPrepararEmociones() {
  const E = CONFIG.live2d.emociones, e = _l2d.emo, F = _l2d.ficha.emociones ?? {};
  const em = _l2d.modelo.internalModel.motionManager.expressionManager;
  const defs = (em?.definitions ?? []).map(d => d.Name ?? d.name).filter(Boolean);
  const existe = n => defs.includes(n);
  const norm = n => n.toLowerCase().replace(/[\s_\-.]/g, '');
  for (const [pieza, ids] of Object.entries(E.ids)) e.ids[pieza] = ids.filter(_l2dTieneParam);
  const hayCaraParam = ['ojoSonrisa', 'bocaForma', 'cejaY'].some(k => e.ids[k].length);
  const partes = [];
  for (const nombre of _L2D_EMOCIONES) {
    let v = F[nombre], de = 'ficha';
    let como = null;
    if (v === null) como = { expr: null, param: false };
    else if (v === 'parametros') como = { expr: null, param: true };
    else if (typeof v === 'string' || Array.isArray(v)) como = { expr: [].concat(v), param: false };
    else if (v && typeof v === 'object') como = { expr: v.expresion ? [].concat(v.expresion) : null, param: !!v.parametros };
    if (como?.expr) {
      const faltan = como.expr.filter(n => !existe(n));
      if (faltan.length) console.warn(`[Live2D] ficha: la expresión ${faltan.join(', ')} (${nombre}) no existe en el modelo`);
      como.expr = como.expr.filter(existe);
      if (!como.expr.length) como.expr = null;
    }
    if (!como) {
      // Por el nombre: de las que contienen una palabra clave, la de nombre más corto
      // ("Happy" antes que "HappyBlush").
      const claves = E.nombres[nombre].map(norm);
      const cand = defs.filter(d => claves.some(c => norm(d).includes(c))).sort((a, b) => a.length - b.length);
      de = cand.length ? 'nombre' : 'parámetros';
      como = cand.length ? { expr: [cand[0]], param: false } : { expr: null, param: true };
    }
    if (como.param && !hayCaraParam) como.param = false;
    e.como[nombre] = como;
    e.peso[nombre] = 0;
    const que = [como.expr?.join('|'), como.param && 'parámetros'].filter(Boolean).join(' + ') || 'nada';
    partes.push(`${nombre}=${que}${v !== undefined ? ' (ficha)' : de === 'nombre' ? ' (por nombre)' : ''}`);
  }
  return partes.join(' ');
}

// La expresión del modelo: ponerla, o volver a la neutra. Al volver, la librería no
// olvida cuál era (currentExpression) y pedir esa misma otra vez no haría nada.
function _l2dExpresion(nombre) {
  const em = _l2d.modelo.internalModel.motionManager.expressionManager;
  if (!em || _l2d.emo.expr === nombre) return;
  _l2d.emo.expr = nombre;
  if (nombre) {
    em.setExpression(nombre).then(ok => { if (!ok && _l2d.emo.expr === nombre) console.warn(`[Live2D] la expresión ${nombre} no se pudo poner`); });
  } else {
    em.reserveExpressionIndex = -1;
    em.resetExpression();
    em.currentExpression = em.defaultExpression;
  }
}

// Cada frame: cuándo se acaba la emoción viva y qué cara toca.
function _l2dEmociones(dt) {
  const E = CONFIG.live2d.emociones, e = _l2d.emo, ahora = performance.now();
  const emo = _l2d.emocion;
  if (emo) {
    if (emo.hasta == null) {
      if (!hayVozSonando() && estado !== 'thinking') emo.hasta = ahora + E.trasHablarS * 1000;
    } else if (ahora > emo.hasta) {
      console.log(`[Live2D] emoción ${emo.nombre} terminó`);
      _l2d.emocion = null;
    }
  }
  // Un gesto de expresión (gafas, ojos de estrella...) se queda su rato, salvo que
  // llegue una emoción; al acabar, puesta = undefined obliga a reponer la cara.
  const g = _l2d.gestoExpr;
  if (g && (ahora > g.hasta || _l2d.emocion)) { _l2d.gestoExpr = null; e.puesta = undefined; }
  const nombre = _l2d.emocion?.nombre ?? null;
  const como = nombre ? e.como[nombre] : null;
  if (!_l2d.gestoExpr && nombre !== e.puesta) {
    e.puesta = nombre;
    const lista = como?.expr;
    _l2dExpresion(lista ? lista[Math.floor(Math.random() * lista.length)] : null);
  }
  const paso = dt / E.fundidoS;
  for (const n of _L2D_EMOCIONES) {
    const objetivo = n === nombre && como?.param ? 1 : 0;
    e.peso[n] = objetivo > e.peso[n] ? Math.min(1, e.peso[n] + paso) : Math.max(0, e.peso[n] - paso);
  }
}

// Dentro de beforeModelUpdate, antes que la boca: la cara por parámetros, sumada a lo
// que puso el modelo (ojoAbre multiplica, para que el parpadeo siga cerrando del todo).
function _l2dEscribirCara(core) {
  const E = CONFIG.live2d.emociones, e = _l2d.emo;
  for (const n of _L2D_EMOCIONES) {
    const w = e.peso[n];
    if (w <= 0) continue;
    for (const [pieza, v] of Object.entries(E.caras[n])) {
      for (const id of e.ids[pieza] ?? []) {
        if (pieza === 'ojoAbre') core.setParameterValueById(id, core.getParameterValueById(id) * (1 + (v - 1) * w));
        else core.addParameterValueById(id, v * w);
      }
    }
  }
}

// ═══════════════════════════════════════════════════
// MOVIMIENTOS: hablar, escuchar, gestos y toques (F5)
// ═══════════════════════════════════════════════════
// Cada modelo trae sus movimientos en grupos con nombres propios (SpeakHappy, Tap,
// "动作#6"...). La ficha dice cuál es cuál; sin ficha, se adivina por el nombre del grupo
// (CONFIG.live2d.movimientos.patrones). La librería reproduce cada movimiento UNA vez
// (no respeta la marca de bucle) y, al acabar, vuelve sola al grupo de reposo.
const _L2D_FORZAR = 3;   // PIXI.live2d.MotionPriority.FORCE: entra fundiéndose sobre el que haya

function _l2dDefsMov() { return _l2d.modelo.internalModel.motionManager.definitions ?? {}; }
function _l2dNombreMov(def) {
  return def.Name ?? def.name ?? String(def.File ?? def.file ?? '').split('/').pop().replace(/\.motion3\.json$/i, '');
}

// "Grupo" | "Grupo:Nombre" (o una lista de esas: una al azar cada vez) -> [{grupo, indice}].
function _l2dRefsMov(valor, origen) {
  const defs = _l2dDefsMov(), refs = [];
  for (const v of [].concat(valor ?? [])) {
    if (typeof v !== 'string') continue;
    const c = v.lastIndexOf(':');
    const grupo = v in defs || c < 0 ? v : v.slice(0, c);
    const nombre = v in defs || c < 0 ? null : v.slice(c + 1);
    if (!(grupo in defs)) { console.warn(`[Live2D] ${origen}: el grupo de movimientos "${grupo}" no existe`); continue; }
    const indice = nombre == null ? undefined : defs[grupo].findIndex(d => _l2dNombreMov(d) === nombre);
    if (indice === -1) { console.warn(`[Live2D] ${origen}: no hay movimiento "${nombre}" en "${grupo}"`); continue; }
    refs.push({ grupo, indice });
  }
  return refs.length ? refs : null;
}

function _l2dEtiquetaMov(grupo, def, solo) {
  const E = CONFIG.live2d.movimientos.etiquetas;
  const nombre = solo ? grupo || _l2dNombreMov(def) : _l2dNombreMov(def);
  const clave = nombre.toLowerCase().replace(/[\s_\-~.#\d]+/g, '');
  return E[clave] ?? nombre;
}

function _l2dPrepararMovimientos(json) {
  const P = CONFIG.live2d.movimientos.patrones, mv = _l2d.mov, F = _l2d.ficha.movimientos ?? {};
  const defs = _l2dDefsMov(), grupos = Object.keys(defs);
  const expresiones = (_l2d.modelo.internalModel.motionManager.expressionManager?.definitions ?? [])
    .map(d => d.Name ?? d.name);
  const buscar = re => { const g = grupos.find(n => n !== mv.reposo && re.test(n)); return g != null ? [{ grupo: g }] : null; };
  const de = (clave, auto) => (F[clave] !== undefined ? _l2dRefsMov(F[clave], `ficha ${clave}`) : auto);
  mv.hablar = de('hablar', buscar(P.hablar));
  for (const emo of new Set([...Object.keys(P.hablarPorEmocion), ...Object.keys(F.hablarPorEmocion ?? {})])) {
    const f = F.hablarPorEmocion?.[emo], re = P.hablarPorEmocion[emo];
    mv.hablarPorEmocion[emo] = f !== undefined ? _l2dRefsMov(f, `ficha hablarPorEmocion.${emo}`) : re ? buscar(re) : null;
  }
  mv.escuchar = de('escuchar', buscar(P.escuchar));
  // Gestos: todo movimiento que no sea de reposo, hablar ni escuchar, uno por uno.
  const usados = new Set([mv.reposo, ...[mv.hablar, mv.escuchar, ...Object.values(mv.hablarPorEmocion)]
    .flatMap(r => (r ?? []).map(x => x.grupo))]);
  mv.gestos = [];
  for (const g of grupos) {
    if (usados.has(g)) continue;
    const solo = defs[g].length === 1;
    defs[g].forEach((d, i) => {
      const id = solo ? g : `${g}:${_l2dNombreMov(d)}`, etiqueta = _l2dEtiquetaMov(g, d, solo);
      if (d.File ?? d.file) {
        // Un grupo puede repetir un movimiento (para que salga más a menudo): un gesto.
        if (!mv.gestos.some(x => x.id === id)) mv.gestos.push({ id, ref: { grupo: g, indice: i }, etiqueta });
        return;
      }
      // Sin archivo: entradas del formato extendido del visor que solo ponen una
      // expresión (cyrene: gafas de sol, ojos de estrella...). Un gesto de expresión,
      // una vez por expresión; las que no ponen ninguna se descartan.
      const ex = d.Expression;
      if (ex && expresiones.includes(ex) && !mv.gestos.some(x => x.expresion === ex)) {
        mv.gestos.push({ id, expresion: ex, etiqueta });
      }
    });
  }
  for (const g of mv.gestos) if (F.etiquetas?.[g.id]) g.etiqueta = F.etiquetas[g.id];
  const gestoQue = re => { const x = mv.gestos.find(x => x.ref && re.test(x.id)); return x ? [x.ref] : null; };
  mv.saludo = de('saludo', gestoQue(P.saludo));
  const T = F.toques ?? {};
  mv.toques = {
    cabeza: T.cabeza !== undefined ? _l2dRefsMov(T.cabeza, 'ficha toques.cabeza') : buscar(P.tocarCabeza),
    cuerpo: T.cuerpo !== undefined ? _l2dRefsMov(T.cuerpo, 'ficha toques.cuerpo') : buscar(P.tocarCuerpo),
    molesta: T.molesta !== undefined ? _l2dRefsMov(T.molesta, 'ficha toques.molesta') : null,
  };
  mv.baile = F.baile !== undefined ? _l2dRefsMov(F.baile, 'ficha baile') : null;
  const txt = r => (r ? r.map(x => x.grupo + (x.indice != null ? ':' + _l2dNombreMov(defs[x.grupo][x.indice]) : '')).join('|') : '—');
  const pe = Object.entries(mv.hablarPorEmocion).filter(([, r]) => r).map(([e, r]) => `${e}=${txt(r)}`).join(' ');
  return `hablar ${txt(mv.hablar)}${pe ? ` (${pe})` : ''}, escuchar ${txt(mv.escuchar)}, saludo ${txt(mv.saludo)}, `
    + `toques cabeza ${txt(mv.toques.cabeza)} cuerpo ${txt(mv.toques.cuerpo)} molesta ${txt(mv.toques.molesta)}, `
    + `baile ${txt(mv.baile)}, ${mv.gestos.length} gestos (${mv.gestos.map(g => g.etiqueta).join(', ') || '—'})`;
}

// Un gesto del catálogo (menú, /animaciones, chat): movimiento o expresión.
function _l2dLanzarGesto(g, porque) {
  if (g.ref) return _l2dGesto([g.ref], porque);
  if (!_l2d.listo || !g.expresion) return false;
  _l2d.emocion = null;
  _l2d.gestoExpr = { hasta: performance.now() + CONFIG.live2d.movimientos.gestoExpresionS * 1000 };
  _l2d.emo.puesta = undefined;
  _l2dExpresion(g.expresion);
  console.log(`[Live2D] gesto de expresión ${g.expresion} (${porque})`);
  return true;
}

function _l2dTocar(refs, porque) {
  if (!refs) return null;
  const r = refs[Math.floor(Math.random() * refs.length)];
  _l2d.modelo.motion(r.grupo, r.indice, _L2D_FORZAR).then(ok => {
    if (!ok) console.warn(`[Live2D] el movimiento ${r.grupo}${r.indice != null ? '#' + r.indice : ''} (${porque}) no arrancó`);
  });
  return r;
}

// Un gesto suelto (menú, /animaciones, toque, saludo): sale aunque esté hablando o
// escuchando; al terminar, el cuerpo vuelve a lo que toque (_l2dMovimientos).
function _l2dGesto(refs, porque) {
  if (!_l2d.listo) return false;
  const r = _l2dTocar(refs, porque);
  if (!r) return false;
  _l2d.mov.modo = 'gesto';
  _l2d.mov.grupoModo = r.grupo;
  console.log(`[Live2D] gesto ${r.grupo || '(sin nombre)'}${r.indice != null ? ':' + _l2dNombreMov(_l2dDefsMov()[r.grupo][r.indice]) : ''} (${porque})`);
  return true;
}

// Cada frame: qué debería estar haciendo el cuerpo (hablar, escuchar, reposo) y, si
// cambió, el movimiento que toca. Mientras dura un gesto no se toca nada.
function _l2dMovimientos() {
  const mv = _l2d.mov, mm = _l2d.modelo.internalModel.motionManager, ahora = performance.now();
  const actual = mm.state.currentGroup ?? null, reservado = mm.state.reserveGroup ?? null;
  if (mv.modo === 'gesto') {
    if (actual === mv.grupoModo || reservado === mv.grupoModo) return;
    mv.modo = 'reposo'; mv.grupoModo = null;
  }
  const hablando = hayVozSonando();
  if (hablando) mv.finHablaT = ahora + CONFIG.live2d.movimientos.finHablaS * 1000;
  let quiere = 'reposo', refs = null;
  if (estado === 'listening' && mv.escuchar) { quiere = 'escuchar'; refs = mv.escuchar; }
  else if (mv.bailando && mv.baile) { quiere = 'baile'; refs = mv.baile; }
  else if ((hablando || ahora < mv.finHablaT) && (mv.hablar || Object.values(mv.hablarPorEmocion).some(Boolean))) {
    const emo = _l2d.emocion?.nombre;
    refs = (emo && mv.hablarPorEmocion[emo]) || mv.hablar;
    if (refs) quiere = 'hablar';
  }
  const grupoQuiere = refs ? refs[0].grupo : null;
  if (quiere === mv.modo && (quiere === 'reposo' || (grupoQuiere === mv.grupoModo
      && (actual === mv.grupoModo || reservado === mv.grupoModo)))) return;
  if (quiere === 'reposo') {
    // Salir de hablar/escuchar: los de hablar duran 30-60 s y seguirían; al reposo ya.
    if (mv.modo !== 'reposo' && mv.reposo) {
      _l2d.modelo.motion(mv.reposo, undefined, _L2D_FORZAR);
      console.log(`[Live2D] cuerpo: reposo (${mv.reposo})`);
    }
    mv.modo = 'reposo'; mv.grupoModo = null;
    return;
  }
  // Empezar (o reanudar si el de hablar se acabó con la voz todavía sonando).
  const r = _l2dTocar(refs, quiere);
  mv.modo = quiere; mv.grupoModo = r?.grupo ?? null;
  if (r) console.log(`[Live2D] cuerpo: ${quiere} (${r.grupo})`);
}

// Las zonas de toque del modelo (HitAreas del model3.json) en las que cae el punto, por
// la caja de su malla. No se usa hitTest() de la librería: guarda las zonas por Name, y
// un modelo con los Name vacíos (mao: solo Id) las deja todas bajo la misma clave.
function _l2dZonasTocadas(x, y) {
  const im = _l2d.modelo.internalModel, core = im.coreModel;
  const zonas = im.settings.json?.HitAreas ?? [];
  if (!zonas.length) return [];
  const p = _l2dMatriz().applyInverse(new PIXI.Point(x, y));   // px del lienzo del modelo
  const dentro = [];
  for (const z of zonas) {
    const i = core.getDrawableIndex(z.Id);
    if (i < 0) continue;
    const v = im.getDrawableVertices(i);
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let k = 0; k < v.length; k += 2) {
      if (v[k] < x0) x0 = v[k]; if (v[k] > x1) x1 = v[k];
      if (v[k + 1] < y0) y0 = v[k + 1]; if (v[k + 1] > y1) y1 = v[k + 1];
    }
    if (p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1) dentro.push(`${z.Id}${z.Name ? '/' + z.Name : ''}`);
  }
  return dentro;
}

// El clic del escritorio (escritorio_ui.js ya puso la cara y la frase): un movimiento
// según dónde fue. Zona: las del modelo (HitAreas, si las trae) o la cara medida.
function _l2dToque(x, y, nivel) {
  if (!_l2d.listo) return;
  const T = _l2d.mov.toques;
  let zona = 'cuerpo';
  const zonas = _l2dZonasTocadas(x, y);
  if (zonas.length) zona = zonas.some(z => /head|face|cabeza|頭|头|脸/i.test(z)) ? 'cabeza' : 'cuerpo';
  else {
    const c = _l2dCaraEnPantalla();
    if (c && Math.hypot(x - c.x, y - c.y) < c.r) zona = 'cabeza';
  }
  const refs = (nivel !== 'leve' && T.molesta) || T[zona];
  _l2d.modelo.internalModel.estimulo?.toque(x < (_l2dCaraEnPantalla()?.x ?? x) ? -1 : 1);
  console.log(`[Live2D] toque en ${zona}${zonas?.length ? ` (${zonas.join(', ')})` : ''}, ${nivel}`);
  if (refs) _l2dGesto(refs, `toque ${zona}`);
}

// ═══════════════════════════════════════════════════
// ENCUADRE (escritorio suelto, fijado en la esquina, ventana)
// ═══════════════════════════════════════════════════
// Px del lienzo del modelo -> unidades locales del Live2DModel (sin escala ni posición).
function _l2dLocal(x, y) {
  const p = _l2d.modelo.internalModel.localTransform.apply(new PIXI.Point(x, y));
  return p;
}

function _l2dEncuadrar() {
  if (!_l2d.listo) return;
  const m = _l2d.modelo, W = window.innerWidth, H = window.innerHeight;
  const f = _l2d.figura, c = _l2d.cara;
  const a = _l2dLocal(f.x, f.y), b = _l2dLocal(f.x + f.w, f.y + f.h), cl = _l2dLocal(c.x, c.y);
  const lw = b.x - a.x, lh = b.y - a.y, lcx = (a.x + b.x) / 2;
  let s, px, py, como;
  if (!ES_ESCRITORIO) {
    // Ventana: de la cara a los pies = alturaImagen de la imagen, pisando en "pies".
    const P = window.piesEscena?.() ?? CONFIG.escena.pies;   // con la distancia elegida (ws.js)
    const pies = l2dEscena.aPantalla(P.u, P.v);
    const alto = CONFIG.escena.alturaImagen * l2dEscena.altoImagenPx() * (_l2d.ficha.ventana?.escala ?? 1) * (window.tamanoModelo?.() ?? 1);
    // Una chibi (cabeza enorme, cuerpo corto) saldría gigante: la figura entera no
    // pasa de maxFiguraPorAltura veces esa altura.
    s = Math.min(alto / Math.max(1, b.y - cl.y), alto * CONFIG.live2d.ventana.maxFiguraPorAltura / Math.max(1, lh));
    px = pies.x - s * lcx;
    py = pies.y - s * b.y;
    como = 'ventana (pisa en el cuarto)';
  } else if (FIJADO) {
    const F = CONFIG.live2d.fijado;
    const corte = _l2d.ficha.corte != null ? a.y + _l2d.ficha.corte * lh : cl.y + F.corteFrac * (b.y - cl.y);
    const anchoUtil = W - 2 * AIRE_FIJO;
    s = Math.min(H * F.ocupaAlto / Math.max(1, corte - a.y), anchoUtil * F.ocupaAncho / Math.max(1, lw));
    px = W / 2 - s * lcx;
    py = H - s * corte;
    como = 'fijado (medio cuerpo)';
  } else {
    const E = CONFIG.escritorio.encuadre;
    s = Math.min(H * E.alturaPantalla / Math.max(1, lh), W * 0.96 / Math.max(1, lw));
    px = W * E.anchorX - s * lcx;
    py = H * E.anchorY - s * (a.y + b.y) / 2;
    como = 'escritorio (cuerpo entero)';
  }
  m.scale.set(s);
  m.position.set(px, py);
  _l2d.pivote = null;
  console.log(`[Live2D] encuadre ${como}: escala ${s.toFixed(4)}, ${W}x${H}`);
}
window.__l2dRecolocar = () => _l2dEncuadrar();

window.addEventListener('resize', () => {
  if (!ES_ESCRITORIO) l2dEscena.redimensionar();
  _l2dEncuadrar();
});

// Px del lienzo del modelo -> px de pantalla (con la inclinación del arrastre).
// Usa la transformación del último frame dibujado.
function _l2dMatriz() {
  const im = _l2d.modelo.internalModel;
  return _l2d.modelo.worldTransform.clone().append(im.localTransform);
}
function _l2dCaraEnPantalla() {
  if (!_l2d.listo || !_l2d.modelo.visible) return null;
  const M = _l2dMatriz(), c = _l2d.cara;
  const p = M.apply(new PIXI.Point(c.x, c.y));
  return { x: p.x, y: p.y, r: c.r * Math.hypot(M.a, M.b) };
}

// ═══════════════════════════════════════════════════
// REGIÓN DE CLIC: por los píxeles que se ven
// ═══════════════════════════════════════════════════
// La geometría no sirve: las mallas de Live2D cubren también partes transparentes
// de su textura (entre las piernas, entre brazo y cuerpo), y salía una caja maciza.
// Se dibuja la figura en una imagen pequeña (1/escala del tamaño de la página), se
// leen sus alfas y cada píxel opaco es una celda; luego tramos por fila y cajas.
function _l2dCajasCuerpo() {
  const R = CONFIG.live2d.region, k = R.escala;
  const W = window.innerWidth, H = window.innerHeight;
  const w = Math.ceil(W / k), h = Math.ceil(H / k);
  const ren = _l2d.app.renderer;
  if (!_l2d.rtRegion || _l2d.rtRegion.width !== w || _l2d.rtRegion.height !== h) {
    _l2d.rtRegion?.destroy(true);
    _l2d.rtRegion = PIXI.RenderTexture.create({ width: w, height: h });
  }
  // Sin descarte de caras traseras mientras se dibuja aquí: en la imagen intermedia el
  // eje vertical va al revés y las mallas con culling (en shizuku, casi todas menos la
  // boca) quedaban de espaldas y no se dibujaban: la región era solo la boca.
  const core = _l2d.modelo.internalModel.coreModel;
  core.getDrawableCulling = () => false;
  try {
    ren.render(_l2d.cuerpo, { renderTexture: _l2d.rtRegion, clear: true, transform: new PIXI.Matrix(1 / k, 0, 0, 1 / k, 0, 0) });
  } finally {
    delete core.getDrawableCulling;   // vuelve el del prototipo
  }
  const px = ren.extract.pixels(_l2d.rtRegion);   // RGBA, fila 0 = arriba
  const opaco = (x, y) => px[(y * w + x) * 4 + 3] > R.alfaMin;
  // Celdas de "bloque" píxeles (si salen demasiadas cajas, bloques más grandes).
  const calcular = bloque => {
    const filas = [];
    for (let gy = 0; gy * bloque < h; gy++) {
      const xs = [];
      for (let gx = 0; gx * bloque < w; gx++) {
        let hay = false;
        for (let y = gy * bloque; y < Math.min(h, (gy + 1) * bloque) && !hay; y++)
          for (let x = gx * bloque; x < Math.min(w, (gx + 1) * bloque); x++) if (opaco(x, y)) { hay = true; break; }
        if (hay) xs.push(gx);
      }
      filas.push(xs);
    }
    const cel = bloque * k;
    // Tramos por fila (cerrando huecos de hasta R.hueco celdas) y fusión vertical de
    // tramos que casi coinciden con el PRIMER tramo de la caja (±R.fusion celdas;
    // contra el primero, no contra la caja ya crecida: si no, crece fila a fila).
    const rects = [];
    let abiertos = [];
    filas.forEach((xs, gy) => {
      const tramos = [];
      for (const x of xs) {
        const u = tramos[tramos.length - 1];
        if (u && x <= u[1] + 1 + R.hueco) u[1] = x; else tramos.push([x, x]);
      }
      const nuevos = [];
      for (const [x0, x1] of tramos) {
        const r = abiertos.find(o => !o.usado && Math.abs(o.x0 - x0) <= R.fusion && Math.abs(o.x1 - x1) <= R.fusion);
        if (r) {
          r.usado = true;
          r.u0 = Math.min(r.u0, x0); r.u1 = Math.max(r.u1, x1);
          r.caja[0] = r.u0 * cel; r.caja[2] = (r.u1 - r.u0 + 1) * cel; r.caja[3] += cel;
          nuevos.push({ x0: r.x0, x1: r.x1, u0: r.u0, u1: r.u1, caja: r.caja });
        } else {
          const caja = [x0 * cel, gy * cel, (x1 - x0 + 1) * cel, cel];
          rects.push(caja);
          nuevos.push({ x0, x1, u0: x0, u1: x1, caja });
        }
      }
      abiertos = nuevos;
    });
    return { rects, cel };
  };
  let bloque = 1, r = calcular(bloque);
  while (r.rects.length > R.maxRects && bloque < 8) { bloque *= 2; r = calcular(bloque); }
  if (CONFIG.live2d.region.dibujar) _l2dDibujarRegion(r.rects);
  if (r.rects.length && r.cel !== _l2d.celdaLog) { _l2d.celdaLog = r.cel; console.log(`[Live2D] región de clic: celdas de ${r.cel} px (${r.rects.length} cajas)`); }
  return { cajas: r.rects, cabeza: _l2dCaraEnPantalla() };
}

// Depuración (CONFIG.live2d.region.dibujar): las cajas, pintadas encima.
function _l2dDibujarRegion(cajas) {
  if (!_l2d.dbgRegion) { _l2d.dbgRegion = new PIXI.Graphics(); _l2d.app.stage.addChild(_l2d.dbgRegion); }
  const g = _l2d.dbgRegion;
  g.clear();
  g.lineStyle(1, 0x00ff88, 0.9);
  for (const [x, y, w, h] of cajas) { g.beginFill(0x00ff88, 0.18); g.drawRect(x, y, w, h); g.endFill(); }
}

// ═══════════════════════════════════════════════════
// VTUBING: el modelo copia tu cara (la webcam; ver web/avatar/vtubing.js)
// ═══════════════════════════════════════════════════
// Cada pose ({ax, ay, az, ojoL, ojoR, ex, ey, cejaL, cejaR, boca, forma, embudo, x, y},
// de yoru/camara/rastreo.py, ya en el idioma de Live2D) llega a la velocidad de la
// cámara (7-30 por segundo: con poca luz frena); aquí se suaviza a cada frame y se
// escribe en dos tiempos:
//   - cabeza y cuerpo, justo después del movimiento (afterMotionUpdate): la física
//     (pelo, ropa) se calcula después y así se mueve con ellos;
//   - ojos, cejas, mirada y boca, en beforeModelUpdate (antes que la boca de la voz:
//     mientras habla Yoru, manda la voz).
// Todo con un peso (0..1, fundido): al perder la cara o apagar, vuelve a su reposo.
// Lo que se escribe tras el movimiento queda guardado de un frame al siguiente (así
// funciona el núcleo de Live2D); si ningún movimiento lo pisa, se quedaría en la
// última pose: al soltar, esos parámetros vuelven a su valor por defecto.
const _L2D_VT_RAPIDEZ = { ojoL: 30, ojoR: 30, boca: 22, embudo: 18, forma: 14 };   // el resto: CONFIG.live2d.vtubing.rapidez

function _l2dPrepararVt() {
  const vt = _l2d.vt, P = _l2dPrimerParam;
  vt.ids = {
    angX: P('ParamAngleX', 'PARAM_ANGLE_X'), angY: P('ParamAngleY', 'PARAM_ANGLE_Y'), angZ: P('ParamAngleZ', 'PARAM_ANGLE_Z'),
    cuerpoX: P('ParamBodyAngleX', 'PARAM_BODY_ANGLE_X'), cuerpoY: P('ParamBodyAngleY', 'PARAM_BODY_ANGLE_Y'),
    cuerpoZ: _l2d.param.cuerpoZ,
    ojoL: _l2d.param.ojoI, ojoR: _l2d.param.ojoD,
    ejeX: P('ParamEyeBallX', 'PARAM_EYE_BALL_X'), ejeY: P('ParamEyeBallY', 'PARAM_EYE_BALL_Y'),
    cejaL: P('ParamBrowLY', 'PARAM_BROW_L_Y'), cejaR: P('ParamBrowRY', 'PARAM_BROW_R_Y'),
  };
  _l2d.modelo.internalModel.on('afterMotionUpdate', _l2dVtCabeza);
  const hay = Object.entries(vt.ids).filter(([, id]) => id).map(([k]) => k);
  return hay.length ? hay.join(' ') : 'nada (el modelo no tiene parámetros de cabeza ni de ojos conocidos)';
}

function _l2dDefecto(id) {
  const P = _l2d.modelo.internalModel.coreModel._model.parameters;
  const i = P.ids.indexOf(id);
  return i >= 0 && P.defaultValues ? P.defaultValues[i] : 0;
}

// motor.rastreo(d): una pose, o null (se perdió la cara o se apagó).
function _l2dRastreo(d) {
  const vt = _l2d.vt;
  if (!d) { vt.d = null; return; }
  if (!vt.d && vt.peso === 0) console.log('[Live2D] VTubing: copiando la cara');
  vt.d = d;
  vt.t = performance.now();
}

// Cada frame: el peso y los valores suavizados.
function _l2dVtubing(dt) {
  const vt = _l2d.vt, C = CONFIG.live2d.vtubing;
  if (vt.fija) {   // depuración (clipDebug "vt:"): una pose fija, sin cámara
    if (performance.now() < vt.fija.hasta) { vt.d = vt.fija.pose; vt.t = performance.now(); }
    else { vt.fija = null; vt.d = null; }
  }
  const fresco = !!vt.d && performance.now() - vt.t < C.caducaMs;
  vt.peso = fresco ? Math.min(1, vt.peso + dt / C.entraS) : Math.max(0, vt.peso - dt / C.saleS);
  if (fresco) {
    if (!vt.v) vt.v = { ...vt.d };
    else for (const k in vt.d) vt.v[k] += (vt.d[k] - vt.v[k]) * (1 - Math.exp(-dt * (_L2D_VT_RAPIDEZ[k] ?? C.rapidez)));
  }
  if (vt.peso === 0 && vt.v) {
    vt.v = null;
    vt.soltar = true;
    console.log('[Live2D] VTubing: el modelo vuelve a lo suyo');
  }
}

// afterMotionUpdate: la cabeza y el cuerpo (antes de la física).
function _l2dVtCabeza() {
  const vt = _l2d.vt, I = vt.ids, core = _l2d.modelo.internalModel.coreModel;
  const cabeza = ['angX', 'angY', 'angZ', 'cuerpoX', 'cuerpoY', 'cuerpoZ'];
  if (vt.soltar) {
    vt.soltar = false;
    for (const k of cabeza) if (I[k]) core.setParameterValueById(I[k], _l2dDefecto(I[k]));
  }
  const w = vt.peso, v = vt.v;
  if (!(w > 0) || !v) return;
  const C = CONFIG.live2d.vtubing, z = v.az * C.signoZ;
  const mezclar = (id, x) => { if (id) core.setParameterValueById(id, core.getParameterValueById(id) * (1 - w) + x * w); };
  mezclar(I.angX, v.ax);
  mezclar(I.angY, v.ay);
  mezclar(I.angZ, z);
  // El cuerpo acompaña: una parte del giro y algo de lo que se mueve la cabeza.
  mezclar(I.cuerpoX, clamp(v.ax * C.cuerpo + v.x * C.cuerpoPorPosicion, -10, 10));
  mezclar(I.cuerpoY, clamp(v.ay * C.cuerpo, -10, 10));
  mezclar(I.cuerpoZ, clamp(z * C.cuerpo, -10, 10));
}

// beforeModelUpdate (lo primero): ojos, mirada, cejas y boca.
function _l2dVtCara(core) {
  const vt = _l2d.vt, I = vt.ids, w = vt.peso, v = vt.v;
  if (!(w > 0) || !v) return;
  const mezclar = (id, x) => { if (id) core.setParameterValueById(id, core.getParameterValueById(id) * (1 - w) + x * w); };
  mezclar(I.ojoL, v.ojoL);
  mezclar(I.ojoR, v.ojoR);
  mezclar(I.ejeX, v.ex);
  mezclar(I.ejeY, v.ey);
  mezclar(I.cejaL, v.cejaL);
  mezclar(I.cejaR, v.cejaR);
  const b = _l2d.boca;
  if (b.abrir) mezclar(b.abrir, v.boca);
  if (b.forma) mezclar(b.forma, v.forma);
  // Modelos «de vocales» (sin abrir): la boca abierta es una a, con los labios en
  // «o» pasa a o, y casi cerrada con los labios en «o», a u.
  const voc = { aa: v.boca * (1 - v.embudo), oh: v.boca * v.embudo, ou: v.embudo * (1 - v.boca) * 0.6, ih: 0, ee: 0 };
  if (!b.abrir) for (const k in b.vocales) mezclar(b.vocales[k], voc[k] ?? 0);
}

// ═══════════════════════════════════════════════════
// CADA FRAME
// ═══════════════════════════════════════════════════
function _l2dParpadeo(dt) {
  const P = CONFIG.live2d.parpadeo, b = _l2d.parp;
  b.t -= dt;
  if (b.fase === 'espera') {
    b.v = 1;
    if (b.t <= 0) { b.fase = 'cierra'; b.t = P.cierreS; }
  } else if (b.fase === 'cierra') {
    b.v = Math.max(0, b.t / P.cierreS);
    if (b.t <= 0) { b.fase = 'abre'; b.t = P.aperturaS; }
  } else {
    b.v = 1 - Math.max(0, b.t / P.aperturaS);
    if (b.t <= 0) {
      b.doble = !b.doble && Math.random() < P.dobleProb;
      b.fase = b.doble ? 'cierra' : 'espera';
      b.t = b.doble ? P.cierreS : P.cadaMinS + Math.random() * (P.cadaMaxS - P.cadaMinS);
    }
  }
}

// Mirada: al cursor (escritorio) o al ratón dentro de la ventana; al frente si se
// queda quieto. Mismos números que el 3D (CONFIG.escritorio.mirarCursor).
function _l2dMirada(dt) {
  const M = CONFIG.escritorio.mirarCursor, ahora = performance.now();
  let objetivo = null;
  if (ES_ESCRITORIO) {
    if (_prefsAvatar.mirarCursor && !_esc.arrastrando && !_esc.oculto && _esc.cursor
        && ahora - _esc.cursorT < M.volverTrasS * 1000) objetivo = _esc.cursor;
  } else if (_l2d.ratonVentana && ahora - _l2d.ratonT < M.volverTrasS * 1000) {
    objetivo = _l2d.ratonVentana;
  }
  let fx = 0, fy = 0;
  if (_l2d.vt.peso > 0) objetivo = null;   // VTubing: la cabeza y los ojos son los tuyos
  const c = objetivo && _l2dCaraEnPantalla();
  if (c) {
    const g = 180 / Math.PI, peso = ES_ESCRITORIO ? _prefsAvatar.mirarPeso : M.peso;
    fx = clamp(Math.atan2(objetivo.x - c.x, M.distanciaPx) * g * peso / M.maxYaw, -1, 1);
    fy = clamp(Math.atan2(c.y - objetivo.y, M.distanciaPx) * g * peso / M.maxPitch, -1, 1);
  }
  const a = 1 - Math.exp(-dt * M.suavizado);
  _l2d.mira.x += (fx - _l2d.mira.x) * a;
  _l2d.mira.y += (fy - _l2d.mira.y) * a;
  _l2d.modelo.internalModel.focusController.focus(_l2d.mira.x, _l2d.mira.y, true);
}
window.addEventListener('mousemove', e => { _l2d.ratonVentana = { x: e.clientX, y: e.clientY }; _l2d.ratonT = performance.now(); });

// Inclinación del arrastre (escritorio_ui.js la calcula en _esc.tz): la figura gira
// alrededor del punto agarrado.
function _l2dAplicarInclinacion() {
  const cu = _l2d.cuerpo, p = _l2d.pivote ?? _l2dCaraEnPantalla();
  if (!p) return;
  cu.pivot.set(p.x, p.y);
  cu.position.set(p.x, p.y);
  cu.rotation = -_esc.tz;   // three gira en sentido contrario con el eje Y hacia arriba
}

// Justo antes de que el núcleo recalcule el modelo (ya aplicados movimiento, expresión,
// mirada, respiración y física): parpadeo propio, boca y ladeo del cuerpo al arrastrar.
function _l2dAntesDeActualizar() {
  const core = _l2d.modelo.internalModel.coreModel;
  _l2dVtCara(core);
  _l2dEscribirCara(core);
  _l2dEscribirBoca(core);
  for (const [id, v] of Object.entries(_l2d.dbgParams)) if (_l2dTieneParam(id)) core.setParameterValueById(id, v);
  if (_l2d.parpadeoPropio) {
    for (const id of [_l2d.param.ojoI, _l2d.param.ojoD]) {
      // Con el VTubing, los ojos son los tuyos: el parpadeo propio se desvanece.
      if (id) core.setParameterValueById(id, core.getParameterValueById(id) * lerp(_l2d.parp.v, 1, _l2d.vt.peso));
    }
  }
  if (ES_ESCRITORIO && _l2d.param.cuerpoZ && _esc.tz) {
    // drag_follow del ajuste del autor (modelos koro): cuánto acompaña el cuerpo al arrastre.
    const k = _l2d.modelo.internalModel.estimulo?.arrastre ?? 1;
    core.addParameterValueById(_l2d.param.cuerpoZ, clamp(_esc.tz * CONFIG.live2d.ladeoCuerpo * k, -10, 10));
  }
}

function _l2dFrame() {
  if (!_l2d.listo) return;
  const dt = Math.min(_l2d.app.ticker.deltaMS / 1000, 0.05);
  if (_l2d.parpadeoPropio) _l2dParpadeo(dt);
  _l2dVtubing(dt);
  _l2dMirada(dt);
  _l2dEmociones(dt);
  _l2dMovimientos();
  _l2dBoca(dt);
  if (ES_ESCRITORIO) {
    actualizarEscritorioFisica(dt);    // la inclinación, en números (escritorio_ui.js, común)
    _l2dAplicarInclinacion();          // ... aplicada a la figura
    actualizarEscritorioInterfaz();    // región de clic, botones, menú y burbuja (común)
  } else {
    l2dEscena.actualizar(dt);
    actualizarUiVentana(dt);
  }
}

// El mismo fallo en cada frame: se paran los movimientos (vuelve al reposo).
function _l2dDescartar() {
  console.error('[Bucle] 30 frames seguidos con error: se paran los movimientos del modelo Live2D');
  try { _l2d.modelo?.internalModel.motionManager.stopAllMotions(); } catch {}
}

// ═══════════════════════════════════════════════════
// EL CONTRATO (ver la cabecera de motor_vrm.js)
// ═══════════════════════════════════════════════════
const _l2dSinAnimaciones = 'Ese gesto no existe en este modelo Live2D.';
window.motor = {
  tipo: 'live2d',
  visible: () => _l2d.listo && _l2d.modelo.visible,
  cabeza: () => _l2dCaraEnPantalla(),
  cajasCuerpo: () => _l2dCajasCuerpo(),
  fijarPivote(x, y) {
    const c = _l2dCaraEnPantalla();
    _l2d.pivote = { x, y: c ? Math.max(y, c.y - c.r) : y };   // agarrar por el aire, sobre la cabeza: desde la cabeza
  },
  pausarDibujo(si) {
    _l2d.pausado = si;
    if (si) _l2d.app.ticker.stop();
    else { reiniciarMedidaFrames(); _l2d.app.ticker.start(); _l2d.app.render(); }
  },
  dibujoPausado: () => _l2d.pausado,
  diagnostico: () => `live2d ${_l2d.carpeta}${_l2d.listo ? '' : ' (cargando)'}`,
  alCambiarFijado: () => _l2dEncuadrar(),
  reencuadrar: () => _l2dEncuadrar(),
  // Como en el 3D: la del chat dura mientras hable (y trasHablarS); surprised, breveS.
  emocion(nombre) {
    if (!_L2D_EMOCIONES.includes(nombre)) return;
    const breve = nombre === 'surprised';
    _l2d.emocion = { nombre, hasta: breve ? performance.now() + CONFIG.live2d.emociones.breveS * 1000 : null };
    console.log(`[Live2D] emoción ${nombre}${breve ? ' (breve)' : ''}`);
  },
  cara(nombre, hasta) { _l2d.emocion = { nombre, hasta }; },
  caraActual: () => _l2d.emocion,
  // Gestos: los movimientos del modelo que no son de reposo, hablar ni escuchar.
  bailando: () => _l2d.mov.bailando,
  setBaile(on) {
    if (on && !_l2d.mov.baile) { window.__remChat?.onSistema?.('Este modelo Live2D no tiene bailes.'); return; }
    _l2d.mov.bailando = !!on;
    console.log(`[Live2D] modo baile ${on ? 'ON' : 'OFF'}`);
    window.__remChat?.onModoBaile?.(_l2d.mov.bailando);
  },
  saludar() {
    if (!_l2dGesto(_l2d.mov.saludo, 'saludar')) motor.gestoAlAzar();
  },
  gestoAlAzar() {
    const g = _l2d.mov.gestos;
    if (g.length) _l2dLanzarGesto(g[Math.floor(Math.random() * g.length)], 'gesto al azar');
  },
  toque: (x, y, nivel) => _l2dToque(x, y, nivel),
  clicEnVentana: () => _l2d.listo && _l2d.ficha.clicVentana === true,
  reaccionesClic: () => _l2d.ficha.reacciones ?? null,
  gestosChat: () => _l2d.mov.gestos.map(g => ({ id: g.id, etiqueta: g.etiqueta })),
  hacerGesto(id) {
    const g = _l2d.mov.gestos.find(x => x.id === id);
    return !!g && _l2dLanzarGesto(g, 'pedido por el chat');
  },
  catalogoListo: () => _l2d.listoPromesa,
  clips: () => _l2d.mov.gestos.map(g => ({ nombre: g.id, etiqueta: g.etiqueta, giraCuerpo: false,
                                            categoria: 'gestos', grupo: 'Gestos del modelo' })),
  resolverClip(nombre) {
    const n = String(nombre).trim().toLowerCase();
    return _l2d.mov.gestos.find(g => g.id.toLowerCase() === n || g.etiqueta.toLowerCase() === n)?.id ?? null;
  },
  etiquetaClip: id => _l2d.mov.gestos.find(g => g.id === id)?.etiqueta ?? id,
  dispararClip(id, avisar) {
    const g = _l2d.mov.gestos.find(x => x.id === id);
    if (!g) { avisar(_l2dSinAnimaciones); return; }
    _l2dLanzarGesto(g, 'pedido a mano');
    avisar(`▶ ${g.etiqueta}`);
  },
  // Depuración, para escribir la ficha de un modelo: "exp:<nombre>" pone esa expresión
  // tal cual ("exp:" la quita); "param:<id>=<valor>" fija un parámetro ("param:" los
  // suelta). Los clips VRMA no existen aquí.
  clipDebug(nombre) {
    // "vt:ax=20,az=10,ojoL=0": esa pose del VTubing durante 6 s, sin cámara ("vt:" la quita).
    const vtd = /^vt:(.*)$/.exec(nombre);
    if (vtd) {
      const pose = { ax: 0, ay: 0, az: 0, ojoL: 1, ojoR: 1, ex: 0, ey: 0, cejaL: 0, cejaR: 0, boca: 0, forma: 0, embudo: 0, x: 0, y: 0 };
      for (const par of vtd[1].split(',')) {
        const [k, v] = par.split('=');
        if (k in pose && isFinite(parseFloat(v))) pose[k] = parseFloat(v);
      }
      _l2d.vt.fija = vtd[1] ? { pose, hasta: performance.now() + 6000 } : null;
      if (!vtd[1]) _l2d.vt.d = null;
      console.log(`[Live2D] VTubing de depuración: ${vtd[1] ? JSON.stringify(pose) : 'quitado'}`);
      return;
    }
    const p = /^param:(?:([^=]+)=(-?[\d.]+))?$/.exec(nombre);
    if (p) {
      if (p[1]) _l2d.dbgParams[p[1]] = parseFloat(p[2]); else _l2d.dbgParams = {};
      console.log(`[Live2D] parámetros de depuración: ${JSON.stringify(_l2d.dbgParams)}`);
      return;
    }
    const m = /^exp:(.*)$/.exec(nombre);
    if (!m) {
      const id = motor.resolverClip(nombre);
      if (id) motor.dispararClip(id, t => console.log(`[Live2D] debug_clip: ${t}`));
      else console.log(`[Live2D] debug_clip ${nombre}: no es un gesto de este modelo`);
      return;
    }
    _l2d.emocion = null; _l2d.emo.puesta = null;
    _l2dExpresion(m[1] || null);
    console.log(`[Live2D] expresión de depuración: ${m[1] || '(neutra)'}`);
  },
  prefsAnim() {},
  prefsModelo(p) {
    if (p?.live2d && p.live2d !== MODELO_ACTIVO) {
      const q = new URLSearchParams(location.search);
      q.set('modelo', p.live2d);
      console.log(`[Live2D] otro modelo: ${p.live2d} (se recarga la página)`);
      location.replace(`${location.pathname}?${q}`);
    }
  },
  alTerminarVoz() {},
  escena: l2dEscena,
  // VTubing: el modelo copia tu cara (web/avatar/vtubing.js).
  rastreoSoportado: true,
  rastreo: d => _l2dRastreo(d),
};

_l2d.listoPromesa = new Promise(r => { _l2d.alListo = r; });
_l2dCargar();
