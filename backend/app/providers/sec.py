"""Optional SEC EDGAR provider. See docs/international.md for coverage limits."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import math
import os
import re
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from xml.etree.ElementTree import ParseError

from ..discovery.check_sources import NoRedirect
from ..reporting import SCALES, currencies, unit
from .sec_instance import InstanceLink, read_instance

FORMS = {'10-K', '20-F', '40-F', '10-K/A', '20-F/A', '40-F/A'}
DURATION = {
    'revenue': ('Revenues', 'Revenue', 'RevenueFromContractWithCustomerExcludingAssessedTax',
                'RevenueFromContractsWithCustomers', 'SalesRevenueNet'),
    'net_profit': ('NetIncomeLoss', 'ProfitLossAttributableToOwnersOfParent', 'ProfitLoss'),
    'operating_profit': ('OperatingIncomeLoss', 'ProfitLossFromOperatingActivities'),
    'operating_cash_flow': ('NetCashProvidedByUsedInOperatingActivities', 'CashFlowsFromUsedInOperatingActivities'),
    'capital_expenditure': ('PaymentsToAcquirePropertyPlantAndEquipment', 'PurchaseOfPropertyPlantAndEquipment'),
}
INSTANT = {
    'shareholders_equity': ('StockholdersEquity', 'EquityAttributableToOwnersOfParent'),
    'total_assets': ('Assets',),
    'cash_and_equivalents': ('CashAndCashEquivalentsAtCarryingValue', 'CashAndCashEquivalents'),
    'borrowings': ('Borrowings',),
    'lease_liabilities': ('LeaseLiabilities',),
}
_lock = Lock()
_next = 0
_directory = (0, [])
_cached = {}


class SecError(ValueError):
    pass


def agent():
    value = os.getenv('SEC_USER_AGENT', '').strip()
    return value if re.fullmatch(r'[\x20-\x7e]{3,160}', value) and re.search(r'\S+@\S+\.\S+', value) else ''


def fetch(url, limit, accept='application/json'):
    global _next
    ua = agent()
    if not ua:
        raise SecError('Set SEC_USER_AGENT with your contact email to enable SEC access.')
    with _lock:
        if _next - monotonic() > 1:
            raise SecError('SEC requests are paused. Please try again later.')
        sleep(max(0, _next - monotonic()))
        _next = monotonic() + .5
        try:
            req = Request(url, headers={'User-Agent': ua, 'Accept': accept})
            with build_opener(NoRedirect).open(req, timeout=15) as response:
                data = response.read(limit + 1)
                if len(data) > limit or response.status != 200:
                    raise SecError('The SEC response exceeded the supported limits.')
            return json.loads(data) if accept == 'application/json' else data
        except HTTPError as exc:
            if exc.code in (403, 429):
                _next = monotonic() + 600
            if exc.code == 404 and '/companyfacts/' in url:
                raise SecError('SEC lists this issuer but has no Company Facts dataset. Upload a statement or use Indian filings.') from None
            raise SecError(f'SEC returned HTTP {exc.code}. Retry later or upload a statement.') from None
        except (OSError, json.JSONDecodeError, UnicodeError):
            raise SecError('SEC data is unavailable. Retry later or upload a statement.') from None


def search(query):
    global _directory
    if monotonic() >= _directory[0]:
        raw = fetch('https://www.sec.gov/files/company_tickers_exchange.json', 4_000_000)
        fields = raw['fields']
        entries = []
        for row in raw['data']:
            item = dict(zip(fields, row))
            if not item.get('ticker') or not item.get('exchange'):
                continue
            entries.append(dict(cik=str(item['cik']).zfill(10), symbol=item['ticker'].upper(),
                                name=item['name'], exchange=item['exchange'].upper()))
        _directory = monotonic() + 86400, entries
    term = query.strip().casefold()
    if not term:
        return []
    def rank(r):
        if term == r['symbol'].casefold() or term.zfill(10) == r['cik']:
            return 0
        if term in r['name'].casefold() or term in r['symbol'].casefold():
            return 1
        return 2
    return sorted((r for r in _directory[1] if rank(r) < 2), key=rank)[:25]


def extract(company, doc, currency=''):
    """Use original full-year columns from the matching accession, never quarterly frames."""
    cik = str(company['cik']).zfill(10)
    if str(doc['cik']).zfill(10) != cik:
        raise SecError('SEC company identifier mismatch.')
    recent = company['filings']['recent']
    filings = {}
    for entry in zip(*(recent[key] for key in ('form', 'reportDate', 'filingDate', 'accessionNumber', 'primaryDocument'))):
        form, end, filed, acc, primary = entry
        if form not in FORMS or not end or not re.fullmatch(r'\d{10}-\d{2}-\d{6}', acc):
            continue
        if not re.fullmatch(r'[\w.-]+\.html?', primary, re.I) or date.fromisoformat(filed) < date.fromisoformat(end):
            continue
        if end not in filings or filed > filings[end][0]:
            filings[end] = (filed, acc, form, primary)
    warnings, results, used_years = set(), [], set()
    for end in sorted(filings, reverse=True)[:5]:
        filed, acc, form, primary = filings[end]
        yr = date.fromisoformat(end).year
        if yr in used_years:
            raise SecError('Multiple fiscal periods end in the same year. Review the original statements.')
        used_years.add(yr)
        matches = {}
        for taxonomy in ('us-gaap', 'ifrs-full'):
            facts = doc['facts'].get(taxonomy, {})
            for field, tags in (DURATION | INSTANT).items():
                for tag in tags:
                    for code, rows in facts.get(tag, {}).get('units', {}).items():
                        if code not in currencies() or currency and currency != code:
                            continue
                        for item in rows:
                            if (item.get('accn') != acc or item.get('end') != end or item.get('form') != form
                                    or item.get('filed') != filed or type(item.get('val')) not in (int, float)):
                                continue
                            start = item.get('start')
                            if field in DURATION:
                                if not start or not 350 <= (date.fromisoformat(end)-date.fromisoformat(start)).days+1 <= 380:
                                    continue
                            elif start:
                                continue
                            matches.setdefault((code, taxonomy), {}).setdefault(tag, set()).add((start, item['val']))
        eligible = [(key, items) for key, items in matches.items()
                    if any(tag in items for tags in DURATION.values() for tag in tags)]
        if len(eligible) > 1:
            raise SecError('Multiple reporting currencies or taxonomies. Choose one currency or upload the statement.')
        if not eligible:
            warnings.add(f'{end} · No supported annual facts in this filing and currency.')
            continue
        (code, taxonomy), items = eligible[0]
        starts = {start for vals in items.values() for start, _ in vals if start}
        if len(starts) != 1:
            warnings.add(f'{end} · Ambiguous annual start date. Skipped.')
            continue
        values, evidence = {}, {}
        for field, tags in (DURATION | INSTANT).items():
            tag = next((name for name in tags if name in items), None)
            if tag is None:
                continue
            if len(items[tag]) != 1:
                warnings.add(f'{end} · Conflicting {tag} omitted.')
                continue
            raw = next(iter(items[tag]))[1]
            n = float(Decimal(str(raw)) / SCALES[unit(code)])
            if not math.isfinite(n) or abs(n) > 1e15:
                raise SecError('Invalid SEC amount.')
            if tag == 'ProfitLoss':
                warnings.add(f'{end} · Profit includes any non-controlling interests.')
            evidence[field] = tag
            values[field] = n
        if not values.keys() & DURATION.keys():
            continue
        url = f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-", "")}/{primary}'
        snapshot = dict(financial_year=yr, period_start=starts.pop(), period_end=end, filing_date=filed,
                        source_url=url, provider='SEC', currency=code, entity_identifier=cik, form=form,
                        taxonomy=taxonomy, accession=acc, facts_used=evidence, values=values,
                        scope='Entity-wide')
        fingerprint = sha256(json.dumps(snapshot, sort_keys=True, allow_nan=False).encode()).hexdigest()
        results.append(snapshot | {'sha256': fingerprint})
    if not results:
        raise SecError('No supported full-year standard facts in this currency. Try the reporting currency or a file.')
    codes = {r['currency'] for r in results}
    if len(codes) != 1:
        raise SecError('Reporting currency changed. Select a currency to import.')
    return dict(company=company['name'], currency=codes.pop(), scale='units', scope='Entity-wide',
                rows=results, warnings=sorted(warnings), unmapped=[], cik=cik)


def supplement(company, doc):
    """Look for the latest annual XBRL instance if its accession hasn't reached the API."""
    recent = company['filings']['recent']
    if 'isInlineXBRL' not in recent:
        return {}
    eligible = [(recent['reportDate'][i], recent['filingDate'][i], recent['accessionNumber'][i], f, i)
                for i, f in enumerate(recent['form']) if f in FORMS and recent['reportDate'][i]]
    if not eligible:
        return {}
    end, filed, acc, form, index = max(eligible)
    if str(recent['isInlineXBRL'][index]) != '1' or not re.fullmatch(r'\d{10}-\d{2}-\d{6}', acc):
        return {}
    for taxonomy in ('us-gaap', 'ifrs-full'):
        for tags in DURATION.values():
            for tag in tags:
                for rows in doc['facts'].get(taxonomy, {}).get(tag, {}).get('units', {}).values():
                    if any(r.get('accn') == acc and r.get('end') == end for r in rows):
                        return {}
    cik = str(company['cik']).zfill(10)
    directory = f'/Archives/edgar/data/{int(cik)}/{acc.replace("-", "")}/'
    links = InstanceLink(directory)
    page = fetch('https://www.sec.gov' + directory + acc + '-index.htm', 1_000_000, 'text/html')
    links.feed(page.decode('utf-8'))
    if len(links.paths) != 1:
        return {}
    source = 'https://www.sec.gov' + links.paths.pop()
    raw = fetch(source, 24_000_000, 'application/xml')
    tags = {tag for group in (DURATION | INSTANT).values() for tag in group}
    parsed = read_instance(raw, cik, end, acc, filed, form, tags)
    for taxonomy, concepts in parsed.items():
        for tag, data in concepts.items():
            node = doc['facts'].setdefault(taxonomy, {}).setdefault(tag, {'units': {}})
            for code, values in data['units'].items():
                node['units'].setdefault(code, []).extend(values)
    return {acc: {'instance_url': source, 'instance_hash': sha256(raw).hexdigest()}}


def preview(cik, symbol, exchange, currency):
    if not re.fullmatch(r'\d{10}', cik):
        raise SecError('Select a valid SEC issuer.')
    key = (cik, symbol, exchange, currency)
    if key in _cached and monotonic() < _cached[key][0]:
        return _cached[key][1]
    company = fetch(f'https://data.sec.gov/submissions/CIK{cik}.json', 8_000_000)
    pairs = {(s.upper(), e.upper()) for s, e in zip(company['tickers'], company['exchanges']) if s and e}
    if str(company['cik']).zfill(10) != cik or (symbol, exchange) not in pairs:
        raise SecError('SEC ticker, venue and CIK could not be matched.')
    doc = fetch(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json', 24_000_000)
    try:
        instances = supplement(company, doc)
    except (ValueError, ParseError):
        # Other years remain eligible. extract() reports the missing period.
        instances = {}
    result = extract(company, doc, currency) | dict(symbol=symbol, exchange=exchange,
                                                   sector=company.get('sicDescription') or '')
    for row in result['rows']:
        row.update(instances.get(row['accession'], {}))
    if len(_cached) >= 20:
        _cached.pop(next(iter(_cached)))
    _cached[key] = monotonic()+900, result
    return result
