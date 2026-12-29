"""DIOT desde 2025. Los índices corresponden al número de campo SAT (1 a 54)."""
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import re

from lxml import etree

from conxml.catalog.db import Catalogo
from conxml.catalog.estados import estado_efectivo, validaciones
from conxml.cfdi.parser import CFDIParseError, _leer_raiz

OPERACIONES = ("02 Bienes", "03 Servicios profesionales", "06 Uso o goce temporal",
               "08 Transferencia virtual", "85 Otros")
POR_TERCERO = {
    "04": OPERACIONES,
    "05": (*OPERACIONES[:2], "07 Importación"),
    "15": ("87 Operaciones globales",),
}
RUBROS = ("Frontera norte", "Frontera sur", "Nacional 16%", "Aduana 16%", "Intangibles y servicios 16%")
ADICIONALES = ("IVA retenido", "Importación exenta", "Exentos", "Tasa 0%",
               "No objeto nacional", "No objeto sin establecimiento")
SECCIONES = (
    ("Actos pagados", 8, ("Base", "Devoluciones")),
    ("IVA acreditable", 18, ("Gravadas", "Proporción")),
    ("IVA no acreditable", 28, ("Proporción", "Sin requisitos", "Exentas", "No objeto")),
)


@dataclass
class Proveedor:
    rfc: str
    nombre: str = ""
    operacion: str = ""
    efectos: str = ""
    montos: dict[int, Decimal] = field(default_factory=dict)
    notas: list[str] = field(default_factory=list)

    tercero: str = "04"
    identificacion: str = ""
    pais: str = ""
    jurisdiccion: str = ""

    revisado: bool = False

    @property
    def avisos(self):
        return [n for n in self.notas if n.startswith("⚠")]

    def sumar(self, campo, monto):
        self.montos[campo] = self.montos.get(campo, Decimal(0)) + monto

    def entero(self, campo):
        return int(self.montos.get(campo, Decimal(0)).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def fila(self):
        if self.avisos and not self.revisado:
            raise ValueError("Confirma los avisos del proveedor antes de exportar.")
        cabecera = [self.tercero, self.operacion, self.rfc, "", "", "", ""]
        if self.tercero == "05":
            campos = [self.identificacion, self.nombre, self.pais, self.jurisdiccion]
            if (not self.identificacion or not self.nombre or not re.fullmatch("[A-Z]{3}", self.pais)
                    or (self.pais == "ZZZ") != bool(self.jurisdiccion)
                    or any(len(v) > n or any(c in v for c in "|\r\n")
                           for v, n in zip(campos, (40, 300, 3, 300)))):
                raise ValueError("Revisa identificación, nombre, país y jurisdicción del extranjero.")
            cabecera[2:] = ["", *campos]
        elif self.tercero == "15":
            cabecera[2] = "XAXX010101000"
        elif not re.fullmatch(r"[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}", self.rfc) or self.rfc in (
            "XAXX010101000", "XEXX010101000"
        ):
            raise ValueError("Se requiere un RFC nacional específico.")
        if (self.operacion not in [o[:2] for o in POR_TERCERO.get(self.tercero, ())]
                or self.efectos not in ("01", "02")):
            raise ValueError("Revisa la operación y la manifestación fiscal.")
        valores = {i: self.entero(i) for i in range(8, 54)}
        if not any(valores.values()) or any(v < 0 or v >= 10**14 for v in valores.values()):
            raise ValueError("Verifica los importes. Se requieren montos positivos de hasta 14 dígitos.")
        for i, rubro in enumerate(RUBROS):
            base = valores[8 + 2*i]
            if valores[9 + 2*i] > base or (not base and (valores[18 + 2*i] or valores[19 + 2*i])):
                raise ValueError(f"{rubro} · Revisa base, devoluciones e IVA acreditable.")
        return "|".join([*cabecera,
                         *(str(v) if v else "" for v in valores.values()), self.efectos])


def archivo(proveedores):
    lineas = {}
    for p in proveedores:
        identidad = {"05": (p.pais, p.identificacion), "15": "Global"}.get(p.tercero, p.rfc)
        clave = p.tercero, identidad, p.operacion
        if clave in lineas:
            raise ValueError(f"{identidad} · Operación duplicada.")
        try:
            lineas[clave] = p.fila()
        except ValueError as exc:
            raise ValueError(f"{identidad} · {exc}") from exc
    if not lineas:
        raise ValueError("No hay operaciones para exportar.")
    return "\r\n".join(lineas.values()).encode("utf-8")


def _impuestos(p, nodo, sufijo="", egreso=False):
    if nodo is None:
        raise ValueError("Sin desglose de IVA")
    encontrado = False
    for t in nodo.findall(f'./{{*}}Traslados{sufijo}/{{*}}Traslado{sufijo}'):
        if t.get("Impuesto"+sufijo) != "002":
            continue
        encontrado = True
        base = Decimal(t.attrib["Base"+sufijo])
        if t.get("TipoFactor"+sufijo) == "Exento":
            p.sumar(50, -base if egreso else base)
            continue
        tasa = Decimal(t.attrib["TasaOCuota"+sufijo])
        if tasa == 0:
            p.sumar(51, -base if egreso else base)
        elif tasa == Decimal(".16"):
            p.sumar(13 if egreso else 12, base)
            iva = Decimal(t.attrib["Importe"+sufijo])
            p.sumar(22, -iva if egreso else iva)
        else:
            raise ValueError(f"Clasificar manualmente tasa {tasa} · base {base}")
    for t in nodo.findall(f'./{{*}}Retenciones{sufijo}/{{*}}Retencion{sufijo}'):
        if t.get("Impuesto"+sufijo) == "002":
            iva = Decimal(t.attrib["Importe"+sufijo])
            p.sumar(48, -iva if egreso else iva)
            encontrado = True
    if not encontrado:
        raise ValueError("Sin IVA identificado")


def _estados_recibidos(conn, cliente, rfc):
    # Un REP puede aplicarse en un mes distinto al de su emisión.
    puntuales = validaciones(conn, cliente, rfc)
    cortes = {}
    for mes, fecha, datos in conn.execute("""
            SELECT periodo,fecha,datos FROM cotejo_sat
            WHERE cliente=? AND rfc=? AND direccion='Recibidos'""", (cliente, rfc)):
        for uuid, meta in json.loads(datos).items():
            cortes[mes, uuid.upper()] = (meta["sat"], fecha)

    def resolver(fila):
        meta = cortes.get((fila["fecha"][:7], fila["uuid"].upper()))
        return estado_efectivo(fila, puntuales, meta)

    return resolver


def _conciliacion(conn, cliente, rfc, resolver):
    """Considera también REP de otros meses para no duplicar una factura PUE."""
    docs = {}
    referencias = Counter()
    for fila in conn.execute("""
        SELECT c.uuid, c.tipo_comprobante, c.emisor_rfc, c.metodo_pago, c.estatus, c.estatus_fecha, c.fecha,
               d.uuid_doc, d.num_parcialidad
          FROM comprobantes c JOIN comprobantes_clientes cc ON cc.uuid=c.uuid
          LEFT JOIN pagos pg ON pg.comprobante_uuid=c.uuid
          LEFT JOIN doctos_relacionados d ON d.pago_id=pg.id
         WHERE cc.cliente=? AND upper(c.receptor_rfc)=? AND c.tipo_comprobante IN ('I','P')
    """, (cliente, rfc)):
        estado = resolver(fila)
        if fila["tipo_comprobante"] == "I":
            docs[fila["uuid"].upper()] = dict(fila, estatus=estado)
        elif fila["uuid_doc"] and estado != "Cancelado":
            referencias[fila["uuid_doc"].upper(), fila["num_parcialidad"]] += 1
    return docs, referencias


def _validar_pago(pago, c, docs, referencias):
    avisos = []
    relacionados = pago.findall("{*}DoctoRelacionado")
    if not relacionados:
        raise ValueError("Pago sin documentos relacionados")
    for d in relacionados:
        uuid = d.attrib["IdDocumento"].upper()
        numero = int(d.get("NumParcialidad", "0"))
        if referencias[uuid, numero] > 1:
            raise ValueError(f"Parcialidad {numero} repetida para {uuid}. Conciliar los REP")
        factura = docs.get(uuid)
        if factura is None:
            avisos.append(f"⚠ Factura no localizada · {uuid}")
            continue
        estado = (factura["estatus"] or "").strip().lower()
        if estado in ("cancelado", "cancelada") or factura["emisor_rfc"] != c["emisor_rfc"]:
            raise ValueError(f"Factura cancelada o de otro emisor · {uuid}")
        if estado != "vigente":
            avisos.append(f"⚠ Confirma vigencia de factura · {uuid}")
        if factura["metodo_pago"] == "PUE":
            avisos.append(f"⚠ PUE con complemento · se propone solo el pago del REP · {uuid}")
    return avisos


def _leer(c, periodo, docs, referencias):
    ruta = Path(c["ruta"])
    if ruta.is_symlink() or not ruta.is_file():
        raise ValueError("XML local no disponible")
    huella = c["xml_sha256"] if "xml_sha256" in c.keys() else None
    if "xml_sha256" in c.keys() and not huella:
        raise ValueError("XML anterior sin huella. Reimporta el original verificado")
    try:
        raiz = _leer_raiz(ruta, huella=huella)
    except CFDIParseError as exc:
        raise ValueError("XML modificado o inválido. Recupera el original") from exc
    sello = raiz.find(".//{*}TimbreFiscalDigital")
    if (sello is None or sello.get("UUID", "").upper() != c["uuid"].upper()
            or raiz.find("{*}Emisor").attrib["Rfc"].upper() != c["emisor_rfc"].upper()
            or raiz.find("{*}Receptor").attrib["Rfc"].upper() != c["receptor_rfc"].upper()):
        raise ValueError("XML distinto al catalogado")
    p = Proveedor(c["emisor_rfc"])
    tipo = c["tipo_comprobante"]
    if tipo == "P":
        pagos = raiz.findall("./{*}Complemento/{*}Pagos/{*}Pago")
        for pago in pagos:
            if not pago.get("FechaPago", "").startswith(periodo):
                continue
            if pago.get("MonedaP") != "MXN":
                raise ValueError("Convertir pago a MXN")
            p.notas.extend(_validar_pago(pago, c, docs, referencias))
            _impuestos(p, pago.find("{*}ImpuestosP"), "P")
            p.notas.append("Pago " + pago.get("FechaPago")[:10] + " · " + ", ".join(
                d.get("IdDocumento", "") for d in pago.findall("{*}DoctoRelacionado")))
        if not p.notas:
            raise ValueError("Verificar fecha del complemento")
    else:
        if raiz.get("Moneda") != "MXN":
            raise ValueError("Convertir comprobante a MXN")
        if tipo == "I" and raiz.get("MetodoPago") != "PUE":
            raise ValueError("Verificar método de pago")
        conceptos = raiz.findall("./{*}Conceptos/{*}Concepto")
        no_objeto = [t for t in conceptos if t.get("ObjetoImp") == "01"]
        if no_objeto:
            monto = sum(Decimal(t.attrib["Importe"]) - Decimal(t.get("Descuento", "0"))
                        for t in no_objeto)
            p.sumar(52, -monto if tipo == "E" else monto)
            p.notas.append(f"⚠ ObjetoImp 01 · {monto:,.2f} MXN. Confirma procedencia y campo 52 o 53.")
        if not no_objeto or len(no_objeto) != len(conceptos):
            _impuestos(p, raiz.find("{*}Impuestos"), egreso=tipo == "E")
    # La retención de este periodo se informa en 48. Su entero y posterior
    # acreditamiento requieren evidencia ajena al XML (LIVA art. 5, IV).
    retenido = p.montos.get(48, 0)
    if retenido:
        trasladado = p.montos.get(22, 0)
        if abs(retenido) > abs(trasladado):
            raise ValueError("Retención mayor al IVA trasladado. Conciliar manualmente")
        p.sumar(22, -retenido)
        p.notas.append(f"⚠ IVA trasladado {trasladado:,.2f} · retenido {retenido:,.2f} "
                       f"· propuesta {trasladado-retenido:,.2f}. Verifica entero y periodos previos.")
    return p


def generar(db_path, cliente, periodo):
    with Catalogo(db_path) as cat:
        # Usar la misma instantánea para vigencias, facturas, REP y candidatos.
        cat.conn.execute("BEGIN")
        ficha = cat.obtener_cliente(cliente)
        if not ficha or not ficha["rfc"]:
            raise ValueError("Configura el RFC del cliente para identificar XML recibidos.")
        rfc = ficha["rfc"].strip().upper()
        resolver = _estados_recibidos(cat.conn, cliente, rfc)
        docs, referencias = _conciliacion(cat.conn, cliente, rfc, resolver)
        vinculadas = {uuid for uuid, _ in referencias}
        filas = cat.conn.execute("""
            SELECT c.* FROM comprobantes c JOIN comprobantes_clientes cc ON cc.uuid=c.uuid
            WHERE cc.cliente=? AND upper(c.receptor_rfc)=?
              AND ((c.tipo_comprobante IN ('I','E') AND c.fecha LIKE ?
                    AND (c.tipo_comprobante='E' OR coalesce(c.metodo_pago,'')!='PPD'))
                OR (c.tipo_comprobante='P' AND EXISTS (
                    SELECT 1 FROM pagos WHERE comprobante_uuid=c.uuid AND fecha_pago LIKE ?)))
            ORDER BY c.emisor_rfc,c.fecha
        """, (cliente, rfc, periodo+"%", periodo+"%")).fetchall()
    grupos = {}
    cancelados = 0
    for c in filas:
        estado = (resolver(c) or "").strip().lower()
        if estado in ("cancelado", "cancelada"):
            cancelados += 1
            continue
        clave = c["emisor_rfc"] or ""
        p = grupos.setdefault(clave, Proveedor(clave, c["emisor_nombre"] or ""))
        origen = {"P": "REP", "I": "PUE", "E": "Egreso"}[c["tipo_comprobante"]]
        p.notas.append(f"{origen} · {c['uuid']} · {estado or 'sin verificar'}")
        try:
            if estado != "vigente":
                p.notas.append(f"⚠ Verifica estatus SAT · {c['uuid']}")
            if c["tipo_comprobante"] == "I" and c["uuid"].upper() in vinculadas:
                p.notas.append("⚠ PUE sin sumar por estar vinculada a REP. Verifica fecha e importe.")
                continue
            if c["tipo_comprobante"] == "I":
                p.notas.append(f"⚠ Confirma pago PUE · emisión {c['fecha'][:10]} · {c['total']} {c['moneda']}")
            if c["tipo_comprobante"] == "E":
                p.notas.append("⚠ Confirma la aplicación del egreso en este periodo.")
            parcial = _leer(c, periodo, docs, referencias)
        except (OSError, etree.XMLSyntaxError, ValueError, KeyError, ArithmeticError, AttributeError) as exc:
            p.notas.append(f"⚠ XML sin sumar · {c['uuid']} · {exc}")
            continue
        p.notas.extend(parcial.notas)
        for i, monto in parcial.montos.items():
            p.sumar(i, monto)
    return rfc, list(grupos.values()), cancelados
