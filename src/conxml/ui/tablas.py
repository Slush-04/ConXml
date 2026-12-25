"""Reglas compartidas para presentar texto y cantidades en tablas."""
import tkinter.font as tkfont

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import TYPE_CHECKING

from conxml.catalog.columnas_visor import COLUMNAS_MONETARIAS

if TYPE_CHECKING:
    from conxml.ui.tabla_visor import TablaVisor


def formato_monto(valor, *, moneda=True):
    """Presenta importes con separador de miles y dos decimales."""
    if valor in (None, ""):
        return ""
    texto = str(valor)
    try:
        numero = Decimal(texto.replace("$", "").replace(",", "").strip())
        if not numero.is_finite():
            return texto
        numero = numero.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return texto
    signo = "-" if numero < 0 else ""
    prefijo = "$" if moneda else ""
    return f"{signo}{prefijo}{abs(numero):,.2f}"


def ajustar_columnas(tabla: "TablaVisor", *, minimo=70, maximo=480):
    """Mide las columnas visibles con las fuentes del visor."""
    font = tkfont.Font(root=tabla, font=tabla.sheet.ops.table_font)
    font_bold = tkfont.Font(root=tabla, font=tabla.sheet.ops.header_font)
    cache = getattr(tabla, '_mediciones_texto', None)
    if cache is None:
        cache = tabla._mediciones_texto = {}
    escala = float(tabla.tk.call('tk', 'scaling'))
    firma = (tuple(sorted(font.actual().items())), escala)
    firma_bold = (tuple(sorted(font_bold.actual().items())), escala)

    def medir(fuente, texto, estilo):
        clave = (estilo, texto)
        if clave not in cache:
            if len(cache) >= 4096:
                del cache[next(iter(cache))]
            cache[clave] = fuente.measure(texto)
        return cache[clave]

    items = tabla.get_children()
    anchos = {}
    for col in tabla["displaycolumns"]:
        header_text = tabla.heading(col)["text"]
        w_max = medir(font_bold, str(header_text), firma_bold) + 24
        medidos = set()
        for item in items:
            if w_max >= maximo:
                break
            val = tabla.set(item, col)
            if val is not None and val != "":
                texto = formato_monto(val) if tabla.es_monetaria(col) else str(val)
                if texto in medidos:
                    continue
                medidos.add(texto)
                w = max(medir(font, linea, firma) for linea in texto.split("\n")) + 24
                if w > w_max:
                    w_max = w
        ancho_final = max(minimo, min(w_max, maximo))
        anchos[col] = ancho_final
    tabla.ajustar_anchos(anchos)
