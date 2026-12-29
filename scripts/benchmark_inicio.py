"""Mide la llegada al selector en procesos y perfiles de prueba independientes.

Desde la raíz, con el paquete instalado en modo editable, ejecutar
python scripts/benchmark_inicio.py --compilar --salida tiempos.json
La compilación instrumentada es desechable y nunca sustituye a la distribuible.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile
import time
from uuid import UUID

RAIZ = Path(__file__).resolve().parents[1]
SONDA = "tests/medir_inicio.py"


def compilar(destino):
    # Mantener los mismos recursos, modo onefile/onedir y política que la aplicación.
    fuente = (RAIZ / "conxml.spec").read_text(encoding="utf-8")
    entrada = '["src/conxml/ui_main.py"]'
    if fuente.count(entrada) != 1:
        raise RuntimeError("Revisar el punto de entrada de conxml.spec")
    with tempfile.NamedTemporaryFile(mode="w", dir=RAIZ, prefix="conxml-medicion-",
                                     suffix=".spec", delete=False, encoding="utf-8") as f:
        f.write(fuente.replace(entrada, f'["{SONDA}"]'))
    try:
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm",
                        "--distpath", str(destino), "--workpath", str(destino / "build"), f.name],
                       cwd=RAIZ, check=True)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return [str(destino / ("ConXml.app/Contents/MacOS/conxml" if sys.platform == "darwin"
                           else "conxml.exe"))]


def preparar(perfil):
    from conxml.catalog.db import Catalogo
    from conxml.catalog.importer import importar_carpeta
    from conxml.cfdi import parse_comprobante

    plantilla = RAIZ / "tests/fixtures/ingreso_iva.xml"
    original = parse_comprobante(plantilla).uuid
    texto = plantilla.read_text(encoding="utf-8")
    xml = perfil / "xml"
    xml.mkdir()
    for i in range(1, 251):
        (xml / f"{i}.xml").write_text(texto.replace(original, str(UUID(int=i)).upper()), encoding="utf-8")
    with Catalogo(perfil / "datos/catalogo.db") as cat:
        cat.asegurar_cliente("A", "Pruebas ConXml", "EKU9003173C9")
        res = importar_carpeta(cat, xml, "A")
        if res.insertados != 250 or res.errores or cat.contar("comprobantes") != 250:
            raise RuntimeError("No se pudo preparar el catálogo sintético")


def medir(programa, perfil, caso, sonido):
    for subdir in ("datos", "logs", "updates"):
        (perfil / subdir).mkdir()
    if caso != "activacion":
        preparar(perfil)
    if not sonido:
        (perfil / "datos/preferencias.json").write_text('{"sonido_inicio":false}', encoding="utf-8")
    env = dict(os.environ, CONXML_DATA_DIR=str(perfil / "datos"), CONXML_LOG_DIR=str(perfil / "logs"),
               CONXML_UPDATES_DIR=str(perfil / "updates"))
    resultado = perfil / "resultado.json"
    cmd = [*programa, caso, str(resultado), str(time.perf_counter())]
    proc = subprocess.run(cmd, env=env, cwd=RAIZ, timeout=50)
    if not resultado.exists():
        raise RuntimeError(f"{caso} no produjo mediciones ({proc.returncode})")
    datos = json.loads(resultado.read_text(encoding="utf-8"))
    if "error" in datos:
        raise RuntimeError(datos["error"])
    proc.check_returncode()
    return datos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compilar", action="store_true")
    parser.add_argument("--repeticiones", type=int, default=3)
    parser.add_argument("--sonido", action="store_true", help="Reproducir la firma en el primer ensayo")
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    if args.repeticiones < 1:
        parser.error("Se requiere al menos una repetición")
    resultados = []
    with tempfile.TemporaryDirectory(prefix="conxml-inicio-") as base:
        base = Path(base)
        programa = compilar(base / "bin") if args.compilar else [sys.executable, SONDA]
        casos = ["activacion"] + ["habitual"] * args.repeticiones + ["lenta"]
        for numero, caso in enumerate(casos):
            perfil = base / str(numero)
            perfil.mkdir()
            datos = medir(programa, perfil, caso, numero == 0 and args.sonido)
            resultados.append(datos)
            print(json.dumps(datos, ensure_ascii=False), flush=True)
    regulares = [r for r in resultados if r["caso"] == "habitual"]
    resumen = {"sistema": platform.platform(), "python": platform.python_version(),
               "compilado": args.compilar, "xml_por_reapertura": 250, "muestras": resultados,
               "mediana_habitual_s": median(r["selector_s"] for r in regulares)}
    print("Mediana hasta poder usar el selector (s)", resumen["mediana_habitual_s"])
    if args.salida:
        args.salida.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
