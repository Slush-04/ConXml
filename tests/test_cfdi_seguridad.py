from pathlib import Path

import pytest

from conxml.cfdi.nomina import parse_nomina
from conxml.cfdi.pagos import parse_pagos
from conxml.cfdi.parser import CFDIParseError, parse_comprobante


@pytest.mark.parametrize("codificacion", ["utf-8", "utf-16"])
def test_rechaza_doctype_en_archivo_y_memoria(tmp_path, codificacion):
    ruta = tmp_path / "cfdi.xml"
    datos = ('<!DOCTYPE Comprobante><Comprobante Version="4.0"/>').encode(codificacion)
    ruta.write_bytes(datos)
    for contenido in (None, datos):
        with pytest.raises(CFDIParseError, match="DOCTYPE"):
            parse_comprobante(ruta, contenido=contenido)


@pytest.mark.parametrize("leer", [parse_pagos, parse_nomina])
def test_complemento_aplica_misma_politica_al_releer(tmp_path, leer):
    ruta = tmp_path / "cfdi.xml"
    ruta.write_bytes((Path(__file__).parent / "fixtures/ingreso_iva.xml").read_bytes())
    comprobante = parse_comprobante(ruta)
    ruta.write_text('<!DOCTYPE Comprobante><Comprobante Version="4.0"/>', encoding="utf-8")
    with pytest.raises(CFDIParseError, match="DOCTYPE"):
        leer(comprobante)
