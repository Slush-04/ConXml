"""Una consulta pendiente no debe ser el último dueño de la interfaz Tk."""
import queue
import threading
import weakref
from unittest.mock import Mock

import pytest

from conxml.ui.actualizaciones import Actualizaciones
from conxml.ui.licencias import LicenseView


@pytest.mark.parametrize("tipo", ["actualizaciones", "licencia"])
def test_cierre_durante_consulta_libera_vista_en_hilo_principal(tipo):
    inicio = threading.Event()
    continuar = threading.Event()
    liberada = threading.Event()
    hilos = []
    resultados = queue.Queue()

    def consultar(*args):
        inicio.set()
        assert continuar.wait(5)

    def registrar():
        hilos.append(threading.current_thread())
        liberada.set()

    if tipo == "actualizaciones":
        vista = Actualizaciones.__new__(Actualizaciones)
        vista.closed = vista.checking = False
        vista.queue = resultados
        vista.updater = Mock(check=consultar)
        vista.check(manual=True)
        esperado = (None, None, True)
    else:
        vista = LicenseView.__new__(LicenseView)
        vista.busy = False
        vista.events = resultados
        vista.client = Mock(sync=consultar)
        vista.code = Mock()
        vista.activate, vista.retry, vista.status = Mock(), Mock(), Mock()
        vista.submit(False)
        esperado = None

    weakref.finalize(vista, registrar)
    try:
        assert inicio.wait(3)
        del vista
    finally:
        continuar.set()
    assert resultados.get(timeout=3) == esperado
    assert liberada.wait(3)
    assert hilos == [threading.main_thread()]
