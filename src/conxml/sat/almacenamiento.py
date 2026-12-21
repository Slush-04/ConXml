"""Guardado local de paquetes SAT según las preferencias del usuario."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from conxml.boveda import clave_segura, copiar_xmls
from conxml.config import Config
from conxml.sat.descarga_masiva import guardar_paquete_zip


@dataclass
class ResultadoGuardado:
    copiados: int = 0
    errores: int = 0
    archivos: list[Path] = field(default_factory=list)
    zip_guardado: Path | None = None
    detalle_errores: list[str] = field(default_factory=list)


def guardar_paquete(
    contenido: bytes, config: Config, cliente: str, rfc: str,
    solicitud: str, paquete: str, *, modo: str,
) -> ResultadoGuardado:
    if modo not in {"zip", "organizado"}:
        raise ValueError("Modo de descarga desconocido")
    with tempfile.TemporaryDirectory(prefix="conxml-sat-") as temporal:
        guardar_paquete_zip(contenido, temporal)
        copia = copiar_xmls(temporal, config, cliente, rfc, deduplicar_uuid=True)
    if copia.errores:
        return ResultadoGuardado(copia.copiados, copia.errores, copia.archivos,
                                 detalle_errores=copia.detalle_errores)
    destino_zip = None
    if modo == "zip":
        carpeta = config.carpeta_zip_sat / clave_segura(cliente) / clave_segura(solicitud)
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / (clave_segura(paquete) + ".zip")
        fd, nombre = tempfile.mkstemp(prefix=".sat-", dir=carpeta)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(contenido)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(nombre, destino)
        finally:
            Path(nombre).unlink(missing_ok=True)
        destino_zip = destino
    return ResultadoGuardado(copia.copiados, copia.errores, copia.archivos, destino_zip)
