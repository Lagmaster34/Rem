# Notas de la sesión 2026-11-19 (rama `mejoras/2026-11-19`)

Sesión sin supervisión. Rama creada desde `main` (`2c07ada`). Commits en la rama, sin push.

**Commits y reglas**: la memoria del proyecto dice "enseñar el diff y esperar el ok antes de cada
commit", pero el pedido de esta sesión dice explícitamente "commits sí, push NO" y que no esté
nadie: se commitea en la rama sin esperar (todo queda revisable en la rama antes de fusionar). Sin
líneas de Claude/Anthropic en los mensajes (regla de CLAUDE.md).

**Condiciones de la máquina al empezar**: portátil **en batería** (`/sys/class/power_supply/AC*/online = 0`),
GPU en P8 en reposo. Según CLAUDE.md, en batería la GPU cae a P5 y los tok/s bajan ~3×: **todas las
cifras de tok/s de esta sesión son en batería salvo que se diga otra cosa** y no son comparables con
las de `config.toml` (medidas con corriente).

## Fase 0 — Supuestos

- **RVC no se carga en ningún punto.** `grep -i 'rvc|fairseq|hubert|rmvpe'` sobre todo el Python,
  TOML, JS, HTML, shell y `requirements.txt` (fuera de `venv/`, `vendor/`, `notas_fase2/`): cero
  coincidencias. Quedan solo archivos en disco sin uso: `rmvpe.pt`, `hubert_base.pt`,
  `models/Rem_600e_6600s/` (ignorados por git).
- **Piper corre en CPU.** `habla._obtener_voz()` llama `PiperVoice.load(ruta, include_alignments=True)`
  sin `use_cuda` (por defecto `False` → `CPUExecutionProvider`). Además el `onnxruntime` 1.23.2 del
  venv solo trae `['AzureExecutionProvider', 'CPUExecutionProvider']`: no podría usar CUDA aunque se
  pidiera.
- **Contradicciones con el plan, y cómo se adaptó**:
  - *num_gpu*: el plan dice "24 (el actual)", pero `config.toml` ya tiene `num_gpu = 99` (las 32
    capas + salida + proyector de visión), con una tabla de calibración medida con la ventana abierta
    (99 → 3572 MiB pico, ~520 MiB libres). La fase 3 se convierte en **re-verificar** 24/28/32/99 con
    el criterio del plan (10 turnos sin OOM/500 y ≥ ~300 MiB libres) y quedarse con el más alto que
    cumpla.
  - *Modelos VRM*: el plan nombra `rem_naenae` y `rem`; salieron del proyecto el 2026-11-04 (respaldo
    en `~/Descargas/rem_respaldo/`). En `models/vrm/` hay `neru`, `ls15`, `lili`, `noir`: la fase 6
    se verifica con esos cuatro.
  - *esm.sh*: la página ya no pide nada a esm.sh; `vendor/esm/` es un espejo local. Lo pendiente de
    la fase 4 es unificar las dos copias de three (0.164.1 y 0.169.0).

## Fase 1 — Tratamiento al usuario: «go-shujin-sama»

- `personalidad.py`: «sirviente» → «go-shujin-sama» (amo, en japonés), dicho **por burla**. La
  regla del prompt dice explícitamente "NUNCA con sumisión de maid" y trae 3 ejemplos de cómo sí
  ("Qué pregunta tan básica, go-shujin-sama.", "…Te lo explico despacio, ya que go-shujin-sama no da
  para más.", "Claro, go-shujin-sama. Como si tu opinión importara.") y 2 de cómo no ("A sus órdenes…",
  "¿En qué puedo servirle…?").
- `ejemplos_tono.py`: los 4 ejemplos que decían «sirviente» ahora dicen «go-shujin-sama» en tono de
  burla ("Go-shujin-sama se digna a aparecer. Llegas tarde…", "…tampoco eres un go-shujin-sama tan
  inútil."). La instrucción del modo serio dice "sin llamarlo go-shujin-sama".
- `frases_escritorio.json` (reacciones y avisos con voz): mismo cambio, 9 frases; `cache_frases/` se
  regenera sola al arrancar (la clave es el texto). `avatar/escritorio_ui.js`: la regla de "nunca en
  dos reacciones seguidas" ahora busca `shujin`.
- `chat_sesion._para_voz()`: `ご主人様`/`ご主人さま`/`go-shujin-sama` (con o sin guiones o espacios,
  sin distinguir mayúsculas) → «goshuyín sama». Test nuevo `test_go_shujin_sama_para_voz`.
  **Ojo**: espeak "es" lee «goshuyín» como /gosuˈʝin/ (la h es muda: «gosuyín»), medido con
  `voz.phonemize()`. Se dejó la forma pedida; si se quiere el sonido /ʃ/ habría que probar otra
  grafía (p. ej. «goshuyín» no la da; «go-shujin» crudo da /goʃuxin/, con jota).
- README: título, intro, voz, avatar (los modelos actuales, no los de Rem), presupuesto de VRAM
  (`num_gpu = 99`, ya no 24) y dirección de la personalidad hablan de Yoru. Pestaña Personalidad
  del panel: descripción de Yoru (decía "Cómo habla Rem: tu nombre…", pero la pestaña no tiene
  opciones).

**5 turnos de prueba × 2 rondas** (Ollama, en batería, `procesar_turno` sin voz, sesión nueva por
turno; script en el scratchpad, no versionado):

| Mensaje | Ronda 1 | Ronda 2 |
|---|---|---|
| hola yoru | "…otra vez. Go-shujin-sama se ha vuelto adicto a que yo esté aquí." | "…otra vez. No me tires la pelota al suelo, go-shujin-sama." |
| ¿me ayudas con un bug de python? | "Claro, go-shujin-sama. Es un problema de lógica básica, no de skill issue. Déjame ver el código." | "…si es un skill issue por tu parte, claro…" (sin el título) |
| eres la mejor, gracias | "…no seas tan tonto. Yo soy la única que te da techo y PC. Tú eres el que me paga." (sin título) | sin título |
| creo que la tierra es plana | "Skill issue, go-shujin-sama. La tierra es redonda…" | "Skill issue, go-shujin-sama. La evidencia no es negociable…" |
| ¿qué anime me recomiendas? | "No te lo digo por ti, go-shujin-sama…" | sin título |

Lo usa en 6 de 10, **siempre con burla o superioridad; ninguna vez sumiso**. El más cercano a
servicial es "Claro, go-shujin-sama… Déjame ver el código", que se lee como condescendiente. Defectos
que no son de esta fase: "Tú eres el que me paga" invierte la relación (1/10) y las recomendaciones de
anime son inventadas o mal clasificadas.
