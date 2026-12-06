// web/avatar/koro.js — motor propio para modelos «koro» (marionetas 2D por piezas).
// Script CLÁSICO (ver web/avatar/README.md). Lo carga el motor Live2D cuando el modelo
// es un .koro.bin; también funciona en Node (sin el dibujo) para las pruebas.
//
// Un modelo koro es una marioneta como las de Live2D (mismo tipo de datos que un moc3 de
// Cubism 4.2, pasados a JSON + un binario), pero no hay .moc3: el Cubism Core no lo
// carga y todo lo hace este archivo, cada frame:
//   1. Parámetros: perillas con valor (ParamAngleX, ParamEyeLOpen...), que ponen los
//      movimientos, las expresiones, la mirada, la respiración, la física y el motor.
//   2. Keyforms: cada pieza tiene formas clave en una rejilla de valores de parámetros;
//      se interpola (multilineal) entre las que rodean a los valores actuales.
//   3. Deformadores encadenados (padre antes que hijo): warp = rejilla que dobla lo que
//      tiene dentro (coordenadas 0..1 dentro de ella); rotación = gira, escala y mueve
//      (coordenadas en px). Todo acaba en el espacio raíz (unidades, Y hacia arriba).
//      Blend shapes (sumas por parámetro, con restricciones) y glue (pegar vértices de
//      dos mallas) van por encima.
//   4. Física: péndulos de partículas por grupo (formato physics3 de Cubism).
//   5. Dibujo en WebGL: cada malla con su textura, en orden de dibujo, con opacidad,
//      máscaras (stencil), modos normal/suma/multiplicar y alfa premultiplicado.
//
// El contenedor .koro.bin: uint32 (LE) = largo de un JSON índice, el JSON, y los archivos
// detrás ("parts": ruta, desplazamiento, largo, tipo y codificación "x"). El binario del
// modelo va codificado "s4d8": bytes barajados en 4 planos (el byte k de cada elemento de
// 4 bytes, plano tras plano) y cada plano con diferencias de 8/4 = 2 bytes de paso.
"use strict";

const Koro = (() => {
  // ═══════════════════════════════════════════════════
  // CONTENEDOR
  // ═══════════════════════════════════════════════════
  function descodificar(datos, x) {
    const m = /^s(\d+)d(\d+)$/.exec(x);
    if (!m) throw new Error(`codificación desconocida "${x}"`);
    const k = +m[1], paso = +m[2] / k;
    if (!(k > 0) || !Number.isInteger(paso) || paso < 1) throw new Error(`codificación "${x}" no válida`);
    const n = datos.length, q = Math.floor(n / k), out = new Uint8Array(n), plano = new Uint8Array(q);
    for (let j = 0; j < k; j++) {
      plano.set(datos.subarray(j * q, (j + 1) * q));
      for (let i = paso; i < q; i++) plano[i] = (plano[i] + plano[i - paso]) & 255;
      for (let i = 0; i < q; i++) out[i * k + j] = plano[i];
    }
    out.set(datos.subarray(q * k), q * k);
    return out;
  }

  function leerContenedor(buf) {
    const n = new DataView(buf).getUint32(0, true);
    const indice = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
    if (!/^koro-vault\//.test(indice.format ?? '')) throw new Error(`no es un contenedor koro (${indice.format})`);
    const base = 4 + n, archivos = new Map();
    for (const p of indice.parts ?? []) {
      if (p.o < 0 || base + p.o + p.n > buf.byteLength) throw new Error(`el archivo ${p.p} se sale del contenedor`);
      let datos = new Uint8Array(buf, base + p.o, p.n);
      if (p.x) datos = descodificar(datos, p.x);
      archivos.set(p.p, { datos, tipo: p.t });
    }
    const json = ruta => {
      const a = archivos.get(ruta);
      return a ? JSON.parse(new TextDecoder().decode(a.datos)) : null;
    };
    return { indice, archivos, json };
  }

  // ═══════════════════════════════════════════════════
  // EL MODELO: parámetros, keyforms y deformación
  // ═══════════════════════════════════════════════════
  const WARP = 0, ROTACION = 1;

  // Cuánto se cae de una pieza cuando otra pieza la "empuja" por fuera de la rejilla de
  // un warp: hasta 2 celdas enteras (0..1 = la rejilla) se interpola entre el borde y la
  // afín de las cuatro esquinas; más lejos, solo la afín (como Cubism).
  const FUERA_CERCA = 2;

  class Modelo {
    constructor(korig, bin, ajuste) {
      const L = korig.canvas;
      this.ppu = L.pixels_per_unit; this.origenX = L.origin_x; this.origenY = L.origin_y;
      this.ancho = L.width; this.alto = L.height;
      this.bin = bin;
      const f32 = (o, n) => new Float32Array(bin.buffer, bin.byteOffset + o, n);

      // Parámetros (con los topes del ajuste del autor, si los trae).
      const P = korig.parameters;
      this.ids = P.map(p => p.id);
      this.indice = new Map(this.ids.map((id, i) => [id, i]));
      this.min = Float32Array.from(P, p => p.min);
      this.max = Float32Array.from(P, p => p.max);
      this.defecto = Float32Array.from(P, p => p.default);
      this.repetir = P.map(p => !!p.repeat);
      for (const [id, c] of Object.entries(ajuste?.param_clamps ?? {})) {
        const i = this.indice.get(id);
        if (i == null) continue;
        if (c.min != null) this.min[i] = Math.max(this.min[i], c.min);
        if (c.max != null) this.max[i] = Math.min(this.max[i], c.max);
      }
      this.valores = Float32Array.from(this.defecto);
      this.guardados = Float32Array.from(this.defecto);

      // Ligaduras: parámetro + sus valores clave. Cada frame: (i, t) por ligadura.
      const lig = pb => ({ p: pb.param, claves: Float32Array.from(pb.keys) });
      this.ligaduras = korig.parameter_bindings.map(lig);
      this._ligI = new Int32Array(this.ligaduras.length);
      this._ligT = new Float32Array(this.ligaduras.length);
      this.rejillas = korig.keyform_bindings;   // [[ligadura...]] (la primera varía más rápido)
      this._esq = this.rejillas.map(() => ({ n: 0, k: new Int32Array(1 << 8), w: new Float32Array(1 << 8) }));

      // Deformadores (vienen con el padre antes que el hijo).
      this.deformadores = korig.deformers.map((d, i) => {
        if (d.parent_deformer >= i) throw new Error(`deformador ${d.id}: el padre va detrás`);
        const base = { id: d.id, padre: d.parent_deformer, rejilla: d.keyform_binding, opac: 1, escala: 1, bs: [] };
        if (d.type === 'warp') {
          const n = d.cp * 2;
          if (d.cp !== (d.rows + 1) * (d.cols + 1)) throw new Error(`warp ${d.id}: ${d.cp} puntos para ${d.rows}x${d.cols}`);
          return { ...base, tipo: WARP, filas: d.rows, cols: d.cols, quad: d.quad !== false,
                   kf: d.keyforms.map(k => ({ opac: k.opacity, pos: f32(k.pos, n) })),
                   local: new Float32Array(n), pts: new Float32Array(n), afin: new Float32Array(6) };
        }
        if (d.type === 'rotation') {
          return { ...base, tipo: ROTACION, baseAng: d.base_angle ?? 0,
                   kf: d.keyforms.map(k => ({ opac: k.opacity, ang: k.angle, ox: k.ox, oy: k.oy, esc: k.scale,
                                              rx: !!k.rx, ry: !!k.ry })),
                   ox: 0, oy: 0, ang: 0, cos: 1, sin: 0, rx: 1, ry: 1 };
        }
        throw new Error(`deformador ${d.id}: tipo ${d.type} desconocido`);
      });

      // Mallas: UV e índices fijos; posiciones por keyform.
      let total = 0;
      this.mallas = korig.art_meshes.map(a => {
        const n = a.vcount * 2;
        const m = {
          id: a.id, padre: a.parent_deformer, rejilla: a.keyform_binding, textura: a.texture, mezcla: a.blend,
          mascaras: a.masks ?? [], invertida: !!a.inverted, nv: a.vcount, base: total,
          uv: f32(a.uv, n), indices: new Uint16Array(bin.buffer, bin.byteOffset + a.idx, a.idx_n),
          kf: a.keyforms.map(k => ({ opac: k.opacity, orden: k.draw_order, pos: f32(k.pos, n) })),
          local: new Float32Array(n), raiz: new Float32Array(n),
          opac: 1, orden: 500, bs: [],
        };
        total += a.vcount;
        return m;
      });
      this.totalVertices = total;
      this.px = new Float32Array(total * 2);   // posiciones finales en px del lienzo (Y hacia abajo)
      this.indiceMalla = new Map(this.mallas.map((m, i) => [m.id, i]));
      // Orden: la lista del grupo de dibujo; a igual valor, el de la lista (orden estable).
      const objs = korig.draw_order_objects;
      this.listaDibujo = objs.indices.filter((_, i) => objs.types[i] === 0);
      this.orden = Int32Array.from(this.listaDibujo);

      // Blend shapes: deltas por ligadura propia, con restricciones por otros parámetros.
      const B = korig.blend_shapes ?? {};
      const bsLig = (B.param_bindings ?? []).map(lig);
      const prep = (obj, n, b) => obj.bs.push({
        lig: bsLig[b.pb], deltas: b.keyforms.map(o => f32(o, n)),
        restr: (b.constraints ?? []).map(c => ({ p: c.param, claves: Float32Array.from(c.keys), pesos: Float32Array.from(c.weights) })),
      });
      for (const t of B.meshes ?? []) { const m = this.mallas[t.target]; t.bindings.forEach(b => prep(m, m.nv * 2, b)); }
      // (el índice de un warp cuenta solo los warps, no las rotaciones)
      const warps = this.deformadores.filter(d => d.tipo === WARP);
      for (const t of B.warps ?? []) { const d = warps[t.target]; t.bindings.forEach(b => prep(d, d.local.length, b)); }
      if ((B.rotations ?? []).length) console.warn('[Koro] blend shapes de rotaciones: no soportados, se ignoran');

      // Glue: pares de vértices de dos mallas que se mueven juntos.
      this.glue = (korig.glue ?? []).map(g => ({
        a: g.a, b: g.b, rejilla: g.keyform_binding, pares: Int32Array.from(g.pos), pesos: Float32Array.from(g.w),
        kf: g.intensities.map(v => ({ v })),
      }));
      this._tmp = new Float32Array(4);
    }

    // ── Parámetros (los topes como Cubism: se recortan al escribir) ──
    tope(i, v) {
      if (this.repetir[i]) {
        const a = this.min[i], b = this.max[i], r = b - a;
        return r > 0 ? a + ((((v - a) % r) + r) % r) : a;
      }
      return v < this.min[i] ? this.min[i] : v > this.max[i] ? this.max[i] : v;
    }
    poner(id, v, peso = 1) {
      const i = this.indice.get(id);
      if (i == null) return;
      this.valores[i] = this.tope(i, peso >= 1 ? v : this.valores[i] * (1 - peso) + v * peso);
    }
    sumar(id, v, peso = 1) { const i = this.indice.get(id); if (i != null) this.valores[i] = this.tope(i, this.valores[i] + v * peso); }
    multiplicar(id, v, peso = 1) { const i = this.indice.get(id); if (i != null) this.valores[i] = this.tope(i, this.valores[i] * (1 + (v - 1) * peso)); }
    valor(id) { const i = this.indice.get(id); return i == null ? 0 : this.valores[i]; }
    guardar() { this.guardados.set(this.valores); }
    restaurar() { this.valores.set(this.guardados); }

    // ── Interpolación ──
    _posicion(lig, v) {   // -> [i, t] sobre las claves (sin extrapolar, como Cubism)
      const c = lig.claves, n = c.length;
      if (n < 2 || v <= c[0]) return [0, 0];
      if (v >= c[n - 1]) return [n - 1, 0];
      let i = 0;
      while (i < n - 2 && v >= c[i + 1]) i++;
      return [i, (v - c[i]) / (c[i + 1] - c[i])];
    }
    _esquinas() {
      for (let j = 0; j < this.ligaduras.length; j++) {
        const L = this.ligaduras[j], [i, t] = this._posicion(L, this.valores[L.p]);
        this._ligI[j] = i; this._ligT[j] = t;
      }
      for (let r = 0; r < this.rejillas.length; r++) {
        const e = this._esq[r];
        e.n = 1; e.k[0] = 0; e.w[0] = 1;
        let paso = 1;
        for (const j of this.rejillas[r]) {
          const i = this._ligI[j], t = this._ligT[j], n = e.n;
          if (t > 0) {
            for (let q = 0; q < n; q++) {
              e.k[n + q] = e.k[q] + (i + 1) * paso; e.w[n + q] = e.w[q] * t;
              e.k[q] += i * paso; e.w[q] *= 1 - t;
            }
            e.n = n * 2;
          } else {
            for (let q = 0; q < n; q++) e.k[q] += i * paso;
          }
          paso *= this.ligaduras[j].claves.length;
        }
      }
    }
    // Suma ponderada de arrays de las keyforms de una rejilla.
    _mezclar(r, kf, campo, out) {
      const e = this._esq[r];
      out.fill(0);
      for (let q = 0; q < e.n; q++) {
        const src = kf[e.k[q]][campo], w = e.w[q];
        if (w === 1) { out.set(src); return; }
        for (let i = 0; i < out.length; i++) out[i] += src[i] * w;
      }
    }
    _escalar(r, kf, campo) {
      const e = this._esq[r];
      let s = 0;
      for (let q = 0; q < e.n; q++) s += kf[e.k[q]][campo] * e.w[q];
      return s;
    }
    _blendShapes(obj) {
      for (const b of obj.bs) {
        let peso = 1;
        for (const c of b.restr) {
          const [i, t] = this._posicion(c, this.valores[c.p]);
          peso *= t > 0 ? c.pesos[i] * (1 - t) + c.pesos[i + 1] * t : c.pesos[i];
        }
        if (peso <= 0) continue;
        const [i, t] = this._posicion(b.lig, this.valores[b.lig.p]);
        const d0 = b.deltas[i], d1 = t > 0 ? b.deltas[i + 1] : null, L = obj.local;
        for (let k = 0; k < L.length; k++) L[k] += peso * (d1 ? d0[k] * (1 - t) + d1[k] * t : d0[k]);
      }
    }

    // ── Transformaciones ──
    // Puntos de un deformador (en su espacio local) -> espacio raíz. src y dst pueden ser el mismo array.
    transformar(d, src, dst, n) {
      if (d.tipo === ROTACION) {
        // (x, y) escalado y reflejado, girado y movido al origen.
        const sx = d.escala * d.rx, sy = d.escala * d.ry;
        const a = d.cos * sx, b = -d.sin * sy, c = d.sin * sx, e = d.cos * sy;
        for (let k = 0; k < n * 2; k += 2) {
          const x = src[k], y = src[k + 1];
          dst[k] = a * x + b * y + d.ox;
          dst[k + 1] = c * x + e * y + d.oy;
        }
        return;
      }
      const C = d.cols, R = d.filas, W = C + 1, P = d.pts, A = d.afin, quad = d.quad;
      for (let k = 0; k < n * 2; k += 2) {
        const u = src[k], v = src[k + 1];
        if (u >= 0 && u <= 1 && v >= 0 && v <= 1) {
          const fx = u * C, fy = v * R;
          const ci = Math.min(Math.floor(fx), C - 1), fi = Math.min(Math.floor(fy), R - 1);
          const tx = fx - ci, ty = fy - fi;
          const a = (fi * W + ci) * 2, b = a + 2, c = a + W * 2, e = c + 2;
          if (quad) {
            const w00 = (1 - tx) * (1 - ty), w10 = tx * (1 - ty), w01 = (1 - tx) * ty, w11 = tx * ty;
            dst[k] = w00 * P[a] + w10 * P[b] + w01 * P[c] + w11 * P[e];
            dst[k + 1] = w00 * P[a + 1] + w10 * P[b + 1] + w01 * P[c + 1] + w11 * P[e + 1];
          } else if (tx + ty <= 1) {
            dst[k] = P[a] + (P[b] - P[a]) * tx + (P[c] - P[a]) * ty;
            dst[k + 1] = P[a + 1] + (P[b + 1] - P[a + 1]) * tx + (P[c + 1] - P[a + 1]) * ty;
          } else {
            dst[k] = P[e] + (P[c] - P[e]) * (1 - tx) + (P[b] - P[e]) * (1 - ty);
            dst[k + 1] = P[e + 1] + (P[c + 1] - P[e + 1]) * (1 - tx) + (P[b + 1] - P[e + 1]) * (1 - ty);
          }
          continue;
        }
        if (u < -FUERA_CERCA || u > 1 + FUERA_CERCA || v < -FUERA_CERCA || v > 1 + FUERA_CERCA) {
          dst[k] = A[0] + u * A[2] + v * A[4];
          dst[k + 1] = A[1] + u * A[3] + v * A[5];
          continue;
        }
        // Cerca de la rejilla: una celda virtual entre su borde y la afín.
        let u0, u1, i0, i1, v0, v1, j0, j1;
        if (u < 0) { u0 = -FUERA_CERCA; u1 = 0; i0 = -1; i1 = 0; }
        else if (u > 1) { u0 = 1; u1 = 1 + FUERA_CERCA; i0 = C; i1 = -1; }
        else { const ci = Math.min(Math.floor(u * C), C - 1); u0 = ci / C; u1 = (ci + 1) / C; i0 = ci; i1 = ci + 1; }
        if (v < 0) { v0 = -FUERA_CERCA; v1 = 0; j0 = -1; j1 = 0; }
        else if (v > 1) { v0 = 1; v1 = 1 + FUERA_CERCA; j0 = R; j1 = -1; }
        else { const fi = Math.min(Math.floor(v * R), R - 1); v0 = fi / R; v1 = (fi + 1) / R; j0 = fi; j1 = fi + 1; }
        const tx = (u - u0) / (u1 - u0), ty = (v - v0) / (v1 - v0);
        let x = 0, y = 0;
        const esquina = (i, j, uu, vv, w) => {
          if (w === 0) return;
          if (i >= 0 && j >= 0) { const o = (j * W + i) * 2; x += P[o] * w; y += P[o + 1] * w; }
          else { x += (A[0] + uu * A[2] + vv * A[4]) * w; y += (A[1] + uu * A[3] + vv * A[5]) * w; }
        };
        esquina(i0, j0, u0, v0, (1 - tx) * (1 - ty));
        esquina(i1, j0, u1, v0, tx * (1 - ty));
        esquina(i0, j1, u0, v1, (1 - tx) * ty);
        esquina(i1, j1, u1, v1, tx * ty);
        dst[k] = x; dst[k + 1] = y;
      }
    }

    _prepararWarp(d) {
      this._mezclar(d.rejilla, d.kf, 'pos', d.local);
      this._blendShapes(d);
      d.opac = this._escalar(d.rejilla, d.kf, 'opac');
      if (d.padre >= 0) {
        const p = this.deformadores[d.padre];
        this.transformar(p, d.local, d.pts, d.local.length / 2);
        d.opac *= p.opac; d.escala = p.escala;
      } else {
        d.pts.set(d.local); d.escala = 1;
      }
      // Afín de las cuatro esquinas: origen y ejes por unidad de u y de v.
      const C = d.cols, W = C + 1, P = d.pts, A = d.afin;
      const a = 0, b = C * 2, c = d.filas * W * 2, e = c + C * 2;
      const ux = (P[b] - P[a] + P[e] - P[c]) / 2, uy = (P[b + 1] - P[a + 1] + P[e + 1] - P[c + 1]) / 2;
      const vx = (P[c] - P[a] + P[e] - P[b]) / 2, vy = (P[c + 1] - P[a + 1] + P[e + 1] - P[b + 1]) / 2;
      A[0] = (P[a] + P[b] + P[c] + P[e]) / 4 - (ux + vx) / 2;
      A[1] = (P[a + 1] + P[b + 1] + P[c + 1] + P[e + 1]) / 4 - (uy + vy) / 2;
      A[2] = ux; A[3] = uy; A[4] = vx; A[5] = vy;
    }

    // Una rotación dentro de otro deformador: su origen pasa por el padre, y el ángulo se
    // corrige con lo que el padre gira en ese punto (una flecha "hacia arriba" del espacio
    // del padre, transformada); la escala se acumula (la de un warp es la de su padre).
    _prepararRotacion(d) {
      const r = d.rejilla, kf = d.kf;
      let ang = this._escalar(r, kf, 'ang'), ox = this._escalar(r, kf, 'ox'), oy = this._escalar(r, kf, 'oy');
      let esc = this._escalar(r, kf, 'esc');
      d.opac = this._escalar(r, kf, 'opac');
      const k0 = kf[this._esq[r].k[0]];
      d.rx = k0.rx ? -1 : 1; d.ry = k0.ry ? -1 : 1;
      let giro = 0;
      if (d.padre >= 0) {
        const p = this.deformadores[d.padre], T = this._tmp;
        let delta = p.tipo === WARP ? 0.1 : 10;
        for (let intento = 0; intento < 6; intento++) {
          T[0] = ox; T[1] = oy; T[2] = ox; T[3] = oy + delta;
          this.transformar(p, T, T, 2);
          const dx = T[2] - T[0], dy = T[3] - T[1];
          if (dx * dx + dy * dy > 1e-12) { giro = Math.atan2(dy, dx) - Math.PI / 2; break; }
          delta *= 10;
        }
        T[0] = ox; T[1] = oy;
        this.transformar(p, T, T, 1);
        ox = T[0]; oy = T[1];
        esc *= p.escala;
        d.opac *= p.opac;
      }
      d.ox = ox; d.oy = oy; d.escala = esc;
      d.ang = (ang + d.baseAng) * Math.PI / 180 + giro;
      d.cos = Math.cos(d.ang); d.sin = Math.sin(d.ang);
    }

    // Recalcula toda la marioneta con los valores actuales de los parámetros.
    actualizar() {
      this._esquinas();
      for (const d of this.deformadores) {
        if (d.tipo === WARP) this._prepararWarp(d); else this._prepararRotacion(d);
      }
      for (const m of this.mallas) {
        this._mezclar(m.rejilla, m.kf, 'pos', m.local);
        this._blendShapes(m);
        m.opac = this._escalar(m.rejilla, m.kf, 'opac');
        m.orden = Math.round(this._escalar(m.rejilla, m.kf, 'orden'));   // entero, como Cubism: si no, el
        // ruido de la interpolación (499,9999 / 500,0001) rompe los empates y cambia las capas
        if (m.padre >= 0) {
          const p = this.deformadores[m.padre];
          this.transformar(p, m.local, m.raiz, m.nv);
          m.opac *= p.opac;
        } else {
          m.raiz.set(m.local);
        }
      }
      for (const g of this.glue) {
        const I = this._escalar(g.rejilla, g.kf, 'v');
        if (I <= 0) continue;
        const A = this.mallas[g.a].raiz, B = this.mallas[g.b].raiz;
        for (let q = 0; q < g.pares.length; q += 2) {
          const ia = g.pares[q] * 2, ib = g.pares[q + 1] * 2, wa = g.pesos[q], wb = g.pesos[q + 1];
          for (let c = 0; c < 2; c++) {
            const obj = A[ia + c] * wa + B[ib + c] * wb;
            A[ia + c] += (obj - A[ia + c]) * I;
            B[ib + c] += (obj - B[ib + c]) * I;
          }
        }
      }
      const ppu = this.ppu, ox = this.origenX, oy = this.origenY, px = this.px;
      for (const m of this.mallas) {
        const R = m.raiz;
        for (let k = 0, o = m.base * 2; k < R.length; k += 2, o += 2) {
          px[o] = ox + R[k] * ppu;
          px[o + 1] = oy + R[k + 1] * ppu;
        }
      }
      // Orden de dibujo: de menor a mayor; a igual valor, el de la lista del modelo.
      const M = this.mallas, lista = this.listaDibujo, ord = this.orden;
      ord.set(lista);
      const pos = this._posLista ??= (() => { const p = new Int32Array(M.length); lista.forEach((m, i) => { p[m] = i; }); return p; })();
      const a = Array.from(ord).sort((x, y) => (M[x].orden - M[y].orden) || (pos[x] - pos[y]));
      ord.set(a);
    }

    // Vértices de una malla en px del lienzo (copia).
    vertices(i) {
      const m = this.mallas[i];
      return this.px.slice(m.base * 2, (m.base + m.nv) * 2);
    }
  }

  // ═══════════════════════════════════════════════════
  // FÍSICA (formato physics3 de Cubism; el algoritmo de su framework, escrito de nuevo)
  // ═══════════════════════════════════════════════════
  // Por grupo: entradas (parámetros -> traslación X/Y o ángulo de la raíz de un péndulo
  // de partículas), las partículas se mueven con gravedad, retardo y movilidad, y las
  // salidas son el ángulo de cada tramo -> parámetros (pelo, ropa, accesorios).
  const RESISTENCIA_AIRE = 5, UMBRAL_MOVIMIENTO = 0.001, MAX_DT = 5;
  const dirARad = (fx, fy, tx, ty) => {
    let r = Math.atan2(ty, tx) - Math.atan2(fy, fx);
    while (r < -Math.PI) r += 2 * Math.PI;
    while (r > Math.PI) r -= 2 * Math.PI;
    return r;
  };
  function normalizar(v, pmin, pmax, nmin, nmax, ndef, invertida) {
    const maxV = Math.max(pmax, pmin), minV = Math.min(pmax, pmin);
    v = Math.min(maxV, Math.max(minV, v));
    const nMin = Math.min(nmin, nmax), nMax = Math.max(nmin, nmax), medio = minV + (maxV - minV) / 2;
    const d = v - medio;
    let r = ndef;
    if (d > 0 && maxV - medio !== 0) r = d * ((nMax - ndef) / (maxV - medio)) + ndef;
    else if (d < 0 && minV - medio !== 0) r = d * ((nMin - ndef) / (minV - medio)) + ndef;
    return invertida ? r : -r;
  }

  class Fisica {
    constructor(json, modelo) {
      const M = json.Meta ?? {};
      this.fps = M.Fps > 0 ? M.Fps : 0;
      const G = M.EffectiveForces?.Gravity ?? { X: 0, Y: -1 }, V = M.EffectiveForces?.Wind ?? { X: 0, Y: 0 };
      this.grav = { x: G.X, y: G.Y }; this.viento = { x: V.X, y: V.Y };
      this.modelo = modelo;
      const idx = id => modelo.indice.get(id) ?? -1;
      this.grupos = (json.PhysicsSettings ?? []).map(s => {
        const N = s.Normalization;
        const parts = s.Vertices.map(v => ({ mov: v.Mobility, retardo: v.Delay, acel: v.Acceleration, radio: v.Radius,
          x: 0, y: 0, ux: 0, uy: 0, vx: 0, vy: 0, gx: 0, gy: 1 }));
        for (let i = 1; i < parts.length; i++) { parts[i].y = parts[i - 1].y + parts[i].radio; }
        for (const p of parts) { p.ux = p.x; p.uy = p.y; }
        return {
          entradas: s.Input.map(e => ({ p: idx(e.Source.Id), tipo: e.Type, peso: e.Weight / 100, refl: !!e.Reflect })).filter(e => e.p >= 0),
          salidas: s.Output.map(o => ({ p: idx(o.Destination.Id), tipo: o.Type, vi: o.VertexIndex, escala: o.Scale,
                                        peso: o.Weight / 100, refl: !!o.Reflect, prev: 0, act: 0 })).filter(o => o.p >= 0),
          parts,
          npos: { min: N.Position.Minimum, def: N.Position.Default, max: N.Position.Maximum },
          nang: { min: N.Angle.Minimum, def: N.Angle.Default, max: N.Angle.Maximum },
        };
      });
      this.resto = 0;
      this.cache = null;       // valores de entrada suavizados entre pasos fijos
    }

    _salidaValor(o, parts) {
      const i = o.vi;
      const tx = parts[i].x - parts[i - 1].x, ty = parts[i].y - parts[i - 1].y;
      let v;
      if (o.tipo === 'X') v = tx;
      else if (o.tipo === 'Y') v = ty;
      else {
        let gx, gy;
        if (i >= 2) { gx = parts[i - 1].x - parts[i - 2].x; gy = parts[i - 1].y - parts[i - 2].y; }
        else { gx = -this.grav.x; gy = -this.grav.y; }
        v = dirARad(gx, gy, tx, ty);
      }
      return o.refl ? -v : v;
    }
    _escribir(arr, o, valor) {
      const m = this.modelo;
      let v = valor * o.escala;
      if (v < m.min[o.p]) v = m.min[o.p]; else if (v > m.max[o.p]) v = m.max[o.p];
      arr[o.p] = o.peso >= 1 ? v : arr[o.p] * (1 - o.peso) + v * o.peso;
    }

    _paso(g, vals, dt) {
      const m = this.modelo;
      let tx = 0, ty = 0, ang = 0;
      for (const e of g.entradas) {
        const v = vals[e.p];
        if (e.tipo === 'Angle') ang += normalizar(v, m.min[e.p], m.max[e.p], g.nang.min, g.nang.max, g.nang.def, e.refl) * e.peso;
        else {
          const n = normalizar(v, m.min[e.p], m.max[e.p], g.npos.min, g.npos.max, g.npos.def, e.refl) * e.peso;
          if (e.tipo === 'X') tx += n; else ty += n;
        }
      }
      const ra = -ang * Math.PI / 180;
      tx = tx * Math.cos(ra) - ty * Math.sin(ra);
      ty = tx * Math.sin(ra) + ty * Math.cos(ra);   // (con la x ya girada, como el framework)
      const P = g.parts, umbral = UMBRAL_MOVIMIENTO * g.npos.max;
      P[0].x = tx; P[0].y = ty;
      const rad = ang * Math.PI / 180;
      let cgx = Math.sin(rad), cgy = Math.cos(rad);
      const l = Math.hypot(cgx, cgy) || 1; cgx /= l; cgy /= l;
      for (let i = 1; i < P.length; i++) {
        const s = P[i], a = P[i - 1];
        const fx = cgx * s.acel + this.viento.x, fy = cgy * s.acel + this.viento.y;
        s.ux = s.x; s.uy = s.y;
        const retardo = s.retardo * dt * 30;
        let dx = s.x - a.x, dy = s.y - a.y;
        const r = dirARad(s.gx, s.gy, cgx, cgy) / RESISTENCIA_AIRE;
        dx = Math.cos(r) * dx - dy * Math.sin(r);
        dy = Math.sin(r) * dx + dy * Math.cos(r);
        s.x = a.x + dx + s.vx * retardo + fx * retardo * retardo;
        s.y = a.y + dy + s.vy * retardo + fy * retardo * retardo;
        let nx = s.x - a.x, ny = s.y - a.y;
        const nl = Math.hypot(nx, ny);
        if (nl > 0) { nx /= nl; ny /= nl; }
        s.x = a.x + nx * s.radio; s.y = a.y + ny * s.radio;
        if (Math.abs(s.x) < umbral) s.x = 0;
        if (retardo !== 0) { s.vx = (s.x - s.ux) / retardo * s.mov; s.vy = (s.y - s.uy) / retardo * s.mov; }
        s.gx = cgx; s.gy = cgy;
      }
      for (const o of g.salidas) {
        if (o.vi < 1 || o.vi >= P.length) continue;
        o.act = this._salidaValor(o, P);
        this._escribir(vals, o, o.act);
      }
    }

    // Después de movimientos, expresiones, mirada y respiración: escribe las salidas.
    evaluar(dt) {
      if (!(dt > 0)) return;
      const m = this.modelo, vals = m.valores;
      this.resto += dt;
      if (this.resto > MAX_DT) this.resto = 0;
      if (!this.cache) { this.cache = Float32Array.from(vals); this.cacheEntrada = Float32Array.from(vals); }
      const paso = this.fps > 0 ? 1 / this.fps : dt;
      while (this.resto >= paso) {
        for (const g of this.grupos) for (const o of g.salidas) o.prev = o.act;
        const w = paso / this.resto;
        for (let j = 0; j < vals.length; j++) {
          this.cache[j] = this.cacheEntrada[j] * (1 - w) + vals[j] * w;
          this.cacheEntrada[j] = this.cache[j];
        }
        for (const g of this.grupos) this._paso(g, this.cache, paso);
        this.resto -= paso;
      }
      const a = this.resto / paso;
      for (const g of this.grupos) for (const o of g.salidas) {
        if (o.vi < 1 || o.vi >= g.parts.length) continue;
        this._escribir(vals, o, o.prev * (1 - a) + o.act * a);
      }
    }
  }

  // ═══════════════════════════════════════════════════
  // MOVIMIENTOS (formato motion3 de Cubism) Y EXPRESIONES
  // ═══════════════════════════════════════════════════
  const suave = t => 0.5 - 0.5 * Math.cos(Math.min(1, Math.max(0, t)) * Math.PI);

  function bezier(p0, p1, p2, p3, t) {
    const u = 1 - t;
    return u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3;
  }

  class Movimiento {
    constructor(json, nombre) {
      const M = json.Meta ?? {};
      this.nombre = nombre;
      this.duracion = M.Duration ?? 0;
      this.fundidoEntra = M.FadeInTime ?? 1;
      this.fundidoSale = M.FadeOutTime ?? 1;
      const restringido = M.AreBeziersRestricted !== false;
      this.curvas = [];
      for (const c of json.Curves ?? []) {
        if (c.Target !== 'Parameter') continue;   // PartOpacity/Model: este formato no los usa
        const s = c.Segments, segs = [];
        let t0 = s[0], v0 = s[1];
        for (let i = 2; i < s.length;) {
          const tipo = s[i];
          if (tipo === 1) {
            segs.push({ tipo, t0, v0, c1t: s[i + 1], c1v: s[i + 2], c2t: s[i + 3], c2v: s[i + 4], t1: s[i + 5], v1: s[i + 6] });
            t0 = s[i + 5]; v0 = s[i + 6]; i += 7;
          } else {
            segs.push({ tipo, t0, v0, t1: s[i + 1], v1: s[i + 2] });
            t0 = s[i + 1]; v0 = s[i + 2]; i += 3;
          }
        }
        this.curvas.push({ id: c.Id, segs, v0: s[1], restringido });
      }
    }
    valor(c, t) {
      const S = c.segs;
      if (!S.length || t <= S[0].t0) return c.v0;
      let lo = 0, hi = S.length - 1;
      if (t >= S[hi].t1) return S[hi].v1;
      while (lo < hi) { const m = (lo + hi) >> 1; if (S[m].t1 < t) lo = m + 1; else hi = m; }
      const g = S[lo];
      switch (g.tipo) {
        case 0: return g.v0 + (g.v1 - g.v0) * ((t - g.t0) / ((g.t1 - g.t0) || 1));
        case 2: return g.v0;
        case 3: return g.v1;
        default: {
          let u = (t - g.t0) / ((g.t1 - g.t0) || 1);
          if (!c.restringido) {   // resolver x(u) = t
            let a = 0, b = 1;
            for (let k = 0; k < 24; k++) { u = (a + b) / 2; if (bezier(g.t0, g.c1t, g.c2t, g.t1, u) < t) a = u; else b = u; }
          }
          return bezier(g.v0, g.c1v, g.c2v, g.v1, Math.min(1, Math.max(0, u)));
        }
      }
    }
  }

  const PRIORIDAD = { NINGUNA: 0, REPOSO: 1, NORMAL: 2, FORZADA: 3 };

  // Cola de movimientos como la de Cubism: el nuevo entra con su fundido y el que había
  // sale con el suyo; cada uno mezcla sus valores sobre lo que ya hay (v = v + (m - v)·peso).
  class GestorMovimientos {
    constructor(definiciones, cargar, velocidad = 1) {
      this.definitions = definiciones;   // {grupo: [{File, Name}]} (como el model3.json)
      this.cargar = cargar;              // (archivo) -> Movimiento
      this.velocidad = velocidad;
      this.groups = { idle: 'Idle' };
      this.state = { currentGroup: null, reserveGroup: null, currentIndex: null };
      this.cola = [];
      this.prioridad = PRIORIDAD.NINGUNA;
      this.expressionManager = null;
    }
    empezar(grupo, indice, prioridad, ahora) {
      const defs = this.definitions[grupo];
      if (!defs?.length) return false;
      if (prioridad !== PRIORIDAD.FORZADA && this.cola.length && prioridad <= this.prioridad) return false;
      const i = indice ?? Math.floor(Math.random() * defs.length);
      const def = defs[i];
      if (!def) return false;
      let mov;
      try { mov = this.cargar(def.File); } catch (e) { console.warn(`[Koro] movimiento ${def.File}: ${e.message}`); return false; }
      for (const e of this.cola) if (e.fin == null || e.fin > ahora + e.mov.fundidoSale) e.fin = ahora + e.mov.fundidoSale;
      this.cola.push({ mov, inicio: ahora, fin: ahora + mov.duracion / this.velocidad, grupo });
      this.prioridad = prioridad;
      this.state.currentGroup = grupo; this.state.currentIndex = i;
      return true;
    }
    stopAllMotions() { this.cola = []; this.prioridad = PRIORIDAD.NINGUNA; this.state.currentGroup = null; }
    // true si algún movimiento escribió parámetros.
    actualizar(modelo, ahora) {
      this.cola = this.cola.filter(e => ahora < e.fin);
      if (!this.cola.length) {
        this.prioridad = PRIORIDAD.NINGUNA; this.state.currentGroup = null;
        if (this.groups.idle) this.empezar(this.groups.idle, undefined, PRIORIDAD.REPOSO, ahora);
      }
      for (const e of this.cola) {
        const M = e.mov, t = (ahora - e.inicio) * this.velocidad;
        const entra = M.fundidoEntra > 0 ? suave((ahora - e.inicio) / M.fundidoEntra) : 1;
        const sale = M.fundidoSale > 0 ? suave((e.fin - ahora) / M.fundidoSale) : 1;
        const peso = entra * sale;
        for (const c of M.curvas) {
          const i = modelo.indice.get(c.id);
          if (i == null) continue;
          const v = M.valor(c, t), src = modelo.valores[i];
          modelo.valores[i] = modelo.tope(i, src + (v - src) * peso);
        }
      }
      return this.cola.length > 0;
    }
  }

  // Expresiones: valores por parámetro (Add / Multiply / Overwrite), con fundido.
  class GestorExpresiones {
    constructor(defs) {
      this.definitions = defs.map(d => ({ Name: d.nombre }));
      this.defs = new Map(defs.map(d => [d.nombre, d]));
      this.pesos = new Map();
      this.objetivo = null;
      this.currentExpression = null; this.defaultExpression = null; this.reserveExpressionIndex = -1;
    }
    setExpression(nombre) {
      if (!this.defs.has(nombre)) return Promise.resolve(false);
      this.objetivo = nombre;
      return Promise.resolve(true);
    }
    resetExpression() { this.objetivo = null; }
    actualizar(modelo, dt) {
      for (const [nombre, d] of this.defs) {
        const f = d.fundido > 0 ? dt / d.fundido : 1;
        let w = this.pesos.get(nombre) ?? 0;
        w = nombre === this.objetivo ? Math.min(1, w + f) : Math.max(0, w - f);
        this.pesos.set(nombre, w);
        if (w <= 0) continue;
        for (const p of d.params) {
          if (p.blend === 'Multiply') modelo.multiplicar(p.id, p.value, w);
          else if (p.blend === 'Overwrite') modelo.poner(p.id, p.value, w);
          else modelo.sumar(p.id, p.value, w);
        }
      }
    }
  }

  // Respiración y mirada como las que pixi-live2d-display pone a los modelos Cubism.
  const RESPIRACION = [
    ['ParamAngleX', 0, 15, 6.5345], ['ParamAngleY', 0, 8, 3.5345], ['ParamAngleZ', 0, 10, 5.5345],
    ['ParamBodyAngleX', 0, 4, 15.5345], ['ParamBreath', 0.5, 0.5, 3.2345],
  ];

  // ═══════════════════════════════════════════════════
  // DIBUJO (WebGL crudo; vale para el lienzo propio o dentro de pixi)
  // ═══════════════════════════════════════════════════
  const VS = `attribute vec2 aPos; attribute vec2 aUv; uniform mat3 uM; varying vec2 vUv;
void main() { vec3 p = uM * vec3(aPos, 1.0); gl_Position = vec4(p.xy, 0.0, 1.0); vUv = aUv; }`;
  const FS = `precision mediump float; varying vec2 vUv; uniform sampler2D uTex; uniform float uOpac; uniform float uMascara;
void main() {
  vec4 c = texture2D(uTex, vUv);
  if (uMascara > 0.5) { if (c.a < 0.5) discard; gl_FragColor = vec4(0.0); return; }
  gl_FragColor = c * uOpac;
}`;

  class Pintor {
    constructor(gl, modelo, imagenes) {
      this.gl = gl; this.modelo = modelo;
      const sh = (tipo, src) => {
        const s = gl.createShader(tipo); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
      };
      const pr = this.prog = gl.createProgram();
      gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
      gl.linkProgram(pr);
      if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(pr));
      this.aPos = gl.getAttribLocation(pr, 'aPos'); this.aUv = gl.getAttribLocation(pr, 'aUv');
      this.uM = gl.getUniformLocation(pr, 'uM'); this.uTex = gl.getUniformLocation(pr, 'uTex');
      this.uOpac = gl.getUniformLocation(pr, 'uOpac'); this.uMascara = gl.getUniformLocation(pr, 'uMascara');
      const M = modelo.mallas, uv = new Float32Array(modelo.totalVertices * 2);
      let ni = 0;
      for (const m of M) { uv.set(m.uv, m.base * 2); ni += m.indices.length; }
      const idx = new Uint16Array(ni);
      this.desde = new Int32Array(M.length);
      ni = 0;
      M.forEach((m, i) => { this.desde[i] = ni; for (const v of m.indices) idx[ni++] = v + m.base; });
      if (modelo.totalVertices > 65535) throw new Error('demasiados vértices para índices de 16 bits');
      this.bPos = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.bPos); gl.bufferData(gl.ARRAY_BUFFER, modelo.px.byteLength, gl.DYNAMIC_DRAW);
      this.bUv = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.bUv); gl.bufferData(gl.ARRAY_BUFFER, uv, gl.STATIC_DRAW);
      this.bIdx = gl.createBuffer();
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.bIdx); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, null);
      this.texturas = imagenes.map(img => {
        const t = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, t);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        return t;
      });
      gl.bindTexture(gl.TEXTURE_2D, null);
      this.minOpacidad = 0.001;
    }

    // m: {a, b, c, d, tx, ty}: px del lienzo del modelo -> espacio de recorte.
    // conStencil: si el destino tiene stencil (sin él, las máscaras no recortan).
    dibujar(m, conStencil = true) {
      const gl = this.gl, mod = this.modelo, M = mod.mallas;
      gl.useProgram(this.prog);
      gl.uniformMatrix3fv(this.uM, false, [m.a, m.b, 0, m.c, m.d, 0, m.tx, m.ty, 1]);
      gl.uniform1i(this.uTex, 0);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.bPos);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, mod.px);
      gl.enableVertexAttribArray(this.aPos);
      gl.vertexAttribPointer(this.aPos, 2, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.bUv);
      gl.enableVertexAttribArray(this.aUv);
      gl.vertexAttribPointer(this.aUv, 2, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.bIdx);
      gl.disable(gl.CULL_FACE); gl.disable(gl.DEPTH_TEST); gl.disable(gl.SCISSOR_TEST);
      gl.enable(gl.BLEND);
      let mascaraPuesta = null;
      const dibujarMalla = i => {
        const mm = M[i];
        gl.bindTexture(gl.TEXTURE_2D, this.texturas[mm.textura]);
        gl.drawElements(gl.TRIANGLES, mm.indices.length, gl.UNSIGNED_SHORT, this.desde[i] * 2);
      };
      for (const i of mod.orden) {
        const mm = M[i];
        if (mm.opac < this.minOpacidad) continue;
        const conMascara = conStencil && mm.mascaras.length > 0;
        if (conMascara) {
          const clave = mm.mascaras.join(',');
          if (mascaraPuesta !== clave) {
            gl.enable(gl.STENCIL_TEST);
            gl.stencilMask(0xff); gl.clearStencil(0); gl.clear(gl.STENCIL_BUFFER_BIT);
            gl.colorMask(false, false, false, false);
            gl.stencilFunc(gl.ALWAYS, 1, 0xff); gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
            gl.uniform1f(this.uMascara, 1);
            for (const k of mm.mascaras) if (M[k]) dibujarMalla(k);
            gl.colorMask(true, true, true, true);
            gl.stencilOp(gl.KEEP, gl.KEEP, gl.KEEP);
            mascaraPuesta = clave;
          }
          gl.enable(gl.STENCIL_TEST);
          gl.stencilFunc(mm.invertida ? gl.NOTEQUAL : gl.EQUAL, 1, 0xff);
        } else {
          gl.disable(gl.STENCIL_TEST);
        }
        gl.uniform1f(this.uMascara, 0);
        gl.uniform1f(this.uOpac, Math.min(1, mm.opac));
        if (mm.mezcla === 1) gl.blendFuncSeparate(gl.ONE, gl.ONE, gl.ZERO, gl.ONE);
        else if (mm.mezcla === 2) gl.blendFuncSeparate(gl.DST_COLOR, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE);
        else gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        dibujarMalla(i);
      }
      gl.disable(gl.STENCIL_TEST);
      gl.disableVertexAttribArray(this.aPos); gl.disableVertexAttribArray(this.aUv);
      gl.bindBuffer(gl.ARRAY_BUFFER, null); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, null);
      gl.bindTexture(gl.TEXTURE_2D, null);
    }
  }

  // ═══════════════════════════════════════════════════
  // LA MARIONETA ENTERA: modelo + física + movimientos + expresiones
  // ═══════════════════════════════════════════════════
  // opciones.grupos: {grupo: [nombres de movimiento]} que se añaden o sustituyen a los del
  // contenedor; opciones.quitar: grupos que no se ofrecen. El nombre de un movimiento es
  // el de su archivo sin "<personaje>_" ni ".komo.json".
  class Marioneta {
    constructor(contenedor, opciones = {}) {
      const { indice, json } = contenedor;
      const I = indice.index ?? {};
      this.indice = I;
      this.personaje = indice.character ?? I.name ?? '';
      const korig = json(I.korig);
      if (!korig || korig.format !== 'korig/1') throw new Error(`esqueleto ${I.korig} ausente o de formato desconocido`);
      const dir = I.korig.replace(/[^/]+$/, '');
      const bin = contenedor.archivos.get(dir + korig.bin)?.datos;
      if (!bin) throw new Error(`falta el binario ${korig.bin}`);
      const ajuste = I.tuning ? json(I.tuning) : null;
      this.modelo = new Modelo(korig, bin, ajuste);
      this.fisica = I.physics ? new Fisica(json(I.physics), this.modelo) : null;
      this.velocidad = ajuste?.speed ?? 1;
      // Estímulos del ajuste del autor: tap_shock = fuerza de la sacudida al tocarla;
      // drag_follow = cuánto acompaña el cuerpo al arrastre (lo usa el motor).
      this.estimulo = { toque: ajuste?.stimulus?.tap_shock ?? 0, arrastre: ajuste?.stimulus?.drag_follow ?? 1 };
      this.sacudida = { t: Infinity, dir: 1 };

      // Movimientos por grupo, con nombre corto; se leen la primera vez que se usan.
      const corto = ruta => ruta.split('/').pop().replace(/\.komo\.json$/i, '')
        .replace(new RegExp(`^${this.personaje.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}_`), '');
      const porNombre = new Map();
      const grupos = {};
      for (const [g, rutas] of Object.entries(I.motions ?? {})) {
        grupos[g] = rutas.map(r => ({ File: r, Name: corto(r) }));
        for (const r of rutas) porNombre.set(corto(r), r);
      }
      for (const [g, nombres] of Object.entries(opciones.grupos ?? {})) {
        const lista = [];
        for (const n of [].concat(nombres)) {
          const r = porNombre.get(n);
          if (r) lista.push({ File: r, Name: n }); else console.warn(`[Koro] grupo ${g}: no hay movimiento "${n}"`);
        }
        if (lista.length) grupos[g] = lista;
      }
      for (const g of opciones.quitar ?? []) delete grupos[g];
      this.grupos = grupos;
      this.nombresMovimientos = [...porNombre.keys()];
      const cache = new Map();
      this.movimientos = new GestorMovimientos(grupos, ruta => {
        if (!cache.has(ruta)) {
          const j = json(ruta);
          if (!j) throw new Error('no está en el contenedor');
          cache.set(ruta, new Movimiento(j, corto(ruta)));
        }
        return cache.get(ruta);
      }, this.velocidad);
      if (!grupos.Idle) this.movimientos.groups.idle = null;

      const expr = Object.entries(I.expressions ?? {}).map(([nombre, ruta]) => {
        const j = json(ruta) ?? {};
        return { nombre, fundido: j.fadeIn ?? 0.5, params: (j.params ?? j.Parameters ?? []).map(p => ({
          id: p.id ?? p.Id, value: p.value ?? p.Value, blend: p.blend ?? p.Blend ?? 'Add' })) };
      });
      this.expresiones = new GestorExpresiones(expr);
      this.movimientos.expressionManager = this.expresiones;

      this.foco = { x: 0, y: 0 };
      this.respirar = opciones.respirar !== false;
      this.t = 0;
      this.antesDeDeformar = [];   // fn(): justo antes de deformar (como beforeModelUpdate)
      this.trasMovimiento = [];    // fn(): tras el movimiento, antes de guardar (como afterMotionUpdate)
    }

    // Un frame: como el modelo Cubism de pixi-live2d-display.
    actualizar(dt) {
      const m = this.modelo;
      this.t += dt;
      m.restaurar();
      this.movimientos.actualizar(m, this.t);
      for (const fn of this.trasMovimiento) fn();
      m.guardar();
      this.expresiones.actualizar(m, dt);
      const f = this.foco;
      m.sumar('ParamEyeBallX', f.x); m.sumar('ParamEyeBallY', f.y);
      m.sumar('ParamAngleX', f.x * 30); m.sumar('ParamAngleY', f.y * 30);
      m.sumar('ParamAngleZ', f.x * f.y * -30); m.sumar('ParamBodyAngleX', f.x * 10);
      if (this.respirar) {
        for (const [id, base, pico, ciclo] of RESPIRACION) m.sumar(id, base + pico * Math.sin(this.t * 2 * Math.PI / ciclo), 0.5);
      }
      // Sacudida de un toque: un respingo amortiguado (cabeza y cuerpo); la física hace el resto.
      const S = this.sacudida;
      S.t += dt;
      if (S.t < 1) {
        const s = this.estimulo.toque * Math.exp(-S.t * 6) * Math.cos(S.t * 18) * S.dir;
        m.sumar('ParamAngleX', s * 30); m.sumar('ParamAngleZ', -s * 20); m.sumar('ParamBodyAngleX', s * 10);
      }
      this.fisica?.evaluar(dt);
      for (const fn of this.antesDeDeformar) fn();
      m.actualizar();
    }
  }

  // Lee un .koro.bin y sus texturas (navegador).
  async function cargar(url, opciones = {}) {
    const r = await fetch(url, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`HTTP ${r.status} al pedir ${url}`);
    const cont = leerContenedor(await r.arrayBuffer());
    const marioneta = new Marioneta(cont, opciones);
    const imagenes = await Promise.all((marioneta.indice.textures ?? []).map(async ruta => {
      const a = cont.archivos.get(ruta);
      if (!a) throw new Error(`falta la textura ${ruta}`);
      // Como <img> y no ImageBitmap: con ImageBitmap el navegador ignora
      // UNPACK_PREMULTIPLY_ALPHA_WEBGL y la textura quedaba sin premultiplicar (bordes
      // blancos, y las sombras en modo multiplicar aclaraban en vez de oscurecer).
      const url = URL.createObjectURL(new Blob([a.datos], { type: a.tipo || 'image/png' }));
      try {
        const img = new Image();
        img.src = url;
        await img.decode();
        return img;
      } finally {
        setTimeout(() => URL.revokeObjectURL(url), 0);
      }
    }));
    return { marioneta, imagenes };
  }

  // ═══════════════════════════════════════════════════
  // DENTRO DE PIXI, CON LA CARA DE UN MODELO DE pixi-live2d-display
  // ═══════════════════════════════════════════════════
  // motor_live2d.js trata a un modelo koro como a uno de Live2D: le pide lo mismo
  // (coreModel, motionManager, expressionManager, getDrawableVertices, motion()...). Aquí
  // está solo lo que usa (ver motor_live2d.js); coordenadas locales = px del lienzo.
  async function desdePixi(url, { ticker, ficha } = {}) {
    const K = ficha?.koro ?? {};
    const { marioneta: mar, imagenes } = await cargar(url, { grupos: K.grupos, quitar: K.quitar, respirar: K.respirar });
    const mod = mar.modelo;
    const oyentes = { beforeModelUpdate: [], afterMotionUpdate: [] };
    mar.antesDeDeformar.push(() => { for (const fn of oyentes.beforeModelUpdate) fn(); });
    mar.trasMovimiento.push(() => { for (const fn of oyentes.afterMotionUpdate) fn(); });

    const coreModel = {
      _model: { parameters: { ids: mod.ids, defaultValues: mod.defecto } },
      update: () => mod.actualizar(),
      getDrawableCount: () => mod.mallas.length,
      getDrawableOpacity: i => mod.mallas[i].opac,
      getDrawableDynamicFlagIsVisible: i => mod.mallas[i].opac > 0,
      getDrawableIndex: id => mod.indiceMalla.get(id) ?? -1,
      getDrawableCulling: () => false,
      getParameterValueById: id => mod.valor(id),
      setParameterValueById: (id, v, w) => mod.poner(id, v, w ?? 1),
      addParameterValueById: (id, v, w) => mod.sumar(id, v, w ?? 1),
      saveParameters: () => mod.guardar(),
      loadParameters: () => mod.restaurar(),
    };
    const I = mar.indice;
    const internalModel = {
      coreModel,
      settings: { json: {
        Groups: [{ Target: 'Parameter', Name: 'EyeBlink', Ids: I.eye_blink ?? [] },
                 { Target: 'Parameter', Name: 'LipSync', Ids: I.lip_sync ?? [] }],
        FileReferences: { Motions: mar.grupos },
        HitAreas: [],
      } },
      eyeBlink: null,   // parpadea el motor (motor_live2d.js, parpadeo propio)
      motionManager: mar.movimientos,
      originalWidth: mod.ancho, originalHeight: mod.alto,
      width: mod.ancho, height: mod.alto,
      localTransform: new PIXI.Matrix(),
      getDrawableVertices: i => mod.vertices(i),
      focusController: { focus(x, y) { mar.foco.x = x; mar.foco.y = y; } },
      // Estímulos del autor (no existen en pixi-live2d-display; el motor los usa si están).
      estimulo: {
        arrastre: mar.estimulo.arrastre,
        toque(dir = 1) { if (mar.estimulo.toque > 0) { mar.sacudida.t = 0; mar.sacudida.dir = dir < 0 ? -1 : 1; } },
      },
      on(ev, fn) { (oyentes[ev] ??= []).push(fn); },
      marioneta: mar,
    };

    class ModeloKoro extends PIXI.Container {
      constructor() {
        super();
        this.internalModel = internalModel;
        this.pintor = null; this.contexto = -1;
      }
      motion(grupo, indice, prioridad = PRIORIDAD.NORMAL) {
        return Promise.resolve(mar.movimientos.empezar(grupo, indice, prioridad, mar.t));
      }
      expression(nombre) { return mar.expresiones.setExpression(nombre); }
      _calculateBounds() { this._bounds.addFrame(this.transform, 0, 0, mod.ancho, mod.alto); }
      _render(renderer) {
        renderer.batch.flush();
        renderer.batch.reset(); renderer.geometry.reset(); renderer.shader.reset(); renderer.state.reset();
        const gl = renderer.gl;
        if (this.contexto !== renderer.CONTEXT_UID) {
          this.pintor = new Pintor(gl, mod, imagenes);
          this.contexto = renderer.CONTEXT_UID;
        }
        // En una imagen intermedia (región de clic) el framebuffer de pixi no trae
        // stencil: se le pide uno (pixi lo crea al volver a enlazarlo).
        const rt = renderer.renderTexture.current;
        let stencil = true;
        if (rt) {
          const fb = rt.framebuffer ?? rt.baseTexture?.framebuffer;
          if (fb && !fb.stencil) { fb.enableStencil(); renderer.framebuffer.bind(fb, renderer.framebuffer.viewport); }
          stencil = !!fb?.stencil;
        }
        const M = renderer.globalUniforms.uniforms.projectionMatrix.clone().append(this.worldTransform);
        this.pintor.dibujar(M, stencil);
        renderer.state.reset(); renderer.texture.reset(); renderer.geometry.reset(); renderer.shader.reset();
      }
    }
    const modelo = new ModeloKoro();
    let ultimo = performance.now();
    ticker?.add(() => {
      const ahora = performance.now(), dt = Math.min((ahora - ultimo) / 1000, 0.1);
      ultimo = ahora;
      mar.actualizar(dt);
    });
    mar.actualizar(1 / 60);
    return modelo;
  }

  return { leerContenedor, descodificar, Modelo, Fisica, Movimiento, GestorMovimientos, GestorExpresiones,
           Marioneta, Pintor, cargar, desdePixi, PRIORIDAD };
})();

if (typeof module !== 'undefined') module.exports = Koro;
