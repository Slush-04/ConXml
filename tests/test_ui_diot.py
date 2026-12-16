import tkinter as tk
from decimal import Decimal
from types import SimpleNamespace

import pytest


def test_diot_conserva_seleccion_y_totales_al_cambiar_tamano():
    ctk = pytest.importorskip("customtkinter")
    from conxml.diot import Proveedor
    from conxml.ui.pantalla_diot import PantallaDiot

    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla disponible")
    try:
        panel = PantallaDiot(raiz, SimpleNamespace(cliente_actual="demo"))
        panel.pack(fill="both", expand=True)
        panel.al_mostrar()
        assert panel.exportar.cget("state") == "disabled"
        panel.periodo = panel.anio.get() + "-" + panel.mes.get()
        panel.rfc, panel.cancelados = "DEMO", 0
        panel.datos = [Proveedor("ABC010101AA1", montos={22: Decimal("123.50")})]
        panel.refrescar()
        panel.tabla.selection_set("0")
        for tamano in ("1100x740", "600x500", "900x670"):
            raiz.geometry(tamano)
            raiz.update()
            assert panel.tabla.selection() == ("0",)
            assert panel.tabla.winfo_height() > 70
            assert panel.comparar.winfo_ismapped()
            assert panel.revisar.cget("state") == "normal"
            assert panel.metricas[2].lbl_valor.cget("text") == "$ 124"
        assert panel.resumen.winfo_ismapped()
    finally:
        raiz.destroy()
