"""Alta, navegación y expedientes con datos exclusivamente ficticios."""
from unittest.mock import Mock

import pytest

from conxml import estado_local, expediente, servicios
from conxml.boveda import ruta_cliente
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat import boveda_firma

RFC = "ABC010101AA1"


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    return Config()


@pytest.mark.parametrize("rfc", ["", "   ", "ABC", "ABC011332AA1"])
def test_alta_rechazada_sin_efectos(config, rfc):
    with Catalogo(config.db_path) as db:
        with pytest.raises(ValueError, match="RFC"):
            db.crear_cliente("a", "Demo", rfc)
        assert db.obtener_cliente("a") is None
    assert not (config.base / "clientes").exists()


def test_alta_y_acceso_directo(config):
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a", "Demo / Norte", " abc010101aa1 ")
        assert db.obtener_cliente("a")["rfc"] == RFC
    cliente = config.base / "clientes" / ruta_cliente(config, "a").name
    assert cliente.name == "Demo _ Norte_ABC010101AA1"
    for carpeta in ("Firmas", "Servicios/Constancias", "Servicios/Cumplimiento 32-D",
                    "Servicios/Certificados", "Servicios/Acuses"):
        assert (cliente / carpeta).is_dir()
    doc = expediente.guardar(config, "a", RFC, "acuses", b"simulado", "2026-02")
    assert doc.parent == cliente / "Servicios/Acuses"
    assert expediente.listar(config, "a", RFC)[0].periodo == "2026-02"
    assert servicios.carpeta(config, "a", RFC, "opinion") == cliente / "Servicios/Cumplimiento 32-D"
    with Catalogo(config.db_path) as db:
        with pytest.raises(ValueError):
            db.crear_cliente("b", "Demo / Norte", RFC)
        assert db.obtener_cliente("b") is None
    assert doc.read_bytes() == b"simulado"


def test_firmas_visibles_aisladas(config):
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a/b", "Demo", RFC)
        db.crear_cliente("a:b", "Otro", "DEF020202BB2")
    raiz = boveda_firma.carpeta_firmas(config, "a/b")
    par = raiz / "a.cer", raiz / "b.key"
    for ruta in par:
        ruta.write_bytes(b"ficticio")
    assert boveda_firma.archivos_guardados(config, "a/b") == par
    assert not boveda_firma.archivos_guardados(config, "a:b")
    with pytest.raises(ValueError):
        boveda_firma.guardar_archivos(config, "a:b", *par)
    (raiz / ".conxml-id").write_text("otro")
    assert not boveda_firma.archivos_guardados(config, "a/b")


def test_servicios_anteriores_siguen_visibles(config):
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a", "Demo", RFC)
    carpeta = config.base / "clientes/a/servicios" / RFC / "constancia"
    carpeta.mkdir(parents=True)
    anterior = carpeta / "demo.pdf"
    anterior.write_bytes(b"ficticio")
    assert servicios.archivos(config, "a", RFC, "constancia") == [anterior]
    assert expediente.listar(config, "a", RFC)[0].ruta == anterior
    assert anterior.read_bytes() == b"ficticio"


def test_inicio_siempre_selecciona(config, monkeypatch):
    from conxml.ui import app
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a", "Demo", RFC)
    estado_local.guardar({"sesion": {"cliente": "a"}})
    selector = Mock()
    abrir = Mock()
    monkeypatch.setattr(app, "PantallaClientes", selector)
    monkeypatch.setattr(app.resp, "ajustar_dialogo", Mock())
    app._seleccionar_al_iniciar(Mock(), abrir)
    selector.return_value.al_mostrar.assert_called_once()
    abrir.assert_not_called()
    selector.call_args.kwargs["on_selected"]("a")
    abrir.assert_called_once_with("a")


def test_renombrar_conserva_documentos_del_mismo_rfc(config):
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a", "Demo", RFC)
        ruta = expediente.guardar(config, "a", RFC, "opinion", b"simulado")
        db.actualizar_cliente("a", "Otro nombre", RFC)
        assert servicios.archivos(config, "a", RFC, "opinion") == [ruta]
        db.actualizar_cliente("a", "Otro nombre", "DEF020202BB2")
        assert servicios.archivos(config, "a", "DEF020202BB2", "opinion") == []
    assert ruta.read_bytes() == b"simulado"


def test_carpeta_externa_guarda_solo_seleccion_valida(config):
    from pathlib import Path
    from types import SimpleNamespace
    from conxml.ui.pantalla_boveda import PantallaBoveda
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a", "Demo", "EKU9003173C9")
    xml = (Path(__file__).parent / "fixtures/ingreso_iva.xml").read_bytes()
    origen = config.base / "externa"
    origen.mkdir()
    valido, ajeno = origen / "demo.XML", origen / "ajeno.xml"
    valido.write_bytes(xml)
    ajeno.write_bytes(xml.replace(b"EKU9003173C9", RFC.encode()))
    (origen / "sin_seleccionar.xml").write_bytes(xml)
    pantalla = SimpleNamespace(app=SimpleNamespace(db_path=config.db_path, cliente_actual="a"),
                               _origen_externo=True)
    res = PantallaBoveda._run_carga(pantalla, [valido, ajeno], False, "a")
    assert (res.procesados, res.insertados, res.errores) == (2, 1, 1)
    copia = ruta_cliente(config, "a") / "2024/Emitidas/2. Febrero/demo.XML"
    assert list(copia.parent.iterdir()) == [copia]
    assert copia.read_bytes() == valido.read_bytes() and ajeno.exists()
    with Catalogo(config.db_path) as db:
        assert Path(next(db.consulta("a"))["ruta"]) == copia
