"""bancos/personalidad.py — A/B de la personalidad: la actual contra la de un commit anterior.

Compara el system prompt (personalidad._INSTRUCCIONES_BASE) y los ejemplos de tono
(ejemplos_tono.EJEMPLOS_TONO) del código actual con los de `--antes <commit>`
(leídos con `git show`, sin tocar el árbol de trabajo). Cada turno pasa por el
camino de la app (chat_sesion.procesar_turno con Groq, sesión nueva por turno, sin
tools), alternando las dos variantes frase a frase. Las respuestas se juzgan a mano;
el banco cuenta solo lo mecánico: etiquetas de emoción, "go-shujin-sama", "baka",
titubeos ("N-no") y largo.

    venv/bin/python bancos/personalidad.py --antes HEAD --rondas 2 --nombre tsundere
Resultados: bancos/resultados/<fecha>_personalidad_<nombre>.{json,md}
"""
import argparse
import asyncio
import datetime
import json
import os
import re
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "bancos"))

from yoru import config  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402

FRASES = [
    "hola yoru",
    "me voy a quedar jugando hasta las 4 de la mañana",
    "hoy no he comido nada, se me pasó",
    "gracias por todo, yoru",
    "eres muy linda",
    "ayer estuve hablando horas con una chica del trabajo",
    "¿qué opinas de ChatGPT?",
    "el ejercicio lo dejo para mañana",
    "explícame qué es una variable en programación",
    "hoy me siento un poco cansado",
    "no, todavía no me voy a dormir, me quedo un rato más",
    "¿te caigo bien?",
]


def _de_git(rev, ruta):
    return subprocess.run(["git", "-C", RAIZ, "show", f"{rev}:{ruta}"], check=True,
                          capture_output=True, text=True).stdout


def variante_git(rev):
    """(instrucciones, ejemplos) de un commit, ejecutando solo esas dos definiciones."""
    ns = {}
    exec(compile(_de_git(rev, "yoru/chat/ejemplos_tono.py"), "ejemplos_tono", "exec"), ns)
    fuente = _de_git(rev, "yoru/chat/personalidad.py")
    m = re.search(r'_INSTRUCCIONES_BASE = """(.*?)"""', fuente, re.S)
    return m.group(1), ns["EJEMPLOS_TONO"]


def aplicar(instrucciones, ejemplos):
    from yoru.chat import chat_sesion, personalidad
    from yoru.llm import Message
    personalidad._INSTRUCCIONES_BASE = instrucciones
    chat_sesion._EJEMPLOS = tuple(
        Message(role=e["role"], content=e["content"], fin_prefijo_cache=(i == len(ejemplos) - 1))
        for i, e in enumerate(ejemplos))


def rasgos(txt):
    t = txt.lower()
    return {"go_shujin": "shujin" in t, "baka": "baka" in t,
            "titubeo": bool(re.search(r"\b(\w)-\1", t)), "palabras": len(txt.split())}


async def principal(args):
    config.cargar_dotenv()
    from groq_modelos import un_turno
    from yoru.chat import personalidad
    import yoru.chat.ejemplos_tono as et
    variantes = {"antes": variante_git(args.antes),
                 "ahora": (personalidad._INSTRUCCIONES_BASE, et.EJEMPLOS_TONO)}
    modelo = config.leer_config_toml()["llm"]["groq"]["model"]
    filas = []
    for r in range(args.rondas):
        for frase in FRASES:
            for nombre, (ins, ejs) in variantes.items():
                aplicar(ins, ejs)
                for _ in range(8):
                    try:
                        res = await un_turno(modelo, frase)
                        break
                    except ErrorRemoto as e:
                        if e.tipo not in ("429", "timeout", "red"):
                            raise
                        espera = (e.retry_after or 10) + 1
                        print(f"  {e.tipo}: espero {espera:.0f} s", flush=True)
                        await asyncio.sleep(espera)
                fila = {"ronda": r + 1, "variante": nombre, "frase": frase,
                        "respuesta": res["respuesta"], "emocion": res["emocion"], **rasgos(res["respuesta"])}
                filas.append(fila)
                print(f"R{r+1} {nombre:5} {frase[:40]!r}: {res['emocion']} {res['respuesta']!r}", flush=True)
                await asyncio.sleep(args.pausa)

    resumen = {}
    for nombre in variantes:
        fs = [f for f in filas if f["variante"] == nombre]
        resumen[nombre] = {
            "turnos": len(fs),
            "con_etiqueta": sum(1 for f in fs if f["emocion"]),
            "go_shujin": sum(f["go_shujin"] for f in fs), "baka": sum(f["baka"] for f in fs),
            "titubeo": sum(f["titubeo"] for f in fs),
            "palabras_media": round(sum(f["palabras"] for f in fs) / max(1, len(fs)), 1)}
    print("\n" + json.dumps(resumen, ensure_ascii=False, indent=1))
    ahora = datetime.datetime.now()
    out = os.path.join(RAIZ, "bancos", "resultados", f"{ahora:%Y-%m-%d_%H%M}_personalidad_{args.nombre}")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump({"antes": args.antes, "resumen": resumen, "turnos": filas}, f, ensure_ascii=False, indent=1)
    lineas = [f"# Personalidad: {args.antes} (antes) frente al código actual (ahora) — {ahora:%Y-%m-%d %H:%M}",
              "", "```", json.dumps(resumen, ensure_ascii=False, indent=1), "```", "",
              "| Frase | R | Antes | Ahora |", "|---|---|---|---|"]
    for r in range(args.rondas):
        for frase in FRASES:
            par = {f["variante"]: f for f in filas if f["ronda"] == r + 1 and f["frase"] == frase}

            def celda(f):
                emo = f"[{','.join(f['emocion'])}] " if f and f["emocion"] else ""
                return (emo + f["respuesta"]).replace("|", "/").replace("\n", " ") if f else "—"
            lineas.append(f"| {frase} | {r + 1} | {celda(par.get('antes'))} | {celda(par.get('ahora'))} |")
    with open(out + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    print(f"Resultados: {out}.md")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--antes", default="HEAD", help="commit con la personalidad de referencia")
    ap.add_argument("--rondas", type=int, default=2)
    ap.add_argument("--nombre", default="ab")
    ap.add_argument("--pausa", type=float, default=12, help="segundos entre turnos (límite de Groq)")
    asyncio.run(principal(ap.parse_args()))
