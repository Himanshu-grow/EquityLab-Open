"""Synthetic XBRL instances exercise extraction against published FY25 reference figures.

These are deliberately constructed test instances, not original exchange filings.
"""
from datetime import datetime, timezone
from decimal import Decimal
from xml.sax.saxutils import escape

import pytest
from sqlalchemy import select

from app import database, filing_service, schema
from app.importer import TEMPLATE
from app.providers import PROVIDERS

NSE = 'https://www.sebi.gov.in/xbrl/2023-05-31/in-capmkt'
BSE = 'http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin'


def instance(facts=None, namespace=NSE, symbol='TEST', scope='Consolidated',
             start='2024-04-01', end='2025-03-31', unit='INR'):
    facts = facts if facts is not None else [
        ('RevenueFromOperations', 'duration', '1000000000'),
        ('ProfitOrLossAttributableToOwnersOfParent', 'duration', '100000000'),
        ('EquityAttributableToOwnersOfParent', 'instant', '500000000'),
        ('BorrowingsCurrent', 'instant', '20000000'),
        ('BorrowingsNoncurrent', 'instant', '30000000'),
        ('DebtSecuritiesCurrent', 'instant', '10000000'),
        ('DebtSecuritiesNoncurrent', 'instant', '20000000'),
        ('LeaseLiabilitiesCurrent', 'instant', '1000000'),
        ('LeaseLiabilitiesNoncurrent', 'instant', '2000000'),
        ('CashFlowsFromUsedInOperatingActivities', 'duration', '-12000000'),
    ]
    lines = ''.join(f'<f:{tag} contextRef="{ctx}" unitRef="money" decimals="-3">{value}</f:{tag}>'
                    for tag, ctx, value in facts)
    return f'''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
      xmlns:iso4217="http://www.xbrl.org/2003/iso4217" xmlns:f="{namespace}">
      <xbrli:context id="duration"><xbrli:entity><xbrli:identifier
        scheme="https://www.sebi.gov.in/in-capmkt/NSESymbol">{symbol}</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate></xbrli:period>
      </xbrli:context>
      <xbrli:context id="instant"><xbrli:entity><xbrli:identifier
        scheme="https://www.sebi.gov.in/in-capmkt/NSESymbol">{symbol}</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:instant>{end}</xbrli:instant></xbrli:period></xbrli:context>
      <xbrli:unit id="money"><xbrli:measure>iso4217:{unit}</xbrli:measure></xbrli:unit>
      <f:NatureOfReportStandaloneConsolidated contextRef="duration">{scope}</f:NatureOfReportStandaloneConsolidated>
      {lines}</xbrli:xbrl>'''.encode()


@pytest.mark.parametrize('provider,namespace', [('NSE', NSE), ('BSE', BSE)])
def test_extract_normalized_annual_facts(provider, namespace):
    result = PROVIDERS[provider].parse(instance(namespace=namespace), '2025-03-31', 'TEST')
    assert result['period_start'] == '2024-04-01'
    assert result['values'] == dict(revenue=100, net_profit=10, total_debt=8, borrowings=5,
        debt_securities=3, lease_liabilities=.3, shareholders_equity=50,
        operating_cash_flow=-1.2, market_capitalization=None)


@pytest.mark.parametrize('content,end,symbol,error', [
    (instance(scope='Standalone'), '2025-03-31', 'TEST', 'Standalone'),
    (instance(start='2025-01-01'), '2025-03-31', 'TEST', '12-month'),
    (instance(), '2025-03-31', 'OTHER', 'symbol'),
    (instance(unit='USD'), '2025-03-31', 'TEST', 'INR'),
    (instance(namespace='https://evil.example/in-capmkt'), '2025-03-31', 'TEST', 'consolidated'),
    (instance([('RevenueFromOperations', 'duration', '100'), ('RevenueFromOperations', 'duration', '200')]),
     '2025-03-31', 'TEST', 'duplicate'),
    (b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>',
     '2025-03-31', 'TEST', 'unsafe'),
    (b'<broken', '2025-03-31', 'TEST', 'unsafe'),
])
def test_reject_unsafe_or_ambiguous(content, end, symbol, error):
    with pytest.raises(ValueError, match=error):
        PROVIDERS['NSE'].parse(content, end, symbol)


def test_missing_components_are_not_zero_and_identical_duplicates_are_safe():
    facts = [('RevenueFromOperations', 'duration', '10000000'),
             ('RevenueFromOperations', 'duration', '10000000'),
             ('BorrowingsCurrent', 'instant', '20000000')]
    result = PROVIDERS['NSE'].parse(instance(facts), '2025-03-31', 'TEST')
    assert result['values']['revenue'] == 1
    assert result['values']['borrowings'] is None
    assert result['values']['net_profit'] is None
    assert result['values']['total_debt'] is None
    assert any('Incomplete' in w for w in result['warnings'])


def test_inline_scale_sign_and_transform():
    from xml.etree.ElementTree import Element
    element = Element('fact', {'scale': '6', 'sign': '-', 'format': 'ixt:num-dot-decimal'})
    assert PROVIDERS['NSE'].number(element, '1,234.50') == Decimal('-123.45')
    with pytest.raises(ValueError):
        PROVIDERS['NSE'].number(Element('fact', {'scale': '99'}), '1')


def test_inline_document():
    xml = instance().decode()
    xml = xml.replace('<xbrli:xbrl ', '<html xmlns="http://www.w3.org/1999/xhtml" '
                      'xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" ')
    xml = xml.replace('</xbrli:xbrl>', '</html>')
    import re
    xml = re.sub(r'<f:(\w+)([^>]*)>([^<]*)</f:\1>',
                 lambda m: f'<ix:nonFraction name="f:{m[1]}"{m[2]}>{m[3]}</ix:nonFraction>'
                 if 'unitRef' in m[2] else f'<f:{m[1]}{m[2]}>{m[3]}</f:{m[1]}>', xml)
    assert PROVIDERS['NSE'].parse(xml.encode(), '2025-03-31', 'TEST')['values']['revenue'] == 100


@pytest.mark.parametrize('symbol,amounts,expected', [
    # Groww FY25 annual report consolidated values are INR million, converted here to INR.
    ('GROWW', {'RevenueFromOperations': ('duration', '39017.23'),
               'ProfitOrLossAttributableToOwnersOfParent': ('duration', '18243.73'),
               'EquityAttributableToOwnersOfParent': ('instant', '48554.45'),
               'BorrowingsCurrent': ('instant', '2731.23'), 'BorrowingsNoncurrent': ('instant', '788.65'),
               'DebtSecuritiesCurrent': ('instant', '603.97'), 'DebtSecuritiesNoncurrent': ('instant', '1319.79'),
               'LeaseLiabilitiesCurrent': ('instant', '132.21'), 'LeaseLiabilitiesNoncurrent': ('instant', '85.55'),
               'CashFlowsFromUsedInOperatingActivities': ('duration', '-230.50')},
     {'revenue': 3901.723, 'net_profit': 1824.373, 'shareholders_equity': 4855.445,
      'borrowings': 351.988, 'debt_securities': 192.376, 'total_debt': 544.364,
      'lease_liabilities': 21.776, 'operating_cash_flow': -23.05}),
    # Infosys FY25 consolidated report is INR crore. Unreported debt stays absent.
    ('INFY', {'RevenueFromOperations': ('duration', '162990'),
              'ProfitOrLossAttributableToOwnersOfParent': ('duration', '26713'),
              'EquityAttributableToOwnersOfParent': ('instant', '95818'),
              'LeaseLiabilitiesCurrent': ('instant', '2455'), 'LeaseLiabilitiesNoncurrent': ('instant', '5772'),
              'CashFlowsFromUsedInOperatingActivities': ('duration', '35694')},
     {'revenue': 162990, 'net_profit': 26713, 'shareholders_equity': 95818,
      'lease_liabilities': 8227, 'operating_cash_flow': 35694, 'borrowings': None, 'total_debt': None}),
])
def test_audited_reference_values(symbol, amounts, expected):
    from decimal import Decimal
    # Source units differ. The synthetic instance uses base INR as required by XBRL.
    multiplier = Decimal('1000000') if symbol == 'GROWW' else Decimal('10000000')
    facts = [(tag, context, str(Decimal(value) * multiplier)) for tag, (context, value) in amounts.items()]
    values = PROVIDERS['NSE'].parse(instance(facts, symbol=symbol), '2025-03-31', symbol)['values']
    for key, value in expected.items():
        assert values[key] == (pytest.approx(value) if value is not None else None)


def create_company(client):
    return client.post('/api/companies', json={'name': 'Test', 'symbol': 'TEST', 'sector': 'Test'}).json()['id']


def preview(client, cid, content=None):
    return client.post(f'/api/companies/{cid}/filings/preview', data={
        'provider': 'NSE', 'source_url': 'https://nsearchives.nseindia.com/corporate/xbrl/test.xml',
        'filing_date': '2025-05-01', 'period_end': '2025-03-31'},
        files={'file': ('test.xml', content or instance(), 'application/xml')})


def test_review_confirmation_revision_and_provenance(signed_in):
    client = signed_in
    cid = create_company(client)
    response = preview(client, cid)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['existing'] is None
    assert client.get(f'/api/companies/{cid}').json()['history'] == []
    url = f'/api/companies/{cid}/filings/confirm'
    assert client.post(url, json={'token': data['token'], 'confirm': False}).status_code == 422
    assert client.post(url, json={'token': data['token'], 'confirm': True}).status_code == 200
    assert client.post(url, json={'token': data['token'], 'confirm': True}).status_code == 409
    history = client.get(f'/api/companies/{cid}').json()['history'][0]
    assert history['source']['provider'] == 'NSE'
    assert history['lease_liabilities'] == .3
    revision = preview(client, cid).json()
    assert revision['existing']['revenue'] == 100
    assert client.post(url, json={'token': revision['token'], 'confirm': True}).status_code == 409
    assert client.post(url, json={'token': revision['token'], 'confirm': True, 'replace': True}).status_code == 200
    with database.engine().connect() as db:
        imports = db.execute(select(schema.filing_imports).where(schema.filing_imports.c.company_id == cid)).mappings().all()
        assert len(imports) == 2 and imports[1]['replaces_id'] == imports[0]['id']


def test_stale_preview_and_csv_provenance(signed_in):
    client = signed_in
    cid = create_company(client)
    token = preview(client, cid).json()['token']
    csv = (TEMPLATE + '2025,100,10,5,50,12,200\n').encode()
    assert client.post(f'/api/companies/{cid}/import', files={'file': ('x.csv', csv)}).status_code == 200
    assert client.post(f'/api/companies/{cid}/filings/confirm',
                       json={'token': token, 'confirm': True, 'replace': True}).status_code == 409
    token = preview(client, cid).json()['token']
    assert client.post(f'/api/companies/{cid}/filings/confirm',
                       json={'token': token, 'confirm': True, 'replace': True}).status_code == 200
    assert client.post(f'/api/companies/{cid}/import?replace=true', files={'file': ('x.csv', csv)}).status_code == 200
    assert 'source' not in client.get(f'/api/companies/{cid}').json()['history'][0]


def test_unauthenticated_filing_endpoints(client):
    assert client.post('/api/companies/1/filings/confirm',
                       json={'token': 'x' * 32, 'confirm': True}).status_code == 401
    assert client.post('/api/companies/1/filings/preview').status_code == 401


def test_demo_protection(signed_in):
    demo = signed_in.get('/api/companies').json()[0]
    assert preview(signed_in, demo['id']).status_code == 422


@pytest.mark.parametrize('provider,url', [
    ('NSE', 'http://nsearchives.nseindia.com/corporate/xbrl/a.xml'),
    ('NSE', 'https://nsearchives.nseindia.com.evil.test/corporate/xbrl/a.xml'),
    ('NSE', 'https://127.0.0.1/corporate/xbrl/a.xml'),
    ('NSE', 'https://nsearchives.nseindia.com/corporate/xbrl/a.xml?token=x'),
    ('BSE', 'https://www.bseindia.com/anything'),
    ('BSE', 'https://user@www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx'),
])
def test_download_rejects_unapproved_urls(provider, url):
    with pytest.raises(ValueError):
        filing_service.download_url(provider, url)
