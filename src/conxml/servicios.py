"""Expediente local de documentos obtenidos en el portal del SAT."""
from datetime import datetime, timezone
from pathlib import Path
import re

from cryptography import x509

from conxml.expediente import clasificar, guardar, leer_pdf, rutas_servicio
from conxml.sat.descarga_masiva import _rfc_certificado

PORTAL = "https://www.sat.gob.mx/portal/public/tramites/"
SERVICIOS = {
    "opinion": ("Opinión de cumplimiento 32-D", "https://wwwnp.sat.gob.mx/portal/public/tramites/opinion-del-cumplimiento"),
    "constancia": ("Constancia de situación fiscal", PORTAL + "constancia-de-situacion-fiscal"),
    "certificados": ("Certificados digitales", "https://portalsat.plataforma.sat.gob.mx/RecuperacionDeCertificados/faces/consultaCertificados.xhtml"),
}


def carpeta(config, cliente, rfc, servicio):
    if servicio not in SERVICIOS:
        raise ValueError("Trámite desconocido.")
    return next(rutas_servicio(config, cliente, rfc, servicio))


def archivos(config, cliente, rfc, servicio):
    extension = ".cer" if servicio == "certificados" else ".pdf"
    return sorted((p for ruta in rutas_servicio(config, cliente, rfc, servicio)
                   if ruta.is_dir() for p in ruta.iterdir() if p.suffix.lower() == extension
                   and not p.is_symlink() and p.is_file()), key=lambda p: p.name, reverse=True)


def leer_certificado(datos, rfc):
    cer = x509.load_der_x509_certificate(datos)
    if _rfc_certificado(cer) != rfc:
        raise ValueError("El certificado corresponde a otro RFC.")
    serie = f"{cer.serial_number:x}"
    if re.fullmatch(r"(3[0-9])+", serie):
        serie = bytes.fromhex(serie).decode()
    return cer, serie


def certificado(datos, rfc, ahora=None):
    cer, serie = leer_certificado(datos, rfc)
    ahora = ahora or datetime.now(timezone.utc)
    fin = cer.not_valid_after_utc
    dias = (fin - ahora).days
    if ahora < cer.not_valid_before_utc:
        estado = "Aún no inicia"
    elif ahora > fin:
        estado = "Vencido"
    elif dias < 1:
        estado = "Vence en menos de 24 h"
    else:
        estado = f"{dias} días restantes"
    return f"Serie {serie}  ·  {estado}\nVencimiento local {fin.astimezone():%d/%m/%Y %H:%M}"


def validar_pdf(datos, servicio, rfc):
    identificadores, texto = leer_pdf(datos)
    if rfc not in identificadores:
        raise ValueError("No se encontró el RFC del cliente en la primera página.")
    if clasificar(texto) != servicio:
        raise ValueError("El PDF no coincide con el trámite seleccionado.")


def importar(config, cliente, rfc, servicio, origen: Path):
    carpeta(config, cliente, rfc, servicio)
    extension = ".cer" if servicio == "certificados" else ".pdf"
    if origen.suffix.lower() != extension:
        raise ValueError(f"Selecciona un archivo {extension}.")
    datos = origen.read_bytes()
    if extension == ".cer":
        certificado(datos, rfc)
    else:
        validar_pdf(datos, servicio, rfc)
    return guardar(config, cliente, rfc, servicio, datos)


def guardar_descarga(config, cliente, rfc, servicio, datos):
    """Valida el resultado del navegador contra la solicitud original, nunca el cliente visible."""
    if servicio not in ("opinion", "constancia"):
        raise ValueError("El trámite no admite descargas de PDF.")
    identificadores, texto = leer_pdf(datos)
    if identificadores != {rfc}:
        raise ValueError("El RFC del PDF no es inequívoco o no coincide con el cliente solicitado.")
    if clasificar(texto) != servicio:
        raise ValueError("El PDF recibido no corresponde al trámite solicitado.")
    return guardar(config, cliente, rfc, servicio, datos)
