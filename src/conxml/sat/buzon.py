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


def registrar(db, cliente, rfc, notificaciones=None, comunicados=None, *, asistido=False):
    """Un par nulo representa un intento sin lectura completa."""
    if (notificaciones, comunicados) != (None, None):
        for valor in (notificaciones, comunicados):
            if type(valor) is not int or not 0 <= valor <= 999999:
                raise ValueError("Indica ambas cantidades con enteros de 0 a 999999.")
    db.execute('SAVEPOINT registrar_buzon')
    try:
        preparar(db)
        actual = rfc_actual(db, cliente, rfc)
        db.execute("""INSERT INTO buzon_revisiones
            (cliente,rfc,fecha,origen,notificaciones,comunicados)
            VALUES (?,?,?,?,?,?)""",
            (cliente, actual, datetime.now(timezone.utc).isoformat(), "Asistida" if asistido else "Manual", notificaciones, comunicados))
    except Exception:
        db.execute("ROLLBACK TO registrar_buzon")
        raise
    finally:
        db.execute("RELEASE registrar_buzon")


def historial(db, cliente, rfc):
    preparar(db)
    actual = rfc_actual(db, cliente, rfc)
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
