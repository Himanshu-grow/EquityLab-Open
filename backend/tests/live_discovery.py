"""Opt in with python -m pytest -s tests/live_discovery.py. Uses isolated test storage."""
import pytest

from app.discovery import DIRECTORY_DATA
from app.discovery import annual


# Independent reference points. Source links and scope are in docs/phase-2a-plus.md.
REFERENCE_2026 = {
    'INFY': dict(revenue=178650, net_profit=29440),
    'TCS': dict(revenue=267021, net_profit=49210),
    'ITC': dict(revenue=89913.33, net_profit=20689.47, operating_cash_flow=18464.31, borrowings=2186.22),
    'GROWW': dict(revenue=4644.579, net_profit=2083, shareholders_equity=9651.355,
                  operating_cash_flow=-20.603, borrowings=92.619, lease_liabilities=68.214, total_debt=None),
    'AXISBANK': dict(revenue=None, net_profit=26384.85, operating_cash_flow=-8636.71, borrowings=280510.62),
}


@pytest.mark.parametrize('symbol', list(DIRECTORY_DATA))
def test_real_search_sync_and_repeat(signed_in, symbol, monkeypatch):
    client = signed_in
    assert not any(row['symbol'] == symbol for row in client.get('/api/companies').json())
    match = client.get('/api/issuers', params={'q': symbol}).json()[0]
    selection = {k: match[k] for k in ('symbol', 'isin', 'bse')}
    assert selection['symbol'] == symbol
    response = client.post('/api/issuers/sync', json=selection)
    assert response.status_code == 200, response.text
    sync = response.json()
    cid = sync['company_id']
    rows = client.get(f'/api/companies/{cid}').json()['history']
    print(symbol, [(r['financial_year'], r['revenue'], r['net_profit'],
                    r['shareholders_equity'], r['operating_cash_flow']) for r in rows], flush=True)
    assert all(item['status'] == 'imported' for item in sync['results']), sync['results']
    assert [row['financial_year'] for row in rows] == sorted(match['years'])
    if symbol in REFERENCE_2026:
        current = next(r for r in rows if r['financial_year'] == 2026)
        for key, value in REFERENCE_2026[symbol].items():
            assert current[key] == value, key
    if symbol == 'INFY':
        assert [(r['revenue'], r['net_profit']) for r in rows] == [
            (121641, 22110), (146767, 24095), (153670, 26233), (162990, 26713), (178650, 29440)]
    if symbol == 'GROWW':
        assert rows[0]['total_debt'] == 544.364 and rows[0]['source']['pages'] == [8, 9, 10]
    if symbol == 'AXISBANK':
        assert next(r for r in rows if r['financial_year'] == 2024)['net_profit'] == 26386.2
    if symbol == 'RELIANCE':
        original = next(r for r in rows if r['financial_year'] == 2023)
        current = next(r for r in rows if r['financial_year'] == 2024)
        assert original['revenue'] == 892944
        assert (current['revenue'], current['net_profit']) == (914472, 69621)
    assert client.get(f'/api/companies/{cid}/research.pdf').content.startswith(b'%PDF')
    # Fail if a repeat tries any download.
    monkeypatch.setattr(annual, 'retrieve', lambda _: pytest.fail('Redundant download'))
    repeat = client.post('/api/issuers/sync', json=dict(selection, company_id=cid)).json()
    assert all(item['status'] == 'unchanged' for item in repeat['results'])
