export type Route = "Pass" | "Pass with flag" | "Quarantine" | "Reject";
export type RowReason = { code: string; column: string | null; matches_row?: number };
export type RoutedRow = { row: number; route: Route; reasons: RowReason[]; hidden_reasons?: number };
export type Layer = "Base" | "Domain" | "Organisation";
export type SeverityLevel = "Info" | "Warning" | "Critical";
export type Finding = {
  code: string; column: string | null; route: Route; explanation: string; rule_name: string; layer: Layer; severity: SeverityLevel;
  focus: string; rule_set: string | null; rows_affected: number; rank_score: number;
  examples: { row: number; detail: string; values: Record<string, string> }[];
};
export type RuleResult = {
  code: string; rule_set: string; rule_name: string; layer: Layer; severity: SeverityLevel; focus: string; explanation: string;
  status: "passed" | "failed" | "not_assessed"; not_assessed_reason: string | null; rows_affected: number; values_checked: number;
};
export type Run = { id: number; created_at: string; kept_until: string; run_by: string; rule_set_ids: string[]; score: number; rows: number };
export type QualityResult = {
  rules_version: string;
  limits: { bytes: number; rows: number; columns: number; cells: number };
  reason_codes: Record<string, string>;
  finding_codes: Record<string, { rule_name: string; layer: Layer; severity: SeverityLevel }>;
  file: { rows: number; columns: number; delimiter: string; ignored_columns: string[] };
  score: number;
  deductions: { code: string; check: string; assessed: boolean; count: number; denominator: number; rate: number; points: number; max_points: number; text: string; layer: Layer; critical?: number; warning?: number }[];
  columns: { name: string; type: string; type_reason: string; filled: number; missing: number; completeness: number; consistency_checked: boolean }[];
  fuzzy: { column: string | null; column_reason: string; threshold: number; rows_assessed: number; pair_count: number; pairs: { row: number; matches_row: number; value: string; matches_value: string; similarity: number }[] };
  rule_sets: { id: string; name: string; layer: Layer }[];
  rule_results: RuleResult[];
  findings: Finding[];
  findings_total: number;
  view: { focus: string; hidden_rules: number; hidden_findings: number };
  // Saved runs keep only the first 100 rows with issues and no cleaned file.
  routing: { default_route: "Pass"; summary: Record<Route, number>; rows: RoutedRow[]; rows_with_issues?: number; rows_stored?: number };
  cleaned: { rows_kept: number; rows_excluded: number; csv?: string };
  supported_date_formats: string[];
};
