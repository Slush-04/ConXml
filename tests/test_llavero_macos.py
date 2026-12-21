import sys
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Llavero de macOS")


def test_no_reemplaza_credencial_al_denegar_actualizacion(monkeypatch):
    from conxml import llavero_macos as llavero

    monkeypatch.setattr(llavero, "_update", lambda *_: -25293)
    monkeypatch.setattr(llavero, "_add", lambda *_: pytest.fail("Alta inesperada"))
    with pytest.raises(OSError) as error:
        llavero.guardar("ConXml-Test", "test", "valor de prueba")
    assert error.value.errno == -25293


@pytest.mark.integration
def test_actualizar_credencial_temporal():
    import keyring
    from conxml.llavero_macos import guardar

    nombre = f"ConXml-Test-{uuid4()}"
    guardar(nombre, "test", "inicial")
    try:
        assert keyring.get_password(nombre, "test") == "inicial"
        guardar(nombre, "test", "actualización")
        assert keyring.get_password(nombre, "test") == "actualización"
    finally:
        keyring.delete_password(nombre, "test")
