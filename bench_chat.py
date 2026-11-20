"""Lanzador de yoru.app.bench_chat: REPL de depuración.

Solo ejecuta el módulo del paquete como si fuera este script, sin tocar
sys.argv (argv[0] sigue siendo bench_chat.py). Ver yoru/app/__init__.py y CLAUDE.md.
"""
import runpy

runpy.run_module("yoru.app.bench_chat", run_name="__main__")
