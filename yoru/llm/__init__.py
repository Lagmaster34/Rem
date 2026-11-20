"""Capa de abstracción de LLM: contrato común (base.py) + un provider por
backend (local.py = Ollama, groq.py, claude.py, echo.py; respaldo.py = Groq
con respaldo local por turno). get_provider() decide cuál instanciar
según configuración, sin que el resto del código sepa cuál es."""
import os

from yoru import config as _config

from .base import Chunk, Done, LLMProvider, Message, TextDelta, ToolCall, ToolCallChunk, ToolSpec
from .sentence_splitter import dividir_en_oraciones

__all__ = [
    "Chunk", "Done", "LLMProvider", "Message", "TextDelta",
    "ToolCall", "ToolCallChunk", "ToolSpec", "get_provider",
    "dividir_en_oraciones", "precargar_provider", "MODOS_LLM", "proveedor_configurado",
]


def _leer_config_llm() -> dict:
    return dict(_config.leer_config_toml().get("llm", {}))


# Modos que se eligen desde el panel (preferencias "proveedores".llm) o
# config.toml [llm].provider. "claude" y "echo" siguen valiendo, pero solo por
# config/entorno.
MODOS_LLM = ("groq_respaldo", "ollama", "groq")


def proveedor_configurado() -> str:
    """Precedencia: REM_LLM_PROVIDER (env) > preferencias del panel >
    config.toml [llm].provider > "groq_respaldo"."""
    env = os.environ.get("REM_LLM_PROVIDER", "").strip().lower()
    if env:
        return env
    try:
        from yoru import preferencias
        # Solo si se eligió en el panel: si no, config.toml (que puede decir
        # "claude", que el panel no ofrece).
        if "llm" in preferencias.propias().get("proveedores", []):
            return preferencias.obtener("proveedores")["llm"]
    except Exception as e:   # un preferencias.json roto no deja sin chat
        print(f"[LLM] preferencias ilegibles, se usa config.toml ({e})", flush=True)
    return str(_leer_config_llm().get("provider", "groq_respaldo")).strip().lower()


def _ollama(keep_alive=None):
    from .local import OllamaProvider
    c = dict(_leer_config_llm().get("ollama", {}))
    return OllamaProvider(
        base_url=str(c.get("base_url", "http://127.0.0.1:11434")),
        model=str(c.get("model", "hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M")),
        keep_alive=c.get("keep_alive", 0) if keep_alive is None else keep_alive,
        options={
            "temperature": c.get("temperature", 0.7),
            "top_p": c.get("top_p", 0.8),
            "top_k": c.get("top_k", 20),
            "min_p": c.get("min_p", 0),
            "num_ctx": c.get("num_ctx", 8192),
            "num_gpu": c.get("num_gpu", 28),
        },
    )


def config_groq() -> dict:
    return dict(_leer_config_llm().get("groq", {}))


def _groq():
    from .groq import GroqProvider, MODELO_DEFECTO, URL_DEFECTO
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Proveedor 'groq' seleccionado pero falta GROQ_API_KEY en .env.")
    c = config_groq()
    modelo = str(c.get("model", MODELO_DEFECTO))
    # Opciones por modelo (razonamiento, temperatura...): [llm.groq.opciones."<id>"].
    opciones = dict(c.get("opciones", {}).get(modelo, {}))
    opciones.setdefault("temperature", c.get("temperature", 0.7))
    opciones.setdefault("max_completion_tokens", int(c.get("max_tokens", 400)))
    return GroqProvider(
        api_key=api_key, model=modelo,
        # REM_GROQ_URL: para pruebas (un servidor falso que da 429, p. ej.).
        base_url=os.environ.get("REM_GROQ_URL", "").strip() or str(c.get("base_url", URL_DEFECTO)),
        opciones=opciones, num_ctx=int(c.get("num_ctx", 8192)),
        timeout_conexion=float(c.get("timeout_conexion_s", 1.5)),
        timeout_lectura=float(c.get("timeout_lectura_s", 10)),
    )


def get_provider(proveedor: str | None = None) -> LLMProvider:
    """Decide qué LLMProvider instanciar (ver proveedor_configurado()).
    Falla acá (al arrancar) si falta la API key del provider elegido, en vez
    de dejar que reviente recién en la primera petición."""
    proveedor = proveedor or proveedor_configurado()
    llm_config = _leer_config_llm()

    if proveedor == "groq_respaldo":
        from .respaldo import RespaldoProvider
        return RespaldoProvider(
            _groq(), _ollama(keep_alive=config_groq().get("keep_alive_respaldo", "5m")))

    if proveedor == "groq":
        return _groq()

    if proveedor == "claude":
        from .claude import ClaudeProvider
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "Proveedor 'claude' seleccionado pero falta ANTHROPIC_API_KEY en el "
                "entorno (revisá tu .env)."
            )
        claude_config = dict(llm_config.get("claude", {}))
        return ClaudeProvider(
            api_key=api_key,
            model=str(claude_config.get("model", "claude-sonnet-5")),
            max_tokens=int(claude_config.get("max_tokens", 1024)),
        )

    if proveedor == "ollama":
        return _ollama()

    if proveedor == "echo":
        from .echo import EchoProvider
        return EchoProvider()

    raise ValueError(
        f"Proveedor de LLM desconocido: '{proveedor}'. "
        "Implementados: 'groq_respaldo', 'groq', 'ollama', 'claude', 'echo'."
    )


def precargar_provider(system: str | None = None, messages: list | None = None,
                       tools: list | None = None) -> None:
    """Deja el provider activo "caliente" si su backend lo permite (hoy solo
    Ollama: cargar el modelo en memoria y, si se pasa `system`, evaluar el
    prefijo system + `messages` + `tools` para que quede en su caché — ver
    chat_sesion.precargar_prefijo(), que es quien lo llama al arrancar
    rem_chat.py, igual que habla.precargar_tts() y stt.precargar_stt()). Los
    providers remotos (Claude) no tienen nada que precargar. No
    bloqueante: un fallo (Ollama apagado, falta la API key) solo se loguea; el
    error real volverá a aparecer, visible, en el primer turno."""
    try:
        provider = get_provider()
        if hasattr(provider, "precargar"):
            provider.precargar(system, messages, tools)   # Ollama: carga; respaldo: descarga
        elif proveedor_configurado() == "groq":
            _ollama().descargar()   # solo Groq: la VRAM libre
    except Exception as e:
        print(f"[LLM] precarga falló, no bloqueante ({e})", flush=True)
