"""Nombres compartidos entre la Bóveda y el expediente local."""
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from conxml.pertenencia import PendienteRevision, normalizar, validar_rfc

CARPETAS = {
    "constancia": "Constancias",
    "opinion": "Cumplimiento 32-D",
    "cedula": "Cédulas fiscales",
    "declaraciones": "Declaraciones",
    "acuses": "Acuses",
    "lineas": "Líneas de captura",
    "pagos": "Comprobantes de pago",
    "notificaciones": "Notificaciones",
    "devoluciones": "Devoluciones",
    "retenciones": "Retenciones",
    "certificados": "Certificados",
}


def identificador(clave):
    return hashlib.sha256(clave.encode()).hexdigest()


def clave_segura(valor: str) -> str:
    """Convierte una clave visible en un nombre de carpeta estable."""
    limpio = re.sub(r"[^A-Za-z0-9._-]+", "_", valor.strip())
    return limpio.strip("._") or "sin-cliente"


def nombre_carpeta(nombre, rfc):
    nombre = re.sub(r"[^\w .&-]+", "_", nombre).strip(" .")
    sufijo = clave_segura(normalizar(rfc))
    return f"{nombre}_{sufijo}"


def comprobar(base, ruta):
    if not ruta.is_relative_to(base) or ".." in ruta.parts or ruta.resolve() != ruta:
        raise PendienteRevision("ruta de cliente no segura")
    return ruta


def preparar_cliente(base, clave, nombre, rfc, *, completo=True):
    base = Path(base).resolve()
    ruta = comprobar(base, base / "clientes" / nombre_carpeta(nombre, validar_rfc(rfc)))
    marca = comprobar(base, ruta / ".conxml-cliente")
    if not ruta.exists():
        ruta.mkdir(mode=0o700, parents=True)
        with marca.open("x", encoding="utf-8") as archivo:
            archivo.write(clave)
    if not marca.is_file() or marca.read_text("utf-8") != clave:
        raise PendienteRevision("otra carpeta ya usa ese nombre y RFC")
    firmas = comprobar(base, ruta / "Firmas")
    dueno = comprobar(base, firmas / ".conxml-id")
    if not firmas.exists():
        firmas.mkdir(mode=0o700)
        with dueno.open("x", encoding="ascii") as archivo:
            archivo.write(identificador(clave))
    if not dueno.is_file() or dueno.read_text("ascii") != identificador(clave):
        raise PendienteRevision("no se comprobó el dueño de Firmas")
    servicios = comprobar(base, ruta / "Servicios")
    if completo or not servicios.is_dir():
        for carpeta in CARPETAS.values():
            comprobar(base, servicios / carpeta).mkdir(mode=0o700, parents=True, exist_ok=True)
    return ruta


def carpeta_cliente(config, clave, rfc=None):
    if not clave:
        raise ValueError("Selecciona un cliente.")
    db = getattr(config, "db_path", config.base / "catalogo.db")
    nombre = clave
    if db.is_file():
        with closing(sqlite3.connect(db)) as conexion:
            fila = conexion.execute("SELECT nombre,rfc FROM clientes WHERE clave=? AND activo=1",
                                    (clave,)).fetchone()
        if not fila or (rfc is not None and normalizar(rfc) != normalizar(fila[1])):
            raise PendienteRevision("cliente o RFC distinto del seleccionado")
        nombre, rfc = fila
    return preparar_cliente(config.base, clave, nombre, rfc, completo=False)
