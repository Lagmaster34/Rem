// web/avatar/config.js — modo (ventana/escritorio, y fijado), CONFIG centralizada y selección de modelo.
// Parte del script del avatar que antes vivía entero dentro de web/rem_avatar.html
// (un solo <script type="module">). Es un script CLÁSICO, no un módulo: todas
// las partes comparten el ámbito global (los let/const/function de nivel
// superior de una se ven desde las demás), igual que cuando eran secciones del
// mismo módulo. Se cargan en orden desde web/rem_avatar.html; three/three-vrm los
// publica antes web/avatar/dependencias.mjs. Ver web/avatar/README.md.
"use strict";


// Dos modos, elegidos por ?modo= (lo arma rem_avatar_server.url_avatar() según
// rem_chat.py --modo), nunca los dos a la vez:
//   ventana (default): ventana GTK decorada y opaca, avatar de cuerpo entero
//     sobre el suelo synthwave + panel de chat a la derecha + clips VRMA.
//   escritorio: layer surface transparente con el avatar, que se arrastra por
//     el escritorio (rem_chat.py --modo escritorio). Mismo núcleo que la
//     ventana (clips, director) sin suelo ni panel: el chat va en una ventana
//     aparte. Ver CONFIG.escritorio y web/avatar/escritorio_ui.js.
//     FIJADO en la esquina (?fijo=1, o «Fijar en la esquina» del menú, en vivo;
//     es el antiguo modo overlay, fusionado el 2026-11-10): sin arrastre, a
//     medio cuerpo (CONFIG.fijo), con una caja de texto (web/avatar/overlay_ui.js)
//     y solo los clips que caben en ese encuadre (clipAptoFijo). ?modo=overlay
//     es un alias de escritorio fijado.
const _PARAMS_URL = new URLSearchParams(location.search);
const MODO = (m => ['overlay', 'escritorio'].includes(m) ? 'escritorio' : 'ventana')(_PARAMS_URL.get('modo'));
const ES_ESCRITORIO = MODO === 'escritorio';
const ES_TRANSPARENTE = ES_ESCRITORIO;   // canvas con alfa, sin suelo
let FIJADO = ES_ESCRITORIO && (_PARAMS_URL.get('fijo') === '1' || _PARAMS_URL.get('modo') === 'overlay');
// Fijado: px transparentes a cada lado del cuadro de Yoru (config.toml [overlay]
// aire_lateral, escalado por el tamaño) para los codos de los clips con los
// brazos abiertos. El encuadre y la caja de texto usan el cuadro sin el aire.
let AIRE_FIJO = FIJADO ? Math.max(0, Number(_PARAMS_URL.get('aire')) || 0) : 0;
// Nombre del personaje para los textos de la interfaz: lo manda el backend en la
// URL (personalidad.NOMBRE_PERSONAJE, vía rem_avatar_server.url_avatar()).
const NOMBRE_PERSONAJE = new URLSearchParams(location.search).get('personaje') || 'Yoru';
console.log(`[Modo] ${MODO}${FIJADO ? ' (fijado en la esquina)' : ''}`);

// ═══════════════════════════════════════════════════
// CONFIGURACIÓN CENTRALIZADA
// ═══════════════════════════════════════════════════
// Visemas de un modelo de VRoid por el NOMBRE real de sus morphs de boca
// (Fcl_MTH_A/I/U/E/O; idx = su posición en los VRoid actuales, solo respaldo).
// Las mismas proporciones que la autodetección por vocales (_VISEMAS_POR_VOCAL
// en cara.js, afinada a ojo): las 5 vocales 1:1, las consonantes como un poco
// de "i" o "a", y sil/pp con la boca cerrada (sin morph).
const _MTH = (letra, idx, peso) => ({ morph: `Fcl_MTH_${letra}`, idx, peso });
const VISEMAS_VROID = {
  'vrc.v_sil': [], 'vrc.v_pp': [],
  'vrc.v_aa': [_MTH('A', 39, 1)], 'vrc.v_e': [_MTH('E', 42, 1)], 'vrc.v_ih': [_MTH('I', 40, 1)],
  'vrc.v_oh': [_MTH('O', 43, 1)], 'vrc.v_ou': [_MTH('U', 41, 1)],
  'vrc.v_ff': [_MTH('I', 40, 0.3)], 'vrc.v_dd': [_MTH('I', 40, 0.2)], 'vrc.v_nn': [_MTH('I', 40, 0.2)],
  'vrc.v_ss': [_MTH('I', 40, 0.3)], 'vrc.v_th': [_MTH('I', 40, 0.2)], 'vrc.v_kk': [_MTH('A', 39, 0.3)],
  'vrc.v_rr': [_MTH('I', 40, 0.25)], 'vrc.v_ch': [_MTH('I', 40, 0.4)],
};

const CONFIG = {
  // z/position.y del modelo ya no son constantes fijas: recalcularEncuadre() las
  // deriva de la altura real medida del modelo (Box3) + estas anclas normalizadas.
  camera:  { fov: 28 },
  // Modo ventana: el avatar ocupa toda la ventana y se apoya en el suelo del
  // fondo pintado (ver CONFIG.escena). Lo de abajo solo lo usa el encuadre de
  // respaldo de escritorio (recalcularEncuadre); la ventana usa CONFIG.escena.
  pet:     {
    anchorY: 0.55,           // altura de reposo, fracción de pantalla (0=arriba, 1=abajo)
    anchorX: 0.5,
    alturaPantalla: 0.65,   // el modelo ocupa esta fracción del alto visible
  },
  // Escena pintada del modo ventana (web/avatar/escena_ventana.js): fondo del
  // cuarto (noche / atardecer), luces a juego, sombra de contacto, parallax y
  // post-procesado. Las posiciones se dan en fracciones de la IMAGEN (u: 0 =
  // izquierda; v: 0 = ARRIBA), así sobreviven a cualquier tamaño de ventana.
  escena: {
    fondos: {
      noche:     '/web/fondos/cuarto_noche.jpg',
      atardecer: '/web/fondos/cuarto_atardecer.jpg',
    },
    atardecerDesde: 17, atardecerHasta: 19,   // horas locales [desde, hasta): atardecer; el resto, noche
    fundidoS: 2.5,                            // fundido entre los dos fondos (y sus luces)
    // Dónde pisa Yoru en la imagen, y cuánto mide (hueso head a los pies,
    // sin pelo) en fracción del alto de la imagen.
    pies: { u: 0.47, v: 0.885 },
    alturaImagen: 0.50,
    // Horizonte del cuadro (donde convergen las tablas del suelo, a la altura del
    // alféizar) y su punto de fuga horizontal. Acercarla o alejarla (Distancia ▸,
    // preferencia avatar.tamanos) la mueve por el suelo con perspectiva: a f veces el
    // tamaño, sus pies quedan a f veces la distancia al horizonte (ver piesEscena(), ws.js).
    horizonte: { u: 0.5, v: 0.44 },
    tobilloSobreSuelo: 0.05,   // el hueso del pie es el tobillo: la suela queda esta fracción de la altura más abajo
    camaraPitchGrados: 7,      // la cámara mira un poco hacia abajo, como la del cuadro
    zoomFondo: 1.03,           // margen para el parallax (el fondo nunca enseña su borde)
    parallax: {
      amp: 0.0045,             // desplazamiento máximo del fondo, fracción de la imagen
      derivaAmp: 0.0025,       // sin mover el ratón: deriva lenta
      derivaPeriodoS: 47,
      quietoS: 4,              // sin mover el ratón tanto tiempo, pasa a la deriva
      suavizado: 1.6,          // 1/s
    },
    // Sombra de contacto: halo bajo los dos pies (radio, en fracción de la
    // altura del modelo; achatado = alto/ancho) y núcleo bajo cada pie.
    sombra: { fuerza: 0.7, radio: 0.2, achatado: 0.24, radioPie: 0.075, fuerzaPie: 0.55, altoDesvanece: 0.18 },
    // Luces del modelo y color del post-procesado de cada fondo. Noche: luz
    // fría de los monitores (a la izquierda) + lámpara cálida (derecha). Atardecer: luz dorada lateral (ventana).
    luces: {
      noche: {
        ambient: { color: 0x8c84b4, intensity: 0.85 },
        key:     { color: 0xaab4ff, intensity: 1.0, pos: [-2.2, 1.6, 1.6] },    // monitores
        fill:    { color: 0xffae6a, intensity: 1.05, pos: [2.4, 1.2, 0.8] },    // lámpara
        rim:     { color: 0xb59cff, intensity: 0.55, pos: [0.5, 2.2, -2] },     // luna por la ventana
        tinte: [0.92, 0.88, 1.08], contorno: [0.10, 0.07, 0.16],
      },
      atardecer: {
        ambient: { color: 0xd39a86, intensity: 0.9 },
        key:     { color: 0xffb35c, intensity: 1.7, pos: [2.6, 1.2, 0.6] },     // sol de la ventana, lateral
        fill:    { color: 0x8a6fc0, intensity: 0.45, pos: [-2, 1, 1] },
        rim:     { color: 0xffd08a, intensity: 0.8, pos: [0.8, 1.8, -2] },
        tinte: [1.10, 0.96, 0.84], contorno: [0.17, 0.08, 0.05],
      },
    },
    // Post-procesado de calidad alta (preferencia apariencia.calidad).
    post: { contornoPx: 1.6, lineas: 0.22, tinteMezcla: 0.55, papel: 0.075, vineta: 0.28 },
  },
  // Nubes de diálogo del modo ventana (web/avatar/ui_ventana.js): una por oración.
  nubes: {
    max: 3,                    // a la vez; al entrar otra, la más vieja se desvanece
    permanenciaS: 4,           // tras terminar su audio
    sinVozIntervaloS: 0.7,     // voz apagada: separación mínima entre nubes de la misma respuesta
    sinVozLecturaSPorCaracter: 0.055,   // voz apagada: cuánto se queda (además de permanenciaS)
    usuarioS: 2,               // la nube pequeña del mensaje del usuario
    errorS: 6,
    separacionCaraPx: 18,      // aire entre la cara y la nube
    anchoMaxPx: 320,
  },
  ws:      { port: 18766, retryDelay: 1500, maxRetries: 10 },
  lighting: {
    ambient: { color: 0xb0c0dd, intensity: 1.0 },
    key:     { color: 0xfff8f0, intensity: 1.4, pos: [1.5, 3, 2] },
    fill:    { color: 0x8899ff, intensity: 0.6, pos: [-2, 1, 0.5] },
    rim:     { color: 0xffffff, intensity: 0.3, pos: [0, 2, -2] },
  },
  // Brazos/antebrazos — todo en radianes. Ver "BRAZOS ACOPLADOS AL CUERPO"
  // más abajo para cómo se combinan. Pensado para poder afinarse sin leer
  // el resto del código.
  brazos: {
    separacion:        1.20,  // ángulo de reposo de ruZ/luZ — antes 1.28 (pegados al cuerpo)
    balanceoDelante:   0.14,  // inclinación hacia delante base del upperArm (ruX/luX)
    codoFlexionBase:  -0.30,  // flexión de codo en reposo — nunca brazos rectos del todo
    codoDerivaAmp:     0.05,  // amplitud del ruido que hace derivar el codo (además de la base)
    acopleRespiracion: 0.35,  // cuánto de spr.bX (torso, respiración) se filtra al balanceo del brazo
    acopleInclinacion: 0.25,  // cuánto de spr.bZ (torso, traslado de peso) se filtra al brazo
    gestoRuidoAmp:     1.6,   // cuánto empuja el envolvente de ruido la amplitud del gesto al hablar
    gestoHablaAmp:     0.5,   // cuánto empuja la energía real del habla (apertura de mandíbula)
  },
  // Dedos — 5 dedos × 3 falanges × 2 manos, todos con el mismo patrón de
  // curvatura de reposo (decrece hacia la punta) + deriva lenta. Radianes.
  dedos: {
    curlProximal:    0.55,  // falange más cercana a la palma — la que más se curva
    curlIntermedio:  0.42,
    curlDistal:      0.28,  // la punta — la que menos se curva
    curlPulgar:      0.32,  // el pulgar se curva menos que los demás dedos, y se opone (ver código)
    derivaAmp:       0.05,  // amplitud del ruido de micro-variación, para que no queden congelados
    derivaFreq:      0.025, // muy lento a propósito — es solo para que no se vean muertos
  },
  // Animación de cuerpo con clips VRMA — ver "ANIMACIÓN POR CLIPS VRMA" más
  // abajo. Los clips controlan SOLO la pose del cuerpo; respiración, parpadeo,
  // saccades, mirada a cámara y jaw se aplican siempre encima del mixer.
  animaciones: {
    // QUÉ clips hay (categoría, etiqueta, origen, medidas, giraCuerpo, fundido
    // de entrada, activoPorDefecto, estado -> clip, pose base) vive en
    // Animaciones/catalogo.json — ver "Catálogo de animaciones" en CLAUDE.md.
    // Acá queda solo el COMPORTAMIENTO: fundidos, ritmo, caché y mezcla.
    carpeta: '/Animaciones/',               // los ids del catálogo son relativos a esto
    catalogoUrl: '/Animaciones/catalogo.json',
    // Clips parseados que se guardan en memoria (LRU). Con 189 clips (58 MB) no
    // se puede precargar todo en un WebGL rasterizado por software: solo se
    // precargan los de estado y la pose base (que tampoco cuentan para el tope).
    cacheMax: 20,
    // Muchos bailes de Nerumi son una unidad de bucle (doodle 0,33 s, ankha
    // 1 s...) pensada para repetirse con la canción: como gesto de una sola vez
    // serían un parpadeo. Un baile más corto que esto se repite en bucle el
    // número de ciclos COMPLETOS que haga falta para llegar (el corte cae en
    // una frontera de ciclo). 8 s = la mediana de duración de los bailes.
    baileMinS: 8,
    // Transición clip<->clip: PUENTE DE POSE, no el crossFadeTo del mixer (ver
    // _iniciarPuente). Se fotografía la pose visible, el clip nuevo entra a
    // pleno peso y durante puenteS se hace slerp hueso por hueso desde la foto
    // hacia él — la técnica de Nerumi (DEFAULT_VRMA_BLEND_SECONDS = 0,5 s),
    // que la adoptó porque el crossfade nativo mezclaba mal la cadera.
    puenteS: 0.5,
    // Al dar la vuelta un clip en bucle, la unión casi nunca es perfecta:
    // mismo puente, cortito (Nerumi: LOOP_WRAP_BLEND_SECONDS = 0,12 s).
    puenteBucleS: 0.12,
    // Fundido procedural<->clip (el peso de mezcla, _clipPeso — ver
    // actualizarAnimacionClips). Con easing (easeInOutCubic), no lineal.
    // fadeIn: al entrar a un clip (procedural -> clip). Empieza a contar
    //   ANTES de que el clip corra a pleno peso (mismo mecanismo de siempre).
    // fadeOut: salida NATURAL — arranca en los últimos `fadeOut` segundos del
    //   clip (medidos contra su duración real), así el peso ya llega a 0
    //   justo cuando el clip termina, en vez de saltar de golpe al último
    //   frame y recién ahí empezar a desvanecer.
    // fadeOutInterrupcion: salida FORZADA (llegó audio, cambió de estado, un
    //   estado sin clip propio corta lo que hubiera) — más corta que fadeOut
    //   a propósito: "la voz manda" tiene que notarse, no arrastrarse 0,8s.
    fadeIn: 0.5,
    fadeOut: 0.8,
    fadeOutInterrupcion: 0.3,
    // Estado emocional -> clip: catalogo.json -> porEstado, {clips, modo,
    // duracionS?, enfriamiento?}. talking/idle NO tienen clip (procedurales).
    //   clips          : varios = uno al azar, sin repetir el último de ese estado.
    //   modo 'bucle'   : el clip se repite; duracionS (opcional) = tope de segundos
    //                    que controla el cuerpo, al vencer vuelve a procedural.
    //   modo 'unaVez'  : LoopOnce; al terminar vuelve a lo procedural aunque el
    //                    estado siga activo. En los dos la CARA sigue con la
    //                    emoción (la maneja updateExpressions() por 'estado').
    //   enfriamiento   : si ese clip se reprodujo por estado hace menos de
    //                    enfriamientoMin minutos, esa vez solo la cara.
    // intervaloReposo y enfriamientoMin: catalogo.json -> ajustes, y el panel
    // los pisa (ver ajusteAnim()). El intervalo se sortea CADA VEZ que termina
    // un gesto (ver _alTerminarClip/updateGestos), nunca desde que empieza: el
    // ritmo real visible es intervalo + duración del clip elegido.
    // Gestos de reposo aleatorios (solo en idle y sin audio): el repertorio es
    // el catálogo — los clips activos (ver clipActivo()) que estén en disco. Se
    // sortea primero la CATEGORÍA por su peso y después el clip dentro de ella
    // por el suyo; 'horas' [desde, hasta) restringe la franja horaria. No se
    // repite el mismo clip dos veces seguidas (ver _elegirGesto).
    // Clip de POSE BASE para idle. A diferencia de porEstado/gestos, este sería
    // la base: cede el paso a cualquier gesto o clip de estado (crossfade) y
    // vuelve a él al terminar. Todo lo procedural sigue encima (respiración,
    // saccades, mirada, dedos, traslado de peso, ruido de cabeza).
    //
    // DESACTIVADO (archivo: null) — el reposo es el idle PROCEDURAL, con los
    // brazos en CONFIG.brazos.*. Motivo: se probó con Relax.vrma y producía una
    // T-pose casi permanente. Medido sobre las pistas del .vrma (ángulo Z del
    // upperArm, ya con el espejo VRM0 que aplica clipDeVrma; el reposo
    // procedural es ±68,8° = CONFIG.brazos.separacion 1,20 rad):
    //     t=0,0s  izq +69,7°  der -60,0°   ← coincide con el reposo procedural
    //     t=0,9s  izq +12,0°  der  -8,4°
    //     t=1,8s  izq -17,1°  der  +7,0°   ← brazos en horizontal
    //     t=3,9s  izq -18,5°  der  +1,5°
    // Es decir: el clip arranca con los brazos abajo y en ~1,2s los sube a la
    // horizontal, donde se queda el 83-85% de su ciclo de 3,93s — y corre en
    // bucle, mezclado al 0,8 sobre los brazos (mezclaBrazos). Reposo real =
    // 0,8 × T-pose. NO es un bug del mixer ni del orden de la mezcla: es el
    // contenido del clip.
    //
    // Si se quiere recuperar la pose de manos/brazos del clip sin la T-pose, el
    // camino es modo:'poseFija' (congela el frame 0, que SÍ tiene los brazos
    // abajo), no modo:'bucle'. Antes de habilitar cualquier otro .vrma acá,
    // medirle el ángulo del upperArm a lo largo del clip, no solo mirar su
    // primer frame.
    //   archivo (catalogo.json -> poseBase.archivo):  null → procedural puro (el reposo por defecto, brazos en CONFIG.brazos.*).
    //             un .vrma → pose base (ver la advertencia de arriba).
    //   modo (catalogo.json -> poseBase.modo):  'bucle'    → el clip corre en loop, con timeScale variable (velMin..
    //                       velMax) para romper la periodicidad de un ciclo corto.
    //          'poseFija'  → solo el primer frame, congelado — arregla la pose sin
    //                        aportar movimiento; todo el movimiento queda procedural.
    //   mezclaBrazos: 0..1 — cuánto la pose del clip reemplaza a la procedural EN
    //                        LOS BRAZOS (hombro/upperArm/lowerArm/mano). El resto
    //                        del cuerpo queda 100% procedural: los brazos rectos
    //                        son el problema real, el resto ya se ve bien.
    //   ampProcedural: multiplica el ruido Perlin de getStatePose('idle') mientras
    //                  el clip de idle está activo (>1 rompe el patrón del bucle).
    //   velMin/velMax/velCambioS: solo 'bucle' — timeScale deriva lento entre
    //                             velMin y velMax, objetivo nuevo cada ~velCambioS s.
    idle: {
      // false: la pose base mueve el cuerpo ENTERO (lo actual). true: del clip
      // solo los brazos y el resto procedural (la mezcla vieja de mezclaBrazos).
      soloBrazos: false,
      modo: 'poseFija',       // por defecto si poseBase no dice modo
      mezclaBrazos: 0.8,
      ampProcedural: 1.5,
      velMin: 0.85,
      velMax: 1.0,
      velCambioS: 9,
    },
  },
  // Solo escritorio FIJADO en la esquina (el antiguo modo overlay). La
  // geometría de la SUPERFICIE (ancho, alto, márgenes) no va acá: es de la
  // ventana GTK y vive en config.toml [overlay]. Acá, el encuadre del avatar
  // dentro de ella y qué clips caben (clipAptoFijo).
  // Motor Live2D (motor_live2d.js). La figura y la cara se MIDEN al cargar cada
  // modelo (caja de lo que se dibuja en reposo; la cara, por los vértices que se
  // mueven al cerrar los ojos), así que esto vale para cualquier modelo; su ficha
  // (models/live2d/<carpeta>/yoru.json) puede corregir lo medido.
  live2d: {
    // Escritorio suelto: los mismos anclajes que el 3D (CONFIG.escritorio.encuadre),
    // con la figura entera (pelo incluido) en alturaPantalla del alto.
    // Fijado en la esquina: de lo alto de la figura hasta el corte, en ocupaAlto
    // del alto (y ocupaAncho del ancho sin el aire), apoyado abajo. El corte, si la
    // ficha no dice otra cosa: cara + corteFrac de lo que va de la cara al final.
    fijado: { corteFrac: 0.42, ocupaAlto: 0.93, ocupaAncho: 0.96 },
    // Ventana: de la cara a los pies mide CONFIG.escena.alturaImagen de la imagen
    // (como el 3D, hueso head a pies) y pisa en CONFIG.escena.pies; la figura entera, como mucho
    // maxFiguraPorAltura veces eso (una chibi tiene la cabeza enorme).
    ventana: { maxFiguraPorAltura: 1.3 },
    // Cara: radio = radioPorOjos × lo que abarcan los dos ojos (comisuras), y el
    // centro un poco más arriba que los ojos (subirPorOjos × ese ancho).
    cara: { radioPorOjos: 1.15, subirPorOjos: 0.18 },
    // Región de clic del escritorio: la figura se dibuja a 1/escala del tamaño y cada
    // píxel con alfa > alfaMin es una celda (escala px de lado). hueco: celdas vacías
    // que se rellenan dentro de una fila; fusion: cuánto pueden diferir (en celdas)
    // dos filas para ir en la misma caja. dibujar: pinta las cajas (depuración).
    region: { escala: 7, alfaMin: 24, maxRects: 200, hueco: 1, fusion: 0, dibujar: false },
    // Parpadeo propio, para los modelos sin grupo EyeBlink (p. ej. cyrene).
    parpadeo: { cadaMinS: 2.2, cadaMaxS: 6, cierreS: 0.07, aperturaS: 0.13, dobleProb: 0.15 },
    // VTubing (motor_live2d.js, "VTUBING"): sin pose en caducaMs, el modelo vuelve a lo
    // suyo en saleS (y entra en entraS); rapidez: cuánto persigue cada frame la última
    // pose (1/s; ojos y boca van más rápido); el cuerpo gira cuerpo × la cabeza (+ hasta
    // cuerpoPorPosicion grados si te mueves de lado); signoZ: el sentido de ParamAngleZ
    // (+ = la cabeza se inclina hacia la derecha de la pantalla).
    vtubing: { caducaMs: 700, entraS: 0.35, saleS: 0.8, rapidez: 12, cuerpo: 0.35, cuerpoPorPosicion: 4, signoZ: 1 },
    // Inclinación al arrastrar: además de girar la figura, el cuerpo se ladea
    // (ParamBodyAngleZ, en grados por radián de inclinación).
    ladeoCuerpo: 25,
    // Boca con el timeline de visemas de Piper (el mismo que el 3D, voz.js). Dos tipos
    // de modelo: con parámetros de vocal (ParamA/I/U/E/O, p. ej. mao) cada vocal sale
    // de viseme_vrm/peso_vrm; si no, ParamMouthOpenY = apertura × abre y ParamMouthForm
    // = la forma del modelo + formaPorVisema × forma (i/e estiran, o/u redondean).
    // transicion: el último tramo de cada fonema (fracción de su duración) en el que
    // la boca va hacia el siguiente; el resto lo mantiene.
    // suavizado: velocidad de cada parámetro hacia su objetivo (1/s, exponencial);
    // fundidoS: lo que tarda la boca en pasar del movimiento del modelo a la voz y
    // vuelta. La ficha (yoru.json → "boca") puede pisar abre/forma/vocal y los ids.
    boca: {
      abre: 1, forma: 1, vocal: 1, transicion: 0.35, suavizado: 22, fundidoS: 0.12,
      formaPorVisema: {
        'vrc.v_ih': 0.55, 'vrc.v_e': 0.35, 'vrc.v_ch': 0.3, 'vrc.v_ss': 0.25, 'vrc.v_dd': 0.15,
        'vrc.v_nn': 0.1, 'vrc.v_th': 0.15, 'vrc.v_rr': 0.1, 'vrc.v_ff': 0.1,
        'vrc.v_ou': -0.55, 'vrc.v_oh': -0.35,
      },
    },
    // Movimientos del modelo (F5). La ficha (yoru.json → "movimientos") dice qué grupo
    // usar al hablar (y por emoción), al escuchar el push-to-talk, al saludar y al
    // tocarla; sin ficha se adivina por el nombre del grupo (patrones). Un movimiento
    // se escribe "Grupo" (uno al azar del grupo) o "Grupo:Nombre" (el Name del
    // model3.json o el archivo sin .motion3.json). Los que no son de reposo, hablar ni
    // escuchar son GESTOS: el menú «Gesto ▸» y /animaciones del chat (etiquetas: nombre
    // legible por palabra del nombre). finHablaS: tras callarse, cuánto se espera antes
    // de volver al reposo (entre dos frases de la misma respuesta hay un hueco).
    movimientos: {
      finHablaS: 0.7,
      gestoExpresionS: 5,   // un gesto que solo pone una expresión (gafas de sol...) dura esto
      patrones: {
        hablar: /^(speak|talk)(ing)?[\s_-]*(normal|idle)?$/i,
        hablarPorEmocion: { happy: /^(speak|talk).*(happy|joy)/i, sad: /^(speak|talk).*sad/i,
                            angry: /^(speak|talk).*(angry|anger)/i, surprised: /^(speak|talk).*surpri/i,
                            embarrassed: /^(speak|talk).*(shy|embarrass)/i },
        escuchar: /listen/i,
        saludo: /hello|wave|greet|salud/i,
        tocarCabeza: /head|pat/i,
        tocarCuerpo: /tap|touch|poke|body/i,
      },
      etiquetas: { yes: 'Asentir', no: 'Negar', rest: 'Descansar', reposo: 'Descansar', wink: 'Guiño',
                   tap: 'Toque', flick: 'Gesto', flickup: 'Gesto hacia arriba', shy: 'Timidez' },
    },
    // Emociones (las del chat, [FELIZ]... -> happy|sad|angry|surprised|embarrassed|
    // unimpressed|confused|excited|love, ver chat_sesion.EMOCIONES, y las caras
    // breves del escritorio). Cada una es, por orden: lo que diga la ficha (yoru.json
    // → "emociones": {"happy": "NombreExpresion" | ["a", "b"] | "parametros" | null}),
    // una expresión del modelo cuyo nombre la delate (nombres), o la cara por
    // parámetros (caras), que vale para cualquier modelo con los parámetros estándar.
    // Duran como en el 3D: hasta trasHablarS después de que calle; surprised, breveS.
    emociones: {
      breveS: 5, trasHablarS: 4,
      fundidoS: 0.4,   // la cara por parámetros entra y sale en este tiempo
      nombres: {
        happy: ['happy', 'joy', 'smile', 'fun', '开心', '笑', '喜'],
        sad: ['sad', 'sorrow', 'cry', '悲', '哭', '伤心'],
        angry: ['angry', 'anger', 'mad', '怒', '生气'],
        surprised: ['surprised', 'surprise', 'shock', '惊'],
        embarrassed: ['embarrass', 'shy', 'blush', '害羞', '脸红'],
        unimpressed: ['unimpress', 'bored', 'meh', 'indiferen', '无语'],
        confused: ['confus', 'dizzy', 'spiral', '问号', '圈圈', '晕'],
        excited: ['excite', 'star', 'heart', 'sparkle', '星星', '闪耀'],
        love: ['love', 'heart', '爱'],
      },
      // Cara por parámetros: cuánto se SUMA a lo que pone el modelo (ojoAbre multiplica).
      caras: {
        happy:     { ojoSonrisa: 0.75, bocaForma: 0.8, cejaY: 0.35, rubor: 0.5 },
        sad:       { bocaForma: -0.8, cejaY: -0.6, cejaAngulo: -0.6, ojoAbre: 0.85 },
        angry:     { bocaForma: -0.5, cejaY: -0.7, cejaAngulo: 0.8, ojoAbre: 0.8 },
        surprised: { bocaForma: -0.2, cejaY: 0.9, ojoAbre: 1.2, bocaAbre: 0.35 },
        embarrassed: { rubor: 1, bocaForma: 0.3, cejaY: -0.3, ojoAbre: 0.85 },
        unimpressed: { bocaForma: -0.3, cejaY: -0.2, ojoAbre: 0.65 },
        confused:  { bocaForma: -0.4, cejaY: 0.3, cejaAngulo: -0.5 },
        excited:   { ojoSonrisa: 0.4, bocaForma: 1, cejaY: 0.6, rubor: 0.4, ojoAbre: 1.1 },
        love:      { ojoSonrisa: 0.6, bocaForma: 0.8, cejaY: 0.2, rubor: 1 },
      },
      // Ids de cada pieza (Cubism 3+ y Cubism 2), las dos mitades de la cara.
      ids: {
        ojoSonrisa: ['ParamEyeLSmile', 'ParamEyeRSmile', 'PARAM_EYE_L_SMILE', 'PARAM_EYE_R_SMILE'],
        bocaForma: ['ParamMouthForm', 'PARAM_MOUTH_FORM'],
        bocaAbre: ['ParamMouthOpenY', 'PARAM_MOUTH_OPEN_Y'],
        cejaY: ['ParamBrowLY', 'ParamBrowRY', 'PARAM_BROW_L_Y', 'PARAM_BROW_R_Y'],
        cejaAngulo: ['ParamBrowLAngle', 'ParamBrowRAngle', 'PARAM_BROW_L_ANGLE', 'PARAM_BROW_R_ANGLE'],
        rubor: ['ParamCheek', 'PARAM_TERE', 'PARAM_CHEEK'],
        ojoAbre: ['ParamEyeLOpen', 'ParamEyeROpen', 'PARAM_EYE_L_OPEN', 'PARAM_EYE_R_OPEN'],
      },
    },
  },

  fijo: {
    encuadre: {
      // Medio cuerpo, medido por huesos (hips y head), en fracciones de la
      // distancia hips->head ("tramo del torso", ~0,6 u en este modelo).
      bajoCaderaFrac:  0.10,  // cuánto por DEBAJO de la cadera llega el borde inferior
      sobreCabezaFrac: 0.30,  // cuánto por ENCIMA del hueso head (pelo/adornos)
      ocupaAltoFrac:   0.93,  // fracción del alto de la superficie que ocupa ese tramo
      // El encuadre se ajusta por alto Y por ancho y manda el más restrictivo:
      // con brazos en reposo el cuerpo es más ancho que alto en una superficie
      // vertical, y ajustar solo por alto los cortaba por los costados.
      ocupaAnchoFrac:  0.96,  // fracción del ancho de la superficie que puede ocupar el cuerpo con brazos
      anchoExtraFrac:  0.34,  // margen sobre el ancho medido en huesos (mangas sueltas/volados: sin hueso propio, sobresalen de las manos)
      // El borde inferior (el corte de cadera) se apoya en el borde de abajo de
      // la superficie: el sobrante vertical queda ARRIBA (transparente), no
      // como un hueco entre Rem y la caja de texto.
      baseSobreBordeFrac: 0.0, // fracción del alto visible entre el corte y el borde inferior
      anchorX: 0.5,           // centrada horizontalmente
    },
    // Qué clips caben a medio cuerpo (medidas de Animaciones/catalogo.json): se
    // descartan los que giran, inclinan el torso, abren o suben los brazos, van
    // sentados o acostados, o bajan la cadera más de caidaMaxFracAltura. La
    // traslación horizontal de la cadera se anula (los pies no se ven).
    clips: {
      giroMaxGrados: 90,
      inclinacionMaxGrados: 35,
      brazoMaxGrados: 70,     // 0° colgando, 90° en cruz: más que esto se sale por los lados
      // Caída máxima de la cadera, en fracción de la ALTURA DEL MODELO (cabeza a
      // pies por huesos, sin el margen del pelo): 0,078 ≈ 10 cm en LS15 (1,28 m).
      // Con eso el torso puede hundirse un poco bajo el corte (Cry baja ~6 cm y
      // se ve entero con las manos en la cara; capturas del 2026-11-10).
      caidaMaxFracAltura: 0.078,
    },
  },
  // Solo modo escritorio. La geometría de la superficie va en config.toml
  // [escritorio]; acá el encuadre y la interacción.
  escritorio: {
    encuadre: {
      alturaPantalla: 0.80,   // cuerpo entero (huesos, +18 % de pelo) en esta fracción del alto
      anchorY: 0.535,         // centro del cuerpo: aire abajo para los pies y arriba para la burbuja
      anchorX: 0.46,          // un poco a la izquierda: los botones van a la derecha de la cabeza
    },
    // Inclinación al arrastrar: muelle amortiguado hacia un objetivo
    // proporcional a la velocidad del arrastre (px/s). El pivote es el punto
    // por donde se agarró, así cuelga del cursor en vez de girar por los pies.
    inclinacion: {
      porVelX: 0.0009,        // rad por px/s horizontal (300 px/s ≈ 15°)
      porVelY: 0.0005,        // rad por px/s vertical (cabeceo)
      maxZ: 0.32,
      maxX: 0.18,
      rigidez: 70,            // 1/s² — más alto, sigue antes al objetivo
      amortiguacion: 7.5,     // 1/s — ~0,45 del crítico: un vaivén claro al soltar
      suavizadoVel: 0.05,     // s — suavizado extra (escritorio.py ya filtra la velocidad)
    },
    // Pose mientras la llevas agarrada (ver _actualizarColgada). Radianes.
    colgada: {
      entradaS: 0.25, salidaS: 0.6,   // fundido de entrada / vuelta al soltar
      caderas: 0.12,          // las piernas un poco hacia delante
      abrirPiernas: 0.07,
      signoLado: 1,
      rodillas: 0.35,         // flexión de rodilla en reposo colgando
      pies: 0.45,             // en punta
      pataleo: 0.16, pataleoHz: 1.6,
      inercia: 0.0011,        // rad por px/s: las piernas van detrás del movimiento
      maxBalanceo: 0.5,
      rigidez: 32, amortiguacion: 3.2,   // péndulo más lento y suelto que la inclinación
      brazos: 0.75,           // |upperArm.z| (en reposo 1,20 = pegados; 0 = en cruz)
      brazosAdelante: 0.25,
      codos: 0.35,
      agitar: 0.18, agitarHz: 2.2,
    },
    // La cabeza (y los ojos) siguen al cursor en el escritorio.
    mirarCursor: {
      peso: 0.6,              // fracción del ángulo real hacia el cursor que miran los ojos
      maxYaw: 30, maxPitch: 18,   // grados (la cabeza gira CONFIG.mirada.cabezaFraccion de esto)
      distanciaPx: 700,       // "a qué distancia está la cara de la pantalla", en px
      volverTrasS: 4,         // sin mover el ratón tanto tiempo, vuelve al frente
      suavizado: 3,           // 1/s
    },
    // Región de clic: el cuerpo dibujado, aproximado por cajas alrededor de los
    // huesos proyectados (en unidades de mundo = metros del modelo).
    region: {
      radioCabeza: 0.15,      // alrededor del centro de la cabeza (hueso head + 0,08)
      radioTorso: 0.15,
      radioBrazo: 0.06,
      radioPierna: 0.08,
      margenPx: 6,
      cadaMs: 90,             // cada cuánto se recalcula
    },
    clics: {
      ventanaS: 4,            // los clics de los últimos N s cuentan para enojarse
      molestaDesde: 3,
      enojadaDesde: 5,
      enojoS: 7,              // cuánto dura el enfado (los clics no reaccionan)
    },
    botonesOcultarMs: 1400,   // tras salir el puntero del cuerpo
    burbujaMs: 2800,
  },
  // Presupuesto de render — la ventana comparte los 4 GB de VRAM con Ollama
  // (ver config.toml [llm.ollama].num_gpu). Bajar estos valores libera
  // VRAM para el LLM a costa de nitidez.
  render: {
    pixelRatioMax:   1.0,      // tope del devicePixelRatio (era 1.5)
    resolucionMaxPx: 1600000,  // tope de píxeles del framebuffer (w*h*ratio²).
                               // ~1,6 Mpx ≈ 1600x1000; por encima se baja el
                               // ratio y el canvas se reescala por CSS. 0 = sin tope.
  },
  // Mirada a cámara — ver "MIRADA A CÁMARA + MICRO-SACCADES" más abajo.
  mirada: {
    intensidadSeguimiento: 1.0,  // 0..1 — 1 = mirada directa a la cámara, más bajo = seguimiento más contenido
    apartarIntervaloMinS: 4,     // cada cuánto puede "apartar la mirada" un momento — mínimo, en segundos
    apartarIntervaloMaxS: 9,     // máximo
    apartarAmpYaw: 26,           // cuánto se aparta en yaw (grados)
    apartarAmpPitch: 14,         // cuánto se aparta en pitch (grados)
    apartarEntradaS: 0.35,       // segundos para entrar al desvío
    apartarSostenS: 0.8,         // segundos que se mantiene apartada
    apartarSalidaS: 0.4,         // segundos para volver a la cámara
    cabezaFraccion: 0.3,         // 0..1 — cuánto de la mirada (grados, ya convertidos a rad) gira también la cabeza/cuello
    cabezaVelocidad: 6,          // lerp/s de la cabeza hacia la mirada — más alto = menos retardo respecto a los ojos
  },
  // Cara: cuánto de una expresión que se suprime al hablar (ver
  // _expresionesSuprimirHabla) se conserva mientras suena la voz. 0 = se apaga
  // del todo (lo probado: en VRoid las emociones son Fcl_ALL_*, cara completa
  // CON boca, y pelean con los visemes).
  expresiones: {
    supresionHabla: 0,
    emocionPeso: { happy: 0.9, sad: 0.85, angry: 0.8, surprised: 0.9 }, // cara de una emoción del chat
    // Emociones sin expresión propia en VRM: una mezcla de las que sí hay.
    emocionCara: {
      embarrassed: { happy: 0.45, relaxed: 0.35 },
      unimpressed: { relaxed: 0.7 },
      confused:    { surprised: 0.45, sad: 0.3 },
      excited:     { happy: 1.0, surprised: 0.35 },
      love:        { happy: 0.75, relaxed: 0.45 },
    },
    gestoPeso: 0.6,     // cara de un gesto de reposo con "expresion" en el catálogo
    bailePeso: 0.45,    // happy suave mientras baila (el "vibing" de Nerumi)
  },
  // ── MODELOS ──────────────────────────────────────────────────────────
  // Los VRM viven en models/vrm/ (solo locales, nunca en git) y se cambian
  // en caliente (botón 👤 del chat, /modelo, panel de control — ver
  // cambiarModelo()). Todo lo que depende del archivo se AUTODETECTA al
  // cargarlo, sin perfil a mano:
  //   - VRM 0.x o 1.0 (vrm.meta.metaVersion): orientación de la escena y el
  //     espejo de la pose procedural (ver _esVRM1).
  //   - Lipsync: los binds de las expresiones aa/ih/ou/ee/oh dicen qué morph es
  //     cada vocal (ver _resolverLipsyncPorVocales); sin ellas, expressionManager.
  //   - Qué emociones apagar al hablar: las que tocan morphs de boca o de cara
  //     completa (ver _detectarSupresionHabla).
  //   - Encuadre: por huesos, como siempre.
  // Un modelo puede declarar sus visemas a mano, con la MISMA ruta que usa
  // config.toml/preferencias:
  //   'models/vrm/x.vrm': {
  //     lipsync: { visemas: { 'vrc.v_aa': [{ morph: 'Fcl_MTH_A', idx: 39, peso: 1 }], ... } },
  //     expresionesSuprimirHabla: ['happy', ...],
  //   }
  // `morph` es el NOMBRE REAL del morph (extras.targetNames del glTF, que
  // _resolverLipsyncPorPerfil lee del JSON crudo al cargar: el
  // morphTargetDictionary de three degenera a "0".."N" con este loader).
  // `idx` es solo el respaldo: la posición del morph, por si el nombre no
  // aparece. Si el perfil no resuelve nada, se cae a la autodetección por los
  // binds de las vocales.
  //
  // Los cinco modelos actuales son de VRoid y comparten nombres (Fcl_MTH_*,
  // índices 25-43, comprobado en el JSON de cada .vrm): usan VISEMAS_VROID.
  modelos: {
    'models/vrm/neru.vrm': { lipsync: { visemas: VISEMAS_VROID } },
    'models/vrm/ls15.vrm': { lipsync: { visemas: VISEMAS_VROID } },
    'models/vrm/lili.vrm': { lipsync: { visemas: VISEMAS_VROID } },
    'models/vrm/noir.vrm': { lipsync: { visemas: VISEMAS_VROID } },
    'models/vrm/yoru.vrm': { lipsync: { visemas: VISEMAS_VROID } },
  },
  modeloPorDefecto: 'models/vrm/neru.vrm',
};

// ═══════════════════════════════════════════════════
// SELECCIÓN DE MODELO — ver CONFIG.modelos más arriba
// ═══════════════════════════════════════════════════
// ?modelo=... lo arma rem_avatar_server.url_avatar() (Python) con la
// preferencia del panel o config.toml [avatar].modelo. Es `let`: cambiarModelo()
// lo reemplaza en caliente. _modeloGen sube con cada cambio e invalida todo lo
// que estuviera cargando para el modelo anterior (el VRM y los clips).
// Límites de la distancia y el lugar del modelo en la ventana (preferencias avatar.tamanos
// y avatar.lugares, los mismos que valida yoru/preferencias.py). Ver piesEscena() en ws.js.
const DISTANCIA_MIN = 0.5, DISTANCIA_MAX = 3, LUGAR_MIN = 0.05, LUGAR_MAX = 0.95;

let MODELO_ACTIVO = new URLSearchParams(location.search).get('modelo') || CONFIG.modeloPorDefecto;
let PERFIL_MODELO = CONFIG.modelos[MODELO_ACTIVO] ?? {};
let _modeloGen = 0;
// VRM 1.0 mira a +Z y VRM 0.x a -Z, y sus huesos normalizados tienen X/Z
// espejados entre sí. Los clips VRMA ya lo resuelven (clipDeVrma); la pose
// procedural está escrita en la convención de VRM 0.x y se espeja para 1.0
// (ver _espejarHuesos).
let _esVRM1 = false;
console.log(`[Modelo] activo: "${MODELO_ACTIVO}"`);
