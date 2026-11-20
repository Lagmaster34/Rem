"""GroqSTTProvider — Whisper (large-v3-turbo) por la API de Groq.

Recuperado del historial (quitado el 2026-11-04, f3c53b2) y rehecho sobre httpx
(sin el SDK `groq`), con timeouts cortos y errores tipados (ErrorRemoto) para
que respaldo.py caiga a faster-whisper local.

El `initial_prompt` técnico del local tiene equivalente: el parámetro `prompt`
de la API (mismo texto, [stt.groq].initial_prompt o, si no hay, el de
[stt.local]). No hay `vad_filter`: el silencio ya lo descarta el veredicto de
stt/analisis.py antes de transcribir, y las frases que Whisper se inventa, el
filtro de después (es_inventada).
"""
import io
import time

import httpx
import numpy as np
import soundfile as sf

from yoru.remoto import ErrorRemoto, ocultar_secretos, retry_after_de

from .base import SAMPLE_RATE, STTProvider

URL_DEFECTO = "https://api.groq.com/openai/v1"


class GroqSTTProvider(STTProvider):
    def __init__(self, api_key, model="whisper-large-v3-turbo", language="es",
                 initial_prompt=None, base_url=URL_DEFECTO,
                 timeout_conexion=1.5, timeout_lectura=10.0):
        if not api_key:
            raise RuntimeError("GroqSTTProvider necesita GROQ_API_KEY (en .env).")
        self._api_key = api_key
        self.model = model
        self.language = language
        self.initial_prompt = initial_prompt or None
        self._base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(connect=timeout_conexion, read=timeout_lectura,
                                      write=5.0, pool=2.0)
        self._cliente: httpx.Client | None = None

    def __repr__(self):
        return f"GroqSTTProvider(model={self.model!r})"

    def _obtener_cliente(self):
        if self._cliente is None:
            self._cliente = httpx.Client(base_url=self._base_url, timeout=self._timeout,
                                         headers={"Authorization": f"Bearer {self._api_key}"})
        return self._cliente

    def transcribir(self, audio: np.ndarray) -> str:
        # FLAC y no WAV: la mitad de bytes, y la subida pesa. Medido 2026-11-20 con la
        # misma frase de 4,1 s (6 peticiones de cada): WAV 107 KB, mediana ~2,4 s;
        # FLAC 56 KB, ~1,3 s. Sin pérdida (mismo texto).
        buf = io.BytesIO()
        sf.write(buf, np.asarray(audio, dtype=np.float32), SAMPLE_RATE, format="FLAC", subtype="PCM_16")
        datos = {"model": self.model, "language": self.language, "response_format": "json",
                 "temperature": "0"}
        if self.initial_prompt:
            datos["prompt"] = self.initial_prompt
        t0 = time.perf_counter()
        try:
            r = self._obtener_cliente().post(
                "/audio/transcriptions", data=datos,
                files={"file": ("audio.flac", buf.getvalue(), "audio/flac")})
        except httpx.TimeoutException as e:
            raise ErrorRemoto("timeout", f"Groq STT no respondió a tiempo ({type(e).__name__})") from None
        except httpx.TransportError as e:
            raise ErrorRemoto("red", f"sin conexión con Groq STT ({type(e).__name__}: {e})") from None
        if r.status_code != 200:
            try:
                detalle = r.json().get("error", {}).get("message", r.text)
            except ValueError:
                detalle = r.text
            detalle = str(detalle)[:200]
            if r.status_code == 429:
                raise ErrorRemoto("429", f"Groq STT: límite de uso ({detalle})",
                                  retry_after=retry_after_de(r.headers), status=429)
            raise ErrorRemoto("auth" if r.status_code in (401, 403) else "http",
                              f"Groq STT HTTP {r.status_code}: {detalle}", status=r.status_code)
        try:
            texto = (r.json().get("text") or "").strip()
        except (ValueError, AttributeError) as e:   # UnicodeDecodeError es ValueError
            raise ErrorRemoto("http", f"Groq STT: respuesta ilegible ({type(e).__name__})") from None
        print(ocultar_secretos(f"  [STT] Groq {self.model}: {time.perf_counter() - t0:.2f}s"), flush=True)
        return texto
