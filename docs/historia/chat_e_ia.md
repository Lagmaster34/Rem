# Historia: Chat e IA: proveedores, personalidad, prompt, herramientas, contexto, modo serio y ejemplos de tono

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## Groq como LLM y STT principal, con respaldo local (2026-11-20, rama `feat/groq`)
Detalle, mediciones y decisiones en `NOTAS_SESION.md` ("Groq como LLM y STT principal").
- **Por defecto `groq_respaldo`** en `[llm].provider` y `[stt].provider`: Groq (LLM `qwen/qwen3.8-27b`,
  STT `whisper-large-v3-turbo`) y, si falla, lo local **para ese turno o esa grabación**
  (`yoru/llm/respaldo.py`, `yoru/stt/respaldo.py`). Falla = 429, timeout, red, HTTP o cualquier
  excepción ANTES de mandar texto; el siguiente vuelve a Groq. Un 429 con `retry-after` bloquea Groq
  hasta que vence. Sin red (sin ruta por defecto, `yoru/remoto.hay_red()`, instantáneo) ni se intenta.
  Un corte a MITAD de respuesta no cambia de modelo (duplicaría texto): error visible.
- **VRAM**: con Groq, Ollama no está en la GPU. Un turno de respaldo lo carga (`keep_alive_respaldo`,
  5 min) y se descarga en cuanto Groq vuelve a responder. Primer respaldo en frío: ~8 s con corriente,
  ~17 s en batería. Si al arrancar no hay red, se precarga.
- **Razonamiento**: nunca llega al chat ni a la voz (solo `delta.content`; opciones por modelo en
  `[llm.groq.opciones."<id>"]`; un `<think>` inicial se descarta).
- **La API key** (`GROQ_API_KEY` en `.env`) nunca sale en logs ni errores: `yoru/remoto.ocultar_secretos`;
  lo comprueba `tests/test_groq_respaldo.py`.
- **Panel → Chat**: proveedor de LLM y de STT editables, en vivo (preferencia `proveedores`), y quién
  respondió el último turno. En el chat, una línea discreta cuando responde el local (`llm_turno`).
- **Límite del plan de Groq: 8000 tokens/min** (~4-5 turnos por minuto): en ráfagas entra el respaldo.
- Pruebas: `REM_GROQ_URL` apunta Groq a otro sitio (un proxy que da 429, un puerto cerrado) y
  `REM_SIN_RED=1` simula sin red. Banco de modelos: `bancos/groq_modelos.py`.

## Capa de abstracción de LLM (`yoru/llm/`)
Contrato común para poder cambiar de backend (Groq, Ollama local, Claude) sin tocar a los
consumidores (`chat_sesion.procesar_turno()`). **Desde 2026-11-20 el proveedor por defecto es
`groq_respaldo`** (`yoru/llm/groq.py` + `yoru/llm/respaldo.py`, ver "Groq como LLM y STT principal"
arriba); **Ollama** (`yoru/llm/local.py`) es el respaldo y la opción "solo local"; **Claude**
(`yoru/llm/claude.py`) sigue como alternativa por config — ver `get_provider()` más abajo. (Groq se había
quitado el 2026-11-04, commit `f3c53b2`, y volvió rehecho sobre httpx.)

- `yoru/llm/base.py`: tipos normalizados (`Message`, `ToolSpec`, `ToolCall`, `Chunk` = `TextDelta` |
  `ToolCallChunk` | `Done`) y el ABC `LLMProvider` con `stream_chat(system, messages, tools=None)
  -> AsyncIterator[Chunk]`. **El system prompt es un parámetro explícito, no un `Message` más en la
  lista**: Claude lo lleva como campo de nivel superior y los endpoints OpenAI-compatible como un
  mensaje del array — si se metiera en `messages`, cada provider tendría que extraerlo de ahí para
  dárselo a su API en el formato que le corresponde, y ese paso de ida y vuelta es justo donde se
  rompe el prompt caching (ver "Nada volátil en el system prompt" más arriba).
- `yoru/llm/_retry.py`: `reintentar_con_backoff()` — retry con backoff exponencial compartido por
  `claude.py` y `local.py`. Solo cubre conectar y obtener el stream (si la conexión se
  corta a mitad de la respuesta ya no reintenta: reintentar ahí rehace la respuesta desde cero y
  duplicaría texto que el consumidor ya recibió). Loguea tipo + `__cause__` de cada intento (no solo
  `str(e)`), y al agotar los reintentos lanza `RuntimeError(...) from ultimo_error` — la excepción
  original queda encadenada, no se pierde detrás de un mensaje genérico.
- `yoru/llm/local.py`: `OllamaProvider`, sobre la API **nativa** de Ollama (`/api/chat` vía `httpx`
  crudo, streaming NDJSON) — no la compatible con OpenAI (`/v1/chat/completions`), que no acepta
  `think` ni `keep_alive`. Sin API key: corre local. Modelo por defecto
  `hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M`, configurable en `config.toml` →
  `[llm.ollama]` junto con `base_url`, `keep_alive` y el sampling (`temperature`/`top_p`/`top_k`/
  `min_p`/`num_ctx`).
  - **VRAM medida en esta máquina** (RTX 3050, 4 GB): el modelo ocupa ~2893 MiB cargado y RVC
    ~790 MiB — suman ~3683 de 4096 MiB, **entran juntos** sin problema (la estimación inicial de
    1-1,5 GB para RVC estaba sobreestimada; no hace falta serializarlos). Por eso `keep_alive`
    default es `"10m"` en vez de `0`: mantiene el modelo cargado entre turnos.
  - **`think=false` no es configurable a propósito**: con el thinking activo el modelo genera
    cientos de tokens de razonamiento antes de responder — verificado en vivo como inviable para un
    asistente hablado (demasiada latencia antes del primer `TextDelta`).
  - `message.tool_calls` en esta API llega **completo** (argumentos ya como dict, sin fragmentar
    entre chunks) — más simple que Claude, no hace falta acumular ni parsear JSON parcial. La API
    tampoco manda un `id` por tool call, así que `OllamaProvider` genera uno (`uuid4().hex`) para
    cumplir el contrato normalizado.
  - Cada `Done.usage` trae `prompt_eval_count`/`eval_count` y las duraciones de Ollama en ms
    (`load_duration_ms`, `prompt_eval_duration_ms`, `eval_duration_ms`, `total_duration_ms`); cada
    turno también lo loguea por consola, con la carga del modelo separada de la generación. Medido
    en esta máquina: con `keep_alive=0` (valor viejo) la carga rondaba ~4-4,5s en cada turno, sin
    bajar con turnos repetidos ni con la caché de páginas tibia — confirmado con `keep_alive="10m"`
    (valor actual) que el modelo sí queda cargado entre turnos: primer turno en frío ~4,2s de
    carga, turnos siguientes ~0,2-0,3s. Verificado tanto con `curl` directo a `/api/chat` +
    `/api/ps` como con `OllamaProvider` real end-to-end (incluyendo a través de
    `get_provider()`/`config.toml`, no solo con el valor pasado a mano).
  - **Bug encontrado y corregido durante la implementación**: el primer intento cortaba la
    iteración de `resp.aiter_lines()` con `break` apenas llegaba la línea con `done: true`, en vez
    de dejarla agotarse sola (el servidor cierra el body ahí mismo de todos modos). Un generador
    async abandonado a mitad de iteración (en vez de agotado) necesita un `athrow(GeneratorExit)`
    de limpieza que asyncio programa como Task aparte — si el loop del turno ya cerró para cuando el
    GC lo recolecta (p. ej. un loop nuevo y descartable por turno, como el `_drenar_stream_llm()`
    del viejo `Rem.py`), esa Task se destruye a mitad de camino (`Task was destroyed but it is pending!`).
    Reproducido, diagnosticado y arreglado sacando el `break`.
- `yoru/llm/claude.py`: `ClaudeProvider`, streaming real vía `AsyncAnthropic`. Modelo por defecto
  `claude-sonnet-5` (familia intermedia, no el tope Opus 5/Fable 5 — para un asistente conversacional
  de escritorio la latencia importa más que la capacidad máxima, y cada turno reenvía el system
  prompt completo aunque esté cacheado; Haiku 4.5 es la alternativa más barata/rápida si hace falta
  apretar más, a costa de fidelidad de personaje). Configurable en `config.toml` → `[llm.claude]`
  (`model`, `max_tokens`). Detalles de la traducción de eventos:
  - System prompt como lista de bloques (`[{"type": "text", "text": system, "cache_control":
    {"type": "ephemeral"}}]`), no string plano — así es como Anthropic cachea el prefijo.
  - `max_tokens` es obligatorio en esta API (Rem usa 1024 por defecto: respuesta conversacional
    corta, no una tarea agéntica).
  - Traducción de eventos nativos → `Chunk`: `content_block_delta` con `text_delta` → `TextDelta`;
    `message_stop` (con el `stop_reason` de `message_delta` y el `usage` acumulado) → `Done`.
  - Tool calling: los argumentos llegan fragmentados como `input_json_delta` (`partial_json` por
    índice de bloque) — se concatenan y se parsean recién en `content_block_stop`, nunca delta por
    delta (el JSON parcial no es válido hasta estar completo).
  - Cada `Done` loguea `cache_creation_input_tokens`/`cache_read_input_tokens` por turno, para
    poder verificar a simple vista que el cache realmente pega.
- `yoru/llm/__init__.py`: `get_provider()` — decide el provider por `REM_LLM_PROVIDER` (env) >
  `[llm].provider` en `config.toml` > `"ollama"` por defecto (100% local, sin API key; hoy
  `config.toml` también fija `"ollama"`). Lee `config.toml` a través de
  `config.leer_config_toml()` (ver más abajo). Si falta la API key del provider elegido
  (`ANTHROPIC_API_KEY` para Claude), **falla acá mismo con un `RuntimeError` explícito** en vez
  de dejar que reviente recién en la primera petición con un error de conexión genérico — mismo
  criterio que `ClaudeProvider` rechazando una `api_key` vacía en su propio
  `__init__` (`OllamaProvider` no tiene ese chequeo, no necesita key). Falla con `ValueError` claro
  si se pide un provider que no existe.
- `yoru/llm/sentence_splitter.py`: `dividir_en_oraciones()` consume un `AsyncIterator[Chunk]` y emite
  oraciones completas apenas se detecta su final (`. ! ?` seguido de espacio, descarta fragmentos
  < 3 chars). Maneja el caso de que una oración llegue partida entre dos chunks de red. Lo usa
  `chat_sesion.procesar_turno()` para encolar cada oración hacia la voz apenas está lista (ver
  "SentenceSplitter conectado" más abajo).

**Cliente perezoso por event loop (Claude y Ollama)**: ni `ClaudeProvider` ni `OllamaProvider` crean su
cliente HTTP (`AsyncAnthropic`/`httpx.AsyncClient`) en `__init__` — lo arman recién
en el primer uso real, y lo recrean si el event loop actual cambió respecto al de la última llamada
(`_obtener_cliente()`). Motivo: un cliente httpx async que llega a abrir una conexión real queda con
su pool interno atado al loop que estaba corriendo en ese momento; si el provider se usara como
singleton y se lo llamara desde un loop nuevo — p. ej. un loop descartable por turno, el patrón del
`_drenar_stream_llm()` del viejo `Rem.py` — reusar ese cliente revienta con `RuntimeError: Event loop is closed`.
Reproducido con `httpx.AsyncClient` puro (sin mocks): un request exitoso en un loop + el mismo
cliente reusado en otro loop distinto falla así — pero **solo si el primer request llegó a completarse
con éxito** (una conexión que nunca se estableció, p.ej. por un 401, no deja pool que reusar, así que
un test con una API key inválida no alcanza para reproducirlo).

**`yoru/config.py`** (módulo compartido, en la raíz, no en `yoru/llm/`): `cargar_dotenv()` (carga `.env` al
entorno vía `os.environ.setdefault`, tolera valores con `=` dentro gracias a `split("=", 1)` — las
API keys pueden llevarlo) y `leer_config_toml()` (lee `config.toml` con `tomllib`/`tomli`, lo guarda en
memoria y solo lo relee si el archivo cambió; devuelve una copia), más un `leer_*()` por sección.
Antes era `tomlkit`, ~65 ms por lectura y 4 lecturas por mensaje (~250 ms) o 11 en
`preferencias.todas()` (721 ms); medido y cambiado el 2026-12-05. Un solo lugar que lee `.env`/`config.toml` — `yoru/llm/__init__.py` también lo usa,
en vez de tener su propia lectura duplicada.

**Banco de pruebas (`bench_chat.py`)**: un REPL de depuración con dos modos alternables en caliente (`SesionChat.cambiar_modo()`, ver "bench.py
eliminado" más abajo): `chat <texto>` corre un turno de LLM (streaming), `voz on|off` encadena la
respuesta al pipeline de voz (`yoru/voz/habla.py`), `state <estado>` / `open` controlan el avatar, `modo
ia|eco`, `reset`, `quit`. Cómo llega esos comandos al avatar depende de si detectó un servidor ya
corriendo — ver "Puntos de entrada" abajo.

## Modo eco (`yoru/llm/echo.py`) y `bench.py` eliminado
`EchoProvider` implementa el contrato de `LLMProvider` sin llamar a ningún modelo: busca el último
`Message` con `role="user"` en la lista (no asume que sea el último elemento, aunque en el uso normal
lo es) y lo emite tal cual como un único `TextDelta`, ignorando `system` y `tools` por completo, y
cierra con `Done(reason="stop")`. Sin estado, sin cliente HTTP, sin API key — nada que inicializar.
Registrado en el factory (`yoru/llm/__init__.py`) como provider `"echo"`, sin requerir configuración.
Sirve para que Rem repita con su voz lo que se escriba, sin IA de por medio: prueba TTS/lipsync/
avatar de punta a punta sin gastar tokens ni depender de que haya red o API key.

**`SesionChat` (en `bench_chat.py`)** agrupa `modo`/`provider`/`historial` y expone
`cambiar_modo(modo) -> bool` (`True` si hubo un cambio real, `False` si ya estaba en ese modo — el
REPL usa el valor de vuelta para no decir "historial limpiado" cuando no limpió nada) como una
función limpia, sin nada de `input()`/`print()` — el mismo mecanismo que va a usar el botón de la
futura ventana de chat en React para alternar entre la IA de verdad y el eco de prueba, no lógica
pegada a este REPL en particular. El historial no se mezcla entre modos: se limpia al cambiar (más
simple que mantener dos historiales en paralelo). Atomicidad: el provider nuevo se arma (`EchoProvider()`
o `get_provider()`, que puede lanzar si falta una API key) **antes** de tocar `self.modo`/
`self.historial` — si falla, la sesión queda exactamente como estaba, no a mitad de cambio.

**El contexto dinámico no se antepone en modo eco**: `_chat()` normalmente antepone
`construir_contexto_dinamico()` (fecha/hora/estado de la PC) al mensaje del usuario antes de
guardarlo en el historial, porque ese bloque existe para informarle al LLM — pero en modo eco no hay
LLM, así que incluirlo igual solo lograba que Rem leyera en voz alta el porcentaje de CPU, en contra
del propósito del modo (repetir tal cual lo que se escribió). `_chat()` ahora recibe
`incluir_contexto: bool` (default `True`, sin cambios para modo ia); `repl()` calcula
`sesion.modo != "eco"` para decidirlo. `--depurar-contexto-eco` (apagado por defecto) lo fuerza de
vuelta si hace falta ver ese bloque específicamente sin gastar tokens de un LLM real.

**`bench.py` eliminado**: existía para probar voz/lipsync/avatar con una frase suelta, sin pasar por
ningún LLM — exactamente lo que cubre el modo eco de `bench_chat.py`, y más (además tiene modo ia,
`voz on/off`, `SentenceSplitter`, etc.). Antes de borrarlo se comparó comando por comando contra
`bench_chat.py`: tenía dos que no existían del otro lado, `state <estado>` (dispara manualmente un
estado emocional del avatar) y `open` (abre el navegador en cualquier momento de la sesión, no solo
al arrancar) — los dos se portaron a `bench_chat.py` antes de borrar `bench.py`. Diferencia menor de
comportamiento que no se portó: `bench.py`'s `say` sintetizaba el texto completo como una sola unidad
TTS; `bench_chat.py` siempre pasa por `dividir_en_oraciones()`, así que un texto con varias
oraciones se parte en llamadas `_decir()` separadas — sin efecto perceptible con texto normal, solo
importa para probar la síntesis de una frase larga sin cortes.

## Personalidad: Kuroki Yoru (`yoru/chat/personalidad.py`)
Desde 2026-11-04 el personaje es **Kuroki Yoru**: otaku hikikomori de 19 años, fría, seca y desganada,
que llama "sirviente" al usuario, se cree superior y en el fondo le tiene aprecio (desde 2026-11-29,
por decisión de Esteban, sin la regla de "cero coqueteo, cero romance": tsundere, lo niega con
palabras y la cara la delata, ver "Emociones nuevas"). **Desde 2026-12-01, más tsundere** (pedido de
Esteban: "un poco más controladora, tsundere mejor dicho"): "seca y mandona" en vez de "fría y
desganada"; se preocupa con órdenes (come, duerme, no te desveles) y lo niega con una excusa absurda;
ante halagos o gracias se pone nerviosa (titubea, "baka"); celos leves mal disimulados (otra chica, otra
IA, una vtuber). Límite escrito en el prompt: manda por cariño, nunca le prohíbe nada ni lo hace sentir
culpable de verdad, y si él decide otra cosa refunfuña y lo acepta. Ejemplos de tono: 9 pares (fuera
"¿qué haces?", entran "¿cuántas horas se puede jugar seguidas?" y "¿qué opinas de las vtubers?"; hola,
gracias, amigo y "dejar para mañana" reescritos). A/B: `bancos/personalidad.py --antes <commit>`.
**Sin "go-shujin-sama"** (mismo día, pedido de Esteban): lo llama **"Amo"** cuando se burla o se hace
la superior (mismo sarcasmo, nunca sumisión de maid) y **"Esteban"** cuando se le escapa que le
importa o va en serio (el modo serio también: "sin llamarlo Amo"). Cambiado en el prompt, los
ejemplos, `frases_escritorio.json` (la caché de voz se regenera sola), la regla de no repetirlo en dos
reacciones seguidas (`escritorio_ui.js`), el README y el panel. La regla de voz de `_para_voz` para
"go-shujin-sama" se queda (historiales viejos). **Sin la muletilla まあ、どうでもいい** (también
pedido de Esteban): el prompt dice "español neutro, sin frases en japonés"; su regla de voz en
`_para_voz` se queda por los historiales viejos. Lo de abajo que hable de "go-shujin-sama",
"sirviente" o la muletilla es historia.
Sin signos de exclamación, "…" para las pausas, jerga otaku/internet ocasional y la
muletilla まあ、どうでもいい. Reemplazó a la "amiga paisa" (voseo, jerga antioqueña). El prompt
conserva las reglas duras (longitud, honestidad —corrige lo falso con burla en la primera frase—, no
inventar, herramientas, cuándo hablar de tecnología, emoción: casi nunca etiqueta, [FELIZ] solo
excepcional) y está en tú, no en voseo. El tono sale de los 8 ejemplos de `yoru/chat/ejemplos_tono.py` (turnos falsos; ningún mensaje de usuario cuenta
algo de la vida de Esteban, ver "Ejemplos de tono"). Desde 2026-11-05 el prompt incluye "Cómo se te nota
el aprecio" (ideas de las personalidades tsundere/bro de Nerumi, reescritas) y el modo serio se detecta
en código (ver "Modo serio y tope de oraciones"), con su propio ejemplo por categoría.
Antes del TTS, `chat_sesion._para_voz()` cambia "!"/"¡" por puntos, la muletilla japonesa por
"maa, dou demo íi" (Piper/espeak "es" no lee japonés; con "ii" leía el romano II, "dos", y una "í" sola
como "í acentuada") y "skill issue"/"npc(s)" por "skil íshiu"/"enpisí(s)". Medido con
`voz.phonemize()`; los WAV de las variantes probadas están en `~/Descargas/prueba-voz/`. El chat
muestra el texto tal cual.
Si se agrega o quita una tool, actualizar la regla "HERRAMIENTAS" del prompt.

## Nada volátil en el system prompt (para que el prompt caching funcione)
El caching de prompts en los proveedores de inferencia (Ollama y Claude) exige que el prefijo sea
idéntico byte a byte entre llamadas para reusar el cache — cualquier cambio en el system prompt
(fecha, hora, estado de la PC, etc.) rompe el cache en cada turno y obliga a pagar el prompt
completo siempre. Por eso:
- `construir_prompt_sistema()` (usado como mensaje `system`) contiene **solo** contenido estable:
  personalidad y reglas. La memoria larga va aparte, como mensaje después de los ejemplos de tono
  (ver "Ejemplos de tono (few-shot)").
- Todo lo volátil (fecha/hora) va en
  `construir_contexto_dinamico()`, que se antepone al **último mensaje del usuario** en cada turno
  (dentro de `chat_sesion.procesar_turno()`), nunca al system prompt. El estado de la PC ya no va en
  el contexto: es la herramienta de solo lectura `estado_pc` (ver "Acciones del sistema en rem_chat").
- Regla para futuros cambios: si algo cambia en cada turno (timestamps, métricas en vivo, conteos),
  no va en `construir_prompt_sistema()`.

## Ninguna llamada al LLM sin intervención del usuario
Requisito firme del proyecto: la API (Claude, o el provider que esté activo) solo se usa cuando el
usuario escribe o habla.
- No hay saludo generado al arrancar, ni recordatorios por timer. (El viejo `Rem.py` tenía los dos
  —`bienvenida()` con frases estáticas y `RECORDATORIOS` apagados por defecto— más
  `extraer_memoria_importante()` cada 8 mensajes; se fueron con él. Si se porta la extracción de
  memoria, que siga siendo consecuencia de turnos del usuario, nunca de un timer.)
- La precarga de Ollama al arrancar (ver "Precarga de Ollama") no es una llamada a una API de pago:
  es el modelo local evaluando el prefijo fijo, sin generar respuesta para nadie.

## Panel de chat en la ventana de escritorio
> **Histórico (2026-11-21)**: el panel ya no ocupa la mitad derecha: es el historial flotante (Ctrl+H); ver "Escena pintada del modo ventana".
`rem_chat.py` ya tenía la ventana y la escena 3D; faltaba el chat en sí. Se agregó como
HTML/CSS/JS vanilla dentro de `web/rem_avatar.html` (nada de frameworks ni dependencias externas,
como pide el proyecto) — ocupa la mitad derecha de la ventana, opaca, encima del canvas.

**Por qué el canvas se deja a tamaño completo en vez de reducirlo a la mitad izquierda**: se
evaluaron dos diseños — (a) canvas a ancho completo con el panel como `<div>` opaco encima
(`position:fixed; right:0; width:50%`), o (b) redimensionar de verdad el renderer/cámara a la
mitad izquierda. Se eligió (a): más simple, y sin cambios a `recalcularEncuadre()`/el listener de
`resize`, ya probados. El costo (renderizar píxeles que quedan tapados por el panel) es
insignificante para esta escena (una malla + una cuadrícula, sin post-procesado) — no es
comparable al problema de rendimiento que en su momento motivó acotar la layer surface del overlay (ver
"Layer surface acotada" más arriba), que era un canvas del tamaño del MONITOR ENTERO
permanentemente, no la mitad de una ventana normal.

**Estructura**: header (selector de modo ia/eco + botón de reset) → lista de mensajes (scrolleable)
→ línea de estado (pensando/hablando) → input + botón de enviar. Burbujas diferenciadas: `.msg.user`
alineada a la derecha, fondo sólido; `.msg.rem` alineada a la izquierda, con borde y glow cian sutil
(`box-shadow`) a tono con el suelo synthwave (reusa los mismos tonos que `CONFIG.suelo.colorLinea`/
`colorFondo`, hardcodeados en el CSS del `<head>` porque el CSS no puede leer `CONFIG`, que se
define recién en el `<script type="module">`). Tipografía: pila del sistema
(`-apple-system, ..., sans-serif`) — sin cargar ninguna fuente externa.

**Streaming palabra a palabra**: cada `chat_delta` que llega por WebSocket se concatena directo al
`textContent` de la burbuja de Rem en curso (`burbujaRemActual`), sin esperar a que dividir_en_
oraciones() ni ningún otro agrupador termine — confirmado en vivo que el backend manda fragmentos
sub-palabra reales (`"Est"`, `"oy"`, `" prob"`, ...), no oraciones completas de una. La burbuja de
Rem se crea recién con el PRIMER `chat_delta` (no al mandar el mensaje), así el estado "pensando"
(sin burbuja todavía) se distingue visualmente de "hablando" (burbuja creciendo).

**Indicador de estado, en sintonía con el estado real del avatar**: el panel no inventa un estado
propio — dispara los mismos `enviar_estado()` que ya mueven el cuerpo de Rem (thinking al arrancar
el turno, talking con el primer fragmento, idle al terminar o si algo falla), así que el indicador
de texto del panel (con un punto que pulsa) y la pose/gesticulación del avatar quedan
sincronizados sin necesidad de audio real — este panel es solo texto, no pasa por TTS/lipsync
en absoluto (el pipeline de voz no se tocó).

## Paleta de comandos "/" en el panel de chat

Comandos escritos en el input del panel que se resuelven **enteros en el frontend**: nunca salen por
el WebSocket, no generan `chat_message` ni turno del LLM. Motivo de diseño: el registro de clips solo
lo resuelve `web/rem_avatar.html` (con `Animaciones/catalogo.json`), así que el backend no tiene nada que
aportar. Todo vive en `crearPanelChat()`.

**`COMANDOS`**: `{ animaciones: {descripcion, listar(), ejecutar(arg)} }`. `listar()` es opcional y es
lo que le da a la paleta un **segundo nivel**. Un solo argumento posicional a propósito — no hay
parser genérico de flags. La estructura queda lista para sumar `modo`/`voz`/`reset` después.

**Apertura**: solo si el texto empieza por `/` **como primer carácter** — `a/b` o `hola /animaciones`
no abren nada (`parsearEntrada()` devuelve `null`). Filtra en vivo con lo que se siga escribiendo.

**Dos niveles**: `/` lista los comandos; al elegir `/animaciones` el input queda en `"/animaciones "`
y la paleta pasa a listar los clips con estado `'ok'` **por su etiqueta**; al elegir uno se ejecuta y
el input se limpia.

**Teclado**: `ArrowUp`/`ArrowDown` navegan, `Enter`/`Tab` seleccionan, `Escape` cierra, click también
(vía `mousedown` + `preventDefault`, para no perder el foco del input entre niveles). **La paleta se
atiende al principio del MISMO listener de `keydown` que el envío** — no en un listener aparte: así el
`preventDefault()` de `Enter` llega seguro antes de `enviarMensaje()` sin depender del orden en que se
registraron los handlers. Con la paleta abierta `Enter` **nunca** envía, ni siquiera sin coincidencias
(si no, un `/anim` a medio escribir se le mandaría al LLM).

**CSS**: `#chat-paleta` es `position:absolute; bottom:100%` dentro de `#chat-inputbar`, que por eso
pasó a `position:relative` — queda siempre dentro del panel de chat. Con los 17 clips de entonces medía 240px de
alto visible sobre 535px de contenido, o sea scroll propio y cero desbordamiento (medido en vivo con
`getBoundingClientRect()`).

**Regla de disparo** (`dispararClipManual()`):
- Usa **la misma** `window.dispararClipDebug()` que el handler WS `debug_clip` de `bench_chat.py` —
  no hay lógica duplicada.
- Si el clip tiene `giraCuerpo` **y hay voz sonando**, no se dispara: queda en `_clipEnEspera` y sale
  al vaciarse la cola de audio, con burbuja de sistema avisando. Solo se guarda **uno**; un pedido
  nuevo reemplaza al anterior.
- Si `giraCuerpo` es `false`, dispara al momento aunque esté hablando.
- Todo disparo manual resetea `_gestoTimer`, para que no se encadene un gesto espontáneo encima.
- Feedback con burbuja `.msg.sistema` (`▶ <etiqueta>` / `⏳ ... en espera`), ya distinta de las de
  usuario y de Rem.

### Un clip manual no lo interrumpe ni el audio ni un estado sin clip

`updateGestos()` corta cualquier gesto si hay audio ("la voz manda"), así que un clip pedido a mano
mientras Rem hablaba **moría al frame siguiente**. Se marca la acción con `_esManual` **en la propia
`AnimationAction`**, no en una variable de módulo — mismo criterio que evitó repetir el bug de
`_gestoActivo`: cuando `_accionActual` cambia o se anula, el flag se va con ella y no puede quedarse
pegado (`hayClipManual()` lo lee de ahí). Con eso:
- `updateGestos()` no lo corta por audio ni por estado.
- `sincronizarClipConEstado()` lo respeta si el estado nuevo **no** trae clip propio (`idle`/`talking`)
  — si no, terminar de hablar (`talking → idle`) cortaba a la mitad el clip recién pedido. Un estado
  **con** clip mapeado (`thinking`/`sad`/...) sigue ganando.
- Alcanza también al `clip <nombre>` de `bench_chat.py`, que pasa por la misma función.

### Dos salidas para el clip en espera, no una

`_avanzarCola()` (cola de audio vacía) es la salida obvia, pero **solo corre si hubo audio real**. Con
la voz del panel apagada no hay ninguno y aun así el backend manda `estado='talking'` con el primer
delta: un clip encolado por "está hablando" se quedaba encolado **para siempre**. Por eso `animate()`
también llama a `_intentarLanzarClipEnEspera()` al salir de `talking`. La función revalida
`hayVozSonando()` antes de soltar nada, así que llamarla de más es inofensivo.

Además hay un rebote de **700ms** (`_ESPERA_TRAS_AUDIO_MS`) antes de disparar: con la voz por oraciones
(ver `SentenceSplitter`) la cola se vacía un instante **entre** dos frases de la misma respuesta, y sin
el rebote el giro salía a mitad de respuesta.

**`_gestoActivo` — todas las rutas nuevas lo liberan.** Encolar **no** lo toca (se pone recién en
`dispararClipDebug()`, en el disparo real), así que un clip que queda en espera y nunca se dispara
—reemplazado por otro, o la ventana se cierra— no deja nada colgado. Las rutas de token obsoleto y de
error de carga ya lo liberaban.

**Verificado en vivo** con una autoprueba temporal contra el DOM real dentro de la ventana (inyectada,
ejecutada y eliminada): **20/20** comprobaciones — `a/b` no abre, `Enter` con la paleta abierta no
envía (ni con la lista vacía), filtrado en vivo, los dos niveles, comando desconocido a burbuja de
sistema sin enviar, clip sin giro disparando al instante mientras habla, y el ciclo completo
giro → espera → disparo al terminar. Tras 5 disparos manuales seguidos los gestos espontáneos
volvieron solos (prueba de que `_gestoActivo` no quedó colgado), y `bench_chat.py` con
`clip VRMA_06` siguió funcionando igual.

## WebSocket bidireccional y `yoru/chat/chat_sesion.py`
El WS de `:18766` es bidireccional. `_ws_handler()` en `yoru/servidor/rem_avatar_server.py` procesa lo que manda
el cliente (el panel de `web/rem_avatar.html`, o `bench_chat.py` en modo cliente), con mensajes tipados
por un campo `tipo`:

| Dirección | tipo | Payload | Qué hace |
|---|---|---|---|
| cliente → Python | `hola` | `{rol: "avatar"\|"panel"\|"debug"}` | Lo primero que manda cada cliente: su rol (ver "Roles de cliente WS" abajo) |
| cliente → Python | `chat_message` | `{texto}` | Corre un turno completo contra el LLM activo |
| cliente → Python | `cambiar_modo` | `{modo: "ia"\|"eco"}` | Cambia el provider de la sesión de chat compartida |
| cliente → Python | `reset` | — | Limpia el historial de la sesión de chat compartida |
| cliente → Python | `voz` | `{activa: bool}` | Interruptor de voz del panel (`set_voz_chat_activa()`) |
| cliente → Python | `estado` | `{estado}` | Pide poner el avatar en ese estado — se valida y se re-difunde a todos (lo usa el comando `state` de `bench_chat.py` cliente) |
| cliente → Python | `debug_clip` | `{nombre}` | Depuración: dispara un clip VRMA por nombre — se re-difunde a todos (comando `clip` de `bench_chat.py`, ver "Animación de cuerpo con clips VRMA") |
| cliente → Python | `prefs_get` | — | Pide las preferencias efectivas (respuesta `prefs_estado`, solo a quien pregunta) |
| cliente → Python | `prefs_set` | `{seccion, cambios, id?}` | Aplica un parche de preferencias (ver "Preferencias del panel de control") |
| Python → cliente | `prefs_estado` | `{prefs, propias, modo}` | Todas las secciones, valores efectivos; `propias` = claves que vienen del panel, por sección |
| Python → cliente | `prefs_actualizadas` | `{seccion, prefs, propias, id}` | Un cambio aplicado — se difunde a TODOS (avatar y paneles) |
| Python → cliente | `prefs_error` | `{seccion, mensaje, id}` | Parche rechazado — solo a quien lo mandó, no como `error` (eso es burbuja del chat) |
| Python → cliente | `debug_clip` | `{nombre}` | El avatar corre ese clip una vez y vuelve al reposo |
| Python → cliente | `estado` | `{estado}` | Estado emocional/de habla del avatar |
| Python → cliente | `audio` | `{url, timeline}` | WAV a reproducir + timeline de visemes |
| Python → cliente | `chat_delta` | `{texto}` | Un fragmento de la respuesta, tal como llega del LLM |
| Python → cliente | `chat_done` | — | Fin del turno |
| Python → cliente | `modo_actual` | `{modo}` | El modo activo — se manda tras cualquier cambio real |
| Python → cliente | `error` | `{mensaje}` | Algo falló (turno ya en curso, falta API key, modo/estado inválido) |

**`SesionChat` se extrajo de `bench_chat.py` a `yoru/chat/chat_sesion.py`** (junto con una función nueva,
`procesar_turno()`) para que el REPL y el panel de chat usen la misma clase en vez de dos copias.
`procesar_turno()` es una versión "en crudo" del turno: emite cada `TextDelta` tal como llega vía
un callback `on_delta`, sin agrupar por oración — a propósito distinta de `_chat()` en
`bench_chat.py`, que sigue intacta (agrupa con `dividir_en_oraciones()` para encolar hacia
TTS/avatar). No se tocó `_chat()` ni nada del pipeline de voz: el panel de chat es un consumidor
nuevo y separado, no un reemplazo.

**La sesión de chat es un singleton compartido, no uno por consumidor**: `rem_avatar_server.
obtener_sesion_chat()` construye (perezoso, recién en el primer uso real) una única `SesionChat` +
snapshot de memoria por proceso, y tanto `_ws_handler()` (panel HTML) como `repl_standalone()` de
`bench_chat.py` la usan — la MISMA instancia cuando corren en el mismo proceso (`bench_chat.py` en
modo standalone). Por eso cambiar de modo desde el botón del panel también lo ve el comando `modo`
del REPL standalone y viceversa: son el mismo objeto. `cambiar_modo_chat()` es el punto de entrada
único (lo llaman `_ws_handler` y el comando `modo` del REPL standalone) — además de mutar la sesión,
manda `modo_actual` por WebSocket. En modo cliente, `bench_chat.py` no toca `SesionChat` directo:
manda `cambiar_modo` por WS y el servidor (el proceso de `rem_chat.py`) lo aplica sobre SU singleton.

Perezoso a propósito: construir la sesión recién en el primer `chat_message`/`cambiar_modo`/`reset` real evita pagar `get_provider()` (que
puede lanzar sin API key) o leer `memoria_larga.json`/`memoria_sistema.json` para quien no la pide.

**Turnos serializados con un flag, no una cola**: `_procesar_mensaje_chat()` rechaza un
`chat_message` nuevo con un `error` si ya hay un turno en curso (`_chat_turno_activo`, guardado con
un `threading.Lock` normal, nunca sostenido a través de un `await` — sostener un `threading.Lock`
mientras se espera algo en un loop de asyncio de un solo hilo puede colgar ese mismo hilo si otra
tarea del mismo loop necesita el mismo lock antes de que se libere). Suficiente para el caso real
(un usuario, un panel) y evita interlear dos streams de `chat_delta` en la misma lista de mensajes,
que sería confuso incluso sin ningún problema de concurrencia real de por medio.

**Verificado en vivo, end to end**: cliente WebSocket de prueba conectado al mismo `:18766` que usa
`rem_chat.py` — `cambiar_modo` a `eco` sincronizó el selector del panel real (con la nota de
sistema "Modo: Eco" y el historial limpio) sin tocar nada de la ventana directamente; `chat_message`
en modo `ia` (provider real, Ollama) devolvió fragmentos sub-palabra reales por `chat_delta` y
terminó en `chat_done`, con la burbuja de Rem creciendo en la ventana real a medida que llegaban;
turnos repetidos en secuencia (varios `chat_message` uno tras otro) generaron una burbuja nueva por
turno sin errores ni mezclarse. Corregido en el camino: la primera versión de
`_procesar_mensaje_chat()` no pasaba `incluir_contexto=False` en modo eco, así que el panel iba a
repetir en voz—en texto, acá—el bloque de fecha/hora/CPU en vez de lo que se escribió (mismo bug
que ya se había corregido una vez en `bench_chat.py`, reintroducido acá por no compartir esa
decisión con `procesar_turno()`; ahora `_procesar_mensaje_chat()` calcula
`incluir_contexto = sesion.modo != "eco"` igual que `repl()`).

## Precarga de Ollama al arrancar, y por qué el tok/s real varía tanto

**Precarga**: `rem_chat.py` lanza `llm.precargar_provider()` en un hilo de fondo junto a las de la voz y
STT. Con Ollama llama a `OllamaProvider.precargar()` — una petición a `/api/chat` con `messages`
vacío (Ollama carga el modelo y responde `done_reason: "load"`, sin generar). Tiene que llevar las
MISMAS `options` (`num_gpu`, `num_ctx`...) y `keep_alive` que las peticiones reales: Ollama recarga
el modelo si cambian las opciones de carga, y una precarga con otros valores no serviría. Con
Claude no hace nada. No bloqueante: si falla solo lo loguea (`[LLM] precarga falló`). Medido: el
modelo carga en ~4 s en paralelo con RVC y Whisper, sin OOM de VRAM (3238 MiB usados con los tres), y
el primer turno reporta `carga del modelo: 1ms` (antes ~6,7 s). Ojo: `keep_alive = "10m"` sigue
descargando el modelo tras 10 min sin uso, y el primer turno de después vuelve a pagar la carga; la
precarga solo cubre el arranque. El log por turno de `[Ollama]` ahora incluye los tokens/tiempo del
prompt y los tok/s de generación.

**La precarga también evalúa el prefijo fijo** (`chat_sesion.precargar_prefijo(tools)`, lanzado por
`rem_chat.py` con `acciones.tools_disponibles(MODO)`): system + tools + ejemplos de tono + memoria
larga, más un mensaje de usuario de relleno y `num_predict: 1`. Así ese prefijo queda en la caché KV
de Ollama y el primer turno solo evalúa lo nuevo. Para que la caché pegue, el prefijo tiene que
serializarse idéntico al de un turno real: `OllamaProvider._payload()` lo arman `stream_chat()` y
`precargar()` con el mismo código, `chat_sesion._prefijo_fijo()` lo comparten `procesar_turno()` y la
precarga, y las **tools tienen que ser las del modo activo** (el template del modelo las mete en el
bloque system; ventana y overlay ofrecen tools distintas). `num_predict` no es opción de carga: no
provoca recarga del modelo.
Medido (2026-09-27, con corriente, GPU P0; modelo descargado entre corridas, A/B alternados, 4 rondas,
primer turno "Hola, Rem." con las tools de ventana, ~1913 tok de prompt): precarga vieja (solo carga)
→ 1er token a **~2,0 s** (prompt evaluado en ~1970 ms); precarga con prefijo → 1er token a **~0,29 s**
(~256 ms). La precarga tarda ~2 s más (3,7 s vs 1,7 s), pero en segundo plano. Sigue valiendo lo de
`keep_alive`: tras 10 min sin uso el modelo se descarga y el primer turno de después paga carga y
prefijo.

**El "5 tok/s del primer turno" NO era Whisper ni competencia por núcleos.** Investigado con un banco
directo contra Ollama (mismo payload que `OllamaProvider`, prompt real de ~1170 tokens):
- **Whisper no compite en régimen estable**: con `faster-whisper` transcribiendo en bucle continuo
  (peor caso, `cpu_threads` 0/2/1) los tok/s de Ollama quedaron dentro del mismo rango que sin él
  (6,0-6,3 con Whisper, 6,6 sin). En el uso real ni siquiera coinciden: la transcripción termina
  ANTES de que empiece el turno de LLM, y un `ptt_start` mientras Rem responde se ignora. No se
  tocó `cpu_threads` de faster-whisper (nada que limitar).
- **Tampoco los hilos de CPU**: `num_thread` = default/4/8/12 dan 6,5-6,6 tok/s, idénticos. La
  decodificación no está limitada por los núcleos.
- **Causa medida: estado de energía de la GPU.** Durante la generación la GPU sube un instante a P3
  (memoria a 5470 MHz, ~19,7 tok/s la primera generación corta) y enseguida cae a **P5 con memoria a
  810 MHz y PCIe gen 2** (de gen 4) — y ahí se queda: ~6,6 tok/s constantes, un valor tan estable
  que delata un tope fijo, no ruido. La decodificación con 24 capas en GPU está limitada por ancho de
  banda de memoria. `nvidia-smi -q -d PERFORMANCE` reporta `SW Power Cap: Active` y `SW Thermal
  Slowdown: Active`, y **el portátil estaba en batería** (`ACAD online=0`, `BAT1 Discharging`, 29%).
  Una carga CUDA concurrente (imitando a RVC) no la saca de P5.
- **Verificado con corriente conectada** (el equipo se enchufó a mitad de la sesión, batería 16-19%
  cargando): la GPU pasa a **P0, memoria a 6001 MHz, PCIe gen 4**, y Ollama da **21,7-22,2 tok/s
  estables** (5 generaciones seguidas, banco directo) y ~20 tok/s por `rem_chat.py` — 3,3× lo de
  batería, y coincide con la tabla de calibración de `num_gpu` (20,7). O sea: en batería ~6,6 tok/s,
  con corriente ~20-22. Los ~16-17 tok/s de aquella corrida de `rem_chat.py` en batería siguen sin
  causa confirmada (no se muestreó la GPU). Forzar relojes en batería (`nvidia-smi -lmc`) requiere
  root y no se hizo.
- **Ninguna medición de tok/s sin este dato**: el log `[Ollama]` de cada turno ahora termina con
  `energía: AC (batería 18% cargando) | GPU P0→P0 (mem 6001 MHz)` (`yoru/llm/_energia.py`: `/sys/class/
  power_supply` + `nvidia-smi`, de mejor esfuerzo — `n/d` si no están). La GPU se muestrea al llegar
  el primer token y al terminar (`P3→P5`: sube a P3 un par de segundos y luego cae; mirar solo uno
  engaña). También va en `Done.usage` (`energia`, `gpu_pstate_inicio/fin`, `gpu_mem_mhz_fin`).

## Contexto dinámico condicional, historial limpio y prompt sin acciones (rem_chat: ventana Y overlay)

Un "Hola, Rem." recibía respuestas como "tu disco está casi lleno" (medido: **6 de 6**) y, en otra
prueba, leía los 11 GB de RAM como espacio en disco. Causa: el bloque volátil que se anteponía a cada
mensaje (`[ESTADO ACTUAL DE LA PC: … Disco /: 13.8 GB libres]`) y ~665 de los ~1020 tokens del system
prompt (catálogo de acciones JSON, reglas de seguridad, instrucción de "MEMORIA DEL SISTEMA"), que
empujaban a un modelo de 4B a hablar de discos, archivos y comandos. Cambios, todos en el camino
compartido `chat_sesion.procesar_turno()` (ventana y overlay lo usan igual):

1. **Contexto condicional, con palabras clave en `config.toml` -> `[contexto]`.** Cada línea tiene su
   modo (`linea_pc`, `linea_fecha`: `"condicional"` | `"siempre"` | `"nunca"`) y su lista
   (`palabras_pc`, `palabras_fecha`), con coincidencia por palabra completa/frase sin distinguir
   mayúsculas ni tildes (`"ram"` no salta con "programa"; `personalidad.palabra_clave_pc()`). Sin
   ninguna coincidencia el mensaje va tal cual, sin bloque alguno. `memoria_sistema` (archivos/carpetas
   conocidos) ya no se inyecta en rem_chat: solo servía a las acciones de búsqueda, que rem_chat no
   ejecuta. La línea de PC, cuando se inyecta, va sin la hora duplicada ni el `[PC]` anidado y con
   etiqueta neutra (`obtener_info_pc()`). Cada turno loguea `[Contexto] fecha|PC|nada`.
   Como bonus, `obtener_info_pc()` (0,2 s de `cpu_percent`) ya no corre en cada turno.
   **Después se quitó la línea de PC del todo** (`linea_pc`/`palabras_pc` ya no existen): aun
   condicional, el modelo sacaba la PC/RAM en saludos. Ahora es la tool `estado_pc`, que el modelo
   llama solo si le preguntan. Solo queda la línea de fecha (`palabra_clave()` hace la coincidencia).
2. **La fecha también es condicional — decidido con datos.** Se probó primero una variante con SOLO
   fecha/hora (sin la línea de PC): 0 de 6 derivaban. Pero por el pipeline real (`chat_message` por WS,
   prompt sin acciones) la fecha se leyó en voz alta sin que nadie la pidiera en 1 de 5 y 1 de 12
   respuestas a "Hola, Rem." (~2 de 23, ≈9%). La regla acordada era "si no desvía, la fecha va siempre": no se cumplía del todo, así que
   `linea_fecha = "condicional"` (palabras: hora, fecha, día, hoy, mañana, ayer, semana, mes, año…).
   **Desde 2026-11-05 los disparadores son solo preguntas explícitas** ("qué hora", "hora es", "qué
   día es", "a cuántos estamos", "día de la semana", "qué año es"...): con palabras sueltas ("hoy",
   "día", "tarde") la fecha se colaba en charla normal y Yoru la recitaba.
   Volver a "siempre" es una línea de config.
3. **El historial guarda solo el texto del usuario.** Antes cada turno se guardaba con su bloque de
   fecha/PC pegado y lo arrastraba para siempre (datos caducos que el modelo terminaba comentando). Ahora
   `procesar_turno()` anexa `Message(user, texto)` al historial y arma aparte, solo para ese turno, la
   copia del último mensaje con el contexto. Verificado con un provider falso que captura lo enviado:
   historial limpio, cero mensajes anteriores con `[FECHA`/`[ESTADO`.
4. **Sin el bloque ACCIONES DEL SISTEMA + REGLAS DE SEGURIDAD + MEMORIA DEL SISTEMA** en el prompt
   de rem_chat. Prompt de un "Hola": **1166 → ~416 tokens**. (Primero era un recorte opcional,
   `con_acciones=False`; al eliminar `Rem.py`, su único otro usuario, el bloque se borró del texto.)

**Medido (el modelo tiene temperatura 0,7; muestras chicas, es evidencia, no prueba)**, 6 × "Hola, Rem.":
prompt completo + contexto completo: 6/6 comentan PC/disco. Sin acciones pero con contexto completo:
5/6. Sin acciones y sin contexto: 0/6. Solo fecha/hora: 0/6 en el banco directo, pero ~2/23 leyéndola en voz alta por el pipeline real. Con
ambas líneas condicionales (pipeline real, 12 × "Hola, Rem."): 0/12 mencionan la fecha, 0/12 datos de
PC. Y las preguntas que sí las necesitan funcionan: "¿Qué hora es?" → "Es 16:55"; "¿Cuánta RAM estoy
usando?" → "12.5 GB" (real: 12); "¿el disco?" → "13.8 GB libres" (real: 14 G). Lo que sigue pasando (el modelo inventa
charla técnica: "los logs del servidor", "¿ya actualizaste el kernel?") **no viene del contexto**: es
el propio modelo de 4B con la personalidad técnica.

### Acciones del sistema en rem_chat (`yoru/chat/acciones.py`)

rem_chat ejecuta acciones por **tool calling nativo** (`stream_chat(tools=...)`), no por JSON en el
texto (que en modo voz se leería en voz alta). `yoru/chat/acciones.py` tiene 5 tools fijas (más `hacer_gesto`, que depende del avatar conectado:
ver "F5b" en "Live2D"): `abrir_programa`, `abrir_web`, `buscar_en_internet`, `apagar_pc` (con
confirmación) y `buscar_archivos`. Ver "Programas, páginas y búsquedas (2026-12-01)" justo debajo.
`bench_chat.py` llama a `procesar_turno()` **sin** `tools=`.

### Programas, páginas y búsquedas (2026-12-01)
Pedido de Esteban: siempre decía «Abriendo Firefox.» (frase fija) y a «búscame un video en youtube»
contestó «No puedo abrir youtube… no lo sé hacer»; a «En el navegador firefox», «No.» (sin disparador,
el turno iba sin tools). Rehecho con el patrón de las APIs de tool calling (Groq/OpenAI, Ollama,
Anthropic):
- **Bucle de herramientas** (`procesar_turno`): la tool se ejecuta y su resultado vuelve al modelo como
  mensaje `role="tool"` (`Message.tool_calls`/`tool_call_id`/`tool_name`; cada proveedor lo traduce:
  `_mensaje_openai`, `_mensaje_ollama`, `_mensaje_claude`); lo que escribe después es la respuesta, con
  su tono y su etiqueta de emoción. Si falla puede probar otra tool en el mismo turno: como mucho
  `_MAX_LLAMADAS_TURNO` (3) llamadas y nunca la misma tool con los mismos argumentos. Las tool calls
  no quedan en el historial (solo el texto final). Si el modelo no escribe nada o se cae tras actuar,
  `acciones.frase_respaldo()`. **Coste**: un turno con tool son dos llamadas (~2750 + ~2850 tok de
  prompt con Groq). Groq cachea este modelo (medido: 2048 de 2394 tok de caché en una llamada repetida,
  y los de caché no restan del límite; el log `[Groq]` dice cuántos), pero **comprueba el límite de
  entrada por minuto (ITPM 7000) con el pedido entero, antes de descontar la caché**: en ráfagas la
  segunda llamada da 429 (3 de 4 conversaciones cada 25 s en el banco). Por eso, solo en esa segunda
  llamada, un 429 de ≤ 4 s se espera y se reintenta Groq (`RespaldoProvider.espera_429_max_s`,
  `_ESPERA_429_TRAS_TOOL_S`) en vez de cargar Ollama en frío; el resto de turnos sigue igual.
- **Resultados como informe**, no como frase: `HECHO: …`, `ERROR: …`, `NO EXISTE: …`, `VARIOS: …`
  (pregunta cuál), `CANCELADO: …`.
- **`abrir_programa`**: índice de `.desktop` de las carpetas XDG (`XDG_DATA_HOME`, `XDG_DATA_DIRS`,
  Flatpak de `/mnt/datos`, Snap; el primero gana, `Hidden` tapa, `NoDisplay` fuera), cacheado 60 s.
  Compara nombre (también `Name[es]`), nombre genérico, `Keywords`, id y ejecutable; nombre exacto
  primero («steam» es Steam, no sus juegos), luego por puntaje con erratas («firefos»); variantes del
  mismo programa (Foot / Foot Client / Foot Server) → la de nombre más corto. Por tipo
  (`_TIPOS_PROGRAMA`: navegador, terminal, explorador de archivos, editor…) con el predeterminado del
  sistema (`xdg-settings`, `xdg-mime`, `$TERMINAL`). Lanza con `gio launch` (como un menú) y la salida
  del programa no va al log. Si no es un programa pero sí una página conocida («abre youtube»), la
  abre en el navegador. Sigue sin ejecutar nunca un nombre arbitrario.
- **`abrir_web(sitio, navegador?)`**: páginas conocidas (`_SITIOS`: YouTube, Netflix, WhatsApp Web,
  Gmail…) o una dirección; solo http/https (nada de `file:`/`javascript:`).
  **`buscar_en_internet(consulta, sitio, navegador?)`**: `_BUSCADORES` (google, youtube, wikipedia,
  imagenes, mapas, noticias, spotify, reddit, github, mercadolibre, anime). `navegador` = uno
  instalado con categoría WebBrowser, con su `Exec` y `%u` sustituido; sin él, `xdg-open` (hoy Chrome).
- **Seguimiento**: un mensaje de ≤12 palabras justo después de un turno que pidió o usó tools también
  las lleva (`SesionChat.tools_turno_anterior`), y el filtro de pertinencia lo lee junto con el
  mensaje anterior. Disparadores nuevos: navegador, internet, página, web, youtube, netflix… pon,
  reprodúce, muéstrame, llévame. `abrir_web`/`buscar_en_internet` exigen un verbo de pedido
  (`_RE_PEDIDO_WEB`): «ayer vi un video en youtube» ofrece las tools pero no abre nada.
- Regla HERRAMIENTAS del prompt: qué hace cada una, que YouTube/Netflix… son páginas, no programas,
  que no se niegue si una tool lo hace y que cuente el resultado con sus palabras.
- Pruebas: `tests/test_acciones.py` (carpeta de `.desktop` falsa, `Popen` falso, modelo falso para el
  bucle). Banco: `bancos/herramientas.py` (camino real con Groq u Ollama; el lanzador imitado, nada se
  abre; `--desde N`). Medido 2026-12-01 con Groq (14 conversaciones, una por minuto): **14/14 eligen
  la tool y los argumentos correctos** (YouTube con `sitio=youtube`, «en el navegador firefox» →
  la misma búsqueda con `navegador=firefox`, fotos → imagenes, Yarumal → mapas, Photoshop → «no está
  instalado» dicho por ella; los dos de control no abren nada), 0 «Abriendo X.», 0 copias del
  informe. Ejemplos: «Listo. Ya está abierto. No me hagas esperar, go-shujin-sama.» (firefox).
  Las frases de respaldo que salieron fueron por 429 en ráfaga o cortes de red de Groq (el banco usa
  Groq sin el respaldo ni la espera corta). Resultados: `bancos/resultados/2026-12-01_162*_herramientas_*`
  (la de las 16:24 tiene la de WhatsApp mal por un fallo del propio banco, ya corregido: dejaba el
  mensaje repetido en el historial en cada reintento; la de las 16:25 es en ráfaga, sin pausa).
  Sin medir: el modelo local (4B) y la app entera en el anidado.
- **Un turno que falla (429, red, confirmación que expira) ya no deja su mensaje en el historial**
  (2026-12-05: `procesar_turno` envuelve a `_procesar_turno` y lo quita, también si ya había dicho
  parte de la respuesta). Antes se quedaba sin respuesta; visto en el banco: con el mismo mensaje
  repetido 5 veces, el modelo contestó «¿Cuántas veces? Aquí tienes.». El filtro del seguimiento
  que salta esos mensajes se queda por los historiales viejos.

**`estado_pc` y `calcular` se quitaron (2026-11-05)**: con las tools en cada turno, el modelo de 4B las
llamaba sin motivo — "me despidieron del trabajo" → `estado_pc` en 2 de 2, "examen de cálculo" →
`calcular` ("Da 30."), y después imitaba esas cifras de CPU/RAM en respuestas normales. Su código
(evaluador AST de `calcular` incluido) está en git hasta el commit anterior a ese cambio. `psutil` salió
de `requirements.txt` (nada más lo usaba). La regla HERRAMIENTAS ahora dice "No ves el estado de la PC:
nunca inventes esas cifras".

**Tools bajo demanda** (`chat_sesion.pide_herramientas()`): las tools solo se le mandan al modelo si el
mensaje contiene un disparador de `config.toml` → `[herramientas].disparadores` (palabra completa, sin
tildes; `"busca*"` acepta cualquier terminación; formas verbales a propósito: `lanza`/`lanzar*`, no
`lanza*`, que pegaba con "lanzamiento"). Se loguea `[Tools] sí, por 'abre*'` / `no`. Prefijo medido:
**1597 tok sin tools, 2126 con tools** (antes 2374 siempre, con 6 tools). Alternar no rompe la caché:
Ollama conserva los dos prefijos, y solo la primera aparición de cada variante paga la evaluación
completa (~0,9 s sin tools, ~1,7 s con tools); después cada turno evalúa en ~130 ms alterne o no.
Por eso `precargar_prefijo()` calienta las dos variantes. Además el **final del system prompt** cambia con la
variante (`construir_prompt_sistema(con_herramientas=)`): con tools lleva la regla HERRAMIENTAS; sin
tools, una sola línea ("solo hablas; no ofreces hacer nada en la PC ni fuera de ella"). Prefijo: **1518
tok sin tools, 2133 con tools**; la caché se comporta igual (cada variante paga su primera evaluación,
1,4 s / 1,85 s en frío, y luego ~140-165 ms alternando). Ofrecimientos de acciones no pedidas: 10 de 20
turnos largos con la regla siempre presente → 1 de 34 turnos con la línea de "solo conversas". Banco del 2026-11-05 (33 turnos): tools
ofrecidas 1 vez ("abre steam" → `abrir_programa`), 0 llamadas espurias. Efecto secundario visto: sin
tools en una conversación larga, Yoru empieza a ofrecer acciones que no tiene ("si quieres que busque
X, dímelo", "déjame ver la lista de paquetes") y el patrón se repite turno a turno.

**Marcas en el texto** (`chat_sesion._quitar_marcas()`): el modelo a veces escribe como texto una tool
call o una etiqueta inventada (`[ENJOYED abrir_programa('steam')]`). Un filtro del stream quita todo
lo que va entre corchetes y las llamadas tipo `nombre_con_guion('...')` o `nombre('...')` antes del
chat, la voz y el historial, y lo loguea (`[Marcas] quitado de la respuesta ...`). Retiene solo la
última palabra (o un `[` abierto) hasta ver qué la sigue. Probado con 500 particiones aleatorias de
cada caso: resultado idéntico. `_para_voz()` aplica la misma limpieza como red de seguridad. Efecto
aceptado: un `print('hola')` en una explicación técnica también se quita.

**Prueba con stubs (2026-09-27, histórica: aún con 6 tools siempre presentes)**: las tools con efectos
(abrir/apagar/navegador/archivos) se reemplazan por stubs; `estado_pc`/`calcular` corren de verdad.
15/15 llamadas correctas (2 por tool con efectos, 4 `estado_pc`, 3 `calcular` con el resultado
correcto). Controles sin tool: 5/6 — "abrí tu mente, parce" abrió un programa (el falso positivo
con modismos ya conocido). `calcular` ×3 con 12×7, 15 % de 240 y 3 GiB en MiB: 9/9 (`12*7`,
`240*0.15`, `3*1024`). Caché: el prefijo (system + tools + ejemplos) se serializa idéntico entre
turnos; tras la precarga, cada turno evalúa ~2330 tok en 244-459 ms (en frío: 2271 ms).

El resto del catálogo viejo (`ejecutar_comando`, mover/copiar/eliminar, volumen, captura, etc.) se
eliminó con `Rem.py` (recuperable del commit del 2026-09-22, «feat: portar 4 herramientas del ejecutor de acciones a rem_chat (tool calling nativo)»). Si se porta algo de ahí:
- **Auditoría de seguridad propia del nuevo contexto**, no solo mover código: en rem_chat la entrada
  también llega por VOZ (STT), es decir, texto que puede venir mal transcrito o de audio ajeno; la
  confirmación tiene que funcionar en GTK/overlay (¿cómo confirma una acción destructiva una
  superficie click-through con una caja de texto?); y la regla "toda acción destructiva pasa por
  confirmación" no puede degradarse por comodidad.
- Actualizar la regla "HERRAMIENTAS" de `yoru/chat/personalidad.py` para que liste lo que existe.

    # IMPORTANTE: 
    AL MOMENTO DE HACER COMMIT NO PONGAS TU AUDITORIA Claude/Anthropic DETRO DEL COMMIT

## Recorte del historial (num_ctx) — `yoru/chat/tokens_contexto.py`

**Qué hace Ollama si el turno no cabe** (verificado 2026-11-05, Ollama 0.33.3, num_ctx 4096: system con
un secreto, un ejemplo con otro, 40 pares de relleno): conserva el mensaje de system pero descarta los
mensajes más viejos, que son **los ejemplos de tono** (el modelo recordaba el secreto del system y había
perdido el del ejemplo), y llena hasta ~3968 tok sin dejar sitio a la respuesta. Por eso
`procesar_turno()` recorta antes: `PresupuestoContexto.recortar()` quita turnos completos del principio
del historial (un user + sus respuestas) hasta que prompt + 400 tok de margen quepa en num_ctx. Nunca
toca system, tools, ejemplos ni memoria larga, ni el último mensaje. Solo con providers que exponen
`num_ctx` (Ollama).

- **Sin llamadas extra por turno**: Ollama no tiene `/api/tokenize`, y tokenizar con otra petición
  evicta la caché KV. El costo del prefijo fijo sale exacto del `prompt_eval_count` de la respuesta
  anterior (incluye lo cacheado: medido, 819 tok las dos veces con 640 → 74 ms); el historial se estima
  por caracteres con una razón chars/token recalibrada con cada respuesta (`eval_count`). Costo: ~0,45 ms.
  Error medido (40 turnos): ±30 tok en régimen, hasta -84 justo tras un recorte grande.
- **Histéresis de 600 tok**: quitar el turno más viejo invalida la caché KV de todo el historial. Sin
  histéresis se recortaba un par por turno y cada turno pasaba de ~0,8 a ~2 s; con ella, un recorte
  grande cada varios turnos.
- `venv/bin/python -m yoru.chat.tokens_contexto` imprime el desglose exacto del prefijo (system, ejemplos, cada
  tool); con rutas de archivo como argumentos, cuenta sus tokens. Usa el tokenizador real vía Ollama
  (evicta la caché KV: nunca dentro de un turno).

## Modo serio y tope de oraciones (2026-11-05)

**Modo serio detectado en código**, como la fecha: `config.toml` → `[modo_serio]` tiene `disparadores`
(muerte, ruptura, despido, soledad, estrés/ánimo; frases, no "solo" suelto) y `excepciones` ("personaje",
"jefe", "partida", "juego"...: "se murió mi personaje" no dispara). Si dispara, `procesar_turno()` pega
`instruccion_modo_serio(categoria, texto, glosario)` (91-95 tok; 106 con glosa, entre corchetes) al
final del último mensaje, solo en ese turno: no toca el prefijo cacheado ni queda en el historial (el
turno serio evaluó el prompt en ~140 ms, como cualquier otro). En el system queda una línea ("cuando algo
le duele de verdad, cambias de tono"). Con la regla larga siempre en el system, 0 de 5 frases serias
salían bien.

**Un ejemplo fijo por categoría** (`[modo_serio.categorias]`: muerte, ruptura, trabajo, soledad, estres;
gana la primera que coincide; `chat_sesion.EJEMPLOS_MODO_SERIO`), escrito genérico para que encaje aunque
el modelo lo copie literal, que lo hace en ~60 % de los turnos serios. `[modo_serio].glosario` añade
aclaraciones si el mensaje las contiene ("«la u» es la universidad": antes leyó "la uva"). Historia
(2026-11-05, 6 frases serias que no están en los ejemplos × 2, fondo clasificado a mano):

| Variante | Copias literales | Fallan en el fondo |
|---|---|---|
| Un ejemplo fijo para todo | 4/6 | 0/6 |
| 4 ejemplos rotando al azar | 10/12 | 6/12 (copiaba uno que no venía al caso) |
| Sin ejemplo | 0/12 | 8/12 (juzga, y cita situaciones de los ejemplos de tono) |
| **Uno por categoría** (actual) | ~14/24 | ~1-2/24 |

**"…pero al menos…" — corrección**: se atribuyó a la frase "no le buscas el lado bueno" (8 en 20 turnos
con ella, 1 sin ella), pero dos corridas idénticas posteriores dieron 8 y 1. Es variación entre corridas
(temperatura 0,7), no un efecto medido. La frase sigue fuera, sin evidencia de que importe. Lo mismo con
la jerga: 6 de 20 turnos en una corrida, 1 de 20 en las dos siguientes, sin cambiar nada.

**Tope de oraciones** (`[respuesta].max_oraciones`, 3): `_limitar_oraciones()` corta el stream al
completar la N-ésima oración (mismo criterio que `yoru/llm/sentence_splitter`) y emite
`Done(reason="limite_oraciones", usage=None)`. El cierre baja filtro por filtro hasta `stream_chat()`
(decorador `_cierra_entrada`: salir de un `async for` no cierra el generador de entrada) y Ollama
cancela la generación (`srv stop: cancel task` en su log). Lo cortado no llega al chat, a la voz ni al
historial. Esos turnos no calibran el presupuesto de contexto (no hay `prompt_eval_count`). Medido en la
conversación larga: 5 cortes en 20 turnos, media 2,8 oraciones y máximo 3 (antes: media 2,9, máximo 4, y
respuestas de dos párrafos).

**Tests**: `venv/bin/python tests/test_filtros_texto.py` — etiqueta de emoción (al inicio va a la cara;
a mitad de texto la quita `_quitar_marcas`), marcas, un solo párrafo, bloques de código, tope de
oraciones, `_para_voz()` y detección del modo serio (categorías, glosa, falsos positivos).

**Bloques de código ```** : en el chat y el historial no se toca nada de lo que va dentro (ni saltos de
línea, ni marcas como `arr[0]`/`print('x')`); `_quitar_marcas` retiene un bloque abierto hasta que se
cierra, `_un_parrafo` aplana solo lo de fuera (una lista fuera de un bloque sí se aplana) y conserva el
salto de antes y después de cada bloque, y `_limitar_oraciones` no cuenta los puntos de dentro. La voz
lo aplana todo. Bugs encontrados al escribir el test: `$` en Python también casa antes de un `\n` final
(se cortaba la valla de cierre "```\n"; ahora `\Z`), y los ``` del final se cuentan en múltiplos de 3. Los casos de stream se prueban con 300 particiones aleatorias: el texto
y lo registrado en el log tienen que salir idénticos en todas.

## Ejemplos de tono (few-shot) — `yoru/chat/ejemplos_tono.py`

> **Histórico**: las mediciones de abajo (jerga, "chimba", tú/vos...) son de la personalidad paisa,
> reemplazada el 2026-11-04 por Kuroki Yoru (ver "Personalidad" más arriba). El mecanismo
> (orden del prefijo, caché, sin ejemplos en eco) sigue igual.

`EJEMPLOS_TONO` (turnos user/assistant falsos, 8 pares) define el tono de Yoru en vez de describirlo
en el prompt. `chat_sesion.procesar_turno()` arma cada turno así:

```
system (fijo) → EJEMPLOS_TONO → memoria larga (si hay) → historial → [contexto dinámico + último mensaje]
```

**Ningún mensaje de usuario de los ejemplos cuenta algo de la vida de Esteban** (2026-11-05): como turnos,
el modelo los tomaba como cosas que le habían pasado ("tu perro murió y tu novia te dejó"). Los 3 pares
serios (perro, ruptura, soledad) se quitaron: los cubre el modo serio con su ejemplo por categoría. "Este
finde voy a una fiesta" y "mañana empiezo a estudiar" pasaron a preguntas ("¿qué opinas de las
fiestas?", "¿está mal dejar las cosas para mañana?").

Medido con el mismo banco, 2 corridas por variante (hola ×5, halago, gracias, teclado, JavaScript, 10
turnos de conversación y 5 preguntas tipo "¿qué sabes de mí?"):

| Variante | Prefijo + "hola" | "hola" distintos | Copias de un ejemplo | Citan hechos de los ejemplos | "procrastinas" |
|---|---|---|---|---|---|
| Turnos, ejemplos con hechos (antes) | 1408 tok | 10/10 | 1/48 | 3/10 | 7/10 |
| Ejemplos dentro del system + regla "solo sabes lo que te dijo" | 1477 | **1/10** | 19/48 (5 primeras palabras) | 0-1/10 | 0/10 |
| **Turnos sin hechos personales** (actual) | **1296** | 10/10 | 1/48 | 0/10 | 0/10 |

Probado y descartado por el camino: un mensaje separador tras los ejemplos (3/10 citan hechos), la regla
"solo sabes lo que te dijo" con los ejemplos como turnos (7-9/15: le hace listar los ejemplos como cosas
que le contaste), y los ejemplos dentro del system (no los cita, pero los usa como tabla: "hola" → la misma
respuesta 10 de 10 veces, y parte las respuestas en líneas el 25-35 %, de ahí `_un_parrafo`). "procrastinas"
venía de la frase del system "si él procrastina…", reformulada a "si lo ves aplazando algo…". Lo que sigue
saliendo en "¿qué sabes de mí?" son caracterizaciones sacadas del propio personaje ("eres un npc con skill
issue"), no hechos de los ejemplos.

- **system + ejemplos es idéntico byte a byte en cada turno** — es el prefijo que reusan las cachés.
  Ollama cachea por prefijo solo; para Claude, el último ejemplo lleva `Message.fin_prefijo_cache=True`
  y `ClaudeProvider` pone ahí un segundo `cache_control`.
- **La memoria larga no va en el system prompt** (`construir_bloque_memoria()`, como mensaje aparte
  tras los ejemplos): así un cambio de memoria no invalida system + ejemplos.
- **El contexto dinámico sigue pegado al ÚLTIMO mensaje, no antes del historial**: si fuera antes, cada
  turno que lo trae invalidaría la caché de todo el historial.
- **Sin ejemplos en modo eco** (`isinstance(sesion.provider, EchoProvider)`, cubre también
  `REM_LLM_PROVIDER=echo`).

**Medido (Ollama, Qwen3.5-4B, con corriente, GPU P0)**: system prompt 733 → 659 tok; ejemplos 519 tok;
prefijo fijo ~1178 tok. Primer turno en frío: 1er token a 946 ms → 1611 ms (+0,66 s, solo se paga una
vez por carga del modelo). Conversación nueva con el prefijo cacheado: 1195 tok evaluados en ~280 ms
(antes: 750 tok en ~270 ms) — la caché pega y el costo extra en caliente es ~nulo. Tool calling con
`tools=` (camino del panel): 15/15 llamadas correctas con ejemplos (13/15 sin ellos).

**Medido con carga emocional (2026-09-27, `bench_chat.py` sin tools, 3 rondas × 8 mensajes
independientes, con `reset` entre cada uno)**: 5 mensajes emotivos ("ya me funcionó todo!!", "se me
borró el proyecto entero", "quiubo rem", "este bug me tiene mamado", "gané la partida") + 3 neutros.
Groserías: "gonorrea" en 3 de 24 (2 son la copia literal de abajo). "mamado"/"mames" en 3, pero solo
como eco de la palabra del usuario. Jerga ("parce", "quiubo", "pues", "qué boleta", "pa") en 7 de 24:
6 de 15 en los emotivos y 1 de 9 en los neutros. **"quiubo rem" copió literal** la respuesta del
ejemplo en 2 de 3 (es el mismo input que el ejemplo); hay copias parciales ("¡Uy, qué alivio,
parce!", "qué boleta" usado fuera de lugar, una mención de la vram sacada del ejemplo). Salida
completa en `pruebas_voz/tono_paisa/bench_emocional_2026-09-27.txt`.

**Segunda pasada, con permiso explícito de jerga en QUIÉN SOS** (system 654 → 740 tok; además el
ejemplo "quiubo rem" pasó a "quiubo, qué más" y "qué boleta" a "qué mamera"). Mismos 24 mensajes:
"gonorrea" genuina 2/24 (antes 1, más 2 copias); sin ecos de "mamado" (antes 3); jerga en 12/24 (12 de
15 emotivos, 0 de 9 neutros; antes 6/15 y 1/9); 0 copias literales (antes 2), aunque "¡Uy, qué
chimba! Ya era hora" es casi el ejemplo del lipsync; mezclas tú/vos 2/24 (antes 1). Problemas nuevos:
"qué chimba" celebrando que se borró el proyecto (2 de 3), el saludo trae la PC/RAM sin que nadie la
mencione (3 de 3), y 12×7 mal en 2 de 3. Salida en `bench_emocional_2026-09-27_v2.txt`.

**Tercera pasada: jerga asociada a situaciones** (la línea de QUIÉN SOS ahora dice qué decir cuando
algo sale bien/mal, "nunca 'qué chimba' ante una mala noticia", nevera/no te preocupés; la línea
anterior se reemplazó entera, así que ya no dice "nunca tú ni usted" ni "en lo técnico hablás
normal"). Nuevo ejemplo de mala noticia ("se me dañó el disco…"), estado de la PC fuera del contexto,
y regla de `calcular`. Mismos 24 mensajes, sin tools (`bench_chat.py`): "chimba" ante malas noticias
0/3 (v2: 2/3); en buenas noticias 6/6 lo usa bien. Mención espontánea de PC 2/3 en "quiubo rem" (v2:
3/3), 0 en el resto. Argentinismos: 0 "heladera" (v2: 1), pero apareció "locro" y un mexicanismo,
"chingado", en una respuesta neutra. Mezclas tú/vos 0/24 (v2: 2). Jerga en 15/15 emotivos y 1/9
neutros. 12×7 bien 3/3 (sin la tool). Nuevo defecto: monotonía, 5 de 6 buenas noticias arrancan
"¡Uy, qué chimba, parce!" y 3 "ya era hora"; 2 respuestas de "se borró el proyecto" parafrasean el
ejemplo nuevo ("¿Tenías … en git? Mirá…"). "Hola"/"quiubo" a veces responde con "qué gonorrea",
como si fuera mala noticia. Salida en `bench_emocional_2026-09-27_v3.txt`.

**Cuarta pasada, por la ruta CON tools** (`procesar_turno(tools=tools_disponibles("ventana"))` con
precarga del prefijo, como la ventana; tools con efectos en stub). La línea de jerga ya no lista
palabras, solo el criterio (alegría ante buenas, fastidio ante malas, nunca al revés; variar cómo se
empieza), y volvieron "nunca tú ni usted" y "en lo técnico hablás normal" (system 794 → 829 tok).
Ejemplos: 19 pares (+2 buenas noticias con otras aperturas, +1 mala noticia no técnica, +2 de charla
sin tecnología —un plan y el frío de Yarumal, no comida, para no pisar "recomendame algo para
almorzar"—; se quitó "probé el modelo nuevo y va volando"). Prefijo completo 2406 → 2558 tok.
Resultados (24 respuestas): aperturas de buenas noticias 4 fórmulas distintas en 6 (v3: 5 de 6 eran
"¡Uy, qué chimba, parce!"), "ya era hora" 1/6 (v3: 3/6), pero "¡Hágale, por fin!" salió copiado del
ejemplo nuevo. El ejemplo de mala noticia se parafrasea 3/3 ("¡Qué gonorrea! ¿Tenías … en git?"); "chimba"
ante malas 0/3. PC en el saludo 2/3 ("la RAM te dio un infarto", "¿te pegó el sistema?"). El único
"gonorrea" del saludo (1/3) es **vocativo** ("¡Quiubo, gonorrea!"), casi copia del ejemplo, no queja.
**Regresión: mezclas tú/vos 6/24** ("pásalo", "mira", "tienes", "puedes", "si te equivocas"), frente a
0/24 en v3 sin tools; las dos rutas no son del todo comparables (el bloque de tools cambia el
prompt). 12×7: `calcular` 1/3, las otras 2 contestó "84." de cabeza (bien); el ejemplo "cuánto es 15%
de 80000" → "Doce mil." enseña justo lo contrario de la regla de `calcular`. Contagio del ejemplo del
clima: "Pues claro/Pues sí" abre las 3 respuestas al bug, y un almuerzo terminó hablando de Yarumal.
Ninguna tool se disparó por error. Salida en `bench_emocional_2026-09-27_v4_tools.txt`.

**Quinta pasada, solo tú/vos (2026-09-29, misma ruta con tools)**. Descripciones de las tools
reescritas en infinitivo/impersonal (antes decían "Úsala", "nunca calcules": formas de tú dentro del
bloque de tools); fuera el par "15% de 80000" → "Doce mil." (contradecía `calcular`); el ejemplo del
frío arranca "Es que estamos en Yarumal" en vez de "Pues claro". Tú en 3/24 (v4: 6/24), ninguna
mezclada con vos en la misma frase: "¿Quieres algo más?", "Oye, no te preocupes", "No te asustes…
mira los backups". Lo que queda en el prompt con forma de tú: la palabra "tú" en "nunca tú ni
usted" y "no los has encontrado" en un ejemplo (válido también con vos); el bloque de tools que
arma el template de Qwen está en inglés. `calcular` 3/3 en 12×7. Salida en
`bench_emocional_2026-09-29_v5_tuvos.txt`.

El viejo par `abrime el firefox` → "De una, ya te lo abro." se quitó: **sin** tools (p. ej.
`bench_chat.py`, que llama a `procesar_turno()` sin `tools=`) el modelo contestaba "De una, ya te la
abrí." sin abrir nada. Lo reemplaza un par donde Rem se niega a algo que no puede hacer
(`instalame el discord`).
