"""Comparación local de claves públicas y firmas de artefactos sintéticos."""
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from conxml.update_signatures import encode64, key_id, verify_signature
from conxml.update_trust import TRUSTED_UPDATE_KEYS

manager = Path(__file__).resolve().parents[2] / "ConXml-UpdateManager-main"
sys.path.insert(0, str(manager / "src"))
from conxml_update_manager.signing import sign_build
from conxml_update_manager.update_trust import TRUSTED_UPDATE_KEYS as admin_keys


def comprobar():
    assert admin_keys and admin_keys == TRUSTED_UPDATE_KEYS, "Revisar claves de actualización"
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes_raw()
    keys = {key_id(public): public}
    vault = Mock(get_password=Mock(return_value=encode64(key.private_bytes_raw())))
    bundle = run_path(str(manager / "tests/test_signing.py"))["bundle"]
    with TemporaryDirectory() as tmp:
        documentos = json.loads(sign_build(bundle(Path(tmp)), "1.2.3", vault=vault, trusted_keys=keys))
        assert {d["kind"] for d in documentos} == {"zip", "installer"}
        for doc in documentos:
            datos = verify_signature(json.dumps(doc).encode(), keys)
            assert datos["version"] == "1.2.3"
    print("Claves públicas coincidentes. Firmas efímeras de ZIP e instalador aceptadas por ConXml.")


if __name__ == "__main__":
    comprobar()
