"""Prueba local de posesión de la e.firma para trámites de consulta."""
from base64 import b64decode, b64encode
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit, parse_qsl
from dataclasses import dataclass
from cryptography import x509
from cryptography.exceptions import InvalidSignature

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from conxml.sat.descarga_masiva import _rfc_certificado


ACCESOS = {
    "buzon": ("login.siat.sat.gob.mx", "/nidp/idff/sso"),
    "opinion": ("loginda.siat.sat.gob.mx", "/nidp/app/login"),
    "constancia": ("login.siat.sat.gob.mx", "/nidp/idff/sso"),
}


class AccesoFallido(Exception):
    pass


class VerificacionManual(AccesoFallido):
    """Intervención requerida antes de cargar archivos o contraseñas."""


_MOTIVO_VERIFICACION = "verificación del portal"
_ACCESO_ASISTIDO = "ConXml detectó un campo de verificación y detuvo el envío automático. Usa Acceso asistido."


def _incluye_verificacion(campos, vacio_csf=False):
    """Los controles de verificación nunca se procesan en el modo automático."""
    return any("captcha" in nombre.casefold() or "turnstile" in nombre.casefold()
               for nombre, valor in campos
               if not (vacio_csf and nombre == "jcaptcha" and valor == ""))


def origen_valido(url, servicio):
    partes = urlsplit(url)
    return (partes.scheme == "https" and (partes.netloc, partes.path) == ACCESOS[servicio])


def respuesta_local(fiel, rfc, desafio):
    """Solo admite el formato UUID de acceso del SAT. Nunca firma contenido de un documento."""
    if not isinstance(desafio, str) or not re.fullmatch(r"[a-zA-Z0-9+/]{48}", desafio):
        raise AccesoFallido("Desafío de sesión no reconocido.")
    if not re.fullmatch(rb"[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}", b64decode(desafio)):
        raise AccesoFallido("Identificador de sesión no válido.")
    cer = fiel.certificado
    if _rfc_certificado(cer) != rfc or fiel.rfc != rfc:
        raise AccesoFallido("La e.firma no corresponde al RFC.")
    if not cer.not_valid_before_utc <= datetime.now(timezone.utc) <= cer.not_valid_after_utc:
        raise AccesoFallido("e.firma fuera de vigencia.")
    serie = cer.serial_number.to_bytes((cer.serial_number.bit_length() + 7) // 8, "big")
    if not re.fullmatch(rb"[0-9]{20}", serie):
        raise AccesoFallido("Serie de e.firma no reconocida.")
    cadena = desafio.encode("ascii") + b"|" + rfc.encode("utf-8") + b"|" + serie
    # El formulario de acceso del SAT exige esta firma y doble codificación de la misma.
    firma = fiel.llave.sign(cadena, padding.PKCS1v15(), hashes.SHA1())
    return b64encode(b64encode(cadena) + b"#" + b64encode(b64encode(firma))).decode("ascii")


@dataclass(frozen=True, repr=False)
class FormularioLocal:
    certificado: bytes
    llave: bytes
    clave: str


def _envio_valido(req, desafio, certificado, rfc):
    """Aceptar solo campos preexistentes y la prueba de posesión del desafío actual."""
    return not _motivo_rechazo(req, desafio, certificado, rfc)


def _motivo_rechazo(req, desafio, certificado, rfc):
    """Devuelve únicamente categorías, nunca datos de sesión o del cliente."""
    if req.method != "POST" or not req.is_navigation_request():
        return "tipo de solicitud"
    if req.url != desafio["destino"].split("#", 1)[0]:
        return "destino del formulario"
    tipo = req.headers.get("content-type", "").partition(";")[0].strip().lower()
    if tipo != "application/x-www-form-urlencoded":
        return "tipo de contenido"
    try:
        campos = parse_qsl(req.post_data or "", keep_blank_values=True, max_num_fields=64,
                           strict_parsing=True, errors="strict")
    except (ValueError, TypeError):
        return "estructura del formulario"
    vacio = (desafio.get("vacio_csf") is True and origen_valido(req.url, "constancia")
             and list(map(tuple, desafio["campos"])).count(("jcaptcha", "")) == 1)
    if _incluye_verificacion(campos, vacio) or _incluye_verificacion(desafio["campos"], vacio):
        return _MOTIVO_VERIFICACION
    try:
        token, = [v for k, v in campos if k == "token"]
    except ValueError:
        return "estructura del formulario"
    esperados = [(k, re.sub(r"\r\n?|\n", "\r\n", v)) for k, v in desafio["campos"]]
    actuales = [(k, v) for k, v in campos if k != "token"]
    # El formulario de CSF y 32-D copia la vigencia del certificado (ASN.1 UTCTime)
    # en fert al leer el .cer. Derivarla localmente sin confiar en el DOM.
    if (any(origen_valido(req.url, servicio) for servicio in ("constancia", "opinion"))
            and ("fert", "") in esperados
            and sum(k == "fert" for k, _ in esperados) == 1):
        try:
            fin = x509.load_der_x509_certificate(certificado).not_valid_after_utc
        except (ValueError, TypeError):
            return "certificado inválido"
        esperados[esperados.index(("fert", ""))] = ("fert", fin.strftime("%y%m%d%H%M%SZ"))
        if [v for k, v in actuales if k == "fert"] != [fin.strftime("%y%m%d%H%M%SZ")]:
            return "vigencia del certificado (fert)"
    if sorted(actuales) != sorted(esperados):
        if sorted(k for k, _ in actuales) != sorted(k for k, _ in esperados):
            return "campos del formulario agregados u omitidos"
        return "valores del formulario modificados"
    def decodificar(valor):
        return b64decode(valor.replace(b"\r", b"").replace(b"\n", b""), validate=True)
    try:
        cadena, firma = decodificar(token.encode("ascii")).split(b"#")
        cadena = decodificar(cadena)
        firma = decodificar(decodificar(firma))
        cer = x509.load_der_x509_certificate(certificado)
        serie = cer.serial_number.to_bytes((cer.serial_number.bit_length()+7)//8, "big")
        if cadena != desafio["n"].encode() + b"|" + rfc.encode() + b"|" + serie:
            return "desafío, RFC o serie del certificado"
        cer.public_key().verify(firma, cadena, padding.PKCS1v15(), hashes.SHA1())
    except InvalidSignature:
        return "firma criptográfica"
    except (ValueError, TypeError):
        return "codificación de la respuesta"
    return ""


_CONTROL_ACTIVO = (
    'input[id*="captcha" i]:not([type=hidden]):visible, input[name*="captcha" i]:not([type=hidden]):visible, '
    'iframe[src*="captcha" i], iframe[src*="turnstile" i], .g-recaptcha, .h-captcha, .cf-turnstile, '
    'img[src*="captcha" i]:visible, [data-sitekey]'
)


def iniciar(pagina, servicio, rfc, fiel, cancelar, es_sat, paso):
    """Una sola autenticación por sesión. El formulario se llena sin conexión."""
    if not origen_valido(pagina.url, servicio):
        raise AccesoFallido("No se reconoció la página de acceso del SAT.")
    pagina.wait_for_load_state("load", timeout=20000)
    paso(pagina, "Seleccionando acceso con e.firma")
    if cancelar.is_set():
        return
    pagina.locator("#buttonFiel").click(timeout=5000)
    pagina.locator("form#certform").wait_for(state="attached", timeout=18000)
    if not origen_valido(pagina.url, servicio):
        raise AccesoFallido("Cambió el origen de la pantalla de e.firma.")
    pagina.wait_for_load_state("load", timeout=25000)
    paso(pagina, "Formulario cargado. Validando el desafío…")
    desafio = pagina.evaluate("""() => {
        const f = document.querySelector('form#certform');
        const n = document.querySelector('#tokenuuid')?.value;
        if (!f || f.method !== 'post' || f.elements.guid?.value !== n) return null;
        if (document.querySelector('input#userCaptcha, input[name=jcaptcha]:not([type=hidden])'))
            return {manual:true};
        if (f.elements.token?.type !== "hidden" || f.querySelector('input[type=password],input[type=file]')) return null;
        const control = f.elements.namedItem("jcaptcha");
        const vacio = control instanceof HTMLInputElement && control.type === "hidden" &&
            control.value === "" && !control.required && !control.disabled;
        return {n, destino: f.action, oculto: vacio, campos: [...new FormData(f)].filter(([k]) => k !== 'token')};
    }""")
    if desafio and desafio.get("manual"):
        raise VerificacionManual(_ACCESO_ASISTIDO)
    if not desafio or not origen_valido(desafio["destino"], servicio):
        raise AccesoFallido("El SAT requiere revisión manual del acceso. Usa Acceso asistido.")
    # Conservar el campo original sin escribir, eliminar ni resolver verificaciones.
    desafio["vacio_csf"] = servicio in ("constancia", "buzon") and desafio.get("oculto") is True
    if (desafio["vacio_csf"] and pagina.locator(_CONTROL_ACTIVO).count()
            or _incluye_verificacion(desafio["campos"], desafio["vacio_csf"])):
        raise VerificacionManual(_ACCESO_ASISTIDO)
    if cancelar.is_set():
        return
    from conxml.sat.recursos_32d import recurso

    if not re.fullmatch(r"[a-zA-Z0-9+/]{48}", desafio["n"]) or not re.fullmatch(
            rb"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", b64decode(desafio["n"])):
        raise AccesoFallido("Desafío de sesión no reconocido.")
    contexto = pagina.context
    listo = enviado = rechazado = navegacion = False
    certificado = fiel.certificado

    def cambio_documento(frame):
        nonlocal navegacion
        if enviado and frame == pagina.main_frame and es_sat(frame.url):
            navegacion = True

    pagina.on("framenavigated", cambio_documento)

    def filtrar(ruta):
        nonlocal enviado, rechazado
        req = ruta.request
        if enviado:
            if not navegacion:
                return ruta.abort()
            if req.method == "POST" and origen_valido(req.url, servicio):
                return ruta.abort()
            if es_sat(req.url):
                return ruta.fallback()
            if servicio == "opinion":
                return recurso(ruta)
            return ruta.abort()
        if not listo or cancelar.is_set() or rechazado or not req.is_navigation_request():
            return ruta.abort()
        rechazado = ("ventana de envío" if req.frame != pagina.main_frame else
                     _motivo_rechazo(req, desafio, certificado, rfc))
        if rechazado:
            return ruta.abort()
        enviado = True
        return ruta.fallback()

    contexto.route("**/*", filtrar)
    contexto.set_offline(True)
    archivos = pagina.locator("input[type=file]")
    ids = archivos.evaluate_all("els=>els.map(e=>[e.id,e.name,e.accept].join(' ').toLowerCase())")
    for ext, datos in (("cer", fiel.certificado), ("key", fiel.llave)):
        indices = [i for i, nombre in enumerate(ids) if ext in nombre]
        if len(indices) != 1 or not origen_valido(pagina.url, servicio):
            raise AccesoFallido("No se reconocen los archivos del formulario SAT.")
        if cancelar.is_set():
            return
        archivos.nth(indices[0]).set_input_files(
            {"name": "efirma." + ext, "mimeType": "application/octet-stream", "buffer": datos}, timeout=5000)
        paso(pagina, f"Archivo .{ext} seleccionado sin conexión")
    pagina.wait_for_function(
        """rfc=>Array.from(document.querySelectorAll('input[type=text]')).some(e=>e.value===rfc)""",
        arg=rfc, timeout=6000)
    if cancelar.is_set():
        return
    if not origen_valido(pagina.url, servicio):
        raise AccesoFallido("Cambió el origen del acceso.")
    pagina.locator("input[type=password]:visible").fill(fiel.clave, timeout=5000)
    paso(pagina, "RFC comprobado. Preparando el envío único del formulario oficial")
    if cancelar.is_set():
        return
    # Cambiar la conectividad dentro de una ruta pausada bloquea Chromium.
    # El filtro sigue denegando todo salvo el POST verificado.
    if not contexto.conxml_sin_red:
        contexto.set_offline(False)
    if servicio in ("constancia", "buzon") and pagina.locator(_CONTROL_ACTIVO).count():
        raise AccesoFallido(_ACCESO_ASISTIDO)
    listo = True
    boton = pagina.locator("button:visible,a:visible").filter(has_text=re.compile(r"^\s*Enviar\s*$", re.I))
    boton.or_(pagina.locator('input[value="Enviar"]:visible')).click(timeout=6000, no_wait_after=True)
    for _ in range(100):
        if enviado or rechazado or cancelar.is_set():
            break
        pagina.wait_for_timeout(100)
    if not enviado and not cancelar.is_set():
        if rechazado == _MOTIVO_VERIFICACION:
            raise AccesoFallido(_ACCESO_ASISTIDO)
        motivo = rechazado or "tiempo de respuesta del formulario"
        raise AccesoFallido(f"Envío bloqueado. Revisión de {motivo}. Usa Acceso asistido.")
