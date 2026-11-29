"""Pruebas de los filtros de texto de chat_sesion: etiqueta de emoción,
marcas (corchetes, llamadas escritas como texto), límite de oraciones y
detección del modo serio.

Sin dependencias: `venv/bin/python tests/test_filtros_texto.py` (sale con 1
si algo falla). También corre con pytest si algún día se instala.

Cada caso de stream se prueba con 300 particiones aleatorias del texto en
fragmentos de 1-5 caracteres, como llegan de Ollama: el resultado tiene que
ser idéntico en todas.
"""
import asyncio
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yoru import config  # noqa: E402
from yoru.chat.chat_sesion import (EJEMPLOS_MODO_SERIO, _extraer_emocion, _limitar_oraciones,  # noqa: E402
                         _para_voz, _quitar_marcas, _un_parrafo, detectar_modo_serio,
                         instruccion_modo_serio)
from yoru.llm import Done, TextDelta  # noqa: E402

PARTICIONES = 300


def _trozos(texto, semilla):
    rnd = random.Random(semilla)
    i, out = 0, []
    while i < len(texto):
        n = rnd.randint(1, 5)
        out.append(texto[i:i + n])
        i += n
    return out


def _pipeline(texto, semilla, max_oraciones=None):
    """Mismo orden que procesar_turno(): emoción -> marcas -> párrafo -> límite."""
    etiquetas, quitados, cortes = [], [], []

    async def gen():
        for t in _trozos(texto, semilla):
            yield TextDelta(t)
        yield Done(reason="stop")

    async def correr():
        s = _un_parrafo(_quitar_marcas(_extraer_emocion(gen(), etiquetas.append), quitados.append))
        if max_oraciones:
            s = _limitar_oraciones(s, max_oraciones, cortes.append)
        out = ""
        async for c in s:
            if isinstance(c, TextDelta):
                out += c.text
        return out
    return asyncio.run(correr()), etiquetas, quitados, cortes


def _unico(texto, **kw):
    resultados = {(o, tuple(e), tuple(q), len(c))
                  for o, e, q, c in (_pipeline(texto, s, **kw) for s in range(PARTICIONES))}
    assert len(resultados) == 1, f"{texto!r}: depende de cómo se parta: {resultados}"
    return resultados.pop()


def test_etiqueta_emocion_al_inicio():
    # La etiqueta del principio es para la cara: sale por on_etiqueta y no
    # llega al texto (ni a _quitar_marcas, que no la ve).
    out, etiquetas, quitados, _ = _unico("[TRISTE] …Es un golpe duro.")
    assert out == "…Es un golpe duro.", out
    assert etiquetas == ("TRISTE",) and quitados == ()


def test_etiquetas_nuevas_de_emocion():
    # Las de la F4 del Live2D (2026-11-29): la más larga, INDIFERENTE, cabe en
    # _RE_ETIQUETA, y todas van a una emoción que entienden los dos motores.
    from yoru.chat.chat_sesion import EMOCIONES
    out, etiquetas, quitados, _ = _unico("[INDIFERENTE] …Qué emocionante. Un hola mundo.")
    assert out == "…Qué emocionante. Un hola mundo.", out
    assert etiquetas == ("INDIFERENTE",) and quitados == ()
    for tag, emo in {"AVERGONZADA": "embarrassed", "INDIFERENTE": "unimpressed", "CONFUNDIDA": "confused",
                     "EMOCIONADA": "excited", "ENAMORADA": "love"}.items():
        assert EMOCIONES[tag] == emo, tag
    from yoru.servidor.rem_avatar_server import EMOCIONES_VALIDAS
    assert set(EMOCIONES.values()) <= EMOCIONES_VALIDAS, set(EMOCIONES.values()) - EMOCIONES_VALIDAS


def test_etiqueta_a_mitad_de_texto():
    out, etiquetas, quitados, _ = _unico("…Eso duele. [TRISTE] Aquí estoy.")
    assert out == "…Eso duele. Aquí estoy.", out
    assert etiquetas == () and quitados == ("[TRISTE]",)


def test_marcas():
    casos = {
        "[ENJOYED abrir_programa('steam')]": "",
        "…Malenia es dura. [ENJOYED abrir_programa('steam')] Ve a entrenar.": "…Malenia es dura. Ve a entrenar.",
        "Ya está. abrir_programa('steam') Disfrútalo, sirviente.": "Ya está. Disfrútalo, sirviente.",
        "Dark Souls (el primero) es mejor.": "Dark Souls (el primero) es mejor.",
        "Un corchete [sin cerrar al final": "Un corchete [sin cerrar al final",
    }
    for entrada, esperado in casos.items():
        out = _unico(entrada)[0]
        assert out == esperado, f"{entrada!r} -> {out!r}"


def test_un_parrafo():
    casos = {
        "…Eso pesa.\nCuéntame qué te pasa.": "…Eso pesa. Cuéntame qué te pasa.",
        "…Técnicamente, nada.\n\nSolo sé que eres mi sirviente.  \n¿Algo más?":
            "…Técnicamente, nada. Solo sé que eres mi sirviente. ¿Algo más?",
        "\n…ah. Hola.": "…ah. Hola.",
        "Sin saltos, tal cual.": "Sin saltos, tal cual.",
    }
    for entrada, esperado in casos.items():
        out = _unico(entrada)[0]
        assert out == esperado, f"{entrada!r} -> {out!r}"


def test_bloque_codigo_y_lista():
    """En el chat y el historial: fuera de los bloques ``` se aplana (la lista
    también); dentro no se toca nada, ni siquiera marcas como arr[0] o
    print('x'). La voz lo aplana todo."""
    entrada = ("…Mira, así:\n```python\narr = [1, 2]\nprint(arr[0])\n```\n"
               "Y recuerda:\n- uno\n- dos\nNo es difícil.")
    esperado = ("…Mira, así:\n```python\narr = [1, 2]\nprint(arr[0])\n```\n"
                "Y recuerda: - uno - dos No es difícil.")
    out, _, quitados, _ = _unico(entrada)
    assert out == esperado, repr(out)
    assert quitados == (), quitados
    # Dos bloques seguidos y un bloque al principio.
    out = _unico("```\na\n```\n```\nb\n```")[0]
    assert out == "```\na\n```\n```\nb\n```", repr(out)
    # Fuera del bloque las marcas se siguen quitando.
    out, _, quitados, _ = _unico("Hecho [ENJOYED]. Código:\n```\nx[0]\n```")
    assert out == "Hecho. Código:\n```\nx[0]\n```" and quitados == ("[ENJOYED]",), (out, quitados)
    voz = _para_voz(esperado)
    assert "\n" not in voz and "```" not in voz, repr(voz)


def test_limite_oraciones():
    texto = "…Uno. Dos, con coma. ¿Tres? Cuatro. Cinco."
    out, _, _, cortes = _unico(texto, max_oraciones=3)
    assert out == "…Uno. Dos, con coma. ¿Tres?", out
    assert cortes == 1
    # Los "…" del principio o a mitad de frase no cuentan como final.
    out, _, _, cortes = _unico("…ah. Sí… pero no. Vale. Otra.", max_oraciones=3)
    assert out == "…ah. Sí… pero no. Vale.", out
    # Los puntos de dentro de un bloque de código no cuentan como oraciones.
    out, _, _, cortes = _unico("Mira. ```\nx = 1. y = 2. z = 3. w = 4.\n``` Listo. Otra. Y otra.", max_oraciones=3)
    assert out == "Mira. ```\nx = 1. y = 2. z = 3. w = 4.\n``` Listo. Otra.", repr(out)
    # Con menos oraciones que el límite no se corta nada.
    out, _, _, cortes = _unico("Una. Dos.", max_oraciones=3)
    assert out == "Una. Dos." and cortes == 0


def test_para_voz():
    assert _para_voz("Hola [FELIZ] sirviente, abrir_programa('x').") == "Hola sirviente."
    assert _para_voz("¡Skill issue! Ve con los npc.") == "skil íshiu. Ve con los enpisí."
    assert _para_voz("まあ、どうでもいい.") == "maa, dou demo íi."


def test_go_shujin_sama_para_voz():
    # Cómo llama Yoru al usuario: en romaji, con o sin guiones, o en kanji.
    for t in ["Claro, go-shujin-sama.", "Claro, Go-Shujin-Sama.", "Claro, goshujinsama.",
              "Claro, go shujin sama.", "Claro, ご主人様.", "Claro, ご主人さま."]:
        assert _para_voz(t) == "Claro, goshuyín sama.", (t, _para_voz(t))
    # No toca palabras que solo se le parecen.
    assert _para_voz("El shujin no vino.") == "El shujin no vino."


def test_modo_serio():
    cfg = config.leer_config_modo_serio()
    serias = {"lo dejamos con mi pareja": "ruptura", "me siento muy aislado": "soledad",
              "perdí el trabajo": "trabajo", "se nos murió mi tío": "muerte",
              "estoy agobiado con todo": "estres", "ya no aguanto la u": "estres",
              "mi novia me dejó, estoy destrozado": "ruptura", "me echaron hoy": "trabajo",
              "falleció mi abuela": "muerte", "estoy deprimido": "estres"}
    no_serias = ["se murió mi personaje en Elden Ring", "terminé el juego",
                 "me echaron de la partida", "hola", "solo quería saber la hora",
                 "el jefe final me mató otra vez", "¿qué anime me recomiendas?"]
    for t, cat in serias.items():
        r = detectar_modo_serio(t, cfg)
        assert r and r[0] == cat, f"{t!r}: esperaba {cat}, salió {r}"
    for t in no_serias:
        assert not detectar_modo_serio(t, cfg), f"no debería ser serio: {t!r}"
    # Cada categoría de config.toml tiene su ejemplo; la glosa solo si aparece.
    assert set(cfg["categorias"]) == set(EJEMPLOS_MODO_SERIO)
    assert "«la u» es la universidad" in instruccion_modo_serio("estres", "ya no aguanto la u", cfg["glosario"])
    assert "Aclaración" not in instruccion_modo_serio("estres", "estoy agobiado", cfg["glosario"])


if __name__ == "__main__":
    fallos = 0
    for nombre, f in list(globals().items()):
        if nombre.startswith("test_") and callable(f):
            try:
                f()
                print(f"ok    {nombre}")
            except AssertionError as e:
                fallos += 1
                print(f"FALLA {nombre}: {e}")
    sys.exit(1 if fallos else 0)
