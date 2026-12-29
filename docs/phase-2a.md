# Phase 2A financial filing ingestion

## Architecture

The authenticated FastAPI application exposes a preview endpoint and a separate confirmation endpoint. The React filing dialog submits a file or an approved direct link, displays extracted values alongside existing values and warnings, and requires explicit confirmation before writing. Providers in `backend/app/providers` share a conservative XBRL parser and declare their accepted taxonomy namespaces. Add a provider to the registry to support another source.

The service stores a preview in the database for 15 minutes so requests can reach different Render instances. Confirmation locks the company row on PostgreSQL, checks that the underlying record still matches the preview and requires a replacement flag for an existing year. The financial record, immutable filing snapshot and current source pointer are written in one transaction. Older snapshots remain available in the database. CSV imports remain supported and clear the current filing pointer when replacing a year. PDF reports include current source details.

## Source research and access

NSE describes XBRL filings on its [XBRL information page](https://betanseapi.nseindia.com/static/companies-listing/xbrl-information). Its [integrated filing circular](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/NSE_Circular_02042025_0.pdf) and the [BSE circular](https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=6b163bb8-fbe3-4e14-be9a-47b99f2cfaaf&id=20250523-40) describe exchange filing requirements. See also the [MCA XBRL information](https://www.mca.gov.in/content/mca/global/en/xbrl.html). Formats and taxonomy versions vary by filing category and year.

Use the exchange filing page to obtain the official XML or well-formed inline XBRL XHTML. Select the company, choose Import XBRL, enter the original exchange URL, filing date and reporting period end, and upload the file. A direct link can also be retrieved for an allowlisted public NSE archive XML URL or BSE DownloadAttach URL with the documented attachment parameters. Downloads do not follow redirects or use cookies or anti-bot workarounds. If the exchange blocks access, download through its official interface and upload the file. Respect exchange terms and any access restrictions. A supplied URL and file hash record provenance but do not independently authenticate an uploaded file.

## Extraction rules

- Only consolidated statements with an unambiguous annual duration and matching reporting entity are accepted. A reported NSE symbol must match the selected company. If no symbol is available, verify the entity manually. Explicit standalone and unaudited filings are rejected. Missing audit status produces a warning.
- The selected end date identifies the reporting period. The financial year is the calendar year of that end date. Duration facts must match the full 12-month period. Balance sheet facts must match the end date. Segment facts are excluded. Conflicting duplicate facts are rejected.
- INR monetary facts are divided by 10,000,000 to obtain INR crore. XBRL decimals describe precision and do not change scale. Supported inline numeric scale and sign are applied before conversion. Non-INR units, unsupported transformations and unsafe XML are rejected.
- Revenue uses revenue from operations. Profit prefers profit attributable to owners and warns when group profit is used. Equity uses equity attributable to owners. Operating cash flow uses net operating cash flow. Borrowings, debt securities and leases are kept separately. Total debt is borrowings plus debt securities only when both are reported. Leases are excluded from total debt. Current and non-current components are summed only when both are available. Market capitalization remains blank because it is not sourced from these statements.
- Missing facts remain null. Negative profit, equity and cash flow are preserved. Negative revenue and debt balances are rejected. Existing calculation rules still determine whether ratios are valid. The parser never treats an absent component as zero.

The mapping is deliberately narrow. Some exchange filings use different tags, dimensional structures, inline transformations or financial-sector templates. Unsupported files may be rejected or yield missing values. Review every preview against the audited statement. Do not treat a missing value as zero. A revised filing is a new import and never replaces a record without confirmation. The preview warns when a previously imported source is newer or identical.

## Security and limits

XML parsing prohibits DTDs, entities and external references. Files are limited to 5 MB, 100,000 elements and depth 64. Namespace rebinding and unsupported numeric formats are rejected. Download hosts and paths are restricted, with a 20-second timeout and a bounded response. Authentication and the existing origin protections apply to both endpoints. No trading, brokerage or AI integrations are included.

## Validation

The test suite includes synthetic XBRL cases for security, inline values, duplicate facts, missing components, revisions, permissions and persistence. Archived FY25 consolidated NSE filings for TCS and ITC and a BSE filing for Infosys are also tested against audited reference figures. See the [filing validation report](filing-validation.md) for results, provenance and limitations. Groww reference tests remain synthetic until an official annual consolidated XBRL instance is available.

## Deployment and recovery

The existing Render and Neon configuration stays in place. No additional paid service, environment variable or live market connection is required. Take a verified PostgreSQL backup using the README procedure before merging. The application runs Alembic migrations on startup. Revision 0002 adds nullable financial columns and new filing tables without deleting existing records. The old application can continue to read existing columns during deployment. Destructive downgrade is disabled.

Run the existing GitHub checks on the development branch, including SQLite, PostgreSQL and the frontend build. Review and merge the pull request to `main` only when ready to deploy. Check Render logs and the health endpoint, sign in, and preview a known filing before confirming an import. If deployment fails, inspect logs and roll back the application release if appropriate. A code rollback does not undo database changes. Restore a verified backup to a separate database if recovery is necessary, following the README.
