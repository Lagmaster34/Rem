#!/usr/bin/env python
"""yoru_narrar.py — narración de un video con la voz Qwen s42 y el tiempo de cada palabra.

    python herramientas/yoru_narrar.py script.json --salida salida/

script.json es una lista de líneas:
    {"id": "l01", "seccion": "gancho", "lang": "es"|"ja",
     "text": "lo que dice (escrito como suena)", "cap": "lo que se ve en pantalla",
     "pausa_despues": 0.4}

Por cada línea genera 4 tomas con semillas distintas (salida/tomas/<id>_tN.wav), las
transcribe con Whisper (faster-whisper `small`, el mismo con el que se midió el 96-97 %
de las voces Qwen) y se queda con la de menor WER contra `text` (si empatan, la más
corta). Recorta los silencios de los extremos (−45 dB, deja 60 ms), normaliza a pico
−1 dBFS y une las líneas con `pausa_despues` segundos de silencio entre una y otra:
    salida/narracion.wav   mono, 48 kHz, 16 bits
    salida/palabras.json   cada línea y cada palabra de `cap` con su inicio y fin (s)
    salida/reporte.txt     toma elegida, WER y duración por línea

Usa el modelo, la carga, los grafos CUDA y las referencias de las voces «s42, voz
española» y «s42, voz japonesa» de la app (config.toml, herramientas/qwen_voz_servidor.py),
sin cambiar nada de ella. Corre con el Python de Qwen ([tts.qwen].python; si se lanza con
otro, se relanza solo con ese); Whisper, con el venv de la app (es donde está instalado).
No arranca si Yoru está abierta: las dos necesitan la tarjeta gráfica.
"""
import argparse
import difflib
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
import qwen_voz_servidor as qs  # noqa: E402  (solo biblioteca estándar al importarlo)

ENTORNO_ORIGINAL = dict(os.environ)   # para Whisper, sin el HF_HOME de Qwen
TOMAS = 4
SR_SALIDA = 48000
UMBRAL_DB = -45.0
MARGEN_S = 0.060
VENTANA_S = 0.010
PICO_DBFS = -1.0
WER_REVISAR = 0.15
VOZ_POR_IDIOMA = {"es": "yoru_qwen_es", "ja": "yoru_qwen_ja"}
PUERTOS_YORU = (18765, 18766, 18767)   # avatar HTTP, WebSocket, servidor de voces Qwen
WHISPER_INTERNO = "--whisper-interno"


def aviso(msg):
    print(msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- entrada

def quitar_pesos(cap):
    """Quita los pesos de duración de los guiones viejos («96|3» → «96»): aquí
    los tiempos de cada palabra son reales (Whisper), no se reparten por pesos."""
    return " ".join(re.sub(r"\|\s*\d+(?:[.,]\d+)?", "", cap).split())


def leer_script(ruta):
    with open(ruta, encoding="utf-8") as f:
        lineas = json.load(f)
    if not isinstance(lineas, list) or not lineas:
        raise ValueError("script.json tiene que ser una lista de líneas, no vacía")
    vistos = set()
    for n, l in enumerate(lineas, 1):
        if not isinstance(l, dict):
            raise ValueError(f"línea {n}: no es un objeto")
        lid = str(l.get("id", ""))
        if not lid or not all(c.isalnum() or c in "-_" for c in lid):
            raise ValueError(f"línea {n}: id {lid!r} vacío o con caracteres raros (solo letras, números, - y _)")
        if lid in vistos:
            raise ValueError(f"línea {n}: id {lid!r} repetido")
        vistos.add(lid)
        if l.get("lang") not in VOZ_POR_IDIOMA:
            raise ValueError(f"línea {lid}: lang tiene que ser \"es\" o \"ja\"")
        if not str(l.get("text", "")).strip():
            raise ValueError(f"línea {lid}: text vacío")
        l["id"] = lid
        l["text"] = str(l["text"]).strip()
        l["cap"] = quitar_pesos(str(l.get("cap") or l["text"]))
        l["seccion"] = l.get("seccion", "")
        l["pausa_despues"] = float(l.get("pausa_despues") or 0.0)
        if l["pausa_despues"] < 0:
            raise ValueError(f"línea {lid}: pausa_despues negativa")
    return lineas


def yoru_abierta():
    """Motivos para creer que Yoru (o su servidor de voces) está corriendo."""
    motivos = []
    for d in os.listdir("/proc"):
        if not d.isdigit() or int(d) == os.getpid():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                args = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        if any(os.path.basename(a) in ("rem_chat.py", "qwen_voz_servidor.py") or a == "yoru.app.rem_chat"
               for a in args[1:3]):
            motivos.append(f"proceso {d}: {' '.join(args)[:100]}")
    for puerto in PUERTOS_YORU:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", puerto)) == 0:
                motivos.append(f"puerto {puerto} ocupado")
    return motivos


# ---------------------------------------------------------------- texto y tiempos

def clave(palabra):
    """Minúsculas y sin puntuación (ni símbolos): lo que se compara."""
    return "".join(c for c in unicodedata.normalize("NFKC", palabra).lower() if c.isalnum())


_UNIDADES = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce "
             "quince dieciseis diecisiete dieciocho diecinueve veinte veintiuno veintidos veintitres "
             "veinticuatro veinticinco veintiseis veintisiete veintiocho veintinueve").split()
_DECENAS = {3: "treinta", 4: "cuarenta", 5: "cincuenta", 6: "sesenta", 7: "setenta", 8: "ochenta",
            9: "noventa"}
_CENTENAS = {1: "ciento", 2: "doscientos", 3: "trescientos", 4: "cuatrocientos", 5: "quinientos",
             6: "seiscientos", 7: "setecientos", 8: "ochocientos", 9: "novecientos"}
_LETRAS = dict(zip("abcdefghijklmnopqrstuvwxyz",
                   ("a be ce de e efe ge hache i jota ka ele eme ene o pe cu erre ese te u uve "
                    "uvedoble equis ye zeta").split()))


def numero_en_palabras(n):
    """96 → «noventa y seis» (sin tildes: así se comparan)."""
    if n < 30:
        return _UNIDADES[n]
    if n < 100:
        return _DECENAS[n // 10] + ("" if n % 10 == 0 else " y " + _UNIDADES[n % 10])
    if n < 1000:
        return "cien" if n == 100 else _CENTENAS[n // 100] + ("" if n % 100 == 0 else " " + numero_en_palabras(n % 100))
    if n < 1_000_000:
        miles = "mil" if n // 1000 == 1 else numero_en_palabras(n // 1000) + " mil"
        return miles + ("" if n % 1000 == 0 else " " + numero_en_palabras(n % 1000))
    if n < 1_000_000_000:
        mill = "un millon" if n // 1_000_000 == 1 else numero_en_palabras(n // 1_000_000) + " millones"
        return mill + ("" if n % 1_000_000 == 0 else " " + numero_en_palabras(n % 1_000_000))
    return " ".join(_UNIDADES[int(d)] for d in str(n))


def claves_es(palabra):
    """Una palabra (separada por espacios) → las palabras que se oyen, para
    comparar: minúsculas, sin puntuación ni tildes, y además lo que Whisper (o
    `cap`) escribe distinto de como suena: «96%» → noventa y seis por ciento,
    «TTS» → te te ese, «Chuen3» → chuen tres."""
    p = unicodedata.normalize("NFKC", palabra).replace("%", " por ciento ")
    res = []
    for trozo in re.findall(r"\d+|[^\W\d_]+", p):
        if trozo.isdigit():
            res += numero_en_palabras(int(trozo)).split()
        elif 2 <= len(trozo) <= 5 and trozo.isascii() and trozo.isupper():
            res += [_LETRAS[c] for c in trozo.lower()]          # sigla: se deletrea
        else:
            sin_tildes = "".join(c for c in unicodedata.normalize("NFD", trozo.lower())
                                 if not unicodedata.combining(c))
            res.append(sin_tildes)
    return [k for k in res if k]


def fichas(texto, lang):
    """Palabras normalizadas; en japonés (sin espacios), caracteres."""
    if lang == "ja":
        return list(clave(texto))
    return [k for p in texto.split() for k in claves_es(p)]


def distancia(a, b):
    previa = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        fila = [i]
        for j, y in enumerate(b, 1):
            fila.append(min(previa[j] + 1, fila[j - 1] + 1, previa[j - 1] + (x != y)))
        previa = fila
    return previa[-1]


def wer(ref, hip):
    return distancia(ref, hip) / max(1, len(ref))


def repartir(ini, fin, pesos):
    """Parte [ini, fin] en tramos seguidos, proporcionales a los pesos (letras)."""
    fin = max(fin, ini)
    total = sum(max(1, p) for p in pesos)
    tramos, t = [], ini
    for p in pesos:
        siguiente = t + (fin - ini) * max(1, p) / total
        tramos.append((t, siguiente))
        t = siguiente
    return tramos


def alinear(destino, origen, tiempos_origen):
    """Pasa los tiempos de las palabras `origen` a las `destino` (listas de claves)
    alineándolas con difflib. Las iguales (o un tramo distinto con el mismo número
    de palabras) se copian una a una; un tramo distinto con otro número de palabras
    se reparte entre las de destino por sus letras. Las que no tienen pareja quedan
    en None."""
    res = [None] * len(destino)
    sm = difflib.SequenceMatcher(None, destino, origen, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            res[i1:i2] = tiempos_origen[j1:j2]
        elif op == "replace":
            res[i1:i2] = repartir(tiempos_origen[j1][0], tiempos_origen[j2 - 1][1],
                                  [len(d) for d in destino[i1:i2]])
    return res


def rellenar(tiempos, pesos, ini, fin):
    """Las palabras sin tiempo se reparten el hueco entre sus vecinas."""
    tiempos = list(tiempos)
    i = 0
    while i < len(tiempos):
        if tiempos[i] is not None:
            i += 1
            continue
        j = i
        while j < len(tiempos) and tiempos[j] is None:
            j += 1
        izq = tiempos[i - 1][1] if i > 0 else ini
        der = tiempos[j][0] if j < len(tiempos) else fin
        tiempos[i:j] = repartir(izq, max(izq, der), pesos[i:j])
        i = j
    return tiempos


def palabras_de_pantalla(cap):
    """Las palabras de `cap` tal cual se ven, cada una con las que se oyen
    («96 %» → noventa y seis por ciento). Lo que es solo puntuación («—», «…»)
    se pega a la palabra anterior (o a la siguiente)."""
    trozos = []
    pendiente = ""
    for p in cap.split():
        ks = claves_es(p)
        if ks:
            trozos.append([pendiente + p, ks])
            pendiente = ""
        elif trozos:
            trozos[-1][0] += " " + p
        else:
            pendiente += p + " "
    if pendiente and not trozos:
        trozos.append([pendiente.strip(), []])
    return trozos


def tiempos_de_palabras(linea, palabras_whisper, recorte_ini, dur):
    """[(w, inicio, fin)] relativos a la línea ya recortada."""
    def al_recorte(t):
        return min(max(t - recorte_ini, 0.0), dur)

    if linea["lang"] == "ja":
        con_texto = [p for p in palabras_whisper if clave(p["w"])]
        if con_texto:
            return [(linea["cap"], al_recorte(con_texto[0]["ini"]), al_recorte(con_texto[-1]["fin"]))]
        return [(linea["cap"], 0.0, dur)]

    # Lo que oyó Whisper, palabra a palabra («96%» se reparte entre noventa, y, seis, por, ciento)
    hip, t_hip = [], []
    for p in palabras_whisper:
        ks = claves_es(p["w"])
        if ks:
            hip += ks
            t_hip += repartir(al_recorte(p["ini"]), al_recorte(p["fin"]), [len(k) for k in ks])

    # 1) palabras de text ← palabras de Whisper
    texto = fichas(linea["text"], "es")
    t_texto = alinear(texto, hip, t_hip) if hip else [None] * len(texto)
    t_texto = rellenar(t_texto, [len(k) for k in texto], 0.0, dur)

    # 2) palabras de cap ← palabras de text («Chuen tres, te te ese» → «Qwen3-TTS»):
    # cada palabra de pantalla va del inicio de la primera que se oye al fin de la última.
    pantalla = palabras_de_pantalla(linea["cap"])
    claves, duenas = [], []
    for i, (_w, ks) in enumerate(pantalla):
        claves += ks
        duenas += [i] * len(ks)
    t_cap = alinear(claves, texto, t_texto) if texto else [None] * len(claves)
    t_cap = rellenar(t_cap, [len(k) for k in claves], 0.0, dur)
    res = []
    for i, (w, ks) in enumerate(pantalla):
        mios = [t for t, d in zip(t_cap, duenas) if d == i]
        if mios:
            res.append((w, mios[0][0], mios[-1][1]))
        else:   # una palabra sin nada que se oiga (no debería pasar)
            t = res[-1][2] if res else 0.0
            res.append((w, t, t))
    return res


# ---------------------------------------------------------------- audio

def recorte(audio, sr, np):
    """(ini, fin) en muestras: sin los silencios de los extremos (nivel RMS en
    ventanas de 10 ms por debajo de −45 dBFS), dejando 60 ms a cada lado."""
    v = max(1, int(VENTANA_S * sr))
    n = len(audio) // v
    if n == 0:
        return 0, len(audio)
    rms = np.sqrt(np.mean(audio[:n * v].reshape(n, v).astype(np.float64) ** 2, axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-10))
    voz = np.nonzero(db > UMBRAL_DB)[0]
    if len(voz) == 0:
        return 0, len(audio)
    margen = int(MARGEN_S * sr)
    return max(0, voz[0] * v - margen), min(len(audio), (voz[-1] + 1) * v + margen)


def a_salida(audio, sr, np):
    """A 48 kHz y con el pico en −1 dBFS."""
    import soxr
    if sr != SR_SALIDA:
        audio = soxr.resample(audio.astype(np.float64), sr, SR_SALIDA, quality="VHQ")
    audio = audio.astype(np.float32)
    pico = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if pico > 0:
        audio *= 10 ** (PICO_DBFS / 20) / pico
    return audio


# ---------------------------------------------------------------- Qwen

def generar_tomas(lineas, dir_tomas):
    """Genera las 4 tomas de cada línea. Devuelve {(id, n): ruta}."""
    qcfg, voces = qs.leer_config()
    if qcfg.get("hf_home"):
        os.environ.setdefault("HF_HOME", os.path.expanduser(qcfg["hf_home"]))
        os.environ.setdefault("TORCHINDUCTOR_CACHE_DIR", os.path.join(
            os.path.dirname(os.path.expanduser(qcfg["hf_home"]).rstrip("/")), "inductor-cache"))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    # Mismas comprobaciones de referencias antes de cargar nada pesado.
    refs = {}
    for lang in sorted({l["lang"] for l in lineas}):
        vid = VOZ_POR_IDIOMA[lang]
        d = voces.get(vid, {})
        ref, texto = d.get(f"ref_{lang}"), d.get(f"texto_ref_{lang}")
        if not (ref and texto and os.path.isfile(os.path.expanduser(ref))):
            raise SystemExit(f"la voz {vid} de config.toml no tiene referencia en {lang} (o el audio no existe)")
        refs[lang] = (os.path.expanduser(ref), texto)
        print(f"referencia {lang}: {refs[lang][0]}")

    try:
        dispositivo = qs.elegir_dispositivo("auto", torch)
    except SystemExit:
        raise SystemExit("La tarjeta gráfica no tiene los ~3 GB libres que necesita Qwen "
                         "(¿Ollama sigue cargado? Se descarga solo a los pocos minutos, "
                         "o con «ollama stop <modelo>»). No se generó nada.")

    ruta_modelo = qcfg.get("modelo", "Qwen/Qwen3-TTS-12Hz-0.6B-Base")
    modelo_id = ruta_modelo
    if not os.path.isdir(ruta_modelo):
        from huggingface_hub import snapshot_download
        ruta_modelo = snapshot_download(ruta_modelo, local_files_only=True)
    t0 = time.perf_counter()
    modelo = Qwen3TTSModel.from_pretrained(ruta_modelo, device_map="cuda:0", dtype=torch.bfloat16,
                                           attn_implementation="sdpa")
    print(f"modelo {modelo_id} cargado en {dispositivo} en {time.perf_counter() - t0:.1f}s", flush=True)
    if qcfg.get("acelerar", True):
        try:
            import qwen_rapido
            qwen_rapido.acelerar(modelo, compilar_ops=bool(qcfg.get("compilar", True)), log=qs.log)
        except Exception as e:
            print(f"sin grafos CUDA ({type(e).__name__}: {e}): sigo con la librería tal cual")

    prompts = {lang: modelo.create_voice_clone_prompt(ref_audio=ref, ref_text=texto)
               for lang, (ref, texto) in refs.items()}

    semilla0 = int(qcfg.get("semilla", 1))   # la toma 1 es la que daría la app
    rutas = {}
    for l in lineas:
        lang = l["lang"]
        tope = int(qs.TOKENS_POR_S * 2 * (2.0 + len(l["text"]) * qs.S_POR_CARACTER[lang]))
        for n in range(1, TOMAS + 1):
            t = time.perf_counter()
            torch.manual_seed(semilla0 + n - 1)
            wavs, sr = modelo.generate_voice_clone(text=l["text"], language=qs.IDIOMAS[lang],
                                                   voice_clone_prompt=prompts[lang],
                                                   max_new_tokens=min(2048, tope))
            audio = np.asarray(wavs[0], dtype=np.float32)
            ruta = os.path.join(dir_tomas, f"{l['id']}_t{n}.wav")
            sf.write(ruta, audio, sr, subtype="PCM_16")
            rutas[(l["id"], n)] = ruta
            print(f"  {l['id']} toma {n}: {len(audio) / sr:.2f}s de audio en "
                  f"{time.perf_counter() - t:.1f}s", flush=True)

    del modelo, prompts
    torch.cuda.empty_cache()
    return rutas


# ---------------------------------------------------------------- Whisper

def modo_whisper(entrada, salida):
    """Corre con el venv de la app: transcribe las tomas con tiempos por palabra."""
    from faster_whisper import WhisperModel
    with open(os.path.join(RAIZ, "config.toml"), "rb") as f:
        stt = tomllib.load(f).get("stt", {}).get("local", {})
    nombre = stt.get("model", "small")
    opciones = dict(device=stt.get("device", "cpu"), compute_type=stt.get("compute_type", "int8"))
    try:
        modelo = WhisperModel(nombre, local_files_only=True, **opciones)
    except Exception:
        modelo = WhisperModel(nombre, **opciones)
    print(f"Whisper {nombre} ({opciones['compute_type']}, {opciones['device']})", flush=True)
    with open(entrada, encoding="utf-8") as f:
        pedidos = json.load(f)
    res = []
    for p in pedidos:
        segmentos, _info = modelo.transcribe(p["wav"], language=p["lang"], word_timestamps=True,
                                             beam_size=5, condition_on_previous_text=False,
                                             vad_filter=False)
        segmentos = list(segmentos)
        res.append({
            "texto": "".join(s.text for s in segmentos).strip(),
            "palabras": [{"w": w.word, "ini": w.start, "fin": w.end}
                         for s in segmentos for w in (s.words or [])],
        })
        print(f"  {os.path.basename(p['wav'])}: {res[-1]['texto'][:70]}", flush=True)
    with open(salida, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


def transcribir(pedidos, dir_salida):
    python_app = os.path.join(RAIZ, "venv", "bin", "python")
    with tempfile.TemporaryDirectory(dir=dir_salida) as tmp:
        entrada, salida = os.path.join(tmp, "pedidos.json"), os.path.join(tmp, "res.json")
        with open(entrada, "w", encoding="utf-8") as f:
            json.dump(pedidos, f, ensure_ascii=False)
        subprocess.run([python_app, os.path.abspath(__file__), WHISPER_INTERNO, entrada, salida],
                       env=ENTORNO_ORIGINAL, check=True)
        with open(salida, encoding="utf-8") as f:
            return json.load(f)


# ---------------------------------------------------------------- principal

def relanzar_con_qwen():
    """Si este Python no tiene qwen-tts, vuelve a arrancar con el del entorno de Qwen."""
    if importlib.util.find_spec("qwen_tts") is not None:
        return
    python_qwen = os.path.expanduser(qs.leer_config()[0].get("python", ""))
    if not python_qwen or not os.path.isfile(python_qwen) or os.environ.get("YORU_NARRAR_RELANZADO"):
        raise SystemExit(f"este Python ({sys.executable}) no tiene qwen-tts y no encuentro el de "
                         f"config.toml [tts.qwen].python ({python_qwen or 'vacío'})")
    os.environ["YORU_NARRAR_RELANZADO"] = "1"
    os.execv(python_qwen, [python_qwen, os.path.abspath(__file__), *sys.argv[1:]])


def main():
    if len(sys.argv) == 4 and sys.argv[1] == WHISPER_INTERNO:
        return modo_whisper(sys.argv[2], sys.argv[3])

    ap = argparse.ArgumentParser(description="Narración con la voz Qwen s42 y tiempos por palabra.")
    ap.add_argument("script", help="script.json: lista de {id, seccion, lang, text, cap, pausa_despues}")
    ap.add_argument("--salida", default="salida", help="carpeta de salida (por defecto ./salida)")
    args = ap.parse_args()

    try:
        lineas = leer_script(args.script)
    except (OSError, ValueError) as e:
        raise SystemExit(f"script.json: {e}")

    motivos = yoru_abierta()
    if motivos:
        aviso("Yoru está abierta (o su servidor de voces): las dos usan la tarjeta gráfica.")
        for m in motivos:
            aviso(f"  {m}")
        aviso("Ciérrala (menú → Cerrar) y vuelve a correr esto. No se generó nada.")
        return 4

    relanzar_con_qwen()

    import numpy as np
    import soundfile as sf

    dir_salida = os.path.abspath(args.salida)
    dir_tomas = os.path.join(dir_salida, "tomas")
    os.makedirs(dir_tomas, exist_ok=True)
    t_inicio = time.perf_counter()

    print(f"{len(lineas)} líneas × {TOMAS} tomas", flush=True)
    rutas = generar_tomas(lineas, dir_tomas)

    print("Transcribiendo con Whisper…", flush=True)
    claves_tomas = [(l["id"], n) for l in lineas for n in range(1, TOMAS + 1)]
    lang_de = {l["id"]: l["lang"] for l in lineas}
    trans = transcribir([{"wav": rutas[k], "lang": lang_de[k[0]]} for k in claves_tomas], dir_salida)
    trans = dict(zip(claves_tomas, trans))

    partes, info_lineas, palabras, filas = [], [], [], []
    pos = 0   # muestras a 48 kHz
    for i, l in enumerate(lineas):
        ref = fichas(l["text"], l["lang"])
        candidatas = []
        for n in range(1, TOMAS + 1):
            audio, sr = sf.read(rutas[(l["id"], n)], dtype="float32")
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            a, b = recorte(audio, sr, np)
            e = wer(ref, fichas(trans[(l["id"], n)]["texto"], l["lang"]))
            candidatas.append((e, (b - a) / sr, n, audio[a:b], sr, a / sr))
        e, dur, n, audio, sr, recorte_ini = min(candidatas, key=lambda c: (c[0], c[1]))
        audio = a_salida(audio, sr, np)
        dur = len(audio) / SR_SALIDA
        inicio = pos / SR_SALIDA

        for w, a, b in tiempos_de_palabras(l, trans[(l["id"], n)]["palabras"], recorte_ini, dur):
            palabras.append({"linea": l["id"], "w": w,
                             "inicio": round(inicio + a, 3), "fin": round(inicio + b, 3)})
        info_lineas.append({"id": l["id"], "seccion": l["seccion"], "lang": l["lang"], "cap": l["cap"],
                            "inicio": round(inicio, 3), "fin": round(inicio + dur, 3),
                            "toma": n, "wer": round(e, 3)})
        filas.append((l, n, e, dur, [c[0] for c in sorted(candidatas, key=lambda c: c[2])],
                      trans[(l["id"], n)]["texto"]))

        partes.append(audio)
        pos += len(audio)
        if i < len(lineas) - 1 and l["pausa_despues"] > 0:
            silencio = np.zeros(round(l["pausa_despues"] * SR_SALIDA), dtype=np.float32)
            partes.append(silencio)
            pos += len(silencio)

    narracion = np.concatenate(partes) if partes else np.zeros(0, dtype=np.float32)
    duracion = len(narracion) / SR_SALIDA
    sf.write(os.path.join(dir_salida, "narracion.wav"), narracion, SR_SALIDA, subtype="PCM_16")
    with open(os.path.join(dir_salida, "palabras.json"), "w", encoding="utf-8") as f:
        json.dump({"sr": SR_SALIDA, "duracion": round(duracion, 3), "lineas": info_lineas,
                   "palabras": palabras}, f, ensure_ascii=False, indent=2)

    reporte = [f"{'id':<12} {'lang':<4} {'toma':>4} {'WER':>6} {'dur (s)':>8}  tomas (WER)                 nota",
               "-" * 90]
    revisar = []
    for l, n, e, dur, todas, _oido in filas:
        nota = "REVISAR" if e > WER_REVISAR else ""
        if nota:
            revisar.append((l, _oido))
        tomas = " ".join(f"{x * 100:4.0f}%" for x in todas)
        reporte.append(f"{l['id']:<12} {l['lang']:<4} {n:>4} {e * 100:5.1f}% {dur:8.2f}  {tomas:<27} {nota}")
    reporte.append("-" * 90)
    reporte.append(f"duración total: {duracion:.2f} s ({len(lineas)} líneas)")
    if any(l["lang"] == "ja" for l in lineas):
        reporte.append("En japonés el WER se cuenta por caracteres (no hay espacios entre palabras).")
    if revisar:
        reporte.append("")
        reporte.append(f"Para revisar (WER > {WER_REVISAR * 100:.0f} %): lo que se pidió y lo que oyó Whisper")
        for l, oido in revisar:
            reporte.append(f"  {l['id']}  pedido: {l['text']}")
            reporte.append(f"  {' ' * len(l['id'])}  oído:   {oido}")
    texto = "\n".join(reporte) + "\n"
    with open(os.path.join(dir_salida, "reporte.txt"), "w", encoding="utf-8") as f:
        f.write(texto)
    print()
    print(texto, end="")
    print(f"\nListo en {time.perf_counter() - t_inicio:.0f}s: {dir_salida}/narracion.wav "
          f"— duración total {duracion:.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
