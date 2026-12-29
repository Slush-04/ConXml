"""Lotes locales sin credenciales, red ni tareas de sistema."""
from datetime import datetime, timedelta
from threading import Event
from unittest.mock import Mock

import pytest

from conxml import estado_local
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat import buzon, lote_buzon as lote


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    cfg = Config()
    with Catalogo(cfg.db_path) as cat:
        for nombre in "ABCD":
            cat.crear_cliente(nombre, nombre, nombre * 3 + "010101AAA")
        cat.conn.execute("UPDATE clientes SET activo=0 WHERE clave='D'")
        cat.commit()
    estado_local.guardar({"sat_autorizados": ["A", "B", "D"]})
    monkeypatch.setattr(lote, "require_access", lambda: None)
    monkeypatch.setattr(lote.programador_sistema, "instalar", Mock())
    monkeypatch.setattr(lote.llavero, "clave_local", lambda cfg, c: "temporal")
    monkeypatch.setattr(lote.llavero, "_almacen", Mock())
    monkeypatch.setattr(lote.portal_buzon, "firma_buzon", lambda cfg, c, rfc, clave: c)
    lector = Mock(return_value=(0, 0))
    monkeypatch.setattr(lote.portal_buzon, "consultar", lector)
    return cfg, lector


def test_aislamiento_y_alertas_sin_duplicar(entorno):
    cfg, lector = entorno
    lector.side_effect = [(2, 1), RuntimeError("dato privado"), (2, 1), (0, 0),
                          lote.portal_buzon.LecturaParcial(3), (0, 0), (3, 2), (0, 0)]
    assert lote.ejecutar(cfg) == [(False, True), (True, False)]
    assert [llamada.kwargs["fiel"] for llamada in lector.call_args_list] == ["A", "B"]
    assert lote.ejecutar(cfg) == [(False, False), (False, False)]
    with Catalogo(cfg.db_path) as cat:
        db = cat.conn
        avisos = buzon.alertas(db)
        assert len(avisos) == 1 and "inicial" in avisos[0][4]
        assert "dato privado" not in str(list(db.iterdump()))
        assert lote.ejecutar(cfg)[0] == (True, True)
        assert buzon.panel(db)[0][4:6] == (2, 1)
        assert buzon.resumen_eventos(db)[("A", "AAA010101AAA")][2] == 3
        buzon.reconocer(db, [avisos[0][0]])
        assert len(buzon.alertas(db)) == 1
        assert lote.ejecutar(cfg)[0] == (False, True)
        assert buzon.alertas(db)[0][4] == "+1 comun."
        db.execute("UPDATE clientes SET rfc='XYZ010101AAA' WHERE clave='A'")
        db.commit()
        assert not buzon.alertas(db)


def test_programacion_diaria_y_bloqueo(entorno):
    cfg, lector = entorno
    hoy = datetime(2026, 12, 20, 8)
    with pytest.raises(ValueError):
        lote.programar(cfg, "24:00")
    lote.programar(cfg, "08:00", hoy - timedelta(minutes=1))
    lote.programador_sistema.instalar.assert_called_once_with(cfg)
    assert not lote.ejecutar_diario(cfg, hoy - timedelta(seconds=1))
    with lote.bloqueo(cfg, lote.CANDADO):
        assert not lote.ejecutar_diario(cfg, hoy)
        with pytest.raises(ValueError):
            lote.ejecutar(cfg)
    assert len(lote.ejecutar_diario(cfg, hoy)) == 2
    assert not lote.ejecutar_diario(cfg, hoy + timedelta(minutes=1))
    assert len(lote.ejecutar_diario(cfg, hoy + timedelta(days=1, hours=2))) == 2
    lote.programar(cfg, "")
    assert not lote.ejecutar_diario(cfg, hoy + timedelta(days=2))
    assert lector.call_count == 4


def test_revocacion_y_cancelacion(entorno):
    cfg, lector = entorno
    lote.excluir(cfg, "A")
    lote.autorizar(cfg, "C", "CCC010101AAA", "clave-de-prueba")
    assert "clave-de-prueba" not in cfg.preferencias_path.read_text()
    assert lote.modo(lote.permisos(cfg), "C", "ABC010101AAA") == "Revisar RFC"
    assert len(lote.ejecutar(cfg)) == 2
    assert [c.kwargs["fiel"] for c in lector.call_args_list] == ["B", "C"]
    lote.excluir(cfg, "C")
    cancelar = Event()
    assert not lote.ejecutar(cfg, cancelar, lambda _: cancelar.set())
    assert lector.call_count == 2
    assert estado_local.cargar()["sat_autorizados"] == ["A", "B", "D"]


def test_llavero_inaccesible_no_abre_navegador(entorno, monkeypatch):
    cfg, lector = entorno
    monkeypatch.setattr(lote.llavero, "clave_local", Mock(side_effect=RuntimeError("detalle confidencial")))
    assert lote.ejecutar(cfg) == [(True, False), (True, False)]
    lector.assert_not_called()
    with Catalogo(cfg.db_path) as cat:
        assert "llavero" in buzon.resumen_eventos(cat.conn)[("A", "AAA010101AAA")][1]
        assert not buzon.alertas(cat.conn)


def test_panel_masivo_y_persistencia(entorno, monkeypatch):
    import time
    import tkinter
    from types import SimpleNamespace
    from conxml.ui import pantalla_buzon as ui
    cfg, lector = entorno
    lector.side_effect = [(1, 0), (0, 2)]
    try:
        raiz = ui.ctk.CTk()
    except tkinter.TclError as exc:
        pytest.skip(str(exc))
    try:
        raiz.geometry("980x680")
        app = SimpleNamespace(db_path=cfg.db_path, control_fiscal=None, avisos_fiscales={},
                              actualizar_avisos_fiscales=Mock())
        vista = ui.PantallaBuzon(raiz, app)
        vista.pack(fill="both", expand=True)
        vista.al_mostrar()
        raiz.update()
        assert vista.autorizados == 2
        assert len(vista.tabla.get_children()) == 3
        monkeypatch.setattr(ui.messagebox, "askokcancel", lambda *a, **k: True)
        vista.btn_lote.invoke()
        fin = time.monotonic() + 8
        while vista.lote_activo and time.monotonic() < fin:
            raiz.update()
            time.sleep(.02)
        assert not vista.lote_activo
        assert app.avisos_fiscales["buzon"] == 2
        vista.filtro.set("Con alertas")
        vista.refrescar()
        raiz.update()
        assert len(vista.tabla.get_children()) == 2
        assert vista.tabla.winfo_height() > 110
        vista.btn_alertas.invoke()
        raiz.update()
        with Catalogo(cfg.db_path) as cat:
            assert len(buzon.alertas(cat.conn)) == 2
            assert buzon.historial(cat.conn, "A", "AAA010101AAA")[0][1] == "Masiva"
    finally:
        raiz.destroy()


@pytest.mark.parametrize("destino", [
    "https://wwwmat.sat.gob.mx/iniciar-expediente/mis-comunicados/?id=15",
    "https://agr.siat.sat.gob.mx/acuse.pdf",
    "https://example.org/documento",
    lote.portal_buzon.MARCO_N + "?showMessages=true",
])
def test_bloqueo_de_detalles(destino):
    ruta = Mock()
    ruta.request.url = destino
    ruta.request.method = "GET"
    ruta.request.is_navigation_request.return_value = True
    lote.portal_buzon.solo_listados(ruta)
    ruta.abort.assert_called_once()
    ruta.fallback.assert_not_called()


def test_ejecutor_del_sistema_tras_hora_y_desactivacion(entorno, monkeypatch):
    import sys
    from conxml.sat import periodicas
    cfg, lector = entorno
    hoy = datetime(2026, 12, 20, 9)
    lote.programar(cfg, "08:00", hoy)
    assert not lote.ejecutar_diario(cfg, hoy)
    dia = hoy + timedelta(days=1)
    monkeypatch.setattr(lote, "datetime", Mock(now=lambda: dia))
    monkeypatch.setattr(periodicas, "ejecutar_pendientes", Mock())
    monkeypatch.setattr("conxml.licensing_client.get_client", lambda: Mock(required=False))
    monkeypatch.setattr(sys, "argv", ["periodicas", "--datos", str(cfg.base)])
    assert periodicas.main() == 0
    assert lector.call_count == 2
    assert periodicas.main() == 0
    assert lector.call_count == 2
    with Catalogo(cfg.db_path) as cat:
        assert buzon.historial(cat.conn, "A", "AAA010101AAA")[0][1] == "Diaria"


def test_cambio_de_horario_durante_lote(entorno):
    cfg, lector = entorno
    hora = datetime(2026, 12, 20, 8)
    lote.programar(cfg, "08:00", hora)

    def consultar(*args, **kwargs):
        lote.programar(cfg, "")
        return 1, 2

    lector.side_effect = consultar
    assert len(lote.ejecutar_diario(cfg, hora)) == 1
    assert lector.call_count == 1


def test_menu_y_aviso_programado(entorno, monkeypatch):
    import tkinter
    import customtkinter as ctk
    from conxml.ui.app import ConXmlApp
    cfg, _ = entorno
    monkeypatch.setattr("conxml.ui.actualizaciones.Actualizaciones.check", lambda *_: None)
    monkeypatch.setattr("conxml.licensing_client.get_client", lambda: Mock(required=False))
    try:
        raiz = ctk.CTk()
    except tkinter.TclError as exc:
        pytest.skip(str(exc))
    try:
        app = ConXmlApp(raiz, cliente_actual="A")
        raiz.geometry("1100x700")
        raiz.update()
        with Catalogo(cfg.db_path) as cat:
            buzon.registrar(cat.conn, "A", "AAA010101AAA", 1, 0, origen="Diaria")
        if app._grupos["servicios"]["abierto"]:
            app._alternar_grupo("servicios")
        app.control_fiscal.actualizar_buzon()
        app.actualizar_avisos_fiscales()
        assert "(1)" in app._grupos["servicios"]["boton"].cget("text")
        app._alternar_grupo("servicios")
        app._botones["buzon"].invoke()
        raiz.update()
        panel = app._pantalla_actual
        assert panel.btn_lote.winfo_viewable()
        assert panel.btn_hora.winfo_viewable()
        assert panel.tabla.winfo_height() > 90
        assert "Alerta" in panel.actividad.cget("text")
        assert len(panel.tabla.get_children()) == 3
        with Catalogo(cfg.db_path) as cat:
            buzon.reconocer(cat.conn, [buzon.alertas(cat.conn)[0][0]])
        app.control_fiscal.actualizar_buzon()
        assert "Alerta" not in panel.actividad.cget("text")
    finally:
        raiz.destroy()
