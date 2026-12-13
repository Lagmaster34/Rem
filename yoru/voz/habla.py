"""habla.py — síntesis de voz para un turno de conversación: Piper (voz de
Yoru, local, en CPU) -> timeline de visemes (lipsync.py) -> enviar_audio() (al
avatar por WebSocket, con fallback local a sounddevice si no hay ningún
cliente conectado).

Extraído de bench_chat.py (donde vivía todo esto originalmente, atado al
REPL) para que rem_avatar_server.py también pueda usarlo — el panel de chat
de rem_chat.py habla las respuestas igual que el REPL, con el mismo pipeline.
Mismo motivo que chat_sesion.py para SesionChat/procesar_turno(): un solo
lugar para lo que antes vivía nada más en el REPL.

_voz/_voz_lock son MÓDULO-LEVEL (una sola voz por proceso): el REPL de
bench_chat.py y el panel de chat de rem_chat.py tienen cada uno su propia
cola/worker (ver worker_habla() y CLAUDE.md, "Voz en la ventana de chat"),
pero comparten esta MISMA PiperVoice — cargarla dos veces no tiene sentido.
"""
import asyncio
import os
import re
import threading
import time

import numpy as np
import soundfile as sf
import sounddevice as sd

from yoru import config
from yoru.voz import lipsync
from yoru.servidor.rem_avatar_server import TMP_AUDIO_DIR, enviar_audio

ESPERA_CLIENTE_S = 8.0  # tiempo máximo para que un cliente WS conecte antes del fallback local

_voz = None
# Serializa la carga y cada síntesis. La carga, para que la precarga y un
# primer turno que llegue antes de que termine no carguen el modelo dos veces.
# La síntesis, porque el fonemizador de Piper (espeak-ng, piper/espeakbridge)
# es estado C global del proceso, no pensado para dos hilos a la vez — y con
# el worker del REPL y el del panel puede haber dos síntesis simultáneas. Cada
# una dura ~0,1-0,3s en CPU: serializarlas no cuesta nada perceptible.
_voz_lock = threading.Lock()


def log(msg):
    print(f"  {msg}", flush=True)


# Última vez que hubo conversación (mensaje, tecla de voz, frase dicha). La
# precarga de frases fijas de una voz Qwen solo trabaja con la conversación
# quieta: el servidor genera una frase a la vez y no puede interrumpirla, así
# que una frase fija a medias hacía esperar hasta ~9 s a la respuesta.
_ultima_actividad = 0.0


def marcar_actividad():
    global _ultima_actividad
    _ultima_actividad = time.monotonic()


def segundos_sin_actividad() -> float:
    return time.monotonic() - _ultima_actividad


def _obtener_voz():
    """Carga la PiperVoice si hace falta y devuelve la instancia cacheada.
    include_alignments=True parchea el modelo EN MEMORIA (paquete onnx) para
    exponer la duración de cada fonema, que es de donde sale el lipsync — el
    .onnx en disco no se toca. Llamar con _voz_lock tomado."""
    global _voz
    if _voz is None:
        from piper import PiperVoice
        ruta = config.leer_modelo_tts()
        log(f"cargando voz Piper ({os.path.relpath(ruta, config.BASE_DIR)})...")
        t0 = time.perf_counter()
        _voz = PiperVoice.load(ruta, include_alignments=True)
        log(f"voz Piper lista en {time.perf_counter() - t0:.2f}s "
            f"({_voz.config.sample_rate} Hz, CPU)")
    return _voz


def voz_actual() -> str:
    """Id de la voz elegida (preferencia voz.modelo; "yoru" si falla algo)."""
    try:
        from yoru import preferencias
        return preferencias.obtener("voz")["modelo"]
    except Exception:
        return "yoru"


def _datos_voz(voz_id):
    """La entrada de config.leer_voces() de esa voz, o la de Yoru si no está
    o le faltan archivos (nunca se queda sin voz)."""
    voces = config.leer_voces()
    d = voces.get(voz_id)
    if d is None or not d["disponible"]:
        if voz_id != "yoru":
            log(f"voz {voz_id!r} no disponible: hablo con la de Yoru")
        return "yoru", voces["yoru"]
    return voz_id, d


# Pausa entre los trozos de una frase que mezcla idiomas (voces Qwen).
PAUSA_ENTRE_IDIOMAS_S = 0.15
# Lipsync por volumen (los trozos en japonés, ver _timeline_por_volumen).
PASO_VOLUMEN_S = 0.08
_VOCALES_VOLUMEN = ("a", "o", "e", "a", "i", "o", "u")


def _timeline_por_volumen(audio, sr, t0=0.0):
    """Timeline de la boca a partir del volumen del audio: abierta (vocales
    que van rotando) donde suena, cerrada donde no. Para el japonés de Qwen:
    Piper (con fonemas de español) no lee kana ni kanji, así que de ahí no
    sale una alineación con sentido."""
    timeline = []
    paso = max(1, int(sr * PASO_VOLUMEN_S))
    a = audio.astype(np.float32) / 32768.0
    pico = float(np.abs(a).max()) if len(a) else 0.0
    umbral = max(0.02, 0.12 * pico)
    n_vocal = 0
    for i in range(0, len(a), paso):
        rms = float(np.sqrt(np.mean(a[i:i + paso] ** 2))) if len(a[i:i + paso]) else 0.0
        if rms > umbral:
            fonema = _VOCALES_VOLUMEN[n_vocal % len(_VOCALES_VOLUMEN)]
            n_vocal += 1
        else:
            fonema = "silencio"
        if fonema == "silencio" and timeline and timeline[-1]["viseme"] == "vrc.v_sil":
            continue
        timeline.append(lipsync._construir_evento(t0 + i / sr, fonema))
    timeline.append(lipsync._construir_evento(t0 + len(a) / sr, "silencio"))
    return timeline


def sintetizar_qwen(texto, voz_id, original=None, fondo=False, esperar=0.0):
    """Como sintetizar(), con una voz Qwen (config.toml motor = "qwen"): el
    audio sale del servidor de Qwen3-TTS (qwen_cliente.py). Una frase que
    mezcla español y japonés se parte por idioma; cada trozo va con su idioma
    (y la referencia de la voz para ese idioma) y los audios se unen.

    Lipsync: Qwen no da la duración de cada fonema. Los trozos en español se
    sintetizan TAMBIÉN con Piper (solo para el timeline: 0,1-0,3 s en CPU) y
    sus tiempos se estiran a la duración del audio de Qwen; los de japonés,
    por volumen (_timeline_por_volumen).

    `original`: la oración tal como la escribió el modelo (con el japonés en
    kana/kanji); `texto` es la forma para Piper (japonés pasado a letras). Sin
    `original`, todo se trata como `texto`. Lanza QwenNoDisponible si el
    servidor no está o falla: quien llama decide (Piper, o la frase de Yoru)."""
    from yoru.chat import chat_sesion
    from yoru.voz import qwen_cliente
    t0 = time.perf_counter()
    trozos = qwen_cliente.partir_por_idioma(original if original else texto)
    # Una voz que habla en japonés (idioma = "ja") recibe la oración ya
    # traducida: entera en japonés, aunque traiga siglas en letras ("FPS").
    if (original and config.leer_voces().get(voz_id, {}).get("idioma") == "ja"
            and any(i == "ja" for i, _ in trozos)):
        trozos = [("ja", original)]
    partes, timeline, con_alineacion, sr, t = [], [], True, None, 0.0
    for idioma, trozo in trozos:
        if original:
            t_qwen = chat_sesion._para_voz(trozo, japones=(idioma == "ja"))
            t_piper = chat_sesion._para_voz(trozo)
        else:
            t_qwen = t_piper = trozo
        if not qwen_cliente.hablable(t_qwen):
            continue
        audio, sr_q = qwen_cliente.sintetizar(t_qwen, voz_id, idioma, fondo=fondo, esperar=esperar)
        audio = qwen_cliente.recortar_silencio(audio, sr_q)
        if sr is not None and sr_q != sr:
            raise qwen_cliente.QwenNoDisponible(f"sample rate distinto entre trozos ({sr} y {sr_q})")
        sr = sr_q
        if len(audio) == 0:
            continue
        if partes:
            pausa = np.zeros(int(sr * PAUSA_ENTRE_IDIOMAS_S), dtype=np.int16)
            partes.append(pausa)
            timeline.append(lipsync._construir_evento(t, "silencio"))
            t += len(pausa) / sr
        dur = len(audio) / sr
        tl = None
        if idioma == "es":
            with _voz_lock:
                piper = _obtener_voz()
                chunks = list(piper.synthesize(t_piper, include_alignments=True))
            n_piper = sum(len(c.audio_int16_array) for c in chunks)
            if chunks and n_piper:
                tl_p, alin = lipsync.construir_timeline(chunks)
                escala = dur / (n_piper / chunks[0].sample_rate)
                tl = [dict(ev, t=t + ev["t"] * escala) for ev in tl_p]
                con_alineacion = con_alineacion and alin
        if tl is None:
            tl = _timeline_por_volumen(audio, sr, t)
        timeline.extend(tl)
        partes.append(audio)
        t += dur
    if not partes:
        return np.zeros(0, dtype=np.int16), sr or 24000, [], True
    audio = np.concatenate(partes)
    idiomas = "+".join(i for i, _ in trozos)
    log(f"voz Qwen {voz_id} ({idiomas}): {time.perf_counter() - t0:.2f}s para {len(audio) / sr:.2f}s de audio")
    return audio, sr, timeline, con_alineacion


def sintetizar(texto, voz=None, original=None):
    """Texto -> (audio int16, sample_rate, timeline, con_alineacion). Bloqueante
    (CPU): desde el loop de asyncio, llamarlo con asyncio.to_thread(). El
    sample rate sale del .onnx.json del modelo (vía AudioChunk), no está fijo.
    `voz`: id de config.toml [tts.voces] (None = la elegida en el panel). Una
    voz con `rvc` pasa el audio de Piper por el convertidor (rvc.py): sale a
    48 kHz con la misma duración, así que el timeline vale igual. Una voz Qwen
    va por sintetizar_qwen() (`original`: la oración sin pasar el japonés a
    letras); si su servidor no está listo o falla, la frase sale con Piper."""
    voz_id, datos = _datos_voz(voz or voz_actual())
    if datos["motor"] == "qwen":
        from yoru.voz import qwen_cliente
        try:
            return sintetizar_qwen(texto, voz_id, original)
        except qwen_cliente.QwenNoDisponible as e:
            log(f"voz Qwen {voz_id} no disponible ({e}): esta frase sale con Piper")
    with _voz_lock:
        piper = _obtener_voz()
        chunks = list(piper.synthesize(texto, include_alignments=True))
    if not chunks:
        return np.zeros(0, dtype=np.int16), piper.config.sample_rate, [], True
    audio = np.concatenate([c.audio_int16_array for c in chunks])
    sr = chunks[0].sample_rate
    timeline, con_alineacion = lipsync.construir_timeline(chunks)
    if datos["rvc"]:
        from yoru.voz import rvc
        t0 = time.perf_counter()
        audio = rvc.convertir(audio, sr, config.leer_hubert_rvc(), datos["rvc"], datos["semitonos"])
        log(f"conversión a {datos['nombre']}: {time.perf_counter() - t0:.2f}s "
            f"para {len(audio) / rvc.SR_SALIDA:.2f}s de audio")
        sr = rvc.SR_SALIDA
    return audio, sr, timeline, con_alineacion


def precargar_voz(voz=None):
    """Deja lista la conversión de una voz RVC (carga los ONNX y hace una
    conversión de calentamiento), o arranca el servidor de una voz Qwen y
    espera a que esté listo (él mismo se calienta). No hace nada con la de
    Yoru."""
    voz_id, datos = _datos_voz(voz or voz_actual())
    if datos["motor"] == "qwen":
        from yoru.voz import qwen_cliente
        t0 = time.perf_counter()
        if qwen_cliente.asegurar(esperar=qwen_cliente.ARRANQUE_MAX_S):
            log(f"voz {datos['nombre']} lista en {time.perf_counter() - t0:.2f}s (servidor de Qwen)")
        else:
            log(f"el servidor de la voz {datos['nombre']} no arrancó: hablo con Piper")
        return
    if not datos["rvc"]:
        return
    try:
        t0 = time.perf_counter()
        sintetizar("Hola.", voz=voz_id)
        log(f"voz {datos['nombre']} lista en {time.perf_counter() - t0:.2f}s")
    except Exception as e:
        log(f"precarga de la voz {datos['nombre']} falló, no bloqueante ({type(e).__name__}: {e})")


def precargar_tts():
    """Carga la voz y hace una síntesis de calentamiento descartada, en un
    hilo de fondo lanzado al arrancar (rem_chat.py y bench_chat.py standalone)
    — para que el primer turno no pague la carga del modelo ni la primera
    pasada de onnxruntime en frío. Con una voz RVC elegida, también su
    convertidor."""
    try:
        t0 = time.perf_counter()
        sintetizar("Hola.", voz="yoru")
        log(f"calentamiento de la voz listo en {time.perf_counter() - t0:.2f}s")
    except Exception as e:
        log(f"precarga de la voz falló, no bloqueante ({e})")
    precargar_voz()


class TurnoHabla:
    """Timing de un turno con voz activada: cuánto tarda en sonar la primera
    oración frente a cuánto tarda la respuesta completa — la comparación que
    justifica sintetizar por oración en vez de esperar todo el texto."""
    def __init__(self, t_ref=None):
        self.t_inicio = time.perf_counter()
        # Referencia externa opcional (p.ej. el instante en que se soltó la
        # tecla de push-to-talk, ver rem_avatar_server._ptt_detener): el
        # tiempo que le importa al usuario cuenta desde AHÍ, no desde que
        # arrancó el turno de LLM.
        self.t_ref = t_ref
        self.t_primer_audio = None

    def marcar_primer_audio(self):
        if self.t_primer_audio is None:
            self.t_primer_audio = time.perf_counter()
            extra = f" ({self.t_primer_audio - self.t_ref:.2f}s desde la referencia externa)" if self.t_ref else ""
            log(f"primer audio enviado a los {self.t_primer_audio - self.t_inicio:.2f}s{extra}")


def _reproducir_local(audio, sr):
    """Reproduce por el altavoz y espera a que termine (bloqueante)."""
    sd.play(audio, sr)
    sd.wait()


def habla_japones(datos) -> bool:
    """¿Esta voz dice en japonés lo que en el chat sale en español? Las voces
    con idioma = "ja" (config.toml), si el interruptor «Hablar en japonés»
    (preferencia voz.japones) está encendido; apagado, hablan en español con
    su mismo timbre."""
    if datos.get("idioma") != "ja":
        return False
    try:
        from yoru import preferencias
        return bool(preferencias.obtener("voz")["japones"])
    except Exception:
        return True


def traducir_ahora(datos) -> bool:
    """¿Hay que traducir al japonés la oración que viene? Como habla_japones(),
    pero no mientras Ollama tenga la GPU: entonces la voz Qwen está cerrada y
    la frase sale con Piper en español, así que la traducción (una llamada a
    Groq por oración) no se usaría."""
    if not habla_japones(datos):
        return False
    from yoru.voz import qwen_cliente
    return not qwen_cliente.gpu_cedida()


def anticipar(mostrar):
    """La oración acaba de salir del LLM (chat_sesion la encola): con una voz
    que habla en japonés, se empieza a traducir ya, en paralelo con lo que
    esté sonando, y decir() la encuentra hecha o a medias. Desde el bucle de
    asyncio. No hace nada con las demás voces."""
    try:
        _vid, datos = _datos_voz(voz_actual())
        if mostrar and traducir_ahora(datos):
            from yoru.voz import traduccion
            traduccion.anticipar(mostrar)
    except Exception as e:
        log(f"no se pudo anticipar la traducción ({type(e).__name__}: {e})")


# Primera oración de cada respuesta con una voz Qwen: si es larga, se parte en
# su primera coma y la primera parte empieza a sonar mientras se genera el
# resto (Qwen entrega cada audio entero: la espera es proporcional al largo).
# (mínimo de la primera parte, mínimo del resto), en caracteres.
_CORTE_ES = (14, 12)
_CORTE_JA = (6, 5)
_RE_CORTE_ES = re.compile(r"[,;:](?=\s)")
_RE_CORTE_JA = re.compile(r"[、。！？!?](?!$)")


def partir_primera(texto: str, idioma: str):
    """(primera parte, resto) cortando en la primera coma que deje las dos
    partes con sentido, o None si la oración es corta o no tiene dónde."""
    texto = texto.strip()
    minimo, minimo_resto = _CORTE_JA if idioma == "ja" else _CORTE_ES
    regex = _RE_CORTE_JA if idioma == "ja" else _RE_CORTE_ES
    for m in regex.finditer(texto):
        cabeza, resto = texto[:m.end()].strip(), texto[m.end():].strip()
        if len(cabeza) >= minimo and len(resto) >= minimo_resto:
            return cabeza, resto
    return None


async def decir(texto, mostrar=None, primera=False, al_entregar=None):
    """Sintetiza una oración y la manda al avatar (enviar_audio, con fallback
    local a sounddevice si no hay cliente WS conectado). La síntesis corre en
    un hilo aparte (asyncio.to_thread): es CPU bloqueante, y en el loop
    principal frenaría también al productor (el turno de LLM consumiendo el
    siguiente chunk). Devuelve True si el audio se entregó (por WS o local),
    para que el llamador pueda medir "tiempo hasta el primer audio".
    `mostrar`: la oración tal como se enseña (texto es la forma para la voz);
    va con el audio para la nube de diálogo de la ventana.
    `primera`: es la primera oración de la respuesta (con una voz Qwen larga,
    se parte en dos: ver partir_primera). `al_entregar`: se llama en cuanto
    sale el primer audio (con la oración partida, antes de generar el resto)."""
    log(f'hablando: "{texto}"')
    marcar_actividad()
    voz_id, datos = _datos_voz(voz_actual())
    original = mostrar
    if traducir_ahora(datos):
        # La voz habla en japonés; la nube (mostrar) sigue en español.
        from yoru.voz import traduccion
        original = await traduccion.a_japones(mostrar or texto) or mostrar
    # Piezas: (texto para Piper, lo que dice Qwen, lo que enseña la nube). La
    # segunda pieza de una oración partida no trae nube: la página alarga la
    # de la primera.
    piezas = [(texto, original, mostrar)]
    if primera and datos["motor"] == "qwen" and original:
        from yoru.chat import chat_sesion
        from yoru.voz import qwen_cliente
        idioma = qwen_cliente.detectar_idioma(original)
        corte = partir_primera(original, idioma)
        if corte:
            if idioma == "ja":
                piezas = [(texto, corte[0], mostrar), ("", corte[1], "")]
            else:
                piezas = [(chat_sesion._para_voz(c), c, m) for c, m in ((corte[0], mostrar), (corte[1], ""))]
            log(f"primera oración partida: {corte[0]!r} + {corte[1]!r}")
    entregado = False
    for t_piper, t_original, t_mostrar in piezas:
        if await _decir_pieza(t_piper, voz_id, t_original, t_mostrar):
            if not entregado and al_entregar:
                al_entregar()
            entregado = True
    return entregado


async def _decir_pieza(texto, voz_id, original, mostrar):
    t0 = time.perf_counter()
    audio, sr, timeline, con_alineacion = await asyncio.to_thread(sintetizar, texto, voz_id, original)
    dt = time.perf_counter() - t0
    dur = len(audio) / sr if sr else 0.0
    log(f"síntesis: {dt:.3f}s para {dur:.2f}s de audio ({sr} Hz"
        f"{'' if con_alineacion else ', lipsync SIN alineación: reparto parejo'})")
    if len(audio) == 0:
        return False

    ruta = os.path.join(TMP_AUDIO_DIR, f"habla_tmp_{int(time.time() * 1000)}.wav")
    entregado = False
    try:
        sf.write(ruta, audio, sr, subtype="PCM_16")

        enviado = enviar_audio(ruta, timeline, mostrar)
        if not enviado:
            log(f"esperando cliente WS conectado (máx {ESPERA_CLIENTE_S:.0f}s)...")
            t_limite = time.time() + ESPERA_CLIENTE_S
            while time.time() < t_limite and not enviado:
                await asyncio.sleep(0.3)
                enviado = enviar_audio(ruta, timeline, mostrar)

        if enviado:
            log("enviado por WebSocket — el avatar reproduce por su cuenta")
            entregado = True
        else:
            log("nadie conectado al WS — reproduciendo localmente con sounddevice")
            try:
                # En un hilo: sd.wait() espera a que termine de sonar, y aquí
                # dentro del bucle de asyncio congelaba el servidor entero (WS,
                # turnos, micrófono) mientras durara la frase.
                await asyncio.to_thread(_reproducir_local, audio, sr)
                entregado = True
            except sd.PortAudioError as e:
                log(f"no se pudo reproducir localmente ({e}) — revisa el dispositivo de audio por defecto")
    finally:
        try:
            os.remove(ruta)
        except OSError:
            pass

    return entregado


async def worker_habla(cola):
    """Consume la cola de oraciones en orden, una por vez. Como el turno
    encola cada oración en cuanto dividir_en_oraciones() la completa (sin
    esperar el resto de la respuesta, ver chat_sesion.procesar_turno), la
    síntesis de la oración N+1 arranca apenas termina la N — mientras esa N
    ya está sonando en el frontend (enviar_audio() no espera a que termine de
    reproducirse, solo despacha). `None` en la cola es la señal de cierre.

    Cada consumidor (REPL de bench_chat.py, panel de chat de rem_chat.py vía
    rem_avatar_server.py) arma su PROPIA cola + tarea de worker_habla() — no
    comparten cola entre sí, cada turno se encola solo en la cola de quien lo
    disparó. Sí comparten la voz (_voz/_voz_lock, arriba)."""
    while True:
        item = await cola.get()
        if item is None:
            cola.task_done()
            break
        # (voz, turno) o (voz, turno, texto a enseñar)
        oracion, estado, *resto = item
        try:
            primera = estado is not None and estado.t_primer_audio is None
            await decir(oracion, resto[0] if resto else None, primera=primera,
                        al_entregar=estado.marcar_primer_audio if estado is not None else None)
        except Exception as e:
            log(f"error hablando oración: {e}")
        cola.task_done()
