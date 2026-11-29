"""Voces de Yoru (config.toml [tts.voces]) y el convertidor RVC en ONNX
(yoru/voz/rvc.py): tono, cuantización, remuestreo, voces sin archivos y la
preferencia voz.modelo. Sin los modelos: lo que los necesita se salta.

    venv/bin/python tests/test_voces.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

from yoru import config
from yoru.voz import rvc


def seno(f0, dur=1.0, sr=16000):
    t = np.arange(int(dur * sr)) / sr
    return (0.3 * np.sin(2 * np.pi * f0 * t)).astype(np.float32)


def test_tono_yin():
    for f in (110.0, 220.0, 345.0, 600.0):
        f0 = rvc.tono_yin(seno(f))
        assert len(f0) == 16000 // rvc.HOP + 1, len(f0)
        med = np.median(f0[10:-10])
        assert abs(med - f) / f < 0.01, (f, med)
    # silencio y ruido flojo: sordo
    assert (rvc.tono_yin(np.zeros(16000, np.float32)) == 0).all()
    assert rvc.tono_yin(np.zeros(0, np.float32)).size == 0
    # audio más corto que la ventana: no revienta
    assert len(rvc.tono_yin(seno(300, 0.02))) == 3


def test_cuantizar():
    q = rvc.cuantizar_tono(np.array([0, 50, 1100, 5000, 300], np.float32))
    assert q.dtype == np.int64
    assert list(q[:4]) == [1, 1, 255, 255], q
    assert 1 < q[4] < 255


def test_remuestrear():
    x = seno(300, 1.0, 22050)
    y = rvc.remuestrear(x, 22050, 16000)
    assert len(y) == 16000 and y.dtype == np.float32
    assert abs(np.median(rvc.tono_yin(y)[10:-10]) - 300) < 3
    assert rvc.remuestrear(x, 22050, 22050) is not None


def test_voces_config():
    voces = config.leer_voces()
    assert voces["yoru"]["rvc"] is None and voces["yoru"]["disponible"]
    for vid, d in voces.items():
        if d["rvc"]:
            assert os.path.isabs(d["rvc"])
            assert d["disponible"] == (os.path.isfile(d["rvc"]) and os.path.isfile(config.leer_hubert_rvc()))
    assert config.voz_por_defecto() in voces


def test_preferencia_voz():
    from yoru import preferencias
    validar = preferencias.ESQUEMA["voz"]["modelo"].validar
    assert validar("yoru") == "yoru"
    for malo in ("nadie", 3, None):
        try:
            validar(malo)
        except preferencias.PreferenciaInvalida:
            pass
        else:
            raise AssertionError(f"aceptó {malo!r}")
    for vid, d in config.leer_voces().items():
        if not d["disponible"]:
            try:
                validar(vid)
            except preferencias.PreferenciaInvalida:
                pass
            else:
                raise AssertionError(f"aceptó {vid} sin archivos")


def test_conversion_real():
    """Con los modelos de Megumin presentes: misma duración, 48 kHz, sin NaN."""
    d = config.leer_voces().get("megumin")
    if not d or not d["disponible"]:
        print("  (sin los modelos de Megumin: se salta la conversión real)")
        return
    a = (seno(330, 1.5, 22050) * 32767).astype(np.int16)
    out = rvc.convertir(a, 22050, config.leer_hubert_rvc(), d["rvc"], 0, semilla=0)
    assert out.dtype == np.int16
    assert abs(len(out) / 48000 - 1.5) < 0.03, len(out) / 48000
    assert np.abs(out).max() > 100


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_") and callable(f):
            f()
            print(f"ok {nombre}")
