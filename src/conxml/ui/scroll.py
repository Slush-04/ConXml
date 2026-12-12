"""Desplazamiento de páginas largas sin interferir con sus tablas.

La barra es propia, no `ttk` ni `CTkScrollbar`: delgada, redondeada y del color
del tema, y solo aparece cuando el contenido no cabe. Dibujarla directamente
evita el `update_idletasks` que `CTkScrollbar` ejecuta desde el callback del
Canvas y que puede reentrar en la redistribución de la página.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

from conxml.ui import theme as th


class BarraDesplazable(tk.Canvas):
    """Barra integrada al tema que se oculta cuando todo el contenido es visible.

    Mantiene su carril en el grid para no reflowar la página; cuando no hace
    falta desplazar, el carril queda del color del fondo y sin indicador.
    """

    GROSOR = th.SCROLL_GROSOR
    MARGEN = 4
    LARGO_MINIMO = 24

    def __init__(self, master, canvas, *, orient="vertical", fondo,
                 color=None, color_hover=None):
        self._canvas = canvas
        self._vertical = orient == "vertical"
        oscuro = self._es_oscuro(fondo)
        self._color = color or (th.SCROLL_THUMB_OSCURO if oscuro else th.SCROLL_THUMB)
        self._color_hover = color_hover or (
            th.SCROLL_THUMB_OSCURO_HOVER if oscuro else th.SCROLL_THUMB_HOVER)
        super().__init__(
            master, highlightthickness=0, bd=0, bg=fondo,
            width=self.GROSOR if self._vertical else 1,
            height=1 if self._vertical else self.GROSOR,
        )
        self._inicio = 0.0
        self._fin = 1.0
        self._rango = (0.0, 0.0)
        self._visible = True
        self._arrastrando = False
        self._desfase = 0.0
        self._pendiente = None
        self._thumb = None
        self.bind("<Configure>", lambda _e: self._programar())
        self.bind("<Button-1>", self._al_pulsar)
        self.bind("<B1-Motion>", self._al_arrastrar)
        self.bind("<ButtonRelease-1>", self._al_soltar)
        self.bind("<Enter>", lambda _e: self._resaltar(True))
        self.bind("<Leave>", lambda _e: self._resaltar(False))

    @staticmethod
    def _es_oscuro(color) -> bool:
        try:
            valor = color.lstrip("#")
            if len(valor) != 6:
                return False
            r, g, b = (int(valor[i:i + 2], 16) for i in (0, 2, 4))
        except (AttributeError, ValueError):
            return False
        return 0.299 * r + 0.587 * g + 0.114 * b < 128

    # API compatible con las barras de Tk (equivale a canvas.yview()).
    def get(self):
        return self._canvas.yview() if self._vertical else self._canvas.xview()

    def set(self, first, last):
        try:
            inicio, fin = float(first), float(last)
        except (TypeError, ValueError):
            return
        if (inicio, fin) == (self._inicio, self._fin):
            return
        self._inicio, self._fin = inicio, fin
        self._programar()

    def revisar(self):
        """Recalcula visibilidad y dibujo tras cambios de geometría externos."""
        self._programar()

    def _programar(self):
        # Diferido: el callback del Canvas no debe reorganizar la página a mitad
        # del dibujado; después de idle no hay riesgo de reentrada.
        if self._pendiente is not None or not self.winfo_exists():
            return
        self._pendiente = self.after_idle(self._aplicar)

    def _aplicar(self):
        self._pendiente = None
        if not self.winfo_exists():
            return
        # El carril permanece en el grid: quitarlo y volverlo a poner hace que
        # Tk reflowe el contenido y puede entrar en un bucle de geometría.
        # Sin contenido que desplazar el carril queda del color del fondo, es
        # decir, invisible, y no se dibuja ningún indicador.
        self._visible = self._fin - self._inicio < 0.9999
        self._redibujar()

    def _redibujar(self):
        if not self.winfo_exists():
            return
        self.delete("all")
        self._thumb = None
        if not self._visible:
            return
        largo = self.winfo_height() if self._vertical else self.winfo_width()
        grosor = self.winfo_width() if self._vertical else self.winfo_height()
        if largo <= 1 or grosor <= 1:
            return
        margen = self.MARGEN
        disponible = max(1, largo - 2 * margen)
        inicio = margen + self._inicio * disponible
        fin = margen + self._fin * disponible
        if fin - inicio < self.LARGO_MINIMO:
            centro = (inicio + fin) / 2
            inicio = max(margen, centro - self.LARGO_MINIMO / 2)
            fin = min(largo - margen, inicio + self.LARGO_MINIMO)
            inicio = max(margen, fin - self.LARGO_MINIMO)
        self._rango = (inicio, fin)
        centro = grosor / 2
        ancho_linea = max(2, grosor - 4)
        if self._vertical:
            self._thumb = self.create_line(
                centro, inicio, centro, fin, width=ancho_linea,
                capstyle="round", fill=self._color)
        else:
            self._thumb = self.create_line(
                inicio, centro, fin, centro, width=ancho_linea,
                capstyle="round", fill=self._color)

    def _resaltar(self, activo):
        if self._thumb is not None and self.winfo_exists():
            self.itemconfigure(
                self._thumb, fill=self._color_hover if activo else self._color)

    def _al_pulsar(self, event):
        if self._thumb is None:
            return
        posicion = event.y if self._vertical else event.x
        inicio, fin = self._rango
        if inicio <= posicion <= fin:
            self._desfase = posicion - inicio
        else:
            self._desfase = (fin - inicio) / 2
        self._arrastrando = True
        self._desplazar_a(posicion)

    def _al_arrastrar(self, event):
        if self._arrastrando:
            self._desplazar_a(event.y if self._vertical else event.x)

    def _al_soltar(self, _event):
        self._arrastrando = False

    def _desplazar_a(self, posicion):
        largo = self.winfo_height() if self._vertical else self.winfo_width()
        disponible = max(1, largo - 2 * self.MARGEN)
        fraccion = (posicion - self._desfase - self.MARGEN) / disponible
        fraccion = min(max(fraccion, 0.0), 1.0)
        mover = self._canvas.yview_moveto if self._vertical else self._canvas.xview_moveto
        mover(fraccion)

    def destroy(self):
        if self._pendiente is not None:
            try:
                self.after_cancel(self._pendiente)
            except (tk.TclError, ValueError):
                pass
            self._pendiente = None
        super().destroy()


class PaginaDesplazable(ctk.CTkScrollableFrame):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # CTk crea su propia barra; se sustituye por una integrada al tema que
        # se oculta cuando el contenido cabe.
        self._barra_scroll = BarraDesplazable(
            self._parent_frame,
            self._parent_canvas,
            orient=self._orientation,
            fondo=self._parent_canvas.cget("bg"),
        )
        self._parent_canvas.configure(**{
            'xscrollcommand' if self._orientation == 'horizontal' else 'yscrollcommand':
                self._barra_scroll.set,
        })
        self._create_grid()
        self._resto_touchpad_y = 0
        self._binding_touchpad = None
        if self.tk.call('info', 'commands', 'tk::PreciseScrollDeltas'):
            ventana = self.winfo_toplevel()
            # El tag de la ventana recibe también los gestos sobre las tarjetas
            # y sus controles. Las tablas consumen primero sus propios eventos.
            identificador = tk.Misc.bind(ventana, '<TouchpadScroll>', self._desplazar_touchpad, add='+')
            self._binding_touchpad = (ventana, identificador)

    def _create_grid(self):
        super()._create_grid()
        if hasattr(self, '_barra_scroll'):
            posicion = self._scrollbar.grid_info()
            self._scrollbar.grid_remove()
            self._barra_scroll.grid(**posicion)
            self._barra_scroll.revisar()

    def _puede_desplazar(self, event) -> bool:
        # La rueda sobre una tabla desplaza sus filas; fuera de ella desplaza
        # la página completa, incluso si el puntero está sobre una tarjeta.
        if isinstance(event.widget, ttk.Scrollbar):
            return False
        if isinstance(event.widget, ttk.Treeview) and event.widget.yview() != (0.0, 1.0):
            return False
        if not self._check_if_valid_scroll(event.widget):
            return False
        return self._parent_canvas.yview() != (0.0, 1.0)

    def _desplazar_touchpad(self, event):
        if not self._puede_desplazar(event):
            return
        try:
            _, delta_y = self.tk.call('tk::PreciseScrollDeltas', int(event.delta))
            delta_y = float(delta_y)
        except (tk.TclError, TypeError, ValueError):
            return
        if not delta_y:
            return
        # Los deltas están en píxeles; conservar el resto permite responder
        # a movimientos pequeños sin convertir cada evento en un salto grande.
        self._resto_touchpad_y -= delta_y
        incremento = float(self._parent_canvas.cget('yscrollincrement')) or 1
        pasos = int(self._resto_touchpad_y / incremento)
        if pasos:
            self._resto_touchpad_y -= pasos * incremento
            self._parent_canvas.yview_scroll(pasos, 'units')
        return 'break'

    def _mouse_wheel_all(self, event) -> None:
        if not self._puede_desplazar(event):
            return
        canvas = self._parent_canvas
        if sys.platform == "darwin":
            pasos = -int(event.delta * 3)
        elif sys.platform.startswith("win"):
            pasos = -int(event.delta / 120 * 3)
        else:
            pasos = -3 if event.num == 4 else 3
        if pasos:
            canvas.yview_scroll(pasos, "units")

    def destroy(self):
        if self._binding_touchpad is not None:
            ventana, identificador = self._binding_touchpad
            try:
                tk.Misc.unbind(ventana, '<TouchpadScroll>', identificador)
            except tk.TclError:
                pass
            self._binding_touchpad = None
        super().destroy()
