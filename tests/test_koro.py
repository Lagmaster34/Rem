"""Motor koro (web/avatar/koro.js) con un modelo sintético diminuto.

Los modelos reales son privados y no van en git: aquí se arma un .koro.bin de
juguete, codificado como los de verdad ("s4d8"), cuyas posiciones se calculan a mano,
y se pasa por el motor con Node. Comprueba:
- el contenedor y la descodificación (bytes en 4 planos + diferencias de paso 2);
- keyforms (interpolación por parámetro), warp (dentro y fuera de la rejilla, por la
  afín de las esquinas), rotación dentro de un warp (origen por el warp, ángulo base,
  escala acumulada), Y hacia abajo en px;
- blend shapes de warps (el índice cuenta solo los warps);
- el orden de dibujo entero (500,3 empata con 500 y decide la lista);
- un movimiento motion3 y una expresión (Add);
- web/rem_avatar.html elige la lista "koro" para un .koro.bin.

    venv/bin/python tests/test_koro.py
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
fallos = []


def comprobar(cond, msg):
    print(("ok   " if cond else "MAL  ") + msg)
    if not cond:
        fallos.append(msg)


def codificar(datos: bytes) -> bytes:
    """Lo contrario de la descodificación "s4d8" de koro.js."""
    assert len(datos) % 4 == 0
    q = len(datos) // 4
    out = bytearray()
    for j in range(4):
        plano = [datos[i * 4 + j] for i in range(q)]
        out += bytes([(plano[i] - (plano[i - 2] if i >= 2 else 0)) & 255 for i in range(q)])
    return bytes(out)


class Bin:
    def __init__(self):
        self.b = bytearray()

    def f32(self, valores):
        o = len(self.b)
        self.b += struct.pack(f"<{len(valores)}f", *valores)
        return o

    def u16(self, valores):
        o = len(self.b)
        self.b += struct.pack(f"<{len(valores)}H", *valores)
        while len(self.b) % 4:
            self.b += b"\0"
        return o


def modelo_juguete():
    B = Bin()
    cuadro = [-0.2, -0.2, 0.2, -0.2, -0.2, 0.2, 0.2, 0.2]   # 1x1 celdas, fila a fila
    mover = lambda dx: [v + (dx if i % 2 == 0 else 0) for i, v in enumerate(cuadro)]
    w_kf = [B.f32(mover(-0.1)), B.f32(cuadro), B.f32(mover(0.1))]
    m0_uv, m0_idx = B.f32([0, 0, 1, 0, 0, 1]), B.u16([0, 1, 2])
    m0_pos = B.f32([100, 0, 0, 100, 0, 0])                    # px, dentro de la rotación
    m1_uv, m1_idx = B.f32([0] * 8), B.u16([0, 1, 2, 1, 2, 3])
    m1_pos = B.f32([0, 0, 1, 0, 0, 1, 1.5, 0.5])              # normalizado, dentro del warp
    bs0, bs1 = B.f32([0] * 8), B.f32([0.05, 0] * 4)           # blend shape del warp: +0,05 en x
    korig = {
        "format": "korig/1", "name": "Juguete", "source_version": "4.2", "bin": "J.korig.bin",
        "canvas": {"pixels_per_unit": 1000.0, "origin_x": 500.0, "origin_y": 500.0,
                   "width": 1000.0, "height": 1000.0, "flags": 0},
        "parameters": [{"id": "ParamA", "min": -1, "max": 1, "default": 0, "repeat": False},
                       {"id": "ParamB", "min": 0, "max": 1, "default": 0, "repeat": False}],
        "parameter_bindings": [{"param": 0, "keys": [-1.0, 0.0, 1.0]}],
        "keyform_bindings": [[], [0]],
        "parts": [{"id": "P", "parent": -1, "keyform_binding": 0, "draw_orders": [500.0]}],
        "draw_order_groups": [{"begin": 0, "count": 2}],
        "draw_order_objects": {"types": [0, 0], "indices": [0, 1], "self_indices": [-1, -1]},
        "deformers": [
            # 0: una rotación suelta (para que el índice de warps no coincida con el general)
            {"id": "R0", "type": "rotation", "kind": "rotation", "parent_part": 0, "parent_deformer": -1,
             "base_angle": 0.0, "keyform_binding": 0,
             "keyforms": [{"opacity": 1, "angle": 0, "ox": 0, "oy": 0, "scale": 0.001, "rx": False, "ry": False}]},
            {"id": "W", "type": "warp", "kind": "warp", "parent_part": 0, "parent_deformer": -1, "rows": 1,
             "cols": 1, "cp": 4, "quad": True, "keyform_binding": 1,
             "keyforms": [{"opacity": 1, "pos": o} for o in w_kf]},
            # 2: dentro del warp; 60° de keyform + 30° de ángulo base = 90°
            {"id": "R", "type": "rotation", "kind": "rotation", "parent_part": 0, "parent_deformer": 1,
             "base_angle": 30.0, "keyform_binding": 0,
             "keyforms": [{"opacity": 0.5, "angle": 60, "ox": 0.5, "oy": 0.5, "scale": 0.001, "rx": False, "ry": False}]},
        ],
        "art_meshes": [
            {"id": "M0", "texture": 0, "vcount": 3, "blend": 0, "double_sided": True, "inverted": False,
             "parent_part": 0, "parent_deformer": 2, "keyform_binding": 0, "uv": m0_uv, "idx": m0_idx, "idx_n": 3,
             "masks": [], "keyforms": [{"opacity": 1, "draw_order": 500.3, "pos": m0_pos}]},
            {"id": "M1", "texture": 0, "vcount": 4, "blend": 0, "double_sided": True, "inverted": False,
             "parent_part": 0, "parent_deformer": 1, "keyform_binding": 0, "uv": m1_uv, "idx": m1_idx, "idx_n": 6,
             "masks": [], "keyforms": [{"opacity": 1, "draw_order": 500.0, "pos": m1_pos}]},
        ],
        "glue": [],
        "blend_shapes": {"param_bindings": [{"param": 1, "keys": [0.0, 1.0]}], "meshes": [],
                         "warps": [{"target": 0, "bindings": [{"pb": 0, "keyforms": [bs0, bs1], "constraints": []}]}],
                         "rotations": []},
    }
    movimiento = {"Version": 3, "Meta": {"Duration": 2, "Fps": 30, "Loop": False, "AreBeziersRestricted": True,
                                         "FadeInTime": 0, "FadeOutTime": 0},
                  "Curves": [{"Target": "Parameter", "Id": "ParamA", "Segments": [0, 0, 0, 2, 1]}]}
    expresion = {"format": "koexp/1", "fadeIn": 0, "params": [{"id": "ParamB", "value": 1, "blend": "Add"}]}
    archivos = [
        ("J/J.korig.json", json.dumps(korig).encode(), "application/json", None),
        ("J/motions/J_lineal.komo.json", json.dumps(movimiento).encode(), "application/json", None),
        ("J/expressions/Sumar.koexp.json", json.dumps(expresion).encode(), "application/json", None),
        ("J/J.korig.bin", codificar(bytes(B.b)), "application/octet-stream", "s4d8"),
    ]
    partes, cuerpo = [], bytearray()
    for ruta, datos, tipo, x in archivos:
        p = {"p": ruta, "o": len(cuerpo), "n": len(datos), "t": tipo}
        if x:
            p["x"] = x
        partes.append(p)
        cuerpo += datos
    indice = {"format": "koro-vault/1", "character": "J", "tier": "prueba", "parts": partes,
              "index": {"name": "J", "korig": "J/J.korig.json", "textures": [],
                        "motions": {"Idle": ["J/motions/J_lineal.komo.json"]},
                        "expressions": {"Sumar": "J/expressions/Sumar.koexp.json"},
                        "lip_sync": [], "eye_blink": []}}
    cab = json.dumps(indice).encode()
    return struct.pack("<I", len(cab)) + cab + bytes(cuerpo)


PRUEBA_JS = r"""
const fs = require('fs');
const Koro = require(process.argv[2]);
const buf = fs.readFileSync(process.argv[3]);
const cont = Koro.leerContenedor(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length));
const mar = new Koro.Marioneta(cont, { respirar: false });
const m = mar.modelo, r = {};
const v = i => Array.from(m.vertices(i)).map(x => Math.round(x * 100) / 100);
m.actualizar();
r.reposo = [v(0), v(1)]; r.orden = Array.from(m.orden); r.opac = m.mallas[0].opac;
m.poner('ParamA', 1); m.actualizar(); r.a1 = v(1);
m.poner('ParamA', 0); m.poner('ParamB', 1); m.actualizar(); r.b1 = v(1);
r.grupos = Object.keys(mar.grupos); r.nombres = mar.grupos.Idle.map(d => d.Name);
// movimiento (lineal de 0 a 1 en 2 s) y expresión (+1 a ParamB)
mar.movimientos.groups.idle = null;
const m2 = new Koro.Marioneta(cont, { respirar: false }); m2.movimientos.groups.idle = null;
m2.movimientos.empezar('Idle', 0, Koro.PRIORIDAD.FORZADA, 0);
m2.expresiones.setExpression('Sumar');
for (let i = 0; i < 30; i++) m2.actualizar(1 / 30);
r.movA = Math.round(m2.modelo.valor('ParamA') * 100) / 100; r.expB = m2.modelo.valor('ParamB');
console.log(JSON.stringify(r));
"""


def main():
    node = shutil.which("node")
    comprobar(True, "modelo de juguete armado")
    html = open(os.path.join(RAIZ, "web", "rem_avatar.html"), encoding="utf-8").read()
    comprobar("koro: [" in html and "koro.js" in html and r"\.koro\.bin$" in html,
              "rem_avatar.html: lista 'koro' elegida por la extensión del modelo")
    if not node:
        print("aviso: no hay node; se salta la prueba del motor")
        return
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "juguete.koro.bin")
        with open(ruta, "wb") as f:
            f.write(modelo_juguete())
        js = os.path.join(d, "prueba.js")
        with open(js, "w") as f:
            f.write(PRUEBA_JS)
        p = subprocess.run([node, js, os.path.join(RAIZ, "web", "avatar", "koro.js"), ruta],
                           capture_output=True, text=True, timeout=60)
    comprobar(p.returncode == 0, "el motor carga y deforma" + (f": {p.stderr.strip()[-400:]}" if p.returncode else ""))
    if p.returncode:
        return
    r = json.loads(p.stdout.strip().splitlines()[-1])
    # Rotación: origen = warp(0,5, 0,5) = (0, 0) -> px (500, 500); 90°: (100, 0) px -> (0, 100) -> abajo.
    comprobar(r["reposo"][0] == [500, 600, 400, 500, 500, 500], f"rotación en warp (base + keyform, Y abajo): {r['reposo'][0]}")
    # Warp: esquinas en px, y (1,5, 0,5) fuera de la rejilla por la afín: (0,4, 0) -> (900, 500).
    comprobar(r["reposo"][1] == [300, 300, 700, 300, 300, 700, 900, 500], f"warp dentro y fuera de la rejilla: {r['reposo'][1]}")
    comprobar(r["a1"][:2] == [400, 300], f"keyform interpolada (ParamA=1 mueve el warp 0,1): {r['a1'][:2]}")
    comprobar(r["b1"][:2] == [350, 300], f"blend shape del warp (índice entre warps): {r['b1'][:2]}")
    comprobar(r["orden"] == [0, 1], f"orden de dibujo entero, empate por la lista: {r['orden']}")
    comprobar(abs(r["opac"] - 0.5) < 1e-6, f"opacidad de la rotación heredada: {r['opac']}")
    comprobar(r["nombres"] == ["lineal"], f"nombre corto del movimiento (sin personaje ni extensión): {r['nombres']}")
    comprobar(abs(r["movA"] - 0.5) <= 0.02, f"movimiento lineal a mitad de camino (1 s de 2): {r['movA']}")
    comprobar(r["expB"] == 1, f"expresión Add: {r['expB']}")


main()
from yoru import preferencias  # noqa: E402
comprobar(".koro.bin" in preferencias.EXT_LIVE2D, "las preferencias aceptan modelos .koro.bin")
try:
    preferencias.ESQUEMA["modelo"]["live2d"].validar("models/live2d/no_existe/x.koro.bin")
    comprobar(False, "rechaza un .koro.bin que no existe")
except preferencias.PreferenciaInvalida:
    comprobar(True, "rechaza un .koro.bin que no existe")

print(f"\n{len(fallos)} fallo(s)" if fallos else "\ntodo bien")
sys.exit(1 if fallos else 0)
