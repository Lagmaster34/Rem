# 🌙 Yoru — Asistente virtual con avatar VRM (proyecto «Rem»)

Asistente de escritorio con la personalidad de **Kuroki Yoru**: una otaku hikikomori de 19 años,
tsundere: seca, mandona y con aires de superioridad, que te llama *Amo* con sarcasmo (como burla,
nunca como una maid) y por tu nombre cuando se le escapa que le importas. Avatar 3D VRM arrastrable sobre el escritorio, voz
local con Piper TTS, lipsync sincronizado y algunas acciones en la PC.

El repositorio y los archivos se siguen llamando «Rem» (`rem_chat.py`…): es el nombre histórico del
proyecto, que empezó con la personalidad de Rem (Re:Zero). Desde noviembre de 2026 el personaje es
Yoru.

Corre **100% local, sin coste y sin internet** con un modelo Qwen3.5-4B en Ollama (LLM), faster-whisper (oído) y Piper (voz), o contra la API de Claude si se prefiere.

> **Estado:** funcional de punta a punta desde el 25 ago 2026 (LLM → personalidad → TTS → lipsync → avatar; desde nov 2026 la voz es Piper en vez de edge-tts + RVC). La aplicación es `rem_chat.py` (avatar de escritorio arrastrable con chat aparte, o ventana con panel de chat; push-to-talk en los dos); el viejo asistente Tkinter (`Rem.py`) se eliminó.

---

## 🖥️ Plataforma

Este proyecto **ya no es Windows**. Nació como asistente de Windows y se portó a Linux (pycaw → `pactl`, VBCABLE → PipeWire).

| | |
|---|---|
| SO | Arch Linux |
| Compositor | Hyprland (Wayland) |
| Audio | PipeWire |
| GPU | NVIDIA con CUDA (desarrollado sobre una RTX 3050 de 4 GB) |
| Python | **3.13** (venv propio del proyecto, creado con `uv`) |

Ubicación del proyecto: `/mnt/extra/rem/Rem/` (partición aparte por espacio; `/home` iba justo).

---

## 📦 Dependencias del sistema

```bash
sudo pacman -S webkit2gtk-4.1 \
               gst-plugins-base gst-plugins-good gst-libav \
               grim ollama-cuda
```

- `webkit2gtk-4.1` → sin él la ventana del avatar (`rem_chat.py`) **no arranca** (falla en `gi.require_version('WebKit2', '4.1')`).
- Los plugins de GStreamer → sin ellos el WebView no reproduce audio (`autoaudiosink not found`).
- `grim` para capturas. **`mss` no sirve en Hyprland**: usa APIs de X11 y devuelve imágenes negras.

---

## 🐍 Entorno de Python

El venv vive dentro del proyecto y usa **Python 3.13** (ver `INSTALL.md`, pasos 2-4).

```bash
cd /mnt/extra/rem/Rem
uv python install 3.13
uv venv --relocatable --python 3.13 venv
uv pip install --python venv/bin/python -r requirements.txt
```

Sin torch ni CUDA en Python: la voz (Piper) y el oído (faster-whisper) van en CPU sobre onnxruntime /
ctranslate2. La GPU queda para Ollama.

| Paquete | Versión |
|---|---|
| piper-tts (+ onnx, para las alineaciones del lipsync) | 1.8.0 |
| faster-whisper | 1.2.1 |
| numpy | 2.2.6 |
| httpx, sounddevice, soundfile | — |

> El venv se crea con `--relocatable`: sigue funcionando si mueves la carpeta del proyecto.

---

## 🧠 Modelo de IA

La capa LLM está abstraída: se elige el proveedor en `config.toml` o, en vivo, en el panel de control
(pestaña Chat).

```toml
[llm]
provider = "groq_respaldo"   # groq_respaldo | groq | ollama | claude
[stt]
provider = "groq_respaldo"   # groq_respaldo | groq | local
```

**Por defecto, Groq con respaldo local**: el chat lo responde Groq (`qwen/qwen3.8-27b`) y la voz la
transcribe Whisper large-v3-turbo de Groq; si Groq falla (límite de uso, sin red, no responde), ese turno
o esa grabación los atiende lo local (Ollama / faster-whisper) y el siguiente vuelve a probar con Groq.
Mientras responde Groq, Ollama no ocupa la GPU. Hace falta `GROQ_API_KEY` en `.env`. Sin key ni red,
`provider = "ollama"` / `"local"` funciona 100 % sin internet. Detalle y mediciones en `NOTAS_SESION.md`.

### Opción A — Local (por defecto, gratis, sin internet)

Modelo: `hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M` (~3,2 GB en disco).

```bash
# Guardar los modelos fuera de /home (drop-in de systemd)
sudo systemctl edit ollama
# [Service]
# Environment="OLLAMA_MODELS=/mnt/extra/ollama"

sudo systemctl restart ollama
ollama pull hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M
```

```toml
[llm.ollama]
num_gpu    = 99      # todas las capas en GPU; ver "Presupuesto de VRAM" abajo
keep_alive = "10m"   # imprescindible: con 0 recarga el modelo en cada turno
num_ctx    = 4096
```

El proveedor habla con `/api/chat` nativo por httpx con streaming NDJSON y fuerza `think: false` (si no, el modelo escupe cientos de tokens de razonamiento antes de contestar).

### Opción B — API de Claude

Crea `.env` en la raíz del proyecto (ya está en `.gitignore`, **el repo es público**):

```
ANTHROPIC_API_KEY=sk-ant-...
```

Modelo `claude-sonnet-5`, con el system prompt cacheado (`cache_control` efímero). Solo se gastan tokens cuando le hablas: no hay ninguna llamada automática.

> La suscripción Pro de Claude.ai **no** incluye créditos de API. Sin saldo, la API responde 400 `credit balance is too low`.

---

## 🎙️ Voz

Cadena: **Piper** (voz de Yoru, local, CPU) → WAV + timeline de visemes → reproducción en el avatar.

- Pon tu propio modelo Piper (`.onnx` + `.onnx.json`) en la ruta de `[tts].modelo` de
  `config.toml`. Los modelos de voz no se versionan. Se usan los parámetros de síntesis del
  `.onnx.json` tal cual.
- Se carga una vez por proceso y se calienta al arrancar (~1,2 s en segundo plano). Síntesis medida:
  **~0,03-0,6 s por oración** (≈0,06× tiempo real); primer audio en modo eco en **<0,2 s**.
- **Lipsync con las duraciones reales del modelo**: Piper 1.8 expone cuánto dura cada fonema
  (`include_alignments`; el modelo se parchea en memoria con el paquete `onnx`). `lipsync.py` lo
  convierte en el timeline de visemes.
- Probar: `venv/bin/python lipsync.py "una frase"`.

Antes: edge-tts (`es-VE-PaolaNeural`) + RVC (`Rem_600e_6600s`). Se eliminó por completo (código y
dependencias, incluido torch); el historial está en git hasta el commit del 2026-10-22 «feat: pestaña Animaciones del panel de control». Los archivos de RVC
(`models/Rem_600e_6600s/`, `hubert_base.pt`, `rmvpe.pt`, ~420 MB) ya no se usan.

---

## 👤 Avatar

**Los modelos VRM no vienen en el repo**: van a mano en `models/vrm/` (hoy `neru`, `ls15`, `lili` y
`noir`; créditos y licencias en [`models/README.md`](models/README.md)). Se cambia en caliente desde
el menú del clic derecho, el panel de control o `/modelo`. El de arranque sale de `config.toml` →
`[avatar].modelo`. Para añadir uno basta con dejar el `.vrm` en `models/vrm/`: se autodetectan VRM
0.x/1.0, los visemas de la boca (por el nombre real de cada morph, leído del glTF) y las expresiones.

Se renderiza con Three.js dentro de un WebView WebKit2GTK: en modo escritorio, una superficie
transparente arrastrable (o fijada en la esquina, a medio cuerpo); en modo ventana, una ventana normal
con panel de chat a la derecha.

**Animación de cuerpo:** clips `.vrma` reales (`Animaciones/`, se descargan a mano — ver `Animaciones/README.md`) reproducidos con `THREE.AnimationMixer`, con un director que sortea gestos de reposo, bailes y saludos; qué clips hay y cuándo salen lo dice `Animaciones/catalogo.json`. Los clips solo mueven huesos de cuerpo — respiración, parpadeo, saccades, mirada a cámara y lipsync se aplican siempre encima.

**Encuadre:** medido sobre huesos (cabeza → pies + 18 %), no con `Box3`, que en un `SkinnedMesh` mide sin el skinning (más o menos la mitad de la altura real).

---

## 🗂️ Estructura

```
rem_chat.py  rem_panel.py  rem_ptt.py  rem_escritorio.py  bench_chat.py  lipsync.py
                          # SOLO lanzadores delgados con los nombres de siempre: ejecutan yoru/app/...
                          # (rem_chat.py tiene que llamarse así: es la clase de ventana de GTK)
config.toml  requirements.txt  frases_escritorio.json
yoru/                     # todo el código de Python
  rutas.py                #   la raíz del proyecto (única fuente de rutas)
  config.py  preferencias.py
  app/                    #   las aplicaciones: rem_chat, rem_panel, rem_ptt, rem_escritorio, bench_chat
  chat/                   #   el turno: chat_sesion, personalidad, ejemplos_tono, tokens_contexto, acciones
  voz/                    #   voz de salida: habla (Piper), lipsync, frases_voz
  stt/                    #   voz de entrada (faster-whisper, micrófono, fin de frase)
  llm/                    #   proveedores de LLM (Ollama, Claude, eco) + SentenceSplitter
  servidor/               #   HTTP + WebSocket del avatar (rem_avatar_server), modelos_vrm
  escritorio/             #   ventanas GTK: escritorio (layer surface), webview_comun
web/                      # lo que el HTTP sirve como página
  rem_avatar.html  rem_chat_ventana.html  rem_panel.html
  avatar/                 #   JS y CSS del frontend (ver web/avatar/README.md)
herramientas/             # utilidades de desarrollo (catálogo de animaciones, volcado de un .vrm)
bancos/                   # bancos de medida: latencia.py, banco_wer.py; resultados/
tests/                    # tests + entorno aislado de pruebas
vendor/  lanzadores/  Animaciones/  models/  hooks/
```

---

## ▶️ Ejecución

```bash
venv/bin/python rem_chat.py     # LA APLICACIÓN — abre la ventana del avatar con panel de chat
venv/bin/python rem_chat.py --modo overlay   # alias: escritorio fijado en la esquina, con caja de texto
venv/bin/python bench_chat.py   # REPL de depuración — se conecta a rem_chat.py si está corriendo,
                                # o levanta el servidor él mismo. 'modo eco' = voz sin LLM
```

### Lanzadores (sin escribir comandos)

En el lanzador de apps hay una sola entrada, **Yoru** (`lanzadores/rem.sh`): abre el último modo
usado (ventana o escritorio; la primera vez, escritorio). Si ya está abierta no abre otra: en
escritorio la vuelve a mostrar. Lo demás se hace desde el **menú del clic derecho** sobre Yoru, en
cualquier modo: *Cambiar de modo* (reinicia la app y la conversación pasa al modo nuevo), *Abrir
panel* y *Cerrar*. En escritorio, además, *Fijar en la esquina* (el antiguo modo overlay: quieta
abajo a la izquierda, a medio cuerpo y con una caja de texto; se activa y se quita en vivo).

Los demás scripts siguen en `lanzadores/` para atajos o la terminal, sin entrada visible:

| Script | Qué hace |
|---|---|
| `lanzadores/rem.sh` | **Yoru**: `rem_chat.py` sin `--modo` (el último usado) |
| `lanzadores/rem-ventana.sh` / `rem-escritorio.sh` | `rem_chat.py --modo ventana` / `--modo escritorio` |
| `lanzadores/rem-overlay.sh` | `rem_chat.py --modo overlay`: alias de escritorio fijado en la esquina |
| `lanzadores/rem-debug.sh` | **Rem Debug** (instalado con `NoDisplay=true`, no se ve): `bench_chat.py` en una terminal |
| `lanzadores/rem-panel.sh` | `rem_panel.py`: panel de control (necesita Yoru abierta) |
| `lanzadores/rem-cerrar.sh` | Cierra cualquier `rem_chat.py` abierto (SIGTERM, y SIGKILL a los 5 s) |

Para instalar la entrada en el lanzador de apps (Hyprland, rofi, wofi, etc.):

```bash
lanzadores/instalar.sh    # escribe los .desktop en ~/.local/share/applications/ y borra los que ya no existen
```

- **Dos instancias nunca compiten por el puerto.** `rem-ventana.sh`, `rem-escritorio.sh` y
  `rem-overlay.sh` cierran cualquier `rem_chat.py` que ya esté corriendo antes de abrir el nuevo
  (cierre limpio con SIGTERM; SIGKILL si no se cerró en 5 s). `rem-debug.sh` **no** lo cierra, porque
  `bench_chat.py` no ocupa el puerto: si hay una instancia abierta se conecta a ella como cliente, y
  si no, levanta su propio servidor.
- **Logs** en `lanzadores/logs/<script>.log`: cada arranque se agrega con fecha y hora, sin borrar
  los anteriores. La consola de WebKit sigue yendo a `rem_chat.log`, en la raíz. El log de debug
  guarda la sesión completa del REPL.
- **Si movés el proyecto**, los `.sh` siguen funcionando porque calculan la raíz desde su propia
  ubicación. Hay que volver a correr `instalar.sh`: un `.desktop` necesita la ruta absoluta en
  `Exec=`, así que se instala como copia con la ruta real y no como symlink.
- **Ícono**: el proyecto no trae uno propio, así que se usa `avatar-default` del tema. Si dejás un
  `lanzadores/rem.png` o `rem.svg` y volvés a correr `instalar.sh`, se usa ese.
- **Cerrar con una tecla** (además del menú del clic derecho): agregar a `hyprland.conf`
  ```
  bind = SUPER SHIFT, H, exec, /mnt/extra/rem/Rem/lanzadores/rem-cerrar.sh
  ```
- Para el push-to-talk con tecla hacen falta además los binds de Hyprland (ver CLAUDE.md,
  "Líneas de Hyprland para push-to-talk").

---

## ⚡ Rendimiento y presupuesto de VRAM

Los 4 GB de la RTX 3050 son solo para Ollama: Piper, faster-whisper y el WebGL del avatar (que
WebKit dibuja en la iGPU Intel) no usan la NVIDIA.

`num_gpu = 99` (las 32 capas, la de salida y el proyector de visión). La tabla de calibración,
medida con la ventana abierta y con corriente, está en `config.toml` → `[llm.ollama]` (99 → ~3572 MiB
de pico y ~50 tok/s; 24 → ~2326 MiB y ~26 tok/s). Banco reproducible: `bancos/latencia.py`.

- **Bajar `num_ctx` a 4096** no libera casi nada: la caché KV de Qwen3.5 ya es pequeña por su
  atención híbrida.
- En batería la GPU cae a P5 y la generación baja a ~6,6 tok/s (ver CLAUDE.md).

---

## 🔐 Seguridad

El asistente puede ejecutar comandos, así que hubo una auditoría con hallazgos serios. Estado actual:

- **Whitelist de binarios** sin `python3`, `pip` ni `apt`. `find` bloquea `-exec`, `-execdir` y `-delete`. `git` y `systemctl` limitados a subcomandos de solo lectura, con bloqueo de `-c` / `--exec-path` / `-H`.
- **`_ruta_segura`** usa `os.path.commonpath` sobre `realpath` (antes `startswith`). `~` a secas ya no pasa el chequeo — antes sí, y habría hecho `rmtree` de todo `/home/esteban`.
- **`_args_permitidos()`** valida cada token que parezca ruta en `ejecutar_comando`, incluido traversal escondido (`carpeta_real/../../etc/passwd`). Antes solo se validaba el binario, así que `cat .env` por el chat exponía las API keys.
- **Lista negra**: `~/.ssh`, `~/.gnupg`, `~/.config`, keyrings, `~/.mozilla`, `.env` y `.git` del proyecto.
- **`eliminar_archivo`** manda a la papelera XDG con su `.trashinfo` en vez de borrar.
- **`optimizar_pc()`** ya no toca `/tmp`; solo `~/.cache` con filtro de 7 días.
- **Confirmación** con el comando tokenizado y las rutas ya resueltas a la vista.
- No queda ningún `subprocess` con `sudo` (se eliminó `instalar_paquete`: sin TTY y con `sudo` pidiendo contraseña, no podía funcionar).
- `memoria_sistema.json` salió de git con `git rm --cached` — estaba trackeado en un repo público.

**Sin visión de pantalla ni cámara**: eliminadas deliberadamente del proyecto.

---

## 🐛 Problemas conocidos

- **Autoplay en WebKitGTK 2.52**: `set_media_playback_requires_user_gesture(False)` **no basta**. Hay que pasar `WebsitePolicies(autoplay=ALLOW)` al constructor del WebView. Verificado en vivo: sin eso, `play()` se rechaza con `NotAllowedError`.
- **Crash del proceso de red de WebKit 2.52.5** al cargar el WebSocket y el VRM ("this is a WebKit bug"). El WS reconecta solo; `_cargarVRM()` reintenta hasta 5 veces con espera exponencial.
- **Caché de WebKit** en `~/.cache/rem_chat.py/WebKitCache` enmascara ediciones del frontend entre lanzamientos. Límpiala al depurar.
- **Hyprland tiling ignora `set_default_size()`** en `rem_chat.py`: sin una `windowrulev2 = float, class:^(rem_chat.py)$` en tu config, la ventana se tiling-ea igual que cualquier otra en vez de abrir en 1100×620. La escena se adapta sola (escucha `resize`), pero el tamaño pedido no se respeta sin esa regla.

### Depuración de la ventana

```bash
venv/bin/python rem_chat.py   # consola del frontend volcada a rem_chat.log; inspector en :9222
# DevTools remoto desde un navegador normal en http://127.0.0.1:9222
```

---

## 🗺️ Pendiente

1. **Ventana y overlay — hechos.** Los dos son `rem_chat.py` (`--modo ventana|overlay`), en un mismo proceso con un solo servidor.
2. **`Rem.py` / Tkinter — eliminado.** Lo que no se portó (extracción automática de memoria larga, el resto del catálogo de acciones) queda en el historial de git (commit del 2026-09-22, «feat: portar 4 herramientas del ejecutor de acciones a rem_chat (tool calling nativo)»).
3. Extracción de memoria larga en `rem_chat.py`: hoy la memoria larga se lee pero nada la actualiza (antes lo hacía `extraer_memoria_importante()` en `Rem.py`).

### Dirección de la personalidad

Kuroki Yoru: tsundere, seca, mandona y superior. Se preocupa por ti dando órdenes (come, duerme) y
lo niega; ante un halago se pone nerviosa. Te llama *Amo* con sarcasmo, nunca con sumisión, y por tu
nombre cuando baja la guardia. Manda por cariño: nunca prohíbe nada ni te hace sentir culpable. **Contradice cuando hace falta** en vez de dar
siempre la razón. El prompt está en `yoru/chat/personalidad.py` y el tono sale de `yoru/chat/ejemplos_tono.py`.

---

## 📜 Créditos

- TTS: [Piper](https://github.com/OHF-voice/piper1-gpl) (GPL-3.0)
- Avatar: [three.js](https://threejs.org) y [three-vrm](https://github.com/pixiv/three-vrm) (MIT), vendorizados en `vendor/`
- Modelos VRM: ver [`models/README.md`](models/README.md) (Lili y Noir piden crédito: **Noel**)
- LLM local: [Ollama](https://ollama.com) + Qwen3.5-4B