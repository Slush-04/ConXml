"""Tabla de solo lectura con selección de celdas y páginas de 150 filas.

Admite datos locales o páginas obtenidas de SQLite. En modo remoto solo conserva
las filas de la página actual; las operaciones sobre toda la vista pertenecen al lector.
"""
import tkinter as tk
from types import SimpleNamespace

import customtkinter as ctk
from tksheet import Sheet

from conxml.ui import theme as th


class TablaVisor(tk.Frame):
    TAM_PAGINA = 150

    def __init__(self, master, columns, *, paginacion_automatica=False, seleccion_por_filas=False):
        super().__init__(master, bg=th.FONDO_TABLA)
        self._columnas = list(columns)
        self._visibles = list(columns)
        self._cabeceras = {c: {'text': c, 'command': None} for c in columns}
        self._anchos = {c: 120 for c in columns}
        self._filas = {}
        self._orden = []
        self._pagina = 0
        self._pagina_solicitada = None
        self._total_remoto = None
        self._cargar_pagina = None
        self._paginacion_automatica = paginacion_automatica
        self._siguiente_id = 0
        self._orden_columna = None
        self._orden_desc = False
        self._pendiente = None
        self._delta_touchpad_x_pendiente = 0.0
        self._delta_touchpad_y_pendiente = 0.0
        self._unidades_x_pendientes = 0
        self._unidades_y_pendientes = 0
        self._desplazamiento_pendiente = None
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.sheet = Sheet(
            self, data=[], headers=list(columns),
            show_row_index=False, show_top_left=False,
            show_default_header_for_empty=False,
            default_row_height=27, default_header_height=30,
            header_align='center', align='center', table_wrap='', header_wrap='', allow_cell_overflow=False,
            show_vertical_grid=True, table_grid_fg=th.BORDE_SUAVE,
            header_grid_fg=th.BORDE, header_border_fg=th.BORDE,
            display_selected_fg_over_highlights=False,
            table_selected_cells_bg=th.PRIMARIO_FONDO,
            table_selected_cells_fg=th.PRIMARIO_TEXTO,
            table_selected_cells_border_fg=th.PRIMARIO,
            table_selected_rows_bg=th.PRIMARIO_FONDO,
            table_selected_rows_fg=th.PRIMARIO_TEXTO,
            table_selected_columns_bg=th.PRIMARIO_FONDO,
            table_selected_columns_fg=th.PRIMARIO_TEXTO,
            header_selected_columns_bg=th.PRIMARIO_FONDO,
            header_selected_columns_fg=th.PRIMARIO_TEXTO,
            font=(th.FUENTE, th.TAM_TABLA, 'normal'),
            header_font=(th.FUENTE, th.TAM_TABLA, 'bold'),
            table_bg=th.FONDO_TABLA, table_fg=th.TEXTO,
            header_bg=th.FONDO_TABLA, header_fg=th.TEXTO_SECUNDARIO,
            index_bg=th.FONDO_ENTRADA, index_fg=th.TEXTO,
            **{
                f"{eje}_scroll_{opcion}": valor
                for eje in ("horizontal", "vertical")
                for opcion, valor in {
                    "troughcolor": th.FONDO_ENTRADA, "borderwidth": 0, "relief": "flat",
                    "not_active_bg": th.SCROLL_THUMB, "active_bg": th.SCROLL_THUMB_HOVER,
                    "pressed_bg": th.TEXTO_SECUNDARIO, "not_active_fg": th.TEXTO_SECUNDARIO,
                }.items()
            },
        )
        # Margen para el redondeo acumulado de caracteres en pantallas Retina.
        tabla = self.sheet.MT
        medir = tabla.char_width_fn

        def ancho_caracter(caracter):
            cache = tabla.char_widths[tabla.table_font]
            if caracter not in cache:
                cache[caracter] = medir(caracter) + 1
            return cache[caracter]

        tabla.char_width_fn = ancho_caracter
        self.sheet.enable_bindings('single_select', 'drag_select', 'row_select',
                                   'column_select', 'select_all', 'arrowkeys',
                                   'shift_select', 'ctrl_select', 'copy',
                                   'column_width_resize',
                                   'right_click_popup_menu')
        self.sheet.grid(row=0, column=0, sticky='nsew')
        if seleccion_por_filas:
            self.sheet.disable_bindings('single_select', 'drag_select', 'column_select',
                                        'shift_select', 'ctrl_select', 'select_all', 'arrowkeys')
            self.sheet.MT.bind('<Button-1>', self._seleccionar_fila)
            self.sheet.MT.bind('<Up>', lambda e: self._mover_fila(-1))
            self.sheet.MT.bind('<Down>', lambda e: self._mover_fila(1))
        self._activar_desplazamiento()
        self.sheet.CH.bind('<Double-1>', self.ordenar_cabecera, add='+')
        self.sheet.MT.bind('<Command-c>', lambda e: self.sheet.copy(e), add='+')
        barra = ctk.CTkFrame(self, fg_color=th.FONDO_ENTRADA, corner_radius=0)
        self._barra_paginacion = barra
        barra.grid(row=1, column=0, sticky='ew')
        estilo_boton = dict(width=96, height=28, corner_radius=6,
                            fg_color=th.FONDO_TABLA, hover_color=th.PRIMARIO_FONDO,
                            text_color=th.TEXTO, text_color_disabled=th.TEXTO_DISABLED,
                            border_width=1, border_color=th.BORDE_CONTROL,
                            font=(th.FUENTE, th.TAM_NOTA))
        self._anterior = ctk.CTkButton(barra, text='‹ Anterior',
                                     command=lambda: self.cambiar_pagina(-1), **estilo_boton)
        self._anterior.pack(side='left', padx=8, pady=6)
        self._estado = ctk.CTkLabel(barra, text='', text_color=th.TEXTO_SECUNDARIO,
                                   font=(th.FUENTE, th.TAM_NOTA))
        self._estado.pack(side='left', expand=True)
        self._siguiente = ctk.CTkButton(barra, text='Siguiente ›',
                                      command=lambda: self.cambiar_pagina(1), **estilo_boton)
        self._siguiente.pack(side='right', padx=8, pady=6)
        self._programar()

    def _seleccionar_fila(self, event):
        fila = self.sheet.identify_row(event, allow_end=False)
        if fila is not None and fila < len(self.items_pagina()):
            self.sheet.select_row(fila)
            self.sheet.MT.focus_set()
        else:
            self.sheet.deselect('all')
        return 'break'

    def _mover_fila(self, delta):
        ids = self.items_pagina()
        if ids:
            seleccion = self.selection()
            indice = ids.index(seleccion[0]) if seleccion else (-1 if delta > 0 else len(ids))
            fila = max(0, min(len(ids) - 1, indice + delta))
            self.sheet.select_row(fila)
            self.sheet.see(row=fila)
        return 'break'

    def _activar_desplazamiento(self):
        """Dirige la rueda al eje de la tabla bajo el cursor.

        Shift + rueda permite mover columnas con trackpad o rueda convencional.
        Se devuelve ``break`` para que el contenedor exterior no consuma el gesto.
        """
        lienzos = (self.sheet.MT, self.sheet.CH, self.sheet.RI)
        for lienzo in lienzos:
            lienzo.bind('<MouseWheel>', self._desplazar_vertical)
            lienzo.bind('<Shift-MouseWheel>', self._desplazar_horizontal)
            # Rueda de Linux/X11. Los eventos Shift cubren el eje horizontal.
            lienzo.bind('<Button-4>', self._desplazar_vertical)
            lienzo.bind('<Button-5>', self._desplazar_vertical)
            lienzo.bind('<Shift-Button-4>', self._desplazar_horizontal)
            lienzo.bind('<Shift-Button-5>', self._desplazar_horizontal)
            # Tk 9 dejó de emitir MouseWheel para el gesto de dos dedos; el
            # evento nuevo conserva por separado el movimiento X e Y.
            if self.sheet.tk.call('info', 'commands', 'tk::PreciseScrollDeltas'):
                lienzo.bind('<TouchpadScroll>', self._desplazar_touchpad)

    @staticmethod
    def _unidades_rueda(event):
        numero = getattr(event, 'num', None)
        if numero in (4, 5):
            return -1 if numero == 4 else 1
        delta = getattr(event, 'delta', 0)
        if not delta:
            return 0
        # Windows suele enviar múltiplos de 120; macOS envía deltas pequeños.
        return -max(1, round(abs(delta) / 120)) if delta > 0 else max(1, round(abs(delta) / 120))

    def _desplazar_vertical(self, event):
        unidades = self._unidades_rueda(event)
        if unidades:
            self._unidades_y_pendientes += unidades
            self._programar_desplazamiento()
        return 'break'

    def _desplazar_horizontal(self, event):
        unidades = self._unidades_rueda(event)
        if unidades:
            self._unidades_x_pendientes += unidades
            self._programar_desplazamiento()
        return 'break'

    def _desplazar_touchpad(self, event):
        try:
            delta_x, delta_y = self.sheet.tk.call(
                'tk::PreciseScrollDeltas', int(event.delta)
            )
            delta_x, delta_y = float(delta_x), float(delta_y)
        except (TypeError, ValueError, tk.TclError):
            return 'break'

        # Tk entrega deltas en píxeles; se conservan hasta completar una celda.
        self._delta_touchpad_x_pendiente -= delta_x
        self._delta_touchpad_y_pendiente -= delta_y
        self._programar_desplazamiento()
        return 'break'

    def _programar_desplazamiento(self):
        if self._desplazamiento_pendiente is None:
            # Ejecutar en el siguiente ciclo de eventos evita la espera mínima
            # del timer y el retraso de presentación que observamos con after_idle.
            self._desplazamiento_pendiente = self.after(0, self._aplicar_desplazamiento)

    def _aplicar_desplazamiento(self):
        self._desplazamiento_pendiente = None
        delta_x = self._delta_touchpad_x_pendiente
        delta_y = self._delta_touchpad_y_pendiente
        self._delta_touchpad_x_pendiente = 0.0
        self._delta_touchpad_y_pendiente = 0.0

        unidades_x, unidades_y = self._unidades_x_pendientes, self._unidades_y_pendientes
        self._unidades_x_pendientes = self._unidades_y_pendientes = 0
        mt = self.sheet.MT
        delta_x, movio_x = self._mover_eje(mt, 0, delta_x, unidades_x)
        delta_y, movio_y = self._mover_eje(mt, 1, delta_y, unidades_y)
        self._delta_touchpad_x_pendiente = delta_x
        self._delta_touchpad_y_pendiente = delta_y
        if movio_x or movio_y:
            mt.main_table_redraw_grid_and_text(
                redraw_header=movio_x,
                redraw_row_index=movio_y and mt.show_index,
                set_scrollregion=False,
            )
            mt.fix_views()

    @staticmethod
    def _mover_eje(canvas, eje, delta_pixeles, pasos_rueda):
        """Consume movimiento solo al completar una fila o columna."""
        posiciones = getattr(canvas, 'col_positions' if eje == 0 else 'row_positions', ())
        if len(posiciones) < 2:
            return 0.0, False

        try:
            region = [float(v) for v in canvas.tk.splitlist(canvas.cget('scrollregion'))]
            inicio, fin = (region[0], region[2]) if eje == 0 else (region[1], region[3])
            viewport = float(canvas.winfo_width() if eje == 0 else canvas.winfo_height())
            total = fin - inicio
            if total <= 0:
                return 0.0, False
            actual = float(canvas.canvasx(0) if eje == 0 else canvas.canvasy(0))
            celdas = [float(posicion) for posicion in posiciones]
        except (IndexError, tk.TclError, TypeError, ValueError):
            return 0.0, False

        indice = min(range(len(celdas)), key=lambda i: abs(celdas[i] - actual))
        maximo = max(inicio, fin - viewport)
        indice_maximo = max((i for i, posicion in enumerate(celdas)
                             if posicion <= maximo + 0.5), default=0)
        indice = min(indice, indice_maximo)
        inicial = celdas[indice]

        indice_solicitado = indice + pasos_rueda
        indice = max(0, min(indice_maximo, indice_solicitado))

        pendiente = float(delta_pixeles)
        while pendiente:
            if pendiente > 0:
                if indice >= indice_maximo:
                    pendiente = 0.0
                    break
                distancia = celdas[indice + 1] - celdas[indice]
                if pendiente < distancia:
                    break
                pendiente -= distancia
                indice += 1
            else:
                if indice <= 0:
                    pendiente = 0.0
                    break
                distancia = celdas[indice] - celdas[indice - 1]
                if -pendiente < distancia:
                    break
                pendiente += distancia
                indice -= 1

        destino = celdas[indice]
        movio = abs(destino - inicial) > 0.5
        if movio:
            fraccion = (destino - inicio) / total
            if eje == 0:
                canvas.xview('moveto', fraccion)
            else:
                canvas.yview('moveto', fraccion)
            if eje == 0 and canvas.show_header:
                canvas.CH.xview('moveto', fraccion)
            elif eje == 1 and canvas.show_index:
                canvas.RI.yview('moveto', fraccion)
        return pendiente, movio

    def destroy(self):
        for atributo in ("_pendiente", "_desplazamiento_pendiente"):
            pendiente = getattr(self, atributo, None)
            if pendiente is not None:
                try:
                    self.after_cancel(pendiente)
                except (tk.TclError, ValueError):
                    pass
                setattr(self, atributo, None)
        super().destroy()

    def _programar(self):
        if self._pendiente is None:
            self._pendiente = self.after_idle(self._renderizar)

    def _renderizar(self):
        self._pendiente = None
        cajas = self.sheet.get_all_selection_boxes_with_types() if self._total_remoto is not None else ()
        total = len(self._orden) if self._total_remoto is None else self._total_remoto
        paginas = max(1, (total + self.TAM_PAGINA - 1) // self.TAM_PAGINA)
        self._pagina = min(self._pagina, paginas - 1)
        ids = self.items_pagina()
        self.sheet.set_sheet_data([list(self._filas[i]['values']) for i in ids])
        self.sheet.headers([self._cabeceras[c]['text'] for c in self._columnas])
        self.sheet.display_columns([self._columnas.index(c) for c in self._visibles],
                                   all_columns_displayed=False, redraw=False)
        for i, c in enumerate(self._visibles):
            self.sheet.column_width(i, self._anchos[c], redraw=False)
        inicio = self._pagina * self.TAM_PAGINA + 1 if ids else 0
        self._aplicar_lectura(ids)
        self.sheet.set_options(copy_label="Copiar", select_all_label="Seleccionar todo")
        if self._total_remoto is not None:
            self.sheet.boxes = [((r1, c1, min(r2, len(ids)), min(c2, len(self._visibles))), tipo)
                                for (r1, c1, r2, c2), tipo in cajas
                                if r1 < len(ids) and c1 < len(self._visibles)]
        self.sheet.refresh()
        self._estado.configure(text=f'{inicio}–{inicio + len(ids) - 1 if ids else 0} de {total:,} · Página {self._pagina + 1} de {paginas}')
        navegacion = self._pagina if self._pagina_solicitada is None else self._pagina_solicitada
        self._anterior.configure(state='normal' if navegacion else 'disabled')
        self._siguiente.configure(state='normal' if navegacion + 1 < paginas else 'disabled')
        if self._paginacion_automatica and paginas == 1:
            self._barra_paginacion.grid_remove()
        else:
            self._barra_paginacion.grid()

    def _aplicar_lectura(self, ids):
        """Formato visual sin modificar los valores copiados o exportados."""
        self.sheet.dehighlight_all(redraw=False)
        for indice, clave in enumerate(self._columnas):
            self.sheet.align_columns(indice, align='center', redraw=False)
            if clave == 'estatus':
                for fila, iid in enumerate(ids):
                    valor = str(self._filas[iid]['values'][indice]).strip().casefold()
                    if valor == 'cancelado':
                        self.sheet.highlight_cells(fila, indice, fg=th.ROJO, redraw=False)

    def items_pagina(self):
        if self._total_remoto is not None:
            return self._orden
        inicio = self._pagina * self.TAM_PAGINA
        return self._orden[inicio:inicio + self.TAM_PAGINA]

    def paginar_desde(self, cargar_pagina):
        self._cargar_pagina = cargar_pagina
        self._total_remoto = 0

    def presentar_pagina(self, filas, pagina, total):
        anteriores = list(self._orden)
        cajas = self.sheet.get_all_selection_boxes_with_types()
        seleccion = set(self.selection())
        self.delete(*self.get_children())
        for iid, valores, tags in filas:
            self.insert('', 'end', iid=iid, values=valores, tags=tags)
        self._pagina, self._total_remoto = pagina, total
        self._pagina_solicitada = None
        if self._pendiente is not None:
            self.after_cancel(self._pendiente)
        self._renderizar()
        self.sheet.deselect('all')
        if anteriores == self._orden:
            self.sheet.boxes = cajas
        else:
            for iid in seleccion.intersection(self._orden):
                self.sheet.add_row_selection(self._orden.index(iid))

    def cambiar_pagina(self, delta):
        total = len(self._orden) if self._total_remoto is None else self._total_remoto
        limite = max(0, (total - 1) // self.TAM_PAGINA)
        origen = self._pagina if self._pagina_solicitada is None else self._pagina_solicitada
        pagina = max(0, min(limite, origen + delta))
        if self._cargar_pagina is not None:
            if pagina != origen:
                self.esperar_pagina(pagina)
                self.sheet.deselect('all')
                self.sheet.set_yview(0)
                self._cargar_pagina(pagina)
            return
        self._pagina = pagina
        self.sheet.deselect('all')
        self.sheet.set_yview(0)
        self._programar()

    def esperar_pagina(self, pagina):
        self._pagina_solicitada = pagina
        indice = self._pagina if pagina is None else pagina
        total = self._total_remoto if self._total_remoto is not None else len(self._orden)
        self._anterior.configure(state='normal' if indice else 'disabled')
        self._siguiente.configure(state='normal' if (indice + 1) * self.TAM_PAGINA < total else 'disabled')

    def __getitem__(self, key):
        if key == 'columns':
            return tuple(self._columnas)
        if key == 'displaycolumns':
            return tuple(self._visibles)
        return super().__getitem__(key)

    def configure(self, cnf=None, **kw):
        if 'columns' in kw:
            self._columnas = list(kw.pop('columns'))
            self._visibles = list(self._columnas)
            for c in self._columnas:
                self._cabeceras.setdefault(c, {'text': c, 'command': None})
                self._anchos.setdefault(c, 120)
        if 'displaycolumns' in kw:
            cols = kw.pop('displaycolumns')
            self._visibles = list(self._columnas if cols == '#all' else cols)
        if cnf or kw:
            super().configure(cnf, **kw)
        self._programar()

    # CTk registra el configure del padre a través de su alias config.
    config = configure

    def heading(self, column, **kw):
        if any(self._cabeceras[column].get(clave) != valor for clave, valor in kw.items()):
            self._cabeceras[column].update(kw)
            self._programar()
        return self._cabeceras[column]

    def column(self, column, option=None, **kw):
        if 'width' in kw and self._anchos[column] != kw['width']:
            self._anchos[column] = kw['width']
            self._programar()
        opciones = {'width': self._anchos[column]}
        return opciones[option] if option else opciones

    def ajustar_anchos(self, anchos):
        """Redimensiona columnas sin reconstruir los datos ni la selección."""
        cambio = False
        for columna, ancho in anchos.items():
            if self._anchos[columna] == ancho:
                continue
            self._anchos[columna] = ancho
            if columna in self._visibles:
                self.sheet.column_width(self._visibles.index(columna), ancho, redraw=False)
            cambio = True
        if cambio:
            self.sheet.refresh()

    def insert(self, parent, index, *, values=(), tags=(), iid=None):
        self._siguiente_id += 1
        iid = str(iid) if iid is not None else str(self._siguiente_id)
        if iid in self._filas:
            raise ValueError(f"Fila repetida: {iid}")
        self._filas[iid] = {'values': tuple(values), 'tags': tags}
        self._orden.append(iid)
        self._programar()
        return iid

    def get_children(self):
        return tuple(self._orden)

    def delete(self, *items):
        eliminados = set(items)
        self._orden = [i for i in self._orden if i not in eliminados]
        for i in items:
            self._filas.pop(i, None)
        self._pagina = 0
        self._programar()

    def item(self, item, option=None):
        return self._filas[item][option] if option else self._filas[item]

    def set(self, item, column):
        return self._filas[item]['values'][self._columnas.index(column)]

    def ordenar(self, ids):
        self._orden = list(ids)
        self._pagina = 0
        self._programar()

    def selection(self):
        ids = self.items_pagina()
        rows = set(self.sheet.get_selected_rows(get_cells_as_rows=True))
        rows.update(r for r, c in self.sheet.get_selected_cells(get_columns=True))
        return tuple(ids[r] for r in sorted(rows) if r < len(ids))

    def selection_set(self, item):
        self.see(item)
        self.sheet.select_row(self.items_pagina().index(item))

    def selection_remove(self, *items):
        self.sheet.deselect('all')

    def see(self, item):
        pagina = self._pagina if self._total_remoto is not None else self._orden.index(item) // self.TAM_PAGINA
        if pagina != self._pagina or self._pendiente is not None:
            self._pagina = pagina
            if self._pendiente is not None:
                self.after_cancel(self._pendiente)
            self._renderizar()
        self.sheet.see(row=self.items_pagina().index(item))

    def bind(self, sequence=None, func=None, add=None):
        if sequence in ('<Double-1>', '<Button-2>', '<Button-3>'):
            return self.sheet.MT.bind(sequence, func, add='+')
        return super().bind(sequence, func, add)

    def focus(self, item=None):
        if item is not None:
            self.see(item)
            self.focus_set()
        seleccion = self.selection()
        return seleccion[0] if seleccion else ""

    def focus_set(self):
        self.sheet.MT.focus_set()

    def identify_row(self, y):
        row = self.sheet.identify_row(SimpleNamespace(widget=self.sheet.MT, y=y), allow_end=False)
        ids = self.items_pagina()
        return ids[row] if row is not None and 0 <= row < len(ids) else ''

    def identify_region(self, x, y):
        return 'cell' if self.identify_row(y) else ''

    def bbox(self, item):
        r = self.items_pagina().index(item)
        positions = self.sheet.MT.row_positions
        return (0, int(positions[r] - self.sheet.MT.canvasy(0)), self.sheet.MT.winfo_width(), int(positions[r+1] - positions[r]))

    def ordenar_cabecera(self, event):
        col = self.sheet.identify_column(event, allow_end=False)
        if col is not None and col < len(self._visibles):
            comando = self._cabeceras[self._visibles[col]]['command']
            if comando:
                comando()
            else:
                clave = self._visibles[col]
                self._orden_desc = not self._orden_desc if clave == self._orden_columna else False
                self._orden_columna = clave
                indice = self._columnas.index(clave)
                def valor(iid):
                    dato = str(self._filas[iid]['values'][indice] or '')
                    try:
                        return (1, float(dato))
                    except ValueError:
                        return (0, dato.casefold())
                self.ordenar(sorted(self._orden, key=valor, reverse=self._orden_desc))
