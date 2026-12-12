"""Firma local de releases; la clave privada nunca se entrega a GitHub Actions."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from conxml.update_signatures import (
    MAX_ARTIFACT, MAX_SIGNATURE, REPOSITORY, SignatureError, _unique_object,
    decode64, encode64, key_id, signing_bytes, verify_signature,
)
from conxml.update_trust import TRUSTED_UPDATE_KEYS

SERVICE = 'ConXml-Update-Signing-v1'
ACCOUNT = 'release-ed25519'


def native_vault():
    # No aceptar backends alternativos que guarden secretos en texto plano.
    if sys.platform == 'darwin':
        from keyring.backends.macOS import Keyring
    elif sys.platform == 'win32':
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        from keyring.backends.SecretService import Keyring
    return Keyring()


def load_key(vault):
    stored = vault.get_password(SERVICE, ACCOUNT)
    if not stored:
        raise ValueError('No hay clave local de publicación. Ejecuta keygen en el equipo de firma.')
    return Ed25519PrivateKey.from_private_bytes(decode64(stored, 32))


def initialize(vault, public_path):
    stored = vault.get_password(SERVICE, ACCOUNT)
    key = Ed25519PrivateKey.from_private_bytes(decode64(stored, 32)) if stored else Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes_raw()
    identifier = key_id(public)
    keys = dict(TRUSTED_UPDATE_KEYS)
    if keys and identifier not in keys:
        raise ValueError('Este repositorio ya confía en otra clave. Restaura su copia cifrada; no se cambiará automáticamente.')
    if not stored:
        vault.set_password(SERVICE, ACCOUNT, encode64(key.private_bytes_raw()))
        if load_key(vault).public_key().public_bytes_raw() != public:
            raise ValueError('El llavero no conservó correctamente la clave. No se configuró la publicación.')
    keys[identifier] = public
    public_path.write_text(
        '"""Claves públicas de actualización. La clave privada permanece en el llavero del editor."""\n\n'
        f'TRUSTED_UPDATE_KEYS = {keys!r}\n', encoding='utf-8')
    return identifier


def artifact_metadata(path: Path, version: str, kind: str, identifier: str):
    digest, size = hashlib.sha256(), 0
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
            size += len(block)
            if size > MAX_ARTIFACT:
                raise ValueError('El artefacto excede el tamaño permitido.')
    metadata = dict(schema=1, repository=REPOSITORY, version=version, kind=kind,
                    name=path.name, size=size, sha256=digest.hexdigest(), key_id=identifier)
    signing_bytes(metadata)
    return metadata


def artifact_paths(directory: Path, version: str):
    # Validar versión antes de usarla en rutas.
    import re
    if not re.fullmatch(r'(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})', version):
        raise ValueError('La versión debe ser X.Y.Z estable.')
    return [('zip', directory / f'ConXml-{version}-windows-x64.zip'),
            ('installer', directory / 'installer' / f'ConXml-Setup-{version}-windows-x64.exe')]


def sign_artifacts(directory: Path, version: str, key, trusted_keys):
    identifier = key_id(key.public_key().public_bytes_raw())
    if trusted_keys.get(identifier) != key.public_key().public_bytes_raw():
        raise ValueError('La clave del llavero no coincide con la clave pública del programa.')
    documents = []
    for kind, path in artifact_paths(directory, version):
        metadata = artifact_metadata(path, version, kind, identifier)
        document = {**metadata, 'signature': encode64(key.sign(signing_bytes(metadata)))}
        verify_signature(json.dumps(document).encode(), trusted_keys)
        documents.append(document)
    return documents


def verify_artifacts(directory: Path, version: str, raw: bytes, trusted_keys):
    if len(raw) > 2 * MAX_SIGNATURE:
        raise ValueError('El conjunto de firmas es demasiado grande.')
    documents = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(documents, list) or len(documents) != 2:
        raise ValueError('Se requieren las firmas del ZIP y del instalador.')
    verified = [verify_signature(json.dumps(doc).encode(), trusted_keys) for doc in documents]
    if {d['kind'] for d in verified} != {'zip', 'installer'}:
        raise ValueError('Faltan firmas o hay artefactos duplicados.')
    outputs = []
    for kind, path in artifact_paths(directory, version):
        index = next(i for i, doc in enumerate(verified) if doc['kind'] == kind)
        expected = artifact_metadata(path, version, kind, verified[index]['key_id'])
        if verified[index] != expected:
            raise SignatureError('La firma no corresponde a los artefactos de esta compilación.')
        outputs.append((Path(str(path) + '.sig.json'), json.dumps(documents[index], sort_keys=True).encode()))
    return outputs


def external_backup(path: Path):
    resolved = path.expanduser().resolve()
    if resolved.is_relative_to(ROOT):
        raise ValueError('Guarda la copia privada fuera del repositorio.')
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('keygen', help='Crear o recuperar la clave del llavero y configurar la clave pública.')
    sign = commands.add_parser('sign', help='Firmar localmente los dos artefactos revisados.')
    sign.add_argument('directory', type=Path)
    sign.add_argument('--version', required=True)
    sign.add_argument('--output', type=Path)
    verify = commands.add_parser('verify', help='Verificar firmas y escribir sidecars; no necesita la clave privada.')
    verify.add_argument('directory', type=Path)
    verify.add_argument('--version', required=True)
    verify.add_argument('--signatures-file', type=Path, required=True)
    for name in ('backup-key', 'restore-key'):
        command = commands.add_parser(name, help='Copia cifrada de la clave privada fuera del repositorio.')
        command.add_argument('path', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'keygen':
            identifier = initialize(native_vault(), ROOT / 'src/conxml/update_trust.py')
            print(f'Clave privada en el llavero del sistema; clave pública configurada: {identifier}')
        elif args.command == 'sign':
            documents = sign_artifacts(args.directory, args.version, load_key(native_vault()), TRUSTED_UPDATE_KEYS)
            output = args.output or args.directory / 'update-signatures.json'
            output.write_text(json.dumps(documents, indent=2) + '\n', encoding='utf-8')
            print(f'Firmas públicas listas: {output.resolve()}')
        elif args.command == 'verify':
            with args.signatures_file.open('rb') as stream:
                raw = stream.read(2 * MAX_SIGNATURE + 1)
            outputs = verify_artifacts(args.directory, args.version, raw, TRUSTED_UPDATE_KEYS)
            for path, payload in outputs:
                path.write_bytes(payload)
            print('ZIP e instalador: firmas Ed25519 y archivos verificados.')
        elif args.command == 'backup-key':
            path = external_backup(args.path)
            password = getpass.getpass('Contraseña para cifrar la copia (mínimo 12 caracteres): ')
            if len(password) < 12 or password != getpass.getpass('Repite la contraseña: '):
                raise ValueError('Contraseñas diferentes o demasiado cortas.')
            payload = load_key(native_vault()).private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(password.encode()))
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(payload)
            print(f'Copia cifrada creada: {path}')
        else:
            path = external_backup(args.path)
            with path.open('rb') as stream:
                payload = stream.read(16385)
            if len(payload) > 16384:
                raise ValueError('Copia de clave demasiado grande.')
            key = serialization.load_pem_private_key(payload, getpass.getpass('Contraseña de la copia: ').encode())
            if not isinstance(key, Ed25519PrivateKey) or TRUSTED_UPDATE_KEYS.get(key_id(key.public_key().public_bytes_raw())) != key.public_key().public_bytes_raw():
                raise ValueError('La copia no corresponde a la clave pública del programa.')
            vault = native_vault()
            existing = vault.get_password(SERVICE, ACCOUNT)
            if existing and decode64(existing, 32) != key.private_bytes_raw():
                raise ValueError('El llavero ya contiene otra clave; no se sobrescribirá.')
            vault.set_password(SERVICE, ACCOUNT, encode64(key.private_bytes_raw()))
            print('Clave restaurada en el llavero del sistema.')
        return 0
    except Exception:
        # Los backends de credenciales pueden incluir datos privados en sus errores.
        print('No se completó la operación de firma. Revisa el llavero, la clave pública, la versión y los archivos; no se publicaron cambios.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
