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
  grafía (p. ej. «goshuyín» no la da; «go-shujin» crudo da /goʃuxin/, con jota).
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
  queda fuera de su rango declarado. En la app de prueba carga y funciona (ver abajo), pero **falta la
  comparación visual** de los materiales MToon. Si se ve algo raro, revertir el commit de esta fase.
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
  turno en Eco con voz: dos audios con `playing` y `play() resuelto`. Captura de antes:
  Neru bien renderizada. **Captura de después: no se pudo**: a los 6 s de arrancar la segunda prueba
  la página dejó de recibir frames (`[Bucle] sin frames desde hace … s`, con la página viva) y `grim`
  se quedaba colgado en el anidado. Lo más probable es que la sesión real apagara la pantalla por
  inactividad (Esteban no estaba); no se encendió para no tocar su escritorio. Pendiente: abrir la app
  con la pantalla encendida y comparar con la captura de `main` (MToon, contorno, sombras), y ver un
  clip VRMA.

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
  no llevan morph, a propósito), en las dos arrancadas de la app. **Pendiente**: ls15, lili y noir no
  se cargaron en la app (la batería y los frames, ver fase 4); por el JSON tienen los mismos nombres e
  índices, y si en alguno el perfil no resolviera nada se cae solo a la autodetección por vocales.
  Las capturas de la boca tampoco se pudieron hacer (misma causa).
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
