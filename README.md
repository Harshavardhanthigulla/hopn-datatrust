# HOPn DataTrust

A Next.js + TypeScript website with a FastAPI + Pandas CSV quality demo. The site explains Find / Fix / Keep fixed and the three service packages. The demo gives an explained score, issue examples, row routing and downloads without retaining uploads.

Repository: https://github.com/Harshavardhanthigulla/hopn-datatrust

- **Live website:** https://hopn-datatrust.onrender.com
- **Live demo:** https://hopn-datatrust.onrender.com/demo/
- **API health:** https://hopn-datatrust-api.onrender.com/health

Both services run on Render's free hosting and deploy from `main`. Development happens on `dev`. The first request after a quiet period can wait about a minute while the API wakes.

## Run locally

Prerequisites: Python 3.13 and Node.js 22.14 or newer in the Node 22 line. Start commands below from the repository root. Docker is optional locally.

### Windows PowerShell

One-time installation:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
```

Start the API in one terminal:

```powershell
backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Start the website in a second terminal:

```powershell
npm.cmd --prefix frontend run dev
```

### macOS / Linux

One-time installation:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

Start the API in one terminal:

```bash
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Start the website in a second terminal:

```bash
npm --prefix frontend run dev
```

Open **http://localhost:3000**. Defaults work without copying environment files. Stop servers with Ctrl+C. Do not mix localhost and your LAN address accidentally; they are different browser origins.

## Configuration and deployment

Copy `frontend/.env.example` to `frontend/.env.local` only when overriding local defaults. For hosting, set variables in Render instead. Public frontend variables are baked in at build time: rebuild after changes.

| Variable | Location | Value |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | Frontend | Full API URL; local default `http://localhost:8000` |
| `NEXT_PUBLIC_SITE_URL` | Frontend | Full website URL for canonical, Open Graph and sitemap; local default `http://localhost:3000` |
| `NEXT_PUBLIC_FORMSPREE_ID` | Frontend | Public Formspree form ID; no default |
| `ALLOWED_ORIGINS` | API | Comma-separated full website origins, no paths; default `http://localhost:3000` |
| `NODE_VERSION` | Website build on Render | `22.14.0` |
| `PORT` | API container | Supplied by Render; defaults to `8000` |

Backend `.env.example` documents variables; the API reads process variables, not `.env` files automatically. Never put private credentials in `NEXT_PUBLIC_` variables.

### Contact form (Formspree)

Create a form at Formspree and put its ID in `NEXT_PUBLIC_FORMSPREE_ID` (`frontend/.env.local` locally, an environment variable on Render). The value `your-form-id` in `.env.example` is only a placeholder. The form ID is public, not a secret. The receiving inbox is set in the Formspree dashboard, not in this code. Keep the email field named `email` so replies reach the visitor. The page shows a success message; the free plan sends the visitor no confirmation email. If submissions return 403, check the form's reCAPTCHA and allowed-domain settings. Formspree and the inbox retain enquiries, independently of demo uploads.

### Render setup

Use this repository, branch `main`, for both services; the API runs in Frankfurt. Changes are made on `dev` and released by merging into `main`. No database or paid service is needed.

| Setting | API | Website |
|---|---|---|
| Service | Web Service | Static Site |
| Root directory | `backend` | `frontend` |
| Runtime | Docker | Static |
| Plan | Free | Static hosting |
| Build | Dockerfile | `npm ci && npm run build` |
| Publish directory | Not applicable | `out` |
| Health endpoint | `/health` | Not applicable |

1. Create the API service and record its actual HTTPS URL. Use one process/worker: the analysis lock is process-local.
2. Create the Static Site. Set `NODE_VERSION`, the API URL, the assigned website URL and the Formspree ID before its final build.
3. Set the API's `ALLOWED_ORIGINS` to the exact assigned website origin. Add localhost only if you still need local testing against the live API.
4. Rebuild the website after final URLs are set. No blanket SPA rewrite is required: Next exports a directory for each route.
5. Test the public site in a logged-out browser, including real contact delivery.

To watch the services in the Render dashboard: the API's **Logs** tab shows requests and errors, **Events** shows deploys and restarts, and each deploy keeps its build log under **Deploys**. An external monitor on `/health` (GET or HEAD) reports downtime and keeps the free API awake.

Render API cold starts can delay the first request. The site checks readiness for up to 90 seconds before sending an upload, then allows up to 120 seconds for processing. Other pages warm the API quietly. This is not an uptime guarantee. Keep services active for seven days after submission, check daily, and record any interruption.

Hosting reference: https://render.com/docs/free
Static export reference: https://nextjs.org/docs/app/guides/static-exports

### LAN testing, only if needed

For another device on your network, set `NEXT_PUBLIC_API_URL=http://YOUR_PC_IP:8000`, bind Uvicorn with `--host 0.0.0.0`, and add `http://YOUR_PC_IP:3000` to `ALLOWED_ORIGINS`. Restart both processes. For example, set backend variables with `$env:ALLOWED_ORIGINS="..."` in PowerShell, or `export ALLOWED_ORIGINS="..."` in bash. A phone's localhost points to the phone, not your computer. CORS controls browser access; it is not authentication.

## Design decisions and assumptions

**Decisions**

- **Static website, separate API.** The pages are exported as static files, so they load without waiting for a server. Only the demo depends on the free API waking up.
- **Consistency rather than timeliness.** An uploaded CSV carries no agreed reference date or freshness rule, so a timeliness score would rest on an invented one. Spacing and capitalisation variants can be measured from the file itself and fixed safely.
- **Explainable rules rather than a model.** Every point lost traces to a count, a denominator and a published threshold.
- **Nothing is stored.** The CSV is the raw request body, processed in memory; downloads are built in the browser.
- **A person decides uncertain cases.** Similar names and ambiguous dates are flagged, not removed or guessed.

**Assumptions**

- Input is a UTF-8 CSV with a header row. There is no user-supplied schema, so column types are inferred from names and values, and no field is treated as required.
- Numbers use a dot as the decimal separator.
- The "cleaned file" means rows safe enough to pass on (Pass and Pass with flag). Missing values are left empty, never filled.

## Checks, score and routing

All cells initially remain text, preserving identifiers such as `00123`. UTF-8/BOM CSVs are accepted, with comma, semicolon, tab or pipe detected. Headers must be unique and non-empty. `_row` and `_route` are reserved, except in a cleaned download: when they are the first two columns and hold row numbers and Pass / Pass with flag, they are ignored so the file can be checked again. A cleaned file need not score 100, because missing values, ambiguous dates and suspected duplicates are left for a person to resolve. Malformed row widths and invalid CSV syntax are rejected. Blank physical lines are skipped; delimiter-only records are retained and rejected as empty records.

**All limits apply:** 5,242,880 bytes, 100,000 data rows, 200 columns, 1,000,000 data cells (rows times columns). The dimensions are checked while parsing, before building the table. These additional demo limits protect free hosting; a byte limit alone does not bound row count or response size. Only one analysis runs at once per API process; other requests receive HTTP 503 with a short retry instruction. An upload that takes longer than 60 seconds to arrive gets HTTP 408, so a stalled connection cannot hold that slot.

| Dimension | Rule | Maximum deduction / threshold |
|---|---|---|
| Completeness | Blank, whitespace, `null` and `N/A` are missing | 30 points at 10% missing cells |
| Duplicates: exact | Identical parsed rows after the first copy | 20 points at 5% of all rows |
| Duplicates: suspected | One text column, normalised and sorted; compare next five neighbours at similarity >= 0.90 | 5 points at 5% of eligible rows |
| Validity | Email/date name hints; numeric name hints need 50% matching values; no hint needs 80% | 30 points at 5% invalid non-empty typed cells |
| Consistency | Spaces and case variants in short categorical text; skip identifier/code columns | 15 points at 10% inconsistent eligible cells |

Duplicates is one 25-point category, with exact and suspected subchecks. Fuzzy matching is approximate: similar names do not prove duplicate people. Empty records, exact copies, and normalised values outside 4-60 characters are excluded. Early-character typos can separate similar values in sorted order and be missed. Suspected matches receive a warning, not automatic quarantine.

Each deduction is `min(cap, cap * affected_rate / threshold)`, rounded to one decimal. Score = 100 minus the displayed deductions. Nothing eligible means **Not assessed**, not a successful check. These are illustrative, strict thresholds, not industry standards; the score is not a percentage of correct records. Dimensions overlap: a duplicate row can also contain an invalid value. Completeness describes the whole original file, including rejected rows.

Dates: `YYYY-MM-DD`, `DD.MM.YYYY`, `DD Mon YYYY`. For slash dates, try DD/MM and MM/DD: one distinct valid calendar date converts; two distinct readings are flagged and preserved; no valid reading is invalid. Equal parts (`03/03/2026`) convert safely. Date-time strings are not supported. Numeric formats use a dot decimal and optional comma thousands separators; decimal-comma input is a documented limitation, not guessed from the CSV delimiter.

| Route | Rule |
|---|---|
| Pass | No detected issue |
| Pass with flag | Missing value, inconsistent formatting, ambiguous date or suspected duplicate |
| Quarantine | Invalid email, date or number |
| Reject | Entirely empty record or extra exact copy |

The most severe issue wins. Required business fields are not guessed. Top issues are ranked by severity times affected rows, with up to three examples per issue and ten issue groups displayed.

## API and downloads

- `GET /health`: running process check.
- `GET /api/sample.csv`: deterministic synthetic practice data.
- `POST /api/check`: raw CSV body, not multipart. Returns JSON; error responses contain a readable `detail`.

Rules version `1.1` uses **compact routing**: `routing.rows` contains only non-Pass rows, `routing.default_route` is `Pass`, and `file.rows` gives the complete row range. Each exception includes its row number, route, reason codes, affected columns and related row where applicable. `reason_codes` explains codes once. Deploy frontend and API together because this changes the previous response contract.

The frontend reconstructs only the first 100 rows for the table. The JSON download reconstructs every row decision, including Pass rows, without duplicating the cleaned CSV. It includes selected example values, not every original value; keep the original file.

The cleaned CSV keeps Pass and Pass-with-flag rows, adds `_row` and `_route`, trims whitespace, turns missing placeholders into empty cells, normalises eligible category case, and standardises unambiguous dates. It preserves the input delimiter and includes a UTF-8 BOM for Excel. Formula-like text and headings beginning with `=`, `+`, `-` or `@` (after leading whitespace) get an apostrophe prefix; valid signed numeric literals remain unchanged. This is an intentional export transformation, not an edit to the source file. Review flagged rows before downstream use.

Uploads are processed in memory; file contents are not saved to disk or application logs. Analysis responses use `Cache-Control: no-store`; no browser local storage is used. Responses may be compressed in transit. Contact submissions are the separate retention exception described above.

## Optional verification commands

Backend tests, from the repository root (Windows):

```powershell
backend/.venv/Scripts/python -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python -m pytest backend/tests -q
```

Backend tests (macOS/Linux):

```bash
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
backend/.venv/bin/python -m pytest backend/tests -q
```

Frontend checks: run `npm --prefix frontend test`, `npm --prefix frontend run typecheck`, and `npm --prefix frontend run build` (use `npm.cmd` on Windows). The export is `frontend/out`.

Docker verification, from the repository root, with Docker running:

```bash
docker build -t hopn-datatrust-api:local backend
docker run --rm -p 8000:8000 -e PORT=8000 hopn-datatrust-api:local
```

Stop any native API on port 8000 first. Docker is the hosting package, not an extra service or database. The container runs Python 3.13.1 and honours Render's PORT.

## Measured performance

`backend/scripts/benchmark.py` generates 40,000 synthetic rows by 8 columns in memory: 5,080,057 input bytes and 320,000 cells. On the local Windows/Python 3.13.1 run it took 4.175 seconds, produced 5,632,643 uncompressed response bytes (including cleaned CSV), and reached 137.6 MB peak process memory. This is one measured workload, not a worst-case bound or a free-hosting speed guarantee.

Harsher shapes inside the same limits, measured on the same machine (analysis plus JSON encoding, uncompressed response):

| Shape | Input | Time | Response | Peak memory |
|---|---:|---:|---:|---:|
| 100,000 × 10, every row flagged | 3.1 MB | 8.4 s | 24.5 MB | 203 MB |
| 100,000 × 2, long distinct names | 4.7 MB | 7.3 s | 6.1 MB | 152 MB |
| 5,000 × 200, mostly empty | 1.0 MB | 2.8 s | 41.7 MB | 207 MB |

The API's Docker image was also run locally with 512 MB of memory and 0.1 CPU, to approximate a free instance (not a measurement on Render itself):

| Case | Time |
|---|---:|
| Start until `/health` answers | 41 s |
| Sample file | under 1 s |
| 20,000 rows × 8 (2.4 MB) | 23 s |
| 40,000 rows × 8 (4.8 MB) | 41 s |
| 5,000 × 200, mostly empty | 42 s |
| 100,000 × 10, every row flagged | 102 s |

Nothing ran out of memory (peak 397 MB). The last case is close to the browser's 120-second limit, and during it one health check took 21 seconds, which a host could treat as an unresponsive service. Lowering the cell limit would be the first remedy.

Measured on the live Render API on 5 December 2026, including upload and download: 20,000 rows × 8 took 12 s and 40,000 rows × 8 (4.8 MB) took 23 s. Lighthouse on the live site scored 100 for accessibility, best practices and SEO on all seven pages, and 94–99 for performance. These are single runs.

See NOTE.md for limitations and AI disclosure.
