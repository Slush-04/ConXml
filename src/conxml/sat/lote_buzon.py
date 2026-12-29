"""Revisiones secuenciales del Buzón. El llavero se consulta solo al ejecutar cada ficha."""
from datetime import datetime, time, timedelta
from threading import Event

from conxml import estado_local
from conxml.catalog.db import Catalogo
from conxml.licensing_client import require_access
from conxml.pertenencia import validar_rfc
from conxml.sat import autorizacion_periodica as llavero, buzon, portal_buzon, programador_sistema
from conxml.sat.periodicas import bloqueo

CANDADO = ".buzon.lock"


def permisos(config):
    datos = estado_local.cargar(config.preferencias_path)
    return datos.get("buzon_firmas", {}), set(datos.get("sat_autorizados", []))


def modo(permisos_locales, cliente, rfc):
    propios, sat = permisos_locales
    try:
        rfc = validar_rfc(rfc)
    except ValueError:
        return "Revisar RFC"
    if cliente in propios:
        if propios[cliente] == rfc:
            return "Buzón"
        return "Excluida" if not propios[cliente] else "Revisar RFC"
    return "SAT" if cliente in sat else "Sin autorizar"


def _servicio(config):
    return llavero.servicio(config) + ".Buzon"


def autorizar(config, cliente, rfc, clave):
    portal_buzon.firma_buzon(config, cliente, rfc, clave)
    llavero._almacen().set_password(_servicio(config), cliente, clave)
    propios, _ = permisos(config)
    propios[cliente] = rfc
    estado_local.guardar({"buzon_firmas": propios}, config.preferencias_path)


def excluir(config, cliente):
    propios, _ = permisos(config)
    quitar = propios.get(cliente)
    propios[cliente] = ""
    estado_local.guardar({"buzon_firmas": propios}, config.preferencias_path)
    if quitar:
        from keyring.errors import PasswordDeleteError
        try:
            llavero._almacen().delete_password(_servicio(config), cliente)
        except PasswordDeleteError:
            pass


def clave_autorizada(config, cliente, rfc):
    fuente = modo(permisos(config), cliente, rfc)
    if fuente == "Buzón":
        return llavero._almacen().get_password(_servicio(config), cliente)
    if fuente == "SAT":
        return llavero.clave_local(config, cliente)
    return None


def plan(config):
    return estado_local.cargar(config.preferencias_path).get("buzon_diario", {})


def programar(config, hora, ahora=None):
    datos = {}
    if hora:
        if time.fromisoformat(hora).strftime("%H:%M") != hora:
            raise ValueError("Usa una hora de 24 horas como 08:00.")
        programador_sistema.instalar(config)
        ahora = ahora or datetime.now()
        inicio = ahora.date() + timedelta(days=int(ahora.strftime("%H:%M") > hora))
        datos = {"hora": hora, "desde": inicio.isoformat()}
    estado_local.guardar({"buzon_diario": datos}, config.preferencias_path)


def ejecutar_diario(config, ahora=None):
    datos = plan(config)
    ahora = ahora or datetime.now()
    dia = ahora.date().isoformat()
    if not datos or dia < datos["desde"] or ahora.strftime("%H:%M") < datos["hora"]:
        return []
    return ejecutar(config, dia=dia, calendario=datos)


def _consultar(config, cliente, rfc, cancelar):
    try:
        secreto = clave_autorizada(config, cliente, rfc)
        if not secreto:
            raise ValueError
    except Exception:
        return None, None, "Reautoriza la e.firma o desbloquea el llavero", None
    try:
        firma = portal_buzon.firma_buzon(config, cliente, rfc, secreto)
    except Exception:
        return None, None, "Revisa archivos, RFC, vigencia y clave", None
    finally:
        secreto = None
    if cancelar.is_set():
        return None, None, "Cancelada", None
    try:
        n, c = portal_buzon.consultar(rfc, cancelar, lambda _: None, fiel=firma)
        return n, c, "", None
    except portal_buzon.LecturaParcial as exc:
        return None, None, "Verifica Mis comunicados manualmente", exc.notificaciones
    except ValueError:
        return None, None, "Verifica el acceso y ambas bandejas manualmente", None
    except Exception:
        return None, None, "Revisa la conexión y el navegador", None


def ejecutar(config, cancelar=None, informar=lambda _: None, *, dia=None, calendario=None):
    cancelar = cancelar or Event()
    resultados = []
    with bloqueo(config, CANDADO) as obtenido:
        if not obtenido:
            if dia:
                return []
            raise ValueError("Ya hay una revisión del Buzón en curso.")
        autorizaciones = permisos(config)
        with Catalogo(config.db_path) as cat:
            db = cat.conn
            buzon.preparar(db)
            tareas = [(x["clave"], validar_rfc(x["rfc"]), x["nombre"]) for x in cat.clientes_detalle()
                      if modo(autorizaciones, x["clave"], x["rfc"]) in ("SAT", "Buzón")]
            hechas = {tuple(fila) for fila in db.execute(
                "SELECT cliente, rfc FROM buzon_diario WHERE dia=?", (dia,))} if dia else set()
            for i, (cliente, rfc, nombre) in enumerate(tareas, 1):
                if (cliente, rfc) in hechas:
                    continue
                if cancelar.is_set() or (dia and plan(config) != calendario):
                    break
                if modo(permisos(config), cliente, rfc) not in ("SAT", "Buzón"):
                    continue
                require_access()
                if dia:
                    with db:
                        reserva = db.execute("INSERT OR IGNORE INTO buzon_diario VALUES (?,?,?)", (dia, cliente, rfc))
                    if not reserva.rowcount:
                        continue
                informar(f"{i} de {len(tareas)} · {nombre}")
                if cancelar.is_set():
                    break
                n, c, detalle, parcial = _consultar(config, cliente, rfc, cancelar)
                if cancelar.is_set():
                    break
                if modo(permisos(config), cliente, rfc) not in ("SAT", "Buzón"):
                    continue
                try:
                    aviso = buzon.registrar(db, cliente, rfc, n, c, origen="Diaria" if dia else "Masiva",
                                            detalle=detalle, parcial_n=parcial)
                except ValueError:
                    detalle, aviso = "Revisa el RFC de la ficha", ""
                resultados.append((bool(detalle), bool(aviso)))
    return resultados
