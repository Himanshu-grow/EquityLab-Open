from sqlalchemy import func, select

from app import database, schema
from test_filing_ingestion import create_company, preview


def test_delete_requires_auth_and_exact_symbol(client):
    assert client.request('DELETE', '/api/companies/1', json={'confirm_symbol': 'TEST'}).status_code == 401


def test_delete_cleans_financials_and_filing_history(signed_in):
    cid = create_company(signed_in)
    result = preview(signed_in, cid)
    assert result.status_code == 200
    token = result.json()['token']
    assert signed_in.post(f'/api/companies/{cid}/filings/confirm',
        json={'token': token, 'confirm': True}).status_code == 200
    assert preview(signed_in, cid).status_code == 200
    assert signed_in.request('DELETE', f'/api/companies/{cid}',
        json={'confirm_symbol': 'WRONG'}).status_code == 422
    assert signed_in.get(f'/api/companies/{cid}').status_code == 200
    assert signed_in.request('DELETE', f'/api/companies/{cid}',
        json={'confirm_symbol': 'TEST'}).status_code == 200
    assert signed_in.get(f'/api/companies/{cid}').status_code == 404
    with database.engine().connect() as db:
        for table in (schema.financials, schema.filing_imports, schema.filing_sources, schema.filing_previews):
            assert db.execute(select(func.count()).select_from(table)
                              .where(table.c.company_id == cid)).scalar_one() == 0


def test_delete_missing_company(signed_in):
    assert signed_in.request('DELETE', '/api/companies/999999',
        json={'confirm_symbol': 'TEST'}).status_code == 404
