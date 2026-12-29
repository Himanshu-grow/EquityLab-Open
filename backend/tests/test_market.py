"""Synthetic INDstocks responses only. No external network or credentials."""
from datetime import date, datetime, timezone
import json
import logging
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app import database, schema
from app.providers import indstocks as provider
from app.providers.indstocks import pace as real_pace

SECRET = 'fictional-test-value-only'
LOOKUP = dict(token=SECRET, exchange='NSE', symbol='SAMPLE', company_symbol='LOCAL')
MAPPING = dict(instrument='NSE_123', trading_symbol='SAMPLE-EQ', isin='IN0000000001')
SYNC = {**LOOKUP, **MAPPING, 'start': '2024-01-01', 'end': '2024-01-03', 'confirm': True}
MASTER = b"""EXCH,SEGMENT,INSTRUMENT_NAME,SECURITY_ID,TRADING_SYMBOL,SYMBOL_NAME,ISIN
NSE,E,EQUITY,123,SAMPLE-EQ,SAMPLE,IN0000000001
BSE,E,EQUITY,456,SAMPLE,SAMPLE,IN0000000001
NSE,FNO,FUTSTK,987,SAMPLE,SAMPLE,IN0000000001
NSE,E,EQUITY,654,SAMPLE2,SAMPLE2,IN0000000002
"""
# UTC Sunday evening is already Monday in India.
TS = int(datetime(2023, 12, 31, 18, 30, tzinfo=timezone.utc).timestamp())
ROW = dict(ts=TS, o=40, h=45.25, l=39, c=43.5, v=5000000000)


def payload(rows):
    return json.dumps({'success': True, 'data': {'NSE_123': {'candles': rows}}}).encode()


class FakeHTTPS:
    def __init__(self, host, timeout):
        assert host == 'api.indstocks.com' and timeout > 0

    def set_debuglevel(self, level):
        assert level == 0

    def request(self, method, target, headers):
        assert method == 'GET' and headers == {'Authorization': SECRET}
        url = urlsplit(target)
        self.calls.append((url.path, parse_qs(url.query)))

    def getresponse(self):
        self.status, self.data = self.responses.pop(0)
        if isinstance(self.data, Exception):
            raise self.data
        return self

    def read(self, limit):
        return self.data[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def wire(monkeypatch):
    FakeHTTPS.calls, FakeHTTPS.responses = [], []
    monkeypatch.setattr(provider, 'HTTPSConnection', FakeHTTPS)
    monkeypatch.setattr(provider, 'pace', lambda: None)
    return FakeHTTPS


@pytest.fixture
def market(signed_in, monkeypatch):
    cid = signed_in.post('/api/companies', json={
        'name': 'Fictional Test', 'symbol': 'LOCAL', 'sector': 'Testing'}).json()['id']
    monkeypatch.setenv('APP_ORIGIN', 'https://testserver')
    signed_in.headers['Origin'] = 'https://testserver'
    return signed_in, f'https://testserver/api/companies/{cid}/market'


def test_access(client, wire):
    path = '/api/companies/1/market'
    assert client.get(path).status_code == 401
    for action in ('/preview', '/sync'):
        assert client.post(path + action, json=SYNC).status_code == 401
    assert not wire.calls


def test_transport_origin_confirmation_and_secret(market, wire, caplog):
    client, path = market
    caplog.set_level(logging.DEBUG)
    for override in ({'token': ''}, {'token': SECRET + '\n'}, {'confirm': False},
                     {'start': '2025-05-01'}, {'end': '2099-01-01'}, {'symbol': SECRET},
                     {'company_symbol': 'CHANGED'}):
        result = client.post(path + '/sync', json={**SYNC, **override})
        assert result.status_code in (422, 409)
        assert SECRET not in result.text
    assert client.post(path.replace('https:', 'http:') + '/sync', json=SYNC,
                       headers={'X-Forwarded-Proto': 'https'}).status_code == 403
    assert client.post(path + '/sync', json=SYNC, headers={'Origin': 'https://other'}).status_code == 403
    assert client.post(path + '/sync', json=SYNC, headers={'X-EquityLab-Request': ''}).status_code == 403
    assert client.post('https://testserver/api/companies/1/market/preview', json=LOOKUP).status_code == 422
    assert not wire.calls and SECRET not in caplog.text


def test_review_explicit_alias_and_stale_mapping(market, wire):
    client, path = market
    wire.responses = [(200, MASTER)] * 4
    r = client.post(path + '/preview', json=LOOKUP)
    assert r.json()['choices'] == [dict(exchange='NSE', symbol='SAMPLE', **MAPPING)]
    assert wire.calls == [('/market/instruments', {'source': ['equity']})]
    assert client.post(path + '/preview', json=dict(LOOKUP, exchange='BSE')).json()['choices'][0]['instrument'] == 'BSE_456'
    assert client.post(path + '/preview', json=dict(LOOKUP, symbol='UNKNOWN')).status_code == 422
    assert client.post(path + '/sync', json=dict(SYNC, instrument='NSE_777')).status_code == 409
    assert client.get(path).json()['series'] == []


def test_date_paging_ist_and_atomic_failure(market, wire):
    client, path = market
    second = dict(ROW, ts=TS + 364 * 86400)
    body = dict(SYNC, end='2024-12-31')
    wire.responses = [(200, MASTER), (200, payload([ROW])), (429, b'')]
    assert client.post(path + '/sync', json=body).status_code == 429
    assert not client.get(path).json()['candles']
    wire.responses = [(200, MASTER), (200, payload([ROW])), (200, payload([second]))]
    assert client.post(path + '/sync', json=body).status_code == 200
    first, last = wire.calls[-2:]
    assert first[0] == last[0] == '/market/historical/1day'
    assert first[1] == {'scrip-codes': ['NSE_123'], 'start_time': [str(TS * 1000)],
                        'end_time': [str(second['ts'] * 1000)]}
    assert first[1]['end_time'] == last[1]['start_time']
    assert last[1]['end_time'] == [str((TS + 366 * 86400) * 1000)]
    assert [x['day'] for x in client.get(path).json()['candles']] == ['2024-01-01', '2024-12-30']


def test_idempotence_correction_retention_and_deletion(market, wire, caplog):
    caplog.set_level(logging.DEBUG)
    client, path = market
    other = dict(ROW, ts=TS + 86400, v=0)
    for rows, counts in [([ROW, other], [2, 0, 0, 1]), ([ROW, other], [0, 0, 2, 1]),
                         ([dict(ROW, c=42)], [0, 1, 0, 2]), (None, [0, 0, 0, 3])]:
        wire.responses = [(200, MASTER), (200, payload(rows))]
        r = client.post(path + '/sync', json=SYNC)
        assert r.status_code == 200, r.text
        assert [r.json()[k] for k in ('inserted', 'updated', 'skipped', 'unavailable')] == counts
        assert SECRET not in r.text
    r = client.get(path)
    assert SECRET not in r.text + caplog.text + str(client.cookies)
    assert r.headers['cache-control'] == 'no-store'
    assert [r['close'] for r in r.json()['candles']] == [42, 43.5]
    assert r.json()['candles'][0]['volume'] == 5000000000
    with database.engine().connect() as db:
        for table in (schema.market_prices, schema.market_syncs):
            assert SECRET not in str(db.execute(select(table)).all())
        runs = db.execute(select(schema.market_syncs)).mappings().all()
        assert len(runs) == 4 and runs[0]['requested_to'] == date(2024, 1, 3)
        assert runs[0]['provider'] == 'INDstocks' and runs[0]['interval'] == '1day'
    company = path.removesuffix('/market')
    assert client.get(company).json()['history'] == []
    assert client.request('DELETE', company, json={'confirm_symbol': 'LOCAL'}).status_code == 200
    with database.engine().connect() as db:
        for table in (schema.market_prices, schema.market_syncs):
            assert not db.execute(select(table)).first()


@pytest.mark.parametrize('status,raw,expected', [
    (401, b'', 422), (403, b'', 422), (429, b'', 429), (400, b'', 422),
    (500, b'', 502), (302, b'', 502), (200, OSError(SECRET), 503),
    (200, b'{"success":true,"data":{},"errors":{"NSE_123":{"error_code":"DATA_NOT_AVAILABLE"}}}', 422),
    (200, b'{"success":false}', 502), (200, b'{', 502),
    (200, payload([ROW, ROW]), 502), (200, payload([ROW, dict(ROW, ts=TS+1)]), 502),
    (200, payload([dict(ROW, ts=TS-1)]), 502), (200, payload([{'ts': TS}]), 502)])
def test_provider_failures_never_echo(market, wire, caplog, status, raw, expected):
    client, path = market
    caplog.set_level(logging.DEBUG)
    wire.responses = [(200, MASTER), (status, raw or ('Authorization: ' + SECRET).encode())]
    r = client.post(path + '/sync', json=SYNC)
    assert r.status_code == expected
    assert SECRET not in r.text + caplog.text
    assert not client.get(path).json()['series']


@pytest.mark.parametrize('bad', [dict(v=-1), dict(v=1.5), dict(c=True), dict(o=None),
    dict(l=41), dict(h=41), dict(o=0), dict(c=float('nan')), dict(c=float('inf')),
    dict(ts=TS * 1000), dict(ts='unknown'), dict(v=2**63)])
def test_invalid_candles(bad):
    with pytest.raises(provider.MarketError):
        provider.parse_page(payload([dict(ROW, **bad)]), 'NSE_123', TS*1000, (TS+86400)*1000)

def test_series_selection_and_timestamp_conflict(market, wire):
    client, path = market
    bse = dict(SYNC, exchange='BSE', instrument='BSE_456', trading_symbol='SAMPLE')
    wire.responses = [(200, MASTER), (200, payload([ROW])),
                      (200, MASTER), (200, payload([dict(ROW, c=42)]).replace(b'NSE_123', b'BSE_456')),
                      (200, MASTER), (200, payload([dict(ROW, ts=TS+30)]))]
    assert client.post(path + '/sync', json=SYNC).status_code == 200
    assert client.post(path + '/sync', json=bse).status_code == 200
    assert client.post(path + '/sync', json=SYNC).status_code == 409
    latest = client.get(path).json()
    assert len(latest['series']) == 2
    assert latest['instrument'] == 'BSE_456' and latest['candles'][0]['close'] == 42
    assert client.get(path + '?instrument=NSE_123').json()['candles'][0]['close'] == ROW['c']
    assert client.get(path + '?instrument=NSE_999').status_code == 404


def test_pacing_and_error_boundary(monkeypatch):
    from pydantic import SecretStr
    waits = []
    monkeypatch.setattr(provider, 'monotonic', lambda: 10)
    monkeypatch.setattr(provider, 'sleep', waits.append)
    monkeypatch.setattr(provider, '_next_call', 0)
    real_pace()
    real_pace()
    assert waits == pytest.approx([0, 0.9])
    secret = SecretStr(SECRET)
    monkeypatch.setattr(provider, 'fetch', lambda *args: 'incorrect,' + SECRET)
    with pytest.raises(provider.MarketError) as error:
        provider.retrieve(secret, 'NSE', 'SAMPLE')
    assert SECRET not in str(error.value)


def test_render_edge_requires_exact_origin(market, wire, monkeypatch):
    from app import market as routes
    from dataclasses import replace
    client, path = market
    edge = replace(routes.get_settings(), production=True)
    monkeypatch.setattr(routes, 'get_settings', lambda: edge)
    monkeypatch.setenv('RENDER', 'true')
    wire.responses = [(200, MASTER)]
    # The request reaches the container over HTTP with a trusted external HTTPS origin.
    assert client.post(path.replace('https:', 'http:') + '/preview', json=LOOKUP).status_code == 200
    assert client.post(path.replace('https:', 'http:') + '/preview', json=LOOKUP,
                       headers={'Origin': 'http://testserver'}).status_code == 403
