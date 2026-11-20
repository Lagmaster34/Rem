"""Lanzador de yoru.voz.lipsync: imprime fonemas, alineación y timeline de una frase (lo usa .vscode/launch.json).

Solo ejecuta el módulo del paquete como si fuera este script, sin tocar
sys.argv (argv[0] sigue siendo lipsync.py). Ver yoru/app/__init__.py y CLAUDE.md.
"""
import runpy

runpy.run_module("yoru.voz.lipsync", run_name="__main__")
