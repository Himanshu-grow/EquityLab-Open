"""Read bounded spreadsheet tables. No formulas, macros or embedded links are executed."""
import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import re
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .reporting import SCALES, currencies, unit

MAX_FILE = 5_000_000
MAX_ROWS, MAX_COLS, MAX_CELLS = 5000, 256, 150_000
LABELS = {
    'revenue': ['revenue', 'revenues', 'revenue from operations', 'sales', 'net sales',
                'total revenue', 'operating revenue', 'turnover', 'net revenue', 'total revenues'],
    'operating_profit': ['operating income', 'operating profit', 'income from operations'],
    'net_profit': ['net income', 'net profit', 'net earnings', 'profit after tax', 'pat',
                   'profit for the year', 'profit loss for the year', 'net profit after tax', 'net income loss'],
    'total_assets': ['total assets'],
    'shareholders_equity': ['shareholders equity', 'shareholder equity', 'total shareholders equity',
                            'stockholders equity', 'total stockholders equity', 'equity', 'total equity',
                            'equity attributable to owners of the parent', 'net worth'],
    'cash_and_equivalents': ['cash and cash equivalents', 'cash and equivalents'],
    'operating_cash_flow': ['operating cash flow', 'cash from operating activities',
                            'cash flow from operations', 'cash flow from operating activities',
                            'net cash provided by operating activities', 'net cash from operating activities',
                            'net cash generated from operating activities', 'net cash used in operating activities',
                            'cash from operations', 'cash flows from operating activities', 'cfo'],
    'total_debt': ['total debt', 'total financial debt'],
    'borrowings': ['borrowings', 'total borrowings'],
    'lease_liabilities': ['lease liabilities', 'total lease liabilities'],
    'debt_securities': ['debt securities', 'total debt securities'],
    'capital_expenditure': ['capital expenditure', 'capital expenditures', 'capex', 'purchases of property plant and equipment'],
    'market_capitalization': ['market capitalization', 'market capitalisation', 'market cap'],
}
ALIASES = {alias: key for key, labels in LABELS.items() for alias in labels}
ALIASES.update({key.replace('_', ' '): key for key in LABELS})
BLANK = {'', '-', '—', '–', 'n/a', 'nil', 'null', 'na', 'n.m.', '..', 'not available'}
METADATA = {'company', 'company name', 'currency', 'scale', 'unit', 'units', 'scope', 'status',
            'pdf page', 'statement', 'review note', 'notes', 'source evidence', 'source evidence or review note'}
YEARS = {'financial year', 'year', 'fy', 'fiscal year', 'year ended', 'period end', 'fiscal year end'}
PERIOD = re.compile(r'\b(?:q[1-4]|[1-4]q|quarter(?:ly)?|ttm|ytd|half year|interim|[369] months?|forecast|estimates?)\b', re.I)


def norm(value):
    return re.sub(r'[\W_]+', ' ', str(value or '').casefold().replace("'", '').replace('’', '')
                  .replace('&', ' and ')).strip()


def year(value):
    if isinstance(value, date):
        return value.year if 1900 <= value.year <= 2100 else None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    s = str(value or '').strip()
    match = re.fullmatch(r'(?:(?:fy|fiscal year|year ended|financial year)[ .:-]*)?((?:19|20)\d\d|2100)(?:\s*[/–-]\s*(\d{2}|\d{4}))?', s, re.I)
    if match:
        start, end = match.groups()
        if end and not str(int(start)+1).endswith(end):
            return None
        return int(start) + bool(end)
    match = re.fullmatch(r'FY[ -]?(\d{2})', s, re.I)
    if match:
        return 2000 + int(match[1])
    if re.search(r'\d{4}', s):
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%b %Y', '%B %Y', '%b %d, %Y', '%d %b %Y'):
            try:
                return datetime.strptime(s, fmt).year
            except ValueError:
                pass
    return None


def amount(value, field):
    if value is None or str(value).strip().casefold() in BLANK:
        return None
    if isinstance(value, (date, bool)):
        raise ValueError('expected an amount')
    s = str(value).strip().replace('−', '-').replace('\u00a0', ' ')
    s = re.sub(r'^(?:[$₹£€¥]|Rs\.?)\s*', '', s)
    if s.startswith('(') and s.endswith(')'):
        s = '-' + s[1:-1].strip()
    if len(s) > 75:
        raise ValueError('oversize number')
    if isinstance(value, str) and not re.fullmatch(
            r'[+-]?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d+)?', s):
        raise ValueError('invalid grouping, percentage or text')
    try:
        n = Decimal(s.replace(',', ''))
    except InvalidOperation as e:
        raise ValueError('invalid number') from e
    if not n.is_finite() or (n < 0 and field in {'total_debt', 'borrowings', 'lease_liabilities',
                                               'debt_securities', 'total_assets', 'market_capitalization'}):
        raise ValueError('invalid sign or amount')
    return n


def read_tables(filename, data, warnings):
    ext = Path(filename).suffix.lower()
    if not data or len(data) > MAX_FILE or ext not in ('.xlsx', '.xls', '.csv', '.tsv'):
        raise ValueError('Choose a non-empty .xlsx, .xls, .csv or .tsv file up to 5 MB.')
    tables = []
    count = 0

    def append(title, rows):
        nonlocal count
        table = []
        for cells in rows:
            count += len(cells)
            if len(cells) > MAX_COLS or len(table) >= MAX_ROWS or count > MAX_CELLS:
                raise ValueError('Workbook exceeds 5,000 rows per sheet, 256 columns or 150,000 cells.')
            table.append(cells)
        tables.append((title, table))

    try:
        if ext in ('.csv', '.tsv'):
            text = data.decode('utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig')
            try:
                dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t')
            except csv.Error:
                dialect = csv.excel_tab if ext == '.tsv' else csv.excel
            append('Table', csv.reader(StringIO(text), dialect=dialect, strict=True))
        elif ext == '.xlsx':
            with ZipFile(BytesIO(data)) as z:
                entries = z.infolist()
                if (len(entries) > 512 or sum(e.file_size for e in entries) > 24_000_000
                        or any(e.flag_bits & 1 or e.filename.lower().endswith('vbaproject.bin') for e in entries)):
                    raise ValueError('Large, encrypted or macro-enabled workbooks are unsupported.')
                for entry in entries:
                    if entry.filename.startswith('xl/worksheets/') and entry.filename.endswith('.xml'):
                        xml = z.read(entry)
                        if re.search(rb'<(?:\w+:)?f(?:\s|>)', xml):
                            warnings.add('Formulas use saved results only. Recalculate in Excel first. Missing results stay blank.')
            book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
            try:
                if len(book.worksheets) > 24:
                    raise ValueError('Choose a workbook with at most 24 sheets.')
                for sheet in book.worksheets:
                    if sheet.sheet_state != 'visible':
                        continue
                    if (sheet.max_row or 0) > MAX_ROWS or (sheet.max_column or 0) > MAX_COLS:
                        raise ValueError('Worksheet dimensions exceed the supported limits.')
                    sheet.reset_dimensions()
                    append(sheet.title, sheet.iter_rows(values_only=True))
            finally:
                book.close()
        else:
            import xlrd
            book = xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True)
            try:
                if book.nsheets > 24:
                    raise ValueError('Choose a workbook with at most 24 sheets.')
                for i in range(book.nsheets):
                    sh = book.sheet_by_index(i)
                    if not sh.visibility:
                        append(sh.name, ([xlrd.xldate_as_datetime(cell.value, book.datemode)
                                          if cell.ctype == xlrd.XL_CELL_DATE else
                                          None if cell.ctype == xlrd.XL_CELL_ERROR else cell.value
                                          for cell in sh.row(r)] for r in range(sh.nrows)))
                warnings.add('Legacy Excel files use saved cell results. Check for stale formulas.')
            finally:
                book.release_resources()
    except ValueError as exc:
        if str(exc).startswith(('Worksheet ', 'Workbook ', 'Choose ', 'Large,')):
            raise
        raise ValueError('Invalid workbook or CSV encoding. Save as Excel or UTF-8 CSV.') from None
    except Exception:
        raise ValueError('Unable to read the spreadsheet. Check the format and remove encryption.') from None
    return tables


def scale_hints(value):
    tokens = norm(value).split()
    names = {'unit': 'units', 'thousand': 'thousands', 'lakh': 'lakhs', 'lac': 'lakhs',
             'crore': 'crores', 'cr': 'crores', 'million': 'millions', 'mn': 'millions',
             'billion': 'billions', 'bn': 'billions'}
    return {scale for token in tokens if (scale := names.get(token, token)) in SCALES}


def currency_hints(value):
    s = str(value or '').upper()
    s = re.sub(r'\bALL (?:AMOUNTS?|FIGURES?|VALUES?)\b', '', s)
    found = {x for x in re.findall(r'\b[A-Z]{3}\b', s) if x in currencies()}
    for symbol, code in [('₹', 'INR'), ('€', 'EUR'), ('US$', 'USD')]:
        if symbol in s:
            found.add(code)
    return found


def parse_sheet(filename, content, currency='', scale='', mappings=None):
    """Extract annual values across repeated blocks or year-per-row tables."""
    warnings, seen_currencies, seen_scales, scopes, companies = set(), set(), set(), set(), set()
    unknown, facts = set(), {}
    custom = {norm(k): v for k, v in (mappings or {}).items() if v in LABELS and norm(k)}
    provider = 'CSV' if filename.lower().endswith(('.csv', '.tsv')) else 'Excel'
    tables = read_tables(filename, content, warnings)
    digest = sha256(content).hexdigest()

    def context(text):
        s = norm(text)
        if 'standalone' in s or 'non consolidated' in s:
            scopes.add('Standalone')
        elif 'consolidated' in s:
            scopes.add('Consolidated')
        if 'unreviewed' in s:
            warnings.add('The workbook marks comparison years as unreviewed. Check them before saving.')

    def record(field, yr, raw, col):
        if not yr or not field or not 1900 <= yr <= 2100:
            return
        loc = f'{title}!{get_column_letter(col+1)}{line}'
        try:
            number = amount(raw, field)
        except ValueError as exc:
            warnings.add(f'{loc} was skipped ({exc}).')
            return
        if number is None:
            return
        for symbol, code in [('₹', 'INR'), ('€', 'EUR')]:
            if symbol in str(raw):
                seen_currencies.add(code)
        if '$' in str(raw):
            warnings.add('Check the currency code for amounts using a dollar sign.')
        prior = facts.setdefault(yr, {}).get(field)
        if prior and number != prior[0]:
            raise ValueError(f'Conflicting {field.replace("_", " ")} for FY {yr} at {prior[1]} and {loc}. Separate the statements.')
        facts[yr][field] = (number, loc)

    def metric(label):
        key = norm(label)
        return ALIASES.get(key) or custom.get(key)

    for title, rows in tables:
        if PERIOD.search(title):
            warnings.add(f'Skipped interim or forecast sheet {title}.')
            continue
        context(title)
        mode, label_col, columns, metadata = '', 0, {}, {}
        for line, row in enumerate(rows, 1):
            cells = {i: v for i, v in enumerate(row) if v is not None and str(v).strip()}
            if not cells:
                continue
            keys = {i: norm(v) for i, v in cells.items()}
            first = min(cells)
            if isinstance(cells[first], str) and PERIOD.search(cells[first]):
                warnings.add(f'Skipped interim or forecast data in {title}.')
                mode = ''
                continue
            periods = {i: y for i, v in cells.items() if (y := year(v)) and 1900 <= y <= 2100}
            if not periods and any(PERIOD.search(str(v)) for v in cells.values()) and keys[first] in (
                    'metric', 'particulars', 'item', 'description', 'account'):
                mode = ''
                warnings.add(f'Skipped interim or forecast columns in {title}.')
                continue
            year_col = next((i for i, key in keys.items() if key in YEARS), None)
            if year_col is not None and not periods:
                mode, label_col = 'rows', year_col
                if set(keys.values()) == {'financial year', 'revenue', 'net profit', 'total debt',
                                         'shareholders equity', 'operating cash flow', 'market capitalization'}:
                    if not currency:
                        currency = 'INR'
                    if not scale:
                        scale = unit(currency)
                columns = {i: metric(v) for i, v in cells.items() if metric(v)}
                metadata = {k: i for i, k in keys.items() if k in METADATA}
                unknown.update(str(v)[:80] for i, v in cells.items()
                               if i != label_col and i not in columns and i not in metadata.values())
                continue
            if (periods and not metric(cells[first]) and not (mode == 'rows' and label_col in periods)
                    and (not mode or first in periods or keys[first] in YEARS
                         or keys[first] in ('metric', 'particulars', 'item', 'description', 'account'))
                    and (len(periods) >= 2 or any(k in ('metric', 'particulars', 'item', 'description', 'account')
                                                 or k in YEARS for k in keys.values())
                         or len(cells) == 1 or any(str(cells[i]).upper().startswith('FY') for i in periods))):
                mode, columns = 'columns', periods
                label_col = next((i for i, key in keys.items() if key in
                                  ('metric', 'particulars', 'item', 'description', 'account')), max(0, min(periods)-1))
                metadata = {k: i for i, k in keys.items() if k in METADATA}
                continue
            if not mode or len(cells) == 1:
                for v in cells.values():
                    context(v)
                    if scale_hints(v) or len(str(v)) <= 3:
                        seen_scales.update(scale_hints(v))
                        seen_currencies.update(currency_hints(v))
                    if isinstance(v, str) and re.search(r'\b(?:corporation|inc|limited|ltd|plc|corp|gmbh|ag)\.?$', v.strip(), re.I):
                        companies.add(v.strip()[:120])
                if not mode:
                    continue
            meta = {k: str(cells[i]).strip() for k, i in metadata.items() if i in cells}
            if meta.get('status') and norm(meta['status']) not in ('extracted', 'reviewed', 'verified', 'confirmed', 'audited', 'ok', 'reported'):
                warnings.add(f'{title} row {line} · {str(cells.get(label_col, ""))[:50]} skipped ({meta["status"][:36]}).')
                continue
            if meta.get('currency'):
                codes = currency_hints(meta['currency'])
                if len(codes) != 1:
                    raise ValueError(f'Check the currency in {title} row {line}.')
                seen_currencies.update(codes)
            for k in ('scale', 'units', 'unit'):
                if meta.get(k):
                    hints = scale_hints(meta[k])
                    if not hints:
                        raise ValueError(f'Check the reporting units in {title} row {line}.')
                    seen_scales.update(hints)
                    seen_currencies.update(currency_hints(meta[k]))
            if meta.get('company') or meta.get('company name'):
                companies.add((meta.get('company') or meta['company name'])[:120])
            context(meta.get('scope'))
            if mode == 'columns':
                label = cells.get(label_col)
                field = metric(label)
                if not field and isinstance(label, str) and any(i in cells for i in columns):
                    unknown.add(label[:80])
                for i, yr in columns.items():
                    record(field, yr, cells.get(i), i)
            elif mode == 'rows':
                for i, field in columns.items():
                    record(field, year(cells.get(label_col)), cells.get(i), i)
    if any(len(s) > 1 for s in (seen_currencies, seen_scales, scopes, {norm(c) for c in companies})):
        raise ValueError('Mixed companies, scopes, currencies or scales. Import one consistent statement at a time.')
    if len(facts) > 60:
        raise ValueError('Select at most 60 annual periods.')
    if len(warnings) > 60:
        raise ValueError('Too many invalid or flagged rows. Review the file before importing.')
    currency = currency.strip().upper()
    detected = next(iter(seen_currencies), '')
    basis = next(iter(seen_scales), '')
    if (detected and currency and detected != currency) or (basis and scale and basis != scale):
        raise ValueError('The chosen currency or scale conflicts with the statement.')
    code = detected or currency
    scale = basis or scale
    if (code and code not in currencies()) or (scale and scale not in SCALES):
        raise ValueError('Check the ISO currency code or amount scale.')
    if not facts and not unknown:
        raise ValueError('No annual data found. Use fiscal years in a header row or a Year column.')
    if not detected:
        warnings.add('The file does not identify its currency. Verify the selected currency.')
    if not basis:
        warnings.add('The file does not identify its scale. Verify the selected units.')
    result = dict(currency=code, scale=scale, company=next(iter(companies), ''),
                  scope=next(iter(scopes), 'Unspecified'), warnings=sorted(warnings),
                  unmapped=sorted(unknown)[:50], rows=[])
    if not facts or not code or not scale:
        return result
    for yr, fields in sorted(facts.items(), reverse=True):
        numbers = {k: v[0] * SCALES[scale] / SCALES[unit(code)] for k, v in fields.items()}
        if any(abs(v) > Decimal('1e15') for v in numbers.values()):
            raise ValueError('Amount outside the supported range. Check the reporting scale.')
        result['rows'].append(dict(financial_year=yr, provider=provider, filename=Path(filename).name[:160],
            source_url='', filing_date='', period_start='', period_end='', entity_identifier=result['company'],
            sha256=digest, scope=result['scope'], currency=code, scale=scale,
            facts_used={k: v[1] for k, v in fields.items()}, values={k: float(v) for k, v in numbers.items()}))
    return result
