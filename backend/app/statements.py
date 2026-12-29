"""Authenticated annual statement previews and atomic imports."""
from datetime import datetime, timezone
import json
import secrets
import time
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from . import database, filing_service, schema
from .providers import sec
from .reporting import CompanyCreate, currencies
from .sheets import MAX_FILE, parse_sheet, norm

router = APIRouter()
previews, companies = schema.statement_previews, schema.companies
INDIAN_CIK = {'INFY': '0001067491', 'ICICIBANK': '0001103838'}


def company_for(db, cid, lock=False):
    q = select(companies).filter_by(id=cid)
    c = db.execute(q.with_for_update() if lock else q).mappings().first()
    if not c or c['is_demo']:
        raise HTTPException(422, 'Select a saved, non-demo company.')
    return c


def check_identity(company, parsed):
    if company['currency'] != parsed['currency']:
        raise HTTPException(422, f"Reporting currency mismatch. This company uses {company['currency']}. "
                                 "Create a separate listing in the file’s currency. No FX conversion is performed.")
    if parsed.get('cik'):
        expected = company['sec_cik'] or INDIAN_CIK.get(company['symbol'])
        if expected:
            if expected != parsed['cik']:
                raise HTTPException(409, 'Different SEC company identifier.')
        elif company['symbol'] != f"{parsed['symbol']}@{parsed['exchange']}":
            raise HTTPException(409, 'The SEC ticker and exchange must match the saved listing.')


def stage(data, company_id):
    # Copy shared cached structures before adding any owner-specific context.
    result = {**data, 'rows': [dict(r) for r in data['rows']], 'warnings': list(data['warnings'])}
    if not result['rows']:
        return result
    now = int(time.time())
    with database.engine().begin() as db:
        if company_id is not None:
            company = company_for(db, company_id)
            check_identity(company, data)
            if data['company'] and norm(data['company']) != norm(company['name']):
                result['warnings'].append(f"Check the issuer. The statement names {data['company']} and the destination is {company['name']}.")
        for row in result['rows']:
            yr = row['financial_year']
            row['retrieved_at'] = datetime.now(timezone.utc).isoformat()
            if company_id is not None:
                existing = filing_service.current_record(db, company_id, yr)
                row['before'] = filing_service.record_hash(existing)
                row['existing'] = existing['record']
        token = secrets.token_urlsafe(32)
        db.execute(delete(previews).where(previews.c.expires_at <= now))
        db.execute(insert(previews).values(token=token, company_id=company_id,
            payload=json.dumps(result, allow_nan=False), expires_at=now+filing_service.PREVIEW_SECONDS))
    return result | {'token': token}


@router.post('/statements/preview')
def spreadsheet(file: UploadFile = File(...), company_id: int | None = Form(None),
                currency: str = Form('', max_length=3), scale: str = Form('', max_length=16),
                mappings: str = Form('{}', max_length=12000)):
    try:
        labels = json.loads(mappings)
        if (not isinstance(labels, dict) or len(labels) > 50
                or not all(isinstance(v, str) for v in labels.values())):
            raise ValueError('Invalid metric mapping.')
        data = parse_sheet(file.filename or '', file.file.read(MAX_FILE+1), currency, scale, labels)
        return stage(data, company_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get('/sec/issuers')
def sec_search(q: str = Query('', max_length=100)):
    if not sec.agent():
        return {'enabled': False, 'issuers': []}
    try:
        return {'enabled': True, 'issuers': sec.search(q) if q.strip() else []}
    except sec.SecError as exc:
        raise HTTPException(503, str(exc)) from None
    except (TypeError, AttributeError, KeyError, ValueError):
        raise HTTPException(502, 'Unable to verify the SEC listing directory.') from None


class SecSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    cik: str = Field(pattern=r'^\d{10}$')
    symbol: str = Field(min_length=1, max_length=24)
    exchange: str = Field(min_length=1, max_length=16)
    currency: str = Field(default='', max_length=3)
    company_id: int | None = None


@router.post('/sec/preview')
def sec_preview(body: SecSelection):
    if not sec.agent():
        raise HTTPException(503, 'Configure SEC_USER_AGENT to use SEC data.')
    if body.currency and body.currency not in currencies():
        raise HTTPException(422, 'Use an ISO currency code.')
    try:
        data = sec.preview(body.cik, body.symbol, body.exchange, body.currency)
    except sec.SecError as exc:
        raise HTTPException(422, str(exc)) from None
    except (TypeError, AttributeError, KeyError, ValueError, OverflowError):
        raise HTTPException(502, 'Unable to verify this SEC response. Upload the original statement instead.') from None
    return stage(data, body.company_id)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    token: str = Field(min_length=20, max_length=64)
    company: CompanyCreate | None = None
    years: list[Annotated[int, Field(ge=1900, le=2100)]] = Field(min_length=1, max_length=60)
    confirm: bool
    replace: bool = False


@router.post('/statements/confirm')
def confirm(body: Confirmation):
    if not body.confirm or len(set(body.years)) != len(body.years):
        raise HTTPException(422, 'Review and confirm distinct fiscal years.')
    try:
        with database.engine().begin() as db:
            if db.dialect.name == 'sqlite':
                db.exec_driver_sql('BEGIN IMMEDIATE')
            draft = db.execute(select(previews).filter_by(token=body.token).with_for_update()).mappings().first()
            if not draft or draft['expires_at'] <= int(time.time()):
                raise HTTPException(409, 'Preview expired or already used. Preview again.')
            parsed = json.loads(draft['payload'])
            cid = draft['company_id']
            if cid is None:
                if not body.company:
                    raise HTTPException(422, 'Enter the new listing details.')
                values = body.company.values()
                check_identity(values | {'sec_cik': None}, parsed)
                cid = db.execute(insert(companies).values(**values)).inserted_primary_key[0]
            elif body.company:
                raise HTTPException(422, 'The destination is fixed by the preview.')
            company = company_for(db, cid, lock=True)
            check_identity(company, parsed)
            if parsed.get('cik'):
                db.execute(update(companies).filter_by(id=cid).values(sec_cik=parsed['cik']))
            rows = {r['financial_year']: r for r in parsed['rows']}
            for yr in body.years:
                if yr not in rows:
                    raise HTTPException(422, 'Choose only previewed years.')
                row = rows[yr]
                old = filing_service.current_record(db, cid, yr)
                if draft['company_id'] and row.pop('before') != filing_service.record_hash(old):
                    raise HTTPException(409, 'Saved data changed. Preview the statement again.')
                row.pop('existing', None)
                if old['record']:
                    if not body.replace:
                        raise HTTPException(409, 'Explicit confirmation is required to replace saved years.')
                    for t in (schema.filing_sources, schema.financials):
                        db.execute(delete(t).filter_by(company_id=cid, financial_year=yr))
                row['warnings'] = parsed['warnings']
                filing_service.persist(db, cid, row, old['source_id'])
            db.execute(delete(previews).filter_by(token=body.token))
            return {'company_id': cid, 'imported': len(body.years)}
    except IntegrityError:
        raise HTTPException(409, 'This symbol is already saved or the records changed. Select the saved company and preview again.') from None
