"""webview_comun.py — piezas GTK+WebKit2 compartidas por las ventanas de Rem:
rem_chat.py (avatar, ventana u overlay) y rem_panel.py (panel de control).

Se importa DESPUÉS de que el script fije su entorno (WEBKIT_INSPECTOR_SERVER,
GDK_BACKEND) y, en overlay, después de importar GtkLayerShell — este módulo
importa WebKit2/Gdk al cargarse, y esos dos requisitos tienen que cumplirse
antes de que WebKit2/GDK se inicialicen (ver rem_chat.py).
"""
import os
import sys

import gi
gi.require_version('WebKit2', '4.1')
gi.require_version('Gdk', '3.0')
from gi.repository import WebKit2, Gdk, GLib


LOGS_ANTERIORES = 3   # rem_chat.log.1 (la sesión anterior) ... .3


def rotar_log(ruta_log, guardar=LOGS_ANTERIORES):
    """Guarda el log de la sesión anterior antes de empezar uno nuevo:
    ruta.2 -> ruta.3, ruta.1 -> ruta.2, ruta -> ruta.1. Antes se abría con 'w' y
    se perdía: si Yoru se colgaba y se volvía a abrir, el log del cuelgue (el que
    hace falta para diagnosticarlo) desaparecía. Un log vacío no se guarda.
    Nunca falla: si no se puede rotar, se sigue como antes."""
    try:
        if os.path.getsize(ruta_log) == 0:
            return
    except OSError:
        return
    try:
        for i in range(guardar - 1, 0, -1):
            if os.path.exists(f"{ruta_log}.{i}"):
                os.replace(f"{ruta_log}.{i}", f"{ruta_log}.{i + 1}")
        os.replace(ruta_log, f"{ruta_log}.1")
    except OSError as e:
        print(f"[Log] no se pudo guardar el log anterior ({e})", file=sys.stderr)


def redirigir_salida_a_log(ruta_log):
    """Manda stdout/stderr del proceso a `ruta_log` y devuelve una copia del
    stderr real (la terminal), para los errores fatales posteriores. El log de
    la sesión anterior queda en `ruta_log`.1 (ver rotar_log).

    line_buffering ANTES de cualquier print(): redirigido a un archivo, Python
    pasa a buffer de bloque y un print() podía quedarse sin escribir hasta un
    cierre limpio (no pasa si se mata el proceso, el caso normal).

    os.dup2 sobre los fd reales (1 y 2), no reasignar sys.stdout: WebKit2
    escribe su volcado de consola (set_enable_write_console_messages_to_stdout)
    directo al fd 1 nativo, sin pasar por el objeto sys.stdout de Python."""
    sys.stdout.reconfigure(line_buffering=True)
    sys.stderr.reconfigure(line_buffering=True)
    terminal = os.fdopen(os.dup(sys.stderr.fileno()), 'w', buffering=1)
    rotar_log(ruta_log)
    log_file = open(ruta_log, 'w', buffering=1, encoding='utf-8')
    os.dup2(log_file.fileno(), sys.stdout.fileno())
    os.dup2(log_file.fileno(), sys.stderr.fileno())
    return terminal


_contexto = None


def _contexto_aislado(prefijo):
    """En el entorno aislado de pruebas (REM_DATOS, ver config.DATOS_DIR), un
    WebContext propio con la caché y los datos (localStorage...) de WebKit
    dentro de esa carpeta, compartido por todos los WebView del proceso. Fuera
    de él, None: el contexto por defecto de siempre (~/.cache/<programa>,
    ~/.local/share/<programa>), sin cambios."""
    global _contexto
    from yoru import config
    if not config.ENTORNO_AISLADO:
        return None
    if _contexto is None:
        base = config.ruta_datos("webkit")
        gestor = WebKit2.WebsiteDataManager(
            base_data_directory=os.path.join(base, "datos"),
            base_cache_directory=os.path.join(base, "cache"))
        _contexto = WebKit2.WebContext(website_data_manager=gestor)
        print(f"{prefijo} entorno aislado: datos de WebKit en {base}")
    return _contexto


def crear_webview(transparente=False, prefijo="[Chat]"):
    # Settings y WebsitePolicies armados en objetos APARTE, completos, ANTES de
    # crear el WebView (ver CLAUDE.md, "Regresión repetida de la política de
    # autoplay" — el orden de los set_* sobre un WebView ya creado rompió el
    # autoplay dos veces antes de dar con esto).
    settings = WebKit2.Settings()
    settings.set_enable_webgl(True)
    settings.set_enable_javascript(True)
    try:
        settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.ALWAYS)
    except Exception:
        pass

    # El audio puede empezar a sonar sin que el usuario haya interactuado con
    # la página todavía (primera respuesta de Rem apenas se abre la ventana).
    try:
        settings.set_media_playback_requires_user_gesture(False)
        print(f"{prefijo} media-playback-requires-user-gesture desactivado (autoplay permitido)")
    except Exception as e:
        print(f"{prefijo} set_media_playback_requires_user_gesture no disponible en esta WebKit2 ({e})")

    try:
        settings.set_enable_write_console_messages_to_stdout(True)
        settings.set_enable_developer_extras(True)
        print(f"{prefijo} console.* del frontend -> stdout (log), developer extras habilitados")
    except Exception as e:
        print(f"{prefijo} no se pudo habilitar el volcado de consola ({e})")

    # WebsitePolicies.autoplay = ALLOW: imprescindible, no alcanza con la
    # Settings de arriba (WebKitGTK 2.52 tiene un mecanismo separado y más
    # nuevo que es el que de verdad decide si HTMLMediaElement.play() se
    # rechaza con NotAllowedError — ver CLAUDE.md). Sin esto no hay audio.
    try:
        policies = WebKit2.WebsitePolicies(autoplay=WebKit2.AutoplayPolicy.ALLOW)
        print(f"{prefijo} WebsitePolicies.autoplay = ALLOW")
    except Exception as e:
        policies = None
        print(f"{prefijo} WebsitePolicies no disponible en esta WebKit2 ({e})")

    contexto = _contexto_aislado(prefijo)
    props = {"settings": settings}
    if policies is not None:
        props["website_policies"] = policies
    if contexto is not None:
        props["web_context"] = contexto
    webview = WebKit2.WebView(**props)

    if transparente:
        webview.set_background_color(Gdk.RGBA(0, 0, 0, 0))
    else:
        # Fondo oscuro (no transparente) mientras carga la página, a tono con
        # el suelo synthwave — evita un flash blanco antes de que la página
        # pinte su propio fondo.
        webview.set_background_color(Gdk.RGBA(0.02, 0.0, 0.06, 1.0))
    return webview


def cargar_con_retry(webview, url, prefijo="[Chat]"):
    """Carga con retry exponencial: el Network Process de WebKit2GTK 2.52.5
    puede crashear en el peor momento (ver CLAUDE.md, "crash interno del
    Network Process de WebKit")."""
    intentos = [0]
    MAX_INTENTOS = 10

    def _cargar(_=None):
        intentos[0] += 1
        webview.load_uri(url)
        return False

    def _on_load_failed(wv, load_event, failing_uri, error, *_a):
        if intentos[0] < MAX_INTENTOS:
            espera = min(500 * (2 ** intentos[0]), 5000)
            print(f"{prefijo} Carga fallida (intento {intentos[0]}), reintentando en {espera}ms...")
            GLib.timeout_add(espera, _cargar)
        else:
            print(f"{prefijo} No se pudo cargar {url} tras {MAX_INTENTOS} intentos")
        return False

    webview.connect('load-failed', _on_load_failed)
    GLib.timeout_add(300, _cargar)
