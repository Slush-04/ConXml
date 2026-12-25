"""Flujo manual de REP con una bóveda temporal y respuestas SAT simuladas."""
from datetime import date
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from conxml.boveda import seleccionar_xmls
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat.descarga_masiva import ErrorDescargaSAT, FiltroDescarga, RespuestaSAT
from conxml.sat.seguimiento import procesar_solicitud
from conxml.sat.solicitudes_rep import enviar, planificar

RFC = "EKU9003173C9"
INICIO, FIN, CORTE = date(2026, 11, 1), date(2026, 11, 30), date(2026, 12, 23)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    config = Config()
    with Catalogo(config.db_path) as cat:
        cat.crear_cliente("A", "Prueba", RFC)
    return config


def principal(tipo="", direccion="Emitidos"):
    return FiltroDescarga(RFC, direccion, INICIO, FIN, tipo)


def aceptar(folio):
    return RespuestaSAT(id_solicitud=folio, cod_estatus="5000", mensaje="Aceptada")


@pytest.mark.parametrize("tipo,direccion", [("", "Emitidos"), ("I", "Recibidos"), ("P", "Emitidos")])
def test_dos_folios_independientes_y_sin_reenvio(cfg, tipo, direccion):
    with Catalogo(cfg.db_path) as cat:
        base = principal(tipo, direccion)
        plan = planificar(cat, cfg, "A", base, CORTE)
        assert plan.envios == [
            ("Principal", base),
            ("Complementaria", FiltroDescarga(RFC, direccion, date(2026, 12, 1), CORTE, "P")),
        ]
        it = iter(["uno", "dos"])
        enviar(cat, SimpleNamespace(solicitar=lambda f: aceptar(next(it))), "A", plan)
    with Catalogo(cfg.db_path) as cat:
        filas = cat.solicitudes_descarga_cliente("A")
        assert [(f['clase'], f['tipo_comprobante']) for f in filas] == [
            ('Complementaria', 'P'), ('Principal', tipo)]
        assert not planificar(cat, cfg, "A", base, CORTE).envios
        lado = "Recibidos" if direccion == "Emitidos" else "Emitidos"
        assert len(planificar(cat, cfg, "A", principal(tipo, lado), CORTE).envios) == 2


def test_falla_segundo_guarda_primero_y_reintenta_solo_faltante(cfg):
    def solicitar(f):
        if f.tipo_comprobante == 'P':
            with Catalogo(cfg.db_path, solo_lectura=True) as otro:
                assert otro.obtener_solicitud_descarga('aceptada')
            raise ErrorDescargaSAT("sin red")
        return aceptar('aceptada')

    with Catalogo(cfg.db_path) as cat:
        plan = planificar(cat, cfg, "A", principal(), CORTE)
        enviar(cat, SimpleNamespace(solicitar=solicitar), "A", plan)
        assert plan.registrados == ['aceptada']
        assert plan.errores == ["Complementaria: sin red"]
        nuevo = planificar(cat, cfg, "A", principal(), CORTE)
        assert nuevo.envios == plan.envios[1:]


def test_cruce_de_anio_y_sin_ampliacion(cfg):
    with Catalogo(cfg.db_path) as cat:
        base = FiltroDescarga(RFC, 'Emitidos', INICIO, date(2026, 12, 31), 'I')
        assert planificar(cat, cfg, "A", base).envios == [('Principal', base)]
        plan = planificar(cat, cfg, "A", base, date(2027, 1, 2))
        assert plan.envios[1][1].fecha_inicial == date(2027, 1, 1)


def paquete():
    xml = (Path(__file__).parent / 'fixtures/pago_rep_multiple.xml').read_bytes()
    xml = xml.replace(b'Fecha="2024-03-15', b'Fecha="2026-12-05')
    xml = xml.replace(b'FechaPago="2024-03-15', b'FechaPago="2026-11-30')
    buf = BytesIO()
    with ZipFile(buf, 'w') as z:
        z.writestr('otro-nombre.xml', xml)
    return buf.getvalue()


@pytest.mark.parametrize("tipo", ['P', ''])
def test_solicitud_amplia_anterior_recorta_solo_rep_y_valida_archivo(cfg, tipo):
    with Catalogo(cfg.db_path) as cat:
        cat.guardar_solicitud_descarga(cliente='A', rfc=RFC, direccion='Emitidos',
            fecha_inicial=INICIO.isoformat(), fecha_final=CORTE.isoformat(), tipo_comprobante=tipo,
            id_sat='antigua', estado=1, cod_estatus='5000', mensaje='Aceptada')
        datos = dict(cat.obtener_solicitud_descarga('antigua'))
    sat = SimpleNamespace(verificar=lambda *a: RespuestaSAT(estado=3, numero_cfdis=1, paquetes=['P1']),
                          descargar_paquete=lambda *a: paquete())
    procesar_solicitud(sat, cfg.db_path, datos, cfg)
    with Catalogo(cfg.db_path) as cat:
        plan = planificar(cat, cfg, 'A', principal(), CORTE)
        assert plan.envios == [('Principal', principal())]
        assert '1 REP' in plan.avisos[0] and 'posterior: 1' in plan.avisos[0]
        plan = planificar(cat, cfg, 'A', principal(), date(2026, 12, 28))
        assert plan.envios[1][1].fecha_inicial == date(2026, 12, 24)
        ruta, = seleccionar_xmls(cfg, 'A')
        ruta.unlink()
        plan = planificar(cat, cfg, 'A', principal(), CORTE)
        assert plan.envios[1][1].fecha_inicial == plan.envios[1][1].fecha_final == date(2026, 12, 5)


def test_metadata_completa_verifica_uuid_de_boveda_sin_catalogar(cfg):
    from conxml.boveda import copiar_xmls
    from conxml.cfdi import parse_comprobante
    with ZipFile(BytesIO(paquete())) as z:
        ruta = Path(z.extract('otro-nombre.xml', cfg.base / 'externa'))
    assert copiar_xmls(ruta.parent, cfg, 'A', RFC).copiados == 1
    uuid = parse_comprobante(ruta).uuid.upper()
    with Catalogo(cfg.db_path) as cat:
        assert len(planificar(cat, cfg, 'A', principal(), CORTE).envios) == 2
        datos = {uuid: dict(tipo='P', fecha='2026-12-05T12:00:00', sat='Vigente')}
        cat.conn.execute("INSERT INTO cotejo_sat VALUES (?,?,?,?,?,?,?,?)",
                         ('A', RFC, '2026-12', 'Emitidos', 'SAT', '2027-01-01', 1, json.dumps(datos)))
        assert len(planificar(cat, cfg, 'A', principal(), CORTE).envios) == 1
        datos['OTRO'] = datos[uuid]
        cat.conn.execute("UPDATE cotejo_sat SET datos=?", (json.dumps(datos),))
        plan = planificar(cat, cfg, 'A', principal(), CORTE)
        assert plan.envios[1][1].fecha_inicial == plan.envios[1][1].fecha_final == date(2026, 12, 5)


def test_seguimiento_conserva_clase_y_respuesta_sat_con_resumen_rep(cfg):
    with Catalogo(cfg.db_path) as cat:
        plan = planificar(cat, cfg, "A", principal(), CORTE)
        enviar(cat, SimpleNamespace(solicitar=lambda f: aceptar(f.tipo_comprobante or 'todos')), 'A', plan)
        datos = dict(cat.obtener_solicitud_descarga('P'))
    sat = SimpleNamespace(verificar=lambda *a: RespuestaSAT(estado=3, mensaje="Solicitud Aceptada", numero_cfdis=1, paquetes=['P1']),
                          descargar_paquete=lambda *a: paquete())
    resultado = procesar_solicitud(sat, cfg.db_path, datos, cfg)
    assert resultado.recuperada
    with Catalogo(cfg.db_path) as cat:
        extra, base = cat.solicitudes_descarga_cliente("A")
        assert extra['clase'] == 'Complementaria' and extra['recuperado']
        assert extra['mensaje'].startswith('Catálogo: 1 de 1 REP con pago del 01/11/26 al 30/11/26. Solicitud Aceptada')
        assert base['clase'] == 'Principal' and not base['recuperado']
        assert not planificar(cat, cfg, 'A', principal(), CORTE).envios


def test_huecos_intermedios_no_generan_mas_de_dos_envios(cfg):
    with Catalogo(cfg.db_path) as cat:
        for dia in (1, 12, 23):
            fecha = f'2026-12-{dia:02d}'
            cat.guardar_solicitud_descarga(cliente='A', rfc=RFC, direccion='Emitidos',
                fecha_inicial=fecha, fecha_final=fecha, tipo_comprobante='P',
                id_sat=fecha, estado=2, cod_estatus='5000', mensaje='En proceso')
        plan = planificar(cat, cfg, 'A', principal(), CORTE)
        assert len(plan.envios) == 2
        extra = plan.envios[1][1]
        assert (extra.fecha_inicial.day, extra.fecha_final.day) == (2, 22)
        assert any("fechas separadas" in aviso for aviso in plan.avisos)


def test_respuesta_sin_folio_principal_no_pierde_complementaria(cfg):
    with Catalogo(cfg.db_path) as cat:
        plan = planificar(cat, cfg, "A", principal(), CORTE)
        respuestas = iter([RespuestaSAT(cod_estatus="5004"), aceptar("extra")])
        enviar(cat, SimpleNamespace(solicitar=lambda filtro: next(respuestas)), 'A', plan)
        assert plan.errores == ["Principal sin folio: 5004"]
        assert plan.registrados == ["extra"]
        assert planificar(cat, cfg, "A", principal(), CORTE).envios == [('Principal', principal())]
