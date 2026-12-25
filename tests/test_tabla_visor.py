"""Paginación, selección y copia sin modificar los datos del catálogo."""
import tkinter as tk

import pytest

from conxml.ui.tabla_visor import TablaVisor


@pytest.fixture
def tabla():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(str(exc))
    root.geometry('800x500')
    tabla = TablaVisor(root, ['uuid', 'total'])
    tabla.pack(fill='both', expand=True)
    for i in range(301):
        tabla.insert('', 'end', values=(f'UUID-{i}', i))
    root.update()
    yield tabla
    root.destroy()


def test_paginas_de_150_y_ultima_incompleta(tabla):
    assert len(tabla.sheet.get_sheet_data()) == 150
    tabla.sheet.set_yview(0.5)
    tabla.cambiar_pagina(1)
    tabla.update()
    assert tabla.sheet.MT.yview()[0] == 0
    assert tabla.sheet.get_sheet_data()[0] == ['UUID-150', 150]
    tabla.cambiar_pagina(1)
    tabla.update()
    assert tabla.sheet.get_sheet_data() == [['UUID-300', 300]]
    tabla.cambiar_pagina(1)
    tabla.update()
    assert tabla._pagina == 2
    tabla.delete(*tabla.get_children())
    tabla.update()
    assert tabla._pagina == 0
    assert tabla.sheet.get_sheet_data() == []


def test_copia_celda_y_seleccion_en_segunda_pagina(tabla):
    tabla.cambiar_pagina(1)
    tabla.update()
    tabla.sheet.select_cell(0, 0)
    assert tabla.selection() == (tabla.items_pagina()[0],)
    tabla.sheet.copy()
    assert tabla.clipboard_get().strip() == 'UUID-150'
    assert tabla.item(tabla.selection()[0], 'values') == ('UUID-150', 150)
    tabla.cambiar_pagina(-1)
    tabla.update()
    assert tabla.selection() == ()


def test_orden_global_y_columnas_ocultas(tabla):
    tabla.ordenar(reversed(tabla.get_children()))
    tabla.configure(displaycolumns=['total'])
    tabla.update()
    assert tabla.sheet.get_sheet_data()[0] == ['UUID-300', 300]
    tabla.sheet.select_cell(0, 0)
    tabla.sheet.copy()
    assert tabla.clipboard_get().strip() == '300'
    assert tabla.item(tabla.selection()[0], 'values')[0] == 'UUID-300'


def test_estados_y_seleccion_al_cambiar_de_pagina(tabla):
    tabla.tag_configure("alerta", foreground="#990000")
    tabla.tag_configure("total", background="#ABCDEF")
    tabla.delete(*tabla.get_children())
    for i in range(tabla.TAM_PAGINA + 1):
        tabla.insert("", "end", iid=str(i), values=("Documento", i),
                     tags=("alerta", "total") if i == 0 else ())
    tabla.update()
    assert tabla.sheet.MT.row_options[0]["highlight"][:2] == ("#ABCDEF", "#990000")
    assert tabla._barra_paginacion.winfo_ismapped()
    tabla.focus("0")
    assert tabla.selection() == ("0",)
    tabla.cambiar_pagina(1)
    tabla.update()
    assert tabla.selection() == ()
    assert "highlight" not in tabla.sheet.MT.row_options.get(0, {})
    tabla.delete(*tabla.get_children())
    tabla.update()
    assert not tabla._barra_paginacion.winfo_ismapped()


def test_las_pantallas_usan_el_visor_comun():
    import ast
    from pathlib import Path
    from conxml import ui

    for archivo in Path(ui.__file__).parent.rglob("*.py"):
        if archivo.name == "tabla_visor.py":
            continue
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.Call):
                clase = getattr(nodo.func, "attr", getattr(nodo.func, "id", None))
                assert clase not in {"Treeview", "Sheet"}, f"Usa TablaVisor en {archivo}:{nodo.lineno}"


def test_orden_de_importes_y_alineacion(tabla):
    from types import SimpleNamespace

    tabla.delete(*tabla.get_children())
    for monto in ("$ 1,200.00", "$ 90.00", "$ 0.00"):
        tabla.insert("", "end", values=("Factura", monto))
    tabla.update()
    tabla.selection_set(tabla.get_children()[0])
    tabla.ordenar_cabecera(SimpleNamespace(widget=tabla.sheet.CH, x=tabla.sheet.MT.col_positions[1] + 10))
    tabla.update()
    assert not tabla.selection()
    for col in range(2):
        assert tabla.sheet.CH.get_cell_align(col) == "n"
        assert tabla.sheet.MT.get_cell_align(0, col) == "n"
    assert tabla.sheet.get_cell_data(0, 1, get_displayed=True) == "$0.00"
    assert [tabla.set(i, "total") for i in tabla.get_children()] == ["$ 0.00", "$ 90.00", "$ 1,200.00"]


def test_resumen_ajusta_altura_y_reparte_ancho_sin_perder_seleccion(tabla):
    from conxml.ui.tablas import ajustar_columnas

    columnas = ("Dirección", "Tipo", "Moneda", "Estado", "SAT", "ConXml", "Diferencia")
    tabla.delete(*tabla.get_children())
    tabla.configure(columns=columnas)
    for i in range(3):
        tabla.insert("", "end", iid=str(i), values=(
            "Emitidos", "I", "MXN", "Vigente", "$ 38,085.12", "$ 38,085.12", "$ 0.00"))
    ajustar_columnas(tabla)
    minimos = [tabla.column(c, "width") for c in columnas]
    raiz = tabla.winfo_toplevel()
    raiz.geometry("1100x550")
    raiz.update()
    tabla.selection_set("1")
    hoja = tabla.sheet
    for ancho in (1150, 450, 1050):
        raiz.geometry(f"{ancho}x550")
        raiz.update()
        assert tabla.selection() == ("1",)
        assert 0 <= hoja.MT.winfo_height() - hoja.MT.row_positions[-1] <= 2
        assert not hoja.yscroll_showing
        if ancho < sum(minimos):
            assert hoja.xscroll_showing
            assert hoja.get_column_widths() == minimos
        else:
            assert not hoja.xscroll_showing
            assert all(w >= base for w, base in zip(hoja.get_column_widths(), minimos))
            assert hoja.MT.xview() == (0.0, 1.0)
            assert 0 <= hoja.MT.winfo_width() - hoja.MT.col_positions[-1] <= 3


def test_ultima_pagina_corta_y_regreso_a_lista_larga(tabla):
    hoja = tabla.sheet
    assert hoja.yscroll_showing
    tabla.cambiar_pagina(2)
    tabla.update()
    assert not hoja.yscroll_showing
    assert hoja.MT.winfo_height() <= tabla.ALTO_FILA + 2
    assert tabla._barra_paginacion.winfo_y() == hoja.winfo_height()
    tabla.cambiar_pagina(-1)
    tabla.update()
    assert hoja.yscroll_showing
    assert hoja.winfo_height() + tabla._barra_paginacion.winfo_height() == tabla.winfo_height()


def test_moneda_solo_en_importes_y_sin_modificar_valores(tabla):
    from decimal import Decimal

    tabla.delete(*tabla.get_children())
    tabla.configure(columns=("total", "folio", "anio", "iva_16", "saldo", "importe", "otro"))
    tabla.column("otro", monetaria=True)
    valores = (1000, "001000", 2026, Decimal("12.345"), -2500, None, 0)
    tabla.insert("", "end", iid="a", values=valores)
    tabla.update()
    assert tabla.sheet.get_sheet_data(get_displayed=True) == [[
        "$1,000.00", "001000", "2026", "$12.35", "-$2,500.00", "", "$0.00"]]
    assert tabla.item("a", "values") == valores
    tabla.sheet.select_cell(0, 0)
    tabla.sheet.copy()
    assert tabla.clipboard_get().strip() == "1000"
    tabla.column("total", monetaria=False)
    tabla.update()
    assert tabla.sheet.get_cell_data(0, 0, get_displayed=True) == "1000"


def test_render_incremental_equivale_a_repintar_la_vista(tabla):
    """Compara lo que realmente pinta Canvas tras cruces parciales y saltos."""
    mt = tabla.sheet.MT
    tabla.delete(*tabla.get_children())
    tabla.configure(columns=['folio', 'total', 'concepto', 'estatus', 'nombre', 'saldo'])
    for clave in tabla['columns']:
        tabla.column(clave, width=224)
    tabla.tag_configure('aviso', background='#FFF0CC')
    for n in range(150):
        tabla.insert('', 'end', values=(n, n + .25, f'Concepto {n}', 'Cancelado', 'Cliente', n),
                     tags=('aviso',) if n % 4 == 0 else ())
    tabla.update()
    tabla.sheet.select_row(4)
    tabla.sheet.refresh()

    def imagen():
        # Tk añade «current» al objeto bajo el puntero, incluso sin moverlo.
        return sorted((tuple(tag for tag in mt.gettags(i) if tag != 'current'),
                       tuple(mt.coords(i)), mt.itemcget(i, 'fill'),
                       mt.itemcget(i, 'text') if i in mt.disp_text else '')
                      for i in (*mt.disp_text, *mt.disp_high))

    for dx, dy in [(2, 1), (66, 26), (160, 38), (-39, -23), (3000, 7000), (-200, -84), (-3000, -7000)]:
        tabla._desplazar_preciso(dx, dy)
        tabla.update()
        parcial = imagen()
        tabla.sheet.refresh()
        assert parcial == imagen()
        assert mt.canvasx(0) == mt.CH.canvasx(0)
    assert tabla.sheet.get_selected_rows() == {4}


def test_render_recicla_celdas_y_eventos_al_desplazarse(tabla, monkeypatch):
    mt = tabla.sheet.MT
    tabla.column('uuid', width=850)
    tabla.update()
    # Dejar que tksheet termine los ajustes iniciales antes de medir los gestos.
    listo = tk.BooleanVar(master=tabla)
    tabla.after(tabla.sheet.after_redraw_time_ms + 1, lambda: listo.set(True))
    tabla.wait_variable(listo)
    pintar = mt._redraw_precache_cells
    cantidades = []

    def medir(**kw):
        cantidades.append((kw['text_end_row'] - kw['text_start_row']) *
                          (kw['text_end_col'] - kw['text_start_col']))
        return pintar(**kw)

    monkeypatch.setattr(mt, '_redraw_precache_cells', medir)
    tabla.sheet.refresh()
    completa = cantidades.pop()
    def comandos_persistentes():
        # Los temporizadores de repintado se eliminan al vencer. Comparar los
        # identificadores del resto detecta incluso reemplazos con igual conteo.
        temporales = {mt.tk.call('after', 'info', timer)[0]
                      for timer in mt.tk.call('after', 'info')}
        return tuple(set(widget._tclCommands) - temporales for widget in (mt, mt.CH))

    comandos = comandos_persistentes()
    for _ in range(12):
        cantidades.clear()
        tabla._desplazar_preciso(3, 5)
        tabla.update()
        assert sum(cantidades) < completa
    assert comandos == comandos_persistentes()
    tabla.cambiar_pagina(1)
    tabla.update()
    assert any(mt.itemcget(i, 'text') == 'UUID-150' for i in mt.disp_text)


def test_barras_reutilizan_texto_y_respetan_cambio_de_columnas(tabla):
    tabla.column('uuid', width=910)
    tabla.update()
    mt = tabla.sheet.MT
    tabla.sheet.refresh()
    texto = next(i for i in mt.disp_text if mt.itemcget(i, 'text') == 'UUID-5')
    for barra, fraccion in ((tabla.sheet.yscroll, 0.02), (tabla.sheet.xscroll, 0.15)):
        tabla.tk.call(barra.cget('command'), 'moveto', fraccion)
    assert mt.canvasy(0) > 0
    assert mt.canvasx(0) == mt.CH.canvasx(0) > 0
    assert texto in mt.disp_text and mt.itemcget(texto, 'text') == 'UUID-5'
    tabla.configure(displaycolumns=['total'])
    tabla.update()
    assert all(mt.itemcget(i, 'text').startswith('$') for i in mt.disp_text)
