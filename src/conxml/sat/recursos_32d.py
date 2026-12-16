"""Recursos públicos del reporte, aislados de la sesión y del formulario."""
from urllib.parse import urlsplit
import http.client
import re

PUBLICOS = frozenset("""
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/regenerator-runtime/0.13.7/runtime.min.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/zone.js/0.11.3/zone.min.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/import-map-overrides/2.2.0/import-map-overrides.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/systemjs/6.8.3/system.min.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/systemjs/6.8.3/extras/amd.min.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/systemjs/6.8.3/extras/named-register.min.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/bootstrap/5.1.1/bootstrap.min.js
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Css/bootstrap/5.1.1/bootstrap.min.css
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Css/fontawesome/v5.10.0/all.css
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Css/primeicons/4.1.0/primeicons.css
https://framework-gb.cdn.gob.mx/assets/styles/main.css
https://eu2dypprostamonitores.blob.core.windows.net/cdn/Content/Js/single-spa/5.9.0/single-spa.min.js
""".split())


def recurso(ruta):
    q = ruta.request
    u = urlsplit(q.url)
    ext = {'script': '.js', 'stylesheet': '.css'}.get(q.resource_type)
    if (not ext or q.method != 'GET' or u.scheme != 'https' or u.fragment
            or not re.fullmatch(r'[a-z0-9.-]+', u.netloc)
            or not re.fullmatch(r'/[a-zA-Z0-9_./-]+', u.path) or '..' in u.path
            or not u.path.endswith(ext)
            or not q.frame.url.startswith('https://ptsc32d.clouda.sat.gob.mx/')):
        return ruta.abort()
    if f"https://{u.netloc}{u.path}" not in PUBLICOS:
        return ruta.abort()
    conexion = http.client.HTTPSConnection(u.netloc, timeout=10)
    try:
        conexion.request('GET', u.path)
        res = conexion.getresponse()
        tipo = res.getheader('Content-Type', '').split(';')[0].lower()
        datos = res.read(8000001)
        if res.status == 200 and len(datos) <= 8000000 and tipo in ('text/css','application/javascript','text/javascript','application/x-javascript'):
            return ruta.fulfill(body=datos, content_type=tipo)
    except (OSError, http.client.HTTPException):
        pass
    finally:
        conexion.close()
    return ruta.abort()
