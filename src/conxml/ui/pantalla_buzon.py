"""Control de revisiones asistidas del Buzón Tributario."""
from datetime import datetime
import sqlite3
from queue import Queue
from threading import Event, Thread
from tkinter import messagebox, simpledialog
import webbrowser

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.sat import buzon
from conxml.ui.pantalla_fiscal import PanelFiscal
from conxml.ui.widgets import BotonPrimario, BotonSecundario


def fecha_local(fecha):
    return datetime.fromisoformat(fecha).astimezone().strftime("%d/%m/%Y %H:%M") if fecha else "—"


class PantallaBuzon(PanelFiscal):
    def __init__(self, parent, app):
        super().__init__(parent, app, "Buzón Tributario",
            "Seguimiento de clientes activos. Verifica el RFC en el SAT antes de registrar.",
            {"Cliente": 180, "RFC": 135, "Notificaciones": 125, "Comunicados": 115,
             "Última revisión": 155, "Último intento": 155})
        self.buscador("Cliente o RFC")
        self.barra.agregar(BotonSecundario(self.barra, "Actualizar lista local", self.al_mostrar))
        self.cancelar = None
        self.consultar = self.barra.agregar(BotonPrimario(self.barra, "Consultar bandejas", self.iniciar))
        self.boton_abrir.configure(text="Abrir portal SAT")
        self.botones = [self.boton_abrir]
        for clase, texto, accion in (
            (BotonPrimario, "Registrar revisión", self.registrar),
            (BotonSecundario, "Registrar fallo", lambda: self.registrar(True)),
            (BotonSecundario, "Historial", self.historial),
        ):
            self.botones.append(self.acciones.agregar(clase(self.acciones, texto, accion)))
        self.pie.configure(text="Los conteos corresponden a la última revisión completa. Un fallo conserva los datos anteriores. "
                                "Abrir el portal no registra una revisión ni abre notificaciones.")
        self.filas = []

    def iniciar(self):
        if self.cancelar is not None:
            self.cancelar.set()
            return
        cliente = self.elegido()
        if not cliente or not cliente[1]:
            messagebox.showinfo(self.titulo, "Selecciona un cliente con RFC.", parent=self)
            return
        clave, rfc, nombre = cliente
        automatico = messagebox.askyesnocancel(self.titulo,
                f"{nombre} · {rfc}\n¿Usar la e.firma de la bóveda para consultar las dos bandejas?\n"
                "Elige Sí para usar la clave del llavero o introducirla solo para esta consulta.\n"
                "Elige No para iniciar sesión manualmente en el navegador.\n"
                "ConXml solo consulta los listados.", parent=self)
        if automatico is None:
            return
        from conxml.config import Config
        from conxml.sat.portal_buzon import consultar, firma_buzon
        from conxml.sat.autorizacion_periodica import clave_local
        from conxml.sat.descarga_masiva import ErrorDescargaSAT
        config = Config()
        password = None
        if automatico:
            try:
                password = clave_local(config, clave)
            except ErrorDescargaSAT:
                password = simpledialog.askstring("ConXml · Desbloquear e.firma",
                    f"{nombre} · {rfc}\nContraseña de la llave .key para esta consulta. No se guardará.",
                    show="*", parent=self)
                if not password:
                    return
        cancelar = self.cancelar = Event()
        resultados = Queue()
        self.consultar.configure(text="Cancelar consulta")
        anterior = self.pie.cget("text")

        def ejecutar():
            nonlocal password
            try:
                fiel = firma_buzon(config, clave, rfc, password) if automatico else None
                password = None
                resultado = consultar(rfc, cancelar, resultados.put, fiel=fiel)
                fiel = None
            except ValueError as exc:
                resultado = str(exc)
            except Exception:
                resultado = "Se interrumpió la consulta. Revisa el navegador y vuelve a intentar."
            finally:
                password = None
            resultados.put((resultado,))

        def comprobar():
            while not resultados.empty():
                evento = resultados.get_nowait()
                if isinstance(evento, str):
                    self.pie.configure(text=f"{nombre} · {evento}")
                    continue
                self.cancelar = None
                self.consultar.configure(text="Consultar bandejas")
                self.pie.configure(text=anterior)
                if cancelar.is_set():
                    return
                resultado = evento[0]
                if isinstance(resultado, str):
                    messagebox.showwarning(self.titulo, resultado, parent=self)
                    return
                n, c = resultado
                if messagebox.askyesno(self.titulo, f"{nombre} · {rfc}\n{n} notificaciones pendientes"
                        f" · {c} comunicados sin leer.\n¿Guardar esta revisión?", parent=self):
                    try:
                        with Catalogo(self.app.db_path) as catalogo:
                            buzon.registrar(catalogo.conn, clave, rfc, n, c, asistido=True)
                    except (ValueError, sqlite3.Error) as exc:
                        messagebox.showerror(self.titulo, str(exc), parent=self)
                    self.al_mostrar()
                return
            self.after(200, comprobar)

        Thread(target=ejecutar, daemon=True).start()
        comprobar()

    def al_ocultar(self):
        if self.cancelar is not None:
            self.cancelar.set()

    def al_mostrar(self):
        self.filas = []
        try:
            with Catalogo(self.app.db_path) as catalogo:
                datos = buzon.panel(catalogo.conn)
        except sqlite3.Error:
            self.refrescar()
            self.resumen.configure(text="No se pudo consultar el historial local. Intenta actualizar la lista.")
            return
        pendientes = fallos = sin_revision = 0
        for clave, nombre, rfc, fecha, n, c, intento, fallo in datos:
            pendientes += bool(n or c)
            fallos += fallo
            sin_revision += fecha is None
            estado = "Pendiente" if n else "Por vencer" if c or fallo else ""
            valores = (nombre, rfc or "Sin RFC", str(n) if fecha else "—", str(c) if fecha else "—",
                       fecha_local(fecha), "Fallido · " + fecha_local(intento) if fallo else "Correcto" if fecha else "—")
            self.filas.append(((clave, rfc, nombre), valores, estado))
        self.resumen.configure(text=f"{len(datos)} clientes   ·   {pendientes} con pendientes   ·   "
                                    f"{sin_revision} sin revisión completa   ·   {fallos} con último intento fallido")
        self.refrescar()

    def refrescar(self):
        self.mostrar(self.filas)

    def seleccion(self):
        for boton in self.botones:
            boton.configure(state="normal" if self.elegido() and self.elegido()[1] else "disabled")

    def abrir(self):
        cliente = self.elegido()
        if not cliente or not cliente[1]:
            return
        if messagebox.askokcancel(self.titulo, f"{cliente[2]} · {cliente[1]}\n\n"
                "Selecciona Iniciar sesión en el sitio del SAT. Verifica el RFC y cierra la sesión al terminar. "
                "Abrir una notificación oficial puede generar un acuse.", parent=self):
            try:
                if webbrowser.open_new_tab(buzon.PORTAL):
                    return
            except (OSError, webbrowser.Error):
                pass
            messagebox.showerror(self.titulo, f"No se pudo abrir el navegador.\n{buzon.PORTAL}", parent=self)

    def registrar(self, fallo=False):
        if not self.elegido():
            return
        clave, rfc, nombre = self.elegido()
        titulo = f"{nombre} · {rfc}"
        cantidades = []
        if not fallo:
            for tipo in ("Notificaciones pendientes", "Comunicados pendientes"):
                valor = simpledialog.askinteger(titulo, tipo, minvalue=0, maxvalue=999999, parent=self)
                if valor is None:
                    return
                cantidades.append(valor)
        detalle = "Intento fallido" if fallo else f"{cantidades[0]} notificaciones y {cantidades[1]} comunicados pendientes"
        if not messagebox.askyesno(self.titulo, f"{titulo}\n{detalle}\n\n¿Guardar en el historial local?", parent=self):
            return
        try:
            with Catalogo(self.app.db_path) as catalogo:
                buzon.registrar(catalogo.conn, clave, rfc, *cantidades)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)
        self.al_mostrar()

    def historial(self):
        if not self.elegido():
            return
        clave, rfc, nombre = self.elegido()
        try:
            with Catalogo(self.app.db_path) as catalogo:
                filas = buzon.historial(catalogo.conn, clave, rfc)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)
            return
        ventana = ctk.CTkToplevel(self)
        ventana.title(f"Historial · {nombre} · {rfc}")
        ventana.transient(self.winfo_toplevel())
        texto = ctk.CTkTextbox(ventana, width=610, height=320)
        texto.pack(fill="both", expand=True, padx=12, pady=12)
        if not filas:
            texto.insert("end", "Sin revisiones registradas.")
        for fecha, origen, n, c in filas:
            detalle = "Intento fallido" if n is None else f"Notificaciones pendientes {n} · Comunicados pendientes {c}"
            texto.insert("end", f"{fecha_local(fecha)} · {origen} · {detalle}\n")
        texto.configure(state="disabled")
