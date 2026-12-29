"""Annual records from reviewed, fixed-origin documents. No user-supplied URLs."""
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math

from ..providers import PROVIDERS
from .check_sources import DIRECTORY, retrieve
from .issuer_pdf import annual_table, extract_pages

DIRECTORY_DATA = json.loads(DIRECTORY.read_text(encoding='utf8'))


def public_entry(row):
    return {key: value for key, value in row.items() if key != 'sources'} | {
        'years': list(index(row))}


def index(issuer):
    """Preserve gaps. Never substitute a previous or quarterly period for a missing year."""
    records = {}
    for row in issuer['sources']:
        year = row['year']
        if year in records:
            raise ValueError('Ambiguous annual revision. Review the directory before sync.')
        if not date(year, 3, 31) <= date.fromisoformat(row['filing_date']) <= datetime.now(timezone.utc).date():
            raise ValueError('Invalid statement date.')
        records[year] = row
    return dict(sorted(records.items(), reverse=True)[:5])


def read_document(source):
    content = retrieve(source)
    if sha256(content).hexdigest() != source['sha256']:
        raise ValueError('Document changed since review.')
    if source['provider'] == 'Issuer IR':
        return extract_pages(content, source['pages'])
    return content


def extract(issuer, source, document):
    year = source['year']
    end = f'{year}-03-31'
    provider = source['provider']
    if provider == 'Issuer IR':
        result = annual_table(issuer, source, document)
    else:
        result = PROVIDERS[provider].parse(document, end, issuer['symbol'], issuer=issuer,
                                           legacy=provider == 'NSE' and year <= 2024)
    if result['period_end'] != end or result['period_start'] != f'{year-1}-04-01':
        raise ValueError('Annual period mismatch.')
    for key, value in result['values'].items():
        if value is None:
            continue
        if not math.isfinite(value) or abs(value) > 1e15 or (
                key not in ('net_profit', 'operating_cash_flow', 'shareholders_equity') and value < 0):
            raise ValueError('Invalid amount.')
    return {**source, **result, 'listing': public_entry(issuer),
            'legacy': provider == 'NSE' and year <= 2024,
            'retrieved_at': datetime.now(timezone.utc).isoformat(),
            'audit': 'Audited', 'scope': 'Consolidated', 'frequency': 'Annual'}


def collect(issuer, candidates):
    """Fetch a PDF containing two annual columns only once. Isolate failures by document."""
    docs, parsed, errors = {}, {}, {}
    for year, source in candidates.items():
        key = source['sha256']
        if key not in docs:
            try:
                docs[key] = read_document(source)
            except (OSError, TimeoutError):
                docs[key] = 'Source unavailable. Retry or upload the official XBRL.'
            except Exception:
                docs[key] = 'Document changed or failed verification. Upload the official XBRL.'
        doc = docs[key]
        if isinstance(doc, str):
            errors[year] = doc
            continue
        try:
            parsed[year] = extract(issuer, source, doc)
        except Exception:
            errors[year] = 'Could not verify an audited consolidated annual column. Review the filing.'
    return parsed, errors
