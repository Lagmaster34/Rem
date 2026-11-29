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
`models/live2d/mao_pro/mao_pro.model3.json`).

**Mayúsculas en las rutas.** Linux distingue mayúsculas: el `model3.json` de
mao_pro pide `expressions/…`, y la copia descargada traía la carpeta como
`Expressions/`; las expresiones no cargaban (404) hasta renombrarla. Si un modelo
nuevo carga pero sus expresiones o movimientos dicen "NO aplicada", mirar el log
por un 404 y comparar las rutas del `model3.json` con las carpetas reales.

**Probarlos**: `web/live2d_prueba.html?modelo=models/live2d/<carpeta>/<archivo>.model3.json`
(con Yoru abierta, o el HTTP de la app levantado) carga el modelo sobre fondo
transparente, recorre sus expresiones, mueve la boca y deja en el log la versión
del Cubism Core, los parámetros, expresiones, movimientos, zonas de clic y los fps.
