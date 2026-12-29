import time

from sqlalchemy import update

from app import auth, database, schema
from conftest import PASSWORD


def test_private_routes_and_csrf(client):
    assert client.get('/api/companies').status_code == 401
    assert client.get('/api/template').status_code == 401
    assert client.get('/healthz').status_code == 200
    assert client.post('/api/auth/login', headers={'Origin': 'https://evil.example'},
                       json={'username': 'test-owner', 'password': PASSWORD}).status_code == 403
    assert client.post('/api/auth/login', headers={'X-EquityLab-Request': ''},
                       json={'username': 'test-owner', 'password': PASSWORD}).status_code == 403


def test_session_cookie_logout_and_expiry(signed_in):
    client = signed_in
    assert client.get('/api/auth/session').json()['username'] == 'test-owner'
    with database.engine().begin() as db:
        db.execute(update(schema.sessions).values(expires_at=int(time.time()) - 1))
    assert client.get('/api/companies').status_code == 401
    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/auth/session').status_code == 401


def test_login_throttles(client):
    for _ in range(auth.MAX_FAILURES):
        assert client.post('/api/auth/login', json={'username': 'test-owner', 'password': 'wrong'}).status_code == 401
    assert client.post('/api/auth/login', json={'username': 'test-owner', 'password': PASSWORD}).status_code == 429


def test_password_rotation_revokes_sessions(signed_in, monkeypatch):
    monkeypatch.setenv('AUTH_USERNAME', 'new-owner')
    assert signed_in.get('/api/companies').status_code == 401
