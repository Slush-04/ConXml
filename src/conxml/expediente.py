"""Clasificación conservadora de documentos fiscales locales."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re
import tempfile
import unicodedata

from cryptography import x509
import pypdfium2 as pdfium

from conxml.boveda import MESES_LARGOS, clave_segura
from conxml.sat.descarga_masiva import _rfc_certificado

CATEGORIAS = {
    "opinion": "Opinión 32-D",
    "constancia": "Constancia fiscal",
    "cedula": "Cédula fiscal",
    "declaraciones": "Declaraciones",
    "acuses": "Acuses",
    "lineas": "Líneas de captura",
    "pagos": "Comprobantes de pago",
    "notificaciones": "Notificaciones",
    "devoluciones": "Devoluciones",
    "retenciones": "Retenciones",
    "certificados": "Certificados",
}
RFC = re.compile(r"[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}")
PATRON_RFC = re.compile(rf"(?<![A-ZÑ&]){RFC.pattern}(?![A-Z0-9])")


def raiz(config, cliente, rfc):
    if not cliente or not RFC.fullmatch(rfc):
        raise ValueError("Selecciona un cliente con RFC válido en Cambiar cliente.")
    return config.base / "clientes" / clave_segura(cliente) / "servicios" / rfc


def leer_pdf(datos):
    if b"%%EOF" not in datos[-4096:]:
        raise ValueError("PDF incompleto o no válido. Espera a que termine la descarga.")
    try:
        with pdfium.PdfDocument(datos) as doc:
            pagina = doc[0]
            texto = pagina.get_textpage().get_text_bounded().upper()
    except Exception as exc:
        raise ValueError("No se pudo leer la primera página del PDF.") from exc
    rfcs = set(PATRON_RFC.findall(texto))
    texto = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return rfcs, re.sub(r"\s+", " ", texto).strip()


def clasificar(texto):
    compacto = texto.replace(" ", "")
    if "CONSTANCIADESITUACIONFISCAL" in compacto and "OPINIONDELCUMPLIMIENTO" in compacto:
        raise ValueError("Hay más de un trámite en la primera página.")
    if "CONSTANCIADESITUACIONFISCAL" in compacto:
        return "constancia"
    if "OPINION" in compacto and "CUMPLIMIENTO" in compacto:
        return "opinion"
    if "CEDULADEIDENTIFICACIONFISCAL" in compacto:
        return "cedula"
    # Un acuse puede contener los títulos de la declaración y su línea de captura.
    for categoria, patron in (
        ("devoluciones", r"(SOLICITUD|RESOLUCION|AUTORIZACION) DE DEVOLUCION"),
        ("notificaciones", r"(AVISO DE |ACUSE DE |CONSTANCIA DE )?NOTIFICACION ELECTRONICA|BUZON TRIBUTARIO.{0,80}NOTIFICACION"),
        ("pagos", r"(COMPROBANTE|RECIBO BANCARIO) DE PAGO"),
        ("acuses", r"ACUSE DE (RECIBO|RECEPCION|PRESENTACION)"),
        ("retenciones", r"(CONSTANCIA DE RETENCIONES|RETENCIONES E INFORMACION DE PAGOS)"),
        ("declaraciones", r"DECLARACION (PROVISIONAL|ANUAL|MENSUAL|DEFINITIVA|DEL EJERCICIO|DE IMPUESTOS|INFORMATIVA)|TIPO DE DECLARACION"),
        ("lineas", r"LINEA DE CAPTURA"),
    ):
        if re.search(patron, texto):
            return categoria
    raise ValueError("Tipo de documento no reconocido.")


def periodo(texto):
    ejercicio = re.search(r"\bEJERCICIO(?: FISCAL| DE LA DECLARACION)?\s*:?\s*((?:19|20)\d{2})\b", texto)
    if not ejercicio:
        return ""
    anio = ejercicio[1]
    meses = "|".join(m.upper() for m in MESES_LARGOS)
    mes = re.search(rf"\bPERIODO(?: DE LA DECLARACION)?\s*:?\s*({meses})\b", texto)
    if not mes:
        return anio
    return f"{anio}-{MESES_LARGOS.index(mes[1].title()) + 1:02}"


@dataclass(frozen=True)
class Documento:
    ruta: Path
    categoria: str
    periodo: str
    fecha: datetime


def listar(config, cliente, rfc):
    base = raiz(config, cliente, rfc)
    documentos = []
    for categoria in CATEGORIAS:
        carpeta = base / categoria
        for archivo in carpeta.rglob("*.cer" if categoria == "certificados" else "*.pdf"):
            if archivo.is_symlink() or not archivo.is_file() or not archivo.resolve().is_relative_to(base.resolve()):
                continue
            partes = archivo.relative_to(carpeta).parts[:-1]
            documentos.append(Documento(archivo, categoria, "-".join(partes),
                                         datetime.fromtimestamp(archivo.stat().st_mtime)))
    return sorted(documentos, key=lambda d: d.fecha, reverse=True)


@dataclass(frozen=True)
class Resultado:
    origen: Path
    estado: str
    detalle: str
    destino: Path | None = None


def archivar(config, clientes, origen):
    try:
        extension = origen.suffix.lower()
        if origen.is_symlink() or extension not in {".pdf", ".cer"}:
            raise ValueError("Selecciona un PDF o un certificado .cer original.")
        datos = origen.read_bytes()
        fecha = ""
        if extension == ".cer":
            rfc = _rfc_certificado(x509.load_der_x509_certificate(datos))
            categoria = "certificados"
        else:
            rfcs, texto = leer_pdf(datos)
            if len(rfcs) != 1:
                raise ValueError("Se necesita un único RFC legible en la primera página.")
            rfc = next(iter(rfcs))
            categoria = clasificar(texto)
            fecha = periodo(texto)
        coincidencias = [c for c in clientes if c["rfc"] == rfc]
        if len(coincidencias) != 1:
            raise ValueError(f"{rfc} · Se necesita un único cliente activo con ese RFC.")
        cliente = coincidencias[0]
        destino = guardar(config, cliente["clave"], rfc, categoria, datos, fecha)
        return Resultado(origen, "Archivado", f"{rfc} · {CATEGORIAS[categoria]} {fecha}", destino)
    except Duplicado as exc:
        return Resultado(origen, "Duplicado", str(exc))
    except (OSError, ValueError, RuntimeError) as exc:
        return Resultado(origen, "Pendiente", str(exc))


class Duplicado(ValueError):
    pass


def guardar(config, cliente, rfc, categoria, datos, fecha=""):
    """Guarda una copia validada. La huella también reconoce los nombres anteriores."""
    if categoria not in CATEGORIAS:
        raise ValueError("Categoría de expediente desconocida.")
    base = raiz(config, cliente, rfc)
    extension = ".cer" if categoria == "certificados" else ".pdf"
    huella = sha256(datos).hexdigest()[:16]
    if any(base.glob(f"**/*_{huella}{extension}")):
        raise Duplicado(f"{rfc} · Este archivo ya está en el expediente.")
    destino = base / categoria
    if fecha and categoria not in {"opinion", "constancia", "certificados"}:
        if not re.fullmatch(r"\d{4}(-\d{2})?", fecha):
            raise ValueError("Periodo no válido.")
        destino = destino.joinpath(*fecha.split("-"))
    destino.mkdir(parents=True, exist_ok=True, mode=0o700)
    ruta = destino / f"{datetime.now():%Y%m%d_%H%M%S}_{rfc}_{categoria}_{huella}{extension}"
    # El monitor y la lista de documentos solo deben ver copias completas.
    with tempfile.NamedTemporaryFile(dir=destino, prefix=".expediente-", delete=False) as archivo:
        temporal = Path(archivo.name)
        try:
            archivo.write(datos)
            archivo.close()
            temporal.replace(ruta)
        finally:
            temporal.unlink(missing_ok=True)
    return ruta
