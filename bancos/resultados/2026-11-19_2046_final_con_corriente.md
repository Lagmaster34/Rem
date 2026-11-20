# Banco de latencia — final_con_corriente (2026-11-19T20:46:13)

- Modelo: `hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M`, `num_gpu = 99`, `num_ctx = 4096`
- Energía: AC (batería 31% cargando)
- Corridas por configuración: 3; prompts: 5
- `ollama ps` tras el banco: [{'modelo': 'hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M', 'size_vram': 2965268069, 'size': 2965268069}]
- Turnos con error (500/OOM...): 0

| Métrica | Config | Mediana | Peor |
|---|---|---|---|
| Carga del modelo (s) | frio | 6.94 | 7.16 |
| Carga del modelo (s) | caliente | 0.00 | 0.00 |
| Evaluar prompt (s) | frio | 1.15 | 1.15 |
| Evaluar prompt (s) | caliente | 0.26 | 0.29 |
| Primer token (s) | frio | 8.28 | 8.54 |
| Primer token (s) | caliente | 0.49 | 0.63 |
| Generación (tok/s) | frio | 49.06 | 48.17 |
| Generación (tok/s) | caliente | 46.64 | 25.61 |
| Primera oración (s) | frio | 8.39 | 8.63 |
| Primera oración (s) | caliente | 0.90 | 1.31 |
| Piper por oración (s) | frio | 0.13 | 0.39 |
| Piper por oración (s) | caliente | 0.31 | 1.07 |
| Piper, factor tiempo real | frio | 0.10 | 0.11 |
| Piper, factor tiempo real | caliente | 0.08 | 0.17 |
| Primer audio listo (s) | frio | 8.47 | 8.66 |
| Primer audio listo (s) | caliente | 1.22 | 1.85 |
| Primera boca, estimada (s) | frio | 8.54 | 8.71 |
| Primera boca, estimada (s) | caliente | 1.29 | 1.89 |
| Respuesta completa (s) | frio | 8.63 | 9.19 |
| Respuesta completa (s) | caliente | 1.42 | 3.24 |

**STT** (faster-whisper, WAV de Piper de 4.49 s): carga 4.00 s; transcripción mediana 2.52 s, peor 2.75 s (factor 0.56x); texto: «Oche, Yoru, me recomiendas un roguelique para jugar esta noche.»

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
| frio | hola yoru | 8.28 | 49.1 (ollama) | 8.39 | 8.47 | stop | …otra vez. No me vayas a contar cosas que ya sabes. |
| frio | hola yoru | 7.94 | 49.1 (ollama) | 8.07 | 8.14 | stop | …¿otra vez? Vas a terminar sin energía para nada, go-shujin-sama. |
| frio | hola yoru | 8.54 | 48.2 (ollama) | 8.63 | 8.66 | stop | …ah. Go-shujin-sama se repite. La paciencia de un hikikomori tiene lím |
| caliente | hola yoru | 0.45 | 48.3 (ollama) | 0.56 | 0.62 | stop | …otra vez. Go-shujin-sama, ¿acaso no aprendió que aquí soy yo la que t |
| caliente | ¿qué opinas de los roguelike | 0.46 | 25.6 (deltas) | 0.54 | 0.59 | limite_oraciones | …ah. Me gustan. Son honestos. |
| caliente | explícame en pocas palabras  | 0.59 | 47.2 (ollama) | 0.96 | 1.31 | stop | Es memoria rápida pegada al núcleo para que no busque en la RAM lenta. |
| caliente | cuéntame con detalle por qué | 0.52 | 46.4 (ollama) | 1.17 | 1.82 | stop | El sistema de combate es brutal porque los enemigos te golpean más ráp |
| caliente | estoy aprendiendo Python y q | 0.52 | 45.5 (ollama) | 1.18 | 1.69 | stop | Bueno, go-shujin-sama, aquí está la diferencia técnica sin rodeos: una |
| caliente | hola yoru | 0.37 | 49.2 (ollama) | 0.47 | 0.54 | stop | …ya está. Go-shujin-sama vuelve a ser un npc que no sabe qué hacer. |
| caliente | ¿qué opinas de los roguelike | 0.49 | 48.7 (ollama) | 0.79 | 1.05 | stop | Es lo único que me hace sentir humana, go-shujin-sama. …pero no te pas |
| caliente | explícame en pocas palabras  | 0.49 | 46.6 (ollama) | 1.01 | 1.44 | stop | La caché es memoria ultra rápida pegada al núcleo, para que no tenga q |
| caliente | cuéntame con detalle por qué | 0.49 | 45.1 (ollama) | 1.31 | 1.85 | stop | …es un roguelike con mecánicas de combate y un mundo abierto, no un ju |
| caliente | estoy aprendiendo Python y q | 0.47 | 45.5 (ollama) | 0.68 | 0.89 | stop | Lista es mutable, tupla es inmutable. Usa lista para editar, tupla par |
| caliente | hola yoru | 0.45 | 48.4 (ollama) | 0.56 | 0.65 | stop | …otra vez. Ya sabes cómo soy, go-shujin-sama. |
| caliente | ¿qué opinas de los roguelike | 0.50 | 46.8 (ollama) | 0.63 | 0.69 | stop | …están bien. Si el problema es solo el RNG, es un skill issue. Pero el |
| caliente | explícame en pocas palabras  | 0.54 | 47.8 (ollama) | 1.07 | 1.45 | stop | Es memoria rápida pegada a los núcleos para evitar ir a la RAM lenta,  |
| caliente | cuéntame con detalle por qué | 0.63 | 45.4 (ollama) | 0.90 | 1.22 | stop | La dificultad no es el juego, es tu falta de visión. Si te pierdes en  |
| caliente | estoy aprendiendo Python y q | 0.46 | 34.1 (deltas) | 0.93 | 1.26 | limite_oraciones | …tienes que saber esto para no parecer un niño en un tutorial, go-shuj |
