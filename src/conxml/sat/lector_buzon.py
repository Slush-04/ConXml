"""Piloto sin navegación ni persistencia. Solo etiquetas visibles del marco de notificaciones."""
import re
from urllib.parse import urlsplit

from conxml.pertenencia import validar_rfc


def pendientes_notificaciones(url_marco: str, etiquetas: list[str], rfc: str) -> int:
    """Recibe textos individuales visibles del mismo marco, sin filas de documentos."""
    url = urlsplit(url_marco)
    if (url.scheme, url.netloc, url.path) != (
        "https", "agr.siat.sat.gob.mx", "/PTSC/notificacionElectronica/faces/Pages/principalNotificaciones.jsf"
    ):
        raise ValueError("Marco de notificaciones desconocido.")
    textos = [" ".join(t.split()) for t in etiquetas]
    destinatarios = [t for t in textos if t.casefold().startswith("destinatario")]
    if destinatarios != [f"Destinatario: {validar_rfc(rfc)}"]:
        raise ValueError("Destinatario ausente, ambiguo o distinto al cliente.")
    contadores = [t for t in textos if t.casefold().startswith("pendientes")]
    if textos.count("Notificaciones:") != 1 or len(contadores) != 1:
        raise ValueError("Listado incompleto o ambiguo.")
    contador = re.fullmatch(r"Pendientes *\(([0-9]{1,6})\)", contadores[0])
    if not contador or textos.index(contadores[0]) < textos.index("Notificaciones:"):
        raise ValueError("Contador de notificaciones sin verificar.")
    return int(contador[1])


def sin_leer(etiquetas, rfc):
    """Solo acepta un contador explícito con su destinatario."""
    textos = [" ".join(t.split()) for t in etiquetas]
    if [t for t in textos if t.casefold().startswith("destinatario")] != [f"Destinatario: {validar_rfc(rfc)}"]:
        raise ValueError("No se comprobó el destinatario de los comunicados.")
    patron = r"(?:Mensajes |Comunicados )?(?:no leídos|sin leer) *\(([0-9]{1,6})\)"
    valores = [m[1] for t in textos if (m := re.fullmatch(patron, t, re.I))]
    if len(valores) != 1 or len(textos) != 2:
        raise ValueError("No se encontró un contador inequívoco de comunicados sin leer.")
    return int(valores[0])


def listado_sin_leer(marcas):
    """Vista sin RFC propio. El llamador valida previamente la continuidad del titular."""
    if [s.casefold() for s in marcas] == [
        "mensajes no leídos", "no existe información", "mensajes leídos"
    ]:
        return 0
    raise ValueError("No se confirmó una bandeja vacía. Revisa los comunicados manualmente sin abrir mensajes.")
