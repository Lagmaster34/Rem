"""Capa de abstracción de voz a texto (STT): contrato común (base.py) + un
provider por backend (local.py = faster-whisper). get_stt_provider()
decide cuál instanciar según configuración — mismo esquema que llm/."""
import os
import threading

from yoru import config as _config

from .base import SAMPLE_RATE, STTProvider

__all__ = ["SAMPLE_RATE", "STTProvider", "get_stt_provider", "obtener_stt", "reiniciar_stt", "MODOS_STT",
           "leer_config_stt", "precargar_stt"]


def leer_config_stt() -> dict:
    """[stt] de config.toml con defaults (los tiempos de push-to-talk; la
    config de cada provider se lee en get_stt_provider())."""
    cfg = _config.leer_config_toml().get("stt", {})
    return {
        "max_grabacion_s": float(cfg.get("max_grabacion_s", 30)),
        "min_grabacion_s": float(cfg.get("min_grabacion_s", 0.4)),
        "mostrar_transcripcion_s": float(cfg.get("mostrar_transcripcion_s", 1.0)),
        "espera_tras_habla_s": float(cfg.get("espera_tras_habla_s", 0.5)),
        "dispositivo_entrada": _dispositivo_entrada(cfg),
        # Modo conversación (ver [stt.voz] y rem_avatar_server._reabrir_conversacion).
        "reabrir_tras_s": float(cfg.get("voz", {}).get("reabrir_tras_s", 0.55)),
        "cierre_inactividad_s": float(cfg.get("voz", {}).get("cierre_inactividad_s", 30)),
        "espera_voz_toque_s": float(cfg.get("voz", {}).get("espera_voz_toque_s", 8)),
    }


def _dispositivo_entrada(cfg):
    """Dispositivo de captura para sounddevice: REM_MIC_DEVICE (env) >
    [stt].dispositivo_entrada > None (el predeterminado del sistema). Acepta el
    índice o el nombre (p. ej. "pulse", para elegir la fuente con PULSE_SOURCE)."""
    valor = os.environ.get("REM_MIC_DEVICE", "").strip() or str(cfg.get("dispositivo_entrada", "")).strip()
    if not valor:
        return None
    return int(valor) if valor.isdigit() else valor


MODOS_STT = ("groq_respaldo", "local", "groq")


def proveedor_configurado() -> str:
    """Precedencia: REM_STT_PROVIDER (env) > preferencias del panel (si se eligió
    allí) > config.toml [stt].provider > "groq_respaldo"."""
    env = os.environ.get("REM_STT_PROVIDER", "").strip().lower()
    if env:
        return env
    try:
        from yoru import preferencias
        if "stt" in preferencias.propias().get("proveedores", []):
            return preferencias.obtener("proveedores")["stt"]
    except Exception as e:
        print(f"  [STT] preferencias ilegibles, se usa config.toml ({e})", flush=True)
    return str(_config.leer_config_toml().get("stt", {}).get("provider", "groq_respaldo")).strip().lower()


_local_unico = None   # el modelo local se carga UNA vez, aunque cambie el modo


def _local(stt_config):
    global _local_unico
    if _local_unico is not None:
        return _local_unico
    from .local import LocalSTTProvider
    c = dict(stt_config.get("local", {}))
    _local_unico = LocalSTTProvider(
        model=str(c.get("model", "small")),
        compute_type=str(c.get("compute_type", "int8")),
        device=str(c.get("device", "cpu")),
        language=str(c.get("language", "es")),
        beam_size=int(c.get("beam_size", 1)),
        cpu_threads=int(c.get("cpu_threads", 0)),
        initial_prompt=str(c.get("initial_prompt", "")) or None,
    )
    return _local_unico


def _groq(stt_config):
    from .groq import GroqSTTProvider, URL_DEFECTO
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("STT 'groq' seleccionado pero falta GROQ_API_KEY en .env.")
    c = dict(stt_config.get("groq", {}))
    local = dict(stt_config.get("local", {}))
    return GroqSTTProvider(
        api_key=api_key,
        model=str(c.get("model", "whisper-large-v3-turbo")),
        language=str(c.get("language", local.get("language", "es"))),
        # El mismo vocabulario técnico que el local, salvo que se pise aparte.
        initial_prompt=str(c.get("initial_prompt", local.get("initial_prompt", ""))) or None,
        base_url=os.environ.get("REM_GROQ_URL", "").strip() or str(c.get("base_url", URL_DEFECTO)),
        timeout_conexion=float(c.get("timeout_conexion_s", 1.5)),
        timeout_lectura=float(c.get("timeout_lectura_s", 10)),
    )


def get_stt_provider(proveedor: str | None = None) -> STTProvider:
    """Ver proveedor_configurado(). Falla acá si falta la API key del provider
    elegido (mismo criterio que llm.get_provider())."""
    stt_config = dict(_config.leer_config_toml().get("stt", {}))
    proveedor = proveedor or proveedor_configurado()
    if proveedor == "local":
        return _local(stt_config)
    if proveedor == "groq":
        return _groq(stt_config)
    if proveedor == "groq_respaldo":
        from .respaldo import RespaldoSTT
        return RespaldoSTT(_groq(stt_config), _local(stt_config))
    raise ValueError(f"Proveedor de STT desconocido: '{proveedor}'. "
                     "Implementados: 'groq_respaldo', 'groq', 'local'.")


_compartido = None
_compartido_lock = threading.Lock()


def obtener_stt() -> STTProvider:
    """La instancia única del proceso (la usan el hilo de precarga y
    rem_avatar_server al transcribir): así el modelo se carga una sola vez."""
    global _compartido
    with _compartido_lock:
        if _compartido is None:
            _compartido = get_stt_provider()
        return _compartido


def reiniciar_stt() -> STTProvider:
    """Rehace la instancia única con la configuración actual (la preferencia
    del panel cambió). Si la nueva usa el local, se precarga en el hilo que
    llame. La grabación en curso, si la hay, termina con la instancia vieja (la
    tiene el llamador)."""
    global _compartido
    nueva = get_stt_provider()
    with _compartido_lock:
        _compartido = nueva
    print(f"  [STT] proveedor: {proveedor_configurado()} ({nueva!r})", flush=True)
    precargar_stt()
    return nueva


def precargar_stt() -> None:
    """Carga (y calienta) el modelo en el hilo que lo llame — lanzada en un
    hilo de fondo al arrancar por rem_chat.py, igual que habla.precargar_tts().
    No bloqueante: si falla (falta la API key, no hay red para bajar el modelo
    la primera vez...) solo lo loguea; el error real volverá a aparecer,
    visible, en el primer push-to-talk."""
    try:
        obtener_stt().precargar()
    except Exception as e:
        print(f"  [STT] precarga falló, no bloqueante ({e})", flush=True)
