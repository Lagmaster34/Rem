"""Rutas tras la reorganización (web/, herramientas/, bancos/) y visemas por nombre.

- Todo lo que las páginas cargan (<script src>, <link href>, imports del módulo
  de dependencias) existe en disco, y nada apunta a las rutas viejas (/avatar/).
- Las URLs que arma Python (url_avatar, url_chat, el panel, bench_chat) apuntan
  a archivos que existen.
- herramientas/catalogo_animaciones.py resuelve la raíz del proyecto.
- VISEMAS_VROID (web/avatar/config.js): cada morph declarado por nombre está en
  ese índice de respaldo en los .vrm locales que haya (los modelos no van al
  repo: los que falten se saltan), y cada modelo de CONFIG.modelos existe o se avisa.

    venv/bin/python tests/test_rutas_y_visemas.py
"""
import json
import os
import re
import struct
import sys
import urllib.parse

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

PAGINAS = ["web/rem_avatar.html", "web/rem_chat_ventana.html", "web/rem_panel.html"]


def _local(url_path):
    return os.path.join(RAIZ, urllib.parse.urlparse(url_path).path.lstrip("/"))


def test_recursos_de_las_paginas_existen():
    for pag in PAGINAS:
        html = open(os.path.join(RAIZ, pag), encoding="utf-8").read()
        refs = re.findall(r'(?:src|href)="(/[^"]+)"', html)
        assert refs, pag
        for r in refs:
            assert os.path.isfile(_local(r)), f"{pag}: {r} no existe"
            assert not r.startswith("/avatar/"), f"{pag}: ruta vieja {r}"


def test_imports_del_modulo_de_dependencias():
    mjs = open(os.path.join(RAIZ, "web/avatar/dependencias.mjs"), encoding="utf-8").read()
    for r in re.findall(r"from '(/[^']+)'", mjs):
        assert os.path.isfile(_local(r)), r


def test_una_sola_three_vendorizada():
    versiones = set()
    for base, _dirs, archivos in os.walk(os.path.join(RAIZ, "vendor", "esm")):
        for a in archivos:
            texto = open(os.path.join(base, a), encoding="utf-8").read()
            versiones |= set(re.findall(r"/vendor/esm/three@(\d+\.\d+\.\d+)", texto))
    assert versiones == {"0.169.0"}, versiones


def test_urls_de_python():
    from yoru.servidor import rem_avatar_server as srv
    for url in (srv.url_avatar("ventana"), srv.url_avatar("escritorio"), srv.url_chat_ventana()):
        assert "/web/" in url, url
        assert os.path.isfile(_local(url.split(f":{srv.HTTP_PORT}", 1)[1])), url
    panel = open(os.path.join(RAIZ, "yoru/app/rem_panel.py"), encoding="utf-8").read()
    bench = open(os.path.join(RAIZ, "yoru/app/bench_chat.py"), encoding="utf-8").read()
    for texto, pag in ((panel, "web/rem_panel.html"), (bench, "web/rem_avatar.html")):
        assert f"/{pag}" in texto, pag


def test_herramientas_resuelven_la_raiz():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "catalogo_animaciones", os.path.join(RAIZ, "herramientas", "catalogo_animaciones.py"))
    texto = open(spec.origin, encoding="utf-8").read()
    # Sin ejecutarlo (al importarlo no hace nada, pero por si acaso): la raíz es el padre.
    assert "from yoru.rutas import RAIZ as BASE_DIR" in texto
    assert os.path.isfile(os.path.join(RAIZ, "Animaciones", "catalogo.json"))


def _target_names(ruta):
    with open(ruta, "rb") as f:
        b = f.read()
    largo = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + largo])
    for me in j["meshes"]:
        tn = me.get("extras", {}).get("targetNames") or \
             me["primitives"][0].get("extras", {}).get("targetNames")
        if tn and any(n.startswith("Fcl_MTH_") for n in tn):
            return tn
    return None


def test_visemas_vroid_nombre_e_indice_coinciden():
    cfg = open(os.path.join(RAIZ, "web/avatar/config.js"), encoding="utf-8").read()
    declarados = set(re.findall(r"_MTH\('([A-Z])', (\d+),", cfg))
    assert declarados == {("A", "39"), ("E", "42"), ("I", "40"), ("O", "43"), ("U", "41")}, declarados
    modelos = re.findall(r"'(models/vrm/[^']+\.vrm)': \{ lipsync: \{ visemas: VISEMAS_VROID", cfg)
    assert modelos, "CONFIG.modelos sin modelos con VISEMAS_VROID"
    probados = 0
    for m in modelos:
        ruta = os.path.join(RAIZ, m)
        if not os.path.isfile(ruta):
            print(f"      (sin {m} en disco: se salta)")
            continue
        tn = _target_names(ruta)
        assert tn, f"{m}: sin morphs Fcl_MTH_*"
        for letra, idx in declarados:
            assert tn[int(idx)] == f"Fcl_MTH_{letra}", (m, letra, idx, tn[int(idx)])
        probados += 1
    print(f"      {probados}/{len(modelos)} modelos comprobados")


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    print("\nTODO BIEN")
