"""Solo archivos de prueba creados en el perfil temporal."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from conxml import respaldos as r
from conxml.catalog.db import Catalogo
from conxml.cfdi.parser import parse_comprobante

CLAVE = 'simulada para convertir ZIP'


def legado(root):
    perfil = root / 'datos'
    xml = Path(__file__).parent / 'fixtures' / 'ingreso_iva.xml'
    with Catalogo(perfil / 'catalogo.db') as db:
        db.crear_cliente('DEMO', 'Cliente inventado', 'EKU9003173C9')
        db.insert_comprobante('DEMO', parse_comprobante(xml))
    return r._crear_zip(perfil, root / 'histórico.zip').ruta


def test_conserva_zip_hasta_verificar_y_confirmar(tmp_path):
    zip_path = legado(tmp_path)
    inicial = zip_path.read_bytes()
    copia = r.proteger_zip(zip_path, clave=CLAVE)
    assert zip_path.read_bytes() == inicial and copia.cifrado.read_bytes() != inicial
    with r.abrir_zip(copia.cifrado, CLAVE) as recuperado:
        assert recuperado.read() == inicial
    with pytest.raises(FileExistsError):
        r.proteger_zip(zip_path, clave=CLAVE)
    with pytest.raises(ValueError):
        r.retirar_zip(copia, clave=CLAVE + 'X')
    assert zip_path.exists()
    r.retirar_zip(copia, clave=CLAVE)
    assert not zip_path.exists()
    destino = tmp_path / 'recuperado'
    r.restaurar_respaldo(copia.cifrado, destino, clave=CLAVE)
    with Catalogo(destino / 'catalogo.db') as db:
        fila, = list(db.consulta())
        assert float(fila['total']) == 1160 and Path(fila['ruta']).is_file()


@pytest.mark.parametrize('archivo', ['original', 'cifrado'])
def test_rechaza_cambios_tras_convertir(tmp_path, archivo):
    copia = r.proteger_zip(legado(tmp_path), clave=CLAVE)
    getattr(copia, archivo).write_bytes(b'otro contenido')
    with pytest.raises(ValueError):
        r.retirar_zip(copia, clave=CLAVE)
    assert copia.original.is_file()


def test_no_publica_si_falla_verificacion(tmp_path, monkeypatch):
    origen = legado(tmp_path)
    antes = hashlib.sha256(origen.read_bytes()).digest()
    monkeypatch.setattr(r, 'cifrar', lambda src, dest, *a: dest.write_bytes(b'fallo'))
    with pytest.raises(ValueError):
        r.proteger_zip(origen, clave=CLAVE)
    assert hashlib.sha256(origen.read_bytes()).digest() == antes
    assert not list(tmp_path.glob('*.cxbackup'))


@pytest.mark.parametrize('confirmar', [False, True])
def test_lote_mixto(tmp_path, monkeypatch, confirmar):
    from conxml.ui import pantalla_ajustes as ui
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path / 'datos'))
    valido = legado(tmp_path)
    ajeno = tmp_path / 'ajeno.zip'
    with r.zipfile.ZipFile(ajeno, 'w') as z:
        z.writestr('texto.txt', 'ajeno')
    monkeypatch.setattr(ui.filedialog, 'askopenfilenames', lambda **kw: [str(ajeno), str(valido)])
    mensajes = Mock()
    mensajes.askyesno.return_value = confirmar
    monkeypatch.setattr(ui, 'messagebox', mensajes)
    app = SimpleNamespace(ejecutar=lambda tarea, fin, *args: fin(tarea()))
    form = SimpleNamespace(app=app, _pedir_clave=lambda: CLAVE)
    ui.PantallaAjustes._proteger_zip(form)
    assert mensajes.askyesno.call_args.kwargs['default'] == 'no'
    assert valido.exists() != confirmar and valido.with_suffix('.cxbackup').is_file()
    assert ajeno.exists() and not ajeno.with_suffix('.cxbackup').exists()
