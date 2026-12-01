// web/avatar/panel_chat.js — panel de chat: el de la ventana vieja y el de la ventana
// de chat aparte del modo escritorio (web/rem_chat_ventana.html). Lo que depende de
// dónde vive el avatar (WebSocket, modelos, clips, baile) lo da un ANFITRIÓN
// (anfitrionChat(), definido por la página: web/avatar/chat_local.js en la página
// del avatar, web/avatar/chat_remoto.js en la ventana de chat).
// Parte del script del avatar que antes vivía entero dentro de web/rem_avatar.html
// (un solo <script type="module">). Es un script CLÁSICO, no un módulo: todas
// las partes comparten el ámbito global (los let/const/function de nivel
// superior de una se ven desde las demás), igual que cuando eran secciones del
// mismo módulo. Se cargan en orden desde web/rem_avatar.html; three/three-vrm los
// publica antes web/avatar/dependencias.mjs. Ver web/avatar/README.md.
"use strict";

// ═══════════════════════════════════════════════════
// PANEL DE CHAT (ver también el CSS en <head>)
// ═══════════════════════════════════════════════════
// HTML/CSS/JS vanilla, sin frameworks ni dependencias externas. El envío va
// por anf.enviar() (el WebSocket del anfitrión). La recepción es al revés:
// window.__remChat se define ACÁ y el WebSocket de la página lo llama.
//
// Anfitrión: { enviar(obj) -> bool, modelos(), modeloActivo(), pedirModelos(),
//              baile(), setBaile(on), clips(), dispararClip(id) }
// opciones.alEnviar(texto): un mensaje escrito salió hacia Yoru (la ventana lo
// enseña además en una nube).
// Devuelve un control para quien monte el panel en otra disposición (la
// ventana lo usa como historial, con su propia barra: web/avatar/ui_ventana.js).
function crearPanelChat(anf = anfitrionChat(), opciones = {}) {

  const panel = document.createElement('div');
  panel.id = 'chat-panel';
  panel.innerHTML = `
    <div id="chat-header">
      <div id="chat-modeselect">
        <button data-modo="ia" class="activo" type="button">IA</button>
        <button data-modo="eco" type="button">Eco</button>
      </div>
      <div id="chat-header-actions">
        <button id="chat-modelo" class="chat-btn-texto" type="button" title="Elegir el modelo del avatar">Modelo ▾</button>
        <button id="chat-baile" class="chat-btn-texto" type="button" title="Activar o desactivar el modo baile">Bailar</button>
        <button id="chat-voz" type="button" title="Silenciar voz">🔊</button>
        <button id="chat-reset" type="button" title="Limpiar conversación">🗑</button>
      </div>
    </div>
    <div id="chat-modelos" hidden></div>
    <div id="chat-messages"></div>
    <div id="chat-status"></div>
    <div id="chat-inputbar">
      <div id="chat-paleta"></div>
      <input id="chat-input" type="text" placeholder="Escríbele algo a ${NOMBRE_PERSONAJE}... (/ para comandos)" autocomplete="off">
      <button id="chat-gestos" type="button" title="Gestos y animaciones" aria-label="Gestos y animaciones">
        <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/></svg>
      </button>
      <button id="chat-mic" type="button" title="Toca para hablar (corta solo al callarte) · mantén pulsado para hablar mientras lo sujetas" aria-label="Micrófono">
        <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>
      </button>
      <button id="chat-send" type="button" title="Enviar">➤</button>
    </div>
  `;
  document.body.appendChild(panel);

  const $mensajes = panel.querySelector('#chat-messages');
  const $status   = panel.querySelector('#chat-status');
  const $input    = panel.querySelector('#chat-input');
  const $send     = panel.querySelector('#chat-send');
  const $voz      = panel.querySelector('#chat-voz');
  const $reset    = panel.querySelector('#chat-reset');
  const $modoBtns = panel.querySelectorAll('#chat-modeselect button');
  const $paleta   = panel.querySelector('#chat-paleta');
  const $btnModelo = panel.querySelector('#chat-modelo');
  const $btnBaile  = panel.querySelector('#chat-baile');
  const $modelos   = panel.querySelector('#chat-modelos');
  const $mic       = panel.querySelector('#chat-mic');

  // ── Botón de micrófono ──
  // Toque (< MANTENER_MS): grabación en automático, corta sola al callarse
  // (fin de frase en Python, stt/analisis.py); otro toque mientras graba la
  // corta ya. Mantener: push-to-talk, igual que SUPER+H (ptt_start/ptt_stop).
  const MANTENER_MS = 260;
  let micTimer = null, micMantenido = false;
  $mic.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    e.preventDefault();
    $mic.setPointerCapture(e.pointerId);
    micMantenido = false;
    micTimer = setTimeout(() => {
      micTimer = null;
      micMantenido = true;
      anf.enviar({ tipo: 'ptt_start', origen: 'boton' });
    }, MANTENER_MS);
  });
  const soltarMic = cancelado => {
    if (micTimer) { clearTimeout(micTimer); micTimer = null; if (!cancelado) anf.enviar({ tipo: 'mic_toque' }); }
    else if (micMantenido) { micMantenido = false; anf.enviar({ tipo: 'ptt_stop', origen: 'boton' }); }
  };
  $mic.addEventListener('pointerup', () => soltarMic(false));
  $mic.addEventListener('pointercancel', () => soltarMic(true));
  function pintarMic(est) {
    $mic.classList.toggle('grabando', est === 'escuchando');
    $mic.classList.toggle('transcribiendo', est === 'transcribiendo');
  }

  // ── Selector de modelo (de los dos motores) y modo baile ──
  // Un modelo de la lista trae su motor ("vrm" o "live2d", ver modelos_lista del
  // servidor): elegir uno del otro motor cambia también el motor (la página del
  // avatar se recarga con él, ver aplicarPrefsModelo en ws.js).
  function pedirModelo(ruta) {
    const m = anf.modelos().find(x => x.ruta === ruta);
    const cambios = m?.motor === 'live2d' ? { motor: 'live2d', live2d: ruta } : { motor: 'vrm', vrm: ruta };
    if (!anf.enviar({ tipo: 'prefs_set', seccion: 'modelo', cambios })) { agregarSistema('Sin conexión con el servidor.'); return; }
    $modelos.hidden = true;
    $btnModelo.classList.remove('activo');
  }
  function pintarModelos() {
    $modelos.innerHTML = '';
    const lista = anf.modelos();
    if (!lista.length) { $modelos.textContent = 'No hay modelos en models/vrm/ ni en models/live2d/.'; return; }
    for (const [motor, titulo] of [['vrm', '3D (VRM)'], ['live2d', 'Live2D']]) {
      const delMotor = lista.filter(m => (m.motor ?? 'vrm') === motor);
      if (!delMotor.length) continue;
      $modelos.appendChild(Object.assign(document.createElement('div'), { className: 'modelo-grupo', textContent: titulo }));
      for (const m of delMotor) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'modelo-item' + (m.ruta === anf.modeloActivo() ? ' activo' : '');
        b.textContent = motor === 'vrm'
          ? `${m.titulo} — ${m.autor}${m.credito ? ' (crédito)' : ''} · VRM ${m.version ?? '?'}`
          : m.titulo;
        b.title = m.ruta;
        b.onclick = () => pedirModelo(m.ruta);
        $modelos.appendChild(b);
      }
    }
  }
  $btnModelo.addEventListener('click', () => {
    $modelos.hidden = !$modelos.hidden;
    $btnModelo.classList.toggle('activo', !$modelos.hidden);
    if (!$modelos.hidden) { pintarModelos(); anf.pedirModelos(); }
  });
  $btnBaile.addEventListener('click', () => anf.setBaile(!anf.baile()));
  $btnBaile.classList.toggle('activo', anf.baile());

  let modoActivo = 'ia';
  let esperandoRespuesta = false;
  let burbujaRemActual = null; // <div> de la respuesta en curso (streaming), o null
  // Arranca en true — el backend también arranca con la voz activa por
  // defecto (ver rem_avatar_server._chat_voz_activa), este botón es para
  // silenciarla, no para tener que prenderla primero. Puramente local: a
  // diferencia del modo, no hay confirmación del backend ni sincronización
  // con el REPL — "voz on|off" del REPL controla SUS PROPIOS turnos, este
  // botón los del panel (ver CLAUDE.md, "Voz en la ventana de chat").
  let vozActiva = true;

  function alFondo() { $mensajes.scrollTop = $mensajes.scrollHeight; }
  let historialPintado = false;

  function agregarBurbuja(texto, clase) {
    const div = document.createElement('div');
    div.className = `msg ${clase}`;
    div.textContent = texto;
    $mensajes.appendChild(div);
    alFondo();
    return div;
  }

  function agregarSistema(texto) {
    agregarBurbuja(texto, 'sistema');
  }
  // Un aviso que hay que ver (no una nota): más visible que la línea de sistema.
  function agregarAviso(texto) {
    agregarBurbuja(texto, 'aviso');
  }

  // Confirmación de una acción que la requiere (ver acciones.py,
  // TOOLS_QUE_CONFIRMAN — hoy solo apagar_pc). Burbuja de sistema con dos
  // botones; al elegir cualquiera se deshabilitan los dos (no se puede
  // responder dos veces al mismo pedido) y se manda accion_confirmar_resp.
  // Si expira del lado del servidor (_CONFIRMACION_TIMEOUT_S) el turno ya se
  // canceló solo — esta burbuja queda inerte, sin nada que limpiarla, pero
  // tampoco hace daño: un click tardío ya no tiene a quién llegarle
  // (_confirmacion_pendiente ya no existe del lado de Python).
  function agregarConfirmacion(nombre, descripcion) {
    const div = document.createElement('div');
    div.className = 'msg sistema';
    const p = document.createElement('div');
    p.textContent = descripcion;
    div.appendChild(p);
    const btns = document.createElement('div');
    btns.style.marginTop = '6px';
    const responder = (ok) => {
      btnSi.disabled = true;
      btnNo.disabled = true;
      anf.enviar({ tipo: 'accion_confirmar_resp', ok });
    };
    const btnSi = document.createElement('button');
    btnSi.textContent = 'Sí';
    btnSi.onclick = () => responder(true);
    const btnNo = document.createElement('button');
    btnNo.textContent = 'No';
    btnNo.style.marginLeft = '8px';
    btnNo.onclick = () => responder(false);
    btns.appendChild(btnSi);
    btns.appendChild(btnNo);
    div.appendChild(btns);
    $mensajes.appendChild(div);
    alFondo();
  }

  function setEstadoUI(texto, clase) {
    $status.textContent = texto || '';
    $status.className = clase || '';
  }

  function actualizarInputHabilitado() {
    $input.disabled = esperandoRespuesta;
    $send.disabled = esperandoRespuesta;
  }

  // ═══════════════════════════════════════════════════
  // COMANDOS "/" — se resuelven ENTEROS en el frontend
  // ═══════════════════════════════════════════════════
  // Nunca salen por el WebSocket: el registro de clips solo lo conoce esta
  // página, así que un comando no genera chat_message ni turno del LLM.
  //
  // Cada comando: {descripcion, listar()?, ejecutar(arg)}. listar() (opcional)
  // es lo que hace que la paleta tenga un segundo nivel — devuelve
  // [{valor, titulo, desc}]. Un solo argumento posicional a propósito: no hace
  // falta un parser genérico de flags para lo que se necesita acá.

  const COMANDOS = {
    modelo: {
      descripcion: 'Cambiar de modelo (3D o Live2D)',
      listar() {
        return anf.modelos().map(m => ({ valor: m.ruta, titulo: m.titulo, grupo: m.motor === 'live2d' ? 'Live2D' : '3D (VRM)',
                                         desc: (m.autor || '') + (m.ruta === anf.modeloActivo() ? ' · actual' : '') }));
      },
      ejecutar(arg) {
        const f = (arg || '').trim().toLowerCase();
        const lista = anf.modelos();
        const hit = lista.find(m => m.ruta.toLowerCase() === f || m.titulo.toLowerCase() === f || m.archivo.toLowerCase().startsWith(f));
        if (!f || !hit) { agregarSistema(`Modelos: ${lista.map(m => m.archivo).join(', ') || 'ninguno'}`); return; }
        pedirModelo(hit.ruta);
      },
    },
    bailar: {
      descripcion: 'Activar/desactivar el modo baile',
      ejecutar() { anf.setBaile(!anf.baile()); },
    },
    animaciones: {
      descripcion: 'Disparar un clip de animación',
      listar() {
        return anf.clips().map(c => ({
          valor: c.nombre,
          titulo: c.etiqueta,
          grupo: c.grupo,
          desc: c.giraCuerpo ? 'gira el cuerpo' : '',
        }));
      },
      ejecutar(arg) {
        const disponibles = anf.clips();
        if (disponibles.length === 0) {
          agregarSistema('No hay clips de animación cargados.');
          return;
        }
        const f = (arg || '').trim().toLowerCase();
        if (!f) { agregarSistema('Uso: /animaciones <nombre>'); return; }
        const hit = disponibles.find(c => c.nombre.toLowerCase() === f)
                 ?? disponibles.find(c => c.etiqueta.toLowerCase() === f)
                 ?? disponibles.find(c => c.etiqueta.toLowerCase().includes(f));
        if (!hit) { agregarSistema(`No hay ninguna animación que coincida con "${arg}".`); return; }
        anf.dispararClip(hit.nombre);
      },
    },
  };

  // ── Paleta ────────────────────────────────────────────────────────────
  let palAbierta = false;
  let palItems = [];      // [{valor, titulo, desc}]
  let palSel = 0;
  let palNivel = 'raiz';  // 'raiz' o el nombre del comando cuyo argumento se elige

  // "/" SOLO como primer carácter: "a/b" no abre nada. Devuelve null si el
  // texto no es un comando.
  function parsearEntrada(v) {
    if (!v.startsWith('/')) return null;
    const m = v.match(/^\/([^\s]*)(\s([\s\S]*))?$/);
    if (!m) return null;
    return { comando: m[1], tieneArg: m[2] !== undefined, arg: m[3] ?? '' };
  }

  function cerrarPaleta() {
    palAbierta = false;
    palItems = [];
    $paleta.style.display = 'none';
    $paleta.innerHTML = '';
  }

  // Ayuda de la lista de gestos (botón ✦ o /animaciones): cómo pedírselos sin la
  // lista. Con un modelo Live2D el chat entiende el nombre del gesto (herramienta
  // hacer_gesto del servidor); con el 3D, solo saludar y bailar.
  function ayudaGestos() {
    const live2d = /\.(model3\.json|koro\.bin)$/i.test(anf.modeloActivo?.() ?? '');
    return live2d
      ? `También puedes pedírselo por el chat o con la voz: «haz un gesto», «salúdame» o por su nombre («asiente», «ponte las gafas»…).`
      : `También puedes pedirle por el chat o con la voz «salúdame» o «baila».`;
  }

  function pintarPaleta() {
    $paleta.innerHTML = '';
    if (palNivel === 'animaciones') {
      const a = document.createElement('div');
      a.className = 'pal-ayuda';
      a.textContent = ayudaGestos();
      $paleta.appendChild(a);
    }
    if (palItems.length === 0) {
      const v = document.createElement('div');
      v.className = 'pal-vacio';
      v.textContent = 'Sin coincidencias';
      $paleta.appendChild(v);
      return;
    }
    palItems.forEach((it, i) => {
      // Cabecera de grupo (categoría) al cambiar: no es un ítem, no se selecciona.
      if (it.grupo && it.grupo !== palItems[i - 1]?.grupo) {
        const g = document.createElement('div');
        g.className = 'pal-grupo';
        g.textContent = it.grupo;
        $paleta.appendChild(g);
      }
      const fila = document.createElement('div');
      fila.className = 'pal-item' + (i === palSel ? ' sel' : '');
      const n = document.createElement('span');
      n.className = 'pal-nombre';
      n.textContent = it.titulo;
      fila.appendChild(n);
      if (it.desc) {
        const d = document.createElement('span');
        d.className = 'pal-desc';
        d.textContent = it.desc;
        fila.appendChild(d);
      }
      // mousedown, no click: preventDefault evita que el input pierda el foco,
      // así el flujo de dos niveles sigue siendo tecleable sin volver a clickear.
      fila.addEventListener('mousedown', e => { e.preventDefault(); elegir(i); });
      $paleta.appendChild(fila);
    });
    const sel = $paleta.querySelector('.pal-item.sel');
    if (sel) sel.scrollIntoView({ block: 'nearest' });
  }

  function actualizarPaleta() {
    const p = parsearEntrada($input.value);
    if (!p) { cerrarPaleta(); return; }
    const cmd = COMANDOS[p.comando];
    if (p.tieneArg && cmd && cmd.listar) {
      palNivel = p.comando;
      const f = p.arg.trim().toLowerCase();
      palItems = cmd.listar().filter(i =>
        !f || i.titulo.toLowerCase().includes(f) || i.valor.toLowerCase().includes(f)
           || (i.grupo ?? '').toLowerCase().includes(f));
    } else {
      palNivel = 'raiz';
      const f = p.comando.toLowerCase();
      palItems = Object.entries(COMANDOS)
        .filter(([n]) => n.toLowerCase().startsWith(f))
        .map(([n, c]) => ({ valor: n, titulo: '/' + n, desc: c.descripcion }));
    }
    palSel = 0;
    palAbierta = true;
    $paleta.style.display = '';
    pintarPaleta();
  }

  function elegir(i) {
    const it = palItems[i];
    if (!it) return;
    if (palNivel === 'raiz') {
      // Primer nivel: deja el comando escrito y pasa a listar sus argumentos.
      $input.value = `/${it.valor} `;
      $input.focus();
      if (COMANDOS[it.valor]?.listar) actualizarPaleta();
      else cerrarPaleta();
      return;
    }
    COMANDOS[palNivel]?.ejecutar(it.valor);
    $input.value = '';
    cerrarPaleta();
    $input.focus();
  }

  // Texto que empieza por "/" — se resuelve acá y NUNCA se manda al backend.
  function ejecutarComandoTexto(texto) {
    const p = parsearEntrada(texto);
    const cmd = p && COMANDOS[p.comando];
    if (!cmd) { agregarSistema(`Comando desconocido: ${texto}`); return; }
    cmd.ejecutar(p.arg);
  }

  $input.addEventListener('input', actualizarPaleta);

  // Botón ✦ de la caja: abre (o cierra) la lista de gestos y animaciones.
  panel.querySelector('#chat-gestos').addEventListener('click', () => {
    if (palAbierta && palNivel === 'animaciones') { $input.value = ''; cerrarPaleta(); }
    else { $input.value = '/animaciones '; actualizarPaleta(); }
    $input.focus();
  });

  function enviarMensaje() {
    const texto = $input.value.trim();
    if (!texto || esperandoRespuesta) return;
    // Un comando "/" se resuelve entero en el frontend: ni chat_message ni
    // turno del LLM. Va antes del chequeo de WS a propósito — /animaciones
    // funciona aunque el socket esté caído, no necesita backend.
    if (texto.startsWith('/')) {
      ejecutarComandoTexto(texto);
      $input.value = '';
      cerrarPaleta();
      return;
    }
    if (!anf.enviar({ tipo: 'chat_message', texto })) {
      agregarSistema(`Sin conexión con ${NOMBRE_PERSONAJE} — reintentando...`);
      return;
    }
    agregarBurbuja(texto, 'user');
    opciones.alEnviar?.(texto);
    $input.value = '';
    esperandoRespuesta = true;
    burbujaRemActual = null;
    actualizarInputHabilitado();
    setEstadoUI(`${NOMBRE_PERSONAJE} está pensando…`, 'pensando');
  }

  $send.addEventListener('click', enviarMensaje);
  $input.addEventListener('keydown', e => {
    // La paleta se atiende PRIMERO y en el MISMO listener que el envío: así
    // el preventDefault de Enter llega seguro antes de enviarMensaje(), sin
    // depender del orden en que se hayan registrado los handlers.
    if (palAbierta) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (palItems.length) { palSel = (palSel + 1) % palItems.length; pintarPaleta(); }
        return;
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (palItems.length) { palSel = (palSel - 1 + palItems.length) % palItems.length; pintarPaleta(); }
        return;
      }
      if (e.key === 'Enter' || e.key === 'Tab') {
        // Con la paleta abierta Enter SELECCIONA, nunca envía — ni siquiera
        // cuando no hay coincidencias (si no, un "/anim" a medio escribir se
        // le mandaría al LLM).
        e.preventDefault();
        elegir(palSel);
        return;
      }
      if (e.key === 'Escape') { e.preventDefault(); cerrarPaleta(); return; }
    }
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviarMensaje(); }
  });

  $modoBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      const modo = btn.dataset.modo;
      if (modo === modoActivo) return;
      anf.enviar({ tipo: 'cambiar_modo', modo });
    });
  });

  // Interruptor de voz — equivalente a "voz on|off" del REPL, para poder
  // silenciar el panel sin cerrar la ventana. Optimista (no espera
  // confirmación del backend, a diferencia del modo): un simple on/off no
  // puede fallar, y esto es puramente local al panel — no hay "voz_actual"
  // que sincronizar con nadie más.
  function pintarVoz() {
    $voz.textContent = vozActiva ? '🔊' : '🔇';
    $voz.title = vozActiva ? 'Silenciar voz' : 'Activar voz';
  }
  function alternarVoz() {
    vozActiva = !vozActiva;
    pintarVoz();
    anf.enviar({ tipo: 'voz', activa: vozActiva });
  }
  $voz.addEventListener('click', alternarVoz);

  function borrar() {
    anf.enviar({ tipo: 'reset' });
    $mensajes.innerHTML = '';
    burbujaRemActual = null;
    esperandoRespuesta = false;
    actualizarInputHabilitado();
    setEstadoUI('', '');
  }
  $reset.addEventListener('click', borrar);

  // Llamado desde el WebSocket de la página (web/avatar/ws.js o chat_remoto.js) — traduce los
  // tipos del protocolo de chat a cambios concretos del panel.
  window.__remChat = {
    onDelta(fragmento) {
      if (!burbujaRemActual) {
        burbujaRemActual = agregarBurbuja('', 'rem');
        setEstadoUI(`${NOMBRE_PERSONAJE} está hablando…`, 'hablando');
      }
      burbujaRemActual.textContent += fragmento;
      alFondo();
    },
    onDone() {
      esperandoRespuesta = false;
      burbujaRemActual = null;
      actualizarInputHabilitado();
      setEstadoUI('', '');
    },
    onError(mensaje) {
      esperandoRespuesta = false;
      burbujaRemActual = null;
      actualizarInputHabilitado();
      setEstadoUI('', '');
      agregarSistema(`⚠ ${mensaje}`);
    },
    // La conversación que traía el modo anterior (cambio ventana <-> escritorio,
    // ver rem_avatar_server.recuperar_conversacion): una vez, al conectar.
    onHistorial(mensajes) {
      if (historialPintado || !mensajes.length) return;
      historialPintado = true;
      agregarSistema(`Conversación del modo anterior (${mensajes.length} mensajes)`);
      for (const m of mensajes) agregarBurbuja(m.texto, m.rol === 'user' ? 'user' : 'rem');
    },
    // Quién respondió el turno (servidor: _avisar_llm_turno). Solo se nota si
    // fue el modelo local de respaldo: una línea de sistema, sin interrumpir;
    // el motivo completo, en el title.
    onLlmTurno(d) {
      if (!d || !d.respaldo) return;
      const m = String(d.motivo || '');
      const porque = m.startsWith('429') ? 'límite de uso de Groq'
        : m === 'sin red' ? 'sin red'
        : m.startsWith('timeout') ? 'Groq no respondió'
        : m.startsWith('red') ? 'sin conexión con Groq' : 'Groq no disponible';
      const div = agregarBurbuja(`↺ Respondió el modelo local (${porque})`, 'sistema');
      div.classList.add('respaldo');
      if (m) div.title = m;
    },
    onModoActual(modo) {
      const cambioReal = modo !== modoActivo;
      modoActivo = modo;
      $modoBtns.forEach(b => b.classList.toggle('activo', b.dataset.modo === modo));
      if (cambioReal) {
        $mensajes.innerHTML = '';
        agregarSistema(`Modo: ${modo === 'ia' ? 'IA' : 'Eco'}`);
      }
    },
    // Lo llama _intentarLanzarClipEnEspera() cuando por fin sale un clip que
    // estaba esperando a que Rem terminara de hablar.
    onSistema(texto) { agregarSistema(texto); },
    onModeloCargado(ruta, titulo, autor) {
      agregarSistema(`Modelo: ${titulo}${autor ? ` — ${autor}` : ''}`);
      if (!$modelos.hidden) pintarModelos();
    },
    onModelos() { if (!$modelos.hidden) pintarModelos(); },
    onModoBaile(on) { $btnBaile.classList.toggle('activo', on); },
    // El servidor difunde la voz al cambiar (también desde el menú del avatar).
    onVozActual(activa) { vozActiva = !!activa; pintarVoz(); },
    onClipLanzado(archivo, etiqueta) {
      agregarSistema(`▶ ${etiqueta ?? (window.motor?.etiquetaClip(archivo) ?? archivo)}`);
    },
    // Push-to-talk (ver rem_avatar_server, "Push-to-talk"). La transcripción
    // entra como un mensaje del usuario y el turno arranca solo ~1s después.
    onPttEstado(est, detalle) {
      pintarMic(est);
      if (est === 'escuchando')          setEstadoUI('🎙 Escuchando…', 'pensando');
      else if (est === 'transcribiendo') setEstadoUI('Transcribiendo…', 'pensando');
      // Hablar mientras Yoru habla no abre el micrófono (no se graba a sí
      // misma): que se note, no una línea gris que se pierde.
      else if (est === 'ignorado')       { setEstadoUI('', ''); agregarAviso(`🎙 No te escuché: ${detalle}. Vuelve a intentarlo cuando termine.`); }
      else {
        if (!esperandoRespuesta) setEstadoUI('', '');
        // Un "stop" sin grabación (p. ej. el bindrt de soltar Super) no es noticia.
        if (detalle && detalle !== 'no estaba grabando') agregarSistema(`🎙 ${detalle}`);
      }
    },
    // Veredicto de la grabación (stt/analisis.py): siempre se ve, también el
    // "voz detectada", para saber qué pasó con lo que se dijo.
    onMicVeredicto(veredicto, mensaje) {
      if (veredicto !== 'enviar' && !esperandoRespuesta) setEstadoUI('', '');
      agregarSistema(mensaje);
    },
    onConversacion(activa, motivo) {
      agregarSistema(activa ? '🎙 Modo conversación: cuando termine de hablar te vuelvo a escuchar.'
                            : `🎙 Fin del modo conversación${motivo ? ` (${motivo})` : ''}.`);
    },
    onTranscripcion(texto) {
      agregarBurbuja(texto, 'user');
      esperandoRespuesta = true;
      burbujaRemActual = null;
      actualizarInputHabilitado();
      setEstadoUI(`${NOMBRE_PERSONAJE} está pensando…`, 'pensando');
    },
    // Una tool que requiere confirmación (ver acciones.py) está esperando
    // sí/no del panel antes de ejecutarse — ver _pedir_confirmacion_accion
    // en rem_avatar_server.py.
    onAccionConfirmar(nombre, descripcion) {
      agregarConfirmacion(nombre, descripcion);
    },
  };

  cerrarPaleta();   // arranca oculta
  $input.focus();

  return {
    panel, inputbar: panel.querySelector('#chat-inputbar'), input: $input, listaModelos: $modelos,
    mensajes: $mensajes,
    modo: () => modoActivo, voz: () => vozActiva, esperando: () => esperandoRespuesta,
    cambiarModo(m) { if (m !== modoActivo) anf.enviar({ tipo: 'cambiar_modo', modo: m }); },
    alternarVoz, borrar,
    alternarModelos(abrir = $modelos.hidden) {
      $modelos.hidden = !abrir;
      $btnModelo.classList.toggle('activo', abrir);
      if (abrir) { pintarModelos(); anf.pedirModelos(); }
      return abrir;
    },
    alternarBaile() { anf.setBaile(!anf.baile()); },
    sistema: agregarSistema,
  };
}
