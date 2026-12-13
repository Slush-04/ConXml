"""Ataques contra firmas y publicación, usando Ed25519 real y claves desechables."""
from dataclasses import replace
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from conxml.update_signatures import SignatureError, verify_signature
from conxml.updates import Release, Updater, UpdateError, LATEST_URL

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('sign_updates', ROOT / 'scripts/sign_updates.py')
signer_cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signer_cli)


@pytest.fixture
def signed_release(update_signer):
    payload = b'contenido del paquete aprobado'
    release = Release('0.3.0', 'https://github.com/Slush-04/ConXml/releases/download/v0.3.0/ConXml-0.3.0-windows-x64.zip',
                      hashlib.sha256(payload).hexdigest(), len(payload), 'ConXml-0.3.0-windows-x64.zip')
    return update_signer(release), payload


def test_real_signature_and_unknown_key(signed_release, update_signer):
    release, _ = signed_release
    assert verify_signature(release.signature, update_signer.trusted)['version'] == release.version
    with pytest.raises(SignatureError, match='confianza'):
        verify_signature(release.signature, {})


@pytest.mark.parametrize('field,value', [('version', '0.4.0'), ('size', 123), ('sha256', '0' * 64),
    ('name', 'ConXml-0.4.0-windows-x64.zip'), ('kind', 'installer'), ('repository', 'attacker/ConXml'),
    ('signature', 'A' * 86), ('schema', True), ('key_id', 'ed25519-' + '0' * 24)])
def test_changing_signed_fields_invalidates_signature(signed_release, update_signer, field, value):
    release, _ = signed_release
    document = json.loads(release.signature)
    document[field] = value
    with pytest.raises(SignatureError):
        verify_signature(json.dumps(document).encode(), update_signer.trusted)


def test_duplicate_json_fields_are_rejected(signed_release, update_signer):
    release, _ = signed_release
    raw = release.signature[:-1] + b',"size":1}'
    with pytest.raises(SignatureError, match='duplicados'):
        verify_signature(raw, update_signer.trusted)


def test_unsigned_direct_download_and_install_fail_closed(tmp_path, signed_release, monkeypatch):
    release, payload = signed_release
    monkeypatch.delenv('CONXML_UPDATE_DEMO_URL', raising=False)
    # El workflow sincroniza la versión del paquete antes de ejecutar pytest.
    # Fijar una versión anterior permite que estas pruebas lleguen a validar
    # firmas aunque el build se solicite para 0.3.0 o una versión posterior.
    updater = Updater(tmp_path, current='0.2.99')
    path = tmp_path / release.name
    path.write_bytes(payload)
    unsigned = replace(release, signature=b'')
    for action in (lambda: updater.download(unsigned), lambda: updater.apply_update(unsigned, path)):
        with pytest.raises(UpdateError, match='firma'):
            action()
    monkeypatch.setattr('sys.platform', 'win32')
    monkeypatch.setattr('sys.frozen', True, raising=False)
    with pytest.raises(UpdateError, match='firma'):
        updater.launch(unsigned, path)
    assert not (tmp_path / 'actualizar.ps1').exists()


def test_recomputed_hash_without_new_signature_is_rejected(tmp_path, signed_release, update_signer, monkeypatch):
    release, _ = signed_release
    monkeypatch.delenv('CONXML_UPDATE_DEMO_URL', raising=False)
    path = tmp_path / release.name
    path.write_bytes(b'modificado')
    forged = replace(release, size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(UpdateError, match='firma'):
        Updater(tmp_path, current='0.2.99').apply_update(forged, path)


def test_signed_downgrade_is_rejected(tmp_path, signed_release, monkeypatch):
    monkeypatch.delenv('CONXML_UPDATE_DEMO_URL', raising=False)
    with pytest.raises(UpdateError, match='posterior'):
        Updater(tmp_path, current='0.4.0').download(signed_release[0])


@pytest.mark.parametrize('mode', ['valid', 'missing', 'foreign', 'oversize', 'changed_metadata'])
def test_production_feed_requires_matching_signed_sidecar(tmp_path, monkeypatch, signed_release, update_signer, mode):
    release, payload = signed_release
    monkeypatch.delenv('CONXML_UPDATE_DEMO_URL', raising=False)
    monkeypatch.setattr('sys.platform', 'win32')
    monkeypatch.setattr('platform.machine', lambda: 'AMD64')
    signature_url = release.url + '.sig.json'
    signature = release.signature if mode != 'oversize' else b' ' * 9000
    assets = [dict(name=release.name, size=release.size, digest='sha256:' + release.sha256,
                   browser_download_url=release.url, state='uploaded')]
    if mode != 'missing':
        assets.append(dict(name=release.name + '.sig.json', size=len(release.signature), state='uploaded',
                           browser_download_url=signature_url if mode != 'foreign' else 'https://evil.invalid/key'))
    if mode == 'changed_metadata':
        assets[0]['digest'] = 'sha256:' + '0' * 64
    body = json.dumps(dict(tag_name='v0.3.0', assets=assets)).encode()
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        response = requests.Response()
        response.status_code = 200
        response.raw = io.BytesIO({LATEST_URL: body, signature_url: signature, release.url: payload}[url])
        return response
    updater = Updater(tmp_path, current='0.2.99', session=SimpleNamespace(get=get))
    if mode == 'valid':
        checked = updater.check()
        assert checked.signature == release.signature
        assert updater.download(checked).read_bytes() == payload
        assert calls == [LATEST_URL, signature_url, release.url]
    else:
        with pytest.raises(UpdateError):
            updater.check()
        assert release.url not in calls


def test_frozen_binary_cannot_enable_unsigned_demo(tmp_path, monkeypatch, signed_release):
    monkeypatch.setenv('CONXML_UPDATE_DEMO_URL', 'http://127.0.0.1:8765/latest')
    monkeypatch.setattr('sys.frozen', True, raising=False)
    updater = Updater(tmp_path, current='0.2.99')
    assert updater.demo == ''
    with pytest.raises(UpdateError, match='firma'):
        updater.download(replace(signed_release[0], signature=b''))


def prepare_artifacts(tmp_path):
    (tmp_path / 'installer').mkdir()
    (tmp_path / 'ConXml-0.3.0-windows-x64.zip').write_bytes(b'ZIP revisado')
    (tmp_path / 'installer/ConXml-Setup-0.3.0-windows-x64.exe').write_bytes(b'Setup revisado')


def test_offline_signing_and_publication_verifier(tmp_path, update_signer):
    prepare_artifacts(tmp_path)
    documents = signer_cli.sign_artifacts(tmp_path, '0.3.0', update_signer.key, update_signer.trusted)
    raw = json.dumps(documents).encode()
    outputs = signer_cli.verify_artifacts(tmp_path, '0.3.0', raw, update_signer.trusted)
    assert len(outputs) == 2
    assert all(path.name.endswith('.sig.json') for path, _ in outputs)
    for _, document in outputs:
        verify_signature(document, update_signer.trusted)
    (tmp_path / 'ConXml-0.3.0-windows-x64.zip').write_bytes(b'ZIP cambiado despues de aprobar')
    with pytest.raises(SignatureError, match='compilación'):
        signer_cli.verify_artifacts(tmp_path, '0.3.0', raw, update_signer.trusted)


def test_signer_rejects_wrong_key_and_repeated_artifacts(tmp_path, update_signer):
    prepare_artifacts(tmp_path)
    with pytest.raises(ValueError, match='coincide'):
        signer_cli.sign_artifacts(tmp_path, '0.3.0', Ed25519PrivateKey.generate(), update_signer.trusted)
    documents = signer_cli.sign_artifacts(tmp_path, '0.3.0', update_signer.key, update_signer.trusted)
    with pytest.raises(ValueError, match='duplicados'):
        signer_cli.verify_artifacts(tmp_path, '0.3.0', json.dumps([documents[0], documents[0]]).encode(), update_signer.trusted)


def test_ci_verifier_never_accesses_private_key(tmp_path, update_signer, monkeypatch):
    prepare_artifacts(tmp_path)
    documents = signer_cli.sign_artifacts(tmp_path, '0.3.0', update_signer.key, update_signer.trusted)
    bundle = tmp_path / 'update-signatures.json'
    bundle.write_text(json.dumps(documents))
    monkeypatch.setattr(signer_cli, 'TRUSTED_UPDATE_KEYS', update_signer.trusted)
    def forbidden_vault():
        raise AssertionError('El verificador publico no debe acceder al llavero')
    monkeypatch.setattr(signer_cli, 'native_vault', forbidden_vault)
    assert signer_cli.main(['verify', str(tmp_path), '--version', '0.3.0', '--signatures-file', str(bundle)]) == 0
    assert (tmp_path / 'ConXml-0.3.0-windows-x64.zip.sig.json').is_file()
    assert (tmp_path / 'installer/ConXml-Setup-0.3.0-windows-x64.exe.sig.json').is_file()


def test_keygen_is_idempotent_and_only_exports_public_key(tmp_path, monkeypatch):
    monkeypatch.setattr(signer_cli, 'TRUSTED_UPDATE_KEYS', {})
    class Vault:
        stored = None
        def get_password(self, *args):
            return self.stored
        def set_password(self, service, account, value):
            self.stored = value
    vault = Vault()
    public_path = tmp_path / 'public.py'
    first = signer_cli.initialize(vault, public_path)
    original = vault.stored
    assert signer_cli.initialize(vault, public_path) == first
    assert vault.stored == original
    assert original not in public_path.read_text()
    assert 'TRUSTED_UPDATE_KEYS' in public_path.read_text()
