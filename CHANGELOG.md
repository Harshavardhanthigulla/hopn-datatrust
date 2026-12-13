# Changelog

## Phase 2, 13 December 2026

### Added
- Three rule layers: base checks, four domain packs (Supplier, Patient (synthetic), Financial transactions, Product and battery) and organisation rules.
- Seven rule types stored as JSON: not empty, allowed values, number range, date age, pattern, compare two columns, conditional.
- Rule name, layer, severity, affected rows and examples on every finding; a separate score line per layer.
- Sign-in by email with Admin, Analyst and Viewer roles, stored in the database.
- User management for Admins: create, change role or view, deactivate, and one-time invite links.
- Rule builder without code, Analyst proposals with Admin approval, JSON export and import, reset to the demo rules.
- Finance and Operations views and a seven-day result history.
- AI agents page with three packages and "Request a quote".

### Changed
- Running a check needs a role that may run checks, and the rule sets are chosen for each run.
- Fuzzy duplicate matching ignores identifier and counterparty columns.
- A check that takes too long skips its remaining rules and says so.

### Security
- Permissions checked on the server for every request.
- Account lock after five wrong passwords; sign-out and deactivation end sessions.
- Size limits on requests, refusal of patterns that could freeze the checker, and a Content Security Policy.
- The API container runs without root rights.
