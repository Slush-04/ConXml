from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from conxml.sat.descarga_masiva import CredencialEFirma, ErrorDescargaSAT


@pytest.fixture(scope="module")
def llave():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def guardar_efirma(tmp_path, llave, identificador, serial, encoding=serialization.Encoding.DER):
    atributos = [x509.NameAttribute(x509.NameOID.COMMON_NAME, "Certificado de prueba")]
    for oid, valor in (("2.5.4.45", identificador), ("2.5.4.5", serial)):
        if valor is not None:
            atributos.append(x509.NameAttribute(x509.ObjectIdentifier(oid), valor))
    nombre = x509.Name(atributos)
    ahora = datetime.now(timezone.utc)
    certificado = (
        x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre)
        .public_key(llave.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(ahora - timedelta(days=1))
        .not_valid_after(ahora + timedelta(days=1)).sign(llave, hashes.SHA256())
    )
    cer, key = tmp_path / "prueba.cer", tmp_path / "prueba.key"
    cer.write_bytes(certificado.public_bytes(encoding))
    key.write_bytes(llave.private_bytes(
        encoding, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"prueba"),
    ))
    return cer, key


@pytest.mark.parametrize("encoding", [serialization.Encoding.DER, serialization.Encoding.PEM])
@pytest.mark.parametrize("identificador,serial,esperado", [
    ("EKU9003173C9 / COSC8001137NA", " / COSC800113HDFRRN09", "EKU9003173C9"),
    ("COSC8001137NA", "COSC800113HDFRRN09", "COSC8001137NA"),
    (" eku9003173c9 ", "COSC8001137NA", "EKU9003173C9"),
    (None, "EKU9003173C9 / COSC8001137NA", "EKU9003173C9"),
])
def test_carga_rfc_del_titular(tmp_path, llave, identificador, serial, esperado, encoding):
    cer, key = guardar_efirma(tmp_path, llave, identificador, serial, encoding)
    assert CredencialEFirma.cargar(cer, key, "prueba").rfc == esperado


@pytest.mark.parametrize("identificador,serial", [
    (None, None), (None, "COSC800113HDFRRN09"),
    (" / COSC8001137NA", "COSC8001137NA"),
    ("INVALIDO", "COSC8001137NA"),
])
def test_rechaza_identidad_invalida_sin_usar_representante(tmp_path, llave, identificador, serial):
    cer, key = guardar_efirma(tmp_path, llave, identificador, serial)
    with pytest.raises(ErrorDescargaSAT, match="no incluye un RFC"):
        CredencialEFirma.cargar(cer, key, "prueba")


def test_contrasena_incorrecta_conserva_error_legible(tmp_path, llave):
    cer, key = guardar_efirma(tmp_path, llave, "EKU9003173C9", None)
    with pytest.raises(ErrorDescargaSAT, match="contraseña de la llave"):
        CredencialEFirma.cargar(cer, key, "incorrecta")


@pytest.mark.parametrize("invertir", [False, True])
def test_alta_copia_el_par_sin_desbloquear_la_llave(tmp_path, monkeypatch, llave, invertir):
    from conxml.catalog.db import Catalogo
    from conxml.config import Config
    from conxml.sat.boveda_firma import archivos_guardados, carpeta_firmas, crear_cliente_con_firma

    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path / "datos"))
    config = Config()
    rfc = "EKU9003173C9"
    par = guardar_efirma(tmp_path, llave, rfc, None)
    originales = [p.read_bytes() for p in par]
    with Catalogo(config.db_path) as db, monkeypatch.context() as sin_clave:
        sin_clave.setattr(CredencialEFirma, "cargar", lambda *a: pytest.fail("Se pidió contraseña"))
        db.crear_cliente("OTRO", "Otro", "ABC010101AA1")
        crear_cliente_con_firma(db, "CLI", "Prueba", rfc.lower(), par[::-1] if invertir else par)
    assert archivos_guardados(config, "OTRO") is None
    copias = archivos_guardados(config, "CLI")
    assert all(p.parent == carpeta_firmas(config, "CLI") for p in copias)
    assert [p.read_bytes() for p in copias] == originales == [p.read_bytes() for p in par]
    assert CredencialEFirma.cargar(*copias, "prueba").rfc == rfc


def test_alta_error_de_copia_revierte_y_permite_reintentar(tmp_path, monkeypatch, llave):
    from conxml.catalog.db import Catalogo
    from conxml.sat import boveda_firma as firma

    rfc = "EKU9003173C9"
    par = guardar_efirma(tmp_path, llave, rfc, None)
    with Catalogo(tmp_path / "catalogo.db") as db:
        abrir = firma.os.open

        def falla_segundo(ruta, *args, **kwargs):
            if str(ruta).endswith(".key"):
                raise OSError("fallo simulado")
            return abrir(ruta, *args, **kwargs)

        with monkeypatch.context() as fallo:
            fallo.setattr(firma.os, "open", falla_segundo)
            with pytest.raises(firma.ErrorFirmaAlta, match="copiar"):
                firma.crear_cliente_con_firma(db, "CLI", "Demo", rfc, par)
        assert db.obtener_cliente("CLI") is None
        destino = next((tmp_path / "clientes").glob("*/Firmas"))
        assert not list(destino.glob("*.cer"))
        assert not list(destino.glob("*.key"))
        previo = destino / "previo.cer"
        previo.write_bytes(b"existente")
        with pytest.raises(firma.ErrorFirmaAlta, match="Ya hay"):
            firma.crear_cliente_con_firma(db, "CLI", "Demo", rfc, par)
        assert previo.read_bytes() == b"existente"
        assert not list(destino.glob("*.key"))
        db.crear_cliente("CLI", "Demo", rfc)
        assert db.obtener_cliente("CLI")["rfc"] == rfc


def test_alta_descarta_adjuntos_de_otro_cliente(tmp_path, llave):
    from conxml.catalog.db import Catalogo
    from conxml.sat.boveda_firma import ErrorFirmaAlta, crear_cliente_con_firma

    rfc = "EKU9003173C9"
    par = guardar_efirma(tmp_path, llave, rfc, None)
    with Catalogo(tmp_path / "catalogo.db") as db:
        with pytest.raises(ErrorFirmaAlta, match="otro RFC"):
            crear_cliente_con_firma(db, "CLI", "Demo", "ABC010101AA1", par)
        assert db.obtener_cliente("CLI") is None
        assert not (tmp_path / "clientes").exists()
