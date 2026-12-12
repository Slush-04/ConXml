import json
from uuid import uuid4
from unittest.mock import Mock
import pytest
from conxml.cloud_notices import NoticeInbox


def notice(**changes):
    return dict(id=str(uuid4()),text='Actualización disponible',expires_at=2000,**changes)


def response(rows,acks=None):
    return dict(schema=1,messages=rows,acknowledged=acks or [])


def test_receipt_and_display_survive_restarts_and_lost_responses(tmp_path):
    row=notice();inbox=NoticeInbox(tmp_path)
    inbox.accept(response([row]),[],1000)
    inbox=NoticeInbox(tmp_path)
    assert inbox.acknowledgments()==[{'id':row['id'],'state':'received'}]
    assert inbox.pending(1001)['text']==row['text']
    inbox.displayed(row['id'])
    inbox=NoticeInbox(tmp_path)
    sent=inbox.acknowledgments()
    inbox.accept(response([row]),sent,1002) # server reply lost before ack
    assert inbox.pending(1002) is None
    assert sent==[{'id':row['id'],'state':'displayed'}]
    inbox.accept(response([], [row['id']]),sent,1003)
    assert inbox.acknowledgments()==[]
    assert NoticeInbox(tmp_path).pending(1004) is None


def test_received_ack_does_not_remove_unshown_notice(tmp_path):
    row=notice();inbox=NoticeInbox(tmp_path)
    inbox.accept(response([row]),[],1000)
    inbox.accept(response([row],[row['id']]),inbox.acknowledgments(),1001)
    assert inbox.pending(1001)['id']==row['id']


def test_expired_notices_are_not_shown_and_invalid_response_is_atomic(tmp_path):
    row=notice();inbox=NoticeInbox(tmp_path)
    inbox.accept(response([row]),[],1000)
    before=inbox.path.read_bytes()
    with pytest.raises(ValueError):inbox.accept(response([{'id':'broken'}]),[],1001)
    assert inbox.path.read_bytes()==before
    assert inbox.pending(2000) is None
    inbox.accept(response([row]),[],2001)
    assert inbox.acknowledgments()==[]


def test_storage_failure_does_not_acknowledge_or_lose_unshown_message(tmp_path,monkeypatch):
    row=notice();inbox=NoticeInbox(tmp_path)
    inbox.accept(response([row]),[],1000)
    monkeypatch.setattr('conxml.cloud_notices.save_record',Mock(side_effect=OSError('disk')))
    with pytest.raises(OSError):inbox.displayed(row['id'])
    assert inbox.acknowledgments()[0]['state']=='received'
    with pytest.raises(OSError):inbox.accept(response([notice()]),[],1001)
    assert len(inbox.rows)==1


def test_corrupt_inbox_can_be_recovered_by_redelivery(tmp_path):
    (tmp_path/'cloud-notices.json').write_text('{broken')
    inbox=NoticeInbox(tmp_path);row=notice()
    assert inbox.acknowledgments()==[]
    inbox.accept(response([row]),[],1000)
    assert NoticeInbox(tmp_path).pending(1001)['id']==row['id']
