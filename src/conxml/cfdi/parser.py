"""Parser de CFDI 4.0 basado en lxml.

Solo soporta la versión 4.0 del esquema cfdi; cualquier otro documento
(3.3, nómina como raíz, XML malformado) produce un error claro sin crash.
"""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree

from conxml.cfdi.models import Comprobante, GrupoRelacion, Retencion, Traslado

CFDI_NS = "http://www.sat.gob.mx/cfd/4"
TFD_NS = "http://www.sat.gob.mx/TimbreFiscalDigital"
NSMAP = {"cfdi": CFDI_NS, "tfd": TFD_NS}


class CFDIParseError(Exception):
    """Error al parsear un XML de CFDI."""

    def __init__(self, ruta: Path, mensaje: str) -> None:
        self.ruta = ruta
        super().__init__(f"{ruta}: {mensaje}")


class UnsupportedVersionError(CFDIParseError):
    """El XML no es un CFDI versión 4.0."""


def _dec(value: str | None) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


def _importe_obligatorio(root: etree._Element, campo: str, path: Path) -> Decimal:
    """No confundir un importe ausente o mal formado con el cero válido de un REP."""
    texto = root.get(campo)
    if texto is None or not texto.strip():
        raise CFDIParseError(path, f"falta el importe obligatorio {campo}")
    texto = texto.strip()
    if not re.fullmatch(r"[0-9]{1,18}(?:\.[0-9]{1,6})?", texto):
        raise CFDIParseError(path, f"importe inválido en {campo}")
    return Decimal(texto)


def _fecha(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_traslados(el_impuestos: etree._Element | None) -> list[Traslado]:
    if el_impuestos is None:
        return []
    return [
        Traslado(
            base=_dec(el.get("Base")),
            impuesto=el.get("Impuesto", ""),
            tipo_factor=el.get("TipoFactor", ""),
            tasa_o_cuota=_dec(el.get("TasaOCuota")),
            importe=_dec(el.get("Importe")),
        )
        for el in el_impuestos.xpath("cfdi:Traslados/cfdi:Traslado", namespaces=NSMAP)
    ]


def _parse_retenciones(el_impuestos: etree._Element | None) -> list[Retencion]:
    if el_impuestos is None:
        return []
    return [
        Retencion(
            base=_dec(el.get("Base")),
            impuesto=el.get("Impuesto", ""),
            tipo_factor=el.get("TipoFactor", ""),
            tasa_o_cuota=_dec(el.get("TasaOCuota")),
            importe=_dec(el.get("Importe")),
        )
        for el in el_impuestos.xpath("cfdi:Retenciones/cfdi:Retencion", namespaces=NSMAP)
    ]


def _leer_raiz(path: Path, contenido: bytes | None = None, *, huella: str | None = None) -> etree._Element:
    """Lee CFDI sin cargar DTD, resolver entidades ni permitir acceso a red."""
    if huella is not None and contenido is None:
        contenido = path.read_bytes()
    parser = etree.XMLParser(load_dtd=False, resolve_entities=False, no_network=True, huge_tree=False)
    try:
        with (path.open("rb") if contenido is None else BytesIO(contenido)) as origen:
            tree = etree.parse(origen, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise CFDIParseError(path, f"no es un XML válido: {exc}") from exc
    if tree.docinfo.doctype:
        raise CFDIParseError(path, "no se admite DOCTYPE en CFDI")
    if huella is not None and sha256(contenido).hexdigest() != huella:
        raise CFDIParseError(path, "el XML cambió desde su importación")
    return tree.getroot()


def parse_comprobante(ruta: str | Path, *, contenido: bytes | None = None) -> Comprobante:
    """Parsea un archivo XML de CFDI 4.0 y devuelve su modelo tipado."""
    path = Path(ruta)
    # La huella corresponde exactamente a los bytes interpretados por el lector.
    if contenido is None:
        contenido = path.read_bytes()
    root = _leer_raiz(path, contenido)
    version = root.get("Version")
    if etree.QName(root).localname != "Comprobante" or version != "4.0":
        raise UnsupportedVersionError(
            path, f"solo se soporta CFDI 4.0 (se recibió '{version}')"
        )

    if any(len(root.findall(f"cfdi:{parte}", NSMAP)) > 1 for parte in ("Emisor", "Receptor")):
        raise CFDIParseError(path, "pendiente de revisión: partes ambiguas")
    emisor = root.find("cfdi:Emisor", NSMAP)
    receptor = root.find("cfdi:Receptor", NSMAP)
    tfd = root.find("cfdi:Complemento/tfd:TimbreFiscalDigital", NSMAP)
    complemento = root.find("cfdi:Complemento", NSMAP)
    conceptos_el = root.findall("cfdi:Conceptos/cfdi:Concepto", NSMAP)
    grupos = []
    for nodo in root.findall("cfdi:CfdiRelacionados", NSMAP):
        tipo = nodo.get("TipoRelacion")
        # Conservar también el alias histórico de CfdiRelacionado.
        hijos = nodo.xpath("cfdi:CfdiRelacionado | cfdi:Relacionado", namespaces=NSMAP)
        uuids = [h.get("UUID", "").strip() for h in hijos]
        if not tipo or not tipo.strip() or not uuids or not all(uuids):
            raise CFDIParseError(path, "grupo CfdiRelacionados incompleto")
        grupos.append(GrupoRelacion(tipo, uuids))

    return Comprobante(
        ruta=path,
        version=version,
        serie=root.get("Serie"),
        folio=root.get("Folio"),
        fecha=_fecha(root.get("Fecha")) or datetime.min,
        forma_pago=root.get("FormaPago"),
        metodo_pago=root.get("MetodoPago"),
        tipo_comprobante=root.get("TipoDeComprobante", ""),
        exportacion=root.get("Exportacion"),
        moneda=root.get("Moneda", ""),
        tipo_cambio=_dec(root.get("TipoCambio")),
        subtotal=_importe_obligatorio(root, "SubTotal", path),
        descuento=_dec(root.get("Descuento")),
        total=_importe_obligatorio(root, "Total", path),
        lugar_expedicion=root.get("LugarExpedicion"),
        emisor_rfc=emisor.get("Rfc", "") if emisor is not None else "",
        emisor_nombre=emisor.get("Nombre") if emisor is not None else None,
        emisor_regimen_fiscal=emisor.get("RegimenFiscal") if emisor is not None else None,
        receptor_rfc=receptor.get("Rfc", "") if receptor is not None else "",
        receptor_nombre=receptor.get("Nombre") if receptor is not None else None,
        receptor_uso_cfdi=receptor.get("UsoCFDI") if receptor is not None else None,
        receptor_regimen_fiscal=(
            receptor.get("RegimenFiscalReceptor") if receptor is not None else None
        ),
        receptor_domicilio_fiscal=(
            receptor.get("DomicilioFiscalReceptor") if receptor is not None else None
        ),
        uuid=tfd.get("UUID") if tfd is not None else None,
        fecha_timbrado=_fecha(tfd.get("FechaTimbrado")) if tfd is not None else None,
        rfc_pac=tfd.get("RfcProvCertif") if tfd is not None else None,
        no_certificado_sat=tfd.get("NoCertificadoSAT") if tfd is not None else None,
        no_certificado_emisor=root.get("NoCertificado"),
        conceptos=[el.get("Descripcion", "") for el in conceptos_el],
        complementos=sorted(
            {etree.QName(el).localname for el in complemento} if complemento is not None else []
        ),
        traslados=_parse_traslados(root.find("cfdi:Impuestos", NSMAP)),
        retenciones=_parse_retenciones(root.find("cfdi:Impuestos", NSMAP)),
        grupos_relacion=grupos,
        tipo_relacion=grupos[0].tipo if grupos else None,
        relaciones=[uuid for grupo in grupos for uuid in grupo.uuids],
        xml_sha256=sha256(contenido).hexdigest(),
    )
