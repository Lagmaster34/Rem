# vendor/ — módulos JS servidos en local

`web/rem_avatar.html` carga three.js y three-vrm desde aquí (vía el HTTP de
`rem_avatar_server.py`, que sirve toda la raíz del proyecto) en vez de desde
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
Verificado con la app (2026-11-19, por el log): el aviso de three ya no sale,
el VRM carga (MToon incluido), el catálogo de clips carga y el lipsync suena con
la vía por nombre. **Falta la comparación visual** (capturas antes/después): ese
día la sesión dejó de darle frames al Hyprland anidado. Si algo se ve distinto,
volver a 0.164.1 para three-vrm es revertir este cambio.

Regenerar (necesita internet solo ese momento):

```bash
venv/bin/python vendor/espejo_esm.py vendor/esm
```
