// web/avatar/l2d_previo.js — motor Live2D: lo que tiene que existir ANTES de cargar
// pixi-live2d-display (ver el orden en web/rem_avatar.html).
// pixi-live2d-display 0.5.0-beta lee process.env.NODE_ENV (una vez, para apagar sus
// console.assert): en un navegador no existe y el script entero fallaba con
// "Can't find variable: process" (ver vendor/README.md).
"use strict";
window.process = window.process || { env: { NODE_ENV: 'production' } };
