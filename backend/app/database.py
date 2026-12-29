from functools import lru_cache
import os

from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.engine import make_url

from . import schema
from .config import get_settings

FIELDS = ('revenue', 'net_profit', 'total_debt', 'shareholders_equity',
          'operating_cash_flow', 'market_capitalization')


@lru_cache
def engine_for(url, production=False):
    parsed = make_url(url)
    if parsed.drivername in ('postgres', 'postgresql'):
        parsed = parsed.set(drivername='postgresql+psycopg')
    if parsed.get_backend_name() not in ('sqlite', 'postgresql'):
        raise RuntimeError('Only SQLite and PostgreSQL are supported.')
    args = {}
    if parsed.get_backend_name() == 'sqlite':
        args['check_same_thread'] = False
    elif production:
        args.update(sslmode='verify-full', sslrootcert=os.getenv('PGSSLROOTCERT', 'system'))
    return create_engine(parsed, connect_args=args, pool_pre_ping=True, hide_parameters=True)


def engine():
    settings = get_settings()
    return engine_for(settings.database_url, settings.production)


def initialize():
    from alembic import command
    from alembic.config import Config
    from .config import BACKEND
    cfg = Config(str(BACKEND / 'alembic.ini'))
    cfg.set_main_option('script_location', str(BACKEND / 'migrations'))
    with engine().begin() as connection:
        if connection.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(781234901)'))
        cfg.attributes['connection'] = connection
        command.upgrade(cfg, 'head')
    if get_settings().seed_demo:
        seed_demo()


def seed_demo():
    # Fictional companies and values in INR crore.
    demos = [
        ('Aster Vale Industries', 'ASTERVALE', 'Industrials', [
            (2021, 5400, 620, 1450, 4100, 790, 11200),
            (2022, 6250, 735, 1530, 4680, 880, 12900),
            (2023, 7130, 842, 1610, 5240, 1010, 14700),
            (2024, 7980, 1015, 1580, 5860, 1190, 17300),
            (2025, 9120, 1215, 1510, 6610, 1380, 20400)]),
        ('Meridian Circuit Systems', 'MERICIRCUIT', 'Technology', [
            (2021, 3700, 510, 620, 3200, 610, 9500),
            (2022, 4150, 580, 650, 3640, 680, 10800),
            (2023, 4920, 710, 680, 4160, 820, 13200),
            (2024, 5680, 805, 710, 4730, 920, 14900),
            (2025, 6440, 960, 740, 5390, 1080, 17600)])]
    with engine().begin() as db:
        if db.execute(select(schema.settings_table.c.key).where(schema.settings_table.c.key == 'demo_seeded')).first():
            return
        for name, symbol, sector, rows in demos:
            if db.execute(select(schema.companies.c.id).where(schema.companies.c.symbol == symbol)).first():
                continue
            cid = db.execute(insert(schema.companies).values(
                name=name, symbol=symbol, sector=sector, is_demo=1)).inserted_primary_key[0]
            db.execute(insert(schema.financials), [
                dict(company_id=cid, financial_year=r[0], **dict(zip(FIELDS, r[1:]))) for r in rows])
        db.execute(insert(schema.settings_table).values(key='demo_seeded', value='1'))
