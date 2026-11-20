"""El paquete yoru/ y los lanzadores de la raíz (refactor del 2026-11-19).

- TODOS los imports del proyecto (también los de dentro de funciones, que solo
  fallarían al ejecutarse ese camino) apuntan a un módulo que existe, y cada
  nombre de un `from yoru... import X` existe en su destino. Se comprueba con
  ast + importlib.util.find_spec, SIN ejecutar los módulos (los de app/ y
  escritorio/ arrancan GTK al importarse).
- Ningún import con los nombres planos de antes (`import habla`, `from llm ...`).
- En la raíz solo quedan los lanzadores, con sus nombres de siempre, y cada uno
  ejecuta un módulo que existe.
- La raíz sale de yoru/rutas.py y ningún otro módulo de yoru/ la calcula desde
  su __file__.

    venv/bin/python tests/test_paquete.py
"""
import ast
import importlib.util
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

LANZADORES = {"rem_chat.py": "yoru.app.rem_chat", "rem_panel.py": "yoru.app.rem_panel",
              "rem_ptt.py": "yoru.app.rem_ptt", "rem_escritorio.py": "yoru.app.rem_escritorio",
              "bench_chat.py": "yoru.app.bench_chat", "lipsync.py": "yoru.voz.lipsync"}
VIEJOS = {"config", "preferencias", "chat_sesion", "personalidad", "ejemplos_tono",
          "tokens_contexto", "acciones", "habla", "lipsync", "frases_voz", "rem_avatar_server",
          "modelos_vrm", "escritorio", "webview_comun", "llm", "stt", "rem_chat", "rem_panel",
          "rem_ptt", "rem_escritorio", "bench_chat", "rutas"}


def _archivos_py():
    sal = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "*.py"], cwd=RAIZ,
                         capture_output=True, text=True).stdout.split()
    return [f for f in sal if not f.startswith(("vendor/", "notas_fase2/"))
            and os.path.exists(os.path.join(RAIZ, f))]


def _ruta_modulo(nombre):
    try:
        spec = importlib.util.find_spec(nombre)
    except ModuleNotFoundError:   # "paquete.modulo.nombre": el padre no es un paquete
        return None
    return spec.origin if spec else None


def _nombres_definidos(origen):
    """Nombres de nivel de módulo de un archivo (def, class, asignaciones, imports)."""
    arbol = ast.parse(open(origen, encoding="utf-8").read())
    nombres = set()
    for n in arbol.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            nombres.add(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                for x in ast.walk(t):
                    if isinstance(x, ast.Name):
                        nombres.add(x.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                nombres.add((a.asname or a.name).split(".")[0])
        elif isinstance(n, (ast.If, ast.Try)):
            for x in ast.walk(n):
                if isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                    nombres.add(x.name)
                elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                    nombres.add(x.id)
                elif isinstance(x, (ast.Import, ast.ImportFrom)):
                    for a in x.names:
                        nombres.add((a.asname or a.name).split(".")[0])
    return nombres


def test_todos_los_imports_resuelven():
    revisados = dentro_de_funciones = 0
    errores = []
    for f in _archivos_py():
        arbol = ast.parse(open(os.path.join(RAIZ, f), encoding="utf-8").read(), f)
        en_func = set()
        for n in ast.walk(arbol):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for x in ast.walk(n):
                    if x is not n:
                        en_func.add(id(x))
        for n in ast.walk(arbol):
            if isinstance(n, ast.Import):
                for a in n.names:
                    raiz = a.name.split(".")[0]
                    if raiz in VIEJOS:
                        errores.append(f"{f}:{n.lineno}: import plano viejo «{a.name}»")
                    if raiz == "yoru":
                        revisados += 1
                        dentro_de_funciones += id(n) in en_func
                        if not _ruta_modulo(a.name):
                            errores.append(f"{f}:{n.lineno}: no existe {a.name}")
            elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                raiz = n.module.split(".")[0]
                if raiz in VIEJOS:
                    errores.append(f"{f}:{n.lineno}: import plano viejo «from {n.module}»")
                if raiz != "yoru":
                    continue
                revisados += 1
                dentro_de_funciones += id(n) in en_func
                origen = _ruta_modulo(n.module)
                if not origen:
                    errores.append(f"{f}:{n.lineno}: no existe {n.module}")
                    continue
                definidos = None
                for a in n.names:
                    if a.name == "*" or _ruta_modulo(f"{n.module}.{a.name}"):
                        continue   # submódulo
                    definidos = definidos or _nombres_definidos(origen)
                    if a.name not in definidos:
                        errores.append(f"{f}:{n.lineno}: {n.module} no define {a.name}")
    assert not errores, "\n".join(errores)
    assert revisados > 100, revisados
    print(f"      {revisados} imports de yoru revisados, {dentro_de_funciones} dentro de funciones")


def test_lanzadores_de_la_raiz():
    en_raiz = sorted(f for f in os.listdir(RAIZ) if f.endswith(".py"))
    assert en_raiz == sorted(LANZADORES), en_raiz
    for archivo, modulo in LANZADORES.items():
        texto = open(os.path.join(RAIZ, archivo), encoding="utf-8").read()
        assert f'runpy.run_module("{modulo}", run_name="__main__")' in texto, archivo
        assert "alter_sys" not in texto, archivo     # argv[0] intacto: clase de ventana de GTK
        assert _ruta_modulo(modulo), modulo
        principal = open(_ruta_modulo(modulo), encoding="utf-8").read()
        assert "__name__ ==" in principal, modulo


def test_rutas_unicas():
    from yoru import config, rutas
    assert rutas.RAIZ == RAIZ, rutas.RAIZ
    assert config.BASE_DIR == RAIZ
    assert os.path.isfile(rutas.ruta("config.toml"))
    assert config.TOML_PATH == rutas.ruta("config.toml")
    assert config.ENV_PATH == rutas.ruta(".env")
    for sub in ("web", "Animaciones", "models", "lanzadores"):
        assert os.path.isdir(rutas.ruta(sub)), sub
    malos = []
    for base, _d, archivos in os.walk(os.path.join(RAIZ, "yoru")):
        for a in archivos:
            if a.endswith(".py") and a != "rutas.py":
                texto = open(os.path.join(base, a), encoding="utf-8").read()
                if "os.path.abspath(__file__)" in texto or "Path(__file__)" in texto:
                    malos.append(os.path.relpath(os.path.join(base, a), RAIZ))
    assert not malos, f"calculan la raíz desde su __file__: {malos}"


def test_rutas_que_usan_los_modulos():
    from yoru import config, preferencias
    from yoru.servidor import modelos_vrm, rem_avatar_server as srv
    from yoru.voz import frases_voz
    assert srv.BASE_DIR == RAIZ and srv.TMP_AUDIO_DIR == os.path.join(RAIZ, "tmp_audio")
    assert frases_voz.FRASES_PATH == os.path.join(RAIZ, "frases_escritorio.json")
    assert preferencias.CATALOGO_ANIM == os.path.join(RAIZ, "Animaciones", "catalogo.json")
    assert modelos_vrm.CARPETA == os.path.join(RAIZ, "models", "vrm")
    assert config.leer_modelo_tts().startswith(RAIZ + os.sep)


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    print("\nTODO BIEN")
