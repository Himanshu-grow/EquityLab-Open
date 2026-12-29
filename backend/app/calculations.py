"""Financial metrics. None represents unavailable or invalid inputs."""
import math


def ratio(numerator, denominator, scale=1.0):
    if numerator is None or denominator is None or denominator <= 0:
        return None
    value = numerator / denominator * scale
    return value if math.isfinite(value) else None


def growth(current, previous):
    if current is None or previous is None or previous <= 0:
        return None
    return ratio(current - previous, previous, 100)


def calculate_history(records):
    """Calculate metrics using only the immediately preceding financial year."""
    by_year = {row['financial_year']: row for row in records}
    result = []
    for year, row in sorted(by_year.items()):
        prev = by_year.get(year - 1, {})
        equity = row.get('shareholders_equity')
        prior_equity = prev.get('shareholders_equity')
        average_equity = ((equity / 2 + prior_equity / 2)
                          if equity is not None and prior_equity is not None
                          and equity > 0 and prior_equity > 0 else None)
        debt = row.get('total_debt')
        cap = row.get('market_capitalization')
        result.append({**row, 'net_profit_margin': ratio(row.get('net_profit'), row.get('revenue'), 100),
                       'revenue_growth': growth(row.get('revenue'), prev.get('revenue')),
                       'profit_growth': growth(row.get('net_profit'), prev.get('net_profit')),
                       'debt_to_equity': ratio(debt, equity) if debt is not None and debt >= 0 else None,
                       'return_on_equity': ratio(row.get('net_profit'), average_equity, 100),
                       'pe_ratio': ratio(cap, row.get('net_profit')) if cap is not None and cap > 0 else None})
    return result
