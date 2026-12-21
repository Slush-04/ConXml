"""Solicitud y seguimiento de metadatos o XML seleccionados. Sin tareas desatendidas."""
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
from conxml.conciliacion import finalizar, comparar, contenido, guardar_fuente, leer_archivos, FALTAN, CLAVE, UUID, LIMITE, _archivo
from conxml.pertenencia import rfc_actual, direccion_comprobante, normalizar
from conxml.sat.boveda_firma import archivos_guardados
from conxml.sat.descarga_masiva import ClienteDescargaSAT, CredencialEFirma, FiltroDescarga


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
        if fila["estado"] in FALTAN and fila["sat"] == "Vigente"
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


def _incorporar(config, p, documentos, esperados):
    """Validar el lote completo antes de escribir en la bóveda."""
    vistos = set()
    restante = LIMITE
    with tempfile.TemporaryDirectory() as temporal:
        for datos in documentos:
            restante -= len(datos)
            if restante < 0:
                raise ValueError("Los XML descomprimidos superan el límite del lote.")
            try:
                c = parse_comprobante("archivo.xml", contenido=datos)
            except CFDIParseError:
                continue
            uuid = (c.uuid or "").upper()
            if not UUID.fullmatch(uuid) or uuid not in esperados:
                continue
            if (not c.fecha.isoformat().startswith(p.mes)
                    or direccion_comprobante(c.emisor_rfc, p.rfc, c.receptor_rfc) != p.direccion):
                raise ValueError("El XML elegido no pertenece al cliente, periodo o dirección.")
            fila = esperados[uuid]
            if (normalizar(c.emisor_rfc) != fila["emisor"] or normalizar(c.receptor_rfc) != fila["receptor"]
                    or c.fecha.isoformat() != fila["fecha"] or c.tipo_comprobante != fila["tipo"]
                    or c.total != Decimal(fila["monto"])
                    or (fila["moneda_sat"] and c.moneda != fila["moneda_sat"])):
                raise ValueError("El XML elegido no coincide con sus metadatos. No se incorporó el lote.")
            ruta = Path(temporal) / (uuid + ".xml")
            if uuid in vistos:
                if ruta.read_bytes() != datos:
                    raise ValueError("Hay dos versiones distintas del mismo UUID. No se incorporó el lote.")
                continue
            ruta.write_bytes(datos)
            vistos.add(uuid)
        if vistos:
            with Catalogo(config.db_path) as cat:
                rfc_actual(cat.conn, p.cliente, p.rfc)
                for uuid in vistos:
                    if cat.conn.execute("""SELECT 1 FROM comprobantes_clientes
                            WHERE uuid=? AND cliente<>? LIMIT 1""", (uuid, p.cliente)).fetchone():
                        raise ValueError("El UUID ya está vinculado a otro cliente. Revisa la bóveda.")
                copia = copiar_seleccion(sorted(Path(temporal).glob("*.xml")), config, p.cliente, p.rfc, cat.conn)
                if copia.errores:
                    raise ValueError("Hay XML que no se pudieron guardar. Revisa la bóveda.")
                resultado = importar_carpetas(cat, copia.archivos, p.cliente, rfc_esperado=p.rfc)
                if resultado.errores:
                    raise ValueError("Hay XML que no se pudieron incorporar. Revisa la bóveda.")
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


def solicitar(config, p, sat, tipo="Metadata", seleccion=None):
    if tipo not in ("Metadata", "CFDI") or sat.fiel.rfc != p.rfc:
        raise ValueError("Solicitud o e.firma incompatible.")
    inicio = date.fromisoformat(p.mes + "-01")
    fin = min(date.today(), inicio.replace(day=monthrange(inicio.year, inicio.month)[1]))
    filtro = FiltroDescarga(p.rfc, p.direccion, inicio, fin, metadatos=tipo=="Metadata")
    filtro.validar()
    objetivos = set()
    if tipo == "CFDI":
        objetivos = {f["uuid"] for f in comparar(config, p, registrar=False)["filas"]
                     if f["estado"] in FALTAN and f["sat"] == "Vigente"}
        if seleccion is not None:
            objetivos.intersection_update(seleccion)
        if not objetivos:
            return False
    with Catalogo(config.db_path) as cat, cat.conn as db:
        db.execute("BEGIN IMMEDIATE")
        rfc_actual(db, p.cliente, p.rfc)
        if db.execute("SELECT 1 FROM cotejo_pedido WHERE "+CLAVE, p.llave).fetchone():
            raise ValueError("Ya existe una solicitud pendiente. Usa Consultar avance.")
        db.execute("INSERT INTO cotejo_pedido VALUES (?,?,?,?,?,?,?,?,?)",
                   (*p.llave, tipo, "", "Envío por confirmar", json.dumps(sorted(objetivos)), datetime.now().isoformat()))
        db.commit()
        # Un corte de red deja una reserva. Nunca reenviar sin revisión explícita.
        res = sat.solicitar(filtro)
        if not res.id_solicitud:
            raise ValueError("SAT sin identificador de solicitud. Revisa el envío antes de repetirlo.")
        db.execute("UPDATE cotejo_pedido SET solicitud=?, estado='En proceso' WHERE "+CLAVE+" AND tipo=?",
                   (res.id_solicitud, *p.llave, tipo))
    return True


def seguir(config, p, sat):
    if sat.fiel.rfc != p.rfc:
        raise ValueError("La sesión no corresponde al RFC.")
    pendientes = pedidos(config, p)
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
    for identificador in dict.fromkeys(res.paquetes):
        paquete = sat.descargar_paquete(p.rfc, identificador)
        restante -= len(paquete)
        if restante < 0:
            raise ValueError("Los paquetes superan el límite de descarga.")
        paquetes.append(paquete)
    if tipo == "Metadata":
        guardar_fuente(config, p, paquetes, pedido=solicitud, cantidad=res.numero_cfdis)
        return set()
    objetivos = set(json.loads(destinos))
    validos = {f["uuid"]: f for f in comparar(config, p, registrar=False)["filas"]
               if f["uuid"] in objetivos and f["estado"] in FALTAN and f["sat"] == "Vigente"}
    documentos = (datos for paquete in paquetes for datos in contenido(paquete, ".xml"))
    recuperados = _incorporar(config, p, documentos, validos)
    with Catalogo(config.db_path) as cat, cat.conn as db:
        finalizar(db, p, solicitud, len(recuperados))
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
            periodos = [p for p in periodos if previos[p] and previos[p][0][2] == "En proceso"]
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
                        and any(f["estado"] in FALTAN and f["sat"] == "Vigente" for f in actual["filas"])):
                    nuevos = ejecutar(config, [p], api, "recuperar")
                    comparar(config, p, recuperados=nuevos)
                    recuperados.update(nuevos)
            return f"XML recuperados · {len(recuperados)}" if recuperados else ""
        finally:
            api.cerrar()
    finally:
        secreto.clear()
