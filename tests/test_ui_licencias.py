import queue
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from conxml.ui.licencias import LicenseView
from conxml.licencias import LicenseError
from conxml import licensing_client
from conxml.cli import main


def _esperar_respuesta(view):
    # El resultado de la validación solo se refleja al procesar los eventos de Tk.
    limite = time.monotonic() + 5
    while view.busy and time.monotonic() < limite:
        view.root.update()
        time.sleep(.01)
    assert not view.busy


@pytest.mark.parametrize('busy,dialog,show', [(True, False, False), (False, True, False), (False, False, True)])
def test_gate_respects_operation_and_existing_dialog(busy, dialog, show):
    view = LicenseView.__new__(LicenseView)
    view.root = Mock()
    view.root._conxml_app = SimpleNamespace(_ocupada=busy)
    view.root.grab_current.return_value = object() if dialog else None
    view.client = Mock()
    view.client.allowed.return_value = False
    view.window = None
    view.busy = False
    view.client.pending_notice.return_value = None
    view.events = queue.Queue()
    view.show = Mock()
    view.poll()
    assert view.show.called == show


def test_cli_gate_precedes_any_catalog_write(monkeypatch, tmp_path):
    def deny():
        raise LicenseError('Activación pendiente')
    monkeypatch.setattr(licensing_client, 'require_access', deny)
    destination = tmp_path / 'catalogo.db'
    with pytest.raises(SystemExit) as exc:
        main(['import', str(tmp_path), 'TEST', '--db', str(destination)])
    assert exc.value.code == 2
    assert not destination.exists()


def test_activation_dialog_opens_and_continues_only_after_validation(monkeypatch):
    import tkinter as tk
    import conxml.ui.licencias as ui
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('sin display')
    client = Mock()
    client.sync.return_value = None
    client.pending_notice.return_value = None
    client.error = 'Activación pendiente'
    client.allowed.return_value = False
    monkeypatch.setattr(ui, 'get_client', lambda: client)
    ready = Mock()
    try:
        view = ui.LicenseView(root, ready)
        root.update_idletasks()
        assert view.window is not None
        ready.assert_not_called()
        view.code.insert(0, 'a' * 43)
        view.submit()
        _esperar_respuesta(view)
        assert view.code.get() == ''
        client.sync.assert_called_once_with('a' * 43)
        ready.assert_not_called()
        client.allowed.return_value = True
        view.poll()
        assert view.window is None
        ready.assert_called_once()
        view.poll()
        ready.assert_called_once()
    finally:
        root.destroy()


@pytest.mark.parametrize("area,escala", [
    ((0, 0, 1280, 800), 1), ((0, 0, 530, 460), 1),
    ((0, 0, 1366, 768), 1.25), ((0, 0, 1366, 768), 1.5),
    ((0, 0, 1280, 720), 1.75), ((0, 0, 1024, 768), 2),
])
def test_aviso_de_tres_frases_y_controles_de_activacion(monkeypatch, area, escala):
    import tkinter as tk
    import customtkinter as ctk
    from conxml.ui import licencias as ui

    monkeypatch.setattr(ctk.ScalingTracker, "widget_scaling", escala)
    monkeypatch.setattr(ctk.ScalingTracker, "window_scaling", escala)
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        if "display" in str(exc):
            pytest.skip("sin pantalla")
        raise
    root.withdraw()
    client = Mock(required=True, error="Activación pendiente. Introduce tu código de licencia.")
    client.pending_notice.return_value = None
    client.allowed.return_value = False
    monkeypatch.setattr(ui, "get_client", lambda: client)
    monkeypatch.setattr(ui.resp, "area_util", lambda _: area)

    def controles(widget):
        for hijo in widget.winfo_children():
            if isinstance(hijo, (ctk.CTkLabel, ctk.CTkButton, ctk.CTkEntry)):
                yield hijo
            else:
                yield from controles(hijo)

    try:
        ready = Mock()
        view = LicenseView(root, ready)
        root.update()
        ventana = view.window
        assert ventana.winfo_viewable() and not root.winfo_viewable()
        assert ventana.title() == "ConXml — Licencia de ConXml"
        assert ventana.cget("fg_color") == "#FFFFFF"
        assert root.grab_current() is ventana
        assert ventana.winfo_width() <= area[2] and ventana.winfo_height() <= area[3]
        assert view.code.cget("show") == "•"
        assert ventana.focus_lastfor().master is view.code
        assert ventana.wm_resizable() == (0, 0)
        visibles = [w for w in controles(ventana) if w.winfo_ismapped()]
        etiquetas = [w for w in visibles if isinstance(w, ctk.CTkLabel)]
        assert any(w.cget("image") is not None for w in etiquetas)
        assert [w.cget("text") for w in etiquetas if w.cget("text")] == [
            "Licencia de ConXml", "La activación requiere internet.",
            "Código de licencia", "(se guarda solo la credencial del equipo):",
            client.error,
            "Los XML, RFC y credenciales fiscales permanecen en tu equipo.",
            "Al vencer o bloquearse el acceso, tus archivos se conservan.",
        ]
        botones = [w for w in visibles if isinstance(w, ctk.CTkButton)]
        assert [w.cget("text") for w in botones] == [
            "Activar con este código", "Reintentar validación", "Cerrar ConXml"]
        assert view.code.winfo_rooty() < view.activate.winfo_rooty() < view.retry.winfo_rooty()
        assert view.retry.winfo_rootx() + view.retry.winfo_width() <= botones[-1].winfo_rootx()
        assert all(b.winfo_width() >= b.winfo_reqwidth() for b in botones)
        alto_inicial = view.status.winfo_height()
        client.error = ("La caché está dañada o hay una validación pendiente de guardar. "
                        "Conecta para validar la licencia.")
        view.poll()
        root.update()
        assert view.status.cget("text") == client.error
        assert view.status.winfo_height() > alto_inicial
        assert view.status.winfo_rooty() + view.status.winfo_height() <= view.activate.winfo_rooty()
        assert ventana.winfo_height() <= area[3]
        with monkeypatch.context() as m:
            cerrar = Mock()
            m.setattr(root, "destroy", cerrar)
            botones[-1].invoke()
            cerrar.assert_called_once()
        ready.assert_not_called()
    finally:
        root.destroy()


@pytest.mark.parametrize("origen", ["servicio", "hilo"])
def test_fallo_local_de_validacion_libera_botones_y_permite_recuperarse(monkeypatch, origen):
    import threading
    import tkinter as tk
    from conxml.ui import licencias as ui
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        if "display" in str(exc):
            pytest.skip("sin pantalla")
        raise
    root.withdraw()
    cliente = Mock(required=True, error="Activación pendiente")
    cliente.pending_notice.return_value = None
    cliente.allowed.return_value = False
    monkeypatch.setattr(ui, "get_client", lambda: cliente)
    listo = Mock()
    try:
        vista = LicenseView(root, listo)
        vista.code.insert(0, "dato de prueba")
        with monkeypatch.context() as m:
            if origen == "servicio":
                cliente.sync.side_effect = RuntimeError("dato de prueba")
            else:
                m.setattr(threading.Thread, "start", Mock(side_effect=RuntimeError("dato de prueba")))
            vista.activate.invoke()
            _esperar_respuesta(vista)
        assert vista.status.cget("text") == "No se pudo validar la licencia. Intenta nuevamente."
        assert vista.code.get() == ""
        assert vista.retry.cget("state") == vista.activate.cget("state") == "normal"
        listo.assert_not_called()
        cliente.sync.side_effect = lambda _: setattr(cliente.allowed, "return_value", True)
        vista.retry.invoke()
        _esperar_respuesta(vista)
        solicitudes = [("dato de prueba",), (None,)] if origen == "servicio" else [(None,)]
        assert [llamada.args for llamada in cliente.sync.call_args_list] == solicitudes
        listo.assert_called_once()
        assert vista.window is None
    finally:
        root.destroy()


def test_error_persiste_y_reintentar_no_reenvia_el_codigo(monkeypatch):
    import tkinter as tk
    from conxml.ui import licencias as ui
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sin pantalla")
    root.withdraw()
    client = Mock(required=True, error="Activación pendiente")
    client.pending_notice.return_value = None
    client.allowed.return_value = False
    error = "El código de licencia no tiene el formato esperado."
    client.sync.side_effect = [LicenseError(error), None]
    monkeypatch.setattr(ui, "get_client", lambda: client)
    ready = Mock()

    try:
        view = LicenseView(root, ready)
        view.code.insert(0, "ejemplo")
        view.activate.invoke()
        assert view.status.cget("text") == "Validando licencia…"
        assert view.code.cget("state") == "disabled"
        view.code.insert(0, "entrada durante la espera")
        assert view.code.get() == ""
        assert view.activate.cget("state") == view.retry.cget("state") == "disabled"
        _esperar_respuesta(view)
        view.poll()
        assert view.status.cget("text") == error
        assert view.code.cget("state") == "normal"
        assert view.activate.cget("state") == view.retry.cget("state") == "normal"
        assert view.window is not None
        ready.assert_not_called()
        view.code.insert(0, "no reenviar")
        view.retry.invoke()
        _esperar_respuesta(view)
        assert [llamada.args for llamada in client.sync.call_args_list] == [("ejemplo",), (None,)]
        assert view.code.get() == ""
        ready.assert_not_called()
    finally:
        root.destroy()


def test_cli_identifies_trial_edition_without_opening_keyring(monkeypatch, capsys):
    from conxml import distribucion
    monkeypatch.setattr(distribucion, 'MODE', 'trial')
    monkeypatch.setattr(licensing_client, 'get_client', Mock(side_effect=AssertionError('No abrir keyring para identificar la edición')))
    main(['licencia', 'edicion'])
    assert capsys.readouterr().out.strip() == 'trial'
