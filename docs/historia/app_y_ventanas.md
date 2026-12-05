# Historia: La aplicación: paquete, servidor, ventanas, overlay, escritorio, panel, preferencias y congelamientos

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## Paquete `yoru/` y lanzadores de la raíz (2026-11-19)
Todo el código de Python vive en `yoru/`, por función; los archivos conservan su nombre:

| Subpaquete | Módulos |
|---|---|
| `yoru/` | `rutas.py` (la raíz del proyecto), `config.py`, `preferencias.py` |
| `yoru/app/` | `rem_chat.py`, `rem_panel.py`, `rem_ptt.py`, `rem_escritorio.py`, `bench_chat.py` (las aplicaciones) |
| `yoru/chat/` | `chat_sesion.py`, `personalidad.py`, `ejemplos_tono.py`, `tokens_contexto.py`, `acciones.py` |
| `yoru/voz/` | `habla.py`, `lipsync.py`, `frases_voz.py` |
| `yoru/stt/`, `yoru/llm/` | los paquetes `stt/` y `llm/` de siempre |
| `yoru/servidor/` | `rem_avatar_server.py`, `modelos_vrm.py` |
| `yoru/escritorio/` | `escritorio.py`, `webview_comun.py` |

- **En la raíz solo hay lanzadores delgados** con los nombres de siempre (`rem_chat.py`, `rem_panel.py`,
  `rem_ptt.py`, `rem_escritorio.py`, `bench_chat.py`, `lipsync.py`): `runpy.run_module("yoru.app.X",
  run_name="__main__")`, **sin `alter_sys`**, para que `sys.argv[0]` siga siendo `rem_chat.py`. De ahí
  saca GTK el nombre del programa: la clase de ventana (`rem_chat.py`, la de las `windowrule`) y las
  carpetas `~/.cache/rem_chat.py` y `~/.local/share/rem_chat.py`. Los binds de Hyprland, `lanzadores/`,
  los `.desktop`, `launch.json` y `tests/entorno_aislado.sh` los siguen llamando igual. Un punto de
  entrada nuevo = un módulo en `yoru/app/` + su lanzador en la raíz.
- **Imports**: siempre desde el paquete y con el mismo nombre local (`from yoru.voz import habla`,
  `from yoru import config`, `from yoru.llm import Message`); nunca `import habla` plano.
  `tests/test_paquete.py` revisa con `ast` TODOS los imports del proyecto, también los de dentro de
  funciones (sin ejecutarlos), y falla con uno roto o plano.
- **Rutas**: la raíz sale SOLO de `yoru/rutas.py` (`RAIZ`, `ruta("models", "vrm")`); `config.BASE_DIR`
  es un alias. Ningún módulo de `yoru/` calcula la raíz desde su `__file__` (el test lo comprueba) ni
  depende del directorio de trabajo. Los datos de ejecución siguen yendo por `config.ruta_datos()`.
- CLIs sin lanzador: `venv/bin/python -m yoru.chat.tokens_contexto`.

## Arquitectura de concurrencia

```
rem_chat.py — hilo principal (Gtk.main())
├── habla.precargar_tts (daemon thread, inicio) — carga + calienta la voz Piper en background
├── WebView (WebKit2)                    — web/rem_avatar.html?modo=ventana
└── rem_avatar_server.iniciar_servidor_avatar():
      ├── AvatarHTTP (daemon thread)     — sirve archivos en :18765
      └── AvatarWS   (daemon thread)     — asyncio loop, WebSocket bidireccional en :18766
            ├── _procesar_mensaje_chat() — turno de LLM (create_task), emite chat_delta/done
            └── _chat_worker_habla_task  — cola de voz del panel (Piper→enviar_audio)
```

## Seguridad de acciones del sistema
Lo que queda en el árbol es lo que usan las tools de `yoru/chat/acciones.py` (ver "Acciones del sistema en
rem_chat" más abajo); el ejecutor completo del viejo `Rem.py` (`ejecutar_comando` con whitelist y
`_args_permitidos()`, `_git_permitido()`/`_systemctl_permitido()`, mover/copiar/eliminar con
`_mover_a_papelera()`, `descargar_archivo()` saneado, el diálogo `confirmar_accion()`) **se eliminó
con él** — sigue en el historial de git (último commit que lo tiene: 2026-09-22, «feat: portar 4 herramientas del ejecutor de acciones a rem_chat (tool calling nativo)»), con su auditoría.
Si se porta algo de ahí, portar también su validación, no solo la acción.

- `_ruta_segura(ruta, permitir_raiz=False)` (`yoru/chat/acciones.py`): valida que la ruta esté dentro de
  `$HOME`, que no sea `$HOME` completo (salvo `permitir_raiz=True`), que no caiga en dirs del sistema
  (`/etc`, `/root`, ...) ni en la lista negra de subrutas sensibles (`_RUTAS_PROHIBIDAS_HOME`:
  `~/.ssh`, `~/.gnupg`, `~/.config`, `~/.local/share/keyrings`, `~/.mozilla`, y el `.env`/`.git` del
  propio proyecto, calculados desde su ubicación real). `buscar_archivos` la usa con
  `permitir_raiz=True` (solo lectura — `glob.glob`, nunca escribe).
- **`buscar_archivos` filtra también los resultados del `glob.glob()`, no solo la carpeta base**
  (`_filtrar_rutas_seguras()`): `"**"` recursivo encuentra coincidencias dentro de `~/.ssh`/
  `~/.config`/etc. igual si están debajo de la base validada. Como defensa en profundidad,
  `_registrar_archivo_sistema()` (el único lugar que escribe en `memoria_sistema`) rechaza una ruta
  que no pase `_ruta_segura()`, y `_buscar_en_memoria_sistema()` ignora una entrada guardada que no
  pase el chequeo.
  **Además poda el recorrido** (2026-12-05, `_carpeta_buscable`): no entra en carpetas ocultas, ni
  en `node_modules`/`venv`/`__pycache__`/`site-packages`, ni en las protegidas (los archivos ocultos
  sueltos, como `~/.bashrc`, sí se ven). Medido en el HOME real: 252 887 de 295 567 archivos estaban
  en carpetas ocultas; buscar algo que no existe pasó de 7,3 s a 0,23 s.
- `apagar_pc` pasa por confirmación (`TOOLS_QUE_CONFIRMAN`) y no se ofrece en overlay
  (`TOOLS_EXCLUIDAS_OVERLAY`): ahí no hay forma de confirmar.
- CORS restringido a `localhost` en `yoru/servidor/rem_avatar_server.py`.
- **El HTTP solo sirve lo que piden las páginas** (2026-12-05): `PREFIJOS_SERVIDOS` (`web/`,
  `vendor/`, `models/vrm/`, `models/live2d/`, `Animaciones/`, `tmp_audio/`) y
  `frases_escritorio.json`; lo demás da 404 (sin listados de carpetas ni rutas con una parte
  que empiece por punto). Antes servía todo `BASE_DIR`: `/.env` (la API key), preferencias,
  memoria, logs y `.git` daban 200. Y solo atiende peticiones con `Host` localhost/127.0.0.1 y
  nuestro puerto (403 si no): sin eso, una página web con DNS rebinding los leía. Un recurso
  nuevo que cargue una página fuera de esos prefijos hay que añadirlo ahí.
  `tests/test_servidor_http.py`. Verificado con Firefox sin ventana contra el servidor aislado
  (Live2D, 3D, chat y panel): ninguna petición legítima rechazada.
- **El WS valida el `Origin`** (`WS_ORIGENES_PERMITIDOS`, vía `websockets.serve(origins=...)`): un
  WebSocket no tiene CORS, así que sin esto cualquier página abierta en el navegador podía conectarse
  a `ws://localhost:18766` y mandar `chat_message` (que dispara tools). Solo se aceptan
  `http://localhost:18765`/`http://127.0.0.1:18765` (las páginas servidas por nuestro HTTP) y la
  ausencia de `Origin` (clientes Python: `bench_chat.py`, `rem_ptt.py`). Lo demás recibe un 403 en
  el handshake (queda un traceback `InvalidOrigin` de `websockets` en el log, a propósito visible).
  Verificado: los 3 aceptados conectan; `https://evil.example`, `http://localhost:8080`, `null` y
  `http://localhost:18765.evil.example` dan 403; la ventana real y `rem_ptt.py` siguen funcionando.
  No protege de un proceso local (puede falsificar la cabecera), que ya tiene el acceso del usuario.

Si en el futuro se agrega una tool que reciba una ruta del modelo, o que devuelva una lista de rutas
encontradas, ese es el lugar a revisar: pasarla (o filtrarla) por `_ruta_segura()` antes de usarla o
devolverla.

**`memoria_sistema.json` ya no se trackea en git** (`git rm --cached`, el `.gitignore` ya tenía
`memoria_*.json` pero no aplica retroactivamente a un archivo agregado antes de esa regla) — el
archivo local sigue existiendo y la app lo sigue leyendo/escribiendo igual, solo que sus cambios ya
no terminan en el historial del repo público. Se verificó todo el historial de git: el archivo
estuvo vacío en su único commit, así que no hizo falta reescribir historia. Se aprovechó para sacar
la clave `"programas"` del JSON, que no existe en el schema que lee `personalidad.cargar_memoria_sistema()`
(solo `archivos`/`carpetas`) — residuo de un formato viejo.

## Puntos de entrada

```bash
venv/bin/python rem_chat.py                    # LA APLICACIÓN — el último modo usado (lanzador «Yoru»; la 1.ª vez, escritorio)
venv/bin/python rem_chat.py --modo ventana     # LA APLICACIÓN — ventana con avatar + panel de chat
venv/bin/python rem_chat.py --modo escritorio  # LA APLICACIÓN — avatar arrastrable + chat aparte (ver "Modo escritorio")
venv/bin/python rem_chat.py --modo overlay     # alias: escritorio fijado en la esquina (ver "Lanzador Yoru y escritorio fijado")
venv/bin/python bench_chat.py                  # REPL de depuración (ver abajo)
venv/bin/python rem_panel.py                   # panel de control (con Rem ya abierto)
```

- **`rem_chat.py`** es la aplicación: llama a `rem_avatar_server.iniciar_servidor_avatar(permitir_reuso=False)`
  (levanta HTTP `:18765` + WS `:18766`) y abre UNA presentación — `--modo ventana` o `--modo overlay`
  (default: `config.toml` -> `[app].modo`), nunca las dos a la vez. A diferencia de `bench_chat.py`,
  si los puertos ya están ocupados **no** los reusa: sale con un error claro (`ServidorOcupadoError`)
  en vez de abrir una segunda presentación pegada a un servidor ajeno — ver "Modo overlay" más abajo,
  "Instancia única".
- **`bench_chat.py`** se adapta a si ya hay un servidor:
  - **modo cliente** (hay servidor): se conecta como cliente WebSocket y manda `state`/`chat`/`modo`/
    `voz`/`reset` por ahí. El servidor los procesa y la ventana los ve. El turno de LLM lo corre el
    servidor (llegan `chat_delta`/`chat_done` de vuelta y se imprimen).
  - **modo standalone** (no hay servidor): lo levanta él mismo y corre autocontenido (turno de LLM
    en proceso, worker de voz propio) — como antes.
  - **nunca falla en silencio**: si un `state` no tiene a quién llegar (avatar cerrado), lo dice en
    consola; en modo cliente, si la conexión WS se cae lo dice también. En el servidor,
    `enviar_estado()`/`_broadcast_ws()` devuelven el nº de clientes y logean un aviso (con
    antirrebote) cuando es 0.

**El intérprete correcto es siempre `venv/bin/python` (Python 3.13, con piper/faster-whisper/PyGObject
instalados) — nunca el `python`/`python3` del sistema.** Esto incluye a `rem_chat.py`: el `python3`
del sistema no tiene ningún rol especial en el proyecto (ver "El venv sí puede tener GTK" más abajo)
— PyGObject/pycairo están en `requirements.txt` igual que el resto.

## Layer surface acotada (histórico — de `rem_overlay.py`, el archivo eliminado)
Cuando existía `rem_overlay.py` (proceso aparte, eliminado — ver "Ventana de escritorio" más
arriba), su layer surface se anclaba solo a `RIGHT`+`BOTTOM` con tamaño fijo (no a los 4 bordes)
para no estirar un canvas WebGL transparente del tamaño del monitor entero renderizando a 60fps
sobre todo el escritorio. Eso trajo dos regresiones que se arreglaron en su momento (click-through
que no sobrevivía a la reasignación de superficie; `_ajustarAnclasPorAspect()` colapsando `anchorX`
a 0,5 en superficies verticales). El primer bug (click-through que no sobrevive a la reasignación
de superficie) SÍ reapareció, con otra forma, en el modo overlay nuevo (ver "Modo overlay:
click-through y la caja de texto" más abajo — ahí se documenta el fix real, `queue_draw()` tras
`input_shape_combine_region()`). `_ajustarAnclasPorAspect()` en sí no volvió: el modo overlay nuevo
no tiene ancho/alto por modo que colapsar, solo el encuadre de medio cuerpo de `CONFIG.overlay`.

## Conflicto de puertos: un solo servidor entre varios procesos
`rem_avatar_server.iniciar_servidor_avatar()` levanta HTTP (`:18765`) + WS (`:18766`) **o** detecta
que ya están corriendo (`_puerto_activo("127.0.0.1", 18765)`) y los reusa — no intenta un bind nuevo
que competiría por el puerto. Lo llaman `rem_chat.py` (siempre) y `bench_chat.py` en modo standalone.
`bench_chat.py` en modo cliente ni siquiera lo llama: se conecta como cliente WS al servidor que ya
esté.

**Bug latente que quedó arreglado en el camino**: `_iniciar_ws()` llamaba a `_ws_ready.set()`
**antes** de `websockets.serve(...)`. Si el puerto `:18766` ya estaba ocupado, `serve()` lanzaba
dentro del hilo daemon `AvatarWS` — que muere en silencio — pero `_ws_ready` ya estaba en `True`, así
que el llamador creía que el WS de ESTE proceso había levantado cuando no. Ahora `_ws_ready.set()` va
**después** del `serve()` exitoso; si falla, la excepción queda en `_ws_bind_error` y `_ws_ready` sin
activar. Y `iniciar_servidor_avatar()` chequea `_puerto_activo()` antes de siquiera intentar el bind,
así que en la práctica ese camino casi no se toca.

## Crash interno del Network Process de WebKit
Reportado como "la ventana del avatar a veces no aparece". En `rem_chat.log` aparece:

```
CONSOLE NETWORK ERROR WebSocket connection to 'ws://localhost:18766/' failed: WebSocket network error: Network process crashed.
ERROR: WebKit encountered an internal error. This is a WebKit bug.
.../WebKit/WebProcess/Network/WebLoaderStrategy.cpp(640) : void WebKit::WebLoaderStrategy::internallyFailedLoadTimerFired()
[native code]: CONSOLE WARN [WS] Error de conexión: error
.../GLTFLoader.mjs:2:3766: CONSOLE ERROR [VRM] error: TypeError: Load failed
```

El **proceso de red de WebKit2GTK 2.52.5 se cae** (el propio mensaje de WebKit dice "this is a
WebKit bug", no algo que dispare el código de Rem) justo mientras la página tiene dos fetches en
vuelo: el WebSocket y el `fetch()` del glTF/VRM. El WebSocket se reconecta solo un instante después
(se ve `[WS] conectado` de nuevo en la misma corrida, y el audio sigue funcionando bien el resto de
la sesión) — pero la carga del VRM **no tiene ningún reintento**, así que si el crash pega justo en
esa ventana, el avatar queda invisible por el resto de la sesión aunque el resto del pipeline
(audio, lipsync, WS) siga andando con normalidad. Esto explica el síntoma reportado sin ser el
mismo bug que la sección anterior.

**Reproducido de forma consistente** en su momento (dos corridas limpias seguidas). Se revisó lo
obvio (procesos WebKit colgados, disco, RAM, `journalctl`/`dmesg`) sin causa de recursos. Posible
correlación con la sesión de Hyprland degradada tras uso intensivo — no confirmado. La causa raíz es
un bug interno de WebKit; si vuelve a pasar, lo primero a probar es reiniciar la sesión de Hyprland.

### Arreglo: reintento con espera exponencial en la carga del VRM
La causa raíz sigue siendo un bug de WebKit, pero que el avatar quede invisible el resto de la
sesión por un crash transitorio sí era evitable — igual que el WebSocket ya se reconecta solo.
`_cargarVRM(intento)` en `web/rem_avatar.html` envuelve el `loader.load()` original: si el callback de
error dispara, loguea `[VRM] error (intento N/5): ...` y reintenta con `setTimeout` tras
`min(500 * 2**intento, 5000)` ms (mismo patrón que el retry de `load-failed` del WebView en
`rem_chat.py`); al agotar los 5 intentos se rinde en vez de reintentar para siempre.

**Verificado en vivo, tres escenarios** (cache de WebKit limpiada entre corridas en
`~/.cache/rem_chat.py/WebKitCache` para no servir una copia vieja de `web/rem_avatar.html` — la cache en
disco de WebKit2GTK persiste entre lanzamientos y puede enmascarar cambios recién hechos):
1. Carga normal (sin fallas): sin regresión, el avatar carga igual que antes.
2. Falla transitoria real (se renombró `rem.vrm` para forzar un 404, y se restauró a los ~5s,
   a mitad de la secuencia de reintentos): intento 1 falla y loguea "reintentando en 1000ms...";
   para cuando dispara el reintento el archivo ya está de vuelta, y la carga siguiente
   **se completa con éxito** (`[VRM] OK | expressions: ...`) — el escenario real que motivó el
   pedido.
3. Falla persistente (archivo ausente durante toda la ventana de prueba): se ven los 5 intentos
   con backoff creciente (1000, 2000, 4000, 5000, y el quinto ya sin más espera) y el mensaje final
   de rendición — confirma que no reintenta indefinidamente.

## Ventana de escritorio (`rem_chat.py`)
`rem_chat.py` es GTK3 + WebKit2 y tiene DOS presentaciones (`--modo ventana|overlay`, nunca las dos
a la vez — ver "Modo overlay" más abajo para el segundo). En modo ventana: ventana normal decorada,
opaca, con foco de teclado, título "Rem", 1100×620 redimensionable. Levanta el servidor del avatar
(`rem_avatar_server.iniciar_servidor_avatar(permitir_reuso=False)`) y carga
`web/rem_avatar.html?modo=ventana` en el WebView. **Es la aplicación** en los dos modos — un solo
proceso, un solo servidor, mismo pipeline de voz y LLM.

**Historia: el overlay se eliminó y después volvió.** `rem_overlay.py` (layer surface
click-through con `gtk-layer-shell`, proceso APARTE lanzado por `rem_avatar_server._lanzar_overlay()`)
se eliminó por completo en su momento — la ventana decorada lo sustituyó. El modo overlay actual
**no es una resurrección de ese archivo**: es `--modo overlay` DENTRO de `rem_chat.py` (mismo
proceso que la ventana, mismo servidor), reconstruido desde cero reusando lo que `rem_overlay.py`
ya tenía bien resuelto (recuperado del historial de git: `WebsitePolicies(autoplay=ALLOW)`, el
volcado de consola con `os.dup2`, el inspector remoto, el retry exponencial de carga) — ver "Modo
overlay" más abajo para el diseño nuevo (click-through parcial con una caja de texto interactiva,
algo que `rem_overlay.py` nunca tuvo, y push-to-talk).

**El venv sí puede tener GTK.** `pygobject`/`pycairo` se compilan en el venv sin problema
contra las libs GTK3/WebKit2GTK-4.1 ya instaladas en el sistema (Arch no separa paquetes `-dev`).
`pygobject`/`pycairo` están en `requirements.txt`. El `python3` del sistema no tiene ningún rol
especial en el proyecto.

**Log propio (`rem_chat.log`) — `os.dup2`, no `sys.stdout = archivo`.** WebKit2 escribe su volcado
de consola (`set_enable_write_console_messages_to_stdout`) directo al file descriptor 1 nativo del
proceso, sin pasar por el objeto `sys.stdout` de Python — reasignar solo ese objeto captura los
`print()` propios pero deja afuera justo el volcado de consola. Se arregla con
`os.dup2(log_file.fileno(), sys.stdout.fileno())` (y stderr), y `reconfigure(line_buffering=True)`
antes, para que cada línea llegue al toque. Los `print()` de arranque (dónde quedó el log, el
inspector) salen ANTES del `os.dup2`, a la terminal real.
**Las 3 sesiones anteriores se guardan** (2026-12-05, `webview_comun.rotar_log`): al abrir, el log
pasa a `.1`, el `.1` a `.2` y el `.2` a `.3` (también `rem_panel.log`; `*.log.[0-9]` en
`.gitignore`). Antes se abría con `'w'` y, si Yoru se colgaba y se volvía a abrir, se perdía justo
el log del cuelgue: **para diagnosticar un cuelgue, mirar `rem_chat.log.1`**. `tests/test_logs.py`.

**Caché HTTP**: el servidor manda `Cache-Control: no-cache` en todo (`_LocalHandler.end_headers`).
Antes solo mandaba `Last-Modified` y WebKit cacheaba por heurística en su caché en disco
(`~/.cache/rem_chat.py/WebKitCache`, sobrevive entre arranques): tras editar `web/rem_avatar.html` la
ventana seguía sirviendo la versión vieja (pasó al conectar el catálogo de animaciones). Con
`no-cache` revalida siempre y un archivo sin cambios vuelve como 304, sin bajarse. Una entrada ya
cacheada SIN esa cabecera no se revalida hasta caducar: si vuelve a pasar con una caché vieja, vaciar
esa carpeta una vez.

**Inspector remoto**: `WEBKIT_INSPECTOR_SERVER=127.0.0.1:9222` (fijado antes de que WebKit2 se
inicialice) — abrir `http://127.0.0.1:9222` en un navegador normal para DevTools.

**Tiling de Hyprland ignora `set_default_size()`** — no es un bug de `rem_chat.py`, es la política
por defecto de un WM tiling: sin una `windowrulev2` para floatear la clase `rem_chat.py`, Hyprland
igual tiling-ea la ventana al tile que le toque en vez de respetar 1100×620. La escena ya lo tolera
bien (el listener de `resize` recalcula el encuadre solo, probado en vivo con la ventana en
~1808×1018), pero si se quiere el tamaño real pedido hace falta algo como
`windowrulev2 = float, class:^(rem_chat.py)$` en la config de Hyprland — eso es decisión/config del
usuario, no algo para forzar desde el código Python.

## Modo overlay: arranque, superficie y exclusión mutua con el modo ventana

> **Histórico (2026-11-10)**: el modo overlay ya no existe aparte: es el escritorio fijado en la
> esquina y `--modo overlay` es su alias (ver "Lanzador Yoru y escritorio fijado"). `_crear_overlay`
> y `_EntradaOverlay` se borraron de `rem_chat.py`; lo medido aquí (teclado dinámico, `queue_draw()`
> tras la región, instancia única) se trasladó a `yoru/escritorio/escritorio.py` o sigue valiendo.

`rem_chat.py --modo overlay` (o `config.toml` -> `[app].modo = "overlay"`) abre, en el MISMO
proceso y con el MISMO servidor que el modo ventana, una layer surface (`gtk-layer-shell`)
transparente anclada IZQUIERDA+ABAJO, tamaño configurable en `config.toml` -> `[overlay]`
(`ancho`/`alto`/`margen_izquierdo`/`margen_inferior`/`capa`/`zona_exclusiva`, default 420×600,
capa `top`). El avatar se ve de medio cuerpo (cadera hacia arriba) sobre el escritorio, con una
caja de texto discreta abajo. Nunca los dos modos a la vez — ver "Instancia única" más abajo.

`GDK_BACKEND=wayland` se fuerza en el proceso ANTES de que GDK se inicialice, solo en modo overlay
(en modo ventana no hace falta y no se toca): `gtk-layer-shell` aborta si GDK arrancó con XWayland,
y `GtkLayerShell` se importa ANTES que `Gtk`/`WebKit2`/`Gdk` (exige enlazarse antes que
`libwayland-client`) — mismo orden que ya usaba `rem_overlay.py` (ver "Ventana de escritorio" más
arriba). Si el paquete de sistema `gtk-layer-shell` no está instalado, `rem_chat.py --modo overlay`
sale con un mensaje claro (`sudo pacman -S gtk-layer-shell`) en vez de un `ImportError` críptico.

**Instancia única — `ServidorOcupadoError`.** `iniciar_servidor_avatar()` ahora toma
`permitir_reuso: bool` (default `True`, sin cambios para `bench_chat.py`, que
sigue reusando un servidor ya levantado sin competir por el puerto). `rem_chat.py` llama con
`permitir_reuso=False`: si los puertos `:18765`/`:18766` ya están ocupados (otra instancia de
`rem_chat.py`, en cualquier modo), sale con un error claro a la terminal Y al log (código 1) en vez
de abrir una segunda presentación pegada al servidor de la primera — el chequeo va ANTES de abrir
`rem_chat.log` con `'w'`, que si no truncaría el log de la instancia que sigue viva.
`_comprobar_instancia_unica()` además nombra el proceso que tiene el puerto (`ss -ltnp`) para que
el mensaje sea accionable, no solo "ocupado". Verificado en vivo: con una instancia corriendo (en
cualquier modo), lanzar una segunda en cualquier modo sale con `exit=1` y el mensaje nombra el pid
real; el log de la primera instancia queda intacto (no se pisa).

**Bind HTTP también robusto ahora, con el mismo patrón que el WS.** `_iniciar_http()` tenía el
mismo bug que `_iniciar_ws()` ya tenía arreglado (ver "Conflicto de puertos" más arriba): si el
bind fallaba (carrera entre el chequeo de `_puerto_activo()` y el bind real), el hilo daemon moría
en silencio y el llamador creía que había levantado. Ahora usa el mismo mecanismo
(`_http_ready`/`_http_bind_error`) que `_ws_ready`/`_ws_bind_error`.

## Modo overlay: click-through y la caja de texto (la región interactiva la mide la PÁGINA)

> **Histórico (2026-11-10)**: fijado en la esquina, la región es la del escritorio (cuerpo + caja +
> botones + menú, por el WebSocket, no por `messageHandlers`) y el teclado lo lleva `yoru/escritorio/escritorio.py`
> (`_actualizar_teclado`). La lección del teclado (ON_DEMAND fijo secuestra el teclado) sigue valiendo.

El overlay es click-through en TODA la superficie salvo el rectángulo de la caja de texto — pero,
a diferencia de un overlay estático, ese rectángulo se mueve (la caja puede reposicionarse/cambiar
de tamaño con un resize de la ventana o un cambio de CSS) y solo la PÁGINA sabe dónde está de
verdad. `rem_chat.py` no adivina la geometría: `crearOverlayUI()` en `web/rem_avatar.html` mide la caja
con `getBoundingClientRect()` (vía un `ResizeObserver` + al arrancar) y se lo manda a Python por un
`WebKitUserContentManager` script message handler llamado `"rem"`
(`window.webkit.messageHandlers.rem.postMessage(JSON.stringify({tipo:'region', x,y,w,h}))`) — el
mismo canal que ya usa `bench_chat.py`/el panel para nada relacionado, registrado aparte para esto.
`_EntradaOverlay.on_mensaje()` en `rem_chat.py` recibe ese mensaje y llama a
`gdk_win.input_shape_combine_region()` con esa región exacta (o una región VACÍA — todo
click-through — mientras la página todavía no reportó nada: mejor una caja inalcanzable unos
segundos que una superficie de 420×600 que se traga los clics del escritorio desde el frame cero).

**Bug real encontrado y arreglado: la región nueva no se aplicaba sin forzar un redibujado.**
`input_shape_combine_region()` por sí solo no bastaba — confirmado en vivo con
`wlr-virtual-pointer` contra un Hyprland anidado (ver "Verificación en vivo" más abajo): el
puntero seguía cayendo en la ventana de abajo incluso sobre la caja. La causa: GDK/Wayland aplica
la input region recién en el PRÓXIMO commit del toplevel, y el contenido lo pinta el WebView (su
propio commit) — sin forzar un `queue_draw()` del toplevel después de
`input_shape_combine_region()`, la región nueva podía quedar sin comitear indefinidamente. Se
arregló agregando `self.win.queue_draw()` justo después — mismo síntoma, otra forma, del bug
documentado en "Layer surface acotada" más arriba (`rem_overlay.py` lo resolvía reaplicando la
región en más eventos, no forzando el redibujado; acá alcanzó con esto).

**`WebKit2.Settings` en `_crear_webview()` es ahora compartido entre los dos modos** (antes vivía
solo en `main()` de la ventana) — la única diferencia por modo es `transparente` (color de fondo
`RGBA(0,0,0,0)` en overlay vs. el violeta oscuro opaco de siempre en ventana). Todo lo demás
(WebGL, `WebsitePolicies(autoplay=ALLOW)`, volcado de consola, developer extras) es idéntico.

**Teclado: `ON_DEMAND` fijo secuestraba el foco — se hizo dinámico.** Medido en vivo en Hyprland
(que sigue el puntero, `follow_mouse`): con `GtkLayerShell.KeyboardMode.ON_DEMAND` fijado una vez
al crear la layer surface, bastaba con que el puntero PASARA por encima de la caja (sin clic) para
que la superficie tomara el foco de teclado — y lo CONSERVABA al alejarse, hasta que otra ventana
se enfocara a la fuerza, dejando el resto del escritorio sin poder escribir. `_EntradaOverlay`
alterna el modo en runtime: `NONE` por defecto, `ON_DEMAND` solo mientras el puntero está sobre la
caja (`enter-notify-event`/`leave-notify-event` de GTK, filtrando `Gdk.NotifyType.INFERIOR` para no
contar cruces internos con hijos) **o** la caja de texto tiene el foco real dentro de la página (la
página lo avisa con `{tipo:'foco', caja: bool}` por el mismo canal de mensajes, en los eventos
`focus`/`blur` del `<input>`) — así escribir sin soltar el mouse de la caja, o alejar el mouse a
mitad de frase, no corta el foco. Al dejar de cumplirse las dos condiciones, vuelve a `NONE` y
Hyprland le devuelve el teclado a la ventana de antes. `Enter` con texto también suelta el foco
explícitamente (`$input.blur()`) tras enviar, para no quedarse con el teclado secuestrado sin
querer escribir más.

**Verificado en vivo — click-through, foco de teclado, push-to-talk, cambio de modo**: instrumentado
con un cliente C mínimo de `wlr-virtual-pointer-unstable-v1` (mueve/clickea el puntero por protocolo,
sin depender de X11) contra la sesión Wayland REAL (Hyprland) y, para las pruebas de foco de
teclado más invasivas, un Hyprland ANIDADO aparte (otro `WAYLAND_DISPLAY`, otro cursor, aislado de
la sesión real) con dos ventanas `foot` de prueba a los lados:
- Hover sobre CUALQUIER punto de la superficie que NO sea la caja (esquina transparente, el cuerpo
  opaco de Rem) atraviesa a la ventana de abajo — sin eventos en la página, sin captura de
  puntero/teclado.
- Hover sobre la caja SÍ la atraviesa: `mouseenter` en la página, `teclado -> ON_DEMAND` en el log
  de `rem_chat.py`. Al alejarse sin clic, vuelve a `NONE` — la ventana de abajo recupera el
  teclado.
- Clic en la caja: foco real (`focus` de la página, captura confirmada con `ydotool type` escribiendo
  el texto en la caja — capturado en pantalla, ver `ui_*.png` en el historial de la sesión de
  pruebas). Alejar el puntero MIENTRAS se escribe conserva el foco (no cae a `NONE`) gracias al aviso
  `{tipo:'foco'}` — solo se suelta al perder el foco real de la caja (blur, Enter, Escape).
- Cambio de modo ventana <-> overlay en la misma sesión: ambos arrancan, cargan el VRM, hacen su
  encuadre respectivo y hablan sin errores nuevos — solo se puede tener uno a la vez (ver
  "Instancia única" más arriba).

## Modo overlay: encuadre de medio cuerpo

> **Sigue valiendo para el escritorio fijado** (2026-11-10), con `CONFIG.fijo` en vez de
> `CONFIG.overlay` y medido una vez al cargar junto al de cuerpo entero (`aplicarMedidaEncuadre`). Lo
> de "sin clips VRMA" es historia: fijado anima, con los clips que caben (ver "Lanzador Yoru…").

`CONFIG.overlay.encuadre` (en `web/rem_avatar.html`) controla el recorte — medido por huesos, mismo
criterio que el encuadre de cuerpo entero del modo ventana (`medirAlturaHuesos()`, ver "Encuadre
del avatar" más arriba), no por `Box3` (que da la mitad de la altura real en un `SkinnedMesh`, ver
esa misma sección). `medirMedioCuerpo()` mide dos cosas, con `vrm.scene.position.y` puesto en 0
durante la medición (mismo fix que `medirAlturaHuesos()`, para no contaminar el centro con el
offset de una pasada anterior — ver "Bug de encuadre" más arriba):

- **Alto**: el tramo desde el hueso `hips` (menos `bajoCaderaFrac` del tramo cadera-cabeza, para
  bajar el corte un poco por debajo de la cintura) hasta el hueso `head` (más `sobreCabezaFrac`,
  margen para pelo/adornos sin hueso propio) — `ocupaAltoFrac` de esa altura en fracción del alto
  visible de la superficie.
- **Ancho**: la mayor distancia lateral al eje de la cadera entre hombros/brazos/manos (con los
  brazos YA en su pose de reposo — ver más abajo, "sin T-pose"), más `anchoExtraFrac` de margen
  (mangas sueltas/volados del vestido no tienen hueso propio y sobresalen de las manos medidas —
  0,18 no alcanzaba, subido a 0,34 tras verlo recortado en captura real).

`recalcularEncuadre()` calcula la altura visible objetivo por las DOS restricciones (alto y ancho)
y usa la MÁS RESTRICTIVA (`Math.max`): en una superficie vertical angosta (420×600, aspect ~0,7) el
cuerpo con los brazos separados es más ancho que alto — ajustar solo por alto (lo que hacía la
primera versión) cortaba los brazos por los costados, confirmado con captura real antes del fix.
El resto de la fórmula (distancia de cámara, `setViewOffset`, `anchorX`/`anchorY`) es la misma que
el modo ventana — `_anclasEncuadre()` decide qué fracciones usar según `ES_OVERLAY`, sin ramificar
el resto del código de encuadre.

**El corte de cadera se apoya en el borde INFERIOR de la superficie**, no centrado — a diferencia
del modo ventana (donde el centro del cuerpo cae en `anchorY`), acá el sobrante vertical (si
`ocupaAltoFrac` deja margen) queda ARRIBA, transparente, no como un hueco entre Rem y la caja de
texto de abajo (`CONFIG.overlay.encuadre.baseSobreBordeFrac`, 0 por defecto).

**Sin T-pose ni clips VRMA: el cuerpo es 100% procedural, congelado en el estado `idle`.**
`estadoCorporal()` devuelve siempre `'idle'` en modo overlay, sin importar el `estado` real (que
sigue variando y sí afecta cara/mirada) — así los brazos quedan en la pose de reposo de
`CONFIG.brazos` (nunca T-pose ni gesticulando) y nunca se dispara `sincronizarClipConEstado()` (que
retorna de inmediato si `ES_OVERLAY`, sin tocar el mixer — no existe mixer en overlay:
`inicializarAnimacionClips()`/`precargarClips()` no se llaman). `getStatePose()`/`updateLook()` y
el guard de `updateSaccades()` para `thinking` leen `estadoCorporal()` en vez de `estado` crudo, por
la misma razón. `window.dispararClipDebug()` (comando `clip` de `bench_chat.py`/paleta
`/animaciones`) es un no-op explícito en overlay, con log, en vez de fallar contra un mixer que no
existe.

**El VRM nace oculto y solo se muestra tras el primer encuadre real** (`vrm.scene.visible = false`
al cargar, `true` recién en `animate()` tras `medirMedioCuerpo()` + `recalcularEncuadre()`) — sin
esto, el frame o dos entre la carga (T-pose, encuadre provisorio por `Box3` con el recorte de
cuerpo entero) y la primera medición real se verían, sobre un fondo TRANSPARENTE, como un parpadeo
feo de la T-pose mal encuadrada. En modo ventana no hace falta (el fondo synthwave ya tapa ese
instante).

**Sin suelo, sin panel de chat.** `crearSueloSynthwave()` no se llama en overlay (`if (!ES_OVERLAY)
crearSueloSynthwave();`) — sin geometría de piso ni niebla, y el renderer usa `alpha: true` +
`setClearColor(0x000000, 0)` en vez del fondo opaco violeta del modo ventana. `crearPanelChat()`
tampoco se llama; en su lugar, `crearOverlayUI()` monta solo el indicador de estado + la caja
(`<html class="overlay">`, fijada por un `<script>` inline en el `<head>`, ANTES del script
principal, para que el CSS `pointer-events:none`/fondo transparente aplique desde el primer frame
sin esperar al módulo — un frame de fondo oscuro sobre el escritorio real sería un parpadeo
visible).

## Preferencias del panel de control (`yoru/preferencias.py`)

Base del panel de control (ventana GTK+WebKit aparte, en construcción: pestañas Personalidad,
Animaciones, Voz y Modelo — el VRM del avatar, no el LLM). `preferencias.json` (ignorado por git)
guarda solo lo cambiado desde el panel; prioridad `preferencias.json` > `config.toml` > default del
código. `config.toml` sigue siendo la base versionada.

- **Esquema por sección** (`ESQUEMA`): cada clave con su validador y su valor base (leído de
  `config.toml` directo, no por `config.leer_*()`, que ya devuelven el valor efectivo). Hoy: `modelo`
  (`vrm`) y `animaciones` (ver abajo); la sección `voz` (edge-tts) se eliminó con él. Cada pestaña agrega su sección al
  implementarse. **Cada clave se reemplaza entera** en un parche (no hay fusión profunda de
  objetos): quien cambie `porEstado.happy` tiene que mandar el `porEstado` completo.
- **`aplicar(seccion, cambios)`** valida el parche ENTERO antes de tocar nada: una clave desconocida
  o un valor inválido lo rechaza completo (`PreferenciaInvalida`, con mensaje para el usuario).
  `None` borra la preferencia (vuelve a `config.toml`); un valor igual al de `config.toml` tampoco se
  guarda. `vrm` exige ruta relativa a un `.vrm` existente dentro del proyecto (sin `..` ni absolutas).
- **Concurrencia**: la cache del JSON se invalida por mtime (lo puede leer otro proceso, p. ej.
  `bench_chat.py` standalone) y la escritura es atómica (`.tmp` + `os.replace`) bajo un lock. Un JSON
  roto o con valores que ya no validan no tumba la app: se ignora lo inválido con un aviso.
- **Quién aplica**: lo que se lee en cada uso no necesita nada — `config.leer_modelo_avatar()` (en
  `url_avatar()`) ya pasa por acá. Lo que hay que avisar se registra con
  `al_cambiar(seccion, callback)`; corre en un hilo aparte (`asyncio.to_thread` en el servidor) y un
  oyente que falla no deshace lo guardado.
- **Sección `animaciones`**, validada contra `Animaciones/catalogo.json` (cacheado por mtime):
  `categorias` ({cat: bool}), `clips` ({id: bool}), `pesos` ({cat: 0..20}) y `porEstado` ({estado:
  [ids]}, `[]` = sin clip; solo estados que el catálogo ya mapea) son **excepciones** al catálogo
  (base `{}`); `enfriamientoMin` (0..120) e `intervaloReposo` ({minS, maxS}, 1..600, min ≤ max)
  tienen su base en `catalogo.json` → `ajustes`. Un id o categoría fuera del catálogo se rechaza.
  El avatar pide `prefs_get` al conectar y aplica `prefs_estado`/`prefs_actualizadas` de
  `animaciones` en caliente (`aplicarPrefsAnim()`): el siguiente gesto/estado ya los usa, y un clip
  de estado nuevo se precarga. Verificado en vivo: apagar `dance` (115 → 65 activos, solo salen
  idles), `porEstado.happy = [VRMA_02]`, `sad = []` (solo la cara), `enfriamientoMin = 0` (`Shout` dos
  veces seguidas) y el reset (vuelta a 115 y 4–9 s).
- **Protocolo**: `prefs_get`/`prefs_set` → `prefs_estado`/`prefs_actualizadas`/`prefs_error` (ver la
  tabla de "WebSocket bidireccional"). Verificado (cuando existía la sección `voz`) con el servidor real y dos
  clientes WS: un cambio llega a los dos y queda aplicado; 8 parches inválidos (clave desconocida mezclada con
  una válida, rate fuera de rango, voz con basura, `../`, ruta absoluta, `.vrm` inexistente, sección
  desconocida, parche vacío) se rechazan sin tocar el archivo ni difundir nada.

## Panel de control (`rem_panel.py`)

Ventana GTK3+WebKit2 aparte (`Rem — Panel de control`, 900×640), **solo cliente**: no levanta
servidor ni abre puertos. Carga `http://localhost:18765/rem_panel.html` del servidor de `rem_chat.py`
y habla por el WS de siempre con los mensajes `prefs_*` (ver "Preferencias del panel de control").
Se abre desde el menú del clic derecho (Abrir panel, o Ajustes ▸ en escritorio) o con
`lanzadores/rem-panel.sh` (sin entrada en el lanzador desde 2026-11-10; no cierra ni reinicia `rem_chat.py`).

- **Necesita Rem abierto** (ventana u overlay): si el HTTP `:18765` no responde, diálogo de error +
  mensaje a la terminal y sale con 1. Solo se sondea el HTTP: un connect/close crudo al WS deja un
  traceback de handshake fallido (`EOFError`) en `rem_chat.log` — se vio al probar. Si el WS se cae
  después, la página muestra "Sin conexión" y reintenta (backoff 1→8 s); verificado cerrando y
  reabriendo `rem_chat.py` con el panel abierto.
- **Instancia única** por `Gtk.Application` (`dev.rem.panel`): una segunda invocación hace
  `register()` → `get_is_remote()` y sale tras traer al frente la primera, **antes** de abrir
  `rem_panel.log` con `'w'` (si no, lo truncaba — mismo cuidado que `rem_chat.py`).
- **Log** `rem_panel.log` (consola de la página incluida, vía `webview_comun.redirigir_salida_a_log()`)
  e **inspector remoto en `:9223`** (fijo, no `setdefault`: `:9222` es de `rem_chat.py`).
- **`yoru/escritorio/webview_comun.py`**: `crear_webview()`/`cargar_con_retry()`/`redirigir_salida_a_log()` salieron
  de `rem_chat.py` tal cual (mismo orden Settings → WebsitePolicies → WebView). Se importa después de
  fijar el entorno y, en overlay, después de `GtkLayerShell`. Verificado: la ventana sigue con
  `WebsitePolicies.autoplay = ALLOW`, `[WS] conectado` y el VRM cargado.
- **Página** (`web/rem_panel.html`, vanilla, paleta del panel de chat): barra lateral con las pestañas
  (Personalidad, Animaciones, Voz, Modelo; flechas para navegar, la última abierta se recuerda en
  `localStorage`) y estado de conexión. Cada pestaña declara su `seccion` de `preferencias.ESQUEMA`
  (`null` = todavía sin opciones; Voz es `null` desde Piper). Hoy Modelo muestra cada valor efectivo con su origen
  (`panel` / `config.toml`) y **Restablecer** (manda `null`). `aplicarCambio()` manda `prefs_set` con
  un `id` y resuelve/rechaza al volver ese `id` (timeout 5 s); un cambio hecho por OTRO cliente llega
  como `prefs_actualizadas` sin `id` conocido y solo repinta. El resto de mensajes del WS (audio,
  estado, chat) se ignora.
- **Pestaña Animaciones** (`pintarAnimaciones()`): lee `Animaciones/catalogo.json` (de nuevo en cada
  reconexión) y calcula lo efectivo con las mismas reglas que el avatar. Tres tarjetas: **Ritmo**
  (reposo entre gestos mín/máx, enfriamiento), **Emociones** (por estado: fichas con los clips, ×
  para quitar, un `select` agrupado por categoría para agregar, Restablecer; sin clips = "solo la
  cara") y **Gestos de reposo** (por categoría: interruptor, "N de M activos", peso y Ver clips; por
  clip: interruptor, duración, origen —licencia/fuente/URL en el `title`—, avisos medidos en ámbar si
  lo dejan fuera por defecto, horario, "raro", nota y **Probar**, que manda `debug_clip`). Buscador
  por nombre, archivo o autor (despliega las categorías con coincidencias). Una excepción igual al
  valor por defecto no se guarda; apagar/encender una categoría entera borra las excepciones de sus
  clips; "Restablecer todas las animaciones" manda todo a `null`. En overlay (el servidor manda
  `modo` en `prefs_estado`) avisa que ahí no hay clips y deshabilita Probar. Al repintar conserva el
  scroll y el control con foco (`data-foco`). Verificado sin ventanas, con un banco de pruebas en un
  `Gtk.OffscreenWindow` (servidor real + la página, pasos por JS, capturas del render): cada acción
  deja en `preferencias.json` exactamente la excepción esperada, los errores del backend salen en la
  línea de estado y el campo vuelve al valor real, sin scroll horizontal a 420 px.
- El panel se identifica como `panel` (ver "Roles de cliente WS"): no cuenta como destinatario del
  estado/audio, así que con el avatar cerrado el aviso de "no llega a nadie" salta igual.

## Roles de cliente WS

Cada cliente manda `{"tipo": "hola", "rol": ...}` al conectar: `web/rem_avatar.html` → `avatar`,
`web/rem_panel.html` → `panel`, `bench_chat.py` modo cliente → `debug`. `rem_ptt.py` no se identifica
(manda un `ptt_*` y se va). El servidor guarda el rol en `_ws_roles` y lo borra al desconectar; un
rol fuera de `ROLES_WS` se ignora con un aviso.

**Los mensajes se siguen difundiendo a TODOS los clientes**: el rol solo decide quién cuenta como
destinatario para `_avisar_sin_destinatarios()` y para el valor que devuelven `_emitir_ws()`/
`_broadcast_ws()`/`enviar_audio()`. Estado, audio y `debug_clip` cuentan solo `avatar`
(`DESTINO_AVATAR`); los mensajes del chat, `avatar` + `debug` (`DESTINO_CHAT`); `prefs_actualizadas`,
`avatar` + `panel`. `enviar_audio()` devuelve `False` (y no copia el WAV) si no hay ningún avatar,
aunque haya otros clientes. Un cliente sin identificar no cuenta.

Verificado con el servidor real y clientes de cada rol: solo panel → estado 0, audio `False`, chat 0
(con aviso); + un cliente sin identificar o con rol inválido → igual; panel + debug → chat 1; panel +
avatar → estado 1, audio `True`; al desconectar el avatar vuelve a 0 y su rol se borra. Con
`rem_chat.py` real, un `state idle` desde `bench_chat.py` cliente no dejó aviso: la ventana se contó
como avatar.

## Modo escritorio (`--modo escritorio`, etapa 2 de la fase 2)

Lanzador **Yoru** (`lanzadores/rem.sh`; abre el último modo, y si ya está abierto en escritorio lo
vuelve a mostrar por WS o, si no responde, con SIGUSR1, en vez de reiniciar). Dos ventanas en el
mismo proceso que el servidor (`yoru/escritorio/escritorio.py`). Fijado en la esquina (el antiguo overlay), ver
"Lanzador Yoru y escritorio fijado":

- **Avatar**: layer surface `rem_escritorio` (capa/tamaño en `config.toml` → `[escritorio]`, 380×620
  `top` por defecto), transparente, cuerpo entero, con clips y director como la ventana vieja
  (sin suelo ni panel). Teclado siempre `NONE`. La posición (monitor + márgenes) se guarda en
  `escritorio_estado.json` (ignorado por git) al soltar y se recupera al abrir.
- **Chat**: ventana GTK normal con `web/rem_chat_ventana.html`, perezosa (se crea al abrirla por primera
  vez) y que al cerrarse solo se oculta. Hyprland la mete en mosaico; para que respete
  `chat_ancho`/`chat_alto` hace falta una `windowrule` de flotante para su título («Yoru — chat»).

**Arrastre** (Python): el press de GTK guarda el cursor GLOBAL (`j/cursorpos` del socket de Hyprland)
y el agarre; el arrastre arranca cuando se cumplen las dos condiciones, en cualquier orden: la página
avisó `presion` (se pulsó el cuerpo, no un botón ni el menú) y el ratón pasó 6 px. Cada 16 ms:
`cursorpos` → márgenes acotados al área útil del monitor (sin las zonas reservadas; puede salirse un
30 % por los lados, el aire transparente de la superficie) → `posicion(gx, gy)` a la página. Visto en
vivo: con el STT calentándose (CPU a tope) `presion` llegaba después de los movimientos y un arrastre
entero se tomaba como clic; por eso el orden no importa. Un clic sin arrastre llega a la página como
`clic(x, y)`. **Varios monitores**: durante el arrastre la capa no cambia de monitor (eso la recrea y se
perdería el arrastre en curso); al soltar con el cursor en otro monitor pasa a ese (`set_monitor`, el
`Gdk.Monitor` se busca por posición) con el mismo agarre. Probado con una salida headless en el
Hyprland anidado; no con dos monitores físicos. Fuera de Hyprland no hay arrastre (aviso en el log).

**Página** (`web/avatar/escritorio_ui.js` + `escritorio.css`):
- *Inclinación*: muelle amortiguado (~0,45 del crítico, `CONFIG.escritorio.inclinacion`) hacia
  `-vx·k` / `-vy·k`; rota la escena alrededor del punto agarrado (cuelga del cursor) y se aplica
  antes de `vrm.update()`, así pelo y falda reaccionan. Cara de sorpresa mientras se arrastra. **La
  velocidad la calcula `yoru/escritorio/escritorio.py`** (filtro de 60 ms con sus marcas de tiempo) y la manda en
  `posicion(gx, gy, vx, vy)`: calculada en la página, con las llamadas llegando a ráfagas, daba picos
  y ceros, y en la sesión real de Esteban la inclinación no se notaba (además la ganancia era la
  mitad: 300 px/s daban ~7°; ahora ~18°). Al soltar se loguea la inclinación máxima.
- *Colgada* (`_actualizarColgada`, `CONFIG.escritorio.colgada`): mientras se arrastra, piernas
  colgando con un péndulo propio que se queda atrás del movimiento (signo medido en vivo), pataleo,
  pies en punta y brazos abiertos agitándose; se mezcla encima del clip/procedural con fundido de
  0,25 s y vuelve en 0,6 s. Procedural porque ningún clip sirvió: `@KA_Sit_SwingingLegs` y
  `@KA_Sit_WithBothLegsUp` de frente se leen como sentada (la falda atraviesa los muslos) y
  `@KA_Swimming_Idle` casi no se distingue de estar de pie (vistos en capturas).
- *Mirada al cursor* (`CONFIG.escritorio.mirarCursor`): `yoru/escritorio/escritorio.py` manda `cursor(x, y)` (px de
  superficie, de `cursorpos` a 10 Hz, solo si cambia); se suma a la base de la mirada en
  `_miradaBase()` (ojos con `peso` 0,6, cabeza con `CONFIG.mirada.cabezaFraccion`, ~5-9°) y vuelve al
  frente tras `volverTrasS` (4 s) sin mover el ratón. Los signos de yaw/pitch se le preguntan a
  `vrm.lookAt` una vez por modelo (con Neru: yaw +1, pitch −1; el pitch supuesto estaba al revés).
- *Región de clic*: cajas alrededor de los huesos proyectados (torso, brazos, piernas, cabeza) +
  botones y menú si se ven, cada 90 ms y solo si cambió (cuantizado a 3 px). Sigue al cuerpo en los
  clips y al inclinarse. El pelo largo y las puntas de la falda quedan fuera (atraviesan).
- *Clics*: cara breve + vaivén; 3+ en 4 s, molesta; 5+, enojada (`recibirEmocion('angry')`, su clip
  con enfriamiento) y 7 s sin reaccionar. Sin doble clic (retrasaría todas las reacciones).
- *Frases con voz*: los textos fijos están en `frases_escritorio.json` (versionado). `yoru/voz/frases_voz.py`
  los sintetiza con Piper al arrancar (19 frases en ~5 s) en `cache_frases/` (ignorado por git: WAV +
  timeline; la clave es el texto tal como lo lee la voz, tras `_para_voz`, y la identidad del modelo
  Piper, así que cambiar una frase o la voz la regenera; las que sobran se borran). La página manda
  `decir_frase` y el servidor la dice con `enviar_audio` solo si la voz está activa, no hay turno ni
  voz en cola ni audio sonando, y el micrófono está cerrado (`_motivo_no_decir_frase`); si no, queda
  en la burbuja. Una reacción nunca corta una respuesta. Las frases sin letras («…») no se dicen.
- *Botones* al pasar el ratón (chat, menú, ocultar) a la derecha de la cabeza; *menú* del clic
  derecho: chat, bailar, voz, modelo (lista), panel de control, ocultar, salir. *Burbuja* sobre la
  cabeza: reacciones, «Te escucho…» con el push-to-talk, «…» pensando, lo transcrito.

**Mensajes página → Python por el WebSocket, no por `messageHandlers`**: `{tipo:'escritorio',
datos:{...}}` → `rem_avatar_server.establecer_oyente_escritorio()` → `GLib.idle_add`. Con el script
message handler (como el overlay) la app se colgaba al rato: Hyprland mostraba «no responde» y SIGTERM
no la cerraba. Con gdb (la app lanzada como hijo; `ptrace` a un proceso ajeno no está permitido): el
hilo principal esperando para siempre en `JSC::Heap::acquireAccessSlow`, con todos los hilos de
Python ociosos. Cada mensaje crea `JSCValue` en Python y la región se manda cada ~90 ms. Con el
WebSocket, 12 arrastres + 16 clics + 7 turnos con voz sin cuelgue y SIGTERM cierra en 0,3 s. El
overlay sigue usando el handler (pocos mensajes); si algún día se cuelga, es lo mismo.
`kill -USR2 <pid>` vuelca las pilas de Python al log (`faulthandler`).

**Chat aparte** (`web/avatar/chat_remoto.js`): rol WS `chat` (cuenta en `DESTINO_CHAT`). Al conectar el
servidor le manda `modo_actual`, `voz_actual` y la confirmación en curso si la hay
(`_saludar_chat`). Lo que vive en la página del avatar se pide por el servidor:
`al_avatar {cmd:{que: estado_get|baile|clip}}` → `cmd_avatar` a los avatares, y
`del_avatar {info:{que: estado|sistema|modelo_cargado|baile|clip_lanzado}}` → `info_avatar` a los
chats. `panel_chat.js` ya no toca globales del avatar: recibe un anfitrión (`anfitrionChat()`,
`chat_local.js` en la página del avatar, `chat_remoto.js` en la de chat); el CSS del panel pasó a
`web/avatar/panel_chat.css`. `voz_actual` se difunde al cambiar (el menú del avatar y el chat la pintan).
`apagar_pc` sí se ofrece: al pedir confirmación el avatar abre el chat, que la recibe al conectar.

**Ocultar sin desmapear**: «Ocultar» deja la capa mapeada, vacía la región de clic y pausa el dibujo
(`_renderPausado`). Antes la desmapeaba y el lanzador mandaba SIGUSR1 para volver a mostrarla: en la
sesión real de Esteban no reaparecía. Mostrar/ocultar/alternar: `rem_escritorio.py
mostrar|ocultar|alternar` (por WebSocket); el lanzador lo usa si ya hay una instancia en modo
escritorio (SIGUSR1 queda de respaldo).
**Oculta, el bucle se para** (2026-12-05): en 3D `bucle.js` deja de pedir frames con
`_renderPausado` y `motor.pausarDibujo(false)` lo reanuda (`reanudarBucle`), como el `ticker.stop()`
del Live2D; antes solo dejaba de dibujar y la animación entera seguía calculándose. Medido en el
anidado (CPU del `WebKitWebProcess`): 3D 55-63 % visible → 0,2-0,3 % oculta; Live2D 47-50 % → 3 %.
Mientras está oculta, `vigilancia.js` manda el latido a Python desde su temporizador y no avisa
«sin frames» (antes, un aviso cada 3 s en el log); al volver la cuenta de fps empieza de cero.

**Hyprland (líneas para `hyprland.conf`, no se editan desde aquí)**: el chat flotante, sin borde y
centrado en el monitor del avatar (`yoru/escritorio/escritorio.py` enfoca ese monitor antes de mapear la ventana;
verificado con dos salidas en el anidado, 0.56.2), y un atajo para mostrar/ocultar:

```
windowrule = float true, match:class rem_chat\.py, match:title .+ — chat
windowrule = size 440 640, match:class rem_chat\.py, match:title .+ — chat
windowrule = center true, match:class rem_chat\.py, match:title .+ — chat
windowrule = border_size 0, match:class rem_chat\.py, match:title .+ — chat
bind = SUPER, Y, exec, /mnt/extra/rem/Rem/venv/bin/python /mnt/extra/rem/Rem/rem_escritorio.py alternar
```

**Blur opcional para el tema Cristal** (líneas para `hyprland.conf`; sintaxis validada con
`hyprctl keyword` en 0.56.2, efecto no visto: el anidado tiene fondo liso). `ignore_alpha` hace que
solo se desenfoque detrás de lo opaco (menú, botones, burbuja, el cuerpo), no toda la superficie:

```
layerrule = blur true, match:namespace rem_escritorio
layerrule = ignore_alpha 0.3, match:namespace rem_escritorio
```

**Verificado** (Hyprland anidado, 2026-11-05): transparencia y click-through fuera del cuerpo;
arrastre con posición final exacta (+520/−120 px); inclinación en ráfaga de capturas; botones,
menú, reacciones y enfado; chat en Eco e IA con streaming, `/animaciones` y `/bailar` reenviados,
confirmación de `apagar_pc` (contestada «No» por WS, los botones Sí/No están a 27 px); ocultar +
SIGUSR1; cambio a un segundo monitor; ventana y overlay sin regresiones. **VRAM con Ollama
cargado: 3572 MiB de 4096** (3562 `llama-server`; el avatar y el chat, 0 en la NVIDIA).


## Panel de control: pestañas nuevas y temas (etapa 4 de la fase 2)

**Pestañas** (`PESTANAS` en `web/rem_panel.html`; cada una declara las `secciones` de preferencias que
espera). Antes había cuatro —Personalidad, Animaciones, Voz y Modelo— (nunca hubo una de Memoria,
comprobado en todo el historial de git). Ahora: **Apariencia** (tema), **Avatar** (absorbe Modelo:
el VRM, ahora con un desplegable de `models/vrm/`, + el comportamiento del avatar de escritorio),
**Escritorio** (capa, respetar barras, tamaño, volver a la esquina inicial), **Animaciones** (la de
siempre + una tarjeta de modo baile), **Voz** (deja de estar vacía: voz activa y volumen), **Chat**
(IA/Eco, borrar la conversación, proveedor del LLM en solo lectura) y **Personalidad** (igual que
antes, sin opciones). **Micrófono** no se muestra hasta la etapa 5. `rem_panel.py --pestana ID` abre
en una pestaña (`?pestana=`); con el panel ya abierto le llega `panel_pestana` por el WS. El id viejo
`modelo` se traduce a `avatar` (`ALIAS_PESTANA`).

**Secciones de preferencias nuevas** (`preferencias.ESQUEMA`): `apariencia.tema` (base
`config.toml [apariencia]`), `avatar.{mirarCursor, mirarPeso, inclinacion, reacciones, clicsEnojo,
frasesVoz}` (defaults en el código), `escritorio.{capa, respetarBarras, tamano}` (base `[escritorio]`)
y `voz.{activa, volumen}`. **La voz activa pasa a ser una preferencia**: el mensaje WS `voz` va por
`preferencias.aplicar("voz")`, su oyente llama a `set_voz_chat_activa()` (que difunde `voz_actual` a
avatar, chat y panel) y al levantar el servidor se lee de ahí (`_iniciar_voz_desde_prefs`). Así sobrevive
a un reinicio (verificado). `yoru/escritorio/escritorio.py` aplica `escritorio` en vivo (`set_layer`,
`set_exclusive_zone` 0/−1, `set_size_request` con la esquina inferior izquierda fija; verificado: nivel
2→3, 380×620→456×744 y vuelta). La página del avatar recibe `avatar`/`escritorio`/`voz` por
`window.__remPrefs` (ws.js → `aplicarPrefsGenerales`) y el volumen va al `<audio>`.

**Menú del clic derecho** (2026-11-10): Chat · Modo IA/Eco · Voz · Bailar · Avatar ▸ (antes Modelo ▸; desde la F6 del Live2D, modelos 3D y Live2D) · Gesto ▸
(saludar, uno al azar) · Fijar en la esquina (casilla) · Posición ▸ (esquina inicial; oculto fijado) ·
Encima de pantalla completa (casilla = capa `overlay`) · Cambiar de modo ▸ (Ventana / Escritorio, el
actual desactivado) · Abrir panel · Ajustes ▸ (las pestañas) · Ocultar · Cerrar. Submenús
desplegados en el sitio (`_menuSub`).

**Temas** (`web/avatar/temas.css`, `<html data-tema>`): Synthwave (los colores de siempre), Cristal (gris
carbón translúcido, acento azul hielo) y Yoru (#232027 con #9458C3/#7044A3). Tokens `--t-*`; los tintes
del acento son `color-mix(... var(--t-acento) N%, transparent)`, así que bordes y brillos cambian con el
tema. `panel_chat.css`, `escritorio.css` y el CSS de `web/rem_panel.html` se convirtieron de colores fijos a
tokens (el verde/ámbar de estado del panel siguen fijos: son semánticos). Lo aplican la página del
avatar (también el panel de la ventana vieja), la ventana de chat y el panel. Con Synthwave la ventana
vieja se ve igual que antes (comparada en captura). Ninguno usa la paleta ni el `themes.css` de Nerumi.

**Verificado** (anidado, 2026-11-06): menú con todos los ítems y Ajustes ▸ Apariencia abriendo el panel
en esa pestaña; tema Yoru aplicado a la vez en panel, chat y menú; las 7 pestañas pintadas; voz apagada
desde el interruptor del panel (guardada, sin síntesis, persiste al reiniciar); capa y tamaño en vivo;
reacciones apagadas; baile desde el panel; ventana y overlay sin errores. VRAM con Ollama cargado:
3572 MiB de 4096 (igual que en la etapa 2).


## Congelamientos del avatar: diagnóstico y red de seguridad de los clips (2026-11-06)

**El caso**: en la sesión real de Esteban, Gesto ▸ Saludar eligió `@KA_Idle52_Curtsy` y el avatar se
quedó congelado del todo (sin parpadeo, mirada, clics, arrastre ni chat); el log terminaba en
`reproduciendo … (unaVez, gesto)` y los dos `WebKitWebProcess` dormidos al 0 % de CPU. **No se
reprodujo**: en el anidado, Curtsy por `debug_clip` ×3 y por el menú real (salió 2 veces en 5) a 60 fps.
El `.vrma` está sano (53 canales, 6,63 s, lineal, tiempos crecientes, cuaterniones unitarios, nada
no finito; igual que los otros saludos del pack, a todos les falta `specVersion` y los parchea
`normalizarVrma()`). Los «6,63 s» del log eran su duración (`cargado — Ns` imprime `durS`), no lo
que tardó en cargar. Con el código de entonces todo lo periódico del log salía desde los frames, así
que "ninguna línea más" = la página dejó de recibir frames; y como tampoco respondía el arrastre (que
mueve Python), lo más probable es que se colgara el proceso de la interfaz (como el cuelgue de
JavaScriptCore de la etapa 2) o que el compositor dejara de mandar frame callbacks. La hipótesis (a),
una excepción que corta `requestAnimationFrame`, no encaja: es la primera línea de `animate()`.

**Diagnóstico para la próxima vez**:
- `web/avatar/bucle.js`: el frame va en try/catch (error con su pila, como mucho uno por segundo);
  latido `[Bucle] vivo: N fps, E errores, clip …` cada 10 s; `webglcontextlost`/`restored` y
  `visibilitychange` al log; un temporizador (no depende de los frames) avisa `[Bucle] sin frames
  desde hace N s` y `vuelven a llegar frames`; `error`/`unhandledrejection` de la página al log con
  pila (`[Página] …`).
- `rem_chat.py` (`_iniciar_vigilante`): `[GTK] vivo (página: último latido hace N s)` cada 10 s; un
  hilo aparte avisa `[Vigilante] el bucle de GTK no late…` (y vuelca las pilas de Python) o `la
  página del avatar no manda latido…`. La página manda `latido_pagina` por el WS con el suyo.
- **Cómo leerlo**: no sale `[GTK] vivo` → proceso de la interfaz colgado (pilas en el log; `gdb`
  solo funciona lanzando la app como hijo). Sale `[GTK] vivo` pero `[Bucle] sin frames` → la superficie
  no recibe frames: en escritorio la página se lo dice a Python (`sin_frames`) y `yoru/escritorio/escritorio.py`
  fuerza un redibujado y un commit de márgenes. Probado pausando el Hyprland anidado 9 s con SIGSTOP:
  `sin frames` a los 3 s, GTK vivo, redibujado forzado, y `vuelven a llegar frames` al reanudarlo.
  Excepciones en el frame → `[Bucle] error en el frame` con pila.
- **Segundo caso (2026-11-10, sesión real, escritorio suelto)**: ~5 s después de soltar un arrastre,
  `[Bucle] sin frames` durante más de 3 min con la página viva, y `[Vigilante] el bucle de GTK no
  late…` con el hilo principal **dentro de `Gtk.main` sin nada de Python encima**: bloqueado en código
  nativo (GTK, WebKit o Wayland). Como GTK no corre, el `sin_frames` de la página tampoco llega a
  `yoru/escritorio/escritorio.py`: la red de seguridad de los frames no sirve contra esto. No fue el trabajo de los
  commits de ese día (nada de checkout/stash, índice sin tocar, ningún archivo de la app cambió
  mientras corría; el cuelgue empezó a las ~21:07:41, antes de cualquier acción de ese turno). Las
  pilas de Python no dicen más: desde entonces, al detectar el cuelgue el vigilante también vuelca
  (`_volcado_nativo` en `rem_chat.py`) el `wchan`/`syscall` del hilo principal (futex = cerrojo, como
  el de JavaScriptCore de la etapa 2; poll/ppoll/recvmsg = esperando a Wayland o al compositor) y las
  **pilas nativas con `gdb`**, autorizado solo ese gdb con `prctl(PR_SET_PTRACER)` (con
  `ptrace_scope = 1` un gdb ajeno no puede engancharse). Probado con el hilo principal bloqueado en
  un futex: `wchan=futex_do_wait, syscall=futex` y las pilas de todos los hilos en 0,8 s.
- **Pendiente (próxima sesión)**: registrar en el log, al final de cada arrastre, la región de clic
  que se aplicó y la posición de la capa (monitor, márgenes, tamaño), para poder cruzarlas con un
  cuelgue que empiece justo después de soltar (el del 2026-11-10 empezó ~5 s después). El estrés de
  arrastres no se repite: se espera al volcado nativo en uso normal.

**Red de seguridad de los clips** (`web/avatar/clips.js`, `director.js`): una carga que no termina en
`CARGA_MAX_S` (15 s) se da por fallida esa vez (no queda en caché: el siguiente pedido reintenta);
`reproducirSeguro()` y `.catch(errorDeCarga())` en saludo, gesto, clip manual, emoción y baile:
cualquier error descarta el clip (`abortarGesto`) y vuelve al reposo con aviso; `_vigilarGesto()`
libera el control si un gesto sigue activo pasada su duración + 8 s (30 s si no se sabe); 30 frames
seguidos con error paran el mixer y vuelven a lo procedural (`_descartarAnimacion`). El saludo
cancelado ahora dice por qué (p. ej. `estado talking` si el arrastre soltó una frase con voz).

**Saludos**: fuera `@KA_Idle52_Curtsy` («Reverencia») y `@KA_Idle44_GreetingBow` («Saludo con
reverencia») (`saludo: false` en `catalogo.json`; `herramientas/catalogo_animaciones.py` conserva el campo).
Quedan `nerumi/greet.vrma` (Saludo inicial, 11,7 s), `@KA_Idle16_WaveHands` (Saludar con las dos
manos, 8,0 s) y `@KA_Idle45_WaveHandSlightly` (Saludar con la mano, 7,0 s), **precargados** con los
fijos (`_clipsFijos`: precarga 9 → 12). `al_avatar` acepta además `saludar`/`gesto` (lo mismo que
Gesto ▸ del menú). Probado: 5 Saludar seguidos cada 0,5 s, uno a mitad de un arrastre con el botón
pulsado y otro justo al soltar, sin errores y con los gestos de reposo volviendo después.
Aparte: al abrir el menú con el clic derecho el puntero cuenta como dentro (con el ratón quieto, un
"salir" de GTK al cambiar la región lo cerraba a los 1,2 s).


## Lanzador Yoru y escritorio fijado (2026-11-10)

**Un solo lanzador, «Yoru»** (`lanzadores/rem.desktop` + `rem.sh`): `rem_chat.py` sin `--modo` abre el
último modo usado. `rem_chat.py` lo guarda al arrancar en `preferencias.json` → `app.modo` (sección
`app` de `preferencias.ESQUEMA`; base `config.toml [app].modo`, ahora `"escritorio"`: un valor igual a
la base no se guarda). Con Yoru abierta, el lanzador no abre otra (en escritorio la vuelve a mostrar).
Fuera del lanzador: Panel, Cerrar y las entradas de cada modo (sus `.sh` siguen para atajos y la
terminal); `rem-debug.desktop` lleva `NoDisplay=true`. `lanzadores/instalar.sh` instala `rem*.desktop`
y borra de `~/.local/share/applications` las copias de lanzadores que ya no existen (solo las que
apuntan a esta carpeta). Títulos: «Yoru» la ventana y «Yoru — Panel de control» el panel
(`personalidad.NOMBRE_PERSONAJE`). Icono: la cara de Yoru (recorte cuadrado redondeado de
`~/mcp-vroid/ref/yoru.png`), instalado a mano solo en `~/.local/share/icons/hicolor/*/apps/yoru.png`,
**no versionado**: `instalar.sh` pone `Icon=yoru` si lo encuentra ahí y si no `avatar-default`.

**Menú del clic derecho en todos los modos**: en escritorio, el de siempre más Fijar en la esquina,
Cambiar de modo ▸, Abrir panel y Cerrar (antes «Salir»); en la ventana, `web/avatar/menu_ventana.js` (solo
sobre la zona 3D: en el panel de chat queda el menú de WebKit para copiar/pegar). Las acciones de la
app van por el WebSocket (`{tipo:'app', accion: modo|panel|cerrar}` → `rem_avatar_server.
establecer_oyente_app` → `rem_chat._accion_app` en el hilo de GTK).

**Cambiar de modo reinicia la app** (el tipo de ventana se decide al arrancar): `_cambiar_modo_app`
guarda la conversación (`rem_avatar_server.guardar_conversacion_para_cambio()` →
`conversacion_cambio_modo.json` en los datos de ejecución, en `.gitignore`), deja un `sh` que espera a
que el proceso termine (un zombi cuenta como terminado; tope 20 s) y arranca `rem_chat.py --modo X
--recuperar-conversacion` con el `GDK_BACKEND` original; el nuevo la carga en la sesión (también el
modo IA/Eco), borra el archivo y la manda a cada chat que conecte (`{tipo:'historial'}`, el panel de
chat la pinta). Solo al cambiar de modo: un arranque normal empieza de cero. Log del relanzamiento:
`lanzadores/logs/rem-cambio-modo.log`.

**El overlay se fusionó con el escritorio: «Fijar en la esquina»**, en vivo (sin reiniciar), desde el
menú o con `--modo overlay` (alias, que además lo deja guardado). `yoru/escritorio/escritorio.py`: `fijar(si)` cambia el
tamaño (`config.toml [overlay]` ancho/alto × el tamaño del panel), ancla abajo a la izquierda con los
márgenes de `[overlay]`, quita el arrastre y guarda `fijado` en `escritorio_estado.json` junto a la
posición SUELTA (se vuelve a ella al soltar). Capa y barras: las del escritorio. Teclado: NONE salvo
con el puntero sobre la caja o escribiendo (`{tipo:'teclado', encima, foco}` por el WS); al salir de la
superficie desde la caja la página no recibe `mouseleave` (visto en el anidado, el teclado se quedaba
tomado), así que `_on_cruce` lo suelta y la caja olvida su "encima". La página (`FIJADO`, `?fijo=1`):
encuadre de medio cuerpo (las dos medidas se toman al cargar, en reposo, y fijar solo elige una),
caja de texto (`web/avatar/overlay_ui.js`, `crearCajaTexto`, dentro de la región de clic; el menú y los
botones van por encima, `z-index`), botones, menú, reacciones, mirada al cursor, y clips. `apagar_pc`
se ofrece también fijado (la confirmación abre la ventana de chat). Se fue el canal `messageHandlers`
del overlay (el que colgaba la app en escritorio).

**Qué clips caben a medio cuerpo** (`clipAptoFijo`, con `CONFIG.fijo.clips`): fuera los que giran
(>90°), inclinan el torso (>35°), abren o suben los brazos (>70°), van sentados o acostados, o bajan la
cadera más de `caidaMaxFracAltura` (0,078) de la altura del modelo (cabeza-pies por huesos, sin el
margen del pelo; `caidaCaderaFrac` × su altura de cadera): ≈10 cm en LS15 (1,28 m). Lo respetan gestos, baile, saludo, emociones y estados; un clip
pedido a mano no. Al fijar, el clip en curso que no cabe se corta (`cortarClipQueNoCabe`). Fijado se
anula la traslación horizontal de la cadera (`_hipsReposo`). `herramientas/catalogo_animaciones.py` mide ahora
`caidaCaderaM`/`caidaCaderaFrac` (respecto de la cadera en reposo del rig del clip) y conserva el
orden de claves del catálogo. Elegido con capturas fijado (2026-11-10): con el margen estricto bajo
el corte (~5 cm en LS15) quedaban 1 de 50 bailes y sin clip triste/sorprendida; `Cry` (baja ~6 cm) en
su punto más bajo se ve entero, con el lazo de la cintura bajo el borde. Con 10 cm: 3 bailes
(`Dance5-popular`, `Dance32-brooklinbloodpop`, `Dance33-yoshi`, alternando en el modo baile), 31
idles, y triste/sorprendida/feliz/pensando con clip; enfadada (`Shout`, 12 cm) y escuchando
(`LeaningForward`, inclina) solo la cara. **Codos**: el ancho del cuadro se mide con los brazos en
reposo, y `Dance9-helltaker` (brazos a 55-62°, manos en la cintura) sacaba los codos por los lados. En
vez de bajar el tope de 70°, la superficie fijada lleva **aire lateral** (`config.toml [overlay]
aire_lateral = 90` px a cada lado, × el tamaño): mide 600 en vez de 420, se corre 90 px a la izquierda
(margen negativo: esa parte queda fuera de la pantalla con `margen_izquierdo = 0`) y la página encuadra
y pone la caja con el ancho del cuadro sin el aire (`AIRE_FIJO`, `?aire=`), así que Yoru no cambia de
tamaño (alto visible 0,878 frente a 0,876) ni de sitio. Cálculo (LS15): codo a 70° a 0,324 u del eje,
+34 % de manga = 0,434 u ≈ 297 px del centro frente a 210. Capturas (2026-11-10): el codo derecho de
Helltaker y el brazo derecho de `Sneeze3` (61°) ya caben; **el lado izquierdo lo sigue cortando el
borde de la pantalla** (Yoru está a 210 px de él): para eso hay que subir `margen_izquierdo` (~90), que
mueve a Yoru. Los clics siguen solo en la silueta, la caja y los botones.

**Verificado** (anidado con `anidado.lua`, entorno aislado, clics reales con `vptr` y capturas con
`grim`): «Yoru» abre escritorio sin modo guardado; menú con los ítems nuevos; Fijar en la esquina en
vivo (420×600 en la esquina, medio cuerpo, caja, botones) y Soltar (vuelve a 380×620 en su posición);
fijado arranca fijado; fijado no se arrastra; teclado ON_DEMAND sobre la caja y NONE al salir;
Cerrar desde el menú en escritorio y en ventana; Cambiar de modo escritorio → ventana (4 mensajes y el
modo Eco recuperados y pintados, título «Yoru») y ventana → escritorio (vuelve fijado, como se dejó);
Abrir panel desde la ventana; «Yoru» recuerda el último modo (ventana) y no abre una segunda; el alias
`--modo overlay` deja fijado guardado. Con baile y 5 gestos fijado, todos los clips que sonaron cumplen
el criterio. Los 7 arranques en el entorno aislado: archivos reales intactos.
