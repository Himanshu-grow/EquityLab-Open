"""Owner-only search, identity binding and synchronization of previously empty years."""
from datetime import datetime, timezone
import json

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from .. import database, filing_service, schema
from .annual import DIRECTORY_DATA, collect, index, public_entry

router = APIRouter()
companies, links = schema.companies, schema.issuer_links


@router.get('/issuers')
def search(q: str = Query('', max_length=120)):
    term = ''.join(q.casefold().split())
    matches = []
    for issuer in DIRECTORY_DATA.values():
        keys = [''.join(issuer[k].casefold().split()) for k in ('symbol', 'name', 'isin', 'bse')]
        if not term or any(term in key for key in keys):
            matches.append((term not in keys, issuer['symbol'], public_entry(issuer)))
    return [row for _, _, row in sorted(matches)]


def listing(db, company_id):
    row = db.execute(select(links).filter_by(company_id=company_id)).mappings().first()
    return dict(row, results=json.loads(row['results'])) if row else None


@router.get('/companies/{company_id}/fundamentals')
def status(company_id: int):
    with database.engine().connect() as db:
        company = db.execute(select(companies).filter_by(id=company_id)).mappings().first()
        if not company:
            raise HTTPException(404, 'Company not found.')
        issuer = DIRECTORY_DATA.get(company['symbol']) if company['currency'] == 'INR' else None
        return {'issuer': public_entry(issuer) if issuer and not company['is_demo'] else None,
                'link': listing(db, company_id)}


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    symbol: str
    isin: str
    bse: str
    company_id: int | None = None


def check_selection(db, selection, lock=False):
    query = select(companies).filter_by(symbol=selection.symbol)
    company = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not company:
        if selection.company_id is not None:
            raise HTTPException(409, 'The selected company changed. Search again.')
        return None
    if company['is_demo'] or company['currency'] != 'INR' or company['id'] != selection.company_id:
        raise HTTPException(409, 'Symbol already tracked. Open the company and verify its identity.')
    link = listing(db, company['id'])
    if link and (link['isin'], link['bse']) != (selection.isin, selection.bse):
        raise HTTPException(409, 'Listing identity changed. No records were modified.')
    prior = db.execute(select(schema.market_syncs.c.isin)
                       .filter_by(company_id=company['id']).distinct()).scalars()
    if any(isin != selection.isin for isin in prior):
        raise HTTPException(409, 'The market history uses a different ISIN. Check this company first.')
    return company['id']


@router.post('/issuers/sync')
def sync(selection: Selection):
    issuer = DIRECTORY_DATA.get(selection.symbol)
    if not issuer or (issuer['isin'], issuer['bse']) != (selection.isin, selection.bse):
        raise HTTPException(422, 'Select a verified listing from the directory.')
    sources = index(issuer)
    with database.engine().connect() as db:
        cid = check_selection(db, selection)
        missing = {year: row for year, row in sources.items() if cid is None or
                   filing_service.current_record(db, cid, year)['record'] is None}
    # No database connection or write lock is held over network requests.
    parsed, errors = collect(issuer, missing)
    try:
        with database.engine().begin() as db:
            if db.dialect.name == 'sqlite':
                db.exec_driver_sql('BEGIN IMMEDIATE')
            cid = check_selection(db, selection, lock=True)
            if cid is None:
                cid = db.execute(insert(companies).values(
                    **{k: issuer[k] for k in ('name', 'symbol', 'sector')})).inserted_primary_key[0]
            results = []
            for year, source in sources.items():
                event = {'year': year, 'source_url': source['source_url'], 'provider': source['provider']}
                current = filing_service.current_record(db, cid, year)
                if current['record'] is not None:
                    event['status'] = 'preserved'
                    if current['source_id']:
                        digest = db.execute(select(schema.filing_imports.c.sha256)
                            .filter_by(id=current['source_id'])).scalar_one()
                        if digest == source['sha256']:
                            event['status'] = 'unchanged'
                elif year in parsed:
                    filing_service.persist(db, cid, parsed[year])
                    event['status'] = 'imported'
                else:
                    event.update(status='error', error=errors.get(year, 'Record changed. Retry.'))
                results.append(event)
            values = dict(isin=selection.isin, bse=selection.bse, results=json.dumps(results),
                          checked_at=datetime.now(timezone.utc).isoformat())
            if listing(db, cid):
                db.execute(update(links).filter_by(company_id=cid).values(**values))
            else:
                db.execute(insert(links).values(company_id=cid, **values))
            return listing(db, cid)
    except IntegrityError:
        raise HTTPException(409, 'The listing or financial record changed. Reopen the company.') from None
