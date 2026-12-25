"""La selección de Bóveda limita los visores sin eliminar el catálogo histórico."""
from pathlib import Path
import shutil
import time
import tkinter as tk
from types import SimpleNamespace

import customtkinter as ctk
from openpyxl import load_workbook
import pytest

from conxml.boveda import copiar_xmls, seleccionar_xmls
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.cfdi import parse_comprobante
from conxml.config import Config
from conxml.export.listado import exportar_listado
from conxml.export.nomina import exportar_nomina
from conxml.export.pagos import exportar_pagos
from conxml.ui import theme as th
from conxml.ui.pantalla_admin import PantallaAdministracion, PanelResumenPagos
from conxml.ui.pantalla_boveda import PantallaBoveda

FIXTURES = Path(__file__).parent / "fixtures"
NOMBRES = ("ingreso_iva.xml", "pago_rep_basico.xml", "nomina_basica.xml")
UUIDS = {nombre: parse_comprobante(FIXTURES / nombre).uuid for nombre in NOMBRES}


@pytest.fixture
def carga(tmp_path):
    app = SimpleNamespace(db_path=tmp_path / "catalogo.db", cliente_actual="A")
    pantalla = SimpleNamespace(app=app)

    with Catalogo(app.db_path) as cat:
        for clave in ("A", "B"):
            cat.crear_cliente(clave, clave, "EKU9003173C9")

    def cargar(nombres, cliente="A"):
        app.cliente_actual = cliente
        return PantallaBoveda._run_carga(pantalla, [FIXTURES / n for n in nombres], False, cliente)

    return app, cargar


def test_seleccion_reemplaza_solo_vista_del_cliente_y_persiste(carga):
    app, cargar = carga
    cargar(NOMBRES)
    cargar(["nomina_basica.xml"], "B")
    with Catalogo(app.db_path) as cat:
        cat.asignar_estatus(UUIDS["ingreso_iva.xml"], "Vigente")
        cat.commit()
    resultado = cargar(["ingreso_iva.xml"])
    assert resultado.omitidos == 1
    assert resultado.uuids == [UUIDS["ingreso_iva.xml"]]
    with Catalogo(app.db_path) as cat:
        assert len(list(cat.consulta(cliente="A"))) == 3
        seleccion = list(cat.consulta(cliente="A", seleccion_boveda=True))
        assert [f["uuid"] for f in seleccion] == resultado.uuids
        assert seleccion[0]["estatus"] == "Vigente"
        assert [f["uuid"] for f in cat.consulta(cliente="B", seleccion_boveda=True)] == [UUIDS["nomina_basica.xml"]]
        assert list(cat.consultar_pagos(cliente="A", seleccion_boveda=True)) == []
        assert len(list(cat.consultar_pagos(cliente="A"))) == 1


def test_carga_fallida_conserva_la_ultima_seleccion_valida(carga, tmp_path):
    app, cargar = carga
    with Catalogo(app.db_path) as cat:
        importar_carpetas(cat, [FIXTURES / "pago_rep_basico.xml"], "A")
        assert list(cat.consulta(cliente="A", seleccion_boveda=True)) == []
    cargar(["pago_rep_basico.xml"])
    invalido = tmp_path / "incorrecto.xml"
    invalido.write_text("<archivo/>")
    pantalla = SimpleNamespace(app=app)
    resultado = PantallaBoveda._run_carga(pantalla, [invalido, FIXTURES / "ingreso_iva.xml"], False, "A")
    assert resultado.errores == 1
    assert resultado.uuids == [UUIDS["ingreso_iva.xml"]]
    resultado = PantallaBoveda._run_carga(pantalla, [invalido], False, "A")
    assert resultado.uuids == []
    with Catalogo(app.db_path) as cat:
        assert [r["uuid"] for r in cat.consulta(cliente="A", seleccion_boveda=True)] == [UUIDS["ingreso_iva.xml"]]
        assert cat.contar("comprobantes") == 2


def test_xml_compartido_y_limpieza_no_dejan_selecciones_ajenas(carga):
    app, cargar = carga
    cargar(NOMBRES)
    resultado = cargar(["pago_rep_basico.xml"], "B")
    assert resultado.asociados == 1
    with Catalogo(app.db_path) as cat:
        cat.guardar_seleccion_boveda("B", list(UUIDS.values()))
        assert [f["uuid"] for f in cat.consulta(cliente="B", seleccion_boveda=True)] == [UUIDS["pago_rep_basico.xml"]]
        cat.limpiar()
        importar_carpetas(cat, [FIXTURES / "pago_rep_basico.xml"], "B")
        assert list(cat.consulta(cliente="B", seleccion_boveda=True)) == []


@pytest.mark.parametrize("nombre,tipo,exportador,hoja,col_uuid", [
    ("ingreso_iva.xml", "I", exportar_listado, "Listado", 5),
    ("pago_rep_basico.xml", "P", exportar_pagos, "Pagos", "UUID REP"),
    ("nomina_basica.xml", "N", exportar_nomina, "Nóminas", "UUID"),
])
def test_reportes_y_totales_usan_la_seleccion(carga, tmp_path, nombre, tipo, exportador, hoja, col_uuid):
    app, cargar = carga
    cargar(NOMBRES)
    cargar([nombre])
    with Catalogo(app.db_path) as cat:
        assert [f["uuid"] for f in cat.consulta(cliente="A", tipo=tipo, seleccion_boveda=True)] == [UUIDS[nombre]]
        destino = exportador(cat, tmp_path / "reporte.xlsx", cliente="A", seleccion_boveda=True)
        resumen = PanelResumenPagos.preparar(None, cat, "A", seleccion_boveda=True)
        assert resumen["pagos"][0] == (1 if tipo == "P" else 0)
        assert resumen["fact_p"][0] == (1 if tipo == "P" else 0)
    wb = load_workbook(destino, read_only=True)
    try:
        titulos, *filas = wb[hoja].values
        indice = titulos.index(col_uuid) if isinstance(col_uuid, str) else col_uuid
        assert {fila[indice] for fila in filas if fila[indice]} == {UUIDS[nombre]}
    finally:
        wb.close()


def esperar(root, condicion):
    limite = time.monotonic() + 8
    while not condicion() and time.monotonic() < limite:
        root.update()
        time.sleep(.01)
    assert condicion()


def test_filtros_de_boveda_cargan_los_tres_visores_y_conservan_cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    th.configurar_ctk()
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(f"Sin display: {exc}")
    errores, avisos, rutas = [], [], []
    root.report_callback_exception = lambda *args: errores.append(args)
    monkeypatch.setattr("conxml.ui.pantalla_boveda.messagebox.showwarning", lambda *a, **k: avisos.append(a))
    th.configurar_tablas(root)
    app = SimpleNamespace(
        db_path=Config().db_path, cliente_actual="A", detalles_visibles=False,
        mostrar_detalles=lambda *a: None, actualizar_resumen=lambda: None,
        registro=lambda *a: None, navegar=rutas.append, _pantallas={},
    )
    app.ejecutar = lambda fn, cb, *a: cb(fn())
    try:
        boveda = PantallaBoveda(root, app)
        app._pantallas["boveda"] = boveda
        modos = {"admin40": "cfdi40", "pagos": "pagos", "nomina": "nomina"}
        app._pantallas.update(dict.fromkeys(modos))

        def crear_visor(clave):
            visor = PantallaAdministracion(root, app, modos[clave])
            visor._filtros["uuid"].insert(0, "NO-EXISTE")
            app._pantallas[clave] = visor
            return visor

        app._crear_pantalla = crear_visor
        origen = tmp_path / "origen"
        origen.mkdir()
        for nombre in NOMBRES:
            shutil.copy2(FIXTURES / nombre, origen / nombre)
        with Catalogo(app.db_path) as cat:
            cat.crear_cliente("A", "A", "EKU9003173C9")
        copiar_xmls(origen, Config(), "A", "EKU9003173C9")
        boveda._cliente_preparado = "A"
        boveda._direccion.set("Emitidos")
        boveda._actualizar_lista()
        esperar(root, lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
        assert len(boveda._archivos_actuales) == 3
        assert all(app._pantallas[c] is None for c in modos)
        boveda._cargar_seleccion()

        def visores_listos():
            return all(not app._pantallas[c]._tabla_trabajos and app._pantallas[c]._lote_presentacion is None
                       for c in ("admin40", "pagos", "nomina"))

        esperar(root, visores_listos)
        for clave, nombre in zip(("admin40", "pagos", "nomina"), NOMBRES):
            visor = app._pantallas[clave]
            assert visor._uuids_visibles() == {UUIDS[nombre]}
            assert not visor._hay_busqueda_activa()
            visor._btn_boveda.invoke()
            assert rutas[-1] == "boveda"
        assert not avisos  # La carga no depende de que los workers hayan presentado filas.

        # Cambiar los parámetros no cambia los comprobantes hasta pulsar Cargar selección.
        boveda._anio.set("2024")
        boveda._mes.set("02-Feb")
        boveda._actualizar_lista()
        esperar(root, lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
        assert len(boveda._archivos_actuales) == 2
        for clave in modos:
            assert app._pantallas[clave]._periodos_boveda == (
                ("Emitidas", "Febrero", "2024"), ("Emitidas", "Julio", "2026"))
        assert app._pantallas["nomina"]._uuids_visibles() == {UUIDS["nomina_basica.xml"]}
        boveda._cargar_seleccion()
        esperar(root, visores_listos)
        for clave in modos:
            assert app._pantallas[clave]._periodos_boveda == (("Emitidas", "Febrero", "2024"),)
        assert not app._pantallas["nomina"]._uuids_visibles()
        assert app._pantallas["admin40"]._uuids_visibles() == {UUIDS["ingreso_iva.xml"]}
        with Catalogo(app.db_path) as cat:
            assert cat.contar("comprobantes") == 3

        # Combinar meses no consecutivos vuelve a incluir la nómina.
        boveda._anio.set("Todos")
        boveda._combo_mes.invoke()
        assert boveda._menu_meses is not None
        boveda._combo_mes.invoke()
        assert boveda._menu_meses is None
        assert boveda._meses_elegidos() == {"02"}
        boveda._combo_mes.invoke()
        dialogo = boveda._menu_meses
        root.update_idletasks()
        assert dialogo.winfo_toplevel() == root
        controles = {w.cget("text"): w for w in dialogo.winfo_children()
                     if isinstance(w, (ctk.CTkCheckBox, ctk.CTkButton))}
        assert controles["Febrero"].get()
        controles["Julio"].toggle()
        assert dialogo.winfo_exists()
        controles["Aplicar"].invoke()
        assert boveda._menu_meses is None
        esperar(root, lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
        assert boveda._meses_elegidos() == {"02", "07"}
        assert len(boveda._archivos_actuales) == 3
        boveda._cargar_seleccion()
        esperar(root, visores_listos)
        assert app._pantallas["nomina"]._uuids_visibles() == {UUIDS["nomina_basica.xml"]}

        # Una respuesta de A que llega mientras B está activo no refresca sus tablas con A.
        resultado = boveda._run_carga([FIXTURES / "nomina_basica.xml"], False, "A")
        app.cliente_actual = "B"
        for clave in ("admin40", "pagos", "nomina"):
            app._pantallas[clave].al_mostrar()
        boveda._presentar_carga(resultado)
        esperar(root, visores_listos)
        for clave in ("admin40", "pagos", "nomina"):
            assert app._pantallas[clave]._cliente_cargado == "B"
            assert not app._pantallas[clave]._uuids_visibles()
    finally:
        root.destroy()
    assert not errores


def test_filtro_incluye_extension_xml_en_mayusculas(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    carpeta = tmp_path / "boveda" / "A" / "Emitidos" / "2024" / "02"
    carpeta.mkdir(parents=True)
    archivo = carpeta / "FACTURA.XML"
    shutil.copy2(FIXTURES / "ingreso_iva.xml", archivo)
    assert seleccionar_xmls(Config(), "A", "Emitidos", "2024", "02") == [archivo]
    assert seleccionar_xmls(Config(), "A", "Recibidos", "2024", "02") == []


def test_septiembre_y_octubre_respetan_anio_y_origen(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    for anio, origen, mes in [("2026", "Emitidos", "08"), ("2026", "Emitidos", "09"),
                              ("2026", "Emitidos", "10"), ("2025", "Emitidos", "09"),
                              ("2026", "Recibidos", "10")]:
        carpeta = tmp_path / "boveda" / "A" / origen / anio / mes
        carpeta.mkdir(parents=True)
        shutil.copy2(FIXTURES / "ingreso_iva.xml", carpeta / f"{mes}.xml")
    archivos = seleccionar_xmls(Config(), "A", "Emitidos", "2026", frozenset({"09", "10"}))
    assert [p.name for p in archivos] == ["09.xml", "10.xml"]


@pytest.mark.parametrize("ruta", ["Emitidos/2026/09/a.xml", "2026/Emitidas/9. Septiembre/a.xml"])
def test_mes_completo_en_boveda(ruta):
    fila = PantallaBoveda._fila_archivo(None, Path(ruta), externo=False)
    assert fila[2] == "Septiembre"


def test_etiquetas_meses_no_consecutivos(carga):
    from conxml.catalog.visor import ConsultaVisor, LectorVisor

    app, cargar = carga
    cargar(NOMBRES)
    with Catalogo(app.db_path) as cat:
        cat.conn.execute("UPDATE comprobantes SET fecha = '2026-11-01T12:00:00'")
        cat.conn.execute("UPDATE comprobantes SET fecha = '2026-09-01T12:00:00' WHERE uuid = ?",
                         (UUIDS["ingreso_iva.xml"],))
        for modo in ("cfdi40", "pagos", "nomina"):
            pagina = LectorVisor(cat, ConsultaVisor("A", modo)).pagina()
            assert pagina.boveda == (("Emitidas", "Sep-Nov", "2026"),)
