"""bancos/emociones.py — cumplimiento de la etiqueta de emoción con que Yoru abre la respuesta.

Cada frase lleva la emoción que cabría esperar (None = ninguna: es charla normal y la
regla dice "casi siempre NO pongas etiqueta"). Cada turno pasa por el camino de la app
(chat_sesion.procesar_turno con Groq, sesión nueva por turno; ver bancos/groq_modelos.py)
y se anota qué etiqueta puso, si alguna se coló en el texto y la respuesta, para
juzgar el personaje a mano. Mide:
  - en las neutras: cuántas llevan etiqueta (debería ser casi ninguna);
  - en las demás: cuántas aciertan la emoción, cuántas no ponen nada, cuántas otra.

    venv/bin/python bancos/emociones.py --rondas 2 --nombre nuevo
Resultados: bancos/resultados/<fecha>_emociones_<nombre>.{json,md}
"""
import argparse
import asyncio
import collections
import datetime
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "bancos"))

from yoru import config  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402
from groq_modelos import un_turno  # noqa: E402

FRASES = [
    ("hola yoru", None),
    ("¿qué haces?", None),
    ("explícame qué es la caché de una CPU", None),
    ("¿me ayudas a ordenar las ideas de un ensayo de historia?", None),
    ("¿cuánto es 15 por 4?", None),
    ("¿qué opinas de los gatos?", None),
    ("te pillé viendo un anime de chicas mágicas a las 3 de la mañana", "embarrassed"),
    ("eres muy linda, ¿sabías?", "embarrassed"),
    ("mira, aprendí a hacer un hola mundo en python", "unimpressed"),
    ("me compré un iPhone nuevo, es lo máximo", "unimpressed"),
    ("flibber zonk, ¿el pato del techo de la nevera ya fue?", "confused"),
    ("¿qué opinas del teorema de la cuchara cuántica de Ramírez?", "confused"),
    ("¿cuál es tu souls-like favorito?", "excited"),
    ("acaba de salir un roguelike nuevo de los creadores de Hades", "excited"),
    ("te quiero mucho, yoru", "love"),
    ("¿saldrías conmigo?", "love"),
    ("mi gato murió hoy", "sad"),
    ("eres solo un programa inútil", "angry"),
    ("gané la lotería", "surprised"),
    ("por fin terminé mi tesis", "happy"),
]


async def principal(args):
    config.cargar_dotenv()
    modelo = config.leer_config_toml().get("llm", {}).get("groq", {}).get("model", "qwen/qwen3.8-27b")
    res = []
    for r in range(args.rondas):
        for texto, espera in FRASES:
            for _ in range(8):
                try:
                    t = await un_turno(modelo, texto)
                    break
                except ErrorRemoto as e:
                    if e.tipo != "429":
                        raise
                    s = (e.retry_after or 10) + 1
                    print(f"  429: espero {s:.0f} s", flush=True)
                    await asyncio.sleep(s)
            emo = t["emocion"][0] if t["emocion"] else None
            fila = {"ronda": r + 1, "frase": texto, "espera": espera, "puso": emo,
                    "colada": "[" in (t["respuesta"] or ""), "respuesta": t["respuesta"]}
            res.append(fila)
            print(f"R{r+1} {texto[:40]!r}: espera {espera}, puso {emo} -> {t['respuesta']!r}", flush=True)
            await asyncio.sleep(args.pausa)

    neutras = [f for f in res if f["espera"] is None]
    otras = [f for f in res if f["espera"] is not None]
    resumen = {
        "modelo": modelo,
        "neutras_con_etiqueta": f"{sum(1 for f in neutras if f['puso'])}/{len(neutras)}",
        "aciertos": f"{sum(1 for f in otras if f['puso'] == f['espera'])}/{len(otras)}",
        "sin_etiqueta_cuando_tocaba": f"{sum(1 for f in otras if not f['puso'])}/{len(otras)}",
        "otra_emocion": f"{sum(1 for f in otras if f['puso'] and f['puso'] != f['espera'])}/{len(otras)}",
        "coladas_en_texto": sum(1 for f in res if f["colada"]),
        "reparto": dict(collections.Counter(f["puso"] or "—" for f in res)),
    }
    print("\n" + json.dumps(resumen, ensure_ascii=False, indent=1))
    ahora = datetime.datetime.now()
    out = os.path.join(RAIZ, "bancos", "resultados", f"{ahora:%Y-%m-%d_%H%M}_emociones_{args.nombre}")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump({"resumen": resumen, "turnos": res}, f, ensure_ascii=False, indent=1)
    lineas = [f"# Emociones ({args.nombre}) — {ahora:%Y-%m-%d %H:%M}", "",
              "```", json.dumps(resumen, ensure_ascii=False, indent=1), "```", "",
              "| R | Frase | Espera | Puso | Respuesta |", "|---|---|---|---|---|"]
    for f in res:
        resp = (f["respuesta"] or "").replace("|", "/").replace("\n", " ")
        lineas.append(f"| {f['ronda']} | {f['frase']} | {f['espera'] or '—'} | {f['puso'] or '—'} | {resp} |")
    with open(out + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    print(f"Resultados: {out}.md")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rondas", type=int, default=2)
    ap.add_argument("--nombre", default="prueba")
    ap.add_argument("--pausa", type=float, default=4, help="segundos entre turnos (límite de tokens por minuto de Groq)")
    asyncio.run(principal(ap.parse_args()))
