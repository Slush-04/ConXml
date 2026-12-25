"""Migraciones atómicas y resultados reutilizados solo para la misma revisión."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
import threading

import pytest

from conxml.catalog.db import Catalogo, SCHEMA
from conxml.catalog.importer import importar_carpeta
from conxml.catalog.visor import ConsultaVisor, LectorVisor

FIXTURES = Path(__file__).parent / 'fixtures'


def crear_antiguo(ruta):
    esquema = SCHEMA[:SCHEMA.index('CREATE TABLE IF NOT EXISTS catalogo_meta')]
    esquema = esquema.replace('    iva TEXT,\n', '').replace('    retenciones_json TEXT,\n', '')
    with sqlite3.connect(ruta) as conn:
        conn.executescript(esquema)
        conn.execute("INSERT INTO comprobantes(uuid,cliente,ruta,version,fecha,tipo_comprobante,moneda,total,estatus) "
                     "VALUES ('legacy','A','original.xml','4.0','2024-01-01','I','MXN','116.00','Vigente')")
    return ruta


def test_migra_una_vez_y_reabrir_no_recorre_comprobantes(tmp_path, monkeypatch):
    ruta = crear_antiguo(tmp_path / 'antiguo.db')
    llamadas = []
    original = Catalogo._migrar_esquema
    def migrar(self):
        llamadas.append(True)
        return original(self)
    monkeypatch.setattr(Catalogo, '_migrar_esquema', migrar)
    with Catalogo(ruta) as cat:
        revision = cat.revision_datos()
        assert cat.contar_consulta('A') == 1
        assert next(cat.consulta('A'))['estatus'] == 'Vigente'
        assert cat.conn.execute('PRAGMA user_version').fetchone()[0] > 0
    assert len(llamadas) == 1
    abrir = sqlite3.connect
    sql = []
    def conectar(*a, **kw):
        conn = abrir(*a, **kw)
        conn.set_trace_callback(sql.append)
        return conn
    monkeypatch.setattr('conxml.catalog.db.sqlite3.connect', conectar)
    for _ in range(3):
        with Catalogo(ruta) as cat:
            assert cat.revision_datos()[1:] == revision[1:]
    assert len(llamadas) == 1
    assert not any('CREATE ' in s or 'ALTER TABLE' in s or 'SELECT DISTINCT cliente' in s
                   or 'SELECT uuid, cliente FROM comprobantes' in s for s in sql)


def test_migracion_fallida_no_marca_version_ni_deja_ddl_parcial(tmp_path, monkeypatch):
    ruta = crear_antiguo(tmp_path / 'antiguo.db')
    original = Catalogo._migrar_esquema
    def fallar(self):
        original(self)
        raise RuntimeError('migración interrumpida')
    with monkeypatch.context() as patch:
        patch.setattr(Catalogo, '_migrar_esquema', fallar)
        with pytest.raises(RuntimeError, match='interrumpida'):
            Catalogo(ruta)
    with sqlite3.connect(ruta) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 0
        assert 'iva' not in {r[1] for r in conn.execute('PRAGMA table_info(comprobantes)')}
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='catalogo_meta'").fetchone() is None
        assert conn.execute('SELECT total,estatus FROM comprobantes').fetchone() == ('116.00', 'Vigente')
    with Catalogo(ruta) as cat:
        assert cat.contar_consulta('A') == 1
        assert cat.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_aperturas_concurrentes_solo_migran_una_vez(tmp_path, monkeypatch):
    ruta = crear_antiguo(tmp_path / 'antiguo.db')
    original = Catalogo._migrar_esquema
    llamadas = []
    lock = threading.Lock()
    barrera = threading.Barrier(3)
    def migrar(self):
        with lock:
            llamadas.append(True)
        return original(self)
    monkeypatch.setattr(Catalogo, '_migrar_esquema', migrar)
    def abrir(_):
        barrera.wait(timeout=5)
        with Catalogo(ruta) as cat:
            return cat.contar_consulta('A')
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert list(pool.map(abrir, range(3))) == [1, 1, 1]
    assert len(llamadas) == 1


def preparar(ruta):
    with Catalogo(ruta) as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        res = importar_carpeta(cat, FIXTURES, 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)
    return ruta


def leer(ruta, consulta, cache, anterior=None):
    with Catalogo(ruta, solo_lectura=True) as cat:
        return LectorVisor(cat, consulta, cache=cache).pagina(anterior=anterior)


def test_reutiliza_conteos_y_totales_entre_conexiones_y_ordenes(tmp_path):
    ruta = preparar(tmp_path / 'cat.db')
    cache, q = {}, ConsultaVisor('A', 'cfdi40')
    pagina = leer(ruta, q, cache)
    with Catalogo(ruta, solo_lectura=True) as cat:
        sql = []
        cat.conn.set_trace_callback(sql.append)
        nueva = LectorVisor(cat, replace(q, orden='total'), cache=cache).pagina()
    assert nueva.total == pagina.total and nueva.resumen == pagina.resumen
    assert not any('SELECT COUNT(*) FROM ' in s or 'GROUP BY 1,2,3' in s for s in sql)


@pytest.mark.parametrize('operacion', ['total', 'estatus', 'seleccion', 'asociacion'])
def test_un_cambio_invalida_incluso_la_pagina_anterior(tmp_path, operacion):
    ruta = preparar(tmp_path / 'cat.db')
    cache, q = {}, ConsultaVisor('A', 'cfdi40')
    antes = leer(ruta, q, cache)
    with Catalogo(ruta) as cat:
        uuid = next(cat.consulta('A', tipo='I'))['uuid']
        if operacion == 'total':
            cat.conn.execute('UPDATE comprobantes SET total=CAST(total AS REAL)+10 WHERE uuid=?', (uuid,))
        elif operacion == 'estatus':
            cat.asignar_estatus(uuid, 'Cancelado')
        elif operacion == 'seleccion':
            cat.guardar_seleccion_boveda('A', [])
        else:
            cat.conn.execute('DELETE FROM comprobantes_clientes WHERE cliente=? AND uuid=?', ('A', uuid))
        cat.commit()
    despues = leer(ruta, q, cache, antes)
    fresco = leer(ruta, q, {})
    assert despues.revision != antes.revision
    assert (despues.total, despues.resumen, despues.filas) == (fresco.total, fresco.resumen, fresco.filas)
    assert despues.resumen != antes.resumen


@pytest.mark.parametrize("solo_mxn", [False, True], ids=["mxn-usd", "mxn"])
def test_pagos_reutiliza_totales_entre_vistas_y_se_invalida_al_cambiar_documentos(tmp_path, solo_mxn):
    ruta = preparar(tmp_path / 'cat.db')
    with Catalogo(ruta) as cat:
        if solo_mxn:
            cat.conn.execute("DELETE FROM doctos_relacionados WHERE moneda != 'MXN'")
        doc_id, anterior = cat.conn.execute(
            "SELECT id, imp_pagado FROM doctos_relacionados WHERE moneda='MXN' ORDER BY id LIMIT 1"
        ).fetchone()
        cat.commit()
    cache = {}
    a = leer(ruta, ConsultaVisor('A', 'pagos', 'conciliacion'), cache)
    with Catalogo(ruta, solo_lectura=True) as cat:
        sql = []
        cat.conn.set_trace_callback(sql.append)
        b = LectorVisor(cat, ConsultaVisor('A', 'pagos', 'facturas_p'), cache=cache).pagina()
    assert a.resumen == b.resumen
    assert not any('comprobantes_resumen AS' in s for s in sql)
    with Catalogo(ruta) as cat:
        cat.conn.execute("UPDATE doctos_relacionados SET imp_pagado='999.25' WHERE id=?", (doc_id,))
        cat.commit()
    c = leer(ruta, a.consulta, cache, a)
    assert c.resumen == leer(ruta, a.consulta, {}).resumen
    assert c.revision != a.revision
    n, importe, _ = a.resumen['doctos']
    nuevo_n, nuevo_importe, _ = c.resumen['doctos']
    assert nuevo_n == n
    if solo_mxn:
        assert Decimal(str(nuevo_importe)) - Decimal(str(importe)) == Decimal('999.25') - Decimal(str(anterior))
    else:
        # Los importes en distintas monedas no se suman.
        assert importe is None and nuevo_importe is None


def test_catalogo_sustituido_no_reutiliza_revision_de_otra_historia(tmp_path):
    ruta = preparar(tmp_path / 'cat.db')
    otra = tmp_path / 'copia.db'
    with closing(sqlite3.connect(ruta)) as origen, closing(sqlite3.connect(otra)) as copia:
        origen.backup(copia)
    for archivo, incremento in ((ruta, 10), (otra, 20)):
        with Catalogo(archivo) as cat:
            cat.conn.execute('UPDATE comprobantes SET total=CAST(total AS REAL)+? WHERE tipo_comprobante=?', (incremento, 'I'))
            cat.commit()
    cache, q = {}, ConsultaVisor('A', 'cfdi40')
    antes = leer(ruta, q, cache)
    with Catalogo(otra, solo_lectura=True) as cat:
        assert cat.revision_datos()[1:] == antes.revision[1:]
    os.replace(otra, ruta)
    despues = leer(ruta, q, cache, antes)
    assert despues.revision != antes.revision
    assert despues.resumen == leer(ruta, q, {}).resumen
    assert despues.resumen != antes.resumen


def test_cambios_durante_lectura_no_mezclan_revisiones(tmp_path, monkeypatch):
    ruta = preparar(tmp_path / 'cat.db')
    q, cache = ConsultaVisor('A', 'cfdi40'), {}
    antes = leer(ruta, q, {})
    with Catalogo(ruta, solo_lectura=True) as cat:
        lector = LectorVisor(cat, q, cache=cache)
        ejecutar = lector._ejecutar
        cambiado = []
        def actualizar(sql, params=()):
            if not cambiado:
                cambiado.append(True)
                with Catalogo(ruta) as escritor:
                    escritor.conn.execute("UPDATE comprobantes SET total='9999' WHERE tipo_comprobante='I'")
                    escritor.commit()
            return ejecutar(sql, params)
        monkeypatch.setattr(lector, '_ejecutar', actualizar)
        durante = lector.pagina()
    assert durante.resumen == antes.resumen
    despues = leer(ruta, q, cache, durante)
    assert despues.resumen != durante.resumen
    assert despues.resumen == leer(ruta, q, {}).resumen


def test_reparar_asociaciones_invalida_los_resultados_anteriores(tmp_path):
    ruta = preparar(tmp_path / 'cat.db')
    with Catalogo(ruta) as cat:
        cat.crear_cliente("B", "B", "EKU9003173C9")
        res = importar_carpeta(cat, FIXTURES / 'ingreso_iva.xml', 'B')
        cat.guardar_seleccion_boveda('B', res.uuids)
    cache, q = {}, ConsultaVisor('B', 'cfdi40')
    antes = leer(ruta, q, cache)
    assert antes.total == 1
    with Catalogo(ruta) as cat:
        cat.conn.execute('DROP TABLE comprobantes_clientes')
        cat.commit()
    with Catalogo(ruta):
        pass  # Se recuperan las asociaciones primarias presentes en comprobantes.
    despues = leer(ruta, q, cache, antes)
    assert despues.revision != antes.revision
    assert despues.total == 0
