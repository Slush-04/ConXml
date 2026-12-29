"""Exporta el encuadre F y la firma del HTML aprobado, sin los controles de prueba."""
from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[1]
FUENTE = RAIZ / "Produccion/03_Guiones/ConXml_Inicio_F_4s.html"
DESTINO = RAIZ / "src/conxml/ui/assets"


def exportar():
    with sync_playwright() as motor:
        navegador = motor.chromium.launch(channel="chrome")
        pagina = navegador.new_page(viewport={"width": 1920, "height": 1080})
        pagina.goto(FUENTE.as_uri())
        pagina.add_style_tag(content="""
            header, form, footer { display: none }
            main { width: 100vw; margin: 0 }
            #stage { border-radius: 0; box-shadow: none }
        """)
        pagina.evaluate("document.fonts.ready")
        audio = pagina.locator("#audio").get_attribute("src")

        def captura(t):
            pagina.evaluate("t => draw(t)", t)
            datos = pagina.screenshot()
            if "Vista 3D" not in pagina.locator("#note").text_content():
                raise RuntimeError("La exportación requiere WebGL.")
            with Image.open(io.BytesIO(datos)) as imagen:
                return imagen.resize((960, 540), Image.Resampling.LANCZOS)

        # El HTML mantiene el último cuadro desde 3.3 s hasta que termina la carga.
        cuadros = [captura(i / 50) for i in range(166)]
        pagina.add_style_tag(content="""
            #view { filter: brightness(1.13) drop-shadow(0 0 1.8cqw #3aa6fc55) }
        """)
        iluminado = captura(3.3)
        navegador.close()
    cuadros[0].save(DESTINO / "inicio.webp", save_all=True, append_images=cuadros[1:],
                    duration=[20] * 165 + [700], quality=96, method=5, loop=1)
    iluminado.save(DESTINO / "inicio_luz.webp", lossless=True)
    (DESTINO / "inicio.wav").write_bytes(base64.b64decode(audio.split(",", 1)[1], validate=True))


if __name__ == "__main__":
    exportar()
