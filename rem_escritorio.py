"""Lanzador de yoru.app.rem_escritorio: mostrar|ocultar|alternar el avatar de escritorio (bind de Hyprland, lanzador).

Solo ejecuta el módulo del paquete como si fuera este script, sin tocar
sys.argv (argv[0] sigue siendo rem_escritorio.py). Ver yoru/app/__init__.py y CLAUDE.md.
"""
import runpy

runpy.run_module("yoru.app.rem_escritorio", run_name="__main__")
