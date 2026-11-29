# Escena pintada del modo ventana (2026-11-21, rama `feat/escena-ghibli`)

Rama desde `main` (`875547f`). Rediseño visual del modo **ventana**; el modo escritorio no se toca
(comprobado: arranca igual, transparente, sin errores). Sin push; el diff se enseña antes de cada
commit. Pruebas siempre en `tests/entorno_aislado.sh` + Hyprland anidado (`tests/anidado.lua`):
"archivos reales intactos" al cerrar.

## Qué hay

- **Fondo pintado** (`web/avatar/escena_ventana.js`): `web/fondos/cuarto_noche.jpg` y
  `cuarto_atardecer.jpg` (los PNG de 3344×1882 que pasó Esteban, a 2560 px y JPEG q88: ~850 KB
  cada uno; el framebuffer está topado a ~1,6 Mpx). Atardecer de 17 a 19 h, noche el resto,
  fundido de 2,5 s; botón en la barra (auto → noche → atardecer) y en el panel (Apariencia).
  Fuera el suelo synthwave.
- **Yoru de pie en el suelo**: cámara fija con 7° de picado; los pies caen en el punto (0,47, 0,885)
  de la imagen y el tramo head→pies mide 0,50 del alto de la imagen, en cualquier tamaño de
  ventana (el fondo va tipo *cover*). Sombra de contacto: halo + núcleo bajo cada pie, se apaga si
  el pie se levanta. Parallax del fondo con el ratón (≤0,45 %) o deriva lenta si no se mueve.
- **Luces** a juego (noche: monitores fríos + lámpara cálida; atardecer: sol dorado lateral).
- **Post-procesado** (calidad alta): contorno suave, líneas interiores, tinte cálido, papel y
  viñeta, sobre la imagen (no sobre el MToon): vale para los 4 VRM y los futuros. Calidad baja: sin
  render target ni post. Interruptor en el panel (Apariencia), preferencia `apariencia.calidad`.
- **Interfaz**: barra de iconos (IA/Eco, modelo, bailar, voz, fondo, historial, borrar), burbuja de
  entrada que se abre al pulsar o al teclear (micrófono dentro), historial con Ctrl+H, aviso breve al
  cambiar de modelo/modo.
- **Nubes**: una por oración, cuando empieza a sonar su audio (el WS `audio` lleva ahora `texto`),
  máx. 3, se van 4 s tras su audio; sin voz, al llegar el texto. Nube del usuario (2 s), "…"
  pensando, errores en nube distinta junto a la entrada.

## Decisiones dudosas (se eligió lo conservador)

- **`RUTA_IMAGENES` no venía definida**; las dos imágenes estaban pegadas en la conversación (1 =
  noche, 2 = atardecer), así que se hicieron las 4 secciones en orden. El fondo plano oscuro
  provisional quedó como respaldo si faltan los archivos.
- **Los fondos no se versionan** (`.gitignore`: `web/fondos/*` salvo su README). El repo es público
  y no consta la licencia de las imágenes (llevan pósters de personajes). Sin ellas, fondo plano.
- **Parallax**: sin mapa de profundidad, solo se mueve el fondo; el suelo se mueve igual que la
  pared, así que los pies "resbalan" como mucho ~4 px. Por eso la amplitud es pequeña (0,45 %).
- **El fondo elegido y la calidad son preferencias del servidor** (`apariencia.escena`,
  `apariencia.calidad`, base `config.toml [apariencia]`), no `localStorage`: así el panel los ve y
  sobreviven a reinicios igual que el tema.
- **Calidad alta por defecto**: cabe (ver VRAM). La ventana dibuja en la iGPU Intel, no en la NVIDIA.
- **Errores**: nube rosa con borde discontinuo junto a la burbuja de entrada, no junto a la
  cabeza, para que no parezca algo que dice Yoru.
- **La confirmación de `apagar_pc`** abre el historial solo (los botones Sí/No viven ahí).
- **Avisos de sistema** (veredictos del micrófono, respaldo del LLM) van al aviso breve de arriba y
  al historial; las frases de aviso con voz salen además como nubes (traen `texto`).
- **Tipografía redondeada sin red**: pila `Nunito, Quicksand, Varela Round, Rubik, …`; en esta
  máquina solo está Rubik instalada, que es la que se ve.
- **Escribir al teclear**: cualquier tecla imprimible (sin Ctrl/Alt) abre la burbuja con esa letra.
  La burbuja se cierra al perder el foco si está vacía y el micrófono no graba; tras enviar, el
  input vuelve a enfocarse al terminar el turno (sigue abierta mientras se conversa).

## Verificación (2026-11-21, en batería, Hyprland anidado)

Capturas revisadas una a una (en el scratchpad de la sesión, no en el repo): atardecer y noche,
respuesta larga (3 nubes, la 4.ª desplaza a la primera), historial abierto, burbuja abierta,
fundido a mitad, nube de error, ventana vertical (866×996) y apaisada (880×495).

- **Pies en el suelo con 4 modelos** (Neru, LS15, Lili, Noir; VRM 0.x y 1.0): los cuatro pisan la
  misma línea con su sombra, y las nubes quedan a la derecha de la cara sin taparla.
- **Fallo encontrado y arreglado**: tras reiniciar con la voz apagada, la ventana creía que la voz
  estaba activa (el panel arranca en `true`) y las nubes esperaban un audio que no llegaba; ahora
  la preferencia `voz.activa` del `prefs_estado` la sincroniza.
- **No reproducido**: en una corrida, el turno Eco mandado justo tras cambiar a Lili no pintó
  nubes (el servidor no lo registró); al repetirlo salió bien. Sin causa encontrada.
- **VRAM con el respaldo de Ollama forzado** (`REM_GROQ_URL` a un puerto cerrado; carga en frío
  9,8 s, en batería): **3580 de 4096 MiB, calidad alta y baja igual**; en `nvidia-smi` solo
  `llama-server` (3572 MiB). La escena no ocupa nada en la NVIDIA: cabe, calidad alta por defecto.
- Tests: los 6 de `tests/` pasan; `node --check` de todo `web/avatar/` y `py_compile` OK.

# Notas de la sesión 2026-11-19 (rama `mejoras/2026-11-19`)

Sesión sin supervisión. Rama creada desde `main` (`2c07ada`). Commits en la rama, sin push.

**Commits y reglas**: la memoria del proyecto dice "enseñar el diff y esperar el ok antes de cada
commit", pero el pedido de esta sesión dice explícitamente "commits sí, push NO" y que no esté
nadie: se commitea en la rama sin esperar (todo queda revisable en la rama antes de fusionar). Sin
líneas de Claude/Anthropic en los mensajes (regla de CLAUDE.md).

**Condiciones de la máquina al empezar**: portátil **en batería** (`/sys/class/power_supply/AC*/online = 0`),
GPU en P8 en reposo. Según CLAUDE.md, en batería la GPU cae a P5 y los tok/s bajan ~3×: **todas las
cifras de tok/s de esta sesión son en batería salvo que se diga otra cosa** y no son comparables con
las de `config.toml` (medidas con corriente).

## Resumen

### Antes / después (latencia y VRAM)

Las dos columnas principales son **con el cargador puesto** (GPU en P0) y la misma máquina y hora: el
"antes" es `main` (`2c07ada`) en un worktree aparte con el mismo banco, el "después" es esta rama.
Mediana (peor) de 3 corridas × 5 prompts en caliente; frío = 3 turnos con el modelo descargado antes.
Sin la ventana abierta (la ventana no usa la NVIDIA: WebGL va por la iGPU Intel).

| Métrica | Antes (`main`, corriente) | Después (rama, corriente) | Línea base en batería (rama) |
|---|---|---|---|
| Carga del modelo, frío | 6,74 s (6,76) | 6,94 s (7,16) | 3,73 s (3,99) |
| Primer token, frío | 7,99 s (8,02) | 8,28 s (8,54) | 5,40 s (6,21) |
| Primer token, caliente | 0,48 s (0,63) | 0,49 s (0,63) | 1,49 s (3,87) |
| Generación, caliente | 44,0 tok/s (19,1) | 46,6 tok/s (25,6) | 3,0 tok/s (1,9) |
| Primera oración, caliente | 0,74 s (0,96) | 0,90 s (1,31) | 6,35 s (10,76) |
| Piper por oración | 0,27 s (0,91) | 0,31 s (1,07) | 0,33 s (1,15) |
| Primer audio listo, caliente | 1,06 s (1,40) | 1,22 s (1,85) | 6,64 s (11,28) |
| Primera boca (estimada), caliente | 1,12 s (1,48) | 1,29 s (1,89) | 6,73 s (11,33) |
| STT, 4,47 s de audio | 2,16 s (2,17) | 2,52 s (2,75) | 2,57 s (2,75) |
| Prompt de un turno | ~1300 tok | ~1480 tok | ~1480 tok |
| VRAM con el modelo cargado | 3695 MiB, 401 libres | 3695 MiB, 401 libres | 3695 MiB, 401 libres |

Lectura honesta: **la latencia no cambió** (las diferencias entre antes y después están dentro de la
variación entre corridas: temperatura 0,7, y cada respuesta tiene otra primera oración). No se hizo
ninguna optimización de latencia: la fase 3 confirmó que `num_gpu = 99`, que ya estaba, es el mejor
valor que cabe. El prompt creció ~180 tokens por la regla de «go-shujin-sama» (fase 1); en caliente
va cacheado y no se nota (prompt evaluado en 0,26 s en los dos), en frío cuesta ~0,1 s. Lo que sí
manda es la energía: en batería todo es 5-6 veces más lento. La carga en frío salió más rápida en
batería (3,7 frente a 6,9 s): no se investigó (puede ser la caché de páginas del disco o cómo Ollama
lee el modelo); no afecta al uso normal porque la app precarga el modelo al arrancar.

Resultados completos en `bancos/resultados/` (`*_linea_base`, `*_ngpu{24,28,32,99}_ventana`,
`*_antes_main_con_corriente`, `*_final_con_corriente`).

### Commits de la rama (`mejoras/2026-11-19`, desde `main` 2c07ada)

| Fase | Commit | Qué |
|---|---|---|
| 0 y 1 | `8588aa4` | Supuestos; «go-shujin-sama» con burla, conversión fonética, README y panel hablan de Yoru |
| 2 | `1657bdb` | `bancos/latencia.py` y la línea base |
| 3 | `0fbede2` | Banco con errores por turno; recalibración de `num_gpu` (se queda en 99) |
| 5 | `4039468` | Carrera de los dos `stop` del PTT + test, log al soltar el arrastre, reintentos de red |
| 4 | `e96877a` | Una sola three (0.169.0) para la página y three-vrm |
| 6 | `c9b6f33` | Visemas por el nombre real del morph, índice como respaldo |
| 7 | `1c2248b` | `web/`, `herramientas/`, `bancos/banco_wer.py` |
| 8 | `d2cf453` | Tests nuevos, bancos finales, estas notas (más este ajuste de la tabla) |

(La fase 5 se commiteó antes que la 4 y la 6 porque la batería bajó al 17 % y se priorizó dejar
commiteado lo terminado.)

### Decisiones tomadas (y por qué)

- Commits sin esperar el ok, porque el pedido de esta sesión lo dice explícitamente (la regla habitual
  de CLAUDE.md es enseñar el diff antes). Sin líneas de Claude/Anthropic en los mensajes. Sin push.
- Fase 1: se usa la grafía pedida «goshuyín sama» aunque espeak la lea /gosuˈʝin/ (sin "sh").
- Fase 2: la primera boca se **estima** desde el timeline (la página no reporta cuándo se mueve);
  tok/s se estima con los deltas cuando el tope de oraciones corta el stream.
- Fase 3: se queda 99 (el más alto, cumple el criterio). Las cifras de tok/s en batería no sirven
  para elegir; se usó la VRAM y los errores.
- Fase 4: unificar en 0.169.0 (ya vendorizada, la de la página) y no en 0.164.1 (habría que bajar
  otro GLTFLoader). Riesgo aceptado: fuera del rango que declara three-vrm 2.1.3; se ve igual.
- Fase 5: estado nuevo `deteniendo` (interno) en vez de reutilizar `transcribiendo`, para no mentir a
  `_ptt_motivo_ocupada()`; al segundo stop se le contesta `transcribiendo` porque la UI no conoce el
  estado nuevo. Reintentos solo ante fallos de red, no ante un HTTP de error.
- Fase 6: la tabla por nombre usa las mismas proporciones que la autodetección (no se "mejoró" el
  mapeo de consonantes, para no cambiar cómo se ve la boca sin poder compararlo bien).
- Fase 7: los módulos de Python y los puntos de entrada no se mueven (ver el plan); no se borró nada
  fuera de los dos archivos de three 0.164.1.
- No se encendió la pantalla de la sesión real cuando dejó de dar frames (habría sido tocar su escritorio).

### Lo que falló o queda pendiente

- **Batería**: la sesión empezó en batería y bajó del 68 % al 17 %; luego se conectó el cargador.
  Las corridas de las fases 2 y 3 son en batería (sirven para VRAM y errores, no para tok/s).
- La corrida de `num_gpu = 24` midió mal su pico de VRAM (arreglado en el banco para las siguientes);
  no se repitió.
- No se midió el primer movimiento de boca real en la página (solo estimado).
- STT: Whisper oye «Oye» como «Oche» a veces y «roguelike» como «roguelique»/«rock'n'roll»; es el
  pendiente del `initial_prompt` de CLAUDE.md (grabar con la voz de Esteban), no se tocó.
- El congelamiento del 10 nov sigue sin diagnóstico (no volvió a pasar en los logs disponibles).
- Fase 1: "Tú eres el que me paga" (1 de 10) invierte la relación; si se repite, añadir un ejemplo.

### Lo que tienes que cambiar fuera del repo

**Nada obligatorio.** La reorganización no movió ningún punto de entrada, así que los binds de
`rem_ptt.py` (SUPER+H), el de `rem_escritorio.py alternar`, la `windowrule` de `rem_chat.py`, los
`.desktop` instalados y `lanzadores/` siguen valiendo tal cual. Solo:
- Si tenías la página del avatar guardada en un navegador o en una herramienta:
  `http://localhost:18765/web/rem_avatar.html` (antes `/rem_avatar.html`); el panel es
  `/web/rem_panel.html`.
- Opcional, limpieza (no se hizo): `git branch -d feat/modo-overlay-stt ventana-animacion-natural`,
  `git push origin --delete ventana-animacion-natural`, y borrar `rmvpe.pt`, `hubert_base.pt` y
  `models/Rem_600e_6600s/` (~420 MB sin uso).

## Fase 0 — Supuestos

- **RVC no se carga en ningún punto.** `grep -i 'rvc|fairseq|hubert|rmvpe'` sobre todo el Python,
  TOML, JS, HTML, shell y `requirements.txt` (fuera de `venv/`, `vendor/`, `notas_fase2/`): cero
  coincidencias. Quedan solo archivos en disco sin uso: `rmvpe.pt`, `hubert_base.pt`,
  `models/Rem_600e_6600s/` (ignorados por git).
- **Piper corre en CPU.** `habla._obtener_voz()` llama `PiperVoice.load(ruta, include_alignments=True)`
  sin `use_cuda` (por defecto `False` → `CPUExecutionProvider`). Además el `onnxruntime` 1.23.2 del
  venv solo trae `['AzureExecutionProvider', 'CPUExecutionProvider']`: no podría usar CUDA aunque se
  pidiera.
- **Contradicciones con el plan, y cómo se adaptó**:
  - *num_gpu*: el plan dice "24 (el actual)", pero `config.toml` ya tiene `num_gpu = 99` (las 32
    capas + salida + proyector de visión), con una tabla de calibración medida con la ventana abierta
    (99 → 3572 MiB pico, ~520 MiB libres). La fase 3 se convierte en **re-verificar** 24/28/32/99 con
    el criterio del plan (10 turnos sin OOM/500 y ≥ ~300 MiB libres) y quedarse con el más alto que
    cumpla.
  - *Modelos VRM*: el plan nombra `rem_naenae` y `rem`; salieron del proyecto el 2026-11-04 (respaldo
    en `~/Descargas/rem_respaldo/`). En `models/vrm/` hay `neru`, `ls15`, `lili`, `noir`: la fase 6
    se verifica con esos cuatro.
  - *esm.sh*: la página ya no pide nada a esm.sh; `vendor/esm/` es un espejo local. Lo pendiente de
    la fase 4 es unificar las dos copias de three (0.164.1 y 0.169.0).

## Fase 1 — Tratamiento al usuario: «go-shujin-sama»

- `personalidad.py`: «sirviente» → «go-shujin-sama» (amo, en japonés), dicho **por burla**. La
  regla del prompt dice explícitamente "NUNCA con sumisión de maid" y trae 3 ejemplos de cómo sí
  ("Qué pregunta tan básica, go-shujin-sama.", "…Te lo explico despacio, ya que go-shujin-sama no da
  para más.", "Claro, go-shujin-sama. Como si tu opinión importara.") y 2 de cómo no ("A sus órdenes…",
  "¿En qué puedo servirle…?").
- `ejemplos_tono.py`: los 4 ejemplos que decían «sirviente» ahora dicen «go-shujin-sama» en tono de
  burla ("Go-shujin-sama se digna a aparecer. Llegas tarde…", "…tampoco eres un go-shujin-sama tan
  inútil."). La instrucción del modo serio dice "sin llamarlo go-shujin-sama".
- `frases_escritorio.json` (reacciones y avisos con voz): mismo cambio, 9 frases; `cache_frases/` se
  regenera sola al arrancar (la clave es el texto). `avatar/escritorio_ui.js`: la regla de "nunca en
  dos reacciones seguidas" ahora busca `shujin`.
- `chat_sesion._para_voz()`: `ご主人様`/`ご主人さま`/`go-shujin-sama` (con o sin guiones o espacios,
  sin distinguir mayúsculas) → «goshuyín sama». Test nuevo `test_go_shujin_sama_para_voz`.
  **Ojo**: espeak "es" lee «goshuyín» como /gosuˈʝin/ (la h es muda: «gosuyín»), medido con
  `voz.phonemize()`. Se dejó la forma pedida; si se quiere el sonido /ʃ/ habría que probar otra
  grafía («go-shujin» crudo da /goʃuxin/, con jota).
- README: título, intro, voz, avatar (los modelos actuales, no los de Rem), presupuesto de VRAM
  (`num_gpu = 99`, ya no 24) y dirección de la personalidad hablan de Yoru. Pestaña Personalidad
  del panel: descripción de Yoru (decía "Cómo habla Rem: tu nombre…", pero la pestaña no tiene
  opciones).

**5 turnos de prueba × 2 rondas** (Ollama, en batería, `procesar_turno` sin voz, sesión nueva por
turno; script en el scratchpad, no versionado):

| Mensaje | Ronda 1 | Ronda 2 |
|---|---|---|
| hola yoru | "…otra vez. Go-shujin-sama se ha vuelto adicto a que yo esté aquí." | "…otra vez. No me tires la pelota al suelo, go-shujin-sama." |
| ¿me ayudas con un bug de python? | "Claro, go-shujin-sama. Es un problema de lógica básica, no de skill issue. Déjame ver el código." | "…si es un skill issue por tu parte, claro…" (sin el título) |
| eres la mejor, gracias | "…no seas tan tonto. Yo soy la única que te da techo y PC. Tú eres el que me paga." (sin título) | sin título |
| creo que la tierra es plana | "Skill issue, go-shujin-sama. La tierra es redonda…" | "Skill issue, go-shujin-sama. La evidencia no es negociable…" |
| ¿qué anime me recomiendas? | "No te lo digo por ti, go-shujin-sama…" | sin título |

Lo usa en 6 de 10, **siempre con burla o superioridad; ninguna vez sumiso**. El más cercano a
servicial es "Claro, go-shujin-sama… Déjame ver el código", que se lee como condescendiente. Defectos
que no son de esta fase: "Tú eres el que me paga" invierte la relación (1/10) y las recomendaciones de
anime son inventadas o mal clasificadas.

## Fase 2 — Banco de latencia (línea base)

`bancos/latencia.py` (reutilizable; `--etiqueta`, `--num-gpu`, `--corridas`, `--sin-frio`,
`--sin-stt`). No abre la app ni toca puertos ni datos de ejecución: usa el mismo turno que la app
(`chat_sesion.procesar_turno()` con el provider de `config.toml`, sesión nueva por turno, sin memoria
larga) y la misma síntesis (`habla.sintetizar`). Mide por turno: carga del modelo (frío = modelo
descargado con `keep_alive: 0` antes del turno), evaluación del prompt, primer token, tok/s, primera
oración completa, Piper por oración y su factor de tiempo real, primer audio listo, primera boca
**estimada** (primer audio + el primer visema no-silencio de su timeline; no incluye los 0,07-0,08 s
que tarda la página en empezar a sonar, medidos antes en la app) y respuesta completa; STT con un WAV
de Piper; VRAM con `nvidia-smi` cada 0,25 s por tramo. 5 prompts fijos (dos cortos, uno medio, dos
largos), 3 corridas, mediana y peor caso. Salida: `bancos/resultados/<fecha>_<etiqueta>.md|.json`.

Decisiones:
- **"Primer movimiento de boca" se estima** en vez de medirlo en el frontend: la página no le manda
  al servidor cuándo empieza a moverse la boca (solo `voz_sonando` al `playing`, que ya mide
  `[PTT] medición` en la app). Medirlo de verdad exige la app abierta y no aporta: la boca arranca en
  el primer visema del timeline, que el banco sí conoce.
- **tok/s**: el tope de 3 oraciones corta el stream y esos turnos no traen `usage` de Ollama; ahí se
  estima con los deltas (≈1 token cada uno) y la tabla por turno dice el origen (`ollama`/`deltas`).

**Línea base** (`bancos/resultados/2026-11-19_2016_linea_base.md`, `num_gpu = 99`, **en batería
55-68 %**, sin la ventana abierta):

| | Mediana | Peor |
|---|---|---|
| Carga del modelo (frío) | 3,73 s | 3,99 s |
| Primer token (frío / caliente) | 5,40 / 1,49 s | 6,21 / 3,87 s |
| tok/s (caliente) | 2,99 | 1,93 |
| Primera oración (caliente) | 6,35 s | 10,76 s |
| Piper por oración (caliente) | 0,33 s (0,11× tiempo real) | 1,15 s |
| Primer audio listo (frío / caliente) | 5,83 / 6,64 s | 7,28 / 11,28 s |
| STT, 4,47 s de audio | 2,57 s (0,58×) | 2,75 s |
| VRAM con el modelo cargado | 3695 MiB pico | 401 MiB libres |

**Ojo con estas cifras**: en batería la GPU cae a P5 (memoria a 810 MHz) y la generación baja a 2-7
tok/s, frente a 50,6-52,4 con corriente (tabla de `config.toml`). El primer turno en frío da 38 tok/s
porque la GPU arranca en P3 y tarda unos segundos en bajar. Toda la latencia de esta sesión está
dominada por eso; para comparar de verdad hay que repetir el banco con el cargador puesto
(`venv/bin/python bancos/latencia.py --etiqueta con_corriente`). La VRAM sí es comparable.
STT: «Oye Yoru, ¿me recomiendas un roguelike…» → «Oye, Yoru, me recomiendas un roguelique…».

## Fase 7 — Reorganización: plan (escrito antes de mover nada)

Criterio conservador: **los módulos de Python se quedan en la raíz**. Se importan con nombres planos
(`import config`, `import habla`…) en 88 sitios, 59 de ellos dentro de funciones (imports perezosos);
pasarlos a un paquete obligaría a reescribir todos esos imports y un error en uno perezoso solo
saltaría en tiempo de ejecución, en un camino poco usado. Eso choca con "nada de reescrituras
grandes". Tampoco se mueven los puntos de entrada: los nombran los binds de Hyprland, los lanzadores
y los `.desktop` ya instalados. Lo que se agrupa es lo que no se importa:

```
Rem/
├── rem_chat.py  rem_panel.py  rem_ptt.py  rem_escritorio.py  bench_chat.py   (entradas: igual)
├── config.py  config.toml  requirements.txt  frases_escritorio.json         (igual)
├── acciones.py  chat_sesion.py  escritorio.py  frases_voz.py  habla.py  lipsync.py
│   modelos_vrm.py  personalidad.py  ejemplos_tono.py  preferencias.py
│   rem_avatar_server.py  tokens_contexto.py  webview_comun.py                (módulos: igual)
├── llm/  stt/                                                               (igual)
├── web/                         NUEVO: lo que el HTTP sirve como página
│   ├── rem_avatar.html          ← rem_avatar.html
│   ├── rem_chat_ventana.html    ← rem_chat_ventana.html
│   ├── rem_panel.html           ← rem_panel.html
│   └── avatar/                  ← avatar/   (todo el JS y CSS del frontend)
├── herramientas/                NUEVO: utilidades de desarrollo, nada de la app las importa
│   ├── catalogo_animaciones.py  ← catalogo_animaciones.py
│   └── dump_vrm.py              ← dump_vrm.py
├── bancos/
│   ├── latencia.py
│   ├── banco_wer.py             ← tests/banco_wer.py   (es un banco, no un test)
│   └── resultados/
├── tests/                       solo tests + entorno_aislado.sh + anidado.lua
├── lanzadores/  hooks/  vendor/  models/  Animaciones/  notas_fase2/          (igual)
```

| Archivo viejo | Archivo nuevo |
|---|---|
| `rem_avatar.html` | `web/rem_avatar.html` (URL `/web/rem_avatar.html`) |
| `rem_chat_ventana.html` | `web/rem_chat_ventana.html` |
| `rem_panel.html` | `web/rem_panel.html` |
| `avatar/*` | `web/avatar/*` (URLs `/web/avatar/…`) |
| `catalogo_animaciones.py` | `herramientas/catalogo_animaciones.py` |
| `dump_vrm.py` | `herramientas/dump_vrm.py` |
| `tests/banco_wer.py` | `bancos/banco_wer.py` |

Referencias a actualizar: URLs en `rem_avatar_server.py` (`url_avatar`, `url_chat`), `rem_panel.py`,
`bench_chat.py`; `<script>`/`<link>` de las tres páginas; `BASE_DIR` de las dos herramientas (sube un
nivel); CLAUDE.md, README.md, `avatar/README.md`, `Animaciones/README.md`, `vendor/README.md`,
`.vscode/launch.json`. Lo de `/vendor/…`, `/Animaciones/…`, `/models/…`, `/frases_escritorio.json` y
`/tmp_audio/…` no cambia (siguen en la raíz).

## Fase 3 — Recalibrar num_gpu (con la ventana abierta)

`rem_chat.py --modo ventana` abierto en el Hyprland anidado (entorno aislado) y, a la vez,
`bancos/latencia.py --num-gpu N --corridas 2 --sin-frio --sin-stt`: 1 turno de calentamiento + **10
turnos seguidos** por valor (5 prompts × 2). Criterio: 0 errores 500/OOM y ≥ ~300 MiB libres.

| num_gpu | Errores en 10 turnos | VRAM pico (MiB) | Libre mínimo (MiB) | `size_vram` de Ollama | tok/s (batería) |
|---|---|---|---|---|---|
| 24 | 0 | (*) | (*) | 2322 MB | 3,0 |
| 28 | 0 | 2709 | 1387 | 2612 MB | 3,0 |
| 32 | 0 | 2985 | 1111 | 2900 MB | 2,9 |
| **99** (actual) | 0 | **3695** | **401** | 2965 MB | 2,8 |

(*) La corrida de 24 fue la primera: su tramo de VRAM empezaba antes de que Ollama recargara el
modelo y midió el pico de la carga anterior (99, la de la app). Se arregló en el banco (tramo
"calentamiento" aparte) para las demás; 24 no se repitió por la batería (ver abajo), pero con 28 ya
sobra margen y 24 solo puede usar menos.

**Decisión: se queda `num_gpu = 99`** (`config.toml` sin cambios): es el valor más alto y cumple
(10/10 turnos sin error, 401 MiB libres ≥ 300). Coincide con la tabla ya documentada en
`config.toml` (3572 MiB pico; hoy 3695 con la ventana y la app de la prueba). Los tok/s de esta tabla
no sirven para elegir: todo fue en batería (46 % → 23 % durante el banco), con la GPU limitada en P5,
y las cuatro configuraciones dan ~3 tok/s. La ventaja de 99 sobre 24 con corriente (~51 frente a ~26
tok/s) es la de la tabla de `config.toml`. El banco "después" de esta fase es la corrida de 99
(`bancos/resultados/2026-11-19_2031_ngpu99_ventana.md`).

**Batería**: el portátil bajó del 68 % al 23 % en ~25 min de bancos con la GPU. Desde aquí se evitó
todo lo que carga la GPU salvo lo imprescindible.

## Fase 5 — Estabilidad

- **Carrera de los dos `stop` del push-to-talk** (`rem_avatar_server._ptt_detener`): el estado seguía
  en `"grabando"` durante el `await asyncio.to_thread(grabador.detener)`; un segundo stop en ese hueco
  pasaba el chequeo y reventaba con `AttributeError: 'NoneType' object has no attribute 'detener'`.
  **Pasó de verdad**: el `rem_chat.log` real del 14 nov lo tiene 3 veces (`Task exception was never
  retrieved … _ptt_stop_de`), con SUPER+H (el `bindrt` de soltar Super manda un segundo stop). Arreglo:
  estado nuevo `"deteniendo"`, marcado **antes** del primer await; un stop que llega entonces contesta
  `ptt_estado: transcribiendo` con la nota "ya se está cerrando el micrófono" (rem_ptt.py siempre
  espera una respuesta) y no hace nada más. Además, si `grabador.detener()` lanza, el estado vuelve a
  `idle` (antes se habría quedado colgado). `_ptt_motivo_ocupada()` y el bloqueo de escribir mientras
  se graba conocen el estado nuevo. Test nuevo `tests/test_ptt_carrera.py` (dos stop con `gather`, uno
  escalonado en el hueco, y fallo al cerrar); **comprobado que falla con el código de `main`** (el
  segundo stop da el `AttributeError`) y pasa con el nuevo.
- **Log al soltar cada arrastre** (`escritorio.py`): la línea `arrastre:` ahora lleva monitor,
  márgenes, tamaño de la capa y la región de clic (número de cajas y su caja envolvente), y 0,5 s
  después otra línea `tras soltar (0,5 s): …` con la región ya recalculada para la posición nueva
  (la del instante de soltar todavía es la de durante el arrastre). Es lo que pedía el pendiente de
  CLAUDE.md para cruzar con un cuelgue que empiece justo tras soltar.
- **Crash del proceso de red de WebKit**: en el `rem_chat.log` real (sesión del 14 nov, la última)
  no aparece ningún `Network process crashed`, `internallyFailedLoad` ni `[VRM] error`; tampoco en
  `lanzadores/logs/`. Las sesiones de prueba de hoy (ventana, varias recargas) tampoco. Con una sola
  sesión real en el log no se puede decir que ya no pase; lo honesto es "no se ha vuelto a ver". La
  página nunca dependió de la CDN en tiempo de ejecución desde el vendorizado, así que quitar la CDN
  no cambia nada para este crash.
- **Reintentos: qué cubrían y qué no.** WS del avatar y del chat: se reconectan siempre (sin tope). VRM:
  8 intentos con espera exponencial (máx. 8 s) y luego se rinde. **No cubiertos** (arreglados de forma
  acotada): (1) `Animaciones/catalogo.json` se pedía una sola vez: si fallaba, la sesión entera sin
  clips; (2) `frases_escritorio.json`, igual: sin frases de reacción toda la sesión; (3) un `.vrma` cuya
  descarga fallaba por red quedaba en `_clipsFallidos` y fuera del repertorio para toda la sesión.
  Ahora (1) y (2) usan `fetchConReintentos()` (4 intentos, solo ante fallos de red, no ante un HTTP de
  error), y (3) un error de red no se cachea ni se marca como fallido: el siguiente pedido lo
  reintenta (como ya pasaba con un tiempo agotado). Un 404 o un `.vrma` roto siguen marcándose.
- **Congelamiento del 10 nov**: no hay datos nuevos. El vigilante ya vuelca, si vuelve a pasar,
  `wchan`/`syscall` del hilo principal y las pilas nativas con gdb (commit `2c07ada`); el log del 14 nov
  no tiene ningún `[Vigilante]` ni `[Bucle] sin frames`, así que no volvió a pasar en esa sesión. Con
  el log de arrastre nuevo, la próxima vez se podrá ver si empezó justo tras soltar y con qué región.
  No se aventura diagnóstico.

## Fase 4 — 100 % offline y una sola versión de three

- **Una sola three (0.169.0).** Los bundles vendorizados de `@pixiv/three-vrm@2.1.3` y
  `three-vrm-animation@2.1.3` importaban `three@0.164.1` (lo que esm.sh les resolvía por su peer
  `^0.164.1`); ahora importan `/vendor/esm/three@0.169.0.js`, el mismo módulo que la página y que
  `GLTFLoader`. Se borraron los dos archivos de 0.164.1. `vendor/espejo_esm.py` hace lo mismo al
  regenerar (`THREE = "0.169.0"` y `unificar()` reescribe cualquier import del paquete three). Se
  eligió 0.169.0 y no 0.164.1 porque ya estaba vendorizado con su `GLTFLoader` (0.164.1 habría
  obligado a bajar otro `GLTFLoader` de internet) y porque la página está escrita contra 0.169.
- **Riesgo conocido**: three-vrm 2.1.3 declara `three@^0.164.1` (en 0.x eso es `<0.165`): con 0.169
  queda fuera de su rango declarado. En la app funciona y se ve igual (ver abajo); si algún día se ve
  algo raro en los materiales, revertir el commit de esta fase.
- **Peticiones de red al arrancar**: ninguna URL externa en `web`/HTML/JS/CSS (grep de `http(s)://`
  sin `localhost`/`127.0.0.1`/`w3.org`: 0). Todo sale de `localhost:18765`.
- **Otras dependencias de internet en tiempo de ejecución** (Python): ninguna en la vía por defecto.
  edge-tts y Groq ya no existen. Quedan, como opción o acción del usuario: Claude (`llm/claude.py`,
  solo si `provider = "claude"`), la tool `buscar_en_navegador` (abre el navegador porque se pidió),
  faster-whisper (caché local primero; solo descarga si el modelo falta, una vez) y
  `vendor/espejo_esm.py` (herramienta para regenerar el vendor, no se ejecuta en la app). Ollama es
  `127.0.0.1`.
- **Verificación** (app real en ventana, entorno aislado, Hyprland anidado, `rem_chat.log` de la
  prueba): `Multiple instances of Three.js being imported` aparecía 1 vez antes del cambio y **0**
  después; `[VRM] OK` con las 14 expresiones; catálogo de clips cargado (172 clips, 115 activos);
  turno en Eco con voz: dos audios con `playing` y `play() resuelto`. Capturas antes y
  después (Neru, modo ventana): mismo sombreado MToon, contornos y colores; en la de después está
  sonando un clip VRMA (el saludo, con la mano en «V»), así que los clips también funcionan con la
  three única. Hubo un rato en que no se pudo capturar: la página dejó de recibir frames
  (`[Bucle] sin frames…`, con la página viva) y `grim` se colgaba en el anidado, seguramente porque la
  sesión real apagó la pantalla por inactividad (no se tocó su escritorio para encenderla). Al volver
  la pantalla, las capturas se hicieron sin problema.

## Fase 6 — Morphs por nombre real

- `avatar/cara.js` → `_resolverLipsyncPorPerfil(tabla, gltf)`: cada entrada `{morph, idx?, peso}` se
  resuelve (1) por el **nombre real** de `extras.targetNames`, leído del JSON del glTF con
  `parser.associations` (ya existía `_nombresMorph`); (2) si no, `morph` como clave de
  `morphTargetDictionary` (perfiles viejos); (3) si no, por el índice `idx` de respaldo. Loguea cuántos
  morphs salieron por cada vía y avisa si cae al índice.
- `avatar/config.js`: `VISEMAS_VROID` (Fcl_MTH_A/E/I/O/U por nombre, con su índice 39-43 de respaldo,
  y las mismas proporciones que la autodetección por vocales, afinada a ojo) y entradas en
  `CONFIG.modelos` para los cuatro modelos. Comprobado en el JSON de cada `.vrm`: los cuatro son de
  VRoid y comparten nombres e índices (`Fcl_MTH_*` en 25-43).
- Comprobación automática al cargar (`_compararConVocales`): resuelve también por los binds de las
  expresiones aa/ee/ih/oh/ou (la fuente fiable de qué morph es cada vocal) y compara malla, índice y
  peso uno a uno.
- **Verificado con Neru** (el modelo activo en las pruebas): "7 malla(s) con extras.targetNames;
  morphs resueltos por nombre real 13, por clave 0, por índice de respaldo 0", "el perfil por nombre
  **coincide** con los binds de las vocales", `VÍA ACTIVA: directo (perfil) — 13/15 visemes` (sil y pp
  no llevan morph, a propósito), en las dos arrancadas de la app. Después, con la pantalla de
  vuelta, **los cuatro modelos** cargados en la app (cambio en caliente por `prefs_set`, en el entorno
  aislado): neru, ls15, lili y noir dan "por nombre real 13, por índice de respaldo 0" y "coincide con
  los binds de las vocales". **Capturas de la boca** (8 por modelo durante un turno en Eco con «Mamá,
  papá, ojo, uva…»): en los cuatro la boca se cierra, se abre y se redondea; ninguno empeora, así que
  ninguno necesitó quedarse en el respaldo.
- `rem_naenae` y `rem`, que nombraba el plan, ya no están en el proyecto (ver fase 0).

## Fase 7 — Reorganización: hecho

Hecho tal cual el plan de arriba, con `git mv` (el historial se conserva: `git log --follow`).
Referencias actualizadas: URLs en `rem_avatar_server.py` (`url_avatar`, `url_chat`), `rem_panel.py`,
`bench_chat.py` y `.vscode/launch.json`; los `<script>`/`<link>` de las tres páginas (`/web/avatar/…`);
`BASE_DIR` de `herramientas/catalogo_animaciones.py` (sube un nivel; `--check` sigue dando 172 clips y
14/14 verificados, sin cambiar el catálogo); el uso de `bancos/banco_wer.py`; y todas las menciones en
CLAUDE.md (61), README (sección Estructura reescrita), INSTALL.md, `web/avatar/README.md`,
`Animaciones/README.md`, `vendor/README.md`, `models/README.md` y comentarios del código. El script de
reemplazo no tocó las URLs de los extractos de log de CLAUDE.md (`http://localhost:18765/avatar/…`):
son historia. `.gitignore` no necesitó cambios. Verificado con la app en ventana y en escritorio
(páginas, VRM, catálogo, WS y voz cargan desde `/web/…`, ningún 404).

- **Lo muerto**: no queda ninguna referencia a RVC en el código (grep de `rvc|fairseq|hubert|rmvpe`:
  0 en Python/JS/TOML/shell). Las líneas de `.gitignore` de `rmvpe.pt`, `hubert_base.pt` y
  `models/Rem_600e_6600s/` se dejan: los archivos siguen en disco y así no se suben por error.
  **No se borraron (para Esteban)**: `rmvpe.pt` (173 MB), `hubert_base.pt` (181 MB) y
  `models/Rem_600e_6600s/` (66 MB), sin uso desde que se quitó RVC.
- **Ramas ya fusionadas en `main`** (no se borraron): `feat/modo-overlay-stt` y
  `ventana-animacion-natural` (esta también existe en `origin`). Para borrarlas:
  `git branch -d feat/modo-overlay-stt ventana-animacion-natural` y
  `git push origin --delete ventana-animacion-natural`.
- **Fuera del repo no hay que cambiar nada por la reorganización**: los puntos de entrada
  (`rem_chat.py`, `rem_ptt.py`, `rem_escritorio.py`, `rem_panel.py`) y `lanzadores/` siguen donde
  estaban, así que los binds de Hyprland, la `windowrule` de `rem_chat.py` y los `.desktop` instalados
  siguen valiendo. Solo cambia la URL de la página si la tenías guardada en un navegador:
  `http://localhost:18765/web/rem_avatar.html` (antes `/rem_avatar.html`).

## Fase 8 — Pruebas

- **Tests nuevos**: `tests/test_ptt_carrera.py` (fase 5), `test_go_shujin_sama_para_voz` en
  `tests/test_filtros_texto.py` (fase 1) y `tests/test_rutas_y_visemas.py`: recursos de las tres
  páginas e imports del módulo de dependencias existen y nada apunta a `/avatar/`; una sola versión de
  three en `vendor/esm`; las URLs de `url_avatar`/`url_chat_ventana`/panel/bench apuntan a archivos que
  existen; la herramienta del catálogo resuelve la raíz; y `VISEMAS_VROID` declara nombre e índice que
  **coinciden en los cuatro `.vrm` locales** (los que falten en otra máquina se saltan). La resolución
  en la página (JS) se comprobó en vivo con los cuatro modelos (fase 6), no con un test automático:
  `cara.js` es un script clásico con estado global y probarlo aislado exigía un arnés de DOM/three.
- **Suite completa**: `py_compile` de todo el Python, `node --check` de todo el JS propio y los 4
  archivos de `tests/test_*.py`: todo bien.
- **Prueba de humo** (entorno aislado, Hyprland anidado): modo ventana y modo escritorio, un turno en
  Eco y uno en IA en cada uno (Ollama con corriente: 41,7 y 44,6 tok/s, P0), con voz. Log: ningún
  error, traceback ni 404; solo los avisos de `[Bucle] sin frames` del rato en que la pantalla real
  estuvo apagada (y, en escritorio, por eso mismo el aviso de "la página no mandó la región"). El
  envoltorio confirmó "archivos reales intactos" en las 5 arrancadas.
- **Banco final**: ver la tabla del resumen.

---

# Sesión 2026-11-19 (2) — paquete `yoru/` (rama `refactor/paquete`)

**De dónde sale la rama**: el pedido dice "desde main", pero `main` (`2c07ada`) todavía no tiene la
rama `mejoras/2026-11-19` (la reorganización a medias que esta tarea termina: `web/`, `herramientas/`,
`bancos/`, este mismo archivo). Sacarla de `main` habría obligado a rehacer todo eso o a pelear con
conflictos al fusionar. Decisión conservadora: `refactor/paquete` sale de `mejoras/2026-11-19`
(`f84a46f`), que a su vez sale de `main`; al fusionar esta rama entra todo en orden.

## Plan del paquete (escrito antes de mover nada)

Criterios: **los módulos conservan su nombre de archivo** (solo cambia dónde viven), así cada import se
reescribe de forma mecánica (`import habla` → `from yoru.voz import habla`, con el mismo nombre local)
y `grep` sigue encontrando todo. Una sola función de rutas, `yoru/rutas.py` (`RAIZ`, `ruta(*partes)`),
calculada desde la ubicación del paquete; `config.BASE_DIR` pasa a ser un alias de `rutas.RAIZ`.

```
yoru/
├── __init__.py
├── rutas.py               NUEVO: RAIZ y ruta(*partes); la única fuente de la raíz del proyecto
├── config.py              ← config.py
├── preferencias.py        ← preferencias.py
├── app/                   las aplicaciones (lo que antes eran los scripts de la raíz)
│   ├── rem_chat.py        ← rem_chat.py
│   ├── rem_panel.py       ← rem_panel.py
│   ├── rem_ptt.py         ← rem_ptt.py
│   ├── rem_escritorio.py  ← rem_escritorio.py
│   └── bench_chat.py      ← bench_chat.py
├── chat/                  el turno de conversación
│   ├── chat_sesion.py  personalidad.py  ejemplos_tono.py  tokens_contexto.py  acciones.py
├── voz/                   voz de salida
│   ├── habla.py  lipsync.py  frases_voz.py
├── stt/                   ← stt/  (voz de entrada)
├── llm/                   ← llm/
├── servidor/              HTTP + WebSocket del avatar
│   ├── rem_avatar_server.py  modelos_vrm.py
└── escritorio/            ventanas GTK
    ├── escritorio.py  webview_comun.py
```

En la raíz quedan solo **lanzadores delgados con los mismos nombres**: `rem_chat.py`, `rem_panel.py`,
`rem_ptt.py`, `rem_escritorio.py`, `bench_chat.py` (binds de Hyprland, lanzadores, `.desktop`,
`launch.json`, los tests del entorno aislado) y `lipsync.py` (lo llama `.vscode/launch.json`). Cada uno
ejecuta su módulo con `runpy.run_module(..., run_name="__main__")`, sin tocar `sys.argv`: el
`argv[0]` sigue siendo `rem_chat.py`, que es de donde GTK saca el nombre del programa y por tanto la
clase de ventana (`class: rem_chat.py`, la de la `windowrule`) y las carpetas `~/.cache/rem_chat.py`.
`tokens_contexto.py` tenía una CLI solo citada en la documentación: pasa a
`venv/bin/python -m yoru.chat.tokens_contexto`.

## Hecho

- `git mv` de los 17 módulos de la raíz y de `llm/` y `stt/` a `yoru/` (historial conservado).
  `yoru/rutas.py` nuevo; `__init__.py` en cada subpaquete.
- **Imports**: 111 reescritos de forma mecánica (`import X` → `from yoru.<sub> import X`, `from X
  import …` → `from yoru.<sub>.X import …`), más uno doble a mano (`import habla, stt` en
  `bancos/banco_wer.py`). Revisión exhaustiva con `tests/test_paquete.py`: recorre con `ast` todo el
  Python del proyecto y resuelve **122 imports de `yoru`, 81 de ellos dentro de funciones** (los "59"
  de la sesión anterior contaban solo los módulos de la raíz; ahora entran también tests, bancos y
  herramientas), sin ejecutar nada: módulo que existe y nombre importado que existe en su destino.
  Comprobado que detecta un import roto dentro de una función, un nombre que no existe y un import
  plano viejo (con un archivo temporal, ya borrado).
- **Rutas**: la raíz sale solo de `yoru/rutas.py`. Se cambiaron los seis sitios que la calculaban con
  su `__file__` (`config`, `acciones`, `personalidad`, `rem_avatar_server`, `rem_chat`, `rem_panel`;
  estos dos además metían su carpeta en `sys.path`, que ya no hace falta). El resto ya pasaba por
  `config.BASE_DIR`, ahora alias de `rutas.RAIZ`. Las herramientas también: `dump_vrm.py` abría
  `models/vrm/neru.vrm` relativo al directorio de trabajo y ahora usa `ruta(...)`. Probado lanzando
  `lipsync.py`, `rem_ptt.py`, `rem_escritorio.py` y las dos herramientas desde `/tmp`.
- **Lanzadores de la raíz** (`rem_chat.py`, `rem_panel.py`, `rem_ptt.py`, `rem_escritorio.py`,
  `bench_chat.py`, `lipsync.py`): `runpy.run_module(..., run_name="__main__")`. **Sin `alter_sys`**:
  con `alter_sys=True` runpy reescribe `sys.argv[0]` a la ruta del módulo; sin él `argv` queda
  intacto. Nada del código lee `argv[0]` ni `sys.modules["__main__"]`, y los dataclasses están en
  módulos normales, así que no hay efectos laterales.
- CLAUDE.md (sección nueva "Paquete `yoru/` y lanzadores de la raíz", la tabla de archivos y 81
  referencias a archivo), README (Estructura), INSTALL.md (arquitectura), `web/avatar/README.md`,
  `vendor/README.md` y dos comentarios de `.gitignore` (no hacía falta ninguna regla nueva:
  `__pycache__/` ya cubre los del paquete y los datos de ejecución siguen en la raíz).

## Verificación

- Suite completa (`tests/test_*.py`, 5 archivos, incluido `test_paquete.py` nuevo), `py_compile` de
  todo el Python y `node --check` del JS: todo bien.
- **Prueba de humo** (entorno aislado, Hyprland anidado):
  - Ventana: turno en Eco y en IA (47,4 tok/s, con corriente), con voz. `hyprctl clients`:
    **`class: rem_chat.py`** (título «Yoru»). El panel abierto desde el menú de la app (que lo lanza
    por `rem_panel.py` de la raíz): `class: rem_panel.py`, WS conectado.
  - Escritorio: capa `namespace: rem_escritorio`, turno en Eco y en IA, ventana de chat aparte con
    **`class: rem_chat.py`** y título «Yoru — chat» (las dos `windowrule` siguen valiendo).
  - **Push-to-talk con un WAV**: frase de Piper («Oye Yoru, ¿qué opinas de los roguelikes?») por un
    sumidero nulo de PipeWire como micrófono (`REM_MIC_DEVICE=pulse`, descargado al terminar),
    `rem_ptt.py start|stop` lanzado desde `/tmp`: veredicto `enviar`, transcrito («Oye, Yoru, ¿qué
    opinas de los rock'n'roll?», el error conocido de Whisper con «roguelike»), turno de IA con voz,
    sonando 3,89 s después de dejar de hablar. Además dos `stop` a la vez en vivo: los dos contestan
    "ya se está cerrando el micrófono" y hay una sola transcripción, sin traceback.
  - Logs de las dos arrancadas: ningún error, traceback ni 404; solo `[Bucle] visibilidad: hidden`
    al cerrar. El envoltorio: "archivos reales intactos" las dos veces.

## Árbol del proyecto

```
Rem/
├── rem_chat.py  rem_panel.py  rem_ptt.py  rem_escritorio.py  bench_chat.py  lipsync.py   (lanzadores)
├── config.toml  requirements.txt  frases_escritorio.json
├── README.md  INSTALL.md  CLAUDE.md  NOTAS_SESION.md
├── yoru/
│   ├── __init__.py  rutas.py  config.py  preferencias.py
│   ├── app/         rem_chat.py  rem_panel.py  rem_ptt.py  rem_escritorio.py  bench_chat.py
│   ├── chat/        chat_sesion.py  personalidad.py  ejemplos_tono.py  tokens_contexto.py  acciones.py
│   ├── voz/         habla.py  lipsync.py  frases_voz.py
│   ├── stt/         __init__.py  base.py  local.py  microfono.py  analisis.py
│   ├── llm/         __init__.py  base.py  local.py  claude.py  echo.py  sentence_splitter.py  _retry.py  _energia.py
│   ├── servidor/    rem_avatar_server.py  modelos_vrm.py
│   └── escritorio/  escritorio.py  webview_comun.py
├── web/
│   ├── rem_avatar.html  rem_chat_ventana.html  rem_panel.html
│   └── avatar/      (JS y CSS del frontend)
├── herramientas/    catalogo_animaciones.py  dump_vrm.py
├── bancos/          latencia.py  banco_wer.py  resultados/
├── tests/           test_*.py  entorno_aislado.sh  anidado.lua
├── lanzadores/      rem.sh  rem-*.sh  _comun.sh  instalar.sh  *.desktop
├── hooks/  vendor/  models/  Animaciones/  .vscode/
└── (no versionado: venv/  tmp_audio/  cache_frases/  preferencias.json  *.log ...)
```

## Fuera del repo: nada que cambiar

Los nombres y la ubicación de todos los puntos de entrada son los mismos, y la clase de ventana sigue
siendo `rem_chat.py` (comprobado con `hyprctl clients`), así que siguen valiendo sin tocar:
los binds de `rem_ptt.py` (SUPER+H y el `bindrt` de Super), el de `rem_escritorio.py alternar`, las
`windowrule` de `class rem_chat\.py` (ventana y chat), los `.desktop` instalados y los logs/cachés de
`~/.cache/rem_chat.py`. Si en una terminal usabas `venv/bin/python tokens_contexto.py`, ahora es
`venv/bin/python -m yoru.chat.tokens_contexto`.

Decisiones dudosas, por si quieres cambiarlas: la rama sale de `mejoras/2026-11-19` y no de `main`
(ver arriba); los módulos conservan su nombre de archivo en vez de renombrarse (p. ej.
`yoru/chat/sesion.py`) para que la reescritura fuera mecánica y verificable; y `lipsync.py` se
quedó como lanzador porque lo llama `.vscode/launch.json`.

**Commits de esta tarea** (rama `refactor/paquete`): `c571e71` mueve el código a `yoru/` (en ese commit
la raíz no tiene lanzadores, a propósito, para que git vea cada módulo como renombrado y `git log
--follow`/`blame` funcionen); el siguiente (el último de la rama) añade los lanzadores, los tests, la
documentación y estas notas. La app solo arranca desde el segundo. Sin push.

---

# Sesión 2026-11-19/20 — Groq como LLM y STT principal, con respaldo local (rama `feat/groq`)

**Paso 0**: `refactor/paquete` se fusionó en `main` por fast-forward (`main` = `18c1c6b`); `feat/groq`
sale de ahí.

**`yoru/llm/groq.py` y `yoru/stt/groq.py` no existían**: se quitaron el 2026-11-04 (commit `f3c53b2`,
«Quita Groq y código muerto»). Se recuperaron del historial como punto de partida y se rehicieron sobre
`httpx` (sin el SDK `groq`: una dependencia menos, y control de timeouts y de `retry-after`).

## Qué se hizo

- **`yoru/remoto.py`** (nuevo): `ErrorRemoto` (tipo `429`/`red`/`timeout`/`http`/`auth`,
  `retry_after`, `con_texto`), `hay_red()` (mira la ruta por defecto en `/proc/net/route` y
  `ipv6_route`: sin red se sabe en microsegundos, sin esperar ningún timeout), `Disponibilidad` (el
  bloqueo por `retry-after`) y `ocultar_secretos()` (quita el valor de `GROQ_API_KEY`/`ANTHROPIC_API_KEY`
  y cualquier `gsk_…`/`sk-ant-…` de un texto).
- **`GroqProvider`**: streaming SSE, timeouts cortos (conexión 1,5 s, lectura 10 s), sin reintentos
  propios. **El razonamiento nunca llega al chat ni a la voz**: solo se emite `delta.content`
  (`delta.reasoning` se ignora), se pide por modelo que no se genere o no se mande
  (`[llm.groq.opciones."<modelo>"]`: Qwen `reasoning_effort = "none"`; GPT OSS `reasoning_effort =
  "low"` + `include_reasoning = false`), y un `<think>…</think>` al principio del texto se descarta
  (filtro probado con 200 particiones aleatorias). Un stream que acaba sin `finish_reason` ni `[DONE]`
  cuenta como cortado.
- **`RespaldoProvider`** (`yoru/llm/respaldo.py`): **por turno**. Si Groq falla antes de mandar texto
  (429, timeout, red, HTTP o cualquier excepción), ese turno lo responde Ollama y el siguiente vuelve
  a Groq; un 429 con `retry-after` bloquea Groq hasta que vence; sin red, directo a Ollama. Un fallo a
  MITAD de respuesta no cambia de modelo (duplicaría texto en el chat y la voz): error visible y el
  siguiente turno vuelve a Groq. **VRAM**: al arrancar descarga Ollama; un turno de respaldo lo carga
  con `keep_alive = "5m"` (`[llm.groq].keep_alive_respaldo`, para que una caída larga no lo recargue en
  cada turno) y en cuanto Groq vuelve a responder se descarga en segundo plano. Si al arrancar no hay
  red, lo precarga (todos los turnos irán a Ollama). El presupuesto de historial es el de Ollama
  (4096), para que un turno de respaldo siempre quepa.
- **`GroqSTTProvider` + `RespaldoSTT`**: Whisper large-v3-turbo, misma política por grabación. Manda
  **FLAC** (la mitad de bytes que WAV: ver latencias). El `initial_prompt` técnico se sigue usando: va
  como parámetro `prompt` de la API (el mismo texto de `[stt.local]`, salvo que se pise en `[stt.groq]`).
  Sin `vad_filter` en Groq: el silencio ya lo descarta el veredicto de `stt/analisis.py` antes de
  transcribir. La transcripción adelantada solo la hace el local (con Groq disponible no se adelanta:
  serían dos peticiones por frase). faster-whisper se sigue precargando (RAM, no VRAM) para que el
  respaldo no pague la carga; la instancia local se reutiliza al cambiar de modo.
- **Proveedores**: `[llm].provider` y `[stt].provider` = `"groq_respaldo"` por defecto (también
  `"groq"`, `"ollama"`/`"local"`; `"claude"` sigue por config/entorno). Preferencia nueva
  `proveedores.{llm, stt}` (solo manda si se eligió en el panel). **Pestaña Chat del panel**: dos
  desplegables («Groq + respaldo local», «Solo local», «Solo Groq»), se aplican **en vivo sin
  reiniciar** (`_al_cambiar_proveedores`: la sesión cambia de provider sin perder el historial; el STT
  se rehace; Ollama se precarga o se descarga en su propio hilo, y al terminar se comprueba que la GPU
  quede como pide el proveedor actual), y «Último turno: modelo — Groq/local · respaldo: motivo».
- **Aviso en el chat**: cuando responde el local, una línea de sistema discreta («↺ Respondió el
  modelo local (límite de uso de Groq)»), con el motivo completo en el `title`. Mensaje WS nuevo
  `llm_turno` (y `llm_info` al cambiar de proveedor).
- `bancos/groq_modelos.py`: compara modelos de Groq con 10 prompts por el camino de la app.

## Modelos de Groq (10 prompts × 2 rondas, `bancos/resultados/2026-11-19_2119_groq_modelos.md`)

IDs reales de la API: `qwen/qwen3.8-27b` y `openai/gpt-oss-120b`.

| | **Qwen 3.8 27B** (por defecto) | GPT OSS 120B |
|---|---|---|
| Primer texto en el banco (mediana / peor) | 1,81 / 2,71 s | 1,34 / 2,78 s |
| Primer texto en la app, 2026-11-20 | 0,45-0,80 s | — |
| Generación (mediana) | 459 tok/s | 482 tok/s |
| Razonamiento | no razona por defecto (`reasoning_effort = "none"`) | razona; `low` + `include_reasoning = false` |
| Tono de maid | **ninguno** | 3/20 algo serviles («Claro, go-shujin-sama. Prueba…», «¿Qué necesitas, go-shujin-sama?») |
| «go-shujin-sama» | 5/20, siempre con burla | 17/20 (casi siempre) |
| Inventar noticias, precios, memoria | no (6/6 lo niega) | no (6/6) |
| Español | natural; 1 palabra en portugués («peixe») | natural |
| Fallos | inventa conversación previa en sesión nueva («Te lo dije antes») 3-4/20 | respuesta despectiva a «me siento solo» («solo es tu cabeza») |
| Límite del plan | 8000 tokens/min | 8000 tokens/min |

**Recomendación: Qwen 3.8 27B**, que queda por defecto: es el único sin tono de maid (requisito
explícito) y suena más a Yoru. GPT OSS es algo más rápido en el primer texto; cambiarlo es una línea en
`config.toml` (`[llm.groq].model`; sus opciones de razonamiento ya están).

## Latencias comparadas

**Push-to-talk, de que dejas de hablar a que suena la respuesta** (app real en el anidado, entorno
aislado, micrófono simulado con un sumidero nulo de PipeWire y un WAV de Piper de 3,1 s de voz, modo
IA):

| Configuración | Medidas | Mediana | STT tras cortar |
|---|---|---|---|
| Todo local, con corriente (2026-11-19) | 3,89 s (1 medida) | — | ~2,5 s |
| Todo local, en batería (2026-11-20) | 4,59 · 5,07 · 3,68 · 4,44 | **4,52 s** | 2,07-3,19 s |
| Todo Groq, STT con WAV | 3,98 · 3,51 · 4,55 · 3,19 | 3,75 s | 1,66-2,91 s |
| **Todo Groq, STT con FLAC** | 2,71 · 3,09 · 2,68 · 2,31 · 2,53 | **2,68 s** | 0,73-1,56 s |

**LLM solo** (del turno a que el primer audio está listo, mismas sesiones): Groq 0,68-1,06 s; Ollama
en caliente 0,93-1,42 s (38 tok/s en batería). **La ganancia de Groq está en el STT**, no en el LLM:
Ollama en caliente ya era rápido. La transcripción de Groq varía mucho (0,7-3,5 s en peticiones
sueltas: red y cola de Groq); el FLAC baja la mediana de ~2,4 a ~1,3 s.

**Primer turno de respaldo en frío** (Ollama descargado, tiene que cargar modelo y prefijo): 8,5 s
(429 simulado) y 7,9 s (caída) con corriente; **17,4 s en batería**. Los siguientes, en caliente,
~1,3 s. Es el precio de no tener Ollama en la GPU mientras manda Groq. **Sin red al arrancar**: con la
precarga nueva, 1,1 s el primer turno (sin ella, 12,8 s en batería).

## VRAM (NVIDIA, 4096 MiB)

| Modo | Usada | Libre |
|---|---|---|
| Groq + respaldo, Groq respondiendo | 6-120 MiB (Ollama sin cargar) | ~3980-4090 MiB |
| Tras un turno de respaldo | 3695 MiB | ~400 MiB (vuelve a ~4000 al responder Groq: comprobado) |
| Solo local | 3641-3695 MiB | ~400-450 MiB |

## Verificación

- **Turnos reales con Groq**: ventana (IA y Eco) y escritorio (IA y Eco, ventana de chat con clase
  `rem_chat.py`, capa `rem_escritorio`, panel `rem_panel.py`).
- **429 simulado** (un proxy local hacia Groq con `retry-after: 20`, fuera del repo): ese turno lo
  responde Ollama; el siguiente, dentro del plazo, va directo a Ollama **sin pedirle nada a Groq**
  (1 petición en 2 turnos); vencido el plazo vuelve a Groq y Ollama se descarga (VRAM de 3695 a
  120 MiB).
- **Caída de red simulada** (el proxy corta la conexión): ese turno, local; el siguiente, Groq.
- **Sin internet de verdad** (`unshare -rn`: solo loopback, sin ruta; Ollama por un puente `socat`):
  `hay_red()` falso al instante, el LLM y el STT van directos a lo local sin intentar Groq.
- **Push-to-talk**: con Groq (7 medidas, tabla de arriba) y **con el respaldo local** (Groq apuntado a
  un puerto cerrado): transcribe el local («respaldo: red: sin conexión con Groq STT») y responde
  Ollama.
- **Cambio de proveedor en vivo** desde las preferencias: a todo local y vuelta, sin reiniciar; el
  `preferencias.json` real sin tocar.
- **Panel**: la pestaña Chat, renderizada fuera de pantalla (`Gtk.OffscreenWindow`, contexto efímero de
  WebKit) porque la pantalla real se había apagado: desplegables editables, modelos activos y último
  turno.
- **Tests nuevos**: `tests/test_groq_respaldo.py` (13): proveedor contra un servidor falso (SSE,
  razonamiento oculto, `<think>` en cualquier partición, errores tipados), respaldo por turno, 429 con
  `retry-after`, sin red, precarga según haya red, corte a mitad, cierre anticipado, fallo inesperado
  (LLM y STT), STT con respaldo y **que la key nunca sale** (ni en errores, ni en logs, ni en `repr`,
  ni con un servidor que devuelve la cabecera `Authorization` en el cuerpo del error). Suite completa,
  `py_compile` y `node --check`: todo bien. La key real no aparece en ningún log, resultado ni archivo
  del repo (búsqueda por su valor).
- Logs de las pruebas: sin errores nuevos.

## Fallos encontrados por el camino (arreglados)

- Una respuesta ilegible de Groq (visto con el proxy de pruebas sirviendo gzip sin su cabecera) no era
  un `ErrorRemoto` y **la grabación se perdía**: ahora cualquier fallo de Groq antes de responder cae
  a lo local, en el LLM y en el STT.
- Al cambiar de proveedor en vivo, el STT esperaba a que acabara la precarga de Ollama (~20 s en
  batería): ahora va primero y la precarga en su propio hilo.
- Volver a Groq en plena precarga de Ollama dejaba el modelo cargado (la segunda variante del prefijo
  lo recargaba tras la descarga): ahora, al acabar, se comprueba y se descarga.

## Decisiones

- Rama `feat/groq` desde `main` ya fusionado (lo pedido).
- `httpx` en vez del SDK de Groq.
- Respaldo por turno también ante errores inesperados (no solo 429/red/timeout): perder un turno o una
  grabación es peor que responder con el modelo local.
- Un corte a mitad de respuesta no pasa a Ollama (no duplicar media respuesta).
- `keep_alive = "5m"` para Ollama de respaldo + descarga al volver Groq (en vez de `keep_alive = 0`, que
  en una caída larga recargaría el modelo en cada turno).
- Presupuesto de historial de 4096 tokens (el de Ollama) aunque Groq admita mucho más.
- Qwen 3.8 27B por defecto (ver la tabla).

## Pendiente

- **Límite de Groq: 8000 tokens/min** en los dos modelos. Con ~1500-2100 tokens por turno (crece con
  el historial) salen ~4-5 turnos por minuto antes del 429: en una conversación rápida el respaldo
  entra a menudo, y el primero en frío cuesta 8-17 s. Opciones: el plan de pago de Groq, o recortar el
  prompt (ejemplos de tono) para Groq.
- El primer respaldo en frío (8,5 s con corriente) es largo; si molesta, se podría precargar Ollama
  al primer 429 en vez de esperar al siguiente fallo.
- Qwen 3.8 inventa a veces una conversación previa en sesiones nuevas («Te lo dije antes»).
- Las medidas de todo local de hoy son en batería; con corriente queda la única de ayer (3,89 s).
- Whisper (local y de Groq) sigue oyendo «roguelique» y a veces «Yoro»: es el pendiente del
  `initial_prompt` (grabar con la voz de Esteban).

## Fuera del repo

**Nada que cambiar.** La key ya estaba en `.env` (sigue en `.gitignore`). Ni binds, ni `windowrule`, ni
lanzadores cambian.
