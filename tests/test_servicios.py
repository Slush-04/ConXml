from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import tkinter as tk

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from reportlab.pdfgen.canvas import Canvas

from conxml import servicios
from conxml.catalog.db import Catalogo

RFC = "ABC010101AA1"


@pytest.mark.parametrize("tipo,titulo", [
    ("opinion", "Opinión del cumplimiento de obligaciones fiscales"),
    ("constancia", "CONSTANCIA DE SITUACIÓN FISCAL"),
])
def test_pdf(tmp_path, tipo, titulo):
    origen = tmp_path / "archivo.pdf"
    pdf = Canvas(str(origen))
    pdf.drawString(50, 500, titulo)
    pdf.drawString(50, 450, RFC)
    pdf.save()
    cfg = SimpleNamespace(base=tmp_path)
    ruta = servicios.importar(cfg, "demo", RFC, tipo, origen)
    assert ruta.read_bytes() == origen.read_bytes()
    with pytest.raises(ValueError, match="ya está"):
        servicios.importar(cfg, "demo", RFC, tipo, origen)
    with pytest.raises(ValueError, match="RFC"):
        servicios.importar(cfg, "demo", "DEF010101AA2", tipo, origen)
    with pytest.raises(ValueError, match="trámite"):
        servicios.importar(cfg, "demo", RFC, "opinion" if tipo == "constancia" else "constancia", origen)


def test_certificado():
    clave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(x509.NameOID.SERIAL_NUMBER, RFC)])
    hoy = datetime.now(timezone.utc)
    datos = (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre)
             .public_key(clave.public_key()).serial_number(123)
             .not_valid_before(hoy - timedelta(days=1)).not_valid_after(hoy + timedelta(days=2))
             .sign(clave, hashes.SHA256()).public_bytes(serialization.Encoding.DER))
    assert "restantes" in servicios.certificado(datos, RFC)
    assert "Vencido" in servicios.certificado(datos, RFC, hoy + timedelta(days=3))
    with pytest.raises(ValueError, match="otro RFC"):
        servicios.certificado(datos, "DEF010101AA2")


def test_pantallas(tmp_path, monkeypatch):
    import customtkinter as ctk
    from conxml.ui.app import ConXmlApp
    from conxml.config import Config
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    with Catalogo(Config().db_path) as db:
        db.crear_cliente("demo", "Demo", RFC)
    try:
        ventana = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        app = ConXmlApp(ventana, cliente_actual="demo")
        pdf = tmp_path / "ejemplo.pdf"
        doc = Canvas(str(pdf))
        doc.drawString(20, 500, "Opinión del cumplimiento " + RFC)
        doc.save()
        monkeypatch.setattr("tkinter.filedialog.askopenfilename", lambda **kw: str(pdf))
        for clave in servicios.SERVICIOS:
            if clave == "certificados":
                assert "certificados" not in app._botones
                assert app._grupo_de["vencimientos"] == "servicios"
                app.navegar(clave)
                ventana.update()
                assert app._pantalla_actual is app._pantallas["vencimientos"]
                assert "Vencimiento" in app._pantalla_actual.tabla["columns"]
                continue
            assert app._grupo_de[clave] == "servicios"
            app._botones[clave].invoke()
            panel = app._pantalla_actual
            if clave == "opinion":
                panel._importar()
                assert len(list(panel.ruta.glob("*.pdf"))) == 1
            ventana.update()
            assert panel.rfc == RFC
            from conxml.directorios import carpeta_cliente
            abiertas = []
            monkeypatch.setattr(panel, "_abrir", abiertas.append)
            panel._carpeta_cliente()
            panel._carpeta()
            assert abiertas == [carpeta_cliente(Config(), "demo", RFC), panel.ruta]

    finally:
        ventana.destroy()
