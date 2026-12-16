from decimal import Decimal
from pathlib import Path

import pytest

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.diot import Proveedor, archivo, generar


def test_periodo_pago_y_campos(tmp_path):
    db = tmp_path / "catalogo.db"
    carpeta = tmp_path / "xml"
    carpeta.mkdir()
    origen = Path(__file__).parent / "fixtures"
    factura = (origen / "ingreso_iva.xml").read_text().replace("2024-", "2026-")
    (carpeta / "pue.xml").write_text(factura)
    (carpeta / "ppd.xml").write_text(factura.replace("PUE", "PPD").replace("123E4567", "223E4567"))
    rep = (origen / "pago_rep_basico.xml").read_text().replace('FechaPago="2024-', 'FechaPago="2026-')
    (carpeta / "rep.xml").write_text(rep.replace("123E4567", "223E4567").replace("</pago20:Pago>", """
    <pago20:ImpuestosP><pago20:TrasladosP>
    <pago20:TrasladoP BaseP="150" ImpuestoP="002" TipoFactorP="Tasa" TasaOCuotaP="0.16" ImporteP="24"/>
    </pago20:TrasladosP></pago20:ImpuestosP></pago20:Pago>"""))
    with Catalogo(db) as cat:
        cat.crear_cliente("1", "Demo", "ABC010101AA1")
        for ruta in carpeta.glob("*.xml"):
            ruta.write_text(ruta.read_text().replace("XAXX010101000", "ABC010101AA1"))
        importar_carpeta(cat, carpeta, "1")
    _, (p,), _ = generar(db, "1", "2026-02")
    assert p.entero(12) == 1150, p.notas
    assert p.entero(22) == 184
    with pytest.raises(ValueError):
        archivo([p])
    p.operacion, p.efectos = "03", "01"
    p.revisado = True
    campos = archivo([p]).decode().split("|")
    assert len(campos) == 54
    assert campos[:7] == ["04", "03", "EKU9003173C9", "", "", "", ""]
    assert (campos[11], campos[21], campos[53]) == ("1150", "184", "01")
    with Catalogo(db) as cat:
        cat.conn.execute("UPDATE comprobantes SET estatus='Cancelado' WHERE metodo_pago='PUE'")
        cat.commit()
    _, (p,), n = generar(db, "1", "2026-02")
    assert (n, p.entero(12)) == (1, 150)
    assert not generar(db, "1", "2026-03")[1]


def test_validacion_y_redondeo():
    p = Proveedor("ABC010101AA1", "", "02", "02", {12: Decimal("15.50"), 13: Decimal("20")})
    with pytest.raises(ValueError):
        archivo([p])
    p.montos.pop(13)
    assert archivo([p]).split(b"|")[11] == b"16"
    with pytest.raises(ValueError):
        archivo([p, p])


def test_extranjero_global():
    extranjero = Proveedor("", "Empresa", "07", "01", {14: Decimal("500")},
                           tercero="05", identificacion="AB123", pais="USA")
    global_ = Proveedor("", "", "87", "02", {51: Decimal("250")}, tercero="15")
    filas = archivo([extranjero, global_]).decode().splitlines()
    assert filas[0].startswith("05|07||AB123|Empresa|USA||")
    assert filas[1].startswith("15|87|XAXX010101000|||||")
    assert all(len(f.split("|")) == 54 for f in filas)
    extranjero.pais = "ZZZ"
    with pytest.raises(ValueError):
        archivo([extranjero])


def test_no_objeto_y_retencion(tmp_path):
    from conxml.diot import _leer
    ruta = tmp_path / "f.xml"
    factura = (Path(__file__).parent / "fixtures/ingreso_iva.xml").read_text()
    c = dict(ruta=str(ruta), uuid="123E4567-E89B-12D3-A456-426614174000",
             emisor_rfc="EKU9003173C9", receptor_rfc="XAXX010101000", tipo_comprobante="I")
    ruta.write_text(factura.replace('ObjetoImp="02"', 'ObjetoImp="01" Descuento="150"'))
    p = _leer(c, "2024-02", {}, {})
    assert p.montos == {52: Decimal(850)}
    p.operacion, p.efectos = "02", "01"
    with pytest.raises(ValueError, match="avisos"):
        archivo([p])
    p.revisado = True
    assert archivo([p]).split(b"|")[51] == b"850"
    ruta.write_text(factura.replace("</cfdi:Conceptos>", """
        <cfdi:Concepto ObjetoImp="01" Importe="45"/></cfdi:Conceptos>""").replace(
        '<cfdi:Impuestos TotalImpuestosTrasladados="160.00">', """
        <cfdi:Impuestos><cfdi:Retenciones>
        <cfdi:Retencion Impuesto="002" Importe="106.67"/></cfdi:Retenciones>"""))
    p = _leer(c, "2024-02", {}, {})
    assert p.montos[22] == Decimal("53.33")
    assert p.montos[48] == Decimal("106.67")
    assert p.montos[52] == Decimal(45)


def test_conciliacion_pue_rep(tmp_path):
    db = tmp_path / "catalogo.db"
    carpeta = tmp_path / "xml"
    carpeta.mkdir()
    origen = Path(__file__).parent / "fixtures"
    factura = (origen / "ingreso_iva.xml").read_text()
    (carpeta / "pue.xml").write_text(factura)
    rep = (origen / "pago_rep_basico.xml").read_text().replace("</pago20:Pago>", """
    <pago20:ImpuestosP><pago20:TrasladosP>
    <pago20:TrasladoP BaseP="1000" ImpuestoP="002" TipoFactorP="Tasa" TasaOCuotaP="0.16" ImporteP="160"/>
    </pago20:TrasladosP></pago20:ImpuestosP></pago20:Pago>""")
    (carpeta / "rep.xml").write_text(rep)
    with Catalogo(db) as cat:
        cat.crear_cliente("1", "Demo", "ABC010101AA1")
        for ruta in carpeta.glob("*.xml"):
            ruta.write_text(ruta.read_text().replace("XAXX010101000", "ABC010101AA1"))
        importar_carpeta(cat, carpeta, "1")
    _, (p,), _ = generar(db, "1", "2024-02")
    assert p.entero(12) == 1000
    assert any("PUE con complemento" in a for a in p.avisos)
    with Catalogo(db) as cat:
        cat.conn.execute("UPDATE comprobantes SET estatus='Cancelado' WHERE tipo_comprobante='I'")
        cat.commit()
    _, (p,), _ = generar(db, "1", "2024-02")
    assert not p.montos
    assert any("cancelada" in a for a in p.avisos)


def test_referencia_faltante_y_parcialidad_duplicada():
    from lxml import etree
    from collections import Counter
    from conxml.diot import _validar_pago
    pago = etree.fromstring(b'<Pago><DoctoRelacionado IdDocumento="abc" NumParcialidad="2"/></Pago>')
    referencias = Counter({("ABC", 1): 1, ("ABC", 2): 1})
    assert "no localizada" in _validar_pago(pago, {}, {}, referencias)[0]
    referencias["ABC", 2] += 1
    with pytest.raises(ValueError, match="repetida"):
        _validar_pago(pago, {}, {}, referencias)
