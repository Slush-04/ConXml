from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from reportlab.pdfgen.canvas import Canvas

from conxml import servicios
from conxml.catalog.db import Catalogo
from conxml.expediente import Duplicado, listar
from conxml.sat import portal_documentos as portal

RFC = "ABC010101AA1"
OTRO = "DEF020202BB2"


def pdf(titulo="Opinión del cumplimiento", rfc=RFC):
    salida = BytesIO()
    doc = Canvas(salida)
    doc.drawString(20, 500, titulo)
    doc.drawString(20, 450, rfc)
    doc.save()
    return salida.getvalue()


def test_origenes():
    assert all(portal.es_sat(url) for url in portal.TRAMITES.values())
    assert portal.es_sat("blob:https://www.sat.gob.mx/identificador")
    for url in ("http://sat.gob.mx", "https://sat.gob.mx.example.org", "https://notsat.gob.mx",
                "https://sat.gob.mx@otro.com", "https://sat.gob.mx:8080", "file:///tmp/documento.pdf"):
        assert not portal.es_sat(url)


def test_guardar_solo_tramite_solicitado(tmp_path):
    config = SimpleNamespace(base=tmp_path)
    for datos in (pdf(rfc=OTRO), pdf(rfc=RFC + " " + OTRO), pdf("Constancia de situación fiscal"), b"no PDF"):
        with pytest.raises(ValueError):
            servicios.guardar_descarga(config, "a", RFC, "opinion", datos)
    assert not listar(config, "a", RFC)
    datos = pdf()
    ruta = servicios.guardar_descarga(config, "a", RFC, "opinion", datos)
    assert ruta.read_bytes() == datos
    with pytest.raises(Duplicado):
        servicios.guardar_descarga(config, "a", RFC, "opinion", datos)


def test_cambiar_cliente_mientras_descarga(tmp_path, monkeypatch):
    from conxml.ui.pantalla_servicios import PantallaServicio
    from tkinter import messagebox
    config = SimpleNamespace(base=tmp_path)
    app = SimpleNamespace(db_path=tmp_path / "test.db", _pantalla_actual=None, _clave_pantalla="resumen")
    with Catalogo(app.db_path) as db:
        db.crear_cliente("a", "A", RFC)
        db.crear_cliente("b", "B", OTRO)
    panel = SimpleNamespace(app=app, cliente="a", rfc=RFC, servicio="opinion", titulo="32-D", configuracion=config)
    def ejecutar(fn, recibir, texto):
        panel.cliente = "b"
        panel.rfc = OTRO
        recibir(portal.ResultadoPortal("ok", pdf()))
    app.ejecutar = ejecutar
    monkeypatch.setattr(messagebox, "showinfo", lambda *args, **kw: None)
    PantallaServicio._solicitar(panel)
    assert len(listar(config, "a", RFC)) == 1
    assert not listar(config, "b", OTRO)


@pytest.fixture
def navegador(tmp_path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        contexto = portal._abrir(p, str(tmp_path / "perfil"), pruebas=True)
        if not contexto:
            pytest.skip("Requiere navegador local.")
        try:
            yield contexto
        finally:
            contexto.close()


@pytest.mark.parametrize("servicio, modo", [
    ("constancia", "adjunto"), ("opinion", "visor"), ("opinion", "blob"), ("constancia", "ventana"),
])
def test_navegador_sin_red(navegador, servicio, modo):
    contexto = navegador
    datos = pdf("Constancia de situación fiscal" if servicio == "constancia" else "Opinión del cumplimiento")
    rutas = []
    def simular(route):
        url = route.request.url
        rutas.append(url)
        if url == portal.TRAMITES[servicio]:
            route.fulfill(content_type="text/html", body="""<script>
                setTimeout(() => location.href='https://login.siat.sat.gob.mx/inicio', 50)
                </script>""")
        elif urlsplit(url).hostname == "login.siat.sat.gob.mx":
            route.fulfill(content_type="text/html", body=f"""
              <input id="rfc" name="Ecom_User_ID"
                  oninput="if(this.value=='{RFC}') location.href='https://www.sat.gob.mx/generar'">
            """)
        elif url.startswith(("chrome-extension://", "chrome://")):
            route.continue_()
        elif url.endswith("/generar"):
            if modo == "adjunto":
                html = '<button onclick="location.href=\'/pdf\'">Generar Constancia</button>'
            elif modo == "ventana":
                html = """<button onclick="window.open('/pdf')">Generar Constancia</button>"""
            elif modo == "visor":
                html = '<iframe width="900" height="650" src="/pdf"></iframe>'
            else:
                import base64
                html = '<iframe src="data:application/pdf;base64,' + base64.b64encode(datos).decode() + '"></iframe>'
            route.fulfill(content_type="text/html", body=html)
        elif url.endswith("/pdf"):
            disposition = "attachment" if modo == "adjunto" else "inline"
            route.fulfill(content_type="application/pdf", body=datos,
                          headers={"Content-Disposition": disposition + "; filename=doc.pdf"})
        else:
            route.abort()
    contexto.route("**/*", simular)
    resultado = portal._tramitar(contexto, servicio, RFC, espera=6)
    assert resultado.pdf == datos, (resultado.mensaje, rutas)
    if modo != "blob":
        assert rutas.count("https://www.sat.gob.mx/pdf") == 1


def test_cancelar_sin_documento():
    class Inicio:
        def on(self, *args):
            pass

        def goto(self, *args, **kwargs):
            pass

        def is_closed(self):
            return True

    class Sesion:
        pages = [Inicio()]

        def on(self, *args):
            pass

        def new_cdp_session(self, pagina):
            from playwright.sync_api import Error
            raise Error("closed")
    resultado = portal._tramitar(Sesion(), "opinion", RFC)
    assert not resultado.pdf
    assert "cerró" in resultado.mensaje


@pytest.mark.parametrize("host", sorted(portal.LOGIN))
def test_no_esperar_pdf_si_falla_el_acceso(host):
    eventos = {}

    class Pagina:
        def on(self, *args):
            pass

        def goto(self, *args, **kwargs):
            eventos["response"](SimpleNamespace(url=f"https://{host}/nidp/app/login?sesion=privada",
                status=500, request=SimpleNamespace(resource_type="document")))

    class Contexto:
        pages = [Pagina()]

        def on(self, evento, callback):
            eventos[evento] = callback

        def new_cdp_session(self, pagina):
            from playwright.sync_api import Error
            raise Error("sin visor")

    resultado = portal._tramitar(Contexto(), "opinion", RFC, fiel=object())
    assert resultado.fallo_acceso
    assert "HTTP 500" in resultado.mensaje
    assert "privada" not in resultado.mensaje
    assert not resultado.pdf


def test_vista_integrada_en_memoria(navegador):
    import customtkinter as ctk
    import tkinter as tk
    from conxml.ui.navegador_sat import NavegadorSAT
    from conxml.ui import theme as th
    try:
        raiz = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        th.configurar_ctk()
        ventana = NavegadorSAT(raiz, lambda: None)
        pagina = navegador.pages[0]
        navegador.route("**/*", lambda r: r.fulfill(content_type="text/html",
            body='<input type=password value="prueba"><button>e.firma</button>'))
        pagina.goto(portal.TRAMITES['opinion'])
        ventana.informar('Formulario')
        ventana.mostrar(pagina)
        ventana.terminar('Fin')
        raiz.update()
        assert ventana.imagen is not None
        assert "Formulario" in ventana.bitacora.get("1.0", "end")
        assert "prueba" not in ventana.bitacora.get("1.0", "end")
        assert ventana.imagen.getpixel((20, 14))[0] > 190
    finally:
        raiz.destroy()

@pytest.mark.parametrize("visible", [True, False])
def test_ventana_automatica(monkeypatch, visible):
    from contextlib import nullcontext
    import playwright.sync_api as api

    opciones = {}
    def abrir(perfil, **kwargs):
        opciones.update(kwargs)
        return SimpleNamespace(close=lambda: None)

    navegador = SimpleNamespace(launch_persistent_context=abrir)
    monkeypatch.setattr(api, "sync_playwright", lambda: nullcontext(SimpleNamespace(chromium=navegador)))
    monkeypatch.setattr(portal, "_tramitar", lambda *a, **kw: portal.ResultadoPortal("ok"))
    resultado = portal.solicitar("opinion", RFC, fiel=object(), vista=object() if visible else None)
    assert resultado.mensaje == "ok"
    assert opciones["headless"] is (not visible)
    assert opciones["chromium_sandbox"] is True


def test_recursos_32d_aislados(monkeypatch):
    from unittest.mock import Mock
    from conxml.sat import recursos_32d as recursos
    cliente = Mock()
    monkeypatch.setattr(recursos.http.client, "HTTPSConnection", cliente)
    res = cliente.return_value.getresponse.return_value
    res.status = 200
    res.getheader.return_value = "application/javascript"
    res.read.return_value = b"ok"
    ruta = Mock()
    q = ruta.request
    q.url = next(u for u in recursos.PUBLICOS if "single-spa" in u) + "?v=privado"
    q.method = "GET"
    q.resource_type = "script"
    q.frame.url = portal.TRAMITES["opinion"]
    recursos.recurso(ruta)
    cliente.return_value.request.assert_called_once_with("GET", urlsplit(q.url).path)
    ruta.fulfill.assert_called_once()
    q.frame.url = "https://loginda.siat.sat.gob.mx/nidp/app/login"
    recursos.recurso(ruta)
    q.frame.url = portal.TRAMITES["opinion"]
    q.url = "https://otro.example/script.js"
    recursos.recurso(ruta)
    assert ruta.abort.call_count == 2
    cliente.assert_called_once()


def test_constancia_manual_misma_sesion(navegador):
    from threading import Event
    datos = pdf("Constancia de situación fiscal")
    mensajes, rutas = [], []
    vista = SimpleNamespace(pausa=Event(), mostrar=lambda pagina: None, informar=mensajes.append)
    login = "https://login.siat.sat.gob.mx/nidp/idff/sso"

    def simular(route):
        url = route.request.url
        rutas.append(url)
        if url == portal.TRAMITES["constancia"]:
            html = f"<script>location.replace('{login}')</script>"
        elif url == login:
            html = """<button id="buttonFiel" onclick="location.href='?firma'">e.firma</button>"""
        elif url == login + "?firma":
            html = """<input id="tokenuuid" value="abc"><form method="post" id="certform">
                <input type="hidden" name="guid" value="abc"><input type="hidden" name="token">
                <input type="hidden" name="jcaptcha"></form><input id="jcaptchainput" type="text">
                <script>setTimeout(()=>location.href='https://www.sat.gob.mx/generar',700)</script>"""
        elif url.endswith("/generar"):
            html = """<button onclick="location.href='/pdf'">Generar Constancia</button>"""
        elif url.endswith("/pdf"):
            return route.fulfill(content_type="application/pdf", body=datos,
                headers={"Content-Disposition": "attachment; filename=doc.pdf"})
        else:
            return route.abort()
        route.fulfill(content_type="text/html", body=html)

    navegador.route("**/*", simular)
    from threading import Timer
    cancelar = Event()
    limite = Timer(12, cancelar.set)
    limite.start()
    try:
        res = portal._tramitar(navegador, "constancia", RFC, fiel=object(), vista=vista, cancelar=cancelar)
    finally:
        limite.cancel()
    assert res.pdf == datos
    assert any("Completa el acceso" in m for m in mensajes)
    assert rutas.count(login) == rutas.count("https://www.sat.gob.mx/pdf") == 1
