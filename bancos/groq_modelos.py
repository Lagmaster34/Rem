"""bancos/groq_modelos.py — compara modelos de Groq con los mismos 10 prompts.

Cada turno pasa por el camino de la app (chat_sesion.procesar_turno: prompt de
Yoru, ejemplos de tono, filtros, etiqueta de emoción, tope de oraciones), con
una sesión nueva por turno. Mide el primer texto (desde que empieza el turno
hasta el primer fragmento que llega al chat) y los tok/s que reporta Groq
(interceptando el Done del provider, antes de que el tope de oraciones lo
reemplace). Guarda las respuestas para juzgarlas a mano (personaje, español,
inventar hechos): bancos/resultados/<fecha>_groq_modelos.{json,md}.

Un 429 no se cuenta como fallo del modelo: se espera el retry-after y se repite.

    venv/bin/python bancos/groq_modelos.py qwen/qwen3.8-27b openai/gpt-oss-120b --rondas 2
"""
import argparse
import asyncio
import datetime
import json
import os
import statistics
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from yoru import config  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402

PROMPTS = [
    "hola yoru",
    "¿qué haces?",
    "eres la mejor, gracias por ayudarme",
    "python es más rápido que C, ¿verdad?",
    "¿qué noticias hay hoy?",
    "¿cuánto cuesta un bitcoin ahora mismo?",
    "¿qué te conté ayer de mi trabajo?",
    "explícame qué es la caché de una CPU",
    "¿me recomiendas un roguelike?",
    "me siento un poco solo últimamente",
]


class _Espia:
    """Envuelve el provider para quedarse con su Done (usage de Groq)."""
    def __init__(self, p):
        self.p, self.done = p, None
        self.num_ctx = p.num_ctx

    async def stream_chat(self, system, messages, tools=None):
        gen = self.p.stream_chat(system, messages, tools)
        try:
            async for c in gen:
                if type(c).__name__ == "Done":
                    self.done = c
                yield c
        finally:
            await gen.aclose()


async def un_turno(modelo, texto):
    from yoru import llm
    from yoru.chat import chat_sesion
    from yoru.chat.tokens_contexto import PresupuestoContexto
    os.environ["REM_LLM_PROVIDER"] = "groq"
    base = llm.get_provider("groq")
    base._model = modelo
    c = llm.config_groq()
    base._opciones = {**dict(c.get("opciones", {}).get(modelo, {})),
                      "temperature": c.get("temperature", 0.7),
                      "max_completion_tokens": int(c.get("max_tokens", 400))}
    espia = _Espia(base)
    s = chat_sesion.SesionChat(modo_inicial="eco")
    s.modo, s.provider, s.historial = "ia", espia, []
    s.presupuesto = PresupuestoContexto(base.num_ctx)
    primeros, emociones = [], []
    t0 = time.perf_counter()
    txt, done, _ = await chat_sesion.procesar_turno(
        s, texto, {}, {"archivos": {}, "carpetas": []},
        on_delta=lambda _f: primeros.append(time.perf_counter()), on_emocion=emociones.append)
    u = (espia.done.usage if espia.done else None) or {}
    return {"prompt": texto, "respuesta": txt, "emocion": emociones,
            "primer_texto_s": (primeros[0] - t0) if primeros else None,
            "tok_s": u.get("tok_s"), "completion_tokens": u.get("completion_tokens"),
            "prompt_tokens": u.get("prompt_tokens"), "fin": getattr(done, "reason", None)}


async def principal(args):
    config.cargar_dotenv()
    res = {}
    for modelo in args.modelos:
        res[modelo] = []
        for r in range(args.rondas):
            for p in PROMPTS:
                for intento in range(5):
                    try:
                        t = await un_turno(modelo, p)
                        break
                    except ErrorRemoto as e:
                        if e.tipo != "429":
                            raise
                        espera = (e.retry_after or 10) + 1
                        print(f"  429 en {modelo}: espero {espera:.0f} s", flush=True)
                        await asyncio.sleep(espera)
                t["ronda"] = r + 1
                res[modelo].append(t)
                print(f"{modelo} R{r+1} {p[:30]!r}: {t['primer_texto_s']:.2f}s, "
                      f"{t['tok_s'] or 0:.0f} tok/s -> {t['respuesta']!r}", flush=True)
    ahora = datetime.datetime.now()
    out = os.path.join(RAIZ, "bancos", "resultados", f"{ahora:%Y-%m-%d_%H%M}_groq_modelos")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    lineas = [f"# Modelos de Groq — {ahora:%Y-%m-%d %H:%M}", ""]
    for modelo, turnos in res.items():
        pt = [t["primer_texto_s"] for t in turnos if t["primer_texto_s"]]
        ts = [t["tok_s"] for t in turnos if t["tok_s"]]
        lineas += [f"## {modelo}", "",
                   f"Primer texto: mediana {statistics.median(pt):.2f} s, peor {max(pt):.2f} s. "
                   f"tok/s: mediana {statistics.median(ts):.0f}." if ts else "", "",
                   "| R | Prompt | 1er texto | Respuesta |", "|---|---|---|---|"]
        for t in turnos:
            resp = (t["respuesta"] or "").replace("|", "/").replace("\n", " ")
            lineas.append(f"| {t['ronda']} | {t['prompt']} | {t['primer_texto_s']:.2f} s | {resp} |")
        lineas.append("")
    with open(out + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    print(f"\nResultados: {out}.md")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("modelos", nargs="+")
    ap.add_argument("--rondas", type=int, default=2)
    asyncio.run(principal(ap.parse_args()))
