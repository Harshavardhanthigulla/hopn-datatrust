import type { QualityResult, RoutedRow } from "./quality-types";

/** Expand only the requested portion; absent rows explicitly have the default Pass route. */
export function routingRows(result: QualityResult, limit = result.file.rows): RoutedRow[] {
  const exceptions = new Map(result.routing.rows.map(row => [row.row, row]));
  return Array.from({ length: Math.min(limit, result.file.rows) }, (_, index) =>
    exceptions.get(index + 1) || { row: index + 1, route: result.routing.default_route, reasons: [] });
}

/** Downloads preserve every row decision without repeating the cleaned CSV inside JSON. */
export function issuesReport(result: QualityResult) {
  const { cleaned, ...report } = result;
  // A saved run may hold only some of the rows with issues. Filling the gaps would report
  // the missing ones as "Pass", so such a report stays as stored, with its row counts.
  const { rows_with_issues, rows_stored } = result.routing;
  if (rows_with_issues !== undefined && rows_stored !== undefined && rows_stored < rows_with_issues) return { ...report, cleaned };
  return { ...report, routing: { summary: result.routing.summary, rows: routingRows(result) },
    cleaned: { rows_kept: cleaned.rows_kept, rows_excluded: cleaned.rows_excluded } };
}
