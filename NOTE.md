# HOPn DataTrust: note on phase 2

## What is new

- Three rule layers: the base checks, four domain packs, and organisation rules defined in the interface without code.
- Users with Admin, Analyst and Viewer roles, stored in the database and enforced on the server. Admins invite users with a one-time link.
- Analysts propose rules; an Admin approves them. Rule sets can be exported and imported as JSON.
- Finance and Operations views, a seven-day result history, and an AI agents page with three packages.

One difference from the brief: the three test logins are sent privately instead of being published, so that a stranger cannot sign in as Admin on the public demo.

## Limits

Score thresholds are illustrative, not industry standards. Fuzzy duplicate matching is approximate. On free hosting the first request can wait about a minute, and a file near the size limits can take more than a minute.

## Still open: what we can also do

Users and access:
- Send invite links by email, for example through Brevo's HTTPS API (the free Render tier blocks SMTP).
- Let users change their own password.
- Manage roles and permissions on a screen, not only in the database.
- Company sign-in (SSO), several organisations, more than one department per user.
- A sign-in rate limit per network address. Today, anyone who knows an email address can lock that account for 15 minutes.
- Proper handling of real personal data (GDPR) before real accounts are used.

Rules:
- Show each user only the rules for their own view on the Rules page. Results are already filtered by view on the server; the rule list is still shared.
- Delete or rename a whole rule set in the interface.
- Pick columns from the uploaded file instead of typing their names.
- Warn when two people edit the same rule set.
- A regular expression engine that cannot run for a long time.

Data and operations:
- Database migrations (tables are only created, never altered).
- Better duplicate matching, tested on labelled examples.
- Decimal commas and date-time values.
- Background processing for larger files, and monitoring.

## Where I used AI

I used Claude Code and, in phase 1, Codex for planning, code, tests, documentation. I decided the scope, including database users, invite links and private logins, and tried the sign-in, invite, approval and import flows by hand. The automated tests and browser runs do not replace a production security review or my own understanding of the code.

Live site: https://hopn-datatrust.onrender.com
Repository: https://github.com/Harshavardhanthigulla/hopn-datatrust
