"""Configuración con Tk real, dos clientes temporales y sin servicios externos."""
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
from unittest.mock import Mock

import customtkinter as ctk
import pytest

from conxml import estado_local
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.config import Config
from conxml.sat.periodicas import planes
from conxml.ui import pantalla_ajustes as ajustes, periodicidad_sat, theme as th
from conxml.ui.responsive import escalado_widget


@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path / "datos"))
    monkeypatch.setattr(periodicidad_sat, "instalar", Mock())
    monkeypatch.setattr(periodicidad_sat, "revocar", Mock())
    monkeypatch.setattr(periodicidad_sat, "autorizar", Mock())
    monkeypatch.setattr(ajustes.messagebox, "showerror", Mock())
    monkeypatch.setattr(ajustes.messagebox, "showwarning", Mock())
    monkeypatch.setattr(ajustes.messagebox, "showinfo", Mock())
    monkeypatch.setattr(ajustes.messagebox, "askyesno", Mock(return_value=False))
    th.configurar_ctk()
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    errores = []
    root.report_callback_exception = lambda *args: errores.append(args)
    root.geometry("960x650")

    def ejecutar(trabajo, presentar, *args, **kwargs):
        presentar(trabajo())
        return True

    app = SimpleNamespace(
        db_path=Config().db_path, cliente_actual="A", detalles_visibles=False,
        _ocupada=False, ejecutar=ejecutar, guardar_sesion=Mock(), registro=Mock(),
        mostrar_detalles=Mock(), actualizar_resumen=Mock(), recargar_datos_locales=Mock(),
    )
    try:
        with Catalogo(app.db_path) as cat:
            cat.crear_cliente("A", "Estudio Norte", "EKU9003173C9")
            cat.crear_cliente("B", "Estudio Sur", "ABC010101AA1")
            importar_carpeta(cat, Path(__file__).parent / "fixtures", "A")
        pantalla = ajustes.PantallaAjustes(root, app)
        pantalla.pack(fill="both", expand=True)
        pantalla.al_mostrar()
        root.update()
        yield pantalla
    finally:
        root.destroy()
    assert not errores


def boton(panel, texto):
    return next(b for b in panel.botones if b.cget("text") == texto)


def test_cambio_de_escala_muestra_una_sola_navegacion(panel, monkeypatch):
    panel.mostrar_periodicidad_sat()
    panel._periodicidad_sat._hora.set("14:30")
    for escala in (1.0, 1.25, 1.5, 1.0):
        # Aplicar la escala solo a esta ventana, sin tocar otras instancias de Tk.
        monkeypatch.setattr(ctk.ScalingTracker, "widget_scaling", escala)
        ctk.ScalingTracker.update_scaling_callbacks_for_window(panel.master)
        panel.master.update()
        assert bool(panel._menu.winfo_viewable()) == (escala == 1.0)
        assert bool(panel._selector.winfo_viewable()) == (escala != 1.0)
        assert panel._periodicidad_sat.winfo_viewable()
        assert panel._periodicidad_sat._hora.get() == "14:30"


def test_navegacion_adaptable_conserva_borradores(panel, tmp_path):
    root = panel.master
    assert panel._seccion == "general"
    assert panel._menu.winfo_viewable()
    assert not panel._selector.winfo_viewable()
    assert not panel.btn_vaciar.winfo_viewable()
    panel._navegacion["descargas"].invoke()
    panel._carpeta_sat.set(str(tmp_path / "destino"))
    panel.mostrar_periodicidad_sat()
    sat = panel._periodicidad_sat
    sat._frecuencia.set("Mensual")
    root.update()
    panel._contenedor._parent_canvas.yview_moveto(1)
    root.geometry("640x440")
    root.update()
    selector = panel._selector
    assert not panel._menu.winfo_viewable() and selector.winfo_viewable()
    assert selector.get() == "Cliente activo  ·  Programación SAT"
    assert sat._bloque_revision.grid_info()["row"] == 1
    opciones = selector.cget("values")
    assert [opcion.split("  ·  ")[0] for opcion in opciones] == ["Este equipo"] * 4 + ["Cliente activo"]
    for opcion in opciones:
        selector.cget("command")(opcion)
        root.update()
        visibles = [k for k, v in panel._secciones.items() if v.winfo_viewable()]
        assert visibles == [panel._opciones[opcion]]
        assert panel._contenedor._parent_canvas.yview()[0] == 0
        assert bool(panel.btn_vaciar.winfo_viewable()) == (visibles == ["almacenamiento"])
    root.geometry("1230x740")
    root.update()
    assert panel._menu.winfo_viewable() and not selector.winfo_viewable()
    assert sat.winfo_viewable() and sat._frecuencia.get() == "Mensual"
    if sat._formulario.winfo_width() / escalado_widget(sat) >= 860:
        assert sat._bloque_revision.grid_info()["column"] == 1
        assert sat._bloque_envio.winfo_y() == sat._bloque_revision.winfo_y()
    assert panel._carpeta_sat.get() == str(tmp_path / "destino")
    assert not planes(Config()) and not Config().opciones_descarga_sat


def test_preferencias_y_destino_invalido(panel, monkeypatch, tmp_path):
    panel.chk_limpiar.toggle()
    panel.mostrar_seccion("respaldos")
    panel.chk_respaldo.toggle()
    panel.mostrar_seccion("descargas")
    assert estado_local.cargar()["limpiar_al_leer"] is True
    assert estado_local.cargar()["respaldo_al_cerrar"] is False
    panel._carpeta_sat.set("relativa")
    boton(panel, "Guardar destino y modo").invoke()
    ajustes.messagebox.showerror.assert_called_once()
    assert not Config().opciones_descarga_sat
    destino = tmp_path / "boveda"
    monkeypatch.setattr(ajustes.filedialog, "askdirectory", lambda **kw: str(destino))
    boton(panel, "Elegir carpeta…").invoke()
    boton(panel, "Guardar destino y modo").invoke()
    assert Config().carpeta_boveda == destino.resolve()
    assert panel._estado_destino_sat.winfo_manager()
    panel._carpeta_sat.set("otra")
    assert not panel._estado_destino_sat.winfo_manager()
    assert Config().carpeta_boveda == destino.resolve()


def test_respaldo_y_vaciado_solo_tras_confirmacion(panel, monkeypatch, tmp_path):
    archivo = tmp_path / "copia.cxbackup"
    monkeypatch.setattr(ajustes.filedialog, "asksaveasfilename", lambda **kw: str(archivo))
    monkeypatch.setattr(ajustes.filedialog, "askopenfilename", lambda **kw: str(archivo))
    monkeypatch.setattr(ajustes.simpledialog, "askstring", lambda *a, **kw: "solo-para-esta-prueba")
    abrir = Mock()
    monkeypatch.setattr(ajustes, "abrir_local", abrir)
    panel.mostrar_seccion("respaldos")
    boton(panel, "Crear respaldo…").invoke()
    assert archivo.exists()
    panel.app.guardar_sesion.assert_called_once()
    panel.mostrar_seccion("almacenamiento")
    boton(panel, "Abrir datos locales").invoke()
    abrir.assert_called_once_with(Config().base)
    inicial = int(panel._cifras["comprobantes"].cget("text"))
    assert inicial > 0
    panel.btn_vaciar.invoke()
    confirmar = ajustes.messagebox.askyesno
    assert "todos los clientes" in confirmar.call_args.args[1]
    assert confirmar.call_args.kwargs["default"] == "no"
    with Catalogo(panel.app.db_path) as cat:
        assert cat.contar("comprobantes") == inicial
    confirmar.return_value = True
    panel.btn_vaciar.invoke()
    panel.app.actualizar_resumen.assert_called_once()
    assert all(etiqueta.cget("text") == "0" for etiqueta in panel._cifras.values())
    with Catalogo(panel.app.db_path) as cat:
        assert cat.contar("comprobantes") == 0
        assert cat.obtener_cliente("B")
    assert panel.resumen.winfo_manager()
    panel.al_alternar_detalles(False)
    assert not panel.resumen.winfo_manager()
    panel.mostrar_seccion("respaldos")
    boton(panel, "Restaurar respaldo…").invoke()
    panel.app.recargar_datos_locales.assert_called_once()
    with Catalogo(panel.app.db_path) as cat:
        assert cat.contar("comprobantes") == inicial
    ajustes.messagebox.showerror.assert_not_called()


def test_programacion_y_autorizacion_aisladas_por_cliente(panel):
    estado_local.guardar({"sat_autorizados": ["A"]})
    panel.mostrar_periodicidad_sat()
    panel.al_mostrar()
    sat = panel._periodicidad_sat
    assert sat._cliente_lbl.cget("text") == "Estudio Norte"
    assert "EKU9003173C9" in sat._rfc_lbl.cget("text")
    assert sat._btn_revocar.cget("state") == "normal"
    sat._activo.set(True)
    sat._frecuencia.set("Mensual")
    sat._hora.set("15:45")
    sat._direccion.set("Recibidas")
    sat._tipo.set("Pago")
    sat._intervalo.set("Cada 2 horas")
    sat._inicio.set("09:15")
    sat._fin.set("17:30")
    sat._btn_guardar.invoke()
    periodicidad_sat.instalar.assert_called_once()
    plan = planes(Config())["A"]
    assert plan["activo"] and plan["direccion"] == "Recibidos" and plan["tipo"] == "P"
    assert plan["solicitar"] == {"frecuencia": "Mensual", "hora": "15:45"}
    assert plan["revisar"] == {"cada": 2, "inicio": "09:15", "fin": "17:30"}
    assert "Próxima solicitud" in sat._estado.cget("text")
    panel.app.cliente_actual = "B"
    panel.al_mostrar()
    assert sat._cliente_lbl.cget("text") == "Estudio Sur"
    assert sat._frecuencia.get() == "Semanal" and not sat._activo.get()
    assert sat._btn_revocar.cget("state") == "disabled"
    assert sat._insignia.cget("text") == "Sin autorización"
    panel.app.cliente_actual = None
    panel.al_mostrar()
    assert not sat._formulario.winfo_manager()
    assert not sat._insignia.winfo_manager()
    assert all(b.cget("state") == "disabled" for b in sat.botones)
    panel.app.cliente_actual = "A"
    panel.al_mostrar()
    panel.master.update()
    assert sat._insignia.winfo_viewable() and sat._formulario.winfo_viewable()
    assert sat._frecuencia.get() == "Mensual"
    sat._btn_revocar.invoke()
    periodicidad_sat.revocar.assert_called_once_with(Config(), "A")
    assert not estado_local.cargar()["sat_autorizados"]
    assert sat._btn_revocar.cget("state") == "disabled"
    ajustes.messagebox.showerror.assert_not_called()


def test_autorizacion_independiente_del_horario_y_respuestas_tardias(panel, monkeypatch, tmp_path):
    cer, llave = tmp_path / "prueba.cer", tmp_path / "prueba.key"
    monkeypatch.setattr(periodicidad_sat, "archivos_guardados", lambda *_: (cer, llave))
    panel.mostrar_periodicidad_sat()
    sat = panel._periodicidad_sat
    sat._btn_autorizar.invoke()
    panel.master.update()
    dialogo = next(hijo for hijo in sat.winfo_children() if isinstance(hijo, ctk.CTkToplevel))
    contenido = next(hijo for hijo in dialogo.winfo_children() if isinstance(hijo, ctk.CTkFrame))
    entrada = next(hijo for hijo in contenido.winfo_children() if isinstance(hijo, ctk.CTkEntry))
    guardar = next(hijo for hijo in contenido.winfo_children() if isinstance(hijo, ctk.CTkButton))
    entrada.insert(0, "simulada")
    guardar.invoke()
    periodicidad_sat.autorizar.assert_called_once_with(
        Config(), "A", "EKU9003173C9", str(cer), str(llave), "simulada")
    assert not planes(Config())
    assert sat._insignia.cget("text") == "e.firma autorizada"
    panel.app.ejecutar = Mock()
    sat._btn_revocar.invoke()
    trabajo, presentar, _ = panel.app.ejecutar.call_args.args
    al_error = panel.app.ejecutar.call_args.kwargs["al_error"]
    panel.app.cliente_actual = "B"
    panel.al_mostrar()
    texto = sat._estado.cget("text")
    al_error(RuntimeError())
    assert sat._estado.cget("text") == texto
    assert "Cliente A" in ajustes.messagebox.showerror.call_args.args[1]
    presentar(trabajo())
    assert sat._estado.cget("text") == texto
    assert sat._btn_revocar.cget("state") == "disabled"
    assert not estado_local.cargar()["sat_autorizados"]
