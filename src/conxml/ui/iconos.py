"""Iconos de trazo uniforme, dibujados a alta resolución para pantallas HiDPI."""

import customtkinter as ctk
from PIL import Image, ImageDraw


def icono(nombre: str, color: str, tamano: int = 18) -> ctk.CTkImage:
    escala = 4
    imagen = Image.new("RGBA", (24 * escala, 24 * escala))
    dibujo = ImageDraw.Draw(imagen)

    def linea(puntos):
        dibujo.line([(x * escala, y * escala) for x, y in puntos], fill=color, width=2 * escala, joint="curve")

    def caja(coords):
        dibujo.rounded_rectangle(tuple(n * escala for n in coords), radius=2 * escala,
                                  outline=color, width=2 * escala)

    if nombre == "resumen":
        for x, y in ((3, 3), (14, 3), (3, 14), (14, 14)):
            caja((x, y, x + 7, y + 7))
    elif nombre == "boveda":
        linea([(3, 19), (3, 5), (10, 5), (12, 8), (21, 8), (21, 19), (3, 19)])
    elif nombre == "expediente":
        caja((3, 7, 21, 20))
        linea([(8, 7), (8, 4), (16, 4), (16, 7)])
        linea([(3, 12), (21, 12)])
        linea([(12, 11), (12, 15)])
    elif nombre == "vencimientos":
        caja((3, 5, 21, 21))
        linea([(3, 10), (21, 10)])
        for x in (8, 16):
            linea([(x, 3), (x, 7)])
        linea([(8, 15), (11, 18), (16, 13)])
    elif nombre in ("validar", "opinion"):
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
        linea([(3, 7), (20, 7), (16, 3)])
        linea([(21, 17), (4, 17), (8, 21)])
    elif nombre == "clientes":
        dibujo.ellipse((8*escala, 3*escala, 16*escala, 11*escala), outline=color, width=2*escala)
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
        for puntos in ([(9, 3), (3, 3), (3, 9)], [(15, 3), (21, 3), (21, 9)],
                       [(3, 15), (3, 21), (9, 21)], [(15, 21), (21, 21), (21, 15)]):
            linea(puntos)
    elif nombre == "restaurar":
        for puntos in ([(3, 9), (9, 9), (9, 3)], [(15, 3), (15, 9), (21, 9)],
                       [(3, 15), (9, 15), (9, 21)], [(15, 21), (15, 15), (21, 15)]):
            linea(puntos)
    elif nombre == "menu":
        for y in (6, 12, 18):
            linea([(4, y), (20, y)])
    elif nombre == "ayuda":
        dibujo.ellipse((3*escala, 3*escala, 21*escala, 21*escala), outline=color, width=2*escala)
        linea([(12, 10), (12, 17)])
        dibujo.ellipse((11*escala, 6*escala, 13*escala, 8*escala), fill=color)
    else:
        linea([(5, 21), (5, 3), (14, 3), (19, 8), (19, 21), (5, 21)])
        linea([(14, 3), (14, 8), (19, 8)])
        for y in (12, 16):
            linea([(9, y), (15, y)])
    return ctk.CTkImage(light_image=imagen, dark_image=imagen, size=(tamano, tamano))
