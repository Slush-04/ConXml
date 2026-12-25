"""Traslada los paquetes de Windows sin exponerlos en los artefactos de Actions."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import secrets


def transfer(client, bucket, folder, version, run_id, commit, *, upload):
    if not re.fullmatch(r'(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){2}', version):
        raise ValueError('Versión inválida')
    prefix = f'builds/{version}/'
    manifest_name = 'ConXml-build-manifest.json'
    path = folder / 'manifest' / manifest_name
    if upload:
        raw = path.read_bytes()
    else:
        raw = client.get_object(Bucket=bucket, Key=prefix+manifest_name)['Body'].read(65537)
    if len(raw) > 65536:
        raise ValueError('Manifiesto demasiado grande')
    manifest = json.loads(raw)
    if (manifest['schema'] != 1 or manifest['repository'].lower() != 'slush-04/conxml'
            or manifest['head_sha'] != commit or manifest['run_id'] != int(run_id)
            or manifest['version'] != version or len(manifest['artifacts']) != 2):
        raise ValueError('Esta compilación no corresponde a la ejecución seleccionada')
    names = {'zip': f'ConXml-{version}-windows-x64.zip', 'installer': f'ConXml-Setup-{version}-windows-x64.exe'}
    for item in manifest['artifacts']:
        name = names.pop(item['kind'])
        if item['name'] != name or not 0 < item['size'] <= 600*1024*1024:
            raise ValueError('Paquete inválido')
        target = (folder / 'installer' if item['kind']=='installer' else folder) / name
        digest = hashlib.sha256()
        if upload:
            with target.open('rb') as f:
                digest = hashlib.file_digest(f, 'sha256')
            if digest.hexdigest() != item['sha256'] or target.stat().st_size != item['size']:
                raise ValueError('El paquete cambió antes de subirlo')
            with target.open('rb') as f:
                client.put_object(Bucket=bucket, Key=prefix+name, Body=f, IfNoneMatch='*')
        target.parent.mkdir(parents=True, exist_ok=True)
        stream = client.get_object(Bucket=bucket, Key=prefix+name)['Body']
        digest = hashlib.sha256()
        size = 0
        with open(os.devnull if upload else target, 'wb' if upload else 'xb') as output:
            while chunk := stream.read(1024*1024):
                size += len(chunk)
                if size > item['size']:
                    raise ValueError('Tamaño superior al manifiesto')
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != item['sha256'] or size != item['size']:
            raise ValueError('El paquete remoto no coincide con el manifiesto')
        if not upload:
            target.with_suffix(target.suffix+'.sha256').write_text(f'{item["sha256"]}  {name}\n', encoding='ascii')
    if upload:
        client.put_object(Bucket=bucket, Key=prefix+manifest_name, Body=raw, IfNoneMatch='*')


class Storage:
    """Servicio de paquetes sin redirecciones ni acceso a la base de licencias."""
    def request(self, method, key, body=None, *, upload=None, index=None):
        from http.client import HTTPSConnection
        headers = {'Authorization': 'Bearer ' + os.environ['R2_TOKEN'], 'Connection': 'close'}
        if upload:
            headers.update({'X-Upload': upload, 'X-Index': str(index)})
        if body is not None:
            headers['Content-Length'] = str(len(body) if isinstance(body, bytes) else os.fstat(body.fileno()).st_size)
        conn = HTTPSConnection('conxml-build-storage.slush04-conxml.workers.dev', timeout=180)
        conn.request(method, '/' + key, body, headers)
        response = conn.getresponse()
        if response.status != (201 if method != 'GET' else 200):
            response.close()
            if response.status == 412:
                raise FileExistsError(key)
            raise RuntimeError(f'R2 {method}: HTTP {response.status}')
        return response

    def put_object(self, *, Bucket, Key, Body, IfNoneMatch):
        if Bucket != 'conxml-paquetes' or IfNoneMatch != '*':
            raise ValueError('Operación no permitida')
        if isinstance(Body, bytes):
            self.request('PUT', Key, Body).close()
            return
        upload = secrets.token_hex(16)
        count = 0
        while block := Body.read(64 * 1024 * 1024):
            self.request('PUT', Key, block, upload=upload, index=count).close()
            count += 1
        self.request('POST', Key, b'', upload=upload, index=count).close()

    def get_object(self, *, Bucket, Key):
        return {'Body': self.request('GET', Key)}


if __name__ == '__main__':
    if sys.argv[1:] not in (['upload'], ['download']):
        raise SystemExit('Configuración de R2 inválida')
    uploading = sys.argv[1]=='upload'
    transfer(Storage(), 'conxml-paquetes', Path('dist' if uploading else 'build-artifact'),
             os.environ['CONXML_RELEASE_VERSION'], os.environ['R2_BUILD_ID'], os.environ['R2_BUILD_SHA'], upload=uploading)
