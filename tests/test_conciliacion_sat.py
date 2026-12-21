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
    assert len(wb.sheetnames)==10 and wb["Conciliación"]["E2"].data_type=="s"
    Path(r["filas"][0]["ruta"]).write_bytes(b"mal")
    assert m.comparar(cfg,P)["filas"][0]["estado"]=="XML dañado"


def test_aislamiento_cancelado(cfg):
    m.guardar_fuente(cfg,P,[TXT.replace(b"~1~",b"~0~")])
    r=m.comparar(cfg,P)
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
        for nombre in VISTAS:
            vista.vista.set(nombre)
            vista.mostrar()
            root.update_idletasks()
            if nombre=="Control mensual":
                assert len(vista.visibles)==24
        assert len(m.historial(cfg,"a",RFC,2024))==1
        app.cliente_actual="b"
        vista.al_mostrar()
        assert not vista.filas and not vista.historia and not vista.visibles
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
        assert len(wb.sheetnames) == 10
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


@pytest.mark.parametrize("automatico", [False, True])
def test_vista_modos_indicadores_y_tabla(cfg, monkeypatch, automatico):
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
        monkeypatch.setattr("tkinter.simpledialog.askstring", lambda *a, **kw: llamadas.append("clave") or "simulada")
        app = SimpleNamespace(db_path=cfg.db_path, cliente_actual="a", _ocupada=False,
            ejecutar=lambda fn, cb, *a: cb(fn()) or True, actualizar_cotejo=lambda: None)
        local = PantallaConciliacion(root, app)
        local.periodo_inicial = P
        local.al_mostrar()
        assert local.recuperar._oculto_barra
        if automatico:
            local.modo.set("Automática")
        local.iniciar.invoke()
        if not automatico:
            assert api.envios == [True]
            assert local.vista.get() == "Diferencias"
            local.indicador(2)
            assert len(local.visibles) == 1 and not local.recuperar._oculto_barra
            local.tabla.selection_set("0")
            local.recuperar.invoke()
        assert api.envios == [True, False]
        assert llamadas == ["clave","fin"] * (1 if automatico else 2)
        assert local.recuperar._oculto_barra
        for i, n in enumerate([1,1,0,0,1]):
            local.indicador(i)
            assert len(local.visibles) == n
        panel = PantallaDescargas(root, app)
        panel._renderizar_historial([])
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
