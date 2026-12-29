"""Puerta de activación: nunca interrumpe una escritura o un diálogo existente."""
import logging
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image

from conxml.licencias import LicenseError
from conxml.licensing_client import get_client
from conxml.ui import responsive as resp, theme as th
from conxml.ui.iconos import Icono
from conxml.ui.introduccion import _recurso
from conxml.ui.scroll import PaginaDesplazable


def _logo(parent, tamano):
    try:
        with Image.open(_recurso("logo_conxml.png")) as archivo:
            logo = Icono(archivo.copy(), (tamano, tamano), parent)
    except OSError:
        logging.getLogger("conxml").warning("Logotipo de activación no disponible")
        return
    ctk.CTkLabel(parent, text="", image=logo, width=tamano, height=tamano).pack(pady=(0, 12))


def _boton(parent, texto, comando, *, principal=False, color=th.PRIMARIO):
    """Permite recorrer y activar también con el teclado los botones de CTk."""
    fondo = th.PRIMARIO if principal else th.FONDO_TARJETA
    boton = ctk.CTkButton(
        parent, text=texto, command=comando, width=1, height=44 if principal else 40,
        font=(th.FUENTE, 15, "bold") if principal else (th.FUENTE, 14),
        fg_color=fondo, hover_color=th.PRIMARIO_HOVER if principal else th.SECUNDARIO_HOVER,
        text_color=th.FONDO_TARJETA if principal else color,
        text_color_disabled=th.BORDE if principal else th.TEXTO_DISABLED,
        corner_radius=10 if principal else 6, border_width=2, border_color=fondo,
    )
    # CTkButton enlaza los eventos del ratón a sus hijos. El foco de Tab está en el marco.
    tk.Frame.configure(boton, takefocus=True)
    tk.Misc.bind(boton, "<FocusIn>", lambda _: boton.configure(
        border_color=th.TEXTO if principal else th.BORDE_FOCUS))
    tk.Misc.bind(boton, "<FocusOut>", lambda _: boton.configure(border_color=fondo))
    for tecla in ("<Return>", "<space>"):
        tk.Misc.bind(boton, tecla, lambda _: boton.invoke())
    return boton


class LicenseView:
    def __init__(self, root, on_ready):
        self.root, self.on_ready = root, on_ready
        self.client = get_client()
        self.title = 'Licencia de ConXml'
        if self.client.required:
            self.root.title(f'ConXml — {self.title}')
        self.window = None
        self.started = False
        self.busy = False
        self.events = queue.Queue()
        self.client.start()
        self.poll()

    def close(self):
        app = getattr(self.root, '_conxml_app', None)
        if app:
            app._al_cerrar()
        else:
            self.root.destroy()

    def con_acceso(self, continuar):
        """Si el permiso venció durante la carga, espera la revalidación sin reiniciar."""
        if self.window is not None or not self.client.allowed():
            self.root.after(500, self.con_acceso, continuar)
        else:
            continuar()

    def show(self):
        window = self.window = ctk.CTkToplevel(self.root, fg_color=th.FONDO_TARJETA)
        window.withdraw()
        window.title(f'ConXml — {self.title}')
        if sys.platform == "win32":
            window.wm_iconbitmap()  # Mantener el icono de ConXml heredado de la raíz.
        # Una ventana transitoria hereda el estado oculto de la raíz al arrancar.
        inicial = self.root.state() == 'withdrawn'
        if not inicial:
            window.transient(self.root)
        window.protocol('WM_DELETE_WINDOW', self.close)
        # CTkToplevel.resizable vuelve a ocultar la ventana en Windows para
        # repintar el título. Tk fija el tamaño sin interrumpir el foco ni el grab.
        window.wm_resizable(False, False)
        area = resp.area_util(self.root)
        escala = resp.escalado_widget(window)
        ancho, alto, _, _ = resp.calcular_geometria(500, 540, area, escala)
        margen = 38 if ancho >= 480 else 18
        contenido = ancho - 2 * margen
        compacto = alto < 510
        parent = window
        if compacto:
            parent = PaginaDesplazable(window, fg_color=th.FONDO_TARJETA, corner_radius=0,
                                       width=ancho - 12, height=min(alto, 450))
            parent.pack(fill="both", expand=True)
            contenido -= 12
        body = ctk.CTkFrame(parent, fg_color=th.FONDO_TARJETA, corner_radius=0)
        body.pack(fill="x", padx=margen, pady=(16, 12) if compacto else (28, 24))
        self._formulario(body, contenido, compacto)

        # La altura natural permite que la ventana crezca si el error ocupa varias líneas.
        window.update_idletasks()
        centro = None if inicial else (
            self.root.winfo_rootx() + self.root.winfo_width() / 2,
            self.root.winfo_rooty() + self.root.winfo_height() / 2)
        _, _, x, y = resp.calcular_geometria(window.winfo_reqwidth(), window.winfo_reqheight(),
                                             area, centro=centro)
        window.geometry(f"+{x}+{y}")
        window.deiconify()
        window.lift()
        window.grab_set()
        # En Windows el marco recibe primero el foco al mostrarse. Solicitarlo
        # para la entrada una vez que Tk termine de presentar los controles.
        window.after_idle(self.code.focus_set)

    def _formulario(self, body, ancho, compacto):
        _logo(body, 44 if compacto else 60)
        ctk.CTkLabel(body, text=self.title, font=(th.FUENTE, 25, "bold"),
                     text_color=th.TEXTO, height=30).pack()
        ctk.CTkLabel(body, text="La activación requiere internet.", font=(th.FUENTE, 14),
                     text_color=th.TEXTO_SECUNDARIO, height=20).pack(pady=(5, 12 if compacto else 23))

        etiqueta = ctk.CTkFrame(body, fg_color="transparent")
        etiqueta.pack(fill="x")
        lado = "left" if ancho >= 395 else "top"
        ctk.CTkLabel(etiqueta, text="Código de licencia", font=(th.FUENTE, 14, "bold"),
                     text_color=th.TEXTO, height=20).pack(side=lado, anchor="w")
        ctk.CTkLabel(etiqueta, text="(se guarda solo la credencial del equipo):",
                     font=(th.FUENTE, 13), text_color=th.TEXTO_SECUNDARIO, height=20,
                     wraplength=ancho, justify="left").pack(side=lado, anchor="w", padx=(4, 0))
        self.code = ctk.CTkEntry(body, show="•", width=ancho, height=46, corner_radius=10,
                                 fg_color=th.FONDO_TARJETA, text_color=th.TEXTO,
                                 border_color=th.BORDE_CONTROL, border_width=2, font=(th.FUENTE, 16))
        self.code.pack(fill="x", pady=(7, 9))
        self.code.bind("<Return>", lambda _: self.submit())
        self._ultimo_error = self.client.error
        self.status = ctk.CTkLabel(body, text=self._ultimo_error, anchor="w", justify="left",
                                   wraplength=ancho, height=19, font=(th.FUENTE, 13),
                                   text_color=th.TEXTO_SECUNDARIO)
        self.status.pack(fill="x", pady=(0, 16))
        self.activate = _boton(body, "Activar con este código", self.submit, principal=True)
        self.activate.pack(fill="x")
        acciones = ctk.CTkFrame(body, fg_color="transparent")
        acciones.pack(fill="x", pady=(4, 9))
        self.retry = _boton(acciones, "Reintentar validación", lambda: self.submit(False))
        self.retry.pack(side="left")
        _boton(acciones, "Cerrar ConXml", self.close, color=th.TEXTO_SECUNDARIO).pack(side="right")

        ctk.CTkFrame(body, fg_color=th.BORDE, height=1, corner_radius=0).pack(fill="x", pady=(0, 16))
        for texto in ("Los XML, RFC y credenciales fiscales permanecen en tu equipo.",
                      "Al vencer o bloquearse el acceso, tus archivos se conservan."):
            ctk.CTkLabel(body, text=texto, anchor="w", justify="left", wraplength=ancho,
                         height=20, font=(th.FUENTE, 13), text_color=th.TEXTO_SECUNDARIO).pack(fill="x")

    def submit(self, activation=True):
        if self.busy:
            return
        code = self.code.get().strip() if activation else None
        self.code.delete(0, 'end')
        self.busy = True
        self.code.configure(state='disabled')
        self.activate.configure(state='disabled')
        self.retry.configure(state='disabled')
        self.status.configure(text='Validando licencia…', text_color=th.TEXTO_SECUNDARIO)

        # Capturar solo servicios y datos. Retener self puede destruir Tk en este hilo.
        client, salida = self.client, self.events
        fallo_local = "No se pudo validar la licencia. Intenta nuevamente."

        def work():
            try:
                client.sync(code)
                salida.put(None)
            except LicenseError as exc:
                salida.put(str(exc))
            except Exception as exc:
                # Todo intento debe devolver un resultado a Tk. No registrar la credencial.
                logging.getLogger("conxml").warning("Fallo local de activación (%s)", type(exc).__name__)
                salida.put(fallo_local)
        try:
            threading.Thread(target=work, daemon=True, name="conxml-license").start()
        except RuntimeError:
            salida.put(fallo_local)

    def poll(self):
        if not self.root.winfo_exists():
            return
        try:
            result = self.events.get_nowait()
            self.busy = False
            if self.window:
                self.code.configure(state='normal')
                self.activate.configure(state='normal')
                self.retry.configure(state='normal')
                # Un error de formato puede llegar sin cambiar el estado del cliente.
                self._ultimo_error = self.client.error
                self.status.configure(text=result or self._ultimo_error,
                                      text_color=th.ROJO if result else th.TEXTO_SECUNDARIO)
        except queue.Empty:
            pass
        allowed = self.client.allowed()
        if allowed:
            if self.window:
                self.window.destroy()
                self.window = None
            if not self.started:
                self.started = True
                self.on_ready()
        else:
            app = getattr(self.root, '_conxml_app', None)
            if self.window is None and not (app and app._ocupada) and self.root.grab_current() is None:
                self.show()
            elif self.window and not self.busy and self.client.error != self._ultimo_error:
                self._ultimo_error = self.client.error
                self.status.configure(text=self._ultimo_error, text_color=th.ROJO)
        app = getattr(self.root, '_conxml_app', None)
        grab = self.root.grab_current()
        if ((self.window is not None or self.root.state() != 'withdrawn') and
                not self.busy and not (app and app._ocupada) and
                (grab is None or grab is self.window)):
            notice = self.client.pending_notice()
            if notice:
                messagebox.showinfo('Aviso de ConXml', notice['text'], parent=self.window or self.root)
                try:
                    self.client.notice_displayed(notice['id'])
                except OSError:
                    # No confirmar al servidor si no se pudo persistir la presentación.
                    pass
        self.root.after(500, self.poll)
