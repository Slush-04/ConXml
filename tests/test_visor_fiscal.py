from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import pytest
from lxml import etree

from conxml import visor_fiscal as vf
from conxml.catalog.db import Catalogo
from conxml.catalog.importer import importar_carpetas
from conxml.config import Config

RFC = "EKU9003173C9"
RECEPTOR = "ABC010101AA1"
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def ejercicio(tmp_path, monkeypatch):
    monkeypatch.setenv("CONXML_DATA_DIR", str(tmp_path / "datos"))
    cfg = Config()
    archivos = []
    for nombre in ("ingreso_iva", "ingreso_descuento", "pago_rep_basico", "egreso_nota_credito"):
        archivo = tmp_path / (nombre + ".xml")
        texto = (FIX / archivo.name).read_text().replace("2024-02-01T10:00:00", "2024-03-02T10:00:00")
        archivo.write_text(texto.replace("XAXX010101000", RECEPTOR))
        archivos.append(archivo)
    with Catalogo(cfg.db_path) as cat:
        cat.crear_cliente("a","Demo", RFC)
        cat.crear_cliente("b","Receptor", RECEPTOR)
        for cliente in ("a","b"):
            assert not importar_carpetas(cat, archivos, cliente).errores
        cat.conn.execute("UPDATE comprobantes SET estatus='Vigente'")
        cat.conn.commit()
    return cfg


def test_filtros_y_desglose(ejercicio):
    filas, fuentes = vf.leer(ejercicio.db_path, "b", RECEPTOR, "2024", "Recibidas")
    assert not fuentes
    meses = vf.calcular(filas, vf.Filtro())
    total = vf.totales(meses[2], "Ingreso")
    assert total["Vigentes"] == 2
    assert total["Subtotal"] == 2000 and total["Descuento"] == 100
    assert total["Subtotal − descuento"] == 1900 and total["IVA 16%"] == 304
    assert total["Total"] == 2204
    for campo, valor in total.items():
        assert sum(f["aporte"] for f in vf.detalle(meses[2], campo)) == valor
    assert any("Complemento" in f["motivo"] for f in meses[2])
    for criterio in (vf.Filtro(metodo="PPD"), vf.Filtro(forma="Efectivo"), vf.Filtro(uso="G01"),
                     vf.Filtro(regimen="601"), vf.Filtro(leyenda="Sí")):
        grupo = vf.calcular(filas, criterio)[2]
        assert all(f["motivo"] for f in grupo)
    assert vf.pesos(D("1542.76")) == 1543
    assert vf.pesos(D("30.50")) == 31
    with pytest.raises(ValueError):
        vf.leer(ejercicio.db_path, "a", RECEPTOR, "2024", "Recibidas")


def test_fechapago_uso_relacionado_y_egreso(ejercicio):
    filas, _ = vf.leer(ejercicio.db_path, "a", RFC, "2024", "Emitidas")
    pagos = vf.calcular(filas, vf.Filtro(tipo="Pago"))
    assert vf.totales(pagos[2], "Pago")["Vigentes"] == 0
    assert vf.totales(pagos[3], "Pago")["Pagado"] == 1160
    pasos = list(vf.calculo_periodo(pagos[3], "Pago"))
    assert pasos[0][1] == "Pagos sin base desglosada en el XML"
    assert pasos[-1] == ("=", "Total pagado", 1160)
    assert next(f for f in pagos[3] if f["grupo"] == "Vigentes")["uso"] == "G03"
    egresos = vf.calcular(filas, vf.Filtro(tipo="Egreso", metodo="Ambos", forma="Todas", uso="Todos"))
    assert vf.totales(egresos[4], "Egreso")["Total"] == 580


def test_canceladas_sin_validar_y_xml_invalido(ejercicio):
    with Catalogo(ejercicio.db_path) as cat:
        cat.conn.execute("UPDATE comprobantes SET estatus=CASE WHEN folio='124' THEN 'Cancelado' END")
        cat.conn.commit()
    filas, _ = vf.leer(ejercicio.db_path, "a", RFC, 2024, "Emitidas")
    mes = vf.calcular(filas, vf.Filtro())[2]
    valores = vf.totales(mes, "Ingreso")
    assert valores["Canceladas"] == 1 and valores["Total"] == 0 and valores["Vigentes"] == 0
    assert any("Sin validar" in f["motivo"] for f in mes)
    assert not any(f["incluye"] for f in vf.detalle(mes, "Subtotal"))
    Path(next(f["ruta"] for f in mes if f["grupo"] == "Canceladas")).write_text("<roto>")
    filas, _ = vf.leer(ejercicio.db_path, "a", RFC, 2024, "Emitidas")
    assert any("XML inconsistente" in f["fallo"] for f in filas)


def test_impuestos_combinados_y_tipo_de_cambio():
    raiz = etree.fromstring(b"""<Comprobante Moneda="USD" TipoCambio="17" SubTotal="130" Total="138">
    <Conceptos><Concepto Importe="5" ObjetoImp="01"/><Concepto Importe="10" ObjetoImp="06"/></Conceptos>
    <Impuestos><Traslados>
    <Traslado Base="100" Impuesto="002" TipoFactor="Tasa" TasaOCuota="0.08" Importe="8"/>
    <Traslado Base="10" Impuesto="002" TipoFactor="Exento"/>
    <Traslado Base="5" Impuesto="002" TipoFactor="Tasa" TasaOCuota="0" Importe="0"/>
    <Traslado Base="10" Impuesto="003" TipoFactor="Tasa" TasaOCuota="0.1" Importe="1"/>
    </Traslados><Retenciones><Retencion Impuesto="001" Importe="1"/></Retenciones></Impuestos></Comprobante>""")
    valores = vf._factura(raiz, "POINBI")
    assert [valores[k] for k in ("No objeto","POINBI","IVA 8%","Exento","Base 0%","IEPS","ISR ret.")] == [
        85, 170, 136, 170, 85, 17, 17]


def test_pestana_y_consulta_local(ejercicio, monkeypatch):
    import customtkinter as ctk
    import tkinter as tk
    from conxml.ui.pantalla_conciliacion import PantallaConciliacion, FISCAL
    from conxml.conciliacion import Periodo
    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        app = SimpleNamespace(cliente_actual="b", db_path=ejercicio.db_path, _ocupada=False,
            ejecutar=lambda fn, cb, *_: cb(fn()) or True, actualizar_cotejo=lambda: None)
        panel = PantallaConciliacion(root,app)
        panel.pack(fill="both", expand=True)
        panel.periodo_inicial = Periodo("b",RECEPTOR,"2024-02","Recibidos")
        panel.al_mostrar()
        panel.vista.set(FISCAL)
        panel.indicador(None)
        root.geometry("900x620")
        root.update()
        v = panel.fiscal
        fila = v.tabla.items_pagina().index("2")
        assert "PODEBI" not in v.tabla["columns"]
        col = v.tabla["columns"].index("Subtotal")
        assert v.tabla.sheet.get_cell_data(fila, col, get_displayed=True) == "$2,000.00"
        v.ver(2, "Descuento")
        assert "UUID relacionado" not in v.tabla["columns"]
        assert len(v.tabla.get_children()) == 1
        v.grupo.set("Cálculo")
        v.listar()
        root.update()
        assert v.tabla["columns"] == ("Operación", "Concepto", "Importe MXN", "Comprobantes")
        assert not v.tabla.es_monetaria("Comprobantes")
        assert [v.tabla.set(i, "Comprobantes") for i in v.tabla.get_children()] == [2, 1, 2, 2, 2, 2]
        assert [v.tabla.set(i, "Operación") for i in v.tabla.get_children()] == ["", "−", "=", "↳", "+", "="]
        assert [v.tabla.set(i, "Importe MXN") for i in v.tabla.get_children()] == [2000, 100, 1900, 1900, 304, 2204]
        for iid, cantidad, esperado in (("3", 2, 1900), ("5", 2, 2204), ("1", 1, 100)):
            monkeypatch.setattr(v.tabla, "identify_row", lambda y: iid)
            v.doble_clic(SimpleNamespace(y=1))
            assert v.mes_detalle == 2 and v.grupo.get() == "Integran"
            assert len(v.tabla.get_children()) == cantidad
            assert sum(v.tabla.set(i, "Aporte") for i in v.tabla.get_children()) == esperado
            if iid != "1":
                v.grupo.set("Cálculo")
                v.listar()
        v.grupo.set("Excluidas")
        v.listar()
        assert len(v.tabla.get_children()) == 2
        v.resumen()
        assert len(v.tabla.get_children()) == 13
        panel.vista.set("Resumen")
        panel.indicador(None)
        root.update()
        assert not v.filas and panel.tabla.winfo_ismapped()
    finally:
        root.destroy()


def test_pago_parcial_dos_facturas_con_impuestos_y_equivalencia():
    raiz = etree.fromstring(b"""<Comprobante><Complemento><Pagos>
        <Pago FechaPago="2025-01-12T00:00:00" MonedaP="MXN" FormaDePagoP="03">
        <DoctoRelacionado MonedaDR="USD" EquivalenciaDR="0.05" ImpPagado="116" IdDocumento="A">
        <ImpuestosDR><TrasladosDR><TrasladoDR ImpuestoDR="002" BaseDR="100" ImporteDR="16"
        TipoFactorDR="Tasa" TasaOCuotaDR="0.160000"/></TrasladosDR></ImpuestosDR>
        </DoctoRelacionado>
        <DoctoRelacionado MonedaDR="MXN" ImpPagado="800" ObjetoImpDR="01" IdDocumento="B"/>
        </Pago></Pagos></Complemento></Comprobante>""")
    fila = dict(uuid="REP", sat="Vigente", tipo="P", fallo="", regimen="601", leyenda="")
    pagos = vf._pagos(raiz, fila, {"A": ("G03","a.xml"), "B": ("G01","b.xml")}, "2025")
    datos = vf.calcular(pagos, vf.Filtro(tipo="Pago"))[1]
    assert datos[0]["factura"] == "a.xml"
    totales = vf.totales(datos, "Pago")
    assert totales["Vigentes"] == 1 and totales["Pagado"] == 3120
    assert totales["Base 16%"] == 2000 and totales["IVA 16%"] == 320 and totales["No objeto"] == 800
    for campo, valor in totales.items():
        assert sum(r["aporte"] for r in vf.detalle(datos, campo)) == valor
    gastos = vf.calcular(pagos, vf.Filtro(tipo="Pago", uso="G03"))[1]
    assert vf.totales(gastos, "Pago")["Pagado"] == 2320
    assert "G01" in gastos[1]["motivo"]


def test_plan_anual_separa_direccion_folios_y_meses_futuros(ejercicio):
    from datetime import date
    from conxml.sat.metadatos import plan_anual
    with Catalogo(ejercicio.db_path) as cat, cat.conn as db:
        for mes, origen, completo in [(1, "SAT", 1), (2, "SAT", 0), (3, "Importación local", 0), (8, "SAT", 0)]:
            db.execute("INSERT INTO cotejo_sat VALUES (?,?,?,?,?,?,?,?)",
                       ("b", RECEPTOR, f"2024-{mes:02}", "Recibidos", origen, "2024-08-10", completo, "{}"))
        for mes, tipo, folio, estado in [(4, "Metadata", "folio", "En proceso"),
                                        (5, "Metadata", "", "Envío por confirmar"),
                                        (6, "CFDI", "xml", "En proceso")]:
            db.execute("INSERT INTO cotejo_pedido VALUES (?,?,?,?,?,?,?,?,?)",
                       ("b", RECEPTOR, f"2024-{mes:02}", "Recibidos", tipo, folio, estado, "[]", "2024-08-10"))

    def plan(sentido, activos):
        return plan_anual(ejercicio.db_path, "b", RECEPTOR, 2024, sentido, activos, hoy=date(2024,8,10))
    lote = plan("Recibidas", {})
    assert [p.mes for p in lote.nuevos] == ["2024-02","2024-07"]
    assert [p.mes for p in lote.bloqueados] == ["2024-05","2024-06"]
    anterior, = lote.reanudar
    assert anterior.mes == "2024-04"
    activo = plan("Recibidas", {anterior: SimpleNamespace(folio="folio")})
    assert not activo.reanudar and activo.activos == [anterior]
    assert len(plan("Emitidas", {}).nuevos) == 8


def test_boton_anual_una_firma_aviso_final_y_actualizacion(ejercicio, monkeypatch):
    import customtkinter as ctk
    import tkinter as tk
    from conxml.ui.visor_fiscal import VisorFiscal
    from conxml.ui.seguimiento_metadatos import SeguimientoMetadatos
    from conxml.sat import conciliar as sat
    from conxml.sat.descarga_masiva import RespuestaSAT
    from conxml.conciliacion import Periodo

    try:
        root = ctk.CTk()
    except tk.TclError:
        pytest.skip("Sin pantalla")
    try:
        from threading import Barrier
        avisos, turnos, claves, envios, consultas = [], {}, [], [], []
        mensajes, progreso, cerradas = [], [], []
        listos = set()
        simultaneos = Barrier(2, timeout=5)
        firma = SimpleNamespace(rfc=RECEPTOR)

        def enviar(filtro):
            assert filtro.metadatos and filtro.rfc == RECEPTOR
            mes = filtro.fecha_inicial.month
            if mes == 1:
                simultaneos.wait()
            envios.append((filtro.direccion, mes))
            return RespuestaSAT(id_solicitud=f"{filtro.direccion}-{mes}")

        def consultar(rfc, folio):
            assert rfc == RECEPTOR
            consultas.append(folio)
            if folio in listos:
                return RespuestaSAT(estado=3, numero_cfdis=0, conteo_explicito=True)
            return RespuestaSAT(estado=2)

        def cliente(fiel):
            assert fiel is firma
            return SimpleNamespace(fiel=fiel, solicitar=enviar, verificar=consultar,
                                   cerrar=lambda: cerradas.append(True))

        def preguntar(titulo, mensaje, **kw):
            mensajes.append(mensaje)
            claves.append("clave")
            return "simulada"

        monkeypatch.setattr(sat, "abrir", lambda *args: claves.append("firma") or cliente(firma))
        monkeypatch.setattr(sat, "ClienteDescargaSAT", cliente)
        monkeypatch.setattr("tkinter.simpledialog.askstring", preguntar)
        monkeypatch.setattr("tkinter.messagebox.showinfo", lambda titulo, texto, **kw: avisos.append(texto))
        monkeypatch.setattr("tkinter.messagebox.showwarning", lambda *a, **kw: pytest.fail(str(a)))
        with Catalogo(ejercicio.db_path) as cat, cat.conn as db:
            db.execute("INSERT INTO cotejo_sat VALUES (?,?,?,?,?,?,?,?)",
                       ("b", RECEPTOR, "2024-08", "Recibidos", "SAT", "2024-09-01", 1, "{}"))
            db.execute("INSERT INTO cotejo_pedido VALUES (?,?,?,?,?,?,?,?,?)",
                       ("b", RECEPTOR, "2024-07", "Recibidos", "Metadata", "Recibidos-7", "En proceso","[]","2024-09-01"))
        def ejecutar(fn, cb, texto, con_progreso=False, **kw):
            cb(fn(lambda i,n: progreso.append((i,n))) if con_progreso else fn())
            return True
        app = SimpleNamespace(cliente_actual="b", db_path=ejercicio.db_path, _ocupada=False,
            _cierre_solicitado=False, ejecutar=ejecutar, actualizar_cotejo=lambda:None, grab_current=lambda:None,
            after=lambda ms, fn:turnos.setdefault(ms, fn) and ms, after_cancel=turnos.pop)
        monitor = app.seguimiento_metadatos = SeguimientoMetadatos(app)
        v = VisorFiscal(root, app)
        panel = app._pantalla_actual = SimpleNamespace(en_fiscal=True, fiscal=v)
        app._pantallas = {"cotejo":panel}
        v.iniciar(Periodo("b", RECEPTOR, "2024-08", "Recibidos"), "Recibidos")
        assert not envios and not claves
        assert "Emitidos (12) y recibidos (11)" in v.solicitar.cget("text")
        listos.add("Recibidos-1")
        v.solicitar.invoke()
        assert claves == ["clave", "firma"] and len(cerradas) == 2
        assert "una vez por semana" in mensajes[0]
        assert "Emitidos" in mensajes[0] and "Recibidos" in mensajes[0] and "Retomar (1) · Julio" in mensajes[0]
        assert len(envios) == 22
        assert set(envios) == ({("Emitidos",i) for i in range(1,13)} |
                               {("Recibidos",i) for i in range(1,13) if i not in (7,8)})
        assert progreso == [(i,23) for i in range(1,24)]
        assert len(consultas) == 23 and not avisos and len(monitor.activos) == 22
        assert v.tabla.set("7","Metadatos") == "En seguimiento"
        assert v.tabla.set("8","Metadatos") == "2024-09-01"
        assert v.solicitar.cget("state") == "disabled"
        listos.update(f"Recibidos-{i}" for i in range(1,13))
        turnos.pop(60000)()
        assert not avisos and len(monitor.activos) == 12 and len(v.fuentes) == 12
        assert v.tabla.set("7","Metadatos") != "En seguimiento"
        listos.update(f"Emitidos-{i}" for i in range(1,13))
        turnos.pop(60000)()
        assert len(avisos) == 1 and "listos (23)" in avisos[0]
        assert "Emitidos (12)" in avisos[0] and "Recibidos (11)" in avisos[0]
        assert avisos[0].count("Agosto") == 1
        assert not monitor.activos and not monitor.lotes and not turnos
        assert len(v.fuentes) == 12 and len(envios) == 22
        v.solicitar_anual()
        assert claves == ["clave","firma"] and len(envios) == 22
    finally:
        root.destroy()


def test_anual_aviso_mixto_y_corte_que_llega_antes_del_envio(ejercicio, monkeypatch):
    from datetime import date
    from conxml.sat import metadatos
    from conxml.sat import conciliar as sat
    from conxml.sat.descarga_masiva import RespuestaSAT
    from conxml.ui.seguimiento_metadatos import SeguimientoMetadatos

    plan = metadatos.plan_anual(ejercicio.db_path, "a", RFC, 2024, "Emitidas", {}, hoy=date(2024,3,1))
    with Catalogo(ejercicio.db_path) as cat, cat.conn as db:
        db.execute("INSERT INTO cotejo_sat VALUES (?,?,?,?,?,?,?,?)",
                   ("a", RFC, "2024-02", "Emitidos", "SAT", "2024-03-01", 1, "{}"))
    enviados, avisos = [], []
    def enviar(filtro):
        enviados.append(filtro.fecha_inicial.month)
        return RespuestaSAT(id_solicitud=str(filtro.fecha_inicial.month))
    def verificar(rfc, folio):
        if folio == "1":
            return RespuestaSAT(estado=5, codigo_estado_solicitud="5002")
        return RespuestaSAT(estado=3, numero_cfdis=0, conteo_explicito=True)
    api = SimpleNamespace(fiel=SimpleNamespace(rfc=RFC), solicitar=enviar, verificar=verificar, cerrar=lambda:None)
    monkeypatch.setattr(sat, "abrir", lambda *_: api)
    monkeypatch.setattr("tkinter.messagebox.showwarning", lambda titulo, texto, **kw: avisos.append(texto))
    secreto = ["prueba"]
    revisiones = metadatos.iniciar(ejercicio, plan.periodos, "ejercicio", secreto, plan=plan)
    assert not secreto and enviados == [1,3]
    app = SimpleNamespace(cliente_actual="a", _cierre_solicitado=False)
    monitor = SeguimientoMetadatos(app)
    monitor.recibir_anual(revisiones, plan)
    assert len(avisos) == 1 and "5002" in avisos[0] and "Febrero, Marzo" in avisos[0]
    assert not monitor.activos and not monitor.lotes


def test_anual_cambio_de_cliente_interrumpe_envios(ejercicio, monkeypatch):
    from conxml.sat import metadatos
    from conxml.sat import conciliar as sat
    from conxml.sat.descarga_masiva import RespuestaSAT

    plan = metadatos.plan_anual(ejercicio.db_path, "a", RFC, 2024, "Emitidas", {})
    envios = []
    def enviar(filtro):
        envios.append(filtro.fecha_inicial.month)
        return RespuestaSAT(id_solicitud="enviado")
    api = SimpleNamespace(fiel=SimpleNamespace(rfc=RFC), solicitar=enviar, cerrar=lambda:None)
    monkeypatch.setattr(sat, "abrir", lambda *_: api)
    assert not metadatos.iniciar(ejercicio, plan.periodos, "ejercicio", ["clave"], plan=plan,
                                 cancelar=lambda: bool(envios))
    assert envios == [1]
    nuevo = metadatos.plan_anual(ejercicio.db_path, "a", RFC, 2024, "Emitidas", {})
    assert nuevo.reanudar == {plan.nuevos[0]: "enviado"} and len(nuevo.nuevos) == 11


def test_calculo_pagos_por_concepto():
    def pago(**montos):
        return dict(grupo="Vigentes", uuid="p", montos={k:D(v) for k,v in montos.items()})
    filas = [pago(**{"Base 16%":"20783.396", "IVA 16%":"3325.343", "Pagado":"24108.74"})]
    assert list(vf.calculo_periodo(filas, "Pago")) == [
        ("", "Base 16%", D("20783.396")), ("+", "IVA 16%", D("3325.343")),
        ("=", "Total pagado", D("24108.74"))]
    filas = [pago(**{"Base 16%":100, "IVA 16%":16, "ISR ret.":10, "Pagado":106}),
             pago(**{"Exento":40, "Pagado":40}), dict(grupo="Excluidas", uuid="x", montos={})]
    pasos = list(vf.calculo_periodo(filas, "Pago"))
    assert pasos[-2:] == [("−", "ISR ret.", D(10)), ("=", "Total pagado", D(146))]


@pytest.mark.parametrize("tipo", ["Ingreso", "Egreso"])
def test_calculo_bases_no_duplicadas_y_retenciones(tipo):
    montos = {"Subtotal":1100, "Descuento":100, "Subtotal − descuento":1000,
              "Base 0%":100, "Base 8%":100, "Base 16%":500, "Exento":200, "No objeto":100,
              "Base IEPS":100, "IVA 8%":8, "IVA 16%":80, "IEPS":10,
              "ISR ret.":20, "IVA ret.":30, "IEPS ret.":5, "Total":1043}
    filas = [dict(uuid="1", grupo="Vigentes", montos=montos),
             dict(uuid="2", grupo="Canceladas", montos=montos)]
    pasos = list(vf.calculo_periodo(filas, tipo))
    assert [k for op,k,_ in pasos if op == "↳"] == [
        "Base 0%", "Base 8%", "Base 16%", "Exento", "No objeto", "Base IEPS"]
    assert [v for op,_,v in pasos if op == "="] == [1000,1008,1088,1098,1078,1048,1043]
    assert pasos[-1] == ("=", "Total calculado", 1043)


@pytest.mark.parametrize("tipo", ["Ingreso", "Egreso", "Pago"])
def test_aportes_de_cada_paso(tipo):
    filas = []
    for i in (1, 2, 3):
        montos = {"Base 16%": D(100*i), "IVA 16%": D(16*i), "ISR ret.": D(10*i), "IVA ret.": D(i)}
        if tipo == "Pago":
            montos["Pagado"] = D(104*i)
        else:
            montos.update({"Subtotal": D(110*i), "Descuento": D(10*i),
                           "Subtotal − descuento": D(100*i), "Total": D(104*i)})
        filas.append(dict(uuid=str(i), grupo="Vigentes" if i < 3 else "Excluidas", montos=montos, motivo=""))
    pasos = list(vf.calculo_periodo(filas, tipo))
    assert len(set(vf.clave_paso(pasos, i) for i in range(len(pasos)))) == len(pasos)
    for i, (_, _, importe) in enumerate(pasos):
        detalle = list(vf.detalle_calculo(filas, tipo, pasos, i))
        assert vf.comprobantes_paso(filas, tipo, pasos, i) == len({f["uuid"] for f in detalle if f["incluye"]})
        assert sum(f["aporte"] for f in detalle) == importe
        assert not detalle[-1]["incluye"]


def test_conteo_pago_con_varios_documentos():
    filas = [dict(uuid="p", grupo="Vigentes", montos={"Pagado": D(100)}) for _ in range(2)]
    pasos = list(vf.calculo_periodo(filas, "Pago"))
    assert pasos[-1][2] == 200
    assert vf.comprobantes_paso(filas, "Pago", pasos, len(pasos)-1) == 1
