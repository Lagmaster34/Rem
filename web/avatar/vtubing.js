// web/avatar/vtubing.js — el botón «VTubing» (COMÚN a los dos motores).
// Script clásico (ver web/avatar/README.md).
//
// Con el VTubing encendido, la webcam sigue tu cara (proceso aparte en Python:
// yoru/camara/rastreo.py, lanzado por yoru/servidor/vtubing.py) y el avatar copia
// tu cabeza, ojos, cejas y boca, como en VTube Studio. Aquí solo está lo común:
//   - el estado (vtubing_estado del servidor): apagado / iniciando / buscando /
//     siguiendo / error, con un mensaje para enseñar;
//   - pedirVtubing(accion): 'alternar' | 'activar' | 'desactivar' | 'centrar';
//   - cada pose ({tipo: 'rastreo', d}) va a motor.rastreo(d) (d = null: se perdió
//     la cara o se apagó; el motor vuelve a lo suyo poco a poco).
// Los botones (ui_ventana.js, escritorio_ui.js) se apuntan con alVtubing(fn).
"use strict";

const _vt = { activo: false, estado: 'apagado', mensaje: '', oyentes: [] };

function vtubingEstado() { return _vt; }

// Solo el motor Live2D sabe copiar la cara (motor.rastreoSoportado).
function vtubingSoportado() { return !!window.motor?.rastreoSoportado; }

// Devuelve un texto para enseñar si no se pudo pedir (si no, null).
function pedirVtubing(accion) {
  const enciende = accion === 'activar' || (accion === 'alternar' && !_vt.activo);
  if (enciende && !vtubingSoportado()) return 'El VTubing funciona con los modelos Live2D: elige uno en «Avatar».';
  if (!_wsAbierto()) return 'Sin conexión con Yoru.';
  _ws.send(JSON.stringify({ tipo: 'vtubing', accion }));
  if (enciende) { _vt.estado = 'iniciando'; _vt.mensaje = 'Encendiendo la cámara…'; _avisarVtubing(); }
  return null;
}

function alVtubing(fn) { _vt.oyentes.push(fn); }

function _avisarVtubing() {
  for (const fn of _vt.oyentes) { try { fn(_vt); } catch (e) { console.warn('[VTubing] oyente:', e); } }
}

// Del servidor (ws.js).
function recibirVtubingEstado(d) {
  const antes = _vt.estado;
  _vt.activo = !!d.activo;
  _vt.estado = String(d.estado ?? 'apagado');
  _vt.mensaje = String(d.mensaje ?? '');
  if (_vt.estado !== antes) console.log(`[VTubing] ${_vt.estado}${_vt.mensaje ? ': ' + _vt.mensaje : ''}`);
  if (!_vt.activo) window.motor?.rastreo?.(null);
  _avisarVtubing();
}

function recibirRastreo(d) {
  if (_vt.activo) window.motor?.rastreo?.(d && typeof d === 'object' ? d : null);
}
