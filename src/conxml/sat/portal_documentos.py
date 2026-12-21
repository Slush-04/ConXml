"""Descargas en una sesión temporal del navegador. El SAT gestiona la autenticación."""
import base64
from dataclasses import dataclass
import json
from pathlib import Path
import re
import tempfile
from threading import Event
from time import monotonic
from urllib.parse import urlsplit

from conxml.sat import acceso_portal

TRAMITES = {
    "opinion": "https://ptsc32d.clouda.sat.gob.mx/?/reporteOpinion32DContribuyente",
    "constancia": ("https://wwwmat.sat.gob.mx/app/seg/faces/pages/lanzador.jsf"
                   "?url=/operacion/43824/reimprime-tus-acuses-del-rfc&tipoLogeo=c"
                   "&target=principal&hostServer=https://wwwmat.sat.gob.mx"),
}
LOGIN = {"login.siat.sat.gob.mx", "loginda.siat.sat.gob.mx"}
LIMITE = 20 * 1024 * 1024
BOTON = {
    "constancia": re.compile(r"^generar? constancia(?: de situaci[oó]n fiscal)?$", re.I),
    "opinion": re.compile(r"^(?:generar?|descargar?|obtener) (?:la )?opini[oó]n(?: del? cumplimiento)?$", re.I),
}


@dataclass(frozen=True)
class ResultadoPortal:
    mensaje: str
    pdf: bytes = b""
    fallo_acceso: bool = False


def es_sat(url):
    try:
        partes = urlsplit(url.removeprefix("blob:"))
        return (partes.scheme == "https" and partes.port in (None, 443)
                and not partes.username and not partes.password
                and (partes.hostname == "sat.gob.mx" or (partes.hostname or "").endswith(".sat.gob.mx")))
    except ValueError:
        return False


def _abrir(playwright, perfil, *, pruebas=False, segundo_plano=False, permitir_descargas=True):
    """Perfil exclusivo y desechable. Recibe como descargas incluso los PDF en ventanas nuevas."""
    preferencias = Path(perfil) / "Default" / "Preferences"
    preferencias.parent.mkdir(parents=True, exist_ok=True)
    preferencias.write_text(json.dumps({
        "plugins": {"always_open_pdf_externally": True},
        "credentials_enable_service": False,
        "profile": {"password_manager_enabled": False},
        "autofill": {"profile_enabled": False, "credit_card_enabled": False},
    }), encoding="utf-8")
    from playwright.sync_api import Error
    for canal in ("chrome", "msedge", None):
        try:
            contexto = playwright.chromium.launch_persistent_context(
                perfil, channel=canal, chromium_sandbox=True, headless=pruebas or segundo_plano, offline=pruebas, timeout=15000,
                accept_downloads=permitir_descargas, locale="es-MX", service_workers="block",
            )
            contexto.conxml_sin_red = pruebas
            return contexto
        except Error:
            continue
    return None


def solicitar(servicio, rfc, *, fiel=None, cancelar=None, vista=None):
    """Corre en el trabajador. Evita registrar URLs con tokens o errores del navegador."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return ResultadoPortal("Falta el componente de automatización. Actualiza ConXml o usa Abrir portal SAT.")
    try:
        with tempfile.TemporaryDirectory(prefix="conxml-sat-") as perfil, sync_playwright() as playwright:
            contexto = _abrir(playwright, perfil, segundo_plano=fiel is not None and vista is None)
            if not contexto:
                return ResultadoPortal("No se pudo iniciar Chrome o Edge. Usa Abrir portal SAT para continuar.")
            try:
                return _tramitar(contexto, servicio, rfc, 90 if fiel else 300, fiel=fiel, cancelar=cancelar, vista=vista)
            finally:
                contexto.close()
    except acceso_portal.AccesoFallido as exc:
        return ResultadoPortal(str(exc), fallo_acceso=True)
    except Exception:
        return ResultadoPortal("Se interrumpió la conexión con el portal. Reintenta o usa Abrir portal SAT.")


def _capturar_visor(contexto, pagina, capturas):
    """Lee los PDF en marcos antes de que el visor de Chromium reemplace su contenido."""
    from playwright.sync_api import Error
    try:
        sesion = contexto.new_cdp_session(pagina)
    except Error:
        return

    def documento(evento):
        identificador = {"requestId": evento["requestId"]}
        try:
            url = evento["request"]["url"]
            cabeceras = {h["name"].lower(): h["value"] for h in evento.get("responseHeaders", [])}
            if (evento.get("responseStatusCode") == 200 and es_sat(url)
                    and urlsplit(url).hostname not in LOGIN
                    and cabeceras.get("content-type", "").lower().startswith("application/pdf")
                    and "attachment" not in cabeceras.get("content-disposition", "").lower()
                    and int(cabeceras.get("content-length", "0")) <= LIMITE):
                cuerpo = sesion.send("Fetch.getResponseBody", identificador)
                if cuerpo["base64Encoded"]:
                    capturas.append(base64.b64decode(cuerpo["body"], validate=True))
        except (Error, ValueError):
            pass
        finally:
            try:
                sesion.send("Fetch.continueRequest", identificador)
            except Error:
                pass

    sesion.on("Fetch.requestPaused", documento)
    try:
        sesion.send("Fetch.enable", {"patterns": [{
            "urlPattern": "https://*.sat.gob.mx/*", "resourceType": "Document", "requestStage": "Response",
        }]})
    except Error:
        pass


def _tramitar(contexto, servicio, rfc, espera=300, *, fiel=None, cancelar=None, vista=None):
    from playwright.sync_api import Error
    cancelar = cancelar or Event()
    capturas = []
    descargas = []
    respuestas = []
    error_acceso = None
    completado = False
    generado = False

    def informar(texto):
        if vista:
            vista.informar(texto)

    def paso(pagina, texto):
        informar(texto)
        if vista:
            vista.mostrar(pagina)
            while vista.pausa.is_set() and not cancelar.is_set():
                pagina.wait_for_timeout(200)

    def respuesta(recibida):
        nonlocal error_acceso
        if not es_sat(recibida.url):
            return
        if vista and recibida.request.resource_type == "document":
            tipo = "Acceso SAT" if urlsplit(recibida.url).hostname in LOGIN else "Portal SAT"
            informar(f"{tipo} · {recibida.request.method} · HTTP {recibida.status}")
        if (recibida.request.resource_type == "document" and recibida.status >= 500
                and urlsplit(recibida.url).hostname in LOGIN):
            error_acceso = ResultadoPortal(
                f"El acceso del SAT respondió HTTP {recibida.status}. No se confirmó la sesión. "
                "Inténtalo más tarde o usa Acceso asistido.", fallo_acceso=True)
            return
        if recibida.status != 200:
            return
        mime = recibida.headers.get("content-type", "").split(";")[0].strip().lower()
        if recibida.request.resource_type != "document" and mime in ("application/pdf", "application/octet-stream"):
            respuestas.append(recibida)

    def preparar(pagina):
        pagina.on("download", descargas.append)
        _capturar_visor(contexto, pagina, capturas)

    if fiel is not None and hasattr(contexto, "route_web_socket"):
        contexto.route_web_socket("**/*", lambda socket: socket.close())
    contexto.on("page", preparar)
    contexto.on("response", respuesta)
    if contexto.pages:
        inicio = contexto.pages[0]
        preparar(inicio)
    else:
        inicio = contexto.new_page()
    try:
        informar("Abriendo el trámite oficial")
        inicio.goto(TRAMITES[servicio], wait_until="domcontentloaded", timeout=35000)
    except Error:
        if not descargas and not respuestas and not capturas:
            return error_acceso or ResultadoPortal("No se pudo abrir el trámite del SAT. Revisa tu conexión o usa Abrir portal SAT.")

    if error_acceso:
        return error_acceso
    if fiel is not None and not cancelar.is_set():
        try:
            acceso_portal.iniciar(inicio, servicio, rfc, fiel, cancelar, es_sat, paso)
        except acceso_portal.VerificacionManual as exc:
            if servicio != "constancia" or vista is None or error_acceso:
                return error_acceso or ResultadoPortal(str(exc), fallo_acceso=True)
            fiel = None
            completado = True
            espera = 300
            informar("Completa el acceso en Chrome. ConXml esperará hasta 5 minutos para obtener la Constancia.")
            inicio.bring_to_front()
        except acceso_portal.AccesoFallido as exc:
            return error_acceso or ResultadoPortal(str(exc), fallo_acceso=True)
        except Error:
            return error_acceso or ResultadoPortal(
                "No se completó el acceso con e.firma. Usa el trámite asistido.", fallo_acceso=True)
    limite = monotonic() + espera
    while monotonic() < limite:
        if cancelar.is_set():
            return ResultadoPortal("Trámite detenido.")
        if error_acceso:
            if vista and not inicio.is_closed():
                vista.mostrar(inicio)
            return error_acceso
        while descargas:
            descarga = descargas.pop(0)
            if not es_sat(descarga.url):
                continue
            try:
                ruta = descarga.path()
                if ruta and ruta.stat().st_size <= LIMITE:
                    capturas.append(ruta.read_bytes())
            except (Error, OSError):
                continue
        while respuestas:
            recibida = respuestas.pop(0)
            try:
                if int(recibida.headers.get("content-length", "0")) <= LIMITE:
                    capturas.append(recibida.body())
            except (Error, ValueError):
                continue
        for datos in capturas:
            if datos.startswith(b"%PDF-") and len(datos) <= LIMITE and b"%%EOF" in datos[-4096:]:
                informar("PDF recibido. Verificando trámite y RFC…")
                return ResultadoPortal("PDF recibido", datos)
        capturas.clear()
        abiertas = [p for p in contexto.pages if not p.is_closed()]
        if not abiertas:
            return ResultadoPortal("Se cerró el navegador antes de recibir el documento.")
        if vista:
            vista.mostrar(abiertas[-1])
            if vista.pausa.is_set():
                abiertas[-1].wait_for_timeout(250)
                continue
        for pagina in abiertas:
            for marco in pagina.frames:
                if not es_sat(marco.url):
                    continue
                try:
                    if urlsplit(marco.url).hostname in LOGIN:
                        if fiel is not None:
                            if marco.locator("#buttonFiel, form#certform").count() and monotonic() > limite - espera + 10:
                                return ResultadoPortal(
                                    "El SAT no confirmó el acceso. Revisa la e.firma o usa el trámite asistido.",
                                    fallo_acceso=True)
                            continue
                        if not completado:
                            campo = marco.locator('input#rfc[name="Ecom_User_ID"]')
                            if campo.count() == 1 and campo.is_editable() and not campo.input_value(timeout=800):
                                campo.fill(rfc, timeout=1000)
                                completado = True
                        continue
                    if not generado:
                        boton = marco.get_by_role("button", name=BOTON[servicio]).or_(
                            marco.get_by_role("link", name=BOTON[servicio]))
                        if boton.count() == 1 and boton.is_visible() and boton.is_enabled():
                            informar("Generando documento")
                            boton.click(timeout=2000, no_wait_after=True)
                            generado = True
                    # Algunos visores crean un PDF local sin respuesta HTTP de tipo PDF.
                    incrustado = marco.evaluate(_PDF_INCRUSTADO, LIMITE)
                    if incrustado:
                        capturas.append(base64.b64decode(incrustado, validate=True))
                except (Error, ValueError):
                    continue
        try:
            abiertas[-1].wait_for_timeout(500)
        except Error:
            continue
    return ResultadoPortal("Se agotó el tiempo de espera del PDF. Reintenta o impórtalo manualmente.")


_PDF_INCRUSTADO = """async limite => {
    const visor = [...document.querySelectorAll('iframe, embed, object')].find(el => {
        const url = el.src || el.data || '';
        return url.startsWith('blob:' + location.origin + '/') ||
               url.startsWith('data:application/pdf;base64,');
    });
    if (!visor) return '';
    const pdf = await (await fetch(visor.src || visor.data)).blob();
    if (pdf.size > limite || pdf.type !== 'application/pdf') return '';
    return new Promise(resolve => {
        const lector = new FileReader();
        lector.onload = () => resolve(lector.result.split(',')[1]);
        lector.onerror = () => resolve('');
        lector.readAsDataURL(pdf);
    });
}"""
