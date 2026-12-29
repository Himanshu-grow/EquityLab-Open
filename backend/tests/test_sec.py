"""Offline SEC integration cases. No HTTP calls or credentials are needed."""
import pytest

from app.providers import sec

CIK = '0000000123'
ACC = '0000000123-25-000001'
FILING = dict(accn=ACC, start='2024-01-29', end='2025-01-26', filed='2025-02-26', form='10-K')
INFO = dict(cik=CIK, name='Example Corp', tickers=['ABC'], exchanges=['Nasdaq'],
            filings={'recent': dict(form=['10-K'], reportDate=['2025-01-26'], filingDate=['2025-02-26'],
                                     accessionNumber=[ACC], primaryDocument=['annual.htm'])})
LOOKUP = dict(cik=CIK, exchange='NASDAQ', symbol='ABC')
PROFILE = dict(exchange='NASDAQ', name='Example Corp', sector='Hardware', symbol='ABC', currency='USD')


def data():
    return {'cik': 123, 'facts': {'us-gaap': {
        'Revenues': {'units': {'USD': [dict(FILING, val=45_000_000), dict(FILING, val=10, form='10-Q'),
                                        dict(FILING, val=2, start='2024-11-01'), dict(FILING, val=4, accn='different')]}},
        'OperatingIncomeLoss': {'units': {'USD': [dict(FILING, val=0)]}},
        'NetIncomeLoss': {'units': {'USD': [dict(FILING, val=-2_000_000)]}},
        'StockholdersEquity': {'units': {'USD': [{k:v for k,v in dict(FILING, val=100_000_000).items() if k != 'start'}]}},
        'LongTermDebtNoncurrent': {'units': {'USD': [dict(FILING, val=55)]}},
    }}}


def test_non_march_annual_and_instant_facts():
    filing = sec.extract(INFO, data())['rows'][0]
    assert filing['values'] == dict(revenue=45, net_profit=-2, operating_profit=0, shareholders_equity=100)
    assert filing['financial_year'] == 2025 and filing['period_end'] == '2025-01-26'
    assert filing['source_url'] == 'https://www.sec.gov/Archives/edgar/data/123/000000012325000001/annual.htm'
    assert 'total_debt' not in filing['values']


@pytest.mark.parametrize('form', ['20-F', '40-F', '10-K/A'])
def test_ifrs_inr_and_supported_forms(form):
    info = INFO | {'filings': {'recent': INFO['filings']['recent'] | {'form': [form]}}}
    doc = {'cik': 123, 'facts': {'ifrs-full': {
        'Revenue': {'units': {'INR': [dict(FILING, form=form, val=100_000_000)]}}}}}
    assert sec.extract(info, doc)['rows'][0]['values'] == {'revenue': 10}


def test_conflicts_and_unit_separation():
    doc = data()
    units = doc['facts']['us-gaap']['Revenues']['units']
    units['USD'].append(dict(FILING, val=15))
    assert 'revenue' not in sec.extract(INFO, doc)['rows'][0]['values']
    units['EUR'] = [dict(FILING, val=90_000_000)]
    with pytest.raises(sec.SecError):
        sec.extract(INFO, doc)
    assert sec.extract(INFO, doc, 'EUR')['rows'][0]['values'] == {'revenue': 90}
    with pytest.raises(sec.SecError):
        sec.extract(INFO, doc | {'cik': '222'})
    with pytest.raises(sec.SecError):
        sec.extract(INFO, doc, 'JPY')


def test_no_config_no_network(signed_in, monkeypatch):
    monkeypatch.delenv('SEC_USER_AGENT', raising=False)
    monkeypatch.setattr(sec, 'fetch', lambda *a: pytest.fail('Unexpected request'))
    assert signed_in.get('/api/sec/issuers?q=abc').json()['enabled'] is False
    assert signed_in.post('/api/sec/preview', json=LOOKUP).status_code == 503


def test_search_cache_and_confirm(signed_in, monkeypatch):
    calls = []

    def fixture(url, limit):
        calls.append(url)
        if url.endswith('company_tickers_exchange.json'):
            return dict(fields=['cik', 'name', 'ticker', 'exchange'], data=[[123, 'Example Corp', 'ABC', 'Nasdaq']])
        if url.endswith('/submissions/CIK0000000123.json'):
            return INFO
        assert url == 'https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json'
        return data()

    monkeypatch.setenv('SEC_USER_AGENT', 'Example investor research@example.test')
    monkeypatch.setattr(sec, 'fetch', fixture)
    monkeypatch.setattr(sec, '_cached', {})
    monkeypatch.setattr(sec, '_directory', (0, []))
    for term in ['abc', '123', 'example']:
        found = signed_in.get('/api/sec/issuers', params={'q':term}).json()['issuers'][0]
        assert found['cik'] == CIK
    assert signed_in.post('/api/sec/preview', json=LOOKUP | {'exchange': 'OTHER'}).status_code == 422
    for _ in range(2):
        draft = signed_in.post('/api/sec/preview', json=LOOKUP).json()
        assert draft['rows'][0]['values']['revenue'] == 45
    assert len(calls) == 4
    body = dict(token=draft['token'], confirm=True, company=PROFILE, years=[2025])
    result = signed_in.post('/api/statements/confirm', json=body).json()
    detail = signed_in.get('/api/companies/' + str(result['company_id'])).json()
    assert detail['company']['sec_cik'] == CIK
    assert detail['history'][0]['source']['form'] == '10-K'


def test_recent_ifrs_filing_missing_from_companyfacts(monkeypatch):
    info = INFO | {'filings': {'recent': INFO['filings']['recent'] | {'isInlineXBRL': [1], 'form': ['20-F']}}}
    doc = {'cik':123, 'facts':{}}
    directory = '/Archives/edgar/data/123/000000012325000001/'
    page = f'<a href="https://example.com/file_htm.xml"></a><a href="{directory}annual_htm.xml"></a>'
    xml = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance"
                    xmlns:t="https://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full"
                    xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
      <context id="C"><entity><identifier scheme="http://www.sec.gov/CIK">0000000123</identifier></entity>
        <period><startDate>2024-01-29</startDate><endDate>2025-01-26</endDate></period></context>
      <context id="S"><entity><identifier scheme="http://www.sec.gov/CIK">0000000123</identifier>
        <segment/></entity><period><startDate>2024-01-29</startDate><endDate>2025-01-26</endDate></period></context>
      <unit id="U"><measure>iso4217:USD</measure></unit>
      <t:RevenueFromContractsWithCustomers contextRef="C" unitRef="U">12500000</t:RevenueFromContractsWithCustomers>
      <t:RevenueFromContractsWithCustomers contextRef="S" unitRef="U">1000000</t:RevenueFromContractsWithCustomers>
    </xbrl>"""

    def fetch(url, limit, accept):
        assert url.startswith('https://www.sec.gov'+directory)
        return page.encode() if accept == 'text/html' else xml

    monkeypatch.setattr(sec, 'fetch', fetch)
    result = sec.supplement(info, doc)
    assert result[ACC]['instance_url'] == 'https://www.sec.gov'+directory+'annual_htm.xml'
    assert sec.extract(info, doc)['rows'][0]['values'] == {'revenue':12.5}
    assert not sec.supplement(info, doc)


def test_xml_rejects_unsafe_declarations():
    with pytest.raises(ValueError):
        sec.read_instance(b'<!DOCTYPE xbrl><xbrl/>', CIK, '2025-01-26', ACC, '2025-02-26', '10-K', set())
