"""Reglas compartidas para presentar texto y cantidades en tablas."""
import tkinter.font as tkfont
from tkinter import TclError, ttk

def formato_monto(valor, *, moneda=True):
    """Presenta importes con separador de miles y dos decimales."""
    if valor in (None, ""):
        return ""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    prefijo = "$ " if moneda else ""
    return f"{prefijo}{numero:,.2f}"


def ajustar_columnas(tabla: ttk.Treeview, *, minimo=70, maximo=480):
    """Dimensiona cada columna para que quepan su encabezado y sus valores."""
    try:
        estilo = ttk.Style(tabla)
        nombre = tabla.cget("style") or "Treeview"
        fuente = tkfont.Font(root=tabla, font=estilo.lookup(nombre, "font") or "TkDefaultFont")
        fuente_encabezado = tkfont.Font(
            root=tabla, font=estilo.lookup(nombre + ".Heading", "font") or "TkHeadingFont"
        )
        columnas = tabla["columns"]
        for columna in columnas:
            ancho = fuente_encabezado.measure(tabla.heading(columna, "text")) + 28
            for item in tabla.get_children(""):
                texto = str(tabla.set(item, columna) or "")
                ancho = max(ancho, fuente.measure(texto) + 28)
                if ancho >= maximo:
                    break
            tabla.column(columna, width=max(minimo, min(ancho, maximo)), stretch=False)
    except (TclError, TypeError):
        return
