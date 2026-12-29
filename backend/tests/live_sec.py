"""Opt-in EDGAR checks. Only the SEC contact is sent. Local uploads stay local."""
import os
from pathlib import Path

import pytest

from app.providers import sec
from app.sheets import parse_sheet


@pytest.mark.skipif(not sec.agent(), reason='Configure an identifying SEC_USER_AGENT first')
def test_nvidia_filing():
    nvidia = next(r for r in sec.search('NVDA') if r['symbol'] == 'NVDA')
    assert nvidia['cik'] == '0001045810'
    report = sec.preview(nvidia['cik'], nvidia['symbol'], nvidia['exchange'], 'USD')
    row = next(r for r in report['rows'] if r['period_end'] == '2025-01-26')
    assert row['values']['revenue'] == 130497
    assert row['values']['net_profit'] == 72880
    assert row['values']['operating_cash_flow'] == 64089


@pytest.mark.skipif(not sec.agent() or not os.getenv('NVDA_WORKBOOK') or not os.getenv('NVDA_CSV'),
                    reason='Optional local FY2025 NVIDIA reference files')
def test_local_file_reconciliation():
    report = sec.preview('0001045810', 'NVDA', 'NASDAQ', 'USD')
    figures = {r['financial_year']: r['values'] for r in report['rows']}
    inputs = []
    for variable in ('NVDA_WORKBOOK', 'NVDA_CSV'):
        path = Path(os.environ[variable])
        data = parse_sheet(path.name, path.read_bytes())
        assert data['currency'] == 'USD' and data['scale'] == 'millions'
        results = {r['financial_year']: r['values'] for r in data['rows']}
        assert set(results) == {2023, 2024, 2025}
        assert sum(len(row) for row in results.values()) == 18
        for year, row in results.items():
            assert all(figures[year][key] == n for key, n in row.items())
            assert 'total_debt' not in row and 'capital_expenditure' not in row
        inputs.append(results)
    assert inputs[0] == inputs[1]


@pytest.mark.skipif(not sec.agent(), reason='Configure an identifying SEC_USER_AGENT first')
def test_infosys_filing():
    listing = next(r for r in sec.search('INFY') if r['symbol'] == 'INFY')
    assert listing['cik'] == '0001067491'
    report = sec.preview(listing['cik'], listing['symbol'], listing['exchange'], 'USD')
    row = next(r for r in report['rows'] if r['period_end'] == '2026-03-31')
    assert row['values']['revenue'] == 20158
    assert row['values']['net_profit'] == 3313
