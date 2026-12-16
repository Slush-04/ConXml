"""Resguardo local de archivos e.firma por cliente; nunca almacena contraseñas."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from conxml.boveda import clave_segura, ruta_cliente
from conxml.config import Config


def carpeta_firma(config: Config, cliente: str) -> Path:
    return config.base / "clientes" / clave_segura(cliente) / "efirma"


def carpeta_boveda_firma(config: Config, cliente: str, *, crear=False) -> Path:
    """La firma permanece bajo datos locales incluso si los XML se guardan en red."""
    raiz = config.base / "boveda"
    if not cliente or raiz.is_symlink():
        raise ValueError("Selecciona un cliente con bóveda local.")
    destino = raiz / ruta_cliente(config, cliente).name
    carpeta = destino / "e.firma"
    marca = destino / ".conxml-cliente"
    if destino.is_symlink() or carpeta.is_symlink() or marca.is_symlink():
        raise ValueError("La carpeta de e.firma no admite enlaces simbólicos.")
    if crear:
        destino.mkdir(parents=True, exist_ok=True)
        if not marca.exists():
            with marca.open("x", encoding="utf-8") as archivo:
                archivo.write(cliente)
    if marca.read_text(encoding="utf-8") != cliente:
        raise ValueError("La bóveda no corresponde al cliente seleccionado.")
    if crear:
        carpeta.mkdir(mode=0o700, exist_ok=True)
        if os.name == "posix":
            carpeta.chmod(0o700)
    return carpeta


def _par_boveda(config, cliente):
    try:
        carpeta = carpeta_boveda_firma(config, cliente)
        archivos = [p for p in carpeta.iterdir()
                    if not p.name.startswith(".") and not p.is_symlink() and p.is_file()]
    except (ValueError, OSError):
        return None, None
    certificados = [p for p in archivos if p.suffix.lower() == ".cer"]
    llaves = [p for p in archivos if p.suffix.lower() == ".key"]
    return (certificados[0] if len(certificados) == 1 else None,
            llaves[0] if len(llaves) == 1 else None)


def certificado_guardado(config, cliente):
    cer = carpeta_firma(config, cliente) / "certificado.cer"
    if cer.is_file():
        return cer
    return _par_boveda(config, cliente)[0] or cer


def archivos_guardados(config: Config, cliente: str) -> tuple[Path, Path] | None:
    carpeta = carpeta_firma(config, cliente)
    cer, key = carpeta / "certificado.cer", carpeta / "llave_privada.key"
    if cer.is_file() and key.is_file():
        return cer, key
    cer, key = _par_boveda(config, cliente)
    return (cer, key) if cer and key else None


def guardar_archivos(config: Config, cliente: str, cer: str | Path, key: str | Path) -> tuple[Path, Path]:
    origen_cer, origen_key = Path(cer), Path(key)
    if origen_cer.suffix.lower() not in {".cer", ".crt"} or origen_key.suffix.lower() != ".key":
        raise ValueError("Selecciona un certificado .cer y una llave privada .key válidos.")
    if not origen_cer.is_file() or not origen_key.is_file():
        raise ValueError("No se encuentran los archivos de e.firma seleccionados.")

    carpeta = carpeta_firma(config, cliente)
    carpeta.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        carpeta.chmod(0o700)
    destinos = (carpeta / "certificado.cer", carpeta / "llave_privada.key")
    temporales: list[Path] = []
    try:
        for origen in (origen_cer, origen_key):
            descriptor, nombre = tempfile.mkstemp(prefix=".firma-", dir=carpeta)
            temporal = Path(nombre)
            temporales.append(temporal)
            try:
                with os.fdopen(descriptor, "wb") as salida, origen.open("rb") as entrada:
                    shutil.copyfileobj(entrada, salida)
                if os.name == "posix":
                    temporal.chmod(0o600)
            except Exception:
                temporal.unlink(missing_ok=True)
                raise
        for temporal, destino in zip(temporales, destinos):
            temporal.replace(destino)
        return destinos
    finally:
        for temporal in temporales:
            temporal.unlink(missing_ok=True)


def quitar_archivos(config: Config, cliente: str) -> None:
    carpeta = carpeta_firma(config, cliente)
    for nombre in ("certificado.cer", "llave_privada.key"):
        (carpeta / nombre).unlink(missing_ok=True)
