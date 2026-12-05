# Historia: Fase 2 (nota de traspaso y estado) y el entorno de pruebas

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## ⚠ Fase 2 en curso: ver "Nota de traspaso — fase 2" al final (estado y PENDIENTES en orden) y `notas_fase2/README.md`
Etapas 2, 4 y 5 hechas y commiteadas (2026-11-06): modo escritorio, ajustes y temas, micrófono.
Pendientes 1 y 3 de la nota hechos (2026-11-07 y 2026-11-10); el 2 queda sin decidir (falta grabar con la voz de Esteban); lo siguiente es el 4 (opcional) o el 5.
**2026-11-30**: modelos Live2D sin `.moc3` (`.koro.bin`) con un motor propio, `web/avatar/koro.js`: ver "Motor koro".
**2026-11-29**: segunda voz, **Megumin**, con un convertidor RVC en ONNX (sin torch): ver "Segunda voz: Megumin".
**2026-11-10**: el modo overlay se fusionó con el de escritorio («Fijar en la esquina», en vivo) y
hay un solo lanzador, «Yoru», que abre el último modo; menú del clic derecho en todos los modos. Ver "Lanzador Yoru y
escritorio fijado" al final. Las secciones "Modo overlay: …" de abajo son historia salvo donde se dice.
**Regla de commits (2026-11-28): los hace Claude al cerrar cada paso, sin líneas de Claude/Anthropic, explicando en llano qué entra (Esteban no es técnico); nunca `git push`.**
**2026-11-19 (sesión sin supervisión, rama `mejoras/2026-11-19`)**: ver `NOTAS_SESION.md`. Yoru llama
al usuario «go-shujin-sama» (con burla); banco `bancos/latencia.py`; una sola three (0.169.0); carrera
de los dos `stop` del PTT arreglada; visemas por nombre real del morph; las páginas y `avatar/` pasaron
a `web/`, las herramientas a `herramientas/`. **Después (rama `refactor/paquete`) el código pasó al
paquete `yoru/`**: ver "Paquete yoru/ y lanzadores de la raíz" justo debajo.

## Nota de traspaso — fase 2 (2026-11-05; leer antes de seguir)

**Meta**: reemplazar el modo ventana por un avatar de escritorio al estilo Nerumi —se arrastra por la
pantalla, reacciona a los clics, abre el chat en una ventana aparte, menú propio con clic derecho— con
**código propio**. El material de trabajo está en `notas_fase2/` (ignorada por git; empezar por su
`README.md`): análisis de Nerumi, tabla de equivalencias, clasificación de clips de medio cuerpo y las
herramientas de prueba.

### Estado

- **Etapa 0 — hecha** (prueba en un Hyprland anidado, `notas_fase2/prueba_arrastre/`). Una layer surface
  se arrastra cambiando sus márgenes. La posición **tiene que salir del cursor global** (`j/cursorpos`
  del socket de Hyprland, 0,1-0,5 ms): con deltas locales de la superficie el arrastre se pasaba de
  largo (+7 % lento, ~+80 % rápido) porque un evento llega antes de que Hyprland mueva la capa. Con
  `cursorpos` la posición final fue exacta en arrastres lentos y rápidos, también con un WebView
  transparente encima; durante el arrastre siguen llegando eventos con el puntero fuera de la
  superficie. Click-through fuera del cuerpo con `input_shape_combine_region` (+ `queue_draw()`, ver
  "Modo overlay"). Hyprland no anima los cambios de margen. **No se cubrió**: varios monitores (los
  márgenes son relativos al monitor de la capa; se probó con uno) ni la región de clic dinámica (la
  prueba usaba un rectángulo fijo; la página real tendrá que mandar el del modelo dibujado, como hoy
  manda el de la caja del overlay). Contrapartida: el arrastre solo funciona en Hyprland.
- **Etapa 1 — hecha** (commit «Avatar: el script de web/rem_avatar.html pasa a web/avatar/»): el script del
  avatar está en `web/avatar/`, en scripts clásicos que comparten el ámbito global (ver
  `web/avatar/README.md`), sin cambiar comportamiento. Verificado con la app real en ventana y overlay.
  VRAM: 3146 MiB con Ollama cargado, igual con ventana u overlay (WebKit dibuja WebGL en la iGPU
  Intel, ver "Renderer WebGL"; en la NVIDIA solo está `llama-server`).
- **Etapas 2 y 3 — hechas y commiteadas** (2026-11-05/06, `02e16b4` + `10d3cdf`): `--modo escritorio`
  con avatar arrastrable, inclinación y pose de «colgada», región de clic que sigue al cuerpo,
  reacciones con voz, mirada al cursor, botones, menú propio del clic derecho y chat en ventana aparte.
  Ver "Modo escritorio".
- **Etapa 4 — hecha y commiteada** (2026-11-06, `2e97135`): ver "Panel de control: pestañas nuevas y
  temas".
- **Etapa 5 — hecha y commiteada** (2026-11-06, `21000ce`): ver "Voz de entrada: fin de frase,
  veredictos y modo conversación". La palabra de activación queda para después.
- **Congelamiento total con Gesto ▸ Saludar** (`@KA_Idle52_Curtsy`, en la sesión real; **no
  reproducido** en el anidado): el commit `e2e5dc9` añadió latidos de diagnóstico (`[Bucle] vivo`,
  `[GTK] vivo`, el vigilante) y protecciones de clips. Ver "Congelamientos del avatar". **Si vuelve a
  pasar: pedirle a Esteban las últimas 40 líneas de `rem_chat.log`** (dicen si se colgó la interfaz
  o la superficie dejó de recibir frames).
- **Nombre del personaje en la interfaz**: `personalidad.NOMBRE_PERSONAJE` llega a la página por la URL
  (`url_avatar()` → `?personaje=`, `NOMBRE_PERSONAJE` en `web/avatar/config.js`) y lo usan la caja de texto
  ("Escríbele a Yoru…", antes "Rem" fijo en el overlay) y los estados del panel ("Yoru está pensando…").
- **Visto, sin resolver**: en el overlay dentro del Hyprland anidado el avatar se ve al cargar pero no
  en capturas tomadas mientras habla ni tras cambiar de modelo. Ya pasaba antes de la etapa 1. Sin
  confirmar en la sesión real.

### Hecho el 2026-11-06 (sesión de pendientes)

- Rem Cerrar con la app colgada: pidfile + cierre del árbol de procesos (`1ec596f`; detalle en los
  comentarios de `lanzadores/_comun.sh`). **No probado con la app real colgada**, solo con una falsa.
- Entorno aislado de pruebas, `REM_DATOS` + `tests/entorno_aislado.sh` (`3ccab2a`).
- Lo transcrito va al LLM sin la espera de 1 s (`a34b335`); la medición llega hasta que el audio
  suena y el log anota la energía (`e2bcc91`).
- Un `ptt_stop` solo corta la grabación de su pulsador, y el aviso de PTT ignorado se ve (`7607c81`).
- Transcripción adelantada durante el silencio de fin de frase (`8f4560e`).
- Pruebas con el micrófono real (Esteban, con cargador): toque 3,35-3,95 s y SUPER+H 2,77-3,62 s de
  fin de voz a audio sonando; «videojuegos» bien; la pausa larga no cortó; «muerto» bien detectado.
  Fueron antes de la transcripción adelantada.

### Pendientes, en orden (2026-11-06, al cerrar la sesión)

1. ~~**Medir las dos frases con pausa con `adelantar_s = 0`**~~ — hecho (2026-11-07): en las dos sale
   mejor la adelantada; salía peor con una continuación corta y se arregló abandonando la adelantada
   vieja (ver "A/B con `adelantar_s = 0`" en "Voz de entrada").
2. **`initial_prompt` de `[stt.local]`: se queda el técnico** (decidido por Esteban, 2026-11-07).
   - Estado: comparado con un banco de voz sintética (Piper); no decide, porque la conclusión se
     invirtió entre dos bancos (técnico 7,4 % vs conversación sin «sirviente» 9,1 % hoy; al revés
     ayer). Banco: `bancos/banco_wer.py` (16 frases × 3 síntesis × 2 ruidos + los dos audios de la
     app; cinco variantes del prompt).
   - Falta: grabar con el micrófono de Esteban las 16 frases, dos veces cada una, más «Oye Yoru,
     ¿cómo estás?» y «Ayer estuve jugando videojuegos, [pausa] ¿y tú?», y pasarlas por las cinco
     variantes.
   - Los WAV con la voz de Esteban van fuera del repo (es público), nunca en git.
3. ~~**Avisos con voz**~~ — hecho (2026-11-10). Las frases aprobadas están en `frases_escritorio.json`
   (grupos `aviso*` y `confirmar`, ya unificado; `vozOn` → «…Bueno. Vuelvo a hablar.»). Las dice el
   **servidor**, que sabe cuándo pasan (`_elegir_aviso` sin repetir la última del grupo +
   `_decir_aviso` → `_hablar_frase`, la misma vía y caché que `decir_frase`), así que valen en ventana,
   overlay y escritorio; `frases_voz.precargar()` corre ya en todos los modos (36 frases con voz, en
   `cache_frases/`, ignorada por git). El chat
   sigue enseñando el mensaje técnico; la frase va además en el mensaje WS (`frase` en `mic_veredicto`,
   `error` y `accion_confirmar`) y la burbuja del escritorio enseña esa. Solo se dicen con la voz
   activa, el micrófono cerrado y sin otra voz en cola o sonando (`_motivo_no_decir_frase`); la
   confirmación se dice con su turno activo (`en_turno=True`: el turno está parado esperando).
   **Escribir con la tecla pulsada se queda solo escrito**: el micrófono está abierto y se grabaría a
   sí misma. Sonidos del modo conversación: los genera la página (`web/avatar/cara.js`, `tocarSonido`,
   WAV en un blob, el volumen de la voz) y suenan en un `<audio>` aparte, fuera de la cola y de
   `voz_estado`; se añadieron 3 ms de cierre por nota para que no chasquee. El de abrir suena ANTES de
   abrir el micrófono y el servidor espera `sonido_fin` (tope 0,5 s) para no grabarlo; el de cerrar, al
   cerrar una grabación del modo conversación, y un aviso que venga detrás espera 0,3 s. Suenan aunque
   la voz esté apagada (no son voz). Verificado (anidado, micrófono simulado): muerto, solo ruido,
   conversación (pregunta en Eco → sonido → reabre 0,5 s después → muerto → sonido + aviso) y la
   confirmación de apagar en modo IA. Los otros cuatro (error de turno, micrófono que no abre, fallo de
   transcripción, frase inventada) con fallos inyectados en memoria (un lanzador fuera del repo que
   parchea `Grabador.iniciar`, `LocalSTTProvider.transcribir*`, `es_inventada` y `EchoProvider`), en
   reposo, con voz sonando (el aviso se queda en texto: «ya está hablando») y al cerrar el micrófono
   del modo conversación (sonido + aviso 0,3 s después). Ahí salieron los huecos del micrófono con
   audio despachado sin confirmar (ver "Audio despachado sin confirmar" en "Modo overlay:
   push-to-talk"); tras el arreglo, con ráfagas de `ptt_start` tras cada aviso (9 aperturas) el
   micrófono se abre 0,67-0,81 s después de que termina, nunca durante. La espera de `sonido_fin`
   antes de abrir tiene tope de 0,5 s (`_SONIDO_ESPERA_MAX_S`): lo normal es 0,34-0,37 s, y con el WS
   cerrado mientras suena (el aviso se pierde: `cara.js` solo lo manda con el WS abierto) el micrófono
   se abre 0,64 s después del sonido (antes, con 1 s, 1,11-1,14 s). Cada espera queda en el log
   (`[Mic] sonido 'mic_abre': terminó en 0.35s`).
4. **MPRIS / «localhost» en la barra de música**: opcional, para el final, sin cambiar cómo se
   reproduce el audio. WebKitGTK 2.52 publica por MPRIS los `<audio>` y no tiene un ajuste para
   apagarlo; las salidas vistas son reproducir con la Web Audio API (riesgo: el `AudioContext` se
   quedaba suspendido sin gesto del usuario, ver "Reproducción de audio") o reproducir desde Python
   (toca la cola de voz y el aviso `voz_estado`).

Después: 5) quitar el modo ventana (cuando `notas_fase2/tabla_equivalencias.md` esté completa).
(El 6, animaciones en el overlay, quedó hecho el 2026-11-10 con la fusión: ver "Lanzador Yoru y
escritorio fijado".) **Medir VRAM con `nvidia-smi` en cada etapa** (con Ollama cargado;
`num_gpu = 99`; hoy 3577 de 4096 MiB).

**Reglas de trabajo**:
- **El entorno de prueba nunca puede tocar el escritorio, los archivos ni los puertos de Esteban; si
  pasa, avisarle.** Pruebas siempre dentro de `tests/entorno_aislado.sh`, y la app de prueba solo con
  el Hyprland anidado ya arriba (si no, se abre en su escritorio real: pasó el 2026-11-06). Mientras
  una prueba ocupa los puertos 18765/18766 su Rem no puede arrancar (también pasó): cerrar siempre la
  prueba al terminar.
- **Hyprland anidado: `Hyprland -c tests/anidado.lua`** (desde 2026-11-10; lo apunta `tests/entorno_aislado.sh`).
  `notas_fase2/prueba_arrastre/anidado.conf` es la sintaxis vieja: 0.57 lee la config como Lua y lo arranca en **modo de
  emergencia** (sin binds, reglas, `follow_mouse` ni animaciones). Las pruebas de los avisos con voz
  (2026-11-10) no dependían de eso (solo WS, la layer surface y el micrófono simulado); las del
  lanzador y el escritorio fijado ya se hicieron con `anidado.lua`. La salida mide lo que mida su
  ventana en la sesión real (908×1038 la última vez), no 1280×800: las coordenadas del puntero
  (`vptr`) salen de `hyprctl layers`/`clients` y de capturas con `grim`.
- **Commits: los hace Claude al cerrar cada paso** (desde 2026-11-28; antes se enseñaba el diff
  y se esperaba el ok), con tests pasados y sin ningún modelo ni secreto dentro; sin líneas de
  Claude/Anthropic en el mensaje; contarle a Esteban en llano qué entró. Nunca `git push`.
- **Commits intermedios (partir un cambio en varios commits): en un `git worktree` aparte**, fuera
  del repo (`git worktree add <dir> -b <rama> HEAD`), y probarlos ahí (compilar, `node --check`,
  tests). Nunca `checkout`/`stash`/escribir archivos en el árbol de trabajo para eso: Yoru puede
  estar corriendo desde él. Al acabar: `git update-ref refs/heads/main <rama>` + `git reset -q`
  (el árbol ya tiene el contenido final) y borrar el worktree y la rama (2026-11-10).

### Decisiones tomadas

- **Nada de Nerumi va al repo público.** Nerumi no tiene licencia (todos los derechos reservados).
  `~/Descargas/Riclado de nerumoi/` es solo referencia: `mic-check.js` y `themes.css` de ahí tienen el
  80 % de líneas idénticas a Nerumi. Se reescribe con código propio buscando una experiencia parecida;
  las ideas y los valores numéricos sí se usan.
- **Sin Electron**: GTK + WebKit + el mismo servidor y WebSocket. El chat, la voz, el recorte de
  historial, las tools bajo demanda y el modo serio salen gratis por `chat_message`.
- **Estilo visual propio**, no la paleta Lumi/Midnight de Nerumi.
- **El overlay se queda quieto en su sitio**; después de la etapa 2 tendrá animaciones, solo con clips
  aptos para medio cuerpo (`notas_fase2/clips_medio_cuerpo.md`: 60 aptos, 45 activos por defecto; anular
  la traslación de cadera volvería aptos muchos de los 39 que "se desplazan", porque los pies no se ven)
  y reutilizando `web/avatar/clips.js`.
- **La ventana vieja se mantiene** hasta cumplir `notas_fase2/tabla_equivalencias.md`.

### Personalidad: cerrado, pendiente y descartado

**Corrección de método**: una sola corrida no prueba nada (temperatura 0,7). "al menos" salió 8 y 1 veces
en dos corridas idénticas; la jerga, 6 y 1 de 20. Toda comparación va con 2-3 corridas por variante.

- Cerrado (commit «Personalidad: modo serio por categoría, filtros y ejemplos sin hechos personales»):
  ejemplos de tono como turnos y sin hechos personales; modo serio con un ejemplo por categoría y
  glosario; frase "si lo ves aplazando algo…"; `_un_parrafo` y bloques de código. Ver "Ejemplos de tono"
  y "Modo serio y tope de oraciones".
- Descartado: ejemplos dentro del system (los usa como tabla: "hola" → la misma respuesta 10 de 10),
  regla "solo sabes lo que te dijo" con ejemplos como turnos (le hace listar los ejemplos), separador
  tras los ejemplos, mini-ejemplos rotando al azar, modo serio sin ejemplo (juzga).
- Pendiente: el modo serio copia literal el ejemplo de su categoría en ~60 % de los turnos (encaja porque
  es genérico, pero repite); en "¿qué sabes de mí?" inventa caracterizaciones sacadas del personaje
  ("eres un npc con skill issue"); la jerga sigue alta (10 menciones en 38 respuestas frente a 5
  antes); el banco de cumplimiento de las etiquetas de emoción del chat sigue sin hacerse.


## Entorno aislado de pruebas (`REM_DATOS`, `tests/entorno_aislado.sh`)

**Toda prueba que arranque la app (o el panel, o toque preferencias) va dentro de
`tests/entorno_aislado.sh [-d CARPETA] -- comando...`.** Con `REM_DATOS=<dir>` (`config.DATOS_DIR` /
`config.ruta_datos()`), todo lo que la app escribe en tiempo de ejecución va a esa carpeta:
`preferencias.json`, `escritorio_estado.json`, `memoria_*.json`, `cache_frases/`, `rem_chat.log`,
`rem_panel.log`, `rem_chat.pid` y los datos de WebKit (caché, localStorage: un `WebContext` propio en
`<dir>/webkit`, `webview_comun._contexto_aislado()`; sin `REM_DATOS` se usa el contexto por defecto de
siempre). Lo que solo se lee (`config.toml`, `.env`, modelos, catálogo) sigue en el proyecto, y
`tmp_audio/` también (lo sirve el HTTP; son temporales). El log dice `ENTORNO AISLADO` al arrancar.

El envoltorio siembra la carpeta (si es nueva; por defecto `${TMPDIR:-/tmp}/rem_prueba.XXXXXX`, y
siempre fuera del repo: `-d` dentro del repo se rechaza, y `yoru/config.py` aborta si `REM_DATOS` cae dentro)
con una COPIA de los datos reales, corre el comando con `REM_DATOS` y al terminar busca cambios y
borrados en los archivos reales (proyecto, `lanzadores/logs/` y
`~/.cache|~/.local/share/rem_chat.py|rem_panel.py`): si hay alguno lo lista y sale con 3.
**Se niega a correr (sale con 4) si hay una instancia real viva** (pidfile real válido o los puertos
18765/18766 ocupados por quien sea) **o un cliente real que se reconecta solo** (`rem_panel.py` o
`bench_chat.py` de este proyecto sin `REM_DATOS` en su entorno: el 2026-11-10 el panel real, abierto
tras un cuelgue, se enganchó durante ~3 min a la app de una prueba; no mandó cambios, pero su log real
cambió y el envoltorio lo detectó): con los puertos tomados la app de la prueba no levanta y sus
clientes hablarían con la real. Se eligió esto y no puertos distintos con `REM_DATOS` porque los
puertos están fijos en el servidor, los orígenes del WS, las páginas, `rem_ptt.py`, `rem_escritorio.py`,
`bench_chat.py` y los clientes de prueba: cambiarlos solo en pruebas tocaba todo eso y las pruebas
correrían con una configuración distinta de la real. Los lanzadores también respetan `REM_DATOS`
(pidfile y logs en `<dir>`; un lanzador dentro de una prueba nunca cierra la instancia real).
`notas_fase2/prueba_arrastre/verificar.sh` se niega a correr sin `REM_DATOS`.

**Auditoría de escrituras** (2026-11-06, grep de `open` w/a, `json.dump`, `write_text`, `shutil`,
`os.remove`/`unlink`/`rmtree`, `os.replace`, `sf.write`, `makedirs`, `FileHandler` —no hay—,
`localStorage` y redirecciones de shell en todo lo versionado): pasan por `config.ruta_datos()` o
`REM_DATOS` preferencias, estado del escritorio, `memoria_sistema` (`yoru/chat/acciones.py`), caché de frases,
logs, pidfile, logs de lanzadores y el localStorage (`WebContext` aislado). Fuera, justificadas:
`tmp_audio/` (temporales servidos por el HTTP; la limpieza de WAV viejos solo podría afectar a una
instancia real, que el envoltorio ya excluye), `herramientas/catalogo_animaciones.py` (herramienta que regenera el
`catalogo.json` versionado), `vendor/espejo_esm.py` y `lanzadores/instalar.sh` (herramientas de
instalación, no de ejecución). **Verificado** (2026-11-06, Hyprland anidado): modo escritorio + 3
`prefs_set` + el panel abierto → todo en la carpeta aislada, los hashes de los archivos reales iguales;
control negativo (escribir, borrar o crear un archivo real) → detectado, salida 3.
