"""qwen_cliente.py — el lado de la app de las voces Qwen3-TTS (config.toml
[tts.voces] con motor = "qwen"): arranca el servidor de voz
(herramientas/qwen_voz_servidor.py, con el Python de [tts.qwen].python, no el
del venv) cuando hace falta, le pide el audio por HTTP local y parte las
frases que mezclan español y japonés.

El servidor lo arranca la app sola (al elegir la voz, al arrancar con ella
elegida o en la primera frase) y se cierra con ella (atexit, y si a la app la
matan, el servidor lo nota con --padre). Mientras carga, o si falla, las
frases salen con Piper (habla.py): esto solo lanza QwenNoDisponible.

Nada de esto llama al LLM.
"""
import atexit
import io
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import soundfile as sf

from yoru import config

SERVICIO = "yoru-qwen-voz"
ARRANQUE_MAX_S = 180.0   # para darlo por fallido si nunca responde
REINTENTO_S = 60.0       # tras un arranque fallido, no se reintenta antes
REINTENTO_SIN_VRAM_S = 30.0
SALIDA_SIN_VRAM = 3      # el servidor sale con esto si la GPU no tiene sitio
MARGEN_CESION_S = 30.0   # tras el keep_alive de Ollama, por si tarda en soltar la VRAM

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_t_lanzado = 0.0
_proc_respondio = False   # el que se lanzó llegó a estar listo
_fallo_hasta = 0.0
_atexit_puesto = False
_aviso_puerto = False
_gpu_cedida_hasta = 0.0   # monotonic; float("inf") = hasta que la devuelvan
_aviso_cesion = False


class QwenNoDisponible(Exception):
    """El servidor no está listo (arrancando, caído) o la síntesis falló."""


class QwenCortada(QwenNoDisponible):
    """Una síntesis de fondo cortada para dejar pasar a la conversación: hay
    que repetirla más tarde."""


def log(msg):
    print(f"  [Qwen] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Idioma
# ---------------------------------------------------------------------------

def _es_japones(c: str) -> bool:
    o = ord(c)
    return (0x3040 <= o <= 0x30FF      # hiragana y katakana (incluye ー)
            or 0x3400 <= o <= 0x4DBF   # kanji (extensión A)
            or 0x4E00 <= o <= 0x9FFF   # kanji
            or 0xFF66 <= o <= 0xFF9F   # katakana de medio ancho
            or 0x31F0 <= o <= 0x31FF)


def _clase(c: str) -> str | None:
    """"ja", "es" o None (espacios, números, signos: van con lo de al lado)."""
    if _es_japones(c):
        return "ja"
    if c.isalpha():
        return "es"
    return None


def detectar_idioma(texto: str) -> str:
    """"ja" si el texto trae hiragana, katakana o kanji y no letras latinas;
    "es" si no. Para frases mezcladas, partir_por_idioma()."""
    trozos = partir_por_idioma(texto)
    return trozos[0][0] if len(trozos) == 1 else "es"


def partir_por_idioma(texto: str) -> list[tuple[str, str]]:
    """[(idioma, trozo)] en orden: "Ya abrí el navegador. まあ、どうでもいい。"
    -> [("es", "Ya abrí el navegador."), ("ja", "まあ、どうでもいい。")]. Los
    signos y espacios se quedan con el trozo que los precede (el primero, con
    el siguiente). Un texto sin letras da [("es", texto)]."""
    trozos: list[list] = []   # [idioma, texto]
    pendiente = ""            # signos antes de la primera letra
    for c in texto:
        cl = _clase(c)
        if cl is None:
            if trozos:
                trozos[-1][1] += c
            else:
                pendiente += c
        elif trozos and trozos[-1][0] == cl:
            trozos[-1][1] += c
        else:
            trozos.append([cl, pendiente + c])
            pendiente = ""
    if not trozos:
        return [("es", texto.strip())]
    return [(cl, t.strip()) for cl, t in trozos if t.strip()]


# ---------------------------------------------------------------------------
# Servidor
# ---------------------------------------------------------------------------

def _url(cfg, ruta):
    return f"http://{cfg['host']}:{cfg['puerto']}{ruta}"


def salud(timeout=0.5) -> dict | None:
    """Lo que responde /salud si es nuestro servidor y está listo; si no, None."""
    global _aviso_puerto
    cfg = config.leer_config_qwen()
    try:
        with urllib.request.urlopen(_url(cfg, "/salud"), timeout=timeout) as r:
            datos = json.loads(r.read())
    except (OSError, ValueError):
        return None
    if datos.get("servicio") != SERVICIO:
        if not _aviso_puerto:
            log(f"el puerto {cfg['puerto']} lo usa otro programa: cambia [tts.qwen].puerto")
            _aviso_puerto = True
        return None
    return datos


def _ruta_log():
    return config.ruta_datos("qwen_voz.log")


def _cola_log(n=6) -> str:
    try:
        with open(_ruta_log(), encoding="utf-8", errors="replace") as f:
            lineas = [x.rstrip() for x in f if x.strip()]
        return " | ".join(lineas[-n:])
    except OSError:
        return "(sin log)"


def _lanzar(cfg):
    """Arranca el servidor en segundo plano (con _lock tomado)."""
    global _proc, _t_lanzado, _atexit_puesto, _proc_respondio
    ruta_log = _ruta_log()
    if os.path.exists(ruta_log):
        os.replace(ruta_log, ruta_log + ".1")
    env = dict(os.environ)
    for k in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME"):
        env.pop(k, None)
    if cfg["hf_home"]:
        env["HF_HOME"] = cfg["hf_home"]
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    salida = open(ruta_log, "w", encoding="utf-8")
    try:
        # -I: nada del entorno de la app (ni su PYTHONPATH ni la carpeta actual)
        _proc = subprocess.Popen(
            [cfg["python"], "-I", "-u", cfg["servidor"], "--padre", str(os.getpid()),
             "--puerto", str(cfg["puerto"]), "--dispositivo", cfg["dispositivo"]],
            stdout=salida, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            env=env, cwd=config.BASE_DIR, start_new_session=True)
    finally:
        salida.close()
    _t_lanzado = time.monotonic()
    _proc_respondio = False
    log(f"arrancando el servidor de voz (pid {_proc.pid}, log en {ruta_log})")
    if not _atexit_puesto:
        atexit.register(detener)
        _atexit_puesto = True


def asegurar(esperar: float = 0.0) -> bool:
    """True si el servidor está listo. Si no lo está y no hay uno arrancando,
    lo lanza. Espera hasta `esperar` segundos a que quede listo."""
    global _proc, _fallo_hasta, _proc_respondio, _aviso_cesion
    limite = time.monotonic() + esperar
    while True:
        if time.monotonic() < _gpu_cedida_hasta:
            if not _aviso_cesion:
                log("la GPU la está usando Ollama: hablo con Piper hasta que la suelte")
                _aviso_cesion = True
            return False
        if salud() is not None:
            _proc_respondio = True
            return True
        with _lock:
            ahora = time.monotonic()
            if _proc is not None and _proc.poll() is not None and _proc.returncode == SALIDA_SIN_VRAM:
                log(f"la GPU no tiene sitio para la voz Qwen: hablo con Piper y lo "
                    f"reintento en {REINTENTO_SIN_VRAM_S:.0f}s")
                _proc = None
                _fallo_hasta = ahora + REINTENTO_SIN_VRAM_S
            elif _proc is not None and _proc.poll() is not None:
                log(f"el servidor de voz se cerró (código {_proc.returncode}): {_cola_log()}")
                _proc = None
                # Si nunca llegó a responder, algo está mal (falta el modelo,
                # sin memoria...): no reintentar en bucle. Si ya funcionaba
                # (lo mataron, se cayó), se relanza enseguida.
                if not _proc_respondio:
                    _fallo_hasta = ahora + REINTENTO_S
            elif _proc is not None and ahora - _t_lanzado > ARRANQUE_MAX_S:
                log(f"el servidor de voz no respondió en {ARRANQUE_MAX_S:.0f}s: lo cierro")
                detener()
                _fallo_hasta = ahora + REINTENTO_S
            if _proc is None and ahora >= _fallo_hasta:
                cfg = config.leer_config_qwen()
                try:
                    _lanzar(cfg)
                except OSError as e:
                    log(f"no se pudo arrancar el servidor de voz ({e})")
                    _fallo_hasta = ahora + REINTENTO_S
        if time.monotonic() >= limite:
            return False
        time.sleep(0.5)


def detener():
    """Cierra el servidor que lanzó esta app (si lo lanzó ella)."""
    global _proc
    p, _proc = _proc, None
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()


def _segundos_keep_alive(keep_alive) -> float:
    """keep_alive de Ollama (30, "5m", "1h", "-1"...) en segundos; inf si es
    negativo (no descarga nunca)."""
    try:
        if isinstance(keep_alive, (int, float)):
            n = float(keep_alive)
        else:
            k = str(keep_alive).strip().lower()
            mult = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}
            unidad = next((u for u in ("ms", "s", "m", "h") if k.endswith(u)), "")
            n = float(k[:-len(unidad)] if unidad else k) * mult.get(unidad, 1)
    except ValueError:
        return 300.0
    return float("inf") if n < 0 else n


def ceder_gpu(keep_alive=0):
    """Ollama va a cargar el modelo (turno de respaldo, modo local o precarga):
    los dos no caben en los 4 GB (medido 2026-12-12: con Qwen en la GPU, Ollama
    con num_gpu 99 no carga, "cudaMalloc failed: out of memory"). Cierra el
    servidor de Qwen y no lo vuelve a arrancar hasta que pase el keep_alive de
    Ollama (+ margen) o gpu_devuelta(). Mientras, las voces Qwen hablan con
    Piper. Bloqueante (~1 s si había servidor): desde asyncio, en un hilo."""
    global _gpu_cedida_hasta, _aviso_cesion
    nuevo = time.monotonic() + _segundos_keep_alive(keep_alive) + MARGEN_CESION_S
    _gpu_cedida_hasta = max(_gpu_cedida_hasta, nuevo)
    with _lock:
        lanzado = _proc is not None and _proc.poll() is None
    if not lanzado and salud(timeout=0.3) is None:
        return
    _aviso_cesion = False
    log("Ollama necesita la GPU: cierro el servidor de la voz Qwen")
    with _lock:
        if _proc is not None:
            detener()
            return
    # Uno que no lanzó esta app (a mano, o de otra sesión): se le pide salir.
    cfg = config.leer_config_qwen()
    try:
        urllib.request.urlopen(urllib.request.Request(_url(cfg, "/salir"), data=b"{}", method="POST"),
                               timeout=2).read()
    except OSError:
        pass
    limite = time.monotonic() + 5
    while time.monotonic() < limite and salud(timeout=0.3) is not None:
        time.sleep(0.2)
    time.sleep(0.5)   # que el driver suelte la memoria


def gpu_cedida() -> bool:
    """¿Tiene Ollama la GPU (y las voces Qwen hablan con Piper)?"""
    return time.monotonic() < _gpu_cedida_hasta


def gpu_devuelta():
    """Ollama descargó su modelo: la voz Qwen puede volver (la próxima frase
    arranca el servidor)."""
    global _gpu_cedida_hasta, _aviso_cesion
    if _gpu_cedida_hasta:
        _gpu_cedida_hasta = 0.0
        _aviso_cesion = False
        log("Ollama soltó la GPU: la voz Qwen vuelve en la próxima frase")


def sintetizar(texto: str, voz: str, idioma: str, fondo: bool = False,
               esperar: float = 0.0) -> tuple[np.ndarray, int]:
    """(audio int16 mono, sample rate) de `texto` con la voz Qwen `voz` en
    `idioma` ("es"/"ja"). `fondo`: cede el turno a las frases de la
    conversación (frases fijas precargadas). Lanza QwenNoDisponible si el
    servidor no está listo en `esperar` segundos o la síntesis falla."""
    if not asegurar(esperar):
        raise QwenNoDisponible("el servidor de voz todavía no está listo")
    cfg = config.leer_config_qwen()
    cuerpo = json.dumps({"texto": texto, "voz": voz, "idioma": idioma, "fondo": fondo}).encode()
    req = urllib.request.Request(_url(cfg, "/sintetizar"), data=cuerpo, method="POST",
                                 headers={"Content-Type": "application/json"})
    # Las de fondo pueden esperar en cola a que pasen las de la conversación.
    timeout = cfg["timeout"] * (4 if fondo else 1)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            datos = r.read()
    except urllib.error.HTTPError as e:
        try:
            detalle = json.loads(e.read()).get("error", "")
        except (OSError, ValueError):
            detalle = ""
        if e.code == 409:
            raise QwenCortada("cortada para dejar pasar a la conversación") from None
        raise QwenNoDisponible(f"el servidor respondió {e.code} {detalle}".strip()) from None
    except (OSError, ValueError) as e:
        raise QwenNoDisponible(f"{type(e).__name__}: {e}") from None
    audio, sr = sf.read(io.BytesIO(datos), dtype="int16")
    if audio.ndim > 1:
        audio = audio[:, 0]
    return audio, sr


def recortar_silencio(audio: np.ndarray, sr: int, umbral=0.01, margen_s=0.05) -> np.ndarray:
    """Quita el silencio del principio y del final (deja `margen_s`)."""
    if len(audio) == 0:
        return audio
    a = np.abs(audio.astype(np.float32) / 32768.0)
    ventana = max(1, int(sr * 0.01))
    energia = np.convolve(a, np.ones(ventana) / ventana, mode="same")
    voz = np.flatnonzero(energia > umbral)
    if len(voz) == 0:
        return audio
    margen = int(sr * margen_s)
    return audio[max(0, voz[0] - margen):min(len(audio), voz[-1] + margen)]


_RE_HABLABLE = re.compile(r"\w")


def hablable(texto: str) -> bool:
    return bool(_RE_HABLABLE.search(texto))
