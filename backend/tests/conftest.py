import os
import uuid

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import database
from app.main import app

PASSWORD = 'test-only-password-123'


@pytest.fixture(scope='session')
def password_hash():
    return PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1).hash(PASSWORD)


@pytest.fixture
def configured(tmp_path, monkeypatch, password_hash):
    monkeypatch.setenv('APP_ENV', 'test')
    monkeypatch.setenv('AUTH_USERNAME', 'test-owner')
    monkeypatch.setenv('AUTH_PASSWORD_HASH', password_hash)
    monkeypatch.setenv('APP_ORIGIN', 'http://testserver')
    monkeypatch.setenv('ENABLE_DEMO_DATA', 'true')
    pg = os.getenv('TEST_DATABASE_URL')
    admin = None
    if pg:
        # CI uses a dedicated test database. Isolate each test in a new schema.
        from sqlalchemy.engine import make_url
        url = make_url(pg).set(drivername='postgresql+psycopg')
        admin = create_engine(url)
        name = 'test_' + uuid.uuid4().hex
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{name}"'))
        url = url.update_query_dict({'options': f'-csearch_path={name}'})
        monkeypatch.setenv('DATABASE_URL', url.render_as_string(hide_password=False))
    else:
        monkeypatch.delenv('DATABASE_URL', raising=False)
        monkeypatch.setenv('EQUITYLAB_DB', str(tmp_path / 'test.sqlite3'))
    yield
    database.engine_for.cache_clear()
    if admin:
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{name}" CASCADE'))
        admin.dispose()


@pytest.fixture
def client(configured):
    headers = {'Origin': 'http://testserver', 'X-EquityLab-Request': '1'}
    with TestClient(app, headers=headers) as client:
        yield client


@pytest.fixture
def signed_in(client):
    assert client.post('/api/auth/login', json={'username': 'test-owner', 'password': PASSWORD}).status_code == 200
    return client
