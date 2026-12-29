"""International listings, flexible annual statements and owner confirmation."""
from io import BytesIO
from zipfile import ZipFile

import pytest
from pypdf import PdfReader
from sqlalchemy import select, update

from app import database, schema
from app.importer import TEMPLATE
from app.sheets import parse_sheet, year

FILE = b'''Metric,FY 2025,FY 2024,Currency,Scale,Status,Company,Scope,Source evidence
Revenue,"1,200",100,USD,millions,Extracted,Example Corp,Consolidated,ignored
Operating profit,0,-2,USD,millions,Extracted,Example Corp,Consolidated,ignored
Borrowings or debt,200,,USD,millions,Needs review,Example Corp,Consolidated,long term debt 99999
Shareholders' equity,120,80,USD,millions,Extracted,Example Corp,Consolidated,ignored
Net profit,20,(2.5),USD,millions,Extracted,Example Corp,Consolidated,ignored
Cash and cash equivalents,12,,USD,millions,Extracted,Example Corp,Consolidated,ignored
Total assets,301,,USD,millions,Extracted,Example Corp,Consolidated,ignored
'''
PREVIEW, CONFIRM = '/api/statements/preview', '/api/statements/confirm'
COMPANY = dict(name='Example Corp', symbol='DEMO', exchange='NASDAQ', currency='USD', sector='Technology')


def preview(client, content=FILE, **data):
    return client.post(PREVIEW, data=data, files={'file': ('statement.csv', content)})


def create(client):
    draft = preview(client).json()
    result = client.post(CONFIRM, json=dict(token=draft['token'], years=[2025, 2024], confirm=True, company=COMPANY))
    assert result.status_code == 200, result.text
    return result.json()['company_id']


@pytest.mark.parametrize('text,expected', [
    ('FY2025', 2025), ('FY 2023-24', 2024), ('2024/2025', 2025), ('FY24', 2024),
    ('Mar 2024', 2024), ('2024-06-30', 2024), ('Q4 2024', None), ('TTM', None),
    ('2025E', None), ('2022/24', None)
])
def test_years(text, expected):
    assert year(text) == expected


def test_repeated_headers_multiple_tabs_and_dates(monkeypatch):
    from datetime import datetime
    from app import sheets
    data = [('Consolidated', [
        [None, 'Example Corp', None], [None, 'USD millions', 'Comparison years are unreviewed.'],
        [None, 'Income statement'], [None, 'Metric', 'FY 2025', 'FY 2024', 'Status'],
        [None, 'Revenue', 100, 21, 'Extracted'], [None, 'Balance sheet'],
        [None, 'Metric', 'FY 2025', 'FY 2024', 'Status'],
        [None, 'Shareholders’ equity', 90, None, 'Extracted'],
        [None, 'Borrowings or debt', 12, None, 'Needs review']]),
        ('Cash flow', [['Year', 'Operating cash flow'], [datetime(2025, 1, 26), -1]]),
        ('Quarterly', [['Year', 'Revenue'], [2025, 30]])]
    monkeypatch.setattr(sheets, 'read_tables', lambda *a: data)
    result = parse_sheet('book.xlsx', b'typed rows')
    assert result['company'] == 'Example Corp'
    assert result['rows'][0]['values'] == dict(revenue=100, shareholders_equity=90, operating_cash_flow=-1)
    assert result['rows'][1]['values'] == dict(revenue=21)
    assert any('unreviewed' in msg for msg in result['warnings'])
    assert result['rows'][0]['facts_used']['operating_cash_flow'] == 'Cash flow!B2'


def test_wide_metadata_status_and_signs():
    result = parse_sheet('copy.csv', FILE)
    assert (result['currency'], result['scale'], result['scope']) == ('USD', 'millions', 'Consolidated')
    latest, previous = result['rows']
    assert latest['values']['revenue'] == 1200 and latest['values']['operating_profit'] == 0
    assert previous['values']['net_profit'] == -2.5 and 'total_assets' not in previous['values']
    assert 'borrowings' not in latest['values'] and 'total_debt' not in latest['values']
    assert 'Needs review' in result['warnings'][0]


def test_quarter_header_ends_annual_block():
    data = b'Metric,FY2024,FY2025\nSales,10,20\nMetric,Q1 2025,Q2 2025\nProfit after tax,3,4\n'
    result = parse_sheet('example.csv', data, 'USD', 'millions')
    assert result['rows'][0]['values'] == {'revenue':20}
    assert any('interim' in warning for warning in result['warnings'])


@pytest.mark.parametrize('scale,value', [('units', .0001), ('thousands', .1), ('lakhs', 10),
                                         ('millions', 100), ('crores', 1000), ('billions', 100000)])
def test_scale_to_millions(scale, value):
    result = parse_sheet('file.tsv', b'Fiscal year\tSales\tNet income\n2024\t100\t0', 'EUR', scale)
    assert result['rows'][0]['values'] == dict(revenue=value, net_profit=0)


def test_legacy_template_and_unknown_units():
    result = parse_sheet('x.csv', (TEMPLATE+'2025,35,,1,2,3,4\n').encode())
    assert result['rows'][0]['values']['revenue'] == 35 and result['scale'] == 'crores'
    unknown = b'Particulars,FY 2024,Q3 2024\nCustom label,123,999\n'
    assert not parse_sheet('f.csv', unknown)['rows']
    mapped = parse_sheet('f.csv', unknown, 'INR', 'lakhs', {'Custom label': 'revenue'})
    assert mapped['rows'][0]['values']['revenue'] == 1.23


@pytest.mark.parametrize('changed', [
    FILE.replace(b'USD', b'CAD', 1), FILE.replace(b'millions', b'billions', 1),
    FILE.replace(b'Consolidated', b'Standalone', 1), FILE.replace(b'Example Corp', b'Elsewhere', 1),
    FILE + b'Revenue,2,3,USD,millions,Extracted,Example Corp,Consolidated,ignored\n'
])
def test_mixed_statements_rejected(changed):
    with pytest.raises(ValueError):
        parse_sheet('file.csv', changed)


def test_reject_unsafe_or_unreadable_files():
    buf = BytesIO()
    with ZipFile(buf, 'w') as z:
        z.writestr('xl/vbaProject.bin', b'blocked')
    for name, content in [('demo.xlsx', buf.getvalue()), ('bad.xlsx', b'not an xlsx'),
                          ('demo.xlsm', b'x'), ('demo.xls', b'bad'), ('large.csv', b'x'*5_000_001)]:
        with pytest.raises(ValueError):
            parse_sheet(name, content)


def test_auth_and_csrf(client):
    assert preview(client).status_code == 401
    assert client.get('/api/sec/issuers').status_code == 401
    assert client.post(CONFIRM, json={}).status_code == 401
    assert client.post(PREVIEW, headers={'Origin':'https://example.org'}).status_code == 403


def test_preview_selection_atomicity_and_pdf(signed_in):
    c = signed_in
    before = c.get('/api/companies').json()
    draft = preview(c).json()
    assert c.get('/api/companies').json() == before
    body = dict(token=draft['token'], years=[2024], confirm=False, company=COMPANY)
    assert c.post(CONFIRM, json=body).status_code == 422
    body['confirm'] = True
    assert c.post(CONFIRM, json=body | {'years':[2023]}).status_code == 422
    assert c.get('/api/companies').json() == before
    assert c.post(CONFIRM, json=body | {'values': {'revenue': 0}}).status_code == 422
    saved = c.post(CONFIRM, json=body).json()
    assert saved['imported'] == 1
    assert c.post(CONFIRM, json=body).status_code == 409
    url = '/api/companies/' + str(saved['company_id'])
    data = c.get(url).json()
    assert data['company']['symbol'] == 'DEMO@NASDAQ'
    assert data['history'][0]['source']['filename'] == 'statement.csv'
    assert data['history'][0]['source']['filing_date'] == ''
    assert data['history'][0]['net_profit'] == -2.5
    text = ' '.join(p.extract_text() for p in PdfReader(BytesIO(c.get(url+'/research.pdf').content)).pages)
    assert 'USD millions' in text and 'INR' not in text


def test_identity_concurrency_and_replace(signed_in):
    c = signed_in
    cid = create(c)
    assert c.post('/api/companies', json=COMPANY | {'exchange':'LSE'}).status_code == 201
    assert c.post('/api/companies', json=COMPANY | {'currency':'XXX'}).status_code == 422
    assert preview(c, FILE.replace(b'USD', b'EUR'), company_id=cid).status_code == 422
    data = preview(c, FILE.replace(b'1,200', b'1,500'), company_id=cid).json()
    assert data['rows'][0]['existing']['revenue'] == 1200
    body = dict(token=data['token'], years=[2025], confirm=True)
    assert c.post(CONFIRM, json=body).status_code == 409
    with database.engine().begin() as db:
        db.execute(update(schema.financials).filter_by(company_id=cid, financial_year=2025).values(revenue=2000))
    body['replace'] = True
    assert c.post(CONFIRM, json=body).status_code == 409
    body['token'] = preview(c, company_id=cid).json()['token']
    assert c.post(CONFIRM, json=body).status_code == 200
    with database.engine().connect() as db:
        assert db.execute(select(schema.filing_imports.c.replaces_id).filter_by(company_id=cid)
                          .order_by(schema.filing_imports.c.id.desc())).first()[0] is not None
    assert c.request('DELETE', f'/api/companies/{cid}', json={'confirm_symbol': 'DEMO@NASDAQ'}).status_code == 200
