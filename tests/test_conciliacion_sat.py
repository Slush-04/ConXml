import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from conxml.config import Config
from conxml.catalog.db import Catalogo
from conxml import conciliacion as m
from conxml.sat import conciliar as sat
from conxml.sat.descarga_masiva import RespuestaSAT

RFC = "EKU9003173C9"
UUID = "123E4567-E89B-12D3-A456-426614174000"
P = m.Periodo("a", RFC, "2024-02", "Emitidos")
TXT = ("Uuid~RfcEmisor~NombreEmisor~RfcReceptor~NombreReceptor~RfcPac~FechaEmision~FechaCertificacionSat~Monto~EfectoComprobante~Estatus~FechaCancelacion\n"
       f"{UUID}~{RFC}~=PRUEBA~XAXX010101000~General~SAT970701NX3~2024-02-01 09:15:00~2024-02-01 09:20:00~1160.00~I~1~\n").encode()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path))
    config = Config()
    with Catalogo(config.db_path) as db:
        db.crear_cliente("a","Primero",RFC)
        db.crear_cliente("b","Segundo","ABC010101AA1")
    return config


def zip_de(nombre, datos):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(nombre, datos)
    return buffer.getvalue()


class Simulado:
    fiel = SimpleNamespace(rfc=RFC)
    def __init__(self):
        self.envios = []
        self.listo = False

    def solicitar(self, filtro):
        self.envios.append(filtro.metadatos)
        return RespuestaSAT(id_solicitud="meta" if filtro.metadatos else "xml")

    def verificar(self, rfc, solicitud):
        if not self.listo:
            return RespuestaSAT(estado=2)
        return RespuestaSAT(estado=3, numero_cfdis=1, paquetes=[solicitud])

    def descargar_paquete(self, rfc, paquete):
        if paquete == "meta":
            return zip_de("m.txt", TXT)
        return zip_de("comprobante.xml", (Path(__file__).parent/"fixtures/ingreso_iva.xml").read_bytes())


def test_solicitar_reanudar_y_recuperar(cfg):
    api = Simulado()
    sat.ejecutar(cfg,[P],api,"sat",esperas=[0])
    assert m.comparar(cfg,P)["cierre"]=="Pendiente SAT"
    with pytest.raises(ValueError):
        sat.solicitar(cfg,P,api)
    api.listo = True
    sat.ejecutar(cfg,[P],api,"avance",esperas=[0])
    assert m.comparar(cfg,P)["faltan"]==1
    uuids = sat.ejecutar(cfg,[P],api,"recuperar",esperas=[0])
    assert uuids=={UUID}
    r=m.comparar(cfg,P,recuperados=uuids)
    assert r["cierre"]=="Conciliado" and r["filas"][0]["recuperado"]
    assert m.aviso(cfg.db_path,"a")==("2024-02",0,0)
    assert m.aviso(cfg.db_path,"b") is None
    assert api.envios == [True,False]
    salida=P.carpeta(cfg)/"reporte.xlsx"
    m.exportar(salida,P,r["filas"],m.historial(cfg,"a",RFC,2024),{"Emitidos":r})
    wb=load_workbook(salida)
    assert {"Faltantes vigentes", "XML dañados", "Diferencias reales", "Recuperar", "Revisar"} <= set(wb.sheetnames)
    assert next(c for c in wb["Conciliación"][2] if c.value == "=PRUEBA").data_type == "s"
    Path(r["filas"][0]["ruta"]).write_bytes(b"mal")
    assert m.comparar(cfg,P)["filas"][0]["estado"]=="XML dañado"


def test_aislamiento_cancelado(cfg):
    m.guardar_fuente(cfg,P,[TXT.replace(b"~1~",b"~0~")])
    r=m.comparar(cfg,P)
    assert r["diferencias"] == r["revisar"] == 0
    assert r["faltan"] == 1 and r["filas"][0]["estado"] == "Cancelado"
    with Catalogo(cfg.db_path) as cat, cat.conn as db:
        db.execute("UPDATE cotejo_resultado SET estado='XML faltante'")
    assert m.aviso(cfg.db_path,"a") == (P.mes,0,0)
    assert r["cancelados"]==1 and not sat.solicitar(cfg,P,Simulado(),"CFDI")
    for p in [m.Periodo("b","ABC010101AA1",P.mes,P.direccion),m.Periodo("a",RFC,P.mes,"Recibidos"),
              m.Periodo("a",RFC,"2024-03",P.direccion)]:
        with pytest.raises(ValueError):
            m.guardar_fuente(cfg,p,[TXT])
    with pytest.raises(ValueError):
        m.guardar_fuente(cfg,P,[TXT],cantidad=2,pedido="S")
    assert m.comparar(cfg,P)["cancelados"]==1


def test_envio_incierto(cfg):
    api=Simulado()
    def fallo(filtro):
        raise TimeoutError
    api.solicitar=fallo
    with pytest.raises(TimeoutError):
        sat.solicitar(cfg,P,api)
    with pytest.raises(ValueError,match="pendiente"):
        sat.solicitar(cfg,P,api)
    sat.liberar(cfg,P)
    assert not sat.pedidos(cfg,P)


def test_reparar_sin_sobrescribir_y_visor(cfg, monkeypatch):
    from conxml.catalog.visor import ConsultaVisor, LectorVisor
    from conxml.catalog.filas_visor import COLUMNAS
    from conxml.sat import soap
    api = Simulado()
    api.listo = True
    sat.ejecutar(cfg, [P], api, "sat")
    sat.ejecutar(cfg, [P], api, "recuperar")
    danado = Path(m.comparar(cfg, P)["filas"][0]["ruta"])
    danado.write_bytes(b"corrupto")
    assert sat.ejecutar(cfg, [P], api, "recuperar") == {UUID}
    assert danado.read_bytes() == b"corrupto"
    assert m.comparar(cfg, P)["cierre"] == "Conciliado"
    monkeypatch.setattr(soap, "consultar", lambda *args: soap.ResultadoEstatus("Cancelado"))
    assert sat.validar(cfg, [P], {UUID}) == 0
    assert m.comparar(cfg, P)["diferencias"] == 1
    with Catalogo(cfg.db_path) as cat:
        cat.guardar_seleccion_boveda("a", [UUID])
        visor = LectorVisor(cat, ConsultaVisor("a", "cfdi40", orden="cotejo"))
        assert visor.pagina().filas[0][1][COLUMNAS["cfdi40"].index("cotejo")] == "Estatus diferente"
        assert not cat.conn.execute("SELECT estatus FROM comprobantes").fetchone()[0]


def test_no_cerrar_con_conteo_ausente_o_archivo_manual(cfg):
    api = Simulado()
    sat.solicitar(cfg, P, api)
    api.verificar = lambda *args: RespuestaSAT(estado=3)
    assert sat.seguir(cfg, P, api) is None
    assert m.comparar(cfg, P)["cierre"] == "Pendiente SAT"
    api.verificar = lambda *args: RespuestaSAT(estado=3, conteo_explicito=True)
    assert sat.seguir(cfg, P, api) == set()
    assert m.comparar(cfg, P)["cierre"] == "Conciliado"
    m.guardar_fuente(cfg, P, [TXT.splitlines()[0]])
    assert m.comparar(cfg, P)["cierre"] == "Cobertura sin confirmar"
    with pytest.raises(ValueError):
        sat.ejecutar(cfg, [P, m.Periodo("b","ABC010101AA1",P.mes,"Recibidos")],api,"sat")
    assert len(api.envios)==1


def test_vista_sin_red_y_cambio_de_cliente(cfg, monkeypatch):
    import tkinter as tk
    import customtkinter as ctk
    from conxml.ui.pantalla_conciliacion import PantallaConciliacion, VISTAS
    from conxml.ui import theme
    theme.configurar_ctk()
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin display")
    try:
        m.guardar_fuente(cfg,P,[TXT])
        m.comparar(cfg,P)
        monkeypatch.setattr(sat, "abrir", lambda *args: pytest.fail("No debe abrir la e.firma"))
        app=SimpleNamespace(db_path=cfg.db_path, cliente_actual="a", _ocupada=False,
            ejecutar=lambda fn,cb,*a: cb(fn()) or True, actualizar_cotejo=lambda: None)
        vista=PantallaConciliacion(root,app)
        vista.pack(fill="both",expand=True)
        root.geometry("1000x720")
        vista.al_mostrar()
        root.update()
        assert vista.filas[0]["uuid"]==UUID
        assert "Emitidos · Metadatos importados" in vista.info.cget("text")
        assert "Recibidos · Sin metadatos guardados" in vista.info.cget("text")
        assert vista.metricas[-1].cget("text") == "—"
        originales = vista.filas
        vista.filas = [dict(originales[0], uuid=str(i)) for i in range(vista.tabla.TAM_PAGINA + 1)]
        vista.vista.set("Comprobantes")
        vista.mostrar()
        vista.tabla.selection_set("0")
        vista.tabla.cambiar_pagina(1)
        assert not vista.seleccion()
        assert len(vista.visibles) == 1
        vista.tabla.selection_set("0")
        assert vista.seleccion() == [vista.filas[-1]]
        vista.filas = originales
        for nombre in VISTAS:
            vista.vista.set(nombre)
            vista.mostrar()
            root.update_idletasks()
            if nombre == "Resumen":
                assert "Control mensual" not in VISTAS
                assert not hasattr(vista, "importes")
                assert "Moneda" not in m.CONTROL.values()
                assert vista.tipo._oculto_barra and "tipo" not in vista.tabla["columns"]
                assert "danados" not in vista.tabla["columns"]
                assert "faltantes_vigentes" in vista.tabla["columns"]
                monkeypatch.setattr(vista.tabla, "identify_row", lambda y: "2")
                vista.abrir(SimpleNamespace(y=1))
                ventana = vista.desglose
                assert ventana.tabs.cget("values") == ["Importes (1)", "Faltantes y dañados (1)", "Todos los CFDI (1)"]
                for nombre_grupo in ventana.grupos:
                    ventana.ver(nombre_grupo)
                    root.update()
                assert ventana.tabla.set("0", "tipo") == "INGRESO"
                ventana.destroy()
                from conxml.ui.pantalla_conciliacion import DesgloseMensual
                mes = vista.control[2]
                original = mes["comprobantes"][0]
                cancelados = [dict(original, sat="Cancelado", estado=estado)
                              for estado in ("XML faltante", "XML dañado", "Datos diferentes")]
                vigentes = [original, dict(original, estado="XML dañado")]
                ventana = DesgloseMensual(vista, dict(mes, comprobantes=vigentes + cancelados))
                assert ventana.grupos["Faltantes y dañados"] == vigentes
                assert ventana.grupos["Cancelados"] == cancelados
                assert "Diferencias reales" not in ventana.grupos
                ventana.destroy()
                ventana = DesgloseMensual(vista, dict(mes, comprobantes=cancelados))
                assert ventana.tabs.cget("values") == ["Importes (3)", "Cancelados (3)", "Todos los CFDI (3)"]
                ventana.destroy()
                assert vista.visibles[2]["importe_sat"] == 1160
                assert vista.visibles[2]["diferencia"] == 1160
                vista.tipo.set("EGRESO")
                vista.mostrar()
                assert len(vista.visibles) == 24
                vista.tipo.set("Todos")
                vista.mostrar()
                assert len(vista.visibles)==24
                assert vista.visibles[2]["faltantes_vigentes"] == 1
                assert vista.tabla.item("2", "tags") == ("mes_activo",)
                assert vista.tabla.item("3", "tags") == ("mes_activo",)
                assert vista.tabla.item("4", "tags") == ()
                assert sat.recuperar_local(cfg, P, [Path(__file__).parent/"fixtures/ingreso_iva.xml"]) == {UUID}
                vista.cargar("ver")
                assert vista.visibles[2]["faltantes_vigentes"] == 0
                assert "faltantes_vigentes" not in vista.tabla["columns"]
                assert vista.visibles[2]["locales"] == 1
                assert vista.visibles[2]["importe_local"] == 1160
                assert vista.visibles[2]["diferencia"] == 0
                assert [vista.tabla.set("2", k) for k in ("importe_sat", "importe_local", "diferencia")] == [
                    "$1,160.00", "$1,160.00", "$0.00"]
                vista.detalle.set("Historial")
                vista.mostrar()
                assert len(vista.visibles)==1
                assert vista.visibles[0]["faltantes"] == 1
                assert "importe_sat" not in vista.tabla["columns"]
                monkeypatch.setattr(vista.tabla, "identify_row", lambda y: "0")
                vista.abrir(SimpleNamespace(y=1))
                assert vista.vista.get() == "Pendientes" and vista.periodos_visibles == [P]
            elif nombre != "Visor fiscal SAT":
                assert vista.detalle._oculto_barra
        assert len(m.historial(cfg,"a",RFC,2024))==1
        app.cliente_actual="b"
        vista.al_mostrar()
        assert not vista.filas and not vista.historia and all("importe_sat" not in f for f in vista.visibles)
        assert len(vista.visibles) == 24
        assert all(f["cierre"] == "Sin metadatos" and "total" not in f for f in vista.visibles)
        assert RFC not in vista.info.cget("text")
    finally:
        root.destroy()


def test_flujo_local_incorpora_y_exporta_sin_sesion(cfg, tmp_path, monkeypatch):
    from conxml.ui.pantalla_conciliacion import revisar
    def prohibido(*_args, **_kwargs):
        pytest.fail("La conciliación local no debe solicitar e.firma ni contactar al SAT.")
    for nombre in ("abrir", "ejecutar", "validar"):
        monkeypatch.setattr(sat, nombre, prohibido)
    meta = tmp_path / "metadatos.txt"
    meta.write_bytes(TXT)
    conciliacion, _, _ = revisar(cfg, [P], "importar", [meta])
    assert conciliacion["Emitidos"]["faltan"] == 1

    archivo = tmp_path / "descargado.zip"
    xml = (Path(__file__).parent/"fixtures/ingreso_iva.xml").read_bytes()
    archivo.write_bytes(zip_de("comprobante.xml", xml))
    resultados, historia, nota = revisar(cfg, [P], "incorporar", [archivo], {UUID})
    resumen = resultados["Emitidos"]
    assert "XML incorporados · 1" == nota
    assert resumen["faltan"] == 0
    assert resumen["filas"][0]["estado"] == "Conciliado"
    assert resumen["filas"][0]["recuperado"]
    assert resumen["cierre"] == "Cobertura sin confirmar"
    assert historia[0]["recuperados"] == 1
    otro = m.Periodo("b", "ABC010101AA1", P.mes, "Emitidos")
    assert not m.comparar(cfg, otro, registrar=False)["filas"]
    assert not m.historial(cfg, "b", otro.rfc, P.mes[:4])

    salida = tmp_path / "reporte.xlsx"
    m.exportar(salida, P, resumen["filas"], historia, resultados)
    with salida.open("rb") as entrada:
        wb = load_workbook(entrada, read_only=True)
        assert {"Conciliación", "Pendientes", "Cancelados", "Historial"} <= set(wb.sheetnames)
        hoja = wb["Conciliación"]
        columnas = [celda.value for celda in hoja[1]]
        assert hoja.cell(2, columnas.index("UUID") + 1).value == UUID
        wb.close()


@pytest.mark.parametrize("invalido", ["RFC ajeno", "datos distintos", "UUID con dos contenidos"])
def test_recuperacion_local_rechaza_lote_antes_de_persistir(cfg, tmp_path, invalido):
    m.guardar_fuente(cfg, P, [TXT])
    xml = (Path(__file__).parent / "fixtures/ingreso_iva.xml").read_bytes()
    primer = tmp_path / "primero.xml"
    primer.write_bytes(xml)
    if invalido == "RFC ajeno":
        alterado = xml.replace(RFC.encode(), b"ABC010101AA1")
    elif invalido == "datos distintos":
        import re
        alterado = re.sub(rb'(?<![A-Za-z])Total="[^"]*"', b'Total="22.00"', xml, count=1)
    else:
        alterado = xml + b"\n<!-- Otra version local -->"
    assert alterado != xml
    segundo = tmp_path / "segundo.xml"
    segundo.write_bytes(alterado)
    with pytest.raises(ValueError):
        sat.recuperar_local(cfg, P, [primer, segundo], {UUID})
    with Catalogo(cfg.db_path) as db:
        assert db.conn.execute("SELECT COUNT(*) FROM comprobantes").fetchone()[0] == 0
    assert m.comparar(cfg, P, registrar=False)["faltan"] == 1


def test_vista_sin_red_descargas_explicitas_y_regreso(cfg, monkeypatch):
    import tkinter as tk
    import customtkinter as ctk
    from conxml.ui import descarga_conciliacion as ventana
    from conxml.ui.pantalla_conciliacion import PantallaConciliacion
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin display")
    try:
        api = Simulado()
        api.listo = True
        eventos = []
        api.cerrar = lambda: eventos.append("cerrar")
        def abrir(config, periodo, clave):
            assert periodo == P and clave == "simulada"
            eventos.append("abrir")
            return api
        monkeypatch.setattr(sat, "abrir", abrir)
        monkeypatch.setattr(ventana.simpledialog, "askstring", lambda *a, **kw: "simulada")
        monkeypatch.setattr(ventana.messagebox, "askyesno", lambda *a, **kw: True)
        def navegar(clave):
            eventos.append(clave)
            if clave == "cotejo":
                local.al_mostrar()
        app = SimpleNamespace(db_path=cfg.db_path, cliente_actual="a", _ocupada=False,
            ejecutar=lambda fn, cb, *a: cb(fn()) or True, actualizar_cotejo=lambda: None,
            navegar=navegar, _crear_pantalla=lambda clave: local)
        local = PantallaConciliacion(root, app)
        app._pantallas = {"cotejo": local}
        local.periodo_inicial = P
        local.al_mostrar()
        local.menu.invoke("Ir a Descargas SAT")
        assert eventos == ["descargas"] and not api.envios
        panel = ctk.CTkFrame(root)
        panel.app = app
        for accion in ("Solicitar metadatos", "Recuperar faltantes"):
            dialogo = ventana.DescargaConciliacion(panel, "a", RFC)
            assert dialogo.periodo() == P
            dialogo.accion.set(accion)
            dialogo.iniciar()
        assert api.envios == [True, False]
        assert eventos == ["descargas"] + ["abrir", "cerrar", "cotejo"]*2
        assert local.resumen[P.direccion]["cierre"] == "Conciliado"
        assert local.historia[0]["recuperados"] == 1
        local.cargar("local")
        assert local.historia[0]["recuperados"] == 0
        assert local.filas[0]["recuperado"]
        destino = P.carpeta(cfg) / "reabierto.xlsx"
        m.exportar(destino, P, local.filas, local.historia, local.resumen)
        wb = load_workbook(destino)
        assert wb["Recuperados"].max_row == 2
        wb.close()
        assert b"simulada" not in cfg.db_path.read_bytes()
    finally:
        root.destroy()


def test_descarga_rechaza_versiones_en_conflicto(cfg):
    api = Simulado()
    api.listo = True
    sat.ejecutar(cfg, [P], api, "sat")
    xml = (Path(__file__).parent/"fixtures/ingreso_iva.xml").read_bytes()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("1.xml", xml)
        z.writestr("2.xml", xml + b"\n")
    api.descargar_paquete = lambda *args: buffer.getvalue()
    with pytest.raises(ValueError, match="dos versiones"):
        sat.ejecutar(cfg, [P], api, "recuperar")
    assert m.comparar(cfg, P)["locales"] == 0


def test_rechazar_mezcla_y_respuesta_incompleta(cfg):
    from conxml.ui.pantalla_conciliacion import revisar
    with pytest.raises(ValueError):
        revisar(cfg, [P, m.Periodo("b", "ABC010101AA1", P.mes, "Recibidos")], "local")
    api = Simulado()
    sat.solicitar(cfg, P, api)
    assert m.aviso(cfg.db_path, "a") == (P.mes, 0, 1)
    with Catalogo(cfg.db_path) as cat, cat.conn as db:
        db.execute("UPDATE cotejo_pedido SET fecha='2024-02-10T12:00:00'")
    api.verificar = lambda *a: RespuestaSAT(estado=3, conteo_explicito=True)
    sat.seguir(cfg, P, api)
    assert m.comparar(cfg, P)["cierre"] != "Conciliado"


def test_recibidos_por_cliente_moneda_y_cancelaciones(cfg, tmp_path):
    recibido = m.Periodo("b", "ABC010101AA1", P.mes, "Recibidos")
    meta = TXT.replace(b"XAXX010101000", recibido.rfc.encode())
    xml = (Path(__file__).parent / "fixtures/ingreso_iva.xml").read_bytes()
    archivo = tmp_path / "entrada.xml"
    archivo.write_bytes(xml.replace(b"XAXX010101000", recibido.rfc.encode()))
    m.guardar_fuente(cfg, recibido, [meta])
    assert sat.recuperar_local(cfg, recibido, [archivo]) == {UUID}
    resultado = m.comparar(cfg, recibido)
    assert resultado["diferencias"] == 0
    assert not m.comparar(cfg, P, registrar=False)["filas"]
    m.guardar_fuente(cfg, recibido, [meta.replace(b"~1~", b"~0~")])
    fila = m.comparar(cfg, recibido)["filas"][0]
    assert fila["estado"] == "Cancelado" and Path(fila["ruta"]).is_file()
    m.guardar_fuente(cfg, recibido, [meta.replace(b"FechaCancelacion", b"FechaCancelacion~Moneda")
                                    .replace(b"~1~\n", b"~1~~USD\n")])
    resultado = m.comparar(cfg, recibido)
    assert resultado["filas"][0]["estado"] == "Datos diferentes"
    assert {g[2] for g in m.importes(resultado["filas"])} == {"MXN", "USD"}
    assert m.aviso(cfg.db_path, "b", P.mes, direccion="Recibidos") == (P.mes, 1, 0)
    assert m.aviso(cfg.db_path, "a", P.mes) is None


def test_no_reutiliza_credencial_ni_expone_error(cfg, monkeypatch):
    from conxml.ui.descarga_conciliacion import procesar
    secreto = ["simulada"]
    def error(config, periodo, password):
        raise RuntimeError(password)
    monkeypatch.setattr(sat, "abrir", error)
    mensaje = procesar(cfg, P, "sat", secreto)
    assert "simulada" not in mensaje and not secreto
    assert not sat.pedidos(cfg, P)
    assert not m.historial(cfg, P.cliente, P.rfc, 2024)


@pytest.mark.parametrize("pendiente", [False, True])
def test_vista_semiautomatica_indicadores_y_tabla(cfg, monkeypatch, pendiente, tmp_path):
    import tkinter as tk
    import customtkinter as ctk
    from conxml.ui.pantalla_conciliacion import PantallaConciliacion
    from conxml.ui.pantalla_descargas import PantallaDescargas
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin display")
    try:
        api = Simulado()
        api.listo = True
        llamadas = []
        api.cerrar = lambda: llamadas.append("fin")
        monkeypatch.setattr(sat, "abrir", lambda *args: api)
        mensajes = []
        def preguntar(titulo, mensaje, **kw):
            mensajes.append(mensaje)
            llamadas.append("clave")
            return "simulada"
        monkeypatch.setattr("tkinter.simpledialog.askstring", preguntar)
        app = SimpleNamespace(db_path=cfg.db_path, cliente_actual="a", _ocupada=False,
            ejecutar=lambda fn, cb, *a: cb(fn()) or True, actualizar_cotejo=lambda: None)
        local = PantallaConciliacion(root, app)
        local.periodo_inicial = P
        local.al_mostrar()
        assert local.recuperar._oculto_barra
        assert not hasattr(local, "modo")
        assert "Sin metadatos guardados" in local.info.cget("text")
        monkeypatch.setattr(sat.time, "sleep", lambda _: None)
        api.listo = not pendiente
        local.iniciar.invoke()
        if pendiente:
            assert "Solicitud de metadatos · En proceso" in local.info.cget("text")
            assert not local.avance._oculto_barra
            api.listo = True
            local.avance.invoke()
        assert api.envios == [True]
        assert "Metadatos del SAT guardados" in local.info.cget("text")
        assert local.iniciar.cget("text") == "Actualizar metadatos"
        assert local.vista.get() == "Pendientes"
        local.indicador(0)
        assert len(local.visibles) == 1 and not local.recuperar._oculto_barra
        assert [v.cget("text") for v in local.metricas] == ["1","0","0","0","0.0 %","0.0 %"]
        assert local.tipo.cget("values") == ["Todos", "INGRESO", "EGRESO", "NÓMINA", "PAGO", "TRASLADO"]
        assert local.tipo._oculto_barra
        local.vista.set("Comprobantes")
        local.tipo.set("INGRESO")
        local.mostrar()
        assert not local.tipo._oculto_barra
        assert local.tabla.set("0", "tipo") == "INGRESO"
        assert local.visibles[0]["tipo"] == "I"
        local.tipo.set("NÓMINA")
        local.mostrar()
        assert not local.visibles and local.recuperar._oculto_barra
        local.vista.set("Pendientes")
        local.filtro_accion.set("Revisar")
        local.mostrar()
        destino = tmp_path / "reporte.xlsx"
        monkeypatch.setattr("tkinter.filedialog.asksaveasfilename", lambda **kw: str(destino))
        monkeypatch.setattr("conxml.ui.pantalla_conciliacion.abrir_local", lambda ruta: None)
        for opcion, cantidad in ((1, 1), (0, 2)):
            local.exportacion.invoke(opcion)
            libro = load_workbook(destino)
            assert libro["Pendientes"].max_row == cantidad
            tabla = libro["Resumen"]
            assert tabla.cell(2, [v.value for v in tabla[1]].index("Recuperar") + 1).value == cantidad - 1
            libro.close()
        local.tipo.set("Todos")
        local.filtro_accion.set("Revisar")
        local.mostrar()
        assert not local.visibles and local.recuperar._oculto_barra
        local.filtro_accion.set("Recuperar")
        local.mostrar()
        assert local.visibles[0]["accion"] == "Recuperar" and not local.recuperar._oculto_barra
        local.tabla.selection_set("0")
        local.recuperar.invoke()
        assert api.envios == [True, False]
        assert llamadas == ["clave","fin"] * (3 if pendiente else 2)
        assert "una vez por semana" in mensajes[0] and "días 1 y 5" in mensajes[0]
        assert all("Frecuencia recomendada" not in texto for texto in mensajes[1:])
        monkeypatch.setattr("tkinter.simpledialog.askstring", lambda _, texto, **kw: mensajes.append(texto))
        local.iniciar.invoke()
        assert "Último guardado" in mensajes[-1] and "Frecuencia recomendada" in mensajes[-1]
        assert api.envios == [True, False]
        monkeypatch.setattr("tkinter.simpledialog.askstring", preguntar)
        assert local.recuperar._oculto_barra
        assert [v.cget("text") for v in local.metricas][-2:] == ["100.0 %","100.0 %"]
        for i, n in enumerate([0,0,0,0,1,1,1,1,1]):
            local.indicador(i)
            assert len(local.visibles) == n
        ruta = Path(local.filas[0]["ruta"])
        assert ruta.resolve().is_relative_to(tmp_path.resolve())
        m.guardar_fuente(cfg, P, [TXT.replace(b"1160.00", b"1161.00")])
        local.cargar("ver")
        assert [v.cget("text") for v in local.metricas][-2:] == ["100.0 %","0.0 %"]
        local.indicador(3)
        assert local.visibles[0]["motivo"] == "Comparar total" and local.recuperar._oculto_barra
        cancelado = TXT.splitlines(True)[1].replace(UUID.encode(), (UUID[:-1]+"1").encode()).replace(b"~1~", b"~0~")
        m.guardar_fuente(cfg, P, [TXT + cancelado])
        local.cargar("ver")
        assert local.metricas[2].cget("text") == "1"
        assert local.metricas[4].cget("text") == "100.0 %"
        local.indicador(4)
        assert [f["uuid"] for f in local.visibles] == [UUID]
        m.guardar_fuente(cfg, P, [TXT.replace(b"1160.00", b"1161.00")])
        ruta.write_text("dañado")
        local.cargar("ver")
        assert [v.cget("text") for v in local.metricas] == ["0","1","0","0","0.0 %","0.0 %"]
        local.indicador(1)
        assert not local.recuperar._oculto_barra and local.visibles[0]["accion"] == "Recuperar"
        m.guardar_fuente(cfg, P, [TXT.replace(b"~1~", b"~0~")])
        local.cargar("ver")
        local.indicador(2)
        assert local.visibles[0]["accion"] == "Sin acción" and local.recuperar._oculto_barra
        assert [v.cget("text") for v in local.metricas][:5] == ["0","0","1","0","—"]
        local.vista.set("Pendientes")
        local.indicador(None)
        assert not local.visibles
        panel = PantallaDescargas(root, app)
        panel._renderizar_historial([])
        assert len(panel._tabla.get_children()) == 2
        assert panel._tipo_historial.cget("values") == ["Sin filtro", "Conciliación"]
        registro = dict(id_sat="OTRO", tipo_comprobante="P", clase="Complementaria", direccion="Emitidos",
                        fecha_inicial="2024-02-01", fecha_final="2024-02-29", estado=2, mensaje="",
                        cod_estatus="", numero_cfdis=0)
        panel._renderizar_historial([registro])
        assert set(panel._tipo_historial.cget("values")[1:]) == {
            panel._tabla.set(i, "clase") for i in panel._tabla.get_children()}
        panel._tipo_historial.set("Complementaria · Pago")
        panel._renderizar_historial([registro])
        assert panel._tabla.get_children() == ("OTRO",)
        panel._tipo_historial.set("Conciliación")
        panel._renderizar_historial([registro])
        assert len(panel._tabla.get_children()) == 2
        assert all(r[4]=="Completada" and r[6]==1 for r in m.solicitudes(cfg.db_path,"a"))
        app.cliente_actual="b"
        panel._renderizar_historial([])
        assert not panel._tabla.get_children()
    finally:
        root.destroy()


def test_avance_automatico_no_repite_metadatos(cfg, monkeypatch):
    api = Simulado()
    api.cerrar = lambda: None
    monkeypatch.setattr(sat, "abrir", lambda *args: api)
    monkeypatch.setattr(sat.time, "sleep", lambda _: None)
    sat.conciliar(cfg,[P],"sat",["simulada"],automatico=True)
    assert m.solicitudes(cfg.db_path,"a")[0][4]=="En proceso"
    api.listo=True
    sat.conciliar(cfg,[P],"avance",["simulada"],automatico=True)
    assert api.envios==[True,False]
    assert m.comparar(cfg,P,registrar=False)["cierre"]=="Conciliado"


@pytest.mark.parametrize("estado,motivo", [(4,"Error"),(5,"Rechazada"),(6,"Vencida")])
def test_diagnostico_folio_sin_reenvio(cfg, estado, motivo):
    api = Simulado()
    sat.solicitar(cfg, P, api)
    api.verificar = lambda *_: RespuestaSAT(estado=estado, codigo_estado_solicitud="5002", cod_estatus="5000")
    with pytest.raises(ValueError, match=motivo):
        sat.seguir(cfg, P, api)
    assert sat.pedidos(cfg,P)[0][2] == motivo+" · SAT 5002"
    with pytest.raises(ValueError):
        sat.solicitar(cfg,P,api)
    assert len(api.envios)==1


def test_estado_metadatos_con_actualizacion_pendiente(cfg):
    from conxml.ui.pantalla_conciliacion import estado_metadatos, porcentaje
    m.guardar_fuente(cfg, P, [TXT])
    sat.solicitar(cfg, P, Simulado())
    estado = estado_metadatos(P.direccion, m.comparar(cfg, P, registrar=False))
    assert "Metadatos importados" in estado and "1 CFDI" in estado
    assert "Actualización de metadatos · En proceso" in estado
    assert porcentaje(9999, 10000) != "100.0 %"
    assert porcentaje(0, 0) == "—"


def test_seguimiento_en_otra_pantalla_sin_recuperar_xml(cfg, monkeypatch):
    from conxml.sat import metadatos
    from conxml.ui import seguimiento_metadatos as ui
    api = Simulado()
    api.cerrar = lambda: None
    monkeypatch.setattr(sat, "abrir", lambda *_: api)
    monkeypatch.setattr(sat, "ClienteDescargaSAT", lambda firma: api)
    avisos, turnos = [], []
    monkeypatch.setattr(ui.messagebox, "showinfo", lambda titulo, texto, **kw: avisos.append(texto))
    app = SimpleNamespace(cliente_actual="a", _ocupada=False, _cierre_solicitado=False,
        after=lambda ms, fn: turnos.append((ms, fn)) or len(turnos), grab_current=lambda: None,
        _pantalla_actual=object(), _pantallas={}, actualizar_cotejo=lambda: None,
        ejecutar=lambda fn, callback, texto: callback(fn()) or True)
    monitor = ui.SeguimientoMetadatos(app)
    secreto = ["prueba"]
    lote = metadatos.iniciar(cfg, [P], "sat", secreto)
    monitor.recibir(lote)
    assert not secreto and not avisos and P in monitor.activos
    app._ocupada = True
    assert turnos[0][0] == 60000
    turnos.pop()[1]()
    assert turnos[0][0] == 5000
    app._ocupada = False
    turnos.pop()[1]()
    assert not avisos and len(turnos) == 1
    api.listo = True
    turnos.pop()[1]()
    assert not turnos and not monitor.activos and lote[0].firma is None
    assert len(avisos) == 1 and "Metadatos listos" in avisos[0] and "Emitidos" in avisos[0]
    assert api.envios == [True] and m.comparar(cfg, P, registrar=False)["faltan"] == 1


@pytest.mark.parametrize("caso", ["expirada", "otra_solicitud", "red", "rechazo", "sin_folio", "cero"])
def test_protecciones_seguimiento(cfg, monkeypatch, caso):
    from conxml.sat import metadatos
    api = Simulado()
    api.cerrar = lambda: None
    monkeypatch.setattr(sat, "abrir", lambda *_: api)
    monkeypatch.setattr(sat, "ClienteDescargaSAT", lambda firma: api)
    if caso == "sin_folio":
        api.solicitar = lambda *_: RespuestaSAT(cod_estatus="5005", mensaje="secreto")
    r, = metadatos.iniciar(cfg, [P], "sat", ["secreto"])
    if caso == "sin_folio":
        assert r.firma is None and "5005" in r.mensaje and "secreto" not in r.mensaje
        return
    def prohibido(*args):
        pytest.fail("No debe consultar ni descargar este folio")
    api.verificar = prohibido
    if caso == "expirada":
        r.vence = 0
    if caso == "otra_solicitud":
        with Catalogo(cfg.db_path) as cat, cat.conn as db:
            db.execute("UPDATE cotejo_pedido SET tipo='CFDI', solicitud='otro'")
    if caso == "red":
        def fallo(*args):
            raise TimeoutError("secreto")
        api.verificar = fallo
        for _ in range(2):
            metadatos.revisar(cfg, r)
            assert r.firma is not None and "secreto" not in r.mensaje
    if caso == "rechazo":
        api.verificar = lambda *_: RespuestaSAT(estado=5, codigo_estado_solicitud="5002")
    if caso == "cero":
        api.verificar = lambda *_: RespuestaSAT(estado=3, numero_cfdis=0, conteo_explicito=True)
    metadatos.revisar(cfg, r)
    assert r.firma is None and api.envios == [True] and "secreto" not in r.mensaje
    assert r.lista == (caso == "cero")
    if caso == "rechazo":
        assert "5002" in r.mensaje and "límite" in r.mensaje
    if caso == "cero":
        assert "0 CFDI" in r.mensaje and not sat.pedidos(cfg, P)


def test_seguimiento_desde_pantalla_pausa_y_reanuda(cfg, monkeypatch):
    import tkinter as tk
    import customtkinter as ctk
    from conxml.ui import seguimiento_metadatos as ui
    from conxml.ui.pantalla_conciliacion import PantallaConciliacion
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin display")
    try:
        api = Simulado()
        api.cerrar = lambda: None
        avisos, turnos = [], {}
        monkeypatch.setattr(sat, "abrir", lambda *_: api)
        monkeypatch.setattr(sat, "ClienteDescargaSAT", lambda firma: api)
        monkeypatch.setattr("tkinter.simpledialog.askstring", lambda *a, **kw: "simulada")
        monkeypatch.setattr(ui.messagebox, "showinfo", lambda titulo, texto, **kw: avisos.append(texto))
        app = SimpleNamespace(cliente_actual="a", db_path=cfg.db_path, _ocupada=False, _cierre_solicitado=False,
            after=lambda ms, fn: turnos.setdefault(ms, fn) and ms, after_cancel=turnos.pop,
            grab_current=lambda: None, actualizar_cotejo=lambda: None,
            ejecutar=lambda fn, cb, texto: cb(fn()) or True)
        monitor = app.seguimiento_metadatos = ui.SeguimientoMetadatos(app)
        vista = app._pantalla_actual = PantallaConciliacion(root, app)
        app._pantallas = {"cotejo": vista}
        vista.periodo_inicial = P
        vista.al_mostrar()
        vista.iniciar.invoke()
        assert "Seguimiento activo" in vista.info.cget("text")
        revision = monitor.activos[P]
        vista.menu.invoke("Pausar seguimiento de metadatos")
        assert revision.firma is None and not turnos and not monitor.activos
        assert "Consultar avance" in vista.info.cget("text")
        vista.avance.invoke()
        api.listo = True
        turnos.pop(60000)()
        assert len(avisos) == 1 and api.envios == [True]
        assert not monitor.activos and not turnos
        assert "Metadatos del SAT guardados" in vista.info.cget("text")
        assert not vista.recuperar._oculto_barra
    finally:
        root.destroy()


def test_mes_mixto_acciones_excluyentes_y_excel(cfg, tmp_path):
    """Los grupos se pueden cruzar, pero la acción de cada comprobante es única."""
    import json
    ids = [UUID[:-1] + str(i) for i in range(9)]
    cab, fila = TXT.splitlines(keepends=True)

    def linea(i):
        return fila.replace(UUID.encode(), ids[i].encode())

    xml = (Path(__file__).parent / "fixtures/ingreso_iva.xml").read_bytes()
    m.guardar_fuente(cfg, P, [cab + b"".join(linea(i) for i in range(9))])
    paquete = tmp_path / "xml.zip"
    with zipfile.ZipFile(paquete, "w") as z:
        for i in range(2, 9):
            z.writestr(str(i) + ".xml", xml.replace(UUID.encode(), ids[i].encode()))
    assert sat.recuperar_local(cfg, P, [paquete]) == set(ids[2:])
    filas = m.comparar(cfg, P)["filas"]
    for i in (2, 3):
        Path(filas[i]["ruta"]).write_bytes(b"XML roto")

    # 0 y 1 faltan, 2 y 3 dañados, 4 total, 5 solo local, 6 estatus, 7 y 8 coinciden.
    datos = [linea(i) for i in range(9)]
    for i in (1, 3, 7):
        datos[i] = datos[i].replace(b"~1~", b"~0~")
    datos[4] = datos[4].replace(b"1160.00", b"1150.00")
    datos[5] = b""
    with Catalogo(cfg.db_path) as cat, cat.conn as db:
        db.execute("UPDATE comprobantes SET estatus='Cancelado' WHERE uuid=?", (ids[6],))
    m.guardar_fuente(cfg, P, [cab + b"".join(datos)])
    resumen = m.comparar(cfg, P)
    filas = resumen["filas"]
    assert [resumen[k] for k in ("faltantes_vigentes", "danados", "cancelados", "reales")] == [1,1,3,3]
    assert [resumen[k] for k in ("recuperar", "revisar", "sin_validar", "diferencias")] == [2,3,0,5]
    assert [f["accion"] for f in filas] == [
        "Recuperar", "Sin acción", "Recuperar", "Sin acción", "Revisar", "Revisar", "Revisar", "Sin acción", "Sin acción"]
    assert [f["estado"] for f in filas[4:7]] == ["Datos diferentes", "Solo local", "Estatus diferente"]
    assert filas[4]["motivo"] == "Comparar total"
    assert filas[6]["motivo"] == "Comparar estatus"
    salida = tmp_path / "mes.xlsx"
    m.exportar(salida, P, filas, [], {P.direccion: resumen})
    libro = load_workbook(salida)
    for hoja, indices in (("Recuperar", [0,2]), ("Revisar", [4,5,6]), ("Pendientes", [0,2,4,5,6]),
                          ("Faltantes vigentes", [0]), ("XML dañados", [2]), ("Cancelados", [1,3,7]),
                          ("Diferencias reales", [4,5,6])):
        tabla = libro[hoja]
        col = [c.value for c in tabla[1]].index("UUID")
        assert [r[col].value for r in list(tabla.rows)[1:]] == [ids[i] for i in indices]
    libro.close()
    api = Simulado()
    assert sat.solicitar(cfg, P, api, "CFDI", set(ids))
    assert json.loads(sat.pedidos(cfg, P)[0][3]) == [ids[0], ids[2]]


def test_no_confundir_sin_metadatos_con_diferencias(cfg):
    api = Simulado()
    api.listo = True
    sat.ejecutar(cfg, [P], api, "sat")
    sat.ejecutar(cfg, [P], api, "recuperar")
    with Catalogo(cfg.db_path) as cat, cat.conn as db:
        db.execute("DELETE FROM cotejo_sat")
    resumen = m.comparar(cfg, P)
    assert resumen["sin_validar"] == 1
    assert resumen["reales"] == resumen["recuperar"] == resumen["revisar"] == 0
    assert resumen["filas"][0]["accion"] == "Sin validar"


def test_control_recibidos_otro_mes_separa_cancelados_y_conserva_historial(cfg, tmp_path):
    octubre = m.Periodo("b", "ABC010101AA1", "2024-10", "Recibidos")
    noviembre = m.Periodo("b", octubre.rfc, "2024-11", "Recibidos")
    meta = TXT.replace(b"XAXX010101000", octubre.rfc.encode()).replace(b"2024-02", b"2024-10")
    cancelado = meta.splitlines(True)[1].replace(UUID.encode(), (UUID[:-1]+"1").encode()).replace(b"~1~", b"~0~")
    m.guardar_fuente(cfg, octubre, [meta + cancelado])
    assert m.comparar(cfg, octubre)["faltan"] == 2
    xml = (Path(__file__).parent / "fixtures/ingreso_iva.xml").read_bytes()
    archivo = tmp_path / "octubre.xml"
    archivo.write_bytes(xml.replace(b"XAXX010101000", octubre.rfc.encode()).replace(b"2024-02", b"2024-10"))
    assert sat.recuperar_local(cfg, octubre, [archivo]) == {UUID}
    resumen = {"Recibidos": m.comparar(cfg, noviembre, registrar=False)}
    filas = list(m.control_mensual(cfg, noviembre, resumen))
    assert len(filas) == 12 and filas[10]["cierre"] == "Sin conciliar"
    assert filas[9]["total"] == 2 and filas[9]["locales"] == 1
    assert filas[9]["recuperar"] == filas[9]["faltantes_vigentes"] == 0
    assert filas[9]["revisar"] == 0 and filas[9]["cancelados_sin_xml"] == 1
    historia = m.historial(cfg, "b", octubre.rfc, 2024)
    assert len(historia) == 1 and historia[0]["faltantes"] == 2


def test_resumen_unico_divisas_pagos_y_conteos(cfg):
    m.guardar_fuente(cfg, P, [TXT])
    resultado = m.comparar(cfg, P, registrar=False)
    control = list(m.control_mensual(cfg, P, {P.direccion: resultado}))
    febrero = control[1]
    original = febrero["comprobantes"][0]
    original["moneda"] = "MXN"
    febrero["comprobantes"].extend([
        dict(original, moneda="USD", monto="12.50"),
        dict(original, tipo="P", monto="0"),
    ])
    febrero.update(total=3, faltantes_vigentes=3)
    filas = list(m.desglose_importes(febrero))
    assert [f["tipo"] for f in filas] == ["I", "I", "P"]
    assert [(f["divisa"], f["importe_sat"]) for f in filas[:2]] == [("MXN", 1160), ("USD", 12.5)]
    assert "importe_sat" not in filas[-1]
    combinado, = m.resumen_anual([febrero])
    assert combinado["total"] == combinado["faltantes_vigentes"] == 3
    assert combinado["varias_divisas"] and "importe_sat" not in combinado
    febrero["comprobantes"][1]["sat"] = "Cancelado"
    combinado, = m.resumen_anual([febrero])
    assert combinado["importe_sat"] == 1160
    local = dict(original, sat=None, monto=None, total="30", local="Vigente")
    sin_corte, = m.desglose_importes(dict(febrero, comprobantes=[local], fecha=""))
    assert sin_corte["importe_local"] == 30
    assert sin_corte["importe_sat"] is None and sin_corte["diferencia"] is None


def test_recuperar_desde_desglose_seleccion_y_avance(cfg, monkeypatch):
    import tkinter as tk
    import customtkinter as ctk
    import json
    from conxml.ui.pantalla_conciliacion import PantallaConciliacion
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        otro = UUID[:-1] + "1"
        m.guardar_fuente(cfg, P, [TXT + TXT.splitlines(True)[1].replace(UUID.encode(), otro.encode())])
        api = Simulado()
        api.cerrar = lambda: None
        monkeypatch.setattr(sat, "abrir", lambda *args: api)
        monkeypatch.setattr(sat.time, "sleep", lambda _: None)
        monkeypatch.setattr("tkinter.simpledialog.askstring", lambda *a, **kw: "simulada")
        app = SimpleNamespace(db_path=cfg.db_path, cliente_actual="a", _ocupada=False,
            ejecutar=lambda fn, cb, *a, **kw: cb(fn()) or True, actualizar_cotejo=lambda: None)
        panel = PantallaConciliacion(root, app)
        panel.pack(fill="both", expand=True)
        panel.periodo_inicial = m.Periodo("a", RFC, "2024-03", "Emitidos")
        panel.al_mostrar()
        monkeypatch.setattr(panel.tabla, "identify_row", lambda y: "1")
        panel.abrir(SimpleNamespace(y=1))
        v = panel.desglose
        v.iniciar_vista("Faltantes y dañados")
        root.update()
        assert panel.tabla.set("1", "periodo") == "Febrero"
        assert v.solicitar.cget("state") == "disabled"
        v.todos.toggle()
        root.update()
        assert v.marcados == {UUID, otro}
        assert v.solicitar.cget("text") == "Recuperar XML (2)"
        assert v.tabla.set("1", "marca") == "☑"
        v.todos.toggle()
        root.update()
        assert not v.marcados
        v.tabla.sheet.MT.event_generate("<Button-1>", x=15, y=12)
        root.update()
        assert v.marcados == {UUID}
        v.solicitar.invoke()
        assert json.loads(sat.pedidos(cfg, P)[0][3]) == [UUID]
        assert v.solicitar.cget("text") == "Consultar avance"
        api.listo = True
        v.solicitar.invoke()
        assert api.envios == [False]
        assert v.winfo_exists() and v.p == P
        assert [f["uuid"] for f in v.filas] == [otro]
        assert panel.visibles[1]["faltantes_vigentes"] == 1
        assert panel.mes.get() == "Marzo"
    finally:
        root.destroy()


def test_compartir_uuid_entre_emisor_y_receptor_sin_mover_original(cfg, tmp_path):
    receptor = m.Periodo("b", "ABC010101AA1", P.mes, "Recibidos")
    meta = TXT.replace(b"XAXX010101000", receptor.rfc.encode())
    xml = (Path(__file__).parent/"fixtures/ingreso_iva.xml").read_bytes()
    ruta = tmp_path/"compartido.xml"
    ruta.write_bytes(xml.replace(b"XAXX010101000", receptor.rfc.encode()))
    for periodo in (receptor, P):
        m.guardar_fuente(cfg, periodo, [meta])
        assert sat.recuperar_local(cfg, periodo, [ruta]) == {UUID}
        assert m.comparar(cfg, periodo)["diferencias"] == 0
    assert len(list(cfg.carpeta_boveda.rglob("*.xml"))) == 2
    with Catalogo(cfg.db_path) as cat:
        assert cat.conn.execute("SELECT COUNT(*) FROM comprobantes").fetchone()[0] == 1
        assert cat.conn.execute("SELECT COUNT(*) FROM comprobantes_clientes").fetchone()[0] == 2


def test_sat_5008_no_reenvia_ni_oculta_error(cfg):
    api = Simulado()
    api.listo = True
    sat.ejecutar(cfg, [P], api, "sat")
    def agotado(*args):
        exc = sat.ErrorDescargaSAT("Agotado")
        exc.codigo_paquete = "5008"
        raise exc
    api.descargar_paquete = agotado
    with pytest.raises(sat.ErrorIncorporacion, match="5008"):
        sat.ejecutar(cfg, [P], api, "recuperar")
    assert sat.pedidos(cfg, P)[0][1:3] == ("xml", "Error · SAT 5008")
    assert api.envios == [True, False]


def test_conflicto_aislado_y_reintento_desde_cache(cfg):
    api = Simulado()
    api.listo = True
    otro = UUID[:-1] + "9"
    meta = TXT + TXT.splitlines(keepends=True)[1].replace(UUID.encode(), otro.encode())
    m.guardar_fuente(cfg, P, [meta])
    xml = (Path(__file__).parent/"fixtures/ingreso_iva.xml").read_bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("valido.xml", xml)
        z.writestr("otro.xml", xml.replace(UUID.encode(), otro.encode()).replace(b'1160.00',b'1100.00'))
    api.descargar_paquete = lambda *a: buf.getvalue()
    with pytest.raises(sat.ErrorIncorporacion, match="Faltan 1"):
        sat.ejecutar(cfg,[P],api,"recuperar")
    assert m.comparar(cfg,P)["locales"] == 1
    assert sat.pedidos(cfg,P)[0][2] == sat.LOCAL
    api.descargar_paquete = lambda *a: pytest.fail("Se repitió la descarga")
    with pytest.raises(sat.ErrorIncorporacion):
        sat.ejecutar(cfg,[P],api,"avance")
    assert api.envios == [False]


def test_descarga_normal_actualiza_cotejo_y_archiva_5008_solo_con_cobertura(cfg):
    from conxml.sat.seguimiento import procesar_solicitud
    api = Simulado()
    api.listo = True
    sat.ejecutar(cfg, [P], api, "sat")
    sat.solicitar(cfg, P, api, "CFDI")
    sat.marcar_estado(cfg, P, "xml", "Error · SAT 5008")
    assert m.comparar(cfg, P)["pendientes"]
    with Catalogo(cfg.db_path) as cat:
        cat.guardar_solicitud_descarga(cliente=P.cliente, rfc=RFC, direccion=P.direccion,
            fecha_inicial="2024-02-01", fecha_final="2024-02-29", tipo_comprobante="",
            id_sat="normal", cod_estatus="5000", estado=1, mensaje="Aceptada")
        datos = dict(cat.obtener_solicitud_descarga("normal"))
    procesar_solicitud(api, cfg.db_path, datos, cfg)
    assert not sat.pedidos(cfg, P)
    assert m.comparar(cfg, P, registrar=False)["cierre"] == "Conciliado"
    assert any(r[3:5] == ("xml", "Error · SAT 5008") for r in m.solicitudes(cfg.db_path, "a"))
