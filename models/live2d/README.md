# models/live2d/ — modelos Live2D del avatar (solo locales)

Aquí van los modelos Live2D (Cubism 3/4/5: un `*.model3.json` con su `.moc3`,
texturas, expresiones y movimientos), **uno por carpeta**. Nunca se versionan:
`.gitignore` ignora todo salvo este README y los `hooks/` rechazan cualquier
`*.moc3` o archivo de esta carpeta aunque se agregue con `git add -f`. Tienen
licencias de terceros que no permiten redistribuirlos aquí.

| Carpeta | Modelo | Origen | Licencia |
|---|---|---|---|
| `mao_pro/` | Nijiiro Mao (PRO) | Muestra oficial de Live2D Inc. (copia también en el repo de Open-LLM-VTuber, `live2d-models/mao_pro/runtime`) | Free Material License de Live2D (ver su `ReadMe.txt` y <https://www.live2d.com/en/download/sample-data/>) |
| `shizuku/` | Shizuku (PRO) | Muestra oficial de Live2D Inc., convertida de Cubism 2.1; copia en Open-LLM-VTuber, `live2d-models/shizuku/runtime` | Free Material License de Live2D (ver su `ReadMe.txt`) |
| `cyrene/` | Cyrene (昔涟, *Honkai: Star Rail*) | Repo Anime-Agent (`assets/models/cyrene`) | Autor: 是依七哒 (<https://space.bilibili.com/457683484>). Permiso de uso en proyectos de fans con crédito, sin uso comercial; el personaje es de HoYoverse. Ver su `MODEL_LICENSE.md` |

Para ponerlos en otra máquina: copiar cada carpeta tal cual aquí (por ejemplo,
`models/live2d/mao_pro/mao_pro.model3.json`). Puede haber más modelos privados en
esta carpeta: no se listan aquí (este README es público) y nunca se suben.

**Ficha** (opcional): `models/live2d/<carpeta>/yoru.json`, local como el modelo. El
motor mide solo la figura y la cara, así que normalmente basta con el título:

```json
{ "titulo": "Mao", "reposo": "Idle", "corte": 0.5, "ventana": { "escala": 1 },
  "figura": { "x": 0, "y": 0, "w": 4000, "h": 7000 }, "cara": { "x": 2000, "y": 1500, "r": 900 } }
```

`reposo`: grupo de movimientos de reposo (si no, "Idle" o el primero que lo parezca);
`corte`: dónde corta el medio cuerpo del escritorio fijado (fracción del alto de la
figura); `ventana.escala`: tamaño en el cuarto; `figura`/`cara`: en px del lienzo
original del modelo, pisan lo medido (ver el log `[Live2D] OK`).

**Emociones** (`"emociones"`, idea del `emotionMap` de Open-LLM-VTuber): qué expresión
del modelo pone cada emoción del chat (`happy`, `sad`, `angry`, `surprised`,
`embarrassed`, `unimpressed`, `confused`, `excited` —hablando de lo que le encanta—
y `love`). Un nombre,
una lista (se elige una al azar cada vez), `"parametros"` (la cara genérica: cejas, ojos,
boca y rubor), `{"expresion": "x", "parametros": true}` (las dos) o `null` (nada):

```json
{ "titulo": "Mao",
  "emociones": { "happy": ["exp_02", "exp_04"], "sad": "exp_05", "angry": "exp_08", "surprised": "exp_07" } }
```

Sin ficha, se busca una expresión cuyo nombre la delate ("Happy", "Sad", "开心眼"…) y,
si no hay, la cara genérica. Lo elegido sale en el log `[Live2D] OK | … | emociones …`.
**Movimientos** (`"movimientos"`): qué grupo de movimientos usa al hablar (y por
emoción), al escuchar el push-to-talk, al saludar y al tocarla (cabeza, cuerpo, y
`molesta` tras varios clics). Un movimiento es `"Grupo"` (uno al azar del grupo) o
`"Grupo:Nombre"`; también vale una lista. `etiquetas` da nombre legible a los gestos:

```json
{ "movimientos": { "hablar": "SpeakNormal", "hablarPorEmocion": { "happy": ["SpeakHappy"] },
    "escuchar": "Listening", "saludo": "Yes", "toques": { "cabeza": "Tap", "molesta": "No" },
    "etiquetas": { ":special_01": "Magia" } } }
```

Sin ficha se adivina por el nombre del grupo (Speak…/Talk…, Listen…, Tap…; las zonas
de toque del modelo, si trae `HitAreas`). Todo lo demás que no sea de reposo, hablar ni
escuchar es un **gesto**: sale en el menú «Gesto ▸» y en `/animaciones` del chat, y
el chat puede pedirlo («asiente», «ponte las gafas»: herramienta `hacer_gesto`, que
se arma con estas etiquetas; por eso conviene que digan lo que hace el gesto). Las
entradas del formato extendido del visor que solo ponen una expresión (sin archivo de
movimiento) son gestos de expresión de 5 s. Lo elegido sale en el log
`[Live2D] OK | … | movimientos …`.

Para ver qué es cada expresión de un modelo con nombres genéricos (`exp_01`…), con Yoru
abierta en Live2D: `bench_chat.py` → `clip exp:exp_01` la pone tal cual (`clip exp:`
la quita), y `clip param:ParamBrowLY=1` fija un parámetro (`clip param:` los suelta).

**Baile** (`"movimientos": {"baile": "Music"}`): el grupo que repite mientras está en modo
baile (botón de la nota, «Bailar» del menú, `/bailar`). Sin él, el Live2D no baila.

**Toques** (los clics sobre ella; en el escritorio siempre, en la ventana solo con
`"clicVentana": true`). Cuenta los clics de los últimos 4 s: `leve` (1-2), `molesta`
(3-4) y `enojada` (5 o más, el número sale del panel); `enojo` es lo que dice si la
tocas mientras sigue enojada. `"reacciones"` cambia, por nivel, las caras (una al azar;
repetir una la hace más probable), el grupo de frases de `frases_escritorio.json`, la
probabilidad de decir algo en un toque leve y cuánto dura la cara; `"enojoAntes": 1` hace
que se enoje un clic antes que el número del panel (y se moleste antes también); lo que
no diga, como siempre. Por ejemplo, una que disimula que le gusta:

```json
{ "clicVentana": true,
  "reacciones": { "leve": { "caras": ["embarrassed", "embarrassed", "love"], "frases": "leveCarinosa", "prob": 0.8, "ms": 2600 },
                  "molesta": { "caras": ["embarrassed"], "frases": "molestaCarinosa", "ms": 2200 } } }
```

**Modelos koro** (`<carpeta>/<nombre>.koro.bin`): una marioneta del mismo tipo que las de
Live2D en un solo archivo (esqueleto, física, movimientos, expresiones, texturas y el ajuste
del autor), sin `.moc3`; la anima el motor propio `web/avatar/koro.js` dentro del mismo modo
Live2D, con la misma ficha. Si la carpeta tiene un `.model3.json`, gana ese. Lo que el
archivo trae se usa entero: sus grupos de movimientos con sus nombres (`Idle`, `Mood:happy`…;
un movimiento se nombra por su archivo sin el personaje ni la extensión, p. ej.
`"Chat:chat_02_listen_tilt"`), sus expresiones, su física, y su ajuste (topes de parámetros,
velocidad de los movimientos, sacudida al tocarla y cuánto sigue al arrastre). Opcional en la
ficha: `"koro": {"grupos": {"Mio": ["nombre", …]}, "quitar": ["Grupo"], "respirar": false}`
para armar grupos propios, no ofrecer alguno o quitar la respiración automática.

**Mayúsculas en las rutas.** Linux distingue mayúsculas: el `model3.json` de
mao_pro pide `expressions/…`, y la copia descargada traía la carpeta como
`Expressions/`; las expresiones no cargaban (404) hasta renombrarla. Si un modelo
nuevo carga pero sus expresiones o movimientos dicen "NO aplicada", mirar el log
por un 404 y comparar las rutas del `model3.json` con las carpetas reales.

**Probarlos**: `web/live2d_prueba.html?modelo=models/live2d/<carpeta>/<archivo>.model3.json`
(con Yoru abierta, o el HTTP de la app levantado) carga el modelo sobre fondo
transparente, recorre sus expresiones, mueve la boca y deja en el log la versión
del Cubism Core, los parámetros, expresiones, movimientos, zonas de clic y los fps.
