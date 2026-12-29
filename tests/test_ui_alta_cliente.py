"""Altas locales en el selector con el diálogo de archivos simulado."""
from pathlib import Path
import tkinter as tk
from unittest.mock import Mock

import customtkinter as ctk
import pytest

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat.boveda_firma import archivos_guardados, carpeta_firmas
from conxml.ui import pantalla_clientes as ui


@pytest.fixture
def alta(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path / "datos"))
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        errores = []
        raiz.report_callback_exception = lambda *exc: errores.append(exc)
        raiz.geometry("920x520")
        pantalla = ui.PantallaClientes(raiz)
        pantalla.pack(fill="both", expand=True)
        pantalla.al_mostrar()
        raiz.update()
        pantalla._clave.insert(0, "NORTE")
        pantalla._nombre.insert(0, "Estudio Norte")
        pantalla._rfc.insert(0, "ABC010101AA1")
        mensajes = Mock()
        monkeypatch.setattr(ui, "messagebox", mensajes)
        yield pantalla, mensajes
        assert not errores
        mensajes.showerror.assert_not_called()
    finally:
        raiz.destroy()


def test_alta_sin_firma_y_cancelacion(alta, tmp_path, monkeypatch):
    pantalla, mensajes = alta
    archivos = (str(tmp_path / "firma.key"), str(tmp_path / "firma.cer"))
    elegir = Mock(side_effect=[archivos, (), archivos])
    monkeypatch.setattr(ui.filedialog, "askopenfilenames", elegir)
    firma = pantalla._firma
    firma.seleccionar()
    firma._alternar(".cer")
    firma._alternar(".cer")  # Cancela el diálogo y conserva la llave.
    assert firma.archivos == {".key": Path(archivos[0])}
    firma._alternar(".key")
    pantalla._btn_guardar.invoke()
    pantalla.update()
    assert pantalla._seleccion() == "NORTE"
    assert not mensajes.mock_calls
    assert not archivos_guardados(Config(), "NORTE")
    pantalla._nuevo()
    firma.seleccionar()
    pantalla._cerrar_formulario()
    assert not firma.archivos
    pantalla._editar()
    pantalla.update()
    assert not firma.winfo_ismapped()
    assert pantalla._nombre.get() == "Estudio Norte"


def test_advertencia_reintento_y_alta_sin_copias(alta, tmp_path, monkeypatch):
    pantalla, mensajes = alta
    archivo = tmp_path / "ejemplo.cer"
    archivo.write_bytes(b"prueba")
    monkeypatch.setattr(ui.filedialog, "askopenfilenames", lambda **kw: (str(archivo),))
    pantalla._firma.seleccionar()
    mensajes.askyesno.side_effect = [False, True]
    pantalla._guardar()
    assert "Falta la llave" in mensajes.askyesno.call_args.args[1]
    assert pantalla._nombre.get() == "Estudio Norte"
    assert pantalla._firma.archivos == {".cer": archivo}
    with Catalogo(Config().db_path) as db:
        assert db.obtener_cliente("NORTE") is None
    pantalla._guardar()
    assert pantalla._seleccion() == "NORTE"
    assert not pantalla._firma.archivos
    assert not list(carpeta_firmas(Config(), "NORTE").glob("*.cer"))
    assert archivo.read_bytes() == b"prueba"


def test_formulario_visible_al_redimensionar(alta, monkeypatch):
    pantalla, _ = alta
    raiz = pantalla.winfo_toplevel()
    for ancho, alto, lateral in [(920, 520, True), (640, 460, False), (920, 520, True)]:
        raiz.geometry(f"{ancho}x{alto}")
        raiz.update()
        assert bool(pantalla._card_lista.winfo_ismapped()) == lateral
        for control in [pantalla._firma, pantalla._btn_guardar, pantalla._btn_volver]:
            assert control.winfo_ismapped()
            assert control.winfo_rooty() + control.winfo_height() <= raiz.winfo_rooty() + raiz.winfo_height()
        assert pantalla._nombre.get() == "Estudio Norte"
