"""Edición del calendario SAT por cliente, desde Configuración."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml import estado_local
from conxml.sat.autorizacion_periodica import autorizar, revocar
from conxml.sat.boveda_firma import archivos_guardados
from conxml.sat.descarga_masiva import ErrorDescargaSAT
from conxml.sat.periodicas import DIAS, guardar_plan, pendientes_periodicas, plan_predeterminado, planes, proximas, validar_plan
from conxml.sat.programador_sistema import instalar
from conxml.ui import theme as th
from conxml.ui import responsive as resp
from conxml.ui.iconos import icono
from conxml.ui.widgets import BarraAdaptable, BotonPrimario, BotonSecundario, PanelCard, texto_adaptable

TIPOS = {'Todos': '', 'Ingreso': 'I', 'Egreso': 'E', 'Traslado': 'T', 'Nómina': 'N', 'Pago': 'P'}


class ConfiguracionPeriodicaSAT(PanelCard):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._cliente = None
        contenido = ctk.CTkFrame(self, fg_color='transparent')
        contenido.pack(fill='x', padx=16, pady=12)
        ctk.CTkLabel(contenido, text='Descarga SAT periódica', font=(th.FUENTE, th.TAM_BODY, 'bold')).pack(anchor='w')
        self._cliente_lbl = ctk.CTkLabel(contenido, text='', anchor='w', text_color=th.TEXTO_SECUNDARIO)
        self._cliente_lbl.pack(fill='x', pady=(4, 8))
        self._activo = tk.BooleanVar(value=False)
        ctk.CTkSwitch(contenido, text='Descargar automáticamente para este cliente',
                       variable=self._activo, font=(th.FUENTE, th.TAM_BODY)).pack(anchor='w', pady=(0, 8))
        def encabezado(texto):
            ctk.CTkLabel(contenido, text=texto, text_color=th.PRIMARIO_TEXTO,
                         font=(th.FUENTE, th.TAM_BODY, 'bold'), anchor='w').pack(fill='x', pady=(10, 4))

        encabezado('1   Autoriza la e.firma')
        firma = BarraAdaptable(contenido)
        firma.pack(fill='x')
        self._btn_autorizar = firma.agregar(BotonSecundario(firma, 'Autorizar e.firma…', self._autorizar))
        self._btn_revocar = firma.agregar(BotonSecundario(firma, 'Revocar autorización', self._revocar))
        self._autorizacion = ctk.CTkLabel(contenido, text='', wraplength=650, justify='left', anchor='w', text_color=th.TEXTO_SECUNDARIO)
        self._autorizacion.pack(fill='x', pady=(10, 0)); texto_adaptable(self._autorizacion, contenido, margen=8)
        encabezado('2   Elige los XML que quieres recibir')
        opciones = BarraAdaptable(contenido)
        opciones.pack(fill='x', pady=(4, 8))
        self._direccion = tk.StringVar(value='Ambos')
        self._tipo = tk.StringVar(value='Todos')
        self._frecuencia = tk.StringVar(value='Semanal')
        self._hora = tk.StringVar(value='16:00')
        self._intervalo = tk.StringVar(value='Cada hora')
        self._inicio = tk.StringVar(value='08:00')
        self._fin = tk.StringVar(value='17:00')
        self._intervalos = ['Cada hora', 'Cada 2 horas', 'Cada 3 horas']

        def campo(barra, etiqueta, variable, valores=None):
            grupo = ctk.CTkFrame(barra, fg_color='transparent')
            ctk.CTkLabel(grupo, text=etiqueta, font=(th.FUENTE, th.TAM_NOTA), anchor='w').pack(fill='x')
            if valores:
                entrada = ctk.CTkComboBox(grupo, variable=variable, values=valores, state='readonly', width=155)
            else:
                entrada = BotonSecundario(grupo, variable.get(), lambda: self._elegir_hora(variable, etiqueta))
                entrada.configure(textvariable=variable, width=110)
            entrada.pack(fill='x', pady=(2, 0))
            barra.agregar(grupo)

        campo(opciones, 'Facturas', self._direccion, ['Emitidas', 'Recibidas', 'Ambos'])
        campo(opciones, 'Tipo de CFDI', self._tipo, list(TIPOS))
        self._zona = ctk.CTkLabel(contenido, text='', text_color=th.TEXTO_SECUNDARIO)
        self._zona.pack(anchor='w')

        def seccion(titulo):
            bloque = ctk.CTkFrame(contenido, fg_color=th.FONDO_ENTRADA, corner_radius=8)
            bloque.pack(fill='x', pady=5)
            ctk.CTkLabel(bloque, text=titulo, font=(th.FUENTE, th.TAM_BODY, 'bold')).pack(anchor='w', padx=12, pady=(8, 0))
            barra = BarraAdaptable(bloque)
            barra.pack(fill='x', padx=12, pady=(2, 6))
            ayuda = ctk.CTkLabel(bloque, text='', anchor='w', justify='left', text_color=th.TEXTO_SECUNDARIO)
            ayuda.pack(fill='x', padx=12, pady=(0, 8))
            texto_adaptable(ayuda, bloque, margen=28)
            return barra, ayuda

        envio, self._periodo = seccion('3   Enviar solicitud al SAT')
        campo(envio, 'Frecuencia', self._frecuencia, ['Diario', 'Semanal', 'Mensual'])
        campo(envio, 'Hora de envío', self._hora)
        self._frecuencia.trace_add('write', self._cambiar_frecuencia)
        self._cambiar_frecuencia()
        revision, ayuda = seccion('4   Revisar solicitudes y descargar XML')
        campo(revision, 'Frecuencia', self._intervalo, self._intervalos)
        campo(revision, 'Desde', self._inicio)
        campo(revision, 'Hasta', self._fin)
        ayuda.configure(text='Solo se revisan solicitudes periódicas pendientes. El intervalo se cuenta desde la hora de inicio de cada día.')
        nota = ctk.CTkLabel(
            contenido, text='El equipo debe estar encendido, '
            'con tu sesión iniciada y conexión a Internet. ConXml puede estar cerrado. '
            'El historial y sus paquetes temporales se eliminan a los 14 días de crear la solicitud; los XML de la bóveda se conservan.',
            wraplength=650, justify='left', anchor='w', text_color=th.TEXTO_SECUNDARIO,
            font=(th.FUENTE, th.TAM_NOTA),
        )
        nota.pack(fill='x', pady=(0, 8)); texto_adaptable(nota, contenido, margen=8)
        acciones = BarraAdaptable(contenido); acciones.pack(fill='x')
        self._btn_guardar = acciones.agregar(BotonPrimario(acciones, 'Guardar programación', self._guardar, image=icono('guardar', '#FFFFFF', 16)))
        self.botones = [self._btn_guardar, self._btn_autorizar, self._btn_revocar]
        self._estado = ctk.CTkLabel(contenido, text='', wraplength=650, justify='left', anchor='w', text_color=th.TEXTO_SECUNDARIO)
        texto_adaptable(self._estado, contenido, margen=8)
        self.cargar()

    def _cambiar_frecuencia(self, *_):
        self._periodo.configure(text={
            'Diario': 'Todos los días, desde las 00:00 hasta el envío. Los XML posteriores quedan fuera.',
            'Semanal': 'Cada lunes se solicitan los XML del lunes al domingo de la semana anterior.',
            'Mensual': 'El día 2 de cada mes se solicitan todos los XML del mes anterior.',
        }[self._frecuencia.get()])

    def _elegir_hora(self, variable, titulo):
        ventana = ctk.CTkToplevel(self)
        ventana.title(titulo)
        ventana.transient(self.winfo_toplevel())
        ventana.resizable(False, False)
        hora, minuto = variable.get().split(':')
        seleccion = tk.StringVar(ventana, value=hora)
        minutos = tk.StringVar(ventana, value=minuto)
        ctk.CTkLabel(ventana, text=titulo + ' · 24 h', font=(th.FUENTE, th.TAM_BODY, 'bold')).pack(pady=10)
        for inicio in range(0, 24, 6):
            fila = ctk.CTkSegmentedButton(ventana, values=[f'{i:02}' for i in range(inicio, inicio + 6)],
                                         variable=seleccion, width=300, height=34)
            fila.pack(padx=16, pady=2)
        pie = ctk.CTkFrame(ventana, fg_color='transparent')
        pie.pack(fill='x', padx=16, pady=14)
        ctk.CTkLabel(pie, text='Minutos').pack(side='left')
        ctk.CTkComboBox(pie, variable=minutos, values=[f'{i:02}' for i in range(60)],
                        state='readonly', width=80).pack(side='left', padx=8)

        def aceptar():
            variable.set(f'{seleccion.get()}:{minutos.get()}')
            ventana.destroy()

        BotonPrimario(pie, 'Aceptar', aceptar).pack(side='right')
        ventana.bind('<Escape>', lambda _: ventana.destroy())
        ventana.after(200, ventana.grab_set)

    def cargar(self):
        self._cliente = getattr(self.app, 'cliente_actual', None)
        self._actualizar_autorizacion()
        if not self._cliente:
            self._estado.pack_forget()
            self._cliente_lbl.configure(text='Selecciona un cliente para configurar sus horarios.')
            self._btn_guardar.configure(state='disabled')
            return
        self._btn_guardar.configure(state='normal')
        config = Config()
        with Catalogo(getattr(self.app, 'db_path', config.db_path)) as cat:
            cliente = cat.obtener_cliente(self._cliente)
            pendientes = pendientes_periodicas(cat, self._cliente, cliente['rfc']) if cliente else []
            ultimo = cat.conn.execute('SELECT estado,mensaje FROM sat_ejecuciones_periodicas WHERE cliente=? ORDER BY instante DESC LIMIT 1', (self._cliente,)).fetchone()
        self._cliente_lbl.configure(text=f"Cliente: {cliente['nombre'] if cliente else self._cliente}")
        plan = planes(config).get(self._cliente, plan_predeterminado())
        self._activo.set(plan['activo'])
        self._direccion.set({'Emitidos': 'Emitidas', 'Recibidos': 'Recibidas', 'Ambos': 'Ambos'}[plan['direccion']])
        self._zona.configure(text=f"Zona horaria automática · {plan['zona']}")
        self._tipo.set(next(nombre for nombre, valor in TIPOS.items() if valor == plan['tipo']))
        self._frecuencia.set(plan['solicitar']['frecuencia'])
        self._hora.set(plan['solicitar']['hora'])
        self._intervalo.set(self._intervalos[plan['revisar']['cada'] - 1])
        self._inicio.set(plan['revisar']['inicio'])
        self._fin.set(plan['revisar']['fin'])
        texto = 'Programación desactivada para este cliente.'
        if plan['activo']:
            textos = []
            for tarea, titulo in (('solicitar', 'Próxima solicitud'), ('revisar', 'Próxima revisión')):
                if tarea == 'revisar' and not pendientes:
                    textos.append('Revisión inactiva · Sin solicitudes pendientes')
                    continue
                fecha = proximas(plan, tarea)
                textos.append(f'{titulo}: {DIAS[fecha.weekday()]} {fecha:%d/%m/%Y %H:%M}')
            texto = '\n'.join(textos)
        if ultimo:
            estados = {'completada': 'Completada', 'ejecutando': 'En curso', 'error': 'Error', 'sin_autorizacion': 'Falta autorizar e.firma'}
            texto += f'\nÚltima tarea: {estados.get(ultimo[0], ultimo[0])} · {ultimo[1]}'
        self._mostrar_estado(texto)

    def _mostrar_estado(self, texto):
        self._estado.configure(text=texto)
        self._estado.pack(fill='x', pady=(4, 0))

    def _actualizar_autorizacion(self):
        autorizado = self._cliente in estado_local.cargar().get('sat_autorizados', [])
        self._autorizacion.configure(text='E.firma autorizada para ejecutar con ConXml cerrado.' if autorizado
                                     else 'Autoriza la e.firma de este cliente para las descargas periódicas.')
        self._btn_autorizar.configure(state='normal' if self._cliente else 'disabled')
        self._btn_revocar.configure(state='normal' if self._cliente and autorizado else 'disabled')

    def _error_autorizacion(self, error):
        from conxml.diagnostico import sanitizar_texto
        mensaje = sanitizar_texto(str(error)) if isinstance(error, ErrorDescargaSAT) else 'No se pudo actualizar la autorización de la e.firma.'
        self._mostrar_estado(mensaje)
        messagebox.showerror('Autorización SAT', mensaje, parent=self)

    def _autorizar(self):
        cliente = self._cliente
        if not cliente:
            return
        config = Config()
        db_path = getattr(self.app, 'db_path', config.db_path)
        with Catalogo(db_path) as cat:
            detalle = cat.obtener_cliente(cliente)
        if not detalle or not detalle['rfc']:
            self._error_autorizacion(ErrorDescargaSAT('Registra el RFC del cliente antes de autorizar la e.firma.'))
            return
        rfc = detalle['rfc']
        dialogo = ctk.CTkToplevel(self)
        dialogo.title('Autorizar e.firma para descargas periódicas')
        dialogo.configure(fg_color=th.FONDO)
        resp.ajustar_dialogo(dialogo, self, 510, 350, (430, 330))
        dialogo.transient(self.winfo_toplevel())
        contenido = ctk.CTkFrame(dialogo, fg_color='transparent')
        contenido.pack(fill='both', expand=True, padx=20, pady=16)
        ctk.CTkLabel(contenido, text=f'Cliente: {detalle["nombre"]}', font=(th.FUENTE, th.TAM_H3, 'bold'),
                     anchor='w', wraplength=430).pack(fill='x', pady=(0, 6))
        guardados = archivos_guardados(config, cliente)
        cer = tk.StringVar(value=str(guardados[0]) if guardados else '')
        key = tk.StringVar(value=str(guardados[1]) if guardados else '')
        password = tk.StringVar()
        def elegir(variable, certificado):
            ruta = filedialog.askopenfilename(parent=dialogo, title='Seleccionar certificado' if certificado else 'Seleccionar llave privada',
                                             filetypes=[('Certificado e.firma', '*.cer *.crt')] if certificado else [('Llave privada', '*.key')])
            if ruta:
                variable.set(ruta)
        for titulo, variable, certificado in (('Certificado e.firma (.cer)', cer, True), ('Llave privada (.key)', key, False)):
            ctk.CTkLabel(contenido, text=titulo, anchor='w', font=(th.FUENTE, th.TAM_NOTA)).pack(fill='x')
            fila = ctk.CTkFrame(contenido, fg_color='transparent'); fila.pack(fill='x', pady=(2, 8))
            fila.columnconfigure(0, weight=1)
            ctk.CTkEntry(fila, textvariable=variable).grid(row=0, column=0, sticky='ew', padx=(0, 8))
            boton = BotonSecundario(fila, 'Examinar', lambda v=variable, c=certificado: elegir(v, c))
            boton.configure(width=88); boton.grid(row=0, column=1)
        ctk.CTkLabel(contenido, text='Contraseña de la llave privada', anchor='w', font=(th.FUENTE, th.TAM_NOTA)).pack(fill='x')
        entrada = ctk.CTkEntry(contenido, textvariable=password, show='●')
        entrada.pack(fill='x', pady=(2, 12))
        def cerrar():
            password.set('')
            dialogo.destroy()
        def guardar():
            certificado, llave, secreto = cer.get().strip(), key.get().strip(), password.get()
            if not certificado or not llave or not secreto:
                messagebox.showerror('Autorización SAT', 'Selecciona el .cer, el .key e ingresa la contraseña.', parent=dialogo)
                return
            def trabajo():
                autorizar(config, cliente, rfc, certificado, llave, secreto)
                instalar(config)
                with Catalogo(db_path) as cat:
                    cat.conn.execute("DELETE FROM sat_ejecuciones_periodicas WHERE cliente=? AND estado='sin_autorizacion'", (cliente,))
                    cat.commit()
                clientes = set(estado_local.cargar().get('sat_autorizados', []))
                clientes.add(cliente)
                estado_local.guardar({'sat_autorizados': sorted(clientes)})
            def presentar(_resultado):
                self._actualizar_autorizacion()
                self._mostrar_estado('E.firma autorizada. Guarda la programación para activar sus horarios.')
            iniciado = self.app.ejecutar(trabajo, presentar, 'Autorizando descargas SAT periódicas', al_error=self._error_autorizacion)
            if iniciado:
                cerrar()
        BotonPrimario(contenido, 'Autorizar e.firma', guardar).pack(fill='x')
        dialogo.protocol('WM_DELETE_WINDOW', cerrar)
        dialogo.after(80, dialogo.grab_set)
        entrada.focus_set()

    def _revocar(self):
        cliente = self._cliente
        if not cliente:
            return
        def trabajo():
            revocar(Config(), cliente)
            clientes = set(estado_local.cargar().get('sat_autorizados', []))
            clientes.discard(cliente)
            estado_local.guardar({'sat_autorizados': sorted(clientes)})
        def presentar(_resultado):
            self._actualizar_autorizacion()
            self._mostrar_estado('Autorización revocada para este cliente.')
        self.app.ejecutar(trabajo, presentar, 'Revocando autorización SAT', al_error=self._error_autorizacion)

    def _guardar(self):
        if not self._cliente:
            return
        try:
            plan = plan_predeterminado()
            plan.update(
                activo=self._activo.get(),
                direccion={'Emitidas': 'Emitidos', 'Recibidas': 'Recibidos', 'Ambos': 'Ambos'}[self._direccion.get()],
                tipo=TIPOS[self._tipo.get()],
                solicitar={'frecuencia': self._frecuencia.get(), 'hora': self._hora.get()},
                revisar={'cada': self._intervalos.index(self._intervalo.get()) + 1,
                         'inicio': self._inicio.get(), 'fin': self._fin.get()},
            )
            validar_plan(plan)
            config = Config()
            with Catalogo(getattr(self.app, 'db_path', config.db_path)) as cat:
                cliente = cat.obtener_cliente(self._cliente)
            if plan['activo'] and (not cliente or not cliente['rfc']):
                raise ValueError('Registra el RFC del cliente antes de activar la programación.')
            # Registrar primero: si falla el sistema, el plan todavía no queda activo.
            # Se conserva el ejecutor aun al pausar, para limpiar el historial vencido.
            instalar(config)
            guardar_plan(config, self._cliente, plan)
        except Exception as exc:
            messagebox.showerror('Programación SAT', str(exc), parent=self)
            return
        self.cargar()
        self._mostrar_estado('Programación guardada.\n' + self._estado.cget('text'))
