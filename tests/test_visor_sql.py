"""Páginas reales de SQLite, alcance completo, orden y cancelación efectiva."""
from pathlib import Path
import sqlite3
import threading

import pytest

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.catalog.visor import ConsultaCancelada, ConsultaVisor, LectorVisor
from conxml.catalog import filas_visor
from conxml.ui.pantalla_admin import PanelResumenPagos

FIXTURES = Path(__file__).parent / 'fixtures'


def poblar(cat, cantidad=1001, tipo='I'):
    cat.crear_cliente('A', 'Cliente A', "ABC010101AA1")
    cat.crear_cliente('B', 'Cliente B', "ABC010101AA1")
    cat.conn.executemany(
        'INSERT INTO comprobantes(uuid,cliente,ruta,version,fecha,tipo_comprobante,moneda,total,'
        'subtotal,metodo_pago,estatus,serie,folio,emisor_rfc,receptor_rfc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        [(f'U-{i:05}', 'A', str(FIXTURES / ('nomina_basica.xml' if tipo == 'N' else 'ingreso_iva.xml')),
          '4.0', f'2026-{1 + i % 2:02}-01T12:00:00', tipo, 'MXN', f'{i}.25', f'{i}.25',
          'PPD' if i % 2 else 'PUE', ('Vigente', 'Cancelado', None)[i % 3], 'A', f'{i:05}',
          'AAA010101AAA', 'BBB010101BBB') for i in range(cantidad)],
    )
    cat.conn.execute("INSERT INTO comprobantes_clientes SELECT uuid,'A' FROM comprobantes")
    cat.conn.execute("INSERT INTO comprobantes_clientes VALUES ('U-00000','B')")
    cat.commit()
    cat.guardar_seleccion_boveda('A', [f'U-{i:05}' for i in range(cantidad)])
    cat.guardar_seleccion_boveda('B', ['U-00000'])


@pytest.fixture
def catalogo(tmp_path):
    with Catalogo(tmp_path / 'cat.db') as cat:
        poblar(cat)
        yield cat


def test_solo_formatea_la_pagina_y_los_totales_incluyen_todo(catalogo, monkeypatch):
    original = filas_visor.cfdi40
    leidas = []
    monkeypatch.setattr(filas_visor, 'cfdi40', lambda f: (leidas.append(f['uuid']), original(f))[1])
    lector = LectorVisor(catalogo, ConsultaVisor('A', 'cfdi40'))
    pagina = lector.pagina()
    assert pagina.total == 1001 and len(pagina.filas) == len(leidas) == 150
    assert pagina.resumen['Totales']['total'][:2] == (1001, 500750.25)
    consultas = []
    catalogo.conn.set_trace_callback(consultas.append)
    try:
        segunda = lector.pagina(1, anterior=pagina)
    finally:
        catalogo.conn.set_trace_callback(None)
    assert segunda.resumen == pagina.resumen
    assert len(segunda.filas) == 150 and len(leidas) == 300
    paginas = [s for s in consultas if 'LIMIT 150 OFFSET 150' in s]
    assert len(paginas) == 1
    assert not any('SELECT COUNT(*) FROM ' in s or 'GROUP BY 1,2,3' in s for s in consultas)
    assert any('SELECT identidad,revision FROM catalogo_meta' in s for s in consultas)
    assert not ({i for i, _, _ in pagina.filas} & {i for i, _, _ in segunda.filas})
    ultima = lector.pagina(999)
    assert ultima.pagina == 6 and len(ultima.filas) == 101


@pytest.mark.parametrize('orden, descendente', [('total', False), ('total', True), ('folio', False), ('folio', True), ('fecha', False)])
def test_orden_global_estable_sin_duplicados_entre_paginas(catalogo, orden, descendente):
    q = ConsultaVisor('A', 'cfdi40', orden=orden, descendente=descendente)
    lector = LectorVisor(catalogo, q)
    filas = []
    primera = lector.pagina()
    for pagina in range(7):
        filas += lector.pagina(pagina, anterior=primera).filas
    ids = [i for i, _, _ in filas]
    assert len(ids) == len(set(ids)) == 1001
    if orden in ('total', 'folio'):
        assert ids == [f'U-{i:05}' for i in sorted(range(1001), reverse=descendente)]
    else:
        assert ids == [r['uuid'] for r in catalogo.consulta('A', seleccion_boveda=True)]


@pytest.mark.parametrize('q, cantidad, monto', [
    (ConsultaVisor('A', 'cfdi40', criterio='Monto', monto='$20.25'), 1, 20.25),
    (ConsultaVisor('A', 'cfdi40', criterio='Monto', monto='invalido'), 0, 0),
    (ConsultaVisor('A', 'cfdi40', criterio='Fecha', desde='01/02/26', hasta='28/02/26'), 500, 250125),
    (ConsultaVisor('A', 'cfdi40', criterio='Fecha', desde='31/02/26'), 0, 0),
    (ConsultaVisor('A', 'cfdi40', criterio='Fecha', desde='02/02/26', hasta='01/02/26'), 0, 0),
    (ConsultaVisor('A', 'cfdi40', criterio='RFC', texto='AAA010101'), 1001, 500750.25),
    (ConsultaVisor('A', 'cfdi40', criterio='UUID', texto='U-00000'), 1, .25),
    (ConsultaVisor('B', 'cfdi40'), 1, .25),
    (ConsultaVisor('inexistente', 'cfdi40'), 0, 0),
])
def test_filtros_totales_y_uuid_completos(catalogo, q, cantidad, monto):
    lector = LectorVisor(catalogo, q)
    pagina = lector.pagina()
    assert pagina.total == len(lector.uuids()) == cantidad
    assert pagina.resumen['Totales']['total'][:2] == (cantidad, monto)
    assert len(pagina.filas) <= 150


def test_pdf_vista_recupera_todas_las_paginas_y_seleccion_aisla_cliente(catalogo):
    lector = LectorVisor(catalogo, ConsultaVisor('A', 'cfdi40'))
    assert len(lector.documentos()) == 1001
    assert [f['uuid'] for f in lector.documentos(['U-01000'])] == ['U-01000']
    otro = LectorVisor(catalogo, ConsultaVisor('B', 'cfdi40'))
    assert otro.documentos(['U-01000']) == []
    assert otro.documentos(['U-00000'])[0]['cliente'] == 'B'


def test_nomina_solo_abre_los_xml_de_la_pagina(tmp_path, monkeypatch):
    with Catalogo(tmp_path / 'nomina.db') as cat:
        poblar(cat, 301, tipo='N')
        llamadas = []
        original = filas_visor.parse_comprobante
        monkeypatch.setattr(filas_visor, 'parse_comprobante', lambda p: (llamadas.append(p), original(p))[1])
        pagina = LectorVisor(cat, ConsultaVisor('A', 'nomina')).pagina(2)
        assert pagina.total == 301 and len(pagina.filas) == len(llamadas) == 1
        assert pagina.resumen['Totales']['total'][0] == 301


@pytest.mark.parametrize('vista', ['conciliacion', 'doctos', 'pagos', 'facturas_p', 'facturas_ppd'])
def test_pagos_limita_filas_y_conserva_totales_y_uuid(tmp_path, vista):
    with Catalogo(tmp_path / 'pagos.db') as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        res = importar_carpeta(cat, FIXTURES, 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)
        esperado = PanelResumenPagos.preparar(None, cat, 'A', seleccion_boveda=True)
        lector = LectorVisor(cat, ConsultaVisor('A', 'pagos', vista))
        pagina = lector.pagina(tamano=1)
        assert pagina.resumen == esperado
        todas = []
        for i in range(pagina.total):
            siguiente = lector.pagina(i, tamano=1, anterior=pagina)
            assert len(siguiente.filas) == 1
            todas += siguiente.filas
        assert len({i for i, _, _ in todas}) == pagina.total
        claves = filas_visor.COLUMNAS[vista]
        pos = claves.index('uuid' if 'uuid' in claves else 'uuid_rep')
        assert lector.uuids() == {fila[pos] for _, fila, _ in todas}


def test_cancelar_interrumpe_sqlite_y_libera_lectura(catalogo):
    cancelado = threading.Event()
    lector = LectorVisor(catalogo, ConsultaVisor('A', 'cfdi40'), cancelado)
    llamadas = []
    def cancelar(valor):
        llamadas.append(valor)
        cancelado.set()
        return valor
    catalogo.conn.create_function('activar_cancelacion', 1, cancelar)
    with pytest.raises(ConsultaCancelada):
        lector._ejecutar('SELECT SUM(activar_cancelacion(a.rowid)*b.rowid) FROM comprobantes a CROSS JOIN comprobantes b').fetchone()
    assert len(llamadas) < 1000
    cancelado.clear()
    assert lector.pagina().total == 1001


def test_lectura_no_escribe_migraciones_ni_permite_modificar_datos(catalogo):
    with Catalogo(catalogo.ruta, solo_lectura=True) as lectura:
        assert LectorVisor(lectura, ConsultaVisor('A', 'cfdi40')).pagina().total == 1001
        with pytest.raises(sqlite3.OperationalError, match='readonly'):
            lectura.conn.execute('DELETE FROM comprobantes')
    assert catalogo.contar('comprobantes') == 1001


def test_no_admite_columnas_de_orden_ajenas_al_visor():
    with pytest.raises(ValueError):
        ConsultaVisor('A', 'cfdi40', orden='total; DROP TABLE comprobantes')
