"""Los logs de sesiones anteriores no se pierden (webview_comun.rotar_log).

Al abrir Yoru (o el panel), el log anterior pasa a .1, el .1 a .2 y el .2 a .3;
el .3 viejo se descarta. Un log vacío no se guarda, y sin log no pasa nada.

    venv/bin/python tests/test_logs.py
"""
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from yoru.escritorio.webview_comun import LOGS_ANTERIORES, rotar_log  # noqa: E402


def _leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def _escribir(ruta, texto):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def test_guarda_las_anteriores():
    assert LOGS_ANTERIORES == 3
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "rem_chat.log")
        for n in range(1, 6):            # cinco sesiones seguidas
            rotar_log(log)
            _escribir(log, f"sesión {n}")
        assert _leer(log) == "sesión 5"
        assert _leer(log + ".1") == "sesión 4"
        assert _leer(log + ".2") == "sesión 3"
        assert _leer(log + ".3") == "sesión 2"
        assert not os.path.exists(log + ".4")


def test_vacio_o_sin_log():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "rem_chat.log")
        rotar_log(log)                   # no existe: nada
        assert os.listdir(d) == []
        _escribir(log, "cuelgue")
        rotar_log(log)
        _escribir(log, "")               # la sesión siguiente no escribió nada
        rotar_log(log)                   # vacío: no pisa el .1 del cuelgue
        assert _leer(log + ".1") == "cuelgue"


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    print("\nTODO BIEN")
