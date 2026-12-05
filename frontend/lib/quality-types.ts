export type Route = "Pass" | "Pass with flag" | "Quarantine" | "Reject";
export type QualityResult = {
  file: { rows: number; columns: number; delimiter: string };
  score: number;
  deductions: { code: string; check: string; assessed: boolean; count: number; denominator: number; rate: number; points: number; max_points: number; text: string }[];
  columns: { name: string; type: string; type_reason: string; filled: number; missing: number; completeness: number; consistency_checked: boolean }[];
  fuzzy: { column: string | null; column_reason: string; threshold: number; rows_assessed: number; pair_count: number; pairs: { row: number; matches_row: number; value: string; matches_value: string; similarity: number }[] };
  top_issues: { code: string; column: string | null; route: Route; explanation: string; rows_affected: number; rank_score: number; examples: { row: number; detail: string; values: Record<string, string> }[] }[];
  routing: { summary: Record<Route, number>; rows: { row: number; route: Route; reasons: { code: string; column: string | null; detail: string }[] }[] };
  cleaned: { rows_kept: number; rows_excluded: number; csv: string };
  supported_date_formats: string[];
};
