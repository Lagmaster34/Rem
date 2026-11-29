// web/avatar/escritorio_vrm.js — la parte 3D del modo escritorio: el cuerpo del VRM.
// Script CLÁSICO del motor 3D (comparte el ámbito global, ver web/avatar/README.md).
// La interfaz del escritorio (escritorio_ui.js, común a los dos motores) calcula la
// inclinación como números (_esc.tz/tx, _esc.vx/vy) y lleva el cursor; aquí se
// proyectan los huesos para la región de clic, se fija el punto agarrado, y cada
// frame se aplican la inclinación y la pose de colgada al VRM (aplicarEscritorioVrm,
// llamado desde bucle.js antes de vrm.update()). La mirada al cursor la pide
// cuerpo.js (miradaCursorEscritorio).
"use strict";

// Objetos de three del escritorio (antes vivían en _esc).
const _escVrm = {
  pivote: new THREE.Vector3(), hayPivote: false,
  qTilt: new THREE.Quaternion(), qBase: new THREE.Quaternion(),
  euler: new THREE.Euler(), ejeY: new THREE.Vector3(0, 1, 0), tmp: new THREE.Vector3(),
};

// ═══════════════════════════════════════════════════
// PROYECCIÓN Y CAJAS DEL CUERPO (región de clic)
// ═══════════════════════════════════════════════════
const _HUESOS_REGION = {
  torso: ['hips', 'spine', 'chest', 'upperChest', 'neck'],
  brazoI: ['leftUpperArm', 'leftLowerArm', 'leftHand'],
  brazoD: ['rightUpperArm', 'rightLowerArm', 'rightHand'],
  piernaI: ['leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes'],
  piernaD: ['rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes'],
};

function _proyectar(v) {
  const p = _escVrm.tmp.copy(v).project(camera);
  return { x: (p.x + 1) / 2 * window.innerWidth, y: (1 - p.y) / 2 * window.innerHeight };
}

function _posHueso(nombre) {
  const b = vrm?.humanoid?.getRawBoneNode(nombre);
  return b ? b.getWorldPosition(new THREE.Vector3()) : null;
}

// Cajas (px de superficie) que cubren el cuerpo, y la cabeza {x, y, r}: círculos a lo largo de cada
// cadena de huesos, del radio de CONFIG.escritorio.region, como cuadrados.
function _cajasCuerpo() {
  const R = CONFIG.escritorio.region;
  const pxU = window.innerHeight / (_alturaVisible || 1);   // px por unidad en el plano del modelo
  const cajas = [];
  let cabeza = null;
  const caja = (c, r) => cajas.push([c.x - r, c.y - r, 2 * r, 2 * r]);
  const cadena = (nombres, rU) => {
    const pts = nombres.map(_posHueso).filter(Boolean).map(_proyectar);
    const r = rU * pxU + R.margenPx;
    for (let i = 0; i < pts.length; i++) {
      caja(pts[i], r);
      if (i === 0) continue;
      const a = pts[i - 1], b = pts[i];
      const n = Math.min(8, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / r));
      for (let k = 1; k < n; k++) caja({ x: a.x + (b.x - a.x) * k / n, y: a.y + (b.y - a.y) * k / n }, r);
    }
    return pts;
  };
  cadena(_HUESOS_REGION.torso, R.radioTorso);
  cadena(_HUESOS_REGION.brazoI, R.radioBrazo);
  cadena(_HUESOS_REGION.brazoD, R.radioBrazo);
  cadena(_HUESOS_REGION.piernaI, R.radioPierna);
  cadena(_HUESOS_REGION.piernaD, R.radioPierna);
  // Cabeza: el hueso head está en la base del cráneo; el centro, algo más arriba.
  const head = _posHueso('head');
  if (head) {
    head.y += 0.08;
    const c = _proyectar(head);
    const r = R.radioCabeza * pxU + R.margenPx;
    caja(c, r);
    cabeza = { x: c.x, y: c.y, r };
  }
  return { cajas, cabeza };
}

// ═══════════════════════════════════════════════════
// PUNTO AGARRADO (pivote de la inclinación)
// ═══════════════════════════════════════════════════
// Punto de la superficie (px) → punto del plano z=0 del modelo (mundo).
function _puntoEnPlano(x, y) {
  const ndc = new THREE.Vector3(x / window.innerWidth * 2 - 1, -(y / window.innerHeight * 2 - 1), 0.5);
  const dir = ndc.unproject(camera).sub(camera.position).normalize();
  if (Math.abs(dir.z) < 1e-6) return null;
  return camera.position.clone().addScaledVector(dir, -camera.position.z / dir.z);
}

function _fijarPivote(x, y) {
  const p = _puntoEnPlano(x, y);
  if (!p) return;
  // Acotado al cuerpo: agarrar por el aire junto a ella no la hace girar raro.
  const pie = _modeloPositionY + _modeloCentroLocal - _modeloAlturaLocal / 2;
  p.y = clamp(p.y, pie, pie + _modeloAlturaLocal);
  _escVrm.pivote.copy(p);
  _escVrm.hayPivote = true;
}

// ═══════════════════════════════════════════════════
// COLGADA: la pose mientras la llevas agarrada
// ═══════════════════════════════════════════════════
// Procedural (ningún clip del catálogo sirve: los de sentarse, de frente, se
// leen como sentada en el aire, y "flotar en el agua" casi no se distingue de
// estar de pie). Piernas colgando que se balancean con la inercia (un muelle
// propio, más lento que el de la inclinación: van detrás), pataleo suave, pies
// en punta y brazos algo abiertos agitándose. Se mezcla ENCIMA de lo que haga
// el cuerpo (clip o procedural) con un peso que entra y sale con fundido.
// Ángulos en la convención de la pose procedural (VRM 0.x), espejados para 1.0.
const _colg = { peso: 0, pz: 0, wpz: 0, px: 0, wpx: 0, q: new THREE.Quaternion(), e: new THREE.Euler() };

function _poseColgada(nombre, x, y, z, peso) {
  const b = getB(nombre);
  if (!b) return;
  _colg.e.set(x, y, z, 'XYZ');
  _colg.q.setFromEuler(_colg.e);
  if (_esVRM1) _colg.q.set(-_colg.q.x, _colg.q.y, -_colg.q.z, _colg.q.w);
  b.quaternion.slerp(_colg.q, peso);
}

function _actualizarColgada(dt) {
  const C = CONFIG.escritorio.colgada;
  const objetivo = _esc.arrastrando ? 1 : 0;
  const paso = dt / (objetivo > _colg.peso ? C.entradaS : C.salidaS);
  _colg.peso = objetivo > _colg.peso ? Math.min(1, _colg.peso + paso) : Math.max(0, _colg.peso - paso);
  // Péndulo de las piernas: hacia atrás del movimiento (lateral y adelante-atrás).
  // (signo medido en vivo: con -vx las piernas se iban hacia donde se movía)
  const objZ = clamp(_esc.vx * C.inercia, -C.maxBalanceo, C.maxBalanceo);
  const objX = clamp(_esc.vy * C.inercia * 0.6, -C.maxBalanceo, C.maxBalanceo);
  _colg.wpz += (C.rigidez * (objZ - _colg.pz) - C.amortiguacion * _colg.wpz) * dt;
  _colg.wpx += (C.rigidez * (objX - _colg.px) - C.amortiguacion * _colg.wpx) * dt;
  _colg.pz += _colg.wpz * dt;
  _colg.px += _colg.wpx * dt;
  if (_colg.peso <= 0) return;
  const w = _colg.peso * _colg.peso * (3 - 2 * _colg.peso);   // smoothstep
  const t = performance.now() / 1000;
  const pat = Math.sin(t * Math.PI * 2 * C.pataleoHz) * C.pataleo;
  const ag = Math.sin(t * Math.PI * 2 * C.agitarHz);
  const ag2 = Math.sin(t * Math.PI * 2 * C.agitarHz * 1.13 + 1.7);
  const sL = C.signoLado;   // +1/-1 según hacia dónde abre la pierna izquierda (convención del modelo)
  _poseColgada('leftUpperLeg',  C.caderas + _colg.px + pat, 0,  sL * C.abrirPiernas + _colg.pz, w);
  _poseColgada('rightUpperLeg', C.caderas + _colg.px - pat, 0, -sL * C.abrirPiernas + _colg.pz, w);
  _poseColgada('leftLowerLeg',  C.rodillas + Math.max(0, -pat) * 1.6, 0, 0, w);
  _poseColgada('rightLowerLeg', C.rodillas + Math.max(0,  pat) * 1.6, 0, 0, w);
  _poseColgada('leftFoot',  C.pies, 0, 0, w);
  _poseColgada('rightFoot', C.pies, 0, 0, w);
  _poseColgada('leftUpperArm',  C.brazosAdelante, 0,  C.brazos + ag * C.agitar, w);
  _poseColgada('rightUpperArm', C.brazosAdelante, 0, -C.brazos + ag2 * C.agitar, w);
  _poseColgada('leftLowerArm',  0, -C.codos, 0, w);
  _poseColgada('rightLowerArm', 0,  C.codos, 0, w);
}

// ═══════════════════════════════════════════════════
// MIRADA AL CURSOR
// ═══════════════════════════════════════════════════
// escritorio.py manda la posición del cursor (px de la superficie, puede estar
// fuera) cada vez que cambia. Se suma a la base de la mirada (ver _miradaBase
// en cuerpo.js): los ojos lo siguen y la cabeza un poco (CONFIG.mirada.
// cabezaFraccion de lo que miran los ojos, más el peso de aquí). Sin mover el
// ratón unos segundos, vuelve al frente.
// Signo de yaw/pitch de vrm.lookAt para un punto a la derecha (+X) y arriba
// (+Y) de la cabeza: depende del modelo (VRM 0.x/1.0), así que se le pregunta a
// three-vrm una vez por modelo en vez de suponerlo.
let _signosMirada = null;
function _signosLookAt() {
  if (_signosMirada?.gen === _modeloGen) return _signosMirada;
  const h = _posHueso('head');
  if (!h || !vrm?.lookAt) return { x: 1, y: 1 };
  vrm.lookAt.lookAt(h.clone().add(new THREE.Vector3(0.5, 0, 1)));
  const x = Math.sign(vrm.lookAt.yaw) || 1;
  vrm.lookAt.lookAt(h.clone().add(new THREE.Vector3(0, 0.5, 1)));
  const y = Math.sign(vrm.lookAt.pitch) || 1;
  _signosMirada = { gen: _modeloGen, x, y };
  console.log(`[Escritorio] signos de la mirada al cursor: yaw ${x}, pitch ${y}`);
  return _signosMirada;
}

function miradaCursorEscritorio(dt) {
  const M = CONFIG.escritorio.mirarCursor;
  let yaw = 0, pitch = 0;
  const c = _esc.cabezaPx, p = _esc.cursor;
  if (c && p && _prefsAvatar.mirarCursor && !_esc.arrastrando && !_esc.oculto
      && performance.now() - _esc.cursorT < M.volverTrasS * 1000) {
    const g = 180 / Math.PI, s = _signosLookAt();
    // Pantalla: x a la derecha = +X del mundo; y hacia abajo = -Y.
    const peso = _prefsAvatar.mirarPeso;
    yaw = clamp(Math.atan2(p.x - c.x, M.distanciaPx) * g * peso * s.x, -M.maxYaw, M.maxYaw);
    pitch = clamp(Math.atan2(c.y - p.y, M.distanciaPx) * g * peso * s.y, -M.maxPitch, M.maxPitch);
  }
  const a = 1 - Math.exp(-dt * M.suavizado);
  _esc.miraYaw += (yaw - _esc.miraYaw) * a;
  _esc.miraPitch += (pitch - _esc.miraPitch) * a;
  return { yaw: _esc.miraYaw, pitch: _esc.miraPitch };
}

// Rotación de la escena del VRM = inclinación (en mundo) × su orientación base
// (VRM 0.x mira a -Z y se gira 180°, ver modelo.js), alrededor del pivote.
function _aplicarInclinacion() {
  const s = vrm.scene;
  _escVrm.qBase.setFromAxisAngle(_escVrm.ejeY, _esVRM1 ? 0 : Math.PI);
  _escVrm.euler.set(_esc.tx, 0, _esc.tz, 'XYZ');
  _escVrm.qTilt.setFromEuler(_escVrm.euler);
  s.quaternion.copy(_escVrm.qTilt).multiply(_escVrm.qBase);
  // Posición base: la del encuadre (recalcularEncuadre deja la cámara en su X).
  s.position.set(camera.position.x, _modeloPositionY, 0);
  if (_escVrm.hayPivote && (_esc.tz || _esc.tx)) {
    const d = s.position.clone().sub(_escVrm.pivote).applyQuaternion(_escVrm.qTilt);
    s.position.copy(_escVrm.pivote).add(d);
  }
}

// Cada frame, entre actualizarEscritorioFisica() y actualizarEscritorioInterfaz()
// (ver escritorio_ui.js), antes de vrm.update().
function aplicarEscritorioVrm(dt) {
  _actualizarColgada(dt);
  if (!_medirHuesosPendiente) _aplicarInclinacion();
}
