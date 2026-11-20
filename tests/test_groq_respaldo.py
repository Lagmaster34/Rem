"""Groq + respaldo local (LLM y STT) y que la API key nunca salga.

Sin red ni Groq de verdad: un servidor HTTP falso en 127.0.0.1 imita la API
(streaming SSE, 429 con retry-after, 500, y errores que DEVUELVEN la cabecera
Authorization en el cuerpo, para comprobar que no llega a ningún mensaje).
El local de respaldo es un provider falso.

    venv/bin/python tests/test_groq_respaldo.py
"""
import asyncio
import contextlib
import io
import json
import os
import random
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

from yoru import remoto  # noqa: E402
from yoru.llm import Done, Message, TextDelta  # noqa: E402
from yoru.llm.groq import GroqProvider, _FiltroPensamiento  # noqa: E402
from yoru.llm.respaldo import RespaldoProvider  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402
from yoru.stt.groq import GroqSTTProvider  # noqa: E402
from yoru.stt.respaldo import RespaldoSTT  # noqa: E402

CLAVE = "gsk_ClaveDePrueba1234567890abcdefXYZ"
os.environ["GROQ_API_KEY"] = CLAVE
os.environ.pop("REM_SIN_RED", None)


# ── Servidor falso ───────────────────────────────────────────────────────
class Falso:
    modo = "ok"          # ok | 429 | 500 | eco_auth | pensando | corte
    peticiones = 0


class _H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        Falso.peticiones += 1
        largo = int(self.headers.get("Content-Length", 0))
        cuerpo = self.rfile.read(largo)
        if Falso.modo == "429":
            self._json(429, {"error": {"message": "Rate limit reached"}}, {"retry-after": "7"})
            return
        if Falso.modo == "500":
            self._json(500, {"error": {"message": "internal"}})
            return
        if Falso.modo == "eco_auth":   # un servidor que devuelve la cabecera: no debe salir
            self._json(401, {"error": {"message": f"bad key {self.headers.get('Authorization')}"}})
            return
        if self.path.endswith("/audio/transcriptions"):
            self._json(200, {"text": " hola desde groq "})
            return
        datos = json.loads(cuerpo)
        assert datos["stream"] is True
        trozos = ["Ya ", "voy, ", "go-shujin-sama."]
        if Falso.modo == "pensando":
            trozos = ["<thi", "nk>razono en secreto", "</think>", "Hola", "."]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for t in trozos:
            ev = {"choices": [{"delta": {"content": t, "reasoning": "PENSAMIENTO"}}]}
            self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
            self.wfile.flush()
        if Falso.modo == "corte":
            self.connection.shutdown(socket.SHUT_RDWR)   # se corta a mitad
            return
        fin = {"choices": [{"delta": {}, "finish_reason": "stop"}],
               "usage": {"prompt_tokens": 10, "completion_tokens": 5, "completion_time": 0.01}}
        self.wfile.write(f"data: {json.dumps(fin)}\n\ndata: [DONE]\n\n".encode())

    def _json(self, codigo, obj, cabeceras=None):
        b = json.dumps(obj).encode()
        self.send_response(codigo)
        for k, v in (cabeceras or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


_srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{_srv.server_address[1]}/openai/v1"


def _puerto_cerrado():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{p}/v1"


# ── Local falso ──────────────────────────────────────────────────────────
class LocalFalso:
    modelo = "ollama-falso"
    num_ctx = 4096

    def __init__(self):
        self.turnos = 0
        self.descargas = 0
        self.ultimo_turno = None

    async def stream_chat(self, system, messages, tools=None):
        self.turnos += 1
        yield TextDelta("respuesta local.")
        yield Done(reason="stop", usage={"prompt_eval_count": 100})

    def descargar(self):
        self.descargas += 1
        return True


def _groq(url=URL):
    return GroqProvider(api_key=CLAVE, model="m-prueba", base_url=url, timeout_conexion=0.5,
                        timeout_lectura=2)


async def _turno(p):
    texto, done = "", None
    async for c in p.stream_chat("sys", [Message("user", "hola")]):
        if isinstance(c, TextDelta):
            texto += c.text
        elif isinstance(c, Done):
            done = c
    return texto, done


def _correr(coro):
    return asyncio.run(coro)


# ── Tests ────────────────────────────────────────────────────────────────
def test_groq_ok_y_sin_razonamiento():
    Falso.modo = "ok"
    texto, done = _correr(_turno(_groq()))
    assert texto == "Ya voy, go-shujin-sama.", texto
    assert "PENSAMIENTO" not in texto
    assert done.usage["proveedor"] == "groq" and done.usage["completion_tokens"] == 5
    Falso.modo = "pensando"
    texto, _ = _correr(_turno(_groq()))
    assert texto == "Hola.", texto


def test_filtro_pensamiento_cualquier_particion():
    rng = random.Random(3)
    casos = {"<think>a b c</think>  Hola, go-shujin-sama.": "Hola, go-shujin-sama.",
             "Hola sin pensar.": "Hola sin pensar.",
             "<b>negrita</b> no es think": "<b>negrita</b> no es think",
             "<th": "<th",
             "<think>sin cerrar": ""}
    for entrada, esperado in casos.items():
        for _ in range(200):
            cortes = sorted(rng.sample(range(1, len(entrada)), k=min(3, len(entrada) - 1)))
            trozos = [entrada[i:j] for i, j in zip([0] + cortes, cortes + [len(entrada)])]
            f = _FiltroPensamiento()
            salida = "".join(f.pasar(t) for t in trozos) + f.resto()
            assert salida == esperado, (entrada, trozos, salida)


def test_errores_tipados():
    for modo, tipo in (("429", "429"), ("500", "http"), ("eco_auth", "auth")):
        Falso.modo = modo
        try:
            _correr(_turno(_groq()))
            raise AssertionError("tenía que fallar")
        except ErrorRemoto as e:
            assert e.tipo == tipo, (modo, e.tipo)
            assert CLAVE not in str(e) and CLAVE not in e.resumen(), str(e)
            if modo == "429":
                assert e.retry_after == 7
    try:
        _correr(_turno(_groq(_puerto_cerrado())))
        raise AssertionError("tenía que fallar")
    except ErrorRemoto as e:
        assert e.tipo == "red", e.tipo


def test_respaldo_por_turno():
    local = LocalFalso()
    p = RespaldoProvider(_groq(), local)
    Falso.modo = "500"
    texto, done = _correr(_turno(p))
    assert texto == "respuesta local." and local.turnos == 1
    assert p.ultimo_turno["respaldo"] is True and done.usage["respaldo"] is True
    assert done.usage["prompt_eval_count"] == 100     # el presupuesto se sigue calibrando con Ollama
    # El siguiente turno vuelve a intentar Groq, y al responder bien descarga Ollama.
    Falso.modo = "ok"
    antes = Falso.peticiones
    texto, done = _correr(_turno(p))
    assert texto == "Ya voy, go-shujin-sama." and Falso.peticiones == antes + 1
    assert p.ultimo_turno == {"proveedor": "groq", "modelo": "m-prueba", "respaldo": False}
    assert local.descargas == 1, local.descargas
    # Un turno de Groq sin respaldo previo no vuelve a descargar.
    _correr(_turno(p))
    assert local.descargas == 1


def test_429_con_retry_after_bloquea_groq():
    local = LocalFalso()
    p = RespaldoProvider(_groq(), local)
    Falso.modo = "429"
    _correr(_turno(p))
    assert local.turnos == 1
    Falso.modo = "ok"
    antes = Falso.peticiones
    texto, done = _correr(_turno(p))      # sigue dentro de los 7 s: ni se intenta
    assert Falso.peticiones == antes and local.turnos == 2
    assert done.usage["motivo"].startswith("429"), done.usage
    # Vencido el plazo, vuelve a Groq.
    p.disponibilidad._bloqueado_hasta = 0
    texto, _ = _correr(_turno(p))
    assert texto.startswith("Ya voy") and Falso.peticiones == antes + 1


def test_sin_red_va_directo_a_local():
    local = LocalFalso()
    p = RespaldoProvider(_groq(), local)
    Falso.modo = "ok"
    antes = Falso.peticiones
    os.environ["REM_SIN_RED"] = "1"
    try:
        _, done = _correr(_turno(p))
    finally:
        del os.environ["REM_SIN_RED"]
    assert Falso.peticiones == antes and done.usage["motivo"] == "sin red"


def test_precarga_segun_haya_red():
    class LocalPrecarga(LocalFalso):
        precargas = 0

        def precargar(self, *a):
            self.precargas += 1
    local = LocalPrecarga()
    p = RespaldoProvider(_groq(), local)
    p.precargar("sys", [], None)
    assert local.descargas == 1 and local.precargas == 0      # con red: VRAM libre
    os.environ["REM_SIN_RED"] = "1"
    try:
        p.precargar("sys", [], None)
    finally:
        del os.environ["REM_SIN_RED"]
    assert local.precargas == 1 and p._local_usado is True    # sin red: listo para responder


def test_ruta_por_defecto():
    with tempfile.TemporaryDirectory() as d:
        v4, v6 = os.path.join(d, "r4"), os.path.join(d, "r6")
        cab = "Iface\tDestination\tGateway\tFlags\n"
        open(v4, "w").write(cab + "wlan0\t0000A8C0\t00000000\t0001\n")
        open(v6, "w").write("")
        assert remoto._ruta_por_defecto(v4, v6) is False
        open(v4, "w").write(cab + "wlan0\t00000000\t0100A8C0\t0003\n")
        assert remoto._ruta_por_defecto(v4, v6) is True


def test_corte_a_mitad_no_cambia_de_modelo():
    local = LocalFalso()
    p = RespaldoProvider(_groq(), local)
    Falso.modo = "corte"

    async def leer():
        texto = ""
        async for c in p.stream_chat("sys", [Message("user", "x")]):
            if isinstance(c, TextDelta):
                texto += c.text
        return texto
    try:
        _correr(leer())
        raise AssertionError("tenía que fallar")
    except ErrorRemoto as e:
        assert e.con_texto is True
    assert local.turnos == 0   # no se repite la respuesta con otro modelo


def test_cerrar_a_mitad_cierra_groq():
    """El tope de oraciones cierra el generador antes del final: tiene que
    cerrar el de Groq (y no dejar la conexión abierta) sin errores."""
    Falso.modo = "ok"
    p = RespaldoProvider(_groq(), LocalFalso())

    async def uno():
        gen = p.stream_chat("sys", [Message("user", "x")])
        primero = await gen.__anext__()
        await gen.aclose()
        return primero
    assert isinstance(_correr(uno()), TextDelta)


def test_stt_respaldo():
    audio = np.zeros(16000, dtype=np.float32)

    class LocalSTT:
        initial_prompt = "Yoru, Ollama"
        llamadas = 0

        def transcribir(self, a):
            LocalSTT.llamadas += 1
            return "texto local"

        def transcribir_adelantada(self, a, cancelar=None):
            return "adelantada local"

    g = GroqSTTProvider(CLAVE, base_url=URL, initial_prompt="Yoru, Ollama", timeout_conexion=0.5)
    r = RespaldoSTT(g, LocalSTT())
    Falso.modo = "ok"
    assert r.transcribir(audio) == "hola desde groq" and r.ultimo_proveedor == "groq"
    assert r.transcribir_adelantada(audio) is None      # con Groq no se adelanta
    Falso.modo = "429"
    assert r.transcribir(audio) == "texto local" and r.ultimo_proveedor.startswith("local")
    assert r.transcribir_adelantada(audio) == "adelantada local"   # bloqueado: la adelanta el local
    Falso.modo = "eco_auth"
    r2 = RespaldoSTT(g, LocalSTT())
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        assert r2.transcribir(audio) == "texto local"
    assert CLAVE not in salida.getvalue(), salida.getvalue()


def test_fallo_inesperado_tambien_cae_a_local():
    """Una respuesta ilegible o un bug en el cliente de Groq no puede perder el
    turno ni la grabación (pasó con una respuesta comprimida mal servida)."""
    class Roto:
        modelo = "roto"

        async def stream_chat(self, system, messages, tools=None):
            raise ValueError("respuesta rara")
            yield  # noqa: unreachable — lo hace generador

    local = LocalFalso()
    texto, done = _correr(_turno(RespaldoProvider(Roto(), local)))
    assert texto == "respuesta local." and done.usage["respaldo"] is True
    assert "error inesperado" in done.usage["motivo"]

    class STTRoto:
        def transcribir(self, a):
            raise UnicodeDecodeError("utf-8", b"\x8b", 0, 1, "invalid start byte")

    class LocalSTT:
        initial_prompt = None

        def transcribir(self, a):
            return "texto local"
    r = RespaldoSTT(STTRoto(), LocalSTT())
    assert r.transcribir(np.zeros(1600, dtype=np.float32)) == "texto local"
    assert r.ultimo_proveedor.startswith("local (respaldo: error inesperado")


def test_la_clave_nunca_sale():
    assert CLAVE not in remoto.ocultar_secretos(f"x {CLAVE} y")
    assert "gsk_" in remoto.ocultar_secretos("gsk_otraClaveCualquiera123456")
    assert "otraClaveCualquiera" not in remoto.ocultar_secretos("gsk_otraClaveCualquiera123456")
    assert CLAVE not in repr(_groq()) and CLAVE not in repr(GroqSTTProvider(CLAVE))
    # Todo lo que el respaldo imprime en una caída con eco de la cabecera.
    local = LocalFalso()
    p = RespaldoProvider(_groq(), local)
    Falso.modo = "eco_auth"
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        _, done = _correr(_turno(p))
    assert CLAVE not in salida.getvalue() and CLAVE not in json.dumps(done.usage), salida.getvalue()


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    print("\nTODO BIEN")
