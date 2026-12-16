"""Horarios independientes de solicitud y revisión, ejecutables sin abrir la GUI."""
from __future__ import annotations

import argparse
import json
import os
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from tzlocal import get_localzone

from conxml import estado_local
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat.archivo_solicitudes import limpiar_vencidas
from conxml.sat.autorizacion_periodica import cargar_firma
from conxml.sat.descarga_masiva import ClienteDescargaSAT, ErrorDescargaSAT, FiltroDescarga
from conxml.sat.seguimiento import procesar_solicitud

DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']


def plan_predeterminado() -> dict:
    return {
        'activo': False, 'zona': get_localzone().key,
        'direccion': 'Ambos', 'tipo': '',
        'solicitar': {'frecuencia': 'Semanal', 'hora': '16:00'},
        'revisar': {'cada': 1, 'inicio': '08:00', 'fin': '17:00'},
    }


def planes(config: Config) -> dict:
    datos = estado_local.cargar(config.preferencias_path).get('sat_periodico', {})
    if not isinstance(datos, dict):
        return {}
    for plan in datos.values():
        plan['zona'] = get_localzone().key
        if 'dias_xml' in plan:
            del plan['dias_xml']
            plan['solicitar'].pop('cada', None)
            plan['solicitar'].pop('dia', None)
            plan['revisar'] = plan_predeterminado()['revisar']
    return datos


def validar_plan(plan: dict) -> None:
    ZoneInfo(plan['zona'])
    if plan['direccion'] not in ('Emitidos', 'Recibidos', 'Ambos') or plan['tipo'] not in ('', 'I', 'E', 'T', 'N', 'P'):
        raise ValueError('Revisa dirección y tipo de comprobante.')
    envio, revision = plan['solicitar'], plan['revisar']
    if envio['frecuencia'] not in ('Diario', 'Semanal', 'Mensual'):
        raise ValueError('Selecciona la frecuencia de envío.')
    if revision['cada'] not in (1, 2, 3):
        raise ValueError('Elige un intervalo de 1, 2 o 3 horas.')
    for valor in (envio['hora'], revision['inicio'], revision['fin']):
        if time.fromisoformat(valor).strftime('%H:%M') != valor:
            raise ValueError('Usa el formato de 24 horas HH:MM.')
    if revision['inicio'] >= revision['fin']:
        raise ValueError('La hora final debe ser posterior al inicio de la revisión.')


def guardar_plan(config: Config, cliente: str, plan: dict) -> None:
    validar_plan(plan)
    datos = planes(config)
    anterior = datos.get(cliente, {})
    nuevo = json.loads(json.dumps(plan))
    # Cambiar un horario establece un nuevo punto de inicio: no ejecuta
    # solicitudes retroactivas al guardar la configuración.
    claves = ('zona', 'solicitar', 'revisar', 'direccion', 'tipo')
    conservar = anterior.get('activo') and plan.get('activo') and all(anterior.get(k) == plan.get(k) for k in claves)
    nuevo['desde'] = anterior['desde'] if conservar else datetime.now(timezone.utc).isoformat()
    datos[cliente] = nuevo
    estado_local.guardar({'sat_periodico': datos}, config.preferencias_path)


def _horarios(plan: dict, tarea: str, fecha: date):
    horario = plan[tarea]
    zona = ZoneInfo(plan['zona'])
    if tarea == 'revisar':
        candidato = datetime.combine(fecha, time.fromisoformat(horario['inicio']), zona)
        fin = datetime.combine(fecha, time.fromisoformat(horario['fin']), zona)
        while candidato <= fin:
            yield candidato
            candidato += timedelta(hours=horario['cada'])
        return
    frecuencia = horario['frecuencia']
    if (frecuencia == 'Diario' or (frecuencia == 'Semanal' and fecha.weekday() == 0)
            or (frecuencia == 'Mensual' and fecha.day == 2)):
        yield datetime.combine(fecha, time.fromisoformat(horario['hora']), zona)


def ocurrencia(plan: dict, tarea: str, ahora: datetime) -> datetime | None:
    ahora = ahora.astimezone(ZoneInfo(plan['zona']))
    inicio = datetime.fromisoformat(plan['desde'])
    if tarea == 'revisar':
        # Solo los turnos del minuto actual. Nunca recuperar revisiones fuera de horario.
        inicio = max(inicio, ahora.replace(second=0, microsecond=0))
    dias = 1 if tarea == 'revisar' or plan['solicitar']['frecuencia'] == 'Diario' else 32
    for retroceso in range(dias):
        fecha = ahora.date() - timedelta(days=retroceso)
        for instante in _horarios(plan, tarea, fecha):
            if inicio <= instante <= ahora:
                return instante
    return None


def proximas(plan: dict, tarea: str, ahora: datetime | None = None) -> datetime:
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(ZoneInfo(plan['zona']))
    for dias in range(32):
        for instante in _horarios(plan, tarea, ahora.date() + timedelta(days=dias)):
            if instante > ahora:
                return instante
    raise ValueError('No se pudo calcular el próximo horario.')


def periodo(frecuencia: str, fecha: date) -> tuple[date, date]:
    if frecuencia == 'Diario':
        return fecha, fecha
    if frecuencia == 'Semanal':
        lunes = fecha - timedelta(days=fecha.weekday())
        return lunes - timedelta(days=7), lunes - timedelta(days=1)
    ultimo = fecha.replace(day=1) - timedelta(days=1)
    return ultimo.replace(day=1), ultimo


@contextmanager
def bloqueo(config: Config):
    config.base.mkdir(parents=True, exist_ok=True)
    stream = (config.base / '.sat-periodico.lock').open('a+b')
    obtenido = False
    try:
        if os.name == 'nt':
            import msvcrt
            stream.seek(0); stream.write(b'0'); stream.flush(); stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1); obtenido = True
            except OSError:
                pass
        else:
            import fcntl
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB); obtenido = True
            except BlockingIOError:
                pass
        yield obtenido
    finally:
        if obtenido:
            if os.name == 'nt':
                stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)
        stream.close()


def _solicitar(sat, cat: Catalogo, cliente: str, rfc: str, plan: dict, instante: datetime) -> int:
    frecuencia = plan['solicitar']['frecuencia']
    inicial, final = periodo(frecuencia, instante.date())
    direcciones = ('Emitidos', 'Recibidos') if plan['direccion'] == 'Ambos' else (plan['direccion'],)
    cantidad = 0
    for direccion in direcciones:
        repetida = cat.conn.execute(
            'SELECT id_sat FROM solicitudes_descarga WHERE cliente=? AND rfc=? AND direccion=? '
            'AND fecha_inicial=? AND fecha_final=? AND tipo_comprobante=? AND (estado IN (1,2,3) OR estado IS NULL)',
            (cliente, rfc, direccion, inicial.isoformat(), final.isoformat(), plan['tipo']),
        ).fetchone()
        if repetida:
            continue
        filtro = FiltroDescarga(rfc=rfc, direccion=direccion, fecha_inicial=inicial,
                                fecha_final=final, tipo_comprobante=plan['tipo'],
                                hora_final=instante.time() if frecuencia == 'Diario' else None)
        filtro.validar()
        respuesta = sat.solicitar(filtro)
        if not respuesta.id_solicitud:
            raise ErrorDescargaSAT(respuesta.mensaje or 'El SAT no entregó un identificador de solicitud.')
        cat.guardar_solicitud_descarga(
            cliente=cliente, rfc=rfc, direccion=direccion, fecha_inicial=inicial.isoformat(),
            fecha_final=final.isoformat(), tipo_comprobante=plan['tipo'], id_sat=respuesta.id_solicitud,
            cod_estatus=respuesta.cod_estatus, estado=1, mensaje=respuesta.mensaje,
        )
        cat.conn.execute('INSERT OR IGNORE INTO sat_solicitudes_periodicas VALUES (?)', (respuesta.id_solicitud,))
        cat.commit()
        cantidad += 1
    return cantidad


def pendientes_periodicas(cat: Catalogo, cliente: str, rfc: str) -> list[dict]:
    return [dict(fila) for fila in cat.conn.execute(
        'SELECT s.* FROM solicitudes_descarga s JOIN sat_solicitudes_periodicas p ON p.id_sat=s.id_sat '
        'WHERE s.cliente=? AND s.rfc=? AND s.recuperado=0 AND s.estado IN (1,2,3) ORDER BY s.actualizada_en',
        (cliente, rfc),
    )]


def ejecutar_pendientes(config: Config, ahora: datetime | None = None, *, firma=cargar_firma, fabrica_sat=ClienteDescargaSAT) -> list[dict]:
    """Un bloqueo entre procesos y un registro por horario impiden duplicados.

    Un fallo de envío se conserva para revisión, sin reenviar automáticamente
    una petición que el SAT podría haber aceptado antes de cortar la conexión.
    """
    from conxml.licensing_client import require_access
    require_access()
    ahora = ahora or datetime.now(timezone.utc)
    resultados = []
    with bloqueo(config) as adquirido:
        if not adquirido:
            return []
        limpiar_vencidas(config, config.db_path)
        for cliente, plan in planes(config).items():
            if not plan.get('activo'):
                continue
            try:
                validar_plan(plan)
            except (ValueError, KeyError, TypeError):
                continue
            with Catalogo(config.db_path) as cat:
                detalle = cat.obtener_cliente(cliente)
                if not detalle or not detalle['activo']:
                    continue
                for tarea in ('solicitar', 'revisar'):
                    instante = ocurrencia(plan, tarea, ahora)
                    if instante is None:
                        continue
                    if tarea == 'revisar':
                        filas = pendientes_periodicas(cat, cliente, detalle['rfc'])
                        if not filas:
                            continue
                    require_access()  # La tarea previa termina; no iniciar otra tras el vencimiento.
                    clave = instante.astimezone(timezone.utc).isoformat()
                    # INSERT OR IGNORE es la exclusión definitiva entre ejecuciones.
                    cur = cat.conn.execute(
                        'INSERT OR IGNORE INTO sat_ejecuciones_periodicas VALUES (?,?,?,?,?)',
                        (cliente, tarea, clave, 'ejecutando', ''),
                    )
                    cat.commit()
                    if not cur.rowcount:
                        continue
                    sat = None
                    try:
                        fiel = firma(config, cliente, detalle['rfc'])
                        sat = fabrica_sat(fiel)
                        if tarea == 'solicitar':
                            corte = instante
                            if plan['solicitar']['frecuencia'] == 'Diario':
                                corte = ahora.astimezone(instante.tzinfo)
                            cantidad = _solicitar(sat, cat, cliente, detalle['rfc'], plan, corte)
                            mensaje = f'{cantidad} solicitudes enviadas.'
                        else:
                            recuperadas = 0
                            for datos in filas:
                                resultado = procesar_solicitud(sat, config.db_path, datos, config, modo='organizado')
                                recuperadas += int(resultado.recuperada)
                            mensaje = f'{len(filas)} solicitudes revisadas; {recuperadas} recuperadas y organizadas.'
                        estado = 'completada'
                    except Exception as exc:
                        from conxml.diagnostico import sanitizar_texto
                        estado = 'error' if sat is not None else 'sin_autorizacion'
                        mensaje = sanitizar_texto(str(exc)) if isinstance(exc, ErrorDescargaSAT) else 'No se completó la tarea. Revisa la conexión, la autorización y el diagnóstico.'
                    finally:
                        if sat is not None:
                            sat.cerrar()
                    cat.conn.execute(
                        'UPDATE sat_ejecuciones_periodicas SET estado=?,mensaje=? WHERE cliente=? AND tarea=? AND instante=?',
                        (estado, mensaje, cliente, tarea, clave),
                    )
                    cat.commit()
                    resultados.append({'cliente': cliente, 'tarea': tarea, 'estado': estado, 'mensaje': mensaje})
    return resultados


def main() -> int:
    parser = argparse.ArgumentParser(description='Ejecutor de descargas SAT periódicas')
    parser.add_argument('--datos', required=True, type=Path)
    args = parser.parse_args()
    os.environ['CONXML_DATA_DIR'] = str(args.datos.resolve())
    from conxml.licensing_client import get_client
    client = get_client()
    if client.required:
        client.telemetry.current['kind'] = 'scheduled'
    try:
        ejecutar_pendientes(Config())
        return 0
    except Exception as exc:
        from conxml.telemetria import report_error
        report_error('command_failed', exc)
        raise
    finally:
        client.close()


if __name__ == '__main__':
    raise SystemExit(main())
