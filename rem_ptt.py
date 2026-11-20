"""Lanzador de yoru.app.rem_ptt: push-to-talk desde una tecla (start|stop), lo llaman los binds de Hyprland.

Solo ejecuta el módulo del paquete como si fuera este script, sin tocar
sys.argv (argv[0] sigue siendo rem_ptt.py). Ver yoru/app/__init__.py y CLAUDE.md.
"""
import runpy

runpy.run_module("yoru.app.rem_ptt", run_name="__main__")
