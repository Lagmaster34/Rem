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


# ── Programas instalados (índice de .desktop) ───────────────────────────
# SOLO se lanza lo que tiene un .desktop instalado — nunca un nombre arbitrario
# del LLM (no hay exec directo del string que mande). Se buscan en las mismas
# carpetas que usan los menús (especificación XDG: XDG_DATA_HOME primero, luego
# XDG_DATA_DIRS) más las de Flatpak y Snap por si la app se lanzó con otro
# entorno. Se compara contra el nombre (también el traducido, Name[es]), el
# nombre genérico ("Navegador web"), las palabras clave (Keywords), el id del
# archivo y el ejecutable; con tolerancia a erratas ("firefos").
_FIELD_CODES = re.compile(r"%[fFuUdDnNickvm%]")
_RE_LOCALE = re.compile(r"^(Name|GenericName|Keywords)\[(es(?:_[A-Z]{2})?)(?:@\w+)?\]$")


def _dirs_aplicaciones() -> list[str]:
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    datos = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    extra = [os.path.expanduser("~/.local/share/flatpak/exports/share"),
             "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
    vistos, dirs = set(), []
    for base in [home, *datos, *extra]:
        d = os.path.realpath(os.path.join(base, "applications")) if base else ""
        if d and d not in vistos and os.path.isdir(d):
            vistos.add(d)
            dirs.append(d)
    return dirs


_cache_apps = {"t": 0.0, "apps": []}
_CACHE_APPS_S = 60   # instalar algo nuevo se ve como mucho un minuto después


def _listar_apps_desktop() -> list[dict]:
    import time
    if time.monotonic() - _cache_apps["t"] < _CACHE_APPS_S and _cache_apps["apps"]:
        return _cache_apps["apps"]
    from yoru.chat.personalidad import _normalizar
    apps, ocultos = {}, set()   # id de escritorio -> entrada; el primer dir gana (XDG)
    for d in _dirs_aplicaciones():
        for raiz, _subdirs, archivos in os.walk(d):
            for fn in sorted(archivos):
                if not fn.endswith(".desktop"):
                    continue
                ruta = os.path.join(raiz, fn)
                app_id = os.path.relpath(ruta, d).replace(os.sep, "-")
                if app_id in apps or app_id in ocultos:
                    continue
                try:
                    cfg = configparser.ConfigParser(interpolation=None, strict=False)
                    cfg.optionxform = str   # las claves distinguen mayúsculas (Name[es])
                    cfg.read(ruta, encoding="utf-8")
                    sec = cfg["Desktop Entry"]
                except Exception:
                    continue
                if sec.get("Hidden", "false").strip().lower() == "true":
                    ocultos.add(app_id)   # "borrado" por el usuario: tapa los de dirs posteriores
                    continue
                if sec.get("Type", "Application") != "Application" or "Exec" not in sec \
                        or sec.get("NoDisplay", "false").strip().lower() == "true":
                    continue
                nombres = [sec.get("Name", app_id[:-8])]
                genericos, claves = [sec.get("GenericName", "")], sec.get("Keywords", "").split(";")
                for k, v in sec.items():
                    m = _RE_LOCALE.match(k)
                    if not m:
                        continue
                    if m.group(1) == "Name":
                        nombres.append(v)
                    elif m.group(1) == "GenericName":
                        genericos.append(v)
                    else:
                        claves += v.split(";")
                exec_ = sec["Exec"]
                try:
                    binario = os.path.basename(shlex.split(_FIELD_CODES.sub("", exec_))[0])
                except (ValueError, IndexError):
                    binario = ""
                apps[app_id] = {
                    "id": app_id, "ruta": ruta, "nombre": nombres[0], "exec": exec_,
                    "categorias": [c for c in sec.get("Categories", "").split(";") if c],
                    "nombres": [_normalizar(x) for x in nombres if x],
                    "otros": [_normalizar(x) for x in (app_id[:-8].split(".")[-1], binario) if x],
                    "genericos": [_normalizar(x) for x in genericos if x],
                    "claves": [_normalizar(x.strip()) for x in claves if x.strip()],
                }
    _cache_apps.update(t=time.monotonic(), apps=list(apps.values()))
    return _cache_apps["apps"]


# Pedidos por TIPO de programa ("abre el navegador", "la terminal"): categoría
# freedesktop y, si existe, cómo saber cuál es el predeterminado del sistema.
_TIPOS_PROGRAMA = {
    "navegador": ("WebBrowser", ["xdg-settings", "get", "default-web-browser"]),
    "navegador web": ("WebBrowser", ["xdg-settings", "get", "default-web-browser"]),
    "internet": ("WebBrowser", ["xdg-settings", "get", "default-web-browser"]),
    "explorador de archivos": ("FileManager", ["xdg-mime", "query", "default", "inode/directory"]),
    "administrador de archivos": ("FileManager", ["xdg-mime", "query", "default", "inode/directory"]),
    "archivos": ("FileManager", ["xdg-mime", "query", "default", "inode/directory"]),
    "carpetas": ("FileManager", ["xdg-mime", "query", "default", "inode/directory"]),
    "terminal": ("TerminalEmulator", None),
    "consola": ("TerminalEmulator", None),
    "editor de texto": ("TextEditor", ["xdg-mime", "query", "default", "text/plain"]),
    "bloc de notas": ("TextEditor", ["xdg-mime", "query", "default", "text/plain"]),
    "calculadora": ("Calculator", None),
    "correo": ("Email", ["xdg-mime", "query", "default", "x-scheme-handler/mailto"]),
    "configuracion": ("Settings", None),
    "ajustes": ("Settings", None),
}
_RE_RELLENO = re.compile(r"^(?:el|la|los|las|un|una|mi|programa|aplicacion|app)\s+|"
                         r"\s+(?:app|aplicacion|programa)$")


def _limpiar_pedido(nombre: str) -> str:
    from yoru.chat.personalidad import _normalizar
    q = re.sub(r"[^\w\s.+-]", " ", _normalizar(nombre)).strip()
    q = re.sub(r"\s+", " ", q)
    anterior = None
    while anterior != q:
        anterior, q = q, _RE_RELLENO.sub("", q).strip()
    return q


def _puntaje(q: str, s: str) -> float:
    import difflib
    if not s:
        return 0
    if s == q:
        return 100
    if re.search(r"\b" + re.escape(q) + r"\b", s) or re.search(r"\b" + re.escape(s) + r"\b", q):
        return 80 if (s.startswith(q) or q.startswith(s)) else 70
    palabras = q.split()
    if len(palabras) > 1 and all(re.search(r"\b" + re.escape(p), s) for p in palabras):
        return 65
    r = max(difflib.SequenceMatcher(None, q, s).ratio(),
            max((difflib.SequenceMatcher(None, q, w).ratio() for w in s.split()), default=0))
    return 60 * r if r >= 0.8 else 0


def _puntaje_app(q: str, app: dict) -> float:
    return max([_puntaje(q, s) for s in app["nombres"]]
               + [0.85 * _puntaje(q, s) for s in app["otros"]]
               + [0.8 * _puntaje(q, s) for s in app["genericos"]]
               + [0.7 * _puntaje(q, s) for s in app["claves"]] + [0])


def _predeterminado(cmd) -> str | None:
    if not cmd:
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
        return r.stdout.strip() or None
    except Exception:
        return None


def resolver_programa(nombre: str) -> tuple[str, list[dict]]:
    """('ok', [app]) | ('varios', [apps]) | ('nada', [parecidos]). Sin efectos."""
    q = _limpiar_pedido(nombre)
    if not q:
        return "nada", []
    apps = _listar_apps_desktop()
    tipo = _TIPOS_PROGRAMA.get(q)
    if tipo:
        categoria, cmd = tipo
        de_tipo = [a for a in apps if categoria in a["categorias"]]
        pred = _predeterminado(cmd)
        elegida = next((a for a in de_tipo if a["id"] == pred), None)
        if not elegida and categoria == "TerminalEmulator" and os.environ.get("TERMINAL"):
            binario = os.path.basename(os.environ["TERMINAL"])
            elegida = next((a for a in de_tipo if binario in a["otros"]), None)
        if elegida:
            return "ok", [elegida]
        if de_tipo:
            return _una_o_varias(de_tipo)
    exactas = [a for a in apps if q in a["nombres"]]
    if exactas:   # "steam" es Steam, no los juegos que se lanzan con el ejecutable steam
        return "ok", exactas[:1]
    puntuadas = sorted(((_puntaje_app(q, a), a) for a in apps), key=lambda x: -x[0])
    puntuadas = [(p, a) for p, a in puntuadas if p >= 45]
    if not puntuadas:
        import difflib
        parecidos = difflib.get_close_matches(q, [a["nombres"][0] for a in apps], n=5, cutoff=0.5)
        return "nada", [a for a in apps if a["nombres"][0] in parecidos]
    mejor = puntuadas[0][0]
    empatadas = [a for p, a in puntuadas if p >= mejor - 5]
    unicas = {a["nombre"].lower(): a for a in reversed(empatadas)}   # mismo nombre = la misma
    return _una_o_varias(list(unicas.values()))


def _una_o_varias(apps: list[dict]) -> tuple[str, list[dict]]:
    """Variantes de un mismo programa ("Foot", "Foot Server", "Foot Client"):
    si todas empiezan por el nombre de una de ellas, esa."""
    if len(apps) == 1:
        return "ok", apps
    base = min(apps, key=lambda a: len(a["nombre"]))
    raiz = base["nombre"].lower()
    if all(a["nombre"].lower().startswith(raiz) for a in apps):
        return "ok", [base]
    return "varios", apps


def _lanzar_app(app: dict, *urls: str) -> None:
    """Sin URLs, `gio launch` (lanza el .desktop como un menú: Terminal=true,
    D-Bus...). Con URLs (un navegador concreto), el Exec con %u/%U
    sustituidos. La salida del programa no va al log de Yoru."""
    quieto = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, start_new_session=True)
    if not urls:
        try:
            p = subprocess.Popen(["gio", "launch", app["ruta"]], **quieto)
            if p.wait(timeout=3) == 0:
                return
        except subprocess.TimeoutExpired:
            return   # sigue lanzando: va bien
        except OSError:
            pass
    args = []
    for parte in shlex.split(app["exec"]):
        if parte in ("%u", "%U", "%f", "%F"):
            args += list(urls)
            urls = ()
        else:
            parte = _FIELD_CODES.sub("", parte)
            if parte:
                args.append(parte)
    if not args:
        raise OSError("su línea Exec está vacía")
    subprocess.Popen(args + list(urls), **quieto)


def abrir_programa(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        return "ERROR: no se indicó qué programa abrir."
    estado, apps = resolver_programa(nombre)
    if estado == "ok":
        try:
            _lanzar_app(apps[0])
        except Exception as e:
            return f"ERROR: no se pudo abrir {apps[0]['nombre']} ({e})."
        print(f"  [Programa] {nombre!r} -> {apps[0]['nombre']} ({apps[0]['id']})", flush=True)
        return f"HECHO: se abrió {apps[0]['nombre']}."
    if estado == "varios":
        nombres = ", ".join(sorted({a["nombre"] for a in apps})[:8])
        return f"VARIOS: hay varios programas que encajan con '{nombre}': {nombres}. Pregúntale cuál."
    # No es un programa instalado: si es una página conocida ("abre youtube"), al navegador.
    sitio = _SITIOS.get(_limpiar_pedido(nombre))
    if sitio:
        r = abrir_web(nombre)
        if r.startswith("HECHO"):
            return f"HECHO: {nombre} no es un programa instalado, es una página web: se abrió en el navegador."
        return r
    parecidos = ", ".join(a["nombre"] for a in apps)
    return (f"NO EXISTE: no hay ningún programa instalado llamado '{nombre}'."
            + (f" Los más parecidos: {parecidos}." if parecidos else "")
            + " Si es una página web, usa abrir_web.")


# ── Internet: abrir una página y buscar ─────────────────────────────────
# Siempre http(s) en el navegador: nada de file:, javascript: ni rutas locales.
_SITIOS = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "correo de google": "https://mail.google.com",
    "drive": "https://drive.google.com", "google drive": "https://drive.google.com",
    "maps": "https://www.google.com/maps", "google maps": "https://www.google.com/maps",
    "mapas": "https://www.google.com/maps",
    "traductor": "https://translate.google.com", "google translate": "https://translate.google.com",
    "whatsapp": "https://web.whatsapp.com", "whatsapp web": "https://web.whatsapp.com",
    "netflix": "https://www.netflix.com", "twitch": "https://www.twitch.tv",
    "crunchyroll": "https://www.crunchyroll.com", "prime video": "https://www.primevideo.com",
    "disney": "https://www.disneyplus.com", "disney plus": "https://www.disneyplus.com",
    "spotify": "https://open.spotify.com", "github": "https://github.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "twitter": "https://x.com", "x": "https://x.com", "tiktok": "https://www.tiktok.com",
    "reddit": "https://www.reddit.com", "wikipedia": "https://es.wikipedia.org",
    "chatgpt": "https://chatgpt.com", "outlook": "https://outlook.live.com",
    "hotmail": "https://outlook.live.com", "mercadolibre": "https://www.mercadolibre.com.co",
    "mercado libre": "https://www.mercadolibre.com.co", "amazon": "https://www.amazon.com",
    "linkedin": "https://www.linkedin.com", "myanimelist": "https://myanimelist.net",
    "anilist": "https://anilist.co", "duolingo": "https://www.duolingo.com",
    "discord": "https://discord.com/app", "steam": "https://store.steampowered.com",
}

# Plantillas de búsqueda: `{q}` = la consulta codificada para URL.
_BUSCADORES = {
    "google": "https://www.google.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "wikipedia": "https://es.wikipedia.org/w/index.php?search={q}",
    "imagenes": "https://www.google.com/search?tbm=isch&q={q}",
    "mapas": "https://www.google.com/maps/search/{q}",
    "noticias": "https://news.google.com/search?q={q}&hl=es-419",
    "spotify": "https://open.spotify.com/search/{q}",
    "reddit": "https://www.reddit.com/search/?q={q}",
    "github": "https://github.com/search?q={q}",
    "mercadolibre": "https://listado.mercadolibre.com.co/{q}",
    "anime": "https://myanimelist.net/search/all?q={q}",
}
_RE_DOMINIO = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?:[/?#]\S*)?$", re.I)


def url_de_sitio(sitio: str) -> str | None:
    """La URL de una página conocida ("youtube"), de una dirección ("youtube.com",
    "https://...") o None si no lo parece. Solo http/https."""
    s = (sitio or "").strip()
    conocido = _SITIOS.get(_limpiar_pedido(s))
    if conocido:
        return conocido
    if re.match(r"^https?://", s, re.I):
        partes = urllib.parse.urlsplit(s)
        return s if partes.netloc and " " not in s else None
    if _RE_DOMINIO.match(s):
        return "https://" + s
    return None


_ALIAS_BUSCADOR = {"imagen": "imagenes", "fotos": "imagenes", "mapa": "mapas", "maps": "mapas",
                   "google maps": "mapas", "noticia": "noticias", "mercado libre": "mercadolibre",
                   "myanimelist": "anime"}


def url_de_busqueda(consulta: str, sitio: str = "google") -> str:
    s = _limpiar_pedido(sitio or "google")
    plantilla = _BUSCADORES.get(_ALIAS_BUSCADOR.get(s, s), _BUSCADORES["google"])
    c = consulta.strip()
    if "mercadolibre" in plantilla:   # MercadoLibre quiere la consulta con guiones
        c = re.sub(r"\s+", "-", c)
    # En un parámetro (?q=) los espacios van como "+"; en la ruta, como %20.
    return plantilla.format(q=urllib.parse.quote_plus(c) if "={q}" in plantilla
                            else urllib.parse.quote(c))


def _abrir_url(url: str, navegador: str = "") -> str:
    """Abre `url` en el navegador pedido o, si no se pidió, en el predeterminado.
    Devuelve el nombre del navegador usado ("" = el predeterminado) o lanza."""
    navegador = (navegador or "").strip()
    if navegador and _limpiar_pedido(navegador) not in ("navegador", "el navegador", "internet"):
        estado, apps = resolver_programa(navegador)
        navegadores = [a for a in apps if "WebBrowser" in a["categorias"]]
        if estado == "ok" and navegadores:
            _lanzar_app(navegadores[0], url)
            return navegadores[0]["nombre"]
        raise LookupError(f"no hay ningún navegador instalado llamado '{navegador}'")
    subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return ""


def abrir_web(sitio: str, navegador: str = "") -> str:
    url = url_de_sitio(sitio)
    if not url:
        return (f"ERROR: '{sitio}' no es una página conocida ni una dirección web. "
                "Si quiere encontrar algo, usa buscar_en_internet.")
    try:
        usado = _abrir_url(url, navegador)
    except LookupError as e:
        return f"ERROR: {e}."
    except Exception as e:
        return f"ERROR: no se pudo abrir el navegador ({e})."
    print(f"  [Web] {url} en {usado or 'el navegador predeterminado'}", flush=True)
    return f"HECHO: se abrió {url} en {usado or 'el navegador'}."


def buscar_en_internet(consulta: str, sitio: str = "google", navegador: str = "") -> str:
    consulta = (consulta or "").strip()
    if not consulta:
        return "ERROR: no se indicó qué buscar."
    url = url_de_busqueda(consulta, sitio)
    try:
        usado = _abrir_url(url, navegador)
    except LookupError as e:
        return f"ERROR: {e}."
    except Exception as e:
        return f"ERROR: no se pudo abrir el navegador ({e})."
    print(f"  [Web] búsqueda {url} en {usado or 'el navegador predeterminado'}", flush=True)
    donde = sitio if sitio and sitio != "google" else "Google"
    return f"HECHO: se abrió la búsqueda de '{consulta}' en {donde}, en {usado or 'el navegador'}."


# ── apagar_pc (requiere confirmación) ─────────────────────
def apagar_pc() -> str:
    """`shutdown -h +1` — probado en vivo en esta máquina, funciona sin sudo
    (systemd-logind se lo permite al usuario de la sesión activa). Da un
    minuto real de margen, cancelable con `shutdown -c`."""
    try:
        subprocess.run(["shutdown", "-h", "+1"], capture_output=True, timeout=10)
        return "HECHO: la PC se apagará en 1 minuto. Se cancela con 'shutdown -c' en una terminal."
    except Exception as e:
        return f"ERROR: no se pudo apagar la PC ({e})."


# ── buscar_archivos ───────────────────────────────────────
LIMITE_RESULTADOS_BUSQUEDA = 5
_TOPE_CANDIDATOS = 50  # frena el recorrido del disco una vez que hay de sobra para elegir
# Carpetas en las que no se entra: de programas, nunca documentos de nadie.
_CARPETAS_SALTAR = {"node_modules", "venv", "__pycache__", "site-packages"}


def _carpeta_buscable(raiz: str, nombre: str) -> bool:
    """¿buscar_archivos entra en esta subcarpeta? No en las ocultas (.cache,
    .ssh, .config, .local, .steam...), ni en las de programas, ni en las
    protegidas por _ruta_segura. Medido 2026-12-05 en el HOME de Esteban: de
    295 567 archivos, 252 887 estaban en carpetas ocultas; recorrerlo todo para
    algo que no existe tardaba 7,3 s. Los archivos ocultos de una carpeta
    normal (~/.bashrc) sí se ven: solo se saltan carpetas."""
    if nombre.startswith(".") or nombre in _CARPETAS_SALTAR:
        return False
    return _ruta_segura(os.path.join(raiz, nombre), permitir_raiz=True)[0]


def buscar_archivos(memoria_sistema: dict, patron: str) -> str:
    """Coincidencia por FRAGMENTO, sin distinguir mayúsculas: 'contrato'
    encuentra 'Contrato_Final_Definitivo_2024.PDF' sin que haga falta el
    nombre exacto ni la extensión — el modelo casi nunca la sabe de
    antemano. Si `patron` ya trae comodines (*, ?, [) se respeta tal cual
    en vez de envolverlo en asteriscos, para no romper un patrón que el
    modelo arme a propósito."""
    patron = (patron or "").strip()
    if not patron:
        return "ERROR: no se indicó qué archivo buscar."
    en_memoria = _buscar_en_memoria_sistema(memoria_sistema, patron)
    if en_memoria:
        return f"HECHO: '{patron}' está en {en_memoria}"
    base = os.path.expanduser("~")
    patron_glob = patron if any(c in patron for c in "*?[") else f"*{patron}*"
    regex = re.compile(fnmatch.translate(patron_glob), re.IGNORECASE)
    candidatos = []
    try:
        for raiz, dirs, archivos in os.walk(base):
            dirs[:] = [d for d in dirs if _carpeta_buscable(raiz, d)]   # poda: no entra
            for nombre in archivos:
                if regex.match(nombre):
                    candidatos.append(os.path.join(raiz, nombre))
                    if len(candidatos) >= _TOPE_CANDIDATOS:
                        break
            if len(candidatos) >= _TOPE_CANDIDATOS:
                break
    except Exception as e:
        return f"ERROR: falló la búsqueda ({e})."
    res = _filtrar_rutas_seguras(candidatos)
    if not res:
        return f"NO EXISTE: ningún archivo de su carpeta personal coincide con '{patron}'."
    _registrar_archivo_sistema(memoria_sistema, os.path.basename(res[0]), res[0])
    listado = "\n".join(res[:LIMITE_RESULTADOS_BUSQUEDA])
    extra = (f" (mostrando los primeros {LIMITE_RESULTADOS_BUSQUEDA} de {len(res)})"
             if len(res) > LIMITE_RESULTADOS_BUSQUEDA else "")
    return f"HECHO: {len(res)} archivos{extra}:\n{listado}"


# ── Catálogo de tools + confirmación ─────────────────────────────────────
_NAVEGADOR = {"type": "string",
              "description": ("Solo si pide un navegador concreto: 'firefox', 'chrome', 'zen'... "
                              "Si no lo pide, no lo pongas (se usa el predeterminado).")}

_SPEC_ABRIR_PROGRAMA = ToolSpec(
    name="abrir_programa",
    description=("Abre un programa instalado en la PC (firefox, steam, discord, spotify, "
                 "la terminal, el navegador, el explorador de archivos...). Solo si Esteban "
                 "pide abrir o iniciar una aplicación; nunca para cantar, contar, recomendar "
                 "ni responder. Las páginas web (YouTube, Netflix, WhatsApp Web, Gmail) no "
                 "son programas: para eso, abrir_web."),
    parameters={
        "type": "object",
        "properties": {"nombre": {"type": "string",
                                  "description": "Nombre del programa o tipo, ej. 'firefox', 'navegador', 'terminal'"}},
        "required": ["nombre"],
    },
)

_SPEC_ABRIR_WEB = ToolSpec(
    name="abrir_web",
    description=("Abre una página web en el navegador: una conocida por su nombre (youtube, "
                 "netflix, whatsapp, gmail, twitch, crunchyroll, github...) o una dirección "
                 "(ej. 'wikipedia.org'). Para buscar algo dentro de una página, usa "
                 "buscar_en_internet."),
    parameters={
        "type": "object",
        "properties": {"sitio": {"type": "string",
                                 "description": "Nombre de la página o dirección, ej. 'youtube', 'netflix', 'reddit.com'"},
                       "navegador": _NAVEGADOR},
        "required": ["sitio"],
    },
)

_SPEC_BUSCAR_EN_INTERNET = ToolSpec(
    name="buscar_en_internet",
    description=("Abre en el navegador una búsqueda de lo que pida. Para videos, música o "
                 "tutoriales en YouTube usa sitio='youtube'; fotos, 'imagenes'; un lugar, "
                 "'mapas'; si no dice dónde, 'google'."),
    parameters={
        "type": "object",
        "properties": {
            "consulta": {"type": "string",
                         "description": "Qué buscar, sin el nombre del sitio, ej. 'aprender japonés para principiantes'"},
            "sitio": {"type": "string", "enum": list(_BUSCADORES),
                      "description": "Dónde buscar"},
            "navegador": _NAVEGADOR,
        },
        "required": ["consulta", "sitio"],
    },
)

_SPEC_APAGAR_PC = ToolSpec(
    name="apagar_pc",
    description=("Apaga la PC. Solo si Esteban pide literalmente apagar SU PC; nunca "
                  "en hipótesis ni en sentido figurado."),
    parameters={"type": "object", "properties": {}, "required": []},
)

_SPEC_BUSCAR_ARCHIVOS = ToolSpec(
    name="buscar_archivos",
    description="Busca archivos por nombre en la carpeta personal de Esteban. No para internet.",
    parameters={
        "type": "object",
        "properties": {"patron": {"type": "string",
                                   "description": "Nombre o parte del nombre, ej. 'factura'"}},
        "required": ["patron"],
    },
)

# ── Gestos del avatar (hacer_gesto) ─────────────────────────────────────
# Idea de Anime-Agent (su catálogo de acciones Live2D de donde sale la tool
# play_live2d_action), escrita aquí desde cero: la página del avatar manda los
# gestos del modelo que tiene cargado (mensaje WS gestos_avatar: los movimientos
# del Live2D, o Saludar/Bailar en el 3D), la tool se arma con esa lista y el
# servidor la ejecuta mandando {tipo: gesto} a la página. Sin avatar conectado,
# no hay tool. Lo que dice después lo escribe el modelo con el resultado (bucle de
# herramientas de chat_sesion.procesar_turno).
_gestos: dict[str, tuple[str, str]] = {}   # etiqueta normalizada -> (id, etiqueta)
_ejecutar_gesto = None                      # fn(id) -> nº de avatares a los que llegó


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
    from yoru.chat import personalidad
    g = _gestos.get(personalidad._normalizar(str(nombre).strip()))
    if g is None:
        return f"NO EXISTE: no sabes hacer el gesto '{nombre}'."
    if _ejecutar_gesto is None or not _ejecutar_gesto(g[0]):
        return "ERROR: no estás en pantalla ahora mismo; no se hizo ningún gesto."
    print(f"  [Gesto] {g[1]} ({g[0]})", flush=True)
    return f"HECHO: hiciste el gesto «{g[1]}» en pantalla."


TOOLS_QUE_CONFIRMAN = {"apagar_pc"}

_DESCRIPCIONES_CONFIRMACION = {
    "apagar_pc": lambda args: "⚠️ Apagar la PC en 1 minuto",
}

_DISPATCH = {
    "abrir_programa": lambda args, memoria_sistema: abrir_programa(args.get("nombre", "")),
    "apagar_pc": lambda args, memoria_sistema: apagar_pc(),
    "abrir_web": lambda args, memoria_sistema: abrir_web(args.get("sitio", ""), args.get("navegador", "")),
    "buscar_en_internet": lambda args, memoria_sistema: buscar_en_internet(
        args.get("consulta", ""), args.get("sitio", "google"), args.get("navegador", "")),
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
    tools = [_SPEC_ABRIR_PROGRAMA, _SPEC_ABRIR_WEB, _SPEC_BUSCAR_EN_INTERNET,
             _SPEC_APAGAR_PC, _SPEC_BUSCAR_ARCHIVOS]
    gesto = spec_gesto()   # solo con un avatar que haya mandado sus gestos
    return tools + [gesto] if gesto else tools


async def ejecutar_tool_async(nombre, argumentos, *, memoria_sistema, on_confirmar_accion=None):
    """Ejecuta la tool `nombre` (ya resuelta por el modelo) y devuelve su
    resultado como un informe corto para el modelo ("HECHO: ...", "ERROR: ...",
    "NO EXISTE: ...", "VARIOS: ...", "CANCELADO: ..."): chat_sesion.procesar_turno
    se lo devuelve como mensaje de tool y Yoru lo cuenta con sus palabras. Nunca
    se habla tal cual (salvo frase_respaldo(), si el modelo no contesta).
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
            return "ERROR: esa acción necesita confirmación y aquí no se puede confirmar."
        descripcion = _DESCRIPCIONES_CONFIRMACION[nombre](argumentos)
        resultado = await on_confirmar_accion(nombre, argumentos, descripcion)
        if resultado is None:
            raise ConfirmacionExpirada(f"confirmación de '{nombre}' expiró sin respuesta")
        if not resultado:
            return "CANCELADO: dijo que no en la confirmación; no se hizo nada."

    fn = _DISPATCH.get(nombre)
    if fn is None:
        return f"ERROR: no existe la herramienta '{nombre}'."
    return await asyncio.to_thread(fn, argumentos, memoria_sistema)


def frase_respaldo(resultado: str) -> str:
    """Lo que se dice si, tras una herramienta, el modelo no escribe nada (falla
    la segunda llamada o se agotan los pasos): el informe en llano."""
    estado, _, detalle = resultado.partition(": ")
    if estado == "HECHO":
        return "…Ya está."
    if estado == "CANCELADO":
        return "Bueno. No hago nada, entonces."
    detalle = detalle.split(". ")[0].rstrip(".")   # solo la primera frase, sin listas
    return detalle[:1].upper() + detalle[1:] + "." if detalle else "…No pude."
