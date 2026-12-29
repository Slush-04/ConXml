"""Iconos de trazo uniforme, dibujados a alta resolución para pantallas HiDPI."""

import sys
import tempfile
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk


def _foto(imagen: Image.Image, tamano: tuple[int, int], master=None):
    ancho, alto = tamano
    if sys.platform == "darwin":
        tipos = master.tk.call("image", "types") if master is not None else tk.image_types()
    else:
        tipos = ()
    if "nsimage" in tipos:
        # Tk Aqua separa los puntos de la interfaz de los píxeles del PNG.
        # nsimage carga el archivo al crearse y no necesita conservarlo.
        try:
            with tempfile.NamedTemporaryFile(suffix=".png") as archivo:
                retina = imagen.resize((2 * ancho, 2 * alto), Image.Resampling.LANCZOS)
                retina.save(archivo, format="PNG")
                archivo.flush()
                return tk.Image("nsimage", master=master, cnf={
                    "as": "file", "source": archivo.name, "width": ancho, "height": alto,
                })
        except (OSError, tk.TclError):
            pass
    return ImageTk.PhotoImage(imagen.resize(tamano, Image.Resampling.LANCZOS), master=master)


class Icono(ctk.CTkImage):
    """Conserva el tamaño lógico y reutiliza cada resolución dentro del mismo icono."""

    def __init__(self, imagen: Image.Image, tamano: tuple[int, int], master=None):
        super().__init__(light_image=imagen, dark_image=imagen, size=tamano)
        self.master = master
        self._fotos = {}

    def configure(self, **kwargs):
        self._fotos.clear()
        super().configure(**kwargs)

    def create_scaled_photo_image(self, widget_scaling, appearance_mode):
        tamano = tuple(max(1, round(lado * widget_scaling)) for lado in self.cget("size"))
        imagen = self.cget("dark_image" if appearance_mode == "dark" else "light_image")
        if imagen is None:
            imagen = self.cget("light_image") or self.cget("dark_image")
        clave = (tamano, imagen is self.cget("light_image"))
        if clave not in self._fotos:
            self._fotos[clave] = _foto(imagen, tamano, self.master)
        return self._fotos[clave]


def icono_tabla(nombre: str) -> ctk.CTkImage:
    """Muestra el área útil de los PNG originales sin deformar el dibujo."""
    area, tamano = {
        "excel": ((128, 128, 896, 896), (20, 20)),
        "columnas": ((48, 90, 464, 422), (20, 16)),
        "validar": ((196, 116, 828, 908), (19, 24)),
    }[nombre]
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    with Image.open(base / "assets" / f"boton_{nombre}.png") as archivo:
        imagen = archivo.crop(area)
    return Icono(imagen, tamano)


def iconos_actualizacion(master, color):
    """Flecha móvil con el contorno fijo para el aviso de descarga."""
    cuadros = []
    for dy in range(5):
        imagen = Image.new("RGBA", (144, 144))
        dibujo = ImageDraw.Draw(imagen)
        dibujo.ellipse((6, 6, 138, 138), outline=color, width=11)
        y = 84 + 6 * dy
        dibujo.line((72, y - 56, 72, y), fill=color, width=12)
        dibujo.line([(45, y - 26), (72, y), (99, y - 26)], fill=color, width=12, joint="curve")
        cuadros.append(Icono(imagen, (22, 22), master))
    return cuadros


def icono(nombre: str, color: str, tamano: int = 18, *, master=None) -> Icono:
    escala = 6
    imagen = Image.new("RGBA", (24 * escala, 24 * escala))
    dibujo = ImageDraw.Draw(imagen)

    trazo = 2 * escala

    def puntos(coords):
        return tuple(round(n * escala) for n in coords)

    def linea(vertices):
        dibujo.line([puntos(v) for v in vertices], fill=color, width=trazo, joint="curve")
        for x, y in (vertices[0], vertices[-1]):
            dibujo.ellipse(puntos((x - 1, y - 1, x + 1, y + 1)), fill=color)

    def caja(coords, radio=2):
        dibujo.rounded_rectangle(puntos(coords), radius=radio * escala, outline=color, width=trazo)

    def circulo(x, y, radio):
        dibujo.ellipse(puntos((x - radio, y - radio, x + radio, y + radio)), outline=color, width=trazo)

    if nombre == "buzon":
        caja((2, 5, 22, 19))
        linea([(3, 6), (12, 13), (21, 6)])
    elif nombre == "resumen":
        for x, y in ((2, 2), (13, 2), (2, 13), (13, 13)):
            caja((x, y, x + 9, y + 9), 2.5)
    elif nombre == "almacenamiento":
        dibujo.ellipse(puntos((3, 2, 21, 10)), outline=color, width=trazo)
        for x in (4, 20):
            linea([(x, 6), (x, 18)])
        for y in (12, 18):
            dibujo.arc(puntos((3, y - 4, 21, y + 4)), start=0, end=180, fill=color, width=trazo)
    elif nombre == "boveda":
        linea([(3, 8), (3, 6), (4, 5), (10, 5), (13, 8)])
        caja((2, 7, 22, 21), 3)
    elif nombre == "admin40":
        linea([(7, 7), (2, 12), (7, 17)])
        linea([(17, 7), (22, 12), (17, 17)])
        linea([(14, 4), (10, 20)])
    elif nombre == "nomina":
        linea([(4, 21), (4, 3), (7, 5), (10, 3), (14, 5), (17, 3), (20, 5), (20, 21),
               (16, 19), (12, 21), (8, 19), (4, 21)])
        for y in (10, 14):
            linea([(8, y), (13, y)])
            linea([(16, y), (16, y)])
    elif nombre == "diot":
        linea([(3, 3), (3, 21), (21, 21)])
        for x, y in ((8, 11), (13.5, 5), (19, 8)):
            linea([(x, 16), (x, y)])
    elif nombre == "cotejo":
        circulo(10.5, 10.5, 9)
        linea([(16.5, 16.5), (21, 21)])
        linea([(7, 10.5), (9.5, 13), (14, 8.5)])
    elif nombre == "opinion":
        linea([(12, 2), (20, 5), (20, 11), (19, 15), (16, 19), (12, 22), (8, 19),
               (5, 15), (4, 11), (4, 5), (12, 2)])
        linea([(8.5, 11.5), (11, 14), (16, 9)])
    elif nombre == "constancia":
        caja((2, 4, 22, 20), 3)
        circulo(8.5, 10.5, 2.8)
        linea([(6, 15.5), (8.5, 14.5), (11, 15.5)])
        for y in (10, 14):
            linea([(15, y), (18, y)])
    elif nombre == "certificados":
        circulo(15.5, 8.5, 6.5)
        linea([(11.5, 12.5), (3, 21), (7, 21), (7, 18), (10, 18), (10, 16), (13, 13)])
        linea([(17, 7), (17, 7)])
    elif nombre == "actualizar":
        dibujo.arc(puntos((2, 2, 22, 22)), start=25, end=320, fill=color, width=trazo)
        linea([(19, 2), (19, 7), (14, 7)])
    elif nombre == "editar":
        linea([(4, 15), (16, 3), (21, 8), (9, 20), (3, 21), (4, 15)])
        linea([(13, 6), (18, 11)])
    elif nombre == "entrar":
        linea([(10, 4), (20, 4), (20, 20), (10, 20)])
        linea([(3, 12), (14, 12)])
        linea([(9, 7), (14, 12), (9, 17)])
    elif nombre == "expediente":
        caja((3, 7, 21, 20))
        linea([(8, 7), (8, 4), (16, 4), (16, 7)])
        linea([(3, 12), (21, 12)])
        linea([(12, 11), (12, 15)])
    elif nombre in ("vencimientos", "calendario"):
        caja((3, 5, 21, 21))
        linea([(3, 10), (21, 10)])
        for x in (8, 16):
            linea([(x, 3), (x, 7)])
        if nombre == "vencimientos":
            linea([(8, 15), (11, 18), (16, 13)])
    elif nombre == "validar":
        caja((3, 3, 21, 21))
        linea([(6, 12), (10, 16), (18, 8)])
    elif nombre == "guardar":
        linea([(4, 21), (4, 3), (16, 3), (21, 8), (21, 21), (4, 21)])
        linea([(8, 3), (8, 9), (15, 9), (15, 3)])
        caja((8, 13, 17, 20))
    elif nombre == "papelera":
        linea([(3, 7), (21, 7)])
        linea([(9, 6), (9, 3), (15, 3), (15, 6)])
        linea([(6, 8), (7, 21), (17, 21), (18, 8)])
    elif nombre == "recuperar":
        linea([(3, 4), (3, 10), (9, 10)])
        linea([(4, 9), (8, 5), (14, 4), (19, 7), (21, 12),
               (19, 17), (15, 20), (9, 20), (5, 17)])
    elif nombre == "descargas":
        linea([(12, 3), (12, 15)])
        linea([(7, 10), (12, 15), (17, 10)])
        linea([(4, 16), (4, 21), (20, 21), (20, 16)])
    elif nombre == "pagos":
        linea([(3, 7), (20, 7)])
        linea([(16, 3), (20, 7), (16, 11)])
        linea([(21, 17), (4, 17)])
        linea([(8, 13), (4, 17), (8, 21)])
    elif nombre == "clientes":
        circulo(12, 7, 5)
        linea([(4, 21), (4, 18), (7, 15), (17, 15), (20, 18), (20, 21)])
    elif nombre == "ajustes":
        for y, x in ((5, 8), (12, 16), (19, 10)):
            linea([(3, y), (21, y)])
            dibujo.ellipse(((x-2)*escala, (y-2)*escala, (x+2)*escala, (y+2)*escala), fill=color)
    elif nombre == "columnas":
        caja((3, 4, 21, 20))
        for x in (9, 15):
            linea([(x, 4), (x, 20)])
    elif nombre == "excel":
        caja((8, 3, 21, 21))
        for y in (9, 15):
            linea([(13, y), (21, y)])
        linea([(15, 3), (15, 21)])
        dibujo.rectangle((2*escala, 7*escala, 12*escala, 17*escala), fill=color)
        dibujo.line((4*escala, 9*escala, 10*escala, 15*escala), fill="#FFFFFF", width=2*escala)
        dibujo.line((10*escala, 9*escala, 4*escala, 15*escala), fill="#FFFFFF", width=2*escala)
    elif nombre == "ampliar":
        for vertices in ([(9, 3), (3, 3), (3, 9)], [(15, 3), (21, 3), (21, 9)],
                       [(3, 15), (3, 21), (9, 21)], [(15, 21), (21, 21), (21, 15)]):
            linea(vertices)
    elif nombre == "restaurar":
        for vertices in ([(3, 9), (9, 9), (9, 3)], [(15, 3), (15, 9), (21, 9)],
                       [(3, 15), (9, 15), (9, 21)], [(15, 21), (15, 15), (21, 15)]):
            linea(vertices)
    elif nombre == "menu":
        for y in (6, 12, 18):
            linea([(4, y), (20, y)])
    elif nombre == "ayuda":
        circulo(12, 12, 10.5)
        dibujo.arc(puntos((8, 6, 16, 13)), start=180, end=450, width=trazo, fill=color)
        linea([(12, 12), (12, 13.5)])
        linea([(12, 17), (12, 17)])
    else:
        linea([(5, 21), (5, 3), (14, 3), (19, 8), (19, 21), (5, 21)])
        linea([(14, 3), (14, 8), (19, 8)])
        for y in (12, 16):
            linea([(9, y), (15, y)])
    return Icono(imagen, (tamano, tamano), master)
