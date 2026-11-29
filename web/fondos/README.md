# web/fondos/ — el cuarto pintado del modo ventana

La escena del modo ventana (`web/avatar/escena_ventana.js`) dibuja detrás de Yoru
uno de estos dos fondos, con un fundido al cambiar:

| Archivo | Cuándo |
|---|---|
| `cuarto_noche.jpg` | Noche (el resto del día) |
| `cuarto_atardecer.jpg` | Atardecer (de 17:00 a 19:00, hora local) |

El fondo se elige solo por la hora; el botón de la barra de la ventana (y la
pestaña Apariencia del panel) lo fija en noche o atardecer.

**No se versionan** (`.gitignore`): son imágenes del usuario, solo locales. Si
faltan, la ventana usa un fondo plano oscuro y avisa en el log
(`[Escena] no está el fondo …`).

Para cambiarlos: dos imágenes 16:9 del MISMO cuarto con el mismo encuadre,
guardadas con estos nombres (JPEG, ~2560 px de ancho basta: el framebuffer de la
ventana está topado a ~1,6 Mpx). Dónde pisa Yoru y cuánto mide se ajusta en
`CONFIG.escena` (`web/avatar/config.js`: `pies`, `alturaImagen`), en fracciones
de la imagen. Conversión usada (desde los PNG originales de 3344×1882):

```
magick original.png -resize 2560x -quality 88 cuarto_noche.jpg
```
