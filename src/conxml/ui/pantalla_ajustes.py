"""Pantalla de ajustes y configuración del sistema."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, filedialog, simpledialog
from pathlib import Path

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml import estado_local
from conxml.archivos import abrir_local
from conxml.cifrado_respaldo import modo_respaldo
from conxml.respaldos import crear_respaldo, restaurar_respaldo, proteger_zip, retirar_zip
from conxml.ui import theme as th
from conxml.ui.iconos import icono
from conxml.ui.responsive import escalado_widget
from conxml.ui.scroll import PaginaDesplazable
from conxml.ui.periodicidad_sat import ConfiguracionPeriodicaSAT
from conxml.ui.widgets import (
    BotonPrimario, BotonSecundario, FilaInterruptor, PanelCard, ResumenOperacion,
    BarraAdaptable, texto_adaptable,
)


# Cada sección se crea una sola vez. La navegación únicamente cambia su visibilidad.
GRUPOS = (
    ("Este equipo", (
        ("general", "General", "ajustes"),
        ("almacenamiento", "Almacenamiento", "almacenamiento"),
        ("respaldos", "Respaldos", "recuperar"),
        ("descargas", "Descargas SAT", "descargas"),
    )),
    ("Cliente activo", (("programacion", "Programación SAT", "calendario"),)),
)


def _texto(padre, texto, *, titulo=False, color=None, **opciones):
    etiqueta = ctk.CTkLabel(
        padre, text=texto, anchor="w", justify="left", height=20,
        font=(th.FUENTE, th.TAM_H3, "bold") if titulo else (th.FUENTE, th.TAM_BODY),
        text_color=color or (th.TEXTO if titulo else th.TEXTO_SECUNDARIO),
        **opciones,
    )
    texto_adaptable(etiqueta, padre, margen=18 if "padx" in opciones else 2)
    return etiqueta


def _tarjeta(padre, **estilo):
    tarjeta = PanelCard(padre, **estilo)
    tarjeta.pack(fill="x", pady=(0, 12))
    interior = ctk.CTkFrame(tarjeta, fg_color="transparent")
    interior.pack(fill="x", padx=18, pady=16)
    return interior


def _separador(padre):
    ctk.CTkFrame(padre, height=1, fg_color=th.BORDE_SUAVE).pack(fill="x", pady=15)


class PantallaAjustes(ctk.CTkFrame):
    def __init__(self, parent: ctk.CTkFrame, app) -> None:
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.botones = []
        self._seccion = None
        self._compacto = None
        self._adaptacion_pendiente = None
        self._marco = ctk.CTkFrame(self, fg_color="transparent")
        self._marco.pack(fill="both", expand=True, padx=16, pady=16)
        self._marco.columnconfigure(1, weight=1)
        self._marco.rowconfigure(2, weight=1)

        ctk.CTkLabel(self._marco, text="Configuración", anchor="w",
                     font=(th.FUENTE, th.TAM_H1, "bold"), text_color=th.TEXTO).grid(
                         row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        self._crear_menu()

        # Solo se desplaza el formulario. El menú permanece al alcance en las secciones largas.
        panel = ctk.CTkFrame(self._marco, fg_color="transparent", width=1)
        panel.grid(row=2, column=1, sticky="nsew")
        self._titulo = ctk.CTkLabel(panel, text="", anchor="w", text_color=th.TEXTO,
                                    font=(th.FUENTE, 19, "bold"))
        self._titulo.pack(fill="x", pady=(0, 10))
        self._contenedor = PaginaDesplazable(panel, fg_color="transparent", corner_radius=0)
        self._contenedor.pack(fill="both", expand=True)
        self._secciones = {
            clave: ctk.CTkFrame(self._contenedor, fg_color="transparent")
            for clave in self._navegacion
        }
        preferencias = estado_local.cargar()
        self._crear_general(self._secciones["general"], preferencias)
        self._crear_almacenamiento(self._secciones["almacenamiento"])
        self._crear_respaldos(self._secciones["respaldos"], preferencias)
        self._crear_descargas(self._secciones["descargas"])
        self._periodicidad_sat = ConfiguracionPeriodicaSAT(self._secciones["programacion"], app)
        self._periodicidad_sat.pack(fill="x", pady=(0, 10))
        self.botones.extend(self._periodicidad_sat.botones)

        self.resumen = ResumenOperacion(self._contenedor)
        self._detalles_usados = False
        self.mostrar_seccion("general")
        tk.Misc.bind(self._marco, "<Configure>", self._programar_adaptacion, add="+")

    def _crear_menu(self):
        self._menu = PanelCard(self._marco)
        self._navegacion = {}
        self._iconos = {}
        self._opciones = {}
        for indice, (grupo, elementos) in enumerate(GRUPOS):
            if indice:
                ctk.CTkFrame(self._menu, height=1, fg_color=th.BORDE).pack(
                    fill="x", padx=16, pady=(10, 0))
            ctk.CTkLabel(self._menu, text=grupo.upper(), height=18, text_color=th.TEXTO_SECUNDARIO,
                         font=(th.FUENTE, 11, "bold")).pack(anchor="w", padx=18, pady=(13, 5))
            for clave, nombre, dibujo in elementos:
                self._iconos[clave] = (icono(dibujo, th.SIDEBAR_TEXTO, 17),
                                       icono(dibujo, th.PRIMARIO_TEXTO, 17))
                boton = ctk.CTkButton(
                    self._menu, text=nombre, anchor="w", compound="left", width=178,
                    height=40, corner_radius=7, border_spacing=10, fg_color="transparent",
                    text_color=th.SIDEBAR_TEXTO, hover_color=th.SIDEBAR_HOVER,
                    font=(th.FUENTE, th.TAM_BODY), image=self._iconos[clave][0],
                    command=lambda c=clave: self.mostrar_seccion(c),
                )
                boton.pack(fill="x", padx=8, pady=(1, 8 if clave == "programacion" else 2))
                self._navegacion[clave] = boton
                self._opciones[f"{grupo}  ·  {nombre}"] = clave

        self._selector = ctk.CTkOptionMenu(
            self._marco, values=list(self._opciones), height=36, dynamic_resizing=False,
            fg_color=th.PRIMARIO_FONDO, text_color=th.PRIMARIO_TEXTO,
            button_color=th.SIDEBAR_ACTIVO, button_hover_color=th.BORDE_CONTROL,
            font=(th.FUENTE, th.TAM_BODY, "bold"),
            command=lambda opcion: self.mostrar_seccion(self._opciones[opcion]),
        )

    def _programar_adaptacion(self, _evento):
        # Al cambiar de monitor Tk puede informar primero un tamaño provisional.
        if self._adaptacion_pendiente is None:
            self._adaptacion_pendiente = self.after_idle(self._adaptar_menu)

    def _adaptar_menu(self):
        self._adaptacion_pendiente = None
        escala = escalado_widget(self._marco)
        compacto = self._marco.winfo_width() / escala < 800 or self._marco.winfo_height() / escala < 390
        if compacto == self._compacto:
            return
        self._compacto = compacto
        # grid_forget evita que CTk vuelva a mostrar el control oculto al cambiar de escala.
        if compacto:
            self._menu.grid_forget()
            self._selector.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 10), pady=(0, 12))
        else:
            self._selector.grid_forget()
            self._menu.grid(row=2, column=0, sticky="nw", padx=(0, 18))

    def mostrar_seccion(self, clave: str) -> None:
        if self._seccion != clave:
            anterior = self._seccion
            if anterior is not None:
                self._secciones[anterior].pack_forget()
            self._seccion = clave
            self._titulo.configure(text=self._navegacion[clave].cget("text"))
            for nombre in (anterior, clave):
                if nombre is None:
                    continue
                activo = nombre == clave
                self._navegacion[nombre].configure(
                    fg_color=th.PRIMARIO_FONDO if activo else "transparent",
                    hover_color=th.PRIMARIO_FONDO if activo else th.SIDEBAR_HOVER,
                    text_color=th.PRIMARIO_TEXTO if activo else th.SIDEBAR_TEXTO,
                    image=self._iconos[nombre][int(activo)],
                    font=(th.FUENTE, th.TAM_BODY, "bold" if activo else "normal"),
                )
            self._selector.set(next(opcion for opcion, valor in self._opciones.items() if valor == clave))
            self._secciones[clave].pack(fill="x")
            self.al_alternar_detalles(self.app.detalles_visibles)
        self._contenedor._parent_canvas.yview_moveto(0)

    def mostrar_periodicidad_sat(self) -> None:
        self.mostrar_seccion("programacion")

    def _crear_general(self, panel, preferencias):
        contenido = _tarjeta(panel)
        self.sonido_inicio = tk.BooleanVar(self, value=preferencias.get("sonido_inicio", True))
        self.chk_sonido = FilaInterruptor(
            contenido, "Sonido de inicio", "Reproducir un sonido al abrir ConXml.",
            self.sonido_inicio,
            lambda: estado_local.guardar({"sonido_inicio": self.sonido_inicio.get()}),
        )
        self.chk_sonido.pack(fill="x")
        _separador(contenido)
        self.limpiar_al_leer = tk.BooleanVar(self, value=preferencias.get("limpiar_al_leer", False))
        self.chk_limpiar = FilaInterruptor(
            contenido, "Sustituir la selección del cliente al leer nuevas carpetas",
            "Al activarlo, los XML del nuevo lote sustituyen la selección del cliente. "
            "Los comprobantes anteriores se conservan en el catálogo.",
            self.limpiar_al_leer,
            lambda: estado_local.guardar({"limpiar_al_leer": self.limpiar_al_leer.get()}),
        )
        self.chk_limpiar.pack(fill="x")

    def _crear_almacenamiento(self, panel):
        contenido = _tarjeta(panel)
        _texto(contenido, "Base de datos local", titulo=True).pack(fill="x")
        self.lbl_db_path = _texto(contenido, str(getattr(self.app, "db_path", Config().db_path)),
                                  fg_color=th.FONDO_ENTRADA, corner_radius=6, padx=8, pady=7)
        self.lbl_db_path.pack(fill="x", pady=(8, 14))
        self._cifras = {}
        indicadores = ctk.CTkFrame(contenido, fg_color="transparent")
        indicadores.pack(fill="x")
        for i, (tabla, nombre) in enumerate((("comprobantes", "Comprobantes"), ("pagos", "Pagos"),
                                              ("errores", "Errores de lectura"))):
            indicadores.columnconfigure(i, weight=1, uniform="cifras")
            valor = ctk.CTkLabel(indicadores, text="—", anchor="w", text_color=th.TEXTO,
                                 font=(th.FUENTE, 19, "bold"))
            valor.grid(row=0, column=i, sticky="ew")
            self._cifras[tabla] = valor
            ctk.CTkLabel(indicadores, text=nombre, height=18, anchor="w",
                         text_color=th.TEXTO_SECUNDARIO, font=(th.FUENTE, th.TAM_NOTA)).grid(
                             row=1, column=i, sticky="ew")
        self.lbl_stats = _texto(contenido, "", color=th.ROJO)
        abrir = BotonSecundario(contenido, "Abrir datos locales", lambda: abrir_local(Config().base),
                                image=icono("boveda", th.TEXTO, 16))
        abrir.pack(anchor="w", pady=(14, 0))
        peligro = _tarjeta(panel, border_color="#EAC6CD")
        _texto(peligro, "Vaciar catálogo", titulo=True, color=th.ROJO).pack(fill="x")
        _texto(peligro, "Elimina los comprobantes, pagos y errores de lectura de todos los clientes "
                        "del catálogo.").pack(fill="x", pady=(3, 12))
        self.btn_vaciar = BotonSecundario(peligro, "Vaciar catálogo…", self._confirmar_limpieza,
                                          image=icono("papelera", th.ROJO, 16))
        self.btn_vaciar.configure(text_color=th.ROJO, border_color="#EAC6CD", hover_color=th.ROJO_FONDO)
        self.btn_vaciar.pack(anchor="w")
        self.botones.extend((abrir, self.btn_vaciar))

    def _crear_respaldos(self, panel, preferencias):
        contenido = _tarjeta(panel)
        self.respaldo_al_cerrar = tk.BooleanVar(self, value=preferencias.get("respaldo_al_cerrar", True))
        self.chk_respaldo = FilaInterruptor(
            contenido, "Respaldar al cerrar",
            "Conservar las últimas 10 copias automáticas. Se requiere el almacén de credenciales de este perfil.",
            self.respaldo_al_cerrar,
            lambda: estado_local.guardar({"respaldo_al_cerrar": self.respaldo_al_cerrar.get()}),
        )
        self.chk_respaldo.pack(fill="x")
        _separador(contenido)
        _texto(contenido, "Respaldos y sesión local", titulo=True).pack(fill="x")
        _texto(contenido, "El respaldo incluye los datos de todos los clientes, el catálogo, las solicitudes "
               "SAT, las preferencias y la última sesión. Solo se incluyen los XML registrados y "
               "disponibles. Para cambiar de equipo, crea una copia manual con contraseña.").pack(
                   fill="x", pady=(4, 14))
        acciones = BarraAdaptable(contenido)
        acciones.pack(fill="x")
        crear = BotonPrimario(acciones, "Crear respaldo…", self._crear_respaldo,
                              image=icono("guardar", "#FFFFFF", 16))
        restaurar = BotonSecundario(acciones, "Restaurar respaldo…", self._restaurar_respaldo,
                                    image=icono("recuperar", th.TEXTO, 16))
        proteger = BotonSecundario(acciones, "Proteger ZIP anteriores…", self._proteger_zip,
                                   image=icono("opinion", th.TEXTO, 16))
        for boton in (crear, restaurar, proteger):
            self.botones.append(acciones.agregar(boton))

    def _crear_descargas(self, panel):
        contenido = _tarjeta(panel)
        _texto(contenido, "Destino de las descargas", titulo=True).pack(fill="x")
        _texto(contenido, "La carpeta base es común a todos los clientes. ConXml organiza los archivos "
               "en subcarpetas por cliente.").pack(fill="x", pady=(4, 12))
        self._modos_sat = {"Organizar XML e importar al visor": "organizado", "Organizar XML y conservar ZIP": "zip"}
        self._modo_sat = tk.StringVar(self)
        self._carpeta_sat = tk.StringVar(self)
        self._combo_modo_sat = ctk.CTkComboBox(
            contenido, variable=self._modo_sat, values=list(self._modos_sat), state="readonly",
            height=34, command=self._cambiar_modo_sat,
        )
        self._combo_modo_sat.pack(fill="x")
        self._lbl_modo_sat = _texto(contenido, "")
        self._lbl_modo_sat.pack(fill="x", pady=(8, 16))
        _texto(contenido, "Carpeta de destino", titulo=True).pack(fill="x")
        ruta = ctk.CTkFrame(contenido, fg_color="transparent")
        ruta.pack(fill="x", pady=(6, 12))
        ruta.columnconfigure(0, weight=1)
        ctk.CTkEntry(ruta, textvariable=self._carpeta_sat, height=34).grid(row=0, column=0, sticky="ew")
        elegir = BotonSecundario(ruta, "Elegir carpeta…", self._elegir_carpeta_sat,
                                 image=icono("boveda", th.TEXTO, 16))
        elegir.grid(row=0, column=1, padx=(8, 0))
        _texto(contenido, "Las descargas programadas siempre se organizan en la Bóveda.").pack(fill="x")
        guardar = BotonPrimario(contenido, "Guardar destino y modo", self._guardar_destino_sat,
                                image=icono("guardar", "#FFFFFF", 16))
        guardar.pack(anchor="w", pady=(14, 0))
        self.botones.extend((elegir, guardar))
        self._estado_destino_sat = _texto(contenido, "", color=th.VERDE)
        self._traza_destino = self._carpeta_sat.trace_add("write", lambda *_: self._estado_destino_sat.pack_forget())
        self._cargar_destino_sat()

    def destroy(self):
        if self._adaptacion_pendiente is not None:
            self.after_cancel(self._adaptacion_pendiente)
        self._carpeta_sat.trace_remove("write", self._traza_destino)
        super().destroy()

    def al_alternar_detalles(self, visible: bool) -> None:
        self.resumen.pack_forget()
        if visible and self._detalles_usados:
            self.resumen.pack(fill="x", pady=(4, 0))

    def aplicar_modo_compacto(self, ancho_compacto: bool, alto_compacto: bool) -> None:
        margen = 8 if ancho_compacto or alto_compacto else 16
        self._marco.pack(fill="both", expand=True, padx=margen, pady=margen)

    def al_mostrar(self) -> None:
        self.actualizar_stats()
        self._cargar_destino_sat()
        self._periodicidad_sat.cargar()

    def al_terminar_operacion(self):
        self._periodicidad_sat.actualizar_botones()

    def _cargar_destino_sat(self) -> None:
        config = Config()
        self._destinos_sat = {"organizado": str(config.carpeta_boveda), "zip": str(config.carpeta_zip_sat)}
        self._modo_sat_anterior = config.modo_descarga_sat
        self._modo_sat.set(next(nombre for nombre, modo in self._modos_sat.items() if modo == config.modo_descarga_sat))
        self._carpeta_sat.set(self._destinos_sat[config.modo_descarga_sat])
        self._describir_modo_sat()

    def _cambiar_modo_sat(self, _valor: str) -> None:
        self._destinos_sat[self._modo_sat_anterior] = self._carpeta_sat.get()
        modo = self._modos_sat[self._modo_sat.get()]
        self._carpeta_sat.set(self._destinos_sat[modo])
        self._modo_sat_anterior = modo
        self._describir_modo_sat()

    def _describir_modo_sat(self) -> None:
        organizado = self._modos_sat[self._modo_sat.get()] == "organizado"
        self._lbl_modo_sat.configure(text=(
            "Los XML se extraerán y guardarán en Nombre_RFC / año / Emitidas o Recibidas / 1. Enero…, "
            "según el CFDI, y se incorporarán al visor. Esta carpeta será la raíz de Bóveda."
            if organizado else
            "También se guardará una copia ZIP en esta carpeta. Los XML se organizarán en la Bóveda."
        ))

    def _elegir_carpeta_sat(self) -> None:
        carpeta = filedialog.askdirectory(parent=self, title="Destino de descargas SAT", mustexist=True)
        if carpeta:
            self._carpeta_sat.set(carpeta)

    def _guardar_destino_sat(self) -> None:
        modo = self._modos_sat[self._modo_sat.get()]
        destino = self._carpeta_sat.get().strip()
        if not destino or not Path(destino).expanduser().is_absolute():
            messagebox.showerror("Destino SAT", "Elige una carpeta o escribe su ruta completa.", parent=self)
            return
        try:
            carpeta = Path(destino).expanduser().resolve()
            carpeta.mkdir(parents=True, exist_ok=True)
            import tempfile
            with tempfile.TemporaryFile(dir=carpeta):
                pass
            opciones = dict(Config().opciones_descarga_sat)
            opciones.update({"modo": modo, "carpeta_xml" if modo == "organizado" else "carpeta_zip": str(carpeta)})
            estado_local.guardar({"descargas_sat": opciones})
        except (OSError, ValueError) as exc:
            messagebox.showerror("Destino SAT", f"No se pudo guardar el destino: {exc}", parent=self)
            return
        self._cargar_destino_sat()
        self._estado_destino_sat.pack(fill="x", pady=(6, 0))
        self._estado_destino_sat.configure(text="Destino guardado para las próximas recuperaciones. Los archivos anteriores y el historial SAT se conservan.")

    def actualizar_stats(self) -> None:
        try:
            with Catalogo(self.app.db_path) as cat:
                for tabla, etiqueta in self._cifras.items():
                    etiqueta.configure(text=f"{cat.contar(tabla):,}")
            self.lbl_stats.pack_forget()
        except Exception as exc:
            for etiqueta in self._cifras.values():
                etiqueta.configure(text="—")
            self.lbl_stats.configure(text=f"No se pudieron consultar las estadísticas. {exc}")
            self.lbl_stats.pack(fill="x", pady=(8, 0))

    def _confirmar_limpieza(self) -> None:
        si = messagebox.askyesno(
            "Vaciar catálogo",
            "¿Vaciar el catálogo de todos los clientes?\n"
            "Se eliminarán los comprobantes, pagos y errores de lectura de todos los clientes.",
            default="no", parent=self,
        )
        if not si:
            return

        try:
            with Catalogo(self.app.db_path) as cat:
                cat.limpiar()
            self.actualizar_stats()
            self.app.actualizar_resumen()
            self._detalles_usados = True
            self.app.mostrar_detalles(True)
            self.al_alternar_detalles(True)
            self.resumen.mostrar("Catálogo vaciado con éxito", tono="verde")
            self.app.registro("Catálogo vaciado manualmente desde Ajustes.")
        except Exception as exc:
            self._detalles_usados = True
            self.app.mostrar_detalles(True)
            self.al_alternar_detalles(True)
            self.resumen.mostrar(f"Error al vaciar catálogo: {exc}", tono="rojo")

    def _pedir_clave(self):
        clave = simpledialog.askstring('Proteger respaldo', 'Usa al menos 12 caracteres. Guarda la contraseña por separado. Sin ella no podrás restaurar la copia.', show='*', parent=self)
        if clave is None:
            return
        if len(clave.strip()) < 12:
            messagebox.showwarning('Contraseña insuficiente', 'Usa al menos 12 caracteres.', parent=self)
            return
        confirmar = simpledialog.askstring('Confirmar contraseña', 'Repite la contraseña del respaldo.', show='*', parent=self)
        if confirmar is None:
            return
        if confirmar != clave:
            messagebox.showwarning('Contraseñas diferentes', 'No se creó ninguna copia.', parent=self)
            return
        return clave

    def _proteger_zip(self):
        rutas = filedialog.askopenfilenames(
            parent=self, title='Elige respaldos ZIP de ConXml de confianza',
            initialdir=Config().respaldos, filetypes=[('Respaldo anterior', '*.zip')])
        if not rutas:
            return
        clave = self._pedir_clave()
        if clave is None:
            return

        def convertir():
            copias = []
            for ruta in rutas:
                try:
                    copias.append(proteger_zip(Path(ruta), clave=clave))
                except Exception:
                    # Una copia no válida no debe interrumpir las demás ni registrar rutas.
                    continue
            return copias

        def confirmar(copias):
            if not copias:
                messagebox.showwarning('Sin conversiones', 'Se conservaron todos los ZIP. Comprueba que sean respaldos válidos, que haya espacio y que no exista ya una copia .cxbackup.', parent=self)
                return
            resumen = (f'Copias cifradas y verificadas junto al original: {len(copias)} de {len(rutas)}. '
                       'Se conserva todo el contenido histórico. Los ZIP sin convertir quedan intactos.')
            if not messagebox.askyesno(
                    'Retirar originales sin cifrar',
                    resumen + '\n\n¿Eliminar los ZIP originales de las copias verificadas? '
                    'Es irreversible. Comprueba que guardaste la contraseña. Si eliges No, los originales seguirán sin cifrar.',
                    default='no', parent=self):
                return

            def retirar():
                retirados = 0
                for copia in copias:
                    try:
                        retirar_zip(copia, clave=clave)
                        retirados += 1
                    except Exception:
                        continue
                return retirados

            def resultado(n):
                messagebox.showinfo('Protección de respaldos',
                                    f'ZIP eliminados: {n}. Originales sin retirar: {len(rutas) - n}.',
                                    parent=self)
            self.app.ejecutar(retirar, resultado, 'Verificando las copias antes de retirar los ZIP')

        self.app.ejecutar(convertir, confirmar, 'Cifrando y comprobando los respaldos anteriores')

    def _crear_respaldo(self):
        Config().respaldos.mkdir(parents=True, exist_ok=True)
        destino = filedialog.asksaveasfilename(parent=self, title='Guardar respaldo local', initialdir=Config().respaldos, initialfile='conxml_respaldo.cxbackup', defaultextension='.cxbackup', filetypes=[('ConXml cifrado', '*.cxbackup')])
        if destino:
            clave = self._pedir_clave()
            if clave is None:
                return
            self.app.guardar_sesion()
            self.app.ejecutar(lambda: crear_respaldo(Config().base, Path(destino), clave=clave), self._respaldo_creado, 'Creando respaldo local')

    def _respaldo_creado(self, resultado):
        self._detalles_usados = True
        self.app.mostrar_detalles(True)
        self.al_alternar_detalles(True)
        self.resumen.mostrar(f'Respaldo guardado: {resultado.archivos} archivos', tono='verde', detalle=str(resultado.ruta))
        self.app.registro('Respaldo cifrado creado.')
        if resultado.faltantes:
            messagebox.showwarning('Respaldo incompleto', f'{len(resultado.faltantes)} XML ya no están disponibles en su ruta original. El respaldo conserva el catálogo y registra los faltantes en manifest.json.', parent=self)

    def _restaurar_respaldo(self):
        archivo = filedialog.askopenfilename(parent=self, title='Elegir respaldo ConXml', filetypes=[('ConXml cifrado', '*.cxbackup'), ('Respaldo anterior', '*.zip')])
        if not archivo:
            return
        try:
            modo = modo_respaldo(Path(archivo))
        except (ValueError, OSError):
            messagebox.showerror('Respaldo', 'No se pudo leer el respaldo seleccionado.', parent=self)
            return
        clave = None
        if modo == b'P':
            clave = simpledialog.askstring('Abrir respaldo', 'Contraseña de la copia manual', show='*', parent=self)
            if not clave:
                return
        if not messagebox.askyesno('Restaurar respaldo', 'Se recuperarán los clientes, XML y sesión del respaldo. Los datos actuales quedarán en una carpeta de recuperación sin cifrado adicional. Protege ambas carpetas. ¿Continuar?', parent=self):
            return
        self.app.guardar_sesion()
        self.app.ejecutar(lambda: restaurar_respaldo(Path(archivo), Config().base, clave=clave), self._restaurado, 'Validando y restaurando respaldo local')

    def _restaurado(self, previa):
        messagebox.showinfo('Respaldo restaurado', f'Datos locales recuperados.\nCopia de los datos anteriores: {previa}', parent=self)
        self.app.recargar_datos_locales()
