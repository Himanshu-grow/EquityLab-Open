import sqlite3
from pathlib import Path

from sqlalchemy import insert, select

from . import database, schema


def copy_sqlite(source, apply=False):
    path = Path(source).resolve()
    if not path.is_file():
        raise SystemExit('Source SQLite file does not exist.')
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as src:
        src.row_factory = sqlite3.Row
        companies = [dict(r) for r in src.execute('SELECT * FROM companies')]
        financials = [dict(r) for r in src.execute('SELECT * FROM financials')]
    if database.engine().dialect.name != 'postgresql':
        raise SystemExit('Target must be PostgreSQL. Set DATABASE_URL to the target.')
    if not apply:
        print(f'Dry run  {len(companies)} companies and {len(financials)} annual records. Use --apply to copy.')
        return
    # Initialize schema without inserting demo data into the target.
    import os
    os.environ['ENABLE_DEMO_DATA'] = 'false'
    database.initialize()
    with database.engine().begin() as db:
        if db.execute(select(schema.companies.c.id).limit(1)).first():
            raise SystemExit('Target already contains companies. Use a fresh empty database.')
        ids = {}
        for row in companies:
            old_id = row.pop('id')
            ids[old_id] = db.execute(insert(schema.companies).values(**row)).inserted_primary_key[0]
        for row in financials:
            row['company_id'] = ids[row['company_id']]
            db.execute(insert(schema.financials).values(**row))
    print(f'Copied {len(companies)} companies and {len(financials)} annual records.')
