"""El servidor HTTP del avatar solo entrega lo que piden las páginas.

- Lo que las páginas cargan (web/, vendor/, modelos del avatar, animaciones,
  audios, frases) se sirve.
- .env (la API key), preferencias, memoria, logs, config.toml, .git y las voces
  (models/piper, models/rvc) no, tampoco con trucos de ruta (/web/../.env,
  %2e%2e, barras invertidas) ni listando carpetas.
- Una petición con otro Host (DNS rebinding: una página web que apunta su
  dominio a 127.0.0.1) se rechaza con 403.

Levanta el servidor en un puerto libre cualquiera: no toca el de Yoru.

    venv/bin/python tests/test_servidor_http.py
"""
import http.client
import os
import re
import sys
import threading
from http.server import ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from yoru.servidor import rem_avatar_server as srv  # noqa: E402

_servidor = ThreadingHTTPServer(("127.0.0.1", 0), srv._LocalHandler)
PUERTO = _servidor.server_port
threading.Thread(target=_servidor.serve_forever, daemon=True).start()


def _pedir(ruta, host=None, metodo="GET"):
    c = http.client.HTTPConnection("127.0.0.1", PUERTO, timeout=5)
    # skip_host: http.client no puede mandar un Host repetido; lo ponemos nosotros.
    c.putrequest(metodo, ruta, skip_host=True, skip_accept_encoding=True)
    if host is not False:
        c.putheader("Host", host or f"localhost:{PUERTO}")
    c.endheaders()
    r = c.getresponse()
    cuerpo = r.read()
    c.close()
    return r.status, cuerpo


def test_sirve_lo_que_usan_las_paginas():
    for ruta in ("/web/rem_avatar.html", "/web/avatar/ws.js", "/frases_escritorio.json",
                 "/Animaciones/catalogo.json", "/vendor/README.md"):
        estado, cuerpo = _pedir(ruta)
        assert estado == 200 and cuerpo, (ruta, estado)
    assert _pedir("/web/rem_avatar.html", metodo="HEAD")[0] == 200
    assert _pedir("/web/rem_avatar.html?modo=ventana&modelo=x")[0] == 200
    assert _pedir("/web/rem_avatar.html", host=f"127.0.0.1:{PUERTO}")[0] == 200
    assert _pedir("/web/rem_avatar.html", host=False)[0] == 200   # cliente local sin Host


def test_todo_lo_que_cargan_las_paginas_es_servible():
    for pag in ("web/rem_avatar.html", "web/rem_chat_ventana.html", "web/rem_panel.html"):
        html = open(os.path.join(RAIZ, pag), encoding="utf-8").read()
        for ref in re.findall(r'(?:src|href)="(/[^"]+)"', html):
            assert srv.ruta_servible(ref), f"{pag}: {ref} no se serviría"
    for ruta in ("/models/vrm/x.vrm", "/models/live2d/mao_pro/mao_pro.model3.json",
                 "/models/live2d/a/b.koro.bin", "/tmp_audio/abc.wav",
                 "/Animaciones/nerumi/dance/Dance11-spooky.vrma", "/web/fondos/cuarto_noche.jpg",
                 "/web/avatar/dependencias.mjs", "/vendor/esm/three@0.169.0/es2022/three.mjs"):
        assert srv.ruta_servible(ruta), ruta


def test_no_sirve_lo_privado():
    for ruta in ("/.env", "/preferencias.json", "/memoria_sistema.json", "/memoria_larga.json",
                 "/rem_chat.log", "/config.toml", "/.git/config", "/CLAUDE.md",
                 "/escritorio_estado.json", "/yoru/config.py", "/models/piper/manifest.json",
                 "/models/rvc/x.onnx", "/hubert_base.pt", "/cache_frases/x.wav",
                 "/web/../.env", "/web/%2e%2e/.env", "/%2e%2e/.env", "/web/..%2f.env",
                 "/web%5c..%5c.env", "//.env", "/web/.git/config", "/web/.oculto",
                 "/frases_escritorio.json/../.env"):
        estado, cuerpo = _pedir(ruta)
        assert estado == 404, (ruta, estado)
        assert b"GROQ" not in cuerpo and b"API_KEY" not in cuerpo, ruta


def test_sin_listados_de_carpetas():
    for ruta in ("/web/", "/web/avatar/", "/vendor/", "/Animaciones/"):
        assert _pedir(ruta)[0] == 404, ruta


def test_otro_host_se_rechaza():
    for host in ("atacante.example", f"atacante.example:{PUERTO}", "localhost.atacante.example",
                 f"localhost:{PUERTO + 1}", f"127.0.0.2:{PUERTO}", f"evil.localhost:{PUERTO}"):
        assert _pedir("/web/rem_avatar.html", host=host)[0] == 403, host
        assert _pedir("/.env", host=host)[0] == 403, host


def test_host_permitido():
    assert srv.host_permitido("localhost:18765", 18765)
    assert srv.host_permitido("LOCALHOST:18765", 18765)
    assert srv.host_permitido("127.0.0.1:18765", 18765)
    assert srv.host_permitido("localhost", 18765)
    assert srv.host_permitido(None, 18765)
    assert not srv.host_permitido("localhost:80", 18765)
    assert not srv.host_permitido("rebind.example:18765", 18765)
    assert not srv.host_permitido("[::1]:18765", 18765)


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    _servidor.shutdown()
    print("\nTODO BIEN")
