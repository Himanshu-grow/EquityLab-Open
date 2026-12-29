# International statements and file imports

## Workflow

**Import → Excel or CSV** opens the annual statement reader. Choose a new company or a saved destination. Pick a file and choose **Preview figures**. The reader looks for period headers, currencies, scales, scope, review flags and financial labels. Supply any missing units and preview again. Use **additional labels** to assign a recognized financial concept to a nonstandard row or column, or leave that item out. Hover over a value to see the source cell or SEC concept.

Review the statement, select years and confirm the company. If you are creating a company, enter the symbol, exchange or market code and sector. A new company and its history are saved together. A failed save rolls back both. Previously saved years are unchecked. Selecting one shows the current figures and requires separate confirmation to replace **the whole year**, including clearing values missing from the incoming statement. The old source snapshot is retained for earlier filing imports. A changed record or expired preview requires another preview.

**Add company → Enter manually** works without SEC registration. For a private company you can use a local identifier and PRIVATE as the market. An Indian listing uses IN, NSE or BSE and its original symbol. Other market codes produce a qualified symbol such as NVDA@NASDAQ. The complete identifier is limited to 24 characters. The app retains the existing Indian price provider and NSE/BSE discovery and XBRL routes. These routes do not supply international prices.

Currency is the financial reporting currency. INR values use crore. Other supported ISO currencies use millions. The input scale can be units, thousands, lakhs, millions, crores or billions. To normalize an amount, multiply by its source scale and divide by 10,000,000 for INR or 1,000,000 otherwise. The application performs **no FX conversion**. Compare identifies each company’s units. Use a separate listing for statements in a different currency, including ADRs. A company’s history must stay in one currency.

## File support

- Up to 5 MB per .xlsx, .xls, UTF-8 or UTF-16 CSV or TSV file. Limits include 24 worksheets, 5,000 rows per sheet, 256 columns, 150,000 cells and 60 financial years. The original strict CSV API remains available separately.
- Annual columns may use headings such as FY 2025, 2024-25, 2025 or a dated year end. For vertical data use a Year, Fiscal year or Financial year column with the measures in the header. Repeated headings and multiple visible statement sheets are supported. Each input should cover one company, scope, currency and scale.
- Supported values include revenue, operating profit, net profit, assets, equity, cash and equivalents, operating cash flow, capital expenditure, borrowings, debt securities, lease liabilities, total debt and market capitalization. Rows without enough evidence are skipped. No debt total is inferred from a single component. A dash, missing cell or unverified row never becomes a zero. Parentheses denote negative values.
- Most common English captions are recognized. Unknown numeric rows can be mapped before confirming. The reader uses actual cells, not numbers embedded in review notes. It does not interpret charts, scans, pivot layouts, embedded documents, merged multi-level periods or every locale’s decimal conventions. Quarterly and forecast labels are filtered where recognizable. Verify the annual scope, especially when only dates are present. Separate mixed or conflicting statements first.
- The Excel readers do not run macros, recalculate formulas or follow workbook links. Save a recalculated workbook first. Missing cached formula values may appear as blanks. The service rejects encrypted or macro-enabled OOXML files and limits expanded archive size. Upload only trusted local files.
- Original workbooks are not sent to an outside service or retained as application files. The server keeps a temporary preview of parsed data and source references for 15 minutes, purged on subsequent previews. Confirmation retains the file name, digest, cell references, reporting metadata, warnings and values. Unknown filing dates and exact period boundaries stay unspecified.

## Optional SEC connection

The [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) require no API key. Follow [SEC fair access and identification guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data). Set the server variable `SEC_USER_AGENT` to the app name and a real contact email, for example `EquityLab/1.0 contact@example.org` with your own address. Keep the actual value in the untracked backend environment or Render’s Environment settings. This contact is sent in the HTTP User-Agent to SEC endpoints only. No email account permissions are needed. When unset, the SEC panel explains the missing setting and file imports still work.

Choose **Import → SEC filings**, type the US symbol, name or CIK, and select the correct listing. EquityLab checks the directory against SEC submissions and keeps the CIK with the company. It reads up to five recent annual reporting periods in 10-K, 20-F or 40-F filings and amendments. It matches accession, filing date, form, end date and currency. Duration facts must cover 350–380 days. Instant facts must match the same year end. An ambiguous value is omitted. The most recently filed version for a period is considered first. A reporting period with inadequate structured data is skipped.

The provider first checks SEC Company Facts. If the latest inline filing lacks matching annual duration facts, it looks for one extracted XML instance explicitly linked from that filing’s SEC index. It excludes dimensions, non-monetary units and mismatched CIKs. XBRL is parsed with DTDs, entities and external references forbidden. Unsupported custom tags and some financial-sector disclosures will remain blank. There is no arbitrary URL fetch, exchange scraping or automatic assumption that every SEC-listed issuer has usable facts.

Requests go to fixed SEC endpoints. The single-process client spaces requests by at least half a second, caches the ticker directory for a day and parsed statements for 15 minutes and pauses for ten minutes after a 403 or 429. Keep the current single-worker deployment or coordinate rate limits across workers. Render may have different network access from a local machine.

## Verification

| Check | Result |
| --- | --- |
| [NVIDIA FY2025 10-K](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000023/nvda-20250126.htm) | All 18 populated figures in each supplied FY2023–25 Excel and CSV statement matched SEC data. FY2025 revenue was 130,497, operating profit 81,453, net profit 72,880 and operating cash flow 64,089 in USD millions. Flagged debt and capital expenditure were omitted. |
| [Infosys FY2026 20-F](https://www.sec.gov/Archives/edgar/data/1067491/000119312526270520/infy-20260331.htm) | Five years in USD. The [filing index](https://www.sec.gov/Archives/edgar/data/1067491/000119312526270520/0001193125-26-270520-index.htm) supplied the XML link when FY2026 was absent from the Company Facts response. FY2026 revenue was 20,158 and profit attributable to owners was 3,313 in USD millions. The domestic INR record remains separate. |
| [ICICI Bank FY2026 filing index](https://www.sec.gov/Archives/edgar/data/1103838/000095010326010820/0000950103-26-010820-index.htm) | SEC directory and submissions matched IBN, CIK 0001103838. Company Facts returned HTTP 404. Use the Indian ICICIBANK source or a reviewed file. |

From `backend`, run `python -m pytest -q` for deterministic cases and repeat with a disposable PostgreSQL `TEST_DATABASE_URL`. Run `python -m pytest -q tests/live_sec.py` with the contact configured for network checks. Set `NVDA_WORKBOOK` and `NVDA_CSV` to the two local FY2025 sample paths for the optional 18-value comparison. Files stay outside the repository. The SEC checks ran locally with real data. GitHub CI has no SEC dependency.

## Deployment

Back up PostgreSQL before upgrading. Migration 0005 adds currency and market defaults for legacy Indian companies, optional SEC CIK, four nullable financial fields and a table for statement previews. It performs no currency conversion and leaves existing data in place. The existing Docker build installs openpyxl, xlrd and pycountry. No new paid service or broker connection is required. Set the optional SEC contact in Render for the release. After approval and merge, check sign-in, one legacy INR history, file preview, SEC search and PDF units on the deployed origin. Retain the additive migration on application rollback.
