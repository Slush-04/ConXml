"""Resumen fiscal anual y trazabilidad por celda desde el catálogo local."""
from datetime import date
from pathlib import Path
from tkinter import messagebox, simpledialog

import customtkinter as ctk

from conxml import visor_fiscal as vf
from conxml.archivos import abrir_local
from conxml.config import Config
from conxml.conciliacion import SENTIDOS
from conxml.sat import metadatos
from conxml.ui.tabla_visor import TablaVisor
from conxml.ui import theme as th
from conxml.ui.tablas import ajustar_columnas, formato_monto
from conxml.ui.seguimiento_metadatos import RECOMENDACION_METADATOS
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, texto_adaptable


class VisorFiscal(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.contexto = None
        self.cargado = None
        self.meses = {}
        self.filas = []
        self.fuentes = {}
        self.desglose = None
        self.controles = {}
        barra = BarraAdaptable(self)
        barra.grid(row=0, column=0, sticky="ew", pady=(8, 2))

        def selector(clave, titulo, valores, ancho):
            caja = barra.agregar(ctk.CTkFrame(barra, fg_color="transparent"))
            ctk.CTkLabel(caja, text=titulo, height=20, text_color=th.TEXTO_SECUNDARIO,
                         font=(th.FUENTE, th.TAM_NOTA)).pack(anchor="w")
            menu = ctk.CTkOptionMenu(caja, values=valores, width=ancho,
                                     command=lambda _: self.cambio(clave))
            menu.pack()
            self.controles[clave] = menu

        selector("anio", "Ejercicio", [str(i) for i in range(date.today().year, 2010, -1)], 85)
        selector("direccion", "Facturas", ["Recibidas", "Emitidas"], 118)
        selector("tipo", "Comprobante", list(vf.TIPOS), 115)
        selector("regimen", "Régimen", ["Todos"], 100)
        selector("leyenda", "Leyenda fiscal", ["No","Sí","Todas","PODEBI","POINBI"], 118)
        selector("metodo", "Método de pago", ["PUE","PPD","Ambos"], 125)
        selector("forma", "Forma de pago", ["Bancarizado","Efectivo","Todas"], 144)
        selector("uso", "Uso del CFDI", [vf.GASTOS,"Todos"], 190)
        selector("precision", "Montos en MXN", ["Pesos","Centavos"], 120)

        herramientas = BarraAdaptable(self)
        herramientas.grid(row=1, column=0, sticky="ew", pady=5)
        self.herramientas = herramientas
        self.consultar = herramientas.agregar(BotonPrimario(herramientas, "Consultar", self.cargar))
        self.solicitar = herramientas.agregar(BotonSecundario(
            herramientas, "Solicitar metadatos faltantes", self.solicitar_anual))
        self.volver = herramientas.agregar(BotonSecundario(herramientas, "Volver al año", self.resumen))
        self.grupo = herramientas.agregar(ctk.CTkSegmentedButton(
            herramientas, values=["Integran", "Excluidas", "Todas", "Cálculo"], command=lambda _: self.listar()))
        self.buscar = herramientas.agregar(ctk.CTkEntry(herramientas, width=230, placeholder_text="UUID, RFC, nombre o motivo"))
        self.buscar.bind("<KeyRelease>", lambda _: self.listar())
        self.abrir = herramientas.agregar(BotonSecundario(herramientas, "Abrir XML", self.archivo))
        self.factura = herramientas.agregar(BotonSecundario(
            herramientas, "Factura relacionada", lambda: self.archivo(True)))
        self.titulo = ctk.CTkLabel(self, text="", anchor="w", justify="left",
                                   font=(th.FUENTE, th.TAM_BODY, "bold"), text_color=th.TEXTO)
        self.titulo.grid(row=2, column=0, sticky="ew", pady=(0, 4))
        texto_adaptable(self.titulo, self)
        marco = ctk.CTkFrame(self)
        marco.grid(row=3, column=0, sticky="nsew")
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        self.tabla = TablaVisor(marco, columns=(), seleccion_por_filas=True)
        self.tabla.grid(row=0, column=0, sticky="nsew")
        self.tabla.tag_configure("total", background="#E0ECFC", foreground="#183A62")
        self.tabla.tag_configure("excluida", foreground="#885020")
        self.tabla.bind("<Double-1>", self.doble_clic)
        self.nota = ctk.CTkLabel(self, text="", anchor="w", justify="left", text_color=th.TEXTO_SECUNDARIO)
        self.nota.grid(row=4, column=0, sticky="ew", pady=5)
        texto_adaptable(self.nota, self)
        self.limpiar()

    def limpiar(self):
        self.cargado = None
        self.solicitar.configure(state="disabled")
        self.meses, self.filas, self.fuentes = {}, [], {}
        self.desglose = None
        self.tabla.delete(*self.tabla.get_children())
        self.buscar.delete(0, "end")
        self.titulo.configure(text="")
        self.nota.configure(text="")
        self.modo(False)

    def modo(self, detalle):
        self.herramientas.visible(self.consultar, not detalle)
        self.herramientas.visible(self.solicitar, not detalle)
        self.herramientas.visible(self.factura, detalle and self.criterio.tipo == "Pago")
        for w in (self.volver, self.grupo, self.buscar, self.abrir):
            self.herramientas.visible(w, detalle)

    def iniciar(self, p, direccion):
        self.contexto = (p.cliente, p.rfc)
        self.controles["anio"].set(p.mes[:4])
        self.controles["direccion"].set("Emitidas" if direccion == "Emitidos" else "Recibidas")
        self.controles["tipo"].set("Ingreso")
        self.predeterminados()
        self.cargar()

    def predeterminados(self):
        recibidas = self.controles["direccion"].get() == "Recibidas"
        tipo = self.controles["tipo"].get()
        pago = tipo == "Pago"
        for k, v in (("metodo", "PUE" if recibidas and tipo == "Ingreso" else "Ambos"),
                     ("forma", "Bancarizado" if recibidas and tipo != "Egreso" else "Todas"),
                     ("uso", vf.GASTOS if recibidas and tipo != "Egreso" else "Todos"),
                     ("leyenda", "No"), ("regimen", "Todos")):
            self.controles[k].set(v)
        self.controles["metodo"].configure(state="disabled" if pago else "normal")

    def cambio(self, clave):
        if clave in ("direccion", "tipo"):
            self.predeterminados()
        if clave in ("anio", "direccion"):
            self.cargar()
        elif self.cargado:
            self.resumen()

    def corresponde(self, periodo):
        # El botón y el seguimiento anual abarcan ambas direcciones.
        return self.cargado is not None and self.cargado[:3] == (periodo.cliente, periodo.rfc, periodo.mes[:4])

    def plan(self):
        monitor = getattr(self.app, "seguimiento_metadatos", None)
        return metadatos.plan_anual(self.app.db_path, *self.cargado[:3], "Ambas", monitor.activos if monitor else {})

    def solicitar_anual(self):
        clave = self.cargado
        if not clave or self.app._ocupada or self.app.cliente_actual != clave[0]:
            return
        plan = self.plan()
        if not plan.periodos:
            self.resumen()
            return

        def nombres(periodos):
            meses = [vf.MESES[int(p.mes[-2:])-1] for p in periodos]
            return ",\n".join(", ".join(meses[i:i+6]) for i in range(0, len(meses), 6))

        lineas = [f"{clave[1]} · Ejercicio {clave[2]}"]
        for sentido in SENTIDOS:
            lineas.append(f"\n{sentido}")
            inicio = len(lineas)
            for titulo, grupo in (("Solicitar", plan.nuevos), ("Retomar", plan.reanudar),
                                  ("En seguimiento", plan.activos), ("Revisar en Descargas SAT", plan.bloqueados)):
                periodos = [p for p in grupo if p.direccion == sentido]
                if periodos:
                    lineas.append(f"{titulo} ({len(periodos)}) · {nombres(periodos)}")
            if len(lineas) == inicio:
                lineas.append("Sin meses pendientes")
        lineas.append("")
        if plan.nuevos:
            lineas.extend([RECOMENDACION_METADATOS, ""])
        lineas.extend(["Solo metadatos. Seguimiento hasta 30 minutos con la e.firma en memoria.",
                       "Contraseña de la clave privada"])
        clave_firma = simpledialog.askstring("Metadatos del ejercicio", "\n".join(lineas),
                                             show="●", parent=self)
        if not clave_firma or self.cargado != clave or self.app._ocupada or self.app.cliente_actual != clave[0]:
            return
        secreto = [clave_firma]
        del clave_firma
        self.solicitar.configure(state="disabled")
        self.consultar.configure(state="disabled")
        for menu in self.controles.values():
            menu.configure(state="disabled")

        monitor = self.app.seguimiento_metadatos
        sesion = monitor.sesion

        def cancelado():
            return monitor.sesion != sesion or self.app._cierre_solicitado

        def trabajo(progreso):
            return metadatos.iniciar(Config(), plan.periodos, "ejercicio", secreto,
                                      plan=plan, progreso=progreso, cancelar=cancelado)

        def recibir(revisiones):
            self.habilitar()
            if self.app.cliente_actual != clave[0] or cancelado():
                return
            monitor.recibir_anual(revisiones, plan)
            self.app.actualizar_cotejo()
            if self.cargado == clave:
                self.cargar()
            elif self.app._pantalla_actual is self.master:
                self.master.cargar("ver")

        def error(_):
            secreto.clear()
            self.habilitar()
            if self.cargado == clave:
                self.titulo.configure(text="No se completó el lote. Consulta los folios en Descargas SAT.")
                self.solicitar.configure(state="normal")

        if not self.app.ejecutar(trabajo, recibir, f"Metadatos · Emitidos y recibidos {clave[2]}",
                                  con_progreso=True, al_error=error):
            error(None)

    def habilitar(self):
        self.consultar.configure(state="normal")
        for k, w in self.controles.items():
            if k != "metodo" or self.controles["tipo"].get() != "Pago":
                w.configure(state="normal")

    def cargar(self, conservar_detalle=False):
        detalle = None
        if conservar_detalle and self.desglose is not None:
            detalle = self.mes_detalle, self.campo, self.grupo.get(), self.buscar.get()
        if not self.contexto or self.app.cliente_actual != self.contexto[0]:
            return
        self.limpiar()
        if self.app._ocupada:
            self.titulo.configure(text="Hay una operación en curso. Pulsa Consultar cuando termine.")
            return
        clave = (*self.contexto, self.controles["anio"].get(), self.controles["direccion"].get())
        self.titulo.configure(text="Leyendo XML y metadatos locales…")
        for w in self.controles.values():
            w.configure(state="disabled")
        self.consultar.configure(state="disabled")

        def trabajo():
            try:
                return vf.leer(self.app.db_path, *clave)
            except Exception:
                return None

        def recibir(datos):
            self.habilitar()
            if self.contexto != clave[:2] or self.app.cliente_actual != clave[0]:
                return
            if datos is None:
                self.titulo.configure(text="No se pudo leer el ejercicio. Revisa el cliente y su catálogo local.")
                return
            self.cargado = clave
            self.filas, self.fuentes = datos
            for k, opciones in (("regimen", ["Todos"]), ("forma", ["Bancarizado", "Efectivo", "Todas"]),
                                ("uso", [vf.GASTOS, "Todos"])):
                menu = self.controles[k]
                valores = opciones + sorted({f[k] for f in self.filas if f[k]})
                menu.configure(values=valores)
                if menu.get() not in valores:
                    menu.set(opciones[0])
            self.resumen()
            if detalle:
                mes, campo, grupo, texto = detalle
                self.ver(mes, campo)
                self.grupo.set(grupo)
                self.buscar.insert(0, texto)
                self.listar()

        if not self.app.ejecutar(trabajo, recibir, "Consultando el visor fiscal local…"):
            recibir(None)

    def columnas(self, nombres, numericas):
        self.tabla.delete(*self.tabla.get_children())
        self.tabla.configure(displaycolumns="#all", columns=nombres)
        for k in nombres:
            self.tabla.heading(k, text=k)
            dinero = k in numericas and k not in vf.CUENTAS
            if k == "Aporte" and self.campo in vf.CUENTAS:
                dinero = False
            self.tabla.column(k, monetaria=dinero)
        self.tabla.sheet.set_xview(0)
        self.tabla.sheet.set_yview(0)

    def formato(self, k, n):
        if k in vf.CUENTAS:
            return f"{n:,}"
        if self.controles["precision"].get() == "Pesos":
            return vf.pesos(n)
        return n

    def resumen(self):
        if not self.cargado:
            return
        self.desglose = None
        self.modo(False)
        plan = self.plan()
        cantidad = len(plan.periodos)
        if cantidad:
            texto = "Solicitar metadatos" if plan.nuevos else "Retomar seguimiento"
            emitidos = sum(p.direccion == "Emitidos" for p in plan.periodos)
            texto += f" · Emitidos ({emitidos}) y recibidos ({cantidad-emitidos})"
        elif plan.activos:
            texto = f"Seguimiento activo ({len(plan.activos)})"
        else:
            texto = "Revisar en Descargas SAT" if plan.bloqueados else "Metadatos disponibles"
        self.solicitar.configure(text=texto, state="normal" if cantidad else "disabled")
        sentido = "Emitidos" if self.cargado[3] == "Emitidas" else "Recibidos"
        estados = {p.mes[-2:]: "En seguimiento" for p in plan.activos if p.direccion == sentido}
        estados.update({p.mes[-2:]: "Por retomar" for p in plan.reanudar if p.direccion == sentido})
        estados.update({p.mes[-2:]: estado for p, estado in plan.bloqueados.items() if p.direccion == sentido})
        self.criterio = vf.Filtro(**{k:self.controles[k].get() for k in vf.Filtro.__dataclass_fields__})
        self.meses = vf.calcular(self.filas, self.criterio)
        self.meses[0] = [f for mes in self.meses.values() for f in mes]
        totales = {i: vf.totales(filas, self.criterio.tipo) for i, filas in self.meses.items()}
        campos = tuple(k for k in vf.columnas(self.criterio.tipo)
                       if any(total[k] for total in totales.values()))
        self.columnas(("Periodo", "Metadatos", *campos), campos)
        for i, filas in self.meses.items():
            total = totales[i]
            periodo = vf.MESES[i-1] if i else "Total anual"
            fuente = self.fuentes.get(f"{i:02}")
            corte = (fuente[0][:10] + ("" if fuente[1] else " · parcial")) if fuente else "Sin corte"
            if i:
                if f"{self.cargado[2]}-{i:02}" > date.today().isoformat()[:7]:
                    corte = "Mes futuro"
                if f"{i:02}" in estados:
                    corte = estados[f"{i:02}"] + (" · " + corte if fuente else "")
            montos = [self.formato(k, total[k]) if total[k] or k in vf.CUENTAS else "" for k in campos]
            if not filas and not fuente and i:
                montos = ["—"] * len(campos)
            self.tabla.insert("", "end", iid=str(i), values=(periodo,corte if i else "",*montos),
                              tags=() if i else ("total",))
        ajustar_columnas(self.tabla)
        sin_estado = len({f["uuid"] for f in self.filas if f["sat"] == "Sin validar" and
                          f["tipo"] == vf.TIPOS[self.criterio.tipo]})
        completos = sum(bool(f[1]) for f in self.fuentes.values())
        self.titulo.configure(text=f"{self.cargado[3]} · {self.cargado[2]} · Cálculo local en MXN   |   "
                                   f"{completos}/12 meses con metadatos completos · {sin_estado} sin validar")
        if plan.bloqueados:
            self.titulo.configure(text=self.titulo.cget("text") + f" · {len(plan.bloqueados)} por revisar en Descargas SAT")
        fecha = "Fecha de pago · uso de la factura relacionada" if self.criterio.tipo == "Pago" else "Fecha de emisión"
        self.nota.configure(text=f"Doble clic en un importe para ver sus facturas y exclusiones. {fecha}. "
                                 "Solo se suman vigentes. Los meses sin corte completo pueden diferir del portal.")

    def doble_clic(self, evento):
        item = self.tabla.identify_row(evento.y)
        if not item:
            return
        if self.desglose is not None:
            if self.grupo.get() == "Cálculo":
                self.ver(self.mes_detalle, vf.clave_paso(self.pasos, int(item)))
                return
            self.tabla.selection_set(item)
            self.archivo()
            return
        col = self.tabla.sheet.identify_column(evento, allow_end=False)
        if col is not None:
            campo = self.tabla["displaycolumns"][col]
            self.ver(int(item), campo if campo in vf.columnas(self.criterio.tipo) else "Vigentes")

    def ver(self, mes, campo):
        self.mes_detalle = mes
        self.modo(True)
        filas = self.meses[mes]
        tipo = self.criterio.tipo
        if isinstance(campo, tuple):
            pasos = list(vf.calculo_periodo(filas, tipo))
            indice = next((i for i in range(len(pasos)) if vf.clave_paso(pasos, i) == campo), None)
            if indice is None:
                # El corte actualizado ya no incluye este concepto.
                return self.ver(mes, "Pagado" if tipo == "Pago" else "Total")
            self.desglose = list(vf.detalle_calculo(filas, tipo, pasos, indice))
            etiqueta = " · ".join(filter(None, campo))
            total = pasos[indice][2]
        else:
            self.desglose = list(vf.detalle(filas, campo))
            etiqueta = campo
            total = vf.totales(filas, tipo)[campo]
        incluidos = sum(f["incluye"] for f in self.desglose)
        self.grupo.set("Integran" if incluidos else "Excluidas")
        self.buscar.delete(0, "end")
        periodo = vf.MESES[mes-1] if mes else "Total anual"
        importe = f"{total:,}" if campo in vf.CUENTAS else formato_monto(total)
        self.titulo.configure(text=f"{periodo} · {etiqueta} · {importe}   |   {incluidos} filas incluidas · "
                                   f"{len(self.desglose)-incluidos} excluidas")
        self.titulo_detalle = self.titulo.cget("text")
        self.campo = campo
        self.listar()

    def listar(self):
        if self.desglose is None:
            return
        calculo = self.grupo.get() == "Cálculo"
        for w in (self.buscar, self.abrir):
            self.herramientas.visible(w, not calculo)
        self.herramientas.visible(self.factura, not calculo and self.criterio.tipo == "Pago")
        if calculo:
            self.mostrar_calculo()
            return
        self.titulo.configure(text=self.titulo_detalle)
        campos = ("Fecha","Aporte","Motivo","Nombre","RFC","Total o pago MXN","Folio","Estado","Tipo","Método","Forma",
                  "Uso","Régimen","Leyenda","UUID","UUID relacionado")
        visibles = []
        grupo = self.grupo.get()
        texto = self.buscar.get().strip().casefold()
        for i, f in enumerate(self.desglose):
            if grupo != "Todas" and f["incluye"] != (grupo == "Integran"):
                continue
            aporte = f["aporte"]
            monto = f["montos"].get("Total", f["montos"].get("Pagado"))
            valores = (f["fecha"], aporte, f["razon"] or "Incluida", f["nombre"], f["rfc"],
                       monto if monto is not None else "", f["folio"],
                       f["sat"], f["tipo"], f["metodo"], f["forma"], f["uso"], f["regimen"],
                       f["leyenda"] or "No", f["uuid"], f["relacionado"])
            if not texto or texto in " ".join(str(v) for v in valores).casefold():
                visibles.append((str(i), valores, () if f["incluye"] else ("excluida",)))
        indices = [j for j in range(len(campos)) if any(
            valores[j] is not None and str(valores[j]).strip() not in ("", "—") for _, valores, _ in visibles)]
        self.columnas(tuple(campos[j] for j in indices) or ("Fecha",), {"Aporte", "Total o pago MXN"})
        for iid, valores, tags in visibles:
            self.tabla.insert("", "end", iid=iid, values=tuple(valores[j] for j in indices), tags=tags)
        ajustar_columnas(self.tabla)
        self.nota.configure(text=f"{len(self.tabla.get_children()):,} filas visibles · Doble clic para abrir el XML. "
                                 "En pagos se muestra una fila por documento relacionado.")

    def mostrar_calculo(self):
        campos = ("Operación", "Concepto", "Importe MXN", "Comprobantes")
        self.columnas(campos, {"Importe MXN"})
        mes = self.mes_detalle
        tipo = self.criterio.tipo
        filas = self.meses[mes]
        periodo = vf.MESES[mes-1] if mes else "Total anual"
        total = vf.totales(filas, tipo)
        importe = total["Pagado" if tipo == "Pago" else "Total"]
        self.titulo.configure(text=f"{periodo} · {tipo} · {total['Vigentes']} CFDI vigentes · {formato_monto(importe)}")
        self.pasos = list(vf.calculo_periodo(filas, tipo))
        for i, (op, concepto, monto) in enumerate(self.pasos):
            cantidad = vf.comprobantes_paso(filas, tipo, self.pasos, i)
            self.tabla.insert("", "end", iid=str(i), values=(op, concepto, monto, cantidad),
                              tags=("total",) if op == "=" else ("excluida",) if concepto.startswith("Diferencia") else ())
        ajustar_columnas(self.tabla)
        nota = ("Se suman bases y traslados y se restan retenciones. El total corresponde a los pagos de los XML."
                if tipo == "Pago" else "Las filas ↳ detallan las bases y no se suman de nuevo. Se agregan los traslados y se restan las retenciones.")
        self.nota.configure(text=f"Doble clic en un concepto para ver los CFDI que lo integran. {nota}")

    def archivo(self, relacionada=False):
        if self.desglose is None or self.app.cliente_actual != self.contexto[0]:
            return
        for item in self.tabla.selection():
            f = self.desglose[int(item)]
            ruta = Path((f.get("factura") if relacionada and f["relacionado"] else "" if relacionada else f["ruta"]) or "")
            if ruta.suffix.lower() == ".xml" and ruta.is_file() and not ruta.is_symlink():
                abrir_local(ruta)
                return
        mensaje = ("Selecciona un pago con su factura relacionada disponible en el catálogo." if relacionada
                   else "Selecciona una fila con XML local disponible.")
        messagebox.showinfo("Visor fiscal SAT", mensaje, parent=self)
