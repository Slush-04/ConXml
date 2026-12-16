"""Selección explícita y seguimiento de trámites locales con e.firma."""
from collections import deque
from threading import Event
from tkinter import simpledialog, ttk

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat import cola_tramites as cola
from conxml.sat.cola_tramites import archivos_guardados
from conxml.ui import theme as th
from conxml.ui.modo_sat import AUTO, ModoSAT
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, Encabezado, PanelCard, texto_adaptable


class PantallaCola(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.configuracion = Config()
        self.clientes = {}
        self.estados = {}
        self.pendientes = deque()
        self.cancelar = Event()
        self.activa = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        Encabezado(self, "Cola de trámites", "Selecciona los documentos y clientes. Cada trámite usa una sesión independiente.").grid(
            row=0, column=0, sticky="ew", padx=16, pady=(12, 4))
        superior = ctk.CTkFrame(self, fg_color="transparent")
        superior.grid(row=1, column=0, sticky="ew", padx=16, pady=4)
        self.modo = ModoSAT(superior, self._conteo)
        self.modo.pack(fill="x")
        barra = BarraAdaptable(superior)
        barra.pack(fill="x", pady=(8, 0))
        self.opciones = {}
        for servicio, nombre in (("opinion", "Opinión 32-D"), ("constancia", "Constancia fiscal")):
            casilla = barra.agregar(ctk.CTkCheckBox(barra, text=nombre, command=self._conteo))
            casilla.select()
            self.opciones[servicio] = casilla
        self.visible = barra.agregar(ctk.CTkCheckBox(barra, text="Mostrar navegador y diagnóstico"))
        self.visible.select()
        self.vista = None
        self.todos = barra.agregar(BotonSecundario(barra, "Seleccionar todos", self._todos))
        self.limpiar = barra.agregar(BotonSecundario(barra, "Limpiar selección", self._limpiar))
        panel = PanelCard(self)
        panel.grid(row=2, column=0, sticky="nsew", padx=16, pady=6)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        columnas = {"Cliente": 160, "RFC": 134, "e.firma local": 118, "Opinión 32-D": 150, "Constancia": 150}
        self.tabla = ttk.Treeview(panel, columns=tuple(columnas), show="headings",
                                  style="Tabla.Treeview", height=4, selectmode="extended")
        self.tabla.grid(row=0, column=0, sticky="nsew", padx=(10, 0), pady=(10, 0))
        for campo, ancho in columnas.items():
            self.tabla.heading(campo, text=campo, anchor="w")
            self.tabla.column(campo, width=ancho, minwidth=ancho)
        for eje, fila, col, lado in (("vertical", 0, 1, "ns"), ("horizontal", 1, 0, "ew")):
            vertical = eje == "vertical"
            scroll = ttk.Scrollbar(panel, orient=eje, command=self.tabla.yview if vertical else self.tabla.xview)
            scroll.grid(row=fila, column=col, sticky=lado)
            self.tabla.configure(**{"yscrollcommand" if vertical else "xscrollcommand": scroll.set})
        for etiqueta, color in (("ok", th.VERDE), ("activo", th.PRIMARIO), ("revisar", th.AMBAR)):
            self.tabla.tag_configure(etiqueta, foreground=color)
        self.tabla.bind("<<TreeviewSelect>>", self._conteo)
        acciones = BarraAdaptable(self)
        acciones.grid(row=3, column=0, sticky="ew", padx=16, pady=6)
        self.ejecutar = acciones.agregar(BotonPrimario(acciones, "Iniciar descargas", self.iniciar))
        self.expediente = acciones.agregar(BotonSecundario(acciones, "Expediente fiscal", lambda: self.app.navegar("expediente")))
        self.progreso = ctk.CTkProgressBar(self, height=5, progress_color=th.VERDE, fg_color=th.BORDE)
        self.progreso.grid(row=5, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.progreso.set(0)
        self.detener = acciones.agregar(BotonSecundario(acciones, "Detener", self._detener))
        self.detener.configure(state="disabled")
        self.pie = ctk.CTkLabel(self, text="", justify="left", anchor="w", text_color=th.TEXTO_SECUNDARIO)
        self.pie.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 10))
        texto_adaptable(self.pie, self)

    def al_mostrar(self):
        if self.activa:
            return
        with Catalogo(self.app.db_path, solo_lectura=True) as db:
            clientes = db.clientes_detalle()
        self.tabla.delete(*self.tabla.get_children())
        self.clientes = {str(i): c for i, c in enumerate(clientes)}
        for iid, cliente in self.clientes.items():
            self.tabla.insert("", "end", iid=iid)
            self._fila(iid)
            if cliente["clave"] == self.app.cliente_actual:
                self.tabla.selection_set(iid)
                self.tabla.see(iid)
        self._conteo()

    def preparar(self, servicio, modo=AUTO):
        if not self.activa:
            self.modo.elegir(modo, avisar=False)
            for clave, opcion in self.opciones.items():
                opcion.select() if clave == servicio else opcion.deselect()
            self._conteo()

    def _fila(self, iid):
        c = self.clientes[iid]
        estado = "Guardada" if archivos_guardados(self.configuracion, c["clave"]) else "Sin archivos"
        if not c["rfc"]:
            estado = "Falta RFC"
        valores = [c["nombre"], c["rfc"], estado]
        for s in self.opciones:
            detalle = self.estados.get(cola.Solicitud(c["clave"], c["rfc"], s), "—")
            if detalle.startswith("Omitido"):
                detalle = "Omitido"
            valores.append(detalle if len(detalle) <= 20 else "Revisar")
        tag = ""
        if "En proceso" in valores[3:]:
            tag = "activo"
        elif "Revisar" in valores[3:]:
            tag = "revisar"
        elif any(v in ("Archivado", "Ya archivado") for v in valores[3:]):
            tag = "ok"
        self.tabla.item(iid, values=valores, tags=(tag,) if tag else ())

    def _todos(self):
        self.tabla.selection_set(self.tabla.get_children())

    def _limpiar(self):
        self.tabla.selection_remove(self.tabla.selection())
        for iid in self.clientes:
            self._fila(iid)

    def _seleccion(self):
        return [self.clientes[i] for i in self.tabla.selection()]

    def _tramites(self):
        return [s for s, opcion in self.opciones.items() if opcion.get()]

    def _conteo(self, evento=None):
        if self.activa:
            return
        seleccion = self._seleccion()
        cantidad = len(seleccion) * len(self._tramites())
        self.ejecutar.configure(state="normal" if cantidad else "disabled")
        self.visible.configure(state="normal" if self.modo.automatica else "disabled")
        if not self.modo.automatica:
            self.visible.select()
        self.ejecutar.configure(text=f"Iniciar descargas ({cantidad})")
        detalle = "Usa Ctrl o ⌘ y clic para seleccionar varios."
        if self.modo.automatica:
            faltan = sum(not archivos_guardados(self.configuracion, c["clave"]) for c in seleccion)
            if faltan:
                detalle = f"Sin e.firma local en {faltan} cliente(s). Puedes usar el modo semiautomático."
        if len(seleccion) == 1:
            c = seleccion[0]
            mensajes = [self.estados.get(cola.Solicitud(c["clave"], c["rfc"], s), "") for s in self.opciones]
            errores = [m for m in mensajes if len(m) > 20]
            if errores:
                detalle = " · ".join(dict.fromkeys(errores))
        self.pie.configure(text=f"{len(seleccion)} clientes · {cantidad} trámites. {detalle}")

    def _bloquear(self, activa):
        self.activa = activa
        for control in (*self.opciones.values(), self.modo.selector, self.expediente, self.visible, self.todos, self.limpiar, self.ejecutar):
            control.configure(state="disabled" if activa else "normal")
        self.detener.configure(state="normal" if activa else "disabled")
        self.tabla.configure(selectmode="none" if activa else "extended")

    def iniciar(self):
        if self.activa:
            return
        if self.app._ocupada:
            self.pie.configure(text="Espera a que termine la operación actual y vuelve a ejecutar el lote.")
            return
        self.lote = cola.crear_lote(self._seleccion(), self._tramites())
        if not self.lote:
            return
        self.automatica = self.modo.automatica
        self.terminados = 0
        self.progreso.set(0)
        self.pendientes = deque(self.lote)
        self.cancelar.clear()
        self._bloquear(True)
        if self.vista and self.vista.winfo_exists():
            self.vista.destroy()
        self.vista = None
        if self.visible.get():
            from conxml.ui.navegador_sat import NavegadorSAT
            self.vista = NavegadorSAT(self, self._detener)
            self.vista.nombre.configure(text="SAT · " + self.modo.selector.get())
        self.indices = {c["clave"]: i for i, c in self.clientes.items()}
        for solicitud in self.lote:
            self._estado(solicitud, "Pendiente")
        self._siguiente()

    def _estado(self, solicitud, estado):
        self.estados[solicitud] = estado
        if estado not in ("Pendiente", "En proceso"):
            self.terminados += 1
            self.progreso.set(self.terminados / len(self.lote))
        self._fila(self.indices[solicitud.cliente])

    def _detener(self):
        self.cancelar.set()
        self.pie.configure(text="Deteniendo la cola. No se iniciarán más trámites.")

    def _siguiente(self):
        if self.cancelar.is_set() or self.app._cierre_solicitado or not self.pendientes:
            for pendiente in self.pendientes:
                self._estado(pendiente, "Detenido")
            self.pendientes.clear()
            for iid in self.clientes:
                self._fila(iid)
            self._bloquear(False)
            self._conteo()
            estados = [self.estados[s] for s in self.lote]
            correctos = estados.count("Archivado") + estados.count("Ya archivado")
            detenidos = estados.count("Detenido")
            if self.vista:
                self.vista.terminar(f"Lote terminado · {correctos} de {len(estados)} documentos disponibles")
            self.pie.configure(text=f"{correctos} archivados o existentes · {detenidos} detenidos · "
                f"{len(estados) - correctos - detenidos} por revisar. Selecciona una fila para ver el detalle.")
            return
        solicitud = self.pendientes.popleft()
        self._estado(solicitud, "En proceso")
        self.tabla.see(self.indices[solicitud.cliente])
        self.pie.configure(text=f"Trámite {len(self.lote) - len(self.pendientes)} de {len(self.lote)} · "
                           f"{solicitud.rfc} · Puedes detener el lote en cualquier momento.")
        if self.vista:
            self.vista.informar("Opinión 32-D" if solicitud.servicio == "opinion" else "Constancia fiscal")
        clave = None
        if not self.automatica and self.vista:
            self.vista.informar(f"Inicia sesión en el SAT para {solicitud.rfc}")
        if self.automatica and archivos_guardados(self.configuracion, solicitud.cliente):
            nombre = "Opinión 32-D" if solicitud.servicio == "opinion" else "Constancia fiscal"
            clave = simpledialog.askstring("ConXml · " + nombre,
                f"{nombre} · {solicitud.rfc}\nContraseña de e.firma solo para esta solicitud.\n"
                "Cancelar detiene el lote.", show="●", parent=self.vista or self.winfo_toplevel())
            if not clave or self.cancelar.is_set():
                self.cancelar.set()
                self._estado(solicitud, "Detenido")
                self._siguiente()
                return

        def trabajo():
            nonlocal clave
            try:
                if not self.automatica:
                    return cola.consultar_asistido(self.configuracion, solicitud, self.cancelar, self.vista)
                return cola.consultar(self.configuracion, solicitud, self.cancelar, clave, self.vista)
            finally:
                clave = None

        def recibir(resultado):
            estado = "Detenido" if self.cancelar.is_set() else cola.archivar(self.configuracion, solicitud, resultado)
            if self.vista:
                self.vista.informar(estado)
            self._estado(solicitud, estado)
            if resultado.fallo_acceso and not self.cancelar.is_set():
                restantes = deque()
                for pendiente in self.pendientes:
                    if pendiente.rfc == solicitud.rfc:
                        motivo = "Omitido por fallo de acceso previo del mismo RFC"
                        self._estado(pendiente, motivo)
                        if self.vista:
                            self.vista.informar(motivo)
                    else:
                        restantes.append(pendiente)
                self.pendientes = restantes
            self._siguiente()

        if not self.app.ejecutar(trabajo, recibir, "Consultando documentos en el SAT con e.firma local"):
            self.cancelar.set()
            self._estado(solicitud, "Detenido")
            self._siguiente()
