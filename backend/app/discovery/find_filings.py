"""Discover additions from a public archive manifest for operator review.

Run from backend with python -m app.discovery.find_filings COMMIT. The command
prints candidates. It never changes the runtime allowlist or a database.
"""
import argparse
from datetime import datetime
import json
import re
import sys
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from .annual import DIRECTORY_DATA, extract, read_document
from .check_sources import NoRedirect

ARCHIVE = 'https://raw.githubusercontent.com/Jayadityas/Financial-results-extraction-using-NSE-BSE-APIs/'
PATHS = {'nse': 'https://nsearchives.nseindia.com/corporate/xbrl/',
         'bse': 'https://www.bseindia.com/XBRLFILES/'}
BY_ISIN = {company['isin']: company for company in DIRECTORY_DATA.values()}


def candidate(record, revision):
    """Map the exchange's March package to a potential year, subject to parsing."""
    exchange = record.get('exchange')
    company = BY_ISIN.get(record.get('isin'))
    if (exchange not in PATHS or company is None or record.get('filing_type') != 'financial_results'
            or record.get('consolidated') != 'Consolidated' or record.get('audited') not in (None, 'Audited')
            or record.get('identifier') != company['symbol' if exchange == 'nse' else 'bse']):
        return None
    end = record.get('period_end') or ''
    if not re.fullmatch(r'(?:31-Mar-|Consolidated-Mar-Qtr-)20\d\d', end):
        return None
    year = int(end[-4:])
    original = record['xbrl_url']
    filename = urlsplit(original).path.split('/')[-1]
    if (not original.startswith(PATHS[exchange]) or not re.fullmatch(r'[\w.-]+\.xml', filename)
            or not re.fullmatch('[a-f0-9]{64}', record['sha256'])):
        return None
    path = record['local_path'].replace('\\', '/').split('/data/raw/')[-1]
    if not re.fullmatch(rf"{exchange}/{company['isin']}/financial_results/[\w/-]+/{re.escape(filename)}", path):
        return None
    filed = record['filing_date']
    if exchange == 'nse':
        day, month, year_text = filed[:11].split('-')
        month_id = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split().index(month) + 1
        filed = datetime(int(year_text), month_id, int(day)).date().isoformat()
    else:
        filed = datetime.fromisoformat(filed).date().isoformat()
    source = dict(year=year, provider=exchange.upper(), source_url=original,
                  download=f'{ARCHIVE}{revision}/data/raw/{path}', filing_date=filed,
                  sha256=record['sha256'])
    return company, source


def discover(revision):
    if not re.fullmatch('[a-f0-9]{40}', revision):
        raise ValueError('Expected the full archive commit SHA.')
    url = f'{ARCHIVE}{revision}/data/metadata/filings_manifest.jsonl'
    with build_opener(NoRedirect).open(Request(url, headers={
            'User-Agent': 'EquityLab-research/1.0'}), timeout=10) as response:
        manifest = response.read(5_000_001)
        if response.status != 200 or len(manifest) > 5_000_000:
            raise ValueError('Invalid archive manifest.')
    known = {s['sha256'] for company in DIRECTORY_DATA.values() for s in company['sources']}
    for line in manifest.splitlines():
        if not line.strip():
            continue
        item = candidate(json.loads(line), revision)
        if item is None:
            continue
        company, source = item
        if source['sha256'] in known:
            continue
        known.add(source['sha256'])
        newest = max(s['year'] for s in company['sources'])
        if source['year'] < newest - 4:
            continue
        try:
            result = extract(company, source, read_document(source))
        except (ValueError, OSError) as exc:
            print(company['symbol'], source['year'], 'excluded', type(exc).__name__, file=sys.stderr)
            continue
        yield {'symbol': company['symbol'], 'candidate': source, 'values': result['values'],
               'review_existing_year': any(s['year'] == source['year'] for s in company['sources'])}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    for found in discover(parser.parse_args().revision):
        print(json.dumps(found, allow_nan=False))
