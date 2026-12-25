"""Tests del export de conciliación de pagos a Excel."""

import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

from conxml.catalog.columnas_visor import TABLAS
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.export.pagos import exportar_pagos

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture()
def catalogo(tmp_path):
    lib = Catalogo(tmp_path / "catalogo.db")
    carpeta = tmp_path / "cliente1"
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre in [
        "ingreso_iva.xml",  # uuid 123E4567... (pagado por pago_rep_basico)
        "ingreso_descuento.xml",  # uuid 5A6B7C8D... (pagado por pago_rep_multiple)
        "pago_rep_basico.xml",
        "pago_rep_multiple.xml",
    ]:
        shutil.copy2(FIXTURES / nombre, carpeta / nombre)
    lib.crear_cliente("1", "1", "EKU9003173C9")
    importar_carpeta(lib, carpeta, "1")
    for fila in lib.consulta():
        lib.asignar_estatus(fila["uuid"], "Vigente")
    yield lib
    lib.close()


def test_conciliacion_formato_plano(catalogo, tmp_path):
    destino = exportar_pagos(catalogo, tmp_path / "salida" / "pagos.xlsx")

    wb = load_workbook(destino)
    from conxml.export.visor import HOJAS
    for vista, hoja in HOJAS.items():
        if vista == "nomina":
            continue
        assert [c.value for c in wb[hoja][1]] == [t for _, t, _ in TABLAS[vista]]
    ws = wb["Conciliación"]
    assert ws.auto_filter.ref.endswith("6")  # 5 aplicaciones
    assert wb["Pagos"].auto_filter.ref.endswith("4")  # 3 pagos
    assert wb["Facturas P"].auto_filter.ref.endswith("3")  # 2 REP
    claves = [k for k, _, _ in TABLAS["conciliacion"]]
    filas = [dict(zip(claves, row, strict=True)) for row in ws.iter_rows(min_row=2, max_row=6)]
    primera = filas[0]
    assert primera["uuid_rep"].value == "A1B2C3D4-E5F6-4A7B-8C9D-0E1F2A3B4C5D"
    assert primera["fecha_pago"].value.isoformat() == "2024-02-01T10:00:00"
    assert primera["uuid_doc"].value == "123E4567-E89B-12D3-A456-426614174000"
    assert primera["estatus_factura"].value == "Vigente"
    assert primera["parcialidad"].value == 1
    assert primera["saldo_insoluto"].value == 0
    assert primera["forma_pago"].value == "03 - Transferencia electrónica de fondos"
    assert primera["emisor_regimen"].value.startswith("601")
    assert primera["uso_cfdi"].value.startswith("CP01")
    assert primera["complementos"].value == "Pagos"
    assert primera["regimen_fiscal_receptor"].value
    assert primera["diferencia"].data_type == "f"
    assert any(f["total_factura"].value == 1044 for f in filas)
    pendiente = next(f["saldo_insoluto"] for f in filas if f["saldo_insoluto"].value == 300)
    assert pendiente.fill.start_color.rgb == "00FFEB9C"
    assert ws.cell(7, claves.index("saldo_insoluto")+1).value is None
    assert ws.cell(7, claves.index("pagado")+1).value.startswith("=SUMPRODUCT")
    wb.close()


def test_resumen_por_cliente_y_moneda(catalogo, tmp_path):
    destino = exportar_pagos(catalogo, tmp_path / "pagos2.xlsx")

    wb = load_workbook(destino)
    ws = wb["Resumen"]
    filas = list(ws.iter_rows(values_only=True))
    assert filas[0][0] == "Cliente"
    por_moneda = {f[1]: f for f in filas[1:]}
    assert por_moneda["MXN"][2] == 2  # pagos MXN: 1160 + 20000
    assert por_moneda["MXN"][3] == 21160.00
    assert por_moneda["MXN"][4] == 1  # 1 factura con saldo insoluto (38000)
    assert por_moneda["USD"][2] == 1
    assert por_moneda["USD"][3] == 300.00
    assert por_moneda["USD"][4:6] == (1, 200)  # último saldo, sin sumar los 300 anteriores


def test_conciliacion_sin_pagos_ok(tmp_path):
    with Catalogo(tmp_path / 'vacio.db') as cat:
        wb = load_workbook(exportar_pagos(cat, tmp_path / 'vacio.xlsx'))
        assert all(ws.max_row == 1 for ws in wb)
        wb.close()


def test_hoja_activa_filtro_y_orden_del_visor(catalogo, tmp_path):
    from conxml.catalog.visor import ConsultaVisor, LectorVisor

    catalogo.guardar_seleccion_boveda('1', [c['uuid'] for c in catalogo.consulta()])
    consulta = ConsultaVisor('1', 'pagos', 'pagos', criterio='Fecha', desde='2024-03-01',
                             orden='monto', descendente=True)
    esperadas = LectorVisor(catalogo, consulta).pagina().filas
    ruta = exportar_pagos(catalogo, tmp_path / 'orden.xlsx', '1', True, consulta=consulta)
    wb = load_workbook(ruta)
    ws = wb.active
    assert ws.title == 'Pagos'
    indice = [k for k, *_ in TABLAS['pagos']].index('monto')
    assert [ws.cell(n, indice + 1).value for n in (2, 3)] == [r[indice] for _, r, _ in esperadas] == [20000, 300]
    assert ws['A6'].value == 'Todo en MXN'
    assert ws.cell(6, ws.max_column).value.endswith(f'2:{ws.cell(3, ws.max_column).coordinate})')
    wb.close()
