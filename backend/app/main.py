import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.exc import IntegrityError

from . import auth, database, schema, filing_service, market
from .discovery import router as discovery_router
from .statements import router as statements_router
from .reporting import CompanyCreate
from .providers.xbrl import MAX_BYTES
from .calculations import calculate_history
from .config import allowed_origins, get_settings
from .importer import TEMPLATE, parse_csv
from .research_pdf import build_research_pdf


@asynccontextmanager
async def lifespan(app):
    get_settings()  # Fail closed when configuration is incomplete.
    database.initialize()
    yield


production = os.getenv('APP_ENV') == 'production'
app = FastAPI(title='EquityLab', version='0.2.0', lifespan=lifespan,
              docs_url=None if production else '/docs', redoc_url=None if production else '/redoc',
              openapi_url=None if production else '/openapi.json')


@app.middleware('http')
async def security_headers(request: Request, call_next):
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        settings = get_settings()
        if (request.headers.get('origin') not in allowed_origins(settings)
                or request.headers.get('x-equitylab-request') != '1'):
            return JSONResponse({'detail': 'Request origin rejected.'}, status_code=403)
        length = request.headers.get('content-length')
        limit = 5_100_000 if request.url.path.endswith(('/filings/preview', '/statements/preview')) else 2_100_000
        if request.url.path.endswith(('/filings/preview', '/statements/preview')) and not length:
            return JSONResponse({'detail': 'A content length is required for filing previews.'}, status_code=411)
        if length and (not length.isdigit() or int(length) > limit):
            return JSONResponse({'detail': 'Request too large.'}, status_code=413)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if production:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/healthz', include_in_schema=False)
def health():
    try:
        with database.engine().connect() as db:
            db.execute(text('SELECT 1'))
    except Exception:
        raise HTTPException(503, 'Database unavailable.')
    return {'status': 'ok'}


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


@app.post('/api/auth/login')
def login(body: Login, response: Response, request: Request):
    token, status = auth.verify_login(body.username, body.password)
    if status == 429:
        raise HTTPException(429, 'Too many failed attempts. Try again after 15 minutes.',
                            headers={'Retry-After': str(auth.WINDOW_SECONDS)})
    if not token:
        raise HTTPException(401, 'Invalid username or password.')
    auth.revoke_session(request)
    settings = get_settings()
    response.set_cookie(auth.cookie_name(settings), token, max_age=auth.SESSION_SECONDS,
                        secure=settings.production, httponly=True, samesite='lax', path='/')
    return {'username': settings.username}


@app.get('/api/auth/session')
def session(username=Depends(auth.require_user)):
    return {'username': username}


@app.post('/api/auth/logout')
def logout(request: Request, response: Response):
    auth.revoke_session(request)
    settings = get_settings()
    response.delete_cookie(auth.cookie_name(settings), path='/', secure=settings.production,
                           httponly=True, samesite='lax')
    return {'ok': True}


router = APIRouter(prefix='/api', dependencies=[Depends(auth.require_user)])


def company_or_404(db, company_id):
    row = db.execute(select(schema.companies).where(schema.companies.c.id == company_id)).mappings().first()
    if not row:
        raise HTTPException(404, 'Company not found.')
    return dict(row)


@router.get('/companies')
def list_companies():
    c, f = schema.companies, schema.financials
    with database.engine().connect() as db:
        rows = db.execute(select(c, func.max(f.c.financial_year).label('latest_year'))
            .select_from(c.outerjoin(f, c.c.id == f.c.company_id))
            .group_by(*c.c)
            .order_by(c.c.is_demo.desc(), c.c.name)).mappings()
        return [dict(row) for row in rows]


@router.post('/companies', status_code=201)
def create_company(company: CompanyCreate):
    with database.engine().begin() as db:
        try:
            cid = db.execute(insert(schema.companies).values(**company.values())).inserted_primary_key[0]
        except IntegrityError as exc:
            raise HTTPException(409, 'This stock symbol already exists.') from exc
        return company_or_404(db, cid)


class CompanyDeletion(BaseModel):
    confirm_symbol: str = Field(min_length=1, max_length=24)


@router.delete('/companies/{company_id}')
def delete_company(company_id: int, body: CompanyDeletion):
    with database.engine().begin() as db:
        c = schema.companies
        company = db.execute(select(c).where(c.c.id == company_id).with_for_update()).mappings().first()
        if not company:
            raise HTTPException(404, 'Company not found.')
        if body.confirm_symbol != company['symbol']:
            raise HTTPException(422, 'Enter the exact stock symbol to confirm deletion.')
        for table in (schema.statement_previews, schema.issuer_links, schema.market_prices, schema.market_syncs, schema.filing_sources,
                      schema.filing_previews, schema.filing_imports, schema.financials):
            db.execute(delete(table).where(table.c.company_id == company_id))
        db.execute(delete(c).where(c.c.id == company_id))
    return {'deleted': company_id}


@router.get('/companies/{company_id}')
def company_detail(company_id: int):
    with database.engine().connect() as db:
        company = company_or_404(db, company_id)
        rows = [dict(r) for r in db.execute(select(schema.financials)
                .where(schema.financials.c.company_id == company_id)
                .order_by(schema.financials.c.financial_year)).mappings()]
        i, s = schema.filing_imports, schema.filing_sources
        sources = {r['financial_year']: dict(r) for r in db.execute(
            select(i.c.financial_year, i.c.provider, i.c.source_url, i.c.filing_date,
                   i.c.period_start, i.c.period_end, i.c.retrieved_at, i.c.sha256, i.c.snapshot)
            .select_from(s.join(i, s.c.import_id == i.c.id)).where(s.c.company_id == company_id)).mappings()}
    for row in rows:
        row.pop('company_id')
        if row['financial_year'] in sources:
            source = sources[row['financial_year']]
            snapshot = json.loads(source.pop('snapshot'))
            for key in ('filename', 'form', 'scope', 'taxonomy', 'scale', 'instance_url'):
                if key in snapshot:
                    source[key] = snapshot[key]
            if 'listing' in snapshot:
                source.update(archive_url=snapshot.get('download'), pages=snapshot.get('pages'),
                              audit=snapshot['audit'], legacy=snapshot.get('legacy', False))
            row['source'] = source
    return {'company': company, 'history': calculate_history(rows)}


@router.get('/template')
def download_template():
    return Response(TEMPLATE, media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="equitylab-template.csv"'})


@router.get('/companies/{company_id}/research.pdf')
def download_research(company_id: int):
    detail = company_detail(company_id)
    content = build_research_pdf(detail['company'], detail['history'])
    symbol = detail['company']['symbol']
    return Response(content, media_type='application/pdf',
                    headers={'Content-Disposition': f'attachment; filename="equitylab-{symbol}-research.pdf"'})


@router.post('/companies/{company_id}/filings/preview')
def preview_filing(company_id: int, provider: str = Form(...), source_url: str = Form(...),
                   filing_date: str = Form(...), period_end: str = Form(...),
                   file: UploadFile | None = File(None)):
    try:
        with database.engine().begin() as db:
            company = company_or_404(db, company_id)
            if company['is_demo']:
                raise ValueError('Fictional demo companies cannot be modified.')
            if company['currency'] != 'INR' or company['exchange'] not in ('IN', 'NSE', 'BSE'):
                raise ValueError('The Indian filing importer requires an Indian listing in INR.')
            if file is None:
                content = filing_service.download_url(provider, source_url)
            else:
                content = file.file.read(MAX_BYTES + 1)
            return filing_service.preview(db, company, content, provider, source_url, filing_date, period_end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class FilingConfirmation(BaseModel):
    token: str = Field(min_length=20, max_length=64)
    confirm: bool
    replace: bool = False


@router.post('/companies/{company_id}/filings/confirm')
def confirm_filing(company_id: int, body: FilingConfirmation):
    if not body.confirm:
        raise HTTPException(422, 'Review and confirm the extracted figures first.')
    try:
        with database.engine().begin() as db:
            company_or_404(db, company_id)
            return filing_service.save(db, company_id, body.token, body.replace)
    except filing_service.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/companies/{company_id}/import')
async def import_financials(company_id: int, file: UploadFile = File(...), replace: bool = False):
    with database.engine().connect() as db:
        if company_or_404(db, company_id)['is_demo']:
            raise HTTPException(400, 'Fictional demo companies cannot be modified. Add your own company.')
    content = await file.read(2_000_001)
    if len(content) > 2_000_000:
        raise HTTPException(413, 'CSV exceeds the 2 MB limit.')
    try:
        rows = parse_csv(content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    years = [row['financial_year'] for row in rows]
    f = schema.financials
    try:
        with database.engine().begin() as db:
            # Lock the company row so concurrent imports cannot bypass conflict checks.
            db.execute(select(schema.companies.c.id).where(schema.companies.c.id == company_id).with_for_update())
            existing = set(db.execute(select(f.c.financial_year)
                .where(f.c.company_id == company_id, f.c.financial_year.in_(years))).scalars())
            if existing and not replace:
                raise HTTPException(409, f'Years already exist: {", ".join(map(str, sorted(existing)))}. Enable replacement to overwrite them.')
            if existing:
                db.execute(delete(schema.filing_sources).where(schema.filing_sources.c.company_id == company_id,
                    schema.filing_sources.c.financial_year.in_(existing)))
                db.execute(delete(f).where(f.c.company_id == company_id, f.c.financial_year.in_(existing)))
            db.execute(insert(f), [dict(company_id=company_id, **row) for row in rows])
    except IntegrityError as exc:
        raise HTTPException(409, 'A concurrent import changed these years. Retry the import.') from exc
    return {'imported': len(rows)}


router.include_router(market.router)
router.include_router(statements_router)
router.include_router(discovery_router)
app.include_router(router)
dist = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'
if dist.is_dir():
    app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(dist / 'index.html', headers={'Cache-Control': 'no-cache'})
