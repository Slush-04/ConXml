"""Tests del componente de visibilidad de columnas (conxml.ui.columnas)."""

from conxml.ui.columnas import cargar_ocultas, guardar_ocultas


def test_roundtrip_ocultas(tmp_path):
    guardar_ocultas("demo", ["b", "a"], base=tmp_path)
    assert cargar_ocultas("demo", base=tmp_path) == ["a", "b"]


def test_clave_sin_preferencias_devuelve_vacio(tmp_path):
    assert cargar_ocultas("inexistente", base=tmp_path) == []


def test_json_corrupto_devuelve_vacio(tmp_path):
    ruta = tmp_path / "configuraciones"
    ruta.mkdir()
    (ruta / "columnas_rota.json").write_text("{no es json", encoding="utf-8")
    assert cargar_ocultas("rota", base=tmp_path) == []


def test_sobrescribe_preferencias(tmp_path):
    guardar_ocultas("demo", ["x"], base=tmp_path)
    guardar_ocultas("demo", [], base=tmp_path)
    assert cargar_ocultas("demo", base=tmp_path) == []


def test_ocultar_vacias_conserva_preferencias_manuales(tmp_path, monkeypatch):
    from conxml.ui import columnas
    monkeypatch.setattr(columnas, '_carpeta', lambda base=None: tmp_path)

    class Tabla:
        def configure(self, displaycolumns):
            self.visibles = displaycolumns

    tabla = Tabla()
    definiciones = [('folio', 'Folio', 90), ('total', 'Total', 90), ('serie', 'Serie', 80)]
    gestor = columnas.GestorColumnas(tabla, 'cfdi40', definiciones)
    gestor._fijar_ocultas(['serie'])
    gestor.actualizar_vacias({'folio'})
    assert tabla.visibles == ['total']
    gestor.actualizar_vacias(set())
    assert tabla.visibles == ['folio', 'total']
    gestor.ocultar_vacias = False
    gestor._fijar_ocultas(['serie'])
    nuevo = columnas.GestorColumnas(tabla, 'cfdi40', definiciones)
    nuevo.actualizar_vacias({'folio'})
    assert tabla.visibles == ['folio', 'total']
    assert columnas.GestorColumnas(tabla, 'nomina', definiciones).ocultar_vacias
