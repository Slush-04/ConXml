"""Paridad de pagos por cliente, selección y consultas de tamaño constante."""
from pathlib import Path

import pytest
from openpyxl import load_workbook

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.export.pagos import exportar_pagos
from conxml.ui.pantalla_admin import PanelResumenPagos

FIXTURES = Path(__file__).parent / 'fixtures'


@pytest.fixture
def catalogo(tmp_path):
    with Catalogo(tmp_path / 'catalogo.db') as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        importar_carpeta(cat, FIXTURES, 'A')
        cat.crear_cliente("B", "B", "COSC8001137TA")
        compartido = importar_carpeta(cat, FIXTURES / 'pago_rep_multiple.xml', 'B')
        basico = next(cat.consultar_pagos(cliente='A'))['comprobante_uuid']
        cat.guardar_seleccion_boveda('A', [basico])
        cat.guardar_seleccion_boveda('B', compartido.uuids)
        # Incluye pagos sin documentos y parcialidades nulas o empatadas.
        pago_id = next(cat.consultar_pagos(cliente='B'))['id']
        cat.conn.executemany(
            'INSERT INTO doctos_relacionados(pago_id, uuid_doc, num_parcialidad, imp_pagado) VALUES (?, ?, ?, ?)',
            [(pago_id, 'sin-parcialidad', None, '10.00'),
             (pago_id, 'parcialidad-empatada', 1, '20.00')],
        )
        cat.conn.execute(
            'INSERT INTO pagos(comprobante_uuid, fecha_pago, moneda, monto) VALUES (?, ?, ?, ?)',
            (basico, '2025-01-01T00:00:00', 'MXN', '50.00'),
        )
        # Las filas huérfanas tampoco deben aparecer en la lectura conjunta.
        cat.conn.execute(
            'INSERT INTO doctos_relacionados(pago_id, uuid_doc) VALUES (?, ?)',
            (-1, 'huerfano'),
        )
        cat.conn.commit()
        yield cat


def lectura_individual(cat, cliente=None, *, seleccion_boveda=False):
    resultado = {}
    for pago in cat.consultar_pagos(cliente=cliente, seleccion_boveda=seleccion_boveda):
        docs = cat.consultar_doctos(pago['id'])
        if docs:
            resultado[pago['id']] = docs
    return resultado


@pytest.mark.parametrize('cliente', [None, 'A', 'B', 'inexistente'])
@pytest.mark.parametrize('seleccion', [False, True])
def test_lote_conserva_documentos_orden_y_alcance(catalogo, cliente, seleccion):
    esperado = lectura_individual(catalogo, cliente, seleccion_boveda=seleccion)
    actual = catalogo.consultar_doctos_agrupados(cliente, seleccion_boveda=seleccion)
    assert {p: [dict(d) for d in docs] for p, docs in actual.items()} == {
        p: [dict(d) for d in docs] for p, docs in esperado.items()
    }
    if cliente == 'B':
        assert len(actual) == 2
        assert sum(len(docs) for docs in actual.values()) == 6
    if cliente == 'A' and seleccion:
        assert len(actual) == 1
        assert sum(len(docs) for docs in actual.values()) == 1


def test_lectura_grande_usa_una_consulta_sin_limite_de_parametros(catalogo):
    rep = next(catalogo.consultar_pagos(cliente='A'))['comprobante_uuid']
    for i in range(1200):
        cur = catalogo.conn.execute(
            'INSERT INTO pagos(comprobante_uuid, fecha_pago) VALUES (?, ?)',
            (rep, f'2026-01-01T00:{i % 60:02}:00'),
        )
        catalogo.conn.execute(
            'INSERT INTO doctos_relacionados(pago_id, uuid_doc, num_parcialidad) VALUES (?, ?, ?)',
            (cur.lastrowid, f'factura-{i}', 1),
        )
    catalogo.commit()
    consultas = []
    catalogo.conn.set_trace_callback(consultas.append)
    try:
        docs = catalogo.consultar_doctos_agrupados('A', seleccion_boveda=True)
    finally:
        catalogo.conn.set_trace_callback(None)
    assert sum(len(filas) for filas in docs.values()) == 1201
    assert len(consultas) == 1


@pytest.mark.parametrize('cliente, seleccion', [(None, False), ('A', False), ('A', True), ('B', True), ('inexistente', False)])
def test_excel_y_totales_conservan_valores(catalogo, tmp_path, monkeypatch, cliente, seleccion):
    actual = exportar_pagos(catalogo, tmp_path / 'lote.xlsx', cliente, seleccion)
    totales = PanelResumenPagos.preparar(None, catalogo, cliente, seleccion_boveda=seleccion)
    monkeypatch.setattr(catalogo, 'consultar_doctos_agrupados',
                        lambda cliente=None, *, seleccion_boveda=False:
                        lectura_individual(catalogo, cliente, seleccion_boveda=seleccion_boveda))
    anterior = exportar_pagos(catalogo, tmp_path / 'individual.xlsx', cliente, seleccion)
    assert totales == PanelResumenPagos.preparar(None, catalogo, cliente, seleccion_boveda=seleccion)
    with_workbooks = [load_workbook(p) for p in (actual, anterior)]
    try:
        nuevo, viejo = with_workbooks
        assert nuevo.sheetnames == viejo.sheetnames
        for nombre in nuevo.sheetnames:
            assert list(nuevo[nombre].values) == list(viejo[nombre].values)
    finally:
        for wb in with_workbooks:
            wb.close()


def test_indices_se_agregan_a_catalogo_existente_sin_perder_datos(catalogo):
    esperado = [dict(f) for f in catalogo.consulta()]
    docs = lectura_individual(catalogo)
    indices = ('idx_comprobantes_fecha_uuid', 'idx_pagos_comprobante', 'idx_doctos_pago_parcialidad')
    for nombre in indices:
        catalogo.conn.execute(f'DROP INDEX {nombre}')
    catalogo.commit()
    for _ in range(2):
        with Catalogo(catalogo.ruta) as reabierto:
            assert [dict(f) for f in reabierto.consulta()] == esperado
            assert {p: [dict(d) for d in filas] for p, filas in reabierto.consultar_doctos_agrupados().items()} == {
                p: [dict(d) for d in filas] for p, filas in docs.items()
            }
            assert reabierto.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            existentes = {f[0] for f in reabierto.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            assert set(indices) <= existentes
