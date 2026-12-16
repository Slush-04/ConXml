"""Reglas comunes de pertenencia para la Bóveda y el catálogo."""
import re
from datetime import date


class PendienteRevision(ValueError):
    def __init__(self, motivo):
        super().__init__(f"Pendiente de revisión: {motivo}")


def normalizar(valor):
    return (valor or "").strip().upper()


def validar_rfc(valor):
    rfc = normalizar(valor)
    if not re.fullmatch(r"[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}", rfc):
        raise PendienteRevision("RFC ausente o inválido")
    try:
        date(2000 + int(rfc[-9:-7]), int(rfc[-7:-5]), int(rfc[-5:-3]))
    except ValueError:
        raise PendienteRevision("fecha inválida en RFC") from None
    return rfc


def rfc_actual(db, cliente, esperado=None):
    fila = db.execute("SELECT rfc FROM clientes WHERE clave=? AND activo=1", (cliente,)).fetchone()
    rfc = validar_rfc(fila[0] if fila else None)
    if esperado is not None and normalizar(esperado) != rfc:
        raise PendienteRevision("cambió el RFC del cliente")
    return rfc


def direccion_comprobante(emisor_rfc, cliente_rfc, receptor_rfc=None):
    cliente = validar_rfc(cliente_rfc)
    emite = cliente == validar_rfc(emisor_rfc)
    recibe = cliente == validar_rfc(receptor_rfc)
    if emite == recibe or cliente in {"XAXX010101000", "XEXX010101000"}:
        raise PendienteRevision("RFC ajeno o pertenencia ambigua")
    return "Emitidos" if emite else "Recibidos"


def validar_comprobante(db, cliente, comprobante, esperado=None):
    if not comprobante.uuid:
        raise PendienteRevision("sin UUID")
    rfc = rfc_actual(db, cliente, esperado)
    partes = (normalizar(comprobante.emisor_rfc), normalizar(comprobante.receptor_rfc))
    direccion = direccion_comprobante(partes[0], rfc, partes[1])
    previo = db.execute("SELECT emisor_rfc, receptor_rfc FROM comprobantes WHERE uuid=?",
                        (comprobante.uuid,)).fetchone()
    if previo and tuple(map(normalizar, previo)) != partes:
        raise PendienteRevision("el UUID ya existe con otros RFC")
    return direccion
