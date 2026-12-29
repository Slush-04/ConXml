"""Ventana principal de ConXml: navegación por secciones, tareas en segundo plano."""
from __future__ import annotations

import queue
import logging
import sys
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image, ImageTk

from conxml.boveda import inicializar_boveda
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml import __version__, estado_local
from conxml.diagnostico import registrar_inicio, mostrar_error_fatal
from conxml.respaldos import respaldo_automatico
from conxml.ui import responsive as resp
from conxml.ui import theme as th
from conxml.ui.scroll import PaginaDesplazable
from conxml.ui.pantalla_admin import (
    MODO_CFDI40,
    MODO_NOMINA,
    MODO_PAGOS,
    PantallaAdministracion,
)
from conxml.ui.pantalla_ajustes import PantallaAjustes
from conxml.ui.pantalla_boveda import PantallaBoveda
from conxml.ui.pantalla_clientes import PantallaClientes, leer_clientes
from conxml.ui.pantalla_descargas import PantallaDescargas
from conxml.ui.pantalla_resumen import PantallaResumen
from conxml.ui.iconos import Icono, icono
from conxml.ui.actualizaciones import Actualizaciones
from conxml.ui.inicio import PantallaInicio
from conxml.ui.introduccion import mostrar_introduccion
from conxml.ui.ubicacion_datos import preparar_ubicacion, ubicacion_lista

TRAMITES = {
    "opinion": "Opinión 32-D",
    "constancia": "Constancia fiscal",
    "vencimientos": "Certificados digitales",
    "buzon": "Buzón Tributario",
}

SECCIONES = [
    ("admin_xml", "COMPROBANTES", [
        ("descargas", "Descargas SAT"),
        ("admin40", "Facturas XML 4.0"),
        ("cotejo", "Conciliación SAT"),
        ("pagos", "Pagos-PPD"),
        ("nomina", "Nóminas"),
        ("diot", "Reporte DIOT"),
    ]),
    ("servicios", "SERVICIOS", list(TRAMITES.items())),
    ("sistema", "SISTEMA", [
        ("clientes", "Cambiar cliente"),
        ("ajustes", "Configuración"),
        ("ayuda", "Ayuda"),
    ]),
]

NOMBRE_ICONO = "logo_conxml"

# Textos completos y breves del sidebar (compacto legible, no solo emojis).
ANCHO_ICONOS = 60
TEXTO_NAV_COMPLETO = {
    **TRAMITES,
    "descargas": "Descargas SAT",
    "resumen": "Resumen",
    "admin40": "Facturas XML 4.0",
    "cotejo": "Conciliación SAT",
    "pagos": "Pagos-PPD",
    "nomina": "Nóminas",
    "diot": "Reporte DIOT",
    "ajustes": "Configuración",
    "clientes": "Cambiar cliente",
    "boveda": "Bóveda de XML",
    "ayuda": "Ayuda",
}
TEXTO_NAV_BREVE = {
    "buzon": "Buzón",
    "vencimientos": "Certificados",
    "opinion": "32-D", "constancia": "Constancia",
    "descargas": "Descargas",
    "resumen": "Resumen",
    "admin40": "Facturas\nXML 4.0",
    "cotejo": "Conciliación SAT",
    "pagos": "Pagos-PPD",
    "nomina": "Nóminas",
    "diot": "DIOT",
    "ajustes": "Ajustes",
    "clientes": "Cliente",
    "boveda": "Bóveda",
    "ayuda": "Ayuda",
}
TITULO_GRUPO_COMPLETO = {
    "servicios": "SERVICIOS",
    "admin_xml": "COMPROBANTES",
    "sistema": "SISTEMA",
}
TITULO_GRUPO_BREVE = {
    "admin_xml": "XML",
    "sistema": "SISTEMA",
}


class LogoLateral(Icono):
    def __init__(self, master, ruta):
        with Image.open(ruta) as imagen:
            super().__init__(imagen.copy(), (22, 22), master)


def _ruta_icono(extension: str) -> Path | None:
    """Localiza el icono tanto en desarrollo como dentro del .exe de PyInstaller."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", "."))
    else:
        base = Path(__file__).resolve().parent
    ruta = base / "assets" / f"{NOMBRE_ICONO}.{extension}"
    return ruta if ruta.is_file() else None


def _aplicar_icono(raiz: ctk.CTk) -> None:
    """Icono nítido en barra de tareas: iconphoto con PNG grande (issue #2790 de CTk)."""
    ruta_png = _ruta_icono("png")
    ruta_ico = _ruta_icono("ico")
    try:
        if ruta_png is not None:
            if sys.platform == "win32":
                # Ofrecer tamaños de barra de título y de tareas para cada DPI.
                with Image.open(ruta_png) as original:
                    fotos = [
                        ImageTk.PhotoImage(original.resize((n, n), Image.Resampling.LANCZOS), master=raiz)
                        for n in (512, 256, 64, 48, 40, 32, 24, 20, 16)
                    ]
                raiz.wm_iconbitmap()
                raiz.iconphoto(True, *fotos)
                raiz._icono_conxml = fotos
                return
            foto = tk.PhotoImage(file=str(ruta_png), master=raiz)
            raiz._icono_conxml = foto
            raiz.wm_iconbitmap()
            raiz.iconphoto(True, foto)
            return
        if ruta_ico is not None:
            raiz.wm_iconbitmap(str(ruta_ico))
            raiz.tk.call("wm", "iconbitmap", raiz._w, "-default", str(ruta_ico))
    except tk.TclError:
        pass


class ConXmlApp(ctk.CTkFrame):
    def __init__(self, master: ctk.CTk, cliente_actual: str | None = None) -> None:
        th.configurar_ctk()
        th.configurar_tablas(master)
        super().__init__(master, fg_color=th.FONDO, corner_radius=0)
        self.master = master
        try:
            import PIL.ImageTk
            PIL.ImageTk._default_root = master
        except Exception:
            pass
        try:
            import tkinter as tk
            tk._default_root = master
        except Exception:
            pass
        from conxml.ui.seguimiento_metadatos import SeguimientoMetadatos
        self.seguimiento_metadatos = SeguimientoMetadatos(self)
        self.db_path = Config().db_path
        self._cola: queue.Queue = queue.Queue()
        self._progreso_lock = threading.Lock()
        self._progreso_en_cola = False
        self._progreso_reciente: tuple[int, int] | None = None
        self._ocupada = False
        self._operacion_texto = ""
        self._operacion_pantalla = None
        self._cierre_solicitado = False
        sesion = estado_local.cargar().get('sesion', {})
        self._detalles_visibles = sesion.get('detalles_visibles', False)
        # Estado adaptable (no recrea tablas ni pierde selección/datos).
        self.avisos_fiscales = {}
        self._ancho_compacto = False
        self._alto_compacto = False
        self._detalles_ocultos_por_altura = False
        self._resize_after: str | None = None
        self._sidebar_visible = True
        self.cliente_actual: str | None = cliente_actual
        master.title("ConXml — Gestor CFDI")
        try:
            master.geometry(resp.geometria_inicial(master))
        except Exception:
            master.geometry("1020x680")
        escala = resp.escalado_widget(master, ventana=True)
        _, _, ancho_util, alto_util = resp.area_util(master)
        master.minsize(min(resp.MIN_ANCHO, max(1, int(ancho_util / escala - 40))),
                       min(resp.MIN_ALTO, max(1, int(alto_util / escala - 60))))
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        self.grid(sticky="nsew", padx=0, pady=0)
        self.columnconfigure(0, weight=0, minsize=resp.ANCHO_SIDEBAR)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=0)
        self.rowconfigure(1, weight=1)

        # Panel lateral
        self._panel_lateral = ctk.CTkFrame(
            self,
            width=resp.ANCHO_SIDEBAR,
            fg_color=th.FONDO_SIDEBAR,
            corner_radius=0,
            border_width=0,
        )
        self._panel_lateral.grid(row=1, column=0, sticky="nsew")
        self._panel_lateral.grid_propagate(False)

        self._cabecera_lateral = ctk.CTkFrame(self, width=resp.ANCHO_SIDEBAR,
                                            height=68, fg_color=th.FONDO_SIDEBAR, corner_radius=0)
        self._cabecera_lateral.grid(row=0, column=0, sticky="nsew")
        self._cabecera_lateral.pack_propagate(False)
        self._logo_lateral = None
        ruta_logo = _ruta_icono("png")
        if ruta_logo is not None:
            try:
                self._logo_lateral = LogoLateral(self._cabecera_lateral, ruta_logo)
            except Exception:
                self._logo_lateral = None
        self._marca_lateral = ctk.CTkLabel(
            self._cabecera_lateral, text=" CONXML", image=self._logo_lateral,
            compound="left", padx=0,
            text_color=th.SIDEBAR_TEXTO_ACTIVO,
            font=(th.FUENTE, 18, "bold"),
        )
        self._marca_lateral.pack(side="left", padx=(16, 0))
        self._lbl_subtitulo = ctk.CTkLabel(
            self._panel_lateral, text="Gestor CFDI del despacho",
            text_color=th.SIDEBAR_TEXTO,
            font=(th.FUENTE, th.TAM_NOTA),
        )
        self._lbl_subtitulo.pack(anchor="w", padx=16, pady=(0, 20))

        self._marco_cliente = ctk.CTkFrame(
            self._panel_lateral, fg_color=th.FONDO_ENTRADA, corner_radius=th.RADIO_PANEL
        )
        self._marco_cliente.pack(fill="x", padx=10, pady=(0, 14))
        ctk.CTkLabel(
            self._marco_cliente, text="CLIENTE ACTIVO", text_color=th.SIDEBAR_TEXTO,
            font=(th.FUENTE, th.TAM_NOTA, "bold"), anchor="w",
        ).pack(anchor="w", padx=10, pady=(7, 0))
        self._lbl_cliente = ctk.CTkLabel(
            self._marco_cliente, text="Selecciona un cliente",
            text_color=th.SIDEBAR_TEXTO_ACTIVO, font=(th.FUENTE, th.TAM_NOTA, "bold"),
            anchor="w", justify="left", wraplength=190,
        )
        self._lbl_cliente.pack(anchor="w", fill="x", padx=10, pady=(1, 8))
        self._indicador_firma = ctk.CTkLabel(
            self._marco_cliente, text="●  e.firma activa", text_color=th.VERDE,
            font=(th.FUENTE, 11), height=15, anchor="w",
        )

        # Navegación desplazable; el pie reserva espacio para actualizar.
        self._zona_nav = PaginaDesplazable(
            self._panel_lateral, fg_color=th.FONDO_SIDEBAR, corner_radius=0
        )
        self._zona_nav.pack(fill="both", expand=True, padx=4)
        self._nav = ctk.CTkFrame(self._zona_nav, fg_color="transparent")
        self._nav.pack(fill="x")
        self._nav.columnconfigure(0, minsize=4)
        self._nav.columnconfigure(1, weight=1)

        self._botones: dict[str, ctk.CTkButton] = {}
        self._indicadores: dict[str, ctk.CTkFrame] = {}

        # Botón Resumen
        resumen_indicator = ctk.CTkFrame(
            self._nav, width=4, height=32, fg_color="transparent", corner_radius=2
        )
        resumen_indicator.grid(row=0, column=0, sticky="ns", padx=(4, 0), pady=1)

        boton_resumen = self._crear_boton_nav(
            self._nav, "Resumen", lambda: self.navegar("resumen")
        )
        boton_resumen.grid(row=0, column=1, sticky="ew", padx=(0, 6), pady=1)
        self._botones["resumen"] = boton_resumen
        self._indicadores["resumen"] = resumen_indicator

        boveda_indicator = ctk.CTkFrame(
            self._nav, width=4, height=32, fg_color="transparent", corner_radius=2
        )
        boveda_indicator.grid(row=1, column=0, sticky="ns", padx=(4, 0), pady=1)
        boton_boveda = self._crear_boton_nav(self._nav, "Bóveda de XML", lambda: self.navegar("boveda"))
        boton_boveda.grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=1)
        self._botones["boveda"] = boton_boveda
        self._indicadores["boveda"] = boveda_indicator

        self._grupos: dict[str, dict] = {}
        self._grupo_de: dict[str, str] = {}
        fila = 2
        for clave_grupo, titulo, hijos in SECCIONES:
            boton_grupo = ctk.CTkButton(
                self._nav,
                text=f"▾ {titulo}",
                command=lambda g=clave_grupo: self._alternar_grupo(g),
                fg_color="transparent",
                hover_color=th.SIDEBAR_HOVER,
                text_color=th.SIDEBAR_TEXTO,
                anchor="w",
                corner_radius=th.RADIO_GRUPO,
                font=(th.FUENTE, th.TAM_NOTA, "bold"),
                height=28,
            )
            boton_grupo.grid(row=fila, column=0, columnspan=2, sticky="ew", padx=4, pady=(12, 2))
            fila += 1

            for clave, texto in hijos:
                indicator = ctk.CTkFrame(
                    self._nav, width=4, height=32, fg_color="transparent", corner_radius=2
                )
                indicator.grid(row=fila, column=0, sticky="ns", padx=(4, 0), pady=1)

                if clave == "clientes":
                    comando = self.cambiar_cliente
                elif clave == "ayuda":
                    comando = self.mostrar_ayuda
                else:
                    comando = lambda c=clave: self.navegar(c)
                sub = self._crear_boton_nav(self._nav, texto, comando)
                sub.grid(row=fila, column=1, sticky="ew", padx=(0, 6), pady=1)

                self._botones[clave] = sub
                self._indicadores[clave] = indicator
                self._grupo_de[clave] = clave_grupo
                fila += 1

            self._grupos[clave_grupo] = {
                "boton": boton_grupo,
                "hijos": [c for c, _ in hijos],
                "abierto": True,
                "titulo": titulo,
            }

        self._ayuda_nav = ctk.CTkLabel(self, fg_color=th.SIDEBAR_TEXTO_ACTIVO,
                                         text_color=th.FONDO_SIDEBAR, corner_radius=5, padx=10)
        for clave, boton in self._botones.items():
            boton.configure(image=icono(clave, th.SIDEBAR_TEXTO), compound="left", border_spacing=10)
            boton.bind("<Enter>", lambda _, k=clave: self._mostrar_ayuda_nav(k))
            boton.bind("<Leave>", lambda _: self._ayuda_nav.place_forget())

        # Área de contenido
        self._contenido = ctk.CTkFrame(self, fg_color=th.FONDO, corner_radius=0)
        self._contenido.grid(row=0, column=1, sticky="nsew", rowspan=2)

        self._estado_operacion = ctk.CTkFrame(self, fg_color=th.FONDO_ENTRADA, corner_radius=0)
        self._estado_operacion.grid(row=2, column=1, sticky="ew")
        self._estado_operacion.columnconfigure(0, weight=1)
        self._texto_operacion = ctk.CTkLabel(self._estado_operacion, text="", anchor="w")
        self._texto_operacion.grid(row=0, column=0, sticky="ew", padx=12, pady=4)
        self._progreso_operacion = ctk.CTkProgressBar(self._estado_operacion, mode="indeterminate", height=5)
        self._progreso_operacion.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        self._estado_operacion.grid_remove()

        self._pantallas: dict[str, ctk.CTkFrame | tk.Frame | None] = {}
        self._pantallas["clientes"] = PantallaClientes(self._contenido, self)
        self._pantallas["resumen"] = PantallaResumen(self._contenido, self)
        self._pantallas["boveda"] = PantallaBoveda(self._contenido, self)
        self._pantallas["descargas"] = PantallaDescargas(self._contenido, self)
        # Las tablas administrativas se crean al abrir cada sección por primera vez.
        self._pantallas.update(dict.fromkeys(TRAMITES))
        self._pantallas["admin40"] = None
        self._pantallas["cotejo"] = None
        self._pantallas["pagos"] = None
        self._pantallas["nomina"] = None
        self._pantallas["ajustes"] = PantallaAjustes(self._contenido, self)
        # La pantalla inicial activa se define al llamar a navegar("resumen")

        # El control permanece en la cabecera lateral al contraer la navegación.
        self._icono_menu = icono("menu", th.SIDEBAR_TEXTO_ACTIVO)
        self._btn_sidebar = ctk.CTkButton(
            self._cabecera_lateral,
            text="",
            image=self._icono_menu,
            width=36,
            height=30,
            fg_color="transparent",
            hover_color=th.SIDEBAR_HOVER,
            text_color=th.SIDEBAR_TEXTO_ACTIVO,
            border_width=0,
            corner_radius=5,
            font=(th.FUENTE, th.TAM_NOTA, "bold"),
            command=self.alternar_sidebar,
        )
        self._btn_sidebar.pack(side="right", padx=8)

        master.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        master.bind("<Escape>", self._restaurar_tabla)
        self._poll_after = self.after(80, self._procesar_cola)
        self._pantalla_actual: ctk.CTkFrame | tk.Frame | None = None
        from conxml.ui.control_fiscal import ControlFiscal
        self.control_fiscal = ControlFiscal(self)
        clave_inicial = sesion.get('pantalla', 'resumen')
        if clave_inicial not in self._pantallas or clave_inicial == 'clientes':
            clave_inicial = 'resumen'
        self.navegar(clave_inicial if self.cliente_actual else 'clientes', primero=True)
        self.mostrar_detalles(self._detalles_visibles, forzar=True)
        if self.cliente_actual:
            inicializar_boveda(Config(), self.cliente_actual)
        self._actualizar_cliente_sidebar()
        # Adaptación al tamaño de ventana: debounce + filtrado de hijos.
        try:
            master.bind("<Configure>", self._al_configurar_ventana, add="+")
        except Exception:
            pass
        self.after(250, self._aplicar_responsive_inicial)
        self.actualizaciones = Actualizaciones(self)

    def mostrar_ayuda(self) -> None:
        ventana = ctk.CTkToplevel(self.master)
        ventana.title(f"ConXml {__version__} — Ayuda")
        ventana.geometry("510x260")
        ventana.resizable(False, False)
        ventana.configure(fg_color=th.FONDO)
        ventana.transient(self.master)
        ctk.CTkLabel(ventana, text="Empieza con ConXml", text_color=th.TEXTO,
                     font=(th.FUENTE, 24, "bold")).pack(padx=28, pady=(30, 16), anchor="w")
        ctk.CTkLabel(ventana, text="Elige un cliente, carga tus XML y consulta o exporta.",
                     text_color=th.TEXTO_SECUNDARIO, wraplength=445, justify="left",
                     font=(th.FUENTE, th.TAM_BODY)).pack(padx=28, anchor="w")

        def ver_intro():
            ventana.destroy()
            if not mostrar_introduccion(self.master):
                messagebox.showinfo("Introducción de ConXml",
                                    "No se pudo abrir el reproductor local de la introducción.",
                                    parent=self.master)

        def reportar():
            from conxml.ui.reportes import FormularioReporte
            ventana.destroy()
            FormularioReporte(self.master)

        acciones = ctk.CTkFrame(ventana, fg_color="transparent")
        acciones.pack(padx=28, pady=24, anchor="w")
        ctk.CTkButton(acciones, text="Ver introducción", command=ver_intro,
                      fg_color=th.ACCION, hover_color=th.ACCION_HOVER,
                      font=(th.FUENTE, th.TAM_BODY), height=38).pack(side="left")
        ctk.CTkButton(acciones, text="Reportar un problema", command=reportar,
                      fg_color=th.ACCION, hover_color=th.ACCION_HOVER,
                      font=(th.FUENTE, th.TAM_BODY), height=38).pack(side="left", padx=(12, 0))
        ventana.after(100, ventana.lift)

    def actualizar_cotejo(self):
        from conxml.conciliacion import aviso
        estado = aviso(self.db_path, self.cliente_actual)
        self.avisos_fiscales["cotejo"] = sum(estado[1:]) if estado else 0
        self.actualizar_avisos_fiscales()

    def _mostrar_ayuda_nav(self, clave):
        if self.sidebar_visible:
            return
        boton = self._botones[clave]
        cantidad = self.avisos_fiscales.get(clave)
        texto = TEXTO_NAV_COMPLETO[clave] + (f" ({cantidad})" if cantidad else "")
        y = boton.winfo_rooty() - self.winfo_rooty() + boton.winfo_height() / 2
        self._ayuda_nav.configure(text=texto)
        self._ayuda_nav.place(x=self.ancho_sidebar + 6, rely=y / max(1, self.winfo_height()), anchor="w")
        self._ayuda_nav.lift()

    def actualizar_avisos_fiscales(self):
        if not self.sidebar_visible:
            return
        grupo = self._grupos.get("servicios")
        if grupo and not grupo["abierto"]:
            grupo["boton"].configure(text=f"▸ {self._titulo_grupo('servicios')}")
        etiquetas = TEXTO_NAV_BREVE if self._ancho_compacto else TEXTO_NAV_COMPLETO
        for clave, cantidad in self.avisos_fiscales.items():
            texto = etiquetas[clave] + (f" ({cantidad})" if cantidad else "")
            if self._botones[clave].cget("text") != texto:
                self._botones[clave].configure(text=texto)

    def _crear_boton_nav(self, parent, texto: str, comando) -> ctk.CTkButton:
        boton = ctk.CTkButton(
            parent,
            text=texto,
            command=comando,
            fg_color="transparent",
            hover_color=th.SIDEBAR_HOVER,
            text_color=th.SIDEBAR_TEXTO,
            anchor="w",
            corner_radius=th.RADIO_GRUPO,
            font=(th.FUENTE, th.TAM_H3),
            height=38,
        )
        return boton

    def _alternar_grupo(self, clave_grupo: str) -> None:
        grupo = self._grupos[clave_grupo]
        grupo["abierto"] = not grupo["abierto"]
        for clave in grupo["hijos"]:
            if grupo["abierto"]:
                self._botones[clave].grid()
                self._indicadores[clave].grid()
            else:
                self._botones[clave].grid_remove()
                self._indicadores[clave].grid_remove()
        titulo = self._titulo_grupo(clave_grupo)
        grupo["boton"].configure(
            text=f"{'▾' if grupo['abierto'] else '▸'} {titulo}"
        )

    def _expandir_grupo(self, clave_grupo: str) -> None:
        grupo = self._grupos[clave_grupo]
        if not grupo["abierto"]:
            grupo["abierto"] = True
            for clave in grupo["hijos"]:
                self._botones[clave].grid()
                self._indicadores[clave].grid()
            grupo["boton"].configure(text=f"▾ {self._titulo_grupo(clave_grupo)}")

    def _titulo_grupo(self, clave_grupo: str) -> str:
        base = TITULO_GRUPO_COMPLETO.get(clave_grupo, clave_grupo)
        if self._ancho_compacto:
            base = TITULO_GRUPO_BREVE.get(clave_grupo, base)
        avisos = self.avisos_fiscales.get("buzon", 0)
        if clave_grupo == "servicios" and avisos and not self._grupos[clave_grupo]["abierto"]:
            return f"{base} · Buzón ({avisos})"
        return base

    def _restaurar_tabla(self, _event=None):
        pantalla = self._pantalla_actual
        if getattr(pantalla, "_tabla_ampliada", False):
            pantalla.al_ocultar()
            return "break"

    def _crear_pantalla(self, clave: str) -> ctk.CTkFrame | tk.Frame:
        pantalla = self._pantallas.get(clave)
        if pantalla is not None:
            return pantalla
        if clave == "buzon":
            from conxml.ui.pantalla_buzon import PantallaBuzon
            self._pantallas[clave] = PantallaBuzon(self._contenido, self)
            return self._pantallas[clave]
        if clave == "vencimientos":
            from conxml.ui.pantalla_fiscal import PantallaVencimientos
            self._pantallas[clave] = PantallaVencimientos(self._contenido, self)
            return self._pantallas[clave]
        if clave in TRAMITES:
            from conxml.ui.pantalla_servicios import PantallaServicio
            self._pantallas[clave] = PantallaServicio(self._contenido, self, clave)
            return self._pantallas[clave]
        if clave == "cotejo":
            from conxml.ui.pantalla_conciliacion import PantallaConciliacion
            self._pantallas[clave] = PantallaConciliacion(self._contenido, self)
            return self._pantallas[clave]
        if clave == "diot":
            from conxml.ui.pantalla_diot import PantallaDiot
            self._pantallas[clave] = PantallaDiot(self._contenido, self)
            return self._pantallas[clave]
        modos = {
            "admin40": MODO_CFDI40,
            "pagos": MODO_PAGOS,
            "nomina": MODO_NOMINA,
        }
        if clave not in modos:
            raise KeyError(f"Sección desconocida: {clave}")
        pantalla = PantallaAdministracion(self._contenido, self, modo=modos[clave])
        self._pantallas[clave] = pantalla
        return pantalla

    def navegar(self, clave: str, primero: bool = False) -> None:
        destino_ajustes = {"respaldos": "respaldos", "programacion_sat": "programacion"}.get(clave)
        if destino_ajustes:
            clave = "ajustes"
        if clave == "certificados":
            clave = "vencimientos"
        pantalla_nueva = self._crear_pantalla(clave)
        anterior = self._pantalla_actual
        if anterior is not None and anterior is not pantalla_nueva:
            al_ocultar = getattr(anterior, "al_ocultar", None)
            if callable(al_ocultar):
                al_ocultar()
        self._clave_pantalla = clave
        if clave in self._grupo_de:
            self._expandir_grupo(self._grupo_de[clave])

        for k, boton in self._botones.items():
            boton.configure(
                fg_color="transparent", text_color=th.SIDEBAR_TEXTO,
                image=icono(k, th.SIDEBAR_TEXTO),
                font=(th.FUENTE, th.TAM_H3),
            )
            if k in self._indicadores:
                self._indicadores[k].configure(fg_color="transparent")

        if clave in self._botones:
            self._botones[clave].configure(
                fg_color=th.SIDEBAR_ACTIVO, text_color=th.SIDEBAR_TEXTO_ACTIVO,
                image=icono(clave, th.SIDEBAR_ACENTO),
                font=(th.FUENTE, th.TAM_H3, "bold"),
            )
            if clave in self._indicadores:
                self._indicadores[clave].configure(fg_color=th.SIDEBAR_ACENTO)

        for p in self._pantallas.values():
            if p is not None:
                if p is self._pantalla_actual and hasattr(p, "al_ocultar"):
                    p.al_ocultar()
                p.place_forget()
        self._pantalla_actual = pantalla_nueva
        self._pantalla_actual.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._pantalla_actual.tkraise()
        self.actualizar_cotejo()
        if hasattr(self._pantalla_actual, "al_mostrar"):
            self._pantalla_actual.al_mostrar()
        if destino_ajustes:
            pantalla_nueva.mostrar_seccion(destino_ajustes)
        if hasattr(self._pantalla_actual, "al_alternar_detalles"):
            self._pantalla_actual.al_alternar_detalles(self._detalles_visibles)
        # La pantalla usa tkraise(); volver a elevar el control mantiene
        # accesible el botón de menú en todas las vistas.
        try:
            self._btn_sidebar.lift()
        except Exception:
            pass
        if not primero:
            self.guardar_sesion()

    def seleccionar_cliente(self, clave: str) -> None:
        """Fija el cliente de trabajo y entra al resumen principal."""
        self.seguimiento_metadatos.detener()
        self.cliente_actual = clave
        inicializar_boveda(Config(), clave)
        self._actualizar_cliente_sidebar()
        self.navegar("resumen")

    def _actualizar_cliente_sidebar(self) -> None:
        cliente = None
        texto = self.cliente_actual or "Selecciona un cliente"
        if self.cliente_actual:
            try:
                with Catalogo(self.db_path) as catalogo:
                    cliente = catalogo.obtener_cliente(self.cliente_actual)
                if cliente:
                    texto = cliente["nombre"]
            except Exception:
                pass
        descargas = self._pantallas.get("descargas")
        if descargas:
            descargas.actualizar_indicador(cliente["rfc"] if cliente else "")
        try:
            self._lbl_cliente.configure(text=texto)
        except Exception:
            pass

    def cambiar_cliente(self) -> None:
        self._selector_clientes = _mostrar_selector_clientes(
            self.master,
            self.seleccionar_cliente,
            self.db_path,
        )

    @property
    def detalles_visibles(self) -> bool:
        return self._detalles_visibles

    @property
    def sidebar_compacto(self) -> bool:
        return self._ancho_compacto

    @property
    def baja_altura(self) -> bool:
        return self._alto_compacto

    @property
    def ancho_sidebar(self) -> int:
        try:
            return int(self._panel_lateral.cget("width"))
        except Exception:
            return resp.ANCHO_SIDEBAR if not self._ancho_compacto else resp.ANCHO_SIDEBAR_COMPACTO

    @property
    def sidebar_visible(self) -> bool:
        return self._sidebar_visible

    def alternar_sidebar(self) -> None:
        """Alterna entre navegación con etiquetas y solo iconos."""
        self._sidebar_visible = not self._sidebar_visible
        self._panel_lateral.pack_propagate(self._sidebar_visible)
        self._ayuda_nav.place_forget()
        if self.sidebar_visible:
            self._marca_lateral.pack(side="left", padx=(16, 0), before=self._btn_sidebar)
            self._btn_sidebar.configure(image=self._icono_menu, text="")
        else:
            self._marca_lateral.pack_forget()
            self._btn_sidebar.configure(image=self._logo_lateral, text="" if self._logo_lateral else "CX")
        self._btn_sidebar.pack_configure(padx=8 if self.sidebar_visible else 12)
        if self.actualizaciones is not None:
            self.actualizaciones.actualizar_boton()
        self._aplicar_sidebar(self._ancho_compacto)
        self.after_idle(self._aplicar_responsive_inicial)

    def alternar_detalles(self) -> None:
        self._detalles_ocultos_por_altura = False
        self.mostrar_detalles(not self._detalles_visibles)

    def mostrar_detalles(self, visible: bool, forzar: bool = False) -> None:
        """Muestra u oculta los resúmenes de operación dentro de cada pantalla."""
        if not forzar and visible == self._detalles_visibles:
            return
        self._detalles_visibles = visible
        for pantalla in self._pantallas.values():
            if pantalla is not None and hasattr(pantalla, "al_alternar_detalles"):
                pantalla.al_alternar_detalles(visible)

    # ── Interfaz adaptable ──────────────────────────────────────────────

    def _al_configurar_ventana(self, event) -> None:
        # Filtrar eventos de hijos: solo la ventana raíz redimensiona el layout.
        if getattr(event, "widget", None) is not self.master:
            return
        if self._resize_after is not None:
            try:
                self.after_cancel(self._resize_after)
            except Exception:
                pass
        try:
            self._resize_after = self.after(resp.RETARDO_DEBOUNCE_MS, self._aplicar_responsive_inicial)
        except Exception:
            self._resize_after = None

    def _aplicar_responsive_inicial(self) -> None:
        self._resize_after = None
        try:
            escala = resp.escalado_widget(self.master)
            ancho = int(self.master.winfo_width() / escala)
            alto = int(self.master.winfo_height() / escala)
        except Exception:
            return
        # Al arrancar, winfo puede devolver 1x1 antes del primer layout.
        if ancho <= 1 or alto <= 1:
            try:
                self.after(250, self._aplicar_responsive_inicial)
            except Exception:
                pass
            return
        self.aplicar_responsive(ancho, alto)

    def aplicar_responsive(self, ancho: int, alto: int) -> None:
        """Adapta sidebar y totales sin recrear tablas ni perder datos."""
        try:
            ancho = int(ancho)
            alto = int(alto)
        except Exception:
            return
        estrecha = resp.debe_usar_sidebar_compacto(ancho)
        baja = resp.debe_usar_modo_baja_altura(alto)
        if estrecha != self._ancho_compacto:
            self._ancho_compacto = estrecha
            self._aplicar_sidebar(estrecha)
        if baja != self._alto_compacto:
            self._alto_compacto = baja
            self._aplicar_modo_altura(baja)
        # Propagar modo compacto a las pantallas (márgenes, selector REP, etc.)
        for pantalla in self._pantallas.values():
            if pantalla is None:
                continue
            aplicar = getattr(pantalla, "aplicar_modo_compacto", None)
            if callable(aplicar):
                try:
                    aplicar(self._ancho_compacto, self._alto_compacto)
                except Exception:
                    pass

    def _aplicar_sidebar(self, compacto: bool) -> None:
        iconos = not self.sidebar_visible
        ancho = resp.ANCHO_SIDEBAR_COMPACTO if compacto else resp.ANCHO_SIDEBAR
        if iconos:
            ancho = ANCHO_ICONOS
        self.columnconfigure(0, weight=0, minsize=ancho)
        self._panel_lateral.configure(width=ancho)
        self._cabecera_lateral.configure(width=ancho)
        self._marca_lateral.configure(text="" if compacto else " CONXML")
        etiquetas = TEXTO_NAV_BREVE if compacto else TEXTO_NAV_COMPLETO
        for clave, boton in self._botones.items():
            boton.configure(text="" if iconos else etiquetas[clave],
                            anchor="center" if iconos else "w", border_spacing=2 if iconos else 10,
                            width=34 if iconos else 140)
            boton.grid_configure(padx=(0, 0 if iconos else 6))
        self.actualizar_avisos_fiscales()
        for clave, grupo in self._grupos.items():
            if iconos:
                grupo["boton"].grid_remove()
            else:
                marca = "▾" if grupo["abierto"] else "▸"
                grupo["boton"].configure(text=f"{marca} {self._titulo_grupo(clave)}")
                grupo["boton"].grid()
            for hijo in grupo["hijos"]:
                for widget in (self._botones[hijo], self._indicadores[hijo]):
                    if iconos or grupo["abierto"]:
                        widget.grid()
                    else:
                        widget.grid_remove()
        if compacto or iconos:
            self._lbl_subtitulo.pack_forget()
            self._marco_cliente.pack_forget()
        else:
            self._lbl_subtitulo.pack(anchor="w", padx=16, pady=(0, 20), before=self._zona_nav._parent_frame)
            self._marco_cliente.pack(fill="x", padx=10, pady=(0, 14), before=self._zona_nav._parent_frame)

    def _aplicar_modo_altura(self, baja: bool) -> None:
        if baja:
            if self._detalles_visibles:
                self._detalles_ocultos_por_altura = True
                self.mostrar_detalles(False)
        else:
            if self._detalles_ocultos_por_altura:
                self._detalles_ocultos_por_altura = False
                self.mostrar_detalles(True)

    def actualizar_resumen(self) -> None:
        self._pantallas["resumen"].actualizar_metricas()
        cotejo = self._pantallas.get("cotejo")
        if cotejo is not None and self._pantalla_actual is cotejo and cotejo.control_visible():
            cotejo.cargar("ver")

    def registro(self, texto: str) -> None:
        logger = logging.getLogger("conxml.ui")
        if texto.startswith("ERROR:") or "traceback" in texto.lower() or "exception" in texto.lower():
            logger.error("%s", texto)
        else:
            logger.info("%s", texto)

    def _encolar_progreso(self, actual: int, total: int) -> None:
        """Conserva el avance más reciente sin acumular eventos del worker."""
        with self._progreso_lock:
            if self._progreso_en_cola:
                self._progreso_reciente = (actual, total)
                return
            self._progreso_en_cola = True
        self._cola.put(("progreso", actual, total))

    def ejecutar(self, fn, al_terminar, texto: str, con_progreso: bool = False, al_error=None) -> bool:
        if self._ocupada:
            messagebox.showinfo(
                "Operación en curso",
                "Espera a que termine la operación actual antes de lanzar otra.",
                parent=self,
            )
            return False
        from conxml.licensing_client import get_client
        from conxml.licencias import LicenseError
        try:
            get_client().require()
        except LicenseError as exc:
            messagebox.showwarning("Licencia de ConXml", str(exc), parent=self)
            return False
        self._ocupada = True
        self._operacion_texto = texto
        self._operacion_pantalla = self._pantalla_actual
        self._texto_operacion.configure(text=texto)
        self._estado_operacion.grid()
        self._progreso_operacion.configure(mode="indeterminate")
        self._progreso_operacion.start()
        for pantalla in self._pantallas.values():
            if pantalla is None:
                continue
            for boton in getattr(pantalla, "botones", []):
                boton.configure(state="disabled")
        self.registro(f"==> {texto}")

        def trabajo() -> None:
            try:
                if con_progreso:
                    progreso = self._encolar_progreso
                    resultado = fn(progreso)
                else:
                    resultado = fn()
            except Exception as exc:
                from conxml.telemetria import report_error
                report_error('operation_failed', exc)
                self._cola.put(("error", traceback.format_exc(), al_error, exc))
                return
            self._cola.put(("listo", al_terminar, resultado))

        threading.Thread(target=trabajo, daemon=True).start()
        return True

    def _procesar_cola(self) -> None:
        try:
            procesados = 0
            while procesados < 32:
                item = self._cola.get_nowait()
                procesados += 1
                tipo = item[0]
                if tipo == "progreso":
                    with self._progreso_lock:
                        actual, total = self._progreso_reciente or item[1:3]
                        self._progreso_reciente = None
                        self._progreso_en_cola = False
                    if total > 0:
                        self._progreso_operacion.stop()
                        self._progreso_operacion.configure(mode="determinate")
                        self._progreso_operacion.set(min(1, max(0, actual / total)))
                        self._texto_operacion.configure(text=f"{self._operacion_texto} · {actual}/{total}" + (" · Se cerrará al terminar" if self._cierre_solicitado else ""))
                    pantalla = self._operacion_pantalla
                    if pantalla is not None and hasattr(pantalla, "on_progreso"):
                        pantalla.on_progreso(actual, total)
                    actualizaciones = getattr(self, "actualizaciones", None)
                    if actualizaciones is not None:
                        actualizaciones.on_progreso(actual, total)
                elif tipo == "error":
                    self._terminar_operacion()
                    actualizaciones = getattr(self, "actualizaciones", None)
                    atendido = actualizaciones.operacion_error(item[1]) if actualizaciones is not None else False
                    self.registro("ERROR:")
                    for linea in item[1].rstrip().splitlines():
                        self.registro(f"  {linea}")
                    if item[2] is not None:
                        item[2](item[3])
                    elif not atendido:
                        messagebox.showerror(
                            "Error", "Falló la operación. Consulta el archivo de diagnóstico para ver más detalles.",
                            parent=self,
                        )
                elif tipo == "listo":
                    self._terminar_operacion()
                    _, al_terminar, resultado = item
                    al_terminar(resultado)
                    try:
                        existe = self.winfo_exists()
                    except tk.TclError:
                        return
                    if not existe:
                        return
        except queue.Empty:
            pass
        except Exception as exc:
            from conxml.telemetria import report_error
            report_error('result_failed', exc)
            self.registro("ERROR: " + traceback.format_exc())
            messagebox.showerror("Error al mostrar resultado", "No se pudo mostrar el progreso o resultado de la operación. Consulta el diagnóstico.", parent=self)
        finally:
            try:
                if self.winfo_exists():
                    self._poll_after = self.after(80, self._procesar_cola)
                    if self._cierre_solicitado and not self._ocupada:
                        self._cierre_solicitado = False
                        self.after_idle(self._al_cerrar)
            except tk.TclError:
                pass

    def _terminar_operacion(self) -> None:
        self._ocupada = False
        self._progreso_operacion.stop()
        self._estado_operacion.grid_remove()
        self._operacion_pantalla = None
        for pantalla in self._pantallas.values():
            if pantalla is None:
                continue
            for boton in getattr(pantalla, "botones", []):
                boton.configure(state="normal")
            if hasattr(pantalla, "al_terminar_operacion"):
                pantalla.al_terminar_operacion()

    def _al_cerrar(self) -> None:
        buzon = self._pantallas.get("buzon")
        if buzon is not None and buzon.cancelar is not None:
            if messagebox.askyesno("Consulta del Buzón en curso",
                    "¿Detener la consulta y cerrar ConXml cuando termine la sesión actual?", parent=self):
                buzon.cancelar.set()
                self.after(250, self._esperar_cierre_buzon)
            return
        if self._ocupada:
            if messagebox.askyesno(
                "Operación en curso",
                f"Se está ejecutando: {self._operacion_texto}.\n\n¿Cerrar automáticamente cuando termine?",
                parent=self,
            ):
                self._cierre_solicitado = True
                self._texto_operacion.configure(text=f"{self._operacion_texto} · Se cerrará al terminar")
            return
        self.seguimiento_metadatos.detener()
        self.guardar_sesion()
        if estado_local.cargar().get('respaldo_al_cerrar', True):
            self.ejecutar(lambda: respaldo_automatico(Config().base), self._cerrar_con_respaldo, 'Guardando respaldo local antes de cerrar')
        else:
            self.master.destroy()

    def _esperar_cierre_buzon(self):
        buzon = self._pantallas.get("buzon")
        if buzon is not None and buzon.cancelar is not None:
            self.after(250, self._esperar_cierre_buzon)
        else:
            self._al_cerrar()

    def _cerrar_con_respaldo(self, resultado):
        if resultado.faltantes:
            messagebox.showwarning('Respaldo local', f'Se guardó el respaldo, pero {len(resultado.faltantes)} XML ya no están en su ubicación original. Los faltantes están registrados en el manifiesto del respaldo.', parent=self)
        self.master.destroy()

    def guardar_sesion(self):
        pantallas = {p.modo: p.estado_sesion() for p in self._pantallas.values() if p is not None and hasattr(p, 'estado_sesion')}
        estado_local.guardar({'sesion': {'cliente': self.cliente_actual, 'pantalla': getattr(self, '_clave_pantalla', 'resumen'), 'detalles_visibles': self._detalles_visibles, 'pantallas': pantallas}})

    def recargar_datos_locales(self):
        """Reconstruye las pantallas después de restaurar sin reescribir la sesión."""
        self.seguimiento_metadatos.detener()
        self.after_cancel(self._poll_after)
        if self._resize_after:
            self.after_cancel(self._resize_after)
        self.master.unbind('<Configure>')
        raiz = self.master
        self.destroy()
        cliente = estado_local.cargar().get("sesion", {}).get("cliente")
        if cliente:
            with Catalogo(Config().db_path) as cat:
                registro = cat.obtener_cliente(cliente)
                if not registro or not registro["activo"]:
                    cliente = None
        raiz._conxml_app = ConXmlApp(raiz, cliente_actual=cliente)


def _seleccionar_al_iniciar(raiz, abrir_programa, clientes=None):
    raiz.title("ConXml — Seleccionar cliente")
    resp.ajustar_dialogo(raiz, raiz, 920, 520, (640, 460))
    raiz.protocol("WM_DELETE_WINDOW", raiz.destroy)
    selector = PantallaClientes(
        raiz, app=None, on_selected=abrir_programa, db_path=Config().db_path
    )
    selector.pack(fill="both", expand=True)
    if clientes is None:
        selector.al_mostrar()
    else:
        selector.mostrar_clientes(clientes)
    raiz._selector_inicial = selector


def _preparar_clientes():
    config = Config()
    logging.getLogger("conxml").info("Ruta datos: %s", config.base)
    config.inicializar()
    return leer_clientes(config.db_path)


def _cargar_inicio(salida):
    """Prepara el catálogo en su propio hilo, sin retener objetos de Tk."""
    try:
        # None requiere elegir una carpeta o avisar que la unidad está ausente.
        salida.put(_preparar_clientes() if ubicacion_lista() else None)
    except Exception as exc:
        salida.put(exc)


def _iniciar_autorizado(raiz, abrir_programa):
    """LicenseView llama una sola vez por apertura, al conceder el acceso."""
    inicio = PantallaInicio(raiz)
    salida = queue.SimpleQueue()
    try:
        threading.Thread(target=_cargar_inicio, args=(salida,), name="conxml-inicio", daemon=True).start()
    except RuntimeError as exc:
        salida.put(exc)

    licencia = raiz._license_view

    def informar_error(exc):
        logging.getLogger("conxml").error("No se pudo preparar el selector de clientes", exc_info=exc)
        messagebox.showerror("Datos de ConXml", f"No se pudieron preparar los datos:\n{exc}")
        raiz.destroy()

    def elegir_carpeta():
        try:
            # La raíz aún está oculta. El diálogo debe abrirse por sí solo.
            if not preparar_ubicacion(None):
                raiz.destroy()
                return
            _seleccionar_al_iniciar(raiz, abrir_programa, _preparar_clientes())
            licencia.con_acceso(raiz.deiconify)
        except Exception as exc:
            informar_error(exc)

    def consultar():
        try:
            resultado = salida.get_nowait()
        except queue.Empty:
            raiz.after(40, consultar)
            return
        if isinstance(resultado, list):
            try:
                _seleccionar_al_iniciar(raiz, abrir_programa, resultado)
                raiz.update_idletasks()
            except Exception as exc:
                resultado = exc
        if isinstance(resultado, Exception):
            inicio.terminar(lambda: informar_error(resultado), sobre_selector=False)
        elif resultado is None:
            inicio.terminar(lambda: licencia.con_acceso(elegir_carpeta), sobre_selector=False)
        else:
            inicio.terminar(lambda: licencia.con_acceso(raiz.deiconify), sobre_selector=True)

    inicio.al_estabilizarse(raiz, consultar)


def main() -> None:
    registrar_inicio("GUI")
    logger = logging.getLogger("conxml")
    logger.info("Preparando instancia de interfaz")
    mutex = None
    if sys.platform == "win32":
        # Mismo mutex que el instalador: evita escribir datos con dos instancias
        # y que Setup sustituya ejecutables mientras ConXml sigue abierto.
        # Si el instalador o una instancia previa está cerrándose (p. ej. tras actualizar),
        # reintentamos brevemente antes de reportar conflicto de mutex.
        import ctypes
        import time
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.restype = ctypes.c_int

        adquirido = False
        for _ in range(25):
            mutex = kernel.CreateMutexW(None, False, 'ConXmlApplication')
            if not mutex:
                break
            if ctypes.get_last_error() != 183:
                adquirido = True
                break
            kernel.CloseHandle(mutex)
            mutex = None
            time.sleep(0.1)

        if not adquirido:
            mostrar_error_fatal('ConXml', 'ConXml ya está abierto. Cierra la otra ventana antes de continuar.')
            return
        logger.info("Mutex de aplicación adquirido")
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    try:
        logger.info("Configurando tema y creando ventana principal")
        th.configurar_ctk()
        raiz = ctk.CTk()
        raiz.withdraw()
        th.configurar_tablas(raiz)
        try:
            import PIL.ImageTk
            PIL.ImageTk._default_root = raiz
        except Exception:
            pass
        try:
            import tkinter as tk
            tk._default_root = raiz
        except Exception:
            pass
        raiz.configure(fg_color=th.FONDO)
        _aplicar_icono(raiz)
        def technical_callback_error(exc_type, exc_value, exc_tb):
            from conxml.telemetria import report_error
            report_error('ui_callback_failed', exc_value)
            tk.Tk.report_callback_exception(raiz, exc_type, exc_value, exc_tb)
        raiz.report_callback_exception = technical_callback_error
        logger.info("Ventana principal creada")

        def abrir_programa(clave: str) -> None:
            selector_inicial = getattr(raiz, "_selector_inicial", None)
            if selector_inicial is not None:
                try:
                    selector_inicial.destroy()
                except tk.TclError:
                    pass
                raiz._selector_inicial = None
            raiz.deiconify()
            logger.info("Construyendo interfaz principal")
            raiz._conxml_app = ConXmlApp(raiz, cliente_actual=clave)

        from conxml.ui.licencias import LicenseView
        raiz._license_view = LicenseView(raiz, lambda: raiz.after_idle(_iniciar_autorizado, raiz, abrir_programa))
        logger.info("Iniciando ciclo de eventos de Tk")
        raiz.mainloop()
    except Exception as exc:
        from conxml.telemetria import report_error
        report_error('startup_failed', exc)
        mostrar_error_fatal("Error al iniciar ConXml", f"Fallo durante la inicialización de la interfaz:\n{exc}")
        raise
    finally:
        from conxml.licensing_client import _client
        if _client:
            _client.close()


def _mostrar_selector_clientes(parent, on_selected, db_path, on_close=None):
    """Abre el catálogo de clientes como ventana modal reutilizable."""
    selector = ctk.CTkToplevel(parent)
    selector.title("ConXml — Seleccionar cliente")
    resp.ajustar_dialogo(selector, parent, 920, 520, (640, 460))
    selector.configure(fg_color=th.FONDO)
    _aplicar_icono(selector)
    selector.transient(parent)

    cerrado = False

    def cerrar() -> None:
        nonlocal cerrado
        if cerrado:
            return
        cerrado = True
        try:
            selector.grab_release()
        except tk.TclError:
            pass
        try:
            selector.destroy()
        finally:
            if on_close is not None:
                on_close()

    def seleccionar(clave: str) -> None:
        cerrar_sin_callback()
        on_selected(clave)

    def cerrar_sin_callback() -> None:
        nonlocal cerrado
        if cerrado:
            return
        cerrado = True
        try:
            selector.grab_release()
        except tk.TclError:
            pass
        selector.destroy()

    selector.protocol("WM_DELETE_WINDOW", cerrar)
    pantalla = PantallaClientes(selector, app=None, on_selected=seleccionar, db_path=db_path)
    pantalla.pack(fill="both", expand=True)
    pantalla.al_mostrar()
    try:
        # En macOS, un Toplevel cuyo padre está oculto puede nacer como
        # ``withdrawn``; mostrarlo explícitamente evita un proceso sin ventana.
        selector.deiconify()
        selector.grab_set()
        selector.focus_force()
    except tk.TclError:
        pass
    return selector
