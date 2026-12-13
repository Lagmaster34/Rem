"""chat_sesion.py — estado de una conversación de chat (modo activo,
provider, historial) y el turno "en crudo" contra el LLM.

Extraído de bench_chat.py (donde SesionChat y el turno vivían originalmente,
como dos copias casi idénticas: _chat() en bench_chat.py para el REPL y
_procesar_mensaje_chat() en rem_avatar_server.py para el panel de chat, que
solo diferían en el destino del texto/audio) para que el REPL de
bench_chat.py y el panel de chat HTML de rem_chat.py (servido vía
rem_avatar_server.py) usen la MISMA clase — y, cuando corren en el mismo
proceso, la MISMA instancia (ver rem_avatar_server.obtener_sesion_chat()) —
y la MISMA función de turno, en vez de mantener dos copias de "modo activo +
historial + cambiar de provider en caliente + armar el turno + consumir el
stream".

procesar_turno() cubre los dos casos (con y sin voz) mediante callbacks: cada
consumidor decide qué hacer con el texto (on_delta) y si quiere que se hable
(cola_habla) — ver su docstring.
"""
import functools
import json
import re

from yoru import config
from yoru.chat import personalidad
from yoru.chat.ejemplos_tono import EJEMPLOS_TONO
from yoru.llm import Done, Message, TextDelta, ToolCallChunk, dividir_en_oraciones, get_provider
from yoru.llm.echo import EchoProvider
from yoru.chat.tokens_contexto import PresupuestoContexto

MODOS_VALIDOS = ("ia", "eco")

# Turnos de ejemplo del tono (few-shot), convertidos una sola vez: van entre el
# system prompt y todo lo demás, idénticos en cada turno, para que system +
# ejemplos sea un prefijo cacheable. El último marca el fin de ese prefijo
# (punto de caché explícito para Claude, ver llm/claude.py). Se probó meterlos
# dentro del system (2026-11-05): dejaban de citarse como hechos del usuario,
# pero los copiaba palabra por palabra ("hola" -> la misma respuesta 10 de 10
# veces). Ver CLAUDE.md, "Ejemplos de tono".
_EJEMPLOS = tuple(
    Message(role=e["role"], content=e["content"], fin_prefijo_cache=(i == len(EJEMPLOS_TONO) - 1))
    for i, e in enumerate(EJEMPLOS_TONO)
)


def _prefijo_fijo(memoria_larga) -> list[Message]:
    """Lo que va entre el system prompt y el historial: ejemplos de tono + la
    memoria larga (si hay). Compartido por procesar_turno() y
    precargar_prefijo(), para que la precarga evalúe exactamente lo mismo."""
    prefijo = list(_EJEMPLOS)
    memoria = personalidad.construir_bloque_memoria(memoria_larga)
    if memoria:
        prefijo.append(Message(role="user", content=memoria))
    return prefijo


def precargar_prefijo(tools=None):
    """Precarga del LLM al arrancar rem_chat.py (hilo de fondo): además de
    cargar el modelo, le hace evaluar system + tools + ejemplos de tono (+
    memoria larga), el prefijo fijo de todos los turnos, para que quede en la
    caché de Ollama y el primer turno tras una (re)carga no lo pague. `tools`
    tienen que ser las mismas que ofrecerá el panel (acciones.tools_disponibles()
    del modo activo): en el template del modelo van dentro del bloque system,
    y si difieren el prefijo ya no coincide. No hace nada con Claude.

    Con tools bajo demanda (pide_herramientas()) hay dos prefijos: sin tools
    (el caso normal) y con tools. Se precargan los dos: Ollama conserva ambos
    en caché y alternar después cuesta lo mismo que no alternar (medido
    2026-11-05: solo la primera aparición de cada variante paga la evaluación
    completa, ~0,9 s sin tools y ~1,7 s con tools; luego ~130 ms por turno)."""
    from yoru import llm
    prefijo = _prefijo_fijo(personalidad.cargar_memoria_larga())
    if tools:
        llm.precargar_provider(personalidad.construir_prompt_sistema(con_herramientas=True),
                               prefijo, tools)
    llm.precargar_provider(personalidad.construir_prompt_sistema(con_herramientas=False),
                           prefijo, None)


class SesionChat:
    """Estado de una conversación: modo activo, provider y su historial.

    Agrupados acá para que cambiar_modo() sea una función limpia y reusable,
    sin nada de input()/print() ni de WebSocket pegado — eso lo maneja cada
    consumidor (repl() en bench_chat.py, _ws_handler() en
    rem_avatar_server.py).
    """

    def __init__(self, modo_inicial="ia"):
        self.modo = None
        self.provider = None
        self.historial: list[Message] = []
        # ¿El turno anterior pidió o usó herramientas? Un seguimiento corto ("en
        # firefox", "¿por qué?") las lleva también (ver procesar_turno).
        self.tools_turno_anterior = False
        self.cambiar_modo(modo_inicial)

    def cambiar_modo(self, modo):
        """Cambia el provider activo en caliente, sin reiniciar el proceso.
        Devuelve True si hubo un cambio real, False si ya estaba en ese modo
        (no-op: no pierde el historial por las dudas de un "modo ia"
        repetido). El historial no se mezcla entre modos: se limpia al
        cambiar — más simple que mantener dos historiales en paralelo, y
        evita que un modo arranque con contexto real de una conversación que
        tuvo el otro."""
        if modo not in MODOS_VALIDOS:
            raise ValueError(f"modo debe ser uno de {MODOS_VALIDOS}, no {modo!r}")
        if modo == self.modo:
            return False
        # get_provider() puede lanzar (p.ej. falta la API key del provider
        # configurado, ver llm/__init__.py) — se arma el provider nuevo ANTES
        # de tocar self.modo/self.historial, así que si falla la sesión queda
        # exactamente como estaba, no a mitad de cambio.
        nuevo_provider = EchoProvider() if modo == "eco" else get_provider()
        self.modo = modo
        self.provider = nuevo_provider
        self.historial = []
        self.tools_turno_anterior = False
        # Presupuesto de contexto (tokens_contexto.py): solo si el provider
        # tiene un num_ctx que respetar (Ollama); Claude y eco no recortan.
        num_ctx = getattr(nuevo_provider, "num_ctx", None)
        self.presupuesto = PresupuestoContexto(num_ctx) if num_ctx else None
        return True


# ── Emoción de la respuesta ─────────────────────────────────────────────
# El modelo abre la respuesta con una etiqueta [FELIZ]/[TRISTE]/[ENOJADA]/
# [SORPRENDIDA]/[AVERGONZADA]/[INDIFERENTE]/[CONFUNDIDA]/[EMOCIONADA]/[ENAMORADA]
# cuando hay una emoción clara (regla EMOCIÓN de personalidad.py
# y los ejemplos de tono). Se quita del texto ANTES de que llegue al chat y a
# la voz (si no, Piper la leería en voz alta) y se avisa por on_emocion(). Idea
# tomada del sistema de animación de Nerumi (etiqueta al inicio, sin
# etiqueta = neutral). Solo se mira el PRINCIPIO: el resto pasa tal cual.
EMOCIONES = {
    "FELIZ": "happy", "ALEGRE": "happy", "CONTENTA": "happy", "HAPPY": "happy",
    "TRISTE": "sad", "SAD": "sad",
    "ENOJADA": "angry", "ENOJADO": "angry", "BRAVA": "angry", "ANGRY": "angry",
    "SORPRENDIDA": "surprised", "SORPRENDIDO": "surprised", "SURPRISED": "surprised",
    "AVERGONZADA": "embarrassed", "AVERGONZADO": "embarrassed", "SONROJADA": "embarrassed",
    "INDIFERENTE": "unimpressed", "ABURRIDA": "unimpressed", "ABURRIDO": "unimpressed",
    "CONFUNDIDA": "confused", "CONFUNDIDO": "confused", "CONFUSA": "confused",
    "EMOCIONADA": "excited", "EMOCIONADO": "excited", "ENTUSIASMADA": "excited",
    "ENAMORADA": "love", "ENAMORADO": "love",
}
# Cualquier palabra entre corchetes al inicio se trata como etiqueta y se
# quita (también una desconocida, p. ej. [NEUTRAL] o [PENSATIVA]: leerla en
# voz alta sería peor); solo las de EMOCIONES disparan algo.
_RE_ETIQUETA = re.compile(r"\s*\[([A-Za-zÁÉÍÓÚÑáéíóúñ]{3,15})\]\s*")
_MAX_ETIQUETA = 24  # más que esto sin cerrar el corchete: no era una etiqueta


def _cierra_entrada(filtro):
    """Para los filtros del stream (generadores async que reciben `chunks`):
    cuando el filtro termina o se cierra, cierra también su entrada. Así, si
    uno de más abajo corta la respuesta (_limitar_oraciones), el cierre baja
    filtro por filtro hasta stream_chat(), que cierra la conexión HTTP y Ollama
    deja de generar. Sin esto, salir de un `async for` NO cierra el generador
    de entrada: quedaría suspendido hasta que el GC lo finalice (el problema de
    "Task was destroyed but it is pending!" documentado en llm/local.py)."""
    @functools.wraps(filtro)
    async def envuelto(chunks, *args, **kwargs):
        gen = filtro(chunks, *args, **kwargs)
        try:
            async for x in gen:
                yield x
        finally:
            await gen.aclose()
            if hasattr(chunks, "aclose"):
                await chunks.aclose()
    return envuelto


@_cierra_entrada
async def _extraer_emocion(chunks, on_etiqueta):
    """Deja pasar el stream, pero retiene el principio del texto hasta saber
    si empieza con una etiqueta de emoción; si sí, la quita y llama
    on_etiqueta(palabra). Si no, suelta lo retenido tal cual."""
    retenido = ""
    decidido = False
    inicio_pendiente = True   # el espacio inicial (tras la etiqueta o no) se quita
    async for chunk in chunks:
        if decidido:
            if inicio_pendiente and isinstance(chunk, TextDelta):
                texto = chunk.text.lstrip()
                if not texto:
                    continue
                inicio_pendiente = False
                chunk = TextDelta(texto)
            yield chunk
            continue
        if not isinstance(chunk, TextDelta):
            # Tool call o fin antes de decidir: lo retenido no era etiqueta.
            decidido = True
            if retenido:
                yield TextDelta(retenido)
            yield chunk
            continue
        retenido += chunk.text
        inicio = retenido.lstrip()
        if not inicio:
            continue
        if not inicio.startswith("["):
            decidido = True
            inicio_pendiente = False
            yield TextDelta(inicio)
            continue
        m = _RE_ETIQUETA.match(retenido)
        if m:
            decidido = True
            on_etiqueta(m.group(1))
            if retenido[m.end():].strip():
                inicio_pendiente = False
                yield TextDelta(retenido[m.end():].lstrip())
        elif "]" in inicio or len(inicio) > _MAX_ETIQUETA:
            decidido = True
            inicio_pendiente = False
            yield TextDelta(inicio)
    if not decidido and retenido.strip():
        yield TextDelta(retenido.lstrip())


# ── Marcas que el modelo no debería escribir nunca ───────────────────────
# El modelo chico a veces escribe como TEXTO lo que debería ser una tool call o
# una etiqueta inventada ("[ENJOYED abrir_programa('steam')]", medido en el
# banco del 2026-11-05). Se quita del texto antes de que llegue al chat, a la
# voz y al historial (si quedara en el historial, el modelo lo imitaría), y se
# registra en el log. La etiqueta de emoción del principio ya la sacó antes
# _extraer_emocion(). Una llamada es un nombre con "_" seguido de paréntesis,
# o cualquier nombre con un único argumento entre comillas: "print('hola')"
# también se quita (Yoru habla, no escribe código).
_RE_CORCHETES = re.compile(r"\[[^\[\]\n]{0,200}\]")
_RE_LLAMADA = re.compile(r"\b\w*_\w*\([^()\n]{0,200}\)"
                         r"|\b[^\W\d]\w*\(\s*(['\"])[^'\"\n]{0,200}\1\s*\)")
# Lo que podría ser el principio de una marca todavía incompleta al final del
# texto recibido: un "[" sin cerrar, o la última palabra (con o sin "(..."
# abierto), que se retiene hasta ver qué la sigue.
_RE_MARCA_PENDIENTE = re.compile(r"(\[[^\]\n]{0,200}|\b\w+(\([^)\n]{0,200})?)$")


# Un bloque de código ``` completo: lo de dentro no lo toca ningún filtro del
# chat (ni marcas ni párrafo); la voz sí lo aplana (_para_voz).
_RE_BLOQUE_CODIGO = re.compile(r"(```.*?```)", re.DOTALL)


def _limpiar_marcas(texto: str) -> tuple[str, list[str]]:
    """Quita corchetes y llamadas tipo funcion('...') fuera de los bloques ```
    completos (dentro, `arr[0]` o `print('x')` son código). Devuelve
    (texto, quitados)."""
    quitados = []

    def _quitar(m):
        quitados.append(m.group(0))
        return ""

    def _fuera(parte):
        n = len(quitados)
        parte = _RE_LLAMADA.sub(_quitar, _RE_CORCHETES.sub(_quitar, parte))
        if len(quitados) > n:
            parte = re.sub(r"[ \t]{2,}", " ", parte)
            parte = re.sub(r" +([.,;:…?])", r"\1", parte)
            parte = re.sub(r"[,;:]+([.…?])", r"\1", parte)
        return parte
    partes = _RE_BLOQUE_CODIGO.split(texto)
    texto = "".join(p if i % 2 else _fuera(p) for i, p in enumerate(partes))
    return texto, quitados


def _inicio_sin_cerrar(texto: str) -> int | None:
    """Dónde empieza, al final de `texto`, algo que todavía puede ser un bloque
    ``` o una marca: un ``` sin cerrar, uno o dos ` sueltos al final, o un "["
    sin cerrar. None si no hay nada pendiente."""
    vallas = [m.start() for m in re.finditer("```", texto)]
    if len(vallas) % 2:
        return vallas[-1]
    # Acentos graves sueltos al final: lo que sobra de un múltiplo de 3 puede ser
    # el principio de una valla (un "```" completo al final ya es una valla).
    sueltos = (len(texto) - len(texto.rstrip("`"))) % 3
    if sueltos:
        return len(texto) - sueltos
    # \Z y no $: en Python $ también acepta "antes del \n final".
    m = re.search(r"\[[^\]\n]{0,200}\Z", texto)
    return m.start() if m else None


@_cierra_entrada
async def _quitar_marcas(chunks, on_quitado):
    """Deja pasar el stream sin las marcas de _limpiar_marcas(). Retiene solo
    la cola que podría ser una marca a medio llegar (un "[" abierto o la
    última palabra): el texto visible va como mucho una palabra por detrás."""
    pendiente = ""
    fin_con_espacio = True   # lo ya emitido termina en espacio (o no hay nada)
    tras_marca = False       # se quitó una marca y todavía no salió texto después

    def _soltar(final):
        nonlocal pendiente, fin_con_espacio, tras_marca
        # Con un "[" o un bloque ``` todavía abiertos, lo que va desde ahí ni se
        # mira: quitar ya una llamada de dentro y después "[ENJOYED ]" daría el
        # mismo texto pero un log distinto según cómo llegue partido, y dentro
        # de un bloque de código no hay que quitar nada.
        abierto = None if final else _inicio_sin_cerrar(pendiente)
        retenido = pendiente[abierto:] if abierto is not None else ""
        limpio, quitados = _limpiar_marcas(pendiente[:abierto] if abierto is not None else pendiente)
        for q in quitados:
            on_quitado(q)
        tras_marca = tras_marca or bool(quitados)
        if tras_marca and fin_con_espacio:
            # El espacio de antes de la marca ya salió: no duplicarlo.
            limpio = limpio.lstrip(" \t")
        m = None if final or retenido else _RE_MARCA_PENDIENTE.search(limpio)
        corte = m.start() if m else len(limpio)
        pendiente = limpio[corte:] + retenido
        listo = limpio[:corte]
        if final and tras_marca:
            listo = listo.rstrip(" \t")
        if listo:
            fin_con_espacio = listo[-1].isspace()
            tras_marca = tras_marca and not listo.strip()
        return listo

    async for chunk in chunks:
        if isinstance(chunk, TextDelta):
            pendiente += chunk.text
            listo = _soltar(final=False)
            if listo:
                yield TextDelta(listo)
            continue
        if pendiente:
            listo = _soltar(final=True)
            if listo:
                yield TextDelta(listo)
        yield chunk
    if pendiente:
        listo = _soltar(final=True)
        if listo:
            yield TextDelta(listo)


# ── Un solo párrafo ───────────────────────────────────────────────────────
# Yoru habla: la respuesta es un párrafo. Se añadió cuando los ejemplos de tono
# fueron un rato dentro del system (una línea por turno) y el 4B partía en
# líneas el 25-35 % de las respuestas (2026-11-05); se queda como garantía.
# Fuera de los bloques ``` los saltos se juntan con un espacio. Dentro de un bloque de código no se toca nada, y el salto de
# línea de justo antes y después de cada bloque se conserva. La voz aplana
# todo, código incluido (_para_voz).
_RE_SALTO = re.compile(r"[ \t]*\n\s*")
# Un espacio delante de un signo (queda al quitar una marca: "Hecho [X]." ->
# "Hecho ."). Los "…" no: " …no" es habla normal.
_RE_ESPACIO_SIGNO = re.compile(r"[ \t]+([.,;:?!])")


@_cierra_entrada
async def _un_parrafo(chunks):
    """Ver arriba. Retiene lo que todavía puede cambiar según lo que llegue
    (el espacio del final, uno o dos ` que pueden ser el principio de una
    valla ```): el resultado no depende de cómo llegue partido el texto."""
    buf = ""
    dentro = False        # dentro de un bloque ```
    tras_cierre = False   # acaba de cerrarse un bloque: su salto se conserva
    hay_texto = False     # ya salió algo (el salto antes de un bloque se conserva)

    def _fuera(parte):
        """Aplana un trozo de fuera de los bloques."""
        nonlocal tras_cierre
        if tras_cierre and parte:
            cab = len(parte) - len(parte.lstrip(" \t\n"))
            pre = "\n" if "\n" in parte[:cab] else parte[:cab]
            parte = pre + _RE_SALTO.sub(" ", parte[cab:])
            tras_cierre = False
        else:
            parte = _RE_SALTO.sub(" ", parte)
        return _RE_ESPACIO_SIGNO.sub(r"\1", parte)

    def _procesar(final):
        nonlocal buf, dentro, tras_cierre, hay_texto
        salida = []
        while True:
            i = buf.find("```")
            if i < 0:
                break
            trozo, buf = buf[:i], buf[i + 3:]
            if dentro:
                salida.append(trozo + "```")
                dentro, tras_cierre = False, True
            else:
                cola = trozo[len(trozo.rstrip(" \t\n")):]
                cuerpo = _fuera(trozo[:len(trozo) - len(cola)])
                sep = "\n" if "\n" in cola else cola
                salida.append(cuerpo + (sep if cuerpo or tras_cierre or hay_texto else "") + "```")
                dentro, tras_cierre = True, False
        # Lo que queda sin valla completa: se suelta salvo lo que aún puede cambiar.
        if final:
            listo, buf = (buf, "") if dentro else (buf.rstrip(" \t\n"), "")
        else:
            corte = len(buf) - (len(buf) - len(buf.rstrip("`"))) % 3
            if not dentro:
                corte = len(buf[:corte].rstrip(" \t\n"))
            listo, buf = buf[:corte], buf[corte:]
        salida.append(listo if dentro else _fuera(listo))
        texto = "".join(salida)
        hay_texto = hay_texto or bool(texto)
        return texto

    async for chunk in chunks:
        if isinstance(chunk, TextDelta):
            buf += chunk.text
            texto = _procesar(final=False)
            if texto:
                yield TextDelta(texto)
            continue
        texto = _procesar(final=True)
        if texto:
            yield TextDelta(texto)
        yield chunk
    texto = _procesar(final=True)
    if texto:
        yield TextDelta(texto)


# ── Tope de oraciones ([respuesta].max_oraciones) ─────────────────────────
# Mismo criterio de "oración" que llm/sentence_splitter (. ! ? seguidos de
# espacio; "…" no corta; fragmentos de menos de 3 caracteres no cuentan).
_FIN_ORACION = re.compile(r"(?<=[.!?])\s+")


@_cierra_entrada
async def _limitar_oraciones(chunks, max_oraciones, on_corte):
    """Deja pasar el stream hasta completar `max_oraciones` oraciones; ahí
    emite un Done(reason="limite_oraciones", usage=None) y termina, y
    _cierra_entrada() cierra la conexión con el modelo. Lo que vendría después
    nunca se genera, así que no llega al chat, a la voz ni al historial. Una
    oración solo se da por terminada cuando llega el espacio que la sigue: si
    la respuesta acaba justo en la N-ésima, no hay corte."""
    acum = ""
    emitido = 0
    async for chunk in chunks:
        if not isinstance(chunk, TextDelta):
            yield chunk
            continue
        acum += chunk.text
        cuenta, desde, corte = 0, 0, None
        for m in _FIN_ORACION.finditer(acum):
            if acum.count("```", 0, m.start()) % 2:
                continue    # dentro de un bloque de código no se corta
            if len(acum[desde:m.start()].strip()) >= 3:
                cuenta += 1
                if cuenta == max_oraciones:
                    corte = m.start()
                    break
            desde = m.end()
        if corte is None:
            yield TextDelta(acum[emitido:])
            emitido = len(acum)
            continue
        if corte > emitido:
            yield TextDelta(acum[emitido:corte])
        on_corte(max_oraciones)
        yield Done(reason="limite_oraciones", usage=None)
        return


# ── Filtro previo al TTS (solo el audio: el chat muestra el texto tal cual) ──
# Yoru nunca exclama: "!" y "¡" pasan a punto, así Piper no le pone entonación
# de exclamación si al modelo se le escapa una. Y Piper (espeak "es") no lee
# japonés: la muletilla va en romaji. Ojo con lo que espeak "es" hace con el
# romaji (medido con voz.phonemize, WAV en ~/Descargas/prueba-voz): "ii" lo lee
# como el número romano II ("dos") y una "í" sola como "í acentuada"; "íi" da
# una i larga. La jerga en inglés va escrita como suena.
_SUSTITUCIONES_VOZ = (
    (re.compile(r"まあ[、,\s]*どうでもいい"), "maa, dou demo íi"),
    # Cómo llama al usuario: en romaji (o en kanji, si se le escapa) Piper lo
    # leería letra a letra o nada; "goshuyín" sale /gosuʝín/ (la h no suena).
    (re.compile(r"ご主人(様|さま)|\bgo[- ]?shujin[- ]?sama\b", re.IGNORECASE), "goshuyín sama"),
    (re.compile(r"\bskill issue\b", re.IGNORECASE), "skil íshiu"),
    (re.compile(r"\bnpcs\b", re.IGNORECASE), "enpisís"),
    (re.compile(r"\bnpc\b", re.IGNORECASE), "enpisí"),
    (re.compile(r"¡"), ""),     # el de apertura se quita: como punto partía la frase
    (re.compile(r"!"), "."),
)


# Las dos primeras pasan el japonés a letras para Piper, que no lee kana ni
# kanji; una voz que sí habla japonés (Qwen) lo recibe tal cual (japones=True).
_SUSTITUCIONES_SOLO_PIPER = _SUSTITUCIONES_VOZ[:2]


def _para_voz(texto: str, japones: bool = False) -> str:
    # Red de seguridad: el stream ya viene sin marcas (_quitar_marcas), pero
    # nada entre corchetes ni ninguna llamada a función debe llegar a Piper.
    texto, quitados = _limpiar_marcas(texto)
    if quitados:
        print(f"  [Marcas] quitado antes del TTS: {quitados}", flush=True)
    # La voz va siempre en un párrafo, también lo que fuera un bloque de código.
    texto = re.sub(r"\s*\n\s*", " ", texto.replace("```", " "))
    for sustitucion in _SUSTITUCIONES_VOZ:
        if japones and sustitucion in _SUSTITUCIONES_SOLO_PIPER:
            continue
        patron, reemplazo = sustitucion
        texto = patron.sub(reemplazo, texto)
    # "¡Hola" quedaría ".Hola": sin punto suelto al inicio.
    return texto.lstrip(". ").strip() or texto.strip()


def _anticipar_voz(oracion: str) -> None:
    """Con una voz que habla en japonés, la traducción de la oración empieza
    ya, mientras suena la anterior (ver habla.anticipar)."""
    from yoru.voz import habla
    habla.anticipar(oracion)


async def _pasar_por(chunks, on_chunk):
    """Deja pasar cada chunk tal cual, pero además llama on_chunk(chunk) al
    vuelo. Los async generators son de un solo consumidor — esto es lo que
    permite recolectar TextDelta/ToolCallChunk/Done y, A LA VEZ, que
    dividir_en_oraciones() extraiga oraciones del MISMO stream para la voz,
    sin tener que bifurcarlo de verdad."""
    async for chunk in chunks:
        on_chunk(chunk)
        yield chunk


# Verbos que piden abrir algo (normalizados, sin tildes): "ábreme el navegador"
# puede llegar como abrir_programa('firefox') sin nombrarlo, así que basta el
# verbo; sin verbo, tiene que aparecer el nombre del programa.
_RE_PEDIDO_ABRIR = re.compile(r"\b(abr|lanz|inici|ejecut|arranc|corr[ea]|pon(e|me|le)?\b|open)")
# Las de internet: además, ir/entrar/buscar/mostrar ("llévame a youtube", "busca",
# "quiero ver", "enséñame"). Nombrar una página en la charla ("vi un video en
# youtube") ofrece las tools pero no basta para usarlas.
_RE_PEDIDO_WEB = re.compile(r"\b(busc|googl|entr[ae]|ve\b|vete|vamos|llev|muestr|ensen|mete|quiero ver|reproduc)")


# Un mensaje corto justo después de un turno con herramientas es un seguimiento
# del pedido y también las lleva (procesar_turno).
_MAX_PALABRAS_SEGUIMIENTO = 12
# Llamadas al modelo por turno con herramientas: pide una tool, ve el resultado,
# como mucho prueba otra, y contesta.
_MAX_LLAMADAS_TURNO = 3
# Tras una herramienta, un 429 corto de Groq se espera (ver RespaldoProvider).
_ESPERA_429_TRAS_TOOL_S = 4.0


def pide_herramientas(texto_usuario: str, disparadores: list[str]) -> str | None:
    """¿El mensaje muestra intención clara de usar una tool? Devuelve el primer
    disparador que coincide (config.toml [herramientas]) o None. Palabra
    completa, sin mayúsculas ni tildes; "*" al final acepta cualquier
    terminación ("busca*" -> "búscame"). Sin coincidencia, el turno va sin
    tools: el modelo chico no puede llamarlas por error y el prompt pesa menos."""
    return personalidad.palabra_clave(texto_usuario, disparadores)


# ── Modo serio ([modo_serio] de config.toml) ─────────────────────────────
# Se detecta en código, como la fecha: con la regla larga siempre en el system,
# el 4B no la seguía (0 de 5 frases serias bien, 2026-11-05). La instrucción va
# pegada al final del último mensaje SOLO en ese turno: no toca el prefijo
# cacheado ni queda en el historial. Va entre corchetes: si el modelo la
# repitiera, _quitar_marcas la saca. Está escrita en positivo a propósito (qué
# hacer, no qué evitar): la hipótesis medida es que las negaciones del tipo
# "no le busques el lado bueno" sembraban justo eso.
#
# Un ejemplo fijo por CATEGORÍA ([modo_serio.categorias]), escrito genérico para
# que encaje aunque el modelo lo copie literal (lo hace casi siempre: con 4
# ejemplos rotando al azar copió 10 de 12 veces, a veces uno que no venía al
# caso; sin ejemplo no copió pero juzgó o reinterpretó 8 de 12, 2026-11-05).
_INSTRUCCION_MODO_SERIO = (
    "[Modo serio: esto le duele de verdad. Contesta en una o dos frases sencillas, "
    "sin burla ni jerga y sin llamarlo Amo (si lo nombras, por su nombre). Nombra lo que pasó tal como él lo "
    "cuenta, quédate a su lado y, como mucho, hazle una pregunta.{ejemplo}{glosa}]")
EJEMPLOS_MODO_SERIO = {
    "muerte":  "…Lo siento mucho. Perder a alguien duele de verdad. ¿Quieres contarme de esa persona?",
    "ruptura": "…Lo siento. Que se termine algo así duele mucho. ¿Cómo lo estás llevando?",
    "trabajo": "…Eso es un golpe duro. Quedarse sin trabajo descoloca a cualquiera. ¿Cómo estás?",
    "soledad": "…Sentirse así pesa mucho. Aquí estoy; cuéntame lo que quieras, sin prisa.",
    "estres":  "…Suena a que llevas demasiado encima. Cuéntame qué es lo que más te pesa ahora.",
}


def instruccion_modo_serio(categoria: str, texto_usuario: str = "", glosario: dict | None = None) -> str:
    """La instrucción de modo serio con el ejemplo de `categoria` (sin ejemplo si
    la categoría no tiene) y las aclaraciones del glosario que aparezcan en el
    mensaje ("la u" = la universidad)."""
    ejemplo = EJEMPLOS_MODO_SERIO.get(categoria)
    glosas = [f"«{k}» es {v}" for k, v in (glosario or {}).items()
              if personalidad.palabra_clave(texto_usuario, [k])]
    return _INSTRUCCION_MODO_SERIO.format(
        ejemplo=f" Ejemplo de tono: «{ejemplo}»" if ejemplo else "",
        glosa=f" Aclaración: {'; '.join(glosas)}." if glosas else "")


def detectar_modo_serio(texto_usuario: str, cfg: dict) -> tuple[str, str] | None:
    """(categoría, disparador) de [modo_serio.categorias] para el mensaje, o None
    si no hay ninguno o si también aparece una excepción ("se murió mi
    personaje"). Las categorías se prueban en el orden de config.toml."""
    if personalidad.palabra_clave(texto_usuario, cfg["excepciones"]):
        return None
    for categoria, disparadores in cfg["categorias"].items():
        disparo = personalidad.palabra_clave(texto_usuario, disparadores)
        if disparo:
            return categoria, disparo
    return None


_RAIZ_VERBO_GESTO = {"asiente": "asent", "asienta": "asent", "niega": "neg", "niegue": "neg",
                     "guina": "guin", "guiname": "guin", "guinale": "guin", "sonrie": "sonr", "sonriete": "sonr"}
_RE_GESTO_PARA_OTRO = re.compile(r"\bsaluda\w*\s+a\s+(?!mi\s+(?:misma|mismo)\b)\w+|\bde\s+mi\s+parte\b")


def _tool_pertinente(call, texto_usuario: str) -> bool:
    """¿El mensaje del usuario de verdad pide esta tool? Se filtran
    abrir_programa (falsos positivos medidos), abrir_web/buscar_en_internet (un
    verbo de pedido) y hacer_gesto (el mensaje tiene que nombrar un gesto: si
    las tools se ofrecieron por "abre", no vale un gesto); el resto pasa. En un
    seguimiento ("en firefox"), `texto_usuario` lleva también el mensaje anterior."""
    if call.name == "hacer_gesto":
        # Nombrar un gesto ("las gafas de sol están carísimas") basta para OFRECER la
        # tool, no para aceptarla: hace falta una orden de config.toml (ponte, saluda,
        # asiente, haz un gesto...) o el verbo con que empieza la etiqueta del gesto
        # ("dibuja" para "Dibujar un corazón"), y no dirigida a otro ("saluda a mi mamá de mi
        # parte"). Medido con el 4B local (2026-11-29): sin esto, 4 de 12 frases que no
        # pedían gesto lo hacían, justo esas dos ×2.
        t = personalidad._normalizar(texto_usuario)
        if _RE_GESTO_PARA_OTRO.search(t):
            return False
        etiqueta = personalidad._normalizar(str((call.arguments or {}).get("gesto", "")))
        from yoru.chat import acciones
        verbo = acciones.raiz_verbo(etiqueta.split()[0]) if etiqueta.split() else None
        es_orden = personalidad.palabra_clave(texto_usuario, config.leer_disparadores_gestos()) is not None \
            or (verbo is not None and re.search(r"\b" + re.escape(verbo), t) is not None)
        if not es_orden:
            return False
        # Y el gesto elegido tiene que ser el pedido: con un modelo sin "Asentir",
        # "asiente" acababa en "Mover el pincel". Vale "haz un gesto" (cualquiera) o
        # una palabra del mensaje que lleve a la etiqueta del gesto (por su raíz, o
        # por _RAIZ_VERBO_GESTO si el verbo cambia: asiente -> asent).
        if re.search(r"\bgesto", t):
            return True
        raices = [_RAIZ_VERBO_GESTO.get(w, w[:5]) for w in re.findall(r"[a-z]{4,}", t)]
        return any(re.search(r"\b" + re.escape(r), etiqueta) for r in raices)
    t = personalidad._normalizar(texto_usuario)
    if call.name in ("abrir_web", "buscar_en_internet"):
        return bool(_RE_PEDIDO_ABRIR.search(t) or _RE_PEDIDO_WEB.search(t))
    if call.name != "abrir_programa":
        return True
    if _RE_PEDIDO_ABRIR.search(t):
        return True
    nombre = personalidad._normalizar(str((call.arguments or {}).get("nombre", "")))
    return any(len(p) >= 3 and p in t for p in re.split(r"[\s._-]+", nombre))


async def procesar_turno(sesion, texto, memoria_larga, memoria_sistema, **opciones):
    """Un turno de chat (ver _procesar_turno, que hace el trabajo).

    Si el turno falla (un 429 de Groq, la red, un error del modelo, una
    confirmación que expira), el mensaje del usuario se QUITA del historial y el
    error sigue su camino: antes se quedaba sin respuesta, y el siguiente turno
    lo arrastraba (visto en el banco de herramientas: con el mismo mensaje
    repetido 5 veces, el modelo contestó «¿Cuántas veces?»). Si el error llega
    con parte de la respuesta ya enseñada, también se quita: el historial solo
    guarda turnos completos."""
    antes = sesion.historial[-1] if sesion.historial else None
    try:
        return await _procesar_turno(sesion, texto, memoria_larga, memoria_sistema, **opciones)
    except BaseException:
        h = sesion.historial
        if h and h[-1] is not antes and h[-1].role == "user" and h[-1].content == texto:
            h.pop()
            print("  [Historial] turno fallido: su mensaje sale del historial", flush=True)
        raise


async def _procesar_turno(sesion, texto, memoria_larga, memoria_sistema, *,
                          on_delta=None, on_tool_call=None, cola_habla=None,
                          incluir_contexto=True, t_ref=None,
                          tools=None, on_confirmar_accion=None, on_emocion=None):
    """Manda `texto` al provider activo de `sesion` y consume stream_chat().
    Compartido entre el REPL de bench_chat.py y el panel de chat de
    rem_chat.py (vía rem_avatar_server.py) — cada consumidor decide qué hacer
    con el texto/audio mediante callbacks, en vez de tener su propia copia de
    "armar el turno, consumir el stream, actualizar el historial":

    - on_delta(fragmento): cada TextDelta tal como llega (texto crudo,
      streaming palabra a palabra) — consola en el REPL, la burbuja del
      panel en la ventana.
    - on_tool_call(call): cada ToolCallChunk reensamblado (en la práctica no
      debería dispararse: stream_chat() se llama sin `tools=`, ver
      llm/__init__.py — se preserva el callback igual, para que un cambio
      futuro que sí pase tools no lo pierda en silencio).
    - cola_habla: si no es None, cada oración completa (dividir_en_
      oraciones()) se encola ahí para hablar (ver habla.py: worker_habla()
      la consume y hace Piper -> enviar_audio()) apenas está lista, sin
      esperar el resto de la respuesta. None (default) no habla nada — la
      sesión sigue funcionando solo como texto.

    Contexto dinámico (ver personalidad.construir_contexto_dinamico y config.toml
    [contexto]): cada línea (fecha/hora, estado de la PC) solo si el mensaje la pide;
    nunca en el historial. `incluir_contexto=False` omite el bloque de fecha/hora/estado de la PC
    (modo eco: no hay LLM al que informarle, y anteponerlo igual solo logra
    que se repita en voz/texto el porcentaje de CPU en vez de lo que se
    escribió).

    `t_ref` (time.perf_counter(), opcional): instante desde el que se mide
    "tiempo hasta el primer audio" además del propio inicio del turno — el
    push-to-talk pasa el momento en que se soltó la tecla.

    `tools` (opcional): lista de llm.ToolSpec a ofrecerle al modelo (ver
    acciones.py). Si el modelo responde con una tool call, se ejecuta (la
    primera, si manda varias), su resultado vuelve al modelo como mensaje
    role="tool" y lo que escriba después es la respuesta: puede encadenar otra
    tool si la primera falló (como mucho _MAX_LLAMADAS_TURNO llamadas). Las
    tool calls y sus resultados no quedan en el historial, solo el texto final;
    si el modelo no escribe nada, se dice acciones.frase_respaldo().
    `on_confirmar_accion` se reenvía tal cual a ejecutar_tool_async() para las
    tools que requieren confirmación; una ConfirmacionExpirada se deja
    propagar sin atrapar, para que el llamador libere el turno.

    `on_emocion(emocion)` (opcional): la emoción de la etiqueta con que abre la
    respuesta ("happy", "sad", "embarrassed"..., ver EMOCIONES), una vez por
    turno y solo si la hay. La etiqueta nunca llega a on_delta ni a la voz.

    Devuelve (texto_completo, done_chunk, turno_habla) — turno_habla es la
    instancia de habla.TurnoHabla (mide tiempo hasta el primer audio) si
    cola_habla no era None, o None si no se pidió voz.
    """
    # El HISTORIAL guarda solo lo que dijo el usuario. El contexto dinámico va
    # únicamente en la copia del último mensaje que se le manda al LLM en ESTE
    # turno: antes se guardaba pegado a cada mensaje, y cada turno viejo
    # arrastraba para siempre su propio bloque de fecha (y antes, de estado de la PC) — datos caducos que
    # el modelo, además, terminaba comentando.
    sesion.historial.append(Message(role="user", content=texto))
    con_tools_posibles, disparo_tools, sigue_pedido = bool(tools), None, False
    # Tools bajo demanda: solo si el mensaje muestra intención clara (ver
    # pide_herramientas()). Ir y venir entre con/sin tools cambia el bloque
    # system de la plantilla y rompe la caché del prefijo — medido, ver CLAUDE.md.
    if tools:
        disparadores = config.leer_disparadores_herramientas()
        if any(t.name == "hacer_gesto" for t in tools):
            from yoru.chat import acciones
            disparadores = disparadores + acciones.palabras_gesto(config.leer_disparadores_gestos())
        disparo = pide_herramientas(texto, disparadores)
        # Seguimiento de un pedido: "Búscame un video en youtube" -> (se niega o
        # pregunta) -> "En el navegador firefox" no trae ningún disparador, pero
        # sigue siendo el mismo pedido (pasó el 2026-12-01 y contestó "No.").
        disparo_tools = disparo
        sigue_pedido = (getattr(sesion, "tools_turno_anterior", False)
                        and len(texto.split()) <= _MAX_PALABRAS_SEGUIMIENTO)
        sigue = not disparo and sigue_pedido
        print(f"  [Tools] {'sí, por ' + repr(disparo) if disparo else 'sí, sigue del turno anterior' if sigue else 'no (sin intención clara)'}",
              flush=True)
        if not (disparo or sigue):
            tools = None
    contexto = ""
    if incluir_contexto:
        cfg = config.leer_config_contexto()
        contexto = personalidad.construir_contexto_dinamico(
            texto, linea_fecha=cfg["linea_fecha"], palabras_fecha=cfg["palabras_fecha"])
        print(f"  [Contexto] {'fecha' if contexto else 'nada'} (fecha={cfg['linea_fecha']})",
              flush=True)

    # Orden final: system → ejemplos de tono → memoria larga → historial, con
    # el contexto dinámico pegado solo al último mensaje. Todo lo que cambia
    # queda detrás de system + ejemplos, que son idénticos byte a byte en cada
    # turno (el prefijo que reusan las cachés de Ollama/Claude). El
    # contexto va en el último mensaje y no antes del historial: si fuera
    # antes, cada turno que lo trae invalidaría también todo el historial.
    # En eco no va nada de esto: no hay modelo del otro lado.
    es_llm = not isinstance(sesion.provider, EchoProvider)
    prefijo = _prefijo_fijo(memoria_larga) if es_llm else []
    # Sin la memoria larga, que va como mensaje aparte (ver arriba). El final
    # del system cambia según haya tools o no (regla HERRAMIENTAS o "solo
    # conversas", ver personalidad.construir_prompt_sistema()).
    system = personalidad.construir_prompt_sistema(con_herramientas=bool(tools))

    # Modo serio (ver instruccion_modo_serio()): solo este turno, pegado al final
    # del último mensaje, como el contexto dinámico.
    instruccion = ""
    if es_llm:
        cfg_serio = config.leer_config_modo_serio()
        serio = detectar_modo_serio(texto, cfg_serio)
        if serio:
            instruccion = instruccion_modo_serio(serio[0], texto, cfg_serio["glosario"])
            print(f"  [Serio] sí: {serio[0]}, por {serio[1]!r}", flush=True)
    extra_turno = "\n".join(x for x in (contexto, instruccion) if x)

    # Si no cabe en num_ctx, fuera los turnos más viejos del historial (nunca
    # system/tools/ejemplos/memoria): si no, Ollama recortaría por su cuenta
    # empezando por los ejemplos de tono (ver tokens_contexto.py). Se estima
    # con las tools de la primera llamada; el reintento sin tools pesa menos.
    presupuesto = getattr(sesion, "presupuesto", None) if es_llm else None
    if presupuesto:
        presupuesto.recortar(sesion.historial, system, prefijo, tools, extra_turno)

    mensajes = sesion.historial
    if extra_turno:
        ultimo = texto
        if contexto:
            ultimo = f"{contexto}\n{ultimo}"
        if instruccion:
            ultimo = f"{ultimo}\n\n{instruccion}"
        mensajes = sesion.historial[:-1] + [Message(role="user", content=ultimo)]
    historial_enviado = list(mensajes)
    mensajes = prefijo + list(mensajes)   # + las tool calls y sus resultados de este turno
    partes = []
    done_chunk = None
    tool_calls_recibidas = []

    def _on_chunk(chunk):
        nonlocal done_chunk
        if isinstance(chunk, TextDelta):
            partes.append(chunk.text)
            if on_delta:
                on_delta(chunk.text)
        elif isinstance(chunk, ToolCallChunk):
            tool_calls_recibidas.append(chunk.call)
            if on_tool_call:
                on_tool_call(chunk.call)
        elif isinstance(chunk, Done):
            done_chunk = chunk

    etiqueta = None

    def _on_etiqueta(palabra):
        nonlocal etiqueta
        etiqueta = palabra.upper()
        emocion = EMOCIONES.get(etiqueta)
        print(f"  [Emoción] [{etiqueta}] -> {emocion or 'sin efecto'}", flush=True)
        if emocion and on_emocion:
            on_emocion(emocion)

    turno_habla = None
    if cola_habla is not None:
        from yoru.voz.habla import TurnoHabla
        turno_habla = TurnoHabla(t_ref)

    tools_usadas = tools  # las de la última llamada real (para calibrar el prefijo)
    system_usado = system

    async def _consumir(tools_turno):
        nonlocal tools_usadas, system_usado
        tools_usadas = tools_turno
        system_usado = personalidad.construir_prompt_sistema(con_herramientas=bool(tools_turno))
        stream = sesion.provider.stream_chat(system_usado, mensajes, tools=tools_turno)
        if not isinstance(sesion.provider, EchoProvider):
            stream = _extraer_emocion(stream, _on_etiqueta)
            stream = _quitar_marcas(stream, lambda q: print(
                f"  [Marcas] quitado de la respuesta (chat, voz e historial): {q!r}", flush=True))
            stream = _un_parrafo(stream)
            max_oraciones = config.leer_max_oraciones()
            if max_oraciones:
                stream = _limitar_oraciones(stream, max_oraciones, lambda n: print(
                    f"  [Longitud] corte tras {n} oraciones: el resto no se genera", flush=True))
        if cola_habla is not None:
            async for oracion in dividir_en_oraciones(_pasar_por(stream, _on_chunk)):
                _anticipar_voz(oracion)
                cola_habla.put_nowait((_para_voz(oracion), turno_habla, oracion))
        else:
            async for chunk in stream:
                _on_chunk(chunk)

    await _consumir(tools)
    # Tool call sin pedido real (falso positivo del modelo chico: "invéntate
    # una canción" -> abrir_programa('vlc')): se descarta y el turno se repite
    # SIN tools, para que conteste en personaje en vez del mensaje fijo de la tool.
    texto_pedido = texto
    if sigue_pedido:   # "en firefox" solo se entiende con el mensaje de antes
        # El último mensaje del usuario que tuvo respuesta: uno que falló (un 429)
        # queda en el historial sin ella y sería este mismo repetido.
        h = sesion.historial[:-1]
        anteriores = [h[i].content for i in range(len(h) - 1)
                      if h[i].role == "user" and h[i + 1].role == "assistant"]
        texto_pedido = f"{anteriores[-1]} {texto}" if anteriores else texto
    if tool_calls_recibidas and not "".join(partes).strip() \
            and not _tool_pertinente(tool_calls_recibidas[0], texto_pedido):
        call = tool_calls_recibidas[0]
        print(f"  [Tool] {call.name}({call.arguments}) descartada: el mensaje no la pide — se repite sin tools",
              flush=True)
        tool_calls_recibidas.clear()
        await _consumir(None)

    tool_en_primera = bool(tool_calls_recibidas)
    if presupuesto and done_chunk and done_chunk.usage:
        # Sin llamadas extra: el prompt_eval_count de esta respuesta (incluye
        # lo cacheado) fija el costo exacto del prefijo para el próximo turno.
        # Se calibra con la PRIMERA llamada: las siguientes llevan además las
        # tool calls del turno, que no quedan en el historial.
        presupuesto.calibrar(done_chunk.usage.get("prompt_eval_count"),
                             None if tool_en_primera else done_chunk.usage.get("eval_count"),
                             "".join(partes), system_usado, prefijo, tools_usadas, historial_enviado)

    # Bucle de herramientas (el patrón de las APIs de tool calling: OpenAI/Groq,
    # Ollama, Anthropic): se ejecuta la tool, su resultado vuelve al modelo como
    # mensaje role="tool" y él contesta con sus palabras ("Ahí tienes tu
    # Firefox…") en vez de una frase fija; si falló ("no hay ningún programa
    # youtube") puede probar otra tool en el mismo turno. Como mucho
    # _MAX_LLAMADAS_TURNO llamadas al modelo, y nunca la misma tool dos veces con
    # los mismos argumentos (el modelo chico a veces repite la de antes).
    from yoru.chat import acciones
    hechas, ultimo_resultado, llamadas, inicio_ronda = [], None, 1, 0
    while tool_calls_recibidas:
        call = tool_calls_recibidas[0]
        clave = (call.name, json.dumps(call.arguments, sort_keys=True, ensure_ascii=False))
        if clave in hechas or llamadas >= _MAX_LLAMADAS_TURNO:
            print(f"  [Tool] {call.name}({call.arguments}) no se ejecuta: "
                  f"{'repetida' if clave in hechas else 'tope de pasos'}", flush=True)
            break
        hechas.append(clave)
        resultado = await acciones.ejecutar_tool_async(
            call.name, call.arguments,
            memoria_sistema=memoria_sistema, on_confirmar_accion=on_confirmar_accion)
        print(f"  [Tool] {call.name}({call.arguments}) -> {resultado!r}", flush=True)
        ultimo_resultado = resultado
        mensajes += [Message(role="assistant", content="".join(partes[inicio_ronda:]), tool_calls=[call]),
                     Message(role="tool", content=resultado, tool_call_id=call.id, tool_name=call.name)]
        tool_calls_recibidas.clear()
        inicio_ronda = len(partes)
        llamadas += 1
        prov = sesion.provider
        antes = getattr(prov, "espera_429_max_s", None)
        try:
            if antes is not None:
                prov.espera_429_max_s = _ESPERA_429_TRAS_TOOL_S
            await _consumir(tools)
        except Exception as e:
            # La acción ya se hizo: que un fallo al contarla no lo convierta en error.
            print(f"  [Tool] el modelo no pudo contestar tras la herramienta "
                  f"({type(e).__name__}: {e}) — se dice la frase de respaldo", flush=True)
            tool_calls_recibidas.clear()
            break
        finally:
            if antes is not None:
                prov.espera_429_max_s = antes

    texto_completo = "".join(partes)
    if hechas and not texto_completo.strip():
        texto_completo = acciones.frase_respaldo(ultimo_resultado or "")
        if on_delta:
            on_delta(texto_completo)
        if cola_habla is not None:
            if turno_habla is None:
                from yoru.voz.habla import TurnoHabla
                turno_habla = TurnoHabla(t_ref)
            _anticipar_voz(texto_completo)
            cola_habla.put_nowait((_para_voz(texto_completo), turno_habla, texto_completo))
    if con_tools_posibles:
        sesion.tools_turno_anterior = bool(disparo_tools) or bool(hechas)

    # El historial conserva la etiqueta: así el modelo ve sus respuestas
    # anteriores en el mismo formato que se le pide.
    guardado = f"[{etiqueta}] {texto_completo}" if etiqueta else texto_completo
    sesion.historial.append(Message(role="assistant", content=guardado))
    return texto_completo, done_chunk, turno_habla
