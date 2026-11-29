// web/avatar/l2d_parches.js — motor Live2D: arreglos de pixi-live2d-display 0.5.0-beta
// (cargado justo después de la librería; ver vendor/README.md).
"use strict";

// En un modelo SIN máscaras (shizuku) el renderer no crea _clippingManager, pero
// updateWebGLContext() escribe en él igual ("undefined is not an object ...
// _clippingManager._currentFrameNo") y el modelo no se dibuja nunca. No vale dejar
// un objeto falso para siempre: el dibujo usa "_clippingManager != null" para
// decidir si hay máscaras. Se pone uno solo mientras dura la llamada (startUp() le
// llama setGL) y se quita al salir.
(function () {
  const IM = PIXI.live2d.Cubism4InternalModel;
  const original = IM.prototype.updateWebGLContext;
  IM.prototype.updateWebGLContext = function (gl, glContextID) {
    const r = this.renderer;
    if (r._clippingManager) return original.call(this, gl, glContextID);
    r._clippingManager = { setGL() {} };
    try { return original.call(this, gl, glContextID); }
    finally { r._clippingManager = undefined; }
  };
})();

// Nombres de archivo con "#" o "?" (los movimientos de cyrene se llaman
// "动作#6_1.motion3.json"): la librería arma la URL concatenando, y lo que va tras
// el "#" se tomaba como ancla; el servidor recibía ".../动作" y daba 404. Se escapan
// antes de resolver la ruta relativa al model3.json.
(function () {
  const MS = PIXI.live2d.ModelSettings;
  const original = MS.prototype.resolveURL;
  MS.prototype.resolveURL = function (ruta) {
    return original.call(this, typeof ruta === 'string' ? ruta.replace(/#/g, '%23').replace(/\?/g, '%3F') : ruta);
  };
})();
