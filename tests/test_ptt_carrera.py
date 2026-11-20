"""Carrera de dos ptt_stop a la vez (rem_avatar_server._ptt_detener).

Antes el estado seguía en "grabando" mientras el primer stop esperaba a que el
micrófono se cerrara (await de grabador.detener()); un segundo stop que llegaba
en ese hueco pasaba el chequeo, tomaba _ptt_grabador ya en None y reventaba con
AttributeError. Ahora el primero marca "deteniendo" antes del await.

Sin servidor ni micrófono: un grabador falso que tarda en cerrar y un
_broadcast_ws que solo apunta lo que se habría mandado.

    venv/bin/python tests/test_ptt_carrera.py
"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

from yoru.servidor import rem_avatar_server as srv  # noqa: E402


class GrabadorLento:
    def __init__(self, segundos=0.2, falla=False):
        self.segundos, self.falla, self.cierres = segundos, falla, 0

    def detener(self):
        self.cierres += 1
        time.sleep(self.segundos)
        if self.falla:
            raise OSError("PortAudio se fue")
        return np.zeros(1600, dtype=np.float32)   # 0,1 s: se descarta por corta


def _preparar(grabador):
    enviados = []
    srv._broadcast_ws = lambda msg, *a, **k: enviados.append(msg) or 0
    srv._ptt_estado = "grabando"
    srv._ptt_grabador = grabador
    srv._ptt_auto = None
    srv._ptt_origen = "tecla"
    srv._ptt_tope_handle = None
    return enviados


def test_dos_stop_simultaneos():
    g = GrabadorLento()
    enviados = _preparar(g)

    async def dos():
        return await asyncio.gather(srv._ptt_detener(), srv._ptt_detener(),
                                    return_exceptions=True)
    res = asyncio.run(dos())
    assert all(r is None for r in res), res
    assert g.cierres == 1, g.cierres
    assert srv._ptt_estado == "idle", srv._ptt_estado
    assert srv._ptt_grabador is None
    notas = [m.get("nota") for m in enviados if m.get("tipo") == "ptt_estado"]
    assert "ya se está cerrando el micrófono" in notas, notas
    assert enviados[-1] == {"tipo": "ptt_estado", "estado": "idle", "nota": "grabación muy corta"}, enviados[-1]


def test_stop_desde_otro_hilo_en_el_hueco():
    """Lo mismo que pasa en la app: el segundo stop entra por el loop mientras
    el primero espera al hilo del micrófono."""
    g = GrabadorLento(0.3)
    _preparar(g)

    async def escalonados():
        t1 = asyncio.create_task(srv._ptt_detener())
        await asyncio.sleep(0.1)
        assert srv._ptt_estado == "deteniendo", srv._ptt_estado
        assert srv._ptt_motivo_ocupada() == "todavía cerrando el micrófono"
        await srv._ptt_detener()
        await t1
    asyncio.run(escalonados())
    assert g.cierres == 1
    assert srv._ptt_estado == "idle"


def test_falla_al_cerrar_no_deja_el_estado_colgado():
    g = GrabadorLento(0.05, falla=True)
    enviados = _preparar(g)
    asyncio.run(srv._ptt_detener())
    assert srv._ptt_estado == "idle", srv._ptt_estado
    assert any("falló al cerrar" in (m.get("nota") or "") for m in enviados), enviados


if __name__ == "__main__":
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_"):
            f()
            print(f"ok    {nombre}")
    print("\nTODO BIEN")
