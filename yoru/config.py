"""config.py — configuración compartida de Rem: carga de .env y config.toml.

Lo usan rem_chat.py, bench_chat.py, llm/ y habla.py: un solo lugar que lee
.env (API keys) y config.toml, en vez de una lectura por script.
"""
import copy
import os

try:
    import tomllib            # Python 3.11+
except ModuleNotFoundError:   # Python 3.10 (el venv de hoy): el mismo lector, como paquete
    import tomli as tomllib

from yoru.rutas import RAIZ

# La raíz del proyecto (yoru/rutas.py). BASE_DIR se queda como alias: lo usan
# muchos módulos y los docs.
BASE_DIR  = RAIZ
ENV_PATH  = os.path.join(BASE_DIR, ".env")
TOML_PATH = os.path.join(BASE_DIR, "config.toml")

# Carpeta de lo que la app ESCRIBE en tiempo de ejecución: preferencias, estado
# del escritorio, memorias, caché de frases, logs, pidfile y los datos de
# WebKit (caché, localStorage). Por defecto, la del proyecto (y los datos de
# WebKit, los de siempre en ~/.cache y ~/.local/share). Con REM_DATOS=<dir>
# todo eso va a <dir>: es el entorno aislado de las pruebas
# (tests/entorno_aislado.sh), que nunca debe tocar los archivos del usuario.
# Lo que solo se lee (config.toml, .env, modelos, catálogo) sigue en BASE_DIR,
# y tmp_audio/ también (lo sirve el HTTP; son temporales).
DATOS_DIR = os.path.abspath(os.environ["REM_DATOS"]) if os.environ.get("REM_DATOS") else BASE_DIR
ENTORNO_AISLADO = DATOS_DIR != BASE_DIR
if ENTORNO_AISLADO and DATOS_DIR.startswith(BASE_DIR + os.sep):
    raise SystemExit(f"REM_DATOS={DATOS_DIR} está dentro del repo: tiene que quedar fuera")
if ENTORNO_AISLADO:
    os.makedirs(DATOS_DIR, exist_ok=True)


def ruta_datos(nombre: str) -> str:
    """Ruta de un archivo de datos de tiempo de ejecución (ver DATOS_DIR)."""
    return os.path.join(DATOS_DIR, nombre)


def cargar_dotenv(ruta: str = ENV_PATH) -> None:
    """Carga variables de `ruta` (.env) al entorno vía os.environ.setdefault
    — no sobreescribe variables que ya vengan exportadas del shell.
    split("=", 1) en vez de split("=") para tolerar valores que traigan "="
    dentro (las API keys pueden llevarlo)."""
    if not os.path.exists(ruta):
        return
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_toml_cache: dict = {}   # ruta -> (firma del archivo, contenido ya leído)


def leer_config_toml(ruta: str = TOML_PATH) -> dict:
    """Devuelve config.toml como dict (tipos normales: str, int, float, bool,
    list, dict, en el orden del archivo), o {} si el archivo no existe.

    Se lee una vez y se guarda en memoria; solo se vuelve a leer si el archivo
    cambió (fecha, tamaño o inodo), así que editarlo con la app abierta sigue
    valiendo igual que antes. Medido 2026-12-05: con tomlkit cada lectura
    costaba ~65 ms y un mensaje del chat leía el archivo 4 veces (~250 ms antes
    de mandarlo a la IA); preferencias.todas(), 11 veces (721 ms). Ahora la
    primera lectura ~2 ms y las siguientes solo la copia (~0,2 ms).

    Devuelve una COPIA: quien la modifique no estropea la de los demás."""
    try:
        st = os.stat(ruta)
    except FileNotFoundError:
        return {}
    firma = (st.st_mtime_ns, st.st_size, st.st_ino)
    guardado = _toml_cache.get(ruta)
    if guardado is None or guardado[0] != firma:
        with open(ruta, "rb") as f:
            guardado = (firma, tomllib.load(f))
        _toml_cache[ruta] = guardado
    return copy.deepcopy(guardado[1])


def leer_modelo_avatar() -> str:
    """Ruta (relativa a la raíz del proyecto) del modelo VRM a cargar en el
    avatar: la preferencia del panel (preferencias.json -> modelo.vrm) o, si no
    hay, config.toml [avatar].modelo (default "models/vrm/neru.vrm"). La sirve
    rem_avatar_server.py (models/vrm/ está entre lo que sirve) y la consume
    web/rem_avatar.html vía el query param ?modelo=... que arma
    rem_avatar_server.url_avatar()."""
    from yoru import preferencias
    return preferencias.obtener("modelo")["vrm"]


MOTORES_AVATAR = ("vrm", "live2d")


def leer_motor_avatar() -> str:
    """Con qué se dibuja el avatar: "vrm" (3D) o "live2d". Preferencia del
    panel (modelo.motor) o config.toml [avatar].motor."""
    from yoru import preferencias
    return preferencias.obtener("modelo")["motor"]


def leer_modelo_live2d() -> str:
    """Ruta (relativa a la raíz) del modelo Live2D (.model3.json o .koro.bin):
    modelo.live2d del panel o config.toml [avatar].modelo_live2d."""
    from yoru import preferencias
    return preferencias.obtener("modelo")["live2d"]


def leer_modelo_tts() -> str:
    """Ruta ABSOLUTA del modelo Piper (.onnx) de la voz de salida, desde
    config.toml [tts].modelo (relativa a la raíz del proyecto; default
    models/piper/model.onnx). Su config (.onnx.json, con el sample rate) va al lado, con el
    mismo nombre + ".json" — es la convención de Piper."""
    ruta = str(leer_config_toml().get("tts", {}).get("modelo", "models/piper/model.onnx")).strip()
    return ruta if os.path.isabs(ruta) else os.path.join(BASE_DIR, ruta)


def _ruta_abs(ruta: str) -> str:
    ruta = str(ruta).strip()
    return ruta if os.path.isabs(ruta) else os.path.join(BASE_DIR, ruta)


def _seccion_tts() -> dict:
    """[tts] de config.toml (se consulta en cada frase: qué voz habla). Ya no
    necesita caché propia: leer_config_toml() guarda el archivo en memoria."""
    return leer_config_toml().get("tts", {})


def leer_hubert_rvc() -> str:
    """Ruta absoluta del extractor HuBERT en ONNX que comparten las voces RVC
    (config.toml [tts].hubert)."""
    return _ruta_abs(_seccion_tts().get("hubert", "models/rvc/hubert_base_v2_layer12.onnx"))


IDIOMAS_QWEN = ("es", "ja")


def leer_config_qwen() -> dict:
    """[tts.qwen] de config.toml con defaults: el servidor de voz de Qwen3-TTS
    (herramientas/qwen_voz_servidor.py), que corre con el Python de su propio
    entorno. Ver yoru/voz/qwen_cliente.py."""
    cfg = dict(_seccion_tts().get("qwen", {}))
    def _num(clave, default, tipo=int):
        try:
            return tipo(cfg.get(clave, default))
        except (TypeError, ValueError):
            return default
    host = str(cfg.get("host", "127.0.0.1")).strip()
    return {
        "python": os.path.expanduser(str(cfg.get("python", "")).strip()),
        "modelo": str(cfg.get("modelo", "Qwen/Qwen3-TTS-12Hz-0.6B-Base")),
        "hf_home": os.path.expanduser(str(cfg.get("hf_home", "")).strip()),
        "host": host if host in ("127.0.0.1", "localhost") else "127.0.0.1",
        "puerto": _num("puerto", 18767),
        "dispositivo": str(cfg.get("dispositivo", "auto")).strip().lower(),
        "semilla": _num("semilla", 1),
        "timeout": max(5.0, _num("timeout", 40, float)),
        "servidor": os.path.join(BASE_DIR, "herramientas", "qwen_voz_servidor.py"),
    }


def leer_voces() -> dict:
    """{id: {nombre, motor, rvc, semitonos, refs, disponible}} de config.toml
    [tts.voces]. `motor`: "piper" (Piper, y si trae `rvc` pasado por el
    convertidor) o "qwen" (Qwen3-TTS por clonación, servidor aparte).
    `rvc` es la ruta absoluta del generador ONNX o None (Piper tal cual).
    `refs` (solo Qwen): {idioma: (ruta absoluta del audio, su texto exacto)}.
    `idioma` (solo Qwen): "ja" si la voz habla siempre en japonés (se traduce
    lo que dice, ver yoru/voz/traduccion.py); None si habla lo que se escribe.
    `disponible`: están sus archivos (una voz RVC necesita también el HuBERT;
    una Qwen, al menos una referencia y el Python de su entorno).
    Siempre hay una "yoru" (Piper sola), aunque config.toml no la declare."""
    tts = _seccion_tts()
    voces = {"yoru": {"nombre": "Yoru", "motor": "piper", "rvc": None, "semitonos": 0.0,
                      "refs": {}, "idioma": None, "disponible": True}}
    hubert_ok = os.path.isfile(leer_hubert_rvc())
    qwen_ok = None
    for vid, d in dict(tts.get("voces", {})).items():
        vid = str(vid)
        if str(d.get("motor", "piper")).strip().lower() == "qwen":
            if qwen_ok is None:
                q = leer_config_qwen()
                qwen_ok = bool(q["python"]) and os.path.isfile(q["python"]) and os.path.isfile(q["servidor"])
            refs = {}
            for cod in IDIOMAS_QWEN:
                ruta, texto = d.get(f"ref_{cod}"), str(d.get(f"texto_ref_{cod}", "")).strip()
                if ruta and texto:
                    ruta = _ruta_abs(os.path.expanduser(str(ruta)))
                    if os.path.isfile(ruta):
                        refs[cod] = (ruta, texto)
            idioma = str(d.get("idioma", "")).strip().lower()
            voces[vid] = {"nombre": str(d.get("nombre", vid)), "motor": "qwen", "rvc": None,
                          "semitonos": 0.0, "refs": refs, "idioma": "ja" if idioma == "ja" else None,
                          "disponible": qwen_ok and bool(refs)}
            continue
        rvc = _ruta_abs(d["rvc"]) if d.get("rvc") else None
        try:
            semitonos = float(d.get("semitonos", 0))
        except (TypeError, ValueError):
            semitonos = 0.0
        voces[vid] = {"nombre": str(d.get("nombre", vid)), "motor": "piper", "rvc": rvc,
                      "semitonos": semitonos, "refs": {}, "idioma": None,
                      "disponible": rvc is None or (hubert_ok and os.path.isfile(rvc))}
    return voces


def voz_por_defecto() -> str:
    """config.toml [tts].voz si existe y está disponible; si no, "yoru"."""
    vid = str(_seccion_tts().get("voz", "yoru")).strip()
    return vid if leer_voces().get(vid, {}).get("disponible") else "yoru"


MODOS_APP = ("ventana", "escritorio")


def modo_de_toml() -> str:
    """[app].modo de config.toml, tal cual (puede ser el alias "overlay")."""
    return str(leer_config_toml().get("app", {}).get("modo", "escritorio")).strip().lower()


def resolver_modo(valor: str) -> tuple[str, bool]:
    """(modo, fijado) de un valor de --modo/[app].modo. "overlay" es un alias
    del escritorio fijado en la esquina (el modo overlay se fusionó con el de
    escritorio, 2026-11-10). Un valor desconocido cae a escritorio."""
    valor = (valor or "").strip().lower()
    if valor == "overlay":
        return "escritorio", True
    return (valor if valor in MODOS_APP else "escritorio"), False


def leer_modo_app() -> tuple[str, bool]:
    """Modo con el que arranca rem_chat.py sin --modo: el último usado
    (preferencias.json -> app.modo, lo guarda rem_chat.py al arrancar), o
    config.toml [app].modo, o escritorio. Devuelve (modo, fijado-por-alias)."""
    from yoru import preferencias
    return resolver_modo(preferencias.obtener("app")["modo"])


def leer_config_overlay() -> dict:
    """[overlay] de config.toml con defaults: la superficie del escritorio
    FIJADO en la esquina (el antiguo modo overlay): tamaño y márgenes. La capa y
    las barras son las del escritorio (pestaña Escritorio del panel)."""
    cfg = leer_config_toml().get("overlay", {})
    def _int(clave, default):
        try:
            return int(cfg.get(clave, default))
        except (TypeError, ValueError):
            return default
    return {
        "ancho": max(100, _int("ancho", 420)),
        "alto": max(100, _int("alto", 600)),
        "margen_izquierdo": _int("margen_izquierdo", 0),
        "margen_inferior": _int("margen_inferior", 0),
        "aire_lateral": max(0, _int("aire_lateral", 90)),
    }


def leer_config_escritorio() -> dict:
    """[escritorio] de config.toml con defaults: tamaño y capa de la superficie
    del avatar de escritorio (rem_chat.py --modo escritorio), margen inicial y
    tamaño de la ventana de chat aparte."""
    cfg = leer_config_toml().get("escritorio", {})
    def _int(clave, default, minimo=None):
        try:
            v = int(cfg.get(clave, default))
        except (TypeError, ValueError):
            v = default
        return v if minimo is None else max(minimo, v)
    capa = str(cfg.get("capa", "top")).strip().lower()
    return {
        "ancho": _int("ancho", 380, 160),
        "alto": _int("alto", 620, 200),
        "margen_izquierdo": _int("margen_izquierdo", 40),
        "margen_inferior": _int("margen_inferior", 0),
        "capa": capa if capa in ("top", "overlay", "bottom") else "top",
        "zona_exclusiva": _int("zona_exclusiva", 0),
        "chat_ancho": _int("chat_ancho", 440, 300),
        "chat_alto": _int("chat_alto", 640, 300),
    }


_PALABRAS_FECHA_DEFAULT = [
    "qué hora", "hora es", "tienes hora", "dime la hora",
    "qué fecha", "fecha de hoy", "dime la fecha",
    "qué día es", "qué día estamos", "a qué día estamos", "a cuántos estamos",
    "día de la semana", "qué año es", "en qué año estamos", "qué mes es", "en qué mes estamos",
]


def leer_config_contexto() -> dict:
    """[contexto] de config.toml: cuándo se le inyecta al LLM la línea de
    fecha/hora del contexto dinámico (ver personalidad.construir_contexto_dinamico()).
    El estado de la PC ya no va en el contexto (ni existe la herramienta
    estado_pc desde 2026-11-05).

    linea_fecha: "condicional" (default; solo si el mensaje del usuario
                 contiene alguna palabra de palabras_fecha), "siempre" o "nunca".
    Coincidencia por palabra completa, sin distinguir mayúsculas ni tildes."""
    cfg = leer_config_toml().get("contexto", {})
    def _modo(clave):
        m = str(cfg.get(clave, "condicional")).strip().lower()
        return m if m in ("condicional", "siempre", "nunca") else "condicional"
    return {
        "linea_fecha": _modo("linea_fecha"),
        "palabras_fecha": [str(x) for x in cfg.get("palabras_fecha", _PALABRAS_FECHA_DEFAULT)],
    }


# Ver [herramientas] en config.toml. "*" al final = cualquier terminación.
DISPARADORES_HERRAMIENTAS_DEFAULT = [
    "abre*", "abrir*", "abrime",
    "lanza", "lanzar*", "lanzame", "inicia", "iniciar*", "iniciame", "ejecuta*", "arranca*",
    "busca*", "googlea*", "google",
    "apaga*", "shutdown",
    "archivo*", "carpeta*", "encuentra*", "encontrar", "localiza*",
]


def leer_disparadores_herramientas() -> list[str]:
    """[herramientas].disparadores de config.toml: palabras que, si aparecen en
    el mensaje del usuario, hacen que el turno le ofrezca las tools al modelo
    (ver chat_sesion.pide_herramientas()). Sin ninguna, el turno va sin tools."""
    cfg = leer_config_toml().get("herramientas", {})
    return [str(x) for x in cfg.get("disparadores", DISPARADORES_HERRAMIENTAS_DEFAULT)]


def leer_disparadores_gestos() -> list[str]:
    """[herramientas].disparadores_gestos de config.toml: palabras que ofrecen la
    tool hacer_gesto (y con ella las demás). Ver acciones.palabras_gesto()."""
    cfg = leer_config_toml().get("herramientas", {})
    return [str(x) for x in cfg.get("disparadores_gestos", [])]


def leer_config_modo_serio() -> dict:
    """[modo_serio] de config.toml (ver chat_sesion.detectar_modo_serio()):
    `categorias` {nombre: [disparadores]} en el orden del archivo (la primera
    que coincide gana), `excepciones` y `glosario` {"la u": "la universidad"}.
    Sin la sección, el modo serio no se dispara nunca."""
    cfg = leer_config_toml().get("modo_serio", {})
    return {
        "categorias": {str(k): [str(x) for x in v]
                       for k, v in dict(cfg.get("categorias", {})).items()},
        "excepciones": [str(x) for x in cfg.get("excepciones", [])],
        "glosario": {str(k): str(v) for k, v in dict(cfg.get("glosario", {})).items()},
    }


def leer_max_oraciones() -> int:
    """[respuesta].max_oraciones: tope de oraciones por respuesta (0 = sin tope)."""
    try:
        return max(0, int(leer_config_toml().get("respuesta", {}).get("max_oraciones", 0)))
    except (TypeError, ValueError):
        return 0
