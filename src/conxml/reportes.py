"""Reportes voluntarios. Sin acceso al catálogo, archivos o registros locales."""
from dataclasses import dataclass, field
import platform
from uuid import uuid4

from conxml import __version__, licensing_client
from conxml.privacidad_reportes import ocultar_datos

TIPOS = {'Error': 'error', 'Sugerencia': 'suggestion'}
MODULOS = ('General', 'Activación', 'Bóveda', 'Descargas SAT', 'Facturas', 'Pagos-PPD',
           'Nómina', 'Conciliación SAT', 'Visor fiscal', 'Servicios SAT', 'DIOT',
           'Excel', 'PDF', 'Actualizaciones', 'Otro')


def _descripcion(texto):
    normalizado = ' '.join(texto.split())
    if not normalizado or len(normalizado.encode('utf-16-le')) > 2000:
        raise ValueError('Escribe una descripción de hasta 1000 caracteres.')
    protegido = ocultar_datos(normalizado)
    if not protegido.strip() or len(protegido.encode('utf-16-le')) > 2000:
        raise ValueError('Ajusta la descripción para que tenga entre 1 y 1000 caracteres al ocultar los datos.')
    return protegido


@dataclass(frozen=True)
class Reporte:
    operacion: str
    tipo: str
    modulo: str
    descripcion: str = field(repr=False)
    sistema: str

    @classmethod
    def preparar(cls, tipo, modulo, texto):
        if tipo not in TIPOS or modulo not in MODULOS:
            raise ValueError('Selecciona el tipo y el módulo.')
        return cls(str(uuid4()), tipo, modulo, _descripcion(texto), platform.system() + ' ' + platform.release())

    def enviar(self, cliente=None):
        # No aceptar borradores construidos sin preparar ni cambiar el texto ya confirmado.
        if self.descripcion != _descripcion(self.descripcion):
            raise ValueError('Vuelve a revisar la descripción antes de enviarla.')
        cliente = cliente or licensing_client.get_client()
        if not cliente.required or not cliente.allowed():
            raise RuntimeError('Se necesita una instalación activada.')
        payload = dict(operation_id=self.operacion, device_id=cliente.record['device_id'],
                       kind=TIPOS[self.tipo], module=self.modulo, description=self.descripcion,
                       version=__version__, os=self.sistema)
        result = licensing_client.request_json(cliente.url, '/v1/reports', payload, cliente.record['token'])
        folio = result.get('folio')
        if type(folio) is not int or not 0 < folio < 2**53:
            raise ValueError('El servicio no confirmó el folio.')
        return folio
