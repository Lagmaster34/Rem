// web/avatar/bucle.js — bucle principal animate() y resize.
// Parte del script del avatar que antes vivía entero dentro de web/rem_avatar.html
// (un solo <script type="module">). Es un script CLÁSICO, no un módulo: todas
// las partes comparten el ámbito global (los let/const/function de nivel
// superior de una se ven desde las demás), igual que cuando eran secciones del
// mismo módulo. Se cargan en orden desde web/rem_avatar.html; three/three-vrm los
// publica antes web/avatar/dependencias.mjs. Ver web/avatar/README.md.
"use strict";

// ═══════════════════════════════════════════════════
// LOOP PRINCIPAL
// ═══════════════════════════════════════════════════
// El frame va dentro de cicloDeFrame() (vigilancia.js, común a los dos motores):
// try/catch con la pila al log, latido "[Bucle] vivo" cada 10 s y aviso de
// "sin frames". Aquí solo lo que es del 3D: el frame y qué hacer si falla seguido.
// Escritorio oculto (motor.pausarDibujo): el bucle se PARA del todo, como el ticker
// del Live2D. Antes solo se dejaba de dibujar y la animación entera (clips, física
// del pelo, mirada) seguía calculándose 60 veces por segundo sin que nadie la viera.
// Al volver, motor.pausarDibujo(false) llama a reanudarBucle().
let _bucleParado = false;
function animate() {
  if (_renderPausado) { _bucleParado = true; return; }
  requestAnimationFrame(animate);
  cicloDeFrame(_frame, _descartarAnimacion);
}
function reanudarBucle() {
  if (!_bucleParado) return;   // nunca dos bucles a la vez
  _bucleParado = false;
  clock.getDelta();            // el tiempo oculto no cuenta como un frame larguísimo
  reiniciarMedidaFrames();     // ni como pocos fps en el próximo "[Bucle] vivo"
  animate();
}

// El mismo fallo en cada frame (p. ej. un clip que rompe la mezcla): se para
// el mixer, se suelta el gesto y el cuerpo vuelve a lo procedural, que no
// depende de ningún clip.
function _descartarAnimacion() {
  console.error(`[Bucle] ${ERRORES_SEGUIDOS_MAX} frames seguidos con error: se descarta la animación `
              + `"${_accionActual?.getClip?.()?.name ?? '?'}" y se vuelve al reposo procedural`);
  try {
    ++_tokenClip;
    _mixer?.stopAllAction();
    _accionActual = _accionAnterior = null;
    _clipPeso = _clipPesoObjetivo = 0;
    _puente = null;
    _gestoActivo = _bailando = _siguienteBaile = false;
    _caraGesto = null;
    vrm?.humanoid?.resetNormalizedPose();
  } catch (e) {
    console.error(`[Bucle] no se pudo descartar la animación: ${e?.message ?? e}`);
  }
}


// Otra hipótesis de un congelamiento: el contexto WebGL perdido (la de la página
// sin frames la vigila vigilancia.js).
renderer.domElement.addEventListener('webglcontextlost', e => {
  e.preventDefault();   // permite que se restaure
  console.error('[Bucle] webglcontextlost: el contexto WebGL se perdió');
});
renderer.domElement.addEventListener('webglcontextrestored', () => console.warn('[Bucle] webglcontextrestored'));

function _frame() {
  const dt = Math.min(clock.getDelta(), 0.05);
  if (_modeloCambioPendiente && !hayVozSonando()) cambiarModelo(_modeloCambioPendiente);
  const t = clock.getElapsedTime();
  if (!vrm) { if (ES_ESCRITORIO) renderer.render(scene, camera); else dibujarVentana(dt, t); return; }

  // Detectar cambio de estado
  if (estado !== prevEstado) {
    if (estado === 'surprised') surprisedSnap = 1.0;
    applySpringConfig();
    sincronizarClipConEstado(); // mapea estado -> clip VRMA (o crossfade a procedural)
    prevEstado = estado;
    // Segunda salida para el clip en espera, además de _avanzarCola(): con la
    // voz del panel apagada NO hay audio, pero el backend igual manda
    // estado='talking' con el primer delta — sin esto, un clip encolado por
    // "está hablando" se quedaba encolado para siempre, porque _avanzarCola()
    // nunca llega a correr. _intentarLanzarClipEnEspera() revalida que no haya
    // voz sonando antes de soltarlo, así que llamarlo de más es inofensivo.
    if (estado !== 'talking') _intentarLanzarClipEnEspera();
  }

  // Decaer snap de sorpresa
  if (surprisedSnap > 0) surprisedSnap = Math.max(0, surprisedSnap - dt * 1.8);

  // ── Sistemas de expresión / parpadeo / mirada / saccades ──
  updateExpressions(dt);
  updateBlink(dt);
  aplicarVisemesPreUpdate(); // vía fallback: expressionManager necesita el valor ANTES de vrm.update()
  updateLook(dt, t);
  updateSaccades(dt);
  // _jawApertura es del frame anterior acá (se recalcula al final de este
  // mismo animate(), en aplicarVisemesPostUpdate) — un frame de atraso es
  // imperceptible para algo tan lento como _hablaEnergia.
  actualizarHablaEnergia(dt);

  // ── Pose de cuerpo: clip VRMA, procedural, o mezcla de los dos ──
  // Reemplaza el bloque de pose procedural inline + el giro de bailarina a
  // mano. Ver "ANIMACIÓN POR CLIPS VRMA" más arriba: cuando hay un clip
  // activo lo aplica el mixer y la respiración/mirada van encima; si no,
  // corre aplicarCuerpoProcedural() tal cual antes.
  actualizarAnimacionClips(dt, t);

  // Escritorio: inclinación al arrastrar (antes de vrm.update, así el pelo y
  // la falda reaccionan al vaivén), región de clic y botones/burbuja.
  if (ES_ESCRITORIO) {
    actualizarEscritorioFisica(dt);    // la inclinación, en números (escritorio_ui.js, común)
    aplicarEscritorioVrm(dt);          // ... aplicada al VRM, y la pose de colgada (escritorio_vrm.js)
    actualizarEscritorioInterfaz();    // región de clic, botones, menú y burbuja (común)
  }

  vrm.update(dt); // spring bones + morphs internos del VRM — después de posar los huesos

  // Remedir con huesos ahora que el modelo ya se posó al menos un frame
  // (no en el mismo frame de la carga, donde el esqueleto podía no reflejar
  // la pose real todavía).
  if (_medirHuesosPendiente) {
    _medirHuesosPendiente = false;
    vrm.scene.updateMatrixWorld(true); // asegurar matrices de mundo frescas para getWorldPosition
    // Escritorio: también el medio cuerpo, para fijar/soltar en vivo sin
    // volver a medir (ver aplicarMedidaEncuadre en escena.js).
    const entera = medirAlturaHuesos();
    const media = ES_ESCRITORIO ? medirMedioCuerpo() : null;
    if (entera) _medidaEntera = entera;
    if (media) _medidaMedia = media;
    if (entera || media) {
      console.log(`[Encuadre] altura Box3=${_modeloAlturaBox3.toFixed(3)}u  huesos=${entera?.altura.toFixed(3) ?? '?'}u`
                + (media ? `  medio cuerpo=${media.altura.toFixed(3)}u` : '') + (FIJADO ? ' (fijado: medio cuerpo)' : ''));
      aplicarMedidaEncuadre(); // vuelve a fijar z/position.y — su propio log muestra el z resultante
    }
    // Recién ahora, con la pose de reposo aplicada y el encuadre definitivo,
    // se muestra el modelo (nace oculto, ver la carga del VRM).
    vrm.scene.visible = true;
  }

  // Visemes (vía vrc.*) + jaw: DESPUÉS de vrm.update(), porque expressionManager
  // escribe cero en SUS morphs en cada update() y borraría lo que hubiéramos
  // puesto ahí (por eso la vía de fallback se aplica ANTES, ver aplicarVisemesPreUpdate).
  aplicarVisemesPostUpdate(dt);

  // Ventana: interfaz que sigue a la cabeza (nubes) y la escena pintada.
  if (!ES_ESCRITORIO) { actualizarUiVentana(dt); dibujarVentana(dt, t); }
  else if (!_renderPausado) renderer.render(scene, camera);
}
animate();

// ═══════════════════════════════════════════════════
// RESIZE
// ═══════════════════════════════════════════════════
window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  aplicarTamanoRender();
  // anchorX/anchorY son fracciones normalizadas — se preservan solas. Solo hay
  // que recalcular a qué coordenada de mundo corresponden con el nuevo aspect
  // (en ventana, también dónde cae el suelo del fondo pintado).
  recalcularEncuadre();
});
