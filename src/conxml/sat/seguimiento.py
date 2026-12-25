"""Consulta solicitudes SAT y recupera paquetes con avance persistente."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.config import Config
from conxml.sat.almacenamiento import guardar_paquete
from conxml.sat.archivo_solicitudes import conservar_paquete
from conxml.sat.descarga_masiva import ClienteDescargaSAT, ErrorDescargaSAT, FiltroDescarga, RespuestaSAT


@dataclass
class ResultadoSeguimiento:
    respuesta: RespuestaSAT
    copiados: int = 0
    errores: int = 0
    insertados: int = 0
    recuperada: bool = False


_MISMO_FILTRO = """cliente=? AND rfc=? AND direccion=? AND tipo_comprobante=?
    AND fecha_inicial=? AND fecha_final=?
    AND (estado IS NULL OR estado IN (1,2,3) OR recuperado=1
         OR (estado=5 AND mensaje LIKE 'SAT 5002%'))"""


def solicitud_existente(cat, cliente, filtro):
    """Busca el mismo filtro, incluso cuando el SAT ya agotó ese periodo."""
    cursor = cat.conn.cursor()
    cursor.row_factory = sqlite3.Row
    return cursor.execute(
        f"SELECT * FROM solicitudes_descarga WHERE {_MISMO_FILTRO} ORDER BY id DESC LIMIT 1",
        (cliente, filtro.rfc, filtro.direccion, filtro.tipo_comprobante,
         filtro.fecha_inicial.isoformat(), filtro.fecha_final.isoformat()),
    ).fetchone()


def _tramos(inicio, fin):
    dias = (fin - inicio).days + 1
    if dias <= 7:
        return []
    if dias <= 16:
        return [(inicio + timedelta(days=i), min(fin, inicio + timedelta(days=i + 6)))
                for i in range(0, dias, 7)]
    segundo = inicio + timedelta(days=dias // 2)
    return [(inicio, segundo - timedelta(days=1)), (segundo, fin)]


def _dividir_periodo(sat, cat, datos):
    inicio = date.fromisoformat(datos["fecha_inicial"])
    fin = date.fromisoformat(datos["fecha_final"])
    origen = datos["id_sat"]
    tramos = _tramos(inicio, fin)
    if not tramos:
        return "Periodo de siete días o menos, sin más divisiones."
    periodica = cat.conn.execute(
        "SELECT 1 FROM sat_solicitudes_periodicas WHERE id_sat=?", (origen,)
    ).fetchone()
    cliente, rfc = datos["cliente"], datos["rfc"]
    direccion, tipo = datos["direccion"], datos["tipo_comprobante"]
    detalles = []
    for desde, hasta in tramos:
        clave = (cliente, rfc, direccion, tipo, desde.isoformat(), hasta.isoformat())
        periodo = f"{desde:%d/%m/%Y}–{hasta:%d/%m/%Y}"
        # Reservar antes de contactar al SAT. Un corte de red puede ocultar un envío exitoso.
        reserva = cat.conn.execute(
            f"""INSERT OR IGNORE INTO sat_divisiones(cliente,rfc,direccion,tipo,inicio,fin,origen)
               SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS (
                 SELECT 1 FROM solicitudes_descarga WHERE {_MISMO_FILTRO})""",
            (*clave, origen, *clave),
        )
        cat.commit()
        if not reserva.rowcount:
            pendiente = cat.conn.execute(
                "SELECT 1 FROM sat_divisiones WHERE cliente=? AND rfc=? AND direccion=? "
                "AND tipo=? AND inicio=? AND fin=? AND folio IS NULL", clave,
            ).fetchone()
            detalles.append(f"{periodo} " + ("envío por confirmar" if pendiente else "ya registrado"))
            continue
        try:
            nueva = sat.solicitar(FiltroDescarga(rfc, direccion, desde, hasta, tipo))
        except ErrorDescargaSAT:
            detalles.append(f"{periodo} envío por confirmar")
            continue
        if not nueva.id_solicitud:
            cat.conn.execute("DELETE FROM sat_divisiones WHERE origen=? AND inicio=? AND folio IS NULL",
                             (origen, desde.isoformat()))
            cat.commit()
            detalles.append(f"{periodo} sin folio ({nueva.cod_estatus or 'sin código'})")
            continue
        with cat.lote_importacion():
            cat.guardar_solicitud_descarga(
                cliente=cliente, rfc=rfc, direccion=direccion, tipo_comprobante=tipo,
                fecha_inicial=desde.isoformat(), fecha_final=hasta.isoformat(),
                id_sat=nueva.id_solicitud, cod_estatus=nueva.cod_estatus, estado=1,
                mensaje=nueva.mensaje,
            )
            cat.conn.execute("""INSERT OR IGNORE INTO sat_periodos_rep
                SELECT ?, clase, desde, hasta FROM sat_periodos_rep WHERE id_sat=?""",
                (nueva.id_solicitud, origen))
            cat.conn.execute("UPDATE sat_divisiones SET folio=? WHERE origen=? AND inicio=?",
                             (nueva.id_solicitud, origen, desde.isoformat()))
            if periodica:
                cat.conn.execute("INSERT OR IGNORE INTO sat_solicitudes_periodicas VALUES (?)",
                                 (nueva.id_solicitud,))
        detalles.append(f"{periodo} solicitado")
    return " · ".join(detalles)


def _resumen_rep(cat, datos):
    """Contar cada REP una vez aunque incluya varios pagos del periodo."""
    periodo = cat.conn.execute("SELECT desde,hasta FROM sat_periodos_rep WHERE id_sat=?",
                               (datos["id_sat"],)).fetchone()
    if not periodo or datos["tipo_comprobante"] not in ("", "P"):
        return ""
    campo = "emisor_rfc" if datos["direccion"] == "Emitidos" else "receptor_rfc"
    total, dentro = cat.conn.execute(f"""
        SELECT COUNT(DISTINCT c.uuid), COUNT(DISTINCT CASE WHEN p.fecha_pago >= ?
            AND p.fecha_pago < date(?, '+1 day') THEN c.uuid END)
        FROM comprobantes c JOIN comprobantes_clientes a ON a.uuid=c.uuid
        LEFT JOIN pagos p ON p.comprobante_uuid=c.uuid
        WHERE a.cliente=? AND c.{campo}=? AND c.tipo_comprobante='P'
        AND c.fecha>=? AND c.fecha<date(?, '+1 day')""",
        (*periodo, datos["cliente"], datos["rfc"], datos["fecha_inicial"], datos["fecha_final"])
    ).fetchone()
    if not total:
        return ""
    desde, hasta = (date.fromisoformat(v) for v in periodo)
    return f"Catálogo: {dentro} de {total} REP con pago del {desde:%d/%m/%y} al {hasta:%d/%m/%y}."


def procesar_solicitud(
    sat: ClienteDescargaSAT, db_path: Path, datos: dict, config: Config, *, modo: str | None = None,
) -> ResultadoSeguimiento:
    """Consulta el SAT y guarda cada paquete completado antes de pedir otro.

    Sirve tanto para la acción manual como para el seguimiento automático.
    """
    respuesta = sat.verificar(datos["rfc"], datos["id_sat"])
    resultado = ResultadoSeguimiento(respuesta=respuesta, recuperada=bool(datos.get("recuperado")))
    modo = modo or config.modo_descarga_sat
    with Catalogo(db_path) as catalogo:
        if (respuesta.estado == 5 and respuesta.codigo_estado_solicitud == "5002"
                and not resultado.recuperada):
            respuesta.mensaje = "SAT 5002 · " + _dividir_periodo(sat, catalogo, datos)
        catalogo.guardar_solicitud_descarga(
            cliente=datos["cliente"], rfc=datos["rfc"], direccion=datos["direccion"],
            fecha_inicial=datos["fecha_inicial"], fecha_final=datos["fecha_final"],
            tipo_comprobante=datos["tipo_comprobante"], id_sat=datos["id_sat"],
            cod_estatus=respuesta.cod_estatus, estado=respuesta.estado,
            mensaje=(datos["mensaje"] if resultado.recuperada else respuesta.mensaje),
            numero_cfdis=respuesta.numero_cfdis,
            paquetes=respuesta.paquetes,
        )
        if respuesta.estado != 3 or resultado.recuperada:
            return resultado
        if not respuesta.paquetes and respuesta.numero_cfdis:
            # El SAT aún no entregó los identificadores: volver a consultar.
            return resultado
        fila = catalogo.obtener_solicitud_descarga(datos["id_sat"])
        recuperados = set(json.loads(fila["paquetes_recuperados_json"] or "[]"))
        for paquete_id in respuesta.paquetes:
            if paquete_id in recuperados:
                continue
            zip_bytes = sat.descargar_paquete(datos["rfc"], paquete_id)
            conservar_paquete(zip_bytes, config, datos["cliente"], datos["id_sat"], paquete_id)
            guardado = guardar_paquete(
                zip_bytes, config, datos["cliente"], datos["rfc"],
                datos["id_sat"], paquete_id, modo=modo,
            )
            resultado.copiados += 1 if guardado.zip_guardado else guardado.copiados
            resultado.errores += guardado.errores
            if guardado.archivos:
                importados = importar_carpetas(catalogo, guardado.archivos, datos["cliente"],
                                               rfc_esperado=datos["rfc"])
                resultado.insertados += importados.insertados
                resultado.errores += importados.errores
            if resultado.errores:
                raise ErrorDescargaSAT(
                    f"El paquete {paquete_id} se recibió, pero algunos XML no se pudieron incorporar. "
                    "Revisa el archivo de diagnóstico antes de reintentar."
                )
            catalogo.marcar_paquete_recuperado(datos["id_sat"], paquete_id)
            recuperados.add(paquete_id)
        resultado.recuperada = True
        mensaje = (_resumen_rep(catalogo, datos) + " " + respuesta.mensaje).strip()
        destino = config.carpeta_zip_sat if modo == "zip" else config.carpeta_boveda
        mensaje = f"{mensaje} · {'XML organizados y ZIP' if modo == 'zip' else 'XML organizados'}: {destino}"
        catalogo.guardar_solicitud_descarga(
            cliente=datos["cliente"], rfc=datos["rfc"], direccion=datos["direccion"],
            fecha_inicial=datos["fecha_inicial"], fecha_final=datos["fecha_final"],
            tipo_comprobante=datos["tipo_comprobante"], id_sat=datos["id_sat"],
            cod_estatus=respuesta.cod_estatus, estado=respuesta.estado, mensaje=mensaje,
            numero_cfdis=respuesta.numero_cfdis, paquetes=respuesta.paquetes, recuperado=True,
        )
        _conciliar_division(catalogo, config, datos["id_sat"])
        actualizar_cotejos(catalogo, config, datos)
    return resultado


def actualizar_cotejos(cat, config, datos):
    """Volver a comparar solo los meses con metadatos de esta dirección."""
    from conxml.conciliacion import Periodo, comparar
    meses = cat.conn.execute("""SELECT periodo FROM cotejo_sat
        WHERE cliente=? AND rfc=? AND direccion=? AND periodo BETWEEN ? AND ?""",
        (datos["cliente"], datos["rfc"], datos["direccion"],
         datos["fecha_inicial"][:7], datos["fecha_final"][:7])).fetchall()
    for mes, in meses:
        comparar(config, Periodo(datos["cliente"], datos["rfc"], mes, datos["direccion"]))


def _division_completa(db, origen):
    """Comprueba la cobertura, incluso si una quincena se dividió en semanas."""
    filas = db.execute("""SELECT d.inicio,d.fin,d.folio,s.recuperado
        FROM sat_divisiones d LEFT JOIN solicitudes_descarga s ON s.id_sat=d.folio
        WHERE d.origen=? ORDER BY d.inicio""", (origen,)).fetchall()
    if len(filas) < 2:
        return False
    siguiente = filas[0][0]
    for inicio, fin, folio, recuperado in filas:
        if not folio or (not recuperado and not _division_completa(db, folio)):
            return False
        if inicio != siguiente:
            return False
        siguiente = (date.fromisoformat(fin) + timedelta(days=1)).isoformat()
    padre = db.execute("SELECT fecha_inicial,fecha_final FROM solicitudes_descarga WHERE id_sat=?",
                       (origen,)).fetchone()
    return (filas[0][0], filas[-1][1]) == tuple(padre) if padre else len(filas) == 2


def _conciliar_division(cat, config, folio):
    from conxml.conciliacion import Periodo, comparar, CLAVE
    db = cat.conn
    # Encontrar el hijo directo del pedido de conciliación.
    while True:
        padre = db.execute("""SELECT d.origen FROM sat_divisiones d
            JOIN sat_divisiones superior ON superior.folio=d.origen WHERE d.folio=?""",
            (folio,)).fetchone()
        if not padre:
            break
        folio = padre[0]
    fila = db.execute("""SELECT p.cliente,p.rfc,p.periodo,p.direccion,p.solicitud,p.objetivos
        FROM sat_divisiones d JOIN cotejo_pedido p ON d.origen=p.solicitud
        AND d.cliente=p.cliente AND d.rfc=p.rfc AND d.direccion=p.direccion
        WHERE d.folio=? AND p.tipo='CFDI' AND p.estado='Rechazada · SAT 5002'""", (folio,)).fetchone()
    if not fila:
        return
    p = Periodo(*fila[:4])
    origen = fila[4]
    if not _division_completa(db, origen):
        return
    if comparar(config, p, registrar=False)["diferencias"]:
        comparar(config, p)
        return
    with db:
        db.execute("""INSERT OR IGNORE INTO cotejo_rechazo
            SELECT cliente,rfc,periodo,direccion,tipo,solicitud,estado,fecha,solicitud
            FROM cotejo_pedido WHERE """ + CLAVE + " AND solicitud=?", (*p.llave,origen))
        db.execute("DELETE FROM cotejo_pedido WHERE "+CLAVE+" AND solicitud=?", (*p.llave,origen))
    comparar(config, p)
