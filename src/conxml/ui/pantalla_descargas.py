"""Interfaz de solicitudes, seguimiento y recuperación del SAT."""
from __future__ import annotations

import tkinter as tk
import json
import sqlite3
import time
from datetime import date, datetime
from pathlib import Path
from conxml.archivos import abrir_local
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.boveda import clave_segura
from conxml.config import Config
from conxml.sat.boveda_firma import archivos_guardados, guardar_archivos, quitar_archivos, carpeta_firma, revision_firma, validar_origenes
from conxml.sat.descarga_masiva import (
    ClienteDescargaSAT,
    CredencialEFirma,
    ErrorDescargaSAT,
    FiltroDescarga,
)
from conxml.sat.seguimiento import ResultadoSeguimiento, procesar_solicitud
from conxml.sat.solicitudes_rep import enviar, planificar
from conxml.sat.archivo_solicitudes import conservar_paquete, exportar_paquetes, limpiar_vencidas, paquetes_locales
from conxml.sat.periodicas import ejecutar_pendientes, planes
from conxml.ui import responsive as resp
from conxml.ui.tabla_visor import TablaVisor
from conxml.ui import theme as th
from conxml.ui.iconos import icono
from conxml.ui.selector_fecha import SelectorFecha
from conxml.ui.scroll import PaginaDesplazable
from conxml.ui.widgets import (
    BarraAdaptable, BotonPrimario, BotonSecundario, Encabezado, Insignia, PanelCard,
    texto_adaptable,
)

ESTADOS = {
    0: "Token inválido", 1: "Aceptada", 2: "En proceso", 3: "Terminada",
    4: "Error", 5: "Rechazada", 6: "Vencida",
}
TIPOS = {"Todos": "", "Ingreso": "I", "Egreso": "E", "Traslado": "T", "Nómina": "N", "Pago": "P"}
INTERVALO_SEGUIMIENTO_MS = 60_000


INACTIVIDAD_FIRMA = 30 * 60


def _abrir_firma(acceso):
    if isinstance(acceso, CredencialEFirma):
        return acceso
    return CredencialEFirma.cargar(*acceso)


def _refrescar_cotejo(app):
    if hasattr(app, "actualizar_cotejo"):
        app.actualizar_cotejo()
    pantalla = app._pantallas.get("cotejo")
    if pantalla and app._pantalla_actual is pantalla:
        pantalla.cargar("ver")


class PantallaDescargas(ctk.CTkFrame):
    def __init__(self, parent: ctk.CTkFrame, app) -> None:
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self._sesiones_manuales = {}
        self._origen_acceso = None
        self._firmas_activas: dict[str, CredencialEFirma] = {}
        self._revision_after: str | None = None
        self._periodica_after = None
        self._ajuste_historial = None
        self._rfc_visible = ""
        self._cliente_firma_visible: str | None = None
        self._modo_formulario_apilado: bool | None = None
        self._contenedor = PaginaDesplazable(self, fg_color="transparent")
        self._contenedor.pack(fill="both", expand=True, padx=16, pady=16)
        Encabezado(
            self._contenedor, "Descarga SAT",
            "Solicita CFDI por cliente y periodo; después consulta y recupera los paquetes del SAT.",
        ).pack(fill="x")
        self._cliente_lbl = ctk.CTkLabel(
            self._contenedor, text="Cliente activo: —", text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_BODY, "bold"), anchor="w",
        )
        self._cliente_lbl.pack(fill="x", padx=8, pady=(12, 4))

        formulario = PanelCard(self._contenedor)
        formulario.pack(fill="x", pady=(8, 10))
        formulario.columnconfigure(0, weight=1, uniform="formularios")
        formulario.columnconfigure(2, weight=1, uniform="formularios")
        self._formulario = formulario
        cred = ctk.CTkFrame(formulario, fg_color="transparent")
        cred.grid(row=0, column=0, sticky="nsew", padx=(16, 12), pady=14)
        cred.columnconfigure(0, weight=1)
        self._panel_cred = cred
        self._separador_formulario = ctk.CTkFrame(formulario, width=1, fg_color=th.BORDE)
        self._separador_formulario.grid(row=0, column=1, sticky="ns", pady=16)
        ctk.CTkLabel(cred, text="01  ·  Acceso con e.firma", font=(th.FUENTE, th.TAM_H3, "bold"), anchor="w").grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self._cer = tk.StringVar()
        self._key = tk.StringVar()
        self._password = tk.StringVar()
        self._cliente_sesion: str | None = None
        self._ultima_actividad = time.monotonic()
        self._caducidad_after = None
        self._bind_key_id = tk.Misc.bind(self.winfo_toplevel(), "<KeyPress>", self._actividad_sesion, add="+")
        self._bind_button_id = tk.Misc.bind(self.winfo_toplevel(), "<ButtonPress>", self._actividad_sesion, add="+")
        ctk.CTkLabel(cred, text="Certificado e.firma (.cer)", text_color=th.TEXTO, anchor="w").grid(row=1, column=0, columnspan=2, sticky="ew")
        ctk.CTkEntry(cred, textvariable=self._cer, placeholder_text="Selecciona el archivo .cer").grid(row=2, column=0, padx=(0, 8), pady=(2, 8), sticky="ew")
        BotonSecundario(cred, "Examinar", self._elegir_cer, image=icono("boveda", th.TEXTO, 16)).grid(row=2, column=1, pady=(2, 8))
        ctk.CTkLabel(cred, text="Llave privada (.key)", text_color=th.TEXTO, anchor="w").grid(row=3, column=0, columnspan=2, sticky="ew")
        ctk.CTkEntry(cred, textvariable=self._key, placeholder_text="Selecciona el archivo .key").grid(row=4, column=0, padx=(0, 8), pady=(2, 8), sticky="ew")
        BotonSecundario(cred, "Examinar", self._elegir_key, image=icono("boveda", th.TEXTO, 16)).grid(row=4, column=1, pady=(2, 8))
        ctk.CTkLabel(cred, text="Contraseña de .key", text_color=th.TEXTO, anchor="w").grid(row=5, column=0, columnspan=2, sticky="ew")
        ctk.CTkEntry(cred, textvariable=self._password, show="●", placeholder_text="La sesión vence tras 30 min de inactividad").grid(row=6, column=0, columnspan=2, pady=(2, 8), sticky="ew")
        acciones_firma = BarraAdaptable(cred)
        acciones_firma.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self._btn_guardar_firma = BotonSecundario(acciones_firma, "Guardar e.firma", self._guardar_archivos_firma)
        acciones_firma.agregar(self._btn_guardar_firma)
        self._btn_quitar_firma = BotonSecundario(acciones_firma, "Quitar guardada", self._quitar_archivos_firma)
        acciones_firma.agregar(self._btn_quitar_firma)
        self._btn_seguimiento = BotonSecundario(
            acciones_firma, "Activar seguimiento", self._alternar_seguimiento,
        )
        acciones_firma.agregar(self._btn_seguimiento)
        acciones_firma.agregar(BotonSecundario(acciones_firma, "Bóveda", self._abrir_boveda))

        solicitud = ctk.CTkFrame(formulario, fg_color="transparent")
        solicitud.grid(row=0, column=2, sticky="nsew", padx=(12, 16), pady=14)
        solicitud.columnconfigure(0, weight=1)
        self._panel_solicitud = solicitud
        ctk.CTkLabel(solicitud, text="02  ·  Periodo y comprobantes", font=(th.FUENTE, th.TAM_H3, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 10))
        self._direccion = tk.StringVar(value="Emitidos")
        self._desde = tk.StringVar(value=date.today().replace(day=1).strftime("%d/%m/%Y"))
        self._hasta = tk.StringVar(value=date.today().strftime("%d/%m/%Y"))
        self._tipo = tk.StringVar(value="Todos")
        self._ampliar_pagos = tk.BooleanVar(value=False)
        self._emitidos_hasta = tk.StringVar(value=date.today().strftime("%d/%m/%Y"))
        campos = ctk.CTkFrame(solicitud, fg_color="transparent")
        campos.grid(row=1, column=0, sticky="ew")
        campos.columnconfigure((0, 1), weight=1, uniform="campos_sat")
        for indice, (etiqueta, variable, valores) in enumerate((("Dirección", self._direccion, ["Emitidos", "Recibidos"]),
                                            ("Tipo CFDI", self._tipo, list(TIPOS)),
                                            ("Desde · DD/MM/AAAA", self._desde, None),
                                            ("Hasta · DD/MM/AAAA", self._hasta, None))):
            grupo = ctk.CTkFrame(campos, fg_color="transparent")
            grupo.grid(row=indice // 2, column=indice % 2, sticky="ew", padx=(0, 8) if indice % 2 == 0 else (8, 0), pady=(0, 10))
            ctk.CTkLabel(grupo, text=etiqueta, text_color=th.TEXTO_SECUNDARIO,
                         font=(th.FUENTE, th.TAM_NOTA)).pack(anchor="w")
            if valores:
                entrada = ctk.CTkComboBox(grupo, variable=variable, values=valores, height=34)
            else:
                entrada = SelectorFecha(grupo, variable=variable, anio_completo=True)
            entrada.pack(fill="x", pady=(2, 0))
        self._chk_ampliar_pagos = ctk.CTkCheckBox(
            solicitud, text="Añadir REP emitidos después del periodo", variable=self._ampliar_pagos,
            command=self._alternar_ampliacion_pagos, text_color=th.TEXTO,
            font=(th.FUENTE, th.TAM_NOTA),
        )
        self._chk_ampliar_pagos.grid(row=2, column=0, sticky="w", pady=(2, 8))
        self._panel_ampliar_pagos = ctk.CTkFrame(solicitud, fg_color="transparent")
        self._panel_ampliar_pagos.grid(row=3, column=0, sticky="ew")
        self._panel_ampliar_pagos.columnconfigure(1, weight=1)
        ctk.CTkLabel(self._panel_ampliar_pagos, text="Emitidos hasta", text_color=th.TEXTO_SECUNDARIO).grid(row=0, column=0, padx=(0, 8))
        SelectorFecha(self._panel_ampliar_pagos, variable=self._emitidos_hasta, anio_completo=True).grid(row=0, column=1, sticky="ew")
        self._panel_ampliar_pagos.grid_remove()
        nota = ctk.CTkLabel(
            solicitud, text="Se conserva el periodo y tipo elegidos. Al activar la casilla, ConXml revisa la bóveda "
            "y solicita por separado solo pagos (P) desde el día siguiente hasta el corte. "
            "Consulta Fecha de pago en Pagos-PPD.",
            text_color=th.TEXTO_SECUNDARIO, justify="left", anchor="w", font=(th.FUENTE, th.TAM_NOTA),
        )
        nota.grid(row=4, column=0, sticky="ew", pady=(6, 4))
        texto_adaptable(nota, solicitud)
        self._btn_solicitar = BotonPrimario(solicitud, "Solicitar al SAT", self._solicitar,
                                           image=icono("descargas", "#FFFFFF", 16))
        self._btn_solicitar.grid(row=5, column=0, pady=(4, 0), sticky="")

        historial = PanelCard(self._contenedor)
        historial.pack(fill="both", expand=True, pady=(0, 8))
        historial.rowconfigure(1, weight=1, minsize=370)
        historial.columnconfigure(0, weight=1)
        cabecera = ctk.CTkFrame(historial, fg_color="transparent")
        cabecera.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 8))
        self._estado_lbl = ctk.CTkLabel(cabecera, text="Solicitudes de este cliente", text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_NOTA))
        cabecera.columnconfigure(0, weight=1)
        self._estado_lbl.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self._estado_lbl.configure(anchor="w", justify="left", wraplength=380)
        texto_adaptable(self._estado_lbl, cabecera, margen=530)
        self._filas_historial = []
        self._cliente_historial = None
        ctk.CTkLabel(cabecera, text="Tipo").grid(row=0, column=1, padx=(0, 6))
        self._tipo_historial = ctk.CTkComboBox(cabecera, width=204, height=32,
            state="readonly", values=["Sin filtro"],
            command=lambda _: self._renderizar_historial(self._filas_historial))
        self._tipo_historial.grid(row=0, column=2, padx=(0, 10))
        self._btn_verificar = BotonSecundario(cabecera, "Consultar / descargar", self._verificar)
        self._btn_verificar.grid(row=0, column=3, sticky="e")
        BotonSecundario(cabecera, "Conciliación SAT", lambda: self.app.navegar("cotejo")).grid(
            row=0, column=4, padx=(8, 0))
        marco = ctk.CTkFrame(historial, fg_color="transparent")
        marco.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16))
        marco.rowconfigure(0, weight=1); marco.columnconfigure(0, weight=1)
        self._tabla = TablaVisor(marco, columns=("id", "direccion", "clase", "periodo", "fecha_solicitud", "estado", "cfdis", "mensaje", "bajar"),
                                 seleccion_por_filas=True)
        self._tabla.sheet.set_options(empty_horizontal=0, empty_vertical=0)
        self._tabla.sheet.disable_bindings('column_width_resize')
        for col, titulo, ancho in (
            ("id", "Folio SAT", 145), ("direccion", "Dirección", 85), ("clase", "Solicitud · tipo", 158),
            ("periodo", "Emisión", 158), ("fecha_solicitud", "Fecha de solicitud", 155), ("estado", "Estado", 90),
            ("cfdis", "CFDI", 58), ("mensaje", "Respuesta SAT", 210),
            ("bajar", "Bajar", 50),
        ):
            self._tabla.heading(col, text=titulo)
            self._tabla.column(
                col, width=ancho, minwidth=70 if col == "mensaje" else 48,
                stretch=(col == "mensaje"),
            )
        self._tabla.grid(row=0, column=0, sticky="nsew")
        self._icono_bajar = icono(
            "descargas", th.PRIMARIO, master=self._tabla
        ).create_scaled_photo_image(1, "light")
        self._descargables = set()
        self._iconos_visibles = {}
        self._tabla.sheet.bind('<<SheetRedrawn>>', self._dibujar_bajar, add='+')
        tk.Misc.bind(self._tabla.sheet.MT, '<ButtonRelease-1>', self._clic_bajar, add='+')
        tk.Misc.bind(self._tabla.sheet.MT, '<Configure>', self._programar_ajuste_historial, add='+')
        self._ayuda_historial = "Selecciona una fila para ver el folio y la respuesta completa. Los ZIP se conservan 14 días."
        nota_historial = ctk.CTkLabel(historial, text=self._ayuda_historial,
                                    text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_NOTA), anchor='w', justify='left')
        nota_historial.grid(row=2, column=0, sticky='ew', padx=16, pady=(0, 12))
        self._detalle_historial = nota_historial
        self._tabla.sheet.bind("<<SheetSelect>>", self._mostrar_detalle_historial, add="+")
        texto_adaptable(nota_historial, historial, margen=32)
        for widget in (self._contenedor._parent_canvas, formulario, cabecera, nota_historial):
            tk.Misc.bind(widget, "<Configure>", self._programar_ajuste_historial, add="+")
        texto_adaptable(self._cliente_lbl, self._contenedor)
        self.botones = [self._btn_solicitar, self._btn_verificar, self._btn_seguimiento]
        tk.Misc.bind(formulario, "<Configure>", self._al_redimensionar_formulario, add="+")
        if getattr(app, 'db_path', None):
            self._periodica_after = self.after(2_000, self._revision_periodica)

    def aplicar_modo_compacto(self, ancho_compacto: bool, alto_compacto: bool) -> None:
        compacto = ancho_compacto or alto_compacto
        self._contenedor.pack(padx=8 if compacto else 16, pady=8 if compacto else 16)
        self._acomodar_formulario(self._formulario.winfo_width())

    def _al_redimensionar_formulario(self, evento) -> None:
        if evento.widget is self._formulario:
            self._acomodar_formulario(evento.width)

    def _acomodar_formulario(self, ancho: int) -> None:
        # Configure expresa píxeles físicos; los controles usan unidades lógicas.
        # El ancho del panel ya descuenta navegación, márgenes y desplazamiento.
        ancho_logico = ancho / resp.escalado_widget(self._formulario)
        if ancho_logico <= 1:
            return
        apilado = ancho_logico < 1028
        if apilado == self._modo_formulario_apilado:
            return
        self._modo_formulario_apilado = apilado
        if apilado:
            self._formulario.columnconfigure(0, weight=1, uniform="")
            self._formulario.columnconfigure(2, weight=0, uniform="")
            self._panel_cred.grid_configure(row=0, column=0, columnspan=3, padx=16, pady=(14, 8))
            self._separador_formulario.grid_remove()
            self._panel_solicitud.grid_configure(row=1, column=0, columnspan=3, padx=16, pady=(8, 14))
        else:
            self._formulario.columnconfigure(0, weight=1, uniform="formularios")
            self._formulario.columnconfigure(2, weight=1, uniform="formularios")
            self._panel_cred.grid_configure(row=0, column=0, columnspan=1, padx=(16, 12), pady=14)
            self._separador_formulario.grid(row=0, column=1, sticky="ns", pady=16)
            self._panel_solicitud.grid_configure(row=0, column=2, columnspan=1, padx=(12, 16), pady=14)

    def al_mostrar(self) -> None:
        cliente = self.app.cliente_actual
        if self._cliente_sesion != cliente:
            self._limpiar_sesion()
            self._cliente_sesion = cliente
        self._ultima_actividad = time.monotonic()
        self._programar_caducidad()
        if not cliente:
            self.app.cambiar_cliente()
            return
        limpiar_vencidas(Config(), self.app.db_path)
        with Catalogo(self.app.db_path) as catalogo:
            detalle = catalogo.obtener_cliente(cliente)
            rfc = detalle["rfc"] if detalle else ""
            solicitudes = catalogo.solicitudes_descarga_cliente(cliente)
        self._cliente_lbl.configure(text=f"Cliente activo: {detalle['nombre'] if detalle else cliente} · RFC: {rfc or 'falta registrar'}")
        self._rfc_visible = rfc
        self._mostrar_firma_cliente(cliente)
        self.actualizar_indicador(rfc)
        self._actualizar_aviso_seguimiento()
        self._renderizar_historial(solicitudes)

    def _abrir_boveda(self):
        try:
            ruta = Path(Config().carpeta_boveda)
            ruta.mkdir(parents=True, exist_ok=True)
            abrir_local(ruta)
        except OSError as exc:
            messagebox.showerror("Bóveda", str(exc), parent=self)

    def _actualizar_aviso_seguimiento(self) -> None:
        activo = self._rfc_visible in self._firmas_activas
        self._btn_seguimiento.configure(text="Detener seguimiento" if activo else "Activar seguimiento")

    def actualizar_indicador(self, rfc=None):
        cliente = self.app.cliente_actual
        sesion = self._sesiones_manuales.get(cliente)
        if sesion and (time.monotonic() >= sesion[2] or (rfc is not None and sesion[0].rfc != rfc)):
            self._cerrar_manual(cliente)
            return
        indicador = getattr(self.app, "_indicador_firma", None)
        if indicador is not None:
            if sesion:
                indicador.pack(anchor="w", padx=10, pady=(0, 7))
            else:
                indicador.pack_forget()

    def _cerrar_manual(self, cliente):
        sesion = self._sesiones_manuales.pop(cliente, None)
        if sesion:
            self.after_cancel(sesion[3])
        if cliente == self.app.cliente_actual:
            self.actualizar_indicador()

    def _recordar_manual(self, cliente, fiel, rutas):
        previa = self._sesiones_manuales.get(cliente)
        if previa:
            self.after_cancel(previa[3])
        vence = time.monotonic() + INACTIVIDAD_FIRMA
        timer = self.after(INACTIVIDAD_FIRMA * 1000, self._cerrar_manual, cliente)
        self._sesiones_manuales[cliente] = (fiel, rutas, vence, timer)
        self.actualizar_indicador()

    def _recordar_acceso(self, fiel):
        if self._origen_acceso:
            cliente, rfc, rutas = self._origen_acceso
            if fiel.rfc == rfc:
                self._recordar_manual(cliente, fiel, rutas)

    def _guardar_firma(self, fiel: CredencialEFirma) -> None:
        self._recordar_acceso(fiel)
        self._firmas_activas[fiel.rfc] = fiel
        self._actualizar_aviso_seguimiento()
        self._programar_revision(1_000)

    def _programar_revision(self, demora_ms: int = INTERVALO_SEGUIMIENTO_MS) -> None:
        if self._revision_after is not None:
            self.after_cancel(self._revision_after)
            self._revision_after = None
        if self._firmas_activas:
            self._revision_after = self.after(demora_ms, self._revision_automatica)

    def _alternar_seguimiento(self) -> None:
        try:
            _, rfc = self._datos_cliente()
            if rfc in self._firmas_activas:
                self._firmas_activas.pop(rfc)
                self._cerrar_manual(self.app.cliente_actual)
                self._programar_revision()
                self._actualizar_aviso_seguimiento()
                return
            acceso = self._credenciales()
        except ErrorDescargaSAT as exc:
            messagebox.showerror("Descarga SAT", str(exc), parent=self)
            return

        def trabajo():
            fiel = _abrir_firma(acceso)
            if fiel.rfc != rfc:
                raise ErrorDescargaSAT("La e.firma no corresponde al RFC del cliente activo.")
            return fiel

        self.app.ejecutar(trabajo, self._guardar_firma, "Activando seguimiento SAT", al_error=self._presentar_error)
        self._password.set("")

    def _revision_automatica(self) -> None:
        self._revision_after = None
        if not self._firmas_activas or getattr(self.app, "_cierre_solicitado", False):
            return
        if self.app._ocupada:
            self._programar_revision()
            return
        firmas = dict(self._firmas_activas)
        with Catalogo(self.app.db_path) as catalogo:
            pendientes = [dict(fila) for fila in catalogo.solicitudes_descarga_pendientes(set(firmas), incluir_periodicas=False)]
        if not pendientes:
            self._programar_revision()
            return
        # Un lote acotado deja la interfaz disponible entre consultas.
        lote = pendientes[:3]
        config = Config()

        def trabajo():
            resultados = []
            for datos in lote:
                sat = None
                try:
                    sat = ClienteDescargaSAT(firmas[datos["rfc"]])
                    resultado = procesar_solicitud(sat, self.app.db_path, datos, config)
                    resultados.append((datos, resultado, ""))
                except Exception as exc:
                    from conxml.diagnostico import sanitizar_texto

                    mensaje = sanitizar_texto(str(exc)) if isinstance(exc, ErrorDescargaSAT) else "Error inesperado; consulta el diagnóstico."
                    with Catalogo(self.app.db_path) as catalogo:
                        catalogo.registrar_error_solicitud(datos["id_sat"], mensaje)
                    resultados.append((datos, None, mensaje))
                finally:
                    if sat is not None:
                        sat.cerrar()
            return resultados

        iniciado = self.app.ejecutar(
            trabajo, self._presentar_revision_automatica, "Consultando solicitudes SAT pendientes",
            al_error=self._error_revision_automatica,
        )
        if not iniciado:
            self._programar_revision()

    def _presentar_revision_automatica(self, resultados) -> None:
        recuperados = sum(bool(resultado and resultado.recuperada) for _, resultado, _ in resultados)
        errores = [mensaje for _, _, mensaje in resultados if mensaje]
        if errores:
            self.app.registro(f"Seguimiento SAT: {len(errores)} solicitud(es) con error; {errores[0]}")
        with Catalogo(self.app.db_path) as catalogo:
            filas = catalogo.solicitudes_descarga_cliente(self.app.cliente_actual) if self.app.cliente_actual else []
        if self.app.cliente_actual:
            self._renderizar_historial(filas)
        if recuperados:
            self.app.actualizar_resumen()
            _refrescar_cotejo(self.app)
            admin = self.app._pantallas.get("admin40")
            if admin:
                admin._cargar_tabla()
            self._estado_lbl.configure(text=f"Seguimiento automático: {recuperados} solicitud(es) recuperada(s).")
        elif errores:
            self._estado_lbl.configure(text=f"Seguimiento automático: {errores[0]}")
        for datos, resultado, _ in resultados:
            if (resultado and datos["cliente"] == self.app.cliente_actual
                    and resultado.respuesta.codigo_estado_solicitud == "5002"):
                self._estado_lbl.configure(text=resultado.respuesta.mensaje)
                break
        self._programar_revision()

    def _error_revision_automatica(self, error: Exception) -> None:
        self.app.registro(f"Seguimiento SAT: {type(error).__name__}")
        self._estado_lbl.configure(text="No se pudo completar la revisión automática; se reintentará.")
        self._programar_revision()

    def destroy(self) -> None:
        self._limpiar_sesion()
        for sequence, binding_id in (("<KeyPress>", self._bind_key_id),
                                     ("<ButtonPress>", self._bind_button_id)):
            try:
                tk.Misc.unbind(self.winfo_toplevel(), sequence, binding_id)
            except (tk.TclError, AttributeError):
                pass
        for atributo in ('_periodica_after', '_ajuste_historial'):
            pendiente = getattr(self, atributo, None)
            if pendiente is not None:
                self.after_cancel(pendiente)
                setattr(self, atributo, None)
        if self._revision_after is not None:
            self.after_cancel(self._revision_after)
            self._revision_after = None
        for sesion in self._sesiones_manuales.values():
            self.after_cancel(sesion[3])
        self._sesiones_manuales.clear()
        self._firmas_activas.clear()
        super().destroy()

    def al_ocultar(self) -> None:
        self._limpiar_sesion()

    def _actividad_sesion(self, _evento=None) -> None:
        if not self.winfo_ismapped():
            return
        cliente = self.app.cliente_actual
        sesion = self._sesiones_manuales.get(cliente)
        if sesion:
            if time.monotonic() >= sesion[2]:
                self._cerrar_manual(cliente)
            else:
                self._recordar_manual(cliente, sesion[0], sesion[1])
        if self._password.get():
            self._ultima_actividad = time.monotonic()
            self._programar_caducidad()

    def _programar_caducidad(self) -> None:
        if self._caducidad_after:
            self.after_cancel(self._caducidad_after)
        if self.winfo_ismapped() and self._password.get():
            self._caducidad_after = self.after(30 * 60 * 1000, self._caducar_sesion)

    def _caducar_sesion(self) -> None:
        self._caducidad_after = None
        restante = 30 * 60 - (time.monotonic() - self._ultima_actividad)
        if restante > 0:
            self._caducidad_after = self.after(int(restante * 1000), self._caducar_sesion)
        else:
            self._limpiar_sesion()

    def _limpiar_sesion(self) -> None:
        if self._caducidad_after:
            try:
                self.after_cancel(self._caducidad_after)
            except tk.TclError:
                pass
            self._caducidad_after = None
        self._password.set("")
        self._cliente_sesion = None

    def _elegir_cer(self) -> None:
        ruta = filedialog.askopenfilename(parent=self, title="Seleccionar certificado e.firma", filetypes=[("Certificado SAT", "*.cer *.crt"), ("Todos los archivos", "*.*")])
        if ruta:
            self._cer.set(ruta)

    def _elegir_key(self) -> None:
        ruta = filedialog.askopenfilename(parent=self, title="Seleccionar llave privada e.firma", filetypes=[("Llave privada SAT", "*.key"), ("Todos los archivos", "*.*")])
        if ruta:
            self._key.set(ruta)

    def _mostrar_firma_cliente(self, cliente: str) -> None:
        if cliente != self._cliente_firma_visible or not (self._cer.get() or self._key.get()):
            self._cliente_firma_visible = cliente
            self._password.set("")
            guardados = archivos_guardados(Config(), cliente)
            sesion = self._sesiones_manuales.get(cliente)
            rutas = sesion[1] if sesion else guardados
            self._cer.set(str(rutas[0]) if rutas else "")
            self._key.set(str(rutas[1]) if rutas else "")
        guardados = archivos_guardados(Config(), cliente)
        if not guardados and cliente:
            aviso = revision_firma(Config(), cliente)
            if aviso:
                self._estado_lbl.configure(text=aviso)
        administrada = guardados and guardados[0].parent.name not in {"entrada", "Firmas"}
        self._btn_quitar_firma.configure(state="normal" if administrada else "disabled")

    def _guardar_archivos_firma(self) -> None:
        try:
            cliente, rfc = self._datos_cliente()
            acceso = self._credenciales()
            fiel = _abrir_firma(acceso)
            if fiel.rfc != rfc:
                raise ErrorDescargaSAT("El RFC del certificado no corresponde al cliente activo.")
            cer, key = self._cer.get().strip(), self._key.get().strip()
            cer_local, key_local = guardar_archivos(Config(), cliente, cer, key)
        except (ErrorDescargaSAT, ValueError, OSError) as exc:
            messagebox.showerror("e.firma local", str(exc), parent=self)
            return
        self._cer.set(str(cer_local))
        self._key.set(str(key_local))
        self._password.set("")
        self._recordar_manual(cliente, fiel, (str(cer_local), str(key_local)))
        self._mostrar_firma_cliente(cliente)
        messagebox.showinfo("e.firma local", f"Archivos guardados para este cliente en:\n{carpeta_firma(Config(), cliente)}\n\nLa contraseña no se guardó.", parent=self)

    def _quitar_archivos_firma(self) -> None:
        cliente = self.app.cliente_actual
        if not cliente:
            return
        guardados = archivos_guardados(Config(), cliente)
        if not guardados:
            return
        if not messagebox.askyesno("e.firma local", "¿Quitar el certificado y la llave privada guardados para este cliente?", parent=self):
            return
        try:
            quitar_archivos(Config(), cliente)
        except (ValueError, OSError) as exc:
            messagebox.showerror("e.firma local", str(exc), parent=self)
            return
        self._cerrar_manual(cliente)
        self._firmas_activas.pop(self._rfc_visible, None)
        self._actualizar_aviso_seguimiento()
        self._password.set("")
        if self._cer.get() == str(guardados[0]):
            self._cer.set("")
        if self._key.get() == str(guardados[1]):
            self._key.set("")
        self._mostrar_firma_cliente(cliente)

    def _credenciales(self) -> tuple[str, str, str] | CredencialEFirma:
        if self._cliente_sesion is not None and self._cliente_sesion != self.app.cliente_actual:
            self._limpiar_sesion()
        if self._cliente_sesion is None:
            self._cliente_sesion = self.app.cliente_actual
        cer, key, password = self._cer.get().strip(), self._key.get().strip(), self._password.get()
        cliente, rfc = self._datos_cliente()
        self._origen_acceso = (cliente, rfc, (cer, key))
        self.actualizar_indicador(rfc)
        sesion = self._sesiones_manuales.get(cliente)
        if sesion and sesion[1] != (cer, key):
            self._cerrar_manual(cliente)
        elif sesion and not password:
            return sesion[0]
        if not cer or not key or not password:
            raise ErrorDescargaSAT("Selecciona el .cer, el .key e ingresa la contraseña de la e.firma.")
        try:
            validar_origenes(Config(), self.app.cliente_actual, cer, key)
        except (ValueError, OSError) as exc:
            raise ErrorDescargaSAT(str(exc)) from exc
        self._ultima_actividad = time.monotonic()
        self._programar_caducidad()
        return cer, key, password

    def _datos_cliente(self) -> tuple[str, str]:
        cliente = self.app.cliente_actual
        if not cliente:
            raise ErrorDescargaSAT("Primero selecciona un cliente.")
        with Catalogo(self.app.db_path) as catalogo:
            detalle = catalogo.obtener_cliente(cliente)
        rfc = (detalle["rfc"] if detalle else "").strip().upper()
        if not rfc:
            raise ErrorDescargaSAT("Registra el RFC del cliente antes de solicitar CFDI.")
        return cliente, rfc

    def _alternar_ampliacion_pagos(self) -> None:
        if self._ampliar_pagos.get():
            self._panel_ampliar_pagos.grid()
        else:
            self._panel_ampliar_pagos.grid_remove()

    def _filtros_solicitud(self, rfc: str) -> tuple[FiltroDescarga, date | None]:
        desde = SelectorFecha._parsear(self._desde.get())
        hasta = SelectorFecha._parsear(self._hasta.get())
        if desde is None or hasta is None or hasta < desde:
            raise ErrorDescargaSAT("Revisa las fechas Desde y Hasta. Usa DD/MM/AAAA y un rango válido.")
        if self._tipo.get() not in TIPOS:
            raise ErrorDescargaSAT("Selecciona un tipo de CFDI válido.")
        filtro = FiltroDescarga(rfc, self._direccion.get(), desde, hasta, TIPOS[self._tipo.get()])
        filtro.validar()
        ampliado = None
        if self._ampliar_pagos.get():
            ampliado = SelectorFecha._parsear(self._emitidos_hasta.get())
            if ampliado is None or ampliado <= hasta:
                raise ErrorDescargaSAT("Emitidos hasta debe ser posterior al final del periodo.")
        return filtro, ampliado

    def _solicitar(self) -> None:
        try:
            cliente, rfc = self._datos_cliente()
            filtro, ampliado = self._filtros_solicitud(rfc)
        except (ErrorDescargaSAT, ValueError) as exc:
            messagebox.showerror("Descarga SAT", str(exc), parent=self)
            return
        # Capturar los campos de Tk aquí. Un plan ya cubierto no necesita e.firma.
        try:
            credenciales = self._credenciales()
        except ErrorDescargaSAT as exc:
            credenciales = None
            motivo = str(exc)
        config = Config()
        texto = "Revisando REP en la bóveda y solicitando CFDI" if ampliado else "Solicitando CFDI al SAT"
        self._estado_lbl.configure(text=texto + "…")

        def trabajo():
            with Catalogo(self.app.db_path) as cat:
                plan = planificar(cat, config, cliente, filtro, ampliado)
                if not plan.envios:
                    return plan, None
                if credenciales is None:
                    raise ErrorDescargaSAT(motivo)
                fiel = _abrir_firma(credenciales)
                sat = ClienteDescargaSAT(fiel)
                try:
                    enviar(cat, sat, cliente, plan)
                finally:
                    sat.cerrar()
                return plan, fiel

        self.app.ejecutar(
            trabajo, lambda resultado: self._presentar_solicitud(cliente, *resultado),
            texto, al_error=self._presentar_error,
        )
        self._password.set("")

    def _presentar_error(self, error: Exception) -> None:
        from conxml.diagnostico import sanitizar_texto

        mensaje = sanitizar_texto(str(error)) if isinstance(error, ErrorDescargaSAT) else (
            "Falló la operación. Consulta el archivo de diagnóstico para ver más detalles."
        )
        self._estado_lbl.configure(text=f"No se completó la operación: {mensaje}")
        messagebox.showerror("Descarga SAT", mensaje, parent=self)

    def _presentar_solicitud(self, cliente, plan, fiel) -> None:
        from conxml.diagnostico import sanitizar_texto

        if plan.registrados:
            self._guardar_firma(fiel)
        elif fiel is not None:
            self._recordar_acceso(fiel)
        if self.app.cliente_actual == cliente:
            with Catalogo(self.app.db_path) as catalogo:
                self._renderizar_historial(catalogo.solicitudes_descarga_cliente(cliente))
            folios = plan.registrados[::-1] or plan.existentes
            if folios and folios[0] in self._tabla.get_children():
                self._tabla.selection_set(folios[0])
                self._tabla.focus(folios[0])
            aviso = f"Solicitudes nuevas: {len(plan.registrados)}. " + " ".join(plan.avisos)
            self._estado_lbl.configure(text=aviso.strip())
        if plan.errores:
            detalle = sanitizar_texto(" ".join(plan.errores))
            messagebox.showwarning("Descarga SAT",
                                   f"Solicitudes registradas: {len(plan.registrados)}. {detalle}", parent=self)

    def _verificar(self) -> None:
        seleccion = self._tabla.selection()
        if not seleccion:
            messagebox.showinfo("Descarga SAT", "Selecciona una solicitud del historial.", parent=self)
            return
        if seleccion[0] in getattr(self, "_conciliaciones", {}):
            self._ver_cotejo(seleccion[0])
            return
        try:
            acceso = self._credenciales()
            cliente, _ = self._datos_cliente()
            with Catalogo(self.app.db_path) as catalogo:
                fila = catalogo.obtener_solicitud_descarga(seleccion[0])
            if fila is None:
                raise ErrorDescargaSAT("La solicitud seleccionada ya no está en el historial.")
            datos = dict(fila)
            if datos["cliente"] != cliente:
                raise ErrorDescargaSAT("La solicitud no corresponde al cliente activo.")
        except (ErrorDescargaSAT, ValueError) as exc:
            messagebox.showerror("Descarga SAT", str(exc), parent=self)
            return
        self._estado_lbl.configure(text="Consultando estado y paquetes en el SAT…")
        config = Config()
        modo = config.modo_descarga_sat
        datos["modo_guardado"] = modo
        datos["destino_guardado"] = str(config.carpeta_zip_sat if modo == "zip" else config.carpeta_boveda)

        def trabajo():
            fiel = _abrir_firma(acceso)
            if fiel.rfc and fiel.rfc != datos["rfc"]:
                raise ErrorDescargaSAT("La e.firma seleccionada no corresponde a esta solicitud.")
            sat = ClienteDescargaSAT(fiel)
            try:
                return procesar_solicitud(sat, self.app.db_path, datos, config), fiel
            finally:
                sat.cerrar()

        def presentar(resultado):
            seguimiento, fiel = resultado
            self._presentar_verificacion(datos, seguimiento)
            self._guardar_firma(fiel)

        self.app.ejecutar(trabajo, presentar, "Consultando y recuperando CFDI", al_error=self._presentar_error)
        self._password.set("")

    def _presentar_verificacion(self, datos: dict, resultado: ResultadoSeguimiento) -> None:
        respuesta = resultado.respuesta
        copiados, errores = resultado.copiados, resultado.errores
        insertados, recuperada = resultado.insertados, resultado.recuperada
        with Catalogo(self.app.db_path) as catalogo:
            filas = catalogo.solicitudes_descarga_cliente(datos["cliente"])
        self._renderizar_historial(filas)
        estado = ESTADOS.get(respuesta.estado, "Estado desconocido")
        texto = f"{estado}. CFDI: {respuesta.numero_cfdis}. XML organizados: {copiados}; incorporados al visor: {insertados}."
        if datos.get("modo_guardado") == "zip":
            texto = f"{estado}. Paquetes ZIP guardados: {copiados}. XML organizados e importados."
        if respuesta.estado == 5:
            texto = f"Rechazada. {respuesta.mensaje}"
        elif respuesta.estado == 3 and datos.get("recuperado"):
            texto = f"{estado}. Esta solicitud ya se había recuperado; no se volvió a descargar el paquete."
        elif respuesta.estado == 3 and not recuperada:
            texto = "Terminada. El SAT aún no entregó los paquetes; ConXml volverá a consultar."
        if errores:
            texto += f" XML con error: {errores}."
        self._estado_lbl.configure(text=texto)
        if respuesta.estado == 3:
            self.app.actualizar_resumen()
            _refrescar_cotejo(self.app)
            admin = self.app._pantallas.get("admin40")
            if admin:
                admin._cargar_tabla()

    def _ver_cotejo(self, iid):
        from conxml.conciliacion import Periodo
        cliente, mes, direccion, estado = self._conciliaciones[iid]
        if cliente != self.app.cliente_actual or self.app._ocupada:
            return
        _, rfc = self._datos_cliente()
        periodo = Periodo(cliente, rfc, mes, direccion)
        from conxml.sat.conciliar import pedidos
        # Los rechazos históricos se consultan localmente. Las reservas activas
        # necesitan el diálogo de revisión para poder liberarse.
        if estado == "Completada" or not pedidos(Config(), periodo):
            self.app._crear_pantalla("cotejo").periodo_inicial = periodo
            self.app.navegar("cotejo")
        else:
            from conxml.ui.descarga_conciliacion import DescargaConciliacion
            DescargaConciliacion(self, cliente, rfc, periodo)

    def _renderizar_historial(self, filas) -> None:
        from conxml.conciliacion import solicitudes
        cliente = self.app.cliente_actual
        extras = solicitudes(getattr(self.app, "db_path", Config().db_path), cliente)
        self._conciliaciones = {}
        if cliente != self._cliente_historial:
            self._cliente_historial = cliente
            self._tipo_historial.set("Sin filtro")
        self._filas_historial = [dict(r) for r in filas]
        filas = self._filas_historial
        total = len(filas) + len(extras)
        nombres = {codigo: nombre for nombre, codigo in TIPOS.items()}

        def etiqueta_tipo(fila):
            tipo = nombres.get(fila.get("tipo_comprobante"), "—")
            clase = fila.get("clase")
            return f"{clase} · {tipo}" if clase else tipo

        opciones = {etiqueta_tipo(f) for f in filas}
        if extras:
            opciones.add("Conciliación")
        self._tipo_historial.configure(values=["Sin filtro", *sorted(opciones)])
        filtro = self._tipo_historial.get()
        if filtro not in opciones:
            self._tipo_historial.set("Sin filtro")
        else:
            if filtro != "Conciliación":
                extras = []
            filas = [f for f in filas if etiqueta_tipo(f) == filtro]
        visibles = len(filas) + len(extras)
        cuenta = str(total) if visibles == total else f"{visibles} de {total}"
        self._descargables = set()
        seleccion = set(self._tabla.selection())
        self._estado_lbl.configure(
            text=(f"{cuenta} solicitudes de este cliente" if total
                  else "Aún no hay solicitudes para este cliente.")
        )
        self._tabla.delete(*self._tabla.get_children())
        registros = []

        def agregar(fecha, iid, valores, orden=0):
            instante = datetime.fromisoformat(fecha) if fecha else datetime.min
            texto = instante.strftime("%d/%m/%Y %H:%M:%S") if fecha else "—"
            registros.append((instante, orden, iid, (*valores[:4], texto, *valores[4:])))

        for mes, direccion, tipo, folio, estado, fecha, cantidad in extras:
            iid = f"cotejo-{tipo}-{mes}-{direccion}-{folio}"
            self._conciliaciones[iid] = (cliente, mes, direccion, estado)
            nombre = "Metadatos" if tipo == "Metadata" else "Recuperar faltantes"
            agregar(fecha, iid, (folio or "Sin folio", direccion, "Conciliación", mes,
                estado, cantidad if cantidad is not None else "—", f"Conciliación · {nombre}", "—"))
        for fila in filas:
            clase = fila.get("clase")
            etiqueta = etiqueta_tipo(fila)
            desde = date.fromisoformat(fila['fecha_inicial']).strftime("%d/%m/%Y")
            hasta = date.fromisoformat(fila['fecha_final']).strftime("%d/%m/%Y")
            periodo = f"{desde} a {hasta}"
            estado = ESTADOS.get(fila["estado"], "Pendiente")
            mensaje = fila["mensaje"] or fila["cod_estatus"] or estado
            if clase == "Complementaria" and fila.get("desde_pago") and not fila.get("recuperado"):
                inicio = date.fromisoformat(fila["desde_pago"])
                fin = date.fromisoformat(fila["hasta_pago"])
                mensaje = f"Pagos {inicio:%d/%m/%y}–{fin:%d/%m/%y} · {mensaje}"
            disponible = fila['estado'] not in (4, 5, 6) or bool(paquetes_locales(Config(), self.app.cliente_actual, fila['id_sat']))
            if disponible:
                self._descargables.add(fila['id_sat'])
            agregar(fila.get("creada_en"), fila["id_sat"],
                    (fila["id_sat"], fila["direccion"], etiqueta, periodo, estado,
                     fila["numero_cfdis"], mensaje, "" if disponible else "—"), fila.get("id", 0))
        registros.sort(key=lambda r: r[:2], reverse=True)
        for _, _, iid, valores in registros:
            self._tabla.insert("", "end", iid=iid, values=valores)
        for _, _, iid, _ in registros:
            if iid in seleccion:
                self._tabla.selection_set(iid)
                break

    def _revision_periodica(self):
        self._periodica_after = None
        if getattr(self.app, '_cierre_solicitado', False):
            return
        if getattr(self.app, '_ocupada', False):
            self._periodica_after = self.after(60_000, self._revision_periodica)
            return
        def presentar(resultados):
            if getattr(self.app, 'cliente_actual', None):
                with Catalogo(self.app.db_path) as cat:
                    filas = cat.solicitudes_descarga_cliente(self.app.cliente_actual)
                self._renderizar_historial(filas)
            for resultado in resultados:
                self.app.registro(f"SAT periódico · {resultado['cliente']} · {resultado['tarea']}: {resultado['mensaje']}")
            if resultados:
                self.app.actualizar_resumen()
                _refrescar_cotejo(self.app)
            self._periodica_after = self.after(60_000, self._revision_periodica)
        def error(_exc):
            self._estado_lbl.configure(text='No se completó la tarea periódica. Revisa su configuración y autorización.')
            self._periodica_after = self.after(60_000, self._revision_periodica)
        if not any(p.get('activo') for p in planes(Config()).values()):
            # La caducidad también se aplica al historial manual, incluso si
            # esta pantalla permanece abierta y no hay calendarios activados.
            try:
                eliminadas = limpiar_vencidas(Config(), self.app.db_path)
                if eliminadas and getattr(self.app, 'cliente_actual', None):
                    with Catalogo(self.app.db_path) as cat:
                        self._renderizar_historial(cat.solicitudes_descarga_cliente(self.app.cliente_actual))
            except (OSError, sqlite3.Error):
                self._estado_lbl.configure(text='No se pudo limpiar el historial vencido; se reintentará.')
            self._periodica_after = self.after(60_000, self._revision_periodica)
            return
        iniciado = self.app.ejecutar(lambda: ejecutar_pendientes(Config()), presentar,
                                    'Ejecutando programación SAT', al_error=error)
        if not iniciado:
            self._periodica_after = self.after(60_000, self._revision_periodica)

    def _programar_ajuste_historial(self, _event=None):
        if self._ajuste_historial is None:
            self._ajuste_historial = self.after_idle(self._ajustar_historial)

    def _ajustar_historial(self):
        self._ajuste_historial = None
        # El lienzo desplazable solo ajusta el ancho de su ventana interior.
        # Dejar la altura natural cuando el formulario necesita desplazamiento.
        pagina = self._contenedor
        lienzo = pagina._parent_canvas
        alto = lienzo.winfo_height()
        objetivo = alto if alto > pagina.winfo_reqheight() else 0
        if int(lienzo.itemcget(pagina._create_window_id, "height")) != objetivo:
            lienzo.itemconfigure(pagina._create_window_id, height=objetivo)
        ancho = self._tabla.sheet.MT.winfo_width() - 6
        if ancho < 100:
            return
        # Proporciones estables: Respuesta SAT y el identificador reciben más espacio.
        bases = {'id': 156, 'direccion': 80, 'clase': 160, 'periodo': 158, 'fecha_solicitud': 155, 'estado': 86,
                 'cfdis': 54, 'mensaje': 170, 'bajar': 50}
        total = sum(bases.values())
        anchos = {col: int(ancho * peso / total) for col, peso in bases.items()}
        if ancho >= 1240:
            anchos = bases.copy()
            anchos['id'] = min(300, int(ancho * .23))
            anchos['clase'] = 185
            anchos['periodo'] = 190
        anchos['mensaje'] += ancho - sum(anchos.values())
        self._tabla.ajustar_anchos(anchos)

    def _clic_bajar(self, evento):
        columna = self._tabla.sheet.identify_column(evento, allow_end=False)
        fila = self._tabla.sheet.identify_row(evento, allow_end=False)
        if columna != len(self._tabla["columns"]) - 1 or fila is None or fila >= len(self._tabla.items_pagina()):
            return
        if getattr(self.app, '_ocupada', False):
            return
        solicitud = self._tabla.items_pagina()[fila]
        self._tabla.selection_set(solicitud)
        self._bajar(solicitud)

    def _bajar(self, solicitud):
        if solicitud in getattr(self, "_conciliaciones", {}):
            self._ver_cotejo(solicitud)
            return
        config = Config()
        limpiar_vencidas(config, self.app.db_path)
        with Catalogo(self.app.db_path) as cat:
            fila = cat.obtener_solicitud_descarga(solicitud)
        if fila is None or fila['cliente'] != self.app.cliente_actual:
            self.al_mostrar()
            return
        datos = dict(fila)
        esperados = json.loads(datos['paquetes_json'] or '[]')
        locales = paquetes_locales(config, datos['cliente'], solicitud)
        ids_esperados = {clave_segura(p) for p in esperados}
        ids_locales = {p.stem for p in locales}
        if locales and (ids_esperados and ids_esperados <= ids_locales or datos['recuperado'] and not ids_esperados):
            self._elegir_descarga(datos)
            return
        if datos['estado'] in (4, 5, 6):
            self._estado_lbl.configure(text='La solicitud no tiene paquetes descargables.')
            return
        # Recuperar desde el SAT si aún no se bajó, o si es una solicitud anterior
        # a la incorporación de la caché de catorce días.
        try:
            credenciales = self._credenciales()
        except ErrorDescargaSAT as exc:
            self._presentar_error(exc)
            return

        def trabajo():
            fiel = _abrir_firma(credenciales)
            if fiel.rfc != datos['rfc']:
                raise ErrorDescargaSAT('La e.firma no corresponde a esta solicitud.')
            sat = ClienteDescargaSAT(fiel)
            try:
                resultado = procesar_solicitud(sat, self.app.db_path, datos, config)
                if resultado.respuesta.estado != 3:
                    return False, fiel
                with Catalogo(self.app.db_path) as cat:
                    actual = dict(cat.obtener_solicitud_descarga(solicitud))
                for paquete in json.loads(actual['paquetes_json'] or '[]'):
                    existentes = {p.stem for p in paquetes_locales(config, datos['cliente'], solicitud)}
                    if clave_segura(paquete) not in existentes:
                        conservar_paquete(sat.descargar_paquete(datos['rfc'], paquete), config,
                                          datos['cliente'], solicitud, paquete)
                return bool(paquetes_locales(config, datos['cliente'], solicitud)), fiel
            finally:
                sat.cerrar()
        def presentar(respuesta):
            disponible, fiel = respuesta
            self._recordar_acceso(fiel)
            self.al_mostrar()
            _refrescar_cotejo(self.app)
            if disponible:
                self._elegir_descarga(datos)
            else:
                self._estado_lbl.configure(text='El SAT todavía no entrega paquetes para esta solicitud. Puedes revisar su estado más tarde.')
        self.app.ejecutar(trabajo, presentar, 'Preparando paquetes de la solicitud', al_error=self._presentar_error)
        self._password.set('')

    def _elegir_descarga(self, datos):
        dialogo = ctk.CTkToplevel(self)
        dialogo.title('Bajar solicitud SAT')
        dialogo.configure(fg_color=th.FONDO)
        resp.ajustar_dialogo(dialogo, self, 390, 220, (350, 210))
        dialogo.transient(self.winfo_toplevel())
        ctk.CTkLabel(dialogo, text='Guardar paquetes de esta solicitud', font=(th.FUENTE, th.TAM_H3, 'bold')).pack(padx=16, pady=(20, 8))
        ctk.CTkLabel(dialogo, text='Elige el archivo ZIP o una carpeta para los XML.', wraplength=350, text_color=th.TEXTO_SECUNDARIO).pack(padx=16, pady=(0, 12))
        def guardar(xml):
            if xml:
                destino = filedialog.askdirectory(parent=dialogo, title='Carpeta para los XML')
            else:
                destino = filedialog.asksaveasfilename(parent=dialogo, title='Guardar ZIP',
                                                      initialfile=f"{datos['id_sat']}.zip", defaultextension='.zip',
                                                      filetypes=[('Paquetes ZIP', '*.zip')])
            if not destino:
                return
            dialogo.destroy()
            def trabajo():
                paquetes = paquetes_locales(Config(), datos['cliente'], datos['id_sat'])
                exportar_paquetes(paquetes, Path(destino), xml=xml, config=Config(),
                                  cliente=datos['cliente'], solicitud=datos['id_sat'])
            self.app.ejecutar(trabajo, lambda _: self._estado_lbl.configure(text=f'Guardado en: {destino}'),
                              'Guardando descarga SAT', al_error=self._presentar_error)
        BotonPrimario(dialogo, 'Guardar ZIP', lambda: guardar(False)).pack(padx=16, pady=(0, 8), fill='x')
        BotonSecundario(dialogo, 'Extraer XML', lambda: guardar(True)).pack(padx=16, fill='x')
        dialogo.after(80, dialogo.grab_set)

    def _mostrar_detalle_historial(self, _evento=None):
        seleccion = self._tabla.selection()
        detalle = self._ayuda_historial
        if seleccion:
            fila = seleccion[0]
            detalle = f"{self._tabla.set(fila, 'id')} · {self._tabla.set(fila, 'mensaje')}"
        if self._detalle_historial.cget("text") != detalle:
            self._detalle_historial.configure(text=detalle)

    def _dibujar_bajar(self, _evento=None):
        self._mostrar_detalle_historial()
        lienzo = self._tabla.sheet.MT
        columnas = lienzo.col_positions
        if len(columnas) < len(self._tabla["columns"]) + 1:
            lienzo.delete('conxml_bajar')
            self._iconos_visibles.clear()
            return
        x = (columnas[-2] + columnas[-1]) / 2
        filas = lienzo.row_positions
        inicio, final = lienzo.canvasy(0), lienzo.canvasy(lienzo.winfo_height())
        posiciones = set()
        for fila, solicitud in enumerate(self._tabla.items_pagina()):
            if solicitud not in self._descargables or fila + 1 >= len(filas):
                continue
            y = (filas[fila] + filas[fila + 1]) / 2
            if inicio <= y <= final:
                posiciones.add((x, y))
        # Los iconos ya se mueven con Canvas. Cambiar solo los que entran o salen.
        for punto in self._iconos_visibles.keys() - posiciones:
            lienzo.delete(self._iconos_visibles.pop(punto))
        for punto in posiciones - self._iconos_visibles.keys():
            self._iconos_visibles[punto] = lienzo.create_image(
                *punto, image=self._icono_bajar, tags=('conxml_bajar',))
        if posiciones:
            lienzo.tag_raise('conxml_bajar')
