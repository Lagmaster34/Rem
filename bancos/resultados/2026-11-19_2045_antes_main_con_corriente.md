# Banco de latencia — antes_main_con_corriente (2026-11-19T20:45:00)

- Modelo: `hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M`, `num_gpu = 99`, `num_ctx = 4096`
- Energía: AC (batería 30% cargando)
- Corridas por configuración: 3; prompts: 5
- `ollama ps` tras el banco: [{'modelo': 'hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M', 'size_vram': 2965268069, 'size': 2965268069}]
- Turnos con error (500/OOM...): 0

| Métrica | Config | Mediana | Peor |
|---|---|---|---|
| Carga del modelo (s) | frio | 6.74 | 6.76 |
| Carga del modelo (s) | caliente | 0.00 | 0.00 |
| Evaluar prompt (s) | frio | 1.05 | 1.06 |
| Evaluar prompt (s) | caliente | 0.26 | 0.26 |
| Primer token (s) | frio | 7.99 | 8.02 |
| Primer token (s) | caliente | 0.48 | 0.63 |
| Generación (tok/s) | frio | 43.06 | 40.23 |
| Generación (tok/s) | caliente | 43.99 | 19.11 |
| Primera oración (s) | frio | 8.08 | 8.32 |
| Primera oración (s) | caliente | 0.74 | 0.96 |
| Piper por oración (s) | frio | 0.27 | 0.46 |
| Piper por oración (s) | caliente | 0.27 | 0.91 |
| Piper, factor tiempo real | frio | 0.09 | 0.66 |
| Piper, factor tiempo real | caliente | 0.08 | 0.42 |
| Primer audio listo (s) | frio | 8.35 | 8.56 |
| Primer audio listo (s) | caliente | 1.06 | 1.40 |
| Primera boca, estimada (s) | frio | 8.44 | 8.59 |
| Primera boca, estimada (s) | caliente | 1.12 | 1.48 |
| Respuesta completa (s) | frio | 8.48 | 8.67 |
| Respuesta completa (s) | caliente | 1.18 | 2.21 |

**STT** (faster-whisper, WAV de Piper de 4.41 s): carga 3.73 s; transcripción mediana 2.16 s, peor 2.17 s (factor 0.49x); texto: «Oche, Yoru, me recomiendas un rock'n'roll' que para jugar esta noche.»

**VRAM (NVIDIA)**

| Tramo | Pico (MiB) | Mínimo libre (MiB) |
|---|---|---|
| inicio | 3695 | 401 |
| precarga voz | 3695 | 401 |
| frío | 3695 | 401 |
| calentamiento | 3695 | 401 |
| caliente | 3695 | 401 |
| stt | 3695 | 401 |

**Por turno**

| Config | Prompt | 1er token | tok/s | 1ª oración | 1er audio | fin | respuesta |
|---|---|---|---|---|---|---|---|
| frio | hola yoru | 7.99 | 43.1 (ollama) | 8.08 | 8.35 | stop | …otra vez. ¿Crees que esto es un juego de roles? Tu sirviente no se le |
| frio | hola yoru | 7.39 | 40.2 (ollama) | 7.51 | 7.97 | stop | …vaya. ¿Acordado que soy yo la que decide si es útil tu saludo, sirvie |
| frio | hola yoru | 8.02 | 45.2 (ollama) | 8.32 | 8.56 | stop | …siempre vuelves al mismo ritual, sirviente. …estaba mejor. |
| caliente | hola yoru | 0.43 | 45.7 (ollama) | 0.65 | 0.88 | stop | …ya lo dije, sirviente. No es necesario saludar de nuevo. |
| caliente | ¿qué opinas de los roguelike | 0.50 | 45.4 (ollama) | 0.80 | 1.14 | stop | Son lo único que me da la sensación de que esto tiene sentido. Si no e |
| caliente | explícame en pocas palabras  | 0.48 | 40.5 (ollama) | 0.86 | 1.39 | stop | Es memoria rápida pegada al núcleo para reducir las llamadas al RAM le |
| caliente | cuéntame con detalle por qué | 0.58 | 31.7 (deltas) | 0.70 | 0.89 | limite_oraciones | No, no es difícil. Es un souls-like donde el fallo es parte del diseño |
| caliente | estoy aprendiendo Python y q | 0.50 | 41.3 (ollama) | 0.64 | 1.40 | stop | Bueno, sirve para eso. Las listas son mutables, las tuplas inmutables; |
| caliente | hola yoru | 0.36 | 19.1 (deltas) | 0.46 | 0.56 | limite_oraciones | …ah. Mi sirviente. Llegas tarde. |
| caliente | ¿qué opinas de los roguelike | 0.48 | 43.2 (ollama) | 0.68 | 1.01 | stop | Son lo único que me hace sentir humana. El azar, la frustración contro |
| caliente | explícame en pocas palabras  | 0.47 | 47.0 (ollama) | 0.81 | 1.09 | stop | Es memoria rápida integrada en el procesador para evitar que espere a  |
| caliente | cuéntame con detalle por qué | 0.63 | 31.1 (deltas) | 0.86 | 1.26 | limite_oraciones | Es una trampa de diseño, no solo dificultad. Los enemigos te golpean c |
| caliente | estoy aprendiendo Python y q | 0.48 | 45.6 (ollama) | 0.82 | 1.22 | stop | Tuplas son inmutables para evitar errores de referencia, listas son mu |
| caliente | hola yoru | 0.42 | 47.7 (ollama) | 0.51 | 0.63 | stop | …otra vez. ¿Qué. |
| caliente | ¿qué opinas de los roguelike | 0.44 | 44.0 (ollama) | 0.74 | 1.06 | stop | ...es el único género donde la frustración tiene sentido. Si te matas, |
| caliente | explícame en pocas palabras  | 0.45 | 47.6 (ollama) | 0.77 | 1.06 | stop | Es memoria rápida integrada cerca del núcleo para evitar ir al RAM len |
| caliente | cuéntame con detalle por qué | 0.61 | 32.5 (deltas) | 0.96 | 1.35 | limite_oraciones | Suena a alguien que sabe de mecánicas y no de atmósfera. No es dificul |
| caliente | estoy aprendiendo Python y q | 0.51 | 44.6 (ollama) | 0.72 | 1.03 | stop | Tuplas son inmutables, listas mutables. Usa tuplas para datos fijos o  |
