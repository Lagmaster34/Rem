# web/avatar/ — el script del avatar (común + motores 3D y Live2D)

Lo que antes era un único `<script type="module">` de ~3960 líneas dentro de
`web/rem_avatar.html`, partido por secciones. **El código no cambió**: es el mismo,
en el mismo orden (comprobado al partirlo: las partes juntas reproducen el
módulo original línea a línea).

## Por qué scripts clásicos y no módulos ES

Las secciones comparten ~80 variables globales que se reasignan de una a otra
(`vrm`, `estado`, `_mixer`...). Con módulos ES cada una tendría que exportar e
importar ese estado (un `import` es de solo lectura), y eso es reescribir cientos
de referencias. Los scripts clásicos comparten el ámbito global igual que lo
compartían las secciones del módulo, así que se pudieron separar sin tocar el
código. Cada archivo lleva `"use strict"` (el módulo ya era estricto).

Diferencias con el módulo único que hay que tener presentes al editar:

- **Orden de carga**: los archivos se ejecutan uno tras otro, en el orden de los
  `<script>` de `web/rem_avatar.html`. Una función declarada en un archivo posterior
  NO existe todavía mientras corre el código de nivel superior de uno anterior
  (en el módulo único las declaraciones de función se elevaban a todo el
  archivo). Dentro de funciones, callbacks y el bucle no importa: para entonces
  ya cargó todo.
- **Nombres globales**: una función o variable de nivel superior es global para
  toda la página. No usar nombres de propiedades de `window` (`top`, `name`,
  `status`, `close`...).
- **three/three-vrm** los publica `dependencias.mjs` (el único módulo) en
  `globalThis`. Los `<script type="module">` y `<script defer>` se ejecutan en el
  orden del documento, así que llega antes que el resto.

## Motores del avatar (desde 2026-11-28)

La página tiene dos capas. La **común** (interfaz, chat, voz, WebSocket) no sabe con
qué se dibuja el avatar: le habla solo por `window.motor`. El **motor** es quien lo
dibuja y lo anima: el 3D (VRM, three.js) o el Live2D (pixi.js + pixi-live2d-display),
con los mismos métodos. Cuál se carga lo decide `?motor=` (lo pone `url_avatar()` con
la preferencia `modelo.motor`): el cargador de `web/rem_avatar.html` escribe los scripts
de ese motor (lista `MOTORES`) en su sitio; si las preferencias piden el otro motor,
`ws.js` recarga la página con él. El contrato está escrito en la cabecera de
`motor_vrm.js`: qué es cada método (cabeza y cajas del cuerpo en píxeles, emoción y
cara, baile, gestos, animaciones, cambio de modelo, fondo de la ventana, fin de la
voz, el toque de un clic con su zona y los gestos que el chat puede pedir:
`toque`, `gestosChat`, `hacerGesto`) y qué llama el bucle del motor en cada frame. Regla: **un archivo común nunca
usa un nombre del motor** (`vrm`, `camera`, `getB`, `_mixer`...), solo `motor.*`
y lo de otros archivos comunes. La voz suena en `voz.js` para los dos motores; cada
motor mueve su boca leyendo `_calcularEstadoViseme()`.

Orden de carga (`web/rem_avatar.html`): comunes de base → motor (cerrado por
`motor_vrm.js` o `motor_live2d.js`) → interfaz común y `ws.js`. `tests/test_live2d.py`
comprueba la regla de arriba y que los dos motores publiquen las mismas claves.

## Archivos

**Comunes** (a los dos motores):

| Archivo | Qué tiene |
|---|---|
| `comun.js` | `estado` del avatar, `lerp`/`clamp`, `fetchConReintentos` |
| `config.js` | Modo (ventana/escritorio) y `FIJADO` (escritorio fijado en la esquina), `CONFIG` y selección de modelo |
| `vigilancia.js` | `cicloDeFrame()`: el frame en try/catch, latido «[Bucle] vivo» + `latido_pagina` a Python, aviso de «sin frames» y errores de la página |
| `vtubing.js` | El botón «VTubing»: estado de la cámara (`vtubing_estado`), `pedirVtubing(accion)`, `alVtubing(fn)` para los botones, y cada pose (`rastreo`) a `motor.rastreo(d)`. El motor Live2D la copia (`motor_live2d.js`, "VTUBING"); el 3D aún no (`rastreoSoportado: false`) |
| `voz.js` | La voz: cola de frases en un `<audio>`, `voz_estado`/`voz_sonando` al servidor, nubes, sonidos del micrófono, línea de tiempo del lipsync y `hayVozSonando()` |
| `chat_local.js` | Anfitrión del panel de chat en la página del avatar |
| `panel_chat.js` / `panel_chat.css` | Panel de chat (el historial de la ventana y `web/rem_chat_ventana.html`); lo que depende del avatar lo da `anfitrionChat()`; devuelve un control para montarlo en otra disposición |
| `ui_ventana.js` / `ui_ventana.css` | Solo ventana: barra de iconos, burbuja de entrada, historial (Ctrl+H), aviso breve y nubes de diálogo junto a la cabeza (`motor.cabeza()`) |
| `chat_remoto.js` | Solo `web/rem_chat_ventana.html`: su WebSocket (rol `chat`) y su anfitrión |
| `overlay_ui.js` | Caja de texto e indicador del escritorio fijado en la esquina (el antiguo modo overlay) |
| `escritorio_ui.js` / `escritorio.css` | Modo escritorio: inclinación al arrastrar (como números), región de clic (`motor.cajasCuerpo()`), reacciones, botones, menú, burbuja y fijar en la esquina |
| `menu_ventana.js` | Menú del clic derecho de la ventana (cambiar de modo, abrir panel, cerrar) |
| `temas.css` | Los tres temas (Synthwave, Cristal, Yoru) como tokens `--t-*`; los usan el chat, el escritorio y `web/rem_panel.html` |
| `ws.js` | WebSocket con `yoru/servidor/rem_avatar_server.py` |

**Motor 3D** (VRM):

| Archivo | Qué tiene |
|---|---|
| `dependencias.mjs` | Imports de three, GLTFLoader, three-vrm y three-vrm-animation (vendorizados) |
| `escena.js` | Renderer, escena y encuadre (en ventana lo delega en `escena_ventana.js`) |
| `escena_ventana.js` | Solo ventana: el cuarto pintado (noche/atardecer por la hora, fundido), Yoru de pie sobre su suelo con sombra de contacto, parallax, luces a juego y el post-procesado (calidad alta/baja) |
| `modelo.js` | Carga del VRM, cambio de modelo en caliente, helpers de huesos/expresiones |
| `cara.js` | Expresiones, parpadeo y visemas (la boca, leyendo la línea de tiempo de `voz.js`) |
| `cuerpo.js` | Mirada, springs, pose procedural, ruido Perlin, peso, saccades, dedos |
| `clips.js` | Clips VRMA: carga, catálogo, mixer, mezcla y puente de pose |
| `director.js` | Director de animación: ruleta de reposo, bailes, saludo, emoción |
| `escritorio_vrm.js` | El cuerpo en el modo escritorio: cajas de la región por los huesos, punto agarrado, inclinación aplicada al VRM, pose de colgada y mirada al cursor |
| `motor_vrm.js` | `window.motor` del 3D (el contrato) y el disparo manual de clips |
| `bucle.js` | `animate()` y resize |

**Motor Live2D** (`?motor=live2d`; librerías en `vendor/pixi/` y el Cubism Core en `vendor/live2d/`):

| Archivo | Qué tiene |
|---|---|
| `l2d_previo.js` | `process.env` falso que pixi-live2d-display necesita antes de cargar |
| `l2d_parches.js` | Arreglos de pixi-live2d-display 0.5.0-beta: modelos sin máscaras (shizuku) y nombres de archivo con `#`/`?` (cyrene) |
| `l2d_escena.js` | Solo ventana: el cuarto pintado detrás (dos `<div>` con los fondos, cover, noche/atardecer, fundido, parallax); `aPantalla(u, v)` para colocar la figura |
| `motor_live2d.js` | `window.motor` del Live2D: carga con reintentos y ficha (`models/live2d/<carpeta>/yoru.json`), figura y cara MEDIDAS al cargar (la cara: vértices que se mueven al cerrar los ojos), encuadre (ventana pisando el cuarto, escritorio entero, fijado a medio cuerpo), parpadeo propio si el modelo no tiene grupo EyeBlink, mirada al cursor, inclinación al arrastrar, región de clic por los píxeles que se ven, boca con el timeline de visemas (vocales o abrir + forma) emociones por la ficha (expresión del modelo o cara por parámetros) y movimientos por la ficha (hablar según la emoción, escuchar, gestos, toques por zona) |

**Modelos koro** (`?motor=live2d` con un `.koro.bin`; el cargador elige la lista `koro`, sin el
Cubism Core ni pixi-live2d-display):

| Archivo | Qué tiene |
|---|---|
| `koro.js` | Motor propio para marionetas 2D por piezas en un solo archivo (`.koro.bin`: los datos de un moc3 de Cubism 4.2 en JSON + un binario codificado "s4d8"): parámetros y keyforms, deformadores warp/rotación encadenados, blend shapes, glue, física (formato physics3), movimientos (motion3), expresiones y el dibujo en WebGL con máscaras por stencil. `Koro.desdePixi()` devuelve un objeto de pixi con la misma cara que un modelo de pixi-live2d-display, así que `motor_live2d.js` lo usa sin saber la diferencia (además de `l2d_escena.js` y `motor_live2d.js`) |

El modo escritorio (`?modo=escritorio`, `&fijo=1` fijado en la esquina; `?modo=overlay` es un
alias de fijado) usa esta misma página con `escritorio_ui.js` en vez del panel; ver "Modo
escritorio" y "Lanzador Yoru y escritorio fijado" en CLAUDE.md.
