"""acciones.py — las herramientas (tool calling nativo) que Rem puede
ejecutar desde rem_chat, con la validación de rutas que usan.

Alcance deliberadamente chico (ver CLAUDE.md, "Acciones del sistema en
rem_chat" y "Seguridad de acciones del sistema"): solo herramientas de bajo
riesgo, de solo lectura, o con confirmación obligatoria. No hay
`ejecutar_comando` ni acciones que muevan/borren archivos.

Las protecciones vienen de la auditoría de seguridad del asistente anterior:
`_ruta_segura`/`_filtrar_rutas_seguras` (validación de rutas) y el soporte de
`memoria_sistema` para `buscar_archivos` (registrar/consultar la caché de
archivos ya encontrados). El resto de aquel catálogo (ejecutar_comando,
mover/copiar/eliminar, descargar...) está en git, en el commit del
2026-09-22 «feat: portar 4 herramientas del ejecutor de acciones a rem_chat
(tool calling nativo)»: si se porta algo, portar también su validación.

`memoria_sistema` se recibe como parámetro en cada función que lo necesita
(igual que ya hace personalidad.py), nunca como global del módulo: la
sesión de chat de rem_avatar_server.py ya mantiene su propia copia viva
(obtener_sesion_chat()) — si acciones.py tuviera su propia copia aparte,
las dos podrían pisarse al escribir memoria_sistema.json por separado.
"""
import configparser
import fnmatch
import os
import re
import shlex
import subprocess
import urllib.parse

from yoru.llm import ToolSpec

# ── Rutas seguras (ver CLAUDE.md "Seguridad de acciones del sistema") ──────
_ZONA_SEGURA = os.path.realpath(os.path.expanduser("~"))
_DIRS_PROHIBIDOS = ("/etc", "/boot", "/sys", "/proc", "/root", "/bin", "/sbin",
                    "/usr/bin", "/usr/sbin", "/lib", "/lib64")
from yoru.rutas import RAIZ as _PROYECTO_DIR
_RUTAS_PROHIBIDAS_HOME = tuple(
    os.path.realpath(os.path.expanduser(p)) for p in (
        "~/.ssh", "~/.gnupg", "~/.config", "~/.local/share/keyrings", "~/.mozilla",
    )
) + (
    os.path.realpath(os.path.join(_PROYECTO_DIR, ".env")),
    os.path.realpath(os.path.join(_PROYECTO_DIR, ".git")),
)


def _ruta_segura(ruta, permitir_raiz=False):
    """Ver CLAUDE.md ("Seguridad de acciones del sistema") para el
    razonamiento de cada chequeo. Solo la usa buscar_archivos() acá, con
    permitir_raiz=True (es de solo lectura)."""
    ruta = os.path.realpath(os.path.expanduser(str(ruta)))
    if os.path.commonpath([ruta, _ZONA_SEGURA]) != _ZONA_SEGURA:
        return False, f"Solo puedo operar dentro de {_ZONA_SEGURA}."
    if ruta == _ZONA_SEGURA and not permitir_raiz:
        return False, f"No puedo operar sobre {_ZONA_SEGURA} completo."
    for d in _DIRS_PROHIBIDOS:
        if os.path.commonpath([ruta, d]) == d:
            return False, f"No puedo tocar {d}."
    for d in _RUTAS_PROHIBIDAS_HOME:
        if os.path.commonpath([ruta, d]) == d:
            return False, f"No puedo tocar {d} (ruta protegida)."
    return True, ruta


def _filtrar_rutas_seguras(rutas):
    """glob.glob('**') puede encontrar coincidencias dentro de
    ~/.ssh/~/.config/etc. igual si están debajo de la base validada; hay que
    filtrar cada resultado, no solo la carpeta de partida."""
    return [r for r in rutas if _ruta_segura(r, permitir_raiz=True)[0]]


# ── Memoria del sistema (caché de archivos ya encontrados) ──────────────
_MEM_SIS_MAX = 200


def _guardar_memoria_sistema(memoria_sistema):
    import json
    from yoru.chat import personalidad
    try:
        with open(personalidad.MEMORIA_SISTEMA_ARCHIVO, "w", encoding="utf-8") as f:
            json.dump(memoria_sistema, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[Acciones] Error guardando memoria_sistema: {e}", flush=True)


def _rotar_memoria_sistema(memoria_sistema):
    total = len(memoria_sistema["archivos"]) + len(memoria_sistema["carpetas"])
    if total <= _MEM_SIS_MAX:
        return
    exceso = total - _MEM_SIS_MAX
    claves = list(memoria_sistema["archivos"].keys())
    for k in claves[:exceso]:
        del memoria_sistema["archivos"][k]


def _registrar_archivo_sistema(memoria_sistema, nombre, ruta):
    """memoria_sistema persiste en disco y buscar_archivos() la devuelve en
    respuestas futuras, así que una entrada indebida acá quedaría expuesta
    hasta que se borre a mano — ver CLAUDE.md."""
    ok, _ = _ruta_segura(ruta, permitir_raiz=True)
    if not ok:
        return
    memoria_sistema.setdefault("archivos", {})[nombre] = ruta
    _rotar_memoria_sistema(memoria_sistema)
    _guardar_memoria_sistema(memoria_sistema)


def _buscar_en_memoria_sistema(memoria_sistema, nombre):
    ruta = memoria_sistema.get("archivos", {}).get(nombre)
    if ruta and _ruta_segura(ruta, permitir_raiz=True)[0]:
        return ruta
    return None


# ── Herramienta 1: abrir_programa ────────────────────────────────────────
# SOLO resuelve contra .desktop realmente instalados — nunca ejecuta un
# nombre arbitrario (no cae a xdg-open ni a exec directo con el string que
# mande el LLM). Ambigüedad (0 o >1 coincidencias) se reporta, no se adivina.
_DIRS_DESKTOP = ("/usr/share/applications", os.path.expanduser("~/.local/share/applications"))
_FIELD_CODES = re.compile(r"%[fFuUick%]")


def _listar_apps_desktop():
    apps = {}  # archivo -> {nombre, exec} — el último dir listado gana (usuario sobre sistema)
    for d in _DIRS_DESKTOP:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".desktop"):
                continue
            try:
                cfg = configparser.ConfigParser(interpolation=None, strict=False)
                cfg.read(os.path.join(d, fn), encoding="utf-8")
                sec = cfg["Desktop Entry"]
                if sec.get("Type", "Application") != "Application":
                    continue
                if sec.get("NoDisplay", "false").strip().lower() == "true":
                    continue
                if "Exec" not in sec:
                    continue
                apps[fn] = {"nombre": sec.get("Name", fn), "exec": sec["Exec"]}
            except Exception:
                continue
    return list(apps.values())


def abrir_programa(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        return "No me dijiste qué programa abrir."
    q = nombre.lower()
    candidatos = [a for a in _listar_apps_desktop()
                  if q in a["nombre"].lower() or a["nombre"].lower() in q]
    if not candidatos:
        return f"No encontré ningún programa instalado que coincida con '{nombre}'."
    if len(candidatos) > 1:
        # Puede haber duplicados exactos (mismo Name en system+user dirs con
        # distinto archivo) — dedup por nombre antes de reportar ambigüedad.
        nombres_unicos = sorted({a["nombre"] for a in candidatos})
        if len(nombres_unicos) == 1:
            candidatos = candidatos[:1]
        else:
            return (f"Hay varias coincidencias para '{nombre}': "
                    f"{', '.join(nombres_unicos[:8])}. Decime cuál exactamente.")
    app = candidatos[0]
    exec_limpio = _FIELD_CODES.sub("", app["exec"]).strip()
    try:
        args = shlex.split(exec_limpio)
    except ValueError:
        return f"No pude interpretar cómo lanzar {app['nombre']}."
    if not args:
        return f"No pude interpretar cómo lanzar {app['nombre']}."
    try:
        subprocess.Popen(args, start_new_session=True)
        return f"Abriendo {app['nombre']}."
    except Exception as e:
        return f"No pude abrir {app['nombre']}: {e}"


# ── Herramienta 2: apagar_pc (requiere confirmación) ─────────────────────
def apagar_pc() -> str:
    """`shutdown -h +1` — probado en vivo en esta máquina, funciona sin sudo
    (systemd-logind se lo permite al usuario de la sesión activa). Da un
    minuto real de margen, cancelable con `shutdown -c`."""
    try:
        subprocess.run(["shutdown", "-h", "+1"], capture_output=True, timeout=10)
        return "Apagando en 1 minuto. Si te arrepentís, corré 'shutdown -c' en una terminal."
    except Exception as e:
        return f"No pude apagar la PC: {e}"


# ── Herramienta 3: buscar_en_navegador ───────────────────────────────────
def buscar_en_navegador(consulta: str) -> str:
    consulta = (consulta or "").strip()
    if not consulta:
        return "No me dijiste qué buscar."
    url = "https://www.google.com/search?q=" + urllib.parse.quote(consulta)
    try:
        subprocess.Popen(["xdg-open", url], start_new_session=True)
        return f"Buscando '{consulta}' en el navegador."
    except Exception as e:
        return f"No pude abrir el navegador: {e}"


# ── Herramienta 4: buscar_archivos ───────────────────────────────────────
LIMITE_RESULTADOS_BUSQUEDA = 5
_TOPE_CANDIDATOS = 50  # frena el recorrido del disco una vez que hay de sobra para elegir


def buscar_archivos(memoria_sistema: dict, patron: str) -> str:
    """Coincidencia por FRAGMENTO, sin distinguir mayúsculas: 'contrato'
    encuentra 'Contrato_Final_Definitivo_2024.PDF' sin que haga falta el
    nombre exacto ni la extensión — el modelo casi nunca la sabe de
    antemano. Si `patron` ya trae comodines (*, ?, [) se respeta tal cual
    en vez de envolverlo en asteriscos, para no romper un patrón que el
    modelo arme a propósito."""
    patron = (patron or "").strip()
    if not patron:
        return "No me dijiste qué archivo buscar."
    en_memoria = _buscar_en_memoria_sistema(memoria_sistema, patron)
    if en_memoria:
        return f"Ya sé dónde está '{patron}': {en_memoria}"
    base = os.path.expanduser("~")
    patron_glob = patron if any(c in patron for c in "*?[") else f"*{patron}*"
    regex = re.compile(fnmatch.translate(patron_glob), re.IGNORECASE)
    candidatos = []
    try:
        for raiz, _dirs, archivos in os.walk(base):
            for nombre in archivos:
                if regex.match(nombre):
                    candidatos.append(os.path.join(raiz, nombre))
                    if len(candidatos) >= _TOPE_CANDIDATOS:
                        break
            if len(candidatos) >= _TOPE_CANDIDATOS:
                break
    except Exception as e:
        return f"Error buscando: {e}"
    res = _filtrar_rutas_seguras(candidatos)
    if not res:
        return f"No encontré ningún archivo que coincida con '{patron}'."
    _registrar_archivo_sistema(memoria_sistema, os.path.basename(res[0]), res[0])
    listado = "\n".join(res[:LIMITE_RESULTADOS_BUSQUEDA])
    extra = (f" (mostrando los primeros {LIMITE_RESULTADOS_BUSQUEDA} de {len(res)})"
             if len(res) > LIMITE_RESULTADOS_BUSQUEDA else "")
    return f"Encontré {len(res)}{extra}:\n{listado}"


# ── Catálogo de tools + confirmación ─────────────────────────────────────
_SPEC_ABRIR_PROGRAMA = ToolSpec(
    name="abrir_programa",
    description=("Abre un programa instalado por su nombre. Solo si Esteban pide "
                  "explícitamente abrir o iniciar una aplicación; nunca para cantar, "
                  "contar, recomendar ni responder."),
    parameters={
        "type": "object",
        "properties": {"nombre": {"type": "string",
                                   "description": "Nombre del programa, ej. 'firefox'"}},
        "required": ["nombre"],
    },
)

_SPEC_APAGAR_PC = ToolSpec(
    name="apagar_pc",
    description=("Apaga la PC. Solo si Esteban pide literalmente apagar SU PC; nunca "
                  "en hipótesis ni en sentido figurado."),
    parameters={"type": "object", "properties": {}, "required": []},
)

_SPEC_BUSCAR_EN_NAVEGADOR = ToolSpec(
    name="buscar_en_navegador",
    description="Abre una búsqueda web en el navegador. Solo si pide buscar algo en internet.",
    parameters={
        "type": "object",
        "properties": {"consulta": {"type": "string", "description": "Términos de búsqueda"}},
        "required": ["consulta"],
    },
)

_SPEC_BUSCAR_ARCHIVOS = ToolSpec(
    name="buscar_archivos",
    description="Busca archivos por nombre en la carpeta personal de Esteban. No para internet.",
    parameters={
        "type": "object",
        "properties": {"patron": {"type": "string",
                                   "description": "Nombre o patrón, ej. 'factura.pdf'"}},
        "required": ["patron"],
    },
)

# ── Gestos del avatar (hacer_gesto) ─────────────────────────────────────
# Idea de Anime-Agent (su catálogo de acciones Live2D de donde sale la tool
# play_live2d_action), escrita aquí desde cero: la página del avatar manda los
# gestos del modelo que tiene cargado (mensaje WS gestos_avatar: los movimientos
# del Live2D, o Saludar/Bailar en el 3D), la tool se arma con esa lista y el
# servidor la ejecuta mandando {tipo: gesto} a la página. Sin avatar conectado,
# no hay tool. La respuesta hablada es una frase corta fija, como el resto de
# tools (procesar_turno descarta el texto que acompaña a una tool call).
_gestos: dict[str, tuple[str, str]] = {}   # etiqueta normalizada -> (id, etiqueta)
_ejecutar_gesto = None                      # fn(id) -> nº de avatares a los que llegó
_FRASES_GESTO = ["…Ahí tienes. No te acostumbres.", "Ya está. ¿Contento, go-shujin-sama?",
                 "…Solo porque me aburría.", "Hecho. まあ、どうでもいい."]


def fijar_gestos(gestos) -> int:
    """La lista [{id, etiqueta}] que mandó la página del avatar. Devuelve cuántos quedan."""
    from yoru.chat import personalidad
    _gestos.clear()
    for g in gestos or []:
        if not isinstance(g, dict):
            continue
        gid, etq = str(g.get("id", "")).strip(), str(g.get("etiqueta", "")).strip()
        if gid and etq and len(etq) <= 60:
            _gestos.setdefault(personalidad._normalizar(etq), (gid, etq))
        if len(_gestos) >= 40:
            break
    return len(_gestos)


def registrar_ejecutor_gesto(fn):
    global _ejecutar_gesto
    _ejecutar_gesto = fn


def palabras_gesto(base: list[str]) -> list[str]:
    """Disparadores de la tool de gestos: los fijos de config.toml más las
    palabras (de 5 letras o más) de las etiquetas de los gestos actuales:
    "ponte las gafas" ofrece la tool si hay un gesto "Gafas de sol". Sin las
    palabras que salen en cualquier charla ("normal", "felices"...): con ellas la
    tool se ofrecería sin motivo."""
    import re
    extra = set()
    for etq in _gestos:
        for p in set(re.findall(r"[a-z]{5,}", etq)) - _PALABRAS_COMUNES:
            r = raiz_verbo(p)
            # "dibujar" -> "dibuj*": vale "dibuja", "dibújame". Con raíces cortas no
            # ("toc*" saltaría con "me toca trabajar"): la palabra tal cual.
            extra.add(r + "*" if r and len(r) >= 5 else p)
    return list(base) + sorted(extra)


def raiz_verbo(palabra: str) -> str | None:
    """Raíz de un infinitivo ("dibujar" -> "dibuj", "tocarse" -> "toc"), o None si
    la palabra no lo parece. Una etiqueta de gesto que empieza por verbo es una
    orden: su raíz en el mensaje cuenta como pedirlo (chat_sesion._tool_pertinente)."""
    import re
    m = re.fullmatch(r"([a-z]{3,})(?:ar|er|ir)(?:se)?", palabra)
    return m.group(1) if m else None


_PALABRAS_COMUNES = {"normal", "felices", "hacia", "arriba", "tirar", "volver", "hacerse",
                     "encender", "apagar", "gesto", "movimiento", "cuerpo", "cabeza"}


def spec_gesto() -> ToolSpec | None:
    if not _gestos:
        return None
    etiquetas = [etq for _gid, etq in _gestos.values()]
    return ToolSpec(
        name="hacer_gesto",
        description=("Haz un gesto con tu cuerpo en la pantalla. Solo si Esteban te pide "
                     "que hagas uno de estos: " + ", ".join(etiquetas) + ". Si pide otro "
                     "gesto que no está en la lista, no la uses: dile que ese no lo sabes hacer."),
        parameters={
            "type": "object",
            "properties": {"gesto": {"type": "string", "enum": etiquetas,
                                     "description": "Uno de los gestos de la lista, tal cual"}},
            "required": ["gesto"],
        },
    )


def hacer_gesto(nombre: str) -> str:
    import random
    from yoru.chat import personalidad
    g = _gestos.get(personalidad._normalizar(str(nombre).strip()))
    if g is None:
        return "…Ese gesto no lo sé hacer."
    if _ejecutar_gesto is None or not _ejecutar_gesto(g[0]):
        return "No estoy en pantalla ahora mismo, go-shujin-sama."
    print(f"  [Gesto] {g[1]} ({g[0]})", flush=True)
    return random.choice(_FRASES_GESTO)


TOOLS_QUE_CONFIRMAN = {"apagar_pc"}

_DESCRIPCIONES_CONFIRMACION = {
    "apagar_pc": lambda args: "⚠️ Apagar la PC en 1 minuto",
}

_DISPATCH = {
    "abrir_programa": lambda args, memoria_sistema: abrir_programa(args.get("nombre", "")),
    "apagar_pc": lambda args, memoria_sistema: apagar_pc(),
    "buscar_en_navegador": lambda args, memoria_sistema: buscar_en_navegador(args.get("consulta", "")),
    "buscar_archivos": lambda args, memoria_sistema: buscar_archivos(memoria_sistema, args.get("patron", "")),
    "hacer_gesto": lambda args, memoria_sistema: hacer_gesto(args.get("gesto", "")),
}


class ConfirmacionExpirada(Exception):
    """La confirmación de una acción (accion_confirmar/accion_confirmar_resp
    por WS) no llegó dentro del timeout. procesar_turno() no la atrapa — se
    propaga hasta _procesar_mensaje_chat(), que ya sabe liberar el turno y
    avisar al cliente por su manejo genérico de excepciones."""


def tools_disponibles(modo: str) -> list[ToolSpec]:
    """`modo`: 'ventana' o 'escritorio' — las mismas en los dos. apagar_pc se
    confirma en el panel de chat (ventana) o en la ventana de chat aparte
    (escritorio, también fijado en la esquina), que se abre sola si estaba
    cerrada. El antiguo modo overlay no la ofrecía porque no tenía dónde
    confirmarla; hoy es el escritorio fijado y sí tiene."""
    tools = [_SPEC_ABRIR_PROGRAMA, _SPEC_APAGAR_PC, _SPEC_BUSCAR_EN_NAVEGADOR, _SPEC_BUSCAR_ARCHIVOS]
    gesto = spec_gesto()   # solo con un avatar que haya mandado sus gestos
    return tools + [gesto] if gesto else tools


async def ejecutar_tool_async(nombre, argumentos, *, memoria_sistema, on_confirmar_accion=None):
    """Ejecuta la tool `nombre` (ya resuelta por el modelo) y devuelve el
    texto de respuesta ya armado — nunca el resultado crudo del LLM.
    Corre la función real en un hilo (asyncio.to_thread): son llamadas
    bloqueantes (subprocess, glob, I/O de archivo) y esto corre dentro del
    loop de _ws_loop, que no debe frenarse.

    Si `nombre` requiere confirmación (apagar_pc) llama a
    `on_confirmar_accion(nombre, argumentos, descripcion) -> bool | None`
    (async): None = expiró sin respuesta (lanza ConfirmacionExpirada, que el
    llamador debe dejar propagar), False = el usuario dijo que no (se
    devuelve un texto neutro, sin ejecutar nada), True = se ejecuta.
    Si no hay callback (p.ej. un contexto sin panel para confirmar), la
    acción se rechaza por defecto — nunca se ejecuta sin poder confirmar."""
    import asyncio

    if nombre in TOOLS_QUE_CONFIRMAN:
        if on_confirmar_accion is None:
            return "Esa acción necesita confirmación y no está disponible en este modo."
        descripcion = _DESCRIPCIONES_CONFIRMACION[nombre](argumentos)
        resultado = await on_confirmar_accion(nombre, argumentos, descripcion)
        if resultado is None:
            raise ConfirmacionExpirada(f"confirmación de '{nombre}' expiró sin respuesta")
        if not resultado:
            return "Bueno, no hago nada entonces."

    fn = _DISPATCH.get(nombre)
    if fn is None:
        return f"No sé cómo ejecutar la acción '{nombre}'."
    return await asyncio.to_thread(fn, argumentos, memoria_sistema)
