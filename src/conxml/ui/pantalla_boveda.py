"""Pantalla para guardar y seleccionar XML desde la bóveda organizada."""
from __future__ import annotations

import tkinter as tk
import queue
import threading
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from conxml.boveda import (
    MESES,
    MESES_LARGOS,
    etiqueta_mes,
    instrucciones_boveda_ocultas,
    inicializar_boveda,
    ocultar_instrucciones_boveda,
    periodos_disponibles,
    procesar_masivo,
    seleccionar_xmls,
)
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.config import Config
from conxml.archivos import abrir_local
from conxml.sat.boveda_firma import carpeta_firmas
from conxml.ui.iconos import icono
from conxml.ui.tabla_visor import TablaVisor
from conxml.ui import theme as th
from conxml.ui.widgets import BotonPrimario, BotonSecundario, Encabezado, PanelCard, ResumenOperacion, BarraAdaptable, texto_adaptable


class PantallaBoveda(ctk.CTkFrame):
    def __init__(self, parent: ctk.CTkFrame, app) -> None:
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self._origen = tk.StringVar()
        self._direccion = tk.StringVar(value="Emitidos")
        self._anio = tk.StringVar(value="Todos")
        self._mes = tk.StringVar(value="Todos")
        self._disponibles: list[str] = []
        self._menu_meses = None
        self._archivos_actuales: list[Path] = []
        self._origen_externo = False
        self._dialogo_instrucciones = None
        self._cola_carga: queue.Queue = queue.Queue()
        self._poll_carga_after = None
        self._trabajos_carga = 0
        self._version_lista = 0
        self._cliente_preparado: str | None = None
        self._clientes_preparando: set[str] = set()
        self._lote_lista: dict | None = None
        contenedor = ctk.CTkFrame(self, fg_color="transparent")
        contenedor.pack(fill="both", expand=True, padx=16, pady=16)
        contenedor.columnconfigure(0, weight=1)
        contenedor.rowconfigure(3, weight=1)
        self._contenedor = contenedor
        self._encabezado = Encabezado(contenedor, "Bóveda de XML", "Guarda los archivos organizados por cliente, recibidos o emitidos, año y mes.")
        self._encabezado.grid(row=0, column=0, sticky="ew")

        card = PanelCard(contenedor)
        card.grid(row=1, column=0, sticky="ew", pady=(10, 8))
        card.columnconfigure(0, weight=1)
        self._cliente_lbl = ctk.CTkLabel(card, text="Cliente activo: —", text_color=th.TEXTO,
                                        font=(th.FUENTE, th.TAM_BODY, "bold"), anchor="w")
        self._cliente_lbl.grid(row=0, column=0, sticky="ew", padx=16, pady=(8, 2))
        texto_adaptable(self._cliente_lbl, card)
        origen = ctk.CTkFrame(card, fg_color="transparent")
        origen.grid(row=1, column=0, sticky="ew", padx=16, pady=(2, 8))
        origen.columnconfigure(1, weight=1)
        ctk.CTkLabel(origen, text="Carpeta externa", text_color=th.TEXTO_SECUNDARIO).grid(
            row=0, column=0, sticky="w", padx=(0, 8))
        self._entrada_origen = ctk.CTkEntry(origen, textvariable=self._origen,
                                          placeholder_text="Selecciona una carpeta con archivos XML", height=34)
        self._entrada_origen.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self._entrada_origen.bind("<Return>", lambda _event: self._usar_carpeta_escrita())
        self._btn_examinar = BotonSecundario(origen, "Examinar…", self._elegir_origen,
                                             image=icono("boveda", th.TEXTO, 16))
        self._btn_examinar.grid(row=0, column=2, padx=(0, 8))
        self._btn_leer = BotonSecundario(origen, "Leer carpeta", self._usar_carpeta_escrita)
        self._btn_leer.grid(row=0, column=3)
        filtros = BarraAdaptable(card)
        filtros.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 10))
        for nombre, variable, valores, comando, atributo, ancho in (
            ("Origen", self._direccion, ["Emitidos", "Recibidos"], self._cambiar_origen, "_combo_direccion", 150),
            ("Año", self._anio, ["Todos"], lambda _v: self._actualizar_lista(), "_combo_anio", 105),
        ):
            grupo = ctk.CTkFrame(filtros, fg_color="transparent")
            ctk.CTkLabel(grupo, text=nombre, text_color=th.TEXTO_SECUNDARIO).pack(side="left", padx=(0, 8))
            combo = ctk.CTkComboBox(grupo, variable=variable, values=valores, command=comando, width=ancho)
            combo.pack(side="left")
            setattr(self, atributo, combo)
            filtros.agregar(grupo)

        grupo = ctk.CTkFrame(filtros, fg_color="transparent")
        ctk.CTkLabel(grupo, text="Meses", text_color=th.TEXTO_SECUNDARIO).pack(side="left", padx=(0, 8))
        self._combo_mes = BotonSecundario(grupo, "Todos ▾", self._elegir_meses)
        self._combo_mes.configure(width=145)
        self._combo_mes.pack(side="left")
        filtros.agregar(grupo)
        filtros.agregar(BotonSecundario(filtros, "Carpeta e.firma", self._abrir_firma))
        filtros.agregar(BotonSecundario(filtros, "Conciliación SAT", lambda: self.app.navegar("cotejo")))
        self._mes.trace_add("write", self._resumir_meses)

        lista = PanelCard(contenedor)
        lista.grid(row=3, column=0, sticky="nsew")
        lista.rowconfigure(1, weight=1); lista.columnconfigure(0, weight=1)
        cabecera = ctk.CTkFrame(lista, fg_color="transparent")
        cabecera.grid(row=0, column=0, sticky="ew", padx=16, pady=(8, 6))
        self._estado = ctk.CTkLabel(cabecera, text="0 XML seleccionables", text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_NOTA))
        self._estado.pack(side="left")
        self._btn_cargar = BotonPrimario(cabecera, "Cargar selección", self._cargar_seleccion,
                                         image=icono("descargas", "#FFFFFF", 16))
        self._btn_cargar.pack(side="right")
        marco = ctk.CTkFrame(lista, fg_color="transparent")
        marco.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16)); marco.rowconfigure(0, weight=1); marco.columnconfigure(0, weight=1)
        self._tabla = TablaVisor(marco, columns=("direccion", "anio", "mes", "archivo"),
                                 paginacion_automatica=True)
        for clave, titulo, ancho in (("direccion", "Tipo", 100), ("anio", "Año", 70), ("mes", "Mes", 120), ("archivo", "Archivo XML", 280)):
            self._tabla.heading(clave, text=titulo); self._tabla.column(clave, width=ancho, anchor="w")
        self._tabla.sheet.set_options(empty_horizontal=0)
        self._tabla.sheet.MT.bind("<Configure>", self._ajustar_archivo, add="+")
        self._tabla.grid(row=0, column=0, sticky="nsew")
        self._vacio = ctk.CTkLabel(marco, text="Elige una carpeta o un periodo para ver sus XML.",
                                  text_color=th.TEXTO_SECUNDARIO, fg_color=th.FONDO_TARJETA)
        self._vacio.place(relx=.5, rely=.5, anchor="center")
        self._resumen = ResumenOperacion(contenedor); self._resumen.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        self._detalles_usados = False; self.al_alternar_detalles(self.app.detalles_visibles)

    def _ajustar_archivo(self, evento):
        posiciones = self._tabla.sheet.MT.col_positions
        if len(posiciones) != 5:
            return
        ancho_actual = posiciones[-1] - posiciones[-2]
        if ancho_actual == self._tabla.column("archivo", "width"):
            ancho = max(280, evento.width - posiciones[-2] - 2)
            self._tabla.ajustar_anchos({"archivo": ancho})

    def aplicar_modo_compacto(self, ancho_compacto: bool, alto_compacto: bool) -> None:
        self._contenedor.pack_configure(padx=8 if (ancho_compacto or alto_compacto) else 16, pady=8 if (ancho_compacto or alto_compacto) else 16)

    def al_alternar_detalles(self, visible: bool) -> None:
        if visible and self._detalles_usados: self._resumen.grid()
        else: self._resumen.grid_remove()

    def _abrir_firma(self):
        try:
            abrir_local(carpeta_firmas(Config(), self.app.cliente_actual))
        except (ValueError, OSError) as exc:
            messagebox.showerror("e.firma local", str(exc), parent=self)

    def al_mostrar(self) -> None:
        cliente = self.app.cliente_actual
        if not cliente:
            self.app.cambiar_cliente(); return
        if self._cliente_preparado == cliente:
            self._actualizar_lista()
            return
        self._preparar_cliente(cliente)

    def _preparar_cliente(self, cliente: str) -> None:
        """Migra la carpeta heredada y prepara periodos fuera del hilo de Tk."""
        if cliente in self._clientes_preparando:
            return
        self._clientes_preparando.add(cliente)
        token = self._version_lista
        self._bloquear_controles(True)
        self._estado.configure(text="Preparando la Bóveda…")
        self._resumen.mostrar("Revisando archivos y periodos…")
        self._trabajos_carga += 1
        self._iniciar_poll_carga()

        def trabajo() -> None:
            try:
                config = Config()
                inicializar_boveda(config, cliente)
                with Catalogo(self.app.db_path) as catalogo:
                    detalle = catalogo.obtener_cliente(cliente)
                # La migración heredada puede leer muchos XML y modificar carpetas.
                resultado = procesar_masivo(config, cliente, (detalle["rfc"] if detalle else "") or "",
                                           cliente_actual=lambda: self.app.cliente_actual)
                anios, meses = periodos_disponibles(config, cliente)
                self._cola_carga.put(("cliente", token, cliente, detalle, anios, meses, resultado))
            except Exception as exc:
                self._cola_carga.put(("error", token, cliente, exc))

        threading.Thread(target=trabajo, daemon=True, name="conxml-vault-prepare").start()

    def _iniciar_poll_carga(self) -> None:
        if self._poll_carga_after is None:
            try:
                self._poll_carga_after = self.after(40, self._procesar_cola_carga)
            except tk.TclError:
                self._poll_carga_after = None

    def _procesar_cola_carga(self) -> None:
        self._poll_carga_after = None
        try:
            while True:
                item = self._cola_carga.get_nowait()
                self._trabajos_carga = max(0, self._trabajos_carga - 1)
                tipo, token = item[:2]
                if tipo in {"cliente", "error"}:
                    self._clientes_preparando.discard(item[2])
                if token != self._version_lista:
                    continue
                if tipo == "error":
                    _, _, cliente, exc = item
                    if cliente != self.app.cliente_actual:
                        continue
                    self._bloquear_controles(False)
                    self._estado.configure(text="No se pudo preparar la Bóveda")
                    self._resumen.mostrar("No se pudo preparar la Bóveda", tono="rojo", detalle=str(exc))
                    self.app.registro(f"ERROR: Preparación de Bóveda ({cliente}): {exc}")
                elif tipo == "error_lista":
                    _, _, cliente, exc = item
                    if cliente != self.app.cliente_actual:
                        continue
                    self._bloquear_controles(False)
                    self._estado.configure(text="No se pudo leer la carpeta")
                    self._resumen.mostrar("No se pudo leer la carpeta", tono="rojo", detalle=str(exc))
                elif tipo == "cliente":
                    _, _, cliente, detalle, anios, meses, _resultado = item
                    if cliente != self.app.cliente_actual:
                        continue
                    if _resultado.errores:
                        for mensaje in _resultado.detalle_errores:
                            self.app.registro(f"Revisar migración de XML: {mensaje}")
                        messagebox.showwarning("XML pendientes de revisión",
                                               "\n".join(_resultado.detalle_errores[:3]), parent=self)
                    self._cliente_preparado = cliente
                    self._cliente_lbl.configure(text=f"Cliente activo: {detalle['nombre'] if detalle else cliente} ({cliente})")
                    if self._anio.get() not in {"Todos", *anios}:
                        self._anio.set("Todos")
                    if self._mes.get() != "Todos":
                        self._guardar_meses(self._meses_elegidos().intersection(meses))
                    self._combo_anio.configure(values=["Todos", *anios])
                    self._disponibles = meses
                    self._actualizar_estado_filtros()
                    self._actualizar_lista()
                    self._mostrar_instrucciones_si_corresponde()
                elif tipo == "lista":
                    _, _, archivos, externo, filas, periodos = item
                    if externo != self._origen_externo or self.app.cliente_actual != self._cliente_preparado:
                        continue
                    self._archivos_actuales = archivos
                    if periodos is not None:
                        anios, meses = periodos
                        self._combo_anio.configure(values=["Todos", *anios])
                        self._disponibles = meses
                    self._lote_lista = {
                        "token": token,
                        "borrar": list(self._tabla.get_children()),
                        "filas": filas,
                        "indice": 0,
                        "externo": externo,
                    }
                    self._procesar_lote_lista(token)
        except queue.Empty:
            pass
        if self._trabajos_carga:
            self._iniciar_poll_carga()

    def _bloquear_controles(self, bloqueados: bool) -> None:
        estado = "disabled" if bloqueados else "normal"
        for widget in (self._entrada_origen, self._btn_examinar, self._btn_leer,
                       self._combo_direccion, self._combo_anio, self._combo_mes, self._btn_cargar):
            try:
                widget.configure(state=estado)
            except (AttributeError, tk.TclError):
                pass

    def _mostrar_instrucciones_si_corresponde(self) -> None:
        if instrucciones_boveda_ocultas(Config()) or self._dialogo_instrucciones is not None:
            return
        ventana = ctk.CTkToplevel(self.winfo_toplevel())
        self._dialogo_instrucciones = ventana
        ventana.title("Cómo usar la Bóveda")
        ventana.geometry("680x490")
        ventana.minsize(580, 430)
        ventana.transient(self.winfo_toplevel())
        ventana.configure(fg_color=th.FONDO)

        contenido = ctk.CTkFrame(ventana, fg_color="transparent")
        contenido.pack(fill="both", expand=True, padx=28, pady=24)
        ctk.CTkLabel(
            contenido, text="Cómo trabajar con la Bóveda", text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_H1, "bold"), anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            contenido,
            text="La Bóveda conserva tus XML ordenados y el visor solo carga el periodo que selecciones.",
            text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_BODY),
            justify="left", wraplength=600, anchor="w",
        ).pack(anchor="w", pady=(4, 16))

        pasos = (
            "1. Pulsa Examinar y elige cualquier carpeta que contenga archivos XML.",
            "2. Para la Bóveda, selecciona Emitidos o Recibidos; después elige el año y uno o varios meses.",
            "3. Revisa la lista de XML que corresponde a tu selección.",
            "4. Pulsa Cargar selección: los XML pasarán a XML 4.0, pagos o nómina según su tipo.",
        )
        tarjeta = PanelCard(contenido)
        tarjeta.pack(fill="x", pady=(0, 16))
        for paso in pasos:
            ctk.CTkLabel(
                tarjeta, text=paso, text_color=th.TEXTO, font=(th.FUENTE, th.TAM_BODY),
                justify="left", wraplength=570, anchor="w",
            ).pack(anchor="w", padx=16, pady=(10, 0))
        ctk.CTkLabel(
            tarjeta,
            text="La carpeta Bóveda se crea automáticamente para cada cliente activo.",
            text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_NOTA),
            justify="left", wraplength=570, anchor="w",
        ).pack(anchor="w", padx=16, pady=(10, 14))

        no_mostrar = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            contenido, text="No volver a mostrar estas instrucciones",
            variable=no_mostrar, fg_color=th.PRIMARIO, hover_color=th.PRIMARIO_HOVER,
            border_color=th.BORDE_CASILLA, text_color=th.TEXTO, font=(th.FUENTE, th.TAM_BODY),
        ).pack(anchor="w")
        acciones = ctk.CTkFrame(contenido, fg_color="transparent")
        acciones.pack(fill="x", pady=(18, 0))

        def cerrar() -> None:
            if no_mostrar.get():
                ocultar_instrucciones_boveda(Config())
            try:
                ventana.grab_release()
            except tk.TclError:
                pass
            self._dialogo_instrucciones = None
            ventana.destroy()

        BotonSecundario(acciones, "Cancelar", cerrar).pack(side="right", padx=(8, 0))
        BotonPrimario(acciones, "Aceptar", cerrar).pack(side="right")
        ventana.protocol("WM_DELETE_WINDOW", cerrar)
        ventana.after_idle(lambda: (ventana.deiconify(), ventana.grab_set(), ventana.focus_force()))

    def _elegir_origen(self) -> None:
        ruta = filedialog.askdirectory(parent=self, title="Seleccionar carpeta con XML")
        if ruta:
            self._origen.set(ruta)
            self._origen_externo = True
            self._actualizar_estado_filtros()
            self._actualizar_lista()

    def _usar_carpeta_escrita(self) -> None:
        carpeta = Path(self._origen.get().strip())
        if not carpeta.is_dir():
            messagebox.showinfo("Carpeta XML", "La ruta escrita no es una carpeta válida.", parent=self)
            return
        self._origen_externo = True
        self._actualizar_estado_filtros()
        self._actualizar_lista()

    def _cambiar_origen(self, _valor: str = "") -> None:
        """Muestra la Bóveda sin borrar la carpeta externa elegida."""
        if self._origen_externo:
            self._origen_externo = False
        self._actualizar_estado_filtros()
        self._actualizar_lista()

    def _meses_elegidos(self) -> frozenset[str]:
        return frozenset(m.split("-", 1)[0] for m in self._mes.get().split(",") if m != "Todos")

    def _guardar_meses(self, meses) -> None:
        self._mes.set(",".join(etiqueta_mes(m) for m in sorted(meses)) or "Todos")

    def _resumir_meses(self, *_) -> None:
        meses = sorted(self._meses_elegidos())
        resumen = ", ".join(MESES[int(m) - 1] for m in meses) if len(meses) <= 3 else f"{len(meses)} meses"
        self._combo_mes.configure(text=(resumen or "Todos") + " ▾")

    def _elegir_meses(self) -> None:
        if self._menu_meses is not None:
            self._cerrar_meses()
            return
        raiz = self.winfo_toplevel()
        menu = self._menu_meses = ctk.CTkFrame(
            raiz, fg_color=th.FONDO_TARJETA, border_color=th.BORDE, border_width=1, corner_radius=8)
        boton = self._combo_mes
        seleccion = self._meses_elegidos()
        opciones = {}

        def cerrar(_evento=None):
            tk.Misc.unbind(raiz, "<ButtonPress-1>", enlace)
            self._menu_meses = None
            menu.destroy()
            boton.focus_set()

        def clic_fuera(evento):
            if self._menu_meses is not menu:
                return
            if (0 <= evento.x_root - boton.winfo_rootx() < boton.winfo_width()
                    and 0 <= evento.y_root - boton.winfo_rooty() < boton.winfo_height()):
                return
            x = evento.x_root - menu.winfo_rootx()
            y = evento.y_root - menu.winfo_rooty()
            if not (0 <= x < menu.winfo_width() and 0 <= y < menu.winfo_height()):
                cerrar()

        def aplicar(meses):
            cerrar()
            self._guardar_meses(meses)
            self._actualizar_lista()

        def actualizar():
            confirmar.configure(state="normal" if any(v.get() for v in opciones.values()) else "disabled")

        for i, nombre in enumerate(MESES_LARGOS):
            numero = f"{i + 1:02}"
            opciones[numero] = tk.BooleanVar(menu, value=numero in seleccion)
            casilla = ctk.CTkCheckBox(menu, text=nombre, variable=opciones[numero], command=actualizar,
                                      checkbox_width=18, checkbox_height=18, width=116,
                                      state="normal" if numero in self._disponibles else "disabled")
            casilla.grid(row=i // 2, column=i % 2, padx=10, pady=(8, 0), sticky="w")
        BotonSecundario(menu, "Todos", lambda: aplicar([])).grid(row=6, column=0, pady=10)
        confirmar = BotonPrimario(menu, "Aplicar", lambda: aplicar([m for m, v in opciones.items() if v.get()]))
        confirmar.grid(row=6, column=1, padx=10)
        actualizar()
        menu.update_idletasks()
        x = boton.winfo_rootx() - raiz.winfo_rootx()
        y = boton.winfo_rooty() - raiz.winfo_rooty() + boton.winfo_height() + 4
        ancho, alto = menu.winfo_reqwidth(), menu.winfo_reqheight()
        if y + alto > raiz.winfo_height() and y - boton.winfo_height() >= alto + 8:
            y -= boton.winfo_height() + alto + 8
        # place de Tk recibe las coordenadas físicas calculadas con winfo.
        tk.Place.place(menu, x=max(0, min(x, raiz.winfo_width() - ancho)), y=max(0, min(y, raiz.winfo_height() - alto)))
        menu.lift()
        tk.Misc.bind(menu, "<Escape>", cerrar)
        self._cerrar_meses = cerrar
        enlace = tk.Misc.bind(raiz, "<ButtonPress-1>", clic_fuera, add="+")
        menu.focus_set()

    def _actualizar_estado_filtros(self) -> None:
        # Los filtros de la Bóveda se conservan mientras se consulta una
        # carpeta externa. La carpeta externa se lee completa y por separado.
        self._combo_anio.configure(state="disabled" if self._origen_externo else "normal")
        self._combo_mes.configure(state="disabled" if self._origen_externo else "normal")

    def _actualizar_lista(self) -> None:
        self._version_lista += 1
        token = self._version_lista
        externo = self._origen_externo
        origen = self._origen.get().strip() if externo else ""
        cliente = self.app.cliente_actual
        direccion, anio = self._direccion.get(), self._anio.get()
        mes = self._meses_elegidos() or "Todos"
        self._lote_lista = None
        self._bloquear_controles(True)
        self._estado.configure(text="Buscando XML…")
        self._trabajos_carga += 1
        self._iniciar_poll_carga()

        def trabajo() -> None:
            try:
                periodos = None
                if externo:
                    carpeta = Path(origen)
                    archivos = sorted(
                        archivo for archivo in carpeta.rglob("*")
                        if archivo.is_file() and archivo.suffix.lower() == ".xml"
                    ) if carpeta.is_dir() else []
                elif cliente:
                    archivos = seleccionar_xmls(Config(), cliente, direccion, anio, mes)
                    periodos = periodos_disponibles(Config(), cliente)
                else:
                    archivos = []
                filas = [(archivo, self._fila_archivo(archivo, externo)) for archivo in archivos]
                self._cola_carga.put(("lista", token, archivos, externo, filas, periodos))
            except Exception as exc:
                self._cola_carga.put(("error_lista", token, cliente, exc))

        threading.Thread(target=trabajo, daemon=True, name="conxml-vault-list").start()

    def _procesar_lote_lista(self, token: int | None = None) -> None:
        lote = self._lote_lista
        if (lote is None or lote["token"] != self._version_lista
                or (token is not None and token != lote["token"])):
            return
        tabla = self._tabla
        restantes = lote["borrar"]
        if restantes:
            tabla.delete(*restantes)
            restantes.clear()
        filas = lote["filas"]
        inicio = lote["indice"]
        final = min(inicio + 100, len(filas))
        for _archivo, valores in filas[inicio:final]:
            tabla.insert("", "end", values=valores)
        lote["indice"] = final
        if final == len(filas):
            externos = lote["externo"]
            if filas:
                self._vacio.place_forget()
            else:
                self._vacio.place(relx=.5, rely=.5, anchor="center")
            sufijo = " en la carpeta seleccionada" if externos else ""
            self._estado.configure(text=f"{len(filas)} XML seleccionables{sufijo}")
            self._lote_lista = None
            self._bloquear_controles(False)
            self._actualizar_estado_filtros()
            return
        try:
            self.after(1, lambda actual=lote["token"]: self._procesar_lote_lista(actual))
        except tk.TclError:
            self._lote_lista = None

    def _fila_archivo(self, archivo: Path, externo: bool | None = None) -> tuple[str, str, str, str]:
        if externo is None:
            externo = self._origen_externo
        if externo:
            return ("Carpeta", "—", "—", archivo.name)
        partes = archivo.parts
        mes = archivo.parent.name
        numero = mes.split(".", 1)[0].split("-", 1)[0]
        if numero.isdecimal() and 1 <= int(numero) <= 12:
            mes = MESES_LARGOS[int(numero) - 1]
        if len(partes) >= 4 and partes[-3] in ("Emitidas", "Recibidas"):
            return (partes[-3], partes[-4], mes, archivo.name)
        if len(partes) >= 2 and partes[-2].isdigit() and len(partes[-2]) == 4:
            direccion = next((p for p in reversed(partes[:-2]) if p in ("Emitidos", "Recibidos")), "—")
            return (direccion, partes[-2], "—", archivo.name)
        if len(partes) >= 3 and partes[-3].isdigit() and len(partes[-3]) == 4:
            direccion = next((p for p in reversed(partes[:-3]) if p in ("Emitidos", "Recibidos")), "—")
            return (direccion, partes[-3], mes, archivo.name)
        return ("—", "—", "—", archivo.name)

    def _cargar_seleccion(self) -> None:
        if self._trabajos_carga or self._lote_lista is not None:
            return
        if not self.app.cliente_actual:
            self.app.cambiar_cliente()
            return
        archivos = list(self._archivos_actuales)
        if not archivos:
            messagebox.showinfo("Bóveda", "No hay XML para la selección actual.", parent=self); return
        ajustes = self.app._pantallas.get("ajustes")
        limpiar = ajustes.limpiar_al_leer.get() if ajustes else False
        self._detalles_usados = True; self.app.mostrar_detalles(True); self._resumen.mostrar("Cargando selección en el catálogo…")
        cliente = self.app.cliente_actual
        externo = self._origen_externo
        self.app.ejecutar(lambda: self._run_carga(archivos, limpiar, cliente, externo), self._presentar_carga, "Cargando XML seleccionados")

    def _run_carga(self, archivos: list[Path], limpiar: bool, cliente: str | None = None, externo=None):
        cliente = cliente or self.app.cliente_actual
        if externo is None:
            externo = getattr(self, "_origen_externo", False)
        with Catalogo(self.app.db_path) as catalogo:
            resultado = importar_carpetas(catalogo, archivos, cliente, limpiar_antes=limpiar,
                                           cliente_actual=lambda: self.app.cliente_actual,
                                           copiar_a=Config() if externo else None)
            if resultado.uuids and not limpiar:
                catalogo.guardar_seleccion_boveda(cliente, resultado.uuids)
            return resultado

    def _presentar_carga(self, resultado) -> None:
        self.app.actualizar_resumen()
        if resultado.cliente == self.app.cliente_actual:
            for clave in ("admin40", "pagos", "nomina"):
                # Los visores se crean bajo demanda. Prepararlos aquí también
                # elimina búsquedas de la sesión anterior que ocultarían el lote.
                visor = self.app._pantallas.get(clave) or self.app._crear_pantalla(clave)
                visor._cliente_cargado = resultado.cliente
                visor._limpiar_filtros()
        hay_visibles = bool(resultado.uuids)
        self._resumen.mostrar("Selección cargada" if hay_visibles else "No se cargaron comprobantes visibles", tono="rojo" if resultado.errores else "verde", detalle=f"Procesados: {resultado.procesados} | Insertados: {resultado.insertados} | Ya existentes: {resultado.omitidos} | Vinculados al cliente: {resultado.asociados} | Errores: {resultado.errores}. Abre XML 4.0, pagos o nómina para verlos.")

        if resultado.detalle_errores:
            for detalle in resultado.detalle_errores[:10]:
                self.app.registro(f"ERROR: Importación XML: {detalle}")
            messagebox.showwarning(
                "XML que no se pudieron cargar",
                "Algunos archivos no se importaron. Los XML válidos siguen disponibles en los visores.\n\n"
                + "\n".join(resultado.detalle_errores[:3]),
                parent=self,
            )

        elif not hay_visibles:
            messagebox.showwarning("Carga sin comprobantes", "La selección no produjo comprobantes para este cliente. Verifica que los archivos sean CFDI 4.0 timbrados; la lista de nombres no confirma que se hayan importado.", parent=self)
