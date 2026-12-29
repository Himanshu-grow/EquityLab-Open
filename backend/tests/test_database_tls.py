from unittest.mock import patch

from app.database import engine_for


def test_production_postgres_verifies_certificate_and_hostname(monkeypatch):
    monkeypatch.setenv('PGSSLROOTCERT', '/etc/ssl/certs/ca-certificates.crt')
    engine_for.cache_clear()
    try:
        with patch('app.database.create_engine') as create_engine:
            engine_for('postgresql://owner:secret@example.com/db', production=True)
            assert create_engine.call_args.kwargs['connect_args'] == {
                'sslmode': 'verify-full',
                'sslrootcert': '/etc/ssl/certs/ca-certificates.crt',
            }
    finally:
        engine_for.cache_clear()


def test_production_postgres_defaults_to_system_roots(monkeypatch):
    monkeypatch.delenv('PGSSLROOTCERT', raising=False)
    engine_for.cache_clear()
    try:
        with patch('app.database.create_engine') as create_engine:
            engine_for('postgresql://owner:secret@example.com/db', production=True)
            assert create_engine.call_args.kwargs['connect_args']['sslrootcert'] == 'system'
    finally:
        engine_for.cache_clear()
