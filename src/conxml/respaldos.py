"""Respaldos autocontenidos de catálogo, XML, configuración y sesión.

La base se copia con SQLite Backup (incluye WAL). Cada archivo tiene hash;
restaurar valida todo antes de sustituir datos y conserva una copia previa.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from conxml.cifrado_respaldo import abrir_zip, cifrar, modo_respaldo

MARCA = '__CONXML_BASE__/'
EXCLUIDOS = {'respaldos', 'cache', '__pycache__'}
MAX_MANIFEST = 4 * 1024 * 1024


@dataclass
class ResultadoRespaldo:
    ruta: Path
    archivos: int
    faltantes: list[str]


def _hash(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open('rb') as stream:
        for bloque in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(bloque)
    return h.hexdigest()


def _permitido(rel: Path) -> bool:
    return not any(p.casefold() in {'e.firma', 'firmas'} or p in EXCLUIDOS or (p.startswith('.') and p != '.conxml-cliente') for p in rel.parts) and rel.suffix.lower() not in {'.cer', '.key', '.pem', '.pfx', '.p12'} and not rel.name.endswith(('-wal', '-shm', '-journal'))


def crear_respaldo(base: Path, destino: Path, *, clave: str) -> ResultadoRespaldo:
    """Copia portátil. La contraseña nunca se guarda en el perfil."""
    return _proteger(base, destino, clave, False)


def _proteger(base, destino, clave, automatico):
    if destino.suffix.lower() != '.cxbackup' or destino.is_symlink():
        raise ValueError('Elige un archivo .cxbackup para el respaldo cifrado.')
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='conxml-privado-') as tmp:
        resultado = _crear_zip(base, Path(tmp) / 'datos.zip')
        fd, nombre = tempfile.mkstemp(prefix='.respaldo-', dir=destino.parent)
        os.close(fd)
        try:
            cifrar(resultado.ruta, Path(nombre), clave, automatico)
            os.replace(nombre, destino)
        finally:
            Path(nombre).unlink(missing_ok=True)
    return ResultadoRespaldo(destino, resultado.archivos, resultado.faltantes)


def _crear_zip(base: Path, destino: Path) -> ResultadoRespaldo:
    base = base.resolve()
    destino.parent.mkdir(parents=True, exist_ok=True)
    faltantes = []
    with tempfile.TemporaryDirectory(prefix='conxml-respaldo-') as temporal:
        stage = Path(temporal)
        db = base / 'catalogo.db'
        if db.is_symlink() or not db.is_file():
            raise ValueError('No existe un catálogo para respaldar.')
        with closing(sqlite3.connect(f'{db.as_uri()}?mode=ro', uri=True)) as origen, closing(sqlite3.connect(stage / 'catalogo.db')) as copia:
            origen.backup(copia)
            rutas = copia.execute('SELECT uuid, ruta FROM comprobantes').fetchall()
            for uuid, valor in rutas:
                archivo = Path(valor)
                if archivo.suffix.lower() != '.xml' or archivo.is_symlink() or not archivo.is_file():
                    faltantes.append(str(archivo))
                    continue
                archivo = archivo.resolve()
                if archivo.suffix.lower() != '.xml':
                    faltantes.append(str(archivo))
                    continue
                try:
                    rel = archivo.relative_to(base)
                    if not _permitido(rel):
                        faltantes.append(str(archivo))
                        continue
                except ValueError:
                    rel = Path('documentos') / f'{_hash(archivo)}.xml'
                objetivo = stage / rel
                objetivo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(archivo, objetivo)
                copia.execute('UPDATE comprobantes SET ruta=? WHERE uuid=?', (MARCA + rel.as_posix(), uuid))
            copia.commit()
        # Solo metadatos de la aplicación. Los XML ya se copiaron desde SQLite.
        candidatos = [base / 'preferencias.json', base / '.conxml-cliente']
        candidatos.extend(base.glob('configuraciones/columnas_*.json'))
        candidatos.extend(base.glob('boveda/*/.conxml-cliente'))
        for archivo in candidatos:
            if archivo.is_file() and archivo.resolve() == archivo:
                objetivo = stage / archivo.relative_to(base)
                objetivo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(archivo, objetivo)
        archivos = {p.relative_to(stage).as_posix(): _hash(p) for p in stage.rglob('*') if p.is_file()}
        manifest = {'formato': 'conxml-respaldo', 'version': 1, 'creado_en': datetime.now().isoformat(), 'archivos': archivos, 'xml_faltantes': faltantes}
        (stage / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        if (stage / 'manifest.json').stat().st_size > MAX_MANIFEST:
            raise ValueError('El manifiesto supera el límite de restauración.')
        fd, temp_zip = tempfile.mkstemp(prefix='.respaldo-', suffix='.zip', dir=destino.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(temp_zip, 'w', zipfile.ZIP_DEFLATED) as z:
                for p in stage.rglob('*'):
                    if p.is_file():
                        z.write(p, p.relative_to(stage).as_posix())
            os.replace(temp_zip, destino)
        finally:
            Path(temp_zip).unlink(missing_ok=True)
    return ResultadoRespaldo(destino, len(archivos), faltantes)


def restaurar_respaldo(archivo: Path, base: Path, *, clave: str | None = None) -> Path:
    """Sustituye el expediente local; devuelve la carpeta de recuperación previa."""
    base = base.resolve()
    base.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.conxml-restaurar-', dir=base.parent))
    previa = base.with_name(base.name + f'_antes_restaurar_{datetime.now():%Y%m%d_%H%M%S_%f}')
    try:
        with abrir_zip(archivo, clave) as contenido, zipfile.ZipFile(contenido) as z:
            nombres = z.namelist()
            if len(nombres) != len(set(nombres)) or 'manifest.json' not in nombres:
                raise ValueError('Respaldo inválido: manifiesto ausente o archivos duplicados.')
            for info in z.infolist():
                path = PurePosixPath(info.filename)
                if (path.is_absolute() or not path.parts or any(p in {'', '.', '..'} for p in path.parts)
                        or '\\' in info.filename or ':' in info.filename or info.is_dir()
                        or (info.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ValueError('El respaldo contiene una ruta no permitida.')
            if z.getinfo('manifest.json').file_size > MAX_MANIFEST:
                raise ValueError('El manifiesto del respaldo es demasiado grande.')
            if sum(i.file_size for i in z.infolist()) > max(shutil.disk_usage(stage).free // 2, 0):
                raise ValueError('No hay suficiente espacio para restaurar con seguridad.')
            with z.open('manifest.json') as stream:
                raw_manifest = stream.read(MAX_MANIFEST + 1)
            if len(raw_manifest) > MAX_MANIFEST:
                raise ValueError('El manifiesto del respaldo es demasiado grande.')
            manifest = json.loads(raw_manifest)
            if not isinstance(manifest, dict):
                raise ValueError('Manifiesto de respaldo inválido.')
            if manifest.get('formato') != 'conxml-respaldo' or manifest.get('version') != 1:
                raise ValueError('Formato de respaldo incompatible.')
            archivos = manifest.get('archivos', {})
            if (not isinstance(archivos, dict) or set(nombres) != set(archivos) | {'manifest.json'}
                    or 'catalogo.db' not in archivos or any(
                        not isinstance(v, str) or len(v) != 64 or any(c not in '0123456789abcdef' for c in v)
                        for v in archivos.values())):
                raise ValueError('El contenido no coincide con el manifiesto.')
            for nombre, esperado in archivos.items():
                destino = stage / nombre
                destino.parent.mkdir(parents=True, exist_ok=True)
                with z.open(nombre) as stream, destino.open('wb') as salida:
                    shutil.copyfileobj(stream, salida)
                if _hash(destino) != esperado:
                    raise ValueError(f'Archivo dañado: {nombre}')
        with closing(sqlite3.connect(stage / 'catalogo.db')) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('El catálogo del respaldo está dañado.')
            for uuid, ruta in db.execute('SELECT uuid, ruta FROM comprobantes').fetchall():
                if ruta.startswith(MARCA):
                    rel = ruta[len(MARCA):]
                    if rel not in archivos or not (stage / rel).is_file():
                        raise ValueError('El catálogo referencia un archivo ausente.')
                    db.execute('UPDATE comprobantes SET ruta=? WHERE uuid=?', (str(base / rel), uuid))
            db.commit()
            db.execute('PRAGMA journal_mode=DELETE')
        # No se modifica el expediente actual hasta haber validado todo.
        if base.exists():
            os.replace(base, previa)
        try:
            os.replace(stage, base)
        except Exception:
            if previa.exists():
                os.replace(previa, base)
            raise
        return previa
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def respaldo_automatico(base: Path, conservar: int = 10) -> ResultadoRespaldo:
    if conservar < 1:
        raise ValueError('Conserva al menos una copia.')
    carpeta = base / 'respaldos'
    destino = carpeta / f'auto_{datetime.now():%Y%m%d_%H%M%S_%f}.cxbackup'
    resultado = _proteger(base, destino, None, True)
    anteriores = []
    for ruta in carpeta.glob('auto_????????_??????_??????.cxbackup'):
        if ruta == destino or ruta.is_symlink() or not ruta.is_file():
            continue
        try:
            if modo_respaldo(ruta) == b'A':
                anteriores.append(ruta)
        except (OSError, ValueError):
            continue
    for viejo in sorted(anteriores, reverse=True)[conservar - 1:]:
        viejo.unlink()
    return resultado


@dataclass(frozen=True)
class ConversionZip:
    original: Path
    cifrado: Path
    huella: str


def _verificar_conversion(copia: ConversionZip, clave: str) -> None:
    if copia.cifrado.is_symlink() or modo_respaldo(copia.cifrado) != b'P':
        raise ValueError('La copia debe estar cifrada con contraseña.')
    with abrir_zip(copia.cifrado, clave) as plano:
        if hashlib.file_digest(plano, 'sha256').hexdigest() != copia.huella:
            raise ValueError('El contenido recuperado no coincide con el ZIP original.')


def proteger_zip(original: Path, *, clave: str) -> ConversionZip:
    """Conserva todos los bytes históricos sin mezclar el catálogo en uso."""
    if original.suffix.lower() != '.zip' or original.is_symlink() or not original.is_file():
        raise ValueError('Elige un ZIP original de ConXml.')
    destino = original.with_suffix('.cxbackup')
    if destino.exists() or destino.is_symlink():
        raise FileExistsError('Ya existe una copia con ese nombre.')
    huella = _hash(original)
    with tempfile.TemporaryDirectory(dir=original.parent, prefix='.conxml-proteger-') as tmp:
        ruta = Path(tmp) / 'verificar.cxbackup'
        cifrar(original, ruta, clave, False)
        _verificar_conversion(ConversionZip(original, ruta, huella), clave)
        # Se ensaya la restauración en un expediente desechable antes de publicar.
        # Los datos temporales en claro no se extraen en el medio de origen.
        with tempfile.TemporaryDirectory(prefix='conxml-ensayo-') as local:
            restaurar_respaldo(ruta, Path(local) / 'ensayo', clave=clave)
        if original.is_symlink() or _hash(original) != huella:
            raise ValueError('El ZIP cambió durante la conversión.')
        # Crear en exclusiva incluso si apareció un archivo durante el ensayo.
        if os.name == 'nt':
            os.rename(ruta, destino)  # Windows rechaza un destino existente.
        else:
            os.link(ruta, destino)
    return ConversionZip(original, destino, huella)


def retirar_zip(copia: ConversionZip, *, clave: str) -> None:
    """Solo tras confirmación explícita y una segunda comprobación independiente."""
    origen = copia.original
    if (origen.suffix.lower() != '.zip' or copia.cifrado != origen.with_suffix('.cxbackup')
            or origen.is_symlink() or not origen.is_file()):
        raise ValueError('No se pudo identificar el ZIP original.')
    _verificar_conversion(copia, clave)
    if origen.is_symlink() or _hash(origen) != copia.huella:
        raise ValueError('El ZIP original cambió. Se conservó el archivo.')
    origen.unlink()
