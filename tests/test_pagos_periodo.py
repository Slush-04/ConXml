"""REP emitidos después del periodo cobrado: bóveda, SAT, tablas y Excel."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import time
import tkinter as tk

import customtkinter as ctk
from lxml import etree
from openpyxl import load_workbook
import pytest

from conxml.boveda import copiar_xmls, periodos_disponibles, seleccionar_xmls
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.cfdi import parse_comprobante
from conxml.config import Config
from conxml.export.pagos import exportar_pagos
from conxml.sat.descarga_masiva import ErrorDescargaSAT
from conxml.ui import theme as th
from conxml.ui.pantalla_admin import PantallaAdministracion, PanelResumenPagos, VISTAS_PAGOS
from conxml.ui.pantalla_boveda import PantallaBoveda
from conxml.ui.pantalla_descargas import PantallaDescargas

FIXTURES = Path(__file__).parent / "fixtures"


def crear_rep(carpeta, emision="2026-12-05", pago="2026-11-30", otro_pago="2026-12-01"):
    carpeta.mkdir(parents=True, exist_ok=True)
    tree = etree.parse(str(FIXTURES / "pago_rep_multiple.xml"))
    tree.getroot().set("Fecha", emision + "T12:00:00")
    tree.find(".//{http://www.sat.gob.mx/TimbreFiscalDigital}TimbreFiscalDigital").set("FechaTimbrado", emision + "T12:05:00")
    pagos = tree.findall(".//{http://www.sat.gob.mx/Pagos20}Pago")
    pagos[0].set("FechaPago", pago + "T23:59:59.999999")
    pagos[1].set("FechaPago", otro_pago + "T00:00:00")
    salida = carpeta / "REP.XML"
    tree.write(str(salida), encoding="UTF-8", xml_declaration=True)
    return salida


@pytest.mark.parametrize("emision,pago,otro_pago", [
    ("2026-12-05", "2026-11-30", "2026-12-01"),
    ("2027-01-05", "2026-12-31", "2027-01-01"),
    ("2024-03-05", "2024-02-29", "2024-03-01"),
])
def test_boveda_busca_fecha_pago_fuera_de_carpetas_y_filtra_cada_pago(tmp_path, monkeypatch, emision, pago, otro_pago):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    origen = crear_rep(tmp_path / "origen", emision, pago, otro_pago)
    config = Config()
    assert copiar_xmls(origen.parent, config, "A", "EKU9003173C9").copiados == 1
    anio, mes = pago[:4], pago[5:7]
    assert seleccionar_xmls(config, "A", "Emitidos", anio, mes) == []
    seleccion = seleccionar_xmls(config, "A", "Emitidos", anio, mes, por_fecha_pago=True)
    assert len(seleccion) == 1
    assert seleccion[0].parent.name.startswith(f"{int(emision[5:7])}. ")
    assert seleccionar_xmls(config, "A", "Recibidos", anio, mes, por_fecha_pago=True) == []
    anios, meses = periodos_disponibles(config, "A", por_fecha_pago=True)
    assert anio in anios and mes in meses
    with Catalogo(config.db_path) as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        cat.crear_cliente("B", "B", "COSC8001137TA")
        resultado = importar_carpetas(cat, seleccion, "A")
        importar_carpetas(cat, seleccion, "B")
        cat.guardar_seleccion_boveda("A", resultado.uuids, periodo_pago=(anio, mes))
        cat.guardar_seleccion_boveda("B", resultado.uuids)
    # El periodo sigue aplicándose al abrir otra conexión, y solo para A.
    with Catalogo(config.db_path) as cat:
        assert len(list(cat.consultar_pagos("A"))) == 2
        pagos = list(cat.consultar_pagos("A", seleccion_boveda=True))
        assert len(pagos) == 1 and pagos[0]["fecha_pago"].startswith(pago)
        assert len(list(cat.consultar_pagos("B", seleccion_boveda=True))) == 2
        doctos = cat.consultar_doctos_agrupados("A", seleccion_boveda=True)
        assert set(doctos) == {pagos[0]["id"]}
        resumen = PanelResumenPagos.preparar(None, cat, "A", seleccion_boveda=True)
        assert resumen["pagos"][:2] == (1, 300.0)
        assert resumen["doctos"][0] == 2
        destino = exportar_pagos(cat, tmp_path / "pagos.xlsx", "A", True)
        wb = load_workbook(destino, read_only=True)
        try:
            titulos, *datos = wb["Conciliación"].values
            filas = [dict(zip(titulos, f)) for f in datos if f[titulos.index("UUID REP")]]
            assert len(filas) == 2
            assert all(str(f["Fecha de pago"]).startswith(pago) for f in filas)
            assert all(str(f["Emisión REP"]).startswith(emision) for f in filas)
            assert list(wb["Resumen"].values)[1][2:4] == (1, 300)
        finally:
            wb.close()
        cat.guardar_seleccion_boveda("A", resultado.uuids)
        assert len(list(cat.consultar_pagos("A", seleccion_boveda=True))) == 2


def test_rango_fecha_pago_incluye_fin_del_dia_sin_usar_emision(tmp_path):
    archivo = crear_rep(tmp_path / "origen")
    with Catalogo(tmp_path / "cat.db") as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        res = importar_carpetas(cat, [archivo, FIXTURES / "pago_rep_basico.xml"], "A")
        cat.guardar_seleccion_boveda("A", res.uuids)
        rango = dict(desde_pago="2026-11-01", hasta_pago="2026-11-30")
        pagos = list(cat.consultar_pagos("A", seleccion_boveda=True, **rango))
        assert len(pagos) == 1 and pagos[0]["fecha_pago"].startswith("2026-11-30")
        comprobantes = list(cat.consulta("A", tipo="P", seleccion_boveda=True, **rango))
        assert [c["uuid"] for c in comprobantes] == [parse_comprobante(archivo).uuid]
        assert comprobantes[0]["fecha"].startswith("2026-12")
        assert list(cat.consultar_pagos("B", **rango)) == []
        assert list(cat.consultar_pagos("A", desde_pago="2026-12-01", hasta_pago="2026-11-01")) == []


def test_factura_ppd_se_consulta_por_pago_relacionado_aunque_se_emita_antes(tmp_path):
    archivo = crear_rep(tmp_path / "origen")
    with Catalogo(tmp_path / "cat.db") as cat:
        cat.crear_cliente("A", "A", "EKU9003173C9")
        res = importar_carpetas(cat, [archivo, FIXTURES / "ingreso_traslados_mult.xml"], "A")
        cat.guardar_seleccion_boveda("A", res.uuids)
        rango = dict(desde_pago="2026-11-01", hasta_pago="2026-11-30")
        facturas = list(cat.consulta("A", tipos=("I", "E"), seleccion_boveda=True, **rango))
        assert len(facturas) == 1
        assert facturas[0]["metodo_pago"] == "PPD"
        assert facturas[0]["fecha"].startswith("2024-03")
        resumen = PanelResumenPagos.preparar(None, cat, "A", seleccion_boveda=True, **rango)
        assert resumen["fact_ppd"][0] == 1 and resumen["pagos"][0] == 1


def variable(valor):
    return SimpleNamespace(get=lambda: valor)


@pytest.mark.parametrize("ampliar,tipo,fin", [(False, "Todos", None), (True, "Todos", date(2026, 12, 10))])
def test_solicitud_ampliada_conserva_principal_y_separa_corte(ampliar, tipo, fin):
    pantalla = SimpleNamespace(
        _desde=variable("01/11/2026"), _hasta=variable("30/11/2026"),
        _tipo=variable(tipo), _direccion=variable("Recibidos"),
        _ampliar_pagos=variable(ampliar), _emitidos_hasta=variable("10/12/2026"),
    )
    filtro, corte = PantallaDescargas._filtros_solicitud(pantalla, "EKU9003173C9")
    assert filtro.fecha_inicial == date(2026, 11, 1)
    assert filtro.fecha_final == date(2026, 11, 30)
    assert filtro.tipo_comprobante == ""
    assert corte == fin
    assert pantalla._hasta.get() == "30/11/2026"


@pytest.mark.parametrize("desde,hasta,ampliado", [
    ("01/11/2026", "30/11/2026", "29/11/2026"),
    ("01/11/2026", "30/11/2026", "30/11/2026"),
    ("01/11/2026", "30/11/2026", "invalida"),
    ("30/11/2026", "01/11/2026", "10/12/2026"),
])
def test_descarga_rechaza_rangos_incorrectos(desde, hasta, ampliado):
    pantalla = SimpleNamespace(
        _desde=variable(desde), _hasta=variable(hasta), _tipo=variable("Pago"),
        _direccion=variable("Emitidos"), _ampliar_pagos=variable(True), _emitidos_hasta=variable(ampliado),
    )
    with pytest.raises(ErrorDescargaSAT):
        PantallaDescargas._filtros_solicitud(pantalla, "EKU9003173C9")


def esperar(root, listo):
    limite = time.monotonic() + 8
    while not listo() and time.monotonic() < limite:
        root.update()
        time.sleep(.01)
    assert listo()


def test_ui_boveda_y_todas_las_vistas_respetan_periodo_del_pago(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    th.configurar_ctk()
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(f"Sin display: {exc}")
    errores, avisos = [], []
    root.report_callback_exception = lambda *a: errores.append(a)
    monkeypatch.setattr("conxml.ui.pantalla_boveda.messagebox.showwarning", lambda *a, **k: avisos.append(a))
    th.configurar_tablas(root)
    root.geometry("1100x800")
    root.update()
    app = SimpleNamespace(db_path=Config().db_path, cliente_actual="A", detalles_visibles=False,
                          registro=lambda *a: None, actualizar_resumen=lambda: None, mostrar_detalles=lambda *a: None,
                          _pantallas={})
    app.ejecutar = lambda fn, cb, *a: cb(fn())
    try:
        boveda = PantallaBoveda(root, app)
        for clave, modo in (("admin40", "cfdi40"), ("pagos", "pagos"), ("nomina", "nomina")):
            app._pantallas[clave] = PantallaAdministracion(root, app, modo)
        with Catalogo(app.db_path) as cat:
            cat.crear_cliente("A", "A", "EKU9003173C9")
        archivo = crear_rep(tmp_path / "origen")
        copiar_xmls(archivo.parent, Config(), "A", "EKU9003173C9")
        boveda._cliente_preparado = "A"
        boveda._anio.set("2026")
        boveda._mes.set("12-Dic")
        boveda._actualizar_lista()
        esperar(root, lambda: not boveda._trabajos_carga and boveda._lote_lista is None)
        assert len(boveda._archivos_actuales) == 1
        boveda._cargar_seleccion()
        visor = app._pantallas["pagos"]
        esperar(root, lambda: all(not p._tabla_trabajos and p._lote_presentacion is None for p in app._pantallas.values()))
        with Catalogo(app.db_path) as cat:
            cat.guardar_seleccion_boveda("A", [])
        visor._criterio_busqueda.set("Fecha de pago")
        visor._cambiar_criterio_busqueda("Fecha de pago", programar=False)
        visor._fecha.set("01/11/26")
        visor._fecha_hasta.set("30/11/26")
        visor._aplicar_filtros()
        for vista, titulo in VISTAS_PAGOS:
            visor._cambiar_vista(titulo)
            esperar(root, lambda: not visor._tabla_trabajos and visor._lote_presentacion is None)
            filas = visor._tabla.get_children()
            assert len(filas) == {"conciliacion": 2, "facturas_ppd": 0, "facturas_p": 1, "pagos": 1, "doctos": 2}[vista]
            cols = list(visor._tabla["columns"])
            for fila in filas:
                valores = dict(zip(cols, visor._tabla.item(fila, "values")))
                if "fecha_pago" in valores:
                    assert str(valores["fecha_pago"]).startswith("2026-11")
        destino = visor._run_exportar(tmp_path / "vista.xlsx", "A", filtros=visor._capturar_filtros())
        wb = load_workbook(destino, read_only=True)
        try:
            assert wb["Pagos"].max_row == 4  # encabezado, pago, USD y conversión a MXN
            assert wb["Conciliación"].max_row == 5
        finally:
            wb.close()
        assert not avisos
    finally:
        root.destroy()
    assert not errores
