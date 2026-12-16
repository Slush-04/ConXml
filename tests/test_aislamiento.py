"""Regresiones locales con CFDI de prueba y pares de bytes ficticios."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from conxml.boveda import copiar_xmls, procesar_masivo
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.config import Config
from conxml.sat import boveda_firma as firma
from conxml.sat.almacenamiento import guardar_paquete

A, B, C = "EKU9003173C9", "COSC8001137TA", "ABC010101AA1"
XML = (Path(__file__).parent / "fixtures/ingreso_sin_iva.xml").read_text()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    config = Config()
    with Catalogo(config.db_path) as db:
        for clave, rfc in (("a/b", A), ("a:b", B), ("c", C), ("sin", "XYZ010101AA1")):
            db.crear_cliente(clave, clave, rfc)
        # Registro heredado que aún no tiene RFC.
        db.conn.execute("UPDATE clientes SET rfc='' WHERE clave='sin'")
        db.commit()
    return config


def entrada(cfg, contenido=XML):
    ruta = cfg.base / "origen" / "prueba.xml"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(contenido)
    return ruta


def test_dos_vinculos_uuid_y_rechazo_de_suplantacion(cfg):
    archivo = entrada(cfg)
    with Catalogo(cfg.db_path) as db:
        for clave, rfc, carpeta in (("a/b", A, "Emitidas"), ("a:b", B, "Recibidas")):
            copia = copiar_xmls(archivo.parent, cfg, clave, f" {rfc.lower()} ")
            assert carpeta in copia.archivos[0].parts
            carga = importar_carpetas(db, copia.archivos, clave)
            assert (carga.insertados, carga.asociados) == ((1, 0) if rfc == A else (0, 1))
            assert importar_carpetas(db, archivo, clave).omitidos == 1
        archivo.write_text(XML.replace(B, C))
        assert importar_carpetas(db, archivo, "c", limpiar_antes=True).errores == 1
        assert not copiar_xmls(archivo.parent, cfg, "c", C).archivos
        assert db.contar("comprobantes") == 1
        assert db.contar_consulta("c") == 0
        assert db.contar_consulta("a/b") == db.contar_consulta("a:b") == 1


@pytest.mark.parametrize("clave,rfc,contenido", [
    ("c", C, XML), ("sin", "", XML), ("a/b", A, XML.replace(B, A)),
    ("a/b", A, XML.replace(B, "")), ("a/b", A, XML.replace(A, "invalido")),
])
def test_pendientes_sin_efectos(cfg, clave, rfc, contenido):
    archivo = entrada(cfg, contenido)
    with Catalogo(cfg.db_path) as db:
        res = importar_carpetas(db, archivo, clave, limpiar_antes=True)
        assert res.errores == 1 and "revisión" in res.detalle_errores[0]
        assert db.contar("comprobantes") == db.contar("errores") == 0
    paquete = BytesIO()
    with ZipFile(paquete, "w") as z:
        z.writestr("prueba.xml", contenido)
    res = guardar_paquete(paquete.getvalue(), cfg, clave, rfc, "s", "p", modo="zip")
    assert res.errores == 1 and not res.zip_guardado and not res.archivos
    assert archivo.read_text() == contenido
    assert not cfg.carpeta_boveda.exists()


def test_cambio_de_cliente(cfg):
    archivo = entrada(cfg)
    with Catalogo(cfg.db_path) as db:
        res = importar_carpetas(db, archivo, "a/b", cliente_actual=lambda: "c")
        assert res.errores == 1 and not res.uuids
        db.actualizar_cliente("a/b", "Cambio", B)
    assert copiar_xmls(archivo.parent, cfg, "a/b", A).errores == 1


def par(carpeta, valor=b"1"):
    carpeta.mkdir(parents=True, exist_ok=True)
    rutas = carpeta / "demo.cer", carpeta / "demo.key"
    for ruta in rutas:
        ruta.write_bytes(valor + ruta.suffix.encode())
    return rutas


def test_colision_y_reemplazo_atomico(cfg, monkeypatch):
    uno = firma.guardar_archivos(cfg, "a/b", *par(cfg.base / "uno"))
    dos = firma.guardar_archivos(cfg, "a:b", *par(cfg.base / "dos", b"2"))
    assert uno[0].parent != dos[0].parent
    with pytest.raises(ValueError):
        firma.guardar_archivos(cfg, "a/b", *dos)
    def fallo(*args):
        raise OSError("fallo simulado")
    monkeypatch.setattr(firma.os, "replace", fallo)
    with pytest.raises(OSError):
        firma.guardar_archivos(cfg, "a/b", *par(cfg.base / "tres", b"3"))
    assert firma.archivos_guardados(cfg, "a/b") == uno
    assert [p.read_bytes() for p in uno] == [b"1.cer", b"1.key"]
    firma.quitar_archivos(cfg, "a/b")
    assert [p.read_bytes() for p in dos] == [b"2.cer", b"2.key"]


def test_migracion_ambigua_intacta(cfg):
    antigua = cfg.base / "clientes/a_b/efirma"
    par(antigua)
    (antigua.parent / ".conxml-cliente").write_text("a/b")
    masivo = cfg.carpeta_boveda / "a_b/Emitidos/Masivo"
    masivo.mkdir(parents=True)
    (masivo / "prueba.xml").write_text(XML)
    def estado():
        return {p: p.read_bytes() for p in cfg.base.rglob("*") if p.is_file() and ".db" not in p.name}
    previo = estado()
    for clave, rfc in (("a/b", A), ("a:b", B)):
        assert "revisión" in firma.migrar_firma(cfg, clave)
        assert firma.archivos_guardados(cfg, clave) is None
        assert procesar_masivo(cfg, clave, rfc).errores == 1
    assert estado() == previo


def test_migracion_explicita_y_marca(cfg):
    antigua = cfg.base / "clientes/c/efirma"
    originales = par(antigua)
    assert "revisión" in firma.migrar_firma(cfg, "c")
    (antigua.parent / ".conxml-cliente").write_text("c")
    assert firma.archivos_guardados(cfg, "c") is None
    assert firma.migrar_firma(cfg, "c").startswith("Migrada")
    rutas = firma.archivos_guardados(cfg, "c")
    assert [p.read_bytes() for p in rutas] == [p.read_bytes() for p in originales]
    (rutas[0].parent.parent / ".conxml-cliente").write_text("otro")
    assert firma.archivos_guardados(cfg, "c") is None
    with pytest.raises(ValueError):
        firma.quitar_archivos(cfg, "c")
    assert all(p.exists() for p in rutas)


def test_enlace_rechazado(cfg):
    destino = cfg.base / "externo"
    origenes = par(destino)
    (cfg.base / "e.firma").symlink_to(destino, target_is_directory=True)
    with pytest.raises(ValueError):
        firma.guardar_archivos(cfg, "c", *origenes)
    assert set(destino.iterdir()) == set(origenes)


def test_zip_en_cache_ajeno_no_se_exporta(cfg):
    from conxml.sat.archivo_solicitudes import exportar_paquetes
    with Catalogo(cfg.db_path) as db:
        db.guardar_solicitud_descarga(cliente="c", rfc=C, direccion="Recibidos",
            fecha_inicial="2024-01-01", fecha_final="2024-02-01", tipo_comprobante="",
            id_sat="s", cod_estatus="5000", estado=3, mensaje="Simulado")
    cache = cfg.base / "viejo.zip"
    with ZipFile(cache, "w") as z:
        z.writestr("ajeno.xml", XML)
    original = cache.read_bytes()
    destino = cfg.base / "exportar"
    for xml in (True, False):
        with pytest.raises(ValueError, match="revisión"):
            exportar_paquetes([cache], destino, config=cfg, cliente="c", solicitud="s", xml=xml)
        assert not destino.exists() and cache.read_bytes() == original


def test_entrada_intercambiada_y_puntero_invalido(cfg):
    a = firma.carpeta_boveda_firma(cfg, "a/b", crear=True)
    b = firma.carpeta_boveda_firma(cfg, "a:b", crear=True)
    par(a)
    (a / ".conxml-cliente").write_bytes((b / ".conxml-cliente").read_bytes())
    assert firma.archivos_guardados(cfg, "a/b") is None
    assert firma.revision_firma(cfg, "a/b")
    (b.parent / "actual").write_text("../../externo")
    with pytest.raises(ValueError):
        firma.quitar_archivos(cfg, "a:b")


def test_migracion_no_sustituye_firma_activa(cfg):
    anterior = cfg.base / "clientes/c/efirma"
    originales = par(anterior)
    (anterior.parent / ".conxml-cliente").write_text("c")
    assert "revisión" in firma.revision_firma(cfg, "c")
    activa = firma.guardar_archivos(cfg, "c", *par(cfg.base / "nueva", b"2"))
    assert "revisión" in firma.migrar_firma(cfg, "c")
    assert firma.archivos_guardados(cfg, "c") == activa
    assert [p.read_bytes() for p in originales + activa] == [b"1.cer", b"1.key", b"2.cer", b"2.key"]


def test_cambio_de_rfc_durante_lectura(cfg, monkeypatch):
    from conxml.catalog import importer
    archivo = entrada(cfg)
    original = importer.parse_comprobante

    def cambiar(ruta):
        comprobante = original(ruta)
        with Catalogo(cfg.db_path) as otro:
            otro.actualizar_cliente("a/b", "Renombrado", B)
        return comprobante

    monkeypatch.setattr(importer, "parse_comprobante", cambiar)
    with Catalogo(cfg.db_path) as db:
        resultado = importar_carpetas(db, archivo, "a/b")
        assert resultado.errores == 1 and "cambió" in resultado.detalle_errores[0]
        assert db.contar("comprobantes") == 0


def test_sustitucion_completa_y_enlace_en_llave(cfg):
    anterior = firma.guardar_archivos(cfg, "c", *par(cfg.base / "uno"))
    vigente = firma.guardar_archivos(cfg, "c", *par(cfg.base / "dos", b"2"))
    assert [p.read_bytes() for p in vigente] == [b"2.cer", b"2.key"]
    assert not any(p.exists() for p in anterior)
    externa = cfg.base / "externa.key"
    externa.write_bytes(b"intacta")
    vigente[1].unlink()
    vigente[1].symlink_to(externa)
    assert firma.archivos_guardados(cfg, "c") is None
    with pytest.raises(ValueError):
        firma.quitar_archivos(cfg, "c")
    assert externa.read_bytes() == b"intacta"
