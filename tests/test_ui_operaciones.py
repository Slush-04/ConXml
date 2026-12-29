"""Actualización visible, operaciones identificables y carga externa en visores."""
from pathlib import Path
from types import SimpleNamespace
import threading
import time
import tkinter as tk

import customtkinter as ctk
import pytest

from conxml.catalog.db import Catalogo
from conxml.ui.app import ConXmlApp


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path))
    monkeypatch.setattr('conxml.ui.actualizaciones.Actualizaciones.check', lambda *a, **k: None)
    monkeypatch.setattr('conxml.licensing_client.get_client', lambda: SimpleNamespace(require=lambda: None))
    monkeypatch.setattr('conxml.ui.pantalla_boveda.messagebox.showwarning', lambda *a, **k: None)
    with Catalogo(tmp_path / 'catalogo.db') as cat:
        cat.crear_cliente('C1', 'Cliente prueba', 'EKU9003173C9')
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    ventana = ConXmlApp(root, cliente_actual='C1')
    root.geometry('1100x700')
    root.update()
    for clave in ('admin40', 'pagos', 'nomina'):
        ventana._crear_pantalla(clave)
    ventana._pantallas['boveda']._cliente_preparado = 'C1'
    esperar(ventana, lambda: not ventana._ocupada)
    yield ventana
    try:
        root.destroy()
    except tk.TclError:
        pass


def esperar(app, condicion):
    limite = time.monotonic() + 5
    while not condicion() and time.monotonic() < limite:
        app.master.update()
        time.sleep(.01)
    assert condicion()


def test_accesos_a_configuracion_y_bloqueo_de_acciones(app):
    ayuda, detalle = app._pantallas["resumen"]._ayudas[-1]
    ayuda.invoke()
    ir = next(hijo for hijo in detalle.winfo_children() if isinstance(hijo, ctk.CTkButton))
    assert ir.cget("text") == "Ir a respaldos"
    ir.invoke()
    app.master.update()
    ajustes = app._pantallas["ajustes"]
    assert app._clave_pantalla == "ajustes"
    assert ajustes._secciones["respaldos"].winfo_viewable()
    app.navegar("programacion_sat")
    app.master.update()
    sat = ajustes._periodicidad_sat
    assert sat.winfo_viewable()
    assert sat._btn_revocar.cget("state") == "disabled"
    assert app.ejecutar(lambda: None, lambda _: None, "Prueba de bloqueo")
    assert all(boton.cget("state") == "disabled" for boton in ajustes.botones)
    esperar(app, lambda: not app._ocupada)
    assert sat._btn_revocar.cget("state") == "disabled"
    assert sat._btn_autorizar.cget("state") == "normal"
    assert ajustes.btn_vaciar.cget("state") == "normal"


def test_actualizacion_solo_visible_con_nueva_version(app, monkeypatch):
    app.master.update()
    boton = app.actualizaciones.button
    assert not hasattr(app, "_lbl_db_ruta")
    assert app._lbl_cliente.cget("text") == "Cliente prueba"
    control = app.actualizaciones
    assert not boton.winfo_viewable() and control.animacion is None
    control.queue.put((SimpleNamespace(version="9.0.1", size=1024), None, False))
    esperar(app, boton.winfo_viewable)
    assert boton.cget("text") == "Actualizar"
    inicial = boton.cget("image")
    esperar(app, lambda: boton.cget("image") is not inicial)
    assert boton.winfo_rooty() + boton.winfo_height() <= app.master.winfo_rooty() + app.master.winfo_height()
    app.alternar_sidebar()
    app.master.update()
    assert boton.winfo_viewable() and not boton.cget("text") and boton.cget("image")
    control._show_tip(None)
    assert "9.0.1" in control.tooltip.cget("text")
    preguntas = []
    monkeypatch.setattr("tkinter.messagebox.askyesno", lambda titulo, texto, **kw: preguntas.append(texto))
    boton.invoke()
    assert "9.0.1" in preguntas[0]
    app.alternar_sidebar()
    app.master.update()
    assert boton.cget("text") == "Actualizar"
    control.queue.put((None, None, False))
    esperar(app, lambda: not boton.winfo_viewable())
    assert control.animacion is None
    assert app._zona_nav._parent_canvas.winfo_height() > 50


def test_operacion_visible_al_navegar_y_cierre_al_terminar(app, monkeypatch):
    liberar = threading.Event()
    avisos = []
    monkeypatch.setattr('conxml.ui.app.messagebox.askyesno', lambda titulo, texto, **k: avisos.append(texto) or True)
    cerrado = []
    monkeypatch.setattr(app, '_cerrar_con_respaldo', lambda r: cerrado.append(True))
    # Evitar respaldo real y mantener la ventana para verificar la intención de cierre.
    monkeypatch.setattr(app, 'guardar_sesion', lambda: None)
    monkeypatch.setattr('conxml.ui.app.estado_local.cargar', lambda: {'respaldo_al_cerrar': False})
    original_destroy = app.master.destroy
    monkeypatch.setattr(app.master, 'destroy', lambda: cerrado.append(True))
    try:
        app.ejecutar(lambda: liberar.wait(3), lambda r: None, 'Importando carpeta externa')
        app.navegar('pagos')
        app.master.update()
        assert app._estado_operacion.winfo_viewable()
        assert 'Importando carpeta externa' in app._texto_operacion.cget('text')
        app._al_cerrar()
        assert 'Importando carpeta externa' in avisos[0]
        assert app._cierre_solicitado
        assert not cerrado
        liberar.set()
        esperar(app, lambda: bool(cerrado))
        assert not app._ocupada
    finally:
        liberar.set()
        monkeypatch.setattr(app.master, 'destroy', original_destroy)


def test_callback_fallido_no_interrumpe_siguientes_operaciones(app, monkeypatch):
    errores = []
    monkeypatch.setattr('conxml.ui.app.messagebox.showerror', lambda *a, **k: errores.append(a))
    def fallo(_):
        raise ValueError('resultado de prueba')
    app.ejecutar(lambda: 1, fallo, 'Primera operación')
    esperar(app, lambda: bool(errores))
    resultado = []
    app.ejecutar(lambda: 2, resultado.append, 'Segunda operación')
    esperar(app, lambda: resultado == [2])
    assert not app._ocupada
    assert not app._estado_operacion.winfo_ismapped()


def test_carpeta_externa_mayusculas_refresca_todos_los_visores(app, tmp_path):
    import shutil
    carpeta = tmp_path / 'externa'
    carpeta.mkdir()
    for nombre in ['ingreso_iva.xml', 'pago_rep_basico.xml', 'nomina_basica.xml']:
        shutil.copy2(Path(__file__).parent / 'fixtures' / nombre, carpeta / nombre.upper())
    boveda = app._pantallas['boveda']
    boveda._origen.set(str(carpeta))
    boveda._origen_externo = True
    boveda._actualizar_lista()
    esperar(app, lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
    assert len(boveda._archivos_actuales) == 3
    for clave in ['admin40', 'pagos', 'nomina']:
        visor = app._pantallas[clave]
        visor._filtros['uuid'].insert(0, 'NO-EXISTE')
    resultado = boveda._run_carga(boveda._archivos_actuales, False, 'C1')
    assert resultado.insertados == 3
    boveda._presentar_carga(resultado)
    esperar(app, lambda: all(not app._pantallas[c]._tabla_trabajos and app._pantallas[c]._lote_presentacion is None
                            for c in ('admin40', 'pagos', 'nomina')))
    for clave in ['admin40', 'pagos', 'nomina']:
        visor = app._pantallas[clave]
        assert visor._cliente_cargado == 'C1'
        assert visor._tabla.get_children(), clave
        assert not visor._hay_busqueda_activa()


def test_error_importacion_se_muestra_sin_ocultar_xml_validos(app, tmp_path, monkeypatch):
    import shutil
    carpeta = tmp_path / 'mixta'
    carpeta.mkdir()
    shutil.copy2(Path(__file__).parent / 'fixtures' / 'ingreso_iva.xml', carpeta / 'factura.xml')
    (carpeta / 'incorrecto.xml').write_text('<archivo/>')
    avisos = []
    monkeypatch.setattr('conxml.ui.pantalla_boveda.messagebox.showwarning', lambda titulo, texto, **k: avisos.append(texto))
    boveda = app._pantallas['boveda']
    resultado = boveda._run_carga([carpeta], False, 'C1')
    boveda._presentar_carga(resultado)
    esperar(app, lambda: not app._pantallas['admin40']._tabla_trabajos and app._pantallas['admin40']._lote_presentacion is None)
    assert resultado.insertados == 1 and resultado.errores == 1
    assert 'incorrecto.xml' in avisos[0]
    assert app._pantallas['admin40']._tabla.get_children()


def test_carga_externa_de_xml_previamente_importados_en_otro_cliente(app, tmp_path):
    with Catalogo(app.db_path) as cat:
        from conxml.catalog.importer import importar_carpeta as importar
        cat.crear_cliente('Otro', 'Otro', 'EKU9003173C9')
        importar(cat, Path(__file__).parent / 'fixtures', 'Otro')
    boveda = app._pantallas['boveda']
    resultado = boveda._run_carga([Path(__file__).parent / 'fixtures'], False, 'C1')
    assert resultado.asociados > 0
    boveda._presentar_carga(resultado)
    for clave in ['admin40', 'pagos', 'nomina']:
        app.navegar(clave)
        app.master.update()
        esperar(app, lambda: not app._pantallas[clave]._tabla_trabajos and app._pantallas[clave]._lote_presentacion is None)
        assert app._pantallas[clave]._tabla.get_children(), clave


def test_todas_las_tablas_comparten_diseno_y_historial_conserva_solicitud(app):
    from conxml.ui.tabla_visor import TablaVisor
    for clave in ['clientes', 'boveda', 'descargas', 'admin40', 'pagos', 'nomina']:
        assert isinstance(app._pantallas[clave]._tabla, TablaVisor), clave
    pantalla = app._pantallas['descargas']
    fila = dict(id_sat='SOL-1', fecha_inicial='2026-10-01', fecha_final='2026-10-13',
                estado=1, direccion='Recibidos', numero_cfdis=2, mensaje='', cod_estatus='5000')
    pantalla._renderizar_historial([fila])
    pantalla._tabla.selection_set('SOL-1')
    pantalla._renderizar_historial([fila])
    assert pantalla._tabla.selection() == ('SOL-1',)
    assert pantalla._tabla.item('SOL-1', 'values')[0] == 'SOL-1'


def test_refrescar_boveda_y_visores_borra_en_un_lote(app, tmp_path, monkeypatch):
    import shutil
    carpeta = tmp_path / 'xml'
    carpeta.mkdir()
    for nombre in ('ingreso_iva.xml', 'pago_rep_basico.xml', 'nomina_basica.xml'):
        shutil.copy2(Path(__file__).parent / 'fixtures' / nombre, carpeta / nombre)
    boveda = app._pantallas['boveda']
    boveda._origen.set(str(carpeta))
    boveda._origen_externo = True
    boveda._actualizar_lista()
    esperar(app, lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
    resultado = boveda._run_carga(boveda._archivos_actuales, False, 'C1')
    boveda._presentar_carga(resultado)
    esperar(app, lambda: all(not app._pantallas[c]._tabla_trabajos and app._pantallas[c]._lote_presentacion is None
                            for c in ('admin40', 'pagos', 'nomina')))

    def comprobar(pantalla, actualizar, terminado):
        tabla = pantalla._tabla
        anteriores = tabla.get_children()
        valores = [tabla.item(i, 'values') for i in anteriores]
        assert anteriores
        borrados = []
        borrar = tabla.delete

        def registrar(*items):
            borrados.append(items)
            return borrar(*items)

        with monkeypatch.context() as patch:
            patch.setattr(tabla, 'delete', registrar)
            actualizar()
            esperar(app, terminado)
        assert borrados == [anteriores]
        assert [tabla.item(i, 'values') for i in tabla.get_children()] == valores

    comprobar(boveda, boveda._actualizar_lista,
              lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
    for clave in ('admin40', 'pagos', 'nomina'):
        pantalla = app._pantallas[clave]
        comprobar(pantalla, pantalla._cargar_tabla,
                  lambda: not pantalla._tabla_trabajos and pantalla._lote_presentacion is None)
