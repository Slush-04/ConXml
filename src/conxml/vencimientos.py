"""Vigencia local de certificados públicos de clientes activos."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from conxml.sat.boveda_firma import certificado_guardado
from conxml.servicios import carpeta, leer_certificado

PLAZOS = (90, 60, 30, 15, 7, 1)
TIPOS = ("e.firma", "CSD", "Por identificar")
ALERTAS = ("Vencido", "Por vencer")


@dataclass(frozen=True)
class Vigencia:
    nombre: str
    rfc: str
    estado: str
    tipo: str = ""
    serie: str = ""
    fin: datetime | None = None
    dias: str = ""
    ruta: Path | None = None
    huella: str = ""
    detalle: str = ""


def revisar(config, clientes, plazo=30, tipos=None, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    tipos = tipos or {}
    filas = []
    for cliente in clientes:
        clave, nombre, rfc = (cliente[k] for k in ("clave", "nombre", "rfc"))
        try:
            directorio = carpeta(config, clave, rfc, "certificados")
            firma = certificado_guardado(config, clave)
            archivos = [firma] if firma.is_file() else []
            if directorio.exists():
                archivos.extend(p for p in directorio.iterdir() if p.suffix.lower() == ".cer")
        except (ValueError, OSError) as exc:
            filas.append(Vigencia(nombre, rfc, "Revisar", detalle=str(exc)))
            continue
        if not archivos:
            filas.append(Vigencia(nombre, rfc, "Sin archivos"))
        vistos = set()
        for ruta in archivos:
            try:
                if ruta.is_symlink():
                    raise ValueError("No se admiten enlaces a certificados.")
                datos = ruta.read_bytes()
                huella = sha256(datos).hexdigest()
                if huella in vistos:
                    continue
                cer, serie = leer_certificado(datos, rfc)
                vistos.add(huella)
                fin = cer.not_valid_after_utc
                restante = fin - ahora
                dias = str(restante.days) if restante.days else "<1"
                if ahora < cer.not_valid_before_utc:
                    estado = "Aún no inicia"
                elif ahora > fin:
                    estado = "Vencido"
                    dias = "—"
                elif restante <= timedelta(days=plazo):
                    estado = "Por vencer"
                else:
                    estado = "Vigente"
                tipo = "e.firma" if ruta == firma else tipos.get(huella, "Por identificar")
                filas.append(Vigencia(nombre, rfc, estado, tipo, serie, fin, dias, ruta,
                                      "" if ruta == firma else huella))
            except (OSError, ValueError, RuntimeError) as exc:
                filas.append(Vigencia(nombre, rfc, "Revisar", detalle=f"{ruta.name} · {exc}"))
    orden = (*ALERTAS, "Revisar", "Aún no inicia", "Vigente", "Sin archivos")
    return sorted(filas, key=lambda f: (orden.index(f.estado), f.fin or ahora, f.nombre))
