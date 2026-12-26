"""Sesiones Requests para el SAT. No modifica la configuración TLS global."""
import ssl
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

_PORTAL = "portalcfdi.facturaelectronica.sat.gob.mx"
_ACCESO = "cfdiau.sat.gob.mx"


class _AdaptadorPortal(HTTPAdapter):
    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, options = super().build_connection_pool_key_attributes(request, verify, cert)
        if not verify:
            raise requests.exceptions.SSLError("El portal del SAT requiere verificación TLS.")

        # El emisor intermedio nunca debe servir como ancla de confianza por sí solo.
        contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        contexto.minimum_version = ssl.TLSVersion.TLSv1_2
        contexto.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
        # Requests 2.32 precarga las raíces en el contexto que sustituimos.
        # Si se indicó otro almacén, urllib3 cargará solo ese archivo o directorio.
        if verify is True:
            contexto.load_verify_locations(cafile=requests.certs.where())
        if host["host"] == _PORTAL:
            contexto.load_verify_locations(cafile=str(Path(__file__).with_name("gsrsaovsslca2018.pem")))
        elif host["host"] == _ACCESO:
            # El servidor prefiere DHE incompatible con el nivel de seguridad de OpenSSL.
            # Mantener TLS 1.3 y ofrecer únicamente ECDHE con AEAD para TLS 1.2.
            contexto.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
        options["ssl_context"] = contexto
        return host, options


def sesion_sat() -> requests.Session:
    sesion = requests.Session()
    for host in (_PORTAL, _ACCESO):
        sesion.mount(f"https://{host}/", _AdaptadorPortal())
    return sesion
