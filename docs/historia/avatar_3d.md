# Historia: Avatar 3D (VRM): modelo, encuadre, animación procedural, mirada, clips VRMA, catálogo, escena pintada y render

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

## Escena pintada del modo ventana (2026-11-21, rama `feat/escena-ghibli`)
El modo **ventana** cambió entero de aspecto; el escritorio no se tocó. Detalle, decisiones y
mediciones en `NOTAS_SESION.md` ("Escena pintada del modo ventana").
- **Fondo**: el cuarto pintado de `web/fondos/` (`cuarto_noche.jpg`, `cuarto_atardecer.jpg`, **no
  versionados**: sin ellos, fondo plano oscuro). Atardecer de 17 a 19 h, noche el resto, fundido de
  2,5 s; botón de la barra y panel (Apariencia) lo fijan: preferencia `apariencia.escena`
  (`auto|noche|atardecer`, base `config.toml [apariencia]`). Fuera el suelo synthwave (GridHelper,
  niebla, horizonte, `CONFIG.suelo`, `CONFIG.chat`, `fraccionAreaVisible3D`).
- **Encuadre** (`encuadreEscenaVentana`, `web/avatar/escena_ventana.js`): cámara fija con 7° de picado; Yoru
  pisa el punto `CONFIG.escena.pies` de la IMAGEN (u, v con v=0 arriba) y mide `alturaImagen` del
  alto de la imagen (hueso head a pies); el fondo se escala tipo *cover* y la Y del modelo sale por
  secante sobre la proyección real. Sombra de contacto (halo + núcleo por pie) dibujada en el shader
  del fondo, que se apaga al levantar el pie. Parallax del fondo (ratón, o deriva lenta), ≤0,45 %.
- **Luces** por fondo (`CONFIG.escena.luces`): noche = monitores fríos a la izquierda + lámpara
  cálida; atardecer = sol dorado lateral. Se funden con el fondo.
- **Post-procesado** (`apariencia.calidad`, `alta` por defecto): el modelo va a un render target
  (MSAA 4, half float) y un shader compone fondo + sombra + modelo con contorno (alfa engordado),
  líneas interiores (Sobel), tinte de la escena, papel procedural y viñeta. No toca el MToon: vale
  para cualquier VRM. `baja`: fondo + modelo encima, sin render target. **El WebGL va por la iGPU
  Intel**: ninguna de las dos calidades ocupa VRAM de la NVIDIA (medido con el respaldo de Ollama
  forzado: 3580 de 4096 MiB, todo `llama-server`, igual en alta y baja).
- **Interfaz** (`web/avatar/ui_ventana.js`/`.css`): sin panel de la derecha. Barra de iconos arriba a la
  derecha (IA/Eco, modelo, bailar, voz, fondo, historial, borrar; tooltips `data-tip`), burbuja de
  entrada abajo a la derecha (se abre al pulsarla o al teclear cualquier letra; micrófono dentro),
  historial = el panel de chat de siempre flotante (Ctrl+H; cerrado por defecto; se abre solo para
  confirmar `apagar_pc`), y un aviso breve arriba (modelo cargado, modo, micrófono). `crearPanelChat`
  devuelve un control y acepta `opciones.alEnviar`; la ventana mueve su `#chat-inputbar` a la burbuja.
- **Nubes de diálogo**: una por oración, junto a la cabeza (hueso head proyectado; lado con más
  sitio, sin tapar la cara ni el historial), máx. 3, se van 4 s después de su audio (`CONFIG.nubes`).
  Salen **cuando empieza a sonar** su audio: el mensaje WS `audio` lleva ahora `texto` (la oración
  tal como se enseña; `enviar_audio(..., texto)`, la cola de voz admite `(voz, turno, texto)`, y
  `cara.js` avisa a `window.__remNubes` en `playing`/fin). Con la voz apagada salen al llegar el
  texto (separadas 0,7 s); con voz pero sin audio en 4 s tras `chat_done`, también. Nube pequeña
  del usuario junto a la entrada (2 s), nube "…" mientras piensa, y los errores en una nube rosa
  con borde discontinuo junto a la entrada (no junto a la cabeza).

## ⚠ Cambio 2026-11-04: avatar multimodelo y director de animación (leer antes que lo de abajo)
- **Rem (rem.vrm, rem_naenae.vrm) y los 17 clips de `VRMA_MotionPack/` ("Rem anterior") salieron del
  proyecto** (respaldo en `~/Descargas/rem_respaldo/`). Lo que abajo hable de `rem.vrm`, sus visemes vrc.* o
  `Thinking.vrma` es historia.
- Modelos en `models/vrm/` (neru, ls15, lili, noir; créditos en `models/README.md`), solo locales: `*.vrm`/`*.glb`
  en `.gitignore` y rechazados por `hooks/`. Cambio en caliente: botón 👤 / `/modelo` → `prefs_set modelo.vrm` →
  `prefs_actualizadas` → `cambiarModelo()` (desmonta con `VRMUtils.deepDispose`, `uncacheRoot`, invalida por
  `_modeloGen`). `yoru/servidor/modelos_vrm.py` + WS `modelos_get`/`modelos_lista`.
- Autodetección por modelo: VRM 1.0 sin giro de 180° y con la pose procedural espejada (`_espejarHuesos`: x/z del
  cuaternión negados); lipsync por los binds de aa/ih/ou/ee/oh; emociones a apagar al hablar por nombre de morph.
  `CONFIG.modelos` queda solo para overrides.
- Director (`updateDirector`, ideas del documento de Nerumi): ruleta de reposo cada 60–120 s (35 % idle procedural
  —`IDLES_PROCEDURALES`—, 65 % VRMA con grupo raro 20 %), modo baile (`/bailar`, 💃) con bolsas sin repetición
  (súper raro 3 %), saludo al abrir/cambiar de modelo, estado `listening` durante el push-to-talk, puente de pose
  0,5 s entre clips y 0,12 s en la vuelta del bucle (reemplaza `crossFadeTo`). Catálogo v2: `raro`, `expresion`,
  `saludo`, `ajustes.prob*`; `thinking` ya no tiene clip (procedural).
- Emoción del chat: el modelo abre con `[FELIZ]`/`[TRISTE]`/`[ENOJADA]`/`[SORPRENDIDA]` (y desde
  2026-11-29 `[AVERGONZADA]`/`[INDIFERENTE]`/`[CONFUNDIDA]`/`[EMOCIONADA]`/`[ENAMORADA]`; regla EMOCIÓN +
  ejemplos de tono); `chat_sesion._extraer_emocion` la quita antes del chat/voz y el servidor manda `emocion`
  → cara + clip de `porEstado`. Banco de cumplimiento: `bancos/emociones.py` (ver "Emociones nuevas").

## Datos del modelo rem.vrm
Extraído con `herramientas/dump_vrm.py`. `rem.vrm` es **VRM 0.x** (usa `extensions.VRM`, no `VRMC_vrm`).

- **Blend shapes** (`blendShapeMaster.blendShapeGroups`): 18 en total — vocales A/I/U/E/O, `Blink`
  (+ `Blink_L`/`Blink_R` por separado), expresiones `Joy`/`Angry`/`Sorrow`/`Fun`, direcciones de
  mirada `LookUp`/`LookDown`/`LookLeft`/`LookRight`, y `Talk`/`Surprised` con `presetName='unknown'`
  — como no tienen preset estándar, three-vrm los expone por su nombre literal (`Talk`, `Surprised`
  con mayúscula), no por preset.
- **Morph targets** (`meshes[].primitives[].extras.targetNames`): 59 únicos, incluyen el set
  completo de los 15 visemes de VRChat/Oculus (`vrc.v_aa`, `v_ch`, `v_dd`, `v_e`, `v_ff`, `v_ih`,
  `v_kk`, `v_nn`, `v_oh`, `v_ou`, `v_pp`, `v_rr`, `v_sil`, `v_ss`, `v_th`) más
  `vrc.blink_left`/`blink_right` y `vrc.lowerlid_left`/`lowerlid_right`.
- **Huesos humanoides** (`humanoid.humanBones`): 52 mapeados, incluye `leftEye`/`rightEye`, `jaw` y
  los dedos completos de ambas manos. **No incluye `upperChest` ni dedos de los pies.**
- **Spring bones** (`secondaryAnimation`): 7 `boneGroups` (`Robe`, `Skirt`, `FrontHair`, `Hair`,
  `Sidehair`, `Breasts`, y uno sin `comment` con 0 huesos raíz en `bones`) con ~103 cadenas de huesos
  en total (suma de `bones` de los 6 grupos reales), `stiffiness` entre 1,16 y 1,8, `dragForce` entre
  0,22 y 0,27.
  - **`colliderGroups` = 0**: no hay colisionadores configurados. El pelo y la falda van a
    atravesar el cuerpo en vez de rebotar contra él — para arreglarlo hay que añadir
    `colliderGroups` en VRoid Studio o UniVRM antes de exportar.
  - **`gravityPower` = 0 en los 7 grupos**: las cadenas no caen por gravedad, solo reaccionan al
    movimiento del hueso padre (drag/stiffness). Si se quiere que el pelo/ropa cuelgue con peso
    real, hay que subir `gravityPower` en el mismo editor.

## Cómo three.js construye morphTargetDictionary (importante para el lipsync)
Investigado leyendo el bundle real de `three@0.169.0` y su `GLTFLoader`, porque el diagnóstico
inicial de "0 mallas con visemes" tenía una hipótesis que resultó **incorrecta**:

- **`PropertyBinding.sanitizeNodeName()` NO interviene en `morphTargetDictionary`.** Esa función
  (`t.replace(/\s/g,"_").replace(/[\[\].:\/]/g,"")`) se usa para nombres de *tracks* de animación,
  no para construir el diccionario de morph targets. De hecho, si interviniera, el punto de
  `vrc.v_aa` se **eliminaría** (`"vrcv_aa"`), no se reemplazaría por `_` (`"vrc_v_aa"`) — el propio
  regex es `[\[\].:\/]`, que quita el carácter en vez de sustituirlo.
- **`GLTFLoader` usa los nombres crudos de `extras.targetNames` tal cual**, sin sanitizar:
  `mesh.morphTargetDictionary[targetNames[i]] = i`. Si el modelo trae `"vrc.v_aa"` en el glTF, la
  clave en el diccionario es literalmente `"vrc.v_aa"`.
- **La causa real y más probable de que el diccionario no aparezca**: `GLTFLoader` solo construye
  `morphTargetDictionary` si `mesh.morphTargetInfluences.length === extras.targetNames.length`
  *para ese primitive específico*. Si algún primitive de la malla tiene una cantidad de morph
  attributes distinta a los 59 de `targetNames` (común cuando el exportador reparte los morphs de
  forma desigual entre primitives de un mismo mesh con varios materiales), el diccionario **no se
  crea en absoluto** para ese primitive — sin importar los nombres — y GLTFLoader tira
  `console.warn("THREE.GLTFLoader: Invalid extras.targetNames length. Ignoring names.")`, que hasta
  ahora nadie estaba mirando.
- `VRMUtils.removeUnnecessaryJoints` (el único util de VRMUtils que se llama en `web/rem_avatar.html`)
  solo rebindea el `Skeleton` de los `SkinnedMesh` — no toca geometría ni `morphTargetDictionary`.
  Se descartó como causa.

`localizarMallaFacial()` en `web/rem_avatar.html` ahora hace dos cosas para que esto no se vuelva a
redescubrir a ciegas: (1) loguea el nombre de cada malla y todas sus claves de
`morphTargetDictionary` tal como llegan, sin asumir formato; (2) para mallas SIN diccionario pero
con `geometry.morphAttributes.position` no vacío, loguea explícitamente el mismatch de longitud
como sospechoso. La comparación contra `VISEME_NAMES` es normalizada (minúsculas + solo
alfanumérico) como defensa adicional, pero según lo de arriba probablemente no haga falta —
`vrc.v_aa` debería llegar tal cual.

**Confirmado en vivo — ninguna de las dos hipótesis de arriba era la causa.** El navegador real
reporta 72 mallas con `morphTargetDictionary` construido y 0 con mismatch de longitud, pero ninguna
con claves `vrc.*`: los nombres reales son genéricos tipo `Bodybaked_NN` (numéricos). El mecanismo
exacto por el que three-vrm termina asignando esos nombres en vez de los de `extras.targetNames`
sigue sin confirmarse (no es `GLTFLoader`, que ya probamos que usa los nombres crudos tal cual) —
pero para el lipsync no importa, porque hay un camino mejor que no depende del nombre en absoluto:

- El archivo tiene **un solo mesh** (`Body.baked`, índice 0) con **72 primitives**, uno por grupo de
  material. Confirmado con Python directo sobre el JSON crudo del glTF (sin depender del navegador):
  las 72 primitives comparten **exactamente la misma lista de 59 `targetNames`, en el mismo orden**.
  Eso significa que un **índice** de morph target es válido universalmente en las 72 — no hace falta
  el nombre para nada, ni siquiera el que asigna three-vrm en runtime.
- Los `binds` de `blendShapeMaster.blendShapeGroups` en VRM 0.x apuntan a `{mesh: <índice en
  gltf.meshes[]>, index: <índice de morph target>}` directo — por eso `expressionManager` resuelve
  bien sin pasar por el nombre. `bind.mesh` **no** es un índice de `gltf.nodes[]` (fue el primer error
  al investigar esto): con un solo mesh en el archivo, `bind.mesh` es siempre `0`.
- Tabla de índices de los 15 visemes VRChat/Oculus, extraída de `extras.targetNames` de la
  primitive 0 (representativa de las 72): `vrc.v_aa`=4, `v_ch`=5, `v_dd`=6, `v_e`=7, `v_ff`=8,
  `v_ih`=9, `v_kk`=10, `v_nn`=11, `v_oh`=12, `v_ou`=13, `v_pp`=14, `v_rr`=15, `v_sil`=16, `v_ss`=17,
  `v_th`=18. También `vrc.blink_left`=0, `vrc.blink_right`=1.
- **Hallazgo colateral, afecta al último fallback (`expressionManager`, 5 visemes VRM)**: los
  `blendShapeGroups` A/I/U/E/O del modelo **no** corresponden 1:1 a `aa/ih/ou/ee/oh`. Confirmado con
  los binds crudos: `A`→`vrc.v_aa` (bien), `E`→`vrc.v_e` (bien), `O`→`vrc.v_oh` (bien), pero
  **`I`→`vrc.v_ff`** (el bind apunta a la fricativa F, no a una forma de "i") y **`U` no tiene ningún
  bind** (lista vacía — seleccionar el preset "ou" no mueve nada). Esto es una imperfección de cómo
  se exportó/riggeó el modelo original, no un bug de este proyecto — pero significa que si algún día
  `_viaLipsync` cae hasta ese último fallback (`FONEMA_A_VISEME_VRM` en `lipsync.py`, vía
  `expressionManager`), reproduce mal los fonemas "i" y "u" en este modelo específico. Con la vía por
  índice implementada más abajo, ese fallback ya no se usa para `rem.vrm`.
- **Implementado**: `web/rem_avatar.html` aplica `mesh.morphTargetInfluences[índice]` directo con la
  tabla de arriba (`VISEME_INDEX`), en vez de `morphTargetDictionary[nombre]` — evita tanto el
  problema del nombre como el de los binds A/I/U/E/O incompletos del modelo. `localizarMallaFacial()`
  registra en `_visemeMeshesPorIndice` **todas** las mallas con `morphTargetInfluences.length > 18`
  (las 72 primitives de `Body.baked` en este modelo) y `setViseme()` escribe en todas ellas a la vez
  — escribir en una sola movería la cara a trozos, porque three.js las carga como 72 `Mesh`
  independientes que comparten geometría pero no el array de influences.
  - Tres vías con prioridad `indice > nombre > expressionManager` (`_viaLipsync`), decidida una vez
    al cargar el modelo. La vía "nombre" (`morphTargetDictionary`) y la de `expressionManager` (5
    visemes estándar de VRM) quedan como fallback para si algún día se carga un modelo distinto sin
    estos morphs vrc.\* por índice.
  - Orden crítico igual que antes: la vía por índice/nombre escribe **después** de `vrm.update(dt)`
    (expressionManager no las toca, así que no hay pisado); la vía `expressionManager` escribe
    **antes**, porque `vrm.update()` es lo que consume `setValue()` y aplica los morphs reales.
  - `updateExpressions()` suprime el peso de la expresión `surprised` mientras hay audio de lipsync
    activo (`_audioSource` truthy): sus binds incluyen los morphs **25, 38 y 41** (fuera del rango
    4-18 de los visemes, pero igual gestos de boca) que si no competirían visualmente con el viseme
    activo. `Talk` bindea el morph **19** (también boca) pero nunca se llama desde ningún lado del
    código — no hizo falta suprimirla aparte.
- **`lookUp`/`lookDown`/`lookLeft`/`lookRight` tampoco tienen binds** (mismo problema que la
  expresión `ou`/`U` de arriba: listas vacías, seleccionar esos presets no mueve nada) — la mirada
  por expresiones (`expressionManager`) no funciona en este modelo, para ninguna dirección. La forma
  real de implementar mirada acá es `vrm.lookAt` operando sobre los huesos `leftEye`/`rightEye` (ver
  "Huesos humanoides" arriba, sí existen y están mapeados), no sobre blend shapes.

## Encuadre del avatar: anclas normalizadas, no world units fijas
`recalcularEncuadre()` deriva `camera.position.z` para que el modelo ocupe `CONFIG.pet.alturaPantalla`
del alto de pantalla, y `vrm.scene.position.y` para que su centro caiga en `CONFIG.pet.anchorY`
(fracción 0=arriba..1=abajo). La cámara mira siempre a `(0,0,0)`; todo el trabajo de encuadre lo hace
la posición del modelo, no la cámara. `CONFIG.pet.anchorX`/`walkLeft`/`walkRight` son fracciones de
pantalla (0=izq..1=der) — `worldX(n)` las convierte a coordenadas de mundo recién al escribir
`vrm.scene.position.x`, así que sobreviven a un resize sin que Rem salte de lugar. Se llama en la
carga del VRM y en cada `resize`.

**La altura del modelo se mide con huesos, no con `Box3`.** El primer intento usaba
`new THREE.Box3().setFromObject(vrm.scene)`, que para un VRM con `SkinnedMesh` da la caja de la
geometría **sin aplicar el skinning** — el shader deforma los vértices en la GPU, no en los datos de
`geometry.attributes.position` en CPU, así que `Box3` mide aproximadamente la mitad de la altura real
(medido en este modelo, cifras exactas confirmadas en vivo: Box3 = 0,801u vs. huesos = 1,623u — el
diagnóstico original con cifras aproximadas, 0,80u/1,55u, quedó confirmado por una medición real
posterior). La fórmula de encuadre en sí es correcta
para *cualquier* altura que se le pase (normaliza a `alturaPantalla`/`anchorY` por construcción) — el
bug no estaba ahí, sino en que `Box3` alimentaba un dato de altura equivocado: la cámara terminaba
demasiado cerca para el tamaño *real* renderizado (más grande que el medido), así que la cabeza se
salía del cuadro aunque los números de `recalcularEncuadre()` parecieran consistentes.

La medición real: `vrm.humanoid.getRawBoneNode('head'|'leftFoot'|'rightFoot')` +
`getWorldPosition()`, altura = `head.y - min(leftFoot.y, rightFoot.y)`, con **+18%** extra arriba
para cubrir pelo/adornos que no tienen hueso propio. Se hace con `getRawBoneNode` (huesos reales ya
posados), no el proxy normalizado. Y se hace **un frame después** de la carga (flag
`_medirHuesosPendiente`, consumido en `animate()` tras el primer `vrm.update(dt)`), no en el mismo
frame del `gltf.load()` callback, porque recién ahí el esqueleto refleja la pose real (antes puede
seguir en un estado intermedio del importador). La medición inicial por `Box3` se conserva como
placeholder para el primer frame o dos, y ambas cifras (Box3 y huesos) quedan logueadas para comparar.

## Suelo de cuadrícula synthwave y fin de la caminata
> **Histórico (2026-11-21)**: el suelo synthwave se quitó; ver "Escena pintada del modo ventana".
`crearSueloSynthwave()` arma un `THREE.GridHelper` (líneas cian,
`CONFIG.suelo.colorLinea`) más una `THREE.Line` de horizonte aparte, más brillante
(`colorHorizonte`) y con `fog: false` (no se apaga con la distancia — es la marca de "hasta acá se
ve", tiene que quedar siempre legible). La perspectiva hacia el horizonte la da `THREE.Fog`
(`nieblaCerca`/`nieblaLejos`), no geometría extra — nada de reflejos ni post-procesado, la GPU de
esta máquina ya anda justa (ver la calibración de `num_gpu` más arriba). `posicionarSuelo()` alinea
el suelo con los pies de Rem (`_modeloPositionY + (_modeloCentroLocal - _modeloAlturaLocal / 2)`),
llamado desde `recalcularEncuadre()` cada vez que cambia la medición.

**Bug encontrado en vivo, no obvio**: la línea de horizonte no aparecía en pantalla, sin ningún error
en consola. Causa: `camera.far` estaba en `20` (valor pensado solo para el overlay sin suelo), pero
la línea de horizonte queda a `camera.position.z + CONFIG.suelo.tamano/2` de la cámara — con los
valores por defecto, ~27 unidades — **más allá del plano de recorte lejano**, así que WebGL la
descartaba en silencio antes de llegar a rasterizar nada. Subido a `far=45`. Verificado en vivo con
captura de pantalla: sin el fix, cuadrícula visible pero sin horizonte; con el fix, línea de
horizonte cian claramente visible en el punto de fuga.

**Caminata eliminada por completo**: `tickPet()`, `updateWalking()`, `charDir`, `walkBlend`,
`walkPhase`, `petEstado`, `petTimer` y los anclajes `walkLeft`/`walkRight` — Rem queda fija en su
sitio (`CONFIG.pet.anchorX`, ya no un `charX` mutable). Esto simplificó bastante
`recalcularEncuadre()`, que ya no necesita decidir si colapsar un rango de caminata además de la
posición de reposo.

## Animación natural con ruido Perlin, en vez de sumas de senos
`getStatePose()` — las poses de brazos/cabeza/torso de cada estado emocional eran productos de
`Math.sin()` a distintas frecuencias, que técnicamente **siguen siendo periódicas** aunque no lo
parezca a simple vista, y el ojo detecta esa periodicidad en pocos segundos (se lee como robot, no
como alguien vivo). Reemplazado por ruido Perlin 1D embebido (`noise1D()`, tabla de permutación
clásica de Ken Perlin, sin dependencias externas — la misma técnica que "flow noise" para animación
idle procedural): cada canal (`hX`/`hY`/`hZ`/`bZ`/`ruZ`/`luZ`/`ruX`/`luX`) es
`noise1D(t * frecuencia + fase)`, con una fase fija propia por canal (`ruido(fase, freq, t)`) para
que no se muevan todos en sincronía. La respiración (`bX`, y ahora también pecho/hombros
directamente en `animate()`) se dejó con un seno limpio a propósito — la respiración real SÍ es
rítmica, eso no era lo que hacía ver a Rem como un robot.

- **Respiración en pecho y hombros**: `chestB.rotation.x` (ya existía) más `leftShoulder`/
  `rightShoulder.rotation.z` (nuevo), todos del mismo `Math.sin(t * 0.8)` — los hombros solo suben
  en la inhalación (`Math.max(0, ...)`), no oscilan simétricos, para que se lea como una elevación
  real. Confirmado en vivo que este modelo trae los huesos `leftShoulder`/`rightShoulder` mapeados
  (log `[VRM] lookAt... leftShoulder/rightShoulder: true true`).
- **Traslado de peso** (`updateTrasladoPeso()`): reemplaza el bob/rock que aportaba la caminata
  eliminada — sin esto, una cadera perfectamente inmóvil se ve tan artificial como una cabeza que no
  se mueve nunca. Ruido a frecuencia muy baja (`freq=0.05`, período ~20s) a propósito: un traslado de
  peso real es lento y ocasional, no un tic constante.
- **Micro-saccades** (`updateSaccades()`): distinto del drift de cabeza que ya existía
  (`updateLook()`) — los ojos saltan cada 0,5-2s a un punto nuevo dentro de un cono chico, con
  duración de salto de 20-40ms (usando el mismo `_fade()` del ruido para el suavizado del salto, no
  un tirón lineal). Vía `vrm.lookAt.yaw`/`.pitch` (grados), que `vrm.update()` aplica a los huesos
  `leftEye`/`rightEye` a través del applier que three-vrm arma solo al cargar el modelo — confirmado
  en vivo que `vrm.lookAt` existe en este VRM (mismo log de arriba). En estado `thinking` el cono de
  saccades se centra en el mismo punto arriba-a-un-lado que ya mira la cabeza, no en el centro, para
  que el ojo no se pierda del gesto.
- **Gesticulación al hablar con ruido**: el caso `talking` de `getStatePose()` ya no usa
  `Math.sin()` para los brazos — cada brazo tiene su propio canal de ruido con amplitud generosa,
  para que se lea como alguien hablando con las manos, no como un metrónomo.
- **Pose de `thinking` distinta a propósito**: mirada arriba a un lado (cabeza vía `updateLook()` Y
  ahora también los ojos vía el sesgo del cono de saccades), mano derecha elevada cerca de la cara
  (`ruZ: -1.05`), y el multiplicador de velocidad más bajo de todos los estados (`SPEEDS.thinking =
  0.5`) — ya existía en germen antes de este cambio, se conservó y se reforzó con las dos capas de
  mirada coincidiendo en el mismo punto.
- `angry` pasó de `sign(Math.sin())*Math.sin()` (brusco pero igual de periódico, con un período largo
  que lo disimulaba a corto plazo) a ruido de frecuencia alta — mismo carácter entrecortado a la
  vista, sin el patrón exacto repitiéndose.

**Verificado en vivo**: los 7 estados (`idle/talking/thinking/happy/sad/angry/surprised`) probados en
secuencia vía WebSocket, sin ningún error nuevo en `rem_chat.log` más allá de los crashes conocidos
del Network Process de WebKit (ver "Crash interno del Network Process de WebKit" más arriba, no relacionados).

## Brazos, manos y pose procedural de cuerpo
Los brazos estaban en gran parte estáticos (antebrazo con valores fijos que nunca cambiaban, brazos
pegados al cuerpo, dedos sin usar — "señal de muñeco"). Se les dio acople al cuerpo, curvatura de
dedos, gesticulación al hablar, y se agregó una animación de reposo puntual (giro de 360°). Todo en
`web/rem_avatar.html`, sin tocar Python.

- **Antebrazos**: pasaron de `rla.rotation.x = -0.15` fijo a una flexión base
  (`CONFIG.brazos.codoFlexionBase`) más deriva de ruido Perlin, con `spr.rlX`/`spr.llX` (nuevos
  canales de `Spring`) suavizando el objetivo. También reciben la mitad del acople al cuerpo que el
  upperArm (ver más abajo), para que el antebrazo no se quede rígido mientras el brazo entero se
  inclina.
- **Separación del cuerpo**: `ruZ`/`luZ` en reposo pasaron de ±1,28 (pegados) a
  `CONFIG.brazos.separacion` (±1,20 por defecto), con `CONFIG.brazos.balanceoDelante` sumado al
  `rotation.x` del upperArm para que cuelguen hacia delante en vez de planos contra el costado.
- **Hombros**: `leftShoulder`/`rightShoulder` (mapeados pero sin usar hasta ahora) suben/bajan con la
  fase de respiración y se inclinan con `pesoRock` (el valor de traslado de peso que ahora devuelve
  `updateTrasladoPeso()`, antes no devolvía nada).
- **Acople brazo-cuerpo**: en vez de ruido independiente, el objetivo de `rotation.x` de cada
  upperArm suma `acopleCuerpo = spr.bX.v * CONFIG.brazos.acopleRespiracion + spr.bZ.v *
  CONFIG.brazos.acopleInclinacion` — los valores ya amortiguados (`.v`, la velocidad/posición actual
  del spring del torso, no el objetivo crudo) del spring de respiración/inclinación del torso. Como
  los brazos tienen su propio spring encima, el resultado es un retardo compuesto (el spring del
  torso ya atrasa la respiración real, y el del brazo atrasa aún más ese valor) sin necesidad de un
  sistema de lag aparte — es lo que hace que, cuando el cuerpo se inclina, los brazos se lean
  "yendo detrás" en vez de moverse a la vez.
- **Dedos**: las 30 cadenas de falange (28 realmente presentes en este modelo — el pulgar solo tiene
  Proximal/Distal, sin Intermediate, confirmado en vivo: `28/30 mapeados — faltan:
  leftThumbIntermediate, rightThumbIntermediate`) tenían rotación en 0 siempre. `aplicarCurvaturaDedos()`
  aplica una curvatura de reposo decreciente hacia la punta (`CONFIG.dedos.curlProximal >
  curlIntermedio > curlDistal`) sobre `rotation.z`, con el pulgar ligeramente opuesto
  (`curlPulgar` + un `rotation.y` fijo) y una deriva de ruido muy lenta (`derivaFreq = 0.025`) para
  que no se vean congelados. **Verificado en vivo con captura ampliada de ambas manos**: la
  curvatura se ve natural (dedos plegados hacia la palma, no un abanico ni una torsión rara) — el eje
  (`rotation.z`) y el signo espejado (`signo = left?-1:1`) confirmados correctos a simple vista, no
  quedó como una suposición sin probar.
  **Corregido el 2026-12-13: ese signo estaba al revés.** Medido en los 5 modelos (VRM 0 y 1): con
  los brazos en T, la raíz del pulgar queda 14-19 mm por debajo de los nudillos y las uñas se ven
  desde arriba (palma hacia abajo), y con `left?-1:1` la punta del dedo medio subía 28-38 mm: los
  dedos se doblaban hacia el dorso (de lejos pasaba por una mano relajada; de cerca, al hacer los
  videos, se veía rota). Ahora `signo = left?1:-1` (en la convención 0.x de antes del espejo) y la
  punta baja; el `rotation.y` del pulgar conserva su valor (`signo * 0.25`). Para comprobarlo hay
  que mirar con la cámara pegada a la mano, no la ventana entera.
- **Gesticulación al hablar**: el caso `talking` de `getStatePose()` combina dos señales para la
  amplitud del gesto (`gestoAmp`, 0..1): un envolvente de ruido con `Math.max(0, ruido(...))` (da
  pausas reales de arranca/para, no oscilación continua) y `_hablaEnergia` (una señal nueva, suavizada
  con `lerp(..., dt*8)` hacia `_jawApertura*1.3` mientras hay audio sonando — reusa la apertura de
  mandíbula que ya alimenta el lipsync como proxy barato de "energía del habla", sin agregar ningún
  análisis de audio nuevo). Las dos se combinan (`clamp(envolvente*gestoRuidoAmp +
  _hablaEnergia*gestoHablaAmp, 0, 1)`) en vez de elegir una sola, así que el gesto tiene both un
  arranque/parada visible y responde a si Rem está realmente vocalizando fuerte en ese instante.
- **Pose de `thinking`**: reescrita para que el brazo acompañe la idea de "mano hacia la cara" — codo
  flexionado fuerte (`rlX: -0.95`), upperArm elevado (`ruX: 0.35`) y rotado hacia el centro
  (`ruZ: -0.85`, notablemente menos separado que el reposo normal).
- **Giro de bailarina — ELIMINADO**. `updateGiroBailarina()` (giro de 360° codificado a mano sobre
  `vrm.scene.rotation.y` + poses de pierna/cabeza/brazos) se quitó junto con `CONFIG.giro`,
  `easeInOutCubic`, `_sortearIntervaloGiro`, `_anguloFrontalMasCercano` y las variables `_giro*`. Lo
  reemplaza el clip `VRMA_05.vrma` (girar) dentro del repertorio de gestos de reposo — ver
  "Animación de cuerpo con clips VRMA" más abajo. Los bullets de abajo de esta sección
  (respiración en pecho/hombros, traslado de peso, saccades, dedos, brazos acoplados) **siguen
  vigentes**: son la capa procedural que corre cuando no hay clip, y las partes de respiración/
  mirada que se aplican SIEMPRE encima del mixer.

**Bug encontrado y corregido durante la implementación**: el bloque de antebrazos en `animate()`
usaba `ts` (la variable de tiempo escalada por emoción, que solo existe como local dentro de
`getStatePose(t)`) en vez de `t` (tiempo bruto, la única variable de tiempo real en el scope de
`animate()`) — `ReferenceError: Can't find variable: ts` en cada frame, capturado en `rem_chat.log`
antes de arreglarse. `t` es suficiente para una deriva sutil de codo, no hacía falta el escalado por
emoción ahí.

**Rangos de valores** (todo en `CONFIG`, sin tocar el resto del código):

| Bloque | Clave | Controla |
|---|---|---|
| `brazos` | `separacion` (1.20) | Ángulo de reposo de `ruZ`/`luZ` — más alto separa más los brazos del cuerpo |
| | `balanceoDelante` (0.14) | Inclinación hacia delante del upperArm en reposo |
| | `codoFlexionBase` (-0.30) | Flexión de codo en reposo — más negativo, brazo más doblado |
| | `codoDerivaAmp` (0.05) | Amplitud de la deriva de ruido del codo |
| | `acopleRespiracion` (0.35) | Cuánto de la respiración del torso se filtra al balanceo del brazo |
| | `acopleInclinacion` (0.25) | Cuánto del traslado de peso del torso se filtra al brazo |
| | `gestoRuidoAmp` (1.6) | Cuánto empuja el envolvente de ruido la amplitud del gesto al hablar |
| | `gestoHablaAmp` (0.5) | Cuánto empuja la energía real del habla (apertura de mandíbula) |
| `dedos` | `curlProximal` (0.55) | Curvatura de la falange proximal (la más cercana a la mano) |
| | `curlIntermedio` (0.42) | Curvatura de la falange intermedia |
| | `curlDistal` (0.28) | Curvatura de la falange distal (la punta) |
| | `curlPulgar` (0.32) | Curvatura del pulgar (solo tiene proximal/distal en este modelo) |
| | `derivaAmp` (0.05) | Amplitud de la micro-variación lenta de los dedos |
| | `derivaFreq` (0.025) | Frecuencia de esa deriva — más bajo, más lenta |

(El bloque `CONFIG.giro` ya no existe — lo reemplazó `CONFIG.animaciones`, ver "Animación de cuerpo
con clips VRMA" más abajo.)

## Encuadre 3D consciente del panel de chat
> **Histórico (2026-11-21)**: sin panel que compensar; la ventana usa `encuadreEscenaVentana` (ver "Escena pintada del modo ventana").
El panel de chat ocupa la mitad derecha de la ventana, así que Rem hay que centrarla en la mitad
IZQUIERDA (el área 3D visible), no en el canvas completo.

**`fraccionAreaVisible3D()`** devuelve qué fracción del CANVAS COMPLETO ocupa el área 3D visible:
`1 - CONFIG.chat.anchoFrac`. `worldX(n)` en sí no cambió — sigue midiendo en fracciones del canvas
completo, a propósito: `camera.aspect` tiene que seguir atado al tamaño REAL del render, o la imagen
se distorsiona. Lo que cambió es qué se le pasa: `recalcularEncuadre()` hace
`worldX(CONFIG.pet.anchorX * fraccionAreaVisible3D())` — `CONFIG.pet.anchorX` es una fracción DEL
ÁREA VISIBLE (0=su borde izquierdo, 1=justo donde empieza el panel), y vale `0.5` (centrada en su
área).

**`CONFIG.chat.anchoFrac` es la única fuente de verdad para el ancho del panel** — la lee tanto
`fraccionAreaVisible3D()` (encuadre) como `crearPanelChat()`, que fija el custom property CSS
`--chat-panel-width` (`${CONFIG.chat.anchoFrac * 100}%`) ANTES de crear el `<div>` del panel. El
CSS del `<head>` usa `width: var(--chat-panel-width, 50%)` — el `50%` es solo el valor de respaldo
por si el custom property no llegara a fijarse (no debería notarse nunca, se fija sincrónicamente
muy temprano en el mismo `<script type="module">`). Antes el 50% estaba hardcodeado en dos lugares
(el CSS y, implícitamente, en cualquier cálculo de encuadre que lo asumiera) — ahora un cambio a
`CONFIG.chat.anchoFrac` mueve los dos a la vez, no pueden desincronizarse.

**`CONFIG.pet.alturaPantalla`** (el modelo ocupa esta fracción del alto visible) vale `0.65`. Junto
con `anchorX` eran valores por modo (`CONFIG.modos.{overlay,ventana}`) cuando existía el overlay;
al eliminarlo quedaron aplanados en `CONFIG.pet` directo.

**Verificado en vivo**: captura de pantalla con la ventana real mostró a Rem centrada
horizontalmente en la mitad izquierda (ya no pegada al borde) y notablemente más grande que antes
— y el log de `[Encuadre]` confirmó la aritmética exacta (`anchoVisible=1.077`, `anchorX=0.5` →
`position.x=-0.269`, que es `(0.5*0.5 - 0.5) * 1.077`, coincide byte a byte con lo calculado a
mano).

## Mirada a cámara, con saccades y "apartar la mirada" superpuestos
Antes las saccades (`updateSaccades()`) eran todo el control de los ojos: saltos aleatorios
alrededor de un centro FIJO en `(0,0)` grados (o un offset fijo en `thinking`) — nunca miraba
realmente a la cámara/usuario, solo alrededor de un punto arbitrario.

**API real de `VRMLookAt` (three-vrm), confirmada leyendo el bundle fuente** (no documentación de
memoria — se bajó `@pixiv/three-vrm@2.1.3` de esm.sh y se inspeccionó la clase minificada): el
método público `lookAt(posiciónMundo)` calcula `_yaw`/`_pitch` (grados) para mirar exactamente a esa
posición desde la orientación ACTUAL de la cabeza — es lo mismo que el auto-tracking interno usaría
si `target`/`autoUpdate` estuvieran en su modo automático (`update(dt)`: `if (target && autoUpdate)
this.lookAt(target.getWorldPosition())`). Como este proyecto ya escribía `vrm.lookAt.yaw`/`.pitch` a
mano cada frame (para las saccades), la solución fue llamar a `vrm.lookAt.lookAt(camera.
getWorldPosition())` directo, en vez de depender del auto-tracking — con `target=camera` fijado
solo como documentación viva (nadie más lo lee) y `autoUpdate=false` a propósito: si quedara en
`true` (el default), `vrm.update()` volvería a llamar a `lookAt()` por su cuenta DESPUÉS de que este
código ya escribió el valor final (saccades + apartar-la-mirada incluidos), pisándolo.

**Se recalcula cada frame, no una vez** — importante porque la orientación de la cabeza cambia todo
el tiempo (el drift de `updateLook()`, y durante un clip VRMA el mixer posa cabeza/cuerpo entero):
`vrm.lookAt.lookAt()` usa la matriz de mundo ACTUAL del hueso `head` en el momento en que se llama,
así que los ojos compensan solos cualquier movimiento de cabeza sin que este código sepa nada de
`updateLook()`/del clip activo. Se llama antes de que `headB.rotation` se escriba con el
valor de ESTE frame (mismo punto donde ya vivía `updateSaccades()`) — un frame de atraso en la base
de la mirada, igual de imperceptible que otros casos ya documentados de esta clase en el archivo
(p.ej. `_jawApertura`).

**Tres capas, de la más lenta a la más rápida**:
1. **Base**: sigue a la cámara (`vrm.lookAt.lookAt()` × `CONFIG.mirada.intensidadSeguimiento`,
   1.0 = mirada directa). En `thinking` la base es fija arriba-a-un-lado (`yaw=-10, pitch=8`, el
   mismo punto de siempre) — Rem está pensando, no mirando al usuario.
2. **Apartar la mirada** (`_miradaFase`: `'siguiendo' ↔ 'apartando'`, mismo patrón de máquina de
   estados que `updateGiroBailarina()`): cada `apartarIntervaloMinS`-`apartarIntervaloMaxS`
   segundos (nunca en `thinking`, que ya tiene su propio desvío), se suma un offset aleatorio
   (`apartarAmpYaw`/`apartarAmpPitch`) con envolvente entra-sostiene-sale (`_envolventeApartar()`,
   con `_fade()` en las rampas) — mirar fijo sin parpadear tampoco es natural.
3. **Saccades**: como antes (saltos rápidos de 20-40ms cada 0,5-2s), pero ahora RELATIVOS a la base
   de las capas 1+2 en vez de a un centro fijo — se separaron `_saccadeYaw/_saccadePitch` (el
   desvío actual) de `_saccadeYawObjetivo/_saccadePitchObjetivo` (el objetivo del salto en curso),
   y `vrm.lookAt.yaw/pitch` se escribe SIEMPRE (`base + saccade`), no solo mientras hay un salto en
   curso — a diferencia de la versión vieja (centro fijo, no hacía falta reescribir entre saltos),
   la base ahora se mueve todo el tiempo.

**`CONFIG.mirada`**: `intensidadSeguimiento` (0..1, cuánto gira hacia la cámara) y
`apartarIntervaloMinS/MaxS`/`apartarAmpYaw/Pitch`/`apartarEntradaS/SostenS/SalidaS` (frecuencia,
amplitud y timing de apartar la mirada) — pedidos explícitamente en CONFIG para poder afinarse.

**Verificado en vivo**: con `apartarIntervaloMinS/MaxS` bajados temporalmente a 2-3s (revertidos a
4/9 después) y logs de transición agregados, se vieron varios ciclos completos
(`[Mirada] apartando (yaw=..., pitch=...)` → `[Mirada] de vuelta a cámara, próximo apartado en
~Ns`) sin errores, con capturas de pantalla confirmando que el mecanismo corre sin romper nada del
resto de la animación (respiración, brazos, dedos, giro).

## Mirada a cámara, segunda pasada: la cámara no estaba alineada con Rem
La mirada a cámara (ver más arriba) seguía sin verse directa. La causa no estaba en `vrm.lookAt`
sino en el encuadre: en modo ventana Rem está desplazada del centro de la ventana (`posX`, para
dejarle sitio al panel de chat), pero `camera.position.x` se quedaba siempre en 0. El vector
cámara→Rem tenía entonces una componente en X — la cámara la veía en tres cuartos, no de frente —
y los ojos tenían que girar para compensar ESE ángulo estructural además de cualquier seguimiento
real, compitiendo con un rango de giro bastante angosto (ver el punto siguiente).

**Cámara alineada con Rem en X, más `setViewOffset()` para no perder el encuadre.**
`recalcularEncuadre()` ahora hace `camera.position.x = posX` y `camera.lookAt(posX, 0, 0)` (mismo
`posX` que ya se usa para `vrm.scene.position.x`) — el vector cámara→Rem queda puramente `-Z`,
vista frontal de verdad. Como el punto que mira la cámara siempre proyecta al centro de la imagen,
esto por sí solo centraría a Rem en el medio del CANVAS COMPLETO (debajo del panel) — se corrige con
`camera.setViewOffset(window.innerWidth, window.innerHeight, offsetX, 0, window.innerWidth,
window.innerHeight)`, con `offsetX = (0.5 - fracXCanvas) * window.innerWidth`: un corrimiento de
"lente descentrado" (el mismo truco que un objetivo tilt-shift o un corrimiento de cámara de
arquitectura) que reencuadra la imagen ya renderizada sin volver a rotar la cámara (rotar la
reintroduciría el ángulo que se acaba de eliminar).

**El punto de fuga de la cuadrícula se repositiona con la cámara.** `posicionarSuelo()` ahora
también centra el grid/horizonte en `posX` (antes solo ajustaba la Y) — el punto de fuga lo
determina el eje óptico REAL de la cámara (`camera.position.x`, no dónde termina apareciendo Rem en
pantalla tras el `setViewOffset`), así que centrar el suelo en `posX` pone el punto de fuga
exactamente detrás de Rem en vez de en el `x=0` fijo de antes (que ya no significaba nada
particular). Verificado en vivo con captura: las líneas de la cuadrícula convergen justo bajo sus
pies, más coherente que antes.

**Límites reales de `lookAt` en este modelo — investigado, no solo sospechado.** Se bajó
`@pixiv/three-vrm@2.1.3` de esm.sh y se leyó el parser VRM 0.x (`_v0ImportDegreeMap`) para confirmar
qué hace exactamente con `firstPerson.lookAt{Horizontal,Vertical}{Inner,Outer,Down,Up}` de
`rem.vrm` (inspeccionado también con `herramientas/dump_vrm.py` sobre el glTF crudo): las cuatro curvas son
`[0,0,0,1,1,1,1,0]` — la única curva que three-vrm soporta para VRM 0.x, que resulta ser
**exactamente lineal** (ambas tangentes de Hermite en los extremos igualan la pendiente de la
secante, así que la curva de Bezier se reduce a una recta) — con `xRange=90, yRange=10` en las
cuatro. Eso da `map(e) = 10 * clamp(e/90, 0, 1)`: el ojo real gira **exactamente 1/9 de lo que se le
pide**, hasta un tope de 10° en cualquier dirección. Confirma la sospecha del reporte: las saccades
(±14°/±8° de pedido) y el apartar-la-mirada (±26°/±14°) ya venían recortados a apenas 1-3° reales
de giro de ojo, independientemente del problema de la cámara — los dos problemas se sumaban.
`[VRM] rangos de lookAt` (nuevo log al cargar el modelo, lee `vrm.lookAt.applier.rangeMap*` en vivo
— no hace falta volver a correr `herramientas/dump_vrm.py` para redescubrir esto si el modelo cambia) y
`[Mirada] pedido yaw/pitch` (nuevo log cada 2s desde `updateSaccades()`) dejan esto verificable sin
salir del navegador. No se retocaron las amplitudes de saccades/apartar — quedó reportado para que
se ajusten a mano si hace falta, mismo criterio que "mostrame los rangos para afinarlos yo después".

**La cabeza (y el cuello) ahora acompañan la mirada.** Antes solo los ojos seguían a la cámara — una
persona real también gira un poco la cabeza. `updateSaccades()` calcula `_cabezaMiradaYaw/Pitch`,
una versión CON RETARDO (`lerp` a `CONFIG.mirada.cabezaVelocidad` por segundo — más lento que la
respuesta instantánea de los ojos, que se escriben sin demora arriba en la misma función: los ojos
llegan primero, la cabeza detrás) de la mirada final (base de cámara + saccade + apartar, ya
combinadas). `animate()` sólo la aplica fuera de `'thinking'` (que ya tiene su propio desvío de
cabeza fijo vía `updateLook()`, apuntando al mismo punto que usa `_miradaBase()` para los ojos —
sumar los dos hubiera duplicado el giro) y la suma a `tHX`/`tHY`, escalada por
`CONFIG.mirada.cabezaFraccion` (empieza en 0,3, pedido explícito). **El cuello ya se repartía
automáticamente**: `neckB.rotation.{x,y,z}` ya leía una fracción (0,30-0,38) del MISMO spring
resuelto que usa `headB` — sumar la mirada a `tHX/tHY` (el objetivo del spring, antes de resolverlo)
hace que la nueva contribución se reparta entre cabeza y cuello sin código nuevo específico para
eso.

**Verificado en vivo, numéricamente, no solo a ojo**: log temporal de `headB.rotation.y`/
`neckB.rotation.y`/`_cabezaMiradaYaw` cada 0,3s durante un apartado real (con
`apartarIntervaloMinS/MaxS` bajados temporalmente a 2-3s, revertidos después). Con
`[Mirada] apartando (yaw=-25.5, ...)`, se vio `_cabezaMiradaYaw` moverse de +2,5° a -19,5° con
retardo visible frente al salto instantáneo de los ojos, `head.rotation.y` seguir la MISMA
dirección (negativa) proporcionalmente (~un tercio de `_cabezaMiradaYaw`, coincide con
`cabezaFraccion=0.3` más el retardo propio del spring), y `neck.rotation.y` seguir a `head.rotation.y`
en la proporción 0,30 ya existente — confirma signo y magnitud correctos, no una suposición sin
probar. Capturas de pantalla del encuadre completo confirmaron además que Rem sigue apareciendo en
la mitad izquierda (no debajo del panel) y con una mirada visiblemente más directa a cámara que
antes de esta pasada.

## Animación de cuerpo con clips VRMA

Las poses de cuerpo por estado (ruido Perlin) y el "giro de bailarina" a mano se reemplazaron por
clips `.vrma` reales (formato [VRM Animation](https://vrm.dev/en/vrma/)) reproducidos con
`THREE.AnimationMixer`. Motivo: las poses codificadas a mano no daban la calidad necesaria (el giro
levantaba la rodilla hacia atrás en vez de elevar el pie; `thinking` se veía mal). Todo el cambio
está en `web/rem_avatar.html` — no se tocó Python.

### Estructura de `Animaciones/`

```
Animaciones/
├── README.md         (de dónde sale cada conjunto + licencias)
├── catalogo.json     (versionado: QUÉ clips hay — ver "Catálogo de animaciones")
├── VRMA_MotionPack/  (los 17 de antes: tk256ailab + pack oficial VRoid — categoría "Rem anterior")
└── nerumi/           (172 clips de Nerumi, por categoría: dance/ idle/ greetings/ actions/sit|lying/ ...)
```

Los `.vrma` están en `.gitignore` (mismo criterio que `rmvpe.pt`/`rem.vrm`); `catalogo.json` no. Si
un clip falta o no parsea, el avatar cae a la animación procedural con un aviso (`[Anim] "<id>" no
disponible: … — se mantiene la animación procedural`), sin romperse, y ese clip sale de la paleta y
del repertorio por el resto de la sesión (`_clipsFallidos`).

### Librería: `@pixiv/three-vrm-animation@2.1.3` (solo el loader plugin)

- Versión emparejada con `@pixiv/three-vrm@2.1.3` (mismo `three-vrm-core`). Comparten el three
  0.164.1, no el 0.169.0 de la página — ver "Sin internet: módulos JS vendorizados". Subir todo a `@3` rompería la integración fina con internals de v2 (`expr._binds`,
  `vrm.lookAt.applier.rangeMap*`).
- Se usa **solo `VRMAnimationLoaderPlugin`** (registrado en el mismo `GLTFLoader` que carga
  `/rem.vrm` — es inerte para un `.vrm`). Hace el parseo + retargetizado real de rotaciones (rig
  origen → rig del modelo).
- **NO se usa `createVRMAnimationClip`**: ese además arma pistas de expresión/mirada y auto-crea un
  `VRMLookAtQuaternionProxy` en la escena. En su lugar `clipDeVrma(va)` arma el `THREE.AnimationClip`
  a mano (replica la parte *humanoid* de `createVRMAnimationHumanoidTracks` v2.1.3) con el `THREE`
  de la página — el mismo que el mixer, sin costura de versiones nueva.
- **Gotcha `specVersion`**: los 9 `.vrma` de `tk256ailab` no traen
  `extensions.VRMC_vrm_animation.specVersion`, y `VRMAnimationLoaderPlugin@2.1.3` aborta el parseo
  sin él (v3.1+ lo tolera). `normalizarVrma(url)` parchea una **copia en memoria** (inyecta
  `specVersion:"1.0"`, re-empaqueta el glb, devuelve un blob URL) antes de dársela a `GLTFLoader`
  — el archivo en disco no se toca, sin paso manual. El pack VRoid ya lo trae: para esos devuelve
  la URL original.

### Regla dura: los clips SOLO mueven huesos de cuerpo

- `clipDeVrma()` excluye `leftEye`/`rightEye`/`jaw` (`_EXCLUIR_HUESOS_CLIP`) y **nunca** crea pistas
  de expresión ni de mirada (usa solo `va.humanoidTracks`).
- **Respiración, parpadeo, saccades, mirada a cámara y jaw se aplican SIEMPRE encima del mixer,
  también durante un clip.** Los ojos van por `vrm.lookAt` (`updateSaccades()`, incondicional); el
  parpadeo/expresión por `expressionManager` (`updateBlink()`/`updateExpressions()`, incondicional);
  el jaw por el hueso crudo en `aplicarVisemesPostUpdate()` (después de `vrm.update()`). La
  respiración (`aplicarRespiracionEncima`) y el seguimiento de cabeza (`aplicarCabezaSigueMiradaEncima`,
  contenido, salvo en `thinking`) se suman (`+=`) tras `mixer.update()`, escalados por `_clipPeso`
  para no doblar el aporte procedural en la transición.
- **La cara es independiente del cuerpo**: `updateExpressions()` maneja la expresión facial por
  `estado`. Por eso "volver a lo procedural manteniendo la emoción" sale gratis — al terminar un
  clip `unaVez` o vencer el `duracionS` de un `bucle`, `volverAProcedural()` devuelve el cuerpo a lo
  procedural y la cara conserva la emoción sola mientras `estado` siga activo (nunca se deja el
  cuerpo plantado en el frame final).

### La mezcla (`actualizarAnimacionClips` en `animate()`)

`vrm.update(dt)` copia los huesos normalizados a los crudos. El mixer y el código procedural
escriben huesos normalizados **antes** de `vrm.update()` — el mixer es un escritor más, aguas
arriba.

- `_clipPeso` (0 = procedural puro, 1 = clip puro) rampa a `dt / crossfadeS` por frame.
- `_clipPeso === 0`: solo `aplicarCuerpoProcedural(t, dt)` (el bloque de pose por estado + springs,
  extraído tal cual de `animate()`; `getStatePose()` y sus 7 casos se conservan).
- `_clipPeso === 1`: solo `_mixer.update(dt)` + respiración/cabeza encima.
- en transición (`0 < _clipPeso < 1`): corren **ambos** — se posa lo procedural, se hace snapshot
  del `.quaternion` de cada hueso (`_huesosNorm`), `_mixer.update()` escribe la pose del clip, y por
  hueso `quaternion.slerpQuaternions(qProc, qClip, _clipPeso)` (+ lerp de `hips.position`).
- clip → clip: `_accionActual.crossFadeTo(nueva, crossfadeS)` nativo del mixer; `_clipPeso` se
  queda en 1.
- Al llegar `_clipPeso` a 0: `_mixer.stopAllAction()` + `vrm.humanoid.resetNormalizedPose()` (deja
  en reposo piernas/`hips.position` que el clip movió y lo procedural no toca).

### Catálogo, precarga y caché

**Qué clips hay sale de `Animaciones/catalogo.json`** (ver "Catálogo de animaciones"), no de
`CONFIG`: `CONFIG.animaciones` guarda solo el comportamiento del motor (fundidos, `cacheMax`,
`baileMinS`, mezcla de la pose base). El intervalo de reposo y los minutos de enfriamiento salen de
`catalogo.json` → `ajustes`, pisables por el panel (`ajusteAnim()`); qué clips están activos, los
pesos y el estado → clip también pueden venir del panel (`_prefsAnim`, ver "Preferencias del panel
de control"). `cargarCatalogo()` lo baja al arrancar (no en
overlay) con `cache: 'no-cache'`; sin catálogo no hay clips y todo sigue procedural. Los clips se
identifican por su ruta relativa a `Animaciones/` (`nerumi/dance/Dance11-spooky.vrma`).

- **Precarga solo de los fijos** (`precargarClipsFijos()`: los de `porEstado` y la pose base, hoy 6):
  con 189 clips (58 MB) no se puede precargar todo (la página ya gasta ~40 % de un núcleo). El resto se
  carga la primera vez que se usa.
- **Caché LRU** (`obtenerClip()`, `_podarCacheClips()`): hasta `cacheMax` (20) clips parseados, sin
  contar los fijos ni los fallos; al pasarse se desaloja el usado hace más tiempo (con
  `mixer.uncacheClip`), salvo el que suena y el que se desvanece. `_clipCargando` evita cargar dos veces
  el mismo clip si se pide mientras ya está en vuelo.
- **Paleta `/animaciones`**: todos los clips usables (activos o no — pedirlo a mano es explícito),
  agrupados por categoría (`orden`) con una cabecera por grupo (`.pal-grupo`, no seleccionable);
  filtra también por el nombre del grupo ("/animaciones bailes").
- **`giraCuerpo` y `fundidoEntradaS` salen del catálogo, medidos**. Un clip con `fundidoEntradaS`
  (empieza con los brazos arriba) entra con ese fundido (0,8 s) en vez de `fadeIn`, y su crossfade
  clip→clip es al menos ese.

### Estado → clip y gestos de reposo

**`porEstado` del catálogo** (`{clips, modo, duracionS?, enfriamiento?}`):

| estado | clip(s) | modo |
|---|---|---|
| `thinking` | `VRMA_MotionPack/Thinking.vrma` | `bucle` (sin tope — dura lo que dure thinking) |
| `sad` | `Idle38_Cry` | `unaVez`, con enfriamiento |
| `angry` | `Idle26_Shout` | `unaVez`, con enfriamiento |
| `surprised` | `Idle68_Surprise` | `unaVez` |
| `happy` | `Idle74_Cheer` / `Idle65_ThumbsUp` | `unaVez`; al azar sin repetir el último (con dos, alterna) |
| `talking` | — | sin clip (procedural) |
| `idle` | — | sin clip: **procedural** (ver "Clip de POSE BASE de idle" abajo) |

- `modo: 'bucle'` = `LoopRepeat`; `duracionS` opcional = tras N s de controlar el cuerpo hace
  crossfade a procedural (la cara sigue). `modo: 'unaVez'` = `LoopOnce` + `clampWhenFinished`; al
  terminar hace crossfade a procedural **siempre**.
- **Enfriamiento** (`_elegirClipDeEstado()`): un clip de un estado con `enfriamiento` que se reprodujo
  por estado hace menos de `enfriamientoMin` minutos (5, de `ajustes`; el panel lo pisa) no vuelve a salir: ese
  estado solo pone la cara (`[Anim] sad: clip en enfriamiento ... — solo la cara`). Solo cuentan los
  disparos por estado, no los de la paleta.
- `sincronizarClipConEstado()` se llama en el `estado !== prevEstado` de `animate()`. Guarda de
  carrera: `_tokenClip` invalida cargas async pendientes si el estado cambió mientras el `.vrma`
  cargaba.

**Clip de POSE BASE de idle** (`CONFIG.animaciones.idle`) — **DESACTIVADO (`archivo: null`)**. El
mecanismo sigue existiendo entero; lo que se apagó es su uso. La pose de reposo es el **idle
procedural**, con los brazos en `CONFIG.brazos.*` (`separacion` 1,20 rad, `codoFlexionBase` -0,30).

**Por qué se apagó: `Relax.vrma` producía una T-pose casi permanente.** Se midió el ángulo Z del
`upperArm` sobre las pistas crudas del `.vrma` (ya con el espejo VRM0 que aplica `clipDeVrma()`;
el reposo procedural es ±68,8°):

| t | leftUpperArm | rightUpperArm |
|---|---|---|
| 0,0s | **+69,7°** | **−60,0°** (= reposo procedural) |
| 0,9s | +12,0° | −8,4° |
| 1,8s | −17,1° | +7,0° (= horizontal) |
| 3,9s | −18,5° | +1,5° |

El clip arranca con los brazos abajo y en ~1,2s los sube a la horizontal, donde se queda el **83-85%
de su ciclo de 3,93s** — y corría en `modo: 'bucle'` mezclado al 0,8 sobre los brazos
(`mezclaBrazos`), o sea reposo real = 0,8 × T-pose, para siempre.

**No era un bug del mixer ni del orden de la mezcla** (se descartaron las dos hipótesis obvias): los
gestos sí corrían `LoopOnce` y sí volvían a la base (`[Anim] idle base:` en el log tras cada uno), y
`actualizarAnimacionClips()` **compone** correctamente (procedural → snapshot de `.quaternion` →
`_mixer.update()` → `slerp(qProc, qClip, peso)` → `vrm.update()`), no sobrescribe. Era el contenido
del clip.

Si se quiere recuperar la pose de manos/brazos de un clip sin la T-pose, el camino es
`modo: 'poseFija'` (congela el frame 0, que sí tiene los brazos abajo), no `modo: 'bucle'`. **Antes
de habilitar cualquier `.vrma` como pose base, medirle el ángulo del `upperArm` a lo largo de todo el
clip, no solo mirar su primer frame.**

Cuando está activo, no es un gesto ni un clip de estado — es **la base**: cede a cualquier gesto/clip
de estado con crossfade (`reproducirClip`/`sincronizarClipConEstado`) y se vuelve a él al terminar
(`volverABaseIdle()`, llamada desde `_alTerminarClip` para gestos). Config:
- `archivo: null` → procedural puro (**el valor actual**). Un `.vrma` → pose base.
- `modo: 'bucle'` → el clip corre en loop, con `timeScale` variable (`velMin`–`velMax`,
  `_actualizarVelIdle()`) para romper la periodicidad de un ciclo corto (~4s). `modo: 'poseFija'` →
  solo el primer frame, congelado (`timeScale = 0`, no `paused` — sigue entrando en la mezcla) —
  arregla la pose sin aportar movimiento.
- `mezclaBrazos` (0..1): **del clip solo se toman los brazos** (`_HUESOS_BRAZO_IDLE`: hombro/
  upperArm/lowerArm/mano). El resto del cuerpo queda 100% procedural — los brazos rectos son el
  problema real, el resto ya se ve bien. En `actualizarAnimacionClips()`, rama `idleBrazos`
  (`_accionActual._esIdle && _clipPeso >= 0.999`): `slerp(qProcedural, qClip, mezclaBrazos)` solo en
  esos huesos, `copy(qProcedural)` en el resto. No se llama `aplicarRespiracionEncima`/
  `aplicarCabezaSigueMiradaEncima` (lo procedural ya las puso, sería doble).
- `ampProcedural`: multiplica el ruido Perlin de `getStatePose('idle')` mientras el clip de idle
  domina la mezcla (`_idleAmpMult`) — >1 rompe más el patrón del bucle.
- Los gestos de reposo SÍ se disparan sobre el clip de idle (crossfade idle → gesto → idle) —
  `updateGestos()` ya no bloquea por `_clipPesoObjetivo === 1`, solo por clip de estado / audio /
  no-idle.

**Gestos de reposo** (`_elegirGesto()`): solo en `estado === 'idle'` && `!_audioActivo` && sin clip
de estado, cada `intervaloReposo` (4–9 s, de `ajustes`) tras terminar el anterior. El repertorio es el catálogo:
clips usables y **activos** (`clipActivo()`: preferencia del panel por clip, si no categoría activa +
`activoPorDefecto`), dentro de su franja `horas`. Se sortea **primero la categoría** por su peso
(`pesoCategoria()`: idle 4, dance 1) y **después el clip** dentro de ella por el suyo — así el
reparto es la proporción de las categorías, no depende de cuántos clips tenga cada una (medido sobre
20 000 sorteos con el catálogo real: idle 79,5 %, dance 20,5 %, 0 repeticiones seguidas). No se
repite el último gesto mientras quede otro candidato.

**Bailes cortos** (`_opcionesGesto()`): 11 bailes de Nerumi son unidades de bucle de menos de 4 s
(`doodle` 0,33 s, `ankha` 1 s...). Un baile más corto que `baileMinS` (8 s, la mediana) se repite en
`bucle` con tope = ciclos completos hasta llegar (`brooklinbloodpop` 8 × 1,03 s, `doodle` 25 × 0,33 s,
verificado en vivo), así el corte cae en frontera de ciclo. Igual para el disparo manual.

**Ritmo real = intervalo + duración del clip.** Los dos números a tocar son `intervaloReposo` y los
pesos (de categoría en el catálogo/panel, de clip en el catálogo).

**`debug_clip` — disparar un clip por nombre bajo demanda** (para grabar video sin esperar al
sorteo). `window.dispararClipDebug(nombre)` en `web/rem_avatar.html` lo corre como si fuera un gesto de
reposo (vuelta al reposo con crossfade; un baile corto se repite hasta `baileMinS`); acepta el id
del catálogo o el nombre de archivo con o sin `.vrma` (`resolverClip()`: `VRMA_05`, `Dance11-spooky`),
cualquier clip del catálogo aunque no esté activo. Se llega por
WebSocket (`{tipo: "debug_clip", nombre: "VRMA_05"}`) desde `bench_chat.py` (comando `clip <nombre>`,
en los dos modos) o desde la consola del inspector remoto. Si no está en el catálogo o no carga,
avisa en consola y no dispara nada. Se comporta como cualquier gesto: si entra audio o cambia el estado, se interrumpe
con crossfade (la voz manda).
- Guarda de carrera: usa `_tokenClip` igual que `updateGestos()`, y en la rama de token obsoleto
  **libera `_gestoActivo`**. Sin eso, un `.vrma` grande (VRMA_03 son 1,3 MB) pisado por otro pedido
  mientras cargaba dejaba `_gestoActivo` en `true` sin dueño y **los gestos de reposo no volvían a
  dispararse nunca**. Reproducido a propósito (dos `debug_clip` en paralelo, el lento perdiendo el
  token) y verificado que los gestos espontáneos siguen después.

**Interrupción (la voz manda)**: si llega audio o cambia el estado a mitad de un gesto o clip,
`updateGestos()`/`sincronizarClipConEstado()` disparan `volverAProcedural()` o un `crossFadeTo` al
clip que toque — siempre con crossfade, nunca corte.

### Cómo añadir un clip nuevo

1. Dejar el `.vrma` en `Animaciones/` (en la subcarpeta de su categoría).
2. `venv/bin/python herramientas/catalogo_animaciones.py`: lo mide y lo agrega al catálogo con etiqueta del nombre
   de archivo, origen `desconocido` y `activoPorDefecto` según la política (categoría activa y sin
   avisos que lo descalifiquen). **Completar a mano** en `catalogo.json` la `etiqueta` y el `origen`.
   `giraCuerpo` y el fundido salen medidos, no hay que adivinarlos.
3. Si tiene que salir por un estado, agregarlo a `porEstado`; como pose base, a `poseBase.archivo`
   (antes, mirar `medido.brazoIzq/brazoDer` en todo el clip — la lección de `Relax.vrma`).
4. Nada más: la página relee el catálogo al cargarse. Si el `.vrma` no trae `specVersion`,
   `normalizarVrma()` lo parchea en memoria.

### Presupuesto de VRAM del render (`CONFIG.render`)

`pixelRatioMax` (1.0) y `resolucionMaxPx` (~1,6 Mpx) topan el framebuffer del WebGL; `aplicarTamanoRender()`
(arranque + resize) baja el `devicePixelRatio` efectivo y deja que el canvas se reescale por CSS.
**El WebGL va por la iGPU Intel, no por la NVIDIA ni por software** (corregido 2026-11-06, ver
"Renderer WebGL: iGPU Intel"): estas mitigaciones bajan el trabajo de la iGPU y de la página, pero
**no liberan VRAM para el LLM**, que no comparten — el `num_gpu` de
`config.toml` no depende de esto (24/28 se limitaban por el pico de VRAM de RVC en la conversión, no
por la ventana; RVC ya no existe — ver "Voz de Yoru (Piper)").

Los clips **no tocan expresiones ni mirada**: si un `.vrma` nuevo trae pistas de expresión/mirada,
`clipDeVrma()` las ignora (usa solo `humanoidTracks`), y si anima `leftEye`/`rightEye`/`jaw` esos
huesos se excluyen. No hay que hacer nada especial para eso.

## Soporte multimodelo del avatar

El código de `web/rem_avatar.html` ya no asume un modelo VRM concreto — soporta `rem.vrm` (raíz del
proyecto) y `models/rem_naenae.vrm` (ver `models/README.md` para su origen/licencia), y agregar
uno nuevo no toca lógica, solo `CONFIG.modelos`.

**Cómo se elige el modelo**: `config.toml` → `[avatar].modelo` (por defecto
`"models/rem_naenae.vrm"`; `"rem.vrm"` sigue disponible como alternativa, ninguno de los dos se
borra). `config.leer_modelo_avatar()` lo lee; `rem_avatar_server.url_avatar(modo)` es el ÚNICO
punto que arma la URL de la página con `?modelo=...` — lo usan tanto `rem_chat.py` como
`bench_chat.py` (`_abrir_navegador()`/`URL_AVATAR`), así que no hay dos lugares leyendo
`config.toml` por separado. En `web/rem_avatar.html`, `MODELO_ACTIVO` sale de
`new URLSearchParams(location.search).get('modelo')` (default `"rem.vrm"` si falta el param —
abrir la página a mano sin query sigue funcionando) y `PERFIL_MODELO = CONFIG.modelos[MODELO_ACTIVO]`
cae a `CONFIG.modelos['rem.vrm']` con un warning si el valor no tiene perfil (typo en config.toml).

**Qué declara cada entrada de `CONFIG.modelos`**:
- `lipsync.visemas`: por cada uno de los 15 visemes canónicos que manda `lipsync.py`
  (`timeline[].viseme`, formato `"vrc.v_*"` — es una convención interna del proyecto, no un nombre
  que se asuma presente en ningún VRM), la lista de `{morph, peso}` a la(s) que contribuye. `morph`
  es la CLAVE real que hay que buscar en `morphTargetDictionary` de este archivo en particular (ver
  más abajo por qué eso casi nunca es el nombre "bonito" del glTF). Una lista vacía (`[]`) es a
  propósito "sin morph" (boca cerrada de verdad, más barato que escribir peso 0 cada frame) — no es
  lo mismo que un nombre no encontrado, que queda logueado como advertencia.
- `expresionesSuprimirHabla`: qué claves de `EXPR_PROFILES`/`_exprMap` (`happy`/`sad`/`angry`/
  `surprised`) bindean morphs de boca en ESTE modelo y hay que apagar mientras `_audioActivo`, para
  que no compitan con los visemes. rem.vrm solo necesita `['surprised']`; el modelo nuevo necesita
  las 4, porque sus `Fcl_ALL_*` son shapes de "cara completa" (cejas+ojos+boca en un solo morph
  esculpido, convención VRoid), a diferencia de rem.vrm donde solo "Surprised" tocaba la boca.

**Cómo agregar un modelo nuevo**: cargarlo una vez con un perfil vacío (`lipsync: {visemas: {}}`),
mirar el log `[Lipsync][diag] claves únicas en los N diccionarios` (te da el vocabulario real de
claves que existen) y `[Diag] expresión "aa"/"ih"/... — N bind(s): -> malla(s)=[...] morph_index=N`
(los binds de VRM0 apuntan a `{mesh, index}` directo, sin pasar por nombre — son la fuente más
confiable para saber qué índice es cada vocal, igual que se hizo para los dos modelos actuales).
Con eso arriba, completar `lipsync.visemas` con esas claves. Revisar también qué expresiones
bindean morfos de boca (mismo log `[Diag] expresión ...`) para `expresionesSuprimirHabla`.

### `morphTargetDictionary` degenera a claves numéricas — confirmado en los DOS modelos

Ver "Cómo three.js construye morphTargetDictionary" más arriba: se creía un problema específico de
cómo se exportó `rem.vrm` (targets sin nombre real). Se confirmó agregando `models/rem_naenae.vrm`
—un archivo cuyo glTF crudo SÍ nombra sus targets (`extras.targetNames` trae literalmente
`"Face.M_F00_000_00_Fcl_MTH_A"`, etc., confirmado con `herramientas/dump_vrm.py`)— que en runtime
`morphTargetDictionary` **igual** degenera a claves `"0".."40"` en STRING. Es decir: no es un
problema de cómo se exportó cada archivo, es un efecto del pipeline de carga (`GLTFLoader` +
`VRMLoaderPlugin@2` + `VRMUtils.removeUnnecessaryJoints`) en esta versión de three-vrm. La
"resolución por nombre" en `localizarMallaFacial()`/`CONFIG.modelos[...].lipsync.visemas` sigue
siendo válida — busca esa clave (sea "4" o "Fcl_MTH_A") en `morphTargetDictionary` real y nunca
escribe a ciegas en un índice — pero la clave que hay que declarar casi siempre termina siendo el
número de posición, no el nombre "bonito" del glTF.

### Pendiente: resolver morphs por el nombre REAL, no por la posición degenerada

Lo de arriba funciona (probado en los dos modelos) pero es frágil: si el orden de
`geometry.morphAttributes.position` cambiara entre versiones del loader, las claves numéricas
declaradas en `CONFIG.modelos` quedarían apuntando a otra cosa sin que nada avise (los índices
existen igual, solo que a un morph distinto). La resolución robusta de verdad es leer
`extras.targetNames` del **JSON crudo del glTF** (`gltf.parser.json.meshes[i].primitives[j].extras
.targetNames`, disponible en el callback de `loader.load()` vía `gltf.parser`) al cargar el modelo,
en vez de depender de `morphTargetDictionary` reconstruido por three.js — así `CONFIG.modelos[...]
.lipsync.visemas` podría declarar el nombre real ("Fcl_MTH_A") siempre, y el código correlacionaría
ese nombre con la posición real leyendo el glTF directo, sin pasar por la degeneración. No
implementado todavía — los índices numéricos hardcodeados por modelo (confirmados en vivo, no
adivinados) son la solución pragmática actual.

## Bug de encuadre: medición por huesos contaminada por el offset provisorio

`recalcularEncuadre()` se llama DOS veces al cargar un modelo: una con la medición provisoria por
`Box3` (antes de posar nada), y otra un frame después con la medición real por huesos
(`medirAlturaHuesos()`, ver "Encuadre del avatar" más arriba). El bug: `medirAlturaHuesos()` leía
`head`/`leftFoot`/`rightFoot` con `getWorldPosition()` — posiciones de MUNDO — pero para ese
momento `vrm.scene.position.y` YA tenía el offset Y de la primera pasada (Box3). `altura` (una
RESTA, `head.y - pie.y`) cancelaba ese offset sola y salía bien, pero `centro` (un PROMEDIO,
`(tope+pie)/2`) NO lo cancelaba — quedaba contaminado con el offset Y de la pasada anterior
completo. `recalcularEncuadre()` trataba ese `centro` contaminado como si fuera local, así que el
resultado final del `position.y` quedaba desplazado exactamente por ese offset previo.

Con `rem.vrm` el offset de la primera pasada era chico (~0,46u, porque `Box3` mide un poco más de
la mitad de la altura real por el problema de skinning ya documentado) y el error pasaba
inadvertido — se veía "bien" a simple vista aunque no estuviera perfecto. Con
`models/rem_naenae.vrm` el offset de la primera pasada resultó mucho más grande (~0,93u, porque acá
`Box3` YA mide casi bien, así que el "salto" entre pasadas es mayor) y el error sacaba la cabeza
completamente del cuadro — así se detectó.

**Arreglo**: `medirAlturaHuesos()` pone `vrm.scene.position.y = 0` (y
`updateMatrixWorld(true)`) antes de leer las posiciones de mundo, y restaura el valor previo
después — mide en un sistema sin el offset contaminante, sea cual sea. Verificado en vivo con los
dos modelos: `rem.vrm` pasó de `position.y=-0,571` a `-1,032` (mejor encuadrada, más margen arriba)
y `models/rem_naenae.vrm` de `-0,043` (cabeza fuera de cuadro) a `-0,977` (cuerpo completo visible),
coincidiendo ambos con el cálculo teórico hecho a mano para descartar que fuera casualidad.

## Renderer WebGL: iGPU Intel (no software, no NVIDIA) — medido 2026-11-06

CLAUDE.md decía "WebGL por software" porque `WebKitWebProcess` no salía en
`nvidia-smi --query-compute-apps` — pero esa consulta solo lista procesos de **cómputo** (CUDA),
nunca los gráficos: no podía verlo aunque usara la NVIDIA. No hubo ninguna decisión detrás
(`yoru/escritorio/webview_comun.py` pide `HardwareAccelerationPolicy.ALWAYS`). Medido con la app en modo escritorio
(Hyprland anidado): el `WebKitWebProcess` tiene abierto `/dev/dri/renderD128`, que es la Intel
(`/sys/class/drm/renderD128` → driver `i915`; la NVIDIA es `renderD129`) y ningún `/dev/nvidia*`.
Carga las librerías EGL/GL de NVIDIA y Mesa (`libgallium`), pero dibuja en la Intel. La tabla
completa de `nvidia-smi` (que sí lista procesos gráficos, tipo `G`) solo muestra `llama-server`:
**VRAM de la NVIDIA del avatar = 0**. **CPU del `WebKitWebProcess` con el avatar en reposo: ~42 % de
un núcleo** (JS, animación, física del pelo, composición). `WEBGL_debug_renderer_info` no sirve para
esto: WebKit devuelve un valor fijo (`"Apple GPU"`). No se probó dibujar en la NVIDIA: le quitaría
VRAM a Ollama (3,5 de 4 GB). Bajar los fps mientras Whisper transcribe (20-30 fps) no acelera
Whisper (A/B 2026-11-06: 1,70-1,79 s en los tres casos), así que esa CPU no es lo que lo frena.

## Catálogo de animaciones (`Animaciones/catalogo.json`)

Fuente de verdad de los 189 clips del avatar: 172 de `Animaciones/nerumi/` (sacados de Nerumi) y los
17 de `VRMA_MotionPack/` (categoría **Rem anterior**). Versionado (`!Animaciones/catalogo.json` en
`.gitignore`); los `.vrma` no. Uso y licencias: `Animaciones/README.md`.

**Estructura**: `categorias` (etiqueta, `activa`, `peso`, `orden`, `nota`), `porEstado` (estado →
`{clips: [...], modo, enfriamiento?}`), `poseBase`, `ajustes` (`intervaloReposo`, `enfriamientoMin`:
los defaults que el panel pisa) y `clips` (clave = ruta relativa a
`Animaciones/`). Cada clip: `etiqueta` (español), `categoria`, `origen` (`autor`, `pack`, `url`,
`licencia`, `fuente`, `sha256Verificado` si sale de un `provenance.json`), `peso`, `horas`, `nota`,
`activoPorDefecto`, y lo medido: `giraCuerpo`, `fundidoEntradaS`, `avisos`, `medido`, `sha256`.

**`herramientas/catalogo_animaciones.py`** mide con cinemática directa propia (numpy, sin three.js): duración, giro
de la cadera (yaw desenrollado), desplazamiento horizontal, inclinación del torso y, **para cada
brazo, el ángulo con el "abajo" del torso a lo largo de todo el clip** (0° colgando, 90° en cruz)
— la lección de `Relax.vrma`. Calibrado contra las cifras ya medidas de los clips viejos: `Relax`
da brazos >60° el 82 % del ciclo (antes 83-85 %), `VRMA_01`/`VRMA_05` 418,5°/408,2°, `LookAround`
40,4°, `VRMA_06` 36,2° — idénticas. Recalcula lo medido en cada corrida y **conserva lo curado**;
un clip nuevo entra con etiqueta del nombre y origen `desconocido` (o el de su `provenance.json`);
uno que desaparece queda con `"falta": true`; uno ilegible se informa y no entra. `--check` sale con
1 si hay ilegibles o SHA-256 distintos del `provenance.json` (hoy: 0 y 14/14 verificados). Probado
sobre una copia con un clip nuevo, uno borrado, uno corrupto y uno con un byte de más.

**Avisos** (umbrales al principio del script): `empieza-brazos-alto`/`termina-brazos-alto` (>60° en
el primer/último frame), `brazos-alto-mayoria` (>60° más de la mitad del clip), `gira` (>90°, =
`giraCuerpo`), `acrobacia` (torso >90°), `se-sale` (cadera >0,5 m), `largo` (>30 s). Si empieza con
los brazos altos, `fundidoEntradaS = 0.8` (en vez del `fadeIn` normal): el fundido no los levanta
de golpe.

**Lo que se midió en los 172 de Nerumi**: todos parsean (a 144 les falta `specVersion`, lo parchea
`normalizarVrma()`). Los 58 idles kawaii empiezan y terminan en la misma pose neutra (brazos ~12°).
De 81 idles, 11 empiezan/terminan con los brazos altos o son acrobacias/se salen (`idle14-idle2`,
`idle8-robot`, `idle12-dab`, `idle0-break2`, `Backflip`, `Handstand`, `head-spin`, `worm`,
`break`, `Stretch2`, `FeelDown`). De 58 bailes, 36 empiezan o terminan con los brazos altos (su
estilo; se reproducen una vez), 3 son largos (`ghost-complete` 163 s, `Dance42-ghost` 61 s,
`seetinh` 30 s) y 3 se salen de cuadro. Los de `sit` no bajan la cadera (en Nerumi van sobre un
asiento): sueltos, Rem queda sentada en el aire. `Blush.vrma` (el viejo `happy`) lleva un brazo en
alto el 66 % del clip.

**Valores por defecto** (decididos con Esteban): activas solo las categorías `idle` (peso 4) y
`dance` (peso 1). Dentro, `activoPorDefecto` sale de la política `activo_generado()`: fuera los
`acrobacia`/`se-sale`/`largo`, y los de brazos altos al empezar/terminar salvo en `dance` (ahí
quedan activos con el fundido largo). Además, apagados a mano con su `nota`: `Idle01_breathing`
(candidato a pose base, hasta verlo), `Cry`/`Shout`/`Surprise`/`Surprise2` (reacciones,
reservadas a estados) y los dos `lets-groove` (también apagados en Nerumi). Resultado: 115 de 189
activos (65 de reposo, 50 bailes). Peso de clip 0,25 en los "raros" de Nerumi (`JumpAround`,
`Backflip`, `Handstand`, `JumpForJoy`, `RareDance*`); `Idle99_Sleepy` y el viejo `Sleepy` solo de
00:00 a 06:00 (`horas`).

**`porEstado`**: `thinking` → `Thinking.vrma` (viejo, bucle); `sad` → `Idle38_Cry`; `angry` →
`Idle26_Shout` (los dos `unaVez` con `enfriamiento`: si se reprodujo hace menos de N minutos, esa
vez solo la cara); `surprised` → `Idle68_Surprise`; `happy` → `Idle74_Cheer` / `Idle65_ThumbsUp`
al azar sin repetir. `talking` y la pose base siguen procedurales (`poseBase.archivo = null`,
`candidato` = `Idle01_breathing`).

**Origen** (`origen.fuente` dice de dónde salió cada dato): FUDASTORE / KAWAII ANIMATIONS 100 (77
clips; pack de pago, no redistribuible), autores de bailes de la tabla de NOTAS (thedao77, Umai,
vyath pack...), tk256ailab (MIT) y VRoid Project (crédito obligatorio) para Rem anterior, y
`desconocido` en 54 (bailes sin autor, idles no kawaii, sit no kawaii, lying, tutorial,
`greet.vrma`).
