"""Resguardo local por clave interna inmutable, independiente del nombre y RFC."""
from __future__ import annotations

import os
import re
import sqlite3
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from conxml.boveda import clave_segura, ruta_cliente
from conxml.directorios import carpeta_cliente, identificador, nombre_carpeta
from conxml.pertenencia import PendienteRevision, validar_rfc

_LOCK = RLock()
_MARCA = ".conxml-cliente"
_NOMBRES = ("certificado.cer", "llave_privada.key")


class ErrorFirmaAlta(ValueError):
    """El alta puede continuar si el usuario decide omitir los adjuntos."""


def _segura(base, ruta):
    if not ruta.is_relative_to(base) or ".." in ruta.parts or base.is_symlink():
        raise PendienteRevision("ruta de e.firma fuera del directorio local")
    actual = base
    for parte in ruta.relative_to(base).parts:
        actual /= parte
        if actual.is_symlink() or getattr(actual, "is_junction", lambda: False)():
            raise PendienteRevision("enlace en la ruta de e.firma")
    if ruta.resolve() != ruta or (ruta.is_file() and ruta.stat().st_nlink != 1):
        raise PendienteRevision("ruta de e.firma no segura")
    return ruta


def _raiz(config, cliente, crear=False):
    if not cliente or not cliente.strip():
        raise PendienteRevision("falta la clave interna")
    base = config.base
    raiz = _segura(base, base / "e.firma" / identificador(cliente))
    marca = _segura(base, raiz / _MARCA)
    if crear and not raiz.exists():
        raiz.mkdir(mode=0o700, parents=True)
        with marca.open("x", encoding="utf-8") as salida:
            salida.write(cliente)
    if raiz.exists() and (not marca.is_file() or marca.read_text("utf-8") != cliente):
        raise PendienteRevision("no se comprobó el dueño de la carpeta de e.firma")
    return raiz


def carpeta_boveda_firma(config, cliente, *, crear=False):
    raiz = _raiz(config, cliente, crear)
    carpeta = _segura(raiz, raiz / "entrada")
    marca = _segura(raiz, carpeta / _MARCA)
    if crear and not carpeta.exists():
        carpeta.mkdir(mode=0o700)
        with marca.open("x", encoding="utf-8") as salida:
            salida.write(cliente)
    if carpeta.exists() and (not marca.is_file() or marca.read_text("utf-8") != cliente):
        raise PendienteRevision("entrada de e.firma sin dueño comprobado")
    return carpeta


def carpeta_firmas(config, cliente):
    """Entrada accesible desde Clientes. El par administrado conserva su ID estable."""
    return _segura(config.base, carpeta_cliente(config, cliente) / "Firmas")


def carpeta_firma(config, cliente):
    raiz = _raiz(config, cliente)
    activo = _segura(raiz, raiz / "actual")
    if not activo.exists():
        entrada = carpeta_boveda_firma(config, cliente)
        if config.db_path.is_file():
            visible = carpeta_firmas(config, cliente)
            if any(p.suffix.lower() in {".cer", ".crt", ".key"} for p in visible.iterdir()):
                if entrada.is_dir() and any(p.suffix.lower() in {".cer", ".crt", ".key"} for p in entrada.iterdir()):
                    raise PendienteRevision("hay dos carpetas de entrada con firmas")
                return visible
        return entrada
    version = activo.read_text("ascii")
    if not re.fullmatch("[0-9a-f]{32}", version):
        raise PendienteRevision("versión de e.firma inválida")
    carpeta = _segura(raiz, raiz / version)
    if _segura(raiz, carpeta / _MARCA).read_text("utf-8") != cliente:
        raise PendienteRevision("versión de otro cliente")
    return carpeta


def _par(carpeta):
    if not carpeta.is_dir():
        return None, None
    archivos = [_segura(carpeta, p) for p in carpeta.iterdir()
                if p.suffix.lower() in {".cer", ".crt", ".key"}]
    cer = [p for p in archivos if p.suffix.lower() != ".key"]
    key = [p for p in archivos if p.suffix.lower() == ".key"]
    if len(cer) != 1 or len(key) > 1 or not all(p.is_file() for p in archivos):
        return None, None
    return cer[0], key[0] if key else None


def certificado_guardado(config, cliente):
    try:
        with _LOCK:
            return _par(carpeta_firma(config, cliente))[0]
    except (ValueError, OSError):
        return None


def archivos_guardados(config, cliente):
    try:
        with _LOCK:
            cer, key = _par(carpeta_firma(config, cliente))
            return (cer, key) if cer and key else None
    except (ValueError, OSError):
        return None


def validar_origenes(config, cliente, cer, key):
    origenes = Path(cer).absolute(), Path(key).absolute()
    if origenes[0].suffix.lower() not in {".cer", ".crt"} or origenes[1].suffix.lower() != ".key":
        raise ValueError("Selecciona un certificado .cer y una llave privada .key.")
    _raiz(config, cliente)
    for ruta in origenes:
        _segura(Path(ruta.anchor), ruta)
        if not ruta.is_file():
            raise ValueError("No se encuentra el archivo de e.firma.")
        if ruta.is_relative_to(config.base / "e.firma"):
            if ruta.parent != carpeta_firma(config, cliente) and ruta.parent != carpeta_boveda_firma(config, cliente):
                raise PendienteRevision("origen de otro cliente")
        elif any(ruta.is_relative_to(config.base / d) for d in ("clientes", "boveda")):
            if ruta.parent != carpeta_firmas(config, cliente):
                raise PendienteRevision("origen de otro cliente o carpeta antigua")
    return origenes


def _publicar(config, cliente, origenes):
    raiz = _raiz(config, cliente, True)
    anterior = carpeta_firma(config, cliente)
    _par(anterior)
    version = raiz / uuid4().hex
    version.mkdir(mode=0o700)
    destinos = tuple(version / nombre for nombre in _NOMBRES)
    temporal = version / "puntero"
    try:
        (version / _MARCA).write_text(cliente, encoding="utf-8")
        for origen, destino in zip(origenes, destinos):
            with os.fdopen(os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as salida:
                salida.write(origen.read_bytes())
                salida.flush()
                os.fsync(salida.fileno())
        temporal.write_text(version.name, encoding="ascii")
        if carpeta_firma(config, cliente) != anterior:
            raise PendienteRevision("cambió la versión de e.firma")
        os.replace(temporal, raiz / "actual")
    except BaseException:
        for ruta in (*destinos, temporal, version / _MARCA):
            ruta.unlink(missing_ok=True)
        version.rmdir()
        raise
    if anterior.name not in {"entrada", "Firmas"}:
        _retirar(anterior, cliente)
    return destinos


def _retirar(carpeta, cliente):
    if _segura(carpeta, carpeta / _MARCA).read_text("utf-8") != cliente:
        raise PendienteRevision("no se pudo comprobar el dueño para retirar el par")
    for nombre in (*_NOMBRES, _MARCA):
        _segura(carpeta, carpeta / nombre).unlink(missing_ok=True)
    if not any(carpeta.iterdir()):
        carpeta.rmdir()


def guardar_archivos(config, cliente, cer, key):
    with _LOCK:
        return _publicar(config, cliente, validar_origenes(config, cliente, cer, key))


def _leer_adjuntos(base, archivos, rfc):
    """El alta solo lee el certificado público. La llave se copia sin abrirla."""
    from cryptography import x509
    from conxml.sat.descarga_masiva import ErrorDescargaSAT, _rfc_certificado

    datos = {}
    for archivo in archivos:
        ruta = Path(archivo).absolute()
        tipo = ruta.suffix.lower()
        if tipo not in (".cer", ".key") or tipo in datos:
            raise ErrorFirmaAlta("Elige un solo certificado .cer y una sola llave .key.")
        try:
            _segura(Path(ruta.anchor), ruta)
            if any(ruta.is_relative_to(base / d) for d in ("clientes", "boveda", "e.firma")):
                raise ErrorFirmaAlta("Selecciona los originales fuera de las carpetas de otros clientes.")
            if not ruta.is_file() or not ruta.stat().st_size:
                raise ErrorFirmaAlta(f"El archivo {tipo} no existe o está vacío.")
            datos[tipo] = ruta.read_bytes()
        except (OSError, PendienteRevision) as exc:
            raise ErrorFirmaAlta(f"No se pudo leer el archivo {tipo}. Revisa su ubicación.") from exc
    if ".cer" not in datos or ".key" not in datos:
        raise ErrorFirmaAlta("Falta la llave .key." if ".cer" in datos else "Falta el certificado .cer.")

    contenido = datos[".cer"]
    try:
        certificado = (x509.load_pem_x509_certificate(contenido) if contenido.startswith(b"-----BEGIN")
                       else x509.load_der_x509_certificate(contenido))
        titular = _rfc_certificado(certificado)
    except (ValueError, ErrorDescargaSAT) as exc:
        raise ErrorFirmaAlta("No se pudo identificar el RFC del certificado .cer.") from exc
    if titular != rfc:
        raise ErrorFirmaAlta("El certificado corresponde a otro RFC.")
    ahora = datetime.now(timezone.utc)
    if not certificado.not_valid_before_utc <= ahora <= certificado.not_valid_after_utc:
        raise ErrorFirmaAlta("El certificado está vencido o aún no entra en vigor.")
    return contenido, datos[".key"]


def crear_cliente_con_firma(catalogo, clave, nombre, rfc, archivos):
    """Crea el cliente y deja el par en Firmas, pendiente de verificar la llave."""
    base = catalogo.ruta.parent.resolve()
    rfc = validar_rfc(rfc)
    datos = _leer_adjuntos(base, archivos, rfc)
    with _LOCK, ExitStack() as deshacer:
        with catalogo.lote_importacion():
            # crear_cliente comprueba el dueño de Firmas dentro de la transacción.
            clave = catalogo.crear_cliente(clave, nombre, rfc)
            try:
                carpeta = _segura(base, base / "clientes" / nombre_carpeta(nombre, rfc) / "Firmas")
                interna = _segura(base, base / "e.firma" / identificador(clave))
                if (interna / "actual").exists() or any(
                    p.suffix.lower() in {".cer", ".crt", ".key"}
                    for d in (carpeta, _segura(base, interna / "entrada")) if d.is_dir()
                    for p in d.iterdir()
                ):
                    raise ErrorFirmaAlta("Ya hay archivos de e.firma para este cliente. Revisa su carpeta.")
                for nombre_archivo, contenido in zip(_NOMBRES, datos):
                    destino = carpeta / nombre_archivo
                    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    deshacer.callback(destino.unlink, missing_ok=True)
                    with os.fdopen(fd, "wb") as salida:
                        salida.write(contenido)
                        salida.flush()
                        os.fsync(salida.fileno())
            except (OSError, PendienteRevision) as exc:
                raise ErrorFirmaAlta("No se pudo copiar la e.firma. Revisa la carpeta Firmas.") from exc
        # Solo conservar las dos copias cuando SQLite haya confirmado el alta.
        deshacer.pop_all()
    return clave


def quitar_archivos(config, cliente):
    with _LOCK:
        carpeta = carpeta_firma(config, cliente)
        if carpeta.name in {"entrada", "Firmas"}:
            return
        _par(carpeta)
        (carpeta.parent / "actual").unlink()
        _retirar(carpeta, cliente)


def _antiguas(config, cliente):
    base = config.base
    local = base / "clientes" / clave_segura(cliente) / "efirma"
    boveda = base / "boveda" / ruta_cliente(config, cliente).name
    return (_segura(base, local), _segura(base, boveda / "e.firma"), _segura(base, boveda))


def revision_firma(config, cliente):
    """Sólo inspecciona rutas. Nunca importa ni modifica archivos antiguos."""
    try:
        carpeta = carpeta_firma(config, cliente)
        if carpeta.is_dir() and any(p.suffix.lower() in {".cer", ".crt", ".key"} for p in carpeta.iterdir()):
            if not all(_par(carpeta)):
                raise PendienteRevision("par de e.firma incompleto o ambiguo")
            return None
        local, anterior, raiz = _antiguas(config, cliente)
        if local.exists() or anterior.exists() or (raiz.is_dir() and any(
                p.suffix.lower() in {".cer", ".crt", ".key"} for p in raiz.iterdir())):
            raise PendienteRevision("e.firma antigua sin migrar, se conservan los originales")
    except (ValueError, OSError) as exc:
        return str(exc)
    return None


def _par_anterior(config, cliente):
    if not config.db_path.is_file():
        raise PendienteRevision("falta catálogo")
    with closing(sqlite3.connect(config.db_path)) as db:
        claves = [c for c, in db.execute("SELECT clave FROM clientes")
                  if clave_segura(c).casefold() == clave_segura(cliente).casefold()]
    if claves != [cliente]:
        raise PendienteRevision("clave antigua no única")
    base = config.base
    local, anterior, raiz = _antiguas(config, cliente)
    pares = []
    for carpeta in (local, anterior, raiz):
        if not carpeta.is_dir():
            continue
        if carpeta == raiz and not any(
            p.suffix.lower() in {".cer", ".crt", ".key"} for p in raiz.iterdir()
        ):
            continue
        marca = _segura(base, (raiz if carpeta == raiz else carpeta.parent) / _MARCA)
        if not marca.is_file() or marca.read_text("utf-8") != cliente:
            raise PendienteRevision("dueño antiguo sin comprobar")
        pares.append(_par(carpeta))
    if len(pares) != 1 or not all(pares[0]):
        raise PendienteRevision("par antiguo ausente o ambiguo")
    if carpeta_firma(config, cliente).exists():
        raise PendienteRevision("ya existe destino")
    return pares[0]


def archivos_para_buzon(config, cliente):
    """Acceso puntual de solo lectura. No migra ni reemplaza la e.firma."""
    with _LOCK:
        actual = carpeta_firma(config, cliente)
        if actual.exists():
            par = _par(actual)
            if not all(par):
                raise PendienteRevision("e.firma incompleta o ambigua")
            return par
        return _par_anterior(config, cliente)


def migrar_firma(config, cliente):
    """Copia explícita, nunca automática. Devuelve el estado para revisión."""
    with _LOCK:
        try:
            par = _par_anterior(config, cliente)
            _publicar(config, cliente, par)
            return "Migrada, originales conservados"
        except (ValueError, OSError, sqlite3.Error) as exc:
            return f"e.firma de {cliente} pendiente de revisión. {exc}"
