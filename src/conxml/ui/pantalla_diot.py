"""Preparación local de la carga masiva de operaciones con terceros."""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from conxml import diot
from conxml.ui import theme as th
from conxml.ui.iconos import icono
from conxml.ui.tablas import ajustar_columnas, formato_monto
from conxml.ui.responsive import escalado_widget
from conxml.ui.widgets import (
    BarraAdaptable, BotonPrimario, BotonSecundario, Encabezado, Metrica, PanelCard,
    texto_adaptable,
)


class PantallaDiot(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=th.FONDO)
        self.app = app
        self.cliente = None
        self.datos = []
        self.periodo = ""
        self._contenedor = ctk.CTkFrame(self, fg_color="transparent")
        self._contenedor.pack(fill="both", expand=True, padx=16, pady=16)
        cuerpo = self._contenedor
        cuerpo.columnconfigure(0, weight=1)
        cuerpo.rowconfigure(3, weight=1)
        self._encabezado = Encabezado(
            cuerpo, "Reporte DIOT",
            "Prepara la declaración de operaciones con terceros a partir de los CFDI recibidos.",
        )
        self._encabezado.grid(row=0, column=0, sticky="ew")
        filtros = PanelCard(cuerpo)
        filtros.grid(row=1, column=0, sticky="ew", pady=(10, 8))
        barra = BarraAdaptable(filtros)
        barra.pack(fill="x", padx=14, pady=10)

        def selector(nombre, valores, ancho):
            grupo = ctk.CTkFrame(barra, fg_color="transparent")
            ctk.CTkLabel(grupo, text=nombre, text_color=th.TEXTO_SECUNDARIO).pack(
                side="left", padx=(0, 6))
            combo = ctk.CTkComboBox(grupo, width=ancho, height=32, state="readonly",
                                    values=valores, command=lambda _: self._acciones())
            combo.pack(side="left")
            barra.agregar(grupo)
            return combo

        anterior = date.today().replace(day=1) - timedelta(days=1)
        self.anio = selector("Año", [str(i) for i in range(date.today().year, 2024, -1)], 88)
        self.mes = selector("Mes", [f"{i:02}" for i in range(1, 13)], 72)
        self.anio.set(str(anterior.year))
        self.mes.set(f"{anterior.month:02}")
        generar = barra.agregar(BotonPrimario(barra, "Generar desde XML", self.generar))
        generar.configure(width=150)
        self.exportar = barra.agregar(BotonSecundario(
            barra, "Exportar TXT", self.guardar, image=icono("guardar", th.TEXTO, 16)))

        self.exportar.configure(width=132)
        self.resumen = ctk.CTkFrame(cuerpo, fg_color="transparent")
        self.resumen.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.metricas = []
        for i, (nombre, tono) in enumerate((("Registros", "azul"), ("Por revisar", "ambar"),
                                           ("IVA acreditable", "verde"), ("IVA retenido", "azul"))):
            tarjeta = Metrica(self.resumen, nombre, "—", tono)
            tarjeta.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0 if i == 3 else 4))
            self.resumen.columnconfigure(i, weight=1, uniform="metricas")
            self.metricas.append(tarjeta)

        lista = PanelCard(cuerpo)
        lista.grid(row=3, column=0, sticky="nsew")
        lista.columnconfigure(0, weight=1)
        lista.rowconfigure(1, weight=1)
        self.info = ctk.CTkLabel(lista, text="", anchor="w", justify="left",
                                 font=(th.FUENTE, th.TAM_H3, "bold"))
        self.info.grid(row=0, column=0, sticky="ew", padx=14, pady=(6, 4))
        texto_adaptable(self.info, lista)
        marco = ctk.CTkFrame(lista, fg_color=th.FONDO_TARJETA, corner_radius=0)
        marco.grid(row=1, column=0, sticky="nsew", padx=12)
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        columnas = ("RFC o ID", "Proveedor", "Operación", "Base 16%", "IVA acredit.", "Retenido", "Revisión")
        self.tabla = ttk.Treeview(marco, columns=columnas, show="headings", selectmode="browse",
                                  style="Tabla.Treeview", height=4)
        for col, ancho in zip(columnas, (140, 180, 90, 100, 100, 90, 100)):
            self.tabla.heading(col, text=col)
            self.tabla.column(col, width=ancho, minwidth=70, anchor="e" if col in columnas[3:6] else "w")
        self.tabla.tag_configure("alterno", background=th.FONDO)
        self.tabla.tag_configure("avisos", foreground=th.AMBAR)
        self.tabla.tag_configure("listo", foreground=th.VERDE)
        self.tabla.grid(row=0, column=0, sticky="nsew")
        for eje, fila, col, lado in (("vertical", 0, 1, "ns"), ("horizontal", 1, 0, "ew")):
            vertical = eje == "vertical"
            scroll = ttk.Scrollbar(marco, orient=eje, command=self.tabla.yview if vertical else self.tabla.xview)
            scroll.grid(row=fila, column=col, sticky=lado)
            self.tabla.configure(**{"yscrollcommand" if vertical else "xscrollcommand": scroll.set})
        self.tabla.bind("<Double-1>", lambda e: self.editar())
        self.tabla.bind("<Return>", lambda e: self.editar())
        self.tabla.bind("<<TreeviewSelect>>", lambda e: self._acciones())
        self.vacio = ctk.CTkLabel(marco, text="", text_color=th.TEXTO_SECUNDARIO,
                                  font=(th.FUENTE, th.TAM_BODY), wraplength=360)
        botones = BarraAdaptable(lista)
        botones.grid(row=2, column=0, sticky="ew", padx=12, pady=8)
        self.revisar = botones.agregar(BotonSecundario(botones, "Revisar proveedor", self.editar))
        self.revisar.configure(width=128)
        self.agregar = botones.agregar(BotonSecundario(botones, "Agregar", lambda: self.editar(True)))
        self.quitar = botones.agregar(BotonSecundario(
            botones, "Eliminar", self.eliminar, image=icono("papelera", th.ROJO, 16)))
        self.quitar.configure(text_color=th.ROJO, hover_color=th.ROJO_FONDO)
        self.comparar = botones.agregar(BotonSecundario(botones, "Totales TXT", self.totales_txt))
        self.total = ctk.CTkLabel(cuerpo, justify="left", anchor="w", text="",
                                  text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_NOTA))
        self.total.grid(row=4, column=0, sticky="ew", pady=(6, 0))
        texto_adaptable(self.total, cuerpo, margen=8)
        self._tamano = None
        tk.Misc.bind(self, "<Configure>", self._adaptar, add="+")

    def _adaptar(self, evento):
        if evento.widget is not self:
            return
        escala = escalado_widget(self)
        ancho, alto = evento.width / escala, evento.height / escala
        self._encabezado.ajustar_ancho(max(220, int(ancho)-36))
        compacto, bajo = ancho < 760, alto < 560 or ancho < 540
        if self._tamano == (compacto, bajo):
            return
        self._tamano = compacto, bajo
        self._contenedor.pack_configure(padx=8 if compacto else 16, pady=6 if bajo else 16)
        for tarjeta in self.metricas:
            tarjeta.contenido.pack_configure(padx=(22, 6), pady=4 if bajo else 10)
            tarjeta.lbl_valor.configure(font=(th.FUENTE, 16 if compacto else th.TAM_H1, "bold"))
        if bajo:
            self.resumen.grid_remove()
        else:
            self.resumen.grid()

    def _acciones(self):
        seleccionado = bool(self.tabla.selection())
        vigente = self.periodo == self.anio.get() + "-" + self.mes.get()
        for boton, activo in ((self.revisar, seleccionado), (self.quitar, seleccionado),
                              (self.agregar, self.periodo), (self.comparar, self.datos),
                              (self.exportar, self.datos and vigente)):
            boton.configure(state="normal" if activo else "disabled")
        if self.periodo:
            estado = f"{self.cancelados} cancelados excluidos" if vigente else "Genera el periodo elegido"
            titulo = f"Proveedores   ·   {self.rfc}   ·   {self.periodo}   ·   {estado}"
        else:
            titulo = "Proveedores"
        self.info.configure(text=titulo)

    def al_mostrar(self):
        if self.cliente != self.app.cliente_actual:
            self.cliente = self.app.cliente_actual
            self.periodo = ""
            self.datos = []
        self.refrescar()

    def generar(self):
        if self.datos and not messagebox.askyesno("Reporte DIOT", "¿Reemplazar el borrador y sus ajustes?"):
            return
        periodo = self.anio.get() + "-" + self.mes.get()
        cliente = self.cliente
        from conxml.conciliacion import aviso
        revision = aviso(self.app.db_path, cliente, periodo, direccion="Recibidos")
        if revision and any(revision[1:]) and not messagebox.askyesno(
            "Conciliación SAT", f"{periodo} tiene {revision[1]} diferencias y {revision[2]} solicitudes "
            "pendientes en recibidos. ¿Generar el borrador de todas formas?", parent=self):
            return

        def recibir(resultado):
            if cliente == self.app.cliente_actual == self.cliente:
                self.rfc, self.datos, self.cancelados = resultado
                self.periodo = periodo
                self.refrescar()

        self.app.ejecutar(lambda: diot.generar(self.app.db_path, cliente, periodo),
                          recibir, "Preparando DIOT…")

    def refrescar(self):
        self.tabla.delete(*self.tabla.get_children())
        self._acciones()
        if self.datos:
            self.vacio.place_forget()
        else:
            self.vacio.configure(text=("No hay operaciones en este periodo. Puedes agregar un proveedor."
                                       if self.periodo else "Selecciona el año y el mes y pulsa Generar desde XML."))
            self.vacio.place(relx=0.5, rely=0.58, anchor="center")
        for i, p in enumerate(self.datos):
            alerta = bool(p.avisos)
            etiquetas = ["alterno"] if i % 2 else []
            if p.efectos or alerta:
                etiquetas.append("listo" if p.efectos else "avisos")
            self.tabla.insert("", "end", iid=str(i), tags=etiquetas, values=(
                p.rfc or p.identificacion, p.nombre, p.operacion or "—", formato_monto(p.entero(12)),
                formato_monto(sum(p.entero(j) for j in range(18, 28))), formato_monto(p.entero(48)),
                "Revisado" if p.efectos else ("Con avisos" if alerta else "Pendiente")))
        ajustar_columnas(self.tabla)
        def suma(indices):
            return sum(p.entero(j) for p in self.datos for j in indices)
        pendientes = sum(not p.efectos for p in self.datos)
        for tarjeta, valor in zip(self.metricas, (str(len(self.datos)), str(pendientes),
                                   f"$ {suma(range(18,28)):,}", f"$ {suma([48]):,}")):
            tarjeta.lbl_valor.configure(text=valor if self.periodo else "—")
        self.total.configure(text=(
            f"Bases $ {suma(range(8,18,2)):,}   ·   Devoluciones $ {suma(range(9,18,2)):,}   ·   "
            f"IVA no acreditable $ {suma(range(28,48)):,}   ·   Exentos $ {suma([49,50]):,}   ·   "
            f"0% $ {suma([51]):,}   ·   No objeto $ {suma([52,53]):,}\n"
            "Importes redondeados por registro. Los ajustes son temporales."
            if self.datos else "Los ajustes son temporales. En el SAT, importa el TXT con Agregar desde archivo."))

    def totales_txt(self):
        ventana = ctk.CTkToplevel(self)
        ventana.title("Comparación de importes · " + self.periodo)
        ventana.transient(self.winfo_toplevel())
        ventana.geometry("720x440")
        ventana.configure(fg_color=th.FONDO)
        ventana.grab_set()
        Encabezado(ventana, "Totales TXT",
                   f"{self.periodo}   ·   Compara el borrador en MXN con el redondeo por registro.").pack(
                       fill="x", padx=16, pady=(12, 0))
        panel = ctk.CTkScrollableFrame(ventana, fg_color=th.FONDO_TARJETA, border_color=th.BORDE, border_width=1)
        panel.pack(fill="both", expand=True, padx=12, pady=10)
        for j, etiqueta in enumerate(("Campo", "Borrador", "TXT", "Diferencia")):
            panel.columnconfigure(j, weight=1)
            ctk.CTkLabel(panel, text=etiqueta, text_color=th.TEXTO_SECUNDARIO,
                         fg_color=th.FONDO_ENTRADA, font=(th.FUENTE, th.TAM_NOTA, "bold")).grid(
                             row=0, column=j, sticky="ew", pady=(4, 6))
        nombres = dict(enumerate(diot.ADICIONALES, 48))
        for seccion, inicio, columnas in diot.SECCIONES:
            for i, rubro in enumerate(diot.RUBROS):
                for j, columna in enumerate(columnas):
                    nombres[inicio + i*len(columnas) + j] = f"{seccion} · {rubro} · {columna}"
        for campo in range(8, 54):
            monto = sum(p.montos.get(campo, 0) for p in self.datos)
            txt = sum(p.entero(campo) for p in self.datos)
            if monto or txt:
                valores = (f"{campo} · {nombres[campo]}", formato_monto(monto), formato_monto(txt), formato_monto(txt-monto))
                for j, valor in enumerate(valores):
                    ctk.CTkLabel(panel, text=valor, wraplength=325 if j == 0 else 0,
                                 justify="left").grid(row=campo, column=j, sticky="e" if j else "w", padx=9)

    def eliminar(self):
        if self.tabla.selection() and messagebox.askyesno("DIOT", "¿Quitar del borrador?"):
            self.datos.pop(int(self.tabla.selection()[0]))
            self.refrescar()

    def editar(self, nuevo=False):
        if not self.periodo or (not nuevo and not self.tabla.selection()):
            messagebox.showinfo("DIOT", "Genera el borrador y selecciona un proveedor o usa Agregar.")
            return
        indice = len(self.datos) if nuevo else int(self.tabla.selection()[0])
        p = diot.Proveedor("") if nuevo else self.datos[indice]
        ventana = ctk.CTkToplevel(self)
        ventana.title(f"Datos del tercero · {self.periodo}")
        ventana.minsize(750, 400)
        ventana.geometry(f"760x{min(720, self.winfo_screenheight()-110)}")
        ventana.transient(self.winfo_toplevel())
        ventana.configure(fg_color=th.FONDO)
        ventana.grab_set()
        panel = ctk.CTkScrollableFrame(ventana, fg_color=th.FONDO_TARJETA, border_color=th.BORDE, border_width=1)
        panel.pack(fill="both", expand=True, padx=10, pady=8)

        def titulo(texto):
            ctk.CTkLabel(panel, text=texto, text_color=th.PRIMARIO,
                         font=(th.FUENTE, 15, "bold")).pack(anchor="w", padx=10, pady=(12, 4))

        def linea():
            fila = ctk.CTkFrame(panel, fg_color="transparent")
            fila.pack(fill="x", padx=8, pady=2)
            return fila

        titulo("Datos del tercero declarado")
        fila = linea()
        tipos = ("04 Nacional", "05 Extranjero", "15 Global")
        tipo = ctk.CTkComboBox(fila, state="readonly", values=list(tipos))
        tipo.set(next(t for t in tipos if t.startswith(p.tercero)))
        tipo.pack(side="left")
        rfc = ctk.CTkEntry(fila, placeholder_text="RFC", width=150)
        rfc.pack(side="left", padx=6)
        if p.rfc:
            rfc.insert(0, p.rfc)
        op = ctk.CTkComboBox(fila, state="readonly", width=235)
        op.pack(side="left")
        exterior = ctk.CTkFrame(panel, fg_color=th.FONDO)
        entradas = []
        for etiqueta, valor in (("Identificación fiscal", p.identificacion),
                                ("Nombre del extranjero", p.nombre),
                                ("País SAT · 3 letras", p.pais),
                                ("Jurisdicción · solo para ZZZ", p.jurisdiccion)):
            campo = ctk.CTkEntry(exterior, placeholder_text=etiqueta)
            campo.pack(fill="x", padx=6, pady=3)
            if valor:
                campo.insert(0, valor)
            entradas.append(campo)

        def configurar(valor):
            codigo = valor[:2]
            opciones = diot.POR_TERCERO[codigo]
            op.configure(values=list(opciones))
            op.set(next((o for o in opciones if o[:2] == p.operacion),
                        opciones[0] if codigo == "15" else "Tipo de operación"))
            rfc.configure(state="normal")
            rfc.delete(0, "end")
            if codigo == "15":
                rfc.insert(0, "XAXX010101000")
            elif codigo == "04" and p.rfc:
                rfc.insert(0, p.rfc)
            if codigo != "04":
                rfc.configure(state="disabled")
            exterior.pack_forget()
            if codigo == "05":
                exterior.pack(after=fila, fill="x", padx=8)

        tipo.configure(command=configurar)
        configurar(tipo.get())
        if p.tercero == "04" and p.nombre:
            ctk.CTkLabel(panel, text=p.nombre).pack(anchor="w", padx=10)
        if p.notas:
            detalle = ctk.CTkTextbox(panel, height=105, wrap="word")
            detalle.pack(fill="x", padx=8)
            detalle.insert("1.0", "\n".join(p.notas))
            if p.avisos:
                titulo(f"{len(p.avisos)} avisos · Revisa el detalle y ajusta los importes antes de guardar.")
            detalle.configure(state="disabled")
        titulo("Importes en MXN · El IVA propuesto excluye la retención del periodo")
        campos = {}

        def entrada(fila, i):
            campo = ctk.CTkEntry(fila, width=108, justify="right", placeholder_text="0")
            campo.pack(side="left", padx=3)
            if p.montos.get(i):
                campo.insert(0, str(p.montos[i]))
            campos[i] = campo

        for nombre, inicio, columnas in diot.SECCIONES:
            titulo(nombre)
            fila = linea()
            for texto in ("Rubro", *columnas):
                ctk.CTkLabel(fila, text=texto, width=194 if texto == "Rubro" else 108).pack(side="left", padx=3)
            for j, rubro in enumerate(diot.RUBROS):
                fila = linea()
                ctk.CTkLabel(fila, text=rubro, width=200, anchor="w").pack(side="left")
                for k in range(len(columnas)):
                    entrada(fila, inicio + j*len(columnas) + k)
        titulo("Datos adicionales")
        for i, texto in enumerate(diot.ADICIONALES, 48):
            fila = linea()
            ctk.CTkLabel(fila, text=texto, width=240, anchor="w").pack(side="left")
            entrada(fila, i)
        titulo("¿Se dieron efectos fiscales a los comprobantes del proveedor?")
        efectos = ctk.CTkComboBox(panel, state="readonly", values=["01 Sí", "02 No"])
        efectos.set({"01": "01 Sí", "02": "02 No"}.get(p.efectos, "Selecciona"))
        efectos.pack(anchor="w", padx=8, pady=8)

        revision = ctk.CTkCheckBox(panel, text="Concilié los pagos, la vigencia y los avisos del proveedor")
        if p.avisos:
            revision.pack(anchor="w", padx=8, pady=10)

        def aceptar():
            try:
                datos = diot.Proveedor(rfc.get().strip().upper(), p.nombre, op.get()[:2],
                                       efectos.get()[:2], notas=p.notas)
                datos.tercero = tipo.get()[:2]
                if datos.tercero == "05":
                    datos.identificacion, datos.nombre, pais, datos.jurisdiccion = (
                        e.get().strip() for e in entradas)
                    datos.pais = pais.upper()
                elif datos.tercero == "15":
                    datos.nombre = "Proveedor global"
                for i, campo in campos.items():
                    valor = campo.get().strip() or "0"
                    if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,6})?", valor):
                        raise ValueError(f"Campo {i} · Usa un importe positivo sin separador de miles.")
                    datos.montos[i] = Decimal(valor)
                datos.revisado = bool(revision.get())
                datos.fila()
                if datos.tercero == "15" and not messagebox.askyesno(
                        "Proveedor global", "¿Verificaste límites y exclusiones de la regla 4.5.2 de la RMF?",
                        parent=ventana):
                    return
            except ValueError as exc:
                messagebox.showerror("Revisa los datos", str(exc), parent=ventana)
                return
            self.datos[indice:indice+1] = [datos]
            ventana.destroy()
            self.refrescar()
            self.tabla.selection_set(str(indice))
            self.tabla.see(str(indice))

        pie = ctk.CTkFrame(ventana, fg_color="transparent")
        pie.pack(fill="x", padx=12, pady=(0, 10))
        BotonPrimario(pie, "Guardar revisión", aceptar).pack(side="right")
        BotonSecundario(pie, "Cancelar", ventana.destroy).pack(side="right", padx=8)

    def guardar(self):
        if self.periodo != self.anio.get() + "-" + self.mes.get():
            messagebox.showwarning("DIOT", "Genera el periodo seleccionado antes de exportar.")
            return
        try:
            contenido = diot.archivo(self.datos)
            if not messagebox.askyesno("Confirmar carga DIOT",
                    f"{self.rfc} · {self.periodo} · {len(self.datos)} registros\n"
                    "¿Confirmas que revisaste pagos, avisos, retenciones y acreditamiento?"):
                return
            ruta = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("TXT", "*.txt")],
                                                initialfile=f"DIOT_{self.rfc}_{self.periodo}.txt")
            if ruta:
                Path(ruta).write_bytes(contenido)
                messagebox.showinfo("DIOT", "TXT guardado. Valida la carga en el portal del SAT.")
        except (ValueError, OSError) as exc:
            messagebox.showerror("DIOT", str(exc))
