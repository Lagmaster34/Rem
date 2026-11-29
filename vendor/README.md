# vendor/ — módulos JS servidos en local

`web/rem_avatar.html` carga three.js y three-vrm desde aquí (vía el HTTP de
`yoru/servidor/rem_avatar_server.py`, que sirve toda la raíz del proyecto) en vez de desde
esm.sh: el avatar arranca sin internet.

`esm/` es un **espejo exacto** de los archivos que esm.sh servía (mismos bundles
`es2022`), solo con los imports absolutos reescritos a `/vendor/esm/...`.

| Paquete | Versión | Licencia |
|---|---|---|
| three | 0.169.0 (página, `GLTFLoader`, three-vrm y three-vrm-animation) | MIT — `licencias/LICENSE_three` |
| @pixiv/three-vrm | 2.1.3 | MIT — `licencias/LICENSE_three-vrm` |
| @pixiv/three-vrm-animation | 2.1.3 | MIT — `licencias/LICENSE_three-vrm-animation` |

**Una sola copia de three** (desde 2026-11-19). esm.sh le resuelve a three-vrm su
peer `three@^0.164.1` a la 0.164.1, distinta de la 0.169.0 de la página, y hasta
entonces se cargaban las dos (three avisaba `Multiple instances of Three.js being
imported`). Ahora `espejo_esm.py` reescribe cualquier import del paquete three a
`THREE` (0.169.0), y los bundles de three-vrm/three-vrm-animation importan esa.
Verificado con la app (2026-11-19): el aviso de three ya no sale, el VRM carga y
se ve igual que antes (capturas comparadas: MToon, contornos, colores), los clips
VRMA suenan y el lipsync mueve la boca. Si algo se viera distinto, volver a
0.164.1 para three-vrm es revertir ese cambio.

Regenerar (necesita internet solo ese momento):

```bash
venv/bin/python vendor/espejo_esm.py vendor/esm
```

## Live2D: `pixi/` y `live2d/`

El avatar Live2D se dibuja con **pixi.js** y **pixi-live2d-display**, scripts
clásicos (dejan `PIXI` y `PIXI.live2d` globales, como los de `web/avatar/`), y
con el **Cubism Core** de Live2D (global `Live2DCubismCore`). Orden de carga:
Core → `pixi.min.js` → `pixi-live2d-display-cubism4.min.js`.

| Archivo | Paquete | Versión | Licencia | En git |
|---|---|---|---|---|
| `pixi/pixi.min.js` | pixi.js (`dist/pixi.min.js`) | 7.4.3 | MIT — `pixi/licencias/LICENSE_pixi.js` | sí |
| `pixi/pixi-live2d-display-cubism4.min.js` | pixi-live2d-display (`dist/cubism4.min.js`, solo Cubism 3/4/5) | 0.5.0-beta (la que pide pixi 7) | MIT — `pixi/licencias/LICENSE_pixi-live2d-display` | sí |
| `live2d/live2dcubismcore.min.js` | Cubism Core for Web | 5.1.0 (lee `.moc3` hasta v5) | Live2D Proprietary Software License | **no** (`.gitignore` + `hooks/`) |

Los dos de `pixi/` salen tal cual del tarball de npm (`npm pack pixi.js@7.4.3
pixi-live2d-display@0.5.0-beta`; `npm pack` solo descarga, no ejecuta nada).

**El Cubism Core no se versiona**: su licencia es de Live2D Inc. Para ponerlo en
otra máquina, descargar el *Cubism SDK for Web* de
<https://www.live2d.com/en/sdk/download/web/> (aceptando su licencia) y copiar
`Core/live2dcubismcore.min.js` a `vendor/live2d/`. La copia de esta máquina vino
del repo Anime-Agent (`src/renderer/public/`, mismo archivo con la cabecera de
licencia de Live2D). Sin él no hay Live2D (el 3D sigue igual).

Dos detalles de pixi-live2d-display 0.5.0-beta que la página tiene que cubrir:
- lee `process.env.NODE_ENV`, que en un navegador no existe: antes de cargarlo
  hace falta `window.process = { env: { NODE_ENV: 'production' } }`;
- con un modelo sin máscaras (shizuku) `updateWebGLContext()` escribe en un
  `_clippingManager` que no existe y el modelo no se dibuja: se envuelve esa
  función (ver `web/live2d_prueba.html`).
