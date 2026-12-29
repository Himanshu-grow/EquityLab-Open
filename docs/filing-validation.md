# Real filing validation

## Scope and result

The annual consolidated parser was run against three FY 2024–25 exchange-format XBRL instances. All periods run from 1 April 2024 through 31 March 2025. Values below are INR crore. Profit and equity refer to amounts attributable to owners of the parent. Operating cash flow is net cash from operating activities.

| Figure | TCS · NSE | ITC · NSE | Infosys · BSE |
| --- | ---: | ---: | ---: |
| Revenue from operations | 255,324 | 81,612.78 | 162,990 |
| Net profit attributable to owners | 48,553 | 34,746.63 | 26,713 |
| Shareholders' equity | 94,756 | 70,030.05 | 95,818 |
| Operating cash flow | 48,908 | 17,627.04 | 35,694 |
| Borrowings, current + non-current | 0 | 91.26 | 0 |
| Debt securities | Unavailable | Unavailable | Unavailable |
| Total debt | Unavailable | Unavailable | Unavailable |
| Lease liabilities | Unavailable | Unavailable | Unavailable |
| Market capitalization | Unavailable | Unavailable | Unavailable |

The first four rows reconcile to the audited consolidated statements listed below. Borrowings are the explicit current and non-current XBRL facts. A zero is returned only when both components are explicitly reported as zero. ITC profit includes discontinued operations, so it is not directly comparable to continuing-operations revenue.

## Provenance

- TCS [NSE filing](https://nsearchives.nseindia.com/corporate/xbrl/INTEGRATED_FILING_INDAS_1412101_11042025074137_WEB.xml) and [audited annual report](https://www.tcs.com/content/dam/tcs/investor-relations/financial-statements/2024-25/ar/annual-report-2024-2025.pdf).
- ITC [NSE filing](https://nsearchives.nseindia.com/corporate/xbrl/INTEGRATED_FILING_INDAS_1447370_22052025061857_WEB.xml) and [audited annual report](https://itcportal.com/content/dam/itc-corporate/pdfs/report-and-accounts/ITC-Report-and-Accounts-2025.pdf).
- Infosys [BSE filing](https://www.bseindia.com/XBRLFILES/IFIndasDuplicateUploadDocument/Integrated_Finance_Ind_As_500209_1062025192516_IFIndAs.xml) and [audited consolidated statements](https://www.infosys.com/investors/reports-filings/quarterly-results/2024-2025/q4/documents/consolidated/consol-fy25-annual-finstatement.pdf).

The exchange URLs timed out or returned HTTP 403 in this environment. The test inputs came from public mirrors of the exchange files and match the SHA-256 values published in their respective mirror manifests. Infosys line endings were restored to CRLF to match the published hash. Exchange-byte identity was not independently verified by a direct download. The fixture manifest records the exchange URL, mirror URL and hash for each file.

A separate NSE-hosted Infosys June 2023 file was retrieved directly. It is a standalone quarterly filing, so the annual consolidated parser correctly rejects it. It is not evidence of annual extraction.

## Unsupported and unverified

- Total debt requires both borrowings and debt securities. The selected instances do not provide a supported debt securities fact, so total debt stays blank. Borrowings alone are not substituted.
- Lease liabilities appear in audited statements or notes but are not available through the supported tags in these instances. For example, Infosys reports current and non-current lease liabilities of 2,455 and 5,772 crore, totaling 8,227 crore. No lease figure is inserted automatically.
- Market capitalization requires a dated market valuation and is outside financial statement extraction.
- Groww was checked using its published audited FY25 report in synthetic mapping tests only. A real annual consolidated exchange instance could not be retrieved for validation. Groww extraction remains unverified. Its [FY26 NSE inline filing](https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_151741_21042026113201_iXBRL_WEB.html) timed out on retrieval. Upload a legitimately obtained annual consolidated XBRL file to validate it.
- Other taxonomy versions, financial-sector statements, inline transformations, alternate tags and revisions require individual verification. This sample does not establish broad exchange coverage.

## Reproduction

Run `python -m pytest backend/tests/test_archived_filings.py` from the repository root after installing backend dependencies and setting the backend import path as described in the README. The test checks hashes, periods, extracted amounts, missing fields and symbol mismatch. The full suite also covers synthetic security, revision, import and authentication scenarios.

The parser now accepts the HTTP-form SEBI taxonomy namespace used by the sampled files. No production data was imported or changed during this validation.
