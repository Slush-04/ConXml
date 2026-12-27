"""Detección local en descripciones de soporte. No consulta el catálogo ni registra valores."""
import re
import unicodedata


OCULTO = '[oculto]'

# Una contraseña o un nombre pueden tener espacios. Respetar las comillas de
# JSON y, en texto libre, conservar la explicación que sigue a la puntuación.
_VALOR = r'''(?:"(?:\\.|[^"\\])*+"?|'(?:\\.|[^'\\])*+'?|.+?(?=[,;.]\s|\Z))'''
_ASIGNACION = r'''["']?\s*(?:[:=]|\bes\b)\s*''' + _VALOR

# Las etiquetas sustituyen el dato entero, sin conservar iniciales ni terminaciones.
# Un XML o una clave pegados a medias pueden contener información en el resto del texto.
_REGLAS = (
    ('PEM', r'-----BEGIN [A-Z0-9 ]+-----(?:.*?-----END [A-Z0-9 ]+-----|.*\Z)'),
    ('XML', r'<\?xml\b.*\Z|<(?P<tag>[a-z_][\w.:-]*)\b(?=[\s/>]|\Z)'
            r'(?:[^<>]*?/>|.*?</(?P=tag)\s*>|.*\Z)'),
    ('cadena fiscal', r'\|\|[^|]+\|.*?(?:\|\||\Z)'),
    ('enlace', r'''https?://[^\s<>"']+(?<![.,;])'''),
    ('ruta', r'''(?:\b[a-z]:[\\/]|\\\\|file:///|~/|%USERPROFILE%[\\/]|/(?:Users|home|var|tmp)/)'''
             r'''[^<>"\r\n]*?(?:\.(?:xml|pdf|zip|cxbackup|xlsx?|cer|key|db|log|txt|csv)\b|(?=["<>\r\n]|\Z))'''),
    ('credencial', r'''["']?\b(?:(?:pass(?:word|phrase)?|contrase[ñn]a|clave|llave)(?: privada)?'''
                   r'(?: (?:de(?: la|l| mi)? )?(?:e\.?firma|fiel|sat|acceso))?|ciec|'
                   r'(?:access_|refresh_|device_)?token|secret|authorization|api[ _-]?key|'
                   r'license_key|activation_code|c[oó]digo de (?:activaci[oó]n|licencia))' + _ASIGNACION),
    ('credencial', r'''\b(?:contrase[ñn]a|password|token|ciec)\s+(?=\S*\d)\S+(?<![.,;])'''),
    # Códigos de activación de ConXml, JWT y bloques largos de firma o certificado.
    ('credencial', r'''\bBearer\s+[^\s"'<>]+(?<![.,;])|(?<![\w-])[a-z0-9_-]{43}(?![\w-])'''
                   r'|\beyJ[\w-]+\.[\w-]+\.[\w-]+'),
    ('bloque codificado', r'(?<![a-z0-9+/_=-])(?=[a-z0-9+/_=-]*[0-9+/=_-])'
                         r'(?=[a-z0-9+/_=-]*[a-z])[a-z0-9+/_=-]{64,}'),
    ('dato fiscal', r'''["']?\b(?:Sello(?:CFD|SAT)?|(?:No)?Certificado(?:SAT)?|'''
                    r'Nombre(?:Emisor|Receptor)?|Raz[oó]n social|CuentaOrdenante|CuentaBeneficiario)'
                    + _ASIGNACION),
    ('correo', r'[\w.%+-]+@[\w.-]+\.[a-z]{2,}'),
    ('UUID', r'(?<![a-f0-9])[a-f0-9]{8}(?:-?[a-f0-9]{4}){3}-?[a-f0-9]{12}(?![a-f0-9])'),
    ('CURP', r'(?<![a-z0-9])[a-zñ]{4}\d{6}[hmx][a-zñ]{5}[a-z0-9]\d(?![a-z0-9])'),
    ('RFC', r'(?<![a-zñ0-9])[a-zñ&]{3,4}[ -]?\d{6}[ -]?[a-z0-9]{3}(?![a-z0-9])'),
    ('cuenta', r'(?<!\d)(?:\d[ -]?){14,18}\d(?!\d)'),
    ('certificado', r'(?<!\d)\d{20}(?!\d)'),
    ('teléfono', r'(?<!\d)(?:\+?52[ .-]?)?(?:\(?\d{2}\)?(?:[ .-]\d{2}){4}|'
                 r'(?:\(?\d{2}\)?[ .-]?\d{4}|\(?\d{3}\)?[ .-]?\d{3})[ .-]?\d{2}[ .-]?\d{2})(?!\d)'),
)
_PATRONES = tuple((nombre, re.compile(patron, re.IGNORECASE | re.DOTALL))
                  for nombre, patron in _REGLAS)
MARCADOR = re.compile(r'\[(?:oculto|' + '|'.join(nombre for nombre, _ in _REGLAS) + r')\]')


def ocultar_datos(texto: str) -> str:
    """Devuelve la única versión que se puede revisar, reintentar y transmitir."""
    texto = unicodedata.normalize('NFC', texto)
    texto = ' '.join(re.sub(r'[\x00-\x08\x0e-\x1b\x7f\u00ad\u200b\u200e\u200f\ufeff]', '', texto).split())
    # Buscar sobre el original y unir coincidencias solapadas. Reemplazar primero
    # el RFC de un correo, por ejemplo, dejaría visible el dominio del cliente.
    hallazgos = [(m.start(), m.end(), nombre) for nombre, patron in _PATRONES
                 for m in patron.finditer(texto)]
    partes = []
    fin = 0
    for inicio, hasta, nombre in sorted(hallazgos, key=lambda h: (h[0], -h[1])):
        if inicio >= fin:
            partes.extend((texto[fin:inicio], f'[{nombre}]'))
        fin = max(fin, hasta)
    partes.append(texto[fin:])
    return ''.join(partes)
