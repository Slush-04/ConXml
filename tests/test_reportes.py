from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from conxml import licensing_client
from conxml.reportes import Reporte


def cliente():
    return SimpleNamespace(required=True, allowed=lambda: True, url='https://example.test',
                           record={'device_id': 'equipo', 'token': 'prueba', 'otro': 'privado'})


@pytest.mark.parametrize('texto', ['  ', 'x' * 1001, '😀' * 501])
def test_rechaza_descripcion_invalida(texto):
    with pytest.raises(ValueError):
        Reporte.preparar('Error', 'General', texto)


def test_reintentar_no_cambia_la_operacion(monkeypatch):
    request = Mock(side_effect=[OSError(), {'folio': 19}])
    monkeypatch.setattr(licensing_client, 'request_json', request)
    reporte = Reporte.preparar('Sugerencia', 'Nómina', '  Un\nfiltro ')
    with pytest.raises(OSError):
        reporte.enviar(cliente())
    assert reporte.enviar(cliente()) == 19
    assert request.call_args_list[0] == request.call_args_list[1]
    _, ruta, datos, token = request.call_args.args
    assert ruta == '/v1/reports' and token == 'prueba'
    assert set(datos) == {'device_id','operation_id','version','os','kind','module','description'}
    assert datos['description'] == 'Un filtro' and datos['kind'] == 'suggestion'


def test_sin_acceso_no_transmite(monkeypatch):
    request = Mock()
    monkeypatch.setattr(licensing_client, 'request_json', request)
    c = cliente()
    c.allowed = lambda: False
    with pytest.raises(RuntimeError):
        Reporte.preparar('Error', 'Excel', 'Ejemplo').enviar(c)
    request.assert_not_called()


@pytest.mark.parametrize('folio', [None, False, True, 0, -1, '2'])
def test_rechaza_confirmacion_sin_folio(monkeypatch, folio):
    monkeypatch.setattr(licensing_client, 'request_json', Mock(return_value={'folio': folio}))
    with pytest.raises(ValueError):
        Reporte.preparar('Error', 'Excel', 'Ejemplo').enviar(cliente())


@pytest.mark.parametrize(('dato', 'marca'), [
    ('XAXX010101000', 'RFC'),
    ('eku-900317-3c9', 'RFC'),
    ('A&Ñ 010101 ABC', 'RFC'),
    ('XAXX\u200b010101000', 'RFC'),
    ('XEXX980612HDFBCD01', 'CURP'),
    ('123e4567-e89b-12d3-a456-426614174000', 'UUID'),
    ('123E4567E89B12D3A456426614174000', 'UUID'),
    ('eku9003173c9+soporte@example.test', 'correo'),
    ('+52 55 1234 5678', 'teléfono'),
    ('(123) 456-7890', 'teléfono'),
    ('012345678901234567', 'cuenta'),
    ('1234 5678 1234 5678', 'cuenta'),
    ('00001000000400000002', 'certificado'),
    ('https://example.test/doc?re=XAXX010101000&tt=12', 'enlace'),
    (r'C:\Users\Nombre Ficticio\Facturas\EKU9003173C9.xml', 'ruta'),
    (r'\\Servidor\Despacho\cliente.key', 'ruta'),
    ('/Users/ejemplo/certificado.cer', 'ruta'),
    ('"password": "ejemplo de prueba"', 'credencial'),
    ('contraseña de la e.firma: Imaginaria123', 'credencial'),
    ('contraseña MiPrueba123', 'credencial'),
    ('clave de acceso es 123456', 'credencial'),
    ('Authorization: Bearer simulado', 'credencial'),
    ('Bearer tokenDePrueba', 'credencial'),
    ('device_token=temporal', 'credencial'),
    ('aB9_' * 10 + 'X-Y', 'credencial'),
    ('eyJpZCI6MQ.eyJuIjoxfQ.firmaSimulada', 'credencial'),
    ('S9ejemploPruebaX' * 8, 'bloque codificado'),
    ('-----BEGIN PRIVATE KEY-----\nmaterial ficticio\n-----END PRIVATE KEY-----', 'PEM'),
    ('<cfdi:Comprobante><cfdi:Emisor Nombre="Empresa X"/></cfdi:Comprobante>', 'XML'),
    ('<tfd:TimbreFiscalDigital UUID="123E4567-E89B-12D3-A456-426614174000"/>', 'XML'),
    ('SelloSAT="prueba de sello"', 'dato fiscal'),
    ('Nombre: Cliente de Prueba', 'dato fiscal'),
    ('||1.1|XAXX010101000|123.45|sello||', 'cadena fiscal'),
])
def test_oculta_valor_completo_y_conserva_contexto(dato, marca):
    reporte = Reporte.preparar('Error', 'General', f'Error en {dato}. Sigue fallando.')
    assert reporte.descripcion == f'Error en [{marca}]. Sigue fallando.'
    assert dato not in repr(reporte)
    assert Reporte.preparar('Error', 'General', reporte.descripcion).descripcion == reporte.descripcion


@pytest.mark.parametrize('texto', [
    'Falla al introducir mi contraseña en la e.firma del SAT.',
    'El filtro RFC y la columna UUID desaparecen al exportar a Excel.',
    'Después de cambiar la contraseña no puedo abrir los XML.',
    'Error 503 en 0.3.1 el 01-02-2025 10:50:00, folio 123456789.',
    'No puedo renovar la licencia. Recibí el código de error 404.',
    'Ver archivo .key y .cer en Descargas SAT',
    'x' * 1000,
    '😀' * 500,
])
def test_conserva_descripciones_sin_datos(texto):
    assert Reporte.preparar('Error', 'Descargas SAT', texto).descripcion == texto


@pytest.mark.parametrize('fragmento', [
    '<?xml version="1.0"?>\n<cfdi:Comprobante Total="1234" Nombre="Privado',
    '<cfdi:Emisor Rfc="XAXX010101000" Nombre="Privado',
    '-----BEGIN ENCRYPTED PRIVATE KEY-----\nPrivado',
    'contraseña="Privado',
])
def test_oculta_fragmentos_incompletos(fragmento):
    reporte = Reporte.preparar('Error', 'PDF', 'Falla al abrir ' + fragmento)
    assert 'Privado' not in reporte.descripcion and reporte.descripcion.startswith('Falla al abrir [')


def test_reintento_solo_transmite_la_vista_protegida(monkeypatch):
    request = Mock(side_effect=[OSError(), {'folio': 123}])
    monkeypatch.setattr(licensing_client, 'request_json', request)
    r = Reporte.preparar('Sugerencia', 'Nómina',
                         'Falla EKU9003173C9 en archivo_123e4567-e89b-12d3-a456-426614174000.xml')
    request.assert_not_called()
    assert r.descripcion == 'Falla [RFC] en archivo_[UUID].xml'
    with pytest.raises(OSError):
        r.enviar(cliente())
    assert r.enviar(cliente()) == 123
    assert request.call_args_list[0] == request.call_args_list[1]
    assert request.call_args.args[2]['description'] == r.descripcion
    assert 'EKU9003173C9' not in repr(request.call_args)


def test_rechaza_descripcion_sin_revisar_antes_de_la_red(monkeypatch):
    request = Mock()
    monkeypatch.setattr(licensing_client, 'request_json', request)
    r = replace(Reporte.preparar('Error', 'Excel', 'Prueba'), descripcion='token=secreto')
    with pytest.raises(ValueError, match='revisar'):
        r.enviar(cliente())
    request.assert_not_called()


def test_rechaza_texto_vacio_tras_limpiar_y_exceso_tras_sustituir():
    for texto in ('\u200b\x00', 'x' * 993 + ' a@b.mx'):
        with pytest.raises(ValueError, match='1000'):
            Reporte.preparar('Error', 'Excel', texto)
