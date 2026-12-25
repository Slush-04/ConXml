"""Exportación de los recibos de Nóminas."""
from conxml.catalog.visor import ConsultaVisor
from conxml.export.visor import exportar


def exportar_nomina(catalogo, destino, cliente=None, seleccion_boveda=False, *, consulta=None):
    return exportar(catalogo, destino, consulta or ConsultaVisor(cliente, 'nomina'), seleccion_boveda)
