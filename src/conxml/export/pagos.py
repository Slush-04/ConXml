"""Exportación de las cinco vistas de Pagos-PPD."""
from conxml.catalog.visor import ConsultaVisor
from conxml.export.visor import exportar


def exportar_pagos(catalogo, destino, cliente=None, seleccion_boveda=False, *,
                   desde_pago=None, hasta_pago=None, consulta=None):
    q = consulta or ConsultaVisor(cliente, 'pagos', criterio='Fecha',
                                 desde=desde_pago or '', hasta=hasta_pago or '')
    return exportar(catalogo, destino, q, seleccion_boveda)
