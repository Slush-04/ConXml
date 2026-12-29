"""Componentes reutilizables de la interfaz ConXml sobre CustomTkinter (Fluent Empresarial)."""
from __future__ import annotations

from time import monotonic
import tkinter as tk
import customtkinter as ctk

from conxml.ui import theme as th
from conxml.ui import responsive as resp

PASO = th.PASO


def ajustar_ancho_disponible(widget, padre, margen: int = 64) -> None:
    """Mantiene un contenido desplazable tan ancho como el área útil de su página."""
    def ajustar(_event=None) -> None:
        try:
            escala = resp.escalado_widget(widget)
            ancho = int(padre.winfo_width() / escala) - margen
            if ancho > 100 and ancho != getattr(widget, "_ancho_disponible_aplicado", None):
                widget.configure(width=ancho)
                widget._ancho_disponible_aplicado = ancho
        except (AttributeError, tk.TclError, TypeError, ValueError):
            pass

    padre.bind("<Configure>", ajustar, add="+")
    widget.bind("<Map>", ajustar, add="+")
    try:
        padre.after_idle(ajustar)
    except tk.TclError:
        pass


class PanelCard(ctk.CTkFrame):
    """Panel contenedor con estilo Fluent: fondo blanco sólido, borde de 1px."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        *,
        fondo: str = th.FONDO_TARJETA,
        border_width: int = 1,
        border_color: str = th.BORDE,
        corner_radius: int = th.RADIO_TARJETA,
        **kwargs,
    ) -> None:
        super().__init__(
            parent,
            fg_color=fondo,
            border_width=border_width,
            border_color=border_color,
            corner_radius=corner_radius,
            **kwargs,
        )


# Alias para retrocompatibilidad
Card = PanelCard
PanelVidrio = PanelCard


class _BotonAccion(ctk.CTkButton):
    """Transición breve de color. CTk conserva el clic, el comando y el tamaño."""

    def __init__(self, parent, *, fg_color, fondo_inactivo, **kwargs):
        self._reposo = fg_color
        self._inactivo = fondo_inactivo
        self._transicion = None
        fondo = fondo_inactivo if kwargs.get("state") == tk.DISABLED else fg_color
        super().__init__(parent, fg_color=fondo, hover=False, **kwargs)
        # Escuchar al marco evita reiniciar el efecto al cruzar el icono y el texto.
        tk.Misc.bind(self, "<Enter>", lambda _: self._animar(self.cget("hover_color")), add="+")
        tk.Misc.bind(self, "<Leave>", lambda _: self._animar(self._reposo), add="+")
        self.bind("<Button-1>", self._pulsar, add="+")

    def _cancelar(self):
        if self._transicion is not None:
            self.after_cancel(self._transicion)
            self._transicion = None

    def _pulsar(self, _evento):
        if self.cget("state") == tk.NORMAL:
            self._cancelar()
            super().configure(fg_color=self._reposo)
            self._animar(self.cget("hover_color"))

    def _animar(self, destino):
        self._cancelar()
        origen = self.cget("fg_color")
        if origen == destino or self.cget("state") == tk.DISABLED:
            return
        canales = tuple(zip(self.winfo_rgb(origen), self.winfo_rgb(destino)))
        inicio = monotonic()

        def pintar():
            self._transicion = None
            t = min(1.0, (monotonic() - inicio) / 0.11)
            avance = 1 - (1 - t) ** 2
            color = "#" + "".join(f"{round((a + (b - a) * avance) / 257):02x}" for a, b in canales)
            self.configure(fg_color=destino if t == 1 else color)
            if t < 1:
                self._transicion = self.after(16, pintar)

        self._transicion = self.after(16, pintar)

    def configure(self, require_redraw=False, **kwargs):
        if "state" in kwargs:
            self._cancelar()
            kwargs["fg_color"] = self._inactivo if kwargs["state"] == tk.DISABLED else self._reposo
        super().configure(require_redraw=require_redraw, **kwargs)

    def destroy(self):
        self._cancelar()
        super().destroy()


class BotonPrimario(_BotonAccion):
    """Botón primario sólido estilo Fluent."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        texto: str,
        comando=None,
        **kwargs,
    ) -> None:
        super().__init__(
            parent,
            text=texto,
            command=comando,
            fg_color=th.ACCION,
            fondo_inactivo=th.ACCION_DISABLED,
            hover_color=th.ACCION_HOVER,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            border_width=0,
            height=th.ALTO_CONTROL,
            width=130,
            corner_radius=th.RADIO_BOTON,
            font=(th.FUENTE, th.TAM_BODY, "bold"),
            **kwargs,
        )


class BotonSecundario(_BotonAccion):
    """Botón secundario outline estilo Fluent."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        texto: str,
        comando=None,
        **kwargs,
    ) -> None:
        super().__init__(
            parent,
            text=texto,
            command=comando,
            fg_color=th.FONDO_TARJETA,
            fondo_inactivo=th.FONDO_ENTRADA,
            text_color_disabled=th.TEXTO_DISABLED,
            hover_color=th.SECUNDARIO_HOVER,
            text_color=th.TEXTO,
            border_width=1,
            border_color=th.BORDE_CONTROL,
            height=th.ALTO_CONTROL,
            width=112,
            corner_radius=th.RADIO_BOTON,
            # Conservar el ancho de las acciones en las barras que reparten por filas.
            font=(th.FUENTE, th.TAM_NOTA if isinstance(parent, BarraAdaptable) else th.TAM_BODY),
            **kwargs,
        )


class BotonVidrio(BotonPrimario):
    """Alias para retrocompatibilidad."""
    pass


class BotonIcono(BotonSecundario):
    """Acción compacta con una descripción visible al pasar el cursor."""

    def __init__(self, parent, descripcion, comando=None, **kwargs):
        super().__init__(parent, "", comando, **kwargs)
        self.configure(width=32)
        self.descripcion = descripcion
        self._ayuda = None
        self._ayuda_pendiente = None
        self.bind("<Enter>", self._programar_ayuda, add="+")
        self.bind("<Leave>", self._ocultar_ayuda, add="+")
        self.bind("<Button-1>", self._ocultar_ayuda, add="+")

    def _programar_ayuda(self, _event=None):
        self._ocultar_ayuda()
        self._ayuda_pendiente = self.after(350, self._mostrar_ayuda)

    def _mostrar_ayuda(self):
        self._ayuda_pendiente = None
        ventana = self.winfo_toplevel()
        self._ayuda = ctk.CTkLabel(
            ventana, text=self.descripcion, fg_color=th.TEXTO,
            text_color="#FFFFFF", corner_radius=6,
            font=(th.FUENTE, th.TAM_NOTA), padx=10, pady=4,
        )
        self._ayuda.update_idletasks()
        escala = resp.escalado_widget(ventana)
        x = self.winfo_rootx() - ventana.winfo_rootx()
        y = self.winfo_rooty() - ventana.winfo_rooty() + self.winfo_height() + 6
        x = max(0, min(x, ventana.winfo_width() - self._ayuda.winfo_reqwidth()))
        y = max(0, min(y, ventana.winfo_height() - self._ayuda.winfo_reqheight()))
        self._ayuda.place(x=x / escala, y=y / escala)
        self._ayuda.lift()

    def _ocultar_ayuda(self, _event=None):
        if self._ayuda_pendiente is not None:
            self.after_cancel(self._ayuda_pendiente)
            self._ayuda_pendiente = None
        if self._ayuda is not None:
            self._ayuda.destroy()
            self._ayuda = None

    def destroy(self):
        self._ocultar_ayuda()
        super().destroy()


class FilaInterruptor(ctk.CTkFrame):
    """Opción de dos estados con descripción y control a la derecha."""

    def __init__(self, parent, titulo, ayuda, variable, comando=None):
        super().__init__(parent, fg_color="transparent")
        self.variable = variable
        self._comando = comando
        self._posicion = float(variable.get())
        self._animacion = None
        self.columnconfigure(0, weight=1)
        texto = ctk.CTkFrame(self, fg_color="transparent", width=1)
        texto.grid(row=0, column=0, sticky="ew", padx=(0, 16))
        for contenido, color, fuente in (
            (titulo, th.TEXTO, (th.FUENTE, th.TAM_H3, "bold")),
            (ayuda, th.TEXTO_SECUNDARIO, (th.FUENTE, th.TAM_BODY)),
        ):
            etiqueta = ctk.CTkLabel(texto, text=contenido, height=20, font=fuente,
                                    text_color=color, justify="left", anchor="w")
            etiqueta.pack(fill="x")
            texto_adaptable(etiqueta, texto, margen=2)
            etiqueta.bind("<Button-1>", self.toggle)

        marco = ctk.CTkFrame(self, width=48, height=32, fg_color="transparent")
        marco.grid(row=0, column=1)
        marco.pack_propagate(False)
        self._pista = tk.Canvas(marco, highlightthickness=0, bd=0, takefocus=True,
                                bg=th.FONDO_TARJETA, cursor="hand2")
        self._pista.pack(fill="both", expand=True)
        self._pista.bind("<Button-1>", self.toggle)
        self._pista.bind("<space>", self.toggle)
        for evento in ("<Configure>", "<FocusIn>", "<FocusOut>"):
            self._pista.bind(evento, self._dibujar)
        self._traza = variable.trace_add("write", self._cambiar)

    def toggle(self, _evento=None):
        self.variable.set(not self.variable.get())
        if self._comando:
            self._comando()

    def _dibujar(self, _evento=None):
        pista = self._pista
        s = pista.winfo_width() / 48
        y = pista.winfo_height() / 2
        pista.delete("all")
        if pista.focus_get() == pista:
            pista.create_line(15*s, y, 33*s, y, width=29*s, capstyle="round", fill=th.BORDE_FOCUS)
            pista.create_line(15*s, y, 33*s, y, width=25*s, capstyle="round", fill=th.FONDO_TARJETA)
        color = th.PRIMARIO if self.variable.get() else th.BORDE_CASILLA
        pista.create_line(15*s, y, 33*s, y, width=22*s, capstyle="round", fill=color)
        x, r = (15 + 18 * self._posicion) * s, 8 * s
        pista.create_oval(x-r, y-r, x+r, y+r, fill=th.FONDO_TARJETA, outline="")

    def _cambiar(self, *_):
        if self._animacion is not None:
            self.after_cancel(self._animacion)
        origen, destino = self._posicion, float(self.variable.get())
        inicio = monotonic()

        def mover():
            self._animacion = None
            t = min(1, (monotonic() - inicio) / 0.12) if self.winfo_ismapped() else 1
            self._posicion = destino + (origen - destino) * (1 - t) ** 2
            self._dibujar()
            if t < 1 and origen != destino:
                self._animacion = self.after(16, mover)

        mover()

    def destroy(self):
        if self._animacion is not None:
            self.after_cancel(self._animacion)
        self.variable.trace_remove("write", self._traza)
        super().destroy()


class Insignia(ctk.CTkLabel):
    """Insignia / Badge cápsula."""

    def __init__(self, parent: ctk.CTkFrame, texto: str, tono: str = "gris") -> None:
        color, fondo = th.TONOS[tono]
        super().__init__(
            parent,
            text=texto,
            fg_color=fondo,
            text_color=color,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
            corner_radius=th.RADIO_BADGE,
            padx=10,
            pady=3,
        )


class Metrica(PanelCard):
    """Indicador con etiqueta adaptable y marca de estado."""

    def __init__(self, parent: ctk.CTkFrame, etiqueta: str, valor: str, tono: str = "azul") -> None:
        super().__init__(parent, height=72)
        color, _fondo = th.TONOS[tono]

        # Centrar la marca con la etiqueta, también en las tarjetas de conciliación.
        self.barra = ctk.CTkFrame(self, fg_color=color, width=8, height=8, corner_radius=4)
        self.barra.place(x=10, y=26, anchor="w")

        # Contenido
        self.contenido = ctk.CTkFrame(self, fg_color="transparent")
        self.contenido.pack(fill="both", expand=True, padx=(24, 8), pady=12)

        self.lbl_etiqueta = ctk.CTkLabel(
            self.contenido,
            text=etiqueta,
            text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_BODY),
            anchor="w", justify="left",
        )
        self.lbl_etiqueta.pack(anchor="w", fill="x")
        texto_adaptable(self.lbl_etiqueta, self.contenido, margen=0)

        self.lbl_valor = ctk.CTkLabel(
            self.contenido,
            text=valor,
            text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_H1, "bold" if tono == "azul" else "normal"),
            anchor="w",
        )
        self.lbl_valor.pack(anchor="w", fill="x", pady=(2, 0))


class TarjetaAccion(PanelCard):
    """Tarjeta de acción con hover de borde sutil."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        titulo: str,
        descripcion: str,
        numero: str,
        comando=None,
        wraplength: int = 420,
    ) -> None:
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self._comando = comando

        self.contenedor = ctk.CTkFrame(self, fg_color="transparent")
        self.contenedor.grid(row=0, column=0, sticky="nsew", padx=16, pady=14)
        self.contenedor.columnconfigure(0, weight=1)
        self.contenedor.rowconfigure(1, weight=1)

        self.cabecera = ctk.CTkFrame(self.contenedor, fg_color="transparent")
        self.cabecera.grid(row=0, column=0, sticky="ew")

        self.insignia = Insignia(self.cabecera, numero, tono="azul")
        self.insignia.pack(side="left")

        self.lbl_titulo = ctk.CTkLabel(
            self.cabecera,
            text=titulo,
            text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_H3, "bold"),
            anchor="w",
        )
        self.lbl_titulo.pack(side="left", fill="x", expand=True, padx=(10, 0))

        self.lbl_desc = ctk.CTkLabel(
            self.contenedor,
            text=descripcion,
            text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA),
            wraplength=wraplength,
            justify="left",
            anchor="w",
        )
        self.lbl_desc.grid(row=1, column=0, sticky="w", pady=(8, 0))

        self._boton = BotonSecundario(self.contenedor, "Abrir →", comando)
        self._boton.grid(row=2, column=0, sticky="w", pady=(12, 0))

        self._vincular_events(self)

    def ajustar_ancho(self, ancho: int) -> None:
        """Calcula los saltos de línea a partir del espacio asignado por la rejilla."""
        for etiqueta, margen in ((self.lbl_desc, 32), (self.lbl_titulo, 84)):
            limite = max(80, ancho - margen)
            if etiqueta.cget("wraplength") != limite:
                etiqueta.configure(wraplength=limite)

    def _vincular_events(self, widget) -> None:
        if widget is self._boton:
            return
        widget.bind("<Button-1>", lambda _e: self._disparar())
        widget.bind("<Enter>", lambda _e: self.configure(border_color=th.PRIMARIO), add="+")
        widget.bind("<Leave>", lambda _e: self.configure(border_color=th.BORDE), add="+")
        for hijo in widget.winfo_children():
            self._vincular_events(hijo)

    def _disparar(self) -> None:
        if self._comando is not None:
            self._comando()


class Encabezado(ctk.CTkFrame):
    """Encabezado de sección con título, subtítulo y separador sutil.

    El subtítulo (y el título si es largo) envuelven al ancho disponible
    para no recortar texto en ventanas estrechas de laptop.
    """

    def __init__(self, parent: ctk.CTkFrame, titulo: str, subtitulo: str) -> None:
        super().__init__(parent, fg_color="transparent")
        self._lbl_titulo = ctk.CTkLabel(
            self, text=titulo, text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_H1, "bold"), anchor="w", justify="left",
            wraplength=620,
        )
        self._lbl_titulo.pack(anchor="w", fill="x")
        self._lbl_sub = ctk.CTkLabel(
            self, text=subtitulo, text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_BODY), anchor="w", justify="left",
            wraplength=620,
        )
        self._lbl_sub.pack(anchor="w", fill="x", pady=(2, 0))

        tk.Misc.bind(self, "<Configure>", self._al_configurar, add="+")

    def _al_configurar(self, event) -> None:
        if getattr(event, "widget", None) is not self or not self.winfo_viewable():
            return
        self.ajustar_ancho(int((getattr(event, "width", 0) or 0) / resp.escalado_widget(self)))

    def ajustar_ancho(self, ancho: int) -> None:
        """Fija el wraplength de título/subtítulo al ancho disponible."""
        try:
            base = max(0, int(ancho) - 8)
        except Exception:
            return
        if base <= 0:
            return
        wrap = max(200, base)
        try:
            if self._lbl_titulo.cget("wraplength") == wrap:
                return
            self._lbl_titulo.configure(wraplength=wrap)
            self._lbl_sub.configure(wraplength=wrap)
        except Exception:
            pass


class FilaEtiquetada(ctk.CTkFrame):
    def __init__(self, parent: ctk.CTkFrame, etiqueta: str, widget, nota: str | None = None) -> None:
        super().__init__(parent, fg_color="transparent")
        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text=etiqueta, text_color=th.TEXTO, font=(th.FUENTE, th.TAM_BODY)).grid(
            row=0, column=0, sticky="w", padx=(0, 10), pady=5
        )
        widget.grid(row=0, column=1, sticky="ew", pady=5)
        if nota:
            ctk.CTkLabel(self, text=nota, text_color=th.TEXTO_SECUNDARIO,
                         font=(th.FUENTE, th.TAM_NOTA)).grid(
                row=1, column=0, columnspan=2, sticky="w", pady=(0, 4)
            )


class FilaArchivo(ctk.CTkFrame):
    def __init__(
        self,
        parent: ctk.CTkFrame,
        variable,
        comando,
        etiqueta: str,
        boton: str = "Examinar…",
        comando_secundario=None,
        boton_secundario: str = "Añadir",
        placeholder_text: str = "",
    ) -> None:
        super().__init__(parent, fg_color="transparent")
        self.columnconfigure(1, weight=1)
        self._compacto = False
        self._lbl = ctk.CTkLabel(self, text=etiqueta, text_color=th.TEXTO, font=(th.FUENTE, th.TAM_BODY))
        self._lbl.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.entrada = ctk.CTkEntry(
            self,
            textvariable=variable,
            placeholder_text=placeholder_text,
            corner_radius=th.RADIO_CAMPO,
            border_width=1,
            border_color=th.BORDE_CONTROL,
            fg_color=th.FONDO_TARJETA,
            text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_BODY),
        )
        self.entrada.grid(row=0, column=1, sticky="ew")
        self._btn_principal = BotonSecundario(self, boton, comando)
        self._btn_principal.grid(row=0, column=2, padx=(8, 0))
        self._btn_secundario = None
        if comando_secundario is not None:
            self._btn_secundario = BotonSecundario(self, boton_secundario, comando_secundario)
            self._btn_secundario.grid(row=0, column=3, padx=(6, 0))

    def aplicar_compacto(self, compacto: bool) -> None:
        """En ventana estrecha apila los botones debajo para no recortarlos."""
        compacto = bool(compacto)
        if compacto == self._compacto:
            return
        self._compacto = compacto
        try:
            self._lbl.grid_forget()
            self.entrada.grid_forget()
            self._btn_principal.grid_forget()
            if self._btn_secundario is not None:
                self._btn_secundario.grid_forget()
        except Exception:
            pass
        if compacto:
            self._lbl.grid(row=0, column=0, sticky="w", padx=(0, 10))
            if self._btn_secundario is None:
                # Sin botón secundario, Examinar permanece en la misma fila.
                self.entrada.grid(row=0, column=1, sticky="ew")
                self._btn_principal.grid(row=0, column=2, padx=(8, 0))
            else:
                self.entrada.grid(row=0, column=1, columnspan=3, sticky="ew")
                self._btn_principal.grid(row=1, column=0, sticky="w", pady=(6, 0))
                self._btn_secundario.grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(6, 0))
        else:
            self._lbl.grid(row=0, column=0, sticky="w", padx=(0, 10))
            self.entrada.grid(row=0, column=1, sticky="ew")
            self._btn_principal.grid(row=0, column=2, padx=(8, 0))
            if self._btn_secundario is not None:
                self._btn_secundario.grid(row=0, column=3, padx=(6, 0))


class ResumenOperacion(ctk.CTkFrame):
    def __init__(self, parent: ctk.CTkFrame) -> None:
        super().__init__(parent, fg_color="transparent", corner_radius=th.RADIO_TARJETA)

        self.contenedor = ctk.CTkFrame(self, fg_color="transparent")
        self.contenedor.pack(fill="both", expand=True, padx=12, pady=10)

        self._linea = ctk.CTkFrame(self.contenedor, fg_color="transparent")
        self._linea.pack(anchor="w", fill="x")

        self._etiqueta = ctk.CTkLabel(
            self._linea, text="", text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_BODY, "bold"),
        )
        self._etiqueta.pack(side="left")

        self._accion = None

        self._detalle = ctk.CTkLabel(
            self.contenedor, text="", text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA), wraplength=620, justify="left", anchor="w",
        )
        self._detalle.pack(anchor="w", fill="x", pady=(4, 0))
        tk.Misc.bind(self, "<Configure>", self._al_configurar, add="+")
        tk.Misc.bind(self.contenedor, "<Configure>", self._al_configurar, add="+")

    def _al_configurar(self, event) -> None:
        if getattr(event, "widget", None) not in (self, self.contenedor):
            return
        try:
            ancho = int((getattr(event, "width", 0) or 0) / resp.escalado_widget(self))
        except Exception:
            return
        if ancho > 0:
            try:
                self._detalle.configure(wraplength=max(200, ancho - 30))
            except Exception:
                pass

    def vaciar(self) -> None:
        self.configure(fg_color="transparent", border_width=0)
        self._etiqueta.configure(text="", text_color=th.TEXTO)
        self._detalle.configure(text="", text_color=th.TEXTO_SECUNDARIO)
        self._quitar_accion()

    def _quitar_accion(self) -> None:
        if self._accion is not None:
            self._accion.destroy()
            self._accion = None

    def mostrar(self, texto: str, tono: str | None = None, detalle: str = "",
                accion: tuple[str, object] | None = None) -> None:
        self._quitar_accion()

        if tono:
            color, fondo = th.TONOS[tono]
            self.configure(fg_color=fondo, border_color=color, border_width=1)
            self._etiqueta.configure(text=texto, text_color=color)
            self._detalle.configure(text=detalle, text_color=th.TEXTO)
        else:
            self.configure(fg_color="transparent", border_width=0)
            self._etiqueta.configure(text=texto, text_color=th.TEXTO)
            self._detalle.configure(text=detalle, text_color=th.TEXTO_SECUNDARIO)

        if accion is not None:
            self._accion = BotonSecundario(self._linea, accion[0], accion[1])
            self._accion.pack(side="left", padx=(12, 0))


class BarraAdaptable(ctk.CTkFrame):
    """Reparte controles en filas independientes según el espacio disponible."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color="transparent", height=1, **kwargs)
        self._elementos = []
        self._distribucion = None
        self._reparto_pendiente = None
        tk.Misc.bind(self, "<Configure>", self._programar_reparto, add="+")
        tk.Misc.bind(self, "<Map>", self._programar_reparto, add="+")

    def agregar(self, widget):
        self._elementos.append(widget)
        widget.place(x=0, y=0)
        self._distribucion = None
        # Un texto o una fuente pueden cambiar sin redimensionar la barra.
        tk.Misc.bind(widget, "<Configure>", self._programar_reparto, add="+")
        self._programar_reparto()
        return widget

    def visible(self, widget, mostrar):
        widget._oculto_barra = not mostrar
        if not mostrar:
            widget.place_forget()
        self._distribucion = None
        self._programar_reparto()

    def _programar_reparto(self, event=None):
        if self._reparto_pendiente is None:
            self._reparto_pendiente = self.after_idle(self._repartir)

    def _repartir(self):
        self._reparto_pendiente = None
        self._acomodar()

    def destroy(self):
        if self._reparto_pendiente is not None:
            self.after_cancel(self._reparto_pendiente)
            self._reparto_pendiente = None
        super().destroy()

    def _acomodar(self, event=None):
        if event is not None and event.widget is not self:
            return
        escala = resp.escalado_widget(self)
        ancho = self.winfo_width() / escala
        if ancho < 10:
            return
        x, y, alto_fila = 0, 0, 0
        posiciones = []
        visibles = [w for w in self._elementos if not getattr(w, "_oculto_barra", False)]
        for widget in visibles:
            ancho_item = widget.winfo_reqwidth() / escala
            alto_item = widget.winfo_reqheight() / escala
            if x and x + ancho_item > ancho:
                x, y, alto_fila = 0, y + alto_fila + 8, 0
            posiciones.append((x, y))
            x += ancho_item + 8
            alto_fila = max(alto_fila, alto_item)
        alto = max(1, y + alto_fila)
        distribucion = (posiciones, alto)
        if distribucion == self._distribucion:
            return
        self._distribucion = distribucion
        for widget, (x, y) in zip(visibles, posiciones):
            # CTk.place aplica el factor DPI; el alias heredado de Tk
            # place_configure interpreta estas coordenadas como píxeles.
            widget.place(x=x, y=y)
        self.configure(height=alto)


def texto_adaptable(etiqueta, contenedor, margen=32, *, minimo=80):
    """Ajusta descripciones y rutas largas al ancho lógico de su panel."""
    pendiente = None
    def ajustar(event=None):
        if (event is None or event.widget is contenedor) and contenedor.winfo_viewable() and etiqueta.winfo_exists():
            ancho = max(minimo, int(contenedor.winfo_width() / resp.escalado_widget(contenedor)) - margen)
            if etiqueta.cget("wraplength") != ancho:
                etiqueta.configure(wraplength=ancho)
    enlaces = [(evento, tk.Misc.bind(contenedor, evento, ajustar, add="+"))
               for evento in ("<Configure>", "<Map>")]
    def inicializar():
        nonlocal pendiente
        pendiente = None
        ajustar()

    def limpiar(event):
        if event.widget is not etiqueta:
            return
        if pendiente is not None:
            etiqueta.after_cancel(pendiente)
        for evento, enlace in enlaces:
            tk.Misc.unbind(contenedor, evento, enlace)

    tk.Misc.bind(etiqueta, "<Destroy>", limpiar, add="+")
    # También funciona cuando la etiqueta se añade a un panel ya visible.
    pendiente = etiqueta.after_idle(inicializar)
