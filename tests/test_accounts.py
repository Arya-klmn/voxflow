from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from app.auth import COOKIE, token_digest
from app.database import SessionLocal
from app.models import Account, LoginSession
from sqlalchemy import select

PASSWORD='a-long-test-password!'

def create(c, email='second@example.com', **kw):
    return c.post('/api/auth/register',json={'email':email,'password':PASSWORD,**kw})

def test_guest_and_session_revocation(client):
    guest=TestClient(client.app)
    for path in ['/api/transcriptions','/api/vocabulary','/api/stats','/api/metrics','/api/capabilities']:
        assert guest.get(path).status_code==401
    assert guest.post('/api/translate',json={'text':'hello','source':'en','target':'te'}).status_code==401
    with pytest.raises(WebSocketDisconnect):
        with guest.websocket_connect('/ws/transcribe'): pass
    assert guest.get('/healthz').status_code==200
    assert guest.get('/login.html').status_code==200
    assert create(guest).status_code==201
    token=guest.cookies.get(COOKIE)
    assert guest.get('/api/auth/me').json()['email']=='second@example.com'
    assert guest.post('/api/auth/logout').status_code==200
    guest.cookies.set(COOKIE,token)
    assert guest.get('/api/auth/me').status_code==401
    assert guest.post('/api/auth/login',json={'email':'second@example.com','password':'wrong'}).status_code==401
    assert guest.post('/api/auth/login',json={'email':'second@example.com','password':PASSWORD}).status_code==200


def test_isolation(client):
    row=client.post('/api/transcriptions',json={'text':'private original','language':'en'}).json(); tid=row['id']
    assert client.put(f'/api/transcriptions/{tid}',json={'text':'private edit'}).status_code==200
    vid=client.get(f'/api/transcriptions/{tid}/versions').json()[0]['id']
    vocab=client.post('/api/vocabulary',json={'term':'Arya'}).json()
    other=TestClient(client.app)
    assert create(other).status_code==201
    assert other.get('/api/transcriptions').json()['total']==0
    assert other.get('/api/stats').json()['total']==0
    assert other.get('/api/vocabulary').json()==[]
    for method,path,kwargs in [('get',f'/api/transcriptions/{tid}',{}),('put',f'/api/transcriptions/{tid}',{'json':{'text':'bad'}}),('delete',f'/api/transcriptions/{tid}',{}),('get',f'/api/transcriptions/{tid}/versions',{}),('post',f'/api/transcriptions/{tid}/versions/{vid}/restore',{}),('delete',f'/api/vocabulary/{vocab["id"]}',{})]:
        assert getattr(other,method)(path,**kwargs).status_code==404
    assert other.post('/api/vocabulary',json={'term':'Arya'}).status_code==201
    assert client.get(f'/api/transcriptions/{tid}').json()['text']=='private edit'


def test_public_invite_and_secure_cookie(client,monkeypatch):
    monkeypatch.setenv('VOXFLOW_PUBLIC','true')
    monkeypatch.delenv('VOXFLOW_OPEN_SIGNUP', raising=False)
    monkeypatch.delenv('VOXFLOW_INVITE_CODE', raising=False)
    public=TestClient(client.app,base_url='https://example.test')
    assert public.get('/api/auth/options').json()=={'registration_open':False,'invite_required':True}
    assert create(public).status_code==403
    monkeypatch.setenv('VOXFLOW_INVITE_CODE','private-invite-code')
    assert create(public,invite_code='wrong').status_code==403
    result=create(public,invite_code='private-invite-code')
    assert result.status_code==201
    assert 'HttpOnly' in result.headers['set-cookie'] and 'Secure' in result.headers['set-cookie'] and 'SameSite=lax' in result.headers['set-cookie']
    assert public.get('/api/auth/me').status_code==200
    assert public.post('/api/auth/logout',headers={'origin':'https://evil.test'}).status_code==403
    assert public.post('/api/auth/logout',headers={'origin':'https://example.test'}).status_code==200


def test_password_and_expiry(client):
    guest=TestClient(client.app)
    assert guest.post('/api/auth/register',json={'email':'short@example.com','password':'short'}).status_code==422
    assert create(guest).status_code==201
    with SessionLocal() as db:
        user=db.scalar(select(Account).where(Account.email=='second@example.com'))
        assert user.password_hash!=PASSWORD and '$' in user.password_hash
        session=db.get(LoginSession,token_digest(guest.cookies.get(COOKIE)))
        session.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1); db.commit()
    assert guest.get('/api/auth/me').status_code==401


def test_login_throttle(client):
    guest=TestClient(client.app)
    for _ in range(8): assert guest.post('/api/auth/login',json={'email':'unknown@example.com','password':'wrong'}).status_code==401
    assert guest.post('/api/auth/login',json={'email':'unknown@example.com','password':'wrong'}).status_code==429


def test_password_change_revokes_all_sessions(client):
    other=TestClient(client.app)
    assert other.post('/api/auth/login',json={'email':'test@example.com','password':'testing-password-123'}).status_code==200
    assert client.post('/api/auth/change-password',json={'current_password':'wrong','new_password':'a-new-password-123'}).status_code==401
    assert client.post('/api/auth/change-password',json={'current_password':'testing-password-123','new_password':'a-new-password-123'}).status_code==200
    assert other.get('/api/auth/me').status_code==401
    assert client.get('/api/auth/me').status_code==401
    assert client.post('/api/auth/login',json={'email':'test@example.com','password':'testing-password-123'}).status_code==401
    assert client.post('/api/auth/login',json={'email':'test@example.com','password':'a-new-password-123'}).status_code==200


def test_logout_all_and_websocket_origin(client):
    other=TestClient(client.app)
    assert other.post('/api/auth/login',json={'email':'test@example.com','password':'testing-password-123'}).status_code==200
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/ws/transcribe',headers={'origin':'https://evil.test'}): pass
    assert client.post('/api/auth/logout-all',headers={'origin':'https://evil.test'}).status_code==403
    assert client.post('/api/auth/logout-all').status_code==200
    assert other.get('/api/auth/me').status_code==401


def test_public_open_signup_does_not_require_invite_or_bypass_auth(client, monkeypatch):
    monkeypatch.setenv('VOXFLOW_PUBLIC', 'true')
    monkeypatch.setenv('VOXFLOW_OPEN_SIGNUP', 'true')
    monkeypatch.setenv('VOXFLOW_INVITE_CODE', 'former-invite-code')
    first = TestClient(client.app, base_url='https://example.test')
    second = TestClient(client.app, base_url='https://example.test')
    assert first.get('/api/auth/options').json() == {'registration_open': True, 'invite_required': False}
    assert first.get('/api/transcriptions').status_code == 401
    registration = create(first)
    assert registration.status_code == 201
    assert 'Secure' in registration.headers['set-cookie']
    r = first.post('/api/transcriptions', json={'text': 'Only mine', 'language': 'en'})
    assert r.status_code == 201
    monkeypatch.delenv('VOXFLOW_INVITE_CODE')
    assert create(second, email='third@example.com').status_code == 201
    assert second.get('/api/transcriptions').json()['total'] == 0
    assert second.get(f"/api/transcriptions/{r.json()['id']}").status_code == 404
