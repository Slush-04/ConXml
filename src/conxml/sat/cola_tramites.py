"""Una consulta por cliente y trámite. Sin persistencia de claves ni sesiones."""
from dataclasses import dataclass

from conxml import servicios
from conxml.catalog.db import Catalogo
from conxml.expediente import Duplicado
from conxml.sat import portal_documentos
from conxml.sat.boveda_firma import archivos_guardados
from conxml.sat.acceso_portal import FormularioLocal
from conxml.sat.descarga_masiva import CredencialEFirma, ErrorDescargaSAT


@dataclass(frozen=True)
class Solicitud:
    cliente: str
    rfc: str
    servicio: str


def crear_lote(clientes, tramites):
    return list(dict.fromkeys(
        Solicitud(c["clave"], c["rfc"], s) for c in clientes
        for s in tramites if s in portal_documentos.TRAMITES
    ))


def desbloquear(config, cliente, rfc, password):
    rutas = archivos_guardados(config, cliente)
    if not rutas:
        raise ErrorDescargaSAT("Guarda primero la e.firma en Descargas SAT.")
    llave = rutas[1].read_bytes()
    fiel = CredencialEFirma.cargar(*rutas, password)
    if llave != rutas[1].read_bytes():
        raise ErrorDescargaSAT("La llave cambió durante la validación.")
    if fiel.rfc != rfc:
        raise ErrorDescargaSAT("El certificado no corresponde al RFC.")
    return FormularioLocal(fiel.certificado_der, llave, password)


def _activo(config, solicitud):
    with Catalogo(config.db_path, solo_lectura=True) as db:
        fila = db.obtener_cliente(solicitud.cliente)
    return fila and fila["activo"] and fila["rfc"] == solicitud.rfc


def consultar(config, solicitud, cancelar, clave=None, vista=None):
    """Se ejecuta en el trabajador. No propagar excepciones del portal al diagnóstico."""
    fallo = portal_documentos.ResultadoPortal
    try:
        if cancelar.is_set():
            return fallo("Detenido")
        if solicitud.servicio not in portal_documentos.TRAMITES or not _activo(config, solicitud):
            return fallo("Revisa el cliente y su RFC.")
        rutas = archivos_guardados(config, solicitud.cliente)
        if not rutas or any(p.is_symlink() for p in rutas):
            return fallo("Guarda la e.firma del cliente en Descargas SAT.")
        if cancelar.is_set():
            return fallo("Detenido")
        if not clave:
            return fallo("Falta la contraseña de esta solicitud.")
        try:
            fiel = desbloquear(config, solicitud.cliente, solicitud.rfc, clave)
        except ErrorDescargaSAT as exc:
            return fallo(str(exc))
        if cancelar.is_set():
            return fallo("Detenido")
        return portal_documentos.solicitar(solicitud.servicio, solicitud.rfc, fiel=fiel, cancelar=cancelar, vista=vista)
    except ErrorDescargaSAT:
        return fallo("Revisa el certificado, la vigencia y la contraseña.")
    except Exception:
        return fallo("No se pudo iniciar el trámite local.")


def consultar_asistido(config, solicitud, cancelar, vista=None):
    """Inicio manual en el navegador, sin acceso a las claves locales."""
    if cancelar.is_set():
        return portal_documentos.ResultadoPortal("Detenido")
    if solicitud.servicio not in portal_documentos.TRAMITES or not solicitud.rfc or not _activo(config, solicitud):
        return portal_documentos.ResultadoPortal("Revisa el cliente y su RFC.")
    return portal_documentos.solicitar(solicitud.servicio, solicitud.rfc, cancelar=cancelar, vista=vista)


def archivar(config, solicitud, resultado):
    """El hilo principal serializa la lectura de PDF con el visor y el expediente."""
    if not resultado.pdf:
        return resultado.mensaje
    try:
        if not _activo(config, solicitud):
            return "Cambió el cliente. No se guardó el PDF."
        servicios.guardar_descarga(config, solicitud.cliente, solicitud.rfc, solicitud.servicio, resultado.pdf)
        return "Archivado"
    except Duplicado:
        return "Ya archivado"
    except ValueError:
        return "Revisar PDF, RFC o tipo de trámite."
    except Exception:
        return "No se pudo guardar el PDF."
