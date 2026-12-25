"""Seguimiento de folios de metadatos autorizados en esta sesión."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from dataclasses import dataclass, field
from datetime import date
from time import monotonic

from conxml.catalog.db import Catalogo
from conxml.pertenencia import rfc_actual

from conxml.conciliacion import Periodo, SENTIDOS, comparar
from conxml.sat import conciliar as sat
from conxml.sat.descarga_masiva import CredencialEFirma, ErrorDescargaSAT

MOTIVOS = {
    "5002": "Se agotó el límite de solicitudes iguales. Evita repetir el envío.",
    "5003": "Se excedió el límite de comprobantes. Revisa el volumen del periodo.",
    "5004": "El SAT no encontró comprobantes. Verifica el mes y la dirección.",
    "5008": "El SAT terminó el folio y agotó las descargas permitidas. Revisa los ZIP locales.",
    "5005": "Ya existe una solicitud equivalente. Busca el folio en Descargas SAT.",
}
REVISAR = "Revisa el folio en Descargas SAT antes de volver a solicitar."
FIRMA = "No se pudo abrir la e.firma. Revisa el RFC, la vigencia, los archivos .cer y .key y la contraseña."


@dataclass
class PlanAnual:
    nuevos: list[Periodo] = field(default_factory=list)
    reanudar: dict[Periodo, str] = field(default_factory=dict)
    activos: list[Periodo] = field(default_factory=list)
    bloqueados: dict[Periodo, str] = field(default_factory=dict)

    @property
    def periodos(self):
        return [*self.reanudar, *self.nuevos]


def plan_anual(ruta, cliente, rfc, anio, direccion, activos, *, hoy=None):
    """Separa cada mes por RFC y dirección, aunque se solicite todo el ejercicio."""
    hoy = hoy or date.today()
    if direccion == "Ambas":
        plan = PlanAnual()
        for lado in ("Emitidas", "Recibidas"):
            parte = plan_anual(ruta, cliente, rfc, anio, lado, activos, hoy=hoy)
            plan.nuevos.extend(parte.nuevos)
            plan.reanudar.update(parte.reanudar)
            plan.activos.extend(parte.activos)
            plan.bloqueados.update(parte.bloqueados)
        return plan
    sentido = {"Emitidas": "Emitidos", "Recibidas": "Recibidos"}[direccion]
    anio = int(anio)
    plan = PlanAnual()
    args = (cliente, rfc, sentido, f"{anio:04}-%")
    with Catalogo(ruta, solo_lectura=True) as cat:
        rfc_actual(cat.conn, cliente, rfc)
        fuentes = {mes: (origen, completo) for mes, origen, completo in cat.conn.execute(
            """SELECT periodo,origen,completo FROM cotejo_sat WHERE cliente=? AND rfc=?
               AND direccion=? AND periodo LIKE ?""", args)}
        pedidos = {mes: (tipo, folio, estado) for mes, tipo, folio, estado in cat.conn.execute(
            """SELECT periodo,tipo,solicitud,estado FROM cotejo_pedido WHERE cliente=? AND rfc=?
               AND direccion=? AND periodo LIKE ?""", args)}
    actual = hoy.isoformat()[:7]
    for numero in range(1, 13):
        mes = f"{anio:04}-{numero:02}"
        if mes > actual:
            break
        p = Periodo(cliente, rfc, mes, sentido)
        if mes in pedidos:
            tipo, folio, estado = pedidos[mes]
            if tipo == "Metadata" and folio and estado == "En proceso":
                if p in activos and activos[p].folio == folio:
                    plan.activos.append(p)
                else:
                    plan.reanudar[p] = folio
            else:
                plan.bloqueados[p] = "Trámite de XML" if tipo == "CFDI" else estado
        elif mes not in fuentes or (mes < actual and fuentes[mes] == ("SAT", 0)):
            plan.nuevos.append(p)
    return plan


@dataclass
class Revision:
    periodo: Periodo
    folio: str = ""
    firma: CredencialEFirma | None = field(default=None, repr=False)
    vence: float = 0
    errores: int = 0
    mensaje: str = ""
    lista: bool = False

    def finalizar(self, mensaje, *, lista=False):
        self.firma = None
        self.mensaje = mensaje
        self.lista = lista

    def temporal(self):
        self.errores += 1
        if self.errores >= 3:
            self.finalizar("Fallaron tres consultas al SAT. Revisa la conexión y usa Consultar avance.")
        else:
            self.mensaje = "No hubo respuesta válida del SAT. Se reintentará en un minuto."


def explicar(estado):
    if estado == sat.LOCAL:
        return "Usa Consultar avance para reintentar con el ZIP local."
    if estado == "Envío por confirmar":
        return "El SAT no confirmó el folio. No repitas el envío. Verifica la solicitud en Descargas SAT."
    if estado.startswith("Vencida"):
        return "El folio venció. Revisa y libera la reserva en Descargas SAT para solicitar otro."
    codigo = estado.split(" · SAT ")[-1]
    return MOTIVOS.get(codigo, REVISAR)


def consultar(config, revision, api):
    p = revision.periodo
    try:
        resultado = sat.seguir(config, p, api, folio_metadata=revision.folio)
        if resultado is None:
            revision.errores = 0
            revision.mensaje = "En proceso. ConXml consultará el folio cada minuto."
            return
        try:
            resumen = comparar(config, p)
        except Exception:
            revision.finalizar("Metadatos guardados. Repite la comparación local en Más opciones.", lista=True)
            return
        revision.finalizar(f'Metadatos listos · {resumen["sat"]:,} CFDI · '
                           f'{resumen["recuperar"]:,} para recuperar · {resumen["revisar"]:,} para revisar.', lista=True)
    except (ErrorDescargaSAT, TimeoutError, ConnectionError):
        revision.temporal()
    except OSError:
        revision.finalizar("No se pudo guardar el paquete. Revisa el espacio y los permisos de la carpeta.")
    except Exception as exc:
        pedidos = sat.pedidos(config, p)
        if not pedidos or pedidos[0][1] != revision.folio:
            revision.finalizar("El folio ya no está activo. Actualiza la comparación local.")
        elif pedidos[0][2] != "En proceso":
            estado = pedidos[0][2]
            revision.finalizar(f"{estado}. {explicar(estado)}")
        elif isinstance(exc, ValueError) and "conteo SAT" in str(exc):
            revision.finalizar("El número de registros recibidos no coincide con el SAT. Se conservan los datos anteriores. Usa Consultar avance.")
        else:
            revision.finalizar("Paquete incompleto o inválido. Se conservan los datos anteriores. Usa Consultar avance.")


def iniciar(config, periodos, accion, secreto, *, plan=None, progreso=None, cancelar=None):
    """Solo una verificación inmediata. Nunca emitir CFDI ni reenviar un folio."""
    if (not periodos or len(set(periodos)) != len(periodos)
            or len({(p.cliente, p.rfc, p.mes[:4]) for p in periodos}) != 1
            or (accion == "ejercicio" and (not plan or periodos != plan.periodos))):
        secreto.clear()
        raise ValueError("Revisa el ejercicio y el RFC antes de solicitar metadatos.")
    try:
        api = sat.abrir(config, periodos[0], secreto.pop())
    except Exception as exc:
        # Solo publicar textos locales conocidos, nunca un fallo SOAP ni datos de la llave.
        mensaje = FIRMA
        for texto in ("Configura la e.firma local del cliente en Descargas SAT.",
                      "La e.firma no corresponde al cliente.",
                      "El certificado de e.firma está vencido o aún no es válido.",
                      "El certificado .cer y la llave .key no pertenecen al mismo par de e.firma."):
            if str(exc) == texto:
                mensaje = texto
                break
        return [Revision(periodos[0], mensaje=mensaje)]
    finally:
        secreto.clear()
    vence = monotonic() + 1800
    revisiones = [Revision(p) for p in periodos]
    contador = 0
    bloqueo = Lock()

    def procesar(cliente_sat, grupo):
        nonlocal contador
        for revision in grupo:
            if cancelar and cancelar():
                return
            _procesar_periodo(config, cliente_sat, revision, accion, plan, vence, cancelar)
            if progreso:
                with bloqueo:
                    contador += 1
                    progreso(contador, len(periodos))

    try:
        grupos = [[r for r in revisiones if r.periodo.direccion == sentido] for sentido in SENTIDOS]
        if accion == "ejercicio" and all(grupos):
            # La firma se desbloquea una sola vez. Cada dirección tiene su propia sesión HTTP.
            segunda = sat.ClienteDescargaSAT(api.fiel)
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    tareas = [pool.submit(procesar, cliente_sat, grupo)
                              for cliente_sat, grupo in zip((api, segunda), grupos)]
                    for tarea in tareas:
                        tarea.result()
            finally:
                segunda.cerrar()
        else:
            procesar(api, revisiones)
        if cancelar and cancelar():
            for r in revisiones:
                r.firma = None
            return []
        return revisiones
    finally:
        api.cerrar()


def _procesar_periodo(config, api, revision, accion, plan, vence, cancelar):
    p = revision.periodo
    if monotonic() >= vence:
        revision.finalizar("Sesión vencida. Retoma el ejercicio desde el visor fiscal.")
        return
    try:
        if accion == "sat":
            sat.solicitar(config, p, api)
        elif accion == "ejercicio" and p in plan.nuevos:
            if not sat.solicitar(config, p, api, solo_faltante=True):
                revision.finalizar("El mes ya dispone de metadatos.", lista=True)
                return
        pedidos = sat.pedidos(config, p)
        if not pedidos or pedidos[0][0] != "Metadata":
            revision.finalizar("No hay un folio de metadatos pendiente.")
            return
        _, folio, estado, _ = pedidos[0]
        if accion == "ejercicio" and folio != plan.reanudar.get(p, folio):
            revision.finalizar("El folio cambió. Revisa la solicitud en Descargas SAT.")
            return
        if not folio or estado != "En proceso":
            revision.finalizar(explicar(estado))
            return
        revision.folio = folio
        revision.firma = api.fiel
        revision.vence = vence
        if cancelar and cancelar():
            revision.firma = None
            return
        consultar(config, revision, api)
    except Exception:
        revision.finalizar(REVISAR)
        try:
            pedidos = sat.pedidos(config, p)
            if pedidos:
                estado = pedidos[0][2]
                if estado == "En proceso":
                    revision.finalizar("Hay una solicitud en proceso. Usa Consultar avance.")
                else:
                    revision.finalizar(f"{estado}. {explicar(estado)}")
        except Exception:
            revision.finalizar("No se pudo leer el catálogo local. Comprueba el cliente y el RFC.")


def revisar(config, revision):
    if not revision.firma or revision.vence <= monotonic():
        revision.finalizar("Terminó la sesión de seguimiento. Usa Consultar avance para reanudarla.")
        return
    try:
        api = sat.ClienteDescargaSAT(revision.firma)
        try:
            consultar(config, revision, api)
        finally:
            api.cerrar()
    except Exception:
        revision.finalizar("Se pausó el seguimiento. Comprueba el cliente y el RFC en Descargas SAT.")
