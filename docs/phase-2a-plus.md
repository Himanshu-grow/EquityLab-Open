# Annual filing discovery and synchronization

## What the owner can do

1. Sign in and search **Home** for Infosys, INFY, 500209 or INE009A01021. **Add company** shows the full directory without a search.
2. Confirm the company name and identifiers in the result. **Add & sync** creates the company, downloads its indexed documents, saves verified years and opens Research. Opening a previously saved company is read-only.
3. Review the years, errors, annual history and filing links. **Sync missing years** retries gaps. An indexed year on file can come from a previous CSV or manual filing. Sync skips an entire saved year, even if individual fields are blank.
4. Use **Upload XBRL** for a missing or revised filing. For other companies choose **Add company → Enter company manually** first. The existing [Phase 2A preview and confirmation](phase-2a.md) still governs manual imports and replacements. Automatic PDF extraction is limited to reviewed layouts. There is no arbitrary PDF upload.

No price token or financial input is required for discovery. The app uses a reviewed document index, not a live exchange search service. Coverage beyond the list below, new filings and reissued statements require an index update. There is no scheduled polling or unattended replacement.

## Coverage at review

The directory has 32 annual records across 28 distinct documents. FY refers to the year ending March 31. Each row has one preferred document. Comparative years keep the date and provenance of the report containing that column.

| NSE | BSE | ISIN | Financial years | Source |
| --- | --- | --- | --- | --- |
| INFY | 500209 | INE009A01021 | 2022–26 | Archived NSE, BSE XBRL |
| TCS | 532540 | INE467B01029 | 2022–26 | Archived NSE, BSE XBRL |
| ITC | 500875 | INE154A01025 | 2022–26 | Issuer PDFs for 2022–24, archived NSE XBRL thereafter |
| GROWW | 544603 | INE0HOQ01053 | 2025–26 | Billionbrains Garage Ventures FY2026 consolidated results |
| AXISBANK | 532215 | INE238A01034 | 2023–26 | Axis Bank FY2024 and FY2026 consolidated results |
| HDFCBANK | 500180 | INE040A01034 | 2024–26 | Archived NSE, BSE XBRL |
| ICICIBANK | 532174 | INE090A01021 | 2024–26 | Archived NSE, BSE XBRL |
| LT | 500510 | INE018A01030 | 2026 | Archived NSE XBRL |
| RELIANCE | 500325 | INE002A01018 | 2023–26 | Archived NSE, BSE XBRL |

### Sources and access

- [NSE financial results](https://www.nseindia.com/companies-listing/corporate-filings-financial-results) and [BSE results](https://www.bseindia.com/corporates/Comp_Resultsnew.aspx) provide original filing references for people to review. [NSE terms](https://www.nseindia.com/static/nse-terms-of-use) restrict automated collection. No documented free BSE discovery API was verified for this deployment. Automatic sync never calls either exchange, imitates a browser, replays session cookies, circumvents a challenge or uses undocumented APIs. The existing manual filing workflow is separate.
- The index references 23 exchange XML documents preserved in two third-party public archives at fixed Git commits, [Jayadityas](https://github.com/Jayadityas/Financial-results-extraction-using-NSE-BSE-APIs/tree/80a93617604a043936c03d1fca88aef558fdacca) and [ankeetydv-fin](https://github.com/ankeetydv-fin/NSE_XBRL_parser/tree/b20a9e13fef8f804685b7d7c2278595b1b9a002e). The UI links to both the exchange locator and the exact archive. An archive hash proves consistency with the reviewed copy. It does not independently authenticate the exchange or establish that no revision exists. Filing dates reflect archive metadata or the dated exchange filename. See [notices](../backend/app/discovery/NOTICE.txt). The repository software licenses do not establish rights to redistribute underlying filings. This is a private personal research workflow.
- Five PDFs come directly from issuer websites. [Groww FY2026](https://resources.groww.in/web-assets/media-library/2026/4/Q4%20FY26%20Financial%20Results.pdf), [ITC FY2024](https://itcportal.com/content/dam/itc-corporate/pdfs/press-release/2024/ITC-Financial-Result-Q4-FY2024-cfs.pdf), [ITC FY2023](https://itcportal.com/content/dam/itc-corporate/press-release/itc-financial-result-q4-fy2023-cfs.pdf), [Axis FY2026](https://www.axis.bank.in/docs/default-source/shareholders/financial-results-and-other-information/quarterly-result/2025-2026/audited-financial-results-for-the-quarter-ended-31st-march-2026.pdf) and [Axis FY2024](https://www.axis.bank.in/docs/default-source/shareholders/financial-results-and-other-information/corporate-announcements/intimation-to-stock-exchanges-related-to-material-events/financial-results-for-the-quarter-and-year-ended-march-31-2024---24-04-2024.pdf) supply the reviewed annual columns. The stored date is the document release date. Public availability and future downloads are not guaranteed.

## Implementation

The authenticated API adds three operations under the existing same-origin and session controls.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/issuers?q=...` | Search by legal name, symbol, BSE code or ISIN. No outbound calls. |
| POST | `/api/issuers/sync` | Validate symbol, ISIN, BSE code and the existing company ID if linking. Return per-year outcomes. |
| GET | `/api/companies/{id}/fundamentals` | Read the listing, indexed periods and last sync results. |

- [Directory](../backend/app/discovery/directory.json) contains identities, dates, links, fingerprints and PDF layout references. Financial values are extracted from the retrieved bytes. Test fixtures never serve production requests.
- [Retrieval](../backend/app/discovery/check_sources.py) accepts only reviewed HTTPS origins, rejects redirects, uses a ten-second socket timeout and a 5 MB limit per file. A SHA-256 match is mandatory before parsing. A possible LF to CRLF checkout difference is accepted only when reconstruction exactly matches the reviewed digest.
- [Annual selection](../backend/app/discovery/annual.py) selects up to five distinct years. Duplicate dates require review. A document shared between two years is downloaded once per run. Errors are isolated by year. If everything fails, the company remains available with errors, retry and upload controls.
- [XBRL](../backend/app/providers/xbrl.py) reuses the secure Phase 2A parser, full-year context checks and INR unit conversion. Automatic ingestion also checks identifiers, reporting entity and explicit audited consolidated labels. A March quarter package alone is insufficient. Some older NSE exports have broken duration contexts. Only pinned legacy files with independent April–March dates on the annual column plus matching fiscal dates, yearly flag and issuer are eligible. Missing balance sheet instants stay blank. ICICI and HDFC FY2022–23 were excluded for insufficient evidence.
- [Issuer tables](../backend/app/discovery/issuer_pdf.py) reads only reviewed pages using pypdf. The two trailing audited year columns are separated from the quarter columns. INR millions are divided by 10, integer lakhs by 100 and crore amounts retain their scale. Parentheses retain the negative sign. A missing value or dash is null. The Axis FY2024 table has irregular digit grouping in its lakhs text layer.
- [Persistence](../backend/app/discovery/__init__.py) checks existing years before fetching and checks them again under a company lock before saving. The existing unique company/year key prevents duplicate writes. Simultaneous first requests may both perform network reads. Price history and filing identities must agree on the ISIN in both directions. No locks or open database connections are held over document downloads.
- Migration `0004` adds `issuer_links` for identity, last check time and per-year outcomes. Annual records and provenance reuse `financials`, `filing_imports` and `filing_sources`. Snapshots include the source, actual retrieval location, document hash, UTC retrieval time, report dates, annual scope, original facts or raw PDF cells and normalized figures. Existing rows are untouched. Deleting a company also deletes the link.

## Comparison with published results

Amounts below are INR crore. These are selected checks against annual consolidated statements, not a certification of every field. The opt-in live tests assert these controls after a real download through the application. For issuer PDFs the independent check is a reading of the same primary tables. For exchange XBRL the comparison uses separately published company reports.

| Official reference | Compared figures |
| --- | --- |
| [Infosys annual report, p. 16](https://www.infosys.com/investors/reports-filings/annual-report/annual/documents/infosys-ar-26.pdf#page=16) | FY2022–26 revenue 121641, 146767, 153670, 162990, 178650. Owners’ profit 22110, 24095, 26233, 26713, 29440. |
| [TCS FY2026, p. 9](https://www.tcs.com/content/dam/tcs/pdf/discover-tcs/investor-relations/corporate-actions/2025-26/financial-results-qr-mar-31-2026.pdf#page=9) | Revenue 267021, owners’ profit 49210. |
| [ITC FY2026, pp. 10, 13–14](https://itcportal.com/content/dam/itc-corporate/stock-exchange-/2026/lodr-21may26c.pdf#page=10) | Revenue 89913.33, owners’ profit 20689.47, operating cash flow 18464.31, borrowings 2186.22. The FY2025 profit includes discontinued operations. |
| [Groww FY2026, pp. 8–10](https://resources.groww.in/web-assets/media-library/2026/4/Q4%20FY26%20Financial%20Results.pdf#page=8) | Revenue 4644.579, profit 2083, equity 9651.355, operating cash flow −20.603, borrowings 92.619 and leases 68.214. FY2025 debt 544.364. FY2026 has a dash for non-current debt securities, so total debt stays blank. |
| [Axis FY2026, pp. 7–10](https://www.axis.bank.in/docs/default-source/shareholders/financial-results-and-other-information/quarterly-result/2025-2026/audited-financial-results-for-the-quarter-ended-31st-march-2026.pdf#page=7) | Consolidated profit 26384.85, operating cash flow −8636.71 and borrowings 280510.62. The FY2024 result in lakhs converts to profit of 26386.20 crore. |
| [Reliance FY2023 results](https://www.ril.com/sites/default/files/2023-06/IE_FE_April.pdf#page=2) and [FY2024 report, p. 133](https://www.ril.com/sites/default/files/2024-08/RIL_ANNUALREPORT_2023-24.pdf#page=133) | FY2024 revenue 914472 and owners’ profit 69621. FY2023 retains the originally reported 892944 in revenue. The later comparative is 891311. Treat growth across this change with caution. |

Net profit uses profit attributable to owners when available. Bank profit is after minority interests and share of associates. Bank equity requires capital plus reserves and surplus. Bank total income is not operating revenue. Debt requires both borrowings and debt securities. Leases are separate. Missing components never default to zero. The existing ratio engine still requires valid inputs and consecutive years. Original numeric zeros survive. Market capitalization and P/E normally remain blank after a filing-only sync. [Calculation details](../README.md) and [price history](phase-2b.md) remain separate.

## Reproduce and update

From `backend` after installing requirements-dev.txt, run the following against disposable test storage. Set `TEST_DATABASE_URL` only to a dedicated local PostgreSQL test database. Never use a production connection for tests.

```sh
python -m pytest -q
python -m pytest -s -q tests/live_discovery.py
python app/discovery/check_sources.py --all
python -m app.discovery.find_filings 80a93617604a043936c03d1fca88aef558fdacca
```

The first command runs deterministic tests, including gzip-compressed copies of the reviewed XML in the test tree. The second starts each case with the issuer absent, searches the real directory, downloads and parses the real files, checks saved data and PDF export, and fails if repeating the sync requests another file. The last two commands use public network access. GitHub CI stays independent of external filing availability.

The manifest command accepts a full commit ID from the first archive. It matches known identifiers, considers annual and March packages, skips known hashes, fetches new candidate XML and prints parsed proposals for review. It cannot modify a database or enable sources. Verify revisions, reporting scope and figures against the issuer. For new companies verify the legal name, NSE symbol, BSE code and ISIN together. For a new issuer PDF review its exact layout, units, date and audit labels. Add the reviewed digest and metadata, update fixtures and live assertions, and run the preflight and tests before publishing changes. A new hash for a saved year never replaces it automatically.

## Release status

The base was deployed commit `8177b2b`. A separate free Singapore Render service ran the source check from `845fccd` without production credentials or a database. All 27 initial documents passed from Render, including 22 archive XMLs and five issuer PDFs. The service was suspended. The additional Reliance FY2024 document uses the same validated archive provider and was tested locally only. The Render check covered transport and hashes. Parsing, persistence, authentication, PDF and UI verification used isolated local environments.

No new service, secrets, worker, disk or paid plan is required. Before merging, review the coverage and source limitations above, verify GitHub checks and take a [PostgreSQL backup](../README.md). The existing Docker build installs pypdf and the current startup migration applies 0004. After an approved main-branch deploy, verify health, sign-in, a known listing, a repeat sync, PDF export, a stored price chart and upload preview. Application rollback can leave the additive table in place. Restore a backup to a separate database if a data rollback is required.
