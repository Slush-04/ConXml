"""Visor anual local. Las columnas y su desglose comparten los mismos importes en MXN."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
import sqlite3

from conxml.catalog.db import Catalogo
from conxml.catalog.estados import estado_efectivo, validaciones
from conxml.cfdi.parser import _leer_raiz, CFDIParseError
from conxml.pertenencia import rfc_actual

MESES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre")
TIPOS = {"Ingreso": "I", "Egreso": "E", "Pago": "P"}
BANCO = {"02", "03", "04", "05", "06", "28", "29"}
GASTOS = "Gastos y adquisición"
IMPUESTOS = ("ISR ret.", "IVA ret.", "IEPS ret.", "PODEBI", "POINBI", "No objeto", "Exento",
             "Base 0%", "Base 8%", "Base 16%", "IVA 8%", "IVA 16%", "Base IEPS", "IEPS")
CUENTAS = ("Canceladas", "Vigentes")
CERO = Decimal(0)


@dataclass(frozen=True)
class Filtro:
    tipo: str = "Ingreso"
    metodo: str = "PUE"
    forma: str = "Bancarizado"
    uso: str = GASTOS
    regimen: str = "Todos"
    leyenda: str = "No"


def columnas(tipo):
    importes = ("Pagado",) if tipo == "Pago" else ("Subtotal", "Descuento", "Subtotal − descuento")
    return (*CUENTAS, *importes, *IMPUESTOS, *(("Total",) if tipo != "Pago" else ()))


def _decimal(valor):
    n = Decimal(valor)
    if not n.is_finite():
        raise ValueError
    return n


def _cambio(moneda, valor):
    if moneda == "MXN":
        return Decimal(1)
    if not moneda or not valor or _decimal(valor) <= 0:
        raise ValueError
    return _decimal(valor)


def _impuestos(nodo, factor, sufijo=""):
    cantidades = defaultdict(Decimal)
    for traslado in nodo.findall(f'./{{*}}Impuestos{sufijo}/{{*}}Traslados{sufijo}/{{*}}Traslado{sufijo}'):
        def dato(nombre, defecto=""):
            return traslado.get(nombre + sufijo, defecto)
        base = _decimal(dato("Base")) * factor
        impuesto = _decimal(dato("Importe", "0")) * factor
        if dato("Impuesto") == "003":
            cantidades["Base IEPS"] += base
            cantidades["IEPS"] += impuesto
        elif dato("Impuesto") == "002":
            if dato("TipoFactor") == "Exento":
                cantidades["Exento"] += base
            else:
                tasa = _decimal(dato("TasaOCuota")) * 100
                if tasa not in (0, 8, 16):
                    raise ValueError
                clave = f"{int(tasa)}%"
                cantidades["Base " + clave] += base
                if tasa:
                    cantidades["IVA " + clave] += impuesto
    for ret in nodo.findall(f'./{{*}}Impuestos{sufijo}/{{*}}Retenciones{sufijo}/{{*}}Retencion{sufijo}'):
        campo = {"001": "ISR ret.", "002": "IVA ret.", "003": "IEPS ret."}[ret.get("Impuesto" + sufijo)]
        cantidades[campo] += _decimal(ret.get("Importe" + sufijo)) * factor
    return cantidades


def _factura(raiz, polo):
    factor = _cambio(raiz.get("Moneda"), raiz.get("TipoCambio"))
    montos = _impuestos(raiz, factor)
    montos["Subtotal"] = _decimal(raiz.get("SubTotal")) * factor
    montos["Descuento"] = _decimal(raiz.get("Descuento", "0")) * factor
    montos["Subtotal − descuento"] = montos["Subtotal"] - montos["Descuento"]
    montos["Total"] = _decimal(raiz.get("Total")) * factor
    for concepto in raiz.findall("./{*}Conceptos/{*}Concepto"):
        objeto = concepto.get("ObjetoImp")
        campo = {"01": "No objeto", "05": "PODEBI", "06": polo}.get(objeto)
        if campo in ("No objeto", "PODEBI", "POINBI"):
            neto = _decimal(concepto.get("Importe")) - _decimal(concepto.get("Descuento", "0"))
            montos[campo] += neto * factor
    return dict(montos)


def _pagos(raiz, fila, facturas, anio):
    resultado = []
    pagos = raiz.findall("./{*}Complemento/{*}Pagos/{*}Pago")
    if not pagos:
        raise ValueError
    for pago in pagos:
        fecha = date.fromisoformat(pago.get("FechaPago", "")[:10]).isoformat()
        if not fecha.startswith(anio + "-"):
            continue
        cambio = _cambio(pago.get("MonedaP"), pago.get("TipoCambioP"))
        documentos = pago.findall("./{*}DoctoRelacionado")
        if not documentos:
            raise ValueError
        for doc in documentos:
            uuid = doc.get("IdDocumento", "").upper()
            equivalencia = _decimal(doc.get("EquivalenciaDR", "1"))
            if equivalencia <= 0 or (doc.get("MonedaDR") != pago.get("MonedaP") and not doc.get("EquivalenciaDR")):
                raise ValueError
            factor = cambio / equivalencia
            montos = _impuestos(doc, factor, "DR")
            montos["Pagado"] = _decimal(doc.get("ImpPagado")) * factor
            objeto = doc.get("ObjetoImpDR")
            campo = {"01": "No objeto", "05": "PODEBI", "06": fila["leyenda"]}.get(objeto)
            if campo in ("No objeto", "PODEBI", "POINBI"):
                montos[campo] = montos["Pagado"]
            uso, ruta = facturas.get(uuid, ("", ""))
            resultado.append(dict(fila, fecha=fecha, forma=pago.get("FormaDePagoP", ""),
                                  uso=uso or "", relacionado=uuid, factura=ruta, montos=dict(montos)))
    return resultado


def leer(ruta, cliente, rfc, anio, direccion):
    """Incluye REP emitidos en otro ejercicio y documentos SAT sin XML local."""
    anio = str(int(anio))
    emitidas = direccion == "Emitidas"
    if direccion not in ("Emitidas", "Recibidas"):
        raise ValueError("Dirección inválida")
    campo = "emisor_rfc" if emitidas else "receptor_rfc"
    sentido = "Emitidos" if emitidas else "Recibidos"
    with Catalogo(ruta, solo_lectura=True) as cat:
        db = cat.conn
        db.row_factory = sqlite3.Row
        rfc_actual(db, cliente, rfc)
        fuentes = {}
        metadatos = {}
        for f in db.execute("""SELECT periodo,fecha,completo,datos FROM cotejo_sat
                WHERE cliente=? AND rfc=? AND direccion=?""", (cliente, rfc, sentido)):
            if f["periodo"].startswith(anio + "-"):
                fuentes[f["periodo"][5:]] = (f["fecha"], f["completo"])
            for uuid, dato in json.loads(f["datos"]).items():
                if dato["tipo"] == "P" or f["periodo"].startswith(anio + "-"):
                    metadatos[uuid.upper()] = dict(dato, corte=f["fecha"])
        validados = validaciones(db, cliente, rfc)
        origen = f"""FROM comprobantes c JOIN comprobantes_clientes a ON a.uuid=c.uuid
                     WHERE a.cliente=? AND c.{campo}=?"""
        facturas = {u.upper(): (uso, archivo) for u, uso, archivo in db.execute(
            "SELECT c.uuid,c.uso_cfdi,c.ruta " + origen + " AND c.tipo_comprobante='I'", (cliente,rfc))}
        # El visor no migra un catálogo abierto solo para lectura.
        huella = "c.xml_sha256" if any(
            r[1] == "xml_sha256" for r in db.execute("PRAGMA table_info(comprobantes)")
        ) else "NULL"
        registros = db.execute(f"""SELECT {huella} AS xml_sha256,c.uuid,c.fecha,c.tipo_comprobante,c.ruta,c.emisor_nombre,c.receptor_nombre,
            c.emisor_rfc,c.receptor_rfc,c.estatus,c.estatus_fecha,c.total,c.moneda,c.serie,c.folio """ + origen +
            """ AND (c.fecha LIKE ? OR (c.tipo_comprobante='P' AND EXISTS
            (SELECT 1 FROM pagos p WHERE p.comprobante_uuid=c.uuid AND p.fecha_pago LIKE ?)))
            ORDER BY c.fecha, c.uuid""", (cliente, rfc, anio+"-%", anio+"-%"))
        filas = []
        for c in registros:
            uuid = c["uuid"].upper()
            meta = metadatos.pop(uuid, None)
            fecha = c["fecha"][:10]
            estado = estado_efectivo(c, validados, (meta["sat"], meta["corte"]) if meta else None)
            fallo = ""
            if not meta and fecha.startswith(anio) and fuentes.get(fecha[5:7], ("", False))[1]:
                fallo = "UUID ausente en los metadatos del SAT"
            fila = dict(uuid=uuid, fecha=fecha, emision=fecha, otro_ejercicio=not fecha.startswith(anio), tipo=c["tipo_comprobante"], sat=estado or "Sin validar",
                        nombre=c["receptor_nombre" if emitidas else "emisor_nombre"] or "",
                        rfc=c["receptor_rfc" if emitidas else "emisor_rfc"],
                        folio=(c["serie"] or "") + (c["folio"] or ""), ruta="", relacionado="",
                        metodo="", forma="", uso="", regimen="", leyenda="", montos={}, fallo=fallo)
            try:
                ruta_xml = Path(c["ruta"] or "")
                if ruta_xml.is_symlink() or ruta_xml.suffix.lower() != ".xml" or not ruta_xml.is_file():
                    raise FileNotFoundError
                if not c["xml_sha256"]:
                    fila["fallo"] = "XML anterior sin huella. Reimporta el original verificado"
                    if fecha.startswith(anio):
                        filas.append(fila)
                    continue
                raiz = _leer_raiz(ruta_xml, huella=c["xml_sha256"])
                timbre = raiz.find("./{*}Complemento/{*}TimbreFiscalDigital")
                em, rec = raiz.find("./{*}Emisor"), raiz.find("./{*}Receptor")
                if (timbre is None or timbre.get("UUID", "").upper() != uuid or em is None or rec is None
                        or em.get("Rfc") != c["emisor_rfc"] or rec.get("Rfc") != c["receptor_rfc"]
                        or raiz.get("TipoDeComprobante") != fila["tipo"] or raiz.get("Fecha","")[:10] != fecha
                        or _decimal(raiz.get("Total")) != _decimal(c["total"]) or raiz.get("Moneda") != c["moneda"]):
                    raise ValueError
                if meta and (meta["tipo"] != fila["tipo"] or meta["fecha"][:10] != fecha
                             or meta["emisor"] != em.get("Rfc") or meta["receptor"] != rec.get("Rfc")
                             or _decimal(meta["monto"]) != _decimal(c["total"])
                             or (meta.get("moneda") and meta["moneda"] != c["moneda"])):
                    fila["fallo"] = "Los datos del XML y los metadatos del SAT difieren"
                textos = " ".join(" ".join(x.attrib.values()) for x in
                                  raiz.findall("./{*}Complemento/{*}LeyendasFiscales/{*}Leyenda")).upper()
                polo = next((k for k in ("PODEBI", "POINBI") if k in textos), "")
                fila.update(ruta=str(ruta_xml), metodo=raiz.get("MetodoPago",""), forma=raiz.get("FormaPago",""),
                            uso=rec.get("UsoCFDI",""), leyenda=polo or ("Otra" if textos else ""),
                            regimen=em.get("RegimenFiscal","") if emitidas else rec.get("RegimenFiscalReceptor",""))
                if fila["tipo"] == "P":
                    pagos = _pagos(raiz, fila, facturas, anio)
                    filas.extend(pagos)
                    if not pagos and fecha.startswith(anio):
                        filas.append(dict(fila, fuera=True))
                    continue
                if fila["tipo"] in ("I","E"):
                    fila["montos"] = _factura(raiz, polo)
            except OSError:
                fila["fallo"] = "XML local no disponible"
            except (CFDIParseError, InvalidOperation, ValueError, TypeError, KeyError):
                fila["fallo"] = "XML inconsistente o datos fiscales incompletos"
            if fecha.startswith(anio):
                filas.append(fila)
        for uuid, meta in metadatos.items():
            if meta["fecha"].startswith(anio + "-"):
                filas.append(dict(uuid=uuid, fecha=meta["fecha"][:10], tipo=meta["tipo"], sat=meta["sat"],
                    nombre=meta.get("nombre_receptor" if emitidas else "nombre_emisor", ""),
                    rfc=meta["receptor" if emitidas else "emisor"], folio="", ruta="", relacionado="",
                    metodo="", forma="", uso="", regimen="", leyenda="", montos={},
                    fallo="El SAT lo reporta, falta el XML" + (" · sin fecha de pago" if meta["tipo"]=="P" else "")))
    return filas, fuentes


def motivos(f, criterio):
    if f["tipo"] != TIPOS[criterio.tipo]:
        nombres = {"I":"Ingreso", "E":"Egreso", "P":"Complemento de pago", "N":"Nómina", "T":"Traslado"}
        return [f'Tipo de comprobante · {nombres.get(f["tipo"], f["tipo"])}']
    if f["fallo"]:
        return [f["fallo"]]
    razones = []
    if criterio.regimen != "Todos" and f["regimen"] != criterio.regimen:
        razones.append("Régimen distinto")
    if criterio.leyenda != "Todas" and (("Sí" if f["leyenda"] else "No") != criterio.leyenda
            and f["leyenda"] != criterio.leyenda):
        razones.append("Leyenda fiscal distinta")
    if f["tipo"] != "P" and criterio.metodo != "Ambos" and f["metodo"] != criterio.metodo:
        razones.append("Método " + (f["metodo"] or "sin informar"))
    forma = f["forma"]
    if not (criterio.forma == "Todas" or forma == criterio.forma
            or (criterio.forma == "Bancarizado" and forma in BANCO)
            or (criterio.forma == "Efectivo" and forma == "01")):
        razones.append("Forma " + ("01 · efectivo" if forma == "01" else forma or "sin informar"))
    if not (criterio.uso == "Todos" or criterio.uso == f["uso"]
            or (criterio.uso == GASTOS and f["uso"] in ("G01","G03"))):
        razones.append("Uso " + f["uso"] if f["uso"] else "Falta el uso de la factura relacionada")
    return razones


def calcular(filas, criterio):
    meses = {i: [] for i in range(1,13)}
    otros_pagos = set()
    for f in filas:
        if f["tipo"] == "P" and criterio.tipo != "Pago":
            if f["uuid"] in otros_pagos:
                continue
            otros_pagos.add(f["uuid"])
            f = dict(f, fecha=f.get("emision", f["fecha"]), uso="CP01", forma="", relacionado="", montos={})
            if f.get("otro_ejercicio"):
                continue
        elif f.get("fuera"):
            continue
        razones = motivos(f, criterio)
        if f["sat"] != "Vigente":
            razones.append(f["sat"])
        estado = "Canceladas" if f["sat"] == "Cancelado" and len(razones) == 1 else (
            "Excluidas" if razones else "Vigentes")
        meses[int(f["fecha"][5:7])].append(dict(f, grupo=estado, motivo=" · ".join(razones)))
    return meses


def totales(filas, tipo):
    importes = dict.fromkeys(columnas(tipo), CERO)
    for grupo in CUENTAS:
        importes[grupo] = len({f["uuid"] for f in filas if f["grupo"] == grupo})
    for f in filas:
        if f["grupo"] == "Vigentes":
            for k, valor in f["montos"].items():
                importes[k] += valor
    return importes


def detalle(filas, campo, calcular_aporte=None):
    contados = set()
    for f in filas:
        if campo in CUENTAS:
            aporta = f["grupo"] == campo and f["uuid"] not in contados
            if aporta:
                contados.add(f["uuid"])
            elif f["grupo"] == campo:
                continue
            valor = 1 if aporta else 0
        else:
            valor = (calcular_aporte(f) if calcular_aporte and f["grupo"] == "Vigentes"
                     else f["montos"].get(campo, CERO))
            aporta = f["grupo"] == "Vigentes" and valor != 0
        razon = "" if aporta else f["motivo"] or ("Fuera del conteo" if campo in CUENTAS else "Sin importe en esta columna")
        yield dict(f, incluye=aporta, aporte=valor if aporta else CERO, razon=razon)


def pesos(n):
    return n.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def _pasos_pago(filas):
    """Agrupa por concepto fiscal sin sumar bases superpuestas del mismo pago."""
    bases = ("Exento", "Base 0%", "Base 8%", "Base 16%")
    categorias = ("No objeto", "PODEBI", "POINBI")
    retenciones = ("ISR ret.", "IVA ret.", "IEPS ret.")
    grupos = defaultdict(Decimal)
    for f in filas:
        if f["grupo"] != "Vigentes":
            continue
        m = f["montos"]
        categoria = next((k for k in categorias if m.get(k)), None)
        if categoria:
            # Estas categorías ya contienen el importe pagado completo.
            grupos[categoria] += m["Pagado"]
            continue
        campos = [k for k in bases if m.get(k)]
        if not campos and m.get("Base IEPS"):
            campos.append("Base IEPS")
        if not campos:
            grupos["Pagos sin base desglosada en el XML"] += m["Pagado"]
            continue
        for k in (*campos, "IVA 8%", "IVA 16%", *retenciones):
            grupos[k] += m.get(k, CERO)
        # El IEPS puede estar incluido en la base del IVA.
        if m.get("IEPS"):
            neto = (sum(m[k] for k in campos) + m.get("IVA 8%", CERO) + m.get("IVA 16%", CERO)
                    - sum(m.get(k, CERO) for k in retenciones))
            if not (m["Pagado"] - neto - m["IEPS"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP):
                grupos["IEPS"] += m["IEPS"]
    for k in (*categorias, *bases, "Base IEPS", "Pagos sin base desglosada en el XML",
              "IVA 8%", "IVA 16%", "IEPS", *retenciones):
        if grupos[k]:
            yield ("−" if k in retenciones else "+"), k, grupos[k]


def calculo_periodo(filas, tipo):
    """Operaciones por concepto en MXN con el mismo corte que el visor."""
    tot = totales(filas, tipo)
    if tipo == "Pago":
        pasos = list(_pasos_pago(filas))
        centavos = Decimal("0.01")
        diferencia = tot["Pagado"] - sum((v if op == "+" else -v) for op, _, v in pasos)
        if diferencia.quantize(centavos, rounding=ROUND_HALF_UP):
            pasos.append(("+" if diferencia > 0 else "−", "Diferencia con el importe pagado en los XML", abs(diferencia)))
        final = "Total pagado"
    else:
        yield "", "Subtotal", tot["Subtotal"]
        if tot["Descuento"]:
            yield "−", "Descuento", tot["Descuento"]
            yield "=", "Subtotal − descuento", tot["Subtotal − descuento"]

        # Las bases son informativas. Pueden incluir IEPS o coincidir con otras bases.
        for campo in ("Base 0%", "Base 8%", "Base 16%", "Exento", "No objeto",
                      "PODEBI", "POINBI", "Base IEPS"):
            if tot[campo]:
                yield "↳", campo, tot[campo]

        pasos = []
        for campo in ("IVA 8%", "IVA 16%", "IEPS", "ISR ret.", "IVA ret.", "IEPS ret."):
            if tot[campo]:
                signo = "−" if campo.endswith("ret.") else "+"
                pasos.append((signo, campo, tot[campo]))
        final = "Total calculado"

    saldo = CERO if tipo == "Pago" else tot["Subtotal − descuento"]
    for i, (signo, concepto, monto) in enumerate(pasos):
        saldo += monto if signo == "+" else -monto
        inicial = tipo == "Pago" and i == 0
        yield "" if inicial else signo, concepto, monto
        if not inicial and i < len(pasos) - 1:
            yield "=", "Resultado parcial", saldo
    yield "=", final, tot["Pagado"] if tipo == "Pago" else saldo
    if tipo != "Pago" and tot["Total"] != saldo:
        diferencia = tot["Total"] - saldo
        yield "+" if diferencia > 0 else "−", "Diferencia con el total de los XML", abs(diferencia)
        yield "=", "Total de los XML usado en el visor", tot["Total"]


def clave_paso(pasos, indice):
    # Un mes puede tener varios resultados parciales. Identificarlos por el sumando anterior.
    concepto = pasos[indice][1]
    return concepto, pasos[indice-1][1] if concepto == "Resultado parcial" else ""


def _aporte_paso(tipo, pasos, indice):
    op, concepto, _ = pasos[indice]
    anteriores = [(k, -1 if signo == "−" else 1) for signo, k, _ in pasos[:indice]
                  if signo not in ("=", "↳")]
    total_xml = "Pagado" if tipo == "Pago" else "Total"

    def aporte(f):
        montos = f["montos"]
        if concepto in ("Total pagado", "Total de los XML usado en el visor"):
            return montos[total_xml]
        # Las bases del REP pueden solaparse. Aplicar las mismas reglas que en el cálculo.
        valores = {k: v for _, k, v in _pasos_pago([f])} if tipo == "Pago" else montos
        if op != "=" and not concepto.startswith("Diferencia"):
            return valores.get(concepto, CERO)
        parcial = sum((valores.get(k, CERO) * signo for k, signo in anteriores), CERO)
        if concepto.startswith("Diferencia"):
            diferencia = montos[total_xml] - parcial
            return -diferencia if op == "−" else diferencia
        return parcial

    return aporte


def detalle_calculo(filas, tipo, pasos, indice):
    return detalle(filas, pasos[indice][1], _aporte_paso(tipo, pasos, indice))


def comprobantes_paso(filas, tipo, pasos, indice):
    """Un CFDI de pago puede aportar a través de varios documentos relacionados."""
    aporte = _aporte_paso(tipo, pasos, indice)
    return len({f["uuid"] for f in filas if f["grupo"] == "Vigentes" and aporte(f) != CERO})
