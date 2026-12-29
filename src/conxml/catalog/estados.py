"""Vigencia de un CFDI en un corte local, sin modificar las fuentes del SAT."""


def validaciones(db, cliente, rfc):
    """Última consulta puntual por UUID, limitada al titular del cotejo."""
    resultado = {}
    for uuid, estado, fecha in db.execute(
        "SELECT uuid,estado,fecha FROM cotejo_validacion WHERE cliente=? AND rfc=?",
        (cliente, rfc),
    ):
        clave = uuid.upper()
        resultado[clave] = mas_reciente(resultado.get(clave), (estado, fecha))
    return resultado


def mas_reciente(*fuentes):
    """Las fechas locales se guardan en ISO. A igual corte, prima la cancelación."""
    elegida = None
    definitiva = None
    for fuente in fuentes:
        if not fuente or not fuente[0]:
            continue
        estado, fecha = fuente
        fecha = fecha or ""
        if estado.strip().lower() in ("cancelado", "cancelada"):
            estado = "Cancelado"
        if estado in ("Vigente", "Cancelado") and (
            not definitiva or fecha > definitiva[1]
            or (fecha == definitiva[1] and estado == "Cancelado")
        ):
            definitiva = estado, fecha
        if (not elegida or fecha > elegida[1]
                or (fecha == elegida[1] and elegida[0] != "Cancelado")):
            elegida = estado, fecha
    # Una consulta sin resultado no acredita que una cancelación se revirtió.
    if definitiva and definitiva[0] == "Cancelado":
        return definitiva
    return elegida


def estado_efectivo(fila, verificaciones, metadato=None):
    """El cotejo compara el estado local contra el metadato, sin mezclar ambos."""
    local = (fila["estatus"], fila["estatus_fecha"])
    puntual = verificaciones.get(fila["uuid"].upper())
    vigente = mas_reciente(local, metadato, puntual)
    return vigente[0] if vigente else None
