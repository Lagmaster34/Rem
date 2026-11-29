// web/avatar/escena_ventana.js — la escena pintada del modo VENTANA: el cuarto de
// fondo (noche / atardecer, con fundido), Yoru de pie sobre su suelo con una
// sombra de contacto, parallax sutil, luces del modelo a juego con cada fondo y
// el post-procesado (contorno suave, color cálido, textura de papel) que hace
// que el modelo case con la pintura. El modo escritorio no usa nada de esto.
// Script clásico: comparte el ámbito global con el resto de web/avatar/ (ver
// web/avatar/README.md).
//
// Cómo se dibuja un frame (dibujarVentana, desde bucle.js):
//   calidad alta: el modelo se dibuja a un render target con alfa (MSAA) y un
//     único shader a pantalla completa compone fondo + sombra + modelo, con el
//     contorno sacado del alfa del modelo, líneas interiores (Sobel de la
//     luminancia), tinte de la escena, papel y viñeta.
//   calidad baja: el mismo shader solo dibuja el fondo y la sombra (sin
//     sampler del modelo), y el modelo se dibuja encima tal cual. Sin render
//     target ni post-procesado.
// El MToon de cada modelo no se toca: todo es sobre la imagen ya dibujada, así
// que vale para cualquier VRM del selector.
"use strict";

const _ESC = {
  texNoche: null, texAtardecer: null,
  aspectoImg: 2560 / 1441,     // se corrige con la textura real
  escena: 'auto',              // preferencia apariencia.escena: auto | noche | atardecer
  calidad: 'alta',             // preferencia apariencia.calidad: alta | baja
  mezcla: 0, mezclaObjetivo: 0, // 0 = noche, 1 = atardecer
  parallax: new THREE.Vector2(), parallaxObjetivo: new THREE.Vector2(),
  ultimoRaton: -1e9,
  cover: { ku: 1, kv: 1 },
  rt: null, post: null, camOrto: null, escenaPost: null,
  papel: null,
  sombra: { x: 0, y: 0, rx: 1, ry: 1, fuerza: 0 },
  sueloY: 0,
  listo: false,
};

// ── Fondo elegido por la hora ─────────────────────────────────────────
function _escenaPorHora(fecha = new Date()) {
  const h = fecha.getHours();
  const E = CONFIG.escena;
  return (h >= E.atardecerDesde && h < E.atardecerHasta) ? 'atardecer' : 'noche';
}
function escenaEfectiva() {
  return _ESC.escena === 'auto' ? _escenaPorHora() : _ESC.escena;
}
function _actualizarObjetivoEscena(log = true) {
  const efectiva = escenaEfectiva();
  const obj = efectiva === 'atardecer' ? 1 : 0;
  if (obj !== _ESC.mezclaObjetivo && log) console.log(`[Escena] fondo -> ${efectiva} (${_ESC.escena})`);
  _ESC.mezclaObjetivo = obj;
}
// Preferencias (las manda ws.js con aplicarPrefsGenerales).
function aplicarPrefsEscena(v) {
  if (ES_ESCRITORIO || !v) return;
  if (['auto', 'noche', 'atardecer'].includes(v.escena) && v.escena !== _ESC.escena) {
    _ESC.escena = v.escena;
    _actualizarObjetivoEscena();
    window.__remEscenaCambio?.(_ESC.escena, escenaEfectiva());
  }
  if (['alta', 'baja'].includes(v.calidad) && v.calidad !== _ESC.calidad) {
    _ESC.calidad = v.calidad;
    console.log(`[Escena] calidad ${_ESC.calidad}`);
    if (_ESC.calidad === 'baja' && _ESC.rt) { _ESC.rt.dispose(); _ESC.rt = null; }   // libera la memoria del render target
  }
}

// ── Textura de papel (procedural, 256², tileable) ─────────────────────
// Ruido de valor a dos escalas + fibras horizontales finas. Se calcula una
// vez en CPU: en el shader solo es una lectura más.
function _crearPapel() {
  const N = 256, datos = new Uint8Array(N * N * 4);
  const rnd = (() => { let s = 1234567; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
  const capa = celdas => {
    const g = Array.from({ length: celdas * celdas }, rnd);
    return (x, y) => {
      const fx = x / N * celdas, fy = y / N * celdas;
      const x0 = Math.floor(fx), y0 = Math.floor(fy), tx = fx - x0, ty = fy - y0;
      const v = (i, j) => g[((j % celdas) * celdas) + (i % celdas)];
      const sx = tx * tx * (3 - 2 * tx), sy = ty * ty * (3 - 2 * ty);
      return lerp(lerp(v(x0, y0), v(x0 + 1, y0), sx), lerp(v(x0, y0 + 1), v(x0 + 1, y0 + 1), sx), sy);
    };
  };
  const grueso = capa(8), medio = capa(32), fino = capa(128);
  const fibras = Array.from({ length: N }, () => rnd());
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    const v = 0.45 * grueso(x, y) + 0.35 * medio(x, y) + 0.2 * fino(x, y)
            + 0.12 * (fibras[(y + Math.floor(x / 37)) % N] - 0.5);
    const b = Math.round(clamp(v, 0, 1) * 255), i = (y * N + x) * 4;
    datos[i] = datos[i + 1] = datos[i + 2] = b; datos[i + 3] = 255;
  }
  const t = new THREE.DataTexture(datos, N, N);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.needsUpdate = true;
  return t;
}

// ── Shader de composición ─────────────────────────────────────────────
const _POST_VERT = `
varying vec2 vUv;
void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

const _POST_FRAG = `
uniform sampler2D tNoche, tAtardecer, tModelo, tPapel;
uniform float uMezcla, uTieneNoche, uTieneAtardecer, uAlta;
uniform vec2 uRes;
uniform vec4 uCover;          // ku, kv, du, dv (pantalla -> uv de la imagen)
uniform vec4 uSombra;         // centro (px del framebuffer, origen abajo) y radios
uniform float uSombraFuerza;
uniform vec4 uPieA, uPieB;    // sombra apretada de cada pie: centro px, radio px, fuerza
uniform vec3 uTinte, uContorno;
uniform float uContornoPx, uLineas, uTinteMezcla, uPapel, uVineta;
varying vec2 vUv;

vec3 aLineal(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 aSRGB(vec3 c) { c = max(c, 0.0); return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

vec3 fondo() {
  vec2 uv = 0.5 + (vUv - 0.5) * uCover.xy + uCover.zw;
  // Sin imágenes: un degradado oscuro plano (provisional, ver web/fondos/README.md).
  vec3 plano = mix(vec3(0.010, 0.008, 0.022), vec3(0.035, 0.025, 0.060), vUv.y);
  vec3 n = uTieneNoche > 0.5 ? texture2D(tNoche, uv).rgb : plano;
  vec3 a = uTieneAtardecer > 0.5 ? texture2D(tAtardecer, uv).rgb : plano;
  vec3 c = mix(n, a, uMezcla);
  // Sombra de contacto bajo los pies: una elipse suave que oscurece el suelo.
  vec2 d = (gl_FragCoord.xy - uSombra.xy) / max(uSombra.zw, vec2(1.0));
  float s = uSombraFuerza * exp(-dot(d, d) * 2.0);
  // Y un núcleo oscuro justo bajo cada pie (el contacto).
  vec2 da = (gl_FragCoord.xy - uPieA.xy) / vec2(uPieA.z, uPieA.z * 0.32);
  vec2 db = (gl_FragCoord.xy - uPieB.xy) / vec2(uPieB.z, uPieB.z * 0.32);
  s += uPieA.w * exp(-dot(da, da) * 2.5) + uPieB.w * exp(-dot(db, db) * 2.5);
  c *= 1.0 - clamp(s, 0.0, 0.8);
  return c;
}

void main() {
  vec3 col = fondo();
  if (uAlta > 0.5) {
    vec2 px = 1.0 / uRes;
    vec4 m = texture2D(tModelo, vUv);   // premultiplicado, lineal
    // Contorno: el alfa del modelo "engordado" menos el propio alfa.
    float amax = 0.0;
    float r = uContornoPx;
    for (int i = 0; i < 12; i++) {
      float ang = float(i) * 0.5235988;
      amax = max(amax, texture2D(tModelo, vUv + vec2(cos(ang), sin(ang)) * r * px).a);
    }
    float borde = clamp(amax - m.a, 0.0, 1.0);
    // Líneas interiores: Sobel de la luminancia del modelo (pliegues, pelo).
    float tl = luma(texture2D(tModelo, vUv + vec2(-1.0,  1.0) * px).rgb);
    float tc = luma(texture2D(tModelo, vUv + vec2( 0.0,  1.0) * px).rgb);
    float tr = luma(texture2D(tModelo, vUv + vec2( 1.0,  1.0) * px).rgb);
    float ml = luma(texture2D(tModelo, vUv + vec2(-1.0,  0.0) * px).rgb);
    float mr = luma(texture2D(tModelo, vUv + vec2( 1.0,  0.0) * px).rgb);
    float bl = luma(texture2D(tModelo, vUv + vec2(-1.0, -1.0) * px).rgb);
    float bc = luma(texture2D(tModelo, vUv + vec2( 0.0, -1.0) * px).rgb);
    float br = luma(texture2D(tModelo, vUv + vec2( 1.0, -1.0) * px).rgb);
    float gx = -tl - 2.0 * ml - bl + tr + 2.0 * mr + br;
    float gy = -bl - 2.0 * bc - br + tl + 2.0 * tc + tr;
    float lineas = smoothstep(0.12, 0.45, length(vec2(gx, gy))) * m.a;
    vec3 mc = m.a > 0.001 ? m.rgb / m.a : vec3(0.0);
    // Color: hacia el tinte de la escena, un poco menos saturado y más suave,
    // como pintado; y las líneas, oscuras.
    vec3 pintado = mc * uTinte;
    float l = luma(pintado);
    pintado = mix(vec3(l), pintado, 0.9);
    pintado = pow(pintado, vec3(0.95));
    mc = mix(mc, pintado, uTinteMezcla);
    mc *= 1.0 - lineas * uLineas;
    col = col * (1.0 - m.a) + mc * m.a;
    col = mix(col, uContorno, borde * 0.8);
    // Papel: un grano que multiplica toda la imagen (fondo incluido).
    float p = texture2D(tPapel, gl_FragCoord.xy / 256.0).r;
    col *= 1.0 + (p - 0.5) * uPapel * 2.0;
  }
  // Viñeta suave (también en baja: es gratis).
  float v = smoothstep(0.95, 0.35, length((vUv - 0.5) * vec2(1.25, 1.0)));
  col *= mix(1.0, v, uVineta);
  gl_FragColor = vec4(aSRGB(col), 1.0);
}`;

function _crearPost() {
  _ESC.papel = _crearPapel();
  const P = CONFIG.escena.post;
  _ESC.post = new THREE.ShaderMaterial({
    vertexShader: _POST_VERT, fragmentShader: _POST_FRAG,
    depthTest: false, depthWrite: false,
    uniforms: {
      tNoche: { value: null }, tAtardecer: { value: null }, tModelo: { value: null }, tPapel: { value: _ESC.papel },
      uMezcla: { value: 0 }, uTieneNoche: { value: 0 }, uTieneAtardecer: { value: 0 }, uAlta: { value: 1 },
      uRes: { value: new THREE.Vector2(1, 1) },
      uCover: { value: new THREE.Vector4(1, 1, 0, 0) },
      uSombra: { value: new THREE.Vector4(0, 0, 1, 1) }, uSombraFuerza: { value: 0 },
      uPieA: { value: new THREE.Vector4(0, 0, 1, 0) }, uPieB: { value: new THREE.Vector4(0, 0, 1, 0) },
      uTinte: { value: new THREE.Vector3(1, 1, 1) }, uContorno: { value: new THREE.Vector3(0, 0, 0) },
      uContornoPx: { value: P.contornoPx }, uLineas: { value: P.lineas }, uTinteMezcla: { value: P.tinteMezcla },
      uPapel: { value: P.papel }, uVineta: { value: P.vineta },
    },
  });
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), _ESC.post);
  quad.frustumCulled = false;
  _ESC.escenaPost = new THREE.Scene();
  _ESC.escenaPost.add(quad);
  _ESC.camOrto = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
}

function _cargarFondos() {
  const loader = new THREE.TextureLoader();
  for (const [clave, url] of Object.entries(CONFIG.escena.fondos)) {
    loader.load(url, tex => {
      tex.colorSpace = THREE.SRGBColorSpace;   // se muestrea ya en lineal
      tex.minFilter = THREE.LinearFilter; tex.generateMipmaps = false;
      if (clave === 'noche') { _ESC.texNoche = tex; _ESC.post.uniforms.tNoche.value = tex; _ESC.post.uniforms.uTieneNoche.value = 1; }
      else { _ESC.texAtardecer = tex; _ESC.post.uniforms.tAtardecer.value = tex; _ESC.post.uniforms.uTieneAtardecer.value = 1; }
      const img = tex.image;
      if (img?.width && img?.height) {
        const a = img.width / img.height;
        if (Math.abs(a - _ESC.aspectoImg) > 1e-3) { _ESC.aspectoImg = a; recalcularEncuadre(); }
      }
      console.log(`[Escena] fondo "${clave}" cargado (${img?.width}x${img?.height})`);
    }, undefined, () => {
      console.warn(`[Escena] no está el fondo "${clave}" (${url}): se usa el fondo plano oscuro. Ver web/fondos/README.md`);
    });
  }
}

// ── Cover: pantalla <-> uv de la imagen ───────────────────────────────
// u = 0.5 + (x - 0.5)·ku + du ; v = 0.5 + (y - 0.5)·kv + dv  (x, y, u, v en 0..1, y=0 abajo)
function _calcularCover() {
  const a = window.innerWidth / Math.max(1, window.innerHeight);
  const ai = _ESC.aspectoImg, z = CONFIG.escena.zoomFondo;
  let ku = 1, kv = 1;
  if (a > ai) kv = ai / a; else ku = a / ai;
  _ESC.cover.ku = ku / z; _ESC.cover.kv = kv / z;
}
// Punto de la imagen (u, v con v=0 ARRIBA, como en CONFIG) -> fracción de pantalla (x, y con y=0 ARRIBA), sin parallax.
function _imagenAPantalla(u, vArriba) {
  const { ku, kv } = _ESC.cover;
  const vGl = 1 - vArriba;
  return { x: 0.5 + (u - 0.5) / ku, y: 1 - (0.5 + (vGl - 0.5) / kv) };
}

// ── Encuadre: Yoru de pie sobre el suelo pintado ──────────────────────
// La llama recalcularEncuadre() en ventana (carga, remedición por huesos,
// resize, fondo cargado). La cámara está fija: mira de frente al modelo con
// un ligero picado (camaraPitchGrados); la distancia sale de cuánto tiene que
// medir Yoru en la imagen y el sitio de la pantalla, de setViewOffset (la
// técnica de siempre, ver la cabecera de recalcularEncuadre en escena.js).
function encuadreEscenaVentana() {
  _calcularCover();
  const E = CONFIG.escena;
  const fovRad = camera.fov * Math.PI / 180;
  const P = window.piesEscena?.() ?? E.pies;   // con la distancia elegida (ws.js)
  const pies = _imagenAPantalla(P.u, P.v);
  // Alto que tiene que ocupar (fracción de la pantalla) el tramo head->pies.
  const fracAlto = E.alturaImagen * (window.tamanoModelo?.() ?? 1) / _ESC.cover.kv;   // tamanoModelo(): ws.js
  const altoVisible = _modeloAlturaCruda / Math.max(0.05, fracAlto);
  const z = altoVisible / (2 * Math.tan(fovRad / 2));
  const pitch = E.camaraPitchGrados * Math.PI / 180;
  const W = window.innerWidth, H = window.innerHeight;

  const posX = 0;
  camera.position.set(posX, 0, z);
  camera.lookAt(posX, -z * Math.tan(pitch), 0);
  camera.setViewOffset(W, H, (0.5 - pies.x) * W, 0, W, H);
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld(true);
  _alturaVisible = altoVisible;
  _anchoVisible = altoVisible * camera.aspect;

  // Y del modelo tal que la suela proyecte en la línea del suelo (pies.y).
  // La proyección con picado no es lineal: unas iteraciones de la secante.
  const suelaLocal = (_modeloCentroLocal - _modeloAlturaLocal / 2) - E.tobilloSobreSuelo * _modeloAlturaCruda;
  const objetivoNdc = 1 - 2 * pies.y;
  const v = new THREE.Vector3();
  const ndcDe = y => v.set(posX, y, 0).project(camera).y;
  let y0 = -altoVisible * 0.4, y1 = 0, f0 = ndcDe(y0) - objetivoNdc, f1 = ndcDe(y1) - objetivoNdc;
  for (let i = 0; i < 8 && Math.abs(f1) > 1e-5; i++) {
    const y2 = y1 - f1 * (y1 - y0) / ((f1 - f0) || 1e-6);
    y0 = y1; f0 = f1; y1 = y2; f1 = ndcDe(y1) - objetivoNdc;
  }
  _ESC.sueloY = y1;
  _modeloPositionY = y1 - suelaLocal;
  if (vrm) { vrm.scene.position.x = posX; vrm.scene.position.y = _modeloPositionY; }
  console.log(`[Encuadre] escena: pies en pantalla (${pies.x.toFixed(3)}, ${pies.y.toFixed(3)}) · z=${z.toFixed(3)} `
            + `alto visible=${altoVisible.toFixed(3)}u · suelo y=${y1.toFixed(3)} position.y=${_modeloPositionY.toFixed(3)} `
            + `(altura huesos ${_modeloAlturaCruda.toFixed(3)}u)`);
}

// ── Luces a juego con el fondo ────────────────────────────────────────
const _cA = new THREE.Color(), _cB = new THREE.Color();
function _aplicarLucesEscena(m) {
  const N = CONFIG.escena.luces.noche, A = CONFIG.escena.luces.atardecer;
  const mezclar = (luz, clave) => {
    luz.color.copy(_cA.setHex(N[clave].color)).lerp(_cB.setHex(A[clave].color), m);
    luz.intensity = lerp(N[clave].intensity, A[clave].intensity, m);
    if (N[clave].pos) luz.position.set(...N[clave].pos.map((p, i) => lerp(p, A[clave].pos[i], m)));
  };
  mezclar(ambientLight, 'ambient'); mezclar(keyLight, 'key'); mezclar(fillLight, 'fill'); mezclar(rimLight, 'rim');
  const u = _ESC.post.uniforms;
  u.uTinte.value.set(...N.tinte.map((t, i) => lerp(t, A.tinte[i], m)));
  u.uContorno.value.set(...N.contorno.map((t, i) => lerp(t, A.contorno[i], m)));
}

// ── Parallax ──────────────────────────────────────────────────────────
window.addEventListener('pointermove', e => {
  if (ES_ESCRITORIO) return;
  _ESC.ultimoRaton = performance.now();
  const P = CONFIG.escena.parallax;
  // El fondo se va un poco al lado contrario del ratón (el "ojo" se mueve hacia él).
  _ESC.parallaxObjetivo.set(-(e.clientX / window.innerWidth - 0.5) * 2 * P.amp,
                             (e.clientY / window.innerHeight - 0.5) * 2 * P.amp * 0.6);
});
function _actualizarParallax(dt, t) {
  const P = CONFIG.escena.parallax;
  if ((performance.now() - _ESC.ultimoRaton) / 1000 > P.quietoS) {
    const w = 2 * Math.PI / P.derivaPeriodoS;
    _ESC.parallaxObjetivo.set(Math.sin(t * w) * P.derivaAmp, Math.sin(t * w * 0.73 + 1.3) * P.derivaAmp * 0.5);
  }
  _ESC.parallax.lerp(_ESC.parallaxObjetivo, 1 - Math.exp(-dt * P.suavizado));
}

// ── Sombra de contacto ──────────────────────────────────────────────
// Un halo ancho bajo los dos pies y un núcleo oscuro bajo cada uno, sobre el
// suelo (sueloY). Se apaga cuando el pie se levanta (saltos, piernas colgando).
const _vPie = new THREE.Vector3(), _vPie2 = new THREE.Vector3(), _vProy = new THREE.Vector3();
function _aPx(v, bufW, bufH) { v.project(camera); return [(v.x * 0.5 + 0.5) * bufW, (v.y * 0.5 + 0.5) * bufH]; }
function _actualizarSombra(bufW, bufH) {
  const S = CONFIG.escena.sombra;
  const lf = vrm?.humanoid?.getRawBoneNode('leftFoot'), rf = vrm?.humanoid?.getRawBoneNode('rightFoot');
  if (!lf || !rf || !vrm.scene.visible) { _ESC.sombra.fuerza = 0; _ESC.pies = null; return; }
  lf.getWorldPosition(_vPie); rf.getWorldPosition(_vPie2);
  const H = _modeloAlturaCruda, tobillo = CONFIG.escena.tobilloSobreSuelo * H;
  const desvanece = y => clamp(1 - (y - tobillo - _ESC.sueloY) / (S.altoDesvanece * H), 0, 1);
  const fA = desvanece(_vPie.y), fB = desvanece(_vPie2.y);
  const cx = (_vPie.x + _vPie2.x) / 2, cz = (_vPie.z + _vPie2.z) / 2;
  const [px, py] = _aPx(_vProy.set(cx, _ESC.sueloY, cz), bufW, bufH);
  const sep = Math.abs(_vPie.x - _vPie2.x);
  const [qx] = _aPx(_vProy.set(cx + S.radio * H + sep * 0.5, _ESC.sueloY, cz), bufW, bufH);
  const rx = Math.abs(qx - px);
  Object.assign(_ESC.sombra, { x: px, y: py, rx, ry: rx * S.achatado, fuerza: S.fuerza * Math.max(fA, fB) * 0.55 });
  // Núcleo de cada pie: un poco por delante del tobillo (la planta).
  const pie = (v, f) => {
    const [x, y] = _aPx(_vProy.set(v.x, _ESC.sueloY, v.z + 0.03 * H), bufW, bufH);
    const [x2] = _aPx(_vProy.set(v.x + S.radioPie * H, _ESC.sueloY, v.z + 0.03 * H), bufW, bufH);
    return [x, y, Math.max(2, Math.abs(x2 - x)), S.fuerzaPie * f];
  };
  _ESC.pies = [pie(_vPie, fA), pie(_vPie2, fB)];
}

// ── Frame ─────────────────────────────────────────────────────────────
let _ultimoChequeoHora = 0;
function dibujarVentana(dt, t) {
  if (!_ESC.listo) return renderer.render(scene, camera);
  const ahora = performance.now();
  if (ahora - _ultimoChequeoHora > 30000) { _ultimoChequeoHora = ahora; _actualizarObjetivoEscena(); }
  const paso = dt / CONFIG.escena.fundidoS;
  _ESC.mezcla = _ESC.mezclaObjetivo > _ESC.mezcla ? Math.min(_ESC.mezclaObjetivo, _ESC.mezcla + paso)
                                                  : Math.max(_ESC.mezclaObjetivo, _ESC.mezcla - paso);
  const m = _ESC.mezcla * _ESC.mezcla * (3 - 2 * _ESC.mezcla);
  _aplicarLucesEscena(m);
  _actualizarParallax(dt, t);

  const buf = renderer.getDrawingBufferSize(new THREE.Vector2());
  _actualizarSombra(buf.x, buf.y);
  const u = _ESC.post.uniforms;
  u.uMezcla.value = m;
  u.uRes.value.copy(buf);
  u.uCover.value.set(_ESC.cover.ku, _ESC.cover.kv, _ESC.parallax.x, _ESC.parallax.y);
  u.uSombra.value.set(_ESC.sombra.x, _ESC.sombra.y, _ESC.sombra.rx, _ESC.sombra.ry);
  u.uSombraFuerza.value = _ESC.sombra.fuerza;
  if (_ESC.pies) { u.uPieA.value.set(..._ESC.pies[0]); u.uPieB.value.set(..._ESC.pies[1]); }
  else { u.uPieA.value.w = u.uPieB.value.w = 0; }

  if (_ESC.calidad === 'alta') {
    if (!_ESC.rt) {
      // Media precisión si se puede dibujar en ella (menos bandas en lo oscuro).
      const flotante = renderer.extensions.has('EXT_color_buffer_float') || renderer.extensions.has('EXT_color_buffer_half_float');
      _ESC.rt = new THREE.WebGLRenderTarget(buf.x, buf.y, { samples: 4, type: flotante ? THREE.HalfFloatType : THREE.UnsignedByteType });
      console.log(`[Escena] render target del modelo ${buf.x}x${buf.y} (MSAA 4, ${flotante ? 'half float' : '8 bits'})`);
    } else if (_ESC.rt.width !== buf.x || _ESC.rt.height !== buf.y) _ESC.rt.setSize(buf.x, buf.y);
    renderer.setRenderTarget(_ESC.rt);
    renderer.setClearColor(0x000000, 0);
    renderer.clear();
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    u.tModelo.value = _ESC.rt.texture;
    u.uAlta.value = 1;
    renderer.render(_ESC.escenaPost, _ESC.camOrto);
  } else {
    u.uAlta.value = 0;
    renderer.autoClear = false;
    renderer.clear();
    renderer.render(_ESC.escenaPost, _ESC.camOrto);
    renderer.clearDepth();
    renderer.render(scene, camera);
    renderer.autoClear = true;
  }
}

if (!ES_ESCRITORIO) {
  scene.background = null;
  _crearPost();
  _cargarFondos();
  _actualizarObjetivoEscena(false);
  _ESC.mezcla = _ESC.mezclaObjetivo;   // al abrir, sin fundido
  _calcularCover();
  _ESC.listo = true;
  console.log(`[Escena] lista: ${escenaEfectiva()} (auto por la hora), calidad ${_ESC.calidad}`);
}
