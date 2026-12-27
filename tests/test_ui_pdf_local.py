from pathlib import Path
import tkinter as tk
import time
import zipfile

import customtkinter as ctk
import pytest

from conxml import estado_local
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.ui.app import ConXmlApp
from conxml.ui.visor_pdf import VisorPDF
from conxml.export.pdf import generar_pdf

FIXTURES = Path(__file__).parent / 'fixtures'


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path))
    with Catalogo(tmp_path / 'catalogo.db') as cat:
        cat.crear_cliente('C1', 'Cliente de prueba', 'EKU9003173C9')
        resultado = importar_carpeta(cat, FIXTURES, 'C1')
        cat.guardar_seleccion_boveda('C1', resultado.uuids)
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(f"La prueba visual requiere Tcl/Tk disponible en el sistema: {exc}")
    ventana = ConXmlApp(root, cliente_actual='C1')
    # Mapear también la ventana nativa antes de comprobar su presentación.
    root.update()
    for clave in ('admin40', 'pagos', 'nomina'):
        ventana._crear_pantalla(clave)
    yield ventana
    try:
        root.destroy()
    except tk.TclError:
        pass


def test_pdf_lote_respeta_vista_y_seleccion(app, tmp_path, monkeypatch):
    app.navegar('admin40')
    pantalla = app._pantallas['admin40']
    pantalla._filtros['uuid'].insert(0, '426614174000')
    pantalla._aplicar_filtros()
    limite = time.monotonic() + 5
    while (pantalla._tabla_trabajos or pantalla._lote_presentacion is not None) and time.monotonic() < limite:
        app.master.update()
        time.sleep(.01)
    items = pantalla._tabla.get_children()
    assert len(items) == 1
    pantalla._tabla.selection_set(items[0])
    seleccion = pantalla._documentos_pdf()
    assert len(seleccion) == 1
    assert seleccion[0]['uuid'].endswith('426614174000')
    assert pantalla._documentos_pdf(todos=True) == seleccion
    destino = tmp_path / 'filtrado.zip'
    monkeypatch.setattr('conxml.ui.pantalla_admin.filedialog.asksaveasfilename', lambda **kw: str(destino))
    monkeypatch.setattr(app, 'ejecutar', lambda fn, callback, texto: callback(fn()))
    pantalla._pdf_vista()
    with zipfile.ZipFile(destino) as z:
        assert z.namelist() == ['123E4567-E89B-12D3-A456-426614174000.pdf']


def test_sesion_recupera_cliente_pantalla_filtros_y_opciones(app, tmp_path):
    app.navegar('admin40')
    app._pantallas['admin40']._filtros['rfc'].insert(0, 'EKU')
    assert not app._pantallas['ajustes'].limpiar_al_leer.get()
    app.guardar_sesion()
    datos = estado_local.cargar()
    assert datos['sesion']['pantalla'] == 'admin40'
    assert datos['sesion']['cliente'] == 'C1'
    app.recargar_datos_locales()
    nueva = app.master._conxml_app
    assert nueva.cliente_actual == 'C1'
    assert nueva._clave_pantalla == 'admin40'
    assert nueva._pantallas['admin40']._filtros['rfc'].get() == 'EKU'


def test_vista_previa_local_pagina_y_guarda(app, tmp_path, monkeypatch):
    from pypdf import PdfWriter

    # La paginación de la prueba no debe depender del espacio que ocupe un CFDI.
    ruta = tmp_path / 'vista.pdf'
    with PdfWriter() as lote:
        for nombre in ('pago_rep_multiple', 'ingreso_iva'):
            lote.append(generar_pdf(FIXTURES / f'{nombre}.xml', tmp_path / f'{nombre}.pdf'))
        lote.write(ruta)
    visor = VisorPDF(app, ruta)
    app.master.update_idletasks()
    assert len(visor.doc) > 1
    ancho_original = visor.imagen.winfo_reqwidth()
    visor._cambiar_zoom(2.0)
    assert visor.imagen.winfo_reqwidth() > ancho_original
    assert float(visor.canvas.cget('scrollregion').split()[2]) > visor.canvas.winfo_width()
    visor._ajustar_ancho()
    assert visor._zoom == 1.0
    visor._mover(1)
    assert visor.pagina == 1
    destino = tmp_path / 'guardado.pdf'
    monkeypatch.setattr('conxml.ui.visor_pdf.filedialog.asksaveasfilename', lambda **kw: str(destino))
    visor._guardar()
    assert destino.read_bytes() == ruta.read_bytes()
    visor._cerrar()
    assert destino.is_file()
    assert not ruta.exists()


def test_cierre_espera_respaldo_y_guarda_sesion(app, tmp_path, monkeypatch):
    from conxml.cifrado_respaldo import abrir_zip, modo_respaldo, keyring
    almacen = {}
    monkeypatch.setattr(keyring, 'get_password', lambda s, u: almacen.get((s, u)))
    monkeypatch.setattr(keyring, 'set_password', lambda s, u, v: almacen.update({(s, u): v}))
    app.navegar('nomina')
    app.master.after(50, app._al_cerrar)
    timeout = app.master.after(30000, app.master.quit)
    try:
        # CTk.mainloop() consulta wm_state después de regresar; el cierre
        # normal destruye la ventana y en Windows puede provocar TclError.
        tk.Tk.mainloop(app.master)
    finally:
        try:
            app.master.after_cancel(timeout)
        except tk.TclError:
            pass
    assert not list((tmp_path / 'respaldos').glob('*.zip'))
    respaldos = list((tmp_path / 'respaldos').glob('auto_*.cxbackup'))
    assert len(respaldos) == 1
    assert modo_respaldo(respaldos[0]) == b'A'
    assert not zipfile.is_zipfile(respaldos[0])
    with abrir_zip(respaldos[0], None) as plano, zipfile.ZipFile(plano) as z:
        assert 'catalogo.db' in z.namelist()
        assert 'preferencias.json' in z.namelist()
    assert estado_local.cargar(tmp_path / 'preferencias.json')['sesion']['pantalla'] == 'nomina'


def test_visor_renderizado_alternativo_y_limpieza(app, tmp_path):
    ruta = generar_pdf(FIXTURES / 'ingreso_iva.xml', tmp_path / 'alternativo.pdf')
    visor = VisorPDF(app, ruta)
    temporal = Path(visor._temporales.name)
    visor._mostrar()
    ancho = visor._foto.width()
    visor._cambiar_zoom(.5)
    assert visor._foto.width() > ancho
    assert visor._foto.height() > 0
    visor._cerrar()
    assert not temporal.exists()
    assert not ruta.exists()
