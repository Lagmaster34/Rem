# Yoru — asistente de escritorio con avatar (el proyecto se llamaba «Rem»)

Asistente personal en **Linux (Arch + Hyprland, Wayland)**: habla (Piper, local), escucha
(push-to-talk + Whisper), conversa con personalidad propia (**Kuroki Yoru**, tsundere), hace
algunas cosas en la PC (abrir programas y páginas, buscar en internet o archivos, apagar con
confirmación) y muestra un avatar **3D (VRM)** o **2D (Live2D / `.koro.bin`)** en una ventana o
suelto sobre el escritorio. Con Ollama + STT local funciona sin internet.

Proyecto en `/mnt/extra/rem/Rem`. Repo **público** en GitHub. El dueño es **Esteban**, que **no es
técnico**: las decisiones técnicas las toma Claude, y a él se le explica todo en llano.

> Este archivo es el estado actual y las reglas. **La historia completa** (cómo se hizo cada cosa,
> mediciones, bugs y decisiones, ~300 KB) está en `docs/historia/`, ver el índice al final: antes de
> tocar una parte, **leer su sección allí** (con `grep` sobre `docs/historia/`). Si algo de la
> historia contradice este archivo, manda este. Cuando un comentario del código diga «ver CLAUDE.md,
> "Título"», esa sección está ahora en `docs/historia/` con el mismo título:
> `grep -rn "## Título" docs/historia/`.

---

## Reglas de trabajo (obligatorias)

**Commits**
- Los hace Claude **al cerrar cada paso**, con las pruebas pasadas y sin ningún modelo, voz ni
  secreto dentro. El mensaje explica **en llano** qué cambia para Esteban.
- **Sin ninguna línea de Claude/Anthropic** en el mensaje (ni `Co-Authored-By`). **Nunca `git push`.**
- Commits intermedios (partir un cambio en varios): en un `git worktree` aparte fuera del repo
  (`git worktree add <dir> -b <rama> HEAD`), probados ahí; nunca `checkout`/`stash` en el árbol de
  trabajo (Yoru puede estar corriendo desde él). Al acabar: `git update-ref refs/heads/main <rama>`
  + `git reset -q`, y borrar el worktree y la rama.
- Antes de cada commit: `grep -riw` de los nombres de los modelos privados sobre lo que entra (ver
  "Privacidad").

**Pruebas que arrancan la app, el panel o tocan preferencias**
- Siempre dentro de `tests/entorno_aislado.sh [-d CARPETA] -- comando`: los datos de ejecución van
  a una carpeta aparte (`REM_DATOS`) y al final comprueba que ningún archivo real cambió. Se niega a
  correr si la Yoru real (o su panel, o `bench_chat.py`) está abierta.
- Lo que abre ventanas, **solo dentro del Hyprland anidado**: `Hyprland -c tests/anidado.lua` (se
  abre como ventana en la sesión real; el `WAYLAND_DISPLAY` y la firma nuevos están en
  `$XDG_RUNTIME_DIR`). Como deja de dibujar si su ventana no se ve, crear una salida headless:
  `hyprctl output create headless YORUPRUEBA`, `hyprctl eval 'hl.monitor({ output = "YORUPRUEBA",
  mode = "1280x800@60", position = "0x0", scale = 1 })'`, `hyprctl eval 'hl.monitor({ output =
  "WAYLAND-1", disabled = true })'`; capturas con `grim -o YORUPRUEBA`. Cerrarlo matando **solo su
  pid** (la línea de comandos con `anidado.lua`).
- **Nunca capturar la pantalla real** (puede haber cualquier cosa de Esteban).
- Con voz: audio a un sumidero nulo (`pactl load-module module-null-sink sink_name=yoruprueba` y
  `PULSE_SINK=yoruprueba` a la app; descargarlo al acabar). Micrófono simulado: `REM_MIC_DEVICE=pulse
  PULSE_SOURCE=<sink>.monitor`.
- Mientras una prueba ocupa los puertos 18765/18766, la Yoru de Esteban no arranca: **cerrar la
  prueba al terminar**. Si el entorno de prueba toca su escritorio, archivos o puertos, **avisarle**.
- Pruebas unitarias: `for t in tests/test_*.py; do venv/bin/python $t; done` (cada una es un
  script; salen con 0 si todo va bien).

**Privacidad y licencias**
- Modelos de voz (`.onnx`), del avatar (`.vrm`, `.glb`, `.moc3`, `models/live2d/*`) y el Cubism Core
  (`vendor/live2d/`) **nunca** van al repo (`.gitignore` + `hooks/pre-commit`, instalado en
  `.git/hooks`).
- Hay **dos modelos Live2D privados** (uno `.model3.json`, uno `.koro.bin`): en todo lo versionado se
  dicen «un modelo privado» / «un segundo modelo privado»; **nunca su nombre ni el de su carpeta**.
- **Nada de Nerumi va al repo** (sin licencia): se imitan ideas y valores con código propio.
- La API key (`GROQ_API_KEY` en `.env`) nunca sale en logs ni errores (`yoru/remoto.ocultar_secretos`).

**Reglas del producto**
- **Ninguna llamada al LLM sin que el usuario escriba o hable** (sin saludos generados, sin timers).
- **Nada volátil en el system prompt** (fecha, hora, cifras): rompe la caché del prefijo. Lo que
  cambia va pegado al último mensaje del usuario, solo en ese turno, y nunca en el historial.
- Tools: si se añade o quita una, actualizar la regla «HERRAMIENTAS» de
  `yoru/chat/personalidad.py`. Una tool que reciba o devuelva rutas pasa por `_ruta_segura()`
  (`yoru/chat/acciones.py`). Toda acción destructiva pide confirmación. Si se porta algo del viejo
  ejecutor de `Rem.py` (en git hasta 2026-09-22), portar también su validación y auditarlo de nuevo
  (en Yoru la entrada también llega por voz, mal transcrita o ajena).
- El servidor HTTP **solo sirve `PREFIJOS_SERVIDOS`** (`web/`, `vendor/`, `models/vrm/`,
  `models/live2d/`, `Animaciones/`, `tmp_audio/`) y `frases_escritorio.json`, y solo con `Host`
  localhost: un recurso nuevo que cargue una página fuera de ahí hay que añadirlo a esa lista.

**Medir antes de afirmar**
- Prompt, personalidad o emociones: **2-3 corridas por variante** (temperatura 0,7: una sola no
  prueba nada). Bancos en `bancos/`, salidas en `bancos/resultados/`.
- En cada etapa grande, VRAM con `nvidia-smi` con Ollama cargado (RTX 3050 de 4 GB; el avatar
  dibuja en la iGPU Intel y no ocupa VRAM).
- Velocidades de Ollama: anotar si hay corriente (en batería la GPU baja a P5 y da ~3× menos).

---

## Cómo se arranca

```bash
venv/bin/python rem_chat.py                    # la app: el último modo usado (lanzador «Yoru»)
venv/bin/python rem_chat.py --modo ventana     # ventana con el cuarto pintado y el chat
venv/bin/python rem_chat.py --modo escritorio  # avatar suelto y arrastrable + chat aparte
venv/bin/python rem_chat.py --modo overlay     # alias: escritorio fijado en la esquina
venv/bin/python rem_panel.py                   # panel de control (con Yoru abierta)
venv/bin/python bench_chat.py                  # REPL de depuración (cliente WS o standalone)
venv/bin/python rem_ptt.py start|stop          # push-to-talk (atajo SUPER+H de Hyprland)
venv/bin/python rem_escritorio.py mostrar|ocultar|alternar
```

- **Intérprete: siempre `venv/bin/python`**, Python **3.13** de `uv` (desde 2026-12-05; antes 3.10).
  El venv es de `uv` con `--relocatable` y **no trae `pip`**: `uv pip install --python
  venv/bin/python <paquete>`. Recrearlo: `INSTALL.md`, pasos 2-4. El 3.10 viejo está en
  `venv310_respaldo/` (borrar cuando 3.13 lleve un tiempo sin problemas).
- En la raíz solo hay **lanzadores delgados** (`runpy.run_module("yoru.app.X")`, sin `alter_sys`):
  `sys.argv[0]` tiene que seguir siendo `rem_chat.py`, porque de ahí salen la clase de ventana de las
  `windowrule` de Hyprland y las carpetas `~/.cache|~/.local/share/rem_chat.py`.
- `lanzadores/`: «Yoru» (`rem.sh`, abre el último modo o muestra la que ya está), Cerrar, Panel;
  `lanzadores/instalar.sh` instala los `.desktop`.
- Logs: `rem_chat.log` (y `rem_panel.log`) con la consola de la página incluida; **las 3 sesiones
  anteriores en `.1`-`.3`** (tras un cuelgue, mirar `rem_chat.log.1`). Inspector web en
  `http://127.0.0.1:9222` (panel: `:9223`). `kill -USR2 <pid>` vuelca las pilas de Python al log.

---

## Mapa del código

| Dónde | Qué |
|---|---|
| `yoru/rutas.py`, `config.py`, `preferencias.py` | Raíz del proyecto; lectura de `.env` y `config.toml` (en memoria, se relee si cambia); preferencias del panel (`preferencias.json` > `config.toml` > código) |
| `yoru/app/` | `rem_chat.py` (la app y el vigilante de cuelgues), `rem_panel.py`, `rem_ptt.py`, `rem_escritorio.py`, `bench_chat.py` |
| `yoru/servidor/rem_avatar_server.py` | HTTP `:18765` + WebSocket `:18766`, turnos de chat, cola de voz, push-to-talk, modo conversación, avisos con voz, preferencias por WS |
| `yoru/chat/` | `chat_sesion.py` (sesión y `procesar_turno`: filtros del stream, bucle de herramientas), `personalidad.py` (system prompt), `ejemplos_tono.py`, `acciones.py` (tools), `tokens_contexto.py` (recorte para `num_ctx`) |
| `yoru/llm/` | Contrato `LLMProvider` + Groq, Ollama, Claude, eco y `respaldo.py` (Groq → Ollama por turno) |
| `yoru/stt/` | Contrato STT + Groq, faster-whisper local, respaldo, micrófono y `analisis.py` (fin de frase, veredictos) |
| `yoru/voz/` | `habla.py` (Piper → WAV → `enviar_audio`), `lipsync.py` (fonemas → visemas), `rvc.py` (voz de Megumin en ONNX), `frases_voz.py` (frases fijas con caché), `qwen_cliente.py` (voces Qwen3-TTS: arranca su servidor, parte por idioma), `traduccion.py` (voces que hablan japonés: Groq por oración; frases fijas de `frases_escritorio_ja.json`) |
| `herramientas/qwen_voz_servidor.py`, `qwen_rapido.py` | Servidor HTTP `:18767` de las voces Qwen3-TTS (clonación, español y japonés), acelerado con grafos CUDA (`qwen_rapido`, ~2,5×). Corre con **otro Python** (`[tts.qwen].python`, su propio venv con torch+CUDA); lo lanza la app sola |
| `yoru/camara/rastreo.py`, `yoru/servidor/vtubing.py` | **VTubing**: proceso aparte (OpenCV + MediaPipe Face Landmarker, CPU) que sigue la cara por la webcam y saca la pose en el idioma de Live2D; el servidor lo enciende/apaga con el botón y manda las poses solo a la página del avatar (`rastreo`) |
| `yoru/escritorio/` | `escritorio.py` (layer surface arrastrable, fijar en la esquina, chat aparte), `webview_comun.py` (WebView y logs) |
| `web/rem_avatar.html` + `web/avatar/` | La página del avatar: capa **común** (interfaz, chat, voz, WS) y **motor** (`motor_vrm.js` 3D o `motor_live2d.js` 2D/koro). Ver `web/avatar/README.md` |
| `web/rem_chat_ventana.html`, `web/rem_panel.html` | Chat aparte del escritorio; panel de control |
| `config.toml` | Config versionada (proveedores, voces, STT, disparadores de tools, modo serio…). Secretos en `.env` |
| `Animaciones/catalogo.json` | Los 172 clips `.vrma` (no versionados), medidos y curados; `herramientas/catalogo_animaciones.py` lo regenera |
| `tests/`, `bancos/`, `herramientas/` | Pruebas, bancos de medida, utilidades |

**Imports y rutas**: siempre desde el paquete con el mismo nombre local (`from yoru.voz import
habla`, nunca `import habla`); la raíz solo sale de `yoru/rutas.py`; lo que se escribe en ejecución,
por `config.ruta_datos()`. `tests/test_paquete.py` lo vigila.

**Página del avatar**: scripts clásicos que comparten el ámbito global (~440 nombres), cargados en
orden por `web/rem_avatar.html`. **Un archivo común nunca usa un nombre del motor** (`vrm`,
`camera`, `_mixer`…), solo `window.motor.*`, cuyo contrato está en la cabecera de
`web/avatar/motor_vrm.js` (`tests/test_live2d.py` lo vigila).

---

## Cómo funciona un turno

1. La página (o `rem_ptt.py`, o `bench_chat.py`) manda `chat_message` por el WS. Por voz: el
   micrófono graba, `analisis.py` decide el fin de frase, Whisper transcribe (se adelanta durante el
   silencio) y el texto entra como un `chat_message`.
2. `procesar_turno()` arma: **system (fijo) → ejemplos de tono → memoria larga → historial → último
   mensaje** (+ fecha solo si la pide, + instrucción de modo serio si aplica). Tools solo si el
   mensaje trae un disparador de `config.toml [herramientas]` (o sigue un pedido anterior).
3. El stream pasa por filtros: etiqueta de emoción inicial (`[FELIZ]`… → cara del avatar), marcas
   y llamadas escritas como texto, un solo párrafo, tope de 3 oraciones.
4. Si el modelo pide una tool: se ejecuta (`acciones.py`), el resultado vuelve como `role="tool"` y
   el modelo cuenta lo que pasó (máx. 3 llamadas). Las tool calls no quedan en el historial. Si el
   turno falla, su mensaje sale del historial.
5. Cada oración completa va a la cola de voz: Piper (+ RVC si es Megumin; o Qwen3-TTS con el
   timeline de Piper estirado, ver "Voces Qwen" abajo) → WAV en `tmp_audio/` →
   mensaje `audio` con el timeline de visemas → la página lo toca en un `<audio>` y mueve la boca.
6. El micrófono **nunca** está abierto mientras suena Yoru (`_ptt_motivo_ocupada`, `voz_estado`,
   final estimado del audio despachado).

Proveedores por defecto: **`groq_respaldo`** para LLM (`qwen/qwen3.8-27b`) y STT
(`whisper-large-v3-turbo`): si Groq falla antes de mandar texto, ese turno va al local (Ollama
Qwen3.5-4B / faster-whisper `small`). Límite del plan de Groq: ~8000 tokens/min.

---

## Trampas conocidas (cada una costó horas: no repetirlas)

- **WebKitGTK**: crear `Settings` → `WebsitePolicies(autoplay=ALLOW)` → `WebView(settings=,
  website_policies=)` en ese orden (`webview_comun.crear_webview`); sin `WebsitePolicies` el
  `<audio>` se rechaza. El volcado de consola va al fd 1 nativo: `os.dup2`, no `sys.stdout =`.
- **Página → Python, siempre por el WebSocket**, nunca `messageHandlers`: con mensajes frecuentes
  colgaba la app dentro de JavaScriptCore.
- **gtk-layer-shell**: importar `GtkLayerShell` **antes** que Gtk/WebKit2/Gdk y forzar
  `GDK_BACKEND=wayland`. Tras `input_shape_combine_region()`, `queue_draw()` o la región no se aplica.
- **Arrastre**: la posición sale del cursor **global** (`j/cursorpos` del socket de Hyprland), no de
  los deltas de la superficie.
- **El proceso de red de WebKit se cae a veces** (bug de WebKit): por eso la carga del modelo tiene
  reintentos y el WS se reconecta solo.
- **three-vrm**: la altura se mide con huesos un frame después de cargar (no con `Box3`, que no aplica
  el skinning) y con `scene.position.y = 0`; `morphTargetDictionary` llega con claves numéricas.
  Clips: solo huesos del cuerpo; a muchos `.vrma` les falta `specVersion` (se parchea en memoria);
  **antes de usar un clip como pose base, medir el ángulo del `upperArm` en todo el clip**.
- **Live2D**: los dos arreglos de `vendor/README.md`; `resetExpression()` no olvida la expresión
  anterior (parche en `_l2dExpresion`); zonas de toque por la caja de su malla, no `hitTest()`.
- **Ollama**: `think=false` fijo; la precarga lleva las mismas `options` que los turnos (si no,
  recarga); no cortar `aiter_lines()` con `break`; clientes HTTP perezosos y por event loop.
- **Piper/espeak** es estado C global: `habla._voz_lock` serializa carga y síntesis.
- **Voces Qwen**: Qwen (~3 GB) y Ollama (~3,6 GB) **no caben juntos** en la GPU (Ollama con
  `num_gpu 99` falla con OOM): `OllamaProvider` llama a `qwen_cliente.ceder_gpu()` antes de cargar
  y `gpu_devuelta()` al descargar; mientras, las voces Qwen hablan con Piper. En CPU, Qwen tarda
  6-11× lo que dura la frase: no se usa. `transformers` consulta la web aunque el modelo esté
  descargado si se carga por nombre: el servidor lo carga desde la carpeta del snapshot.
  Mientras Ollama tiene la GPU no se traduce al japonés (`habla.traducir_ahora`): Piper recibe el
  español. Probado con grafos (2026-12-12): la VRAM vuelve a 72 MiB al cerrarse cada uno.
- **Grafos CUDA de Qwen** (`herramientas/qwen_rapido.py`): dependen de las tripas de qwen-tts 0.1.1
  y transformers 4.57 (`DynamicCache.layers`, nombres de módulos, firma de `generate`). Si se
  actualiza el entorno de Qwen, repetir la verificación (`docs/historia/voz.md`, "Grafos CUDA").
  No reemplazar `talker.forward` (rompe la validación de kwargs de `generate`; usar ganchos) y no
  validar con muestreo voraz (con ruido de bf16 nunca para): comparar con muestreo + Whisper.
- **Nada bloqueante dentro del bucle de asyncio** del servidor (`asyncio.to_thread`); las tareas
  sueltas se lanzan con `_lanzar()` (asyncio solo guarda referencias débiles).
- **Hyprland anidado**: con la sintaxis vieja (`.conf`) arranca en modo de emergencia; usar
  `tests/anidado.lua`. Fuera de la vista deja de dibujar: salida headless.
- **Caché de WebKit**: el HTTP manda `Cache-Control: no-cache`; si una página vieja persiste, vaciar
  `~/.cache/rem_chat.py/WebKitCache`.
- **Push-to-talk en Hyprland**: hacen falta tres binds, el tercero `bindrt = SUPER, Super_L` (no
  `bindr`). Líneas exactas en `docs/historia/microfono.md`.

---

## Estado y pendientes (2026-12-12)

**Terminado**: fase 2 (modo escritorio, panel con temas, micrófono con fin de frase y modo
conversación), Live2D F0-F7 + motor koro, Groq con respaldo, escena pintada de la ventana, voz de
Megumin, herramientas con bucle, personalidad tsundere («Amo»/«Esteban»).

**Hecho el 2026-12-05** (análisis del proyecto): el HTTP ya no sirve `.env` ni nada privado;
`config.toml` en memoria (un turno perdía ~250 ms); logs anteriores guardados; el 3D oculto deja de
calcular; `buscar_archivos` no recorre carpetas ocultas (7,3 s → 0,23 s); los turnos fallidos salen
del historial; Python 3.13 con `uv`; este archivo recortado.

**Hecho el 2026-12-05** (pedido de Esteban): **VTubing** — botón «VTubing» (barra de la ventana,
clic derecho de la ventana y del escritorio, panel → Avatar): el modelo Live2D (también koro) copia
cabeza, ojos, mirada, cejas y boca por la webcam, en espejo. La cámara nunca arranca sola. Ver
`docs/historia/live2d.md`, "VTubing".

**Hecho el 2026-12-12** (pedido de Esteban): **voces Qwen3-TTS** (clonación) como opciones
nuevas del selector, sin tocar las de antes: «Yoru (s42)» (referencia por idioma), «Yoru (s42, voz
japonesa)», «Yoru (s42, voz española)» y «Yoru (s7, voz japonesa)». Las dos japonesas (`idioma =
"ja"`) **hablan en japonés** (cada oración traducida con Groq, ~0,3-1,4 s; las nubes y el chat
siguen en español), con el interruptor «Hablar en japonés» (`voz.japones`; apagado, hablan español
con ese timbre). Frases mezcladas se parten por idioma. La primera oración larga se parte en su
primera coma para empezar antes. Con grafos CUDA (`herramientas/qwen_rapido.py`) Qwen genera a
~0,4-0,55× lo que dura el audio; primer audio ~1,2 s (voz española) y ~1,9 s (japonesa, con la
traducción); Piper ~0,5-0,7 s (antes de los grafos: 1,4-1,9× y primer audio 2,1 / 3,6 s). La
traducción gasta 1 llamada a Groq por oración dicha (máx. 3 por respuesta, ~250-300 tokens cada
una; 0 con frases repetidas o fijas, voces en español, el interruptor apagado o la GPU cedida a
Ollama). Botón «Elegir la voz» en la barra de la ventana. Ver `docs/historia/voz.md`, "Voces
Qwen3-TTS".

**Pendientes**
1. `initial_prompt` de `[stt.local]`: falta grabar con la voz de Esteban las 16 frases del banco
   (`bancos/banco_wer.py`) y compararlo (los WAV con su voz, **nunca en git**).
2. MPRIS / «localhost» en la barra de música (opcional).
3. Quitar el modo ventana cuando `notas_fase2/tabla_equivalencias.md` esté completa (confirmar con
   Esteban si sigue en pie: la ventana se rehízo con la escena pintada después).
4. Sin medir/probar: emociones nuevas con el modelo local (solo Groq); Megumin con la app entera en
   el anidado; koro con clics reales y fijado; herramientas con el 4B local.
5. Congelamientos: registrar en el log, al final de cada arrastre, la región de clic y la posición
   de la capa (el cuelgue del 2026-11-10 empezó ~5 s después de soltar). El vigilante ya vuelca
   pilas nativas con `gdb` si GTK deja de latir.
6. Mejoras propuestas en el análisis, sin hacer: partir `rem_avatar_server.py` (1 800 líneas) por
   temas; `logging` en vez de `print`; `pytest` + `ruff` en el gancho de commits; comprobación de
   tipos con `// @ts-check` en `web/avatar/`; resolver morphs por nombre real del glTF.
7. Personalidad: el modo serio copia su ejemplo en ~60 % de los turnos; «¿qué sabes de mí?» inventa
   caracterizaciones.
8. Voces Qwen: medir en batería (la GPU baja a P5); si hace falta
   aún más rapidez, fundir las matrices q/k/v y gate/up en `qwen_rapido.py`.
9. VTubing: que el 3D (VRM) también copie la cara (`motor.rastreo` del motor 3D es un no-op);
   fondo de color liso para recortarla en OBS al hacer directos.
10. Idea de Esteban (2026-12-12), sin decidir: más servicios gratis en la cadena de respaldo
   (Groq → otro → Ollama) para no depender del límite de uno. Antes: que él diga cuál vio o si el
   límite de Groq se le acaba seguido; preferir un servicio con el mismo modelo (`qwen3.8-27b`) y
   medir personalidad/emociones/tools con los bancos; cada servicio con su cuenta y clave en
   `.env` (nunca varias cuentas del mismo servicio); avisarle de la privacidad (más empresas ven
   sus conversaciones; algunos planes gratis entrenan con ellas).

---

## Historia (`docs/historia/`)

| Archivo | Qué tiene |
|---|---|
| `fase2_y_pruebas.md` | Nota de traspaso de la fase 2 (decisiones, reglas, pendientes con detalle), entorno aislado y su auditoría de escrituras |
| `app_y_ventanas.md` | Paquete `yoru/`, servidor y puertos, seguridad, ventana, overlay (historia), modo escritorio, lanzador y fijado, panel y preferencias, roles del WS, crash de WebKit, congelamientos |
| `chat_e_ia.md` | Capa LLM, Groq y respaldo, eco, personalidad, prompt y caché, contexto dinámico, herramientas, recorte por `num_ctx`, modo serio, ejemplos de tono, protocolo del WS del chat, paleta `/` |
| `voz.md` | Piper y lipsync por alineaciones, Megumin (RVC en ONNX), voces Qwen3-TTS, `<audio>` y autoplay, voz del panel |
| `microfono.md` | Push-to-talk, STT, binds de Hyprland, fin de frase, veredictos, transcripción adelantada, modo conversación, latencias |
| `avatar_3d.md` | VRM, encuadre, animación procedural, mirada, clips VRMA y catálogo, multimodelo, morphs, render (iGPU), escena pintada |
| `live2d.md` | Motor Live2D (F0-F7: boca, emociones, movimientos, toques, gestos, distancia) y motor koro |
| `general.md` | Lo que había al principio de este archivo (stack, archivos, datos, problemas conocidos) |

Otras notas: `NOTAS_SESION.md` (sesión del 2026-11-19 y la escena pintada), `notas_fase2/`
(ignorada por git: análisis de Nerumi, equivalencias), `web/avatar/README.md`, `vendor/README.md`,
`models/README.md` (créditos), `Animaciones/README.md`, `INSTALL.md`.
