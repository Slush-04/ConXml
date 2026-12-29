"""Pruebas de geometría adaptable (laptops Mac/Windows) con Tk/CTk reales.

Sin SAT real ni red: solo DB temporal y tablas locales. Cada prueba con
display crea su ventana y la destruye al finalizar; sin display se salta
con mensaje explícito. Para medir geometría se procesan también los eventos
de la ventana nativa: Tk 9/macOS puede atascarse si solo se vacían eventos idle.
"""
from __future__ import annotations

import tkinter as tk
import types
import os
import sys
import time
from pathlib import Path

import pytest

from conxml.ui import responsive as resp

_ESCRITORIO_WINDOWS_CI = sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"


def _requiere_ctk():
    try:
        import customtkinter as ctk
    except ImportError:
        pytest.skip("customtkinter no instalado")
    return ctk


def _crear_app(tmp_path, monkeypatch):
    ctk = _requiere_ctk()
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("sin display disponible")
    app = None
    try:
        from conxml.ui.app import ConXmlApp

        raiz.update()
        app = ConXmlApp(raiz)
        raiz.update()
        return raiz, app
    except Exception:
        try:
            raiz.destroy()
        except Exception:
            pass
        raise


def _esperar(raiz, condicion):
    limite = time.monotonic() + 5
    while not condicion() and time.monotonic() < limite:
        raiz.update()
        time.sleep(.01)
    assert condicion()


def _esperar_geometria_inicial(raiz, app):
    """Esperar al ajuste de arranque de Tk y a los eventos Configure de la raíz."""
    inicio = tk.BooleanVar(master=raiz, value=False)
    raiz.after(250, inicio.set, True)
    _esperar(raiz, lambda: inicio.get() and app._resize_after is None)


def _destruir(raiz):
    try:
        raiz.update()
    except Exception:
        pass
    try:
        raiz.destroy()
    except Exception:
        pass


# ── Lógica pura (sin display) ─────────────────────────────────────────────

def test_tamano_inicial_no_excede_pantalla():
    for sw, sh in [(900, 650), (1024, 768), (1366, 768), (1440, 900), (1920, 1080)]:
        for esc in (1.0, 1.25, 1.5):
            w, h = resp.tamano_inicial(sw, sh, esc)
            assert 0 < w <= int(sw / esc - 40) + 1
            assert 0 < h <= int(sh / esc - 60) + 1


def test_umbrales_compacto():
    assert resp.debe_usar_sidebar_compacto(900) is True
    assert resp.debe_usar_sidebar_compacto(1024) is True
    assert resp.debe_usar_sidebar_compacto(1366) is True
    assert resp.debe_usar_sidebar_compacto(1400) is False
    assert resp.debe_usar_modo_baja_altura(650) is True
    assert resp.debe_usar_modo_baja_altura(768) is True
    assert resp.debe_usar_modo_baja_altura(900) is False


# ── Geometría real ────────────────────────────────────────────────────────

def test_geometria_inicial_no_excede_pantalla(tmp_path, monkeypatch):
    ctk = _requiere_ctk()
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("sin display disponible")
    try:
        raiz.update()
        sw, sh = raiz.winfo_screenwidth(), raiz.winfo_screenheight()
        geo = resp.geometria_inicial(raiz)
        tam = geo.split("+")[0]
        w, h = (int(v) for v in tam.lower().split("x"))
        assert w <= sw
        assert h <= sh
        assert w >= resp.MIN_ANCHO and h >= resp.MIN_ALTO
    finally:
        _destruir(raiz)


def test_pestanas_desplazables_conservan_ancho_al_cambiar_modo(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        raiz.geometry("1451x922")
        raiz.update()

        for ancho, alto in ((900, 650), (1451, 922)):
            app.aplicar_responsive(ancho, alto)
            for clave in ("resumen", "descargas", "ajustes"):
                app.navegar(clave)
                raiz.update()
                pantalla = app._pantallas[clave]
                contenedor = pantalla._contenedor

                # CTkScrollableFrame debe seguir administrado por su Canvas.
                # pack_configure heredado puede sacar el contenido del Canvas
                # y dejarlo angosto/centrado al cambiar el modo adaptable.
                assert contenedor.winfo_manager() == "canvas"
                disponible = pantalla.winfo_width()
                if clave == "ajustes" and pantalla._menu.winfo_ismapped():
                    disponible -= pantalla._menu.winfo_width() + round(18 * resp.escalado_widget(pantalla))
                assert contenedor._parent_frame.winfo_width() >= disponible - 40
    finally:
        _destruir(raiz)


@pytest.mark.skipif(_ESCRITORIO_WINDOWS_CI, reason="El escritorio virtual de CI no admite la geometría física.")
def test_descargas_usa_dos_paneles_y_permite_desplazarse(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        app.cliente_actual = "CLI-1"
        app.navegar("descargas")
        raiz.geometry("1500x900")
        raiz.update()
        pantalla = app._pantallas["descargas"]
        assert pantalla._panel_cred.grid_info()["row"] == pantalla._panel_solicitud.grid_info()["row"]
        assert pantalla._panel_cred.grid_info()["column"] != pantalla._panel_solicitud.grid_info()["column"]

        raiz.geometry("900x650")
        raiz.update()
        assert pantalla._panel_solicitud.grid_info()["row"] > pantalla._panel_cred.grid_info()["row"]
        canvas = pantalla._contenedor._parent_canvas
        assert canvas.yview()[1] < 1.0
        anterior = canvas.yview()[0]
        delta = -120 if sys.platform == "win32" else -1
        pantalla._cliente_lbl.event_generate("<MouseWheel>", delta=delta)
        raiz.update()
        assert canvas.yview()[0] > anterior
        anterior = canvas.yview()[0]
        pantalla._tabla.event_generate("<MouseWheel>", delta=delta)
        raiz.update()
        assert canvas.yview()[0] > anterior
    finally:
        _destruir(raiz)


@pytest.mark.skipif(_ESCRITORIO_WINDOWS_CI, reason="El escritorio virtual de CI no admite la geometría física; validar en una pantalla Windows local.")
def test_sidebar_compacto_y_recuperacion(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        _esperar_geometria_inicial(raiz, app)
        app.aplicar_responsive(900, 800)
        raiz.update()
        assert app.sidebar_compacto is True
        assert app.ancho_sidebar == resp.ANCHO_SIDEBAR_COMPACTO
        assert app._btn_sidebar.winfo_x() + app._btn_sidebar.winfo_width() <= app._cabecera_lateral.winfo_width()
        assert app._botones["admin40"].cget("text").split() == ["Facturas", "XML", "4.0"]
        assert app._botones["pagos"].cget("text") == "Pagos-PPD"
        assert app._botones["nomina"].cget("text") == "Nóminas"
        # Etiquetas breves legibles, no solo emojis.
        for clave in ("resumen", "admin40", "pagos", "nomina", "ajustes"):
            texto = app._botones[clave].cget("text")
            assert len(texto.strip()) >= 3

        # Resolución de la laptop reportada: conserva el sidebar estrecho.
        app.aplicar_responsive(1366, 768)
        raiz.update()
        assert app.sidebar_compacto is True
        assert app.ancho_sidebar == resp.ANCHO_SIDEBAR_COMPACTO

        app.aplicar_responsive(1400, 900)
        raiz.update()
        assert app.sidebar_compacto is False
        assert app.ancho_sidebar == resp.ANCHO_SIDEBAR
        assert "XML 4.0" in app._botones["admin40"].cget("text")
    finally:
        _destruir(raiz)


@pytest.mark.skipif(_ESCRITORIO_WINDOWS_CI, reason="El escritorio virtual de CI no admite la geometría física; validar en una pantalla Windows local.")
@pytest.mark.skipif(_ESCRITORIO_WINDOWS_CI, reason="El escritorio virtual de CI no admite la geometría física; validar en una pantalla Windows local.")
def test_sidebar_se_puede_ocultar_y_recuperar(tmp_path, monkeypatch):
    monkeypatch.setattr("conxml.ui.actualizaciones.Actualizaciones.check", lambda *_: None)
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        app.navegar("admin40")
        raiz.geometry("1200x800")
        raiz.update()
        assert app._btn_sidebar.winfo_viewable() == 1
        assert app._btn_sidebar.master is app._cabecera_lateral
        ancho_con_sidebar = app._contenido.winfo_width()
        assert app.sidebar_visible is True
        assert app._panel_lateral.winfo_manager() == "grid"

        menu = app._btn_sidebar.cget("image")
        app._alternar_grupo("servicios")
        app._btn_sidebar.invoke()
        raiz.update()
        assert not app.sidebar_visible
        assert app._panel_lateral.winfo_viewable()
        assert app._btn_sidebar.cget("image") is app._logo_lateral is not None
        assert app._contenido.winfo_width() > ancho_con_sidebar
        assert app._panel_lateral.winfo_width() <= 70
        assert not app.actualizaciones.button.winfo_viewable()
        app.aplicar_responsive(1450, 900)
        app.avisos_fiscales["cotejo"] = 3
        app.actualizar_avisos_fiscales()
        raiz.update()
        for boton in app._botones.values():
            assert boton.winfo_viewable() and boton.winfo_width() >= 28
            assert not boton.cget("text") and boton.cget("image")
        app._mostrar_ayuda_nav("cotejo")
        assert app._ayuda_nav.cget("text") == "Conciliación SAT (3)"
        app._botones["resumen"].invoke()
        raiz.update()
        assert app._clave_pantalla == "resumen" and not app.sidebar_visible
        app.avisos_fiscales["cotejo"] = 3
        app._btn_sidebar.invoke()
        raiz.update()
        assert app.sidebar_visible
        assert app._btn_sidebar.cget("image") is menu
        assert not app.actualizaciones.button.winfo_viewable()
        assert not app._botones["opinion"].winfo_viewable()
        assert app._botones["cotejo"].cget("text") == "Conciliación SAT (3)"
    finally:
        _destruir(raiz)


def test_selector_clientes_es_ventana_separada_y_abre_contexto(tmp_path, monkeypatch):
    ctk = _requiere_ctk()
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    from conxml.catalog.db import Catalogo
    from conxml.config import Config
    from conxml.ui.app import ConXmlApp, _mostrar_selector_clientes

    ruta_db = Config().db_path
    with Catalogo(ruta_db) as catalogo:
        catalogo.crear_cliente("CLI-01", "Cliente de prueba", "XAXX010101000")

    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("sin display disponible")
    raiz.withdraw()
    try:
        seleccion = []
        selector = _mostrar_selector_clientes(raiz, seleccion.append, ruta_db)
        raiz.update()
        assert selector.winfo_exists()
        assert selector.winfo_viewable() == 1
        assert selector.title() == "ConXml — Seleccionar cliente"
        pantalla = selector.winfo_children()[0]
        pantalla._tabla.selection_set("CLI-01")
        pantalla._entrar()
        raiz.update()
        assert seleccion == ["CLI-01"]

        app = ConXmlApp(raiz, cliente_actual="CLI-01")
        raiz.update()
        assert app._pantalla_actual is app._pantallas["resumen"]
    finally:
        _destruir(raiz)


def test_busqueda_clientes_y_contexto_activo_en_sidebar(tmp_path, monkeypatch):
    ctk = _requiere_ctk()
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    from conxml.catalog.db import Catalogo
    from conxml.config import Config
    from conxml.ui.app import ConXmlApp

    ruta_db = Config().db_path
    with Catalogo(ruta_db) as catalogo:
        catalogo.crear_cliente("CLI-01", "Despacho Norte", "AAA010101AAA")
        catalogo.crear_cliente("CLI-02", "Despacho Sur", "BBB010101BBB")
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("sin display disponible")
    try:
        app = ConXmlApp(raiz, cliente_actual="CLI-01")
        raiz.update()
        assert "Despacho Norte" in app._lbl_cliente.cget("text")

        pantalla = app._pantallas["clientes"]
        pantalla.al_mostrar()
        pantalla._busqueda.set("BBB")
        raiz.update()
        filas = pantalla._tabla.get_children()
        assert filas == ("CLI-02",)
        assert pantalla._lbl_conteo.cget("text") == "1 de 2 clientes"
    finally:
        _destruir(raiz)


def test_boveda_busca_carpeta_externa_y_filtra_origen(tmp_path, monkeypatch):
    ctk = _requiere_ctk()
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    from shutil import copy2
    from conxml.boveda import ocultar_instrucciones_boveda
    from conxml.catalog.db import Catalogo
    from conxml.config import Config
    from conxml.ui.app import ConXmlApp

    ruta_db = Config().db_path
    with Catalogo(ruta_db) as catalogo:
        catalogo.crear_cliente("CLI-01", "Cliente de prueba", "EKU9003173C9")
    externa = tmp_path / "externa"
    externa.mkdir()
    copy2(Path(__file__).parent / "fixtures" / "ingreso_iva.xml", externa / "factura.xml")
    ocultar_instrucciones_boveda(Config())

    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("sin display disponible")
    try:
        app = ConXmlApp(raiz, cliente_actual="CLI-01")
        app.navegar("boveda")
        pantalla = app._pantallas["boveda"]
        _esperar(raiz, lambda: not pantalla._trabajos_carga and pantalla._lote_lista is None)
        pantalla._origen.set(str(externa))
        pantalla._origen_externo = True
        pantalla._actualizar_estado_filtros()
        pantalla._actualizar_lista()
        _esperar(raiz, lambda: not pantalla._trabajos_carga and pantalla._lote_lista is None)
        assert len(pantalla._archivos_actuales) == 1
        assert pantalla._tabla.item(pantalla._tabla.get_children()[0], "values")[0] == "Carpeta"
        # Las carpetas externas se leen completas.
        assert pantalla._combo_anio.cget("state") == "disabled"
        pantalla._anio.set("1900")
        pantalla._mes.set("12")
        pantalla._actualizar_lista()
        _esperar(raiz, lambda: not pantalla._trabajos_carga and pantalla._lote_lista is None)
        assert len(pantalla._archivos_actuales) == 1

        pantalla._direccion.set("Emitidos")
        pantalla._cambiar_origen()
        _esperar(raiz, lambda: not pantalla._trabajos_carga and pantalla._lote_lista is None)
        assert pantalla._combo_anio.cget("state") == "normal"
        assert pantalla._anio.get() == "1900"
        assert pantalla._mes.get() == "12"
    finally:
        _destruir(raiz)


def test_columnas_compartido_con_acciones_y_sin_anadir(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        app.navegar("admin40")
        raiz.update()
        pantalla = app._pantallas["admin40"]
        assert pantalla._barra_tabla.winfo_manager() == "grid"
        assert set(pantalla._filtros) == {"uuid", "rfc", "serie", "folio"}
        assert pantalla._btn_columnas.winfo_parent() == str(pantalla._marco_acciones)
        assert not hasattr(pantalla, "_btn_leer")
        assert pantalla._btn_columnas.winfo_height() <= 32
        assert pantalla._btn_validar.winfo_height() <= 34
        assert pantalla._btn_exportar.winfo_height() <= 34
    finally:
        _destruir(raiz)


def test_baja_altura_oculta_detalles_y_colapsa_totales(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        app.navegar("admin40")
        raiz.update()
        pantalla = app._pantallas["admin40"]
        # Estado amplio: detalles de operación visibles y totales expandidos.
        app.aplicar_responsive(1400, 950)
        app.mostrar_detalles(True, forzar=True)
        pantalla.fijar_totales_colapsados(False)
        raiz.update()
        assert app.detalles_visibles is True
        assert pantalla.totales_colapsados is False

        # Poca altura: se ocultan detalles y se colapsan los totales.
        app.aplicar_responsive(1200, 650)
        raiz.update()
        assert app.baja_altura is True
        assert app.detalles_visibles is False
        assert pantalla.totales_colapsados is True
        assert pantalla._totales_panel._btn_totales.winfo_manager() != ""

        # El usuario puede volver a mostrarlos manualmente.
        app.mostrar_detalles(True)
        pantalla.fijar_totales_colapsados(False)
        raiz.update()
        assert app.detalles_visibles is True
        assert pantalla.totales_colapsados is False

        # Operar en poca altura no reabre los detalles involuntariamente.
        # Reingresar a compacto desde amplio para reactivar el auto-ocultado.
        app.aplicar_responsive(1400, 950)
        raiz.update()
        app.aplicar_responsive(1200, 650)
        raiz.update()
        assert app.detalles_visibles is False
        pantalla._mostrar_detalles_operacion()
        raiz.update()
        assert app.detalles_visibles is False
        # La operación queda marcada sin reabrir paneles automáticamente.
        assert pantalla._detalles_usados is True
    finally:
        _destruir(raiz)


def test_no_pierde_seleccion_ni_datos_al_redimensionar(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        app.navegar("admin40")
        raiz.update()
        pantalla = app._pantallas["admin40"]
        # La carga inicial no debe reemplazar las filas sintéticas de la prueba.
        _esperar(raiz, lambda: not pantalla._tabla_trabajos and pantalla._lote_presentacion is None)
        tabla = pantalla._tabla
        ncols = len(tabla["columns"])
        for i in range(3):
            tabla.insert("", "end", values=tuple(f"v{i}-{j}" for j in range(ncols)))
        raiz.update()
        hijos = list(tabla.get_children())
        tabla.selection_set(hijos[1])
        valores_antes = [tabla.item(h, "values") for h in hijos]
        sel_antes = list(tabla.selection())

        app.aplicar_responsive(900, 650)
        raiz.update()
        app.aplicar_responsive(1440, 900)
        raiz.update()

        hijos_desp = list(tabla.get_children())
        assert len(hijos_desp) == 3
        assert [tabla.item(h, "values") for h in hijos_desp] == valores_antes
        assert list(tabla.selection()) == sel_antes
    finally:
        _destruir(raiz)


@pytest.mark.parametrize("size", [(900, 650), (1024, 768), (1366, 768), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("mode", ["admin40", "pagos", "nomina"])
def test_tabla_altura_minima_y_botones_visibles(tmp_path, monkeypatch, size, mode):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        raiz.geometry(f"{size[0]}x{size[1]}")
        app.navegar(mode)
        app.aplicar_responsive(*size)
        raiz.update()
        try:
            raiz.update()
        except Exception:
            pass
        pantalla = app._pantallas[mode]
        tabla = pantalla._tabla
        cont = pantalla._contenedor
        assert tabla.winfo_manager() == "grid"
        assert cont.winfo_width() > 0
        # Tabla con altura útil mínima en modo compacto.
        assert tabla.winfo_height() >= resp.ALTURA_MIN_TABLA
        # tksheet oculta las barras cuando todo el contenido cabe.
        for barra, vista in ((pantalla._scroll_x, tabla.sheet.MT.xview),
                             (pantalla._scroll_y, tabla.sheet.MT.yview)):
            assert barra.winfo_exists()
            if vista() != (0.0, 1.0):
                assert barra.winfo_manager() != ""
        # Botones dentro del contenedor (no recortados).
        for btn in (pantalla._btn_validar, pantalla._btn_exportar, pantalla._btn_columnas):
            x = btn.winfo_rootx() - raiz.winfo_rootx()
            y = btn.winfo_rooty() - raiz.winfo_rooty()
            w = btn.winfo_width()
            assert x >= 0
            assert x + w <= raiz.winfo_width()
            assert 0 <= y and y + btn.winfo_height() <= raiz.winfo_height()
        # Sin compresión: anchos mínimos y fuentes legibles intactos.
        from conxml.ui import theme as th

        assert th.TAM_TABLA >= 10
        for col in list(tabla["columns"])[:10]:
            assert int(tabla.column(col, "width")) >= 60
    finally:
        _destruir(raiz)


def test_selector_vistas_rep_no_empuja_columnas(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        # Give the controls a real, stable parent width; a fresh Tk root can
        # otherwise report its initial 1-pixel geometry on Windows runners.
        raiz.geometry("900x700")
        raiz.update()
        app.navegar("pagos")
        raiz.update()
        pantalla = app._pantallas["pagos"]
        barra = pantalla._barra_tabla

        app.aplicar_responsive(900, 700)
        raiz.update()
        assert pantalla._combo_vista.winfo_manager() != ""
        assert pantalla._seg_vista.winfo_manager() == ""
        col = pantalla._btn_columnas
        assert col.winfo_x() + col.winfo_width() <= barra.winfo_width() + 4

        app.aplicar_responsive(1440, 900)
        raiz.update()
        assert pantalla._seg_vista.winfo_manager() != ""
        assert pantalla._combo_vista.winfo_manager() == ""
        assert col.winfo_x() + col.winfo_width() <= barra.winfo_width() + 4
    finally:
        _destruir(raiz)


def test_encabezados_envuelven_y_margenes_compactos(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        app.navegar("nomina")
        raiz.update()
        pantalla = app._pantallas["nomina"]
        enc = pantalla._encabezado
        assert int(enc._lbl_sub.cget("wraplength")) >= 200
        enc.ajustar_ancho(400)
        assert int(enc._lbl_sub.cget("wraplength")) <= 400

        app.aplicar_responsive(1400, 900)
        raiz.update()
        assert int(pantalla._contenedor.pack_info()["padx"]) == 16
        app.aplicar_responsive(900, 650)
        raiz.update()
        assert int(pantalla._contenedor.pack_info()["padx"]) == 8
    finally:
        _destruir(raiz)


def test_configure_con_debounce_y_filtrado_hijos(tmp_path, monkeypatch):
    raiz, app = _crear_app(tmp_path, monkeypatch)
    try:
        _esperar_geometria_inicial(raiz, app)
        hijo = app._botones["resumen"]
        # Evento de un hijo: se ignora, sin programar nada.
        app._al_configurar_ventana(types.SimpleNamespace(widget=hijo))
        assert app._resize_after is None
        # Evento de la ventana: se programa con debounce.
        app._al_configurar_ventana(types.SimpleNamespace(widget=app.master))
        assert app._resize_after is not None
        pendiente = app._resize_after
        app._al_configurar_ventana(types.SimpleNamespace(widget=hijo))
        assert app._resize_after == pendiente
        try:
            raiz.after_cancel(app._resize_after)
        except Exception:
            pass
        app._resize_after = None
    finally:
        _destruir(raiz)


@pytest.mark.parametrize("scaling", [1.0, 1.25, 1.5])
@pytest.mark.skipif(_ESCRITORIO_WINDOWS_CI, reason="El escritorio virtual de CI no admite la geometría física; validar en una pantalla Windows local.")
def test_tabla_con_escalado_y_detalles_de_operacion(tmp_path, monkeypatch, scaling):
    # Aislar los callbacks globales de CTk de las ventanas de otras pruebas.
    import subprocess
    import sys

    raiz, _ = _crear_app(tmp_path, monkeypatch)
    _destruir(raiz)
    codigo = """
import customtkinter as ctk
from conxml.ui.app import ConXmlApp
from conxml.ui import responsive as resp
ctk.set_widget_scaling(SCALE)
ctk.set_window_scaling(SCALE)
raiz = ctk.CTk()
try:
    app = ConXmlApp(raiz)
    raiz.geometry('900x650')
    app.navegar('admin40')
    raiz.update()
    app._aplicar_responsive_inicial()
    raiz.update()
    pantalla = app._pantallas['admin40']
    assert app.sidebar_compacto
    pantalla._mostrar_detalles_operacion()
    raiz.update()
    assert not app.detalles_visibles
    assert pantalla._resumen.winfo_manager() == ''
    assert pantalla._tabla.winfo_height() / SCALE >= resp.ALTURA_MIN_TABLA
    pantalla.fijar_totales_colapsados(False)
    app.aplicar_responsive(1200, 650)
    app.aplicar_responsive(1000, 650)
    assert not pantalla.totales_colapsados
finally:
    raiz.destroy()
""".replace("SCALE", repr(scaling))
    resultado = subprocess.run([sys.executable, "-c", codigo], capture_output=True,
                               text=True, timeout=30)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
