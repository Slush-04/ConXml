"""Hojas de Excel con las columnas y las consultas del visor de escritorio."""
from collections import defaultdict
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from conxml.catalog.columnas_visor import TABLAS, COLUMNAS_MONETARIAS
from conxml.catalog.visor import LectorVisor

HOJAS = {
    'conciliacion': 'Conciliación', 'facturas_ppd': 'Facturas PPD',
    'facturas_p': 'Facturas P', 'pagos': 'Pagos', 'doctos': 'Doctos relacionados',
    'nomina': 'Nóminas',
}
IMPORTE = '#,##0.00;[Red](#,##0.00);0.00'
NO_SUMAR = {'saldo_ant', 'saldo_insoluto', 'total_factura', 'salario_base_cot_apor',
            'salario_diario_integrado', 'saldo_ultimo'}
EN_PESOS = {'aplicado_mxn', 'monto_mxn'}
FORMULAS = {
    'subtotal_nomina': '{total_percepciones}+{total_otros_pagos}',
    'otros_sin_subsidio': '{total_otros_pagos}-{subsidio_pagado}',
    'neto': '{subtotal_nomina}-{total_deducciones}',
    'saldo_pendiente': '{total}-{pagado}',
    'monto_mxn': 'IF({moneda}="MXN",{monto},{monto}*{tipo_cambio})',
    'aplicado_mxn': ('{pagado}/IF({moneda_dr}={moneda_pago},1,{equivalencia_dr})'
                     '*IF({moneda_pago}="MXN",1,{tipo_cambio})'),
}


def _encabezados(ws, titulos, dinero=()):
    ws.append(titulos)
    ws.freeze_panes = 'C2'
    ws.sheet_view.showGridLines = False
    ws.row_dimensions[1].height = 34
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToHeight = 0
    ws.page_setup.fitToWidth = 2
    ws.print_title_rows = '1:1'
    for celda in ws[1]:
        color = '11665E' if celda.column in dinero else '203D59'
        celda.fill = PatternFill('solid', fgColor=color)
        celda.font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
        celda.alignment = Alignment(vertical='center', wrap_text=True)
        ws.column_dimensions[celda.column_letter].width = max(17, len(celda.value) + 5)


def _escribir(celda, valor):
    # El texto libre del XML, incluso un folio que empiece con =, es literal.
    celda.value = valor
    if isinstance(valor, str):
        celda.data_type = 's'


def _formula(k, vista, refs):
    if k == 'diferencia':
        expr = '{neto}-{total}' if vista == 'nomina' else '{saldo_ant}-{pagado}-{saldo_insoluto}'
        return '=ROUND(' + expr.format(**refs) + ',10)'
    if k == 'antes_impuestos':
        monto = {'pagos': 'monto', 'facturas_p': 'monto_pagos'}.get(vista, 'pagado')
        return f"={refs[monto]}-{refs['total_traslados']}+{refs['total_retenciones']}"
    if k in FORMULAS:
        return '=' + FORMULAS[k].format(**refs)


def _totales(ws, letras, monedas, con_datos):
    fin = ws.max_row
    ws.auto_filter.ref = ws.dimensions
    if fin == 1:
        return
    campo = 'moneda_dr' if 'moneda_dr' in letras else 'moneda'
    grupos = sorted(monedas) or ['MXN']
    # El total convertido incluye todas las divisas, no solo las operaciones en MXN.
    separar = grupos != ['MXN'] and bool(EN_PESOS & con_datos)
    for moneda in grupos + ([None] if separar else []):
        n = ws.max_row + 1
        ws.cell(n, 1, 'Total ' + moneda if moneda else 'Todo en MXN')
        for k, letra in letras.items():
            if k not in con_datos or k in NO_SUMAR:
                continue
            if k not in COLUMNAS_MONETARIAS and k not in ('num_pagos', 'num_doctos'):
                continue
            pesos = k in EN_PESOS
            if separar and pesos != (moneda is None):
                continue
            rango = f'{letra}2:{letra}{fin}'
            if len(grupos) == 1 or pesos:
                formula = f'=SUBTOTAL(109,{rango})'
            else:
                # SUBTOTAL por fila respeta los filtros y mantiene separadas las divisas.
                m = letras[campo]
                formula = (f'=SUMPRODUCT(--({m}2:{m}{fin}={m}{n}),'
                           f'SUBTOTAL(109,OFFSET({letra}2,ROW({rango})-ROW({letra}2),0,1)))')
            cell = ws[f'{letra}{n}']
            cell.value = formula
            cell.number_format = IMPORTE if k in COLUMNAS_MONETARIAS else '#,##0'
        if campo in letras and moneda:
            _escribir(ws[f'{letras[campo]}{n}'], moneda)
        for cell in ws[n]:
            cell.font = Font(bold=True, color='103C43')
            cell.fill = PatternFill('solid', fgColor='D8EFEA')


def _detalle(ws, lector, resumen, ultimos):
    vista = lector.q.clave
    columnas = TABLAS[vista]
    letras = {k: get_column_letter(i) for i, (k, _, _) in enumerate(columnas, 1)}
    _encabezados(ws, [t for _, t, _ in columnas],
                 {i for i, k in enumerate(letras, 1) if k in COLUMNAS_MONETARIAS})
    for k, letra in letras.items():
        if k.startswith('uuid'):
            ws.column_dimensions[letra].width = 41
        elif 'nombre' in k or 'regimen' in k or k in ('forma_pago', 'uso_cfdi'):
            ws.column_dimensions[letra].width = 42
    monedas, con_datos = set(), set()
    for n, (cliente, valores) in enumerate(lector.filas_reporte(), 2):
        fila = dict(zip(letras, valores, strict=True))
        moneda = fila.get('moneda_dr', fila.get('moneda', 'MXN')) or 'Sin moneda'
        monedas.add(moneda)
        refs = {k: f'{letra}{n}' for k, letra in letras.items()}
        for i, (k, valor) in enumerate(fila.items(), 1):
            if valor is None or valor == '':
                continue
            con_datos.add(k)
            cell = ws.cell(n, i)
            formula = _formula(k, vista, refs)
            if formula:
                cell.value = formula
            elif k.startswith('fecha'):
                cell.value = datetime.fromisoformat(valor).replace(tzinfo=None)
                cell.number_format = 'dd/mm/yyyy hh:mm' if len(valor) > 10 else 'dd/mm/yyyy'
            else:
                _escribir(cell, valor)
            if k in COLUMNAS_MONETARIAS:
                cell.number_format = IMPORTE
            if n % 2:
                cell.fill = PatternFill('solid', fgColor='F1F6FA')
            if k.startswith('estatus') and valor in ('Vigente', 'Cancelado'):
                cell.fill = PatternFill('solid', fgColor='C6EFCE' if valor == 'Vigente' else 'FFC7CE')
            if k == 'saldo_insoluto' and valor > 0:
                cell.fill = PatternFill('solid', fgColor='FFEB9C')
        if vista == 'pagos':
            grupo = resumen[cliente, moneda]
            grupo[0] += 1
            grupo[1] += Decimal(str(fila['monto'] or 0))
        elif vista == 'conciliacion':
            clave = cliente, moneda, fila['uuid_doc']
            orden = (fila['parcialidad'] or 0, fila['fecha_pago'])
            if clave not in ultimos or orden > ultimos[clave][0]:
                ultimos[clave] = orden, fila['saldo_insoluto']
    if 'diferencia' in letras and ws.max_row > 1:
        col = letras['diferencia']
        ws.conditional_formatting.add(f'{col}2:{col}{ws.max_row}', CellIsRule(
            operator='notEqual', formula=['0'], fill=PatternFill('solid', fgColor='FFD9CC')))
    _totales(ws, letras, monedas, con_datos)


def exportar(catalogo, destino, consulta, seleccion_boveda):
    wb = Workbook()
    wb.remove(wb.active)
    resumen = defaultdict(lambda: [0, Decimal(0), 0, Decimal(0)])
    ultimos = {}
    vistas = ['nomina'] if consulta.modo == 'nomina' else [k for k in HOJAS if k != 'nomina']
    for vista in vistas:
        q = consulta if vista == consulta.clave else replace(consulta, vista=vista, orden=None)
        lector = LectorVisor(catalogo, q, seleccion_boveda=seleccion_boveda)
        _detalle(wb.create_sheet(HOJAS[vista]), lector, resumen, ultimos)
    if consulta.modo == 'pagos':
        for (cliente, moneda, _), (_, saldo) in ultimos.items():
            if saldo is not None and saldo > 0:
                grupo = resumen[cliente, moneda]
                grupo[2] += 1
                grupo[3] += Decimal(str(saldo))
        ws = wb.create_sheet('Resumen')
        _encabezados(ws, ['Cliente', 'Moneda', 'Pagos', 'Monto total', 'Facturas pendientes', 'Último saldo insoluto'])
        for (cliente, moneda), datos in sorted(resumen.items(), key=lambda item: (item[0][0] or '', item[0][1])):
            ws.append([None, None, *datos])
            _escribir(ws.cell(ws.max_row, 1), cliente)
            _escribir(ws.cell(ws.max_row, 2), moneda)
            for i in (4, 6):
                ws.cell(ws.max_row, i).number_format = IMPORTE
        ws.auto_filter.ref = ws.dimensions
    wb.active = wb[HOJAS[consulta.clave]]
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return destino
