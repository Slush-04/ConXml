"""Contrato de firmas Ed25519 de artefactos de actualización (sin secretos)."""
from __future__ import annotations

import base64
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

REPOSITORY = 'Slush-04/ConXml'
MAX_ARTIFACT = 600 * 1024 * 1024
MAX_SIGNATURE = 8192
DOMAIN = b'ConXml update artifact v1\x00'
FIELDS = frozenset(('schema', 'repository', 'version', 'name', 'kind', 'size', 'sha256', 'key_id'))


class SignatureError(ValueError):
    pass


def encode64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def decode64(value: str, length: int) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise SignatureError('Codificación de firma inválida.')
    try:
        raw = base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
    except ValueError:
        raise SignatureError('Codificación de firma inválida.') from None
    if len(raw) != length or encode64(raw) != value:
        raise SignatureError('Longitud de firma inválida.')
    return raw


def key_id(public: bytes) -> str:
    return 'ed25519-' + hashlib.sha256(public).hexdigest()[:24]


def validate_metadata(data: dict) -> None:
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise SignatureError('Campos de firma inválidos.')
    if type(data['schema']) is not int or data['schema'] != 1 or data['repository'] != REPOSITORY:
        raise SignatureError('Formato u origen de firma inválidos.')
    version = data['version']
    if not isinstance(version, str) or not re.fullmatch(r'(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})', version):
        raise SignatureError('Versión de firma inválida.')
    names = {'zip': f'ConXml-{version}-windows-x64.zip',
             'installer': f'ConXml-Setup-{version}-windows-x64.exe'}
    if not isinstance(data['kind'], str) or data['kind'] not in names or data['name'] != names[data['kind']]:
        raise SignatureError('Nombre o tipo de artefacto inválido.')
    if type(data['size']) is not int or not 0 < data['size'] <= MAX_ARTIFACT:
        raise SignatureError('Tamaño de artefacto inválido.')
    if not isinstance(data['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', data['sha256']):
        raise SignatureError('SHA-256 de firma inválido.')
    if not isinstance(data['key_id'], str) or not re.fullmatch(r'ed25519-[0-9a-f]{24}', data['key_id']):
        raise SignatureError('Identificador de clave inválido.')


def signing_bytes(metadata: dict) -> bytes:
    validate_metadata(metadata)
    return DOMAIN + json.dumps(metadata, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise SignatureError('La firma contiene campos duplicados.')
        result[name] = value
    return result


def verify_signature(raw: bytes, trusted_keys: dict[str, bytes], *, expected: dict | None = None) -> dict:
    """Verifica la firma y, si se indica, cada dato anunciado del artefacto."""
    try:
        if not isinstance(raw, bytes) or len(raw) > MAX_SIGNATURE:
            raise SignatureError('Firma ausente o demasiado grande.')
        document = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(document, dict) or set(document) != FIELDS | {'signature'}:
            raise SignatureError('Documento de firma inválido.')
        signature = decode64(document.pop('signature'), 64)
        message = signing_bytes(document)
        public = trusted_keys.get(document['key_id'])
        if not isinstance(public, bytes) or len(public) != 32 or key_id(public) != document['key_id']:
            raise SignatureError('La clave de publicación no es de confianza.')
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
        if expected is not None and any(document.get(k) != v for k, v in expected.items()):
            raise SignatureError('La firma no corresponde a la versión o archivo anunciado.')
        return document
    except (InvalidSignature, ValueError, TypeError, KeyError, RecursionError) as exc:
        if isinstance(exc, SignatureError):
            raise
        raise SignatureError('La firma de la actualización no es válida.') from None
