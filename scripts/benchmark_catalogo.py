"""Ejecutar desde la raíz con PYTHONPATH=src python scripts/benchmark_catalogo.py.

Medianas de tres catálogos temporales independientes. La preparación de XML
y la selección de bóveda quedan fuera del cronómetro. Mide el lector sin Tk.
"""
import argparse
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID

from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpeta
from conxml.catalog.visor import ConsultaVisor, LectorVisor, TAM_PAGINA
from conxml.cfdi import parse_comprobante


def medir(cantidad):
    plantilla = Path(__file__).resolve().parents[1] / "tests/fixtures/ingreso_iva.xml"
    original = parse_comprobante(plantilla).uuid
    texto = plantilla.read_text(encoding="utf-8")
    tiempos = {}
    with TemporaryDirectory(prefix="conxml-bench-") as tmp:
        carpeta = Path(tmp) / "xml"
        carpeta.mkdir()
        for i in range(1, cantidad + 1):
            xml = texto.replace(original, str(UUID(int=i)).upper())
            (carpeta / f"{i:08}.xml").write_text(xml, encoding="utf-8")

        with Catalogo(Path(tmp) / "cat.db") as cat:
            cat.asegurar_cliente("A", "Prueba", "EKU9003173C9")
            for etapa, nuevos in (("importar", cantidad), ("reimportar", 0)):
                cambios = cat.conn.total_changes
                inicio = perf_counter()
                res = importar_carpeta(cat, carpeta, "A")
                tiempos[etapa] = perf_counter() - inicio
                if (res.procesados, res.insertados, res.omitidos, res.errores) != (
                    cantidad, nuevos, cantidad - nuevos, 0
                ) or cat.contar("comprobantes") != cantidad:
                    raise RuntimeError(f"{etapa}: conteos incorrectos, {res.detalle_errores[:1]}")
                if not nuevos and cat.conn.total_changes != cambios:
                    raise RuntimeError("La reimportación hizo escrituras")

            cat.guardar_seleccion_boveda("A", res.uuids)
            lector = LectorVisor(cat, ConsultaVisor("A", "cfdi40"))
            inicio = perf_counter()
            primera = lector.pagina()
            tiempos["primera_con_resumen"] = perf_counter() - inicio
            indice = (cantidad - 1) // TAM_PAGINA
            inicio = perf_counter()
            ultima = lector.pagina(indice, anterior=primera)
            tiempos["ultima_reutilizando_resumen"] = perf_counter() - inicio
            if (primera.total != cantidad or len(primera.filas) != min(cantidad, TAM_PAGINA)
                    or ultima.pagina != indice or len(ultima.filas) != cantidad - indice * TAM_PAGINA):
                raise RuntimeError("Paginación incorrecta")
    return tiempos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cantidad", type=int, default=1000)
    parser.add_argument("--repeticiones", type=int, default=3)
    args = parser.parse_args()
    if min(args.cantidad, args.repeticiones) < 1:
        parser.error("Los parámetros deben ser positivos")
    series = [medir(args.cantidad) for _ in range(args.repeticiones)]
    tiempos = {k: median(s[k] for s in series) for k in series[0]}
    print(json.dumps({
        "sistema": platform.system(), "arquitectura": platform.machine(),
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        **vars(args),
        "medianas_ms": {k: round(v * 1000, 2) for k, v in tiempos.items()},
        "xml_por_segundo": round(args.cantidad / tiempos["importar"], 1),
    }, indent=2))


if __name__ == "__main__":
    main()
