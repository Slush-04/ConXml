"""Pantalla de administración de XML: leer carpeta, previsualizar, validar y exportar.

Tres modos:
- ``cfdi40``: Ingresos, Egresos y Traslado
- ``pagos``: Complementos de pago (REP) y conciliación
- ``nomina``: Recibos de nómina
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from concurrent.futures import CancelledError, ThreadPoolExecutor
import queue
import threading

import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.catalog.visor import ConsultaVisor, ConsultaCancelada, LectorVisor
from conxml.catalog.importer import importar_carpetas

from conxml.config import Config
from conxml import estado_local
from conxml.archivos import abrir_local
from conxml.export.pdf import generar_pdf, exportar_lote, nombre_pdf
from conxml.ui.visor_pdf import abrir_vista_previa
from conxml.ui.tabla_visor import TablaVisor
from conxml.export.listado import exportar_listado
from conxml.export.nomina import exportar_nomina
from conxml.export.pagos import exportar_pagos
from conxml.sat.estatus import ConfigLote, consultar_lote
from conxml.ui import theme as th
from conxml.ui.selector_fecha import SelectorFecha
from conxml.ui import responsive as resp
from conxml.ui.columnas import GestorColumnas
from conxml.ui.iconos import icono, icono_tabla
from conxml.ui.widgets import (
    BotonSecundario,
    BotonIcono,
    Encabezado,
    BarraAdaptable,
    texto_adaptable,
    PanelCard,
    ResumenOperacion,
)

MODO_CFDI40 = "cfdi40"
MODO_PAGOS = "pagos"
MODO_NOMINA = "nomina"
TIPOS_POR_MODO = {MODO_CFDI40: ("I", "E", "T"), MODO_PAGOS: ("P",), MODO_NOMINA: ("N",)}

_COLUMNAS_CFDI40 = [
    ("verificado", "Verificado / asociado", 110),
    ("estatus", "Estado SAT", 100),
    ("es_cancelable", "Cancelable", 110),
    ("estatus_cancelacion", "Estado de cancelación", 140),
    ("relaciones", "CFDI relacionados", 160),
    ("uuid", "UUID", 240),
    ("serie", "Serie", 60),
    ("folio", "Folio", 70),
    ("version", "Versión", 60),
    ("tipo", "Tipo de comprobante", 110),
    ("fecha_timbrado", "Fecha de timbrado", 140),
    ("fecha", "Fecha de emisión", 140),
    ("lugar_expedicion", "Lugar de expedición", 110),
    ("emisor_rfc", "RFC Emisor", 110),
    ("emisor", "Nombre Emisor", 180),
    ("emisor_regimen", "Régimen fiscal", 140),
    ("receptor_rfc", "RFC Receptor", 110),
    ("receptor", "Nombre Receptor", 180),
    ("uso_cfdi", "Uso de CFDI", 160),
    ("regimen_fiscal_receptor", "Régimen del receptor", 160),
    ("domicilio_fiscal_receptor", "Domicilio fiscal del receptor", 140),
    ("forma_pago", "Forma de pago", 140),
    ("metodo_pago", "Método de pago", 120),
    ("complementos", "Complementos comprobante", 160),
    ("conceptos", "Conceptos", 220),
    ("complementos_conceptos", "Complementos conceptos", 140),
    ("subtotal", "Subtotal", 90),
    ("descuento", "Descuento", 90),
    ("total_traslados", "Total Trasladados", 100),
    ("total_retenciones", "Total Retenidos", 100),
    ("total", "Total", 100),
    ("moneda", "Moneda", 60),
    ("iva_exento", "IVA Exento Base", 90),
    ("iva_cero", "IVA Cero Base", 90),
    ("iva_8", "IVA 8 Importe", 90),
    ("iva_16", "IVA 16 Importe", 90),
    ("isr_ret", "ISR Retenido", 90),
    ("iva_ret", "IVA Retenido", 90),
    ("ieps_ret", "IEPS Retenido", 90),
    ("ret_isr_125", "Ret ISR 1.25 Importe", 100),
    ("ret_iva_106", "Ret IVA 10.6667 Importe", 110),
    ("ret_iva_8", "Ret IVA 8 Importe", 90),
    ("ret_iva_6", "Ret IVA 6 Importe", 90),
    ("ret_iva_16", "Ret IVA 16 Importe", 90),
    ("no_cert_sat", "No Certificado SAT", 140),
    ("no_cert_emisor", "No Certificado Emisor", 140),
    ("cotejo", "Conciliación SAT", 155),
    ("ruta", "Archivo XML", 200),
]

_COLUMNAS_PAGOS_CONCILIACION = [
    ("cliente", "Cliente", 120),
    ("uuid_rep", "UUID REP", 240),
    ("serie_rep", "Serie REP", 60),
    ("folio_rep", "Folio REP", 70),
    ("fecha_rep", "Fecha REP", 130),
    ("estatus_rep", "Estatus REP", 100),
    ("fecha_pago", "Fecha Pago", 130),
    ("forma_pago", "Forma Pago", 140),
    ("moneda_pago", "Moneda Pago", 70),
    ("monto", "Monto", 90),
    ("num_operacion", "Núm. Operación", 100),
    ("cta_origen", "Cuenta Origen", 110),
    ("cta_destino", "Cuenta Destino", 110),
    ("rfc_cta_origen", "RFC Cta Origen", 110),
    ("uuid_doc", "UUID Factura", 240),
    ("serie", "Serie", 60),
    ("folio", "Folio", 70),
    ("moneda_dr", "Moneda DR", 70),
    ("parcialidad", "Parcialidad", 60),
    ("saldo_ant", "Saldo Anterior", 95),
    ("pagado", "Pagado", 95),
    ("saldo_insoluto", "Saldo Insoluto", 95),
    ("estatus_factura", "Estatus Factura", 100),
    ("estatus_consultado", "Estatus consultado", 110),
    ("es_cancelable_rep", "EsCancelable REP", 110),
    ("estatus_cancelacion_rep", "EstatusCancelacion REP", 140),
    ("fecha_timbrado_rep", "FechaTimbrado REP", 130),
    ("tipo_comprobante_rep", "TipoComprobante REP", 110),
    ("ruta_rep", "Archivo XML REP", 180),
    ("es_cancelable", "Cancelable", 110),
    ("estatus_cancelacion", "Estado de cancelación", 140),
    ("fecha_timbrado", "Fecha de timbrado", 130),
    ("tipo_comprobante", "Tipo de comprobante", 110),
    ("total_factura", "Total Factura", 95),
    ("ruta", "Archivo XML", 180),
]

_COLUMNAS_NOMINA = [
    ("cliente", "Cliente", 120),
    ("estatus", "Estado SAT", 100),
    ("es_cancelable", "Cancelable", 110),
    ("estatus_cancelacion", "Estado de cancelación", 140),
    ("uuid", "UUID", 240),
    ("serie", "Serie", 60),
    ("folio", "Folio", 70),
    ("fecha_timbrado", "Fecha de timbrado", 130),
    ("fecha", "Fecha de emisión", 130),
    ("emisor_rfc", "RFC Emisor", 110),
    ("emisor_nombre", "Nombre Emisor", 180),
    ("registro_patronal", "Registro Patronal", 120),
    ("receptor_rfc", "RFC Receptor", 110),
    ("receptor_nombre", "Nombre Receptor", 180),
    ("curp", "CURP", 140),
    ("num_empleado", "Núm. de empleado", 90),
    ("puesto", "Puesto", 140),
    ("tipo_nomina", "Tipo Nomina", 90),
    ("fecha_pago", "Fecha Pago", 110),
    ("fecha_inicial_pago", "Fecha Inicial Pago", 110),
    ("fecha_final_pago", "Fecha Final Pago", 110),
    ("num_dias_pagados", "Días pagados", 90),
    ("periodicidad_pago", "Periodicidad Pago", 110),
    ("total_percepciones", "Total Percepciones", 100),
    ("total_deducciones", "Total Deducciones", 100),
    ("total_otros_pagos", "Total Otros Pagos", 100),
    ("subtotal", "Subtotal", 90),
    ("descuento", "Descuento", 90),
    ("total", "Total", 90),
    ("moneda", "Moneda", 60),
    ("ruta", "Archivo XML", 180),
]

# ── Vistas de Conciliación de Pagos (estilo Mi Admin XML) ────────────────────

VISTAS_PAGOS = [
    ("conciliacion", "Conciliación"),
    ("facturas_ppd", "Facturas PPD"),
    ("facturas_p", "Facturas P"),
    ("pagos", "Pagos"),
    ("doctos", "Doctos relacionados"),
]

_COLUMNAS_FACTURAS_PPD = [
    ("cliente", "Cliente", 120),
    ("estatus", "Estado SAT", 100),
    ("es_cancelable", "Cancelable", 110),
    ("estatus_cancelacion", "Estado de cancelación", 140),
    ("uuid", "UUID", 240),
    ("serie", "Serie", 60),
    ("folio", "Folio", 70),
    ("fecha", "Fecha de emisión", 140),
    ("fecha_timbrado", "Fecha de timbrado", 140),
    ("emisor_rfc", "RFC Emisor", 110),
    ("emisor_nombre", "Nombre Emisor", 180),
    ("receptor_rfc", "RFC Receptor", 110),
    ("receptor_nombre", "Nombre Receptor", 180),
    ("moneda", "Moneda", 60),
    ("total", "Total", 100),
    ("pagado", "Pagado", 100),
    ("saldo_pendiente", "Saldo Pendiente", 110),
    ("estado_cobranza", "Estatus de Pago", 150),
    ("ruta", "Archivo XML", 200),
]

_COLUMNAS_FACTURAS_P = [
    ("cliente", "Cliente", 120),
    ("estatus", "Estado SAT", 100),
    ("es_cancelable", "Cancelable", 110),
    ("estatus_cancelacion", "Estado de cancelación", 140),
    ("uuid", "UUID", 240),
    ("serie", "Serie", 60),
    ("folio", "Folio", 70),
    ("fecha", "Fecha de emisión", 140),
    ("fecha_timbrado", "Fecha de timbrado", 140),
    ("emisor_rfc", "RFC Emisor", 110),
    ("emisor_nombre", "Nombre Emisor", 180),
    ("receptor_rfc", "RFC Receptor", 110),
    ("receptor_nombre", "Nombre Receptor", 180),
    ("moneda", "Moneda", 60),
    ("total", "Total", 100),
    ("num_pagos", "Núm. Pagos", 90),
    ("monto_pagos", "Monto Pagado", 110),
    ("ruta", "Archivo XML", 200),
]

_COLUMNAS_PAGOS_LISTA = [
    ("cliente", "Cliente", 120),
    ("uuid_rep", "UUID REP", 240),
    ("serie_rep", "Serie REP", 60),
    ("folio_rep", "Folio REP", 70),
    ("estatus_rep", "Estado SAT REP", 100),
    ("fecha_pago", "Fecha Pago", 130),
    ("forma_pago", "Forma Pago", 140),
    ("moneda", "Moneda", 70),
    ("monto", "Monto", 100),
    ("num_operacion", "Núm. Operación", 110),
    ("cta_origen", "Cuenta Origen", 130),
    ("cta_destino", "Cuenta Destino", 130),
    ("rfc_cta_origen", "RFC Cta Origen", 120),
    ("num_doctos", "Núm. Doctos", 90),
]

_COLUMNAS_DOCTOS = [
    ("cliente", "Cliente", 120),
    ("estatus_factura", "Estado SAT", 100),
    ("no_cert_emisor", "No Certificado Emisor", 140),
    ("no_cert_sat", "No Certificado SAT", 140),
    ("fecha_emision", "Fecha Emision", 140),
    ("fecha_timbrado", "Fecha Timbrado", 140),
    ("anio", "Año", 55),
    ("mes", "Mes", 50),
    ("dia", "Día", 50),
    ("serie", "Serie", 60),
    ("folio", "Folio", 70),
    ("uuid_doc", "UUID", 240),
    ("rfc_emisor", "RFC Emisor", 110),
    ("nombre_emisor", "Nombre Emisor", 180),
    ("regimen_fiscal", "Régimen fiscal", 140),
    ("fecha_pago", "Fecha Pago", 130),
    ("forma_pago", "Forma Pago", 130),
    ("monto", "Monto Pago", 90),
    ("parcialidad", "Parcialidad", 80),
    ("saldo_ant", "Saldo Anterior", 100),
    ("pagado", "Pagado", 100),
    ("saldo_insoluto", "Saldo Insoluto", 100),
    ("uuid_rep", "UUID REP", 240),
    ("serie_rep", "Serie REP", 60),
    ("folio_rep", "Folio REP", 70),
    ("ruta", "Archivo XML Factura", 200),
]




def aplicar_estilo_tabla(tabla: ttk.Treeview) -> None:
    """Comparte el estilo de todas las tablas de la aplicación."""
    th.configurar_tablas(tabla)
    tabla.tag_configure("par", background=th.FONDO_TABLA)
    tabla.tag_configure("impar", background=th.FONDO)


def auto_ajustar_columnas(tabla: ttk.Treeview, min_ancho: int = 70, max_ancho: int = 360) -> None:
    """Ajusta las columnas al texto de toda la vista, con un límite de ancho."""
    try:
        if isinstance(tabla, TablaVisor):
            font = tkfont.Font(root=tabla, font=tabla.sheet.ops.table_font)
            font_bold = tkfont.Font(root=tabla, font=tabla.sheet.ops.header_font)
        else:
            font = tkfont.Font(root=tabla, family=th.FUENTE, size=th.TAM_TABLA)
            font_bold = tkfont.Font(root=tabla, family=th.FUENTE, size=th.TAM_TABLA, weight="bold")
    except Exception:
        return

    cache = getattr(tabla, '_mediciones_texto', None)
    if cache is None:
        cache = tabla._mediciones_texto = {}
    escala = float(tabla.tk.call('tk', 'scaling'))
    firma = (tuple(sorted(font.actual().items())), escala)
    firma_bold = (tuple(sorted(font_bold.actual().items())), escala)

    def medir(fuente, texto, estilo):
        clave = (estilo, texto)
        if clave not in cache:
            if len(cache) >= 4096:
                del cache[next(iter(cache))]
            cache[clave] = fuente.measure(texto)
        return cache[clave]

    items = tabla.get_children()
    display = tabla["displaycolumns"]
    if display and "#all" not in display:
        columnas = list(display)
    else:
        columnas = list(tabla["columns"])
    anchos = {}
    for col in columnas:
        header_text = tabla.heading(col)["text"]
        w_max = medir(font_bold, str(header_text), firma_bold) + 24
        medidos = set()
        for item in items:
            if w_max >= max_ancho:
                break
            val = tabla.set(item, col)
            if val is not None and val != "":
                texto = str(val)
                if texto in medidos:
                    continue
                medidos.add(texto)
                w = max(medir(font, linea, firma) for linea in texto.split("\n")) + 24
                if w > w_max:
                    w_max = w
        ancho_final = max(min_ancho, min(w_max, max_ancho))
        anchos[col] = ancho_final
    if isinstance(tabla, TablaVisor):
        tabla.ajustar_anchos(anchos)
    else:
        for col, ancho in anchos.items():
            tabla.column(col, width=ancho, anchor="center", stretch=False)


# ── Componentes de Resumen de Totales ─────────────────────────────────────────

class PanelResumenTotales(PanelCard):
    """Panel de resumen para XML 4.0 (Totales, Vigentes, Cancelados)."""

    def __init__(self, parent: ctk.CTkFrame, al_colapsar=None) -> None:
        super().__init__(parent)
        self._filas: list[dict] = []
        self._resumenes_preparados: dict[str, dict[str, tuple[int, float, str]]] = {}
        self._colapsado = False
        self._al_colapsar = al_colapsar
        self._cambio_interno = False

        contenedor = ctk.CTkFrame(self, fg_color="transparent")
        contenedor.pack(fill="x", expand=True, padx=16, pady=10)

        header = ctk.CTkFrame(contenedor, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            header, text="Resumen de totales", text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
        ).pack(side="left")

        self._btn_totales = ctk.CTkButton(
            header, text="Ocultar ▾", width=90, height=26,
            fg_color="transparent", hover_color=th.FONDO_ENTRADA,
            text_color=th.TEXTO_SECUNDARIO, corner_radius=th.RADIO_GRUPO,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
            command=self.alternar_colapsado,
        )
        self._btn_totales.pack(side="right", padx=(8, 0))

        self.seg_modo = ctk.CTkSegmentedButton(
            header,
            values=["Totales", "Vigentes", "Cancelados"],
            command=self._al_cambiar_filtro,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
            height=26,
        )
        self.seg_modo.set("Totales")
        self.seg_modo.pack(side="right")

        self.grid_totales = ctk.CTkFrame(contenedor, fg_color="transparent")
        self.grid_totales.pack(fill="x")
        for col in range(6):
            self.grid_totales.columnconfigure(col, weight=1, uniform="totales")

        self._labels_cnt: dict[str, ctk.CTkLabel] = {}
        self._labels_monto: dict[str, ctk.CTkLabel] = {}
        self._tarjetas: list[ctk.CTkFrame] = []

        items_def = [
            ("ingresos", "Total Ingresos", th.TEXTO),
            ("egresos", "Total Egresos", th.TEXTO),
            ("traslados", "Total Traslados", th.TEXTO),
            ("ppd", "Total PPD", th.TEXTO),
            ("pue", "Total PUE", th.TEXTO),
            ("total", "Total XML", th.PRIMARIO),
        ]

        for col, (clave, titulo, color) in enumerate(items_def):
            card_item = ctk.CTkFrame(self.grid_totales, fg_color=th.FONDO_ENTRADA, corner_radius=6)
            card_item.grid(row=0, column=col, sticky="nsew", padx=3 if col > 0 else 0)
            self._tarjetas.append(card_item)

            pad = ctk.CTkFrame(card_item, fg_color="transparent")
            pad.pack(fill="both", expand=True, padx=8, pady=5)

            lbl_t = ctk.CTkLabel(
                pad, text=f"{titulo} (0)", height=18, text_color=th.TEXTO_SECUNDARIO, justify="left",
                font=(th.FUENTE, th.TAM_NOTA, "bold" if clave == "total" else "normal"), anchor="w",
            )
            lbl_t.pack(anchor="w", fill="x")
            texto_adaptable(lbl_t, pad, margen=0, minimo=48)
            self._labels_cnt[clave] = lbl_t

            lbl_m = ctk.CTkLabel(
                pad, text="$0.00", height=22, text_color=color,
                font=(th.FUENTE, th.TAM_BODY, "bold"), anchor="e",
            )
            lbl_m.pack(side="bottom", anchor="w", pady=(2, 0))
            self._labels_monto[clave] = lbl_m

    @property
    def colapsado(self) -> bool:
        return self._colapsado

    def alternar_colapsado(self) -> None:
        self.fijar_colapsado(not self._colapsado)

    def fijar_colapsado(self, colapsado: bool) -> None:
        colapsado = bool(colapsado)
        if colapsado == self._colapsado:
            return
        self._colapsado = colapsado
        try:
            if colapsado:
                self.grid_totales.pack_forget()
                self._btn_totales.configure(text="Mostrar ▸")
            else:
                self.grid_totales.pack(fill="x")
                self._btn_totales.configure(text="Ocultar ▾")
        except Exception:
            pass
        if not self._cambio_interno and callable(self._al_colapsar):
            try:
                self._al_colapsar(colapsado)
            except Exception:
                pass

    def aplicar_compacto(self, compacto: bool) -> None:
        """Refluye a 2 filas en ventana estrecha para no comprimir tarjetas."""
        try:
            for tarjeta in self._tarjetas:
                tarjeta.grid_forget()
            if compacto:
                for col in range(6):
                    self.grid_totales.columnconfigure(col, weight=0, uniform="")
                for col in range(3):
                    self.grid_totales.columnconfigure(col, weight=1, uniform="tot-c")
                for i, tarjeta in enumerate(self._tarjetas):
                    tarjeta.grid(
                        row=i // 3, column=i % 3, sticky="nsew",
                        padx=3 if (i % 3) > 0 else 0, pady=3 if i >= 3 else 0,
                    )
            else:
                for col in range(6):
                    self.grid_totales.columnconfigure(col, weight=1, uniform="totales")
                for i, tarjeta in enumerate(self._tarjetas):
                    tarjeta.grid(row=0, column=i, sticky="nsew", padx=3 if i > 0 else 0)
        except Exception:
            pass

    def actualizar(self, filas: list) -> None:
        self._filas = [dict(f) if not isinstance(f, dict) else f for f in filas]
        modos = ("Totales", "Vigentes", "Cancelados")
        self._resumenes_preparados = {modo: self.preparar(self._filas, modo) for modo in modos}
        self.presentar(self._resumenes_preparados.get(self.seg_modo.get(), self._resumenes_preparados["Totales"]))

    def _al_cambiar_filtro(self, modo: str) -> None:
        datos = self._resumenes_preparados.get(modo)
        if datos is None:
            datos = self.preparar(self._filas, modo)
        self.presentar(datos)

    def preparar(self, filas: list, modo: str) -> dict[str, tuple[int, float, str]]:
        """Calcula los totales en datos simples, sin consultar widgets."""
        if modo == "Vigentes":
            filas_f = [f for f in filas if f.get("estatus") == "Vigente"]
        elif modo == "Cancelados":
            filas_f = [f for f in filas if f.get("estatus") == "Cancelado"]
        else:
            filas_f = filas

        c_ing, m_ing = 0, 0.0
        c_egr, m_egr = 0, 0.0
        c_tra, m_tra = 0, 0.0
        c_ppd, m_ppd = 0, 0.0
        c_pue, m_pue = 0, 0.0
        c_tot, m_tot = 0, 0.0

        for r in filas_f:
            t = r.get("tipo_comprobante")
            m = r.get("metodo_pago")
            tot_val = float(r.get("total")) if r.get("total") not in (None, "") else 0.0

            c_tot += 1
            m_tot += tot_val

            if t == "I":
                c_ing += 1; m_ing += tot_val
            elif t == "E":
                c_egr += 1; m_egr += tot_val
            elif t == "T":
                c_tra += 1; m_tra += tot_val

            if m == "PPD":
                c_ppd += 1; m_ppd += tot_val
            elif m == "PUE":
                c_pue += 1; m_pue += tot_val

        datos = {
            "ingresos": (c_ing, m_ing, "Total Ingresos"),
            "egresos": (c_egr, m_egr, "Total Egresos"),
            "traslados": (c_tra, m_tra, "Total Traslados"),
            "ppd": (c_ppd, m_ppd, "Total PPD"),
            "pue": (c_pue, m_pue, "Total PUE"),
            "total": (c_tot, m_tot, "Total XML"),
        }

        return datos

    def presentar(self, datos: dict[str, tuple[int, float, str]]) -> None:
        for clave, (cnt, monto, tit) in datos.items():
            self._labels_cnt[clave].configure(text=f"{tit} ({cnt})")
            self._labels_monto[clave].configure(text=f"${monto:,.2f}")


class PanelResumenPagos(PanelCard):
    """Panel de resumen para Conciliación de Pagos (PPD, P, Pagos, Doctos, Tot/Parcialmente pagadas)."""

    def __init__(self, parent: ctk.CTkFrame, al_colapsar=None) -> None:
        super().__init__(parent)
        self._colapsado = False
        self._al_colapsar = al_colapsar
        self._cambio_interno = False
        contenedor = ctk.CTkFrame(self, fg_color="transparent")
        contenedor.pack(fill="x", expand=True, padx=16, pady=10)

        header = ctk.CTkFrame(contenedor, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            header, text="Resumen de conciliación de pagos", text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
        ).pack(side="left")

        self._btn_totales = ctk.CTkButton(
            header, text="Ocultar ▾", width=90, height=26,
            fg_color="transparent", hover_color=th.FONDO_ENTRADA,
            text_color=th.TEXTO_SECUNDARIO, corner_radius=th.RADIO_GRUPO,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
            command=self.alternar_colapsado,
        )
        self._btn_totales.pack(side="right")

        self.grid_pagos = ctk.CTkFrame(contenedor, fg_color="transparent")
        self.grid_pagos.pack(fill="x")
        for col in range(7):
            self.grid_pagos.columnconfigure(col, weight=1, uniform="pagos")

        self._labels_cnt: dict[str, ctk.CTkLabel] = {}
        self._labels_monto: dict[str, ctk.CTkLabel] = {}
        self._tarjetas: list[ctk.CTkFrame] = []

        items_def = [
            ("fact_ppd", "Facturas PPD", th.TEXTO),
            ("fact_p", "Facturas P", th.TEXTO),
            ("pagos", "Pagos", th.PRIMARIO),
            ("doctos", "Doctos Relacionados", th.TEXTO),
            ("no_pagadas", "No pagadas", th.TEXTO),
            ("tot_pagadas", "Totalmente pagadas", th.TEXTO),
            ("parc_pagadas", "Parcialmente pagadas", th.TEXTO),
        ]

        for col, (clave, titulo, color) in enumerate(items_def):
            card_item = ctk.CTkFrame(self.grid_pagos, fg_color=th.FONDO_ENTRADA, corner_radius=6)
            card_item.grid(row=0, column=col, sticky="nsew", padx=3 if col > 0 else 0)
            self._tarjetas.append(card_item)

            pad = ctk.CTkFrame(card_item, fg_color="transparent")
            pad.pack(fill="both", expand=True, padx=4, pady=5)

            lbl_t = ctk.CTkLabel(
                pad, text=f"{titulo} (0)", height=18, text_color=th.TEXTO_SECUNDARIO, justify="left",
                font=(th.FUENTE, th.TAM_NOTA), anchor="w",
            )
            lbl_t.pack(anchor="w", fill="x")
            texto_adaptable(lbl_t, pad, margen=0, minimo=48)
            self._labels_cnt[clave] = lbl_t

            lbl_m = ctk.CTkLabel(
                pad, text="$0.00", height=22, text_color=color,
                font=(th.FUENTE, th.TAM_NOTA, "bold"), anchor="e",
            )
            lbl_m.pack(side="bottom", anchor="w", pady=(2, 0))
            self._labels_monto[clave] = lbl_m

    @property
    def colapsado(self) -> bool:
        return self._colapsado

    def alternar_colapsado(self) -> None:
        self.fijar_colapsado(not self._colapsado)

    def fijar_colapsado(self, colapsado: bool) -> None:
        colapsado = bool(colapsado)
        if colapsado == self._colapsado:
            return
        self._colapsado = colapsado
        try:
            if colapsado:
                self.grid_pagos.pack_forget()
                self._btn_totales.configure(text="Mostrar ▸")
            else:
                self.grid_pagos.pack(fill="x")
                self._btn_totales.configure(text="Ocultar ▾")
        except Exception:
            pass
        if not self._cambio_interno and callable(self._al_colapsar):
            try:
                self._al_colapsar(colapsado)
            except Exception:
                pass

    def aplicar_compacto(self, compacto: bool) -> None:
        """Refluye a 2 filas en ventana estrecha para no comprimir tarjetas."""
        try:
            for tarjeta in self._tarjetas:
                tarjeta.grid_forget()
            if compacto:
                for col in range(7):
                    self.grid_pagos.columnconfigure(col, weight=0, uniform="")
                for col in range(4):
                    self.grid_pagos.columnconfigure(col, weight=1, uniform="pag-c")
                for i, tarjeta in enumerate(self._tarjetas):
                    tarjeta.grid(
                        row=i // 4, column=i % 4, sticky="nsew",
                        padx=3 if (i % 4) > 0 else 0, pady=3 if i >= 4 else 0,
                    )
            else:
                for col in range(7):
                    self.grid_pagos.columnconfigure(col, weight=1, uniform="pagos")
                for i, tarjeta in enumerate(self._tarjetas):
                    tarjeta.grid(row=0, column=i, sticky="nsew", padx=3 if i > 0 else 0)
        except Exception:
            pass

    def preparar(self, catalogo: Catalogo, cliente: str | None, *, seleccion_boveda: bool = False,
                 desde_pago: str | None = None, hasta_pago: str | None = None) -> dict[str, tuple[int, float, str]]:
        """Consulta y calcula el resumen sin tocar widgets de Tk."""
        rango = {k: v for k, v in dict(desde_pago=desde_pago, hasta_pago=hasta_pago).items() if v is not None}
        comprobantes = list(catalogo.consulta(cliente=cliente, seleccion_boveda=seleccion_boveda, **rango))
        pagos = list(catalogo.consultar_pagos(cliente=cliente, seleccion_boveda=seleccion_boveda, **rango))
        doctos_por_pago = catalogo.consultar_doctos_agrupados(cliente=cliente, seleccion_boveda=seleccion_boveda, **rango)
        doctos = [doc for p in pagos for doc in doctos_por_pago.get(p["id"], ())]

        ppd = [c for c in comprobantes if c["metodo_pago"] == "PPD" and c["tipo_comprobante"] in ("I", "E")]
        ppd_cnt = len(ppd)
        ppd_tot = sum(float(c["total"]) for c in ppd if c["total"])

        fact_p = [c for c in comprobantes if c["tipo_comprobante"] == "P"]
        fact_p_cnt = len(fact_p)
        fact_p_tot = sum(float(c["total"]) for c in fact_p if c["total"])

        pagos_cnt = len(pagos)
        pagos_tot = sum(float(p["monto"]) for p in pagos if p["monto"])

        doctos_cnt = len(doctos)
        doctos_tot = sum(float(d["imp_pagado"]) for d in doctos if d["imp_pagado"])

        doctos_by_doc = {}
        for d in doctos:
            u = d["uuid_doc"]
            if u not in doctos_by_doc:
                doctos_by_doc[u] = []
            doctos_by_doc[u].append(d)

        tot_pagadas_cnt, tot_pagadas_m = 0, 0.0
        parc_pagadas_cnt, parc_pagadas_m = 0, 0.0
        no_pagadas_cnt, no_pagadas_m = 0, 0.0

        for f in ppd:
            uuid = f["uuid"]
            tot_f = float(f["total"]) if f["total"] else 0.0
            if uuid not in doctos_by_doc:
                no_pagadas_cnt += 1
                no_pagadas_m += tot_f
            else:
                docs_f = doctos_by_doc[uuid]
                ult_doc = max(docs_f, key=lambda x: x["num_parcialidad"] or 0)
                insoluto = float(ult_doc["imp_saldo_insoluto"]) if ult_doc["imp_saldo_insoluto"] else 0.0
                if insoluto <= 0.01:
                    tot_pagadas_cnt += 1
                    tot_pagadas_m += tot_f
                else:
                    parc_pagadas_cnt += 1
                    parc_pagadas_m += tot_f

        datos = {
            "fact_ppd": (ppd_cnt, ppd_tot, "Facturas PPD"),
            "fact_p": (fact_p_cnt, fact_p_tot, "Facturas P"),
            "pagos": (pagos_cnt, pagos_tot, "Pagos"),
            "doctos": (doctos_cnt, doctos_tot, "Doctos Relacionados"),
            "no_pagadas": (no_pagadas_cnt, no_pagadas_m, "No pagadas"),
            "tot_pagadas": (tot_pagadas_cnt, tot_pagadas_m, "Totalmente pagadas"),
            "parc_pagadas": (parc_pagadas_cnt, parc_pagadas_m, "Parcialmente pagadas"),
        }

        return datos

    def presentar(self, datos: dict[str, tuple[int, float, str]]) -> None:
        for clave, (cnt, monto, tit) in datos.items():
            self._labels_cnt[clave].configure(text=f"{tit} ({cnt})")
            self._labels_monto[clave].configure(text=f"${monto:,.2f}")

    def actualizar(self, catalogo: Catalogo, cliente: str | None) -> None:
        self.presentar(self.preparar(catalogo, cliente))


# ── Pantalla Principal de Administración ─────────────────────────────────────


class PantallaAdministracion(ctk.CTkFrame):
    def __init__(self, parent: ctk.CTkFrame, app, modo: str) -> None:
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.modo = modo
        self._tabla_ampliada = False
        self._restaurar_sidebar = False
        self._cliente_cargado: str | None = None
        self._carpeta_cargada: Path | None = None
        self._vista = "conciliacion"
        self._tabla_cola: queue.Queue = queue.Queue()
        self._tabla_version = 0
        self._tabla_poll_after = None
        self._tabla_trabajos = 0
        self._lote_presentacion: dict | None = None
        self._tabla_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"conxml-{modo}")
        self._tabla_futuro = None
        self._tabla_cancelado = threading.Event()
        self._pagina_actual = None
        self._pagina_version = None
        self._cache_consultas = {}
        self._gestores: dict[str, GestorColumnas] = {}
        self._orden_columna: str | None = None
        self._orden_desc = False

        contenedor = ctk.CTkFrame(self, fg_color="transparent")
        contenedor.pack(fill="both", expand=True, padx=16, pady=16)
        contenedor.columnconfigure(1, weight=1)
        # La tabla siempre conserva al menos 150px de altura en modo compacto.
        contenedor.rowconfigure(4, weight=1, minsize=150)
        self._contenedor = contenedor
        self._padx_normal, self._pady_normal = 16, 16
        self._padx_compacto, self._pady_compacto = 8, 8
        self._ancho_compacto = False
        self._alto_compacto = False
        self._totales_colapsado_auto = False

        if modo == MODO_CFDI40:
            titulo = "Comprobantes XML 4.0"
            subtitulo = (
                "Ingresos, egresos y traslados de la selección cargada desde la Bóveda. Consulta, valida y exporta tus comprobantes."
            )
        elif modo == MODO_PAGOS:
            titulo = "Conciliación de pagos"
            subtitulo = (
                "Consulta los complementos de pago (REP) seleccionados desde la Bóveda, "
                "elige Fecha de pago y define un rango para buscar en todo el catálogo del cliente."
            )
        else:
            titulo = "Recibos de Nómina"
            subtitulo = (
                "Previsualiza y exporta los recibos de la selección cargada desde la Bóveda, "
                "con detalle de percepciones, deducciones y periodos."
            )
        self._encabezado = Encabezado(contenedor, titulo, subtitulo)
        self._encabezado.grid(row=0, column=0, columnspan=3, sticky="ew")

        # La carga de archivos se realiza únicamente desde la Bóveda.
        self._carpeta = tk.StringVar()

        # Panel de Resumen de Totales según el modo (colapsable, con control visible).
        if modo == MODO_PAGOS:
            self._totales_panel = PanelResumenPagos(contenedor, al_colapsar=self._al_colapsar_totales)
        else:
            self._totales_panel = PanelResumenTotales(contenedor, al_colapsar=self._al_colapsar_totales)
        self._totales_panel.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(12, 0))

        # Búsqueda y herramientas en una barra que refluye según el ancho.
        # Los filtros se aplican automáticamente al escribir.
        barra_tabla = PanelCard(contenedor)
        barra_tabla.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self._barra_tabla = barra_tabla
        barra_tabla.columnconfigure(0, weight=1)
        marco_acciones = BarraAdaptable(barra_tabla)
        marco_acciones.grid(row=1, column=0, sticky="ew", padx=12, pady=(6, 8))
        self._marco_acciones = marco_acciones
        busqueda = ctk.CTkFrame(barra_tabla, fg_color="transparent")
        busqueda.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
        busqueda.columnconfigure(1, weight=1)
        selector_busqueda = ctk.CTkFrame(busqueda, fg_color="transparent")
        selector_busqueda.grid(row=0, column=0, sticky="w")
        self._filtros = {}
        self._filtro_after = None
        self._criterio_busqueda = tk.StringVar(value="UUID")
        ctk.CTkLabel(
            selector_busqueda, text="Buscar por", text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_BODY, "bold"), anchor="w",
        ).grid(row=0, column=0, padx=(0, 10), sticky="w")
        fecha_label = "Fecha de pago" if self.modo == MODO_PAGOS else "Fecha"
        self._combo_busqueda = ctk.CTkComboBox(
            selector_busqueda, variable=self._criterio_busqueda,
            values=["UUID", "RFC", "Serie", "Folio", fecha_label, "Monto"],
            command=self._cambiar_criterio_busqueda, width=150, height=30,
        )
        self._combo_busqueda.grid(row=0, column=1, sticky="w")
        campos = ctk.CTkFrame(busqueda, fg_color="transparent")
        self._campos_busqueda = campos
        campos.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        campos.columnconfigure(0, weight=1)

        definicion_filtros = (
            ("uuid", "UUID", 180),
            ("rfc", "RFC", 180),
            ("serie", "Serie", 150),
            ("folio", "Folio", 150),
        )
        self._campos_por_criterio = {}
        for clave, texto, ancho in definicion_filtros:
            entrada = ctk.CTkEntry(campos, width=ancho, placeholder_text=texto)
            entrada.grid(row=0, column=0, sticky="ew")
            entrada.bind("<KeyRelease>", lambda _event: self._programar_carga_filtrada())
            entrada.bind("<Return>", lambda _event: self._cargar_tabla())
            self._filtros[clave] = entrada
            criterio = {"uuid": "UUID", "rfc": "RFC", "serie": "Serie", "folio": "Folio"}[clave]
            self._campos_por_criterio[criterio] = entrada

        self._campo_rango_fecha = ctk.CTkFrame(campos, fg_color="transparent")
        self._campo_rango_fecha.columnconfigure(0, weight=1, uniform="rango_fecha")
        self._campo_rango_fecha.columnconfigure(1, weight=0)
        self._fecha = SelectorFecha(self._campo_rango_fecha, self._programar_carga_filtrada)
        self._fecha._entrada.configure(placeholder_text="Desde · DD/MM/AA")
        self._fecha.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        ctk.CTkLabel(
            self._campo_rango_fecha, text="a", text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA),
        ).grid(row=0, column=1, padx=(0, 8))
        self._fecha_hasta = SelectorFecha(self._campo_rango_fecha, self._programar_carga_filtrada)
        self._fecha_hasta._entrada.configure(placeholder_text="Hasta · DD/MM/AA")
        self._fecha_hasta.grid(row=0, column=2, sticky="ew")
        self._campo_rango_fecha.columnconfigure(2, weight=1, uniform="rango_fecha")
        self._monto = ctk.CTkEntry(campos, width=150, placeholder_text="Monto")
        self._monto.grid(row=0, column=0, sticky="ew")
        self._monto.bind("<KeyRelease>", lambda _event: self._programar_carga_filtrada())
        self._monto.bind("<Return>", lambda _event: self._cargar_tabla())
        self._campos_por_criterio[fecha_label] = self._campo_rango_fecha
        self._campos_por_criterio["Monto"] = self._monto
        self._cambiar_criterio_busqueda("UUID", programar=False)

        self._lbl_resultados = ctk.CTkLabel(
            busqueda, text="0 registros", text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA),
        )

        self._etiquetas_boveda = ctk.CTkFrame(busqueda, fg_color="transparent", width=1, height=1)
        self._etiquetas_boveda.grid(row=0, column=2, padx=(12, 0), sticky="w")
        self._periodos_boveda = ()
        self._filas_boveda = []
        self._lbl_resultados.grid(row=0, column=3, sticky="e", padx=(8, 0))
        self._seg_vista = None
        self._combo_vista = None
        self._barra_vistas = None
        if modo == MODO_PAGOS:
            # Separar el selector evita que las opciones se recorten cuando
            # conviven con la búsqueda y el zoom del sistema operativo.
            self._barra_vistas = ctk.CTkFrame(contenedor, fg_color="transparent")
            self._barra_vistas.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
            self._lbl_vista = ctk.CTkLabel(
                self._barra_vistas, text="Vista:", text_color=th.TEXTO,
                font=(th.FUENTE, th.TAM_BODY, "bold"),
            )
            self._lbl_vista.pack(side="left")
            self._seg_vista = ctk.CTkSegmentedButton(
                self._barra_vistas,
                values=[titulo for _clave, titulo in VISTAS_PAGOS],
                command=self._cambiar_vista,
                font=(th.FUENTE, th.TAM_TABLA),
                height=30,
            )
            self._seg_vista.set("Conciliación")
            self._seg_vista.pack(side="left", padx=(8, 0))
            self._combo_vista = ctk.CTkComboBox(
                self._barra_vistas,
                values=[titulo for _clave, titulo in VISTAS_PAGOS],
                command=self._cambiar_vista,
                font=(th.FUENTE, th.TAM_BODY),
                width=210,
            )
            self._combo_vista.set("Conciliación")

        marco_tabla = PanelCard(contenedor)
        marco_tabla.grid(
            row=4,
            column=0, columnspan=3, sticky="nsew", pady=(8, 0),
        )
        marco_tabla.rowconfigure(0, weight=1)
        marco_tabla.columnconfigure(0, weight=1)
        self._marco_tabla = marco_tabla

        cols_ini = self._columnas_actuales()
        self._tabla = TablaVisor(marco_tabla, columns=[c[0] for c in cols_ini])
        self._tabla.paginar_desde(lambda pagina: self._cargar_tabla(pagina, solo_pagina=True))
        self._configurar_columnas(cols_ini)
        self._gestor().aplicar()
        self._tabla.grid(row=0, column=0, sticky="nsew")
        self._tabla.bind('<Double-1>', self._doble_clic_pdf)
        self._tabla.sheet.popup_menu_add_command('Abrir PDF', self._vista_previa_pdf,
                                                 header_menu=False, index_menu=False, empty_space_menu=False)
        self._tabla.sheet.popup_menu_add_command('PDF de selección (ZIP)', self._pdf_seleccion,
                                                 header_menu=False, index_menu=False, empty_space_menu=False)
        self._scroll_y = self._tabla.sheet.yscroll
        self._scroll_x = self._tabla.sheet.xscroll

        # Acciones de validación, exportación y presentación de la tabla.
        self._btn_boveda = BotonSecundario(
            marco_acciones, "Elegir XML en Bóveda", lambda: self.app.navegar("boveda"),
            image=icono("boveda", th.TEXTO, 16),
        )
        marco_acciones.agregar(self._btn_boveda)
        self._btn_cotejo = BotonSecundario(marco_acciones, "Conciliación SAT", lambda: self.app.navegar("cotejo"))
        marco_acciones.agregar(self._btn_cotejo)
        self._btn_validar = BotonIcono(
            marco_acciones, "Validar estatus", self._validar, image=icono_tabla("validar"),
        )
        marco_acciones.agregar(self._btn_validar)

        self._force = tk.BooleanVar(value=False)
        self._chk_force = ctk.CTkCheckBox(
            marco_acciones,
            text="Incluir ya validados",
            variable=self._force,
            fg_color=th.PRIMARIO,
            hover_color=th.PRIMARIO_HOVER,
            border_color=th.BORDE_CASILLA,
            text_color=th.TEXTO,
            corner_radius=4,
            font=(th.FUENTE, th.TAM_BODY),
        )
        marco_acciones.agregar(self._chk_force)

        self._btn_exportar = BotonIcono(
            marco_acciones, "Exportar Excel", self._exportar,
            image=icono_tabla("excel"),
        )
        marco_acciones.agregar(self._btn_exportar)

        self.botones = [self._btn_validar, self._btn_exportar]

        for texto, comando in [('PDF selección (ZIP)', self._pdf_seleccion), ('PDF vista (ZIP)', self._pdf_vista)]:
            boton = BotonSecundario(marco_acciones, texto, comando)
            marco_acciones.agregar(boton)
            self.botones.append(boton)

        self._btn_columnas = BotonIcono(
            marco_acciones, "Columnas visibles", self._abrir_columnas,
            image=icono_tabla("columnas"),
        )
        marco_acciones.agregar(self._btn_columnas)

        self._btn_ampliar = BotonIcono(
            marco_acciones, "Ampliar tabla", self._alternar_tabla_ampliada,
            image=icono("ampliar", th.TEXTO),
        )
        self._btn_ampliar.configure(text="Ampliar", width=86)
        marco_acciones.agregar(self._btn_ampliar)

        # Resumen de operaciones
        self._resumen = ResumenOperacion(contenedor)
        self._resumen.grid(
            row=7,
            column=0, columnspan=3, sticky="ew", pady=(16, 0),
        )

        # Progreso
        self._progreso = ctk.CTkProgressBar(
            contenedor, mode="determinate",
            fg_color=th.FONDO_ENTRADA,
            progress_color=th.PRIMARIO,
            corner_radius=4,
            height=6,
        )
        self._progreso.grid(
            row=8,
            column=0, columnspan=3, sticky="ew", pady=(8, 0),
        )
        self._progreso.set(0)
        self._lbl_progreso = ctk.CTkLabel(
            contenedor, text="", text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA),
        )
        self._lbl_progreso.grid(
            row=9,
            column=0, columnspan=3, sticky="w", pady=(2, 0),
        )

        # Sin espacio reservado: el resumen y el progreso aparecen solo al operar
        self._detalles_usados = False
        self._aplicar_detalles(self.app.detalles_visibles)
        sesion = estado_local.cargar().get('sesion', {}).get('pantallas', {}).get(self.modo, {})
        filtros_sesion = sesion.get("filtros", {})
        criterio = sesion.get("buscar_por")
        if criterio not in self._campos_por_criterio:
            criterio = next((
                nombre for nombre, clave in (
                    ("UUID", "uuid"), ("RFC", "rfc"), ("Serie", "serie"),
                    ("Folio", "folio"), (fecha_label, "fecha"), ("Monto", "monto"),
                ) if filtros_sesion.get(clave)
            ), "UUID")
        self._criterio_busqueda.set(criterio)
        for clave, valor in filtros_sesion.items():
            if clave in self._filtros and isinstance(valor, str) and valor:
                self._filtros[clave].insert(0, valor)
        campos_sesion = {
            "fecha": self._fecha,
            "fecha_hasta": self._fecha_hasta,
            "monto": self._monto,
        }
        for clave, entrada in campos_sesion.items():
            valor = filtros_sesion.get(clave, "")
            if isinstance(valor, str) and valor:
                if clave in {"fecha", "fecha_hasta"}:
                    entrada.set(valor)
                else:
                    entrada.insert(0, valor)
        self._cambiar_criterio_busqueda(criterio, programar=False)
        self._carpeta.set(sesion.get('carpeta', ''))
        vista = sesion.get('vista')
        if self.modo == MODO_PAGOS and vista in dict(VISTAS_PAGOS):
            self._cambiar_vista(dict(VISTAS_PAGOS)[vista])

    def _cambiar_criterio_busqueda(self, criterio: str, *, programar: bool = True) -> None:
        if criterio not in self._campos_por_criterio:
            criterio = "UUID"
        for campo in self._campos_por_criterio.values():
            campo.grid_remove()
        self._campos_por_criterio[criterio].grid(row=0, column=0, sticky="ew")
        self._criterio_busqueda.set(criterio)
        if programar:
            self._programar_carga_filtrada()

    def al_alternar_detalles(self, visible: bool) -> None:
        self._aplicar_detalles(visible)

    def _aplicar_detalles(self, visible: bool) -> None:
        if visible and self._detalles_usados:
            if self._tabla_ampliada:
                self._resumen.grid_remove()
            else:
                self._resumen.grid()
            self._progreso.grid()
            self._lbl_progreso.grid()
        else:
            self._resumen.grid_remove()
            self._progreso.grid_remove()
            self._lbl_progreso.grid_remove()

    def _mostrar_detalles_operacion(self) -> None:
        self._detalles_usados = True
        # En poca altura no reabrir los detalles involuntariamente:
        # respetar el control de detalles para que la tabla conserve altura.
        try:
            baja = bool(getattr(self.app, "_alto_compacto", False))
        except Exception:
            baja = False
        if baja:
            self._aplicar_detalles(self.app.detalles_visibles)
            return
        self.app.mostrar_detalles(True)
        self._aplicar_detalles(True)

    # ── Interfaz adaptable ──────────────────────────────────────────────

    @property
    def totales_colapsados(self) -> bool:
        try:
            return bool(self._totales_panel.colapsado)
        except Exception:
            return False

    def _al_colapsar_totales(self, colapsado: bool) -> None:
        # El usuario toggló manualmente: toma el control y cancela el auto.
        self._totales_colapsado_auto = False

    def fijar_totales_colapsados(self, colapsado: bool, auto: bool = False) -> None:
        colapsado = bool(colapsado)
        try:
            self._totales_panel._cambio_interno = bool(auto)
            self._totales_panel.fijar_colapsado(colapsado)
        finally:
            try:
                self._totales_panel._cambio_interno = False
            except Exception:
                pass
        if auto:
            self._totales_colapsado_auto = colapsado
        else:
            self._totales_colapsado_auto = False

    def aplicar_modo_compacto(self, ancho_compacto: bool, alto_compacto: bool) -> None:
        """Ajusta márgenes, selector REP y totales sin tocar filas/selección."""
        ancho_compacto = bool(ancho_compacto)
        alto_compacto = bool(alto_compacto)
        if (ancho_compacto, alto_compacto) == (self._ancho_compacto, self._alto_compacto):
            return
        anterior_alto = self._alto_compacto
        self._ancho_compacto = ancho_compacto
        self._alto_compacto = alto_compacto
        self._marco_acciones.grid_configure(pady=(6 if alto_compacto else 8, 6))
        if self.modo == MODO_PAGOS:
            self._barra_tabla.grid_configure(pady=(6 if alto_compacto else 12, 0))
        # Márgenes compactos para dar aire a la tabla en laptops.
        try:
            if ancho_compacto or alto_compacto or self._tabla_ampliada:
                self._contenedor.pack_configure(padx=self._padx_compacto, pady=self._pady_compacto)
            else:
                self._contenedor.pack_configure(padx=self._padx_normal, pady=self._pady_normal)
        except Exception:
            pass
        # Refluir tarjetas de totales en ventana estrecha.
        try:
            aplicar = getattr(self._totales_panel, "aplicar_compacto", None)
            if callable(aplicar):
                aplicar(ancho_compacto)
        except Exception:
            pass
        # Poca altura: colapsar totales automáticamente (restaurar al ampliar).
        try:
            if alto_compacto and not anterior_alto:
                if not self._totales_panel.colapsado:
                    self.fijar_totales_colapsados(True, auto=True)
            elif not alto_compacto:
                if self._totales_colapsado_auto and self._totales_panel.colapsado:
                    self.fijar_totales_colapsados(False, auto=True)
                    self._totales_colapsado_auto = False
        except Exception:
            pass
        # Selector REP: ComboBox en estrecha para no empujar "Columnas".
        try:
            self._aplicar_selector_vista(ancho_compacto)
        except Exception:
            pass

    def _alternar_tabla_ampliada(self) -> None:
        self._tabla_ampliada = not self._tabla_ampliada
        if self._tabla_ampliada:
            self._restaurar_sidebar = self.app.sidebar_visible
            if self._restaurar_sidebar:
                self.app.alternar_sidebar()
            for widget in (self._encabezado, self._totales_panel):
                widget.grid_remove()
            self._contenedor.pack_configure(padx=8, pady=8)
            self._btn_ampliar.configure(text="Restaurar", image=icono("restaurar", th.TEXTO))
            self._btn_ampliar.descripcion = "Restaurar tabla"
            self._tabla.focus_set()
        else:
            for widget in (self._encabezado, self._totales_panel):
                widget.grid()
            if self._restaurar_sidebar and not self.app.sidebar_visible:
                self.app.alternar_sidebar()
            self._restaurar_sidebar = False
            compacto = self._ancho_compacto or self._alto_compacto
            self._contenedor.pack_configure(padx=8 if compacto else 16, pady=8 if compacto else 16)
            self._btn_ampliar.configure(text="Ampliar", image=icono("ampliar", th.TEXTO))
            self._btn_ampliar.descripcion = "Ampliar tabla"
        self._aplicar_detalles(self.app.detalles_visibles)

    def al_ocultar(self) -> None:
        self._cancelar_busqueda()
        if self._filtro_after is not None:
            self.after_cancel(self._filtro_after)
            self._filtro_after = None
        if self._tabla_ampliada:
            self._alternar_tabla_ampliada()

    def _aplicar_selector_vista(self, ancho_compacto: bool) -> None:
        if self.modo != MODO_PAGOS or self._seg_vista is None or self._combo_vista is None:
            return
        if ancho_compacto:
            try:
                self._seg_vista.pack_forget()
            except Exception:
                pass
            try:
                if not str(self._combo_vista.winfo_manager()):
                    pass
            except Exception:
                pass
            try:
                self._combo_vista.pack(side="left", padx=(8, 0))
            except Exception:
                pass
        else:
            try:
                self._combo_vista.pack_forget()
            except Exception:
                pass
            try:
                self._seg_vista.pack(side="left", padx=(8, 0))
            except Exception:
                # Si ya estaba visible, pack lo reordena sin duplicar.
                pass
        # Sincronizar valor mostrado con la vista actual.
        titulo = dict(VISTAS_PAGOS).get(self._vista, "Conciliación")
        try:
            self._seg_vista.set(titulo)
        except Exception:
            pass
        try:
            self._combo_vista.set(titulo)
        except Exception:
            pass

    def _columnas_actuales(self) -> list[tuple[str, str, int]]:
        if self.modo == MODO_CFDI40:
            return _COLUMNAS_CFDI40
        if self.modo == MODO_NOMINA:
            return _COLUMNAS_NOMINA
        return self._columnas_vista(self._vista)

    def _columnas_vista(self, vista: str) -> list[tuple[str, str, int]]:
        return {
            "conciliacion": _COLUMNAS_PAGOS_CONCILIACION,
            "facturas_ppd": _COLUMNAS_FACTURAS_PPD,
            "facturas_p": _COLUMNAS_FACTURAS_P,
            "pagos": _COLUMNAS_PAGOS_LISTA,
            "doctos": _COLUMNAS_DOCTOS,
        }.get(vista, _COLUMNAS_PAGOS_CONCILIACION)

    def _clave_columnas(self) -> str:
        if self.modo == MODO_CFDI40:
            return "cfdi40"
        if self.modo == MODO_NOMINA:
            return "nomina"
        return f"pagos_{self._vista}"

    def _titulo_tabla(self) -> str:
        if self.modo == MODO_CFDI40:
            return "XML 4.0"
        if self.modo == MODO_NOMINA:
            return "Recibos de Nómina"
        titulo_vista = dict(VISTAS_PAGOS).get(self._vista, self._vista)
        return f"Conciliación de Pagos — {titulo_vista}"

    def _gestor(self) -> GestorColumnas:
        clave = self._clave_columnas()
        gestor = self._gestores.get(clave)
        if gestor is None:
            gestor = GestorColumnas(self._tabla, clave, self._columnas_actuales(), self._titulo_tabla())
            self._gestores[clave] = gestor
        return gestor

    def _abrir_columnas(self) -> None:
        self._gestor().abrir_dialogo(
            self, al_aplicar=lambda: auto_ajustar_columnas(self._tabla)
        )

    def _cambiar_vista(self, titulo: str) -> None:
        clave = dict((t, c) for c, t in VISTAS_PAGOS).get(titulo, "conciliacion")
        if clave == self._vista:
            # Sincronizar ambos selectores aunque no cambie la vista.
            try:
                if self._seg_vista is not None:
                    self._seg_vista.set(titulo)
            except Exception:
                pass
            try:
                if self._combo_vista is not None:
                    self._combo_vista.set(titulo)
            except Exception:
                pass
            return
        self._vista = clave
        self._configurar_columnas(self._columnas_actuales())
        self._gestor().aplicar()
        self._cargar_tabla()
        try:
            if self._seg_vista is not None:
                self._seg_vista.set(titulo)
        except Exception:
            pass
        try:
            if self._combo_vista is not None:
                self._combo_vista.set(titulo)
        except Exception:
            pass

    def _configurar_columnas(self, cols_def: list[tuple[str, str, int]]) -> None:
        if self._orden_columna not in {c[0] for c in cols_def}:
            self._orden_columna = None
            self._orden_desc = False
        self._tabla.configure(displaycolumns="#all")
        self._tabla.configure(columns=[c[0] for c in cols_def])
        for clave, texto, ancho in cols_def:
            self._tabla.heading(
                clave, text=texto,
                command=lambda c=clave: self._ordenar_columna(c),
            )
            self._tabla.column(clave, width=ancho, anchor="center", stretch=False)

    def _programar_carga_filtrada(self) -> None:
        # Cancelar al pulsar la tecla, sin esperar los 220 ms del debounce.
        self._cancelar_busqueda()
        self._lbl_resultados.configure(text="Actualizando…")
        if self._filtro_after is not None:
            try:
                self.after_cancel(self._filtro_after)
            except tk.TclError:
                pass
        self._filtro_after = self.after(220, self._cargar_tabla)

    def _capturar_filtros(self) -> dict:
        return {
            "criterio": self._criterio_busqueda.get().replace("Fecha de pago", "Fecha"),
            "campos": {clave: entrada.get().strip() for clave, entrada in self._filtros.items()},
            "desde": self._fecha.get().strip(),
            "hasta": self._fecha_hasta.get().strip(),
            "monto": self._monto.get().strip(),
        }



    def _ordenar_columna(self, clave: str) -> None:
        if self._orden_columna == clave:
            self._orden_desc = not self._orden_desc
        else:
            self._orden_columna = clave
            self._orden_desc = False
        self._actualizar_titulo_orden()
        self._cargar_tabla()

    def _actualizar_titulo_orden(self) -> None:
        for clave, texto, _ancho in self._columnas_actuales():
            indicador = " ▼" if self._orden_columna == clave and self._orden_desc else " ▲" if self._orden_columna == clave else ""
            self._tabla.heading(clave, text=f"{texto}{indicador}")


    # ── Ciclo de vida ─────────────────────────────────────────────────────────

    def al_mostrar(self) -> None:
        self._cliente_cargado = self.app.cliente_actual
        from conxml.conciliacion import aviso
        tipo = {MODO_NOMINA: "N", MODO_PAGOS: "P"}.get(self.modo)
        rev = aviso(self.app.db_path, self._cliente_cargado, tipo=tipo)
        self._btn_cotejo.configure(text=f"SAT · {rev[1]} por revisar ({rev[0]})" if rev and rev[1] else "Conciliación SAT")
        self._cargar_tabla()

    def _filtro_kwargs(self) -> dict[str, str]:
        filtros = self._capturar_filtros()
        clave = {"UUID": "uuid", "RFC": "rfc", "Serie": "serie", "Folio": "folio"}.get(filtros['criterio'])
        valor = filtros['campos'].get(clave, '')
        return {clave: valor} if clave and valor else {}

    def _hay_busqueda_activa(self) -> bool:
        criterio = self._criterio_busqueda.get()
        if criterio in ("Fecha", "Fecha de pago"):
            return bool(self._fecha.get().strip() or self._fecha_hasta.get().strip())
        if criterio == "Monto":
            return bool(self._monto.get().strip())
        return bool(self._filtro_kwargs())

    def _consulta(self, catalogo: Catalogo, **kwargs):
        """Consulta siempre el cliente activo y aplica los filtros visibles."""
        kwargs.update(self._filtro_kwargs())
        if "tipo" not in kwargs and "tipos" not in kwargs:
            kwargs["tipos"] = TIPOS_POR_MODO[self.modo]
        cliente = self._cliente_cargado
        return catalogo.consulta(cliente=cliente, seleccion_boveda=True, **kwargs, **self._rango_pago())

    def _rango_pago(self, filtros: dict | None = None) -> dict[str, str]:
        if self.modo != MODO_PAGOS:
            return {}
        if filtros is None:
            filtros = self._capturar_filtros()
        if filtros["criterio"] != "Fecha":
            return {}
        desde = SelectorFecha._parsear(filtros["desde"])
        hasta = SelectorFecha._parsear(filtros["hasta"])
        if ((filtros["desde"] and desde is None) or (filtros["hasta"] and hasta is None)
                or (desde and hasta and desde > hasta)):
            return {"desde_pago": "9999-12-31", "hasta_pago": "0001-01-01"}
        return {k: v.isoformat() for k, v in (("desde_pago", desde), ("hasta_pago", hasta)) if v is not None}


    def _aplicar_filtros(self) -> None:
        self._cargar_tabla()

    def _limpiar_filtros(self) -> None:
        for entrada in self._filtros.values():
            entrada.delete(0, "end")
        for entrada in (self._fecha, self._fecha_hasta, self._monto):
            entrada.delete(0, "end")
        self._cargar_tabla()

    def _elegir_carpeta(self) -> None:
        carpeta = filedialog.askdirectory(parent=self, title="Seleccionar carpeta con los XMLs")
        if carpeta:
            self._carpeta.set(carpeta)

    # ── Leer ──────────────────────────────────────────────────────────────────

    def _leer(self) -> None:
        texto_rutas = self._carpeta.get().strip()
        rutas = [Path(r.strip()) for r in texto_rutas.split(";") if r.strip()]
        rutas_validas = [r for r in rutas if r.is_dir()]
        if not rutas_validas:
            messagebox.showerror(
                "Carpeta inválida",
                "Elige al menos una carpeta existente con archivos XML.",
                parent=self,
            )
            return
        cliente = self.app.cliente_actual
        if not cliente:
            messagebox.showinfo("Cliente", "Selecciona un cliente antes de leer XML.", parent=self)
            return
        etiqueta = cliente
        self._cliente_cargado = cliente

        limpiar_antes = False
        pantalla_ajustes = getattr(self.app, "_pantallas", {}).get("ajustes")
        if pantalla_ajustes and hasattr(pantalla_ajustes, "limpiar_al_leer"):
            limpiar_antes = pantalla_ajustes.limpiar_al_leer.get()

        self._resumen.mostrar("Leyendo XMLs…")
        self._mostrar_detalles_operacion()
        self.app.ejecutar(
            lambda: self._run_leer(rutas_validas, etiqueta, limpiar_antes),
            lambda res: self._presentar_leer(res),
            f"Leyendo XMLs desde {len(rutas_validas)} carpeta(s)",
        )

    def _run_leer(self, carpetas: list[Path], cliente: str, limpiar_antes: bool):
        with Catalogo(self.app.db_path) as catalogo:
            return importar_carpetas(catalogo, carpetas, cliente, limpiar_antes=limpiar_antes,
                                     cliente_actual=lambda: self.app.cliente_actual, copiar_a=Config())

    def _presentar_leer(self, res) -> None:
        self._cargar_tabla()
        partes = [
            (f"Procesados: {res.procesados}", "gris"),
            (f"Insertados: {res.insertados}", "verde"),
            (f"Omitidos (ya existían): {res.omitidos}", "ambar"),
        ]
        if res.errores:
            partes.append((f"Con error: {res.errores}", "rojo"))
        self._resumen.mostrar(
            "Lectura terminada",
            tono="verde" if not res.errores else "rojo",
            detalle=" | ".join(t for t, _ in partes),
        )
        if res.detalle_errores:
            self.app.registro("Errores de lectura (primeros 10):")
            for err in res.detalle_errores[:10]:
                self.app.registro(f"  {err}")
        self.app.actualizar_resumen()

    # ── Validar ───────────────────────────────────────────────────────────────

    def _validar(self) -> None:
        cliente = self.app.cliente_actual or self._cliente_cargado
        force = self._force.get()
        uuids = self._uuids_visibles(seleccion=True)
        if not cliente or not uuids:
            messagebox.showinfo("Validar estatus", "No hay comprobantes para validar en esta vista.", parent=self)
            return
        config = ConfigLote(delay_segundos=0.3, trabajadores=3)
        alcance = "selección" if self._tabla.selection() else "vista filtrada"
        self._resumen.mostrar("Consultando estatus SAT…",
                             detalle=f"{len(uuids)} comprobantes de la {alcance}; se omiten los ya validados salvo que lo indiques.")
        self._progreso.set(0)
        self._mostrar_detalles_operacion()
        self.app.ejecutar(
            lambda progreso: self._run_validar(cliente, force, config, progreso, uuids),
            lambda res: self._presentar_validar(res),
            f"Consultando estatus SAT de {len(uuids)} comprobantes",
            con_progreso=True,
        )

    def _run_validar(self, cliente, force, config, progreso, uuids):
        with Catalogo(self.app.db_path) as catalogo:
            resultado = consultar_lote(
                catalogo, config=config, cliente=cliente, force=force, progreso=progreso, uuids=uuids
            )
            return resultado

    def _presentar_validar(self, res) -> None:
        self._cargar_tabla()
        self._lbl_progreso.configure(text=f"{res.consultados} comprobantes consultados")
        self._progreso.set(1)
        partes = [
            (f"Consultados: {res.consultados}", "gris"),
            (f"Vigentes: {res.vigentes}", "verde"),
            (f"Cancelados: {res.cancelados}", "rojo"),
            (f"No encontrados: {res.no_encontrados}", "gris"),
            (f"Fallos: {res.fallos}", "ambar"),
        ]
        self._resumen.mostrar(
            "Consulta terminada",
            tono="verde" if not res.fallos else "ambar",
            detalle=" | ".join(t for t, _ in partes),
        )
        if res.detalle:
            self.app.registro("Fallos del lote (primeros 10):")
            for fallo in res.detalle[:10]:
                self.app.registro(f"  {fallo}")
        self.app.actualizar_resumen()

    def on_progreso(self, actual: int, total: int) -> None:
        if total > 0:
            self._progreso.set(actual / total)
            self._lbl_progreso.configure(text=f"Consultando… [{actual}/{total}]")

    # ── Exportar ──────────────────────────────────────────────────────────────

    def _exportar(self) -> None:
        destino = Path(self._destino_default())
        ruta = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar Excel",
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            initialdir=Config().base / "salidas",
            initialfile=destino.name,
        )
        if not ruta:
            return
        cliente = self.app.cliente_actual or self._cliente_cargado
        filtros = self._capturar_filtros()
        self._resumen.mostrar("Generando Excel…")
        self._mostrar_detalles_operacion()
        self.app.ejecutar(
            lambda: self._run_exportar(Path(ruta), cliente, filtros=filtros),
            lambda ruta_ok: self._presentar_exportar(ruta_ok),
            f"Generando reportes ({self.modo})",
        )

    def _destino_default(self) -> str:
        hoy = datetime.now().strftime("%Y%m%d")
        nombres = {MODO_CFDI40: "listado", MODO_PAGOS: "pagos", MODO_NOMINA: "nomina"}
        nombre = nombres.get(self.modo, "reporte")
        return str(Config().base / "salidas" / f"{nombre}_{hoy}.xlsx")

    def _run_exportar(self, destino: Path, cliente, *, filtros: dict | None = None):
        with Catalogo(self.app.db_path) as catalogo:
            if self.modo == MODO_CFDI40:
                return exportar_listado(catalogo, destino, cliente=cliente, tipos=TIPOS_POR_MODO[self.modo], seleccion_boveda=True)
            if self.modo == MODO_PAGOS:
                return exportar_pagos(catalogo, destino, cliente=cliente, seleccion_boveda=True, **self._rango_pago(filtros))
            return exportar_nomina(catalogo, destino, cliente=cliente, seleccion_boveda=True)

    def _presentar_exportar(self, ruta) -> None:
        self.app.registro(f"Excel generado: {ruta}")
        self._resumen.mostrar(
            "Excel generado",
            tono="verde",
            detalle=str(ruta),
            accion=("Abrir carpeta", lambda: self._abrir_carpeta(ruta)),
        )

    def _abrir_carpeta(self, ruta) -> None:
        try:
            abrir_local(Path(ruta).parent)
        except OSError as exc:
            messagebox.showerror("No se pudo abrir la carpeta", str(exc), parent=self)

    def _doble_clic_pdf(self, event) -> None:
        if getattr(event, "widget", None) is self._tabla.sheet.CH:
            return
        if self._tabla.identify_region(event.x, event.y) not in ("cell", "tree"):
            return
        item = self._tabla.identify_row(event.y)
        if item:
            self._tabla.selection_set(item)
            self._vista_previa_pdf()

    def _menu_pdf(self, event) -> None:
        item = self._tabla.identify_row(event.y)
        if not item:
            return
        if item not in self._tabla.selection():
            self._tabla.selection_set(item)
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label='Copiar celdas', command=self._tabla.sheet.copy)
        menu.add_command(label='Abrir PDF', command=self._vista_previa_pdf)
        menu.add_command(label='PDF de selección (ZIP)', command=self._pdf_seleccion)
        menu.tk_popup(event.x_root, event.y_root)

    def _consulta_operable(self):
        pagina = self._pagina_actual
        if (pagina is None or self._pagina_version != self._tabla_version or pagina.consulta != self._consulta_visor()
                or pagina.consulta.cliente != self.app.cliente_actual):
            return None
        return pagina.consulta

    def _uuids_visibles(self, seleccion=False):
        consulta = self._consulta_operable()
        if consulta is None:
            return set()
        items = self._tabla.selection() if seleccion else ()
        if items:
            columnas = list(self._tabla['columns'])
            filas = [dict(zip(columnas, self._tabla.item(item, 'values'))) for item in items]
            return {f.get('uuid') or f.get('uuid_rep') or f.get('uuid_doc') for f in filas} - {None, ''}
        with Catalogo(self.app.db_path, solo_lectura=True) as cat:
            return LectorVisor(cat, consulta).uuids()

    def _documentos_pdf(self, todos=False, individual=False):
        consulta = self._consulta_operable()
        items = self._tabla.selection()
        if consulta is None or (not todos and not items) or (todos and not self._pagina_actual.total):
            messagebox.showinfo('PDF', 'Selecciona un comprobante en la tabla.' if not todos else 'La vista no tiene comprobantes.', parent=self)
            return []
        if individual and len(items) != 1:
            messagebox.showinfo('PDF', 'Selecciona una sola fila para abrir o guardar un PDF.', parent=self)
            return []
        uuids = None
        if not todos:
            columnas = list(self._tabla['columns'])
            filas = [dict(zip(columnas, self._tabla.item(item, 'values'))) for item in items]
            uuids = {f.get('uuid') or f.get('uuid_rep') or f.get('uuid_doc') for f in filas} - {None, ''}
        with Catalogo(self.app.db_path, solo_lectura=True) as cat:
            encontrados = LectorVisor(cat, consulta).documentos(uuids)
        if not encontrados:
            messagebox.showinfo('PDF', 'El XML de esta fila no está en el catálogo del cliente.', parent=self)
        return encontrados

    def _vista_previa_pdf(self):
        documentos = self._documentos_pdf(individual=True)
        if not documentos:
            return
        doc = documentos[0]
        import uuid
        destino = Config().base / 'cache' / 'pdf' / f'{uuid.uuid4().hex}_{nombre_pdf(doc["uuid"])}'
        self.app.ejecutar(lambda: generar_pdf(Path(doc['ruta']), destino), lambda ruta: abrir_vista_previa(self, ruta), 'Generando vista previa PDF')

    def _guardar_pdf(self):
        documentos = self._documentos_pdf(individual=True)
        if not documentos:
            return
        doc = documentos[0]
        destino = filedialog.asksaveasfilename(parent=self, title='Guardar comprobante PDF', initialfile=nombre_pdf(doc['uuid']), defaultextension='.pdf', filetypes=[('PDF', '*.pdf')])
        if destino:
            self.app.ejecutar(lambda: generar_pdf(Path(doc['ruta']), Path(destino)), self._pdf_guardado, 'Guardando PDF')

    def _pdf_guardado(self, ruta):
        self.app.registro(f'PDF guardado: {ruta}')
        self._mostrar_detalles_operacion()
        self._resumen.mostrar('PDF guardado', tono='verde', detalle=str(ruta), accion=('Abrir carpeta', lambda: abrir_local(Path(ruta).parent)))

    def _pdf_seleccion(self):
        self._pdf_lote(False)

    def _pdf_vista(self):
        self._pdf_lote(True)

    def _pdf_lote(self, todos):
        documentos = self._documentos_pdf(todos=todos)
        if not documentos:
            return
        destino = filedialog.asksaveasfilename(parent=self, title=f'Guardar {len(documentos)} PDF en ZIP', initialfile=f'pdf_{self._cliente_cargado}_{datetime.now():%Y%m%d}.zip', defaultextension='.zip', filetypes=[('ZIP de PDF', '*.zip')])
        if destino:
            self.app.ejecutar(lambda: exportar_lote([Path(d['ruta']) for d in documentos], Path(destino)), self._pdf_lote_guardado, f'Generando {len(documentos)} PDF')

    def _pdf_lote_guardado(self, resultado):
        self._pdf_guardado(resultado.ruta)
        self._resumen.mostrar(f'{resultado.generados} PDF guardados; {len(resultado.errores)} errores', tono='rojo' if resultado.errores else 'verde', detalle=str(resultado.ruta), accion=('Abrir carpeta', lambda: abrir_local(resultado.ruta.parent)))

    def estado_sesion(self):
        filtros = {k: v.get() for k, v in self._filtros.items()}
        filtros.update({
            "fecha": self._fecha.get(),
            "fecha_hasta": self._fecha_hasta.get(),
            "monto": self._monto.get(),
        })
        return {
            'filtros': filtros,
            'buscar_por': self._criterio_busqueda.get(),
            'carpeta': self._carpeta.get(),
            'vista': self._vista,
        }

    # ── Tabla ─────────────────────────────────────────────────────────────────

    def _consulta_visor(self):
        return ConsultaVisor.capturar(
            self._cliente_cargado, self.modo, self._vista, self._capturar_filtros(),
            self._orden_columna, self._orden_desc,
        )

    def _cancelar_busqueda(self):
        self._tabla_version += 1
        self._tabla_cancelado.set()
        if self._tabla_futuro is not None:
            self._tabla_futuro.cancel()

    def destroy(self):
        self._cancelar_busqueda()
        for atributo in ('_tabla_poll_after', '_filtro_after'):
            pendiente = getattr(self, atributo, None)
            if pendiente is not None:
                try:
                    self.after_cancel(pendiente)
                except tk.TclError:
                    pass
                setattr(self, atributo, None)
        self._tabla_executor.shutdown(wait=False, cancel_futures=True)
        self._tabla_futuro = None
        super().destroy()

    def _cargar_tabla(self, pagina=None, *, solo_pagina=False) -> None:
        if self._filtro_after is not None:
            try:
                self.after_cancel(self._filtro_after)
            except tk.TclError:
                pass
            self._filtro_after = None
        self._cancelar_busqueda()
        token = self._tabla_version
        consulta = self._consulta_visor()
        if pagina is None:
            pagina = self._pagina_actual.pagina if self._pagina_actual and self._pagina_actual.consulta == consulta else 0
        self._tabla.esperar_pagina(pagina)
        anterior = self._pagina_actual if solo_pagina else None
        if anterior is not None and anterior.consulta != consulta:
            anterior = None
        cancelado = self._tabla_cancelado = threading.Event()
        db_path = self.app.db_path
        cola = self._tabla_cola
        cache = self._cache_consultas
        self._lbl_resultados.configure(text="Actualizando…")
        self._tabla_trabajos += 1
        self._iniciar_poll_tabla()

        def leer():
            if cancelado.is_set():
                raise ConsultaCancelada()
            with Catalogo(db_path, solo_lectura=True, cancelado=cancelado) as catalogo:
                catalogo.conn.execute('BEGIN')
                return LectorVisor(catalogo, consulta, cancelado, cache=cache).pagina(pagina, anterior=anterior)

        def terminar(futuro):
            try:
                resultado = futuro.result()
                tipo = 'cancelado' if cancelado.is_set() else 'listo'
            except (ConsultaCancelada, CancelledError):
                tipo, resultado = 'cancelado', None
            except Exception as exc:
                tipo, resultado = ('cancelado' if cancelado.is_set() else 'error'), exc
            # El callback solo conserva datos y una cola: nunca widgets/Tk.
            cola.put((tipo, token, resultado))

        self._tabla_futuro = self._tabla_executor.submit(leer)
        self._tabla_futuro.add_done_callback(terminar)

    def _iniciar_poll_tabla(self) -> None:
        if self._tabla_poll_after is None:
            try:
                self._tabla_poll_after = self.after(40, self._procesar_cola_tabla)
            except tk.TclError:
                self._tabla_poll_after = None

    def _mostrar_periodos_boveda(self, periodos):
        if periodos == self._periodos_boveda:
            return
        self._periodos_boveda = periodos
        while len(self._filas_boveda) < len(periodos):
            fila = []
            for columna in range(3):
                marco = ctk.CTkFrame(self._etiquetas_boveda, corner_radius=6,
                                     fg_color=th.PRIMARIO_FONDO, border_width=1,
                                     border_color=th.BORDE_CONTROL)
                marco.grid(row=len(self._filas_boveda), column=columna, padx=3, pady=1, sticky="ew")
                etiqueta = ctk.CTkLabel(marco, text="", height=24, text_color=th.TEXTO,
                                        font=(th.FUENTE, th.TAM_NOTA, "bold"), wraplength=185)
                etiqueta.pack(padx=9, pady=2)
                fila.append(etiqueta)
            self._filas_boveda.append(fila)
        for i, fila in enumerate(self._filas_boveda):
            for j, etiqueta in enumerate(fila):
                if i < len(periodos):
                    etiqueta.configure(text=periodos[i][j])
                    etiqueta.master.grid()
                else:
                    etiqueta.master.grid_remove()

    def _procesar_cola_tabla(self) -> None:
        self._tabla_poll_after = None
        try:
            for _ in range(32):
                tipo, token, datos = self._tabla_cola.get_nowait()
                self._tabla_trabajos = max(0, self._tabla_trabajos - 1)
                if token != self._tabla_version or tipo == 'cancelado':
                    continue
                if tipo == 'error':
                    self._tabla.esperar_pagina(None)
                    self._lbl_resultados.configure(text="No se pudo actualizar la tabla")
                    self.app.registro(f"ERROR: Tabla {self.modo}: {type(datos).__name__}: {datos}")
                    continue
                if datos.consulta.cliente != self.app.cliente_actual:
                    continue
                anterior = self._pagina_actual
                if anterior and (anterior.consulta.cliente, anterior.consulta.clave) != (datos.consulta.cliente, datos.consulta.clave):
                    self._tabla.selection_remove()
                self._mostrar_periodos_boveda(datos.boveda)
                self._pagina_actual = datos
                self._pagina_version = token
                self._tabla.presentar_pagina(datos.filas, datos.pagina, datos.total)
                if self.modo == MODO_PAGOS:
                    self._totales_panel.presentar(datos.resumen)
                else:
                    self._totales_panel._filas = []
                    self._totales_panel._resumenes_preparados = datos.resumen
                    self._totales_panel.presentar(datos.resumen[self._totales_panel.seg_modo.get()])
                auto_ajustar_columnas(self._tabla)
                self._actualizar_titulo_orden()
                activos = int(self._hay_busqueda_activa())
                self._lbl_resultados.configure(text=f"{datos.total:,} registros" + (f" · {activos} filtros" if activos else ""))
        except queue.Empty:
            pass
        if self._tabla_trabajos:
            self._iniciar_poll_tabla()
