"""Plan de descarga manual por fecha de emisión y comprobación local de REP."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
import json

from conxml.boveda import carpetas_cliente
from conxml.cfdi import CFDIParseError, parse_comprobante, parse_pagos
from conxml.conciliacion import contenido, leer_archivos
from conxml.pertenencia import direccion_comprobante, rfc_actual
from conxml.sat.archivo_solicitudes import paquetes_locales
from conxml.sat.descarga_masiva import ErrorDescargaSAT, FiltroDescarga
from conxml.sat.seguimiento import solicitud_existente

DIA = timedelta(days=1)


@dataclass
class PlanDescarga:
    principal: FiltroDescarga
    envios: list[tuple[str, FiltroDescarga]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    existentes: list[str] = field(default_factory=list)
    registrados: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)


def _inventario(config, cliente, filtro, fin):
    """Indexar por UUID incluso los XML que aún no se han cargado en el visor."""
    inicio = filtro.fecha_inicial
    locales = {}
    for direccion, anio, mes, carpeta in carpetas_cliente(config, cliente):
        if direccion != filtro.direccion or not inicio.year <= int(anio) <= fin.year:
            continue
        if mes and not inicio.strftime('%Y-%m') <= f'{anio}-{mes}' <= fin.strftime('%Y-%m'):
            continue
        if carpeta.is_symlink() or any(p.is_symlink() for p in carpeta.parents):
            continue
        for archivo in carpeta.iterdir():
            if archivo.suffix.lower() != '.xml' or archivo.is_symlink() or not archivo.is_file():
                continue
            try:
                c = parse_comprobante(archivo)
                if (c.tipo_comprobante != 'P' or not c.uuid or not inicio <= c.fecha.date() <= fin
                        or direccion_comprobante(c.emisor_rfc, filtro.rfc, c.receptor_rfc) != direccion):
                    continue
                pagos = [p.fecha.date() for p in parse_pagos(c) if p.fecha.year > 1]
                if pagos:
                    locales[c.uuid.upper()] = (c.fecha.date(), any(inicio <= p <= filtro.fecha_final for p in pagos))
            except (CFDIParseError, ValueError, OSError):
                continue  # Un archivo inválido nunca acredita cobertura.
    return locales


def _tramos_sin_faltantes(inicio, fin, registros, locales):
    """Un REP faltante invalida su día, aunque haya otro XML de la misma fecha."""
    faltan = {dia for uuid, dia in registros.items()
              if inicio <= dia <= fin and (uuid not in locales or locales[uuid][0] != dia)}
    for dia in sorted(faltan):
        if inicio < dia:
            yield inicio, dia - DIA
        inicio = dia + DIA
    if inicio <= fin:
        yield inicio, fin


def _cobertura(cat, config, cliente, filtro, locales):
    inicio, fin = filtro.fecha_inicial, filtro.fecha_final
    args = cliente, filtro.rfc, filtro.direccion
    # Una conciliación completa aporta el universo de UUID, incluso sin ZIP.
    meses = set()
    for mes, datos in cat.conn.execute("""SELECT periodo, datos FROM cotejo_sat
            WHERE cliente=? AND rfc=? AND direccion=? AND completo=1 AND origen='SAT'
            AND periodo BETWEEN ? AND ?""", (*args, inicio.isoformat()[:7], fin.isoformat()[:7])):
        primero = date.fromisoformat(mes + '-01')
        ultimo = primero.replace(day=monthrange(primero.year, primero.month)[1])
        registros = {uuid: date.fromisoformat(m['fecha'][:10]) for uuid, m in json.loads(datos).items()
                     if m['tipo'] == 'P' and (filtro.direccion == 'Emitidos' or m['sat'] == 'Vigente')}
        meses.add(mes)
        yield from _tramos_sin_faltantes(max(inicio, primero), min(fin, ultimo), registros, locales)

    # La tarea diaria termina a la hora de ejecución y no cubre el día entero.
    for folio, desde, hasta, recuperado, cantidad, tipo in cat.conn.execute("""
            SELECT id_sat,fecha_inicial,fecha_final,recuperado,numero_cfdis,tipo_comprobante
            FROM solicitudes_descarga WHERE cliente=? AND rfc=? AND direccion=?
            AND tipo_comprobante IN ('','P') AND fecha_inicial<=? AND fecha_final>=?
            AND (estado IN (1,2,3) OR recuperado=1)
            AND (fecha_inicial<>fecha_final OR id_sat NOT IN (SELECT id_sat FROM sat_solicitudes_periodicas))""",
            (*args, fin.isoformat(), inicio.isoformat())):
        a, b = max(inicio, date.fromisoformat(desde)), min(fin, date.fromisoformat(hasta))
        if not recuperado:
            yield a, b  # El seguimiento ya tiene un folio en curso.
            continue
        if a.isoformat()[:7] == b.isoformat()[:7] and a.isoformat()[:7] in meses:
            continue
        # No basta contar archivos sueltos. Comparar el paquete ya recuperado
        # contra la bóveda, incluso si el folio anterior era de todos los tipos.
        registros = {}
        vistos = set()
        try:
            for _, paquete in leer_archivos(paquetes_locales(config, cliente, folio), {'.zip'}):
                for xml in contenido(paquete, '.xml'):
                    c = parse_comprobante("sat.xml", contenido=xml)
                    if (not c.uuid or not desde <= c.fecha.date().isoformat() <= hasta
                            or (tipo and c.tipo_comprobante != tipo)
                            or direccion_comprobante(c.emisor_rfc, filtro.rfc, c.receptor_rfc) != filtro.direccion):
                        raise ValueError("El paquete no corresponde al filtro")
                    vistos.add(c.uuid.upper())
                    if c.tipo_comprobante == 'P':
                        registros[c.uuid.upper()] = c.fecha.date()
        except (ValueError, CFDIParseError, OSError):
            continue
        if not cantidad or len(vistos) != cantidad:
            continue
        # Los metadatos completos prevalecen sobre paquetes anteriores.
        while a <= b:
            ultimo = min(b, a.replace(day=monthrange(a.year, a.month)[1]))
            if a.isoformat()[:7] not in meses:
                yield from _tramos_sin_faltantes(a, ultimo, registros, locales)
            if ultimo == b:
                break
            a = ultimo + DIA


def _recortar(filtro, cubiertos):
    """Conservar un solo intervalo SAT, recortando los extremos ya cubiertos."""
    a, b = filtro.fecha_inicial, filtro.fecha_final
    for inicio, fin in sorted(cubiertos):
        if inicio <= a <= fin:
            if fin >= b:
                return None
            a = fin + DIA
    for inicio, fin in sorted(cubiertos, reverse=True):
        if inicio <= b <= fin:
            b = inicio - DIA
    return replace(filtro, fecha_inicial=a, fecha_final=b)


def planificar(cat, config, cliente, principal, ampliado=None):
    principal.validar()
    rfc_actual(cat.conn, cliente, principal.rfc)
    plan = PlanDescarga(principal)
    filtros = [('Principal', principal)]
    if ampliado is not None:
        if ampliado <= principal.fecha_final:
            raise ErrorDescargaSAT("Emitidos hasta debe ser posterior al final del periodo.")
        locales = _inventario(config, cliente, principal, ampliado)
        dentro = sum(coincide for _, coincide in locales.values())
        tardios = sum(coincide and dia > principal.fecha_final for dia, coincide in locales.values())
        plan.avisos.append(f"Bóveda: {dentro} REP con pago en el periodo (emisión posterior: {tardios}).")
        filtros.append(('Complementaria', replace(principal, fecha_inicial=principal.fecha_final + DIA,
                                                 fecha_final=ampliado, tipo_comprobante='P')))
    for clase, filtro in filtros:
        if ampliado and filtro.tipo_comprobante == 'P':
            cubiertos = list(_cobertura(cat, config, cliente, filtro, locales))
            filtro = _recortar(filtro, cubiertos)
            if filtro is None:
                plan.avisos.append(f"{clase}: REP cubiertos o en seguimiento.")
                continue
            if any(filtro.fecha_inicial <= a <= filtro.fecha_final for a, _ in cubiertos):
                plan.avisos.append(f"{clase}: hay fechas separadas. Se omitirán UUID repetidos al guardar.")
        previo = solicitud_existente(cat, cliente, filtro)
        if previo is None:
            plan.envios.append((clase, filtro))
            continue
        plan.existentes.append(previo['id_sat'])
        motivo = ("SAT 5002, revisa los subperiodos" if previo['estado'] == 5 else
                  "ya recuperada, revisa la bóveda o el ZIP" if previo['recuperado'] else "en seguimiento")
        plan.avisos.append(f"{clase}: {motivo}.")
    return plan


def enviar(cat, sat, cliente, plan):
    """Confirmar cada folio antes del siguiente envío para tolerar fallos parciales."""
    for clase, filtro in plan.envios:
        rfc_actual(cat.conn, cliente, filtro.rfc)
        try:
            respuesta = sat.solicitar(filtro)
        except ErrorDescargaSAT as exc:
            plan.errores.append(f"{clase}: {exc}")
            break
        if not respuesta.id_solicitud:
            motivo = respuesta.mensaje or respuesta.cod_estatus or 'sin respuesta'
            plan.errores.append(f"{clase} sin folio: {motivo}")
            continue
        with cat.lote_importacion():
            cat.guardar_solicitud_descarga(
                cliente=cliente, rfc=filtro.rfc, direccion=filtro.direccion,
                fecha_inicial=filtro.fecha_inicial.isoformat(), fecha_final=filtro.fecha_final.isoformat(),
                tipo_comprobante=filtro.tipo_comprobante, id_sat=respuesta.id_solicitud,
                cod_estatus=respuesta.cod_estatus, estado=1, mensaje=respuesta.mensaje,
            )
            cat.conn.execute("INSERT OR IGNORE INTO sat_periodos_rep VALUES (?,?,?,?)",
                             (respuesta.id_solicitud, clase, plan.principal.fecha_inicial.isoformat(),
                              plan.principal.fecha_final.isoformat()))
        plan.registrados.append(respuesta.id_solicitud)
