"""Tabla de solo lectura con selección de celdas y páginas de 150 filas.

Admite datos locales o páginas obtenidas de SQLite. En modo remoto solo conserva
las filas de la página actual; las operaciones sobre toda la vista pertenecen al lector.
"""
import tkinter as tk
from functools import lru_cache
from time import monotonic
from types import SimpleNamespace

import customtkinter as ctk
from tksheet import Sheet, formatter

from conxml.ui import theme as th
from conxml.ui.render_tabla import RenderTabla
from conxml.ui.tablas import COLUMNAS_MONETARIAS, formato_monto


def _formato_moneda():
    # Caché acotada y exclusiva de la página actual. La copia conserva el original.
    mostrar = lru_cache(maxsize=2048, typed=True)(formato_monto)
    return formatter(
        datatypes=object,
        format_function=lambda valor, **kw: valor,
        to_str_function=lambda valor, **kw: mostrar(valor),
        clipboard_function=lambda valor, **kw: "" if valor is None else str(valor),
    )


class TablaVisor(tk.Frame):
    TAM_PAGINA = 150
    ALTO_FILA = 27
    ALTO_CABECERA = 30
    DURACION_RUEDA = 0.095
    INTERVALO_MS = 8

    def __init__(self, master, columns, *, paginacion_automatica=True, seleccion_por_filas=False):
        super().__init__(master, bg=th.FONDO, width=380, height=160)
        # La hoja puede encogerse sin cambiar el espacio asignado por la pantalla.
        self.grid_propagate(False)
        self._columnas = list(columns)
        self._visibles = list(columns)
        self._cabeceras = {c: {'text': c, 'command': None} for c in columns}
        self._anchos = {c: 120 for c in columns}
        self._anchos_manuales = set()
        self._monetarias = {}
        self._estilos = {}
        self._colores = {}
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
        self._movimiento = [0, 0]
        self._fin_rueda = None
        self._ultimo_paso = 0.0
        self._aqua = self.tk.call('tk', 'windowingsystem') == 'aqua'
        self._desplazamiento_pendiente = None
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.sheet = Sheet(
            self, data=[], headers=list(columns),
            empty_horizontal=0, empty_vertical=0,
            show_row_index=False, show_top_left=False,
            show_default_header_for_empty=False,
            default_row_height=self.ALTO_FILA, default_header_height=self.ALTO_CABECERA,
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

        # tksheet 7.6 dibuja también fondos sin relleno ni contorno. Evitar
        # esos objetos de Canvas durante el repintado de la tabla de lectura.
        pintar_fondo = getattr(tabla, 'redraw_highlight', None)
        if pintar_fondo is not None:
            def fondo_visible(*args, **kwargs):
                if kwargs.get('fill') == '' and kwargs.get('outline') == '':
                    return False
                return pintar_fondo(*args, **kwargs)

            tabla.redraw_highlight = fondo_visible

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
        self._render = RenderTabla(self.sheet)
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
        self.sheet.extra_bindings('column_width_resize', self._ancho_manual)
        self.bind('<Configure>', self._adaptar_espacio, add='+')
        tk.Misc.bind(tabla, '<Configure>', self._adaptar_espacio, add='+')
        self._programar()

    def _ancho_manual(self, evento):
        for indice, cambio in evento.resized.columns.items():
            clave = self._visibles[indice]
            self._anchos[clave] = cambio["new_size"]
            self._anchos_manuales.add(clave)
        self._adaptar_espacio()

    def _adaptar_espacio(self, evento=None):
        """Reparte solo el ancho sobrante y limita la hoja a las filas de esta página."""
        if self._pendiente is not None:
            return
        hoja = self.sheet
        ancho = hoja.MT.winfo_width()
        anchos = [self._anchos[c] for c in self._visibles]
        necesario = sum(anchos)
        if anchos and ancho > 1:
            flexibles = [i for i, c in enumerate(self._visibles) if c not in self._anchos_manuales]
            # tksheet suma 3 px al ancho de la cuadrícula en su scrollregion.
            sobrante = ancho - necesario - 3
            if flexibles and sobrante > 0:
                extra, resto = divmod(sobrante, len(flexibles))
                for orden, indice in enumerate(flexibles):
                    anchos[indice] += extra + (orden < resto)
            if hoja.get_column_widths() != anchos:
                hoja.set_column_widths(anchos)
                hoja.recreate_all_selection_boxes()
                hoja.refresh()

        alto_filas = hoja.MT.row_positions[-1]
        if necesario > ancho:
            # tksheet solo muestra el desplazamiento horizontal con más de 40 px.
            alto_filas = max(41, alto_filas) + hoja.xscroll.winfo_reqheight()
        alto = hoja.CH.current_height + alto_filas + 2
        pie = self._barra_paginacion
        disponible = self.winfo_height() - (pie.winfo_reqheight() if pie.winfo_manager() else 0)
        compacto = alto < disponible
        objetivo = alto if compacto else max(1, disponible)
        if hoja.winfo_reqheight() != objetivo:
            hoja.height_and_width(height=objetivo)
        self.rowconfigure(0, weight=0 if compacto else 1)

    def _seleccionar_fila(self, event):
        self._detener_desplazamiento()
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
        self.bind('<Unmap>', self._detener_desplazamiento, add='+')
        for barra in (self.sheet.xscroll, self.sheet.yscroll):
            barra.bind('<ButtonPress-1>', self._detener_desplazamiento, add='+')
        lienzos = (self.sheet.MT, self.sheet.CH, self.sheet.RI)
        for lienzo in lienzos:
            lienzo.bind('<ButtonPress-1>', self._detener_desplazamiento, add='+')
            for evento in ('MouseWheel', 'Button-4', 'Button-5'):
                lienzo.bind(f'<{evento}>', self._desplazar_rueda)
                lienzo.bind(f'<Shift-{evento}>', lambda e: self._desplazar_rueda(e, eje=0))
            if self.tk.call('info', 'commands', 'tk::PreciseScrollDeltas'):
                lienzo.bind('<TouchpadScroll>', self._desplazar_touchpad)

    def _desplazar_rueda(self, event, eje=1):
        numero = getattr(event, 'num', None)
        if numero in (4, 5):
            pasos = -1 if numero == 4 else 1
        else:
            delta = event.delta
            # Tk 8 en macOS también entrega el trackpad mediante MouseWheel.
            if self._aqua and abs(delta) < 120:
                return self._desplazar_preciso(0, -delta * 3) if eje else self._desplazar_preciso(-delta * 3, 0)
            pasos = -delta / 120
        if not pasos:
            return 'break'
        distancia = round(pasos * self.ALTO_FILA * (2 if eje else 3))
        if self._movimiento[eje] * distancia < 0:
            self._movimiento[eje] = 0
        self._movimiento[eje] += distancia
        ahora = monotonic()
        self._ultimo_paso = ahora - self.INTERVALO_MS / 1000
        self._fin_rueda = ahora + self.DURACION_RUEDA
        self._programar_desplazamiento()
        return 'break'

    def _desplazar_touchpad(self, event):
        try:
            dx, dy = self.tk.call('tk::PreciseScrollDeltas', int(event.delta))
            dx, dy = -int(dx), -int(dy)
        except (TypeError, ValueError, tk.TclError):
            return 'break'
        if getattr(event, 'state', 0) & 1 and not dx:
            dx, dy = dy, 0
        return self._desplazar_preciso(dx, dy)

    def _desplazar_preciso(self, dx, dy):
        # El sistema ya proporciona la inercia. Conservar los dos ejes sin
        # añadir una segunda animación ni esperar a completar una celda.
        if self._fin_rueda is not None:
            self._detener_desplazamiento()
        self._movimiento[0] += dx
        self._movimiento[1] += dy
        self._programar_desplazamiento()
        return 'break'

    def _detener_desplazamiento(self, evento=None):
        if self._desplazamiento_pendiente is not None:
            self.after_cancel(self._desplazamiento_pendiente)
            self._desplazamiento_pendiente = None
        self._movimiento[:] = (0, 0)
        self._fin_rueda = None

    def _programar_desplazamiento(self, espera=0):
        if self._desplazamiento_pendiente is None:
            self._desplazamiento_pendiente = self.after(espera, self._aplicar_desplazamiento)

    def _aplicar_desplazamiento(self):
        self._desplazamiento_pendiente = None
        ahora = monotonic()
        avance = 1.0
        if self._fin_rueda is not None and ahora < self._fin_rueda:
            # Desaceleración cuadrática en tiempo real, incluso con fotogramas lentos.
            avance -= ((self._fin_rueda - ahora) / (self._fin_rueda - self._ultimo_paso)) ** 2
            self._ultimo_paso = ahora
        mt = self.sheet.MT
        movio = [False, False]
        for eje, pendiente in enumerate(self._movimiento):
            paso = round(pendiente * avance)
            if paso:
                movio[eje] = self._mover_eje(mt, eje, paso)
                self._movimiento[eje] = pendiente - paso if movio[eje] else 0
        if any(movio):
            with self._render.desplazamiento():
                mt.main_table_redraw_grid_and_text(
                    redraw_header=movio[0], redraw_row_index=movio[1] and mt.show_index,
                    set_scrollregion=False,
                )
        if any(self._movimiento):
            transcurrido = round((monotonic() - ahora) * 1000)
            self._programar_desplazamiento(max(1, self.INTERVALO_MS - transcurrido))
        else:
            self._fin_rueda = None

    @staticmethod
    def _mover_eje(canvas, eje, pixeles):
        """Desplaza el lienzo y su cabecera hasta el último píxel visible."""
        posiciones = canvas.col_positions if eje == 0 else canvas.row_positions
        visible = canvas.winfo_width() if eje == 0 else canvas.winfo_height()
        if not posiciones or posiciones[-1] <= visible:
            return False
        region = getattr(canvas, 'scrollregion', None)
        if not region:
            region = tuple(map(float, canvas.tk.splitlist(canvas.cget('scrollregion'))))
            if len(region) != 4:
                return False
        total = region[eje + 2] - region[eje]
        actual = canvas.canvasx(0) if eje == 0 else canvas.canvasy(0)
        destino = min(total - visible, max(0, actual + pixeles))
        if destino == actual or total <= visible:
            return False
        fraccion = destino / total
        if eje == 0:
            canvas.xview_moveto(fraccion)
            if canvas.show_header:
                canvas.CH.xview_moveto(fraccion)
        else:
            canvas.yview_moveto(fraccion)
            if canvas.show_index:
                canvas.RI.yview_moveto(fraccion)
        return True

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
        self._detener_desplazamiento()
        self._pendiente = None
        cajas = self.sheet.get_all_selection_boxes_with_types() if self._total_remoto is not None else ()
        total = len(self._orden) if self._total_remoto is None else self._total_remoto
        paginas = max(1, (total + self.TAM_PAGINA - 1) // self.TAM_PAGINA)
        self._pagina = min(self._pagina, paginas - 1)
        ids = self.items_pagina()
        self.sheet.set_sheet_data([list(self._filas[i]['values']) for i in ids],
                                  keep_formatting=False, redraw=False)
        self.sheet.headers([self._cabeceras[c]['text'] for c in self._columnas], redraw=False)
        self.sheet.display_columns([self._columnas.index(c) for c in self._visibles],
                                   all_columns_displayed=False, redraw=False)
        for i, c in enumerate(self._visibles):
            self.sheet.column_width(i, self._anchos[c], redraw=False)
        inicio = self._pagina * self.TAM_PAGINA + 1 if ids else 0
        self._aplicar_lectura(ids)
        self.sheet.set_options(redraw=False, copy_label="Copiar", select_all_label="Seleccionar todo")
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
        self._adaptar_espacio()

    def tag_configure(self, etiqueta, *, foreground=None, background=None):
        self._estilos[etiqueta] = {k: v for k, v in (("fg", foreground), ("bg", background)) if v}
        self._programar()

    def _aplicar_lectura(self, ids):
        """Formato visual sin modificar los valores copiados o exportados."""
        self.sheet.dehighlight_all(redraw=False)
        for fila, iid in enumerate(ids):
            estilo = {}
            for etiqueta in self._filas[iid]['tags']:
                estilo.update(self._estilos.get(etiqueta, {}))
            if estilo:
                self.sheet.highlight_rows(fila, **estilo, highlight_index=False, redraw=False)
        moneda = _formato_moneda()
        for indice, clave in enumerate(self._columnas):
            if self.es_monetaria(clave):
                self.sheet.format((None, indice, None, indice + 1), formatter_options=moneda,
                                  set_data=False, redraw=False)
            if self._colores.get(clave):
                for fila, iid in enumerate(ids):
                    color = self._colores[clave].get(self._filas[iid]["values"][indice])
                    if color:
                        self.sheet.highlight_cells(fila, indice, fg=color, redraw=False)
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
        self._detener_desplazamiento()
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

    def es_monetaria(self, columna):
        return self._monetarias.get(columna, columna.casefold() in COLUMNAS_MONETARIAS)

    def column(self, column, option=None, **kw):
        if "colores" in kw and self._colores.get(column) != kw["colores"]:
            self._colores[column] = kw["colores"]
            self._programar()
        if 'monetaria' in kw and self._monetarias.get(column) != kw['monetaria']:
            self._monetarias[column] = kw['monetaria']
            self._programar()
        if 'width' in kw and self._anchos[column] != kw['width']:
            self._anchos[column] = kw['width']
            self._anchos_manuales.discard(column)
            self._programar()
        opciones = {'width': self._anchos[column], 'anchor': 'center'}
        return opciones[option] if option else opciones

    def ajustar_anchos(self, anchos):
        """Redimensiona columnas sin reconstruir los datos ni la selección."""
        cambio = False
        for columna, ancho in anchos.items():
            if self._anchos[columna] == ancho:
                continue
            self._anchos[columna] = ancho
            self._anchos_manuales.discard(columna)
            cambio = True
        if cambio and self._pendiente is None:
            self._adaptar_espacio()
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
        if eliminados and self._total_remoto is None:
            self.sheet.deselect("all")
        self._orden = [i for i in self._orden if i not in eliminados]
        for i in items:
            self._filas.pop(i, None)
        self._pagina = 0
        self._programar()

    def item(self, item, option=None):
        return self._filas[item][option] if option else self._filas[item]

    def set(self, item, column):
        return self._filas[item]['values'][self._columnas.index(column)]

    def rellenar_columna(self, columna, valor):
        indice = self._columnas.index(columna)
        for fila in self._filas.values():
            valores = list(fila["values"])
            valores[indice] = valor
            fila["values"] = tuple(valores)
        self._programar()

    def actualizar_celda(self, item, columna, valor):
        indice = self._columnas.index(columna)
        valores = list(self._filas[item]["values"])
        valores[indice] = valor
        self._filas[item]["values"] = tuple(valores)
        ids = self.items_pagina()
        if item in ids:
            self.sheet.set_cell_data(ids.index(item), indice, valor, redraw=True)

    def ordenar(self, ids):
        self.selection_remove()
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
        if sequence in ('<Double-1>', '<Button-2>', '<Button-3>', '<Control-Button-1>', '<Return>'):
            return self.sheet.MT.bind(sequence, func, add='+')
        return super().bind(sequence, func, add)

    def focus(self, item=None):
        if item is not None:
            self.selection_set(item)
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
            elif self._total_remoto is None:
                # Las vistas paginadas desde el origen requieren orden global allí.
                clave = self._visibles[col]
                self._orden_desc = not self._orden_desc if clave == self._orden_columna else False
                self._orden_columna = clave
                indice = self._columnas.index(clave)
                def valor(iid):
                    valor_celda = self._filas[iid]['values'][indice]
                    dato = '' if valor_celda is None else str(valor_celda)
                    try:
                        return (1, float(dato.replace('$', '').replace(',', '')))
                    except ValueError:
                        return (0, dato.casefold())
                self.ordenar(sorted(self._orden, key=valor, reverse=self._orden_desc))
