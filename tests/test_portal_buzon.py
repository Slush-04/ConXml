from threading import Event

import pytest
from playwright.sync_api import sync_playwright

from conxml.sat import portal_buzon as portal
from conxml.sat.lector_buzon import sin_leer

RFC = "AAA010101AAA"


@pytest.mark.parametrize("datos", [
    ["Total de mensajes: 8"], ["No leídos (2)", "No leídos (0)"], ["Sin leer"], ["Recibidos (0)"],
    ["Mensajes no leídos (0)", "?"], ["Mensajes no leídos (0)", "Mensajes no leídos"]
])
def test_no_infiere_lecturas(datos):
    with pytest.raises(ValueError):
        sin_leer([f"Destinatario: {RFC}", *datos], RFC)


@pytest.mark.parametrize("vacio", [True, False])
def test_listados_sin_abrir(tmp_path, vacio):
    with sync_playwright() as pw:
        ctx = portal._abrir(pw, str(tmp_path / "perfil"), pruebas=True, permitir_descargas=False)
        if not ctx:
            pytest.skip("Requiere navegador")
        try:
            documentos = []
            boton = '<a href="/documento" onclick="alert(1)">Ver</a>'
            nombre = f"<div>Destinatario: {RFC}</div>"
            titulo = '<a href="/buzon">Buzón Tributario de &nbsp;Empresa Prueba</a>'
            vacia = '<div>Mensajes no leídos</div><div>No existe información</div><div>Mensajes leídos</div>'
            paginas = {
                portal.NOTIFICACIONES: titulo + f'<button>Mis expedientes</button><a href="{portal.COMUNICADOS}">Mis comunicados</a><iframe src="{portal.MARCO_N}"></iframe>',
                portal.MARCO_N: nombre + '<div>Notificaciones:</div><div>Pendientes (0)</div>' + boton,
                portal.COMUNICADOS: titulo + f'<iframe src="{portal.MARCO_C}"></iframe>',
                portal.MARCO_C: (vacia if vacio else nombre + '<div>Mensajes no leídos (3)</div>') + boton,
            }

            def responder(route):
                url = route.request.url
                if url not in paginas:
                    documentos.append(url)
                    return route.abort()
                route.fulfill(content_type="text/html; charset=utf-8", body=paginas[url])

            ctx.route("**/*", responder)
            ctx.route("**/*", portal.solo_listados)
            pagina = ctx.pages[0]
            pagina.on("dialog", lambda dialog: (documentos.append("clic"), dialog.dismiss()))
            pagina.goto(portal.NOTIFICACIONES)
            with pytest.raises(ValueError):
                portal.notificaciones(pagina, "BBB020202BBB")
            assert portal.revisar(ctx, RFC, Event(), lambda _: None, espera=8) == (0, 0 if vacio else 3)
            with pytest.raises(ValueError):
                portal.comunicados(pagina, RFC, "empresa distinta")
            pagina.locator("iframe").evaluate("f => f.style.display='none'")
            assert portal.comunicados(pagina, RFC, "empresa prueba") is None
            assert not documentos
        finally:
            ctx.close()


@pytest.mark.parametrize("interior", [[], ["?"], ["No existe información", "?"], ["No existe información"] * 2])
def test_listado_ambiguo_no_es_cero(interior):
    with pytest.raises(ValueError):
        portal.listado_sin_leer(["Mensajes no leídos", *interior, "Mensajes leídos"])


def test_boveda_anterior_solo_lectura(tmp_path, monkeypatch):
    from conxml.config import Config
    from conxml.sat import boveda_firma as firma
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    cfg = Config()
    with portal.Catalogo(cfg.db_path) as db:
        db.crear_cliente("uno", "Ejemplo", RFC)
    _, anterior, raiz = firma._antiguas(cfg, "uno")
    anterior.mkdir(parents=True, exist_ok=True)
    marca = raiz / firma._MARCA
    marca.write_text("uno")
    par = anterior / "demo.cer", anterior / "demo.key"
    for archivo in par:
        archivo.write_bytes(b"prueba")
    assert firma.archivos_para_buzon(cfg, "uno") == par
    assert not firma.carpeta_firma(cfg, "uno").exists()
    marca.write_text("otro")
    with pytest.raises(ValueError):
        firma.archivos_para_buzon(cfg, "uno")
    with pytest.raises(ValueError):
        portal.firma_buzon(cfg, "uno", "BBB020202BBB", "prueba")


def test_autenticacion_cancelada_no_navega():
    cancelar = Event()
    cancelar.set()
    portal.autenticar(None, RFC, None, cancelar, None)


def test_origen_efirma_buzon():
    validar = portal.acceso_portal.origen_valido
    assert validar("https://login.siat.sat.gob.mx/nidp/idff/sso", "buzon")
    for url in ["http://login.siat.sat.gob.mx/nidp/idff/sso",
                "https://login.siat.sat.gob.mx.example.org/nidp/idff/sso", portal.COMUNICADOS]:
        assert not validar(url, "buzon")
