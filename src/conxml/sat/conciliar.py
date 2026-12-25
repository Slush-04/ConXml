"""Solicitud y seguimiento de metadatos o XML seleccionados. Sin tareas desatendidas."""
import hashlib
import json
import sqlite3
import tempfile
import time
from decimal import Decimal
from calendar import monthrange
from datetime import date, datetime
from pathlib import Path

from conxml.boveda import copiar_seleccion
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.cfdi.parser import parse_comprobante, CFDIParseError
from conxml.conciliacion import finalizar, comparar, contenido, guardar_fuente, leer_archivos, recuperable, CLAVE, UUID, LIMITE, _archivo
from conxml.pertenencia import rfc_actual, direccion_comprobante, normalizar
from conxml.sat.boveda_firma import archivos_guardados
from conxml.sat.descarga_masiva import ClienteDescargaSAT, CredencialEFirma, FiltroDescarga, ErrorDescargaSAT


def abrir(config, periodo, password):
    par = archivos_guardados(config, periodo.cliente)
    if not par or any(p.is_symlink() for p in par):
        raise ValueError("Configura la e.firma local del cliente en Descargas SAT.")
    fiel = CredencialEFirma.cargar(*par, password)
    if fiel.rfc != periodo.rfc:
        raise ValueError("La e.firma no corresponde al cliente.")
    return ClienteDescargaSAT(fiel)


def recuperar_local(config, p, rutas, seleccion=None):
    """Incorporar XML descargados previamente, sin usar la e.firma ni consultar al SAT."""
    esperados = {
        fila["uuid"]: fila for fila in comparar(config, p, registrar=False)["filas"]
        if recuperable(fila)
        and (seleccion is None or fila["uuid"] in seleccion)
    }
    if not esperados:
        return set()

    def documentos():
        for extension, datos in leer_archivos(rutas, {".xml", ".zip"}):
            if extension == ".xml":
                yield datos
            else:
                yield from contenido(datos, ".xml")

    return _incorporar(config, p, documentos(), esperados)


class ErrorIncorporacion(ValueError):
    """El SAT terminó, pero quedan XML que requieren revisión local."""


def _validar_xml(c, p, fila):
    if (not c.fecha.isoformat().startswith(p.mes)
            or direccion_comprobante(c.emisor_rfc, p.rfc, c.receptor_rfc) != p.direccion):
        raise ValueError("El XML no pertenece al cliente, periodo o dirección.")
    if (normalizar(c.emisor_rfc) != fila["emisor"] or normalizar(c.receptor_rfc) != fila["receptor"]
            or c.fecha.isoformat() != fila["fecha"] or c.tipo_comprobante != fila["tipo"]
            or c.total != Decimal(fila["monto"])
            or (fila["moneda_sat"] and c.moneda != fila["moneda_sat"])):
        raise ValueError("El XML no coincide con sus metadatos.")


def _validar_vinculos(db, p, uuid, ruta):
    otros = db.execute("""SELECT cl.rfc FROM comprobantes_clientes a
        LEFT JOIN clientes cl ON cl.clave=a.cliente WHERE a.uuid=? AND a.cliente<>?""",
        (uuid, p.cliente)).fetchall()
    if not otros:
        return
    fila = db.execute("SELECT * FROM comprobantes WHERE uuid=?", (uuid,)).fetchone()
    opuesto = fila["receptor_rfc" if p.direccion == "Emitidos" else "emisor_rfc"]
    if (any(normalizar(r[0]) != normalizar(opuesto) for r in otros)
            or _archivo(fila) or _archivo(dict(fila, ruta=str(ruta)))):
        raise ValueError("El UUID compartido tiene datos incompatibles o un titular ajeno.")


def _incorporar(config, p, documentos, esperados, *, incidencias=None):
    """Aislar conflictos por UUID en paquetes SAT. La selección local sigue siendo atómica."""
    vistos = set()
    excluidos = set()
    restante = LIMITE
    with tempfile.TemporaryDirectory() as temporal:
        def excluir(uuid, motivo):
            if incidencias is None:
                raise ValueError(motivo)
            incidencias.append(f"{uuid} · {motivo}")
            vistos.discard(uuid)
            excluidos.add(uuid)
            (Path(temporal) / (uuid + ".xml")).unlink(missing_ok=True)

        for datos in documentos:
            restante -= len(datos)
            if restante < 0:
                raise ValueError("Los XML descomprimidos superan el límite del lote.")
            try:
                c = parse_comprobante("archivo.xml", contenido=datos)
            except CFDIParseError:
                continue
            uuid = (c.uuid or "").upper()
            if not UUID.fullmatch(uuid) or uuid not in esperados or uuid in excluidos:
                continue
            ruta = Path(temporal) / (uuid + ".xml")
            try:
                _validar_xml(c, p, esperados[uuid])
                if uuid in vistos and ruta.read_bytes() != datos:
                    raise ValueError("Hay dos versiones distintas del mismo UUID.")
            except ValueError as exc:
                excluir(uuid, str(exc))
                continue
            ruta.write_bytes(datos)
            vistos.add(uuid)
        if vistos:
            with Catalogo(config.db_path) as cat:
                cat.conn.row_factory = sqlite3.Row
                rfc_actual(cat.conn, p.cliente, p.rfc)
                for uuid in sorted(vistos):
                    try:
                        _validar_vinculos(cat.conn, p, uuid, Path(temporal) / (uuid + ".xml"))
                    except ValueError as exc:
                        excluir(uuid, str(exc))
                copia = copiar_seleccion(sorted(Path(temporal).glob("*.xml")), config, p.cliente, p.rfc, cat.conn)
                if copia.errores and incidencias is None:
                    raise ValueError("Hay XML que no se pudieron guardar. Revisa la bóveda.")
                resultado = importar_carpetas(cat, copia.archivos, p.cliente, rfc_esperado=p.rfc)
                if resultado.errores and incidencias is None:
                    raise ValueError("Hay XML que no se pudieron incorporar. Revisa la bóveda.")
                vistos.intersection_update(u.upper() for u in resultado.uuids)
                # Conservar los originales dañados y cambiar solo referencias exclusivas del cliente.
                cat.conn.row_factory = sqlite3.Row
                with cat.conn as db:
                    db.execute("BEGIN IMMEDIATE")
                    rfc_actual(db, p.cliente, p.rfc)
                    for ruta in copia.archivos:
                        uuid = parse_comprobante(ruta).uuid
                        fila = db.execute("SELECT * FROM comprobantes WHERE uuid=?", (uuid,)).fetchone()
                        if not fila or _archivo(dict(fila, ruta=str(ruta))):
                            vistos.discard(uuid.upper())
                            continue
                        if _archivo(fila):
                            cambio = db.execute("""UPDATE comprobantes SET ruta=? WHERE uuid=? AND NOT EXISTS
                                (SELECT 1 FROM comprobantes_clientes WHERE uuid=? AND cliente<>?)""",
                                (str(ruta), uuid, uuid, p.cliente))
                            if not cambio.rowcount:
                                vistos.discard(uuid.upper())
    return vistos


def pedidos(config, p):
    with Catalogo(config.db_path) as cat:
        rfc_actual(cat.conn, p.cliente, p.rfc)
        return cat.conn.execute("SELECT tipo,solicitud,estado,objetivos FROM cotejo_pedido WHERE "+CLAVE,
                                p.llave).fetchall()


def solicitar(config, p, sat, tipo="Metadata", seleccion=None, *, solo_faltante=False):
    if tipo not in ("Metadata", "CFDI") or sat.fiel.rfc != p.rfc:
        raise ValueError("Solicitud o e.firma incompatible.")
    inicio = date.fromisoformat(p.mes + "-01")
    fin = min(date.today(), inicio.replace(day=monthrange(inicio.year, inicio.month)[1]))
    filtro = FiltroDescarga(p.rfc, p.direccion, inicio, fin, metadatos=tipo=="Metadata")
    filtro.validar()
    objetivos = set()
    if tipo == "CFDI":
        objetivos = {f["uuid"] for f in comparar(config, p, registrar=False)["filas"]
                     if recuperable(f)}
        if seleccion is not None:
            objetivos.intersection_update(seleccion)
        if not objetivos:
            return False
    with Catalogo(config.db_path) as cat, cat.conn as db:
        db.execute("BEGIN IMMEDIATE")
        rfc_actual(db, p.cliente, p.rfc)
        if solo_faltante:
            if tipo != "Metadata" or inicio > date.today():
                raise ValueError("Periodo o tipo de solicitud inválido.")
            # Volver a comprobar el corte bajo la misma reserva que protege el envío.
            fuente = db.execute("SELECT origen,completo FROM cotejo_sat WHERE "+CLAVE, p.llave).fetchone()
            if fuente and (fuente[0] != "SAT" or fuente[1] or p.mes == date.today().isoformat()[:7]):
                return False
        if db.execute("SELECT 1 FROM cotejo_pedido WHERE "+CLAVE, p.llave).fetchone():
            raise ValueError("Ya existe una solicitud pendiente. Usa Consultar avance.")
        db.execute("INSERT INTO cotejo_pedido VALUES (?,?,?,?,?,?,?,?,?)",
                   (*p.llave, tipo, "", "Envío por confirmar", json.dumps(sorted(objetivos)), datetime.now().isoformat()))
        db.commit()
        # Un corte de red deja una reserva. Nunca reenviar sin revisión explícita.
        res = sat.solicitar(filtro)
        if not res.id_solicitud:
            codigo = getattr(res, "cod_estatus", "")
            if tipo == "Metadata" and codigo in ("5002", "5003", "5004", "5005"):
                db.execute("UPDATE cotejo_pedido SET estado=? WHERE "+CLAVE,
                           ("Rechazada · SAT "+codigo, *p.llave))
                db.commit()
            raise ValueError("SAT sin identificador de solicitud. Revisa el envío antes de repetirlo.")
        db.execute("UPDATE cotejo_pedido SET solicitud=?, estado='En proceso' WHERE "+CLAVE+" AND tipo=?",
                   (res.id_solicitud, *p.llave, tipo))
    return True


LOCAL = "SAT terminado · Incorporación pendiente"


def en_curso(estado):
    return estado in ("En proceso", LOCAL)


def marcar_estado(config, p, solicitud, estado):
    with Catalogo(config.db_path) as cat, cat.conn as db:
        rfc_actual(db, p.cliente, p.rfc)
        db.execute("UPDATE cotejo_pedido SET estado=? WHERE " + CLAVE +
                   " AND solicitud=? AND tipo='CFDI'", (estado, *p.llave, solicitud))


def _ruta_paquete(config, p, solicitud, identificador):
    clave = json.dumps([*p.llave, solicitud, identificador]).encode()
    return config.base / 'cache' / 'conciliacion' / (hashlib.sha256(clave).hexdigest() + '.zip')


def seguir(config, p, sat, *, folio_metadata=None):
    if sat.fiel.rfc != p.rfc:
        raise ValueError("La sesión no corresponde al RFC.")
    pendientes = pedidos(config, p)
    if folio_metadata is not None and (not pendientes or
            tuple(pendientes[0][:3]) != ("Metadata", folio_metadata, "En proceso")):
        raise ValueError("El folio de metadatos ya no está activo.")
    if not pendientes:
        return set()
    tipo, solicitud, estado, destinos = pendientes[0]
    if not solicitud:
        raise ValueError("Envío incierto. Revisa la solicitud antes de liberar la reserva.")
    res = sat.verificar(p.rfc, solicitud)
    if res.estado in (4, 5, 6):
        codigo = getattr(res, "codigo_estado_solicitud", "")
        motivo = {4: "Error", 5: "Rechazada", 6: "Vencida"}[res.estado]
        detalle = motivo + " · SAT " + (codigo if codigo.isdigit() else "sin código")
        with Catalogo(config.db_path) as cat, cat.conn as db:
            db.execute("UPDATE cotejo_pedido SET estado=? WHERE "+CLAVE+
                       " AND solicitud=?", (detalle, *p.llave, solicitud))
        raise ValueError(detalle)
    if res.estado != 3 or (not res.paquetes and res.numero_cfdis != 0):
        return None
    if not res.numero_cfdis and not getattr(res, "conteo_explicito", False):
        return None
    paquetes = []
    restante = LIMITE
    copias = []
    for identificador in dict.fromkeys(res.paquetes):
        ruta = _ruta_paquete(config, p, solicitud, identificador)
        if tipo == "CFDI" and ruta.is_file() and not ruta.is_symlink():
            paquete = next(leer_archivos([ruta], {".zip"}))[1]
        else:
            try:
                paquete = sat.descargar_paquete(p.rfc, identificador)
            except ErrorDescargaSAT as exc:
                if tipo != "CFDI":
                    raise
                if getattr(exc, "codigo_paquete", "") == "5008":
                    marcar_estado(config, p, solicitud, "Error · SAT 5008")
                    raise ErrorIncorporacion("SAT 5008 · El folio terminó y agotó las descargas permitidas.") from exc
                raise ErrorIncorporacion("SAT terminado. No se pudo bajar el ZIP. Consulta el mismo folio.") from exc
            if tipo == "CFDI" and len(paquete) <= restante:
                ruta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=ruta.parent, delete=False) as temp:
                    temp.write(paquete)
                Path(temp.name).replace(ruta)
        copias.append(ruta)
        restante -= len(paquete)
        if restante < 0:
            raise ValueError("Los paquetes superan el límite de descarga.")
        paquetes.append(paquete)
    if tipo == "Metadata":
        guardar_fuente(config, p, paquetes, pedido=solicitud, cantidad=res.numero_cfdis)
        return set()
    marcar_estado(config, p, solicitud, LOCAL)
    objetivos = set(json.loads(destinos))
    validos = {f["uuid"]: f for f in comparar(config, p, registrar=False)["filas"]
               if f["uuid"] in objetivos and recuperable(f)}
    documentos = (datos for paquete in paquetes for datos in contenido(paquete, ".xml"))
    incidencias = []
    recuperados = _incorporar(config, p, documentos, validos, incidencias=incidencias)
    faltan = set(validos) - recuperados
    if faltan:
        comparar(config, p, recuperados=recuperados)
        motivo = incidencias[0] if incidencias else "Revisa los XML ausentes o dañados."
        raise ErrorIncorporacion(
            f"SAT terminado. Incorporación local incompleta. Faltan {len(faltan)} XML. "
            f"{motivo} Usa Consultar avance con el mismo folio.")
    with Catalogo(config.db_path) as cat, cat.conn as db:
        finalizar(db, p, solicitud, len(objetivos))
    for ruta in copias:
        ruta.unlink(missing_ok=True)
    return recuperados


def liberar(config, p):
    with Catalogo(config.db_path) as cat, cat.conn as db:
        rfc_actual(db, p.cliente, p.rfc)
        db.execute("DELETE FROM cotejo_pedido WHERE "+CLAVE+
                   " AND (estado IN ('Envío por confirmar','Rechazada o vencida') OR estado LIKE 'Rechazada · SAT %' OR estado LIKE 'Vencida · SAT %' OR estado LIKE 'Error · SAT %')", p.llave)


def ejecutar(config, periodos, sat, accion, seleccion=None, esperas=(0, 5, 15)):
    if accion not in ("sat", "avance", "recuperar") or len({p.llave[:3] for p in periodos}) != 1:
        raise ValueError("Elige un único cliente y periodo.")
    if len(set(periodos)) != len(periodos) or sat.fiel.rfc != periodos[0].rfc:
        raise ValueError("Verifica el RFC y las direcciones de la solicitud.")
    if accion != "avance" and any(pedidos(config, p) for p in periodos):
        raise ValueError("Ya hay una solicitud pendiente en el periodo.")
    pendientes = []
    recuperados = set()
    for p in periodos:
        if accion == "avance":
            if pedidos(config, p):
                pendientes.append(p)
        elif solicitar(config, p, sat, "CFDI" if accion == "recuperar" else "Metadata", seleccion):
            pendientes.append(p)
    for demora in esperas:
        if not pendientes:
            break
        time.sleep(demora)
        for p in pendientes.copy():
            resultado = seguir(config, p, sat)
            if resultado is not None:
                recuperados.update(resultado)
                pendientes.remove(p)
    return recuperados


def validar(config, periodos, elegidos):
    """Mantener la consulta puntual separada de la caché compartida del visor."""
    from conxml.sat.estatus import ESTADOS_FINALES
    from conxml.sat.soap import consultar
    fallos = 0
    for p in periodos:
        for f in comparar(config, p, registrar=False)["filas"]:
            if f["uuid"] not in elegidos or not f["ruta"]:
                continue
            with Catalogo(config.db_path) as cat, cat.conn as db:
                rfc_actual(db, p.cliente, p.rfc)
                row = db.execute("""SELECT c.emisor_rfc,c.receptor_rfc,c.total FROM comprobantes c
                    JOIN comprobantes_clientes a ON a.uuid=c.uuid WHERE a.cliente=? AND c.uuid=?""",
                    (p.cliente, f["uuid"])).fetchone()
                if not row:
                    fallos += 1
                    continue
                try:
                    respuesta = consultar(f["uuid"], *row)
                except Exception:
                    fallos += 1
                    continue
                if respuesta.estado not in ESTADOS_FINALES:
                    fallos += 1
                    continue
                rfc_actual(db, p.cliente, p.rfc)
                db.execute("INSERT OR REPLACE INTO cotejo_validacion VALUES (?,?,?,?,?)",
                           (p.cliente, p.rfc, f["uuid"], respuesta.estado, datetime.now().isoformat()))
    return fallos

def conciliar(config, periodos, accion, secreto, *, automatico=False, seleccion=None):
    """Desbloquear una vez. Solo continuar con XML tras recibir metadatos nuevos."""
    try:
        if not periodos or len({p.llave[:3] for p in periodos}) != 1:
            raise ValueError("Selecciona un cliente y periodo.")
        if accion == "validar":
            return f"Consultas fallidas · {validar(config, periodos, seleccion)}"
        previos = {p: pedidos(config, p) for p in periodos}
        if accion == "avance":
            periodos = [p for p in periodos if previos[p] and en_curso(previos[p][0][2])]
            if not periodos:
                return "No hay solicitudes en proceso."
        elif any(previos.values()):
            return "Revisa las solicitudes pendientes."
        api = abrir(config, periodos[0], secreto.pop())
        try:
            recuperados = ejecutar(config, periodos, api, accion, seleccion)
            for p in periodos:
                actual = comparar(config, p, recuperados=recuperados)
                nueva = accion == "sat" or (accion == "avance" and previos[p][0][0] == "Metadata")
                if (automatico and nueva and not actual["pendientes"] and actual["origen"] == "SAT"
                        and any(recuperable(f) for f in actual["filas"])):
                    nuevos = ejecutar(config, [p], api, "recuperar")
                    comparar(config, p, recuperados=nuevos)
                    recuperados.update(nuevos)
            return f"XML recuperados · {len(recuperados)}" if recuperados else ""
        finally:
            api.cerrar()
    finally:
        secreto.clear()
