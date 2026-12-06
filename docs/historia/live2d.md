# Historia: Live2D y el motor koro

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## Live2D: segundo motor del avatar (2026-11-28/29: TERMINADO, F0-F7; rama `feat/live2d` juntada con `main` y subida el 2026-11-29)
Plan acordado con Esteban, por fases (cada una se commitea al cerrarla):
F0 librerías y probador · F1 separar la página en común + motor · F2 motor Live2D (carga,
encuadre, escritorio) · F3 boca con los fonemas de Piper · F4 emociones por frase con una
ficha por modelo (idea de Open-LLM-VTuber, reescrita) · F5 toques y gestos (también como
tool del LLM bajo demanda, idea de Anime-Agent) · F6 menú «Avatar ▸ 3D / Live2D» + panel ·
F7 cierre. La voz sigue siendo la de Piper (`.onnx`); Live2D es un modo DENTRO de Yoru, en
ventana y en escritorio.
- **Modelos solo locales** (`models/live2d/`: mao_pro, shizuku, cyrene; créditos en su
  README) y el **Cubism Core** en `vendor/live2d/`, fuera de git (`.gitignore` + `hooks/`).
  pixi 7.4.3 + pixi-live2d-display 0.5.0-beta en `vendor/pixi/` (MIT, sí en git). Ver
  `vendor/README.md` (dos arreglos que la página tiene que llevar).
- **F0 hecha**: `web/live2d_prueba.html` (probador). Medido: Core 5.1.0, WebGL2, 55-95 ms de
  carga, ~59 fps, 33-39 % de un núcleo, iGPU Intel, 0 MiB en la NVIDIA.
- **F1 hecha**: la página del avatar se partió en COMÚN (interfaz, chat, `voz.js`, `ws.js`)
  y MOTOR; lo común solo le habla al avatar por `window.motor` (contrato en la cabecera de
  `web/avatar/motor_vrm.js`; ver `web/avatar/README.md`, "Motores del avatar"). Sin cambios
  visibles: verificado contra una referencia tomada antes (ventana y escritorio: voz, nubes,
  clips, arrastre 21,8° → 21,9°, clic, menú, fijar/soltar, 40 cajas de región, chat aparte,
  clip en espera durante la voz; 0 errores).
- **F2 hecha**: motor Live2D completo en ventana, escritorio y fijado (`web/avatar/motor_live2d.js`,
  `l2d_escena.js`, `l2d_parches.js`; elegido con `?motor=`, preferencia `modelo.motor` +
  `modelo.live2d`, base `config.toml [avatar] motor/modelo_live2d`; cambiar de motor recarga la
  página). La figura y la cara se MIDEN al cargar (la cara: vértices que se mueven al cerrar los
  ojos); la región de clic sale de los PÍXELES dibujados a 1/7 (la geometría de las mallas cubre
  zonas transparentes y daba cajas macizas). Verificado con cuatro modelos (mao, cyrene, shizuku
  y uno privado) en ventana y escritorio (voz, nubes, arrastre 21,8°, clic, menú, fijar/soltar; 0 errores, 60 fps),
  el 3D igual que su referencia y el cambio de motor 3D → Live2D → 3D. Lo que el Live2D aún no
  hace (gestos) es F5; elegir el modelo Live2D desde el menú, el chat y el panel es F6.
- **F3 hecha** (2026-11-29): la boca del Live2D sale del MISMO timeline de visemas que el 3D
  (`_calcularEstadoViseme()` de `voz.js`), sin tocar Python. `_l2dPrepararBoca` elige al cargar:
  modelos con vocales (≥3 de `ParamA/I/U/E/O`, p. ej. mao) → cada vocal con `viseme_vrm`/`peso_vrm`;
  si no, `ParamMouthOpenY` (o el grupo `LipSync`) = `apertura` y `ParamMouthForm` = la del modelo +
  `formaPorVisema` (i/e estiran, o/u redondean). Se escribe en `beforeModelUpdate` mezclado con lo
  que pone el movimiento (`fundidoS` 0,12 s), la forma SUMADA a la de la expresión; p/b/m y silencio
  cierran. Números en `CONFIG.live2d.boca`; la ficha (`yoru.json` → `boca`) puede pisar
  multiplicadores e ids. **Cada fonema mantiene su forma y solo pasa al siguiente en el último 35 %**
  (`transicion`): repartiéndolo en toda su duración (como los morphs del 3D) la boca no se cerraba
  nunca (0 % de frames cerrada → 9-13 % con «Hola, a ver esa boca: amigo, uva, iglesia.», ×2, mao y
  cyrene). Log por frase: `[Live2D] boca: N s de voz, apertura media, máx, cerrada el N %`.
  Verificado (anidado + headless, entorno aislado, audio a un sumidero nulo, Eco): los cuatro modelos
  resuelven su boca, capturas con a/i/cerrada en mao y shizuku, 0 errores. Shizuku abre la boca en
  su reposo (bostezo del propio movimiento): no es la voz.
- **F4 hecha** (2026-11-29): emociones del Live2D con **ficha por modelo** (`yoru.json` →
  `emociones`; idea del `emotionMap` de Open-LLM-VTuber, código propio). Allí la tabla es a mano
  y por ÍNDICE de la lista de expresiones (su Mao: triste = exp_02, que es la sonrisa ^^): aquí
  va por NOMBRE, elegido viendo capturas. Orden: ficha → expresión cuyo nombre la delate
  (`CONFIG.live2d.emociones.nombres`) → cara por parámetros (cejas, ojos, boca, rubor;
  `caras`/`ids`, signos de ceja como los del artista del modelo privado: ángulo + enfado,
  − pena). Duración como el 3D (mientras hable + `trasHablarS` 4; surprised `breveS` 5):
  medido, la cara se va 3,9 s después de la voz. **Parche**: `resetExpression()` de la
  librería no olvida la expresión anterior y pedir la misma después no hacía nada
  (`_l2dExpresion` pone `currentExpression = defaultExpression`); verificado enfadada →
  neutra → enfadada. Fichas escritas (locales): mao (happy exp_02|exp_04, sad exp_05, angry
  exp_08, surprised exp_07) y el privado (happy alterna su alegre y su vergüenza tsundere, sad/angry
  por nombre, surprised por parámetros). Depuración: `clip exp:<nombre>` / `clip param:<id>=<v>`.
  **Emoción por respuesta, no por frase**: el prompt pide UNA etiqueta al inicio y casi nunca;
  etiquetas por frase (como Open-LLM-VTuber) o emociones nuevas ([AVERGONZADA], [INDIFERENTE]: el
  modelo privado trae expresiones para las dos) cambian el prompt: decisión de
  Esteban y banco de 2-3 corridas antes. Cara por parámetros: en Mao apenas se nota (cejas bajo
  el flequillo, sin `ParamMouthForm`; por eso su ficha usa expresiones) y en Shizuku/Cyrene el
  reposo (bostezo, columpio) no dejó calibrarla fina: revisar si se usa con un modelo nuevo.
- **F5a hecha** (2026-11-29): movimientos con ficha (`yoru.json` → `movimientos`): hablar (y por
  emoción), escuchar (estado `listening` del push-to-talk), saludo (también al abrir), toques por zona
  y gestos. Sin ficha, por el nombre del grupo (`CONFIG.live2d.movimientos.patrones`). La librería
  reproduce cada movimiento UNA vez (ignora `Meta.Loop`) y vuelve sola al reposo; con prioridad FORCE
  el nuevo entra fundiéndose. `_l2dMovimientos` decide cada frame hablar/escuchar/reposo
  (`finHablaS` 0,7 s de margen entre frases; al callar, reposo forzado: los de hablar duran 30-60 s).
  Gestos = el resto de movimientos, en `motor.clips()` (paleta `/animaciones`, «Gesto ▸», `debug_clip`
  por id o etiqueta); las entradas sin archivo que solo ponen una expresión (cyrene) son gestos de
  expresión de `gestoExpresionS` 5 s. **Contrato nuevo `motor.toque(x, y, nivel)`** (escritorio_ui.js
  tras clasificar el clic; el 3D no hace nada). Zonas: `HitAreas` del model3.json por la caja de su
  malla (no `hitTest()` de la librería: guarda por Name y mao las tiene vacías, se pisaban) o, sin
  ellas, el círculo de la cara medida. **Arreglado (venía de la F2)**: la región de clic de shizuku era
  solo la boca (4 cajas): al dibujar en la imagen intermedia el eje Y va al revés y las mallas con
  culling se descartaban; ahora se dibuja sin culling (37 cajas, los clics llegan). Verificado con
  clics reales (`vptr`) en el anidado: el privado (hablar normal/triste por emoción, escuchar,
  saludo al abrir, «Negar» por nombre, 3 clics → molesta → niega), mao (HitAreaHead/Body), shizuku
  («Tap» en el cuerpo), cyrene (gafas de sol 5 s y vuelve), y el 3D sin cambios. Fichas (locales): el
  privado, mao (toques con su grupo sin nombre) y cyrene (nombres en castellano de sus 16 gestos).
- **Emociones nuevas** (2026-11-29, pedido de Esteban: que su modelo privado use todas sus expresiones,
  también las de enamorada, y que salgan según el tema): etiquetas `[AVERGONZADA]` embarrassed,
  `[INDIFERENTE]` unimpressed, `[CONFUNDIDA]` confused, `[EMOCIONADA]` excited (hablando de lo que le
  encanta: los ojos de corazón) y `[ENAMORADA]` love (`chat_sesion.EMOCIONES`,
  `EMOCIONES_VALIDAS` del servidor). En el 3D son mezclas de expresiones VRM
  (`CONFIG.expresiones.emocionCara`); en Live2D, ficha / nombre / cara por parámetros como las demás. Se
  quitó del prompt "Relación de amistad. Cero coqueteo, cero romance." y la regla EMOCIÓN pasó de "Casi
  siempre NO pongas ninguna etiqueta" a "cuando tenga una emoción clara…; en la charla normal, lo técnico y
  los datos, ninguna", con [ENAMORADA] = "te dice algo bonito y, aunque lo niegues, te gusta". Banco
  `bancos/emociones.py` (Groq, 20 frases × 2, `bancos/resultados/2026-11-29_*_emociones_*`):
  | Regla | Con etiqueta | Neutras etiquetadas | Aciertos |
  |---|---|---|---|
  | antes ("casi siempre NO", 4 etiquetas) | 3/40 | 0/12 | 0/28 |
  | 9 etiquetas, "casi siempre NO" | 7/40 | 0/12 | 3/28 |
  | 9 etiquetas, "cuando tenga una emoción clara" | 13/40 | 1/12 | 6/28 |
  | + [ENAMORADA] explicada (**la elegida**) | 11/31 | 1/12 | 6/19 |
  La elegida se paró en el turno 31 por un 429 de Groq (retry-after 752 s: tres bancos seguidos agotan el
  cupo; el siguiente fue con Ollama). Con ella sale enamorada ("eres muy linda" → "…Eres un baka. No digas
  tonterías."); "te quiero" suele ir a avergonzada. Los "aciertos" son contra lo que yo esperaba: muchas
  "otra emoción" le cuadran igual (indiferente ante un halago). Solo medido con Groq; el 4B local puede
  etiquetar distinto.
- **F5b hecha** (2026-11-29): el chat pide gestos con la tool **`hacer_gesto`** (idea de Anime-Agent: su
  catálogo de acciones Live2D genera la tool `play_live2d_action`; aquí reescrita). La página manda
  `gestos_avatar` (`motor.gestosChat()`: los gestos del Live2D, o Saludar/Bailar en el 3D) y el servidor
  arma la tool con esas etiquetas como `enum` (`acciones.spec_gesto()`); `hacer_gesto` manda `{tipo:
  gesto, id}` → `motor.hacerGesto(id)`, y Yoru cuenta el resultado (bucle de herramientas, 2026-12-01). Contrato
  nuevo: `gestosChat()`, `hacerGesto(id)`. Se ofrece con `[herramientas].disparadores_gestos` o una
  palabra de las etiquetas (`acciones.palabras_gesto()`: verbos por su raíz si es de ≥5 letras, "dibuj*";
  sin palabras comunes). `_tool_pertinente` acepta la llamada solo si hay una orden (fija o el verbo de la
  etiqueta), no es para otro ("saluda a mi mamá", "de mi parte") y el gesto elegido es el pedido (raíz de
  una palabra del mensaje en la etiqueta; `_RAIZ_VERBO_GESTO` para asiente→asent...; "haz un gesto" vale
  cualquiera). Banco `bancos/gestos.py` (Ollama local, 13 frases × 2): primero 14/14 bien y 4/12 falsos
  positivos ("saluda a mi mamá de mi parte", "las gafas de sol están carísimas"); con el filtro, 14/14 y
  0/12. De punta a punta en el anidado (Mao): "asiente" con un modelo sin asentir eligió "Mover el
  pincel" → ahora se descarta; "dibuja un corazón" → lo dibuja. `tests/test_gestos.py`. Fichas: nombres
  de los 6 gestos de mao.
- **Botón ✦ en la caja del chat** (2026-11-29, pedido de Esteban): abre la lista de `/animaciones`
  (gestos del Live2D o clips del 3D) con una línea de ayuda arriba (`.pal-ayuda`, `ayudaGestos()` en
  `panel_chat.js`) que explica cómo pedírselos por el chat o la voz; con el 3D solo «salúdame»/«baila».
  Sale en la ventana (burbuja de entrada), la ventana de chat aparte y el historial.
- **F6 hecha** (2026-11-29): elegir 3D o Live2D y el modelo desde todas partes. El servidor devuelve en
  `modelos_lista` los VRM y los Live2D (`yoru/servidor/modelos_live2d.py`: un `.model3.json` por carpeta
  de `models/live2d/`, título de su ficha) con su `motor`. Elegir uno del otro motor manda
  `prefs_set modelo {motor, vrm|live2d}` y la página se recarga con ese motor (ya existía en `ws.js`).
  Menú del clic derecho del escritorio: «Modelo ▸» pasa a **«Avatar ▸»**, agrupado en 3D y Live2D; el de
  la ventana (`menu_ventana.js`) lo gana también. Chat: «Modelo ▾» y `/modelo` agrupados por motor.
  Panel → Avatar: Motor (3D/Live2D) + Modelo 3D + Modelo Live2D (cada motor recuerda el suyo).
  `chat_remoto.js` toma el modelo activo según el motor (antes, siempre el VRM). Verificado en el anidado
  con clics reales: menú 3D → el modelo privado (recarga en Live2D), botón ✦ → «Asentir», panel Live2D → 3D (recarga
  con Lili), selector del chat agrupado; 0 errores.
- **F7 hecha** (2026-11-29, cierre): pasada de humo con la app en el anidado (entorno aislado, audio a
  un sumidero nulo, Eco + un turno IA con el Ollama local), en las cinco combinaciones: Live2D en
  escritorio, fijado y ventana, y 3D en ventana y escritorio. En cada una: boca con la voz (Live2D: 1,8 y
  4,6 s de voz, apertura media 0,39-0,43, cerrada el 4-9 %), emoción `excited` (en Live2D con su
  movimiento de hablar), un gesto a mano y «asiente» por el chat (Live2D lo hace; 3D lo descarta, no
  sabe asentir). Ventana: nubes, burbuja con el botón ✦ y «Avatar ▸» del clic derecho (Live2D → 3D).
  0 errores en todas. **VRAM con Ollama cargado: 3590 de 4096 MiB** (como en las etapas anteriores: el
  avatar no usa la NVIDIA). **Arreglado**: en 3D, «salúdame» por el chat no se veía: la tool corre a
  mitad del turno y el director cancela el saludo si el estado no es idle ("cancelado (estado
  thinking)"); `hacerGesto` del 3D espera a que calle (como mucho 20 s). Pendiente:
  las emociones nuevas solo se midieron con Groq.
- **Distancia en la ventana** (2026-11-29, pedido de Esteban: «se ve muy pequeña; que me la acerque, no
  un zoom de la ventana»): preferencia `avatar.tamanos` ({ruta del modelo: factor 0,5-2}, cada modelo
  la suya). Acercar = perspectiva sobre el suelo del cuadro: a f veces el tamaño, los pies quedan a f
  veces su distancia al horizonte (`CONFIG.escena.horizonte`, {u 0,5, v 0,44}, estimado de las tablas
  del suelo; `piesEscena()`/`tamanoModelo()` en `ws.js`, los usan `encuadreEscenaVentana` del 3D y
  `_l2dEncuadrar`). Contrato nuevo `motor.reencuadrar()`. Clic derecho de la ventana: «Distancia ▸
  Acercar / Alejar / Distancia normal» (±10 %, el menú se queda abierto); panel → Avatar: «Cercanía en
  la ventana». En el escritorio, «Tamaño ▸» del clic derecho cambia `escritorio.tamano` (60-160 %, el
  de siempre). Verificado en el anidado: 70/100/140/200 % con el privado y 100/150/200 % con Lili (al
  200 % se ve de los muslos para arriba), el menú con clics reales (100 → 110 → 120 %), 0 errores.
  **Después** (mismo día, pedido de Esteban: «dos barritas, una para moverla en horizontal y otra para
  acercar»): tarjeta «Lugar y distancia» en la barra de iconos de la ventana (icono de flechas; también
  «Lugar y distancia…» del clic derecho, que sustituye a «Distancia ▸»), con dos barras: **Lugar**
  (`avatar.lugares`, {ruta: u 0,05-0,95}: dónde pisa de izquierda a derecha; `piesEscena()` usa esa u
  tal cual, sin perspectiva) y **Distancia**, ahora hasta **300 %** (`DISTANCIA_MAX`; la cabeza sigue
  cabiendo: el tope de la cabeza queda en 0,44 − 0,055·f de la imagen). Al arrastrar se ve en directo
  (`verEncuadreModelo`, solo la página) y al soltar se guarda (`pedirEncuadreModelo`); «Restablecer» las
  borra. Los límites están en `config.js` (ui_ventana.js se carga antes que ws.js: un `const` de ws.js
  usado al crear la interfaz la rompía). Panel → Avatar: «Lugar en la ventana». Verificado arrastrando
  con el puntero (lugar 12 %, distancia 220 %), 300 % y Restablecer; 0 errores.
  `tests/test_live2d.py` vigila la separación común/motor y el contrato.
- **Banco de pruebas de la F1** (fuera del repo): el Hyprland anidado **deja de dibujar
  cuando su ventana no está a la vista** en la sesión real (la página avisa «sin frames» y
  `grim` se cuelga). Solución: salida headless dentro del anidado y la de ventana apagada:
  `hyprctl output create headless YORUPRUEBA`, `hyprctl eval 'hl.monitor({ output =
  "YORUPRUEBA", mode = "1280x800@60", position = "0x0", scale = 1 })'`, `hyprctl eval
  'hl.monitor({ output = "WAYLAND-1", disabled = true })'`, y capturar con `grim -o
  YORUPRUEBA`. **Nunca capturar un rectángulo de la pantalla real**: ahí puede haber
  cualquier cosa de Esteban (pasó una vez; se borró).

## Motor koro: modelos Live2D sin .moc3 (2026-11-30, rama `feat/voz-megumin`)
Pedido de Esteban: un segundo modelo privado (no nombrarlo en nada versionado, como el otro) que
viene en un `.koro.bin` y «usa un motor propio»: una marioneta por piezas como las de Live2D. Es
el contenido de un moc3 de Cubism 4.2 pasado a JSON + binario, así que el Cubism Core no lo carga.
**`web/avatar/koro.js`** lo hace todo, escrito aquí (ver su cabecera): contenedor (uint32 + JSON
índice + archivos; el binario va "s4d8" = bytes en 4 planos con diferencias de paso 2),
keyforms multilineales (la primera ligadura varía más rápido), warps (bilineal; fuera de la
rejilla, celda virtual hasta 2 celdas y luego la afín de las esquinas), rotaciones (origen por
el padre, ángulo = keyform + `base_angle` + lo que gira el padre en ese punto, escala
acumulada: la de un warp es la de su padre), blend shapes (el `target` de un warp cuenta solo
los warps), glue, física physics3, motion3, expresiones, y dibujo WebGL con alfa premultiplicado
y máscaras por stencil. `Koro.desdePixi()` le pone la cara de un modelo de pixi-live2d-display
y **`motor_live2d.js` lo trata como a cualquier Live2D** (ficha, boca, emociones, movimientos,
toques, región de clic, encuadre). El cargador (`web/rem_avatar.html`) elige la lista `koro`
(pixi + koro.js, sin Cubism Core) si el modelo acaba en `.koro.bin`; preferencias, listado y
chat aceptan la extensión.
- **Convenciones medidas con capturas** (Firefox sin ventana, perfil aparte, banco fuera del
  repo): el espacio raíz va con **Y hacia abajo** (px = origen + unidades × ppu); las UV sin
  invertir; sin `base_angle` las cadenas «colgantes» salían hacia arriba; el signo de la
  corrección de giro, comprobado inclinando el cuerpo al máximo. Tres fallos encontrados así:
  texturas como `ImageBitmap` ignoran `UNPACK_PREMULTIPLY_ALPHA_WEBGL` (bordes blancos, las
  sombras en multiplicar aclaraban: se cargan como `<img>`); el orden de dibujo hay que
  **redondearlo a entero** (con 499,9999 / 500,0001 los empates se rompían y el pelo de atrás
  tapaba el pecho en mitad de un movimiento); y el índice de los blend shapes de warps.
- **Todo lo del archivo se usa** (pedido de Esteban): los 15 grupos de movimientos, las 9
  expresiones, la física, el ajuste del autor (topes de parámetros, velocidad 0,9, `tap_shock`
  = sacudida al tocarla, `drag_follow` = cuánto sigue al arrastre; `internalModel.estimulo`,
  opcional para el motor). Ficha local: reposo `Idle`, hablar `Speaking`, por emoción los
  `Mood:*`, escuchar un movimiento de `Chat`, saludo `Greeting`, y lo que sobra son gestos con
  nombre en castellano. Nuevo para cualquier Live2D: `movimientos.baile` (grupo que repite en
  modo baile) y gestos sin duplicados (un grupo puede repetir un movimiento).
- **Medido**: carga 1,1 s en la app; deformación ~1,8 ms/frame en Node; 10 min simulados
  (cambios de movimiento, foco y tirones de 0,25 s) sin NaN ni piezas fuera del lienzo. En la
  app (anidado, entorno aislado, audio a un sumidero nulo, Eco): ventana y escritorio a 56-60
  fps con 0 errores, boca con la voz (cerrada el 11 % de los frames), gesto, expresión, baile
  y región de clic por píxeles (83 cajas). No probado: clics reales (toques), fijado en la
  esquina y las emociones con el chat de verdad (Eco no pasa la etiqueta).
- **Toques también en la ventana y reacción por modelo** (2026-11-30, pedidos de Esteban): con
  `"clicVentana": true` en la ficha, la ventana reacciona a los clics sobre la silueta
  (`motor.cajasCuerpo()`) con la misma lógica que el escritorio (`reaccionarClicVentana`, en
  `escritorio_ui.js`); la frase sale en una nube (con voz, la pone el audio al sonar). Y
  `"reacciones"` cambia caras y frases por nivel (contrato nuevo: `clicEnVentana()`,
  `reaccionesClic()`; el 3D, `false`/`null`). Los dos modelos privados lo usan; uno «cariñoso
  que disimula» (sonrojo / enamorada, frases `leveCarinosa`/`molestaCarinosa` nuevas en
  `frases_escritorio.json`, asiente; a los 3-4 clics niega nerviosa; a los 5, enojo normal).
  Frases revisadas con `phonemize`: «Hmph»/«Mmh» las deletreaba y un «…» en mitad de la frase
  pega las palabras. Sin probar con clics reales (el Yoru de Esteban estaba abierto).
- `tests/test_koro.py`: un `.koro.bin` de juguete con posiciones calculadas a mano (necesita
  `node`; sin él solo avisa).

## VTubing: el modelo Live2D copia tu cara por la webcam (2026-12-05)

Pedido de Esteban: «usar mis modelos como si yo fuera streamer o VTuber», activado con un botón que
diga **VTubing**. Idea de VTube Studio con el iPhone (gestos tipo ARKit + pose de la cabeza),
escrita desde cero.
- **Dónde corre**: proceso aparte en Python (`yoru/camara/rastreo.py`, lanzado por
  `yoru/servidor/vtubing.py`): OpenCV lee `/dev/videoN` (MJPG 640×480) y el **Face Landmarker de
  MediaPipe 1.3.0** (Apache 2.0, `models/mediapipe/face_landmarker.task`, se descarga solo con
  SHA-256) da 52 gestos y la matriz de la cabeza. Se descartó hacerlo en la página (getUserMedia en
  WebKitGTK necesita permisos y GStreamer, y MediaPipe en WASM dentro de WebKitGTK era una incógnita);
  así, si la cámara o MediaPipe fallan o se cuelgan, Yoru sigue. Lo que imprime MediaPipe (C++) va a
  stderr: el fd 1 se redirige y las líneas JSON salen por una copia del stdout original.
- **Protocolo**: líneas JSON (`listo`, `p` = una pose, `cara`/`sin_cara`, `stats` cada 5 s,
  `aviso`/`error`); órdenes por stdin (`centrar`, `espejo 0|1`); al cerrarse stdin suelta la cámara y
  sale. El servidor manda las poses **solo a las páginas con rol `avatar`** (`_emitir_a_roles`, ~15-30
  por segundo; no cruzan el panel ni el chat) y el estado (`vtubing_estado`: apagado / iniciando /
  buscando / siguiendo / error + mensaje) a todas, también al conectar. El encendido **no se
  guarda**: al arrancar Yoru la cámara siempre está apagada. Preferencias `vtubing`: `espejo` (sí),
  `camara` (0-9).
- **Sentidos, medidos** con la nariz y los ojos en la imagen de Esteban (85 cuadros, correlaciones
  0,98 giro / 0,93 cabeceo / −0,99 ladeo): giro + = gira hacia SU izquierda; cabeceo + = abajo; ladeo
  + = su ojo izquierdo más alto. Los gestos `...Left` de MediaPipe son de SU lado izquierdo (como
  ARKit): verificado con Esteban guiñando el ojo izquierdo → en espejo el avatar cierra el ojo que se
  ve a la izquierda de la pantalla. En Live2D (mao y koro, capturas con poses fijas): ParamAngleX + =
  mira a la derecha de la pantalla, ParamAngleZ + = la cabeza se inclina hacia la derecha de la
  pantalla (`CONFIG.live2d.vtubing.signoZ` = 1).
- **Cálculo** (`a_live2d`, probado en `tests/test_vtubing.py`): ángulos relativos a la pose neutra
  (media de los primeros 12 cuadros con cara, o «Centrar mi cara»), ±30°; ojos por el parpadeo
  relativo al de reposo (hay ojos que en reposo dan 0,2-0,3); los dos ojos juntos salvo un guiño
  (párpados que difieren ≥ 0,3: comparando DESPUÉS de la curva de apertura, una diferencia pequeña
  parecía un guiño); boca = jawOpen ×2,2; forma = sonrisa − comisuras abajo; cejas, mirada. Filtro 1€
  por valor (cuadros irregulares) y, en la página, persecución exponencial a cada frame.
- **En el motor** (`motor_live2d.js`, "VTUBING"): cabeza y cuerpo en **`afterMotionUpdate`** (antes de
  la física: así el pelo acompaña; en `beforeModelUpdate` la física ya está calculada), ojos, mirada,
  cejas y boca en `beforeModelUpdate` antes de la cara de las emociones y de la boca de la voz (si
  habla Yoru, manda la voz). Con un peso que entra en 0,35 s y sale en 0,8 s (sin pose en 0,7 s). Lo
  escrito tras el movimiento queda guardado (`saveParameters`): al soltar, esos parámetros vuelven a
  su valor por defecto. El parpadeo propio y la mirada al cursor se apagan mientras tanto. koro.js
  ganó el mismo evento (`trasMovimiento`) y `defaultValues`. Depuración: `clip vt:ax=20,az=10,ojoL=0`
  = esa pose 6 s sin cámara.
- **Botones**: «VTubing» en la barra de la ventana (punto rojo = cámara encendida; parpadea mientras
  busca), en el clic derecho de la ventana y del escritorio (con «VTubing: centrar mi cara»), y una
  tarjeta en el panel → Avatar (encender/apagar, centrar, espejo, qué cámara). Con el 3D avisa de que
  es solo para Live2D (`motor.rastreoSoportado`).
- **Medido** (webcam USB 2.0 HD de Esteban): a oscuras la cámara alarga la exposición y baja a **7-7,5
  imágenes/s** (`exposure_dynamic_framerate` = 1); forzándola a 30 la imagen queda tan oscura (brillo
  9/255) que MediaPipe no encuentra la cara (0 %), así que no se toca: el estado avisa «Hay poca luz»
  (luz < 35/255 y < 15 imágenes/s). Con la luz encendida: 15 imágenes/s, cara en el 100 %, 11 ms por
  imagen en la CPU (~17 % de un núcleo). Sin VRAM. Verificado en el anidado + entorno aislado: mao en
  ventana y el modelo koro en escritorio con poses fijas (capturas), botón y menús con clics reales,
  la cámara de verdad (encender → buscando → apagar suelta `/dev/video0`), y Esteban delante (giro,
  guiño y boca, como un espejo).
