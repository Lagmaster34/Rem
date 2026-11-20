"""Lo común a los servicios remotos (Groq para el LLM y el STT): sus errores,
cuándo no vale la pena ni intentarlo (sin red, o un 429 con retry-after que no
ha vencido) y cómo nunca sacar una API key a un log o a un mensaje de error.

Política de respaldo (la usan yoru/llm/respaldo.py y yoru/stt/respaldo.py):
POR TURNO. Si el servicio falla (429, timeout, error de red o HTTP), ESE turno
lo atiende lo local y el siguiente vuelve a intentar con el remoto. Única
excepción: un 429 con `retry-after` bloquea el remoto hasta que vence. Sin red
(no hay ruta por defecto) no se intenta: directo a lo local, sin esperar ningún
timeout.
"""
import os
import re
import threading
import time

# Variables de entorno con secretos: su valor nunca puede salir en un texto.
_VARIABLES_SECRETAS = ("GROQ_API_KEY", "ANTHROPIC_API_KEY")
_RE_CLAVE = re.compile(r"\b(gsk_|sk-ant-)[A-Za-z0-9_\-]{8,}")


def ocultar_secretos(texto) -> str:
    """El texto sin ninguna API key: ni el valor exacto de las variables de
    entorno secretas, ni nada con forma de key de Groq/Anthropic."""
    t = str(texto)
    for var in _VARIABLES_SECRETAS:
        v = os.environ.get(var, "").strip()
        if len(v) >= 8:
            t = t.replace(v, f"<{var}>")
    return _RE_CLAVE.sub(lambda m: m.group(1) + "***", t)


class ErrorRemoto(Exception):
    """Fallo de un servicio remoto. `tipo`: "429" | "red" | "timeout" | "http"
    | "auth". `retry_after`: segundos (solo en un 429 que lo trae).
    `con_texto`: el fallo llegó después de haber entregado parte de la
    respuesta (ahí ya no se puede responder con otro modelo sin duplicar)."""

    def __init__(self, tipo: str, mensaje: str, retry_after: float | None = None,
                 status: int | None = None, con_texto: bool = False):
        super().__init__(ocultar_secretos(mensaje))
        self.tipo = tipo
        self.retry_after = retry_after
        self.status = status
        self.con_texto = con_texto
        self.no_reintentar = True   # ver llm/_retry.py

    def resumen(self) -> str:
        extra = f", reintentar en {self.retry_after:.0f} s" if self.retry_after else ""
        return f"{self.tipo}{extra}: {self}"


def _ruta_por_defecto(archivo_v4="/proc/net/route", archivo_v6="/proc/net/ipv6_route") -> bool:
    """¿Hay una ruta por defecto (IPv4 o IPv6)? Sin red (wifi apagado, cable
    fuera, avión) no la hay, y saberlo cuesta microsegundos: no hace falta
    esperar a que venza un timeout de conexión. Con ruta pero sin salida a
    internet, lo decide el timeout de conexión corto de cada cliente."""
    try:
        with open(archivo_v4) as f:
            next(f, None)
            for linea in f:
                campos = linea.split()
                if len(campos) > 2 and campos[1] == "00000000" and campos[2] != "00000000":
                    return True
    except OSError:
        return True   # sin /proc: no se puede saber, se intenta
    try:
        with open(archivo_v6) as f:
            for linea in f:
                campos = linea.split()
                # destino ::/0 con un siguiente salto distinto de ::, y no "lo"
                if (len(campos) >= 10 and campos[0] == "0" * 32 and campos[1] == "00"
                        and campos[4] != "0" * 32 and campos[9] != "lo"):
                    return True
    except OSError:
        pass
    return False


def hay_red() -> bool:
    # REM_SIN_RED=1 fuerza "sin red" (pruebas): mismo camino que un cable fuera.
    if os.environ.get("REM_SIN_RED", "").strip() in ("1", "true", "si", "sí"):
        return False
    return _ruta_por_defecto()


class Disponibilidad:
    """Estado de un servicio remoto entre turnos: hasta cuándo no intentarlo
    (retry-after de un 429) y el último fallo, para los logs. Hilo-seguro: el
    STT lo usa desde hilos de asyncio.to_thread."""

    def __init__(self, nombre: str):
        self.nombre = nombre
        self._lock = threading.Lock()
        self._bloqueado_hasta = 0.0
        self.ultimo_error: str | None = None

    def motivo_para_no_intentar(self) -> str | None:
        """None = se puede intentar. Si no, por qué va directo a lo local."""
        if not hay_red():
            return "sin red"
        with self._lock:
            falta = self._bloqueado_hasta - time.monotonic()
        if falta > 0:
            return f"429: {self.nombre} pidió esperar ({falta:.0f} s más)"
        return None

    def registrar_error(self, e: ErrorRemoto) -> None:
        with self._lock:
            self.ultimo_error = e.resumen()
            if e.tipo == "429" and e.retry_after:
                self._bloqueado_hasta = max(self._bloqueado_hasta, time.monotonic() + e.retry_after)

    def registrar_exito(self) -> None:
        with self._lock:
            self.ultimo_error = None


def retry_after_de(cabeceras) -> float | None:
    """Segundos de `retry-after` (Groq lo manda en segundos), o None."""
    v = cabeceras.get("retry-after") if cabeceras is not None else None
    try:
        return max(0.0, float(v)) if v is not None else None
    except (TypeError, ValueError):
        return None
