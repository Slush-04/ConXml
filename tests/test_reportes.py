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
