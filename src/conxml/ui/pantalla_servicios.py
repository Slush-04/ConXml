"""Descargas del SAT e historial local por cliente."""
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
from threading import Event
import webbrowser

import customtkinter as ctk

from conxml import servicios
from conxml.archivos import abrir_local
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.directorios import carpeta_cliente
from conxml.expediente import Duplicado
from conxml.sat import portal_documentos, cola_tramites
from conxml.sat.boveda_firma import certificado_guardado, archivos_guardados
from conxml.ui.modo_sat import ModoSAT, SEMI
from conxml.ui import theme as th
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, Encabezado, PanelCard, texto_adaptable


class PantallaServicio(ctk.CTkFrame):
    def __init__(self, parent, app, servicio):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.servicio = servicio
        self.titulo, self.url = servicios.SERVICIOS[servicio]
        self.cer = servicio == "certificados"
        self.configuracion = Config()
        self.botones = []
        self.cuerpo = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.cuerpo.pack(fill="both", expand=True, padx=14, pady=14)

    def al_mostrar(self):
        self.botones.clear()
        for w in self.cuerpo.winfo_children():
            w.destroy()
        self.cliente = self.app.cliente_actual
        with Catalogo(self.app.db_path) as db:
            fila = db.obtener_cliente(self.cliente) if self.cliente else None
        self.rfc = (fila["rfc"] or "").upper().strip() if fila else ""
        Encabezado(self.cuerpo, self.titulo, f"{fila['nombre']}  ·  {self.rfc}" if fila else
                   "Sin cliente seleccionado").pack(fill="x")
        try:
            self.ruta = servicios.carpeta(self.configuracion, self.cliente, self.rfc, self.servicio)
            archivos = servicios.archivos(self.configuracion, self.cliente, self.rfc, self.servicio)
        except (ValueError, OSError) as exc:
            self._texto(self.cuerpo, str(exc))
            BotonPrimario(self.cuerpo, "Cambiar cliente", self.app.cambiar_cliente).pack(anchor="w")
            return
        firma = certificado_guardado(self.configuracion, self.cliente)
        if self.cer and firma and firma not in archivos:
            archivos.insert(0, firma)
        fechas = {}
        for ruta in archivos:
            try:
                fechas[ruta] = ruta.stat().st_mtime
            except OSError:
                continue
        archivos = sorted(fechas, key=fechas.get, reverse=True)
        resumen = PanelCard(self.cuerpo, fondo=th.PRIMARIO_FONDO, border_width=0)
        resumen.pack(fill="x", pady=(12, 6))
        ultima = "Sin documentos guardados"
        if archivos:
            ultima = f"Último archivo local   ·   {datetime.fromtimestamp(fechas[archivos[0]]):%d/%m/%Y  %H:%M}"
            BotonSecundario(resumen, "Abrir último", lambda: self._abrir(archivos[0])).pack(side="right", padx=14)
        self._texto(resumen, ultima)
        if self.cer:
            panel = PanelCard(self.cuerpo)
            panel.pack(fill="x", pady=6)
            self._texto(panel, "Recupera certificados en el SAT e importa solo archivos .cer. Consulta la vigencia de e.firma y sellos digitales en el monitor.")
            barra = BarraAdaptable(panel)
            barra.pack(fill="x", padx=14, pady=(0, 14))
            barra.agregar(BotonPrimario(barra, "Recuperar en SAT", self._portal))
            barra.agregar(BotonSecundario(barra, "Ver vencimientos", lambda: self.app.navegar("vencimientos")))
        else:
            self.firma_local = bool(archivos_guardados(self.configuracion, self.cliente))
            self.modo = ModoSAT(self.cuerpo, self._actualizar_modo)
            self.modo.pack(fill="x", pady=6)
            barra = BarraAdaptable(self.modo)
            barra.pack(fill="x", padx=16, pady=(0, 14))
            self.descargar = barra.agregar(BotonPrimario(barra, "Descargar PDF", self._descargar))
            self.botones.append(self.descargar)
            self.indicador = barra.agregar(ctk.CTkLabel(barra, corner_radius=8, height=30,
                text="  e.firma local disponible  " if self.firma_local else "  Sin e.firma local  ",
                text_color=th.VERDE if self.firma_local else th.TEXTO_SECUNDARIO,
                fg_color=th.VERDE_FONDO if self.firma_local else th.FONDO_ENTRADA))
            if not self.firma_local:
                self.modo.elegir(SEMI)
            self._actualizar_modo()
        herramientas = BarraAdaptable(self.cuerpo)
        herramientas.pack(fill="x", pady=(8, 2))
        herramientas.agregar(BotonSecundario(herramientas, "Importar .cer" if self.cer else "Importar PDF", self._importar))
        herramientas.agregar(BotonSecundario(herramientas, "Carpeta del trámite", self._carpeta))
        herramientas.agregar(BotonSecundario(herramientas, "Carpeta del cliente", self._carpeta_cliente))
        if not self.cer:
            herramientas.agregar(BotonSecundario(herramientas, "Portal del SAT", self._portal))
        ctk.CTkLabel(self.cuerpo, text=f"Historial local  ·  {len(archivos)}", text_color=th.TEXTO,
                     font=(th.FUENTE, 16, "bold")).pack(anchor="w", pady=(16, 4))
        enlace = ctk.CTkLabel(self.cuerpo, text=str(self.ruta), text_color=th.PRIMARIO_TEXTO,
                              font=ctk.CTkFont(family=th.FUENTE, size=13, underline=True),
                              anchor="w", justify="left", cursor="hand2")
        enlace.pack(fill="x", pady=(0, 10))
        texto_adaptable(enlace, self.cuerpo)
        enlace.bind("<Button-1>", lambda _: self._carpeta())
        if not archivos:
            self._texto(self.cuerpo, "Aquí aparecerán los documentos que descargues o importes.")
        for ruta in archivos:
            tarjeta = PanelCard(self.cuerpo)
            tarjeta.pack(fill="x", pady=4)
            try:
                if self.cer:
                    detalle = servicios.certificado(ruta.read_bytes(), self.rfc)
                    if ruta == firma:
                        detalle = "e.firma guardada  ·  " + detalle
                else:
                    detalle = f"Guardado el {datetime.fromtimestamp(fechas[ruta]):%d/%m/%Y %H:%M}"
                BotonSecundario(tarjeta, "Abrir", lambda p=ruta: self._abrir(p)).pack(
                    side="right", padx=12)
            except (OSError, ValueError, RuntimeError) as exc:
                detalle = f"No se pudo verificar el archivo. {exc}"
            self._texto(tarjeta, detalle + "\n" + ruta.name)

    @staticmethod
    def _texto(parent, texto):
        label = ctk.CTkLabel(parent, text=texto, justify="left", anchor="w", text_color=th.TEXTO)
        label.pack(fill="x", padx=14, pady=12)
        texto_adaptable(label, parent, 180 if "\n" in texto else 32)

    def _actualizar_modo(self):
        falta = self.modo.automatica and not self.firma_local
        self.descargar.configure(text="Configurar e.firma" if falta else "Descargar PDF",
                                 state="disabled" if self.app._ocupada else "normal")

    def _descargar(self):
        if self.app._ocupada or self.app.cliente_actual != self.cliente:
            return
        if not self.modo.automatica:
            self._solicitar()
            return
        if not self.firma_local:
            self.app.navegar("descargas")
            return
        from conxml.ui.navegador_sat import NavegadorSAT
        solicitud = cola_tramites.Solicitud(self.cliente, self.rfc, self.servicio)
        clave = simpledialog.askstring(self.titulo,
            f"{self.rfc}\nContraseña de e.firma solo para esta solicitud.",
            show="●", parent=self.winfo_toplevel())
        if not clave or self.app.cliente_actual != solicitud.cliente or self.app._ocupada:
            return
        cancelar = Event()
        vista = NavegadorSAT(self, cancelar.set)
        vista.informar(self.titulo)

        def trabajo():
            nonlocal clave
            try:
                return cola_tramites.consultar(self.configuracion, solicitud, cancelar, clave, vista)
            finally:
                clave = None

        def recibir(resultado):
            estado = "Detenido" if cancelar.is_set() else cola_tramites.archivar(
                self.configuracion, solicitud, resultado)
            vista.terminar(estado)
            if self.app._pantalla_actual is self and self.app.cliente_actual == solicitud.cliente:
                self.al_mostrar()

        if not self.app.ejecutar(trabajo, recibir, "Consultando " + self.titulo):
            vista.destroy()

    def _solicitar(self):
        cliente, rfc, tramite = self.cliente, self.rfc, self.servicio

        def recibir(resultado):
            if not resultado.pdf:
                messagebox.showwarning(self.titulo, resultado.mensaje, parent=self.app)
                return
            try:
                with Catalogo(self.app.db_path, solo_lectura=True) as db:
                    anterior = db.obtener_cliente(cliente)
                if not anterior or not anterior["activo"] or anterior["rfc"] != rfc:
                    raise ValueError("Cambió el registro del cliente durante el trámite.")
                servicios.guardar_descarga(self.configuracion, cliente, rfc, tramite, resultado.pdf)
            except Duplicado:
                mensaje = f"El PDF de {rfc} ya estaba en el historial."
            except (ValueError, OSError) as exc:
                messagebox.showwarning(self.titulo, f"No se archivó el documento. {exc}", parent=self.app)
                return
            else:
                mensaje = f"PDF de {rfc} guardado en el historial del trámite."
            if self.app._pantalla_actual is self:
                self.al_mostrar()
            messagebox.showinfo(self.titulo, mensaje, parent=self.app)

        self.app.ejecutar(lambda: portal_documentos.solicitar(tramite, rfc), recibir,
                          "Esperando el PDF · Inicia sesión en la ventana del SAT")

    def _portal(self):
        if not webbrowser.open(self.url):
            messagebox.showerror(self.titulo, f"Abre esta dirección en tu navegador\n{self.url}", parent=self)

    def _abrir(self, ruta):
        try:
            abrir_local(ruta)
        except OSError as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)

    def _carpeta_cliente(self):
        if self.app.cliente_actual != self.cliente:
            return
        try:
            self._abrir(carpeta_cliente(self.configuracion, self.cliente, self.rfc))
        except (ValueError, OSError) as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)

    def _carpeta(self):
        if self.app.cliente_actual != self.cliente:
            return
        try:
            self.ruta.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._abrir(self.ruta)
        except OSError as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)

    def _importar(self):
        nombre = filedialog.askopenfilename(parent=self, title=self.titulo,
            filetypes=[("Certificado", "*.cer") if self.cer else ("Documento", "*.pdf")])
        if not nombre:
            return
        try:
            servicios.importar(self.configuracion, self.cliente, self.rfc, self.servicio, Path(nombre))
        except (OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)
            return
        self.al_mostrar()
        if self.cer:
            self.app.control_fiscal.actualizar()
