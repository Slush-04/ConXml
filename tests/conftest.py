"""Claves efímeras para probar firmas reales, sin acceder al llavero del usuario."""
import json
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from conxml.update_signatures import REPOSITORY, encode64, key_id, signing_bytes


@pytest.fixture
def update_signer(monkeypatch):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes_raw()
    identifier = key_id(public)
    trusted = {identifier: public}
    monkeypatch.setattr('conxml.updates.TRUSTED_UPDATE_KEYS', trusted)

    def sign(release):
        metadata = dict(schema=1, repository=REPOSITORY, version=release.version, name=release.name,
                        kind=release.kind, size=release.size, sha256=release.sha256, key_id=identifier)
        document = {**metadata, 'signature': encode64(key.sign(signing_bytes(metadata)))}
        return replace(release, signature=json.dumps(document).encode())
    sign.key = key
    sign.trusted = trusted
    return sign
