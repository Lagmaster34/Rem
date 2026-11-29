"""rvc.py — conversión de voz RVC v2 en ONNX, sin torch: la voz de Piper
(Yoru) dice la frase y esto le cambia el timbre por el de otra voz (Megumin).

Tres piezas, todas con onnxruntime en CPU y numpy:
  1. HuBERT (hubert_base de RVC, capa 12, 768 dim) sobre el audio a 16 kHz:
     los "rasgos" de lo que se dice, a 50 frames/s.
  2. El tono (f0) a 100 frames/s, con YIN propio (tono_yin): Piper da una voz
     limpia y sin ruido, y YIN basta; no hace falta RMVPE.
  3. El generador RVC de la voz (48 kHz): rasgos ×2 (50 → 100 fps) + tono
     cuantizado + ruido -> audio.

Los ONNX los exportó Claude chat desde el .pth original y el hubert_base.pt
oficial de RVC (SHA-256 f54b40fd…db96); entradas y salidas, en
models/README.md ("rvc/"). Verificado contra PyTorch: HuBERT con diferencia
máx. 6e-4; la salida igual de parecida a la de PyTorch que la del propio
exportador (el NSF mete ruido aleatorio: no es idéntica muestra a muestra).

La duración del audio no cambia (480 muestras a 48 kHz por frame de 10 ms):
el timeline del lipsync, que sale de las alineaciones de Piper, sigue valiendo.

Sin el .index de RVC a propósito: acerca los rasgos a los del audio de
entrenamiento (japonés) y empeoraría la pronunciación en español.
"""
import os
import threading
import time

import numpy as np

SR_HUBERT = 16000
SR_SALIDA = 48000
HOP = 160           # 10 ms a 16 kHz: un frame de tono / de entrada del generador
RUIDO = 0.66666     # escala del ruido de entrada del generador, como RVC

_sesiones: dict = {}          # ruta absoluta -> onnxruntime.InferenceSession
_lock = threading.Lock()      # carga y conversión, una a la vez


def log(msg):
    print(f"  [RVC] {msg}", flush=True)


def remuestrear(x: np.ndarray, sr1: int, sr2: int) -> np.ndarray:
    """Remuestreo por FFT (de la frase entera: duran segundos)."""
    if sr1 == sr2 or len(x) == 0:
        return x.astype(np.float32)
    n2 = int(round(len(x) * sr2 / sr1))
    X = np.fft.rfft(x)
    Y = np.zeros(n2 // 2 + 1, complex)
    k = min(len(X), len(Y))
    Y[:k] = X[:k]
    return (np.fft.irfft(Y, n2) * n2 / len(x)).astype(np.float32)


def tono_yin(x: np.ndarray, sr: int = SR_HUBERT, hop: int = HOP, fmin: float = 65,
             fmax: float = 1000, umbral: float = 0.12) -> np.ndarray:
    """f0 en Hz por frame de `hop` muestras (0 = sordo). YIN con la función de
    diferencia calculada por FFT para todos los frames a la vez."""
    if len(x) == 0:
        return np.zeros(0, np.float32)
    W = 640
    tmax = int(sr / fmin)
    tmin = int(sr / fmax)
    L = W + tmax
    n = len(x) // hop + 1
    xp = np.pad(x, (L // 2, L), mode="reflect" if len(x) > L else "constant")
    fr = xp[np.arange(n)[:, None] * hop + np.arange(L)[None, :]]
    nfft = 1 << int(np.ceil(np.log2(2 * L)))
    acf = np.fft.irfft(np.fft.rfft(fr, nfft) * np.conj(np.fft.rfft(fr[:, :W], nfft)), nfft)[:, :tmax + 1]
    c = np.concatenate([np.zeros((n, 1)), np.cumsum(fr ** 2, 1)], 1)
    taus = np.arange(tmax + 1)
    d = c[:, W][:, None] + (c[:, taus + W] - c[:, taus]) - 2 * acf
    d[:, 0] = 0
    cm = d[:, 1:] * np.arange(1, tmax + 1) / np.maximum(np.cumsum(d[:, 1:], 1), 1e-12)
    cm = np.concatenate([np.ones((n, 1)), cm], 1)
    rms = np.sqrt(fr[:, :W].var(1))
    con_sonido = rms > max(1e-3, 0.05 * np.percentile(rms, 95))
    f0 = np.zeros(n, np.float32)
    for i in np.nonzero(con_sonido)[0]:
        fila = cm[i]
        cand = np.nonzero(fila[tmin:] < umbral)[0]
        if len(cand) == 0:
            continue
        t = cand[0] + tmin
        while t + 1 <= tmax and fila[t + 1] < fila[t]:
            t += 1
        if t <= tmin or t >= tmax:
            continue
        a, b, cc = fila[t - 1], fila[t], fila[t + 1]
        den = a - 2 * b + cc
        f0[i] = sr / (t + (0.5 * (a - cc) / den if den != 0 else 0))
    # Mediana de 3 entre frames sonoros: quita saltos de octava sueltos.
    m = f0.copy()
    for i in range(1, n - 1):
        v = sorted((f0[i - 1], f0[i], f0[i + 1]))[1]
        if f0[i] > 0 and v > 0:
            m[i] = v
    return m


def cuantizar_tono(f0: np.ndarray) -> np.ndarray:
    """f0 (Hz) -> 1..255 en la escala mel de RVC (entrada `pitch`)."""
    mel_min, mel_max = 1127 * np.log(1 + 50 / 700), 1127 * np.log(1 + 1100 / 700)
    mel = 1127 * np.log(1 + f0 / 700)
    pos = mel > 0
    mel[pos] = (mel[pos] - mel_min) * 254 / (mel_max - mel_min) + 1
    mel[mel <= 1] = 1
    mel[mel > 255] = 255
    return np.rint(mel).astype(np.int64)


def _sesion(ruta: str):
    """InferenceSession cacheada por ruta. Llamar con _lock tomado."""
    s = _sesiones.get(ruta)
    if s is None:
        import onnxruntime as ort
        t0 = time.perf_counter()
        opciones = ort.SessionOptions()
        opciones.log_severity_level = 3   # sin los avisos de inicializadores sin usar
        s = ort.InferenceSession(ruta, opciones, providers=["CPUExecutionProvider"])
        _sesiones[ruta] = s
        log(f"cargado {os.path.basename(ruta)} en {time.perf_counter() - t0:.2f}s")
    return s


def cargar(hubert: str, modelo: str) -> None:
    """Carga las dos sesiones (para precargar en un hilo de fondo)."""
    with _lock:
        _sesion(hubert)
        _sesion(modelo)


def convertir(audio_int16: np.ndarray, sr: int, hubert: str, modelo: str,
              semitonos: float = 0.0, semilla: int | None = None) -> np.ndarray:
    """Audio int16 a `sr` (la voz de Piper) -> audio int16 a 48 kHz con el
    timbre de `modelo`. Misma duración. Bloqueante (CPU): desde asyncio, en un
    hilo. `semitonos` sube o baja el tono antes de convertir."""
    if len(audio_int16) == 0:
        return np.zeros(0, np.int16)
    a16 = remuestrear(audio_int16.astype(np.float32) / 32768.0, sr, SR_HUBERT)
    with _lock:
        hub = _sesion(hubert)
        gen = _sesion(modelo)
        rasgos = hub.run(None, {"audio": a16[None]})[0]                    # [1, T50, 768]
        f0 = tono_yin(a16) * np.float32(2 ** (semitonos / 12))
        phone = np.repeat(rasgos, 2, axis=1)
        T = min(phone.shape[1], len(f0))
        rnd = np.random.default_rng(semilla).standard_normal((1, 192, T)).astype(np.float32) * RUIDO
        salida = gen.run(None, {
            "phone": np.ascontiguousarray(phone[:, :T], dtype=np.float32),
            "phone_lengths": np.array([T], np.int64),
            "pitch": cuantizar_tono(f0[:T].copy())[None],
            "pitchf": f0[:T][None].astype(np.float32),
            "ds": np.array([0], np.int64),
            "rnd": rnd,
        })[0][0, 0]
    return (np.clip(salida, -1.0, 1.0) * 32767).astype(np.int16)
