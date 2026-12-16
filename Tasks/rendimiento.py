"""Medición local reproducible. Ejecutar desde la raíz con el entorno del proyecto."""
from pathlib import Path
from runpy import run_path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from conxml.catalog.db import Catalogo
from conxml.catalog.visor import ConsultaVisor, LectorVisor


def medir():
    poblar = run_path("tests/test_visor_sql.py")["poblar"]
    with TemporaryDirectory() as directorio, Catalogo(Path(directorio) / "local.db") as cat:
        poblar(cat, 50000)
        for cliente, total in (("A", 50000), ("B", 1)):
            tiempos = []
            for _ in range(5):
                inicio = perf_counter()
                pagina = LectorVisor(cat, ConsultaVisor(cliente, "cfdi40")).pagina()
                tiempos.append((perf_counter() - inicio) * 1000)
                assert pagina.total == total and len(pagina.filas) == min(150, total)
            print(cliente, total, "registros, mediana en ms", round(median(tiempos), 2))


if __name__ == "__main__":
    medir()
