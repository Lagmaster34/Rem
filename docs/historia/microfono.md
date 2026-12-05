# Historia: Voz de entrada: push-to-talk, STT, fin de frase y modo conversación

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## Modo overlay: push-to-talk (voz de entrada, `yoru/stt/`)

> El push-to-talk vale en todos los modos; el título es de cuando se hizo para el overlay.

Paquete `yoru/stt/` (mismo patrón que `yoru/llm/`): `base.py` (`STTProvider`, ABC — `transcribir(audio:
np.ndarray) -> str`, sincrónico a propósito, ver su docstring), `local.py`
(`LocalSTTProvider`, faster-whisper; el único provider desde que se quitó el de Groq),
`microfono.py` (`Grabador`, captura con `sounddevice`/PortAudio sobre PipeWire, abierto SOLO entre
`iniciar()`/`detener()`), `__init__.py` (`get_stt_provider()`/`obtener_stt()` — instancia única por
proceso, mismo criterio que `llm.get_provider()`: `REM_STT_PROVIDER` (env) > `[stt].provider` en
`config.toml` > `"local"`).

**`local` (default) corre en CPU a propósito**: la VRAM (4 GB) es para el LLM local (cuando se
decidió, la compartía con RVC, que ya no existe). `config.toml` -> `[stt.local]`: `model="small"`,
`compute_type="int8"`, `device="cpu"`, `language="es"`, `beam_size=1` (decodificación voraz, la más
rápida — ver la comparación de latencia más abajo), `initial_prompt` con vocabulario del proyecto
(Rem, Ollama, Claude, Hyprland, etc., para sesgar nombres propios/técnicos). `WhisperModel.transcribe()`
corre con `vad_filter=True` (recorta silencio antes de decodificar — sin esto Whisper alucina texto
sobre pausas/ruido de fondo) y `condition_on_previous_text=False` (cada push-to-talk es un
enunciado suelto; arrastrar texto previo como contexto solo propaga alucinaciones).

**Precarga igual que la voz**: `rem_chat.py` lanza `stt.precargar_stt()` en un hilo daemon, ANTES de
levantar el servidor, en los dos modos (la voz de entrada es de primera clase, sin flag para
omitirla — mismo criterio que la precarga de la voz). `LocalSTTProvider._lock` (un `threading.Lock`)
serializa carga y transcripciones — mismo motivo que `habla._voz_lock`: la precarga en hilo de
fondo y un primer `ptt_stop` real pueden coincidir.

**Push-to-talk end-to-end**: `rem_ptt.py start|stop` (proceso corto, pensado para atarse a una
tecla mantenida) manda `{tipo:'ptt_start'}`/`{tipo:'ptt_stop'}` por WS al servidor de `rem_chat.py`
y espera una confirmación (`ptt_estado`) antes de salir — nunca falla en silencio: código 0
aceptado, 1 sin conexión/sin respuesta, 2 ignorado (con el motivo impreso). Toda la lógica vive en
`yoru/servidor/rem_avatar_server.py` (`_ptt_iniciar()`/`_ptt_detener()`), corriendo en `_ws_loop` sin locks (un
solo hilo): `ptt_start` abre `stt.microfono.Grabador` (`asyncio.to_thread`, no bloquea el loop),
manda `ptt_estado: escuchando`; `ptt_stop` lo cierra, descarta grabaciones más cortas que
`[stt].min_grabacion_s` (toque accidental), transcribe (`asyncio.to_thread`), muestra el texto en
la caja/panel (`ptt_transcripcion`; `[stt].mostrar_transcripcion_s` es cuánto lo enseña la
interfaz, no una espera) y a la vez lo corre como un `chat_message` normal
(`_procesar_mensaje_chat(texto, t_ref=...)`) — mismo turno de LLM/voz que si se hubiera escrito, sin
duplicar ese pipeline. Un tope de grabación (`[stt].max_grabacion_s`) se agenda con
`call_later()` al abrir el micrófono, por si se pierde el `ptt_stop` (tecla soltada fuera de foco,
proceso `rem_ptt.py stop` muerto).

**Decisión — `ptt_start` mientras Rem habla: SE IGNORA, no la interrumpe.** Documentado en el
propio código (comentario extenso sobre `_ptt_motivo_ocupada()`): interrumpir exigiría cancelar el
turno de LLM en curso, vaciar la cola de síntesis (Piper corre en un hilo que no se puede
cancelar a mitad) y cortar el `<audio>` del frontend, coordinado entre procesos — mucha superficie
para un beneficio dudoso. Ignorar garantiza lo que sí importa: **el micrófono nunca está abierto
mientras suena la voz de Rem**, así que no puede grabarse a sí misma. `_ptt_motivo_ocupada()`
compone la razón real de "Rem está ocupada" con varias señales, ninguna sola alcanza: turno de LLM
en curso (`_chat_turno_activo`), la cola de síntesis con trabajo pendiente
(`cola._unfinished_tasks` — frases encoladas O en conversión que el worker no marcó todavía),
**algún frontend reportando audio sonando** (`voz_estado`, ver el punto siguiente — necesario
porque el turno de LLM y la síntesis pueden haber terminado mientras el `<audio>` del navegador
sigue sonando) y un margen tras el último fin de habla (`[stt].espera_tras_habla_s`, eco de sala).
El pedido ignorado nunca es silencioso: se difunde `ptt_estado: ignorado` con el motivo, que la UI
muestra como aviso.

**`voz_estado` — el frontend le dice al backend cuándo suena de verdad, no cuándo lo despachó.**
`web/rem_avatar.html` manda `{tipo:'voz_estado', reproduciendo: bool}` por WS al recibir un audio nuevo
(`true`, en `encolarAudio()` — cierra el hueco entre que el servidor lo despacha y que el
`<audio>` realmente empieza a sonar) y al vaciarse la cola (`false`, en `_avanzarCola()`).
`_registrar_voz_estado()` en el servidor mantiene `_ws_reproduciendo` (el set de websockets con
audio sonando) y marca `_ultimo_fin_habla` al vaciarse — de ahí sale `espera_tras_habla_s`.

**Audio despachado sin confirmar (2026-11-10)**: `voz_estado` sola dejaba dos huecos, vistos con
fallos inyectados (un lanzador fuera del repo que cierra el WS del avatar a voluntad) y ráfagas de
`ptt_start` cada 40 ms: (1) entre `enviar_audio()` y el `voz_estado: true` de la página nada decía
que Yoru iba a hablar, y el micrófono se abría ~50 ms después de despachar una frase; (2) si el WS del
avatar se cae (el crash del proceso de red de WebKit), el servidor la saca de `_ws_reproduciendo` al
desconectar y al reconectar la página no lo repite: el micrófono se abría 1,9-3,2 s antes de que
acabara una frase de 5 s. Ahora `enviar_audio()` lleva el **final estimado** de todo lo despachado
(`_audio_fin_estimado` = max(ahora, final anterior) + duración del WAV; la página los toca en cola) y
`_audio_por_confirmar()` cuenta como hablando hasta ese final + `_AUDIO_MARGEN_S` (0,5 s), confirme o
no la página; lo miran `_ptt_motivo_ocupada()` y `_motivo_no_decir_frase()`. Medido: con el WS cerrado
al despachar, el micrófono se abre 0,71-0,78 s **después** del final (3 de 3). En el caso normal no
alarga nada (ya se esperan `espera_tras_habla_s` tras el `false`): la tecla vuelve a abrir el micrófono
0,69-0,73 s después de una frase corta aislada y 0,87-0,88 s tras una corta encolada detrás de otra
(antes, igual). **Límite conocido**: si el WS está caído y además la página tarda más de 0,5 s en
empezar a sonar un audio (cola atascada, un `stalled`), la estimación termina antes que el audio real
y el micrófono podría abrirse durante el final de la frase.

**Casos límite probados en vivo, no solo el camino feliz**: toque muy corto (`start`+`stop`
inmediato) descarta la grabación por `min_grabacion_s` sin transcribir nada; un `ptt_stop` SIN
`ptt_start` previo (huérfano — puede pasar si el `stop` de un toque corto de verdad llega ANTES que
su propio `start`, dos procesos `rem_ptt.py` distintos) ahora SIEMPRE contesta con el estado actual
(antes se quedaba mudo y `rem_ptt.py` esperaba el timeout de 2s sin respuesta — bug real encontrado
durante la prueba, arreglado agregando un `ptt_estado` explícito en esa rama); ese mismo huérfano
sirve de guarda contra la carrera de un toque muy corto (`_ptt_stop_huerfano_t`, ventana de 0,5s):
un `ptt_start` que llega justo después de un `stop` huérfano se ignora también (`"toque muy corto"`)
en vez de abrir el micrófono y dejarlo grabando hasta el tope; `ptt_start` repetido mientras ya se
está grabando/transcribiendo se ignora con el motivo correspondiente.

**Mediciones en vivo, esta máquina** (RTX 3050, `faster-whisper` "small" int8 en CPU; frases de
prueba sintetizadas con `edge-tts` e inyectadas por un sumidero nulo de PulseAudio/PipeWire —
`module-null-sink` + `PULSE_SOURCE=<sink>.monitor`/`REM_MIC_DEVICE=pulse` — para no depender de
hablar de verdad frente al micrófono real, y reproducibles):
- **Latencia de STT** (duración del audio vs. tiempo de transcripción, `beam_size=1`): factor
  ~0,17-0,38× tiempo real — una frase de ~4s tarda ~1,1-1,3s en transcribir. Cargado el modelo, la
  primera transcripción real de la sesión no paga penalidad de arranque en frío (la precarga ya
  hizo una de calentamiento).
- **Tiempo total, soltar la tecla -> primer audio de Rem SONANDO** (no solo despachado — mide hasta
  el evento `voz_estado: true` real): ~6-9s para una respuesta corta de Claude, dominado por el
  turno de LLM + TTS/RVC de la primera oración, no por el STT (que es la porción más chica,
  ~1-1,3s de esos 6-9s). `habla.TurnoHabla` ahora acepta un `t_ref` opcional (el instante en que se
  soltó la tecla, pasado por `_ptt_detener()`) para que el log de "primer audio enviado" muestre
  las dos cifras: desde que arrancó el turno de LLM, y desde que el usuario soltó la tecla — la
  segunda es la que le importa a la latencia percibida.
- **RAM de faster-whisper** (`/proc/self/status`, VmRSS): proceso recién importado ~38 MiB ->
  provider creado sin modelo ~40 MiB -> modelo "small" int8 cargado + calentado ~900 MiB (pico
  ~1,4 GiB durante la carga) -> tras transcribir, estable en ~960 MiB. Con RVC + Ollama ya cargados
  en el proceso real de `rem_chat.py`, el total medido en vivo (`faster-whisper` cargado dentro del
  mismo proceso) llegó a ~4 GiB de RSS del proceso Python — RAM del sistema (23,6 GiB en esta
  máquina), no VRAM: no compite con la calibración de `num_gpu`.
- **Micrófono real**: `sounddevice.InputStream` abre en ~2ms sobre PipeWire (medido con el
  dispositivo predeterminado del sistema). No se pudo grabar audio real de una persona hablando
  frente al micrófono en esta sesión (el `@DEFAULT_SOURCE@` del sistema está silenciado —
  `pactl get-source-mute` devuelve `yes`, una configuración preexistente de la máquina, no algo que
  tocara esta implementación) — por eso las mediciones end-to-end de arriba usan el sumidero nulo.
  El camino de código es el mismo (`Grabador` no distingue el origen); si el mute se destraba, no
  hace falta cambiar nada para que capture voz real.

## Líneas de Hyprland para push-to-talk (SUPER+H mantenida)

No se edita `hyprland.conf` desde el código — son las líneas a agregar a mano. **Son TRES**, y la
tercera es `bindrt`, no `bindr`:

```
bind   = SUPER, H,       exec, /mnt/extra/rem/Rem/venv/bin/python /mnt/extra/rem/Rem/rem_ptt.py start
bindr  = SUPER, H,       exec, /mnt/extra/rem/Rem/venv/bin/python /mnt/extra/rem/Rem/rem_ptt.py stop
bindrt = SUPER, Super_L, exec, /mnt/extra/rem/Rem/venv/bin/python /mnt/extra/rem/Rem/rem_ptt.py stop
```

`bind` (sin `r`) dispara al PRESIONAR, `bindr` al SOLTAR — juntas dan un push-to-talk real sin un
daemon aparte escuchando teclado. **Por qué la tercera**: `bindr = SUPER, H` solo dispara si SUPER
sigue pulsada al soltar H. Si se suelta Super ANTES que H (pasa sin darse cuenta), ese `stop` nunca
llega y la grabación quedaba abierta (pasó en una prueba real: 18 s hasta pulsar otra vez).
`bindrt = SUPER, Super_L` manda el `stop` también al soltar Super. Es inocuo si ya se mandó: un
`ptt_stop` sin grabación en curso se contesta con `ptt_estado: idle` ("no estaba grabando") y no
hace nada más. Efecto colateral aceptado: cada vez que se suelta Super (con o sin H) se lanza un
`rem_ptt.py stop` corto. La guarda de "toque muy corto" (`_ptt_stop_huerfano_t`, que ignora un
`start` llegado justo después de un `stop` huérfano) se bajó de 0,5 s a 0,3 s por eso: con este
tercer bind los `stop` huérfanos son frecuentes, y 0,5 s se comía un SUPER+H pulsado justo después de
otro atajo con Super.

**Tiene que ser `bindrt`; `bindr` y `bindir` NO sirven — medido, no supuesto.** Se probaron seis
variantes de un bind de release sobre el propio modificador (`bindr`/`bindir`/`bindrt`, con y sin
modificador en la definición) con una tecla mantenida detrás. Con el modificador solo, disparan
casi todas; **con otra tecla ya pulsada bajo ese modificador (el caso real: SUPER+H), solo dispara
`bindrt`**. La `t` es "transparent, cannot be shadowed by other binds": el bind de SUPER+H ya
consumió la tecla y "tapa" a los demás binds de release del mismo modificador. Un `bindr = SUPER,
Super_L` normal (lo que se documentó primero, sin probar) no corta nada.

**Un `ptt_stop` solo corta la grabación que abrió el mismo pulsador** (2026-11-06): `rem_ptt.py` manda
`origen: "tecla"` y mantener el botón 🎙 del chat, `origen: "boton"` (sin origen cuenta como tecla). Una
grabación automática (toque del botón o modo conversación) no la corta ningún `ptt_stop`, solo su
detector u otro toque. Motivo, visto con el micrófono real: el `bindrt` de soltar Super manda un
`stop` cada vez que se suelta Super por cualquier cosa, y cortaba una grabación del botón a los
0,15 s («sin_voz»). Un stop ignorado se contesta solo a quien lo mandó (`ptt_estado: escuchando` con
la nota) y queda en el log (`[PTT] stop de tecla ignorado: la grabación es automática (boton)`).

**Red de seguridad independiente de las teclas**: `[stt].max_grabacion_s` (30 s por defecto, en
`config.toml`) — `_ptt_iniciar()` agenda un `call_later()` al abrir el micrófono que cierra Y
transcribe solo, pase lo que pase con las teclas. Un `ptt_stop` que llega después del tope es
huérfano e inocuo.

**Verificado en vivo** (Hyprland real, teclado virtual de `ydotool`, audio inyectado por un sumidero
nulo de PipeWire para no depender del micrófono, que en esta máquina está silenciado a nivel
sistema). Se usaron binds temporales en memoria (`hyprctl keyword`, ya retirados) sobre
**CTRL + código 191 (F13)** en lugar de SUPER+H, porque `Super_L` tiene un bind propio de caelestia
(`bindi = Super, Super_L, global, caelestia:launcher`) y inyectar SUPER habría abierto el lanzador en
el escritorio en uso. El mecanismo de Hyprland es el mismo (solo cambia la máscara de modificador),
pero **la interacción concreta con el lanzador de caelestia no se probó**. Resultados:
- Control, solo `bind`+`bindr` de la tecla: pulsar, soltar el modificador primero y después la tecla
  → la grabación siguió abierta (3 s después de soltar el modificador y 3 s después de soltar la
  tecla) hasta un `stop` manual. Reproduce el fallo real.
- Con el tercer bind como `bindr`: igual, no corta. Con `bindrt`: la grabación termina al soltar el
  modificador aunque la tecla siga pulsada (3,86 s de audio, transcribe, responde).
- Orden normal (tecla primero, modificador después) con los tres binds: una sola grabación, una sola
  transcripción, sin efectos dobles (el segundo `stop` llega huérfano y se ignora).
- Tope de duración: con `max_grabacion_s = 6` (temporal), `start` sin ningún `stop` → a los 6 s
  exactos `tope de 6s alcanzado`, transcribe y responde; un `stop` posterior contesta "no estaba
  grabando".

## Voz de entrada: fin de frase, veredictos y modo conversación (etapa 5 de la fase 2)

Código propio en `yoru/stt/analisis.py` (los valores de referencia salen de la guía de Nerumi; el código
no). Umbrales y tiempos en `config.toml [stt.voz]`; el modo conversación se enciende/apaga en el
panel (pestaña **Micrófono**, preferencia `microfono.conversacion`, activo por defecto).

**Cuándo hay voz** (tramas de 20 ms, dBFS): umbral = piso de ruido + 12 dB, nunca por debajo de
−45 dBFS. El piso es la **mínima mediana de ventanas de 0,4 s**. Se probó antes la mediana del 30 %
de tramas más bajas y fallaba en dos casos que cubre `tests/test_stt_analisis.py`: voz continua
(15 s de voz: el umbral subía por encima de la voz y cortaba a los 4 s) y hablar desde el primer
instante (el piso empezaba a nivel de voz). El detector en vivo (`FinDeFrase`) además busca el inicio
de la voz hacia atrás cuando el piso baja. Coste: ~0,2 ms por bloque de 50 ms (en el hilo de
PortAudio, gancho `Grabador(al_bloque=)`). En un cuarto con ruido a −28 dBFS el viejo umbral fijo
de 0,028 RMS (−31 dBFS) nunca daría la frase por terminada; el adaptativo sí (test).

**Dos formas de grabar** (`rem_avatar_server`):
- *Mantenida*: SUPER+H (`rem_ptt.py`) o mantener el botón 🎙 del chat más de 260 ms
  (`ptt_start`/`ptt_stop`), igual que antes.
- *Automática*: un toque del botón 🎙 (`mic_toque`) o el modo conversación. Corta sola tras
  `silencio_s` (1 s) de silencio después de la voz (sin contar los primeros `gracia_s`, 0,65 s), a
  los `max_voz_s` (15 s) de voz, si en `muerto_temprano_s` (4 s) no llega audio, o si nadie habla en
  `espera_voz_toque_s` (8 s; en conversación, `cierre_inactividad_s`, 30 s). Otro toque mientras
  graba la corta ya. El tope de seguridad de una grabación automática va por detrás de esos tiempos
  (si coincidía con los 30 s de conversación ganaba él y el motivo salía mal).

**Veredicto antes de transcribir** (`veredicto()`): `muerto` (pico < −80 dBFS y ≥ 1,5 s), `silencio`
(lo mismo, más corto), `sin_voz` (ninguna trama sobre el umbral) o `enviar`. Después de Whisper,
`inventada` si el texto es una de `frases_inventadas` («Gracias.», «Subtítulos… Amara.org»…, sin
tildes ni signos) **y** hubo menos de 120 ms de voz. Cada uno sale como `mic_veredicto` y se ve en el
chat (también «🎙 Voz detectada (1,3 s de voz)»), en la caja del overlay y en la burbuja del
escritorio (solo texto). Whisper con `vad_filter` no se inventó nada en la prueba (un chasquido de
80 ms dio texto vacío): `inventada` solo está probado con el test.

**Modo conversación** (sin etiqueta del modelo): tras un turno **por voz**, si la respuesta termina en
«?» (admite comillas o «…» detrás), `_reabrir_conversacion()` espera a que no haya turno, ni voz en
cola, ni audio sonando, y `reabrir_tras_s` (0,55 s) desde el último fin de voz, y reabre en
automático. Se cierra si la respuesta no pregunta, si nadie habla en 30 s, si hay un veredicto sin
voz, o al escribir un mensaje. Mensaje WS `conversacion {activa, motivo}`.

**Verificado** (2026-11-06, Hyprland anidado; micrófono simulado con un sumidero nulo y su monitor,
`REM_MIC_DEVICE=pulse PULSE_SOURCE=…monitor`, frases dichas con Piper): toque → fin de frase →
«voz detectada» → turno; en Eco «¿Me escuchas bien?» reabre el micrófono solo y la segunda frase lo
cierra; solo ruido → `sin_voz` a los 8 s; fuente silenciada → `muerto` a los 4 s; SUPER+H/mantener
igual que antes; botón real (toque y mantener, rojo mientras graba); conversación cerrada a los 30 s
con ruido de fondo. Ventana y overlay sin errores. **VRAM con Ollama cargado: 3572 MiB** (igual).

**Latencia, de que dejas de hablar al primer audio de la respuesta** (modo IA, Ollama caliente, frase
de 3,4 s, 3 medidas): **4,9–5,2 s** = 1,0 s de silencio de espera + ~1,65 s de Whisper + 1,0 s de
`mostrar_transcripcion_s` (pausa para ver lo entendido) + ~1,3 s de LLM hasta la primera oración y
voz. En Eco, 3,7 s. Los dos tramos fijos (silencio 1 s y la pausa de 1 s) son los fáciles de bajar.
Whisper oía «Lloro» por «Yoru»: se añadió «Yoru» a `initial_prompt`.

**Sin la pausa de 1 s** (2026-11-06): `ptt_transcripcion` sale y el turno arranca a la vez
(`mostrar_transcripcion_s` queda solo como cuánto lo enseña la interfaz; entre el fin de la grabación
y el flag del turno no hay ningún `await`, así que un `ptt_start` no se cuela). A/B en la misma
sesión (entorno aislado, Hyprland anidado, micrófono simulado, modo IA con Ollama caliente, frase de
3,2 s, 3 medidas por variante, la espera vuelta a meter a mano para la B): **con la pausa 4,25 /
4,45 / 4,39 s (media 4,36); sin ella 3,55 / 3,47 / 3,24 s (media 3,42)**: ~0,94 s menos. Desglose
de ahora: 1,0 s de silencio de espera + ~1,7 s de Whisper (5,7 s de audio grabado contando el silencio
inicial) + ~0,7 s de LLM y voz. Lo que queda fijo y se podría bajar es `[stt.voz].silencio_s` (1 s),
a costa de cortar frases con pausas largas. Whisper sigue oyendo a veces «video-cuegos».

**Transcripción adelantada** (2026-11-06, `[stt.voz] adelantar_s`/`adelantar_min_voz_s`): en una
grabación automática, tras 0,35 s de silencio se transcribe ya lo dicho (`Grabador.instantanea()`,
`STTProvider.transcribir_adelantada()`), y si al cortar no hubo voz nueva se usa ese texto: Whisper
queda escondido dentro del segundo de silencio. Dos protecciones, medidas en una simulación en tiempo
real con el detector y el Whisper de la app (sin ellas, «Oye Yoru» + 0,4 s + «¿cómo estás?» pasaba de
1,40 a 4,07 s: la adelantada sobre 0,7 s de voz alucinaba y sus reintentos a otras temperaturas
bloqueaban a la de verdad): solo con ≥ 1 s de voz, y la adelantada va a temperatura 0 sin reintentos;
si algún segmento no pasa los umbrales con los que faster-whisper reintentaría (compresión > 2,4,
logprob < −1 sin ser silencio) devuelve `None` y se transcribe de nuevo, así que la precisión es la de
siempre. Whisper va de uno en uno: hablar tras una pausa deja la adelantada vieja corriendo y lo
que venga después la espera (ver abajo, «A/B con `adelantar_s = 0`»). En la app (anidado, micrófono
simulado, 3 toques por frase), sonando desde que dejas de hablar: sin pausa **2,68-2,92 s** (antes
~3,5); pausa 0,4 s + continuación larga 3,04-4,60 s
(adelantada de ~2,1 s, solo esconde 0,64 s); «Oye Yoru» + 0,4 s + «¿cómo estás?» 2,97-3,65 s (sin
adelantada en la pausa). El log dice por qué vía salió el texto: `STT (adelantada (1,62s de
Whisper))` o `STT (normal (la adelantada quedó vieja…))`, y el tiempo es el que se espera tras cortar.

**A/B con `adelantar_s = 0` y adelantada vieja abandonada** (2026-11-07). Banco: la app en el anidado
(entorno aislado), modo **Eco** (sin LLM: lo único que cambia entre variantes es el camino de Whisper),
con corriente, micrófono simulado, toques del botón y las dos variantes alternadas en la misma sesión
(un lanzador que lee `adelantar_s` de un archivo en cada grabación, sin tocar `config.toml`). Frases de
Piper con `sil(0.3)` alrededor y 0,4 s entre partes. Sonando desde que dejas de hablar, medias:

| Frase | `adelantar_s = 0` | 0,35 (antes del arreglo) | 0,35 (con el arreglo) |
|---|---|---|---|
| Sin pausa (3,7 s) | 3,04 · 3,40 | 2,31 | 2,59 |
| 2,2 s + pausa + continuación larga (4,3 s) | 3,51 · 3,00 · 3,66 | 2,96 · 2,33 (9 pares; pierde en 2 por la variación de Whisper) | 2,79 |
| «Oye Yoru,» + pausa + «¿cómo estás?» | 2,94 · 3,15 | 2,22 | 2,35 |
| 2,1 s + pausa + **continuación corta** («¿y tú?», 0,6 s) | 3,38 · 3,44 | **3,58** (peor en 4 de 5 con la vieja) | **3,20** (mejor o igual en 6 de 6) |

(Cada celda, una corrida de 3-6 pares; las de `= 0` son el emparejado de cada corrida. El nivel absoluto
se mueve entre corridas en ~0,3 s.) El caso que salía peor era el de continuación corta: la adelantada
de la pausa seguía ocupando Whisper al cortar, la final no llegaba a lanzarse y la normal la esperaba.
Arreglo: en cuanto el detector ve voz después de lanzarla, `_quizas_adelantar` activa su
`threading.Event` y `LocalSTTProvider` la abandona **al salir del codificador** (envuelve `encode()` de
esa instancia mientras dura la llamada): el codificador es ~1,0 s de ~1,5 s y no se puede cortar a mitad;
lo que se ahorra es la decodificación (~0,5 s), suficiente para que la final se lance en la pausa final.
Log: `[PTT] transcripción adelantada vieja (hubo voz después): se abandona` y `[STT] adelantada
abandonada tras el codificador`. Descartado: dos workers de Whisper en paralelo (aislado: la final, 1 s
después de la vieja, tarda 2,24 s con dos workers frente a 2,52 con uno y 1,5 sola: compiten por la CPU;
+250 MiB de RAM). Whisper oye «Oye Yoru» como «¡Oh, GTK» (palabra del `initial_prompt` técnico) y «¿y
tú?» como «¿Listo?»: lo trata el pendiente del `initial_prompt`.

**`initial_prompt` técnico vs. de conversación** (medido, sin cambiar): con 14 frases × 2 ruidos
(Piper), el actual da 17,3 % de errores por palabra y cuela palabras técnicas («Oye Yoru, ¿cómo
estás?» → «Ollama, ¿cómo estás?»); uno con vocabulario de conversación (Yoru, sirviente, videojuegos,
por favor, estuve, servidor, micro, PC…) 11,1 % y ninguna colada; el mínimo sin lista, 15,4 %.

**Qué mide la línea `[PTT] medición`** (corregido 2026-11-06): antes la cerraba `voz_estado: true`,
que la página manda al RECIBIR el audio (en `encolarAudio()`, antes de `play()`), aunque el log decía
«SONANDO». Ahora `voz_estado` solo apunta esa llegada y la cierra un mensaje nuevo, `voz_sonando`,
que `web/avatar/cara.js` manda en el evento `playing` del `<audio>`; la línea da las dos cifras desde que
dejaste de hablar («audio recibido en la página» y «SONANDO»). Medido: 3,34 / 3,42 / 3,78 s sonando,
0,07-0,08 s después de recibido. La línea de STT y la de medición llevan además
`energía: AC|batería N% …; perfil <platform_profile>, EPP <preferencia>` (`yoru/llm/_energia.py`,
`estado_alimentacion()` + `perfil_cpu()`: solo lee `/sys`, no `nvidia-smi`, porque Whisper va en CPU),
y la de STT el factor de tiempo real sobre el audio grabado y sobre la voz sola: con 5,7 s grabados y
2,6 s de voz (lo que cuenta el detector), Whisper tarda ~1,6 s = 0,28× el audio, 0,6× la voz. Las cifras
de septiembre (0,17-0,38×) eran sobre el audio grabado: comparables a 0,28×, no a 0,6×.
