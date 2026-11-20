"""La raíz del proyecto, calculada UNA vez desde la ubicación de este paquete.

Todo lo que el código lee o sirve de la raíz (config.toml, .env, models/,
Animaciones/, web/, frases_escritorio.json, tmp_audio/, los lanzadores de la
raíz...) se resuelve con ruta(...): nunca desde __file__ de cada módulo, que
desde que el código vive en yoru/ apuntaría a otra carpeta, ni desde el
directorio de trabajo, que depende de cómo se lance.

Los datos de ejecución (preferencias, logs, cachés) van por config.ruta_datos(),
que es esta raíz salvo en el entorno aislado de pruebas (REM_DATOS).
"""
import os

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ruta(*partes: str) -> str:
    """Ruta absoluta de algo dentro del proyecto: ruta("config.toml"),
    ruta("models", "vrm"). Sin argumentos, la raíz."""
    return os.path.join(RAIZ, *partes)
