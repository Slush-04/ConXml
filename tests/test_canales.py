import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conxml import licensing_client as lc
from conxml.updates import Release, Updater, UpdateError


@pytest.fixture
def offer(update_signer, tmp_path, monkeypatch):
    c = SimpleNamespace(url='https://example.test', required=True, allowed=lambda:True,
                        record={'device_id':'A','token':'temp'})
    monkeypatch.setattr(lc, 'get_client', lambda:c)
    r = update_signer(Release('1.2.3','',hashlib.sha256(b'abc').hexdigest(),3,'ConXml-1.2.3-windows-x64.zip'))
    response = dict(beta=json.loads(r.signature))
    monkeypatch.setattr(lc, 'request_json', lambda *a:response)
    return Updater(tmp_path,current='1.2.2'),response


def test_no_downgrade_or_reinstall(offer):
    updater, response = offer
    assert updater._beta_release().beta
    for updater.current in ('1.2.3','1.2.4'):
        assert updater._beta_release() is None
    response['beta'] = None
    assert updater._beta_release() is None


def test_invalid_signature(offer):
    updater, response = offer
    response['beta']['size'] += 1
    with pytest.raises(UpdateError):
        updater._beta_release()


def test_revalidate_and_do_not_redirect(offer, monkeypatch):
    updater, _ = offer
    r = updater._beta_release()
    post = Mock(return_value=Mock(status_code=403))
    monkeypatch.setattr('conxml.updates.requests.post', post)
    with pytest.raises(UpdateError):
        updater.download(replace(r,url='https://other.test/'))
    post.assert_not_called()
    for code in (403,302):
        post.return_value.status_code = code
        with pytest.raises(UpdateError):
            updater.download(r)
        assert post.call_args.kwargs['allow_redirects'] is False
    assert not list(updater.cache.iterdir())
