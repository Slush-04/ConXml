"""Trámites asistidos del SAT por cliente."""
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
import webbrowser

import customtkinter as ctk

from conxml import servicios
from conxml.archivos import abrir_local
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.expediente import Duplicado
from conxml.sat import portal_documentos
from conxml.sat.boveda_firma import certificado_guardado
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
            archivos = sorted(self.ruta.glob("*.cer" if self.cer else "*.pdf"), reverse=True)
        except (ValueError, OSError) as exc:
            self._texto(self.cuerpo, str(exc))
            BotonPrimario(self.cuerpo, "Cambiar cliente", self.app.cambiar_cliente).pack(anchor="w")
            return
        panel = PanelCard(self.cuerpo)
        panel.pack(fill="x", pady=14)
        if self.cer:
            ayuda = ("Recupera tu e.firma o sello digital en el SAT e importa solo el archivo .cer. "
                     "La vigencia se calcula por fecha. Consulta el SAT para verificar revocaciones.")
        else:
            ayuda = ("Usa la e.firma local para automatizar el acceso. En Acceso asistido, inicia sesión en el SAT. "
                     "ConXml intentará generar y archivar el documento. Si el portal muestra una opción "
                     "de descarga, puedes pulsarla en esa misma ventana. Ciérrala para cancelar.")
        self._texto(panel, ayuda)
        barra = BarraAdaptable(panel)
        barra.pack(fill="x", padx=14, pady=(0, 14))
        if self.cer:
            barra.agregar(BotonPrimario(barra, "Abrir portal SAT", self._portal))
        else:
            barra.agregar(BotonPrimario(barra, "Usar e.firma local", self._cola))
            solicitar = barra.agregar(BotonSecundario(barra, "Acceso asistido", self._solicitar))
            self.botones.append(solicitar)
            if self.app._ocupada:
                solicitar.configure(state="disabled")
            barra.agregar(BotonSecundario(barra, "Abrir portal SAT", self._portal))
        barra.agregar(BotonSecundario(barra, "Importar .cer" if self.cer else "Importar PDF",
                        self._importar))
        barra.agregar(BotonSecundario(barra, "Abrir carpeta", self._carpeta))
        firma = certificado_guardado(self.configuracion, self.cliente)
        if self.cer and firma.is_file():
            archivos.insert(0, firma)
        self._texto(self.cuerpo, f"Expediente local  ·  {len(archivos)} archivos" if archivos
                    else "Todavía no hay archivos para este trámite.")
        for ruta in archivos:
            tarjeta = PanelCard(self.cuerpo)
            tarjeta.pack(fill="x", pady=4)
            try:
                if self.cer:
                    detalle = servicios.certificado(ruta.read_bytes(), self.rfc)
                    if ruta == firma:
                        detalle = "e.firma guardada  ·  " + detalle
                else:
                    detalle = f"Importado el {datetime.fromtimestamp(ruta.stat().st_mtime):%d/%m/%Y %H:%M}"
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

    def _cola(self):
        self.app.navegar("cola_sat")
        self.app._pantalla_actual.preparar(self.servicio)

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
                mensaje = f"El PDF de {rfc} ya estaba guardado en su expediente."
            except (ValueError, OSError) as exc:
                messagebox.showwarning(self.titulo, f"No se archivó el documento. {exc}", parent=self.app)
                return
            else:
                mensaje = f"PDF de {rfc} guardado en el expediente fiscal."
            if self.app._pantalla_actual is self:
                self.al_mostrar()
            elif self.app._clave_pantalla == "expediente":
                self.app._pantalla_actual.refrescar()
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

    def _carpeta(self):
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
