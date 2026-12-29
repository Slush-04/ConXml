"""Bienvenida por apertura, con catálogo temporal y licencia simulada."""
import subprocess
import sys
import threading
import time
import tkinter as tk
import wave
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from conxml import estado_local
from conxml.ui import inicio


def test_recursos_locales_duran_cuatro_segundos():
    with Image.open(inicio._recurso("inicio.webp")) as animacion:
        assert animacion.is_animated
        animacion.seek(animacion.n_frames - 1)
        animacion.load()
        assert animacion.info["timestamp"] + animacion.info["duration"] == 4000
        with Image.open(inicio._recurso("inicio_luz.webp")) as luz:
            assert luz.size == animacion.size
    with wave.open(str(inicio._recurso("inicio.wav"))) as audio:
        assert audio.getnframes() == 4 * audio.getframerate()


def test_sonido_por_defecto_y_silencio_persistente(monkeypatch, tmp_path):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")
    proceso = Mock()
    proceso.poll.return_value = None
    lanzar = Mock(return_value=proceso)
    monkeypatch.setattr(inicio.subprocess, "Popen", lanzar)
    estado_local.guardar({"introduccion_vista": True})
    detener = inicio._sonar()
    assert lanzar.call_args.args[0] == ["/usr/bin/afplay", str(inicio._recurso("inicio.wav"))]
    detener()
    proceso.terminate.assert_called_once()
    estado_local.guardar({"sonido_inicio": False})
    assert inicio._sonar() is None
    lanzar.assert_called_once()


def test_windows_audio_asincrono_y_fallo_sin_bloqueo(monkeypatch, tmp_path):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    sonido = Mock(SND_FILENAME=1, SND_ASYNC=2, SND_NODEFAULT=4)
    monkeypatch.setitem(sys.modules, "winsound", sonido)
    detener = inicio._sonar()
    sonido.PlaySound.assert_called_once_with(str(inicio._recurso("inicio.wav")), 7)
    detener()
    sonido.PlaySound.assert_called_with(None, 0)
    sonido.PlaySound.side_effect = RuntimeError("Sin dispositivo")
    assert inicio._sonar() is None


def test_sonido_desde_configuracion_se_aplica_a_la_proxima_apertura(monkeypatch, tmp_path):
    import customtkinter as ctk
    from conxml.ui.pantalla_ajustes import PantallaAjustes

    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    estado_local.guardar({"introduccion_vista": True})
    try:
        raiz = ctk.CTk()
    except tk.TclError as exc:
        if "display" in str(exc):
            pytest.skip("sin pantalla")
        raise
    raiz.withdraw()

    try:
        panel = PantallaAjustes(raiz, Mock(detalles_visibles=False, cliente_actual=None, db_path=tmp_path / "catalogo.db"))
        assert panel.sonido_inicio.get()
        panel.chk_sonido.toggle()
        assert estado_local.cargar()["sonido_inicio"] is False
        assert inicio._sonar() is None
        panel.chk_sonido.toggle()
        assert estado_local.cargar()["sonido_inicio"] is True
        assert estado_local.cargar()["introduccion_vista"] is True
    finally:
        raiz.destroy()


def test_recurso_ausente_continua_sin_reproductor(monkeypatch, tmp_path):
    monkeypatch.setattr(inicio, "_recurso", lambda nombre: tmp_path / nombre)
    continuar = Mock()
    pantalla = inicio.PantallaInicio(Mock())
    pantalla.terminar(continuar, sobre_selector=True)
    continuar.assert_called_once()


@pytest.mark.parametrize("fallo", ["cuadro", "luz", "fundido"])
def test_recuperacion_durante_la_bienvenida(fallo, tmp_path, monkeypatch):
    """Una avería en plena reproducción debe soltar el foco y continuar una sola vez."""
    try:
        raiz = tk.Tk()
    except tk.TclError as exc:
        if "display" in str(exc):
            pytest.skip("sin pantalla")
        raise
    raiz.withdraw()
    detener, continuar = Mock(), Mock()
    monkeypatch.setattr(inicio, "_sonar", lambda: detener)
    try:
        pantalla = inicio.PantallaInicio(raiz)
        ventana = pantalla.ventana
        assert ventana is not None and raiz.grab_current() is ventana
        ventana.after_cancel(pantalla.timer)
        pantalla.timer = None
        if fallo == "cuadro":
            preparar = Mock(side_effect=lambda: pantalla.terminar(continuar, sobre_selector=True))
            pantalla.al_estabilizarse(raiz, preparar)
            monkeypatch.setattr(pantalla, "_cuadro", Mock(side_effect=OSError("WebP incompleto")))
            pantalla._actualizar()
            preparar.assert_called_once()
        elif fallo == "luz":
            monkeypatch.setattr(inicio, "_recurso", lambda nombre: tmp_path / nombre)
            pantalla.inicio -= inicio.MINIMO + .1
            pantalla._actualizar()
            assert pantalla.indicador is not None and ventana.winfo_viewable()
            pantalla.terminar(continuar, sobre_selector=True)
            pantalla._cerrar()
        else:
            pantalla.terminar(continuar, sobre_selector=False)
            pantalla.fundido = time.monotonic()
            monkeypatch.setattr(ventana, "attributes", Mock(side_effect=tk.TclError("Sin transparencia")))
            pantalla._actualizar()
        assert pantalla.ventana is None and raiz.grab_current() is None
        detener.assert_called_once()
        continuar.assert_called_once()
    finally:
        raiz.destroy()


def test_si_vence_durante_la_carga_espera_sin_repetir_la_bienvenida(monkeypatch):
    from conxml.ui import licencias

    raiz = Mock()
    cliente = Mock(required=True)
    cliente.allowed.return_value = True
    cliente.pending_notice.return_value = None
    monkeypatch.setattr(licencias, "get_client", lambda: cliente)
    bienvenida, mostrar = Mock(), Mock()
    vista = licencias.LicenseView(raiz, bienvenida)
    cliente.allowed.return_value = False
    vista.con_acceso(mostrar)
    mostrar.assert_not_called()
    _, reintentar, accion = raiz.after.call_args.args
    cliente.allowed.return_value = True
    vista.poll()
    reintentar(accion)
    bienvenida.assert_called_once()
    mostrar.assert_called_once()


@pytest.mark.parametrize("caso", ["primera", "siguiente"])
def test_inicio_de_la_aplicacion(caso, tmp_path, monkeypatch):
    # Aislar el ciclo principal de Tk y sus temporizadores de las demás ventanas.
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path / "datos"))
    monkeypatch.setenv("CONXML_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("CONXML_UPDATES_DIR", str(tmp_path / "actualizaciones"))
    resultado = subprocess.run([sys.executable, str(Path(__file__).resolve()), caso],
                               capture_output=True, text=True, timeout=30)
    if resultado.returncode == 77:
        pytest.skip("Sin pantalla disponible")
    assert resultado.returncode == 0, resultado.stderr


def _ejecutar(caso):
    from conxml.config import Config
    from conxml.ui import app, licencias

    primera = caso == "primera"
    cliente = Mock(required=True, error="Activación pendiente")
    cliente.allowed.return_value = not primera
    cliente.pending_notice.return_value = None
    licencias.get_client = lambda: cliente
    inicio._sonar = Mock(return_value=None)
    app.mostrar_introduccion = Mock()
    terminar_carga = threading.Event()
    if primera:
        app.ubicacion_lista = lambda: False
        app.preparar_ubicacion = Mock(return_value=True)

        def activar(codigo):
            if codigo == "a" * 43:
                cliente.allowed.return_value = True
        cliente.sync.side_effect = activar
    else:
        estado_local.guardar({"introduccion_vista": True})
        leer = app.leer_clientes

        def esperar_catalogo(ruta):
            assert terminar_carga.wait(12)
            return leer(ruta)
        app.leer_clientes = esperar_catalogo

    pantallas = []
    class Observada(inicio.PantallaInicio):
        def __init__(self, raiz):
            assert cliente.allowed()
            super().__init__(raiz)
            pantallas.append(self)
    app.PantallaInicio = Observada
    ciclo = app.ctk.CTk.mainloop
    errores = []

    def probar(raiz):
        def fallo(tipo, valor, traza):
            errores.append(valor)
            raiz.destroy()
        raiz.report_callback_exception = fallo
        vista = raiz._license_view

        def comprobar():
            if not cliente.allowed():
                assert vista.window.winfo_viewable() and not pantallas
                assert not Config().db_path.exists()
                app.preparar_ubicacion.assert_not_called()
                inicio._sonar.assert_not_called()
                if not vista.busy:
                    vista.code.delete(0, "end")
                    vista.code.insert(0, "a" * 43)
                    vista.activate.invoke()
                    vista.submit()  # Un segundo Enter mientras se valida no reenvía el código.
                    assert vista.busy and not vista.code.get()
            if pantallas:
                pantalla, = pantallas
                assert vista.window is None
                if time.monotonic() - pantalla.inicio < 4:
                    assert pantalla.ventana and not raiz.winfo_viewable()
                    assert pantalla.indicador is None
                if pantalla.indicador is not None:
                    terminar_carga.set()
                if pantalla.ventana is None:
                    selector = raiz._selector_inicial
                    # En la primera apertura la carpeta se elige tras el fundido.
                    # Windows termina de mostrar los hijos en el siguiente ciclo.
                    if not (raiz.winfo_viewable() and selector.winfo_viewable()):
                        if time.monotonic() - pantalla.fundido > inicio.FUNDIDO + 2:
                            raise AssertionError((raiz.state(), raiz.winfo_viewable(), selector.winfo_ismapped()))
                        raiz.after(20, comprobar)
                        return
                    assert raiz.grab_current() is None
                    assert terminar_carga.is_set() == (not primera)
                    if primera:
                        cliente.sync.assert_called_once_with("a" * 43)
                        app.preparar_ubicacion.assert_called_once()
                    # Una revalidación en la misma apertura no repite la bienvenida.
                    cliente.allowed.return_value = False
                    vista.poll()
                    assert vista.window
                    cliente.allowed.return_value = True
                    vista.poll()
                    assert vista.window is None
                    raiz.after(100, raiz.destroy)
                    return
            raiz.after(80, comprobar)
        raiz.after(100, comprobar)
        raiz.after(16000, lambda: fallo(TimeoutError, TimeoutError(), None))
        ciclo(raiz)

    app.ctk.CTk.mainloop = probar
    try:
        app.main()
    except tk.TclError as exc:
        if "display" in str(exc):
            raise SystemExit(77)
        raise
    if errores:
        raise errores[0]
    assert len(pantallas) == 1
    inicio._sonar.assert_called_once()
    app.mostrar_introduccion.assert_not_called()


if __name__ == "__main__":
    _ejecutar(sys.argv[1])
