# HOPn DataTrust

A Next.js and TypeScript website with a FastAPI and Pandas data-quality demo. The site explains the Find, Fix, Keep fixed approach, the service packages and the AI agent packages. The demo checks a CSV against three layers of rules, explains the score, routes every row and keeps a seven-day history.

- Live website: https://hopn-datatrust.onrender.com
- Live demo: https://hopn-datatrust.onrender.com/demo/
- API health: https://hopn-datatrust-api.onrender.com/health
- Repository: https://github.com/Harshavardhanthigulla/hopn-datatrust

The services run on Render and deploy from `main`; development happens on `dev`. The first request after a quiet period can wait about a minute while the free API wakes.

## What phase 2 added

### Three rule layers

| Layer | What it is | Who changes it |
|---|---|---|
| Base | The phase 1 checks: completeness, duplicates, validity, consistency | Fixed in code |
| Domain packs | Supplier, Patient (synthetic), Financial transactions, Product and battery | Admin |
| Organisation rules | Rules defined in the interface, without code | Admin; Analysts propose |

There are seven rule types, stored as JSON: not empty, allowed values, number range, date not older than N days, pattern, compare two columns, and conditional (for example, if `country` is `DE` then `postcode` has 5 digits).

Every finding shows its rule name, layer, severity, affected rows and examples. Critical sends a row to Quarantine or Reject, Warning to Pass with flag, and Info is only reported. Each domain or organisation layer has its own score line: up to 15 points, reached when 5% of the checked values fail. A Warning counts half.

Rule sets can be exported and imported as JSON. An invalid file is refused with the reason. A check applies at most 5 rule sets, each with at most 200 rules. A rule whose column is not in the file is reported as "Not assessed".

### Users and roles

| Role | Can do | Default view |
|---|---|---|
| Admin | Everything, including users and rules | All findings |
| Analyst | Run checks, choose rule sets, propose rules | Chosen when the user is created |
| Viewer | See results and rules | Chosen when the user is created |

The view is All, Finance or Operations. It filters which findings are shown, never the score. A proposed rule has no effect until an Admin approves it. The server checks the permission on every request.

The first Admin comes from `ADMIN_EMAIL` and `ADMIN_PASSWORD`. The Admin creates other users on the Users tab and sends each one a link that works once, for 48 hours. The user chooses their own password, so the Admin never sees it. Five wrong passwords lock an account for 15 minutes. Signing out, deactivating a user or changing their role ends their sessions.

Roles and permissions are database rows. To add a read-only role:

```sql
INSERT INTO roles (name, description) VALUES ('Auditor', 'Reads only.');
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id FROM roles r, permissions p
WHERE r.name = 'Auditor' AND p.code = 'view_results';
```

Test logins: there are three test accounts (Admin, Analyst, Viewer), but their passwords are not published on the site or in this repository. With published passwords, anyone who found the public link could sign in as Admin and change the shared rules. The logins are sent with the submission email.

## Run locally

You need Python 3.13 and Node.js 22 (22.14 or newer). Run the commands from the repository root. Without `DATABASE_URL` the API keeps users, rules and results in memory, so they are lost on restart.

Windows PowerShell:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci

# terminal 1
$env:ADMIN_EMAIL = "admin@example.com"
$env:ADMIN_PASSWORD = "choose at least 12 characters"
backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --reload --port 8000

# terminal 2
npm.cmd --prefix frontend run dev
```

macOS or Linux:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci

# terminal 1
export ADMIN_EMAIL=admin@example.com
export ADMIN_PASSWORD='choose at least 12 characters'
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8000

# terminal 2
npm --prefix frontend run dev
```

Open http://localhost:3000. Use `localhost`, not your network address: the API only accepts the origins it is given.

## Configuration

Public frontend variables are built into the site, so rebuild after changing them. The API reads process variables and does not load `.env` files. The `.env.example` files list the names.

| Variable | Where | Value |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | Website | API URL; local default `http://localhost:8000` |
| `NEXT_PUBLIC_SITE_URL` | Website | Website URL for canonical links and sitemap |
| `NEXT_PUBLIC_FORMSPREE_ID` | Website | Public Formspree form ID |
| `NODE_VERSION` | Website on Render | `22.14.0` |
| `ALLOWED_ORIGINS` | API | Website origins, comma separated, no paths |
| `AUTH_SECRET` | API | Random key of at least 32 characters; required on Render |
| `DATABASE_URL` | API | PostgreSQL connection string; required on Render |
| `ADMIN_EMAIL` | API | First Admin; required on Render |
| `ADMIN_PASSWORD` | API | 12 to 256 characters; required on Render |
| `PORT` | API container | Supplied by Render; default `8000` |

The contact form posts to Formspree. The receiving inbox is set in the Formspree dashboard. The free plan sends the visitor no confirmation email.

## Deploy on Render

Both services use branch `main`.

| Setting | API | Website |
|---|---|---|
| Type | Web Service (Docker) | Static Site |
| Root directory | `backend` | `frontend` |
| Build | Dockerfile | `npm ci && npm run build` |
| Publish directory | | `out` |
| Health check | `/health` | |

1. Create a PostgreSQL database (Neon, Frankfurt) and copy its pooled connection string. Tables are created at startup.
2. Set the API variables above. Use one worker, because the one-check-at-a-time lock is per process.
3. Set the website variables and build it.
4. Set `ALLOWED_ORIGINS` to the exact website origin.
5. Add these headers to the static site for `/*`: `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`.

An external monitor on `/health` reports downtime and keeps the free API awake.

## What is stored

- The uploaded CSV and the cleaned CSV are not stored. The check runs in memory.
- The result of a check is kept for 7 days (at most 500 runs): the score, the findings, up to 3 example rows per finding with all their values, and the first 100 routed rows. Every signed-in user of the organisation can open it.
- Rule sets and users (email, name, password hash) are stored in the database.
- The sign-in token is kept in the browser's `sessionStorage` and disappears with the tab.
- Contact enquiries are kept by Formspree and the receiving inbox.

Use synthetic data only.

## Design decisions

- The website is static and the API is separate, so pages load without waiting for a server.
- Rules are data, not code, so they can be edited, exported and imported. A rule never runs user code. Patterns that could take very long are refused.
- Every point lost traces to a count, a denominator and a published threshold.
- The demo measures consistency, not timeliness, for the base layer, because a CSV carries no agreed freshness rule. An organisation can add a date-age rule.
- A person decides uncertain cases. Similar names and ambiguous dates are flagged, not removed or guessed.

Assumptions: input is a UTF-8 CSV with a header row; numbers use a dot as the decimal separator; the cleaned file contains the Pass and Pass with flag rows, and missing values stay empty.

## Base layer: checks, score and routing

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

The most severe issue wins. Required business fields are not guessed; add a rule for them. Top issues are ranked by severity times affected rows, with up to three examples per issue and ten issue groups displayed.

## API and downloads

All endpoints except `/health`, `/api/login` and the two invite calls need a sign-in. Interactive documentation is at `/docs` on the API.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Running check |
| `POST /api/login`, `POST /api/logout`, `GET /api/me` | Sign in, sign out, current user |
| `POST /api/check?rule_sets=` | Check a raw CSV body |
| `GET /api/sample.csv`, `GET /api/samples/{pack}.csv` | Synthetic samples |
| `GET /api/runs`, `GET /api/runs/{id}` | Saved results |
| `/api/rule-sets` | Read, create, edit, activate, import, export, reset; propose, approve and reject rules |
| `/api/users`, `/api/roles`, `/api/invite/*` | Users, roles and invite links |

Results use compact routing: `routing.rows` contains only non-Pass rows, `routing.default_route` is `Pass`, and `file.rows` gives the complete row range. Each exception includes its row number, route, reason codes, affected columns and related row where applicable. `reason_codes` explains codes once. Deploy frontend and API together because this changes the previous response contract.

The frontend reconstructs only the first 100 rows for the table. The JSON download reconstructs every row decision, including Pass rows, without duplicating the cleaned CSV. It includes selected example values, not every original value; keep the original file.

The cleaned CSV keeps Pass and Pass-with-flag rows, adds `_row` and `_route`, trims whitespace, turns missing placeholders into empty cells, normalises eligible category case, and standardises unambiguous dates. It preserves the input delimiter and includes a UTF-8 BOM for Excel. Formula-like text and headings beginning with `=`, `+`, `-` or `@` (after leading whitespace) get an apostrophe prefix; valid signed numeric literals remain unchanged. This is an intentional export transformation, not an edit to the source file. Review flagged rows before downstream use.

## Tests

```powershell
backend/.venv/Scripts/python -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python -m pytest backend/tests -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
```

On macOS or Linux use `backend/.venv/bin/python` and `npm`. The tests include one per rule type and one showing that an Analyst cannot activate a rule. To run the backend tests on PostgreSQL, set `TEST_DATABASE_URL` to a throwaway database. The tests delete every table, so never point it at real data.

Docker:

```bash
docker build -t hopn-datatrust-api:local backend
docker run --rm -p 8000:8000 -e ADMIN_EMAIL=admin@example.com -e ADMIN_PASSWORD='choose at least 12 characters' hopn-datatrust-api:local
```

## Measured performance

Phase 2, on 13 December 2026: the container limited to 512 MB and 0.1 CPU, with PostgreSQL beside it on the same machine. This approximates a free instance; it is not a measurement on Render.

| Case | Result |
|---|---:|
| Start until `/health` answers | 23 s |
| 100,000 rows (4.7 MB) with supplier and organisation rules | 78 s |
| Peak memory during these tests | 325 MB |

A check that has run for 90 seconds skips its remaining rules and reports them as "Not assessed". The browser gives up after 120 seconds.

Phase 1, on the live Render API on 5 December 2026, including upload and download: 20,000 rows by 8 columns took 12 s and 40,000 rows took 23 s. Lighthouse scored 100 for accessibility, best practices and SEO on the seven pages of that release. These are single runs.

See [NOTE.md](NOTE.md) for open points and AI use, and [CHANGELOG.md](CHANGELOG.md) for changes.
