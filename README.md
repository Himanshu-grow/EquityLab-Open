# EquityLab

EquityLab is a self-hosted, single-owner research workspace for annual financials across markets and daily price history of Indian listed companies. It includes a responsive React/TypeScript dashboard, Recharts, a FastAPI API, Pandas CSV validation, financial calculations and PostgreSQL or local SQLite storage. It has no live market feeds or AI integrations.

## Get started

Clone the repository, then follow **Local development** below. Each installation has its own owner account and database. For online hosting, follow **First online deployment** and create your own Neon and Render resources. Never reuse another installation's credentials.

The public release excludes archived third-party exchange filing files. Tests that require those files skip when they are absent. Synthetic parser tests remain available. Source links and validation guidance are in `docs/phase-2a-plus.md`.

## Deployment architecture

One Render Docker web service serves the built React application and API over the same HTTPS origin. Neon PostgreSQL holds financials and expiring sessions outside the web service. Render's filesystem is ephemeral. Production refuses to start without PostgreSQL, an HTTPS origin and an Argon2id password hash. Alembic applies versioned migrations at startup under a PostgreSQL transaction advisory lock. The initial migration also recognizes the original SQLite tables.

```
backend/app/          API, authentication, storage, calculations and CSV import
backend/migrations/   Alembic revisions
backend/tests/        Calculation, API and authentication tests
frontend/src/         Dashboard, sign-in, comparison and data library
Dockerfile            Multi-stage frontend and Python image
render.yaml           Free Render service and automatic deployment settings
.github/workflows/    SQLite/PostgreSQL tests and frontend build
```

## Free hosting considerations

The blueprint selects Render Free web compute and creates no paid database. Render Free services sleep after 15 minutes of inactivity and can take about a minute to wake. They have usage limits and are unsuitable for availability-critical workloads. Render Free PostgreSQL expires after 30 days, so this guide uses Neon Free instead. Neon Free has storage, compute and transfer quotas and no scheduled backups. Check the current limits and billing settings before creating resources. Free tiers can change. No paid plan is required by this configuration.

Official references

- [Render free limits](https://render.com/docs/free)
- [Render automatic deployments](https://render.com/docs/deploys)
- [Neon plans](https://neon.com/docs/introduction/plans)
- [Neon secure connections](https://neon.com/docs/connect/connect-securely)
- [Neon backup and restore](https://neon.com/docs/import/migrate-from-postgres)

## Local development

Install Python 3.12 and Node.js 22 with npm. From the repository root, on Windows PowerShell

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m app.manage hash-password
Copy-Item .env.example .env
```

Choose a unique password of at least 12 characters in the prompt. Put the printed hash into `backend/.env` as `AUTH_PASSWORD_HASH='...'` with single quotes. Set `AUTH_USERNAME` as desired. Keep the password in a password manager and never commit the environment file. Then start the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

In another terminal from the repository root

```bash
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173, select **Continue** and sign in. Development defaults to SQLite at `backend/equitylab.sqlite3` and seeds clearly labelled fictional companies. On macOS/Linux use `python3 -m venv .venv` and `.venv/bin/python` in place of the Windows executable. The API documentation is available locally at http://127.0.0.1:8000/docs. Run tests from `backend` with `python -m pytest` using the virtual environment. To exercise PostgreSQL too, set `TEST_DATABASE_URL` to a disposable PostgreSQL database with permission to create and drop test schemas.

## Research PDF

Select a company in **Research** and choose **Download PDF**. The report
contains the latest annual metrics, revenue and profit charts, and the full
annual history. INR amounts use crore and other currencies use millions. Missing or invalid values appear as
N/A. Fictional demonstration companies are labelled in the report.

The authenticated API generates the PDF from the same calculated data used by
the dashboard. Reports are downloaded directly and are not stored on the server.

## Database TLS

The production Docker image sets `PGSSLROOTCERT` to Debian's CA bundle at
`/etc/ssl/certs/ca-certificates.crt`. PostgreSQL connections require `verify-full`,
which checks the certificate chain and hostname. Outside the container, the default
is `system`; set `PGSSLROOTCERT` to a trusted CA bundle path if your PostgreSQL
driver cannot locate system roots. If startup reports `certificate verify failed`,
check the database hostname and CA bundle before retrying. Keep TLS verification enabled.

## First online deployment

1. Create or sign in to [Neon](https://console.neon.tech/). Create a **Free** project in Singapore to match the blueprint, or change the Render region before creation. Copy the **direct** connection string from Connect with connection pooling off. Keep it private. The app enforces certificate verification for production database connections. Use a current PostgreSQL client and a direct URL for backups.
2. Generate the owner password hash locally with `python -m app.manage hash-password` from `backend` after installing dependencies. Retain the password privately. The hash is a secret too.
3. Create or sign in to [Render](https://dashboard.render.com/) and connect GitHub. Grant the Render GitHub integration access to this private repository only. Choose **New → Blueprint**, select this repository and its `main` branch, and review `render.yaml`.
4. Supply `DATABASE_URL` with the Neon direct URL and `AUTH_PASSWORD_HASH` with the generated hash in Render's secret fields. Enter the raw hash without surrounding quotes. `AUTH_USERNAME` defaults to `owner`. Confirm the service plan is **Free** before applying. Do not select an upgrade or paid resource without reviewing its cost.
5. Render supplies `RENDER_EXTERNAL_URL` automatically. If using a custom domain, set `APP_ORIGIN` to its exact HTTPS origin, with no path or trailing slash. Sign in through that origin. For the default onrender.com URL, leave `APP_ORIGIN` unset.
6. Wait for the build and health check, then open the HTTPS URL. Sign in, add a company, import a CSV and verify it remains after a redeploy. Production does not seed demo data by default.

The Blueprint enables deployment after GitHub checks pass. GitHub Actions runs SQLite and PostgreSQL tests and builds the frontend. Render's checks-pass setting requires checks on the deployed commit. The service can still incur usage charges if account-level paid overages are enabled. Review account billing and usage settings and disable or cap paid overages where available. Do not add a payment method or enable upgrades without your approval.

## Existing SQLite data

Back up the original SQLite file before copying. The original local file is never modified by the transfer command. For a new Neon database, set `DATABASE_URL` and the authentication variables in a local environment or ignored `backend/.env`. Run from `backend`

```powershell
.\.venv\Scripts\python.exe -m app.manage copy-sqlite --source .\equitylab.sqlite3
.\.venv\Scripts\python.exe -m app.manage copy-sqlite --source .\equitylab.sqlite3 --apply
```

The first command reports counts only. The second initializes the target schema and copies companies and annual records in one transaction. The target must contain no companies. Existing fictional records retain their labels. Verify counts and sample figures before switching Render to the target. Session records are never copied. Keep the original backup until verification is complete.

## Backups and recovery

Install `pg_dump` and `pg_restore` from a PostgreSQL client version at least as new as the server. Keep connection strings in a private environment variable, and avoid pasting them into shell history. From `backend`, with `DATABASE_URL` set to the direct Neon URL

```powershell
.\.venv\Scripts\python.exe -m app.backup dump --file equitylab-2026-12-24.dump
```

Use a new filename each time. The script verifies the archive listing and excludes session and login-throttle data. An interrupted dump can leave an incomplete file. Store backups encrypted in a separate location and test restores regularly. Free-tier history is limited and scheduled backups are unavailable.

For recovery, create a separate empty PostgreSQL database and set `RESTORE_DATABASE_URL` to its direct URL. Restore into that new database

```powershell
.\.venv\Scripts\python.exe -m app.backup restore --file equitylab-2026-12-24.dump --confirm-empty-target
```

Check company and financial counts and sign in against the restored database before changing Render's `DATABASE_URL`. Do not restore over the live database. Restore does not recover sessions. Keep a backup before schema changes or recovery operations.

## Future updates

Create a branch, run tests locally and open a pull request. Merge after GitHub checks pass. Render rebuilds the container from `main` after successful checks. Review Render deployment logs and the health endpoint after each release. Keep migrations backward-compatible with the currently running version during rolling deploys. Add a new Alembic revision for every schema change; do not edit the baseline. Take a backup before migrations. Application rollback does not roll back database changes. For a failed migration, inspect the error and restore a verified backup to a new database if needed.

## Authentication and secrets

The owner is configured through `AUTH_USERNAME` and `AUTH_PASSWORD_HASH`. Passwords are verified with Argon2id. Random session tokens are stored as hashes in PostgreSQL, expire after 12 hours and are sent in Secure, HttpOnly, SameSite cookies in production. Unsafe requests require the configured origin and a custom header. Login failures are throttled globally across instances for 15 minutes after eight failures. This protects a single-owner workspace; repeated failures can temporarily lock out the owner. This version has no MFA or account recovery service.

To rotate the password, generate a new hash, update the Render secret and redeploy. Existing sessions become invalid. Rotate database credentials in Neon and update Render if exposed. Never put secrets in Git, frontend variables or Docker build arguments. The API disables interactive documentation in production. Use a strong unique password and protect GitHub, Render and Neon accounts with MFA.

## Data entry and formulas

The legacy CSV endpoint accepts the downloadable annual template. Use INR crore for Indian companies or millions of the company’s reporting currency for other currencies. Use the four-digit year in which the financial year ends. Leave unknown values blank. Revenue, debt and market capitalization must be nonnegative. Profit, equity and operating cash flow may be negative. Imports accept up to 500 rows and 2 MB. Existing years require explicit replacement.

All formulas live in `backend/app/calculations.py`. Percentages are multiplied by 100.

| Metric | Formula | Validity |
| --- | --- | --- |
| Net profit margin | Net profit / revenue × 100 | Revenue positive |
| Revenue growth | (Current revenue − prior revenue) / prior revenue × 100 | Prior revenue positive |
| Profit growth | (Current profit − prior profit) / prior profit × 100 | Prior profit positive |
| Debt / equity | Total debt / shareholders’ equity | Debt nonnegative, equity positive |
| Return on equity | Net profit / average equity × 100 | Current and prior equity positive |
| P/E | Market capitalization / net profit | Both values positive |

Average equity is the mean of current and prior equity. Prior means the immediately preceding financial year. Missing inputs, gaps and invalid denominators produce a dash. No missing figures are estimated. Comparisons use each company's latest available year, displayed in the table.

## International statements

Choose **Import → Excel or CSV** to preview an annual statement without reformatting it first.
Choose **Import → SEC filings** to look up a US reporting issuer by name, US ticker or CIK.
You can create a company from either preview or select a saved company. Review units, warnings and years before saving.
Set the optional server variable `SEC_USER_AGENT` to the application name and a contact email for SEC downloads.
See [international listings, file layouts, SEC validation and deployment](docs/international.md).

## Automatic annual fundamentals

On **Home**, search for Infosys, INFY, 500209 or INE009A01021 and select **Add & sync**.
**Add company** also lists all nine indexed Indian issuers and offers manual entry.
Each selection checks up to five reviewed annual periods. **Research → Sync missing years**
retries unavailable documents without replacing saved years. **Upload XBRL** opens the review
and confirmation flow. The directory covers a limited set of companies and years through FY2026.
See [Phase 2A+ retrieval, validation and release notes](docs/phase-2a-plus.md) for the actual
sources, limitations, maintenance commands and PostgreSQL migration.

## XBRL financial filing ingestion

See [Phase 2A filing ingestion](docs/phase-2a.md) for supported formats, review and confirmation, validation limits, and deployment guidance.

## Daily market history

In **Research → Market history**, use **Sync prices** over HTTPS for a saved, non-demo company. See [Phase 2B market history](docs/phase-2b.md) for INDstocks token generation, mapping review, coverage, migration and test instructions. Never add the provider token to application settings.

## Workspace navigation and company management

The root URL opens a public introduction. **Continue** opens Home for a valid session or shows the existing sign-in form. Bookmarks to `#home`, `#overview`, `#compare` and `#library` still use the session check. Signing out returns to the introduction.

Use **Home** to search by company, symbol or sector, add a company or open its research. **Research** includes the company selector, PDF export, financial trends, ratios and annual history. **Compare** shows two companies side by side. **Library** has per-company import controls. The **Import** menu offers Excel, CSV, SEC filings, Indian XBRL and a CSV template. On small screens the four main views move to the bottom.

The frontend serves the artwork and fonts from the application origin. The Inter and Instrument Serif licenses are included under `frontend/src/art`. The chart module loads on demand, and motion respects the browser's reduced-motion preference.

Delete a company from Home or the data library by selecting the trash button and entering its exact stock symbol. Deletion permanently removes the company, annual figures, filing snapshots, pending previews, market prices and sync records. Take a database backup first if you need to retain that history. Fictional demonstration companies can also be deleted and are not automatically reseeded.
