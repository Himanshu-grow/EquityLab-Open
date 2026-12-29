"""Extract reviewed columns from hash-pinned annual result PDFs, never arbitrary uploads."""
from decimal import Decimal
from io import BytesIO
import re

from pypdf import PdfReader


def extract_pages(content, pages):
    pdf = PdfReader(BytesIO(content))
    return [[' '.join(line.split()) for line in pdf.pages[n-1].extract_text(
        extraction_mode='layout').splitlines() if line.strip()] for n in pages]


def annual_table(issuer, source, pages):
    """Each reviewed table ends with two audited annual columns after the quarters."""
    symbol = issuer['symbol']
    year = source['year']
    report = int(source['filing_date'][:4])
    unit = source['unit']
    income, balance, cash = pages
    header = ' '.join(income[:11]).lower()
    # Quarter audit labels can differ. Both annual columns must be explicitly audited.
    audits = re.findall(r'\b(?:unaudited|audited)\b', header)
    if (year not in (report, report-1) or str(year) not in header or str(report) not in header
            or not re.search(r'\bconsolidated\b', header) or audits[-2:] != ['audited', 'audited']
            or ('year' not in header and 'twelve months' not in header)):
        raise ValueError('Unsupported annual results layout.')
    # -2 for the statement year, -1 for its comparative year.
    column = -2 if year == report else -1
    evidence = {}

    def read(key, page, pattern, occurrence=0):
        matches = [line for line in page if re.search(pattern, line, re.I)]
        if len(matches) <= occurrence:
            raise ValueError(f'Missing issuer row for {key}.')
        row = matches[occurrence]
        cells = row.split()[-2:]
        raw = cells[column]
        if (not re.fullmatch(r'-|\(?[0-9][0-9,.]*[.,][0-9]{2}\)?', raw)
                or raw.startswith('(') != raw.endswith(')')):
            raise ValueError(f'Unexpected number layout for {key}.')
        evidence[key] = raw
        if raw == '-':
            return None
        digits = re.sub('[^0-9]', '', raw)
        # Axis FY24 prints whole lakhs with comma grouping. OCR varies punctuation.
        scale = {'lakh': 100, 'crore': 100, 'million': 1000}[unit]
        return Decimal(digits) * (-1 if raw.startswith('(') else 1) / scale

    def pair(key, page, pattern):
        parts = [read(key + str(n), page, pattern, n) for n in (0, 1)]
        return sum(parts) if None not in parts else None

    revenue = securities = debt = leases = None
    if symbol == 'GROWW':
        if 'billionbrains' not in header or 'inr millions' not in header:
            raise ValueError('Unexpected Groww issuer or units.')
        revenue = read('operations', income, '^Revenue from operations ')
        profit = read('owners', income, '^Shareholders of the Company ')
        equity = read('equity', balance, '^Total equity ')
        flow = read('cash', cash, '^Net cash used in operating activities')
        borrowings = pair('borrowings', balance, r'^ii\. Borrowings \(other')
        leases = pair('leases', balance, r'^iii\. Lease liabilities ')
        securities = pair('securities', balance, r'^i\. Debt securities ')
        if securities is not None and borrowings is not None:
            debt = securities + borrowings
    elif symbol == 'ITC':
        if 'tc limited' not in header or 'crores' not in header:
            raise ValueError('Unexpected ITC issuer or units.')
        revenue = read('operations', income, '^Revenue from opera *tions')
        profit = read('owners', income, '^Owners of the parent ')
        equity = read('equity', balance, '^Attributable to the owners of the parent ')
        flow = read('cash', cash, '^Net cash from operating activities')
        borrowings = pair('borrowings', balance, r'^\(i\) Borrowings ')
        leases = pair('leases', balance, r'^\(iii? *\) Lease liabilities ')
    elif symbol == 'AXISBANK':
        if 'axis bank limited group' not in header or ('lacs' if unit == 'lakh' else 'crores') not in header:
            raise ValueError('Unexpected Axis Bank issuer or units.')
        profit = read('owners', income, '^17. Consolidated Net Profit')
        capital = read('capital', balance, '^Capital [0-9]')
        reserves = read('reserves', balance, '^Reserves and Surplus ')
        equity = capital + reserves if None not in (capital, reserves) else None
        flow = read('cash', cash, '^Net cash flow generated')
        borrowings = read('borrowings', balance, '^Borrowings ')
    else:
        raise ValueError('No approved PDF layout.')
    if all(value is None for value in (revenue, profit, flow)):
        raise ValueError('No annual operating figures found.')
    values = dict(revenue=revenue, net_profit=profit, shareholders_equity=equity,
                  operating_cash_flow=flow, borrowings=borrowings, debt_securities=securities,
                  lease_liabilities=leases, total_debt=debt, market_capitalization=None)
    return dict(financial_year=year, period_start=f'{year-1}-04-01', period_end=f'{year}-03-31',
                entity_identifier=issuer['isin'], facts_used=evidence, warnings=[],
                values={k: float(v) if v is not None else None for k, v in values.items()})
