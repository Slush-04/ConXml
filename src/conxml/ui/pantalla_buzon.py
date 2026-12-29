"""Control de revisiones asistidas del Buzón Tributario."""
from datetime import datetime
import sqlite3
from queue import Queue
from threading import Event, Thread
from tkinter import messagebox, simpledialog
import webbrowser

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat import buzon, lote_buzon as lote
from conxml.ui.pantalla_fiscal import PanelFiscal
from conxml.ui import theme as th
from conxml.ui.widgets import BotonPrimario, BotonSecundario


def fecha_local(fecha):
    return datetime.fromisoformat(fecha).astimezone().strftime("%d/%m/%Y %H:%M") if fecha else "—"


class PantallaBuzon(PanelFiscal):
    def __init__(self, parent, app):
        super().__init__(parent, app, "Buzón Tributario",
            "Solo listados del SAT. Las alertas registran aumentos y primeras lecturas con pendientes.",
            {"Cliente": 180, "RFC": 135, "Notificaciones": 125, "Comunicados": 115,
             "Estado": 174, "e.firma": 126, "Última completa": 158, "Origen": 100, "Último intento": 175})
        self.configuracion = Config()
        panel = self.resumen.master
        panel.rowconfigure(1, weight=0)
        panel.rowconfigure(2, weight=1)
        self.tabla.grid_configure(row=2)
        self.actividad = ctk.CTkLabel(panel, text="", anchor="w", justify="left", text_color=th.TEXTO_SECUNDARIO)
        self.actividad.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        from conxml.ui.widgets import texto_adaptable
        texto_adaptable(self.actividad, panel)
        self.lote_activo = False
        self.autorizados = 0
        self.buscador("Cliente, RFC o estado")
        self.filtro = self.barra.agregar(ctk.CTkOptionMenu(self.barra, width=142,
            values=["Todos", "Con alertas", "Pendientes", "Fallos", "Sin revisión", "Autorizados", "Sin autorizar"],
            command=lambda _: self.refrescar()))
        self.btn_lote = self.barra.agregar(BotonPrimario(self.barra, "Consultar autorizados", self.masiva))
        self.btn_hora = self.barra.agregar(BotonSecundario(self.barra, "Programar", self.programar))
        self.btn_alertas = self.barra.agregar(BotonSecundario(self.barra, "Alertas", self.alertas))
        self.barra.agregar(BotonSecundario(self.barra, "Actualizar lista local", self.al_mostrar))
        self.cancelar = None
        self.consultar = self.barra.agregar(BotonPrimario(self.barra, "Consultar bandejas", self.iniciar))
        self.boton_abrir.configure(text="Abrir portal SAT")
        self.btn_firma = self.acciones.agregar(BotonSecundario(self.acciones, "Autorizar e.firma", self.autorizacion))
        self.botones = [self.boton_abrir, self.btn_firma]
        for clase, texto, accion in (
            (BotonPrimario, "Registrar revisión", self.registrar),
            (BotonSecundario, "Registrar fallo", lambda: self.registrar(True)),
            (BotonSecundario, "Historial", self.historial),
        ):
            self.botones.append(self.acciones.agregar(clase(self.acciones, texto, accion)))
        self.pie.configure(text="Los conteos corresponden a la última revisión completa. Un fallo conserva los datos anteriores. "
                                "Abrir el portal no registra una revisión ni abre notificaciones.")
        self.filas = []
        self.grupos = {}
        self.eventos = {}

    def autorizacion(self):
        if not self.elegido() or self.cancelar:
            return
        clave, rfc, nombre = self.elegido()
        fuente = lote.modo(lote.permisos(self.configuracion), clave, rfc)
        if fuente in ("SAT", "Buzón"):
            if not messagebox.askyesno(self.titulo, f"¿Excluir a {nombre} de los lotes del Buzón?\n"
                    "Las descargas SAT conservarán su autorización.", parent=self):
                return
            try:
                lote.excluir(self.configuracion, clave)
            except Exception:
                messagebox.showerror(self.titulo, "Revisa la exclusión y el llavero del equipo.", parent=self)
        else:
            clave_local = simpledialog.askstring("Autorizar e.firma para el Buzón",
                f"{nombre} · {rfc}\nContraseña de la llave de la bóveda. Al aceptar se guardará en "
                "el llavero del equipo para consultas masivas y diarias del Buzón.", show="*", parent=self)
            if not clave_local:
                return
            try:
                lote.autorizar(self.configuracion, clave, rfc, clave_local)
            except Exception:
                messagebox.showerror(self.titulo, "No se pudo autorizar. Revisa el RFC, la e.firma de la bóveda, "
                                     "su vigencia, la contraseña y el llavero.", parent=self)
            finally:
                clave_local = None
        self.al_mostrar()

    def programar(self):
        actual = lote.plan(self.configuracion).get("hora")
        hora = simpledialog.askstring("Consulta diaria del Buzón",
            "Hora local en formato HH:MM. Deja vacío para desactivar.\n"
            "Se consultarán todos los clientes autorizados, incluidos los que autorices después. "
            "Los resultados se guardan en el historial local.", initialvalue=actual or "08:00", parent=self)
        if hora is None:
            return
        try:
            lote.programar(self.configuracion, hora.strip())
        except ValueError:
            messagebox.showerror(self.titulo, "Escribe una hora válida en formato HH:MM.", parent=self)
        except Exception:
            messagebox.showerror(self.titulo, "No se pudo guardar el horario. Revisa el programador del equipo.", parent=self)
        self.al_mostrar()

    def alertas(self):
        with Catalogo(self.app.db_path) as cat:
            filas = buzon.alertas(cat.conn)
        if not filas:
            messagebox.showinfo(self.titulo, "Sin alertas nuevas. Se avisa en la primera lectura con pendientes "
                                "y cuando aumenta algún contador.", parent=self)
            return
        ventana = ctk.CTkToplevel(self)
        ventana.title("Alertas locales del Buzón")
        ventana.transient(self.winfo_toplevel())
        texto = ctk.CTkTextbox(ventana, width=660, height=320)
        texto.pack(fill="both", expand=True, padx=12, pady=12)
        for _, nombre, rfc, fecha, aviso, origen in filas:
            texto.insert("end", f"{nombre} · {rfc}   {fecha_local(fecha)} · {origen}\n{aviso}\n\n")
        texto.configure(state="disabled")

        def reconocer():
            with Catalogo(self.app.db_path) as cat:
                buzon.reconocer(cat.conn, [fila[0] for fila in filas])
            ventana.destroy()
            self.al_mostrar()

        BotonSecundario(ventana, "Marcar estas alertas como vistas solo en ConXml", reconocer).pack(pady=(0, 12))

    def masiva(self):
        if self.lote_activo:
            self.cancelar.set()
            return
        if self.cancelar:
            return
        self.al_mostrar()
        if not self.autorizados:
            messagebox.showinfo(self.titulo, "Selecciona un cliente y pulsa Autorizar e.firma. "
                                "La consulta individual de una sola vez no autoriza lotes.", parent=self)
            return
        if not messagebox.askokcancel(self.titulo, f"Se consultarán los {self.autorizados} clientes autorizados, "
                "aunque estén ocultos por el filtro. Se guardarán los resultados en ConXml sin abrir mensajes "
                "ni documentos.", parent=self):
            return
        self.lote_activo = True
        cancelar = self.cancelar = Event()
        cola = Queue()
        self.btn_lote.configure(text="Detener lote")
        self.pie.configure(text="Preparando consultas del Buzón…")
        self.consultar.configure(state="disabled")
        self.seleccion()

        def ejecutar():
            try:
                datos = lote.ejecutar(self.configuracion, cancelar, cola.put)
                fallos = sum(error for error, _ in datos)
                avisos = sum(aviso for _, aviso in datos)
                estado = "Lote detenido" if cancelar.is_set() else "Lote terminado"
                mensaje = f"{estado} · {len(datos)} intentos · {fallos} por revisar · {avisos} alertas nuevas"
            except Exception:
                mensaje = "No se completó el lote. Revisa si hay otra consulta activa, la licencia y el catálogo."
            cola.put((mensaje,))

        def comprobar():
            while not cola.empty():
                evento = cola.get_nowait()
                if isinstance(evento, str):
                    self.pie.configure(text=f"Consultando {evento}")
                    continue
                self.cancelar = None
                self.lote_activo = False
                self.btn_lote.configure(text="Consultar autorizados")
                self.consultar.configure(state="normal")
                self.al_mostrar()
                self.pie.configure(text=evento[0])
                return
            self.after(250, comprobar)

        Thread(target=ejecutar, daemon=True).start()
        comprobar()

    def iniciar(self):
        if self.lote_activo:
            return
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
        from conxml.sat.portal_buzon import consultar, firma_buzon
        from conxml.sat.autorizacion_periodica import clave_local
        config = Config()
        password = None
        if automatico:
            try:
                password = lote.clave_autorizada(config, clave, rfc) or clave_local(config, clave)
            except Exception:
                password = simpledialog.askstring("ConXml · Desbloquear e.firma",
                    f"{nombre} · {rfc}\nContraseña de la llave .key para esta consulta. No se guardará.",
                    show="*", parent=self)
                if not password:
                    return
        cancelar = self.cancelar = Event()
        resultados = Queue()
        self.consultar.configure(text="Cancelar consulta")
        self.btn_lote.configure(state="disabled")
        self.seleccion()
        anterior = self.pie.cget("text")

        def ejecutar():
            nonlocal password
            try:
                fiel = firma_buzon(config, clave, rfc, password) if automatico else None
                password = None
                with lote.bloqueo(config, lote.CANDADO) as disponible:
                    if not disponible:
                        raise ValueError("Ya hay una consulta del Buzón en curso.")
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
                self.btn_lote.configure(state="normal")
                self.seleccion()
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
        if self.cancelar is not None and not self.lote_activo:
            self.cancelar.set()

    def al_mostrar(self):
        self.filas = []
        self.grupos = {}
        self.autorizados = 0
        permisos = lote.permisos(self.configuracion)
        hora = lote.plan(self.configuracion).get("hora")
        self.btn_hora.configure(text=f"Diario {hora}" if hora else "Programar diario")
        try:
            with Catalogo(self.app.db_path) as catalogo:
                datos = buzon.panel(catalogo.conn)
                eventos = buzon.resumen_eventos(catalogo.conn)
                alertas = buzon.alertas(catalogo.conn)
                total = len(alertas)
        except sqlite3.Error:
            self.refrescar()
            self.actividad.configure(text="")
            self.resumen.configure(text="No se pudo consultar el historial local. Intenta actualizar la lista.")
            return
        self.btn_alertas.configure(text=f"Alertas ({total})")
        if hasattr(self.app, "avisos_fiscales"):
            self.app.avisos_fiscales["buzon"] = total
            self.app.actualizar_avisos_fiscales()
        pendientes = fallos = sin_revision = 0
        for clave, nombre, rfc, fecha, n, c, intento, fallo in datos:
            origen, detalle, parcial, avisos = eventos.get((clave, rfc), ("—", "", None, 0))
            fuente = lote.modo(permisos, clave, rfc)
            autorizado = fuente in ("SAT", "Buzón")
            self.autorizados += autorizado
            hay = bool(n or c or parcial)
            pendientes += hay
            fallos += fallo
            sin_revision += fecha is None
            estado = "Pendiente" if n or parcial or avisos else "Por vencer" if c or fallo else ""
            situacion = "Con pendientes" if hay else "Sin pendientes" if fecha else "Sin revisión"
            if fallo:
                situacion = f"Parcial · {parcial} notif." if parcial is not None else "Revisar acceso"
            if avisos:
                situacion = f"Alerta · {situacion}"
            objeto = (clave, rfc, nombre)
            self.grupos[objeto] = ({"Todos", "Autorizados" if autorizado else "Sin autorizar"}
                | {k for k, ok in (("Con alertas", avisos), ("Pendientes", hay), ("Fallos", fallo),
                                   ("Sin revisión", not fecha)) if ok})
            valores = (nombre, rfc or "Sin RFC", str(n) if fecha else "—", str(c) if fecha else "—",
                       situacion, fuente, fecha_local(fecha), origen,
                       "Fallido · " + fecha_local(intento) if fallo else fecha_local(intento))
            self.filas.append((objeto, valores, estado))
        self.eventos = eventos
        ultima = max((fila[6] for fila in datos if fila[6]), default=None)
        if total:
            _, cliente, _, fecha, aviso, _ = alertas[0]
            actividad = f"Alerta más reciente · {cliente} · {aviso} · {fecha_local(fecha)}"
        elif not ultima:
            actividad = "Sin lecturas guardadas. Elige un cliente y consulta sus bandejas."
        elif sin_revision == len(datos):
            actividad = f"Último intento {fecha_local(ultima)} · Falta confirmar ambas bandejas."
        else:
            actividad = (f"Último intento {fecha_local(ultima)} · Últimas lecturas completas de {len(datos)-sin_revision} clientes"
                         f" · {sum(x[4] or 0 for x in datos)} notificaciones · {sum(x[5] or 0 for x in datos)} comunicados sin leer")
        self.actividad.configure(text=actividad, text_color=th.ROJO if total else th.TEXTO_SECUNDARIO)
        self.resumen.configure(text=f"{len(datos)} clientes   ·   {self.autorizados} autorizados   ·   "
            f"{pendientes} con pendientes   ·   {sin_revision} sin revisión completa   ·   {fallos} fallos")
        self.refrescar()

    def refrescar(self):
        self.mostrar([f for f in self.filas if self.filtro.get() in self.grupos[f[0]]])

    def seleccion(self):
        seleccionado = self.elegido()
        for boton in self.botones:
            boton.configure(state="normal" if seleccionado and seleccionado[1] and not self.cancelar else "disabled")
        if self.cancelar:
            return
        self.btn_firma.configure(text="Autorizar e.firma")
        ayuda = ("Selecciona una fila y pulsa Autorizar e.firma para incluirla en los lotes. "
                 "Desbloquear la llave una sola vez no autoriza consultas diarias." if not self.autorizados else
                 "Los conteos son de la última revisión completa. Selecciona una fila para ver el detalle.")
        if seleccionado:
            clave, rfc, nombre = seleccionado
            fuente = lote.modo(lote.permisos(self.configuracion), clave, rfc)
            self.btn_firma.configure(text="Excluir de lotes" if fuente in ("SAT", "Buzón") else "Autorizar e.firma")
            _, detalle, parcial, _ = self.eventos.get((clave, rfc), ("", "", None, 0))
            if fuente in ("SAT", "Buzón"):
                ayuda = f"{nombre} · Autorización de {fuente}. Se verificará el llavero al consultar. El historial es local."
            if detalle:
                ayuda = f"{nombre} · {detalle}. Los conteos de la tabla conservan la última revisión completa."
        self.pie.configure(text=ayuda)

    def abrir(self):
        if self.cancelar:
            return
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
        if self.cancelar or not self.elegido():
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
                filas = buzon.historial(catalogo.conn, clave, rfc, completo=True)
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
        for fecha, origen, n, c, error, aviso, parcial in filas:
            detalle = (error or "Intento fallido") if n is None else f"Notificaciones pendientes {n} · Comunicados sin leer {c}"
            if parcial is not None:
                detalle = f"Notificaciones pendientes {parcial} · {detalle}"
            if aviso:
                detalle += f" · {aviso}"
            texto.insert("end", f"{fecha_local(fecha)} · {origen} · {detalle}\n")
        texto.configure(state="disabled")
