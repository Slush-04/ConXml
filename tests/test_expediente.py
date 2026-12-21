from datetime import datetime, timedelta, timezone
import time
import tkinter as tk

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from reportlab.pdfgen.canvas import Canvas

from conxml import expediente, vencimientos
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat.boveda_firma import carpeta_boveda_firma

RFC = "ABC010101AA1"
OTRO = "DEFG020202BB2"
CLIENTES = [{"clave": "a", "nombre": "Uno", "rfc": RFC}, {"clave": "b", "nombre": "Dos", "rfc": OTRO}]


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    return Config()


def pdf(ruta, *lineas):
    doc = Canvas(str(ruta))
    for i, linea in enumerate(lineas):
        doc.drawString(10, 650 - 20 * i, linea)
    doc.save()
    return ruta


def cer(dias, rfc=RFC, inicio=-100):
    clave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(x509.NameOID.SERIAL_NUMBER, rfc)])
    ahora = datetime.now(timezone.utc)
    return (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre)
            .public_key(clave.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(ahora + timedelta(days=inicio)).not_valid_after(ahora + timedelta(days=dias))
            .sign(clave, hashes.SHA256()).public_bytes(serialization.Encoding.DER))


@pytest.mark.parametrize("texto, categoria", [
    ("Cédula de identificación fiscal", "cedula"),
    ("Constancia de situación fiscal Cédula de identificación fiscal", "constancia"),
    ("Acuse de recibo Declaración anual Línea de captura", "acuses"),
    ("Declaración provisional", "declaraciones"),
    ("Solicitud de devolución", "devoluciones"),
    ("Notificación electrónica", "notificaciones"),
    ("Comprobante de pago Línea de captura", "pagos"),
    ("Línea de captura", "lineas"),
    ("Constancia de retenciones", "retenciones"),
    ("Opinión del cumplimiento", "opinion"),
])
def test_clasificar(config, texto, categoria):
    ruta = pdf(config.base / "test.pdf", texto, OTRO)
    res = expediente.archivar(config, CLIENTES, ruta)
    assert res.estado == "Archivado"
    assert res.destino.parent == expediente.raiz(config, "b", OTRO) / expediente.CARPETAS[categoria]
    assert ruta.read_bytes() == res.destino.read_bytes()
    assert expediente.archivar(config, CLIENTES, ruta).estado == "Duplicado"
    assert not expediente.listar(config, "a", RFC)


def test_periodo_y_ambiguos(config):
    ruta = pdf(config.base / "a.PDF", "Acuse de recibo", RFC,
               "Periodo de la declaración: Septiembre", "Ejercicio: 2025")
    assert expediente.archivar(config, CLIENTES + CLIENTES, ruta).estado == "Pendiente"
    assert expediente.archivar(config, CLIENTES, ruta).estado == "Archivado"
    doc, = expediente.listar(config, "a", RFC)
    assert doc.periodo == "2025-09"
    for texto in ("Acuse de recibo " + OTRO, "Desconocido"):
        pdf(ruta, texto, RFC)
        assert expediente.archivar(config, CLIENTES, ruta).estado == "Pendiente"
    ruta.write_bytes(b"corrupto")
    assert expediente.archivar(config, CLIENTES, ruta).estado == "Pendiente"


def test_monitor(config):
    firma = carpeta_boveda_firma(config, "a", crear=True) / "certificado.cer"
    firma.write_bytes(cer(10))
    for i, datos in enumerate([firma.read_bytes(), cer(-1), cer(95), cer(99, inicio=2)]):
        ruta = config.base / f"{i}.cer"
        ruta.write_bytes(datos)
        assert expediente.archivar(config, CLIENTES, ruta).estado == "Archivado"
    filas = vencimientos.revisar(config, CLIENTES)
    assert [v.estado for v in filas] == ["Vencido", "Por vencer", "Aún no inicia", "Vigente", "Sin archivos"]
    assert filas[1].tipo == "e.firma"
    filas = vencimientos.revisar(config, CLIENTES, 7, {filas[0].huella: "CSD"})
    assert filas[0].tipo == "CSD"
    assert all(v.estado != "Por vencer" for v in filas)
    firma.write_bytes(cer(1, OTRO))
    assert any(v.estado == "Revisar" for v in vencimientos.revisar(config, CLIENTES))


def test_menu_automatico(config, monkeypatch):
    import customtkinter as ctk
    from conxml.ui.app import ConXmlApp
    with Catalogo(config.db_path) as db:
        for c in CLIENTES:
            db.crear_cliente(**c)
    try:
        ventana = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        app = ConXmlApp(ventana, cliente_actual="a")
        control = app.control_fiscal
        control.entrada.mkdir()
        pdf(control.entrada / "dos.pdf", OTRO, "Acuse de recibo")
        (control.entrada / "uno.cer").write_bytes(cer(10))
        (control.entrada / "ignorar.key").write_bytes(b"ignorar")
        assert "expediente" not in app._botones
        limite = time.monotonic() + 15
        while len(control.resultados) < 2 and time.monotonic() < limite:
            ventana.update()
            time.sleep(0.02)
        assert len(control.resultados) == 2
        assert len(expediente.listar(config, "a", RFC)) == 1
        assert app.avisos_fiscales["vencimientos"] == 1
        app._botones["vencimientos"].invoke()
        ventana.update()
        panel = app._pantalla_actual
        assert len(panel.objetos) == 2
        panel.tabla.focus(next(iter(panel.objetos)))
        panel.seleccion()
        abiertas = []
        monkeypatch.setattr(panel, "_abrir", abiertas.append)
        panel.boton_carpeta.invoke()
        assert abiertas == [panel.elegido().ruta.parent]
        panel.marcar("CSD")
        assert control.vigencias[0].tipo == "CSD"
        panel.cambiar_plazo("7 días")
        assert app.avisos_fiscales["vencimientos"] == 0
        app.seleccionar_cliente("b")
        assert expediente.listar(config, "b", OTRO)[0].categoria == "acuses"
    finally:
        ventana.destroy()


def test_no_archiva_descarga_en_curso_ni_tramites_mezclados(config):
    ruta = pdf(config.base / "a.pdf", RFC, "Acuse de recibo")
    ruta.write_bytes(ruta.read_bytes().split(b"%%EOF")[0])
    assert expediente.archivar(config, CLIENTES, ruta).estado == "Pendiente"
    pdf(ruta, RFC, "Constancia de situación fiscal", "Opinión del cumplimiento")
    assert expediente.archivar(config, CLIENTES, ruta).estado == "Pendiente"
    assert not expediente.listar(config, "a", RFC)


@pytest.mark.parametrize("plazo", vencimientos.PLAZOS)
def test_limite_de_aviso(config, plazo):
    ruta = config.base / "publico.cer"
    ruta.write_bytes(cer(100))
    resultado = expediente.archivar(config, CLIENTES, ruta)
    assert resultado.estado == "Archivado"
    limite = x509.load_der_x509_certificate(ruta.read_bytes()).not_valid_after_utc - timedelta(days=plazo)
    assert vencimientos.revisar(config, CLIENTES, plazo, ahora=limite)[0].estado == "Por vencer"
    antes = limite - timedelta(seconds=1)
    assert vencimientos.revisar(config, CLIENTES, plazo, ahora=antes)[0].estado == "Vigente"
