"""Repositorio SQLite del catálogo de CFDI."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from conxml.cfdi.models import Comprobante
from conxml.cfdi.pagos import Pago
from conxml.directorios import preparar_cliente
from conxml.pertenencia import PendienteRevision, validar_comprobante, validar_rfc

SCHEMA = """
CREATE TABLE IF NOT EXISTS comprobantes (
    uuid TEXT PRIMARY KEY,
    cliente TEXT NOT NULL,
    ruta TEXT NOT NULL,
    version TEXT NOT NULL,
    serie TEXT,
    folio TEXT,
    fecha TEXT NOT NULL,
    tipo_comprobante TEXT NOT NULL,
    moneda TEXT NOT NULL,
    tipo_cambio TEXT,
    subtotal TEXT,
    descuento TEXT,
    iva TEXT,
    total TEXT,
    emisor_rfc TEXT,
    emisor_nombre TEXT,
    receptor_rfc TEXT,
    receptor_nombre TEXT,
    uso_cfdi TEXT,
    metodo_pago TEXT,
    forma_pago TEXT,
    tipo_relacion TEXT,
    relaciones TEXT,
    lugar_expedicion TEXT,
    regimen_fiscal_receptor TEXT,
    domicilio_fiscal_receptor TEXT,
    no_certificado_sat TEXT,
    no_certificado_emisor TEXT,
    conceptos TEXT,
    complementos TEXT,
    emisor_regimen_fiscal TEXT,
    fecha_timbrado TEXT,
    traslados_json TEXT,
    retenciones_json TEXT,
    estatus TEXT,
    estatus_fecha TEXT,
    es_cancelable TEXT,
    estatus_cancelacion TEXT,
    xml_sha256 TEXT,
    grupos_relacion_json TEXT
);

CREATE TABLE IF NOT EXISTS comprobantes_clientes (
    uuid TEXT NOT NULL,
    cliente TEXT NOT NULL,
    PRIMARY KEY (uuid, cliente)
);
CREATE INDEX IF NOT EXISTS idx_comprobantes_clientes_cliente ON comprobantes_clientes(cliente);

CREATE TABLE IF NOT EXISTS seleccion_boveda (
    cliente TEXT NOT NULL,
    uuid TEXT NOT NULL,
    PRIMARY KEY (cliente, uuid)
);

CREATE TABLE IF NOT EXISTS seleccion_boveda_periodo_pago (
    cliente TEXT PRIMARY KEY,
    anio TEXT NOT NULL,
    mes TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clientes (
    clave TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    rfc TEXT NOT NULL DEFAULT '',
    activo INTEGER NOT NULL DEFAULT 1,
    creado_en TEXT NOT NULL,
    actualizado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pagos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    comprobante_uuid TEXT NOT NULL,
    fecha_pago TEXT NOT NULL,
    forma_pago TEXT,
    moneda TEXT,
    monto TEXT,
    tipo_cambio TEXT,
    num_operacion TEXT,
    rfc_emisor_cta_ord TEXT,
    cta_ordenante TEXT,
    cta_beneficiario TEXT
);

CREATE TABLE IF NOT EXISTS doctos_relacionados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pago_id INTEGER NOT NULL,
    uuid_doc TEXT NOT NULL,
    moneda TEXT,
    num_parcialidad INTEGER,
    imp_saldo_ant TEXT,
    imp_pagado TEXT,
    imp_saldo_insoluto TEXT,
    serie TEXT,
    folio TEXT
);

CREATE INDEX IF NOT EXISTS idx_comprobantes_fecha_uuid ON comprobantes(fecha, uuid);
CREATE INDEX IF NOT EXISTS idx_pagos_comprobante ON pagos(comprobante_uuid);
CREATE INDEX IF NOT EXISTS idx_doctos_pago_parcialidad ON doctos_relacionados(pago_id, num_parcialidad);
CREATE INDEX IF NOT EXISTS idx_doctos_uuid_pago ON doctos_relacionados(uuid_doc, pago_id);

CREATE TABLE IF NOT EXISTS errores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ruta TEXT NOT NULL,
    mensaje TEXT NOT NULL,
    fecha TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS solicitudes_descarga (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente TEXT NOT NULL,
    rfc TEXT NOT NULL,
    direccion TEXT NOT NULL,
    fecha_inicial TEXT NOT NULL,
    fecha_final TEXT NOT NULL,
    tipo_comprobante TEXT NOT NULL DEFAULT '',
    id_sat TEXT NOT NULL UNIQUE,
    cod_estatus TEXT NOT NULL DEFAULT '',
    estado INTEGER,
    mensaje TEXT NOT NULL DEFAULT '',
    numero_cfdis INTEGER NOT NULL DEFAULT 0,
    paquetes_json TEXT NOT NULL DEFAULT '[]',
    paquetes_recuperados_json TEXT NOT NULL DEFAULT '[]',
    recuperado INTEGER NOT NULL DEFAULT 0,
    creada_en TEXT NOT NULL,
    actualizada_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sat_periodos_rep (
    id_sat TEXT PRIMARY KEY,
    clase TEXT NOT NULL,
    desde TEXT NOT NULL,
    hasta TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sat_ejecuciones_periodicas (
    cliente TEXT NOT NULL,
    tarea TEXT NOT NULL,
    instante TEXT NOT NULL,
    estado TEXT NOT NULL,
    mensaje TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cliente, tarea, instante)
);
CREATE TABLE IF NOT EXISTS sat_solicitudes_periodicas (
    id_sat TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS sat_divisiones (
    cliente TEXT NOT NULL, rfc TEXT NOT NULL, direccion TEXT NOT NULL,
    tipo TEXT NOT NULL, inicio TEXT NOT NULL, fin TEXT NOT NULL,
    origen TEXT NOT NULL, folio TEXT UNIQUE,
    PRIMARY KEY(cliente,rfc,direccion,tipo,inicio,fin)
);

CREATE TABLE IF NOT EXISTS cotejo_sat (
    cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT, origen TEXT,
    fecha TEXT, completo INTEGER, datos TEXT,
    PRIMARY KEY(cliente,rfc,periodo,direccion)
);
CREATE TABLE IF NOT EXISTS cotejo_recuperado (
    cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT, uuid TEXT,
    PRIMARY KEY(cliente,rfc,periodo,direccion,uuid)
);
CREATE TABLE IF NOT EXISTS cotejo_validacion (
    cliente TEXT, rfc TEXT, uuid TEXT, estado TEXT, fecha TEXT,
    PRIMARY KEY(cliente,rfc,uuid)
);
CREATE TABLE IF NOT EXISTS cotejo_resultado (
    cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT, uuid TEXT, estado TEXT, tipo TEXT,
    PRIMARY KEY(cliente,rfc,periodo,direccion,uuid)
);
CREATE TABLE IF NOT EXISTS cotejo_historial (
    id INTEGER PRIMARY KEY, cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT,
    fecha TEXT, origen TEXT, total INTEGER, locales INTEGER, faltantes INTEGER,
    diferencias INTEGER, cancelados INTEGER, recuperados INTEGER, cierre TEXT
);
CREATE INDEX IF NOT EXISTS idx_cotejo_historial ON cotejo_historial(cliente,rfc,periodo,direccion,id);
CREATE TABLE IF NOT EXISTS cotejo_rechazo (
    cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT, tipo TEXT,
    solicitud TEXT, estado TEXT, fecha TEXT, filtro TEXT,
    PRIMARY KEY(cliente,rfc,periodo,direccion,filtro)
);
CREATE TABLE IF NOT EXISTS cotejo_finalizado (
    cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT, tipo TEXT,
    solicitud TEXT, fecha TEXT, cantidad INTEGER,
    PRIMARY KEY(cliente,rfc,solicitud,tipo,periodo,direccion)
);
CREATE TABLE IF NOT EXISTS cotejo_pedido (
    cliente TEXT, rfc TEXT, periodo TEXT, direccion TEXT, tipo TEXT,
    solicitud TEXT, estado TEXT, objetivos TEXT, fecha TEXT,
    PRIMARY KEY(cliente,rfc,periodo,direccion,tipo)
);
CREATE TABLE IF NOT EXISTS catalogo_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    identidad TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0
);
"""

_VERSION_ESQUEMA = 2
_TABLAS_REVISION = (
    'comprobantes', 'comprobantes_clientes', 'seleccion_boveda',
    'seleccion_boveda_periodo_pago', 'clientes', 'pagos',
    'doctos_relacionados', 'solicitudes_descarga',
)
_OBJETOS_ESQUEMA = {
    (tipo.lower(), nombre) for tipo, nombre in
    re.findall(r'CREATE (TABLE|INDEX) IF NOT EXISTS (\w+)', SCHEMA)
} | {('trigger', f'conxml_revision_{tabla}_{accion.lower()}')
     for tabla in _TABLAS_REVISION for accion in ('INSERT', 'UPDATE', 'DELETE')}

_COLUMNAS = (
    "uuid, cliente, ruta, version, serie, folio, fecha, tipo_comprobante, moneda, "
    "tipo_cambio, subtotal, descuento, iva, total, emisor_rfc, emisor_nombre, receptor_rfc, "
    "receptor_nombre, uso_cfdi, metodo_pago, forma_pago, tipo_relacion, relaciones, "
    "lugar_expedicion, "
    "regimen_fiscal_receptor, domicilio_fiscal_receptor, no_certificado_sat, "
    "no_certificado_emisor, conceptos, complementos, emisor_regimen_fiscal, fecha_timbrado, "
    "traslados_json, retenciones_json, estatus, estatus_fecha, es_cancelable, "
    "estatus_cancelacion"
)
_INSERT_COMPROBANTE = (
    f"INSERT OR IGNORE INTO comprobantes ({_COLUMNAS}, xml_sha256, grupos_relacion_json) VALUES ("
    + ', '.join('?' for _ in _COLUMNAS.split(', ')) + ', ?, ?)'
)

_NUEVAS_COLUMNAS = [
    ("cliente", "TEXT NOT NULL DEFAULT ''"),
    ("iva", "TEXT"),
    ("relaciones", "TEXT"),
    ("lugar_expedicion", "TEXT"),
    ("regimen_fiscal_receptor", "TEXT"),
    ("domicilio_fiscal_receptor", "TEXT"),
    ("no_certificado_sat", "TEXT"),
    ("no_certificado_emisor", "TEXT"),
    ("conceptos", "TEXT"),
    ("complementos", "TEXT"),
    ("emisor_regimen_fiscal", "TEXT"),
    ("fecha_timbrado", "TEXT"),
    ("traslados_json", "TEXT"),
    ("retenciones_json", "TEXT"),
    ("es_cancelable", "TEXT"),
    ("estatus_cancelacion", "TEXT"),
    ("xml_sha256", "TEXT"),
    ("grupos_relacion_json", "TEXT"),
]


def _dec(valor: Decimal | None) -> str | None:
    return str(valor) if valor is not None else None


def _identidad_archivo(ruta: Path):
    try:
        stat = ruta.stat()
    except OSError:
        return None
    nacimiento = getattr(stat, 'st_birthtime_ns', None)
    if nacimiento is None:
        nacimiento = int(stat.st_birthtime * 1_000_000_000) if hasattr(stat, 'st_birthtime') else stat.st_ctime_ns
    return stat.st_dev, stat.st_ino, nacimiento


_TABLAS = frozenset({"comprobantes", "clientes", "pagos", "doctos_relacionados", "errores", "solicitudes_descarga"})


def _json(objetos: list[Any]) -> str | None:
    """Serializa impuestos y grupos relacionados como JSON (Decimal -> str)."""
    if not objetos:
        return None
    return json.dumps(
        [
            {k: (str(v) if isinstance(v, Decimal) else v) for k, v in o.__dict__.items()}
            for o in objetos
        ],
        ensure_ascii=False,
    )


class Catalogo:
    """Conexión al repositorio SQLite con operaciones del catálogo."""

    def __init__(self, ruta: Path, *, solo_lectura: bool = False, cancelado=None) -> None:
        self.ruta = ruta
        self._archivo = _identidad_archivo(ruta)
        self._profundidad_transaccion = 0
        self._numero_savepoint = 0
        self._clientes_lote: set[str] = set()
        if solo_lectura:
            self.conn = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True)
            self.conn.execute("PRAGMA busy_timeout=1000")
            if cancelado is not None:
                self.conn.set_progress_handler(lambda: int(cancelado.is_set()), 1000)
            return
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(ruta))
        try:
            self.conn.execute("PRAGMA busy_timeout=10000")
            try:
                self.conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                pass  # Se conserva el modo disponible en el sistema de archivos.
            self._inicializar_esquema()
            actual = _identidad_archivo(ruta)
            if self._archivo is None or (actual is not None and actual[:2] == self._archivo[:2]):
                self._archivo = actual
        except BaseException:
            self.conn.close()
            raise

    def _estado_esquema(self):
        version = self.conn.execute('PRAGMA user_version').fetchone()[0]
        objetos = {tuple(fila) for fila in self.conn.execute(
            "SELECT type,name FROM sqlite_master WHERE type IN ('table','index','trigger')"
        )}
        faltantes = _OBJETOS_ESQUEMA - objetos
        completo = not faltantes and self.conn.execute('SELECT 1 FROM catalogo_meta WHERE id=1').fetchone() is not None
        return version, faltantes, completo

    def _inicializar_esquema(self):
        version, _, completo = self._estado_esquema()
        if version >= _VERSION_ESQUEMA and completo:
            return
        # Versionar y reparar dentro de una sola transacción, incluida la marca.
        # El segundo chequeo evita migrar dos veces al abrir desde varios hilos.
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            version, faltantes, completo = self._estado_esquema()
            if version < _VERSION_ESQUEMA or not completo:
                for sentencia in SCHEMA.split(';'):
                    if sentencia.strip():
                        self.conn.execute(sentencia)
                if version < 1 or any(
                    ('table', tabla) in faltantes for tabla in ('comprobantes', 'clientes', 'comprobantes_clientes')
                ):
                    self._migrar_esquema()
                elif version < 2:
                    # El esquema 1 ya separa las asociaciones del cliente original.
                    self._agregar_columnas_comprobantes()
                self.conn.execute('INSERT OR IGNORE INTO catalogo_meta(id,identidad) VALUES (1,?)', (uuid4().hex,))
                for tabla in _TABLAS_REVISION:
                    for accion in ('INSERT', 'UPDATE', 'DELETE'):
                        nombre = f'conxml_revision_{tabla}_{accion.lower()}'
                        self.conn.execute(
                            f'CREATE TRIGGER IF NOT EXISTS {nombre} AFTER {accion} ON {tabla} '
                            'BEGIN UPDATE catalogo_meta SET revision=revision+1 WHERE id=1; END'
                        )
                # También invalida resultados anteriores si se reparó una tabla
                # o un disparador: su reconstrucción puede recuperar asociaciones.
                self.conn.execute('UPDATE catalogo_meta SET revision=revision+1 WHERE id=1')
                if version < _VERSION_ESQUEMA:
                    self.conn.execute(f'PRAGMA user_version={_VERSION_ESQUEMA}')
            self.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def revision_datos(self):
        """Identifica el contenido confirmado y la generación física del catálogo."""
        try:
            fila = self.conn.execute('SELECT identidad,revision FROM catalogo_meta WHERE id=1').fetchone()
        except (sqlite3.OperationalError, OSError):
            return None  # Un catálogo antiguo todavía puede leerse sin reutilizar totales.
        if fila is None:
            return None
        archivo = _identidad_archivo(self.ruta)
        if self._archivo is None or archivo != self._archivo:
            return None  # La ruta fue sustituida mientras esta conexión seguía abierta.
        return archivo, fila[0], fila[1]

    def _agregar_columnas_comprobantes(self) -> None:
        columnas = {
            fila[1]
            for fila in self.conn.execute("PRAGMA table_info(comprobantes)").fetchall()
        }
        faltantes = [(nombre, tipo) for nombre, tipo in _NUEVAS_COLUMNAS if nombre not in columnas]
        for nombre, tipo in faltantes:
            self.conn.execute(f"ALTER TABLE comprobantes ADD COLUMN {nombre} {tipo}")

    def _migrar_esquema(self) -> None:
        """Completar el esquema inicial y recuperar las asociaciones heredadas."""
        self._agregar_columnas_comprobantes()
        columnas_sat = {
            fila[1] for fila in self.conn.execute("PRAGMA table_info(solicitudes_descarga)")
        }
        if "paquetes_recuperados_json" not in columnas_sat:
            self.conn.execute(
                "ALTER TABLE solicitudes_descarga ADD COLUMN "
                "paquetes_recuperados_json TEXT NOT NULL DEFAULT '[]'"
            )
        # Versiones anteriores guardaban el cliente como texto libre. Crear
        # sus registros permite editarlos desde la nueva pantalla inicial.
        ahora = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT OR IGNORE INTO clientes (clave, nombre, rfc, creado_en, actualizado_en) "
            "SELECT DISTINCT cliente, cliente, '', ?, ? FROM comprobantes "
            "WHERE TRIM(cliente) <> ''",
            (ahora, ahora),
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO comprobantes_clientes (uuid, cliente) "
            "SELECT uuid, cliente FROM comprobantes"
        )

    @contextmanager
    def lote_importacion(self):
        """Agrupa escrituras; cada XML conserva su propio punto de recuperación."""
        with self._transaccion():
            yield

    @contextmanager
    def _transaccion(self):
        exterior = self._profundidad_transaccion == 0
        if exterior and not self.conn.in_transaction:
            self.conn.execute('BEGIN')
        self._numero_savepoint += 1
        nombre = f'conxml_{self._numero_savepoint}'
        self.conn.execute(f'SAVEPOINT {nombre}')
        self._profundidad_transaccion += 1
        try:
            yield
            self.conn.execute(f'RELEASE SAVEPOINT {nombre}')
            if exterior:
                self.conn.commit()
        except BaseException:
            self._clientes_lote.clear()
            if self.conn.in_transaction:
                try:
                    self.conn.execute(f'ROLLBACK TO SAVEPOINT {nombre}')
                    self.conn.execute(f'RELEASE SAVEPOINT {nombre}')
                except sqlite3.Error:
                    # Sin un savepoint válido no se puede garantizar que el XML
                    # haya quedado aislado. Se invalida todo el lote pendiente.
                    self.conn.rollback()
                if exterior:
                    self.conn.rollback()
            raise
        finally:
            self._profundidad_transaccion -= 1
            if exterior:
                self._clientes_lote.clear()

    def crear_cliente(self, clave: str, nombre: str, rfc: str = "") -> str:
        """Crea un cliente y devuelve su clave estable."""
        clave = clave.strip()
        nombre = nombre.strip()
        rfc = validar_rfc(rfc)
        if not clave or not nombre:
            raise ValueError("La clave y el nombre del cliente son obligatorios")
        ahora = datetime.now().isoformat(timespec="seconds")
        try:
            with self._transaccion():
                self.conn.execute(
                    "INSERT INTO clientes (clave, nombre, rfc, creado_en, actualizado_en) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (clave, nombre, rfc, ahora, ahora),
                )
                preparar_cliente(self.ruta.parent, clave, nombre, rfc)
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Ya existe el cliente '{clave}'") from exc
        return clave

    def actualizar_cliente(self, clave: str, nombre: str, rfc: str = "") -> None:
        nombre = nombre.strip()
        rfc = validar_rfc(rfc)
        if not nombre:
            raise ValueError("El nombre del cliente es obligatorio")
        ahora = datetime.now().isoformat(timespec="seconds")
        with self._transaccion():
            cur = self.conn.execute(
                "UPDATE clientes SET nombre = ?, rfc = ?, actualizado_en = ? WHERE clave = ?",
                (nombre, rfc, ahora, clave),
            )
            if cur.rowcount == 0:
                raise ValueError(f"No existe el cliente '{clave}'")
            preparar_cliente(self.ruta.parent, clave, nombre, rfc)

    def clientes_detalle(self) -> list[sqlite3.Row]:
        self.conn.row_factory = sqlite3.Row
        return self.conn.execute(
            "SELECT clave, nombre, rfc, activo FROM clientes WHERE activo = 1 ORDER BY nombre, clave"
        ).fetchall()

    def obtener_cliente(self, clave: str) -> sqlite3.Row | None:
        self.conn.row_factory = sqlite3.Row
        return self.conn.execute(
            "SELECT clave, nombre, rfc, activo FROM clientes WHERE clave = ?", (clave,)
        ).fetchone()

    def asegurar_cliente(self, clave: str, nombre: str | None = None, rfc: str = "") -> str:
        """Registra una clave heredada si aún no existe."""
        if self._profundidad_transaccion and clave in self._clientes_lote:
            return clave
        if self.obtener_cliente(clave) is None:
            self.crear_cliente(clave, (nombre or clave), rfc)
        if self._profundidad_transaccion:
            self._clientes_lote.add(clave)
        return clave

    def guardar_solicitud_descarga(
        self, *, cliente: str, rfc: str, direccion: str, fecha_inicial: str,
        fecha_final: str, tipo_comprobante: str, id_sat: str, cod_estatus: str,
        estado: int | None, mensaje: str, numero_cfdis: int = 0,
        paquetes: list[str] | None = None,
        recuperado: bool | None = None,
    ) -> None:
        """Inserta una solicitud SAT o actualiza su último estado conocido."""
        ahora = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """INSERT INTO solicitudes_descarga
            (cliente, rfc, direccion, fecha_inicial, fecha_final, tipo_comprobante,
             id_sat, cod_estatus, estado, mensaje, numero_cfdis, paquetes_json, recuperado, creada_en, actualizada_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id_sat) DO UPDATE SET
              cod_estatus=excluded.cod_estatus, estado=excluded.estado,
              mensaje=excluded.mensaje, numero_cfdis=excluded.numero_cfdis,
              paquetes_json=excluded.paquetes_json,
              recuperado=CASE WHEN ? IS NULL THEN solicitudes_descarga.recuperado ELSE excluded.recuperado END,
              actualizada_en=excluded.actualizada_en""",
            (cliente, rfc, direccion, fecha_inicial, fecha_final, tipo_comprobante,
             id_sat, cod_estatus, estado, mensaje, numero_cfdis,
             json.dumps(paquetes or [], ensure_ascii=False), int(bool(recuperado)), ahora, ahora,
             None if recuperado is None else int(bool(recuperado))),
        )
        self.commit()

    def solicitudes_descarga_cliente(self, cliente: str) -> list[sqlite3.Row]:
        self.conn.row_factory = sqlite3.Row
        return self.conn.execute(
            """SELECT s.*, p.clase, p.desde AS desde_pago, p.hasta AS hasta_pago
               FROM solicitudes_descarga s LEFT JOIN sat_periodos_rep p USING(id_sat)
               WHERE s.cliente = ? ORDER BY s.creada_en DESC, s.id DESC""",
            (cliente,),
        ).fetchall()

    def obtener_solicitud_descarga(self, id_sat: str) -> sqlite3.Row | None:
        self.conn.row_factory = sqlite3.Row
        return self.conn.execute(
            "SELECT * FROM solicitudes_descarga WHERE id_sat = ?", (id_sat,),
        ).fetchone()

    def solicitudes_descarga_pendientes(self, rfcs: set[str], *, incluir_periodicas: bool = True) -> list[sqlite3.Row]:
        """Solicitudes que todavía pueden necesitar consulta o recuperación."""
        if not rfcs:
            return []
        self.conn.row_factory = sqlite3.Row
        marcadores = ", ".join("?" for _ in rfcs)
        filtro_periodicas = '' if incluir_periodicas else (
            'AND NOT EXISTS (SELECT 1 FROM sat_solicitudes_periodicas p WHERE p.id_sat = solicitudes_descarga.id_sat) '
        )
        return self.conn.execute(
            f"SELECT * FROM solicitudes_descarga WHERE rfc IN ({marcadores}) "
            "AND recuperado = 0 AND estado IN (1, 2, 3) "
            + filtro_periodicas +
            "ORDER BY actualizada_en, id",
            tuple(sorted(rfcs)),
        ).fetchall()

    def marcar_paquete_recuperado(self, id_sat: str, paquete: str) -> None:
        """Guarda el avance tras importar un paquete, antes de pedir el siguiente."""
        fila = self.obtener_solicitud_descarga(id_sat)
        if fila is None:
            raise ValueError("La solicitud ya no existe en el catálogo.")
        recuperados = json.loads(fila["paquetes_recuperados_json"] or "[]")
        if paquete not in recuperados:
            recuperados.append(paquete)
            self.conn.execute(
                "UPDATE solicitudes_descarga SET paquetes_recuperados_json = ?, "
                "actualizada_en = ? WHERE id_sat = ?",
                (json.dumps(recuperados), datetime.now().isoformat(timespec="seconds"), id_sat),
            )
            self.commit()

    def registrar_error_solicitud(self, id_sat: str, mensaje: str) -> None:
        self.conn.execute(
            "UPDATE solicitudes_descarga SET mensaje = ?, actualizada_en = ? WHERE id_sat = ?",
            (mensaje, datetime.now().isoformat(timespec="seconds"), id_sat),
        )
        self.commit()

    def __enter__(self) -> "Catalogo":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def insert_comprobante(
        self, cliente: str, comprobante: Comprobante, pagos: list[Pago] | None = None,
        *, rfc_esperado: str | None = None,
    ) -> str:
        """Guarda un comprobante (y sus pagos). Dedupe por UUID.

        Devuelve 'inserted', 'associated' al vincular un XML existente a otro
        cliente, o 'skipped' si ya estaba vinculado.
        """
        cliente = cliente.strip()
        with self._transaccion():
            validar_comprobante(self.conn, cliente, comprobante, rfc_esperado)
            cur = self.conn.execute(
                _INSERT_COMPROBANTE,
                (
                    comprobante.uuid,
                    cliente,
                    str(comprobante.ruta),
                    comprobante.version,
                    comprobante.serie,
                    comprobante.folio,
                    comprobante.fecha.isoformat(),
                    comprobante.tipo_comprobante,
                    comprobante.moneda,
                    _dec(comprobante.tipo_cambio),
                    _dec(comprobante.subtotal),
                    _dec(comprobante.descuento),
                    _dec(comprobante.iva),
                    _dec(comprobante.total),
                    comprobante.emisor_rfc,
                    comprobante.emisor_nombre,
                    comprobante.receptor_rfc,
                    comprobante.receptor_nombre,
                    comprobante.receptor_uso_cfdi,
                    comprobante.metodo_pago,
                    comprobante.forma_pago,
                    comprobante.tipo_relacion,
                    ", ".join(comprobante.relaciones) or None,
                    comprobante.lugar_expedicion,
                    comprobante.receptor_regimen_fiscal,
                    comprobante.receptor_domicilio_fiscal,
                    comprobante.no_certificado_sat,
                    comprobante.no_certificado_emisor,
                    " | ".join(comprobante.conceptos) or None,
                    ", ".join(comprobante.complementos) or None,
                    comprobante.emisor_regimen_fiscal,
                    comprobante.fecha_timbrado.isoformat() if comprobante.fecha_timbrado else None,
                    _json(comprobante.traslados),
                    _json(comprobante.retenciones),
                    None,
                    None,
                    None,
                    None,
                    comprobante.xml_sha256,
                    _json(comprobante.grupos_relacion),
                ),
            )
            asociado = self.conn.execute(
                "INSERT OR IGNORE INTO comprobantes_clientes (uuid, cliente) VALUES (?, ?)",
                (comprobante.uuid, cliente),
            ).rowcount
            if cur.rowcount == 0:
                ruta_previa, huella = self.conn.execute(
                    "SELECT ruta,xml_sha256 FROM comprobantes WHERE uuid=?", (comprobante.uuid,)
                ).fetchone()
                if huella is not None and huella != comprobante.xml_sha256:
                    raise PendienteRevision("el mismo UUID tiene un XML distinto al importado")
                if huella is None and comprobante.xml_sha256:
                    self._registrar_huella_anterior(comprobante, pagos)
                elif not Path(ruta_previa).is_file() or (
                    huella and Path(ruta_previa) != comprobante.ruta
                    and self._reponer_xml_exclusivo(comprobante.uuid, cliente, Path(ruta_previa), huella)
                ):
                    self.conn.execute("UPDATE comprobantes SET ruta = ? WHERE uuid = ?", (str(comprobante.ruta), comprobante.uuid))
                self.actualizar_metadatos(comprobante.uuid, comprobante)
                if comprobante.uuid and pagos:
                    self._completar_pagos_si_vacios(comprobante.uuid, pagos)
                return "associated" if asociado else "skipped"
            if comprobante.uuid and pagos:
                self._insert_pagos(comprobante.uuid, pagos)
            self.commit()
            return "inserted"

    def _reponer_xml_exclusivo(self, uuid: str, cliente: str, ruta: Path, huella: str) -> bool:
        """Reorientar solo la ruta dañada del titular, sin sobrescribir archivos."""
        if self.conn.execute(
            "SELECT 1 FROM comprobantes_clientes WHERE uuid=? AND cliente<>?", (uuid, cliente)
        ).fetchone():
            return False
        try:
            return ruta.is_symlink() or sha256(ruta.read_bytes()).hexdigest() != huella
        except OSError:
            return True

    def _registrar_huella_anterior(self, c: Comprobante, pagos: list[Pago] | None) -> None:
        """Vincula un XML reimportado a un registro anterior que aún no tenía huella."""
        previo = self.conn.execute(
            """SELECT fecha,tipo_comprobante,moneda,metodo_pago,traslados_json,retenciones_json,
                      tipo_relacion,subtotal,total,descuento,iva,tipo_cambio,relaciones
               FROM comprobantes WHERE uuid=?""",
            (c.uuid,),
        ).fetchone()
        datos = (c.fecha.isoformat(), c.tipo_comprobante, c.moneda, c.metodo_pago,
                 _json(c.traslados), _json(c.retenciones), c.tipo_relacion)
        importes = (c.subtotal, c.total, c.descuento, c.iva, c.tipo_cambio)
        # El lector anterior guardaba los ceros como '0' aunque el REP dijera '0.00'.
        if (any(a is not None and a != b for a, b in zip(previo, datos))
                or any(a is not None and Decimal(a) != b
                       for a, b in zip(previo[len(datos):-1], importes))
                or (previo[-1] and not set(previo[-1].split(", ")).issubset(c.relaciones))):
            raise PendienteRevision("el XML no coincide con los datos del catálogo anterior")
        if c.tipo_comprobante == "P":
            self._verificar_pagos_anteriores(c.uuid, pagos or [])
        # Nunca calcular la referencia al abrir el catálogo ni al generar la DIOT.
        # La ruta debe identificar precisamente la copia que se volvió a importar.
        self.conn.execute(
            """UPDATE comprobantes SET xml_sha256=?, ruta=?, relaciones=?, tipo_relacion=?,
                      grupos_relacion_json=? WHERE uuid=? AND xml_sha256 IS NULL""",
            (c.xml_sha256, str(c.ruta), ", ".join(c.relaciones) or None, c.tipo_relacion,
             _json(c.grupos_relacion), c.uuid),
        )

    def _verificar_pagos_anteriores(self, uuid: str, pagos: list[Pago]) -> None:
        """No fijar una huella que contradiga las parcialidades ya indexadas."""
        previos = self.conn.execute(
            "SELECT id,fecha_pago,moneda,monto FROM pagos WHERE comprobante_uuid=? ORDER BY id",
            (uuid,),
        ).fetchall()
        if not previos:
            return  # La importación completa los pagos faltantes en el mismo savepoint.
        if len(previos) != len(pagos):
            raise PendienteRevision("cambió la cantidad de pagos del REP")
        for (pago_id, fecha, moneda, monto), pago in zip(previos, pagos):
            if (fecha, moneda, Decimal(monto)) != (pago.fecha.isoformat(), pago.moneda, pago.monto):
                raise PendienteRevision("el pago difiere del catálogo anterior")
            anteriores = self.conn.execute(
                """SELECT uuid_doc, moneda, num_parcialidad, imp_saldo_ant, imp_pagado,
                          imp_saldo_insoluto FROM doctos_relacionados WHERE pago_id=? ORDER BY id""",
                (pago_id,),
            )
            actuales = [(d.uuid, d.moneda, d.num_parcialidad, _dec(d.imp_saldo_ant),
                         _dec(d.imp_pagado), _dec(d.imp_saldo_insoluto))
                        for d in pago.doctos_relacionados]
            if [tuple(f) for f in anteriores] != actuales:
                raise PendienteRevision("las parcialidades difieren del catálogo anterior")

    def actualizar_metadatos(self, uuid: str, comprobante: Comprobante) -> None:
        """Completa los metadatos nuevos de un comprobante ya existente.

        Solo escribe los campos que aún están vacíos (backfill idempotente),
        sin tocar el estatus, que pertenece al caché de consulta SAT.
        """
        valores = {
            'lugar_expedicion': comprobante.lugar_expedicion,
            'regimen_fiscal_receptor': comprobante.receptor_regimen_fiscal,
            'domicilio_fiscal_receptor': comprobante.receptor_domicilio_fiscal,
            'no_certificado_sat': comprobante.no_certificado_sat,
            'no_certificado_emisor': comprobante.no_certificado_emisor,
            'conceptos': ' | '.join(comprobante.conceptos) or None,
            'complementos': ', '.join(comprobante.complementos) or None,
            'relaciones': ', '.join(comprobante.relaciones) or None,
            'emisor_regimen_fiscal': comprobante.emisor_regimen_fiscal,
            'fecha_timbrado': comprobante.fecha_timbrado.isoformat() if comprobante.fecha_timbrado else None,
            'traslados_json': _json(comprobante.traslados),
            'retenciones_json': _json(comprobante.retenciones),
        }
        presentes = {columna: valor for columna, valor in valores.items() if valor is not None}
        if not presentes:
            return
        asignaciones = ', '.join(f'{c}=COALESCE({c},?)' for c in presentes)
        faltantes = ' OR '.join(f'{c} IS NULL' for c in presentes)
        self.conn.execute(
            f'UPDATE comprobantes SET {asignaciones} WHERE uuid=? AND ({faltantes})',
            [*presentes.values(), uuid],
        )
        self.commit()

    def _completar_pagos_si_vacios(self, comprobante_uuid: str, pagos: list[Pago]) -> None:
        """Backfill idempotente: solo inserta pagos si la factura no tiene ninguno.

        Repara datos corruptos de versiones anteriores (opcional: factura con
        comprobante guardado pero pagos nunca persistidos) sin duplicar.
        """
        existentes = self.conn.execute(
            "SELECT COUNT(*) FROM pagos WHERE comprobante_uuid = ?", (comprobante_uuid,)
        ).fetchone()[0]
        if existentes == 0:
            self._insert_pagos(comprobante_uuid, pagos)

    def _insert_pagos(self, comprobante_uuid: str, pagos: list[Pago]) -> None:
        for pago in pagos:
            cur = self.conn.execute(
                "INSERT INTO pagos (comprobante_uuid, fecha_pago, forma_pago, moneda, monto, "
                "tipo_cambio, num_operacion, rfc_emisor_cta_ord, cta_ordenante, cta_beneficiario) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    comprobante_uuid,
                    pago.fecha.isoformat(),
                    pago.forma_pago,
                    pago.moneda,
                    _dec(pago.monto),
                    _dec(pago.tipo_cambio),
                    pago.num_operacion,
                    pago.rfc_emisor_cta_ord,
                    pago.cta_ordenante,
                    pago.cta_beneficiario,
                ),
            )
            pago_id = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO doctos_relacionados (pago_id, uuid_doc, moneda, num_parcialidad, "
                "imp_saldo_ant, imp_pagado, imp_saldo_insoluto, serie, folio) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ((
                    pago_id,
                    doc.uuid,
                    doc.moneda,
                    doc.num_parcialidad,
                    _dec(doc.imp_saldo_ant),
                    _dec(doc.imp_pagado),
                    _dec(doc.imp_saldo_insoluto),
                    doc.serie,
                    doc.folio,
                ) for doc in pago.doctos_relacionados),
            )

    def registrar_error(self, ruta: str | Path, mensaje: str) -> None:
        self.conn.execute(
            "INSERT INTO errores (ruta, mensaje, fecha) VALUES (?, ?, ?)",
            (str(ruta), mensaje, datetime.now().isoformat(timespec="seconds")),
        )
        self.commit()

    def commit(self) -> None:
        """Confirma los cambios pendientes del lote actual."""
        if not self._profundidad_transaccion:
            self.conn.commit()

    def asignar_estatus(
        self,
        uuid: str,
        estatus: str,
        es_cancelable: str | None = None,
        estatus_cancelacion: str | None = None,
    ) -> None:
        self.conn.execute(
            "UPDATE comprobantes SET estatus = ?, estatus_fecha = ?, es_cancelable = ?, "
            "estatus_cancelacion = ? WHERE uuid = ?",
            (
                estatus,
                datetime.now().isoformat(timespec="seconds"),
                es_cancelable,
                estatus_cancelacion,
                uuid,
            ),
        )

    def _filtros_consulta(
        self,
        cliente: str | None = None,
        desde: str | None = None,
        hasta: str | None = None,
        tipo: str | None = None,
        sin_estatus: bool = False,
        uuid: str | None = None,
        rfc: str | None = None,
        serie: str | None = None,
        folio: str | None = None,
        tipos: tuple[str, ...] | None = None,
    ) -> tuple[str, list[Any]]:
        where = " WHERE 1=1"
        params: list[Any] = []
        if cliente is not None:
            where += " AND EXISTS (SELECT 1 FROM comprobantes_clientes cc WHERE cc.uuid = comprobantes.uuid AND cc.cliente = ?)"
            params.append(cliente)
        if tipo is not None:
            where += " AND tipo_comprobante = ?"
            params.append(tipo)
        if tipos is not None:
            where += " AND tipo_comprobante IN (" + ",".join("?" for _ in tipos) + ")"
            params.extend(tipos)
        if desde is not None:
            where += " AND fecha >= ?"
            params.append(desde)
        if hasta is not None:
            where += " AND fecha <= ?"
            params.append(hasta + "T23:59:59")
        if sin_estatus:
            where += " AND estatus IS NULL"
        for columna, valor in (("uuid", uuid), ("serie", serie), ("folio", folio)):
            if valor and valor.strip():
                where += f" AND UPPER(COALESCE({columna}, '')) LIKE UPPER(?)"
                params.append(f"%{valor.strip()}%")
        if rfc and rfc.strip():
            where += " AND (UPPER(COALESCE(emisor_rfc, '')) LIKE UPPER(?) OR " \
                     "UPPER(COALESCE(receptor_rfc, '')) LIKE UPPER(?))"
            params.extend((f"%{rfc.strip()}%", f"%{rfc.strip()}%"))
        return where, params

    def consulta(
        self,
        cliente: str | None = None,
        desde: str | None = None,
        hasta: str | None = None,
        tipo: str | None = None,
        sin_estatus: bool = False,
        uuid: str | None = None,
        rfc: str | None = None,
        serie: str | None = None,
        folio: str | None = None,
        tipos: tuple[str, ...] | None = None,
        seleccion_boveda: bool = False,
        desde_pago: str | None = None,
        hasta_pago: str | None = None,
    ) -> Iterator[sqlite3.Row]:
        where, params = self._filtros_consulta(
            cliente, desde, hasta, tipo, sin_estatus, uuid, rfc, serie, folio, tipos
        )
        if seleccion_boveda and desde_pago is None and hasta_pago is None:
            where += " AND EXISTS (SELECT 1 FROM seleccion_boveda s WHERE s.uuid = comprobantes.uuid AND s.cliente = ?)"
            params.append(cliente)
        if desde_pago is not None or hasta_pago is not None:
            pagos_where, pagos_params = self._filtros_pagos(cliente, seleccion_boveda, desde_pago, hasta_pago)
            where += (
                " AND EXISTS (SELECT 1 FROM pagos p JOIN comprobantes c ON c.uuid = p.comprobante_uuid"
                + pagos_where + " AND (p.comprobante_uuid = comprobantes.uuid OR EXISTS "
                "(SELECT 1 FROM doctos_relacionados d WHERE d.pago_id = p.id AND d.uuid_doc = comprobantes.uuid)))"
            )
            params.extend(pagos_params)
        self.conn.row_factory = sqlite3.Row
        columnas = "*"
        if cliente is not None:
            columnas = ", ".join("? AS cliente" if c == "cliente" else c for c in _COLUMNAS.split(", "))
            params = [cliente, *params]
        return self.conn.execute(
            "SELECT " + columnas + " FROM comprobantes" + where + " ORDER BY fecha", params
        )

    def contar_consulta(
        self,
        cliente: str | None = None,
        desde: str | None = None,
        hasta: str | None = None,
        tipo: str | None = None,
        sin_estatus: bool = False,
        uuid: str | None = None,
        rfc: str | None = None,
        serie: str | None = None,
        folio: str | None = None,
        tipos: tuple[str, ...] | None = None,
    ) -> int:
        where, params = self._filtros_consulta(
            cliente, desde, hasta, tipo, sin_estatus, uuid, rfc, serie, folio, tipos
        )
        return self.conn.execute(
            "SELECT COUNT(*) FROM comprobantes" + where, params
        ).fetchone()[0]

    def guardar_seleccion_boveda(self, cliente: str, uuids: list[str], *, periodo_pago: tuple[str, str] | None = None) -> None:
        """Reemplaza los XML activos del cliente sin borrar su catálogo ni estatus."""
        with self.conn:
            self.conn.execute("DELETE FROM seleccion_boveda_periodo_pago WHERE cliente = ?", (cliente,))
            if periodo_pago is not None:
                self.conn.execute("INSERT INTO seleccion_boveda_periodo_pago VALUES (?, ?, ?)", (cliente, *periodo_pago))
            self.conn.execute("DELETE FROM seleccion_boveda WHERE cliente = ?", (cliente,))
            self.conn.executemany(
                "INSERT INTO seleccion_boveda (cliente, uuid) "
                "SELECT ?, ? WHERE EXISTS (SELECT 1 FROM comprobantes_clientes WHERE cliente = ? AND uuid = ?)",
                [(cliente, uuid, cliente, uuid) for uuid in set(uuids)],
            )

    def _filtros_pagos(self, cliente: str | None, seleccion_boveda: bool,
                       desde_pago: str | None = None, hasta_pago: str | None = None) -> tuple[str, list[Any]]:
        where = " WHERE 1=1"
        params: list[Any] = []
        if cliente is not None:
            where += " AND EXISTS (SELECT 1 FROM comprobantes_clientes cc WHERE cc.uuid = c.uuid AND cc.cliente = ?)"
            params.append(cliente)
        if seleccion_boveda and desde_pago is None and hasta_pago is None:
            where += " AND EXISTS (SELECT 1 FROM seleccion_boveda s WHERE s.uuid = c.uuid AND s.cliente = ?)"
            params.append(cliente)
            where += (
                " AND NOT EXISTS (SELECT 1 FROM seleccion_boveda_periodo_pago sp WHERE sp.cliente = ? "
                "AND (substr(p.fecha_pago, 1, 4) = '0001' OR (sp.anio != 'Todos' AND substr(p.fecha_pago, 1, 4) != sp.anio) "
                "OR (sp.mes != 'Todos' AND substr(p.fecha_pago, 6, 2) != sp.mes)))"
            )
            params.append(cliente)
        if desde_pago is not None:
            where += " AND p.fecha_pago >= ?"
            params.append(desde_pago)
        if hasta_pago is not None:
            where += " AND p.fecha_pago < date(?, '+1 day')"
            params.append(hasta_pago)
        return where, params

    def consultar_pagos(self, cliente: str | None = None, *, seleccion_boveda: bool = False,
                        desde_pago: str | None = None, hasta_pago: str | None = None) -> Iterator[sqlite3.Row]:
        where, params = self._filtros_pagos(cliente, seleccion_boveda, desde_pago, hasta_pago)
        columna_cliente = "c.cliente" if cliente is None else "?"
        if cliente is not None:
            params = [cliente, *params]
        self.conn.row_factory = sqlite3.Row
        return self.conn.execute(
            f"SELECT p.*, {columna_cliente} AS cliente FROM pagos p "
            "JOIN comprobantes c ON p.comprobante_uuid = c.uuid"
            + where + " ORDER BY p.fecha_pago", params,
        )

    def consultar_doctos_agrupados(
        self, cliente: str | None = None, *, seleccion_boveda: bool = False,
        desde_pago: str | None = None, hasta_pago: str | None = None,
    ) -> dict[int, list[sqlite3.Row]]:
        """Lee los documentos de los pagos en una consulta, agrupados por pago.

        Aplica el mismo alcance de cliente y selección que consultar_pagos.
        Conserva el orden de parcialidades de consultar_doctos; los pagos sin
        documentos no tienen entrada en el resultado.
        """
        where, params = self._filtros_pagos(cliente, seleccion_boveda, desde_pago, hasta_pago)
        self.conn.row_factory = sqlite3.Row
        filas = self.conn.execute(
            "SELECT d.* FROM pagos p "
            "JOIN comprobantes c ON p.comprobante_uuid = c.uuid "
            "JOIN doctos_relacionados d ON d.pago_id = p.id"
            + where + " ORDER BY p.fecha_pago, p.id, d.num_parcialidad, d.id", params,
        )
        agrupados: dict[int, list[sqlite3.Row]] = {}
        for fila in filas:
            agrupados.setdefault(fila["pago_id"], []).append(fila)
        return agrupados

    def consultar_doctos(self, pago_id: int) -> list[sqlite3.Row]:
        self.conn.row_factory = sqlite3.Row
        return self.conn.execute(
            "SELECT * FROM doctos_relacionados WHERE pago_id = ? ORDER BY num_parcialidad",
            (pago_id,),
        ).fetchall()

    def contar(self, tabla: str) -> int:
        if tabla not in _TABLAS:
            raise ValueError(f"tabla no permitida: {tabla}")
        return self.conn.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]

    def clientes(self) -> list[str]:
        """Claves de clientes activos, incluidos los heredados del catálogo."""
        return [
            fila[0]
            for fila in self.conn.execute(
                "SELECT clave FROM clientes WHERE activo = 1 ORDER BY nombre, clave"
            )
        ]

    def conteo_estatus(self) -> dict[str, int]:
        """Conteo de comprobantes por estatus; 'Sin validar' si nunca se consultó."""
        conteo = {fila[0]: fila[1] for fila in self.conn.execute(
            "SELECT COALESCE(estatus, 'Sin validar') AS estatus, COUNT(*) AS n "
            "FROM comprobantes GROUP BY estatus"
        )}
        return {
            estado: conteo.get(estado, 0)
            for estado in ("Vigente", "Cancelado", "No Encontrado", "Sin validar")
        }

    def resumen_cliente(self, cliente: str) -> dict[str, Any]:
        """Indicadores locales del cliente, incluidos UUID compartidos sin duplicarlos.

        No carga los XML ni consulta servicios del SAT. Los errores de importación
        no tienen cliente en el esquema y por eso no se atribuyen a este resumen.
        """
        where, params = self._filtros_consulta(cliente=cliente)
        agrupados = self.conn.execute(
            "SELECT tipo_comprobante, COALESCE(NULLIF(TRIM(estatus), ''), 'Sin validar'), "
            "COUNT(*) FROM comprobantes" + where + " GROUP BY 1, 2", params,
        ).fetchall()
        estatus = {e: 0 for e in ("Vigente", "Cancelado", "No Encontrado", "Sin validar")}
        tipos: dict[str, int] = {}
        for tipo, estado, cantidad in agrupados:
            tipos[tipo] = tipos.get(tipo, 0) + cantidad
            estatus[estado] = estatus.get(estado, 0) + cantidad
        fechas = self.conn.execute(
            "SELECT MIN(fecha), MAX(fecha), MAX(estatus_fecha) FROM comprobantes" + where,
            params,
        ).fetchone()
        solicitudes = self.conn.execute(
            "SELECT estado, COUNT(*) FROM solicitudes_descarga "
            "WHERE cliente = ? AND recuperado = 0 AND estado IN (1, 2, 3) GROUP BY estado",
            (cliente,),
        ).fetchall()
        descargas = dict(solicitudes)
        registro = self.obtener_cliente(cliente)
        return {
            "cliente": dict(registro) if registro else None,
            "total": sum(tipos.values()), "estatus": estatus, "tipos": tipos,
            "desde": fechas[0], "hasta": fechas[1], "ultima_validacion": fechas[2],
            "descargas_pendientes": descargas.get(1, 0) + descargas.get(2, 0),
            "descargas_listas": descargas.get(3, 0),
        }

    def limpiar(self) -> None:
        """Vacía todas las tablas del catálogo para iniciar un nuevo lote limpio."""
        with self._transaccion():
            self.conn.execute("DELETE FROM seleccion_boveda")
            self.conn.execute("DELETE FROM seleccion_boveda_periodo_pago")
            self.conn.execute("DELETE FROM doctos_relacionados")
            self.conn.execute("DELETE FROM pagos")
            self.conn.execute("DELETE FROM comprobantes_clientes")
            self.conn.execute("DELETE FROM comprobantes")
            self.conn.execute("DELETE FROM errores")
