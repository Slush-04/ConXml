"""Archivo físico organizado de XML para cada cliente.

La bóveda es deliberadamente independiente del catálogo SQLite: guardar un XML
no lo activa en las tablas hasta que el usuario carga una selección desde la
pantalla de bóveda.
"""
from __future__ import annotations

import json
import sqlite3
import hashlib
from contextlib import closing, nullcontext
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from conxml.cfdi import CFDIParseError, parse_comprobante, parse_pagos
from conxml.config import Config
from conxml.directorios import clave_segura, nombre_carpeta
from conxml.pertenencia import PendienteRevision, direccion_comprobante, validar_comprobante

DIRECCIONES = ("Recibidos", "Emitidos")
CARPETA_MASIVO = "Masivo"
MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")


def etiqueta_mes(mes: str) -> str:
    """Presenta el mes sin cambiar el nombre numérico de las carpetas."""
    try:
        numero = int(mes)
        return f"{numero:02d}-{MESES[numero - 1]}" if 1 <= numero <= 12 else mes
    except (TypeError, ValueError):
        return mes


@dataclass
class ResultadoBoveda:
    archivos: list[Path] = field(default_factory=list)
    procesados: int = 0
    copiados: int = 0
    omitidos: int = 0
    errores: int = 0
    detalle_errores: list[str] = field(default_factory=list)


MESES_LARGOS = "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre".split()
CARPETAS = {"Emitidos": "Emitidas", "Recibidos": "Recibidas"}


def ruta_cliente(config: Config, cliente: str) -> Path:
    if config.db_path.is_file():
        with closing(sqlite3.connect(config.db_path)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='clientes'").fetchone():
                fila = db.execute("SELECT nombre,rfc FROM clientes WHERE clave=?", (cliente,)).fetchone()
                if fila and fila[1]:
                    return config.carpeta_boveda / nombre_carpeta(fila[0] or cliente, fila[1])
    return config.carpeta_boveda / clave_segura(cliente)


def inicializar_boveda(config: Config, cliente: str) -> Path:
    raiz = ruta_cliente(config, cliente)
    raiz.mkdir(parents=True, exist_ok=True)
    # La clave estable permite localizar archivos después de editar el nombre.
    marcador = raiz / ".conxml-cliente"
    if not marcador.exists():
        if (raiz / "e.firma").exists() or any(p.suffix.lower() in {".cer", ".key"} for p in raiz.iterdir()):
            raise PendienteRevision("carpeta con e.firma antigua sin marca de dueño")
        try:
            with marcador.open("x", encoding="utf-8") as archivo:
                archivo.write(cliente)
        except FileExistsError:
            pass
    if marcador.read_text(encoding="utf-8") != cliente:
        raise ValueError("Otra clave de cliente ya utiliza esta carpeta de Bóveda.")
    return raiz


def carpeta_mes(raiz, direccion, fecha):
    return raiz / str(fecha.year) / CARPETAS[direccion] / f"{fecha.month}. {MESES_LARGOS[fecha.month-1]}"


def rutas_masivo(config: Config, cliente: str) -> dict[str, Path]:
    """Ubica carpetas heredadas para migrar XML sin volver a crearlas."""
    raiz = config.carpeta_boveda / clave_segura(cliente)
    return {direccion: raiz / direccion / CARPETA_MASIVO for direccion in DIRECCIONES}


def procesar_masivo(config: Config, cliente: str, cliente_rfc: str = "",
                    *, cliente_actual=None) -> ResultadoBoveda:
    """Migra XML de carpetas Masivo heredadas, sin perder archivos distintos."""
    resultado = ResultadoBoveda()
    for carpeta in rutas_masivo(config, cliente).values():
        if not carpeta.is_dir():
            continue
        parcial = copiar_xmls(carpeta, config, cliente, cliente_rfc, _migrar=True,
                              cliente_actual=cliente_actual)
        resultado.procesados += parcial.procesados
        resultado.copiados += parcial.copiados
        resultado.omitidos += parcial.omitidos
        resultado.errores += parcial.errores
        resultado.detalle_errores.extend(parcial.detalle_errores)
        resultado.archivos.extend(parcial.archivos)
        if parcial.errores:
            continue
        for subcarpeta in sorted(carpeta.rglob("*"), key=lambda ruta: len(ruta.parts), reverse=True):
            if subcarpeta.is_dir() and not any(subcarpeta.iterdir()):
                subcarpeta.rmdir()
        if not any(carpeta.iterdir()):
            carpeta.rmdir()
    return resultado


def instrucciones_boveda_ocultas(config: Config) -> bool:
    """Indica si el usuario pidió no volver a mostrar las instrucciones."""
    try:
        datos = json.loads(config.preferencias_path.read_text(encoding="utf-8"))
        return bool(datos.get("ocultar_instrucciones_boveda", False))
    except (OSError, ValueError, AttributeError):
        return False


def ocultar_instrucciones_boveda(config: Config) -> None:
    """Guarda la preferencia de ocultar el aviso de Bóveda."""
    ruta = config.preferencias_path
    try:
        datos = {}
        if ruta.is_file():
            try:
                datos = json.loads(ruta.read_text(encoding="utf-8"))
            except ValueError:
                datos = {}
        ruta.parent.mkdir(parents=True, exist_ok=True)
        datos["ocultar_instrucciones_boveda"] = True
        ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        # La preferencia es opcional; nunca debe bloquear la importación.
        return


def validar_xml(config, cliente, rfc, comprobante, *, migrar=False, conexion=None):
    if not comprobante.uuid:
        raise PendienteRevision("sin UUID")
    if migrar:
        antigua = config.carpeta_boveda / clave_segura(cliente)
        marca = antigua / ".conxml-cliente"
        if antigua.is_symlink() or marca.is_symlink() or (
            marca.exists() and marca.read_text("utf-8") != cliente
        ):
            raise PendienteRevision("dueño de la carpeta antigua sin comprobar")
    if conexion is None and not config.db_path.is_file():
        return direccion_comprobante(comprobante.emisor_rfc, rfc, comprobante.receptor_rfc)
    with (nullcontext(conexion) if conexion is not None else closing(sqlite3.connect(config.db_path))) as db:
        if migrar:
            claves = [c for c, in db.execute("SELECT clave FROM clientes")
                      if clave_segura(c).casefold() == clave_segura(cliente).casefold()]
            if claves != [cliente]:
                raise PendienteRevision("carpeta antigua compartida")
        return validar_comprobante(db, cliente, comprobante, rfc or "")


def copiar_xmls(
    origen: str | Path,
    config: Config,
    cliente: str,
    cliente_rfc: str = "",
    *, _migrar=False, cliente_actual=None, deduplicar_uuid=False,
) -> ResultadoBoveda:
    """Copia recursivamente XML válidos en ``Nombre_RFC/año/dirección/mes``."""
    origen = Path(origen)
    resultado = ResultadoBoveda()
    if not origen.is_dir():
        resultado.errores = 1
        resultado.detalle_errores.append(f"No existe la carpeta: {origen}")
        return resultado

    archivos = sorted(p for p in origen.rglob("*") if p.is_file() and p.suffix.lower() == ".xml")
    db = config.db_path
    with (closing(sqlite3.connect(db)) if db.is_file() else nullcontext()) as conexion:
        return copiar_seleccion(archivos, config, cliente, cliente_rfc, conexion,
                                migrar=_migrar, cliente_actual=cliente_actual, deduplicar_uuid=deduplicar_uuid)


def _indice_uuid(carpeta):
    indice = {}
    for ruta in carpeta.iterdir():
        if ruta.suffix.lower() != ".xml" or ruta.is_symlink() or not ruta.is_file():
            continue
        try:
            uuid = parse_comprobante(ruta).uuid
        except CFDIParseError:
            continue
        if uuid:
            indice[uuid.upper()] = ruta
    return indice


def copiar_seleccion(archivos, config, cliente, cliente_rfc, conexion, *, migrar=False,
                     cliente_actual=None, deduplicar_uuid=False):
    resultado = ResultadoBoveda()
    raiz = None
    indices = {}
    incluidos = set()

    def verificar(comprobante):
        if cliente_actual and cliente_actual() != cliente:
            raise PendienteRevision("cambió el cliente seleccionado")
        return validar_xml(config, cliente, cliente_rfc, comprobante, migrar=migrar, conexion=conexion)

    for archivo in archivos:
        resultado.procesados += 1
        try:
            if archivo.is_symlink() or (migrar and any(p.is_symlink() for p in archivo.parents)):
                raise PendienteRevision("enlace simbólico")
            contenido = archivo.read_bytes()
            comprobante = parse_comprobante(archivo, contenido=contenido)
            direccion = verificar(comprobante)
            if raiz is None:
                raiz = inicializar_boveda(config, cliente)
            destino = carpeta_mes(raiz, direccion, comprobante.fecha)
            destino.mkdir(parents=True, exist_ok=True)
            salida = destino / archivo.name
            if salida.exists() and salida.read_bytes() != contenido:
                salida = destino / f"{hashlib.sha256(contenido).hexdigest()}.xml"
            verificar(comprobante)
            marca = raiz / ".conxml-cliente"
            if marca.is_symlink() or marca.read_text("utf-8") != cliente:
                raise PendienteRevision("cambió el dueño de la Bóveda")
            if deduplicar_uuid:
                if destino not in indices:
                    indices[destino] = _indice_uuid(destino)
                uuid = comprobante.uuid.upper()
                previo = indices[destino].get(uuid)
                if previo is not None:
                    if previo.is_symlink():
                        raise PendienteRevision("enlace simbólico")
                    anterior = parse_comprobante(previo)
                    if (anterior.uuid.upper() != uuid or verificar(anterior) != direccion
                            or anterior.emisor_rfc != comprobante.emisor_rfc
                            or anterior.receptor_rfc != comprobante.receptor_rfc
                            or anterior.total != comprobante.total
                            or anterior.xml_sha256 != comprobante.xml_sha256):
                        raise PendienteRevision("datos incompatibles para el mismo UUID")
                    resultado.omitidos += 1
                    if previo not in incluidos:
                        resultado.archivos.append(previo)
                        incluidos.add(previo)
                    continue
            if salida.exists():
                if salida.is_symlink() or salida.read_bytes() != contenido:
                    raise PendienteRevision("conflicto de archivos")
                resultado.omitidos += 1
            else:
                with salida.open("xb") as stream:
                    stream.write(contenido)
                resultado.copiados += 1
            resultado.archivos.append(salida)
            if deduplicar_uuid:
                indices[destino][uuid] = salida
                incluidos.add(salida)
            if migrar and archivo.read_bytes() == contenido and salida.read_bytes() == contenido:
                verificar(comprobante)
                archivo.unlink()
        except Exception as exc:  # noqa: BLE001 - un XML inválido no detiene el lote
            resultado.errores += 1
            resultado.detalle_errores.append(f"{archivo}: {exc}")
    return resultado


FiltroMes = str | frozenset[str]


def _incluye_mes(filtro: FiltroMes, numero: str) -> bool:
    if isinstance(filtro, str):
        return filtro in ("Todos", numero)
    return numero in filtro


def seleccionar_xmls(
    config: Config,
    cliente: str,
    direccion: str = "Todos",
    anio: str = "Todos",
    mes: FiltroMes = "Todos",
    por_fecha_pago: bool = False,
) -> list[Path]:
    archivos = []
    for origen, year, month, carpeta in carpetas_cliente(config, cliente):
        if direccion not in ("Todos", origen):
            continue
        if not por_fecha_pago and (anio not in ("Todos", year) or not _incluye_mes(mes, month)):
            continue
        archivos.extend(p for p in carpeta.iterdir() if p.suffix.lower() == ".xml" and p.is_file())
    return filtrar_xmls_por_pago(archivos, anio, mes) if por_fecha_pago else sorted(archivos)


def carpetas_cliente(config, cliente):
    # Leer también la estructura anterior sin mover los originales del catálogo.
    raiz = ruta_cliente(config, cliente)
    anterior = config.carpeta_boveda / clave_segura(cliente)
    raices = {raiz}
    for marca in config.carpeta_boveda.glob("*/.conxml-cliente"):
        if marca.parent != raiz and marca.is_file() and marca.read_text(encoding="utf-8") == cliente:
            raices.add(marca.parent)
    for direccion, carpeta in CARPETAS.items():
        bases = [(ruta, True) for ruta in raices] + [(anterior / direccion, False)]
        for base, nueva in bases:
            for year in base.glob("[0-9][0-9][0-9][0-9]"):
                grupo = year / carpeta if nueva else year
                if not grupo.is_dir():
                    continue
                yield direccion, year.name, "", grupo
                for item in grupo.iterdir():
                    numero = item.name.split(". ", 1)[0]
                    if item.is_dir() and re.fullmatch(r"[0-9]{1,2}", numero) and 1 <= int(numero) <= 12:
                        yield direccion, year.name, numero.zfill(2), item


def fechas_de_pago(archivo: Path) -> list[datetime]:
    """Lee FechaPago sin confundirla con emisión ni timbrado del REP."""
    try:
        comprobante = parse_comprobante(archivo)
        if comprobante.tipo_comprobante == "P":
            return [p.fecha for p in parse_pagos(comprobante) if p.fecha.year > 1]
    except (OSError, CFDIParseError, ValueError):
        pass
    return []


def filtrar_xmls_por_pago(archivos: list[Path], anio: str = "Todos", mes: FiltroMes = "Todos") -> list[Path]:
    return sorted(archivo for archivo in archivos if any(
        (anio == "Todos" or f"{fecha.year:04d}" == anio)
        and _incluye_mes(mes, f"{fecha.month:02d}")
        for fecha in fechas_de_pago(archivo)
    ))


def periodos_disponibles(config: Config, cliente: str, por_fecha_pago: bool = False) -> tuple[list[str], list[str]]:
    periodos = list(carpetas_cliente(config, cliente))
    if por_fecha_pago:
        fechas = [f for archivo in seleccionar_xmls(config, cliente) for f in fechas_de_pago(archivo)]
        return sorted({str(f.year) for f in fechas}, reverse=True), sorted({f"{f.month:02d}" for f in fechas})
    return sorted({y for _, y, _, _ in periodos}, reverse=True), sorted({m for _, _, m, _ in periodos if m})
