"""Bitácora local del Buzón. Abrir el portal nunca constituye una revisión."""
from datetime import datetime, timezone

from conxml.pertenencia import rfc_actual

PORTAL = "https://www.sat.gob.mx/minisitio/BuzonTributario/index.html"


def preparar(db):
    db.execute("""CREATE TABLE IF NOT EXISTS buzon_revisiones (
        id INTEGER PRIMARY KEY, cliente TEXT NOT NULL, rfc TEXT NOT NULL,
        fecha TEXT NOT NULL, origen TEXT NOT NULL, notificaciones INTEGER, comunicados INTEGER,
        CHECK ((notificaciones IS NULL AND comunicados IS NULL) OR
               (notificaciones IS NOT NULL AND comunicados IS NOT NULL
                AND notificaciones >= 0 AND comunicados >= 0)))""")
    db.execute("""CREATE INDEX IF NOT EXISTS buzon_por_cliente
                  ON buzon_revisiones(cliente,rfc,id)""")
    db.execute("""CREATE TABLE IF NOT EXISTS buzon_eventos (
        revision INTEGER PRIMARY KEY REFERENCES buzon_revisiones(id),
        detalle TEXT NOT NULL, aviso TEXT NOT NULL, visto INTEGER NOT NULL DEFAULT 0,
        parcial_n INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS buzon_diario (
        dia TEXT, cliente TEXT, rfc TEXT, PRIMARY KEY(dia,cliente,rfc))""")


def registrar(db, cliente, rfc, notificaciones=None, comunicados=None, *, asistido=False,
              origen=None, detalle="", parcial_n=None):
    """Un par nulo representa un intento sin lectura completa."""
    if parcial_n is not None and (type(parcial_n) is not int or not 0 <= parcial_n <= 999999
                                  or (notificaciones, comunicados) != (None, None)):
        raise ValueError("Lectura parcial inválida.")
    if (notificaciones, comunicados) != (None, None):
        for valor in (notificaciones, comunicados):
            if type(valor) is not int or not 0 <= valor <= 999999:
                raise ValueError("Indica ambas cantidades con enteros de 0 a 999999.")
    db.execute('SAVEPOINT registrar_buzon')
    try:
        preparar(db)
        actual = rfc_actual(db, cliente, rfc)
        previo = db.execute("""SELECT coalesce(e.parcial_n,r.notificaciones) FROM buzon_revisiones r
            LEFT JOIN buzon_eventos e ON e.revision=r.id WHERE cliente=? AND rfc=?
            AND coalesce(e.parcial_n,r.notificaciones) IS NOT NULL ORDER BY r.id DESC LIMIT 1""",
            (cliente, actual)).fetchone()
        completa = db.execute("""SELECT comunicados FROM buzon_revisiones
            WHERE cliente=? AND rfc=? AND comunicados IS NOT NULL ORDER BY id DESC LIMIT 1""",
            (cliente, actual)).fetchone()
        cambios = []
        for valor, anterior, tipo in ((notificaciones if parcial_n is None else parcial_n, previo, "notif."),
                                     (comunicados, completa, "comun.")):
            if valor and anterior is None:
                cambios.append(f"{valor} {tipo} iniciales")
            elif valor and valor > anterior[0]:
                cambios.append(f"+{valor - anterior[0]} {tipo}")
        if parcial_n is not None:
            ultima = db.execute("""SELECT e.parcial_n FROM buzon_revisiones r
                LEFT JOIN buzon_eventos e ON e.revision=r.id WHERE cliente=? AND rfc=?
                ORDER BY r.id DESC LIMIT 1""", (cliente, actual)).fetchone()
            if not ultima or ultima[0] is None:
                cambios.append("Comunicados sin verificar")
        aviso = " · ".join(cambios)
        cur = db.execute("""INSERT INTO buzon_revisiones
            (cliente,rfc,fecha,origen,notificaciones,comunicados)
            VALUES (?,?,?,?,?,?)""",
            (cliente, actual, datetime.now(timezone.utc).isoformat(), origen or ("Asistida" if asistido else "Manual"),
             notificaciones, comunicados))
        db.execute("INSERT INTO buzon_eventos(revision,detalle,aviso,parcial_n) VALUES (?,?,?,?)",
                   (cur.lastrowid, detalle, aviso, parcial_n))
        return aviso
    except Exception:
        db.execute("ROLLBACK TO registrar_buzon")
        raise
    finally:
        db.execute("RELEASE registrar_buzon")


def historial(db, cliente, rfc, *, completo=False):
    preparar(db)
    actual = rfc_actual(db, cliente, rfc)
    if completo:
        return db.execute("""SELECT r.fecha,r.origen,r.notificaciones,r.comunicados,e.detalle,e.aviso,e.parcial_n
            FROM buzon_revisiones r LEFT JOIN buzon_eventos e ON e.revision=r.id
            WHERE r.cliente=? AND r.rfc=? ORDER BY r.id DESC""", (cliente, actual)).fetchall()
    return db.execute("""SELECT fecha,origen,notificaciones,comunicados
        FROM buzon_revisiones WHERE cliente=? AND rfc=? ORDER BY id DESC""",
        (cliente, actual)).fetchall()


def panel(db):
    preparar(db)
    return db.execute("""SELECT c.clave,c.nombre,upper(trim(c.rfc)),v.fecha,
        v.notificaciones,v.comunicados,u.fecha, u.id IS NOT v.id
        FROM clientes c
        LEFT JOIN buzon_revisiones u ON u.id=(
            SELECT max(id) FROM buzon_revisiones WHERE cliente=c.clave AND rfc=upper(trim(c.rfc)))
        LEFT JOIN buzon_revisiones v ON v.id=(
            SELECT max(id) FROM buzon_revisiones WHERE cliente=c.clave AND rfc=upper(trim(c.rfc))
            AND notificaciones IS NOT NULL)
        WHERE c.activo=1 ORDER BY coalesce(v.notificaciones,0) DESC,
        coalesce(v.comunicados,0) DESC,c.nombre,c.clave""").fetchall()


def resumen_eventos(db):
    """Último diagnóstico y aumentos aún no reconocidos por ficha vigente."""
    preparar(db)
    return {(r[0], r[1]): tuple(r[2:]) for r in db.execute("""
        SELECT r.cliente,r.rfc,r.origen,e.detalle,e.parcial_n,
            (SELECT count(*) FROM buzon_revisiones p JOIN buzon_eventos a ON a.revision=p.id
             WHERE p.cliente=r.cliente AND p.rfc=r.rfc AND a.aviso<>'' AND a.visto=0)
        FROM buzon_revisiones r LEFT JOIN buzon_eventos e ON e.revision=r.id
        JOIN clientes c ON c.clave=r.cliente AND upper(trim(c.rfc))=r.rfc AND c.activo=1
        WHERE r.id=(SELECT max(id) FROM buzon_revisiones WHERE cliente=r.cliente AND rfc=r.rfc)
    """)}


def alertas(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='buzon_eventos'").fetchone():
        return []
    return db.execute("""SELECT r.id,c.nombre,r.rfc,r.fecha,e.aviso,r.origen
        FROM buzon_eventos e JOIN buzon_revisiones r ON e.revision=r.id
        JOIN clientes c ON c.clave=r.cliente AND upper(trim(c.rfc))=r.rfc AND c.activo=1
        WHERE e.visto=0 AND e.aviso<>'' ORDER BY r.id DESC""").fetchall()


def reconocer(db, ids):
    with db:
        db.executemany("UPDATE buzon_eventos SET visto=1 WHERE revision=?", [(i,) for i in ids])
