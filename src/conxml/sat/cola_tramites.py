"""Una consulta por cliente y trámite. Sin persistencia de claves ni sesiones."""
from dataclasses import dataclass

from conxml import servicios
from conxml.catalog.db import Catalogo
from conxml.expediente import Duplicado
from conxml.sat import autorizacion_periodica, portal_documentos
from conxml.sat.boveda_firma import archivos_guardados as guardados, carpeta_boveda_firma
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


def archivos_guardados(config, cliente):
    par = guardados(config, cliente)
    if par:
        return par if not any(p.is_symlink() for p in par) else None
    try:
        destino = carpeta_boveda_firma(config, cliente)
        def archivos(carpeta):
            return [p for p in carpeta.iterdir() if p.suffix.lower() in (".cer", ".key")]
        if destino.exists() and archivos(destino):
            return None
        par = sorted(archivos(destino.parent))
        if len(par) == 2 and all(p.is_file() and not p.is_symlink() for p in par):
            cer, = [p for p in par if p.suffix.lower() == ".cer"]
            key, = [p for p in par if p.suffix.lower() == ".key"]
            return cer, key
    except (ValueError, OSError):
        return None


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


def consultar(config, solicitud, cancelar, desbloqueada=None, vista=None):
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
        if desbloqueada is None:
            clave = autorizacion_periodica.clave_local(config, solicitud.cliente)
            fiel = desbloquear(config, solicitud.cliente, solicitud.rfc, clave)
        else:
            fiel = desbloquear(config, solicitud.cliente, solicitud.rfc, desbloqueada.clave)
            if fiel != desbloqueada:
                return fallo("Cambió la e.firma. Vuelve a desbloquearla.", fallo_acceso=True)
        if cancelar.is_set():
            return fallo("Detenido")
        return portal_documentos.solicitar(solicitud.servicio, solicitud.rfc, fiel=fiel, cancelar=cancelar, vista=vista)
    except ErrorDescargaSAT:
        return fallo("Revisa la vigencia o usa Desbloquear para el lote.")
    except Exception:
        return fallo("No se pudo iniciar el trámite local.")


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
