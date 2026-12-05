"""Lectura de config.toml (yoru/config.py, leer_config_toml).

- Se lee una vez y se guarda en memoria; si el archivo cambia (contenido, tamaño
  o lo sustituye un editor), la siguiente lectura trae lo nuevo.
- Cada lectura es una copia: modificarla no cambia lo que ven los demás.
- Sin archivo, {}; tipos normales (str, int, float, bool, list, dict) en el
  orden del archivo.
- El config.toml real se lee entero y rápido.

    venv/bin/python tests/test_config.py
"""
import os
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from yoru import config  # noqa: E402


def _escribir(ruta, texto):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def test_relee_si_cambia():
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "c.toml")
        _escribir(ruta, "[a]\nx = 1\n")
        assert config.leer_config_toml(ruta) == {"a": {"x": 1}}
        _escribir(ruta, "[a]\nx = 2\n")            # mismo tamaño
        os.utime(ruta, ns=(time.time_ns(), time.time_ns() + 1_000_000_000))
        assert config.leer_config_toml(ruta)["a"]["x"] == 2
        _escribir(ruta, "[a]\nx = 30\ny = 'z'\n")  # otro tamaño
        assert config.leer_config_toml(ruta) == {"a": {"x": 30, "y": "z"}}
        nuevo = os.path.join(d, "c2.toml")           # un editor que sustituye el archivo
        _escribir(nuevo, "[b]\nz = true\n")
        os.replace(nuevo, ruta)
        assert config.leer_config_toml(ruta) == {"b": {"z": True}}


def test_copias_independientes():
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "c.toml")
        _escribir(ruta, "[a]\nlista = [1, 2]\n[a.b]\nc = 'd'\n")
        primera = config.leer_config_toml(ruta)
        primera["a"]["lista"].append(3)
        primera["a"]["b"]["c"] = "otra"
        primera["nueva"] = {}
        assert config.leer_config_toml(ruta) == {"a": {"lista": [1, 2], "b": {"c": "d"}}}


def test_sin_archivo():
    assert config.leer_config_toml("/no/existe/config.toml") == {}


def test_tipos_y_orden():
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "c.toml")
        _escribir(ruta, "[z]\n[a]\nn = 1\nf = 0.5\nb = false\ns = 'x'\nl = ['p']\n[m]\n")
        c = config.leer_config_toml(ruta)
        assert list(c) == ["z", "a", "m"]
        assert [type(v) for v in c["a"].values()] == [int, float, bool, str, list]


def test_config_real():
    c = config.leer_config_toml()
    for seccion in ("llm", "tts", "stt", "app", "herramientas", "modo_serio"):
        assert seccion in c, seccion
    assert list(c["modo_serio"]["categorias"]), "las categorías del modo serio van en orden"
    t = time.perf_counter()
    for _ in range(50):
        config.leer_config_toml()
    por_lectura = (time.perf_counter() - t) / 50
    print(f"      {por_lectura * 1000:.2f} ms por lectura (ya en memoria)")
    assert por_lectura < 0.01, por_lectura   # con tomlkit eran ~65 ms


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    print("\nTODO BIEN")
