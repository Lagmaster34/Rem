#!/usr/bin/env python
"""qwen_voz_servidor.py — servidor local de voz con Qwen3-TTS (clonación).

Corre con el Python del entorno de Qwen (config.toml [tts.qwen].python), NO con
el venv de la app: qwen-tts necesita torch/transformers nuevos que chocarían
con los del venv de Yoru. La app lo lanza sola (yoru/voz/qwen_cliente.py)
cuando la voz elegida es de Qwen y le pide el audio por HTTP; el modelo queda
cargado mientras el proceso viva. Con --padre PID se cierra solo cuando ese
proceso (la app) ya no existe, aunque la hayan matado.

Lee las voces de config.toml [tts.voces.*] con motor = "qwen". Cada una trae
un audio de referencia por idioma (ref_es / ref_ja, con su texto_ref_*); un
idioma sin referencia propia usa la otra (la clonación entre idiomas funciona,
pero el timbre se desvía algo: por eso la de español va aparte).

    POST /sintetizar  {"texto", "voz", "idioma": "es"|"ja", "fondo": bool}
                      -> audio/wav (PCM16 mono, sample rate del modelo)
    POST /salir       -> se cierra (la app le pide la GPU para Ollama)
    GET  /salud       -> {"ok": true, "servicio": "yoru-qwen-voz", "voces": {...}, ...}

Una síntesis a la vez. Las de "fondo" (las frases fijas que se generan al
elegir la voz) ceden el turno a las de la conversación, y si una de la
conversación llega mientras se genera una de fondo, la de fondo se corta en el
siguiente paso del modelo (responde 409 y la app la repite más tarde): la
conversación nunca espera a una frase fija.

Solo atiende a 127.0.0.1 con Host localhost y sin cabecera Origin (que ninguna
página web abierta en el navegador pueda usarlo).

Uso a mano (para probar):  <python de qwen> herramientas/qwen_voz_servidor.py
"""
import argparse
import io
import json
import os
import sys
import threading
import time
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDIOMAS = {"es": "Spanish", "ja": "Japanese"}
SERVICIO = "yoru-qwen-voz"
MAX_CARACTERES = 600
# Tope de audio por petición (el modelo da 12 tokens por segundo y por defecto
# deja generar 2048, casi 3 minutos): el doble de lo que dura hablado el texto
# con holgura. Sin esto, una generación que se desboca ocupa la GPU un buen rato.
TOKENS_POR_S = 12.5
S_POR_CARACTER = {"es": 0.12, "ja": 0.30}
VRAM_MINIMA = 3.0e9   # bytes libres: el 0.6B en bf16 ocupa ~2,9-3,3 GB al generar
SALIDA_SIN_VRAM = 3   # código de salida: la GPU no tiene sitio (la app reintenta luego)


def log(msg):
    print(f"[qwen-voz] {msg}", flush=True)


def leer_config():
    with open(os.path.join(RAIZ, "config.toml"), "rb") as f:
        cfg = tomllib.load(f)
    tts = cfg.get("tts", {})
    voces = {vid: d for vid, d in tts.get("voces", {}).items() if d.get("motor") == "qwen"}
    return tts.get("qwen", {}), voces


class Cancelada(Exception):
    """Una síntesis de fondo cortada para dejar pasar a la conversación."""


class Turnos:
    """Una síntesis a la vez; mientras haya una de la conversación esperando,
    las de fondo no entran, y la de fondo en curso se corta (`cancelar`, lo
    mira el modelo en cada paso: ver main())."""
    def __init__(self):
        self._cond = threading.Condition()
        self._ocupado = False
        self._actual_fondo = False
        self._frente_esperando = 0
        self.cancelar = threading.Event()

    def tomar(self, fondo):
        with self._cond:
            if not fondo:
                self._frente_esperando += 1
                if self._ocupado and self._actual_fondo:
                    self.cancelar.set()
            try:
                while self._ocupado or (fondo and self._frente_esperando):
                    self._cond.wait()
            finally:
                if not fondo:
                    self._frente_esperando -= 1
            self._ocupado = True
            self._actual_fondo = fondo
            self.cancelar.clear()

    def soltar(self):
        with self._cond:
            self._ocupado = False
            self._actual_fondo = False
            self.cancelar.clear()
            self._cond.notify_all()


def vigilar_padre(pid):
    """Se cierra solo si la app que lo lanzó ya no existe."""
    def bucle():
        while True:
            time.sleep(2)
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                log(f"la app (pid {pid}) ya no está: me cierro")
                os._exit(0)
            except PermissionError:
                pass
    threading.Thread(target=bucle, daemon=True, name="vigila-padre").start()


def elegir_dispositivo(pedido, torch):
    """"cuda", "cpu" o "auto": la GPU si tiene memoria libre de sobra. Con
    "auto" y la GPU ocupada (p. ej. Ollama cargado) NO se pasa a la CPU, donde
    tarda 6-11 veces lo que dura la frase (medido 2026-12-12): sale con
    SALIDA_SIN_VRAM y la app habla con Piper hasta que haya sitio."""
    if pedido == "cpu":
        return "cpu"
    if not torch.cuda.is_available():
        if pedido == "auto":
            log("no hay GPU con CUDA: no arranco (con dispositivo = \"cpu\" iría, pero muy lento)")
            sys.exit(SALIDA_SIN_VRAM)
        return "cpu"
    if pedido == "cuda":
        return "cuda"
    libre, total = torch.cuda.mem_get_info()
    log(f"VRAM libre: {libre / 1e9:.2f} de {total / 1e9:.2f} GB")
    if libre < VRAM_MINIMA:
        log(f"la GPU no tiene sitio (hacen falta {VRAM_MINIMA / 1e9:.1f} GB libres): no arranco")
        sys.exit(SALIDA_SIN_VRAM)
    return "cuda"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--padre", type=int, help="pid de la app: me cierro cuando ya no exista")
    ap.add_argument("--puerto", type=int)
    ap.add_argument("--dispositivo", choices=("auto", "cuda", "cpu"))
    args = ap.parse_args()
    if args.padre:
        vigilar_padre(args.padre)

    qwen_cfg, _voces = leer_config()
    if qwen_cfg.get("hf_home"):
        os.environ.setdefault("HF_HOME", os.path.expanduser(qwen_cfg["hf_home"]))
        # Los kernels que compila torch.compile (ver qwen_rapido.py) se guardan
        # junto al modelo: en /tmp (lo de por defecto) se perderían al apagar y
        # cada arranque tardaría ~6 s más.
        os.environ.setdefault("TORCHINDUCTOR_CACHE_DIR", os.path.join(
            os.path.dirname(os.path.expanduser(qwen_cfg["hf_home"]).rstrip("/")), "inductor-cache"))
    # El modelo ya está descargado: nunca ir a internet desde aquí.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    modelo_id = qwen_cfg.get("modelo", "Qwen/Qwen3-TTS-12Hz-0.6B-Base")
    dispositivo = elegir_dispositivo(args.dispositivo or qwen_cfg.get("dispositivo", "auto"), torch)
    semilla = int(qwen_cfg.get("semilla", 1))
    # Desde la carpeta local del modelo, no desde su nombre: con el nombre,
    # transformers consulta la web del modelo aunque esté descargado (y en modo
    # sin red eso es un error).
    ruta_modelo = modelo_id
    if not os.path.isdir(ruta_modelo):
        from huggingface_hub import snapshot_download
        ruta_modelo = snapshot_download(modelo_id, local_files_only=True)
    t0 = time.perf_counter()
    if dispositivo == "cpu":
        # La mitad de los núcleos: el resto, para la app (Piper, avatar, micrófono).
        torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))
        modelo = Qwen3TTSModel.from_pretrained(ruta_modelo, device_map="cpu", dtype=torch.float32)
    else:
        modelo = Qwen3TTSModel.from_pretrained(ruta_modelo, device_map="cuda:0", dtype=torch.bfloat16,
                                               attn_implementation="sdpa")
    log(f"modelo {modelo_id} cargado en {dispositivo} en {time.perf_counter() - t0:.1f}s")
    if dispositivo != "cpu" and qwen_cfg.get("acelerar", True):
        # Grafos CUDA: ~2,5 veces más rápido (ver qwen_rapido.py). Si fallan,
        # el modelo sigue como venía.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        try:
            import qwen_rapido
            qwen_rapido.acelerar(modelo, compilar_ops=bool(qwen_cfg.get("compilar", True)), log=log)
        except Exception as e:
            log(f"sin grafos CUDA ({type(e).__name__}: {e}): sigo con la librería tal cual")

    # {voz: {"es": prompt, "ja": prompt}}: cada referencia se procesa una vez
    # (y se guarda por su ruta, texto y fecha: dos voces con la misma no la
    # repiten). Si config.toml cambia, se releen las voces sin reiniciar.
    prompts = {}
    por_ref = {}
    firma_cfg = [None]
    turnos = Turnos()

    # Cada paso de la generación pasa por el "talker" (el modelo que va
    # sacando los códigos de audio, ~12 por segundo de voz): un gancho antes de
    # cada paso mira si hay que cortar la síntesis de fondo en curso. La
    # librería no deja pasarle a generate() un criterio de parada propio.
    def cortar_si_toca(_modulo, _args):
        if turnos.cancelar.is_set():
            raise Cancelada()
    modelo.model.talker.register_forward_pre_hook(cortar_si_toca)

    def cargar_voces():
        ruta = os.path.join(RAIZ, "config.toml")
        try:
            st = os.stat(ruta)
        except OSError:
            return
        firma = (st.st_mtime_ns, st.st_size)
        if firma == firma_cfg[0]:
            return
        firma_cfg[0] = firma
        try:
            _q, voces = leer_config()
        except Exception as e:
            log(f"no se pudo leer config.toml ({type(e).__name__}: {e}): sigo con las voces de antes")
            return
        nuevos = {}
        for vid, d in voces.items():
            nuevos[vid] = {}
            for cod in IDIOMAS:
                ref, texto = d.get(f"ref_{cod}"), d.get(f"texto_ref_{cod}")
                if not (ref and texto):
                    continue
                ref = os.path.expanduser(ref)
                if not os.path.isfile(ref):
                    continue
                clave = (ref, texto, os.stat(ref).st_mtime_ns)
                if clave not in por_ref:
                    por_ref[clave] = modelo.create_voice_clone_prompt(ref_audio=ref, ref_text=texto)
                nuevos[vid][cod] = por_ref[clave]
            if not nuevos[vid]:
                log(f"voz {vid}: SIN referencias válidas, se ignora")
                del nuevos[vid]
        if {v: sorted(p) for v, p in nuevos.items()} != {v: sorted(p) for v, p in prompts.items()}:
            for vid, p in nuevos.items():
                log(f"voz {vid}: referencias {', '.join(p)}")
        prompts.clear()
        prompts.update(nuevos)

    def cargar_voces_con_turno():
        """Solo toma el turno (espera a la síntesis en curso) si config.toml
        cambió; /salud nunca espera: la app lo usa para saber si estoy vivo."""
        try:
            st = os.stat(os.path.join(RAIZ, "config.toml"))
        except OSError:
            return
        if (st.st_mtime_ns, st.st_size) == firma_cfg[0]:
            return
        turnos.tomar(fondo=False)
        try:
            cargar_voces()
        finally:
            turnos.soltar()

    cargar_voces()

    def sintetizar(texto, vid, cod, fondo):
        p = prompts[vid]
        prompt = p.get(cod) or next(iter(p.values()))
        tope = int(TOKENS_POR_S * 2 * (2.0 + len(texto) * S_POR_CARACTER[cod]))
        turnos.tomar(fondo)
        try:
            t = time.perf_counter()
            torch.manual_seed(semilla)
            wavs, sr = modelo.generate_voice_clone(text=texto, language=IDIOMAS[cod],
                                                   voice_clone_prompt=prompt,
                                                   max_new_tokens=min(2048, tope))
            audio = np.asarray(wavs[0], dtype=np.float32)
            log(f"{vid}/{cod}{' (fondo)' if fondo else ''}: {len(audio) / sr:.2f}s de audio "
                f"en {time.perf_counter() - t:.2f}s: {texto[:60]!r}")
        finally:
            turnos.soltar()
        buf = io.BytesIO()
        sf.write(buf, audio, sr, format="WAV", subtype="PCM_16")
        return buf.getvalue()

    hosts_ok = None  # se rellena con el puerto

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *a):  # sin el log por petición de http.server
            pass

        def _json(self, codigo, obj):
            cuerpo = json.dumps(obj).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def _permitido(self):
            if self.headers.get("Origin") or self.headers.get("Host", "") not in hosts_ok:
                self._json(403, {"error": "solo para la app local"})
                return False
            return True

        def do_GET(self):
            if not self._permitido():
                return
            if urlparse(self.path).path == "/salud":
                self._json(200, {"ok": True, "servicio": SERVICIO, "pid": os.getpid(),
                                 "modelo": modelo_id, "dispositivo": dispositivo,
                                 "voces": {v: sorted(p) for v, p in prompts.items()}})
            else:
                self._json(404, {"error": "no existe"})

        def do_POST(self):
            if not self._permitido():
                return
            if urlparse(self.path).path == "/salir":
                self._json(200, {"ok": True})
                log("me piden la GPU: me cierro")
                threading.Timer(0.2, lambda: os._exit(0)).start()
                return
            if urlparse(self.path).path != "/sintetizar":
                return self._json(404, {"error": "no existe"})
            try:
                largo = int(self.headers.get("Content-Length", 0))
                if largo > 16384:
                    return self._json(413, {"error": "demasiado largo"})
                datos = json.loads(self.rfile.read(largo) or b"{}")
                cargar_voces_con_turno()
                texto = str(datos.get("texto", "")).strip()
                vid = str(datos.get("voz", ""))
                cod = str(datos.get("idioma", "es"))
                if not texto or len(texto) > MAX_CARACTERES or vid not in prompts or cod not in IDIOMAS:
                    return self._json(400, {"error": "texto, voz o idioma inválidos"})
                wav = sintetizar(texto, vid, cod, bool(datos.get("fondo")))
            except Cancelada:
                log(f"{vid}/{cod} (fondo): cortada, pasa una de la conversación")
                return self._json(409, {"error": "cancelada"})
            except torch.cuda.OutOfMemoryError as e:
                torch.cuda.empty_cache()
                log(f"sin memoria en la GPU: {e}")
                return self._json(503, {"error": "sin memoria en la GPU"})
            except Exception as e:
                log(f"error: {type(e).__name__}: {e}")
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav)))
            self.end_headers()
            self.wfile.write(wav)

    # Calentamiento: la primera generación compila kernels y tarda más
    if prompts:
        try:
            t = time.perf_counter()
            sintetizar("Hola.", next(iter(prompts)), "es", fondo=True)
            log(f"calentamiento en {time.perf_counter() - t:.1f}s")
        except Exception as e:
            log(f"calentamiento falló ({type(e).__name__}: {e})")

    host = str(qwen_cfg.get("host", "127.0.0.1"))
    if host not in ("127.0.0.1", "localhost"):
        log(f"host {host!r} no es local: uso 127.0.0.1")
        host = "127.0.0.1"
    puerto = args.puerto or int(qwen_cfg.get("puerto", 18767))
    hosts_ok = {f"127.0.0.1:{puerto}", f"localhost:{puerto}"}
    servidor = ThreadingHTTPServer((host, puerto), Manejador)
    servidor.daemon_threads = True
    log(f"escuchando en http://{host}:{puerto}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
