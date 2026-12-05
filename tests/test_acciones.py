"""Herramientas de la PC (acciones.py) y el bucle de herramientas de procesar_turno.

- resolver_programa(): .desktop de una carpeta falsa (nombre traducido, erratas,
  por tipo, variantes del mismo programa, Hidden/NoDisplay, Steam frente a sus juegos).
- Internet: URLs de páginas conocidas y de búsqueda, solo http/https.
- Lanzar: nunca se abre nada de verdad (subprocess.Popen falso).
- procesar_turno(): la tool se ejecuta, su resultado vuelve al modelo (role="tool")
  y lo que dice después es la respuesta; tool repetida, frase de respaldo, falso
  positivo de abrir_web y el seguimiento corto ("en firefox").
- Cómo va un resultado de tool a cada proveedor (Groq/OpenAI, Ollama, Claude).

    venv/bin/python tests/test_acciones.py
"""
import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yoru.chat import acciones, chat_sesion  # noqa: E402
from yoru.llm import Done, Message, TextDelta, ToolCall, ToolCallChunk  # noqa: E402

fallos = []


def comprobar(cond, msg):
    print(("ok   " if cond else "MAL  ") + msg)
    if not cond:
        fallos.append(msg)


# ── Carpeta de aplicaciones falsa ────────────────────────────────────────
tmp = tempfile.mkdtemp(prefix="yoru_apps_")
DESKTOPS = {
    "firefox.desktop": "Name=Firefox\nName[es]=Navegador Firefox\nGenericName=Web Browser\n"
                       "GenericName[es]=Navegador web\nExec=/usr/lib/firefox/firefox %u\n"
                       "Categories=Network;WebBrowser;\n",
    "google-chrome.desktop": "Name=Google Chrome\nExec=/usr/bin/google-chrome-stable %U\n"
                             "Categories=Network;WebBrowser;\n",
    "steam.desktop": "Name=Steam\nExec=/usr/bin/steam %U\nCategories=Game;\n",
    "juego.desktop": "Name=Hollow Knight\nExec=steam steam://rungameid/367520\nCategories=Game;\n",
    "foot.desktop": "Name=Foot\nExec=foot\nCategories=System;TerminalEmulator;\n",
    "footclient.desktop": "Name=Foot Client\nExec=footclient\nCategories=System;TerminalEmulator;\n",
    "foot-server.desktop": "Name=Foot Server\nExec=foot --server\nCategories=System;TerminalEmulator;\n",
    "oculto.desktop": "Name=Programa Oculto\nExec=oculto\nNoDisplay=true\n",
    "borrado.desktop": "Name=Borrado\nExec=borrado\nHidden=true\n",
    "vesktop.desktop": "Name=Vesktop\nGenericName=Discord client\nKeywords=discord;chat;\nExec=vesktop %U\n",
    "code.desktop": "Name=Visual Studio Code\nExec=/usr/bin/code %F\nCategories=Development;\n",
}
for fn, cuerpo in DESKTOPS.items():
    with open(os.path.join(tmp, fn), "w", encoding="utf-8") as f:
        f.write("[Desktop Entry]\nType=Application\n" + cuerpo)
acciones._dirs_aplicaciones = lambda: [tmp]
acciones._cache_apps["t"] = 0.0
acciones._predeterminado = lambda cmd: "google-chrome.desktop" if cmd and "default-web-browser" in cmd else None

for pedido, esperado in [
    ("firefox", "Firefox"), ("Firefox", "Firefox"), ("el firefox", "Firefox"), ("firefos", "Firefox"),
    ("navegador firefox", "Firefox"), ("el navegador", "Google Chrome"), ("chrome", "Google Chrome"),
    ("steam", "Steam"), ("hollow knight", "Hollow Knight"), ("terminal", "Foot"), ("la consola", "Foot"),
    ("discord", "Vesktop"), ("vscode", None), ("visual studio code", "Visual Studio Code"),
]:
    estado, apps = acciones.resolver_programa(pedido)
    if esperado is None:
        comprobar(estado != "ok" or apps[0]["nombre"] == "Visual Studio Code",
                  f"{pedido!r} -> {estado} {[a['nombre'] for a in apps]}")
        continue
    comprobar(estado == "ok" and apps[0]["nombre"] == esperado,
              f"{pedido!r} -> {esperado} ({estado}: {[a['nombre'] for a in apps]})")
for pedido in ("programa oculto", "borrado", "youtube"):
    estado, apps = acciones.resolver_programa(pedido)
    comprobar(estado == "nada", f"{pedido!r} no es un programa ({estado})")

# ── URLs ────────────────────────────────────────────────────────────────
for sitio, url in [("youtube", "https://www.youtube.com"), ("YouTube", "https://www.youtube.com"),
                   ("whatsapp", "https://web.whatsapp.com"), ("reddit.com", "https://reddit.com"),
                   ("https://example.org/a?b=1", "https://example.org/a?b=1"),
                   ("javascript:alert(1)", None), ("file:///etc/passwd", None),
                   ("hola mundo", None), ("https://a b.com", None)]:
    comprobar(acciones.url_de_sitio(sitio) == url, f"url_de_sitio({sitio!r}) = {url}")
for consulta, sitio, url in [
    ("aprender japonés", "youtube", "https://www.youtube.com/results?search_query=aprender+japon%C3%A9s"),
    ("gatos", "imagenes", "https://www.google.com/search?tbm=isch&q=gatos"),
    ("Medellín", "mapas", "https://www.google.com/maps/search/Medell%C3%ADn"),
    ("qué es un isekai", "inventado", "https://www.google.com/search?q=qu%C3%A9+es+un+isekai"),
    ("portátil gamer", "mercado libre", "https://listado.mercadolibre.com.co/port%C3%A1til-gamer"),
]:
    comprobar(acciones.url_de_busqueda(consulta, sitio) == url, f"búsqueda {consulta!r} en {sitio}")

# ── Lanzar (Popen falso: nunca se abre nada) ─────────────────────────────
lanzados = []


class PopenFalso:
    def __init__(self, args, **kw):
        lanzados.append(list(args))
        comprobar(kw.get("stdout") is not None and kw.get("start_new_session"),
                  f"{args[0]}: salida fuera del log y en su propia sesión")

    def wait(self, timeout=None):
        return 0


acciones.subprocess.Popen = PopenFalso
r = acciones.abrir_programa("firefox")
comprobar(r.startswith("HECHO") and lanzados[-1][:2] == ["gio", "launch"], f"abrir firefox con gio: {r}")
r = acciones.abrir_programa("youtube")
comprobar(r.startswith("HECHO") and lanzados[-1] == ["xdg-open", "https://www.youtube.com"],
          f"'youtube' no es un programa: se abre la página ({r})")
r = acciones.abrir_programa("photoshop")
comprobar(r.startswith("NO EXISTE") and "abrir_web" in r, f"programa que no existe: {r}")
r = acciones.buscar_en_internet("aprender japonés", "youtube", "firefox")
comprobar(lanzados[-1] == ["/usr/lib/firefox/firefox",
                           "https://www.youtube.com/results?search_query=aprender+japon%C3%A9s"],
          f"búsqueda en un navegador concreto, %u sustituido: {lanzados[-1]}")
r = acciones.abrir_web("netflix", "opera")
comprobar(r.startswith("ERROR") and "opera" in r, f"navegador que no existe: {r}")
r = acciones.abrir_web("javascript:alert(1)")
comprobar(r.startswith("ERROR") and lanzados[-1][0] != "javascript:alert(1)", f"nada que no sea http(s): {r}")
comprobar(acciones.frase_respaldo("HECHO: se abrió Firefox.") == "…Ya está.", "frase de respaldo si salió bien")

# ── Proveedores: el resultado de una tool en cada formato ────────────────
from yoru.llm.claude import _mensaje_claude  # noqa: E402
from yoru.llm.groq import _mensaje_openai  # noqa: E402
from yoru.llm.local import _mensaje_ollama  # noqa: E402

call = ToolCall(id="c1", name="abrir_web", arguments={"sitio": "youtube"})
pedida = Message(role="assistant", content="", tool_calls=[call])
resultado = Message(role="tool", content="HECHO", tool_call_id="c1", tool_name="abrir_web")
o = _mensaje_openai(pedida)
comprobar(o["tool_calls"][0]["function"]["arguments"] == '{"sitio": "youtube"}' and o["content"] is None,
          "Groq: argumentos como texto JSON")
comprobar(_mensaje_openai(resultado) == {"role": "tool", "tool_call_id": "c1", "content": "HECHO"},
          "Groq: resultado con tool_call_id")
comprobar(_mensaje_ollama(pedida)["tool_calls"][0]["function"]["arguments"] == {"sitio": "youtube"},
          "Ollama: argumentos como objeto")
comprobar(_mensaje_ollama(resultado) == {"role": "tool", "tool_name": "abrir_web", "content": "HECHO"},
          "Ollama: resultado con tool_name")
comprobar(_mensaje_claude(pedida)["content"][0]["type"] == "tool_use"
          and _mensaje_claude(resultado)["content"][0]["tool_use_id"] == "c1", "Claude: tool_use y tool_result")


# ── Bucle de herramientas en procesar_turno ──────────────────────────────
class ModeloFalso:
    """Contesta con lo que haya en `guion` (una lista por llamada): un dict
    {tool: (nombre, args)} o un texto. Guarda lo que recibe en cada llamada."""

    def __init__(self, guion):
        self.guion = list(guion)
        self.recibido = []

    async def stream_chat(self, system, messages, tools=None):
        self.recibido.append((list(messages), [t.name for t in tools or []]))
        paso = self.guion.pop(0) if self.guion else ""
        if isinstance(paso, tuple):
            yield ToolCallChunk(ToolCall(id=f"id{len(self.recibido)}", name=paso[0], arguments=paso[1]))
            yield Done(reason="tool_calls")
        else:
            if paso:
                yield TextDelta(paso)
            yield Done(reason="stop")


class Sesion:
    def __init__(self, modelo):
        self.provider = modelo
        self.historial = []
        self.presupuesto = None
        self.tools_turno_anterior = False


ejecutadas = []


async def ejecutar_falso(nombre, argumentos, **kw):
    ejecutadas.append((nombre, argumentos))
    return f"HECHO: {nombre} {argumentos}"

acciones.ejecutar_tool_async = ejecutar_falso
TOOLS = acciones.tools_disponibles("escritorio")


def turno(sesion, texto):
    dichos = []
    t, _done, _h = asyncio.run(chat_sesion.procesar_turno(
        sesion, texto, {}, {}, tools=TOOLS, on_delta=dichos.append))
    return t, "".join(dichos)


# 1) La tool se ejecuta y el modelo cuenta el resultado.
m = ModeloFalso([("buscar_en_internet", {"consulta": "aprender japonés", "sitio": "youtube"}),
                 "…Ahí tienes tus videos, Amo."])
s = Sesion(m)
ejecutadas.clear()
texto, dicho = turno(s, "Búscame un video en youtube sobre aprender japonés")
comprobar(ejecutadas == [("buscar_en_internet", {"consulta": "aprender japonés", "sitio": "youtube"})],
          "se ejecuta la búsqueda")
segunda = m.recibido[1][0]
comprobar(segunda[-1].role == "tool" and segunda[-1].content.startswith("HECHO")
          and segunda[-2].tool_calls and segunda[-2].tool_calls[0].name == "buscar_en_internet",
          "la segunda llamada lleva la tool call y su resultado")
comprobar(texto == dicho == "…Ahí tienes tus videos, Amo.", f"responde el modelo, no una frase fija: {texto!r}")
comprobar([x.role for x in s.historial] == ["user", "assistant"] and s.historial[-1].content == texto,
          "el historial guarda solo el texto final")
comprobar(s.tools_turno_anterior, "el turno queda marcado como de herramientas")

# 2) Seguimiento corto sin disparador: lleva tools y se entiende con el anterior.
m.guion = [("buscar_en_internet", {"consulta": "aprender japonés", "sitio": "youtube", "navegador": "firefox"}),
           "Ya. En tu Firefox. Contento."]
m.recibido.clear()
ejecutadas.clear()
# Un intento que falló (429) deja su mensaje en el historial sin respuesta.
s.historial.append(Message(role="user", content="En el navegador firefox"))
texto, _ = turno(s, "En el navegador firefox")
comprobar(m.recibido[0][1] and ejecutadas and ejecutadas[0][1].get("navegador") == "firefox",
          f"«En el navegador firefox» sigue el pedido ({m.recibido[0][1]})")
m.guion = ["No."]
m.recibido.clear()
turno(s, "por qué")
comprobar(bool(m.recibido[0][1]), "otro seguimiento corto también lleva tools")
m.guion = ["Aburrido."]
m.recibido.clear()
turno(s, "hoy hizo mucho calor y no pude dormir nada en toda la noche, de verdad estoy fatal")
comprobar(not m.recibido[0][1], "un mensaje largo sin disparador ya no lleva tools")

# 3) La misma tool dos veces: no se repite; si no hay texto, la frase de respaldo.
m = ModeloFalso([("abrir_programa", {"nombre": "firefox"}), ("abrir_programa", {"nombre": "firefox"})])
s = Sesion(m)
ejecutadas.clear()
texto, dicho = turno(s, "abre firefox")
comprobar(len(ejecutadas) == 1, f"no repite la misma tool ({len(ejecutadas)} ejecuciones)")
comprobar(texto == dicho == "…Ya está.", f"sin respuesta del modelo, la de respaldo: {texto!r}")

# 4) Falla una y prueba otra (como mucho 3 llamadas al modelo).
m = ModeloFalso([("abrir_programa", {"nombre": "youtube"}), ("abrir_web", {"sitio": "youtube"}),
                 ("abrir_web", {"sitio": "google"}), "nunca llega"])
s = Sesion(m)
ejecutadas.clear()
texto, _ = turno(s, "abre youtube")
comprobar([e[0] for e in ejecutadas] == ["abrir_programa", "abrir_web"] and len(m.recibido) == 3,
          f"encadena dos tools y para en la 3.ª llamada ({[e[0] for e in ejecutadas]}, {len(m.recibido)})")

# 5) Nombrar youtube en la charla no basta para abrirlo: se repite sin tools.
m = ModeloFalso([("abrir_web", {"sitio": "youtube"}), "…Qué interesante. No."])
s = Sesion(m)
ejecutadas.clear()
texto, _ = turno(s, "ayer vi un video en youtube de gatos")
comprobar(not ejecutadas and m.recibido[1][1] == [] and texto == "…Qué interesante. No.",
          "abrir_web sin pedido se descarta y contesta sin tools")

# 6) Si el modelo falla tras la acción, no se pierde: frase de respaldo.
class ModeloQueSeCae(ModeloFalso):
    async def stream_chat(self, system, messages, tools=None):
        if self.recibido:
            raise RuntimeError("sin red")
        async for c in super().stream_chat(system, messages, tools):
            yield c


m = ModeloQueSeCae([("abrir_programa", {"nombre": "steam"})])
texto, _ = turno(Sesion(m), "abre steam")
comprobar(texto == "…Ya está.", f"el modelo se cae tras actuar: respaldo ({texto!r})")

# 7) Tras una herramienta, un 429 corto de Groq se espera (no carga Ollama en frío);
#    en un turno normal, el 429 va directo al respaldo como siempre.
from yoru.llm.respaldo import RespaldoProvider  # noqa: E402
from yoru.remoto import ErrorRemoto  # noqa: E402


class GroqFalso:
    modelo = "groq-falso"

    def __init__(self):
        self.llamadas = 0

    async def stream_chat(self, system, messages, tools=None):
        self.llamadas += 1
        if self.llamadas == 2:   # la segunda llamada (la que cuenta el resultado) choca con el límite
            raise ErrorRemoto("429", "límite", retry_after=0.1, status=429)
        if self.llamadas == 1:
            yield ToolCallChunk(ToolCall(id="g1", name="abrir_programa", arguments={"nombre": "steam"}))
            yield Done(reason="tool_calls")
        else:
            yield TextDelta("Steam. Disfruta perdiendo.")
            yield Done(reason="stop")


class LocalFalso:
    modelo = "local-falso"
    num_ctx = None
    usado = 0

    def descargar(self):
        pass

    async def stream_chat(self, system, messages, tools=None):
        LocalFalso.usado += 1
        yield TextDelta("respuesta local")
        yield Done(reason="stop")


groq = GroqFalso()
resp = RespaldoProvider(groq, LocalFalso())
texto, _ = turno(Sesion(resp), "abre steam")
comprobar(texto == "Steam. Disfruta perdiendo." and LocalFalso.usado == 0 and groq.llamadas == 3,
          f"429 corto tras la tool: espera y responde Groq ({texto!r}, local {LocalFalso.usado})")
comprobar(resp.espera_429_max_s == 0, "la espera vuelve a 0 después")


class GroqSiempre429(GroqFalso):
    async def stream_chat(self, system, messages, tools=None):
        raise ErrorRemoto("429", "límite", retry_after=0.1, status=429)
        yield


resp = RespaldoProvider(GroqSiempre429(), LocalFalso())
texto, _ = turno(Sesion(resp), "hola, qué tal")
comprobar(texto == "respuesta local", "en un turno normal el 429 va al respaldo sin esperar")

# buscar_archivos no entra en carpetas ocultas, de programas ni protegidas.
casa = os.path.expanduser("~")
comprobar(acciones._carpeta_buscable(casa, "Documentos") and acciones._carpeta_buscable(casa, "Música"),
          "entra en las carpetas normales")
for d in (".ssh", ".config", ".cache", ".local", "node_modules", "venv", "__pycache__"):
    comprobar(not acciones._carpeta_buscable(casa, d), f"no entra en {d}")
comprobar(not acciones._carpeta_buscable("/tmp", "algo"), "ni fuera de la carpeta personal")

# 8) Un turno que falla no deja su mensaje en el historial sin respuesta (antes
# se quedaba y el siguiente turno lo arrastraba), ni aunque ya hubiera dicho algo.
class ModeloQueFalla(ModeloFalso):
    async def stream_chat(self, system, messages, tools=None):
        if self.guion and self.guion[0] == "falla":
            self.guion.pop(0)
            raise ErrorRemoto("429", "límite", retry_after=1, status=429)
        if self.guion and self.guion[0] == "corta":
            self.guion.pop(0)
            yield TextDelta("Medio")
            raise ErrorRemoto("red", "cortada", con_texto=True)
        async for c in super().stream_chat(system, messages, tools):
            yield c


s = Sesion(ModeloQueFalla(["Hola, Amo.", "falla", "corta", "Ya."]))
turno(s, "hola")
for intento in ("qué hora es", "y ahora"):
    try:
        turno(s, intento)
        comprobar(False, f"«{intento}» tenía que fallar")
    except ErrorRemoto:
        pass
comprobar([(x.role, x.content) for x in s.historial] == [("user", "hola"), ("assistant", "Hola, Amo.")],
          f"los turnos fallidos no quedan en el historial ({[(x.role, x.content) for x in s.historial]})")
turno(s, "hola otra vez")
comprobar([x.role for x in s.historial] == ["user", "assistant"] * 2, "y el siguiente turno va normal")
s.historial.clear()   # un 'reset' a mitad no se toca: no hay nada que quitar
try:
    turno(Sesion(ModeloQueFalla(["falla"])), "solo")
except ErrorRemoto:
    pass
comprobar(True, "fallar con el historial vacío no rompe nada")

print()
print("TODO BIEN" if not fallos else f"{len(fallos)} FALLOS")
sys.exit(1 if fallos else 0)
