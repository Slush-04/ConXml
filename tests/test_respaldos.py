import json
from pathlib import Path
import zipfile

import pytest

from conxml.catalog.db import Catalogo
from conxml.cifrado_respaldo import abrir_zip, modo_respaldo, keyring
from conxml.cfdi.parser import parse_comprobante
from conxml import estado_local
from conxml.respaldos import _crear_zip, crear_respaldo, restaurar_respaldo, respaldo_automatico

FIXTURES = Path(__file__).parent / 'fixtures'


def preparar(base):
    with Catalogo(base / 'catalogo.db') as cat:
        cat.crear_cliente('C1', 'Cliente de prueba', 'EKU9003173C9')
        c = parse_comprobante(FIXTURES / 'ingreso_iva.xml')
        cat.insert_comprobante('C1', c)
    estado_local.guardar({'sesion': {'cliente': 'C1', 'pantalla': 'admin40'}, 'limpiar_al_leer': False}, base / 'preferencias.json')
    return c.uuid


def test_respaldo_autocontenido_restaura_xml_externo_y_sesion(tmp_path):
    base = tmp_path / 'original'
    uuid = preparar(base)
    privados = ['privada.key', 'firma.PFX', 'llave.pem', 'firma.p12', 'firma.cer']
    for nombre in privados:
        (base / nombre).write_text('no respaldar')
    (base / '.conxml-cliente').write_text('C1')
    (base / 'configuraciones').mkdir()
    (base / 'configuraciones' / 'columnas_cfdi.json').write_text('{"ocultas": ["ruta"]}')
    resultado = _crear_zip(base, tmp_path / 'respaldo.zip')
    assert resultado.faltantes == []
    with zipfile.ZipFile(resultado.ruta) as z:
        assert not set(privados).intersection(z.namelist())
        assert z.read('.conxml-cliente') == b'C1'
    destino = tmp_path / 'recuperado'
    destino.mkdir()
    (destino / 'anterior.txt').write_text('conservar')
    previa = restaurar_respaldo(resultado.ruta, destino)
    assert (previa / 'anterior.txt').read_text() == 'conservar'
    assert estado_local.cargar(destino / 'preferencias.json')['sesion']['cliente'] == 'C1'
    with Catalogo(destino / 'catalogo.db') as cat:
        fila = dict(next(cat.consulta()))
        assert fila['uuid'] == uuid
        assert Path(fila['ruta']).is_relative_to(destino)
        assert Path(fila['ruta']).read_bytes() == (FIXTURES / 'ingreso_iva.xml').read_bytes()
        assert cat.obtener_cliente('C1')['nombre'] == 'Cliente de prueba'


def test_corrupto_no_toca_datos_actuales(tmp_path):
    base = tmp_path / 'datos'
    preparar(base)
    zip_original = _crear_zip(base, tmp_path / 'bueno.zip').ruta
    with zipfile.ZipFile(zip_original) as z, zipfile.ZipFile(tmp_path / 'malo.zip', 'w') as malo:
        for n in z.namelist():
            malo.writestr(n, b'corrupto' if n == 'preferencias.json' else z.read(n))
    antes = (base / 'preferencias.json').read_bytes()
    with pytest.raises(ValueError, match='dañado'):
        restaurar_respaldo(tmp_path / 'malo.zip', base)
    assert (base / 'preferencias.json').read_bytes() == antes


def test_rechaza_rutas_fuera_del_respaldo(tmp_path):
    archivo = tmp_path / 'traversal.zip'
    with zipfile.ZipFile(archivo, 'w') as z:
        z.writestr('manifest.json', '{}')
        z.writestr('../fuera.txt', 'malicioso')
    with pytest.raises(ValueError, match='ruta'):
        restaurar_respaldo(archivo, tmp_path / 'datos')
    assert not (tmp_path / 'fuera.txt').exists()


def test_rechaza_manifiesto_desmesurado_sin_tocar_datos(tmp_path):
    base = tmp_path / 'datos'
    preparar(base)
    archivo = tmp_path / 'enorme.zip'
    with zipfile.ZipFile(archivo, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json', ' ' * (4 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match='manifiesto.*grande'):
        restaurar_respaldo(archivo, base)
    assert (base / 'catalogo.db').exists()


def test_incluye_wal_y_registra_xml_faltante(tmp_path):
    base = tmp_path / 'datos'
    uuid = preparar(base)
    with Catalogo(base / 'catalogo.db') as cat:
        cat.conn.execute('UPDATE comprobantes SET ruta=? WHERE uuid=?', (str(tmp_path / 'ausente.xml'), uuid))
        cat.conn.commit()
        resultado = _crear_zip(base, tmp_path / 'archivo.zip')
    assert len(resultado.faltantes) == 1
    with zipfile.ZipFile(resultado.ruta) as z:
        manifest = json.loads(z.read('manifest.json'))
        assert manifest['xml_faltantes'] == resultado.faltantes
    restaurar_respaldo(resultado.ruta, tmp_path / 'restaurado')
    with Catalogo(tmp_path / 'restaurado' / 'catalogo.db') as cat:
        assert cat.contar('comprobantes') == 1


def test_retencion_no_borra_manuales_ni_anida_respaldos(tmp_path, almacen):
    preparar(tmp_path)
    manual = crear_respaldo(tmp_path, tmp_path / 'respaldos' / 'auto_20000101_000000_000000.cxbackup', clave=CLAVE).ruta
    for _ in range(3):
        ultimo = respaldo_automatico(tmp_path, conservar=2)
    assert manual.is_file()
    assert len(list((tmp_path / 'respaldos').glob('auto_*.cxbackup'))) == 3
    with abrir_zip(ultimo.ruta, None) as datos, zipfile.ZipFile(datos) as z:
        assert not any(n.startswith('respaldos/') for n in z.namelist())


def test_preferencias_se_combinan_y_recuperan_sesion(tmp_path):
    ruta = tmp_path / 'preferencias.json'
    estado_local.guardar({'ocultar_instrucciones_boveda': True}, ruta)
    estado_local.guardar({'sesion': {'cliente': 'C1'}}, ruta)
    assert estado_local.cargar(ruta) == {'ocultar_instrucciones_boveda': True, 'sesion': {'cliente': 'C1'}}


CLAVE = 'ejemplo temporal de ensayo'


@pytest.fixture
def almacen(monkeypatch):
    store = {}
    monkeypatch.setattr(keyring, 'get_password', lambda s, u: store.get((s, u)))
    monkeypatch.setattr(keyring, 'set_password', lambda s, u, v: store.update({(s, u): v}))
    return store


@pytest.mark.parametrize('auto', [True, False])
def test_privacidad_y_recuperacion(tmp_path, almacen, auto):
    base = tmp_path / 'original'
    uid = preparar(base)
    for fichero in ['ajeno.pdf', 'notas.txt', 'otro.xml', 'errores.log', 'otra.zip',
                    'cliente.json', 'pendiente.cxbackup', 'cache.sql']:
        (base / fichero).write_bytes(b'ajeno')
    ruta = (respaldo_automatico(base) if auto else
            crear_respaldo(base, tmp_path / 'copia.cxbackup', clave=CLAVE)).ruta
    assert modo_respaldo(ruta) == (b'A' if auto else b'P')
    assert not zipfile.is_zipfile(ruta)
    assert b'catalogo.db' not in ruta.read_bytes()
    destino = tmp_path / 'restaurado'
    restaurar_respaldo(ruta, destino, clave=None if auto else CLAVE)
    assert {f.name for f in destino.iterdir()} == {'catalogo.db', 'documentos', 'preferencias.json'}
    with Catalogo(destino / 'catalogo.db') as db:
        fila = next(db.consulta())
        assert fila['uuid'] == uid and Path(fila['ruta']).is_file()


def test_rechazo_antes_de_reemplazar(tmp_path):
    base = tmp_path / 'actual'
    preparar(base)
    ruta = crear_respaldo(base, tmp_path / 'test.cxbackup', clave=CLAVE).ruta
    antes = (base / 'catalogo.db').read_bytes()
    original = ruta.read_bytes()
    for datos, clave in [(original, CLAVE + 'x'), (original[:-5], CLAVE),
                         (original[:50] + bytes([original[50] ^ 1]) + original[51:], CLAVE)]:
        ruta.write_bytes(datos)
        with pytest.raises(ValueError):
            restaurar_respaldo(ruta, base, clave=clave)
        assert (base / 'catalogo.db').read_bytes() == antes
    with pytest.raises(ValueError):
        crear_respaldo(base, ruta, clave='corta')
    assert ruta.read_bytes() == datos


def test_fallo_de_almacen_no_deja_zip_ni_borra_copias(tmp_path, almacen, monkeypatch):
    preparar(tmp_path)
    ruta = respaldo_automatico(tmp_path).ruta
    almacen.clear()
    with pytest.raises(ValueError):
        restaurar_respaldo(ruta, tmp_path)
    assert not almacen
    monkeypatch.setattr(keyring, 'set_password', lambda *args: None)
    with pytest.raises(ValueError):
        respaldo_automatico(tmp_path, conservar=1)
    assert list((tmp_path / 'respaldos').iterdir()) == [ruta]
