# models/ — modelos locales (voz y avatar)

Nada de esta carpeta se versiona salvo los README (`.gitignore` + `hooks/`): los modelos son
**solo locales**.

## `vrm/` — modelos del avatar

Se elige en caliente desde la ventana (botón 👤 del chat o `/modelo`); la elección queda en
`preferencias.json`. Por defecto: `config.toml` → `[avatar].modelo`. Para agregar uno (p. ej.
Yoru), dejar el `.vrm` en `models/vrm/`: `web/rem_avatar.html` autodetecta VRM 0.x/1.0, lipsync y
expresiones. Si su licencia pide crédito, anotarlo abajo.

| Archivo | Título | Autor | VRM | Licencia (del meta del archivo) | Crédito |
|---|---|---|---|---|---|
| `neru.vrm` | つらら | あわ | 0.x | VRoid Hub: todos, comercial OK, modificar y redistribuir OK | no obligatorio |
| `ls15.vrm` | LS15 | とまこ | 0.x | VRoid Hub: igual que つらら | no obligatorio |
| `lili.vrm` | Lili | Noel | 1.0 | VRM 1.0: comercial (empresa), redistribuir y modificar OK | **obligatorio: Noel** |
| `noir.vrm` | Noir | Noel | 1.0 | VRM 1.0: igual que Lili | **obligatorio: Noel** |

Origen: los cuatro vienen del paquete de la app Nerumi 0.10.0. Las condiciones son las que
declara el meta de cada archivo (no se pudieron contrastar con su página de VRoid Hub).

## `rvc/` — voces extra de Yoru (convertidor RVC en ONNX)

Yoru siempre lee con su voz de Piper (`piper/`); una voz extra le cambia el timbre con un
convertidor RVC v2 exportado a ONNX (`yoru/voz/rvc.py`, CPU, sin torch). Se declaran en
`config.toml` → `[tts.voces]` y se eligen en el panel (Voz) o en el clic derecho (Voz ▸).

| Archivo | Qué es |
|---|---|
| `hubert_base_v2_layer12.onnx` | Extractor de rasgos que comparten todas: el `hubert_base.pt` oficial de RVC (SHA-256 `f54b40fd…db96`), capa 12, 768 dim, sin `final_proj`. Entrada `audio` float32 `[1, N]` a 16 kHz; salida `features` `[1, N/320, 768]` |
| `megumin/Megumin_v2_48k.onnx` | Megumin (RVC v2, 48 kHz, con tono, 600 épocas). Entradas `phone` `[1,T,768]` (rasgos ×2), `phone_lengths` `[T]`, `pitch` int64 `[1,T]` (mel 1..255), `pitchf` `[1,T]` (Hz), `ds` `[0]`, `rnd` `[1,192,T]` (ruido ×0,66666); salida `audio` `[1,1,T·480]` a 48 kHz |

Origen: el modelo de Megumin viene de Hugging Face (`Kuma6/Megumin`, `Megumin_e600_s5400.pth` +
`.index`); los dos ONNX los exportó Claude chat (2026-11-29) desde ese `.pth` y el `hubert_base.pt`,
comprobados contra PyTorch. Está entrenado con la voz de una actriz real: uso privado, nunca se
versiona ni se redistribuye. El `.index` no se usa (acerca los rasgos al audio de entrenamiento,
japonés, y empeora el español).

## `mediapipe/` — caras para el VTubing

| Archivo | Qué es |
|---|---|
| `face_landmarker.task` | Face Landmarker de MediaPipe (Google, **Apache 2.0**), float16, versión 1: 478 puntos de la cara, 52 gestos al estilo ARKit y la pose de la cabeza. SHA-256 `64184e22…bc9ff` |

Lo usa `yoru/camara/rastreo.py` (el botón «VTubing») y lo descarga él mismo la primera vez, de
`storage.googleapis.com/mediapipe-models/` (comprueba el SHA-256). Corre en la CPU (~5-12 ms por
imagen de 640×480); no usa la NVIDIA.
