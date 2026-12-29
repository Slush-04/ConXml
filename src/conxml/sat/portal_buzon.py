"""Consulta asistida en perfil temporal. Nunca pulsa elementos de las bandejas."""
import re
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit

from conxml.pertenencia import validar_rfc
from conxml.sat.lector_buzon import pendientes_notificaciones, sin_leer, listado_sin_leer
from conxml.sat.portal_documentos import _abrir, es_sat
from conxml.sat import acceso_portal
from conxml.sat.boveda_firma import archivos_para_buzon
from conxml.sat.descarga_masiva import CredencialEFirma, ErrorDescargaSAT
from conxml.catalog.db import Catalogo
from conxml.pertenencia import rfc_actual

LANZADOR = "https://wwwmat.sat.gob.mx/app/seg/faces/pages/lanzador.jsf?url=/buzon&tipoLogeo=c&target=principal"

INICIO = "https://wwwmat.sat.gob.mx/personas/iniciar-sesion"
NOTIFICACIONES = "https://wwwmat.sat.gob.mx/iniciar-expediente/mis-notificaciones/"
MARCO_N = "https://agr.siat.sat.gob.mx/PTSC/notificacionElectronica/faces/Pages/principalNotificaciones.jsf"


def coincide(url, esperado):
    partes = urlsplit(url)
    return partes._replace(query="", fragment="").geturl() == esperado


def leer_marco(pagina, superior, origen):
    if not coincide(pagina.url, superior):
        return None
    marcos = [f for f in pagina.frames if coincide(f.url, origen)]
    if len(marcos) != 1:
        return None
    marco = marcos[0]
    if marco.parent_frame != pagina.main_frame or not marco.frame_element().is_visible():
        return None
    return marco


def notificaciones(pagina, rfc):
    marco = leer_marco(pagina, NOTIFICACIONES, MARCO_N)
    if marco is None:
        return None
    etiquetas = marco.evaluate(r"""() => {
        if(document.readyState !== 'complete') return [];
        return document.body.innerText.split(/[\n\t]+/).map(s=>s.trim())
          .filter(s=>/^(Destinatario\s*:|Notificaciones:$|Pendientes\b)/i.test(s));
    }""")
    if not etiquetas or not coincide(pagina.url, NOTIFICACIONES):
        return None
    return pendientes_notificaciones(marco.url, etiquetas, rfc)


def firma_buzon(config, cliente, rfc, clave):
    with Catalogo(config.db_path, solo_lectura=True) as catalogo:
        rfc_actual(catalogo.conn, cliente, rfc)
    if not clave:
        raise ValueError("Falta desbloquear la e.firma.")
    try:
        cer, key = archivos_para_buzon(config, cliente)
        llave = key.read_bytes()
        firma = CredencialEFirma.cargar(cer, key, clave)
        if firma.rfc != rfc or llave != key.read_bytes():
            raise ValueError("La e.firma cambió o pertenece a otro RFC.")
        return acceso_portal.FormularioLocal(firma.certificado_der, llave, clave)
    except (OSError, ErrorDescargaSAT) as exc:
        raise ValueError("Revisa la e.firma, su vigencia y la contraseña de la llave.") from exc


def autenticar(pagina, rfc, fiel, cancelar, informar):
    if cancelar.is_set():
        return
    contexto = pagina.context
    contexto.route_web_socket("**/*", lambda socket: socket.close())
    informar("Conectando con el acceso oficial del Buzón…")
    pagina.goto(LANZADOR, wait_until="domcontentloaded", timeout=30000)
    try:
        acceso_portal.iniciar(pagina, "buzon", rfc, fiel, cancelar, es_sat,
                              lambda _, texto: informar(texto))
    except acceso_portal.AccesoFallido as exc:
        raise ValueError(str(exc)) from None
    if cancelar.is_set():
        return
    informar("Verificando el inicio de sesión…")
    for _ in range(100):
        if cancelar.is_set():
            return
        if es_sat(pagina.url) and not acceso_portal.origen_valido(pagina.url, "buzon"):
            if pagina.get_by_role("link", name="Cerrar sesión", exact=True).count():
                informar("Consultando el listado de notificaciones…")
                if cancelar.is_set():
                    return
                contexto.route("**/*", solo_listados)
                pagina.goto(NOTIFICACIONES, wait_until="domcontentloaded", timeout=30000)
                return
        pagina.wait_for_timeout(300)
    raise ValueError("No se confirmó el acceso al Buzón. Usa el acceso asistido.")


def consultar(rfc, cancelar, informar, *, fiel=None):
    from playwright.sync_api import sync_playwright
    rfc = validar_rfc(rfc)
    with TemporaryDirectory(prefix="conxml-buzon-") as perfil, sync_playwright() as pw:
        contexto = _abrir(pw, perfil, permitir_descargas=False, segundo_plano=fiel is not None)
        if not contexto:
            raise ValueError("No se pudo abrir Chrome o Edge.")
        try:
            pagina = contexto.pages[0] if contexto.pages else contexto.new_page()
            if fiel is not None:
                autenticar(pagina, rfc, fiel, cancelar, informar)
                fiel = None
                return revisar(contexto, rfc, cancelar, informar, espera=45)
            informar("Inicia sesión y entra a Mis expedientes → Mis notificaciones.")
            pagina.goto(INICIO, wait_until="domcontentloaded", timeout=30000)
            return revisar(contexto, rfc, cancelar, informar)
        finally:
            contexto.close()


class LecturaParcial(ValueError):
    def __init__(self, n):
        self.notificaciones = n
        super().__init__(f"Hay {n} notificaciones pendientes. Comprueba Mis comunicados manualmente.")


def revisar(contexto, rfc, cancelar, informar, espera=300):
    limite = monotonic() + espera
    previo = None
    activa = None
    n = None
    titular = None
    while monotonic() < limite and not cancelar.is_set():
        paginas = [p for p in contexto.pages if coincide(p.url, NOTIFICACIONES)]
        if activa is None and len(paginas) == 1:
            activa = paginas[0]
        if not contexto.pages or len(paginas) > 1 or (activa and activa.is_closed()):
            raise ValueError("No hay una única ventana de consulta activa.")
        if activa is None:
            contexto.pages[0].wait_for_timeout(400)
            continue
        if n is None:
            valor = notificaciones(activa, rfc)
            lectura = (valor, encabezado(activa)) if valor is not None else None
            if lectura is not None and previo == lectura:
                n, titular = lectura
                previo = None
                informar(f"Notificaciones pendientes {n}. Consultando Mis comunicados…")
                if cancelar.is_set():
                    break
                if not pasar_a_comunicados(activa):
                    informar(f"Notificaciones pendientes {n}. Entra a Mis expedientes → Mis comunicados sin abrir mensajes.")
            else:
                previo = lectura
        else:
            try:
                valor = comunicados(activa, rfc, titular)
            except ValueError as exc:
                raise LecturaParcial(n) from exc
            if valor is not None and previo == valor:
                return n, valor
            previo = valor
        activa.wait_for_timeout(500)
    if n is not None and not cancelar.is_set():
        raise LecturaParcial(n)
    raise ValueError("Consulta cancelada o incompleta. No se guardaron conteos.")


COMUNICADOS = "https://wwwmat.sat.gob.mx/iniciar-expediente/mis-comunicados/"


MARCO_C = "https://aplicacionesc.mat.sat.gob.mx/WebComunicados/Comunicados.aspx"


def solo_listados(ruta):
    """Tras autenticar, rechazar navegación a detalles, adjuntos y formularios."""
    req = ruta.request
    url = urlsplit(req.url)
    if req.is_navigation_request():
        permitida = req.method == "GET" and (
            req.url in (NOTIFICACIONES, COMUNICADOS, MARCO_C, MARCO_N, MARCO_N + "?showMessages=false")
        )
        if not permitida:
            return ruta.abort()
    elif url.path.lower().endswith((".pdf", ".zip", ".xml", ".p7m")):
        return ruta.abort()
    return ruta.fallback()


def encabezado(pagina):
    enlaces = pagina.get_by_role("link", name=re.compile(r"^Buzón Tributario de\s+", re.I))
    if enlaces.count() != 1:
        raise ValueError("No se identificó al titular del Buzón.")
    titulo = " ".join(enlaces.inner_text(timeout=2000).split()).casefold()
    nombre = titulo.removeprefix("buzón tributario de ")
    if not nombre or titulo == nombre:
        raise ValueError("Encabezado del Buzón incompleto.")
    return nombre


def pasar_a_comunicados(pagina):
    if not coincide(pagina.url, NOTIFICACIONES):
        raise ValueError("Cambió la sesión durante la consulta.")
    # Ruta fija del listado. No seguir vínculos extraídos de mensajes.
    pagina.goto(COMUNICADOS, wait_until="domcontentloaded", timeout=20000)
    return coincide(pagina.url, COMUNICADOS)


def comunicados(pagina, rfc, titular):
    marco = leer_marco(pagina, COMUNICADOS, MARCO_C)
    if marco is None:
        return None
    if not titular or encabezado(pagina) != titular:
        raise ValueError("Cambió el titular entre bandejas. Revisión descartada.")
    # Solo salen del marco los indicadores del listado. No enviar asuntos a Python.
    datos = marco.evaluate(r"""() => {
        if (document.readyState !== 'complete' || document.querySelector('[aria-busy="true"]')) return null;
        const marcas = [];
        let dentro = false;
        for (const parte of document.body.innerText.split(/[\n\t]+/)) {
            const s = parte.trim().replace(/\s+/g,' ');
            if (!s) continue;
            if (/^Destinatario\s*:/i.test(s)) marcas.push(s);
            else if (/^Mensajes no leídos(?: *\(\d+\))?$/i.test(s)) {
                dentro = !/\(0*[1-9][0-9]*\)$/.test(s);
                marcas.push(s);
            } else if (/^Mensajes leídos$/i.test(s)) {
                dentro = false;
                marcas.push(s);
            } else if (dentro) marcas.push(s === 'No existe información' ? s : '?');
        }
        return marcas;
    }""")
    if not datos:
        return None
    if not coincide(pagina.url, COMUNICADOS) or not coincide(marco.url, MARCO_C):
        raise ValueError("Cambió el listado de comunicados.")
    if any(t.casefold().startswith("destinatario") for t in datos):
        return sin_leer(datos, rfc)
    return listado_sin_leer(datos)
