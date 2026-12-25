"""Revisión mensual del cliente activo. Abrir la vista nunca contacta al SAT."""
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import Menu, simpledialog, filedialog, messagebox

import customtkinter as ctk

from conxml import conciliacion as m
from conxml.archivos import abrir_local
from conxml.catalog.db import Catalogo
from conxml.cfdi.catalogos import TIPO_COMPROBANTE
from conxml.config import Config
from conxml.visor_fiscal import MESES
from conxml.pertenencia import rfc_actual
from conxml.sat import conciliar as sat, metadatos
from conxml.ui.tabla_visor import TablaVisor
from conxml.ui import theme as th
from conxml.ui.tablas import ajustar_columnas, formato_monto
from conxml.ui.seguimiento_metadatos import RECOMENDACION_METADATOS
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, Metrica, texto_adaptable

FISCAL = "Visor fiscal SAT"
VISTAS = ["Resumen", "Comprobantes", "Pendientes", "Cancelaciones", FISCAL]
PAGINA = TablaVisor.TAM_PAGINA
TIPOS = {clave: TIPO_COMPROBANTE[clave].upper() for clave in "IENPT"}

# Desglose de cada indicador al pulsar su tarjeta.
INDICADORES = (
    ("Faltantes vigentes", "ambar", "Pendientes", m.faltante_vigente),
    ("XML dañados", "ambar", "Pendientes", lambda f: f["estado"] == "XML dañado"),
    ("Cancelados", "azul", "Cancelaciones", lambda f: f["sat"] == "Cancelado"),
    ("Diferencias reales", "rojo", "Pendientes", lambda f: f["estado"] in m.DIFERENCIAS_REALES),
    ("Cobertura XML vigentes", "azul", "Comprobantes", lambda f: f["sat"] == "Vigente" and not m.recuperable(f)),
    ("Conciliación", "verde", "Comprobantes", lambda f: f["estado"] in m.OK),
)
FILTROS = (*INDICADORES,
    ("UUID SAT", "azul", "Comprobantes", lambda f: bool(f["sat"])),
    ("En catálogo", "azul", "Comprobantes", lambda f: f["total"] is not None),
    ("UUID comunes", "azul", "Comprobantes", lambda f: f["sat"] and f["total"] is not None),
)
ACCIONES = ["Todas las acciones", "Recuperar", "Revisar", "Sin validar", "Sin acción"]


def porcentaje(n, total):
    if not total:
        return "—"
    if n < total and round(100*n/total, 1) == 100:
        return ">99.9 %"
    return f"{100*n/total:.1f} %"


def estado_metadatos(direccion, r):
    partes = [direccion]
    if r["fecha"]:
        fecha = datetime.fromisoformat(r["fecha"]).strftime("%d/%m/%Y %H:%M")
        origen = "importados" if r["origen"] != "SAT" else "del SAT guardados"
        partes.append(f'Metadatos {origen} el {fecha} ({r["sat"]:,} CFDI)')
    else:
        partes.append("Sin metadatos guardados")
    for tipo, estado in r["pendientes"]:
        operacion = "Recuperación de XML" if tipo == "CFDI" else (
            "Actualización de metadatos" if r["fecha"] else "Solicitud de metadatos")
        partes.extend((operacion, estado))
    if not r["pendientes"] and r["fecha"]:
        partes.append(r["cierre"])
        if r["recuperar"] or r["revisar"]:
            partes.append(f'{r["recuperar"]:,} para recuperar · {r["revisar"]:,} para revisar')
    return " · ".join(partes)


def revisar(config, periodos, accion, archivos=(), elegidos=None):
    if len({t.llave[:3] for t in periodos}) != 1 or len(set(periodos)) != len(periodos):
        raise ValueError("Elige solo un cliente y periodo.")
    recuperados = set()
    nota = ""
    p = periodos[0]
    if accion in ("importar", "incorporar") and len(periodos) != 1:
        raise ValueError("Elige Emitidos o Recibidos antes de incorporar archivos.")
    if accion == "importar":
        m.guardar_fuente(config, p, (datos for _, datos in m.leer_archivos(archivos, {".txt", ".zip"})))
    elif accion == "incorporar":
        recuperados = sat.recuperar_local(config, p, archivos, elegidos)
        nota = (f"XML incorporados · {len(recuperados)}" if recuperados
                else "La selección no contiene XML vigentes faltantes que correspondan a este periodo.")
    elif accion not in ("local", "ver"):
        raise ValueError("Acción no disponible en la conciliación local.")
    resultados = {t.direccion: m.comparar(config, t, registrar=accion != "ver", recuperados=recuperados)
                  for t in periodos}
    return resultados, m.historial(config, p.cliente, p.rfc, p.mes[:4]), nota


def columnas_con_datos(campos, filas):
    incidencias = {"faltantes_vigentes", "danados", "cancelados", "reales"}
    return {k: v for k, v in campos.items() if any(
        f.get(k) not in (None, "") and (k not in incidencias or f[k]) for f in filas)}


class DesgloseMensual(ctk.CTkToplevel):
    def __init__(self, padre, mes):
        super().__init__(padre)
        self.title(f'{mes["periodo"]} · {mes["direccion"]} · Conciliación SAT')
        self.transient(padre.winfo_toplevel())
        self.geometry(f"{min(1060, self.winfo_screenwidth()-80)}x{min(560, self.winfo_screenheight()-120)}")
        self.bind("<Escape>", lambda _: self.destroy())
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.padre = padre
        origen = padre.periodos_visibles[0]
        self.p = m.Periodo(origen.cliente, origen.rfc, mes["periodo"], mes["direccion"])
        self.marcados = set()
        self.procesando = False
        self.preparar(mes)
        self.titulo = ctk.CTkLabel(self, font=(th.FUENTE, 16, "bold"))
        self.titulo.grid(row=0, column=0, sticky="w", padx=16, pady=10)
        self.periodo = f'{mes["periodo"]} · {mes["direccion"]}'
        if not self.grupos:
            self.titulo.configure(text=f"{self.periodo} · Sin comprobantes registrados")
            self.geometry("470x130")
            ctk.CTkButton(self, text="Cerrar", command=self.destroy).grid(row=1, column=0)
            self.grab_set()
            return
        self.tabs = ctk.CTkSegmentedButton(self, values=list(self.etiquetas),
                                           command=lambda texto: self.ver(self.etiquetas[texto]))
        self.tabs.grid(row=1, column=0, sticky="ew", padx=16)
        self.tabla = TablaVisor(self, columns=())
        self.tabla.grid(row=2, column=0, sticky="nsew", padx=16, pady=12)
        self.tabla.bind("<Double-1>", self.abrir_xml)
        self.tabla.sheet.MT.bind("<Button-1>", self.marcar, add="+")
        self.pie = ctk.CTkFrame(self, fg_color="transparent")
        self.pie.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 12))
        self.solicitar = ctk.CTkButton(self.pie, command=self.recuperar)
        self.solicitar.pack(side="right")
        self.todos = ctk.CTkCheckBox(self.pie, text="Seleccionar todos", command=self.marcar_todos)
        self.aviso = ctk.CTkLabel(self.pie, text="", anchor="w", wraplength=550)
        self.aviso.pack(side="left", fill="x", expand=True)
        self.iniciar_vista()
        self.grab_set()

    def preparar(self, mes):
        filas = mes["comprobantes"]
        self.grupos = {
            "Importes": list(m.desglose_importes(mes)),
            "Faltantes y dañados": [f for f in filas if m.recuperable(f)],
            "Cancelados": [f for f in filas if f["sat"] == "Cancelado"],
            "Diferencias reales": [f for f in filas if f["sat"] != "Cancelado" and f["estado"] in m.DIFERENCIAS_REALES],
            "Todos los CFDI": filas,
        }
        self.grupos = {k: v for k, v in self.grupos.items() if v}
        self.etiquetas = {f"{k} ({len(filas) if k == 'Importes' else len(v):,})": k
                          for k, v in self.grupos.items()}
        self.pendientes = sat.pedidos(Config(), self.p)

    def iniciar_vista(self, preferida="Importes"):
        self.tabs.configure(values=list(self.etiquetas))
        etiqueta = next((k for k,v in self.etiquetas.items() if v == preferida), next(iter(self.etiquetas)))
        self.tabs.set(etiqueta)
        self.ver(self.etiquetas[etiqueta])

    def marcar_todos(self):
        if self.nombre != "Faltantes y dañados" or self.procesando or self.pendientes:
            return
        self.marcados = {f["uuid"] for f in self.filas} if self.todos.get() else set()
        self.tabla.rellenar_columna("marca", "☑" if self.marcados else "☐")
        self.boton_xml()

    def boton_xml(self):
        self.todos.configure(state="disabled" if self.procesando else "normal")
        if self.filas and len(self.marcados) == len(self.filas):
            self.todos.select()
        else:
            self.todos.deselect()
        avance = bool(self.pendientes and self.pendientes[0][0] == "CFDI"
                      and sat.en_curso(self.pendientes[0][2]))
        habilitado = avance or (not self.pendientes and bool(self.marcados))
        self.solicitar.configure(text="Consultar avance" if avance else f"Recuperar XML ({len(self.marcados)})",
                                state="normal" if habilitado and not self.procesando else "disabled")

    def marcar(self, event):
        if self.nombre != "Faltantes y dañados" or self.procesando or self.pendientes:
            return
        iid = self.tabla.identify_row(event.y)
        if not iid or self.tabla.sheet.identify_column(event, allow_end=False) != 0:
            return
        uuid = self.filas[int(iid)]["uuid"]
        self.marcados.symmetric_difference_update({uuid})
        self.tabla.actualizar_celda(iid, "marca", "☑" if uuid in self.marcados else "☐")
        self.boton_xml()

    def recuperar(self):
        app, p = self.padre.app, self.p
        if self.nombre != "Faltantes y dañados" or self.procesando or app.cliente_actual != p.cliente:
            return
        if app._ocupada:
            self.aviso.configure(text="Espera a que termine la operación actual.")
            return
        avance = bool(self.pendientes)
        elegidos = {f["uuid"] for f in self.filas if m.recuperable(f) and f["uuid"] in self.marcados}
        if not avance and not elegidos:
            return
        detalle = "Consultar el folio de XML pendiente" if avance else f"Recuperar {len(elegidos)} XML seleccionados"
        clave = simpledialog.askstring("ConXml · e.firma local",
            f"{p.rfc} · {self.periodo}\n{detalle}\nContraseña de la clave privada", show="●", parent=self)
        self.grab_set()
        if not clave or app._ocupada or app.cliente_actual != p.cliente:
            return
        secreto = [clave]
        del clave
        self.procesando = True
        self.tabs.configure(state="disabled")
        self.boton_xml()
        self.aviso.configure(text="Consultando al SAT…")

        def trabajo():
            cfg = Config()
            try:
                nota = sat.conciliar(cfg, [p], "avance" if avance else "recuperar", secreto,
                                     automatico=False, seleccion=elegidos or None)
            except sat.ErrorIncorporacion as exc:
                nota = str(exc)
            except Exception:
                nota = "No se completó la consulta. Revisa la e.firma y el estado en Descargas SAT."
            finally:
                secreto.clear()
            return nota, m.comparar(cfg, p, registrar=False)

        def recibir(resultado):
            if app.cliente_actual != p.cliente:
                return
            if self.winfo_exists():
                self.procesando = False
                self.tabs.configure(state="normal")
                nota, r = resultado
                self.preparar(dict(comprobantes=r["filas"], fecha=r["fecha"]))
                self.marcados.clear()
                self.iniciar_vista("Faltantes y dañados" if "Faltantes y dañados" in self.grupos else "Todos los CFDI")
                if r["pendientes"] and not nota:
                    nota = "Solicitud en proceso. Usa Consultar avance." if ("CFDI", "En proceso") in r["pendientes"] else "Revisa la solicitud en Descargas SAT."
                self.aviso.configure(text=nota or "No se recuperaron XML nuevos.")
            self.padre.cargar("ver")

        def error(_):
            if self.winfo_exists():
                self.procesando = False
                self.tabs.configure(state="normal")
                self.boton_xml()
                self.aviso.configure(text="Revisa la solicitud en Descargas SAT antes de repetir.")

        if not app.ejecutar(trabajo, recibir, detalle, al_error=error):
            secreto.clear()
            error(None)

    def ver(self, nombre):
        self.nombre = nombre
        self.todos.pack_forget()
        self.filas = self.grupos[nombre]
        if nombre == "Faltantes y dañados" and not self.pendientes:
            self.todos.pack(side="left", before=self.aviso, padx=(0, 12))
        if nombre == "Faltantes y dañados":
            self.solicitar.pack(side="right")
            self.boton_xml()
            self.aviso.configure(text="Hay una solicitud pendiente. Revisa su avance." if self.pendientes
                                 else "Marca los XML que deseas recuperar.")
        else:
            self.solicitar.pack_forget()
            self.aviso.configure(text="")
        resumen = nombre == "Importes"
        nota = "Importes por tipo y estado" if resumen else f"{len(self.filas)} CFDI"
        self.titulo.configure(text=f"{self.periodo} · {nota if self.filas else 'Sin registros'}")
        campos = ({"tipo":"Tipo", "estado":"Estado", "divisa":"Moneda", "importe_sat":"Importe SAT",
                   "importe_local":"Importe ConXml", "diferencia":"Diferencia", "pagos":"Complementos de pago"}
                  if resumen else m.CAMPOS)
        campos = columnas_con_datos(campos, self.filas) or {"tipo": "Tipo"}
        if nombre == "Faltantes y dañados" and not self.pendientes:
            campos = {"marca": "Elegir", **campos}
        tabla = self.tabla
        tabla.delete(*tabla.get_children())
        tabla.configure(columns=tuple(campos), displaycolumns="#all")
        for k, titulo in campos.items():
            tabla.heading(k, text=titulo)
            tabla.column(k, monetaria=False)
        for i, f in enumerate(self.filas):
            valores = dict(f, tipo=TIPOS.get(f["tipo"], f["tipo"]))
            valores["marca"] = "☑" if f.get("uuid") in self.marcados else "☐"
            for k in ("importe_sat", "importe_local", "diferencia", "total", "monto"):
                if k in campos:
                    valores[k] = formato_monto(f.get(k), moneda=False)
            tabla.insert("", "end", iid=str(i), values=[valores.get(k) or "" for k in campos])
        ajustar_columnas(tabla)

    def abrir_xml(self, event):
        iid = self.tabla.identify_row(event.y)
        if self.nombre == "Faltantes y dañados" and not self.pendientes and self.tabla.sheet.identify_column(event, allow_end=False) == 0:
            return
        if iid and self.filas[int(iid)].get("ruta"):
            ruta = Path(self.filas[int(iid)]["ruta"])
            if ruta.suffix.lower() == ".xml" and ruta.is_file() and not ruta.is_symlink():
                abrir_local(ruta)


class PantallaConciliacion(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.botones = []
        self.cliente = None
        self.periodo_inicial = None
        self._espera_control = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(6, weight=1)
        cabecera = ctk.CTkFrame(self, fg_color="transparent")
        cabecera.grid(row=0, column=0, sticky="ew", padx=22, pady=(12, 8))
        ctk.CTkLabel(cabecera, text="Conciliación SAT", font=(th.FUENTE, th.TAM_H1, "bold"),
                     text_color=th.TEXTO).pack(side="left")
        self.identidad = ctk.CTkLabel(cabecera, text="", text_color=th.TEXTO_SECUNDARIO)
        self.identidad.pack(side="right")
        self.conteos = []
        for i in range(len(INDICADORES), len(FILTROS)-1):
            enlace = ctk.CTkLabel(cabecera, text="", cursor="hand2", text_color=th.TEXTO_SECUNDARIO)
            enlace.pack(side="left", padx=(14, 0))
            enlace.bind("<Button-1>", lambda _, n=i: self.indicador(n))
            self.conteos.append(enlace)
        barra = BarraAdaptable(self)
        barra.grid(row=1, column=0, sticky="ew", padx=22)

        def selector(valores, ancho):
            return barra.agregar(ctk.CTkOptionMenu(barra, values=valores, width=ancho,
                                                   command=lambda _: self.cargar("ver")))
        self.anio = selector([str(i) for i in range(date.today().year, 2010, -1)], 90)
        self.mes = selector(list(MESES), 130)
        self.sentido = selector(["Ambos", *m.SENTIDOS], 125)

        def boton(padre, texto, fn, primario=False):
            clase = BotonPrimario if primario else BotonSecundario
            self.botones.append(padre.agregar(clase(padre, texto, fn)))
            return self.botones[-1]

        self.indice = None
        self.barra = barra
        self.iniciar = boton(barra, "Conciliar con SAT", lambda: self.cargar("sat"), True)
        self.avance = boton(barra, "Consultar avance", lambda: self.cargar("avance"))
        self.recuperar = boton(barra, "Recuperar XML", lambda: self.cargar("recuperar"))
        self.exportacion = Menu(self, tearoff=False)
        self.exportacion.add_command(label="Periodo completo en Excel", command=self.exportar)
        self.exportacion.add_command(label="Pendientes en Excel", command=lambda: self.exportar(True))
        self.exportar_btn = boton(barra, "Exportar ▾", lambda: self.desplegar(self.exportacion, self.exportar_btn))
        self.mas = boton(barra, "Más opciones ▾", lambda: self.desplegar(self.menu, self.mas))
        self.menu = Menu(self, tearoff=False)
        self.menu.add_command(label="Actualizar comparación local", command=lambda: self.cargar("local"))
        self.menu.add_command(label="UUID comunes", command=lambda: self.indicador(len(FILTROS)-1))
        self.menu.add_separator()
        self.menu.add_command(label="Importar metadatos", command=lambda: self.cargar("importar"))
        self.menu.add_command(label="Incorporar XML", command=lambda: self.cargar("incorporar"))
        self.menu.add_command(label="Abrir carpeta de conciliación", command=self.carpeta)
        self.menu.add_command(label="Pausar seguimiento de metadatos", command=self.pausar_seguimiento)
        self.menu.add_command(label="Ir a Descargas SAT", command=lambda: self.app.navegar("descargas"))
        self.info = ctk.CTkLabel(self, text="", anchor="w", justify="left", text_color=th.TEXTO_SECUNDARIO)
        self.info.grid(row=2, column=0, sticky="ew", padx=22, pady=4)
        texto_adaptable(self.info, self, margen=54)
        indicadores = ctk.CTkFrame(self, fg_color="transparent")
        indicadores.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 8))
        self.tarjetas = []
        self.metricas = []
        for i, (nombre, tono, _, _) in enumerate(INDICADORES):
            indicadores.columnconfigure(i, weight=1, uniform="cifras")
            tarjeta = Metrica(indicadores, nombre, "—", tono)
            tarjeta.grid(row=0, column=i, padx=4, sticky="ew")
            if nombre in ("Cobertura XML vigentes", "Conciliación"):
                tarjeta.lbl_valor.configure(font=(th.FUENTE, 20, "bold"))
            self.tarjetas.append(tarjeta)
            self.metricas.append(tarjeta.lbl_valor)
            for w in (tarjeta, tarjeta.contenido, tarjeta.lbl_etiqueta, tarjeta.lbl_valor, tarjeta.barra):
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda event, n=i: self.indicador(n))
        self.vista = ctk.CTkSegmentedButton(self, values=VISTAS, command=lambda _: self.indicador(None))
        self.vista.set("Resumen")
        self.vista.grid(row=4, column=0, sticky="ew", padx=22)
        acciones = BarraAdaptable(self)
        acciones.grid(row=5, column=0, sticky="ew", padx=22, pady=6)
        self.detalle = acciones.agregar(ctk.CTkSegmentedButton(
            acciones, values=["Estado actual", "Historial"], command=lambda _: self.mostrar()))
        self.detalle.set("Estado actual")
        self.buscar = acciones.agregar(ctk.CTkEntry(acciones, width=195, placeholder_text="UUID, RFC, nombre, total…"))
        self.buscar.bind("<KeyRelease>", lambda _: self.mostrar())
        self.tipo = acciones.agregar(ctk.CTkOptionMenu(acciones, width=135, values=["Todos", *TIPOS.values()],
                                                       command=lambda _: self.mostrar()))
        self.filtro_accion = acciones.agregar(ctk.CTkOptionMenu(
            acciones, width=165, values=ACCIONES, command=lambda _: self.mostrar()))
        self.acciones = acciones
        self.validar = boton(acciones, "Validar estatus", lambda: self.cargar("validar"))
        self.contexto = Menu(self, tearoff=False)
        self.contexto.add_command(label="Abrir XML", command=lambda: self.archivo(False))
        self.contexto.add_command(label="Mostrar ubicación", command=lambda: self.archivo(True))
        marco = ctk.CTkFrame(self)
        marco.grid(row=6, column=0, sticky="nsew", padx=22)
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        self.tabla = TablaVisor(marco, columns=())
        self.tabla.tag_configure("mes_activo", background=th.PRIMARIO_FONDO, foreground=th.PRIMARIO_TEXTO)
        self.tabla.paginar_desde(self.mostrar)
        self.tabla.sheet.disable_bindings("right_click_popup_menu")
        self.tabla.grid(row=0, column=0, sticky="nsew")
        self.tabla.bind("<Double-1>", self.abrir)
        self.tabla.bind("<Button-3>", self.menu_fila)
        if self.tk.call("tk", "windowingsystem") == "aqua":
            self.tabla.bind("<Button-2>", self.menu_fila)
            self.tabla.bind("<Control-Button-1>", self.menu_fila)
        pie = ctk.CTkFrame(self, fg_color="transparent")
        pie.grid(row=7, column=0, sticky="ew", padx=22, pady=8)
        self.pie = ctk.CTkLabel(pie, text="", anchor="w")
        self.pie.pack(side="left")
        self.mensual = (barra, self.info, indicadores, acciones, marco, pie)
        self.fiscal = None
        self.en_fiscal = False
        self.limpiar()

    def cambiar_vista(self):
        anual = self.vista.get() == FISCAL
        if anual == self.en_fiscal:
            return
        self.en_fiscal = anual
        if anual:
            from conxml.ui.visor_fiscal import VisorFiscal
            if self.fiscal is None:
                self.fiscal = VisorFiscal(self, self.app)
            for w in self.mensual:
                w.grid_remove()
            for w in self.conteos:
                w.pack_forget()
            self.fiscal.grid(row=5, rowspan=3, column=0, sticky="nsew", padx=22)
            self.fiscal.limpiar()
            try:
                p = self.periodos()[0]
            except ValueError as exc:
                self.fiscal.titulo.configure(text=str(exc))
                return
            self.identidad.configure(text=p.rfc)
            self.fiscal.iniciar(p, self.sentido.get())
        else:
            self.fiscal.grid_remove()
            self.fiscal.limpiar()
            for w in self.mensual:
                w.grid()
            for w in self.conteos:
                w.pack(side="left", padx=(14, 0))
            if self.periodos_visibles:
                p = self.periodos_visibles[0]
                self.identidad.configure(text=f"{p.rfc}  ·  {p.mes}")

    def indicador(self, indice):
        if self.en_fiscal and self.vista.get() != FISCAL and not self.app._ocupada:
            # La descarga anual puede haber cambiado el mes de la vista anterior.
            self.cambiar_vista()
            self.cargar("ver")
            return
        self.filtro_accion.set(ACCIONES[0])
        self.indice = indice if indice != self.indice else None
        if self.indice is not None:
            self.buscar.delete(0, "end")
            self.tipo.set("Todos")
            self.vista.set(FILTROS[indice][2])
        self.mostrar()

    def desplegar(self, menu, boton):
        menu.tk_popup(boton.winfo_rootx(), boton.winfo_rooty()+boton.winfo_height())

    def menu_fila(self, event):
        item = self.tabla.identify_row(event.y)
        if item and not self.app._ocupada and self.visibles[int(item)].get("ruta"):
            self.tabla.selection_set(item)
            self.contexto.tk_popup(event.x_root, event.y_root)
            return "break"

    def archivo(self, carpeta):
        if self.periodos() != self.periodos_visibles:
            return
        for f in self.seleccion():
            if f.get("ruta"):
                ruta = Path(f["ruta"])
                if ruta.suffix.lower()==".xml" and not ruta.is_symlink() and ruta.is_file():
                    abrir_local(ruta.parent if carpeta else ruta)
                    return
        messagebox.showinfo("XML", "Selecciona un comprobante con archivo disponible.", parent=self)

    def controles(self):
        for i, tarjeta in enumerate(self.tarjetas):
            tarjeta.configure(border_color=th.TONOS[INDICADORES[i][1]][0] if self.indice == i else th.BORDE_CONTROL,
                              border_width=2 if self.indice == i else 1)
        pendientes = [e for r in self.resumen.values() for _,e in r["pendientes"]]
        self.barra.visible(self.iniciar, not pendientes)
        self.barra.visible(self.avance, any(map(sat.en_curso, pendientes)))
        self.barra.visible(self.recuperar, not pendientes and any(map(m.recuperable, self.candidatas)))
        self.acciones.visible(self.filtro_accion, self.vista.get() in ("Comprobantes", "Pendientes", "Cancelaciones"))
        opciones = ACCIONES[:-1] if self.vista.get() == "Pendientes" else ACCIONES
        if self.filtro_accion.cget("values") != opciones:
            self.filtro_accion.configure(values=opciones)
        resumen = self.vista.get() == "Resumen"
        self.acciones.visible(self.detalle, resumen)
        self.acciones.visible(self.buscar, not resumen)
        self.acciones.visible(self.tipo, self.vista.get() == "Comprobantes")
        self.acciones.visible(self.validar, self.vista.get() in ("Pendientes", "Cancelaciones") and any(
            f.get("ruta") for f in self.candidatas))
        self.exportacion.entryconfigure(1, label="Pendientes filtrados en Excel" if
            self.vista.get() == "Pendientes" else "Todos los pendientes en Excel")

    def limpiar(self):
        self.indice = None
        self.filtro_accion.set(ACCIONES[0])
        for enlace in self.conteos:
            enlace.configure(text="")
        self.periodos_visibles = []
        self.control = None
        self.resumen, self.historia, self.filas, self.visibles = {}, [], [], []
        self.pagina = 0
        self.filtradas = []
        self.candidatas = []
        self.controles()
        self.tabla.presentar_pagina([], 0, 0)
        self.texto_pie = ""
        self.pie.configure(text="")
        self.info.configure(text="")
        self.identidad.configure(text="")
        self.iniciar.configure(text="Conciliar con SAT")
        self.menu.entryconfigure(1, label="UUID comunes")
        for valor in self.metricas:
            valor.configure(text="—")

    def al_mostrar(self):
        if self.cliente != self.app.cliente_actual:
            self.cliente = self.app.cliente_actual
            self.detalle.set("Estado actual")
            self.limpiar()
            self.buscar.delete(0, "end")
            self.vista.set("Resumen")
            self.tipo.set("Todos")
            self.sentido.set("Ambos")
            ultimo = m.aviso(self.app.db_path, self.cliente)
            mes = ultimo[0] if ultimo else (date.today().replace(day=1)-timedelta(days=1)).isoformat()[:7]
            self.anio.set(mes[:4])
            self.mes.set(MESES[int(mes[5:]) - 1])
        p, self.periodo_inicial = self.periodo_inicial, None
        if p and p.cliente == self.cliente:
            self.anio.set(p.mes[:4])
            self.mes.set(MESES[int(p.mes[5:]) - 1])
            self.sentido.set(p.direccion)
            self.vista.set("Resumen")
            self.tipo.set("Todos")
            self.buscar.delete(0, "end")
        self.cambiar_vista()
        self.cargar("ver")

    def periodo_seleccionado(self):
        return f"{self.anio.get()}-{MESES.index(self.mes.get()) + 1:02}"

    def periodos(self):
        if not self.cliente or self.cliente != self.app.cliente_actual:
            raise ValueError("Selecciona un cliente.")
        with Catalogo(self.app.db_path) as cat:
            rfc = rfc_actual(cat.conn, self.cliente)
        sentidos = m.SENTIDOS if self.sentido.get() == "Ambos" else (self.sentido.get(),)
        return [m.Periodo(self.cliente, rfc, self.periodo_seleccionado(), s) for s in sentidos]

    def seleccion(self):
        return [self.visibles[int(i)] for i in self.tabla.selection()]

    def pausar_seguimiento(self):
        self.app.seguimiento_metadatos.detener()
        self.actualizar_estado("Seguimiento pausado para este cliente. Los folios se conservan.")

    def actualizar_estado(self, nota=""):
        monitor = getattr(self.app, "seguimiento_metadatos", None)
        self.menu.entryconfigure("Pausar seguimiento de metadatos",
                                 state="normal" if monitor and monitor.activos else "disabled")
        textos = []
        for p in self.periodos_visibles:
            r = self.resumen.get(p.direccion)
            if not r:
                continue
            texto = estado_metadatos(p.direccion, r)
            if ("Metadata", "En proceso") in r["pendientes"]:
                activo = monitor and monitor.activos.get(p)
                if activo:
                    texto += " · " + (activo.mensaje if activo.errores else "Seguimiento activo cada minuto")
                else:
                    texto += " · Usa Consultar avance para reanudar el seguimiento"
            for _, estado in r["pendientes"]:
                if estado != "En proceso":
                    texto += " · " + metadatos.explicar(estado)
            textos.append(texto)
        self.info.configure(text="\n".join(filter(None, [*textos, nota])))

    def control_visible(self):
        return self.vista.get() == "Resumen" and self.detalle.get() != "Historial"

    def _reanudar_control(self):
        self._espera_control = None
        if (self.control_visible() and self.cliente == self.app.cliente_actual
                and self.app._pantalla_actual is self and not self.app._cierre_solicitado):
            self.cargar("ver")

    def cargar(self, accion):
        if self.en_fiscal and accion == "ver":
            self.fiscal.cargar()
            return
        if self.app._ocupada:
            if accion == "ver" and self.control_visible():
                if self._espera_control is None:
                    self._espera_control = self.after(500, self._reanudar_control)
                self.info.configure(text="El control se actualizará al terminar la operación.")
                return
            if accion == "ver":
                self.limpiar()
                self.info.configure(text="Hay una operación en curso. Vuelve a abrir la vista al terminar.")
            return
        try:
            periodos = self.periodos()
        except ValueError as exc:
            self.limpiar()
            self.info.configure(text=str(exc))
            return
        p, config = periodos[0], Config()
        archivos, elegidos = (), None
        secreto = []
        revisiones = []
        metas = [t for t in periodos if accion == "sat" or (accion == "avance" and
                 ("Metadata", "En proceso") in self.resumen.get(t.direccion, {}).get("pendientes", []))]
        remoto = accion in ("sat","avance","recuperar","validar")
        if remoto:
            if self.periodos_visibles and self.periodos_visibles != periodos:
                return self.cargar("ver")
            if p.mes > date.today().isoformat()[:7]:
                return messagebox.showinfo("Periodo", "Selecciona un mes actual o anterior.", parent=self)
            if accion in ("recuperar","validar"):
                seleccion = [f for f in self.seleccion() if "uuid" in f]
                if accion == "validar":
                    elegidos = {f["uuid"] for f in seleccion if f["ruta"]}
                    if not elegidos:
                        return messagebox.showinfo("Estatus", "Selecciona comprobantes con XML local.", parent=self)
                    if not messagebox.askyesno("Estatus", f"¿Consultar {len(elegidos)} comprobantes en el SAT?", parent=self):
                        return
                else:
                    elegidos = {f["uuid"] for f in seleccion or self.candidatas
                                if m.recuperable(f)}
                    if not elegidos:
                        return messagebox.showinfo("Recuperar", "La selección no contiene faltantes vigentes.", parent=self)
            if accion != "validar":
                detalle = ("Solicitar metadatos" if accion=="sat" else "Consultar solicitudes pendientes")
                if accion == "recuperar":
                    alcance = "todo el periodo" if len(self.candidatas) == len(self.filas) else "la lista filtrada"
                    if seleccion:
                        alcance = "la selección"
                    detalle = f"Recuperar {len(elegidos)} XML de {alcance}"
                if accion == "sat":
                    for periodo in periodos:
                        fecha = self.resumen.get(periodo.direccion, {}).get("fecha")
                        if fecha:
                            corte = datetime.fromisoformat(fecha).strftime("%d/%m/%Y %H:%M")
                            detalle += f"\n{periodo.direccion} · Último guardado el {corte}"
                    detalle += f"\n\n{RECOMENDACION_METADATOS}\n"
                if metas:
                    detalle += "\nSeguimiento de metadatos durante 30 min con la e.firma en memoria."
                clave = simpledialog.askstring("ConXml · e.firma local",
                    f"{p.rfc} · {p.mes} · {self.sentido.get()}\n{detalle}\nContraseña de la clave privada",
                    show="●", parent=self)
                if not clave or self.app._ocupada or self.periodos()!=periodos:
                    return
                secreto.append(clave)
                del clave
        if accion in ("importar", "incorporar"):
            if len(periodos) != 1:
                messagebox.showinfo("Conciliación SAT",
                    "Elige Emitidos o Recibidos antes de incorporar los archivos del periodo.", parent=self)
                return
            if accion == "incorporar":
                filas = [f for f in self.seleccion() if "uuid" in f] or self.candidatas
                elegidos = {f["uuid"] for f in filas}
                solo_vigentes = [f for f in self.filas if m.recuperable(f)]
                if not any(f["uuid"] in elegidos for f in solo_vigentes):
                    messagebox.showinfo("Conciliación SAT",
                        "No hay XML vigentes faltantes o dañados para incorporar.", parent=self)
                    return
            formatos = [("Metadatos SAT", "*.txt *.zip")] if accion == "importar" else [
                        ("XML o ZIP descargados", "*.xml *.zip")]
            archivos = filedialog.askopenfilenames(parent=self, filetypes=formatos)
            if not archivos or periodos != self.periodos():
                return
        self.limpiar()
        self.identidad.configure(text=f"{p.rfc}  ·  {p.mes}")
        self.info.configure(text="Revisando metadatos y archivos…")
        for w in (self.anio, self.mes, self.sentido):
            w.configure(state="disabled")

        if self._espera_control is not None:
            self.after_cancel(self._espera_control)
            self._espera_control = None
        calcular_control = self.control_visible()

        def trabajo():
            resultado = comparar_periodo()
            if not calcular_control:
                return (*resultado, None)
            resumen, historia, nota = resultado
            try:
                control = list(m.control_mensual(config, p, resumen))
            except Exception:
                control = []
                nota = (nota + " · " if nota else "") + "No se pudo actualizar el control del ejercicio."
            return resumen, historia, nota, control

        def comparar_periodo():
            try:
                if remoto:
                    if metas:
                        revisiones.extend(metadatos.iniciar(config, metas, accion, secreto))
                        nota = ""
                    else:
                        nota = sat.conciliar(config, periodos, accion, secreto, automatico=False, seleccion=elegidos)
                    resumen, historia, _ = revisar(config, periodos, "local" if accion=="validar" else "ver")
                    return resumen, historia, nota
                return revisar(config, periodos, accion, archivos, elegidos)
            except Exception as exc:
                mensaje = str(exc) if isinstance(exc, sat.ErrorIncorporacion) else ("Operación incompleta. Revisa la e.firma y el estado en Descargas SAT antes de repetir."
                           if remoto else str(exc) if isinstance(exc, ValueError) else "No se completó la revisión local.")
                try:
                    resumen, historia, _ = revisar(config, periodos, "ver")
                    return resumen, historia, mensaje
                except Exception:
                    return {}, [], mensaje

        def habilitar():
            for w in (self.anio, self.mes, self.sentido):
                w.configure(state="normal")

        def recibir(resultado):
            habilitar()
            try:
                if periodos != self.periodos():
                    return
            except ValueError:
                return
            self.periodos_visibles = periodos
            self.resumen, self.historia, nota, self.control = resultado
            self.filas = [f for r in self.resumen.values() for f in r["filas"]]
            monitor = getattr(self.app, "seguimiento_metadatos", None)
            if revisiones and monitor:
                monitor.recibir(revisiones)
            self.actualizar_estado(nota)
            disponibles = bool(self.resumen) and all(r["fecha"] for r in self.resumen.values())
            if disponibles:
                self.iniciar.configure(text="Actualizar metadatos")

            # Reutilizar los conteos del cotejo para no recorrer el mes por cada tarjeta.
            def total(campo):
                return sum(r[campo] for r in self.resumen.values())

            registrados = total("sat")
            vigentes = registrados - total("cancelados")
            hay_fuente = any(r["fecha"] for r in self.resumen.values())
            sat = f"{registrados:,}" if disponibles else f"{registrados:,} (parcial)" if hay_fuente else "—"
            self.conteos[0].configure(text=f"UUID SAT · {sat}")
            self.conteos[1].configure(text=f'En catálogo · {total("locales"):,}' if self.resumen else "")
            valores = [f"{total(k):,}" for k in ("faltantes_vigentes", "danados", "cancelados", "reales")]
            valores.append(porcentaje(vigentes - total("recuperar"), vigentes))
            valores.append(porcentaje(len(self.filas) - total("diferencias"), len(self.filas)))
            for i, (label, valor) in enumerate(zip(self.metricas, valores)):
                visible = disponibles or (i < 4 and hay_fuente) or (i == 1 and self.resumen)
                label.configure(text=valor if visible else "—")
            comunes = total("coincidencias")
            tasa = porcentaje(comunes, registrados) if disponibles else "—"
            self.menu.entryconfigure(1, label=f"UUID comunes · {comunes:,} ({tasa})")
            if accion in ("sat", "avance") and any(r["diferencias"] for r in self.resumen.values()):
                self.vista.set("Pendientes")
                self.buscar.delete(0, "end")
                self.tipo.set("Todos")
            self.mostrar()
            self.app.actualizar_cotejo()

        if not self.app.ejecutar(trabajo, recibir, "Conciliando con SAT…" if remoto else "Comparando archivos locales…"):
            secreto.clear()
            habilitar()

    def mostrar(self, pagina=0):
        self.cambiar_vista()
        if self.control_visible() and self.control is None and self.resumen:
            self.cargar("ver")
            return
        if self.en_fiscal:
            return
        vista = self.vista.get()
        filtro, tipo = self.buscar.get().strip().casefold(), self.tipo.get()
        if vista != "Comprobantes":
            tipo = "Todos"
        def coincide_filtro(f):
            return ((tipo == "Todos" or TIPOS.get(f["tipo"], f["tipo"]) == tipo)
                    and (not filtro or any(filtro in str(v).casefold() for v in f.values() if v)))

        filtrando = bool(filtro or tipo != "Todos") and vista != "Resumen"
        filas = [f for f in self.filas if coincide_filtro(f)] if filtrando else self.filas
        if self.indice is not None:
            nombre, _, _, coincide = FILTROS[self.indice]
            filas = [f for f in filas if coincide(f)]
        elegida = self.filtro_accion.get()
        if vista in ("Comprobantes", "Pendientes", "Cancelaciones") and elegida != ACCIONES[0]:
            filas = [f for f in filas if f["accion"] == elegida]
        self.candidatas = filas
        campos = m.CAMPOS
        ayuda = "Doble clic para abrir el XML"
        if vista == "Resumen":
            if self.control_visible():
                filas = list(m.resumen_anual(self.control or []))
                campos = columnas_con_datos(m.CONTROL, filas) or {"periodo": "Periodo"}
                ayuda = "Ingresos vigentes · Doble clic en una fila para ver el desglose"
                if any(f.get("varias_divisas") for f in filas):
                    ayuda += " · Varias monedas sin sumar en el resumen"
            else:
                campos = m.HIST
                filas = [h for h in self.historia if h["direccion"] in self.resumen]
                ayuda = "Doble clic en una revisión para ver los pendientes del mes"
        elif vista == "Pendientes":
            filas = [f for f in filas if f["estado"] not in m.OK]
        elif vista == "Cancelaciones":
            filas = [f for f in filas if f["sat"]=="Cancelado"]
        if self.indice is not None:
            ayuda = {"Cobertura XML vigentes": "XML disponibles de CFDI vigentes del SAT",
                     "Conciliación": "Sin diferencias del total de registros SAT y locales"}.get(nombre, nombre)
        if vista != "Resumen":
            self.candidatas = filas
        if vista in ("Comprobantes", "Pendientes", "Cancelaciones"):
            pendientes = sum(f["accion"] == "Recuperar" for f in filas)
            revision = sum(f["accion"] == "Revisar" for f in filas)
            if (pendientes or revision) and (self.indice is None or self.indice < 4):
                ayuda = f"{pendientes:,} para recuperar · {revision:,} para revisar"
                if self.indice is not None:
                    ayuda = f"{nombre} · {ayuda}"
        self.controles()
        self.filtradas = filas
        self.pagina = max(0, min(pagina, (len(filas)-1)//PAGINA))
        inicio = self.pagina*PAGINA
        self.visibles = filas[inicio:inicio+PAGINA]
        datos = []
        self.tabla.configure(displaycolumns="#all", columns=tuple(campos))
        for k, titulo in campos.items():
            self.tabla.heading(k, text=titulo)
            ancho = 320 if k in ("uuid","ruta","motivo") else 185 if k in ("estado","cierre","fecha","emisor_nombre","receptor_nombre") else 130
            dinero = vista != "Resumen" and k in ("monto", "total")
            self.tabla.column(k, width=ancho, minwidth=70, monetaria=dinero)
            if k == "cierre":
                colores = {estado: th.ROJO for estado in (
                    "XML faltantes", "XML faltantes o dañados",
                    "Diferencias reales", "Pendientes", "Cobertura sin confirmar")}
                colores["Conciliado"] = th.VERDE
                self.tabla.column(k, colores=colores if self.control_visible() else {})
        indice_tipo = next((i for i, titulo in enumerate(campos.values()) if titulo == "Tipo"), None)
        for i, f in enumerate(self.visibles):
            valores = [f.get(k) if f.get(k) is not None else "" for k in campos]
            if "divisa" in f:
                for k in ("importe_sat", "importe_local", "diferencia"):
                    if k in campos and f.get(k) is not None:
                        valores[list(campos).index(k)] = formato_monto(f[k])
            if indice_tipo is not None:
                valores[indice_tipo] = TIPOS.get(valores[indice_tipo], valores[indice_tipo])
            activo = vista == "Resumen" and f["periodo"] == self.periodo_seleccionado()
            if vista == "Resumen":
                valores[list(campos).index("periodo")] = MESES[int(f["periodo"][5:]) - 1]
            datos.append((str(i), valores, ("mes_activo",) if activo else ()))
        self.tabla.selection_remove()
        self.tabla.presentar_pagina(datos, self.pagina, len(filas))
        ajustar_columnas(self.tabla)
        if self.control_visible():
            activos = [iid for iid, _, tags in datos if tags]
            if activos:
                self.after_idle(lambda: self._enfocar_mes(activos[-1]))
        self.texto_pie = ayuda
        self.pie.configure(text=self.texto_pie)

    def _enfocar_mes(self, iid):
        if self.control_visible() and iid in self.tabla.get_children() and self.tabla.item(iid, "tags"):
            self.tabla.see(iid)

    def abrir(self, event):
        item = self.tabla.identify_row(event.y)
        if not item or self.cliente != self.app.cliente_actual or self.app._ocupada:
            return
        fila = self.visibles[int(item)]
        if self.control_visible():
            mes = next(mes for mes in self.control if mes["periodo"] == fila["periodo"]
                       and mes["direccion"] == fila["direccion"])
            self.desglose = DesgloseMensual(self, mes)
        elif "periodo" in fila:
            self.mes.set(MESES[int(fila["periodo"][5:]) - 1])
            self.sentido.set(fila["direccion"])
            self.vista.set("Pendientes")
            self.buscar.delete(0, "end")
            self.tipo.set("Todos")
            self.filtro_accion.set(ACCIONES[0])
            self.cargar("ver")
        elif fila.get("ruta"):
            ruta = Path(fila["ruta"])
            if ruta.suffix.lower()==".xml" and ruta.is_file() and not ruta.is_symlink():
                abrir_local(ruta)

    def carpeta(self):
        try:
            periodos = self.periodos()
            ruta = periodos[0].carpeta(Config())
            abrir_local(ruta.parent if len(periodos)>1 else ruta)
        except (OSError, ValueError) as exc:
            messagebox.showwarning("Carpeta", str(exc), parent=self)

    def exportar(self, diferencias=False):
        if not self.resumen:
            return
        periodos = self.periodos()
        p = periodos[0]
        carpeta = p.carpeta(Config())
        ruta = filedialog.asksaveasfilename(parent=self, initialdir=carpeta.parent if len(periodos)>1 else carpeta,
            initialfile=("Pendientes_" if diferencias else "Conciliacion_")+f"{p.rfc}_{p.mes}_{self.sentido.get()}.xlsx", defaultextension=".xlsx",
            filetypes=[("Excel","*.xlsx")])
        if ruta and self.periodos_visibles == periodos == self.periodos():
            if Path(ruta).suffix.lower() != ".xlsx" or Path(ruta).is_symlink():
                messagebox.showwarning("Exportar", "Selecciona un archivo .xlsx sin enlaces.", parent=self)
                return
            detalle = self.filas
            if diferencias:
                detalle = self.filtradas if self.vista.get() == "Pendientes" else [
                    f for f in self.filas if f["estado"] not in m.OK]
            args = (ruta, p, detalle, [h for h in self.historia if h["direccion"] in self.resumen], self.resumen)
            self.app.ejecutar(lambda: m.exportar(*args, solo_pendientes=diferencias), lambda _: abrir_local(ruta) if self.app.cliente_actual == p.cliente else None, "Exportando conciliación…")
