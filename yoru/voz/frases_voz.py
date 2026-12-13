"""frases_voz.py — las frases fijas dichas con la voz de Piper: las
reacciones del avatar de escritorio (al clic, al agarrarlo, al cambiar la
voz...) y los avisos del servidor en cualquier modo (micrófono, errores,
confirmación de apagar la PC).

Los textos viven en frases_escritorio.json (versionado; la página los lee de
ahí también). Cada frase se sintetiza UNA vez y se guarda en cache_frases/
(ignorado por git): <clave>.wav + <clave>.json (timeline de visemes). La clave
es un hash del texto tal como lo lee la voz (después de chat_sesion._para_voz)
y de la identidad del modelo Piper (ruta, tamaño, fecha y su .onnx.json), así
que cambiar una frase o la voz la regenera sola. precargar() las genera en un
hilo al arrancar, para que suenen al instante.

Cada voz (config.toml [tts.voces]) tiene su caché: la de Yoru en cache_frases/
y las demás en cache_frases/voces/<id>/, con el convertidor RVC (ruta, tamaño,
fecha) y los semitonos dentro de la identidad. Cambiar de voz no borra las
frases de la otra. Una voz Qwen (motor = "qwen") lleva en la suya el modelo,
la semilla y sus audios de referencia (ruta, tamaño, fecha y texto): nunca
reutiliza lo de Piper. Mientras una frase suya no está generada (el servidor
de Qwen arrancando, o todavía precargando), suena la de Yoru al instante.

Nada de esto llama al LLM: son textos fijos de interfaz.
"""
import hashlib
import json
import os
import threading
import time

import numpy as np
import soundfile as sf

from yoru import config

FRASES_PATH = os.path.join(config.BASE_DIR, "frases_escritorio.json")
CACHE_DIR = config.ruta_datos("cache_frases")

_lock = threading.Lock()
_lock_qwen = threading.Lock()   # aparte: generar con Qwen tarda segundos por frase
# Versión del formato de las frases de Qwen (cambiarla las regenera todas).
_VERSION_QWEN = "qwen1"
# Las frases de una voz Qwen se precargan solo tras este rato sin conversación.
CALMA_QWEN_S = 20.0
_id_modelo = None
_id_voces: dict = {}


def _log(msg):
    print(f"[Frases] {msg}", flush=True)


def _grupos() -> dict[str, list[str]]:
    try:
        with open(FRASES_PATH, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError) as e:
        _log(f"no se pudo leer {FRASES_PATH} ({e})")
        return {}
    return {k: [t for t in v if isinstance(t, str)] for k, v in datos.items() if isinstance(v, list)}


def textos() -> set[str]:
    """Todas las frases del JSON (las que se pueden pedir con voz)."""
    return {t for lista in _grupos().values() for t in lista}


def grupo(nombre: str) -> list[str]:
    """Las frases de un grupo del JSON ([] si no existe)."""
    return _grupos().get(nombre, [])


def _texto_voz(texto: str) -> str:
    from yoru.chat import chat_sesion
    return chat_sesion._para_voz(texto).strip()


def _identidad_modelo() -> str:
    global _id_modelo
    if _id_modelo is None:
        from yoru import config
        ruta = config.leer_modelo_tts()
        h = hashlib.sha256(os.path.abspath(ruta).encode())
        try:
            st = os.stat(ruta)
            h.update(f"{st.st_size}:{int(st.st_mtime)}".encode())
            with open(ruta + ".json", "rb") as f:
                h.update(f.read())
        except OSError:
            pass
        _id_modelo = h.hexdigest()[:16]
    return _id_modelo


def _identidad_voz(voz_id: str) -> str:
    """La de Piper para Yoru (la de siempre: no invalida la caché que ya
    había); para una voz RVC, además su convertidor, el HuBERT y los semitonos."""
    datos = config.leer_voces().get(voz_id)
    if datos and datos.get("motor") == "qwen":
        return _identidad_qwen(voz_id, datos)
    if not datos or not datos["rvc"]:
        return _identidad_modelo()
    if voz_id not in _id_voces:
        h = hashlib.sha256(_identidad_modelo().encode())
        for ruta in (datos["rvc"], config.leer_hubert_rvc()):
            h.update(os.path.abspath(ruta).encode())
            try:
                st = os.stat(ruta)
                h.update(f"{st.st_size}:{int(st.st_mtime)}".encode())
            except OSError:
                pass
        h.update(f"semitonos={datos['semitonos']}".encode())
        _id_voces[voz_id] = h.hexdigest()[:16]
    return _id_voces[voz_id]


def _identidad_qwen(voz_id: str, datos: dict) -> str:
    """Piper (sale de ahí el timeline) + el modelo de Qwen, la semilla y las
    referencias. Sin caché en memoria: si cambia una referencia en
    config.toml, la siguiente frase ya va con la identidad nueva."""
    q = config.leer_config_qwen()
    h = hashlib.sha256(f"{_VERSION_QWEN}|{_identidad_modelo()}|{q['modelo']}|"
                       f"semilla={q['semilla']}|idioma={datos.get('idioma')}".encode())
    for cod, (ruta, texto) in sorted(datos["refs"].items()):
        h.update(f"|{cod}|{os.path.abspath(ruta)}|{texto}".encode())
        try:
            st = os.stat(ruta)
            h.update(f"{st.st_size}:{int(st.st_mtime)}".encode())
        except OSError:
            pass
    return h.hexdigest()[:16]


def _es_qwen(voz_id: str) -> bool:
    return config.leer_voces().get(voz_id, {}).get("motor") == "qwen"


def _dir_cache(voz_id: str) -> str:
    return CACHE_DIR if voz_id == "yoru" else os.path.join(CACHE_DIR, "voces", voz_id)


def _voz_efectiva(voz_id=None) -> str:
    from yoru.voz import habla
    return habla._datos_voz(voz_id or habla.voz_actual())[0]


def _clave(texto_voz: str, voz_id: str = "yoru") -> str:
    return hashlib.sha256(f"{_identidad_voz(voz_id)}|{texto_voz}".encode()).hexdigest()[:24]


def _hablable(texto_voz: str) -> bool:
    return any(c.isalpha() for c in texto_voz)


def _lo_que_dice(texto: str, voz_id: str, japones: bool | None = None) -> str:
    """La frase tal cual o, con una voz que habla en japonés (idioma = "ja" y
    el interruptor encendido), su traducción escrita a mano (sin ella, la
    frase en español)."""
    datos = config.leer_voces().get(voz_id, {})
    if japones is None:
        from yoru.voz import habla
        japones = habla.habla_japones(datos)
    if japones and datos.get("idioma") == "ja":
        from yoru.voz import traduccion
        return traduccion.frase_fija(texto) or texto
    return texto


def _clave_frase(voz: str, texto: str, original: str, voz_id: str) -> str:
    return _clave(voz if original == texto else f"{voz}|ja={original}", voz_id)


def _leer_cache(wav, meta):
    if os.path.exists(wav) and os.path.exists(meta):
        try:
            with open(meta, encoding="utf-8") as f:
                return wav, json.load(f)["timeline"]
        except (OSError, ValueError, KeyError):
            pass
    return None


def _guardar(carpeta, wav, meta, texto, voz, audio, sr, timeline):
    os.makedirs(carpeta, exist_ok=True)
    sf.write(wav, np.asarray(audio), sr, subtype="PCM_16")
    with open(meta + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"texto": texto, "voz": voz, "timeline": timeline}, f, ensure_ascii=False)
    os.replace(meta + ".tmp", meta)


def _obtener_qwen(texto, voz, voz_id, carpeta, wav, meta, precargando, original):
    """Una frase de una voz Qwen: de su caché; si no está y es para decirla
    ya, la de Yoru (generarla tardaría segundos); al precargar, se genera.
    `original`: lo que dice la voz (la frase, o su traducción al japonés)."""
    r = _leer_cache(wav, meta)
    if r:
        return r
    if not precargando:
        return obtener(texto, "yoru")
    from yoru.voz import habla, qwen_cliente
    with _lock_qwen:
        r = _leer_cache(wav, meta)
        if r:
            return r
        t0 = time.perf_counter()
        audio, sr, timeline, _alin = habla.sintetizar_qwen(
            voz, voz_id, original=original, fondo=True, esperar=qwen_cliente.ARRANQUE_MAX_S)
        if len(audio) == 0:
            return None
        _guardar(carpeta, wav, meta, texto, voz, audio, sr, timeline)
        _log(f'generada "{texto}" ({voz_id}) en {time.perf_counter() - t0:.2f}s')
        return wav, timeline


def obtener(texto: str, voz_id: str | None = None, precargando: bool = False):
    """(ruta_wav, timeline) de `texto`, de la caché o sintetizándolo ahora.
    None si el texto no tiene nada que decir ("…"). `voz_id`: None = la
    elegida en el panel. Con una voz Qwen, si la frase no está en su caché,
    la de Yoru (y se genera solo al precargar)."""
    voz = _texto_voz(texto)
    if not _hablable(voz):
        return None
    voz_id = _voz_efectiva(voz_id)
    carpeta = _dir_cache(voz_id)
    original = _lo_que_dice(texto, voz_id)
    clave = _clave_frase(voz, texto, original, voz_id)
    wav = os.path.join(carpeta, f"{clave}.wav")
    meta = os.path.join(carpeta, f"{clave}.json")
    if _es_qwen(voz_id):
        return _obtener_qwen(texto, voz, voz_id, carpeta, wav, meta, precargando, original)
    with _lock:
        if os.path.exists(wav) and os.path.exists(meta):
            try:
                with open(meta, encoding="utf-8") as f:
                    return wav, json.load(f)["timeline"]
            except (OSError, ValueError, KeyError):
                pass
        from yoru.voz import habla
        t0 = time.perf_counter()
        audio, sr, timeline, _alin = habla.sintetizar(voz, voz=voz_id)
        if len(audio) == 0:
            return None
        os.makedirs(carpeta, exist_ok=True)
        sf.write(wav, np.asarray(audio), sr, subtype="PCM_16")
        with open(meta + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"texto": texto, "voz": voz, "timeline": timeline}, f, ensure_ascii=False)
        os.replace(meta + ".tmp", meta)
        _log(f'generada "{texto}" en {time.perf_counter() - t0:.2f}s')
        return wav, timeline


class _OtraVoz(Exception):
    pass


def _obtener_qwen_con_calma(texto, voz_id):
    """Para la precarga de una voz Qwen: espera a que la conversación lleve un
    rato quieta y genera la frase; si el servidor la corta porque llegó una de
    la conversación, la repite cuando vuelva la calma."""
    from yoru.voz import habla, qwen_cliente
    for _intento in range(10):
        while habla.segundos_sin_actividad() < CALMA_QWEN_S and _voz_efectiva() == voz_id:
            time.sleep(1.0)
        if _voz_efectiva() != voz_id:
            raise _OtraVoz()
        try:
            return obtener(texto, voz_id, precargando=True)
        except qwen_cliente.QwenCortada:
            continue
    raise qwen_cliente.QwenNoDisponible("cortada demasiadas veces")


def precargar(voz_id: str | None = None):
    """Genera las que falten de la voz (None = la elegida) y borra de su
    caché las que ya no corresponden a ninguna frase (texto cambiado o la
    voz cambiada). Para un hilo de fondo."""
    t0 = time.perf_counter()
    voz_id = _voz_efectiva(voz_id)
    carpeta = _dir_cache(voz_id)
    vigentes = set()
    qwen = _es_qwen(voz_id)
    for t in sorted(textos()):
        try:
            r = _obtener_qwen_con_calma(t, voz_id) if qwen else obtener(t, voz_id, precargando=True)
        except _OtraVoz:
            # Ya eligieron otra voz: no gastar la GPU en esta (ni borrar nada).
            _log(f"precarga de {voz_id} interrumpida: ahora suena otra voz")
            return
        except Exception as e:
            if qwen:
                # Servidor de Qwen caído: lo que falta se genera la próxima vez
                # que se elija la voz; mientras, esas frases suenan con Yoru.
                _log(f"precarga de {voz_id} interrumpida ({type(e).__name__}: {e})")
                return
            _log(f'no se pudo generar "{t}" ({type(e).__name__}: {e})')
            continue
        if r:
            vigentes.add(os.path.splitext(os.path.basename(r[0]))[0])
        if qwen and config.leer_voces().get(voz_id, {}).get("idioma") == "ja":
            # La versión del otro idioma (el interruptor «Hablar en japonés»)
            # se conserva: volver a cambiarlo no la regenera.
            voz = _texto_voz(t)
            for japones in (True, False):
                vigentes.add(_clave_frase(voz, t, _lo_que_dice(t, voz_id, japones), voz_id))
    borradas = 0
    if os.path.isdir(carpeta):
        for nombre in os.listdir(carpeta):
            ruta = os.path.join(carpeta, nombre)
            if os.path.isfile(ruta) and os.path.splitext(nombre)[0].split(".")[0] not in vigentes:
                os.remove(ruta)
                borradas += 1
    _log(f"{len(vigentes)} frases ({voz_id}) listas en {time.perf_counter() - t0:.1f}s"
         + (f" ({borradas} archivos viejos borrados)" if borradas else ""))
