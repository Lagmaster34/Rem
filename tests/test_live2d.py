"""Motores del avatar (3D y Live2D): preferencias, URL y el contrato window.motor.

- Preferencias: modelo.motor solo acepta vrm|live2d; modelo.live2d rechaza rutas
  absolutas, con '..', a archivos que no existen o que no son .model3.json.
- url_avatar() lleva ?motor= y, con live2d, el modelo Live2D.
- web/rem_avatar.html: los scripts de cada motor (la lista MOTORES del cargador)
  existen (salvo el Cubism Core, que no va en git: si falta, solo se avisa).
- Regla de la separación (web/avatar/README.md, "Motores del avatar"): ningún script
  COMÚN usa un nombre declarado por un script de un motor; solo motor.*.
- motor_vrm.js y motor_live2d.js publican las MISMAS claves en window.motor.

    venv/bin/python tests/test_live2d.py
"""
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
AVATAR = os.path.join(RAIZ, "web", "avatar")
fallos = []


def comprobar(cond, msg):
    print(("ok   " if cond else "MAL  ") + msg)
    if not cond:
        fallos.append(msg)


# ── Preferencias ────────────────────────────────────────────────────────
from yoru import preferencias  # noqa: E402

M = preferencias.ESQUEMA["modelo"]
comprobar(M["motor"].validar("live2d") == "live2d" and M["motor"].validar("vrm") == "vrm", "motor acepta vrm y live2d")
for malo in ["", "3d", None, "LIVE2D"]:
    try:
        M["motor"].validar(malo)
        comprobar(False, f"motor rechaza {malo!r}")
    except preferencias.PreferenciaInvalida:
        comprobar(True, f"motor rechaza {malo!r}")
for malo in ["/etc/passwd.model3.json", "../fuera.model3.json", "models/live2d/no_existe/x.model3.json",
             "models/vrm/neru.vrm", 42]:
    try:
        M["live2d"].validar(malo)
        comprobar(False, f"live2d rechaza {malo!r}")
    except preferencias.PreferenciaInvalida:
        comprobar(True, f"live2d rechaza {malo!r}")

# ── URL de la página ────────────────────────────────────────────────────
from yoru import config  # noqa: E402
from yoru.servidor import rem_avatar_server as srv  # noqa: E402

orig = (config.leer_motor_avatar, config.leer_modelo_live2d, config.leer_modelo_avatar)
try:
    config.leer_modelo_avatar = lambda: "models/vrm/x.vrm"
    config.leer_modelo_live2d = lambda: "models/live2d/y/y.model3.json"
    config.leer_motor_avatar = lambda: "live2d"
    u = srv.url_avatar("escritorio")
    comprobar("motor=live2d" in u and "y.model3.json" in u and "x.vrm" not in u, f"url con live2d: {u}")
    config.leer_motor_avatar = lambda: "vrm"
    u = srv.url_avatar("ventana")
    comprobar("motor=vrm" in u and "x.vrm" in u, f"url con vrm: {u}")
finally:
    config.leer_motor_avatar, config.leer_modelo_live2d, config.leer_modelo_avatar = orig

# ── Scripts de la página ────────────────────────────────────────────────
html = open(os.path.join(RAIZ, "web", "rem_avatar.html"), encoding="utf-8").read()
bloque = re.search(r"const MOTORES = \{(.*?)\n  \};", html, re.S).group(1)
motores = {m: re.findall(r"'([^']+)'", lista) for m, lista in re.findall(r"(\w+): \[(.*?)\]", bloque, re.S)}
comprobar(set(motores) == {"vrm", "live2d", "koro"}, f"el cargador conoce los motores (koro = Live2D con un .koro.bin): {sorted(motores)}")
del_motor = set()
for m, lista in motores.items():
    for e in lista:
        ruta = e.split(":", 1)[1] if e.startswith("module:") else e
        archivo = os.path.join(RAIZ, ruta.lstrip("/")) if ruta.startswith("/") else os.path.join(AVATAR, ruta)
        if ruta.startswith("/vendor/live2d/"):
            if not os.path.isfile(archivo):
                print(f"aviso: falta {ruta} (Cubism Core, no va en git: ver vendor/README.md)")
            continue
        comprobar(os.path.isfile(archivo), f"{m}: existe {ruta}")
        if not ruta.startswith("/"):
            del_motor.add(ruta)
comunes = [s for s in re.findall(r'<script defer src="/web/avatar/([^"]+)"', html)]
comprobar(bool(comunes) and not (set(comunes) & del_motor), f"{len(comunes)} scripts comunes, ninguno de un motor")


def sin_comentarios(s):
    # Primero las cadenas (rutas como "models/vrm/" o un "//" dentro de una URL) y
    # después los comentarios, de bloque y de final de línea.
    s = re.sub(r"(['\"`])(?:\\.|(?!\1).)*\1", "''", s)
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"//[^\n]*", "", s)


def declarados(s):
    n = set(re.findall(r"^(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)", s, re.M))
    n |= set(re.findall(r"^(?:let|const|var)\s+([A-Za-z_$][\w$]*)", s, re.M))
    return n


nombres_motor = {}
for f in del_motor:
    if f.endswith(".js"):
        for n in declarados(open(os.path.join(AVATAR, f), encoding="utf-8").read()):
            nombres_motor[n] = f
for f in comunes:
    codigo = sin_comentarios(open(os.path.join(AVATAR, f), encoding="utf-8").read())
    usados = sorted({n for n in nombres_motor
                     if re.search(r"(?<![\w$.])" + re.escape(n) + r"(?![\w$:])", codigo)})
    comprobar(not usados, f"{f} no usa nombres de un motor" + (f": {usados}" if usados else ""))


# ── El contrato: mismas claves en los dos motores ───────────────────────
def claves_motor(f):
    s = open(os.path.join(AVATAR, f), encoding="utf-8").read()
    cuerpo = s[s.index("window.motor = {"):]
    cuerpo = cuerpo[:cuerpo.index("\n};") + 3]
    return set(re.findall(r"^  ([A-Za-z_$][\w$]*)\s*(?::|\()", cuerpo, re.M))


a, b = claves_motor("motor_vrm.js"), claves_motor("motor_live2d.js")
comprobar(a == b, f"mismo contrato en los dos motores ({len(a)} claves)"
          + ("" if a == b else f": solo 3D {sorted(a - b)}, solo Live2D {sorted(b - a)}"))

print(f"\n{'TODO BIEN' if not fallos else f'{len(fallos)} FALLOS'}")
sys.exit(1 if fallos else 0)
