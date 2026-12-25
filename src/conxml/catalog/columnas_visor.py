"""Orden y encabezados compartidos entre las consultas del visor y las tablas."""

IMPUESTOS = [
    ("iva_exento", "Base exenta", 120),
    ("iva_cero", "Base IVA 0 %", 125),
    ("base_8", "Base IVA 8 %", 125),
    ("iva_8", "IVA 8 %", 100),
    ("base_16", "Base IVA 16 %", 135),
    ("iva_16", "IVA 16 %", 100),
    ("ieps_tras", "IEPS trasladado", 150),
    ("iva_ret", "IVA retenido", 130),
    ("isr_ret", "ISR retenido", 130),
    ("ieps_ret", "IEPS retenido", 140),
]
DESGLOSE_PAGO = [
    ("antes_impuestos", "Antes de impuestos (calc.)", 220),
    ("total_traslados", "Traslados", 110),
    ("total_retenciones", "Retenciones", 125),
]

PARTES = [
    ("emisor_rfc", "RFC emisor", 145),
    ("emisor_nombre", "Nombre emisor", 210),
    ("emisor_regimen", "Régimen fiscal emisor", 210),
    ("receptor_rfc", "RFC receptor", 145),
    ("receptor_nombre", "Nombre receptor", 210),
    ("regimen_fiscal_receptor", "Régimen fiscal receptor", 210),
    ("uso_cfdi", "Uso de CFDI", 180),
    ("complementos", "Complementos del comprobante", 240),
]
REP = [
    ("estatus_rep", "Estado SAT REP", 140),
    ("fecha_rep", "Emisión REP", 145),
    ("serie_rep", "Serie REP", 100),
    ("folio_rep", "Folio REP", 100),
    ("uuid_rep", "UUID REP", 260),
]
FACTURA = [
    ("estatus_factura", "Estado SAT factura", 155),
    ("fecha_emision", "Emisión factura", 145),
    ("serie", "Serie factura", 115),
    ("folio", "Folio factura", 115),
    ("uuid_doc", "UUID factura", 260),
    ("metodo_pago", "Método de pago", 145),
]
APLICACION = [
    ("fecha_pago", "Fecha de pago", 145),
    ("parcialidad", "Parcialidad", 110),
    ("moneda_pago", "Moneda pago", 120),
    ("tipo_cambio", "Tipo de cambio", 140),
    ("moneda_dr", "Moneda DR", 120),
    ("equivalencia_dr", "Equivalencia DR", 140),
    ("objeto_imp_dr", "Objeto imp. DR", 140),
    ("total_factura", "Total factura", 140),
    ("saldo_ant", "Saldo anterior", 140),
    *IMPUESTOS,
    ("base_iva_dr", "Base IVA DR", 116),
    ("iva_dr", "IVA trasladado DR", 164),
    *DESGLOSE_PAGO,
    ("pagado", "Aplicado DR", 116),
    ("aplicado_mxn", "Aplicado en MXN", 148),
    ("saldo_insoluto", "Saldo insoluto", 140),
    ("diferencia", "Diferencia de saldo", 180),
]
IDENTIDAD = [
    ("estatus", "Estado SAT", 120),
    ("fecha", "Fecha de emisión", 156),
    ("serie", "Serie", 85),
    ("folio", "Folio", 85),
    ("uuid", "UUID", 260),
]

TABLAS = {
    "nomina": [
        ("estatus", "Estado SAT", 108),
        ("fecha", "Fecha de emisión", 156),
        ("uuid", "UUID", 240),
        ("emisor_rfc", "RFC Emisor", 110),
        ("emisor_nombre", "Nombre Emisor", 180),
        ("departamento", "Departamento", 124),
        ("num_empleado", "N.º empleado", 124),
        ("receptor_rfc", "RFC empleado", 124),
        ("receptor_nombre", "Empleado", 180),
        ("tipo_regimen", "Régimen laboral", 148),
        ("tipo_nomina", "Tipo de nómina", 140),
        ("periodicidad_pago", "Periodicidad", 124),
        ("fecha_inicial_pago", "Inicio del periodo", 172),
        ("fecha_final_pago", "Fin del periodo", 148),
        ("fecha_pago", "Fecha de pago", 132),
        ("num_dias_pagados", "Días pagados", 124),
        ("salario_base_cot_apor", "Salario base de cotización", 236),
        ("salario_diario_integrado", "Salario diario integrado", 220),
        ("total_gravado", "Gravado", 95),
        ("total_exento", "Exento", 95),
        ("total_percepciones", "Percepciones", 124),
        ("subsidio_causado", "Subsidio causado", 156),
        ("subsidio_pagado", "Subsidio pagado", 148),
        ("otros_sin_subsidio", "Otros sin subsidio", 164),
        ("total_otros_pagos", "Total otros pagos", 164),
        ("subtotal_nomina", "Subtotal calculado", 165),
        ("isr_ret", "ISR retenido", 124),
        ("seguridad_social", "Seguridad social", 156),
        ("otras_deducciones", "Demás deducciones", 164),
        ("total_deducciones", "Deducciones", 116),
        ("neto", "Neto calculado", 140),
        ("total", "Total CFDI", 108),
        ("diferencia", "Neto − total CFDI", 164),
    ],
    "conciliacion": [
        *REP, *PARTES, *FACTURA,
        ("forma_pago", "Forma de pago", 150),
        *APLICACION,
    ],
    "doctos": [*FACTURA, *PARTES, *REP, *APLICACION],
    "pagos": [
        *REP, *PARTES,
        ("fecha_pago", "Fecha de pago", 145),
        ("forma_pago", "Forma de pago", 150),
        ("num_doctos", "Núm. documentos", 145),
        ("moneda", "Moneda", 90),
        ("tipo_cambio", "Tipo de cambio", 140),
        *IMPUESTOS, *DESGLOSE_PAGO,
        ("monto", "Monto", 110),
        ("monto_mxn", "Pago en MXN", 125),
    ],
    "facturas_ppd": [
        *IDENTIDAD, *PARTES,
        ("estado_cobranza", "Estado de pago", 150),
        ("num_doctos", "Aplicaciones", 125),
        ("moneda", "Moneda", 90),
        ("tipo_cambio", "Tipo de cambio", 140),
        ("subtotal", "Subtotal", 110),
        ("descuento", "Descuento", 110),
        *IMPUESTOS,
        ("total_traslados", "Traslados", 110),
        ("total_retenciones", "Retenciones", 125),
        ("total", "Total factura", 130),
        ("pagado", "Pagado en selección", 180),
        ("saldo_pendiente", "Total − pagado", 140),
        ("saldo_ultimo", "Último saldo XML", 156),
    ],
    "facturas_p": [
        *IDENTIDAD, *PARTES,
        ("num_pagos", "Núm. pagos", 108),
        *((k, t + " MXN", w + 40) for k, t, w in IMPUESTOS + DESGLOSE_PAGO),
        ("monto_pagos", "Pagos en MXN", 140),
    ],
}

COLUMNAS_MONETARIAS = frozenset("""
    impuestos_locales importe monto total subtotal descuento saldo precio precio_unitario diferencia
    total_traslados total_retenciones iva_exento iva_cero iva_8 iva_16 isr_ret iva_ret
    ieps_ret ret_isr_125 ret_iva_106 ret_iva_8 ret_iva_6 ret_iva_16 total_percepciones
    total_deducciones total_otros_pagos saldo_ant pagado saldo_insoluto total_factura
    base_8 base_16 ieps_tras antes_impuestos otros_sin_subsidio subtotal_nomina
    saldo_pendiente monto_pagos saldo_ultimo monto_mxn aplicado_mxn base_iva_dr iva_dr
    total_gravado total_exento total_sueldos salario_base_cot_apor salario_diario_integrado
    neto seguridad_social otras_deducciones subsidio_pagado subsidio_causado
""".split())
