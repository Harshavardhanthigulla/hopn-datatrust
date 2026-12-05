# HOPn DataTrust submission note

## What I built

A seven-page Next.js and TypeScript website for HOPn DataTrust, with a FastAPI and Pandas data-quality demo. Visitors upload a CSV or use synthetic sample data and get completeness, duplicate, validity and consistency checks, a 0–100 score with every deduction explained, ranked issues with example rows, a route for each row, and downloads of the cleaned file and issues report. Uploads are processed in memory and not retained; contact enquiries go through Formspree, which does keep them.

**Honest limits:** score thresholds are illustrative, not industry standards. On free hosting the first request can wait about a minute while the API wakes, and a file near the limits can take one to two minutes.

## What I'd improve

- **Business rules:** let users choose required fields, column types and missing-value markers. This would catch mostly empty records without guessing which fields matter, or treating a legitimate code such as `NA` as missing.
- **Duplicates:** replace the five-neighbour search with broader candidate matching, tested on labelled examples. Use supporting fields such as email to assess similar names; a shared name alone should remain a warning. Keep exact and suspected matches separate within the duplicate category.
- **Formats and consistency:** support explicitly selected decimal-comma and date-time formats, flag mixed date formats, and improve category checks beyond the current 50-value limit. Keep ambiguous values unchanged and distinguish formatting variants from exact duplicates.
- **Scoring:** calibrate weights and routing against realistic synthetic cases and business expectations. Explain overlapping deductions clearly: one row can have several problems, so the score is not a percentage of correct rows. Add timeliness checks only when a freshness rule is supplied.
- **Performance and reliability:** reduce slow processing and large reports, test concurrent uploads, and keep health checks responsive during analysis. For larger workloads, consider isolated workers with strict memory limits and no retained uploads. Monitor availability and review limits using live measurements.
- **Contact and usability:** add visitor confirmation emails, clearer guidance for resolving flagged rows, and further keyboard, screen-reader and mobile testing with users.

## Where I used AI

I used Claude Code and Codex for planning, code, tests, documentation and browser checks. Their output was checked with automated tests and browser runs, which do not replace a production review or my own understanding of the implementation.

Live site: https://hopn-datatrust.onrender.com · Repository: https://github.com/Harshavardhanthigulla/hopn-datatrust
