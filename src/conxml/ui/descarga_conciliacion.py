"""Operaciones explícitas de descarga mensual. La pantalla de análisis sigue siendo local."""
from datetime import date, timedelta
from tkinter import messagebox, simpledialog

import customtkinter as ctk

from conxml import conciliacion as m
from conxml.config import Config
from conxml.sat import conciliar as sat, metadatos
from conxml.ui import responsive, theme as th
from conxml.ui.seguimiento_metadatos import RECOMENDACION_METADATOS
from conxml.ui.widgets import BotonPrimario, BotonSecundario

ACCIONES = {
    "Solicitar metadatos": "sat",
    "Consultar avance": "avance",
    "Recuperar faltantes": "recuperar",
    "Validar estatus de diferencias": "validar",
    "Liberar envío incierto o vencido": "liberar",
}


def procesar(config, periodo, accion, secreto):
    """Una operación, un titular y una sola dirección. No devolver secretos al registro."""
    try:
        if accion == "liberar":
            sat.liberar(config, periodo)
            nota = "Reserva revisada."
            recuperados = set()
        elif accion == "validar":
            filas = m.comparar(config, periodo, registrar=False)["filas"]
            uuids = {f["uuid"] for f in filas if f["ruta"] and f["estado"] not in m.OK}
            if not uuids:
                return "No hay diferencias con XML locales para validar."
            fallos = sat.validar(config, [periodo], uuids)
            nota = f"Consultas de estatus · {len(uuids)}  |  Fallidas · {fallos}"
            recuperados = set()
        else:
            try:
                api = sat.abrir(config, periodo, secreto.pop())
            except Exception:
                return "No se abrió la e.firma. Revisa los archivos guardados, el RFC y la contraseña."
            try:
                recuperados = sat.ejecutar(config, [periodo], api, accion)
            finally:
                api.cerrar()
            nota = f"XML recuperados · {len(recuperados)}"
        resultado = m.comparar(config, periodo, recuperados=recuperados)
        if resultado["pendientes"]:
            return "Solicitud pendiente. Usa Consultar avance para retomarla sin repetir el envío."
        return f"{resultado['cierre']} · {resultado['recuperar']} para recuperar · {resultado['revisar']} para revisar. {nota}"
    except sat.ErrorIncorporacion as exc:
        return str(exc)
    except Exception:
        return ("No se completó la operación. Revisa el estado del envío antes de repetirlo. "
                "Los datos incompletos no confirman la cobertura del mes.")
    finally:
        secreto.clear()


class DescargaConciliacion(ctk.CTkToplevel):
    def __init__(self, panel, cliente, rfc, periodo=None):
        super().__init__(panel)
        self.panel, self.app = panel, panel.app
        self.cliente, self.rfc = cliente, rfc
        self.configuracion = Config()
        self.title("Descargas SAT · Conciliación mensual")
        self.transient(panel.winfo_toplevel())
        responsive.ajustar_dialogo(self, panel, 530, 420, (460, 390))
        self.columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text="Conciliación mensual", font=(th.FUENTE, 21, "bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 2))
        ctk.CTkLabel(self, text=f"{rfc}   ·   Todos los tipos de CFDI del mes").grid(
            row=1, column=0, sticky="w", padx=24)
        filtros = ctk.CTkFrame(self, fg_color="transparent")
        filtros.grid(row=2, column=0, padx=24, sticky="ew", pady=10)
        ultimo = m.aviso(self.app.db_path, cliente)
        mes = ultimo[0] if ultimo else (date.today().replace(day=1)-timedelta(days=1)).isoformat()[:7]
        direccion = "Emitidos"
        local = self.app._pantallas.get("cotejo")
        if local and local.cliente == cliente:
            mes = local.periodo_seleccionado()
            if local.sentido.get() in m.SENTIDOS:
                direccion = local.sentido.get()
        if periodo:
            mes, direccion = periodo.mes, periodo.direccion
        self.filtros = []
        for valores, inicial, ancho in (([str(i) for i in range(date.today().year, 2010, -1)], mes[:4], 105),
                                        ([f"{i:02}" for i in range(1,13)], mes[5:], 85),
                                        (list(m.SENTIDOS), direccion, 145)):
            menu = ctk.CTkOptionMenu(filtros, values=valores, width=ancho, command=self.actualizar)
            menu.set(inicial)
            menu.pack(side="left", padx=(0, 10))
            self.filtros.append(menu)
        self.accion = ctk.CTkOptionMenu(self, values=list(ACCIONES))
        self.accion.grid(row=3, column=0, padx=24, sticky="ew", pady=6)
        self.estado = ctk.CTkLabel(self, text="", wraplength=400, justify="left", anchor="w")
        self.estado.grid(row=4, column=0, padx=24, sticky="ew", pady=6)
        ctk.CTkLabel(self, wraplength=400, justify="left", anchor="w", text_color=th.TEXTO_SECUNDARIO,
            text="La firma se realiza en este equipo con la e.firma guardada. Recuperar solicita paquetes del mes "
                 "y solo incorpora los XML vigentes faltantes o dañados.").grid(row=5, column=0, padx=24, sticky="ew")
        pie = ctk.CTkFrame(self, fg_color="transparent")
        pie.grid(row=6, column=0, padx=24, pady=16, sticky="ew")
        BotonSecundario(pie, "Cerrar", self.destroy).pack(side="right")
        BotonPrimario(pie, "Continuar", self.iniciar).pack(side="right", padx=10)
        self.solo_avance = bool(periodo)
        self.actualizar()
        if periodo:
            for menu in [*self.filtros, self.accion]:
                menu.configure(state="disabled")
        self.grab_set()

    def periodo(self):
        anio, mes, sentido = [menu.get() for menu in self.filtros]
        return m.Periodo(self.cliente, self.rfc, anio+"-"+mes, sentido)

    def actualizar(self, *_):
        pedidos = sat.pedidos(self.configuracion, self.periodo())
        if pedidos:
            tipo, folio, estado, _ = pedidos[0]
            detalle = "" if estado == "En proceso" else "\n" + metadatos.explicar(estado)
            self.estado.configure(text=f"{tipo} · {estado}\n{folio or 'Sin folio confirmado'}{detalle}")
            self.accion.set("Consultar avance" if sat.en_curso(estado) else "Liberar envío incierto o vencido")
        else:
            self.estado.configure(text="Sin solicitudes pendientes en este periodo.")
            if self.solo_avance:
                self.accion.set("Consultar avance")
            else:
                filas = m.comparar(self.configuracion, self.periodo(), registrar=False)["filas"]
                valores = ["Solicitar metadatos", "Validar estatus de diferencias"]
                if any(m.recuperable(f) for f in filas):
                    valores.append("Recuperar faltantes")
                self.accion.configure(values=valores)
                self.accion.set("Solicitar metadatos")

    def iniciar(self):
        p = self.periodo()
        accion = ACCIONES[self.accion.get()]
        cfg, app = self.configuracion, self.app
        if app._ocupada or app.cliente_actual != p.cliente:
            return
        if p.mes > date.today().isoformat()[:7]:
            return self.estado.configure(text="Selecciona un mes actual o anterior.")
        pendientes = sat.pedidos(cfg, p)
        if pendientes and accion in ("sat","recuperar"):
            return self.actualizar()
        if accion in ("avance","liberar") and not pendientes:
            return self.actualizar()
        seguimiento = accion == "sat" or (accion == "avance" and pendientes[0][0] == "Metadata")
        revisiones = []
        secreto = []
        if accion in ("liberar", "validar"):
            if accion == "liberar" and sat.en_curso(pendientes[0][2]):
                return self.actualizar()
            aviso = ("¿Ya revisaste el envío en el SAT? Descartar la reserva local permite repetir la solicitud."
                     if accion == "liberar" else "¿Consultar en el SAT el estatus de las diferencias locales del mes?")
            if not messagebox.askyesno(self.accion.get(), aviso, parent=self):
                return
        else:
            nota = "Seguimiento de metadatos durante 30 min con la e.firma en memoria.\n" if seguimiento else ""
            if accion == "sat":
                nota = f"\n{RECOMENDACION_METADATOS}\n\n{nota}"
            clave = simpledialog.askstring(self.accion.get(),
                f"{p.rfc} · {p.mes} · {p.direccion}\n{nota}Contraseña de la e.firma guardada", show="●", parent=self)
            if not clave:
                return
            secreto.append(clave)
            del clave
        if app.cliente_actual != p.cliente or app._ocupada:
            secreto.clear()
            return
        self.destroy()

        def trabajo():
            if seguimiento:
                revisiones.extend(metadatos.iniciar(cfg, [p], accion, secreto))
                return revisiones[0].mensaje
            return procesar(cfg, p, accion, secreto)

        def recibir(mensaje):
            if app.cliente_actual != p.cliente:
                return
            monitor = getattr(app, "seguimiento_metadatos", None)
            if revisiones and monitor:
                monitor.recibir(revisiones, avisar=False)
            app.actualizar_cotejo()
            if getattr(app, "_pantalla_actual", None) is self.panel:
                self.panel.al_mostrar()
            if messagebox.askyesno("Conciliación SAT", f"{p.mes} · {p.direccion}\n{mensaje}\n\n¿Abrir la revisión local?", parent=app):
                vista = app._crear_pantalla("cotejo")
                vista.periodo_inicial = p
                app.navegar("cotejo")

        if not app.ejecutar(trabajo, recibir, "Conciliación mensual del SAT…"):
            secreto.clear()
