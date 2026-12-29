"""Network-free checks. See live_discovery.py for end-to-end document downloads."""
from datetime import date
import gzip
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app import database, market, schema
from app.discovery import annual, check_sources
from app.discovery.find_filings import candidate
from app.discovery.issuer_pdf import annual_table
from app.importer import TEMPLATE

DIRECTORY = annual.DIRECTORY_DATA
FIXTURES = Path(__file__).parent / 'fixtures' / 'discovery'
INFY = DIRECTORY['INFY']
SELECTION = {k: INFY[k] for k in ('symbol', 'isin', 'bse')}
SYNC = '/api/issuers/sync'
XML = [(symbol, source) for symbol, issuer in DIRECTORY.items()
       for source in issuer['sources'] if 'download' in source]


def test_archive_discovery_rebuilds_a_reviewed_source_and_rejects_wrong_company():
    source = INFY['sources'][0]
    location, path = source['download'].split('/data/raw/')
    revision = location.split('/')[-1]
    row = dict(exchange='bse', filing_type='financial_results', consolidated='Consolidated',
               identifier=INFY['bse'], isin=INFY['isin'], period_end='Consolidated-Mar-Qtr-2026',
               filing_date=source['filing_date'], xbrl_url=source['source_url'],
               local_path='/data/raw/' + path, sha256=source['sha256'])
    assert candidate(row, revision) == (INFY, source)
    for changed in [dict(identifier='500325'), dict(period_end='31-Dec-2025'), dict(audited='Unaudited'),
                    dict(consolidated='Non-Consolidated'), dict(local_path='../file.xml')]:
        assert candidate(row | changed, revision) is None


def document(symbol, year):
    path = FIXTURES / f'{symbol}-{year}.xml.gz'
    if not path.exists():
        pytest.skip('Optional private exchange filing fixture is not bundled')
    return gzip.decompress(path.read_bytes())


@pytest.fixture
def downloads(monkeypatch):
    calls = []

    def read(source):
        year = source['year']
        calls.append(year)
        return document('INFY', year)

    monkeypatch.setattr(annual, 'retrieve', read)
    return calls


@pytest.fixture
def archived_infy():
    # Skip before entering the API's worker thread, where pytest's skip exception
    # cannot be handled as a normal provider error.
    if any(not (FIXTURES / f'INFY-{year}.xml.gz').exists() for year in range(2022, 2027)):
        pytest.skip('Optional private Infosys filing fixtures are not bundled')


@pytest.mark.parametrize('symbol,source', XML, ids=[f"{k}-{s['year']}" for k, s in XML])
def test_archived_exchange_statements(symbol, source, monkeypatch):
    issuer = DIRECTORY[symbol]
    year = source['year']
    monkeypatch.setattr(annual, 'retrieve', lambda _: document(symbol, year))
    result = annual.extract(issuer, source, annual.read_document(source))
    assert (result['audit'], result['scope'], result['frequency']) == ('Audited', 'Consolidated', 'Annual')
    assert result['financial_year'] == year
    values = result['values']
    assert values['market_capitalization'] is None
    if issuer['sector'] == 'Banking':
        assert values['revenue'] is None
        assert values['shareholders_equity'] > 0
    if year == 2026 and symbol in ('INFY', 'TCS', 'ITC', 'ICICIBANK'):
        expected = {'INFY': (178650, 29440), 'TCS': (267021, 49210),
                    'ITC': (89913.33, 20689.47), 'ICICIBANK': (None, 54207.7)}
        assert (values['revenue'], values['net_profit']) == expected[symbol]


@pytest.mark.parametrize('old,new', [
    (b'>Audited<', b'>Unaudited<'), (b'>Consolidated<', b'>Standalone<'),
    (b'>INE009A01021<', b'>INE467B01029<'), (b'>500209<', b'>532540<'),
    (b'2025-04-01', b'2026-01-01')
])
def test_reject_other_scopes_and_identities(old, new):
    xml = document('INFY', 2026)
    assert old in xml
    with pytest.raises(ValueError):
        annual.extract(INFY, INFY['sources'][0], xml.replace(old, new))


def test_legacy_requires_full_year_metadata():
    xml = document('INFY', 2022)
    assert b'2021-04-01' in xml
    with pytest.raises(ValueError):
        annual.extract(INFY, INFY['sources'][-1], xml.replace(b'2021-04-01', b'2022-01-01'))


def test_index_refuses_ambiguous_dates_and_caps_results():
    source = INFY['sources'][0]
    with pytest.raises(ValueError):
        annual.index({'sources': [source, source]})
    with pytest.raises(ValueError):
        annual.index({'sources': [dict(source, filing_date='2025-04-30')]})
    six = INFY['sources'] + [dict(source, year=2021, filing_date='2021-04-20')]
    assert list(annual.index({'sources': six})) == [2026, 2025, 2024, 2023, 2022]


def test_retrieval_guards(monkeypatch):
    source = INFY['sources'][0]
    for url in ('https://example.org/a', 'http://raw.githubusercontent.com/a',
                'https://raw.githubusercontent.com@example.com/a'):
        with pytest.raises(ValueError):
            check_sources.retrieve(dict(source, download=url))
    monkeypatch.setattr(annual, 'retrieve', lambda _: b'changed document')
    with pytest.raises(ValueError):
        annual.read_document(source)


def test_owner_only(client):
    assert client.get('/api/issuers').status_code == 401
    assert client.get('/api/companies/1/fundamentals').status_code == 401
    assert client.post(SYNC, json=SELECTION).status_code == 401


def test_search_and_invalid_input(signed_in, downloads):
    for key in ['Infosys', 'infy', '500209', ' INE009A01021 ']:
        first = signed_in.get('/api/issuers', params={'q': key}).json()[0]
        assert first['symbol'] == 'INFY' and 'sources' not in first
    assert signed_in.get('/api/issuers?q=unknownxxx').json() == []
    for changes in [dict(symbol='INVALID'), dict(isin='INE467B01029'), dict(bse='000000'),
                    dict(source_url='https://example.com')]:
        assert signed_in.post(SYNC, json=SELECTION | changes).status_code == 422
    assert signed_in.post(SYNC, json=SELECTION, headers={'Origin': 'https://example.org'}).status_code == 403
    assert downloads == []


def test_persistence_repeat_and_delete(signed_in, downloads, archived_infy):
    cid = signed_in.post(SYNC, json=SELECTION).json()['company_id']
    company = f'/api/companies/{cid}'
    history = signed_in.get(company).json()['history']
    assert len(history) == 5
    assert history[0]['shareholders_equity'] is None and history[0]['source']['legacy']
    assert history[1]['return_on_equity'] is None
    last = history[-1]
    assert last['borrowings'] == 0 and last['total_debt'] is None
    assert last['source']['archive_url'] == INFY['sources'][0]['download']
    assert last['source']['period_start'] == '2025-04-01'
    assert last['source']['retrieved_at'] and 'snapshot' not in last['source']
    assert signed_in.post(SYNC, json=SELECTION).status_code == 409
    again = signed_in.post(SYNC, json=dict(SELECTION, company_id=cid)).json()
    assert all(row['status'] == 'unchanged' for row in again['results'])
    assert downloads == [2026, 2025, 2024, 2023, 2022]
    assert signed_in.get(company+'/fundamentals').json()['link'] == again
    assert signed_in.get(company+'/research.pdf').content.startswith(b'%PDF')
    with database.engine().connect() as db:
        imports = db.execute(select(schema.filing_imports.c.snapshot).filter_by(company_id=cid)).scalars().all()
        assert len(imports) == 5 and all(json.loads(i)['listing']['isin'] == SELECTION['isin'] for i in imports)
    assert signed_in.request('DELETE', company, json={'confirm_symbol': 'INFY'}).status_code == 200
    with database.engine().connect() as db:
        assert db.execute(select(schema.issuer_links).filter_by(company_id=cid)).first() is None


def test_partial_failures_retry_only_missing(signed_in, downloads, archived_infy, monkeypatch):
    original = annual.retrieve

    def unavailable(source):
        if source['year'] == 2025:
            raise TimeoutError('private diagnostic')
        return original(source)

    monkeypatch.setattr(annual, 'retrieve', unavailable)
    first = signed_in.post(SYNC, json=SELECTION).json()
    assert first['results'][1]['status'] == 'error'
    assert 'private diagnostic' not in str(first)
    cid = first['company_id']
    rows = signed_in.get(f'/api/companies/{cid}').json()['history']
    assert len(rows) == 4 and rows[-1]['revenue_growth'] is None
    downloads.clear()
    monkeypatch.setattr(annual, 'retrieve', original)
    result = signed_in.post(SYNC, json=dict(SELECTION, company_id=cid)).json()
    assert result['results'][1]['status'] == 'imported' and downloads == [2025]


def test_preserves_existing_csv_and_price_identity(signed_in, downloads, archived_infy):
    cid = signed_in.post('/api/companies', json={k: INFY[k] for k in ('name', 'symbol', 'sector')}).json()['id']
    company = f'/api/companies/{cid}'
    csv = TEMPLATE + '2026,123,45,,,,\n'
    assert signed_in.post(company+'/import', files={'file': ('x.csv', csv)}).status_code == 200
    result = signed_in.post(SYNC, json=dict(SELECTION, company_id=cid)).json()
    assert result['results'][0]['status'] == 'preserved' and 2026 not in downloads
    latest = signed_in.get(company).json()['history'][-1]
    assert latest['revenue'] == 123 and 'source' not in latest
    with pytest.raises(HTTPException) as err:
        market.save(cid, 'INFY', dict(exchange='NSE', instrument='NSE_1', isin='INE467B01029'),
                    date(2024, 1, 1), date(2024, 1, 2), [])
    assert err.value.status_code == 409


def test_market_history_prevents_incorrect_link(signed_in, downloads):
    cid = signed_in.post('/api/companies', json={k: INFY[k] for k in ('name', 'symbol', 'sector')}).json()['id']
    market.save(cid, 'INFY', dict(exchange='NSE', instrument='NSE_1', isin='INE467B01029',
                symbol='TCS', trading_symbol='TCS-EQ'), date(2024, 1, 1), date(2024, 1, 2), [])
    assert signed_in.post(SYNC, json=dict(SELECTION, company_id=cid)).status_code == 409
    assert downloads == []


def test_shared_report_comparatives_units_and_missing_debt(monkeypatch):
    # Reduced test layout with both annual values and intentionally different quarter numbers.
    pages = [['Billionbrains Consolidated Year 2026 2025 INR millions (Audited) (Audited)',
              'Revenue from operations 20 10 46,445.79 39,017.23',
              'Shareholders of the Company 5 9 20,830.00 18,243.73'],
             ['Total equity 96,513.55 48,554.45',
              'i. Debt securities - 1,319.79', 'ii. Borrowings (other) 145.49 788.65',
              'iii. Lease liabilities 412.34 85.55', 'i. Debt securities 1,313.92 603.97',
              'ii. Borrowings (other) 780.70 2,731.23', 'iii. Lease liabilities 269.80 132.21'],
             ['Net cash used in operating activities (206.03) (9,621.60)']]
    issuer = DIRECTORY['GROWW']
    calls = []
    monkeypatch.setattr(annual, 'read_document', lambda row: calls.append(row['year']) or pages)
    parsed, errors = annual.collect(issuer, annual.index(issuer))
    assert calls == [2026] and not errors
    current, previous = (parsed[y]['values'] for y in (2026, 2025))
    assert current['revenue'] == 4644.579 and current['operating_cash_flow'] == -20.603
    assert current['borrowings'] == 92.619 and current['lease_liabilities'] == 68.214
    assert current['total_debt'] is None and previous['total_debt'] == 544.364
    pages[0][0] = 'Billionbrains Consolidated year 2026 2025 INR millions (Audited) (Unaudited)'
    with pytest.raises(ValueError):
        annual_table(issuer, issuer['sources'][0], pages)
