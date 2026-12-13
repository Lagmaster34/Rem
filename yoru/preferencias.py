"""preferencias.py — preferencias editables en vivo desde el panel de control.

Capa encima de config.toml: preferencias.json (ignorado por git) guarda SOLO
lo que se cambió en el panel; lo que no está ahí sale de config.toml, y lo que
tampoco está ahí, del default del código. Prioridad:

    preferencias.json  >  config.toml  >  default del código

Se lee por sección (`obtener("modelo")`) y se escribe por parche
(`aplicar("modelo", {"vrm": "models/vrm/neru.vrm"})`), validado contra ESQUEMA: un parche con
una clave desconocida o un valor inválido se rechaza ENTERO, sin tocar nada
(mismo criterio de atomicidad que SesionChat.cambiar_modo()). Un valor `None`
en el parche borra la preferencia y la sección vuelve al valor de config.toml.
Un valor igual al de config.toml tampoco se guarda: el JSON queda con lo que de
verdad difiere.

Lo leen varios hilos (worker de voz, precargas, loop del WS) y puede leerlo
otro proceso (bench_chat.py standalone): la cache del JSON se invalida por
mtime, y la escritura es atómica (tmp + os.replace) bajo un lock.

Quién aplica cada cambio: los consumidores que leen la preferencia en cada uso
(p. ej. rem_avatar_server.url_avatar() vía config.leer_modelo_avatar()) no
necesitan nada más. Los que hay que avisar (recargar el avatar...) se
registran con al_cambiar(seccion, callback).
"""
import copy
import json
import os
import threading
from dataclasses import dataclass
from typing import Any, Callable

from yoru import config

ARCHIVO = config.ruta_datos("preferencias.json")


class PreferenciaInvalida(ValueError):
    """Parche rechazado: sección/clave desconocida o valor fuera de rango. El
    mensaje está pensado para mostrarse tal cual en el panel."""


# ── Validadores ─────────────────────────────────────────────────────────
def _validar_vrm(v):
    """Ruta relativa a la raíz del proyecto, a un .vrm que exista y no se salga
    de ella (el HTTP sirve BASE_DIR entero, pero esta ruta además se escribe en
    disco y se le pasa al avatar: nada de '..' ni rutas absolutas)."""
    return _validar_ruta_modelo(v, ".vrm")


# Modelos del motor Live2D: los de Cubism (.model3.json) y los «koro» (.koro.bin, una
# marioneta del mismo tipo en un solo archivo, que anima web/avatar/koro.js).
EXT_LIVE2D = (".model3.json", ".koro.bin")


def _validar_live2d(v):
    """Como _validar_vrm, para un modelo del motor Live2D (models/live2d/)."""
    return _validar_ruta_modelo(v, EXT_LIVE2D)


def _validar_ruta_modelo(v, extension):
    if not isinstance(v, str) or not v.lower().endswith(extension) or os.path.isabs(v):
        que = " o ".join(extension) if isinstance(extension, tuple) else extension
        raise PreferenciaInvalida(f"modelo inválido: {v!r} (ruta relativa a un {que})")
    real = os.path.realpath(os.path.join(config.BASE_DIR, v))
    if os.path.commonpath([real, config.BASE_DIR]) != config.BASE_DIR:
        raise PreferenciaInvalida(f"modelo fuera del proyecto: {v!r}")
    if not os.path.isfile(real):
        raise PreferenciaInvalida(f"no existe el modelo: {v!r}")
    return v


# ── Animaciones: se validan contra Animaciones/catalogo.json ──────────────
CATALOGO_ANIM = os.path.join(config.BASE_DIR, "Animaciones", "catalogo.json")
_cat_cache: dict = {}
_cat_mtime: float | None = None


def _catalogo_anim() -> dict:
    """catalogo.json (cacheado por mtime). Sin catálogo, {}: nada valida y las
    bases salen de los defaults de abajo."""
    global _cat_cache, _cat_mtime
    try:
        mtime = os.path.getmtime(CATALOGO_ANIM)
        if mtime != _cat_mtime:
            with open(CATALOGO_ANIM, encoding="utf-8") as f:
                _cat_cache, _cat_mtime = json.load(f), mtime
    except (OSError, json.JSONDecodeError):
        _cat_cache, _cat_mtime = {}, None
    return _cat_cache


def _ajuste_anim(clave, default):
    return copy.deepcopy(_catalogo_anim().get("ajustes", {}).get(clave, default))


def _dict_de(v, nombre, claves_validas, validar_valor):
    if not isinstance(v, dict):
        raise PreferenciaInvalida(f"{nombre}: tiene que ser un objeto")
    for k, x in v.items():
        if k not in claves_validas:
            raise PreferenciaInvalida(f"{nombre}: {k!r} no está en el catálogo")
        validar_valor(k, x)
    return v


def _bool(nombre):
    def validar(k, x):
        if not isinstance(x, bool):
            raise PreferenciaInvalida(f"{nombre}.{k}: tiene que ser true/false")
    return validar


def _numero(v, nombre, minimo, maximo):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (minimo <= v <= maximo):
        raise PreferenciaInvalida(f"{nombre}: número entre {minimo} y {maximo}, no {v!r}")
    return v


def _validar_categorias(v):
    return _dict_de(v, "categorias", _catalogo_anim().get("categorias", {}), _bool("categorias"))


def _validar_clips(v):
    return _dict_de(v, "clips", _catalogo_anim().get("clips", {}), _bool("clips"))


def _validar_pesos(v):
    return _dict_de(v, "pesos", _catalogo_anim().get("categorias", {}),
                    lambda k, x: _numero(x, f"Peso de {k}", 0, 20))


def _validar_por_estado(v):
    """estado -> lista de ids del catálogo ([] = ese estado sin clip, solo la
    cara). Solo los estados que el catálogo ya mapea: su modo/enfriamiento
    siguen saliendo de ahí."""
    clips = _catalogo_anim().get("clips", {})

    def validar(est, ids):
        if not isinstance(ids, list) or len(ids) > 10 or any(i not in clips for i in ids):
            raise PreferenciaInvalida(f"porEstado.{est}: lista (máx. 10) de clips del catálogo")
    return _dict_de(v, "porEstado", _catalogo_anim().get("porEstado", {}), validar)


def _validar_intervalo(v):
    if not isinstance(v, dict) or set(v) != {"minS", "maxS"}:
        raise PreferenciaInvalida("reposo entre gestos: hace falta {minS, maxS}")
    _numero(v["minS"], "Reposo entre gestos (mínimo, s)", 1, 600)
    _numero(v["maxS"], "Reposo entre gestos (máximo, s)", 1, 600)
    if v["minS"] > v["maxS"]:
        raise PreferenciaInvalida("Reposo entre gestos: el mínimo no puede ser mayor que el máximo")
    return v


@dataclass(frozen=True)
class Campo:
    validar: Callable[[Any], Any]
    base: Callable[[], Any]   # valor de config.toml (o default del código)


def _toml(seccion, clave, default):
    valor = config.leer_config_toml().get(seccion, {}).get(clave, default)
    return str(valor).strip() or default


def _bool_campo(nombre):
    def validar(v):
        if not isinstance(v, bool):
            raise PreferenciaInvalida(f"{nombre}: tiene que ser true/false")
        return v
    return validar


def _opcion(nombre, opciones):
    def validar(v):
        if v not in opciones:
            raise PreferenciaInvalida(f"{nombre}: {v!r} no es una opción ({', '.join(opciones)})")
        return v
    return validar


def _validar_voz(v):
    voces = config.leer_voces()
    if not isinstance(v, str) or v not in voces:
        raise PreferenciaInvalida(f"Voz: {v!r} no existe ({', '.join(voces)})")
    if not voces[v]["disponible"]:
        raise PreferenciaInvalida(f"Voz: faltan los archivos de {voces[v]['nombre']}")
    return v


def _rango(nombre, minimo, maximo):
    return lambda v: _numero(v, nombre, minimo, maximo)


def _entero(nombre, minimo, maximo):
    def validar(v):
        if not isinstance(v, int) or isinstance(v, bool) or not (minimo <= v <= maximo):
            raise PreferenciaInvalida(f"{nombre}: número entero entre {minimo} y {maximo}, no {v!r}")
        return v
    return validar


def _mapa_modelos(nombre, minimo, maximo):
    """Validador de {ruta de un modelo (.vrm, .model3.json o .koro.bin, relativa): número entre
    minimo y maximo}, hasta 60 modelos: un valor por modelo (la distancia y el lugar
    de cada uno en el modo ventana)."""
    def validar(v):
        if not isinstance(v, dict) or len(v) > 60:
            raise PreferenciaInvalida(f"{nombre}: tiene que ser {{modelo: número}}, como mucho 60")
        res = {}
        for ruta, x in v.items():
            if not isinstance(ruta, str) or os.path.isabs(ruta) or ".." in ruta.split("/") \
                    or not ruta.lower().endswith((".vrm",) + EXT_LIVE2D) or len(ruta) > 300:
                raise PreferenciaInvalida(f"{nombre}: modelo inválido {ruta!r}")
            res[ruta] = _numero(x, nombre, minimo, maximo)
        return res
    return validar


TEMAS = ("synthwave", "cristal", "yoru")
# Escena pintada del modo ventana (web/avatar/escena_ventana.js): qué fondo
# (auto = por la hora) y la calidad del post-procesado.
ESCENAS = ("auto", "noche", "atardecer")
CALIDADES = ("alta", "baja")
# Proveedores del LLM y del STT (pestaña Chat). Mismos valores que
# yoru.llm.MODOS_LLM / yoru.stt.MODOS_STT (no se importan para no crear ciclos).
MODOS_LLM = ("groq_respaldo", "ollama", "groq")
MODOS_STT = ("groq_respaldo", "local", "groq")
CAPAS = ("top", "overlay", "bottom")


def _toml_opcion(seccion, clave, opciones, default):
    v = _toml(seccion, clave, default).lower()
    return v if v in opciones else default


def _toml_zona_exclusiva():
    try:
        return int(config.leer_config_toml().get("escritorio", {}).get("zona_exclusiva", 0)) == 0
    except (TypeError, ValueError):
        return True


# Cada pestaña del panel añade aquí su sección cuando se implemente. Las bases
# leen config.toml directo, no los config.leer_*() — esos ya devuelven el valor
# EFECTIVO (con estas preferencias encima) y sería circular.
def _toml_modo_app():
    # El alias "overlay" de config.toml se guarda como escritorio (el fijado
    # va aparte, en escritorio_estado.json).
    return config.resolver_modo(config.modo_de_toml())[0]


ESQUEMA: dict[str, dict[str, Campo]] = {
    # El último modo usado: lo guarda rem_chat.py al arrancar, y el lanzador
    # «Yoru» (rem_chat.py sin --modo) abre ese. Base: config.toml [app].modo.
    "app": {
        "modo": Campo(_opcion("Modo", config.MODOS_APP), _toml_modo_app),
    },
    # El avatar: con qué motor se dibuja (vrm = 3D, live2d) y el modelo de cada uno.
    # Base: config.toml [avatar] (motor, modelo, modelo_live2d).
    "modelo": {
        "vrm": Campo(_validar_vrm, lambda: _toml("avatar", "modelo", "models/vrm/neru.vrm")),
        "motor": Campo(_opcion("Motor del avatar", config.MOTORES_AVATAR),
                       lambda: _toml_opcion("avatar", "motor", config.MOTORES_AVATAR, "vrm")),
        "live2d": Campo(_validar_live2d, lambda: _toml("avatar", "modelo_live2d",
                                                       "models/live2d/mao_pro/mao_pro.model3.json")),
    },
    # Las cuatro primeras son EXCEPCIONES al catálogo ({} = todo como dice
    # catalogo.json); las dos últimas tienen su default en catalogo.json ->
    # ajustes. Ver "Catálogo de animaciones" en CLAUDE.md.
    "animaciones": {
        "categorias": Campo(_validar_categorias, dict),
        "clips": Campo(_validar_clips, dict),
        "pesos": Campo(_validar_pesos, dict),
        "porEstado": Campo(_validar_por_estado, dict),
        "enfriamientoMin": Campo(lambda v: _numero(v, "Enfriamiento de emociones (min)", 0, 120),
                                 lambda: _ajuste_anim("enfriamientoMin", 5)),
        "intervaloReposo": Campo(_validar_intervalo,
                                 lambda: _ajuste_anim("intervaloReposo", {"minS": 4, "maxS": 9})),
    },
    # Pestaña Apariencia: el tema de la ventana de chat, el menú, los botones
    # flotantes, la burbuja y el propio panel (web/avatar/temas.css).
    "apariencia": {
        "tema": Campo(_opcion("Tema", TEMAS), lambda: _toml_opcion("apariencia", "tema", TEMAS, "synthwave")),
        "escena": Campo(_opcion("Fondo de la ventana", ESCENAS),
                        lambda: _toml_opcion("apariencia", "escena", ESCENAS, "auto")),
        "calidad": Campo(_opcion("Calidad de la escena", CALIDADES),
                         lambda: _toml_opcion("apariencia", "calidad", CALIDADES, "alta")),
    },
    # Pestaña Avatar (además del modelo): comportamiento del avatar de escritorio.
    "avatar": {
        "mirarCursor": Campo(_bool_campo("Mirar al cursor"), lambda: True),
        "mirarPeso": Campo(_rango("Cuánto mira al cursor", 0, 1), lambda: 0.6),
        "inclinacion": Campo(_rango("Inclinación al arrastrar", 0, 2), lambda: 1.0),
        "reacciones": Campo(_bool_campo("Reacciones a los clics"), lambda: True),
        "clicsEnojo": Campo(_rango("Clics para enfadarse", 3, 15), lambda: 5),
        "frasesVoz": Campo(_bool_campo("Frases con voz"), lambda: True),
        # Distancia de cada modelo en el modo ventana (1 = la normal; más = más cerca,
        # con perspectiva: ver piesEscena() en web/avatar/ws.js) y su lugar de izquierda
        # a derecha (dónde pisa, en fracción del ancho de la imagen del cuarto).
        "tamanos": Campo(_mapa_modelos("Distancia del modelo", 0.5, 3.0), lambda: {}),
        "lugares": Campo(_mapa_modelos("Lugar del modelo", 0.05, 0.95), lambda: {}),
    },
    # Pestaña Escritorio: la superficie del avatar (se aplica en vivo, ver
    # escritorio.py). Base: config.toml [escritorio].
    "escritorio": {
        "capa": Campo(_opcion("Capa", CAPAS), lambda: _toml_opcion("escritorio", "capa", CAPAS, "top")),
        "respetarBarras": Campo(_bool_campo("Respetar las barras"), _toml_zona_exclusiva),
        "tamano": Campo(_rango("Tamaño (%)", 60, 160), lambda: 100),
    },
    # VTubing (el avatar copia tu cara por la webcam, yoru/servidor/vtubing.py). El
    # encendido NO se guarda: al arrancar, la cámara siempre está apagada.
    "vtubing": {
        "espejo": Campo(_bool_campo("Como un espejo"), lambda: True),
        "camara": Campo(_entero("Cámara", 0, 9), lambda: 0),
    },
    # Pestaña Voz. `activa` es el interruptor de voz de siempre (chat, menú):
    # ahora se guarda, así que sobrevive a un reinicio.
    "voz": {
        "activa": Campo(_bool_campo("Voz activa"), lambda: True),
        "volumen": Campo(_rango("Volumen", 0, 1), lambda: 1.0),
        # Qué voz habla: "yoru" (Piper) o una con convertidor RVC
        # (config.toml [tts.voces]). Se aplica en la siguiente frase.
        "modelo": Campo(_validar_voz, config.voz_por_defecto),
        # Las voces que hablan en japonés (config.toml idioma = "ja"): encendido,
        # dicen en japonés lo que el chat muestra en español; apagado, hablan
        # español con su mismo timbre.
        "japones": Campo(_bool_campo("Hablar en japonés"), lambda: True),
    },
    # Pestaña Micrófono (etapa 5): el resto de la voz de entrada (umbrales,
    # tiempos, frases inventadas) está en config.toml [stt.voz].
    "microfono": {
        "conversacion": Campo(_bool_campo("Modo conversación"), lambda: True),
    },
    # Pestaña Chat: quién responde y quién transcribe. Se aplica en vivo (el
    # servidor rehace el provider de la sesión y el del STT, ver
    # rem_avatar_server._al_cambiar_proveedores). Base: config.toml [llm].provider
    # y [stt].provider (si traen un valor fuera de estas opciones, p. ej.
    # "claude", la base es el valor por defecto y config.toml manda solo por env).
    "proveedores": {
        "llm": Campo(_opcion("Modelo del chat", MODOS_LLM),
                     lambda: _toml_opcion("llm", "provider", MODOS_LLM, "groq_respaldo")),
        "stt": Campo(_opcion("Transcripción", MODOS_STT),
                     lambda: _toml_opcion("stt", "provider", MODOS_STT, "groq_respaldo")),
    },
}


# ── Estado: el contenido de preferencias.json, cacheado por mtime ───────
_lock = threading.Lock()
_cache: dict = {}
_cache_mtime: float | None = None
_oyentes: dict[str, list[Callable[[dict], None]]] = {}


def _cargar() -> dict:
    """Contenido de preferencias.json (solo las claves del ESQUEMA). Llamar con
    _lock tomado. Un JSON corrupto o con valores que ya no validan (p. ej. un
    .vrm que se borró) no tumba la app: se ignora lo inválido y se avisa."""
    global _cache, _cache_mtime
    try:
        mtime = os.path.getmtime(ARCHIVO)
    except OSError:
        _cache, _cache_mtime = {}, None
        return _cache
    if mtime == _cache_mtime:
        return _cache
    try:
        with open(ARCHIVO, encoding="utf-8") as f:
            crudo = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"[Prefs] {ARCHIVO} ilegible ({e}) — se usa config.toml")
        crudo = {}
    limpio = {}
    for seccion, valores in (crudo.items() if isinstance(crudo, dict) else ()):
        campos = ESQUEMA.get(seccion)
        if not campos or not isinstance(valores, dict):
            continue
        for clave, valor in valores.items():
            if clave not in campos:
                continue
            try:
                limpio.setdefault(seccion, {})[clave] = campos[clave].validar(valor)
            except PreferenciaInvalida as e:
                print(f"[Prefs] se ignora {seccion}.{clave}: {e}")
    _cache, _cache_mtime = limpio, mtime
    return _cache


def _guardar(datos: dict) -> None:
    """Escritura atómica: un lector (este proceso u otro) ve el JSON viejo o el
    nuevo, nunca uno a medio escribir. Llamar con _lock tomado."""
    global _cache, _cache_mtime
    tmp = ARCHIVO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, ARCHIVO)
    _cache, _cache_mtime = datos, os.path.getmtime(ARCHIVO)


# ── API ─────────────────────────────────────────────────────────────────
def obtener(seccion: str) -> dict:
    """Valores efectivos de la sección (preferencia > config.toml > default)."""
    campos = ESQUEMA.get(seccion)
    if campos is None:
        raise PreferenciaInvalida(f"sección desconocida: {seccion!r}")
    with _lock:
        propias = dict(_cargar().get(seccion, {}))
    return {clave: propias.get(clave, campo.base()) for clave, campo in campos.items()}


def todas() -> dict:
    return {seccion: obtener(seccion) for seccion in ESQUEMA}


def propias() -> dict:
    """Las claves que vienen de preferencias.json (cambiadas desde el panel),
    por sección: {"modelo": ["vrm"], ...}. El panel las marca y ofrece volver a
    config.toml; el resto sale de config.toml o del default."""
    with _lock:
        datos = _cargar()
        return {seccion: sorted(datos.get(seccion, {})) for seccion in ESQUEMA}


def aplicar(seccion: str, cambios: dict) -> dict:
    """Valida el parche entero, lo guarda y avisa a los oyentes de la sección.
    Devuelve los valores efectivos resultantes. Lanza PreferenciaInvalida sin
    haber tocado nada si alguna clave o valor no vale."""
    campos = ESQUEMA.get(seccion)
    if campos is None:
        raise PreferenciaInvalida(f"sección desconocida: {seccion!r}")
    if not isinstance(cambios, dict) or not cambios:
        raise PreferenciaInvalida("'cambios' tiene que ser un objeto no vacío")
    validados = {}
    for clave, valor in cambios.items():
        if clave not in campos:
            raise PreferenciaInvalida(f"{seccion}: clave desconocida {clave!r}")
        validados[clave] = None if valor is None else campos[clave].validar(valor)

    with _lock:
        datos = copy.deepcopy(_cargar())
        propias = datos.setdefault(seccion, {})
        for clave, valor in validados.items():
            if valor is None or valor == campos[clave].base():
                propias.pop(clave, None)
            else:
                propias[clave] = valor
        if not propias:
            datos.pop(seccion)
        _guardar(datos)

    efectivos = obtener(seccion)
    print(f"[Prefs] {seccion} <- {validados} => {efectivos}")
    for callback in list(_oyentes.get(seccion, ())):
        try:
            callback(efectivos)
        except Exception as e:  # un oyente roto no deshace lo ya guardado
            print(f"[Prefs] oyente de {seccion!r} falló: {type(e).__name__}: {e}")
    return efectivos


def al_cambiar(seccion: str, callback: Callable[[dict], None]) -> None:
    """Registra `callback(valores_efectivos)`, llamado tras cada aplicar() de la
    sección, en el hilo de quien aplicó (el loop del WS): que sea rápido, o que
    despache su trabajo a otro hilo."""
    if seccion not in ESQUEMA:
        raise PreferenciaInvalida(f"sección desconocida: {seccion!r}")
    _oyentes.setdefault(seccion, []).append(callback)
