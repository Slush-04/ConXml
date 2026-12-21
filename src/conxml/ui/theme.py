"""Sistema visual de ConXml sobre CustomTkinter.

Tokens de color sólidos (strings simples), sin transparencias ni tuplas de modo.
La aplicación funciona en modo Claro ("Light") fijo.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk


# Tipografía
FUENTE = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
FUENTE_MONO = "Menlo" if sys.platform == "darwin" else "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"

TAM_H1 = 24
TAM_H2 = 16
TAM_H3 = 14
TAM_BODY = 13
TAM_NOTA = 12
TAM_TABLA = 10

# Alias compatibles
TAM_VALOR = TAM_H1
TAM_TITULO = TAM_H2
TAM_BASE = TAM_BODY

# Superficies y controles
RADIO_PANEL = 8
RADIO_TARJETA = RADIO_PANEL
RADIO_BOTON = 8
RADIO_CAMPO = 6
RADIO_BADGE = 50
RADIO_GRUPO = 8
RADIO_BORDE = 2
ALTO_CONTROL = 32

FONDO = "#F2F4F7"
FONDO_TARJETA = "#FFFFFF"
FONDO_SIDEBAR = FONDO_TARJETA
FONDO_TABLA = FONDO_TARJETA
FONDO_ENTRADA = "#F4F6F9"

TEXTO = "#172233"
TEXTO_SECUNDARIO = "#526175"
TEXTO_DISABLED = "#616F82"
SUBTEXTO = TEXTO_SECUNDARIO

BORDE = "#DFE5EC"
BORDE_TARJETA = BORDE
BORDE_SUAVE = "#ECF0F5"
BORDE_CONTROL = "#C6D0DD"
BORDE_CASILLA = "#8999B0"
BORDE_FOCUS = "#2266CF"

# El azul señala la selección, el foco y el progreso.
PRIMARIO = "#1B5CBB"
PRIMARIO_HOVER = "#154993"
PRIMARIO_FONDO = "#E8F1FF"
PRIMARIO_TEXTO = "#164C9C"
ACCION = "#192738"
ACCION_HOVER = "#304661"
ACCION_DISABLED = "#657489"
SECUNDARIO_HOVER = "#EFF4FA"

# Navegación lateral
SIDEBAR_FONDO = FONDO_SIDEBAR
SIDEBAR_TEXTO = "#435269"
SIDEBAR_HOVER = "#F1F4F8"
SIDEBAR_ACTIVO = "#E6ECF4"
SIDEBAR_TEXTO_ACTIVO = TEXTO
SIDEBAR_ACENTO = PRIMARIO

# Estatus SAT y alertas
VERDE = "#087458"
VERDE_FONDO = "#E7F7EF"
ROJO = "#B52F42"
ROJO_FONDO = "#FFF0F1"
AMBAR = "#925305"
AMBAR_FONDO = "#FFF6E3"
GRIS = TEXTO_SECUNDARIO
GRIS_FONDO = FONDO

PASO = 4

# Barras de desplazamiento (integradas, se ocultan cuando no se necesitan)
SCROLL_GROSOR = 10
SCROLL_THUMB = "#C3CCD8"
SCROLL_THUMB_HOVER = "#8999B0"
SCROLL_THUMB_OSCURO = "#3C4A69"
SCROLL_THUMB_OSCURO_HOVER = "#556487"

TONOS = {
    "verde": (VERDE, VERDE_FONDO),
    "rojo": (ROJO, ROJO_FONDO),
    "ambar": (AMBAR, AMBAR_FONDO),
    "gris": (GRIS, GRIS_FONDO),
    "azul": (PRIMARIO, PRIMARIO_FONDO),
}


def configurar_ctk() -> None:
    """Configura CTK: apariencia fija Light y tema de color azul."""
    ctk.set_appearance_mode("Light")
    ctk.set_default_color_theme("blue")
    tema = ctk.ThemeManager.theme
    for nombre in ("CTk", "CTkToplevel"):
        tema[nombre]["fg_color"] = FONDO
    tema["CTkFrame"].update(fg_color=FONDO_TARJETA, top_fg_color=FONDO_ENTRADA,
                            border_color=BORDE, corner_radius=RADIO_PANEL)
    tema["CTkLabel"]["text_color"] = TEXTO
    for nombre in ("CTkEntry", "CTkComboBox"):
        tema[nombre].update(fg_color=FONDO_TARJETA, border_color=BORDE_CONTROL,
                            border_width=1, text_color=TEXTO, corner_radius=RADIO_CAMPO)
    tema["CTkEntry"]["placeholder_text_color"] = TEXTO_SECUNDARIO
    tema["CTkComboBox"].update(button_color=BORDE_CONTROL, button_hover_color="#A9BDD7")
    tema["CTkOptionMenu"].update(fg_color=FONDO_TARJETA, text_color=TEXTO,
                                 button_color=BORDE_CONTROL, button_hover_color=BORDE,
                                 corner_radius=RADIO_CAMPO)
    tema["CTkButton"].update(fg_color=ACCION, hover_color=ACCION_HOVER,
                             text_color="#FFFFFF", corner_radius=RADIO_BOTON)
    tema["CTkCheckBox"].update(fg_color=PRIMARIO, hover_color=PRIMARIO_HOVER,
                              text_color=TEXTO, border_color=BORDE_CASILLA, border_width=2, corner_radius=5)
    tema["CTkProgressBar"].update(fg_color=BORDE, progress_color=PRIMARIO)
    tema["CTkScrollbar"].update(button_color=SCROLL_THUMB, button_hover_color=SCROLL_THUMB_HOVER)
    tema["CTkSegmentedButton"].update(fg_color=BORDE, selected_color=FONDO_TARJETA,
                                      selected_hover_color=FONDO_ENTRADA, text_color=TEXTO,
                                      unselected_color=BORDE, unselected_hover_color=BORDE_SUAVE)
    tema["DropdownMenu"].update(fg_color=FONDO_TARJETA, hover_color=PRIMARIO_FONDO, text_color=TEXTO)
    tema["CTkFont"].update(family=FUENTE, size=TAM_BODY)


def _marcar_foco(evento):
    """Resalta solo el contorno del campo CTk que contiene la entrada nativa."""
    campo = getattr(evento.widget, "master", None)
    if not isinstance(campo, (ctk.CTkEntry, ctk.CTkComboBox)):
        return
    if evento.type == tk.EventType.FocusIn:
        if campo.cget("border_color") == BORDE_CONTROL:
            campo.configure(border_color=BORDE_FOCUS)
    elif campo.cget("border_color") == BORDE_FOCUS:
        campo.configure(border_color=BORDE_CONTROL)


def configurar_tablas(master) -> None:
    """Tablas coherentes con CTk, también en selectores y diálogos."""
    # El selector de cliente y la ventana principal comparten intérprete.
    if not getattr(master, "_foco_conxml", False):
        for evento in ("<FocusIn>", "<FocusOut>"):
            master.bind_class("Entry", evento, _marcar_foco, add="+")
        master._foco_conxml = True
    estilo = ttk.Style(master)
    if estilo.theme_use() != "clam":
        estilo.theme_use("clam")
    for nombre in ("Treeview", "Tabla.Treeview", "Solicitudes.Treeview"):
        estilo.configure(nombre, background=FONDO_TABLA, fieldbackground=FONDO_TABLA,
                         foreground=TEXTO, borderwidth=0, relief="flat", rowheight=27,
                         font=(FUENTE, TAM_TABLA))
        estilo.configure(nombre + ".Heading", background=FONDO_TABLA,
                         foreground=TEXTO_SECUNDARIO, relief="flat", borderwidth=0,
                         padding=(8, 6), font=(FUENTE, TAM_TABLA, "bold"))
        estilo.map(nombre, background=[("selected", PRIMARIO_FONDO)],
                   foreground=[("selected", PRIMARIO_TEXTO)])
        estilo.map(nombre + ".Heading", background=[("active", BORDE_SUAVE)])
    estilo.configure("Clientes.Treeview", background=FONDO_TABLA, fieldbackground=FONDO_TABLA,
                     foreground=TEXTO, borderwidth=0, relief="flat", rowheight=25,
                     font=(FUENTE, TAM_TABLA))
    estilo.configure("Clientes.Treeview.Heading", background=FONDO_TABLA,
                     foreground=TEXTO_SECUNDARIO, relief="flat", borderwidth=0,
                     padding=(8, 5), font=(FUENTE, TAM_TABLA, "bold"))
    estilo.map("Clientes.Treeview", background=[("selected", PRIMARIO_FONDO)],
               foreground=[("selected", PRIMARIO_TEXTO)])
    estilo.map("Clientes.Treeview.Heading", background=[("active", BORDE_SUAVE)])
    estilo.configure("TScrollbar", background=SCROLL_THUMB, troughcolor=FONDO_ENTRADA,
                     bordercolor=FONDO_ENTRADA, lightcolor=SCROLL_THUMB, darkcolor=SCROLL_THUMB,
                     arrowcolor=TEXTO_SECUNDARIO, borderwidth=0, arrowsize=12,
                     relief="flat", gripcount=0)
    estilo.map("TScrollbar", background=[("pressed", TEXTO_SECUNDARIO), ("active", SCROLL_THUMB_HOVER)])
    estilo.configure("Treeview", bordercolor=BORDE, lightcolor=BORDE, darkcolor=BORDE)
    estilo.configure("TFrame", background=FONDO)
    estilo.configure("TLabel", background=FONDO, foreground=TEXTO)
    estilo.configure("TButton", background=FONDO_TARJETA, foreground=TEXTO, bordercolor=BORDE_CONTROL,
                     lightcolor=FONDO_TARJETA, darkcolor=FONDO_TARJETA, relief="flat")
    estilo.map("TButton", background=[("pressed", BORDE), ("active", SECUNDARIO_HOVER)])
    estilo.map("TEntry", bordercolor=[("focus", BORDE_FOCUS)])
