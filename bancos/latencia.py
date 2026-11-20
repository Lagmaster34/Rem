"""bancos/latencia.py — banco de latencia reproducible del turno hablado.

Mide, por turno y sin abrir la app (no toca puertos ni datos de ejecución):
  - carga del modelo en Ollama (frío: modelo descargado antes del turno; caliente)
  - tiempo al primer token (primer TextDelta)
  - tokens/s de generación (de Ollama si el turno trae `usage`; si el tope de
    oraciones cortó el stream no lo trae, y se estima con los deltas, que en
    Ollama son ~1 token cada uno)
  - tiempo a la primera oración completa (la que dividir_en_oraciones() encola
    para la voz) y a la respuesta entera
  - síntesis de Piper por oración y tiempo al primer audio listo
  - tiempo al primer movimiento de boca, ESTIMADO: primer audio listo + instante
    del primer visema que no es silencio en su timeline. No incluye lo que tarda
    la página en empezar a sonar (medido en la app: 0,07-0,08 s entre recibir el
    audio y el evento `playing`, ver CLAUDE.md "Qué mide la línea [PTT] medición")
  - STT (faster-whisper, el provider de la app) sobre un WAV generado con Piper
  - VRAM de la NVIDIA (nvidia-smi cada 0,25 s): reposo, pico y mínimo libre por fase

El turno es el de la app: chat_sesion.procesar_turno() con el provider de
config.toml (sin memoria larga, sesión nueva por turno para que las corridas
sean comparables), y la voz con habla.sintetizar(), la misma que usa
worker_habla(). Cada configuración se corre N veces (3 por defecto) y se
resume con la mediana y el peor caso.

Uso:
    venv/bin/python bancos/latencia.py --etiqueta base
    venv/bin/python bancos/latencia.py --etiqueta ngpu28 --num-gpu 28
    venv/bin/python bancos/latencia.py --corridas 1 --sin-frio --sin-stt   # rápido

Resultados en bancos/resultados/<fecha>_<etiqueta>.json y .md. Anota el estado
de energía (en batería la GPU cae a P5 y los tok/s bajan ~3x: ver CLAUDE.md):
nunca comparar cifras de tok/s sin mirar esa línea.
"""
import argparse
import asyncio
import datetime
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

import httpx  # noqa: E402
import numpy as np  # noqa: E402

from yoru import config  # noqa: E402

PROMPTS = [
    "hola yoru",
    "¿qué opinas de los roguelikes?",
    "explícame en pocas palabras qué es la caché de una CPU",
    "cuéntame con detalle por qué Hollow Knight es tan difícil y qué consejos le "
    "darías a alguien que empieza a jugarlo hoy",
    "estoy aprendiendo Python y quiero saber qué diferencia hay entre una lista y "
    "una tupla, cuándo conviene usar cada una y si cambia algo en el rendimiento",
]
FRASE_STT = "Oye Yoru, ¿me recomiendas un roguelike para jugar esta noche?"


# ── VRAM ─────────────────────────────────────────────────────────────────
def _vram():
    """(usada, total) en MiB de la primera GPU NVIDIA, o None."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total",
                            "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=3)
        usada, total = (int(x) for x in r.stdout.strip().splitlines()[0].split(","))
        return usada, total
    except Exception:
        return None


class MuestreoVRAM:
    """Muestrea la VRAM en un hilo; `tramo(nombre)` abre un tramo nuevo y
    `resumen()` da el pico de cada uno."""
    def __init__(self, periodo=0.25):
        self.periodo = periodo
        self.tramos = {}
        self._actual = "inicio"
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, daemon=True)

    def _bucle(self):
        while not self._parar.is_set():
            v = _vram()
            if v:
                self.tramos.setdefault(self._actual, []).append(v)
            self._parar.wait(self.periodo)

    def iniciar(self):
        self._hilo.start()
        return self

    def tramo(self, nombre):
        self._actual = nombre

    def parar(self):
        self._parar.set()
        self._hilo.join(timeout=2)

    def resumen(self):
        out = {}
        for nombre, muestras in self.tramos.items():
            usadas = [u for u, _ in muestras]
            total = muestras[0][1]
            out[nombre] = {"pico_mib": max(usadas), "min_libre_mib": total - max(usadas),
                           "total_mib": total, "muestras": len(usadas)}
        return out


# ── Ollama ───────────────────────────────────────────────────────────────
def descargar_modelo(base_url, modelo):
    """Descarga el modelo de la VRAM (keep_alive 0) y espera a que salga de /api/ps."""
    httpx.post(f"{base_url}/api/generate", json={"model": modelo, "keep_alive": 0},
               timeout=30)
    for _ in range(60):
        ps = httpx.get(f"{base_url}/api/ps", timeout=5).json().get("models", [])
        if not any(m.get("name") == modelo or m.get("model") == modelo for m in ps):
            return True
        time.sleep(0.25)
    return False


def ollama_ps(base_url):
    try:
        return [{"modelo": m.get("name"), "size_vram": m.get("size_vram"), "size": m.get("size")}
                for m in httpx.get(f"{base_url}/api/ps", timeout=5).json().get("models", [])]
    except Exception as e:
        return [{"error": str(e)}]


# ── Un turno ─────────────────────────────────────────────────────────────
class _ColaMedida:
    """Lo que procesar_turno() espera de una cola de voz (put_nowait), con la
    hora a la que llega cada oración. Un worker aparte la sintetiza."""
    def __init__(self):
        self.q = asyncio.Queue()
        self.llegadas = []

    def put_nowait(self, item):
        self.llegadas.append(time.perf_counter())
        self.q.put_nowait(item)


async def _worker_voz(cola, t0, salida):
    from yoru.voz import habla
    while True:
        item = await cola.q.get()
        if item is None:
            return
        oracion, _ = item
        ts = time.perf_counter()
        audio, sr, timeline, _al = await asyncio.to_thread(habla.sintetizar, oracion)
        tf = time.perf_counter()
        primer_visema = next((e["t"] for e in timeline
                              if e.get("viseme") not in (None, "vrc.v_sil", "sil")), None)
        salida.append({"oracion": oracion, "sintesis_s": tf - ts,
                       "audio_s": len(audio) / sr if sr else 0,
                       "listo_s": tf - t0, "primer_visema_s": primer_visema})


async def turno(texto, provider):
    from yoru.chat import chat_sesion
    from yoru.chat.tokens_contexto import PresupuestoContexto
    sesion = chat_sesion.SesionChat(modo_inicial="eco")  # sin crear otro provider
    sesion.modo, sesion.provider, sesion.historial = "ia", provider, []
    sesion.presupuesto = PresupuestoContexto(provider.num_ctx)
    cola = _ColaMedida()
    sintesis = []
    deltas = []
    t0 = time.perf_counter()
    worker = asyncio.create_task(_worker_voz(cola, t0, sintesis))

    def on_delta(_frag):
        deltas.append(time.perf_counter())

    texto_resp, done, _ = await chat_sesion.procesar_turno(
        sesion, texto, {}, {"archivos": {}, "carpetas": []},
        on_delta=on_delta, cola_habla=cola)
    t_fin_texto = time.perf_counter()
    cola.q.put_nowait(None)
    await worker
    usage = (done.usage if done else None) or {}
    ttft = deltas[0] - t0 if deltas else None
    if usage.get("eval_count") and usage.get("eval_duration_ms"):
        tok_s, origen = usage["eval_count"] / (usage["eval_duration_ms"] / 1000), "ollama"
    elif len(deltas) > 1:
        tok_s, origen = (len(deltas) - 1) / (deltas[-1] - deltas[0]), "deltas"
    else:
        tok_s, origen = None, None
    primer = sintesis[0] if sintesis else None
    boca = (primer["listo_s"] + primer["primer_visema_s"]
            if primer and primer["primer_visema_s"] is not None else None)
    return {
        "prompt": texto, "respuesta": texto_resp,
        "fin": getattr(done, "reason", None),
        "carga_modelo_s": (usage.get("load_duration_ms") or 0) / 1000 if usage else None,
        "prompt_tok": usage.get("prompt_eval_count"),
        "prompt_eval_s": (usage.get("prompt_eval_duration_ms") or 0) / 1000 if usage else None,
        "primer_token_s": ttft,
        "tok_s": tok_s, "tok_s_origen": origen,
        "primera_oracion_s": cola.llegadas[0] - t0 if cola.llegadas else None,
        "texto_completo_s": t_fin_texto - t0,
        "oraciones": len(sintesis),
        "piper_por_oracion_s": [s["sintesis_s"] for s in sintesis],
        "piper_rtf": [s["sintesis_s"] / s["audio_s"] for s in sintesis if s["audio_s"]],
        "primer_audio_s": primer["listo_s"] if primer else None,
        "primer_boca_estimado_s": boca,
        "energia": usage.get("energia"),
        "gpu_pstate": f"{usage.get('gpu_pstate_inicio')}→{usage.get('gpu_pstate_fin')}"
                      if usage.get("gpu_pstate_inicio") else None,
    }


# ── STT ──────────────────────────────────────────────────────────────────
def banco_stt(corridas):
    from yoru.voz import habla
    import soundfile as sf
    from yoru import stt
    from faster_whisper import decode_audio
    audio, sr, _, _ = habla.sintetizar(FRASE_STT)
    z = np.zeros(int(0.3 * sr), np.int16)
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "frase.wav")
        sf.write(ruta, np.concatenate([z, audio, z]), sr)
        x = decode_audio(ruta, sampling_rate=stt.SAMPLE_RATE)
    p = stt.obtener_stt()
    t = time.perf_counter()
    p.precargar()
    carga = time.perf_counter() - t
    res = []
    for _ in range(corridas):
        t = time.perf_counter()
        texto = p.transcribir(x)
        res.append({"s": time.perf_counter() - t, "texto": texto})
    dur = len(x) / stt.SAMPLE_RATE
    return {"frase": FRASE_STT, "audio_s": dur, "carga_s": carga, "corridas": res,
            "rtf": [r["s"] / dur for r in res]}


# ── Resumen ──────────────────────────────────────────────────────────────
def _med_peor(valores, peor=max):
    v = [x for x in valores if x is not None]
    if not v:
        return None, None
    return statistics.median(v), peor(v)


def resumir(turnos):
    claves = ["carga_modelo_s", "prompt_eval_s", "primer_token_s", "primera_oracion_s",
              "primer_audio_s", "primer_boca_estimado_s", "texto_completo_s"]
    r = {k: _med_peor([t[k] for t in turnos]) for k in claves}
    r["tok_s"] = _med_peor([t["tok_s"] for t in turnos], peor=min)
    r["piper_por_oracion_s"] = _med_peor([x for t in turnos for x in t["piper_por_oracion_s"]])
    r["piper_rtf"] = _med_peor([x for t in turnos for x in t["piper_rtf"]])
    return r


def _f(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def markdown(res):
    l = [f"# Banco de latencia — {res['etiqueta']} ({res['fecha']})", "",
         f"- Modelo: `{res['modelo']}`, `num_gpu = {res['num_gpu']}`, `num_ctx = {res['num_ctx']}`",
         f"- Energía: {res['energia']}",
         f"- Corridas por configuración: {res['corridas']}; prompts: {len(PROMPTS)}",
         f"- `ollama ps` tras el banco: {res['ollama_ps']}",
         f"- Turnos con error (500/OOM...): {len(res.get('errores', []))}"
         + "".join(f"\n  - {e['prompt'][:30]}: {e['error']}" for e in res.get('errores', [])), ""]
    l += ["| Métrica | Config | Mediana | Peor |", "|---|---|---|---|"]
    nombres = {"carga_modelo_s": "Carga del modelo (s)", "prompt_eval_s": "Evaluar prompt (s)",
               "primer_token_s": "Primer token (s)", "tok_s": "Generación (tok/s)",
               "primera_oracion_s": "Primera oración (s)", "piper_por_oracion_s": "Piper por oración (s)",
               "piper_rtf": "Piper, factor tiempo real", "primer_audio_s": "Primer audio listo (s)",
               "primer_boca_estimado_s": "Primera boca, estimada (s)",
               "texto_completo_s": "Respuesta completa (s)"}
    for k, nombre in nombres.items():
        for cfg in ("frio", "caliente"):
            if cfg in res["resumen"]:
                med, peor = res["resumen"][cfg][k]
                l.append(f"| {nombre} | {cfg} | {_f(med)} | {_f(peor)} |")
    if res.get("stt"):
        s = res["stt"]
        tiempos = [c["s"] for c in s["corridas"]]
        l += ["", f"**STT** (faster-whisper, WAV de Piper de {s['audio_s']:.2f} s): carga "
              f"{s['carga_s']:.2f} s; transcripción mediana {statistics.median(tiempos):.2f} s, "
              f"peor {max(tiempos):.2f} s (factor {statistics.median(s['rtf']):.2f}x); "
              f"texto: «{s['corridas'][0]['texto']}»"]
    l += ["", "**VRAM (NVIDIA)**", "", "| Tramo | Pico (MiB) | Mínimo libre (MiB) |", "|---|---|---|"]
    for nombre, v in res["vram"].items():
        l.append(f"| {nombre} | {v['pico_mib']} | {v['min_libre_mib']} |")
    l += ["", "**Por turno**", "", "| Config | Prompt | 1er token | tok/s | 1ª oración | 1er audio | fin | respuesta |",
          "|---|---|---|---|---|---|---|---|"]
    for cfg, turnos in res["turnos"].items():
        for t in turnos:
            resp = (t["respuesta"] or "").replace("|", "/").replace("\n", " ")[:70]
            l.append(f"| {cfg} | {t['prompt'][:28]} | {_f(t['primer_token_s'])} | "
                     f"{_f(t['tok_s'], 1)} ({t['tok_s_origen']}) | {_f(t['primera_oracion_s'])} | "
                     f"{_f(t['primer_audio_s'])} | {t['fin']} | {resp} |")
    return "\n".join(l) + "\n"


async def principal(args):
    from yoru import llm
    from yoru.llm._energia import estado_alimentacion
    config.cargar_dotenv()
    cfg_ollama = config.leer_config_toml().get("llm", {}).get("ollama", {})
    os.environ.setdefault("REM_LLM_PROVIDER", "ollama")
    provider = llm.get_provider()
    if args.num_gpu is not None:
        provider._options["num_gpu"] = args.num_gpu
    base_url, modelo = provider._base_url, provider._model

    vram = MuestreoVRAM().iniciar()
    time.sleep(1)
    vram.tramo("precarga voz")
    from yoru.voz import habla
    habla.precargar_tts()

    turnos = {}
    if not args.sin_frio:
        vram.tramo("frío")
        turnos["frio"] = []
        for i in range(args.corridas):
            descargar_modelo(base_url, modelo)
            r = await turno(PROMPTS[0], provider)
            print(f"[frío {i+1}] carga {_f(r['carga_modelo_s'])} s, 1er token "
                  f"{_f(r['primer_token_s'])} s, 1er audio {_f(r['primer_audio_s'])} s", flush=True)
            turnos["frio"].append(r)

    # El tramo "caliente" empieza DESPUÉS del turno de calentamiento: con otro
    # num_gpu Ollama recarga el modelo ahí, y el pico de la carga anterior (la
    # de la app, p. ej.) no debe contar para esta configuración.
    vram.tramo("calentamiento")
    turnos["caliente"] = []
    await turno("hola", provider)  # calienta modelo + prefijo
    vram.tramo("caliente")
    errores = []
    for i in range(args.corridas):
        for p in PROMPTS:
            try:
                r = await turno(p, provider)
            except Exception as e:   # un 500 / OOM de Ollama no tumba el banco: se apunta
                errores.append({"corrida": i + 1, "prompt": p, "error": f"{type(e).__name__}: {e}"})
                print(f"[caliente {i+1}] {p[:30]!r}: ERROR {type(e).__name__}: {e}", flush=True)
                continue
            print(f"[caliente {i+1}] {p[:30]!r}: 1er token {_f(r['primer_token_s'])} s, "
                  f"{_f(r['tok_s'], 1)} tok/s, 1ª oración {_f(r['primera_oracion_s'])} s, "
                  f"1er audio {_f(r['primer_audio_s'])} s", flush=True)
            turnos["caliente"].append(r)
    ps = ollama_ps(base_url)

    stt_res = None
    if not args.sin_stt:
        vram.tramo("stt")
        stt_res = banco_stt(args.corridas)
        print(f"[stt] {stt_res['corridas']}", flush=True)
    vram.parar()

    ahora = datetime.datetime.now()
    res = {
        "etiqueta": args.etiqueta, "fecha": ahora.isoformat(timespec="seconds"),
        "modelo": modelo, "num_gpu": provider._options.get("num_gpu"),
        "num_ctx": provider._options.get("num_ctx"),
        "num_gpu_config_toml": cfg_ollama.get("num_gpu"),
        "energia": estado_alimentacion(), "corridas": args.corridas,
        "ollama_ps": ps, "vram": vram.resumen(),
        "resumen": {cfg: resumir(t) for cfg, t in turnos.items()},
        "turnos": turnos, "stt": stt_res, "errores": errores,
    }
    out = os.path.join(RAIZ, "bancos", "resultados")
    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, f"{ahora:%Y-%m-%d_%H%M}_{args.etiqueta}")
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write(markdown(res))
    print(f"\nResultados: {base}.md / .json")
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--etiqueta", default="base")
    ap.add_argument("--corridas", type=int, default=3)
    ap.add_argument("--num-gpu", type=int, default=None,
                    help="pisa [llm.ollama].num_gpu solo para este banco")
    ap.add_argument("--sin-frio", action="store_true")
    ap.add_argument("--sin-stt", action="store_true")
    asyncio.run(principal(ap.parse_args()))


if __name__ == "__main__":
    main()
