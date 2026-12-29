"""Gestos de Tk 9 sobre páginas, sin desplazar a la vez las tablas interiores."""
import tkinter as tk
from types import SimpleNamespace

import customtkinter as ctk
import pytest

from conxml.ui.scroll import PaginaDesplazable
from conxml.ui.tabla_visor import TablaVisor


@pytest.fixture
def raiz():
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip('Sin display')
    if not root.tk.call('info', 'commands', 'tk::PreciseScrollDeltas'):
        root.destroy()
        pytest.skip('Tk anterior al soporte de TouchpadScroll')
    root.geometry('700x420')
    yield root
    root.destroy()


def delta(x=0, y=0):
    return (x << 16) | (y & 0xffff)


def test_configuracion_responde_al_trackpad_sobre_sus_controles(raiz, tmp_path, monkeypatch):
    from conxml.ui.pantalla_ajustes import PantallaAjustes
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path))
    pantalla = PantallaAjustes(raiz, SimpleNamespace(detalles_visibles=False))
    pantalla.pack(fill='both', expand=True)
    pantalla.mostrar_seccion('almacenamiento')
    raiz.geometry('700x340')
    raiz.update()
    canvas = pantalla._contenedor._parent_canvas
    assert canvas.yview()[1] < 1
    pantalla.lbl_db_path.event_generate('<TouchpadScroll>', delta=delta(y=-96))
    raiz.update()
    assert canvas.yview()[0] > 0
    pantalla.lbl_db_path.event_generate('<TouchpadScroll>', delta=delta(y=96))
    raiz.update()
    assert canvas.yview()[0] == 0
    pantalla.lbl_db_path.event_generate('<TouchpadScroll>', delta=delta(x=-96))
    raiz.update()
    assert canvas.yview()[0] == 0


def test_trackpad_en_tabla_no_mueve_pagina(raiz):
    pagina = PaginaDesplazable(raiz)
    pagina.pack(fill='both', expand=True)
    tabla = TablaVisor(pagina, ['dato'])
    tabla.configure(height=180)
    tabla.grid_propagate(False)
    tabla.pack(fill='x')
    ctk.CTkFrame(pagina, height=1200).pack(fill='x')
    for i in range(150):
        tabla.insert('', 'end', values=(i,))
    raiz.update()
    assert pagina._parent_canvas.yview()[1] < 1
    tabla.sheet.MT.event_generate('<TouchpadScroll>', delta=delta(y=-96))
    raiz.update()
    assert tabla.sheet.MT.yview()[0] > 0
    assert pagina._parent_canvas.yview()[0] == 0


def test_movimientos_pequenos_del_trackpad_se_acumulan(raiz):
    pagina = PaginaDesplazable(raiz)
    pagina.pack(fill='both', expand=True)
    etiqueta = ctk.CTkLabel(pagina, text='Contenido de la página')
    etiqueta.pack()
    ctk.CTkFrame(pagina, height=1200).pack(fill='x')
    raiz.update()
    incremento = int(float(pagina._parent_canvas.cget('yscrollincrement'))) or 1
    for _ in range(incremento - 1):
        etiqueta.event_generate('<TouchpadScroll>', delta=delta(y=-1))
        raiz.update()
        assert pagina._parent_canvas.yview()[0] == 0
    etiqueta.event_generate('<TouchpadScroll>', delta=delta(y=-1))
    raiz.update()
    assert pagina._parent_canvas.yview()[0] > 0


def test_barra_solo_aparece_cuando_el_contenido_no_cabe(raiz):
    pagina = PaginaDesplazable(raiz)
    pagina.pack(fill='both', expand=True)
    ctk.CTkLabel(pagina, text='Contenido breve').pack()
    raiz.update()
    barra = pagina._barra_scroll
    assert barra._visible is False
    assert barra.find_all() == ()
    ctk.CTkFrame(pagina, height=1200).pack(fill='x')
    raiz.update()
    assert barra._visible is True
    assert len(barra.find_all()) == 1


def test_destruir_pagina_retira_solo_su_binding(raiz):
    primera = PaginaDesplazable(raiz)
    segunda = PaginaDesplazable(raiz)
    primera_id = primera._binding_touchpad[1]
    segunda_id = segunda._binding_touchpad[1]
    primera.destroy()
    bindings = raiz.bind('<TouchpadScroll>')
    assert primera_id not in bindings
    assert segunda_id in bindings
    segunda.destroy()
    assert segunda_id not in raiz.bind('<TouchpadScroll>')


@pytest.fixture
def tabla_amplia(raiz):
    tabla = TablaVisor(raiz, ['concepto', 'folio', 'total'])
    tabla.pack(fill='both', expand=True)
    tabla.column('concepto', width=821)
    tabla.tag_configure('aviso', background='#FFF0CC')
    for i in range(151):
        tabla.insert('', 'end', iid=str(i), values=('Documento', i, 1000),
                     tags=('aviso',) if not i else ())
    raiz.update()
    return tabla


def test_gestos_precisos_diagonales_y_limites(tabla_amplia):
    tabla = tabla_amplia
    mt = tabla.sheet.MT
    tabla.selection_set('1')
    tabla.update()
    for i in range(1, 7):
        mt.event_generate('<TouchpadScroll>', delta=delta(-3, -2))
        tabla.update()
        assert mt.canvasx(0) == mt.CH.canvasx(0) == 3 * i
        assert mt.canvasy(0) == 2 * i
    mt.CH.event_generate('<TouchpadScroll>', delta=delta(-30000, -30000))
    tabla.update()
    assert mt.xview()[1] == mt.yview()[1] == 1
    assert mt.CH.canvasx(0) == mt.canvasx(0)
    mt.event_generate('<TouchpadScroll>', delta=delta(30000, 30000))
    tabla.update()
    assert mt.canvasx(0) == mt.CH.canvasx(0) == mt.canvasy(0) == 0
    assert tabla.selection() == ('1',)
    assert tabla.sheet.get_cell_data(0, 2, get_displayed=True) == '$1,000.00'
    assert any(mt.itemcget(i, 'fill') == '#FFF0CC' for i in mt.disp_high)


def test_rafaga_de_gestos_redibuja_una_vez(tabla_amplia, monkeypatch):
    tabla = tabla_amplia
    mt = tabla.sheet.MT
    dibujar = mt.main_table_redraw_grid_and_text
    llamadas = []

    def registrar(*args, **kw):
        llamadas.append(kw)
        return dibujar(*args, **kw)

    monkeypatch.setattr(mt, 'main_table_redraw_grid_and_text', registrar)
    for _ in range(20):
        mt.event_generate('<TouchpadScroll>', delta=delta(-2, -1))
    tabla.update()
    assert (mt.canvasx(0), mt.canvasy(0)) == (40, 20)
    assert len([k for k in llamadas if k.get('set_scrollregion') is False]) == 1


def test_rueda_suave_cambio_de_sentido_y_pagina(tabla_amplia, monkeypatch):
    from conxml.ui import tabla_visor

    tabla = tabla_amplia
    mt = tabla.sheet.MT
    reloj = [1.]
    monkeypatch.setattr(tabla_visor, 'monotonic', lambda: reloj[0])
    mt.event_generate('<MouseWheel>', delta=-120)
    mt.event_generate('<Shift-MouseWheel>', delta=-120)
    tabla.update()
    assert 0 < mt.canvasy(0) < 2 * tabla.ALTO_FILA
    assert 0 < mt.canvasx(0) < 3 * tabla.ALTO_FILA
    antes = mt.canvasy(0)
    mt.event_generate('<MouseWheel>', delta=120)
    reloj[0] += 1
    tabla.after_cancel(tabla._desplazamiento_pendiente)
    tabla._aplicar_desplazamiento()
    assert mt.canvasy(0) < antes
    assert mt.canvasx(0) == mt.CH.canvasx(0) == 3 * tabla.ALTO_FILA
    mt.event_generate('<MouseWheel>', delta=-120)
    tabla.cambiar_pagina(1)
    tabla.update()
    assert tabla._desplazamiento_pendiente is None
    assert mt.canvasy(0) == 0
