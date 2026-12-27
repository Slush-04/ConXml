import time
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock

import customtkinter as ctk
import pytest

from conxml.reportes import Reporte
from conxml.ui.app import ConXmlApp
from conxml.ui.reportes import FormularioReporte


def test_ocultar_revisar_editar_y_cancelar_sin_enviar(monkeypatch):
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip('Se necesita escritorio')
    try:
        envio = Mock()
        monkeypatch.setattr(Reporte, 'enviar', envio)
        form = FormularioReporte(root)
        form.geometry('500x460')
        form.texto.insert('1.0', 'Ejemplo SA con XAXX010101000')
        form.ocultar.invoke()
        assert 'Selecciona' in form.aviso.cget('text')
        form.texto.tag_add('sel', '1.0', '1.10')
        form.ocultar.invoke()
        assert form.texto.get('1.0', 'end-1c') == '[oculto] con XAXX010101000'
        form.accion.invoke()
        root.update()
        assert form.borrador.descripcion == '[oculto] con [RFC]'
        assert form.texto.get('1.0', 'end-1c') == form.borrador.descripcion
        assert form.texto.cget('state') == 'disabled'
        assert len(form.texto.tag_ranges('oculto')) == 4
        assert '2 datos ocultos' in form.etiqueta.cget('text')
        assert not form.ocultar.winfo_ismapped()
        assert form.accion.winfo_y() + form.accion.winfo_height() <= form.winfo_height()
        form.volver.invoke()
        assert form.borrador is None
        assert form.texto.get('1.0', 'end-1c') == '[oculto] con [RFC]'
        form.texto.insert('end', ' y prueba@example.test')
        form.accion.invoke()
        assert form.borrador.descripcion == '[oculto] con [RFC] y [correo]'
        form.cerrar()
        envio.assert_not_called()
    finally:
        root.destroy()


def test_formulario_edicion_cancelacion_y_reintento(monkeypatch):
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip('Se necesita escritorio')
    try:
        envio = Mock(side_effect=[OSError('fallo simulado'), 123])
        monkeypatch.setattr(Reporte, 'enviar', envio)
        root.update()
        ConXmlApp.mostrar_ayuda(SimpleNamespace(master=root))
        root.update()
        ayuda = next(w for w in root.winfo_children() if isinstance(w, ctk.CTkToplevel))
        boton = next(w for frame in ayuda.winfo_children() for w in frame.winfo_children()
                     if isinstance(w, ctk.CTkButton) and w.cget('text') == 'Reportar un problema')
        # En Windows CTkToplevel termina de mostrarse en eventos posteriores.
        limite = time.monotonic() + 4
        while not boton.winfo_ismapped() and time.monotonic() < limite:
            root.update()
            time.sleep(.01)
        assert boton.winfo_ismapped()
        boton.invoke()
        form = next(w for w in root.winfo_children() if isinstance(w, FormularioReporte))
        form.texto.insert('1.0', 'Ejemplo')
        form.accion.invoke()
        form.volver.invoke()
        form.cerrar()
        envio.assert_not_called()
        form = FormularioReporte(root)
        form.texto.insert('1.0', 'Falta una fila')
        form.accion.invoke()
        form.volver.invoke()
        form.texto.insert('end', ' en Excel')
        form.accion.invoke()
        root.update()
        assert form.borrador.descripcion == 'Falta una fila en Excel'
        envio.assert_not_called()
        original = form.borrador
        for intento in (1, 2):
            form.accion.invoke()
            limite = time.monotonic() + 4
            while form.enviando and time.monotonic() < limite:
                root.update()
                time.sleep(.01)
            assert not form.enviando and envio.call_count == intento
            if intento == 1:
                assert form.borrador is original
                assert form.accion.cget('text') == 'Reintentar'
        assert '123' in form.titulo.cget('text')
    finally:
        root.destroy()
