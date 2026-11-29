// web/avatar/chat_local.js — anfitrión del panel de chat cuando el panel vive en la
// MISMA página que el avatar (modo ventana). Común a los dos motores: lo que es del
// avatar (baile, animaciones) lo pide por motor.* (ver motor_vrm.js). Script clásico: comparte el ámbito global con el resto
// de web/avatar/ (ver web/avatar/README.md).
"use strict";


function _wsAbierto() { return !!_ws && _ws.readyState === WebSocket.OPEN; }

// Anfitrión de crearPanelChat() (ver la cabecera de panel_chat.js).
function anfitrionChat() {
  return {
    enviar(obj) {
      if (!_wsAbierto()) return false;
      _ws.send(JSON.stringify(obj));
      return true;
    },
    modelos: () => _modelosLista,
    modeloActivo: () => MODELO_ACTIVO,
    pedirModelos() { if (_wsAbierto()) _ws.send(JSON.stringify({ tipo: 'modelos_get' })); },
    baile: () => motor.bailando(),
    setBaile: on => motor.setBaile(on),
    clips: () => motor.clips(),
    dispararClip: id => motor.dispararClip(id, t => window.__remChat?.onSistema?.(t)),
  };
}
