"""Listado de los modelos Live2D locales (models/live2d/<carpeta>/<algo>.model3.json, o
<algo>.koro.bin: una marioneta del mismo tipo en un solo archivo, ver web/avatar/koro.js).

El título sale de la ficha del modelo (models/live2d/<carpeta>/yoru.json, "titulo"),
o del nombre de la carpeta. Lo usan el selector de modelo del chat, el menú del
avatar y el panel de control, junto con los VRM (ver modelos_vrm.listar()), vía el
mensaje WS modelos_get -> modelos_lista. Los modelos no van en git (ver
models/live2d/README.md).
"""
import glob
import json
import os

from yoru.rutas import RAIZ, ruta

CARPETA = ruta("models", "live2d")


def _titulo(carpeta: str) -> str:
    try:
        with open(os.path.join(carpeta, "yoru.json"), encoding="utf-8") as f:
            t = json.load(f).get("titulo")
        if isinstance(t, str) and t.strip():
            return t.strip()
    except (OSError, ValueError):
        pass
    return os.path.basename(carpeta)


def listar() -> list[dict]:
    """Un modelo por carpeta de models/live2d/ (el .model3.json, o si no hay, el
    .koro.bin), ordenados por título."""
    if not os.path.isdir(CARPETA):
        return []
    res = []
    for carpeta in sorted(glob.glob(os.path.join(CARPETA, "*", ""))):
        carpeta = carpeta.rstrip(os.sep)
        modelos = (sorted(glob.glob(os.path.join(carpeta, "*.model3.json")))
                   or sorted(glob.glob(os.path.join(carpeta, "*.koro.bin"))))
        if not modelos:
            continue
        rel = os.path.relpath(modelos[0], RAIZ).replace(os.sep, "/")
        res.append({"ruta": rel, "archivo": os.path.basename(modelos[0]), "titulo": _titulo(carpeta),
                    "autor": "", "motor": "live2d"})
    return sorted(res, key=lambda m: m["titulo"].lower())
