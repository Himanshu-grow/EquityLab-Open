"""Daily, cash equity only. All provider traffic and wire formats live here."""
import csv
from datetime import date, datetime, time, timedelta
from http.client import HTTPSConnection
import io
import json
import math
import re
import threading
from time import monotonic, sleep
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from pydantic import SecretStr

IST = ZoneInfo('Asia/Kolkata')
PROVIDER = 'INDstocks'
INTERVAL = '1day'
DAY = timedelta(days=1)
# Stay strictly below one year even across leap days.
WINDOW = timedelta(days=364)
BAD_DATA = 'INDstocks returned invalid market data. Nothing was saved.'
UNAVAILABLE = 'Instrument unavailable. Check the exchange and symbol in the equity master.'


class MarketError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


# One owner, one Render process. Space starts across both endpoints and all tabs.
_gate = threading.Lock()
_next_call = 0.0


def pace():
    global _next_call
    with _gate:
        sleep(max(0, _next_call - monotonic()))
        _next_call = monotonic() + 0.9  # under 100,000/day, also under 5/s


def fetch(path, params, secret: SecretStr):
    pace()
    # Direct TLS, no redirects, proxies, cookie jar, retries or header/body logs.
    conn = HTTPSConnection('api.indstocks.com', timeout=12)
    conn.set_debuglevel(0)
    limit = 16_000_000 if path == '/market/instruments' else 512_000
    try:
        token = secret.get_secret_value()
        conn.request('GET', path + '?' + urlencode(params), headers={'Authorization': token})
        with conn.getresponse() as response:
            if response.status in (401, 403):
                raise MarketError('INDstocks rejected the token. Generate a fresh token and try again.', 422)
            if response.status == 429:
                raise MarketError('INDstocks rate limit reached. Wait before trying again.', 429)
            if response.status in (400, 404):
                raise MarketError(UNAVAILABLE, 422)
            if response.status != 200:
                raise MarketError('INDstocks is unavailable. Try again later.')
            raw = response.read(limit + 1)
            if len(raw) > limit or token.encode() in raw:
                raise MarketError(BAD_DATA)
            return raw.decode('utf-8-sig')
    except (OSError, TimeoutError):
        raise MarketError('Cannot reach INDstocks. Check the connection and retry.', 503) from None
    finally:
        conn.close()


def lookup(secret, exchange, symbol):
    master = fetch('/market/instruments', {'source': 'equity'}, secret)
    rows = csv.DictReader(io.StringIO(master), strict=True)
    required = {'EXCH', 'SEGMENT', 'SECURITY_ID', 'INSTRUMENT_NAME', 'TRADING_SYMBOL', 'ISIN'}
    if not required.issubset(rows.fieldnames or ()):
        raise MarketError(BAD_DATA)
    matches = {}
    for row in rows:
        if (row['EXCH'] != exchange or row['SEGMENT'] != 'E'
                or row['INSTRUMENT_NAME'] != 'EQUITY'):
            continue
        if symbol not in (row['TRADING_SYMBOL'], row.get('SYMBOL_NAME')):
            continue
        sid, isin = row['SECURITY_ID'], row['ISIN']
        if (not re.fullmatch(r'[1-9][0-9]{0,14}', sid or '')
                or not re.fullmatch(r'[A-Z0-9]{12}', isin or '')
                or not re.fullmatch(r'[A-Za-z0-9._&-]{1,60}', row['TRADING_SYMBOL'] or '')):
            raise MarketError(BAD_DATA)
        code = f'{exchange}_{sid}'
        item = dict(exchange=exchange, instrument=code, isin=isin,
                    trading_symbol=row['TRADING_SYMBOL'], symbol=symbol)
        if code in matches and matches[code] != item:
            raise MarketError(BAD_DATA)
        matches[code] = item
    if not matches:
        raise MarketError(UNAVAILABLE, 422)
    return list(matches.values())


def milliseconds(day):
    return int(datetime.combine(day, time.min, IST).timestamp()) * 1000


def parse_page(raw, code, start, stop):
    payload = json.loads(raw)
    if payload.get('errors') and code in payload['errors']:
        raise MarketError(UNAVAILABLE, 422)
    if payload.get('success') is not True or not isinstance(payload.get('data'), dict):
        raise MarketError(BAD_DATA)
    if code not in payload['data']:
        raise MarketError(UNAVAILABLE, 422)
    candles = payload['data'][code]['candles']
    if candles is None:
        return []
    if not isinstance(candles, list):
        raise MarketError(BAD_DATA)
    result = []
    seen = set()
    for row in candles:
        ts, o, h, low, c, v = (row[k] for k in ('ts', 'o', 'h', 'l', 'c', 'v'))
        if (type(ts) is not int or not start <= ts * 1000 < stop
                or type(v) is not int or not 0 <= v <= 2**53 - 1
                or not all(type(p) in (float, int) and math.isfinite(p) and 0 < p <= 2**53 - 1
                           for p in (o, h, low, c))
                or not (low <= min(o, c) <= max(o, c) <= h)):
            raise MarketError(BAD_DATA)
        day = datetime.fromtimestamp(ts, IST).date()
        if day in seen:
            raise MarketError('Duplicate INDstocks candle or trading date. Nothing was saved.')
        seen.add(day)
        result.append(dict(timestamp=ts, day=day, open=o, high=h, low=low, close=c, volume=v))
    return result


def history(secret, code, first: date, last: date):
    rows = []
    while first <= last:
        end = min(last + DAY, first + WINDOW)
        start, stop = milliseconds(first), milliseconds(end)
        raw = fetch('/market/historical/1day', {
            'scrip-codes': code, 'start_time': start, 'end_time': stop}, secret)
        rows.extend(parse_page(raw, code, start, stop))
        first = end
    return rows


def retrieve(secret, exchange, symbol, mapping=None, first=None, last=None):
    """Only sanitized failures may leave this boundary, including parser failures."""
    try:
        choices = lookup(secret, exchange, symbol)
        if mapping is None:
            return choices
        if mapping not in choices:
            raise MarketError('The mapping changed. Check the instrument again.', 409)
        return history(secret, mapping['instrument'], first, last)
    except MarketError:
        raise
    except Exception:
        raise MarketError(BAD_DATA) from None
