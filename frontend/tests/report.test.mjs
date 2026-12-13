import assert from "node:assert/strict";
import test from "node:test";
import { routingRows, issuesReport } from "../lib/report.ts";

const result = {
  file: { rows: 120, columns: 2, delimiter: ";" },
  routing: { default_route: "Pass", summary: { Pass: 119, Quarantine: 1 },
    rows: [{ row: 110, route: "Quarantine", reasons: [{ code: "INVALID_EMAIL", column: "email" }] }] },
  cleaned: { rows_kept: 119, rows_excluded: 1, csv: "original data" },
};

test("table expands only the first 100 rows without dropping later report issues", () => {
  const preview = routingRows(result, 100);
  assert.equal(preview.length, 100);
  assert.ok(preview.every(row => row.route === "Pass"));
  const report = issuesReport(result);
  assert.equal(report.routing.rows.length, 120);
  assert.equal(report.routing.rows[109].route, "Quarantine");
  assert.equal(report.routing.rows[109].reasons[0].code, "INVALID_EMAIL");
  assert.equal(report.cleaned.csv, undefined);
  assert.equal(result.routing.rows.length, 1);
});

test("clean file reconstructs all Pass decisions", () => {
  const clean = { ...result, file: { ...result.file, rows: 2 }, routing: { ...result.routing, rows: [] } };
  assert.deepEqual(routingRows(clean).map(row => [row.row, row.route]), [[1, "Pass"], [2, "Pass"]]);
});

test("a saved run that kept only some rows never reports the missing ones as Pass", () => {
  const saved = { ...result, cleaned: { rows_kept: 0, rows_excluded: 120 },
    routing: { ...result.routing, rows_with_issues: 120, rows_stored: 1 } };
  const report = issuesReport(saved);
  assert.equal(report.routing.rows.length, 1);
  assert.equal(report.routing.rows_with_issues, 120);
  const complete = { ...saved, routing: { ...saved.routing, rows_with_issues: 1 } };
  assert.equal(issuesReport(complete).routing.rows.length, 120);
});
