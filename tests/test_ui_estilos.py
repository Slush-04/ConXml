"""Pruebas de los estados visuales compartidos, sin datos ni consultas al SAT."""
import tkinter as tk

import customtkinter as ctk
import pytest

from conxml.ui import theme as th
from conxml.ui.iconos import icono
from conxml.ui.widgets import BotonPrimario, BotonSecundario


@pytest.fixture
def ventana():
    th.configurar_ctk()
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla disponible")
    errores = []
    raiz.report_callback_exception = lambda *args: errores.append(args)
    th.configurar_tablas(raiz)
    try:
        yield raiz
    finally:
        raiz.destroy()
    assert not errores


@pytest.mark.parametrize("clase", [BotonPrimario, BotonSecundario])
def test_transicion_respeta_estado_comando_y_tamano(ventana, clase):
    clics = []
    boton = clase(ventana, "Probar", lambda: clics.append(1))
    boton.pack()
    ventana.update()
    tamano = boton.winfo_width(), boton.winfo_height()
    normal = boton.cget("fg_color")
    boton.event_generate("<Enter>")
    pendiente = boton._transicion
    assert pendiente
    boton.configure(state="disabled")
    assert pendiente not in ventana.tk.call("after", "info")
    assert boton.cget("fg_color") != normal
    boton.invoke()
    assert not clics
    boton.configure(state="normal")
    assert boton.cget("fg_color") == normal
    boton.invoke()
    assert clics == [1]
    assert tamano == (boton.winfo_width(), boton.winfo_height())
    boton.event_generate("<Enter>")
    pendiente = boton._transicion
    boton.destroy()
    assert pendiente not in ventana.tk.call("after", "info")


@pytest.mark.parametrize("clase", [ctk.CTkEntry, ctk.CTkComboBox])
def test_foco_solo_modifica_el_contorno(ventana, clase):
    campo = clase(ventana)
    campo.pack()
    ventana.update()
    entrada = next(h for h in campo.winfo_children() if isinstance(h, tk.Entry))
    entrada.event_generate("<FocusIn>")
    assert campo.cget("border_color") == th.BORDE_FOCUS
    campo.configure(border_color=th.ROJO)
    entrada.event_generate("<FocusOut>")
    assert campo.cget("border_color") == th.ROJO


def test_cada_modulo_tiene_icono_propio():
    from conxml.ui.app import TEXTO_NAV_COMPLETO

    imagenes = [icono(clave, th.SIDEBAR_TEXTO).cget("light_image") for clave in TEXTO_NAV_COMPLETO]
    assert all(imagen.getbbox() for imagen in imagenes)
    assert len({imagen.tobytes() for imagen in imagenes}) == len(imagenes)
