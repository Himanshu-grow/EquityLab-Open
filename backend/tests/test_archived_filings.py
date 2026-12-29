"""Regression tests using archived exchange filings; provenance is in the fixture manifest."""
import hashlib
import json
from pathlib import Path

import pytest

from app.providers import PROVIDERS

FIXTURES = Path(__file__).parent / 'fixtures' / 'filings'
FILINGS = json.loads((FIXTURES / 'manifest.json').read_text(encoding='utf-8'))

# Consolidated FY25 figures in INR crore. Profit and equity are attributable to owners.
EXPECTED = {
    'TCS': (255324, 48553, 94756, 48908, 0),
    'ITC': (81612.78, 34746.63, 70030.05, 17627.04, 91.26),
    'INFY': (162990, 26713, 95818, 35694, 0),
}


@pytest.mark.parametrize('filing', FILINGS, ids=lambda f: f['symbol'])
def test_archived_annual_filing(filing):
    if not (FIXTURES / filing['file']).exists():
        pytest.skip('Optional private exchange filing fixture is not bundled')
    content = (FIXTURES / filing['file']).read_bytes()
    assert hashlib.sha256(content).hexdigest() == filing['sha256']
    result = PROVIDERS[filing['provider']].parse(content, filing['period_end'], filing['symbol'])
    assert result['period_start'] == '2024-04-01'
    assert result['financial_year'] == 2025
    values = result['values']
    fields = ('revenue', 'net_profit', 'shareholders_equity', 'operating_cash_flow', 'borrowings')
    assert [values[field] for field in fields] == pytest.approx(EXPECTED[filing['symbol']])
    for field in ('total_debt', 'debt_securities', 'lease_liabilities', 'market_capitalization'):
        assert values[field] is None
        assert any(field in warning for warning in result['warnings'])


def test_archived_filing_rejects_wrong_company():
    filing = FILINGS[0]
    if not (FIXTURES / filing['file']).exists():
        pytest.skip('Optional private exchange filing fixture is not bundled')
    with pytest.raises(ValueError, match='symbol'):
        PROVIDERS[filing['provider']].parse(
            (FIXTURES / filing['file']).read_bytes(), filing['period_end'], 'WRONG')
