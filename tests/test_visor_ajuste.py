"""Ajuste inicial, redimensionado y reapertura del visor sin datos reales ni red."""
import tkinter as tk

import customtkinter as ctk
import pytest
from reportlab.pdfgen.canvas import Canvas

from conxml.ui.visor_pdf import VisorPDF


@pytest.fixture
def ventana():
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip('sin display disponible')
    errores = []
    root.report_callback_exception = lambda *args: errores.append(args)
    root.geometry('1050x800')
    root.update_idletasks()
    yield root
    root.destroy()
    assert not errores


def documento(tmp_path, nombre='visor.pdf'):
    ruta = tmp_path / nombre
    c = Canvas(str(ruta), pagesize=(648, 792))
    c.drawString(30, 740, 'Factura de prueba vertical')
    c.showPage()
    c.setPageSize((792, 400))
    c.drawString(30, 350, 'Página horizontal de prueba')
    c.save()
    return ruta


def resolver(root):
    root.after(250, root.quit)
    root.mainloop()


def comprobar_ajuste(visor):
    assert visor._foto.width() + 16 <= visor.canvas.winfo_width()
    assert visor._foto.height() + 16 <= visor.canvas.winfo_height()


def test_visor_abre_ajustado_y_se_adapta_a_cada_pagina(ventana, tmp_path):
    visor = VisorPDF(ventana, documento(tmp_path))
    resolver(ventana)
    assert visor._modo_ajuste == 'pagina'
    comprobar_ajuste(visor)
    visor.geometry('700x500')
    resolver(ventana)
    comprobar_ajuste(visor)
    visor._mover(1)
    ventana.update_idletasks()
    comprobar_ajuste(visor)
    visor._cerrar()


def test_zoom_manual_y_reapertura_siempre_ajustada(ventana, tmp_path):
    visor = VisorPDF(ventana, documento(tmp_path))
    resolver(ventana)
    antes = visor._foto.width()
    visor._cambiar_zoom(.5)
    assert visor._modo_ajuste == 'manual'
    assert visor._foto.width() > antes
    visor._ajustar_ancho()
    assert visor._modo_ajuste == 'ancho'
    assert visor._zoom == 1
    visor._ajustar_pagina()
    comprobar_ajuste(visor)
    visor._cambiar_zoom(1)
    visor._cerrar()
    nuevo = VisorPDF(ventana, documento(tmp_path, 'otro.pdf'))
    resolver(ventana)
    assert nuevo._zoom == 1
    assert nuevo._modo_ajuste == 'pagina'
    comprobar_ajuste(nuevo)
    nuevo._cerrar()
