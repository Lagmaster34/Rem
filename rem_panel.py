"""Lanzador de yoru.app.rem_panel: el panel de control (necesita Yoru abierta).

Solo ejecuta el módulo del paquete como si fuera este script, sin tocar
sys.argv (argv[0] sigue siendo rem_panel.py). Ver yoru/app/__init__.py y CLAUDE.md.
"""
import runpy

runpy.run_module("yoru.app.rem_panel", run_name="__main__")
