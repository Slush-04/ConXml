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


def test_columnas_complementos_y_conversion_por_aplicacion(tmp_path):
    with Catalogo(tmp_path / 'visor.db') as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        res = importar_carpeta(cat, FIXTURES, 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)

        def filas(vista, orden):
            modo = 'nomina' if vista == 'nomina' else 'pagos'
            pagina = LectorVisor(cat, ConsultaVisor('A', modo, vista, orden=orden)).pagina()
            return [dict(zip(filas_visor.COLUMNAS[vista], fila, strict=True)) for _, fila, _ in pagina.filas]

        resumen = LectorVisor(cat, ConsultaVisor('A', 'pagos', 'pagos')).pagina().resumen
        assert resumen['pagos'][1] is None and resumen['doctos'][1] is None
        nom, = filas('nomina', 'neto')
        assert not {'conceptos_percepciones', 'nss', 'subtotal', 'descuento'} & nom.keys()
        assert nom['num_empleado'] == '07' and nom['departamento'] == 'Administración'
        assert nom['subtotal_nomina'] == 5434.44 and nom['otros_sin_subsidio'] == 0
        assert nom['total_gravado'] == 4961.88 and nom['total_exento'] == 472.56
        assert nom['subsidio_pagado'] == nom['total_otros_pagos'] == 0
        assert nom['subsidio_causado'] == 264.30
        assert (nom['isr_ret'], nom['seguridad_social'], nom['neto'], nom['diferencia']) == (98.42, 100, 5236.02, -198.42)
        for vista in ('conciliacion', 'doctos'):
            usd = [f for f in filas(vista, 'aplicado_mxn') if f['moneda_dr'] == 'USD']
            assert [f['aplicado_mxn'] for f in usd] == [1750, 3500]
            assert all(f['equivalencia_dr'] == 1 and f['diferencia'] == 0 for f in usd)
        assert [f['monto_mxn'] for f in filas('pagos', 'monto_mxn')] == [1160, 5250, 20000]
        assert [f['monto_pagos'] for f in filas('facturas_p', 'monto_pagos')] == [1160, 25250]
        assert filas_visor.pesos('300', 'USD', None) is None


def test_impuestos_dr_y_equivalencia_con_xml_opcional(tmp_path):
    origen = tmp_path / 'xml'
    origen.mkdir()
    ruta = origen / 'rep.xml'
    xml = (FIXTURES / 'pago_rep_basico.xml').read_text()
    ruta.write_text(xml.replace('MonedaP="MXN" Monto="1160.00"', 'MonedaP="USD" TipoCambioP="20" Monto="58"')
                    .replace('ImpSaldoInsoluto="0.00"/>', '''ImpSaldoInsoluto="0.00" EquivalenciaDR="20" ObjetoImpDR="02">
                       <pago20:ImpuestosDR><pago20:TrasladosDR>
                         <pago20:TrasladoDR BaseDR="1000" TasaOCuotaDR="0.160000" ImpuestoDR="002" ImporteDR="160"/>
                       </pago20:TrasladosDR></pago20:ImpuestosDR>
                     </pago20:DoctoRelacionado>'''))
    with Catalogo(tmp_path / 'visor.db') as cat:
        cat.crear_cliente('A', 'A', 'EKU9003173C9')
        res = importar_carpeta(cat, origen, 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)

        def fila():
            pagina = LectorVisor(cat, ConsultaVisor('A', 'pagos', 'conciliacion', orden='iva_dr')).pagina()
            return dict(zip(filas_visor.COLUMNAS['conciliacion'], pagina.filas[0][1], strict=True))

        doc = fila()
        assert (doc['base_iva_dr'], doc['iva_dr'], doc['objeto_imp_dr']) == (1000, 160, '02')
        assert (doc['base_16'], doc['iva_16'], doc['antes_impuestos']) == (1000, 160, 1000)
        assert doc['aplicado_mxn'] == 1160 and 'monto' not in doc
        ruta.unlink()
        doc = fila()
        assert doc['pagado'] == 1160 and doc['iva_dr'] is None and doc['aplicado_mxn'] is None


def test_desglose_rep_en_pesos_respeta_periodo(tmp_path):
    origen = tmp_path / 'xml'
    origen.mkdir()
    xml = (FIXTURES / 'pago_rep_multiple.xml').read_text().replace('2024-03-15T11:45', '2024-04-15T11:45')
    detalle = """<pago20:ImpuestosP><pago20:TrasladosP>
        <pago20:TrasladoP BaseP="250" ImpuestoP="002" TasaOCuotaP="0.16" ImporteP="40"/>
        <pago20:TrasladoP BaseP="10" ImpuestoP="002" TipoFactorP="Exento"/>
        </pago20:TrasladosP></pago20:ImpuestosP>"""
    (origen / 'rep.xml').write_text(xml.replace('</pago20:Pago>', detalle + '</pago20:Pago>', 1))
    with Catalogo(tmp_path / 'visor.db') as cat:
        cat.crear_cliente('A', 'A', 'EKU9003173C9')
        res = importar_carpeta(cat, origen, 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)
        for vista, factor in [('pagos', 1), ('facturas_p', 17.5)]:
            q = ConsultaVisor('A', 'pagos', vista, criterio='Fecha', desde='2024-03-01',
                              hasta='2024-03-31', orden='iva_16')
            fila, = LectorVisor(cat, q).pagina().filas
            datos = dict(zip(filas_visor.COLUMNAS[vista], fila[1], strict=True))
            assert datos['base_16'] == 250 * factor
            assert datos['iva_exento'] == 10 * factor
            assert datos['iva_16'] == 40 * factor
            assert datos['antes_impuestos'] == 260 * factor


def test_columnas_vacias_revisa_otras_paginas_y_respeta_cero(tmp_path):
    with Catalogo(tmp_path / 'columnas.db') as cat:
        poblar(cat, 3)
        cat.conn.execute("UPDATE comprobantes SET conceptos='  ', descuento=NULL")
        cat.conn.execute("UPDATE comprobantes SET descuento='0' WHERE uuid='U-00001'")
        lector = LectorVisor(cat, ConsultaVisor('A', 'cfdi40'))
        pagina = lector.pagina(tamano=1)
        vacias = lector.columnas_vacias(pagina)
        assert 'conceptos' in vacias and 'descuento' not in vacias
        filtro = ConsultaVisor('A', 'cfdi40', criterio='UUID', texto='U-00000')
        lector = LectorVisor(cat, filtro)
        assert 'descuento' in lector.columnas_vacias(lector.pagina())


def test_impuestos_locales_netos_y_columnas_facturas(tmp_path):
    from conxml.ui.pantalla_admin import _COLUMNAS_CFDI40
    claves = filas_visor.COLUMNAS['cfdi40']
    assert claves == tuple(k for k, _, _ in _COLUMNAS_CFDI40)
    assert not {'ruta', 'no_cert_emisor', 'no_cert_sat'} & set(claves)
    origen = tmp_path / 'xml'
    origen.mkdir()
    xml = (FIXTURES / 'ingreso_iva.xml').read_text()
    (origen / 'local.xml').write_text(xml.replace('<cfdi:Complemento>', '''<cfdi:Complemento>
        <implocal:ImpuestosLocales xmlns:implocal="http://www.sat.gob.mx/implocal"
            version="1.0" TotaldeTraslados="35.50" TotaldeRetenciones="10.25"/>'''))
    with Catalogo(tmp_path / 'local.db') as cat:
        cat.crear_cliente('A', 'A', 'EKU9003173C9')
        res = importar_carpeta(cat, origen, 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)
        lector = LectorVisor(cat, ConsultaVisor('A', 'cfdi40', orden='impuestos_locales'))
        pagina = lector.pagina()
        assert pagina.filas[0][1][claves.index('impuestos_locales')] == 25.25
        assert 'impuestos_locales' not in lector.columnas_vacias(pagina)
