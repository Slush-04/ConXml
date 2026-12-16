"""Selección explícita y seguimiento de trámites locales con e.firma."""
from collections import deque
from threading import Event
from tkinter import messagebox, simpledialog, ttk

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat import cola_tramites as cola
from conxml.sat.cola_tramites import archivos_guardados
from conxml.sat.descarga_masiva import ErrorDescargaSAT
from conxml.ui import theme as th
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, Encabezado, PanelCard, texto_adaptable


class PantallaCola(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.configuracion = Config()
        self.clientes = {}
        self.desbloqueadas = {}
        self.estados = {}
        self.pendientes = deque()
        self.cancelar = Event()
        self.activa = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        Encabezado(self, "Cola de trámites",
            "El formulario oficial del SAT usa tu e.firma en el navegador local. "
            "ConXml verifica la firma antes del envío. Evita interactuar con Chrome durante el lote.").grid(
                row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        barra = BarraAdaptable(self)
        barra.grid(row=1, column=0, sticky="ew", padx=16, pady=6)
        self.opciones = {}
        for servicio, nombre in (("opinion", "Opinión 32-D"), ("constancia", "Constancia fiscal")):
            casilla = barra.agregar(ctk.CTkCheckBox(barra, text=nombre, command=self._conteo))
            casilla.select()
            self.opciones[servicio] = casilla
        self.visible = barra.agregar(ctk.CTkCheckBox(barra, text="Automático visible"))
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
        self.tabla.bind("<<TreeviewSelect>>", self._conteo)
        acciones = BarraAdaptable(self)
        acciones.grid(row=3, column=0, sticky="ew", padx=16, pady=6)
        self.ejecutar = acciones.agregar(BotonPrimario(acciones, "Ejecutar con e.firma", self.iniciar))
        self.desbloquear = acciones.agregar(BotonSecundario(acciones, "Desbloquear para el lote", self._desbloquear))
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

    def al_ocultar(self):
        if not self.activa:
            self.desbloqueadas.clear()

    def preparar(self, servicio):
        if not self.activa:
            for clave, opcion in self.opciones.items():
                opcion.select() if clave == servicio else opcion.deselect()
            self._conteo()

    def _fila(self, iid):
        c = self.clientes[iid]
        estado = "Guardada" if archivos_guardados(self.configuracion, c["clave"]) else "Sin archivos"
        if c["clave"] in self.desbloqueadas:
            estado = "Desbloqueada"
        if not c["rfc"]:
            estado = "Falta RFC"
        valores = [c["nombre"], c["rfc"], estado]
        for s in self.opciones:
            detalle = self.estados.get(cola.Solicitud(c["clave"], c["rfc"], s), "—")
            valores.append(detalle if len(detalle) <= 20 else "Revisar")
        self.tabla.item(iid, values=valores)

    def _todos(self):
        self.tabla.selection_set(self.tabla.get_children())

    def _limpiar(self):
        self.tabla.selection_remove(self.tabla.selection())
        self.desbloqueadas.clear()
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
        self.desbloquear.configure(state="normal" if len(seleccion) == 1 else "disabled")
        detalle = "Usa Ctrl o ⌘ y clic para seleccionar varios. Desbloquea solo si falta autorización local."
        if len(seleccion) == 1:
            c = seleccion[0]
            mensajes = [self.estados.get(cola.Solicitud(c["clave"], c["rfc"], s), "") for s in self.opciones]
            errores = [m for m in mensajes if len(m) > 20]
            if errores:
                detalle = " · ".join(dict.fromkeys(errores))
        self.pie.configure(text=f"{len(seleccion)} clientes · {cantidad} trámites. {detalle}")

    def _desbloquear(self):
        c, = self._seleccion()
        if not archivos_guardados(self.configuracion, c["clave"]):
            messagebox.showinfo("e.firma", "Primero guarda los archivos en Descargas SAT.", parent=self)
            return
        password = simpledialog.askstring("Desbloqueo local", f"Contraseña de la e.firma de {c['rfc']}\n"
            "Se usará solo en este equipo para el próximo lote.", show="●", parent=self)
        if not password:
            return
        try:
            self.desbloqueadas[c["clave"]] = cola.desbloquear(self.configuracion, c["clave"], c["rfc"], password)
        except ErrorDescargaSAT as exc:
            messagebox.showerror("e.firma", str(exc), parent=self)
        finally:
            password = None
        self._fila(self.tabla.selection()[0])

    def _bloquear(self, activa):
        self.activa = activa
        for control in (*self.opciones.values(), self.visible, self.todos, self.limpiar, self.desbloquear, self.ejecutar):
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
        self.pendientes = deque(self.lote)
        self.cancelar.clear()
        self._bloquear(True)
        if self.vista and self.vista.winfo_exists():
            self.vista.destroy()
        self.vista = None
        if self.visible.get():
            from conxml.ui.navegador_sat import NavegadorSAT
            self.vista = NavegadorSAT(self, self._detener)
        self.indices = {c["clave"]: i for i, c in self.clientes.items()}
        for solicitud in self.lote:
            self._estado(solicitud, "Pendiente")
        self._siguiente()

    def _estado(self, solicitud, estado):
        self.estados[solicitud] = estado
        self._fila(self.indices[solicitud.cliente])

    def _detener(self):
        self.cancelar.set()
        self.pie.configure(text="Deteniendo la cola. No se iniciarán más trámites.")

    def _siguiente(self):
        if self.cancelar.is_set() or self.app._cierre_solicitado or not self.pendientes:
            for pendiente in self.pendientes:
                self._estado(pendiente, "Detenido")
            self.pendientes.clear()
            self.desbloqueadas.clear()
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
        def trabajo():
            return cola.consultar(self.configuracion, solicitud, self.cancelar,
                                  self.desbloqueadas.get(solicitud.cliente), self.vista)

        def recibir(resultado):
            estado = "Detenido" if self.cancelar.is_set() else cola.archivar(self.configuracion, solicitud, resultado)
            if self.vista:
                self.vista.informar(estado)
            self._estado(solicitud, estado)
            if not any(p.cliente == solicitud.cliente for p in self.pendientes) or resultado.fallo_acceso:
                self.desbloqueadas.pop(solicitud.cliente, None)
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
