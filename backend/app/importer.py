import csv
import io
import math
import re

import pandas as pd

from .database import FIELDS

HEADERS = ('financial_year', *FIELDS)
NONNEGATIVE = {'revenue', 'total_debt', 'market_capitalization'}
TEMPLATE = ','.join(HEADERS) + '\n'


def parse_csv(content: bytes):
    """Validate the complete file before any database writes."""
    try:
        raw_rows = list(csv.reader(io.StringIO(content.decode('utf-8-sig')), strict=True))
        if not raw_rows or any(len(row) != len(HEADERS) for row in raw_rows if row):
            raise ValueError('Every CSV row must have the same number of columns as the template.')
        frame = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False,
                            encoding='utf-8-sig', skip_blank_lines=True)
    except (ValueError, UnicodeError, csv.Error, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise ValueError('Unable to read CSV. Use the UTF-8 template.') from exc
    if set(frame.columns) != set(HEADERS) or len(frame.columns) != len(HEADERS):
        raise ValueError('CSV columns must match the downloadable template.')
    if frame.empty or len(frame) > 500:
        raise ValueError('CSV must contain between 1 and 500 data rows.')
    rows, years = [], set()
    for index, item in frame.iterrows():
        line = index + 2
        year = item['financial_year'].strip()
        if not re.fullmatch(r'\d{4}', year) or not 1900 <= int(year) <= 2100:
            raise ValueError(f'Row {line}: financial_year must be a four-digit year (1900–2100).')
        year = int(year)
        if year in years:
            raise ValueError(f'Row {line}: duplicate financial year {year}.')
        years.add(year)
        row = {'financial_year': year}
        for field in FIELDS:
            value = item[field].strip()
            if not value:
                row[field] = None
                continue
            try:
                number = float(value)
            except ValueError as exc:
                raise ValueError(f'Row {line}: {field} must be numeric or blank.') from exc
            if not math.isfinite(number) or abs(number) > 1e15 or (field in NONNEGATIVE and number < 0):
                raise ValueError(f'Row {line}: invalid value for {field}.')
            row[field] = number
        rows.append(row)
    return rows
