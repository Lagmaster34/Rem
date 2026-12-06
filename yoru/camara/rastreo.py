"""rastreo.py — seguimiento de la cara con la webcam, para el VTubing.

Corre como un PROCESO APARTE (lo lanza y lo para yoru/servidor/vtubing.py):

    venv/bin/python -m yoru.camara.rastreo --camara 0 --espejo 1

Lee la cámara con OpenCV, busca la cara con el Face Landmarker de MediaPipe
(Google, Apache 2.0: modelo en models/mediapipe/face_landmarker.task, fuera de
git; si falta se descarga) y saca, por cada imagen con cara, los valores que el
avatar Live2D copia: giro de la cabeza, ojos, mirada, cejas y boca. Es la idea de
VTube Studio con el iPhone (52 gestos de la cara al estilo ARKit + la pose de la
cabeza), escrita aquí desde cero.

Salida: una línea JSON por evento en stdout (lo que se escribe en el fd 1 de
verdad, MediaPipe incluido, va a stderr para no ensuciarla):
    {"e":"listo", "ancho", "alto", "fps"}        cámara abierta
    {"e":"p", ...valores}                        una pose (ver a_live2d())
    {"e":"sin_cara"} / {"e":"cara"}              se perdió / volvió la cara
    {"e":"stats", "fps", "ms", "cara", "luz"}    cada STATS_S segundos
    {"e":"aviso", "msg"} / {"e":"error", "msg"}  (tras un error, el proceso sale)
Órdenes por stdin, una por línea: "centrar" (toma la pose de ahora como la
neutra), "espejo 0|1". Al cerrarse stdin (Yoru se cerró o apagó el VTubing),
suelta la cámara y sale.

Ninguna imagen se guarda ni sale de este proceso: solo los números.
"""
import argparse
import hashlib
import json
import math
import os
import sys
import threading
import time
import urllib.request

from yoru import rutas

MODELO = rutas.ruta("models", "mediapipe", "face_landmarker.task")
MODELO_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
              "face_landmarker/float16/1/face_landmarker.task")
MODELO_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"

STATS_S = 5.0
SIN_CARA_S = 0.4          # sin cara este rato: se avisa (el avatar vuelve a lo suyo)
CALIBRAR_CUADROS = 12     # cuadros con cara que promedia la pose neutra
GUINO = 0.3               # diferencia de párpados (0..1) a partir de la cual es un guiño

# Los gestos de MediaPipe vienen por lado: «Left» es el ojo / la ceja IZQUIERDA DE
# LA PERSONA (como ARKit), no el de la izquierda de la imagen.
_IZQ, _DER = "Left", "Right"


# ═══════════════════════════════════════════════════
# DE LO QUE VE MEDIAPIPE A NÚMEROS DE LA PERSONA
# ═══════════════════════════════════════════════════
def angulos(matriz) -> tuple[float, float, float]:
    """(giro, cabeceo, ladeo) en grados, de la matriz 4x4 de la cara de MediaPipe.
    Medidos con la nariz y los ojos en la imagen (2026-12-05, correlación 0,93-0,99):
    giro + = la persona gira hacia SU izquierda (la nariz va a la derecha de la
    imagen); cabeceo + = mira hacia abajo; ladeo + = su ojo izquierdo (a la derecha
    de la imagen) queda más alto que el derecho."""
    r = [[float(matriz[i][j]) for j in range(3)] for i in range(3)]
    giro = math.degrees(math.atan2(r[0][2], r[2][2]))
    cabeceo = math.degrees(math.asin(max(-1.0, min(1.0, -r[1][2]))))
    ladeo = math.degrees(math.atan2(r[1][0], r[1][1]))
    return giro, cabeceo, ladeo


def crudo(bs: dict, matriz) -> dict:
    """Los números de la persona (sin espejo ni calibración). `bs`: {nombre: 0..1}
    de los 52 gestos; `matriz`: 4x4 de la pose (traslación en cm)."""
    g = lambda n: float(bs.get(n, 0.0))
    giro, cabeceo, ladeo = angulos(matriz)
    lados = {}
    for lado, sufijo in (("izq", _IZQ), ("der", _DER)):
        lados[lado] = {
            "parpado": g("eyeBlink" + sufijo),
            "ceja": 0.5 * g("browInnerUp") + 0.5 * g("browOuterUp" + sufijo) - g("browDown" + sufijo),
        }
    # Mirada: + = hacia la izquierda de la persona (su ojo izquierdo mira «afuera», el
    # derecho «adentro», hacia la nariz); + arriba.
    mir_x = 0.5 * (g("eyeLookOut" + _IZQ) - g("eyeLookIn" + _IZQ) + g("eyeLookIn" + _DER) - g("eyeLookOut" + _DER))
    mir_y = 0.5 * (g("eyeLookUp" + _IZQ) + g("eyeLookUp" + _DER) - g("eyeLookDown" + _IZQ) - g("eyeLookDown" + _DER))
    return {
        "giro": giro, "cabeceo": cabeceo, "ladeo": ladeo,
        "parpIzq": lados["izq"]["parpado"], "parpDer": lados["der"]["parpado"],
        "cejaIzq": lados["izq"]["ceja"], "cejaDer": lados["der"]["ceja"],
        "mirX": mir_x, "mirY": mir_y,
        "boca": g("jawOpen"),
        "sonrisa": 0.5 * (g("mouthSmileLeft") + g("mouthSmileRight")),
        "mueca": 0.5 * (g("mouthFrownLeft") + g("mouthFrownRight")),
        "embudo": max(g("mouthFunnel"), g("mouthPucker")),
        "tx": float(matriz[0][3]), "ty": float(matriz[1][3]),
    }


NEUTRO_INICIAL = {"giro": 0.0, "cabeceo": 0.0, "ladeo": 0.0, "parpIzq": 0.05, "parpDer": 0.05,
                  "cejaIzq": 0.0, "cejaDer": 0.0, "mirX": 0.0, "mirY": 0.0, "boca": 0.0,
                  "sonrisa": 0.0, "mueca": 0.0, "embudo": 0.0, "tx": 0.0, "ty": 0.0}


def _lim(v, a, b):
    return a if v < a else b if v > b else v


def _suave(a, b, x):
    """smoothstep: 0 por debajo de a, 1 por encima de b."""
    t = _lim((x - a) / (b - a), 0.0, 1.0) if b > a else float(x >= b)
    return t * t * (3 - 2 * t)


def apertura(parpado: float, neutro: float) -> float:
    """Ojo abierto (1) a cerrado (0) por el parpadeo de MediaPipe, relativo al de la
    pose neutra (hay ojos que en reposo ya dan 0,2-0,3)."""
    n = min(neutro, 0.4)
    return 1.0 - _suave(n + 0.08, max(n + 0.3, 0.45), parpado)


def a_live2d(c: dict, n: dict, espejo: bool) -> dict:
    """Los números de la persona (`c`, relativos a la pose neutra `n`) en el idioma
    de un modelo Live2D. Con `espejo` el avatar es tu reflejo (giras a tu izquierda
    y gira hacia ese lado de la pantalla; guiñas tu ojo izquierdo y guiña el ojo
    que ves a ese lado), como en VTube Studio.
      ax, ay, az: ParamAngleX/Y/Z en grados (X + = mira a la derecha de la pantalla,
                  Y + = arriba, Z + = la cabeza se inclina hacia la derecha de la pantalla)
      ojoL, ojoR: apertura de los ojos IZQUIERDO y DERECHO DEL MODELO (0..1)
      ex, ey:     ParamEyeBallX/Y (-1..1)
      cejaL, cejaR: ParamBrowLY/RY (-1..1)
      boca (0..1), forma (-1 triste .. 1 sonrisa), embudo (0..1, labios en «o»)
      x, y: dónde está la cabeza respecto a la neutra (-1..1)"""
    s = -1.0 if espejo else 1.0
    # Los dos ojos parpadean juntos salvo un guiño claro (párpados que difieren en
    # GUINO o más): girando la cabeza, MediaPipe ve peor el ojo del fondo y parecería
    # que lo entrecierra. Se compara antes de apertura(), que es muy empinada.
    p_izq, p_der = c["parpIzq"] - n["parpIzq"], c["parpDer"] - n["parpDer"]
    if abs(p_izq - p_der) < GUINO:
        p_izq = p_der = (p_izq + p_der) / 2
    ojo_izq = apertura(p_izq + n["parpIzq"], n["parpIzq"])
    ojo_der = apertura(p_der + n["parpDer"], n["parpDer"])
    ceja_izq = _lim(2.0 * (c["cejaIzq"] - n["cejaIzq"]), -1.0, 1.0)
    ceja_der = _lim(2.0 * (c["cejaDer"] - n["cejaDer"]), -1.0, 1.0)
    # De frente, el lado izquierdo de la persona sale a la DERECHA de la pantalla, que
    # es el lado del ojo izquierdo del modelo; en espejo, al revés.
    if espejo:
        ojo_l, ojo_r, ceja_l, ceja_r = ojo_der, ojo_izq, ceja_der, ceja_izq
    else:
        ojo_l, ojo_r, ceja_l, ceja_r = ojo_izq, ojo_der, ceja_izq, ceja_der
    return {
        "ax": _lim(s * (c["giro"] - n["giro"]), -30.0, 30.0),
        "ay": _lim(-(c["cabeceo"] - n["cabeceo"]), -30.0, 30.0),
        # ladeo + = su lado izquierdo más alto: la coronilla se va hacia SU derecha, que
        # de frente es la izquierda de la pantalla.
        "az": _lim(-s * (c["ladeo"] - n["ladeo"]), -30.0, 30.0),
        "ojoL": ojo_l, "ojoR": ojo_r,
        "ex": _lim(s * 1.8 * (c["mirX"] - n["mirX"]), -1.0, 1.0),
        "ey": _lim(1.8 * (c["mirY"] - n["mirY"]), -1.0, 1.0),
        "cejaL": ceja_l, "cejaR": ceja_r,
        "boca": _lim(2.2 * (c["boca"] - n["boca"]), 0.0, 1.0),
        "forma": _lim(2.5 * (c["sonrisa"] - n["sonrisa"]) - 2.0 * max(0.0, c["mueca"] - n["mueca"]), -1.0, 1.0),
        "embudo": _lim(1.6 * c["embudo"], 0.0, 1.0),
        "x": _lim(s * (c["tx"] - n["tx"]) / 8.0, -1.0, 1.0),
        "y": _lim((c["ty"] - n["ty"]) / 8.0, -1.0, 1.0),
    }


class Calibracion:
    """La pose neutra: la media de los primeros CALIBRAR_CUADROS con cara (al
    arrancar o al pedir «centrar»). Mientras se llena, la media parcial."""

    def __init__(self):
        self.neutro = dict(NEUTRO_INICIAL)
        self._suma, self._n = None, 0
        self.reiniciar()

    def reiniciar(self):
        self._suma, self._n = {k: 0.0 for k in NEUTRO_INICIAL}, 0

    @property
    def lista(self) -> bool:
        return self._n >= CALIBRAR_CUADROS

    def sumar(self, c: dict) -> bool:
        """Añade un cuadro si aún calibra. True justo cuando termina."""
        if self.lista:
            return False
        self._n += 1
        for k in self._suma:
            self._suma[k] += c[k]
        self.neutro = {k: v / self._n for k, v in self._suma.items()}
        return self.lista


class FiltroEuro:
    """Filtro «1€» (Casiez et al., 2012): quieto, quita el temblor; rápido, casi no
    retrasa. Para cuadros a intervalos irregulares (la cámara frena con poca luz)."""

    def __init__(self, min_corte=1.0, beta=0.0, corte_d=1.0):
        self.min_corte, self.beta, self.corte_d = min_corte, beta, corte_d
        self.x = self.dx = self.t = None

    @staticmethod
    def _alfa(corte, dt):
        tau = 1.0 / (2 * math.pi * corte)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, t: float) -> float:
        if self.x is None or t <= self.t:
            self.x, self.dx, self.t = x, 0.0, t
            return x
        dt = t - self.t
        a_d = self._alfa(self.corte_d, dt)
        self.dx = a_d * (x - self.x) / dt + (1 - a_d) * self.dx
        a = self._alfa(self.min_corte + self.beta * abs(self.dx), dt)
        self.x, self.t = a * x + (1 - a) * self.x, t
        return self.x


# Por valor: (min_corte Hz, beta). Los ángulos van en grados; el resto, 0..1.
_FILTROS = {"ax": (1.2, 0.03), "ay": (1.2, 0.03), "az": (1.2, 0.03),
            "ojoL": (4.0, 2.0), "ojoR": (4.0, 2.0), "ex": (2.0, 1.0), "ey": (2.0, 1.0),
            "cejaL": (1.5, 0.5), "cejaR": (1.5, 0.5), "boca": (3.0, 2.0), "forma": (1.5, 0.5),
            "embudo": (2.0, 1.0), "x": (1.0, 0.5), "y": (1.0, 0.5)}


class Suavizador:
    def __init__(self):
        self.f = {k: FiltroEuro(mc, b) for k, (mc, b) in _FILTROS.items()}

    def __call__(self, v: dict, t: float) -> dict:
        return {k: round(self.f[k](x, t) if k in self.f else x, 3) for k, x in v.items()}


# ═══════════════════════════════════════════════════
# EL PROCESO
# ═══════════════════════════════════════════════════
def _salida_json():
    """Un fichero para las líneas JSON, sobre una copia del stdout real; el fd 1
    pasa a ser stderr, para que lo que MediaPipe (C++) imprima no se mezcle."""
    fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return os.fdopen(fd, "w", buffering=1, encoding="utf-8")


def _asegurar_modelo(emitir) -> None:
    if os.path.isfile(MODELO):
        return
    emitir(e="aviso", msg="Descargando el modelo de la cara (4 MB)…")
    os.makedirs(os.path.dirname(MODELO), exist_ok=True)
    tmp = MODELO + ".tmp"
    with urllib.request.urlopen(MODELO_URL, timeout=60) as r, open(tmp, "wb") as f:
        f.write(r.read())
    with open(tmp, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    if sha != MODELO_SHA256:
        os.remove(tmp)
        raise RuntimeError("el modelo de la cara descargado no es el esperado")
    os.replace(tmp, MODELO)


def _ordenes(estado: dict):
    """Hilo: lee órdenes de stdin hasta que se cierra."""
    for linea in sys.stdin:
        partes = linea.split()
        if not partes:
            continue
        if partes[0] == "centrar":
            estado["centrar"] = True
        elif partes[0] == "espejo" and len(partes) > 1:
            estado["espejo"] = partes[1] == "1"
    estado["seguir"] = False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--camara", type=int, default=0, help="número de la cámara (/dev/videoN)")
    ap.add_argument("--espejo", type=int, default=1, choices=(0, 1))
    args = ap.parse_args(argv)
    salida = _salida_json()

    def emitir(**d):
        try:
            salida.write(json.dumps(d, separators=(",", ":")) + "\n")
        except (BrokenPipeError, ValueError):   # Yoru ya no escucha
            estado["seguir"] = False

    estado = {"seguir": True, "centrar": False, "espejo": bool(args.espejo)}
    threading.Thread(target=_ordenes, args=(estado,), daemon=True, name="ordenes").start()

    os.environ.setdefault("GLOG_minloglevel", "2")
    try:
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
    except ImportError as e:
        emitir(e="error", msg=f"Falta una librería para la cámara ({e.name}). Ver INSTALL.md.")
        return 2
    try:
        _asegurar_modelo(emitir)
        detector = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=MODELO), running_mode=vision.RunningMode.VIDEO,
            num_faces=1, output_face_blendshapes=True, output_facial_transformation_matrixes=True))
    except Exception as e:
        emitir(e="error", msg=f"No se pudo preparar el detector de caras: {e}")
        return 2

    cap = cv2.VideoCapture(args.camara, cv2.CAP_V4L2)
    if not cap.isOpened():
        emitir(e="error", msg=f"No encuentro la cámara /dev/video{args.camara} (¿está conectada, "
                              "o la está usando otro programa?)")
        return 3
    try:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)
        emitir(e="listo", ancho=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
               alto=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), fps=round(cap.get(cv2.CAP_PROP_FPS)))
        return _bucle(cap, detector, mp, cv2, estado, emitir)
    finally:
        cap.release()
        detector.close()


def _bucle(cap, detector, mp, cv2, estado, emitir) -> int:
    t0 = time.monotonic()
    cal, suave = Calibracion(), Suavizador()
    ultimo_ms, fallos = -1, 0
    con_cara, ultima_cara = False, 0.0
    st = {"t": t0, "n": 0, "caras": 0, "ms": 0.0, "luz": 0.0}
    while estado["seguir"]:
        ok, img = cap.read()
        ahora = time.monotonic()
        if not ok:
            fallos += 1
            if fallos >= 30:
                emitir(e="error", msg="La cámara dejó de mandar imagen.")
                return 4
            time.sleep(0.05)
            continue
        fallos = 0
        if estado["centrar"]:
            estado["centrar"] = False
            cal.reiniciar()
        ms = max(ultimo_ms + 1, int((ahora - t0) * 1000))   # tienen que crecer siempre
        ultimo_ms = ms
        a = time.perf_counter()
        r = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,
                                               data=cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), ms)
        st["ms"] += time.perf_counter() - a
        st["n"] += 1
        if st["n"] % 10 == 1:
            st["luz"] = float(img[::8, ::8].mean())
        if r.face_landmarks and r.face_blendshapes and r.facial_transformation_matrixes:
            st["caras"] += 1
            ultima_cara = ahora
            if not con_cara:
                con_cara = True
                emitir(e="cara")
            c = crudo({b.category_name: b.score for b in r.face_blendshapes[0]},
                      r.facial_transformation_matrixes[0])
            if cal.sumar(c):
                print(f"[VTubing] pose neutra: giro {cal.neutro['giro']:+.1f}°, cabeceo "
                      f"{cal.neutro['cabeceo']:+.1f}°, ladeo {cal.neutro['ladeo']:+.1f}°", file=sys.stderr)
            emitir(e="p", **suave(a_live2d(c, cal.neutro, estado["espejo"]), ahora))
        elif con_cara and ahora - ultima_cara > SIN_CARA_S:
            con_cara = False
            emitir(e="sin_cara")
        if ahora - st["t"] >= STATS_S:
            dt = ahora - st["t"]
            emitir(e="stats", fps=round(st["n"] / dt, 1), ms=round(1000 * st["ms"] / max(1, st["n"]), 1),
                   cara=round(100 * st["caras"] / max(1, st["n"])), luz=round(st["luz"]))
            st.update(t=ahora, n=0, caras=0, ms=0.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
