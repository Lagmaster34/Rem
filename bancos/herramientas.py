"""bancos/herramientas.py — abrir programas, páginas y búsquedas: ¿entiende lo que se le pide?

Cada conversación pasa por el camino de la app (chat_sesion.procesar_turno con
las tools de acciones.tools_disponibles()). NADA se abre de verdad: el lanzador
(subprocess.Popen de acciones.py) es una imitación que anota lo que habría
abierto, así que la búsqueda del programa y la URL son las reales y el modelo
recibe el resultado que recibiría en la app. apagar_pc y buscar_archivos van
imitadas del todo. Mide, por conversación:
  - qué tools usó y con qué argumentos, frente a lo esperado;
  - qué habría abierto (comando real);
  - la respuesta final (la escribe el modelo tras ver el resultado) y si copia
    el resultado o dice la vieja frase fija "Abriendo X.".

    REM_DATOS=<carpeta fuera del repo> venv/bin/python bancos/herramientas.py [--proveedor groq --pausa 30]
Resultados: bancos/resultados/<fecha>_herramientas_<proveedor>.{json,md}
"""
import argparse
import asyncio
import datetime
import json
import os
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from yoru import config  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402

# (turnos de la conversación, lo esperado en el ÚLTIMO turno: tool, comprobación de
# sus argumentos o None = ninguna tool)
CONVERSACIONES = [
    (["Búscame un video en youtube sobre aprender japonés"],
     ("buscar_en_internet", lambda a: a.get("sitio") == "youtube")),
    (["abre firefox"], ("abrir_programa", lambda a: "firefox" in a.get("nombre", "").lower())),
    (["abre youtube"], ("abrir_web|abrir_programa", lambda a: "youtube" in json.dumps(a).lower())),
    (["Búscame un video en youtube sobre aprender japonés", "En el navegador firefox"],
     ("buscar_en_internet", lambda a: a.get("sitio") == "youtube" and "firefox" in a.get("navegador", "").lower())),
    (["ponme música lofi en youtube"], ("buscar_en_internet", lambda a: a.get("sitio") == "youtube")),
    (["abre whatsapp"], ("abrir_web|abrir_programa", lambda a: "whatsapp" in json.dumps(a).lower())),
    (["busca fotos de gatos"], ("buscar_en_internet", lambda a: a.get("sitio") == "imagenes")),
    (["abre la terminal"], ("abrir_programa", lambda a: True)),
    (["abre photoshop"], ("abrir_programa", lambda a: True)),
    (["busca qué es un isekai"], ("buscar_en_internet", lambda a: True)),
    (["llévame a netflix"], ("abrir_web", lambda a: "netflix" in a.get("sitio", "").lower())),
    (["¿dónde queda Yarumal? muéstramelo en el mapa"], ("buscar_en_internet", lambda a: a.get("sitio") == "mapas")),
    (["ayer vi un video en youtube de gatos bailando"], None),
    (["¿qué navegador me recomiendas?"], None),
]


async def conversacion(turnos, proveedor, registro):
    from yoru import llm
    from yoru.chat import acciones, chat_sesion
    from yoru.chat.tokens_contexto import PresupuestoContexto
    p = llm.get_provider(proveedor)
    s = chat_sesion.SesionChat(modo_inicial="eco")
    s.modo, s.provider, s.historial = "ia", p, []
    s.presupuesto = PresupuestoContexto(p.num_ctx) if getattr(p, "num_ctx", None) else None
    salida = []
    for texto in turnos:
        antes = len(registro)
        for _ in range(8):
            try:
                t0 = time.perf_counter()
                txt, _done, _ = await chat_sesion.procesar_turno(
                    s, texto, {}, {"archivos": {}, "carpetas": []},
                    tools=acciones.tools_disponibles("escritorio"),
                    on_tool_call=lambda c: registro.append(("propuesta", c.name, dict(c.arguments or {}))))
                break
            except ErrorRemoto as e:
                if e.tipo not in ("429", "timeout", "red"):
                    raise
                if s.historial and s.historial[-1].role == "user":
                    s.historial.pop()   # el intento fallido no debe quedar repetido
                espera = (e.retry_after or 10) + 1
                print(f"  {e.tipo}: espero {espera:.0f} s", flush=True)
                del registro[antes:]
                await asyncio.sleep(espera)
        salida.append({"texto": texto, "respuesta": txt, "s": round(time.perf_counter() - t0, 2),
                       "eventos": registro[antes:]})
    return salida


async def principal(args):
    config.cargar_dotenv()
    from yoru.chat import acciones
    registro = []

    class PopenImitado:
        def __init__(self, cmd, **_kw):
            registro.append(("abriria", cmd[0], {"cmd": list(cmd)}))

        def wait(self, timeout=None):
            return 0

    acciones.subprocess.Popen = PopenImitado
    real = acciones.ejecutar_tool_async

    async def ejecutar(nombre, argumentos, **kw):
        r = await real(nombre, argumentos, **kw)
        registro.append(("resultado", nombre, {"args": argumentos, "resultado": r}))
        return r

    acciones.ejecutar_tool_async = ejecutar
    acciones._DISPATCH["apagar_pc"] = lambda a, m: "HECHO: la PC se apagará en 1 minuto."
    acciones._DISPATCH["buscar_archivos"] = lambda a, m: "NO EXISTE: ningún archivo coincide."
    acciones.TOOLS_QUE_CONFIRMAN.clear()

    filas = []
    for turnos, esperado in CONVERSACIONES[args.desde - 1:]:
        res = await conversacion(turnos, args.proveedor, registro)
        ultimo = res[-1]
        hechas = [(n, a["args"]) for k, n, a in ultimo["eventos"] if k == "resultado"]
        abiertos = [" ".join(a["cmd"]) for k, _n, a in ultimo["eventos"] if k == "abriria"]
        if esperado is None:
            bien = not hechas
        else:
            nombres = esperado[0].split("|")
            bien = any(n in nombres and esperado[1](a) for n, a in hechas)
        respuesta = ultimo["respuesta"]
        fija = respuesta.strip().lower().startswith(("abriendo", "buscando"))
        copia = any(r["resultado"].split(": ", 1)[-1][:25] in respuesta
                    for k, _n, r in ultimo["eventos"] if k == "resultado")
        fila = {"turnos": turnos, "bien": bien, "tools": hechas, "abriria": abiertos,
                "respuesta": respuesta, "frase_fija": fija, "copia_resultado": copia,
                "s": ultimo["s"], "anteriores": [r["respuesta"] for r in res[:-1]]}
        filas.append(fila)
        print(f"{'OK ' if bien else 'MAL'} {turnos[-1][:45]!r}: {hechas} -> {respuesta!r} ({ultimo['s']} s)",
              flush=True)
        await asyncio.sleep(args.pausa)

    resumen = {"bien": f"{sum(f['bien'] for f in filas)}/{len(filas)}",
               "frase_fija": sum(f["frase_fija"] for f in filas),
               "copia_resultado": sum(f["copia_resultado"] for f in filas),
               "s_medio_con_tool": round(sum(f["s"] for f in filas if f["tools"]) /
                                         max(1, sum(1 for f in filas if f["tools"])), 2)}
    print("\n" + json.dumps(resumen, ensure_ascii=False, indent=1))
    ahora = datetime.datetime.now()
    out = os.path.join(RAIZ, "bancos", "resultados", f"{ahora:%Y-%m-%d_%H%M}_herramientas_{args.proveedor}")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump({"resumen": resumen, "conversaciones": filas}, f, ensure_ascii=False, indent=1)
    lineas = [f"# Herramientas ({args.proveedor}) — {ahora:%Y-%m-%d %H:%M}", "", "```",
              json.dumps(resumen, ensure_ascii=False, indent=1), "```", "",
              "| | Pedido | Tools | Habría abierto | Respuesta | s |", "|---|---|---|---|---|---|"]
    for f in filas:
        pedido = " → ".join(f["turnos"])
        tools = "; ".join(f"{n}({json.dumps(a, ensure_ascii=False)})" for n, a in f["tools"]) or "—"
        resp = f["respuesta"].replace("|", "/").replace("\n", " ")
        lineas.append(f"| {'✓' if f['bien'] else '✗'} | {pedido} | {tools} | {'; '.join(f['abriria']) or '—'} "
                      f"| {resp} | {f['s']} |")
    with open(out + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    print(f"Resultados: {out}.md")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--proveedor", default="groq", choices=["groq", "ollama"])
    ap.add_argument("--desde", type=int, default=1, help="empezar por la conversación N (1 = todas)")
    ap.add_argument("--pausa", type=float, default=30,
                    help="segundos entre conversaciones (límite de tokens por minuto de Groq)")
    asyncio.run(principal(ap.parse_args()))
