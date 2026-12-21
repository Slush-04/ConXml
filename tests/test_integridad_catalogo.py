"""Persistencia y concurrencia en un catálogo SQLite temporal."""

import sqlite3
from pathlib import Path

import pytest

from conxml.catalog.db import Catalogo
from conxml.cfdi import parse_comprobante, parse_pagos


@pytest.fixture
def catalogo(tmp_path):
    rep = parse_comprobante(Path(__file__).parent / "fixtures" / "pago_rep_multiple.xml")
    with Catalogo(tmp_path / "catalogo.db") as cat:
        cat.crear_cliente("A", "Cliente A", "EKU9003173C9")
        yield cat, rep


def estado(cat):
    # Comprobar los vínculos explícitamente porque el esquema no declara claves externas.
    assert cat.conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    return cat.conn.execute("""
        SELECT
          (SELECT count(*) FROM comprobantes),
          (SELECT count(*) FROM comprobantes_clientes),
          (SELECT count(*) FROM pagos),
          (SELECT count(*) FROM doctos_relacionados),
          (SELECT count(*) FROM clientes c
             JOIN comprobantes_clientes cc ON cc.cliente = c.clave
             JOIN comprobantes x ON x.uuid = cc.uuid
             JOIN pagos p ON p.comprobante_uuid = x.uuid
             JOIN doctos_relacionados d ON d.pago_id = p.id)
    """).fetchone()


VACIO = (0, 0, 0, 0, 0)
CON_REP = (1, 1, 2, 4, 4)


def test_lector_ve_solo_lotes_confirmados(catalogo):
    cat, rep = catalogo
    with Catalogo(cat.ruta, solo_lectura=True) as lector:
        with cat.lote_importacion():
            cat.insert_comprobante("A", rep, parse_pagos(rep))
            assert estado(cat) == CON_REP
            assert estado(lector) == VACIO
        assert estado(lector) == CON_REP
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            lector.conn.execute("DELETE FROM pagos")
    assert estado(cat) == CON_REP


def test_segundo_escritor_reintenta_sin_duplicar(catalogo):
    cat, rep = catalogo
    with Catalogo(cat.ruta) as otro:
        otro.conn.execute("PRAGMA busy_timeout=0")
        with cat.lote_importacion():
            cat.insert_comprobante("A", rep, parse_pagos(rep))
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                otro.insert_comprobante("A", rep, parse_pagos(rep))
            assert not otro.conn.in_transaction
        assert otro.insert_comprobante("A", rep, parse_pagos(rep)) == "skipped"
    with Catalogo(cat.ruta, solo_lectura=True) as lector:
        assert estado(lector) == CON_REP


def test_limpieza_fallida_preserva_relaciones_y_seleccion(catalogo):
    cat, rep = catalogo
    cat.insert_comprobante("A", rep, parse_pagos(rep))
    cat.guardar_seleccion_boveda("A", [rep.uuid], periodo_pago=("2024-01-01", "2024-12-31"))
    cat.conn.execute("""
        CREATE TEMP TRIGGER impedir_borrado BEFORE DELETE ON comprobantes
        BEGIN SELECT RAISE(ABORT, 'fallo simulado'); END
    """)
    with pytest.raises(sqlite3.IntegrityError, match="fallo simulado"):
        cat.limpiar()
    assert not cat.conn.in_transaction
    with Catalogo(cat.ruta, solo_lectura=True) as lector:
        assert estado(lector) == CON_REP
        assert lector.conn.execute("SELECT cliente, uuid FROM seleccion_boveda").fetchall() == [("A", rep.uuid)]
        assert lector.conn.execute("SELECT * FROM seleccion_boveda_periodo_pago").fetchall() == [
            ("A", "2024-01-01", "2024-12-31")
        ]
    cat.conn.execute("DROP TRIGGER impedir_borrado")
    cat.limpiar()
    with Catalogo(cat.ruta, solo_lectura=True) as lector:
        assert estado(lector) == VACIO
        assert lector.obtener_cliente("A") is not None
        assert lector.conn.execute("SELECT * FROM seleccion_boveda").fetchall() == []
        assert lector.conn.execute("SELECT * FROM seleccion_boveda_periodo_pago").fetchall() == []


def test_limpieza_respeta_rollback_del_lote_exterior(catalogo):
    cat, rep = catalogo
    cat.insert_comprobante("A", rep, parse_pagos(rep))
    with pytest.raises(RuntimeError, match="cancelado"):
        with cat.lote_importacion():
            cat.limpiar()
            assert estado(cat) == VACIO
            raise RuntimeError("lote cancelado")
    with Catalogo(cat.ruta, solo_lectura=True) as lector:
        assert estado(lector) == CON_REP
