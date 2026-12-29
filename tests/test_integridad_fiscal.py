"""Regresiones de lectura, vigencia y conservación del XML. Solo CFDI sintéticos."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.cfdi import CFDIParseError, parse_comprobante
from conxml.conciliacion import Periodo, comparar
from conxml.diot import generar
from conxml.export.listado import exportar_listado
from conxml.visor_fiscal import leer

FIX = Path(__file__).parent / 'fixtures'
RFC = 'ABC010101AA1'
UUID = '123E4567-E89B-12D3-A456-426614174000'
MES = '2024-02'
PERIODO = Periodo('a', RFC, MES, 'Recibidos')


def xml(nombre='ingreso_iva'):
    return (FIX / (nombre + '.xml')).read_text().replace('XAXX010101000', RFC)


@pytest.fixture
def caso(tmp_path):
    ruta = tmp_path / 'original.xml'
    ruta.write_text(xml())
    db = tmp_path / 'db'
    with Catalogo(db) as cat:
        cat.crear_cliente('a', 'Receptor', RFC)
        assert importar_carpeta(cat, ruta, 'a').insertados == 1
    return db, ruta


@pytest.mark.parametrize('campo,valor', [('Total', '1160.00'), ('SubTotal', '1000.00')])
@pytest.mark.parametrize('invalido', [None, '', ' ', 'abc', 'NaN', 'sNaN', 'Infinity', '-1',
                                      '1_000', '1e2', '1,20', '0.0000001'])
def test_importe_obligatorio(campo, valor, invalido):
    atributo = f' {campo}="{valor}"'
    reemplazo = '' if invalido is None else f' {campo}="{invalido}"'
    with pytest.raises(CFDIParseError, match=campo):
        parse_comprobante('memoria.xml', contenido=xml().replace(atributo, reemplazo).encode())


def test_lote_invalido_no_oculta_error_ni_pierde_cero_real(tmp_path):
    (tmp_path / 'a.xml').write_text(xml().replace(' Total="1160.00"', ' Total="abc"'))
    (tmp_path / 'b.xml').write_text(xml('pago_rep_basico'))
    with Catalogo(tmp_path / 'db') as cat:
        cat.crear_cliente('a', 'Receptor', RFC)
        resultado = importar_carpeta(cat, tmp_path, 'a')
        assert (resultado.errores, resultado.insertados) == (1, 1)
        assert 'Total' in resultado.detalle_errores[0]
        assert cat.contar('errores') == cat.contar('pagos') == 1
        assert float(next(cat.consulta())['total']) == 0


def test_relaciones_oficiales_y_heredadas_en_catalogo_y_excel(tmp_path):
    texto = xml('egreso_nota_credito').replace('cfdi:Relacionado ', 'cfdi:CfdiRelacionado ')
    otro = 'AAAAAAAA-1111-2222-3333-444444444444'
    texto = texto.replace('</cfdi:CfdiRelacionados>', f'''</cfdi:CfdiRelacionados>
        <cfdi:CfdiRelacionados TipoRelacion="04">
            <cfdi:Relacionado UUID="{otro}"/>
        </cfdi:CfdiRelacionados>''')
    ruta = tmp_path / 'e.xml'
    ruta.write_text(texto)
    esperado = [UUID, '5A6B7C8D-9E0F-4A1B-8C2D-3E4F5A6B7C8D', otro]
    c = parse_comprobante(ruta)
    assert c.relaciones == esperado
    assert c.tipo_relacion == '01'
    assert [(g.tipo, g.uuids) for g in c.grupos_relacion] == [('01', esperado[:2]), ('04', [otro])]
    with Catalogo(tmp_path / 'db') as cat:
        cat.crear_cliente('a', 'Demo', RFC)
        assert importar_carpeta(cat, ruta, 'a').insertados == 1
        fila = next(cat.consulta())
        assert fila['relaciones'] == ', '.join(esperado)
        assert json.loads(fila['grupos_relacion_json']) == [
            {'tipo': '01', 'uuids': esperado[:2]}, {'tipo': '04', 'uuids': [otro]}]
        libro = load_workbook(exportar_listado(cat, tmp_path / 'reporte.xlsx'))
        assert libro['Listado']['E2'].value == ', '.join(esperado)
        libro.close()


@pytest.mark.parametrize('atributo', ['TipoRelacion="01"', f'UUID="{UUID}"'])
def test_grupo_incompleto_no_pierde_relaciones_en_silencio(atributo):
    datos = xml('egreso_nota_credito').replace('cfdi:Relacionado ', 'cfdi:CfdiRelacionado ')
    with pytest.raises(CFDIParseError, match='CfdiRelacionados'):
        parse_comprobante('memoria.xml', contenido=datos.replace(atributo, '').encode())


def validar(cat, estado, fecha, tipo='I', cliente='a', rfc=RFC):
    cat.conn.execute('''INSERT OR REPLACE INTO cotejo_validacion
        SELECT ?,?,lower(uuid),?,? FROM comprobantes WHERE tipo_comprobante=?''',
        (cliente, rfc, estado, fecha, tipo))
    cat.commit()


@pytest.mark.parametrize('local,fecha,validacion,corte,cancelados', [
    ('Vigente', None, 'Cancelado', '2024-03-01', 1),
    ('Vigente', '2024-03-01', 'Cancelado', '2024-03-02', 1),
    ('Vigente', '2024-03-03', 'Cancelado', '2024-03-02', 0),
    ('Cancelado', '2024-02-01', 'Vigente', '2024-03-01', 0),
    ('Cancelado', '2024-03-01', 'Vigente', '2024-03-01', 1),
    ('Vigente', '2024-03-01', 'Cancelado', '2024-03-01', 1),
    ('Cancelado', '2024-03-01', 'No Encontrado', '2024-03-02', 1),
    ('No Encontrado', '2024-03-02', 'Cancelado', '2024-03-01', 1),
])
def test_estado_coincide_con_cotejo_y_visor(caso, local, fecha, validacion, corte, cancelados):
    db, _ = caso
    with Catalogo(db) as cat:
        cat.conn.execute('UPDATE comprobantes SET estatus=?, estatus_fecha=?', (local, fecha))
        validar(cat, validacion, corte)
    estado = 'Cancelado' if cancelados else 'Vigente'
    assert comparar(SimpleNamespace(db_path=db), PERIODO)['filas'][0]['local'] == estado
    assert leer(db, 'a', RFC, 2024, 'Recibidas')[0][0]['sat'] == estado
    _, proveedores, n = generar(db, 'a', MES)
    assert n == cancelados
    assert sum(p.entero(12) for p in proveedores) == (0 if n else 1000)


def test_cotejo_de_otro_titular_no_afecta_diot(caso):
    db, _ = caso
    with Catalogo(db) as cat:
        validar(cat, 'Cancelado', '2024-04-01', cliente='b')
        validar(cat, 'Cancelado', '2024-04-02', rfc='OTR010101AA1')
    assert generar(db, 'a', MES)[1][0].entero(12) == 1000


def test_cancelacion_en_metadatos_de_recibidos(caso):
    db, _ = caso
    with Catalogo(db) as cat:
        validar(cat, 'Vigente', '2024-02-15')
        cat.conn.execute('INSERT INTO cotejo_sat VALUES(?,?,?,?,?,?,?,?)',
                         (*PERIODO.llave, 'SAT', '2024-03-01', 1,
                          json.dumps({UUID: {'sat': 'Cancelado'}})))
        cat.commit()
    assert generar(db, 'a', MES) == (RFC, [], 1)


def test_empate_con_metadatos_impide_cerrar_el_periodo(caso):
    db, _ = caso
    with Catalogo(db) as cat:
        validar(cat, 'Vigente', '2024-03-01')
        c = next(cat.consulta())
        meta = dict(sat='Cancelado', tipo='I', emisor=c['emisor_rfc'], receptor=RFC,
                    fecha=c['fecha'], monto=c['total'], moneda='MXN')
        cat.conn.execute('INSERT INTO cotejo_sat VALUES(?,?,?,?,?,?,?,?)',
                         (*PERIODO.llave, 'SAT', '2024-03-01', 1, json.dumps({UUID: meta})))
        cat.commit()
    corte = comparar(SimpleNamespace(db_path=db), PERIODO)
    assert (corte['cierre'], corte['revisar']) == ('Pendientes', 1)
    assert generar(db, 'a', MES) == (RFC, [], 1)


def test_base_editada_no_se_suma_ni_se_acepta_al_reimportar(caso):
    db, ruta = caso
    original = ruta.read_bytes()
    ruta.write_bytes(original.replace(b'Base="1000.00"', b'Base="2000.00"'))
    _, (p,), _ = generar(db, 'a', MES)
    assert not p.montos
    assert any('XML sin sumar' in a and UUID in a for a in p.avisos)
    assert comparar(SimpleNamespace(db_path=db), PERIODO)['filas'][0]['problema_xml'] == 'XML dañado'
    assert leer(db, 'a', RFC, 2024, 'Recibidas')[0][0]['fallo']
    with Catalogo(db) as cat:
        assert importar_carpeta(cat, ruta, 'a').errores == 1
        assert next(cat.consulta())['xml_sha256'] == sha256(original).hexdigest()
    ruta.write_bytes(original)
    assert generar(db, 'a', MES)[1][0].entero(12) == 1000


def test_reponer_original_en_otra_ruta_conserva_el_archivo_alterado(caso):
    db, ruta = caso
    copia = ruta.with_name('recuperado.xml')
    copia.write_bytes(ruta.read_bytes())
    alterado = xml().replace('Base="1000.00"', 'Base="2000.00"')
    ruta.write_text(alterado)
    with Catalogo(db) as cat:
        assert importar_carpeta(cat, copia, 'a').omitidos == 1
        assert next(cat.consulta())['ruta'] == str(copia)
        assert cat.contar('comprobantes') == 1
    assert ruta.read_text() == alterado
    assert generar(db, 'a', MES)[1][0].entero(12) == 1000


def rep():
    return xml('pago_rep_basico').replace('Fecha="2024-02-', 'Fecha="2024-03-').replace(
        '</pago20:Pago>', '''
        <pago20:ImpuestosP><pago20:TrasladosP>
        <pago20:TrasladoP BaseP="150" ImpuestoP="002" TipoFactorP="Tasa"
                          TasaOCuotaP="0.16" ImporteP="24"/>
        </pago20:TrasladosP></pago20:ImpuestosP></pago20:Pago>''')


def test_rep_posterior_cancelado_no_suprime_el_pue(caso):
    db, ruta = caso
    pago = ruta.with_name('rep.xml')
    pago.write_text(rep())
    with Catalogo(db) as cat:
        assert importar_carpeta(cat, pago, 'a').insertados == 1
        validar(cat, 'Cancelado', '2024-04-01', 'P')
    _, (p,), n = generar(db, 'a', MES)
    assert (p.entero(12), p.entero(22), n) == (1000, 160, 1)
    assert not any('vinculada' in a for a in p.avisos)


def test_rep_excluido_por_cancelacion_de_factura(caso):
    db, ruta = caso
    pago = ruta.with_name('rep.xml')
    pago.write_text(rep())
    with Catalogo(db) as cat:
        assert importar_carpeta(cat, pago, 'a').insertados == 1
        validar(cat, 'Cancelado', '2024-04-01')
    _, (p,), n = generar(db, 'a', MES)
    assert n == 1 and not p.montos
    assert any('Factura cancelada' in a and UUID in a for a in p.avisos)


def test_reemplazo_de_rep_cancelado_no_duplica_parcialidad(caso):
    db, ruta = caso
    pago = ruta.with_name('rep.xml')
    pago.write_text(rep())
    anterior = parse_comprobante(pago).uuid
    siguiente = pago.with_name('otro.xml')
    siguiente.write_text(rep().replace(anterior, 'BB000000-AAAA-BBBB-CCCC-111111111111'))
    with Catalogo(db) as cat:
        assert importar_carpeta(cat, ruta.parent, 'a').insertados == 2
        cat.conn.execute('INSERT INTO cotejo_sat VALUES(?,?,?,?,?,?,?,?)',
                         ('a', RFC, '2024-03', 'Recibidos', 'SAT', '2024-04-01', 1,
                          json.dumps({anterior: {'sat': 'Cancelado'}})))
        cat.commit()
    _, (p,), n = generar(db, 'a', MES)
    assert (n, p.entero(12), p.entero(22)) == (1, 150, 24)
    assert not any('repetida' in a for a in p.avisos)
    siguiente.write_text(siguiente.read_text().replace('BaseP="150"', 'BaseP="900"'))
    _, (p,), _ = generar(db, 'a', MES)
    assert not p.montos and any('XML modificado' in a for a in p.avisos)


def test_conflicto_no_hereda_vinculos_de_otro_cliente(caso):
    db, ruta = caso
    otra = ruta.with_name('copia.xml')
    otra.write_text(xml().replace('Base="1000.00"', 'Base="1.00"'))
    with Catalogo(db) as cat:
        cat.crear_cliente('b', 'Emisor', 'EKU9003173C9')
        resultado = importar_carpeta(cat, otra, 'b')
        assert resultado.errores == 1 and not resultado.uuids
        assert cat.contar_consulta('b') == 0
        assert next(cat.consulta('a'))['ruta'] == str(ruta)
        otra.write_bytes(ruta.read_bytes())
        assert importar_carpeta(cat, otra, 'b').asociados == 1
        assert cat.contar('comprobantes') == 1
        assert cat.contar_consulta('a') == cat.contar_consulta('b') == 1


def test_cambio_entre_lecturas_no_indexa_pagos_ajenos(tmp_path, monkeypatch):
    from conxml.catalog import importer
    ruta = tmp_path / 'rep.xml'
    ruta.write_text(rep())

    def cambiar(ruta):
        c = parse_comprobante(ruta)
        ruta.write_text(rep().replace('Monto="1160.00"', 'Monto="0.00"'))
        return c

    monkeypatch.setattr(importer, 'parse_comprobante', cambiar)
    with Catalogo(tmp_path / 'db') as cat:
        cat.crear_cliente('a', 'Demo', RFC)
        resultado = importar_carpeta(cat, ruta, 'a')
        assert resultado.errores == 1 and 'cambió' in resultado.detalle_errores[0]
        assert cat.contar('comprobantes') == cat.contar('pagos') == 0


def test_migrar_v1_sin_aceptar_archivos_al_abrir(caso):
    db, ruta = caso
    egreso = ruta.with_name('e.xml')
    egreso.write_text(xml('egreso_nota_credito').replace('cfdi:Relacionado ', 'cfdi:CfdiRelacionado '))
    pago = ruta.with_name('rep.xml')
    pago.write_text(rep())
    with Catalogo(db) as cat:
        importar_carpeta(cat, ruta.parent, 'a')
        cat.guardar_seleccion_boveda('a', [UUID])
        cat.conn.execute("UPDATE comprobantes SET relaciones=NULL, estatus='Vigente'")
        # El parser anterior guardaba Decimal(0) como texto '0', incluso para 0.00.
        cat.conn.execute("UPDATE comprobantes SET subtotal='0',total='0' WHERE tipo_comprobante='P'")
        cat.conn.execute('ALTER TABLE comprobantes DROP COLUMN grupos_relacion_json')
        cat.conn.execute('ALTER TABLE comprobantes DROP COLUMN xml_sha256')
        cat.conn.execute('PRAGMA user_version=1')
        cat.commit()
    with Catalogo(db, solo_lectura=True) as cat:
        assert len(list(cat.consulta('a'))) == 3
    leer(db, 'a', RFC, 2024, 'Recibidas')
    with sqlite3.connect(db) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 1
    _, (p,), _ = generar(db, 'a', MES)
    assert not p.montos and any('sin huella' in a for a in p.avisos)
    with Catalogo(db) as cat:
        assert cat.conn.execute('PRAGMA user_version').fetchone()[0] == 2
        assert cat.conn.execute('SELECT COUNT(xml_sha256) FROM comprobantes').fetchone()[0] == 0
        ruta.write_text(xml().replace('Base="1000.00"', 'Base="2000.00"'))
        assert importar_carpeta(cat, ruta, 'a').errores == 1
        ruta.write_text(xml())
        resultado = importar_carpeta(cat, ruta.parent, 'a')
        assert (resultado.errores, resultado.omitidos) == (0, 3), resultado.detalle_errores
        assert cat.conn.execute('SELECT COUNT(xml_sha256) FROM comprobantes').fetchone()[0] == 3
        assert cat.conn.execute('SELECT uuid FROM seleccion_boveda').fetchone()[0] == UUID
        assert cat.contar('pagos') == 1
        assert all(f['estatus'] == 'Vigente' for f in cat.consulta())
        fila = next(cat.consulta(tipo='E'))
        assert UUID in fila['relaciones']
        assert json.loads(fila['grupos_relacion_json'])[0]['uuids'][0] == UUID
        assert cat.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert generar(db, 'a', MES)[1][0].entero(12) == 150


def test_migracion_de_huellas_no_reactiva_vinculos_eliminados(caso):
    db, _ = caso
    with Catalogo(db) as cat:
        cat.conn.execute('DELETE FROM comprobantes_clientes')
        cat.conn.execute('ALTER TABLE comprobantes DROP COLUMN xml_sha256')
        cat.conn.execute('PRAGMA user_version=1')
        cat.commit()
    with Catalogo(db) as cat:
        assert cat.contar_consulta('a') == 0
        assert cat.contar('comprobantes') == 1


def test_restauracion_valida_la_misma_huella_en_otra_ruta(tmp_path):
    from conxml.respaldos import crear_respaldo, restaurar_respaldo
    origen = tmp_path / 'origen'
    destino = tmp_path / 'restaurado'
    ruta = tmp_path / 'externo.xml'
    ruta.write_text(xml())
    with Catalogo(origen / 'catalogo.db') as cat:
        cat.crear_cliente('a', 'Demo', RFC)
        importar_carpeta(cat, ruta, 'a')
    clave = 'ClaveFicticiaSoloParaPruebas'
    copia = crear_respaldo(origen, tmp_path / 'respaldo.cxbackup', clave=clave)
    restaurar_respaldo(copia.ruta, destino, clave=clave)
    db = destino / 'catalogo.db'
    with Catalogo(db) as cat:
        f = next(cat.consulta())
        assert Path(f['ruta']).is_relative_to(destino)
        assert f['xml_sha256'] == sha256(ruta.read_bytes()).hexdigest()
        assert cat.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert generar(db, 'a', MES)[1][0].entero(12) == 1000


def test_boveda_no_confunde_dos_versiones_de_un_uuid(tmp_path, monkeypatch):
    from conxml.boveda import copiar_xmls
    from conxml.config import Config
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path / 'datos'))
    cfg = Config()
    carpeta = tmp_path / 'entrada'
    carpeta.mkdir()
    ruta = carpeta / 'primero.xml'
    ruta.write_text(xml())
    copia = copiar_xmls(carpeta, cfg, 'a', RFC, deduplicar_uuid=True)
    assert copia.copiados == 1
    ruta.write_text(xml().replace('Base="1000.00"', 'Base="2.00"'))
    otra = copiar_xmls(carpeta, cfg, 'a', RFC, deduplicar_uuid=True)
    assert otra.errores == 1 and not otra.archivos
    assert copia.archivos[0].read_text() == xml()


def test_migracion_no_confirma_parcialidades_cambiadas(tmp_path):
    ruta = tmp_path / 'p.xml'
    ruta.write_text(rep())
    with Catalogo(tmp_path / 'db') as cat:
        cat.crear_cliente('a', 'Demo', RFC)
        assert importar_carpeta(cat, ruta, 'a').insertados == 1
        cat.conn.execute('UPDATE comprobantes SET xml_sha256=NULL')
        cat.commit()
        for dato, cambio in [('NumParcialidad="1"', 'NumParcialidad="2"'),
                             ('FechaPago="2024-02-', 'FechaPago="2024-01-')]:
            ruta.write_text(rep().replace(dato, cambio))
            assert importar_carpeta(cat, ruta, 'a').errores == 1
            assert next(cat.consulta())['xml_sha256'] is None
        assert cat.contar('pagos') == cat.contar('doctos_relacionados') == 1


def test_cotejo_anterior_pide_reimportar_sin_confundir_con_dano(caso):
    db, ruta = caso
    with Catalogo(db) as cat:
        cat.conn.execute('UPDATE comprobantes SET xml_sha256=NULL')
        cat.commit()
    cfg = SimpleNamespace(db_path=db)
    fila = comparar(cfg, PERIODO)['filas'][0]
    assert (fila['accion'], fila['problema_xml']) == ('Revisar', 'XML sin huella')
    assert 'sin huella' in leer(db, 'a', RFC, 2024, 'Recibidas')[0][0]['fallo']
    with Catalogo(db) as cat:
        assert importar_carpeta(cat, ruta, 'a').omitidos == 1
    assert not comparar(cfg, PERIODO)['filas'][0]['problema_xml']
    assert generar(db, 'a', MES)[1][0].entero(12) == 1000
