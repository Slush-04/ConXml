"""Conciliación mensual por titular, RFC, sentido y UUID. Sin acceso de red."""
import csv
import io
import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile, BadZipFile

from conxml.catalog.db import Catalogo
from conxml.catalog.estados import estado_efectivo, validaciones
from conxml.cfdi.parser import parse_comprobante, CFDIParseError
from conxml.directorios import carpeta_cliente
from conxml.pertenencia import direccion_comprobante, rfc_actual

SENTIDOS = ("Emitidos", "Recibidos")
FALTAN = {"XML faltante", "XML dañado"}
OK = {"Conciliado", "Cancelado"}
DIFERENCIAS_REALES = {"Solo local", "Datos diferentes", "Estatus diferente"}


def recuperable(fila):
    return fila["sat"] == "Vigente" and fila["estado"] in FALTAN


def faltante_vigente(fila):
    return fila["sat"] == "Vigente" and fila["estado"] == "XML faltante"


def clasificar(meta, local, problema, con_fuente):
    """Separar el estado del archivo de la acción y del estatus fiscal."""
    if problema:
        if problema == "XML sin huella" and (not meta or meta["sat"] != "Cancelado"):
            return problema, "Revisar", "Reimportar el original verificado en la Bóveda"
        if meta and meta["sat"] == "Vigente":
            motivo = "Reponer el archivo dañado" if problema == "XML dañado" else "Obtener el XML vigente"
            return problema, "Recuperar", motivo
        if meta:
            return "Cancelado", "Sin acción", f"Cancelado en SAT · {problema}"
        if not con_fuente:
            return problema, "Sin validar", "Consultar metadatos antes de recuperar"
        return problema, "Revisar", "Solo local. Verificar el UUID y el archivo"
    if not meta:
        if con_fuente:
            return "Solo local", "Revisar", "UUID ausente en los metadatos del periodo"
        return "Sin validar", "Sin validar", "Consultar metadatos del periodo"

    cambios = [nombre for nombre, a, b in (
        ("RFC emisor", meta["emisor"], local["emisor_rfc"]),
        ("RFC receptor", meta["receptor"], local["receptor_rfc"]),
        ("tipo", meta["tipo"], local["tipo_comprobante"]),
        ("fecha", meta["fecha"], local["fecha"]),
        ("total", Decimal(meta["monto"]), Decimal(local["total"])),
    ) if a != b]
    if meta["moneda"] and meta["moneda"] != local["moneda"]:
        cambios.append("moneda")
    if local["estatus"] and local["estatus"] != meta["sat"]:
        cambios.append("estatus")
    if meta["sat"] == "Cancelado":
        detalle = " · Difiere " + ", ".join(cambios) if cambios else ""
        return "Cancelado", "Sin acción", "Cancelado en SAT" + detalle
    if cambios:
        resultado = "Estatus diferente" if cambios == ["estatus"] else "Datos diferentes"
        return resultado, "Revisar", "Comparar " + ", ".join(cambios)
    return "Conciliado", "Sin acción", ""


UUID = re.compile(r"[A-F0-9]{8}-(?:[A-F0-9]{4}-){3}[A-F0-9]{12}")
LIMITE = 256 * 1024 * 1024


@dataclass(frozen=True)
class Periodo:
    cliente: str
    rfc: str
    mes: str
    direccion: str

    def __post_init__(self):
        if self.direccion not in SENTIDOS or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", self.mes):
            raise ValueError("Selecciona un mes y una dirección.")
        date.fromisoformat(self.mes + "-01")

    @property
    def llave(self):
        return self.cliente, self.rfc, self.mes, self.direccion

    def carpeta(self, config):
        raiz = carpeta_cliente(config, self.cliente, self.rfc)
        for nombre in ("Conciliación SAT", self.mes[:4], self.mes[5:], self.direccion):
            raiz = raiz / nombre
            if raiz.is_symlink():
                raise ValueError("La carpeta de conciliación no admite enlaces.")
            raiz.mkdir(mode=0o700, exist_ok=True)
        return raiz


def leer_archivos(rutas, extensiones):
    """Solo archivos locales elegidos, con un límite conjunto antes de leerlos."""
    restante = LIMITE
    for ruta in map(Path, rutas):
        extension = ruta.suffix.casefold()
        if extension not in extensiones or ruta.is_symlink() or not ruta.is_file():
            raise ValueError("Selecciona archivos locales del formato indicado, sin enlaces.")
        with ruta.open("rb") as entrada:
            datos = entrada.read(restante + 1)
        if not datos or len(datos) > restante:
            raise ValueError("Archivo vacío o selección excesiva. Divide el lote.")
        restante -= len(datos)
        yield extension, datos


def contenido(datos, extension):
    if len(datos) > LIMITE:
        raise ValueError("Paquete demasiado grande. Divide la consulta.")
    if extension == ".txt" and not datos.startswith(b"PK"):
        yield datos
        return
    try:
        with ZipFile(io.BytesIO(datos)) as z:
            archivos = [i for i in z.infolist() if not i.is_dir()]
            if (not archivos or sum(i.file_size for i in archivos) > LIMITE
                    or any(not i.filename.lower().endswith(extension) for i in archivos)):
                raise ValueError("Paquete vacío, excesivo o con formato inesperado.")
            for i in archivos:
                yield z.read(i)
    except BadZipFile as exc:
        raise ValueError("El paquete ZIP está dañado.") from exc


def metadatos(paquetes, periodo):
    registros = {}
    restante = LIMITE
    for paquete in paquetes:
        for datos in contenido(paquete, ".txt"):
            restante -= len(datos)
            if restante < 0:
                raise ValueError("Los metadatos descomprimidos superan el límite del lote.")
            try:
                texto = datos.decode("utf-8-sig")
            except UnicodeDecodeError:
                texto = datos.decode("cp1252")
            lector = csv.reader(io.StringIO(texto), delimiter="~", quoting=csv.QUOTE_NONE)
            cab = [c.strip().lower() for c in next(lector, [])]
            requeridos = {"uuid", "rfcemisor", "rfcreceptor", "fechaemision", "monto",
                          "efectocomprobante", "estatus"}
            if not requeridos.issubset(cab) or len(set(cab)) != len(cab):
                raise ValueError("Se requiere el TXT de metadatos del SAT delimitado por ~.")
            for numero, campos in enumerate(lector, 2):
                if not campos:
                    continue
                try:
                    if len(campos) != len(cab):
                        raise ValueError
                    row = dict(zip(cab, (c.strip() for c in campos)))
                    uuid = row["uuid"].upper()
                    em, rec = row["rfcemisor"].upper(), row["rfcreceptor"].upper()
                    fecha = datetime.fromisoformat(row["fechaemision"]).isoformat()
                    tipo = row["efectocomprobante"].upper()
                    monto = Decimal(row["monto"])
                    if (not UUID.fullmatch(uuid) or tipo not in ("I", "E", "N", "P", "T")
                            or not monto.is_finite() or not 0 <= monto < Decimal("1e24")
                            or not fecha.startswith(periodo.mes)
                            or direccion_comprobante(em, periodo.rfc, rec) != periodo.direccion):
                        raise ValueError
                    estado = {"1": "Vigente", "0": "Cancelado", "vigente": "Vigente",
                              "cancelado": "Cancelado"}[row["estatus"].lower()]
                    registro = dict(emisor=em, receptor=rec, nombre_emisor=row.get("nombreemisor", ""),
                                    nombre_receptor=row.get("nombrereceptor", ""), fecha=fecha, tipo=tipo,
                                    sat=estado, monto=str(monto), baja=row.get("fechacancelacion", ""),
                                    moneda=row.get("moneda", "").upper())
                    if uuid in registros and registro != registros[uuid]:
                        raise ValueError
                    registros[uuid] = registro
                except (ValueError, InvalidOperation, KeyError) as exc:
                    raise ValueError(f"Fila {numero} inválida, duplicada con diferencias o ajena al periodo y RFC.") from exc
    return registros


CLAVE = "cliente=? AND rfc=? AND periodo=? AND direccion=?"


def finalizar(db, periodo, pedido, cantidad):
    db.execute("""INSERT OR IGNORE INTO cotejo_finalizado
        SELECT cliente,rfc,periodo,direccion,tipo,solicitud,fecha,?
        FROM cotejo_pedido WHERE """ + CLAVE + " AND solicitud=?", (cantidad,*periodo.llave,pedido))
    db.execute("DELETE FROM cotejo_pedido WHERE "+CLAVE+" AND solicitud=?", (*periodo.llave,pedido))


def solicitudes(ruta, cliente):
    if not cliente:
        return []
    with Catalogo(ruta) as cat:
        try:
            rfc = rfc_actual(cat.conn, cliente)
        except ValueError:
            return []
        return cat.conn.execute("""SELECT periodo,direccion,tipo,solicitud,estado,fecha,NULL
            FROM cotejo_pedido WHERE cliente=? AND rfc=? UNION ALL
            SELECT periodo,direccion,tipo,solicitud,estado,fecha,NULL
            FROM cotejo_rechazo WHERE cliente=? AND rfc=? UNION ALL
            SELECT periodo,direccion,tipo,solicitud,'Completada',fecha,cantidad
            FROM cotejo_finalizado WHERE cliente=? AND rfc=? ORDER BY 6 DESC""",
            (cliente,rfc,cliente,rfc,cliente,rfc)).fetchall()


def guardar_fuente(config, periodo, paquetes, *, pedido=None, cantidad=None):
    with Catalogo(config.db_path) as cat:
        rfc_actual(cat.conn, periodo.cliente, periodo.rfc)
    paquetes = list(paquetes)
    if not paquetes and cantidad != 0:
        raise ValueError("Faltan paquetes.")
    datos = metadatos(paquetes, periodo)
    if cantidad is not None and cantidad != len(datos):
        raise ValueError("El conteo SAT no coincide. Se conserva la conciliación previa.")
    origen = "SAT" if pedido else "Importación local"
    fecha = datetime.now()
    destino = periodo.carpeta(config)
    for i, paquete in enumerate(paquetes):
        ext = "zip" if paquete.startswith(b"PK") else "txt"
        ruta = destino / f"Metadatos_{fecha:%Y%m%d_%H%M%S_%f}_{i}.{ext}"
        with ruta.open("xb") as salida:
            salida.write(paquete)
    with Catalogo(config.db_path) as cat, cat.conn as db:
        rfc_actual(db, periodo.cliente, periodo.rfc)
        solicitud = db.execute("SELECT fecha FROM cotejo_pedido WHERE " + CLAVE + " AND solicitud=?",
                               (*periodo.llave, pedido)).fetchone()
        completo = bool(pedido) and cantidad is not None and bool(solicitud) and solicitud[0][:7] > periodo.mes
        db.execute("INSERT OR REPLACE INTO cotejo_sat VALUES (?,?,?,?,?,?,?,?)",
                   (*periodo.llave, origen, fecha.isoformat(timespec="seconds"),
                    int(completo), json.dumps(datos, ensure_ascii=False)))
        db.execute("DELETE FROM cotejo_resultado WHERE " + CLAVE, periodo.llave)
        if pedido:
            finalizar(db, periodo, pedido, len(datos))


def _archivo(fila):
    if not fila["ruta"]:
        return "XML faltante"
    ruta = Path(fila["ruta"])
    try:
        if ruta.is_symlink() or not ruta.is_file():
            return "XML faltante"
        c = parse_comprobante(ruta)
        if ((fila["xml_sha256"] and fila["xml_sha256"] != c.xml_sha256)
                or (c.uuid or "").upper() != fila["uuid"].upper() or c.emisor_rfc != fila["emisor_rfc"]
                or c.receptor_rfc != fila["receptor_rfc"] or c.total != Decimal(fila["total"])
                or c.tipo_comprobante != fila["tipo_comprobante"] or c.moneda != fila["moneda"]
                or c.fecha.isoformat() != fila["fecha"]):
            return "XML dañado"
    except (CFDIParseError, ValueError, OSError, TypeError, InvalidOperation):
        return "XML dañado"
    return "" if fila["xml_sha256"] else "XML sin huella"


def contar(filas):
    """Las acciones son excluyentes. El estatus cancelado también puede tener un problema de archivo."""
    acciones = Counter(f["accion"] for f in filas)
    estados = Counter(f["estado"] for f in filas)
    return dict(
        recuperar=acciones["Recuperar"], revisar=acciones["Revisar"], sin_validar=acciones["Sin validar"],
        diferencias=len(filas) - acciones["Sin acción"],
        faltantes_vigentes=sum(faltante_vigente(f) for f in filas),
        danados=estados["XML dañado"], reales=sum(estados[e] for e in DIFERENCIAS_REALES),
        cancelados=sum(f["sat"] == "Cancelado" for f in filas),
        # El historial conserva todos los faltantes, incluidos los cancelados.
        faltan=sum(f.get("problema_xml", f["estado"]) in FALTAN and bool(f["sat"]) for f in filas),
    )


def comparar(config, periodo, *, registrar=True, recuperados=()):
    with Catalogo(config.db_path) as cat, cat.conn as db:
        db.row_factory = sqlite3.Row
        rfc_actual(db, periodo.cliente, periodo.rfc)
        fuente = db.execute("SELECT * FROM cotejo_sat WHERE " + CLAVE, periodo.llave).fetchone()
        sat = json.loads(fuente["datos"]) if fuente else {}
        campo = "emisor_rfc" if periodo.direccion == "Emitidos" else "receptor_rfc"
        locales = {r["uuid"].upper(): r for r in db.execute(f"""SELECT c.* FROM comprobantes c
            JOIN comprobantes_clientes a ON a.uuid=c.uuid WHERE a.cliente=? AND c.{campo}=?
            AND c.fecha LIKE ?""", (periodo.cliente, periodo.rfc, periodo.mes + "-%"))}
        anteriores = {r[0] for r in db.execute(
            "SELECT uuid FROM cotejo_recuperado WHERE " + CLAVE, periodo.llave)}
        estados = validaciones(db, periodo.cliente, periodo.rfc)
        filas = []
        for uuid in sorted(sat.keys() | locales.keys()):
            m = sat.get(uuid, {})
            local = locales.get(uuid)
            l = dict(local) if local else {}
            if l:
                l["estatus"] = estado_efectivo(l, estados)
            problema = _archivo(l) if l else "XML faltante"
            estado, accion, motivo = clasificar(m, l, problema, fuente is not None)
            if l and m and not problema:
                # Conservar el conflicto local incluso si la cancelación prudente
                # coincide con los metadatos del mismo corte.
                fuentes = [(local["estatus"], local["estatus_fecha"] or ""),
                           estados.get(uuid, (None, "")), (m["sat"], fuente["fecha"])]
                corte = max(fecha for valor, fecha in fuentes if valor)
                if {valor for valor, fecha in fuentes if fecha == corte} >= {"Vigente", "Cancelado"}:
                    estado, accion, motivo = "Estatus diferente", "Revisar", "Vigencia contradictoria en el mismo corte"
            filas.append(dict(uuid=uuid, problema_xml=problema, estado=estado, accion=accion, motivo=motivo, direccion=periodo.direccion,
                fecha=m.get("fecha", l.get("fecha")), emisor=m.get("emisor", l.get("emisor_rfc")),
                receptor=m.get("receptor", l.get("receptor_rfc")), tipo=m.get("tipo", l.get("tipo_comprobante")),
                emisor_nombre=m.get("nombre_emisor", l.get("emisor_nombre")),
                receptor_nombre=m.get("nombre_receptor", l.get("receptor_nombre")),
                serie=l.get("serie"), folio=l.get("folio"), sat=m.get("sat"), local=l.get("estatus"),
                monto=m.get("monto"), total=l.get("total"), moneda=m.get("moneda") or l.get("moneda") or "Sin identificar",
                moneda_sat=m.get("moneda"), moneda_local=l.get("moneda"), baja=m.get("baja"), ruta=l.get("ruta"),
                recuperado=(uuid in recuperados or uuid in anteriores) and bool(l) and not problema))
        conteos = contar(filas)
        dif = conteos["diferencias"]
        origen = fuente["origen"] if fuente else "Sin metadatos"
        if registrar:
            db.execute("BEGIN IMMEDIATE")
            rfc_actual(db, periodo.cliente, periodo.rfc)
            # Un folio agotado no bloquea un mes ya cubierto por otra descarga.
            # Conservar su estado original y nunca retirar solicitudes en curso.
            if not dif and fuente and fuente["completo"] and origen == "SAT":
                agotado = db.execute("SELECT solicitud,objetivos FROM cotejo_pedido WHERE " + CLAVE +
                    " AND tipo='CFDI' AND estado='Error · SAT 5008'", periodo.llave).fetchone()
                if agotado and agotado[0]:
                    objetivos = set(json.loads(agotado[1] or "[]"))
                    verificados = {f["uuid"] for f in filas if f["sat"] and f["ruta"] and not f["problema_xml"]}
                    if objetivos and objetivos <= verificados:
                        args = (*periodo.llave, agotado[0])
                        db.execute("""INSERT OR IGNORE INTO cotejo_rechazo
                            SELECT cliente,rfc,periodo,direccion,tipo,solicitud,estado,fecha,solicitud
                            FROM cotejo_pedido WHERE """ + CLAVE + " AND solicitud=?", args)
                        db.execute("DELETE FROM cotejo_pedido WHERE " + CLAVE + " AND solicitud=?", args)
        pendientes = db.execute("SELECT tipo,estado FROM cotejo_pedido WHERE " + CLAVE, periodo.llave).fetchall()
        cierre = ("Pendiente SAT" if pendientes else "Sin conciliar" if not fuente else
                  "Pendientes" if dif else "Cobertura sin confirmar" if not fuente["completo"] else
                  "En curso" if periodo.mes >= date.today().isoformat()[:7] or fuente["fecha"][:7] <= periodo.mes
                  else "Conciliado")
        if registrar:
            nuevos = [f["uuid"] for f in filas if f["recuperado"] and f["uuid"] in recuperados]
            db.executemany("INSERT OR IGNORE INTO cotejo_recuperado VALUES (?,?,?,?,?)",
                           ((*periodo.llave, uuid) for uuid in nuevos))
            db.execute("DELETE FROM cotejo_resultado WHERE " + CLAVE, periodo.llave)
            db.executemany("INSERT INTO cotejo_resultado VALUES (?,?,?,?,?,?,?)",
                           ((*periodo.llave, f["uuid"], f["estado"], f["tipo"]) for f in filas))
            db.execute("""INSERT INTO cotejo_historial(cliente,rfc,periodo,direccion,fecha,origen,total,
                locales,faltantes,diferencias,cancelados,recuperados,cierre) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*periodo.llave, datetime.now().isoformat(timespec="seconds"), origen, len(sat),
                 len(locales), conteos["faltan"], dif, conteos["cancelados"], len(nuevos), cierre))
        return dict(filas=filas, sat=len(sat), locales=len(locales), **conteos,
                    cierre=cierre, origen=origen, fecha=fuente["fecha"] if fuente else "",
                    pendientes=[tuple(r) for r in pendientes], coincidencias=len(sat.keys() & locales.keys()))


def historial(config, cliente, rfc, anio):
    with Catalogo(config.db_path) as cat:
        rfc_actual(cat.conn, cliente, rfc)
        cat.conn.row_factory = sqlite3.Row
        return [dict(r) for r in cat.conn.execute("""SELECT * FROM cotejo_historial
            WHERE cliente=? AND rfc=? AND periodo LIKE ? ORDER BY id DESC""", (cliente,rfc,str(anio)+"-%"))]


def importes(filas):
    grupos = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for f in filas:
        if f["tipo"] == "P":
            continue
        for i, campo in enumerate(("monto", "total")):
            if f[campo] is not None:
                estado = f["sat"] if not i else f["local"] or f["sat"] or "Sin validar"
                moneda = f["moneda"] if not i else f.get("moneda_local") or f["moneda"]
                grupos[f["direccion"], f["tipo"], moneda, estado][i] += Decimal(f[campo])
    return [(*k, a, b, a-b) for k, (a,b) in sorted(grupos.items())]


CONTROL = {
    "periodo": "Periodo", "direccion": "Dirección",
    "importe_sat": "Importe SAT", "importe_local": "Importe ConXml", "diferencia": "Diferencia",
    "total": "CFDI SAT", "locales": "XML locales", "faltantes_vigentes": "Faltantes vigentes",
    "danados": "Dañados", "cancelados": "Cancelados", "reales": "Diferencias reales",
    "cierre": "Resultado", "fecha": "Metadatos guardados",
}


def resumen_anual(control):
    for mes in control:
        fila = {k: mes[k] for k in CONTROL if k in mes}
        grupos = [g for g in importes(mes["comprobantes"]) if g[1] == "I" and g[3] == "Vigente"]
        if len(grupos) == 1:
            _, _, moneda, _, sat, local, diferencia = grupos[0]
            fila.update(divisa=moneda, importe_local=local)
            if mes.get("fecha"):
                fila.update(importe_sat=sat, diferencia=diferencia)
        elif grupos:
            fila["varias_divisas"] = True
        if not mes.get("fecha") and fila["cierre"] != "Pendiente SAT":
            fila["cierre"] = "Sin metadatos"
        elif fila["cierre"] == "Pendientes":
            if mes["recuperar"]:
                fila["cierre"] = "XML faltantes o dañados" if mes["danados"] else "XML faltantes"
            elif mes["reales"]:
                fila["cierre"] = "Diferencias reales"
        yield fila


def desglose_importes(mes):
    filas = mes["comprobantes"]
    for _, tipo, moneda, estado, sat, local, diferencia in importes(filas):
        yield dict(tipo=tipo, estado=estado, divisa=moneda,
                   importe_sat=sat if mes.get("fecha") else None, importe_local=local,
                   diferencia=diferencia if mes.get("fecha") else None)
    pagos = Counter(f["sat"] or f["local"] or "Sin validar" for f in filas if f["tipo"] == "P")
    for estado, cantidad in sorted(pagos.items()):
        yield dict(tipo="P", estado=estado, pagos=cantidad)


def control_mensual(config, periodo, resumen):
    """Compara el ejercicio con el catálogo actual sin modificar el historial."""
    anio = periodo.mes[:4]
    args = (periodo.cliente, periodo.rfc, anio + "-%")
    with Catalogo(config.db_path, solo_lectura=True) as cat:
        rfc_actual(cat.conn, periodo.cliente, periodo.rfc)
        disponibles = set(map(tuple, cat.conn.execute("""
            SELECT periodo,direccion FROM cotejo_sat WHERE cliente=? AND rfc=? AND periodo LIKE ?
            UNION SELECT periodo,direccion FROM cotejo_pedido WHERE cliente=? AND rfc=? AND periodo LIKE ?
            UNION SELECT periodo,direccion FROM cotejo_historial WHERE cliente=? AND rfc=? AND periodo LIKE ?
        """, args * 3)))
        for direccion, campo in (("Emitidos", "emisor_rfc"), ("Recibidos", "receptor_rfc")):
            if direccion in resumen:
                disponibles.update((mes, direccion) for (mes,) in cat.conn.execute(f"""
                    SELECT DISTINCT substr(c.fecha, 1, 7) FROM comprobantes c
                    JOIN comprobantes_clientes a ON a.uuid=c.uuid
                    WHERE a.cliente=? AND c.{campo}=? AND c.fecha LIKE ?""", args))
    for i in range(1, 13):
        mes = f"{anio}-{i:02}"
        for direccion, actual in resumen.items():
            fila = dict(periodo=mes, direccion=direccion, cierre="Sin conciliar", comprobantes=[])
            if (mes, direccion) in disponibles:
                p = Periodo(periodo.cliente, periodo.rfc, mes, direccion)
                r = actual if mes == periodo.mes else comparar(config, p, registrar=False)
                fila.update(cierre=r["cierre"], locales=r["locales"], origen=r["origen"], fecha=r["fecha"],
                            comprobantes=r["filas"])
                if r["fecha"]:
                    fila.update(total=r["sat"], cancelados_sin_xml=sum(
                        f["sat"] == "Cancelado" and f["problema_xml"] == "XML faltante" for f in r["filas"]))
                    for k in ("faltantes_vigentes", "danados", "reales", "recuperar", "revisar", "cancelados"):
                        fila[k] = r[k]
            yield fila


def aviso(ruta, cliente, periodo=None, tipo=None, direccion=None):
    """Lectura breve para los otros módulos, siempre con el RFC activo."""
    if not cliente or not ruta or not Path(ruta).is_file():
        return None
    try:
        with Catalogo(Path(ruta), solo_lectura=True) as cat:
            rfc = rfc_actual(cat.conn, cliente)
            db = cat.conn
            db.row_factory = sqlite3.Row
            if not periodo:
                fila = db.execute("""SELECT periodo FROM (
                    SELECT periodo,fecha,id FROM cotejo_historial WHERE cliente=? AND rfc=?
                    UNION ALL SELECT periodo,fecha,0 FROM cotejo_pedido WHERE cliente=? AND rfc=?
                    ) ORDER BY fecha DESC,id DESC LIMIT 1""", (cliente, rfc, cliente, rfc)).fetchone()
                if not fila:
                    return None
                periodo = fila[0]
            args = [cliente, rfc, periodo]
            where = "cliente=? AND rfc=? AND periodo=?"
            if direccion:
                where += " AND direccion=?"
                args.append(direccion)
            pendientes = db.execute("SELECT COUNT(*) FROM cotejo_pedido WHERE "+where, args).fetchone()[0]
            if not db.execute("SELECT 1 FROM cotejo_historial WHERE "+where, args).fetchone() and not pendientes:
                return None
            if tipo:
                where += " AND tipo=?"
                args.append(tipo)
            # Los resultados anteriores guardaban los cancelados sin archivo como faltantes.
            n = db.execute("""SELECT COUNT(*) FROM cotejo_resultado r WHERE """ + where + """
                AND estado NOT IN ('Conciliado','Cancelado')
                AND (r.direccion,r.uuid) NOT IN (
                    SELECT s.direccion,j.key FROM cotejo_sat s, json_each(s.datos) j
                    WHERE s.cliente=? AND s.rfc=? AND s.periodo=?
                    AND json_extract(j.value,'$.sat')='Cancelado')""", args + args[:3]).fetchone()[0]
            return periodo, n, pendientes
    except (ValueError, sqlite3.Error):
        return None


CAMPOS = {"accion":"Acción", "estado":"Resultado", "sat":"Estado SAT", "motivo":"Detalle", "direccion":"Dirección", "tipo":"Tipo", "fecha":"Emisión",
          "emisor_nombre":"Emisor", "emisor":"RFC emisor", "receptor_nombre":"Receptor",
          "receptor":"RFC receptor", "monto":"Total SAT", "total":"Total local", "moneda":"Moneda",
          "local":"Estado previo", "baja":"Cancelación", "uuid":"UUID",
          "serie":"Serie", "folio":"Folio", "ruta":"Archivo"}
HIST = {"periodo":"Periodo", "direccion":"Dirección", "cierre":"Revisión", "total":"SAT",
        "locales":"Locales", "faltantes":"Faltantes y dañados SAT", "diferencias":"Pendientes totales",
        "cancelados":"Cancelados", "recuperados":"Recuperados", "fecha":"Fecha de revisión", "origen":"Fuente"}
TOTALES = ("Dirección", "Tipo", "Moneda", "Estado", "SAT", "ConXml", "Diferencia")


def exportar(ruta, periodo, filas, historia, resumen, *, solo_pendientes=False):
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.cell import WriteOnlyCell
    wb = Workbook(write_only=True)

    def hoja(titulo, columnas, valores):
        ws = wb.create_sheet(titulo)
        ws.freeze_panes = "A2"
        for i, nombre in enumerate(columnas, 1):
            ws.column_dimensions[get_column_letter(i)].width = 48 if nombre == "Detalle" else 40 if nombre in ("UUID","Archivo","Emisor","Receptor") else 21
        def linea(vals, cabecera=False):
            celdas = []
            for v in vals:
                celda = WriteOnlyCell(ws, value=v)
                if isinstance(v, str):
                    celda.data_type = "s"
                if cabecera:
                    celda.font = Font(bold=True, color="FFFFFF")
                    celda.fill = PatternFill("solid", fgColor="243966")
                elif isinstance(v, Decimal):
                    celda.number_format = '#,##0.00####'
                elif v in ("Recuperar", "Revisar"):
                    celda.fill = PatternFill("solid", fgColor="FFF0C2" if v == "Recuperar" else "FADBD8")
                elif isinstance(v, str) and v in FALTAN | OK:
                    celda.fill = PatternFill("solid", fgColor="D6F5E7" if v in OK else "FFE4D7")
                celdas.append(celda)
            ws.append(celdas)
        linea(columnas, True)
        n = 1
        for vals in valores:
            linea(vals)
            n += 1
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columnas))}{n}"

    conteos = {"sat":"SAT", "locales":"Locales", "faltantes_vigentes":"Faltantes vigentes",
               "danados":"XML dañados", "cancelados":"Cancelados", "reales":"Diferencias reales",
               "recuperar":"Recuperar", "revisar":"Revisar", "sin_validar":"Sin validar",
               "diferencias":"Pendientes totales"}
    def resumen_exportado():
        for d, r in resumen.items():
            datos = r
            if solo_pendientes:
                detalle = [f for f in filas if f["direccion"] == d]
                datos = dict(contar(detalle), sat=sum(bool(f["sat"]) for f in detalle),
                             locales=sum(f["total"] is not None for f in detalle))
            yield (periodo.rfc, periodo.mes, d, r["cierre"], *(datos[k] for k in conteos), r["origen"], r["fecha"])

    hoja("Resumen", ("RFC","Periodo","Dirección","Cierre del periodo",*conteos.values(),"Fuente","Fecha fuente"),
         resumen_exportado())
    hoja("Importes", TOTALES, importes(filas))
    for nombre, filtro in (("Conciliación", lambda f: True), ("Emitidos", lambda f:f["direccion"]=="Emitidos"),
            ("Recibidos", lambda f:f["direccion"]=="Recibidos"), ("Faltantes vigentes", faltante_vigente),
            ("XML dañados", lambda f:f["estado"] == "XML dañado"),
            ("Diferencias reales", lambda f:f["estado"] in DIFERENCIAS_REALES),
            ("Recuperar", recuperable), ("Revisar", lambda f:f["accion"] == "Revisar"),
            ("Cancelados", lambda f:f["sat"]=="Cancelado"), ("Pendientes", lambda f:f["estado"] not in OK),
            ("Recuperados", lambda f:f["recuperado"])):
        hoja(nombre, list(CAMPOS.values()), ([Decimal(f[k]) if k in ("monto","total") and f[k] is not None
              else f[k] for k in CAMPOS] for f in filas if filtro(f)))
    hoja("Historial", list(HIST.values()), ([h.get(k) for k in HIST] for h in historia))
    wb.save(ruta)
