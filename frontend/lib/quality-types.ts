export type Route = "Pass" | "Pass with flag" | "Quarantine" | "Reject";
export type RowReason = { code: string; column: string | null; matches_row?: number };
export type RoutedRow = { row: number; route: Route; reasons: RowReason[] };
export type QualityResult = {
  rules_version: string;
  limits: { bytes: number; rows: number; columns: number; cells: number };
  reason_codes: Record<string, string>;
  file: { rows: number; columns: number; delimiter: string; ignored_columns: string[] };
  score: number;
  deductions: { code: string; check: string; assessed: boolean; count: number; denominator: number; rate: number; points: number; max_points: number; text: string }[];
  columns: { name: string; type: string; type_reason: string; filled: number; missing: number; completeness: number; consistency_checked: boolean }[];
  fuzzy: { column: string | null; column_reason: string; threshold: number; rows_assessed: number; pair_count: number; pairs: { row: number; matches_row: number; value: string; matches_value: string; similarity: number }[] };
  top_issues: { code: string; column: string | null; route: Route; explanation: string; rows_affected: number; rank_score: number; examples: { row: number; detail: string; values: Record<string, string> }[] }[];
  routing: { default_route: "Pass"; summary: Record<Route, number>; rows: RoutedRow[] };
  cleaned: { rows_kept: number; rows_excluded: number; csv: string };
  supported_date_formats: string[];
};
