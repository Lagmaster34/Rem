# Historia: Voz de salida: Piper, lipsync, Megumin y la reproducción en la página

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## Voces Qwen3-TTS (clonación, español y japonés) — 2026-12-12
Pedido de Esteban: voces nuevas con Qwen3-TTS directo (clonación, sin entrenar Piper), **añadidas**
al selector sin tocar Yoru (Piper), Megumin ni la voz por defecto. Referencias elegidas por él
escuchando (los audios están fuera del repo, en `/mnt/datos/yoru/voz/qwen/`): s42 con una en
español (`ref_es/s42/normal_semilla1.wav`) y otra en japonés; s7 solo en japonés. Clonando desde
el japonés, el español desvía el timbre: por eso una referencia por idioma. A mitad del trabajo
pidió poder elegir entre la voz japonesa y la española: son dos voces más con una sola referencia
(«s42, voz japonesa» / «s42, voz española»), y sin código nuevo (un idioma sin referencia propia
usa la otra).

**Diseño**
- `herramientas/qwen_voz_servidor.py` corre con el Python del entorno de Qwen
  (`/mnt/datos/apps/qwen-tts/venv`, 3.12, qwen-tts 0.1.1, torch con CUDA): qwen-tts no entra en el
  venv de la app. Modelo `Qwen3-TTS-12Hz-0.6B-Base` en bf16 (el 1.7B no cabe). Carga el modelo
  desde la carpeta del snapshot (por nombre, `transformers` llama a la web aunque esté descargado:
  con `HF_HUB_OFFLINE=1` era un error). Calcula el `voice_clone_prompt` de cada referencia una vez
  y relee `config.toml` si cambia. Solo Host localhost y sin `Origin`. Semilla fija (1). Tope de
  `max_new_tokens` según el largo del texto (por defecto deja 2048 ≈ 3 min).
- `yoru/voz/qwen_cliente.py` lo arranca (`--padre <pid de la app>`: se cierra solo si la app
  muere; atexit lo cierra al salir), le pide `/sintetizar` y parte por idioma (hiragana, katakana o
  kanji = japonés; signos y espacios van con el trozo anterior). Mientras arranca (~7 s) o si cae,
  la frase sale con Piper (`habla.sintetizar`); tras una caída se relanza enseguida, tras un
  arranque fallido espera 60 s.
- `habla.sintetizar_qwen`: cada trozo con su idioma; el texto japonés va tal cual a Qwen
  (`chat_sesion._para_voz(japones=True)` salta las dos sustituciones que lo pasan a letras para
  Piper; las demás, p. ej. «npc» → «enpisí», se aplican igual). Lipsync: los trozos en español se
  sintetizan también con Piper (0,1-0,3 s) y su timeline se estira a la duración del audio de Qwen
  (recortado el silencio de los bordes); los japoneses, por volumen (Piper con fonemas de español
  no lee kana). 0,15 s de pausa entre trozos.
- `frases_voz`: cada voz Qwen tiene su caché, con identidad = Piper + modelo + semilla + refs
  (ruta, tamaño, fecha, texto). Una frase fija sin generar suena con la de Yoru al instante. La
  precarga espera 20 s de calma (sin mensaje, tecla de voz ni frase dicha) y va como «fondo»: si
  llega una frase de la conversación, el servidor corta la de fondo en el siguiente paso del modelo
  (un `forward_pre_hook` en el talker; reemplazar `forward` rompía la validación de kwargs de
  `generate`) y la precarga la repite luego. Antes de eso, una frase fija a medias hizo esperar
  10 s a la primera respuesta.

**Voces que hablan japonés (mismo día, pedido de Esteban)**: «las voces japonesas no hablan
japonés». Las voces con `idioma = "ja"` (s42 japonesa y s7, renombrada «s7, voz japonesa») dicen
en japonés lo que en el chat sale en español. `habla.decir` traduce cada oración con Groq
(`yoru/voz/traduccion.py`: system fijo, la oración como mensaje; caché en memoria; 4 s de tope) y
manda el audio japonés con la nube en español (`mostrar`). Solo dentro de un turno que empezó el
usuario. Si falla, la oración va en español con esa voz. La traducción entera va como un solo
trozo japonés (las siglas como «FPS» no la parten). Frases fijas: `frases_escritorio_ja.json`,
traducidas a mano (sin LLM fuera de un turno); la caché de esas voces incluye el idioma y la
traducción. Medido: 0,30-0,60 s por oración (1,4 s la primera, con la conexión en frío). Primer
prompt demasiado literal («Son NPC con pelo» → «los NPC tienen pelo»); con «traduce el sentido,
no palabra por palabra» queda bien. Sin contexto de la pregunta, una respuesta suelta («Igual.»)
puede traducirse corta de sentido.

**Interruptor «Hablar en japonés» y más rapidez (mismo día)**: Esteban quería un interruptor para
que las voces japonesas hablen japonés o español, y que empiecen antes. Preferencia `voz.japones`
(por defecto sí; `habla.habla_japones()`), en la lista del botón de voces y en el panel ▸ Voz.
Apagado: hablan español con su timbre japonés. La caché de frases fijas guarda las dos versiones
(cambiar el interruptor no borra la otra); al cambiarlo se precargan las del otro idioma.
Rapidez, sin tocar la calidad (qwen-tts 0.1.1 no genera por trozos: entrega cada audio entero):
(1) la PRIMERA oración de cada respuesta, si es larga, se parte en su primera coma
(`habla.partir_primera`: ≥14 caracteres la primera parte y ≥12 el resto; en japonés 6/5, en 、。)
y suena la primera parte mientras se genera el resto; la segunda pieza va sin texto y la página
alarga la nube de la primera. Medido con la app de Esteban abierta: español 4,7-6,0 s → 2,1 s;
japonés 4,8 → 3,4 s. Solo la primera: partir todas suma ~0,5 s fijos por petición y, con Qwen más
lento que el audio, alarga los huecos. (2) Con una voz japonesa, cada oración empieza a traducirse
en cuanto sale del LLM (`habla.anticipar` desde `chat_sesion`), mientras suena la anterior.
En la app, Qwen va a 1,4-1,9× lo que dura el audio (solo, ~1×): la CPU (cada paso del modelo lanza
muchos kernels pequeños) compite con WebKit. (Resuelto con grafos CUDA: ver abajo.)

**Grafos CUDA en el servidor (mismo día, «que las voces sean rápidas»)**:
`herramientas/qwen_rapido.py`, lo llama el servidor tras cargar el modelo (`[tts.qwen] acelerar`,
`compilar`, ambos `true`). Diagnóstico: por cada 1/12 s de voz, un paso del talker (28 capas) y 15
del code predictor (5 capas), cada uno con su `generate()` de transformers: ~4000 kernels chicos por
paso, y el tiempo se iba en Python y en lanzarlos (por eso en la app, con la CPU ocupada, iba más
lento que solo). Perfil con el code predictor ya en grafo: 15 ms de matrices (el piso de ancho de
banda de la 3050 es ~12 ms) + 7 ms de operaciones chicas (3900 kernels) por paso.
- Code predictor: sus 15 pasos desenrollados en **un** grafo, con caché K/V fija de 16 posiciones y
  el muestreo dentro (temperatura 0,9 + top-k 50 como la librería; muestra con el truco de la
  exponencial, misma distribución que `multinomial` y sin sincronizar). Con muestreo voraz da los
  mismos códigos que la librería (15 de 15).
- Talker: solo `talker.model.forward` de a una posición, en un grafo con caché K/V fija (`LMAX` =
  1536 posiciones) y máscara; el prefill, la penalización por repetición, el muestreo y la parada
  siguen en `generate()` de la librería, y también el gancho que corta las síntesis de fondo. Al
  primer paso de cada generación copia el prefill desde la `DynamicCache`. Salida igual a la de la
  librería a precisión de bf16 (coseno 0,99995). Si la frase no cabe en `LMAX`, esa generación va
  por la librería.
- `torch.compile` solo funde las operaciones chicas (RMSNorm, norma+RoPE de q/k, suma+norma,
  SiLU×): ~15 % más. Sus kernels quedan en `/mnt/datos/apps/qwen-tts/inductor-cache` (junto a
  `hf_home`; en `/tmp` se perderían al apagar): arranque en frío +6 s, luego +2 s. Si compilar
  falla, prueba sin compilar; si eso falla, el modelo queda como venía.
- Trampa: la comparación voraz (sin muestreo) de toda la frase NO sirve para validar: con ruido de
  bf16 se desvía en el 2.º paso y nunca para (31 s de audio para una frase de 5 s), incluso dejando
  la caché de la librería al día. Con muestreo (lo que usa la app) es estable.
- Calidad: 12 generaciones por variante (3 frases × 4 semillas) transcritas con Whisper `small`:
  96,2 % del texto exacto con grafos y 97,1 % con la librería; la única que falla es la misma frase
  con la misma semilla en las dos («Hmph.» se pierde). Duraciones parecidas, ninguna desbocada.
- Medido (2026-12-12, con corriente, GPU P0), solo el modelo: librería 0,99× lo que dura el audio;
  predictor en grafo 0,55×; + talker en grafo 0,45×; + `torch.compile` **0,40×** (japonés 0,36×).
  En la app (anidado, Live2D dibujando): **0,45-0,55×** (antes 1,4-1,9×); primer audio con voz
  japonesa 3,62 → **1,86 s** (traducción incluida), con voz española **1,21 s**. Ya no quedan
  pausas entre oraciones: cada una se genera más rápido de lo que suena la anterior.
- VRAM del servidor: 3,26 GB (antes ~3,1): +130 MB de cachés fijas y grafos.

**Botón «Elegir la voz»** en la barra de la ventana (`ui_ventana.js`): lista con la elegida
marcada y una línea por voz (`voces_disponibles()` manda `tipo` e `idioma`). Oculto con una sola
voz.

**GPU**: el servidor ocupa ~2,9 GB y ~3,4 GB generando (no los ~2 GB estimados). Medido con
corriente: con Qwen cargado, Ollama sin `num_gpu` quedó 97 % en CPU (8 tok/s, contra ~50) y con el
`num_gpu 99` de la app **no cargó** (`cudaMalloc failed: out of memory`). Qwen en CPU: 13,4 s para
1,2 s de audio y 33,9 s para 5,7 s (inservible). Solución: `OllamaProvider` llama a
`qwen_cliente.ceder_gpu(keep_alive)` antes de cargar (precarga o turno) y el servidor se cierra;
no se relanza hasta pasado el keep_alive + 30 s o hasta `gpu_devuelta()` (al descargar Ollama).
Probado: Ollama quedó 100 % GPU (3,6 GB) y, al descargarlo, Qwen volvió en la frase siguiente.
`dispositivo = "auto"` no cae a la CPU: sin 3 GB libres sale con código 3 y se reintenta en 30 s.
Repetido con los grafos CUDA (mismo día, app cerrada, `tests/entorno_aislado.sh`): Qwen 3272 MiB
(total 3348) → Ollama precarga en 2,0 s con `num_gpu 99`, 3568 MiB (total 3644, Qwen ya cerrado) →
una frase de la voz japonesa sale con Piper → Ollama descarga: **72 MiB** → Qwen vuelve en 8,0 s →
al cerrarlo, 72 MiB. Mientras Ollama tiene la GPU, la voz japonesa no traduce
(`habla.traducir_ahora`, `qwen_cliente.gpu_cedida()`): Piper recibe el español y la traducción
sería una llamada a Groq tirada.

**Mediciones (2026-12-12, con corriente, GPU P0, antes de los grafos CUDA)**: servidor listo en ~7 s (modelo 1,5 s +
referencias + calentamiento). Solo el servidor: ~1× lo que dura la frase (5,0 s de audio en
4,9 s). En la app (Live2D dibujando, WebKit): 1,1-1,4× (2,86 s de audio en 4,06 s) y ~0,8-1,5 s
fijos por petición (0,4 s de audio en 1,0 s). Primer audio con Groq, 3 turnos: s42 1,99 / 3,79 /
1,52 s; Piper 0,66 / 0,57 / 0,49 s. Entre oraciones largas queda una pausa de 1-3 s (la oración
siguiente aún se genera). Probado en el anidado: cambio s42 → s7 en caliente, frase mezclada
(«Mira, ご主人様, ya está listo.» → es+ja+es), boca moviéndose con el audio de Qwen (capturas) y
`kill -9` del servidor con la app abierta (esa frase con Piper, la siguiente ya con Qwen).

## Segunda voz: Megumin (RVC en ONNX, sin torch) — 2026-11-29, rama `feat/voz-megumin`
Pedido de Esteban: tener dos voces sin reinstalar RVC (torch, fairseq). El zip de Hugging Face
(`Kuma6/Megumin`) era un **RVC v2** (`.pth` 48 kHz con tono + `.index`); Claude chat lo exportó a
ONNX junto con el `hubert_base.pt` oficial (archivos y entradas en `models/README.md`, "rvc/").
- **Cómo suena Megumin**: Piper (la voz de Yoru) dice la frase → `yoru/voz/rvc.py` la remuestrea a
  16 kHz, saca los rasgos con el HuBERT ONNX, el tono con **YIN propio en numpy** (`tono_yin`, sin
  pyworld/librosa/RMVPE: la voz de Piper es limpia), y el generador ONNX devuelve 48 kHz con la
  **misma duración**: el timeline del lipsync de Piper vale tal cual. Todo con el onnxruntime y
  numpy que ya estaban (CPU; el onnxruntime del venv no trae CUDA). Sin el `.index`: con un índice
  japonés empeora el español. Tono: **+0 semitonos** (elegido de oído entre 0/+4/+8; Yoru ya está
  en ~340 Hz).
- **Elegir la voz**: preferencia `voz.modelo` (base `config.toml [tts].voz`, "yoru"); las voces en
  `[tts.voces.<id>]` (`nombre`, `rvc`, `semitonos`) y el HuBERT en `[tts].hubert`. Una voz sin sus
  archivos no se ofrece ni valida (`config.leer_voces()` → `disponible`). Panel → Voz (desplegable),
  clic derecho → «Voz: X ▸» en escritorio y ventana (solo con más de una voz). El servidor manda
  `voces` en `prefs_estado`; al cambiar (`_al_cambiar_voz`) precarga el convertidor y las frases
  fijas de esa voz en un hilo. `habla.sintetizar(texto, voz=None)` usa la elegida;
  `precargar_tts()` calienta Piper y, si toca, el convertidor.
- **Frases fijas**: cada voz su caché (`cache_frases/` Yoru, con la identidad de siempre, así que la
  caché vieja sigue valiendo; `cache_frases/voces/<id>/` las demás, con el convertidor y los
  semitonos en la identidad). Cambiar de voz no borra las de la otra.
- **`config.leer_voces()`** se consulta en cada frase: sin caché, releer 36 frases ya guardadas
  tardaba 5,5 s. Desde 2026-12-05 la caché por fecha del archivo es la de `leer_config_toml()`.
- **Medido** (CPU, con la app real abierta en paralelo): conversión ≈ 0,9 s fijos + ~0,45× la
  duración (1,4 s de audio en 1,5 s; 5,6 s en 3,4 s). La primera frase de cada respuesta suena
  ~1-2,5 s más tarde; las siguientes se convierten mientras suena la anterior. Carga de los dos
  ONNX ~1,1 s; RAM ~1,3 GB más; 0 en la NVIDIA. Las 36 frases fijas de Megumin: 83 s la primera
  vez (en segundo plano). Verificado contra PyTorch (HuBERT dif. máx. 6e-4; la salida tan parecida
  a la de PyTorch como la del exportador; el NSF mete ruido aleatorio). `tests/test_voces.py`.
- **Pendiente**: prueba con la app entera en el anidado (la real estaba abierta) y medir el primer
  audio de punta a punta con Megumin.

## Voz de Yoru (Piper): sin edge-tts ni RVC, 100% local

La voz de salida es **Piper** (`piper-tts==1.8.0`). El modelo no viene con el repo: pon tu propio
modelo Piper (`.onnx` + `.onnx.json`) en la ruta de `[tts].modelo` de `config.toml`. Los modelos de
voz no se versionan nunca (`.gitignore` + `hooks/`). edge-tts (red, Microsoft) y RVC (`infer-rvc-python` + fairseq + torch, GPU) se eliminaron
por completo. El avatar sigue siendo el de Rem. Ruta del modelo: `config.toml` → `[tts].modelo`
(`config.leer_modelo_tts()`). **Parámetros de síntesis = los del `.onnx.json` tal cual**
(`noise_scale` 0,667, `length_scale` 1,0, `noise_w` 0,8, sin volumen): no tocarlos.

- **`yoru/voz/habla.py`**: `PiperVoice` se carga UNA vez por proceso (`_voz`) y se reusa; síntesis en CPU
  (`onnxruntime`, `CPUExecutionProvider`). `sintetizar(texto)` → `(audio int16, sample_rate,
  timeline, con_alineacion)`; el sample rate sale del `.onnx.json` (vía `AudioChunk.sample_rate`,
  22050 Hz con este modelo), nunca fijo. `decir()` la corre en `asyncio.to_thread` y escribe un WAV
  PCM16 que va por `enviar_audio()` igual que antes. `precargar_tts()` (rem_chat.py siempre,
  bench_chat.py standalone) carga + calienta con "Hola." en un hilo de fondo (~1,1 s + ~0,1 s).
- **`_voz_lock` se quedó, a propósito** (no es el lock de RVC): serializa la carga (precarga vs.
  primer turno) y cada síntesis, porque el fonemizador de Piper (espeak-ng vía
  `piper/espeakbridge.so`) es estado C global del proceso y puede haber dos workers (REPL y panel)
  sintetizando a la vez. Cada síntesis dura ~0,03-0,6 s: serializar no se nota.
- **Ya no hay sección `voz` en `yoru/preferencias.py`** (era `voz`/`rate` de edge-tts) ni
  `config.leer_config_voz()`/`leer_dispositivo_rvc()`. La pestaña Voz del panel quedó con
  `seccion: null` (sin opciones, como Personalidad). Un `preferencias.json` viejo con `voz` se
  ignora con un aviso (sección desconocida), sin romper nada.

### Lipsync desde las duraciones del propio modelo (no estimadas)

**Investigado antes de diseñar: piper-tts 1.8 SÍ expone alineaciones fonema→audio.**
`PiperVoice.synthesize(texto, include_alignments=True)` devuelve por `AudioChunk` (uno por oración
que detecta espeak) `phoneme_alignments: [PhonemeAlignment(phoneme, phoneme_ids, num_samples)]`. Sale
de la salida de duraciones de VITS (el tensor `w_ceil`, nodo `Ceil`). **Este modelo no la trae de
fábrica** (solo la salida `output`); `PiperVoice.load(..., include_alignments=True)` la agrega
parcheando el grafo **en memoria** con el paquete `onnx` (extra `piper-tts[alignment]`) — el `.onnx`
en disco no se toca (el SHA-256 sigue igual al de `manifest.json`). Costo: la carga pasa de ~0,5 a
~0,75 s. Verificado: la suma de `num_samples` de un chunk **coincide exacta** con la longitud de su
audio, y en 30 oraciones reales de la prueba sin red hubo 0 chunks sin alineación.

`lipsync.construir_timeline(chunks)` (puro, no carga Piper) convierte esas alineaciones al timeline
de siempre (`{t, viseme, apertura, viseme_vrm, peso_vrm}`, el frontend no cambió):
- IPA de espeak-ng → fonema interno (`_IPA_A_FONEMA`): `ð` (d suave) y `θ` → `th` (nuevo, viseme
  `vrc.v_th`, que los dos perfiles de modelo ya declaraban pero el mapeo grafémico nunca emitía);
  `β`→b, `ɣ`→g, `ɾ`→r, `ʝ`/`ʎ`→y, `ʃ`→ch, semivocales `j`/`w`→i/u. Las africadas llegan partidas
  (`tʃ` = `t`,`ʃ`).
- Las marcas de acento/longitud (`ˈ ˌ ː`) tienen duración propia en el modelo pero no son una boca:
  su tiempo se le da al fonema siguiente (el evento arranca donde arranca el acento).
- `^`/`$` (BOS/EOS) y la puntuación → silencio. Un espacio solo es silencio si dura más de
  `ESPACIO_PAUSA_S` (0,12 s); si no, es habla continua y se mantiene el fonema anterior. Silencios
  seguidos se colapsan.
- Respaldo si un chunk vuelve sin alineación (Piper la descarta si no cuadra, o falta `onnx`): los
  fonemas IPA de ese chunk repartidos parejo en su duración real; `decir()` lo loguea
  (`lipsync SIN alineación`). El viejo conversor grafema→fonema (`texto_a_fonemas()`) se eliminó: el
  IPA del propio Piper es mejor dato.
- Verificado contra la energía real del WAV (RMS por ventana de 20 ms, 3 frases): tramos de vocal
  0,14-0,23, consonante ~0,14, **silencio 0,003-0,067** — el timeline cae donde está el sonido. Y
  con capturas de la cara durante una frase: la boca abre/cierra/redondea cuadro a cuadro.
- `venv/bin/python lipsync.py ["frase"]` sintetiza e imprime fonemas, alineación y timeline.
- Ojo: `espeak.voice = "es"` del modelo es español peninsular (sale `θ` para c/z). Es lo que trae el
  modelo; no se tocó.

### Sin internet: módulos JS vendorizados y llamadas de red

- **`web/rem_avatar.html` ya no importa de esm.sh**: `vendor/esm/` es un espejo exacto de los bundles
  que esm.sh servía (regenerable con `vendor/espejo_esm.py`, ver `vendor/README.md`), servido por el
  HTTP de `yoru/servidor/rem_avatar_server.py` (sirve todo `BASE_DIR`; `.mjs`/`.js` salen como `text/javascript`).
- **Hallazgo al vendorizar: la página carga DOS copias de three.** `three@0.169.0` (página +
  `GLTFLoader`) y `three@0.164.1`, que es lo que esm.sh le resolvía al peer `^0.164.1` de
  `@pixiv/three-vrm@2.1.3` y `@pixiv/three-vrm-animation@2.1.3` (`@pixiv/three-vrm@2` sin fijar
  resolvía a 2.1.3). three lo avisa en consola (`Multiple instances of Three.js being imported`).
  Así funcionaba antes y se dejó igual; unificarlas es un cambio aparte, que habría que probar.
- **Llamadas de red en tiempo de ejecución, revisadas** (Python + HTML):
  - Ollama (`127.0.0.1:11434`) — local.
  - Claude (`yoru/llm/claude.py`) — solo si se elige como provider; con `ollama` + `stt local` no se
    toca. (Groq también estaba en esta lista; se eliminó después.)
  - **faster-whisper**: `WhisperModel("small")` pasaba por `huggingface_hub.snapshot_download`, que
    **consulta el Hub en cada arranque** aunque el modelo esté en caché (y sin red espera a que
    falle). Arreglado en `yoru/stt/local.py`: primero `local_files_only=True`; solo si el modelo no está
    se descarga (una vez, con aviso en el log). En esta máquina no estaba descargado: se bajó una vez
    (~150 s) y desde ahí carga en ~0,6-1 s sin red.
  - `abrir_web`/`buscar_en_internet` (tools) y `bench_chat.py --open` abren el navegador — acción del usuario.
  - `bench_chat.py` sondea `http://localhost:18765` — local.
  - Nada más: los bundles vendorizados solo contienen URLs como texto (licencias, el namespace XHTML).

### Prueba sin red y mediciones (2026-11-04, con corriente, GPU P0)

**Sin red de verdad**: no se apagó el wifi (la sesión de Claude Code que hizo la prueba lo
necesita); en su lugar `rem_chat.py --modo ventana` corrió dentro de `unshare -rn` (namespace de red
con SOLO loopback: `esm.sh` no resuelve, `curl` falla), con Ollama alcanzable por un puente `socat`
sobre un socket unix (Wayland/PipeWire también son sockets unix). Resultado: ventana abierta, VRM y
clips cargados desde `vendor/`, WS conectado, Whisper cargado de caché, modo eco y modo ia (Ollama)
hablando con la voz de Yoru y la boca moviéndose.

- **Síntesis por oración** (30 oraciones): 0,028-0,623 s, media 0,149 s; **factor 0,033-0,135×
  tiempo real** (media 0,059×). Ejemplos: 0,68 s de audio en 0,028 s; 6,99 s en 0,62 s.
- **Primer audio — eco**: 0,06-0,18 s desde el mensaje. **ia**: 0,72-3,06 s, dominado por cuánto
  tarda el LLM en completar la primera oración (3,06 s = una primera oración de 130 caracteres), no
  por Piper.
- **Ollama** (`num_gpu = 24` sin tocar, prompt ~2600-3000 tok): **15,2-18,1 tok/s** (8 turnos;
  media ~16,2). Más bajo que los 20,7 de la tabla de calibración, que se midió con 100 tokens y
  `num_ctx` sin llenar.
- **VRAM** (`nvidia-smi`, muestreo cada 0,5 s durante los turnos): **2322 MiB usados de 4096**, de
  los que 2312 MiB son `llama-server` de Ollama. Piper, Whisper y WebKit: 0 en la NVIDIA. Quedan
  ~1770 MiB libres: hay margen para subir `num_gpu` (32 eran ~2994 MiB), pero **no se tocó**
  todavía.
- venv: 6,5 GB → 812 MB tras desinstalar lo de RVC.

### Qué se eliminó

- Código: `cargar_rvc`/`_obtener_rvc`/`_convertir_rvc`/`precargar_rvc`/`_rvc_lock`, la conversión
  mp3→wav 16 kHz, `lipsync.sintetizar_con_timings()` (edge-tts) y `texto_a_fonemas()`, `test_voz.py`
  (A/B edge-tts vs RVC), `apply_shim.py` y `fairseq_shim/`, `bench_chat.py --no-rvc`, `[rvc]` y
  `[voz]` de `config.toml`, la sección `voz` de preferencias.
- Dependencias (89, en `requirements.txt` y desinstaladas del venv): edge-tts, infer-rvc-python,
  fairseq, torch/torchaudio/torchcrepe/triton + los 12 `nvidia-*-cu12`, faiss-cpu, librosa, gradio,
  scipy, etc. — todo lo que solo colgaba de esas. **torch no lo usaba nada más**: faster-whisper va
  sobre ctranslate2 + onnxruntime. Entraron `piper-tts`, `onnx` (+ `ml-dtypes`, `pathvalidate`).
  Quedan en el venv, fuera de `requirements.txt`, restos del viejo `Rem.py` (`pyautogui`,
  `opencv-python`, `speechrecognition`, `pyaudio`...) que nada importa — `pip check` se queja de
  `pyscreeze` (sin `pillow`); no se tocaron.
- **Archivos que quedan en disco sin uso** (no se borraron, ~420 MB): `models/Rem_600e_6600s/`
  66 MB, `hubert_base.pt` 181 MB, `rmvpe.pt` 173 MB.

**Historia (RVC/edge-tts)**: lo que había —A/B de voces de edge-tts (`es-VE-PaolaNeural` `-8%`),
la `rr` imperfecta del modelo RVC japonés, la calibración de `num_gpu` para hacerle sitio a RVC, el
fix de `generate_from_cache()`, el lock de RVC y su precarga— está en git hasta el commit del 2026-10-22 «feat: pestaña Animaciones del panel de control»
(CLAUDE.md, `yoru/voz/habla.py`, `test_voz.py`). El `SentenceSplitter` sigue igual: cada oración se encola
apenas está completa y un worker por consumidor la sintetiza mientras la anterior suena.

## Reproducción de audio: `<audio>` de HTML, no Web Audio API
Se intentó primero con `AudioContext` (Web Audio API), con `resume()` en gestos de usuario
(`click`/`keydown`/`touchstart`) para desbloquear el autoplay. **No servía**: el audio de Rem
empieza a sonar sin que el usuario haya interactuado con la página (primera respuesta apenas se abre
la ventana), así que el `AudioContext` quedaba `'suspended'`.
`WebKitSettings.set_media_playback_requires_user_gesture(False)` **no resolvía esto**: esa política
de WebKit2 solo aplica a elementos de medios (`<audio>`/`<video>`), no a la Web Audio API.

La solución fue eliminar el problema de raíz: `web/rem_avatar.html` reproduce con un `HTMLAudioElement`
(`new Audio()`) en vez de `AudioContext`/`AudioBufferSourceNode`. Se creó **una sola vez** y se
reutiliza para toda la cola (no una instancia por frase): a cada turno de la cola se le asigna
`.src` y se llama `.play()` de nuevo. **Corrección sobre la afirmación original de este bloque**:
en su momento se creyó que `HTMLMediaElement.play()` no tenía ninguna restricción de gesto de
usuario en este WebView y que por eso no hacía falta ningún workaround — resultó ser incompleto,
ver "Regresión repetida de la política de autoplay" más abajo: sí hay una restricción, solo que la
controla un mecanismo distinto de `media-playback-requires-user-gesture`.

- El lipsync ya no necesita `audioContext.currentTime - startTime`: `audio.currentTime` ya es la
  posición dentro del archivo actual, leída directo en cada frame — sobra de precisión a 60fps.
- `estado = 'talking'` se activa en el evento `playing` y se desactiva en `ended` (que también
  encadena la siguiente reproducción de la cola, igual que antes con `source.onended`).
- Si `play()` devuelve una promesa rechazada, se loguea el motivo (`console.error`) para poder
  diagnosticar si alguna otra política de autoplay llegara a bloquear en el futuro.
- Se eliminó el mensaje `{"tipo": "audio_bloqueado"}` que el frontend mandaba de vuelta por
  WebSocket y el fallback a `sounddevice` en `yoru/servidor/rem_avatar_server.py` que dependía de él — ya no hace
  falta, `_ws_handler` volvió a descartar todo lo que llega del cliente (solo le importa el cierre
  de conexión, para el log breve en vez de traceback). **Ya no es así**: `_ws_handler` sí procesa
  mensajes del cliente desde que existe el panel de chat (`chat_message`/`cambiar_modo`/`reset`) —
  ver "WebSocket bidireccional y chat_sesion.py" más abajo. Este bullet queda como registro de por
  qué el WS empezó siendo de una sola vía, no como descripción del estado actual.

## Regresión repetida de la política de autoplay (WebKitGTK 2.52)
El bug: `HTMLMediaElement.play()` se rechaza con `NotAllowedError` y no hay audio. Pasó dos veces
por reordenar/agregar líneas al bloque de configuración del WebView cuando el patrón era
`webview = WebKit2.WebView(); settings = webview.get_settings()` y recién ahí los `set_*` — cualquier
código nuevo por delante lo rompía. **Parte del fix**: armar `WebKit2.Settings()` en un objeto
APARTE, completo, ANTES de crear el WebView.

**Pero eso solo no alcanzaba.** `WebKitSettings:media-playback-requires-user-gesture` no es lo único
que controla esto en 2.52: hay un mecanismo separado y más nuevo, `WebKitWebsitePolicies` con la
propiedad `autoplay` (`WebKitAutoplayPolicy`: `ALLOW` / `ALLOW_WITHOUT_SOUND` / `DENY`) — confirmado
con `list_properties()` que el nombre real es `"autoplay"`, no `"autoplay-policy"`. Es el que de
verdad decide si `play()` se rechaza.

`WebsitePolicies` es una propiedad de **construcción** del `WebView` (`website-policies`, junto a
`settings`), no algo que se pueda mutar después — por eso `rem_chat.py` construye los tres objetos
(`Settings`, `WebsitePolicies`, `WebView`) en ese orden estricto, con
`WebView(settings=settings, website_policies=policies)`:

```python
policies = WebKit2.WebsitePolicies(autoplay=WebKit2.AutoplayPolicy.ALLOW)
webview = WebKit2.WebView(settings=settings, website_policies=policies)
```

Verificado en vivo: sin `WebsitePolicies`, `[Lipsync] play() rechazado ... NotAllowedError`; con
`WebsitePolicies(autoplay=ALLOW)`, `[Lipsync] play() resuelto`. Se mantiene también
`media-playback-requires-user-gesture(False)` en `Settings` (por si algún otro camino lo consulta),
pero **no alcanza solo** — los dos mecanismos son independientes y hace falta el segundo.

## Voz en la ventana de chat
El panel de chat (ver arriba) arrancó siendo solo texto — `_procesar_mensaje_chat()` llamaba a
`chat_sesion.procesar_turno()` sin `cola_habla`, así que escribir en la ventana nunca producía voz,
aunque la ventana existe justamente para hablar con Rem. `_chat()` (REPL de `bench_chat.py`) y
`_procesar_mensaje_chat()` (panel) eran casi idénticas salvo el destino del texto/audio — se
unificó la parte común (armar el turno, consumir el stream, hablar por oración) en
`chat_sesion.procesar_turno()`, y el pipeline de voz en sí (antes atado al REPL) se extrajo a
`yoru/voz/habla.py`.

**`yoru/voz/habla.py`**: `precargar_tts()`/`sintetizar()`/`decir()`/`worker_habla()`/`TurnoHabla`, salido
de `bench_chat.py` (antes con el prefijo `_`). `_voz`/`_voz_lock` son module-level (una sola
PiperVoice por proceso) — importante porque hay DOS consumidores posibles en el mismo proceso (la
cola del REPL y la del panel, ver más abajo) que no deben cargar el modelo por duplicado ni
fonemizar a la vez (ver "Voz de Yoru (Piper)").

**`chat_sesion.procesar_turno()` ahora cubre los dos casos** (con y sin voz) vía parámetros
opcionales: `on_delta` (cada fragmento de texto, como antes), `on_tool_call` (preservado por si
`stream_chat()` alguna vez se llama con `tools=`, hoy no aplica) y `cola_habla` (si no es `None`,
encola cada oración completa apenas `dividir_en_oraciones()` la detecta — igual que hacía `_chat()`
antes de la extracción). Devuelve `(texto_completo, done_chunk, turno_habla)` — `turno_habla` es la
instancia de `habla.TurnoHabla` si se pidió voz, o `None` si no. `_pasar_por()` (el tee que permite
consumir el stream dos veces — para deltas/tool_calls y para partir oraciones a la vez) también se
movió a este módulo.

**`bench_chat.py._chat()` quedó como envoltorio de consola**: arma los callbacks de impresión
(`on_delta` imprime, `on_tool_call` imprime `[tool_call] ...`) y llama a `procesar_turno()` —
ya no tiene lógica de turno propia. El REPL sigue con su propia cola/worker de voz
(`asyncio.Queue` + `habla.worker_habla()`, creados en `repl()`), sin cambios de comportamiento
para quien ya lo usaba.

**El panel tiene su PROPIA cola/worker de voz, separada de la del REPL** —
`rem_avatar_server._obtener_cola_habla()` crea (perezoso, en el primer turno con voz) un
`asyncio.Queue` + una tarea `habla.worker_habla()` propios del panel, corriendo en `_ws_loop` (la
llamada a `asyncio.create_task()` liga la tarea al loop que esté corriendo en ese momento — por
eso `_obtener_cola_habla()` solo puede llamarse desde dentro de una coroutine que ya corre en
`_ws_loop`, que es exactamente lo que es `_procesar_mensaje_chat()`). No comparten cola con el REPL
a propósito: cada turno se habla desde la cola de quien lo disparó, así que un mensaje escrito en
un lado nunca termina también encolado en el worker del otro — ver más abajo, "verificado en vivo",
por qué esto importa para no duplicar audio.

**Interruptor de voz del panel** (`_chat_voz_activa`/`set_voz_chat_activa()` en
`yoru/servidor/rem_avatar_server.py`, mensaje WS `{tipo: "voz", activa: bool}`): equivalente a `voz on|off` del
REPL, pero **independiente** — no hay sincronización entre los dos, cada uno controla si SUS
PROPIOS turnos hablan. Arranca en `True` (a diferencia de `voz_activa` del REPL, que arranca en
`False`): la ventana existe para hablar con Rem, así que el botón (🔊/🔇 en el header del panel) es
para silenciarla, no para tener que activarla primero. Es puramente local en el frontend — a
diferencia de `cambiar_modo`, no hay confirmación del backend ni un tipo `voz_actual` que
sincronizar (un on/off no puede fallar, y no hay ningún otro cliente cuyo estado deba reflejar).

**`rem_chat.py` precarga la voz al arrancar** (`habla.precargar_tts()` en un hilo de fondo, antes
de `iniciar_servidor_avatar()`, mismo patrón que `bench_chat.py`): en la ventana la voz es una
capacidad de primera clase, así que siempre precarga.

**Verificado en vivo, los cuatro escenarios**:
1. Panel con voz activa, modo eco: `chat_message` por WS produjo exactamente una línea `hablando:
   "..."` en el log, la síntesis (en su día, conversión RVC), `enviado por WebSocket`, y el navegador real (`rem_chat.py`)
   registró `[Lipsync] mensaje de audio recibido` + `play() resuelto` — la ventana efectivamente
   habla.
2. Interruptor en `False`: el mismo `chat_message` completó `chat_delta`/`chat_done` normalmente
   (el texto se sigue viendo) pero sin ninguna línea `hablando:` nueva en el log — cero turnos de
   síntesis cuando la voz está apagada.
3. **Doble consumidor** (el panel del servidor + un turno inyectado por otro cliente WS): cada turno
   se sintetiza/encola **una sola vez**, desde la cola/worker de quien lo disparó. Con
   `rem_chat.py` corriendo y `bench_chat.py` en modo cliente conectado encima, un `chat` desde
   bench va por WS → el servidor lo corre en SU cola → una línea `hablando:`, sin duplicar.
   - Nota sobre alcance: `enviar_audio()` **difunde** cada turno a todos los clientes WS conectados.
     Si hay más de un cliente (poco común hoy: solo `rem_chat.py` tiene WebView), el mismo audio
     suena en todos, cada uno una vez. Lo que importa es que el BACKEND nunca sintetiza/encola el
     mismo turno dos veces.
4. **Un solo servidor entre procesos**: el proceso que reusa un servidor ajeno (`bench_chat.py`
   modo cliente, o `iniciar_servidor_avatar()` detectando uno ya arriba) NUNCA corre su propio
   `_ws_handler` — sus `_ws_clients`/`_chat_sesion` quedan vacíos. Por eso `bench_chat.py` en modo
   cliente manda todo por WS al servidor real (el proceso de `rem_chat.py`), no llama a
   `enviar_estado()`/`procesar_turno()` en su propio proceso (donde no llegarían a nadie).
