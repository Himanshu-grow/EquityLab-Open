import pytest

from app.calculations import calculate_history, growth, ratio


def test_metrics_use_previous_consecutive_year_and_average_equity():
    rows = [
        dict(financial_year=2024, revenue=100, net_profit=10, shareholders_equity=40,
             total_debt=12, market_capitalization=150),
        dict(financial_year=2025, revenue=120, net_profit=15, shareholders_equity=60,
             total_debt=18, market_capitalization=240),
    ]
    first, latest = calculate_history(rows)
    assert first['return_on_equity'] is None
    assert first['revenue_growth'] is None
    assert latest['net_profit_margin'] == pytest.approx(12.5)
    assert latest['revenue_growth'] == pytest.approx(20)
    assert latest['profit_growth'] == pytest.approx(50)
    assert latest['debt_to_equity'] == pytest.approx(0.3)
    assert latest['return_on_equity'] == pytest.approx(30)
    assert latest['pe_ratio'] == pytest.approx(16)


@pytest.mark.parametrize('denominator', [None, 0, -1])
def test_invalid_denominators_are_unavailable(denominator):
    assert ratio(10, denominator) is None
    assert growth(10, denominator) is None


def test_missing_year_and_invalid_equity_do_not_create_metrics():
    rows = calculate_history([
        dict(financial_year=2022, revenue=100, net_profit=10, shareholders_equity=-10),
        dict(financial_year=2024, revenue=None, net_profit=-5, shareholders_equity=20,
             total_debt=None, market_capitalization=100),
    ])
    latest = rows[-1]
    for key in ('net_profit_margin', 'revenue_growth', 'profit_growth', 'debt_to_equity',
                'return_on_equity', 'pe_ratio'):
        assert latest[key] is None


def test_zero_debt_and_loss_margin_are_valid():
    latest = calculate_history([dict(financial_year=2025, revenue=100, net_profit=-10,
                                     total_debt=0, shareholders_equity=50, market_capitalization=100)])[0]
    assert latest['debt_to_equity'] == 0
    assert latest['net_profit_margin'] == -10
    assert latest['pe_ratio'] is None


def test_nonfinite_ratio_is_unavailable():
    assert ratio(float('inf'), 1) is None
