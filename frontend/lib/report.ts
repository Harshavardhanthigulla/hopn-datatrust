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
  return { ...report, routing: { summary: result.routing.summary, rows: routingRows(result) },
    cleaned: { rows_kept: cleaned.rows_kept, rows_excluded: cleaned.rows_excluded } };
}
