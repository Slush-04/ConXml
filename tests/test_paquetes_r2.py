import hashlib
import io
import json
from pathlib import Path
from runpy import run_path

import pytest

ROOT = Path(__file__).resolve().parents[1]
transfer = run_path(str(ROOT / 'scripts/paquetes_r2.py'))['transfer']


class Bucket(dict):
    def put_object(self, *, Bucket, Key, Body, IfNoneMatch):
        assert IfNoneMatch == '*'
        if Key in self:
            raise FileExistsError()
        self[Key] = Body if isinstance(Body, bytes) else Body.read()

    def get_object(self, *, Bucket, Key):
        return dict(Body=io.BytesIO(self[Key]))


def test_recuperar_y_rechazar_cambios(tmp_path):
    bucket = Bucket()
    source = tmp_path/'dist'
    (source/'manifest').mkdir(parents=True)
    (source/'installer').mkdir()
    manifest = dict(schema=1,version='1.2.3',head_sha='a'*40,run_id=123,repository='Slush-04/ConXml',artifacts=[])
    for kind,name in [('installer','ConXml-Setup-1.2.3-windows-x64.exe'),('zip','ConXml-1.2.3-windows-x64.zip')]:
        data=kind.encode()
        path=(source/'installer' if kind=='installer' else source)/name
        path.write_bytes(data)
        manifest['artifacts'].append(dict(kind=kind,name=name,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
    (source/'manifest'/'ConXml-build-manifest.json').write_text(json.dumps(manifest))
    def move(folder, upload=False):
        transfer(bucket,'demo',folder,'1.2.3',123,'a'*40,upload=upload)
    move(source,True)
    with pytest.raises(FileExistsError):
        move(source,True)
    target=tmp_path/'out'
    move(target)
    assert (target/'installer'/'ConXml-Setup-1.2.3-windows-x64.exe').read_bytes()==b'installer'
    assert (target/name).read_bytes()==b'zip'
    bucket['builds/1.2.3/'+name]=b'bad'
    with pytest.raises(ValueError):
        move(tmp_path/'bad')


def test_actions_only_exposes_manifest():
    s=(ROOT/'.github/workflows/windows-release.yml').read_text()
    assert 'ConXml-Windows-dist' not in s and 'dist/update-smoke/' not in s
    assert s.count('actions/upload-artifact') == 1
    assert 'path: dist/manifest/ConXml-build-manifest.json' in s


def test_subida_por_partes(monkeypatch):
    storage = transfer.__globals__['Storage']()
    calls = []
    def request(method, key, body, **options):
        calls.append((method, key, body, options))
        return io.BytesIO()
    monkeypatch.setattr(storage, 'request', request)
    class Source(io.BytesIO):
        def read(self, size):
            assert size == 64 * 1024 * 1024
            return super().read(3)
    storage.put_object(Bucket='conxml-paquetes', Key='sample', Body=Source(b'12345'), IfNoneMatch='*')
    assert [(m, b, opts['index']) for m, _, b, opts in calls] == [
        ('PUT', b'123', 0), ('PUT', b'45', 1), ('POST', b'', 2)]
    assert len({opts['upload'] for _, _, _, opts in calls}) == 1
