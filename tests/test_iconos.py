"""Resolución y tamaño lógico de los iconos de ConXml."""
import tkinter as tk

import pytest
from PIL import Image

from conxml.ui import iconos


@pytest.fixture
def raiz():
    try:
        ventana = tk.Tk()
    except tk.TclError:
        pytest.skip("sin pantalla disponible")
    ventana.withdraw()
    yield ventana
    ventana.destroy()


@pytest.mark.parametrize("escala", [1, 1.25, 1.5, 1.75, 2])
def test_tamanos_y_cache(raiz, escala):
    for imagen, dimensiones in [
        (iconos.icono("guardar", "#112233", 16), (16, 16)),
        (iconos.icono("descargas", "#112233", master=raiz), (18, 18)),
        (iconos.icono_tabla("columnas"), (20, 16)),
        (iconos.icono_tabla("validar"), (19, 24)),
        (iconos.icono_tabla("excel"), (20, 20)),
    ]:
        foto = imagen.create_scaled_photo_image(escala, "light")
        assert (foto.width(), foto.height()) == tuple(round(n * escala) for n in dimensiones)
        assert foto is imagen.create_scaled_photo_image(escala, "dark")
        if "nsimage" in tk.image_types():
            assert raiz.tk.call("image", "type", str(foto)) == "nsimage"


def test_retina_envia_doble_resolucion_y_elimina_temporal(raiz, monkeypatch, tmp_path):
    if "nsimage" not in tk.image_types():
        pytest.skip("requiere Tk Aqua con nsimage")
    monkeypatch.setattr(iconos.tempfile, "tempdir", str(tmp_path))
    guardar = Image.Image.save
    medidas = []

    def medir(imagen, *args, **kwargs):
        medidas.append(imagen.size)
        return guardar(imagen, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", medir)
    iconos.icono_tabla("validar").create_scaled_photo_image(1, "light")
    assert medidas == [(38, 48)]
    assert not list(tmp_path.iterdir())


def test_ruta_windows_usa_original_en_cada_escala(monkeypatch):
    monkeypatch.setattr(iconos.sys, "platform", "win32")
    monkeypatch.setattr(iconos.ImageTk, "PhotoImage", lambda imagen, master: imagen)
    dibujo = iconos.icono("clientes", "#123456")
    original = dibujo.cget("light_image")
    for escala in (1, 1.25, 1.5, 2, 1):
        lado = round(18 * escala)
        foto = dibujo.create_scaled_photo_image(escala, "light")
        assert foto == original.resize((lado, lado), Image.Resampling.LANCZOS)


def test_logo_lateral_y_variantes_de_ventana_windows(raiz, monkeypatch):
    from conxml.ui import app

    logo = app.LogoLateral(raiz, app._ruta_icono("png"))
    foto = logo.create_scaled_photo_image(1, "light")
    assert (foto.width(), foto.height()) == (22, 22)

    monkeypatch.setattr(app.sys, "platform", "win32")
    recibidos = []
    monkeypatch.setattr(raiz, "iconphoto", lambda default, *fotos: recibidos.extend(fotos))
    app._aplicar_icono(raiz)
    assert {f.width() for f in recibidos} >= {16, 20, 24, 32, 48, 64, 256}
    assert all(f.width() == f.height() for f in recibidos)


def test_fallo_de_archivo_retina_conserva_el_icono(raiz, monkeypatch):
    def sin_temporal(**kwargs):
        raise OSError("sin espacio")

    monkeypatch.setattr(iconos.tempfile, "NamedTemporaryFile", sin_temporal)
    foto = iconos.icono("buzon", "#112233").create_scaled_photo_image(1, "light")
    assert (foto.width(), foto.height()) == (18, 18)
    assert raiz.tk.call("image", "type", str(foto)) == "photo"
