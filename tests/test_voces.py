"""Voces de Yoru (config.toml [tts.voces]) y el convertidor RVC en ONNX
(yoru/voz/rvc.py): tono, cuantización, remuestreo, voces sin archivos y la
preferencia voz.modelo. Las voces Qwen (motor = "qwen"): partir por idioma,
el texto para la voz, el lipsync estirado y que sin su servidor hable Piper;
con un Qwen falso (sin GPU ni servidor). Sin los modelos: lo que los necesita
se salta.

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
    assert voces["yoru"]["motor"] == "piper"
    for vid, d in voces.items():
        assert d["motor"] in ("piper", "qwen"), d
        if d["motor"] == "qwen":
            assert d["rvc"] is None
            q = config.leer_config_qwen()
            for cod, (ruta, texto) in d["refs"].items():
                assert cod in config.IDIOMAS_QWEN and os.path.isabs(ruta) and os.path.isfile(ruta) and texto
            assert d["disponible"] == (bool(d["refs"]) and os.path.isfile(q["python"]))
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


def test_partir_por_idioma():
    from yoru.voz.qwen_cliente import partir_por_idioma, detectar_idioma
    assert partir_por_idioma("Ya abrí el navegador. まあ、どうでもいい。") == [
        ("es", "Ya abrí el navegador."), ("ja", "まあ、どうでもいい。")]
    assert partir_por_idioma("ご主人様、カタカナもOK") == [("ja", "ご主人様、カタカナも"), ("es", "OK")]
    assert partir_por_idioma("¿Qué? 12 GB.") == [("es", "¿Qué? 12 GB.")]
    assert partir_por_idioma("...") == [("es", "...")]
    assert detectar_idioma("まあ、どうでもいい。") == "ja"
    assert detectar_idioma("Hola, ご主人様") == "es"   # mezclada: la parte habla.py
    assert detectar_idioma("maa, dou demo ii") == "es"


def test_para_voz_japones():
    from yoru.chat.chat_sesion import _para_voz
    assert "dou demo" in _para_voz("まあ、どうでもいい。")              # Piper: en letras
    assert _para_voz("まあ、どうでもいい!", japones=True) == "まあ、どうでもいい."
    assert _para_voz("Hola ご主人様!") == "Hola goshuyín sama."          # lo de siempre


class _QwenFalso:
    """Reemplaza qwen_cliente.sintetizar: un tono de 1,5x lo que tardaría Piper
    (con silencio a los lados, que se recorta) y apunta lo que le piden."""
    def __init__(self):
        self.pedidos = []

    def __call__(self, texto, voz, idioma, fondo=False, esperar=0.0):
        self.pedidos.append((texto, voz, idioma))
        sr = 24000
        dur = 0.08 * len(texto)
        t = np.arange(int(dur * sr)) / sr
        tono = (0.4 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16)
        sil = np.zeros(int(0.3 * sr), np.int16)
        return np.concatenate([sil, tono, sil]), sr


def _con_qwen_falso(f):
    from yoru.voz import qwen_cliente
    falso, real = _QwenFalso(), qwen_cliente.sintetizar
    qwen_cliente.sintetizar = falso
    try:
        return f(falso)
    finally:
        qwen_cliente.sintetizar = real


def _voz_qwen():
    for vid, d in config.leer_voces().items():
        if d["motor"] == "qwen" and d["disponible"]:
            return vid
    return None


def _hay_piper():
    return os.path.isfile(config.leer_modelo_tts())


def test_qwen_mezcla_y_lipsync():
    vid = _voz_qwen()
    if not vid or not _hay_piper():
        print("  (sin voz Qwen o sin Piper: se salta)")
        return
    from yoru.voz import habla
    from yoru.chat.chat_sesion import _para_voz
    frase = "Ya abrí el navegador. まあ、どうでもいい!"

    def probar(falso):
        audio, sr, tl, _ = habla.sintetizar(_para_voz(frase), vid, frase)
        assert [p[2] for p in falso.pedidos] == ["es", "ja"], falso.pedidos
        assert falso.pedidos[1][0] == "まあ、どうでもいい."   # el japonés, tal cual
        assert sr == 24000
        dur = len(audio) / sr
        # silencios recortados: dos tonos + la pausa entre idiomas (+ márgenes)
        esperado = 0.08 * sum(len(p[0]) for p in falso.pedidos) + habla.PAUSA_ENTRE_IDIOMAS_S
        assert abs(dur - esperado) < 0.3, (dur, esperado)
        ts = [ev["t"] for ev in tl]
        assert ts == sorted(ts) and ts[0] >= 0 and abs(ts[-1] - dur) < 0.05, (ts[:3], ts[-1], dur)
        # la boca se mueve en las dos partes
        corte = 0.08 * len(falso.pedidos[0][0])
        abiertas = [ev["t"] for ev in tl if ev["viseme"] != "vrc.v_sil"]
        assert any(t < corte for t in abiertas) and any(t > corte + 0.2 for t in abiertas)
    _con_qwen_falso(probar)


def test_qwen_sin_servidor_habla_piper():
    vid = _voz_qwen()
    if not vid or not _hay_piper():
        print("  (sin voz Qwen o sin Piper: se salta)")
        return
    from yoru.voz import habla, qwen_cliente
    real = qwen_cliente.asegurar
    qwen_cliente.asegurar = lambda esperar=0.0: False
    try:
        audio, sr, tl, _ = habla.sintetizar("Hola.", vid, "Hola.")
    finally:
        qwen_cliente.asegurar = real
    piper = habla.sintetizar("Hola.", "yoru")
    # Piper no da siempre la misma duración (VITS con ruido): basta el sample
    # rate de Piper (Qwen da 24 kHz) y una duración parecida.
    assert sr == piper[1] != 24000 and len(audio) > 0 and tl, (sr, piper[1])
    assert abs(len(audio) - len(piper[0])) / piper[1] < 0.3


def test_qwen_identidad_frases():
    vid = _voz_qwen()
    if not vid:
        print("  (sin voz Qwen: se salta)")
        return
    from yoru.voz import frases_voz
    ids = {v: frases_voz._identidad_voz(v) for v, d in config.leer_voces().items()}
    assert len(set(ids.values())) == len(ids), ids     # ninguna comparte caché
    assert frases_voz._dir_cache(vid) != frases_voz._dir_cache("yoru")


def test_tabla_frases_japones():
    """Cada frase fija hablable tiene su traducción, y es japonés."""
    from yoru.voz import frases_voz, traduccion
    from yoru.voz.qwen_cliente import _es_japones
    faltan = [t for t in frases_voz.textos() if any(c.isalpha() for c in t) and not traduccion.frase_fija(t)]
    assert not faltan, faltan
    for t in frases_voz.textos():
        ja = traduccion.frase_fija(t)
        if ja and any(c.isalpha() for c in t):
            assert any(_es_japones(c) for c in ja), (t, ja)


def test_traduccion_con_groq_falso():
    import asyncio
    from yoru.voz import traduccion
    from yoru.llm.base import TextDelta

    class Falso:
        def __init__(self, respuesta):
            self.respuesta, self.pedidos = respuesta, []

        async def stream_chat(self, system, messages, tools=None):
            self.pedidos.append((system, messages[-1].content))
            for trozo in self.respuesta:
                yield TextDelta(trozo)

    real = traduccion._provider
    try:
        traduccion._cache.clear()
        traduccion._provider = Falso(["「もう開いた", "よ、ご主人様。」\n(nota)"])
        assert asyncio.run(traduccion.a_japones("Ya lo abrí, Amo.")) == "もう開いたよ、ご主人様。"
        assert asyncio.run(traduccion.a_japones("Ya lo abrí, Amo.")) == "もう開いたよ、ご主人様。"
        assert len(traduccion._provider.pedidos) == 1        # la segunda, de la caché
        assert traduccion._provider.pedidos[0][0] == traduccion.SISTEMA   # system fijo
        traduccion._provider = Falso(["Ya lo abrí."])           # sin japonés: no vale
        assert asyncio.run(traduccion.a_japones("Otra cosa.")) is None
    finally:
        traduccion._provider = real
        traduccion._cache.clear()


def test_voz_japonesa_habla_japones():
    """Con una voz idioma = "ja", la oración traducida va entera en japonés
    (aunque traiga siglas en letras), y sin traducción va en español."""
    vid = next((v for v, d in config.leer_voces().items()
                if d["motor"] == "qwen" and d["idioma"] == "ja" and d["disponible"]), None)
    if not vid or not _hay_piper():
        print("  (sin voz Qwen japonesa o sin Piper: se salta)")
        return
    from yoru.voz import habla

    def probar(falso):
        habla.sintetizar("Me bajas los FPS.", vid, "FPSが下がるでしょ。")
        assert falso.pedidos == [("FPSが下がるでしょ。", vid, "ja")], falso.pedidos
        falso.pedidos.clear()
        habla.sintetizar("Me bajas los FPS.", vid, "Me bajas los FPS.")   # traducción fallida
        assert [p[2] for p in falso.pedidos] == ["es"], falso.pedidos
    _con_qwen_falso(probar)


def test_partir_primera():
    from yoru.voz.habla import partir_primera
    assert partir_primera("No es que me importe, pero podrías darme las gracias.", "es") == (
        "No es que me importe,", "pero podrías darme las gracias.")
    assert partir_primera("Hola, Amo.", "es") is None                   # corta
    assert partir_primera("Ya abrí el navegador y no tiene comas.", "es") is None
    assert partir_primera("Sí, claro, ya abrí el navegador que pediste.", "es") is None   # «Sí, claro,» es poco
    assert partir_primera("Ya abrí el navegador, Amo, y ahora a trabajar.", "es") == (
        "Ya abrí el navegador,", "Amo, y ahora a trabajar.")
    assert partir_primera("別に気にしてないけど、礼くらい言ってもいいんじゃない。", "ja") == (
        "別に気にしてないけど、", "礼くらい言ってもいいんじゃない。")
    assert partir_primera("バカ。", "ja") is None


def test_interruptor_japones():
    """voz.japones apagado: las voces japonesas hablan español (sin traducir) y
    sus frases fijas tienen otra clave; las demás voces, igual siempre."""
    from yoru import preferencias
    from yoru.voz import habla, frases_voz
    voces = config.leer_voces()
    vid = next((v for v, d in voces.items() if d["idioma"] == "ja" and d["disponible"]), None)
    real = preferencias.obtener
    try:
        for valor in (True, False):
            preferencias.obtener = lambda sec, _r=real, _v=valor: {**_r(sec), "japones": _v} if sec == "voz" else _r(sec)
            assert habla.habla_japones(voces["yoru"]) is False
            if vid:
                assert habla.habla_japones(voces[vid]) is valor
                t = "¿Qué quieres, Amo?"
                dice = frases_voz._lo_que_dice(t, vid)
                assert (dice != t) is valor, dice
    finally:
        preferencias.obtener = real


def test_sin_traducir_con_gpu_cedida():
    """Mientras Ollama tiene la GPU, la voz Qwen sale con Piper en español:
    no se gasta una llamada a Groq en traducir."""
    from yoru.voz import habla, qwen_cliente
    voces = config.leer_voces()
    vid = next((v for v, d in voces.items() if d["idioma"] == "ja"), None)
    if not vid:
        print("  (sin voz japonesa: se salta)")
        return
    real_hj, real_hasta = habla.habla_japones, qwen_cliente._gpu_cedida_hasta
    try:
        habla.habla_japones = lambda datos: True
        qwen_cliente._gpu_cedida_hasta = 0.0
        assert habla.traducir_ahora(voces[vid]) is True
        qwen_cliente._gpu_cedida_hasta = float("inf")
        assert qwen_cliente.gpu_cedida()
        assert habla.traducir_ahora(voces[vid]) is False
    finally:
        habla.habla_japones, qwen_cliente._gpu_cedida_hasta = real_hj, real_hasta


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_") and callable(f):
            f()
            print(f"ok {nombre}")
