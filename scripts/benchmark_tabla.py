"""Medir en escritorio con PYTHONPATH=src python scripts/benchmark_tabla.py.

Genera una página sintética y 240 gestos. El ciclo incluye la cola de Tk
y el pintado de la ventana. No mide la frecuencia física del monitor.
"""
from statistics import median
from time import perf_counter
import tkinter as tk

from conxml.ui.tabla_visor import TablaVisor


def medir(raiz):
    raiz.geometry("1560x730")
    tabla = TablaVisor(raiz, [f"c{i}" for i in range(36)])
    tabla.pack(fill="both", expand=True)
    for i in range(0, 36, 2):
        tabla.column(f"c{i}", monetaria=True)
    for i in range(150):
        valores = [i * 100 + j + .25 if j % 2 == 0 else f"Fila {i} col {j}" for j in range(36)]
        tabla.insert("", "end", values=valores)
    raiz.update()

    lienzo = tabla.sheet.MT
    pintar = lienzo.main_table_redraw_grid_and_text
    tiempos = []
    preciso = raiz.tk.call("info", "commands", "tk::PreciseScrollDeltas")

    def cronometrar(*args, **kw):
        inicio = perf_counter()
        resultado = pintar(*args, **kw)
        tiempos.append((perf_counter() - inicio) * 1000)
        return resultado

    lienzo.main_table_redraw_grid_and_text = cronometrar
    print("Tk", raiz.tk.call("info", "patchlevel"), "área visible", lienzo.winfo_width(), lienzo.winfo_height())
    print("Medianas en ms por gesto       redibujado    ciclo de Tk")
    for dx, dy in ((3, 2), (0, 12), (23, 0), (-19, -13)):
        ciclos, dibujos = [], []
        for _ in range(60):
            tiempos.clear()
            inicio = perf_counter()
            if preciso:
                lienzo.event_generate("<TouchpadScroll>", delta=(-dx << 16) | (-dy & 0xffff))
            else:
                tabla._desplazar_preciso(dx, dy)
            raiz.update()
            ciclos.append((perf_counter() - inicio) * 1000)
            dibujos.append(sum(tiempos))
        print(f"dx={dx:3} dy={dy:3} {median(dibujos):23.2f} {median(ciclos):14.2f}")


if __name__ == "__main__":
    raiz = tk.Tk()
    try:
        medir(raiz)
    finally:
        raiz.destroy()
