"""GroqProvider — LLMProvider sobre la API de Groq (compatible con OpenAI),
con streaming SSE vía httpx crudo (como OllamaProvider con /api/chat).

Recuperado del historial (se había quitado el 2026-11-04, commit f3c53b2) y
rehecho: sin el SDK `groq` (una dependencia menos; httpx ya está y deja
controlar los timeouts y leer `retry-after`), sin reintentos propios (si falla,
el turno lo responde Ollama: ver respaldo.py) y con errores tipados
(ErrorRemoto) para que el respaldo sepa qué pasó.

Razonamiento: solo se emite `delta.content`. Lo que el modelo razona llega
(si llega) en `delta.reasoning`, que se ignora; además se pide que no se mande
(`include_reasoning: false` / `reasoning_effort: "none"`, por modelo, desde
config.toml [llm.groq.opciones."<modelo>"]) y, por si un modelo lo mete en el
texto, un bloque <think>…</think> al principio se descarta. Nada de eso llega al
chat, a la burbuja ni a la voz.

La API key nunca sale en un log ni en un error (remoto.ocultar_secretos).
"""
import asyncio
import json
import time
from typing import AsyncIterator

import httpx

from yoru.remoto import ErrorRemoto, ocultar_secretos, retry_after_de

from .base import Chunk, Done, LLMProvider, Message, TextDelta, ToolCall, ToolCallChunk, ToolSpec

URL_DEFECTO = "https://api.groq.com/openai/v1"
MODELO_DEFECTO = "qwen/qwen3.8-27b"


def _mensaje_openai(m: Message) -> dict:
    """Un Message en el formato de chat/completions (OpenAI), con las tool calls
    y sus resultados del bucle de herramientas (ver base.Message)."""
    if m.role == "tool":
        return {"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content}
    d = {"role": m.role, "content": m.content}
    if m.tool_calls:
        d["content"] = m.content or None
        d["tool_calls"] = [{"id": c.id, "type": "function", "function": {
            "name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)}}
            for c in m.tool_calls]
    return d


def _log(msg):
    print(ocultar_secretos(msg), flush=True)


class _FiltroPensamiento:
    """Quita un bloque <think>…</think> AL PRINCIPIO del texto, venga como
    venga partido entre chunks. Lo demás pasa tal cual."""

    def __init__(self):
        self._buf = ""
        self._decidido = False
        self._tras_think = False   # tras </think>: quitar el espacio inicial de lo que venga

    def pasar(self, texto: str) -> str:
        if self._decidido:
            if self._tras_think:
                texto = texto.lstrip()
                self._tras_think = not texto
            return texto
        self._buf += texto
        b = self._buf.lstrip()
        if not b:
            return ""
        if "<think>".startswith(b[:7]) and len(b) < 7:
            return ""                        # puede ser el principio de <think>
        if b.startswith("<think>"):
            fin = b.find("</think>")
            if fin < 0:
                return ""                    # sigue pensando: nada sale
            self._decidido = True
            resto = b[fin + len("</think>"):].lstrip()
            self._tras_think = not resto
            return resto
        self._decidido = True
        return self._buf

    def resto(self) -> str:
        """Al terminar: lo retenido que no resultó ser un <think> (texto corto
        que empezaba como "<th…") sale; un <think> sin cerrar, no."""
        if self._decidido or self._buf.lstrip().startswith("<think>"):
            return ""
        return self._buf


class GroqProvider(LLMProvider):
    """El cliente httpx.AsyncClient se crea perezoso y por event loop (mismo
    motivo que en OllamaProvider/ClaudeProvider: un pool atado a un loop ya
    cerrado revienta con "Event loop is closed")."""

    def __init__(self, api_key: str, model: str = MODELO_DEFECTO, base_url: str = URL_DEFECTO,
                 opciones: dict | None = None, num_ctx: int | None = None,
                 timeout_conexion: float = 1.5, timeout_lectura: float = 10.0):
        if not api_key:
            raise ValueError("GroqProvider necesita GROQ_API_KEY (en .env).")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._opciones = dict(opciones or {})
        self._num_ctx = num_ctx
        self._timeout = httpx.Timeout(connect=timeout_conexion, read=timeout_lectura,
                                      write=5.0, pool=2.0)
        self._client: httpx.AsyncClient | None = None
        self._client_loop = None
        self.ultimo_turno: dict | None = None

    @property
    def modelo(self) -> str:
        return self._model

    @property
    def num_ctx(self) -> int | None:
        return self._num_ctx

    def __repr__(self):   # nunca la key
        return f"GroqProvider(model={self._model!r}, base_url={self._base_url!r})"

    def _obtener_cliente(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._client is None or self._client_loop is not loop:
            self._client = httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout,
                headers={"Authorization": f"Bearer {self._api_key}"})
            self._client_loop = loop
        return self._client

    def _payload(self, system, messages, tools):
        p = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}]
                        + [_mensaje_openai(m) for m in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
            **self._opciones,
        }
        if tools:
            p["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.parameters}}
                for t in tools]
        return p

    async def stream_chat(self, system: str, messages: list[Message],
                          tools: list[ToolSpec] | None = None) -> AsyncIterator[Chunk]:
        self.ultimo_turno = {"proveedor": "groq", "modelo": self._model}
        cliente = self._obtener_cliente()
        t0 = time.perf_counter()
        try:
            req = cliente.build_request("POST", "/chat/completions",
                                        json=self._payload(system, messages, tools))
            resp = await cliente.send(req, stream=True)
        except httpx.TimeoutException as e:
            raise ErrorRemoto("timeout", f"Groq no respondió a tiempo ({type(e).__name__})") from None
        except httpx.TransportError as e:
            raise ErrorRemoto("red", f"sin conexión con Groq ({type(e).__name__}: {e})") from None

        if resp.status_code != 200:
            cuerpo = (await resp.aread()).decode("utf-8", "replace")
            await resp.aclose()
            try:
                detalle = json.loads(cuerpo).get("error", {}).get("message", cuerpo)
            except (ValueError, AttributeError):
                detalle = cuerpo
            detalle = str(detalle)[:200]
            if resp.status_code == 429:
                raise ErrorRemoto("429", f"Groq: límite de uso ({detalle})",
                                  retry_after=retry_after_de(resp.headers), status=429)
            tipo = "auth" if resp.status_code in (401, 403) else "http"
            raise ErrorRemoto(tipo, f"Groq HTTP {resp.status_code}: {detalle}", status=resp.status_code)

        filtro = _FiltroPensamiento()
        parciales: dict[int, dict] = {}
        fin = None
        usage = {}
        t_primero = None
        emitido = False
        try:
            async for linea in resp.aiter_lines():
                if not linea.startswith("data:"):
                    continue
                dato = linea[5:].strip()
                if dato == "[DONE]":
                    fin = fin or "stop"
                    break
                try:
                    chunk = json.loads(dato)
                except ValueError:
                    continue
                u = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage")
                if u:
                    usage = u
                if chunk.get("error"):
                    raise ErrorRemoto("http", f"Groq: {str(chunk['error'])[:200]}", con_texto=emitido)
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    texto = filtro.pasar(delta.get("content") or "")
                    if texto:
                        if t_primero is None:
                            t_primero = time.perf_counter()
                        emitido = True
                        yield TextDelta(texto)
                    for tc in delta.get("tool_calls") or []:
                        acc = parciales.setdefault(tc.get("index", 0),
                                                   {"id": None, "name": None, "arguments": ""})
                        acc["id"] = tc.get("id") or acc["id"]
                        f = tc.get("function") or {}
                        acc["name"] = f.get("name") or acc["name"]
                        acc["arguments"] += f.get("arguments") or ""
                    if choice.get("finish_reason"):
                        fin = choice["finish_reason"]
        except httpx.TimeoutException:
            raise ErrorRemoto("timeout", "Groq dejó de mandar la respuesta", con_texto=emitido) from None
        except httpx.TransportError as e:
            raise ErrorRemoto("red", f"se cortó la conexión con Groq ({type(e).__name__})",
                              con_texto=emitido) from None
        finally:
            await resp.aclose()
        if fin is None:
            # Ni finish_reason ni [DONE]: la conexión se cerró a medias.
            raise ErrorRemoto("red", "la respuesta de Groq llegó cortada", con_texto=emitido)

        resto = filtro.resto()
        if resto:
            emitido = True
            yield TextDelta(resto)
        for d in parciales.values():
            try:
                args = json.loads(d["arguments"]) if d["arguments"] else {}
            except ValueError:
                args = {}
            yield ToolCallChunk(ToolCall(id=d["id"] or "", name=d["name"] or "", arguments=args))

        total = time.perf_counter() - t0
        comp = usage.get("completion_tokens")
        t_comp = usage.get("completion_time")
        tok_s = (comp / t_comp) if comp and t_comp else None
        ttft = (t_primero - t0) if t_primero else None
        # Los tokens de la caché de Groq no cuentan para el límite por minuto
        # (docs de Groq, "Prompt caching"): importa saber cuántos lo son.
        cacheados = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        _log(f"[Groq] {self._model} | prompt: {usage.get('prompt_tokens', '?')} tok"
             + (f" ({cacheados} de caché)" if cacheados is not None else "") + " | generación: "
             f"{comp if comp is not None else '?'} tok"
             + (f", {tok_s:.0f} tok/s" if tok_s else "")
             + (f" | 1er texto {ttft * 1000:.0f}ms" if ttft else "") + f" | total {total * 1000:.0f}ms")
        yield Done(reason=fin, usage={
            "proveedor": "groq", "modelo": self._model,
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": comp,
            "tok_s": tok_s, "primer_texto_ms": ttft * 1000 if ttft else None,
            "total_ms": total * 1000,
        })
