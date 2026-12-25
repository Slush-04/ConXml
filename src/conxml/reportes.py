"""Reportes voluntarios. Sin acceso al catálogo, archivos o registros locales."""
from dataclasses import dataclass
import platform
from uuid import uuid4

from conxml import __version__, licensing_client

TIPOS = {'Error': 'error', 'Sugerencia': 'suggestion'}
MODULOS = ('General', 'Activación', 'Bóveda', 'Descargas SAT', 'Facturas', 'Pagos-PPD',
           'Nómina', 'Conciliación SAT', 'Visor fiscal', 'Servicios SAT', 'DIOT',
           'Excel', 'PDF', 'Actualizaciones', 'Otro')


@dataclass(frozen=True)
class Reporte:
    operacion: str
    tipo: str
    modulo: str
    descripcion: str
    sistema: str

    @classmethod
    def preparar(cls, tipo, modulo, texto):
        descripcion = ' '.join(texto.split())
        if tipo not in TIPOS or modulo not in MODULOS:
            raise ValueError('Selecciona el tipo y el módulo.')
        if not descripcion or len(descripcion.encode('utf-16-le')) > 2000:
            raise ValueError('Escribe una descripción de hasta 1000 caracteres.')
        return cls(str(uuid4()), tipo, modulo, descripcion, platform.system() + ' ' + platform.release())

    def enviar(self, cliente=None):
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
