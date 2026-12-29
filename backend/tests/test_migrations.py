import os
import sqlite3

import pytest
from sqlalchemy import inspect, select, text

from app import database, schema
from app.transfer import copy_sqlite


def legacy_database(path):
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE companies(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
              symbol TEXT NOT NULL UNIQUE COLLATE NOCASE, sector TEXT NOT NULL, is_demo INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE financials(company_id INTEGER NOT NULL REFERENCES companies(id),
              financial_year INTEGER NOT NULL, revenue REAL, net_profit REAL, total_debt REAL,
              shareholders_equity REAL, operating_cash_flow REAL, market_capitalization REAL,
              PRIMARY KEY(company_id, financial_year));
            CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO settings VALUES('demo_seeded','1');
            INSERT INTO companies VALUES(42,'Legacy Example','LEGACY','Test',0);
            INSERT INTO financials VALUES(42,2024,100,10,5,50,12,200);
        """)


def test_upgrade_existing_sqlite(configured, tmp_path, monkeypatch):
    path = tmp_path / 'legacy.sqlite3'
    legacy_database(path)
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('EQUITYLAB_DB', str(path))
    database.initialize()
    with database.engine().connect() as db:
        assert db.execute(select(schema.companies.c.name)).scalar_one() == 'Legacy Example'
        assert db.execute(select(schema.financials.c.revenue)).scalar_one() == 100


def test_upgrade_revision_0001_preserves_financials(configured, tmp_path, monkeypatch):
    path = tmp_path / 'revision0001.sqlite3'
    legacy_database(path)
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY);
            INSERT INTO alembic_version VALUES ('0001');
        """)
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('EQUITYLAB_DB', str(path))
    database.initialize()
    engine = database.engine()
    assert {'filing_imports', 'filing_sources', 'filing_previews'} <= set(inspect(engine).get_table_names())
    assert {'borrowings', 'debt_securities', 'lease_liabilities'} <= {
        c['name'] for c in inspect(engine).get_columns('financials')}
    with engine.connect() as db:
        assert db.execute(text('SELECT version_num FROM alembic_version')).scalar_one() == '0005'
        assert db.execute(select(schema.companies.c.currency)).scalar_one() == 'INR'
        assert db.execute(select(schema.companies.c.exchange)).scalar_one() == 'IN'
        assert db.execute(select(schema.financials.c.total_assets)).scalar_one() is None
        assert 'issuer_links' in inspect(engine).get_table_names()
        assert {'market_syncs', 'market_prices'} <= set(inspect(engine).get_table_names())
        assert db.execute(select(schema.financials.c.revenue)).scalar_one() == 100
        assert db.execute(select(schema.financials.c.lease_liabilities)).scalar_one() is None


@pytest.mark.skipif(not os.getenv('TEST_DATABASE_URL'), reason='PostgreSQL target required')
def test_copy_legacy_to_postgres(configured, tmp_path):
    path = tmp_path / 'legacy.sqlite3'
    legacy_database(path)
    copy_sqlite(path, apply=False)
    copy_sqlite(path, apply=True)
    with database.engine().connect() as db:
        assert db.execute(select(schema.companies.c.symbol)).scalar_one() == 'LEGACY'
        assert db.execute(select(schema.financials.c.revenue)).scalar_one() == 100
    with pytest.raises(SystemExit, match='already contains'):
        copy_sqlite(path, apply=True)
