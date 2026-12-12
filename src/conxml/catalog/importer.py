"""Importador de carpetas de XML al catálogo, multi-RFC."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from conxml.catalog.db import Catalogo
from conxml.cfdi import CFDIParseError, parse_comprobante, parse_pagos

TAM_LOTE_IMPORTACION = 250


@dataclass
class ResultadoImportacion:
    procesados: int = 0
    insertados: int = 0
    omitidos: int = 0
    errores: int = 0
    detalle_errores: list[str] = field(default_factory=list)
    asociados: int = 0
    uuids: list[str] = field(default_factory=list)
    cliente: str | None = None


def importar_carpeta(
    catalogo: Catalogo,
    carpeta: str | Path,
    cliente: str,
    limpiar_antes: bool = False,
) -> ResultadoImportacion:
    """Importa una sola carpeta de XMLs al catálogo."""
    return importar_carpetas(catalogo, [carpeta], cliente, limpiar_antes=limpiar_antes)


def importar_carpetas(
    catalogo: Catalogo,
    carpetas: list[str | Path] | str | Path,
    cliente: str,
    limpiar_antes: bool = False,
) -> ResultadoImportacion:
    """Recorre las carpetas (recursivo), parsa cada XML y lo guarda en el catálogo.

    Dedupe por UUID: un mismo comprobante ya existente se omite.
    Si limpiar_antes es True, vacía el catálogo antes de importar.
    """
    if limpiar_antes:
        catalogo.limpiar()

    if isinstance(carpetas, (str, Path)):
        lista_carpetas = [Path(carpetas)]
    else:
        lista_carpetas = [Path(p) for p in carpetas]

    resultado = ResultadoImportacion(cliente=cliente)
    archivos: set[Path] = set()
    for c in lista_carpetas:
        p_carpeta = Path(c)
        if p_carpeta.is_dir():
            archivos.update(p for p in p_carpeta.rglob("*") if p.suffix.lower() == ".xml" and p.is_file())
        elif p_carpeta.is_file() and p_carpeta.suffix.lower() == ".xml":
            # La bóveda puede entregar una selección exacta de archivos,
            # no solamente carpetas completas.
            archivos.add(p_carpeta)

    ordenados = sorted(archivos)
    for inicio in range(0, len(ordenados), TAM_LOTE_IMPORTACION):
        # El cierre del lote confirma todos sus XML. Si falla la confirmación,
        # se propaga el error y nunca se devuelve un resultado de éxito ficticio.
        with catalogo.lote_importacion():
            for archivo in ordenados[inicio:inicio + TAM_LOTE_IMPORTACION]:
                resultado.procesados += 1
                try:
                    comprobante = parse_comprobante(archivo)
                    if comprobante.uuid is None:
                        raise CFDIParseError(archivo, "sin timbre fiscal (UUID no encontrado)")
                    pagos = parse_pagos(comprobante)
                    estado = catalogo.insert_comprobante(cliente, comprobante, pagos)
                    resultado.uuids.append(comprobante.uuid)
                    if estado == "inserted":
                        resultado.insertados += 1
                    else:
                        resultado.omitidos += 1
                        if estado == "associated":
                            resultado.asociados += 1
                except CFDIParseError as exc:
                    resultado.errores += 1
                    resultado.detalle_errores.append(str(exc))
                    _registrar_error(catalogo, archivo, str(exc))
                except Exception as exc:  # noqa: BLE001 — aislar errores recuperables de cada XML
                    if not catalogo.conn.in_transaction:
                        raise  # SQLite anuló el lote completo: no continuar con éxito aparente.
                    mensaje = f"excepción inesperada: {exc!r}"
                    resultado.errores += 1
                    resultado.detalle_errores.append(f"{archivo}: {mensaje}")
                    _registrar_error(catalogo, archivo, mensaje)

    return resultado


def _registrar_error(catalogo: Catalogo, archivo: Path, mensaje: str) -> None:
    """Tolera errores de registro aislados y propaga la invalidación del lote."""
    try:
        catalogo.registrar_error(archivo, mensaje)
    except Exception:  # noqa: BLE001
        if not catalogo.conn.in_transaction:
            raise
