"""Expediente por cliente y control de certificados de todo el despacho."""
import webbrowser
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from conxml import estado_local, servicios, vencimientos
from conxml.archivos import abrir_local
from conxml.ui import theme as th
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, Encabezado, PanelCard, texto_adaptable


class PanelFiscal(ctk.CTkFrame):
    def __init__(self, parent, app, titulo, ayuda, columnas):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.control = app.control_fiscal
        self.titulo = titulo
        self.objetos = {}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        Encabezado(self, titulo, ayuda).grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        self.barra = BarraAdaptable(self)
        self.barra.grid(row=1, column=0, sticky="ew", padx=16, pady=6)
        panel = PanelCard(self)
        panel.grid(row=2, column=0, sticky="nsew", padx=16, pady=6)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        self.resumen = ctk.CTkLabel(panel, text="", text_color=th.TEXTO, anchor="w",
                                    font=(th.FUENTE, th.TAM_BODY, "bold"))
        self.resumen.grid(row=0, column=0, sticky="ew", padx=12, pady=6)
        texto_adaptable(self.resumen, panel)
        self.tabla = ttk.Treeview(panel, columns=tuple(columnas), show="headings", height=4,
                                  style="Tabla.Treeview", selectmode="browse")
        for nombre, ancho in columnas.items():
            self.tabla.heading(nombre, text=nombre, anchor="w")
            self.tabla.column(nombre, width=ancho, minwidth=ancho)
        for estado, color in (("Vencido", th.ROJO), ("Por vencer", th.AMBAR),
                              ("Vigente", th.VERDE), ("Pendiente", th.ROJO), ("Revisar", th.ROJO)):
            self.tabla.tag_configure(estado, foreground=color)
        self.tabla.grid(row=1, column=0, sticky="nsew", padx=(10, 0))
        vertical = ttk.Scrollbar(panel, orient="vertical", command=self.tabla.yview)
        vertical.grid(row=1, column=1, sticky="ns", padx=(0, 8))
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.tabla.xview)
        horizontal.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 8))
        self.tabla.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tabla.bind("<Double-1>", lambda e: self.abrir())
        self.tabla.bind("<Return>", lambda e: self.abrir())
        self.tabla.bind("<<TreeviewSelect>>", lambda e: self.seleccion())
        self.acciones = BarraAdaptable(self)
        self.acciones.grid(row=3, column=0, sticky="ew", padx=16, pady=6)
        self.boton_abrir = self.acciones.agregar(BotonSecundario(self.acciones, "Abrir archivo", self.abrir))
        self.pie = ctk.CTkLabel(self, text="", anchor="w", justify="left", text_color=th.TEXTO_SECUNDARIO)
        self.pie.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 10))
        texto_adaptable(self.pie, self)

    def buscador(self, texto):
        self.buscar = self.barra.agregar(ctk.CTkEntry(self.barra, width=190, placeholder_text=texto))
        self.buscar.bind("<KeyRelease>", lambda e: self.refrescar())

    def elegido(self):
        return self.objetos.get(self.tabla.focus())

    def mostrar(self, filas):
        previo = self.elegido()
        posicion = self.tabla.yview()[0]
        self.tabla.delete(*self.tabla.get_children())
        self.objetos.clear()
        filtro = self.buscar.get().strip().casefold()
        for objeto, valores, estado in filas:
            if filtro not in " ".join(valores).casefold():
                continue
            iid = self.tabla.insert("", "end", values=valores, tags=(estado,))
            self.objetos[iid] = objeto
            if previo == objeto:
                self.tabla.focus(iid)
                self.tabla.selection_set(iid)
        if self.elegido():
            self.tabla.yview_moveto(posicion)
        self.seleccion()

    def seleccion(self):
        ruta = getattr(self.elegido(), "ruta", None)
        self.boton_abrir.configure(state="normal" if ruta else "disabled")

    def abrir(self):
        ruta = getattr(self.elegido(), "ruta", None)
        if ruta:
            self._abrir(ruta)

    def _abrir(self, ruta, carpeta=False):
        try:
            if carpeta:
                ruta.mkdir(mode=0o700, parents=True, exist_ok=True)
            abrir_local(ruta)
        except OSError as exc:
            messagebox.showerror(self.titulo, str(exc), parent=self)


    def resultados(self):
        ventana = ctk.CTkToplevel(self)
        ventana.title("Resultados de clasificación · Todos los clientes")
        ventana.geometry("700x400")
        ventana.transient(self.winfo_toplevel())
        texto = ctk.CTkTextbox(ventana, wrap="word")
        texto.pack(fill="both", expand=True, padx=12, pady=12)
        for r in reversed(self.control.resultados.values()):
            texto.insert("end", f"{r.estado}  ·  {r.origen.name}\n{r.detalle}\n\n")
        if not self.control.resultados:
            texto.insert("end", "No hay resultados en esta sesión.")
        texto.configure(state="disabled")


class PantallaVencimientos(PanelFiscal):
    def __init__(self, parent, app):
        super().__init__(parent, app, "Certificados digitales y vencimientos",
            "Todos los clientes activos. El aviso del menú cuenta certificados vencidos y próximos a vencer. La vigencia es local y no comprueba revocaciones.",
            {"Estado": 115, "Cliente": 148, "RFC": 130, "Tipo": 120, "Días": 55,
             "Vencimiento": 145, "Serie": 190, "Archivo": 180})
        self.barra.agregar(ctk.CTkLabel(self.barra, text="Avisar desde"))
        self.plazo = self.barra.agregar(ctk.CTkComboBox(self.barra, width=112, state="readonly",
            values=[f"{n} días" if n != 1 else "1 día" for n in vencimientos.PLAZOS], command=self.cambiar_plazo))
        n = self.control.plazo
        self.plazo.set(f"{n} días" if n != 1 else "1 día")
        self.filtro = self.barra.agregar(ctk.CTkComboBox(self.barra, width=145, state="readonly",
            values=["Todos", "Alertas", *vencimientos.TIPOS, "Sin archivos", "Revisar"], command=lambda s: self.refrescar()))
        self.filtro.set("Todos")
        self.buscador("Nombre, RFC o serie")
        self.barra.agregar(BotonSecundario(self.barra, "Actualizar", self.control.actualizar))
        self.boton_carpeta = self.acciones.agregar(
            BotonSecundario(self.acciones, "Abrir carpeta", self.abrir_carpeta))
        self.acciones.agregar(BotonSecundario(self.acciones, "Recuperar en SAT", self.recuperar))
        self.etiquetas = []
        for tipo in vencimientos.TIPOS[:2]:
            boton = BotonSecundario(self.acciones, "Marcar " + tipo, lambda t=tipo: self.marcar(t))
            self.etiquetas.append(self.acciones.agregar(boton))
        self.acciones.agregar(BotonPrimario(self.acciones, "Importar .cer", self.importar))
        self.acciones.agregar(BotonSecundario(self.acciones, "Resultados", self.resultados))

    def abrir_carpeta(self):
        fila = self.elegido()
        if fila and fila.ruta:
            self._abrir(fila.ruta.parent)

    def recuperar(self):
        url = servicios.SERVICIOS["certificados"][1]
        if not webbrowser.open(url):
            messagebox.showerror(self.titulo, f"Abre esta dirección en tu navegador\n{url}", parent=self)

    def importar(self):
        rutas = filedialog.askopenfilenames(parent=self, title="Certificados de todos los clientes",
                                           filetypes=[("Certificados públicos", "*.cer")])
        if rutas:
            self.filtro.set("Todos")
            self.buscar.delete(0, "end")
            self.control.agregar(rutas)

    def cambiar_plazo(self, valor):
        plazo = int(valor.split()[0])
        estado_local.guardar({"aviso_certificados": plazo})
        self.control.plazo = plazo
        self.control.actualizar()

    def marcar(self, tipo):
        fila = self.elegido()
        if fila and fila.huella:
            tipos = estado_local.cargar().get("tipos_certificados", {})
            tipos[fila.huella] = tipo
            estado_local.guardar({"tipos_certificados": tipos})
            self.control.actualizar()

    def seleccion(self):
        super().seleccion()
        fila = self.elegido()
        self.boton_carpeta.configure(state="normal" if fila and fila.ruta else "disabled")
        for boton in self.etiquetas:
            boton.configure(state="normal" if fila and fila.huella else "disabled")
        pendientes = getattr(self.control, "pendientes_clasificacion", 0)
        aviso = f"{pendientes} pendientes de clasificación. Consulta Resultados." if pendientes else ""
        if self.control.cola:
            aviso = "Importando archivos…"
        self.pie.configure(text=self.control.error or (fila.detalle if fila else "") or aviso or
            "Selecciona un .cer importado para confirmar su tipo. La e.firma de la bóveda se identifica por su origen.")

    def al_mostrar(self):
        self.control.actualizar()

    def refrescar(self):
        datos = self.control.vigencias
        estados = [v.estado for v in datos]
        self.resumen.configure(text=f"{estados.count('Vencido')} vencidos   ·   "
            f"{estados.count('Por vencer')} por vencer   ·   {estados.count('Vigente')} vigentes   ·   "
            f"{estados.count('Sin archivos')} clientes sin archivos")
        criterio = self.filtro.get()
        filas = []
        for v in datos:
            if criterio == "Alertas" and v.estado not in vencimientos.ALERTAS:
                continue
            if criterio not in ("Todos", "Alertas", v.tipo, v.estado):
                continue
            fecha = v.fin.astimezone().strftime("%d/%m/%Y %H:%M") if v.fin else "—"
            filas.append((v, (v.estado, v.nombre, v.rfc, v.tipo, v.dias, fecha, v.serie, v.ruta.name if v.ruta else "—"), v.estado))
        self.mostrar(filas)
