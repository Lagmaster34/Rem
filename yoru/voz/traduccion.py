"""traduccion.py — las voces que hablan en japonés (config.toml [tts.voces]
con idioma = "ja"): lo que Yoru dice se traduce al japonés justo antes de
sintetizarlo; el chat y las nubes siguen en español.

- Las respuestas del turno: con Groq (el mismo modelo del chat), una oración
  a la vez, desde habla.decir(). Solo durante un turno que el usuario empezó
  escribiendo o hablando: nunca una llamada por su cuenta. System prompt fijo
  (cacheable), sin nada volátil. Si falla o tarda, None: la oración sale en
  español con esa misma voz.
- Las frases fijas (frases_escritorio.json): de una tabla escrita a mano
  (frases_escritorio_ja.json), sin LLM.
"""
import asyncio
import json
import os
import time

from yoru import config

TABLA_FRASES = os.path.join(config.BASE_DIR, "frases_escritorio_ja.json")
TIMEOUT_S = 4.0
_MAX_CACHE = 300

SISTEMA = (
    "Eres un traductor del español al japonés. Traduces lo que dice Yoru, una chica tsundere "
    "que vive en la computadora de su amo. Traduce el sentido y el tono, no palabra por palabra: "
    "lo que diría una chica japonesa así (expresiones hechas, jerga gamer e insultos "
    "cariñosos por su equivalente). Devuelve SOLO la traducción, en japonés hablado y "
    "natural (registro informal, con su tono tsundere), con kanji y kana; sin romaji, sin "
    "comillas, sin notas ni explicaciones. «Amo» se traduce ご主人様. Los nombres propios, "
    "programas y siglas (PC, FPS, Firefox...) se dejan como se dicen en japonés o tal cual. "
    "Si el texto ya está en japonés, devuélvelo igual."
)

_cache: dict[str, str] = {}
_en_curso: dict[str, asyncio.Task] = {}   # traducciones lanzadas por anticipar()
_provider = None
_tabla = None
_tabla_firma = None


def log(msg):
    print(f"  [Traducción] {msg}", flush=True)


def _tiene_japones(texto: str) -> bool:
    from yoru.voz.qwen_cliente import _es_japones
    return any(_es_japones(c) for c in texto)


def _limpiar(texto: str) -> str:
    # Una sola línea: si el modelo añade una nota debajo, fuera. Y sin comillas.
    lineas = [x for x in texto.strip().splitlines() if x.strip()]
    return lineas[0].strip().strip('"«»“”「」').strip() if lineas else ""


def _groq():
    global _provider
    if _provider is None:
        from yoru import llm
        _provider = llm._groq()
    return _provider


def anticipar(texto: str) -> None:
    """Lanza la traducción en segundo plano (desde el bucle de asyncio): la
    oración acaba de salir del LLM y todavía no le toca sonar."""
    texto = texto.strip()
    if texto and texto not in _cache and texto not in _en_curso:
        tarea = asyncio.get_running_loop().create_task(_traducir(texto))
        _en_curso[texto] = tarea
        tarea.add_done_callback(lambda _t, k=texto: _en_curso.pop(k, None))


async def a_japones(texto: str) -> str | None:
    """`texto` en japonés, o None si no se pudo (sin red, sin API key, Groq
    caído, respuesta sin japonés). Con caché en memoria; si ya se estaba
    traduciendo (anticipar), espera esa misma traducción."""
    texto = texto.strip()
    if not texto:
        return None
    if texto in _cache:
        return _cache[texto]
    tarea = _en_curso.get(texto)
    if tarea is not None:
        return await asyncio.shield(tarea)
    return await _traducir(texto)


async def _traducir(texto: str) -> str | None:
    from yoru.llm.base import Message, TextDelta
    t0 = time.perf_counter()
    partes = []

    async def _leer():
        async for chunk in _groq().stream_chat(SISTEMA, [Message(role="user", content=texto)]):
            if isinstance(chunk, TextDelta):
                partes.append(chunk.text)
    try:
        await asyncio.wait_for(_leer(), TIMEOUT_S)
    except Exception as e:
        from yoru.remoto import ocultar_secretos
        log(f"no se pudo traducir ({ocultar_secretos(f'{type(e).__name__}: {e}')}): va en español")
        return None
    ja = _limpiar("".join(partes))
    if not ja or not _tiene_japones(ja):
        log(f"la traducción no trae japonés ({ja[:40]!r}): va en español")
        return None
    log(f"{time.perf_counter() - t0:.2f}s: {texto[:40]!r} -> {ja[:40]!r}")
    if len(_cache) >= _MAX_CACHE:
        _cache.pop(next(iter(_cache)))
    _cache[texto] = ja
    return ja


def frase_fija(texto: str) -> str | None:
    """La traducción escrita a mano de una frase de frases_escritorio.json, o
    None si no está. Se relee si el archivo cambia."""
    global _tabla, _tabla_firma
    try:
        st = os.stat(TABLA_FRASES)
        firma = (st.st_mtime_ns, st.st_size)
        if firma != _tabla_firma:
            with open(TABLA_FRASES, encoding="utf-8") as f:
                datos = json.load(f)
            _tabla = {k: v for k, v in datos.items() if isinstance(v, str) and not k.startswith("_")}
            _tabla_firma = firma
    except (OSError, ValueError) as e:
        if _tabla is None:
            log(f"no se pudo leer {TABLA_FRASES} ({e})")
            _tabla = {}
    return (_tabla or {}).get(texto)
