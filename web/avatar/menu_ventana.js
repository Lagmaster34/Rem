// web/avatar/menu_ventana.js — menú del clic derecho del modo VENTANA (el del
// escritorio vive en escritorio_ui.js, con más opciones). Script clásico:
// comparte el ámbito global con el resto de web/avatar/ (ver web/avatar/README.md).
//
// Solo sobre la escena: dentro del historial y la burbuja de entrada se deja el menú de WebKit
// (copiar y pegar). preventDefault() en el evento contextmenu cancela el menú
// de WebKit; el de la página se monta con las mismas clases que el del
// escritorio (web/avatar/escritorio.css, que ya se carga en todos los modos).
// Acciones por el WebSocket ({tipo:'app'}): las hace rem_chat.py.
"use strict";

function crearMenuVentana() {
  const raiz = document.createElement('div');
  raiz.id = 'esc-raiz';
  raiz.innerHTML = '<div id="esc-menu" class="esc-ui" hidden></div>';
  document.body.appendChild(raiz);
  const menu = raiz.querySelector('#esc-menu');
  let subAbierto = null;   // 'modo' | 'avatar' | 'voz' | null

  const enviar = obj => {
    if (_ws?.readyState === WebSocket.OPEN) { _ws.send(JSON.stringify({ tipo: 'app', ...obj })); return true; }
    console.warn('[Menú] sin conexión con el servidor: la acción no se manda');
    return false;
  };

  function boton(clase, texto, alPulsar, desactivado = false) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = clase;
    b.innerHTML = '<span class="esc-txt"></span>';
    b.querySelector('.esc-txt').textContent = texto;
    if (desactivado) b.disabled = true;
    else b.onclick = alPulsar;
    return b;
  }

  // Avatar ▸ 3D / Live2D: los modelos de los dos motores (lista de ws.js, _modelosLista);
  // el del otro motor cambia también el motor (la página se recarga con él).
  function pintarAvatar() {
    const lista = document.createElement('div');
    lista.className = 'esc-sub';
    if (!_modelosLista.length) lista.textContent = 'No hay modelos en models/vrm/ ni en models/live2d/.';
    for (const [motorM, titulo] of [['vrm', '3D'], ['live2d', 'Live2D']]) {
      const delMotor = _modelosLista.filter(m => (m.motor ?? 'vrm') === motorM);
      if (!delMotor.length) continue;
      lista.appendChild(Object.assign(document.createElement('div'), { className: 'esc-subgrupo', textContent: titulo }));
      for (const m of delMotor) {
        const actual = m.ruta === MODELO_ACTIVO;
        const cambios = motorM === 'live2d' ? { motor: 'live2d', live2d: m.ruta } : { motor: 'vrm', vrm: m.ruta };
        lista.appendChild(boton('esc-item esc-subitem' + (actual ? ' actual' : ''), m.titulo, () => {
          cerrar();
          if (_ws?.readyState === WebSocket.OPEN) _ws.send(JSON.stringify({ tipo: 'prefs_set', seccion: 'modelo', cambios }));
        }, actual));
      }
    }
    menu.appendChild(lista);
  }

  function pintar() {
    menu.innerHTML = '';
    const av = boton('esc-item' + (subAbierto === 'avatar' ? ' abierto' : ''), 'Avatar', () => {
      subAbierto = subAbierto === 'avatar' ? null : 'avatar';
      if (subAbierto && _ws?.readyState === WebSocket.OPEN) _ws.send(JSON.stringify({ tipo: 'modelos_get' }));
      pintar(); colocar();
    });
    av.insertAdjacentHTML('beforeend', '<span class="esc-flecha">›</span>');
    menu.appendChild(av);
    if (subAbierto === 'avatar') pintarAvatar();
    // Voz ▸ Yoru / Megumin… (solo si hay más de una con sus archivos).
    if (_vocesLista.length > 1) {
      const vz = boton('esc-item' + (subAbierto === 'voz' ? ' abierto' : ''), `Voz: ${nombreVoz()}`, () => {
        subAbierto = subAbierto === 'voz' ? null : 'voz'; pintar(); colocar();
      });
      vz.insertAdjacentHTML('beforeend', '<span class="esc-flecha">›</span>');
      menu.appendChild(vz);
      if (subAbierto === 'voz') {
        const lista = document.createElement('div');
        lista.className = 'esc-sub';
        for (const v of _vocesLista) {
          const actual = v.id === _vozModelo;
          lista.appendChild(boton('esc-item esc-subitem' + (actual ? ' actual' : ''), v.nombre, () => { cerrar(); elegirVoz(v.id); }, actual));
        }
        menu.appendChild(lista);
      }
    }
    // VTubing (vtubing.js): encender/apagar la cámara y, encendido, «Centrar mi cara»
    // (la pose de ahora pasa a ser la de mirar de frente).
    const vt = vtubingEstado();
    menu.appendChild(boton('esc-item', vt.activo ? 'VTubing: apagar la cámara' : 'VTubing: copiar mi cara', () => {
      cerrar();
      const problema = pedirVtubing('alternar');
      if (problema) window.__remChat?.onSistema?.(problema);
    }));
    if (vt.activo) menu.appendChild(boton('esc-item', 'VTubing: centrar mi cara', () => { cerrar(); pedirVtubing('centrar'); }));
    // Lugar y distancia: abre la tarjeta de las dos barras (ui_ventana.js), que mueve
    // a Yoru de lado y la acerca o aleja en directo.
    menu.appendChild(boton('esc-item', `Lugar y distancia… (${Math.round(tamanoModelo() * 100)} %)`, () => {
      cerrar(); window.abrirEncuadreVentana?.();
    }));
    const modo = boton('esc-item' + (subAbierto === 'modo' ? ' abierto' : ''), 'Cambiar de modo', () => {
      subAbierto = subAbierto === 'modo' ? null : 'modo'; pintar(); colocar();
    });
    modo.insertAdjacentHTML('beforeend', '<span class="esc-flecha">›</span>');
    menu.appendChild(modo);
    if (subAbierto === 'modo') {
      const lista = document.createElement('div');
      lista.className = 'esc-sub';
      lista.appendChild(boton('esc-item esc-subitem actual', 'Ventana (actual)', null, true));
      lista.appendChild(boton('esc-item esc-subitem', 'Escritorio', () => { cerrar(); enviar({ accion: 'modo', modo: 'escritorio' }); }));
      menu.appendChild(lista);
    }
    menu.appendChild(boton('esc-item', 'Abrir panel', () => { cerrar(); enviar({ accion: 'panel' }); }));
    menu.appendChild(Object.assign(document.createElement('div'), { className: 'esc-sep' }));
    menu.appendChild(boton('esc-item peligro', 'Cerrar', () => { cerrar(); enviar({ accion: 'cerrar' }); }));
  }

  let en = { x: 0, y: 0 };
  function colocar() {
    const W = window.innerWidth, H = window.innerHeight, w = menu.offsetWidth, h = menu.offsetHeight;
    menu.style.left = `${clamp(en.x, 6, Math.max(6, W - w - 6))}px`;
    menu.style.top = `${clamp(en.y, 6, Math.max(6, H - h - 6))}px`;
  }
  function abrir(x, y) {
    en = { x, y };
    subAbierto = null;
    pintar();
    menu.hidden = false;
    colocar();
    requestAnimationFrame(() => menu.classList.add('visible'));
  }
  function cerrar() {
    menu.classList.remove('visible');
    menu.hidden = true;
  }

  document.addEventListener('contextmenu', e => {
    if (e.target.closest?.('#chat-panel, #vt-entrada')) return;   // ahí, el de WebKit (copiar/pegar)
    e.preventDefault();
    if (e.target.closest?.('#esc-menu')) return;
    abrir(e.clientX, e.clientY);
  });
  document.addEventListener('pointerdown', e => { if (!menu.hidden && !e.target.closest?.('#esc-menu')) cerrar(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') cerrar(); });
  console.log('[Menú] menú del clic derecho (ventana) listo');
}
if (!ES_ESCRITORIO) crearMenuVentana();
