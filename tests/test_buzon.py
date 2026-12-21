from types import SimpleNamespace

import pytest

from conxml.catalog.db import Catalogo
from conxml.sat import buzon

RFC = "AAA010101AAA"


@pytest.fixture
def ruta(tmp_path):
    ruta = tmp_path / "catalogo.sqlite"
    with Catalogo(ruta) as cat:
        cat.crear_cliente("uno", "Uno", RFC)
        cat.crear_cliente("dos", "Dos", "BBB020202BBB")
    return ruta


def test_aislamiento_y_fallos(ruta):
    with Catalogo(ruta) as cat:
        db = cat.conn
        assert all(f[3] is None for f in buzon.panel(db))
        buzon.registrar(db, "uno", RFC, 3, 2)
        buzon.registrar(db, "uno", RFC)
    with Catalogo(ruta) as cat:
        db = cat.conn
        primero, otro = buzon.panel(db)
        assert primero[4:6] == (3, 2) and primero[7] == 1
        assert otro[3:] == (None, None, None, None, 0)
        buzon.registrar(db, "uno", RFC, 0, 0)
        assert [f[2] for f in buzon.historial(db, "uno", RFC)] == [0, None, 3]
        db.execute("UPDATE clientes SET rfc='CCC030303CCC' WHERE clave='uno'")
        db.commit()
        with pytest.raises(ValueError):
            buzon.registrar(db, "uno", RFC, 0, 0)
        assert all(f[3] is None for f in buzon.panel(db))


@pytest.mark.parametrize("a,b", [(None, 2), (-1, 0), (0, True), (1, 1000000)])
def test_conteos_invalidos(ruta, a, b):
    with Catalogo(ruta) as cat, pytest.raises(ValueError):
        buzon.registrar(cat.conn, "uno", RFC, a, b)


def test_panel_asistido(ruta, monkeypatch):
    from conxml.ui import pantalla_buzon as ui
    import tkinter
    try:
        raiz = ui.ctk.CTk()
    except tkinter.TclError as exc:
        pytest.skip(str(exc))
    try:
        raiz.withdraw()
        vista = ui.PantallaBuzon(raiz, SimpleNamespace(db_path=ruta, control_fiscal=None))
        vista.al_mostrar()
        vista.tabla.focus(vista.tabla.get_children()[0])
        monkeypatch.setattr(ui.messagebox, "askyesno", lambda *a, **k: True)
        monkeypatch.setattr(ui.messagebox, "askokcancel", lambda *a, **k: True)
        urls = []
        monkeypatch.setattr(ui.webbrowser, "open_new_tab", lambda url: urls.append(url) or True)
        vista.abrir()
        assert urls == [buzon.PORTAL]
        valores = iter([1, None, 2, 3])
        monkeypatch.setattr(ui.simpledialog, "askinteger", lambda *a, **k: next(valores))
        vista.registrar()
        with Catalogo(ruta) as cat:
            assert not buzon.historial(cat.conn, "dos", "BBB020202BBB")
        vista.registrar()
        vista.registrar(True)
        vista.historial()
        assert vista.filas[0][1][2:4] == ("2", "3")
        assert vista.filas[0][1][-1].startswith("Fallido")
    finally:
        raiz.destroy()


@pytest.mark.integration
def test_portal_publico_sin_autenticar():
    import requests

    respuesta = requests.get(buzon.PORTAL, timeout=12, allow_redirects=False)
    assert respuesta.status_code == 200
    assert 'href="https://wwwmat.sat.gob.mx/personas/iniciar-sesion"' in respuesta.text
