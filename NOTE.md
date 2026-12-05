# HOPn DataTrust submission note

## What I built

A seven-page Next.js and TypeScript website for HOPn DataTrust, with a FastAPI and Pandas data-quality demo. Visitors upload a CSV or use synthetic sample data and get completeness, duplicate, validity and consistency checks, a 0–100 score with every deduction explained, ranked issues with example rows, a route for each row, and downloads of the cleaned file and issues report. Uploads are processed in memory and not retained; contact enquiries go through Formspree, which does keep them.

**Honest limits:** score thresholds are illustrative, not industry standards. On free hosting the first request can wait about a minute while the API wakes, and a file near the limits can take one to two minutes.

## What I'd improve

- **Checks:** user-defined schemas and required fields, decimal commas, date-time values and broader consistency checks.
- **Duplicates:** name matching compares only five sorted neighbours, so it can miss early typos. I would use blocking with RapidFuzz or Splink, tuned on labelled examples.
- **Contact:** send visitors a confirmation email (the free Formspree plan sends none) and make the company's receiving address configurable; today it is set in the Formspree dashboard.
- **Operations:** monitoring, load testing and background processing for large files.

## Where I used AI

I used Claude Code and Codex for planning, code, tests, documentation and browser checks. Their output was checked with automated tests and browser runs, which do not replace a production review or my own understanding of the implementation.

Live site: https://hopn-datatrust.onrender.com · Repository: https://github.com/Harshavardhanthigulla/hopn-datatrust
