
# Rem — Guía de instalación completa (Arch Linux)

## Archivos NO incluidos en el repo

| Archivo | Tamaño | Dónde conseguirlo |
|---|---|---|
| Modelo de voz Piper (`.onnx` + `.onnx.json`) | — | Pon tu propio modelo Piper en la ruta de `[tts].modelo` de `config.toml` |

Sin el modelo de voz, Rem funciona pero no habla.

Los clips de animación del avatar (`Animaciones/VRMA_MotionPack/*.vrma`) tampoco van al repo —
ver `Animaciones/README.md` para las fuentes y dónde colocarlos. Sin ellos el avatar cae a la
animación procedural (funciona, con un aviso en consola).

three.js y three-vrm **sí** van en el repo (`vendor/`, MIT): el avatar carga sin internet.

---

## 1. Dependencias del sistema (pacman)

```bash
sudo pacman -S --needed \
    python python-gobject webkit2gtk-4.1 gtk3 \
    gst-plugins-base gst-plugins-good gst-libav \
    portaudio base-devel git \
    ollama-cuda
```

> Sin GPU NVIDIA, usa `ollama` en vez de `ollama-cuda` (el LLM irá en CPU, más lento). La voz
> (Piper) y el oído (faster-whisper) corren en CPU de todos modos.
> `python-gobject`/`webkit2gtk-4.1`/`gtk3` son las libs y headers del **sistema** contra los que se
> compilan `pygobject`/`pycairo` en el paso 4 — la ventana del avatar (`rem_chat.py`) corre con
> `venv/bin/python`, no necesita un Python del sistema aparte.

---

## 2. Python 3.13 y `uv`

El venv del proyecto usa Python **3.13**, instalado por [`uv`](https://docs.astral.sh/uv/) en tu
carpeta de usuario (`~/.local/share/uv/python/`): así una actualización del sistema no lo cambia por
debajo. Hasta el 2026-12-05 era 3.10, elegido por RVC/torch, que ya no están en el proyecto; 3.10 dejó
de recibir arreglos de seguridad en octubre de 2026.

```bash
sudo pacman -S uv
uv python install 3.13
```

---

## 3. Crear el entorno virtual

```bash
cd "/ruta/al/proyecto Rem"
uv venv --relocatable --python 3.13 venv
```

`--relocatable`: el venv sigue funcionando si mueves la carpeta del proyecto.

---

## 4. Instalar dependencias Python en el venv

```bash
uv pip install --python venv/bin/python -r requirements.txt
```

(Unos 30 s; un venv de `uv` no trae `pip`: para instalar algo suelto, `uv pip install --python
venv/bin/python <paquete>`.)

Incluye `piper-tts` (voz) + `onnx` (para exponer la duración de cada fonema, de donde sale el
lipsync), `faster-whisper` (push-to-talk) y `pygobject`/`pycairo` (los bindings de GTK3/WebKit2 que
usa `rem_chat.py`, compilados contra las libs del paso 1). No hace falta torch ni CUDA en Python.
También `mediapipe` y OpenCV, para el **VTubing** (el avatar Live2D copia tu cara con la webcam);
van en la CPU.

---

## 5. Modelos locales

```bash
# LLM (el de config.toml -> [llm.ollama].model)
ollama pull hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M
```

El modelo de faster-whisper (`small`) se descarga solo la **primera vez** que arranca Rem (unos
460 MB, a `~/.cache/huggingface`); desde ahí carga de la caché sin tocar la red.

El del VTubing (el Face Landmarker de MediaPipe, 4 MB, Apache 2.0) también se descarga solo la
primera vez que se pulsa «VTubing», a `models/mediapipe/face_landmarker.task` (se comprueba su
SHA-256; no va a git).

La voz: pon tu propio modelo Piper (`.onnx` + `.onnx.json`, con el mismo nombre más `.json`) en la
ruta de `[tts].modelo` de `config.toml`. Del `.onnx.json` salen el sample rate y los parámetros de
síntesis.

---

## 6. Configurar el archivo `.env` (opcional)

Solo hace falta si usas Claude (por API) en vez de Ollama:

```bash
cat > .env << 'EOF'
ANTHROPIC_API_KEY=tu_clave_aqui
EOF
```

La voz de salida no va en `.env`: es el modelo de `config.toml` → `[tts]`.

---

## 7. Permisos de audio y micrófono

En Arch con PipeWire (recomendado):

```bash
sudo pacman -S pipewire pipewire-pulse pipewire-alsa wireplumber
systemctl --user enable --now pipewire pipewire-pulse wireplumber
```

Para que `sounddevice` funcione correctamente, el usuario debe estar en el grupo `audio`:

```bash
sudo usermod -aG audio $USER
```

---

## 8. Ejecutar Rem

```bash
cd "/ruta/al/proyecto Rem"
venv/bin/python rem_chat.py                  # ventana con panel de chat
venv/bin/python rem_chat.py --modo overlay   # overlay sobre el escritorio + push-to-talk
```

Usá siempre `venv/bin/python`, no el `python` del sistema.

---

## Resumen de archivos que NO están en git

| Archivo | Razón |
|---|---|
| `.env` | Contiene la API key — nunca subir |
| Modelos de voz Piper (`*.onnx`, `*.onnx.json`) | No se versionan nunca |
| `memoria_larga.json` | Memoria de conversaciones (datos personales) |
| `venv/` | Entorno virtual — recrear con esta guía |

---

## Arquitectura del sistema

```
rem_chat.py             ← LA APLICACIÓN (lanzador de yoru/app/rem_chat.py): servidor + ventana
  ├── Piper (yoru/voz/habla.py) ← voz de Yoru, local en CPU, + visemes (yoru/voz/lipsync.py)
  ├── faster-whisper    ← push-to-talk (yoru/stt/), local en CPU
  ├── yoru/llm/ (Ollama/Claude) ← lenguaje
  └── yoru/servidor/rem_avatar_server.py
        ├── HTTP :18765 → sirve web/rem_avatar.html + vendor/ + VRM + Animaciones/*.vrma + WAV
        ├── WS   :18766 → bidireccional: estado/audio/chat  <->  chat_message/estado/modo/voz
        └── GTK3 + WebKit2 4.1 (ventana decorada opaca, inspector en :9222)
              └── Three.js + @pixiv/three-vrm + @pixiv/three-vrm-animation (VRM + clips VRMA)

bench_chat.py           ← (lanzador de yoru/app/bench_chat.py) REPL de depuración: cliente del servidor, o standalone si no hay ninguno
```

---

## Solución de problemas frecuentes

### El avatar 3D no aparece
- Verifica que `webkit2gtk-4.1` esté instalado: `pacman -Qi webkit2gtk-4.1`
- Corré `venv/bin/python rem_chat.py` en una terminal y mirá `rem_chat.log` (consola del frontend)
- Inspector remoto de WebKit: abrí `http://127.0.0.1:9222` en un navegador normal

### Rem no habla
- Confirma que el `.onnx` y su `.onnx.json` existen en la ruta de `[tts].modelo` (por defecto `models/piper/model.onnx`)
- Prueba la voz sola: `venv/bin/python lipsync.py "hola"`

### La boca no se mueve al hablar (`lipsync SIN alineación` en el log)
- Falta el paquete `onnx`: `uv pip install --python venv/bin/python "piper-tts[alignment]==1.8.0"`

### Error de audio / PortAudio crash
- Instala PipeWire (paso 7) en lugar de PulseAudio clásico
- Verifica que `sounddevice` use el dispositivo correcto: `venv/bin/python -c "import sounddevice; print(sounddevice.query_devices())"`
