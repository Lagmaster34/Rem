"""vtubing.py — el botón «VTubing»: enciende y apaga el seguimiento de la cara.

Lanza yoru/camara/rastreo.py como proceso aparte (si la cámara o MediaPipe
fallan, o se cuelgan, Yoru sigue a lo suyo), lee sus líneas JSON en un hilo y
reparte:
  - cada pose, a las páginas del AVATAR ({"tipo": "rastreo", "d": {...}}): el
    motor la copia (web/avatar/motor_live2d.js, "VTUBING");
  - el estado, a todas ({"tipo": "vtubing_estado", ...}): el botón se pinta con él.

El VTubing NO se guarda encendido: cada vez que Yoru arranca, la cámara está
apagada hasta que se pulse el botón. Lo que sí se guarda (preferencias, sección
"vtubing"): espejo y qué cámara.
"""
import json
import os
import subprocess
import sys
import threading

from yoru import rutas

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_estado = {"activo": False, "estado": "apagado", "mensaje": "", "fps": None, "luz": None}
_emitir_estado = None      # fn(payload): a todas las páginas
_emitir_pose = None        # fn(payload): solo a las del avatar
_LUZ_POCA = 35             # brillo medio (0-255) por debajo del cual se avisa
_FPS_POCOS = 15


def configurar(emitir_estado, emitir_pose) -> None:
    global _emitir_estado, _emitir_pose
    _emitir_estado, _emitir_pose = emitir_estado, emitir_pose


def estado() -> dict:
    with _lock:
        return {"tipo": "vtubing_estado", **_estado}


def _poner(**cambios) -> None:
    with _lock:
        _estado.update(cambios)
        payload = {"tipo": "vtubing_estado", **_estado}
    if _emitir_estado:
        _emitir_estado(payload)


def _prefs() -> dict:
    from yoru import preferencias
    return preferencias.obtener("vtubing")


def activar() -> None:
    """Enciende la cámara (si no lo estaba)."""
    global _proc
    with _lock:
        if _proc is not None and _proc.poll() is None:
            return
        p = _prefs()
        entorno = {**os.environ, "GLOG_minloglevel": "2", "TF_CPP_MIN_LOG_LEVEL": "3"}
        try:
            # stderr heredado: lo que diga el proceso va al log de Yoru.
            _proc = subprocess.Popen(
                [sys.executable, "-m", "yoru.camara.rastreo", "--camara", str(p["camara"]),
                 "--espejo", "1" if p["espejo"] else "0"],
                cwd=rutas.RAIZ, env=entorno, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                text=True, bufsize=1)
        except OSError as e:
            _proc = None
            error = f"No se pudo iniciar la cámara: {e}"
        else:
            error = None
            proc = _proc
    if error:
        print(f"[VTubing] {error}", flush=True)
        _poner(activo=False, estado="error", mensaje=error)
        return
    print(f"[VTubing] cámara {p['camara']} encendida (espejo {'sí' if p['espejo'] else 'no'}, pid {proc.pid})", flush=True)
    _poner(activo=True, estado="iniciando", mensaje="Encendiendo la cámara…", fps=None, luz=None)
    threading.Thread(target=_leer, args=(proc,), daemon=True, name="VTubing").start()


def desactivar() -> None:
    """Apaga la cámara: se le cierra la entrada al proceso (sale solo, soltando la
    cámara) y, si no sale en 3 s, se le mata."""
    global _proc
    with _lock:
        proc, _proc = _proc, None
    if proc is not None and proc.poll() is None:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        print("[VTubing] cámara apagada", flush=True)
    _poner(activo=False, estado="apagado", mensaje="", fps=None, luz=None)


def alternar() -> None:
    if estado()["activo"]:
        desactivar()
    else:
        activar()


def _orden(texto: str) -> None:
    with _lock:
        proc = _proc
    if proc is not None and proc.poll() is None:
        try:
            proc.stdin.write(texto + "\n")
            proc.stdin.flush()
        except OSError:
            pass


def centrar() -> None:
    """La pose de ahora pasa a ser la de mirar de frente."""
    _orden("centrar")


def al_cambiar_prefs(valores: dict) -> None:
    """Oyente de la sección "vtubing": el espejo se aplica en caliente; otra cámara,
    reiniciando el proceso."""
    with _lock:
        proc = _proc
        vivo = proc is not None and proc.poll() is None
        args = proc.args if vivo else []
    if not vivo:
        return
    if args[args.index("--camara") + 1] != str(valores["camara"]):
        desactivar()
        activar()
    else:
        _orden(f"espejo {1 if valores['espejo'] else 0}")


def _leer(proc: subprocess.Popen) -> None:
    """Hilo: las líneas del proceso, hasta que sale."""
    global _proc
    ultimo_error = None
    for linea in proc.stdout:
        try:
            d = json.loads(linea)
        except json.JSONDecodeError:
            continue
        e = d.pop("e", None)
        if e == "p":
            if _emitir_pose:
                _emitir_pose({"tipo": "rastreo", "d": d})
        elif e == "listo":
            _poner(estado="buscando", mensaje="Buscando tu cara…")
        elif e == "cara":
            _poner(estado="siguiendo", mensaje=_mensaje_luz())
        elif e == "sin_cara":
            _poner(estado="buscando", mensaje="No te veo: ponte delante de la cámara.")
            if _emitir_pose:
                _emitir_pose({"tipo": "rastreo", "d": None})
        elif e == "stats":
            print(f"[VTubing] {d['fps']} cuadros/s, {d['ms']} ms por cuadro, cara en el {d['cara']} %, luz {d['luz']}/255",
                  flush=True)
            with _lock:
                _estado.update(fps=d["fps"], luz=d["luz"])
                siguiendo = _estado["estado"] == "siguiendo"
            if siguiendo:
                _poner(mensaje=_mensaje_luz())
        elif e == "aviso":
            _poner(mensaje=d.get("msg", ""))
        elif e == "error":
            ultimo_error = d.get("msg", "error desconocido")
            print(f"[VTubing] error: {ultimo_error}", flush=True)
    codigo = proc.wait()
    with _lock:
        era_el_actual = _proc is proc
        if era_el_actual:
            _proc = None
    if era_el_actual:   # salió solo (error o cuelgue), no porque se apagara
        mensaje = ultimo_error or f"La cámara se cerró sola (código {codigo})."
        print(f"[VTubing] el proceso de la cámara terminó: {mensaje}", flush=True)
        _poner(activo=False, estado="error", mensaje=mensaje, fps=None, luz=None)
        if _emitir_pose:
            _emitir_pose({"tipo": "rastreo", "d": None})


def _mensaje_luz() -> str:
    with _lock:
        fps, luz = _estado["fps"], _estado["luz"]
    if luz is not None and luz < _LUZ_POCA and fps is not None and fps < _FPS_POCOS:
        return f"Hay poca luz: la cámara va a {fps:.0f} imágenes por segundo. Con más luz irá más fluido."
    return "Siguiendo tu cara."


def apagar_al_salir() -> None:
    """Al cerrar Yoru (el proceso saldría solo al cerrarse su entrada, pero así no
    queda esperando)."""
    with _lock:
        proc = _proc
    if proc is not None:
        desactivar()

