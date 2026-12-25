"""Repintado incremental para las hojas de solo lectura de TablaVisor."""

from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class _Zona:
    """Intervalos de filas y columnas visibles con extremo final excluido."""

    arriba: int
    abajo: int
    izquierda: int
    derecha: int

    def contiene(self, fila, columna):
        return self.arriba <= fila < self.abajo and self.izquierda <= columna < self.derecha

    def entradas(self, anterior):
        """Franjas nuevas sin duplicar la esquina en movimientos diagonales."""
        a, b = max(self.arriba, anterior.arriba), min(self.abajo, anterior.abajo)
        i, d = max(self.izquierda, anterior.izquierda), min(self.derecha, anterior.derecha)
        if a >= b or i >= d:
            yield self
            return
        if self.arriba < a:
            yield _Zona(self.arriba, a, self.izquierda, self.derecha)
        if b < self.abajo:
            yield _Zona(b, self.abajo, self.izquierda, self.derecha)
        if self.izquierda < i:
            yield _Zona(a, b, self.izquierda, i)
        if d < self.derecha:
            yield _Zona(a, b, d, self.derecha)


def _reutilizar_eventos(lienzo):
    """tksheet vuelve a registrar Enter/Leave en cada pasada por el Canvas."""
    registrar = lienzo.tag_bind
    registrados = {}

    def enlazar(tagOrId, sequence=None, func=None, add=None):
        if tagOrId == 'c' and sequence in ('<Enter>', '<Leave>') and func and not add:
            previo = registrados.get(sequence)
            if previo and previo[0] == func and registrar(tagOrId, sequence) == previo[2]:
                return previo[1]
            identificador = registrar(tagOrId, sequence, func)
            registrados[sequence] = (func, identificador, registrar(tagOrId, sequence))
            return identificador
        return registrar(tagOrId, sequence, func, add)

    lienzo.tag_bind = enlazar


class RenderTabla:
    """Conserva los objetos de Canvas por celda mientras solo cambia la vista.

    tksheet sigue pintando las celdas, la cuadrícula y las selecciones. Ante
    cambios de datos, diseño o selección siempre se hace un pase completo.
    """

    def __init__(self, hoja):
        self.mt = hoja.MT
        self._pintar = getattr(self.mt, 'redraw_grid_and_text', None)
        self._zona = None
        self._en_movimiento = False
        self._celdas = {}
        if not self._pintar or not hasattr(self.mt, 'disp_text') or not hasattr(self.mt, 'disp_high'):
            return
        _reutilizar_eventos(self.mt)
        _reutilizar_eventos(hoja.CH)
        self.mt.redraw_grid_and_text = self._dibujar
        for barra, nombre in ((hoja.xscroll, '_xscrollbar'), (hoja.yscroll, '_yscrollbar')):
            comando = getattr(self.mt, nombre, None)
            if comando:
                barra.configure(command=lambda *args, fn=comando: self._barra(fn, *args))

    @contextmanager
    def desplazamiento(self):
        self._en_movimiento = True
        try:
            yield
        finally:
            self._en_movimiento = False

    def _barra(self, comando, *args):
        with self.desplazamiento():
            comando(*args)

    def _dibujar(self, *args, **kw):
        mt = self.mt
        anterior = self._zona if self._en_movimiento else None
        self._zona = None
        if args or not kw.get('row_pos_exists') or not kw.get('col_pos_exists'):
            self._celdas.clear()
            return self._pintar(*args, **kw)

        zona = _Zona(kw['text_start_row'], kw['text_end_row'],
                     kw['text_start_col'], kw['text_end_col'])
        if anterior and (not self._celdas.keys() >= mt.disp_text.keys()
                         or not self._celdas.keys() >= mt.disp_high.keys()):
            anterior = None
        if anterior == zona:
            self._zona = zona
            return

        # Pintar hasta los bordes de las celdas parciales. Así Canvas puede
        # moverlas píxel a píxel sin dejar huecos entre dos redibujados.
        kw.update(scrollpos_top=mt.row_positions[zona.arriba],
                  scrollpos_bot=mt.row_positions[zona.abajo],
                  scrollpos_left=mt.col_positions[zona.izquierda],
                  scrollpos_right=mt.col_positions[zona.derecha],
                  grid_start_row=zona.arriba, grid_end_row=zona.abajo + 1,
                  grid_start_col=zona.izquierda, grid_end_col=zona.derecha + 1)
        kw['x_stop'] = kw['scrollpos_right']
        kw['y_stop'] = kw['scrollpos_bot']

        textos, fondos = {}, {}
        if anterior is not None:
            # Reservar los objetos compartidos. tksheet recicla el resto.
            for objetos, conservar in ((mt.disp_text, textos), (mt.disp_high, fondos)):
                for iid in list(objetos):
                    if zona.contiene(*self._celdas[iid]):
                        conservar[iid] = objetos.pop(iid)
                    else:
                        del self._celdas[iid]
        else:
            self._celdas.clear()

        franjas = list(zona.entradas(anterior)) if anterior else [zona]
        if not franjas:
            # Si solo salieron celdas, tksheet aún debe ocultar sus objetos.
            franjas.append(_Zona(zona.arriba, zona.arriba, zona.izquierda, zona.izquierda))
        try:
            for parte in franjas:
                kw.update(text_start_row=parte.arriba, text_end_row=parte.abajo,
                          text_start_col=parte.izquierda, text_end_col=parte.derecha)
                self._pintar(**kw)
                for objetos, conservar in ((mt.disp_text, textos), (mt.disp_high, fondos)):
                    for iid in objetos:
                        # tksheet 7 etiqueta textos y fondos con la posición visual.
                        try:
                            fila, columna = mt.gettags(iid)[2].split('_')
                            self._celdas[iid] = (int(fila), int(columna))
                        except (IndexError, ValueError):
                            # Si cambia el contrato de etiquetas, volver al motor original.
                            mt.redraw_grid_and_text = self._pintar
                            self._celdas.clear()
                            break
                    conservar.update(objetos)
                    objetos.clear()
        finally:
            mt.disp_text.update(textos)
            mt.disp_high.update(fondos)
        self._zona = zona
