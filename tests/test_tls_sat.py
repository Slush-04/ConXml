"""Comprobaciones TLS del acceso público. No se necesitan perfiles ni datos fiscales."""
import hashlib
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests

from conxml.sat import transporte
from conxml.sat.descargas import PORTAL_CFDI_URL
from conxml.sat.soap import URL

ACCESO = "https://cfdiau.sat.gob.mx/"
EMISOR = Path(transporte.__file__).with_name("gsrsaovsslca2018.pem")


def test_intermedio_publico_globalsign():
    pem = EMISOR.read_text(encoding="ascii")
    assert pem.count("-----BEGIN") == 1
    assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest() == (
        "b676ffa3179e8812093a1b5eafee876ae7a6aaf231078dad1bfb21cd2893764a"
    )


@pytest.mark.parametrize("url", [PORTAL_CFDI_URL, ACCESO])
def test_politica_estricta_por_origen(url):
    with transporte.sesion_sat() as sesion:
        adapter = sesion.get_adapter(url)
        req = requests.Request("GET",url).prepare()
        _, opciones = adapter.build_connection_pool_key_attributes(req, True)
        contexto = opciones["ssl_context"]
        assert contexto.check_hostname and contexto.verify_mode == ssl.CERT_REQUIRED
        assert contexto.minimum_version >= ssl.TLSVersion.TLSv1_2
        assert not contexto.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN
        if url == ACCESO:
            assert all(c["protocol"] == "TLSv1.3" or c["name"].startswith("ECDHE-")
                       for c in contexto.get_ciphers())
        with pytest.raises(requests.exceptions.SSLError):
            adapter.build_connection_pool_key_attributes(req, False)


def test_otros_destinos_conservan_configuracion_estandar():
    with transporte.sesion_sat() as sesion:
        for destino in (URL, ACCESO.rstrip("/") + ".example.org/", PORTAL_CFDI_URL.rstrip("/") + "@example.org/"):
            assert type(sesion.get_adapter(destino)) is requests.adapters.HTTPAdapter
    with requests.Session() as normal:
        assert type(normal.get_adapter(PORTAL_CFDI_URL)) is requests.adapters.HTTPAdapter


@pytest.mark.integration
def test_portal_publico_y_consulta_wsdl():
    with transporte.sesion_sat() as sesion:
        with sesion.get(PORTAL_CFDI_URL, allow_redirects=False, timeout=20) as portal:
            assert portal.is_redirect
            destino = portal.headers["Location"]
            assert urlsplit(destino).scheme == "https"
            assert urlsplit(destino).netloc == "cfdiau.sat.gob.mx"
        with sesion.get(destino, allow_redirects=False, timeout=20) as acceso:
            assert acceso.status_code == 200
            assert "text/html" in acceso.headers.get("Content-Type", "").lower()
            assert b"<form" in acceso.content.lower()
        with sesion.get(URL + "?wsdl", allow_redirects=False, timeout=20) as wsdl:
            assert wsdl.status_code == 200 and b"definitions" in wsdl.content


@pytest.mark.integration
def test_intermedio_sin_raiz_no_es_suficiente():
    with transporte.sesion_sat() as sesion:
        with pytest.raises(requests.exceptions.SSLError, match="CERTIFICATE_VERIFY_FAILED"):
            sesion.get(PORTAL_CFDI_URL, verify=str(EMISOR), allow_redirects=False, timeout=20)
