"""Importaciones por lote sin escrituras parciales ni pérdida de datos previos."""
from pathlib import Path
import sqlite3
from uuid import UUID

import pytest

from conxml.catalog.db import Catalogo
from conxml.catalog import importer
from conxml.cfdi import parse_comprobante, parse_pagos

FIXTURES = Path(__file__).parent / 'fixtures'


def crear_xmls(carpeta, cantidad):
    carpeta.mkdir()
    texto = (FIXTURES / 'ingreso_iva.xml').read_text()
    original = parse_comprobante(FIXTURES / 'ingreso_iva.xml').uuid
    for i in range(cantidad):
        (carpeta / f'{i:04}.xml').write_text(texto.replace(original, str(UUID(int=i + 1)).upper()))
    return carpeta


def test_confirma_por_lotes_y_reimportar_no_reescribe_datos(tmp_path, monkeypatch):
    monkeypatch.setattr(importer, 'TAM_LOTE_IMPORTACION', 3)
    carpeta = crear_xmls(tmp_path / 'xml', 8)
    with Catalogo(tmp_path / 'cat.db') as cat:
        cat.asegurar_cliente('A', 'A', 'EKU9003173C9')
        sql = []
        cat.conn.set_trace_callback(sql.append)
        res = importer.importar_carpetas(cat, [carpeta, carpeta / '0000.xml'], 'A')
        cat.conn.set_trace_callback(None)
        assert res.procesados == res.insertados == 8 and res.errores == 0
        assert sum(s == 'COMMIT' for s in sql) == 3
        assert sum(s.startswith('SELECT clave, nombre, rfc, activo FROM clientes WHERE clave') for s in sql) == 1
        revision = cat.revision_datos()
        cambios = cat.conn.total_changes
        res = importer.importar_carpetas(cat, carpeta, 'A')
        assert res.omitidos == 8 and res.insertados == res.errores == 0
        assert cat.conn.total_changes == cambios
        assert cat.revision_datos() == revision
    with Catalogo(tmp_path / 'cat.db', solo_lectura=True) as cat:
        assert cat.contar('comprobantes') == 8


def test_error_despues_de_escribir_pagos_revierte_solo_el_xml(tmp_path, monkeypatch):
    with Catalogo(tmp_path / 'cat.db') as cat:
        cat.crear_cliente('previo', 'previo', 'EKU9003173C9')
        cat.crear_cliente('nuevo', 'nuevo', 'EKU9003173C9')
        importer.importar_carpeta(cat, FIXTURES / 'nomina_basica.xml', 'previo')
        previos = [dict(r) for r in cat.consulta('previo')]
        original = cat._insert_pagos
        malo = parse_comprobante(FIXTURES / 'pago_rep_multiple.xml').uuid
        def fallar(uuid, pagos):
            original(uuid, pagos)
            if uuid == malo:
                raise sqlite3.OperationalError('fallo después de escribir pagos y documentos')
        monkeypatch.setattr(cat, '_insert_pagos', fallar)
        res = importer.importar_carpetas(cat, [FIXTURES / n for n in (
            'ingreso_iva.xml', 'pago_rep_multiple.xml', 'pago_rep_basico.xml')], 'nuevo')
        assert (res.insertados, res.errores) == (2, 1)
        assert list(cat.consulta(uuid=malo)) == []
        assert cat.conn.execute('SELECT COUNT(*) FROM comprobantes_clientes WHERE uuid=?', (malo,)).fetchone()[0] == 0
        assert cat.contar('pagos') == cat.contar('doctos_relacionados') == 1
        assert [dict(r) for r in cat.consulta('previo')] == previos
        assert cat.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_backfill_de_rep_existente_se_confirma_completo(tmp_path, monkeypatch):
    ruta = tmp_path / 'cat.db'
    comp = parse_comprobante(FIXTURES / 'pago_rep_multiple.xml')
    with Catalogo(ruta) as cat:
        cat.crear_cliente('A', 'A', 'EKU9003173C9')
        cat.crear_cliente('B', 'B', 'COSC8001137TA')
        cat.insert_comprobante('A', comp)
        cat.asignar_estatus(comp.uuid, 'Vigente')
        cat.commit()
        original = cat._insert_pagos
        def fallar(*args):
            original(*args)
            raise RuntimeError('fallo de backfill')
        monkeypatch.setattr(cat, '_insert_pagos', fallar)
        res = importer.importar_carpeta(cat, comp.ruta, 'B')
        assert res.errores == 1 and cat.contar('pagos') == 0
        assert cat.contar_consulta(cliente='B') == 0
        assert next(cat.consulta('A'))['estatus'] == 'Vigente'
        monkeypatch.setattr(cat, '_insert_pagos', original)
        res = importer.importar_carpeta(cat, comp.ruta, 'B')
        assert res.asociados == 1 and res.errores == 0
    with Catalogo(ruta, solo_lectura=True) as cat:
        assert cat.contar('pagos') == 2 and cat.contar('doctos_relacionados') == 4
        assert next(cat.consulta('B'))['estatus'] == 'Vigente'


def test_interrupcion_conserva_lotes_confirmados_y_archivos_originales(tmp_path, monkeypatch):
    monkeypatch.setattr(importer, 'TAM_LOTE_IMPORTACION', 3)
    carpeta = crear_xmls(tmp_path / 'xml', 7)
    originales = {p.name: p.read_bytes() for p in carpeta.iterdir()}
    parsear = importer.parse_comprobante
    def interrumpir(ruta):
        if ruta.name == '0004.xml':
            raise KeyboardInterrupt()
        return parsear(ruta)
    monkeypatch.setattr(importer, 'parse_comprobante', interrumpir)
    with Catalogo(tmp_path / 'cat.db') as cat:
        cat.asegurar_cliente('A', 'A', 'EKU9003173C9')
        with pytest.raises(KeyboardInterrupt):
            importer.importar_carpetas(cat, carpeta, 'A')
        assert {r['uuid'] for r in cat.consulta()} == {str(UUID(int=i + 1)).upper() for i in range(3)}
        assert not cat.conn.in_transaction
    assert {p.name: p.read_bytes() for p in carpeta.iterdir()} == originales
    monkeypatch.setattr(importer, 'parse_comprobante', parsear)
    with Catalogo(tmp_path / 'cat.db') as cat:
        res = importer.importar_carpetas(cat, carpeta, 'A')
        assert (res.insertados, res.omitidos, res.errores) == (4, 3, 0)


def test_fallo_al_confirmar_no_devuelve_exito_ni_borra_lotes_previos(tmp_path, monkeypatch):
    monkeypatch.setattr(importer, 'TAM_LOTE_IMPORTACION', 2)
    carpeta = crear_xmls(tmp_path / 'xml', 5)
    class ConexionConFallo(sqlite3.Connection):
        confirmaciones = 0
        def commit(self):
            self.confirmaciones += 1
            if self.confirmaciones == 2:
                raise sqlite3.OperationalError('fallo simulado de confirmación')
            return super().commit()
    with Catalogo(tmp_path / 'cat.db') as cat:
        cat.asegurar_cliente('A', 'A', 'EKU9003173C9')
        cat.conn.close()
        cat.conn = sqlite3.connect(cat.ruta, factory=ConexionConFallo)
        with pytest.raises(sqlite3.OperationalError, match='confirmación'):
            importer.importar_carpetas(cat, carpeta, 'A')
        assert cat.contar('comprobantes') == 2
        assert not cat.conn.in_transaction
    with Catalogo(tmp_path / 'cat.db', solo_lectura=True) as cat:
        assert cat.contar('comprobantes') == 2


def test_dos_archivos_mismo_uuid_no_duplican_pagos(tmp_path):
    carpeta = tmp_path / 'xml'
    carpeta.mkdir()
    xml = (FIXTURES / 'pago_rep_multiple.xml').read_bytes()
    (carpeta / 'primero.xml').write_bytes(xml)
    (carpeta / 'segundo.XML').write_bytes(xml)
    (carpeta / 'invalido.xml').write_text('no es XML')
    with Catalogo(tmp_path / 'cat.db') as cat:
        cat.crear_cliente('A', 'A', 'EKU9003173C9')
        res = importer.importar_carpetas(cat, carpeta, 'A')
        assert (res.insertados, res.omitidos, res.errores) == (1, 1, 1)
        assert cat.contar('pagos') == 2 and cat.contar('doctos_relacionados') == 4


def test_si_sqlite_anula_el_lote_se_detiene_antes_del_siguiente_xml(tmp_path, monkeypatch):
    carpeta = crear_xmls(tmp_path / 'xml', 3)
    (carpeta / '0001.xml').write_bytes((FIXTURES / 'pago_rep_basico.xml').read_bytes())
    with Catalogo(tmp_path / 'cat.db') as cat:
        cat.crear_cliente('previo', 'previo', 'EKU9003173C9')
        cat.crear_cliente('nuevo', 'nuevo', 'EKU9003173C9')
        importer.importar_carpeta(cat, FIXTURES / 'nomina_basica.xml', 'previo')
        leidos = []
        parsear = importer.parse_comprobante
        def registrar(ruta):
            leidos.append(ruta.name)
            return parsear(ruta)
        def anular(*args):
            cat.conn.rollback()  # Simula el rollback automático de un fallo grave de SQLite.
            raise sqlite3.OperationalError('transacción anulada')
        monkeypatch.setattr(importer, 'parse_comprobante', registrar)
        monkeypatch.setattr(cat, '_insert_pagos', anular)
        with pytest.raises(sqlite3.OperationalError, match='anulada'):
            importer.importar_carpetas(cat, carpeta, 'nuevo')
        assert leidos == ['0000.xml', '0001.xml']
        assert cat.contar('comprobantes') == 1
        assert cat.contar_consulta('previo') == 1
