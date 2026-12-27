"""Contenedor de respaldo autenticado. Los ZIP anteriores solo se leen desde la interfaz."""
import os
import tempfile
from contextlib import contextmanager

import keyring
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b'ConXmlBackup\x01'
SERVICIO = 'ConXml-Respaldos-v1'
BLOQUE = 1024 * 1024


def _local(crear):
    try:
        valor = keyring.get_password(SERVICIO, 'automaticos')
        if valor is None and crear:
            valor = os.urandom(32).hex()
            keyring.set_password(SERVICIO, 'automaticos', valor)
            if keyring.get_password(SERVICIO, 'automaticos') != valor:
                raise ValueError()
        key = bytes.fromhex(valor)
        if len(key) != 32:
            raise ValueError()
        return key
    except Exception:
        raise ValueError('No se accedió a la clave de respaldos automáticos. Usa el perfil original y desbloquea el almacén de credenciales.') from None


def _clave(modo, salt, clave, crear):
    if modo == b'A':
        return _local(crear)
    if modo != b'P' or not clave or len(clave.strip()) < 12:
        raise ValueError('El respaldo requiere una contraseña de al menos 12 caracteres.')
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(clave.encode('utf-8'))


def cifrar(origen, destino, clave, automatico):
    modo = b'A' if automatico else b'P'
    salt, nonce = os.urandom(16), os.urandom(12)
    cabecera = MAGIC + modo + salt + nonce
    key = _clave(modo, salt, clave, True)
    ctx = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    ctx.authenticate_additional_data(cabecera)
    with origen.open('rb') as src, destino.open('wb') as out:
        out.write(cabecera)
        for chunk in iter(lambda: src.read(BLOQUE), b''):
            out.write(ctx.update(chunk))
        out.write(ctx.finalize())
        out.write(ctx.tag)


def modo_respaldo(ruta):
    with ruta.open('rb') as src:
        if src.read(len(MAGIC)) == MAGIC:
            modo = src.read(1)
            if modo in (b'A', b'P'):
                return modo
        elif ruta.suffix.lower() == '.zip':
            return b'Z'
    raise ValueError('Formato de respaldo no reconocido.')


@contextmanager
def abrir_zip(ruta, clave):
    modo = modo_respaldo(ruta)
    if modo == b'Z':
        yield ruta
        return
    with ruta.open('rb') as src, tempfile.TemporaryFile() as salida:
        cabecera = src.read(len(MAGIC) + 29)
        pendientes = os.fstat(src.fileno()).st_size - len(cabecera) - 16
        if pendientes <= 0 or len(cabecera) != len(MAGIC) + 29:
            raise ValueError('Respaldo incompleto.')
        key = _clave(modo, cabecera[-28:-12], clave, False)
        ctx = Cipher(algorithms.AES(key), modes.GCM(cabecera[-12:])).decryptor()
        ctx.authenticate_additional_data(cabecera)
        while pendientes:
            bloque = src.read(min(BLOQUE, pendientes))
            if not bloque:
                raise ValueError('Respaldo incompleto.')
            salida.write(ctx.update(bloque))
            pendientes -= len(bloque)
        try:
            salida.write(ctx.finalize_with_tag(src.read(16)))
        except (InvalidTag, ValueError):
            raise ValueError('Contraseña incorrecta o respaldo dañado.') from None
        salida.seek(0)
        yield salida
