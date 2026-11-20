"""RespaldoSTT — Groq primero y, si falla, faster-whisper local, por grabación.

Misma política que el LLM (yoru/remoto.py): si Groq da 429, timeout, error de
red o de HTTP, ESA grabación la transcribe el local, y la siguiente vuelve a
intentar con Groq (salvo un 429 con retry-after, que bloquea hasta que vence).
Sin red, directo al local.

El local se precarga igual (RAM, no VRAM: va en CPU) para que el respaldo no
pague la carga del modelo justo cuando hace falta.

La transcripción adelantada (la que esconde los ~1,5 s del Whisper local dentro
del silencio de fin de frase) solo tiene sentido con el local: con Groq la de
verdad tarda ~0,3-0,6 s y adelantarla gastaría dos peticiones por frase. Si ese
momento Groq está disponible, no se adelanta; si no, la adelanta el local.
"""
from yoru.remoto import Disponibilidad, ErrorRemoto, ocultar_secretos

from .base import STTProvider


class RespaldoSTT(STTProvider):
    def __init__(self, primario, local):
        self.primario = primario
        self.local = local
        self.disponibilidad = Disponibilidad("Groq STT")
        self.ultimo_proveedor = None   # "groq" | "local (respaldo: …)", para el log del PTT

    def __repr__(self):
        return f"RespaldoSTT({self.primario!r} -> {self.local!r})"

    @property
    def initial_prompt(self):
        return self.local.initial_prompt

    def precargar(self) -> None:
        self.local.precargar()

    def transcribir_adelantada(self, audio, cancelar=None):
        if self.disponibilidad.motivo_para_no_intentar() is None:
            return None
        return self.local.transcribir_adelantada(audio, cancelar)

    def transcribir(self, audio) -> str:
        motivo = self.disponibilidad.motivo_para_no_intentar()
        if motivo is None:
            try:
                texto = self.primario.transcribir(audio)
                self.disponibilidad.registrar_exito()
                self.ultimo_proveedor = "groq"
                return texto
            except ErrorRemoto as e:
                self.disponibilidad.registrar_error(e)
                motivo = e.resumen()
            except Exception as e:
                # Cualquier otro fallo de Groq (un bug, una respuesta rara): mejor
                # transcribir en local que perder lo que se dijo.
                motivo = ocultar_secretos(f"error inesperado de Groq ({type(e).__name__}: {e})")
        print(f"  [STT] respaldo local para esta grabación — {motivo}", flush=True)
        self.ultimo_proveedor = f"local (respaldo: {motivo})"
        return self.local.transcribir(audio)
