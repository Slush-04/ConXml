"""Dos fases de QA. La primera crea solo datos ficticios en una carpeta nueva."""
import hashlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from openpyxl import load_workbook

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.cfdi import CFDIParseError, parse_comprobante
from conxml.conciliacion import comparar, Periodo
from conxml.diot import generar
from conxml.visor_fiscal import leer
from conxml.export.listado import exportar_listado

RFC = "ABC010101AA1"
UUID = "123E4567-E89B-12D3-A456-426614174000"
MES = "2024-02"
PERIODO = Periodo("demo", RFC, MES, "Recibidos")


def crear_lote(lote):
    lote.mkdir(parents=True)
    for nombre in ("ingreso_iva", "egreso_nota_credito", "pago_rep_basico"):
        xml = Path("tests/fixtures", nombre + ".xml").read_text(encoding="utf-8")
        xml = xml.replace("XAXX010101000", RFC).replace("cfdi:Relacionado ", "cfdi:CfdiRelacionado ")
        if nombre == "pago_rep_basico":
            # Otra factura y mes, para no desplazar del cálculo el ingreso PUE.
            xml = xml.replace(UUID, "5A6B7C8D-9E0F-4A1B-8C2D-3E4F5A6B7C8D").replace("2024-02-", "2024-05-")
        (lote / (nombre + ".xml")).write_text(xml, encoding="utf-8", newline="\r\n")


def datos(cat):
    tablas = ["comprobantes_clientes", "pagos", "doctos_relacionados", "seleccion_boveda"]
    filas = {t: [tuple(f) for f in cat.conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in tablas}
    filas["cfdi"] = [tuple(f) for f in cat.conn.execute(
        "SELECT uuid, fecha, subtotal, total, estatus, estatus_fecha FROM comprobantes ORDER BY uuid")]
    return json.dumps(filas, sort_keys=True)


def ejecutar(carpeta, anterior):
    assert __debug__
    if os.name == "nt" and not anterior:
        assert getattr(sys, "frozen", False), "El segundo paso requiere el ejecutable de prueba"
    lote = carpeta / "Bóveda [año] con espacios"
    db = carpeta / "catálogo.sqlite"
    prueba = carpeta / "registros.json"
    factura = lote / "ingreso_iva.xml"
    if anterior:
        crear_lote(lote)
    else:
        assert prueba.is_file() and db.is_file()
    original = factura.read_bytes()
    invalido = original.replace(b' Total="1160.00"', b' Total="abc"')
    assert original != invalido and b"\r\n" in original
    with Catalogo(db) as cat:
        assert cat.conn.execute("PRAGMA user_version").fetchone()[0] == (1 if anterior else 2)
        if anterior:
            cat.crear_cliente("demo", "Recepción", RFC)
            cat.crear_cliente("otro", "Emisión", "EKU9003173C9")
        else:
            assert datos(cat) == prueba.read_text(encoding="utf-8")
            assert not cat.conn.execute("SELECT count(xml_sha256) FROM comprobantes").fetchone()[0]
        for clave in ("demo", "otro"):
            resultado = importar_carpeta(cat, lote, clave)
            assert not resultado.errores and cat.contar_consulta(clave) == 3
            if not anterior:
                assert resultado.omitidos == 3
        if anterior:
            cat.guardar_seleccion_boveda("demo", [UUID])
            cat.conn.execute("UPDATE comprobantes SET estatus='Vigente', estatus_fecha='2024-03-01'")
            cat.commit()
            prueba.write_text(datos(cat), encoding="utf-8")
        else:
            assert datos(cat) == prueba.read_text(encoding="utf-8")
            assert all(f["xml_sha256"] == hashlib.sha256(Path(f["ruta"]).read_bytes()).hexdigest()
                       for f in cat.consulta())
        assert cat.contar("pagos") == cat.contar("doctos_relacionados") == 1
        assert cat.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not cat.conn.execute("PRAGMA foreign_key_check").fetchall()
        print("QA: catalogo, dos clientes, tres CFDI, pago, seleccion e integridad correctos")
        try:
            c = parse_comprobante("invalido.xml", contenido=invalido)
            assert anterior and c.total == 0
        except CFDIParseError as exc:
            assert not anterior and "Total" in str(exc)
        assert parse_comprobante(lote / "pago_rep_basico.xml").total == 0
        print("QA: Total invalido", "aceptado como cero" if anterior else "rechazado, REP cero valido")
        libro = load_workbook(exportar_listado(cat, carpeta / "reporte.xlsx", cliente="demo", tipos=("E",)))
        try:
            relacion = libro["Listado"]["E2"].value
            esperado = UUID + ", 5A6B7C8D-9E0F-4A1B-8C2D-3E4F5A6B7C8D"
            assert relacion == (None if anterior else esperado)
        finally:
            libro.close()
        print("QA: UUID relacionados en Excel", 0 if anterior else 2)
        cat.conn.execute("INSERT INTO cotejo_validacion VALUES (?,?,?,?,?)",
                         ("demo", RFC, UUID, "Cancelado", "2024-03-02"))
        cat.commit()
        try:
            _, ps, n = generar(db, "demo", MES)
            if anterior:
                assert n == 0 and ps[0].entero(12) == 1000
            else:
                assert n == 1 and not ps
                assert leer(db, "demo", RFC, 2024, "Recibidas")[0][0]["sat"] == "Cancelado"
            print("QA: cancelados excluidos en DIOT", n)
        finally:
            cat.conn.execute("DELETE FROM cotejo_validacion WHERE cliente='demo' AND uuid=?", (UUID,))
            cat.commit()
    try:
        factura.write_bytes(original.replace(b'Base="1000.00"', b'Base="2000.00"'))
        _, (p,), _ = generar(db, "demo", MES)
        fila = comparar(SimpleNamespace(db_path=db), PERIODO, registrar=False)["filas"][0]
        if anterior:
            assert p.entero(12) == 2000 and not fila["problema_xml"]
        else:
            assert not p.montos and any(UUID in aviso for aviso in p.avisos)
            assert fila["problema_xml"] == "XML dañado"
        print("QA: base modificada", "sumada" if anterior else "detectada y excluida")
    finally:
        factura.write_bytes(original)
    _, (p,), _ = generar(db, "demo", MES)
    assert (p.entero(12), p.entero(22)) == (1000, 160)
    print("QA: original recuperado, base 1000 e IVA 160")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[1] not in ("crear", "verificar"):
        raise SystemExit("Se requiere crear o verificar y una carpeta temporal, sin optimizacion")
    ejecutar(Path(sys.argv[2]), sys.argv[1] == "crear")
