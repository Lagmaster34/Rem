"""RespaldoProvider — Groq primero y, si falla, Ollama, turno a turno.

Política (ver yoru/remoto.py): por turno. Si Groq da 429, timeout, error de
red o de HTTP ANTES de mandar texto, ese mismo turno lo responde Ollama sin que
el usuario haga nada, y el siguiente vuelve a intentar con Groq. Un 429 con
`retry-after` bloquea Groq hasta que vence. Sin red (sin ruta por defecto) ni
se intenta: directo a Ollama.

Si Groq falla A MITAD de una respuesta (ya mandó texto), no se cambia de
modelo: Ollama empezaría desde cero y el chat y la voz tendrían media respuesta
repetida. Ese error se propaga como siempre (el turno acaba con un error
visible) y el siguiente turno vuelve a intentar con Groq.

VRAM: mientras responde Groq, el modelo de Ollama no se queda en la GPU. Se
carga solo cuando un turno lo necesita (con keep_alive = [llm.groq]
.keep_alive_respaldo, para que una caída larga no lo recargue en cada turno), y
en cuanto Groq vuelve a responder bien, se descarga explícitamente.
"""
import asyncio
from typing import AsyncIterator

from yoru.remoto import Disponibilidad, ErrorRemoto, ocultar_secretos

from .base import Chunk, Done, LLMProvider, Message, ToolSpec


class RespaldoProvider(LLMProvider):
    # Un 429 cuyo retry-after no pasa de esto se espera y se reintenta Groq en
    # vez de ir al respaldo. 0 = nunca (lo normal). chat_sesion lo sube solo en
    # la llamada que cuenta el resultado de una herramienta: la acción ya está
    # hecha y unos segundos de pausa antes de hablar son mejores que cargar
    # Ollama en frío (8-17 s). Pasa porque Groq comprueba el límite por minuto con
    # el pedido entero, antes de descontar lo que sale de su caché (2026-12-01).
    espera_429_max_s = 0.0

    def __init__(self, primario, local):
        self.primario = primario          # GroqProvider
        self.local = local                # OllamaProvider (keep_alive corto)
        self.disponibilidad = Disponibilidad("Groq")
        self.ultimo_turno: dict | None = None
        self._local_usado = False         # ¿lo cargamos nosotros desde la última descarga?
        self._tarea_descarga = None       # referencia viva a la descarga en segundo plano

    @property
    def num_ctx(self):
        # El presupuesto de contexto es el de Ollama (4096): si un turno cae al
        # respaldo, el historial ya cabe. Groq tendría mucho más sitio.
        return self.local.num_ctx

    def precargar(self, system=None, messages=None, tools=None):
        """Con Groq de principal no se precarga Ollama: al revés, se descarga si
        quedó cargado (de una sesión en modo local, p. ej.) para liberar la VRAM.
        Salvo que al arrancar ya no haya red: entonces todos los turnos irán a
        Ollama y se precarga como en modo local (si no, el primer turno pagaba
        la carga en frío: 12,8 s medidos en batería, 2026-11-20)."""
        from yoru.remoto import hay_red
        if not hay_red():
            print("[LLM] sin red al arrancar: se precarga el respaldo local", flush=True)
            self.local.precargar(system, messages, tools)
            self._local_usado = True
            return
        self.local.descargar()
        self._local_usado = False

    async def stream_chat(self, system: str, messages: list[Message],
                          tools: list[ToolSpec] | None = None) -> AsyncIterator[Chunk]:
        motivo = self.disponibilidad.motivo_para_no_intentar()
        esperado = False
        while motivo is None:
            gen = self.primario.stream_chat(system, messages, tools)
            try:
                try:
                    primero = await gen.__anext__()
                except StopAsyncIteration:
                    primero = None
                except ErrorRemoto as e:
                    if (not esperado and e.tipo == "429" and e.retry_after is not None
                            and e.retry_after <= self.espera_429_max_s):
                        print(f"[LLM] Groq: límite por minuto, espero {e.retry_after:.1f} s "
                              f"(tras una herramienta)", flush=True)
                        esperado = True
                        await asyncio.sleep(e.retry_after + 0.2)
                        continue
                    self.disponibilidad.registrar_error(e)
                    motivo = e.resumen()
                except Exception as e:
                    # Cualquier otro fallo ANTES de mandar texto (un bug, una
                    # respuesta rara): ese turno también lo responde Ollama.
                    motivo = ocultar_secretos(f"error inesperado de Groq ({type(e).__name__}: {e})")
                if motivo is None:
                    # Groq respondió: cuenta como éxito YA (el turno puede cortarse
                    # antes del final por el tope de oraciones, que cierra este
                    # generador). Si veníamos de un respaldo, Ollama fuera de la GPU,
                    # en segundo plano (es HTTP bloqueante y no debe frenar el turno).
                    self.ultimo_turno = {"proveedor": "groq", "modelo": self.primario.modelo,
                                         "respaldo": False}
                    self.disponibilidad.registrar_exito()
                    if self._local_usado:
                        self._local_usado = False
                        self._tarea_descarga = asyncio.create_task(asyncio.to_thread(self.local.descargar))
                    if primero is not None:
                        yield self._marcar(primero)
                    async for c in gen:
                        yield self._marcar(c)
                    return
            finally:
                await gen.aclose()

        print(f"[LLM] respaldo local ({self.local.modelo}) para este turno — {motivo}", flush=True)
        self.ultimo_turno = {"proveedor": "ollama", "modelo": self.local.modelo,
                             "respaldo": True, "motivo": motivo}
        self._local_usado = True
        gen = self.local.stream_chat(system, messages, tools)
        try:
            async for c in gen:
                yield self._marcar(c)
        finally:
            await gen.aclose()

    def _marcar(self, c):
        if isinstance(c, Done):
            c.usage = {**(c.usage or {}), **(self.ultimo_turno or {})}
        return c
