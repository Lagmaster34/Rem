"""Herramienta hacer_gesto (F5b del Live2D): cuándo se ofrece y cuándo se acepta una llamada.

- palabras_gesto(): las órdenes fijas de config.toml más las palabras de las
  etiquetas (los verbos por su raíz, solo si es larga: "dibuj*", no "toc*").
- chat_sesion._tool_pertinente(): una llamada a hacer_gesto solo vale si el mensaje
  da una orden (fija o el verbo de la etiqueta), no para otro ("saluda a mi mamá"),
  y el gesto elegido es el pedido ("asiente" no vale para "Mover el pincel").
  Casos sacados de bancos/gestos.py (2026-11-29).

    venv/bin/python tests/test_gestos.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yoru import config  # noqa: E402
from yoru.chat import acciones, chat_sesion  # noqa: E402

fallos = []


def comprobar(cond, msg):
    print(("ok   " if cond else "MAL  ") + msg)
    if not cond:
        fallos.append(msg)


acciones.fijar_gestos([{"id": e.lower(), "etiqueta": e} for e in
                       ["Asentir", "Negar", "Gafas de sol", "Dibujar un corazón", "Tocarse el sombrero",
                        "Brillar", "Saludar", "Guiño", "Mover el pincel", "Cara normal"]])
nombres = [t.name for t in acciones.tools_disponibles("escritorio")]
comprobar("hacer_gesto" in nombres, f"con gestos, la tool está: {nombres}")
spec = acciones.spec_gesto()
comprobar("Gafas de sol" in spec.parameters["properties"]["gesto"]["enum"], "las etiquetas van en el enum")

palabras = config.leer_disparadores_herramientas() + acciones.palabras_gesto(config.leer_disparadores_gestos())
for msg, ofrece in [("ponte las gafas de sol", True), ("dibuja un corazón", True), ("tócate el sombrero", True),
                    ("asiente si me entiendes", True), ("hola yoru", False), ("cara normal", False),
                    ("me toca trabajar", False), ("mi negocio va mal", False)]:
    r = chat_sesion.pide_herramientas(msg, palabras)
    comprobar(bool(r) == ofrece, f"{msg!r} {'ofrece' if ofrece else 'no ofrece'} la tool ({r})")


def llamada(gesto):
    class C:
        name = "hacer_gesto"
        arguments = {"gesto": gesto}
    return C


for msg, gesto, vale in [
    ("asiente si me entiendes", "Asentir", True),
    ("asiente si me entiendes", "Mover el pincel", False),
    ("niega con la cabeza", "Negar", True),
    ("salúdame, yoru", "Saludar", True),
    ("ponte las gafas de sol", "Gafas de sol", True),
    ("haz un gesto, el que quieras", "Brillar", True),
    ("guíñame un ojo", "Guiño", True),
    ("dibújame un corazón", "Dibujar un corazón", True),
    ("tócate el sombrero", "Tocarse el sombrero", True),
    ("brilla para mí", "Brillar", True),
    ("dibuja un corazón", "Gafas de sol", False),
    ("las gafas de sol están carísimas este año", "Gafas de sol", False),
    ("saluda a mi mamá de mi parte cuando la veas", "Saludar", False),
]:
    r = chat_sesion._tool_pertinente(llamada(gesto), msg)
    comprobar(r == vale, f"{msg!r} -> {gesto}: {'vale' if vale else 'se descarta'}")

acciones.registrar_ejecutor_gesto(lambda gid: 0)   # ningún avatar conectado
comprobar("pantalla" in acciones.hacer_gesto("Asentir"), "sin avatar: lo dice, no finge el gesto")
acciones.registrar_ejecutor_gesto(lambda gid: 1)
comprobar(acciones.hacer_gesto("Bailar el tango").startswith("NO EXISTE"), "un gesto que no existe: lo dice")
comprobar(acciones.hacer_gesto("Asentir").startswith("HECHO"), "un gesto que sí existe: lo informa al modelo")
acciones.fijar_gestos([])
comprobar("hacer_gesto" not in [t.name for t in acciones.tools_disponibles("escritorio")], "sin gestos, no hay tool")

print(f"\n{'TODO BIEN' if not fallos else f'{len(fallos)} FALLOS'}")
sys.exit(1 if fallos else 0)
