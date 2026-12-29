"""Pantalla de inicio local. El reloj de la animación es independiente de la carga."""
from __future__ import annotations

import logging
import math
import subprocess
import sys
import time
import tkinter as tk
from typing import Callable

from PIL import Image, ImageTk

from conxml import estado_local
from conxml.ui import responsive as resp
from conxml.ui.introduccion import _recurso

logger = logging.getLogger("conxml")
MINIMO = 4.0
FUNDIDO = 0.36
FIN_MOVIMIENTO_MS = 3300


def _sonar() -> Callable[[], None] | None:
    """Inicia una sola reproducción, al volumen del WAV del prototipo."""
    try:
        if not estado_local.cargar().get("sonido_inicio", True):
            return None
        ruta = str(_recurso("inicio.wav"))
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(ruta, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return lambda: winsound.PlaySound(None, 0)
        if sys.platform == "darwin":
            proceso = subprocess.Popen(["/usr/bin/afplay", ruta], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return lambda: proceso.terminate() if proceso.poll() is None else None
    except (OSError, RuntimeError, ImportError):
        logger.warning("Sonido de inicio no disponible", exc_info=True)
    return None


class PantallaInicio:
    """Muestra el encuadre F sin reproductor externo ni controles de video."""

    def __init__(self, raiz):
        self.ventana = None
        self.animacion = None
        self.foto = None
        self.detener_audio = None
        self.timer = None
        self.preparar = None
        self.timer_preparacion = None
        self.continuar = None
        self.fundido = None
        self.indicador = None
        self.fin_cuadro = 0
        try:
            self.animacion = Image.open(_recurso("inicio.webp"))
            area = resp.area_util(raiz)
            escala = min(resp.escalado_widget(raiz, ventana=True),
                         (area[2] - 40) / 960, (area[3] - 60) / 540)
            w, h = self.tamano = (round(960 * escala), round(540 * escala))
            _, _, x, y = resp.calcular_geometria(w, h, area)
            ventana = self.ventana = tk.Toplevel(raiz, bg="#172238")
            ventana.bind("<Destroy>", self._al_destruir)
            ventana.overrideredirect(True)
            ventana.title("ConXml")
            ventana.protocol("WM_DELETE_WINDOW", raiz.destroy)
            ventana.geometry(f"{w}x{h}+{x}+{y}")
            self.lienzo = tk.Canvas(ventana, highlightthickness=0, bg="#172238")
            self.lienzo.pack(fill="both", expand=True)
            self.imagen = self.lienzo.create_image(0, 0, anchor="nw")
            self._cuadro(0)
            ventana.update_idletasks()
            ventana.lift()
            ventana.grab_set()
            self.detener_audio = _sonar()
            self.inicio = time.monotonic()
            self._actualizar()
        except Exception:
            logger.exception("No se pudo abrir la animación de inicio")
            self._cerrar()

    def terminar(self, continuar: Callable[[], None], *, sobre_selector: bool):
        """Funde sobre el selector listo o, si se requiere un diálogo, ábrelo después."""
        if self.ventana is None:
            continuar()
            return
        self.continuar = continuar
        self.sobre_selector = sobre_selector

    def al_estabilizarse(self, raiz, preparar):
        """Reserva la pausa final del logo para construir los widgets del selector."""
        if self.ventana is None:
            preparar()
        else:
            self.preparar = preparar
            self.timer_preparacion = raiz.after(FIN_MOVIMIENTO_MS, self._preparar)

    def _preparar(self):
        self.timer_preparacion = None
        preparar, self.preparar = self.preparar, None
        if preparar is not None:
            preparar()

    def _dibujar(self, imagen):
        if imagen.size != self.tamano:
            imagen = imagen.resize(self.tamano, Image.Resampling.BILINEAR)
        if self.foto is None:
            self.foto = ImageTk.PhotoImage(imagen, master=self.lienzo)
            self.lienzo.itemconfigure(self.imagen, image=self.foto)
        else:
            self.foto.paste(imagen)

    def _cuadro(self, t):
        # WebP agrupa cuadros idénticos. Seguir sus tiempos evita desfases con el audio.
        if t < self.fin_cuadro:
            return
        while self.fin_cuadro <= t:
            if self.fin_cuadro:
                if self.animacion.tell() == self.animacion.n_frames - 1:
                    self.fin_cuadro = math.inf
                    break
                self.animacion.seek(self.animacion.tell() + 1)
            self.animacion.load()
            info = self.animacion.info
            if info["duration"] <= 0:
                raise ValueError("Duración de cuadro inválida")
            self.fin_cuadro = (info["timestamp"] + info["duration"]) / 1000
        self._dibujar(self.animacion)

    def _esperar(self, t):
        if self.indicador is None:
            self.luz = None
            try:
                with Image.open(_recurso("inicio_luz.webp")) as luz:
                    if luz.size == self.animacion.size:
                        self.luz = luz.convert(self.animacion.mode)
            except (OSError, ValueError):
                logger.warning("Brillo de espera no disponible")
            w, h = self.tamano
            radio = w * .009
            x, y = w / 2, h * .76 + w * .01
            caja = (x - radio, y - radio, x + radio, y + radio)
            self.lienzo.create_oval(*caja, width=w * .0022, outline="#30435b")
            self.indicador = self.lienzo.create_arc(*caja, width=w * .0022, style="arc",
                                                    extent=90, outline="#b0eaff")
        if self.luz is not None:
            brillo = (1 - math.cos(math.tau * t / 2.4)) / 2
            self._dibujar(Image.blend(self.animacion, self.luz, brillo))
        self.lienzo.itemconfigure(self.indicador, start=135 - 360 * t / .9)

    def _actualizar(self):
        self.timer = None
        ahora = time.monotonic()
        t = ahora - self.inicio
        try:
            if self.fundido is not None:
                avance = (ahora - self.fundido) / FUNDIDO
                if avance >= 1:
                    self._cerrar()
                    return
                self.ventana.attributes("-alpha", (1 + math.cos(math.pi * avance)) / 2)
                siguiente = ahora + .016
            elif t < MINIMO:
                self._cuadro(t)
                siguiente = self.inicio + min(self.fin_cuadro, MINIMO)
            elif self.continuar is None:
                self._cuadro(MINIMO)
                self._esperar(t - MINIMO)
                siguiente = ahora + .033
            else:
                self.fundido = ahora
                if self.sobre_selector:
                    self._continuar()
                    self.ventana.lift()
                siguiente = ahora + .016
            ms = max(1, math.ceil(1000 * (siguiente - time.monotonic())))
            self.timer = self.ventana.after(ms, self._actualizar)
        except Exception:
            logger.exception("Se interrumpió la animación de inicio")
            self._cerrar()

    def _continuar(self):
        continuar, self.continuar = self.continuar, None
        if continuar is not None:
            continuar()

    def _cerrar(self):
        if self.timer_preparacion is not None:
            # Si falla un cuadro, evitar una espera sin ventana hasta el segundo 3.3.
            self.ventana.master.after_cancel(self.timer_preparacion)
        if self.ventana is not None:
            self.ventana.destroy()
        elif self.animacion is not None:
            self.animacion.close()
        self._preparar()
        self._continuar()

    def _al_destruir(self, evento):
        if evento.widget is not self.ventana:
            return
        if self.timer:
            self.ventana.after_cancel(self.timer)
        self.ventana = None
        self.animacion.close()
        if self.detener_audio:
            try:
                self.detener_audio()
            except (OSError, RuntimeError):
                logger.warning("No se pudo detener el sonido de inicio")
