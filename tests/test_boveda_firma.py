"""La e.firma local se aísla por cliente y excluye la contraseña."""
from __future__ import annotations

import os
from pathlib import Path

from conxml.config import Config
from conxml.sat.boveda_firma import archivos_guardados, carpeta_firma, guardar_archivos, quitar_archivos


def test_firma_local_por_cliente(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    config = Config()
    cer = tmp_path / "entrada.cer"
    key = tmp_path / "entrada.key"
    cer.write_bytes(b"certificado")
    key.write_bytes(b"llave")

    guardados = guardar_archivos(config, "CLI-1", cer, key)
    assert archivos_guardados(config, "CLI-1") == guardados
    assert archivos_guardados(config, "CLI-2") is None
    assert guardados[0].read_bytes() == b"certificado"
    assert guardados[1].read_bytes() == b"llave"
    assert sorted(p.name for p in carpeta_firma(config, "CLI-1").iterdir() if p.suffix) == ["certificado.cer", "llave_privada.key"]
    if os.name == "posix":
        assert guardados[1].stat().st_mode & 0o077 == 0

    quitar_archivos(config, "CLI-1")
    assert archivos_guardados(config, "CLI-1") is None


def test_boveda_efirma_nombres_originales_y_aislamiento(tmp_path, monkeypatch):
    from conxml.sat.boveda_firma import carpeta_boveda_firma, certificado_guardado
    from conxml.respaldos import _crear_zip
    from conxml.catalog.db import Catalogo
    from zipfile import ZipFile
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    cfg = Config()
    with Catalogo(cfg.db_path) as db:
        db.crear_cliente("a", "Demo", "ABC010101AA1")
        db.crear_cliente("b", "Otro", "DEF020202BB2")
    carpeta = carpeta_boveda_firma(cfg, "a", crear=True)
    assert carpeta.parent.parent == cfg.base / "e.firma"
    with Catalogo(cfg.db_path) as db:
        db.actualizar_cliente("a", "Renombrado", "ABC010101AA1")
    assert carpeta_boveda_firma(cfg, "a") == carpeta
    if os.name == "posix":
        assert carpeta.stat().st_mode & 0o077 == 0
    cer = carpeta / "00001002.CER"
    key = carpeta / "Clave privada.KEY"
    cer.write_bytes(b"cer")
    assert certificado_guardado(cfg, "a") == cer
    assert archivos_guardados(cfg, "a") is None
    key.write_bytes(b"key")
    assert archivos_guardados(cfg, "a") == (cer, key)
    assert archivos_guardados(cfg, "b") is None
    (carpeta / "otra.key").write_bytes(b"key2")
    assert archivos_guardados(cfg, "a") is None
    (carpeta / "otra.key").unlink()
    (carpeta / "notas.txt").write_text("prueba")
    quitar_archivos(cfg, "a")
    assert cer.exists() and key.exists()
    with ZipFile(_crear_zip(cfg.base, tmp_path / 'intermedio.zip').ruta) as z:
        assert not any("e.firma" in name for name in z.namelist())
