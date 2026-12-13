"""OllamaProvider — implementación del contrato LLMProvider sobre la API
*nativa* de Ollama (`/api/chat`), no la compatible con OpenAI
(`/v1/chat/completions`): esa no acepta `think` ni `keep_alive`, y ambos son
imprescindibles acá (ver más abajo). Streaming NDJSON real vía httpx.

`num_gpu` (config.toml → [llm.ollama], con la tabla medida en esta máquina)
decide cuántas capas van a GPU; 99 = todo el modelo, ~3,6 GB de los 4 GB de la
RTX 3050.
"""
import asyncio
import json
import re
import subprocess
import uuid
from typing import AsyncIterator

import httpx

from . import _energia
from ._retry import reintentar_con_backoff
from .base import Chunk, Done, LLMProvider, Message, TextDelta, ToolCall, ToolCallChunk, ToolSpec

_MAX_REINTENTOS = 3
_BASE_URL_DEFAULT = "http://127.0.0.1:11434"
_MODELO_DEFAULT = "hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M"
_KEEP_ALIVE_DEFAULT = 0
# Sampling recomendado por el autor del modelo para modo no-thinking.
_OPTIONS_DEFAULT = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "num_ctx": 8192}

MENSAJE_SIN_VRAM = "Sin VRAM: cierra apps que usen la GPU o baja num_gpu en config.toml"
_RE_OOM = re.compile(r"cudaMalloc|out of memory", re.IGNORECASE)


class SinVRAMError(RuntimeError):
    """Ollama devolvió 500 porque no le cupo el modelo en la GPU. Su str() es el
    mensaje para el usuario (el panel del chat lo muestra tal cual). No se
    reintenta: la VRAM no se libera sola en 1-4 s."""
    no_reintentar = True

    def __init__(self, detalle: str = ""):
        super().__init__(MENSAJE_SIN_VRAM)
        self.detalle = detalle


def _oom_en_log_de_ollama(segundos: int = 30) -> str | None:
    """Busca cudaMalloc / out of memory en el log del servicio de Ollama de los
    últimos segundos: el cuerpo del 500 no siempre trae la causa (a veces es
    solo "llama runner process has terminated"). De mejor esfuerzo: sin
    journalctl o sin permisos devuelve None."""
    try:
        r = subprocess.run(["journalctl", "-u", "ollama", "--since", f"-{segundos}s",
                            "--no-pager", "-o", "cat"],
                           capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    lineas = [l for l in r.stdout.splitlines() if _RE_OOM.search(l)]
    return lineas[-1].strip() if lineas else None


def _error_http(status: int, cuerpo: str) -> Exception:
    """Traduce una respuesta de error de /api/chat. Un 500 con OOM de CUDA (en el
    cuerpo o en el log de Ollama) es SinVRAMError; lo demás, un error con el
    cuerpo incluido (antes se perdía: con stream=True raise_for_status() no lo lee)."""
    if status == 500:
        if _RE_OOM.search(cuerpo):
            return SinVRAMError(cuerpo.strip())
        linea = _oom_en_log_de_ollama()
        if linea:
            return SinVRAMError(linea)
    return RuntimeError(f"Ollama respondió {status}: {cuerpo.strip()[:300]}")


def _mensaje_ollama(m: Message) -> dict:
    """Un Message en el formato de /api/chat: argumentos de las tool calls como
    dict (no string JSON) y el resultado con `tool_name` (docs de Ollama,
    "Tool calling"); esta API no usa ids."""
    if m.role == "tool":
        return {"role": "tool", "tool_name": m.tool_name, "content": m.content}
    d = {"role": m.role, "content": m.content}
    if m.tool_calls:
        d["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}}
                           for c in m.tool_calls]
    return d


class OllamaProvider(LLMProvider):
    """Mismo patrón de cliente perezoso por loop que ClaudeProvider (ver la
    nota ahí): httpx.AsyncClient queda atado al loop en el que
    abrió su primera conexión real, así que se recrea si el loop cambió."""

    def __init__(self, base_url: str = _BASE_URL_DEFAULT, model: str = _MODELO_DEFAULT,
                 keep_alive=_KEEP_ALIVE_DEFAULT, options: dict | None = None,
                 timeout: float = 60.0):
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._keep_alive = keep_alive
        self._options = {**_OPTIONS_DEFAULT, **(options or {})}
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None
        self._client_loop: asyncio.AbstractEventLoop | None = None
        # Qué respondió el último turno (lo lee el servidor para la interfaz).
        self.ultimo_turno: dict | None = None

    @property
    def modelo(self) -> str:
        return self._model

    def esta_cargado(self) -> bool:
        """¿El modelo está en memoria de Ollama ahora mismo? (/api/ps)."""
        try:
            ps = httpx.get(f"{self._base_url}/api/ps", timeout=2.0).json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return False
        return any(self._model in (m.get("name"), m.get("model")) for m in ps)

    def _ceder_gpu(self):
        """La voz Qwen (yoru/voz/qwen_cliente.py) ocupa ~3 GB de la GPU y con
        ella Ollama no carga: antes de cargar, se le pide que la suelte (las
        voces Qwen hablan con Piper mientras tanto). Bloqueante."""
        try:
            from yoru.voz import qwen_cliente
            qwen_cliente.ceder_gpu(self._keep_alive)
        except Exception as e:
            print(f"[Ollama] no se pudo liberar la GPU de la voz Qwen ({type(e).__name__}: {e})", flush=True)

    def descargar(self) -> bool:
        """Saca el modelo de la VRAM si está cargado (keep_alive 0). No lo carga
        si no lo estaba: primero mira /api/ps. Devuelve True si lo descargó.
        Bloqueante: desde asyncio, con asyncio.to_thread()."""
        if not self.esta_cargado():
            self._gpu_devuelta()
            return False
        try:
            httpx.post(f"{self._base_url}/api/generate",
                       json={"model": self._model, "keep_alive": 0}, timeout=15.0)
        except httpx.HTTPError as e:
            print(f"[Ollama] no se pudo descargar el modelo ({type(e).__name__})", flush=True)
            return False
        print("[Ollama] modelo descargado de la VRAM", flush=True)
        self._gpu_devuelta()
        return True

    @staticmethod
    def _gpu_devuelta():
        try:
            from yoru.voz import qwen_cliente
            qwen_cliente.gpu_devuelta()
        except Exception:
            pass

    @property
    def num_ctx(self) -> int | None:
        """Tamaño del contexto: chat_sesion recorta el historial para caber
        (ver tokens_contexto.py). Los providers sin este atributo no recortan."""
        return self._options.get("num_ctx")

    def _obtener_cliente(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._client is None or self._client_loop is not loop:
            self._client = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout)
            self._client_loop = loop
        return self._client

    def precargar(self, system: str | None = None, messages: list[Message] | None = None,
                  tools: list[ToolSpec] | None = None) -> None:
        """Carga el modelo en memoria para que el primer turno real no pague la
        carga (medido: ~6,7s en frío). Sincrónico, pensado para un hilo de fondo
        al arrancar (ver llm.precargar_provider()).

        Sin `system`: petición a /api/chat con `messages` vacío — Ollama carga el
        modelo y responde done_reason="load", sin evaluar nada.

        Con `system` (+ `messages`/`tools`): además evalúa ese prefijo, para que
        quede en la caché KV de Ollama y el primer turno real solo pague lo que
        viene después (ver chat_sesion.precargar_prefijo()). Arma el payload con
        el MISMO código que stream_chat() (_payload()) y le agrega un mensaje de
        usuario de relleno: la caché se reusa por prefijo de tokens, así que
        todo lo anterior a ese relleno tiene que ser idéntico byte a byte a lo
        que manda un turno real — system, tools y mensajes incluidos. Genera un
        solo token (num_predict=1), que se descarta.

        Las `options` de carga (num_gpu, num_ctx...) y el keep_alive tienen que
        ser EXACTAMENTE los de las peticiones reales: Ollama recarga el modelo
        si cambia cualquiera de ellas — por eso se reusa self._options tal cual
        (num_predict no es opción de carga, no provoca recarga)."""
        import time
        self._ceder_gpu()
        t0 = time.perf_counter()
        if system is None:
            payload = {"model": self._model, "messages": [], "think": False,
                       "keep_alive": self._keep_alive, "stream": False,
                       "options": self._options}
        else:
            relleno = Message(role="user", content="hola")
            payload = self._payload(system, [*(messages or []), relleno], tools, stream=False)
            payload["options"] = {**self._options, "num_predict": 1}
        resp = httpx.post(f"{self._base_url}/api/chat", json=payload, timeout=120.0)
        resp.raise_for_status()
        data = resp.json()
        prefijo = ""
        if system is not None:
            prefijo = (f", prefijo evaluado: {data.get('prompt_eval_count')} tok en "
                       f"{(data.get('prompt_eval_duration') or 0) / 1e6:.0f}ms")
        print(f"[Ollama] modelo precargado en {time.perf_counter() - t0:.1f}s "
              f"(keep_alive={self._keep_alive!r}, num_gpu={self._options.get('num_gpu')}{prefijo})",
              flush=True)

    def _payload(self, system: str, messages: list[Message],
                 tools: list[ToolSpec] | None, stream: bool) -> dict:
        """Cuerpo de /api/chat. Compartido por stream_chat() y precargar(): la
        precarga del prefijo solo sirve si lo serializa idéntico."""
        # El system prompt en /api/chat va como un mensaje con rol "system"
        # dentro del array, no como parámetro de nivel superior (a diferencia
        # de Claude) — el contrato lo recibe aparte igual, la conversión pasa
        # acá adentro.
        payload_messages = [{"role": "system", "content": system}]
        payload_messages += [_mensaje_ollama(m) for m in messages]

        payload = {
            "model": self._model,
            "messages": payload_messages,
            # think=false: con el thinking activo el modelo genera cientos de
            # tokens de razonamiento antes de responder — inviable para un
            # asistente hablado (verificado en vivo). No es configurable a
            # propósito, a diferencia de keep_alive/options más abajo.
            "think": False,
            "keep_alive": self._keep_alive,
            "stream": stream,
            "options": self._options,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]
        return payload

    async def stream_chat(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
    ) -> AsyncIterator[Chunk]:
        self.ultimo_turno = {"proveedor": "ollama", "modelo": self._model}
        await asyncio.to_thread(self._ceder_gpu)
        client = self._obtener_cliente()
        payload = self._payload(system, messages, tools, stream=True)

        async def _conectar():
            req = client.build_request("POST", "/api/chat", json=payload)
            resp = await client.send(req, stream=True)
            if resp.status_code >= 400:
                cuerpo = (await resp.aread()).decode("utf-8", "replace")
                await resp.aclose()
                error = await asyncio.to_thread(_error_http, resp.status_code, cuerpo)
                if isinstance(error, SinVRAMError):
                    print(f"[Ollama] 500 por falta de VRAM: {error.detalle}", flush=True)
                raise error
            return resp

        # Igual que en Claude: el retry solo cubre conectar y obtener el
        # stream, no una respuesta que ya empezó a llegar y se corta a mitad
        # de camino (ver llm/_retry.py).
        resp = await reintentar_con_backoff(_conectar, _MAX_REINTENTOS, "Ollama")

        finish_reason = None
        usage: dict = {}
        gpu_inicio_task = None  # estado de la GPU al llegar el primer token (ver _energia)

        try:
            async for linea in resp.aiter_lines():
                if not linea.strip():
                    continue
                data = json.loads(linea)

                mensaje = data.get("message") or {}
                contenido = mensaje.get("content")
                if contenido:
                    if gpu_inicio_task is None:
                        # nvidia-smi tarda decenas de ms: en un hilo, sin frenar el stream.
                        gpu_inicio_task = asyncio.create_task(asyncio.to_thread(_energia.estado_gpu))
                    yield TextDelta(contenido)

                # A diferencia de Claude, acá los tool_calls llegan
                # completos (argumentos ya como dict), sin fragmentar entre
                # chunks — más simple, no hace falta acumular ni parsear.
                # La API nativa tampoco manda un id por tool call, así que se
                # genera uno acá para cumplir el contrato normalizado.
                for tc in mensaje.get("tool_calls") or []:
                    funcion = tc.get("function", {})
                    yield ToolCallChunk(ToolCall(
                        id=uuid.uuid4().hex,
                        name=funcion.get("name", ""),
                        arguments=funcion.get("arguments") or {},
                    ))

                if data.get("done"):
                    finish_reason = data.get("done_reason")
                    usage = {
                        "prompt_eval_count": data.get("prompt_eval_count"),
                        "eval_count": data.get("eval_count"),
                        "load_duration_ms": (data.get("load_duration") or 0) / 1e6,
                        "prompt_eval_duration_ms": (data.get("prompt_eval_duration") or 0) / 1e6,
                        "eval_duration_ms": (data.get("eval_duration") or 0) / 1e6,
                        "total_duration_ms": (data.get("total_duration") or 0) / 1e6,
                    }
                    # Sin `break`: el servidor cierra el body de la respuesta
                    # justo después de la línea con done=true, así que dejar
                    # que aiter_lines() termine sola evita abandonarla a
                    # mitad de iteración — un generador async abandonado (en
                    # vez de agotado) necesita un athrow(GeneratorExit) de
                    # limpieza que asyncio programa como Task aparte; si el
                    # loop ya cerró para cuando el GC lo recolecta, esa Task
                    # se destruye a mitad de camino ("Task was destroyed but
                    # it is pending!") — reproducido y confirmado así.
        finally:
            await resp.aclose()

        # Con keep_alive=0 el modelo se recarga en cada turno — medir carga
        # aparte de generación es lo que permite decidir después si compensa
        # (la hipótesis es que la caché de páginas del sistema lo hace rápido,
        # pero hay que verlo medido, no asumido).
        eval_ms = usage.get('eval_duration_ms', 0)
        tok_s = usage.get('eval_count', 0) / (eval_ms / 1000) if eval_ms else 0
        # Alimentación y estado de la GPU van SIEMPRE junto a los tok/s: sin ese
        # dato una medición no es comparable con otra (batería => P5 => ~6,6 tok/s).
        gpu_inicio = await gpu_inicio_task if gpu_inicio_task else None
        gpu_fin = await asyncio.to_thread(_energia.estado_gpu)
        energia = _energia.estado_alimentacion()
        if usage:
            usage["energia"] = energia
            usage["gpu_pstate_inicio"] = (gpu_inicio or {}).get("pstate")
            usage["gpu_pstate_fin"] = (gpu_fin or {}).get("pstate")
            usage["gpu_mem_mhz_fin"] = (gpu_fin or {}).get("mem_mhz")
        print(f"[Ollama] carga del modelo: {usage.get('load_duration_ms', 0):.0f}ms | "
              f"prompt: {usage.get('prompt_eval_count', 0)} tok en {usage.get('prompt_eval_duration_ms', 0):.0f}ms | "
              f"generación: {eval_ms:.0f}ms "
              f"({usage.get('eval_count', 0)} tokens, {tok_s:.1f} tok/s) | "
              f"total: {usage.get('total_duration_ms', 0):.0f}ms | "
              f"energía: {energia} | {_energia.formatear_gpu(gpu_inicio, gpu_fin)}")

        yield Done(reason=finish_reason, usage=usage or None)
