"""Authenticated, on-demand market history. No provider credentials cross into storage."""
from datetime import date, datetime, timezone
import os
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from . import database, schema
from .config import get_settings
from .providers import indstocks as source

router = APIRouter(prefix='/companies/{company_id}/market')
prices, syncs = schema.market_prices, schema.market_syncs
FIELDS = ('open', 'high', 'low', 'close', 'volume')
MAPPING = ('symbol', 'exchange', 'instrument', 'isin', 'trading_symbol')


class Lookup(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True, strict=True,
                              cache_strings='none')
    token: SecretStr = Field(repr=False)
    exchange: Literal['NSE', 'BSE']
    symbol: str = Field(pattern=r'^[A-Z0-9&._-]{1,60}$')
    company_symbol: str


class Sync(Lookup):
    instrument: str
    trading_symbol: str
    isin: str
    start: date
    end: date
    confirm: bool


async def private_input(request: Request):
    # Render terminates TLS at its edge. Never trust a client-supplied forwarded header.
    settings = get_settings()
    origin = request.headers.get('origin', '')
    render_edge = (settings.production and os.getenv('RENDER') == 'true'
                   and origin == settings.origin)
    if not origin.startswith('https://') or (request.url.scheme != 'https' and not render_edge):
        raise HTTPException(403, 'Use the HTTPS application to sync market history.')
    # Handle the small JSON body ourselves. FastAPI validation errors can echo input.
    if (request.headers.get('content-type', '').split(';')[0] != 'application/json'
            or not 0 < int(request.headers.get('content-length', '0')) <= 16384):
        raise HTTPException(400, 'Expected a small JSON request.')
    model = Sync if request.url.path.endswith('/sync') else Lookup
    try:
        body = model.model_validate_json(await request.body())
    except ValidationError:
        raise HTTPException(422, 'Check the instrument, dates and confirmation.') from None
    if not re.fullmatch(r'[!-~]{1,8192}', body.token.get_secret_value()):
        raise HTTPException(422, 'Paste only the INDstocks access token.')
    if isinstance(body, Sync) and not body.confirm:
        raise HTTPException(422, 'Confirm the instrument before syncing.')
    return body


def company(db, company_id, lock=False):
    table = schema.companies
    query = select(table).where(table.c.id == company_id)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, 'Company not found.')
    return row


def verify_owner_selection(row, symbol):
    if row['exchange'] not in ('IN', 'NSE', 'BSE') or row['currency'] != 'INR':
        raise HTTPException(422, 'This price provider covers Indian listings only.')
    if row['is_demo']:
        raise HTTPException(422, 'Fictional companies cannot use real market data.')
    if row['symbol'] != symbol:
        raise HTTPException(409, 'The company changed. Reopen research.')


def retrieve(company_id, body, **kwargs):
    with database.engine().connect() as db:
        verify_owner_selection(company(db, company_id), body.company_symbol)
        linked = db.execute(select(schema.issuer_links.c.isin).filter_by(company_id=company_id)).scalar()
        if linked and isinstance(body, Sync) and linked != body.isin:
            raise HTTPException(409, 'Market instrument does not match the linked filing ISIN.')
    try:
        rows = source.retrieve(body.token, body.exchange, body.symbol, **kwargs)
        if linked and not isinstance(body, Sync):
            return [row for row in rows if row['isin'] == linked]
        return rows
    except source.MarketError as error:
        raise HTTPException(error.status, str(error)) from None


@router.post('/preview')
def preview(company_id: int, body: Lookup = Depends(private_input)):
    return {'choices': retrieve(company_id, body)}


def identity(company_id, mapping):
    return dict(company_id=company_id, provider=source.PROVIDER, interval=source.INTERVAL,
                exchange=mapping['exchange'], instrument=mapping['instrument'])


def save(company_id, company_symbol, mapping, start, end, candles):
    key = identity(company_id, mapping)
    retrieved = datetime.now(timezone.utc).isoformat()
    with database.engine().begin() as db:
        if db.dialect.name == 'sqlite':
            db.exec_driver_sql('BEGIN IMMEDIATE')
        verify_owner_selection(company(db, company_id, lock=True), company_symbol)
        linked = db.execute(select(schema.issuer_links.c.isin).filter_by(company_id=company_id)).scalar()
        if linked and linked != mapping['isin']:
            raise HTTPException(409, 'Market instrument does not match the linked filing ISIN.')
        prior = db.execute(select(syncs).filter_by(**key).order_by(syncs.c.id.desc()).limit(1)).mappings().first()
        if prior and (prior['isin'] != mapping['isin'] or prior['retrieved_at'] > retrieved):
            raise HTTPException(409, 'Conflicting instrument or newer sync. Check the mapping and retry.')
        old = {r['day']: r for r in db.execute(select(prices).filter_by(**key).where(
            prices.c.day.between(start, end))).mappings()}
        added, changed = [], []
        for candle in candles:
            existing = old.get(candle['day'])
            if existing is None:
                added.append(candle)
            elif existing['timestamp'] != candle['timestamp']:
                raise HTTPException(409, 'Conflicting daily timestamps. Nothing was saved.')
            elif any(existing[k] != candle[k] for k in FIELDS):
                changed.append(candle)
        counts = dict(inserted=len(added), updated=len(changed),
                      skipped=len(candles) - len(added) - len(changed),
                      unavailable=(end - start).days + 1 - len(candles))
        record = {**key, **mapping, **counts, 'retrieved_at': retrieved,
                  'requested_from': start, 'requested_to': end}
        run = db.execute(insert(syncs).values(**record)).inserted_primary_key[0]
        if added:
            db.execute(insert(prices), [dict(**key, **row, sync_id=run) for row in added])
        for row in changed:
            db.execute(update(prices).filter_by(**key, timestamp=row['timestamp'])
                       .values(**{k: row[k] for k in FIELDS}, sync_id=run))
    return record


@router.post('/sync')
def sync(company_id: int, body: Sync = Depends(private_input)):
    if not date(1990, 1, 1) <= body.start <= body.end < datetime.now(source.IST).date():
        raise HTTPException(422, 'Select dates from 1990 through yesterday in India.')
    mapping = body.model_dump(include=set(MAPPING))
    rows = retrieve(company_id, body, mapping=mapping, first=body.start, last=body.end)
    try:
        return save(company_id, body.company_symbol, mapping, body.start, body.end, rows)
    except IntegrityError:
        raise HTTPException(409, 'Market history changed. Review the mapping and retry.') from None


@router.get('')
def history(company_id: int, instrument: str | None = None):
    with database.engine().connect() as db:
        company(db, company_id)
        latest = {}
        for run in db.execute(select(syncs).filter_by(
                company_id=company_id, provider=source.PROVIDER, interval=source.INTERVAL)
                .order_by(syncs.c.id.desc())).mappings():
            latest.setdefault(run['instrument'], dict(run))
        if not latest:
            return {'series': [], 'candles': []}
        selected = next(iter(latest.values())) if instrument is None else latest.get(instrument)
        if not selected:
            raise HTTPException(404, 'No history for this instrument.')
        query = select(prices.c.day, prices.c.timestamp, *(prices.c[k] for k in FIELDS)).filter_by(
            **identity(company_id, selected)).order_by(prices.c.day)
        return {'series': list(latest.values()), 'instrument': selected['instrument'],
                'candles': [dict(row) for row in db.execute(query).mappings()]}
