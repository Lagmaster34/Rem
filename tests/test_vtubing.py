"""VTubing: de la cara que ve MediaPipe a los números del avatar Live2D, sin cámara.

- yoru/camara/rastreo.py: ángulos de la matriz (sentidos medidos con la nariz y los
  ojos el 2026-12-05), espejo (giro, ojos, cejas, mirada y ladeo se invierten; el
  cabeceo no), apertura de los ojos relativa a la neutra, guiño frente a parpadeo,
  calibración y el filtro 1€.
- preferencias "vtubing": espejo y cámara (entero 0-9).
- yoru/servidor/vtubing.py: el lector reparte poses al avatar y el estado a todos, y
  si el proceso de la cámara sale solo, queda en error y suelta la cara.

    venv/bin/python tests/test_vtubing.py
"""
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yoru import preferencias  # noqa: E402
from yoru.camara import rastreo as R  # noqa: E402
from yoru.servidor import vtubing  # noqa: E402

fallos = []


def comprobar(cond, msg):
    print(("ok   " if cond else "MAL  ") + msg)
    if not cond:
        fallos.append(msg)


def cerca(a, b, tol=1e-6):
    return abs(a - b) <= tol


def matriz(giro=0.0, cabeceo=0.0, ladeo=0.0, t=(0.0, 0.0, -45.0)):
    """4x4 con R = Ry(giro) · Rx(cabeceo') · Rz(ladeo) (descomposición de angulos())."""
    y, x, z = map(math.radians, (giro, cabeceo, ladeo))
    cy, sy, cx, sx, cz, sz = math.cos(y), math.sin(y), math.cos(x), math.sin(x), math.cos(z), math.sin(z)
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    mul = lambda a, b: [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    r = mul(mul(ry, rx), rz)
    return [r[0] + [t[0]], r[1] + [t[1]], r[2] + [t[2]], [0, 0, 0, 1]]


# ── Ángulos ──────────────────────────────────────────────────────────────
g, c, l = R.angulos(matriz())
comprobar(cerca(g, 0) and cerca(c, 0) and cerca(l, 0), "de frente: 0, 0, 0")
for giro, cab, lad in [(20, 0, 0), (0, 15, 0), (0, 0, -10), (12, -8, 5)]:
    g, c, l = R.angulos(matriz(giro, cab, lad))
    comprobar(cerca(g, giro, 1e-6) and cerca(c, cab, 1e-6) and cerca(l, lad, 1e-6),
              f"giro {giro}, cabeceo {cab}, ladeo {lad} -> {g:.2f}, {c:.2f}, {l:.2f}")
# El sentido medido: giro + = la nariz va a la derecha de la imagen (la fila 0 de R
# por el eje z de la cara: R[0][2] > 0).
comprobar(matriz(20)[0][2] > 0 and R.angulos(matriz(20))[0] > 0, "giro + con R[0][2] > 0 (nariz a la derecha de la imagen)")

# ── De la persona al modelo ───────────────────────────────────────────────
N = dict(R.NEUTRO_INICIAL)
bs0 = {"eyeBlinkLeft": 0.05, "eyeBlinkRight": 0.05}
quieto = R.crudo(bs0, matriz())
for espejo in (True, False):
    v = R.a_live2d(quieto, N, espejo)
    comprobar(all(cerca(v[k], 0, 1e-9) for k in ("ax", "ay", "az", "ex", "ey", "boca", "forma")) and v["ojoL"] == 1 == v["ojoR"],
              f"en reposo, todo quieto y ojos abiertos (espejo {espejo})")

gira = R.crudo(bs0, matriz(giro=15))   # la persona gira hacia SU izquierda
comprobar(cerca(R.a_live2d(gira, N, True)["ax"], -15, 1e-9), "espejo: giras a tu izquierda -> mira a la izquierda de la pantalla (ax -15)")
comprobar(cerca(R.a_live2d(gira, N, False)["ax"], 15, 1e-9), "sin espejo: ax +15")
abajo = R.crudo(bs0, matriz(cabeceo=10))
comprobar(cerca(R.a_live2d(abajo, N, True)["ay"], -10, 1e-9) and cerca(R.a_live2d(abajo, N, False)["ay"], -10, 1e-9), "mirar abajo: ay -10 con y sin espejo")
ladea = R.crudo(bs0, matriz(ladeo=8))   # su ojo izquierdo más alto: la coronilla hacia su derecha
comprobar(cerca(R.a_live2d(ladea, N, True)["az"], 8, 1e-9) and cerca(R.a_live2d(ladea, N, False)["az"], -8, 1e-9),
          "ladeo: espejo -> hacia la derecha de la pantalla (az +8); sin espejo, al revés")
comprobar(R.a_live2d(R.crudo(bs0, matriz(giro=80)), N, True)["ax"] == -30, "el giro se limita a ±30")

# Guiño del ojo IZQUIERDO de la persona: en espejo cierra el ojo que se ve a ese lado
# de la pantalla, que es el DERECHO del modelo.
guino = R.crudo({"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.05}, matriz())
v = R.a_live2d(guino, N, True)
comprobar(v["ojoR"] < 0.05 and v["ojoL"] > 0.95, f"guiño izquierdo en espejo: ojoR {v['ojoR']:.2f}, ojoL {v['ojoL']:.2f}")
v = R.a_live2d(guino, N, False)
comprobar(v["ojoL"] < 0.05 and v["ojoR"] > 0.95, f"guiño izquierdo sin espejo: ojoL {v['ojoL']:.2f}")
casi = R.crudo({"eyeBlinkLeft": 0.30, "eyeBlinkRight": 0.20}, matriz())
v = R.a_live2d(casi, N, True)
comprobar(v["ojoL"] == v["ojoR"], f"ojos casi iguales: parpadean juntos ({v['ojoL']:.2f})")
comprobar(R.apertura(0.35, 0.3) > 0.9 and R.apertura(0.9, 0.3) < 0.05, "ojos entrecerrados en reposo: la neutra los cuenta como abiertos")

boca = R.crudo({**bs0, "jawOpen": 0.5, "mouthSmileLeft": 0.4, "mouthSmileRight": 0.4}, matriz())
v = R.a_live2d(boca, N, True)
comprobar(v["boca"] == 1 and v["forma"] == 1, f"boca abierta y sonrisa: boca {v['boca']}, forma {v['forma']}")
triste = R.crudo({**bs0, "mouthFrownLeft": 0.3, "mouthFrownRight": 0.3}, matriz())
comprobar(R.a_live2d(triste, N, True)["forma"] < -0.5, "comisuras abajo: forma negativa")
mira = R.crudo({**bs0, "eyeLookOutLeft": 0.5, "eyeLookInRight": 0.5}, matriz())   # mira a su izquierda
comprobar(R.a_live2d(mira, N, True)["ex"] < 0 < R.a_live2d(mira, N, False)["ex"], "mirada a su izquierda: ex - en espejo, + sin")
cejas = R.crudo({**bs0, "browInnerUp": 0.4, "browOuterUpLeft": 0.4, "browOuterUpRight": 0.4}, matriz())
v = R.a_live2d(cejas, N, True)
comprobar(v["cejaL"] > 0.5 and v["cejaR"] > 0.5, "cejas arriba: + en las dos")

# ── Calibración ───────────────────────────────────────────────────────────
cal = R.Calibracion()
torcido = R.crudo(bs0, matriz(giro=6, cabeceo=9))
terminos = [cal.sumar(torcido) for _ in range(R.CALIBRAR_CUADROS + 3)]
comprobar(terminos.count(True) == 1 and terminos[R.CALIBRAR_CUADROS - 1], "la calibración termina una vez, en el cuadro N")
v = R.a_live2d(torcido, cal.neutro, True)
comprobar(abs(v["ax"]) < 1e-6 and abs(v["ay"]) < 1e-6, "la pose calibrada cuenta como de frente")
cal.reiniciar()
comprobar(not cal.lista, "centrar vuelve a calibrar")

# ── Filtro 1€ ─────────────────────────────────────────────────────────────
f = R.FiltroEuro(1.0, 0.0)
comprobar(all(f(5.0, t / 30) == 5.0 for t in range(10)), "valor quieto: no cambia")
f = R.FiltroEuro(1.0, 0.0)
f(0.0, 0.0)
ys = [f(10.0, t / 30) for t in range(1, 60)]
comprobar(0 < ys[0] < 10 and all(a <= b for a, b in zip(ys, ys[1:])) and ys[-1] > 9, f"un salto se sigue sin pasarse ({ys[0]:.2f} … {ys[-1]:.2f})")
s = R.Suavizador()
salida = s(R.a_live2d(quieto, N, True), 0.0)
comprobar(set(salida) == set(R.a_live2d(quieto, N, True)), "el suavizador deja las mismas claves")

# ── Preferencias ──────────────────────────────────────────────────────────
for valor, ok in [(0, True), (3, True), (9, True), (10, False), (1.5, False), (True, False), ("0", False)]:
    try:
        preferencias.ESQUEMA["vtubing"]["camara"].validar(valor)
        bien = ok
    except preferencias.PreferenciaInvalida:
        bien = not ok
    comprobar(bien, f"vtubing.camara {valor!r} {'vale' if ok else 'se rechaza'}")
base = {k: c.base() for k, c in preferencias.ESQUEMA["vtubing"].items()}
comprobar(base == {"espejo": True, "camara": 0}, f"por defecto: espejo y la cámara 0 ({base})")

# ── El lector del servidor, con un proceso falso ─────────────────────────────
estados, poses = [], []
vtubing.configurar(estados.append, poses.append)
lineas = ['{"e":"listo","ancho":640,"alto":480,"fps":30}', '{"e":"cara"}',
          '{"e":"p","ax":1.5,"ay":0,"az":0}', 'basura que no es JSON', '{"e":"stats","fps":7.5,"ms":6,"cara":90,"luz":18}',
          '{"e":"sin_cara"}', '{"e":"error","msg":"La cámara dejó de mandar imagen."}']
codigo = "import sys\nfor l in sys.argv[1:]: print(l, flush=True)\nsys.exit(4)"
proc = subprocess.Popen([sys.executable, "-c", codigo, *lineas], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
vtubing._proc = proc
vtubing._estado.update(activo=True, estado="iniciando")
vtubing._leer(proc)
comprobar({"tipo": "rastreo", "d": {"ax": 1.5, "ay": 0, "az": 0}} in poses, "la pose va al avatar, sin la clave e")
comprobar(poses[-1] == {"tipo": "rastreo", "d": None}, "al salir el proceso, el avatar suelta la cara")
pasos = [e["estado"] for e in estados]
comprobar(pasos[:2] == ["buscando", "siguiendo"], f"estados: {pasos}")
comprobar("poca luz" in estados[pasos.index("siguiendo", 2)]["mensaje"] if "siguiendo" in pasos[2:] else False,
          "con poca luz y pocos cuadros, el mensaje lo dice")
final = vtubing.estado()
comprobar(final["activo"] is False and final["estado"] == "error" and "dejó de mandar" in final["mensaje"],
          f"si el proceso sale solo: apagado con el error ({final['mensaje']})")
comprobar(vtubing._proc is None, "y el servidor lo olvida (el botón puede volver a encenderla)")

print(f"\n{'TODO BIEN' if not fallos else f'{len(fallos)} FALLOS'}")
sys.exit(1 if fallos else 0)
