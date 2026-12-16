import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
from threading import Event
from urllib.parse import parse_qs
import tkinter as tk

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from reportlab.pdfgen.canvas import Canvas

from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.expediente import listar
from conxml.sat import acceso_portal as acceso, cola_tramites as cola, portal_documentos as portal
from conxml.sat.boveda_firma import carpeta_firma, carpeta_boveda_firma

RFC = "ABC010101AA1"
OTRO = "DEF020202BB2"
DESAFIO = base64.b64encode(b'12345678-1234-1234-abcd-0123456789ab').decode()
PASSWORD = 'solo-pruebas-locales'


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv('CONXML_DATA_DIR', str(tmp_path))
    cfg = Config()
    with Catalogo(cfg.db_path) as db:
        for clave, rfc in [('a', RFC), ('b', OTRO)]:
            db.crear_cliente(clave, clave.upper(), rfc)
    return cfg


@pytest.fixture
def fiel(config):
    llave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([x509.NameAttribute(x509.NameOID.SERIAL_NUMBER, RFC)])
    hoy = datetime.now(timezone.utc)
    certificado = (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre)
        .public_key(llave.public_key()).serial_number(int.from_bytes(b'00001000000123456789', 'big'))
        .not_valid_before(hoy - timedelta(days=1)).not_valid_after(hoy + timedelta(days=5))
        .sign(llave, hashes.SHA256()))
    ruta = carpeta_boveda_firma(config, 'a', crear=True)
    (ruta / 'certificado.cer').write_bytes(certificado.public_bytes(serialization.Encoding.DER))
    (ruta / 'llave_privada.key').write_bytes(llave.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(PASSWORD.encode())))
    return cola.CredencialEFirma.cargar(ruta/'certificado.cer', ruta/'llave_privada.key', PASSWORD)


def verificar(token, fiel):
    cadena, firma = base64.b64decode(token).split(b'#')
    original = base64.b64decode(cadena)
    assert original == f'{DESAFIO}|{RFC}|00001000000123456789'.encode()
    fiel.certificado.public_key().verify(base64.b64decode(base64.b64decode(firma)),
                                          original, padding.PKCS1v15(), hashes.SHA1())


def test_firma_acotada(fiel):
    verificar(acceso.respuesta_local(fiel, RFC, DESAFIO), fiel)
    for desafio in ('', 'abc', 'a' * 48, DESAFIO + '|extra'):
        with pytest.raises(acceso.AccesoFallido):
            acceso.respuesta_local(fiel, RFC, desafio)
    with pytest.raises(acceso.AccesoFallido):
        acceso.respuesta_local(fiel, OTRO, DESAFIO)
    assert not acceso.origen_valido('https://login.siat.sat.gob.mx.example.org/nidp/idff/sso', 'constancia')
    assert not acceso.origen_valido('https://login.siat.sat.gob.mx/nidp/idff/sso', 'opinion')


def documento(rfc, servicio):
    salida = BytesIO()
    doc = Canvas(salida)
    doc.drawString(20, 520, 'Opinión del cumplimiento' if servicio == 'opinion' else 'Constancia de situación fiscal')
    doc.drawString(20, 470, rfc)
    doc.save()
    return salida.getvalue()


@pytest.mark.parametrize('servicio', ['opinion', 'constancia'])
def test_autenticacion_sin_red(tmp_path, fiel, servicio, config):
    from playwright.sync_api import sync_playwright
    host, camino = acceso.ACCESOS[servicio]
    url = f'https://{host}{camino}'
    enviados = []
    local = cola.desbloquear(config, 'a', RFC, PASSWORD)
    oculto = '<input type="hidden" name="jcaptcha" value="">' if servicio == 'constancia' else ''
    token = acceso.respuesta_local(fiel, RFC, DESAFIO)
    datos = documento(RFC, servicio)
    def simular(route):
        req = route.request
        if req.url == portal.TRAMITES[servicio]:
            html = f"<script>location.replace('{url}')</script>"
        elif req.url == url:
            html = """<button id="buttonFiel" onclick="location.href='?fiel'">e.firma</button>"""
        elif req.url == url + '?fiel':
            html = f"""<input type="password" id="clave"><input type="file" id="cer"><input type="file" id="key">
                <input type="text" value="{RFC}">
                <button onclick="if(cer.files.length && key.files.length && clave.value=='{PASSWORD}') {{
                    certform.elements.token.value='{token}'; certform.submit() }}">Enviar</button>
                <input id="tokenuuid" value="{DESAFIO}">
                <form method="post" id="certform" action="?firmado">{oculto}
                <input type="hidden" name="guid" value="{DESAFIO}"><input type="hidden" name="token"></form>"""
        elif req.url == url + '?firmado' and req.method == 'POST':
            enviados.append(req.post_data)
            html = '<script>location.replace("https://www.sat.gob.mx/doc")</script>'
        elif req.url == "https://www.sat.gob.mx/doc":
            return route.fulfill(content_type='application/pdf', body=datos,
                                 headers={'Content-Disposition': 'attachment; filename=doc.pdf'})
        else:
            return route.abort()
        route.fulfill(content_type="text/html", body=html)
    with sync_playwright() as pw:
        ctx = portal._abrir(pw, str(tmp_path / 'browser'), pruebas=True)
        if not ctx:
            pytest.skip('Requiere Chrome o Edge')
        try:
            ctx.route('**/*', simular)
            resultado = portal._tramitar(ctx, servicio, RFC, espera=5, fiel=local)
        finally:
            ctx.close()
    assert resultado.pdf == datos
    envio, = enviados
    assert ("jcaptcha=" in envio) == (servicio == "constancia")
    assert PASSWORD not in envio
    assert set(parse_qs(envio)) == {'token', 'guid'}
    verificar(parse_qs(envio)['token'][0], fiel)


def test_autorizacion_y_cancelacion(config, fiel, monkeypatch):
    solicitud = cola.Solicitud('a', RFC, 'opinion')
    llamadas = []
    def solicitar(servicio, rfc, **kw):
        llamadas.append((servicio, rfc))
        return portal.ResultadoPortal('ok', documento(rfc, servicio))
    monkeypatch.setattr(portal, 'solicitar', solicitar)
    cancelar = Event()
    assert not cola.consultar(config, solicitud, cancelar).pdf
    resultado = cola.consultar(config, solicitud, cancelar, PASSWORD)
    assert cola.archivar(config, solicitud, resultado) == 'Archivado'
    assert cola.archivar(config, solicitud, resultado) == 'Ya archivado'
    assert not cola.consultar(config, cola.Solicitud('b', OTRO, 'opinion'), cancelar).pdf
    cancelar.set()
    assert not cola.consultar(config, solicitud, cancelar).pdf
    assert llamadas == [('opinion', RFC)]


def test_pantalla_cola(config, monkeypatch):
    import customtkinter as ctk
    from conxml.ui.app import ConXmlApp
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip('Sin pantalla')
    try:
        app = ConXmlApp(raiz, cliente_actual='a')
        app.navegar("opinion")
        from conxml.ui.modo_sat import AUTO, SEMI
        assert app._pantalla_actual.modo.selector.get() == SEMI
        app._pantalla_actual._cola()
        pantalla = app._pantalla_actual
        assert pantalla._tramites() == ['opinion']
        assert not pantalla.modo.automatica
        pantalla.modo.elegir(AUTO)
        pantalla.opciones['constancia'].select()
        pantalla._todos()
        pantalla.visible.select()
        cola_ui = []
        def ejecutar(trabajo, recibir, texto):
            cola_ui.append((trabajo, recibir))
            return True
        app.ejecutar = ejecutar
        app._ocupada = False
        assert len(pantalla._seleccion()) == 2
        def consultar(cfg, solicitud, *args):
            return portal.ResultadoPortal('ok', documento(solicitud.rfc, solicitud.servicio))
        monkeypatch.setattr(cola, 'consultar', consultar)
        from conxml.ui import pantalla_cola
        preguntas = []
        monkeypatch.setattr(pantalla_cola, "archivos_guardados", lambda *args: True)
        monkeypatch.setattr(pantalla_cola.simpledialog, "askstring", lambda *a, **k: preguntas.append(a[0]) or PASSWORD)
        pantalla.iniciar()
        while cola_ui:
            trabajo, recibir = cola_ui.pop(0)
            recibir(trabajo())
        assert len(preguntas) == 4
        assert pantalla.vista.finalizado
        assert "4 de 4" in pantalla.vista.bitacora.get("1.0", "end")
        assert len(pantalla.estados) == 4
        assert set(pantalla.estados.values()) == {'Archivado'}
        assert len(listar(config, 'a', RFC)) == len(listar(config, 'b', OTRO)) == 2
        pantalla.iniciar()
        pantalla._detener()
        trabajo, recibir = cola_ui.pop()
        recibir(trabajo())
        assert not cola_ui and not pantalla.activa
        assert set(pantalla.estados.values()) == {'Detenido'}

        intentos = []
        def fallo(cfg, solicitud, *args):
            intentos.append(solicitud.rfc)
            if solicitud.rfc == RFC:
                return portal.ResultadoPortal("HTTP 500", fallo_acceso=True)
            return consultar(cfg, solicitud, *args)
        monkeypatch.setattr(cola, "consultar", fallo)
        pantalla.iniciar()
        while cola_ui:
            trabajo, recibir = cola_ui.pop(0)
            recibir(trabajo())
        assert intentos.count(RFC) == 1
        assert intentos.count(OTRO) == 2
        assert sum(e.startswith("Omitido") for e in pantalla.estados.values()) == 1
        preguntas.clear()
        pantalla.modo.elegir(SEMI)
        asistidas = []
        def simular(servicio, rfc, **kwargs):
            assert not kwargs.get("fiel")
            asistidas.append((servicio, rfc))
            return portal.ResultadoPortal("ok", documento(rfc, servicio))
        monkeypatch.setattr(portal, "solicitar", simular)
        pantalla.iniciar()
        while cola_ui:
            trabajo, recibir = cola_ui.pop(0)
            recibir(trabajo())
        assert not preguntas and len(set(asistidas)) == 4
        assert pantalla.progreso.get() == 1
    finally:
        raiz.destroy()


def test_envio_filtra_secretos(fiel):
    from types import SimpleNamespace
    from urllib.parse import urlencode
    url = "https://loginda.siat.sat.gob.mx/nidp/app/login"
    desafio = dict(destino=url, n=DESAFIO, campos=[['guid', DESAFIO]])
    req = SimpleNamespace(method="POST", url=url, is_navigation_request=lambda: True,
                          headers={"content-type": "application/x-www-form-urlencoded"})
    req.post_data = urlencode(dict(guid=DESAFIO, token=acceso.respuesta_local(fiel, RFC, DESAFIO)))
    assert acceso._envio_valido(req, desafio, fiel.certificado_der, RFC)
    assert not acceso._envio_valido(req, desafio, fiel.certificado_der, OTRO)
    for extra in ('&password=abc', '&token=abc', '&guid=otro', '&archivo=key'):
        copia = SimpleNamespace(**vars(req))
        copia.post_data += extra
        assert not acceso._envio_valido(copia, desafio, fiel.certificado_der, RFC)


@pytest.mark.parametrize("campo", ["jcaptcha", "g-recaptcha-response", "cf-turnstile-response"])
def test_verificacion_requiere_acceso_asistido_antes_de_cargar_archivos(campo):
    from types import SimpleNamespace

    url = "https://login.siat.sat.gob.mx/nidp/idff/sso"
    operaciones = []

    def locator(selector):
        operaciones.append(selector)
        return SimpleNamespace(click=lambda **_: None, wait_for=lambda **_: None)

    pagina = SimpleNamespace(
        url=url,
        wait_for_load_state=lambda *_, **__: None,
        locator=locator,
        evaluate=lambda _: {"destino": url, "n": "sesion-ficticia", "campos": [(campo, "")]},
    )
    with pytest.raises(acceso.AccesoFallido, match="ConXml detectó un campo de verificación.*Usa Acceso asistido"):
        acceso.iniciar(pagina, "constancia", RFC, None, Event(), None, lambda *_: None)
    assert operaciones == ["#buttonFiel", "form#certform"]


@pytest.mark.parametrize(("anexo", "motivo"), [
    ([], "campos del formulario agregados u omitidos"),
    ([("guid", "distinto")], "valores del formulario modificados"),
    ([("guid", "simulado"), ("campo_nuevo", "no-registrar")],
     "campos del formulario agregados u omitidos"),
    ([("guid", "simulado"), ("jcaptcha", "no-registrar")], "verificación del portal"),
])
def test_diagnostico_del_rechazo_no_revela_campos_ni_valores(anexo, motivo):
    from types import SimpleNamespace
    from urllib.parse import urlencode

    url = "https://portal.example/acceso"
    desafio = {"destino": url, "n": "simulado", "campos": [("guid", "simulado")]}
    req = SimpleNamespace(
        method="POST", url=url, is_navigation_request=lambda: True,
        headers={"content-type": "application/x-www-form-urlencoded"},
        post_data=urlencode([("token", "respuesta-ficticia"), *anexo]),
    )
    assert acceso._motivo_rechazo(req, desafio, None, None) == motivo


def test_raiz_boveda_y_ambiguedad(config, fiel):
    carpeta = carpeta_boveda_firma(config, 'a', crear=True).parent
    for archivo in carpeta_firma(config, 'a').iterdir():
        if archivo.suffix in {".cer", ".key"}:
            archivo.rename(carpeta / archivo.name)
    with pytest.raises(cola.ErrorDescargaSAT):
        cola.desbloquear(config, 'a', RFC, PASSWORD)
    (carpeta / 'otra.key').write_bytes(b'otra')
    assert cola.archivos_guardados(config, 'a') is None


@pytest.mark.parametrize("servicio", ["constancia", "opinion"])
def test_fert_solo_vencimiento_exacto(fiel, servicio):
    from types import SimpleNamespace
    from urllib.parse import urlencode
    host, ruta = acceso.ACCESOS[servicio]
    url = f"https://{host}{ruta}"
    desafio = dict(destino=url, n=DESAFIO, campos=[["guid", DESAFIO], ["fert", ""]])
    req = SimpleNamespace(method="POST", url=url, is_navigation_request=lambda: True,
                          headers={"content-type": "application/x-www-form-urlencoded"})
    token = acceso.respuesta_local(fiel, RFC, DESAFIO)
    fecha = fiel.certificado.not_valid_after_utc.strftime("%y%m%d%H%M%SZ")
    for valor in (fecha, "", "991231235959Z", "inesperado"):
        req.post_data = urlencode(dict(token=token, guid=DESAFIO, fert=valor))
        assert acceso._envio_valido(req, desafio, fiel.certificado_der, RFC) == (valor == fecha)
    req.post_data = urlencode(dict(token=token, guid=DESAFIO, fert=fecha)) + "&fert=" + fecha
    assert not acceso._envio_valido(req, desafio, fiel.certificado_der, RFC)
