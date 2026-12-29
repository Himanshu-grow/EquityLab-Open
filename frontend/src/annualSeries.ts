import type { Financial } from './types';

export function annualSeries(history: Financial[]): Partial<Financial>[] {
  if (!history.length) return [];
  const byYear = new Map(history.map(row => [row.financial_year, row]));
  const first = history[0].financial_year;
  const last = history[history.length - 1].financial_year;
  return Array.from({ length: last - first + 1 }, (_, index) => {
    const year = first + index;
    return byYear.get(year) ?? { financial_year: year, revenue: null, net_profit: null };
  });
}
