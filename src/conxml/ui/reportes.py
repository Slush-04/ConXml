"""Formulario de soporte con revisión explícita y reintento en memoria."""
from queue import Empty, SimpleQueue
from threading import Thread

import customtkinter as ctk

from conxml import __version__
from conxml.privacidad_reportes import MARCADOR, OCULTO
from conxml.reportes import MODULOS, TIPOS, Reporte
from conxml.ui import theme as th


class FormularioReporte(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title('ConXml · Reportar un problema')
        self.geometry('530x510')
        self.minsize(500, 460)
        self.transient(parent)
        self.configure(fg_color=th.FONDO)
        self.protocol('WM_DELETE_WINDOW', self.cerrar)
        self.resultado = SimpleQueue()
        self.enviando = False
        self.borrador = None
        self.columnconfigure((0, 1), weight=1, uniform='col')
        self.rowconfigure(4, weight=1)
        self.titulo = ctk.CTkLabel(self, text='Nuevo reporte', text_color=th.TEXTO,
                                   font=(th.FUENTE, 22, 'bold'))
        self.titulo.grid(row=0, columnspan=2, sticky='w', padx=24, pady=(20, 10))
        for i, nombre in enumerate(('Tipo', 'Módulo')):
            ctk.CTkLabel(self, text=nombre, text_color=th.TEXTO).grid(row=1, column=i, sticky='w', padx=24)
        self.tipo = ctk.CTkOptionMenu(self, values=list(TIPOS))
        self.modulo = ctk.CTkOptionMenu(self, values=list(MODULOS))
        for i, menu in enumerate((self.tipo, self.modulo)):
            menu.grid(row=2, column=i, sticky='ew', padx=(24, 6) if not i else (6, 24))
        self.etiqueta = ctk.CTkLabel(self, text='', text_color=th.TEXTO)
        self.etiqueta.grid(row=3, columnspan=2, sticky='w', padx=24, pady=(12, 5))
        self.ocultar = ctk.CTkButton(self, text='Ocultar selección', command=self.ocultar_seleccion,
                                     fg_color=th.PRIMARIO_FONDO, text_color=th.PRIMARIO_TEXTO,
                                     hover_color=th.BORDE, height=28)
        self.ocultar.grid(row=3, column=1, sticky='e', padx=24, pady=(12, 5))
        self.texto = ctk.CTkTextbox(self, height=110, wrap='word', fg_color=th.FONDO_TARJETA,
                                    exportselection=False, undo=False)
        self.texto.tag_config('oculto', foreground=th.PRIMARIO_TEXTO, background=th.PRIMARIO_FONDO)
        self.texto.grid(row=4, columnspan=2, sticky='nsew', padx=24)
        self.aviso = ctk.CTkLabel(self, text='', wraplength=445, justify='left', text_color=th.TEXTO_SECUNDARIO)
        self.aviso.grid(row=5, columnspan=2, sticky='w', padx=24, pady=10)
        self.volver = ctk.CTkButton(self, text='Cancelar', command=self.cerrar, fg_color=th.TEXTO_SECUNDARIO)
        self.volver.grid(row=6, column=0, sticky='w', padx=24, pady=(0, 20))
        self.accion = ctk.CTkButton(self, text='Revisar', command=self.revisar, fg_color=th.ACCION)
        self.accion.grid(row=6, column=1, sticky='e', padx=24, pady=(0, 20))
        self.editar()
        self.after(100, self.lift)

    def cerrar(self):
        if not self.enviando:
            self.destroy()

    def editar(self):
        self.borrador = None
        self.titulo.configure(text='Nuevo reporte')
        self.etiqueta.configure(text='Descripción · hasta 1000 caracteres')
        self.ocultar.grid()
        for widget in (self.texto, self.tipo, self.modulo):
            widget.configure(state='normal')
        self.aviso.configure(text='Evita datos fiscales y contraseñas. Al revisar, ConXml ocultará los datos '
                                  'que reconozca en este equipo. Puedes seleccionar nombres o importes para ocultarlos.')
        self.volver.configure(text='Cancelar', command=self.cerrar)
        self.accion.configure(text='Revisar', command=self.revisar)

    def ocultar_seleccion(self):
        seleccion = self.texto.tag_ranges('sel')
        if not seleccion:
            self.aviso.configure(text='Selecciona el texto que quieres sustituir por [oculto].')
            self.texto.focus_set()
            return
        inicio, fin = seleccion
        self.texto.delete(inicio, fin)
        self.texto.insert(inicio, OCULTO, ('oculto',))
        self.texto.edit_reset()
        self.texto.focus_set()
        self.aviso.configure(text='Se ocultó la selección. Revisa si quedan nombres, importes u otros datos privados.')

    def revisar(self):
        try:
            r = Reporte.preparar(self.tipo.get(), self.modulo.get(), self.texto.get('1.0', 'end'))
        except ValueError as exc:
            self.aviso.configure(text=str(exc))
            return
        self.borrador = r
        self.titulo.configure(text='Revisa antes de enviar')
        self.ocultar.grid_remove()
        self.texto.delete('1.0', 'end')
        marcas = list(MARCADOR.finditer(r.descripcion))
        inicio = 0
        for marca in marcas:
            self.texto.insert('end', r.descripcion[inicio:marca.start()], ())
            self.texto.insert('end', marca.group(), ('oculto',))
            inicio = marca.end()
        self.texto.insert('end', r.descripcion[inicio:], ())
        self.texto.edit_reset()
        self.texto.see('1.0')
        resumen = 'Descripción que recibirá soporte'
        if marcas:
            resumen += ' · 1 dato oculto' if len(marcas) == 1 else f' · {len(marcas)} datos ocultos'
        self.etiqueta.configure(text=resumen)
        for widget in (self.texto, self.tipo, self.modulo):
            widget.configure(state='disabled')
        self.aviso.configure(text=f'Comprueba que no queden datos privados. También se enviarán el tipo, módulo, '
                                  f'versión {__version__}, sistema {r.sistema} e identificadores de equipo y operación. '
                                  'Sin archivos ni registros adjuntos.')
        self.volver.configure(text='Editar', command=self.editar)
        self.accion.configure(text='Enviar reporte', command=self.enviar)

    def enviar(self):
        if self.enviando or not self.borrador:
            return
        self.enviando = True
        self.accion.configure(state='disabled')
        self.volver.configure(state='disabled')
        self.aviso.configure(text='Enviando el reporte…')
        reporte, resultado = self.borrador, self.resultado

        def trabajo():
            try:
                resultado.put(reporte.enviar())
            except Exception:
                resultado.put(None)

        Thread(target=trabajo, daemon=True).start()
        self.after(100, self.recibir)

    def recibir(self):
        try:
            folio = self.resultado.get_nowait()
        except Empty:
            self.after(100, self.recibir)
            return
        self.enviando = False
        self.volver.configure(text='Cerrar', state='normal', command=self.cerrar)
        if folio is None:
            self.aviso.configure(text='Envío sin confirmar. Comprueba la conexión y la activación. Reintenta aquí para conservar el mismo reporte. Al cerrar se descarta el borrador.')
            self.accion.configure(state='normal', text='Reintentar', command=self.enviar)
        else:
            self.borrador = None
            self.titulo.configure(text=f'Reporte recibido · Folio {folio}')
            self.aviso.configure(text='Guarda el folio para consultar el seguimiento por WhatsApp.')
            self.accion.grid_remove()
