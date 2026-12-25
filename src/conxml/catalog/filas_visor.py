"""Formato de una fila del visor, independiente de Tk y de su paginación."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from conxml.cfdi.parser import CFDIParseError, NSMAP, _dec, _fecha, _leer_raiz
from conxml.cfdi.pagos import PAGOS_NS
from conxml.catalog.columnas_visor import TABLAS, PARTES, IMPUESTOS, DESGLOSE_PAGO
from conxml.cfdi import parse_comprobante, parse_nomina
from conxml.cfdi.catalogos import FORMA_PAGO, REGIMEN_FISCAL, TIPO_COMPROBANTE, USO_CFDI, describir
from conxml.export.listado import (COMPLEMENTOS_IGNORADOS, _base_por_factor, _importes,
    _retencion_por_impuesto, _retencion_por_tasa, _suma_importes, _traslado_por_tasa)


def _numero(valor):
    return float(valor) if valor not in (None, '') else None


def _breve(fecha):
    return fecha[:16] if fecha else ''


COLUMNAS = {
    'cfdi40': (
        'verificado',
        'estatus',
        'es_cancelable',
        'estatus_cancelacion',
        'relaciones',
        'uuid',
        'serie',
        'folio',
        'version',
        'tipo',
        'fecha_timbrado',
        'fecha',
        'lugar_expedicion',
        'emisor_rfc',
        'emisor',
        'emisor_regimen',
        'receptor_rfc',
        'receptor',
        'uso_cfdi',
        'regimen_fiscal_receptor',
        'domicilio_fiscal_receptor',
        'forma_pago',
        'metodo_pago',
        'complementos',
        'conceptos',
        'complementos_conceptos',
        'subtotal',
        'descuento',
        'total_traslados',
        'total_retenciones',
        'total',
        'moneda',
        'impuestos_locales',
        'iva_exento',
        'iva_cero',
        'iva_8',
        'iva_16',
        'isr_ret',
        'iva_ret',
        'ieps_ret',
        'ret_isr_125',
        'ret_iva_106',
        'ret_iva_8',
        'ret_iva_6',
        'ret_iva_16',
        'cotejo',
    ),
    **{vista: tuple(c[0] for c in columnas) for vista, columnas in TABLAS.items()},
}


def _fila(vista, datos):
    return tuple(datos[clave] for clave in COLUMNAS[vista])


def _impuestos_locales(fila):
    """Efecto neto del complemento local en el total del comprobante."""
    try:
        raiz = _leer_raiz(Path(fila['ruta']))
    except (CFDIParseError, OSError):
        return None
    nodo = raiz.find('cfdi:Complemento/{http://www.sat.gob.mx/implocal}ImpuestosLocales', NSMAP)
    if nodo is None:
        return None
    traslados = _dec(nodo.get('TotaldeTraslados', '0'))
    retenciones = _dec(nodo.get('TotaldeRetenciones', '0'))
    if traslados is None or retenciones is None:
        return None
    return float(traslados - retenciones)


def cfdi40(fila):
    traslados = _importes(fila['traslados_json'])
    retenciones = _importes(fila['retenciones_json'])
    complementos = [c for c in (fila['complementos'] or '').split(', ') if c and c not in COMPLEMENTOS_IGNORADOS]
    return (
        '',
        fila['estatus'] or 'Sin validar',
        fila['es_cancelable'] or '',
        fila['estatus_cancelacion'] or '',
        fila['relaciones'] or '',
        fila['uuid'],
        fila['serie'] or '',
        fila['folio'] or '',
        fila['version'] or '',
        describir(TIPO_COMPROBANTE, fila['tipo_comprobante']),
        _breve(fila['fecha_timbrado']),
        _breve(fila['fecha']),
        fila['lugar_expedicion'] or '',
        fila['emisor_rfc'] or '',
        fila['emisor_nombre'] or '',
        describir(REGIMEN_FISCAL, fila['emisor_regimen_fiscal']),
        fila['receptor_rfc'] or '',
        fila['receptor_nombre'] or '',
        describir(USO_CFDI, fila['uso_cfdi']),
        describir(REGIMEN_FISCAL, fila['regimen_fiscal_receptor']),
        fila['domicilio_fiscal_receptor'] or '',
        describir(FORMA_PAGO, fila['forma_pago']),
        fila['metodo_pago'] or '',
        ', '.join(complementos) or '',
        fila['conceptos'] or '',
        '',
        _numero(fila['subtotal']),
        _numero(fila['descuento']),
        _suma_importes(traslados),
        _suma_importes(retenciones),
        _numero(fila['total']),
        fila['moneda'] or '',
        _impuestos_locales(fila) if 'ImpuestosLocales' in complementos else None,
        _base_por_factor(traslados, 'Exento'),
        _base_por_factor(traslados, 'Tasa') if any((t.get('tasa_o_cuota') == '0' for t in traslados if t.get('impuesto') == '002' and t.get('tipo_factor') == 'Tasa')) else '',
        _traslado_por_tasa(traslados, '0.08'),
        _traslado_por_tasa(traslados, '0.16'),
        _retencion_por_impuesto(retenciones, '001'),
        _retencion_por_impuesto(retenciones, '002'),
        _retencion_por_impuesto(retenciones, '003'),
        _retencion_por_tasa(retenciones, '001', '0.0125'),
        _retencion_por_tasa(retenciones, '002', '0.106667'),
        _retencion_por_tasa(retenciones, '002', '0.08'),
        _retencion_por_tasa(retenciones, '002', '0.06'),
        _retencion_por_tasa(retenciones, '002', '0.16'),
        fila['cotejo'] if 'cotejo' in fila.keys() else 'Sin revisar',
    )


def _base(fila):
    datos = {k: v if v is not None else '' for k, v in fila.items()}
    datos['estatus'] = fila['estatus'] or 'Sin validar'
    datos['emisor_regimen'] = describir(REGIMEN_FISCAL, fila['emisor_regimen_fiscal'])
    datos['regimen_fiscal_receptor'] = describir(REGIMEN_FISCAL, fila['regimen_fiscal_receptor'])
    datos['uso_cfdi'] = describir(USO_CFDI, fila['uso_cfdi'])
    datos['complementos'] = ', '.join(c for c in datos['complementos'].split(', ')
                                     if c and c not in COMPLEMENTOS_IGNORADOS)
    for clave in ('fecha', 'fecha_timbrado'):
        datos[clave] = _breve(fila[clave])
    for clave in ('subtotal', 'descuento', 'total', 'tipo_cambio'):
        datos[clave] = _numero(fila[clave])
    return datos


def nomina(fila):
    ruta = Path(fila['ruta'])
    nom = None
    if ruta.is_file():
        try:
            nom = parse_nomina(parse_comprobante(ruta))
        except (OSError, CFDIParseError, ValueError):
            pass
    datos = dict.fromkeys(COLUMNAS['nomina'], '')
    datos.update(_base(fila))
    if nom:
        for clave in COLUMNAS['nomina']:
            valor = getattr(nom, clave, None)
            if isinstance(valor, datetime):
                datos[clave] = valor.date().isoformat() if valor != datetime.min else ''
            elif valor is not None:
                datos[clave] = float(valor) if isinstance(valor, Decimal) else valor
        if nom.deducciones:
            grupos = {'002': 'isr_ret', '001': 'seguridad_social'}
            importes = dict.fromkeys([*grupos.values(), 'otras_deducciones'], Decimal(0))
            for d in nom.deducciones:
                if d.importe is not None:
                    importes[grupos.get(d.tipo_deduccion, 'otras_deducciones')] += d.importe
            datos.update({k: float(v) for k, v in importes.items()})
        if nom.total_percepciones is not None or nom.total_otros_pagos is not None:
            subtotal = (nom.total_percepciones or 0) + (nom.total_otros_pagos or 0)
            datos['subtotal_nomina'] = float(subtotal)
            if nom.total_otros_pagos is not None:
                datos['otros_sin_subsidio'] = float(nom.total_otros_pagos - (nom.subsidio_pagado or 0))
            neto = subtotal - (nom.total_deducciones or 0)
            datos['neto'] = float(neto)
            if datos['total'] is not None:
                datos['diferencia'] = float(neto - Decimal(fila['total']))
    return _fila('nomina', datos)


def pesos(monto, moneda, cambio):
    factor = Decimal(1) if moneda == 'MXN' else _dec(cambio)
    if monto not in (None, '') and factor and factor.is_finite() and factor > 0:
        return str(Decimal(monto) * factor)


def _desglosar(traslados, retenciones, monto):
    """Agrupa bases por tasa y reconstruye el importe previo a impuestos sin sumar bases superpuestas."""
    datos = {k: None for k, *_ in IMPUESTOS + DESGLOSE_PAGO}
    datos.update(base_iva_dr=None, iva_dr=None)
    def agregar(k, valor):
        if k and valor is not None:
            datos[k] = (datos[k] or Decimal(0)) + valor

    for t in traslados:
        importe = _dec(t.get('importe'))
        agregar('total_traslados', importe)
        if t['impuesto'] == '003':
            agregar('ieps_tras', importe)
        if t['impuesto'] != '002':
            continue
        base = _dec(t.get('base'))
        agregar('base_iva_dr', base)
        agregar('iva_dr', importe)
        tasa = _dec(t.get('tasa_o_cuota'))
        if t.get('tipo_factor') == 'Exento':
            agregar('iva_exento', base)
        elif tasa == 0:
            agregar('iva_cero', base)
        elif tasa in (Decimal('0.08'), Decimal('0.16')):
            sufijo = str(int(tasa * 100))
            agregar('base_' + sufijo, base)
            agregar('iva_' + sufijo, importe)
    for r in retenciones:
        importe = _dec(r.get('importe'))
        agregar('total_retenciones', importe)
        agregar({'001': 'isr_ret', '002': 'iva_ret', '003': 'ieps_ret'}.get(r['impuesto']), importe)
    if monto is not None and (traslados or retenciones):
        datos['antes_impuestos'] = monto - (datos['total_traslados'] or 0) + (datos['total_retenciones'] or 0)
    return datos


def _impuestos_xml(nodo, sufijo, monto):
    def leer(tag):
        return [dict(impuesto=n.get('Impuesto'+sufijo), importe=n.get('Importe'+sufijo),
                     base=n.get('Base'+sufijo), tipo_factor=n.get('TipoFactor'+sufijo),
                     tasa_o_cuota=n.get('TasaOCuota'+sufijo))
                for n in nodo.iter(f'{{{PAGOS_NS}}}{tag}{sufijo}')]
    return _desglosar(leer('Traslado'), leer('Retencion'), monto)


def _valores_fiscales(info):
    return {k: _numero(info.get(k)) for k, *_ in IMPUESTOS + DESGLOSE_PAGO}


def detalle_rep(ruta, uuid):
    """Recupera atributos no almacenados en el catálogo, incluso en importaciones anteriores."""
    detalles = {}
    try:
        raiz = _leer_raiz(Path(ruta))
    except (OSError, CFDIParseError):
        return detalles
    timbre = raiz.find('cfdi:Complemento/tfd:TimbreFiscalDigital', NSMAP)
    if timbre is None or timbre.get('UUID', '').upper() != uuid.upper():
        return detalles
    for p in raiz.iter(f'{{{PAGOS_NS}}}Pago'):
        fecha = _fecha(p.get('FechaPago'))
        if not fecha:
            continue
        clave = (fecha.isoformat(), p.get('MonedaP'), _dec(p.get('Monto')), p.get('FormaDePagoP'), p.get('NumOperacion') or '')
        impuestos = _impuestos_xml(p, 'P', clave[2])
        impuestos['cambio'] = Decimal(1) if clave[1] == 'MXN' else _dec(p.get('TipoCambioP'))
        detalles[clave] = impuestos if detalles.get(clave, impuestos) == impuestos else {}
        for d in p.iter(f'{{{PAGOS_NS}}}DoctoRelacionado'):
            dr = clave + (d.get('IdDocumento'), _dec(d.get('NumParcialidad')), _dec(d.get('ImpPagado')))
            info = _impuestos_xml(d, 'DR', dr[-1])
            info.update(objeto_imp_dr=d.get('ObjetoImpDR', ''), equivalencia_dr=_dec(d.get('EquivalenciaDR')))
            detalles[dr] = info if detalles.get(dr, info) == info else {}
    return detalles


def _clave_pago(p):
    return (p['fecha_pago'], p['moneda'], _dec(p['monto']), p['forma_pago'], p['num_operacion'] or '')


def _pago(rep, p):
    return dict(_base(rep), uuid_rep=rep['uuid'], serie_rep=rep['serie'] or '', folio_rep=rep['folio'] or '',
                fecha_rep=_breve(rep['fecha']), estatus_rep=rep['estatus'] or 'Sin validar',
                fecha_pago=_breve(p['fecha_pago']), forma_pago=describir(FORMA_PAGO, p['forma_pago']),
                moneda=p['moneda'], moneda_pago=p['moneda'], tipo_cambio=_numero(p['tipo_cambio']))


def pagos(rep, pago, extra, detalle):
    datos = _pago(rep, pago)
    datos.update(_valores_fiscales(detalle.get(_clave_pago(pago), {})))
    datos.update(extra, monto=_numero(pago['monto']),
                 monto_mxn=_numero(pesos(pago['monto'], pago['moneda'], pago['tipo_cambio'])))
    return _fila('pagos', datos)


def _documento(vista, rep, pago, doc, factura, detalle):
    datos = _pago(rep, pago)
    f = _base(factura) if factura else {}
    fecha = f.get('fecha', '')
    clave = _clave_pago(pago) + (doc['uuid_doc'], doc['num_parcialidad'], _dec(doc['imp_pagado']))
    info = detalle.get(clave, {})
    datos.update(_valores_fiscales(info))
    equivalencia = info.get('equivalencia_dr')
    anterior, aplicado, saldo = (_dec(doc[k]) for k in ('imp_saldo_ant', 'imp_pagado', 'imp_saldo_insoluto'))
    diferencia = anterior - aplicado - saldo if None not in (anterior, aplicado, saldo) else None
    factor = Decimal(1) if pago['moneda'] == doc['moneda'] else equivalencia
    mxn = None
    if aplicado is not None and factor and factor.is_finite() and factor > 0:
        mxn = pesos(aplicado / factor, pago['moneda'], pago['tipo_cambio'])
    datos.update(
        uuid_doc=doc['uuid_doc'], serie=doc['serie'] or f.get('serie', ''), folio=doc['folio'] or f.get('folio', ''),
        parcialidad=doc['num_parcialidad'], moneda_dr=doc['moneda'], saldo_ant=_numero(anterior),
        pagado=_numero(aplicado), saldo_insoluto=_numero(saldo), diferencia=_numero(diferencia),
        aplicado_mxn=_numero(mxn), equivalencia_dr=_numero(equivalencia), objeto_imp_dr=info.get('objeto_imp_dr', ''),
        base_iva_dr=_numero(info.get('base_iva_dr')), iva_dr=_numero(info.get('iva_dr')),
        estatus_factura=f.get('estatus', 'Sin validar'), fecha_emision=fecha,
        metodo_pago=f.get('metodo_pago', ''), total_factura=f.get('total'),
    )
    if vista == 'doctos' and f:
        for campo, *_ in PARTES:
            datos[campo] = f[campo]
    return _fila(vista, datos)


def conciliacion(rep, pago, doc, factura, detalle):
    return _documento('conciliacion', rep, pago, doc, factura, detalle)


def doctos(rep, pago, doc, factura, detalle):
    return _documento('doctos', rep, pago, doc, factura, detalle)


def facturas_ppd(f, extra):
    datos = _base(f)
    datos.update(extra)
    info = _desglosar(_importes(f['traslados_json']), _importes(f['retenciones_json']), None)
    datos.update(_valores_fiscales(info))
    datos['saldo_pendiente'] = (datos['total'] or 0) - datos['pagado']
    datos['estado_cobranza'] = ('No pagada' if not extra['num_doctos'] else
                               'Totalmente pagada' if (extra['saldo_ultimo'] or 0) <= 0.01 else 'Parcialmente pagada')
    return _fila('facturas_ppd', datos)


def facturas_p(f, extra, detalle):
    # Usar únicamente los pagos incluidos por el periodo y la selección del visor.
    fechas = (extra['fechas_pago'] or '').split(',')
    pagos_rep = [v for k, v in detalle.items() if len(k) == 5 and k[0] in fechas]
    totales = {}
    if len(pagos_rep) == extra['num_pagos'] and all(p.get('cambio') and p['cambio'] > 0 for p in pagos_rep):
        for clave, *_ in IMPUESTOS + DESGLOSE_PAGO:
            importes = [p[clave] * p['cambio'] for p in pagos_rep if p[clave] is not None]
            if importes and (clave != 'antes_impuestos' or len(importes) == len(pagos_rep)):
                totales[clave] = sum(importes)
    datos = dict(_base(f), num_pagos=extra['num_pagos'], monto_pagos=_numero(extra['monto_pagos']))
    datos.update(_valores_fiscales(totales))
    return _fila('facturas_p', datos)


# Expresiones directas para ordenar sin formatear todas las filas en Python.
EXPRESIONES = {
    'cfdi40': {
        'verificado': "''",
        'cotejo': '{cotejo}',
        'estatus': "COALESCE(NULLIF(c.estatus,''),'Sin validar')",
        'es_cancelable': "COALESCE(NULLIF(c.es_cancelable,''),'')",
        'estatus_cancelacion': "COALESCE(NULLIF(c.estatus_cancelacion,''),'')",
        'relaciones': "COALESCE(NULLIF(c.relaciones,''),'')",
        'uuid': 'c.uuid',
        'serie': "COALESCE(NULLIF(c.serie,''),'')",
        'folio': "COALESCE(NULLIF(c.folio,''),'')",
        'version': "COALESCE(NULLIF(c.version,''),'')",
        'tipo': "cx_describir('TIPO_COMPROBANTE',c.tipo_comprobante)",
        'fecha_timbrado': "substr(COALESCE(c.fecha_timbrado,''),1,16)",
        'fecha': "substr(COALESCE(c.fecha,''),1,16)",
        'lugar_expedicion': "COALESCE(NULLIF(c.lugar_expedicion,''),'')",
        'emisor_rfc': "COALESCE(NULLIF(c.emisor_rfc,''),'')",
        'emisor': "COALESCE(NULLIF(c.emisor_nombre,''),'')",
        'emisor_regimen': "cx_describir('REGIMEN_FISCAL',c.emisor_regimen_fiscal)",
        'receptor_rfc': "COALESCE(NULLIF(c.receptor_rfc,''),'')",
        'receptor': "COALESCE(NULLIF(c.receptor_nombre,''),'')",
        'uso_cfdi': "cx_describir('USO_CFDI',c.uso_cfdi)",
        'regimen_fiscal_receptor': "cx_describir('REGIMEN_FISCAL',c.regimen_fiscal_receptor)",
        'domicilio_fiscal_receptor': "COALESCE(NULLIF(c.domicilio_fiscal_receptor,''),'')",
        'forma_pago': "cx_describir('FORMA_PAGO',c.forma_pago)",
        'metodo_pago': "COALESCE(NULLIF(c.metodo_pago,''),'')",
        'conceptos': "COALESCE(NULLIF(c.conceptos,''),'')",
        'complementos_conceptos': "''",
        'subtotal': "CAST(NULLIF(c.subtotal,'') AS REAL)",
        'descuento': "CAST(NULLIF(c.descuento,'') AS REAL)",
        'total': "CAST(NULLIF(c.total,'') AS REAL)",
        'moneda': "COALESCE(NULLIF(c.moneda,''),'')",
    },
    'nomina': {
        'estatus': "COALESCE(NULLIF(c.estatus,''),'Sin validar')",
        'uuid': 'c.uuid',
        'fecha': "substr(COALESCE(c.fecha,''),1,16)",
        'emisor_rfc': "COALESCE(NULLIF(c.emisor_rfc,''),'')",
        'emisor_nombre': "COALESCE(NULLIF(c.emisor_nombre,''),'')",
        'receptor_rfc': "COALESCE(NULLIF(c.receptor_rfc,''),'')",
        'receptor_nombre': "COALESCE(NULLIF(c.receptor_nombre,''),'')",
        'total': "CAST(NULLIF(c.total,'') AS REAL)",
    },
    'conciliacion': {
        'uuid_rep': 'p.comprobante_uuid',
        'serie_rep': 'c.serie',
        'folio_rep': 'c.folio',
        'fecha_rep': "substr(COALESCE(c.fecha,''),1,16)",
        'fecha_pago': "substr(COALESCE(p.fecha_pago,''),1,16)",
        'forma_pago': "cx_describir('FORMA_PAGO',p.forma_pago)",
        'moneda_pago': "COALESCE(NULLIF(p.moneda,''),'')",
        'uuid_doc': "COALESCE(NULLIF(d.uuid_doc,''),'')",
        'serie': "COALESCE(NULLIF(d.serie,''),f.serie,'')",
        'folio': "COALESCE(NULLIF(d.folio,''),f.folio,'')",
        'moneda_dr': "COALESCE(NULLIF(d.moneda,''),'')",
        'parcialidad': "COALESCE(NULLIF(d.num_parcialidad,''),'')",
        'saldo_ant': "CAST(NULLIF(d.imp_saldo_ant,'') AS REAL)",
        'pagado': "CAST(NULLIF(d.imp_pagado,'') AS REAL)",
        'saldo_insoluto': "CAST(NULLIF(d.imp_saldo_insoluto,'') AS REAL)",
        'total_factura': "CASE WHEN f.uuid IS NOT NULL THEN CAST(NULLIF(f.total,'') AS REAL) ELSE '' END",
    },
    'doctos': {
        'estatus_factura': "COALESCE(NULLIF(CASE WHEN f.uuid IS NOT NULL THEN f.estatus ELSE '' END,''),'Sin validar')",
        'serie': "COALESCE(NULLIF(d.serie,''),NULLIF(CASE WHEN f.uuid IS NOT NULL THEN f.serie ELSE '' END,''),'')",
        'folio': "COALESCE(NULLIF(d.folio,''),NULLIF(CASE WHEN f.uuid IS NOT NULL THEN f.folio ELSE '' END,''),'')",
        'uuid_doc': 'd.uuid_doc',
        'rfc_emisor': "COALESCE(NULLIF(f.emisor_rfc,''),c.emisor_rfc)",
        'nombre_emisor': "COALESCE(NULLIF(f.emisor_nombre,''),c.emisor_nombre)",
        'fecha_pago': "substr(COALESCE(p.fecha_pago,''),1,16)",
        'parcialidad': "COALESCE(NULLIF(d.num_parcialidad,''),'')",
        'saldo_ant': "CAST(NULLIF(d.imp_saldo_ant,'') AS REAL)",
        'pagado': "CAST(NULLIF(d.imp_pagado,'') AS REAL)",
        'saldo_insoluto': "CAST(NULLIF(d.imp_saldo_insoluto,'') AS REAL)",
        'uuid_rep': 'p.comprobante_uuid',
    },
    'facturas_ppd': {
        'estatus': "COALESCE(NULLIF(c.estatus,''),'Sin validar')",
        'uuid': 'c.uuid',
        'serie': "COALESCE(NULLIF(c.serie,''),'')",
        'folio': "COALESCE(NULLIF(c.folio,''),'')",
        'fecha': "substr(COALESCE(c.fecha,''),1,16)",
        'emisor_rfc': "COALESCE(NULLIF(c.emisor_rfc,''),'')",
        'emisor_nombre': "COALESCE(NULLIF(c.emisor_nombre,''),'')",
        'receptor_rfc': "COALESCE(NULLIF(c.receptor_rfc,''),'')",
        'receptor_nombre': "COALESCE(NULLIF(c.receptor_nombre,''),'')",
        'moneda': "COALESCE(NULLIF(c.moneda,''),'')",
        'total': 'COALESCE(CAST(c.total AS REAL),0.0)',
        'pagado': '{pagado}',
        'saldo_pendiente': '(COALESCE(CAST(c.total AS REAL),0.0)-{pagado})',
    },
    'facturas_p': {
        'estatus': "COALESCE(NULLIF(c.estatus,''),'Sin validar')",
        'uuid': 'c.uuid',
        'serie': "COALESCE(NULLIF(c.serie,''),'')",
        'folio': "COALESCE(NULLIF(c.folio,''),'')",
        'fecha': "substr(COALESCE(c.fecha,''),1,16)",
        'emisor_rfc': "COALESCE(NULLIF(c.emisor_rfc,''),'')",
        'emisor_nombre': "COALESCE(NULLIF(c.emisor_nombre,''),'')",
        'receptor_rfc': "COALESCE(NULLIF(c.receptor_rfc,''),'')",
        'receptor_nombre': "COALESCE(NULLIF(c.receptor_nombre,''),'')",
        'num_pagos': '{num_pagos}',
        'monto_pagos': '{monto_pagos}',
    },
    'pagos': {
        'uuid_rep': 'p.comprobante_uuid',
        'serie_rep': 'c.serie',
        'folio_rep': 'c.folio',
        'estatus_rep': 'c.estatus',
        'fecha_pago': "substr(COALESCE(p.fecha_pago,''),1,16)",
        'forma_pago': "cx_describir('FORMA_PAGO',p.forma_pago)",
        'moneda': "COALESCE(NULLIF(p.moneda,''),'')",
        'monto': "CAST(NULLIF(p.monto,'') AS REAL)",
        'num_doctos': '{num_doctos}',
    },
}
