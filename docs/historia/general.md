# Historia: Datos generales del proyecto tal como estaban en CLAUDE.md

> Movido tal cual desde `CLAUDE.md` el 2026-12-05 (antes cargaba ~300 KB en cada sesión).
> Es el registro de cómo se hizo cada cosa, con mediciones y decisiones. **Puede estar
> superado**: lo vigente y las reglas están en `CLAUDE.md`, que manda si algo no coincide.
> Las secciones van en el orden en que estaban en `CLAUDE.md`.

# Rem — Asistente Virtual IA


## Qué es este proyecto
Asistente personal de IA con personalidad de Rem de Re:Zero. Corre en **Linux (Arch)**.  
Habla (voz de Yoru, Piper local), escucha, recuerda, ejecuta acciones en el sistema y muestra un avatar
3D animado en el escritorio. Con Ollama + STT local funciona sin internet (ver "Voz de Yoru (Piper)").

## Ruta del proyecto
El proyecto vive en `/mnt/extra/rem/Rem` (movido desde `/home/esteban/Proyectos/Rem de re zero/Rem`,
cruzando sistemas de archivos). El `venv/` se recreó desde cero tras el traslado porque los venvs de
Python guardan rutas absolutas hardcodeadas (en el shebang de `venv/bin/pip`, `activate`, etc.) que
apuntaban a la ruta vieja y quedaban rotas al moverse. **Desde 2026-12-05 el venv es de `uv` con
`--relocatable`** (Python 3.13, ver "Python 3.13 con uv" justo debajo): mover la carpeta ya no lo rompe.

## Python 3.13 con uv (2026-12-05)
- `venv/` = Python **3.13.18** de `uv` (`~/.local/share/uv/python/`, no el del sistema: un `pacman -Syu`
  no lo cambia). Creado con `uv venv --relocatable --python 3.13 venv` + `uv pip install --python
  venv/bin/python -r requirements.txt` (32 s, mismas versiones fijadas). **No trae `pip`**: instalar con
  `uv pip install --python venv/bin/python <paquete>`.
- Por qué: 3.10 dejó de recibir arreglos de seguridad en octubre de 2026, y se eligió por RVC/torch, que
  ya no están. 3.11+ trae `tomllib` de serie (`tomli` en `requirements.txt` solo aplica a < 3.11).
- Verificado antes de cambiar: las 15 pruebas; Piper (misma duración y 68 eventos de lipsync con
  alineación), Megumin, Whisper local (misma transcripción, 2,2 s frente a 2,7 s), GTK 3.24 + WebKit
  2.54 + layer-shell; y la app entera en el anidado (Live2D, Eco con voz, un turno de Groq con voz).
- **Respaldo**: el venv viejo (3.10) quedó en `venv310_respaldo/` (ignorado por git, `venv*/`). Para
  volver atrás: `mv venv venv313 && mv venv310_respaldo venv`. Borrarlo cuando 3.13 lleve un tiempo bien.

## Stack técnico
| Capa | Tecnología |
|------|-----------|
| LLM | Groq (`qwen/qwen3.8-27b`) con respaldo por turno a Ollama local (Qwen3.5-4B); también solo local, solo Groq o Claude. Ver "Groq como LLM y STT principal" |
| TTS | Piper (`piper-tts` 1.8, CPU) con la voz de Yoru (`[tts].modelo`, por defecto `models/piper/`). Ver "Voz de Yoru (Piper)" |
| STT | Whisper large-v3-turbo de Groq con respaldo a `faster-whisper` local (`yoru/stt/`), push-to-talk |
| GUI | GTK3 + WebKit2 (`rem_chat.py`) — la ventana del avatar sobre el cuarto pintado, o el avatar de escritorio |
| Avatar 3D | Three.js + `@pixiv/three-vrm` + `@pixiv/three-vrm-animation` en WebGL, vendorizados en `vendor/esm/` |
| Ventana | GTK3 + WebKit2, `venv/bin/python` (PyGObject/pycairo instalados ahí, ver "El venv sí puede tener GTK" más abajo) |

## Archivos principales
| Archivo | Qué hace |
|---------|----------|
| `rem_chat.py` (lanzador de `yoru/app/rem_chat.py`) | **La aplicación**: levanta el servidor HTTP/WS y abre UNA presentación, `--modo ventana` o `--modo escritorio` (sin `--modo`, el último usado; `--modo overlay` = escritorio fijado). Cambiar de modo desde el menú la reinicia. Ver "Lanzador Yoru y escritorio fijado" |
| `yoru/escritorio/escritorio.py` | El modo escritorio en GTK: la layer surface del avatar (arrastre, región de clic, cambio de monitor, posición guardada, fijar en la esquina en vivo) y la ventana de chat aparte. Ver "Modo escritorio" |
| `web/rem_chat_ventana.html` | La ventana de chat del modo escritorio: el panel de chat de siempre con su propio WebSocket (`web/avatar/chat_remoto.js`) |
| `rem_escritorio.py` (lanzador de `yoru/app/rem_escritorio.py`) | CLI: `mostrar\|ocultar\|alternar` el avatar del modo escritorio (atajo de Hyprland, lanzador) |
| `yoru/voz/frases_voz.py` / `frases_escritorio.json` | Frases fijas del avatar de escritorio y su caché con voz (`cache_frases/`) |
| `yoru/servidor/rem_avatar_server.py` | Servidor HTTP `:18765` + WebSocket `:18766` para el avatar, más la orquestación de push-to-talk (`ptt_start`/`ptt_stop`). Ver "Modo overlay: push-to-talk" más abajo |
| `web/rem_avatar.html` | HTML y CSS del avatar (ventana y overlay). El script vive en `web/avatar/` |
| `web/avatar/` | Script del avatar partido en scripts clásicos que comparten ámbito global (núcleo 3D, clips, director, panel, overlay, WS). Ver `web/avatar/README.md` |
| `bench_chat.py` (lanzador de `yoru/app/bench_chat.py`) | REPL de depuración: si hay servidor lo usa como cliente WS, si no lo levanta él (standalone). Ver "Puntos de entrada" más abajo |
| `yoru/chat/acciones.py` | Herramientas del modelo (tool calling nativo) + validación de rutas portada del viejo `Rem.py`. Ver "Acciones del sistema en rem_chat" más abajo |
| `yoru/chat/personalidad.py` / `yoru/chat/ejemplos_tono.py` | System prompt + contexto dinámico / turnos few-shot del tono. Ver "Ejemplos de tono (few-shot)" |
| `Animaciones/` | Clips `.vrma` del avatar — no van al repo, se descargan a mano. Ver `Animaciones/README.md` y "Animación de cuerpo con clips VRMA" más abajo |
| `yoru/chat/chat_sesion.py` | `SesionChat` + `procesar_turno()` — estado de una conversación y el turno "en crudo" contra el LLM, compartido entre `bench_chat.py` y el panel/caja de chat de `rem_chat.py`. Ver "Panel de chat" más abajo |
| `yoru/chat/tokens_contexto.py` | Recorte del historial para caber en `num_ctx` + contador de tokens exacto (CLI). Ver "Recorte del historial (num_ctx)" |
| `yoru/voz/habla.py` | Pipeline de voz de salida de un turno (Piper -> timeline -> `enviar_audio()`), compartido entre `bench_chat.py` y `rem_chat.py`. Ver "Voz de Yoru (Piper)" |
| `lipsync.py` | Alineaciones fonema→audio de Piper → timeline de visemes. Ver "Lipsync desde las duraciones del propio modelo" |
| `yoru/stt/` | Capa de abstracción de voz de ENTRADA (STT): contrato + provider (`local.py` = faster-whisper). Ver "Modo overlay: push-to-talk" más abajo |
| `rem_ptt.py` (lanzador de `yoru/app/rem_ptt.py`) | CLI del push-to-talk: `rem_ptt.py start\|stop` manda `ptt_start`/`ptt_stop` al servidor por WS — pensado para atarlo a una tecla mantenida en Hyprland |
| `yoru/llm/` | Capa de abstracción de LLM (contrato + providers). Ver "Capa de abstracción de LLM" más abajo |
| `yoru/config.py` | Módulo compartido: carga `.env` y lee `config.toml`. Lo usan `rem_chat.py`/`bench_chat.py`/`yoru/llm/`/`yoru/voz/habla.py` |
| `rem_panel.py` (lanzador de `yoru/app/rem_panel.py`) / `web/rem_panel.html` | Panel de control: ventana GTK+WebKit aparte, cliente del servidor de `rem_chat.py`. Ver "Panel de control (`rem_panel.py`)" más abajo |
| `yoru/escritorio/webview_comun.py` | Piezas GTK+WebKit compartidas por `rem_chat.py` y `rem_panel.py`: `crear_webview()`, `cargar_con_retry()`, `redirigir_salida_a_log()` |
| `yoru/preferencias.py` | Preferencias editables en vivo desde el panel de control, en `preferencias.json` por encima de `config.toml`. Ver "Preferencias del panel de control" más abajo |
| `herramientas/catalogo_animaciones.py` | Genera/actualiza `Animaciones/catalogo.json`: mide cada `.vrma` y conserva lo curado. Ver "Catálogo de animaciones" |
| `herramientas/` | Utilidades de desarrollo que la app no importa: `catalogo_animaciones.py`, `dump_vrm.py` (se corren desde la raíz) |
| `bancos/` | Bancos de medida: `latencia.py` (turno hablado de punta a punta, VRAM; ver NOTAS_SESION.md), `banco_wer.py` (STT); salidas en `bancos/resultados/` |
| `web/` | Lo que el HTTP sirve como página: `rem_avatar.html`, `rem_chat_ventana.html`, `rem_panel.html` y `avatar/` (URLs `/web/...`) |
| `config.toml` | Config no sensible versionada en git (a diferencia de `.env`, que tiene los secretos) — `[llm]`/`[llm.claude]`/`[tts]`/`[app]`/`[overlay]`/`[stt]` |
| `vendor/` | three.js / three-vrm servidos en local (espejo de esm.sh) para que el avatar cargue sin internet. Ver `vendor/README.md` |

## Configuración (.env en la raíz del proyecto)
```
GROQ_API_KEY=tu_api_key_de_groq
ANTHROPIC_API_KEY=tu_api_key_de_anthropic
NOMBRE_USUARIO=Esteban
```
`GROQ_API_KEY` hace falta con `groq`/`groq_respaldo` (el default desde 2026-11-20; nunca se imprime,
ver "Groq como LLM y STT principal"). `ANTHROPIC_API_KEY` solo si `[llm].provider`/`REM_LLM_PROVIDER`
es `"claude"`; con `"ollama"` + STT `"local"` no hace falta ninguna key. `get_provider()` falla al arrancar con un mensaje
explícito si falta la key del provider elegido — ver "Capa de abstracción de LLM" más arriba.
La voz de salida no va en `.env`: es el modelo Piper de `config.toml` → `[tts]`.
Todas las variables tienen valores por defecto en el código; ninguna es obligatoria con Ollama.

## Archivos de datos (creados en runtime, ignorados por git)
| Archivo | Contenido |
|---------|-----------|
| `memoria_larga.json` | Recuerdos a largo plazo (hechos, emociones, eventos, preferencias). Hoy solo se lee: nada la actualiza desde que se fue `Rem.py` |
| `memoria_sistema.json` | Archivos y carpetas conocidas del sistema |
| `preferencias.json` | Lo cambiado desde el panel de control (solo lo que difiere de `config.toml`) |

## Archivos pesados (ignorados por git, descargar manualmente)
| Archivo | Tamaño | Fuente |
|---------|--------|--------|
| Modelo de voz Piper (`.onnx` + `.onnx.json`) | — | Pon tu propio modelo Piper en la ruta de `[tts].modelo` de `config.toml`. Nunca se versiona |
| `rmvpe.pt`, `hubert_base.pt`, `models/Rem_600e_6600s/` | 173 + 181 + 66 MB | **Ya no se usan** (eran de RVC); siguen en disco |
| `rem.vrm` | ~23 MB | **No va en el repo**: su meta VRM (VRoid Hub, autor Skadi) dice `redistribution=disallow`. Colocar a mano |
| `Animaciones/VRMA_MotionPack/*.vrma` | — | `tk256ailab/vrm-viewer` (MIT) + pack VRoid Project — ver `Animaciones/README.md` |

## Problemas conocidos
- **La boca no se mueve / `lipsync SIN alineación` en el log**: falta el paquete `onnx` (extra
  `piper-tts[alignment]`), que parchea el modelo en memoria para exponer las duraciones. Sin él la
  voz suena igual, pero el timeline cae al reparto parejo.
- **La ventana del avatar no aparece**: verificar `webkit2gtk-4.1` instalado; correr `venv/bin/python rem_chat.py` en una terminal y mirar `rem_chat.log` (consola del frontend volcada ahí). Inspector remoto en `http://127.0.0.1:9222`.
- **Error de audio**: verificar que PipeWire esté corriendo (`systemctl --user status pipewire`).
