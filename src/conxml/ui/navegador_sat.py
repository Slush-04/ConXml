"""Vista local del navegador de la cola. Sin capturas en disco ni historial."""
from datetime import datetime
from io import BytesIO
from queue import SimpleQueue, Empty
import tkinter as tk
from threading import Event

import customtkinter as ctk
from PIL import Image, ImageTk

from conxml.ui import theme as th
from conxml.ui.widgets import BotonSecundario


class NavegadorSAT(ctk.CTkToplevel):
    def __init__(self, padre, detener):
        super().__init__(padre)
        self.title("ConXml · Navegador SAT")
        self.geometry("1120x690")
        self.minsize(740, 440)
        self.configure(fg_color=th.FONDO)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.detener = detener
        self.pausa = Event()
        self.eventos = SimpleQueue()
        self.imagen = None
        self.finalizado = False
        self.pendiente = None
        self.desplazamiento = 0
        barra = ctk.CTkFrame(self, fg_color=th.SIDEBAR_FONDO)
        barra.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.nombre = ctk.CTkLabel(barra, text="SAT · Automático visible", text_color=th.SIDEBAR_TEXTO_ACTIVO,
                                  font=(th.FUENTE, 16, "bold"))
        self.nombre.pack(side="left", padx=16, pady=12)
        self.parar = BotonSecundario(barra, "Detener", self._parar)
        self.parar.pack(side="right", padx=12)
        self.alternar = BotonSecundario(barra, "Pausar", self._pausar)
        self.alternar.pack(side="right")
        self.lienzo = tk.Canvas(self, width=1, height=1, bg="white", highlightthickness=0)
        self.lienzo.grid(row=1, column=0, sticky="nsew", padx=(12, 6), pady=12)
        self.lienzo.bind("<Configure>", self._dibujar)
        self.lienzo.bind("<MouseWheel>", self._rueda)
        self.bitacora = ctk.CTkTextbox(self, width=295, wrap="word", state="disabled")
        self.bitacora.grid(row=1, column=1, sticky="nsew", padx=(6, 12), pady=12)
        self.estado = ctk.CTkLabel(self, text="Iniciando navegador…", anchor="w")
        self.estado.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 10))
        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self._leer()
        self.after(120, self.lift)

    def _rueda(self, evento):
        self.desplazamiento = 280 if evento.delta < 0 else -280

    def _dibujar(self, evento=None):
        if self.imagen is None:
            return
        w, h = self.lienzo.winfo_width(), self.lienzo.winfo_height()
        if min(w, h) < 10:
            return
        foto = self.imagen.copy()
        foto.thumbnail((w, h))
        self.foto = ImageTk.PhotoImage(foto, master=self.lienzo)
        self.lienzo.delete("all")
        self.lienzo.create_image(w // 2, 0, image=self.foto, anchor="n")

    def informar(self, mensaje):
        self.eventos.put((datetime.now().strftime("%H:%M:%S"), mensaje))

    def mostrar(self, pagina):
        # Solo se ejecuta en el trabajador del navegador, sin llamadas a Tk.
        from conxml.sat.portal_documentos import es_sat
        if not es_sat(pagina.url):
            return
        try:
            if self.desplazamiento:
                pagina.mouse.wheel(0, self.desplazamiento)
                self.desplazamiento = 0
            self.pendiente = pagina.screenshot(type="jpeg", quality=78, timeout=1600,
                mask=[f.locator('input:not([type=hidden]),textarea') for f in pagina.frames])
        except Exception:
            return

    def _leer(self):
        while True:
            try:
                hora, texto = self.eventos.get_nowait()
            except Empty:
                break
            self.estado.configure(text=texto)
            self.bitacora.configure(state="normal")
            self.bitacora.insert("end", f"{hora}   {texto}\n\n")
            self.bitacora.see("end")
            self.bitacora.configure(state="disabled")
        if self.pendiente:
            datos, self.pendiente = self.pendiente, None
            self.imagen = Image.open(BytesIO(datos)).convert("RGB")
            self._dibujar()
        if not self.finalizado:
            self.after(150, self._leer)

    def _pausar(self):
        if self.pausa.is_set():
            self.pausa.clear()
            self.alternar.configure(text="Pausar")
        else:
            self.pausa.set()
            self.alternar.configure(text="Continuar")
            self.informar("Pausa en el siguiente paso. Las solicitudes enviadas siguen en curso.")

    def _parar(self):
        self.detener()
        self.pausa.clear()
        self.parar.configure(state="disabled")
        self.informar("Deteniendo el trámite…")

    def _cerrar(self):
        if self.finalizado:
            self.destroy()
        else:
            self._parar()

    def terminar(self, resumen):
        self.finalizado = True
        self.informar(resumen)
        self._leer()
        self.alternar.configure(state="disabled")
        self.parar.configure(state="normal", text="Cerrar", command=self.destroy)
