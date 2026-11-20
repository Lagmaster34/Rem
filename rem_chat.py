"""Lanzador de yoru.app.rem_chat: la aplicación (ventana o escritorio). Ojo: el nombre de este archivo es la clase de ventana de GTK (class: rem_chat.py) que usa la windowrule de Hyprland.

Solo ejecuta el módulo del paquete como si fuera este script, sin tocar
sys.argv (argv[0] sigue siendo rem_chat.py). Ver yoru/app/__init__.py y CLAUDE.md.
"""
import runpy

runpy.run_module("yoru.app.rem_chat", run_name="__main__")
