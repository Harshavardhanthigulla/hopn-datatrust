# HOPn DataTrust

A Next.js static site with a FastAPI + Pandas "Data Quality Check" API.
Done: seven responsive pages, CSV analysis API, interactive demo and downloads, contact form wiring, and local verification.
Pending: Formspree configuration and real delivery test, deployment, live verification and submission materials.

## Local setup (Windows PowerShell)

Backend, from the repository root:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
cd backend
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

Frontend, in a second terminal:

```powershell
cd frontend
npm.cmd ci
Copy-Item .env.example .env.local
npm.cmd run dev
```

Open http://localhost:3000. The connection status calls http://localhost:8000/health.
On macOS/Linux, use `.venv/bin/python` and `npm` instead.
Environment examples are templates; the API reads process environment variables, not `.env` files automatically.
Set `$env:ALLOWED_ORIGINS` before starting the API if changing the frontend origin.

## Build and later deployment

Run `npm.cmd run build` in `frontend`; static output is `frontend/out`.
Static export follows https://nextjs.org/docs/app/guides/static-exports.
Render Static Site: root `frontend`, build `npm ci && npm run build`, publish `out`.
Set `NEXT_PUBLIC_API_URL` before building; changing it requires a rebuild.
Render API: Docker service with root `backend`, health path `/health`.
Set `ALLOWED_ORIGINS` to the exact frontend origin (plus localhost if needed), comma-separated.
Docker uses `PORT`, defaulting to 8000. Nothing has been pushed or deployed.

## Scope and design

One restrained, responsive homepage establishes Find / Fix / Keep fixed. System fonts avoid a network font dependency.
The shared layout quietly checks API readiness on page navigation. The demo has its own visible readiness check, with up to 90 seconds for a cold start and a separate 120-second analysis timeout. Requests can be cancelled. Health requests do not guarantee uptime.
No database or credentials are used.

## Frontend (Step 5)

Routes: `/`, `/how-it-works/`, `/packages/`, `/who-its-for/`, `/ai-agents/`, `/demo/`, `/contact/`.
The content pages are static; only navigation, API readiness, the demo and the contact form need client-side interaction.
The design uses a restrained green/ink palette, system fonts, semantic headings, visible focus, a skip link, labelled controls and a mobile navigation toggle. No customer stories or compliance guarantees are invented.

The demo sends raw CSV bytes directly to FastAPI. It renders inferred types, completeness, every deduction, ranked issue examples and routing. Only the first 100 routing rows appear on screen; the JSON download includes all row routes and reasons. Downloads are generated locally with Blob URLs. Results are not placed in local storage. The cleaned CSV contains only accepted/flagged rows; the JSON report does not reconstruct all original values.

Package quote links preselect the package in the contact form. Durations and scope are indicative assumptions for this assignment.

Environment variables (copy `frontend/.env.example` to `.env.local`):

- `NEXT_PUBLIC_API_URL`: API origin; defaults to `http://localhost:8000`.
- `NEXT_PUBLIC_SITE_URL`: frontend origin, used in canonical URLs, Open Graph and sitemap; defaults to `http://localhost:3000`. Set the deployed URL before the final build.
- `NEXT_PUBLIC_FORMSPREE_ID`: public Formspree form identifier, not a secret. Leave empty during local work; the page clearly indicates that enquiries cannot be sent. Set it before deployment and test delivery.

All three are build-time values: rebuild after changes. Never put private credentials in `NEXT_PUBLIC_` variables.
The contact form uses native required/email/length validation plus checks for whitespace-only required values, a hidden `_gotcha` honeypot, a submission timeout, and success/error states. Unlike CSV uploads, contact enquiries are retained by Formspree and the destination inbox. Formspree integration references: [AJAX submissions](https://help.formspree.io/articles/building-your-form/submit-forms-with-javascript-ajax/) and [honeypot filtering](https://help.formspree.io/articles/building-your-form/honeypot-spam-filtering/).

### Local verification

- Production static export and TypeScript checks passed; all 10 backend tests passed.
- Headless Edge checked all seven routes and page metadata, real sample analysis (62.1; routes 66/15/10/4), clean upload (100), the 100-row display cap, CSV and JSON downloads, malformed/empty/non-CSV/oversized file errors, package preselection and form validation.
- Mobile checks at 390px found no page overflow, including after results; menu open/close and Escape handling passed. No browser JavaScript errors were observed.
- The production `out` directory was served independently and checked in Edge: hydration, real sample analysis, bounded routing-table height, navigation and package query preselection passed.
- Real Formspree delivery, deployed cold-start behaviour, Lighthouse and Docker validation remain for the deployment stage.

## Data Quality Check

API endpoints:
- `POST /api/check`: the CSV goes in as the raw request body.
- `GET /api/sample.csv`: the synthetic sample.
- `GET /health`: readiness check.

Uploads are limited to 5 MB, enforced on the server while reading. The file is analysed in memory and discarded. Nothing is written to disk, logged or cached.

Every value is read as text, so identifiers such as `00123` keep their leading zeros.
The delimiter (`,` `;` tab `|`) is detected automatically. Files must be UTF-8; a byte-order mark (BOM) is accepted.
The whole file is rejected with the line number if any row has a different number of values than the header. We reject rather than guess, because a shifted row would quietly put values under the wrong columns.
Header names must be unique and non-empty. `_row` and `_route` are reserved for the results.
Blank lines are skipped. A row of only delimiters (`,,,`) is an empty record and gets Reject.

**Checks**

| Check | Rule |
|---|---|
| Completeness | Blank, whitespace-only, `null` and `N/A` count as missing. |
| Exact duplicates | Identical rows after the first occurrence. |
| Validity | Each column is typed as email, date, number or text. Column names containing `email` or a `date` word (`signup_date`, `dob`) are trusted on their own, so a fully broken email column is still checked. Number words (`amount`, `total`, …) need 50% of values to match. With no hint, 80%. Uncertain columns stay text and are never flagged as invalid. |
| Consistency (our choice) | In short categorical text columns (few, repeated values): surrounding spaces, or a different capitalisation from the most common form (`berlin` vs `Berlin`). It does not catch spelling mistakes (`Berln`). Identifier and code columns (`id`, `code`, `sku`, `ref`, …) are skipped because their case can matter. Chosen over timeliness because it needs no assumptions about what "recent" means for a given dataset. |
| Suspected duplicates | Approximate. Uses a name/company column (picked automatically, and the result says which one). Values are normalised for case, punctuation and spacing, sorted, and each is compared with its next 5 neighbours (`difflib`, similarity ≥ 0.90). The rate is over eligible rows: empty rows, exact duplicates and names outside 4–60 characters are excluded. This can miss matches, and similar names do not prove the same record. |

**Supported date formats**: `YYYY-MM-DD`, `DD.MM.YYYY` and `DD Mon YYYY` (e.g. `05 Dec 2026`).
For slash dates, both readings (DD/MM and MM/DD) are tried:
- **One real date** (`25/04/2026`): converted.
- **Two different real dates** (`03/04/2026`): ambiguous. Never converted, and the row is flagged.
- **Both parts equal** (`03/03/2026`): reads the same either way, so it is converted.
- **No real date** (`00/04/2026`): invalid.

Times (`2026-01-05 10:30`) are not a supported format.

**Score.** The score starts at 100. Each check deducts `min(cap, cap × rate ÷ full-at rate)` points:

| Check | Cap | Cap reached at |
|---|---:|---:|
| Missing cells (of all cells) | 30 | 10% |
| Exact duplicate rows (of all rows) | 20 | 5% |
| Invalid values (of non-empty cells in typed columns) | 30 | 5% |
| Inconsistent values (of non-empty cells in categorical columns) | 15 | 10% |
| Suspected duplicates (of rows with a name value) | 5 | 5% |

The caps add up to 100, so the score never goes below 0. The displayed score is 100 minus the rounded deductions, so the numbers always reconcile.
A check with nothing to assess shows "Not assessed" and costs nothing. Fuzzy matches are suspicions, so they carry the smallest cap.
The caps and thresholds are illustrative values for this demo, not industry standards; they are deliberately strict (5% duplicate rows already costs the full 20 points). They were set so that the deliberately dirty sample scores between 55 and 75 (a test checks this).
The score measures these checks only, not whether the data is correct for the business.

**Routing.** If a row has several issues, the most severe route wins.

| Route | Rule |
|---|---|
| Reject | Fully empty row, or a later copy of an exact duplicate |
| Quarantine | Invalid email, date or number, or a suspected near-duplicate (the later of the two rows) |
| Pass with flag | Missing values, inconsistent capitalisation or spacing, or an ambiguous date |
| Pass | No issues |

Required fields are not guessed: that needs a schema, which this demo doesn't have.

**Cleaned file.** Contains Pass and Pass-with-flag rows, with `_row` and `_route` columns added. The cleaning is conservative:
- trims spaces and turns placeholders into empty cells
- converts unambiguous dates to ISO
- uses the most common capitalisation in categorical columns
- leaves names, identifiers and ambiguous dates unchanged

The issues report (JSON) gives every row's route and reasons, including rows excluded from the cleaned file. It does not repeat every original value; up to 3 example rows per top issue are included in full.

**Sample data.** `backend/scripts/make_sample.py` generates `backend/app/sample.csv` deterministically: 95 synthetic rows, invented names and `example.com` emails only, with planted problems for every route.

**Tests**

```powershell
cd backend
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
```

**Performance.** Measured on a laptop with two synthetic 4.9 MB files (~60,000 rows each):
- distinct names: about 3.5 s
- every name a near-twin of another: about 6 s

These are measured cases, not guaranteed bounds. Render's free tier is slower.
