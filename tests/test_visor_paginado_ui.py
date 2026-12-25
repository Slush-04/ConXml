"""Página visible, selección, exportación completa y trabajos reemplazados."""
import gc
from pathlib import Path
from types import SimpleNamespace
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk
from openpyxl import load_workbook
import pytest

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.catalog.visor import ConsultaCancelada, LectorVisor
from conxml.ui.pantalla_admin import PantallaAdministracion, auto_ajustar_columnas
from conxml.ui import theme as th
from test_visor_sql import poblar


def esperar(root, condicion, segundos=30):
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        root.update()
        time.sleep(.01)
    assert condicion()


@pytest.fixture
def visor(tmp_path, monkeypatch, request):
    # El recolector puede ejecutar destructores de imágenes Tk de otras
    # ventanas en el hilo que lee SQLite. Recoger esos ciclos en el hilo de UI.
    gc.collect()
    if gc.isenabled():
        gc.disable()
        request.addfinalizer(gc.enable)
    request.addfinalizer(gc.collect)
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path))
    with Catalogo(tmp_path / 'cat.db') as cat:
        poblar(cat)
    th.configurar_ctk()
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    root.geometry('1200x800')
    root.update()
    errores, registros = [], []
    root.report_callback_exception = lambda *a: errores.append(a)
    app = SimpleNamespace(db_path=tmp_path / 'cat.db', cliente_actual='A', detalles_visibles=False,
                          registro=registros.append, mostrar_detalles=lambda *a: None)
    try:
        p = PantallaAdministracion(root, app, 'cfdi40')
        p.pack(fill='both', expand=True)
        # La carga inicial solo establece datos para las pruebas visuales.
        # Evita dejar un worker de Tk vivo entre pruebas en el runner Windows;
        # las pruebas de refresco y cancelación ejercitan _cargar_tabla aparte.
        p._cliente_cargado = app.cliente_actual
        consulta = p._consulta_visor()
        with Catalogo(app.db_path, solo_lectura=True) as catalogo:
            catalogo.conn.execute('BEGIN')
            lector = LectorVisor(catalogo, consulta, cache=p._cache_consultas)
            datos = lector.pagina()
            if p._gestor().ocultar_vacias:
                datos.vacias = lector.columnas_vacias(datos)
        p._tabla_cola.put(('listo', p._tabla_version, datos))
        p._procesar_cola_tabla()
        yield root, p, app, registros
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
    assert not errores, errores


def test_paginas_seleccion_y_exportaciones_no_se_recortan(visor, tmp_path):
    root, p, app, _ = visor
    assert len(p._tabla._filas) == len(p._tabla.sheet.get_sheet_data()) == 150
    assert p._pagina_actual.total == 1001
    assert p._totales_panel._resumenes_preparados['Totales']['total'][0] == 1001
    assert len(p._uuids_visibles()) == 1001
    assert len(p._documentos_pdf(todos=True)) == 1001
    p._tabla.cambiar_pagina(1)
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla._pagina == 1
    assert len(p._tabla._filas) == 150
    fila = p._tabla.get_children()[3]
    p._tabla.selection_set(fila)
    assert p._uuids_visibles(seleccion=True) == {fila}
    assert [f['uuid'] for f in p._documentos_pdf(individual=True)] == [fila]
    # Cambiar anchos/reconstruir la presentación conserva la identidad elegida.
    p._tabla.ajustar_anchos({'uuid': 250})
    root.update()
    assert p._tabla.selection() == (fila,)
    p._tabla.cambiar_pagina(1)
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla.selection() == ()
    assert len(p._uuids_visibles(seleccion=True)) == 1001
    destino = p._run_exportar(tmp_path / 'completo.xlsx', 'A')
    wb = load_workbook(destino, read_only=True)
    try:
        assert wb['Listado'].max_row == 1002
        assert len({f[5] for f in wb['Listado'].iter_rows(min_row=2, values_only=True)}) == 1001
    finally:
        wb.close()


def test_filtro_monto_totales_orden_y_pdf_de_toda_la_vista(visor):
    root, p, _, _ = visor
    p._ordenar_columna('total')
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla.item(p._tabla.get_children()[0], 'values')[30] == .25
    p._ordenar_columna('total')
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla.item(p._tabla.get_children()[0], 'values')[30] == 1000.25
    p._criterio_busqueda.set('Monto')
    p._cambiar_criterio_busqueda('Monto', programar=False)
    p._monto.insert(0, '20.25')
    p._cargar_tabla()
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._pagina_actual.total == 1
    assert p._totales_panel._resumenes_preparados['Totales']['total'][:2] == (1, 20.25)
    assert p._uuids_visibles() == {'U-00020'}
    assert [d['uuid'] for d in p._documentos_pdf(todos=True)] == ['U-00020']


def test_cancelacion_inmediata_y_solo_ultima_busqueda_se_presenta(visor, monkeypatch):
    root, p, _, registros = visor
    entro, termino = threading.Event(), threading.Event()
    original = LectorVisor.pagina
    activas, maximo = [0], [0]
    def leer(self, *args, **kw):
        activas[0] += 1
        maximo[0] = max(maximo[0], activas[0])
        try:
            if self.q.texto == 'bloqueada':
                entro.set()
                assert self.cancelado.wait(5)
                termino.set()
                raise ConsultaCancelada()
            return original(self, *args, **kw)
        finally:
            activas[0] -= 1
    monkeypatch.setattr(LectorVisor, 'pagina', leer)
    entrada = p._filtros['uuid']
    entrada.insert(0, 'bloqueada')
    p._cargar_tabla()
    assert entro.wait(2)
    for i in range(20):
        entrada.delete(0, 'end')
        entrada.insert(0, f'U-{i:05}')
        p._programar_carga_filtrada()
    # El evento se activa antes de ejecutar el callback del debounce.
    assert termino.wait(2)
    assert p._consulta_operable() is None
    esperar(root, lambda: p._filtro_after is None and not p._tabla_trabajos)
    assert p._uuids_visibles() == {'U-00019'}
    assert p._pagina_actual.consulta.texto == 'U-00019'
    assert maximo[0] == 1
    assert not any('ERROR' in linea for linea in registros)


def test_refresco_conserva_seleccion_por_uuid(visor):
    root, p, _, _ = visor
    p._tabla.cambiar_pagina(1)
    esperar(root, lambda: not p._tabla_trabajos)
    fila = p._tabla.get_children()[3]
    p._tabla.selection_set(fila)
    p._cargar_tabla()
    assert p._consulta_operable() is None  # No operar sobre filas de la carga anterior.
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla._pagina == 1
    assert p._tabla.selection() == (fila,)
    assert p._uuids_visibles(seleccion=True) == {fila}
    columna_uuid = p._tabla['displaycolumns'].index('uuid')
    p._tabla.sheet.select_cell(3, columna_uuid)
    p._cargar_tabla()
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla.sheet.get_selected_cells() == {(3, columna_uuid)}
    p._tabla.sheet.copy()
    assert p._tabla.clipboard_get().strip() == fila


def test_cambiar_cliente_no_arrastra_seleccion_de_uuid_compartido(visor):
    root, p, app, _ = visor
    p._tabla.selection_set('U-00000')
    app.cliente_actual = 'B'
    p.al_mostrar()
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla.get_children() == ('U-00000',)
    assert p._tabla.selection() == ()
    assert p._uuids_visibles() == {'U-00000'}


def test_cambiar_vista_de_pagos_descarta_orden_de_columna_inexistente(visor):
    root, _, app, _ = visor
    with Catalogo(app.db_path) as cat:
        cat.actualizar_cliente('A', 'Cliente A', 'EKU9003173C9')
        res = importar_carpeta(cat, Path(__file__).parent / 'fixtures', 'A')
        cat.guardar_seleccion_boveda('A', res.uuids)
    pagos = PantallaAdministracion(root, app, 'pagos')
    pagos.al_mostrar()
    pagos._cambiar_vista('Facturas P')
    esperar(root, lambda: not pagos._tabla_trabajos)
    pagos._ordenar_columna('monto_pagos')
    esperar(root, lambda: not pagos._tabla_trabajos)
    assert pagos._orden_columna == 'monto_pagos'
    pagos._cambiar_vista('Pagos')
    esperar(root, lambda: not pagos._tabla_trabajos)
    assert pagos._orden_columna is None
    assert pagos._pagina_actual.total == 3


def test_destruir_cancela_el_trabajador(visor, monkeypatch):
    root, p, _, _ = visor
    entro, termino = threading.Event(), threading.Event()
    def leer(self, *args, **kw):
        entro.set()
        assert self.cancelado.wait(5)
        termino.set()
        raise ConsultaCancelada()
    monkeypatch.setattr(LectorVisor, 'pagina', leer)
    p._cargar_tabla()
    assert entro.wait(2)
    p.destroy()
    assert termino.wait(2)


def test_navegacion_rapida_respeta_la_ultima_pagina_solicitada(visor, monkeypatch):
    root, p, _, registros = visor
    entro = threading.Event()
    original = LectorVisor.pagina
    primera = [True]
    def leer(self, *args, **kw):
        if primera[0]:
            primera[0] = False
            entro.set()
            assert self.cancelado.wait(5)
            raise ConsultaCancelada()
        return original(self, *args, **kw)
    monkeypatch.setattr(LectorVisor, 'pagina', leer)
    p._tabla.cambiar_pagina(1)
    assert entro.wait(2)
    assert p._tabla._anterior.cget('state') == 'normal'
    p._tabla.cambiar_pagina(1)   # La solicitud pendiente ya era la página 1.
    p._tabla.cambiar_pagina(-1)
    p._tabla.cambiar_pagina(-1)  # Regresar al inicio cancela el salto pendiente.
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._tabla._pagina == 0
    assert p._tabla._pagina_solicitada is None
    assert not any('ERROR' in linea for linea in registros)


def test_reutiliza_medidas_de_texto_y_respeta_contenido_nuevo(visor, monkeypatch):
    root, p, _, _ = visor
    tabla = p._tabla
    fila = tabla.get_children()[0]
    tabla.selection_set(fila)
    medir = tkfont.Font.measure
    llamadas = []
    def registrar(font, texto, *a, **kw):
        llamadas.append(texto)
        return medir(font, texto, *a, **kw)
    monkeypatch.setattr(tkfont.Font, 'measure', registrar)
    auto_ajustar_columnas(tabla)
    cantidad = len(llamadas)
    auto_ajustar_columnas(tabla)
    assert len(llamadas) == cantidad
    valores = list(tabla.item(fila, 'values'))
    concepto = 'Concepto nuevo que todavía no se ha medido'
    assert 'conceptos' not in tabla['displaycolumns']
    valores[list(tabla['columns']).index('serie')] = concepto
    tabla._filas[fila]['values'] = tuple(valores)
    auto_ajustar_columnas(tabla)
    assert concepto in llamadas
    assert tabla.selection() == (fila,)
    assert len(tabla._mediciones_texto) <= 4096


def test_refrescar_reutiliza_totales_solo_si_no_cambio_el_catalogo(visor):
    root, p, app, _ = visor
    anterior = p._pagina_actual
    p._cargar_tabla()
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._pagina_actual.resumen == anterior.resumen
    with Catalogo(app.db_path) as cat:
        cat.conn.execute("UPDATE comprobantes SET total=CAST(total AS REAL)+10 WHERE uuid='U-00000'")
        cat.commit()
    p._cargar_tabla(solo_pagina=True)
    esperar(root, lambda: not p._tabla_trabajos)
    assert p._pagina_actual.revision != anterior.revision
    assert p._pagina_actual.resumen['Totales']['total'][:2] == (1001, 500760.25)
