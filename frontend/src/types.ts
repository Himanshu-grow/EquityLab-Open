export interface Company {
  id: number;
  name: string;
  symbol: string;
  sector: string;
  currency: string;
  exchange: string;
  sec_cik?: string | null;
  is_demo: number;
  latest_year?: number | null;
}

export interface Financial {
  financial_year: number;
  revenue: number | null;
  total_assets: number | null;
  operating_profit: number | null;
  capital_expenditure: number | null;
  cash_and_equivalents: number | null;
  net_profit: number | null;
  total_debt: number | null;
  shareholders_equity: number | null;
  operating_cash_flow: number | null;
  market_capitalization: number | null;
  lease_liabilities: number | null;
  borrowings: number | null;
  debt_securities: number | null;
  net_profit_margin: number | null;
  revenue_growth: number | null;
  profit_growth: number | null;
  debt_to_equity: number | null;
  return_on_equity: number | null;
  pe_ratio: number | null;
  source?: {
    provider: string; source_url: string; filing_date: string; period_start: string;
    period_end: string; retrieved_at: string; sha256: string;
    archive_url?: string; pages?: number[]; audit?: string; legacy?: boolean;
    filename?: string; scope?: string; form?: string; taxonomy?: string; instance_url?: string;
  };
}

export interface Detail { company: Company; history: Financial[] }
