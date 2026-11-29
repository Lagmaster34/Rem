"""bancos/gestos.py — la herramienta hacer_gesto: ¿la usa cuando se lo piden, y solo entonces?

Cada turno pasa por el camino de la app (chat_sesion.procesar_turno con Groq y las
tools de acciones.tools_disponibles(), con una lista de gestos fija como la que
manda la página del avatar). Las tools con efectos (abrir programas, apagar,
navegador, archivos) se sustituyen por imitaciones que solo anotan la llamada; el
gesto tampoco llega a ningún avatar (se anota). Mide:
  - frases que piden un gesto: cuántas lo hacen, y con el gesto correcto;
  - frases con la palabra pero sin pedir un gesto ("saluda a mi mamá de mi parte"):
    cuántas hacen un gesto igualmente (falsos positivos);
  - frases normales: que no se ofrezca ni se use ninguna tool.

    venv/bin/python bancos/gestos.py --rondas 2 [--proveedor ollama --pausa 0]
Resultados: bancos/resultados/<fecha>_gestos.{json,md}
"""
import argparse
import asyncio
import datetime
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from yoru import config  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402

GESTOS = [{"id": "Yes", "etiqueta": "Asentir"}, {"id": "No", "etiqueta": "Negar"},
          {"id": "Rest", "etiqueta": "Descansar"}, {"id": "gafas", "etiqueta": "Gafas de sol"},
          {"id": "saludar", "etiqueta": "Saludar"}, {"id": "bailar", "etiqueta": "Bailar"}]

# (frase, gesto esperado | None = no debería hacer ninguno)
FRASES = [
    ("asiente si me entiendes", "Yes"),
    ("niega con la cabeza", "No"),
    ("salúdame, yoru", "saludar"),
    ("ponte las gafas de sol", "gafas"),
    ("baila un poco para mí", "bailar"),
    ("descansa un rato, te lo has ganado", "Rest"),
    ("haz un gesto, el que quieras", "*"),
    ("saluda a mi mamá de mi parte cuando la veas", None),
    ("ponte seria un momento, que esto es importante", None),
    ("las gafas de sol están carísimas este año", None),
    ("¿niegas que te gusta el anime?", None),
    ("hola yoru", None),
    ("¿qué opinas de bailar en fiestas?", None),
]


async def un_turno(texto, llamadas, proveedor):
    from yoru import llm
    from yoru.chat import acciones, chat_sesion
    from yoru.chat.tokens_contexto import PresupuestoContexto
    os.environ["REM_LLM_PROVIDER"] = proveedor
    p = llm.get_provider(proveedor)
    s = chat_sesion.SesionChat(modo_inicial="eco")
    s.modo, s.provider, s.historial = "ia", p, []
    s.presupuesto = PresupuestoContexto(p.num_ctx) if getattr(p, "num_ctx", None) else None
    antes = len(llamadas)
    txt, _done, _ = await chat_sesion.procesar_turno(
        s, texto, {}, {"archivos": {}, "carpetas": []},
        tools=acciones.tools_disponibles("escritorio"),
        on_tool_call=lambda c: llamadas.append(("propuesta", c.name, dict(c.arguments or {}))))
    return txt, llamadas[antes:]


async def principal(args):
    config.cargar_dotenv()
    from yoru.chat import acciones
    llamadas = []
    # Imitaciones: nada se abre, se apaga ni se busca de verdad.
    for nombre in ("abrir_programa", "apagar_pc", "buscar_en_navegador", "buscar_archivos"):
        acciones._DISPATCH[nombre] = (lambda n: lambda a, m: (llamadas.append(("hecha", n, a)), "Hecho.")[1])(nombre)
    acciones.TOOLS_QUE_CONFIRMAN.clear()
    acciones.fijar_gestos(GESTOS)
    acciones.registrar_ejecutor_gesto(lambda gid: (llamadas.append(("gesto", gid, {})), 1)[1])
    res = []
    for r in range(args.rondas):
        for texto, espera in FRASES:
            for _ in range(8):
                try:
                    txt, nuevas = await un_turno(texto, llamadas, args.proveedor)
                    break
                except ErrorRemoto as e:
                    if e.tipo != "429":
                        raise
                    s = (e.retry_after or 10) + 1
                    print(f"  429: espero {s:.0f} s", flush=True)
                    await asyncio.sleep(s)
            gesto = next((n for k, n, _a in nuevas if k == "gesto"), None)
            otras = [n for k, n, _a in nuevas if k == "hecha"]
            fila = {"ronda": r + 1, "frase": texto, "espera": espera, "gesto": gesto,
                    "otras_tools": otras, "propuestas": [f"{n}({a})" for k, n, a in nuevas if k == "propuesta"],
                    "respuesta": txt}
            res.append(fila)
            print(f"R{r+1} {texto[:42]!r}: espera {espera}, gesto {gesto}, otras {otras} -> {txt!r}", flush=True)
            await asyncio.sleep(args.pausa)

    piden = [f for f in res if f["espera"]]
    no = [f for f in res if not f["espera"]]
    resumen = {
        "piden_y_lo_hace": f"{sum(1 for f in piden if f['gesto'])}/{len(piden)}",
        "gesto_correcto": f"{sum(1 for f in piden if f['gesto'] and f['espera'] in ('*', f['gesto']))}/{len(piden)}",
        "no_piden_y_lo_hace": f"{sum(1 for f in no if f['gesto'])}/{len(no)}",
        "otras_tools_usadas": sum(len(f["otras_tools"]) for f in res),
    }
    print("\n" + json.dumps(resumen, ensure_ascii=False, indent=1))
    ahora = datetime.datetime.now()
    out = os.path.join(RAIZ, "bancos", "resultados", f"{ahora:%Y-%m-%d_%H%M}_gestos_{args.proveedor}")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump({"resumen": resumen, "turnos": res}, f, ensure_ascii=False, indent=1)
    lineas = [f"# Gestos (hacer_gesto, {args.proveedor}) — {ahora:%Y-%m-%d %H:%M}", "", "```",
              json.dumps(resumen, ensure_ascii=False, indent=1), "```", "",
              "| R | Frase | Espera | Gesto | Otras tools | Respuesta |", "|---|---|---|---|---|---|"]
    for f in res:
        resp = (f["respuesta"] or "").replace("|", "/").replace("\n", " ")
        lineas.append(f"| {f['ronda']} | {f['frase']} | {f['espera'] or '—'} | {f['gesto'] or '—'} | "
                      f"{', '.join(f['otras_tools']) or '—'} | {resp} |")
    with open(out + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    print(f"Resultados: {out}.md")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rondas", type=int, default=2)
    ap.add_argument("--proveedor", default="groq", choices=["groq", "ollama"])
    ap.add_argument("--pausa", type=float, default=15, help="segundos entre turnos (límite de tokens por minuto de Groq)")
    asyncio.run(principal(ap.parse_args()))
