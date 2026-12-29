"""Review, retrieval and transactional saving for filing providers."""
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import re
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from sqlalchemy import delete, insert, select

from . import schema
from .providers import PROVIDERS
from .providers.xbrl import MAX_BYTES

PREVIEW_SECONDS = 15 * 60


def source_url(value):
    if len(value) > 2048 or any(ord(c) < 33 for c in value):
        raise ValueError('Source URL is too long.')
    p = urlsplit(value)
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.fragment or p.port:
        raise ValueError('Source URL must be an HTTPS URL without credentials, port or fragment.')
    return p


def download_url(provider, url):
    """Only documented public file links. No redirects, cookies or access workarounds."""
    p = source_url(url)
    if provider == 'NSE':
        allowed = (p.hostname == 'nsearchives.nseindia.com' and not p.query
                   and re.fullmatch(r'/corporate/xbrl/[A-Za-z0-9_.-]+\.xml', p.path, re.I))
    elif provider == 'BSE':
        query = parse_qs(p.query, strict_parsing=True)
        allowed = (p.hostname == 'www.bseindia.com'
                   and p.path.lower() == '/markets/marketinfo/downloadattach.aspx'
                   and set(query) == {'attachedId', 'id'}
                   and len(query['attachedId']) == len(query['id']) == 1
                   and re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', query['attachedId'][0])
                   and re.fullmatch(r'\d{8}-\d{1,6}', query['id'][0]))
    else:
        allowed = False
    if not allowed:
        raise ValueError('Use a direct public NSE XBRL file or BSE DownloadAttach link. Otherwise upload the file.')

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    try:
        with build_opener(NoRedirect).open(Request(url, headers={'Accept': 'application/xml,text/xml,*/*'}), timeout=20) as response:
            length = response.headers.get('Content-Length')
            if length and int(length) > MAX_BYTES:
                raise ValueError('Filing exceeds the 5 MB limit.')
            data = response.read(MAX_BYTES + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise ValueError('The exchange did not provide the file. Download it through the official site and upload it here.') from exc
    if len(data) > MAX_BYTES:
        raise ValueError('Filing exceeds the 5 MB limit.')
    return data


def current_record(db, company_id, year):
    f, s = schema.financials, schema.filing_sources
    row = db.execute(select(f).where(f.c.company_id == company_id, f.c.financial_year == year)).mappings().first()
    source = db.execute(select(s.c.import_id).where(s.c.company_id == company_id,
                         s.c.financial_year == year)).scalar_one_or_none()
    return {'record': dict(row) if row else None, 'source_id': source}


def record_hash(record):
    return sha256(json.dumps(record, sort_keys=True, allow_nan=False).encode()).hexdigest()


def preview(db, company, content, provider, url, filing_date, period_end):
    if company['is_demo']:
        raise ValueError('Fictional demo companies cannot be modified.')
    if provider not in PROVIDERS:
        raise ValueError('Unsupported filing provider.')
    origin = source_url(url)
    hosts = {'NSE': {'www.nseindia.com', 'nseindia.com', 'nsearchives.nseindia.com'},
             'BSE': {'www.bseindia.com', 'bseindia.com'}}
    if origin.hostname not in hosts[provider]:
        raise ValueError('Source URL must belong to the selected exchange.')
    try:
        filed, end = date.fromisoformat(filing_date), date.fromisoformat(period_end)
    except ValueError as exc:
        raise ValueError('Use ISO dates for the filing date and period end.') from exc
    if filed < end or filed > datetime.now(timezone.utc).date():
        raise ValueError('Filing date must be between the period end and today.')
    parsed = PROVIDERS[provider].parse(content, period_end, company['symbol'])
    parsed.update(provider=provider, source_url=url, filing_date=filing_date,
                  retrieved_at=datetime.now(timezone.utc).isoformat(),
                  sha256=sha256(content).hexdigest())
    existing = current_record(db, company['id'], parsed['financial_year'])
    previous_source = None
    if existing['source_id'] is not None:
        i = schema.filing_imports
        row = db.execute(select(i.c.provider, i.c.source_url, i.c.filing_date, i.c.period_end, i.c.sha256)
                         .where(i.c.id == existing['source_id'])).mappings().one()
        previous_source = dict(row)
        if previous_source['sha256'] == parsed['sha256']:
            parsed['warnings'].append('This exact filing is already the current source.')
        elif previous_source['filing_date'] > filing_date:
            parsed['warnings'].append('This filing predates the current source. Verify the revision carefully.')
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute(delete(schema.filing_previews).where(schema.filing_previews.c.expires_at < now))
    db.execute(insert(schema.filing_previews).values(token=token, company_id=company['id'],
        expires_at=now + PREVIEW_SECONDS, payload=json.dumps(parsed, allow_nan=False),
        previous_hash=record_hash(existing)))
    return {'token': token, 'filing': parsed, 'existing': existing['record'], 'previous_source': previous_source}


class Conflict(ValueError):
    pass


def save(db, company_id, token, replace):
    # Serialize with CSV imports and other filing saves for this company.
    company = db.execute(select(schema.companies).where(schema.companies.c.id == company_id)
                         .with_for_update()).mappings().first()
    if not company or company['is_demo']:
        raise ValueError('Company is unavailable or is fictional demo data.')
    p = schema.filing_previews
    row = db.execute(select(p).where(p.c.token == token, p.c.company_id == company_id)
                     .with_for_update()).mappings().first()
    if not row or row['expires_at'] < int(time.time()):
        raise Conflict('Preview expired or was already saved. Preview the filing again.')
    filing = json.loads(row['payload'])
    year = filing['financial_year']
    existing = current_record(db, company_id, year)
    if record_hash(existing) != row['previous_hash']:
        raise Conflict('The financial record changed after preview. Preview again.')
    if existing['record'] is not None and not replace:
        raise Conflict('This year already exists. Explicit replacement confirmation is required.')
    if existing['record'] is not None:
        # Retain the previous filing audit record and replace only the current values.
        db.execute(delete(schema.filing_sources).where(schema.filing_sources.c.company_id == company_id,
                                                       schema.filing_sources.c.financial_year == year))
        db.execute(delete(schema.financials).where(schema.financials.c.company_id == company_id,
                                                  schema.financials.c.financial_year == year))
    result = persist(db, company_id, filing, existing['source_id'])
    db.execute(delete(p).where(p.c.token == token))
    return result


def persist(db, company_id, filing, replaces=None):
    """Caller holds the company lock and has checked the target year."""
    year = filing['financial_year']
    import_id = db.execute(insert(schema.filing_imports).values(
        company_id=company_id, financial_year=year, provider=filing['provider'],
        source_url=filing['source_url'], filing_date=filing['filing_date'],
        period_start=filing['period_start'], period_end=filing['period_end'],
        retrieved_at=filing['retrieved_at'], sha256=filing['sha256'],
        entity_identifier=filing['entity_identifier'], snapshot=json.dumps(filing, allow_nan=False),
        replaces_id=replaces)).inserted_primary_key[0]
    db.execute(insert(schema.financials).values(company_id=company_id, financial_year=year, **filing['values']))
    db.execute(insert(schema.filing_sources).values(company_id=company_id, financial_year=year, import_id=import_id))
    return {'imported': 1, 'financial_year': year, 'import_id': import_id}
