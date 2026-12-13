"""qwen_rapido.py — Qwen3-TTS más rápido en la GPU con grafos CUDA.

Lo usa herramientas/qwen_voz_servidor.py (con el Python del entorno de Qwen,
no el de la app). No cambia el modelo ni sus cuentas: cambia cómo se le
mandan a la GPU.

Por qué hace falta: por cada 1/12 de segundo de voz el modelo da un paso del
"talker" (28 capas) y 15 pasos del "code predictor" (5 capas cada uno), todos
de una sola posición. Son cuentas chicas: la GPU termina cada una enseguida y
el tiempo se va en Python y en lanzar ~4000 kernels uno por uno (medido el
2026-12-12: ~1,0 s por segundo de voz, y en la app, con la CPU ocupada en otras
cosas, 1,4-1,9 s). Un grafo CUDA graba esos kernels una vez y la GPU los repite
de un tirón; torch.compile además funde las operaciones chicas (normas, RoPE,
SiLU) en menos kernels. Resultado medido: ~0,40 s por segundo de voz, con la
misma calidad (Whisper transcribe igual: 96-97 % del texto exacto en 12
frases con las dos maneras).

Qué se reemplaza:
- code_predictor.generate (15 pasos con generate() de transformers, uno por
  cada paso del talker): un solo grafo con los 15 pasos desenrollados y el
  muestreo (temperatura + top-k, como la librería) dentro.
- talker.model.forward al decodificar de a una posición: un grafo con su caché
  K/V en búferes fijos de LMAX posiciones. El prefill (la referencia y el
  texto) y el bucle de generate() (penalización por repetición, muestreo,
  parada) siguen siendo de la librería, igual que el gancho que corta las
  síntesis de fondo.

Si los argumentos no son los de siempre (otro tamaño, sin muestreo...), cada
pieza vuelve sola al camino original de la librería.
"""
import time
import types

import torch
import torch.nn.functional as F

LMAX = 1536   # posiciones de la caché del talker: referencia (~200-300) + la frase


def _rot(x):
    a, b = x.chunk(2, dim=-1)
    return torch.cat((-b, a), dim=-1)


def _rms(x, w, eps):
    """La RMSNorm de la librería, igual: en float32 y el peso al final."""
    t = x.float()
    t = t * torch.rsqrt(t.pow(2).mean(-1, keepdim=True) + eps)
    return w * t.to(x.dtype)


def _norma_rope(q, k, wq, wk, eps, cos, sin):
    """RMSNorm por cabeza de q y k, y RoPE. q, k: (1, T, cabezas, dim)."""
    q = _rms(q, wq, eps).transpose(1, 2)
    k = _rms(k, wk, eps).transpose(1, 2)
    return q * cos + _rot(q) * sin, k * cos + _rot(k) * sin


def _suma_rms(h, o, w, eps):
    h = h + o
    return h, _rms(h, w, eps)


def _silu_mul(g, u):
    return F.silu(g) * u


# Las operaciones chicas que torch.compile puede fundir (ver compilar()).
_FUSION = {"rms": _rms, "norma_rope": _norma_rope, "suma_rms": _suma_rms, "silu_mul": _silu_mul}
_ORIGINALES = dict(_FUSION)


def compilar():
    for k, f in _ORIGINALES.items():
        _FUSION[k] = torch.compile(f, fullgraph=True, dynamic=False)


def sin_compilar():
    _FUSION.update(_ORIGINALES)


def _capa(capa, h, cos, sin, escribir, leer, mascara, causal, hd):
    """Una capa del decodificador (atención + MLP), con las mismas cuentas que
    la librería. escribir(k, v) guarda k/v en la caché; leer() da las vistas
    de la caché sobre las que atender."""
    at = capa.self_attn
    T = h.shape[1]
    eps = capa.input_layernorm.variance_epsilon
    x = _FUSION["rms"](h, capa.input_layernorm.weight, eps)
    q = at.q_proj(x).view(1, T, -1, hd)
    k = at.k_proj(x).view(1, T, -1, hd)
    v = at.v_proj(x).view(1, T, -1, hd).transpose(1, 2)
    q, k = _FUSION["norma_rope"](q, k, at.q_norm.weight, at.k_norm.weight, at.q_norm.variance_epsilon, cos, sin)
    escribir(k, v)
    K, V = leer()
    o = F.scaled_dot_product_attention(q, K, V, attn_mask=mascara, is_causal=causal, enable_gqa=True)
    h, x = _FUSION["suma_rms"](h, at.o_proj(o.transpose(1, 2).reshape(1, T, -1)),
                               capa.post_attention_layernorm.weight, eps)
    m = capa.mlp
    return h + m.down_proj(_FUSION["silu_mul"](m.gate_proj(x), m.up_proj(x)))


def _capturar(correr):
    """Calienta en un stream aparte (como pide PyTorch) y graba el grafo."""
    s = torch.cuda.Stream()
    s.wait_stream(torch.cuda.current_stream())
    with torch.cuda.stream(s), torch.no_grad():
        for _ in range(3):
            correr()
    torch.cuda.current_stream().wait_stream(s)
    grafo = torch.cuda.CUDAGraph()
    with torch.no_grad(), torch.cuda.graph(grafo):
        correr()
    return grafo


class PredictorGrafo:
    """Los 15 pasos del code predictor (2 posiciones de entrada y luego 14 de a
    una) en un grafo. Muestreo como generate() de transformers: logits/temp,
    top-k y luego una muestra (con el truco de la exponencial, la misma
    distribución que multinomial y sin esperar a la CPU)."""

    def __init__(self, cp, temperatura, top_k):
        self.cp = cp
        self.capas = list(cp.model.layers)
        cfg = cp.config
        self.n = cfg.num_code_groups - 1
        self.hd = cfg.head_dim
        self.temperatura = float(temperatura)
        self.top_k = int(top_k)
        p = next(cp.parameters())
        L = self.n + 1
        self.entrada = torch.zeros(1, 2, cfg.hidden_size, device=p.device, dtype=p.dtype)
        self.K = [torch.zeros(1, cfg.num_key_value_heads, L, self.hd, device=p.device, dtype=p.dtype)
                  for _ in self.capas]
        self.V = [torch.zeros_like(k) for k in self.K]
        self.cos, self.sin = cp.model.rotary_emb(self.entrada, torch.arange(L, device=p.device)[None])
        self.salida = torch.zeros(1, self.n, dtype=torch.long, device=p.device)
        self.grafo = None

    def _elegir(self, logits):
        logits = logits.float() / self.temperatura
        corte = torch.topk(logits, self.top_k)[0][..., -1:]
        logits = logits.masked_fill(logits < corte, float("-inf"))
        prob = torch.softmax(logits, -1)
        return (prob / torch.empty_like(prob).exponential_(1)).argmax(-1)

    def _correr(self):
        cp = self.cp
        h = cp.small_to_mtp_projection(self.entrada)
        a, b = 0, 2
        for paso in range(self.n):
            cos = self.cos[:, a:b].unsqueeze(1)
            sin = self.sin[:, a:b].unsqueeze(1)
            for i, capa in enumerate(self.capas):
                K, V = self.K[i], self.V[i]

                def escribir(k, v, K=K, V=V, a=a, b=b):
                    K[:, :, a:b] = k
                    V[:, :, a:b] = v

                def leer(K=K, V=V, b=b):
                    return K[:, :, :b], V[:, :, :b]
                h = _capa(capa, h, cos, sin, escribir, leer, None, b - a > 1, self.hd)
            tok = self._elegir(cp.lm_head[paso](cp.model.norm(h[:, -1:]))[:, -1])
            self.salida[:, paso] = tok
            if paso + 1 < self.n:
                h = cp.small_to_mtp_projection(cp.model.codec_embedding[paso](tok)[:, None])
                a, b = b, b + 1

    def preparar(self):
        self.grafo = _capturar(self._correr)

    def sirve(self, inputs_embeds, max_new_tokens, do_sample, top_p, top_k, temperature):
        return (inputs_embeds is not None and tuple(inputs_embeds.shape[:2]) == (1, 2)
                and max_new_tokens == self.n and bool(do_sample)
                and (top_p is None or top_p >= 1.0) and top_k == self.top_k
                and temperature is not None and abs(temperature - self.temperatura) < 1e-6)

    def __call__(self, inputs_embeds):
        self.entrada.copy_(inputs_embeds)
        self.grafo.replay()
        return self.salida.clone()


class TalkerGrafo:
    """Un paso de decodificación del talker (28 capas, una posición) en un
    grafo, con la caché K/V en búferes fijos y una máscara para las posiciones
    usadas. Al primer paso de cada generación copia el prefill de la caché de
    la librería."""

    def __init__(self, talker, lmax):
        tm = talker.model
        self.tm = tm
        self.forward_original = tm.forward
        self.capas = list(tm.layers)
        cfg = talker.config
        self.hd = cfg.head_dim
        self.lmax = lmax
        p = next(tm.parameters())
        dev, dt = p.device, p.dtype
        self.entrada = torch.zeros(1, 1, cfg.hidden_size, device=dev, dtype=dt)
        self.pos = torch.zeros(1, dtype=torch.long, device=dev)    # posición de RoPE
        self.cpos = torch.zeros(1, dtype=torch.long, device=dev)   # casilla de la caché
        self.mascara = torch.full((1, 1, 1, lmax), float("-inf"), device=dev, dtype=dt)
        self.K = [torch.zeros(1, cfg.num_key_value_heads, lmax, self.hd, device=dev, dtype=dt)
                  for _ in self.capas]
        self.V = [torch.zeros_like(k) for k in self.K]
        self.salida = torch.zeros(1, 1, cfg.hidden_size, device=dev, dtype=dt)
        self.inv_freq = tm.rotary_emb.inv_freq.float()
        self.escala = tm.rotary_emb.attention_scaling
        self.grafo = None
        self.cache_actual = None
        self.usar_grafo = False
        self.pasos = 0

    def _correr(self):
        # El talker usa RoPE "multimodal" (3 posiciones por token), pero para
        # texto y audio las 3 son iguales y da lo mismo que la RoPE común.
        dt = self.entrada.dtype
        f = self.pos.float()[:, None] * self.inv_freq[None]
        emb = torch.cat((f, f), -1)
        cos = (emb.cos() * self.escala).to(dt)[None, None]
        sin = (emb.sin() * self.escala).to(dt)[None, None]
        self.mascara.index_fill_(-1, self.cpos, 0.0)
        cpos = self.cpos
        h = self.entrada
        for i, capa in enumerate(self.capas):
            K, V = self.K[i], self.V[i]

            def escribir(k, v, K=K, V=V):
                K.index_copy_(2, cpos, k)
                V.index_copy_(2, cpos, v)

            def leer(K=K, V=V):
                return K, V
            h = _capa(capa, h, cos, sin, escribir, leer, self.mascara, False, self.hd)
        self.salida.copy_(_FUSION["rms"](h, self.tm.norm.weight, self.tm.norm.variance_epsilon))

    def preparar(self):
        self.grafo = _capturar(self._correr)
        self.mascara.fill_(float("-inf"))

    def empezar_generacion(self, prefill, max_new):
        """Lo llama generate() del talker antes de empezar: sin sitio en la
        caché para toda la frase, esta generación va por la librería."""
        self.cache_actual = None
        self.usar_grafo = prefill + max_new <= self.lmax

    def _copiar_prefill(self, cache, n):
        self.cache_actual = cache
        self.mascara.fill_(float("-inf"))
        self.mascara[..., :n] = 0
        for i in range(len(self.capas)):
            capa = cache.layers[i]
            if capa.keys.shape[2] != n:
                raise RuntimeError(f"caché de {capa.keys.shape[2]} posiciones, esperaba {n}")
            self.K[i][:, :, :n].copy_(capa.keys)
            self.V[i][:, :, :n].copy_(capa.values)

    def forward(self, input_ids=None, attention_mask=None, position_ids=None, past_key_values=None,
                inputs_embeds=None, use_cache=None, output_attentions=None, output_hidden_states=None,
                cache_position=None, **kw):
        decodifica = (self.usar_grafo and inputs_embeds is not None
                      and tuple(inputs_embeds.shape[:2]) == (1, 1) and past_key_values is not None
                      and cache_position is not None and position_ids is not None and not output_attentions)
        if decodifica and past_key_values is not self.cache_actual:
            try:
                self._copiar_prefill(past_key_values, int(cache_position[0]))
            except Exception as e:   # otra versión de transformers, otra caché...
                print(f"[qwen-voz] talker: sin grafo en esta frase ({type(e).__name__}: {e})", flush=True)
                self.usar_grafo = False
                decodifica = False
        if not decodifica:
            return self.forward_original(input_ids=input_ids, attention_mask=attention_mask,
                                         position_ids=position_ids, past_key_values=past_key_values,
                                         inputs_embeds=inputs_embeds, use_cache=use_cache,
                                         output_attentions=output_attentions,
                                         output_hidden_states=output_hidden_states,
                                         cache_position=cache_position, **kw)
        self.entrada.copy_(inputs_embeds)
        self.cpos.copy_(cache_position.reshape(1))
        self.pos.copy_(position_ids[0, 0].reshape(1))
        self.grafo.replay()
        self.pasos += 1
        h = self.salida.clone()
        from transformers.modeling_outputs import BaseModelOutputWithPast
        # La librería solo usa el último de hidden_states (el de la salida).
        return BaseModelOutputWithPast(last_hidden_state=h, past_key_values=past_key_values,
                                       hidden_states=(h,) if output_hidden_states else None)


def acelerar(modelo, compilar_ops=True, lmax=LMAX, log=print):
    """Pone los grafos en el modelo (un Qwen3TTSModel ya cargado en CUDA).
    Devuelve True si quedó acelerado; si algo falla, el modelo queda como
    estaba (camino de la librería) y devuelve False."""
    talker = modelo.model.talker
    cp = talker.code_predictor
    defs = getattr(modelo, "generate_defaults", {}) or {}
    temperatura = defs.get("subtalker_temperature", 0.9)
    top_k = defs.get("subtalker_top_k", 50)
    t0 = time.perf_counter()
    pg = tg = None
    for intento in ((True, False) if compilar_ops else (False,)):
        try:
            if intento:
                compilar()
            else:
                sin_compilar()
            pg = PredictorGrafo(cp, temperatura, top_k)
            pg.preparar()
            tg = TalkerGrafo(talker, lmax)
            tg.preparar()
            break
        except Exception as e:
            log(f"grafos{' con torch.compile' if intento else ''}: no se pudo ({type(e).__name__}: {e})")
            pg = tg = None
            torch.cuda.empty_cache()
    if pg is None:
        sin_compilar()
        return False

    gen_cp = cp.generate

    def generate_predictor(inputs_embeds=None, max_new_tokens=None, do_sample=None, top_p=None, top_k=None,
                           temperature=None, **kw):
        if pg.sirve(inputs_embeds, max_new_tokens, do_sample, top_p, top_k, temperature):
            return types.SimpleNamespace(sequences=pg(inputs_embeds))
        return gen_cp(inputs_embeds=inputs_embeds, max_new_tokens=max_new_tokens, do_sample=do_sample,
                      top_p=top_p, top_k=top_k, temperature=temperature, **kw)

    gen_talker = talker.generate

    def generate_talker(*a, **kw):
        emb = kw.get("inputs_embeds")
        tg.empezar_generacion(emb.shape[1] if emb is not None else lmax, kw.get("max_new_tokens") or lmax)
        return gen_talker(*a, **kw)

    cp.generate = generate_predictor
    talker.generate = generate_talker
    talker.model.forward = tg.forward
    modelo._yoru_grafos = (pg, tg)
    log(f"grafos CUDA listos en {time.perf_counter() - t0:.1f}s "
        f"({'con' if _FUSION['rms'] is not _rms else 'sin'} torch.compile, caché del talker {lmax})")
    return True
