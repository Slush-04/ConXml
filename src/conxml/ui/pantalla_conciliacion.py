"""Revisión mensual del cliente activo. Abrir la vista nunca contacta al SAT."""
from datetime import date, timedelta
from pathlib import Path
from tkinter import Menu, simpledialog, filedialog, messagebox, ttk

import customtkinter as ctk

from conxml import conciliacion as m
from conxml.archivos import abrir_local
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.pertenencia import rfc_actual
from conxml.sat import conciliar as sat
from conxml.ui import theme as th
from conxml.ui.iconos import icono, icono_tabla
from conxml.ui.tablas import ajustar_columnas, formato_monto
from conxml.ui.widgets import BarraAdaptable, BotonIcono, BotonPrimario, BotonSecundario, Encabezado, Metrica, texto_adaptable

VISTAS = ["Resumen", "Comprobantes", "Diferencias", "Cancelaciones", "Control mensual", "Historial"]
PAGINA = 200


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


class PantallaConciliacion(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.botones = []
        self.cliente = None
        self.periodo_inicial = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(6, weight=1)
        Encabezado(self, "Conciliación SAT", "Compara los UUID del SAT con el catálogo completo del cliente activo.").grid(
            row=0, column=0, sticky="ew", padx=22, pady=(12, 4))
        barra = BarraAdaptable(self)
        barra.grid(row=1, column=0, sticky="ew", padx=22)

        def selector(valores, ancho):
            return barra.agregar(ctk.CTkOptionMenu(barra, values=valores, width=ancho,
                                                   command=lambda _: self.cargar("ver")))
        self.anio = selector([str(i) for i in range(date.today().year, 2010, -1)], 90)
        self.mes = selector([f"{i:02}" for i in range(1, 13)], 70)
        self.sentido = selector(["Ambos", *m.SENTIDOS], 125)

        def boton(padre, texto, fn, primario=False, *, imagen=None):
            clase = BotonPrimario if primario else BotonSecundario
            control = BotonIcono(padre, texto, fn, image=imagen) if imagen else clase(padre, texto, fn)
            self.botones.append(padre.agregar(control))

            return self.botones[-1]

        self.indice = None
        self.barra = barra
        self.modo = barra.agregar(ctk.CTkSegmentedButton(barra, values=["Automática", "Semiautomática"]))
        self.modo.set("Semiautomática")
        self.iniciar = boton(barra, "Conciliar con SAT", lambda: self.cargar("sat"), True)
        self.avance = boton(barra, "Consultar avance", lambda: self.cargar("avance"))
        self.recuperar = boton(barra, "Recuperar faltantes", lambda: self.cargar("recuperar"))
        self.refrescar = barra.agregar(ctk.CTkButton(
            barra, text="", width=36, height=32, image=icono("actualizar", th.TEXTO),
            fg_color=th.FONDO_TARJETA, hover_color=th.SECUNDARIO_HOVER, border_width=1,
            border_color=th.BORDE_CONTROL, command=lambda: self.cargar("local")))
        self.botones.append(self.refrescar)
        self.refrescar.bind("<Enter>", lambda _: self.pie.configure(text="Actualizar comparación local sin consultar al SAT"))
        self.refrescar.bind("<Leave>", lambda _: self.pie.configure(text=getattr(self, "texto_pie", "")))
        self.mas = boton(barra, "Más opciones ▾", self.opciones)
        self.menu = Menu(self, tearoff=False)
        self.menu.add_command(label="Importar metadatos", command=lambda: self.cargar("importar"))
        self.menu.add_command(label="Incorporar XML", command=lambda: self.cargar("incorporar"))
        self.menu.add_command(label="Ir a Descargas SAT", command=lambda: self.app.navegar("descargas"))
        self.info = ctk.CTkLabel(self, text="", anchor="w", justify="left", text_color=th.TEXTO_SECUNDARIO)
        self.info.grid(row=2, column=0, sticky="ew", padx=22, pady=4)
        texto_adaptable(self.info, self, margen=54)
        indicadores = ctk.CTkFrame(self, fg_color="transparent")
        indicadores.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 8))
        self.metricas = []
        for i, (nombre, tono) in enumerate([("UUID SAT","azul"), ("En catálogo","azul"), ("Faltantes","ambar"),
                                           ("Cancelados","rojo"), ("Coincidencia UUID","verde")]):
            indicadores.columnconfigure(i, weight=1, uniform="cifras")
            tarjeta = Metrica(indicadores, nombre, "—", tono)
            tarjeta.grid(row=0, column=i, padx=4, sticky="ew")
            self.metricas.append(tarjeta.lbl_valor)
            for w in (tarjeta, tarjeta.contenido, tarjeta.lbl_etiqueta, tarjeta.lbl_valor, tarjeta.barra):
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda event, n=i: self.indicador(n))
        self.vista = ctk.CTkSegmentedButton(self, values=VISTAS, command=lambda _: self.indicador(None))
        self.vista.set("Resumen")
        self.vista.grid(row=4, column=0, sticky="ew", padx=22)
        acciones = BarraAdaptable(self)
        acciones.grid(row=5, column=0, sticky="ew", padx=22, pady=6)
        self.buscar = acciones.agregar(ctk.CTkEntry(acciones, width=195, placeholder_text="UUID, RFC, nombre, total…"))
        self.buscar.bind("<KeyRelease>", lambda _: self.mostrar())
        self.tipo = acciones.agregar(ctk.CTkOptionMenu(acciones, width=105, values=["Todos","I","E","N","P","T"],
                                                       command=lambda _: self.mostrar()))
        self.acciones = acciones
        self.validar = boton(acciones, "Validar estatus", lambda: self.cargar("validar"), imagen=icono_tabla("validar"))
        self.abrir_xml = boton(acciones, "Abrir XML", lambda: self.archivo(False))
        self.ubicacion = boton(acciones, "Ubicación", lambda: self.archivo(True))
        self.excel_dif = boton(acciones, "Exportar diferencias", lambda: self.exportar(True))
        boton(acciones, "Exportar Excel", self.exportar, imagen=icono_tabla("excel"))
        boton(acciones, "Abrir carpeta", self.carpeta)
        marco = ctk.CTkFrame(self)
        marco.grid(row=6, column=0, sticky="nsew", padx=22)
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        self.tabla = ttk.Treeview(marco, show="headings", height=5, style="Clientes.Treeview")
        self.tabla.grid(row=0, column=0, sticky="nsew")
        for i, eje in enumerate(("x","y")):
            scroll = ttk.Scrollbar(marco, orient=("horizontal","vertical")[i], command=getattr(self.tabla, eje+"view"))
            scroll.grid(row=1-i, column=i, sticky=("ew","ns")[i])
            self.tabla.configure(**{eje+"scrollcommand": scroll.set})
        self.tabla.bind("<Double-1>", self.abrir)
        pie = ctk.CTkFrame(self, fg_color="transparent")
        pie.grid(row=7, column=0, sticky="ew", padx=22, pady=8)
        self.pie = ctk.CTkLabel(pie, text="", anchor="w")
        self.pie.pack(side="left")
        for texto, salto in (("Siguiente", 1), ("Anterior", -1)):
            BotonSecundario(pie, texto, lambda s=salto: self.mostrar(self.pagina+s)).pack(side="right", padx=3)
        self.limpiar()

    def indicador(self, indice):
        self.indice = indice
        if indice is not None:
            self.buscar.delete(0, "end")
            self.tipo.set("Todos")
            self.vista.set(["Comprobantes","Comprobantes","Diferencias","Cancelaciones","Comprobantes"][indice])
        self.mostrar()

    def opciones(self):
        self.menu.tk_popup(self.mas.winfo_rootx(), self.mas.winfo_rooty()+self.mas.winfo_height())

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
        pendientes = [e for r in self.resumen.values() for _,e in r["pendientes"]]
        self.barra.visible(self.iniciar, not pendientes)
        self.barra.visible(self.avance, "En proceso" in pendientes)
        self.barra.visible(self.recuperar, not pendientes and any(
            f["estado"] in m.FALTAN and f["sat"]=="Vigente" for f in self.filas))
        for w in (self.validar,self.abrir_xml,self.ubicacion,self.excel_dif):
            self.acciones.visible(w, self.vista.get()=="Diferencias")

    def limpiar(self):
        self.indice = None
        self.periodos_visibles = []
        self.resumen, self.historia, self.filas, self.visibles = {}, [], [], []
        self.controles()
        self.pagina = 0
        self.filtradas = []
        self.tabla.delete(*self.tabla.get_children())
        self.texto_pie = ""
        self.pie.configure(text="")
        self.info.configure(text="")
        for valor in self.metricas:
            valor.configure(text="—")

    def al_mostrar(self):
        if self.cliente != self.app.cliente_actual:
            self.cliente = self.app.cliente_actual
            self.modo.set("Semiautomática")
            self.limpiar()
            self.buscar.delete(0, "end")
            self.vista.set("Resumen")
            self.tipo.set("Todos")
            self.sentido.set("Ambos")
            ultimo = m.aviso(self.app.db_path, self.cliente)
            mes = ultimo[0] if ultimo else (date.today().replace(day=1)-timedelta(days=1)).isoformat()[:7]
            self.anio.set(mes[:4])
            self.mes.set(mes[5:])
        p, self.periodo_inicial = self.periodo_inicial, None
        if p and p.cliente == self.cliente:
            self.anio.set(p.mes[:4])
            self.mes.set(p.mes[5:])
            self.sentido.set(p.direccion)
            self.vista.set("Resumen")
            self.tipo.set("Todos")
            self.buscar.delete(0, "end")
        self.cargar("ver")

    def periodos(self):
        if not self.cliente or self.cliente != self.app.cliente_actual:
            raise ValueError("Selecciona un cliente.")
        with Catalogo(self.app.db_path) as cat:
            rfc = rfc_actual(cat.conn, self.cliente)
        sentidos = m.SENTIDOS if self.sentido.get() == "Ambos" else (self.sentido.get(),)
        return [m.Periodo(self.cliente, rfc, self.anio.get()+"-"+self.mes.get(), s) for s in sentidos]

    def seleccion(self):
        return [self.visibles[int(i)] for i in self.tabla.selection()]

    def cargar(self, accion):
        if self.app._ocupada:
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
        automatico = self.modo.get() == "Automática"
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
                        return messagebox.showinfo("Estatus", "Selecciona diferencias con XML local.", parent=self)
                    if not messagebox.askyesno("Estatus", f"¿Consultar {len(elegidos)} comprobantes en el SAT?", parent=self):
                        return
                else:
                    elegidos = {f["uuid"] for f in seleccion or self.filas
                                if f["estado"] in m.FALTAN and f["sat"]=="Vigente"}
                    if not elegidos:
                        return messagebox.showinfo("Recuperar", "La selección no contiene faltantes vigentes.", parent=self)
            if accion != "validar":
                detalle = ("Solicitar metadatos" if accion=="sat" else "Consultar solicitudes pendientes")
                if accion == "recuperar":
                    detalle = f"Recuperar {len(elegidos)} XML de " + ("la selección" if seleccion else "todo el periodo")
                elif automatico:
                    detalle += " y recuperar faltantes vigentes al recibir metadatos"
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
                filas = self.seleccion()
                elegidos = {f["uuid"] for f in filas if "uuid" in f} or None
                solo_vigentes = [f for f in self.filas if f["estado"] in m.FALTAN and f["sat"] == "Vigente"]
                if not any(elegidos is None or f["uuid"] in elegidos for f in solo_vigentes):
                    messagebox.showinfo("Conciliación SAT",
                        "No hay XML vigentes faltantes o dañados para incorporar.", parent=self)
                    return
            formatos = [("Metadatos SAT", "*.txt *.zip")] if accion == "importar" else [
                        ("XML o ZIP descargados", "*.xml *.zip")]
            archivos = filedialog.askopenfilenames(parent=self, filetypes=formatos)
            if not archivos or periodos != self.periodos():
                return
        self.limpiar()
        self.info.configure(text=f"{p.rfc}   ·   Revisando {p.mes}…")
        for w in (self.anio, self.mes, self.sentido, self.modo):
            w.configure(state="disabled")

        def trabajo():
            try:
                if remoto:
                    nota = sat.conciliar(config, periodos, accion, secreto, automatico=automatico, seleccion=elegidos)
                    resumen, historia, _ = revisar(config, periodos, "local" if accion=="validar" else "ver")
                    return resumen, historia, nota
                return revisar(config, periodos, accion, archivos, elegidos)
            except Exception as exc:
                mensaje = ("Operación incompleta. Revisa la e.firma y el estado en Descargas SAT antes de repetir."
                           if remoto else str(exc) if isinstance(exc, ValueError) else "No se completó la revisión local.")
                try:
                    resumen, historia, _ = revisar(config, periodos, "ver")
                    return resumen, historia, mensaje
                except Exception:
                    return {}, [], mensaje

        def habilitar():
            for w in (self.anio, self.mes, self.sentido, self.modo):
                w.configure(state="normal")

        def recibir(resultado):
            habilitar()
            try:
                if periodos != self.periodos():
                    return
            except ValueError:
                return
            self.periodos_visibles = periodos
            self.resumen, self.historia, nota = resultado
            self.filas = [f for r in self.resumen.values() for f in r["filas"]]
            textos = [p.rfc]
            for d, r in self.resumen.items():
                detalle = " · ".join(" ".join(v) for v in r["pendientes"]) or r["fecha"].replace("T"," ")
                textos.append(f"{d} · {r['cierre']} · {detalle or r['origen']}")
            self.info.configure(text="    |    ".join(filter(None, [*textos, nota])))
            cifras = [sum(r[k] for r in self.resumen.values()) for k in ("sat","locales","faltan","cancelados","coincidencias")]
            for label, valor in zip(self.metricas, cifras):
                label.configure(text=f"{valor:,}")
            self.metricas[-1].configure(text=f"{100*cifras[-1]/cifras[0]:.1f} %" if cifras[0] else "—")
            if not any(r["fecha"] for r in self.resumen.values()):
                for i in (0,2,3):
                    self.metricas[i].configure(text="—")
            if accion=="sat" and not automatico and any(r["diferencias"] for r in self.resumen.values()):
                self.vista.set("Diferencias")
                self.buscar.delete(0, "end")
                self.tipo.set("Todos")
            self.mostrar()
            self.app.actualizar_cotejo()

        if not self.app.ejecutar(trabajo, recibir, "Conciliando con SAT…" if remoto else "Comparando archivos locales…"):
            secreto.clear()
            habilitar()

    def mostrar(self, pagina=0):
        vista = self.vista.get()
        filtro, tipo = self.buscar.get().strip().casefold(), self.tipo.get()
        filas = [f for f in self.filas if (tipo=="Todos" or f["tipo"]==tipo)
                 and (not filtro or any(filtro in str(v).casefold() for v in f.values() if v))]
        self.controles()
        if self.indice is not None:
            filas = [f for f in filas if (bool(f["sat"]), f["total"] is not None,
                f["estado"] in m.FALTAN and bool(f["sat"]), f["sat"]=="Cancelado",
                bool(f["sat"]) and f["total"] is not None)[self.indice]]
        campos = m.CAMPOS
        ayuda = "Doble clic para abrir el XML"
        if vista == "Resumen":
            campos = dict(zip(m.TOTALES, m.TOTALES))
            filas = [dict(zip(campos, v)) for v in m.importes(filas)]
            ayuda = "Importes por moneda · excluye pagos"
        elif vista == "Diferencias":
            filas = [f for f in filas if f["estado"] not in m.OK]
        elif vista == "Cancelaciones":
            filas = [f for f in filas if f["sat"]=="Cancelado"]
        elif vista in ("Control mensual","Historial"):
            campos = m.HIST
            filas = [h for h in self.historia if h["direccion"] in self.resumen]
            if vista == "Control mensual":
                filas = list(m.control_mensual(filas, self.anio.get(), self.resumen))
            ayuda = "Doble clic para consultar el mes"
        if self.indice is not None:
            ayuda = ["UUID SAT","En catálogo","Faltantes","Cancelados","UUID comunes"][self.indice]
        self.filtradas = filas
        self.pagina = max(0, min(pagina, (len(filas)-1)//PAGINA))
        inicio = self.pagina*PAGINA
        self.visibles = filas[inicio:inicio+PAGINA]
        self.tabla.delete(*self.tabla.get_children())
        self.tabla.configure(displaycolumns="#all", columns=tuple(campos))
        for k, titulo in campos.items():
            self.tabla.heading(k, text=titulo)
            ancho = 320 if k in ("uuid","ruta") else 185 if k in ("estado","cierre","fecha","emisor_nombre","receptor_nombre") else 130
            self.tabla.column(k, width=ancho, minwidth=70, anchor="e" if k in ("monto", "total", "SAT", "ConXml", "Diferencia") else "w")
        for i, f in enumerate(self.visibles):
            valores = []
            for k in campos:
                valor = f.get(k)
                if k in ("monto", "total", "SAT", "ConXml", "Diferencia") and valor is not None:
                    valor = formato_monto(valor)
                valores.append("" if valor is None else str(valor))
            self.tabla.insert("", "end", iid=str(i), values=valores)
        ajustar_columnas(self.tabla)
        self.texto_pie = f"{inicio+bool(filas)}–{inicio+len(self.visibles)} de {len(filas):,}   ·   {ayuda}"
        self.pie.configure(text=self.texto_pie)

    def abrir(self, event):
        item = self.tabla.identify_row(event.y)
        if not item or self.cliente != self.app.cliente_actual or self.app._ocupada:
            return
        fila = self.visibles[int(item)]
        if "periodo" in fila:
            self.mes.set(fila["periodo"][5:])
            self.sentido.set(fila["direccion"])
            self.vista.set("Diferencias")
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
            initialfile=("Diferencias_" if diferencias else "Conciliacion_")+f"{p.rfc}_{p.mes}_{self.sentido.get()}.xlsx", defaultextension=".xlsx",
            filetypes=[("Excel","*.xlsx")])
        if ruta and self.periodos_visibles == periodos == self.periodos():
            if Path(ruta).suffix.lower() != ".xlsx" or Path(ruta).is_symlink():
                messagebox.showwarning("Exportar", "Selecciona un archivo .xlsx sin enlaces.", parent=self)
                return
            args = (ruta, p, self.filtradas if diferencias else self.filas, [h for h in self.historia if h["direccion"] in self.resumen], self.resumen)
            self.app.ejecutar(lambda: m.exportar(*args), lambda _: abrir_local(ruta) if self.app.cliente_actual == p.cliente else None, "Exportando conciliación…")
